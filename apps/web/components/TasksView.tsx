"use client";

import { useCallback, useEffect, useState } from "react";
import { endpoints, type Task } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import ConfirmDialog from "./ConfirmDialog";

type Props = { onToast: (text: string, error?: boolean) => void };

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

export default function TasksView({ onToast }: Props) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [cancelTarget, setCancelTarget] = useState<Task | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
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
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            {STATUSES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
          <button className="btn sm" onClick={() => void reload()} disabled={loading}>
            刷新
          </button>
        </div>
        <p className="view-desc">
          长任务（后台处理、工具执行等）的状态与进度；排队中 / 运行中的任务可取消。实时进度通过 WebSocket 的 task.progress 事件推送。
        </p>

        {loading && <div className="hint">加载中…</div>}
        {!loading && tasks.length === 0 && (
          <div className="placeholder">暂无任务记录。当前版本尚未提供任务创建入口，后续工具与长任务能力会在这里展示。</div>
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
              {t.result && (
                <div className="hint" style={{ marginTop: 6, wordBreak: "break-all" }}>
                  结果：{JSON.stringify(t.result).slice(0, 200)}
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
