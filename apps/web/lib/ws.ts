"use client";

import { ensureAccessToken, refreshTokens, wsUrl } from "./api";

export type StreamEvent = {
  id: string;
  seq: number;
  user_id?: string;
  type: string;
  ts: string;
  payload: Record<string, any>;
};

export type ConnStatus = "connected" | "connecting" | "reconnecting" | "offline";

/** WebSocket /v1/stream 客户端：cursor 回放、自动重连、心跳响应。 */
export class StreamClient {
  private ws: WebSocket | null = null;
  private closed = false;
  private cursor = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private status: ConnStatus = "offline";

  constructor(
    private readonly onEvent: (ev: StreamEvent) => void,
    private readonly onStatus?: (s: ConnStatus) => void,
  ) {}

  setCursor(cursor: number): void {
    if (cursor > this.cursor) this.cursor = cursor;
  }

  private setStatus(s: ConnStatus): void {
    this.status = s;
    this.onStatus?.(s);
  }

  async start(): Promise<void> {
    this.closed = false;
    await this.open();
  }

  stop(): void {
    this.closed = true;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.pingTimer) clearInterval(this.pingTimer);
    this.reconnectTimer = null;
    this.pingTimer = null;
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        /* ignore */
      }
      this.ws = null;
    }
    this.setStatus("offline");
  }

  private async open(): Promise<void> {
    if (this.closed) return;
    this.setStatus(this.cursor > 0 ? "reconnecting" : "connecting");
    const token = await ensureAccessToken();
    if (!token) {
      const pair = await refreshTokens();
      if (!pair) {
        this.setStatus("offline");
        this.scheduleReconnect();
        return;
      }
    }
    const access = await ensureAccessToken();
    if (!access) {
      this.setStatus("offline");
      this.scheduleReconnect();
      return;
    }
    const ws = new WebSocket(wsUrl(access, this.cursor));
    this.ws = ws;
    ws.onopen = () => {
      this.setStatus("connected");
      if (this.pingTimer) clearInterval(this.pingTimer);
      this.pingTimer = setInterval(() => {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 20000);
    };
    ws.onmessage = (e) => {
      let data: any;
      try {
        data = JSON.parse(e.data as string);
      } catch {
        return;
      }
      if (!data || typeof data !== "object") return;
      if (data.type === "ping" || data.type === "pong") return;
      if (typeof data.seq === "number" && data.seq >= 1) this.setCursor(data.seq);
      this.onEvent(data as StreamEvent);
    };
    ws.onclose = () => {
      if (this.pingTimer) clearInterval(this.pingTimer);
      this.pingTimer = null;
      if (this.ws === ws) this.ws = null;
      if (this.closed) {
        this.setStatus("offline");
        return;
      }
      this.setStatus("reconnecting");
      this.scheduleReconnect();
    };
    ws.onerror = () => {
      try {
        ws.close();
      } catch {
        /* ignore */
      }
    };
  }

  private scheduleReconnect(): void {
    if (this.closed || this.reconnectTimer) return;
    this.reconnectTimer = setTimeout(async () => {
      this.reconnectTimer = null;
      await refreshTokens();
      if (!this.closed) await this.open();
    }, 1500);
  }
}
