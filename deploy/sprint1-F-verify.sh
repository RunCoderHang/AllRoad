#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic F 验收：Outbox Relay、conversation.updated、device.presence、delivered_at
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint1-F-verify.sh

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
cd "$BACKEND"

[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -q -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

echo ">>> 启动服务进行 Epic F 验收 ..."
# 关闭模型，避免 Agent 回合干扰事件断言（E 阶段已单独覆盖）
LLM_ENABLED=false LLM_BASE_URL="" LLM_API_KEY="" LLM_MODEL="" uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_F.log 2>&1 &
UVPID=$!
trap 'kill "$UVPID" 2>/dev/null || true' EXIT
sleep 3

python - <<'PY'
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import redis as sync_redis
from sqlalchemy import create_engine, text
from websockets.sync.client import connect as ws_connect

from app.config import get_settings

BASE = "http://127.0.0.1:8000"
WS_BASE = "ws://127.0.0.1:8000"
USER = os.environ.get("SMOKE_USER", "allroad")
PASS = os.environ.get("SMOKE_PASS", "allroad-test-pass")
settings = get_settings()
engine = create_engine(settings.database_url)
rds = sync_redis.Redis.from_url(settings.redis_url, decode_responses=True)


def req(method, path, body=None, token=None, headers=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = dict(headers or {})
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    if token:
        hdrs["Authorization"] = "Bearer " + token
    request = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        resp = urllib.request.urlopen(request, timeout=15)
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


def recv_until(ws, predicate, timeout=8.0):
    """读取 WS 事件直到 predicate 命中或超时，返回 (是否命中, 事件列表)。"""
    events = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            ev = json.loads(ws.recv(timeout=max(0.05, deadline - time.time())))
        except TimeoutError:
            break
        if ev.get("type") == "ping":
            continue
        events.append(ev)
        if predicate(ev):
            return True, events
    return False, events


# 1) 登录（带设备 → access token 带 did）
tokens = req("POST", "/v1/auth/login",
             {"username": USER, "password": PASS, "device_name": "f-smoke", "platform": "cli"},
             expect=200)
TOKEN = tokens["access_token"]
from app.security import decode_token
payload = decode_token(TOKEN, "access")
DID = payload.get("did")
assert DID, payload

# 2) 连接 WS：应收到 device.presence online=true，且 Redis presence key 存在
with engine.connect() as conn:
    uid = conn.execute(text("SELECT id FROM users WHERE username = :u"), {"u": USER}).scalar()
    max_seq = conn.execute(text("SELECT COALESCE(MAX(seq), 0) FROM event_log WHERE user_id = :u"), {"u": uid}).scalar()

ws1 = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_seq}", open_timeout=10)
ok, evs = recv_until(ws1, lambda e: e.get("type") == "device.presence" and e["payload"].get("device_id") == DID and e["payload"].get("online") is True)
assert ok, evs
assert all(e.get("seq") == 0 for e in evs if e.get("type") == "device.presence"), evs
pkey = f"allroad:presence:{uid}:{DID}"
assert rds.exists(pkey) == 1, "presence key 应存在"
print("OK   device.presence online + Redis presence")

# 3) 第二条 WS（无设备 token）：用于观察后续广播
tokens2 = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
ws2 = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(tokens2['access_token'], safe='')}&cursor={max_seq}", open_timeout=10)

# 4) PATCH 会话 → conversation.updated 事件（持久，event_log + WS 广播 + delivered_at 标记）
conv = req("POST", "/v1/conversations", {"title": "F-验收-" + uuid.uuid4().hex[:6]}, token=TOKEN, expect=201)
CID = conv["id"]
req("PATCH", f"/v1/conversations/{CID}", {"title": "F-改名"}, token=TOKEN, expect=200)
ok, evs = recv_until(ws1, lambda e: e.get("type") == "conversation.updated" and e["payload"].get("conversation_id") == CID)
assert ok, evs
ev = [e for e in evs if e.get("type") == "conversation.updated"][0]
assert ev["payload"]["patch"].get("title") == "F-改名", ev
assert ev["seq"] >= 1, ev
with engine.connect() as conn:
    row = conn.execute(text("SELECT delivered_at FROM event_log WHERE id = :id"), {"id": ev["id"]}).fetchone()
    assert row is not None and row[0] is not None, "直发成功后应标记 delivered_at"
