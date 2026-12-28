"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  clearTokens,
  endpoints,
  hasSessionHint,
  type Agent,
  type AvailableModel,
  type Conversation,
  type Message,
  type User,
} from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import { StreamClient, type ConnStatus, type StreamEvent } from "@/lib/ws";
import AgentsView from "./AgentsView";
import AuthScreen from "./AuthScreen";
import ChatView from "./ChatView";
import ConfirmDialog from "./ConfirmDialog";
import DevicesView from "./DevicesView";
import ModelsView from "./ModelsView";
import KnowledgeView from "./KnowledgeView";
import McpView from "./McpView";
import MemoryView from "./MemoryView";
import QuickSearch from "./QuickSearch";
import SettingsView from "./SettingsView";
import Sidebar, { type View } from "./Sidebar";
import SkillsView from "./SkillsView";
import TasksView from "./TasksView";
import UsageView from "./UsageView";

type Streaming = { messageId: string; content: string } | null;
type AgentStatus = { status: string; detail?: string } | null;
type Toast = { text: string; error?: boolean } | null;

const ROUTE_VIEWS: View[] = [
  "agents",
  "skills",
  "knowledge",
  "memory",
  "mcp",
  "models",
  "usage",
  "tasks",
  "devices",
  "settings",
];

const VIEW_TITLES: Record<View, string> = {
  chat: "对话",
  agents: "智能体",
  skills: "技能",
  knowledge: "知识库",
  memory: "长期记忆",
  mcp: "MCP 工具",
  models: "模型",
  usage: "用量与成本",
  tasks: "任务",
  devices: "设备与同步",
  settings: "个人设置",
};

function parseLocation(pathname: string): { view: View; conversationId: string | null } {
  const parts = pathname.split("/").filter(Boolean);
  if (parts.length === 0) return { view: "chat", conversationId: null };
  if (parts[0] === "chat") return { view: "chat", conversationId: parts[1] || null };
  if (ROUTE_VIEWS.includes(parts[0] as View)) return { view: parts[0] as View, conversationId: null };
  return { view: "chat", conversationId: null };
}

function pathFor(view: View, conversationId?: string | null): string {
  if (view === "chat") return conversationId ? `/chat/${conversationId}` : "/chat";
  return `/${view}`;
}

function pushPath(path: string): void {
  if (typeof window === "undefined") return;
  if (window.location.pathname !== path) window.history.pushState({}, "", path);
}

