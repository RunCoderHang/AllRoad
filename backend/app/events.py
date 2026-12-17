"""事件信封、Outbox 写入与 Redis Pub/Sub 广播。

约定（与 contracts/events.schema.json 对齐）：
- 持久事件（写入 event_log，如 message.created）带用户内全局单调 seq（users.event_seq 原子自增），可被 cursor 回放；
- 瞬态事件（message.delta / agent.status）不落库、不参与回放，信封 seq 固定为 0。
"""
import datetime
import json
import logging
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .models import EventLog
from .redis_client import get_redis

logger = logging.getLogger("allroad")

_CHANNEL_PREFIX = "allroad:user:"


def user_channel(user_id: uuid.UUID) -> str:
    return f"{_CHANNEL_PREFIX}{user_id}"


def make_envelope(
    *,
    event_id: uuid.UUID | None,
    seq: int,
    user_id: uuid.UUID,
    type: str,
    payload: dict,
    ts: datetime.datetime | None = None,
) -> dict:
    return {
        "id": str(event_id or uuid.uuid4()),
        "seq": seq,
        "user_id": str(user_id),
        "type": type,
        "ts": (ts or datetime.datetime.now(datetime.UTC)).isoformat(),
        "payload": payload,
    }


async def append_event(db: AsyncSession, user_id: uuid.UUID, type: str, payload: dict) -> dict:
    """在当前事务内写 event_log（Outbox），原子分配用户内全局 seq，返回事件信封。"""
    seq = await db.scalar(
        text("UPDATE users SET event_seq = event_seq + 1 WHERE id = :uid RETURNING event_seq"),
        {"uid": user_id},
    )
    now = datetime.datetime.now(datetime.UTC)
    ev = EventLog(
        user_id=user_id,
        type=type,
        payload=payload,
        seq=int(seq or 0),
        created_at=now,
    )
    db.add(ev)
    await db.flush()
    return make_envelope(
        event_id=ev.id,
        seq=int(seq or 0),
        user_id=user_id,
        type=type,
        payload=payload,
        ts=now,
    )


async def publish_event(user_id: uuid.UUID, envelope: dict) -> bool:
    """广播事件到用户频道（Redis Pub/Sub）；失败只记日志并返回 False，不影响主流程。"""
    try:
        await get_redis().publish(user_channel(user_id), json.dumps(envelope, ensure_ascii=False))
        return True
    except Exception:  # noqa: BLE001
        logger.exception("publish_event failed: user=%s type=%s", user_id, envelope.get("type"))
        return False


async def mark_delivered(db: AsyncSession, event_id: str | uuid.UUID) -> None:
    """标记 Outbox 事件已投递（delivered_at）；未标记的事件由 Outbox Relay 兜底重投。"""
    await db.execute(
        text("UPDATE event_log SET delivered_at = now() WHERE id = :id AND delivered_at IS NULL"),
        {"id": uuid.UUID(str(event_id))},
    )
    await db.commit()
