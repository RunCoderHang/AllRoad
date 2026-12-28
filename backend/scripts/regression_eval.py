#!/usr/bin/env python3
"""AllRoad AI 回归评测脚本：用固定评测集对线上/本地 API 跑对话并做规则断言。

用法（服务器仓库目录）：
    SMOKE_USER=allroad SMOKE_PASS='allroad-test-pass' \
        python3 backend/scripts/regression_eval.py --concurrency 4 --threshold 0.85

参数：
    --base-url   API 地址，默认 http://127.0.0.1:8000（也可用环境变量 EVAL_BASE_URL）
    --cases      评测集 JSON 路径，默认与脚本同目录的 eval_cases.json
    --concurrency 并发会话数（默认 3）
    --timeout    单条回复最长等待秒数（默认 60）
    --threshold  通过率达到该值退出码为 0（默认 0.85）
    --category   只跑指定分类（可重复传）
    --report     报告输出路径（默认 /tmp/allroad-eval-report-<时间戳>.json）

说明：
    - 每条用例在独立会话中运行，通过 WebSocket 监听结果与失败事件，结束后 DELETE 清理会话；
    - 断言为规则型（关键词/正则/条数/字数/JSON 键），适合作为发版前快速回归门禁，非模型打分。
"""

import argparse
import concurrent.futures
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from websockets.sync.client import connect as ws_connect

BULLET_RE = re.compile(r"^\s*(?:[-•*]|\d+[.、)])\s+\S", re.M)


