import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session
from app.providers.base import ChatTurn
from app.agent import run_agent
from app.database import get_db
from app.memory import (
    format_memory_context,
    retrieve_memories,
    run_extraction_background,
)
from app.models import Conversation, Message, Task
from app.providers import get_provider, provider_catalog
from app.providers.base import LLMError

logger = logging.getLogger("orchestr.api")

router = APIRouter(prefix="/api")

# --- Schemas ---------------------------------------------------------------


class ChatTestRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=50)
    model: str | None = Field(default=None, max_length=100)
    api_key: str = Field(min_length=8, max_length=500)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    provider: str = Field(min_length=1, max_length=50)
    model: str = Field(min_length=1, max_length=100)
    api_key: str = Field(min_length=8, max_length=500)
    conversation_id: str | None = Field(default=None, max_length=36)


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


# --- Helpers ---------------------------------------------------------------


def _session_id(x_session_id: str | None = Header(default=None)) -> str:
    if not x_session_id or len(x_session_id) > 64:
        raise HTTPException(status_code=400, detail="Missing or invalid session id.")
    return x_session_id


def _conversation_or_404(
    db: Session, conversation_id: str, session_id: str
) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.session_id != session_id:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conv


def _llm_http_error(exc: LLMError) -> HTTPException:
    status = {
        "invalid_key": 401,
        "rate_limit": 429,
        "network_error": 502,
        "provider_error": 502,
    }.get(exc.kind, 502)
    return HTTPException(status_code=status, detail={"code": exc.kind, "message": exc.message})


def _db_unavailable(exc: Exception) -> HTTPException:
    logger.warning("Database unavailable: %s", type(exc).__name__)
    return HTTPException(
        status_code=503,
        detail={"code": "database_unavailable", "message": "Database is not reachable."},
    )


def _serialize_message(m: Message) -> dict:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "tool_events": m.tool_events,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


# --- Providers -------------------------------------------------------------


@router.get("/providers")
def list_providers():
    return {"providers": provider_catalog()}


@router.post("/chat/test")
async def test_key(body: ChatTestRequest):
    provider = get_provider(body.provider)
    if provider is None:
        raise HTTPException(status_code=400, detail="Unknown provider.")
    model = body.model or provider.default_model
    if model not in {m.id for m in provider.models}:
        raise HTTPException(status_code=400, detail="Unsupported model for this provider.")

    try:
        await provider.complete(
            model=model,
            api_key=body.api_key,
            messages=[ChatTurn(role="user", content="Reply with exactly: ok")],
        )
    except LLMError as exc:
        raise _llm_http_error(exc) from None
    return {"ok": True, "provider": provider.id, "model": model}


# --- Chat ------------------------------------------------------------------


@router.post("/chat")
async def chat(
    body: ChatRequest,
    background_tasks: BackgroundTasks,
    session_id: str = Depends(_session_id),
    db: Session = Depends(get_db),
):
    provider = get_provider(body.provider)
    if provider is None:
        raise HTTPException(status_code=400, detail="Unknown provider.")
    if body.model not in {m.id for m in provider.models}:
        raise HTTPException(status_code=400, detail="Unsupported model for this provider.")

    try:
        if body.conversation_id:
            conv = _conversation_or_404(db, body.conversation_id, session_id)
        else:
            conv = Conversation(session_id=session_id)
            db.add(conv)
            db.flush()

        user_msg = Message(
            conversation_id=conv.id, role="user", content=body.message.strip()
        )
        if conv.title == "New conversation":
            conv.title = body.message.strip()[:60]
        db.add(user_msg)
        db.commit()

        history = list(conv.messages)
    except OperationalError as exc:
        db.rollback()
        raise _db_unavailable(exc) from None
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Database error in /api/chat: %s", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Database error.") from None

    memories = retrieve_memories(db, session_id, body.message)
    memory_context = format_memory_context(memories)

    try:
        run = await run_agent(
            provider=provider,
            model=body.model,
            api_key=body.api_key,
            db=db,
            session_id=session_id,
            conversation_id=conv.id,
            messages=history,
            memory_context=memory_context or None,
        )
    except LLMError as exc:
        raise _llm_http_error(exc) from None

    try:
        assistant_msg = Message(
            conversation_id=conv.id,
            role="assistant",
            content=run.text,
            tool_events=run.transcript_events or None,
        )
        db.add(assistant_msg)
        db.commit()
        db.refresh(assistant_msg)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Database error saving assistant message: %s", type(exc).__name__)
        raise HTTPException(
            status_code=500,
            detail={"code": "persist_error", "message": "Reply generated but could not be saved."},
        )

    # Post-response memory extraction — runs after the reply is sent and
    # must never break the chat path.
    extraction_turns = [
        {"role": m.role, "content": m.content}
        for m in history
        if m.role in ("user", "assistant")
    ]
    extraction_turns.append({"role": "assistant", "content": run.text})
    background_tasks.add_task(
        run_extraction_background,
        session_id=session_id,
        conversation_id=conv.id,
        provider_id=provider.id,
        model=body.model,
        api_key=body.api_key,
        turns=extraction_turns,
    )

    return {
        "conversation_id": conv.id,
        "conversation_title": conv.title,
        "user_message": _serialize_message(user_msg),
        "assistant_message": _serialize_message(assistant_msg),
        "tool_events": run.ui_events,
    }


