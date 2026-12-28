"use client";

export type User = { id: string; username: string; status: string; daily_cost_budget?: number | null; totp_enabled?: boolean; created_at: string };
export type TokenPair = { access_token: string; refresh_token: string | null; token_type: string; expires_in: number };
export type Conversation = {
  id: string;
  title: string;
  agent_id: string | null;
  model_id: string | null;
  created_at: string;
  updated_at: string;
};
export type ConversationList = { items: Conversation[]; next_cursor: string | null };
export type Message = {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  metadata: Record<string, unknown>;
  seq: number;
  created_at: string;
};
export type Provider = {
  id: string;
  type: string;
  label: string | null;
  base_url: string;
  enabled: boolean;
  has_credentials: boolean;
};
export type Model = {
  id: string;
  provider_id: string;
  model_key: string;
  display_name: string | null;
  capabilities: string[];
  ctx_len: number | null;
  enabled: boolean;
  price_in: number | null;
  price_out: number | null;
};
export type AvailableModel = {
  id: string;
  display_name: string | null;
  provider_label: string | null;
  capabilities: string[];
};
export type ModelBinding = {
  purpose: string;
  model_id: string;
  fallback_ids: string[];
  params: Record<string, unknown>;
};
export type Device = {
  id: string;
  name: string;
  platform: string;
  last_seen_at: string | null;
  revoked: boolean;
  is_current: boolean;
};
export type TestResult = { ok: boolean; latency_ms?: number; detail?: string };
export type AgentExample = {
  title?: string | null;
  user: string;
  assistant: string;
  enabled: boolean;
  order: number;
};
export type Agent = {
  id: string;
  name: string;
  icon: string | null;
  description: string | null;
  system_prompt: string;
  tone: string | null;
  opening: string | null;
  examples: AgentExample[];
  tool_allowlist: string[];
  kb_connector_ids: string[];
  default_model_id: string | null;
  params: Record<string, unknown>;
  skill_ids: string[];
  enabled: boolean;
  created_at: string;
  updated_at: string;
};
export type AgentInput = {
  name: string;
  icon?: string | null;
  description?: string | null;
  system_prompt: string;
  tone?: string | null;
  opening?: string | null;
  examples?: AgentExample[];
  tool_allowlist?: string[];
  kb_connector_ids?: string[];
  default_model_id?: string | null;
  params?: Record<string, unknown>;
  skill_ids?: string[];
  enabled?: boolean;
};
export type Skill = {
  id: string;
  name: string;
  description: string | null;
  system_prompt: string;
  examples: AgentExample[];
  tool_allowlist: string[];
  kb_connector_ids: string[];
  model_id: string | null;
  enabled: boolean;
  created_at: string;
  updated_at: string;
};
export type SkillInput = {
  name: string;
  description?: string | null;
  system_prompt: string;
  examples?: AgentExample[];
  tool_allowlist?: string[];
  kb_connector_ids?: string[];
  model_id?: string | null;
  enabled?: boolean;
};
export type UsageSummary = {
  user_id: string | null;
  model_id: string | null;
  day: string | null;
  requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost: number;
};
export type ToolInfo = {
  name: string;
  description: string;
  parameters: Record<string, unknown>;
  source?: "builtin" | "mcp";
  server_name?: string | null;
};
export type McpServer = {
  id: string;
  name: string;
  transport: "stdio" | "http";
  command: string | null;
  args: string[];
  url: string | null;
  enabled: boolean;
  has_env: boolean;
  has_headers: boolean;
  created_at: string;
  updated_at: string;
};
export type McpServerInput = {
  name?: string;
  transport?: "stdio" | "http";
  command?: string | null;
  args?: string[];
  env?: Record<string, string>;
  url?: string | null;
  headers?: Record<string, string>;
  enabled?: boolean;
};
export type McpTestResult = {
  ok: boolean;
  tools: { name: string; description: string }[];
  error: string | null;
};
export type KBConnector = {
  id: string;
  name: string;
  type: "ragflow" | "dify" | "fastgpt" | "qanything" | "custom";
  endpoint: string;
  config: Record<string, unknown>;
  enabled: boolean;
  has_credentials: boolean;
  created_at: string;
  updated_at: string;
};
export type KBConnectorInput = {
  name?: string;
  type?: KBConnector["type"];
  endpoint?: string;
  api_key?: string | null;
  config?: Record<string, unknown>;
  enabled?: boolean;
};
export type KBChunk = { content: string; score: number | null; title: string | null };
export type KBRetrievalRecord = {
  id: string;
  connector_id: string | null;
  query: string;
  top_k: number;
  result_meta: Record<string, unknown> | null;
  created_at: string;
};
export type ModelAttemptStat = {
  model_key: string;
  attempts: number;
  failures: number;
  canceled: number;
  success_rate: number;
};
export type BudgetStatus = "unset" | "ok" | "warning" | "exceeded";
export type UsageResponse = UsageSummary & {
  items: UsageSummary[];
  attempts_total?: number;
  failed_attempts?: number;
  canceled_attempts?: number;
  fallback_requests?: number;
  model_stats?: ModelAttemptStat[];
  daily_cost_budget?: number | null;
  today_cost?: number;
  budget_status?: BudgetStatus;
};
export type MemoryKind = "fact" | "preference" | "profile" | "project";
export type Memory = {
  id: string;
  kind: MemoryKind;
  content: string;
  created_at: string;
  updated_at: string;
};
export type ScheduleKind = "interval" | "daily" | "weekly" | "cron";
export type ScheduledTask = {
  id: string;
  name: string;
  prompt: string;
  agent_id: string | null;
  model_id: string | null;
  schedule_kind: ScheduleKind;
  interval_minutes: number | null;
  time_of_day: string | null;
  weekdays: number[];
  cron_expr: string | null;
  timezone: string;
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: "running" | "succeeded" | "failed" | "canceled" | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
};
export type ScheduledTaskInput = {
  name?: string;
  prompt?: string;
  agent_id?: string | null;
  model_id?: string | null;
  schedule_kind?: ScheduleKind;
  interval_minutes?: number | null;
  time_of_day?: string | null;
  weekdays?: number[];
  cron_expr?: string | null;
  timezone?: string;
  enabled?: boolean;
};
export type TaskRun = {
  id: string;
  task_id: string;
  conversation_id: string | null;
  status: "running" | "succeeded" | "failed" | "canceled";
  result: Record<string, unknown> | null;
  error: string | null;
  started_at: string;
  finished_at: string | null;
};

