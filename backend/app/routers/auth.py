import datetime
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..deps import get_current_user, get_db, set_rls_user
from ..errors import ApiError
from ..models import (
    REVOKED_DEVICE_REVOKED,
    REVOKED_PASSWORD_CHANGED,
    REVOKED_REUSE_DETECTED,
    REVOKED_ROTATED,
    Device,
    Session,
    User,
)
from ..schemas import (
    BootstrapRequest,
    ChangePasswordRequest,
    LoginRequest,
    RefreshRequest,
    TokenPair,
    UserOut,
)
from ..security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)

router = APIRouter(prefix="/v1", tags=["Auth"])
_settings = get_settings()

_REFRESH_TTL_REMEMBER = 30  # 天
_REFRESH_TTL_DEFAULT = 1  # 天


def _ttl_days(remember_me: bool) -> int:
    return _REFRESH_TTL_REMEMBER if remember_me else _REFRESH_TTL_DEFAULT


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


async def _issue_tokens(
    db: AsyncSession,
    user: User,
    remember_me: bool,
    device_name: str | None = None,
    platform: str | None = None,
    device_id: uuid.UUID | None = None,
    ttl_days: int | None = None,
    commit: bool = True,
) -> TokenPair:
    # 保证本事务内已设置 RLS 会话变量，device/session 的插入才会通过行级安全
    await set_rls_user(db, user.id)

    if device_id is None and device_name and platform:
        device = Device(
            user_id=user.id,
            name=device_name,
            platform=platform,
            last_seen_at=_utcnow(),
        )
        db.add(device)
        await db.flush()
        device_id = device.id

    if ttl_days is None:
        ttl_days = _ttl_days(remember_me)
    refresh_token = create_refresh_token(user.id, ttl_days)
    session = Session(
        user_id=user.id,
        device_id=device_id,
        refresh_token_hash=hash_token(refresh_token),
        expires_at=_utcnow() + datetime.timedelta(days=ttl_days),
        ttl_days=ttl_days,
    )
    db.add(session)
    if commit:
        await db.commit()
    else:
        await db.flush()

    access_token = create_access_token(user.id)
    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=_settings.access_token_ttl_minutes * 60,
    )


@router.get("/auth/bootstrap-status")
async def bootstrap_status(db: AsyncSession = Depends(get_db)) -> dict:
    count = await db.scalar(select(func.count()).select_from(User))
    return {"initialized": bool(count)}


@router.post("/auth/bootstrap", status_code=status.HTTP_201_CREATED, response_model=TokenPair)
async def bootstrap(body: BootstrapRequest, db: AsyncSession = Depends(get_db)) -> TokenPair:
    # 事务级咨询锁，串行化首次初始化，避免并发创建多个账号
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext('allroad_bootstrap'))"))
    existing = await db.scalar(select(func.count()).select_from(User))
    if existing:
        raise ApiError("CONFLICT", 409, "系统已初始化，不允许再次注册")
    try:
        # 建账号 + 签发首个会话放在同一事务内：要么都成功，要么都不落库
        user = User(username=body.username, password_hash=hash_password(body.password))
        db.add(user)
        await db.flush()
        tokens = await _issue_tokens(db, user, remember_me=True, commit=False)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ApiError("CONFLICT", 409, "系统已初始化，不允许再次注册") from exc
    return tokens


@router.post("/auth/login", response_model=TokenPair)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenPair:
    user = await db.scalar(select(User).where(User.username == body.username))
    if user is None or user.status != "active" or not verify_password(user.password_hash, body.password):
        raise ApiError("AUTH_INVALID_CREDENTIALS", 401, "用户名或密码错误")
    return await _issue_tokens(db, user, body.remember_me, body.device_name, body.platform)


@router.post("/auth/refresh", response_model=TokenPair)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)) -> TokenPair:
    payload = decode_token(body.refresh_token, "refresh")
    uid = uuid.UUID(payload["sub"])
    await set_rls_user(db, uid)

    token_hash = hash_token(body.refresh_token)
    session = await db.scalar(select(Session).where(Session.refresh_token_hash == token_hash))
    now = _utcnow()

    if session is not None and not session.revoked and session.expires_at > now:
        user = await db.get(User, uid)
        if user is None or user.status != "active":
            raise ApiError("AUTH_TOKEN_INVALID", 401, "用户不可用")
        # 轮换：继承原 session 的设备与 TTL，旧 session 标记为 rotated
        old_device_id = session.device_id
        ttl_days = session.ttl_days or max(
            1, round((session.expires_at - session.created_at).total_seconds() / 86400)
        )
        session.revoked = True
        session.revoked_reason = REVOKED_ROTATED
        await db.flush()
        # 同一事务内完成「吊销旧会话 + 签发新会话」
        return await _issue_tokens(db, user, remember_me=False, device_id=old_device_id, ttl_days=ttl_days)

    # 仅「轮换出的旧令牌」被再次使用才视为泄露，触发全量吊销
    if session is not None and session.revoked_reason == REVOKED_ROTATED:
        await db.execute(
            update(Session)
            .where(Session.user_id == uid, Session.revoked.is_(False))
            .values(revoked=True, revoked_reason=REVOKED_REUSE_DETECTED)
        )
        await db.commit()
        raise ApiError("AUTH_REFRESH_REUSED", 401, "刷新令牌无效或已被复用")

    # 登出 / 设备被吊销 / 改密导致的正常失效：只拒绝，不牵连其它设备
    if session is not None:
        raise ApiError("AUTH_TOKEN_INVALID", 401, "刷新令牌已失效，请重新登录")
    raise ApiError("AUTH_REFRESH_REUSED", 401, "刷新令牌无效或已被复用")


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.put("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    if not verify_password(user.password_hash, body.current_password):
        raise ApiError("VALIDATION_ERROR", 400, "当前密码错误")
    user.password_hash = hash_password(body.new_password)
    # 改密后吊销该用户全部会话（需重新登录）
    await db.execute(
        update(Session)
        .where(Session.user_id == user.id, Session.revoked.is_(False))
        .values(revoked=True, revoked_reason=REVOKED_PASSWORD_CHANGED)
    )
    await db.commit()