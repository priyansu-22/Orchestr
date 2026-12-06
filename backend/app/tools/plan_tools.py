import asyncio

from sqlalchemy import select

from app.models import Plan, PlanStep
from app.planning.engine import launch, stop
from app.planning.planner import plan_goal
from app.providers import get_provider
from app.tools.base import Tool, ToolContext


def _plan_dict(p: Plan, steps: list[PlanStep] | None = None) -> dict:
    step_list = steps if steps is not None else list(p.steps)
    done = sum(1 for s in step_list if s.status == "completed")
    return {
        "id": p.id,
        "title": p.title,
        "status": p.status,
        "progress": f"{done}/{len(step_list)} steps completed",
        "deadline": p.deadline.isoformat() if p.deadline else None,
    }


def _find_plan(ctx: ToolContext, plan_id: str | None, title: str | None) -> Plan | None:
    if plan_id:
        p = ctx.db.get(Plan, plan_id)
        return p if p and p.session_id == ctx.session_id else None
    if title:
        return ctx.db.scalar(
            select(Plan)
            .where(Plan.session_id == ctx.session_id, Plan.title.ilike(f"%{title}%"))
            .order_by(Plan.updated_at.desc())
            .limit(1)
        )
    return None


async def create_plan(args: dict, ctx: ToolContext) -> dict:
    goal = str(args.get("goal", "")).strip()
    if not goal:
        raise ValueError("goal is required")
    if not ctx.api_key:
        raise ValueError("No API key available — cannot generate a plan.")
    provider = get_provider(ctx.provider_id)
    if provider is None:
        raise ValueError("Unknown provider for planning.")
    plan = await plan_goal(ctx.db, ctx.session_id, provider, ctx.model, ctx.api_key, goal)
    return {
        "summary": f"Created plan '{plan.title}' with {len(plan.steps)} steps.",
        "plan": _plan_dict(plan),
        "steps": [
            {"order": s.step_order + 1, "description": s.description, "depends_on": s.depends_on}
            for s in plan.steps
        ],
    }


async def list_plans(args: dict, ctx: ToolContext) -> dict:
    rows = ctx.db.scalars(
        select(Plan)
        .where(Plan.session_id == ctx.session_id)
        .order_by(Plan.updated_at.desc())
        .limit(20)
    ).all()
    return {
        "summary": f"{len(rows)} plan(s)",
        "plans": [_plan_dict(p) for p in rows],
    }


async def get_plan(args: dict, ctx: ToolContext) -> dict:
    plan = _find_plan(ctx, args.get("plan_id"), args.get("title"))
    if plan is None:
        raise ValueError("plan not found")
    return {
        "summary": f"Plan '{plan.title}' — {plan.status}",
        "plan": _plan_dict(plan, list(plan.steps)),
        "steps": [
            {
                "order": s.step_order + 1,
                "description": s.description,
                "status": s.status,
                "result": (s.result or "")[:300] or None,
                "error": s.error,
            }
            for s in plan.steps
        ],
    }


async def control_plan(args: dict, ctx: ToolContext) -> dict:
    action = str(args.get("action", "")).strip().lower()
    plan = _find_plan(ctx, args.get("plan_id"), args.get("title"))
    if plan is None:
        raise ValueError("plan not found")

    if action == "pause":
        if plan.status == "running":
            stop(plan.id)
            plan.status = "paused"
            ctx.db.commit()
        return {"summary": f"Paused plan '{plan.title}'.", "plan": _plan_dict(plan)}

    if action == "cancel":
        stop(plan.id)
        plan.status = "cancelled"
        ctx.db.commit()
        return {"summary": f"Cancelled plan '{plan.title}'.", "plan": _plan_dict(plan)}

    if action == "resume":
        if plan.status in ("paused", "failed", "pending"):
            if not ctx.api_key:
                raise ValueError("No API key available — cannot resume execution.")
            plan.status = "running"
            ctx.db.commit()
            await launch(plan.id, plan.session_id, ctx.provider_id, ctx.model, ctx.api_key)
            return {"summary": f"Resumed plan '{plan.title}'.", "plan": _plan_dict(plan)}
        return {"summary": f"Plan '{plan.title}' is {plan.status}; nothing to resume.", "plan": _plan_dict(plan)}

    if action == "retry":
        # reset failed steps and resume
        failed = [s for s in plan.steps if s.status == "failed"]
        if not failed:
            return {"summary": "No failed steps to retry.", "plan": _plan_dict(plan)}
        for s in failed:
            s.status = "pending"
            s.error = None
            s.attempts = 0
        if not ctx.api_key:
            raise ValueError("No API key available — cannot retry execution.")
        plan.status = "running"
        ctx.db.commit()
        await launch(plan.id, plan.session_id, ctx.provider_id, ctx.model, ctx.api_key)
        return {
            "summary": f"Retrying {len(failed)} failed step(s) in '{plan.title}'.",
            "plan": _plan_dict(plan),
        }

    raise ValueError("action must be one of: pause, resume, cancel, retry")


_ID_PROP = {"type": "string", "description": "Plan id, if known."}
_TITLE_PROP = {"type": "string", "description": "Plan title or substring to match.", "maxLength": 200}

TOOLS = [
    Tool(
        name="create_plan",
        description=(
            "Create a structured multi-step plan from a natural-language goal. "
            "Use when the user asks to plan, organize, or break down a goal "
            "into actionable steps."
        ),
        parameters={
            "type": "object",
            "properties": {"goal": {"type": "string", "maxLength": 2000}},
            "required": ["goal"],
        },
        permission="write",
        handler=create_plan,
    ),
    Tool(
        name="list_plans",
        description="List the user's plans with status and progress.",
        parameters={"type": "object", "properties": {}, "required": []},
        permission="read",
        handler=list_plans,
    ),
    Tool(
        name="get_plan",
        description="Get details and step statuses for a specific plan.",
        parameters={
            "type": "object",
            "properties": {"plan_id": _ID_PROP, "title": _TITLE_PROP},
            "required": [],
        },
        permission="read",
        handler=get_plan,
    ),
    Tool(
        name="control_plan",
        description=(
            "Control a plan's execution: pause, resume, cancel, or retry failed steps."
        ),
        parameters={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["pause", "resume", "cancel", "retry"],
                },
                "plan_id": _ID_PROP,
                "title": _TITLE_PROP,
            },
            "required": ["action"],
        },
        permission="write",
        handler=control_plan,
    ),
]
