"""Phase 6 tests: plan persistence, execution engine, approvals.

Run from backend/:  .venv/Scripts/python -m unittest discover -s tests -v
"""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base, SessionLocal
from app.models import ApprovalRequest, Plan, PlanStep, Task, ToolCall
from app.planning.engine import run_engine
from app.planning.planner import create_plan_from_data
from app.providers.base import AgentOutcome, ToolCallSpec

engine = create_engine(f"sqlite:///{_tmp.name}")
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)

import app.tools  # noqa: F401,E402  (registers tools)
import app.planning.engine as _engine_mod  # noqa: E402

# app.database.SessionLocal is a process-wide singleton bound to whichever
# test module imported first; point the engine at this file's database instead.
_engine_mod.SessionLocal = Session


def make_plan(db, steps_data, session_id="s6", **kw):
    data = {"title": kw.pop("title", "Test plan"), "steps": steps_data, **kw}
    return create_plan_from_data(db, session_id, data)


class FakeProvider:
    id = "fake"
    name = "Fake"
    default_model = "m"
    models = []

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.transcripts = []

    async def turn(self, *, model, api_key, transcript, tools):
        self.transcripts.append(list(transcript))
        if not self.outcomes:
            return AgentOutcome(kind="text", text="done")
        return self.outcomes.pop(0)

    async def complete(self, *, model, api_key, messages):
        return "{}"


def text_outcome(t="ok"):
    return AgentOutcome(kind="text", text=t)


def call_outcome(name, args, cid="c1"):
    return AgentOutcome(
        kind="tool_calls",
        calls=[ToolCallSpec(id=cid, name=name, arguments=args)],
    )


async def _run(plan_id, provider=None):
    """Run engine with a fake provider injected via monkeypatched get_provider."""
    import app.providers as prov

    orig = prov.get_provider
    prov.get_provider = lambda pid: provider
    try:
        await run_engine(plan_id, "s6", "fake", "m", "key")
    finally:
        prov.get_provider = orig


class TestPlanPersistence(unittest.TestCase):
    def test_create_plan_from_data(self):
        with Session() as db:
            plan = make_plan(
                db,
                [
                    {"description": "step one"},
                    {"description": "step two", "depends_on": [0], "tool_name": "calculator"},
                    {"description": "bad dep", "depends_on": [5]},
                ],
            )
            self.assertEqual(plan.status, "pending")
            steps = sorted(plan.steps, key=lambda s: s.step_order)
            self.assertEqual(len(steps), 3)
            self.assertEqual(steps[1].depends_on, [0])
            self.assertEqual(steps[1].tool_name, "calculator")
            self.assertIsNone(steps[2].depends_on)  # out-of-range dep dropped


class TestEngineBoundTools(unittest.TestCase):
    def test_bound_tool_steps_execute_without_llm(self):
        async def go():
            with Session() as db:
                plan = make_plan(
                    db,
                    [
                        {
                            "description": "Compute",
                            "tool_name": "calculator",
                            "arguments": {"expression": "2+3*4"},
                        },
                        {"description": "dependent step", "depends_on": [0]},
                    ],
                )
                # give step 2 a bound tool too so no LLM needed
                s2 = [s for s in plan.steps if s.step_order == 1][0]
                s2.tool_name = "get_datetime"
                s2.tool_arguments = {"timezone": "UTC"}
                db.commit()
                pid = plan.id
            await _run(pid, provider=None)
            with Session() as db:
                plan = db.get(Plan, pid)
                steps = db.scalars(select(PlanStep).where(PlanStep.plan_id == pid)).all()
                return plan.status, [(s.status, s.result) for s in steps]

        status, step_data = asyncio.run(go())
        self.assertEqual(status, "completed")
        self.assertEqual(sorted(s for s, _ in step_data), ["completed", "completed"])
        self.assertTrue(any("14" in (r or "") for _, r in step_data))


