"""Proactive intelligence: rule-based suggestion generation.

Suggestions are OBSERVED facts derived from existing tasks/plans — not LLM
guesses. Each becomes a Notification row (type="suggestion") deduplicated by
key so users are not spammed. Accept/dismiss decisions feed back into memory
as low-confidence inferred preferences.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Memory, Notification, Plan, SessionPrefs, Task

logger = logging.getLogger("orchestr.proactive")

DEADLINE_WINDOW = timedelta(hours=48)
STALLED_AFTER = timedelta(days=7)
UNSTARTED_AFTER = timedelta(hours=24)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _prefs(db: Session, session_id: str) -> tuple[bool, bool]:
    """Return (proactive_enabled, notifications_enabled)."""
    p = db.get(SessionPrefs, session_id)
    return (p.proactive_enabled if p else True, p.notifications_enabled if p else True)


def _notify(
    db: Session,
    session_id: str,
    ntype: str,
    title: str,
    body: str,
    dedupe_key: str,
    ref_id: str | None = None,
) -> Notification | None:
    """Create a notification unless an active one with the same key exists.

    Respects notifications_enabled for suggestion/info types; 'alert' type
    (approval/workflow-critical) is always allowed.
    """
    _, notif_enabled = _prefs(db, session_id)
    if not notif_enabled and ntype != "alert":
        return None
    existing = db.scalar(
        select(Notification).where(
            Notification.session_id == session_id,
            Notification.dedupe_key == dedupe_key,
        )
    )
    if existing is not None:
        return None  # already surfaced (any status) — never re-nag
    n = Notification(
        session_id=session_id,
        type=ntype,
        title=title[:300],
        body=body[:4000],
        ref_id=ref_id,
        dedupe_key=dedupe_key[:200],
    )
    db.add(n)
    return n


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def generate_suggestions(db: Session, session_id: str) -> list[Notification]:
    """Scan plans/tasks and persist any new suggestions. Returns new rows.

    Disabled proactive intelligence suppresses suggestion-type items; approval
    alerts (type='alert') are workflow-critical and still surface.
    """
    now = _utcnow()
    proactive_on, _ = _prefs(db, session_id)
    created: list[Notification] = []

    plans = db.scalars(select(Plan).where(Plan.session_id == session_id)).all()
    for p in plans:
        steps = list(p.steps)
        done = sum(1 for s in steps if s.status == "completed")
        deadline = _aware(p.deadline)
        if (
            proactive_on
            and deadline
            and deadline - now <= DEADLINE_WINDOW
            and deadline > now
            and p.status in ("pending", "running", "paused", "waiting_for_approval")
        ):
            n = _notify(
                db, session_id, "suggestion",
                f"Deadline approaching: {p.title}",
                f"Observed: plan '{p.title}' is due {deadline.date().isoformat()} "
                f"and is currently {p.status.replace('_', ' ')} "
                f"({done}/{len(steps)} steps done). Consider prioritizing it.",
                f"sugg:deadline:{p.id}",
                ref_id=p.id,
            )
            if n:
                created.append(n)

        if p.status == "waiting_for_approval":
            n = _notify(
                db, session_id, "alert",
                f"Approval needed: {p.title}",
                f"Observed: plan '{p.title}' is paused waiting for approval of a "
                "destructive action. Review it on the Plans page.",
                f"alert:approval:{p.id}:{int((_aware(p.updated_at) or now).timestamp()) // 3600}",
                ref_id=p.id,
            )
            if n:
                created.append(n)

        if proactive_on and p.status == "failed":
            n = _notify(
                db, session_id, "suggestion",
                f"Plan failed: {p.title}",
                f"Observed: plan '{p.title}' has failed steps "
                f"({sum(1 for s in p.steps if s.status == 'failed')} failed). "
                "You can retry from the Plans page.",
                f"sugg:failed:{p.id}",
                ref_id=p.id,
            )
            if n:
                created.append(n)

        if (
            proactive_on
            and p.status == "pending"
            and _aware(p.created_at)
            and now - _aware(p.created_at) > UNSTARTED_AFTER
        ):
            n = _notify(
                db, session_id, "suggestion",
                f"Plan not started: {p.title}",
                f"Observed: plan '{p.title}' has been pending for over 24 hours "
                "without execution. Start it or cancel it.",
                f"sugg:unstarted:{p.id}",
                ref_id=p.id,
            )
            if n:
                created.append(n)

    tasks = db.scalars(select(Task).where(Task.session_id == session_id)).all()
    for t in tasks:
        if (
            proactive_on
            and t.status == "in_progress"
            and _aware(t.updated_at)
            and now - _aware(t.updated_at) > STALLED_AFTER
        ):
            n = _notify(
                db, session_id, "suggestion",
                f"Task may be stalled: {t.title}",
                f"Observed: '{t.title}' has been in progress for over a week "
                "without updates. Consider finishing, delegating, or dropping it.",
                f"sugg:stalled:{t.id}",
                ref_id=t.id,
            )
            if n:
                created.append(n)

    db.commit()
    return created


# --- Feedback signals → inferred memory ---------------------------------------

_SIGNAL_MEMORY = {
    "suggestion_accepted": "User accepted a {kind} suggestion from Orchestr.",
    "suggestion_dismissed": "User dismissed a {kind} suggestion from Orchestr.",
}


def record_signal(db: Session, session_id: str, signal: str, kind: str = "general") -> None:
    """Record an accept/dismiss signal as a low-confidence inferred memory.

    One-off signals do NOT become preferences — we only store a tentative
    pattern note that the memory system can strengthen or supersede later.
    """
    template = _SIGNAL_MEMORY.get(signal)
    if not template:
        return
    content = template.format(kind=kind)
    # dedupe: skip if a near-identical inferred memory already exists
    existing = db.scalars(
        select(Memory).where(
            Memory.session_id == session_id,
            Memory.source == "inferred",
            Memory.status == "active",
        )
    ).all()
    for m in existing:
        if m.content.strip().lower() == content.lower():
            return
    db.add(
        Memory(
            session_id=session_id,
            category="procedural",
            content=content,
            importance=0.3,
            confidence=0.3,
            source="inferred",
            status="active",
        )
    )
    db.commit()
