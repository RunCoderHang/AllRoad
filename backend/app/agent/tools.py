"""内置工具（Function Calling）：时间、安全计算器、知识库检索。

工具按智能体 `tool_allowlist` 白名单开放；执行结果写入 tool_runs 审计表。
"""

import ast
import asyncio
import datetime
import json
import math
import operator
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass
class ToolResult:
    content: str
    ok: bool = True


@dataclass
class ToolContext:
    user_id: uuid.UUID | None = None
    db: Any = None
    kb_connector_ids: list[uuid.UUID] = field(default_factory=list)
    # MCP 外部工具映射：完整工具名 -> (McpServerConfig, 远端工具名)
    mcp_tools: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[dict[str, Any], ToolContext], Awaitable[ToolResult]]


# ---------------- calc：安全算术求值 ----------------


_ALLOWED_BINOPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARY: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_ALLOWED_FUNCS: dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "floor": math.floor,
    "ceil": math.ceil,
    "abs": abs,
    "round": round,
}
_CONSTS: dict[str, float] = {"pi": math.pi, "e": math.e}


def safe_eval_math(expr: str) -> int | float:
    """仅允许数字、四则运算、幂、括号与白名单数学函数；拒绝属性/下标/名称注入。"""
    text = (expr or "").strip()
    if not text:
        raise ValueError("表达式不能为空")
    if len(text) > 200:
        raise ValueError("表达式过长（最多 200 字符）")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ValueError("表达式语法错误") from exc

    def _eval(node: ast.AST) -> int | float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ValueError("仅支持数字常量")
            return node.value
        if isinstance(node, ast.Name):
            if node.id in _CONSTS:
                return _CONSTS[node.id]
            raise ValueError(f"不支持的名称：{node.id}")
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
            return _ALLOWED_UNARY[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow):
                if abs(right) > 100 or abs(left) > 1_000_000:
                    raise ValueError("幂运算数值过大")
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ValueError("除数不能为 0")
            return _ALLOWED_BINOPS[type(node.op)](left, right)
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS:
                raise ValueError("不支持的函数")
            if node.keywords:
                raise ValueError("函数不支持关键字参数")
            args = [_eval(a) for a in node.args]
            if len(args) > 3:
                raise ValueError("参数过多")
            return _ALLOWED_FUNCS[node.func.id](*args)
        raise ValueError("表达式包含不支持的语法")

    result = _eval(tree)
    if isinstance(result, complex) or (isinstance(result, float) and (math.isnan(result) or math.isinf(result))):
        raise ValueError("计算结果无效")
    if isinstance(result, int) and result.bit_length() > 1024:
        raise ValueError("计算结果过大")
    return result


def format_number(value: int | float) -> str:
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return format(value, ".12g")
    return str(value)


# ---------------- handlers ----------------


