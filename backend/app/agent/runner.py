"""Agent 对话闭环（LangGraph 最小图）：组装上下文 → 流式调模型（支持 fallback）→ 落库 assistant + usage + Outbox。

事件：
- agent.status（瞬态，seq=0）：thinking / done / error
- message.delta（瞬态，seq=0）：流式分片，payload.seq 为分片序号（从 1 递增）
- message.created（持久，event_log 分配用户内 seq）：最终 assistant 消息
"""
import asyncio
import datetime
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from sqlalchemy import func, select, text

from ..config import get_settings
from ..db import SessionLocal
from ..deps import set_rls_user
from ..events import append_event, make_envelope, mark_delivered, publish_event
from ..kb_service import build_kb_context
from ..memory_service import build_memory_block, retrieve_memories_for_query, schedule_extraction
from ..models import Conversation, McpServer, Message, Model, ModelAttempt, ToolRun, UsageRecord, User
from ..redis_client import get_redis
from .context import (
    DEFAULT_SYSTEM_PROMPT,
    build_agent_system_prompt,
    build_context,
    build_skill_system_prompt,
)
from .mcp_client import get_server_tools, mcp_tool_full_name, server_to_config, slugify_server_name
from .model_router import resolve_model_chain
from .providers import ChatProvider, ProviderError
from .tools import ToolContext, execute_tool, openai_tool_specs

logger = logging.getLogger("allroad")


class AgentState(TypedDict, total=False):
    reply: str
    usage: dict[str, int]
    error: str | None
    canceled: bool
    fallback_used: bool
    attempts: list[str]
    model: str
    model_id: str | None
    attempt_records: list[dict[str, Any]]
    tool_records: list[dict[str, Any]]


def _generation_lock_key(conversation_id: uuid.UUID) -> str:
    return f"allroad:gen:{conversation_id}"


def cancel_key(conversation_id: uuid.UUID) -> str:
    """协作式取消标记：停止生成接口写入，生成循环轮询到后中断。"""
    return f"allroad:gen:cancel:{conversation_id}"


async def _never_cancel() -> bool:
    return False


async def is_generating(conversation_id: uuid.UUID) -> bool:
    """该会话是否有进行中的生成任务（Redis 标记，供 regenerate 冲突检测）。"""
    try:
        return bool(await get_redis().exists(_generation_lock_key(conversation_id)))
    except Exception:  # noqa: BLE001
        logger.exception("check generation lock failed")
        return False


async def _watch_cancel(
    cancel_event: asyncio.Event, should_cancel: Callable[[], Awaitable[bool]]
) -> None:
    """后台轮询取消标记，设置事件通知生成循环；不打断上游流式读取。"""
    while not cancel_event.is_set():
        try:
            if await should_cancel():
                cancel_event.set()
                return
        except Exception:  # noqa: BLE001
            return
        await asyncio.sleep(0.3)


