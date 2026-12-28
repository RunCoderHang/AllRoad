"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { Conversation } from "@/lib/api";
import type { View } from "./Sidebar";

type Props = {
  open: boolean;
  onClose: () => void;
  conversations: Conversation[];
  onPickConversation: (id: string) => void;
  onPickView: (v: View) => void;
  onNew: () => void;
};

const COMMANDS: { label: string; view?: View; icon: string; action?: "new" }[] = [
  { label: "新建会话", icon: "＋", action: "new" },
  { label: "智能体", icon: "🤖", view: "agents" },
  { label: "技能", icon: "🧩", view: "skills" },
  { label: "知识库", icon: "📚", view: "knowledge" },
  { label: "记忆", icon: "📌", view: "memory" },
  { label: "MCP 工具", icon: "🔌", view: "mcp" },
  { label: "模型与绑定", icon: "🧠", view: "models" },
  { label: "用量与成本", icon: "📊", view: "usage" },
  { label: "任务", icon: "🗂️", view: "tasks" },
  { label: "设备与同步", icon: "📱", view: "devices" },
  { label: "个人设置", icon: "⚙️", view: "settings" },
];

export default function QuickSearch({ open, onClose, conversations, onPickConversation, onPickView, onNew }: Props) {
  const [q, setQ] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
      setQ("");
      setTimeout(() => inputRef.current?.focus(), 30);
    }
  }, [open]);

  const filtered = useMemo(() => {
    const kw = q.trim().toLowerCase();
    const convs = kw
      ? conversations.filter((c) => (c.title || "").toLowerCase().includes(kw)).slice(0, 20)
      : conversations.slice(0, 10);
    const cmds = COMMANDS.filter((c) => !kw || c.label.toLowerCase().includes(kw));
    return { convs, cmds };
  }, [q, conversations]);

  if (!open) return null;

  const firstConv = filtered.convs[0];
  const firstCmd = filtered.cmds[0];

  return (
    <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal">
        <div className="modal-head">
          <span>🔎</span>
          <input
            ref={inputRef}
            className="search-input"
            aria-label="搜索会话或功能"
            placeholder="搜索会话、功能…（Enter 打开第一项，Esc 关闭）"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              if (e.key === "Enter") {
                if (firstConv) {
                  onPickConversation(firstConv.id);
                  onClose();
                } else if (firstCmd) {
                  if (firstCmd.action === "new") onNew();
                  else if (firstCmd.view) onPickView(firstCmd.view);
                  onClose();
                }
              }
            }}
          />
          <span className="hint">Esc</span>
        </div>
        <div className="modal-body">
          {filtered.convs.length > 0 && <div className="search-group">会话</div>}
          {filtered.convs.map((c) => (
            <div
              key={c.id}
              className="search-result"
              onClick={() => {
                onPickConversation(c.id);
                onClose();
              }}
            >
              <span>💬</span>
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.title || "新会话"}</span>
            </div>
          ))}
          {filtered.cmds.length > 0 && <div className="search-group">功能</div>}
          {filtered.cmds.map((c) => (
            <div
              key={c.label}
              className="search-result"
              onClick={() => {
                if (c.action === "new") onNew();
                else if (c.view) onPickView(c.view);
                onClose();
              }}
            >
              <span>{c.icon}</span>
              <span>{c.label}</span>
            </div>
          ))}
          {filtered.convs.length === 0 && filtered.cmds.length === 0 && (
            <div className="hint" style={{ padding: 12 }}>没有匹配结果</div>
          )}
        </div>
      </div>
    </div>
  );
}
