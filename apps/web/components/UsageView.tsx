"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { endpoints, type Model, type UsageResponse } from "@/lib/api";
import { errorMessage } from "@/lib/errors";

type Props = { onToast: (text: string, error?: boolean) => void };

function utcDate(offsetDays = 0): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

function fmtCost(n: number): string {
  if (!Number.isFinite(n) || n === 0) return "¥0";
  if (Math.abs(n) >= 1) return `¥${n.toFixed(2)}`;
  return `¥${n.toFixed(6)}`;
}

export default function UsageView({ onToast }: Props) {
  const [dateFrom, setDateFrom] = useState(utcDate(-6));
  const [dateTo, setDateTo] = useState(utcDate(0));
  const [usage, setUsage] = useState<UsageResponse | null>(null);
  const [models, setModels] = useState<Model[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    if (dateFrom && dateTo && dateFrom > dateTo) {
      onToast("开始日期不能晚于结束日期", true);
      return;
    }
    setLoading(true);
    try {
      const [u, ms] = await Promise.all([
        endpoints.usage({ date_from: dateFrom || undefined, date_to: dateTo || undefined }),
        endpoints.models(),
      ]);
      setUsage(u);
      setModels(ms);
    } catch (e) {
      onToast(errorMessage(e, "加载用量失败"), true);
    } finally {
      setLoading(false);
    }
  }, [dateFrom, dateTo, onToast]);

  useEffect(() => {
    void load();
  }, [load]);

  const modelName = useMemo(() => {
    const map = new Map(models.map((m) => [m.id, m.display_name || m.model_key]));
    return (id: string | null) => (id ? map.get(id) || `未知模型（${id.slice(0, 8)}）` : "系统默认模型");
  }, [models]);

  const setRange = (days: number | null) => {
    if (days === null) {
      setDateFrom("");
      setDateTo("");
    } else if (days === 0) {
      setDateFrom(utcDate(0));
      setDateTo(utcDate(0));
    } else {
      setDateFrom(utcDate(-(days - 1)));
      setDateTo(utcDate(0));
    }
  };

  const totalTokens = usage ? usage.prompt_tokens + usage.completion_tokens : 0;

  const daily = useMemo(() => {
    if (!usage) return [];
    const map = new Map<string, { prompt: number; completion: number; cost: number }>();
    for (const it of usage.items) {
      if (!it.day) continue;
      const cur = map.get(it.day) || { prompt: 0, completion: 0, cost: 0 };
      cur.prompt += it.prompt_tokens;
      cur.completion += it.completion_tokens;
      cur.cost += it.cost;
      map.set(it.day, cur);
    }
    return [...map.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([day, v]) => ({ day, ...v, total: v.prompt + v.completion }));
  }, [usage]);
  const maxDaily = Math.max(1, ...daily.map((d) => d.total));

  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head">
          <h2>用量与成本</h2>
          <span className="spacer" />
          <button className="btn sm" onClick={() => void load()} disabled={loading}>
            刷新
          </button>
        </div>
        <p className="view-desc">
          统计当前账号在所选日期范围内的模型调用次数、token 用量与按模型单价估算的成本（日期按 UTC 自然日）。
        </p>

        <div className="card">
          <div className="row" style={{ flexWrap: "wrap" }}>
            <div className="field" style={{ marginBottom: 0 }}>
              <label>开始日期</label>
              <input
                className="input"
                type="date"
                aria-label="开始日期"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
              />
            </div>
            <div className="field" style={{ marginBottom: 0 }}>
              <label>结束日期</label>
              <input
                className="input"
                type="date"
                aria-label="结束日期"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
              />
            </div>
            <span className="spacer" />
            <div className="row" style={{ flexWrap: "wrap" }}>
              <button className="btn sm" onClick={() => setRange(0)}>今日</button>
              <button className="btn sm" onClick={() => setRange(7)}>近 7 天</button>
              <button className="btn sm" onClick={() => setRange(30)}>近 30 天</button>
              <button className="btn sm" onClick={() => setRange(null)}>全部</button>
            </div>
          </div>
        </div>

        {usage && usage.budget_status && usage.budget_status !== "unset" && (
          <div className={`card budget-banner ${usage.budget_status}`}>
            <div className="row" style={{ flexWrap: "wrap" }}>
              <strong>
                {usage.budget_status === "exceeded"
                  ? "今日成本已超出预算"
                  : usage.budget_status === "warning"
                    ? "今日成本接近预算上限"
                    : "今日预算充足"}
              </strong>
              <span className="hint">
                今日已用 {fmtCost(usage.today_cost ?? 0)} / 预算 {fmtCost(usage.daily_cost_budget ?? 0)}
              </span>
              <span className="spacer" />
              <a className="btn sm" href="/settings">调整预算</a>
            </div>
            <div className="budget-bar-wrap">
              <div
                className={`budget-bar ${usage.budget_status}`}
                style={{ width: `${Math.min(100, ((usage.today_cost ?? 0) / Math.max(1e-9, usage.daily_cost_budget || 1)) * 100)}%` }}
              />
            </div>
          </div>
        )}

        <div className="stat-grid" style={{ marginBottom: 14 }}>
          <div className="stat">
            <div className="n">{usage?.requests ?? 0}</div>
            <div className="l">请求次数</div>
          </div>
          <div className="stat">
            <div className="n">{totalTokens.toLocaleString()}</div>
            <div className="l">总 tokens</div>
          </div>
          <div className="stat">
            <div className="n">{usage?.prompt_tokens.toLocaleString() ?? 0}</div>
            <div className="l">输入 tokens</div>
          </div>
          <div className="stat">
            <div className="n">{usage?.completion_tokens.toLocaleString() ?? 0}</div>
            <div className="l">输出 tokens</div>
          </div>
          <div className="stat">
            <div className="n">{fmtCost(usage?.cost ?? 0)}</div>
            <div className="l">估算成本</div>
          </div>
        </div>

        {daily.length > 0 && (
          <div className="card">
            <div className="card-head">
              <div className="card-title">每日 Token 趋势</div>
              <span className="spacer" />
              <span className="hint">悬停查看当日明细</span>
            </div>
            <div className="trend-chart" role="img" aria-label="每日 Token 用量柱状图">
              {daily.map((d) => (
                <div
                  key={d.day}
                  className="trend-col"
                  title={`${d.day}：输入 ${d.prompt.toLocaleString()} / 输出 ${d.completion.toLocaleString()} tokens · 成本 ${fmtCost(d.cost)}`}
                >
                  <div className="trend-bar-wrap">
                    <div className="trend-bar prompt" style={{ height: `${(d.prompt / maxDaily) * 100}%` }} />
                    <div className="trend-bar completion" style={{ height: `${(d.completion / maxDaily) * 100}%` }} />
                  </div>
                  <div className="trend-label">{d.day.slice(5)}</div>
                </div>
              ))}
            </div>
            <div className="trend-legend">
              <span><i className="dot prompt" />输入 tokens</span>
              <span><i className="dot completion" />输出 tokens</span>
            </div>
          </div>
        )}

        {usage && (usage.model_stats?.length ?? 0) > 0 && (
          <div className="card">
            <div className="card-head">
              <div className="card-title">模型调用稳定性</div>
              <span className="spacer" />
              <span className="hint">
                尝试 {usage.attempts_total ?? 0} 次 · 失败 {usage.failed_attempts ?? 0} 次 · 降级 {usage.fallback_requests ?? 0} 次
              </span>
            </div>
            <p className="hint" style={{ marginTop: 0 }}>
              统计候选模型每次尝试结果（含降级重试与失败尝试）；成功率不含用户主动取消。
            </p>
            <div className="usage-table-wrap">
              <div className="usage-row usage-head" style={{ gridTemplateColumns: "1.8fr .8fr .8fr .8fr 1fr" }}>
                <span>模型</span>
                <span>尝试</span>
                <span>失败</span>
                <span>取消</span>
                <span>成功率</span>
              </div>
              {usage.model_stats!.map((m) => (
                <div key={m.model_key} className="usage-row" style={{ gridTemplateColumns: "1.8fr .8fr .8fr .8fr 1fr" }}>
                  <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }} title={m.model_key}>
                    {m.model_key}
                  </span>
                  <span>{m.attempts}</span>
                  <span style={m.failures > 0 ? { color: "var(--danger)" } : undefined}>{m.failures}</span>
                  <span>{m.canceled}</span>
                  <span>{(m.success_rate * 100).toFixed(1)}%</span>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="card">
          <div className="card-head">
            <div className="card-title">按日期 / 模型明细</div>
            <span className="spacer" />
            <span className="hint">{usage ? `${usage.items.length} 条` : ""}</span>
          </div>
          {loading && <div className="hint">加载中…</div>}
          {!loading && (!usage || usage.items.length === 0) && (
            <div className="hint">所选范围内暂无用量记录。</div>
          )}
          {!loading && usage && usage.items.length > 0 && (
            <div className="usage-table-wrap">
              <div className="usage-row usage-head">
                <span>日期</span>
                <span>模型</span>
                <span>请求</span>
                <span>输入 tokens</span>
                <span>输出 tokens</span>
                <span>成本</span>
              </div>
              {usage.items.map((item, idx) => (
                <div key={`${item.day}-${item.model_id}-${idx}`} className="usage-row">
                  <span>{item.day || "—"}</span>
                  <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }}>
                    {modelName(item.model_id)}
                  </span>
                  <span>{item.requests}</span>
                  <span>{item.prompt_tokens.toLocaleString()}</span>
                  <span>{item.completion_tokens.toLocaleString()}</span>
                  <span>{fmtCost(item.cost)}</span>
                </div>
              ))}
              <div className="usage-row" style={{ fontWeight: 600, borderBottom: "none" }}>
                <span>合计</span>
                <span />
                <span>{usage.requests}</span>
                <span>{usage.prompt_tokens.toLocaleString()}</span>
                <span>{usage.completion_tokens.toLocaleString()}</span>
                <span>{fmtCost(usage.cost)}</span>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
