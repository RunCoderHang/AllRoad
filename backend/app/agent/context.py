"""对话上下文组装：系统提示词 + 最近若干条历史消息。"""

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
