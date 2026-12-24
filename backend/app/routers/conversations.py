import datetime
import hashlib
import json
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent.runner import cancel_key, is_generating, run_agent_turn
from ..deps import get_current_user, get_db, set_rls_user
from ..errors import ApiError
from ..events import append_event, mark_delivered, publish_event
from ..models import Conversation, IdempotencyKey, Message, User
from ..pagination import decode_cursor, encode_cursor
from ..redis_client import get_redis
from ..schemas import (
    ConversationListOut,
    ConversationOut,
    CreateConversationRequest,
    MessageOut,
    SendMessageRequest,
    UpdateConversationRequest,
)
from ..title_service import generate_conversation_title

router = APIRouter(prefix="/v1")

_IDEMPOTENCY_TTL = datetime.timedelta(hours=24)
_DEFAULT_TITLE = "新会话"


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _message_out(m: Message) -> MessageOut:
    return MessageOut(
        id=m.id,
        conversation_id=m.conversation_id,
        role=m.role,
        content=m.content,
        metadata=m.msg_metadata or {},
        seq=m.seq,
        created_at=m.created_at,
    )


def _derive_title(content: str) -> str | None:
    """用首条用户消息生成会话标题（折叠空白，最长 30 字）。"""
    text = " ".join(content.split()).strip()
    if not text:
        return None
    if len(text) > 30:
        return text[:30] + "…"
    return text


def _request_hash(conversation_id: uuid.UUID, body: SendMessageRequest) -> str:
    payload = {
        "conversation_id": str(conversation_id),
        "content": body.content,
        "model_id": str(body.model_id) if body.model_id else None,
        "reply_to": str(body.reply_to) if body.reply_to else None,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


async def _get_conversation(
    db: AsyncSession, user: User, conversation_id: uuid.UUID, *, for_update: bool = False
) -> Conversation:
    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.user_id == user.id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    conv = await db.scalar(stmt)
    if conv is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "会话不存在")
    return conv


async def _ensure_agent_owned(db: AsyncSession, user: User, agent_id: uuid.UUID | None) -> None:
    if agent_id is None:
        return
    found = await db.scalar(
        text("SELECT 1 FROM agents WHERE id = :id AND owner_user_id = :uid"),
        {"id": agent_id, "uid": user.id},
    )
    if found is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "智能体不存在")


async def _ensure_model_owned(db: AsyncSession, user: User, model_id: uuid.UUID | None) -> None:
    if model_id is None:
        return
    found = await db.scalar(
        text("SELECT 1 FROM models WHERE id = :id AND owner_user_id = :uid"),
        {"id": model_id, "uid": user.id},
    )
    if found is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "模型不存在")


# ---------------- Conversations ----------------


