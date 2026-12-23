#!/usr/bin/env bash
set -euo pipefail
# AllRoad 整改第二批（P1）验收：设备本机标识 / 批量清理已吊销设备 / 消息 fallback 元数据
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint2-B-verify.sh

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
  echo ">>> 启动服务进行 P1 验收 ..."
  uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_p1.log 2>&1 &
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
engine = create_engine(get_settings().database_url)


def req(method, path, body=None, token=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {}
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    if token:
        hdrs["Authorization"] = "Bearer " + token
    request = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        resp = urllib.request.urlopen(request, timeout=25)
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


def wait_turn(ws, cid, timeout=45):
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
            if ev["payload"].get("status") in ("done", "error", "canceled"):
                break
    return events


def max_event_seq(token):
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT COALESCE(MAX(seq), 0) FROM event_log WHERE user_id = (SELECT id FROM users WHERE username = :u)"),
            {"u": USER},
        ).scalar()


def cleanup_conversations():
    with engine.begin() as conn:
        uid = conn.execute(text("SELECT id FROM users WHERE username = :u"), {"u": USER}).scalar()
        cids = [
            r[0]
            for r in conn.execute(
                text("SELECT id FROM conversations WHERE user_id = :u AND title LIKE 'P1-验收-%'"), {"u": uid}
            )
        ]
        for cid in cids:
            conn.execute(text("DELETE FROM usage_records WHERE conversation_id = :cid"), {"cid": cid})
            conn.execute(text("DELETE FROM event_log WHERE payload->>'conversation_id' = :cid"), {"cid": str(cid)})
            conn.execute(text("DELETE FROM messages WHERE conversation_id = :cid"), {"cid": cid})
            conn.execute(text("DELETE FROM conversations WHERE id = :cid"), {"cid": cid})


cleanup_conversations()

# 1) 带设备信息登录 → 设备列表 is_current 标识
tokens = req(
    "POST", "/v1/auth/login",
    {"username": USER, "password": PASS, "device_name": "P1-验收-web", "platform": "web"},
    expect=200,
)
TOKEN = tokens["access_token"]
devices = req("GET", "/v1/devices", token=TOKEN, expect=200)
mine = [d for d in devices if d["name"] == "P1-验收-web" and d["is_current"]]
assert mine, "应存在当前登录设备且 is_current=true"
assert sum(1 for d in devices if d["is_current"]) == 1, "仅当前设备应为 is_current"
# 有效设备排在已吊销之前
flags = [d["revoked"] for d in devices]
assert flags == sorted(flags), "有效设备应排在已吊销设备之前"
DEV_ID = mine[0]["id"]
print("OK   设备列表 is_current 标识与排序")

# 2) 远程登出 → 已吊销 → 批量清理
req("DELETE", f"/v1/devices/{DEV_ID}", token=TOKEN, expect=204)
after = req("GET", "/v1/devices", token=TOKEN, expect=200)
assert any(d["id"] == DEV_ID and d["revoked"] for d in after), "设备应标记为已吊销"
cleanup = req("POST", "/v1/devices/cleanup-revoked", token=TOKEN, expect=200)
assert cleanup["deleted"] >= 1, cleanup
final = req("GET", "/v1/devices", token=TOKEN, expect=200)
assert all(d["id"] != DEV_ID for d in final), "已吊销设备应被清理"
assert all(not d["revoked"] for d in final), "清理后不应残留已吊销设备"
print(f"OK   批量清理已吊销设备（deleted={cleanup['deleted']}）")

# 3) 消息 fallback 元数据：正常回复 fallback_used=false 且记录 attempts
# 重新登录（上一步设备已吊销）
tokens = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
TOKEN = tokens["access_token"]
conv = req("POST", "/v1/conversations", {"title": "P1-验收-元数据-" + uuid.uuid4().hex[:6]}, token=TOKEN, expect=201)
CID = conv["id"]
ws = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_event_seq(TOKEN)}", open_timeout=10)
req("POST", f"/v1/conversations/{CID}/messages", {"content": "只回复：OK"}, token=TOKEN, expect=202)
events = wait_turn(ws, CID)
ws.close()
created = [e for e in events if e["type"] == "message.created" and e["payload"]["message"]["role"] == "assistant"]
assert created, [e.get("type") for e in events]
meta = created[0]["payload"]["message"]["metadata"]
assert meta.get("fallback_used") is False, meta
assert isinstance(meta.get("attempts"), list) and len(meta["attempts"]) >= 1, meta
assert meta["model"] == meta["attempts"][-1], meta
print("OK   消息 metadata 含 fallback_used / attempts")

cleanup_conversations()
print("ALL P1 CHECKS PASSED")
PY

echo ">>> 第二批（P1）验收完成 ✅"
