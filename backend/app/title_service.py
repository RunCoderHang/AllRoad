"""会话标题：首条消息后异步调用模型生成简短标题，失败保留兜底标题。"""

import datetime
import logging
import uuid
from typing import Any

from sqlalchemy import select

from .agent.model_router import resolve_model_chain
from .agent.providers import ProviderError
from .db import SessionLocal
from .deps import set_rls_user
from .events import append_event, mark_delivered, publish_event
from .models import Conversation

logger = logging.getLogger("allroad")

MAX_TITLE_CHARS = 24


def build_title_messages(content: str) -> list[dict[str, Any]]:
    text = " ".join((content or "").split())[:500]
    return [
        {
            "role": "system",
            "content": (
                "你是会话标题生成助手。请根据用户的第一条消息生成简短中文标题，"
                "不超过 15 个字，准确概括主题；不要引号、书名号、Markdown 或结尾标点。只输出标题本身。"
            ),
        },
        {"role": "user", "content": text},
    ]


def clean_title(text: str) -> str:
    s = " ".join((text or "").split()).strip()
    if s.startswith("```"):
        lines = [ln for ln in s.splitlines() if not ln.strip().startswith("```")]
        s = " ".join(lines).strip()
    for ch in ('"', "'", "“", "”", "「", "」", "《", "》", "`", "*", "#"):
        s = s.replace(ch, "")
    s = s.strip("。！？!?.,，、:：;； ")
    if len(s) > MAX_TITLE_CHARS:
        s = s[:MAX_TITLE_CHARS]
    return s.strip()


async def generate_conversation_title(
    *, user_id: uuid.UUID, conversation_id: uuid.UUID, content: str, base_title: str
) -> None:
    """异步生成标题：仅当会话标题仍等于首条消息兜底标题时才覆盖，避免覆盖用户手动重命名。"""
    try:
        async with SessionLocal() as db:
            await set_rls_user(db, user_id)
            try:
                chain = await resolve_model_chain(db, user_id)
            except ProviderError as exc:
                logger.info("title generation skipped: %s", exc)
                return
            if not chain:
                return
            messages = build_title_messages(content)
            new_title = ""
            for rm in chain:
                parts: list[str] = []
                try:
                    async for chunk in rm.provider.stream_chat(messages, model=rm.model_key, temperature=0.2):
                        if chunk.delta:
                            parts.append(chunk.delta)
                except ProviderError:
                    continue
                new_title = clean_title("".join(parts))
                if new_title:
                    break
            if not new_title or new_title == base_title:
                return
            conv = await db.scalar(
                select(Conversation).where(
                    Conversation.id == conversation_id, Conversation.user_id == user_id
                )
            )
            if conv is None or conv.title != base_title:
                return
            conv.title = new_title
            envelope = await append_event(
                db,
                user_id,
                "conversation.updated",
                {
                    "conversation_id": str(conversation_id),
                    "patch": {"title": new_title},
                    "updated_at": datetime.datetime.now(datetime.UTC).isoformat(),
                },
            )
            await db.commit()
            if await publish_event(user_id, envelope):
                await mark_delivered(db, envelope["id"])
    except Exception:  # noqa: BLE001
        logger.exception("generate conversation title failed: conv=%s", conversation_id)
