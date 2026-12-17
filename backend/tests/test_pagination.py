import datetime
import uuid

import pytest

from app.errors import ApiError
from app.pagination import decode_cursor, encode_cursor


def test_cursor_roundtrip() -> None:
    ts = datetime.datetime(2026, 12, 17, 15, 30, 45, 123456, tzinfo=datetime.UTC)
    item_id = uuid.uuid4()
    cursor = encode_cursor(ts, item_id)
    assert "=" not in cursor  # 去掉 padding，URL 安全
    decoded_ts, decoded_id = decode_cursor(cursor)
    assert decoded_ts == ts
    assert decoded_id == item_id


@pytest.mark.parametrize("bad", ["", "not-base64!!", "e30", "eyJrIjogMX0"])
def test_invalid_cursor_rejected(bad: str) -> None:
    with pytest.raises(ApiError) as exc:
        decode_cursor(bad)
    assert exc.value.code == "VALIDATION_ERROR"
    assert exc.value.status_code == 422


def test_cursor_without_timezone_rejected() -> None:
    import base64
    import json

    raw = json.dumps({"k": "2026-12-17T15:30:45", "i": str(uuid.uuid4())}).encode()
    cursor = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    with pytest.raises(ApiError):
        decode_cursor(cursor)
