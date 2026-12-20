#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic I 验收：Agents CRUD（列表/搜索/收藏/技能关联/默认模型/params）、
# 智能体提示词与默认模型在真实对话中生效
# 前置：backend/.env 已配置 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL（复用为验收凭据）
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint1-I-verify.sh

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

STARTED_UVICORN=0
if ! curl -sf http://127.0.0.1:8000/healthz >/dev/null 2>&1; then
  echo ">>> 启动服务进行 Epic I 验收 ..."
  uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_I.log 2>&1 &
  UVPID=$!
  STARTED_UVICORN=1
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


tokens = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
TOKEN = tokens["access_token"]

with engine.connect() as conn:
    OWNER_ID = str(
        conn.execute(text("SELECT id FROM users WHERE username = :u"), {"u": USER}).scalar()
    )

# 0) 清理历史遗留（I- 验收前缀的智能体、供应商、模型与测试技能）
for a in req("GET", "/v1/agents", token=TOKEN, expect=200):
    if a["name"].startswith("I-验收-"):
        req("DELETE", f"/v1/agents/{a['id']}", token=TOKEN, expect=204)
for p in req("GET", "/v1/providers", token=TOKEN, expect=200):
    if (p.get("label") or "").startswith("I-验收-"):
        req("DELETE", f"/v1/providers/{p['id']}", token=TOKEN, expect=204)
with engine.connect() as conn:
    conn.execute(text("DELETE FROM skills WHERE owner_user_id = :uid AND name LIKE 'I-验收-%'"), {"uid": OWNER_ID})
    conn.commit()

# 1) 准备：临时 skill（Skills CRUD 属 Epic J，这里直接入库）与临时 provider/model
SKILL_ID = str(uuid.uuid4())
with engine.connect() as conn:
    conn.execute(
        text("INSERT INTO skills (id, owner_user_id, name, system_prompt) VALUES (:id, :uid, 'I-验收-skill', '技能提示')"),
        {"id": SKILL_ID, "uid": OWNER_ID},
    )
    conn.commit()

p = req("POST", "/v1/providers", {
    "type": "openai_compatible", "label": "I-验收-agnes",
    "base_url": settings.llm_base_url, "credentials": settings.llm_api_key,
}, token=TOKEN, expect=201)
PID = p["id"]
m = req("POST", "/v1/models", {
    "provider_id": PID, "model_key": settings.llm_model, "display_name": "I-验收模型", "capabilities": ["chat"],
}, token=TOKEN, expect=201)
MID = m["id"]

# 2) 创建：最小字段 + 默认值
a1 = req("POST", "/v1/agents", {"name": "I-验收-最小", "system_prompt": "你是验收助手"}, token=TOKEN, expect=201)
A1 = a1["id"]
assert a1["name"] == "I-验收-最小" and a1["system_prompt"] == "你是验收助手", a1
assert a1["enabled"] is True and a1["examples"] == [] and a1["tool_allowlist"] == []
assert a1["kb_connector_ids"] == [] and a1["params"] == {} and a1["skill_ids"] == []
assert a1["default_model_id"] is None and a1["icon"] is None, a1

