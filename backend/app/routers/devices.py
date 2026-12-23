import uuid

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..events import make_envelope, publish_event
from ..models import REVOKED_DEVICE_REVOKED, Device, Session, User
from ..schemas import DeviceCleanupOut, DeviceOut
from ..security import decode_token

router = APIRouter(prefix="/v1", tags=["Devices"])


def _current_device_id(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_token(token, "access")
    except Exception:  # noqa: BLE001
        return None
    did = payload.get("did")
    return str(did) if did else None


@router.get("/devices", response_model=list[DeviceOut])
async def list_devices(
    authorization: str | None = Header(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DeviceOut]:
    rows = list(
        await db.scalars(
            select(Device)
            .where(Device.user_id == user.id)
            .order_by(Device.revoked.asc(), Device.created_at.desc())
        )
    )
    current = _current_device_id(authorization)
    return [
        DeviceOut(
            id=d.id,
            name=d.name,
            platform=d.platform,
            last_seen_at=d.last_seen_at,
            revoked=d.revoked,
            is_current=bool(current and str(d.id) == current),
        )
        for d in rows
    ]


@router.post("/devices/cleanup-revoked", response_model=DeviceCleanupOut)
async def cleanup_revoked_devices(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DeviceCleanupOut:
    """批量清理已吊销设备（关联会话随外键级联删除）。"""
    result = await db.execute(
        delete(Device).where(Device.user_id == user.id, Device.revoked.is_(True)).returning(Device.id)
    )
    deleted = len(result.scalars().all())
    await db.commit()
    return DeviceCleanupOut(deleted=deleted)


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    device = await db.get(Device, device_id)
    if device is None or device.user_id != user.id:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "设备不存在")
    device.revoked = True
    # 吊销该设备关联的登录会话（断 WS 预留）；标记原因，避免触发复用检测误伤其它设备
    await db.execute(
        update(Session)
        .where(Session.device_id == device_id, Session.revoked.is_(False))
        .values(revoked=True, revoked_reason=REVOKED_DEVICE_REVOKED)
    )
    await db.commit()
    # 广播设备离线（瞬态事件，不落库）
    await publish_event(
        user.id,
        make_envelope(
            event_id=None,
            seq=0,
            user_id=user.id,
            type="device.presence",
            payload={"device_id": str(device_id), "online": False},
        ),
    )