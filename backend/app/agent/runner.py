"""Agent 对话闭环（LangGraph 最小图）：组装上下文 → 流式调模型 → 落库 assistant + usage + Outbox 事件。

事件：
- agent.status（瞬态，seq=0）：thinking / done / error
- message.delta（瞬态，seq=0）：流式分片，payload.seq 为分片序号（从 1 递增）
- message.created（持久，event_log 分配用户内 seq）：最终 assistant 消息
"""
import datetime
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from sqlalchemy import func, select

from ..config import get_settings
from ..db import SessionLocal
from ..deps import set_rls_user
from ..events import append_event, make_envelope, mark_delivered, publish_event
from ..models import Conversation, Message, UsageRecord
from .context import DEFAULT_SYSTEM_PROMPT, build_context
from .providers import ChatProvider, ProviderError, build_default_provider

logger = logging.getLogger("allroad")


class AgentState(TypedDict, total=False):
    reply: str
    usage: dict[str, int]
    error: str | None


async def _generate_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    cfg = config["configurable"]
    provider: ChatProvider = cfg["provider"]
    model: str = cfg["model"]
    messages: list[dict[str, str]] = cfg["messages"]
    temperature: float | None = cfg.get("temperature")
    emit_delta: Callable[[str, int], Awaitable[None]] = cfg["emit_delta"]

    parts: list[str] = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    chunk_index = 0
    try:
        async for chunk in provider.stream_chat(messages, model=model, temperature=temperature):
            if chunk.delta:
                parts.append(chunk.delta)
                chunk_index += 1
                await emit_delta(chunk.delta, chunk_index)
            if chunk.prompt_tokens is not None:
                usage["prompt_tokens"] = int(chunk.prompt_tokens)
            if chunk.completion_tokens is not None:
                usage["completion_tokens"] = int(chunk.completion_tokens)
    except ProviderError as exc:
        logger.warning("agent generate failed: code=%s detail=%s", exc.code, exc)
        return {"error": exc.code or "MODEL_NOT_AVAILABLE", "reply": "".join(parts), "usage": usage}
    except Exception:  # noqa: BLE001
        logger.exception("agent generate unexpected error")
        return {"error": "MODEL_NOT_AVAILABLE", "reply": "".join(parts), "usage": usage}
    return {"reply": "".join(parts), "usage": usage, "error": None}


async def _persist_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    if state.get("error"):
        return {}
    cfg = config["configurable"]
    db = cfg["db"]
    user_id: uuid.UUID = cfg["user_id"]
    conversation_id: uuid.UUID = cfg["conversation_id"]
    assistant_id: uuid.UUID = cfg["assistant_message_id"]
    model: str = cfg["model"]
    publish: Callable[[dict], Awaitable[None]] = cfg["publish"]

    reply = state.get("reply") or ""
    usage = state.get("usage") or {}

    conv = await db.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .with_for_update()
    )
    if conv is None:
        return {}
    max_seq = await db.scalar(
        select(func.coalesce(func.max(Message.seq), 0)).where(Message.conversation_id == conversation_id)
    )
    now = datetime.datetime.now(datetime.UTC)
    metadata = {"model": model, "usage": usage}
    msg = Message(
        id=assistant_id,
        conversation_id=conversation_id,
        user_id=user_id,
        role="assistant",
        content=reply,
        msg_metadata=metadata,
        seq=int(max_seq or 0) + 1,
        created_at=now,
    )
    db.add(msg)
    db.add(
        UsageRecord(
            user_id=user_id,
            model_id=None,
            conversation_id=conversation_id,
            purpose="main",
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            cost=0,
        )
    )
    conv.updated_at = now
    await db.flush()

    payload_message = {
        "id": str(assistant_id),
        "conversation_id": str(conversation_id),
        "role": "assistant",
        "content": reply,
        "metadata": metadata,
        "seq": msg.seq,
        "created_at": now.isoformat(),
    }
    envelope = await append_event(
        db, user_id, "message.created", {"conversation_id": str(conversation_id), "message": payload_message}
    )
    await db.commit()
    await publish(envelope)
    return {}


