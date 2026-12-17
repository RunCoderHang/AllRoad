"""WebSocket /v1/stream：鉴权、cursor 回放（event_log）、订阅用户频道广播、心跳。"""
import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from ..db import SessionLocal
from ..deps import set_rls_user
from ..errors import ApiError
from ..events import make_envelope, user_channel
from ..models import EventLog, User
from ..redis_client import get_redis
from ..security import decode_token

logger = logging.getLogger("allroad")

router = APIRouter(prefix="/v1")

_REPLAY_LIMIT = 500
_HEARTBEAT_SECONDS = 25.0


async def _authenticate(token: str | None) -> uuid.UUID | None:
    if not token:
        return None
    try:
        payload = decode_token(token, "access")
        uid = uuid.UUID(str(payload["sub"]))
    except (ApiError, ValueError, KeyError):
        return None
    async with SessionLocal() as db:
        await set_rls_user(db, uid)
        user = await db.get(User, uid)
        if user is None or user.status != "active":
            return None
    return uid


@router.websocket("/stream")
async def stream(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    cursor: int = Query(default=0, ge=0),
) -> None:
    uid = await _authenticate(token)
    if uid is None:
        await websocket.close(code=4401)
        return

    # 1) 回放：event_log 中 seq > cursor 的持久事件（按 seq 升序）
    async with SessionLocal() as db:
        await set_rls_user(db, uid)
        rows = list(
            await db.scalars(
                select(EventLog)
                .where(EventLog.user_id == uid, EventLog.seq > cursor)
                .order_by(EventLog.seq.asc())
                .limit(_REPLAY_LIMIT)
            )
        )

    await websocket.accept()
    for row in rows:
        await websocket.send_json(
            make_envelope(
                event_id=row.id,
                seq=row.seq,
                user_id=row.user_id,
                type=row.type,
                payload=row.payload,
                ts=row.created_at,
            )
        )

    # 2) 订阅用户频道（Redis Pub/Sub），转发实时事件
    redis = get_redis()
    pubsub = redis.pubsub()
    channel = user_channel(uid)
    await pubsub.subscribe(channel)

    async def next_pubsub_message() -> str:
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if msg and msg.get("type") == "message":
                data = msg.get("data")
                return data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
            await asyncio.sleep(0.05)

    recv_task = asyncio.create_task(websocket.receive_json())
    pub_task = asyncio.create_task(next_pubsub_message())
    try:
        while True:
            done, _ = await asyncio.wait(
                {recv_task, pub_task},
                timeout=_HEARTBEAT_SECONDS,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                await websocket.send_json({"type": "ping"})
                continue
            if recv_task in done:
                try:
                    incoming = recv_task.result()
                except WebSocketDisconnect:
                    break
                if isinstance(incoming, dict) and incoming.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})
                recv_task = asyncio.create_task(websocket.receive_json())
            if pub_task in done:
                try:
                    data = pub_task.result()
                except Exception:  # noqa: BLE001
                    logger.exception("stream pubsub read failed")
                    break
                await websocket.send_text(data)
                pub_task = asyncio.create_task(next_pubsub_message())
    except WebSocketDisconnect:
        pass
    finally:
        for task in (recv_task, pub_task):
            task.cancel()
        try:
            await pubsub.unsubscribe(channel)
        finally:
            await pubsub.aclose()