async def _stream_round(
    *,
    provider: ChatProvider,
    working: list[dict[str, Any]],
    model_key: str,
    temperature: float | None,
    tool_specs: list[dict[str, Any]],
    emit_delta: Callable[[str, int], Awaitable[None]],
    should_cancel: Callable[[], Awaitable[bool]],
    parts: list[str],
    chunk_index: int,
    usage: dict[str, int],
) -> tuple[int, bool, dict[int, dict[str, Any]]]:
    """流式执行一轮模型调用，累积文本与工具调用分片。返回 (chunk_index, canceled, tool_acc)。"""
    tool_acc: dict[int, dict[str, Any]] = {}
    canceled = False
    cancel_event = asyncio.Event()
    if tool_specs:
        agen = provider.stream_chat(
            working, model=model_key, temperature=temperature, tools=tool_specs
        ).__aiter__()
    else:
        agen = provider.stream_chat(working, model=model_key, temperature=temperature).__aiter__()
    watcher = asyncio.create_task(_watch_cancel(cancel_event, should_cancel))
    try:
        while True:
            if cancel_event.is_set():
                canceled = True
                break
            next_task = asyncio.ensure_future(agen.__anext__())
            wait_task = asyncio.ensure_future(cancel_event.wait())
            await asyncio.wait({next_task, wait_task}, return_when=asyncio.FIRST_COMPLETED)
            if cancel_event.is_set():
                next_task.cancel()
                try:
                    await next_task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
                canceled = True
                break
            wait_task.cancel()
            try:
                chunk = next_task.result()
            except StopAsyncIteration:
                break
            if chunk.delta:
                parts.append(chunk.delta)
                chunk_index += 1
                await emit_delta(chunk.delta, chunk_index)
            if chunk.prompt_tokens is not None:
                usage["prompt_tokens"] = int(chunk.prompt_tokens)
            if chunk.completion_tokens is not None:
                usage["completion_tokens"] = int(chunk.completion_tokens)
            for frag in chunk.tool_calls or []:
                idx = int(frag.get("index") or 0)
                slot = tool_acc.setdefault(idx, {"id": None, "name": "", "arguments": ""})
                if frag.get("id") and not slot["id"]:
                    slot["id"] = str(frag["id"])
                name = frag.get("name")
                if name:
                    if not slot["name"]:
                        slot["name"] = str(name)
                    elif str(name) not in slot["name"]:
                        slot["name"] += str(name)
                arg = frag.get("arguments")
                if arg:
                    slot["arguments"] += str(arg)
            if cancel_event.is_set() or await should_cancel():
                canceled = True
                break
    finally:
        cancel_event.set()
        watcher.cancel()
        try:
            await watcher
        except asyncio.CancelledError:
            pass
        aclose = getattr(agen, "aclose", None)
        if aclose is not None:
            try:
                await aclose()
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
    return chunk_index, canceled, tool_acc


