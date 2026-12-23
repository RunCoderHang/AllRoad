"use client";

import { useCallback, useEffect, useState } from "react";
import { endpoints, type KBChunk, type KBConnector, type KBConnectorInput, type KBRetrievalRecord } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import ConfirmDialog from "./ConfirmDialog";

type Props = { onToast: (text: string, error?: boolean) => void };

const TYPE_OPTIONS: { value: KBConnector["type"]; label: string; hint: string; configExample: string }[] = [
  { value: "ragflow", label: "RAGFlow", hint: "填写服务地址（如 http://127.0.0.1:9380）与 API Key，config 中提供 dataset_ids。", configExample: '{"dataset_ids": ["你的数据集ID"]}' },
  { value: "dify", label: "Dify", hint: "填写 Dify API 地址（如 https://api.dify.ai/v1）与 Dataset API Key，config 中提供 dataset_id。", configExample: '{"dataset_id": "你的知识库ID"}' },
  { value: "fastgpt", label: "FastGPT", hint: "填写 FastGPT 地址，config 中提供 dataset_id（知识库 ID）。", configExample: '{"dataset_id": "你的知识库ID"}' },
  { value: "qanything", label: "QAnything", hint: "填写完整的检索接口 URL，通用 POST {query, top_k} 格式。", configExample: '{}' },
  { value: "custom", label: "自定义 HTTP", hint: "向端点发送 POST {query, top_k}，可用 extra_body 附加自定义字段，兼容常见返回结构。", configExample: '{"extra_body": {}}' },
];

type FormState = {
  name: string;
  type: KBConnector["type"];
  endpoint: string;
  api_key: string;
  configText: string;
  enabled: boolean;
};

const EMPTY_FORM: FormState = {
  name: "",
  type: "ragflow",
  endpoint: "",
  api_key: "",
  configText: "",
  enabled: true,
};

function typeMeta(t: KBConnector["type"]) {
  return TYPE_OPTIONS.find((x) => x.value === t) || TYPE_OPTIONS[4];
}

