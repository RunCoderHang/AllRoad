"use client";

import { useCallback, useEffect, useState } from "react";
import AiOptimizeButton from "./AiOptimizeButton";
import ConfirmDialog from "./ConfirmDialog";
import {
  endpoints,
  type AgentExample,
  type AvailableModel,
  type KBConnector,
  type Skill,
  type SkillInput,
} from "@/lib/api";
import { errorMessage } from "@/lib/errors";

type Props = { onToast: (text: string, error?: boolean) => void };

type FormState = {
  name: string;
  description: string;
  system_prompt: string;
  model_id: string;
  tool_allowlist: string;
  kb_connector_ids: string[];
  enabled: boolean;
  examples: AgentExample[];
};

const EMPTY_FORM: FormState = {
  name: "",
  description: "",
  system_prompt: "",
  model_id: "",
  tool_allowlist: "",
  kb_connector_ids: [],
  enabled: true,
  examples: [],
};

export default function SkillsView({ onToast }: Props) {
  const [skills, setSkills] = useState<Skill[]>([]);
  const [models, setModels] = useState<AvailableModel[]>([]);
  const [kbConnectors, setKbConnectors] = useState<KBConnector[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<Skill | null | "new">(null);
  const [deleteTarget, setDeleteTarget] = useState<Skill | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);

  const reload = useCallback(async () => {
    const [list, ms, kbs] = await Promise.all([
      endpoints.skills(),
      endpoints.availableModels(),
      endpoints.kbConnectors(),
    ]);
    setSkills(list);
    setModels(ms);
    setKbConnectors(kbs);
  }, []);

  useEffect(() => {
    setLoading(true);
    reload()
      .catch((e: unknown) => onToast(errorMessage(e, "加载技能失败"), true))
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

  const modelName = (id: string | null) => {
    if (!id) return null;
    const m = models.find((x) => x.id === id);
    return m ? m.display_name || m.id.slice(0, 8) : id.slice(0, 8);
  };

  const kbName = (id: string) => kbConnectors.find((c) => c.id === id)?.name || id.slice(0, 8);

  const openNew = () => {
    setForm(EMPTY_FORM);
    setEditing("new");
  };

  const openEdit = (s: Skill) => {
    setForm({
      name: s.name,
      description: s.description || "",
      system_prompt: s.system_prompt,
      model_id: s.model_id || "",
      tool_allowlist: (s.tool_allowlist || []).join(", "),
      kb_connector_ids: [...(s.kb_connector_ids || [])],
      enabled: s.enabled,
      examples: (s.examples || []).map((e) => ({ ...e, order: e.order ?? 0, enabled: e.enabled !== false })),
    });
    setEditing(s);
  };

  const save = () =>
    guard(async () => {
      if (!form.name.trim()) {
        onToast("请填写技能名称", true);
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
      const payload: SkillInput = {
        name: form.name.trim(),
        description: form.description.trim() || null,
        system_prompt: form.system_prompt,
        model_id: form.model_id || null,
        tool_allowlist: form.tool_allowlist.split(",").map((s) => s.trim()).filter(Boolean),
        kb_connector_ids: form.kb_connector_ids,
        enabled: form.enabled,
        examples,
      };
      if (editing === "new") {
        await endpoints.createSkill(payload);
        onToast("技能已创建");
      } else if (editing) {
        await endpoints.patchSkill(editing.id, payload);
        onToast("技能已保存");
      }
      setEditing(null);
      await reload();
    });

  const remove = (s: Skill) => setDeleteTarget(s);

  const confirmRemove = () => {
    const target = deleteTarget;
    if (!target) return;
    void guard(async () => {
      await endpoints.deleteSkill(target.id);
      setDeleteTarget(null);
      await reload();
      onToast("技能已删除");
    });
  };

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
          <h2>技能</h2>
          <span className="spacer" />
          <button className="btn primary" onClick={openNew}>
            ＋ 新建技能
          </button>
        </div>
        <p className="view-desc">
          技能是可复用的能力包：提示词 + 示例 + 工具白名单 + 知识库 + 可选模型。一个技能可被多个智能体关联使用；
          关联后启用中的技能会附加到对话系统提示词，其工具白名单收窄智能体已勾选的工具，知识库连接器并入检索范围，默认模型仅在智能体未指定模型时生效。
        </p>

        {loading && <div className="hint">加载中…</div>}
        {!loading && skills.length === 0 && (
          <div className="placeholder">还没有技能，点击右上角「新建技能」创建一个吧。</div>
        )}

        {skills.map((s) => (
          <div key={s.id} className="card">
            <div className="card-head" style={{ marginBottom: 6 }}>
              <div className="card-title">{s.name}</div>
              {s.enabled ? <span className="tag ok">启用</span> : <span className="tag warn">停用</span>}
              {s.model_id && <span className="tag">模型：{modelName(s.model_id)}</span>}
              <span className="spacer" />
              <button className="btn sm" onClick={() => openEdit(s)} disabled={busy}>
                编辑
              </button>
              <button className="btn sm danger" onClick={() => remove(s)} disabled={busy}>
                删除
              </button>
            </div>
            {s.description && <div className="hint" style={{ marginBottom: 8 }}>{s.description}</div>}
            <div className="hint" style={{ marginBottom: 8, whiteSpace: "pre-wrap", maxHeight: 60, overflow: "hidden" }}>
              提示词：{s.system_prompt || "（空）"}
            </div>
            {(s.tool_allowlist.length > 0 || s.examples.length > 0 || s.kb_connector_ids.length > 0) && (
              <div className="chip-row">
                {s.tool_allowlist.map((t) => (
                  <span key={t} className="tag">工具：{t}</span>
                ))}
                {s.kb_connector_ids.map((id) => (
                  <span key={id} className="tag">知识库：{kbName(id)}</span>
                ))}
                {s.examples.length > 0 && <span className="tag">示例 {s.examples.length} 条</span>}
              </div>
            )}
          </div>
        ))}
      </div>

      {editing && (
        <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setEditing(null)}>
          <div className="modal wide">
            <div className="modal-head">
              <div className="card-title">{editing === "new" ? "新建技能" : "编辑技能"}</div>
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
                    placeholder="如：中英翻译"
                    aria-label="技能名称"
                  />
                </div>
                <div className="field">
                  <label>默认模型（可选）</label>
                  <select
                    className="select"
                    aria-label="默认模型"
                    value={form.model_id}
                    onChange={(e) => setForm((p) => ({ ...p, model_id: e.target.value }))}
                  >
                    <option value="">继承智能体 / 系统默认（技能模型仅作兜底）</option>
                    {models.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.display_name || m.id.slice(0, 8)}
                        {m.provider_label ? ` · ${m.provider_label}` : ""}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="field">
                <div className="row" style={{ marginBottom: 6 }}>
                  <label style={{ marginBottom: 0 }}>简介</label>
                  <span className="spacer" />
                  <AiOptimizeButton
                    kind="skill_intro"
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
                  placeholder="一句话说明这个技能的用途"
                  aria-label="技能简介"
                />
              </div>
              <div className="field">
                <div className="row" style={{ marginBottom: 6 }}>
                  <label style={{ marginBottom: 0 }}>系统提示词 *</label>
                  <span className="spacer" />
                  <AiOptimizeButton
                    kind="skill_prompt"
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
                  placeholder="描述技能的执行规则……"
                  aria-label="系统提示词"
                />
              </div>
              <div className="field">
                <label>工具白名单（逗号分隔）</label>
                <input
                  className="input"
                  value={form.tool_allowlist}
                  onChange={(e) => setForm((p) => ({ ...p, tool_allowlist: e.target.value }))}
                  placeholder="calc, kb_retrieve"
                  aria-label="工具白名单"
                />
                <span className="hint">
                  声明本技能需要的工具：与智能体已勾选的工具取交集（技能不能授予未勾选的工具）；多个技能同时生效时取白名单并集；留空表示不限制。
                </span>
              </div>
              <div className="field">
                <label>关联知识库（合并到智能体检索范围）</label>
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
        title="删除技能"
        message={`删除技能「${deleteTarget?.name || ""}」？关联的智能体会自动解除该技能。`}
        confirmText="删除"
        danger
        busy={busy}
        onConfirm={confirmRemove}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
