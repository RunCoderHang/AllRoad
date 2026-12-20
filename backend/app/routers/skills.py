"""Skills（技能包）CRUD；单人自托管，全部归属当前用户。"""

import datetime
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..models import Model, Skill, User
from ..schemas import CreateSkillRequest, SkillOut, UpdateSkillRequest

router = APIRouter(prefix="/v1")

_UPDATABLE_FIELDS = (
    "name",
    "description",
    "system_prompt",
    "examples",
    "tool_allowlist",
    "kb_connector_ids",
    "model_id",
    "enabled",
)


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


async def _get_skill(db: AsyncSession, user: User, skill_id: uuid.UUID) -> Skill:
    skill = await db.scalar(
        select(Skill).where(Skill.id == skill_id, Skill.owner_user_id == user.id)
    )
    if skill is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "技能不存在")
    return skill


async def _ensure_model_owned(db: AsyncSession, user: User, model_id: uuid.UUID | None) -> None:
    if model_id is None:
        return
    found = await db.scalar(
        select(Model.id).where(Model.id == model_id, Model.owner_user_id == user.id)
    )
    if found is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "模型不存在")


def _skill_out(skill: Skill) -> SkillOut:
    return SkillOut(
        id=skill.id,
        name=skill.name,
        description=skill.description,
        system_prompt=skill.system_prompt,
        examples=skill.examples or [],
        tool_allowlist=list(skill.tool_allowlist or []),
        kb_connector_ids=list(skill.kb_connector_ids or []),
        model_id=skill.model_id,
        enabled=skill.enabled,
        created_at=skill.created_at,
        updated_at=skill.updated_at,
    )


@router.get("/skills", response_model=list[SkillOut], tags=["Skills"])
async def list_skills(
    scope: Literal["all", "mine"] = Query(default="all"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SkillOut]:
    del scope  # 单人自托管：all 与 mine 等价
    rows = await db.scalars(
        select(Skill)
        .where(Skill.owner_user_id == user.id)
        .order_by(Skill.created_at.asc(), Skill.id.asc())
    )
    return [_skill_out(s) for s in rows]


@router.post("/skills", status_code=status.HTTP_201_CREATED, response_model=SkillOut, tags=["Skills"])
async def create_skill(
    body: CreateSkillRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SkillOut:
    await _ensure_model_owned(db, user, body.model_id)
    now = _utcnow()
    skill = Skill(
        owner_user_id=user.id,
        name=body.name,
        description=body.description,
        system_prompt=body.system_prompt,
        examples=[e.model_dump() for e in body.examples],
        tool_allowlist=list(body.tool_allowlist),
        kb_connector_ids=list(body.kb_connector_ids),
        model_id=body.model_id,
        enabled=body.enabled,
        created_at=now,
        updated_at=now,
    )
    db.add(skill)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ApiError("CONFLICT", 409, "同名技能已存在") from exc
    await db.refresh(skill)
    return _skill_out(skill)


@router.patch("/skills/{id}", response_model=SkillOut, tags=["Skills"])
async def update_skill(
    id: uuid.UUID,
    body: UpdateSkillRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SkillOut:
    skill = await _get_skill(db, user, id)
    fields = body.model_dump(exclude_unset=True)
    if "model_id" in fields:
        await _ensure_model_owned(db, user, fields["model_id"])
    for key in _UPDATABLE_FIELDS:
        if key not in fields:
            continue
        value = fields[key]
        if key == "examples":
            value = [e if isinstance(e, dict) else dict(e) for e in (value or [])]
        elif key in ("tool_allowlist", "kb_connector_ids"):
            value = list(value or [])
        setattr(skill, key, value)
    if fields:
        skill.updated_at = _utcnow()
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise ApiError("CONFLICT", 409, "同名技能已存在") from exc
        await db.refresh(skill)
    return _skill_out(skill)


@router.delete("/skills/{id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Skills"])
async def delete_skill(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    skill = await _get_skill(db, user, id)
    await db.delete(skill)
    await db.commit()
