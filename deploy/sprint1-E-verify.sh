#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic E 验收：Agent 对话闭环（真实 OpenAI 兼容模型）+ 流式 WS + 持久化 + usage
# 前置：backend/.env 已配置 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint1-E-verify.sh

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
cd "$BACKEND"

[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -q -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

echo ">>> 启动服务进行 Epic E 验收（真实模型调用）..."
uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_E.log 2>&1 &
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


def wait_turn(ws, cid, timeout=60):
    """收集一轮 WS 事件，直到收到 agent.status done/error 或超时。"""
    events = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            raw = ws.recv(timeout=max(0.1, deadline - time.time()))
        except TimeoutError:
            break
        ev = json.loads(raw)
        if ev.get("type") == "ping":
            continue
        events.append(ev)
        if ev.get("type") == "agent.status" and ev["payload"].get("conversation_id") == cid:
            if ev["payload"].get("status") in ("done", "error"):
                break
    return events


tokens = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
TOKEN = tokens["access_token"]

# 当前事件 seq 游标（连接 WS 时从最新开始，避免回放历史）
with engine.connect() as conn:
    uid = conn.execute(text("SELECT id FROM users WHERE username = :u"), {"u": USER}).scalar()
    max_seq = conn.execute(text("SELECT COALESCE(MAX(seq), 0) FROM event_log WHERE user_id = :u"), {"u": uid}).scalar()

conv = req("POST", "/v1/conversations", {"title": "E-验收-" + uuid.uuid4().hex[:8]}, token=TOKEN, expect=201)
CID = conv["id"]

ws_url = f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_seq}"
ws = ws_connect(ws_url, open_timeout=10)
# 心跳
ws.send(json.dumps({"type": "ping"}))
pong = json.loads(ws.recv(timeout=10))
assert pong.get("type") == "pong", pong
print("OK   WS ping/pong")

# 第一轮：发消息 → 等流式 delta + 最终 assistant message.created
req("POST", f"/v1/conversations/{CID}/messages", {"content": "请用一句话介绍你自己，不超过30字"}, token=TOKEN, expect=202)
events1 = wait_turn(ws, CID)
types1 = [e["type"] for e in events1]
print("   turn1 events:", {t: types1.count(t) for t in set(types1)})

statuses = [e["payload"]["status"] for e in events1 if e["type"] == "agent.status"]
assert statuses and statuses[0] == "thinking" and statuses[-1] == "done", statuses
deltas = [e for e in events1 if e["type"] == "message.delta"]
created = [e for e in events1 if e["type"] == "message.created" and e["payload"]["message"]["role"] == "assistant"]
assert deltas, "应收到 message.delta 流式分片"
assert created, "应收到 assistant 的 message.created"
assistant_msg = created[0]["payload"]["message"]
assert assistant_msg["content"].strip(), assistant_msg
# 流式分片拼起来 == 最终消息内容
assert "".join(d["payload"]["delta"] for d in deltas) == assistant_msg["content"], "delta 拼接应与最终内容一致"
assert [d["payload"]["seq"] for d in deltas] == list(range(1, len(deltas) + 1)), "delta 分片序号应从 1 递增"
assert all(d["payload"]["message_id"] == assistant_msg["id"] for d in deltas)
assert all(d["seq"] == 0 for d in deltas), "瞬态 delta 信封 seq 应为 0"
assert all(e["seq"] == 0 for e in events1 if e["type"] == "agent.status"), "瞬态 status 信封 seq 应为 0"
assert created[0]["seq"] >= 1, "持久事件 message.created 应带用户内 seq"
assert assistant_msg["seq"] == 2, assistant_msg

# 历史消息接口：user(seq1) + assistant(seq2)
msgs = req("GET", f"/v1/conversations/{CID}/messages", token=TOKEN, expect=200)
assert [(m["role"], m["seq"]) for m in msgs] == [("user", 1), ("assistant", 2)], msgs
assert msgs[1]["content"] == assistant_msg["content"]
print("   assistant:", msgs[1]["content"][:60])

# 第二轮：多轮上下文（模型应能看到历史）
req("POST", f"/v1/conversations/{CID}/messages", {"content": "请重复一下你上一条回答的前五个字"}, token=TOKEN, expect=202)
events2 = wait_turn(ws, CID)
created2 = [e for e in events2 if e["type"] == "message.created" and e["payload"]["message"]["role"] == "assistant"]
assert created2, "第二轮应产生 assistant 消息"
msg2 = created2[0]["payload"]["message"]
assert msg2["seq"] == 4 and msg2["content"].strip(), msg2
print("   turn2 assistant:", msg2["content"][:60])
ws.close()

# 断线回放：从第一轮 user 事件 seq 之后重连，应能补发 assistant 的 message.created
user_ev = [e for e in events1 if e["type"] == "message.created" and e["payload"]["message"]["role"] == "user"]
first_user_seq = user_ev[0]["seq"] if user_ev else max_seq
ws2 = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={first_user_seq}", open_timeout=10)
replayed = []
deadline = time.time() + 8
while time.time() < deadline:
    try:
        ev = json.loads(ws2.recv(timeout=max(0.1, deadline - time.time())))
    except TimeoutError:
        break
    if ev.get("type") == "ping":
        continue
    replayed.append(ev)
    if ev.get("type") == "message.created" and ev["payload"]["message"]["id"] == assistant_msg["id"]:
        break
ws2.close()
assert any(e["type"] == "message.created" and e["payload"]["message"]["id"] == assistant_msg["id"] for e in replayed), replayed
assert all(e["seq"] > first_user_seq for e in replayed), "回放事件 seq 应全部大于 cursor"
print("OK   WS cursor 回放")

# DB 断言：usage_records、assistant 消息 metadata、event_log
with engine.connect() as conn:
    usage = conn.execute(
        text("SELECT prompt_tokens, completion_tokens, purpose FROM usage_records WHERE conversation_id = :cid ORDER BY created_at"),
        {"cid": CID},
    ).fetchall()
    assert len(usage) == 2 and all(u[0] > 0 and u[1] > 0 for u in usage), usage
    assert all(u[2] == "main" for u in usage), usage
    meta = conn.execute(
        text("SELECT metadata->>'model' FROM messages WHERE id = :mid"), {"mid": assistant_msg["id"]}
    ).scalar()
    assert meta == settings.llm_model, (meta, settings.llm_model)
    ev_count = conn.execute(
        text("SELECT count(*) FROM event_log WHERE payload->>'conversation_id' = :cid AND type = 'message.created'"),
        {"cid": CID},
    ).scalar()
    assert ev_count == 4, ev_count  # 2 user + 2 assistant

print("ALL EPIC E CHECKS PASSED")
PY

echo ">>> Epic E 验收完成 ✅"
