import asyncio
import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models import ApprovalRequest, Plan, PlanStep, ToolCall
from app.providers.base import LLMError, call_spec_to_dict
from app.tools.base import ToolContext
from app.tools.registry import execute as execute_tool
from app.tools.registry import get as get_tool
from app.tools.registry import sanitize_arguments, tool_schemas

logger = logging.getLogger("orchestr.engine")

STEP_SYSTEM_PROMPT = (
    "You are executing one step of a structured plan for Orchestr, a personal AI "
    "assistant. Complete the step using the available tools when needed, then "
    "give a concise user-facing summary of what was accomplished. Do not reveal "
    "internal reasoning. If a step cannot be completed, explain why briefly."
)

# plan_id -> asyncio.Task, guards against concurrent execution of the same plan
_running: dict[str, asyncio.Task] = {}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def plan_is_running(plan_id: str) -> bool:
    task = _running.get(plan_id)
    return task is not None and not task.done()


async def launch(plan_id: str, session_id: str, provider_id: str, model: str, api_key: str) -> None:
    """Start (or restart) background execution for a plan."""
    if plan_is_running(plan_id):
        return
    task = asyncio.create_task(
        run_engine(plan_id, session_id, provider_id, model, api_key),
        name=f"plan-{plan_id}",
    )
    _running[plan_id] = task
    task.add_done_callback(lambda _t: _running.pop(plan_id, None))


def stop(plan_id: str) -> None:
    task = _running.get(plan_id)
    if task and not task.done():
        task.cancel()


# --- Eligibility -------------------------------------------------------------


def _step_by_order(plan: Plan, order: int) -> PlanStep | None:
    for s in plan.steps:
        if s.step_order == order:
            return s
    return None


def _deps_satisfied(step: PlanStep, plan: Plan) -> bool:
    for dep in step.depends_on or []:
        dep_step = _step_by_order(plan, dep)
        if dep_step is None or dep_step.status != "completed":
            return False
    return True


def _eligible_steps(plan: Plan) -> list[PlanStep]:
    return sorted(
        [s for s in plan.steps if s.status == "pending" and _deps_satisfied(s, plan)],
        key=lambda s: s.step_order,
    )


def _mark_blocked(plan: Plan) -> None:
    """Skip steps whose dependencies permanently failed."""
    for s in plan.steps:
        if s.status != "pending":
            continue
        for dep in s.depends_on or []:
            dep_step = _step_by_order(plan, dep)
            if dep_step is not None and dep_step.status == "failed":
                s.status = "skipped"
                s.error = "Skipped: a dependency failed."
                break


def _finalize_if_done(plan: Plan) -> bool:
    statuses = {s.status for s in plan.steps}
    if statuses & {"pending", "running"}:
        return False
    plan.status = "failed" if "failed" in statuses else "completed"
    return True


# --- Step execution ----------------------------------------------------------


def _record_tool_call(
    db: Session,
    plan: Plan,
    step: PlanStep,
    name: str,
    arguments: dict,
    status: str,
    result,
) -> None:
    db.add(
        ToolCall(
            plan_id=plan.id,
            session_id=plan.session_id,
            tool_name=name,
            arguments=sanitize_arguments(arguments),
            status=status,
            result=json.dumps(result, default=str)[:8000] if result is not None else None,
        )
    )
    db.commit()


def _step_context(plan: Plan, step: PlanStep) -> str:
    done = [s for s in plan.steps if s.status == "completed" and s.result]
    prior = "\n".join(f"- Step {s.step_order + 1}: {s.result[:400]}" for s in done[-6:])
    return (
        f"PLAN: {plan.title}\n{plan.description}\n\n"
        f"CURRENT STEP ({step.step_order + 1}): {step.description}\n\n"
        f"COMPLETED PRIOR STEPS:\n{prior or '(none)'}"
    )


async def _execute_bound_tool(
    step: PlanStep, db: Session, plan: Plan, provider_id: str, model: str
) -> str | ApprovalRequest:
    """Direct tool execution for steps with a planner-bound tool."""
    args = dict(step.tool_arguments or {})
    # destructive tools route through approval
    tool = get_tool(step.tool_name)
    if tool and tool.permission == "destructive" and args.get("confirmed") is not True:
        req = ApprovalRequest(
            plan_id=plan.id,
            step_id=step.id,
            session_id=plan.session_id,
            tool_name=step.tool_name,
            arguments=args,
            status="pending",
            context={"direct": True},
        )
        db.add(req)
        db.commit()
        return req

    execution = await execute_tool(
        step.tool_name, args, ToolContext(session_id=plan.session_id, conversation_id=None, db=db)
    )
    _record_tool_call(
        db, plan, step, step.tool_name, args,
        "success" if execution.ok else "error",
        execution.result or {"error": execution.error},
    )
    if not execution.ok:
        raise RuntimeError(execution.error or "tool failed")
    return str(execution.result.get("summary") or execution.summary or "done")


