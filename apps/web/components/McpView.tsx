"use client";

import { useCallback, useEffect, useState } from "react";
import { endpoints, type McpServer, type McpServerInput, type McpTestResult } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import ConfirmDialog from "./ConfirmDialog";

type Props = { onToast: (text: string, error?: boolean) => void };

type FormState = {
  name: string;
  transport: "stdio" | "http";
  command: string;
  argsText: string;
  envText: string;
  url: string;
  headersText: string;
  enabled: boolean;
};

const EMPTY_FORM: FormState = {
  name: "",
  transport: "stdio",
  command: "",
  argsText: "",
  envText: "",
  url: "",
  headersText: "",
  enabled: true,
};

function parseArgs(text: string): string[] {
  const trimmed = text.trim();
  if (!trimmed) return [];
  if (trimmed.startsWith("[")) {
    try {
      const parsed = JSON.parse(trimmed);
      if (Array.isArray(parsed)) return parsed.map((x) => String(x));
    } catch {
      // 回退按行解析
    }
  }
  return trimmed
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
}

function parsePairs(text: string, sep: "=" | ":"): Record<string, string> {
  const out: Record<string, string> = {};
  for (const line of text.split("\n")) {
    const t = line.trim();
    if (!t || t.startsWith("#")) continue;
    const idx = t.indexOf(sep);
    if (idx <= 0) continue;
    out[t.slice(0, idx).trim()] = t.slice(idx + 1).trim();
  }
  return out;
}

