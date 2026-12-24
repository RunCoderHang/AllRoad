"""AI 辅助生成：优化智能体/技能简介与系统提示词（供表单「模型优化」按钮调用）。"""

from typing import Any

_KIND_SPECS: dict[str, dict[str, str]] = {
    "agent_intro": {
        "system": (
            "你是产品文案助手。请把智能体的简介优化为 1~2 句中文，不超过 60 字，"
            "说明它是什么、能帮用户做什么、适合什么场景。只输出简介正文，不要引号、不要解释。"
        ),
        "label": "智能体",
    },
    "agent_prompt": {
        "system": (
            "你是提示词工程专家。请把智能体的系统提示词优化为结构清晰的中文提示词，"
            "包含以下部分（用简洁小标题或分段）：角色定位、核心能力、回答风格与输出要求、边界与约束。"
            "保留用户原有意图与已提及的信息，可以补全合理细节，但不要编造不存在的工具或功能。"
            "只输出优化后的系统提示词正文，不要额外解释。"
        ),
        "label": "智能体",
    },
    "skill_intro": {
        "system": (
            "你是产品文案助手。请把技能的简介优化为 1~2 句中文，不超过 60 字，"
            "说明这个技能的用途和典型使用场景。只输出简介正文，不要引号、不要解释。"
        ),
        "label": "技能",
    },
    "skill_prompt": {
        "system": (
            "你是提示词工程专家。请把技能的系统提示词优化为结构清晰的中文执行规则，"
            "包含：适用场景、执行步骤或方法、输出格式要求、注意事项与边界。"
            "保留用户原有意图与信息，不要编造不存在的工具。只输出优化后的提示词正文，不要额外解释。"
        ),
        "label": "技能",
    },
}

MAX_CURRENT_CHARS = 4000


def build_optimize_messages(kind: str, name: str, current_text: str, description: str = "") -> list[dict[str, Any]]:
    spec = _KIND_SPECS.get(kind)
    if spec is None:
        raise ValueError(f"不支持的优化类型：{kind}")
    label = spec["label"]
    name_clean = (name or "").strip()[:120]
    current_clean = (current_text or "").strip()[:MAX_CURRENT_CHARS]
    desc_clean = (description or "").strip()[:400]

    user_lines: list[str] = []
    if name_clean:
        user_lines.append(f"{label}名称：{name_clean}")
    if desc_clean and kind.endswith("_prompt"):
        user_lines.append(f"{label}简介：{desc_clean}")
    if current_clean:
        user_lines.append(f"当前内容（请在此基础上优化）：\n{current_clean}")
    else:
        user_lines.append("当前内容为空，请根据名称生成一版高质量内容。")
    return [
        {"role": "system", "content": spec["system"]},
        {"role": "user", "content": "\n\n".join(user_lines)},
    ]


def clean_optimized_text(text: str, *, kind: str) -> str:
    """去除模型可能包裹的代码块围栏与首尾引号。"""
    s = (text or "").strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    if len(s) >= 2 and s[0] in ("“", '"', "'") and s[-1] in ("”", '"', "'"):
        s = s[1:-1].strip()
    if kind.endswith("_intro"):
        s = " ".join(s.split())
    return s[:4000]