export class ApiError extends Error {
  code: string;
  status: number;
  details?: unknown;
  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

const ACCESS_KEY = "allroad_access";
const REFRESH_KEY = "allroad_refresh";
const AUTH_MODE_KEY = "allroad_auth_mode";
const REQUEST_TIMEOUT_MS = 20000;

let memoryAccessToken: string | null = null;

export function apiBase(): string {
  return process.env.NEXT_PUBLIC_API_BASE || "";
}

function isHttpsPage(): boolean {
  return typeof window !== "undefined" && window.location.protocol === "https:";
}

/** Web 端在 HTTPS 下使用 Cookie 模式（refresh_token 存 HttpOnly Cookie，access_token 只放内存）。 */
export function getAuthMode(): "cookie" | "bearer" {
  if (typeof window === "undefined") return "bearer";
  const saved = window.localStorage.getItem(AUTH_MODE_KEY);
  if (saved === "cookie" || saved === "bearer") return saved;
  return isHttpsPage() ? "cookie" : "bearer";
}

function tokenModeForLogin(): "cookie" | "bearer" {
  return isHttpsPage() ? "cookie" : "bearer";
}

function isJwtUsable(token: string): boolean {
  try {
    const part = token.split(".")[1];
    if (!part) return true;
    const b64 = part.replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    const payload = JSON.parse(atob(padded)) as { exp?: number };
    if (typeof payload.exp !== "number") return true;
    return payload.exp * 1000 > Date.now() + 5000;
  } catch {
    return true;
  }
}

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  const token = memoryAccessToken || window.localStorage.getItem(ACCESS_KEY);
  if (!token) return null;
  if (!isJwtUsable(token)) {
    if (memoryAccessToken === token) memoryAccessToken = null;
    window.localStorage.removeItem(ACCESS_KEY);
    return null;
  }
  return token;
}

