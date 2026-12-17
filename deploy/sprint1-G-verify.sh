#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic G 验收：Providers/Models/ModelBindings CRUD、密钥加密不回显、连通性测试、
# Router fallback、会话级模型覆盖、regenerate
# 前置：backend/.env 已配置 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL（复用为验收凭据）
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint1-G-verify.sh

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
cd "$BACKEND"

[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -q -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

echo ">>> 启动服务进行 Epic G 验收 ..."
uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_G.log 2>&1 &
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


def cleanup(token, provider_ids):
    for pid in provider_ids:
        try:
            req("DELETE", f"/v1/providers/{pid}", token=token, expect=204)
        except SystemExit:
            pass


tokens = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
TOKEN = tokens["access_token"]

# 0) 清理历史遗留（G 验收前缀）与绑定
existing = req("GET", "/v1/providers", token=TOKEN, expect=200)
cleanup(TOKEN, [p["id"] for p in existing if (p.get("label") or "").startswith("G-")])
req("PUT", "/v1/model-bindings", {"bindings": []}, token=TOKEN, expect=200)

# 1) Provider CRUD + 密钥不回显 + 连通性测试
p = req("POST", "/v1/providers", {
    "type": "openai_compatible", "label": "G-agnes",
    "base_url": settings.llm_base_url, "credentials": settings.llm_api_key,
}, token=TOKEN, expect=201)
PID = p["id"]
assert p["has_credentials"] is True and p["enabled"] is True, p
assert settings.llm_api_key not in json.dumps(p), "响应不得回显密钥明文"
bad = req("POST", "/v1/providers", {"type": "x", "base_url": "ftp://bad", "credentials": "k"}, token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
patched = req("PATCH", f"/v1/providers/{PID}", {"label": "G-agnes-2"}, token=TOKEN, expect=200)
assert patched["label"] == "G-agnes-2", patched
test_res = req("POST", f"/v1/providers/{PID}/test", token=TOKEN, expect=200)
assert test_res["ok"] is True and isinstance(test_res["latency_ms"], int), test_res
print("   provider test latency_ms =", test_res["latency_ms"])

# 2) Model CRUD
m = req("POST", "/v1/models", {
    "provider_id": PID, "model_key": settings.llm_model, "display_name": "Agnes Flash", "capabilities": ["chat"],
}, token=TOKEN, expect=201)
MID = m["id"]
dup = req("POST", "/v1/models", {
    "provider_id": PID, "model_key": settings.llm_model, "capabilities": ["chat"],
}, token=TOKEN, expect=409)
assert dup["code"] == "CONFLICT", dup
nf = req("POST", "/v1/models", {
    "provider_id": str(uuid.uuid4()), "model_key": "x", "capabilities": ["chat"],
}, token=TOKEN, expect=404)
assert nf["code"] == "RESOURCE_NOT_FOUND", nf
badcap = req("POST", "/v1/models", {
    "provider_id": PID, "model_key": "x", "capabilities": ["unknown_cap"],
}, token=TOKEN, expect=422)
assert badcap["code"] == "VALIDATION_ERROR", badcap
avail = req("GET", "/v1/models/available", token=TOKEN, expect=200)
assert any(a["id"] == MID and a["provider_label"] == "G-agnes-2" and "chat" in a["capabilities"] for a in avail), avail

# 3) Bindings：批量覆盖 / 校验
b = req("PUT", "/v1/model-bindings", {"bindings": [
    {"purpose": "main", "model_id": MID, "fallback_ids": [], "params": {"temperature": 0.7}},
]}, token=TOKEN, expect=200)
assert len(b) == 1 and b[0]["purpose"] == "main" and b[0]["model_id"] == MID, b
got = req("GET", "/v1/model-bindings", token=TOKEN, expect=200)
assert got[0]["params"].get("temperature") == 0.7, got
bad = req("PUT", "/v1/model-bindings", {"bindings": [
    {"purpose": "main", "model_id": MID}, {"purpose": "main", "model_id": MID},
]}, token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
bad = req("PUT", "/v1/model-bindings", {"bindings": [
    {"purpose": "main", "model_id": str(uuid.uuid4())},
]}, token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad

# 4) 坏凭据 provider + model（用于 fallback 测试）
pbad = req("POST", "/v1/providers", {
    "type": "openai_compatible", "label": "G-bad",
    "base_url": settings.llm_base_url, "credentials": "sk-invalid-key-for-test",
}, token=TOKEN, expect=201)
PID_BAD = pbad["id"]
tbad = req("POST", f"/v1/providers/{PID_BAD}/test", token=TOKEN, expect=200)
assert tbad["ok"] is False, tbad
mbad = req("POST", "/v1/models", {
    "provider_id": PID_BAD, "model_key": settings.llm_model, "capabilities": ["chat"],
}, token=TOKEN, expect=201)
MID_BAD = mbad["id"]

# 5) Fallback：main=坏模型，fallback=好模型 → 对话应成功并记录好模型
req("PUT", "/v1/model-bindings", {"bindings": [
    {"purpose": "main", "model_id": MID_BAD, "fallback_ids": [MID]},
]}, token=TOKEN, expect=200)

conv = req("POST", "/v1/conversations", {"title": "G-验收-" + uuid.uuid4().hex[:6]}, token=TOKEN, expect=201)
CID = conv["id"]
ws = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_event_seq()}", open_timeout=10)
req("POST", f"/v1/conversations/{CID}/messages", {"content": "请用一句话回答：1+1等于几"}, token=TOKEN, expect=202)
events = wait_turn(ws, CID)
statuses = [e["payload"]["status"] for e in events if e["type"] == "agent.status"]
created = [e for e in events if e["type"] == "message.created" and e["payload"]["message"]["role"] == "assistant"]
assert statuses and statuses[-1] == "done" and created, (statuses, [e["type"] for e in events])
assistant1 = created[0]["payload"]["message"]
assert assistant1["content"].strip() and assistant1["metadata"]["model"] == settings.llm_model, assistant1
with engine.connect() as conn:
    usage = conn.execute(
        text("SELECT model_id FROM usage_records WHERE conversation_id = :cid"), {"cid": CID}
    ).fetchall()
    assert [str(u[0]) for u in usage] == [MID], usage  # fallback 到好模型
print("OK   Router fallback → good model, reply:", assistant1["content"][:40])

# 6) 会话级模型覆盖（PATCH conversation.model_id）
req("PATCH", f"/v1/conversations/{CID}", {"model_id": MID}, token=TOKEN, expect=200)
req("POST", f"/v1/conversations/{CID}/messages", {"content": "再回答一次：2+2等于几"}, token=TOKEN, expect=202)
events = wait_turn(ws, CID)
created = [e for e in events if e["type"] == "message.created" and e["payload"]["message"]["role"] == "assistant"]
assert created and created[0]["payload"]["message"]["seq"] == 4, created
assistant2 = created[0]["payload"]["message"]
assert assistant2["content"].strip()
with engine.connect() as conn:
    usage = conn.execute(
        text("SELECT model_id FROM usage_records WHERE conversation_id = :cid ORDER BY created_at"), {"cid": CID}
    ).fetchall()
    assert [str(u[0]) for u in usage] == [MID, MID], usage
print("OK   conversation model override")

# 7) Regenerate：移除旧助手消息并重新生成（结果经 WS 推送）
before = req("GET", f"/v1/conversations/{CID}/messages", token=TOKEN, expect=200)
old_assistant = [m for m in before if m["role"] == "assistant"][-1]
regen = req("POST", f"/v1/conversations/{CID}/messages/{old_assistant['id']}/regenerate", token=TOKEN, expect=202)
assert regen["id"] == old_assistant["id"], regen
events = wait_turn(ws, CID)
created = [e for e in events if e["type"] == "message.created" and e["payload"]["message"]["role"] == "assistant"]
assert created, [e["type"] for e in events]
new_assistant = created[0]["payload"]["message"]
assert new_assistant["id"] != old_assistant["id"] and new_assistant["content"].strip(), new_assistant
after = req("GET", f"/v1/conversations/{CID}/messages", token=TOKEN, expect=200)
assert all(m["id"] != old_assistant["id"] for m in after), "旧助手消息应被移除"
assert [m["seq"] for m in after] == [1, 2, 3, 4], after
bad = req("POST", f"/v1/conversations/{CID}/messages/{old_assistant['id']}/regenerate", token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad
user_msg = [m for m in after if m["role"] == "user"][0]
bad = req("POST", f"/v1/conversations/{CID}/messages/{user_msg['id']}/regenerate", token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
with engine.connect() as conn:
    usage = conn.execute(
        text("SELECT model_id FROM usage_records WHERE conversation_id = :cid ORDER BY created_at"), {"cid": CID}
    ).fetchall()
    assert len(usage) == 3 and all(str(u[0]) == MID for u in usage), usage
print("OK   regenerate:", new_assistant["content"][:40])
ws.close()

# 8) 清理：清空绑定、删除模型与供应商（级联）
cleared = req("PUT", "/v1/model-bindings", {"bindings": []}, token=TOKEN, expect=200)
assert cleared == [], cleared
req("DELETE", f"/v1/models/{MID}", token=TOKEN, expect=204)
req("DELETE", f"/v1/models/{MID_BAD}", token=TOKEN, expect=204)
req("DELETE", f"/v1/providers/{PID}", token=TOKEN, expect=204)
req("DELETE", f"/v1/providers/{PID_BAD}", token=TOKEN, expect=204)
left = req("GET", "/v1/providers", token=TOKEN, expect=200)
assert all(not (p.get("label") or "").startswith("G-") for p in left), left

print("ALL EPIC G CHECKS PASSED")
PY

echo ">>> Epic G 验收完成 ✅"