# 3) 创建：全字段（含示例、工具白名单、默认模型、params、技能关联、收藏）
a2 = req("POST", "/v1/agents", {
    "name": "I-验收-全量",
    "icon": "🤖",
    "description": "全字段验收智能体",
    "system_prompt": "你只输出大写英文单词 PONG_AGENT，不要输出其他内容。",
    "tone": "简洁",
    "opening": "你好，我是验收助手",
    "examples": [
        {"title": "示例二", "user": "ping", "assistant": "PONG_AGENT", "enabled": True, "order": 2},
        {"title": "示例一", "user": "hi", "assistant": "PONG_AGENT", "enabled": False, "order": 1},
    ],
    "tool_allowlist": ["web_search"],
    "kb_connector_ids": [str(uuid.uuid4())],
    "default_model_id": MID,
    "params": {"temperature": 0.0, "ctx_len": 8000, "stream": True},
    "skill_ids": [SKILL_ID],
    "enabled": True,
}, token=TOKEN, expect=201)
A2 = a2["id"]
assert a2["icon"] == "🤖" and a2["tone"] == "简洁" and a2["opening"].startswith("你好"), a2
assert len(a2["examples"]) == 2 and a2["examples"][0]["order"] == 2, a2
assert a2["tool_allowlist"] == ["web_search"] and len(a2["kb_connector_ids"]) == 1, a2
assert a2["default_model_id"] == MID and a2["params"]["temperature"] == 0.0, a2
assert a2["skill_ids"] == [SKILL_ID], a2

