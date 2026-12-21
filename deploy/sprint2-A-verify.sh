#!/usr/bin/env bash
set -euo pipefail
# AllRoad 整改第一批（P0）验收：登出吊销、Cookie 双模式、参数校验、停止生成、会话删除
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint2-A-verify.sh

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
  echo ">>> 启动服务进行 P0 验收 ..."
  uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_p0.log 2>&1 &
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


def req(method, path, body=None, token=None, headers=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = dict(headers or {})
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    if token:
        hdrs["Authorization"] = "Bearer " + token
    request = urllib.request.Request(BASE + path, data=data, headers=hdrs, method=method)
    try:
        resp = urllib.request.urlopen(request, timeout=25)
        code, raw, resp_headers = resp.status, resp.read().decode(), resp.headers
    except urllib.error.HTTPError as exc:
        code, raw, resp_headers = exc.code, exc.read().decode(), exc.headers
    try:
        obj = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        obj = {}
    if expect is not None and code != expect:
        print("FAIL", method, path, "expect", expect, "got", code, raw[:300])
        sys.exit(1)
    print("OK  ", method, path, code)
    return obj, resp_headers


def cookie_from_headers(headers):
    raw = headers.get("Set-Cookie", "")
    if "allroad_refresh=" not in raw:
        return None, raw
    value = raw.split("allroad_refresh=", 1)[1].split(";", 1)[0]
    return value, raw


def wait_events(ws, cid, until_types, timeout=30):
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
        if ev.get("type") == "conversation.deleted" and ev.get("payload", {}).get("conversation_id") == cid:
            return events
        if ev.get("type") == "agent.status" and ev.get("payload", {}).get("conversation_id") == cid:
            if ev["payload"].get("status") in ("done", "error", "canceled"):
                return events
        elif ev.get("type") in until_types and ev.get("payload", {}).get("conversation_id") == cid:
            return events
    return events


def max_event_seq():
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT COALESCE(MAX(seq), 0) FROM event_log WHERE user_id = (SELECT id FROM users WHERE username = :u)"),
            {"u": USER},
        ).scalar()


def cleanup():
    with engine.begin() as conn:
        uid = conn.execute(text("SELECT id FROM users WHERE username = :u"), {"u": USER}).scalar()
        cids = [
            r[0]
            for r in conn.execute(
                text("SELECT id FROM conversations WHERE user_id = :u AND title LIKE 'P0-验收-%'"), {"u": uid}
            )
        ]
        for cid in cids:
            conn.execute(text("DELETE FROM usage_records WHERE conversation_id = :cid"), {"cid": cid})
            conn.execute(text("DELETE FROM event_log WHERE payload->>'conversation_id' = :cid"), {"cid": str(cid)})
            conn.execute(text("DELETE FROM messages WHERE conversation_id = :cid"), {"cid": cid})
            conn.execute(text("DELETE FROM conversations WHERE id = :cid"), {"cid": cid})
        conn.execute(
            text("DELETE FROM agents WHERE owner_user_id = :u AND name LIKE 'P0-验收-%'"), {"u": uid}
        )


cleanup()

# 1) bearer 模式：登录 → 登出 → 旧 refresh_token 失效
tokens, _ = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
assert tokens["refresh_token"], tokens
old_rt = tokens["refresh_token"]
req("POST", "/v1/auth/logout", {"refresh_token": old_rt}, expect=204)
req("POST", "/v1/auth/refresh", {"refresh_token": old_rt}, expect=401)
req("POST", "/v1/auth/logout", {"refresh_token": "not-a-token"}, expect=204)  # 幂等
print("OK   bearer 登出吊销 refresh_token")

