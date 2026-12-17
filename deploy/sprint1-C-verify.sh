#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic C 验收：用户名登录 + 首次初始化(bootstrap) + 刷新轮换 + 设备 + 统一错误结构
# 用法（服务器仓库目录）：SMOKE_USER=allroad SMOKE_PASS=allroad-test-pass bash deploy/sprint1-C-verify.sh

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
cd "$BACKEND"

[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

echo ">>> 启动服务进行 Epic C 验收 ..."
uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_C.log 2>&1 &
UVPID=$!
trap 'kill "$UVPID" 2>/dev/null || true' EXIT
sleep 3

python - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
USER = os.environ.get("SMOKE_USER", "allroad")
PASS = os.environ.get("SMOKE_PASS", "allroad-test-pass")


def req(method, path, body=None, token=None, expect=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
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
        print("FAIL", method, path, "expect", expect, "got", code, raw[:200])
        sys.exit(1)
    print("OK  ", method, path, code)
    return obj


def login(**extra):
    body = {"username": USER, "password": PASS}
    body.update(extra)
    tokens = req("POST", "/v1/auth/login", body, expect=200)
    return tokens["access_token"], tokens["refresh_token"]


# 1) 健康 + 初始化状态
req("GET", "/healthz", expect=200)
status = req("GET", "/v1/auth/bootstrap-status", expect=200)
print("   initialized =", status.get("initialized"))

# 2) 首次初始化（仅在未初始化时）
if not status.get("initialized"):
    req("POST", "/v1/auth/bootstrap", {"username": USER, "password": PASS}, expect=201)
    # 再次初始化应被拒绝（409 CONFLICT）
    again = req("POST", "/v1/auth/bootstrap", {"username": USER, "password": PASS}, expect=409)
    assert again.get("code") == "CONFLICT", again

# 3) 统一错误结构：422 / 404
bad = req("POST", "/v1/auth/login", {"username": USER, "password": PASS, "device_name": "only-name"}, expect=422)
assert bad.get("code") == "VALIDATION_ERROR" and "errors" in (bad.get("details") or {}), bad
bad = req(
    "POST", "/v1/auth/login",
    {"username": USER, "password": PASS, "device_name": "dev", "platform": "windows"}, expect=422,
)
assert bad.get("code") == "VALIDATION_ERROR", bad
nf = req("GET", "/v1/does-not-exist", expect=404)
assert nf.get("code") == "RESOURCE_NOT_FOUND", nf

# 4) 登录（B：不带设备信息，用于验证不被误伤）
access_b, refresh_b = login()
me = req("GET", "/v1/me", token=access_b, expect=200)
assert me.get("username") == USER, me
print("   /me.username =", me.get("username"))

# 5) 登录（A：带设备信息）+ 刷新应继承设备
access_a, refresh_a = login(device_name="smoke-cli", platform="cli", remember_me=False)
a2 = req("POST", "/v1/auth/refresh", {"refresh_token": refresh_a}, expect=200)
devices = req("GET", "/v1/devices", token=a2["access_token"], expect=200)
mine = [d for d in devices if d.get("name") == "smoke-cli" and not d.get("revoked")]
assert mine, devices
device_id = mine[0]["id"]
print("   device =", device_id)

# 6) 吊销设备 → 该设备 refresh 失效（AUTH_TOKEN_INVALID），且不牵连 B
req("DELETE", f"/v1/devices/{device_id}", token=a2["access_token"], expect=204)
revoked_a = req("POST", "/v1/auth/refresh", {"refresh_token": a2["refresh_token"]}, expect=401)
assert revoked_a.get("code") == "AUTH_TOKEN_INVALID", revoked_a
b2 = req("POST", "/v1/auth/refresh", {"refresh_token": refresh_b}, expect=200)

# 7) 轮换出的旧 refresh 复用 → AUTH_REFRESH_REUSED（全量吊销）
reused = req("POST", "/v1/auth/refresh", {"refresh_token": refresh_b}, expect=401)
assert reused.get("code") == "AUTH_REFRESH_REUSED", reused

# 8) 改密（改为同一密码，验证接口并吊销全部会话；可重复运行）
c1 = req("POST", "/v1/auth/login", {"username": USER, "password": PASS}, expect=200)
c2 = req("POST", "/v1/auth/refresh", {"refresh_token": c1["refresh_token"]}, expect=200)
req(
    "PUT", "/v1/me/password",
    {"current_password": PASS, "new_password": PASS},
    token=c2["access_token"], expect=204,
)

print("ALL EPIC C CHECKS PASSED")
PY

echo ">>> Epic C 验收完成 ✅"
