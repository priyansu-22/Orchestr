import json
import re
from typing import Any

from app.tools.base import Tool, ToolContext, ToolExecution

_REGISTRY: dict[str, Tool] = {}

_SENSITIVE_KEY = re.compile(r"(api[_-]?key|token|secret|password|authorization)", re.I)


def register(tool: Tool) -> None:
    if tool.name in _REGISTRY:
        raise ValueError(f"Tool '{tool.name}' is already registered.")
    _REGISTRY[tool.name] = tool


def get(name: str) -> Tool | None:
    return _REGISTRY.get(name)


def all_tools() -> list[Tool]:
    return list(_REGISTRY.values())


def tool_schemas() -> list[dict]:
    return [
        {
            "name": t.name,
            "description": t.description,
            "parameters": t.parameters,
        }
        for t in _REGISTRY.values()
    ]


# --- Argument validation ----------------------------------------------------

_TYPE_MAP = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "array": list,
    "object": dict,
}


def validate_arguments(schema: dict, arguments: Any) -> str | None:
    """Minimal JSON-Schema check. Returns an error message or None."""
    if not isinstance(arguments, dict):
        return "arguments must be an object."

    for req in schema.get("required", []):
        if req not in arguments:
            return f"missing required argument '{req}'."

    props = schema.get("properties", {})
    for key, value in arguments.items():
        spec = props.get(key)
        if spec is None:
            continue  # allow extra args; handlers ignore them
        expected = spec.get("type")
        if expected:
            py_type = _TYPE_MAP.get(expected)
            if py_type and not isinstance(value, py_type):
                # bool is a subclass of int — reject it for numeric types
                if expected in ("integer", "number") and isinstance(value, bool):
                    return f"argument '{key}' must be {expected}."
                return f"argument '{key}' must be {expected}."
        if "enum" in spec and value not in spec["enum"]:
            return f"argument '{key}' must be one of {spec['enum']}."
        if expected == "string" and isinstance(value, str):
            max_len = spec.get("maxLength")
            if max_len and len(value) > max_len:
                return f"argument '{key}' exceeds {max_len} characters."
    return None


# --- Sanitization ------------------------------------------------------------


def sanitize_arguments(arguments: dict) -> dict:
    """Recursively strip keys that look like secrets before persistence."""

    def clean(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                k: clean(v) for k, v in value.items() if not _SENSITIVE_KEY.search(str(k))
            }
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value

    return clean(arguments)


# --- Execution ---------------------------------------------------------------


async def execute(
    name: str,
    arguments: Any,
    ctx: ToolContext,
) -> ToolExecution:
    tool = get(name)
    if tool is None:
        return ToolExecution(ok=False, error=f"Unknown tool '{name}'.", summary=name)

    if not isinstance(arguments, dict):
        arguments = {}

    arg_error = validate_arguments(tool.parameters, arguments)
    if arg_error:
        return ToolExecution(ok=False, error=arg_error, summary=name)

    # Destructive tools require explicit confirmation in the arguments.
    if tool.permission == "destructive" and arguments.get("confirmed") is not True:
        return ToolExecution(
            ok=False,
            error="confirmation_required",
            result={
                "requires_confirmation": True,
                "message": (
                    f"'{tool.name}' is destructive and requires explicit user "
                    "confirmation. Ask the user to confirm, then retry with "
                    "confirmed=true."
                ),
            },
            summary=name,
        )

    try:
        result = await tool.handler(arguments, ctx)
        if not isinstance(result, dict):
            result = {"result": result}
        summary = str(result.get("summary") or result.get("message") or name)[:160]
        return ToolExecution(ok=True, result=result, summary=summary)
    except Exception as exc:  # handlers must not crash the agent loop
        return ToolExecution(
            ok=False,
            error=f"{type(exc).__name__}: tool execution failed.",
            summary=name,
        )
