#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic C 验收：用户名登录 + 首次初始化(bootstrap) + 刷新轮换 + 设备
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


# 1) 健康 + 初始化状态
req("GET", "/healthz", expect=200)
status = req("GET", "/v1/auth/bootstrap-status", expect=200)
print("   initialized =", status.get("initialized"))

# 2) 首次初始化（仅在未初始化时）
if not status.get("initialized"):
    req("POST", "/v1/auth/bootstrap", {"username": USER, "password": PASS}, expect=201)
    # 再次初始化应被拒绝（409）
    req("POST", "/v1/auth/bootstrap", {"username": USER, "password": PASS}, expect=409)

# 3) 登录
tokens = req("POST", "/v1/auth/login", {"username": USER, "password": PASS, "remember_me": True}, expect=200)
access, refresh = tokens["access_token"], tokens["refresh_token"]

# 4) 当前用户
me = req("GET", "/v1/me", token=access, expect=200)
assert me.get("username") == USER, me
print("   /me.username =", me.get("username"))

# 5) 设备列表（无设备时应为空数组）
devices = req("GET", "/v1/devices", token=access, expect=200)
assert isinstance(devices, list), devices
print("   devices =", devices)

# 6) 刷新轮换
new_tokens = req("POST", "/v1/auth/refresh", {"refresh_token": refresh}, expect=200)
# 7) 旧 refresh 复用 → 401 AUTH_REFRESH_REUSED
bad = req("POST", "/v1/auth/refresh", {"refresh_token": refresh}, expect=401)
assert bad.get("code") == "AUTH_REFRESH_REUSED", bad

# 8) 改密（改为同一密码，验证接口并吊销会话；可重复运行）
req("PUT", "/v1/me/password", {"current_password": PASS, "new_password": PASS},
    token=new_tokens["access_token"], expect=204)

print("ALL EPIC C CHECKS PASSED")
PY

echo ">>> Epic C 验收完成 ✅"