"""长期记忆：从对话中抽取用户事实/偏好，按关键词相关性检索并注入上下文。

当前不依赖 embedding 模型（供应商未提供），采用关键词/中文二元组匹配 + 固定注入 profile/preference 类记忆；
后续接入 embedding 后可平滑替换检索打分。
"""

import asyncio
import json
import logging
import re
import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .agent.model_router import resolve_model_chain
from .agent.providers import ProviderError
from .db import SessionLocal
from .deps import set_rls_user
from .models import Memory

logger = logging.getLogger("allroad")

MEMORY_KINDS = ("fact", "preference", "profile", "project")
MAX_CONTENT_CHARS = 300
MAX_EXTRACT_PER_TURN = 5
MAX_LOAD_MEMORIES = 400
_RUNNING_TASKS: set[asyncio.Task[Any]] = set()

_STOPWORDS = {
    "the", "and", "for", "you", "are", "with", "this", "that", "what", "how",
    "什么", "怎么", "为什么", "可以", "帮我", "请问", "一下", "我的", "我是", "我们",
    "这个", "那个", "告诉", "知道", "现在", "然后", "就是", "还是", "一个",
    "请", "你", "我", "他", "她", "它", "的", "了", "吗", "呢", "吧", "啊", "是", "在",
    "有", "和", "与", "就", "都", "也", "很", "不", "要", "会", "能", "把", "被", "给",
}

_EXTRACT_HINT_RE = re.compile(
    r"(记住|记得|请记|别忘|我是|我叫|我的|我喜欢|我偏好|我习惯|我不喜欢|我讨厌|"
    r"以后|今后|下次|默认|职业|工作|负责|项目|住在|来自|希望|倾向|别用|不要用|总是)"
)


def normalize_memory_content(text: str) -> str:
    s = " ".join(str(text or "").split()).strip()
    return s[:MAX_CONTENT_CHARS]


def extract_terms(text: str) -> set[str]:
    """提取用于匹配的词项：英文/数字词 + 中文连续段的二元组。"""
    raw = str(text or "").lower()
    terms: set[str] = set()
    for token in re.findall(r"[a-z0-9_+#.]+", raw):
        if len(token) >= 2 and token not in _STOPWORDS:
            terms.add(token)
    for seg in re.findall(r"[\u4e00-\u9fff]+", raw):
        if len(seg) >= 2:
            for i in range(len(seg) - 1):
                gram = seg[i : i + 2]
                if gram not in _STOPWORDS:
                    terms.add(gram)
        if len(seg) >= 2 and len(seg) <= 6 and seg not in _STOPWORDS:
            terms.add(seg)
    return terms


def score_memory(content: str, query_terms: set[str]) -> float:
    if not query_terms:
        return 0.0
    text = str(content or "").lower()
    score = 0.0
    for term in query_terms:
        if term in text:
            score += 1.0 if term.isascii() else 0.6
    return score


def select_relevant_memories(
    memories: Iterable[Any],
    query: str,
    *,
    limit: int = 6,
    always_kinds: tuple[str, ...] = ("profile", "preference"),
    always_limit: int = 2,
) -> list[Any]:
    """按相关度挑选记忆；无命中时仍带上少量 profile/preference 记忆。"""
    items = list(memories)
    if not items:
        return []
    query_terms = extract_terms(query)
    scored: list[tuple[float, int, Any]] = []
    for idx, mem in enumerate(items):
        s = score_memory(getattr(mem, "content", ""), query_terms)
        if s > 0:
            scored.append((s, -idx, mem))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    picked: list[Any] = [x[2] for x in scored[:limit]]
    picked_ids = {str(getattr(m, "id", "")) for m in picked}
    if always_limit > 0:
        extra = 0
        for mem in items:
            if extra >= always_limit:
                break
            mid = str(getattr(mem, "id", ""))
            if mid in picked_ids:
                continue
            if getattr(mem, "kind", "") in always_kinds:
                picked.append(mem)
                picked_ids.add(mid)
                extra += 1
    return picked[:limit]


def build_memory_block(memories: Iterable[Any]) -> str:
    lines = []
    for mem in memories:
        content = normalize_memory_content(getattr(mem, "content", ""))
        if content:
            lines.append(f"- {content}")
    if not lines:
        return ""
    return (
        "\n\n【长期记忆】以下是关于用户的长期记忆（偏好/背景/项目事实），"
        "回答时请自然参考，不要逐条复述或声称“根据记忆”：\n" + "\n".join(lines)
    )


def should_extract_memory(user_text: str) -> bool:
    text = str(user_text or "").strip()
    if len(text) < 4 or len(text) > 4000:
        return False
    return bool(_EXTRACT_HINT_RE.search(text))


def build_extract_messages(transcript: str) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "你是长期记忆抽取助手。请从对话中抽取值得长期记住的、关于用户的稳定信息：\n"
                "- 只抽取用户明确陈述或反复体现的事实、偏好、身份背景、长期项目约定；\n"
                "- 不要抽取一次性的问题、临时任务、模型自己的猜测或敏感信息（密码、密钥、证件号等）；\n"
                "- 每条记忆是一句独立、可脱离上下文理解的中文陈述（不超过 60 字）；\n"
                "- kind 取值：profile（身份/背景）、preference（偏好/习惯/禁忌）、"
                "project（长期项目约定）、fact（其他稳定事实）；\n"
                "- 最多 5 条；没有值得记住的内容就输出 []。\n"
                "只输出 JSON 数组，例如：[{\"kind\":\"preference\",\"content\":\"用户偏好使用 Rust 编写后端服务\"}]"
            ),
        },
        {"role": "user", "content": transcript[:4000]},
    ]


