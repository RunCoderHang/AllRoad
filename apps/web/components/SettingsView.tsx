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
          <div className="card-head"><div className="card-title">外观主题</div></div>
          <div className="row">
            <button className={`btn ${theme === "dark" ? "primary" : ""}`} onClick={() => onTheme("dark")}>🌙 深色</button>
            <button className={`btn ${theme === "light" ? "primary" : ""}`} onClick={() => onTheme("light")}>☀️ 浅色</button>
          </div>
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
