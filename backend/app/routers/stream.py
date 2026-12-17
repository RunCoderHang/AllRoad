"""WebSocket /v1/stream：鉴权、cursor 回放（event_log）、订阅用户频道广播、心跳、设备在线状态。"""
import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from ..db import SessionLocal
from ..deps import set_rls_user
from ..errors import ApiError
from ..events import make_envelope, publish_event, user_channel
from ..models import EventLog, User
from ..redis_client import get_redis
from ..security import decode_token

logger = logging.getLogger("allroad")

router = APIRouter(prefix="/v1")

_REPLAY_LIMIT = 500
_HEARTBEAT_SECONDS = 25.0
_PRESENCE_TTL_SECONDS = 90


def presence_key(user_id: uuid.UUID, device_id: uuid.UUID) -> str:
    return f"allroad:presence:{user_id}:{device_id}"


async def _authenticate(token: str | None) -> tuple[uuid.UUID, uuid.UUID | None] | None:
    """返回 (user_id, device_id?)；token 非法/用户不可用返回 None。"""
    if not token:
        return None
    try:
        payload = decode_token(token, "access")
        uid = uuid.UUID(str(payload["sub"]))
        did: uuid.UUID | None = None
        raw_did = payload.get("did")
        if isinstance(raw_did, str) and raw_did:
            try:
                did = uuid.UUID(raw_did)
            except ValueError:
                did = None
    except (ApiError, ValueError, KeyError):
        return None
    async with SessionLocal() as db:
        await set_rls_user(db, uid)
        user = await db.get(User, uid)
        if user is None or user.status != "active":
            return None
    return uid, did


async def _publish_presence(uid: uuid.UUID, did: uuid.UUID, online: bool) -> None:
    await publish_event(
        uid,
        make_envelope(
            event_id=None,
            seq=0,
            user_id=uid,
            type="device.presence",
            payload={"device_id": str(did), "online": online},
        ),
    )


@router.websocket("/stream")
async def stream(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    cursor: int = Query(default=0, ge=0),
) -> None:
    auth = await _authenticate(token)
    if auth is None:
        await websocket.close(code=4401)
        return
    uid, did = auth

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

    redis = get_redis()
    # 2) 先订阅用户频道（Redis Pub/Sub），确保后续广播（含自身 presence）都能收到
    pubsub = redis.pubsub()
    channel = user_channel(uid)
    await pubsub.subscribe(channel)

    # 3) 设备在线状态：Redis presence（TTL）+ 广播 device.presence
    if did is not None:
        try:
            await redis.setex(presence_key(uid, did), _PRESENCE_TTL_SECONDS, "1")
        except Exception:  # noqa: BLE001
            logger.exception("set presence failed")
        await _publish_presence(uid, did, True)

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
                if did is not None:
                    try:
                        await redis.setex(presence_key(uid, did), _PRESENCE_TTL_SECONDS, "1")
                    except Exception:  # noqa: BLE001
                        logger.exception("refresh presence failed")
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
        if did is not None:
            try:
                await redis.delete(presence_key(uid, did))
            except Exception:  # noqa: BLE001
                logger.exception("delete presence failed")
            await _publish_presence(uid, did, False)
        try:
            await pubsub.unsubscribe(channel)
        finally:
            await pubsub.aclose()
