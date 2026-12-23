"use client";

import { useState } from "react";
import { clearTokens, endpoints, type User } from "@/lib/api";
import { errorMessage } from "@/lib/errors";

type Props = {
  user: User;
  theme: "dark" | "light";
  onTheme: (t: "dark" | "light") => void;
  onLogout: () => void;
  onToast: (text: string, error?: boolean) => void;
};

export default function SettingsView({ user, theme, onTheme, onLogout, onToast }: Props) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [budgetText, setBudgetText] = useState(
    user.daily_cost_budget != null ? String(user.daily_cost_budget) : "",
  );
  const [budgetBusy, setBudgetBusy] = useState(false);
  const [totpOn, setTotpOn] = useState(Boolean(user.totp_enabled));
  const [totpSecret, setTotpSecret] = useState("");
  const [totpUri, setTotpUri] = useState("");
  const [totpCodeInput, setTotpCodeInput] = useState("");
  const [totpPw, setTotpPw] = useState("");
  const [totpBusy, setTotpBusy] = useState(false);

  const startTotpSetup = async () => {
    setTotpBusy(true);
    try {
      const res = await endpoints.totpSetup();
      setTotpSecret(res.secret);
      setTotpUri(res.otpauth_uri);
    } catch (err) {
      onToast(errorMessage(err, "生成密钥失败"), true);
    } finally {
      setTotpBusy(false);
    }
  };

  const confirmTotpEnable = async (e: React.FormEvent) => {
    e.preventDefault();
    setTotpBusy(true);
    try {
      await endpoints.totpEnable(totpCodeInput.trim());
      setTotpOn(true);
      setTotpSecret("");
      setTotpUri("");
      setTotpCodeInput("");
      onToast("二次验证已开启，下次登录需输入动态码");
    } catch (err) {
      onToast(errorMessage(err, "开启失败"), true);
    } finally {
      setTotpBusy(false);
    }
  };

  const confirmTotpDisable = async (e: React.FormEvent) => {
    e.preventDefault();
    setTotpBusy(true);
    try {
      await endpoints.totpDisable(totpPw, totpCodeInput.trim());
      setTotpOn(false);
      setTotpPw("");
      setTotpCodeInput("");
      onToast("二次验证已关闭");
    } catch (err) {
      onToast(errorMessage(err, "关闭失败"), true);
    } finally {
      setTotpBusy(false);
    }
  };

  const saveBudget = async (value: number | null) => {
    setBudgetBusy(true);
    try {
      await endpoints.updateBudget(value);
      onToast(value == null ? "已取消每日预算限制" : `已设置每日预算 ¥${value}`);
    } catch (err) {
      onToast(errorMessage(err, "保存预算失败"), true);
    } finally {
      setBudgetBusy(false);
    }
  };

  const submitBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = budgetText.trim();
    if (!trimmed) {
      await saveBudget(null);
      return;
    }
    const n = Number(trimmed);
    if (!Number.isFinite(n) || n <= 0 || n > 100000) {
      onToast("预算需为 0~100000 之间的正数（元/天）", true);
      return;
    }
    await saveBudget(n);
  };

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (next.length < 8) {
      setError("新密码至少 8 位");
      return;
    }
    const classes = [/[a-z]/, /[A-Z]/, /[0-9]/, /[^a-zA-Z0-9]/].filter((r) => r.test(next)).length;
    if (classes < 2) {
      setError("新密码需包含字母、数字、符号中的至少两类");
      return;
    }
    if (next !== confirm) {
      setError("两次输入的新密码不一致");
      return;
    }
    setBusy(true);
    try {
      await endpoints.changePassword(current, next);
      onToast("密码已修改，请重新登录");
      clearTokens();
      onLogout();
    } catch (err) {
      setError(errorMessage(err, "修改失败"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head"><h2>个人设置</h2></div>
        <p className="view-desc">账户信息、修改密码、主题与用量。</p>

        <div className="card">
          <div className="card-head"><div className="card-title">账户</div></div>
          <div className="kv">
            <div className="k">用户名</div>
            <div>{user.username}</div>
            <div className="k">状态</div>
            <div><span className="tag ok">{user.status}</span></div>
            <div className="k">创建时间</div>
            <div>{new Date(user.created_at).toLocaleString()}</div>
          </div>
        </div>

        <div className="card">
          <div className="card-head"><div className="card-title">修改密码</div></div>
          <form onSubmit={changePassword}>
            <div className="field">
              <label>当前密码</label>
              <input className="input" type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" />
            </div>
            <div className="grid2">
              <div className="field">
                <label>新密码（至少 8 位，字母/数字/符号至少两类）</label>
                <input className="input" type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
              </div>
              <div className="field">
                <label>确认新密码</label>
                <input className="input" type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" />
              </div>
            </div>
            {error && <div className="error-text" style={{ marginBottom: 10 }}>{error}</div>}
            <button className="btn primary" type="submit" disabled={busy || !current || !next}>
              {busy ? "提交中…" : "修改密码"}
            </button>
            <span className="hint" style={{ marginLeft: 10 }}>修改后全部设备需重新登录。</span>
          </form>
        </div>

        <div className="card">
          <div className="card-head">
            <div className="card-title">两步验证（TOTP）</div>
            <span className={`tag ${totpOn ? "ok" : ""}`}>{totpOn ? "已开启" : "未开启"}</span>
          </div>
          {totpOn ? (
            <form onSubmit={confirmTotpDisable}>
              <p className="hint">关闭需同时验证当前密码与身份验证器动态码。</p>
              <div className="grid2">
                <div className="field">
                  <label>当前密码</label>
                  <input className="input" type="password" value={totpPw} onChange={(e) => setTotpPw(e.target.value)} autoComplete="current-password" />
                </div>
                <div className="field">
                  <label>6 位动态码</label>
                  <input className="input" inputMode="numeric" maxLength={6} value={totpCodeInput} onChange={(e) => setTotpCodeInput(e.target.value.replace(/\D/g, ""))} />
                </div>
              </div>
              <button className="btn danger" type="submit" disabled={totpBusy || !totpPw || totpCodeInput.length !== 6}>
                {totpBusy ? "处理中…" : "关闭二次验证"}
              </button>
            </form>
          ) : (
            <div>
              {!totpSecret ? (
                <div className="row" style={{ flexWrap: "wrap" }}>
                  <span className="hint">使用 Authenticator / 1Password 等验证器扫码或手动输入密钥。</span>
                  <span className="spacer" />
                  <button className="btn primary" type="button" onClick={startTotpSetup} disabled={totpBusy}>
                    {totpBusy ? "生成中…" : "开启二次验证"}
                  </button>
                </div>
              ) : (
                <form onSubmit={confirmTotpEnable}>
                  <div className="field">
                    <label>密钥（手动添加到验证器）</label>
                    <div className="row" style={{ flexWrap: "wrap" }}>
                      <code style={{ wordBreak: "break-all" }}>{totpSecret}</code>
                    </div>
                  </div>
                  <div className="hint" style={{ marginBottom: 10, wordBreak: "break-all" }}>绑定链接：{totpUri}</div>
                  <div className="row" style={{ flexWrap: "wrap" }}>
                    <input
                      className="input"
                      style={{ maxWidth: 200 }}
                      inputMode="numeric"
                      maxLength={6}
                      placeholder="输入 6 位验证码确认"
                      aria-label="TOTP 确认验证码"
                      value={totpCodeInput}
                      onChange={(e) => setTotpCodeInput(e.target.value.replace(/\D/g, ""))}
                    />
                    <button className="btn primary" type="submit" disabled={totpBusy || totpCodeInput.length !== 6}>
                      确认开启
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head"><div className="card-title">外观主题</div></div>
          <div className="row">
            <button className={`btn ${theme === "dark" ? "primary" : ""}`} onClick={() => onTheme("dark")}>🌙 深色</button>
            <button className={`btn ${theme === "light" ? "primary" : ""}`} onClick={() => onTheme("light")}>☀️ 浅色</button>
          </div>
        </div>

        <div className="card">
          <div className="card-head"><div className="card-title">每日成本预算</div></div>
          <form onSubmit={submitBudget}>
            <div className="field">
              <label htmlFor="daily-budget-input">预算金额（元/天，留空表示不限制）</label>
              <input
                id="daily-budget-input"
                className="input"
                type="number"
                min="0"
                step="0.01"
                placeholder="例如：10（达到 80% 提醒，超过 100% 提示超限）"
                value={budgetText}
                onChange={(e) => setBudgetText(e.target.value)}
              />
            </div>
            <div className="row">
              <button className="btn primary" type="submit" disabled={budgetBusy}>
                {budgetBusy ? "保存中…" : "保存预算"}
              </button>
              {user.daily_cost_budget != null && (
                <button className="btn" type="button" disabled={budgetBusy} onClick={() => { setBudgetText(""); void saveBudget(null); }}>
                  取消限制
                </button>
              )}
              <span className="hint">仅提醒不阻断；按 UTC 自然日与模型单价估算。</span>
            </div>
          </form>
        </div>

        <div className="card">
          <div className="card-head"><div className="card-title">用量统计</div></div>
          <div className="hint">
            对话的 token 用量与估算成本可在左侧「用量与成本」页面查看，支持按日期范围与模型汇总。
          </div>
        </div>
      </div>
    </div>
  );
}