# 4) 校验：重名 409、非法模型/技能 404、缺字段 422
dup = req("POST", "/v1/agents", {"name": "I-验收-全量", "system_prompt": "x"}, token=TOKEN, expect=409)
assert dup["code"] == "CONFLICT", dup
bad = req("POST", "/v1/agents", {
    "name": "I-验收-坏模型", "system_prompt": "x", "default_model_id": str(uuid.uuid4()),
}, token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad
bad = req("POST", "/v1/agents", {
    "name": "I-验收-坏技能", "system_prompt": "x", "skill_ids": [str(uuid.uuid4())],
}, token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad
bad = req("POST", "/v1/agents", {"name": "", "system_prompt": "x"}, token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad

# 5) 列表 / 搜索 / scope
all_agents = req("GET", "/v1/agents", token=TOKEN, expect=200)
ids = {a["id"] for a in all_agents}
assert {A1, A2} <= ids, ids
mine = req("GET", "/v1/agents?scope=mine", token=TOKEN, expect=200)
assert {A1, A2} <= {a["id"] for a in mine}
found = req("GET", "/v1/agents?q=" + urllib.parse.quote("全字段"), token=TOKEN, expect=200)
assert any(a["id"] == A2 for a in found) and all(a["id"] != A1 for a in found), found
found = req("GET", "/v1/agents?q=" + urllib.parse.quote("最小"), token=TOKEN, expect=200)
assert any(a["id"] == A1 for a in found) and all(a["id"] != A2 for a in found), found

# 6) 详情 / 收藏（幂等 + favorite 过滤）
got = req("GET", f"/v1/agents/{A2}", token=TOKEN, expect=200)
assert got["skill_ids"] == [SKILL_ID] and got["default_model_id"] == MID, got
req("POST", f"/v1/agents/{A2}/favorite", token=TOKEN, expect=204)
req("POST", f"/v1/agents/{A2}/favorite", token=TOKEN, expect=204)  # 幂等
fav = req("GET", "/v1/agents?favorite=true", token=TOKEN, expect=200)
assert [a["id"] for a in fav] == [A2], fav
nonfav = req("GET", "/v1/agents?favorite=false", token=TOKEN, expect=200)
assert A2 not in {a["id"] for a in nonfav} and A1 in {a["id"] for a in nonfav}
req("DELETE", f"/v1/agents/{A2}/favorite", token=TOKEN, expect=204)
assert req("GET", "/v1/agents?favorite=true", token=TOKEN, expect=200) == []
req("DELETE", f"/v1/agents/{A2}/favorite", token=TOKEN, expect=204)  # 幂等

# 7) 编辑：部分更新、清空技能、清空可空字段、校验
patched = req("PATCH", f"/v1/agents/{A1}", {
    "description": "已更新简介", "params": {"temperature": 0.2}, "tone": None,
}, token=TOKEN, expect=200)
assert patched["description"] == "已更新简介" and patched["params"] == {"temperature": 0.2}, patched
patched = req("PATCH", f"/v1/agents/{A2}", {"skill_ids": [], "enabled": False}, token=TOKEN, expect=200)
assert patched["skill_ids"] == [] and patched["enabled"] is False, patched
patched = req("PATCH", f"/v1/agents/{A2}", {"skill_ids": [SKILL_ID], "enabled": True}, token=TOKEN, expect=200)
assert patched["skill_ids"] == [SKILL_ID] and patched["enabled"] is True, patched
bad = req("PATCH", f"/v1/agents/{A2}", {"name": "I-验收-最小"}, token=TOKEN, expect=409)
assert bad["code"] == "CONFLICT", bad
bad = req("PATCH", f"/v1/agents/{A2}", {"default_model_id": str(uuid.uuid4())}, token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad
bad = req("PATCH", f"/v1/agents/{A2}", {"skill_ids": [str(uuid.uuid4())]}, token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad
bad = req("PATCH", f"/v1/agents/{A2}", {"name": None}, token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
req("GET", f"/v1/agents/{uuid.uuid4()}", token=TOKEN, expect=404)

# 8) 真实对话：会话绑定智能体 → 注入 system_prompt/examples/temperature + 默认模型生效
conv = req("POST", "/v1/conversations", {
    "title": "I-验收-对话-" + uuid.uuid4().hex[:6], "agent_id": A2,
}, token=TOKEN, expect=201)
CID = conv["id"]
assert conv["agent_id"] == A2 and conv["model_id"] is None, conv
ws = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_event_seq()}", open_timeout=10)
req("POST", f"/v1/conversations/{CID}/messages", {"content": "ping"}, token=TOKEN, expect=202)
events = wait_turn(ws, CID)
ws.close()
statuses = [e["payload"]["status"] for e in events if e["type"] == "agent.status"]
created = [e for e in events if e["type"] == "message.created" and e["payload"]["message"]["role"] == "assistant"]
assert statuses and statuses[-1] == "done" and created, (statuses, [e["type"] for e in events])
assistant = created[0]["payload"]["message"]
assert "PONG_AGENT" in assistant["content"].upper(), assistant
assert assistant["metadata"]["model"] == settings.llm_model, assistant
with engine.connect() as conn:
    usage = conn.execute(
        text("SELECT model_id FROM usage_records WHERE conversation_id = :cid ORDER BY created_at DESC LIMIT 1"),
        {"cid": CID},
    ).scalar()
    assert str(usage) == MID, f"应使用智能体默认模型 {MID}，实际 {usage}"
print("OK   智能体提示词/默认模型生效，回复:", assistant["content"][:60])

# 9) 删除：级联清理 agent_skills / favorites，删除后 404
req("POST", f"/v1/agents/{A2}/favorite", token=TOKEN, expect=204)
req("DELETE", f"/v1/agents/{A2}", token=TOKEN, expect=204)
req("GET", f"/v1/agents/{A2}", token=TOKEN, expect=404)
with engine.connect() as conn:
    left_links = conn.execute(text("SELECT count(*) FROM agent_skills WHERE agent_id = :id"), {"id": A2}).scalar()
    left_fav = conn.execute(text("SELECT count(*) FROM user_agent_favorites WHERE agent_id = :id"), {"id": A2}).scalar()
    assert left_links == 0 and left_fav == 0, (left_links, left_fav)
req("DELETE", f"/v1/agents/{A1}", token=TOKEN, expect=204)
req("DELETE", f"/v1/agents/{A1}", token=TOKEN, expect=404)

# 10) 清理临时 provider/model/skill
req("DELETE", f"/v1/models/{MID}", token=TOKEN, expect=204)
req("DELETE", f"/v1/providers/{PID}", token=TOKEN, expect=204)
with engine.connect() as conn:
    conn.execute(text("DELETE FROM skills WHERE id = :id"), {"id": SKILL_ID})
    conn.commit()

print("ALL EPIC I CHECKS PASSED")
PY

echo ">>> Epic I 验收完成 ✅"
