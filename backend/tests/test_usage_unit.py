from decimal import Decimal

from app.agent.runner import compute_cost
from app.schemas import UsageResponse, UsageSummaryOut


def test_compute_cost_basic() -> None:
    # 单价按每百万 tokens：1000*2/1e6 + 500*4/1e6 = 0.002 + 0.002
    assert compute_cost(1000, 500, Decimal("2"), Decimal("4")) == Decimal("0.004000")


def test_compute_cost_rounding_and_clamping() -> None:
    # 1 * 0.5 / 1e6 = 0.0000005 → 四舍五入到 6 位 = 0.000001
    assert compute_cost(1, 0, Decimal("0.5"), None) == Decimal("0.000001")
    assert compute_cost(-10, -5, Decimal("100"), Decimal("100")) == Decimal("0.000000")


def test_compute_cost_none_prices() -> None:
    assert compute_cost(123, 456, None, None) == Decimal("0.000000")
    assert compute_cost(1_000_000, 0, Decimal("1.5"), None) == Decimal("1.500000")


def test_usage_schema_serialization() -> None:
    item = UsageSummaryOut(
        user_id=None, model_id=None, day=None, requests=2, prompt_tokens=10, completion_tokens=5, cost=0.01
    )
    resp = UsageResponse(
        user_id=None, model_id=None, day=None, requests=2, prompt_tokens=10, completion_tokens=5, cost=0.01,
        items=[item],
    )
    data = resp.model_dump()
    assert data["requests"] == 2 and data["cost"] == 0.01 and len(data["items"]) == 1
