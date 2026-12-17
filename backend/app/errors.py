import logging

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("allroad")

_HTTP_STATUS_CODES: dict[int, str] = {
    401: "AUTH_TOKEN_INVALID",
    404: "RESOURCE_NOT_FOUND",
    429: "RATE_LIMITED",
    503: "SERVICE_UNAVAILABLE",
}


class ApiError(Exception):
    """统一业务错误，交由异常处理器输出为 Error 契约结构。"""

    def __init__(
        self,
        code: str,
        status_code: int = 400,
        message: str | None = None,
        details: dict | None = None,
    ) -> None:
        self.code = code
        self.status_code = status_code
        self.message = message or code
        self.details = details
        super().__init__(self.message)


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message, "details": exc.details},
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """请求体/参数校验失败 → 统一 Error 结构（VALIDATION_ERROR 422）。"""
    return JSONResponse(
        status_code=422,
        content={
            "code": "VALIDATION_ERROR",
            "message": "请求参数校验失败",
            "details": {"errors": jsonable_encoder(exc.errors())},
        },
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """框架层 HTTPException（404/405 等）→ 统一 Error 结构。"""
    if exc.status_code in _HTTP_STATUS_CODES:
        code = _HTTP_STATUS_CODES[exc.status_code]
    elif exc.status_code >= 500:
        code = "INTERNAL_ERROR"
    else:
        code = "VALIDATION_ERROR"
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": code, "message": str(exc.detail), "details": None},
        headers=getattr(exc, "headers", None),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """兜底：未预期异常只记日志，对外统一 INTERNAL_ERROR，不泄露内部细节。"""
    logger.exception("unhandled error: %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"code": "INTERNAL_ERROR", "message": "服务器内部错误", "details": None},
    )
