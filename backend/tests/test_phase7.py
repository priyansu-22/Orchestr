"""Phase 7 tests: specialists, proactive suggestions, scheduler, signals.

Run from backend/:  .venv/Scripts/python -m unittest discover -s tests -v
"""

import asyncio
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Memory, Notification, Plan, ScheduledJob, SessionPrefs, Task
from app.tools.base import ToolContext

engine = create_engine(f"sqlite:///{_tmp.name}")
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)

import app.tools  # noqa: F401,E402  (registers tools)
import app.scheduler.service as sched_mod  # noqa: E402
import app.proactive.service as proactive_mod  # noqa: E402

proactive_mod.SessionLocal = Session if hasattr(proactive_mod, "SessionLocal") else None

from app.proactive.service import generate_suggestions, record_signal  # noqa: E402
from app.scheduler.service import run_due_jobs  # noqa: E402
from app.tools.specialist_tool import consult_specialist, list_specialists  # noqa: E402


def _plan(db, session_id="s7", **kw):
    p = Plan(
        session_id=session_id,
        title=kw.get("title", "Plan"),
        status=kw.get("status", "pending"),
        deadline=kw.get("deadline"),
    )
    db.add(p)
    db.commit()
    return p


class FakeProvider:
    id = "fake"
    name = "Fake"
    default_model = "m"
    models = []

    def __init__(self, text="specialist answer"):
        self.text = text
        self.prompts = []

    async def complete(self, *, model, api_key, messages):
        self.prompts.append(messages[-1].content)
        return self.text

    async def turn(self, **kwargs):
        raise NotImplementedError


class TestSpecialists(unittest.TestCase):
    def test_catalog_and_unknown(self):
        self.assertEqual(len(list(app.tools.all_tools())), len(app.tools.all_tools()))
        names = {t.name for t in app.tools.all_tools()}
        self.assertIn("consult_specialist", names)
        self.assertIn("list_specialists", names)

    def test_consult_returns_structured_result(self):
        import asyncio

        async def go():
            provider = FakeProvider("Research findings: X is Y.")
            import app.tools.specialist_tool as st

            orig = st.get_provider
            st.get_provider = lambda pid: provider
            try:
                with Session() as db:
                    ctx = ToolContext(session_id="s7", conversation_id=None, db=db,
                                      provider_id="fake", model="m", api_key="k")
                    return await consult_specialist(
                        {"specialist": "research", "task": "research X"}, ctx
                    )
            finally:
                st.get_provider = orig

        result = asyncio.run(go())
        self.assertIn("Research Specialist", result["summary"])
        self.assertIn("Research findings", result["result"])

    def test_consult_validates_inputs(self):
        import asyncio

        async def go():
            with Session() as db:
                ctx = ToolContext(session_id="s7", conversation_id=None, db=db,
                                  provider_id="fake", model="m", api_key="k")
                try:
                    await consult_specialist({"specialist": "nope", "task": "x"}, ctx)
                except ValueError as e:
                    return str(e)
        self.assertIn("Unknown specialist", asyncio.run(go()))


class TestSuggestions(unittest.TestCase):
    def test_deadline_suggestion_and_dedupe(self):
        with Session() as db:
            soon = datetime.now(timezone.utc) + timedelta(hours=12)
            _plan(db, title="Exam prep", status="running", deadline=soon)
            created = generate_suggestions(db, "s7")
            titles = [n.title for n in created]
            self.assertTrue(any("Deadline approaching" in t for t in titles))
            # second run: nothing new
            again = generate_suggestions(db, "s7")
            self.assertEqual(len([n for n in again if "Deadline" in n.title]), 0)

    def test_waiting_approval_and_failed(self):
        with Session() as db:
            _plan(db, session_id="s7b", title="Blocked plan", status="waiting_for_approval")
            _plan(db, session_id="s7b", title="Broken plan", status="failed")
            created = generate_suggestions(db, "s7b")
            types = {n.title.split(":")[0] for n in created}
            self.assertIn("Approval needed", types)
            self.assertIn("Plan failed", types)

    def test_session_isolation(self):
        with Session() as db:
            soon = datetime.now(timezone.utc) + timedelta(hours=5)
            _plan(db, session_id="other", title="X", deadline=soon)
            created = generate_suggestions(db, "s7c")
            self.assertEqual(created, [])


class TestSignals(unittest.TestCase):
    def test_dismiss_creates_inferred_memory_once(self):
        with Session() as db:
            n = Notification(session_id="s7d", type="suggestion", title="t",
                             body="b", dedupe_key="k1", status="unread")
            db.add(n)
            db.commit()
            record_signal(db, "s7d", "suggestion_dismissed", "suggestion")
            record_signal(db, "s7d", "suggestion_dismissed", "suggestion")
            mems = db.scalars(select(Memory).where(Memory.session_id == "s7d")).all()
            self.assertEqual(len(mems), 1)
            self.assertEqual(mems[0].source, "inferred")
            self.assertEqual(mems[0].confidence, 0.3)
            self.assertEqual(mems[0].category, "procedural")


class TestScheduler(unittest.TestCase):
    def test_one_time_reminder_executes_and_dones(self):
        async def go():
            with Session() as db:
                job = ScheduledJob(
                    session_id="s7e", name="Stretch", kind="reminder",
                    payload={"text": "Stretch!"},
                    next_run_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                    status="active",
                )
                db.add(job)
                db.commit()
                jid = job.id
            sched_mod.SessionLocal = Session
            count = await run_due_jobs()
            with Session() as db:
                job = db.get(ScheduledJob, jid)
                notes = db.scalars(select(Notification).where(Notification.session_id == "s7e")).all()
                return count, job.status, [n.title for n in notes]

        count, status, titles = asyncio.run(go())
        self.assertGreaterEqual(count, 1)
        self.assertEqual(status, "done")
        self.assertTrue(any("Reminder" in t for t in titles))

    def test_recurring_advances_not_duplicates(self):
        async def go():
            with Session() as db:
                future = datetime.now(timezone.utc) + timedelta(days=1)
                job = ScheduledJob(
                    session_id="s7f", name="Daily check", kind="proactive_check",
                    recurrence="daily",
                    next_run_at=datetime.now(timezone.utc) - timedelta(hours=2),  # missed
                    status="active",
                )
                db.add(job)
                db.commit()
                jid = job.id
            sched_mod.SessionLocal = Session
            await run_due_jobs()
            with Session() as db:
                job = db.get(ScheduledJob, jid)
                return job.status, job.next_run_at

        status, nxt = asyncio.run(go())
        self.assertEqual(status, "active")
        if nxt.tzinfo is None:
            nxt = nxt.replace(tzinfo=timezone.utc)
        self.assertGreater(nxt, datetime.now(timezone.utc))  # advanced into future

    def test_paused_job_not_executed(self):
        async def go():
            with Session() as db:
                job = ScheduledJob(
                    session_id="s7g", name="Paused", kind="reminder",
                    payload={"text": "x"},
                    next_run_at=datetime.now(timezone.utc) - timedelta(minutes=5),
                    status="paused",
                )
                db.add(job)
                db.commit()
            sched_mod.SessionLocal = Session
            await run_due_jobs()
            with Session() as db:
                notes = db.scalars(select(Notification).where(Notification.session_id == "s7g")).all()
                return len(notes)

        self.assertEqual(asyncio.run(go()), 0)


if __name__ == "__main__":
    unittest.main()
