import datetime
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_WEAK_PASSWORDS = {
    "12345678",
    "123456789",
    "password",
    "password123",
    "qwerty123",
    "11111111",
    "abc12345",
    "admin123",
}


def validate_password_strength(value: str) -> str:
    """密码至少 8 位，且包含小写/大写/数字/符号中至少两类，拒绝常见弱密码。"""
    if len(value) < 8:
        raise ValueError("密码至少 8 位")
    if value.lower() in _WEAK_PASSWORDS or len(set(value)) == 1:
        raise ValueError("密码过于简单，请使用更复杂的密码")
    classes = sum(
        [
            any(c.islower() for c in value),
            any(c.isupper() for c in value),
            any(c.isdigit() for c in value),
            any(not c.isalnum() for c in value),
        ]
    )
    if classes < 2:
        raise ValueError("密码需包含字母、数字、符号中的至少两类")
    return value


class BootstrapRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8)
    token_mode: Literal["bearer", "cookie"] = "bearer"

    @field_validator("password")
    @classmethod
    def _check_password(cls, v: str) -> str:
        return validate_password_strength(v)


class LoginRequest(BaseModel):
    username: str
    password: str
    totp_code: str | None = None
    remember_me: bool = False
    device_name: str | None = None
    platform: Literal["web", "cli", "ios", "macos"] | None = None
    token_mode: Literal["bearer", "cookie"] = "bearer"

    @model_validator(mode="after")
    def _check_device_pair(self) -> "LoginRequest":
        if (self.device_name is None) != (self.platform is None):
            raise ValueError("device_name 与 platform 必须同时提供或同时省略")
        return self


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, v: str) -> str:
        return validate_password_strength(v)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "Bearer"
    expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    status: str
    daily_cost_budget: float | None = None
    totp_enabled: bool = False
    created_at: datetime.datetime


class BudgetUpdateRequest(BaseModel):
    daily_cost_budget: float | None = Field(default=None, ge=0, le=100000)


class TotpSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class TotpCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=10)


class TotpDisableRequest(BaseModel):
    password: str
    code: str = Field(min_length=6, max_length=10)


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    platform: str
    last_seen_at: datetime.datetime | None = None
    revoked: bool
    is_current: bool = False


class DeviceCleanupOut(BaseModel):
    deleted: int


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    agent_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None
    created_at: datetime.datetime
    updated_at: datetime.datetime


class ConversationListOut(BaseModel):
    items: list[ConversationOut]
    next_cursor: str | None = None


class CreateConversationRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    agent_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None


class UpdateConversationRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    agent_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _no_null_title(self) -> "UpdateConversationRequest":
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title 不能为 null")
        return self


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    metadata: dict = Field(default_factory=dict)
    seq: int
    created_at: datetime.datetime


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=100000)
    model_id: uuid.UUID | None = None
    reply_to: uuid.UUID | None = None


# ---------------- Providers / Models / Bindings ----------------


class ProviderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: str
    label: str | None = None
    base_url: str
    enabled: bool
    has_credentials: bool


class CreateProviderRequest(BaseModel):
    type: str = Field(min_length=1, max_length=50)
    base_url: str = Field(min_length=1, max_length=500)
    credentials: str = Field(min_length=1, max_length=500)
    label: str | None = Field(default=None, max_length=200)
    enabled: bool = True

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, v: str) -> str:
        v = v.strip()
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("base_url 必须以 http:// 或 https:// 开头")
        return v.rstrip("/")


class UpdateProviderRequest(BaseModel):
    type: str | None = Field(default=None, min_length=1, max_length=50)
    base_url: str | None = Field(default=None, min_length=1, max_length=500)
    credentials: str | None = Field(default=None, min_length=1, max_length=500)
    label: str | None = Field(default=None, max_length=200)
    enabled: bool | None = None

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("base_url 必须以 http:// 或 https:// 开头")
        return v.rstrip("/")