async def _handle_calc(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    expr = args.get("expression")
    if not isinstance(expr, str) or not expr.strip():
        return ToolResult("缺少 expression 参数", ok=False)
    try:
        value = safe_eval_math(expr)
    except ValueError as exc:
        return ToolResult(f"计算失败：{exc}", ok=False)
    return ToolResult(format_number(value))


_WEEKDAYS_CN = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


async def _handle_current_time(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    tz_name = args.get("timezone") or "Asia/Shanghai"
    if not isinstance(tz_name, str):
        return ToolResult("timezone 必须是时区名称字符串，如 Asia/Shanghai", ok=False)
    try:
        tz = ZoneInfo(tz_name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        return ToolResult(f"未知时区：{tz_name}（示例：Asia/Shanghai、UTC、America/New_York）", ok=False)
    now = datetime.datetime.now(tz)
    weekday = _WEEKDAYS_CN[now.weekday()]
    return ToolResult(
        f"{now.strftime('%Y-%m-%d %H:%M:%S')} {weekday}（时区 {tz_name}，UTC 偏移 {now.strftime('%z')}）"
    )


async def _handle_kb_retrieve(args: dict[str, Any], ctx: ToolContext) -> ToolResult:
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        return ToolResult("缺少 query 参数", ok=False)
    user_id = ctx.user_id
    if not ctx.kb_connector_ids or ctx.db is None or user_id is None:
        return ToolResult("当前智能体未关联任何知识库连接器，无法检索。", ok=False)
    raw_top_k = args.get("top_k", 4)
    try:
        top_k = max(1, min(10, int(raw_top_k)))
    except (TypeError, ValueError):
        top_k = 4

    from sqlalchemy import select

    from ..kb_service import retrieve_from_connector  # 延迟导入避免循环依赖
    from ..models import KnowledgeConnector

    rows = list(
        await ctx.db.scalars(
            select(KnowledgeConnector).where(
                KnowledgeConnector.id.in_(ctx.kb_connector_ids),
                KnowledgeConnector.owner_user_id == user_id,
                KnowledgeConnector.enabled.is_(True),
            )
        )
    )
    if not rows:
        return ToolResult("已关联的知识库连接器均不可用或已停用。", ok=False)

    lines: list[str] = []
    total = 0
    failures: list[str] = []
    for conn in rows[:3]:
        try:
            chunks = await retrieve_from_connector(
                ctx.db, conn, user_id=user_id, query=query.strip(), top_k=top_k, log_history=True
            )
        except Exception as exc:  # noqa: BLE001
            msg = getattr(exc, "message", None) or type(exc).__name__
            failures.append(f"{conn.name}: {msg}")
            continue
        for ch in chunks[:top_k]:
            title = f"（{ch['title']}）" if ch.get("title") else ""
            entry = f"[{len(lines) + 1}] 来源：{conn.name}{title}\n{ch['content'][:700]}\n"
            if total + len(entry) > 3500:
                break
            lines.append(entry)
            total += len(entry)
    if not lines:
        detail = f"（{'；'.join(failures)}）" if failures else ""
        return ToolResult(f"未检索到相关内容{detail}", ok=False)
    return ToolResult("".join(lines).strip())


BUILTIN_TOOLS: dict[str, ToolSpec] = {
    "get_current_time": ToolSpec(
        name="get_current_time",
        description="获取当前日期、时间与星期。需要知道今天日期/现在时间时调用。",
        parameters={
            "type": "object",
            "properties": {
                "timezone": {
                    "type": "string",
                    "description": "IANA 时区名称，默认 Asia/Shanghai，例如 UTC、America/New_York",
                }
            },
            "required": [],
        },
        handler=_handle_current_time,
    ),
    "calc": ToolSpec(
        name="calc",
        description=(
            "安全计算数学表达式（支持 + - * / // % ** 括号及 sqrt/sin/cos/tan/log/log10/exp/"
            "floor/ceil/abs/round 与 pi、e）。复杂算术务必用它避免心算出错。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "待计算的数学表达式，例如 (123*456+789)/3",
                }
            },
            "required": ["expression"],
        },
        handler=_handle_calc,
    ),
    "kb_retrieve": ToolSpec(
        name="kb_retrieve",
        description="检索智能体已关联的知识库，返回最相关的资料片段。问题涉及私有文档或专业知识时调用。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索问题或关键词"},
                "top_k": {"type": "integer", "description": "返回片段数量，1~10，默认 4"},
            },
            "required": ["query"],
        },
        handler=_handle_kb_retrieve,
    ),
}


def list_builtin_tools() -> list[ToolSpec]:
    return list(BUILTIN_TOOLS.values())


def openai_tool_specs(allowed_names: list[str] | None) -> list[dict[str, Any]]:
    """按白名单生成 OpenAI 兼容 tools 参数；空列表/None 返回空。"""
    if not allowed_names:
        return []
    specs: list[dict[str, Any]] = []
    for name in allowed_names:
        tool = BUILTIN_TOOLS.get(str(name))
        if tool is None:
            continue
        specs.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
        )
    return specs


async def execute_tool(
    name: str,
    arguments: str | dict[str, Any],
    ctx: ToolContext,
    *,
    timeout: float = 15.0,
) -> ToolResult:
    """执行工具并统一捕获异常/超时，返回给模型的结果文本。"""
    if isinstance(arguments, str):
        raw = arguments.strip() or "{}"
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return ToolResult(f"工具参数不是合法 JSON：{raw[:120]}", ok=False)
    else:
        parsed = arguments
    if not isinstance(parsed, dict):
        return ToolResult("工具参数必须是 JSON 对象", ok=False)

    tool = BUILTIN_TOOLS.get(name)
    if tool is not None:
        try:
            return await asyncio.wait_for(tool.handler(parsed, ctx), timeout=timeout)
        except TimeoutError:
            return ToolResult(f"工具执行超时（{timeout:.0f} 秒）", ok=False)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(f"工具执行失败：{type(exc).__name__}: {exc}", ok=False)

    binding = (ctx.mcp_tools or {}).get(name)
    if binding is not None:
        from .mcp_client import McpError, call_mcp_tool

        server_cfg, remote_name = binding
        try:
            text, is_error = await call_mcp_tool(server_cfg, remote_name, parsed, timeout=timeout)
            return ToolResult(text, ok=not is_error)
        except McpError as exc:
            return ToolResult(f"MCP 工具执行失败：{exc}", ok=False)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(f"MCP 工具执行失败：{type(exc).__name__}: {exc}", ok=False)
    return ToolResult(f"未知或未开放的工具：{name}", ok=False)
