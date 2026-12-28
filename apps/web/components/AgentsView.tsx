"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import AiOptimizeButton from "./AiOptimizeButton";
import ConfirmDialog from "./ConfirmDialog";
import {
  endpoints,
  type Agent,
  type AgentExample,
  type AgentInput,
  type AvailableModel,
  type KBConnector,
  type Skill,
  type ToolInfo,
} from "@/lib/api";
import { errorMessage } from "@/lib/errors";

type Props = {
  onToast: (text: string, error?: boolean) => void;
  onStartChat: (agentId: string) => void;
};

type FormState = {
  name: string;
  icon: string;
  description: string;
  system_prompt: string;
  tone: string;
  opening: string;
  default_model_id: string;
  skill_ids: string[];
  kb_connector_ids: string[];
  temperature: string;
  tool_allowlist: string[];
  enabled: boolean;
  examples: AgentExample[];
};

const EMPTY_FORM: FormState = {
  name: "",
  icon: "",
  description: "",
  system_prompt: "",
  tone: "",
  opening: "",
  default_model_id: "",
  skill_ids: [],
  kb_connector_ids: [],
  temperature: "",
  tool_allowlist: [],
  enabled: true,
  examples: [],
};

export default function AgentsView({ onToast, onStartChat }: Props) {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [favIds, setFavIds] = useState<Set<string>>(new Set());
  const [skills, setSkills] = useState<Skill[]>([]);
  const [models, setModels] = useState<AvailableModel[]>([]);
  const [kbConnectors, setKbConnectors] = useState<KBConnector[]>([]);
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const [onlyFav, setOnlyFav] = useState(false);
  const [editing, setEditing] = useState<Agent | null | "new">(null);
  const [deleteTarget, setDeleteTarget] = useState<Agent | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);

  const reload = useCallback(async () => {
    const [list, favs, sks, ms, kbs, tls] = await Promise.all([
      endpoints.agents(),
      endpoints.agents({ favorite: true }),
      endpoints.skills(),
      endpoints.availableModels(),
      endpoints.kbConnectors(),
      endpoints.tools(),
    ]);
    setKbConnectors(kbs);
    setTools(tls);
    setAgents(list);
    setFavIds(new Set(favs.map((a) => a.id)));
    setSkills(sks);
    setModels(ms);
  }, []);

  useEffect(() => {
    setLoading(true);
    reload()
      .catch((e: unknown) => onToast(errorMessage(e, "加载智能体失败"), true))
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

  const skillName = (id: string) => skills.find((s) => s.id === id)?.name || id.slice(0, 8);
  const modelName = (id: string | null) => {
    if (!id) return null;
    const m = models.find((x) => x.id === id);
    return m ? m.display_name || m.id.slice(0, 8) : id.slice(0, 8);
  };

  const filtered = useMemo(() => {
    const kw = q.trim().toLowerCase();
    return agents.filter((a) => {
      if (onlyFav && !favIds.has(a.id)) return false;
      if (!kw) return true;
      return a.name.toLowerCase().includes(kw) || (a.description || "").toLowerCase().includes(kw);
    });
  }, [agents, favIds, onlyFav, q]);

  const openNew = () => {
    setForm(EMPTY_FORM);
    setEditing("new");
  };

  const openEdit = (a: Agent) => {
    const temp = a.params && typeof a.params.temperature === "number" ? String(a.params.temperature) : "";
    setForm({
      name: a.name,
      icon: a.icon || "",
      description: a.description || "",
      system_prompt: a.system_prompt,
      tone: a.tone || "",
      opening: a.opening || "",
      default_model_id: a.default_model_id || "",
      skill_ids: [...a.skill_ids],
      kb_connector_ids: [...(a.kb_connector_ids || [])],
      temperature: temp,
      tool_allowlist: [...(a.tool_allowlist || [])],
      enabled: a.enabled,
      examples: (a.examples || []).map((e) => ({ ...e, order: e.order ?? 0, enabled: e.enabled !== false })),
    });
    setEditing(a);
  };

  const save = () =>
    guard(async () => {
      if (!form.name.trim()) {
        onToast("请填写智能体名称", true);
        return;
      }
      const examples = form.examples
        .filter((e) => e.user.trim() && e.assistant.trim())
        .map((e) => ({
          title: e.title?.trim() || null,
          user: e.user.trim(),
          assistant: e.assistant.trim(),
          enabled: e.enabled,
          order: Number(e.order) || 0,
        }));
      const tempNum = Number(form.temperature);
      const payload: AgentInput = {
        name: form.name.trim(),
        icon: form.icon.trim() || null,
        description: form.description.trim() || null,
        system_prompt: form.system_prompt,
        tone: form.tone.trim() || null,
        opening: form.opening.trim() || null,
        examples,
        tool_allowlist: form.tool_allowlist,
        default_model_id: form.default_model_id || null,
        params: form.temperature.trim() !== "" && !Number.isNaN(tempNum) ? { temperature: tempNum } : {},
        skill_ids: form.skill_ids,
        kb_connector_ids: form.kb_connector_ids,
        enabled: form.enabled,
      };
      if (editing === "new") {
        await endpoints.createAgent(payload);
        onToast("智能体已创建");
      } else if (editing) {
        await endpoints.patchAgent(editing.id, payload);
        onToast("智能体已保存");
      }
      setEditing(null);
      await reload();
    });

  const remove = (a: Agent) => setDeleteTarget(a);

  const confirmRemove = () => {
    const target = deleteTarget;
    if (!target) return;
    void guard(async () => {
      await endpoints.deleteAgent(target.id);
      setDeleteTarget(null);
      await reload();
      onToast("智能体已删除");
    });
  };

  const toggleFav = (a: Agent) =>
    guard(async () => {
      if (favIds.has(a.id)) {
        await endpoints.unfavoriteAgent(a.id);
        setFavIds((prev) => {
          const next = new Set(prev);
          next.delete(a.id);
          return next;
        });
      } else {
        await endpoints.favoriteAgent(a.id);
        setFavIds((prev) => new Set(prev).add(a.id));
      }
    });

  const updateExample = (idx: number, patch: Partial<AgentExample>) => {
    setForm((prev) => ({
      ...prev,
      examples: prev.examples.map((ex, i) => (i === idx ? { ...ex, ...patch } : ex)),
    }));
  };

  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head">
          <h2>智能体</h2>
          <span className="spacer" />
          <button className="btn primary" onClick={openNew}>
            ＋ 新建智能体
          </button>
        </div>
        <p className="view-desc">
          智能体 = 人设（系统提示词）+ 语气 + 示例对话 + 默认模型 + 技能组合。会话绑定智能体后，对话会按其设定回复。
        </p>

        <div className="row" style={{ marginBottom: 14 }}>
          <input
            className="input"
            style={{ maxWidth: 280 }}
            placeholder="搜索名称 / 简介"
            aria-label="搜索智能体"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <label className="row" style={{ gap: 6, fontSize: 13 }}>
            <input type="checkbox" checked={onlyFav} onChange={(e) => setOnlyFav(e.target.checked)} />
            仅看收藏
          </label>
          <span className="spacer" />
          <span className="hint">共 {filtered.length} 个</span>
        </div>

        {loading && <div className="hint">加载中…</div>}
        {!loading && filtered.length === 0 && (
          <div className="placeholder">
            {agents.length === 0 ? "还没有智能体，点击右上角「新建智能体」创建一个吧。" : "没有符合条件的智能体。"}
          </div>
        )}

        {filtered.map((a) => (
          <div key={a.id} className="card">
            <div className="card-head" style={{ marginBottom: 6 }}>
              <span style={{ fontSize: 20 }}>{a.icon || "🤖"}</span>
              <div className="card-title">{a.name}</div>
              {favIds.has(a.id) && <span className="tag accent">已收藏</span>}
              {a.enabled ? <span className="tag ok">启用</span> : <span className="tag warn">停用</span>}
              {a.default_model_id && <span className="tag">模型：{modelName(a.default_model_id)}</span>}
              <span className="spacer" />
              <button className="btn ghost sm" onClick={() => void toggleFav(a)} disabled={busy} title="收藏/取消收藏" aria-label={favIds.has(a.id) ? `取消收藏 ${a.name}` : `收藏 ${a.name}`}>
                {favIds.has(a.id) ? "★" : "☆"}
              </button>
            </div>
            {a.description && <div className="hint" style={{ marginBottom: 8 }}>{a.description}</div>}
            <div className="hint" style={{ marginBottom: 8, whiteSpace: "pre-wrap", maxHeight: 60, overflow: "hidden" }}>
              提示词：{a.system_prompt || "（空，使用系统默认人设）"}
            </div>
            {(a.skill_ids.length > 0 || a.tool_allowlist.length > 0 || a.examples.length > 0) && (
              <div className="chip-row" style={{ marginBottom: 10 }}>
                {a.skill_ids.map((id) => (
                  <span key={id} className="tag accent">技能：{skillName(id)}</span>
                ))}
                {a.tool_allowlist.map((t) => (
                  <span key={t} className="tag">工具：{t}</span>
                ))}
                {a.examples.length > 0 && <span className="tag">示例 {a.examples.length} 条</span>}
                {a.params && typeof a.params.temperature === "number" && (
                  <span className="tag">temperature {String(a.params.temperature)}</span>
                )}
              </div>
            )}
            <div className="row">
              <button className="btn primary sm" onClick={() => onStartChat(a.id)} disabled={busy}>
                开始对话
              </button>
              <button className="btn sm" onClick={() => openEdit(a)} disabled={busy}>
                编辑
              </button>
              <span className="spacer" />
              <button className="btn sm danger" onClick={() => remove(a)} disabled={busy}>
                删除
              </button>
            </div>
          </div>
        ))}
      </div>

      {editing && (
        <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setEditing(null)}>
          <div className="modal wide">
            <div className="modal-head">
              <div className="card-title">{editing === "new" ? "新建智能体" : "编辑智能体"}</div>
            </div>
            <div className="modal-body">
              <div className="grid2">
                <div className="field">
                  <label>名称 *</label>
                  <input
                    className="input"
                    value={form.name}
                    maxLength={200}
                    onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                    placeholder="如：代码评审专家"
                    aria-label="智能体名称"
                  />
                </div>
                <div className="field">
                  <label>图标（emoji 或 URL）</label>
                  <input
                    className="input"
                    value={form.icon}
                    onChange={(e) => setForm((p) => ({ ...p, icon: e.target.value }))}
                    placeholder="🤖"
                    aria-label="智能体图标"
                  />
                </div>
              </div>
              <div className="field">
                <div className="row" style={{ marginBottom: 6 }}>
                  <label style={{ marginBottom: 0 }}>简介</label>
                  <span className="spacer" />
                  <AiOptimizeButton
                    kind="agent_intro"
                    name={form.name}
                    currentText={form.description}
                    onApply={(t) => setForm((p) => ({ ...p, description: t }))}
                    onToast={onToast}
                  />
                </div>
                <input
                  className="input"
                  value={form.description}
                  onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
                  placeholder="一句话说明这个智能体能做什么"
                  aria-label="智能体简介"
                />
              </div>
              <div className="field">
                <div className="row" style={{ marginBottom: 6 }}>
                  <label style={{ marginBottom: 0 }}>系统提示词 *</label>
                  <span className="spacer" />
                  <AiOptimizeButton
                    kind="agent_prompt"
                    name={form.name}
                    currentText={form.system_prompt}
                    description={form.description}
                    onApply={(t) => setForm((p) => ({ ...p, system_prompt: t }))}
                    onToast={onToast}
                  />
                </div>
                <textarea
                  className="textarea"
                  rows={5}
                  value={form.system_prompt}
                  onChange={(e) => setForm((p) => ({ ...p, system_prompt: e.target.value }))}
                  placeholder="你是……请始终……"
                  aria-label="系统提示词"
                />
              </div>
              <div className="grid2">
                <div className="field">
                  <label>语气风格（可选）</label>
                  <input
                    className="input"
                    value={form.tone}
                    onChange={(e) => setForm((p) => ({ ...p, tone: e.target.value }))}
                    placeholder="如：简洁、专业、耐心"
                    aria-label="语气风格"
                  />
                </div>
                <div className="field">
                  <label>开场白（可选）</label>
                  <input
                    className="input"
                    value={form.opening}
                    onChange={(e) => setForm((p) => ({ ...p, opening: e.target.value }))}
                    placeholder="会话开始时的问候语"
                    aria-label="开场白"
                  />
                </div>
              </div>
              <div className="grid2">
                <div className="field">
                  <label>默认模型（可选）</label>
                  <select
                    className="select"
                    aria-label="默认模型"
                    value={form.default_model_id}
                    onChange={(e) => setForm((p) => ({ ...p, default_model_id: e.target.value }))}
                  >
                    <option value="">继承功能绑定 / 系统默认</option>
                    {models.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.display_name || m.id.slice(0, 8)}
                        {m.provider_label ? ` · ${m.provider_label}` : ""}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label>温度 temperature（可选，0~2）</label>
                  <input
                    className="input"
                    type="number"
                    step="0.1"
                    min="0"
                    max="2"
                    value={form.temperature}
                    onChange={(e) => setForm((p) => ({ ...p, temperature: e.target.value }))}
                    placeholder="留空使用绑定/默认值"
                    aria-label="温度"
                  />
                </div>
              </div>
              <div className="field">
                <label>关联技能</label>
                <span className="hint" style={{ marginBottom: 6 }}>
                  启用中的技能会附加提示词与示例；技能声明的工具白名单会收窄上方已勾选的工具（技能不能授予未勾选的工具），知识库连接器并入检索范围，技能默认模型仅在未指定模型时兜底。
                </span>
                {skills.length === 0 ? (
                  <span className="hint">还没有技能，可在「技能」页面创建。</span>
                ) : (
                  <div className="check-list">
                    {skills.map((s) => (
                      <label key={s.id}>
                        <input
                          type="checkbox"
                          checked={form.skill_ids.includes(s.id)}
                          onChange={(e) =>
                            setForm((p) => ({
                              ...p,
                              skill_ids: e.target.checked
                                ? [...p.skill_ids, s.id]
                                : p.skill_ids.filter((id) => id !== s.id),
                            }))
                          }
                        />
                        {s.name}
                      </label>
                    ))}
                  </div>
                )}
              </div>
              <div className="field">
                <label>关联知识库（对话时自动检索）</label>
                {kbConnectors.length === 0 ? (
                  <span className="hint">还没有知识库连接器，可在「知识库」页面创建。</span>
                ) : (
                  <div className="check-list">
                    {kbConnectors.map((c) => (
                      <label key={c.id}>
                        <input
                          type="checkbox"
                          checked={form.kb_connector_ids.includes(c.id)}
                          onChange={(e) =>
                            setForm((p) => ({
                              ...p,
                              kb_connector_ids: e.target.checked
                                ? [...p.kb_connector_ids, c.id]
                                : p.kb_connector_ids.filter((id) => id !== c.id),
                            }))
                          }
                        />
                        {c.name}
                        {!c.enabled && <span className="hint">（已停用）</span>}
                      </label>
                    ))}
                  </div>
                )}
              </div>
              <div className="field">
                <label>可用工具（勾选后模型可在对话中调用，不勾选=不允许工具）</label>
                {tools.length === 0 ? (
                  <span className="hint">暂无可用工具。</span>
                ) : (
                  <div className="check-list">
                    {tools.map((t) => (
                      <label key={t.name} title={t.description}>
                        <input
                          type="checkbox"
                          checked={form.tool_allowlist.includes(t.name)}
                          onChange={(e) =>
                            setForm((p) => ({
                              ...p,
                              tool_allowlist: e.target.checked
                                ? [...p.tool_allowlist, t.name]
                                : p.tool_allowlist.filter((n) => n !== t.name),
                            }))
                          }
                        />
                        <code style={{ fontSize: 12 }}>{t.name}</code>
                        {t.source === "mcp" && <span className="tag accent" style={{ fontSize: 10 }}>MCP</span>}
                        <span className="hint" style={{ fontSize: 11 }}>{t.description.slice(0, 28)}…</span>
                      </label>
                    ))}
                  </div>
                )}
              </div>
              <div className="field">
                <label className="row" style={{ gap: 6 }}>
                  <input
                    type="checkbox"
                    checked={form.enabled}
                    onChange={(e) => setForm((p) => ({ ...p, enabled: e.target.checked }))}
                  />
                  启用
                </label>
              </div>

              <div className="divider" />
              <div className="card-head">
                <div className="card-title">示例对话</div>
                <span className="hint">按 order 升序注入系统提示词；停用的示例不会生效</span>
                <span className="spacer" />
                <button
                  className="btn sm"
                  onClick={() =>
                    setForm((p) => ({
                      ...p,
                      examples: [
                        ...p.examples,
                        { title: "", user: "", assistant: "", enabled: true, order: p.examples.length + 1 },
                      ],
                    }))
                  }
                >
                  ＋ 添加示例
                </button>
              </div>
              {form.examples.map((ex, idx) => (
                <div key={idx} className="examples-row">
                  <div className="row" style={{ marginBottom: 8 }}>
                    <input
                      className="input"
                      style={{ flex: 1 }}
                      value={ex.title || ""}
                      onChange={(e) => updateExample(idx, { title: e.target.value })}
                      placeholder="场景名称（可选）"
                    aria-label="示例场景名称"
                    />
                    <input
                      className="input"
                      type="number"
                      style={{ width: 80 }}
                      value={ex.order}
                      onChange={(e) => updateExample(idx, { order: Number(e.target.value) || 0 })}
                      title="注入顺序"
                      aria-label="示例注入顺序"
                    />
                    <label className="row" style={{ gap: 4, fontSize: 12 }}>
                      <input
                        type="checkbox"
                        checked={ex.enabled}
                        onChange={(e) => updateExample(idx, { enabled: e.target.checked })}
                      />
                      启用
                    </label>
                    <button
                      className="btn sm danger"
                      onClick={() => setForm((p) => ({ ...p, examples: p.examples.filter((_, i) => i !== idx) }))}
                    >
                      删除
                    </button>
                  </div>
                  <div className="grid2">
                    <div className="field" style={{ marginBottom: 6 }}>
                      <label>用户输入</label>
                      <textarea
                        className="textarea"
                        rows={2}
                        aria-label="示例用户输入"
                        value={ex.user}
                        onChange={(e) => updateExample(idx, { user: e.target.value })}
                      />
                    </div>
                    <div className="field" style={{ marginBottom: 6 }}>
                      <label>助手回答</label>
                      <textarea
                        className="textarea"
                        rows={2}
                        aria-label="示例助手回答"
                        value={ex.assistant}
                        onChange={(e) => updateExample(idx, { assistant: e.target.value })}
                      />
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setEditing(null)} disabled={busy}>
                取消
              </button>
              <button className="btn primary" onClick={() => void save()} disabled={busy}>
                {busy ? "保存中…" : "保存"}
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="删除智能体"
        message={`删除智能体「${deleteTarget?.name || ""}」？绑定该智能体的会话会变为通用助手。`}
        confirmText="删除"
        danger
        busy={busy}
        onConfirm={confirmRemove}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
