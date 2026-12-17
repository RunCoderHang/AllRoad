import datetime

import jwt
import pytest

from app.config import get_settings
from app.errors import ApiError
from app.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)

_settings = get_settings()


def test_password_hash_and_verify() -> None:
    hashed = hash_password("correct-horse-battery")
    assert hashed != "correct-horse-battery"
    assert verify_password(hashed, "correct-horse-battery") is True
    assert verify_password(hashed, "wrong-password") is False
    assert verify_password("not-a-hash", "whatever") is False


def test_hash_token_is_deterministic_sha256() -> None:
    assert hash_token("abc") == hash_token("abc")
    assert hash_token("abc") != hash_token("abd")
    assert len(hash_token("abc")) == 64


def test_access_token_roundtrip() -> None:
    uid = "11111111-1111-1111-1111-111111111111"
    token = create_access_token(uid)  # type: ignore[arg-type]
    payload = decode_token(token, "access")
    assert payload["sub"] == uid
    assert payload["type"] == "access"


def test_refresh_token_roundtrip() -> None:
    uid = "11111111-1111-1111-1111-111111111111"
    token = create_refresh_token(uid, 30)  # type: ignore[arg-type]
    payload = decode_token(token, "refresh")
    assert payload["sub"] == uid
    assert payload["type"] == "refresh"
    assert payload["jti"]


def test_access_token_carries_device_id() -> None:
    uid = "11111111-1111-1111-1111-111111111111"
    did = "22222222-2222-2222-2222-222222222222"
    with_did = decode_token(create_access_token(uid, did), "access")  # type: ignore[arg-type]
    assert with_did["did"] == did
    without_did = decode_token(create_access_token(uid), "access")  # type: ignore[arg-type]
    assert "did" not in without_did


def test_token_type_mismatch_rejected() -> None:
    token = create_access_token("11111111-1111-1111-1111-111111111111")  # type: ignore[arg-type]
    with pytest.raises(ApiError) as exc:
        decode_token(token, "refresh")
    assert exc.value.code == "AUTH_TOKEN_INVALID"


def test_expired_token_rejected() -> None:
    now = datetime.datetime.now(datetime.UTC)
    expired = jwt.encode(
        {
            "sub": "11111111-1111-1111-1111-111111111111",
            "type": "access",
            "iat": now,
            "exp": now - datetime.timedelta(seconds=5),
        },
        _settings.jwt_secret,
        algorithm="HS256",
    )
    with pytest.raises(ApiError) as exc:
        decode_token(expired, "access")
    assert exc.value.code == "AUTH_TOKEN_EXPIRED"


def test_tampered_token_rejected() -> None:
    with pytest.raises(ApiError) as exc:
        decode_token("not.a.jwt", "access")
    assert exc.value.code == "AUTH_TOKEN_INVALID"
