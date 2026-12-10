"""What the Arabic model can and cannot output.

The digit failures in the benchmark are not a pipeline defect: the model has no
output symbol for most Arabic-Indic digits. This test reads that fact from the
traineddata file itself, so it fails if the model is swapped for one that does
support them, which is exactly when the documented limitation should be
revisited.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.vision import engine

ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
LATIN = "0123456789"


def _unicharset() -> str:
    info = engine.engine_info()
    model = Path(info.tessdata_dir) / "ara.traineddata"
    if not model.is_file():
        pytest.skip("ara.traineddata not found")
    target = Path("/tmp") / f"unicharset_probe_{model.stat().st_mtime_ns}"
    subprocess.run(
        ["combine_tessdata", "-u", str(model), str(target)],
        capture_output=True,
        check=False,
    )
    charset = Path(f"{target}.lstm-unicharset")
    if not charset.is_file():
        pytest.skip("combine_tessdata cannot unpack this model")
    return charset.read_text(encoding="utf-8", errors="replace")


def test_the_model_cannot_output_most_arabic_indic_digits():
    """Documents the gap behind the digit_accuracy failures.

    `٢٣٤٥٦٧٨٩` have no entry in the character set, so no PSM, preprocessing or
    confidence setting can produce them. If this test starts failing, a model
    with the full digit set is in place and the limitation can be removed.
    """
    charset = _unicharset()
    present = [digit for digit in ARABIC_INDIC if digit in charset]
    assert present == ["٠", "١"], (
        "the Arabic model's digit coverage changed; revisit the documented "
        f"Arabic-Indic digit limitation (now covers {present})"
    )


def test_the_model_can_output_latin_digits():
    """Latin digits are fully covered, which is why a mapping step is viable."""
    charset = _unicharset()
    assert [digit for digit in LATIN if digit in charset] == list(LATIN)
