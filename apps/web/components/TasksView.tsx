"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { endpoints, type Agent, type ScheduledTask, type ScheduledTaskInput, type ScheduleKind, type TaskRun } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import ConfirmDialog from "./ConfirmDialog";

type Props = { onToast: (text: string, error?: boolean) => void; onOpenConversation?: (id: string) => void };

const WEEKDAYS = [
  [1, "周一"],
  [2, "周二"],
  [3, "周三"],
  [4, "周四"],
  [5, "周五"],
  [6, "周六"],
  [7, "周日"],
] as const;

const TIMEZONES = ["Asia/Shanghai", "UTC", "Asia/Tokyo", "America/New_York", "Europe/London"];

const STATUS_META: Record<string, { label: string; cls: string }> = {
  running: { label: "运行中", cls: "accent" },
  succeeded: { label: "成功", cls: "ok" },
  failed: { label: "失败", cls: "danger" },
  canceled: { label: "已取消", cls: "" },
};

type FormState = {
  name: string;
  prompt: string;
  agentId: string;
  scheduleKind: ScheduleKind;
  intervalValue: string;
  intervalUnit: "minute" | "hour";
  timeOfDay: string;
  weekdays: number[];
  cronExpr: string;
  timezone: string;
  enabled: boolean;
};

const EMPTY_FORM: FormState = {
  name: "",
  prompt: "",
  agentId: "",
  scheduleKind: "daily",
  intervalValue: "1",
  intervalUnit: "hour",
  timeOfDay: "09:00",
  weekdays: [1],
  cronExpr: "0 9 * * *",
  timezone: "Asia/Shanghai",
  enabled: true,
};

function fmtTime(s: string | null): string {
  if (!s) return "—";
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleString();
}

function describeSchedule(t: ScheduledTask): string {
  if (t.schedule_kind === "interval") {
    const m = t.interval_minutes || 0;
    if (m % 60 === 0 && m >= 60) return `每 ${m / 60} 小时`;
    return `每 ${m} 分钟`;
  }
  if (t.schedule_kind === "daily") return `每天 ${t.time_of_day || "09:00"}`;
  if (t.schedule_kind === "weekly") {
    const names = WEEKDAYS.filter(([d]) => (t.weekdays || []).includes(d)).map(([, n]) => n);
    return `每${names.join("、") || "周一"} ${t.time_of_day || "09:00"}`;
  }
  return `Cron：${t.cron_expr || ""}`;
}

