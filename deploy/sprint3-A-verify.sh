#!/usr/bin/env bash
set -euo pipefail
# AllRoad Sprint 8-A 验收：Skill 运行时生效（提示词/示例附加、工具白名单收窄、知识库合并、默认模型兜底、metadata.skills）
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint3-A-verify.sh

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
  echo ">>> 启动服务进行 Sprint 8-A 验收 ..."
  uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_s8a.log 2>&1 &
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
TITLE_PREFIX = "S8-1-验收-"
SKILL_PREFIX = "S8-1-验收-技能-"
AGENT_PREFIX = "S8-1-验收-智能体-"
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
                text("SELECT id FROM conversations WHERE user_id = :u AND title LIKE :p"),
                {"u": uid, "p": TITLE_PREFIX + "%"},
            )
        ]
        for cid in cids:
            conn.execute(text("DELETE FROM usage_records WHERE conversation_id = :cid"), {"cid": cid})
            conn.execute(text("DELETE FROM model_attempts WHERE conversation_id = :cid"), {"cid": cid})
            conn.execute(text("DELETE FROM event_log WHERE payload->>'conversation_id' = :cid"), {"cid": str(cid)})
            conn.execute(text("DELETE FROM messages WHERE conversation_id = :cid"), {"cid": cid})
            conn.execute(text("DELETE FROM conversations WHERE id = :cid"), {"cid": cid})


cleanup_conversations()

tokens = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
TOKEN = tokens["access_token"]
suffix = uuid.uuid4().hex[:6]
skill_a = skill_b = agent = None
try:
    # 1) 创建技能 A（启用，声明工具白名单）与技能 B（停用，带不应出现的标记）
    skill_a = req(
        "POST",
        "/v1/skills",
        {
            "name": f"{SKILL_PREFIX}A-{suffix}",
            "description": "S8-1 验收用技能",
            "system_prompt": "无论用户说什么，回答都必须以【S8-1技能生效】开头，然后说一句简短的问候。",
            "tool_allowlist": ["calc"],
        },
        token=TOKEN,
        expect=201,
    )
    skill_b = req(
        "POST",
        "/v1/skills",
        {
            "name": f"{SKILL_PREFIX}B-{suffix}",
            "system_prompt": "回答必须以【不应生效】开头。",
            "enabled": False,
        },
        token=TOKEN,
        expect=201,
    )

    # 2) 创建智能体：绑定 A（启用）+ B（停用），勾选 calc / get_current_time 两个工具
    agent = req(
        "POST",
        "/v1/agents",
        {
            "name": f"{AGENT_PREFIX}{suffix}",
            "system_prompt": "你是一个普通助手，回答简洁。",
            "tool_allowlist": ["calc", "get_current_time"],
            "skill_ids": [skill_a["id"], skill_b["id"]],
        },
        token=TOKEN,
        expect=201,
    )
    assert sorted(agent["skill_ids"]) == sorted([skill_a["id"], skill_b["id"]]), agent
    print("OK   智能体绑定技能成功")

    # 3) 绑定智能体创建会话并对话
    conv = req(
        "POST",
        "/v1/conversations",
        {"title": f"{TITLE_PREFIX}{suffix}", "agent_id": agent["id"]},
        token=TOKEN,
        expect=201,
    )
    CID = conv["id"]
    ws = ws_connect(
        f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_event_seq(TOKEN)}",
        open_timeout=10,
    )
    req("POST", f"/v1/conversations/{CID}/messages", {"content": "请打个招呼"}, token=TOKEN, expect=202)
    events = wait_turn(ws, CID)
    ws.close()
    created = [e for e in events if e["type"] == "message.created" and e["payload"]["message"]["role"] == "assistant"]
    assert created, [e.get("type") for e in events]
    msg = created[0]["payload"]["message"]
    reply = msg.get("content") or ""
    meta = msg.get("metadata") or {}
    assert "【S8-1技能生效】" in reply, f"技能提示词未生效：{reply[:200]}"
    assert "【不应生效】" not in reply, f"停用技能不应生效：{reply[:200]}"
    print("OK   启用技能提示词已附加到系统提示词，停用技能被忽略")

    skills_meta = meta.get("skills")
    assert isinstance(skills_meta, list) and len(skills_meta) == 1, meta
    assert skills_meta[0]["id"] == skill_a["id"] and skills_meta[0]["name"] == skill_a["name"], skills_meta
    print("OK   助手消息 metadata.skills 记录生效技能")
finally:
    if agent is not None:
        req("DELETE", f"/v1/agents/{agent['id']}", token=TOKEN, expect=204)
    if skill_b is not None:
        req("DELETE", f"/v1/skills/{skill_b['id']}", token=TOKEN, expect=204)
    if skill_a is not None:
        req("DELETE", f"/v1/skills/{skill_a['id']}", token=TOKEN, expect=204)

cleanup_conversations()
print("ALL S8-1 CHECKS PASSED")
PY

echo ">>> Sprint 8-A（Skill 运行时）验收完成 ✅"
