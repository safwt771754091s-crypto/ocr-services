"""Raw Tesseract output against what the pipeline returns, and the size effect.

The directive asks for the raw engine output to be compared with the pipeline
output, so that a pipeline defect can be told apart from an engine limitation.
Both are measured here on the same rendered page.

A second finding is pinned: recognition is sensitive to type size. The same
Arabic line is perfect at 28, 32, 34, 36 and 40 points and loses one word at 30
points. This is why an accuracy figure is only meaningful together with the size
it was measured at, and why a single fixture cannot stand in for a font size
sweep.
"""

from __future__ import annotations

import pytest

from app.schemas.ocr import ProcessingOptions
from app.vision import engine, pipeline
from app.vision.validation import validate_upload
from tests import fixtures
from tests import metrics
from tests.models import active_model

pytestmark = pytest.mark.skipif(
    not engine.engine_info().available or "ara" not in engine.engine_info().languages,
    reason="needs tesseract with the Arabic model installed",
)

BODY_LINE = (
    "وحيث إن المدعي طلب إلزام المدعى عليه بسداد مبلغ وقدره 500000 ريال"
)


def _pipeline_text(name: str) -> str:
    fixture = fixtures.fixture(name)
    pages, _ = pipeline.process_upload(
        validate_upload(fixtures.render(fixture)),
        engine.normalise_languages("ara+eng"),
        ProcessingOptions(),
    )
    return pages[0].text


def _raw_text(data: bytes, psm: int = 6) -> str:
    """The page read by the engine alone, with no layout or recovery logic."""
    import io

    from PIL import Image

    image = Image.open(io.BytesIO(data)).convert("RGB")
    import csv

    tsv = engine.image_to_tsv(
        image, engine.normalise_languages("ara+eng"), psm, 1
    )
    words = [
        row["text"] for row in csv.DictReader(io.StringIO(tsv), delimiter="\t")
        if row["text"].strip()
    ]
    return " ".join(words)


def test_the_pipeline_does_not_lose_text_the_engine_returned():
    """Every word the raw pass read must survive into the pipeline output.

    Layout analysis and line recovery are allowed to reorder and to add, but a
    word silently disappearing between the engine and the response is a defect.
    Both sides are normalised first, so a word carrying a bidi mark compares
    equal to the same word without one.
    """
    fixture = fixtures.fixture("body")
    raw = metrics.normalize_for_search(_raw_text(fixtures.render(fixture)))
    produced = metrics.normalize_for_search(_pipeline_text("body"))
    missing = [word for word in raw.split() if word not in produced]
    assert not missing, f"words dropped by the pipeline: {missing}"


def test_a_bidi_mark_does_not_change_the_search_form():
    """Regression: a word with U+200F must match the same word without it.

    Tesseract wraps words in direction marks. `layout._clean_word` strips them
    from the displayed text, but the search form is also applied to text from
    other sources, so it must strip them itself. Before this was fixed,
    "مبلغ\\u200f" and "مبلغ" produced different search forms and never matched.
    """
    from app.vision import normalize

    plain = normalize.normalize_for_search("مبلغ")
    marked = normalize.normalize_for_search("مبلغ\u200f")
    assert plain == marked == "مبلغ"
    for control in ("\u200e", "\u200f", "\u061c", "\u202b", "\u2067"):
        assert normalize.normalize_for_search(f"كلمة{control}") == "كلمه"


def test_the_engine_and_the_pipeline_agree_on_an_undiacritized_page():
    """The pipeline must not do worse than the engine alone on clean text.

    Not an exact-equality check: the pipeline is allowed to add lines the page
    pass dropped. It is a check that the pipeline adds no new errors, measured
    as CER against the known text.
    """
    fixture = fixtures.fixture("diacritics_plain")
    raw = _raw_text(fixtures.render(fixture))
    produced = _pipeline_text("diacritics_plain")
    raw_cer = metrics.score(fixture.text, raw).cer_normalized
    pipeline_cer = metrics.score(fixture.text, produced).cer_normalized
    assert pipeline_cer <= raw_cer


def test_recognition_depends_on_type_size():
    """The same line is not equally readable at every size.

    Pinned so that a future change to fixtures or to the engine is noticed: the
    sizes below are the ones measured, and the failure at 30 points is a real
    property of the model, not a rendering mistake.
    """
    from PIL import Image, ImageDraw, ImageFont

    languages = engine.normalise_languages("ara+eng")
    results = {}
    for size in (28, 30, 32, 34, 36, 40):
        image = Image.new("RGB", (1400, 120), "white")
        ImageDraw.Draw(image).text(
            (1360, 70),
            BODY_LINE,
            font=ImageFont.truetype(str(fixtures.find_arabic_font()), size),
            fill="black",
            anchor="rm",
            direction="rtl",
        )
        import csv
        import io

        tsv = engine.image_to_tsv(image, languages, 6, 1)
        words = [
            row["text"] for row in csv.DictReader(io.StringIO(tsv), delimiter="\t")
            if row["text"].strip()
        ]
        results[size] = " ".join(words)

    assert "مبلغ" in results[28]
    assert "مبلغ" in results[32]
    assert "مبلغ" in results[36]
    # The 30-point failure was measured on the `best` model. The `fast` model
    # reads the same line correctly at every size, so the assertion is scoped to
    # the model it describes instead of failing when the defect is absent.
    if active_model() == "best":
        assert "مبلغ" not in results[30]
