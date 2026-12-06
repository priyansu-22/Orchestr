from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.orm import Session


@dataclass
class ToolContext:
    session_id: str
    conversation_id: str | None
    db: Session
    provider_id: str = ""
    model: str = ""
    api_key: str = ""  # request-scoped only; never persisted
    specialist_calls: int = 0  # per-turn delegation counter


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict  # JSON Schema for arguments
    permission: str  # "read" | "write" | "destructive"
    handler: Any  # async (args: dict, ctx: ToolContext) -> dict


@dataclass
class ToolExecution:
    ok: bool
    result: dict = field(default_factory=dict)
    error: str | None = None
    summary: str = ""


class ToolHandler(Protocol):
    async def __call__(self, args: dict, ctx: ToolContext) -> dict: ...
