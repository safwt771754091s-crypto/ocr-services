"""Error handling that never leaks internals.

Every failure leaves the service as a stable machine code plus a short message
written for the caller. Tracebacks, paths and engine messages stay in the log,
which does not contain document text.
"""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.vision.engine import LanguageUnavailable, OcrEngineError
from app.vision.pipeline import ExtractionFailed
from app.vision.validation import UploadRejected

logger = logging.getLogger("ocr.errors")

# Codes the caller can branch on. The message is deliberately generic; the
# detail a clerk needs is in the response body of a successful call.
MESSAGES: dict[str, str] = {
    "missing_api_key": "An API key is required.",
    "invalid_api_key": "The API key was not recognised.",
    "rate_limited": "Too many requests; retry later.",
    "service_misconfigured": "The service is not configured for requests.",
    "empty_file": "The uploaded file is empty.",
    "file_too_large": "The file exceeds the size limit.",
    "unsupported_type": "The file type is not supported.",
    "pdf_unreadable": "The PDF could not be opened.",
    "pdf_encrypted": "Password-protected PDFs are not accepted.",
    "pdf_empty": "The PDF has no pages.",
    "pdf_active_content": "PDFs containing scripts are not accepted.",
    "image_unreadable": "The image could not be decoded.",
    "image_empty": "The image has no pixels.",
    "image_too_large": "The image exceeds the pixel limit.",
    "too_many_pages": "The document exceeds the page limit.",
    "language_unavailable": "A requested language is not installed.",
    "ocr_failed": "Text recognition failed.",
    "timeout": "Processing exceeded the time limit.",
    "validation_error": "The request was not valid.",
    "not_found": "The requested item does not exist.",
    "artifact_disabled": "Artifact download is disabled on this deployment.",
    "internal_error": "An unexpected error occurred.",
}


def _request_id(request: Request) -> str:
    existing = getattr(request.state, "request_id", None)
    if existing:
        return existing
    return uuid.uuid4().hex


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "request_id": _request_id(request),
            "error": code,
            "message": message or MESSAGES.get(code, "The request could not be completed."),
        },
        headers=headers,
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(UploadRejected)
    async def _upload_rejected(request: Request, exc: UploadRejected):
        logger.info("upload rejected code=%s", exc.code)
        return error_response(request, 422, exc.code)

    @app.exception_handler(LanguageUnavailable)
    async def _language_unavailable(request: Request, exc: LanguageUnavailable):
        logger.info("language unavailable missing=%s", ",".join(exc.missing))
        return error_response(
            request,
            422,
            "language_unavailable",
            f"These languages are not installed on the server: {', '.join(exc.missing)}.",
        )

    @app.exception_handler(OcrEngineError)
    async def _engine_error(request: Request, exc: OcrEngineError):
        logger.error("engine error type=%s", exc.__class__.__name__)
        return error_response(request, 503, "ocr_failed")

    @app.exception_handler(ExtractionFailed)
    async def _extraction_failed(request: Request, exc: ExtractionFailed):
        logger.info("extraction failed code=%s", exc.code)
        return error_response(request, 422, exc.code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        # Report which fields were wrong without echoing submitted values, which
        # may contain document content.
        fields = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()) if part != "body")
            if location:
                fields.append(location)
        message = "The request was not valid."
        if fields:
            message = "Invalid field(s): " + ", ".join(sorted(set(fields))[:5])
        return error_response(request, 422, "validation_error", message)

    @app.exception_handler(HTTPException)
    async def _http_exception(request: Request, exc: HTTPException):
        code = exc.detail if isinstance(exc.detail, str) else "http_error"
        if code not in MESSAGES:
            code = "internal_error" if exc.status_code >= 500 else "validation_error"
        return error_response(request, exc.status_code, code, headers=exc.headers)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        logger.exception("unhandled error request_id=%s", _request_id(request))
        return error_response(request, 500, "internal_error")
