"""游标分页：opaque cursor = base64url(JSON{"k": 排序键, "i": id})。

会话列表按 (updated_at DESC, id DESC) keyset 分页，避免 offset 深翻页。
"""
import base64
import binascii
import datetime
import json
import uuid

from .errors import ApiError


def encode_cursor(updated_at: datetime.datetime, item_id: uuid.UUID) -> str:
    raw = json.dumps(
        {"k": updated_at.isoformat(), "i": str(item_id)},
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime.datetime, uuid.UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(data, dict) or "k" not in data or "i" not in data:
            raise ValueError("cursor 缺少字段")
        updated_at = datetime.datetime.fromisoformat(str(data["k"]))
        if updated_at.tzinfo is None:
            raise ValueError("cursor 缺少时区")
        item_id = uuid.UUID(str(data["i"]))
    except (ValueError, TypeError, KeyError, binascii.Error, UnicodeDecodeError) as exc:
        raise ApiError("VALIDATION_ERROR", 422, "cursor 非法") from exc
    return updated_at, item_id
