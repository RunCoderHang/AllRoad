"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { endpoints, type Device } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import ConfirmDialog from "./ConfirmDialog";

type Props = { onToast: (text: string, error?: boolean) => void };

const PLATFORM_LABELS: Record<string, string> = {
  web: "网页",
  cli: "命令行",
  ios: "iPhone",
  macos: "Mac",
};

function fmtTime(s: string | null): string {
  if (!s) return "—";
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleString();
}

export default function DevicesView({ onToast }: Props) {
  const [devices, setDevices] = useState<Device[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [revokeTarget, setRevokeTarget] = useState<Device | null>(null);
  const [cleanupOpen, setCleanupOpen] = useState(false);
  const [filter, setFilter] = useState<"all" | "active" | "revoked">("all");

  const reload = useCallback(async () => {
    setDevices(await endpoints.devices());
  }, []);

  useEffect(() => {
    reload()
      .catch((e: unknown) => onToast(errorMessage(e, "加载设备失败"), true))
      .finally(() => setLoading(false));
  }, [reload, onToast]);

  const revoke = async (d: Device) => {
    setBusy(true);
    try {
      await endpoints.deleteDevice(d.id);
      setRevokeTarget(null);
      await reload();
      onToast("设备已吊销");
    } catch (e) {
      onToast(errorMessage(e, "操作失败"), true);
    } finally {
      setBusy(false);
    }
  };

  const cleanupRevoked = async () => {
    setBusy(true);
    try {
      const res = await endpoints.cleanupDevices();
      setCleanupOpen(false);
      await reload();
      onToast(`已清理 ${res.deleted} 个已吊销设备`);
    } catch (e) {
      onToast(errorMessage(e, "清理失败"), true);
    } finally {
      setBusy(false);
    }
  };

  const sorted = useMemo(() => {
    const list = [...devices].sort((a, b) => Number(a.revoked) - Number(b.revoked));
    if (filter === "active") return list.filter((d) => !d.revoked);
    if (filter === "revoked") return list.filter((d) => d.revoked);
    return list;
  }, [devices, filter]);
  const revokedCount = devices.filter((d) => d.revoked).length;
  const activeCount = devices.length - revokedCount;

  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head">
          <h2>设备与同步</h2>
          <span className="spacer" />
          {revokedCount > 0 && (
            <button className="btn sm" onClick={() => setCleanupOpen(true)} disabled={busy}>
              清理已吊销（{revokedCount}）
            </button>
          )}
        </div>
        <p className="view-desc">
          登录过本账号的设备列表（网页 / 命令行 / iPhone / Mac）。远程登出会吊销该设备的登录会话；已吊销的设备可以批量清理。
        </p>
        {loading && <div className="hint">加载中…</div>}
        {!loading && devices.length === 0 && (
          <div className="placeholder">暂无设备记录。使用带设备信息的客户端登录后会出现在这里。</div>
        )}
        {!loading && devices.length > 0 && sorted.length === 0 && (
          <div className="placeholder">当前筛选条件下没有设备。</div>
        )}
        {!loading && devices.length > 0 && (
          <div className="row" style={{ marginBottom: 10, flexWrap: "wrap" }}>
            <span className="hint">有效 {activeCount} 台 · 已吊销 {revokedCount} 台</span>
            <span className="spacer" />
            <div className="row" role="group" aria-label="筛选设备状态">
              {([
                ["all", "全部"],
                ["active", "有效"],
                ["revoked", "已吊销"],
              ] as const).map(([key, label]) => (
                <button
                  key={key}
                  className={`btn sm ${filter === key ? "primary" : ""}`}
                  onClick={() => setFilter(key)}
                  aria-pressed={filter === key}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}
        {sorted.map((d) => (
          <div key={d.id} className="card">
            <div className="card-head" style={{ marginBottom: 6 }}>
              <div className="card-title">{d.name}</div>
              <span className="tag">{PLATFORM_LABELS[d.platform] || d.platform}</span>
              {d.is_current && <span className="tag accent">本机</span>}
              {d.revoked ? <span className="tag danger">已吊销</span> : <span className="tag ok">有效</span>}
              <span className="spacer" />
              {!d.revoked && (
                <button
                  className="btn sm danger"
                  onClick={() => setRevokeTarget(d)}
                  disabled={busy}
                  aria-label={`远程登出设备 ${d.name}`}
                >
                  远程登出
                </button>
              )}
            </div>
            <div className="hint">最近活跃：{fmtTime(d.last_seen_at)}</div>
          </div>
        ))}
      </div>

      <ConfirmDialog
        open={Boolean(revokeTarget)}
        title="远程登出设备"
        message={`远程登出设备「${revokeTarget?.name || ""}」？该设备的登录会话将立即失效。`}
        confirmText="远程登出"
        danger
        busy={busy}
        onConfirm={() => revokeTarget && void revoke(revokeTarget)}
        onCancel={() => setRevokeTarget(null)}
      />
      <ConfirmDialog
        open={cleanupOpen}
        title="清理已吊销设备"
        message={`将永久删除 ${revokedCount} 个已吊销设备记录（不影响当前有效设备），确定继续？`}
        confirmText="清理"
        danger
        busy={busy}
        onConfirm={() => void cleanupRevoked()}
        onCancel={() => setCleanupOpen(false)}
      />
    </div>
  );
}
