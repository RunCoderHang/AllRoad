"""定时任务调度：调度时间计算、到期扫描与后台执行（独立会话调用指定智能体）。"""

import asyncio
import datetime
import logging
import uuid
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .agent.runner import run_agent_turn
from .cron import CronError, next_cron_time
from .db import SessionLocal
from .deps import set_rls_user
from .events import append_event, mark_delivered, publish_event
from .models import Conversation, Message, ScheduledTask, TaskRun, User
from .redis_client import get_redis
from .schemas import MessageOut

logger = logging.getLogger("allroad")

_RUNNING_TASKS: set[asyncio.Task[Any]] = set()


def validate_timezone(tz_name: str) -> str:
    name = (tz_name or "").strip() or "Asia/Shanghai"
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"未知时区：{name}（示例：Asia/Shanghai、UTC、America/New_York）") from exc
    return name


def parse_time_of_day(value: str | None) -> tuple[int, int]:
    raw = (value or "").strip()
    parts = raw.split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise ValueError("时间格式应为 HH:MM，例如 09:00")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("时间超出范围（00:00 ~ 23:59）")
    return hour, minute


def compute_next_run(
    *,
    schedule_kind: str,
    interval_minutes: int | None = None,
    time_of_day: str | None = None,
    weekdays: list[int] | None = None,
    cron_expr: str | None = None,
    timezone: str = "Asia/Shanghai",
    after: datetime.datetime | None = None,
) -> datetime.datetime:
    """计算下一次运行时间（UTC）。非法配置抛 ValueError。"""
    tz_name = validate_timezone(timezone)
    tz = ZoneInfo(tz_name)
    now = after or datetime.datetime.now(datetime.UTC)

    if schedule_kind == "interval":
        minutes = int(interval_minutes or 0)
        if minutes < 5:
            raise ValueError("间隔至少 5 分钟")
        if minutes > 7 * 24 * 60:
            raise ValueError("间隔最多 7 天（10080 分钟）")
        return now + datetime.timedelta(minutes=minutes)

    if schedule_kind == "daily":
        hour, minute = parse_time_of_day(time_of_day or "09:00")
        local = now.astimezone(tz)
        candidate = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= local:
            candidate = candidate + datetime.timedelta(days=1)
        return candidate.astimezone(datetime.UTC)

    if schedule_kind == "weekly":
        hour, minute = parse_time_of_day(time_of_day or "09:00")
        days = sorted({int(d) for d in (weekdays or []) if 1 <= int(d) <= 7})
        if not days:
            raise ValueError("每周任务至少选择一天（1=周一 … 7=周日）")
        local = now.astimezone(tz)
        for offset in range(0, 8):
            cand_date = (local + datetime.timedelta(days=offset)).date()
            if cand_date.isoweekday() not in days:
                continue
            candidate = datetime.datetime.combine(cand_date, datetime.time(hour, minute), tzinfo=tz)
            if candidate > local:
                return candidate.astimezone(datetime.UTC)
        raise ValueError("无法计算下次运行时间")

    if schedule_kind == "cron":
        try:
            nxt = next_cron_time(cron_expr or "", now.astimezone(tz))
        except CronError as exc:
            raise ValueError(str(exc)) from exc
        return nxt.astimezone(datetime.UTC)

    raise ValueError(f"不支持的调度类型：{schedule_kind}")


def spawn_run(run_id: uuid.UUID, task_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    t = asyncio.create_task(execute_run(run_id, task_id, user_id, conversation_id))
    _RUNNING_TASKS.add(t)
    t.add_done_callback(_RUNNING_TASKS.discard)


async def start_task_run(db: AsyncSession, user_id: uuid.UUID, task: ScheduledTask) -> TaskRun:
    """为一次任务执行创建独立会话、写入用户提示词消息与 TaskRun 记录。"""
    now = datetime.datetime.now(datetime.UTC)
    title = f"任务：{task.name}"[:80]
    conv = Conversation(
        user_id=user_id,
        title=title,
        agent_id=task.agent_id,
        model_id=task.model_id,
    )
    db.add(conv)
    await db.flush()
    msg_meta: dict[str, Any] = {"model_id": str(task.model_id)} if task.model_id is not None else {}
    msg = Message(
        conversation_id=conv.id,
        user_id=user_id,
        role="user",
        content=task.prompt,
        msg_metadata=msg_meta,
        seq=1,
    )
    db.add(msg)
    run = TaskRun(task_id=task.id, user_id=user_id, conversation_id=conv.id, status="running", started_at=now)
    db.add(run)
    await db.flush()
    envelope = await append_event(
        db,
        user_id,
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
                created_at=msg.created_at or now,
            ).model_dump(mode="json"),
        },
    )
    await db.commit()
    await db.refresh(run)
    if await publish_event(user_id, envelope):
        await mark_delivered(db, envelope["id"])
    return run


