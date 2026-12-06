from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ModelInfo:
    id: str
    label: str


@dataclass(frozen=True)
class ChatTurn:
    role: str  # "user" | "assistant" | "system"
    content: str


class LLMError(Exception):
    """Provider-agnostic LLM failure.

    kind is one of: invalid_key, rate_limit, provider_error, network_error
    """

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


@dataclass
class ToolCallSpec:
    id: str
    name: str
    arguments: dict[str, Any]
    # Provider-specific opaque metadata that must be echoed back verbatim on
    # the next request (e.g. Gemini 3 thought_signature). Never logged.
    thought_signature: bytes | None = None


def call_spec_to_dict(c: "ToolCallSpec") -> dict:
    """Serialize a ToolCallSpec for JSON transcript storage.

    thought_signature (provider-specific opaque bytes) is base64-encoded so it
    survives JSON persistence and can be echoed back verbatim.
    """
    import base64

    d = {"id": c.id, "name": c.name, "arguments": c.arguments}
    if c.thought_signature:
        d["thought_signature"] = base64.b64encode(c.thought_signature).decode("ascii")
    return d


@dataclass
class AgentOutcome:
    """Result of one LLM round: either final text or requested tool calls."""

    kind: str  # "text" | "tool_calls"
    text: str | None = None
    calls: list[ToolCallSpec] = field(default_factory=list)


class LLMProvider(Protocol):
    id: str
    name: str
    models: list[ModelInfo]
    default_model: str

    async def complete(
        self, *, model: str, api_key: str, messages: list[ChatTurn]
    ) -> str: ...
