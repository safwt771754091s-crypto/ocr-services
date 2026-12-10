"""Which Arabic model is installed.

The two models behave differently on the reported defect, so a test that pins
one model's behaviour must say which model it applies to. The version string
inside the two files is identical, so identity is taken from the md5.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache

from app.vision import engine

KNOWN = {
    "a9e85b5a4bbf46c4b2307365c1ff1ad4": "best",
    "5de9e65d1ee8fa9a4fd644cee2a7cbf9": "fast",
}


@lru_cache(maxsize=1)
def active_model() -> str:
    """Return 'best', 'fast', or 'unknown' for the installed `ara` model."""
    path = engine._tessdata_dir() / "ara.traineddata"
    try:
        digest = hashlib.md5(path.read_bytes()).hexdigest()
    except OSError:
        return "unknown"
    return KNOWN.get(digest, "unknown")


def requires(model: str):
    """Skip unless the named model is the installed one."""
    import pytest

    return pytest.mark.skipif(
        active_model() != model,
        reason=(
            f"measured on the {model} model; installed model is "
            f"{active_model()!r}. See docs/arabic-ocr-accuracy.md"
        ),
    )
