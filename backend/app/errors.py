from fastapi import Request
from fastapi.responses import JSONResponse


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