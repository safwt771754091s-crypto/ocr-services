"""Ephemeral artifact storage.

Artifacts exist only because a caller asked for a searchable PDF or hOCR. They
are written under a random name derived from the request id, inside a directory
the process owns, and swept on expiry. Nothing else is ever written to disk, and
the original upload never is.

A filename from a request is never used to build a path, so traversal is not
possible: the only variable part of the path is a UUID the server generated.
"""

from __future__ import annotations

import logging
import os
import re
import time
import uuid
from pathlib import Path

from app.core.config import get_settings

logger = logging.getLogger("ocr.storage")

_SAFE_ID = re.compile(r"^[0-9a-f]{32}$")


class ArtifactNotFound(Exception):
    pass


def _root() -> Path:
    root = Path(get_settings().artifact_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def store(request_id: str, name: str, payload: bytes) -> str:
    """Write `payload` and return the opaque token the caller downloads with."""
    settings = get_settings()
    if not settings.enable_artifact_download:
        raise ArtifactNotFound("artifact download disabled")

    token = uuid.uuid4().hex
    path = _root() / f"{token}.{name}"
    # Owner-only: an artifact may contain a whole case document.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(payload)
    return token


def resolve(token: str) -> tuple[Path, str]:
    """Map a token back to a file. Rejects anything that is not a plain token."""
    if not _SAFE_ID.match(token or ""):
        raise ArtifactNotFound("bad token")

    root = _root()
    for candidate in root.glob(f"{token}.*"):
        resolved = candidate.resolve()
        if resolved.parent != root:
            # Defensive: a symlink placed in the directory must not escape it.
            raise ArtifactNotFound("outside root")
        if _expired(resolved):
            resolved.unlink(missing_ok=True)
            raise ArtifactNotFound("expired")
        return resolved, resolved.suffix.lstrip(".")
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