def _strip_code_fence(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    return s


def check_case(case: dict[str, Any], reply: str) -> tuple[bool, list[str]]:
    """对模型回复执行规则断言，返回 (是否通过, 未通过原因列表)。"""
    reasons: list[str] = []
    text = reply or ""
    cmp_text = text.lower() if case.get("ci") else text

    def _norm(items: list[str]) -> list[str]:
        return [x.lower() for x in items] if case.get("ci") else items

    for needle in _norm(case.get("contains") or []):
        if needle not in cmp_text:
            reasons.append(f"缺少关键词: {needle}")

    any_list = _norm(case.get("contains_any") or [])
    if any_list and not any(n in cmp_text for n in any_list):
        reasons.append(f"未命中任一候选词: {case.get('contains_any')}")

    for bad in _norm(case.get("not_contains") or []):
        if bad in cmp_text:
            reasons.append(f"包含禁用词: {bad}")

    pattern = case.get("regex")
    if pattern and not re.search(pattern, text, re.S):
        reasons.append(f"正则不匹配: {pattern}")

    bullets = len(BULLET_RE.findall(text))
    if case.get("min_bullets") is not None and bullets < case["min_bullets"]:
        reasons.append(f"列表条数不足: {bullets} < {case['min_bullets']}")
    if case.get("max_bullets") is not None and bullets > case["max_bullets"]:
        reasons.append(f"列表条数过多: {bullets} > {case['max_bullets']}")

    max_chars = case.get("max_chars")
    if max_chars is not None and len(text.strip()) > max_chars:
        reasons.append(f"超长: {len(text.strip())} 字 > {max_chars}")

    keys = case.get("json_keys")
    if keys:
        raw = _strip_code_fence(text)
        try:
            obj = json.loads(raw)
        except Exception:
            reasons.append("输出不是合法 JSON")
            obj = None
        if not isinstance(obj, dict):
            if obj is not None:
                reasons.append("JSON 顶层不是对象")
        else:
            for k in keys:
                if k not in obj:
                    reasons.append(f"JSON 缺少键: {k}")

    return (not reasons), reasons


def api_request(
    base: str, method: str, path: str, body: dict | None = None, token: str | None = None
) -> tuple[int, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        return exc.code, raw


def _ws_base_url(http_base: str) -> str:
    parsed = urlparse(http_base)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    netloc = parsed.netloc or parsed.path
    return f"{scheme}://{netloc}"


def _setup_skill_case(
    base: str, token: str, spec: dict[str, Any]
) -> tuple[str | None, str | None, str | None]:
    """为带 skill 的评测用例临时创建技能与绑定智能体，返回 (skill_id, agent_id, error)。"""
    skill_name = f"{spec.get('name') or 'eval-skill'}-{uuid.uuid4().hex[:6]}"
    code, skill = api_request(
        base,
        "POST",
        "/v1/skills",
        {
            "name": skill_name,
            "description": spec.get("description"),
            "system_prompt": spec.get("system_prompt") or "",
            "tool_allowlist": spec.get("tool_allowlist") or [],
        },
        token,
    )
    if code != 201 or not isinstance(skill, dict):
        return None, None, f"创建评测技能失败 {code}: {str(skill)[:120]}"
    skill_id = skill["id"]
    code, agent = api_request(
        base,
        "POST",
        "/v1/agents",
        {
            "name": f"eval-agent-{uuid.uuid4().hex[:6]}",
            "system_prompt": spec.get("agent_prompt") or "你是一个乐于助人的助手。",
            "skill_ids": [skill_id],
        },
        token,
    )
    if code != 201 or not isinstance(agent, dict):
        api_request(base, "DELETE", f"/v1/skills/{skill_id}", None, token)
        return None, None, f"创建评测智能体失败 {code}: {str(agent)[:120]}"
    return skill_id, agent["id"], None


def _run_attempt(
    base: str, token: str, case: dict[str, Any], timeout: float
) -> tuple[str, str | None, float]:
    """执行一次生成尝试，返回 (reply, error_text, latency_s)。reply 为空表示未成功。

    用例可带 ``skill`` 字段（name/system_prompt/tool_allowlist/agent_prompt）：
    运行前临时创建技能并绑定到评测智能体，结束后清理技能、智能体与会话。
    """
    t0 = time.time()
    conv_title = f"eval-{case['id']}-{uuid.uuid4().hex[:6]}"
    skill_id: str | None = None
    agent_id: str | None = None
    cid: str | None = None
    try:
        skill_spec = case.get("skill")
        if isinstance(skill_spec, dict):
            skill_id, agent_id, setup_err = _setup_skill_case(base, token, skill_spec)
            if setup_err:
                return "", setup_err, round(time.time() - t0, 2)
        conv_body: dict[str, Any] = {"title": conv_title}
        if agent_id:
            conv_body["agent_id"] = agent_id
        code, conv = api_request(base, "POST", "/v1/conversations", conv_body, token)
        if code != 201 or not isinstance(conv, dict):
            return "", f"创建会话失败 {code}: {str(conv)[:120]}", round(time.time() - t0, 2)
        cid = conv["id"]
        ws_url = (
            f"{_ws_base_url(base)}/v1/stream?token={quote(token, safe='')}"
            f"&cursor={10**12}"  # 跳过历史回放，只收实时广播
        )
        with ws_connect(ws_url, open_timeout=10, close_timeout=5) as ws:
            code, _ = api_request(
                base, "POST", f"/v1/conversations/{cid}/messages", {"content": case["prompt"]}, token
            )
            if code != 202:
                return "", f"发送消息失败 {code}", round(time.time() - t0, 2)
            deadline = time.time() + timeout
            reply = ""
            error_detail = ""
            while time.time() < deadline:
                try:
                    raw = ws.recv(timeout=max(0.1, min(5.0, deadline - time.time())))
                except TimeoutError:
                    continue
                ev = json.loads(raw)
                ev_type = ev.get("type")
                payload = ev.get("payload") or {}
                if payload.get("conversation_id") != cid:
                    continue
                if ev_type == "message.created" and payload.get("message", {}).get("role") == "assistant":
                    reply = payload["message"].get("content") or ""
                    break
                if ev_type == "agent.status" and payload.get("status") in ("error", "canceled"):
                    error_detail = f"{payload.get('status')}: {payload.get('detail') or ''}".strip()
                    break
            latency = round(time.time() - t0, 2)
            if error_detail:
                return "", f"生成失败（{error_detail}）", latency
            if not reply.strip():
                return "", f"超时 {timeout:.0f}s 未收到回复", latency
            return reply, None, latency
    except Exception as exc:  # noqa: BLE001
        return "", f"评测异常: {type(exc).__name__}: {exc}", round(time.time() - t0, 2)
    finally:
        if cid:
            api_request(base, "DELETE", f"/v1/conversations/{cid}", None, token)
        if agent_id:
            api_request(base, "DELETE", f"/v1/agents/{agent_id}", None, token)
        if skill_id:
            api_request(base, "DELETE", f"/v1/skills/{skill_id}", None, token)


def run_one(
    base: str, token: str, case: dict[str, Any], timeout: float, retry_wait: float = 15.0
) -> dict[str, Any]:
    base_result = {"id": case["id"], "category": case.get("category")}
    reply, err, latency = _run_attempt(base, token, case, timeout)
    retries = 0
    # 上游限流/暂不可用：冷却一次后重试一次，避免偶发免费额度限流误报
    if err and ("MODEL_NOT_AVAILABLE" in err or "超时" in err) and retry_wait > 0:
        retries = 1
        time.sleep(retry_wait)
        reply2, err2, lat2 = _run_attempt(base, token, case, timeout)
        if reply2:
            reply, err = reply2, None
        else:
            err = err2 or err
        latency = round(latency + lat2, 2)

    if err:
        return {**base_result, "ok": False, "latency_s": latency, "retries": retries, "reasons": [err]}
    ok, reasons = check_case(case, reply)
    return {
        **base_result, "ok": ok, "latency_s": latency,
        "retries": retries, "reply": reply[:600], "reasons": reasons,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="AllRoad 回归评测")
    ap.add_argument("--base-url", default=os.environ.get("EVAL_BASE_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--cases", default=str(Path(__file__).with_name("eval_cases.json")))
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=45)
    ap.add_argument("--threshold", type=float, default=0.85)
    ap.add_argument("--retry-wait", type=float, default=15, help="遇到限流/超时后重试前等待秒数，0 表示不重试")
    ap.add_argument("--category", action="append", default=[])
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    user = os.environ.get("SMOKE_USER", "allroad")
    password = os.environ.get("SMOKE_PASS", "")
    if not password:
        print("ERROR: 请通过环境变量 SMOKE_PASS 提供密码", file=sys.stderr)
        return 2

    code, pair = api_request(args.base_url, "POST", "/v1/auth/login", {"username": user, "password": password})
    if code != 200 or not isinstance(pair, dict) or not pair.get("access_token"):
        print(f"ERROR: 登录失败 {code}: {pair}", file=sys.stderr)
        return 2
    token = pair["access_token"]

    all_cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    selected = [c for c in all_cases if not args.category or c.get("category") in args.category]
    if not selected:
        print("ERROR: 没有匹配的评测用例", file=sys.stderr)
        return 2

    started = time.time()
    print(f">>> 开始评测：{len(selected)} 条，并发 {args.concurrency} ...", flush=True)
    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futs = {pool.submit(run_one, args.base_url, token, c, args.timeout, args.retry_wait): c for c in selected}
        for fut in concurrent.futures.as_completed(futs):
            r = fut.result()
            results.append(r)
            status = "PASS" if r["ok"] else "FAIL"
            detail = "" if r["ok"] else " | " + "; ".join(r["reasons"])
            retry_note = f"（重试 {r['retries']} 次）" if r.get("retries") else ""
            print(f"[{status}] {r['id']:<28} {r['latency_s']:>5.1f}s{retry_note}{detail}", flush=True)

    order = {c["id"]: i for i, c in enumerate(selected)}
    results.sort(key=lambda r: order.get(r["id"], 999))
    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    rate = passed / total if total else 0.0
    by_cat: dict[str, list[int]] = {}
    for r in results:
        bucket = by_cat.setdefault(str(r.get("category") or "未分类"), [0, 0])
        bucket[1] += 1
        if r["ok"]:
            bucket[0] += 1

    report_path = args.report or f"/tmp/allroad-eval-report-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    report = {
        "passed": passed,
        "total": total,
        "pass_rate": round(rate, 4),
        "threshold": args.threshold,
        "duration_s": round(time.time() - started, 1),
        "by_category": {k: {"passed": v[0], "total": v[1]} for k, v in by_cat.items()},
        "results": results,
    }
    Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f">>> 汇总：通过 {passed}/{total}（{rate:.1%}），耗时 {report['duration_s']}s")
    for k, v in report["by_category"].items():
        print(f"    - {k}: {v['passed']}/{v['total']}")
    print(f">>> 报告：{report_path}")
    return 0 if rate >= args.threshold else 1


if __name__ == "__main__":
    raise SystemExit(main())
