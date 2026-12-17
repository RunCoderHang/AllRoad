import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..events import make_envelope, publish_event
from ..models import REVOKED_DEVICE_REVOKED, Device, Session, User
from ..schemas import DeviceOut

router = APIRouter(prefix="/v1", tags=["Devices"])


@router.get("/devices", response_model=list[DeviceOut])
async def list_devices(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Device]:
    rows = await db.scalars(select(Device).where(Device.user_id == user.id).order_by(Device.created_at.desc()))
    return list(rows)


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