_compiled: Any = None


def get_agent_graph() -> Any:
    global _compiled
    if _compiled is None:
        builder = StateGraph(AgentState)
        builder.add_node("generate", _generate_node)
        builder.add_node("persist", _persist_node)
        builder.add_edge(START, "generate")
        builder.add_edge("generate", "persist")
        builder.add_edge("persist", END)
        _compiled = builder.compile()
    return _compiled


async def _load_system_prompt(db: Any, user_id: uuid.UUID, agent_id: uuid.UUID | None) -> str:
    if agent_id is not None:
        from sqlalchemy import text

        prompt = await db.scalar(
            text("SELECT system_prompt FROM agents WHERE id = :id AND owner_user_id = :uid"),
            {"id": agent_id, "uid": user_id},
        )
        if isinstance(prompt, str) and prompt.strip():
            return prompt
    return DEFAULT_SYSTEM_PROMPT


async def run_agent_turn(
    *,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    provider: ChatProvider | None = None,
    model: str | None = None,
) -> None:
    """一次对话回合：读取历史 → 调模型（流式）→ 落库 assistant 消息 + usage + 事件。"""
    settings = get_settings()
    async with SessionLocal() as db:
        await set_rls_user(db, user_id)
        conv = await db.scalar(
            select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        )
        if conv is None:
            return
        rows = list(
            await db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id, Message.user_id == user_id)
                .order_by(Message.seq.asc())
            )
        )
        system_prompt = await _load_system_prompt(db, user_id, conv.agent_id)
        messages = build_context(
            system_prompt,
            [(m.role, m.content) for m in rows],
            max_messages=settings.llm_context_messages,
        )
        assistant_id = uuid.uuid4()

        async def emit_status(status: str, detail: str | None = None) -> None:
            payload: dict[str, Any] = {"conversation_id": str(conversation_id), "status": status}
            if detail:
                payload["detail"] = detail
            await publish_event(
                user_id,
                make_envelope(event_id=None, seq=0, user_id=user_id, type="agent.status", payload=payload),
            )

        async def emit_delta(delta: str, chunk_seq: int) -> None:
            await publish_event(
                user_id,
                make_envelope(
                    event_id=None,
                    seq=0,
                    user_id=user_id,
                    type="message.delta",
                    payload={
                        "conversation_id": str(conversation_id),
                        "message_id": str(assistant_id),
                        "delta": delta,
                        "seq": chunk_seq,
                    },
                ),
            )

        try:
            if provider is None:
                active_provider, model_name = build_default_provider(settings)
            else:
                active_provider = provider
                model_name = model or settings.llm_model or "fake"
        except ProviderError as exc:
            logger.warning("agent turn skipped: %s", exc)
            await emit_status("error", exc.code or "MODEL_NOT_AVAILABLE")
            return

        async def publish_persisted(envelope: dict) -> None:
            if await publish_event(user_id, envelope):
                await mark_delivered(db, envelope["id"])

        await emit_status("thinking")
        try:
            result = await get_agent_graph().ainvoke(
                {},
                config={
                    "configurable": {
                        "db": db,
                        "user_id": user_id,
                        "conversation_id": conversation_id,
                        "assistant_message_id": assistant_id,
                        "provider": active_provider,
                        "model": model_name,
                        "messages": messages,
                        "temperature": settings.llm_temperature,
                        "emit_delta": emit_delta,
                        "publish": publish_persisted,
                    }
                },
            )
        except Exception:  # noqa: BLE001
            logger.exception("agent graph failed: conversation=%s", conversation_id)
            await db.rollback()
            await emit_status("error", "MODEL_NOT_AVAILABLE")
            return

        if result.get("error"):
            await emit_status("error", str(result["error"]))
            return
        await emit_status("done")
