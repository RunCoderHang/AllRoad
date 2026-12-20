"""Agents（智能体）CRUD + 收藏；单人自托管，全部归属当前用户。"""

import datetime
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import delete, exists, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..models import Agent, AgentSkill, Model, Skill, User, UserAgentFavorite
from ..schemas import AgentOut, CreateAgentRequest, UpdateAgentRequest

router = APIRouter(prefix="/v1")

_UPDATABLE_FIELDS = (
    "name",
    "icon",
    "description",
    "system_prompt",
    "tone",
    "opening",
    "examples",
    "tool_allowlist",
    "kb_connector_ids",
    "default_model_id",
    "params",
    "enabled",
)


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


async def _get_agent(db: AsyncSession, user: User, agent_id: uuid.UUID) -> Agent:
    agent = await db.scalar(
        select(Agent).where(Agent.id == agent_id, Agent.owner_user_id == user.id)
    )
    if agent is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "智能体不存在")
    return agent


async def _ensure_model_owned(db: AsyncSession, user: User, model_id: uuid.UUID | None) -> None:
    if model_id is None:
        return
    found = await db.scalar(
        select(Model.id).where(Model.id == model_id, Model.owner_user_id == user.id)
    )
    if found is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "模型不存在")


async def _ensure_skills_owned(db: AsyncSession, user: User, skill_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    unique_ids = list(dict.fromkeys(skill_ids))
    if not unique_ids:
        return []
    rows = await db.scalars(
        select(Skill.id).where(Skill.id.in_(unique_ids), Skill.owner_user_id == user.id)
    )
    owned = set(rows)
    if len(owned) != len(unique_ids):
        raise ApiError("RESOURCE_NOT_FOUND", 404, "技能不存在")
    return unique_ids


async def _skill_ids_for(db: AsyncSession, agent_id: uuid.UUID) -> list[uuid.UUID]:
    rows = await db.scalars(
        select(AgentSkill.skill_id).where(AgentSkill.agent_id == agent_id).order_by(AgentSkill.skill_id)
    )
    return list(rows)


async def _skill_ids_map(db: AsyncSession, agent_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[uuid.UUID]]:
    result: dict[uuid.UUID, list[uuid.UUID]] = {aid: [] for aid in agent_ids}
    if not agent_ids:
        return result
    rows = await db.execute(
        select(AgentSkill.agent_id, AgentSkill.skill_id)
        .where(AgentSkill.agent_id.in_(agent_ids))
        .order_by(AgentSkill.agent_id, AgentSkill.skill_id)
    )
    for agent_id, skill_id in rows:
        result.setdefault(agent_id, []).append(skill_id)
    return result


def _agent_out(agent: Agent, skill_ids: list[uuid.UUID]) -> AgentOut:
    return AgentOut(
        id=agent.id,
        name=agent.name,
        icon=agent.icon,
        description=agent.description,
        system_prompt=agent.system_prompt,
        tone=agent.tone,
        opening=agent.opening,
        examples=agent.examples or [],
        tool_allowlist=list(agent.tool_allowlist or []),
        kb_connector_ids=list(agent.kb_connector_ids or []),
        default_model_id=agent.default_model_id,
        params=agent.params or {},
        skill_ids=skill_ids,
        enabled=agent.enabled,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


@router.get("/agents", response_model=list[AgentOut], tags=["Agents"])
async def list_agents(
    scope: Literal["all", "mine"] = Query(default="all"),
    q: str | None = Query(default=None, max_length=200),
    favorite: bool | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AgentOut]:
    del scope  # 单人自托管：all 与 mine 等价
    stmt = select(Agent).where(Agent.owner_user_id == user.id)
    if q is not None and q.strip():
        keyword = q.strip()
        stmt = stmt.where(
            or_(
                Agent.name.icontains(keyword, autoescape=True),
                Agent.description.icontains(keyword, autoescape=True),
            )
        )
    if favorite is not None:
        fav_exists = exists(
            select(UserAgentFavorite.agent_id).where(
                UserAgentFavorite.user_id == user.id,
                UserAgentFavorite.agent_id == Agent.id,
            )
        )
        stmt = stmt.where(fav_exists if favorite else ~fav_exists)
    rows = list(await db.scalars(stmt.order_by(Agent.created_at.asc(), Agent.id.asc())))
    skill_map = await _skill_ids_map(db, [a.id for a in rows])
    return [_agent_out(a, skill_map.get(a.id, [])) for a in rows]


@router.post("/agents", status_code=status.HTTP_201_CREATED, response_model=AgentOut, tags=["Agents"])
async def create_agent(
    body: CreateAgentRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentOut:
    await _ensure_model_owned(db, user, body.default_model_id)
    skill_ids = await _ensure_skills_owned(db, user, list(body.skill_ids))
    now = _utcnow()
    agent = Agent(
        owner_user_id=user.id,
        name=body.name,
        icon=body.icon,
        description=body.description,
        system_prompt=body.system_prompt,
        tone=body.tone,
        opening=body.opening,
        examples=[e.model_dump() for e in body.examples],
        tool_allowlist=list(body.tool_allowlist),
        kb_connector_ids=list(body.kb_connector_ids),
        default_model_id=body.default_model_id,
        params=dict(body.params),
        enabled=body.enabled,
        created_at=now,
        updated_at=now,
    )
    db.add(agent)
    try:
        await db.flush()
        for skill_id in skill_ids:
            db.add(AgentSkill(agent_id=agent.id, skill_id=skill_id))
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ApiError("CONFLICT", 409, "同名智能体已存在") from exc
    await db.refresh(agent)
    return _agent_out(agent, skill_ids)


@router.get("/agents/{id}", response_model=AgentOut, tags=["Agents"])
async def get_agent(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentOut:
    agent = await _get_agent(db, user, id)
    return _agent_out(agent, await _skill_ids_for(db, agent.id))


@router.patch("/agents/{id}", response_model=AgentOut, tags=["Agents"])
async def update_agent(
    id: uuid.UUID,
    body: UpdateAgentRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AgentOut:
    agent = await _get_agent(db, user, id)
    fields = body.model_dump(exclude_unset=True)
    skill_ids_raw = fields.pop("skill_ids", None)

    if "default_model_id" in fields:
        await _ensure_model_owned(db, user, fields["default_model_id"])
    skill_ids: list[uuid.UUID] | None = None
    if skill_ids_raw is not None:
        skill_ids = await _ensure_skills_owned(db, user, list(skill_ids_raw))

    for key in _UPDATABLE_FIELDS:
        if key not in fields:
            continue
        value = fields[key]
        if key == "examples":
            value = [e if isinstance(e, dict) else dict(e) for e in (value or [])]
        elif key in ("tool_allowlist", "kb_connector_ids"):
            value = list(value or [])
        elif key == "params":
            value = dict(value or {})
        setattr(agent, key, value)

    changed = bool(fields) or skill_ids is not None
    if changed:
        agent.updated_at = _utcnow()
        if skill_ids is not None:
            await db.execute(delete(AgentSkill).where(AgentSkill.agent_id == agent.id))
            for skill_id in skill_ids:
                db.add(AgentSkill(agent_id=agent.id, skill_id=skill_id))
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise ApiError("CONFLICT", 409, "同名智能体已存在") from exc
        await db.refresh(agent)
    final_skill_ids = skill_ids if skill_ids is not None else await _skill_ids_for(db, agent.id)
    return _agent_out(agent, final_skill_ids)


@router.delete("/agents/{id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Agents"])
async def delete_agent(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    agent = await _get_agent(db, user, id)
    await db.delete(agent)
    await db.commit()


@router.post("/agents/{id}/favorite", status_code=status.HTTP_204_NO_CONTENT, tags=["Agents"])
async def favorite_agent(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    agent = await _get_agent(db, user, id)
    stmt = (
        pg_insert(UserAgentFavorite)
        .values(user_id=user.id, agent_id=agent.id)
        .on_conflict_do_nothing(index_elements=["user_id", "agent_id"])
    )
    await db.execute(stmt)
    await db.commit()


@router.delete("/agents/{id}/favorite", status_code=status.HTTP_204_NO_CONTENT, tags=["Agents"])
async def unfavorite_agent(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    agent = await _get_agent(db, user, id)
    await db.execute(
        delete(UserAgentFavorite).where(
            UserAgentFavorite.user_id == user.id,
            UserAgentFavorite.agent_id == agent.id,
        )
    )
    await db.commit()
