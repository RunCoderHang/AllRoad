"""MCP（Model Context Protocol）外部工具客户端：stdio 与 Streamable HTTP 最小实现。

仅实现客户端所需子集：initialize → notifications/initialized → tools/list / tools/call。
- stdio：每行一条 JSON-RPC 消息（换行分隔），子进程 stdin/stdout 通信
- http：POST JSON-RPC，兼容 application/json 与 text/event-stream 响应，透传 Mcp-Session-Id
"""

import asyncio
import json
import logging
import os
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx

logger = logging.getLogger("allroad")

PROTOCOL_VERSION = "2024-11-05"
CLIENT_INFO = {"name": "allroad", "version": "0.1.0"}
_TOOL_CACHE_TTL = 300.0
_TOOL_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}


class McpError(Exception):
    """MCP 服务调用失败（启动失败、协议错误、超时等）。"""


@dataclass
class McpServerConfig:
    id: uuid.UUID
    name: str
    transport: str = "stdio"
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)


def slugify_server_name(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "").strip()).strip("_").lower()
    return (slug or "srv")[:20]


def mcp_tool_full_name(server_slug: str, tool_name: str) -> str:
    """生成 OpenAI 兼容的工具名：mcp__<server_slug>__<tool>（仅 [a-zA-Z0-9_-]，最长 64）。"""
    safe_tool = re.sub(r"[^a-zA-Z0-9_-]+", "_", tool_name or "tool").strip("_") or "tool"
    return f"mcp__{server_slug}__{safe_tool}"[:64]


def clear_server_cache(server_id: uuid.UUID | str) -> None:
    _TOOL_CACHE.pop(str(server_id), None)


def _normalize_tools(result: Any) -> list[dict[str, Any]]:
    raw_tools = result.get("tools") if isinstance(result, dict) else None
    tools: list[dict[str, Any]] = []
    if not isinstance(raw_tools, list):
        return tools
    for item in raw_tools:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        schema = item.get("inputSchema")
        if not isinstance(schema, dict):
            schema = {"type": "object", "properties": {}}
        desc = item.get("description")
        tools.append(
            {
                "name": name.strip(),
                "description": desc.strip() if isinstance(desc, str) else "",
                "inputSchema": schema,
            }
        )
    return tools


def extract_tool_result(result: Any) -> tuple[str, bool]:
    """把 tools/call 的 result 归一化为 (文本内容, 是否错误)。"""
    if not isinstance(result, dict):
        text = json.dumps(result, ensure_ascii=False) if result is not None else ""
        return (text[:4000] or "(工具未返回内容)"), False
    is_error = bool(result.get("isError"))
    content = result.get("content")
    texts: list[str] = []
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text" and isinstance(item.get("text"), str):
                    texts.append(item["text"])
                elif item.get("type") == "resource":
                    res = item.get("resource")
                    if isinstance(res, dict) and isinstance(res.get("text"), str):
                        texts.append(res["text"])
                    else:
                        texts.append(json.dumps(item, ensure_ascii=False))
                else:
                    texts.append(json.dumps(item, ensure_ascii=False))
            elif isinstance(item, str):
                texts.append(item)
    elif isinstance(content, str):
        texts.append(content)
    if not texts:
        rest = {k: v for k, v in result.items() if k not in ("content", "isError")}
        texts.append(json.dumps(rest, ensure_ascii=False) if rest else "")
    text = "\n".join(t for t in texts if t).strip() or "(工具未返回内容)"
    return text[:4000], is_error


