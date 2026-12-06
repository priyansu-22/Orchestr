import json
from typing import Any

import openai

from app.providers.base import AgentOutcome, ChatTurn, LLMError, ModelInfo, ToolCallSpec

id = "openai"
name = "OpenAI"
models = [
    ModelInfo("gpt-4o-mini", "GPT-4o mini"),
    ModelInfo("gpt-4o", "GPT-4o"),
    ModelInfo("gpt-4.1-mini", "GPT-4.1 mini"),
    ModelInfo("gpt-4.1", "GPT-4.1"),
]
default_model = "gpt-4o-mini"


async def complete(*, model: str, api_key: str, messages: list[ChatTurn]) -> str:
    client = openai.AsyncOpenAI(api_key=api_key, timeout=60.0, max_retries=1)
    try:
        resp = await client.chat.completions.create(
            model=model,
            messages=[{"role": m.role, "content": m.content} for m in messages],
        )
        content = resp.choices[0].message.content
        if not content:
            raise LLMError("provider_error", "OpenAI returned an empty response.")
        return content
    except LLMError:
        raise
    except openai.AuthenticationError:
        raise LLMError("invalid_key", "The OpenAI API key was rejected.") from None
    except openai.PermissionDeniedError:
        raise LLMError("invalid_key", "The OpenAI API key lacks permission for this model.") from None
    except openai.RateLimitError:
        raise LLMError("rate_limit", "OpenAI rate limit reached. Try again shortly.") from None
    except openai.APIConnectionError:
        raise LLMError("network_error", "Could not reach OpenAI. Check your connection.") from None
    except openai.APIStatusError as exc:
        status = exc.status_code
        if status in (401, 403):
            raise LLMError("invalid_key", "The OpenAI API key was rejected.") from None
        if status == 429:
            raise LLMError("rate_limit", "OpenAI rate limit reached. Try again shortly.") from None
        if status >= 500:
            raise LLMError("provider_error", "OpenAI is experiencing issues. Try again later.") from None
        raise LLMError("provider_error", f"OpenAI request failed (HTTP {status}).") from None
    except Exception:
        raise LLMError("provider_error", "Unexpected error calling OpenAI.") from None


# --- Agentic tool calling ---------------------------------------------------


def _native_messages(transcript: list[dict]) -> list[dict]:
    msgs: list[dict] = []
    for e in transcript:
        t = e["type"]
        if t == "msg":
            msgs.append({"role": e["role"], "content": e["content"]})
        elif t == "tool_calls":
            msgs.append(
                {
                    "role": "assistant",
                    "content": e.get("text") or None,
                    "tool_calls": [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {
                                "name": c["name"],
                                "arguments": json.dumps(c["arguments"]),
                            },
                        }
                        for c in e["calls"]
                    ],
                }
            )
        elif t == "tool_result":
            msgs.append(
                {
                    "role": "tool",
                    "tool_call_id": e["call_id"],
                    "content": json.dumps(e["result"], default=str),
                }
            )
    return msgs


def _native_tools(tools: list[dict]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["parameters"],
            },
        }
        for t in tools
    ]


async def turn(
    *, model: str, api_key: str, transcript: list[dict], tools: list[dict]
) -> AgentOutcome:
    client = openai.AsyncOpenAI(api_key=api_key, timeout=60.0, max_retries=1)
    try:
        resp = await client.chat.completions.create(
            model=model,
            messages=_native_messages(transcript),
            tools=_native_tools(tools) if tools else None,
        )
    except openai.AuthenticationError:
        raise LLMError("invalid_key", "The OpenAI API key was rejected.") from None
    except openai.RateLimitError:
        raise LLMError("rate_limit", "OpenAI rate limit reached. Try again shortly.") from None
    except openai.APIConnectionError:
        raise LLMError("network_error", "Could not reach OpenAI. Check your connection.") from None
    except openai.APIStatusError as exc:
        status = exc.status_code
        if status in (401, 403):
            raise LLMError("invalid_key", "The OpenAI API key was rejected.") from None
        if status == 429:
            raise LLMError("rate_limit", "OpenAI rate limit reached. Try again shortly.") from None
        if status >= 500:
            raise LLMError("provider_error", "OpenAI is experiencing issues. Try again later.") from None
        raise LLMError("provider_error", f"OpenAI request failed (HTTP {status}).") from None
    except Exception:
        raise LLMError("provider_error", "Unexpected error calling OpenAI.") from None

    msg = resp.choices[0].message
    if msg.tool_calls:
        calls = []
        for tc in msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(
                ToolCallSpec(id=tc.id, name=tc.function.name, arguments=args if isinstance(args, dict) else {})
            )
        return AgentOutcome(kind="tool_calls", text=msg.content, calls=calls)
    return AgentOutcome(kind="text", text=msg.content or "")
