"""模型/知识库等密钥字段的对称加密（AES-256-GCM）。

ENCRYPTION_KEY 为 32 字节的 base64 字符串；密文格式：v1:<base64url(nonce12 + ciphertext)>。
"""
import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import get_settings

_PREFIX = "v1:"
_NONCE_LEN = 12


def _key() -> bytes:
    raw = get_settings().encryption_key
    try:
        key = base64.b64decode(raw)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("ENCRYPTION_KEY 不是合法的 base64") from exc
    if len(key) != 32:
        raise ValueError("ENCRYPTION_KEY 解码后必须是 32 字节（AES-256）")
    return key


def encrypt_secret(plaintext: str) -> str:
    nonce = os.urandom(_NONCE_LEN)
    ciphertext = AESGCM(_key()).encrypt(nonce, plaintext.encode("utf-8"), None)
    return _PREFIX + base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def decrypt_secret(token: str) -> str:
    if not token.startswith(_PREFIX):
        raise ValueError("不支持的密文格式")
    data = base64.urlsafe_b64decode(token[len(_PREFIX) :].encode("ascii"))
    if len(data) <= _NONCE_LEN:
        raise ValueError("密文长度非法")
    nonce, ciphertext = data[:_NONCE_LEN], data[_NONCE_LEN:]
    return AESGCM(_key()).decrypt(nonce, ciphertext, None).decode("utf-8")
