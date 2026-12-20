#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic K 验收：GET /v1/usage 用量与成本聚合（日期/用户过滤、403/422 校验）、
# 真实对话后 usage_records.cost 按 models 单价计算
# 前置：backend/.env 已配置 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint1-K-verify.sh

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
cd "$BACKEND"

if [ ! -d .venv ]; then
  python3 -m venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  python -m pip install -q -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
else
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

if ! curl -sf http://127.0.0.1:8000/healthz >/dev/null 2>&1; then
  echo ">>> 启动服务进行 Epic K 验收 ..."
  uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_K.log 2>&1 &
  UVPID=$!
  trap 'kill "$UVPID" 2>/dev/null || true' EXIT
  sleep 3
else
  echo ">>> 复用已运行的 allroad-api（127.0.0.1:8000）"
fi

python - <<'PY'
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import create_engine, text
from websockets.sync.client import connect as ws_connect

from app.config import get_settings

BASE = "http://127.0.0.1:8000"
WS_BASE = "ws://127.0.0.1:8000"
USER = os.environ.get("SMOKE_USER", "allroad")
PASS = os.environ.get("SMOKE_PASS", "allroad-test-pass")
settings = get_settings()
assert settings.llm_base_url and settings.llm_api_key and settings.llm_model, "缺少 LLM_* 配置"
engine = create_engine(settings.database_url)
PRICE_IN = Decimal("1000")
PRICE_OUT = Decimal("2000")


def req(method, path, body=None, token=None, headers=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = dict(headers or {})
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    if token:
        hdrs["Authorization"] = "Bearer " + token
    request = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        resp = urllib.request.urlopen(request, timeout=20)
        code, raw = resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        code, raw = exc.code, exc.read().decode()
    try:
        obj = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        obj = {}
    if expect is not None and code != expect:
        print("FAIL", method, path, "expect", expect, "got", code, raw[:300])
        sys.exit(1)
    print("OK  ", method, path, code)
    return obj


def wait_turn(ws, cid, timeout=60):
    events = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            ev = json.loads(ws.recv(timeout=max(0.1, deadline - time.time())))
        except TimeoutError:
            break
        if ev.get("type") == "ping":
            continue
        events.append(ev)
        if ev.get("type") == "agent.status" and ev["payload"].get("conversation_id") == cid:
            if ev["payload"].get("status") in ("done", "error"):
                break
    return events


def max_event_seq():
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT COALESCE(MAX(seq), 0) FROM event_log WHERE user_id = (SELECT id FROM users WHERE username = :u)"),
            {"u": USER},
        ).scalar()


def cleanup_conversations():
    with engine.begin() as conn:
        cids = [
            r[0]
            for r in conn.execute(
                text(
                    "SELECT id FROM conversations WHERE title LIKE 'K-验收-%' "
                    "AND user_id = (SELECT id FROM users WHERE username = :u)"
                ),
                {"u": USER},
            )
        ]
        for cid in cids:
            cid_text = str(cid)
            conn.execute(text("DELETE FROM usage_records WHERE conversation_id = :cid"), {"cid": cid})
            conn.execute(text("DELETE FROM event_log WHERE payload->>'conversation_id' = :cid"), {"cid": cid_text})
            conn.execute(text("DELETE FROM messages WHERE conversation_id = :cid"), {"cid": cid})
            conn.execute(text("DELETE FROM conversations WHERE id = :cid"), {"cid": cid})


tokens = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
TOKEN = tokens["access_token"]
with engine.connect() as conn:
    OWNER_ID = str(conn.execute(text("SELECT id FROM users WHERE username = :u"), {"u": USER}).scalar())

# 0) 清理历史遗留
cleanup_conversations()
for p in req("GET", "/v1/providers", token=TOKEN, expect=200):
    if (p.get("label") or "").startswith("K-验收-"):
        req("DELETE", f"/v1/providers/{p['id']}", token=TOKEN, expect=204)

# 1) 创建带单价的 provider/model
p = req("POST", "/v1/providers", {
    "type": "openai_compatible", "label": "K-验收-agnes",
    "base_url": settings.llm_base_url, "credentials": settings.llm_api_key,
}, token=TOKEN, expect=201)
PID = p["id"]
m = req("POST", "/v1/models", {
    "provider_id": PID, "model_key": settings.llm_model, "display_name": "K-验收模型",
    "capabilities": ["chat"], "price_in": float(PRICE_IN), "price_out": float(PRICE_OUT),
}, token=TOKEN, expect=201)
MID = m["id"]

