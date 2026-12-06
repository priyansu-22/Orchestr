from sqlalchemy import select

from app.providers import get_provider
from app.specialists import catalog, get_specialist
from app.specialists.service import consult
from app.tools.base import Tool, ToolContext


async def consult_specialist(args: dict, ctx: ToolContext) -> dict:
    specialist_id = str(args.get("specialist", "")).strip().lower()
    task = str(args.get("task", "")).strip()
    if not task:
        raise ValueError("task is required")
    if get_specialist(specialist_id) is None:
        raise ValueError(f"Unknown specialist '{specialist_id}'. Available: {', '.join(s['id'] for s in catalog())}")
    if not ctx.api_key:
        raise ValueError("No API key available — cannot consult a specialist.")

    # delegation limit: max specialist consultations per user turn
    from app.config import get_settings

    max_calls = get_settings().specialist_max_calls_per_turn
    ctx.specialist_calls = getattr(ctx, "specialist_calls", 0) + 1
    if ctx.specialist_calls > max_calls:
        return {
            "summary": "Specialist consultation limit reached for this turn.",
            "error": "delegation_limit",
        }

    provider = get_provider(ctx.provider_id)
    if provider is None:
        raise ValueError("Unknown provider for specialist consultation.")

    result = await consult(
        provider=provider,
        model=ctx.model,
        api_key=ctx.api_key,
        specialist_id=specialist_id,
        task=task,
        context=str(args.get("context") or "")[:4000],
        db=ctx.db,
        session_id=ctx.session_id,
    )
    if "error" in result:
        raise ValueError(result["error"])
    return {
        "summary": f"{result['specialist_name']} completed the consultation.",
        "specialist": result["specialist"],
        "result": result["result"],
        "note": result["note"],
    }


async def list_specialists(args: dict, ctx: ToolContext) -> dict:
    return {
        "summary": f"{len(catalog())} specialists available",
        "specialists": catalog(),
    }


TOOLS = [
    Tool(
        name="consult_specialist",
        description=(
            "Delegate a complex sub-task to a specialist capability. Specialists "
            "are advisory only — they analyze and return structured findings; "
            "you remain responsible for the final answer and all tool actions. "
            "Use for research, productivity planning, project tracking, or "
            "personal finance organization. Do NOT use for simple requests."
        ),
        parameters={
            "type": "object",
            "properties": {
                "specialist": {
                    "type": "string",
                    "enum": ["research", "productivity", "project", "finance"],
                },
                "task": {
                    "type": "string",
                    "description": "The specific task or question for the specialist.",
                    "maxLength": 3000,
                },
                "context": {
                    "type": "string",
                    "description": "Optional relevant context (conversation excerpt, project details).",
                    "maxLength": 4000,
                },
            },
            "required": ["specialist", "task"],
        },
        permission="read",
        handler=consult_specialist,
    ),
    Tool(
        name="list_specialists",
        description="List available specialist capabilities and their responsibilities.",
        parameters={"type": "object", "properties": {}, "required": []},
        permission="read",
        handler=list_specialists,
    ),
]
