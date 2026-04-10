from __future__ import annotations

import ast
import json
import math
import urllib.parse
import urllib.request
from typing import Any, Callable

from sqlmodel import Session, select

from app.models import Tool, ToolRuntime


def default_tool_specs() -> list[dict[str, str]]:
    return [
        {
            "name": "calculator",
            "description": "Safely evaluate arithmetic expressions, e.g. (5+3)*2/4",
            "runtime": ToolRuntime.BUILTIN.value,
            "code": "",
        },
        {
            "name": "web_search",
            "description": "Search the public web via DuckDuckGo instant answer API",
            "runtime": ToolRuntime.BUILTIN.value,
            "code": "",
        },
        {
            "name": "echo",
            "description": "Return input text unchanged",
            "runtime": ToolRuntime.BUILTIN.value,
            "code": "",
        },
    ]


def seed_default_tools(session: Session) -> None:
    existing = {
        tool.name
        for tool in session.exec(select(Tool)).all()
    }
    to_add: list[Tool] = []
    for spec in default_tool_specs():
        if spec["name"] in existing:
            continue
        to_add.append(
            Tool(
                name=spec["name"],
                description=spec["description"],
                runtime=ToolRuntime(spec["runtime"]),
                code=spec["code"],
                enabled=True,
            )
        )

    if to_add:
        session.add_all(to_add)
        session.commit()


class _SafeCalculator:
    _bin_ops: dict[type[ast.operator], Callable[[float, float], float]] = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b,
        ast.Pow: lambda a, b: a ** b,
        ast.Mod: lambda a, b: a % b,
    }
    _unary_ops: dict[type[ast.unaryop], Callable[[float], float]] = {
        ast.UAdd: lambda a: +a,
        ast.USub: lambda a: -a,
    }
    _functions: dict[str, Callable[..., float]] = {
        "sqrt": math.sqrt,
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
        "log": math.log,
        "abs": abs,
        "round": round,
        "min": min,
        "max": max,
    }
    _constants: dict[str, float] = {
        "pi": math.pi,
        "e": math.e,
    }

    def eval(self, expression: str) -> float:
        parsed = ast.parse(expression, mode="eval")
        return self._visit(parsed.body)

    def _visit(self, node: ast.AST) -> float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)

        if isinstance(node, ast.Name) and node.id in self._constants:
            return float(self._constants[node.id])

        if isinstance(node, ast.BinOp) and type(node.op) in self._bin_ops:
            left = self._visit(node.left)
            right = self._visit(node.right)
            return float(self._bin_ops[type(node.op)](left, right))

        if isinstance(node, ast.UnaryOp) and type(node.op) in self._unary_ops:
            return float(self._unary_ops[type(node.op)](self._visit(node.operand)))

        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = self._functions.get(node.func.id)
            if fn is None:
                raise ValueError(f"Unsupported function: {node.func.id}")
            args = [self._visit(arg) for arg in node.args]
            return float(fn(*args))

        raise ValueError("Unsupported expression")


def _run_calculator(input_text: str, tool_config: dict[str, Any]) -> str:
    expression = str(tool_config.get("expression") or input_text).strip()
    if not expression:
        return "calculator: no expression provided"
    try:
        value = _SafeCalculator().eval(expression)
        return f"calculator result: {value}"
    except Exception as exc:
        return f"calculator error: {exc}"


def _run_web_search(input_text: str, tool_config: dict[str, Any]) -> str:
    query = str(tool_config.get("query") or input_text).strip()
    if not query:
        return "web_search: empty query"

    endpoint = "https://api.duckduckgo.com/?" + urllib.parse.urlencode(
        {
            "q": query,
            "format": "json",
            "no_html": "1",
            "skip_disambig": "1",
        }
    )

    try:
        with urllib.request.urlopen(endpoint, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8", errors="ignore"))
    except Exception as exc:
        return f"web_search error: {exc}"

    abstract = str(payload.get("AbstractText") or "").strip()
    heading = str(payload.get("Heading") or "").strip()
    related = payload.get("RelatedTopics") or []

    lines: list[str] = []
    if heading and abstract:
        lines.append(f"{heading}: {abstract}")
    elif abstract:
        lines.append(abstract)

    for item in related[:3]:
        text = str(item.get("Text") or "").strip() if isinstance(item, dict) else ""
        if text:
            lines.append(text)

    if not lines:
        return f"web_search: no useful result for query '{query}'"

    return "\n".join(lines)


def _run_echo(input_text: str, _tool_config: dict[str, Any]) -> str:
    return input_text


_BUILTIN_TOOL_REGISTRY: dict[str, Callable[[str, dict[str, Any]], str]] = {
    "calculator": _run_calculator,
    "web_search": _run_web_search,
    "echo": _run_echo,
}


def execute_tool(
    session: Session,
    *,
    tool_name: str,
    input_text: str,
    tool_config: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> str:
    normalized_name = str(tool_name or "").strip()
    config = tool_config or {}
    context = context or {}
    if not normalized_name:
        return "tool error: missing tool name"

    tool = session.exec(select(Tool).where(Tool.name == normalized_name)).first()

    if tool and not tool.enabled:
        return f"tool '{normalized_name}' is disabled"

    if tool and tool.runtime == ToolRuntime.CUSTOM_PYTHON:
        return _execute_custom_python_tool(tool, input_text=input_text, tool_config=config, context=context)

    if tool and tool.runtime == ToolRuntime.BUILTIN:
        handler = _BUILTIN_TOOL_REGISTRY.get(tool.name)
        if handler:
            return handler(input_text, config)

    fallback = _BUILTIN_TOOL_REGISTRY.get(normalized_name)
    if fallback:
        return fallback(input_text, config)

    if tool:
        return f"tool '{normalized_name}' has unsupported runtime '{tool.runtime}'"

    return f"tool '{normalized_name}' not found"


def _execute_custom_python_tool(
    tool: Tool,
    *,
    input_text: str,
    tool_config: dict[str, Any],
    context: dict[str, Any],
) -> str:
    code = (tool.code or "").strip()
    if not code:
        return f"tool '{tool.name}' has no code"

    safe_builtins = {
        "len": len,
        "min": min,
        "max": max,
        "sum": sum,
        "sorted": sorted,
        "str": str,
        "int": int,
        "float": float,
        "bool": bool,
        "list": list,
        "dict": dict,
        "set": set,
        "tuple": tuple,
        "range": range,
        "enumerate": enumerate,
        "zip": zip,
        "abs": abs,
        "round": round,
    }

    globals_ns: dict[str, Any] = {
        "__builtins__": safe_builtins,
        "math": math,
        "json": json,
    }
    locals_ns: dict[str, Any] = {}

    try:
        exec(code, globals_ns, locals_ns)
        run_tool = locals_ns.get("run_tool") or globals_ns.get("run_tool")
        if callable(run_tool):
            result = run_tool(input_text, tool_config, context)
        elif "RESULT" in locals_ns:
            result = locals_ns["RESULT"]
        elif "RESULT" in globals_ns:
            result = globals_ns["RESULT"]
        else:
            return (
                f"tool '{tool.name}' code executed but returned no result. "
                "Define run_tool(input_text, tool_config, context) or RESULT variable."
            )
    except Exception as exc:
        return f"tool '{tool.name}' execution error: {exc}"

    return str(result)