async def _generate_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    cfg = config["configurable"]
    messages: list[dict[str, Any]] = cfg["messages"]
    temperature: float | None = cfg.get("temperature")
    emit_delta: Callable[[str, int], Awaitable[None]] = cfg["emit_delta"]
    should_cancel: Callable[[], Awaitable[bool]] = cfg.get("should_cancel") or _never_cancel
    # 候选模型链：优先 candidates（多模型 + fallback），兼容单 provider/model 注入
    candidates: list[dict[str, Any]] = list(cfg.get("candidates") or [])
    if not candidates:
        candidates = [
            {
                "provider": cfg["provider"],
                "model": cfg["model"],
                "model_id": cfg.get("model_id"),
            }
        ]
    tool_specs: list[dict[str, Any]] = list(cfg.get("tools") or [])
    max_tool_rounds = int(cfg.get("max_tool_rounds") or 4)
    tool_timeout = float(cfg.get("tool_timeout") or 15.0)
    tool_ctx = ToolContext(
        user_id=cfg.get("user_id"),
        db=cfg.get("db"),
        kb_connector_ids=list(cfg.get("kb_connector_ids") or []),
        mcp_tools=dict(cfg.get("mcp_tools") or {}),
    )

    parts: list[str] = []
    chunk_index = 0
    last_error: str | None = None
    attempted: list[str] = []
    records: list[dict[str, Any]] = []
    all_tool_records: list[dict[str, Any]] = []

    def _note(key: str, cid: Any, outcome: str, code: str | None = None) -> None:
        records.append(
            {
                "model_key": key,
                "model_id": str(cid) if cid else None,
                "outcome": outcome,
                "error_code": code,
            }
        )

    for candidate in candidates:
        provider: ChatProvider = candidate["provider"]
        model_key: str = candidate["model"]
        attempted.append(model_key)
        usage = {"prompt_tokens": 0, "completion_tokens": 0}
        canceled = False
        working: list[dict[str, Any]] = list(messages)
        cand_tool_records: list[dict[str, Any]] = []
        max_rounds = max_tool_rounds if tool_specs else 0

        try:
            for round_idx in range(max_rounds + 1):
                chunk_index, canceled, tool_acc = await _stream_round(
                    provider=provider,
                    working=working,
                    model_key=model_key,
                    temperature=temperature,
                    tool_specs=tool_specs,
                    emit_delta=emit_delta,
                    should_cancel=should_cancel,
                    parts=parts,
                    chunk_index=chunk_index,
                    usage=usage,
                )
                if canceled or not tool_acc:
                    break
                calls: list[dict[str, str]] = []
                for idx in sorted(tool_acc):
                    slot = tool_acc[idx]
                    if not slot.get("name"):
                        continue
                    calls.append(
                        {
                            "id": slot.get("id") or f"call_{uuid.uuid4().hex[:12]}",
                            "name": str(slot["name"]),
                            "arguments": slot.get("arguments") or "{}",
                        }
                    )
                if not calls or round_idx >= max_rounds:
                    break
                working.append(
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": c["id"],
                                "type": "function",
                                "function": {"name": c["name"], "arguments": c["arguments"]},
                            }
                            for c in calls
                        ],
                    }
                )
                stop_after_tools = False
                for call in calls:
                    if await should_cancel():
                        canceled = True
                        stop_after_tools = True
                        break
                    result = await execute_tool(
                        call["name"], call["arguments"], tool_ctx, timeout=tool_timeout
                    )
                    try:
                        parsed_args = json.loads(call["arguments"] or "{}")
                    except Exception:  # noqa: BLE001
                        parsed_args = {"raw": str(call["arguments"])[:300]}
                    if not isinstance(parsed_args, dict):
                        parsed_args = {"value": parsed_args}
                    cand_tool_records.append(
                        {
                            "tool_name": call["name"],
                            "args": parsed_args,
                            "status": "ok" if result.ok else "error",
                            "result": {"content": result.content[:1000]},
                        }
                    )
                    logger.info(
                        "tool executed: conversation=%s tool=%s ok=%s",
                        cfg.get("conversation_id"),
                        call["name"],
                        result.ok,
                    )
                    working.append(
                        {"role": "tool", "tool_call_id": call["id"], "content": result.content[:4000]}
                    )
                if stop_after_tools:
                    break
        except ProviderError as exc:
            last_error = exc.code or "MODEL_NOT_AVAILABLE"
            _note(model_key, candidate.get("model_id"), "failed", last_error)
            logger.warning("model candidate failed: model=%s code=%s detail=%s", model_key, exc.code, exc)
            if parts:
                break  # 已输出部分内容，无法再切换候选
            continue
        except Exception:  # noqa: BLE001
            last_error = "MODEL_NOT_AVAILABLE"
            _note(model_key, candidate.get("model_id"), "failed", last_error)
            logger.exception("model candidate unexpected error: model=%s", model_key)
            if parts:
                break
            continue
        all_tool_records.extend(cand_tool_records)
        if canceled:
            _note(model_key, candidate.get("model_id"), "canceled")
            return {
                "reply": "".join(parts),
                "usage": usage,
                "error": None,
                "canceled": True,
                "fallback_used": len(attempted) > 1,
                "attempts": attempted,
                "model": model_key,
                "model_id": str(candidate["model_id"]) if candidate.get("model_id") else None,
                "attempt_records": records,
                "tool_records": all_tool_records,
            }
        _note(model_key, candidate.get("model_id"), "success")
        return {
            "reply": "".join(parts),
            "usage": usage,
            "error": None,
            "canceled": False,
            "fallback_used": len(attempted) > 1,
            "attempts": attempted,
            "model": model_key,
            "model_id": str(candidate["model_id"]) if candidate.get("model_id") else None,
            "attempt_records": records,
            "tool_records": all_tool_records,
        }

    return {
        "reply": "".join(parts),
        "usage": {"prompt_tokens": 0, "completion_tokens": 0},
        "error": last_error or "MODEL_NOT_AVAILABLE",
        "canceled": False,
        "fallback_used": False,
        "attempts": attempted,
        "attempt_records": records,
        "tool_records": [],
    }