print("OK   conversation.updated + delivered_at")

# 5) 发消息 → message.created 直发 + delivered_at 标记
m = req("POST", f"/v1/conversations/{CID}/messages", {"content": "F 验收消息"}, token=TOKEN, expect=202)
ok, evs = recv_until(ws1, lambda e: e.get("type") == "message.created" and e["payload"]["message"]["id"] == m["id"])
assert ok, evs
with engine.connect() as conn:
    row = conn.execute(
        text("SELECT delivered_at FROM event_log WHERE payload->>'conversation_id' = :cid AND type = 'message.created' AND payload->'message'->>'id' = :mid"),
        {"cid": CID, "mid": m["id"]},
    ).fetchone()
    assert row is not None and row[0] is not None
print("OK   message.created 直发 + delivered_at")

# 6) Outbox Relay 兜底：直接插入一条未投递的历史事件（created_at 早于宽限期），
#    不经过直发，应被 Relay 轮询投递到 WS 并回填 delivered_at
with engine.begin() as conn:
    new_seq = conn.execute(
        text("UPDATE users SET event_seq = event_seq + 1 WHERE id = :u RETURNING event_seq"), {"u": uid}
    ).scalar()
    fake_id = str(uuid.uuid4())
    conn.execute(
        text(
            "INSERT INTO event_log (id, user_id, type, payload, seq, created_at, delivered_at) "
            "VALUES (:id, :u, 'conversation.updated', CAST(:payload AS jsonb), :seq, now() - interval '5 seconds', NULL)"
        ),
        {"id": fake_id, "u": uid, "payload": json.dumps({"conversation_id": CID, "patch": {"relay": True}}), "seq": new_seq},
    )
ok, evs = recv_until(ws2, lambda e: e.get("id") == fake_id, timeout=6.0)
assert ok, evs
relay_ev = [e for e in evs if e.get("id") == fake_id][0]
assert relay_ev["seq"] == new_seq and relay_ev["payload"]["patch"].get("relay") is True, relay_ev
# Relay 是「先 publish 再回填 delivered_at」，收到 WS 事件后短暂轮询等待回填完成
delivered = None
for _ in range(25):
    with engine.connect() as conn:
        delivered = conn.execute(text("SELECT delivered_at FROM event_log WHERE id = :id"), {"id": fake_id}).scalar()
    if delivered is not None:
        break
    time.sleep(0.15)
assert delivered is not None, "Relay 投递后应回填 delivered_at"
print("OK   Outbox Relay 兜底投递 + delivered_at 回填")

# 7) 关闭 ws1（带设备）→ ws2 应收到 device.presence online=false，Redis key 删除
ws1.close()
ok, evs = recv_until(ws2, lambda e: e.get("type") == "device.presence" and e["payload"].get("device_id") == DID and e["payload"].get("online") is False, timeout=6.0)
assert ok, evs
time.sleep(0.3)
assert rds.exists(pkey) == 0, "断开后 presence key 应删除"
print("OK   device.presence offline + presence 清理")
ws2.close()

# 8) 远程吊销设备 → 广播 device.presence offline
tokens3 = req("POST", "/v1/auth/login",
              {"username": USER, "password": PASS, "device_name": "f-revoke", "platform": "web"}, expect=200)
did3 = decode_token(tokens3["access_token"], "access").get("did")
assert did3
devices = req("GET", "/v1/devices", token=tokens3["access_token"], expect=200)
assert any(d["id"] == did3 for d in devices), devices
ws3 = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(tokens2['access_token'], safe='')}&cursor={new_seq}", open_timeout=10)
req("DELETE", f"/v1/devices/{did3}", token=tokens3["access_token"], expect=204)
ok, evs = recv_until(ws3, lambda e: e.get("type") == "device.presence" and e["payload"].get("device_id") == did3 and e["payload"].get("online") is False, timeout=6.0)
assert ok, evs
ws3.close()

print("ALL EPIC F CHECKS PASSED")
PY

echo ">>> Epic F 验收完成 ✅"