# 2) cookie 模式：登录下发 HttpOnly/Secure/SameSite=Strict Cookie，响应不含 refresh_token
tokens_c, hdrs = req(
    "POST",
    "/v1/auth/login",
    {"username": USER, "password": PASS, "remember_me": False, "token_mode": "cookie"},
    expect=200,
)
assert tokens_c["refresh_token"] is None and tokens_c["access_token"], tokens_c
cookie, raw_cookie = cookie_from_headers(hdrs)
assert cookie, raw_cookie
assert "HttpOnly" in raw_cookie and "Secure" in raw_cookie and "samesite=strict" in raw_cookie.lower(), raw_cookie
assert "Path=/v1/auth" in raw_cookie, raw_cookie
print("OK   cookie 登录：Set-Cookie 属性正确")
# 缺少请求校验头 → 403
req("POST", "/v1/auth/refresh", None, headers={"Cookie": f"allroad_refresh={cookie}"}, expect=403)
# 带校验头刷新 → 新 access + 轮换 Cookie
refreshed, hdrs2 = req(
    "POST",
    "/v1/auth/refresh",
    None,
    headers={"Cookie": f"allroad_refresh={cookie}", "X-Requested-With": "allroad-web"},
    expect=200,
)
assert refreshed["refresh_token"] is None and refreshed["access_token"], refreshed
cookie2, raw2 = cookie_from_headers(hdrs2)
assert cookie2 and cookie2 != cookie, raw2
# 用新 Cookie 登出 → 再刷新失败
req("POST", "/v1/auth/logout", None, headers={"Cookie": f"allroad_refresh={cookie2}", "X-Requested-With": "allroad-web"}, expect=204)
req("POST", "/v1/auth/refresh", None, headers={"Cookie": f"allroad_refresh={cookie2}", "X-Requested-With": "allroad-web"}, expect=401)
print("OK   cookie 刷新轮换 + 登出吊销")

# 3) 参数校验：temperature 必须在 0~2
tokens, _ = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
TOKEN = tokens["access_token"]
for bad_params in ({"temperature": 5}, {"temperature": -0.1}, {"ctx_len": 0}, {"stream": "yes"}):
    bad, _ = req(
        "POST", "/v1/agents",
        {"name": "P0-验收-非法", "system_prompt": "x", "params": bad_params},
        token=TOKEN, expect=422,
    )
    assert bad["code"] == "VALIDATION_ERROR", bad
good, _ = req(
    "POST", "/v1/agents",
    {"name": "P0-验收-合法", "system_prompt": "x", "params": {"temperature": 2, "ctx_len": 4096, "stream": True}},
    token=TOKEN, expect=201,
)
bad, _ = req("PATCH", f"/v1/agents/{good['id']}", {"params": {"temperature": 3}}, token=TOKEN, expect=422)
assert bad["code"] == "VALIDATION_ERROR", bad
req("DELETE", f"/v1/agents/{good['id']}", token=TOKEN, expect=204)
print("OK   智能体 params 校验（0~2）")

# 4) 停止生成：长回复中途停止 → agent.status=canceled，随后可正常继续生成
conv, _ = req("POST", "/v1/conversations", {"title": "P0-验收-停止-" + uuid.uuid4().hex[:6]}, token=TOKEN, expect=201)
CID = conv["id"]
ws = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_event_seq()}", open_timeout=10)
req("POST", f"/v1/conversations/{CID}/messages",
    {"content": "请写一篇约 3000 字的文章，主题是春天的西湖，分段详细描述。"}, token=TOKEN, expect=202)
time.sleep(0.3)
req("POST", f"/v1/conversations/{CID}/stop", token=TOKEN, expect=202)
events = wait_events(ws, CID, {"agent.status"}, timeout=20)
canceled = [e for e in events if e["type"] == "agent.status" and e["payload"].get("status") == "canceled"]
assert canceled, [e.get("type") for e in events]
print("OK   停止生成 → agent.status=canceled")
# 取消标记不污染下一轮
req("POST", f"/v1/conversations/{CID}/messages", {"content": "只回复：OK"}, token=TOKEN, expect=202)
events2 = wait_events(ws, CID, {"agent.status"}, timeout=45)
done = [e for e in events2 if e["type"] == "agent.status" and e["payload"].get("status") == "done"]
assert done, [e.get("type") for e in events2]
print("OK   停止后可正常继续生成")
ws.close()

# 5) 会话删除：204 → 404，广播 conversation.deleted，消息级联清理
ws = ws_connect(f"{WS_BASE}/v1/stream?token={urllib.parse.quote(TOKEN, safe='')}&cursor={max_event_seq()}", open_timeout=10)
req("DELETE", f"/v1/conversations/{CID}", token=TOKEN, expect=204)
req("GET", f"/v1/conversations/{CID}", token=TOKEN, expect=404)
events = wait_events(ws, CID, {"conversation.deleted"}, timeout=8)
assert any(e["type"] == "conversation.deleted" for e in events), [e.get("type") for e in events]
ws.close()
with engine.connect() as conn:
    left = conn.execute(text("SELECT count(*) FROM messages WHERE conversation_id = :cid"), {"cid": CID}).scalar()
    assert left == 0, left
req("DELETE", f"/v1/conversations/{CID}", token=TOKEN, expect=404)
print("OK   会话删除 + conversation.deleted 广播 + 消息级联")

cleanup()
print("ALL P0 CHECKS PASSED")
PY

echo ">>> 第一批（P0）验收完成 ✅"
