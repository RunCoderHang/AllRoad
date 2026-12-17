import base64

import pytest

from app.crypto import decrypt_secret, encrypt_secret


def test_encrypt_decrypt_roundtrip() -> None:
    secret = "sk-test-1234567890"
    token = encrypt_secret(secret)
    assert token.startswith("v1:")
    assert secret not in token
    assert decrypt_secret(token) == secret


def test_encrypt_is_randomized() -> None:
    a = encrypt_secret("same-secret")
    b = encrypt_secret("same-secret")
    assert a != b
    assert decrypt_secret(a) == decrypt_secret(b) == "same-secret"


def test_tampered_ciphertext_rejected() -> None:
    token = encrypt_secret("secret")
    raw = bytearray(base64.urlsafe_b64decode(token[3:].encode("ascii")))
    raw[-1] ^= 0xFF
    tampered = "v1:" + base64.urlsafe_b64encode(bytes(raw)).decode("ascii")
    with pytest.raises(Exception):  # noqa: B017
        decrypt_secret(tampered)


def test_bad_prefix_rejected() -> None:
    with pytest.raises(ValueError):
        decrypt_secret("v0:abc")
