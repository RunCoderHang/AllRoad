from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置，从环境变量 / .env 读取。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    redis_url: str
    jwt_secret: str
    jwt_refresh_secret: str
    encryption_key: str
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    log_level: str = "info"
    cors_origins: str = ""
    # Web 端 Cookie 模式（HTTPS 下生效）：refresh_token 存 HttpOnly Cookie
    cookie_secure: bool = True
    cookie_domain: str | None = None

    # 系统默认模型（OpenAI 兼容端点；Epic G 多模型 CRUD 之前的 M1 最小接入）
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_timeout_seconds: float = 60.0
    llm_temperature: float | None = None
    llm_context_messages: int = 40  # 组装上下文时最多带入的历史消息条数
    llm_enabled: bool = True  # false 时关闭所有模型调用（验收脚本隔离 Agent 用）


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
