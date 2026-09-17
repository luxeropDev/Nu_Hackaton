import json
import logging
import os
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .api import admin, auth, exports, meetings, protocol
from .core.config import MAX_UPLOAD_SIZE
from .core.db import engine
from .core.request_limits import RequestSizeLimit

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("api")
app = FastAPI(
    title="Аудиопротокол",
    version="1.0.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
for router in (
    auth.router,
    meetings.router,
    protocol.router,
    admin.router,
    exports.router,
):
    app.include_router(router, prefix="/api/v1")


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    detail = (
        exc.detail
        if isinstance(exc.detail, dict)
        else {"code": "HTTP_ERROR", "message": str(exc.detail)}
    )
    return JSONResponse({"error": detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse(
        {
            "error": {
                "code": "INVALID_INPUT",
                "message": "Проверьте поля запроса.",
                "fields": [
                    {"field": ".".join(map(str, x["loc"])), "message": x["msg"]}
                    for x in exc.errors()
                ],
            }
        },
        status_code=422,
    )


@app.middleware("http")
async def security(request: Request, call_next):
    request_id = str(uuid.uuid4())
    origin = request.headers.get("origin")
    expected = os.getenv("PUBLIC_ORIGIN", "http://localhost:8080")
    allowed_origins = {expected}
    if os.getenv("APP_ENV", "development") != "production":
        allowed_origins.update(
            {
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                "http://localhost:8000",
                "http://127.0.0.1:8000",
            }
        )
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and origin
        and origin not in allowed_origins
    ):
        return JSONResponse(
            {
                "error": {
                    "code": "ORIGIN_DENIED",
                    "message": "Источник запроса запрещён.",
                }
            },
            status_code=403,
        )
    length = request.headers.get("content-length")
    if length:
        try:
            excessive = int(length) > MAX_UPLOAD_SIZE + 1024 * 1024
        except ValueError:
            excessive = True
        if excessive:
            return JSONResponse(
                {
                    "error": {
                        "code": "MEDIA_TOO_LARGE",
                        "message": "Превышен допустимый размер запроса.",
                    }
                },
                status_code=413,
            )
    try:
        response = await call_next(request)
    except Exception as exc:
        log.error(
            json.dumps({"request_id": request_id, "error_type": type(exc).__name__})
        )
        response = JSONResponse(
            {
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Ошибка сервера. Обратитесь к администратору.",
                }
            },
            status_code=500,
        )
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    log.info(
        json.dumps(
            {
                "request_id": request_id,
                "user_id": getattr(request.state, "user_id", None),
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
            }
        )
    )
    return response


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM users LIMIT 1"))
    except Exception:
        return JSONResponse({"status": "not_ready"}, status_code=503)
    return {"status": "ready"}


app.add_middleware(RequestSizeLimit)
