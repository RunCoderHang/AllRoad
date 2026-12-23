import base64
import time

import pytest
from pydantic import ValidationError

from app.schemas import LoginRequest, TotpDisableRequest
from app.totp import generate_secret, otpauth_uri, totp_at, verify_totp

# RFC 6238 附录 B 测试向量（SHA-1 8 位值的末 6 位）
RFC_SECRET_B32 = base64.b32encode(b"12345678901234567890").decode().rstrip("=")


def test_totp_rfc6238_vectors_6digit() -> None:
    expected = {
        59: "287082",
        1111111109: "081804",
        1234567890: "005924",
    }
    for ts, code in expected.items():
        assert totp_at(RFC_SECRET_B32, ts) == code


def test_verify_totp_window_and_format() -> None:
    secret = generate_secret()
    now = time.time()
    code = totp_at(secret, now)
    assert verify_totp(secret, code, now=now)
    assert verify_totp(secret, f" {code[:3]} {code[3:]} ", now=now)
    assert verify_totp(secret, totp_at(secret, now + 30), now=now)
    assert not verify_totp(secret, code, now=now + 90)
    assert not verify_totp(secret, "12345", now=now)
    assert not verify_totp(secret, "abcdef", now=now)


def test_otpauth_uri_format() -> None:
    uri = otpauth_uri("allroad", "ABCDEF")
    assert uri.startswith("otpauth://totp/AllRoad:allroad?")
    assert "secret=ABCDEF" in uri and "issuer=AllRoad" in uri


def test_login_totp_schema_optional() -> None:
    assert LoginRequest(username="u", password="p").totp_code is None
    assert LoginRequest(username="u", password="p", totp_code="123456").totp_code == "123456"
    with pytest.raises(ValidationError):
        TotpDisableRequest(password="p", code="123")
