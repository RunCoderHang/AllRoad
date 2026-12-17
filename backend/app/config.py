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


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
