"""Final-phase hardening tests: preference enforcement, scheduler recovery.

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
from app.models import Notification, Plan, ScheduledJob, SessionPrefs

engine = create_engine(f"sqlite:///{_tmp.name}")
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)

import app.scheduler.service as sched_mod  # noqa: E402


from app.proactive.service import generate_suggestions  # noqa: E402
from app.scheduler.service import recover_interrupted_jobs, run_due_jobs  # noqa: E402


def _prefs(db, sid, proactive=True, notif=True):
    p = SessionPrefs(session_id=sid, proactive_enabled=proactive, notifications_enabled=notif)
    db.add(p)
    db.commit()


def _plan(db, sid, **kw):
    p = Plan(session_id=sid, title=kw.get("title", "P"), status=kw.get("status", "pending"),
             deadline=kw.get("deadline"))
    db.add(p)
    db.commit()
    return p


class TestPreferenceEnforcement(unittest.TestCase):
    def test_proactive_disabled_blocks_suggestions_but_not_alerts(self):
        with Session() as db:
            sid = "hp1"
            _prefs(db, sid, proactive=False, notif=True)
            soon = datetime.now(timezone.utc) + timedelta(hours=6)
            _plan(db, sid, title="Exam", status="running", deadline=soon)
            _plan(db, sid, title="Blocked", status="waiting_for_approval")
            created = generate_suggestions(db, sid)
            types = {n.type for n in created}
            titles = {n.title.split(":")[0] for n in created}
            self.assertNotIn("Deadline approaching", titles)  # suggestion suppressed
            self.assertIn("alert", types)  # approval alert still surfaces
            self.assertIn("Approval needed", titles)

    def test_notifications_disabled_blocks_info_but_not_alert(self):
        with Session() as db:
            sid = "hp2"
            _prefs(db, sid, proactive=True, notif=False)
            soon = datetime.now(timezone.utc) + timedelta(hours=6)
            _plan(db, sid, title="Exam", status="running", deadline=soon)
            _plan(db, sid, title="Blocked", status="waiting_for_approval")
            created = generate_suggestions(db, sid)
            for n in created:
                if n.type == "suggestion":
                    self.fail("suggestion created despite notifications disabled")
            alerts = [n for n in created if n.type == "alert"]
            self.assertEqual(len(alerts), 1)

    def test_scheduler_respects_notifications_disabled(self):
        async def go():
            with Session() as db:
                _prefs(db, "hp3", notif=False)
                job = ScheduledJob(
                    session_id="hp3", name="Remind", kind="reminder",
                    payload={"text": "hi"},
                    next_run_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                    status="active",
                )
                db.add(job)
                db.commit()
            sched_mod.SessionLocal = Session
            await run_due_jobs()
            with Session() as db:
                notes = db.scalars(
                    select(Notification).where(Notification.session_id == "hp3")
                ).all()
                return len(notes)

        self.assertEqual(asyncio.run(go()), 0)


class TestSchedulerRecovery(unittest.TestCase):
    def test_interrupted_one_time_job_retries(self):
        with Session() as db:
            job = ScheduledJob(
                session_id="hp4", name="Lost reminder", kind="reminder",
                payload={"text": "don't forget"},
                next_run_at=datetime.now(timezone.utc) - timedelta(hours=1),
                status="done",               # claimed then crashed before finishing
                run_claimed_at=datetime.now(timezone.utc) - timedelta(minutes=5),
                last_run_at=datetime.now(timezone.utc) - timedelta(minutes=5),
            )
            db.add(job)
            db.commit()
            jid = job.id
        sched_mod.SessionLocal = Session
        n = recover_interrupted_jobs()
        self.assertGreaterEqual(n, 1)
        with Session() as db:
            job = db.get(ScheduledJob, jid)
            self.assertEqual(job.status, "active")
            self.assertIsNone(job.run_claimed_at)
        # and it actually fires now
        async def go():
            sched_mod.SessionLocal = Session
            await run_due_jobs()
            with Session() as db:
                notes = db.scalars(
                    select(Notification).where(Notification.session_id == "hp4")
                ).all()
                return len(notes)
        self.assertEqual(asyncio.run(go()), 1)

    def test_interrupted_recurring_job_does_not_burst(self):
        with Session() as db:
            future = datetime.now(timezone.utc) + timedelta(days=1)
            job = ScheduledJob(
                session_id="hp5", name="Daily", kind="proactive_check",
                recurrence="daily", next_run_at=future, status="active",
                run_claimed_at=datetime.now(timezone.utc) - timedelta(minutes=2),
            )
            db.add(job)
            db.commit()
            jid = job.id
            nxt = job.next_run_at
        sched_mod.SessionLocal = Session
        recover_interrupted_jobs()
        with Session() as db:
            job = db.get(ScheduledJob, jid)
            self.assertIsNone(job.run_claimed_at)
            self.assertEqual(job.next_run_at.replace(tzinfo=timezone.utc) if job.next_run_at.tzinfo is None else job.next_run_at, nxt.replace(tzinfo=timezone.utc) if nxt.tzinfo is None else nxt)

    def test_claim_cleared_after_successful_run(self):
        async def go():
            with Session() as db:
                job = ScheduledJob(
                    session_id="hp6", name="Ok", kind="reminder",
                    payload={"text": "x"},
                    next_run_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                    status="active",
                )
                db.add(job)
                db.commit()
                jid = job.id
            sched_mod.SessionLocal = Session
            await run_due_jobs()
            with Session() as db:
                job = db.get(ScheduledJob, jid)
                return job.status, job.run_claimed_at

        status, claimed = asyncio.run(go())
        self.assertEqual(status, "done")
        self.assertIsNone(claimed)


if __name__ == "__main__":
    unittest.main()
