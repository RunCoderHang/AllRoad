import datetime
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..crypto import decrypt_secret, encrypt_secret
from ..deps import get_current_user, get_db, set_rls_user
from ..errors import ApiError
from ..models import (
    REVOKED_LOGOUT,
    REVOKED_PASSWORD_CHANGED,
    REVOKED_REUSE_DETECTED,
    REVOKED_ROTATED,
    Device,
    Session,
    User,
)
from ..redis_client import get_redis
from ..schemas import (
    BootstrapRequest,
    BudgetUpdateRequest,
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    TokenPair,
    TotpCodeRequest,
    TotpDisableRequest,
    TotpSetupOut,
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
from ..totp import generate_secret, otpauth_uri, verify_totp

router = APIRouter(prefix="/v1", tags=["Auth"])
_settings = get_settings()

_REFRESH_TTL_REMEMBER = 30  # 天
_REFRESH_TTL_DEFAULT = 1  # 天
_COOKIE_NAME = "allroad_refresh"
_COOKIE_PATH = "/v1/auth"
_CSRF_HEADER = "x-requested-with"
_CSRF_VALUE = "allroad-web"
_LOGIN_FAIL_LIMIT = 5
_LOGIN_FAIL_WINDOW = 900  # 秒


def _login_fail_key(username: str) -> str:
    return f"allroad:login:fail:{username.strip().lower()}"


async def _is_login_locked(username: str) -> bool:
    try:
        raw = await get_redis().get(_login_fail_key(username))
        return int(raw or 0) >= _LOGIN_FAIL_LIMIT
    except Exception:  # noqa: BLE001
        return False


async def _record_login_failure(username: str) -> None:
    try:
        key = _login_fail_key(username)
        await get_redis().incr(key)
        await get_redis().expire(key, _LOGIN_FAIL_WINDOW)
    except Exception:  # noqa: BLE001
        pass


async def _clear_login_failures(username: str) -> None:
    try:
        await get_redis().delete(_login_fail_key(username))
    except Exception:  # noqa: BLE001
        pass


def _set_refresh_cookie(response: Response, token: str, ttl_days: int) -> None:
    settings = get_settings()
    response.set_cookie(
        _COOKIE_NAME,
        token,
        max_age=ttl_days * 86400,
        path=_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
        domain=settings.cookie_domain,
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        _COOKIE_NAME,
        path=_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
        domain=settings.cookie_domain,
    )


def _check_csrf(request: Request) -> None:
    """Cookie 模式的刷新/登出要求自定义请求头，配合 SameSite=Strict 防 CSRF。"""
    if request.headers.get(_CSRF_HEADER, "").lower() != _CSRF_VALUE:
        raise ApiError("FORBIDDEN", 403, "缺少请求校验头")


def _ttl_days(remember_me: bool) -> int:
    return _REFRESH_TTL_REMEMBER if remember_me else _REFRESH_TTL_DEFAULT


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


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

    access_token = create_access_token(user.id, device_id)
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
async def bootstrap(
    body: BootstrapRequest, response: Response, db: AsyncSession = Depends(get_db)
) -> TokenPair:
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
    if body.token_mode == "cookie":
        _set_refresh_cookie(response, tokens.refresh_token or "", _REFRESH_TTL_REMEMBER)
        return tokens.model_copy(update={"refresh_token": None})
    return tokens


@router.post("/auth/login", response_model=TokenPair)
async def login(body: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)) -> TokenPair:
    if await _is_login_locked(body.username):
        raise ApiError("RATE_LIMITED", 429, "登录失败次数过多，请 15 分钟后再试")
    user = await db.scalar(select(User).where(User.username == body.username))
    if user is None or user.status != "active" or not verify_password(user.password_hash, body.password):
        await _record_login_failure(body.username)
        raise ApiError("AUTH_INVALID_CREDENTIALS", 401, "用户名或密码错误")
    if user.totp_enabled:
        if not (body.totp_code or "").strip():
            raise ApiError("TOTP_REQUIRED", 401, "请输入身份验证器中的 6 位动态码")
        secret_plain = decrypt_secret(user.totp_secret_enc or "")
        if not verify_totp(secret_plain, body.totp_code or ""):
            await _record_login_failure(body.username)
            raise ApiError("TOTP_INVALID", 401, "动态验证码不正确，请重试")
    await _clear_login_failures(body.username)
    tokens = await _issue_tokens(db, user, body.remember_me, body.device_name, body.platform)
    if body.token_mode == "cookie":
        _set_refresh_cookie(response, tokens.refresh_token or "", _ttl_days(body.remember_me))
        return tokens.model_copy(update={"refresh_token": None})
    return tokens


