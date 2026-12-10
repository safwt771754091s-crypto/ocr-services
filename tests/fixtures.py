"""Synthetic Arabic documents with known ground truth.

Every fixture is generated here, from text this file defines, so the exact
characters a correct extraction must return are known. No real case document is
used anywhere.

The font is a system Arabic font. If none is installed the fixture cannot be
rendered and the test that needs it fails loudly rather than skipping: a skipped
Arabic test is indistinguishable from a passing one in a CI summary.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoNaskhArabic-Regular.otf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

# Noto Naskh Arabic renders Latin letters as Arabic-Indic digits, so a Latin
# line drawn with it is unrecognisable. Latin text in a fixture must use a font
# whose Latin glyphs are Latin.
LATIN_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]


def find_latin_font() -> Path:
    for candidate in LATIN_FONT_CANDIDATES:
        path = Path(candidate)
        if path.is_file():
            return path
    raise RuntimeError("No Latin font found. Install fonts-dejavu-core.")


def find_arabic_font() -> Path:
    for candidate in FONT_CANDIDATES:
        path = Path(candidate)
        if path.is_file():
            return path
    # Fall back to any font fontconfig knows that covers Arabic.
    import subprocess

    result = subprocess.run(
        ["fc-match", "-f", "%{file}", "Noto Naskh Arabic:lang=ar"],
        capture_output=True,
        text=True,
        check=False,
    )
    found = result.stdout.strip()
    if found and Path(found).is_file():
        return Path(found)
    raise RuntimeError(
        "No Arabic-capable font found. Install fonts-noto-core (or "
        "fonts-noto-arabic) before running the Arabic OCR tests."
    )


@dataclass(frozen=True)
class Fixture:
    name: str
    text: str
    lines: list[str]
    font_size: int = 32
    width: int = 1400
    height: int = 1000
    rtl: bool = True
    rotate: int = 0
    noise: float = 0.0
    margin: int = 40
    # Lines drawn with the Latin font instead of the Arabic one. Used for a
    # bilingual page where one line is entirely Latin.
    latin_lines: tuple[int, ...] = ()


# Court headings and a ruling body. The wording mirrors the structure of a
# Yemeni judgment without reproducing one.
HEADING = "بسم الله الرحمن الرحيم"
COURT = "الجمهورية اليمنية"
COURT2 = "المحكمة الابتدائية بأمانة العاصمة"
CIRCUIT = "الدائرة المدنية الأولى"
CASE_NO = "رقم القضية: ١٢٣٤ / ٢٠٢٥"
DATE_HIJRI = "التاريخ الهجري: ١٤٤٦/٠٩/١٥ هـ"
DATE_GREG = "التاريخ الميلادي: 2025/03/14 م"

PARTIES = "المدعي: أحمد بن محمد الحميري\nالمدعى عليه: شركة النور للتجارة المحدودة"

BODY = (
    "بعد الاطلاع على الأوراق والاستماع إلى أقوال الطرفين\n"
    "وحيث إن المدعي طلب إلزام المدعى عليه بسداد مبلغ وقدره 500000 ريال\n"
    "وحيث إن المحكمة وجدت أن الدفع ثابت بالمستندات المقدمة\n"
    "لذلك حكمت المحكمة بإلزام المدعى عليه بالسداد والمصاريف"
)

NUMBERS = "المبلغ: 1250000 ريال\nالرسوم: 25000 ريال\nالعدد: 3 نسخ"

MIXED_ARABIC = "محكمة أمانة العاصمة"
MIXED_LATIN = "Court of First Instance"
MIXED_ARABIC2 = "رقم القضية"
MIXED_LATIN2 = "Case No. 1234/2025"

DIACRITICS = "بِسْمِ اللَّهِ الرَّحْمَنِ الرَّحِيمِ"
# The same sentence with the vowel marks removed. Comparing the two isolates the
# cost of the diacritics: same words, same font, same size.
DIACRITICS_PLAIN = "بسم الله الرحمن الرحيم"

TABLE_ROWS = [
    ("البند", "المبلغ", "التاريخ"),
    ("رسوم الدعوى", "25000", "2025/01/10"),
    ("أتعاب المحاماة", "150000", "2025/02/11"),
    ("المجموع", "175000", "2025/03/12"),
]


def _draw_line(draw, text: str, y: int, font, rtl: bool, width: int, margin: int) -> None:
    if rtl:
        # Anchor to the right edge: an Arabic page starts at the right.
        draw.text((width - margin, y), text, font=font, fill=0, anchor="ra", direction="rtl")
    else:
        draw.text((margin, y), text, font=font, fill=0, anchor="la", direction="ltr")


def _add_scan_noise(image, amount: float):
    """Degrade the page the way a cheap scanner and a JPEG do.

    Salt-and-pepper specks plus a light blur plus JPEG compression. Uniform
    Gaussian noise at a comparable strength does not resemble a scan: it shifts
    every pixel including the interior of a stroke, which no real sensor does.
    """
    import io as _io

    import numpy as np
    from PIL import Image, ImageFilter

    array = np.array(image).astype(np.int16)
    rng = np.random.default_rng(1234)

    # Specks: a small fraction of pixels driven to black or white.
    specks = rng.random(array.shape) < (amount * 0.02)
    array[specks] = np.where(rng.random(specks.sum()) < 0.6, 0, 255)

    # Sensor noise, mild.
    array = np.clip(array + rng.normal(0, amount * 12, array.shape), 0, 255).astype(np.uint8)
    noisy = Image.fromarray(array).filter(ImageFilter.GaussianBlur(radius=0.6))

    # JPEG artefacts at a low quality, then back to a lossless container.
    buffer = _io.BytesIO()
    noisy.convert("L").save(buffer, format="JPEG", quality=max(20, int(70 - amount * 120)))
    buffer.seek(0)
    return Image.open(buffer).convert("L")


def render(fixture: Fixture) -> bytes:
    """Render `fixture` to PNG bytes."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("L", (fixture.width, fixture.height), 255)
    draw = ImageDraw.Draw(image)
    arabic_font = ImageFont.truetype(str(find_arabic_font()), fixture.font_size)
    latin_font = ImageFont.truetype(str(find_latin_font()), fixture.font_size)

    y = fixture.margin
    line_height = int(fixture.font_size * 1.7)
    for index, line in enumerate(fixture.lines):
        if index in fixture.latin_lines:
            draw.text(
                (fixture.margin, y),
                line,
                font=latin_font,
                fill=0,
                anchor="la",
                direction="ltr",
            )
        else:
            _draw_line(draw, line, y, arabic_font, fixture.rtl, fixture.width, fixture.margin)
        y += line_height

    if fixture.rotate:
        image = image.rotate(fixture.rotate, expand=True, fillcolor=255)

    if fixture.noise > 0:
        image = _add_scan_noise(image, fixture.noise)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", dpi=(300, 300))
    return buffer.getvalue()


