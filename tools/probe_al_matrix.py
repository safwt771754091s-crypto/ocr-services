"""Which combination preserves the definite article in diacritized text?

Sweeps model x preprocessing x type size, and counts how often the two words
that lose the article (الرحمن, الرحيم) come back with it.

Run once per tessdata directory, in separate processes:

    APP_ENV=test TESSDATA_PREFIX=/tmp/tessbest python tools/probe_al_matrix.py best
    APP_ENV=test TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata \
        python tools/probe_al_matrix.py fast
"""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw, ImageFont

from app.vision import engine, preprocess
from tests import fixtures

DIACRITIZED = "بِسْمِ اللَّهِ الرَّحْمَنِ الرَّحِيمِ"


def render(text: str, size: int) -> Image.Image:
    image = Image.new("RGB", (1400, 160), "white")
    ImageDraw.Draw(image).text(
        (1360, 90),
        text,
        font=ImageFont.truetype(str(fixtures.find_arabic_font()), size),
        fill="black",
        anchor="rm",
        direction="rtl",
    )
    return image


def read(image, psm: int = 6) -> str:
    tsv = engine.image_to_tsv(image, engine.normalise_languages("ara+eng"), psm, 1)
    return " ".join(
        row["text"]
        for row in csv.DictReader(io.StringIO(tsv), delimiter="\t")
        if row["text"].strip()
    )


def has_article(text: str) -> bool:
    """Both words must carry their article. A bare 'رحمن' is the defect."""
    return "الرحمن" in text and "الرحيم" in text


def main(label: str) -> None:
    print(f"model={label} tessdata={engine._tessdata_dir()}")
    for variant in ("raw", "thicken2", "thicken3"):
        ok = []
        for size in (24, 28, 30, 32, 36, 40, 48, 56):
            image = render(DIACRITIZED, size)
            if variant == "thicken2":
                image = preprocess.thicken(image, 2)
            elif variant == "thicken3":
                image = preprocess.thicken(image, 3)
            out = read(image)
            if has_article(out):
                ok.append(size)
        print(f"  {variant:10} article kept at sizes: {ok or 'none'} ({len(ok)}/8)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "model")