class TestEngineLLMSteps(unittest.TestCase):
    def test_llm_step_with_tool_call(self):
        async def go():
            with Session() as db:
                plan = make_plan(db, [{"description": "Ask the model something"}])
                pid = plan.id
            provider = FakeProvider(
                [call_outcome("calculator", {"expression": "6*7"}), text_outcome("answer is 42")]
            )
            await _run(pid, provider=provider)
            with Session() as db:
                plan = db.get(Plan, pid)
                step = db.scalars(select(PlanStep).where(PlanStep.plan_id == pid)).first()
                return plan.status, step.status, step.result, provider

        status, step_status, step_result, provider = asyncio.run(go())
        self.assertEqual(status, "completed")
        self.assertEqual(step_status, "completed")
        self.assertIn("42", step_result)
        # second provider call saw the tool result
        self.assertEqual(provider.transcripts[-1][-1]["type"], "tool_result")

    def test_failed_dep_marks_dependent_skipped(self):
        async def go():
            with Session() as db:
                plan = make_plan(
                    db,
                    [
                        {"description": "will fail", "tool_name": "calculator", "arguments": {}},
                        {"description": "depends on failure", "depends_on": [0]},
                    ],
                )
                pid = plan.id
            # max attempts = 2 in config; step fails twice → failed
            await _run(pid, provider=None)
            with Session() as db:
                plan = db.get(Plan, pid)
                steps = db.scalars(select(PlanStep).where(PlanStep.plan_id == pid)).all()
                return plan.status, {s.step_order: s.status for s in steps}

        status, statuses = asyncio.run(go())
        self.assertEqual(statuses[0], "failed")
        self.assertEqual(statuses[1], "skipped")
        self.assertEqual(status, "failed")


class TestApprovals(unittest.TestCase):
    def test_destructive_tool_pauses_for_approval(self):
        async def go():
            with Session() as db:
                # seed a task to delete
                t = Task(session_id="s6", title="secret task", status="todo")
                db.add(t)
                db.commit()
                plan = make_plan(db, [{"description": "Delete the task"}])
                pid = plan.id
            provider = FakeProvider(
                [call_outcome("delete_task", {"title": "secret task"}, cid="del1")]
            )
            await _run(pid, provider=provider)
            with Session() as db:
                plan = db.get(Plan, pid)
                reqs = db.scalars(select(ApprovalRequest).where(ApprovalRequest.plan_id == pid)).all()
                task = db.query(Task).filter_by(title="secret task").first()
                return plan.status, [(r.status, r.tool_name) for r in reqs], task is not None

        plan_status, req_info, task_exists = asyncio.run(go())
        self.assertEqual(plan_status, "waiting_for_approval")
        self.assertEqual(len(req_info), 1)
        self.assertEqual(req_info[0], ("pending", "delete_task"))
        self.assertTrue(task_exists)  # NOT deleted yet

    def test_reject_marks_step_failed(self):
        async def go():
            with Session() as db:
                plan = make_plan(db, [{"description": "x"}])
                req = ApprovalRequest(
                    plan_id=plan.id, step_id=plan.steps[0].id, session_id="s6",
                    tool_name="delete_task", arguments={"title": "t"},
                    status="pending", context={"direct": True},
                )
                db.add(req)
                plan.status = "waiting_for_approval"
                db.commit()
                rid = req.id
                pid = plan.id
            from app.planning.engine import resolve_approval

            await resolve_approval(rid, "s6", False, "fake", "m", "key")
            await asyncio.sleep(0.3)  # let background engine finish
            with Session() as db:
                plan = db.get(Plan, pid)
                steps = db.scalars(select(PlanStep).where(PlanStep.plan_id == pid)).all()
                return plan.status, {s.step_order: s.status for s in steps}, db.get(ApprovalRequest, rid)

        status, step_statuses, req = asyncio.run(go())
        self.assertEqual(req.status, "rejected")
        self.assertEqual(step_statuses[0], "failed")
        self.assertEqual(status, "failed")


if __name__ == "__main__":
    unittest.main()