async def _persist_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    if state.get("error"):
        return {}
    canceled = bool(state.get("canceled"))
    if canceled and not (state.get("reply") or "").strip():
        return {}
    cfg = config["configurable"]
    db = cfg["db"]
    user_id: uuid.UUID = cfg["user_id"]
    conversation_id: uuid.UUID = cfg["conversation_id"]
    assistant_id: uuid.UUID = cfg["assistant_message_id"]
    model_key: str = state.get("model") or cfg.get("model") or ""
    raw_model_id = state.get("model_id")
    model_id: uuid.UUID | None = uuid.UUID(raw_model_id) if raw_model_id else None
    publish: Callable[[dict], Awaitable[None]] = cfg["publish"]

    reply = state.get("reply") or ""
    usage = state.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens", 0))
    completion_tokens = int(usage.get("completion_tokens", 0))

    cost = Decimal("0")
    if model_id is not None:
        model = await db.scalar(
            select(Model).where(Model.id == model_id, Model.owner_user_id == user_id)
        )
        if model is not None:
            cost = compute_cost(prompt_tokens, completion_tokens, model.price_in, model.price_out)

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
    metadata: dict[str, Any] = {
        "model": model_key,
        "usage": usage,
        "fallback_used": bool(state.get("fallback_used")),
        "attempts": list(state.get("attempts") or []),
    }
    if canceled:
        metadata["canceled"] = True
    if cfg.get("kb_meta"):
        metadata["kb"] = cfg["kb_meta"]
    if cfg.get("memory_used"):
        metadata["memory_count"] = int(cfg["memory_used"])
    if cfg.get("skills_meta"):
        metadata["skills"] = list(cfg["skills_meta"])
    tool_records = list(state.get("tool_records") or [])
    if tool_records:
        metadata["tools"] = [{"name": r["tool_name"], "status": r["status"]} for r in tool_records]

    db.add(
        UsageRecord(
            user_id=user_id,
            model_id=model_id,
            conversation_id=conversation_id,
            purpose="main",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost=cost,
        )
    )
    await db.flush()
    # 每日预算：达到 80% 提醒，超过 100% 标记 exceeded（只提醒不阻断）
    budget_raw = await db.scalar(select(User.daily_cost_budget).where(User.id == user_id))
    budget_val = float(budget_raw) if budget_raw is not None else 0.0
    if budget_val > 0:
        day_start = datetime.datetime.combine(now.date(), datetime.time.min, tzinfo=datetime.UTC)
        today_total = float(
            await db.scalar(
                select(func.coalesce(func.sum(UsageRecord.cost), 0)).where(
                    UsageRecord.user_id == user_id,
                    UsageRecord.created_at >= day_start,
                )
            )
            or 0
        )
        bstatus = compute_budget_status(today_total, budget_val)
        if bstatus == "exceeded":
            metadata["budget_status"] = "exceeded"
            logger.warning(
                "daily cost budget exceeded: user=%s today_cost=%.6f budget=%s",
                user_id,
                today_total,
                budget_val,
            )
        elif bstatus == "warning":
            metadata["budget_status"] = "warning"
    if budget_val > 0:
        metadata["today_cost"] = round(today_total, 6)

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
    for rec in tool_records:
        db.add(
            ToolRun(
                message_id=assistant_id,
                user_id=user_id,
                tool_name=str(rec.get("tool_name") or "")[:100],
                args=rec.get("args") or {},
                result=rec.get("result"),
                status=str(rec.get("status") or "ok")[:20],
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


async def _load_agent_config(
    db: Any, user_id: uuid.UUID, agent_id: uuid.UUID | None
) -> tuple[str, dict[str, Any], uuid.UUID | None]:
    """读取会话绑定智能体的配置：返回 (系统提示词, params, 默认模型 id)。"""
    if agent_id is None:
        return DEFAULT_SYSTEM_PROMPT, {}, None
    row = (
        await db.execute(
            text(
                "SELECT system_prompt, tone, examples, params, default_model_id "
                "FROM agents WHERE id = :id AND owner_user_id = :uid"
            ),
            {"id": agent_id, "uid": user_id},
        )
    ).first()
    if row is None:
        return DEFAULT_SYSTEM_PROMPT, {}, None
    prompt = build_agent_system_prompt(row.system_prompt, tone=row.tone, examples=row.examples)
    params = row.params if isinstance(row.params, dict) else {}
    default_model_id = row.default_model_id if isinstance(row.default_model_id, uuid.UUID) else None
    return prompt, params, default_model_id


async def _load_agent_skills(
    db: Any, user_id: uuid.UUID, agent_id: uuid.UUID | None
) -> list[dict[str, Any]]:
    """读取智能体绑定的已启用技能（按技能创建时间升序）；未绑定返回空列表。"""
    if agent_id is None:
        return []
    rows = (
        await db.execute(
            text(
                "SELECT s.id, s.name, s.description, s.system_prompt, s.examples, "
                "s.tool_allowlist, s.kb_connector_ids, s.model_id "
                "FROM agent_skills ask JOIN skills s ON s.id = ask.skill_id "
                "WHERE ask.agent_id = :aid AND s.owner_user_id = :uid AND s.enabled = true "
                "ORDER BY s.created_at ASC, s.id ASC"
            ),
            {"aid": agent_id, "uid": user_id},
        )
    ).all()
    skills: list[dict[str, Any]] = []
    for row in rows:
        model_id = row.model_id if isinstance(row.model_id, uuid.UUID) else None
        skills.append(
            {
                "id": row.id,
                "name": row.name,
                "description": row.description,
                "system_prompt": row.system_prompt,
                "examples": row.examples or [],
                "tool_allowlist": [str(t) for t in (row.tool_allowlist or [])],
                "kb_connector_ids": list(row.kb_connector_ids or []),
                "model_id": model_id,
            }
        )
    return skills


def _effective_tool_names(agent_tools: list[str], skills: list[dict[str, Any]]) -> list[str]:
    """按绑定技能收窄可用工具（技能不授予智能体未勾选的工具）。

    - 所有技能都未声明 tool_allowlist（为空）时，保持智能体工具不变；
    - 只要有一个技能声明了白名单，则取「各技能白名单并集」与智能体工具的交集（保持原顺序）。
    """
    base = [str(t) for t in agent_tools]
    restricted: set[str] = set()
    has_restriction = False
    for skill in skills or []:
        allow = [str(t) for t in (skill.get("tool_allowlist") or [])]
        if allow:
            has_restriction = True
            restricted.update(allow)
    if not has_restriction:
        return base
    return [t for t in base if t in restricted]


def _merge_kb_connector_ids(
    agent_kb_ids: list[uuid.UUID], skills: list[dict[str, Any]]
) -> list[uuid.UUID]:
    """智能体知识库连接器 + 各技能声明的连接器，去重并保持顺序。"""
    merged: list[uuid.UUID] = list(agent_kb_ids or [])
    seen = {str(cid) for cid in merged}
    for skill in skills or []:
        for cid in skill.get("kb_connector_ids") or []:
            key = str(cid)
            if key not in seen:
                seen.add(key)
                merged.append(cid)
    return merged


def _skill_default_model_id(skills: list[dict[str, Any]]) -> uuid.UUID | None:
    """第一个声明了默认模型的技能；都没有返回 None。"""
    for skill in skills or []:
        model_id = skill.get("model_id")
        if isinstance(model_id, uuid.UUID):
            return model_id
    return None


def _skill_meta(skills: list[dict[str, Any]]) -> list[dict[str, str]]:
    """写入助手消息 metadata.skills 的精简信息。"""
    meta: list[dict[str, str]] = []
    for skill in skills or []:
        sid = skill.get("id")
        if sid is None:
            continue
        meta.append({"id": str(sid), "name": str(skill.get("name") or "")})
    return meta


def _resolve_temperature(
    agent_params: dict[str, Any], binding_params: dict[str, Any], default: float
) -> float:
    """温度优先级：智能体 params.temperature > 绑定 params.temperature > 全局默认。"""
    for source in (agent_params, binding_params):
        raw = source.get("temperature")
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return float(raw)
    return default


def compute_budget_status(today_cost: float, budget: float | None) -> str:
    """预算状态：未设置 -> unset；>=100% -> exceeded；>=80% -> warning；其余 ok。"""
    if budget is None or budget <= 0:
        return "unset"
    ratio = today_cost / budget
    if ratio >= 1:
        return "exceeded"
    if ratio >= 0.8:
        return "warning"
    return "ok"


def compute_cost(
    prompt_tokens: int,
    completion_tokens: int,
    price_in: Decimal | float | None,
    price_out: Decimal | float | None,
) -> Decimal:
    """按 models 表单价（每百万 tokens）估算成本，保留 6 位小数。"""
    def _price(value: Decimal | float | None) -> Decimal:
        if value is None:
            return Decimal("0")
        return Decimal(str(value))

    tokens_in = max(int(prompt_tokens), 0)
    tokens_out = max(int(completion_tokens), 0)
    total = (Decimal(tokens_in) * _price(price_in) + Decimal(tokens_out) * _price(price_out)) / Decimal(1_000_000)
    return total.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


async def _resolve_override_model_id(
    conv: Conversation,
    rows: list[Message],
    agent_default_model_id: uuid.UUID | None = None,
    skill_default_model_id: uuid.UUID | None = None,
) -> uuid.UUID | None:
    """本次回合的模型覆盖：最后一条用户消息 metadata.model_id > 会话 model_id > 智能体默认模型 > 技能默认模型。"""
    override: uuid.UUID | None = conv.model_id or agent_default_model_id or skill_default_model_id
    for m in reversed(rows):
        if m.role == "user":
            raw = (m.msg_metadata or {}).get("model_id")
            if raw:
                try:
                    override = uuid.UUID(str(raw))
                except ValueError:
                    pass
            break
    return override


async def run_agent_turn(
    *,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    provider: ChatProvider | None = None,
    model: str | None = None,
) -> None:
    """一次对话回合：读取历史 → 解析模型链 → 流式生成 → 落库 assistant 消息 + usage + 事件。"""
    settings = get_settings()
    lock_key = _generation_lock_key(conversation_id)
    try:
        await get_redis().set(lock_key, "1", ex=120)
    except Exception:  # noqa: BLE001
        logger.exception("set generation lock failed")

    try:
        await _run_turn(
            settings=settings,
            user_id=user_id,
            conversation_id=conversation_id,
            provider=provider,
            model=model,
        )
    finally:
        try:
            await get_redis().delete(lock_key, cancel_key(conversation_id))
        except Exception:  # noqa: BLE001
            logger.exception("delete generation lock failed")


async def _run_turn(
    *,
    settings: Any,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    provider: ChatProvider | None,
    model: str | None,
) -> None:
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
        system_prompt, agent_params, agent_default_model_id = await _load_agent_config(
            db, user_id, conv.agent_id
        )
        last_user_text = next((m.content for m in reversed(rows) if m.role == "user"), "")
        kb_block = ""
        kb_meta: dict[str, Any] = {}
        kb_ids: list[uuid.UUID] = []
        allowed_tool_names: list[str] = []
        skills: list[dict[str, Any]] = []
        if conv.agent_id is not None:
            agent_row = (
                await db.execute(
                    text(
                        "SELECT kb_connector_ids, tool_allowlist FROM agents "
                        "WHERE id = :id AND owner_user_id = :uid"
                    ),
                    {"id": conv.agent_id, "uid": user_id},
                )
            ).first()
            if agent_row is not None:
                kb_ids = list(agent_row[0] or [])
                allowed_tool_names = [str(t) for t in (agent_row[1] or [])]
            skills = await _load_agent_skills(db, user_id, conv.agent_id)
        # 技能运行时：提示词补充 + 工具白名单收窄 + 知识库连接器合并 + 默认模型兜底
        skill_block = build_skill_system_prompt(skills)
        skill_default_model_id = _skill_default_model_id(skills)
        skill_meta = _skill_meta(skills)
        kb_ids = _merge_kb_connector_ids(kb_ids, skills)
        allowed_tool_names = _effective_tool_names(allowed_tool_names, skills)
        if kb_ids and last_user_text.strip():
            kb_block, kb_meta = await build_kb_context(
                db, user_id=user_id, connector_ids=kb_ids, query=last_user_text
            )
        mem_block = ""
        memory_used = 0
        if last_user_text.strip():
            try:
                memories = await retrieve_memories_for_query(db, user_id, last_user_text)
                if memories:
                    mem_block = build_memory_block(memories)
                    memory_used = len(memories)
            except Exception:  # noqa: BLE001
                logger.exception("retrieve memories failed: conversation=%s", conversation_id)
        skill_prefix = f"\n\n{skill_block}" if skill_block else ""
        messages = build_context(
            system_prompt + skill_prefix + kb_block + mem_block,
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

        async def should_cancel() -> bool:
            try:
                return bool(await get_redis().exists(cancel_key(conversation_id)))
            except Exception:  # noqa: BLE001
                return False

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

        binding_params: dict[str, Any] = {}
        if provider is not None:
            candidates: list[dict[str, Any]] = [
                {"provider": provider, "model": model or settings.llm_model or "fake", "model_id": None}
            ]
        else:
            override_id = await _resolve_override_model_id(
                conv, rows, agent_default_model_id, skill_default_model_id
            )
            try:
                chain = await resolve_model_chain(
                    db, user_id, override_model_id=override_id, settings=settings
                )
            except ProviderError as exc:
                logger.warning("agent turn skipped: %s", exc)
                await emit_status("error", exc.code or "MODEL_NOT_AVAILABLE")
                return
            if chain:
                binding_params = chain[0].params
            candidates = [
                {"provider": rm.provider, "model": rm.model_key, "model_id": rm.model_id} for rm in chain
            ]

        tool_specs = openai_tool_specs(allowed_tool_names)
        mcp_tools_map: dict[str, Any] = {}
        if any(n.startswith("mcp__") for n in allowed_tool_names):
            srv_rows = list(
                await db.scalars(
                    select(McpServer).where(
                        McpServer.owner_user_id == user_id, McpServer.enabled.is_(True)
                    )
                )
            )
            for srv in srv_rows:
                slug = slugify_server_name(srv.name)
                prefix = f"mcp__{slug}__"
                if not any(n.startswith(prefix) for n in allowed_tool_names):
                    continue
                srv_cfg = server_to_config(srv)
                try:
                    mcp_tools = await get_server_tools(srv_cfg, use_cache=True, timeout=8.0)
                except Exception:  # noqa: BLE001
                    logger.warning("mcp tools list failed: server=%s", srv.name)
                    continue
                for t in mcp_tools:
                    full = mcp_tool_full_name(slug, t["name"])
                    if full in allowed_tool_names:
                        mcp_tools_map[full] = (srv_cfg, t["name"])
                        tool_specs.append(
                            {
                                "type": "function",
                                "function": {
                                    "name": full,
                                    "description": t.get("description") or f"MCP 工具 {t['name']}",
                                    "parameters": t.get("inputSchema")
                                    or {"type": "object", "properties": {}},
                                },
                            }
                        )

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
                        "candidates": candidates,
                        "model": candidates[0]["model"],
                        "messages": messages,
                        "temperature": _resolve_temperature(
                            agent_params, binding_params, settings.llm_temperature
                        ),
                        "emit_delta": emit_delta,
                        "should_cancel": should_cancel,
                        "kb_meta": kb_meta,
                        "tools": tool_specs,
                        "kb_connector_ids": kb_ids,
                        "mcp_tools": mcp_tools_map,
                        "memory_used": memory_used,
                        "skills_meta": skill_meta,
                        "publish": publish_persisted,
                    }
                },
            )
        except Exception:  # noqa: BLE001
            logger.exception("agent graph failed: conversation=%s", conversation_id)
            await db.rollback()
            await emit_status("error", "MODEL_NOT_AVAILABLE")
            return

        records: list[dict[str, Any]] = list(result.get("attempt_records") or [])
        if records:
            fallback = bool(result.get("fallback_used"))
            for idx, rec in enumerate(records):
                is_last = idx == len(records) - 1
                raw_mid = rec.get("model_id")
                try:
                    db.add(
                        ModelAttempt(
                            user_id=user_id,
                            conversation_id=conversation_id,
                            model_key=str(rec["model_key"])[:200],
                            model_id=uuid.UUID(raw_mid) if raw_mid else None,
                            outcome=str(rec.get("outcome") or "failed")[:16],
                            error_code=rec.get("error_code"),
                            fallback_used=bool(fallback and is_last),
                        )
                    )
                except Exception:  # noqa: BLE001
                    logger.exception("build model attempt record failed")
            try:
                await db.commit()
            except Exception:  # noqa: BLE001
                logger.exception("persist model attempts failed")
                await db.rollback()

        if result.get("error"):
            await emit_status("error", str(result["error"]))
            return
        if result.get("canceled"):
            await emit_status("canceled")
            return
        await emit_status("done")
        reply_text = str(result.get("reply") or "")
        if reply_text.strip() and last_user_text.strip():
            try:
                schedule_extraction(user_id, conversation_id, last_user_text, reply_text)
            except Exception:  # noqa: BLE001
                logger.exception("schedule memory extraction failed: conversation=%s", conversation_id)
