export class ApiError extends Error {
  constructor(code, message, status = 0, details = null) {
    super(message || code || "请求失败");
    this.name = "ApiError";
    this.code = code || `HTTP_${status}`;
    this.status = status;
    this.details = details;
  }
}

export class Client {
  constructor({ baseUrl, accessToken = null, refreshToken = null, fetchImpl = globalThis.fetch, onTokens = null }) {
    this.baseUrl = String(baseUrl || "http://127.0.0.1:8000").replace(/\/+$/, "");
    this.accessToken = accessToken;
    this.refreshToken = refreshToken;
    this.fetchImpl = fetchImpl;
    this.onTokens = onTokens;
  }

  setTokens(pair) {
    if (!pair) return;
    if (pair.access_token) this.accessToken = pair.access_token;
    if (pair.refresh_token !== undefined) this.refreshToken = pair.refresh_token;
    if (this.onTokens) this.onTokens({ accessToken: this.accessToken, refreshToken: this.refreshToken });
  }

  async request(method, path, body = undefined, { auth = true, retry = true } = {}) {
    const url = `${this.baseUrl}${path}`;
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (auth && this.accessToken) headers.Authorization = `Bearer ${this.accessToken}`;

    let res;
    try {
      res = await this.fetchImpl(url, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    } catch (err) {
      throw new ApiError("NETWORK_ERROR", `无法连接服务器 ${this.baseUrl}：${err?.cause?.code || err.message}`, 0);
    }

    if (res.status === 401 && auth && retry && this.refreshToken) {
      const refreshed = await this.refresh();
      if (refreshed) return this.request(method, path, body, { auth, retry: false });
    }

    const text = await res.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
    }
    if (!res.ok) {
      const code = data && typeof data === "object" && data.code ? data.code : `HTTP_${res.status}`;
      const message = data && typeof data === "object" && data.message ? data.message : text.slice(0, 200) || res.statusText;
      throw new ApiError(code, message, res.status, data?.details ?? null);
    }
    return data ?? {};
  }

  async refresh() {
    if (!this.refreshToken) return false;
    try {
      const res = await this.fetchImpl(`${this.baseUrl}/v1/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ refresh_token: this.refreshToken }),
      });
      if (!res.ok) return false;
      const pair = await res.json();
      if (!pair?.access_token) return false;
      this.setTokens(pair);
      return true;
    } catch {
      return false;
    }
  }

  wsUrl(pathWithQuery) {
    const wsBase = this.baseUrl.replace(/^http/i, "ws");
    return `${wsBase}${pathWithQuery}`;
  }
}
