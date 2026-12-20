#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic L 验收：Tasks 列表（游标分页/状态过滤）、详情、取消（202/409）与 task.progress 广播
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint1-L-verify.sh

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
  echo ">>> 启动服务进行 Epic L 验收 ..."
  uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_L.log 2>&1 &
  UVPID=$!
  trap 'kill "$UVPID" 2>/dev/null || true' EXIT
  sleep 3
else
  echo ">>> 复用已运行的 allroad-api（127.0.0.1:8000）"
fi

python - <<'PY'
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from sqlalchemy import create_engine, text
from websockets.sync.client import connect as ws_connect

from app.config import get_settings

BASE = "http://127.0.0.1:8000"
WS_BASE = "ws://127.0.0.1:8000"
USER = os.environ.get("SMOKE_USER", "allroad")
PASS = os.environ.get("SMOKE_PASS", "allroad-test-pass")
settings = get_settings()
engine = create_engine(settings.database_url)
MARK = "L-验收"


def req(method, path, body=None, token=None, expect=None, want_headers=False):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {}
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    if token:
        hdrs["Authorization"] = "Bearer " + token
    request = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        resp = urllib.request.urlopen(request, timeout=20)
        code, raw, headers = resp.status, resp.read().decode(), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        code, raw, headers = exc.code, exc.read().decode(), dict(exc.headers)
    try:
        obj = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        obj = {}
    if expect is not None and code != expect:
        print("FAIL", method, path, "expect", expect, "got", code, raw[:300])
        sys.exit(1)
    print("OK  ", method, path, code)
    return (obj, headers) if want_headers else obj


def max_event_seq():
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT COALESCE(MAX(seq), 0) FROM event_log WHERE user_id = (SELECT id FROM users WHERE username = :u)"),
            {"u": USER},
        ).scalar()


def cleanup():
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM tasks WHERE result->>'verify' = :m"), {"m": MARK})


tokens = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
TOKEN = tokens["access_token"]
with engine.connect() as conn:
    OWNER_ID = str(conn.execute(text("SELECT id FROM users WHERE username = :u"), {"u": USER}).scalar())

cleanup()

# 1) 造 5 条不同状态任务（created_at 依次递减，用于排序/分页验证）
specs = [
    ("queued", 0, 1),
    ("running", 40, 2),
    ("succeeded", 100, 3),
    ("failed", 60, 4),
    ("canceled", 20, 5),
]
TASK_IDS = {}
with engine.begin() as conn:
    for status, progress, minutes_ago in specs:
        tid = str(uuid.uuid4())
        TASK_IDS[status] = tid
        conn.execute(
            text(
                "INSERT INTO tasks (id, user_id, status, progress, result, created_at, updated_at) "
                "VALUES (:id, :uid, CAST(:status AS task_status), :progress, CAST(:result AS jsonb), "
                "now() - make_interval(mins => :mins), now() - make_interval(mins => :mins))"
            ),
            {
                "id": tid, "uid": OWNER_ID, "status": status, "progress": progress,
                "result": json.dumps({"verify": MARK}), "mins": minutes_ago,
            },
        )

# 2) 列表 + 游标分页（limit=2）
page1, headers = req("GET", "/v1/tasks?limit=2", token=TOKEN, expect=200, want_headers=True)
assert [t["status"] for t in page1] == ["queued", "running"], page1
assert all(t["result"] == {"verify": MARK} for t in page1), page1
next_cursor = headers.get("X-Next-Cursor") or headers.get("x-next-cursor")
assert next_cursor, headers
page2, headers2 = req("GET", f"/v1/tasks?limit=2&cursor={urllib.parse.quote(next_cursor)}", token=TOKEN, expect=200, want_headers=True)
assert [t["status"] for t in page2] == ["succeeded", "failed"], page2
next_cursor2 = headers2.get("X-Next-Cursor") or headers2.get("x-next-cursor")
assert next_cursor2, headers2
page3, headers3 = req("GET", f"/v1/tasks?limit=2&cursor={urllib.parse.quote(next_cursor2)}", token=TOKEN, expect=200, want_headers=True)
assert [t["status"] for t in page3] == ["canceled"], page3
assert not (headers3.get("X-Next-Cursor") or headers3.get("x-next-cursor")), headers3
seen = [t["id"] for t in page1 + page2 + page3]
assert len(seen) == 5 and len(set(seen)) == 5, seen
print("OK   游标分页 5 条无重复、排序正确")

# 3) 状态过滤 / 非法状态 / 非法 cursor
only_running = req("GET", "/v1/tasks?status=running", token=TOKEN, expect=200)
assert [t["id"] for t in only_running] == [TASK_IDS["running"]], only_running
bad = req("GET", "/v1/tasks?status=unknown", token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
bad = req("GET", "/v1/tasks?cursor=not-a-cursor", token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad

# 4) 详情 + 404
detail = req("GET", f"/v1/tasks/{TASK_IDS['running']}", token=TOKEN, expect=200)
assert detail["status"] == "running" and detail["progress"] == 40 and detail["result"] == {"verify": MARK}, detail
req("GET", f"/v1/tasks/{uuid.uuid4()}", token=TOKEN, expect=404)

# 5) 取消：queued/running → 202 canceled；终态 → 409 CANCEL_NOT_ALLOWED；同时收到 task.progress 广播
ws = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_event_seq()}", open_timeout=10)
c1 = req("POST", f"/v1/tasks/{TASK_IDS['queued']}/cancel", token=TOKEN, expect=202)
assert c1["status"] == "canceled" and c1["id"] == TASK_IDS["queued"], c1
got_event = None
deadline = time.time() + 8
while time.time() < deadline:
    try:
        ev = json.loads(ws.recv(timeout=max(0.1, deadline - time.time())))
    except TimeoutError:
        break
    if ev.get("type") == "task.progress" and ev.get("payload", {}).get("task_id") == TASK_IDS["queued"]:
        got_event = ev
        break
ws.close()
assert got_event is not None, "未收到 task.progress 事件"
assert got_event["seq"] == 0 and got_event["payload"]["status"] == "canceled", got_event
print("OK   cancel 广播 task.progress（瞬态 seq=0）")
c2 = req("POST", f"/v1/tasks/{TASK_IDS['running']}/cancel", token=TOKEN, expect=202)
assert c2["status"] == "canceled", c2
bad = req("POST", f"/v1/tasks/{TASK_IDS['queued']}/cancel", token=TOKEN, expect=409)
assert bad["code"] == "CANCEL_NOT_ALLOWED", bad
bad = req("POST", f"/v1/tasks/{TASK_IDS['succeeded']}/cancel", token=TOKEN, expect=409)
assert bad["code"] == "CANCEL_NOT_ALLOWED", bad
bad = req("POST", f"/v1/tasks/{TASK_IDS['failed']}/cancel", token=TOKEN, expect=409)
assert bad["code"] == "CANCEL_NOT_ALLOWED", bad
bad = req("POST", f"/v1/tasks/{uuid.uuid4()}/cancel", token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad

# 6) 取消后列表反映状态
canceled = req("GET", "/v1/tasks?status=canceled", token=TOKEN, expect=200)
assert {TASK_IDS["queued"], TASK_IDS["running"], TASK_IDS["canceled"]} <= {t["id"] for t in canceled}, canceled

# 7) 清理
cleanup()
left = [t for t in req("GET", "/v1/tasks?limit=100", token=TOKEN, expect=200) if t["result"] == {"verify": MARK}]
assert left == [], left

print("ALL EPIC L CHECKS PASSED")
PY

echo ">>> Epic L 验收完成 ✅"
