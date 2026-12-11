"""Tenant-isolated ephemeral artifact storage.

Artifacts are optional derivatives (hOCR/searchable PDF), never source uploads.
They are disabled by default. When explicitly enabled, each opaque token is
bound to the tenant that requested it and expires after a short TTL.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import time
import uuid
from pathlib import Path

from app.core.config import get_settings

logger = logging.getLogger("ocr.storage")

_SAFE_ID = re.compile(r"^[0-9a-f]{32}$")
_ALLOWED_KINDS = {"hocr", "pdf"}


class ArtifactNotFound(Exception):
    pass


def _root() -> Path:
    root = Path(get_settings().artifact_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _tenant_fingerprint(tenant_id: str) -> str:
    return hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()


def store(request_id: str, tenant_id: str, name: str, payload: bytes) -> str:
    """Write an optional artifact and return a tenant-bound opaque token."""
    settings = get_settings()
    if not settings.enable_artifact_download:
        raise ArtifactNotFound("artifact download disabled")

    kind = (name or "").lower().lstrip(".")
    if kind not in _ALLOWED_KINDS:
        raise ArtifactNotFound("unsupported artifact type")

    token = uuid.uuid4().hex
    tenant = _tenant_fingerprint(tenant_id)
    path = _root() / f"{token}.{tenant}.{kind}"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(payload)
    return token


def resolve(token: str, tenant_id: str) -> tuple[Path, str]:
    """Resolve only an artifact created for the authenticated tenant."""
    if not _SAFE_ID.fullmatch(token or ""):
        raise ArtifactNotFound("bad token")

    expected_tenant = _tenant_fingerprint(tenant_id)
    root = _root()
    for candidate in root.glob(f"{token}.*"):
        parts = candidate.name.split(".")
        if len(parts) != 3 or parts[0] != token or parts[2] not in _ALLOWED_KINDS:
            continue
        if not hmac.compare_digest(parts[1], expected_tenant):
            continue
        resolved = candidate.resolve()
        if resolved.parent != root or not resolved.is_file():
            raise ArtifactNotFound("outside root")
        if _expired(resolved):
            resolved.unlink(missing_ok=True)
            raise ArtifactNotFound("expired")
        return resolved, parts[2]
    raise ArtifactNotFound("missing")


def _expired(path: Path) -> bool:
    ttl = get_settings().artifact_ttl_seconds
    try:
        return (time.time() - path.stat().st_mtime) > ttl
    except OSError:
        return True


def sweep() -> int:
    """Delete expired artifacts. Called on startup and after each write."""
    root = _root()
    removed = 0
    for path in root.iterdir():
        if path.is_file() and _expired(path):
            try:
                path.unlink()
                removed += 1
            except OSError:
                logger.warning("artifact sweep failed")
    return removed
