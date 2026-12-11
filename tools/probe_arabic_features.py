"""Arabic script features, measured per model.

The fixture benchmark scores whole pages, which hides which script feature
failed. This probe isolates them: the article, the hamza forms, joined versus
isolated letter shapes, the vowel marks, and the two digit sets.

Each feature is a normal page rendered through `fixtures.render`, the same path
the fixture benchmark uses, then read through the same pipeline. Rendering the
probe differently from the benchmark is how a probe ends up measuring its own
canvas: a line on a canvas much wider than the text makes layout analysis drop
it, which reads as a model failure and is not one.

Run once per model, in a separate process, because the engine caches the
resolved tessdata directory for the life of the process:

    APP_ENV=test TESSDATA_PREFIX=/tmp/tessmodels/std \
        python tools/probe_arabic_features.py std
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.schemas.ocr import ProcessingOptions
from app.vision import engine, pipeline
from app.vision.validation import validate_upload
from tests import fixtures, metrics
from tests.fixtures import Fixture

FEATURES = {
    "article": "الله الرحمن الرحيم الجمهورية المحكمة الأولى",
    "hamza": "أحمد إبراهيم أسماء إسماعيل أمين مؤمن قائد",
    "joined_forms": "بيت ثوب جمل حرف سعد ضوء طين ظل عين",
    "diacritics": "بِسْمِ اللَّهِ الرَّحْمَنِ الرَّحِيمِ",
    "digits_arabic_indic": "١٢٣٤٥٦٧٨٩٠",
    "digits_western": "1234567890",
    "rtl_mixed": "رقم القضية 1234",
}


def _read(text: str) -> str:
    fixture = Fixture(name="probe", text=text, lines=[text], font_size=40)
    pages, _ = pipeline.process_upload(
        validate_upload(fixtures.render(fixture)),
        engine.normalise_languages("ara+eng"),
        ProcessingOptions(),
    )
    return pages[0].text.strip()


def _article_kept(text: str, expected: str) -> tuple[int, int]:
    """How many expected words carrying (ال) survived intact."""
    with_article = [w for w in expected.split() if w.startswith("ال")]
    return sum(1 for w in with_article if w in text), len(with_article)


def main(label: str) -> None:
    if not engine.engine_info().available:
        raise SystemExit("engine unavailable")

    results = {}
    for name, expected in FEATURES.items():
        text = _read(expected)
        accuracy = metrics.score(expected, text)
        entry = {
            "expected": expected,
            "read": text,
            "exact": text == expected,
            "cer": round(accuracy.cer_normalized, 4),
        }
        if name == "article":
            kept, total = _article_kept(text, expected)
            entry["article_kept"] = kept
            entry["article_total"] = total
        results[name] = entry

    print(
        json.dumps(
            {
                "label": label,
                "tessdata": str(engine._tessdata_dir()),
                "results": results,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "model")
