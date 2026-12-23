"use client";

import { useCallback, useEffect, useState } from "react";
import { endpoints, type Device } from "@/lib/api";
import { errorMessage } from "@/lib/errors";
import ConfirmDialog from "./ConfirmDialog";

type Props = { onToast: (text: string, error?: boolean) => void };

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

  return (
    <div className="view">
      <div className="view-inner">
        <div className="view-head"><h2>设备与同步</h2></div>
        <p className="view-desc">
          登录过本账号的设备列表（Web / CLI / iPhone / Mac）。远程登出会吊销该设备的刷新令牌并断开其会话。
        </p>
        {loading && <div className="hint">加载中…</div>}
        {!loading && devices.length === 0 && (
          <div className="placeholder">暂无设备记录。使用带设备信息的客户端登录后会出现在这里。</div>
        )}
        {devices.map((d) => (
          <div key={d.id} className="card">
            <div className="card-head" style={{ marginBottom: 6 }}>
              <div className="card-title">{d.name}</div>
              <span className="tag">{d.platform}</span>
              {d.revoked ? <span className="tag danger">已吊销</span> : <span className="tag ok">有效</span>}
              <span className="spacer" />
              {!d.revoked && (
                <button className="btn sm danger" onClick={() => setRevokeTarget(d)} disabled={busy}>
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
    </div>
  );
}
