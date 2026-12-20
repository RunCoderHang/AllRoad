import uuid

import pytest
from pydantic import ValidationError

from app.schemas import CreateSkillRequest, UpdateSkillRequest


def test_create_skill_defaults_and_fields() -> None:
    req = CreateSkillRequest(name="  翻译  ", system_prompt="你是翻译")
    assert req.name == "翻译"
    assert req.description is None and req.model_id is None
    assert req.enabled is True
    assert req.examples == [] and req.tool_allowlist == [] and req.kb_connector_ids == []

    mid = uuid.uuid4()
    req2 = CreateSkillRequest(
        name="摘要",
        system_prompt="",
        description="生成摘要",
        examples=[{"user": "长文", "assistant": "摘要", "order": 1}],
        tool_allowlist=["web_search"],
        kb_connector_ids=[str(uuid.uuid4())],
        model_id=str(mid),
        enabled=False,
    )
    assert req2.model_id == mid and req2.enabled is False
    assert req2.examples[0].order == 1 and req2.tool_allowlist == ["web_search"]


def test_create_skill_requires_name_and_system_prompt() -> None:
    with pytest.raises(ValidationError):
        CreateSkillRequest(name="x")
    with pytest.raises(ValidationError):
        CreateSkillRequest(system_prompt="p")
    with pytest.raises(ValidationError):
        CreateSkillRequest(name="   ", system_prompt="p")


def test_update_skill_partial_and_null_rules() -> None:
    req = UpdateSkillRequest(description=None, model_id=None)
    assert req.model_dump(exclude_unset=True) == {"description": None, "model_id": None}
    with pytest.raises(ValidationError):
        UpdateSkillRequest(name=None)
    with pytest.raises(ValidationError):
        UpdateSkillRequest(system_prompt=None)
    with pytest.raises(ValidationError):
        UpdateSkillRequest(examples=None)
    with pytest.raises(ValidationError):
        UpdateSkillRequest(enabled=None)