class TestResult(BaseModel):
    ok: bool
    latency_ms: int | None = None
    detail: str | None = None


class ModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider_id: uuid.UUID
    model_key: str
    display_name: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    ctx_len: int | None = None
    enabled: bool
    price_in: float | None = None
    price_out: float | None = None


_CAPABILITY = Literal["chat", "embedding", "vision", "tool_calling", "long_context"]


class CreateModelRequest(BaseModel):
    provider_id: uuid.UUID
    model_key: str = Field(min_length=1, max_length=200)
    display_name: str | None = Field(default=None, max_length=200)
    capabilities: list[_CAPABILITY] = Field(default_factory=list)
    ctx_len: int | None = Field(default=None, ge=1)
    enabled: bool = True
    price_in: float | None = Field(default=None, ge=0)
    price_out: float | None = Field(default=None, ge=0)


class UpdateModelRequest(BaseModel):
    model_key: str | None = Field(default=None, min_length=1, max_length=200)
    display_name: str | None = Field(default=None, max_length=200)
    capabilities: list[_CAPABILITY] | None = None
    ctx_len: int | None = Field(default=None, ge=1)
    enabled: bool | None = None
    price_in: float | None = Field(default=None, ge=0)
    price_out: float | None = Field(default=None, ge=0)


class AvailableModelOut(BaseModel):
    id: uuid.UUID
    display_name: str | None = None
    provider_label: str | None = None
    capabilities: list[str] = Field(default_factory=list)


_PURPOSE = Literal["main", "title", "summary", "memory_extract", "embedding", "tool_plan"]


class ModelBindingIn(BaseModel):
    purpose: _PURPOSE
    model_id: uuid.UUID
    fallback_ids: list[uuid.UUID] = Field(default_factory=list)
    params: dict = Field(default_factory=dict)

    @field_validator("params")
    @classmethod
    def _check_params(cls, v: dict) -> dict:
        return _validate_model_params(v) or {}


class ModelBindingOut(BaseModel):
    purpose: str
    model_id: uuid.UUID
    fallback_ids: list[uuid.UUID] = Field(default_factory=list)
    params: dict = Field(default_factory=dict)


class UpsertBindingsRequest(BaseModel):
    bindings: list[ModelBindingIn]

def _validate_model_params(value: dict | None) -> dict | None:
    """校验智能体 / 模型绑定 params：temperature ∈ [0,2]、ctx_len 正整数、stream 布尔。"""
    if value is None:
        return value
    if not isinstance(value, dict):
        raise ValueError("params 必须是对象")
    if "temperature" in value:
        temp = value["temperature"]
        if isinstance(temp, bool) or not isinstance(temp, (int, float)) or not (0 <= float(temp) <= 2):
            raise ValueError("temperature 必须在 0~2 之间")
    if "ctx_len" in value:
        ctx = value["ctx_len"]
        if isinstance(ctx, bool) or not isinstance(ctx, int) or ctx < 1 or ctx > 1_000_000:
            raise ValueError("ctx_len 必须为 1~1000000 的整数")
    if "stream" in value and not isinstance(value["stream"], bool):
        raise ValueError("stream 必须为布尔值")
    return value


# ---------------- Agents（智能体） ----------------


class AgentExample(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    user: str = Field(max_length=20000)
    assistant: str = Field(max_length=20000)
    enabled: bool = True
    order: int = 0


class AgentOut(BaseModel):
    id: uuid.UUID
    name: str
    icon: str | None = None
    description: str | None = None
    system_prompt: str
    tone: str | None = None
    opening: str | None = None
    examples: list[AgentExample] = Field(default_factory=list)
    tool_allowlist: list[str] = Field(default_factory=list)
    kb_connector_ids: list[uuid.UUID] = Field(default_factory=list)
    default_model_id: uuid.UUID | None = None
    params: dict = Field(default_factory=dict)
    skill_ids: list[uuid.UUID] = Field(default_factory=list)
    enabled: bool
    created_at: datetime.datetime
    updated_at: datetime.datetime


class CreateAgentRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    icon: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=2000)
    system_prompt: str = Field(max_length=50000)
    tone: str | None = Field(default=None, max_length=200)
    opening: str | None = Field(default=None, max_length=5000)
    examples: list[AgentExample] = Field(default_factory=list)
    tool_allowlist: list[str] = Field(default_factory=list)
    kb_connector_ids: list[uuid.UUID] = Field(default_factory=list)
    default_model_id: uuid.UUID | None = None
    params: dict = Field(default_factory=dict)
    skill_ids: list[uuid.UUID] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("params")
    @classmethod
    def _check_params(cls, v: dict) -> dict:
        return _validate_model_params(v) or {}

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v


class UpdateAgentRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    icon: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=2000)
    system_prompt: str | None = Field(default=None, max_length=50000)
    tone: str | None = Field(default=None, max_length=200)
    opening: str | None = Field(default=None, max_length=5000)
    examples: list[AgentExample] | None = None
    tool_allowlist: list[str] | None = None
    kb_connector_ids: list[uuid.UUID] | None = None
    default_model_id: uuid.UUID | None = None
    params: dict | None = None
    skill_ids: list[uuid.UUID] | None = None
    enabled: bool | None = None

    @field_validator("params")
    @classmethod
    def _check_params(cls, v: dict | None) -> dict | None:
        return _validate_model_params(v)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @model_validator(mode="after")
    def _reject_null_non_nullable(self) -> "UpdateAgentRequest":
        for field in (
            "name",
            "system_prompt",
            "examples",
            "tool_allowlist",
            "kb_connector_ids",
            "params",
            "skill_ids",
            "enabled",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} 不能为 null")
        return self


# ---------------- Skills（技能包） ----------------


class SkillOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None = None
    system_prompt: str
    examples: list[AgentExample] = Field(default_factory=list)
    tool_allowlist: list[str] = Field(default_factory=list)
    kb_connector_ids: list[uuid.UUID] = Field(default_factory=list)
    model_id: uuid.UUID | None = None
    enabled: bool
    created_at: datetime.datetime
    updated_at: datetime.datetime


class CreateSkillRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    system_prompt: str = Field(max_length=50000)
    examples: list[AgentExample] = Field(default_factory=list)
    tool_allowlist: list[str] = Field(default_factory=list)
    kb_connector_ids: list[uuid.UUID] = Field(default_factory=list)
    model_id: uuid.UUID | None = None
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v


class UpdateSkillRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    system_prompt: str | None = Field(default=None, max_length=50000)
    examples: list[AgentExample] | None = None
    tool_allowlist: list[str] | None = None
    kb_connector_ids: list[uuid.UUID] | None = None
    model_id: uuid.UUID | None = None
    enabled: bool | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("名称不能为空")
        return v

    @model_validator(mode="after")
    def _reject_null_non_nullable(self) -> "UpdateSkillRequest":
        for field in ("name", "system_prompt", "examples", "tool_allowlist", "kb_connector_ids", "enabled"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} 不能为 null")
        return self


# ---------------- Tools（内置工具） ----------------


class ToolInfoOut(BaseModel):
    name: str
    description: str
    parameters: dict = Field(default_factory=dict)
    source: Literal["builtin", "mcp"] = "builtin"
    server_name: str | None = None


# ---------------- MCP 外部工具服务 ----------------


_MCP_TRANSPORT = Literal["stdio", "http"]


def _validate_mcp_pair(transport: str, command: str | None, url: str | None) -> None:
    if transport == "stdio":
        if not command or not command.strip():
            raise ValueError("stdio 类型必须提供启动命令 command")
    else:
        if not url or not (url.strip().startswith("http://") or url.strip().startswith("https://")):
            raise ValueError("http 类型必须提供以 http:// 或 https:// 开头的 url")


class McpServerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    transport: _MCP_TRANSPORT = "stdio"
    command: str | None = Field(default=None, max_length=300)
    args: list[str] = Field(default_factory=list, max_length=50)
    env: dict[str, str] = Field(default_factory=dict)
    url: str | None = Field(default=None, max_length=500)
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def _mcp_name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("名称不能为空")
        return v.strip()

    @model_validator(mode="after")
    def _check_transport(self) -> "McpServerCreate":
        _validate_mcp_pair(self.transport, self.command, self.url)
        return self


class McpServerPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    transport: _MCP_TRANSPORT | None = None
    command: str | None = Field(default=None, max_length=300)
    args: list[str] | None = Field(default=None, max_length=50)
    env: dict[str, str] | None = None
    url: str | None = Field(default=None, max_length=500)
    headers: dict[str, str] | None = None
    enabled: bool | None = None


class McpServerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    transport: _MCP_TRANSPORT
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    url: str | None = None
    enabled: bool
    has_env: bool = False
    has_headers: bool = False
    created_at: datetime.datetime
    updated_at: datetime.datetime


class McpTestToolOut(BaseModel):
    name: str
    description: str = ""


class McpTestOut(BaseModel):
    ok: bool
    tools: list[McpTestToolOut] = Field(default_factory=list)
    error: str | None = None


# ---------------- AI 辅助（表单内容优化） ----------------


_AI_OPTIMIZE_KIND = Literal["agent_intro", "agent_prompt", "skill_intro", "skill_prompt"]


class AiOptimizeRequest(BaseModel):
    kind: _AI_OPTIMIZE_KIND
    name: str = Field(default="", max_length=200)
    current_text: str = Field(default="", max_length=20000)
    description: str = Field(default="", max_length=1000)
    model_id: uuid.UUID | None = None


class AiOptimizeOut(BaseModel):
    text: str
    model: str


# ---------------- Knowledge Base（外部知识库连接器） ----------------


_KB_TYPE = Literal["ragflow", "dify", "fastgpt", "qanything", "custom"]


def _validate_http_url(value: str) -> str:
    v = (value or "").strip()
    if not (v.startswith("http://") or v.startswith("https://")) or len(v) < 10:
        raise ValueError("端点地址必须以 http:// 或 https:// 开头")
    return v


class KBConnectorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    type: _KB_TYPE = "custom"
    endpoint: str = Field(min_length=10, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    config: dict = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("名称不能为空")
        return v.strip()

    @field_validator("endpoint")
    @classmethod
    def _check_endpoint(cls, v: str) -> str:
        return _validate_http_url(v)


class KBConnectorPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    type: _KB_TYPE | None = None
    endpoint: str | None = Field(default=None, min_length=10, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    config: dict | None = None
    enabled: bool | None = None

    @field_validator("endpoint")
    @classmethod
    def _check_endpoint(cls, v: str | None) -> str | None:
        return _validate_http_url(v) if v is not None else None


class KBConnectorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    type: _KB_TYPE
    endpoint: str
    config: dict = Field(default_factory=dict)
    enabled: bool
    has_credentials: bool = False
    created_at: datetime.datetime
    updated_at: datetime.datetime


class KBQueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)


class KBChunkOut(BaseModel):
    content: str
    score: float | None = None
    title: str | None = None


class KBQueryOut(BaseModel):
    connector_id: uuid.UUID
    chunks: list[KBChunkOut] = Field(default_factory=list)
    count: int = 0


class KBRetrievalHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    connector_id: uuid.UUID | None = None
    query: str
    top_k: int
    result_meta: dict | None = None
    created_at: datetime.datetime


# ---------------- Usage（用量与成本） ----------------


class UsageSummaryOut(BaseModel):
    user_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None
    day: datetime.date | None = None
    requests: int
    prompt_tokens: int
    completion_tokens: int
    cost: float


class ModelAttemptStatOut(BaseModel):
    model_key: str
    attempts: int
    failures: int
    canceled: int
    success_rate: float


class UsageResponse(UsageSummaryOut):
    items: list[UsageSummaryOut] = Field(default_factory=list)
    attempts_total: int = 0
    failed_attempts: int = 0
    canceled_attempts: int = 0
    fallback_requests: int = 0
    model_stats: list[ModelAttemptStatOut] = Field(default_factory=list)
    daily_cost_budget: float | None = None
    today_cost: float = 0.0
    budget_status: Literal["unset", "ok", "warning", "exceeded"] = "unset"


# ---------------- Memories（长期记忆） ----------------


_MEMORY_KIND = Literal["fact", "preference", "profile", "project"]


class MemoryCreate(BaseModel):
    kind: _MEMORY_KIND = "fact"
    content: str = Field(min_length=1, max_length=300)

    @field_validator("content")
    @classmethod
    def _memory_content_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("记忆内容不能为空")
        return " ".join(v.split()).strip()


class MemoryUpdate(BaseModel):
    kind: _MEMORY_KIND | None = None
    content: str | None = Field(default=None, min_length=1, max_length=300)


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: _MEMORY_KIND
    content: str
    created_at: datetime.datetime
    updated_at: datetime.datetime


class MemoryExtractRequest(BaseModel):
    conversation_id: uuid.UUID
    last_n: int = Field(default=6, ge=1, le=30)


class MemoryExtractOut(BaseModel):
    count: int
    items: list[MemoryOut] = Field(default_factory=list)


# ---------------- Tasks（定时任务） ----------------


_SCHEDULE_KIND = Literal["interval", "daily", "weekly", "cron"]
_TASK_RUN_STATUS = Literal["running", "succeeded", "failed", "canceled"]


class ScheduledTaskCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    prompt: str = Field(min_length=1, max_length=20000)
    agent_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None
    schedule_kind: _SCHEDULE_KIND = "daily"
    interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    time_of_day: str | None = Field(default=None, max_length=5)
    weekdays: list[int] = Field(default_factory=list)
    cron_expr: str | None = Field(default=None, max_length=120)
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def _task_name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("任务名称不能为空")
        return v.strip()

    @field_validator("prompt")
    @classmethod
    def _task_prompt_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("任务提示词不能为空")
        return v

    @model_validator(mode="after")
    def _check_schedule(self) -> "ScheduledTaskCreate":
        if self.schedule_kind == "interval" and not self.interval_minutes:
            raise ValueError("按间隔调度需要提供 interval_minutes")
        if self.schedule_kind in ("daily", "weekly") and not self.time_of_day:
            self.time_of_day = "09:00"
        if self.schedule_kind == "weekly" and not self.weekdays:
            raise ValueError("每周任务至少选择一天（1=周一 … 7=周日）")
        if self.schedule_kind == "cron" and not (self.cron_expr or "").strip():
            raise ValueError("Cron 调度需要提供 cron_expr")
        return self


class ScheduledTaskPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    prompt: str | None = Field(default=None, min_length=1, max_length=20000)
    agent_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None
    schedule_kind: _SCHEDULE_KIND | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    time_of_day: str | None = Field(default=None, max_length=5)
    weekdays: list[int] | None = None
    cron_expr: str | None = Field(default=None, max_length=120)
    timezone: str | None = Field(default=None, max_length=64)
    enabled: bool | None = None


class ScheduledTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    prompt: str
    agent_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None
    schedule_kind: _SCHEDULE_KIND
    interval_minutes: int | None = None
    time_of_day: str | None = None
    weekdays: list[int] = Field(default_factory=list)
    cron_expr: str | None = None
    timezone: str
    enabled: bool
    next_run_at: datetime.datetime | None = None
    last_run_at: datetime.datetime | None = None
    last_status: str | None = None
    last_error: str | None = None
    created_at: datetime.datetime
    updated_at: datetime.datetime


class TaskRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    status: _TASK_RUN_STATUS
    result: dict | None = None
    error: str | None = None
    started_at: datetime.datetime
    finished_at: datetime.datetime | None = None