# --- Tasks -------------------------------------------------------------------


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    status: str | None = Field(default=None, pattern="^(todo|in_progress|done)$")


def _serialize_task(t: Task) -> dict:
    return {
        "id": t.id,
        "title": t.title,
        "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


@router.get("/tasks")
def list_tasks(
    session_id: str = Depends(_session_id),
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(Task).where(Task.session_id == session_id)
    if status in ("todo", "in_progress", "done"):
        stmt = stmt.where(Task.status == status)
    try:
        rows = db.scalars(stmt.order_by(Task.created_at.desc()).limit(200)).all()
    except OperationalError as exc:
        raise _db_unavailable(exc) from None
    return {"tasks": [_serialize_task(t) for t in rows]}


@router.post("/tasks", status_code=201)
def create_task(body: TaskCreate, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        task = Task(session_id=session_id, title=body.title.strip())
        db.add(task)
        db.commit()
        db.refresh(task)
        return _serialize_task(task)
    except OperationalError as exc:
        db.rollback()
        raise _db_unavailable(exc) from None


@router.patch("/tasks/{task_id}")
def update_task(task_id: str, body: TaskPatch, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        task = db.get(Task, task_id)
        if task is None or task.session_id != session_id:
            raise HTTPException(status_code=404, detail="Task not found.")
        if body.title is not None:
            task.title = body.title.strip()[:300]
        if body.status is not None:
            task.status = body.status
        db.commit()
        db.refresh(task)
        return _serialize_task(task)
    except OperationalError as exc:
        db.rollback()
        raise _db_unavailable(exc) from None


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        task = db.get(Task, task_id)
        if task is None or task.session_id != session_id:
            raise HTTPException(status_code=404, detail="Task not found.")
        db.delete(task)
        db.commit()
    except OperationalError as exc:
        db.rollback()
        raise _db_unavailable(exc) from None


# --- Conversations ---------------------------------------------------------


def _serialize_conversation(c: Conversation) -> dict:
    return {
        "id": c.id,
        "title": c.title,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


@router.post("/conversations", status_code=201)
def create_conversation(
    body: ConversationCreate,
    session_id: str = Depends(_session_id),
    db: Session = Depends(get_db),
):
    try:
        conv = Conversation(session_id=session_id, title=(body.title or "New conversation")[:200])
        db.add(conv)
        db.commit()
        db.refresh(conv)
    except OperationalError as exc:
        db.rollback()
        raise _db_unavailable(exc) from None
    return _serialize_conversation(conv)


@router.get("/conversations")
def list_conversations(
    session_id: str = Depends(_session_id),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    try:
        rows = db.scalars(
            select(Conversation)
            .where(Conversation.session_id == session_id)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
        ).all()
    except OperationalError as exc:
        raise _db_unavailable(exc) from None
    return {"conversations": [_serialize_conversation(c) for c in rows]}


@router.get("/conversations/{conversation_id}/messages")
def get_messages(
    conversation_id: str,
    session_id: str = Depends(_session_id),
    db: Session = Depends(get_db),
):
    try:
        conv = _conversation_or_404(db, conversation_id, session_id)
        return {
            "conversation": _serialize_conversation(conv),
            "messages": [_serialize_message(m) for m in conv.messages],
        }
    except OperationalError as exc:
        raise _db_unavailable(exc) from None
