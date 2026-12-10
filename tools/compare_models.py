"""Measure every fixture under one tessdata directory.

Run once per model, in separate processes, because the engine caches the
resolved tessdata directory and the binary for the life of the process.

    APP_ENV=test TESSDATA_PREFIX=/tmp/tessbest python tools/compare_models.py best
    APP_ENV=test TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata \
        python tools/compare_models.py fast
"""

from __future__ import annotations

import json
import sys

import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))

from app.schemas.ocr import ProcessingOptions
from app.vision import engine, pipeline
from app.vision.validation import validate_upload
from tests import fixtures, metrics


def main(label: str) -> None:
    info = engine.engine_info()
    if not info.available:
        raise SystemExit(f"engine unavailable: {info.error}")

    languages = engine.normalise_languages("ara+eng")
    results = {}
    for name in fixtures.FIXTURES:
        fixture = fixtures.fixture(name)
        pages, _ = pipeline.process_upload(
            validate_upload(fixtures.render(fixture)), languages, ProcessingOptions()
        )
        accuracy = metrics.score(fixture.text, pages[0].text)
        results[name] = {
            "cer": round(accuracy.cer_normalized, 4),
            "wer": round(accuracy.wer_normalized, 4),
            "text": pages[0].text,
        }

    print(
        json.dumps(
            {
                "label": label,
                "tessdata": str(engine._tessdata_dir()),
                "languages": info.languages,
                "results": results,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "model")
