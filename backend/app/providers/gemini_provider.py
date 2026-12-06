import base64

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.providers.base import (
    AgentOutcome,
    ChatTurn,
    LLMError,
    ModelInfo,
    ToolCallSpec,
)

id = "gemini"
name = "Google Gemini"
models = [
    ModelInfo("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite"),
    ModelInfo("gemini-4-hydrogen", "Gemini 4 Hydrogen"),
    ModelInfo("gemini-4-carbon", "Gemini 4 Carbon"),
    ModelInfo("gemini-4-neon", "Gemini 4 Neon"),
]
default_model = "gemini-3.5-flash-lite"

_ROLE_MAP = {"user": "user", "assistant": "model"}

_INVALID_KEY_REASONS = {"API_KEY_INVALID", "API_KEY_EXPIRED", "API_KEY_REVOKED"}


def _error_reason(exc: genai_errors.APIError) -> str | None:
    """Extract the google.rpc.ErrorInfo reason from a genai APIError."""
    details = getattr(exc, "details", None)
    try:
        for d in details["error"]["details"]:
            reason = d.get("reason")
            if reason:
                return reason
    except (TypeError, KeyError, AttributeError):
        pass
    return None


def _safe_detail(exc: genai_errors.APIError, api_key: str) -> str:
    """Build a diagnostic string that cannot leak the API key."""
    code = getattr(exc, "code", None)
    status = getattr(exc, "status", "") or ""
    reason = _error_reason(exc) or ""
    text = str(getattr(exc, "message", "") or "")
    for secret in (api_key,):
        if secret:
            text = text.replace(secret, "***")
    snippet = text[:160].replace("\n", " ")
    parts = [p for p in (f"HTTP {code}" if code else "", status, reason, snippet) if p]
    return "Gemini request failed (" + ": ".join(parts) + ")."


def _raise_mapped(exc: Exception, api_key: str) -> None:
    """Map a google-genai exception to LLMError and raise it.

    Google reports bad keys as HTTP 400 INVALID_ARGUMENT with reason
    API_KEY_INVALID (not 401/403), so the reason must be inspected.
    """
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        reason = _error_reason(exc) or ""
        if code in (401, 403) or reason in _INVALID_KEY_REASONS:
            raise LLMError("invalid_key", "The Gemini API key was rejected.") from None
        if code == 429 or reason == "RESOURCE_EXHAUSTED":
            raise LLMError("rate_limit", "Gemini rate limit reached. Try again shortly.") from None
        if code is not None and code >= 500:
            raise LLMError("provider_error", "Gemini is experiencing issues. Try again later.") from None
        raise LLMError("provider_error", _safe_detail(exc, api_key)) from None
    raise LLMError("provider_error", f"Unexpected error calling Gemini ({type(exc).__name__}).") from None


def _convert(messages: list[ChatTurn]) -> list[types.Content]:
    contents = []
    for m in messages:
        role = _ROLE_MAP.get(m.role, "user")
        if contents and contents[-1].role == role:
            contents[-1].parts.append(types.Part.from_text(text=m.content))
        else:
            contents.append(
                types.Content(role=role, parts=[types.Part.from_text(text=m.content)])
            )
    return contents


async def complete(*, model: str, api_key: str, messages: list[ChatTurn]) -> str:
    client = genai.Client(api_key=api_key)
    try:
        resp = await client.aio.models.generate_content(
            model=model,
            contents=_convert(messages),
            config=types.GenerateContentConfig(
                system_instruction="You are Orchestr, a helpful personal AI assistant."
            ),
        )
        text = resp.text
        if not text:
            raise LLMError("provider_error", "Gemini returned an empty response.")
        return text
    except LLMError:
        raise
    except Exception as exc:
        _raise_mapped(exc, api_key)


# --- Agentic tool calling ---------------------------------------------------


def _native_contents(transcript: list[dict]) -> tuple[str, list[types.Content]]:
    system_parts: list[str] = []
    contents: list[types.Content] = []

    def append(role: str, parts: list[types.Part]) -> None:
        if contents and contents[-1].role == role:
            contents[-1].parts.extend(parts)
        else:
            contents.append(types.Content(role=role, parts=parts))

    for e in transcript:
        t = e["type"]
        if t == "msg":
            if e["role"] == "system":
                system_parts.append(e["content"])
                continue
            role = "user" if e["role"] == "user" else "model"
            append(role, [types.Part.from_text(text=e["content"])])
        elif t == "tool_calls":
            parts = []
            if e.get("text"):
                parts.append(types.Part.from_text(text=e["text"]))
            for c in e["calls"]:
                kwargs = {}
                sig = c.get("thought_signature")
                if sig:
                    # base64-encoded bytes preserved from the original response
                    kwargs["thought_signature"] = base64.b64decode(sig)
                parts.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            name=c["name"], args=c["arguments"] or {}
                        ),
                        **kwargs,
                    )
                )
            append("model", parts)
        elif t == "tool_result":
            append(
                "user",
                [
                    types.Part(
                        function_response=types.FunctionResponse(
                            name=e["name"],
                            response={"result": e["result"]},
                        )
                    )
                ],
            )
    return "\n\n".join(system_parts), contents


def _native_tools(tools: list[dict]) -> list[types.Tool]:
    return [
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name=t["name"],
                    description=t["description"],
                    parameters_json_schema=t["parameters"],
                )
                for t in tools
            ]
        )
    ]


def _spec_from_part(part, index: int) -> ToolCallSpec | None:
    """Convert a response Part with function_call into a ToolCallSpec,
    preserving thought_signature verbatim."""
    fc = getattr(part, "function_call", None)
    if not fc:
        return None
    return ToolCallSpec(
        id=getattr(fc, "id", None) or f"gemini_call_{index}",
        name=fc.name,
        arguments=dict(fc.args) if fc.args else {},
        thought_signature=getattr(part, "thought_signature", None),
    )


async def turn(
    *, model: str, api_key: str, transcript: list[dict], tools: list[dict]
) -> AgentOutcome:
    client = genai.Client(api_key=api_key)
    system, contents = _native_contents(transcript)
    try:
        resp = await client.aio.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system or "You are Orchestr, a helpful personal AI assistant.",
                tools=_native_tools(tools) if tools else None,
            ),
        )
    except LLMError:
        raise
    except Exception as exc:
        _raise_mapped(exc, api_key)

    candidate = resp.candidates[0] if resp.candidates else None
    parts = candidate.content.parts if candidate and candidate.content else []

    calls: list[ToolCallSpec] = []
    texts: list[str] = []
    for i, part in enumerate(parts):
        spec = _spec_from_part(part, i)
        if spec is not None:
            calls.append(spec)
        elif part.text:
            texts.append(part.text)

    if calls:
        return AgentOutcome(kind="tool_calls", text="".join(texts) or None, calls=calls)
    text = "".join(texts) or (resp.text or "")
    if not text:
        raise LLMError("provider_error", "Gemini returned an empty response.")
    return AgentOutcome(kind="text", text=text)
