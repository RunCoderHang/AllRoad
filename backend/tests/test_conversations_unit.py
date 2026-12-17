import uuid

import pytest
from pydantic import ValidationError

from app.routers.conversations import _request_hash
from app.schemas import (
    CreateConversationRequest,
    SendMessageRequest,
    UpdateConversationRequest,
)


def test_update_conversation_rejects_null_title() -> None:
    with pytest.raises(ValidationError):
        UpdateConversationRequest(title=None)
    # 省略 title 是合法的（部分更新）
    req = UpdateConversationRequest(agent_id=None)
    assert req.model_dump(exclude_unset=True) == {"agent_id": None}


def test_update_conversation_rejects_empty_title() -> None:
    with pytest.raises(ValidationError):
        UpdateConversationRequest(title="")


def test_create_conversation_defaults() -> None:
    req = CreateConversationRequest()
    assert req.title is None and req.agent_id is None and req.model_id is None


def test_send_message_requires_non_empty_content() -> None:
    with pytest.raises(ValidationError):
        SendMessageRequest(content="")
    req = SendMessageRequest(content="hello")
    assert req.content == "hello"
    assert req.model_id is None and req.reply_to is None


def test_request_hash_is_stable_and_sensitive_to_body() -> None:
    cid = uuid.uuid4()
    a = _request_hash(cid, SendMessageRequest(content="hello"))
    b = _request_hash(cid, SendMessageRequest(content="hello"))
    c = _request_hash(cid, SendMessageRequest(content="hello!"))
    d = _request_hash(uuid.uuid4(), SendMessageRequest(content="hello"))
    assert a == b
    assert a != c
    assert a != d
