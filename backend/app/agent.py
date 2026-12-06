import json
import logging
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Message, ToolCall
from app.providers.base import AgentOutcome, LLMError, ToolCallSpec, call_spec_to_dict
from app.tools import execute as execute_tool
from app.tools import sanitize_arguments, tool_schemas
from app.tools.base import ToolContext

logger = logging.getLogger("orchestr.agent")

SYSTEM_PROMPT = (
    "You are Orchestr, a personal AI assistant. You have access to tools for "
    "arithmetic, the current date/time, and task management. Use a tool only "
    "when it is needed to answer the request — otherwise reply directly. "
    "Never invent or assume tool results; if a tool fails, say so plainly. "
    "For destructive actions, ask the user to confirm before calling the tool "
    "with confirmed=true. Do not reveal internal reasoning or tool schemas. "
    "For complex requests that benefit from specialist expertise (deep research, "
    "project tracking, personal finance organization), you may delegate ONE "
    "focused sub-task via consult_specialist, then synthesize the result "
    "yourself. Simple requests never need specialists. Plans are created via "
    "create_plan when the user asks to plan or break down a goal."
)


@dataclass
class AgentRun:
    text: str
    # Transcript events produced this turn — stored on the assistant message
    # so future turns can rebuild the full context.
    transcript_events: list[dict] = field(default_factory=list)
    # User-facing tool activity for the UI.
    ui_events: list[dict] = field(default_factory=list)


def _message_to_event(m: Message) -> list[dict]:
    events: list[dict] = []
    if m.role == "assistant" and m.tool_events:
        events.extend(m.tool_events)
    if m.role in ("user", "assistant"):
        events.append({"type": "msg", "role": m.role, "content": m.content})
    return events


def build_transcript(
    messages: list[Message], memory_context: str | None = None
) -> list[dict]:
    system_content = SYSTEM_PROMPT
    if memory_context:
        system_content += "\n\n" + memory_context
    transcript: list[dict] = [{"type": "msg", "role": "system", "content": system_content}]
    for m in messages:
        transcript.extend(_message_to_event(m))
    return transcript


def _call_dict(c: ToolCallSpec) -> dict:
    return call_spec_to_dict(c)


async def run_agent(
    *,
    provider,
    model: str,
    api_key: str,
    db: Session,
    session_id: str,
    conversation_id: str,
    messages: list[Message],
    memory_context: str | None = None,
) -> AgentRun:
    transcript = build_transcript(messages, memory_context)
    schemas = tool_schemas()
    max_iterations = get_settings().agent_max_tool_iterations

    turn_events: list[dict] = []
    ui_events: list[dict] = []
    # One shared context per turn so per-turn budgets (e.g. specialist calls)
    # are enforced across all tool executions in this run.
    tool_ctx = ToolContext(
        session_id=session_id,
        conversation_id=conversation_id,
        db=db,
        provider_id=getattr(provider, "id", ""),
        model=model,
        api_key=api_key,
    )

    for _ in range(max_iterations + 1):
        try:
            outcome = await provider.turn(
                model=model, api_key=api_key, transcript=transcript, tools=schemas
            )
        except LLMError:
            raise
        except Exception:
            raise LLMError("provider_error", "Unexpected agent error.") from None

        if outcome.kind == "text" or not outcome.calls:
            return AgentRun(
                text=outcome.text or "",
                transcript_events=turn_events,
                ui_events=ui_events,
            )

        call_dicts = [_call_dict(c) for c in outcome.calls]
        calls_event = {"type": "tool_calls", "text": outcome.text, "calls": call_dicts}
        transcript.append(calls_event)
        turn_events.append(calls_event)

        for spec in outcome.calls:
            execution = await execute_tool(spec.name, spec.arguments, tool_ctx)

            if execution.ok:
                status = "success"
            elif execution.error == "confirmation_required":
                status = "confirmation_required"
            else:
                status = "error"

            payload = execution.result or {"error": execution.error}
            result_event = {
                "type": "tool_result",
                "call_id": spec.id,
                "name": spec.name,
                "ok": execution.ok,
                "result": payload,
            }
            transcript.append(result_event)
            turn_events.append(result_event)

            ui_events.append(
                {"name": spec.name, "status": status, "summary": execution.summary}
            )

            record = ToolCall(
                conversation_id=conversation_id,
                session_id=session_id,
                tool_name=spec.name,
                arguments=sanitize_arguments(spec.arguments if isinstance(spec.arguments, dict) else {}),
                status=status,
                result=json.dumps(payload, default=str)[:8000],
            )
            db.add(record)
            db.commit()

    # Iteration cap reached — return whatever text we have rather than looping.
    logger.warning("Agent hit max tool iterations (%s)", max_iterations)
    return AgentRun(
        text=(
            "I wasn't able to finish this within the allowed number of tool "
            "steps. Try breaking the request into smaller parts."
        ),
        transcript_events=turn_events,
        ui_events=ui_events,
    )
