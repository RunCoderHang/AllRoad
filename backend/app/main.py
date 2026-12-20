import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import get_settings
from .db import engine
from .errors import (
    ApiError,
    api_error_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_error_handler,
)
from .outbox import outbox_relay_loop
from .redis_client import get_redis
from .routers import agents, auth, conversations, devices, models, providers, skills, stream, tasks, usage

_settings = get_settings()
logger = logging.getLogger("allroad")


def _configure_logging() -> None:
    level = getattr(logging, _settings.log_level.upper(), logging.INFO)
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _configure_logging()
    stop = asyncio.Event()
    relay_task = asyncio.create_task(outbox_relay_loop(stop))
    try:
        yield
    finally:
        stop.set()
        relay_task.cancel()
        try:
            await relay_task
        except asyncio.CancelledError:
            pass
        await engine.dispose()
        await get_redis().aclose()


app = FastAPI(title="AllRoad API", version="0.7.0", lifespan=lifespan)
app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
app.add_exception_handler(Exception, unhandled_exception_handler)
app.include_router(auth.router)
app.include_router(agents.router)
app.include_router(skills.router)
app.include_router(devices.router)
app.include_router(conversations.router)
app.include_router(providers.router)
app.include_router(models.router)
app.include_router(stream.router)
app.include_router(usage.router)
app.include_router(tasks.router)


@app.get("/healthz")
async def healthz() -> JSONResponse:
    """健康检查：仅返回连通状态；异常详情写服务端日志，不对外回显。"""
    db_ok = False
    redis_ok = False

    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        logger.exception("healthz: database check failed")

    try:
        await get_redis().ping()
        redis_ok = True
    except Exception:  # noqa: BLE001
        logger.exception("healthz: redis check failed")

    ok = db_ok and redis_ok
    return JSONResponse(
        status_code=200 if ok else 503,
        content={
            "db": "ok" if db_ok else "down",
            "redis": "ok" if redis_ok else "down",
        },
    )
