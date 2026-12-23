"""Usage（个人用量与成本）查询：按天/模型聚合当前用户 usage_records。"""

import datetime
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent.runner import compute_budget_status
from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..models import ModelAttempt, UsageRecord, User
from ..schemas import ModelAttemptStatOut, UsageResponse, UsageSummaryOut

router = APIRouter(prefix="/v1")


@router.get("/usage", response_model=UsageResponse, tags=["Usage"])
async def get_usage(
    date_from: datetime.date | None = Query(default=None),
    date_to: datetime.date | None = Query(default=None),
    user_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UsageResponse:
    if user_id is not None and user_id != user.id:
        raise ApiError("FORBIDDEN", 403, "无权访问其他用户数据")
    if date_from is not None and date_to is not None and date_from > date_to:
        raise ApiError("VALIDATION_ERROR", 422, "date_from 不能晚于 date_to")

    conditions = [UsageRecord.user_id == user.id]
    if date_from is not None:
        start = datetime.datetime.combine(date_from, datetime.time.min, tzinfo=datetime.UTC)
        conditions.append(UsageRecord.created_at >= start)
    if date_to is not None:
        end = datetime.datetime.combine(
            date_to + datetime.timedelta(days=1), datetime.time.min, tzinfo=datetime.UTC
        )
        conditions.append(UsageRecord.created_at < end)

    day_expr = cast(func.date_trunc("day", func.timezone("UTC", UsageRecord.created_at)), Date)
    stmt = (
        select(
            day_expr.label("day"),
            UsageRecord.model_id.label("model_id"),
            func.count().label("requests"),
            func.coalesce(func.sum(UsageRecord.prompt_tokens), 0).label("prompt_tokens"),
            func.coalesce(func.sum(UsageRecord.completion_tokens), 0).label("completion_tokens"),
            func.coalesce(func.sum(UsageRecord.cost), 0).label("cost"),
        )
        .where(*conditions)
        .group_by(day_expr, UsageRecord.model_id)
        .order_by(day_expr.asc(), UsageRecord.model_id.asc().nulls_first())
    )
    rows = (await db.execute(stmt)).all()

    items: list[UsageSummaryOut] = []
    total_requests = 0
    total_prompt = 0
    total_completion = 0
    total_cost = 0.0
    for row in rows:
        item = UsageSummaryOut(
            user_id=user.id,
            model_id=row.model_id,
            day=row.day,
            requests=int(row.requests or 0),
            prompt_tokens=int(row.prompt_tokens or 0),
            completion_tokens=int(row.completion_tokens or 0),
            cost=round(float(row.cost or 0), 6),
        )
        items.append(item)
        total_requests += item.requests
        total_prompt += item.prompt_tokens
        total_completion += item.completion_tokens
        total_cost += item.cost

    # 模型尝试统计（含降级候选的失败尝试与取消）
    attempt_conditions = [ModelAttempt.user_id == user.id]
    if date_from is not None:
        attempt_conditions.append(
            ModelAttempt.created_at
            >= datetime.datetime.combine(date_from, datetime.time.min, tzinfo=datetime.UTC)
        )
    if date_to is not None:
        attempt_conditions.append(
            ModelAttempt.created_at
            < datetime.datetime.combine(
                date_to + datetime.timedelta(days=1), datetime.time.min, tzinfo=datetime.UTC
            )
        )
    grouped = (
        await db.execute(
            select(
                ModelAttempt.model_key.label("model_key"),
                ModelAttempt.outcome.label("outcome"),
                func.count().label("cnt"),
            )
            .where(*attempt_conditions)
            .group_by(ModelAttempt.model_key, ModelAttempt.outcome)
        )
    ).all()
    by_model: dict[str, dict[str, int]] = {}
    attempts_total = 0
    failed_attempts = 0
    canceled_attempts = 0
    for a_row in grouped:
        bucket = by_model.setdefault(
            a_row.model_key, {"attempts": 0, "failures": 0, "canceled": 0, "success": 0}
        )
        cnt = int(a_row.cnt or 0)
        bucket["attempts"] += cnt
        attempts_total += cnt
        if a_row.outcome == "failed":
            bucket["failures"] += cnt
            failed_attempts += cnt
        elif a_row.outcome == "canceled":
            bucket["canceled"] += cnt
            canceled_attempts += cnt
        else:
            bucket["success"] += cnt
    model_stats = []
    for key in sorted(by_model):
        b = by_model[key]
        graded = b["attempts"] - b["canceled"]
        model_stats.append(
            ModelAttemptStatOut(
                model_key=key,
                attempts=b["attempts"],
                failures=b["failures"],
                canceled=b["canceled"],
                success_rate=round(b["success"] / graded, 4) if graded > 0 else 1.0,
            )
        )
    fallback_requests = int(
        await db.scalar(
            select(func.count())
            .select_from(ModelAttempt)
            .where(*attempt_conditions, ModelAttempt.fallback_used.is_(True))
        )
        or 0
    )

    # 今日成本与预算状态（按 UTC 自然日）
    now = datetime.datetime.now(datetime.UTC)
    today_start = datetime.datetime.combine(now.date(), datetime.time.min, tzinfo=datetime.UTC)
    today_cost = float(
        await db.scalar(
            select(func.coalesce(func.sum(UsageRecord.cost), 0)).where(
                UsageRecord.user_id == user.id,
                UsageRecord.created_at >= today_start,
            )
        )
        or 0
    )
    budget = float(user.daily_cost_budget) if user.daily_cost_budget is not None else None
    budget_status = compute_budget_status(today_cost, budget)

    return UsageResponse(
        user_id=user.id,
        model_id=None,
        day=None,
        requests=total_requests,
        prompt_tokens=total_prompt,
        completion_tokens=total_completion,
        cost=round(total_cost, 6),
        items=items,
        attempts_total=attempts_total,
        failed_attempts=failed_attempts,
        canceled_attempts=canceled_attempts,
        fallback_requests=fallback_requests,
        model_stats=model_stats,
        daily_cost_budget=budget,
        today_cost=round(today_cost, 6),
        budget_status=budget_status,  # type: ignore[arg-type]
    )
