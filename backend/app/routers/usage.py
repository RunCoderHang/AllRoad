"""Usage（个人用量与成本）查询：按天/模型聚合当前用户 usage_records。"""

import datetime
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError
from ..models import UsageRecord, User
from ..schemas import UsageResponse, UsageSummaryOut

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

    return UsageResponse(
        user_id=user.id,
        model_id=None,
        day=None,
        requests=total_requests,
        prompt_tokens=total_prompt,
        completion_tokens=total_completion,
        cost=round(total_cost, 6),
        items=items,
    )
