"""Tasks（长任务）创建 / 列表 / 详情 / 取消。

创建后创建独立会话并在后台执行模型生成（run_agent_turn），进度与结果回写到 tasks 表；
取消任务会同时写入会话取消标记以中断进行中的流式生成。
"""

import datetime
import logging
import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response, status
from sqlalchemy import select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent.runner import cancel_key, run_agent_turn
from ..db import SessionLocal
from ..deps import get_current_user, get_db, set_rls_user
from ..errors import ApiError
from ..events import append_event, make_envelope, mark_delivered, publish_event
from ..models import Conversation, Message, Model, Task, User
from ..pagination import decode_cursor, encode_cursor
from ..redis_client import get_redis
from ..schemas import MessageOut, TaskCreateRequest, TaskOut

router = APIRouter(prefix="/v1")
logger = logging.getLogger("allroad")


def _publish_progress(task: Task) -> dict:
    return make_envelope(
        event_id=None,
        seq=0,
        user_id=task.user_id,
        type="task.progress",
        payload={"task_id": str(task.id), "percent": task.progress, "status": task.status},
    )


async def _execute_task(task_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """后台执行长任务：新建会话内跑一轮模型生成并回写任务状态。"""
    conv_id: uuid.UUID | None = None
    async with SessionLocal() as db:
        await set_rls_user(db, user_id)
        task = await db.get(Task, task_id)
        if task is None or task.status == "canceled":
            return
        conv_id = task.conversation_id
        task.status = "running"
        task.progress = 5
        task.updated_at = _utcnow()
        await db.commit()
        await publish_event(user_id, _publish_progress(task))

    if conv_id is None:
        return
    error_note: str | None = None
    try:
        await run_agent_turn(user_id=user_id, conversation_id=conv_id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("task execution failed: task=%s", task_id)
        error_note = f"执行异常：{type(exc).__name__}"

    async with SessionLocal() as db:
        await set_rls_user(db, user_id)
        task = await db.get(Task, task_id)
        if task is None:
            return
        task.updated_at = _utcnow()
        if task.status == "canceled":
            task.result = {"conversation_id": str(conv_id), "note": "任务已取消，已生成的部分回复保留在会话中"}
        else:
            last_assistant = await db.scalar(
                select(Message)
                .where(
                    Message.conversation_id == conv_id,
                    Message.user_id == user_id,
                    Message.role == "assistant",
                )
                .order_by(Message.seq.desc())
                .limit(1)
            )
            if last_assistant is not None and (last_assistant.content or "").strip():
                task.status = "succeeded"
                task.progress = 100
                task.result = {
                    "conversation_id": str(conv_id),
                    "preview": last_assistant.content[:200],
                    "reply_message_id": str(last_assistant.id),
                }
            else:
                task.status = "failed"
                task.progress = 100
                task.result = {
                    "conversation_id": str(conv_id),
                    "error": error_note or "模型未返回有效回复（请检查模型绑定或额度）",
                }
        await db.commit()
        await publish_event(user_id, _publish_progress(task))


@router.post("/tasks", status_code=status.HTTP_201_CREATED, response_model=TaskOut, tags=["Tasks"])
async def create_task(
    body: TaskCreateRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Task:
    if body.model_id is not None:
        m = await db.scalar(select(Model).where(Model.id == body.model_id, Model.owner_user_id == user.id))
        if m is None:
            raise ApiError("RESOURCE_NOT_FOUND", 404, "模型不存在")
    if body.agent_id is not None:
        found = await db.scalar(
            text("SELECT id FROM agents WHERE id = :id AND owner_user_id = :uid"),
            {"id": body.agent_id, "uid": user.id},
        )
        if found is None:
            raise ApiError("RESOURCE_NOT_FOUND", 404, "智能体不存在")

    clean_prompt = body.prompt.strip()
    derived = " ".join(clean_prompt.split())[:24] or "后台任务"
    conv = Conversation(
        user_id=user.id,
        title=f"任务：{body.title.strip()}" if body.title and body.title.strip() else derived,
        agent_id=body.agent_id,
        model_id=body.model_id,
    )
    db.add(conv)
    await db.flush()
    msg_meta = {"model_id": str(body.model_id)} if body.model_id is not None else {}
    msg = Message(
        conversation_id=conv.id,
        user_id=user.id,
        role="user",
        content=clean_prompt,
        msg_metadata=msg_meta,
        seq=1,
    )
    db.add(msg)
    task = Task(
        user_id=user.id,
        conversation_id=conv.id,
        status="queued",
        progress=0,
        result={"prompt": clean_prompt[:200]},
    )
    db.add(task)
    await db.flush()
    envelope = await append_event(
        db,
        user.id,
        "message.created",
        {
            "conversation_id": str(conv.id),
            "message": MessageOut(
                id=msg.id,
                conversation_id=conv.id,
                role="user",
                content=msg.content,
                metadata=msg_meta,
                seq=1,
                created_at=msg.created_at or _utcnow(),
            ).model_dump(mode="json"),
        },
    )
    await db.commit()
    await db.refresh(task)
    if await publish_event(user.id, envelope):
        await mark_delivered(db, envelope["id"])
    try:
        await get_redis().delete(cancel_key(conv.id))
    except Exception:  # noqa: BLE001
        pass
    background_tasks.add_task(_execute_task, task.id, user.id)
    return task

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
    if task.conversation_id is not None:
        try:
            await get_redis().set(cancel_key(task.conversation_id), "1", ex=120)
        except Exception:  # noqa: BLE001
            logger.exception("set task cancel flag failed")
    await publish_event(user.id, _publish_progress(task))
    return task
