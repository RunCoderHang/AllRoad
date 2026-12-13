import uuid
from collections.abc import AsyncIterator

from fastapi import Depends, Header
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .db import SessionLocal
from .errors import ApiError
from .models import User
from .security import decode_token


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def set_rls_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    """在当前事务内设置 RLS 会话变量 app.user_id。"""
    await db.execute(text("select set_config('app.user_id', :uid, true)"), {"uid": str(user_id)})


async def get_current_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError("AUTH_TOKEN_INVALID", 401, "缺少认证令牌")
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_token(token, "access")
    user = await db.get(User, uuid.UUID(payload["sub"]))
    if user is None or user.status != "active":
        raise ApiError("AUTH_TOKEN_INVALID", 401, "用户不可用")
    await set_rls_user(db, user.id)
    return user