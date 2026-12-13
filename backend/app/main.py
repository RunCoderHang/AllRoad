from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .config import get_settings
from .db import engine
from .errors import ApiError, api_error_handler
from .redis_client import get_redis
from .routers import auth, devices

_settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await engine.dispose()
    await get_redis().aclose()


app = FastAPI(title="AllRoad API", version="0.7.0", lifespan=lifespan)
app.add_exception_handler(ApiError, api_error_handler)
app.include_router(auth.router)
app.include_router(devices.router)


@app.get("/healthz")
async def healthz() -> JSONResponse:
    """健康检查：确认数据库与 Redis 连通。"""
    db_ok = False
    redis_ok = False
    errs: list[str] = []

    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:  # noqa: BLE001
        errs.append(f"db: {exc}")

    try:
        await get_redis().ping()
        redis_ok = True
    except Exception as exc:  # noqa: BLE001
        errs.append(f"redis: {exc}")

    ok = db_ok and redis_ok
    return JSONResponse(
        status_code=200 if ok else 503,
        content={
            "db": "ok" if db_ok else "down",
            "redis": "ok" if redis_ok else "down",
            "errors": errs or None,
        },
    )
