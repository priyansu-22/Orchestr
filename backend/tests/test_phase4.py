"""Phase 4 tests: tool registry, safe execution, agent loop.

Run from backend/:  .venv/Scripts/python -m unittest discover -s tests -v
Uses a throwaway SQLite database — no PostgreSQL required.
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

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Message, Task, ToolCall
from app.tools import execute
from app.tools.base import ToolContext

engine = create_engine(f"sqlite:///{_tmp.name}")
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)

import app.tools  # noqa: F401,E402  (registers tools)
from app.agent import run_agent  # noqa: E402


def ctx(db, session_id="sess-test", conversation_id="conv-test"):
    return ToolContext(session_id=session_id, conversation_id=conversation_id, db=db)


class TestCalculator(unittest.TestCase):
    def test_arithmetic(self):
        async def go(expr):
            with Session() as db:
                return await execute("calculator", {"expression": expr}, ctx(db))

        for expr, expected in [
            ("2+2*3", 8),
            ("(1+2)*3", 9),
            ("10/4", 2.5),
            ("2**10", 1024),
            ("-5+2", -3),
        ]:
            r = asyncio.run(go(expr))
            self.assertTrue(r.ok, r.error)
            self.assertEqual(r.result["result"], expected)

    def test_unsafe_expressions_rejected(self):
        async def go(expr):
            with Session() as db:
                return await execute("calculator", {"expression": expr}, ctx(db))

        for expr in ["__import__('os')", "open('x')", "1; import os", "[1,2]", "1/0"]:
            r = asyncio.run(go(expr))
            self.assertFalse(r.ok, f"{expr} should fail")


class TestRegistryPermissions(unittest.TestCase):
    def test_unknown_tool_rejected(self):
        async def go():
            with Session() as db:
                return await execute("rm_rf", {}, ctx(db))

        r = asyncio.run(go())
        self.assertFalse(r.ok)
        self.assertIn("Unknown tool", r.error)

    def test_invalid_arguments_rejected(self):
        async def go():
            with Session() as db:
                return await execute("calculator", {}, ctx(db))

        r = asyncio.run(go())
        self.assertFalse(r.ok)
        self.assertIn("missing required", r.error)

    def test_destructive_requires_confirmation(self):
        async def go():
            with Session() as db:
                t = Task(session_id="sess-test", title="doomed", status="todo")
                db.add(t)
                db.commit()
                # without confirmed
                r1 = await execute(
                    "delete_task", {"title": "doomed"}, ctx(db)
                )
                self.assertFalse(r1.ok)
                self.assertEqual(r1.error, "confirmation_required")
                # task must still exist
                still = db.query(Task).filter_by(title="doomed").first()
                self.assertIsNotNone(still)
                # with confirmed
                r2 = await execute(
                    "delete_task", {"title": "doomed", "confirmed": True}, ctx(db)
                )
                self.assertTrue(r2.ok, r2.error)
                gone = db.query(Task).filter_by(title="doomed").first()
                self.assertIsNone(gone)


class TestTaskTools(unittest.TestCase):
    def test_crud_flow(self):
        async def go():
            with Session() as db:
                c = ctx(db)
                created = await execute("create_task", {"title": "Buy milk"}, c)
                self.assertTrue(created.ok, created.error)
                tid = created.result["task"]["id"]

                listed = await execute("list_tasks", {}, c)
                self.assertTrue(any(t["id"] == tid for t in listed.result["tasks"]))

                upd = await execute(
                    "update_task_status",
                    {"task_id": tid, "status": "done"},
                    c,
                )
                self.assertTrue(upd.ok, upd.error)
                self.assertEqual(upd.result["task"]["status"], "done")

                # other session cannot see it
                other = await execute("list_tasks", {}, ctx(db, session_id="other"))
                self.assertEqual(other.result["tasks"], [])

        asyncio.run(go())


class FakeProvider:
    """Scripted provider: first turn requests calculator, second returns text."""

    def __init__(self):
        self.calls = 0

    async def turn(self, *, model, api_key, transcript, tools):
        self.calls += 1
        assert tools, "tools should be supplied"
        if self.calls == 1:
            from app.providers.base import AgentOutcome, ToolCallSpec

            return AgentOutcome(
                kind="tool_calls",
                calls=[
                    ToolCallSpec(
                        id="call_1", name="calculator", arguments={"expression": "6*7"}
                    )
                ],
            )
        # verify tool result was appended to transcript
        last = transcript[-1]
        assert last["type"] == "tool_result", transcript[-1]
        assert last["result"]["result"] == 42
        from app.providers.base import AgentOutcome

        return AgentOutcome(kind="text", text="The answer is 42.")


class TestAgentLoop(unittest.TestCase):
    def test_tool_call_then_final_response(self):
        async def go():
            with Session() as db:
                provider = FakeProvider()
                msgs = [
                    Message(conversation_id="c1", role="user", content="what is 6*7?")
                ]
                run = await run_agent(
                    provider=provider,
                    model="fake-model",
                    api_key="fake-key",
                    db=db,
                    session_id="sess-test",
                    conversation_id="c1",
                    messages=msgs,
                )
                return run, provider, db

        run, provider, db = asyncio.run(go())
        self.assertEqual(run.text, "The answer is 42.")
        self.assertEqual(provider.calls, 2)
        self.assertEqual(len(run.ui_events), 1)
        self.assertEqual(run.ui_events[0]["name"], "calculator")
        self.assertEqual(run.ui_events[0]["status"], "success")
        self.assertTrue(run.transcript_events)

        # ToolCall audit row was persisted
        rows = (
            db.query(ToolCall)
            .filter_by(tool_name="calculator", conversation_id="c1")
            .all()
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].status, "success")
        self.assertNotIn("fake-key", rows[0].result or "")

    def test_iteration_cap(self):
        class LoopProvider:
            async def turn(self, *, model, api_key, transcript, tools):
                from app.providers.base import AgentOutcome, ToolCallSpec

                return AgentOutcome(
                    kind="tool_calls",
                    calls=[
                        ToolCallSpec(
                            id="x", name="calculator", arguments={"expression": "1+1"}
                        )
                    ],
                )

        async def go():
            with Session() as db:
                return await run_agent(
                    provider=LoopProvider(),
                    model="m",
                    api_key="k",
                    db=db,
                    session_id="s",
                    conversation_id="c",
                    messages=[Message(conversation_id="c", role="user", content="hi")],
                )

        run = asyncio.run(go())
        self.assertIn("tool", run.text.lower())


if __name__ == "__main__":
    unittest.main()
