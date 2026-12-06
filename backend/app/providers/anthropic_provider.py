import json

import anthropic

from app.providers.base import (
    AgentOutcome,
    ChatTurn,
    LLMError,
    ModelInfo,
    ToolCallSpec,
)

id = "anthropic"
name = "Anthropic"
models = [
    ModelInfo("claude-haiku-4-5-20251001", "Claude Haiku 4.5"),
    ModelInfo("claude-sonnet-4-5-20250929", "Claude Sonnet 4.5"),
    ModelInfo("claude-opus-4-1-20250805", "Claude Opus 4.1"),
]
default_model = "claude-haiku-4-5-20251001"


def _convert(messages: list[ChatTurn]) -> tuple[str | None, list[dict]]:
    """Split off a leading system turn; Anthropic requires alternating user/assistant."""
    system = None
    turns = []
    for m in messages:
        if m.role == "system" and system is None:
            system = m.content
            continue
        role = "assistant" if m.role == "assistant" else "user"
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"] += "\n\n" + m.content
        else:
            turns.append({"role": role, "content": m.content})
    # Anthropic requires the first message to be from the user
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    return system, turns


async def complete(*, model: str, api_key: str, messages: list[ChatTurn]) -> str:
    client = anthropic.AsyncAnthropic(api_key=api_key, timeout=60.0, max_retries=1)
    system, turns = _convert(messages)
    try:
        resp = await client.messages.create(
            model=model,
            max_tokens=4096,
            system=system or "You are Orchestr, a helpful personal AI assistant.",
            messages=turns,
        )
        text = "".join(block.text for block in resp.content if block.type == "text")
        if not text:
            raise LLMError("provider_error", "Anthropic returned an empty response.")
        return text
    except LLMError:
        raise
    except anthropic.AuthenticationError:
        raise LLMError("invalid_key", "The Anthropic API key was rejected.") from None
    except anthropic.PermissionDeniedError:
        raise LLMError("invalid_key", "The Anthropic API key lacks permission for this model.") from None
    except anthropic.RateLimitError:
        raise LLMError("rate_limit", "Anthropic rate limit reached. Try again shortly.") from None
    except anthropic.APIConnectionError:
        raise LLMError("network_error", "Could not reach Anthropic. Check your connection.") from None
    except anthropic.APIStatusError as exc:
        status = exc.status_code
        if status in (401, 403):
            raise LLMError("invalid_key", "The Anthropic API key was rejected.") from None
        if status == 429:
            raise LLMError("rate_limit", "Anthropic rate limit reached. Try again shortly.") from None
        if status >= 500:
            raise LLMError("provider_error", "Anthropic is experiencing issues. Try again later.") from None
        raise LLMError("provider_error", f"Anthropic request failed (HTTP {status}).") from None
    except Exception:
        raise LLMError("provider_error", "Unexpected error calling Anthropic.") from None


# --- Agentic tool calling ---------------------------------------------------


def _merge_content(a, b):
    """Merge two message contents (str or block list) for same-role adjacency."""
    def as_blocks(c):
        if isinstance(c, str):
            return [{"type": "text", "text": c}]
        return c

    blocks = as_blocks(a) + as_blocks(b)
    if len(blocks) == 1 and blocks[0]["type"] == "text":
        return blocks[0]["text"]
    return blocks


def _native_messages(transcript: list[dict]) -> tuple[str, list[dict]]:
    system_parts: list[str] = []
    msgs: list[dict] = []
    for e in transcript:
        t = e["type"]
        if t == "msg":
            if e["role"] == "system":
                system_parts.append(e["content"])
                continue
            role = "assistant" if e["role"] == "assistant" else "user"
            content = e["content"]
        elif t == "tool_calls":
            role = "assistant"
            blocks = []
            if e.get("text"):
                blocks.append({"type": "text", "text": e["text"]})
            blocks += [
                {"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["arguments"]}
                for c in e["calls"]
            ]
            content = blocks
        elif t == "tool_result":
            role = "user"
            content = [
                {
                    "type": "tool_result",
                    "tool_use_id": e["call_id"],
                    "content": json.dumps(e["result"], default=str),
                }
            ]
        else:
            continue

        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"] = _merge_content(msgs[-1]["content"], content)
        else:
            msgs.append({"role": role, "content": content})

    # Anthropic requires the first message to be from the user.
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return "\n\n".join(system_parts), msgs


def _native_tools(tools: list[dict]) -> list[dict]:
    return [
        {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
        for t in tools
    ]


async def turn(
    *, model: str, api_key: str, transcript: list[dict], tools: list[dict]
) -> AgentOutcome:
    client = anthropic.AsyncAnthropic(api_key=api_key, timeout=60.0, max_retries=1)
    system, msgs = _native_messages(transcript)
    try:
        resp = await client.messages.create(
            model=model,
            max_tokens=4096,
            system=system or "You are Orchestr, a helpful personal AI assistant.",
            messages=msgs,
            tools=_native_tools(tools) if tools else anthropic.NOT_GIVEN,
        )
    except anthropic.AuthenticationError:
        raise LLMError("invalid_key", "The Anthropic API key was rejected.") from None
    except anthropic.RateLimitError:
        raise LLMError("rate_limit", "Anthropic rate limit reached. Try again shortly.") from None
    except anthropic.APIConnectionError:
        raise LLMError("network_error", "Could not reach Anthropic. Check your connection.") from None
    except anthropic.APIStatusError as exc:
        status = exc.status_code
        if status in (401, 403):
            raise LLMError("invalid_key", "The Anthropic API key was rejected.") from None
        if status == 429:
            raise LLMError("rate_limit", "Anthropic rate limit reached. Try again shortly.") from None
        if status >= 500:
            raise LLMError("provider_error", "Anthropic is experiencing issues. Try again later.") from None
        raise LLMError("provider_error", f"Anthropic request failed (HTTP {status}).") from None
    except Exception:
        raise LLMError("provider_error", "Unexpected error calling Anthropic.") from None

    calls = []
    texts = []
    for block in resp.content:
        if block.type == "tool_use":
            calls.append(
                ToolCallSpec(
                    id=block.id,
                    name=block.name,
                    arguments=block.input if isinstance(block.input, dict) else {},
                )
            )
        elif block.type == "text":
            texts.append(block.text)

    if calls:
        return AgentOutcome(kind="tool_calls", text="".join(texts) or None, calls=calls)
    return AgentOutcome(kind="text", text="".join(texts))
