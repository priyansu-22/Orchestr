from sqlalchemy import select

from app.models import Task
from app.tools.base import Tool, ToolContext

VALID_STATUSES = ("todo", "in_progress", "done")


def _task_dict(t: Task) -> dict:
    return {
        "id": t.id,
        "title": t.title,
        "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


def _find_task(db, session_id: str, task_id: str | None, title: str | None):
    if task_id:
        t = db.get(Task, task_id)
        if t and t.session_id == session_id:
            return t
        return None
    if title:
        return db.scalar(
            select(Task)
            .where(Task.session_id == session_id, Task.title.ilike(f"%{title}%"))
            .order_by(Task.created_at.desc())
            .limit(1)
        )
    return None


async def create_task(args: dict, ctx: ToolContext) -> dict:
    title = str(args.get("title", "")).strip()
    if not title:
        raise ValueError("title is required")
    task = Task(session_id=ctx.session_id, title=title[:300], status="todo")
    ctx.db.add(task)
    ctx.db.commit()
    ctx.db.refresh(task)
    return {"summary": f"Created task '{task.title}'", "task": _task_dict(task)}


async def list_tasks(args: dict, ctx: ToolContext) -> dict:
    status = args.get("status")
    stmt = select(Task).where(Task.session_id == ctx.session_id)
    if status in VALID_STATUSES:
        stmt = stmt.where(Task.status == status)
    rows = ctx.db.scalars(stmt.order_by(Task.created_at.desc()).limit(50)).all()
    return {
        "summary": f"{len(rows)} task(s)",
        "tasks": [_task_dict(t) for t in rows],
    }


async def update_task_status(args: dict, ctx: ToolContext) -> dict:
    status = str(args.get("status", "")).strip()
    if status not in VALID_STATUSES:
        raise ValueError(f"status must be one of {VALID_STATUSES}")
    task = _find_task(ctx.db, ctx.session_id, args.get("task_id"), args.get("title"))
    if task is None:
        raise ValueError("task not found")
    task.status = status
    ctx.db.commit()
    return {
        "summary": f"Set '{task.title}' to {status}",
        "task": _task_dict(task),
    }


async def delete_task(args: dict, ctx: ToolContext) -> dict:
    if args.get("confirmed") is not True:
        return {
            "requires_confirmation": True,
            "message": "Deletion requires explicit user confirmation.",
        }
    task = _find_task(ctx.db, ctx.session_id, args.get("task_id"), args.get("title"))
    if task is None:
        raise ValueError("task not found")
    ctx.db.delete(task)
    ctx.db.commit()
    return {"summary": f"Deleted task '{task.title}'", "deleted": task.title}


_ID_PROP = {"type": "string", "description": "Task id, if known."}
_TITLE_PROP = {
    "type": "string",
    "description": "Task title or substring to match.",
    "maxLength": 200,
}

TOOLS = [
    Tool(
        name="create_task",
        description="Create a new task for the user.",
        parameters={
            "type": "object",
            "properties": {"title": {"type": "string", "maxLength": 300}},
            "required": ["title"],
        },
        permission="write",
        handler=create_task,
    ),
    Tool(
        name="list_tasks",
        description="List the user's tasks, optionally filtered by status.",
        parameters={
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": list(VALID_STATUSES),
                    "description": "Optional status filter.",
                }
            },
            "required": [],
        },
        permission="read",
        handler=list_tasks,
    ),
    Tool(
        name="update_task_status",
        description="Update a task's status (todo, in_progress, done).",
        parameters={
            "type": "object",
            "properties": {
                "task_id": _ID_PROP,
                "title": _TITLE_PROP,
                "status": {"type": "string", "enum": list(VALID_STATUSES)},
            },
            "required": ["status"],
        },
        permission="write",
        handler=update_task_status,
    ),
    Tool(
        name="delete_task",
        description=(
            "Permanently delete a task. DESTRUCTIVE: only call after the user "
            "has explicitly confirmed the deletion in conversation."
        ),
        parameters={
            "type": "object",
            "properties": {
                "task_id": _ID_PROP,
                "title": _TITLE_PROP,
                "confirmed": {
                    "type": "boolean",
                    "description": "Must be true — set only after explicit user confirmation.",
                },
            },
            "required": [],
        },
        permission="destructive",
        handler=delete_task,
    ),
]
