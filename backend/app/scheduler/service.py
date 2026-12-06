"""Lightweight in-process scheduler.

A single asyncio loop (started in the FastAPI lifespan) polls due
ScheduledJob rows every `scheduler_interval_seconds`. Jobs are claimed by
advancing next_run_at/status BEFORE executing, so a restart or overlap can
never double-run a job. Missed runs execute once (catch-up), then recurrence
is computed from now — never a burst of backfilled executions.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Notification, Plan, ScheduledJob, SessionPrefs
from app.proactive.service import generate_suggestions

logger = logging.getLogger("orchestr.scheduler")

RECURRENCES = ("daily", "weekly")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def next_run_after(job: ScheduledJob, from_dt: datetime) -> datetime | None:
    """Compute the next run time, or None for one-time jobs."""
    if job.recurrence == "daily":
        return from_dt + timedelta(days=1)
    if job.recurrence == "weekly":
        return from_dt + timedelta(weeks=1)
    if job.recurrence and job.recurrence.startswith("interval_minutes:"):
        try:
            mins = int(job.recurrence.split(":", 1)[1])
            return from_dt + timedelta(minutes=max(1, mins))
        except ValueError:
            return None
    return None


def _notify(db: Session, session_id: str, title: str, body: str, key: str, ntype="info") -> None:
    prefs = db.get(SessionPrefs, session_id)
    notif_enabled = prefs.notifications_enabled if prefs else True
    if not notif_enabled and ntype != "alert":
        return
    exists = db.scalar(
        select(Notification).where(
            Notification.session_id == session_id, Notification.dedupe_key == key
        )
    )
    if exists:
        return
    db.add(
        Notification(
            session_id=session_id, type=ntype, title=title[:300],
            body=body[:4000], dedupe_key=key[:200],
        )
    )


def _execute_job(db: Session, job: ScheduledJob) -> str:
    """Run a job's handler. Returns a short result string."""
    payload = job.payload or {}
    if job.kind == "reminder":
        text = str(payload.get("text") or job.name)
        _notify(db, job.session_id, f"Reminder: {job.name}", text, f"job:{job.id}:{job.last_run_at and int(job.last_run_at.timestamp()) or 0}")
        return f"reminder sent: {text[:80]}"

    if job.kind == "proactive_check":
        created = generate_suggestions(db, job.session_id)
        return f"proactive check: {len(created)} new suggestion(s)"

    if job.kind == "plan_review":
        plan_id = payload.get("plan_id")
        plan = db.get(Plan, plan_id) if plan_id else None
        if plan is None or plan.session_id != job.session_id:
            return "plan not found"
        if plan.status in ("completed", "cancelled"):
            return f"plan '{plan.title}' already {plan.status}"
        steps = list(plan.steps)
        done = sum(1 for s in steps if s.status == "completed")
        _notify(
            db, job.session_id, f"Plan review: {plan.title}",
            f"Scheduled review — plan is {plan.status.replace('_', ' ')} with "
            f"{done}/{len(steps)} steps complete.",
            f"job:review:{plan.id}:{int(_utcnow().timestamp()) // 86400}",
            ntype="info",
        )
        return f"reviewed plan '{plan.title}' ({plan.status})"

    return f"unknown job kind '{job.kind}'"


async def run_due_jobs() -> int:
    """Execute all due jobs once. Returns count executed."""
    db = SessionLocal()
    executed = 0
    try:
        now = _utcnow()
        jobs = db.scalars(
            select(ScheduledJob)
            .where(ScheduledJob.status == "active", ScheduledJob.next_run_at <= now)
            .order_by(ScheduledJob.next_run_at)
            .limit(50)
        ).all()
        for job in jobs:
            # Claim BEFORE executing: advance the schedule and stamp
            # run_claimed_at so the job can't be picked up again this poll and a
            # crash mid-run is detectable/recoverable on next startup.
            nxt = next_run_after(job, now)
            if nxt is None:
                job.status = "done"
            else:
                job.next_run_at = nxt
            job.last_run_at = now
            job.run_claimed_at = now
            db.commit()

            try:
                result = _execute_job(db, job)
                job.last_result = result[:2000]
            except Exception as exc:
                logger.warning("Scheduled job %s failed: %s", job.id, type(exc).__name__)
                job.last_result = f"error: {type(exc).__name__}"
                if job.recurrence is None:
                    job.status = "failed"
            job.run_claimed_at = None
            db.commit()
            executed += 1
        return executed
    finally:
        db.close()


def recover_interrupted_jobs() -> int:
    """Called once at startup: find jobs claimed but never finished (process
    crashed mid-execution) and recover them safely.

    - One-time jobs: reset to active due now so the missed run retries once.
    - Recurring jobs: the schedule was already advanced at claim time, so we
      just clear the claim — the next occurrence runs normally (no burst).
    """
    db = SessionLocal()
    recovered = 0
    try:
        stuck = db.scalars(
            select(ScheduledJob).where(ScheduledJob.run_claimed_at.is_not(None))
        ).all()
        for job in stuck:
            job.run_claimed_at = None
            if job.recurrence is None and job.status == "done":
                job.status = "active"
                job.next_run_at = _utcnow()
                job.last_result = "interrupted by restart — retrying"
            else:
                job.last_result = (
                    (job.last_result or "") + " [interrupted by restart]"
                )[:2000]
            recovered += 1
        if recovered:
            db.commit()
            logger.info("Recovered %d interrupted scheduled job(s)", recovered)
        return recovered
    finally:
        db.close()


async def scheduler_loop(interval_seconds: int = 30) -> None:
    """Forever loop; started as a background task in the app lifespan."""
    import asyncio

    while True:
        try:
            await run_due_jobs()
        except Exception:
            logger.warning("Scheduler poll failed", exc_info=True)
        await asyncio.sleep(interval_seconds)
