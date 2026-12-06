import json
import logging
import re
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Plan, PlanStep
from app.providers.base import ChatTurn
from app.tools.registry import get as get_tool

logger = logging.getLogger("orchestr.planner")

MAX_STEPS = 12

PLANNING_PROMPT = """You are Orchestr's planning engine. Turn the user's goal into a structured, executable plan.

Respond with ONLY a JSON object, no prose:
{
  "title": "short plan title",
  "description": "one-paragraph user-friendly explanation of the plan",
  "deadline": "ISO 8601 datetime or null",
  "steps": [
    {
      "description": "concrete actionable step",
      "depends_on": [<0-based indexes of earlier steps this depends on>],
      "tool_name": "<optional: one of the available tools, or null>",
      "arguments": {<optional JSON arguments for the tool>},
      "priority": "low|medium|high"
    }
  ]
}

Rules:
- 3 to {max_steps} steps, ordered so dependencies only reference earlier steps.
- Each step must be a single actionable unit.
- Only set tool_name when a step is clearly a tool action (e.g. create a task, check the time, do arithmetic). Otherwise null — the executor will decide at runtime.
- depends_on must only contain indexes smaller than the step's own index.
"""


def _parse_plan_json(raw: str) -> dict | None:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _valid_tool_name(name) -> str | None:
    if not name:
        return None
    tool = get_tool(str(name))
    return tool.name if tool else None


def _parse_deadline(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


async def generate_plan(
    provider,
    model: str,
    api_key: str,
    goal: str,
    tool_names: list[str],
) -> dict | None:
    prompt = (
        PLANNING_PROMPT.format(max_steps=MAX_STEPS)
        + "\n\nAvailable tools: "
        + (", ".join(tool_names) if tool_names else "none")
        + "\n\nGOAL:\n"
        + goal
    )
    raw = await provider.complete(
        model=model,
        api_key=api_key,
        messages=[ChatTurn(role="user", content=prompt)],
    )
    return _parse_plan_json(raw)


def create_plan_from_data(db: Session, session_id: str, data: dict, goal: str = "") -> Plan:
    """Persist a validated plan dict as Plan + PlanStep rows."""
    steps_raw = data.get("steps")
    if not isinstance(steps_raw, list) or not steps_raw:
        raise ValueError("plan has no steps")
    steps_raw = steps_raw[:MAX_STEPS]

    plan = Plan(
        session_id=session_id,
        title=str(data.get("title") or goal or "Untitled plan")[:300],
        description=str(data.get("description") or "")[:4000],
        deadline=_parse_deadline(data.get("deadline")),
        status="pending",
    )
    db.add(plan)
    db.flush()

    for i, s in enumerate(steps_raw):
        if not isinstance(s, dict):
            continue
        desc = str(s.get("description") or "").strip()
        if not desc:
            continue
        deps = s.get("depends_on")
        clean_deps = sorted(
            {int(d) for d in deps if isinstance(d, (int, float)) and 0 <= int(d) < i}
        ) if isinstance(deps, list) else []
        db.add(
            PlanStep(
                plan_id=plan.id,
                description=desc[:1000],
                step_order=i,
                depends_on=clean_deps or None,
                tool_name=_valid_tool_name(s.get("tool_name")),
                tool_arguments=s.get("arguments") if isinstance(s.get("arguments"), dict) else None,
            )
        )
    db.commit()
    db.refresh(plan)
    return plan


async def plan_goal(
    db: Session,
    session_id: str,
    provider,
    model: str,
    api_key: str,
    goal: str,
) -> Plan:
    """Full planning flow: LLM generates, we validate and persist."""
    from app.tools.registry import all_tools

    data = await generate_plan(
        provider,
        model,
        api_key,
        goal,
        [t.name for t in all_tools()],
    )
    if data is None:
        raise ValueError("The model did not return a valid plan. Try rephrasing your goal.")
    plan = create_plan_from_data(db, session_id, data, goal=goal)
    return plan
