import { ApiError } from "./api";

const CODE_MESSAGES: Record<string, string> = {
  AUTH_INVALID_CREDENTIALS: "用户名或密码错误",
  AUTH_TOKEN_EXPIRED: "登录已过期，请重新登录",
  AUTH_TOKEN_INVALID: "登录已失效，请重新登录",
  AUTH_REFRESH_REUSED: "登录状态异常，请重新登录",
  RATE_LIMITED: "操作过于频繁，请稍后再试",
  MODEL_NOT_AVAILABLE: "模型暂时不可用，请检查模型配置或稍后重试",
  MODEL_BINDING_INVALID: "模型绑定配置无效，请检查后重试",
  KB_NOT_CONFIGURED: "知识库尚未配置",
  KB_CONNECTOR_DISABLED: "知识库连接器已停用",
  KB_UPSTREAM_ERROR: "知识库服务暂时不可用，请稍后重试",
  INTERNAL_ERROR: "服务器开小差了，请稍后重试",
  SERVICE_UNAVAILABLE: "服务暂时不可用，请稍后重试",
  TIMEOUT: "请求超时，请检查网络后重试",
  NETWORK_ERROR: "网络连接失败，请检查网络后重试",
  FORBIDDEN: "没有权限执行此操作",
};

// 这些错误码后端返回的中文说明通常更具体（如“同名智能体已存在”），优先展示
const PREFER_SERVER_MESSAGE = new Set([
  "CONFLICT",
  "RESOURCE_NOT_FOUND",
  "VALIDATION_ERROR",
  "CONFLICT_IDEMPOTENCY",
  "CANCEL_NOT_ALLOWED",
  "TOTP_REQUIRED",
  "TOTP_INVALID",
  "KB_NOT_CONFIGURED",
  "KB_CONNECTOR_DISABLED",
  "KB_UPSTREAM_ERROR",
]);

function requestIdOf(err: ApiError): string | null {
  const d = err.details;
  if (d && typeof d === "object" && "request_id" in (d as Record<string, unknown>)) {
    const rid = (d as Record<string, unknown>).request_id;
    if (typeof rid === "string" && rid) return rid;
  }
  return null;
}

export function errorMessage(err: unknown, fallback = "操作失败，请稍后重试"): string {
  if (err instanceof ApiError) {
    if (PREFER_SERVER_MESSAGE.has(err.code) && err.message) return err.message;
    const base = CODE_MESSAGES[err.code] || err.message || fallback;
    const rid = requestIdOf(err);
    if (rid && ["INTERNAL_ERROR", "SERVICE_UNAVAILABLE", "HTTP_500"].includes(err.code)) {
      return `${base}（请求 ID：${rid}）`;
    }
    return base;
  }
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}