@router.post("/auth/refresh", response_model=TokenPair)
async def refresh(
    request: Request,
    response: Response,
    body: RefreshRequest | None = None,
    db: AsyncSession = Depends(get_db),
) -> TokenPair:
    body_token = body.refresh_token if body is not None else None
    used_cookie = not body_token
    if used_cookie:
        _check_csrf(request)
        refresh_token = request.cookies.get(_COOKIE_NAME)
    else:
        refresh_token = body_token
    if not refresh_token:
        raise ApiError("AUTH_TOKEN_INVALID", 401, "缺少刷新令牌")
    payload = decode_token(refresh_token, "refresh")
    uid = uuid.UUID(payload["sub"])
    await set_rls_user(db, uid)

    token_hash = hash_token(refresh_token)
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
        tokens = await _issue_tokens(
            db, user, remember_me=False, device_id=old_device_id, ttl_days=ttl_days
        )
        if used_cookie:
            _set_refresh_cookie(response, tokens.refresh_token or "", ttl_days)
            return tokens.model_copy(update={"refresh_token": None})
        return tokens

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


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    body: LogoutRequest | None = None,
    db: AsyncSession = Depends(get_db),
) -> None:
    """退出登录：吊销当前刷新令牌（含设备）并清除 Cookie；幂等，始终返回 204。"""
    body_token = body.refresh_token if body is not None else None
    used_cookie = not body_token
    if used_cookie:
        _check_csrf(request)
    refresh_token = body_token or request.cookies.get(_COOKIE_NAME)
    if refresh_token:
        uid: uuid.UUID | None = None
        try:
            payload = decode_token(refresh_token, "refresh")
            uid = uuid.UUID(payload["sub"])
        except (ApiError, ValueError):
            uid = None
        if uid is not None:
            await set_rls_user(db, uid)
            session = await db.scalar(
                select(Session).where(Session.refresh_token_hash == hash_token(refresh_token))
            )
            if session is not None:
                if session.device_id is not None:
                    await db.execute(
                        update(Device)
                        .where(Device.id == session.device_id, Device.user_id == uid)
                        .values(revoked=True)
                    )
                    await db.execute(
                        update(Session)
                        .where(
                            Session.user_id == uid,
                            Session.device_id == session.device_id,
                            Session.revoked.is_(False),
                        )
                        .values(revoked=True, revoked_reason=REVOKED_LOGOUT)
                    )
                elif not session.revoked:
                    session.revoked = True
                    session.revoked_reason = REVOKED_LOGOUT
                await db.commit()
    _clear_refresh_cookie(response)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.post("/me/totp/setup", response_model=TotpSetupOut)
async def totp_setup(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TotpSetupOut:
    """生成待绑定的 TOTP 密钥（加密暂存），返回明文与 otpauth 链接供用户扫码/导入。"""
    if user.totp_enabled:
        raise ApiError("CONFLICT", 409, "二次验证已开启，请先关闭后再重新绑定")
    secret_plain = generate_secret()
    user.totp_secret_enc = encrypt_secret(secret_plain)
    await db.commit()
    return TotpSetupOut(
        secret=secret_plain,
        otpauth_uri=otpauth_uri(user.username, secret_plain),
    )


@router.post("/me/totp/enable", status_code=status.HTTP_204_NO_CONTENT)
async def totp_enable(
    body: TotpCodeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """用验证器首次算出的动态码确认绑定。"""
    if not user.totp_secret_enc:
        raise ApiError("VALIDATION_ERROR", 400, "请先生成二次验证密钥")
    secret_plain = decrypt_secret(user.totp_secret_enc)
    if not verify_totp(secret_plain, body.code):
        raise ApiError("VALIDATION_ERROR", 400, "验证码不正确，请确认手机时间已自动同步后重试")
    user.totp_enabled = True
    await db.commit()


@router.post("/me/totp/disable", status_code=status.HTTP_204_NO_CONTENT)
async def totp_disable(
    body: TotpDisableRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """关闭二次验证：需同时校验当前密码与动态验证码。"""
    if not verify_password(user.password_hash, body.password):
        raise ApiError("VALIDATION_ERROR", 400, "当前密码错误")
    secret_plain = decrypt_secret(user.totp_secret_enc or "") if user.totp_secret_enc else ""
    if not user.totp_enabled or not verify_totp(secret_plain, body.code):
        raise ApiError("VALIDATION_ERROR", 400, "动态验证码不正确")
    user.totp_enabled = False
    user.totp_secret_enc = None
    await db.commit()


@router.put("/me/budget", response_model=UserOut)
async def update_budget(
    body: BudgetUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """设置每日成本预算（元/天，null 表示不限制）；只提醒不阻断。"""
    user.daily_cost_budget = Decimal(str(body.daily_cost_budget)) if body.daily_cost_budget is not None else None
    await db.commit()
    await db.refresh(user)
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