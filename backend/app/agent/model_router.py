"""Model Router：按功能绑定（main + fallback）解析可用模型链；无绑定时回退到环境变量默认模型。"""
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings, get_settings
from ..crypto import decrypt_secret
from ..models import Model, ModelBinding, ModelProvider
from .providers import ChatProvider, OpenAICompatProvider, ProviderError

logger = logging.getLogger("allroad")


@dataclass
class ResolvedModel:
    provider: ChatProvider
    model_key: str
    model_id: uuid.UUID | None = None
    params: dict[str, Any] = field(default_factory=dict)


async def resolve_model_chain(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    override_model_id: uuid.UUID | None = None,
    settings: Settings | None = None,
) -> list[ResolvedModel]:
    """返回按优先级排列的模型链（override / main 绑定 / fallback / env 默认兜底）。"""
    settings = settings or get_settings()
    if not settings.llm_enabled:
        raise ProviderError("MODEL_NOT_AVAILABLE", "模型调用已禁用（LLM_ENABLED=false）")

    chain_ids: list[uuid.UUID] = []
    if override_model_id is not None:
        chain_ids.append(override_model_id)

    binding = await db.scalar(
        select(ModelBinding).where(ModelBinding.user_id == user_id, ModelBinding.purpose == "main")
    )
    binding_params: dict[str, Any] = dict(binding.params or {}) if binding is not None else {}
    if binding is not None:
        for mid in [binding.model_id, *(binding.fallback_ids or [])]:
            if mid not in chain_ids:
                chain_ids.append(mid)

    chain: list[ResolvedModel] = []
    for mid in chain_ids:
        model = await db.scalar(
            select(Model).where(
                Model.id == mid,
                Model.owner_user_id == user_id,
                Model.enabled.is_(True),
            )
        )
        if model is None:
            continue
        provider = await db.scalar(
            select(ModelProvider).where(
                ModelProvider.id == model.provider_id,
                ModelProvider.owner_user_id == user_id,
                ModelProvider.enabled.is_(True),
            )
        )
        if provider is None:
            continue
        try:
            api_key = decrypt_secret(provider.credentials_enc)
        except Exception:  # noqa: BLE001
            logger.exception("decrypt provider credentials failed: provider=%s", provider.id)
            continue
        chain.append(
            ResolvedModel(
                provider=OpenAICompatProvider(
                    base_url=provider.base_url,
                    api_key=api_key,
                    timeout=settings.llm_timeout_seconds,
                ),
                model_key=model.model_key,
                model_id=model.id,
                params=dict(binding_params),
            )
        )

    if chain:
        return chain

    # 环境变量默认模型兜底（未配置任何 DB 绑定/模型时）
    if settings.llm_base_url and settings.llm_api_key and settings.llm_model:
        return [
            ResolvedModel(
                provider=OpenAICompatProvider(
                    base_url=settings.llm_base_url,
                    api_key=settings.llm_api_key,
                    timeout=settings.llm_timeout_seconds,
                ),
                model_key=settings.llm_model,
                model_id=None,
            )
        ]
    raise ProviderError("MODEL_NOT_AVAILABLE", "没有可用的模型（未配置功能绑定或默认模型）")
