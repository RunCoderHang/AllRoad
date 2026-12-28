"""长期记忆管理：列表/搜索、增删改与从会话抽取。"""

import datetime
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..memory_service import extract_from_conversation, extract_terms, score_memory
from ..models import Memory, User
from ..schemas import MemoryCreate, MemoryExtractOut, MemoryExtractRequest, MemoryOut, MemoryUpdate

router = APIRouter(prefix="/v1", tags=["Memories"])


async def _get_owned(db: AsyncSession, user: User, memory_id: uuid.UUID) -> Memory:
    mem = await db.scalar(select(Memory).where(Memory.id == memory_id, Memory.user_id == user.id))
    if mem is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "记忆不存在")
    return mem


@router.get("/memories", response_model=list[MemoryOut], tags=["Memories"])
async def list_memories(
    q: str | None = Query(default=None, max_length=200),
    kind: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Memory]:
    stmt = select(Memory).where(Memory.user_id == user.id)
    if kind:
        stmt = stmt.where(Memory.kind == kind)
    rows = list(await db.scalars(stmt.order_by(Memory.updated_at.desc()).limit(400)))
    if q and q.strip():
        terms = extract_terms(q)
        scored = [(score_memory(m.content, terms), idx, m) for idx, m in enumerate(rows)]
        hits = [x for x in scored if x[0] > 0]
        hits.sort(key=lambda x: (x[0], -x[1]), reverse=True)
        return [x[2] for x in hits]
    return rows


@router.post("/memories", status_code=status.HTTP_201_CREATED, response_model=MemoryOut, tags=["Memories"])
async def create_memory(
    body: MemoryCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Memory:
    dup = await db.scalar(
        select(Memory).where(Memory.user_id == user.id, Memory.content == body.content)
    )
    if dup is not None:
        raise ApiError("CONFLICT", 409, "已存在相同内容的记忆")
    mem = Memory(user_id=user.id, kind=body.kind, content=body.content)
    db.add(mem)
    await db.commit()
    await db.refresh(mem)
    return mem


@router.patch("/memories/{id}", response_model=MemoryOut, tags=["Memories"])
async def update_memory(
    id: uuid.UUID,
    body: MemoryUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Memory:
    mem = await _get_owned(db, user, id)
    data = body.model_dump(exclude_unset=True)
    if "content" in data and data["content"] is not None:
        content = " ".join(str(data["content"]).split()).strip()
        if not content:
            raise ApiError("VALIDATION_ERROR", 422, "记忆内容不能为空")
        mem.content = content[:300]
    if "kind" in data and data["kind"] is not None:
        mem.kind = data["kind"]
    mem.updated_at = datetime.datetime.now(datetime.UTC)
    await db.commit()
    await db.refresh(mem)
    return mem


@router.delete("/memories/{id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Memories"])
async def delete_memory(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    mem = await _get_owned(db, user, id)
    await db.delete(mem)
    await db.commit()


@router.post("/memories/extract", response_model=MemoryExtractOut, tags=["Memories"])
async def extract_memories(
    body: MemoryExtractRequest,
    user: User = Depends(get_current_user),
) -> MemoryExtractOut:
    """手动从指定会话最近若干条消息中抽取长期记忆。"""
    created = await extract_from_conversation(user.id, body.conversation_id, last_n=body.last_n)
    return MemoryExtractOut(count=len(created), items=[MemoryOut.model_validate(m) for m in created])