async def execute_run(run_id: uuid.UUID, task_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    """后台执行一次任务：调用智能体生成并回写 TaskRun 与任务最近状态。"""
    error_note: str | None = None
    try:
        await run_agent_turn(user_id=user_id, conversation_id=conversation_id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("scheduled task run failed: run=%s", run_id)
        error_note = f"执行异常：{type(exc).__name__}"

    async with SessionLocal() as db:
        await set_rls_user(db, user_id)
        run = await db.get(TaskRun, run_id)
        task = await db.get(ScheduledTask, task_id)
        if run is None:
            return
        now = datetime.datetime.now(datetime.UTC)
        last_assistant = await db.scalar(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
                Message.role == "assistant",
            )
            .order_by(Message.seq.desc())
            .limit(1)
        )
        if last_assistant is not None and (last_assistant.content or "").strip():
            run.status = "succeeded"
            run.result = {
                "conversation_id": str(conversation_id),
                "preview": last_assistant.content[:200],
                "reply_message_id": str(last_assistant.id),
            }
            run.error = None
        else:
            run.status = "failed"
            run.error = error_note or "模型未返回有效回复（请检查模型绑定或额度）"
            run.result = {"conversation_id": str(conversation_id)}
        run.finished_at = now
        if task is not None:
            task.last_run_at = now
            task.last_status = run.status
            task.last_error = run.error
            task.updated_at = now
        await db.commit()


async def run_due_tasks() -> int:
    """扫描并触发所有到期任务，返回本次触发数量。"""
    now = datetime.datetime.now(datetime.UTC)
    triggered = 0
    async with SessionLocal() as db:
        user_ids = list(await db.scalars(select(User.id).where(User.status == "active")))
    for uid in user_ids:
        async with SessionLocal() as db:
            await set_rls_user(db, uid)
            due = list(
                await db.scalars(
                    select(ScheduledTask)
                    .where(
                        ScheduledTask.user_id == uid,
                        ScheduledTask.enabled.is_(True),
                        ScheduledTask.next_run_at.is_not(None),
                        ScheduledTask.next_run_at <= now,
                    )
                    .order_by(ScheduledTask.next_run_at.asc())
                    .limit(20)
                )
            )
            for task in due:
                lock_key = f"allroad:sched:run:{task.id}"
                try:
                    got = await get_redis().set(lock_key, "1", nx=True, ex=600)
                except Exception:  # noqa: BLE001
                    got = True
                if not got:
                    continue
                try:
                    run = await start_task_run(db, uid, task)
                    base = max(now, task.next_run_at or now)
                    task.next_run_at = compute_next_run(
                        schedule_kind=str(task.schedule_kind),
                        interval_minutes=task.interval_minutes,
                        time_of_day=task.time_of_day,
                        weekdays=list(task.weekdays or []),
                        cron_expr=task.cron_expr,
                        timezone=str(task.timezone),
                        after=base,
                    )
                    task.last_run_at = now
                    task.last_status = "running"
                    task.last_error = None
                    task.updated_at = now
                    await db.commit()
                    if run.conversation_id is not None:
                        spawn_run(run.id, task.id, uid, run.conversation_id)
                    triggered += 1
                except Exception:  # noqa: BLE001
                    logger.exception("trigger scheduled task failed: task=%s", task.id)
                    await db.rollback()
    return triggered


async def scheduler_loop(stop: asyncio.Event) -> None:
    logger.info("scheduler loop started")
    while not stop.is_set():
        try:
            await run_due_tasks()
        except Exception:  # noqa: BLE001
            logger.exception("scheduler tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=20.0)
        except TimeoutError:
            pass
    logger.info("scheduler loop stopped")
