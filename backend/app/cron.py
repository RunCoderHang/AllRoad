"""5 字段 Cron 表达式解析与下次执行时间计算（分 时 日 月 周，周字段 0/7=周日）。"""

import datetime


class CronError(ValueError):
    """Cron 表达式非法或无法计算下次时间。"""


def _parse_field(field: str, lo: int, hi: int) -> set[int]:
    values: set[int] = set()
    for part in field.split(","):
        part = part.strip()
        if not part:
            raise CronError("Cron 字段为空")
        step = 1
        base = part
        if "/" in part:
            base, step_s = part.split("/", 1)
            if not step_s.isdigit() or int(step_s) <= 0:
                raise CronError(f"步长非法：{part}")
            step = int(step_s)
        if base == "*":
            start, end = lo, hi
        elif "-" in base:
            a, b = base.split("-", 1)
            if not (a.isdigit() and b.isdigit()):
                raise CronError(f"范围非法：{part}")
            start, end = int(a), int(b)
            if start > end or start < lo or end > hi:
                raise CronError(f"范围越界：{part}")
        else:
            if not base.isdigit():
                raise CronError(f"数值非法：{part}")
            start = int(base)
            if start < lo or start > hi:
                raise CronError(f"数值越界：{part}")
            end = hi if "/" in part else start
        values.update(range(start, end + 1, step))
    if not values:
        raise CronError("Cron 字段没有有效取值")
    return values


def parse_cron(expr: str) -> tuple[set[int], set[int], set[int], set[int], set[int]]:
    fields = (expr or "").split()
    if len(fields) != 5:
        raise CronError("Cron 表达式必须为 5 个字段（分 时 日 月 周），例如 0 9 * * 1-5")
    minute = _parse_field(fields[0], 0, 59)
    hour = _parse_field(fields[1], 0, 23)
    dom = _parse_field(fields[2], 1, 31)
    month = _parse_field(fields[3], 1, 12)
    dow_raw = _parse_field(fields[4], 0, 7)
    dow = {0 if d == 7 else d for d in dow_raw}
    return minute, hour, dom, month, dow


def next_cron_time(expr: str, after: datetime.datetime) -> datetime.datetime:
    """返回 after 之后（不含 after 当前分钟）的下一个匹配时间（保持 after 的时区）。"""
    minute, hour, dom, month, dow = parse_cron(expr)
    fields = expr.split()
    dom_star = fields[2] == "*"
    dow_star = fields[4] == "*"

    cur = (after + datetime.timedelta(minutes=1)).replace(second=0, microsecond=0)
    limit = cur + datetime.timedelta(days=366 * 2)
    while cur <= limit:
        if cur.month not in month:
            year = cur.year + (1 if cur.month == 12 else 0)
            month_next = 1 if cur.month == 12 else cur.month + 1
            cur = cur.replace(year=year, month=month_next, day=1, hour=0, minute=0)
            continue
        cron_dow = (cur.weekday() + 1) % 7  # Python: 周一=0；Cron: 周日=0
        if dom_star and dow_star:
            day_ok = True
        elif dom_star:
            day_ok = cron_dow in dow
        elif dow_star:
            day_ok = cur.day in dom
        else:
            day_ok = (cur.day in dom) or (cron_dow in dow)
        if not day_ok:
            cur = (cur + datetime.timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if cur.hour not in hour:
            cur = (cur + datetime.timedelta(hours=1)).replace(minute=0)
            continue
        if cur.minute not in minute:
            cur = cur + datetime.timedelta(minutes=1)
            continue
        return cur
    raise CronError("无法计算下次执行时间（请检查表达式，如 2 月 31 日永远不会到来）")
