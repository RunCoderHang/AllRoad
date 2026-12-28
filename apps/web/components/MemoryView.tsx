"use client";

import { useCallback, useEffect, useState } from "react";
import { endpoints, type Memory, type MemoryKind } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import ConfirmDialog from "./ConfirmDialog";

type Props = { onToast: (text: string, error?: boolean) => void };

const KIND_META: Record<MemoryKind, { label: string; cls: string }> = {
  profile: { label: "身份背景", cls: "accent" },
  preference: { label: "偏好习惯", cls: "warn" },
  project: { label: "项目约定", cls: "" },
  fact: { label: "其他事实", cls: "" },
};

const KINDS: MemoryKind[] = ["profile", "preference", "project", "fact"];

export default function MemoryView({ onToast }: Props) {
  const [memories, setMemories] = useState<Memory[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const [kindFilter, setKindFilter] = useState("");
  const [editing, setEditing] = useState<Memory | null | "new">(null);
  const [formKind, setFormKind] = useState<MemoryKind>("preference");
  const [formContent, setFormContent] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<Memory | null>(null);

  const reload = useCallback(async (query = "", kind = "") => {
    setLoading(true);
    try {
      setMemories(await endpoints.memories({ q: query || undefined, kind: kind || undefined }));
    } catch (e) {
      onToast(errorMessage(e, "加载记忆失败"), true);
    } finally {
      setLoading(false);
    }
  }, [onToast]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const search = (e: React.FormEvent) => {
    e.preventDefault();
    void reload(q.trim(), kindFilter);
  };

  const openNew = () => {
    setFormKind("preference");
    setFormContent("");
    setEditing("new");
  };

  const openEdit = (m: Memory) => {
    setFormKind(m.kind);
    setFormContent(m.content);
    setEditing(m);
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formContent.trim()) {
      onToast("请填写记忆内容", true);
      return;
    }
    setBusy(true);
    try {
      if (editing === "new") {
        await endpoints.createMemory({ kind: formKind, content: formContent.trim() });
        onToast("记忆已添加");
      } else if (editing) {
        await endpoints.patchMemory(editing.id, { kind: formKind, content: formContent.trim() });
        onToast("记忆已保存");
      }
      setEditing(null);
      await reload(q.trim(), kindFilter);
    } catch (err) {
      onToast(errorMessage(err, "保存失败"), true);
    } finally {
      setBusy(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setBusy(true);
    try {
      await endpoints.deleteMemory(deleteTarget.id);
      setDeleteTarget(null);
      await reload(q.trim(), kindFilter);
      onToast("记忆已删除");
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
          <h2>长期记忆</h2>
          <span className="spacer" />
          <button className="btn" onClick={() => void reload(q.trim(), kindFilter)} disabled={loading}>刷新</button>
          <button className="btn primary" onClick={openNew}>+ 添加记忆</button>
        </div>
        <p className="view-desc">
          关于你的长期信息（身份背景、偏好习惯、项目约定等）。对话时系统会按问题相关性自动参考这些记忆；当你说“记住……”或提到个人偏好时，也会在回复后自动抽取并去重保存。
        </p>

        <form className="card" onSubmit={search}>
          <div className="row" style={{ flexWrap: "wrap" }}>
            <input
              className="input"
              style={{ maxWidth: 300 }}
              placeholder="搜索记忆内容…"
              aria-label="搜索记忆"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            <select
              className="select"
              style={{ width: 150 }}
              aria-label="按类型筛选记忆"
              value={kindFilter}
              onChange={(e) => setKindFilter(e.target.value)}
            >
              <option value="">全部类型</option>
              {KINDS.map((k) => (
                <option key={k} value={k}>{KIND_META[k].label}</option>
              ))}
            </select>
            <button className="btn" type="submit" disabled={loading}>搜索</button>
            <span className="spacer" />
            <span className="hint">共 {memories.length} 条</span>
          </div>
        </form>

        {loading && <div className="hint">加载中…</div>}
        {!loading && memories.length === 0 && (
          <div className="placeholder">
            {q.trim() || kindFilter ? "没有匹配的记忆。" : "还没有长期记忆。你可以在对话中说「请记住：……」，或点击右上角「添加记忆」手动维护。"}
          </div>
        )}

        {memories.map((m) => {
          const meta = KIND_META[m.kind] || { label: m.kind, cls: "" };
          return (
            <div className="card" key={m.id}>
              <div className="card-head" style={{ marginBottom: 6 }}>
                <span className={`tag ${meta.cls}`}>{meta.label}</span>
                <span className="hint">更新：{new Date(m.updated_at).toLocaleString()}</span>
                <span className="spacer" />
                <button className="btn sm" onClick={() => openEdit(m)}>编辑</button>
                <button className="btn sm danger" onClick={() => setDeleteTarget(m)}>删除</button>
              </div>
              <div style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{m.content}</div>
            </div>
          );
        })}

        {editing && (
          <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setEditing(null)}>
            <div className="modal" role="dialog" aria-modal="true" aria-label="记忆">
              <div className="modal-head">
                <div className="card-title">{editing === "new" ? "添加记忆" : "编辑记忆"}</div>
              </div>
              <form onSubmit={save}>
                <div className="modal-body">
                  <div className="field">
                    <label htmlFor="memory-kind">类型</label>
                    <select
                      id="memory-kind"
                      className="select"
                      value={formKind}
                      onChange={(e) => setFormKind(e.target.value as MemoryKind)}
                    >
                      {KINDS.map((k) => (
                        <option key={k} value={k}>{KIND_META[k].label}</option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="memory-content">内容（一条独立、可脱离上下文理解的陈述，≤300 字）</label>
                    <textarea
                      id="memory-content"
                      className="textarea"
                      rows={3}
                      maxLength={300}
                      placeholder="例如：用户偏好简洁直接的中文回答，代码示例优先使用 Python。"
                      value={formContent}
                      onChange={(e) => setFormContent(e.target.value)}
                    />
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
          title="删除记忆"
          message={`确定删除这条记忆？\n「${deleteTarget?.content.slice(0, 60) || ""}${(deleteTarget?.content.length || 0) > 60 ? "…" : ""}」`}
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
