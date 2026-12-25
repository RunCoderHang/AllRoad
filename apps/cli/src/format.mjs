export function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString("zh-CN", { hour12: false });
}

export function truncate(text, max = 80) {
  const s = String(text || "").replace(/\s+/g, " ").trim();
  return s.length > max ? `${s.slice(0, max)}…` : s;
}

export function statusLabel(status) {
  const map = { running: "运行中", succeeded: "成功", failed: "失败", canceled: "已取消" };
  return map[status] || status || "未运行";
}

export function fmtTask(task) {
  const enabled = task.enabled ? "启用" : "停用";
  const last = task.last_status ? `最近：${statusLabel(task.last_status)}` : "未运行";
  return `${task.name}  [${enabled} · ${last}]\n  调度：${task.schedule_kind} · 下次：${fmtTime(task.next_run_at)} · 上次：${fmtTime(task.last_run_at)}\n  提示词：${truncate(task.prompt, 100)}`;
}