export function getRefreshToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(REFRESH_KEY);
}

export function hasSessionHint(): boolean {
  if (typeof window === "undefined") return false;
  if (memoryAccessToken || window.localStorage.getItem(ACCESS_KEY) || window.localStorage.getItem(REFRESH_KEY)) {
    return true;
  }
  // 仅当此前确实以 Cookie 模式登录过（存在显式标记）才尝试恢复
  return window.localStorage.getItem(AUTH_MODE_KEY) === "cookie";
}

export function setTokens(pair: TokenPair): void {
  if (!pair.refresh_token) {
    // Cookie 模式：refresh_token 在 HttpOnly Cookie 中，access_token 仅保存在内存
    memoryAccessToken = pair.access_token;
    window.localStorage.setItem(AUTH_MODE_KEY, "cookie");
    window.localStorage.removeItem(ACCESS_KEY);
    window.localStorage.removeItem(REFRESH_KEY);
    return;
  }
  memoryAccessToken = null;
  window.localStorage.setItem(ACCESS_KEY, pair.access_token);
  window.localStorage.setItem(REFRESH_KEY, pair.refresh_token);
  window.localStorage.setItem(AUTH_MODE_KEY, "bearer");
}

export function clearTokens(): void {
  memoryAccessToken = null;
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(ACCESS_KEY);
  window.localStorage.removeItem(REFRESH_KEY);
  window.localStorage.removeItem(AUTH_MODE_KEY);
}

function emitLogout(): void {
  clearTokens();
  if (typeof window !== "undefined") window.dispatchEvent(new Event("allroad:logout"));
}

async function fetchWithTimeout(input: string, init: RequestInit = {}, timeoutMs = REQUEST_TIMEOUT_MS): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(input, { ...init, signal: controller.signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError(0, "TIMEOUT", "请求超时，请检查网络后重试");
    }
    throw new ApiError(0, "NETWORK_ERROR", "网络连接失败，请检查服务是否可达");
  } finally {
    clearTimeout(timer);
  }
}

let refreshing: Promise<TokenPair | null> | null = null;

