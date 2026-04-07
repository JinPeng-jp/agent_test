import ast
import operator
from datetime import UTC, datetime
from typing import Any

from openai.types.chat import ChatCompletionToolParam

_SAFE_OPS: dict[type, Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
    ast.Mod: operator.mod,
}


def tool_definitions() -> list[ChatCompletionToolParam]:
    return [
        {
            "type": "function",
            "function": {
                "name": "get_current_time",
                "description": "Return the current date and time in ISO 8601 (UTC).",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "calc_expression",
                "description": (
                    "Evaluate a simple arithmetic expression with + - * / % ** and parentheses. "
                    "Numbers only; no variables or functions."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "expression": {
                            "type": "string",
                            "description": "Arithmetic expression, e.g. (2+3)*4",
                        }
                    },
                    "required": ["expression"],
                    "additionalProperties": False,
                },
            },
        },
    ]


def _eval_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return float(node.value)
        raise ValueError("only numeric constants allowed")
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
        return float(_SAFE_OPS[type(node.op)](_eval_ast(node.operand)))
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
        return float(_SAFE_OPS[type(node.op)](_eval_ast(node.left), _eval_ast(node.right)))
    raise ValueError("unsupported expression")


def run_calc_expression(expression: str) -> str:
    expression = expression.strip()
    if not expression:
        return "Error: empty expression"
    try:
        tree = ast.parse(expression, mode="eval")
        val = _eval_ast(tree.body)
        return str(int(val) if val == int(val) else val)
    except Exception as e:  # noqa: BLE001
        return f"Error: {e}"


def run_get_current_time() -> str:
    return datetime.now(UTC).isoformat()


def execute_tool(name: str, arguments: str) -> str:
    import json

    try:
        args = json.loads(arguments) if arguments else {}
    except json.JSONDecodeError:
        return "Error: invalid JSON arguments"
    if name == "get_current_time":
        return run_get_current_time()
    if name == "calc_expression":
        expr = args.get("expression", "")
        return run_calc_expression(str(expr))
    return f"Error: unknown tool {name}"
