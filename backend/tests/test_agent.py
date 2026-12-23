import pytest

from app.agent.context import DEFAULT_SYSTEM_PROMPT, build_context
from app.agent.providers import FakeProvider, ProviderError
from app.agent.runner import _generate_node


def test_build_context_prepends_default_system_prompt() -> None:
    ctx = build_context(None, [("user", "hi")])
    assert ctx[0] == {"role": "system", "content": DEFAULT_SYSTEM_PROMPT}
    assert ctx[1] == {"role": "user", "content": "hi"}


def test_build_context_custom_and_empty_prompt() -> None:
    ctx = build_context("你是代码评审助手", [("user", "看看这段代码")])
    assert ctx[0] == {"role": "system", "content": "你是代码评审助手"}
    ctx_no_system = build_context("", [("user", "hi")])
    assert ctx_no_system == [{"role": "user", "content": "hi"}]


def test_build_context_trims_history_and_skips_invalid() -> None:
    history = [
        ("user", "1"),
        ("assistant", "2"),
        ("tool", "忽略工具消息"),
        ("assistant", "   "),
        ("user", "3"),
    ]
    ctx = build_context("", history, max_messages=2)
    assert [m["content"] for m in ctx] == ["2", "3"]
    assert all(m["role"] in ("user", "assistant", "system") for m in ctx)


@pytest.mark.asyncio
async def test_generate_node_streams_and_accumulates_usage() -> None:
    deltas: list[tuple[str, int]] = []

    async def emit_delta(delta: str, seq: int) -> None:
        deltas.append((delta, seq))

    state = await _generate_node(
        {},
        {
            "configurable": {
                "provider": FakeProvider(reply="你好世界"),
                "model": "fake",
                "messages": [{"role": "user", "content": "hi"}],
                "temperature": None,
                "emit_delta": emit_delta,
            }
        },
    )
    assert state["reply"] == "你好世界"
    assert state["error"] is None
    assert state["fallback_used"] is False
    assert "".join(d for d, _ in deltas) == "你好世界"
    assert [seq for _, seq in deltas] == list(range(1, len(deltas) + 1))
    assert state["usage"]["completion_tokens"] >= 1


@pytest.mark.asyncio
async def test_generate_node_maps_provider_error() -> None:
    class BoomProvider:
        async def stream_chat(self, messages, *, model, temperature=None):  # type: ignore[no-untyped-def]
            raise ProviderError("MODEL_NOT_AVAILABLE", "upstream 500")
            yield  # pragma: no cover

    async def emit_delta(delta: str, seq: int) -> None:
        return None

    state = await _generate_node(
        {},
        {
            "configurable": {
                "provider": BoomProvider(),
                "model": "fake",
                "messages": [{"role": "user", "content": "hi"}],
                "temperature": None,
                "emit_delta": emit_delta,
            }
        },
    )
    assert state["error"] == "MODEL_NOT_AVAILABLE"


@pytest.mark.asyncio
async def test_generate_node_falls_back_to_next_candidate() -> None:
    class BoomProvider:
        async def stream_chat(self, messages, *, model, temperature=None):  # type: ignore[no-untyped-def]
            raise ProviderError("MODEL_NOT_AVAILABLE", "upstream 401")
            yield  # pragma: no cover

    async def emit_delta(delta: str, seq: int) -> None:
        return None

    state = await _generate_node(
        {},
        {
            "configurable": {
                "candidates": [
                    {
                        "provider": BoomProvider(),
                        "model": "bad-model",
                        "model_id": "11111111-1111-1111-1111-111111111111",
                    },
                    {
                        "provider": FakeProvider(reply="备用模型回复"),
                        "model": "good-model",
                        "model_id": "22222222-2222-2222-2222-222222222222",
                    },
                ],
                "messages": [{"role": "user", "content": "hi"}],
                "temperature": None,
                "emit_delta": emit_delta,
            }
        },
    )
    assert state["error"] is None
    assert state["reply"] == "备用模型回复"
    assert state["model"] == "good-model"
    assert state["model_id"] == "22222222-2222-2222-2222-222222222222"
    assert state["fallback_used"] is True
    assert state["attempts"] == ["bad-model", "good-model"]


@pytest.mark.asyncio
async def test_generate_node_canceled_mid_stream() -> None:
    canceled = False

    async def emit_delta(delta: str, seq: int) -> None:
        nonlocal canceled
        canceled = True

    async def should_cancel() -> bool:
        return canceled

    state = await _generate_node(
        {},
        {
            "configurable": {
                "provider": FakeProvider(reply="你好世界"),
                "model": "fake",
                "messages": [{"role": "user", "content": "hi"}],
                "temperature": None,
                "emit_delta": emit_delta,
                "should_cancel": should_cancel,
            }
        },
    )
    assert state["canceled"] is True
    assert state["error"] is None
    assert state["reply"] == "你好"


@pytest.mark.asyncio
async def test_generate_node_canceled_before_first_chunk() -> None:
    async def emit_delta(delta: str, seq: int) -> None:
        return None

    async def should_cancel() -> bool:
        return True

    state = await _generate_node(
        {},
        {
            "configurable": {
                "provider": FakeProvider(reply="不该输出"),
                "model": "fake",
                "messages": [{"role": "user", "content": "hi"}],
                "temperature": None,
                "emit_delta": emit_delta,
                "should_cancel": should_cancel,
            }
        },
    )
    assert state["canceled"] is True
    assert state["reply"] == "" and state["error"] is None
