import json

import httpx
import pytest

from app.agent.providers import (
    DONE,
    ChatChunk,
    FakeProvider,
    OpenAICompatProvider,
    ProviderError,
    build_default_provider,
    parse_sse_line,
)
from app.config import Settings


def test_parse_sse_line_delta() -> None:
    line = (
        'data: {"choices":[{"index":0,"delta":{"content":"你好"},"finish_reason":null}]}'
    )
    chunk = parse_sse_line(line)
    assert isinstance(chunk, ChatChunk)
    assert chunk.delta == "你好"
    assert chunk.prompt_tokens is None and chunk.completion_tokens is None


def test_parse_sse_line_usage_and_finish() -> None:
    line = (
        'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],'
        '"usage":{"prompt_tokens":12,"completion_tokens":7,"total_tokens":19}}'
    )
    chunk = parse_sse_line(line)
    assert isinstance(chunk, ChatChunk)
    assert chunk.delta == ""
    assert chunk.finish_reason == "stop"
    assert chunk.prompt_tokens == 12 and chunk.completion_tokens == 7


def test_parse_sse_line_done_and_ignored() -> None:
    assert parse_sse_line("data: [DONE]") is DONE
    assert parse_sse_line("") is None
    assert parse_sse_line(": keep-alive") is None
    assert parse_sse_line("event: message") is None
    assert parse_sse_line("data: {not json") is None
    assert parse_sse_line('data: {"choices":[{"delta":{}}]}') is None


def _sse_body() -> bytes:
    lines = [
        'data: {"choices":[{"index":0,"delta":{"role":"assistant","content":""}}]}',
        'data: {"choices":[{"index":0,"delta":{"content":"你"}}]}',
        'data: {"choices":[{"index":0,"delta":{"content":"好"},"finish_reason":"stop"}]}',
        'data: {"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":2}}',
        "data: [DONE]",
    ]
    return ("\n\n".join(lines) + "\n\n").encode("utf-8")


@pytest.mark.asyncio
async def test_openai_compat_provider_streams_and_collects_usage() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=_sse_body()
        )

    provider = OpenAICompatProvider(
        base_url="https://api.example.com",
        api_key="sk-test",
        transport=httpx.MockTransport(handler),
    )
    assert provider.completions_url == "https://api.example.com/v1/chat/completions"

    chunks = [c async for c in provider.stream_chat([{"role": "user", "content": "hi"}], model="m1")]
    assert "".join(c.delta for c in chunks) == "你好"
    usage_chunk = [c for c in chunks if c.prompt_tokens is not None][-1]
    assert usage_chunk.prompt_tokens == 5 and usage_chunk.completion_tokens == 2
    assert captured["url"] == "https://api.example.com/v1/chat/completions"
    assert captured["auth"] == "Bearer sk-test"
    assert captured["body"]["stream"] is True
    assert captured["body"]["model"] == "m1"


def test_completions_url_keeps_v1_suffix() -> None:
    provider = OpenAICompatProvider(base_url="https://api.example.com/v1/", api_key="k")
    assert provider.completions_url == "https://api.example.com/v1/chat/completions"


@pytest.mark.asyncio
async def test_openai_compat_provider_maps_upstream_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "invalid token", "type": "auth"}})

    provider = OpenAICompatProvider(
        base_url="https://api.example.com", api_key="bad", transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ProviderError) as exc:
        _ = [c async for c in provider.stream_chat([{"role": "user", "content": "hi"}], model="m1")]
    assert exc.value.code == "MODEL_NOT_AVAILABLE"
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_fake_provider_echoes_last_user_message() -> None:
    provider = FakeProvider()
    chunks = [
        c
        async for c in provider.stream_chat(
            [{"role": "system", "content": "s"}, {"role": "user", "content": "hello"}], model="fake"
        )
    ]
    text = "".join(c.delta for c in chunks)
    assert text == "（模拟回复）hello"
    assert chunks[-1].completion_tokens and chunks[-1].prompt_tokens


def test_build_default_provider_requires_config() -> None:
    # _env_file=None：不读取本地 .env，确保断言不受部署环境影响
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url="postgresql+psycopg://u:p@127.0.0.1:5432/db",
        redis_url="redis://127.0.0.1:6379/0",
        jwt_secret="s",
        jwt_refresh_secret="s",
        encryption_key="k",
        llm_base_url=None,
        llm_api_key=None,
        llm_model=None,
    )
    with pytest.raises(ProviderError) as exc:
        build_default_provider(settings)
    assert exc.value.code == "MODEL_NOT_AVAILABLE"


def test_parse_sse_line_tool_calls_delta() -> None:
    line = (
        'data: {"choices":[{"index":0,"delta":{"tool_calls":'
        '[{"index":0,"id":"call_1","type":"function","function":{"name":"calc","arguments":"{\\"expression\\":"}}]}}]}'
    )
    chunk = parse_sse_line(line)
    assert isinstance(chunk, ChatChunk)
    assert chunk.delta == ""
    assert chunk.tool_calls and chunk.tool_calls[0]["id"] == "call_1"
    assert chunk.tool_calls[0]["name"] == "calc"
    assert chunk.tool_calls[0]["arguments"] == '{"expression":'


@pytest.mark.asyncio
async def test_openai_provider_passes_tools_payload() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode())
        lines = [
            'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"c1","type":"function",'
            '"function":{"name":"calc","arguments":"{}"}}]},"finish_reason":"tool_calls"}]}',
            "data: [DONE]",
        ]
        return httpx.Response(200, text="\n\n".join(lines) + "\n\n", headers={"content-type": "text/event-stream"})

    provider = OpenAICompatProvider(
        base_url="https://api.example.com", api_key="k", transport=httpx.MockTransport(handler)
    )
    tools = [{"type": "function", "function": {"name": "calc", "description": "d", "parameters": {}}}]
    chunks = [c async for c in provider.stream_chat([{"role": "user", "content": "hi"}], model="m", tools=tools)]
    assert captured["body"]["tools"] == tools
    assert captured["body"]["tool_choice"] == "auto"
    assert any(c.tool_calls for c in chunks)
