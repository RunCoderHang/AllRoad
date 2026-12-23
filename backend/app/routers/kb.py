"""知识库连接器（M6）：CRUD、连通性测试/检索查询、检索历史。"""

import datetime
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..crypto import encrypt_secret
from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..kb_service import retrieve_from_connector
from ..models import KnowledgeConnector, KnowledgeRetrieval, User
from ..schemas import (
    KBChunkOut,
    KBConnectorCreate,
    KBConnectorOut,
    KBConnectorPatch,
    KBQueryOut,
    KBQueryRequest,
    KBRetrievalHistoryOut,
)

router = APIRouter(prefix="/v1/kb", tags=["KnowledgeBase"])


async def _get_owned(db: AsyncSession, user: User, connector_id: uuid.UUID) -> KnowledgeConnector:
    conn = await db.scalar(
        select(KnowledgeConnector).where(
            KnowledgeConnector.id == connector_id,
            KnowledgeConnector.owner_user_id == user.id,
        )
    )
    if conn is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "知识库连接器不存在")
    return conn


@router.get("/connectors", response_model=list[KBConnectorOut])
async def list_connectors(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[KnowledgeConnector]:
    rows = await db.scalars(
        select(KnowledgeConnector)
        .where(KnowledgeConnector.owner_user_id == user.id)
        .order_by(KnowledgeConnector.created_at.desc())
    )
    return list(rows)


@router.post("/connectors", status_code=status.HTTP_201_CREATED, response_model=KBConnectorOut)
async def create_connector(
    body: KBConnectorCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> KnowledgeConnector:
    conn = KnowledgeConnector(
        owner_user_id=user.id,
        name=body.name,
        type=body.type,
        endpoint=body.endpoint,
        credentials_enc=encrypt_secret(body.api_key.strip()) if body.api_key and body.api_key.strip() else None,
        config=body.config,
        enabled=body.enabled,
    )
    db.add(conn)
    await db.commit()
    await db.refresh(conn)
    return conn


@router.patch("/connectors/{id}", response_model=KBConnectorOut)
async def patch_connector(
    id: uuid.UUID,
    body: KBConnectorPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> KnowledgeConnector:
    conn = await _get_owned(db, user, id)
    data = body.model_dump(exclude_unset=True)
    if "api_key" in data:
        raw_key = data.pop("api_key")
        if raw_key and str(raw_key).strip():
            conn.credentials_enc = encrypt_secret(str(raw_key).strip())
    for field, value in data.items():
        if value is not None:
            setattr(conn, field, value)
    conn.updated_at = datetime.datetime.now(datetime.UTC)
    await db.commit()
    await db.refresh(conn)
    return conn


@router.delete("/connectors/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connector(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    conn = await _get_owned(db, user, id)
    await db.execute(delete(KnowledgeConnector).where(KnowledgeConnector.id == conn.id))
    await db.commit()


@router.post("/connectors/{id}/query", response_model=KBQueryOut)
async def query_connector(
    id: uuid.UUID,
    body: KBQueryRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> KBQueryOut:
    conn = await _get_owned(db, user, id)
    chunks = await retrieve_from_connector(
        db, conn, user_id=user.id, query=body.query.strip(), top_k=body.top_k
    )
    return KBQueryOut(
        connector_id=conn.id,
        chunks=[KBChunkOut(**c) for c in chunks],
        count=len(chunks),
    )


@router.get("/retrievals", response_model=list[KBRetrievalHistoryOut])
async def recent_retrievals(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[KnowledgeRetrieval]:
    rows = await db.scalars(
        select(KnowledgeRetrieval)
        .where(KnowledgeRetrieval.user_id == user.id)
        .order_by(KnowledgeRetrieval.created_at.desc())
        .limit(20)
    )
    return list(rows)
