"""Tests for the two measurements the pipeline uses to judge its own output.

These run on synthetic images and TSV, not on Tesseract, so they pin the
arithmetic that decides whether a page is re-read.
"""

from __future__ import annotations

import pytest
from PIL import Image, ImageDraw

from app.vision import layout, pipeline


def _page_with_lines(rows: list[tuple[int, int]]) -> Image.Image:
    """White page with a black bar at each (top, bottom) row range."""
    image = Image.new("L", (400, 400), 255)
    draw = ImageDraw.Draw(image)
    for top, bottom in rows:
        draw.rectangle([20, top, 380, bottom], fill=0)
    return image


def _tsv(words: list[tuple[str, int, int, int, int, int]]) -> str:
    """TSV with one word per row: (text, left, top, width, height, conf)."""
    header = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\t"
        "left\ttop\twidth\theight\tconf\ttext"
    )
    rows = [
        f"5\t1\t1\t1\t1\t{i}\t{left}\t{top}\t{width}\t{height}\t{conf}\t{text}"
        for i, (text, left, top, width, height, conf) in enumerate(words, start=1)
    ]
    return "\n".join([header, *rows]) + "\n"


def _layout(tsv: str, image: Image.Image):
    return layout.build_layout(tsv, 1, image.width, image.height, True)


def test_unread_rows_is_zero_when_every_line_has_a_word():
    image = _page_with_lines([(50, 80), (150, 180)])
    tsv = _tsv(
        [
            ("المدعي", 20, 50, 100, 30, 90),
            ("المدعى", 20, 150, 100, 30, 90),
        ]
    )
    assert pipeline._unread_rows(image, _layout(tsv, image)) == 0.0


def test_unread_rows_reports_a_dropped_line():
    """A line with ink but no word is what a dropped line looks like."""
    image = _page_with_lines([(50, 80), (150, 180)])
    tsv = _tsv([("المدعي", 20, 50, 100, 30, 90)])
    assert pipeline._unread_rows(image, _layout(tsv, image)) == pytest.approx(0.5)


def test_unread_rows_splits_one_line_at_its_diacritics():
    """Arabic breaks into bands at the dots and descenders; it is still one line."""
    image = Image.new("L", (400, 400), 255)
    draw = ImageDraw.Draw(image)
    # Three thin bands, each a few pixels apart, as a dot, a body and a tail.
    draw.rectangle([20, 50, 380, 52], fill=0)
    draw.rectangle([20, 56, 380, 78], fill=0)
    draw.rectangle([20, 82, 380, 84], fill=0)
    tsv = _tsv([("بسم", 20, 50, 100, 34, 90)])
    assert pipeline._unread_rows(image, _layout(tsv, image)) == 0.0


def test_unread_rows_ignores_a_page_with_no_ink():
    image = Image.new("L", (400, 400), 255)
    assert pipeline._unread_rows(image, _layout(_tsv([]), image)) == 0.0


def test_ink_coverage_is_bounded_and_rises_with_agreement():
    """Coverage measures ink under a word box, so it is a fraction, not a count."""
    image = _page_with_lines([(50, 80)])
    aligned = _tsv([("كلمة", 20, 50, 360, 30, 90)])
    missing = _tsv([])
    assert pipeline._ink_coverage(image, _layout(missing, image)) == 0.0
    assert pipeline._ink_coverage(image, _layout(aligned, image)) > 0.5


def test_a_pass_with_more_confident_text_wins():
    """The objective is letters read, weighted by confidence."""
    strong = pipeline._Pass(unread=0.5, coverage=0.2, score=40.0, layout=None, image=None, psm=6)
    weak = pipeline._Pass(unread=0.0, coverage=0.9, score=20.0, layout=None, image=None, psm=4)
    assert strong.beats(weak)
    assert not weak.beats(strong)


def test_a_marginally_better_pass_does_not_replace_the_current_one():
    """Equal readings must not swap on noise, or output changes run to run."""
    current = pipeline._Pass(unread=0.0, coverage=0.4, score=40.0, layout=None, image=None, psm=6)
    barely = pipeline._Pass(
        unread=0.0,
        coverage=0.4,
        score=40.0 * (1 + pipeline.SCORE_MARGIN / 2),
        layout=None,
        image=None,
        psm=4,
    )
    assert not barely.beats(current)


def test_direction_marks_are_removed_from_words():
    """Tesseract wraps words in U+200E/U+200F; they must not reach the text."""
    image = _page_with_lines([(50, 80)])
    tsv = _tsv([("Court\u200f", 20, 50, 100, 30, 90), ("\u200e1234", 130, 50, 80, 30, 90)])
    page = _layout(tsv, image)
    assert page.text == "Court 1234"
    assert "\u200f" not in page.text and "\u200e" not in page.text