# 2) 真实对话：指定模型 → 验证 usage_records 成本按单价计算
conv = req("POST", "/v1/conversations", {
    "title": "K-验收-" + uuid.uuid4().hex[:6], "model_id": MID,
}, token=TOKEN, expect=201)
CID = conv["id"]
ws = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_event_seq()}", open_timeout=10)
req("POST", f"/v1/conversations/{CID}/messages", {"content": "请只回复：K-OK"}, token=TOKEN, expect=202)
events = wait_turn(ws, CID)
ws.close()
statuses = [e["payload"]["status"] for e in events if e["type"] == "agent.status"]
created = [e for e in events if e["type"] == "message.created" and e["payload"]["message"]["role"] == "assistant"]
assert statuses and statuses[-1] == "done" and created, (statuses, [e["type"] for e in events])

with engine.connect() as conn:
    row = conn.execute(
        text(
            "SELECT prompt_tokens, completion_tokens, cost, model_id FROM usage_records "
            "WHERE conversation_id = :cid ORDER BY created_at DESC LIMIT 1"
        ),
        {"cid": CID},
    ).first()
assert row is not None and str(row.model_id) == MID, row
expected = (
    (Decimal(row.prompt_tokens) * PRICE_IN + Decimal(row.completion_tokens) * PRICE_OUT) / Decimal(1_000_000)
).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
assert Decimal(row.cost) == expected, (row.cost, expected)
assert Decimal(row.cost) > 0, row
print(f"OK   usage_records cost 计算正确: tokens=({row.prompt_tokens},{row.completion_tokens}) cost={row.cost}")

# 3) GET /v1/usage：当日聚合（含 items 与顶层合计）
today = datetime.datetime.now(datetime.UTC).date().isoformat()
usage = req("GET", f"/v1/usage?date_from={today}&date_to={today}", token=TOKEN, expect=200)
assert usage["user_id"] == OWNER_ID and usage["model_id"] is None and usage["day"] is None, usage
assert usage["requests"] == sum(i["requests"] for i in usage["items"]), usage
assert usage["prompt_tokens"] == sum(i["prompt_tokens"] for i in usage["items"]), usage
assert usage["completion_tokens"] == sum(i["completion_tokens"] for i in usage["items"]), usage
assert abs(usage["cost"] - round(sum(i["cost"] for i in usage["items"]), 6)) < 1e-9, usage
hit = [i for i in usage["items"] if i["model_id"] == MID and i["day"] == today]
assert hit and hit[0]["requests"] >= 1, usage["items"]
assert hit[0]["prompt_tokens"] >= row.prompt_tokens and hit[0]["completion_tokens"] >= row.completion_tokens, hit
print("OK   /v1/usage 当日聚合与 items 一致")

# 4) 全量 / 日期过滤 / 边界
all_usage = req("GET", "/v1/usage", token=TOKEN, expect=200)
assert all_usage["requests"] >= usage["requests"] and all_usage["cost"] >= usage["cost"], all_usage
empty = req("GET", "/v1/usage?date_from=2020-01-01&date_to=2020-01-02", token=TOKEN, expect=200)
assert empty["requests"] == 0 and empty["items"] == [] and empty["cost"] == 0, empty
only_from = req("GET", f"/v1/usage?date_from={today}", token=TOKEN, expect=200)
assert only_from["requests"] >= usage["requests"], only_from
only_to = req("GET", f"/v1/usage?date_to={today}", token=TOKEN, expect=200)
assert only_to["requests"] >= usage["requests"], only_to
by_self = req("GET", f"/v1/usage?user_id={OWNER_ID}", token=TOKEN, expect=200)
assert by_self["user_id"] == OWNER_ID

# 5) 错误分支：日期倒置 422、查询他人 403
bad = req("GET", "/v1/usage?date_from=2026-12-20&date_to=2026-12-01", token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
bad = req("GET", f"/v1/usage?user_id={uuid.uuid4()}", token=TOKEN, expect=403)
assert bad["code"] == "FORBIDDEN", bad

# 6) 清理：临时 provider/model（级联）与测试会话数据
req("DELETE", f"/v1/providers/{PID}", token=TOKEN, expect=204)
cleanup_conversations()
left = [p for p in req("GET", "/v1/providers", token=TOKEN, expect=200) if (p.get("label") or "").startswith("K-验收-")]
assert left == [], left

print("ALL EPIC K CHECKS PASSED")
PY

echo ">>> Epic K 验收完成 ✅"
