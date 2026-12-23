"""RFC 6238 TOTP（SHA-1，30 秒步长，6 位验证码），仅使用标准库实现。"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse

STEP_SECONDS = 30
DIGITS = 6


def generate_secret(nbytes: int = 20) -> str:
    """生成 base32 编码密钥（不含填充符），兼容常见验证器。"""
    return base64.b32encode(secrets.token_bytes(nbytes)).decode("ascii").rstrip("=")


def _key_bytes(secret: str) -> bytes:
    padded = secret.strip().upper() + "=" * ((8 - len(secret.strip()) % 8) % 8)
    return base64.b32decode(padded)


def totp_at(secret: str, timestamp: float) -> str:
    counter = int(timestamp // STEP_SECONDS)
    digest = hmac.new(_key_bytes(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** DIGITS)).zfill(DIGITS)


def verify_totp(secret: str, code: str, *, now: float | None = None, window: int = 1) -> bool:
    """校验 6 位动态码，允许前后 window 个时间步的时钟偏差。"""
    normalized = (code or "").strip().replace(" ", "")
    if len(normalized) != DIGITS or not normalized.isdigit():
        return False
    ts = time.time() if now is None else now
    try:
        for offset in range(-window, window + 1):
            candidate = totp_at(secret, ts + offset * STEP_SECONDS)
            if hmac.compare_digest(candidate, normalized):
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def otpauth_uri(username: str, secret: str, issuer: str = "AllRoad") -> str:
    label = urllib.parse.quote(f"{issuer}:{username}", safe=":")
    qs = urllib.parse.urlencode({"secret": secret, "issuer": issuer, "period": STEP_SECONDS, "digits": DIGITS})
    return f"otpauth://totp/{label}?{qs}"
