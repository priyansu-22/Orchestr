from app.tools import calculator, datetime_tool, plan_tools, specialist_tool, tasks_tool
from app.tools.registry import (
    all_tools,
    execute,
    get,
    register,
    sanitize_arguments,
    tool_schemas,
)

for _tool in [
    calculator.TOOL,
    datetime_tool.TOOL,
    *tasks_tool.TOOLS,
    *plan_tools.TOOLS,
    *specialist_tool.TOOLS,
]:
    register(_tool)

__all__ = [
    "all_tools",
    "execute",
    "get",
    "register",
    "sanitize_arguments",
    "tool_schemas",
]
