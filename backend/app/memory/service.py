import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Memory

CATEGORIES = ("profile", "episodic", "semantic", "procedural")

_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "is", "are", "was", "were", "be",
    "to", "of", "in", "on", "for", "with", "at", "by", "from", "as", "it",
    "its", "that", "this", "my", "i", "me", "we", "you", "your", "do", "does",
    "did", "have", "has", "had", "not", "no", "so", "if", "then", "than",
    "very", "just", "about", "into", "over", "after", "before", "what",
    "when", "where", "which", "who", "how", "all", "any", "can", "will",
}

_TOKEN_RE = re.compile(r"[a-z0-9']+")

_SECRET_RE = re.compile(
    r"(sk-[a-zA-Z0-9_-]{10,}|AIza[0-9A-Za-z_-]{20,}|api[_-]?key\s*[:=]|"
    r"password\s*[:=]|secret\s*[:=]|bearer\s+[a-zA-Z0-9._-]{10,}|"
    r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b)",
    re.I,
)


def tokenize(text: str) -> set[str]:
    tokens = set()
    for t in _TOKEN_RE.findall(text.lower()):
        if t in _STOPWORDS or len(t) <= 2:
            continue
        # crude singularization so "likes"/"like" and "preferences"/"preference" match
        if t.endswith("s") and len(t) > 3 and not t.endswith("ss"):
            t = t[:-1]
        tokens.add(t)
    return tokens


def similarity(a: str, b: str) -> float:
    ta, tb = tokenize(a), tokenize(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def contains_secret(text: str) -> bool:
    return bool(_SECRET_RE.search(text))


@dataclass
class RetrievedMemory:
    id: str
    category: str
    content: str
    importance: float
    confidence: float


def retrieve_memories(
    db: Session, session_id: str, query: str, limit: int = 8
) -> list[RetrievedMemory]:
    """Rank active memories by token overlap + importance/confidence.

    Interface is intentionally isolated so vector/semantic search can replace
    the scoring internals later without touching callers.
    """
    rows = db.scalars(
        select(Memory).where(
            Memory.session_id == session_id, Memory.status == "active"
        )
    ).all()
    if not rows:
        return []

    q_tokens = tokenize(query)
    if not q_tokens:
        # Vague query — return the most important memories.
        rows.sort(key=lambda m: (m.importance, m.confidence), reverse=True)
        return [
            RetrievedMemory(m.id, m.category, m.content, m.importance, m.confidence)
            for m in rows[:limit]
        ]

    scored = []
    for m in rows:
        m_tokens = tokenize(m.content)
        overlap = len(q_tokens & m_tokens)
        if overlap == 0:
            continue
        score = overlap * 2.0 + m.importance * 3.0 + m.confidence * 1.5
        scored.append((score, m))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        RetrievedMemory(m.id, m.category, m.content, m.importance, m.confidence)
        for _, m in scored[:limit]
    ]


def format_memory_context(memories: list[RetrievedMemory]) -> str:
    if not memories:
        return ""
    lines = ["Relevant long-term memories about the user:"]
    for m in memories:
        lines.append(f"- [{m.category}] {m.content}")
    return "\n".join(lines)
