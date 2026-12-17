#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic D 验收：会话 / 消息 / 幂等 / seq 分配 / 游标分页 / Outbox 事件
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint1-D-verify.sh

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
cd "$BACKEND"

[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -q -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

echo ">>> 启动服务进行 Epic D 验收 ..."
# 关闭模型配置，避免后台 Agent 回合干扰 D 阶段的消息序号断言（Epic E 由 sprint1-E-verify.sh 覆盖）
LLM_ENABLED=false LLM_BASE_URL="" LLM_API_KEY="" LLM_MODEL="" uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_D.log 2>&1 &
UVPID=$!
trap 'kill "$UVPID" 2>/dev/null || true' EXIT
sleep 3

python - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8000"
USER = os.environ.get("SMOKE_USER", "allroad")
PASS = os.environ.get("SMOKE_PASS", "allroad-test-pass")


def req(method, path, body=None, token=None, headers=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = dict(headers or {})
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    if token:
        hdrs["Authorization"] = "Bearer " + token
    request = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        resp = urllib.request.urlopen(request, timeout=10)
        code, raw = resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        code, raw = exc.code, exc.read().decode()
    except Exception as exc:  # noqa: BLE001
        print("REQUEST ERROR", method, path, exc)
        sys.exit(1)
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
H = {"Authorization": "Bearer " + TOKEN}

# 1) 新建会话（带标题）+ 默认标题
conv = req("POST", "/v1/conversations", {"title": "D-验收会话"}, token=TOKEN, expect=201)
assert conv["title"] == "D-验收会话" and conv["agent_id"] is None and conv["model_id"] is None, conv
CID = conv["id"]
conv2 = req("POST", "/v1/conversations", None, token=TOKEN, expect=201)
assert conv2["title"] == "新会话", conv2
conv3 = req("POST", "/v1/conversations", {"title": "D-验收-第二页"}, token=TOKEN, expect=201)

# 2) 详情 / 404 / PATCH / 非法 PATCH
req("GET", f"/v1/conversations/{CID}", token=TOKEN, expect=200)
nf = req("GET", f"/v1/conversations/{uuid.uuid4()}", token=TOKEN, expect=404)
assert nf["code"] == "RESOURCE_NOT_FOUND", nf
patched = req("PATCH", f"/v1/conversations/{CID}", {"title": "D-验收-改名"}, token=TOKEN, expect=200)
assert patched["title"] == "D-验收-改名", patched
bad = req("PATCH", f"/v1/conversations/{CID}", {"title": None}, token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
# 不存在的 agent_id → 404
bad = req("POST", "/v1/conversations", {"agent_id": str(uuid.uuid4())}, token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad

# 3) 游标分页：limit=1 翻页，两页 id 不重复
page1 = req("GET", "/v1/conversations?limit=1", token=TOKEN, expect=200)
assert len(page1["items"]) == 1 and page1["next_cursor"], page1
assert page1["items"][0]["id"] == CID, "最近更新的会话应排第一"
page2 = req("GET", f"/v1/conversations?limit=1&cursor={page1['next_cursor']}", token=TOKEN, expect=200)
assert page2["items"][0]["id"] != page1["items"][0]["id"], page2
bad = req("GET", "/v1/conversations?cursor=not-a-cursor", token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad

# 4) 发送消息 + 幂等
key = str(uuid.uuid4())
m1 = req("POST", f"/v1/conversations/{CID}/messages", {"content": "你好 D1"},
         token=TOKEN, headers={"Idempotency-Key": key}, expect=202)
assert m1["seq"] == 1 and m1["role"] == "user" and m1["conversation_id"] == CID, m1
# 同键同体 → 重放首次结果（同 id、同 seq）
m1_replay = req("POST", f"/v1/conversations/{CID}/messages", {"content": "你好 D1"},
                token=TOKEN, headers={"Idempotency-Key": key}, expect=202)
assert m1_replay["id"] == m1["id"] and m1_replay["seq"] == 1, m1_replay
# 同键不同体 → 409 CONFLICT_IDEMPOTENCY
conflict = req("POST", f"/v1/conversations/{CID}/messages", {"content": "内容变了"},
               token=TOKEN, headers={"Idempotency-Key": key}, expect=409)
assert conflict["code"] == "CONFLICT_IDEMPOTENCY", conflict
# 非法幂等键（非 UUID）→ 422
bad = req("POST", f"/v1/conversations/{CID}/messages", {"content": "x"},
          token=TOKEN, headers={"Idempotency-Key": "not-a-uuid"}, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
# 空内容 → 422
bad = req("POST", f"/v1/conversations/{CID}/messages", {"content": ""}, token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad

# 5) 后续消息：seq 递增 + reply_to
m2 = req("POST", f"/v1/conversations/{CID}/messages", {"content": "第二条"}, token=TOKEN, expect=202)
assert m2["seq"] == 2, m2
m3 = req("POST", f"/v1/conversations/{CID}/messages",
         {"content": "引用第一条", "reply_to": m1["id"]}, token=TOKEN, expect=202)
assert m3["seq"] == 3 and m3["metadata"].get("reply_to") == m1["id"], m3
bad = req("POST", f"/v1/conversations/{CID}/messages",
          {"content": "引用不存在", "reply_to": str(uuid.uuid4())}, token=TOKEN, expect=404)
assert bad["code"] == "RESOURCE_NOT_FOUND", bad

# 6) 历史消息：全量 / after_seq 增量 / limit / 非法参数
msgs = req("GET", f"/v1/conversations/{CID}/messages", token=TOKEN, expect=200)
assert [m["seq"] for m in msgs] == [1, 2, 3], msgs
delta = req("GET", f"/v1/conversations/{CID}/messages?after_seq=1", token=TOKEN, expect=200)
assert [m["seq"] for m in delta] == [2, 3], delta
one = req("GET", f"/v1/conversations/{CID}/messages?after_seq=0&limit=1", token=TOKEN, expect=200)
assert [m["seq"] for m in one] == [1], one
bad = req("GET", f"/v1/conversations/{CID}/messages?limit=0", token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad

# 7) DB 断言：消息落库、event_log Outbox、event_seq 递增、幂等记录
from sqlalchemy import create_engine, text

from app.config import get_settings

engine = create_engine(get_settings().database_url)
with engine.connect() as conn:
    rows = conn.execute(
        text("SELECT seq, role FROM messages WHERE conversation_id = :cid ORDER BY seq"),
        {"cid": CID},
    ).fetchall()
    assert [(r[0], r[1]) for r in rows] == [(1, "user"), (2, "user"), (3, "user")], rows
    events = conn.execute(
        text("SELECT seq, type, payload FROM event_log WHERE user_id = (SELECT id FROM users WHERE username = :u) "
             "AND payload->>'conversation_id' = :cid AND type = 'message.created' ORDER BY seq"),
        {"u": USER, "cid": CID},
    ).fetchall()
    assert len(events) == 3 and all(e[1] == "message.created" for e in events), events
    assert [e[0] for e in events] == sorted(e[0] for e in events), "event_log.seq 必须单调递增"
    msg_ids = {e[2]["message"]["id"] for e in events}
    assert msg_ids == {m1["id"], m2["id"], m3["id"]}, msg_ids
    user_event_seq = conn.execute(
        text("SELECT event_seq FROM users WHERE username = :u"), {"u": USER}
    ).scalar()
    assert user_event_seq >= events[-1][0], (user_event_seq, events[-1][0])
    idem = conn.execute(
        text("SELECT request_hash, status_code FROM idempotency_keys WHERE key = :k"), {"k": key}
    ).fetchone()
    assert idem is not None and idem[1] == 202, idem
    conv_updated = conn.execute(
        text("SELECT updated_at FROM conversations WHERE id = :cid"), {"cid": CID}
    ).scalar()
    assert conv_updated is not None

print("ALL EPIC D CHECKS PASSED")
PY

echo ">>> Epic D 验收完成 ✅"
