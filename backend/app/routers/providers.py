import time
import uuid

import httpx
from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..crypto import decrypt_secret, encrypt_secret
from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..models import ModelProvider, User
from ..schemas import CreateProviderRequest, ProviderOut, TestResult, UpdateProviderRequest

router = APIRouter(prefix="/v1")


async def _get_provider(db: AsyncSession, user: User, provider_id: uuid.UUID) -> ModelProvider:
    provider = await db.scalar(
        select(ModelProvider).where(
            ModelProvider.id == provider_id,
            ModelProvider.owner_user_id == user.id,
        )
    )
    if provider is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "供应商不存在")
    return provider


@router.get("/providers", response_model=list[ProviderOut], tags=["Providers"])
async def list_providers(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ModelProvider]:
    rows = await db.scalars(
        select(ModelProvider)
        .where(ModelProvider.owner_user_id == user.id)
        .order_by(ModelProvider.created_at.asc())
    )
    return list(rows)


@router.post(
    "/providers",
    status_code=status.HTTP_201_CREATED,
    response_model=ProviderOut,
    tags=["Providers"],
)
async def create_provider(
    body: CreateProviderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ModelProvider:
    provider = ModelProvider(
        owner_user_id=user.id,
        type=body.type,
        label=body.label,
        base_url=body.base_url,
        credentials_enc=encrypt_secret(body.credentials),
        enabled=body.enabled,
    )
    db.add(provider)
    await db.commit()
    await db.refresh(provider)
    return provider


@router.patch("/providers/{id}", response_model=ProviderOut, tags=["Providers"])
async def update_provider(
    id: uuid.UUID,
    body: UpdateProviderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ModelProvider:
    provider = await _get_provider(db, user, id)
    fields = body.model_dump(exclude_unset=True)
    for key in ("type", "base_url", "label", "enabled"):
        if key in fields:
            setattr(provider, key, fields[key])
    if "credentials" in fields and fields["credentials"] is not None:
        provider.credentials_enc = encrypt_secret(fields["credentials"])
    if fields:
        await db.commit()
        await db.refresh(provider)
    return provider


@router.delete("/providers/{id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Providers"])
async def delete_provider(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    provider = await _get_provider(db, user, id)
    await db.delete(provider)
    await db.commit()


@router.post("/providers/{id}/test", response_model=TestResult, tags=["Providers"])
async def test_provider(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TestResult:
    """连通性测试：GET {base_url}/v1/models，带加密存储的 API Key；不回显密钥。"""
    provider = await _get_provider(db, user, id)
    try:
        api_key = decrypt_secret(provider.credentials_enc)
    except Exception:  # noqa: BLE001
        return TestResult(ok=False, detail="凭据解密失败")
    base = provider.base_url.rstrip("/")
    url = f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
        latency_ms = int((time.perf_counter() - started) * 1000)
        if resp.status_code >= 400:
            return TestResult(ok=False, latency_ms=latency_ms, detail=f"upstream HTTP {resp.status_code}")
        return TestResult(ok=True, latency_ms=latency_ms, detail="ok")
    except httpx.HTTPError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return TestResult(ok=False, latency_ms=latency_ms, detail=f"request failed: {type(exc).__name__}")
