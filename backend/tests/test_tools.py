import asyncio
import datetime

import pytest

from app.agent.tools import (
    BUILTIN_TOOLS,
    ToolContext,
    ToolResult,
    execute_tool,
    format_number,
    openai_tool_specs,
    safe_eval_math,
)


def test_safe_eval_math_basic_ops() -> None:
    assert safe_eval_math("1 + 2 * 3") == 7
    assert safe_eval_math("(123*456+789)/3") == 18959
    assert safe_eval_math("2 ** 10") == 1024
    assert safe_eval_math("-5 + +3") == -2
    assert format_number(safe_eval_math("7/2")) == "3.5"
    assert format_number(safe_eval_math("4/2")) == "2"


def test_safe_eval_math_functions_and_consts() -> None:
    assert round(float(safe_eval_math("sqrt(16)")), 6) == 4.0
    assert round(float(safe_eval_math("round(pi * 100)")), 6) == 314
    assert abs(float(safe_eval_math("sin(0) + cos(0)")) - 1.0) < 1e-9


@pytest.mark.parametrize(
    "expr",
    [
        "",
        "   ",
        "__import__('os').system('ls')",
        "(1).__class__",
        "lambda: 1",
        "a + 1",
        "'abc'",
        "1/0",
        "9**9999",
        "10**7**3",
        "open('/etc/passwd')",
        "1+" + "1+" * 120 + "1",
    ],
)
def test_safe_eval_math_rejects_unsafe(expr: str) -> None:
    with pytest.raises(ValueError):
        safe_eval_math(expr)


@pytest.mark.asyncio
async def test_execute_tool_calc_and_errors() -> None:
    ctx = ToolContext()
    ok = await execute_tool("calc", '{"expression": "6*7"}', ctx)
    assert ok.ok and ok.content == "42"

    bad_json = await execute_tool("calc", "{not json", ctx)
    assert not bad_json.ok

    missing = await execute_tool("calc", {}, ctx)
    assert not missing.ok

    unknown = await execute_tool("no_such_tool", "{}", ctx)
    assert not unknown.ok and "未知" in unknown.content


@pytest.mark.asyncio
async def test_execute_tool_current_time() -> None:
    ctx = ToolContext()
    res = await execute_tool("get_current_time", '{"timezone": "UTC"}', ctx)
    assert res.ok
    year = str(datetime.datetime.now(datetime.UTC).year)
    assert year in res.content and "UTC" in res.content

    bad = await execute_tool("get_current_time", '{"timezone": "Mars/Olympus"}', ctx)
    assert not bad.ok


@pytest.mark.asyncio
async def test_execute_tool_timeout_and_kb_without_connector() -> None:
    async def _slow(args: dict, ctx: ToolContext) -> ToolResult:
        await asyncio.sleep(0.3)
        return ToolResult("late")

    BUILTIN_TOOLS["_slow_test"] = BUILTIN_TOOLS["get_current_time"].__class__(
        name="_slow_test", description="t", parameters={"type": "object", "properties": {}}, handler=_slow
    )
    try:
        res = await execute_tool("_slow_test", "{}", ToolContext(), timeout=0.05)
        assert not res.ok and "超时" in res.content
    finally:
        BUILTIN_TOOLS.pop("_slow_test", None)

    kb_res = await execute_tool("kb_retrieve", '{"query": "x"}', ToolContext())
    assert not kb_res.ok and "知识库" in kb_res.content


def test_openai_tool_specs_filtering() -> None:
    assert openai_tool_specs([]) == []
    assert openai_tool_specs(None) == []
    specs = openai_tool_specs(["calc", "unknown_tool", "get_current_time"])
    assert [s["function"]["name"] for s in specs] == ["calc", "get_current_time"]
    assert specs[0]["type"] == "function"
    assert specs[0]["function"]["parameters"]["required"] == ["expression"]
