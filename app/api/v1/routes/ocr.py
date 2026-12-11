"""OCR endpoints.

Two generations of route exist. The v1 routes are the contract the judiciary
platform is written against. The legacy ``/api/parse`` route is kept for the
existing PowerShell scripts in this repository and returns the same body, so an
old client keeps working while it migrates.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.core.errors import error_response
from app.schemas.ocr import (
    Capabilities,
    JobStatus,
    ParseResponse,
    ProcessingOptions,
)
from app.security.auth import Principal, get_limiter, require_principal
from app.storage import artifacts
from app.vision import engine, normalize, pipeline
from app.vision.validation import UploadRejected, validate_upload

logger = logging.getLogger("ocr.routes")

router = APIRouter()


def _parse_options(raw: str | None) -> ProcessingOptions:
    if not raw:
        return ProcessingOptions()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UploadRejected("validation_error", "options is not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise UploadRejected("validation_error", "options must be a JSON object.")
    return ProcessingOptions(**payload)


async def _read_limited(file: UploadFile) -> bytes:
    """Read the upload while enforcing the size limit as bytes arrive.

    Reading first and checking afterwards lets a caller stream gigabytes into
    memory before being refused.
    """
    limit = get_settings().max_upload_mb * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise UploadRejected(
                "file_too_large", f"The file exceeds the {get_settings().max_upload_mb} MB limit."
            )
        chunks.append(chunk)
    return b"".join(chunks)


async def _run_pipeline(upload, languages, options):
    """Run the CPU-bound pipeline off the event loop, bounded by the timeout."""
    timeout = get_settings().request_timeout_seconds
    loop = asyncio.get_running_loop()
    try:
        return await asyncio.wait_for(
            loop.run_in_executor(None, pipeline.process_with_timing, upload, languages, options),
            timeout=timeout,
        )
    except asyncio.TimeoutError as exc:
        raise TimeoutError from exc


def _build_response(
    request: Request,
    principal: Principal,
    pages,
    warnings: list[str],
    elapsed_ms: int,
    languages: list[str],
    options: ProcessingOptions,
    upload,
) -> ParseResponse:
    request_id = getattr(request.state, "request_id", uuid.uuid4().hex)
    settings = get_settings()

    artifact_links: dict[str, str] = {}
    if (options.return_hocr or options.return_searchable_pdf) and settings.enable_artifact_download:
        try:
            rendered = pipeline.build_artifacts(upload, languages, options, pages)
            for name, payload in rendered.items():
                token = artifacts.store(request_id, principal.tenant_id, name, payload)
                artifact_links[name] = f"/api/v1/ocr/artifacts/{token}"
            artifacts.sweep()
        except Exception as exc:
            # An artifact is a convenience; failing to render one must not lose
            # the text that was already extracted.
            logger.warning("artifact generation failed type=%s", exc.__class__.__name__)
            warnings = warnings + ["artifact generation failed; the text is unaffected."]

    readable = [page for page in pages if page.text.strip()]
    if not readable:
        status = JobStatus.FAILED
    elif len(readable) < len(pages):
        status = JobStatus.PARTIAL
    else:
        status = JobStatus.DONE

    info = engine.engine_info()
    return ParseResponse(
        request_id=request_id,
        status=status,
        tenant_id=principal.tenant_id,
        page_count=len(pages),
        pages=pages,
        raw_text="\n\n".join(page.text for page in pages if page.text),
        languages=languages,
        engine=info.version or "tesseract",
        processing_ms=elapsed_ms,
        warnings=warnings + [w for page in pages for w in page.warnings],
        artifacts=artifact_links,
    )


async def _handle_parse(
    request: Request,
    file: UploadFile,
    languages: str | None,
    options_raw: str | None,
    principal: Principal,
    raw: bytes | None = None,
) -> ParseResponse:
    get_limiter().check(principal.tenant_id)

    if raw is None:
        raw = await _read_limited(file)
    upload = validate_upload(raw, file.filename)
    resolved = engine.normalise_languages(languages)
    options = _parse_options(options_raw)

    pages, warnings, elapsed_ms = await _run_pipeline(upload, resolved, options)
    return _build_response(
        request, principal, pages, warnings, elapsed_ms, resolved, options, upload
    )


@router.post("/ocr/parse", response_model=ParseResponse, tags=["ocr"])
async def parse(
    request: Request,
    file: UploadFile = File(..., description="PDF or image"),
    languages: str | None = Form(default=None, description="e.g. ara+eng"),
    options: str | None = Form(default=None, description="JSON ProcessingOptions"),
    principal: Principal = Depends(require_principal),
):
    """Extract text, layout and confidences from an image."""
    return await _handle_parse(request, file, languages, options, principal)


@router.post("/ocr/parse-pdf", response_model=ParseResponse, tags=["ocr"])
async def parse_pdf(
    request: Request,
    file: UploadFile = File(..., description="PDF"),
    languages: str | None = Form(default=None),
    options: str | None = Form(default=None),
    principal: Principal = Depends(require_principal),
):
    """Extract text per page, using the embedded layer where it is trustworthy."""
    raw = await _read_limited(file)
    if not raw.startswith(b"%PDF-"):
        raise UploadRejected("unsupported_type", "This endpoint accepts PDF files only.")
    return await _handle_parse(request, file, languages, options, principal, raw=raw)


@router.get("/ocr/capabilities", response_model=Capabilities, tags=["ocr"])
async def capabilities(principal: Principal = Depends(require_principal)):
    settings = get_settings()
    info = engine.engine_info()
    return Capabilities(
        engine="tesseract",
        version=info.version,
        languages=info.languages,
        default_languages=[p for p in settings.default_languages.split("+") if p],
        rtl_supported=True,
        max_upload_mb=settings.max_upload_mb,
        max_pages=settings.max_pages,
        max_image_pixels=settings.max_image_pixels,
        supported_types=["pdf", "png", "jpeg", "tiff", "bmp", "webp"],
        options=[
            "detect_orientation",
            "deskew",
            "denoise",
            "threshold",
            "tables",
            "return_hocr",
            "return_searchable_pdf",
            "psm",
            "dpi",
        ],
        normalization=normalize.NORMALIZATION_DOC,
        storage="ephemeral" if settings.enable_artifact_download else "none",
    )


@router.get("/ocr/artifacts/{token}", tags=["ocr"])
async def download_artifact(
    token: str,
    request: Request,
    principal: Principal = Depends(require_principal),
):
    """Download an artifact produced by a previous call.

    The token is unguessable and bound to one tenant's request. It is not a
    document id: there is no endpoint that lists artifacts, and no way to
    enumerate another caller's output.
    """
    try:
        path, kind = artifacts.resolve(token, principal.tenant_id)
    except artifacts.ArtifactNotFound:
        return error_response(
            request, 404, "not_found", "The artifact does not exist or has expired."
        )
    media = "application/pdf" if kind == "pdf" else "text/html"
    return FileResponse(path, media_type=media, filename=f"artifact.{kind}")


# --- legacy surface, kept for the existing PowerShell clients ---------------


@router.post("/parse", response_model=ParseResponse, include_in_schema=False)
async def legacy_parse(
    request: Request,
    file: UploadFile = File(...),
    languages: str | None = Form(default=None),
    options: str | None = Form(default=None),
    principal: Principal = Depends(require_principal),
):
    return await _handle_parse(request, file, languages, options, principal)