function replacePath(path: string): void {
  if (typeof window === "undefined") return;
  if (window.location.pathname !== path) window.history.replaceState({}, "", path);
}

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
  const [draftAgentId, setDraftAgentId] = useState<string | null>(null);
  const [draftModelId, setDraftModelId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Conversation | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [wsStatus, setWsStatus] = useState<ConnStatus>("offline");
  const [searchOpen, setSearchOpen] = useState(false);
  const [renameTarget, setRenameTarget] = useState<Conversation | null>(null);
  const [renameText, setRenameText] = useState("");

  const clientRef = useRef<StreamClient | null>(null);
  const activeIdRef = useRef<string | null>(null);
  const wsStatusRef = useRef<ConnStatus>("offline");
  const pendingRouteRef = useRef<{ view: View; conversationId: string | null } | null>(null);
  const routeReadyRef = useRef(false);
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
    setDraftAgentId(null);
    setDraftModelId(null);
    setDeleteTarget(null);
    setExportOpen(false);
    setView("chat");
    setWsStatus("offline");
    wsStatusRef.current = "offline";
  }, []);

  const logout = useCallback(() => {
    void (async () => {
      await endpoints.logout();
      replacePath("/chat");
      resetSession();
    })();
  }, [resetSession]);

  // ---------- 路由：挂载时解析当前地址 ----------
  useEffect(() => {
    if (routeReadyRef.current) return;
    routeReadyRef.current = true;
    const route = parseLocation(window.location.pathname);
    if (route.view === "chat" && !route.conversationId) {
      replacePath("/chat");
    }
    if (route.view !== "chat") setView(route.view);
    if (route.conversationId) pendingRouteRef.current = route;
  }, []);

  // ---------- boot: 已有会话线索（token 或 Cookie 模式）则尝试恢复登录 ----------
  useEffect(() => {
    if (!hasSessionHint()) {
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
        showToast(errorMessage(e, "加载会话失败"), true);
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
        } else if (p.status === "canceled") {
          setStreaming(null);
          setAgentStatus({ status: "canceled" });
        } else if (p.status === "done") {
          setAgentStatus(null);
        }
      } else if (ev.type === "conversation.updated") {
        setConversations((prev) =>
          prev.map((c) => (c.id === p.conversation_id ? { ...c, ...(p.patch || {}) } : c)),
        );
      } else if (ev.type === "conversation.deleted") {
        const cid = p.conversation_id as string;
        setConversations((prev) => prev.filter((c) => c.id !== cid));
        if (activeIdRef.current === cid) {
          setActiveId(null);
          activeIdRef.current = null;
          setMessages([]);
          setStreaming(null);
          setAgentStatus(null);
        }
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
    async (id: string, push = true) => {
      setActiveId(id);
      activeIdRef.current = id;
      setView("chat");
      if (push) pushPath(`/chat/${id}`);
      setDraftAgentId(null);
      setDraftModelId(null);
      setStreaming(null);
      setAgentStatus(null);
      setMessages([]);
      setLoadingMessages(true);
      try {
        const list = await endpoints.messages(id);
        if (activeIdRef.current === id) setMessages(list);
      } catch (e) {
        showToast(errorMessage(e, "加载消息失败"), true);
      } finally {
        setLoadingMessages(false);
      }
    },
    [showToast],
  );

  const newConversation = useCallback(() => {
    setActiveId(null);
    activeIdRef.current = null;
    setMessages([]);
    setStreaming(null);
    setAgentStatus(null);
    setDraftAgentId(null);
    setDraftModelId(null);
    setView("chat");
    pushPath("/chat");
    setSidebarOpen(false);
  }, []);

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
      let createdNew = false;
      try {
        if (!convId) {
          const c = await endpoints.createConversation({
            agent_id: draftAgentId,
            model_id: draftModelId,
          });
          convId = c.id;
          createdNew = true;
          setConversations((prev) => [c, ...prev]);
          setActiveId(c.id);
          activeIdRef.current = c.id;
          setMessages([]);
          setDraftAgentId(null);
          setDraftModelId(null);
          pushPath(`/chat/${c.id}`);
        }
        if (wsStatusRef.current === "connected") setAgentStatus({ status: "thinking" });
        const msg = await endpoints.sendMessage(convId, text);
        setMessages((prev) =>
          prev.some((m) => m.id === msg.id) ? prev : [...prev, msg].sort((a, b) => a.seq - b.seq),
        );
        if (createdNew) {
          // 首条消息已触发后端自动命名，立即刷新会话列表确保标题同步（WS 未连接时也生效）
          void loadConversations(null);
        }
        if (wsStatusRef.current !== "connected") {
          setTimeout(() => {
            if (activeIdRef.current === convId) void refreshMessages(convId as string);
          }, 2500);
        }
      } catch (e) {
        setAgentStatus(null);
        showToast(errorMessage(e, "发送失败"), true);
      }
    },
    [showToast, refreshMessages, draftAgentId, draftModelId, loadConversations],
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
        showToast(errorMessage(e, "重新生成失败"), true);
        void refreshMessages(convId);
      }
    },
    [showToast, refreshMessages],
  );

  const selectModel = useCallback(
    async (modelId: string | null) => {
      const convId = activeIdRef.current;
      if (!convId) {
        setDraftModelId(modelId);
        return;
      }
      try {
        const updated = await endpoints.patchConversation(convId, { model_id: modelId });
        setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      } catch (e) {
        showToast(errorMessage(e, "切换模型失败"), true);
      }
    },
    [showToast],
  );

  const selectAgent = useCallback(
    async (agentId: string | null) => {
      const convId = activeIdRef.current;
      if (!convId) {
        setDraftAgentId(agentId);
        return;
      }
      try {
        const updated = await endpoints.patchConversation(convId, { agent_id: agentId });
        setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      } catch (e) {
        showToast(errorMessage(e, "切换智能体失败"), true);
      }
    },
    [showToast],
  );

  const startChatWithAgent = useCallback((agentId: string) => {
    setActiveId(null);
    activeIdRef.current = null;
    setMessages([]);
    setStreaming(null);
    setAgentStatus(null);
    setDraftAgentId(agentId);
    setDraftModelId(null);
    setView("chat");
    pushPath("/chat");
  }, []);

  const stopGeneration = useCallback(async () => {
    const convId = activeIdRef.current;
    if (!convId) return;
    try {
      await endpoints.stopConversation(convId);
    } catch (e) {
      showToast(errorMessage(e, "停止生成失败"), true);
    }
  }, [showToast]);

  const confirmDeleteConversation = useCallback(async () => {
    if (!deleteTarget) return;
    const cid = deleteTarget.id;
    try {
      await endpoints.deleteConversation(cid);
      setConversations((prev) => prev.filter((c) => c.id !== cid));
      if (activeIdRef.current === cid) {
        setActiveId(null);
        activeIdRef.current = null;
        setMessages([]);
        setStreaming(null);
        setAgentStatus(null);
        pushPath("/chat");
      }
      setDeleteTarget(null);
      showToast("会话已删除");
    } catch (e) {
      showToast(errorMessage(e, "删除会话失败"), true);
    }
  }, [deleteTarget, showToast]);

  const downloadConversation = useCallback(
    (format: "md" | "json") => {
      const conv = conversations.find((c) => c.id === activeIdRef.current);
      if (!conv) return;
      let content = "";
      let mime = "text/markdown";
      let ext = "md";
      if (format === "json") {
        content = JSON.stringify(
          { exported_at: new Date().toISOString(), conversation: conv, messages },
          null,
          2,
        );
        mime = "application/json";
        ext = "json";
      } else {
        const agentName = conv.agent_id ? agents.find((a) => a.id === conv.agent_id)?.name : null;
        const lines: string[] = [
          `# ${conv.title || "新会话"}`,
          "",
          `- 会话 ID：${conv.id}`,
          `- 创建时间：${conv.created_at}`,
          `- 更新时间：${conv.updated_at}`,
          ...(agentName ? [`- 智能体：${agentName}`] : []),
          "",
        ];
        for (const m of messages) {
          const role = m.role === "user" ? "用户" : m.role === "assistant" ? "助手" : m.role;
          const model = typeof m.metadata?.model === "string" ? `（${m.metadata.model}）` : "";
          lines.push(`## ${role} · #${m.seq}${role === "助手" ? model : ""}`, "", m.content || "", "");
        }
        content = lines.join("\n");
      }
      const blob = new Blob([content], { type: `${mime};charset=utf-8` });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `allroad-${conv.id.slice(0, 8)}.${ext}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setExportOpen(false);
      showToast(`已导出 ${ext.toUpperCase()} 文件`);
    },
    [conversations, messages, agents, showToast],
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
      showToast(errorMessage(e, "重命名失败"), true);
    }
  }, [renameTarget, renameText, showToast]);

  // ---------- 登录后应用深链路由 ----------
  useEffect(() => {
    if (!user || phase !== "app") return;
    const route = pendingRouteRef.current || parseLocation(window.location.pathname);
    pendingRouteRef.current = null;
    if (route.view === "chat") {
      if (route.conversationId) {
        void selectConversation(route.conversationId, false);
      } else {
        setView("chat");
      }
    } else {
      setView(route.view);
    }
  }, [user, phase, selectConversation]);

  // ---------- 浏览器前进/后退 ----------
  useEffect(() => {
    const onPop = () => {
      const route = parseLocation(window.location.pathname);
      if (route.view === "chat") {
        if (route.conversationId) {
          if (activeIdRef.current !== route.conversationId) {
            void selectConversation(route.conversationId, false);
          }
        } else {
          setActiveId(null);
          activeIdRef.current = null;
          setMessages([]);
          setStreaming(null);
          setAgentStatus(null);
          setDraftAgentId(null);
          setDraftModelId(null);
          setView("chat");
        }
      } else {
        setView(route.view);
      }
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [selectConversation]);

  const navigateView = useCallback((v: View) => {
    setView(v);
    pushPath(pathFor(v, v === "chat" ? activeIdRef.current : null));
  }, []);

  // ---------- 文档标题 ----------
  useEffect(() => {
    const base = "AllRoad · 全域通途";
    if (typeof document === "undefined") return;
    if (view === "chat") {
      const conv = conversations.find((c) => c.id === activeId);
      document.title = conv ? `${conv.title || "新会话"} · AllRoad` : base;
    } else {
      document.title = `${VIEW_TITLES[view]} · AllRoad`;
    }
  }, [view, activeId, conversations]);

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
        onView={navigateView}
        conversations={conversations}
        activeId={activeId}
        onSelect={(id) => void selectConversation(id)}
        onNew={newConversation}
        onRename={(c) => openRename(c)}
        onDelete={(c) => setDeleteTarget(c)}
        onLoadMore={() => void loadMoreConversations()}
        hasMore={Boolean(convCursor)}
        loadingMore={loadingMore}
        onSearch={() => { setSidebarOpen(false); setSearchOpen(true); }}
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
            draftAgentId={draftAgentId}
            draftModelId={draftModelId}
            onSelectModel={(id) => void selectModel(id)}
            onSelectAgent={(id) => void selectAgent(id)}
            onSend={send}
            onStop={() => void stopGeneration()}
            onRegenerate={(id) => void regenerate(id)}
            onRenameClick={() => openRename(activeConversation)}
            onExportClick={() => setExportOpen(true)}
            loading={loadingMessages}
            onToast={showToast}
          />
        )}
        {view === "agents" && (
          <AgentsView onToast={showToast} onStartChat={(id) => void startChatWithAgent(id)} />
        )}
        {view === "skills" && <SkillsView onToast={showToast} />}
        {view === "models" && <ModelsView onToast={showToast} />}
        {view === "usage" && <UsageView onToast={showToast} />}
        {view === "tasks" && (
          <TasksView onToast={showToast} onOpenConversation={(id) => void selectConversation(id)} />
        )}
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
        {view === "knowledge" && <KnowledgeView onToast={showToast} />}
        {view === "mcp" && <McpView onToast={showToast} />}
        {view === "memory" && <MemoryView onToast={showToast} />}
      </main>

      <QuickSearch
        open={searchOpen}
        onClose={() => setSearchOpen(false)}
        conversations={conversations}
        onPickConversation={(id) => void selectConversation(id)}
        onPickView={navigateView}
        onNew={newConversation}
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
                aria-label="会话标题"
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

      {exportOpen && activeConversation && (
        <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setExportOpen(false)}>
          <div className="modal" style={{ maxWidth: 420 }} role="dialog" aria-modal="true" aria-label="导出会话">
            <div className="modal-head">
              <div className="card-title">导出会话</div>
            </div>
            <div className="modal-body">
              <div className="hint" style={{ marginBottom: 12 }}>
                导出「{activeConversation.title || "新会话"}」的 {messages.length} 条消息，保存到本地文件。
              </div>
              <div className="row" style={{ flexWrap: "wrap" }}>
                <button className="btn primary" onClick={() => downloadConversation("md")}>
                  下载 Markdown（.md）
                </button>
                <button className="btn" onClick={() => downloadConversation("json")}>
                  下载 JSON（.json）
                </button>
              </div>
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setExportOpen(false)}>
                取消
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="删除会话"
        message={`确定删除会话「${deleteTarget?.title || "新会话"}」？该会话的全部消息将被一并删除，且不可恢复。`}
        confirmText="删除"
        danger
        onConfirm={() => void confirmDeleteConversation()}
        onCancel={() => setDeleteTarget(null)}
      />

      {toast && <div className={`toast ${toast.error ? "error" : ""}`}>{toast.text}</div>}
    </div>
  );
}
