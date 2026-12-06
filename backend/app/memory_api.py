import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database import get_db
from app.memory import CATEGORIES
from app.memory.extract import auto_memory_enabled
from app.models import Memory, SessionPrefs

logger = logging.getLogger("orchestr.api")

router = APIRouter(prefix="/api")


def _session_id(x_session_id: str | None = Header(default=None)) -> str:
    if not x_session_id or len(x_session_id) > 64:
        raise HTTPException(status_code=400, detail="Missing or invalid session id.")
    return x_session_id


def _serialize(m: Memory) -> dict:
    return {
        "id": m.id,
        "category": m.category,
        "content": m.content,
        "importance": m.importance,
        "confidence": m.confidence,
        "source": m.source,
        "status": m.status,
        "source_conversation_id": m.source_conversation_id,
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "updated_at": m.updated_at.isoformat() if m.updated_at else None,
    }


def _get_memory_or_404(db: Session, memory_id: str, session_id: str) -> Memory:
    m = db.get(Memory, memory_id)
    if m is None or m.session_id != session_id:
        raise HTTPException(status_code=404, detail="Memory not found.")
    return m


def _handle_db_error(exc: OperationalError) -> HTTPException:
    logger.warning("Database unavailable: %s", type(exc).__name__)
    return HTTPException(
        status_code=503,
        detail={"code": "database_unavailable", "message": "Database is not reachable."},
    )


# --- Queries ----------------------------------------------------------------


@router.get("/memories")
def list_memories(
    session_id: str = Depends(_session_id),
    category: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    status: str = Query(default="active"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = select(Memory).where(Memory.session_id == session_id)
    if status in ("active", "superseded", "all"):
        if status != "all":
            stmt = stmt.where(Memory.status == status)
    if category in CATEGORIES:
        stmt = stmt.where(Memory.category == category)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Memory.content.ilike(like), Memory.category.ilike(like))
        )
    stmt = stmt.order_by(Memory.importance.desc(), Memory.updated_at.desc()).limit(limit)
    try:
        rows = db.scalars(stmt).all()
    except OperationalError as exc:
        raise _handle_db_error(exc) from None
    return {"memories": [_serialize(m) for m in rows]}


@router.get("/memories/{memory_id}")
def get_memory(
    memory_id: str,
    session_id: str = Depends(_session_id),
    db: Session = Depends(get_db),
):
    try:
        return _serialize(_get_memory_or_404(db, memory_id, session_id))
    except OperationalError as exc:
        raise _handle_db_error(exc) from None


# --- Mutations ---------------------------------------------------------------


class MemoryPatch(BaseModel):
    content: str | None = Field(default=None, max_length=1000)
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    status: str | None = Field(default=None, pattern="^(active|superseded)$")


@router.patch("/memories/{memory_id}")
def update_memory(
    memory_id: str,
    body: MemoryPatch,
    session_id: str = Depends(_session_id),
    db: Session = Depends(get_db),
):
    try:
        m = _get_memory_or_404(db, memory_id, session_id)
        if body.content is not None:
            m.content = body.content.strip()[:1000]
        if body.importance is not None:
            m.importance = body.importance
        if body.confidence is not None:
            m.confidence = body.confidence
        if body.status is not None:
            m.status = body.status
        db.commit()
        db.refresh(m)
        return _serialize(m)
    except OperationalError as exc:
        db.rollback()
        raise _handle_db_error(exc) from None


@router.delete("/memories/{memory_id}", status_code=204)
def delete_memory(
    memory_id: str,
    session_id: str = Depends(_session_id),
    db: Session = Depends(get_db),
):
    try:
        m = _get_memory_or_404(db, memory_id, session_id)
        db.delete(m)
        db.commit()
    except OperationalError as exc:
        db.rollback()
        raise _handle_db_error(exc) from None


# --- Session settings ---------------------------------------------------------


class PrefsPatch(BaseModel):
    auto_memory: bool | None = None
    proactive_enabled: bool | None = None
    notifications_enabled: bool | None = None


def _prefs_dict(db: Session, session_id: str) -> dict:
    prefs = db.get(SessionPrefs, session_id)
    return {
        "auto_memory": auto_memory_enabled(db, session_id),
        "proactive_enabled": prefs.proactive_enabled if prefs else True,
        "notifications_enabled": prefs.notifications_enabled if prefs else True,
    }


@router.get("/settings")
def get_settings_endpoint(session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        return _prefs_dict(db, session_id)
    except OperationalError as exc:
        raise _handle_db_error(exc) from None


@router.put("/settings")
def put_settings(
    body: PrefsPatch,
    session_id: str = Depends(_session_id),
    db: Session = Depends(get_db),
):
    try:
        prefs = db.get(SessionPrefs, session_id)
        if prefs is None:
            prefs = SessionPrefs(session_id=session_id)
            db.add(prefs)
        if body.auto_memory is not None:
            prefs.auto_memory = body.auto_memory
        if body.proactive_enabled is not None:
            prefs.proactive_enabled = body.proactive_enabled
        if body.notifications_enabled is not None:
            prefs.notifications_enabled = body.notifications_enabled
        db.commit()
        return _prefs_dict(db, session_id)
    except OperationalError as exc:
        db.rollback()
        raise _handle_db_error(exc) from None
