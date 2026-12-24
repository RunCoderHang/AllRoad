import datetime
import uuid
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.cron import CronError, next_cron_time, parse_cron
from app.scheduler import compute_next_run, parse_time_of_day, validate_timezone
from app.schemas import ScheduledTaskCreate, ScheduledTaskOut


def test_parse_cron_and_validation() -> None:
    minute, hour, dom, month, dow = parse_cron("*/15 9-17 * * 1-5")
    assert minute == {0, 15, 30, 45}
    assert hour == set(range(9, 18))
    assert dow == {1, 2, 3, 4, 5}
    with pytest.raises(CronError):
        parse_cron("* * *")
    with pytest.raises(CronError):
        parse_cron("61 * * * *")
    with pytest.raises(CronError):
        parse_cron("* * * * abc")


def test_next_cron_time_daily_weekday_and_step() -> None:
    tz = ZoneInfo("Asia/Shanghai")
    base = datetime.datetime(2026, 12, 24, 10, 30, tzinfo=tz)  # 周四
    nxt = next_cron_time("0 9 * * *", base)
    assert nxt == datetime.datetime(2026, 12, 25, 9, 0, tzinfo=tz)

    # 工作日 9 点：周五之后跳到下周一
    fri = datetime.datetime(2026, 12, 25, 10, 0, tzinfo=tz)
    nxt2 = next_cron_time("0 9 * * 1-5", fri)
    assert nxt2 == datetime.datetime(2026, 12, 28, 9, 0, tzinfo=tz)

    # 每 15 分钟
    nxt3 = next_cron_time("*/15 * * * *", base)
    assert nxt3 == datetime.datetime(2026, 12, 24, 10, 45, tzinfo=tz)


def test_next_cron_time_impossible_date_raises() -> None:
    tz = ZoneInfo("UTC")
    with pytest.raises(CronError):
        next_cron_time("0 0 31 2 *", datetime.datetime(2026, 1, 1, tzinfo=tz))


def test_compute_next_run_kinds() -> None:
    now = datetime.datetime(2026, 12, 24, 2, 0, tzinfo=datetime.UTC)  # 北京时间 10:00
    nxt_interval = compute_next_run(schedule_kind="interval", interval_minutes=30, after=now)
    assert nxt_interval == now + datetime.timedelta(minutes=30)

    # 每天 09:00（上海）→ 次日 01:00 UTC
    nxt_daily = compute_next_run(schedule_kind="daily", time_of_day="09:00", timezone="Asia/Shanghai", after=now)
    assert nxt_daily == datetime.datetime(2026, 12, 25, 1, 0, tzinfo=datetime.UTC)

    # 每周一、三 09:00：2026-12-24 为周四 → 下周一 12-28
    nxt_weekly = compute_next_run(
        schedule_kind="weekly", time_of_day="09:00", weekdays=[1, 3], timezone="Asia/Shanghai", after=now
    )
    assert nxt_weekly == datetime.datetime(2026, 12, 28, 1, 0, tzinfo=datetime.UTC)

    nxt_cron = compute_next_run(
        schedule_kind="cron", cron_expr="0 9 * * *", timezone="Asia/Shanghai", after=now
    )
    assert nxt_cron == datetime.datetime(2026, 12, 25, 1, 0, tzinfo=datetime.UTC)


def test_compute_next_run_invalid_inputs() -> None:
    with pytest.raises(ValueError):
        compute_next_run(schedule_kind="interval", interval_minutes=1)
    with pytest.raises(ValueError):
        compute_next_run(schedule_kind="weekly", weekdays=[], time_of_day="09:00")
    with pytest.raises(ValueError):
        compute_next_run(schedule_kind="cron", cron_expr="bad cron")
    with pytest.raises(ValueError):
        validate_timezone("Mars/Olympus")
    assert parse_time_of_day("09:05") == (9, 5)
    with pytest.raises(ValueError):
        parse_time_of_day("25:00")


def test_scheduled_task_schemas() -> None:
    t = ScheduledTaskCreate(name=" 早报 ", prompt="总结今天新闻", schedule_kind="daily", time_of_day="08:30")
    assert t.name == "早报" and t.time_of_day == "08:30"
    with pytest.raises(ValidationError):
        ScheduledTaskCreate(name="x", prompt="  ", schedule_kind="daily")
    with pytest.raises(ValidationError):
        ScheduledTaskCreate(name="x", prompt="p", schedule_kind="interval")
    with pytest.raises(ValidationError):
        ScheduledTaskCreate(name="x", prompt="p", schedule_kind="weekly", weekdays=[])
    with pytest.raises(ValidationError):
        ScheduledTaskCreate(name="x", prompt="p", schedule_kind="cron", cron_expr="")

    tid = uuid.uuid4()
    out = ScheduledTaskOut(
        id=tid,
        name="早报",
        prompt="p",
        schedule_kind="cron",
        cron_expr="0 9 * * *",
        timezone="Asia/Shanghai",
        enabled=True,
        created_at="2026-12-24T00:00:00Z",
        updated_at="2026-12-24T00:00:00Z",
    )
    assert out.next_run_at is None and out.weekdays == []
