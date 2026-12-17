"""Outbox Relay：轮询 event_log 中未投递的事件 → Redis Pub/Sub → 标记 delivered_at。

正常路径下业务代码在事务提交后立即 publish 并 mark_delivered（低延迟）；
若进程在提交后崩溃、或其它写入方只写了 event_log，则 Relay 在宽限期（1s）后兜底重投，
保证至少一次投递（客户端可按事件 id / seq 去重）。
"""
import asyncio
import datetime
import logging

from sqlalchemy import select, text

from .db import SessionLocal
from .events import make_envelope, publish_event
from .models import EventLog

logger = logging.getLogger("allroad")

RELAY_INTERVAL_SECONDS = 1.0
RELAY_GRACE_SQL = text("now() - interval '1 second'")
RELAY_BATCH_LIMIT = 100


async def relay_once() -> int:
    """投递一批到期未投递事件，返回本次成功投递条数。"""
    delivered = 0
    async with SessionLocal() as db:
        rows = list(
            await db.scalars(
                select(EventLog)
                .where(EventLog.delivered_at.is_(None), EventLog.created_at <= RELAY_GRACE_SQL)
                .order_by(EventLog.seq.asc())
                .limit(RELAY_BATCH_LIMIT)
            )
        )
        if not rows:
            return 0
        now = datetime.datetime.now(datetime.UTC)
        for row in rows:
            envelope = make_envelope(
                event_id=row.id,
                seq=row.seq,
                user_id=row.user_id,
                type=row.type,
                payload=row.payload,
                ts=row.created_at,
            )
            if await publish_event(row.user_id, envelope):
                row.delivered_at = now
                delivered += 1
        await db.commit()
    if delivered:
        logger.info("outbox relay delivered %d event(s)", delivered)
    return delivered


async def outbox_relay_loop(stop: asyncio.Event) -> None:
    """后台常驻循环；stop.set() 后退出。异常只记日志，不中断循环。"""
    while not stop.is_set():
        try:
            await relay_once()
        except Exception:  # noqa: BLE001
            logger.exception("outbox relay iteration failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=RELAY_INTERVAL_SECONDS)
        except TimeoutError:
            pass
