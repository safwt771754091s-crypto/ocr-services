"""Measure OCR accuracy on the synthetic fixtures.

Run this before and after any change to the pipeline, the engine settings or the
language data. It prints one row per fixture so a regression is visible as a
number, not as an opinion.

    python -m tools.benchmark
    python -m tools.benchmark --languages ara+eng --psm 6

Exit code is 1 when a fixture falls below the accuracy floor, so this can be a
CI gate rather than a report nobody reads.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import fixtures, metrics  # noqa: E402
from app.schemas.ocr import ProcessingOptions  # noqa: E402
from app.vision import engine, pipeline  # noqa: E402
from app.vision.validation import validate_upload  # noqa: E402

# A fixture below this CER is a defect, not a tuning preference.
CER_FLOOR = 0.15


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--languages", default="ara+eng")
    parser.add_argument("--psm", type=int, default=None)
    parser.add_argument("--fixtures", nargs="*", default=None)
    parser.add_argument("--tessdata", default=None, help="override TESSDATA_PREFIX")
    args = parser.parse_args()

    if args.tessdata:
        os.environ["TESSDATA_PREFIX"] = args.tessdata
        engine.reset_engine_cache()

    info = engine.engine_info()
    print(f"engine: {info.version or 'unavailable'}  tessdata: {info.tessdata_dir}")
    print(f"languages: {', '.join(info.languages) or 'none'}")
    for note in info.notes:
        print(f"note: {note}")
    if not info.available:
        print("engine unavailable; nothing to measure")
        return 1

    languages = engine.normalise_languages(args.languages)
    options = ProcessingOptions(psm=args.psm) if args.psm else ProcessingOptions()
    names = args.fixtures or list(fixtures.FIXTURES)

    header = f"{'fixture':14}{'CER':>8}{'WER':>8}{'digits':>8}{'order':>8}{'conf':>7}  warnings"
    print(header)
    print("-" * len(header))

    failures = []
    for name in names:
        fixture = fixtures.fixture(name)
        upload = validate_upload(fixtures.render(fixture))
        pages, _ = pipeline.process_upload(upload, languages, options)
        page = pages[0]
        score = metrics.score(fixture.text, page.text)
        order = metrics.reading_order_accuracy(
            fixture.lines, [line.text for line in page.lines]
        )
        digits = metrics.digit_accuracy(fixture.text, page.text)
        flag = ""
        if score.cer_normalized > CER_FLOOR:
            failures.append((name, score.cer_normalized))
            flag = " FAIL"
        print(
            f"{name:14}{score.cer_normalized:8.3f}{score.wer_normalized:8.3f}"
            f"{digits:8.2f}{order:8.2f}{page.mean_confidence:7.2f}  "
            f"{'; '.join(page.warnings)[:60]}{flag}"
        )

    print()
    if failures:
        print(f"{len(failures)} fixture(s) below the {CER_FLOOR:.0%} CER floor:")
        for name, cer in failures:
            print(f"  {name}: CER {cer:.3f}")
        return 1
    print(f"all fixtures within the {CER_FLOOR:.0%} CER floor")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
