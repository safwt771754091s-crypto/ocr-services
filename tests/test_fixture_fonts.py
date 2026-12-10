"""The fixtures are only meaningful if they are drawn with the right font.

A fixture rendered with a font that has poor Arabic coverage produces different
text, so every measurement taken against it is a measurement of the font
fallback rather than of the OCR pipeline. This happened for real: with
fonts-noto-core absent the fixtures silently fell back to DejaVu Sans, and the
same fixtures scored very differently (diacritics 0.500 instead of 0.182,
parties 0.000 instead of 0.101) with no code change at all.

These tests fail loudly instead of letting a fallback pass unnoticed.
"""

from __future__ import annotations

from pathlib import Path

from tests import fixtures


def test_an_arabic_font_is_installed():
    font = fixtures.find_arabic_font()
    assert font.is_file(), f"Arabic font missing: {font}"


def test_the_arabic_fixture_font_is_the_intended_one():
    """The first candidate must be present, not merely some Arabic-capable font.

    `find_arabic_font` falls back to any font fontconfig can match, which is the
    behaviour that hid the missing package. Naming the intended file turns that
    silent fallback into a failure with an actionable message.
    """
    intended = fixtures.FONT_CANDIDATES[0]
    assert str(fixtures.find_arabic_font()) == intended, (
        "the fixtures are being rendered with a fallback font; install "
        "fonts-noto-core so measurements are comparable with previous runs"
    )


def test_a_latin_font_is_installed():
    assert fixtures.find_latin_font().is_file()


def test_the_arabic_font_covers_the_letters_the_fixtures_use():
    """A font missing a letter renders a box, which no OCR can recover."""
    from PIL import ImageFont

    font = ImageFont.truetype(str(fixtures.find_arabic_font()), 40)
    required = set(fixtures.HEADING + fixtures.COURT + fixtures.DIACRITICS_PLAIN)
    required = {char for char in required if char.isalpha()}
    missing = []
    for char in required:
        mask = font.getmask(char)
        if mask.size[0] == 0:
            missing.append(char)
    assert not missing, f"font {font.path} has no glyph for: {''.join(missing)}"
