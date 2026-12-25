const WEEKDAYS = {
  mon: 1,
  tue: 2,
  wed: 3,
  thu: 4,
  fri: 5,
  sat: 6,
  sun: 7,
};
const WEEKDAY_NAMES = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"];

export function normalizeTime(text) {
  const raw = String(text || "").trim();
  const m = /^(\d{1,2}):(\d{2})$/.exec(raw);
  if (!m) throw new Error("时间格式应为 HH:MM，例如 09:00");
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (h < 0 || h > 23 || min < 0 || min > 59) throw new Error("时间超出范围（00:00 ~ 23:59）");
  return `${String(h).padStart(2, "0")}:${String(min).padStart(2, "0")}`;
}

export function parseDuration(text) {
  const raw = String(text || "").trim().toLowerCase();
  const m = /^(\d+)(m|h|d)?$/.exec(raw);
  if (!m) throw new Error("间隔格式示例：30m、2h、1d");
  const value = Number(m[1]);
  const unit = m[2] || "m";
  const minutes = unit === "d" ? value * 1440 : unit === "h" ? value * 60 : value;
  if (minutes < 5) throw new Error("间隔至少 5 分钟");
  if (minutes > 10080) throw new Error("间隔最多 7 天（10080 分钟）");
  return minutes;
}

export function parseWeekly(text) {
  const raw = String(text || "").trim();
  const [daysPart, timePart] = raw.split("@");
  if (!daysPart) throw new Error("每周格式示例：1,3,5@09:00 或 mon,wed@09:00");
  const days = [];
  for (const token of daysPart.split(",")) {
    const t = token.trim().toLowerCase();
    if (!t) continue;
    let day;
    if (/^[1-7]$/.test(t)) day = Number(t);
    else if (WEEKDAYS[t]) day = WEEKDAYS[t];
    else throw new Error(`无法识别的星期：${token}（支持 1-7 或 mon/tue/wed/thu/fri/sat/sun）`);
    if (!days.includes(day)) days.push(day);
  }
  if (days.length === 0) throw new Error("至少选择一天");
  days.sort((a, b) => a - b);
  return { weekdays: days, time_of_day: normalizeTime(timePart || "09:00") };
}

export function buildScheduleInput(flags) {
  if (flags.every) return { schedule_kind: "interval", interval_minutes: parseDuration(flags.every) };
  if (flags.daily) return { schedule_kind: "daily", time_of_day: normalizeTime(flags.daily) };
  if (flags.weekly) return { schedule_kind: "weekly", ...parseWeekly(flags.weekly) };
  if (flags.cron) {
    const expr = String(flags.cron).trim();
    if (!expr) throw new Error("Cron 表达式不能为空");
    return { schedule_kind: "cron", cron_expr: expr };
  }
  throw new Error('请指定调度方式：--every 30m | --daily 09:00 | --weekly 1,3,5@09:00 | --cron "0 9 * * *"');
}

export function describeSchedule(task) {
  if (task.schedule_kind === "interval") {
    const m = Number(task.interval_minutes || 0);
    if (m % 60 === 0 && m >= 60) return `每 ${m / 60} 小时`;
    return `每 ${m} 分钟`;
  }
  if (task.schedule_kind === "daily") return `每天 ${task.time_of_day || "09:00"}`;
  if (task.schedule_kind === "weekly") {
    const names = (task.weekdays || []).map((d) => WEEKDAY_NAMES[d] || `周${d}`).join("、");
    return `每${names || "周一"} ${task.time_of_day || "09:00"}`;
  }
  return `Cron：${task.cron_expr || ""}`;
}
