import ast
import operator

from app.tools.base import Tool
from app.tools.base import ToolContext  # noqa: F401  (handler signature)

_ALLOWED_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.FloorDiv: operator.floordiv,
}
_ALLOWED_UNARYOPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_MAX_ABS = 10**15


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        left, right = _eval(node.left), _eval(node.right)
        if abs(left) > _MAX_ABS or abs(right) > _MAX_ABS:
            raise ValueError("number too large")
        result = _ALLOWED_BINOPS[type(node.op)](left, right)
        if abs(result) > _MAX_ABS * _MAX_ABS:
            raise ValueError("result too large")
        return result
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARYOPS:
        return _ALLOWED_UNARYOPS[type(node.op)](_eval(node.operand))
    raise ValueError("unsupported expression")


async def calculator(args: dict, ctx) -> dict:
    expression = str(args.get("expression", "")).strip()
    if not expression or len(expression) > 200:
        raise ValueError("expression must be 1-200 characters")
    try:
        tree = ast.parse(expression, mode="eval")
        value = _eval(tree)
    except ZeroDivisionError:
        raise ValueError("division by zero")
    except (SyntaxError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid expression: {exc}")

    display = int(value) if isinstance(value, float) and value.is_integer() else value
    return {
        "summary": f"{expression} = {display}",
        "expression": expression,
        "result": display,
    }


TOOL = Tool(
    name="calculator",
    description=(
        "Evaluate a basic arithmetic expression. Supports +, -, *, /, %, //, **, "
        "parentheses, and decimal numbers. Use this for any math instead of "
        "computing mentally."
    ),
    parameters={
        "type": "object",
        "properties": {
            "expression": {
                "type": "string",
                "description": "Arithmetic expression, e.g. '(12 + 8) * 3 / 2'",
                "maxLength": 200,
            }
        },
        "required": ["expression"],
    },
    permission="read",
    handler=calculator,
)
