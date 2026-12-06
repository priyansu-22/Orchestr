import json
import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Memory, SessionPrefs
from app.memory.service import CATEGORIES, contains_secret, similarity, tokenize
from app.providers.base import ChatTurn

logger = logging.getLogger("orchestr.memory")

EXTRACTION_PROMPT = """You are a memory extractor for a personal AI assistant named Orchestr.

Given the conversation below, identify information worth remembering LONG-TERM.

Categories:
- profile: stable facts about the user — preferences, role, working style, traits
- episodic: important past events, decisions, experiences
- semantic: knowledge about ongoing projects, goals, interests, relationships between facts
- procedural: how the user prefers Orchestr to perform recurring tasks/workflows

Rules:
- Only extract durable, meaningful information. Ignore small talk, one-off requests, temporary details, and anything already obvious.
- NEVER store secrets: API keys, passwords, tokens, card numbers, credentials.
- Distinguish explicit user statements (source="explicit") from patterns you infer (source="inferred"). Never present an inference as a confirmed fact.
- Do NOT store entire conversations — each memory is one concise fact (max ~300 chars).
- Existing memories are listed with ids. If the conversation corrects, updates, or supersedes one, set action="update" or "supersede" with that id. If the info merely duplicates an existing memory, use action="skip".

Respond with ONLY a JSON object, no prose:
{"memories": [{"action": "add|update|supersede|skip", "id": "<existing id or null>", "category": "profile|episodic|semantic|procedural", "content": "...", "importance": 0.0-1.0, "confidence": 0.0-1.0, "source": "explicit|inferred"}]}
If nothing is worth remembering, return {"memories": []}."""


def auto_memory_enabled(db: Session, session_id: str) -> bool:
    prefs = db.get(SessionPrefs, session_id)
    return prefs.auto_memory if prefs else True


async def extract_memories(
    provider,
    model: str,
    api_key: str,
    turns: list[dict],
    existing: list[Memory],
) -> list[dict]:
    """Ask the LLM for memory candidates. Returns parsed candidate dicts."""
    convo_lines = [
        f"{t['role'].upper()}: {t['content'][:2000]}" for t in turns[-12:]
    ]
    existing_lines = [f"{m.id} [{m.category}] {m.content[:200]}" for m in existing[:50]]

    prompt = (
        EXTRACTION_PROMPT
        + "\n\nEXISTING MEMORIES:\n"
        + ("\n".join(existing_lines) if existing_lines else "(none)")
        + "\n\nCONVERSATION:\n"
        + "\n".join(convo_lines)
    )
    raw = await provider.complete(
        model=model,
        api_key=api_key,
        messages=[ChatTurn(role="user", content=prompt)],
    )
    return _parse_candidates(raw)


def _parse_candidates(raw: str) -> list[dict]:
    text = raw.strip()
    # Tolerate markdown fences
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return []
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return []
    items = data.get("memories")
    return items if isinstance(items, list) else []


def _clamp(v, default=0.5) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, f))


def _candidate_content(c: dict) -> str | None:
    content = str(c.get("content") or "").strip()
    if not content or len(content) > 1000:
        return None
    if contains_secret(content):
        logger.info("Rejected memory candidate containing secret-like content")
        return None
    return content


def _find_similar(db: Session, session_id: str, content: str, category: str):
    """Best active-memory match by token similarity; same category counts double."""
    rows = db.scalars(
        select(Memory).where(
            Memory.session_id == session_id, Memory.status == "active"
        )
    ).all()
    best, best_score = None, 0.0
    for m in rows:
        sim = similarity(content, m.content)
        if m.category == category:
            sim *= 1.25
        if sim > best_score:
            best, best_score = m, sim
    return best if best_score >= 0.55 else None


def apply_candidates(
    db: Session,
    session_id: str,
    conversation_id: str,
    candidates: list[dict],
) -> int:
    """Persist validated candidates with dedupe/conflict handling. Returns count."""
    applied = 0
    for c in candidates:
        action = str(c.get("action") or "add").lower()
        if action == "skip":
            continue

        content = _candidate_content(c)
        if content is None:
            continue

        category = str(c.get("category") or "semantic").lower()
        if category not in CATEGORIES:
            category = "semantic"
        importance = _clamp(c.get("importance"))
        confidence = _clamp(c.get("confidence"))
        source = "explicit" if c.get("source") == "explicit" else "inferred"

        # Update / supersede an explicitly referenced memory (session-scoped).
        target = None
        if c.get("id"):
            target = db.scalar(
                select(Memory).where(
                    Memory.id == str(c["id"]),
                    Memory.session_id == session_id,
                )
            )

        if action in ("update", "supersede") and target is not None:
            if action == "supersede":
                target.status = "superseded"
                db.add(
                    Memory(
                        session_id=session_id,
                        category=category,
                        content=content,
                        importance=importance,
                        confidence=confidence,
                        source=source,
                        source_conversation_id=conversation_id,
                    )
                )
            else:
                target.content = content
                target.category = category
                target.importance = max(target.importance, importance)
                target.confidence = max(target.confidence, confidence)
                if source == "explicit":
                    target.source = "explicit"
            applied += 1
            continue

        if action == "supersede":
            # No valid target — treat as a normal add.
            action = "add"

        # Dedupe: high similarity to an active memory → update it instead.
        similar = _find_similar(db, session_id, content, category)
        if similar is not None:
            similar.content = content if similarity(content, similar.content) >= 0.75 else similar.content
            similar.importance = max(similar.importance, importance)
            similar.confidence = max(similar.confidence, confidence)
            if source == "explicit":
                similar.source = "explicit"
            applied += 1
            continue

        db.add(
            Memory(
                session_id=session_id,
                category=category,
                content=content,
                importance=importance,
                confidence=confidence,
                source=source,
                source_conversation_id=conversation_id,
            )
        )
        applied += 1

    db.commit()
    return applied


async def run_extraction_background(
    *,
    session_id: str,
    conversation_id: str,
    provider_id: str,
    model: str,
    api_key: str,
    turns: list[dict],
) -> None:
    """Post-response extraction. Never raises — failures are logged only."""
    from app.database import SessionLocal
    from app.providers import get_provider

    try:
        provider = get_provider(provider_id)
        if provider is None or not api_key:
            return
        db = SessionLocal()
        try:
            if not auto_memory_enabled(db, session_id):
                return
            existing = db.scalars(
                select(Memory).where(
                    Memory.session_id == session_id, Memory.status == "active"
                )
            ).all()
            candidates = await extract_memories(
                provider, model, api_key, turns, existing
            )
            if candidates:
                apply_candidates(db, session_id, conversation_id, candidates)
        finally:
            db.close()
    except Exception:
        logger.warning("Memory extraction failed", exc_info=True)
