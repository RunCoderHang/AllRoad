"""定时任务（Scheduled Tasks）：CRUD、立即运行、运行历史；到期任务由后台调度循环触发。"""

import datetime
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..models import Model, ScheduledTask, TaskRun, User
from ..scheduler import compute_next_run, spawn_run, start_task_run
from ..schemas import ScheduledTaskCreate, ScheduledTaskOut, ScheduledTaskPatch, TaskRunOut

router = APIRouter(prefix="/v1", tags=["Tasks"])


async def _get_owned(db: AsyncSession, user: User, task_id: uuid.UUID) -> ScheduledTask:
    task = await db.scalar(
        select(ScheduledTask).where(ScheduledTask.id == task_id, ScheduledTask.user_id == user.id)
    )
    if task is None:
        raise ApiError("RESOURCE_NOT_FOUND", 404, "任务不存在")
    return task


async def _validate_refs(
    db: AsyncSession, user: User, agent_id: uuid.UUID | None, model_id: uuid.UUID | None
) -> None:
    if model_id is not None:
        m = await db.scalar(select(Model).where(Model.id == model_id, Model.owner_user_id == user.id))
        if m is None:
            raise ApiError("RESOURCE_NOT_FOUND", 404, "模型不存在")
    if agent_id is not None:
        found = await db.scalar(
            text("SELECT id FROM agents WHERE id = :id AND owner_user_id = :uid"),
            {"id": agent_id, "uid": user.id},
        )
        if found is None:
            raise ApiError("RESOURCE_NOT_FOUND", 404, "智能体不存在")


def _next_run_for(task: ScheduledTask) -> datetime.datetime | None:
    if not task.enabled:
        return None
    try:
        return compute_next_run(
            schedule_kind=str(task.schedule_kind),
            interval_minutes=task.interval_minutes,
            time_of_day=task.time_of_day,
            weekdays=list(task.weekdays or []),
            cron_expr=task.cron_expr,
            timezone=str(task.timezone or "Asia/Shanghai"),
        )
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", 422, str(exc)) from exc


@router.get("/tasks", response_model=list[ScheduledTaskOut], tags=["Tasks"])
async def list_tasks(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ScheduledTask]:
    rows = await db.scalars(
        select(ScheduledTask)
        .where(ScheduledTask.user_id == user.id)
        .order_by(ScheduledTask.created_at.desc())
        .limit(200)
    )
    return list(rows)


@router.post(
    "/tasks", status_code=status.HTTP_201_CREATED, response_model=ScheduledTaskOut, tags=["Tasks"]
)
async def create_task(
    body: ScheduledTaskCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScheduledTask:
    await _validate_refs(db, user, body.agent_id, body.model_id)
    kind = body.schedule_kind
    task = ScheduledTask(
        user_id=user.id,
        name=body.name,
        prompt=body.prompt,
        agent_id=body.agent_id,
        model_id=body.model_id,
        schedule_kind=kind,
        interval_minutes=body.interval_minutes if kind == "interval" else None,
        time_of_day=body.time_of_day if kind in ("daily", "weekly") else None,
        weekdays=sorted({int(d) for d in body.weekdays}) if kind == "weekly" else [],
        cron_expr=(body.cron_expr or "").strip() if kind == "cron" else None,
        timezone=body.timezone.strip() or "Asia/Shanghai",
        enabled=body.enabled,
    )
    task.next_run_at = _next_run_for(task)
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task


@router.patch("/tasks/{id}", response_model=ScheduledTaskOut, tags=["Tasks"])
async def patch_task(
    id: uuid.UUID,
    body: ScheduledTaskPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScheduledTask:
    task = await _get_owned(db, user, id)
    data = body.model_dump(exclude_unset=True)
    if "agent_id" in data:
        await _validate_refs(db, user, data["agent_id"], None)
        task.agent_id = data["agent_id"]
    if "model_id" in data:
        await _validate_refs(db, user, None, data["model_id"])
        task.model_id = data["model_id"]
    for field in (
        "name",
        "prompt",
        "schedule_kind",
        "interval_minutes",
        "time_of_day",
        "cron_expr",
        "timezone",
        "enabled",
    ):
        if field in data and data[field] is not None:
            value = data[field]
            if field == "name":
                value = str(value).strip()
                if not value:
                    raise ApiError("VALIDATION_ERROR", 422, "任务名称不能为空")
            if field == "cron_expr":
                value = str(value).strip()
            if field == "timezone":
                value = str(value).strip() or "Asia/Shanghai"
            setattr(task, field, value)
    if "weekdays" in data and data["weekdays"] is not None:
        task.weekdays = sorted({int(d) for d in data["weekdays"]})
    # 调度类型切换时清理无关字段，避免残留旧规则
    if task.schedule_kind == "interval":
        task.time_of_day = None
        task.weekdays = []
        task.cron_expr = None
    elif task.schedule_kind in ("daily", "weekly"):
        task.interval_minutes = None
        task.cron_expr = None
        if not task.time_of_day:
            task.time_of_day = "09:00"
        if task.schedule_kind == "daily":
            task.weekdays = []
    elif task.schedule_kind == "cron":
        task.interval_minutes = None
        task.time_of_day = None
        task.weekdays = []
    task.next_run_at = _next_run_for(task)
    task.updated_at = datetime.datetime.now(datetime.UTC)
    await db.commit()
    await db.refresh(task)
    return task


@router.delete("/tasks/{id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Tasks"])
async def delete_task(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    task = await _get_owned(db, user, id)
    await db.delete(task)
    await db.commit()


@router.post(
    "/tasks/{id}/run", status_code=status.HTTP_202_ACCEPTED, response_model=TaskRunOut, tags=["Tasks"]
)
async def run_task_now(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TaskRun:
    """立即运行一次（不影响下次定时时间）。"""
    task = await _get_owned(db, user, id)
    run = await start_task_run(db, user.id, task)
    now = datetime.datetime.now(datetime.UTC)
    task.last_run_at = now
    task.last_status = "running"
    task.last_error = None
    task.updated_at = now
    await db.commit()
    if run.conversation_id is not None:
        spawn_run(run.id, task.id, user.id, run.conversation_id)
    await db.refresh(run)
    return run


@router.get("/tasks/{id}/runs", response_model=list[TaskRunOut], tags=["Tasks"])
async def list_task_runs(
    id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TaskRun]:
    task = await _get_owned(db, user, id)
    rows = await db.scalars(
        select(TaskRun)
        .where(TaskRun.task_id == task.id, TaskRun.user_id == user.id)
        .order_by(TaskRun.started_at.desc())
        .limit(20)
    )
    return list(rows)
