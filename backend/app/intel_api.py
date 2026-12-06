import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Notification, ScheduledJob
from app.proactive.service import generate_suggestions, record_signal
from app.scheduler.service import next_run_after

logger = logging.getLogger("orchestr.api")

router = APIRouter(prefix="/api")

KINDS = ("reminder", "proactive_check", "plan_review")
RECURRENCES = ("daily", "weekly")


def _session_id(x_session_id: str | None = Header(default=None)) -> str:
    if not x_session_id or len(x_session_id) > 64:
        raise HTTPException(status_code=400, detail="Missing or invalid session id.")
    return x_session_id


def _db_err(exc: OperationalError) -> HTTPException:
    logger.warning("Database unavailable: %s", type(exc).__name__)
    return HTTPException(
        status_code=503,
        detail={"code": "database_unavailable", "message": "Database is not reachable."},
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ser_notification(n: Notification) -> dict:
    return {
        "id": n.id,
        "type": n.type,
        "title": n.title,
        "body": n.body,
        "ref_id": n.ref_id,
        "status": n.status,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


def _ser_job(j: ScheduledJob) -> dict:
    return {
        "id": j.id,
        "name": j.name,
        "kind": j.kind,
        "payload": j.payload,
        "run_at": j.run_at.isoformat() if j.run_at else None,
        "recurrence": j.recurrence,
        "interval_minutes": j.interval_minutes,
        "next_run_at": j.next_run_at.isoformat() if j.next_run_at else None,
        "last_run_at": j.last_run_at.isoformat() if j.last_run_at else None,
        "last_result": j.last_result,
        "status": j.status,
        "created_at": j.created_at.isoformat() if j.created_at else None,
    }


def _get_notification(db: Session, nid: str, session_id: str) -> Notification:
    n = db.get(Notification, nid)
    if n is None or n.session_id != session_id:
        raise HTTPException(status_code=404, detail="Notification not found.")
    return n


# --- Suggestions ---------------------------------------------------------------


@router.get("/suggestions")
def list_suggestions(session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        generate_suggestions(db, session_id)
        rows = db.scalars(
            select(Notification)
            .where(Notification.session_id == session_id, Notification.type == "suggestion")
            .order_by(Notification.created_at.desc())
            .limit(50)
        ).all()
    except OperationalError as exc:
        raise _db_err(exc) from None
    return {"suggestions": [_ser_notification(n) for n in rows]}


@router.post("/suggestions/{nid}/accept")
def accept_suggestion(nid: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        n = _get_notification(db, nid, session_id)
        if n.status in ("unread", "read"):
            n.status = "accepted"
            record_signal(db, session_id, "suggestion_accepted", n.type)
            db.commit()
        return _ser_notification(n)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


@router.post("/suggestions/{nid}/dismiss")
def dismiss_suggestion(nid: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        n = _get_notification(db, nid, session_id)
        if n.status in ("unread", "read"):
            n.status = "dismissed"
            record_signal(db, session_id, "suggestion_dismissed", n.type)
            db.commit()
        return _ser_notification(n)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


# --- Notifications ---------------------------------------------------------------


@router.get("/notifications")
def list_notifications(
    session_id: str = Depends(_session_id),
    unread: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    try:
        stmt = select(Notification).where(Notification.session_id == session_id)
        if unread:
            stmt = stmt.where(Notification.status == "unread")
        rows = db.scalars(stmt.order_by(Notification.created_at.desc()).limit(100)).all()
    except OperationalError as exc:
        raise _db_err(exc) from None
    return {"notifications": [_ser_notification(n) for n in rows]}


@router.post("/notifications/{nid}/read")
def mark_read(nid: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        n = _get_notification(db, nid, session_id)
        if n.status == "unread":
            n.status = "read"
            db.commit()
        return _ser_notification(n)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


@router.post("/notifications/{nid}/dismiss")
def dismiss_notification(nid: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        n = _get_notification(db, nid, session_id)
        if n.status not in ("dismissed",):
            n.status = "dismissed"
            db.commit()
        return _ser_notification(n)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


@router.post("/notifications/read-all")
def mark_all_read(session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        rows = db.scalars(
            select(Notification).where(
                Notification.session_id == session_id, Notification.status == "unread"
            )
        ).all()
        for n in rows:
            n.status = "read"
        db.commit()
        return {"marked": len(rows)}
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


# --- Schedules ------------------------------------------------------------------


class ScheduleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(pattern="^(reminder|proactive_check|plan_review)$")
    run_at: datetime | None = None
    recurrence: str | None = Field(default=None, pattern="^(daily|weekly|interval_minutes:[0-9]+)$")
    interval_minutes: int | None = Field(default=None, ge=1, le=10080)
    payload: dict | None = None


class SchedulePatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    run_at: datetime | None = None
    recurrence: str | None = Field(default=None, pattern="^(daily|weekly|interval_minutes:[0-9]+|)$")
    status: str | None = Field(default=None, pattern="^(active|paused)$")


def _next_run(job: ScheduledJob) -> datetime:
    if job.recurrence:
        base = job.run_at or _utcnow()
        return next_run_after(job, base) or base
    return job.run_at or _utcnow()


@router.get("/schedules")
def list_schedules(session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        rows = db.scalars(
            select(ScheduledJob)
            .where(ScheduledJob.session_id == session_id)
            .order_by(ScheduledJob.next_run_at)
            .limit(100)
        ).all()
    except OperationalError as exc:
        raise _db_err(exc) from None
    return {"schedules": [_ser_job(j) for j in rows]}


@router.post("/schedules", status_code=201)
def create_schedule(body: ScheduleCreate, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        if body.kind == "reminder" and not (body.payload or {}).get("text"):
            raise HTTPException(status_code=400, detail="reminder requires payload.text")
        if body.kind == "plan_review" and not (body.payload or {}).get("plan_id"):
            raise HTTPException(status_code=400, detail="plan_review requires payload.plan_id")
        if body.recurrence is None and body.run_at is None:
            raise HTTPException(status_code=400, detail="run_at is required for one-time jobs")
        job = ScheduledJob(
            session_id=session_id,
            name=body.name,
            kind=body.kind,
            payload=body.payload or {},
            run_at=body.run_at,
            recurrence=body.recurrence,
            interval_minutes=body.interval_minutes,
            next_run_at=body.run_at or _utcnow(),
            status="active",
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return _ser_job(job)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


@router.patch("/schedules/{jid}")
def update_schedule(jid: str, body: SchedulePatch, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        job = db.get(ScheduledJob, jid)
        if job is None or job.session_id != session_id:
            raise HTTPException(status_code=404, detail="Schedule not found.")
        if body.name is not None:
            job.name = body.name[:200]
        if body.run_at is not None:
            job.run_at = body.run_at
            job.next_run_at = body.run_at
        if body.recurrence is not None:
            job.recurrence = body.recurrence or None
            if body.recurrence.startswith("interval_minutes:"):
                try:
                    job.interval_minutes = int(body.recurrence.split(":", 1)[1])
                except ValueError:
                    pass
        if body.status is not None:
            job.status = body.status
        db.commit()
        db.refresh(job)
        return _ser_job(job)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


@router.delete("/schedules/{jid}", status_code=204)
def delete_schedule(jid: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        job = db.get(ScheduledJob, jid)
        if job is None or job.session_id != session_id:
            raise HTTPException(status_code=404, detail="Schedule not found.")
        db.delete(job)
        db.commit()
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None
