"""模型供应商抽象与 OpenAI 兼容实现。

- ChatProvider：流式对话接口（chat/stream）
- OpenAICompatProvider：POST {base_url}/v1/chat/completions，stream=true，解析 SSE 增量与 usage
- FakeProvider：无外部依赖的固定/回显回复，用于测试与未配置模型时的本地联调
"""
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from ..config import Settings

logger = logging.getLogger("allroad")


class ProviderError(Exception):
    """上游模型错误（对外统一映射为 MODEL_NOT_AVAILABLE，不泄露密钥/上游细节）。"""

    def __init__(self, code: str, message: str = "", status_code: int | None = None) -> None:
        self.code = code
        self.status_code = status_code
        super().__init__(message or code)


@dataclass
class ChatChunk:
    delta: str = ""
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None
    # OpenAI 流式工具调用分片：{"index", "id", "name", "arguments"}（name/arguments 可能为增量）
    tool_calls: list[dict[str, Any]] | None = None


class ChatProvider(Protocol):
    def stream_chat(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[ChatChunk]: ...


class _Done:
    pass


DONE = _Done()


def parse_sse_line(line: str) -> ChatChunk | _Done | None:
    """解析一行 SSE：返回 ChatChunk / DONE / None（忽略）。"""
    if not line or not line.startswith("data:"):
        return None
    data = line[5:].strip()
    if not data:
        return None
    if data == "[DONE]":
        return DONE
    try:
        obj = json.loads(data)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None

    delta_text = ""
    finish_reason: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    choices = obj.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0] if isinstance(choices[0], dict) else {}
        raw_delta = first.get("delta")
        delta: dict[str, Any] = raw_delta if isinstance(raw_delta, dict) else {}
        content = delta.get("content")
        if isinstance(content, str):
            delta_text = content
        raw_calls = delta.get("tool_calls")
        if isinstance(raw_calls, list) and raw_calls:
            tool_calls = []
            for item in raw_calls:
                if not isinstance(item, dict):
                    continue
                raw_fn = item.get("function")
                fn: dict[str, Any] = raw_fn if isinstance(raw_fn, dict) else {}
                tool_calls.append(
                    {
                        "index": int(item.get("index") or 0),
                        "id": item.get("id") if isinstance(item.get("id"), str) else None,
                        "name": fn.get("name") if isinstance(fn.get("name"), str) else None,
                        "arguments": fn.get("arguments") if isinstance(fn.get("arguments"), str) else None,
                    }
                )
            if not tool_calls:
                tool_calls = None
        fr = first.get("finish_reason")
        if isinstance(fr, str):
            finish_reason = fr

    usage = obj.get("usage")
    prompt_tokens = None
    completion_tokens = None
    if isinstance(usage, dict):
        if isinstance(usage.get("prompt_tokens"), int):
            prompt_tokens = usage["prompt_tokens"]
        if isinstance(usage.get("completion_tokens"), int):
            completion_tokens = usage["completion_tokens"]

    if (
        not delta_text
        and not tool_calls
        and finish_reason is None
        and prompt_tokens is None
        and completion_tokens is None
    ):
        return None
    return ChatChunk(
        delta=delta_text,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        finish_reason=finish_reason,
        tool_calls=tool_calls,
    )


def _extract_error(body: bytes) -> str:
    try:
        obj = json.loads(body.decode("utf-8", errors="replace"))
        err = obj.get("error") if isinstance(obj, dict) else None
        if isinstance(err, dict):
            msg = err.get("message") or err.get("code")
            if isinstance(msg, str):
                return msg[:300]
        if isinstance(obj, dict) and isinstance(obj.get("message"), str):
            return obj["message"][:300]
    except (json.JSONDecodeError, UnicodeDecodeError):
        pass
    return body.decode("utf-8", errors="replace")[:300]


class OpenAICompatProvider:
    """OpenAI 兼容的 /v1/chat/completions 流式客户端。"""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        self._transport = transport

    @property
    def completions_url(self) -> str:
        if self._base_url.endswith("/v1"):
            return f"{self._base_url}/chat/completions"
        return f"{self._base_url}/v1/chat/completions"

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[ChatChunk]:
        payload: dict = {
            "model": model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        timeout = httpx.Timeout(self._timeout, connect=10.0)
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                async with client.stream("POST", self.completions_url, json=payload, headers=headers) as resp:
                    if resp.status_code >= 400:
                        body = await resp.aread()
                        detail = _extract_error(body)
                        raise ProviderError(
                            "MODEL_NOT_AVAILABLE",
                            f"upstream {resp.status_code}: {detail}",
                            resp.status_code,
                        )
                    async for line in resp.aiter_lines():
                        parsed = parse_sse_line(line)
                        if isinstance(parsed, _Done):
                            break
                        if isinstance(parsed, ChatChunk):
                            yield parsed
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderError("MODEL_NOT_AVAILABLE", "upstream timeout") from exc
        except httpx.HTTPError as exc:
            raise ProviderError("MODEL_NOT_AVAILABLE", f"upstream request failed: {type(exc).__name__}") from exc


class FakeProvider:
    """测试/本地联调用：固定文本或回显最后一条用户消息，分片输出并带模拟 usage。"""

    def __init__(self, reply: str | None = None) -> None:
        self._reply = reply

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[ChatChunk]:
        last_user = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last_user = str(m.get("content", ""))
                break
        text = self._reply if self._reply is not None else f"（模拟回复）{last_user}"
        for i in range(0, len(text), 2):
            yield ChatChunk(delta=text[i : i + 2])
        yield ChatChunk(
            delta="",
            prompt_tokens=sum(len(str(m.get("content", ""))) for m in messages),
            completion_tokens=max(1, len(text)),
            finish_reason="stop",
        )


def build_default_provider(settings: Settings) -> tuple[ChatProvider, str]:
    """按环境变量构造系统默认 OpenAI 兼容 provider；未配置则抛 ProviderError。"""
    if not (settings.llm_base_url and settings.llm_api_key and settings.llm_model):
        raise ProviderError("MODEL_NOT_AVAILABLE", "未配置系统默认模型（LLM_BASE_URL/LLM_API_KEY/LLM_MODEL）")
    provider = OpenAICompatProvider(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        timeout=settings.llm_timeout_seconds,
    )
    return provider, settings.llm_model