@router.get("/conversations", response_model=ConversationListOut, tags=["Conversations"])
async def list_conversations(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    agent_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationListOut:
    stmt = select(Conversation).where(Conversation.user_id == user.id)
    if agent_id is not None:
        stmt = stmt.where(Conversation.agent_id == agent_id)
    if cursor is not None:
        k, i = decode_cursor(cursor)
        stmt = stmt.where(tuple_(Conversation.updated_at, Conversation.id) < (k, i))
    stmt = stmt.order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(limit + 1)

    rows = list(await db.scalars(stmt))
    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = encode_cursor(rows[-1].updated_at, rows[-1].id) if has_more and rows else None
    return ConversationListOut(
        items=[ConversationOut.model_validate(r) for r in rows],
        next_cursor=next_cursor,
    )


@router.post(
    "/conversations",
    status_code=status.HTTP_201_CREATED,
    response_model=ConversationOut,
    tags=["Conversations"],
)
async def create_conversation(
    body: CreateConversationRequest | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Conversation:
    payload = body or CreateConversationRequest()
    await _ensure_agent_owned(db, user, payload.agent_id)
    await _ensure_model_owned(db, user, payload.model_id)
    conv = Conversation(
        user_id=user.id,
        title=payload.title or _DEFAULT_TITLE,
        agent_id=payload.agent_id,
        model_id=payload.model_id,
    )
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return conv


@router.get("/conversations/{id}", response_model=ConversationOut, tags=["Conversations"])
async def get_conversation(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Conversation:
    return await _get_conversation(db, user, id)


@router.patch("/conversations/{id}", response_model=ConversationOut, tags=["Conversations"])
async def update_conversation(
    id: uuid.UUID,
    body: UpdateConversationRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Conversation:
    conv = await _get_conversation(db, user, id, for_update=True)
    fields = body.model_dump(exclude_unset=True)
    if "title" in fields:
        conv.title = fields["title"]
    if "agent_id" in fields:
        await _ensure_agent_owned(db, user, fields["agent_id"])
        conv.agent_id = fields["agent_id"]
    if "model_id" in fields:
        await _ensure_model_owned(db, user, fields["model_id"])
        conv.model_id = fields["model_id"]
    if fields:
        patch = {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in fields.items()}
        envelope = await append_event(
            db, user.id, "conversation.updated", {"conversation_id": str(id), "patch": patch}
        )
        conv.updated_at = _utcnow()
        await db.commit()
        await db.refresh(conv)
        if await publish_event(user.id, envelope):
            await mark_delivered(db, envelope["id"])
    return conv


@router.delete("/conversations/{id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Conversations"])
async def delete_conversation(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    conv = await _get_conversation(db, user, id, for_update=True)
    envelope = await append_event(db, user.id, "conversation.deleted", {"conversation_id": str(id)})
    await db.delete(conv)
    await db.commit()
    if await publish_event(user.id, envelope):
        await mark_delivered(db, envelope["id"])


@router.post(
    "/conversations/{id}/stop", status_code=status.HTTP_202_ACCEPTED, tags=["Conversations"]
)
async def stop_generation(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """请求停止当前生成：写入 Redis 取消标记，Agent 循环轮询到后中断并广播 agent.status=canceled。"""
    await _get_conversation(db, user, id)
    try:
        await get_redis().set(cancel_key(id), "1", ex=120)
    except Exception as exc:  # noqa: BLE001
        raise ApiError("SERVICE_UNAVAILABLE", 503, "停止请求暂时不可用") from exc
    return {"conversation_id": str(id), "requested": True}


# ---------------- Messages ----------------


@router.get("/conversations/{id}/messages", response_model=list[MessageOut], tags=["Messages"])
async def list_messages(
    id: uuid.UUID,
    after_seq: int = Query(default=0, ge=0),
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MessageOut]:
    await _get_conversation(db, user, id)
    rows = await db.scalars(
        select(Message)
        .where(
            Message.conversation_id == id,
            Message.user_id == user.id,
            Message.seq > after_seq,
        )
        .order_by(Message.seq.asc())
        .limit(limit)
    )
    return [_message_out(m) for m in rows]


@router.post(
    "/conversations/{id}/messages",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MessageOut,
    tags=["Messages"],
)
async def send_message(
    id: uuid.UUID,
    body: SendMessageRequest,
    background_tasks: BackgroundTasks,
    idempotency_key: uuid.UUID | None = Header(default=None, alias="Idempotency-Key"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageOut | JSONResponse:
    req_hash = _request_hash(id, body)
    now = _utcnow()

    # 1) 幂等：同键 + 同请求体 → 重放首次结果；同键 + 不同请求体 → 409
    if idempotency_key is not None:
        existing = await db.get(IdempotencyKey, (user.id, idempotency_key))
        if existing is not None and existing.expires_at > now:
            if existing.request_hash != req_hash:
                raise ApiError("CONFLICT_IDEMPOTENCY", 409, "幂等键冲突：同一 Idempotency-Key 对应了不同请求体")
            return JSONResponse(status_code=existing.status_code, content=existing.response)
        if existing is not None:
            await db.delete(existing)
            await db.flush()

    # 2) 锁定会话行，串行化本会话内的 seq 分配
    conv = await _get_conversation(db, user, id, for_update=True)
    if body.model_id is not None:
        await _ensure_model_owned(db, user, body.model_id)
    if body.reply_to is not None:
        replied = await db.scalar(
            select(func.count())
            .select_from(Message)
            .where(
                Message.id == body.reply_to,
                Message.conversation_id == id,
                Message.user_id == user.id,
            )
        )
        if not replied:
            raise ApiError("RESOURCE_NOT_FOUND", 404, "被引用的消息不存在")

    max_seq = await db.scalar(
        select(func.coalesce(func.max(Message.seq), 0)).where(Message.conversation_id == id)
    )
    msg_metadata: dict = {}
    if body.reply_to is not None:
        msg_metadata["reply_to"] = str(body.reply_to)
    if body.model_id is not None:
        msg_metadata["model_id"] = str(body.model_id)
    msg = Message(
        conversation_id=id,
        user_id=user.id,
        role="user",
        content=body.content,
        msg_metadata=msg_metadata,
        seq=int(max_seq or 0) + 1,
    )
    db.add(msg)
    await db.flush()
    await db.refresh(msg)
    out = _message_out(msg)

    # 3) Outbox：同事务写 event_log（users.event_seq 原子自增分配用户内全局 seq）
    envelope = await append_event(
        db,
        user.id,
        "message.created",
        {"conversation_id": str(id), "message": out.model_dump(mode="json")},
    )
    # 首条消息：默认标题会话自动用消息内容命名，便于侧栏区分
    title_envelope = None
    if max_seq == 0 and conv.title == _DEFAULT_TITLE:
        auto_title = _derive_title(body.content)
        if auto_title:
            conv.title = auto_title
            title_envelope = await append_event(
                db, user.id, "conversation.updated", {"conversation_id": str(id), "patch": {"title": auto_title}}
            )
    conv.updated_at = now

    # 4) 幂等记录（与消息同事务落库）
    if idempotency_key is not None:
        db.add(
            IdempotencyKey(
                user_id=user.id,
                key=idempotency_key,
                request_hash=req_hash,
                status_code=status.HTTP_202_ACCEPTED,
                response=out.model_dump(mode="json"),
                expires_at=now + _IDEMPOTENCY_TTL,
            )
        )

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        # 回滚后事务级 app.user_id 已失效，需重新设置才能通过 RLS 回读
        await set_rls_user(db, user.id)
        # 并发同键：另一请求已先落库 → 回读并按其结果返回
        if idempotency_key is not None:
            existing = await db.get(IdempotencyKey, (user.id, idempotency_key))
            if existing is not None and existing.expires_at > _utcnow():
                if existing.request_hash != req_hash:
                    raise ApiError(
                        "CONFLICT_IDEMPOTENCY", 409, "幂等键冲突：同一 Idempotency-Key 对应了不同请求体"
                    ) from exc
                return JSONResponse(status_code=existing.status_code, content=existing.response)
        raise
    # 广播事件（成功即标记已投递，失败由 Outbox Relay 兜底）+ 后台触发 Agent 回合
    if await publish_event(user.id, envelope):
        await mark_delivered(db, envelope["id"])
    if title_envelope is not None and await publish_event(user.id, title_envelope):
        await mark_delivered(db, title_envelope["id"])
    try:
        await get_redis().delete(cancel_key(id))
    except Exception:  # noqa: BLE001
        pass
    background_tasks.add_task(run_agent_turn, user_id=user.id, conversation_id=id)
    if title_envelope is not None and max_seq == 0 and conv.title:
        # 首条消息已用原文兜底命名，后台再尝试用模型生成更精炼的标题（不改用户手动重命名）
        background_tasks.add_task(
            generate_conversation_title,
            user_id=user.id,
            conversation_id=id,
            content=body.content,
            base_title=conv.title,
        )
    return out


@router.post(
    "/conversations/{id}/messages/{message_id}/regenerate",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MessageOut,
    tags=["Messages"],
)
async def regenerate_message(
    id: uuid.UUID,
    message_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """重新生成指定助手消息：移除旧助手消息并后台重新触发 Agent，结果经 WS 推送。"""
    conv = await _get_conversation(db, user, id, for_update=True)
    msg = await db.scalar(
        select(Message).where(
            Message.id == message_id,
            Message.conversation_id == id,
            Message.user_id == user.id,
        )
    )
    if msg is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "消息不存在")
    if msg.role != "assistant":
        raise ApiError("VALIDATION_ERROR", 422, "只能重新生成助手消息")
    if await is_generating(id):
        raise ApiError("CONFLICT", 409, "该会话已有进行中的生成任务")

    old = _message_out(msg)
    await db.delete(msg)
    conv.updated_at = _utcnow()
    await db.commit()
    try:
        await get_redis().delete(cancel_key(id))
    except Exception:  # noqa: BLE001
        pass
    background_tasks.add_task(run_agent_turn, user_id=user.id, conversation_id=id)
    return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=old.model_dump(mode="json"))
