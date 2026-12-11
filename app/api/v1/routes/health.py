"""Health endpoints.

`/health` answers "the process is up" and is used by a container probe that
must not depend on the OCR engine. `/health/ready` answers "this instance can
actually recognise Arabic", which is the question that matters: a service that
reports healthy while `ara.traineddata` is missing sends every scanned filing
down a failure path.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.ocr import HealthResponse, ReadinessResponse
from app.vision import engine

router = APIRouter()

VERSION = "1.0.0"


@router.get("/health", response_model=HealthResponse, tags=["health"])
async def health():
    return HealthResponse(status="ok", service=get_settings().app_name, version=VERSION)


@router.get("/health/ready", response_model=ReadinessResponse, tags=["health"])
async def ready():
    settings = get_settings()
    info = engine.engine_info()

    wanted = [p for p in settings.default_languages.split("+") if p]
    languages_ok = info.available and all(lang in info.languages for lang in wanted)
    auth_ok = bool(settings.api_keys) or not settings.is_production

    checks = {
        "engine_installed": info.available,
        "languages_installed": languages_ok,
        "authentication_configured": auth_ok,
        "storage_writable": _storage_ok(settings),
    }
    details = {
        "engine_version": info.version or "unavailable",
        "languages": ", ".join(info.languages) or "none",
        "required_languages": ", ".join(wanted),
        "tessdata": info.tessdata_dir or "unknown",
    }
    if info.error:
        details["engine_error"] = info.error
    for note in info.notes:
        details.setdefault("notes", "")
        details["notes"] = (details["notes"] + " " + note).strip()

    return ReadinessResponse(
        status="ready" if all(checks.values()) else "degraded",
        checks=checks,
        details=details,
    )


def _storage_ok(settings) -> bool:
    if not settings.enable_artifact_download:
        # Nothing is written when artifact download is off, so there is nothing
        # that can be unwritable.
        return True
    import os
    from pathlib import Path

    root = Path(settings.artifact_dir)
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".write-probe"
        probe.write_bytes(b"")
        probe.unlink()
        return os.access(root, os.W_OK)
    except OSError:
        return False
