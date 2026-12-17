import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..models import Model, ModelBinding, ModelProvider, User
from ..schemas import (
    AvailableModelOut,
    CreateModelRequest,
    ModelBindingOut,
    ModelOut,
    UpdateModelRequest,
    UpsertBindingsRequest,
)

router = APIRouter(prefix="/v1")


async def _get_model(db: AsyncSession, user: User, model_id: uuid.UUID) -> Model:
    model = await db.scalar(
        select(Model).where(Model.id == model_id, Model.owner_user_id == user.id)
    )
    if model is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "模型不存在")
    return model


async def _ensure_provider_owned(db: AsyncSession, user: User, provider_id: uuid.UUID) -> None:
    found = await db.scalar(
        select(ModelProvider.id).where(
            ModelProvider.id == provider_id,
            ModelProvider.owner_user_id == user.id,
        )
    )
    if found is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "供应商不存在")


# ---------------- Models ----------------


@router.get("/models", response_model=list[ModelOut], tags=["Models"])
async def list_models(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Model]:
    rows = await db.scalars(
        select(Model).where(Model.owner_user_id == user.id).order_by(Model.created_at.asc())
    )
    return list(rows)


@router.post("/models", status_code=status.HTTP_201_CREATED, response_model=ModelOut, tags=["Models"])
async def create_model(
    body: CreateModelRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Model:
    await _ensure_provider_owned(db, user, body.provider_id)
    model = Model(
        provider_id=body.provider_id,
        owner_user_id=user.id,
        model_key=body.model_key,
        display_name=body.display_name,
        capabilities=list(body.capabilities),
        ctx_len=body.ctx_len,
        enabled=body.enabled,
        price_in=body.price_in,
        price_out=body.price_out,
    )
    db.add(model)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ApiError("CONFLICT", 409, "该供应商下已存在同名模型") from exc
    await db.refresh(model)
    return model


@router.patch("/models/{id}", response_model=ModelOut, tags=["Models"])
async def update_model(
    id: uuid.UUID,
    body: UpdateModelRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Model:
    model = await _get_model(db, user, id)
    fields = body.model_dump(exclude_unset=True)
    for key in ("model_key", "display_name", "capabilities", "ctx_len", "enabled", "price_in", "price_out"):
        if key in fields:
            value = fields[key]
            if key == "capabilities":
                value = list(value or [])
            setattr(model, key, value)
    if fields:
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise ApiError("CONFLICT", 409, "该供应商下已存在同名模型") from exc
        await db.refresh(model)
    return model


@router.delete("/models/{id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Models"])
async def delete_model(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    model = await _get_model(db, user, id)
    await db.delete(model)
    await db.commit()


@router.get("/models/available", response_model=list[AvailableModelOut], tags=["Models"])
async def available_models(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AvailableModelOut]:
    rows = await db.execute(
        select(Model, ModelProvider)
        .join(ModelProvider, Model.provider_id == ModelProvider.id)
        .where(
            Model.owner_user_id == user.id,
            Model.enabled.is_(True),
            ModelProvider.enabled.is_(True),
        )
        .order_by(Model.created_at.asc())
    )
    return [
        AvailableModelOut(
            id=model.id,
            display_name=model.display_name,
            provider_label=provider.label,
            capabilities=list(model.capabilities or []),
        )
        for model, provider in rows.all()
    ]


# ---------------- ModelBindings ----------------


async def _list_bindings(db: AsyncSession, user: User) -> list[ModelBindingOut]:
    rows = await db.scalars(
        select(ModelBinding)
        .where(ModelBinding.user_id == user.id)
        .order_by(ModelBinding.purpose.asc())
    )
    return [
        ModelBindingOut(
            purpose=b.purpose,
            model_id=b.model_id,
            fallback_ids=list(b.fallback_ids or []),
            params=dict(b.params or {}),
        )
        for b in rows
    ]


@router.get("/model-bindings", response_model=list[ModelBindingOut], tags=["ModelBindings"])
async def list_bindings(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ModelBindingOut]:
    return await _list_bindings(db, user)


@router.put("/model-bindings", response_model=list[ModelBindingOut], tags=["ModelBindings"])
async def upsert_bindings(
    body: UpsertBindingsRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ModelBindingOut]:
    seen: set[str] = set()
    referenced: set[uuid.UUID] = set()
    for b in body.bindings:
        if b.purpose in seen:
            raise ApiError("VALIDATION_ERROR", 422, f"purpose 重复：{b.purpose}")
        seen.add(b.purpose)
        referenced.add(b.model_id)
        referenced.update(b.fallback_ids)

    if referenced:
        owned = set(
            await db.scalars(
                select(Model.id).where(Model.id.in_(referenced), Model.owner_user_id == user.id)
            )
        )
        if referenced - owned:
            raise ApiError("RESOURCE_NOT_FOUND", 404, "绑定的模型不存在")

    # 批量覆盖：先清空该用户全部绑定，再按请求写入
    await db.execute(delete(ModelBinding).where(ModelBinding.user_id == user.id))
    for b in body.bindings:
        db.add(
            ModelBinding(
                user_id=user.id,
                purpose=b.purpose,
                model_id=b.model_id,
                fallback_ids=list(b.fallback_ids),
                params=dict(b.params),
            )
        )
    await db.commit()
    return await _list_bindings(db, user)
