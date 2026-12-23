"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { endpoints, type Model, type ModelBinding, type Provider, type TestResult } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import ConfirmDialog from "./ConfirmDialog";

const CAPS = ["chat", "embedding", "vision", "tool_calling", "long_context"];
const PROVIDER_TYPES = ["openai_compatible", "openai_compat", "openai", "anthropic", "ollama", "huawei_maas"];
const PROVIDER_TYPE_LABELS: Record<string, string> = {
  openai_compatible: "OpenAI 兼容",
  openai_compat: "OpenAI 兼容",
  openai: "OpenAI",
  anthropic: "Anthropic",
  ollama: "Ollama 本地",
  huawei_maas: "华为云 ModelArts",
};

type Props = { onToast: (text: string, error?: boolean) => void };

export default function ModelsView({ onToast }: Props) {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [models, setModels] = useState<Model[]>([]);
  const [bindings, setBindings] = useState<ModelBinding[]>([]);
  const [tests, setTests] = useState<Record<string, TestResult>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  // 新增供应商
  const [pType, setPType] = useState("openai_compatible");
  const [pLabel, setPLabel] = useState("");
  const [pBaseUrl, setPBaseUrl] = useState("");
  const [pKey, setPKey] = useState("");
  // 新增模型
  const [mProvider, setMProvider] = useState("");
  const [mKey, setMKey] = useState("");
  const [mName, setMName] = useState("");
  const [mCaps, setMCaps] = useState<string[]>(["chat"]);
  const [mPriceIn, setMPriceIn] = useState("");
  const [mPriceOut, setMPriceOut] = useState("");
  // 绑定编辑
  const [mainModel, setMainModel] = useState("");
  const [fallbackIds, setFallbackIds] = useState<string[]>([]);
  const [keyTarget, setKeyTarget] = useState<Provider | null>(null);
  const [keyInput, setKeyInput] = useState("");
  const [priceTarget, setPriceTarget] = useState<Model | null>(null);
  const [priceInInput, setPriceInInput] = useState("");
  const [priceOutInput, setPriceOutInput] = useState("");
  const [confirmTarget, setConfirmTarget] = useState<
    { kind: "provider" | "model"; id: string; title: string; message: string } | null
  >(null);

  const reload = useCallback(async () => {
    const [ps, ms, bs] = await Promise.all([endpoints.providers(), endpoints.models(), endpoints.bindings()]);
    setProviders(ps);
    setModels(ms);
    setBindings(bs);
    const main = bs.find((b) => b.purpose === "main");
    setMainModel(main?.model_id || "");
    setFallbackIds(main?.fallback_ids || []);
    if (!mProvider && ps.length > 0) setMProvider(ps[0].id);
  }, [mProvider]);

  useEffect(() => {
    setLoading(true);
    reload()
      .catch((e: unknown) => onToast(errorMessage(e, "加载模型配置失败"), true))
      .finally(() => setLoading(false));
  }, [reload, onToast]);

  const guard = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      onToast(errorMessage(e, "操作失败"), true);
    } finally {
      setBusy(false);
    }
  };

  const providerName = (id: string) => providers.find((p) => p.id === id)?.label || id.slice(0, 8);
  const modelLabel = (m: Model) => `${m.display_name || m.model_key}（${providerName(m.provider_id)}）`;
  const enabledModels = useMemo(() => models.filter((m) => m.enabled), [models]);

  const addProvider = () =>
    guard(async () => {
      if (!pBaseUrl.trim() || !pKey.trim()) {
        onToast("请填写 Base URL 与 API Key", true);
        return;
      }
      await endpoints.createProvider({
        type: pType,
        label: pLabel.trim() || undefined,
        base_url: pBaseUrl.trim(),
        credentials: pKey.trim(),
      });
      setPLabel("");
      setPBaseUrl("");
      setPKey("");
      await reload();
      onToast("供应商已添加（密钥已加密存储）");
    });

  const testProvider = (id: string) =>
    guard(async () => {
      const r = await endpoints.testProvider(id);
      setTests((prev) => ({ ...prev, [id]: r }));
      onToast(r.ok ? `连通正常（${r.latency_ms ?? "-"}ms）` : `测试失败：${r.detail || "未知错误"}`, !r.ok);
    });

  const toggleProvider = (p: Provider) =>
    guard(async () => {
      await endpoints.patchProvider(p.id, { enabled: !p.enabled });
      await reload();
    });

  const changeKey = (p: Provider) => {
    setKeyTarget(p);
    setKeyInput("");
  };

  const saveKey = () =>
    guard(async () => {
      if (!keyTarget) return;
      const key = keyInput.trim();
      if (!key) {
        onToast("请输入新的 API Key", true);
        return;
      }
      await endpoints.patchProvider(keyTarget.id, { credentials: key });
      setKeyTarget(null);
      await reload();
      onToast("密钥已更新");
    });

  const removeProvider = (p: Provider) => {
    setConfirmTarget({
      kind: "provider",
      id: p.id,
      title: "删除供应商",
      message: `删除供应商「${p.label || p.id.slice(0, 8)}」？其下模型与绑定会一并删除。`,
    });
  };

  const confirmRemove = () => {
    const target = confirmTarget;
    if (!target) return;
    void guard(async () => {
      if (target.kind === "provider") {
        await endpoints.deleteProvider(target.id);
        onToast("供应商已删除");
      } else {
        await endpoints.deleteModel(target.id);
        onToast("模型已删除");
      }
      setConfirmTarget(null);
      await reload();
    });
  };

  const addModel = () =>
    guard(async () => {
      if (!mProvider || !mKey.trim()) {
        onToast("请选择供应商并填写模型标识", true);
        return;
      }
      const pi = mPriceIn.trim() === "" ? null : Number(mPriceIn);
      const po = mPriceOut.trim() === "" ? null : Number(mPriceOut);
      if ((pi !== null && (Number.isNaN(pi) || pi < 0)) || (po !== null && (Number.isNaN(po) || po < 0))) {
        onToast("单价必须是非负数字", true);
        return;
      }
      await endpoints.createModel({
        provider_id: mProvider,
        model_key: mKey.trim(),
        display_name: mName.trim() || undefined,
        capabilities: mCaps,
        enabled: true,
        price_in: pi,
        price_out: po,
      });
      setMKey("");
      setMName("");
      setMPriceIn("");
      setMPriceOut("");
      await reload();
      onToast("模型已注册");
    });

  const toggleModel = (m: Model) =>
    guard(async () => {
      await endpoints.patchModel(m.id, { enabled: !m.enabled });
      await reload();
    });

  const editPrice = (m: Model) => {
    setPriceTarget(m);
    setPriceInInput(m.price_in != null ? String(m.price_in) : "");
    setPriceOutInput(m.price_out != null ? String(m.price_out) : "");
  };

  const savePrice = () =>
    guard(async () => {
      if (!priceTarget) return;
      const parse = (v: string) => (v.trim() === "" ? null : Number(v));
      const pi = parse(priceInInput);
      const po = parse(priceOutInput);
      if ((pi !== null && (Number.isNaN(pi) || pi < 0)) || (po !== null && (Number.isNaN(po) || po < 0))) {
        onToast("单价必须是非负数字", true);
        return;
      }
      await endpoints.patchModel(priceTarget.id, { price_in: pi, price_out: po });
      setPriceTarget(null);
      await reload();
      onToast("单价已更新");
    });

  const removeModel = (m: Model) => {
    setConfirmTarget({
      kind: "model",
      id: m.id,
      title: "删除模型",
      message: `删除模型「${modelLabel(m)}」？`,
    });
  };

  const saveBinding = () =>
    guard(async () => {
      if (!mainModel) {
        await endpoints.putBindings([]);
        await reload();
        onToast("已清空功能绑定（将使用系统默认模型）");
        return;
      }
      await endpoints.putBindings([
        { purpose: "main", model_id: mainModel, fallback_ids: fallbackIds.filter((id) => id !== mainModel), params: {} },
      ]);
      await reload();
      onToast("功能绑定已保存");
    });

  if (loading) return <div className="view"><div className="view-inner hint">加载中…</div></div>;

  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head"><h2>模型</h2></div>
        <p className="view-desc">
          管理模型供应商与模型，并为日常对话指定主模型与备用模型；主模型失败时自动切换备用。API Key 加密存储、不回显。
        </p>

        <div className="card">
          <div className="card-head"><div className="card-title">功能绑定</div></div>
          <div className="grid2">
            <div className="field">
              <label>主模型（日常对话使用）</label>
              <select className="select" aria-label="主模型" value={mainModel} onChange={(e) => setMainModel(e.target.value)}>
                <option value="">未绑定（使用系统默认模型）</option>
                {enabledModels.map((m) => (
                  <option key={m.id} value={m.id}>{modelLabel(m)}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>备用模型（主模型失败时按勾选顺序尝试）</label>
              <div className="check-list">
                {enabledModels.filter((m) => m.id !== mainModel).length === 0 && (
                  <span className="hint">暂无可选备用模型</span>
                )}
                {enabledModels
                  .filter((m) => m.id !== mainModel)
                  .map((m) => (
                    <label key={m.id}>
                      <input
                        type="checkbox"
                        checked={fallbackIds.includes(m.id)}
                        onChange={(e) =>
                          setFallbackIds((prev) =>
                            e.target.checked ? [...prev, m.id] : prev.filter((id) => id !== m.id),
                          )
                        }
                      />
                      {modelLabel(m)}
                    </label>
                  ))}
              </div>
            </div>
          </div>
          <div className="row">
            <button className="btn primary" onClick={() => void saveBinding()} disabled={busy}>保存绑定</button>
            {bindings.length > 0 && <span className="hint">已配置：{bindings.map((b) => (b.purpose === "main" ? "主对话模型" : b.purpose)).join("、")}</span>}
          </div>
        </div>

        <div className="card">
          <div className="card-head"><div className="card-title">模型供应商</div></div>
          {providers.length === 0 && <div className="hint" style={{ marginBottom: 10 }}>还没有供应商，添加一个 OpenAI 兼容端点即可。</div>}
          {providers.map((p) => (
            <div key={p.id} className="card" style={{ background: "var(--bg)", marginBottom: 10 }}>
              <div className="card-head" style={{ marginBottom: 6 }}>
                <div className="card-title">{p.label || "未命名供应商"}</div>
                <span className="tag">{PROVIDER_TYPE_LABELS[p.type] || p.type}</span>
                {p.enabled ? <span className="tag ok">启用</span> : <span className="tag warn">停用</span>}
                {p.has_credentials && <span className="tag accent">已配置密钥</span>}
                <span className="spacer" />
                {tests[p.id] && (
                  <span className={`tag ${tests[p.id].ok ? "ok" : "danger"}`}>
                    {tests[p.id].ok ? `连通 ${tests[p.id].latency_ms ?? "-"}ms` : "测试失败"}
                  </span>
                )}
              </div>
              <div className="hint" style={{ wordBreak: "break-all" }}>{p.base_url}</div>
              <div className="row" style={{ marginTop: 10 }}>
                <button className="btn sm" onClick={() => void testProvider(p.id)} disabled={busy}>测试连通</button>
                <button className="btn sm" onClick={() => toggleProvider(p)} disabled={busy}>{p.enabled ? "停用" : "启用"}</button>
                <button className="btn sm" onClick={() => changeKey(p)} disabled={busy}>更新密钥</button>
                <span className="spacer" />
                <button className="btn sm danger" onClick={() => removeProvider(p)} disabled={busy}>删除</button>
              </div>
            </div>
          ))}
          <div className="divider" />
          <div className="grid2">
            <div className="field">
              <label>类型</label>
              <select className="select" aria-label="供应商类型" value={pType} onChange={(e) => setPType(e.target.value)}>
                {PROVIDER_TYPES.map((t) => <option key={t} value={t}>{PROVIDER_TYPE_LABELS[t] || t}</option>)}
              </select>
            </div>
            <div className="field">
              <label>名称（label）</label>
              <input className="input" value={pLabel} onChange={(e) => setPLabel(e.target.value)} placeholder="如：Agnes / 公司网关"
                    aria-label="供应商名称" />
            </div>
          </div>
          <div className="field">
            <label>Base URL</label>
            <input className="input" value={pBaseUrl} onChange={(e) => setPBaseUrl(e.target.value)} placeholder="https://api.example.com"
                    aria-label="Base URL" />
          </div>
          <div className="field">
            <label>API Key（加密存储，不回显）</label>
            <input className="input" type="password" value={pKey} onChange={(e) => setPKey(e.target.value)} placeholder="sk-..."
                    aria-label="API Key" autoComplete="off" />
          </div>
          <button className="btn primary" onClick={() => void addProvider()} disabled={busy}>＋ 添加供应商</button>
        </div>

        <div className="card">
          <div className="card-head"><div className="card-title">模型</div></div>
          {models.length === 0 && <div className="hint" style={{ marginBottom: 10 }}>还没有注册模型。</div>}
          {models.map((m) => (
            <div key={m.id} className="row" style={{ padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 600 }}>{m.display_name || m.model_key}</div>
                <div className="hint">
                  {m.model_key} · {providerName(m.provider_id)} · {m.capabilities.join(", ") || "无能力标签"}
                </div>
                <div className="hint">
                  单价（每百万 tokens）：
                  {m.price_in != null || m.price_out != null
                    ? `输入 ¥${m.price_in ?? 0} / 输出 ¥${m.price_out ?? 0}`
                    : "未设置（用量成本按 0 估算）"}
                </div>
              </div>
              <span className="spacer" />
              {m.enabled ? <span className="tag ok">启用</span> : <span className="tag warn">停用</span>}
              <button className="btn sm" onClick={() => editPrice(m)} disabled={busy}>设置单价</button>
              <button className="btn sm" onClick={() => toggleModel(m)} disabled={busy}>{m.enabled ? "停用" : "启用"}</button>
              <button className="btn sm danger" onClick={() => removeModel(m)} disabled={busy}>删除</button>
            </div>
          ))}
          <div className="divider" />
          <div className="grid2">
            <div className="field">
              <label>所属供应商</label>
              <select className="select" aria-label="所属供应商" value={mProvider} onChange={(e) => setMProvider(e.target.value)}>
                <option value="">请选择</option>
                {providers.map((p) => <option key={p.id} value={p.id}>{p.label || p.id.slice(0, 8)}</option>)}
              </select>
            </div>
            <div className="field">
              <label>模型标识（model_key）</label>
              <input className="input" value={mKey} onChange={(e) => setMKey(e.target.value)} placeholder="如：agnes-3.0-flash"
                    aria-label="模型标识" />
            </div>
          </div>
          <div className="field">
            <label>显示名称（可选）</label>
            <input className="input" value={mName} onChange={(e) => setMName(e.target.value)} placeholder="如：Agnes Flash"
                    aria-label="模型显示名称" />
          </div>
          <div className="grid2">
            <div className="field">
              <label>输入单价（元 / 百万 tokens，可选）</label>
              <input
                className="input"
                type="number"
                min="0"
                step="0.01"
                value={mPriceIn}
                onChange={(e) => setMPriceIn(e.target.value)}
                placeholder="如：2（留空=不估算成本）"
                    aria-label="输入单价"
              />
            </div>
            <div className="field">
              <label>输出单价（元 / 百万 tokens，可选）</label>
              <input
                className="input"
                type="number"
                min="0"
                step="0.01"
                value={mPriceOut}
                onChange={(e) => setMPriceOut(e.target.value)}
                placeholder="如：8（留空=不估算成本）"
                    aria-label="输出单价"
              />
            </div>
          </div>
          <div className="field">
            <label>能力标签</label>
            <div className="check-list">
              {CAPS.map((c) => (
                <label key={c}>
                  <input
                    type="checkbox"
                    checked={mCaps.includes(c)}
                    onChange={(e) => setMCaps((prev) => (e.target.checked ? [...prev, c] : prev.filter((x) => x !== c)))}
                  />
                  {c}
                </label>
              ))}
            </div>
          </div>
          <button className="btn primary" onClick={() => void addModel()} disabled={busy}>＋ 注册模型</button>
        </div>
      </div>

      {keyTarget && (
        <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setKeyTarget(null)}>
          <div className="modal" style={{ maxWidth: 420 }} role="dialog" aria-modal="true" aria-label="更新 API Key">
            <div className="modal-head">
              <div className="card-title">更新 API Key · {keyTarget.label || keyTarget.id.slice(0, 8)}</div>
            </div>
            <div className="modal-body">
              <div className="field">
                <label>新的 API Key（加密存储，不回显）</label>
                <input
                  className="input"
                  type="password"
                  value={keyInput}
                  autoFocus
                  autoComplete="off"
                  onChange={(e) => setKeyInput(e.target.value)}
                  placeholder="sk-..."
                />
              </div>
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setKeyTarget(null)} disabled={busy}>取消</button>
              <button className="btn primary" onClick={() => void saveKey()} disabled={busy}>保存</button>
            </div>
          </div>
        </div>
      )}

      {priceTarget && (
        <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setPriceTarget(null)}>
          <div className="modal" style={{ maxWidth: 460 }} role="dialog" aria-modal="true" aria-label="设置单价">
            <div className="modal-head">
              <div className="card-title">设置单价 · {modelLabel(priceTarget)}</div>
            </div>
            <div className="modal-body">
              <div className="hint" style={{ marginBottom: 12 }}>单位为元 / 百万 tokens，留空表示不设置（用量成本按 0 估算）。</div>
              <div className="grid2">
                <div className="field">
                  <label>输入单价</label>
                  <input
                    className="input"
                    type="number"
                    min="0"
                    step="0.01"
                    value={priceInInput}
                    autoFocus
                    onChange={(e) => setPriceInInput(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>输出单价</label>
                  <input
                    className="input"
                    type="number"
                    min="0"
                    step="0.01"
                    value={priceOutInput}
                    onChange={(e) => setPriceOutInput(e.target.value)}
                  />
                </div>
              </div>
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setPriceTarget(null)} disabled={busy}>取消</button>
              <button className="btn primary" onClick={() => void savePrice()} disabled={busy}>保存</button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        title={confirmTarget?.title || ""}
        message={confirmTarget?.message || ""}
        confirmText="删除"
        danger
        busy={busy}
        onConfirm={confirmRemove}
        onCancel={() => setConfirmTarget(null)}
      />
    </div>
  );
}
