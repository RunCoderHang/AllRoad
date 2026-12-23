"use client";

import { useEffect, useState } from "react";
import { ApiError, endpoints, setTokens, type User } from "@/lib/api";
import { errorMessage } from "@/lib/errors";

export default function AuthScreen({ onAuthed }: { onAuthed: (user: User) => void }) {
  const [checking, setChecking] = useState(true);
  const [mode, setMode] = useState<"login" | "bootstrap">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [password2, setPassword2] = useState("");
  const [remember, setRemember] = useState(false);
  const [totpCode, setTotpCode] = useState("");
  const [needTotp, setNeedTotp] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    endpoints
      .bootstrapStatus()
      .then((r) => {
        setMode(r.initialized ? "login" : "bootstrap");
      })
      .catch((e: unknown) => {
        setError(errorMessage(e, "无法连接服务器"));
      })
      .finally(() => setChecking(false));
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (!username.trim()) {
      setError("请输入用户名");
      return;
    }
    if (mode === "bootstrap") {
      if (password.length < 8) {
        setError("密码至少 8 位");
        return;
      }
      const classes = [/[a-z]/, /[A-Z]/, /[0-9]/, /[^a-zA-Z0-9]/].filter((r) => r.test(password)).length;
      if (classes < 2) {
        setError("密码需包含字母、数字、符号中的至少两类");
        return;
      }
      if (password !== password2) {
        setError("两次输入的密码不一致");
        return;
      }
    }
    setBusy(true);
    try {
      const tokens =
        mode === "bootstrap"
          ? await endpoints.bootstrap(username.trim(), password)
          : await endpoints.login(username.trim(), password, remember, needTotp ? totpCode.trim() : undefined);
      setTokens(tokens);
      const me = await endpoints.me();
      onAuthed(me);
    } catch (err) {
      if (mode !== "bootstrap" && err instanceof ApiError && (err.code === "TOTP_REQUIRED" || err.code === "TOTP_INVALID")) {
        setNeedTotp(true);
        if (err.code === "TOTP_INVALID") setTotpCode("");
      }
      setError(errorMessage(err, "请求失败，请稍后重试"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-wrap">
      <div className="auth-card">
        <div className="brand">
          <div className="brand-logo">AR</div>
          <div className="brand-name">AllRoad</div>
        </div>
        <div className="brand-sub">
          {mode === "bootstrap"
            ? "首次使用 · 初始化并设置唯一账号（之后关闭注册）"
            : "条条大路，皆通你的智能体 · 用户名密码登录"}
        </div>
        {checking ? (
          <div className="hint">正在检查服务状态…</div>
        ) : (
          <form onSubmit={submit}>
            <div className="field">
              <label>用户名</label>
              <input
                className="input"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="你的用户名"
                autoComplete="username"
                autoFocus
              />
            </div>
            <div className="field">
              <label>密码</label>
              <input
                className="input"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "bootstrap" ? "至少 8 位，字母/数字/符号至少两类" : "你的密码"}
                autoComplete={mode === "bootstrap" ? "new-password" : "current-password"}
              />
            </div>
            {mode === "bootstrap" && (
              <div className="field">
                <label>确认密码</label>
                <input
                  className="input"
                  type="password"
                  value={password2}
                  onChange={(e) => setPassword2(e.target.value)}
                  placeholder="再次输入密码"
                  autoComplete="new-password"
                />
              </div>
            )}
            {mode === "login" && needTotp && (
              <div className="field">
                <label htmlFor="login-totp-input">二次验证动态码</label>
                <input
                  id="login-totp-input"
                  className="input"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  placeholder="输入验证器 6 位验证码"
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ""))}
                />
              </div>
            )}
            {mode === "login" && (
              <div className="field">
                <label className="row" style={{ cursor: "pointer", color: "var(--muted)" }}>
                  <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
                  记住此设备（长效登录）
                </label>
              </div>
            )}
            {error && <div className="error-text" style={{ marginBottom: 12 }}>{error}</div>}
            <button className="btn primary full" type="submit" disabled={busy}>
              {busy ? "请稍候…" : mode === "bootstrap" ? "初始化并进入" : "登 录"}
            </button>
          </form>
        )}
        <div className="hint" style={{ marginTop: 16, textAlign: "center" }}>
          {mode === "bootstrap" ? "系统仅允许创建一个账号，请妥善保管密码。" : "AllRoad · 单人自托管中枢"}
        </div>
      </div>
    </div>
  );
}