def render_pdf(fixture: Fixture) -> bytes:
    """Render `fixture` as a one-page scanned PDF (an image, no text layer)."""
    import pymupdf

    png = render(fixture)
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)  # A4 at 72dpi
    page.insert_image(page.rect, stream=png)
    payload = document.tobytes()
    document.close()
    return payload


def text_pdf(lines: list[str]) -> bytes:
    """A PDF with a real, selectable text layer."""
    import pymupdf

    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=12)
        y += 20
    payload = document.tobytes()
    document.close()
    return payload


# --- named fixtures --------------------------------------------------------

FIXTURES: dict[str, Fixture] = {
    "heading": Fixture(
        name="heading",
        text="\n".join([HEADING, COURT, COURT2, CIRCUIT]),
        lines=[HEADING, COURT, COURT2, CIRCUIT],
        font_size=36,
    ),
    "case_numbers": Fixture(
        name="case_numbers",
        text="\n".join([CASE_NO, DATE_HIJRI, DATE_GREG]),
        lines=[CASE_NO, DATE_HIJRI, DATE_GREG],
        font_size=34,
    ),
    "parties": Fixture(
        name="parties",
        text=PARTIES,
        lines=PARTIES.split("\n"),
        font_size=32,
    ),
    "body": Fixture(
        name="body",
        text=BODY,
        lines=BODY.split("\n"),
        font_size=30,
        height=900,
    ),
    "numbers": Fixture(
        name="numbers",
        text=NUMBERS,
        lines=NUMBERS.split("\n"),
        font_size=34,
        height=700,
    ),
    "mixed": Fixture(
        name="mixed",
        text="\n".join([MIXED_ARABIC, MIXED_LATIN, MIXED_ARABIC2, MIXED_LATIN2]),
        lines=[MIXED_ARABIC, MIXED_LATIN, MIXED_ARABIC2, MIXED_LATIN2],
        font_size=34,
        height=600,
        latin_lines=(1, 3),
    ),
    "diacritics": Fixture(
        name="diacritics",
        text=DIACRITICS,
        lines=[DIACRITICS],
        font_size=40,
        height=500,
    ),
    "diacritics_plain": Fixture(
        name="diacritics_plain",
        text=DIACRITICS_PLAIN,
        lines=[DIACRITICS_PLAIN],
        font_size=40,
        height=500,
    ),
    "rotated": Fixture(
        name="rotated",
        text="\n".join([COURT, CIRCUIT, CASE_NO]),
        lines=[COURT, CIRCUIT, CASE_NO],
        font_size=34,
        rotate=4,
        height=800,
    ),
    "noisy": Fixture(
        name="noisy",
        text="\n".join([COURT, CASE_NO]),
        lines=[COURT, CASE_NO],
        font_size=34,
        noise=0.18,
        height=700,
    ),
}


def fixture(name: str) -> Fixture:
    return FIXTURES[name]
