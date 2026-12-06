from app.memory.service import format_memory_context, retrieve_memories
from app.providers.base import ChatTurn
from app.specialists import get_specialist


async def consult(
    provider,
    model: str,
    api_key: str,
    specialist_id: str,
    task: str,
    context: str,
    db,
    session_id: str,
) -> dict:
    """Run a specialist consultation. Returns a structured result dict."""
    spec = get_specialist(specialist_id)
    if spec is None:
        return {"error": f"Unknown specialist '{specialist_id}'."}

    memories = format_memory_context(
        retrieve_memories(db, session_id, task, limit=5)
    )
    prompt = (
        f"{spec['system']}\n\n"
        f"DELEGATED TASK:\n{task}\n\n"
        f"RELEVANT CONTEXT:\n{context or '(none)'}\n\n"
        f"{memories}"
    )
    text = await provider.complete(
        model=model,
        api_key=api_key,
        messages=[ChatTurn(role="user", content=prompt)],
    )
    return {
        "specialist": specialist_id,
        "specialist_name": spec["name"],
        "result": text,
        "note": "Specialist output — synthesize and verify before presenting to the user.",
    }
