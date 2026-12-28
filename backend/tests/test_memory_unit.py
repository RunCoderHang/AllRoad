import pytest
from pydantic import ValidationError

from app.memory_service import (
    build_memory_block,
    extract_terms,
    normalize_memory_content,
    parse_extracted_memories,
    score_memory,
    select_relevant_memories,
    should_extract_memory,
)
from app.schemas import MemoryCreate


class _Mem:
    def __init__(self, mid: str, kind: str, content: str) -> None:
        self.id = mid
        self.kind = kind
        self.content = content


def test_extract_terms_and_score() -> None:
    terms = extract_terms("我的后端项目用什么语言？")
    assert "后端" in terms and "语言" in terms
    assert score_memory("用户是一名后端工程师，主要使用 Python", terms) > 0
    assert score_memory("用户喜欢喝咖啡", terms) == 0
    assert extract_terms("") == set()


def test_select_relevant_memories_prefers_hits_and_adds_profile() -> None:
    mems = [
        _Mem("1", "fact", "用户喜欢喝美式咖啡"),
        _Mem("2", "project", "用户的后端项目主要使用 Python 和 Go"),
        _Mem("3", "profile", "用户是一名后端工程师"),
        _Mem("4", "preference", "用户偏好简洁的中文回答"),
    ]
    picked = select_relevant_memories(mems, "我的后端项目用什么语言？", limit=4, always_limit=2)
    ids = [m.id for m in picked]
    assert ids[0] in ("2", "3")
    assert "4" in ids  # 偏好类兜底注入
    assert len(picked) <= 4

    none = select_relevant_memories([mems[0]], "完全无关的问题", always_limit=2)
    assert [m.id for m in none] == ["1"] or none == []


def test_parse_extracted_memories_variants() -> None:
    raw = '[{"kind":"preference","content":"用户偏好使用 Rust 编写后端服务"}]'
    parsed = parse_extracted_memories(raw)
    assert parsed == [{"kind": "preference", "content": "用户偏好使用 Rust 编写后端服务"}]

    fenced = (
        '```json\n[{"kind":"badkind","content":"用户住在杭州"},{"content":"x"},'
        '{"kind":"fact","content":"用户有两个孩子"}]\n```'
    )
    out = parse_extracted_memories(fenced)
    assert out[0] == {"kind": "fact", "content": "用户住在杭州"}
    assert len(out) == 2

    wrapped = '{"memories": [{"kind": "profile", "content": "用户是后端工程师"}]}'
    assert parse_extracted_memories(wrapped)[0]["content"] == "用户是后端工程师"
    assert parse_extracted_memories("[]") == []
    assert parse_extracted_memories("不是 JSON") == []
    assert len(parse_extracted_memories(str([{"content": f"用户偏好编号 {i} 的配置"}] for i in range(8)))) <= 5


def test_should_extract_and_block_and_schema() -> None:
    assert should_extract_memory("请记住：我最喜欢的水果是榴莲")
    assert should_extract_memory("我的职业是后端工程师")
    assert not should_extract_memory("今天天气怎么样")
    assert not should_extract_memory("hi")
    assert not should_extract_memory("")

    block = build_memory_block([_Mem("1", "profile", "用户是一名后端工程师"), _Mem("2", "fact", "  ")])
    assert "【长期记忆】" in block and "后端工程师" in block
    assert build_memory_block([]) == ""

    m = MemoryCreate(kind="preference", content="  用户   喜欢简洁回答 ")
    assert m.content == "用户 喜欢简洁回答"
    with pytest.raises(ValidationError):
        MemoryCreate(kind="preference", content="   ")
    assert normalize_memory_content("a" * 400) == "a" * 300
