import uuid
from types import SimpleNamespace

import pytest

from app.agent.context import build_skill_system_prompt
from app.agent.runner import (
    _effective_tool_names,
    _merge_kb_connector_ids,
    _resolve_override_model_id,
    _skill_default_model_id,
    _skill_meta,
)


def _skill(**kw):  # type: ignore[no-untyped-def]
    base = {
        "id": uuid.uuid4(),
        "name": "翻译",
        "description": None,
        "system_prompt": "",
        "examples": [],
        "tool_allowlist": [],
        "kb_connector_ids": [],
        "model_id": None,
    }
    base.update(kw)
    return base


def test_build_skill_system_prompt_formats_blocks() -> None:
    assert build_skill_system_prompt([]) == ""
    assert build_skill_system_prompt(None) == ""

    s1 = _skill(
        name="翻译",
        description="中英互译",
        system_prompt="始终给出英文译文",
        examples=[
            {"user": "你好", "assistant": "Hello", "order": 2},
            {"user": "禁用", "assistant": "x", "enabled": False},
            {"user": "再见", "assistant": "Bye", "order": 1, "title": "告别"},
        ],
    )
    s2 = _skill(name="格式", system_prompt="只输出 JSON")
    out = build_skill_system_prompt([s1, s2])
    assert "## 技能：翻译" in out
    assert "中英互译" in out
    assert "始终给出英文译文" in out
    assert "### 技能示例对话" in out
    assert out.index("再见") < out.index("你好")  # 示例按 order 升序
    assert "禁用" not in out
    assert "## 技能：格式" in out and "只输出 JSON" in out
    assert out.index("## 技能：翻译") < out.index("## 技能：格式")


def test_build_skill_system_prompt_skips_empty_skill() -> None:
    empty = _skill(name="空技能", system_prompt="   ", examples=[])
    only_example = _skill(
        name="示例技能", system_prompt="", examples=[{"user": "q", "assistant": "a"}]
    )
    out = build_skill_system_prompt([empty, only_example])
    assert "空技能" not in out
    assert "## 技能：示例技能" in out and "### 技能示例对话" in out


def test_effective_tool_names_rules() -> None:
    agent_tools = ["calc", "get_current_time", "kb_retrieve", "mcp__demo__echo"]
    # 无技能 / 技能未声明白名单：保持智能体工具
    assert _effective_tool_names(agent_tools, []) == agent_tools
    assert _effective_tool_names(agent_tools, [_skill()]) == agent_tools
    # 单技能收窄，保持智能体顺序
    assert _effective_tool_names(agent_tools, [_skill(tool_allowlist=["kb_retrieve", "calc"])]) == [
        "calc",
        "kb_retrieve",
    ]
    # 多技能取并集；未声明白名单的技能不参与限制
    narrowed = _effective_tool_names(
        agent_tools,
        [_skill(tool_allowlist=["calc"]), _skill(tool_allowlist=["mcp__demo__echo"]), _skill()],
    )
    assert narrowed == ["calc", "mcp__demo__echo"]
    # 技能不能授予智能体未勾选的工具
    assert _effective_tool_names(["calc"], [_skill(tool_allowlist=["kb_retrieve"])]) == []


def test_merge_kb_connector_ids_and_dedupe() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    merged = _merge_kb_connector_ids([a], [_skill(kb_connector_ids=[b, a]), _skill(kb_connector_ids=[c])])
    assert merged == [a, b, c]
    assert _merge_kb_connector_ids([], []) == []


def test_skill_default_model_id_and_meta() -> None:
    m1, m2 = uuid.uuid4(), uuid.uuid4()
    s1, s2, s3 = _skill(name="A"), _skill(name="B", model_id=m1), _skill(name="C", model_id=m2)
    assert _skill_default_model_id([]) is None
    assert _skill_default_model_id([s1, s2, s3]) == m1
    meta = _skill_meta([s1, s2])
    assert meta == [{"id": str(s1["id"]), "name": "A"}, {"id": str(s2["id"]), "name": "B"}]
    assert _skill_meta([]) == []


@pytest.mark.asyncio
async def test_resolve_override_model_id_priority() -> None:
    agent_model, skill_model, conv_model, msg_model = (uuid.uuid4() for _ in range(4))
    conv_none = SimpleNamespace(model_id=None)
    conv_set = SimpleNamespace(model_id=conv_model)
    user_msg = SimpleNamespace(role="user", msg_metadata={"model_id": str(msg_model)})
    plain_msg = SimpleNamespace(role="user", msg_metadata={})

    # 技能默认模型仅作为最后兜底
    assert await _resolve_override_model_id(conv_none, [], None, skill_model) == skill_model
    assert (
        await _resolve_override_model_id(conv_none, [], agent_model, skill_model) == agent_model
    )
    assert await _resolve_override_model_id(conv_set, [], agent_model, skill_model) == conv_model
    assert (
        await _resolve_override_model_id(conv_set, [user_msg], agent_model, skill_model) == msg_model
    )
    assert (
        await _resolve_override_model_id(conv_none, [plain_msg], None, skill_model) == skill_model
    )
