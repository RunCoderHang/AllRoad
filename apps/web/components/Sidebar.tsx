"use client";

import { useEffect, useState } from "react";
import type { Conversation, User } from "@/lib/api";
import type { ConnStatus } from "@/lib/ws";

export type View = "chat" | "agents" | "skills" | "knowledge" | "mcp" | "models" | "usage" | "tasks" | "devices" | "settings";

const CORE_NAV: { view: View; icon: string; label: string }[] = [
  { view: "chat", icon: "💬", label: "对话" },
  { view: "agents", icon: "🤖", label: "智能体" },
  { view: "skills", icon: "🧩", label: "技能" },
  { view: "knowledge", icon: "📚", label: "知识库" },
  { view: "mcp", icon: "🔌", label: "MCP 工具" },
];

const MANAGE_NAV: { view: View; icon: string; label: string }[] = [
  { view: "models", icon: "🧠", label: "模型与绑定" },
  { view: "usage", icon: "📊", label: "用量与成本" },
  { view: "tasks", icon: "🗂️", label: "任务" },
  { view: "devices", icon: "📱", label: "设备与同步" },
  { view: "settings", icon: "⚙️", label: "个人设置" },
];

const MANAGE_VIEWS: View[] = ["models", "usage", "tasks", "devices", "settings"];

type Props = {
  user: User;
  view: View;
  onView: (v: View) => void;
  conversations: Conversation[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onRename: (c: Conversation) => void;
  onDelete: (c: Conversation) => void;
  onLoadMore: () => void;
  hasMore: boolean;
  loadingMore: boolean;
  onSearch: () => void;
  onLogout: () => void;
  wsStatus: ConnStatus;
  open: boolean;
  onClose: () => void;
};

export default function Sidebar({
  user,
  view,
  onView,
  conversations,
  activeId,
  onSelect,
  onNew,
  onRename,
  onDelete,
  onLoadMore,
  hasMore,
  loadingMore,
  onSearch,
  onLogout,
  wsStatus,
  open,
  onClose,
}: Props) {
  const wsText =
    wsStatus === "connected" ? "实时连接正常" : wsStatus === "offline" ? "离线" : "连接中…";
  const [manageOpen, setManageOpen] = useState(false);
  useEffect(() => {
    if (MANAGE_VIEWS.includes(view)) setManageOpen(true);
  }, [view]);
  return (
    <aside className={`sidebar ${open ? "open" : ""}`}>
      <div className="side-top">
        <div className="side-brand">
          <div className="brand-logo">AR</div>
          <div className="brand-name">AllRoad</div>
          <span className="spacer" />
          <span className="ws-dot" />
          <span className="ws-dot" style={{ display: "none" }} />
        </div>
        <button className="btn primary full" onClick={onNew}>
          ＋ 新建会话
        </button>
        <button className="side-search" onClick={onSearch}>
          <span>🔎</span>
          <span>快速搜索</span>
          <kbd>⌘K</kbd>
        </button>
      </div>

      <div className="side-section">
        <span>历史会话</span>
        <span>{conversations.length}</span>
      </div>
      <div className="conv-list">
        {conversations.length === 0 && <div className="hint" style={{ padding: "8px 10px" }}>还没有会话</div>}
        {conversations.map((c) => (
          <div
            key={c.id}
            className={`conv-item ${c.id === activeId && view === "chat" ? "active" : ""}`}
            onClick={() => {
              onSelect(c.id);
              onClose();
            }}
            title={c.title}
          >
            <span className="title">{c.title || "新会话"}</span>
            <button
              className="edit"
              title="重命名"
              aria-label={`重命名会话 ${c.title || "新会话"}`}
              onClick={(e) => {
                e.stopPropagation();
                onRename(c);
              }}
            >
              ✎
            </button>
            <button
              className="edit"
              title="删除会话"
              aria-label={`删除会话 ${c.title || "新会话"}`}
              onClick={(e) => {
                e.stopPropagation();
                onDelete(c);
              }}
            >
              🗑
            </button>
          </div>
        ))}
        {hasMore && (
          <button className="btn ghost sm full" onClick={onLoadMore} disabled={loadingMore}>
            {loadingMore ? "加载中…" : "加载更多"}
          </button>
        )}
      </div>

      <nav className="side-nav" aria-label="核心功能">
        {CORE_NAV.map((item) => (
          <button
            key={item.view}
            className={`nav-item ${view === item.view ? "active" : ""}`}
            onClick={() => {
              onView(item.view);
              onClose();
            }}
          >
            <span className="nav-ico">{item.icon}</span>
            <span>{item.label}</span>
          </button>
        ))}
      </nav>

      <div className="side-manage">
        <button
          className="side-section side-manage-toggle"
          onClick={() => setManageOpen((v) => !v)}
          aria-expanded={manageOpen}
          aria-controls="side-manage-nav"
        >
          <span>管理</span>
          <span>{manageOpen ? "▾" : "▸"}</span>
        </button>
        {manageOpen && (
          <nav id="side-manage-nav" className="side-nav side-nav-manage" aria-label="管理">
            {MANAGE_NAV.map((item) => (
              <button
                key={item.view}
                className={`nav-item ${view === item.view ? "active" : ""}`}
                onClick={() => {
                  onView(item.view);
                  onClose();
                }}
              >
                <span className="nav-ico">{item.icon}</span>
                <span>{item.label}</span>
              </button>
            ))}
          </nav>
        )}
      </div>

      <div className="side-user">
        <div className="avatar">{(user.username || "A").slice(0, 1).toUpperCase()}</div>
        <div style={{ minWidth: 0 }}>
          <div style={{ color: "var(--text)", fontWeight: 600 }}>{user.username}</div>
          <div className="row" style={{ gap: 5 }}>
            <span className={`ws-dot ${wsStatus}`} />
            <span>{wsText}</span>
          </div>
        </div>
        <span className="spacer" />
        <button className="btn ghost sm" onClick={onLogout} title="退出登录">
          退出
        </button>
      </div>
    </aside>
  );
}