async def _llm_step_loop(
    plan: Plan,
    step: PlanStep,
    provider,
    model: str,
    api_key: str,
    db: Session,
    transcript: list[dict] | None = None,
) -> tuple[str, list[dict]] | ApprovalRequest:
    """Run the mini agent loop for one step. Returns (result_text, events) or an ApprovalRequest."""
    if transcript is None:
        transcript = [
            {"type": "msg", "role": "system", "content": STEP_SYSTEM_PROMPT},
            {"type": "msg", "role": "user", "content": _step_context(plan, step)},
        ]
    schemas = tool_schemas()
    events: list[dict] = []

    for _ in range(get_settings().plan_step_max_tool_iterations):
        outcome = await provider.turn(
            model=model, api_key=api_key, transcript=transcript, tools=schemas
        )
        if outcome.kind == "text" or not outcome.calls:
            return (outcome.text or "Step completed.", events)

        call_dicts = [call_spec_to_dict(c) for c in outcome.calls]
        transcript.append({"type": "tool_calls", "text": outcome.text, "calls": call_dicts})
        events.append({"type": "tool_calls", "text": outcome.text, "calls": call_dicts})

        for spec in outcome.calls:
            # destructive tools always require approval
            tool = get_tool(spec.name)
            destructive = tool is not None and tool.permission == "destructive"
            if destructive and spec.arguments.get("confirmed") is not True:
                req = ApprovalRequest(
                    plan_id=plan.id,
                    step_id=step.id,
                    session_id=plan.session_id,
                    tool_name=spec.name,
                    arguments=spec.arguments,
                    status="pending",
                    context={
                        "transcript": transcript,
                        "step_order": step.step_order,
                        "events": events,
                        "provider_id": getattr(provider, "id", None),
                        "model": model,
                    },
                )
                db.add(req)
                db.commit()
                return req

            execution = await execute_tool(
                spec.name,
                spec.arguments,
                ToolContext(
                    session_id=plan.session_id,
                    conversation_id=None,
                    db=db,
                    provider_id=getattr(provider, "id", ""),
                    model=model,
                    api_key=api_key,
                ),
            )
            status = "success" if execution.ok else (
                "confirmation_required" if execution.error == "confirmation_required" else "error"
            )
            payload = execution.result or {"error": execution.error}
            result_event = {
                "type": "tool_result",
                "call_id": spec.id,
                "name": spec.name,
                "ok": execution.ok,
                "result": payload,
            }
            transcript.append(result_event)
            events.append(result_event)
            _record_tool_call(db, plan, step, spec.name, spec.arguments, status, payload)

    return ("Step completed (tool iteration limit reached).", events)


async def _run_step(
    plan: Plan,
    step: PlanStep,
    provider,
    model: str,
    api_key: str,
    db: Session,
) -> str | ApprovalRequest:
    if step.tool_name:
        return await _execute_bound_tool(step, db, plan, provider_id=getattr(provider, "id", ""), model=model)
    if provider is None:
        raise RuntimeError("API key required to execute this step.")
    return await _llm_step_loop(plan, step, provider, model, api_key, db)


# --- Main engine loop ---------------------------------------------------------


async def run_engine(
    plan_id: str,
    session_id: str,
    provider_id: str,
    model: str,
    api_key: str,
) -> None:
    from app.providers import get_provider

    provider = get_provider(provider_id) if provider_id else None
    # provider may be None for plans whose remaining steps are all tool-bound;
    # steps that need the LLM will fail with a clear error in that case.

    settings = get_settings()
    db = SessionLocal()
    executed_this_run = 0
    try:
        plan = db.scalar(select(Plan).where(Plan.id == plan_id, Plan.session_id == session_id))
        if plan is None:
            return
        plan.status = "running"
        db.commit()

        while True:
            db.refresh(plan)
            if plan.status != "running":
                return  # paused / cancelled / waiting externally

            _mark_blocked(plan)
            db.commit()

            if _finalize_if_done(plan):
                db.commit()
                return

            eligible = _eligible_steps(plan)
            if not eligible:
                # nothing can run right now (deps pending on running? none running in sync engine)
                if _finalize_if_done(plan):
                    db.commit()
                return

            if executed_this_run >= settings.plan_max_steps_per_run:
                return  # leave status=running; resumable

            step = eligible[0]
            step.status = "running"
            step.attempts += 1
            step.started_at = _utcnow()
            step.error = None
            db.commit()

            try:
                outcome = await asyncio.wait_for(
                    _run_step(plan, step, provider, model, api_key, db),
                    timeout=settings.plan_step_timeout_seconds,
                )
            except asyncio.TimeoutError:
                outcome = RuntimeError("step timed out")
            except LLMError as exc:
                outcome = RuntimeError(exc.message)
            except Exception as exc:
                logger.warning("Plan %s step %s failed: %s", plan_id, step.id, type(exc).__name__)
                outcome = RuntimeError(str(exc)[:300])

            if isinstance(outcome, ApprovalRequest):
                plan.status = "waiting_for_approval"
                step.status = "pending"  # will resume after decision
                step.started_at = None
                db.commit()
                return

            if isinstance(outcome, RuntimeError):
                step.error = str(outcome)[:1000]
                if step.attempts < settings.plan_step_max_attempts:
                    step.status = "pending"  # retry
                else:
                    step.status = "failed"
                step.completed_at = _utcnow()
                db.commit()
                executed_this_run += 1
                continue

            step.status = "completed"
            step.result = str(outcome)[:8000]
            step.completed_at = _utcnow()
            db.commit()
            executed_this_run += 1
    except asyncio.CancelledError:
        # pause/cancel path: leave plan in whatever persistent state it had
        try:
            p = db.get(Plan, plan_id)
            if p and p.status == "running":
                p.status = "paused"
                db.commit()
        except Exception:
            pass
        raise
    finally:
        db.close()


