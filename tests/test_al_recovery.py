"""Tests for the (ال) investigation: band detection, line recovery, reading order.

The failure these guard against is a page that silently loses a line. The
dangerous fix is one that invents text to cover the loss, so the tests pin both
directions: a dropped line is recovered, and noise is never turned into a line.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

from app.vision import layout, pipeline


def _page(bars: list[tuple[int, int, int]], height: int = 400, width: int = 400) -> Image.Image:
    """White page with a black bar per (top, bottom, thickness_inclusive)."""
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    for top, bottom, _ in bars:
        draw.rectangle([20, top, width - 20, bottom], fill=0)
    return image


def test_one_pixel_specks_are_not_text_lines():
    """A scan has dark specks on almost every row; none of them is a line."""
    image = _page([(100, 130, 0), (200, 230, 0)])
    for row in (5, 55, 160, 260, 300, 350):
        ImageDraw.Draw(image).point([(30, row)], fill=0)
    bands = pipeline._text_bands(image)
    assert len(bands) == 2
    assert all(bottom - top > 20 for top, bottom in bands)


def test_bands_follow_the_glyph_height_not_a_fixed_gap():
    """A line broken by its own diacritics stays one band; a line gap splits."""
    image = _page([(100, 120, 0), (123, 140, 0), (200, 235, 0)])
    bands = pipeline._text_bands(image)
    assert len(bands) == 2


def test_no_bands_for_a_blank_page():
    assert pipeline._text_bands(Image.new("L", (200, 200), 255)) == []


def test_unread_rows_counts_only_rows_without_a_word():
    image = _page([(50, 90, 0), (200, 240, 0)])
    covered = layout.build_layout(
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t20\t55\t300\t30\t90\tكلمة\n",
        1,
        image.width,
        image.height,
        True,
    )
    assert pipeline._unread_rows(image, covered) == 0.5


def test_a_dropped_line_is_not_inserted_ahead_of_the_page():
    """Recovery must not reorder a page that was already in reading order."""
    existing = layout.build_layout(
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t40\t10\t200\t30\t90\tfirst\n"
        "5\t1\t1\t1\t2\t2\t40\t200\t200\t30\t90\tthird\n",
        1,
        400,
        400,
        True,
    ).lines
    recovered = [
        existing[0].model_copy(update={"text": "second", "bbox": existing[0].bbox.model_copy(update={"y": 105})})
    ]
    merged = pipeline._insert_by_row(existing, recovered)
    assert [line.text for line in merged] == ["first", "second", "third"]


def test_a_bilingual_page_is_not_split_into_columns():
    """Arabic on the right, English on the left, alternating, is one column."""
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t1000\t50\t300\t30\t90\tمحكمة\n"
        "5\t1\t1\t1\t2\t2\t40\t100\t300\t30\t90\tCourt\n"
        "5\t1\t1\t1\t3\t3\t1000\t150\t300\t30\t90\tرقم\n"
        "5\t1\t1\t1\t4\t4\t40\t200\t300\t30\t90\tCase\n"
    )
    page = layout.build_layout(tsv, 1, 1400, 400, True)
    assert [line.text for line in page.lines] == ["محكمة", "Court", "رقم", "Case"]


def test_an_interleaved_page_with_several_lines_per_side_still_splits():
    """The split is kept for a real two-column body, dropped for a short header.

    Words at the same height are merged into one line by _group_lines, so the
    only pages that reach column detection are interleaved: a line on one side,
    then a line on the other, further down.
    """
    words = []
    for index in range(4):
        words.append(
            layout._RawWord(
                text=f"r{index}", left=40, top=50 + index * 140, width=200, height=30,
                conf=90, block=1, par=1, line=index,
            )
        )
        words.append(
            layout._RawWord(
                text=f"l{index}", left=1000, top=120 + index * 140, width=200, height=30,
                conf=90, block=1, par=1, line=index,
            )
        )
    columns = layout._detect_columns(layout._group_lines(words), 1400)
    assert len(columns) == 2
    assert all(len(column) == 4 for column in columns)


def test_a_short_interleaved_header_stays_one_column():
    """Two lines a side is a bilingual header, not a two-column page."""
    words = []
    for index in range(2):
        words.append(
            layout._RawWord(
                text=f"r{index}", left=40, top=50 + index * 140, width=200, height=30,
                conf=90, block=1, par=1, line=index,
            )
        )
        words.append(
            layout._RawWord(
                text=f"l{index}", left=1000, top=120 + index * 140, width=200, height=30,
                conf=90, block=1, par=1, line=index,
            )
        )
    columns = layout._detect_columns(layout._group_lines(words), 1400)
    assert len(columns) == 1
