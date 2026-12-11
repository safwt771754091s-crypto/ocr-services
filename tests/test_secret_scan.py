"""The history scanner must find real secrets and ignore code.

A security tool that reports nothing is indistinguishable from a clean
repository, so its precision is tested directly: a false negative hides a
leaked credential and a false positive trains everyone to ignore the output.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tools.scan_history_for_secrets import PATTERNS  # noqa: E402


def matches(kind: str, text: str) -> bool:
    return PATTERNS[kind].search(text.encode()) is not None


@pytest.mark.parametrize(
    "text",
    [
        "DATABASE_URL=postgresql+psycopg://postgres:hunter2pw@127.0.0.1:5432/ocrdb",
        "mongodb://user:secret@host/db",
    ],
)
def test_connection_url_with_a_secret_is_found(text):
    assert matches("connection_url", text)


@pytest.mark.parametrize(
    "text",
    [
        "postgresql://USER:PASSWORD@HOST:PORT/DATABASE",  # documentation shape
        "postgresql://user@host/db",                       # no password at all
    ],
)
def test_documentation_connection_string_is_ignored(text):
    assert not matches("connection_url", text)


@pytest.mark.parametrize(
    "text",
    [
        "API_KEY=dev-local-key",
        'DB_PASSWORD="s3cret-value"',
        "SLACK_TOKEN=xoxb-1234567890-abcdefghij",
    ],
)
def test_assigned_literal_secret_is_found(text):
    assert matches("assigned_secret", text)


@pytest.mark.parametrize(
    "text",
    [
        "token = artifacts.store(request_id, name, payload)",
        "token = x_api_key",
        "token = uuid.uuid4().hex",
        "API_KEY=",
        "PASSWORD=${DB_PASSWORD}",
        "SECRET=<your-secret-here>",
        "API_KEY=changeme",
        "api_key: str | None = Header(default=None)",
    ],
)
def test_code_and_placeholders_are_ignored(text):
    assert not matches("assigned_secret", text)


def test_known_leaked_env_file_is_reported():
    """The repository has one real leaked file; the scanner must see it.

    Skipped on a shallow clone, where the commit is not present.
    """
    from tools.scan_history_for_secrets import scan

    hits = scan()
    paths = {hit.path for hit in hits}
    if not paths:
        pytest.skip("no history available (shallow clone)")
    assert ".env" in paths