export default function TasksView({ onToast, onOpenConversation }: Props) {
  const [tasks, setTasks] = useState<ScheduledTask[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<ScheduledTask | null | "new">(null);
  const [deleteTarget, setDeleteTarget] = useState<ScheduledTask | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [runsFor, setRunsFor] = useState<ScheduledTask | null>(null);
  const [runs, setRuns] = useState<TaskRun[]>([]);
  const [runsLoading, setRunsLoading] = useState(false);

  const reload = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const [ts, ags] = await Promise.all([endpoints.tasks(), endpoints.agents()]);
      setTasks(ts);
      setAgents(ags);
    } catch (e) {
      onToast(errorMessage(e, "加载任务失败"), true);
    } finally {
      if (!silent) setLoading(false);
    }
  }, [onToast]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const hasRunning = tasks.some((t) => t.last_status === "running");
  useEffect(() => {
    if (!hasRunning) return;
    const timer = setInterval(() => void reload(true), 4000);
    return () => clearInterval(timer);
  }, [hasRunning, reload]);

  const agentName = useMemo(() => {
    const map = new Map(agents.map((a) => [a.id, a.name]));
    return (id: string | null) => (id ? map.get(id) || "已删除的智能体" : "默认智能体");
  }, [agents]);

  const openNew = () => {
    setForm(EMPTY_FORM);
    setEditing("new");
  };

  const openEdit = (t: ScheduledTask) => {
    const minutes = t.interval_minutes || 60;
    const useHour = minutes % 60 === 0 && minutes >= 60;
    setForm({
      name: t.name,
      prompt: t.prompt,
      agentId: t.agent_id || "",
      scheduleKind: t.schedule_kind,
      intervalValue: String(useHour ? minutes / 60 : minutes),
      intervalUnit: useHour ? "hour" : "minute",
      timeOfDay: t.time_of_day || "09:00",
      weekdays: t.weekdays && t.weekdays.length ? t.weekdays : [1],
      cronExpr: t.cron_expr || "0 9 * * *",
      timezone: t.timezone || "Asia/Shanghai",
      enabled: t.enabled,
    });
    setEditing(t);
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.name.trim()) {
      onToast("请填写任务名称", true);
      return;
    }
    if (!form.prompt.trim()) {
      onToast("请填写任务提示词", true);
      return;
    }
    const payload: ScheduledTaskInput = {
      name: form.name.trim(),
      prompt: form.prompt.trim(),
      agent_id: form.agentId || null,
      schedule_kind: form.scheduleKind,
      timezone: form.timezone,
      enabled: form.enabled,
    };
    if (form.scheduleKind === "interval") {
      const n = Number(form.intervalValue);
      if (!Number.isFinite(n) || n <= 0) {
        onToast("请填写有效的间隔数值", true);
        return;
      }
      payload.interval_minutes = Math.round(form.intervalUnit === "hour" ? n * 60 : n);
    } else if (form.scheduleKind === "daily") {
      payload.time_of_day = form.timeOfDay || "09:00";
    } else if (form.scheduleKind === "weekly") {
      if (form.weekdays.length === 0) {
        onToast("每周任务至少选择一天", true);
        return;
      }
      payload.time_of_day = form.timeOfDay || "09:00";
      payload.weekdays = [...form.weekdays].sort();
    } else {
      if (!form.cronExpr.trim()) {
        onToast("请填写 Cron 表达式", true);
        return;
      }
      payload.cron_expr = form.cronExpr.trim();
    }
    setBusy(true);
    try {
      if (editing === "new") {
        await endpoints.createTask(payload);
        onToast("定时任务已创建");
      } else if (editing) {
        await endpoints.patchTask(editing.id, payload);
        onToast("定时任务已保存");
      }
      setEditing(null);
      await reload(true);
    } catch (err) {
      onToast(errorMessage(err, "保存失败"), true);
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (t: ScheduledTask) => {
    try {
      await endpoints.patchTask(t.id, { enabled: !t.enabled });
      await reload(true);
    } catch (e) {
      onToast(errorMessage(e, "操作失败"), true);
    }
  };

  const runNow = async (t: ScheduledTask) => {
    setRunningId(t.id);
    try {
      await endpoints.runTask(t.id);
      onToast("已开始运行，稍后可查看运行历史");
      setTimeout(() => void reload(true), 1200);
      setTimeout(() => void reload(true), 4000);
    } catch (e) {
      onToast(errorMessage(e, "运行失败"), true);
    } finally {
      setRunningId(null);
    }
  };

  const openRuns = async (t: ScheduledTask) => {
    setRunsFor(t);
    setRuns([]);
    setRunsLoading(true);
    try {
      setRuns(await endpoints.taskRuns(t.id));
    } catch (e) {
      onToast(errorMessage(e, "加载运行历史失败"), true);
    } finally {
      setRunsLoading(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setBusy(true);
    try {
      await endpoints.deleteTask(deleteTarget.id);
      setDeleteTarget(null);
      await reload(true);
      onToast("定时任务已删除");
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
          <h2>定时任务</h2>
          <span className="spacer" />
          <button className="btn" onClick={() => void reload(false)} disabled={loading}>刷新</button>
          <button className="btn primary" onClick={openNew}>+ 新建定时任务</button>
        </div>
        <p className="view-desc">
          按计划自动创建独立会话并调用指定智能体执行提示词。支持按间隔、每天、每周或 Cron 表达式调度，每次运行都会保留完整会话记录。
        </p>

        {loading && <div className="hint">加载中…</div>}
        {!loading && tasks.length === 0 && (
          <div className="placeholder">
            还没有定时任务。点击右上角「新建定时任务」，例如让某个智能体每天早上 9 点为你整理行业早报。
          </div>
        )}

        {tasks.map((t) => {
          const last = t.last_status ? STATUS_META[t.last_status] : null;
          return (
            <div key={t.id} className="card">
              <div className="card-head" style={{ marginBottom: 6, flexWrap: "wrap" }}>
                <span className="card-title">{t.name}</span>
                <span className="tag">{agentName(t.agent_id)}</span>
                <span className={`tag ${t.enabled ? "ok" : ""}`}>{t.enabled ? "已启用" : "已停用"}</span>
                {last && <span className={`tag ${last.cls}`}>最近：{last.label}</span>}
                <span className="spacer" />
                <button className="btn sm" onClick={() => void runNow(t)} disabled={runningId === t.id}>
                  {runningId === t.id ? "提交中…" : "立即运行"}
                </button>
                <button className="btn sm" onClick={() => void openRuns(t)}>历史</button>
                <button className="btn sm" onClick={() => void toggle(t)}>{t.enabled ? "停用" : "启用"}</button>
                <button className="btn sm" onClick={() => openEdit(t)}>编辑</button>
                <button className="btn sm danger" onClick={() => setDeleteTarget(t)}>删除</button>
              </div>
              <div className="hint" style={{ lineHeight: 1.7 }}>
                调度：{describeSchedule(t)}（{t.timezone}）· 下次运行：{t.enabled ? fmtTime(t.next_run_at) : "已停用"}
                <br />
                上次运行：{fmtTime(t.last_run_at)}
              </div>
              <div className="hint" style={{ marginTop: 6, wordBreak: "break-word" }}>
                提示词：{t.prompt.length > 120 ? `${t.prompt.slice(0, 120)}…` : t.prompt}
              </div>
              {t.last_error && <div className="error-text" style={{ marginTop: 6 }}>最近错误：{t.last_error}</div>}
            </div>
          );
        })}

        {editing && (
          <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setEditing(null)}>
            <div className="modal wide" role="dialog" aria-modal="true" aria-label="定时任务">
              <div className="modal-head">
                <div className="card-title">{editing === "new" ? "新建定时任务" : `编辑：${editing.name}`}</div>
              </div>
              <form onSubmit={save}>
                <div className="modal-body">
                  <div className="grid2">
                    <div className="field">
                      <label htmlFor="task-name">任务名称 *</label>
                      <input
                        id="task-name"
                        className="input"
                        placeholder="例如：每日行业早报"
                        value={form.name}
                        onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                      />
                    </div>
                    <div className="field">
                      <label htmlFor="task-agent">运行智能体</label>
                      <select
                        id="task-agent"
                        className="select"
                        value={form.agentId}
                        onChange={(e) => setForm((p) => ({ ...p, agentId: e.target.value }))}
                      >
                        <option value="">默认智能体（不绑定智能体）</option>
                        {agents.map((a) => (
                          <option key={a.id} value={a.id}>{a.icon ? `${a.icon} ` : ""}{a.name}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor="task-prompt">任务提示词 *</label>
                    <textarea
                      id="task-prompt"
                      className="textarea"
                      rows={3}
                      placeholder="每次运行时发送给智能体的指令，例如：整理今天 AI 领域最重要的 5 条新闻并给出简要解读。"
                      value={form.prompt}
                      onChange={(e) => setForm((p) => ({ ...p, prompt: e.target.value }))}
                    />
                  </div>
                  <div className="grid2">
                    <div className="field">
                      <label htmlFor="task-kind">调度方式</label>
                      <select
                        id="task-kind"
                        className="select"
                        value={form.scheduleKind}
                        onChange={(e) => setForm((p) => ({ ...p, scheduleKind: e.target.value as ScheduleKind }))}
                      >
                        <option value="interval">按间隔（每 N 分钟 / 小时）</option>
                        <option value="daily">每天</option>
                        <option value="weekly">每周</option>
                        <option value="cron">Cron 表达式（高级）</option>
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor="task-tz">时区</label>
                      <select
                        id="task-tz"
                        className="select"
                        value={form.timezone}
                        onChange={(e) => setForm((p) => ({ ...p, timezone: e.target.value }))}
                      >
                        {TIMEZONES.map((tz) => (
                          <option key={tz} value={tz}>{tz}</option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {form.scheduleKind === "interval" && (
                    <div className="row" style={{ flexWrap: "wrap" }}>
                      <div className="field" style={{ marginBottom: 0 }}>
                        <label htmlFor="task-interval">间隔数值（5 分钟 ~ 7 天）</label>
                        <input
                          id="task-interval"
                          className="input"
                          type="number"
                          min="1"
                          value={form.intervalValue}
                          onChange={(e) => setForm((p) => ({ ...p, intervalValue: e.target.value }))}
                        />
                      </div>
                      <div className="field" style={{ marginBottom: 0 }}>
                        <label htmlFor="task-unit">单位</label>
                        <select
                          id="task-unit"
                          className="select"
                          value={form.intervalUnit}
                          onChange={(e) => setForm((p) => ({ ...p, intervalUnit: e.target.value as "minute" | "hour" }))}
                        >
                          <option value="minute">分钟</option>
                          <option value="hour">小时</option>
                        </select>
                      </div>
                    </div>
                  )}

                  {(form.scheduleKind === "daily" || form.scheduleKind === "weekly") && (
                    <div className="field">
                      <label htmlFor="task-time">执行时间（HH:MM）</label>
                      <input
                        id="task-time"
                        className="input"
                        style={{ maxWidth: 140 }}
                        type="time"
                        value={form.timeOfDay}
                        onChange={(e) => setForm((p) => ({ ...p, timeOfDay: e.target.value }))}
                      />
                    </div>
                  )}

                  {form.scheduleKind === "weekly" && (
                    <div className="field">
                      <label>每周执行日</label>
                      <div className="check-list">
                        {WEEKDAYS.map(([d, label]) => (
                          <label key={d}>
                            <input
                              type="checkbox"
                              checked={form.weekdays.includes(d)}
                              onChange={(e) =>
                                setForm((p) => ({
                                  ...p,
                                  weekdays: e.target.checked ? [...p.weekdays, d] : p.weekdays.filter((x) => x !== d),
                                }))
                              }
                            />
                            {label}
                          </label>
                        ))}
                      </div>
                    </div>
                  )}

                  {form.scheduleKind === "cron" && (
                    <div className="field">
                      <label htmlFor="task-cron">Cron 表达式（分 时 日 月 周）</label>
                      <input
                        id="task-cron"
                        className="input"
                        placeholder="0 9 * * 1-5"
                        value={form.cronExpr}
                        onChange={(e) => setForm((p) => ({ ...p, cronExpr: e.target.value }))}
                      />
                      <div className="hint" style={{ marginTop: 4 }}>
                        示例：<code>0 9 * * 1-5</code> 工作日每天 9 点；<code>*/30 * * * *</code> 每 30 分钟；<code>0 8 1 * *</code> 每月 1 日 8 点。
                      </div>
                    </div>
                  )}

                  <label className="row" style={{ gap: 6, cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={form.enabled}
                      onChange={(e) => setForm((p) => ({ ...p, enabled: e.target.checked }))}
                    />
                    启用该任务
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

        {runsFor && (
          <div className="modal-mask" onMouseDown={(e) => e.target === e.currentTarget && setRunsFor(null)}>
            <div className="modal wide" role="dialog" aria-modal="true" aria-label="运行历史">
              <div className="modal-head">
                <div className="card-title">运行历史 · {runsFor.name}</div>
              </div>
              <div className="modal-body">
                {runsLoading && <div className="hint">加载中…</div>}
                {!runsLoading && runs.length === 0 && <div className="hint">暂无运行记录，点击「立即运行」可手动触发一次。</div>}
                {!runsLoading && runs.map((r) => {
                  const meta = STATUS_META[r.status] || { label: r.status, cls: "" };
                  const preview = typeof r.result?.preview === "string" ? r.result.preview : "";
                  return (
                    <div key={r.id} style={{ padding: "10px 0", borderTop: "1px solid rgba(128,128,128,0.18)" }}>
                      <div className="row" style={{ flexWrap: "wrap", marginBottom: 4 }}>
                        <span className={`tag ${meta.cls}`}>{meta.label}</span>
                        <span className="hint">{fmtTime(r.started_at)}{r.finished_at ? ` → ${fmtTime(r.finished_at)}` : ""}</span>
                        <span className="spacer" />
                        {r.conversation_id && onOpenConversation && (
                          <button className="btn sm" onClick={() => { setRunsFor(null); onOpenConversation(r.conversation_id!); }}>
                            打开会话 →
                          </button>
                        )}
                      </div>
                      {preview && <div className="hint" style={{ wordBreak: "break-word" }}>回复摘要：{preview}</div>}
                      {r.error && <div className="error-text">{r.error}</div>}
                    </div>
                  );
                })}
              </div>
              <div className="modal-foot">
                <button className="btn" onClick={() => setRunsFor(null)}>关闭</button>
              </div>
            </div>
          </div>
        )}

        <ConfirmDialog
          open={Boolean(deleteTarget)}
          title="删除定时任务"
          message={`确定删除「${deleteTarget?.name || ""}」？删除后不再按计划执行，已产生的历史会话仍会保留。`}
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
