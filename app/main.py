"""Application factory.

The app is created by a function so tests can build one with a specific
configuration, and so a deployment cannot accidentally start in a mode it was
not configured for: `validate_runtime()` runs before the first request.
"""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1.routes import health, ocr
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.storage import artifacts

logger = logging.getLogger("ocr")


class RequestContext(BaseHTTPMiddleware):
    """Attach a request id and log the shape of each request, never its content."""

    async def dispatch(self, request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        response.headers["X-Request-Id"] = request.state.request_id
        # Method, route template, status and duration only. No filenames, no
        # text, no tenant: a log line must not become a copy of a case file.
        route = request.scope.get("route")
        template = getattr(route, "path", request.url.path)
        logger.info(
            "request method=%s route=%s status=%s ms=%s",
            request.method,
            template,
            response.status_code,
            elapsed_ms,
        )
        return response


class BodyLimitMiddleware(BaseHTTPMiddleware):
    """Refuse an oversized body before it is buffered.

    `max_upload_mb` is enforced again while reading the stream; this stops the
    multipart parser from accepting a body that is already too large.
    """

    async def dispatch(self, request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH"):
            declared = request.headers.get("content-length")
            limit = get_settings().max_upload_mb * 1024 * 1024
            # Multipart framing adds overhead on top of the file itself.
            if declared and declared.isdigit() and int(declared) > limit + (1 * 1024 * 1024):
                from fastapi.responses import JSONResponse

                return JSONResponse(
                    status_code=413,
                    content={
                        "request_id": getattr(request.state, "request_id", ""),
                        "error": "file_too_large",
                        "message": "The file exceeds the size limit.",
                    },
                )
        return await call_next(request)


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_runtime()
    settings.ensure_dirs()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    app = FastAPI(
        title="Judicial OCR Service",
        version=health.VERSION,
        description=(
            "Arabic and English OCR for the Yemeni judiciary platform. "
            "Extraction only: documents are processed in memory and are not stored."
        ),
    )

    origins = settings.allowed_origins()
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["x-api-key", "authorization", "content-type"],
        )
    # No wildcard CORS: a browser origin must be named explicitly to be allowed.

    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RequestContext)

    install_error_handlers(app)

    app.include_router(health.router)
    app.include_router(ocr.router, prefix="/api/v1")

    @app.on_event("startup")
    async def _startup() -> None:
        artifacts.sweep()
        logger.info("service starting env=%s", settings.app_env)

    return app


app = create_app()
