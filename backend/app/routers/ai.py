"""AI 辅助接口：优化智能体/技能简介与系统提示词。"""

import asyncio
import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent.model_router import resolve_model_chain
from ..agent.providers import ProviderError
from ..ai_assist import build_optimize_messages, clean_optimized_text
from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..models import User
from ..schemas import AiOptimizeOut, AiOptimizeRequest

logger = logging.getLogger("allroad")
router = APIRouter(prefix="/v1/ai", tags=["AI"])


async def _collect_reply(provider, model_key: str, messages: list) -> str:  # type: ignore[no-untyped-def]
    parts: list[str] = []
    async for chunk in provider.stream_chat(messages, model=model_key, temperature=0.4):
        if chunk.delta:
            parts.append(chunk.delta)
    return "".join(parts)


@router.post("/optimize", response_model=AiOptimizeOut)
async def optimize_text(
    body: AiOptimizeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AiOptimizeOut:
    messages = build_optimize_messages(body.kind, body.name, body.current_text, body.description)
    try:
        chain = await resolve_model_chain(db, user.id, override_model_id=body.model_id)
    except ProviderError as exc:
        raise ApiError("MODEL_NOT_AVAILABLE", 503, f"模型不可用：{exc}") from exc
    if not chain:
        raise ApiError("MODEL_NOT_AVAILABLE", 503, "尚未配置可用模型，请先在「模型与绑定」中配置")

    last_error: ProviderError | None = None
    for rm in chain:
        try:
            raw_text = await asyncio.wait_for(_collect_reply(rm.provider, rm.model_key, messages), timeout=45.0)
        except ProviderError as exc:
            last_error = exc
            logger.warning("ai optimize model failed: model=%s code=%s", rm.model_key, exc.code)
            continue
        except TimeoutError:
            last_error = ProviderError("MODEL_NOT_AVAILABLE", "upstream timeout")
            continue
        text = clean_optimized_text(raw_text, kind=body.kind)
        if text:
            return AiOptimizeOut(text=text, model=rm.model_key)
        last_error = ProviderError("MODEL_NOT_AVAILABLE", "empty reply")
    detail = last_error.code if last_error else "MODEL_NOT_AVAILABLE"
    raise ApiError("MODEL_NOT_AVAILABLE", 503, f"模型暂时不可用（{detail}），请稍后重试或手动填写")
