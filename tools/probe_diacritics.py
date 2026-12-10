"""The reported defect (ال dropped in diacritized text), swept over type size.

Run once per tessdata directory, in separate processes, because the engine
caches the resolved tessdata for the life of the process:

    APP_ENV=test TESSDATA_PREFIX=/tmp/tessbest python tools/probe_diacritics.py best
    APP_ENV=test TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata \
        python tools/probe_diacritics.py fast
"""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw, ImageFont

from app.vision import engine
from tests import fixtures

DIACRITIZED = "بِسْمِ اللَّهِ الرَّحْمَنِ الرَّحِيمِ"
PLAIN = "بسم الله الرحمن الرحيم"


def read(text: str, size: int, psm: int = 6) -> str:
    image = Image.new("L", (1400, 140), 255)
    ImageDraw.Draw(image).text(
        (1360, 80),
        text,
        font=ImageFont.truetype(str(fixtures.find_arabic_font()), size),
        fill=0,
        anchor="rm",
        direction="rtl",
    )
    tsv = engine.image_to_tsv(
        image, engine.normalise_languages("ara+eng"), psm, 1
    )
    return " ".join(
        row["text"]
        for row in csv.DictReader(io.StringIO(tsv), delimiter="\t")
        if row["text"].strip()
    )


def main(label: str) -> None:
    info = engine.engine_info()
    print(f"model={label} tessdata={engine._tessdata_dir()} available={info.available}")
    for kind, text in (("diacritized", DIACRITIZED), ("plain", PLAIN)):
        hits = []
        for size in (24, 28, 30, 32, 36, 40, 48, 56):
            for psm in (6, 7):
                out = read(text, size, psm)
                if "الرحمن" in out and "الرحيم" in out:
                    hits.append((size, psm, out))
        print(f"\n{kind}: {len(hits)}/16 settings read both words correctly")
        for size, psm, out in hits:
            print(f"   size={size:2} psm={psm} {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "model")
