"""Tasks（长任务）列表 / 详情 / 取消；任务由内部流程创建，本模块提供查询与取消入口。"""

import datetime
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..events import make_envelope, publish_event
from ..models import Task, User
from ..pagination import decode_cursor, encode_cursor
from ..schemas import TaskOut

router = APIRouter(prefix="/v1")

_TASK_STATUS = Literal["queued", "running", "succeeded", "failed", "canceled"]
_CANCELABLE = ("queued", "running")


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


async def _get_task(db: AsyncSession, user: User, task_id: uuid.UUID) -> Task:
    task = await db.scalar(select(Task).where(Task.id == task_id, Task.user_id == user.id))
    if task is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "任务不存在")
    return task


@router.get("/tasks", response_model=list[TaskOut], tags=["Tasks"])
async def list_tasks(
    response: Response,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    status_filter: _TASK_STATUS | None = Query(default=None, alias="status"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Task]:
    stmt = select(Task).where(Task.user_id == user.id)
    if status_filter is not None:
        stmt = stmt.where(Task.status == status_filter)
    if cursor is not None:
        k, i = decode_cursor(cursor)
        stmt = stmt.where(tuple_(Task.created_at, Task.id) < (k, i))
    stmt = stmt.order_by(Task.created_at.desc(), Task.id.desc()).limit(limit + 1)

    rows = list(await db.scalars(stmt))
    has_more = len(rows) > limit
    rows = rows[:limit]
    if has_more and rows:
        response.headers["X-Next-Cursor"] = encode_cursor(rows[-1].created_at, rows[-1].id)
    return rows


@router.get("/tasks/{id}", response_model=TaskOut, tags=["Tasks"])
async def get_task(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Task:
    return await _get_task(db, user, id)


@router.post("/tasks/{id}/cancel", status_code=status.HTTP_202_ACCEPTED, response_model=TaskOut, tags=["Tasks"])
async def cancel_task(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Task:
    task = await _get_task(db, user, id)
    if task.status not in _CANCELABLE:
        raise ApiError("CANCEL_NOT_ALLOWED", 409, "当前状态不可取消")
    task.status = "canceled"
    task.updated_at = _utcnow()
    await db.commit()
    await db.refresh(task)
    await publish_event(
        user.id,
        make_envelope(
            event_id=None,
            seq=0,
            user_id=user.id,
            type="task.progress",
            payload={"task_id": str(task.id), "percent": task.progress, "status": task.status},
        ),
    )
    return task
