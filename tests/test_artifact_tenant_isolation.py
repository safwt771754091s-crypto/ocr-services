from __future__ import annotations

import pytest

from app.core.config import Settings
from app.storage import artifacts


def test_artifact_is_bound_to_the_tenant(tmp_path, monkeypatch):
    settings = Settings(
        app_env="test",
        artifact_dir=str(tmp_path),
        artifact_ttl_seconds=900,
        enable_artifact_download=True,
    )
    monkeypatch.setattr(artifacts, "get_settings", lambda: settings)

    token = artifacts.store("request-1", "court-a", "pdf", b"case document")

    path, kind = artifacts.resolve(token, "court-a")
    assert kind == "pdf"
    assert path.read_bytes() == b"case document"

    with pytest.raises(artifacts.ArtifactNotFound):
        artifacts.resolve(token, "court-b")


@pytest.mark.parametrize("token", ["", "../etc/passwd", "not-a-token", "a" * 32])
def test_invalid_or_unknown_tokens_are_not_resolved(tmp_path, monkeypatch, token):
    settings = Settings(
        app_env="test",
        artifact_dir=str(tmp_path),
        enable_artifact_download=True,
    )
    monkeypatch.setattr(artifacts, "get_settings", lambda: settings)

    with pytest.raises(artifacts.ArtifactNotFound):
        artifacts.resolve(token, "court-a")


def test_artifacts_are_disabled_by_default():
    assert Settings(app_env="test").enable_artifact_download is False


def test_disabled_artifact_storage_refuses_writes(tmp_path, monkeypatch):
    settings = Settings(
        app_env="test",
        artifact_dir=str(tmp_path),
        enable_artifact_download=False,
    )
    monkeypatch.setattr(artifacts, "get_settings", lambda: settings)

    with pytest.raises(artifacts.ArtifactNotFound):
        artifacts.store("request-1", "court-a", "pdf", b"case document")
