import pytest

from app.ai_assist import build_optimize_messages, clean_optimized_text


def test_build_optimize_messages_intro_and_prompt() -> None:
    msgs = build_optimize_messages("agent_intro", "代码评审专家", "")
    assert msgs[0]["role"] == "system" and "简介" in msgs[0]["content"]
    assert "代码评审专家" in msgs[1]["content"] and "当前内容为空" in msgs[1]["content"]

    msgs2 = build_optimize_messages("skill_prompt", "翻译", "把中文翻译成英文", description="中英互译")
    assert "翻译" in msgs2[1]["content"] and "中英互译" in msgs2[1]["content"]
    assert "把中文翻译成英文" in msgs2[1]["content"]


def test_build_optimize_messages_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError):
        build_optimize_messages("unknown", "x", "")


def test_clean_optimized_text_strips_fence_and_quotes() -> None:
    assert clean_optimized_text("```\n你是助手\n```", kind="agent_prompt") == "你是助手"
    assert clean_optimized_text('“专业代码评审助手”', kind="agent_intro") == "专业代码评审助手"
    assert clean_optimized_text("多行\n简介  内容", kind="agent_intro") == "多行 简介 内容"
    assert clean_optimized_text("", kind="skill_prompt") == ""


def test_title_messages_and_clean_title() -> None:
    from app.title_service import build_title_messages, clean_title

    msgs = build_title_messages("帮我写一个 Python 爬虫抓取新闻标题\n并保存到 CSV")
    assert msgs[0]["role"] == "system" and "标题" in msgs[0]["content"]
    assert "爬虫" in msgs[1]["content"]

    assert clean_title("“Python 爬虫方案”") == "Python 爬虫方案"
    assert clean_title("`周报整理`。") == "周报整理"
    assert clean_title("多行\n标题 内容") == "多行 标题 内容"
    assert len(clean_title("这是一个非常非常非常非常非常非常非常非常长的标题内容测试")) <= 24
    assert clean_title("   ") == ""
