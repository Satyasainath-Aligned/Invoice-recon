"""Standardized JSON error response handlers."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

ERROR_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    503: "service_unavailable",
}


def register_error_handlers(app: FastAPI) -> None:
    """Ensure every HTTP and validation error uses {"error": {"code", "message", "details"}}."""

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        body = {
            "code": ERROR_CODES.get(exc.status_code, "error"),
            "message": str(exc.detail),
        }
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": body},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(part) for part in err["loc"]),
                "problem": err["msg"],
            }
            for err in exc.errors()
        ]
        body = {
            "code": "validation_error",
            "message": "The request is not valid",
            "details": details,
        }
        return JSONResponse(status_code=422, content={"error": body})
