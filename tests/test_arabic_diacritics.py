"""Diacritized versus undiacritized Arabic: the difference measured, not assumed.

The pair `diacritics` / `diacritics_plain` is the same sentence in the same font
at the same size, differing only in the vowel marks. Any difference in accuracy
between them is caused by the diacritics, because nothing else varies.

These tests need a real Tesseract and the Arabic model, so they are skipped when
the engine is unavailable rather than silently passing. They assert the defect
that exists today; when the model or a correction step fixes it, the failing
assertion is the signal to update the expectation, not a reason to delete it.
"""

from __future__ import annotations

import pytest

from app.schemas.ocr import ProcessingOptions
from app.vision import engine, pipeline
from app.vision.validation import validate_upload
from tests import fixtures, metrics
from tests.models import active_model, requires

pytestmark = pytest.mark.skipif(
    not engine.engine_info().available or "ara" not in engine.engine_info().languages,
    reason="needs tesseract with the Arabic model installed",
)


def _read(name: str) -> str:
    fixture = fixtures.fixture(name)
    pages, _ = pipeline.process_upload(
        validate_upload(fixtures.render(fixture)),
        engine.normalise_languages("ara+eng"),
        ProcessingOptions(),
    )
    return pages[0].text


def test_plain_arabic_is_read_exactly():
    """Without diacritics the same sentence is perfect, including the article."""
    text = _read("diacritics_plain")
    assert metrics.score(fixtures.DIACRITICS_PLAIN, text).cer_normalized == 0.0
    assert "الرحمن" in text
    assert "الرحيم" in text


@requires("best")
def test_diacritized_arabic_loses_the_article_on_the_best_model():
    """The reported defect, pinned on the model that has it.

    The engine reads the same word correctly without diacritics (previous test),
    so this is not an inability to read (ال) but an effect of the marks. The
    `fast` model does not have the defect, so this test is skipped there rather
    than failing: a defect that is absent is not a regression.
    """
    text = _read("diacritics")
    assert "الرحمن" not in text
    assert "لرحمن" in text


def test_diacritics_never_cost_less_than_plain_text():
    """The two fixtures are identical apart from the marks, so this is causal.

    Stated as `>=` rather than `>`: on the `best` model the marks cost accuracy,
    on the `fast` model they cost nothing. Neither model may read the marked
    sentence *better* than the unmarked one, which is the invariant that holds.
    """
    plain = metrics.score(fixtures.DIACRITICS_PLAIN, _read("diacritics_plain"))
    marked = metrics.score(fixtures.DIACRITICS, _read("diacritics"))
    assert plain.cer_normalized == 0.0
    assert marked.cer_normalized >= plain.cer_normalized
    if active_model() == "best":
        assert marked.cer_normalized > plain.cer_normalized


def test_undiacritized_arabic_keeps_the_article_across_headings():
    """A normal heading is read whole, so the defect is limited to marked text."""
    text = _read("heading")
    assert "الرحمن" in text
    assert "الرحيم" in text