export default function McpView({ onToast }: Props) {
  const [servers, setServers] = useState<McpServer[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<McpServer | null | "new">(null);
  const [deleteTarget, setDeleteTarget] = useState<McpServer | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [testState, setTestState] = useState<Record<string, McpTestResult | "loading">>({});

  const reload = useCallback(async () => {
    const list = await endpoints.mcpServers();
    setServers(list);
  }, []);

  useEffect(() => {
    setLoading(true);
    reload()
      .catch((e: unknown) => onToast(errorMessage(e, "加载 MCP 服务失败"), true))
      .finally(() => setLoading(false));
  }, [reload, onToast]);

  const openNew = () => {
    setForm(EMPTY_FORM);
    setEditing("new");
  };

  const openEdit = (s: McpServer) => {
    setForm({
      name: s.name,
      transport: s.transport,
      command: s.command || "",
      argsText: (s.args || []).join("\n"),
      envText: "",
      url: s.url || "",
      headersText: "",
      enabled: s.enabled,
    });
    setEditing(s);
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.name.trim()) {
      onToast("请填写服务名称", true);
      return;
    }
    if (form.transport === "stdio" && !form.command.trim()) {
      onToast("stdio 类型需要填写启动命令", true);
      return;
    }
    if (form.transport === "http" && !form.url.trim()) {
      onToast("HTTP 类型需要填写 URL", true);
      return;
    }
    setBusy(true);
    try {
      const payload: McpServerInput = {
        name: form.name.trim(),
        transport: form.transport,
        enabled: form.enabled,
        args: form.transport === "stdio" ? parseArgs(form.argsText) : [],
      };
      if (form.transport === "stdio") {
        payload.command = form.command.trim();
        payload.url = null;
        const env = parsePairs(form.envText, "=");
        if (Object.keys(env).length) payload.env = env;
      } else {
        payload.url = form.url.trim();
        payload.command = null;
        const headers = parsePairs(form.headersText, ":");
        if (Object.keys(headers).length) payload.headers = headers;
      }
      if (editing === "new") {
        await endpoints.createMcpServer(payload);
        onToast("MCP 服务已创建");
      } else if (editing) {
        await endpoints.patchMcpServer(editing.id, payload);
        onToast("MCP 服务已保存");
      }
      setEditing(null);
      await reload();
    } catch (e) {
      onToast(errorMessage(e, "保存失败"), true);
    } finally {
      setBusy(false);
    }
  };

  const toggleEnabled = async (s: McpServer) => {
    try {
      await endpoints.patchMcpServer(s.id, { enabled: !s.enabled });
      await reload();
    } catch (e) {
      onToast(errorMessage(e, "操作失败"), true);
    }
  };

  const runTest = async (s: McpServer) => {
    setTestState((prev) => ({ ...prev, [s.id]: "loading" }));
    try {
      const res = await endpoints.testMcpServer(s.id);
      setTestState((prev) => ({ ...prev, [s.id]: res }));
    } catch (e) {
      setTestState((prev) => ({ ...prev, [s.id]: { ok: false, tools: [], error: errorMessage(e, "测试失败") } }));
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setBusy(true);
    try {
      await endpoints.deleteMcpServer(deleteTarget.id);
      setDeleteTarget(null);
      await reload();
      onToast("MCP 服务已删除");
    } catch (e) {
      onToast(errorMessage(e, "删除失败"), true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head">
          <h2>MCP 工具</h2>
          <span className="spacer" />
          <button className="btn" onClick={() => void reload()} disabled={loading}>刷新</button>
          <button className="btn primary" onClick={openNew}>+ 新建 MCP 服务</button>
        </div>
        <p className="view-desc">
          接入 Model Context Protocol 外部工具服务（本地命令 stdio 或 HTTP 端点）。创建并启用后，在「智能体」编辑页的工具列表中勾选对应工具，模型即可在对话中调用。
        </p>

        {loading && <div className="hint">加载中…</div>}
        {!loading && servers.length === 0 && (
          <div className="placeholder">
            还没有 MCP 服务。点击右上角「新建 MCP 服务」接入外部工具，例如文件系统、数据库或自定义 MCP Server。
          </div>
        )}

        {servers.map((s) => {
          const t = testState[s.id];
          return (
            <div className="card" key={s.id}>
              <div className="card-head" style={{ marginBottom: 6 }}>
                <span className="card-title">{s.name}</span>
                <span className="tag accent">{s.transport === "http" ? "HTTP" : "stdio"}</span>
                <span className={`tag ${s.enabled ? "ok" : ""}`}>{s.enabled ? "已启用" : "已停用"}</span>
                {s.has_env && <span className="tag">已配置环境变量</span>}
                {s.has_headers && <span className="tag">已配置请求头</span>}
                <span className="spacer" />
                <button className="btn sm" onClick={() => void runTest(s)} disabled={t === "loading"}>
                  {t === "loading" ? "测试中…" : "测试"}
                </button>
                <button className="btn sm" onClick={() => void toggleEnabled(s)}>{s.enabled ? "停用" : "启用"}</button>
                <button className="btn sm" onClick={() => openEdit(s)}>编辑</button>
                <button className="btn sm danger" onClick={() => setDeleteTarget(s)}>删除</button>
              </div>
              <div className="hint" style={{ wordBreak: "break-all", fontFamily: "ui-monospace, monospace", fontSize: 12 }}>
                {s.transport === "http" ? s.url : [s.command, ...(s.args || [])].filter(Boolean).join(" ")}
              </div>
              {t && t !== "loading" && (
                <div style={{ marginTop: 10 }}>
                  {t.ok ? (
                    <div>
                      <div className="hint" style={{ marginBottom: 4 }}>连接成功，发现 {t.tools.length} 个工具：</div>
                      <div className="chip-row">
                        {t.tools.map((tool) => (
                          <span key={tool.name} className="tag" title={tool.description}>
                            {tool.name}
                          </span>
                        ))}
                        {t.tools.length === 0 && <span className="hint">该服务未暴露任何工具</span>}
                      </div>
                    </div>
                  ) : (
                    <div className="error-text">连接失败：{t.error}</div>
                  )}
                </div>
              )}
            </div>
          );
        })}

        {editing && (
          <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setEditing(null)}>
            <div className="modal" role="dialog" aria-modal="true" aria-label="MCP 服务">
              <div className="modal-head">
                <div className="card-title">{editing === "new" ? "新建 MCP 服务" : `编辑：${editing.name}`}</div>
              </div>
              <form onSubmit={save}>
                <div className="modal-body">
                  <div className="field">
                    <label htmlFor="mcp-name">名称（仅英文/数字/下划线/短横线会用于工具名前缀）</label>
                    <input
                      id="mcp-name"
                      className="input"
                      placeholder="例如：filesystem 或 Mock Tools"
                      value={form.name}
                      onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="mcp-transport">传输方式</label>
                    <select
                      id="mcp-transport"
                      className="select"
                      value={form.transport}
                      onChange={(e) => setForm((p) => ({ ...p, transport: e.target.value as "stdio" | "http" }))}
                    >
                      <option value="stdio">stdio（本地命令，通过 stdin/stdout 通信）</option>
                      <option value="http">HTTP（Streamable HTTP 端点）</option>
                    </select>
                  </div>
                  {form.transport === "stdio" ? (
                    <>
                      <div className="field">
                        <label htmlFor="mcp-command">启动命令</label>
                        <input
                          id="mcp-command"
                          className="input"
                          placeholder="例如：npx 或 /usr/bin/python3"
                          value={form.command}
                          onChange={(e) => setForm((p) => ({ ...p, command: e.target.value }))}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="mcp-args">命令参数（每行一个，或 JSON 数组）</label>
                        <textarea
                          id="mcp-args"
                          className="textarea"
                          rows={3}
                          placeholder={"-y\n@modelcontextprotocol/server-filesystem\n/data/docs"}
                          value={form.argsText}
                          onChange={(e) => setForm((p) => ({ ...p, argsText: e.target.value }))}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="mcp-env">
                          环境变量（每行 KEY=VALUE，{editing === "new" ? "可选" : "留空表示不修改已保存值"}）
                        </label>
                        <textarea
                          id="mcp-env"
                          className="textarea"
                          rows={2}
                          placeholder="API_TOKEN=xxx"
                          value={form.envText}
                          onChange={(e) => setForm((p) => ({ ...p, envText: e.target.value }))}
                        />
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="field">
                        <label htmlFor="mcp-url">服务 URL</label>
                        <input
                          id="mcp-url"
                          className="input"
                          placeholder="https://example.com/mcp"
                          value={form.url}
                          onChange={(e) => setForm((p) => ({ ...p, url: e.target.value }))}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="mcp-headers">
                          请求头（每行 Key: Value，{editing === "new" ? "可选" : "留空表示不修改已保存值"}）
                        </label>
                        <textarea
                          id="mcp-headers"
                          className="textarea"
                          rows={2}
                          placeholder="Authorization: Bearer xxx"
                          value={form.headersText}
                          onChange={(e) => setForm((p) => ({ ...p, headersText: e.target.value }))}
                        />
                      </div>
                    </>
                  )}
                  <label className="row" style={{ gap: 6, cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={form.enabled}
                      onChange={(e) => setForm((p) => ({ ...p, enabled: e.target.checked }))}
                    />
                    启用该 MCP 服务
                  </label>
                  <div className="hint" style={{ marginTop: 8 }}>
                    提示：stdio 命令会在中枢服务器上以服务账号运行，请只接入可信的 MCP Server。环境变量与请求头会加密存储。
                  </div>
                </div>
                <div className="modal-foot">
                  <button type="button" className="btn" onClick={() => setEditing(null)}>取消</button>
                  <button type="submit" className="btn primary" disabled={busy}>{busy ? "保存中…" : "保存"}</button>
                </div>
              </form>
            </div>
          </div>
        )}

        <ConfirmDialog
          open={Boolean(deleteTarget)}
          title="删除 MCP 服务"
          message={`确定删除「${deleteTarget?.name || ""}」？已勾选它工具的智能体将无法再调用对应工具。`}
          confirmText="删除"
          danger
          busy={busy}
          onConfirm={() => void confirmDelete()}
          onCancel={() => setDeleteTarget(null)}
        />
      </div>
    </div>
  );
}
