import uuid

import pytest
from pydantic import ValidationError

from app.agent.context import DEFAULT_SYSTEM_PROMPT, build_agent_system_prompt
from app.agent.runner import _resolve_temperature
from app.schemas import CreateAgentRequest, UpdateAgentRequest


def test_create_agent_defaults_and_examples() -> None:
    req = CreateAgentRequest(name="  代码评审  ", system_prompt="你是评审助手")
    assert req.name == "代码评审"
    assert req.enabled is True
    assert req.examples == [] and req.tool_allowlist == [] and req.params == {}
    assert req.default_model_id is None and req.skill_ids == []

    req2 = CreateAgentRequest(
        name="写作",
        system_prompt="",
        examples=[{"title": "改写", "user": "原句", "assistant": "改写后", "order": 2}],
        params={"temperature": 0.3},
        default_model_id=str(uuid.uuid4()),
    )
    assert req2.examples[0].enabled is True and req2.examples[0].order == 2
    assert req2.params == {"temperature": 0.3}


def test_create_agent_requires_name_and_system_prompt() -> None:
    with pytest.raises(ValidationError):
        CreateAgentRequest(name="x")
    with pytest.raises(ValidationError):
        CreateAgentRequest(system_prompt="p")
    with pytest.raises(ValidationError):
        CreateAgentRequest(name="   ", system_prompt="p")
    with pytest.raises(ValidationError):
        CreateAgentRequest(name="x", system_prompt="p", examples=[{"title": "缺字段"}])


def test_update_agent_partial_and_null_rules() -> None:
    req = UpdateAgentRequest(description=None, default_model_id=None)
    assert req.model_dump(exclude_unset=True) == {"description": None, "default_model_id": None}
    # 非空字段显式传 null 应拒绝
    with pytest.raises(ValidationError):
        UpdateAgentRequest(name=None)
    with pytest.raises(ValidationError):
        UpdateAgentRequest(system_prompt=None)
    with pytest.raises(ValidationError):
        UpdateAgentRequest(enabled=None)
    with pytest.raises(ValidationError):
        UpdateAgentRequest(skill_ids=None)


def test_build_agent_system_prompt_defaults() -> None:
    assert build_agent_system_prompt(None) == DEFAULT_SYSTEM_PROMPT
    assert build_agent_system_prompt("   ") == DEFAULT_SYSTEM_PROMPT
    assert build_agent_system_prompt("你是助手") == "你是助手"


def test_build_agent_system_prompt_tone_and_examples() -> None:
    prompt = build_agent_system_prompt(
        "你是客服",
        tone="温和耐心",
        examples=[
            {"title": "晚", "user": "第二问", "assistant": "第二答", "order": 2},
            {"title": "先", "user": "第一问", "assistant": "第一答", "order": 1},
            {"title": "禁用", "user": "不该出现", "assistant": "x", "enabled": False, "order": 0},
            {"user": "  ", "assistant": "空输入", "order": 3},
        ],
    )
    assert prompt.startswith("你是客服")
    assert "语气风格：温和耐心" in prompt
    assert "## 示例对话" in prompt
    assert "不该出现" not in prompt and "空输入" not in prompt
    assert prompt.index("第一问") < prompt.index("第二问")
    assert "### 示例 1：先" in prompt and "### 示例 2：晚" in prompt


def test_build_agent_system_prompt_no_valid_examples() -> None:
    prompt = build_agent_system_prompt(
        "你是助手", examples=[{"user": "u", "assistant": "a", "enabled": False}]
    )
    assert prompt == "你是助手"
    assert "示例对话" not in prompt


def test_resolve_temperature() -> None:
    assert _resolve_temperature({"temperature": 0.2}, {}, 0.7) == 0.2
    assert _resolve_temperature({"temperature": 0}, {"temperature": 0.9}, 0.7) == 0.0
    assert _resolve_temperature({}, {"temperature": 0.9}, 0.7) == 0.9
    assert _resolve_temperature({}, {}, 0.7) == 0.7
    assert _resolve_temperature({"temperature": "0.2"}, {}, 0.7) == 0.7
    assert _resolve_temperature({"temperature": True}, {}, 0.7) == 0.7
    assert _resolve_temperature({}, {"temperature": True}, 0.7) == 0.7


def test_agent_params_validation() -> None:
    ok = CreateAgentRequest(name="a", system_prompt="p", params={"temperature": 0, "ctx_len": 4096, "stream": True})
    assert ok.params["temperature"] == 0
    ok2 = CreateAgentRequest(name="b", system_prompt="p", params={"temperature": 2})
    assert ok2.params["temperature"] == 2
    for bad in (
        {"temperature": 5},
        {"temperature": -0.1},
        {"temperature": "0.5"},
        {"temperature": True},
        {"ctx_len": 0},
        {"ctx_len": 1.5},
        {"stream": "yes"},
    ):
        with pytest.raises(ValidationError):
            CreateAgentRequest(name="bad", system_prompt="p", params=bad)
    with pytest.raises(ValidationError):
        UpdateAgentRequest(params={"temperature": 3})
    assert UpdateAgentRequest(params={"temperature": 1.5}).params == {"temperature": 1.5}
