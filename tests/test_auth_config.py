"""The service must refuse to start in production without a usable key.

These guard a real bypass: `validate_runtime` used to test the raw `API_KEYS`
string, so `API_KEYS="tenant:"` looked configured, parsed to an empty map, and
the service started in production with no credential that could authenticate.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings


def _starts(**overrides) -> bool:
    """True when a production configuration is accepted."""
    overrides.setdefault("allow_anonymous", False)
    settings = Settings(app_env="production", **overrides)
    try:
        settings.validate_runtime()
    except RuntimeError:
        return False
    return True


@pytest.mark.parametrize(
    "raw",
    [
        "",              # nothing at all
        ",",             # separators only
        "tenant:",       # a tenant with an empty secret: parses to nothing
        " : ",           # whitespace
        "a:,b:",         # every entry empty
    ],
)
def test_production_refuses_a_configuration_with_no_usable_key(raw):
    assert not _starts(api_keys=raw)


@pytest.mark.parametrize("raw", ["tenant:real-secret", "real-secret", "a:k1,b:k2"])
def test_production_accepts_a_configuration_with_a_real_key(raw):
    assert _starts(api_keys=raw)


def test_production_refuses_anonymous():
    assert not _starts(api_keys="tenant:real-secret", allow_anonymous=True)


def test_development_may_run_unconfigured():
    """The guard is a production guard; it must not block local work."""
    settings = Settings(app_env="development", allow_anonymous=True, api_keys="")
    settings.validate_runtime()


def test_documented_env_name_matches_the_field(tmp_path, monkeypatch):
    """Docs said API_KEY; the field is `api_keys`, so the value was ignored.

    pydantic-settings reads `API_KEYS`. A `.env` carrying `API_KEY=...` looked
    configured and authenticated nothing, the same trap as `tenant:`. The test
    uses its own .env so a developer's real key cannot change the outcome.
    """
    env = tmp_path / ".env"
    env.write_text("API_KEY=court-a:ignored-because-singular\n")

    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("API_KEYS", raising=False)
    assert Settings(_env_file=str(env)).parsed_api_keys() == {}

    env.write_text("API_KEYS=court-a:read-because-plural\n")
    assert Settings(_env_file=str(env)).parsed_api_keys() == {
        "read-because-plural": "court-a"
    }
