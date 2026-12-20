"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  clearTokens,
  endpoints,
  getAccessToken,
  getRefreshToken,
  type Agent,
  type AvailableModel,
  type Conversation,
  type Message,
  type User,
} from "@/lib/api";
import { StreamClient, type ConnStatus, type StreamEvent } from "@/lib/ws";
import AgentsView from "./AgentsView";
import AuthScreen from "./AuthScreen";
import ChatView from "./ChatView";
import DevicesView from "./DevicesView";
import ModelsView from "./ModelsView";
import Placeholder from "./Placeholder";
import QuickSearch from "./QuickSearch";
import SettingsView from "./SettingsView";
import Sidebar, { type View } from "./Sidebar";
import SkillsView from "./SkillsView";
import TasksView from "./TasksView";
import UsageView from "./UsageView";

type Streaming = { messageId: string; content: string } | null;
type AgentStatus = { status: string; detail?: string } | null;
type Toast = { text: string; error?: boolean } | null;

export default function App() {
  const [phase, setPhase] = useState<"loading" | "auth" | "app">("loading");
  const [user, setUser] = useState<User | null>(null);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [view, setView] = useState<View>("chat");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [toast, setToast] = useState<Toast>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [convCursor, setConvCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [streaming, setStreaming] = useState<Streaming>(null);
  const [agentStatus, setAgentStatus] = useState<AgentStatus>(null);
  const [models, setModels] = useState<AvailableModel[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [wsStatus, setWsStatus] = useState<ConnStatus>("offline");
  const [searchOpen, setSearchOpen] = useState(false);
  const [renameTarget, setRenameTarget] = useState<Conversation | null>(null);
  const [renameText, setRenameText] = useState("");

  const clientRef = useRef<StreamClient | null>(null);
  const activeIdRef = useRef<string | null>(null);
  const wsStatusRef = useRef<ConnStatus>("offline");
  useEffect(() => {
    activeIdRef.current = activeId;
  }, [activeId]);

  const showToast = useCallback((text: string, error = false) => {
    setToast({ text, error });
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 3200);
  }, []);

  // ---------- theme ----------
  useEffect(() => {
    const saved = window.localStorage.getItem("allroad_theme");
    if (saved === "light" || saved === "dark") setTheme(saved);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("allroad_theme", theme);
  }, [theme]);

  const resetSession = useCallback(() => {
    clientRef.current?.stop();
    clientRef.current = null;
    setUser(null);
    setPhase("auth");
    setConversations([]);
    setConvCursor(null);
    setActiveId(null);
    activeIdRef.current = null;
    setMessages([]);
    setStreaming(null);
    setAgentStatus(null);
    setModels([]);
    setAgents([]);
    setView("chat");
    setWsStatus("offline");
    wsStatusRef.current = "offline";
  }, []);

  const logout = useCallback(() => {
    clearTokens();
    resetSession();
  }, [resetSession]);

  // ---------- boot: 已有 token 则恢复登录 ----------
  useEffect(() => {
    const t = getAccessToken() || getRefreshToken();
    if (!t) {
      setPhase("auth");
      return;
    }
    endpoints
      .me()
      .then((u) => {
        setUser(u);
        setPhase("app");
      })
      .catch(() => {
        clearTokens();
        setPhase("auth");
      });
  }, []);

  useEffect(() => {
    const onLogout = () => resetSession();
    window.addEventListener("allroad:logout", onLogout);
    return () => window.removeEventListener("allroad:logout", onLogout);
  }, [resetSession]);

  // ---------- data loaders ----------
  const loadConversations = useCallback(
    async (cursor?: string | null) => {
      try {
        const res = await endpoints.conversations(cursor ?? null);
        setConversations((prev) => {
          if (!cursor) return res.items;
          const existing = new Set(prev.map((c) => c.id));
          return [...prev, ...res.items.filter((i) => !existing.has(i.id))];
        });
        setConvCursor(res.next_cursor);
      } catch (e) {
        showToast(e instanceof ApiError ? e.message : "加载会话失败", true);
      }
    },
    [showToast],
  );

  const refreshMessages = useCallback(async (convId: string) => {
    try {
      const list = await endpoints.messages(convId);
      if (activeIdRef.current === convId) setMessages(list);
    } catch {
      /* ignore */
    }
  }, []);

  // ---------- WS 事件处理 ----------
  const handleEvent = useCallback(
    (ev: StreamEvent) => {
      const p = ev.payload || {};
      if (ev.type === "message.created") {
        const msg = p.message as Message | undefined;
        if (!msg) return;
        const isRecent = Date.now() - new Date(ev.ts).getTime() < 30000;
        setConversations((prev) => {
          const idx = prev.findIndex((c) => c.id === msg.conversation_id);
          if (idx === -1) {
            if (isRecent) void loadConversations(null);
            return prev;
          }
          if (!isRecent) return prev;
          const updated = { ...prev[idx], updated_at: msg.created_at };
          return [updated, ...prev.filter((c) => c.id !== msg.conversation_id)];
        });
        if (msg.conversation_id === activeIdRef.current) {
          setMessages((prev) =>
            prev.some((m) => m.id === msg.id) ? prev : [...prev, msg].sort((a, b) => a.seq - b.seq),
          );
          setStreaming((prev) => (prev && prev.messageId === msg.id ? null : prev));
          if (msg.role === "assistant") setAgentStatus(null);
        }
      } else if (ev.type === "message.delta") {
        if (p.conversation_id !== activeIdRef.current) return;
        setStreaming((prev) =>
          prev && prev.messageId === p.message_id
            ? { messageId: prev.messageId, content: prev.content + (p.delta || "") }
            : { messageId: p.message_id as string, content: (p.delta as string) || "" },
        );
      } else if (ev.type === "agent.status") {
        if (p.conversation_id !== activeIdRef.current) return;
        if (p.status === "thinking") {
          setAgentStatus({ status: "thinking" });
        } else if (p.status === "error") {
          setAgentStatus({ status: "error", detail: p.detail });
          setStreaming(null);
        } else if (p.status === "done") {
          setAgentStatus(null);
        }
      } else if (ev.type === "conversation.updated") {
        setConversations((prev) =>
          prev.map((c) => (c.id === p.conversation_id ? { ...c, ...(p.patch || {}) } : c)),
        );
      }
    },
    [loadConversations],
  );

  // ---------- 登录后：加载会话/模型 + 建立 WS ----------
  useEffect(() => {
    if (!user) return;
    void loadConversations(null);
    endpoints.availableModels().then(setModels).catch(() => {});
    const client = new StreamClient(handleEvent, (s) => {
      wsStatusRef.current = s;
      setWsStatus(s);
    });
    clientRef.current = client;
    void client.start();
    return () => {
      client.stop();
      clientRef.current = null;
    };
  }, [user, handleEvent, loadConversations]);

  // ---------- 进入对话页时刷新智能体列表（供会话绑定选择） ----------
  useEffect(() => {
    if (!user || view !== "chat") return;
    endpoints.agents().then(setAgents).catch(() => {});
  }, [user, view]);

  // ---------- 会话操作 ----------
  const selectConversation = useCallback(
    async (id: string) => {
      setActiveId(id);
      activeIdRef.current = id;
      setView("chat");
      setStreaming(null);
      setAgentStatus(null);
      setMessages([]);
      setLoadingMessages(true);
      try {
        const list = await endpoints.messages(id);
        if (activeIdRef.current === id) setMessages(list);
      } catch (e) {
        showToast(e instanceof ApiError ? e.message : "加载消息失败", true);
      } finally {
        setLoadingMessages(false);
      }
    },
    [showToast],
  );

  const newConversation = useCallback(async () => {
    try {
      const c = await endpoints.createConversation({});
      setConversations((prev) => [c, ...prev]);
      setActiveId(c.id);
      activeIdRef.current = c.id;
      setMessages([]);
      setStreaming(null);
      setAgentStatus(null);
      setView("chat");
      setSidebarOpen(false);
    } catch (e) {
      showToast(e instanceof ApiError ? e.message : "新建会话失败", true);
    }
  }, [showToast]);

  const loadMoreConversations = useCallback(async () => {
    if (!convCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      await loadConversations(convCursor);
    } finally {
      setLoadingMore(false);
    }
  }, [convCursor, loadingMore, loadConversations]);

  const send = useCallback(
    async (text: string) => {
      let convId = activeIdRef.current;
      try {
        if (!convId) {
          const c = await endpoints.createConversation({});
          convId = c.id;
          setConversations((prev) => [c, ...prev]);
          setActiveId(c.id);
          activeIdRef.current = c.id;
          setMessages([]);
        }
        if (wsStatusRef.current === "connected") setAgentStatus({ status: "thinking" });
        const msg = await endpoints.sendMessage(convId, text);
        setMessages((prev) =>
          prev.some((m) => m.id === msg.id) ? prev : [...prev, msg].sort((a, b) => a.seq - b.seq),
        );
        if (wsStatusRef.current !== "connected") {
          setTimeout(() => {
            if (activeIdRef.current === convId) void refreshMessages(convId as string);
          }, 2500);
        }
      } catch (e) {
        setAgentStatus(null);
        showToast(e instanceof ApiError ? e.message : "发送失败", true);
      }
    },
    [showToast, refreshMessages],
  );

  const regenerate = useCallback(
    async (messageId: string) => {
      const convId = activeIdRef.current;
      if (!convId) return;
      try {
        setMessages((prev) => prev.filter((m) => m.id !== messageId));
        setStreaming(null);
        if (wsStatusRef.current === "connected") setAgentStatus({ status: "thinking" });
        await endpoints.regenerate(convId, messageId);
        if (wsStatusRef.current !== "connected") {
          setTimeout(() => {
            if (activeIdRef.current === convId) void refreshMessages(convId);
          }, 2500);
        }
      } catch (e) {
        showToast(e instanceof ApiError ? e.message : "重新生成失败", true);
        void refreshMessages(convId);
      }
    },
    [showToast, refreshMessages],
  );

  const selectModel = useCallback(
    async (modelId: string | null) => {
      let convId = activeIdRef.current;
      try {
        if (!convId) {
          const c = await endpoints.createConversation({ model_id: modelId });
          setConversations((prev) => [c, ...prev]);
          setActiveId(c.id);
          activeIdRef.current = c.id;
          setMessages([]);
          return;
        }
        const updated = await endpoints.patchConversation(convId, { model_id: modelId });
        setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      } catch (e) {
        showToast(e instanceof ApiError ? e.message : "切换模型失败", true);
      }
    },
    [showToast],
  );

  const selectAgent = useCallback(
    async (agentId: string | null) => {
      let convId = activeIdRef.current;
      try {
        if (!convId) {
          const c = await endpoints.createConversation({ agent_id: agentId });
          setConversations((prev) => [c, ...prev]);
          setActiveId(c.id);
          activeIdRef.current = c.id;
          setMessages([]);
          return;
        }
        const updated = await endpoints.patchConversation(convId, { agent_id: agentId });
        setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      } catch (e) {
        showToast(e instanceof ApiError ? e.message : "切换智能体失败", true);
      }
    },
    [showToast],
  );

  const startChatWithAgent = useCallback(
    async (agentId: string) => {
      try {
        const c = await endpoints.createConversation({ agent_id: agentId });
        setConversations((prev) => [c, ...prev]);
        setActiveId(c.id);
        activeIdRef.current = c.id;
        setMessages([]);
        setStreaming(null);
        setAgentStatus(null);
        setView("chat");
      } catch (e) {
        showToast(e instanceof ApiError ? e.message : "新建会话失败", true);
      }
    },
    [showToast],
  );

  const openRename = useCallback((c: Conversation | null) => {
    if (!c) return;
    setRenameTarget(c);
    setRenameText(c.title || "");
  }, []);

  const confirmRename = useCallback(async () => {
    if (!renameTarget) return;
    const title = renameText.trim();
    if (!title) {
      showToast("标题不能为空", true);
      return;
    }
    try {
      const updated = await endpoints.patchConversation(renameTarget.id, { title });
      setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setRenameTarget(null);
      showToast("已重命名");
    } catch (e) {
      showToast(e instanceof ApiError ? e.message : "重命名失败", true);
    }
  }, [renameTarget, renameText, showToast]);

  // ---------- ⌘K 快速搜索 ----------
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (phase === "loading") {
    return (
      <div className="auth-wrap">
        <div className="hint">正在连接 AllRoad 中枢…</div>
      </div>
    );
  }
  if (phase === "auth" || !user) {
    return (
      <AuthScreen
        onAuthed={(u) => {
          setUser(u);
          setPhase("app");
        }}
      />
    );
  }

  const activeConversation = conversations.find((c) => c.id === activeId) || null;

  return (
    <div className="app">
      <Sidebar
        user={user}
        view={view}
        onView={(v) => setView(v)}
        conversations={conversations}
        activeId={activeId}
        onSelect={(id) => void selectConversation(id)}
        onNew={() => void newConversation()}
        onRename={(c) => openRename(c)}
        onLoadMore={() => void loadMoreConversations()}
        hasMore={Boolean(convCursor)}
        loadingMore={loadingMore}
        onSearch={() => setSearchOpen(true)}
        onLogout={logout}
        wsStatus={wsStatus}
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
      />
      {sidebarOpen && <div className="side-mask" onClick={() => setSidebarOpen(false)} />}

      <main className="main">
        <div className="mobile-bar">
          <button className="btn ghost sm" onClick={() => setSidebarOpen(true)} title="菜单">☰</button>
          <div className="brand-name" style={{ fontSize: 15 }}>AllRoad</div>
          <span className="spacer" />
          <button className="btn ghost sm" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? "☀️" : "🌙"}
          </button>
        </div>

        {view === "chat" && (
          <ChatView
            conversation={activeConversation}
            messages={messages}
            streaming={streaming}
            agentStatus={agentStatus}
            models={models}
            agents={agents}
            onSelectModel={(id) => void selectModel(id)}
            onSelectAgent={(id) => void selectAgent(id)}
            onSend={send}
            onRegenerate={(id) => void regenerate(id)}
            onRenameClick={() => openRename(activeConversation)}
            loading={loadingMessages}
          />
        )}
        {view === "agents" && (
          <AgentsView onToast={showToast} onStartChat={(id) => void startChatWithAgent(id)} />
        )}
        {view === "skills" && <SkillsView onToast={showToast} />}
        {view === "models" && <ModelsView onToast={showToast} />}
        {view === "usage" && <UsageView onToast={showToast} />}
        {view === "tasks" && <TasksView onToast={showToast} />}
        {view === "devices" && <DevicesView onToast={showToast} />}
        {view === "settings" && (
          <SettingsView
            user={user}
            theme={theme}
            onTheme={setTheme}
            onLogout={logout}
            onToast={showToast}
          />
        )}
        {view === "knowledge" && <Placeholder view="knowledge" />}
      </main>

      <QuickSearch
        open={searchOpen}
        onClose={() => setSearchOpen(false)}
        conversations={conversations}
        onPickConversation={(id) => void selectConversation(id)}
        onPickView={(v) => setView(v)}
        onNew={() => void newConversation()}
      />

      {renameTarget && (
        <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setRenameTarget(null)}>
          <div className="modal" style={{ maxWidth: 420 }}>
            <div className="modal-head">
              <div className="card-title">重命名会话</div>
            </div>
            <div className="modal-body">
              <input
                className="input"
                value={renameText}
                autoFocus
                maxLength={200}
                onChange={(e) => setRenameText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void confirmRename();
                  if (e.key === "Escape") setRenameTarget(null);
                }}
              />
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setRenameTarget(null)}>取消</button>
              <button className="btn primary" onClick={() => void confirmRename()}>保存</button>
            </div>
          </div>
        </div>
      )}

      {toast && <div className={`toast ${toast.error ? "error" : ""}`}>{toast.text}</div>}
    </div>
  );
}
