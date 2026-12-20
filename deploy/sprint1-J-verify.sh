#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic J 验收：Skills CRUD（列表/重名校验/模型归属校验/部分更新）、
# 与 Agents 的技能关联（skill_ids）及删除级联
# 前置：backend/.env 已配置 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint1-J-verify.sh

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
  echo ">>> 启动服务进行 Epic J 验收 ..."
  uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_J.log 2>&1 &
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
import urllib.error
import urllib.request
import uuid

from sqlalchemy import create_engine, text

from app.config import get_settings

BASE = "http://127.0.0.1:8000"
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


tokens = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
TOKEN = tokens["access_token"]

# 0) 清理历史遗留（J- 验收前缀的技能/智能体/供应商）
for s in req("GET", "/v1/skills", token=TOKEN, expect=200):
    if s["name"].startswith("J-验收-"):
        req("DELETE", f"/v1/skills/{s['id']}", token=TOKEN, expect=204)
for a in req("GET", "/v1/agents", token=TOKEN, expect=200):
    if a["name"].startswith("J-验收-"):
        req("DELETE", f"/v1/agents/{a['id']}", token=TOKEN, expect=204)
for p in req("GET", "/v1/providers", token=TOKEN, expect=200):
    if (p.get("label") or "").startswith("J-验收-"):
        req("DELETE", f"/v1/providers/{p['id']}", token=TOKEN, expect=204)

# 1) 准备临时 provider/model（用于 model_id 归属校验）
p = req("POST", "/v1/providers", {
    "type": "openai_compatible", "label": "J-验收-agnes",
    "base_url": settings.llm_base_url, "credentials": settings.llm_api_key,
}, token=TOKEN, expect=201)
PID = p["id"]
m = req("POST", "/v1/models", {
    "provider_id": PID, "model_key": settings.llm_model, "display_name": "J-验收模型", "capabilities": ["chat"],
}, token=TOKEN, expect=201)
MID = m["id"]

# 2) 创建：最小字段 + 默认值
s1 = req("POST", "/v1/skills", {"name": "J-验收-最小", "system_prompt": "技能提示"}, token=TOKEN, expect=201)
S1 = s1["id"]
assert s1["name"] == "J-验收-最小" and s1["system_prompt"] == "技能提示", s1
assert s1["enabled"] is True and s1["examples"] == [] and s1["tool_allowlist"] == []
assert s1["kb_connector_ids"] == [] and s1["model_id"] is None and s1["description"] is None, s1

# 3) 创建：全字段
s2 = req("POST", "/v1/skills", {
    "name": "J-验收-全量",
    "description": "全字段技能",
    "system_prompt": "你是翻译技能",
    "examples": [{"title": "中译英", "user": "你好", "assistant": "Hello", "enabled": True, "order": 1}],
    "tool_allowlist": ["web_search", "kb_retrieve"],
    "kb_connector_ids": [str(uuid.uuid4())],
    "model_id": MID,
    "enabled": True,
}, token=TOKEN, expect=201)
S2 = s2["id"]
assert s2["description"] == "全字段技能" and s2["model_id"] == MID, s2
assert s2["tool_allowlist"] == ["web_search", "kb_retrieve"] and len(s2["kb_connector_ids"]) == 1, s2
assert len(s2["examples"]) == 1 and s2["examples"][0]["assistant"] == "Hello", s2

# 4) 校验：重名 409、非法模型 404、缺字段 422
dup = req("POST", "/v1/skills", {"name": "J-验收-全量", "system_prompt": "x"}, token=TOKEN, expect=409)
assert dup["code"] == "CONFLICT", dup
bad = req("POST", "/v1/skills", {
    "name": "J-验收-坏模型", "system_prompt": "x", "model_id": str(uuid.uuid4()),
}, token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad
bad = req("POST", "/v1/skills", {"name": "", "system_prompt": "x"}, token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad

# 5) 列表 / scope
all_skills = req("GET", "/v1/skills", token=TOKEN, expect=200)
ids = {s["id"] for s in all_skills}
assert {S1, S2} <= ids, ids
mine = req("GET", "/v1/skills?scope=mine", token=TOKEN, expect=200)
assert {S1, S2} <= {s["id"] for s in mine}

# 6) 编辑：部分更新 / 清空可空字段 / 重名 / 非法模型 / null 规则
patched = req("PATCH", f"/v1/skills/{S1}", {
    "description": "已更新", "examples": [{"user": "a", "assistant": "b", "order": 2}],
}, token=TOKEN, expect=200)
assert patched["description"] == "已更新" and patched["examples"][0]["order"] == 2, patched
patched = req("PATCH", f"/v1/skills/{S2}", {"model_id": None, "description": None}, token=TOKEN, expect=200)
assert patched["model_id"] is None and patched["description"] is None, patched
bad = req("PATCH", f"/v1/skills/{S2}", {"name": "J-验收-最小"}, token=TOKEN, expect=409)
assert bad["code"] == "CONFLICT", bad
bad = req("PATCH", f"/v1/skills/{S2}", {"model_id": str(uuid.uuid4())}, token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad
bad = req("PATCH", f"/v1/skills/{S2}", {"system_prompt": None}, token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
req("PATCH", f"/v1/skills/{S1}", {"name": "J-验收-最小-改"}, token=TOKEN, expect=200)

# 7) 与 Agents 关联：agent.skill_ids 引用技能；删除技能后关联自动清理
agent = req("POST", "/v1/agents", {
    "name": "J-验收-关联智能体", "system_prompt": "x", "skill_ids": [S1, S2],
}, token=TOKEN, expect=201)
AID = agent["id"]
assert set(agent["skill_ids"]) == {S1, S2}, agent
got = req("GET", f"/v1/agents/{AID}", token=TOKEN, expect=200)
assert set(got["skill_ids"]) == {S1, S2}, got
req("DELETE", f"/v1/skills/{S2}", token=TOKEN, expect=204)
got = req("GET", f"/v1/agents/{AID}", token=TOKEN, expect=200)
assert got["skill_ids"] == [S1], got
req("DELETE", f"/v1/skills/{S2}", token=TOKEN, expect=404)
with engine.connect() as conn:
    left = conn.execute(text("SELECT count(*) FROM agent_skills WHERE skill_id = :id"), {"id": S2}).scalar()
    assert left == 0, left

# 8) 清理
req("DELETE", f"/v1/agents/{AID}", token=TOKEN, expect=204)
req("DELETE", f"/v1/skills/{S1}", token=TOKEN, expect=204)
req("GET", "/v1/skills", token=TOKEN, expect=200)
req("DELETE", f"/v1/models/{MID}", token=TOKEN, expect=204)
req("DELETE", f"/v1/providers/{PID}", token=TOKEN, expect=204)
left_skills = [s for s in req("GET", "/v1/skills", token=TOKEN, expect=200) if s["name"].startswith("J-验收-")]
assert left_skills == [], left_skills

print("ALL EPIC J CHECKS PASSED")
PY

echo ">>> Epic J 验收完成 ✅"
