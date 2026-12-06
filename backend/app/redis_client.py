import redis.asyncio as redis

from .config import get_settings

_settings = get_settings()

_redis_pool = redis.ConnectionPool.from_url(_settings.redis_url, decode_responses=True)


def get_redis() -> redis.Redis:
    return redis.Redis(connection_pool=_redis_pool)
