"use client";

import { useEffect, useRef, useState } from "react";
import type { Agent, AvailableModel, Conversation, Message } from "@/lib/api";
import { copyText } from "@/lib/clipboard";
import Markdown from "./Markdown";

type Streaming = { messageId: string; content: string } | null;
type AgentStatus = { status: string; detail?: string } | null;

type Props = {
  conversation: Conversation | null;
  messages: Message[];
  streaming: Streaming;
  agentStatus: AgentStatus;
  models: AvailableModel[];
  agents: Agent[];
  draftAgentId: string | null;
  draftModelId: string | null;
  onSelectModel: (modelId: string | null) => void;
  onSelectAgent: (agentId: string | null) => void;
  onSend: (text: string) => Promise<void>;
  onStop: () => void;
  onRegenerate: (messageId: string) => void;
  onRenameClick: () => void;
  onExportClick: () => void;
  loading: boolean;
  onToast: (text: string, error?: boolean) => void;
};

export default function ChatView({
  conversation,
  messages,
  streaming,
  agentStatus,
  models,
  agents,
  draftAgentId,
  draftModelId,
  onSelectModel,
  onSelectAgent,
  onSend,
  onStop,
  onRegenerate,
  onRenameClick,
  onExportClick,
  loading,
  onToast,
}: Props) {
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, streaming, agentStatus]);

  const submit = async () => {
    const text = input.trim();
    if (!text || sending) return;
    setSending(true);
    setInput("");
    try {
      await onSend(text);
    } finally {
      setSending(false);
      textareaRef.current?.focus();
    }
  };

  const copy = async (m: Message) => {
    const ok = await copyText(m.content);
    if (ok) {
      setCopiedId(m.id);
      setTimeout(() => setCopiedId(null), 1200);
    } else {
      onToast("复制失败，请手动选择文本复制", true);
    }
  };

  const modelValue = conversation ? conversation.model_id || "" : draftModelId || "";
  const agentValue = conversation ? conversation.agent_id || "" : draftAgentId || "";
  const generating = Boolean(streaming) || agentStatus?.status === "thinking";

  return (
    <div className="chat">
      <div className="chat-head">
        <div className="chat-title" title={conversation?.title}>
          {conversation ? conversation.title || "新会话" : "新会话"}
        </div>
        {conversation && (
          <>
            <button className="btn ghost sm" onClick={onRenameClick} title="重命名会话">
              ✎ 重命名
            </button>
            <button className="btn ghost sm" onClick={onExportClick} title="导出会话">
              ⬇ 导出
            </button>
          </>
        )}
        <span className="spacer" />
        <label className="hint chat-select-label" style={{ whiteSpace: "nowrap" }}>智能体</label>
        <select
          className="select chat-agent-select"
          style={{ width: 150, padding: "6px 8px" }}
          value={agentValue}
          aria-label="选择智能体"
          onChange={(e) => onSelectAgent(e.target.value || null)}
          title="会话绑定的智能体（影响人设、示例、默认模型与温度）"
        >
          <option value="">通用助手</option>
          {agentValue && !agents.some((a) => a.id === agentValue) && (
            <option value={agentValue}>已删除的智能体</option>
          )}
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.icon ? `${a.icon} ` : ""}{a.name}
            </option>
          ))}
        </select>
        <label className="hint chat-select-label" style={{ whiteSpace: "nowrap" }}>模型</label>
        <select
          className="select chat-model-select"
          style={{ width: 190, padding: "6px 8px" }}
          value={modelValue}
          aria-label="选择模型"
          onChange={(e) => onSelectModel(e.target.value || null)}
          title="会话使用的模型（默认按功能绑定/系统默认）"
        >
          <option value="">默认（按智能体 / 系统绑定）</option>
          {models.map((m) => (
            <option key={m.id} value={m.id}>
              {m.display_name || m.id.slice(0, 8)}
              {m.provider_label ? ` · ${m.provider_label}` : ""}
            </option>
          ))}
        </select>
      </div>

      <div className="messages" ref={listRef}>
        {loading && <div className="status-line">正在加载消息…</div>}
        {!loading && (!conversation || (messages.length === 0 && !streaming)) && (
          <div className="empty-chat">
            <h2>有什么可以帮你？</h2>
            <p>在下方输入消息开始对话，回复会实时流式显示，历史会保存在你的自托管中枢里。</p>
          </div>
        )}

        {messages.map((m) => {
          const isUser = m.role === "user";
          const metaModel = typeof m.metadata?.model === "string" ? (m.metadata.model as string) : null;
          const fallbackUsed = m.metadata?.fallback_used === true;
          const attempts = Array.isArray(m.metadata?.attempts) ? (m.metadata.attempts as string[]) : [];
          const budgetStatus = m.metadata?.budget_status;
          const memoryCount = typeof m.metadata?.memory_count === "number" ? (m.metadata.memory_count as number) : 0;
          const kbMeta = m.metadata?.kb as { chunks?: number; connectors?: string[] } | undefined;
          const toolsUsed = Array.isArray(m.metadata?.tools)
            ? (m.metadata.tools as { name: string; status: string }[])
            : [];
          const skillsUsed = Array.isArray(m.metadata?.skills)
            ? (m.metadata.skills as { id: string; name: string }[])
            : [];
          return (
            <div key={m.id} className={`msg-row ${isUser ? "user" : "assistant"}`}>
              <div className="msg-avatar">{isUser ? "我" : "🤖"}</div>
              <div className="bubble-wrap">
                <div className="bubble">
                  <Markdown content={m.content || ""} />
                </div>
                <div className="msg-meta">
                  <span>#{m.seq}</span>
                  {metaModel && <span>· {metaModel}</span>}
                  {fallbackUsed && (
                    <span className="fallback-badge" title={attempts.length ? `尝试顺序：${attempts.join(" → ")}` : "已切换到备用模型"}>
                      已降级
                    </span>
                  )}
                  {memoryCount > 0 && (
                    <span className="tag accent" style={{ fontSize: 10 }} title={`本次回答参考了 ${memoryCount} 条长期记忆`}>
                      📌 记忆 {memoryCount} 条
                    </span>
                  )}
                  {toolsUsed.length > 0 && (
                    <span
                      className="fallback-badge"
                      title={`工具调用：${toolsUsed.map((t) => `${t.name}（${t.status === "ok" ? "成功" : "失败"}）`).join("、")}`}
                    >
                      🔧 {toolsUsed.map((t) => t.name).join("、")}
                    </span>
                  )}
                  {skillsUsed.length > 0 && (
                    <span
                      className="tag accent"
                      style={{ fontSize: 10 }}
                      title={`本次回答应用技能：${skillsUsed.map((s) => s.name).join("、")}`}
                    >
                      🧩 {skillsUsed.map((s) => s.name).join("、")}
                    </span>
                  )}
                  {kbMeta && typeof kbMeta.chunks === "number" && kbMeta.chunks > 0 && (
                    <span
                      className="tag accent"
                      style={{ fontSize: 10 }}
                      title={`检索来源：${(kbMeta.connectors || []).join("、") || "知识库"}`}
                    >
                      知识库 {kbMeta.chunks} 条
                    </span>
                  )}
                  {budgetStatus === "exceeded" && (
                    <span className="fallback-badge" title="今日模型成本已超过设置的每日预算">预算已超</span>
                  )}
                  {budgetStatus === "warning" && (
                    <span className="fallback-badge" title="今日模型成本已达到预算的 80%">预算提醒</span>
                  )}
                  <button onClick={() => copy(m)} aria-label="复制消息内容">
                    {copiedId === m.id ? "已复制" : "复制"}
                  </button>
                  {!isUser && (
                    <button onClick={() => onRegenerate(m.id)} title="重新生成该回复">
                      重新生成
                    </button>
                  )}
                </div>
              </div>
            </div>
          );
        })}

        {streaming && (
          <div className="msg-row assistant">
            <div className="msg-avatar">🤖</div>
            <div className="bubble-wrap">
              <div className="bubble streaming-cursor">
                <Markdown content={streaming.content || ""} />
              </div>
              <div className="msg-meta">正在生成…</div>
            </div>
          </div>
        )}

        {!streaming && agentStatus && (
          <div className={`status-line ${agentStatus.status === "error" ? "error" : ""}`}>
            {agentStatus.status === "thinking" && "助手思考中…"}
            {agentStatus.status === "canceled" && "已停止生成"}
            {agentStatus.status === "error" && `生成失败：${agentStatus.detail || "MODEL_NOT_AVAILABLE"}`}
          </div>
        )}
      </div>

      <div className="composer-wrap">
        <div className="composer">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => {
              setInput(e.target.value);
              const el = e.target;
              el.style.height = "auto";
              el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void submit();
              }
            }}
            placeholder="输入消息… （Enter 发送，Shift+Enter 换行）"
            aria-label="输入消息"
            rows={1}
            maxLength={100000}
          />
          {generating ? (
            <button className="send-btn stop" onClick={onStop} title="停止生成" aria-label="停止生成">
              ■
            </button>
          ) : (
            <button
              className="send-btn"
              onClick={() => void submit()}
              disabled={sending || !input.trim()}
              title="发送"
              aria-label="发送消息"
            >
              ➤
            </button>
          )}
        </div>
        <div className="composer-hint">
          <span>回复由已配置的模型生成，内容仅供参考。</span>
          <span className={input.length > 90000 ? "error-text" : ""}>
            {input.length.toLocaleString()} / 100,000 · {sending ? "发送中…" : "Enter 发送"}
          </span>
        </div>
      </div>
    </div>
  );
}
