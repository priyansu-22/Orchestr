import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ApprovalRequest, Plan, PlanStep, ToolCall
from app.planning import launch, plan_goal, resolve_approval, stop
from app.planning.engine import plan_is_running
from app.providers import get_provider

logger = logging.getLogger("orchestr.api")

router = APIRouter(prefix="/api")


# --- Schemas ------------------------------------------------------------------


class ByokBody(BaseModel):
    provider: str | None = Field(default=None, max_length=50)
    model: str | None = Field(default=None, max_length=100)
    api_key: str | None = Field(default=None, max_length=500)


class PlanCreate(ByokBody):
    goal: str = Field(min_length=3, max_length=4000)


class PlanPatch(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    deadline: datetime | None = None


class StepCreate(BaseModel):
    description: str = Field(min_length=1, max_length=1000)
    depends_on: list[int] | None = None
    tool_name: str | None = Field(default=None, max_length=50)


class StepPatch(BaseModel):
    description: str | None = Field(default=None, max_length=1000)
    status: str | None = Field(default=None, pattern="^(pending|completed|failed|skipped)$")


class ApprovalBody(ByokBody):
    pass


# --- Helpers ------------------------------------------------------------------


def _session_id(x_session_id: str | None = Header(default=None)) -> str:
    if not x_session_id or len(x_session_id) > 64:
        raise HTTPException(status_code=400, detail="Missing or invalid session id.")
    return x_session_id


def _plan_or_404(db: Session, plan_id: str, session_id: str) -> Plan:
    plan = db.get(Plan, plan_id)
    if plan is None or plan.session_id != session_id:
        raise HTTPException(status_code=404, detail="Plan not found.")
    return plan


def _db_err(exc: OperationalError) -> HTTPException:
    logger.warning("Database unavailable: %s", type(exc).__name__)
    return HTTPException(
        status_code=503,
        detail={"code": "database_unavailable", "message": "Database is not reachable."},
    )


def _serialize_step(s: PlanStep) -> dict:
    return {
        "id": s.id,
        "plan_id": s.plan_id,
        "description": s.description,
        "status": s.status,
        "step_order": s.step_order,
        "depends_on": s.depends_on,
        "tool_name": s.tool_name,
        "result": s.result,
        "error": s.error,
        "attempts": s.attempts,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "completed_at": s.completed_at.isoformat() if s.completed_at else None,
    }


def _serialize_plan(p: Plan, with_steps: bool = False) -> dict:
    steps = list(p.steps)
    done = sum(1 for s in steps if s.status == "completed")
    out = {
        "id": p.id,
        "title": p.title,
        "description": p.description,
        "status": p.status,
        "deadline": p.deadline.isoformat() if p.deadline else None,
        "steps_total": len(steps),
        "steps_completed": done,
        "steps_failed": sum(1 for s in steps if s.status == "failed"),
        "running": plan_is_running(p.id),
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }
    if with_steps:
        out["steps"] = [_serialize_step(s) for s in steps]
    return out


def _serialize_approval(a: ApprovalRequest) -> dict:
    return {
        "id": a.id,
        "plan_id": a.plan_id,
        "step_id": a.step_id,
        "tool_name": a.tool_name,
        "arguments": a.arguments,
        "status": a.status,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
    }


def _require_byok(body: ByokBody) -> tuple[str, str, str]:
    if not (body.provider and body.model and body.api_key and len(body.api_key) >= 8):
        raise HTTPException(
            status_code=400,
            detail={"code": "byok_required", "message": "provider, model and api_key are required."},
        )
    if get_provider(body.provider) is None:
        raise HTTPException(status_code=400, detail="Unknown provider.")
    return body.provider, body.model, body.api_key


# --- Plans --------------------------------------------------------------------


@router.post("/plans", status_code=201)
async def create_plan(body: PlanCreate, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    provider_id, model, api_key = _require_byok(body)
    provider = get_provider(provider_id)
    try:
        plan = await plan_goal(db, session_id, provider, model, api_key, body.goal)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None
    return _serialize_plan(plan, with_steps=True)


@router.get("/plans")
def list_plans(session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        rows = db.scalars(
            select(Plan)
            .where(Plan.session_id == session_id)
            .order_by(Plan.updated_at.desc())
            .limit(100)
        ).all()
    except OperationalError as exc:
        raise _db_err(exc) from None
    return {"plans": [_serialize_plan(p) for p in rows]}


@router.get("/plans/{plan_id}")
def get_plan(plan_id: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        plan = _plan_or_404(db, plan_id, session_id)
        pending = db.scalars(
            select(ApprovalRequest).where(
                ApprovalRequest.plan_id == plan_id,
                ApprovalRequest.status == "pending",
            )
        ).all()
        out = _serialize_plan(plan, with_steps=True)
        out["pending_approvals"] = [_serialize_approval(a) for a in pending]
        return out
    except OperationalError as exc:
        raise _db_err(exc) from None


@router.patch("/plans/{plan_id}")
def update_plan(
    plan_id: str, body: PlanPatch, session_id: str = Depends(_session_id), db: Session = Depends(get_db)
):
    try:
        plan = _plan_or_404(db, plan_id, session_id)
        if body.title is not None:
            plan.title = body.title[:300]
        if body.description is not None:
            plan.description = body.description[:4000]
        if body.deadline is not None:
            plan.deadline = body.deadline
        db.commit()
        db.refresh(plan)
        return _serialize_plan(plan, with_steps=True)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


@router.post("/plans/{plan_id}/cancel")
def cancel_plan(plan_id: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        plan = _plan_or_404(db, plan_id, session_id)
        stop(plan_id)
        plan.status = "cancelled"
        db.commit()
        return _serialize_plan(plan, with_steps=True)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


# --- Execution control ---------------------------------------------------------


@router.post("/plans/{plan_id}/start")
async def start_plan(plan_id: str, body: ByokBody, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        plan = _plan_or_404(db, plan_id, session_id)
    except OperationalError as exc:
        raise _db_err(exc) from None
    if plan.status in ("running",):
        raise HTTPException(status_code=409, detail="Plan is already running.")
    if plan.status == "cancelled":
        raise HTTPException(status_code=400, detail="Plan was cancelled.")
    provider_id, model, api_key = _require_byok(body)
    plan.status = "running"
    db.commit()
    await launch(plan_id, session_id, provider_id, model, api_key)
    return _serialize_plan(plan)


@router.post("/plans/{plan_id}/pause")
def pause_plan(plan_id: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        plan = _plan_or_404(db, plan_id, session_id)
        if plan.status == "running":
            stop(plan_id)
            plan.status = "paused"
            db.commit()
        return _serialize_plan(plan)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


@router.post("/plans/{plan_id}/resume")
async def resume_plan(plan_id: str, body: ByokBody, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        plan = _plan_or_404(db, plan_id, session_id)
    except OperationalError as exc:
        raise _db_err(exc) from None
    if plan.status not in ("paused", "failed", "pending", "waiting_for_approval"):
        raise HTTPException(status_code=400, detail=f"Cannot resume a plan in status '{plan.status}'.")
    provider_id, model, api_key = _require_byok(body)
    # reset steps stuck in running from an interrupted run
    for s in plan.steps:
        if s.status == "running":
            s.status = "pending"
            s.started_at = None
    plan.status = "running"
    db.commit()
    await launch(plan_id, session_id, provider_id, model, api_key)
    return _serialize_plan(plan)


@router.post("/plans/{plan_id}/retry")
async def retry_plan(plan_id: str, body: ByokBody, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        plan = _plan_or_404(db, plan_id, session_id)
    except OperationalError as exc:
        raise _db_err(exc) from None
    failed = [s for s in plan.steps if s.status == "failed"]
    if not failed:
        raise HTTPException(status_code=400, detail="No failed steps to retry.")
    provider_id, model, api_key = _require_byok(body)
    for s in failed:
        s.status = "pending"
        s.error = None
        s.attempts = 0
    plan.status = "running"
    db.commit()
    await launch(plan_id, session_id, provider_id, model, api_key)
    return _serialize_plan(plan, with_steps=True)


# --- Steps ---------------------------------------------------------------------


@router.post("/plans/{plan_id}/steps", status_code=201)
def add_step(plan_id: str, body: StepCreate, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        plan = _plan_or_404(db, plan_id, session_id)
        if plan.status in ("running", "completed", "cancelled"):
            raise HTTPException(status_code=400, detail=f"Cannot add steps to a {plan.status} plan.")
        max_order = max((s.step_order for s in plan.steps), default=-1)
        step = PlanStep(
            plan_id=plan.id,
            description=body.description,
            step_order=max_order + 1,
            depends_on=sorted({d for d in (body.depends_on or []) if 0 <= d <= max_order}) or None,
            tool_name=body.tool_name,
        )
        db.add(step)
        db.commit()
        db.refresh(step)
        return _serialize_step(step)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


@router.patch("/plans/steps/{step_id}")
def update_step(step_id: str, body: StepPatch, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        step = db.get(PlanStep, step_id)
        if step is None:
            raise HTTPException(status_code=404, detail="Step not found.")
        plan = _plan_or_404(db, step.plan_id, session_id)
        if body.description is not None:
            step.description = body.description[:1000]
        if body.status is not None:
            step.status = body.status
        db.commit()
        db.refresh(step)
        return _serialize_step(step)
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


@router.delete("/plans/steps/{step_id}", status_code=204)
def delete_step(step_id: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        step = db.get(PlanStep, step_id)
        if step is None:
            raise HTTPException(status_code=404, detail="Step not found.")
        _plan_or_404(db, step.plan_id, session_id)
        db.delete(step)
        db.commit()
    except OperationalError as exc:
        db.rollback()
        raise _db_err(exc) from None


# --- Approvals ------------------------------------------------------------------


@router.get("/approvals")
def list_approvals(session_id: str = Depends(_session_id), status: str = "pending", db: Session = Depends(get_db)):
    try:
        stmt = select(ApprovalRequest).where(ApprovalRequest.session_id == session_id)
        if status != "all":
            stmt = stmt.where(ApprovalRequest.status == status)
        rows = db.scalars(stmt.order_by(ApprovalRequest.created_at.desc()).limit(100)).all()
    except OperationalError as exc:
        raise _db_err(exc) from None
    return {"approvals": [_serialize_approval(a) for a in rows]}


@router.post("/approvals/{approval_id}/approve")
async def approve(approval_id: str, body: ApprovalBody, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    provider_id, model, api_key = _require_byok(body)
    try:
        req = await resolve_approval(approval_id, session_id, True, provider_id, model, api_key)
    except LookupError:
        raise HTTPException(status_code=404, detail="Approval not found.") from None
    return _serialize_approval(req)


@router.post("/approvals/{approval_id}/reject")
async def reject(approval_id: str, body: ApprovalBody, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    provider_id, model, api_key = _require_byok(body)
    try:
        req = await resolve_approval(approval_id, session_id, False, provider_id, model, api_key)
    except LookupError:
        raise HTTPException(status_code=404, detail="Approval not found.") from None
    return _serialize_approval(req)


# --- History ---------------------------------------------------------------------


@router.get("/plans/{plan_id}/history")
def plan_history(plan_id: str, session_id: str = Depends(_session_id), db: Session = Depends(get_db)):
    try:
        plan = _plan_or_404(db, plan_id, session_id)
        approvals = db.scalars(
            select(ApprovalRequest).where(ApprovalRequest.plan_id == plan_id).order_by(ApprovalRequest.created_at)
        ).all()
        tool_calls = db.scalars(
            select(ToolCall).where(ToolCall.plan_id == plan_id).order_by(ToolCall.created_at)
        ).all()
        return {
            "plan": _serialize_plan(plan, with_steps=True),
            "approvals": [_serialize_approval(a) for a in approvals],
            "tool_calls": [
                {
                    "id": t.id,
                    "tool_name": t.tool_name,
                    "arguments": t.arguments,
                    "status": t.status,
                    "result": t.result,
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                }
                for t in tool_calls
            ],
        }
    except OperationalError as exc:
        raise _db_err(exc) from None