export default function KnowledgeView({ onToast }: Props) {
  const [connectors, setConnectors] = useState<KBConnector[]>([]);
  const [history, setHistory] = useState<KBRetrievalRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<KBConnector | null | "new">(null);
  const [deleteTarget, setDeleteTarget] = useState<KBConnector | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [testConnectorId, setTestConnectorId] = useState("");
  const [testQuery, setTestQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ connectorName: string; chunks: KBChunk[] } | null>(null);
  const [testError, setTestError] = useState("");

  const reload = useCallback(async () => {
    const [cs, hs] = await Promise.all([endpoints.kbConnectors(), endpoints.kbRetrievals()]);
    setConnectors(cs);
    setHistory(hs);
    setTestConnectorId((prev) => prev || cs.find((c) => c.enabled)?.id || "");
  }, []);

  useEffect(() => {
    setLoading(true);
    reload()
      .catch((e: unknown) => onToast(errorMessage(e, "加载知识库失败"), true))
      .finally(() => setLoading(false));
  }, [reload, onToast]);

  const openNew = () => {
    setForm(EMPTY_FORM);
    setEditing("new");
  };

  const openEdit = (c: KBConnector) => {
    setForm({
      name: c.name,
      type: c.type,
      endpoint: c.endpoint,
      api_key: "",
      configText: Object.keys(c.config || {}).length ? JSON.stringify(c.config, null, 2) : "",
      enabled: c.enabled,
    });
    setEditing(c);
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.name.trim() || !form.endpoint.trim()) {
      onToast("请填写连接器名称和端点地址", true);
      return;
    }
    let config: Record<string, unknown> = {};
    if (form.configText.trim()) {
      try {
        const parsed = JSON.parse(form.configText);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("bad");
        config = parsed as Record<string, unknown>;
      } catch {
        onToast("高级配置必须是合法的 JSON 对象", true);
        return;
      }
    }
    setBusy(true);
    try {
      const payload: KBConnectorInput = {
        name: form.name.trim(),
        type: form.type,
        endpoint: form.endpoint.trim(),
        config,
        enabled: form.enabled,
      };
      if (form.api_key.trim()) payload.api_key = form.api_key.trim();
      if (editing === "new") {
        await endpoints.createKbConnector(payload);
        onToast("知识库连接器已创建");
      } else if (editing) {
        await endpoints.patchKbConnector(editing.id, payload);
        onToast("知识库连接器已保存");
      }
      setEditing(null);
      await reload();
    } catch (e) {
      onToast(errorMessage(e, "保存失败"), true);
    } finally {
      setBusy(false);
    }
  };

  const toggleEnabled = async (c: KBConnector) => {
    try {
      await endpoints.patchKbConnector(c.id, { enabled: !c.enabled });
      await reload();
    } catch (e) {
      onToast(errorMessage(e, "操作失败"), true);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setBusy(true);
    try {
      await endpoints.deleteKbConnector(deleteTarget.id);
      setDeleteTarget(null);
      await reload();
      onToast("知识库连接器已删除");
    } catch (e) {
      onToast(errorMessage(e, "删除失败"), true);
    } finally {
      setBusy(false);
    }
  };

  const runTest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!testConnectorId || !testQuery.trim()) return;
    setTesting(true);
    setTestError("");
    setTestResult(null);
    try {
      const res = await endpoints.queryKbConnector(testConnectorId, testQuery.trim(), topK);
      const connName = connectors.find((c) => c.id === testConnectorId)?.name || "知识库";
      setTestResult({ connectorName: connName, chunks: res.chunks });
      setHistory(await endpoints.kbRetrievals());
    } catch (err) {
      setTestError(errorMessage(err, "检索失败"));
    } finally {
      setTesting(false);
    }
  };

  const currentMeta = typeMeta(form.type);

  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head">
          <h2>知识库</h2>
          <span className="spacer" />
          <button className="btn" onClick={() => void reload()} disabled={loading}>刷新</button>
          <button className="btn primary" onClick={openNew}>+ 新建连接器</button>
        </div>
        <p className="view-desc">
          连接外部知识库（RAGFlow、Dify、FastGPT、QAnything 或自定义 HTTP 检索服务）。在「智能体」编辑中关联知识库后，对话时会自动检索相关资料作为参考。
        </p>

        {loading && <div className="hint">加载中…</div>}
        {!loading && connectors.length === 0 && (
          <div className="placeholder">
            还没有知识库连接器。点击右上角「新建连接器」接入你的私有知识库；密钥会加密存储。
          </div>
        )}

        {connectors.map((c) => (
          <div className="card" key={c.id}>
            <div className="card-head" style={{ marginBottom: 6 }}>
              <span className="card-title">{c.name}</span>
              <span className="tag accent">{typeMeta(c.type).label}</span>
              <span className={`tag ${c.enabled ? "ok" : ""}`}>{c.enabled ? "已启用" : "已停用"}</span>
              {c.has_credentials && <span className="tag">已配置密钥</span>}
              <span className="spacer" />
              <button className="btn sm" onClick={() => void toggleEnabled(c)}>{c.enabled ? "停用" : "启用"}</button>
              <button className="btn sm" onClick={() => openEdit(c)}>编辑</button>
              <button className="btn sm danger" onClick={() => setDeleteTarget(c)}>删除</button>
            </div>
            <div className="hint" style={{ wordBreak: "break-all" }}>
              端点：{c.endpoint} · 在「智能体」编辑页勾选关联后，对话时自动检索
            </div>
          </div>
        ))}

        <div className="card">
          <div className="card-head">
            <div className="card-title">检索测试</div>
            <span className="spacer" />
            <span className="hint">在对话外单独验证知识库连通性</span>
          </div>
          {connectors.length === 0 ? (
            <div className="hint">先创建一个知识库连接器后即可在这里测试检索。</div>
          ) : (
            <>
              <form onSubmit={runTest}>
                <div className="row" style={{ flexWrap: "wrap", marginBottom: 10 }}>
                  <select
                    className="select"
                    style={{ maxWidth: 240 }}
                    aria-label="选择测试的知识库连接器"
                    value={testConnectorId}
                    onChange={(e) => setTestConnectorId(e.target.value)}
                  >
                    {connectors.map((c) => (
                      <option key={c.id} value={c.id}>{c.name}{c.enabled ? "" : "（已停用）"}</option>
                    ))}
                  </select>
                  <select
                    className="select"
                    style={{ width: 100 }}
                    aria-label="返回片段数量"
                    value={topK}
                    onChange={(e) => setTopK(Number(e.target.value))}
                  >
                    {[3, 5, 10].map((n) => <option key={n} value={n}>Top {n}</option>)}
                  </select>
                </div>
                <div className="row" style={{ flexWrap: "wrap" }}>
                  <input
                    className="input"
                    style={{ flex: 1, minWidth: 200 }}
                    placeholder="输入要检索的问题或关键词…"
                    aria-label="知识库测试检索词"
                    value={testQuery}
                    onChange={(e) => setTestQuery(e.target.value)}
                  />
                  <button className="btn primary" type="submit" disabled={testing || !testConnectorId || !testQuery.trim()}>
                    {testing ? "检索中…" : "开始检索"}
                  </button>
                </div>
              </form>
              {testError && <div className="error-text" style={{ marginTop: 12 }}>{testError}</div>}
              {testResult && (
                <div style={{ marginTop: 12 }}>
                  {testResult.chunks.length === 0 ? (
                    <div className="hint">「{testResult.connectorName}」未检索到相关片段。</div>
                  ) : (
                    testResult.chunks.map((ch, i) => (
                      <div key={i} style={{ padding: "10px 0", borderTop: "1px solid rgba(128,128,128,0.18)" }}>
                        <div className="hint" style={{ marginBottom: 4 }}>
                          #{i + 1} {ch.title ? `· ${ch.title}` : ""} {ch.score != null ? `· 相关度 ${ch.score.toFixed(3)}` : ""}
                        </div>
                        <div style={{ whiteSpace: "pre-wrap", wordBreak: "break-word", fontSize: 13 }}>{ch.content}</div>
                      </div>
                    ))
                  )}
                </div>
              )}
            </>
          )}
        </div>

        {history.length > 0 && (
          <div className="card">
            <div className="card-head"><div className="card-title">最近检索记录</div></div>
            {history.slice(0, 10).map((h) => (
              <div key={h.id} className="hint" style={{ padding: "6px 0", borderTop: "1px solid rgba(128,128,128,0.12)" }}>
                {new Date(h.created_at).toLocaleString()} · 「{h.query}」→ 命中 {String(h.result_meta?.count ?? 0)} 条
              </div>
            ))}
          </div>
        )}

        {editing && (
          <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setEditing(null)}>
            <div className="modal" role="dialog" aria-modal="true" aria-label="知识库连接器">
              <div className="modal-head">
                <div className="card-title">{editing === "new" ? "新建知识库连接器" : `编辑：${editing.name}`}</div>
              </div>
              <form onSubmit={save}>
                <div className="modal-body">
                  <div className="field">
                    <label htmlFor="kb-name">名称</label>
                    <input id="kb-name" className="input" value={form.name} onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))} placeholder="例如：公司产品手册" />
                  </div>
                  <div className="field">
                    <label htmlFor="kb-type">类型</label>
                    <select
                      id="kb-type"
                      className="select"
                      value={form.type}
                      onChange={(e) => setForm((p) => ({ ...p, type: e.target.value as KBConnector["type"] }))}
                    >
                      {TYPE_OPTIONS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="kb-endpoint">端点 URL</label>
                    <input id="kb-endpoint" className="input" value={form.endpoint} onChange={(e) => setForm((p) => ({ ...p, endpoint: e.target.value }))} placeholder="http://127.0.0.1:9380" />
                  </div>
                  <div className="field">
                    <label htmlFor="kb-key">API Key（留空表示{editing === "new" ? "无鉴权" : "不修改已有密钥"}）</label>
                    <input id="kb-key" className="input" type="password" autoComplete="new-password" value={form.api_key} onChange={(e) => setForm((p) => ({ ...p, api_key: e.target.value }))} placeholder="sk-... / ragflow-..." />
                  </div>
                  <div className="field">
                    <label htmlFor="kb-config">高级配置（JSON）</label>
                    <textarea
                      id="kb-config"
                      className="textarea"
                      rows={4}
                      placeholder={currentMeta.configExample}
                      value={form.configText}
                      onChange={(e) => setForm((p) => ({ ...p, configText: e.target.value }))}
                    />
                    <div className="hint" style={{ marginTop: 4 }}>{currentMeta.hint}</div>
                  </div>
                  <label className="row" style={{ gap: 6, cursor: "pointer" }}>
                    <input type="checkbox" checked={form.enabled} onChange={(e) => setForm((p) => ({ ...p, enabled: e.target.checked }))} />
                    启用该连接器
                  </label>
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
          title="删除知识库连接器"
          message={`确定删除「${deleteTarget?.name || ""}」？已关联它的智能体将不再检索该知识库。`}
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