export async function refreshTokens(): Promise<TokenPair | null> {
  if (refreshing) return refreshing;
  refreshing = (async () => {
    try {
      if (getAuthMode() === "cookie") {
        const resp = await fetchWithTimeout(`${apiBase()}/v1/auth/refresh`, {
          method: "POST",
          credentials: "include",
          headers: { "X-Requested-With": "allroad-web" },
        });
        if (!resp.ok) return null;
        const pair = (await resp.json()) as TokenPair;
        memoryAccessToken = pair.access_token;
        window.localStorage.setItem(AUTH_MODE_KEY, "cookie");
        return pair;
      }
      const rt = getRefreshToken();
      if (!rt) return null;
      const resp = await fetchWithTimeout(`${apiBase()}/v1/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: rt }),
      });
      if (!resp.ok) return null;
      const pair = (await resp.json()) as TokenPair;
      setTokens(pair);
      return pair;
    } catch {
      return null;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

export async function ensureAccessToken(): Promise<string | null> {
  const token = getAccessToken();
  if (token) return token;
  const pair = await refreshTokens();
  return pair ? pair.access_token : null;
}

/** 退出登录：先调用后端吊销当前刷新令牌/设备，再清理本地凭证（失败也清理本地）。 */
export async function logoutSession(): Promise<void> {
  try {
    if (getAuthMode() === "cookie") {
      await fetchWithTimeout(
        `${apiBase()}/v1/auth/logout`,
        { method: "POST", credentials: "include", headers: { "X-Requested-With": "allroad-web" } },
        8000,
      );
    } else {
      const rt = getRefreshToken();
      await fetchWithTimeout(
        `${apiBase()}/v1/auth/logout`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: rt }),
        },
        8000,
      );
    }
  } catch {
    /* 网络异常不阻塞本地退出 */
  }
  clearTokens();
}

type RequestOptions = {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  auth?: boolean;
  retry?: boolean;
  credentials?: RequestCredentials;
};

export async function apiWithMeta<T>(
  path: string,
  options: RequestOptions = {},
): Promise<{ data: T; headers: Headers }> {
  const { method = "GET", body, headers = {}, auth = true, retry = true } = options;
  const finalHeaders: Record<string, string> = { ...headers };
  if (body !== undefined) finalHeaders["Content-Type"] = "application/json";
  if (auth) {
    const token = getAccessToken();
    if (token) finalHeaders["Authorization"] = `Bearer ${token}`;
  }
  const credentials: RequestCredentials =
    options.credentials ?? (getAuthMode() === "cookie" ? "include" : "same-origin");
  let resp: Response;
  try {
    resp = await fetchWithTimeout(`${apiBase()}${path}`, {
      method,
      headers: finalHeaders,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      credentials,
    });
  } catch (err) {
    if (err instanceof ApiError) throw err;
    throw new ApiError(0, "NETWORK_ERROR", "网络连接失败，请检查服务是否可达");
  }
  if (resp.status === 401 && auth && retry) {
    const pair = await refreshTokens();
    if (pair) {
      return apiWithMeta<T>(path, { ...options, retry: false });
    }
    emitLogout();
    throw new ApiError(401, "AUTH_TOKEN_INVALID", "登录已失效，请重新登录");
  }
  if (resp.status === 204) return { data: undefined as T, headers: resp.headers };
  const text = await resp.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!resp.ok) {
    const err = (data || {}) as { code?: string; message?: string; details?: unknown };
    throw new ApiError(resp.status, err.code || `HTTP_${resp.status}`, err.message || `请求失败（HTTP ${resp.status}）`, err.details);
  }
  return { data: data as T, headers: resp.headers };
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { data } = await apiWithMeta<T>(path, options);
  return data;
}

export function wsUrl(token: string, cursor: number): string {
  const base = apiBase();
  let origin: string;
  if (base) {
    origin = base.replace(/^http/, "ws");
  } else {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    origin = `${proto}//${window.location.host}`;
  }
  return `${origin}/v1/stream?token=${encodeURIComponent(token)}&cursor=${cursor}`;
}

function webDeviceName(): string {
  if (typeof navigator === "undefined") return "Web 浏览器";
  const ua = navigator.userAgent;
  const os = /Mac/.test(ua) ? "macOS" : /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Linux/.test(ua) ? "Linux" : "Web";
  const br = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "浏览器";
  return `${br} · ${os}`;
}

export const endpoints = {
  bootstrapStatus: () => api<{ initialized: boolean }>("/v1/auth/bootstrap-status", { auth: false }),
  bootstrap: (username: string, password: string) =>
    api<TokenPair>("/v1/auth/bootstrap", {
      method: "POST",
      body: { username, password, token_mode: tokenModeForLogin() },
      auth: false,
      credentials: tokenModeForLogin() === "cookie" ? "include" : "same-origin",
    }),
  login: (username: string, password: string, remember_me: boolean, totp_code?: string) =>
    api<TokenPair>("/v1/auth/login", {
      method: "POST",
      body: {
        username,
        password,
        remember_me,
        ...(totp_code ? { totp_code } : {}),
        token_mode: tokenModeForLogin(),
        device_name: webDeviceName(),
        platform: "web",
      },
      auth: false,
      credentials: tokenModeForLogin() === "cookie" ? "include" : "same-origin",
    }),
  logout: () => logoutSession(),
  me: () => api<User>("/v1/me"),
  totpSetup: () => api<{ secret: string; otpauth_uri: string }>("/v1/me/totp/setup", { method: "POST", body: {} }),
  totpEnable: (code: string) => api<void>("/v1/me/totp/enable", { method: "POST", body: { code } }),
  totpDisable: (password: string, code: string) =>
    api<void>("/v1/me/totp/disable", { method: "POST", body: { password, code } }),
  updateBudget: (daily_cost_budget: number | null) =>
    api<User>("/v1/me/budget", { method: "PUT", body: { daily_cost_budget } }),
  changePassword: (current_password: string, new_password: string) =>
    api<void>("/v1/me/password", { method: "PUT", body: { current_password, new_password } }),

  conversations: (cursor?: string | null, limit = 30) =>
    api<ConversationList>(
      `/v1/conversations?limit=${limit}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`,
    ),
  createConversation: (body: { title?: string; agent_id?: string | null; model_id?: string | null } = {}) =>
    api<Conversation>("/v1/conversations", { method: "POST", body }),
  patchConversation: (id: string, body: { title?: string; agent_id?: string | null; model_id?: string | null }) =>
    api<Conversation>(`/v1/conversations/${id}`, { method: "PATCH", body }),
  deleteConversation: (id: string) => api<void>(`/v1/conversations/${id}`, { method: "DELETE" }),
  stopConversation: (id: string) =>
    api<{ conversation_id: string; requested: boolean }>(`/v1/conversations/${id}/stop`, { method: "POST" }),
  messages: async (conversationId: string, afterSeq = 0, limit = 100): Promise<Message[]> => {
    const all: Message[] = [];
    let after = afterSeq;
    for (let i = 0; i < 20; i += 1) {
      const page = await api<Message[]>(
        `/v1/conversations/${conversationId}/messages?after_seq=${after}&limit=${limit}`,
      );
      all.push(...page);
      if (page.length < limit) break;
      after = page[page.length - 1].seq;
    }
    return all;
  },
  sendMessage: (conversationId: string, content: string, modelId?: string | null) =>
    api<Message>(`/v1/conversations/${conversationId}/messages`, {
      method: "POST",
      body: { content, ...(modelId ? { model_id: modelId } : {}) },
    }),
  regenerate: (conversationId: string, messageId: string) =>
    api<Message>(`/v1/conversations/${conversationId}/messages/${messageId}/regenerate`, { method: "POST" }),

  providers: () => api<Provider[]>("/v1/providers"),
  createProvider: (body: { type: string; base_url: string; credentials: string; label?: string; enabled?: boolean }) =>
    api<Provider>("/v1/providers", { method: "POST", body }),
  patchProvider: (
    id: string,
    body: { type?: string; base_url?: string; credentials?: string; label?: string | null; enabled?: boolean },
  ) => api<Provider>(`/v1/providers/${id}`, { method: "PATCH", body }),
  deleteProvider: (id: string) => api<void>(`/v1/providers/${id}`, { method: "DELETE" }),
  testProvider: (id: string) => api<TestResult>(`/v1/providers/${id}/test`, { method: "POST" }),

  models: () => api<Model[]>("/v1/models"),
  createModel: (body: {
    provider_id: string;
    model_key: string;
    display_name?: string;
    capabilities?: string[];
    ctx_len?: number;
    enabled?: boolean;
    price_in?: number | null;
    price_out?: number | null;
  }) => api<Model>("/v1/models", { method: "POST", body }),
  patchModel: (
    id: string,
    body: {
      display_name?: string | null;
      capabilities?: string[];
      ctx_len?: number | null;
      enabled?: boolean;
      price_in?: number | null;
      price_out?: number | null;
    },
  ) => api<Model>(`/v1/models/${id}`, { method: "PATCH", body }),
  deleteModel: (id: string) => api<void>(`/v1/models/${id}`, { method: "DELETE" }),
  availableModels: () => api<AvailableModel[]>("/v1/models/available"),

  bindings: () => api<ModelBinding[]>("/v1/model-bindings"),
  putBindings: (bindings: ModelBinding[]) =>
    api<ModelBinding[]>("/v1/model-bindings", { method: "PUT", body: { bindings } }),

  devices: () => api<Device[]>("/v1/devices"),
  deleteDevice: (id: string) => api<void>(`/v1/devices/${id}`, { method: "DELETE" }),
  cleanupDevices: () => api<{ deleted: number }>("/v1/devices/cleanup-revoked", { method: "POST" }),

  agents: (params?: { favorite?: boolean; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.favorite !== undefined) qs.set("favorite", String(params.favorite));
    if (params?.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return api<Agent[]>(`/v1/agents${suffix}`);
  },
  createAgent: (body: AgentInput) => api<Agent>("/v1/agents", { method: "POST", body }),
  patchAgent: (id: string, body: Partial<AgentInput>) => api<Agent>(`/v1/agents/${id}`, { method: "PATCH", body }),
  deleteAgent: (id: string) => api<void>(`/v1/agents/${id}`, { method: "DELETE" }),
  favoriteAgent: (id: string) => api<void>(`/v1/agents/${id}/favorite`, { method: "POST" }),
  unfavoriteAgent: (id: string) => api<void>(`/v1/agents/${id}/favorite`, { method: "DELETE" }),

  skills: () => api<Skill[]>("/v1/skills"),
  createSkill: (body: SkillInput) => api<Skill>("/v1/skills", { method: "POST", body }),
  patchSkill: (id: string, body: Partial<SkillInput>) => api<Skill>(`/v1/skills/${id}`, { method: "PATCH", body }),
  deleteSkill: (id: string) => api<void>(`/v1/skills/${id}`, { method: "DELETE" }),

  usage: (params?: { date_from?: string; date_to?: string }) => {
    const qs = new URLSearchParams();
    if (params?.date_from) qs.set("date_from", params.date_from);
    if (params?.date_to) qs.set("date_to", params.date_to);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return api<UsageResponse>(`/v1/usage${suffix}`);
  },

  tools: () => api<ToolInfo[]>("/v1/tools"),
  mcpServers: () => api<McpServer[]>("/v1/mcp/servers"),
  createMcpServer: (body: McpServerInput) => api<McpServer>("/v1/mcp/servers", { method: "POST", body }),
  patchMcpServer: (id: string, body: McpServerInput) =>
    api<McpServer>(`/v1/mcp/servers/${id}`, { method: "PATCH", body }),
  deleteMcpServer: (id: string) => api<void>(`/v1/mcp/servers/${id}`, { method: "DELETE" }),
  testMcpServer: (id: string) => api<McpTestResult>(`/v1/mcp/servers/${id}/test`, { method: "POST", body: {} }),
  kbConnectors: () => api<KBConnector[]>("/v1/kb/connectors"),
  createKbConnector: (body: KBConnectorInput) => api<KBConnector>("/v1/kb/connectors", { method: "POST", body }),
  patchKbConnector: (id: string, body: KBConnectorInput) => api<KBConnector>(`/v1/kb/connectors/${id}`, { method: "PATCH", body }),
  deleteKbConnector: (id: string) => api<void>(`/v1/kb/connectors/${id}`, { method: "DELETE" }),
  queryKbConnector: (id: string, query: string, top_k = 5) =>
    api<{ connector_id: string; chunks: KBChunk[]; count: number }>(`/v1/kb/connectors/${id}/query`, {
      method: "POST",
      body: { query, top_k },
    }),
  kbRetrievals: () => api<KBRetrievalRecord[]>("/v1/kb/retrievals"),
  aiOptimize: (body: { kind: "agent_intro" | "agent_prompt" | "skill_intro" | "skill_prompt"; name?: string; current_text?: string; description?: string; model_id?: string | null }) =>
    api<{ text: string; model: string }>("/v1/ai/optimize", { method: "POST", body }),
  memories: (params?: { q?: string; kind?: string }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.kind) qs.set("kind", params.kind);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return api<Memory[]>(`/v1/memories${suffix}`);
  },
  createMemory: (body: { kind: MemoryKind; content: string }) =>
    api<Memory>("/v1/memories", { method: "POST", body }),
  patchMemory: (id: string, body: { kind?: MemoryKind; content?: string }) =>
    api<Memory>(`/v1/memories/${id}`, { method: "PATCH", body }),
  deleteMemory: (id: string) => api<void>(`/v1/memories/${id}`, { method: "DELETE" }),
  extractMemories: (conversation_id: string, last_n = 6) =>
    api<{ count: number; items: Memory[] }>("/v1/memories/extract", { method: "POST", body: { conversation_id, last_n } }),
  tasks: () => api<ScheduledTask[]>("/v1/tasks"),
  createTask: (body: ScheduledTaskInput) => api<ScheduledTask>("/v1/tasks", { method: "POST", body }),
  patchTask: (id: string, body: ScheduledTaskInput) =>
    api<ScheduledTask>(`/v1/tasks/${id}`, { method: "PATCH", body }),
  deleteTask: (id: string) => api<void>(`/v1/tasks/${id}`, { method: "DELETE" }),
  runTask: (id: string) => api<TaskRun>(`/v1/tasks/${id}/run`, { method: "POST", body: {} }),
  taskRuns: (id: string) => api<TaskRun[]>(`/v1/tasks/${id}/runs`),
};