def parse_extracted_memories(raw_text: str) -> list[dict[str, str]]:
    """解析模型输出的 JSON 数组，容错处理代码块围栏与非法条目。"""
    s = str(raw_text or "").strip()
    if not s:
        return []
    if s.startswith("```"):
        lines = [ln for ln in s.splitlines() if not ln.strip().startswith("```")]
        s = "\n".join(lines).strip()
    data: Any = None
    try:
        data = json.loads(s)
    except json.JSONDecodeError:
        start, end = s.find("["), s.rfind("]")
        if start >= 0 and end > start:
            try:
                data = json.loads(s[start : end + 1])
            except json.JSONDecodeError:
                return []
        else:
            return []
    if isinstance(data, dict):
        data = data.get("memories") or data.get("items") or []
    if not isinstance(data, list):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in data:
        kind = "fact"
        raw_content: Any = ""
        if isinstance(item, str):
            raw_content = item
        elif isinstance(item, dict):
            kind = str(item.get("kind") or "fact").strip().lower()
            raw_content = item.get("content")
        else:
            continue
        if kind not in MEMORY_KINDS:
            kind = "fact"
        text = normalize_memory_content(str(raw_content or ""))
        if len(text) < 4:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"kind": kind, "content": text})
        if len(out) >= MAX_EXTRACT_PER_TURN:
            break
    return out


async def _collect_reply(provider: Any, model_key: str, messages: list[dict[str, str]]) -> str:
    parts: list[str] = []
    async for chunk in provider.stream_chat(messages, model=model_key, temperature=0.1):
        if chunk.delta:
            parts.append(chunk.delta)
    return "".join(parts)


async def extract_memories_from_text(db: AsyncSession, user_id: uuid.UUID, transcript: str) -> list[Memory]:
    """调用模型从对话文本抽取记忆并去重落库，返回新建的记忆列表。"""
    try:
        chain = await resolve_model_chain(db, user_id)
    except ProviderError as exc:
        logger.info("memory extraction skipped: %s", exc)
        return []
    if not chain:
        return []
    messages = build_extract_messages(transcript)
    raw_text = ""
    for rm in chain:
        try:
            raw_text = await asyncio.wait_for(_collect_reply(rm.provider, rm.model_key, messages), timeout=40.0)
            if raw_text.strip():
                break
        except (ProviderError, TimeoutError):
            continue
    candidates = parse_extracted_memories(raw_text)
    if not candidates:
        return []

    existing = list(
        await db.scalars(
            select(Memory).where(Memory.user_id == user_id).order_by(Memory.updated_at.desc()).limit(MAX_LOAD_MEMORIES)
        )
    )
    existing_texts = [str(m.content).strip().lower() for m in existing]
    created: list[Memory] = []
    for cand in candidates:
        content = cand["content"]
        low = content.lower()
        if any(low == ex or low in ex or ex in low for ex in existing_texts):
            continue
        mem = Memory(user_id=user_id, kind=cand["kind"], content=content)
        db.add(mem)
        created.append(mem)
        existing_texts.append(low)
    if created:
        await db.commit()
        for mem in created:
            await db.refresh(mem)
        logger.info("memory extracted: user=%s count=%s", user_id, len(created))
    return created


async def extract_from_conversation(
    user_id: uuid.UUID, conversation_id: uuid.UUID, *, last_n: int = 6
) -> list[Memory]:
    """从指定会话最近若干条消息中抽取记忆。"""
    from .models import Conversation, Message

    async with SessionLocal() as db:
        await set_rls_user(db, user_id)
        conv = await db.scalar(
            select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        )
        if conv is None:
            return []
        rows = list(
            await db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id, Message.user_id == user_id)
                .order_by(Message.seq.desc())
                .limit(last_n)
            )
        )
        rows.reverse()
        lines = []
        for m in rows:
            who = "用户" if m.role == "user" else "助手" if m.role == "assistant" else m.role
            lines.append(f"{who}：{m.content[:800]}")
        if not lines:
            return []
        return await extract_memories_from_text(db, user_id, "\n".join(lines))


async def _run_extraction_task(user_id: uuid.UUID, conversation_id: uuid.UUID, transcript: str) -> None:
    try:
        async with SessionLocal() as db:
            await set_rls_user(db, user_id)
            await extract_memories_from_text(db, user_id, transcript)
    except Exception:  # noqa: BLE001
        logger.exception("background memory extraction failed: conv=%s", conversation_id)


def schedule_extraction(user_id: uuid.UUID, conversation_id: uuid.UUID, user_text: str, assistant_text: str) -> None:
    """在回复完成后异步抽取记忆（不阻塞用户回复，失败仅记日志）。"""
    if not should_extract_memory(user_text):
        return
    transcript = f"用户：{user_text[:1500]}\n助手：{assistant_text[:500]}"
    task = asyncio.create_task(_run_extraction_task(user_id, conversation_id, transcript))
    _RUNNING_TASKS.add(task)
    task.add_done_callback(_RUNNING_TASKS.discard)


async def retrieve_memories_for_query(
    db: AsyncSession, user_id: uuid.UUID, query: str, *, limit: int = 6
) -> list[Memory]:
    memories = list(
        await db.scalars(
            select(Memory)
            .where(Memory.user_id == user_id)
            .order_by(Memory.updated_at.desc())
            .limit(MAX_LOAD_MEMORIES)
        )
    )
    return select_relevant_memories(memories, query, limit=limit)
