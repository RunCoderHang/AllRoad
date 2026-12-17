import datetime
import hashlib
import uuid

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from .config import get_settings
from .errors import ApiError

_settings = get_settings()
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def create_access_token(user_id: uuid.UUID, device_id: uuid.UUID | None = None) -> str:
    now = _now()
    payload: dict = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": now + datetime.timedelta(minutes=_settings.access_token_ttl_minutes),
    }
    if device_id is not None:
        payload["did"] = str(device_id)  # 设备绑定，供 device.presence 等使用
    return jwt.encode(payload, _settings.jwt_secret, algorithm="HS256")


def create_refresh_token(user_id: uuid.UUID, ttl_days: int) -> str:
    now = _now()
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + datetime.timedelta(days=ttl_days),
    }
    return jwt.encode(payload, _settings.jwt_refresh_secret, algorithm="HS256")


def decode_token(token: str, expected_type: str) -> dict:
    secret = _settings.jwt_secret if expected_type == "access" else _settings.jwt_refresh_secret
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise ApiError("AUTH_TOKEN_EXPIRED", 401, "令牌已过期") from exc
    except jwt.InvalidTokenError as exc:
        raise ApiError("AUTH_TOKEN_INVALID", 401, "无效令牌") from exc
    if payload.get("type") != expected_type:
        raise ApiError("AUTH_TOKEN_INVALID", 401, "令牌类型不符")
    return payload