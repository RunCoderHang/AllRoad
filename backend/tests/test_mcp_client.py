import sys
import uuid
from pathlib import Path

import pytest

from app.agent.mcp_client import (
    McpError,
    McpServerConfig,
    _HttpSession,
    call_mcp_tool,
    clear_server_cache,
    extract_tool_result,
    get_server_tools,
    list_mcp_tools,
    mcp_tool_full_name,
    slugify_server_name,
)
from app.agent.tools import ToolContext, execute_tool

MOCK_SERVER = str(Path(__file__).with_name("mock_mcp_server.py"))


def _cfg(name: str = "Mock Tools") -> McpServerConfig:
    return McpServerConfig(
        id=uuid.uuid4(),
        name=name,
        transport="stdio",
        command=sys.executable,
        args=[MOCK_SERVER],
    )


def test_slugify_and_tool_full_name() -> None:
    assert slugify_server_name("My Server!") == "my_server"
    assert slugify_server_name("   ") == "srv"
    full = mcp_tool_full_name("my_server", "secret-word")
    assert full == "mcp__my_server__secret-word"
    long_name = mcp_tool_full_name("s" * 30, "t" * 60)
    assert len(long_name) <= 64


def test_extract_tool_result_variants() -> None:
    text, err = extract_tool_result({"content": [{"type": "text", "text": "hi"}], "isError": False})
    assert text == "hi" and err is False
    text, err = extract_tool_result({"content": [{"type": "text", "text": "bad"}], "isError": True})
    assert text == "bad" and err is True
    text, _ = extract_tool_result({"content": [{"type": "resource", "resource": {"text": "res"}}]})
    assert text == "res"
    text, _ = extract_tool_result({"foo": "bar"})
    assert "foo" in text
    text, _ = extract_tool_result({})
    assert text == "(工具未返回内容)"


def test_http_session_parse_sse() -> None:
    session = _HttpSession(McpServerConfig(id=uuid.uuid4(), name="h", transport="http", url="http://x"), 5.0)
    body = (
        'event: message\n'
        'data: {"jsonrpc":"2.0","method":"notifications/progress","params":{}}\n\n'
        'data: {"jsonrpc":"2.0","id":2,"result":{"tools":[]}}\n\n'
    )
    assert session._parse_sse(body, 2) == {"tools": []}
    with pytest.raises(McpError):
        session._parse_sse('data: {"jsonrpc":"2.0","id":3,"error":{"code":1,"message":"boom"}}', 3)


@pytest.mark.asyncio
async def test_stdio_list_tools_and_call() -> None:
    cfg = _cfg()
    tools = await list_mcp_tools(cfg, timeout=10.0)
    assert [t["name"] for t in tools] == ["secret_word", "add_numbers"]
    assert tools[1]["inputSchema"]["required"] == ["a", "b"]

    text, is_error = await call_mcp_tool(cfg, "secret_word", {}, timeout=10.0)
    assert text == "MCP-SECRET-PANDA-42" and is_error is False

    text, is_error = await call_mcp_tool(cfg, "add_numbers", {"a": 19, "b": 23}, timeout=10.0)
    assert text == "42" and is_error is False

    text, is_error = await call_mcp_tool(cfg, "missing", {}, timeout=10.0)
    assert is_error is True and "unknown tool" in text


@pytest.mark.asyncio
async def test_stdio_invalid_command_raises() -> None:
    cfg = McpServerConfig(
        id=uuid.uuid4(), name="bad", transport="stdio", command="/nonexistent/binary-allroad-xyz"
    )
    with pytest.raises(McpError):
        await list_mcp_tools(cfg, timeout=5.0)


@pytest.mark.asyncio
async def test_get_server_tools_cache_and_clear() -> None:
    cfg = _cfg("Cached Server")
    tools1 = await get_server_tools(cfg, use_cache=True)
    assert len(tools1) == 2
    tools2 = await get_server_tools(cfg, use_cache=True)
    assert tools2 is tools1  # 命中缓存返回同一对象
    clear_server_cache(cfg.id)
    tools3 = await get_server_tools(cfg, use_cache=True)
    assert tools3 is not tools1


@pytest.mark.asyncio
async def test_execute_tool_dispatches_to_mcp() -> None:
    cfg = _cfg()
    ctx = ToolContext(mcp_tools={"mcp__mock_tools__secret_word": (cfg, "secret_word")})
    res = await execute_tool("mcp__mock_tools__secret_word", "{}", ctx)
    assert res.ok and res.content == "MCP-SECRET-PANDA-42"
    bad = await execute_tool("mcp__mock_tools__secret_word", "{bad json", ctx)
    assert not bad.ok
