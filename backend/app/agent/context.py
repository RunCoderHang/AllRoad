"""对话上下文组装：系统提示词 + 技能补充 + 最近若干条历史消息。"""

from typing import Any

DEFAULT_SYSTEM_PROMPT = "你是 AllRoad 的私人 AI 助手，请用简洁、准确、友好的语言回答用户问题。"


def build_context(
    system_prompt: str | None,
    history: list[tuple[str, str]],
    *,
    max_messages: int = 40,
) -> list[dict[str, str]]:
    """history 为按时间正序的 (role, content) 列表；只保留 user/assistant/system 且内容非空的条目。"""
    messages: list[dict[str, str]] = []
    prompt = (system_prompt if system_prompt is not None else DEFAULT_SYSTEM_PROMPT) or ""
    prompt = prompt.strip()
    if prompt:
        messages.append({"role": "system", "content": prompt})

    valid: list[tuple[str, str]] = []
    for role, content in history:
        if role not in ("user", "assistant", "system"):
            continue
        if not content or not content.strip():
            continue
        valid.append((role, content))
    recent = valid[-max_messages:] if max_messages > 0 else []
    for role, content in recent:
        messages.append({"role": role, "content": content})
    return messages


def _format_examples(examples: list[dict] | None, *, heading: str = "## 示例对话") -> str:
    """把启用示例格式化为「## 示例对话」文本块；无有效示例返回空串。"""
    valid: list[tuple[int, str, str, str]] = []
    for ex in examples or []:
        if not isinstance(ex, dict):
            continue
        if ex.get("enabled") is False:
            continue
        user_text = ex.get("user")
        assistant_text = ex.get("assistant")
        if not isinstance(user_text, str) or not isinstance(assistant_text, str):
            continue
        if not user_text.strip() or not assistant_text.strip():
            continue
        order = ex.get("order")
        order_int = order if isinstance(order, int) and not isinstance(order, bool) else 0
        title = ex.get("title")
        title_text = title.strip() if isinstance(title, str) else ""
        valid.append((order_int, title_text, user_text.strip(), assistant_text.strip()))

    if not valid:
        return ""
    valid.sort(key=lambda item: item[0])
    lines = [heading]
    for idx, (_, title, user_text, assistant_text) in enumerate(valid, 1):
        head = f"### 示例 {idx}" + (f"：{title}" if title else "")
        lines.extend([head, f"用户：{user_text}", f"助手：{assistant_text}"])
    return "\n".join(lines)


def build_agent_system_prompt(
    system_prompt: str | None,
    *,
    tone: str | None = None,
    examples: list[dict] | None = None,
) -> str:
    """组装智能体系统提示词：人设 + 语气 + 启用示例（按 order 升序）。

    - system_prompt 为空时回退 DEFAULT_SYSTEM_PROMPT
    - examples 仅注入 enabled 不为 False 且 user/assistant 非空的条目
    """
    prompt = (system_prompt or "").strip() or DEFAULT_SYSTEM_PROMPT
    parts: list[str] = [prompt]

    if isinstance(tone, str) and tone.strip():
        parts.append(f"语气风格：{tone.strip()}")

    examples_block = _format_examples(examples)
    if examples_block:
        parts.append(examples_block)

    return "\n\n".join(parts)


def build_skill_system_prompt(skills: list[dict[str, Any]] | None) -> str:
    """把智能体绑定的技能拼成补充系统提示词（按传入顺序）。

    每个技能输出「## 技能：名称」+ 描述 + 规则提示词 + 启用示例；
    system_prompt 与示例均为空的技能跳过；无任何有效技能返回空串。
    """
    blocks: list[str] = []
    for skill in skills or []:
        if not isinstance(skill, dict):
            continue
        name = str(skill.get("name") or "").strip()
        desc = str(skill.get("description") or "").strip()
        prompt = str(skill.get("system_prompt") or "").strip()
        examples_block = _format_examples(skill.get("examples"), heading="### 技能示例对话")
        if not prompt and not examples_block:
            continue
        parts: list[str] = [f"## 技能：{name}" if name else "## 技能"]
        if desc:
            parts.append(desc)
        if prompt:
            parts.append(prompt)
        if examples_block:
            parts.append(examples_block)
        blocks.append("\n\n".join(parts))
    return "\n\n".join(blocks)