class _StdioSession:
    def __init__(self, config: McpServerConfig, timeout: float) -> None:
        self._config = config
        self._timeout = timeout
        self._proc: asyncio.subprocess.Process | None = None
        self._next_id = 0
        self._stderr_tail: list[str] = []
        self._stderr_task: asyncio.Task[None] | None = None

    async def _drain_stderr(self, stream: asyncio.StreamReader) -> None:
        try:
            while True:
                line = await stream.readline()
                if not line:
                    return
                self._stderr_tail.append(line.decode("utf-8", errors="replace").rstrip()[:300])
                if len(self._stderr_tail) > 20:
                    self._stderr_tail.pop(0)
        except Exception:  # noqa: BLE001
            return

    async def open(self) -> None:
        cfg = self._config
        if not cfg.command or not cfg.command.strip():
            raise McpError("stdio 类型 MCP 服务缺少启动命令 command")
        env = dict(os.environ)
        env.update({str(k): str(v) for k, v in (cfg.env or {}).items()})
        try:
            self._proc = await asyncio.create_subprocess_exec(
                cfg.command,
                *[str(a) for a in (cfg.args or [])],
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
                limit=2 * 1024 * 1024,
            )
        except FileNotFoundError as exc:
            raise McpError(f"无法启动 MCP 服务：找不到命令 {cfg.command}") from exc
        except OSError as exc:
            raise McpError(f"无法启动 MCP 服务：{exc}") from exc
        if self._proc.stderr is not None:
            self._stderr_task = asyncio.create_task(self._drain_stderr(self._proc.stderr))

    async def close(self) -> None:
        proc = self._proc
        if proc is None:
            return
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except Exception:  # noqa: BLE001
                pass
        if proc.returncode is None:
            try:
                proc.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            except TimeoutError:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                await proc.wait()
        if self._stderr_task is not None:
            self._stderr_task.cancel()
            try:
                await self._stderr_task
            except asyncio.CancelledError:
                pass

    def _stderr_hint(self) -> str:
        tail = " | ".join(self._stderr_tail[-3:])
        return f"（stderr: {tail[:200]}）" if tail else ""

    async def _write(self, obj: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise McpError("MCP 服务未启动")
        self._proc.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        await self._proc.stdin.drain()

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        await self._write(msg)

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self._next_id += 1
        req_id = self._next_id
        await self._write({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
        proc = self._proc
        assert proc is not None and proc.stdout is not None
        deadline = time.monotonic() + self._timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise McpError(f"MCP 请求超时（{self._timeout:.0f} 秒）：{method}{self._stderr_hint()}")
            try:
                line = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining)
            except TimeoutError as exc:
                raise McpError(f"MCP 请求超时（{self._timeout:.0f} 秒）：{method}{self._stderr_hint()}") from exc
            if not line:
                code = proc.returncode
                raise McpError(f"MCP 服务已退出（code={code}）：{method}{self._stderr_hint()}")
            text = line.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                logger.debug("mcp non-json line: %s", text[:200])
                continue
            if not isinstance(obj, dict) or obj.get("id") != req_id:
                continue  # 忽略通知/其它响应
            if "error" in obj and obj["error"] is not None:
                err = obj["error"] if isinstance(obj["error"], dict) else {"message": str(obj["error"])}
                raise McpError(f"MCP 返回错误：{err.get('message') or err.get('code') or err}")
            return obj.get("result")


class _HttpSession:
    def __init__(self, config: McpServerConfig, timeout: float) -> None:
        self._config = config
        self._timeout = timeout
        self._next_id = 0
        self._session_id: str | None = None

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        headers.update({str(k): str(v) for k, v in (self._config.headers or {}).items()})
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def _parse_sse(self, body: str, req_id: int) -> Any:
        result: Any = None
        for line in body.splitlines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            try:
                obj = json.loads(data)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and obj.get("id") == req_id:
                if obj.get("error"):
                    err = obj["error"] if isinstance(obj["error"], dict) else {"message": str(obj["error"])}
                    raise McpError(f"MCP 返回错误：{err.get('message') or err}")
                result = obj.get("result")
        return result

    async def _post(self, payload: dict[str, Any], expect_response: bool = True) -> Any:
        url = self._config.url
        if not url:
            raise McpError("http 类型 MCP 服务缺少 url")
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(url, json=payload, headers=self._headers())
        except httpx.TimeoutException as exc:
            raise McpError(f"MCP 请求超时（{self._timeout:.0f} 秒）") from exc
        except httpx.HTTPError as exc:
            raise McpError(f"无法连接 MCP 服务：{type(exc).__name__}") from exc
        sid = resp.headers.get("mcp-session-id")
        if sid:
            self._session_id = sid
        if resp.status_code >= 400:
            raise McpError(f"MCP 服务返回 {resp.status_code}：{resp.text[:200]}")
        if not expect_response:
            return None
        ctype = (resp.headers.get("content-type") or "").lower()
        if "text/event-stream" in ctype:
            return self._parse_sse(resp.text, int(payload.get("id") or 0))
        try:
            obj = resp.json()
        except json.JSONDecodeError as exc:
            raise McpError("MCP 服务返回的内容不是有效 JSON") from exc
        if isinstance(obj, dict) and obj.get("error"):
            err = obj["error"] if isinstance(obj["error"], dict) else {"message": str(obj["error"])}
            raise McpError(f"MCP 返回错误：{err.get('message') or err}")
        return obj.get("result") if isinstance(obj, dict) else None

    async def open(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        await self._post(msg, expect_response=False)

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self._next_id += 1
        payload = {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params or {}}
        return await self._post(payload)


@asynccontextmanager
async def _open_session(config: McpServerConfig, timeout: float) -> AsyncIterator[Any]:
    if config.transport == "http":
        session: Any = _HttpSession(config, timeout)
    else:
        session = _StdioSession(config, timeout)
    await session.open()
    try:
        await session.request(
            "initialize",
            {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO},
        )
        await session.notify("notifications/initialized")
        yield session
    finally:
        await session.close()


async def list_mcp_tools(config: McpServerConfig, *, timeout: float = 10.0) -> list[dict[str, Any]]:
    async with _open_session(config, timeout) as session:
        result = await session.request("tools/list", {})
    return _normalize_tools(result)


async def call_mcp_tool(
    config: McpServerConfig,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    timeout: float = 20.0,
) -> tuple[str, bool]:
    """调用 MCP 工具，返回 (文本结果, 是否错误)。"""
    async with _open_session(config, timeout) as session:
        result = await session.request("tools/call", {"name": tool_name, "arguments": arguments})
    return extract_tool_result(result)


async def get_server_tools(
    config: McpServerConfig, *, use_cache: bool = True, timeout: float = 10.0
) -> list[dict[str, Any]]:
    key = str(config.id)
    now = time.monotonic()
    if use_cache:
        cached = _TOOL_CACHE.get(key)
        if cached and cached[0] > now:
            return cached[1]
    tools = await list_mcp_tools(config, timeout=timeout)
    _TOOL_CACHE[key] = (now + _TOOL_CACHE_TTL, tools)
    return tools


def server_to_config(server: Any) -> McpServerConfig:
    """从 ORM McpServer 行构造配置（解密 env / headers）。"""
    from ..crypto import decrypt_secret

    def _load_dict(enc: str | None) -> dict[str, str]:
        if not enc:
            return {}
        try:
            raw = json.loads(decrypt_secret(enc))
            if isinstance(raw, dict):
                return {str(k): str(v) for k, v in raw.items()}
        except Exception:  # noqa: BLE001
            logger.warning("decrypt mcp credentials failed: server=%s", getattr(server, "id", None))
        return {}

    return McpServerConfig(
        id=server.id,
        name=server.name,
        transport=str(server.transport),
        command=server.command,
        args=[str(a) for a in (server.args or [])],
        env=_load_dict(server.env_enc),
        url=server.url,
        headers=_load_dict(server.headers_enc),
    )