# --- Approval resolution -------------------------------------------------------


async def resolve_approval(
    approval_id: str,
    session_id: str,
    approve: bool,
    provider_id: str | None,
    model: str | None,
    api_key: str | None,
) -> ApprovalRequest:
    """Approve or reject a pending action, then resume the plan engine."""
    db = SessionLocal()
    try:
        req = db.scalar(
            select(ApprovalRequest).where(
                ApprovalRequest.id == approval_id,
                ApprovalRequest.session_id == session_id,
            )
        )
        if req is None:
            raise LookupError("approval not found")
        if req.status != "pending":
            return req

        req.status = "approved" if approve else "rejected"
        req.resolved_at = _utcnow()

        plan = db.get(Plan, req.plan_id)
        step = db.get(PlanStep, req.step_id) if req.step_id else None

        if not approve:
            if step is not None:
                step.status = "failed"
                step.error = "Action rejected by user."
                step.completed_at = _utcnow()
            if plan is not None:
                plan.status = "running"
            db.commit()
            if plan is not None:
                await launch(plan.id, plan.session_id, provider_id or "", model or "", api_key or "")
            return req

        # Approved: execute the stored tool call, then continue the step loop.
        context = req.context or {}
        args = dict(req.arguments or {})
        args["confirmed"] = True  # explicit user approval satisfies destructive gate

        execution = await execute_tool(
            req.tool_name,
            args,
            ToolContext(session_id=session_id, conversation_id=None, db=db),
        )
        _record_tool_call(
            db, plan, step, req.tool_name, args,
            "success" if execution.ok else "error",
            execution.result or {"error": execution.error},
        )

        if context.get("direct"):
            # bound-tool step: done
            if step is not None:
                step.status = "completed" if execution.ok else "failed"
                step.result = str((execution.result or {}).get("summary") or "done")[:8000]
                step.error = None if execution.ok else (execution.error or "tool failed")[:1000]
                step.completed_at = _utcnow()
            if plan is not None:
                plan.status = "running"
            db.commit()
            if plan is not None:
                await launch(plan.id, plan.session_id, provider_id or "", model or "", api_key or "")
            return req

        # resume the LLM step loop from the stored transcript
        transcript = list(context.get("transcript") or [])
        transcript.append(
            {
                "type": "tool_result",
                "call_id": f"approved_{req.id}",
                "name": req.tool_name,
                "ok": execution.ok,
                "result": execution.result or {"error": execution.error},
            }
        )
        if step is not None:
            step.status = "running"
            step.started_at = _utcnow()
        if plan is not None:
            plan.status = "running"
        db.commit()

        # Continue the step's LLM loop in background with the caller's key.
        from app.providers import get_provider

        provider = get_provider(provider_id) if provider_id else None
        if provider is not None and api_key:
            asyncio.create_task(
                _resume_step_loop(
                    plan.id,
                    step.id if step else None,
                    plan.session_id,
                    transcript,
                    provider,
                    model or "",
                    api_key,
                    provider_id or "",
                ),
                name=f"plan-resume-{plan.id}",
            )
        return req
    finally:
        db.close()


async def _resume_step_loop(
    plan_id: str,
    step_id: str | None,
    session_id: str,
    transcript: list[dict],
    provider,
    model: str,
    api_key: str,
    provider_id: str,
) -> None:
    """Finish an approved step's LLM loop, then hand back to the plan engine."""
    db = SessionLocal()
    try:
        plan = db.get(Plan, plan_id)
        step = db.get(PlanStep, step_id) if step_id else None
        if plan is None or step is None:
            return
        result = await _llm_step_loop(
            plan, step, provider, model, api_key, db, transcript=transcript
        )
        if isinstance(result, ApprovalRequest):
            plan.status = "waiting_for_approval"
            step.status = "pending"
            db.commit()
            return
        text, _events = result
        step.status = "completed"
        step.result = text[:8000]
        step.completed_at = _utcnow()
        plan.status = "running"
        db.commit()
    except Exception:
        logger.warning("Resume step loop failed for plan %s", plan_id, exc_info=True)
        try:
            p = db.get(Plan, plan_id)
            s = db.get(PlanStep, step_id) if step_id else None
            if p and p.status == "running":
                p.status = "failed"
            if s and s.status == "running":
                s.status = "failed"
                s.error = "Step execution failed after approval."
            db.commit()
        except Exception:
            pass
    finally:
        db.close()
        # continue executing remaining steps with the same BYOK credentials
        await launch(plan_id, session_id, provider_id, model, api_key)
