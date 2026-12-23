"use client";

import { useCallback, useEffect, useState } from "react";
import { endpoints, type Task } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import ConfirmDialog from "./ConfirmDialog";

type Props = { onToast: (text: string, error?: boolean) => void; onOpenConversation?: (id: string) => void };

const STATUSES: { value: string; label: string; cls: string }[] = [
  { value: "", label: "全部状态", cls: "" },
  { value: "queued", label: "排队中", cls: "warn" },
  { value: "running", label: "运行中", cls: "accent" },
  { value: "succeeded", label: "成功", cls: "ok" },
  { value: "failed", label: "失败", cls: "danger" },
  { value: "canceled", label: "已取消", cls: "" },
];

function statusInfo(status: Task["status"]) {
  return STATUSES.find((s) => s.value === status) || { value: status, label: status, cls: "" };
}

function fmtTime(s: string): string {
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleString();
}

export default function TasksView({ onToast, onOpenConversation }: Props) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [cancelTarget, setCancelTarget] = useState<Task | null>(null);
  const [prompt, setPrompt] = useState("");
  const [taskTitle, setTaskTitle] = useState("");
  const [creating, setCreating] = useState(false);

  const reload = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await endpoints.tasks({ status: statusFilter || undefined, limit: 20 });
      setTasks(res.items);
      setNextCursor(res.nextCursor);
    } catch (e) {
      onToast(errorMessage(e, "加载任务失败"), true);
    } finally {
      setLoading(false);
    }
  }, [statusFilter, onToast]);

  useEffect(() => {
    void reload();
  }, [reload]);

  // 有排队/运行中的任务时轮询进度
  const hasActive = tasks.some((t) => t.status === "queued" || t.status === "running");
  useEffect(() => {
    if (!hasActive) return;
    const timer = setInterval(() => void reload(true), 3000);
    return () => clearInterval(timer);
  }, [hasActive, reload]);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    const content = prompt.trim();
    if (!content) return;
    setCreating(true);
    try {
      await endpoints.createTask({
        prompt: content,
        title: taskTitle.trim() || undefined,
      });
      setPrompt("");
      setTaskTitle("");
      setStatusFilter("");
      await reload(true);
      onToast("任务已创建，正在后台执行");
    } catch (e) {
      onToast(errorMessage(e, "创建任务失败"), true);
    } finally {
      setCreating(false);
    }
  };

  const loadMore = async () => {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const res = await endpoints.tasks({ status: statusFilter || undefined, limit: 20, cursor: nextCursor });
      setTasks((prev) => {
        const seen = new Set(prev.map((t) => t.id));
        return [...prev, ...res.items.filter((t) => !seen.has(t.id))];
      });
      setNextCursor(res.nextCursor);
    } catch (e) {
      onToast(errorMessage(e, "加载更多失败"), true);
    } finally {
      setLoadingMore(false);
    }
  };

  const cancel = async (t: Task) => {
    setBusy(true);
    try {
      const updated = await endpoints.cancelTask(t.id);
      setTasks((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      setCancelTarget(null);
      onToast("任务已取消");
    } catch (e) {
      onToast(errorMessage(e, "取消任务失败"), true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head">
          <h2>任务</h2>
          <span className="spacer" />
          <select
            className="select"
            style={{ width: 150 }}
            aria-label="按状态筛选任务"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            {STATUSES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
          <button className="btn sm" onClick={() => void reload(false)} disabled={loading}>
            刷新
          </button>
        </div>
        <p className="view-desc">
          提交提示词在后台独立会话中执行；运行中的任务可取消，完成后可直接查看完整回复。
        </p>

        <form className="card" onSubmit={create}>
          <div className="card-head"><div className="card-title">新建任务</div></div>
          <div className="field">
            <label htmlFor="task-prompt">任务提示词</label>
            <textarea
              id="task-prompt"
              className="textarea"
              rows={3}
              placeholder="例如：帮我整理一份本周工作复盘大纲，500 字以内"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
            />
          </div>
          <div className="row" style={{ flexWrap: "wrap" }}>
            <input
              className="input"
              style={{ maxWidth: 260 }}
              placeholder="任务名称（可选）"
              aria-label="任务名称"
              value={taskTitle}
              onChange={(e) => setTaskTitle(e.target.value)}
            />
            <span className="spacer" />
            <button className="btn primary" type="submit" disabled={creating || !prompt.trim()}>
              {creating ? "创建中…" : "创建任务"}
            </button>
          </div>
        </form>

        {loading && <div className="hint">加载中…</div>}
        {!loading && tasks.length === 0 && (
          <div className="placeholder">暂无任务记录。在上方输入提示词创建一个后台任务。</div>
        )}

        {tasks.map((t) => {
          const info = statusInfo(t.status);
          const cancelable = t.status === "queued" || t.status === "running";
          return (
            <div key={t.id} className="card">
              <div className="card-head" style={{ marginBottom: 6 }}>
                <span className="card-title" style={{ fontFamily: "ui-monospace, monospace", fontSize: 13 }}>
                  #{t.id.slice(0, 8)}
                </span>
                <span className={`tag ${info.cls}`}>{info.label}</span>
                {t.conversation_id && (
                  <span className="tag">会话 {t.conversation_id.slice(0, 8)}</span>
                )}
                <span className="spacer" />
                {cancelable && (
                  <button className="btn sm danger" onClick={() => setCancelTarget(t)} disabled={busy}>
                    取消任务
                  </button>
                )}
              </div>
              <div className="row" style={{ marginBottom: 6 }}>
                <div className="progress">
                  <i style={{ width: `${Math.max(0, Math.min(100, t.progress))}%` }} />
                </div>
                <span className="hint">{t.progress}%</span>
              </div>
              <div className="hint">
                创建：{fmtTime(t.created_at)} · 更新：{fmtTime(t.updated_at)}
              </div>
              {t.result?.prompt != null && (
                <div className="hint" style={{ marginTop: 6 }}>
                  提示词：{String(t.result.prompt)}
                </div>
              )}
              {t.result?.preview != null && (
                <div className="hint" style={{ marginTop: 6, wordBreak: "break-word" }}>
                  回复摘要：{String(t.result.preview)}
                </div>
              )}
              {t.result?.error != null && (
                <div className="error-text" style={{ marginTop: 6 }}>{String(t.result.error)}</div>
              )}
              {t.result?.note != null && (
                <div className="hint" style={{ marginTop: 6 }}>{String(t.result.note)}</div>
              )}
              {t.conversation_id && (
                <div className="row" style={{ marginTop: 10 }}>
                  <button
                    className="btn sm"
                    onClick={() => onOpenConversation?.(t.conversation_id!)}
                    disabled={!onOpenConversation}
                  >
                    打开完整会话 →
                  </button>
                </div>
              )}
            </div>
          );
        })}

        {nextCursor && (
          <button className="btn ghost full" onClick={() => void loadMore()} disabled={loadingMore}>
            {loadingMore ? "加载中…" : "加载更多"}
          </button>
        )}

        <ConfirmDialog
          open={Boolean(cancelTarget)}
          title="取消任务"
          message={`确定取消任务 #${cancelTarget?.id.slice(0, 8) || ""}？`}
          confirmText="取消任务"
          cancelText="返回"
          danger
          busy={busy}
          onConfirm={() => cancelTarget && void cancel(cancelTarget)}
          onCancel={() => setCancelTarget(null)}
        />
      </div>
    </div>
  );
}
