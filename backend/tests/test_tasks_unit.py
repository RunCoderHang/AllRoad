import uuid

import pytest
from pydantic import ValidationError

from app.schemas import TaskOut


def test_task_out_valid_and_defaults() -> None:
    tid = uuid.uuid4()
    task = TaskOut(
        id=tid, conversation_id=None, status="queued", progress=0, result=None,
        created_at="2026-12-20T00:00:00Z", updated_at="2026-12-20T00:00:00Z",
    )
    assert task.id == tid and task.status == "queued" and task.progress == 0 and task.result is None
    done = TaskOut(
        id=tid, conversation_id=uuid.uuid4(), status="succeeded", progress=100,
        result={"ok": True}, created_at="2026-12-20T00:00:00Z", updated_at="2026-12-20T00:00:00Z",
    )
    assert done.progress == 100 and done.result == {"ok": True}


def test_task_out_rejects_invalid_status_and_progress() -> None:
    base = {
        "id": uuid.uuid4(), "status": "queued", "progress": 0,
        "created_at": "2026-12-20T00:00:00Z", "updated_at": "2026-12-20T00:00:00Z",
    }
    with pytest.raises(ValidationError):
        TaskOut(**{**base, "status": "unknown"})
    with pytest.raises(ValidationError):
        TaskOut(**{**base, "progress": 101})
    with pytest.raises(ValidationError):
        TaskOut(**{**base, "progress": -1})
