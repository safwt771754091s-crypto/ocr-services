# Arabic OCR accuracy: what was measured and what it showed

Measurements taken with **tesseract 5.5.0** and leptonica 1.84.1, on two
Arabic models. Both are measured because they disagree on the reported defect,
and the disagreement turned out to be the finding.

## Models under test

| Item | `best` | `fast` |
| --- | --- | --- |
| tessdata directory | `/tmp/tessbest` | `/usr/share/tesseract-ocr/5/tessdata` |
| `ara.traineddata` size | 15 MB | 1.4 MB |
| `ara.traineddata` md5 | `a9e85b5a4bbf46c4b2307365c1ff1ad4` | `5de9e65d1ee8fa9a4fd644cee2a7cbf9` |
| Reported version | `4.00.00alpha:ara:synth20170629` | `4.00.00alpha:ara:synth20170629` |
| Tesseract | 5.5.0 | 5.5.0 |
| Languages | `ara`, `eng`, `osd` | `ara`, `eng`, `osd` |

The version string is identical on both files, so it cannot be used to tell them
apart. The md5 and the file size can. `best` is downloaded from
`github.com/tesseract-ocr/tessdata_best`; `fast` is the Debian package
`tesseract-ocr-ara`.

`TESSDATA_PREFIX` selects the model and is read once per process, so the two
models must be measured in separate processes:

```bash
APP_ENV=test TESSDATA_PREFIX=/tmp/tessbest \
    .venv/bin/python -m tools.benchmark --tessdata /tmp/tessbest
APP_ENV=test TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata \
    .venv/bin/python -m tools.benchmark
```

Measuring both in one process silently reports the first model twice.

`TESSDATA_PREFIX` must point at that directory for every measurement. The
`TESSERACT_CMD` setting in the environment points at a file that does not
exist, so the binary is resolved from `PATH`; this is harmless but misleading
and is worth removing.

## Host prerequisites

Two host packages decide the numbers, and neither is a Python dependency, so a
fresh container silently produces different results:

```bash
sudo apt-get install -y tesseract-ocr tesseract-ocr-ara fonts-noto-core
```

| Package | Why it changes the measurement |
| --- | --- |
| `tesseract-ocr` + `tesseract-ocr-ara` | without them every pass fails with `tesseract binary not found` |
| `fonts-noto-core` | provides `NotoNaskhArabic-Regular.ttf`, the font the fixtures are drawn with |

The font is not cosmetic. When `fonts-noto-core` was missing, `find_arabic_font`
fell back to DejaVu Sans and the same code produced completely different
numbers with no code change:

| Fixture | Noto Naskh Arabic | DejaVu Sans fallback |
| --- | --- | --- |
| `diacritics` | 0.182 | 0.500 |
| `parties` | 0.101 | 0.000 (wrong text, coincidentally closer) |
| `diacritics_plain` | 0.000 | 0.000 |
| `body` | 0.018 | 0.000 |

`tests/test_fixture_fonts.py` now fails when the intended font is absent, so a
fallback can no longer pass unnoticed.

## Current results

Every fixture, both models, measured in separate processes:

| Fixture | `best` CER | `fast` CER | Lower error |
| --- | --- | --- | --- |
| `heading` | 0.000 | 0.134 | best |
| `body` | 0.018 | 0.000 | fast |
| `numbers` | 0.000 | 0.000 | same |
| `mixed` | 0.000 | 0.000 | same |
| `diacritics_plain` | 0.000 | 0.000 | same |
| `parties` | 0.101 | 0.000 | fast |
| `rotated` | 0.141 | 0.406 | best |
| `diacritics` | 0.182 | 0.000 | fast |
| `noisy` | 0.195 | 0.244 | best |
| `case_numbers` | 0.241 | 0.301 | best |
| **sum** | **0.878** | **1.085** | `best` overall |

`best` wins on the sum, but it loses outright on the fixture this investigation
is about: `diacritics`. It also loses `parties` and `body` to `fast`. Neither
model is uniformly better, which is the reason the reported defect could not be
found while only `best` was measured.

Fixtures are generated from known text by `tests/fixtures.py`, so the expected
characters are exact. No real case document is used.

## The (ال) defect

Reported symptom: a diacritized word loses its definite article, `الله` →
`لله` and `الرحمن` → `لرحمن`.

This reproduces, and the cause is narrower than it first looked. The article is
lost by the **`best` model**. The `fast` model reads the same image correctly:

| Model | Output on the `diacritics` fixture | CER |
| --- | --- | --- |
| `best` | `بسم الله \| لرحمن I لرحيم` | 0.182 |
| `fast` | `بسم الله الرحمن الرحيم` | 0.000 |

Both are the same file version, the same engine and the same pipeline; only
`TESSDATA_PREFIX` differs. So the earlier conclusion, that this is an
unavoidable limitation of the engine, was wrong: it was a limitation of one
model, and the model can be changed.

### What each model does at each type size

The line was rendered at eight sizes and read raw, with a one-pixel stroke
thickening, and with a two-pixel thickening. A size counts only when both
`الرحمن` and `الرحيم` come back with the article.

| Model | raw | thicken ×1 | thicken ×2 |
| --- | --- | --- | --- |
| `best` | none | 32, 36 | 32, 36 |
| `fast` | none | 32, 36, 40 | 56 |

Two things follow:

1. **Neither model keeps the article on the raw reading, at any size.** The
   loss is not a threshold effect that a larger or smaller point size fixes.
2. **Thickening recovers it, and `fast` recovers it on more sizes.** At the
   40-point size the `diacritics` fixture uses, `fast` recovers the article
   while `best` does not. That is exactly the difference in the table above.

The pipeline already thickens as a recovery path when the first pass leaves
most of the page unread, which is why the HTTP endpoint returns the correct
text on `fast`: it takes the thickened pass, and that pass keeps the article.

### Why the article is not restored by a rule

A rule that re-attaches `ال` to a word beginning with `ل` would also corrupt
genuine words such as `لحظة`, `لكن` and `لسان`. The pipeline must not emit
characters the model did not read. Thickening is preferred because it changes
what the engine sees, not what the text says. `tests/test_al_recovery_mechanism.py`
pins both halves: that thickening restores the article, and that it does not
invent one on a word that has none.

### What this means for the model choice

`best` has the lower total error (0.878 against 1.085) and wins on `heading`,
`rotated`, `noisy` and `case_numbers`. `fast` wins on `diacritics`, `parties`
and `body`, and ties on three fixtures. The defect that was reported is on the
`fast` side of that split.

Changing the installed model is a deployment decision with a measurable
trade-off in both directions, so it is **not** made here. The measurement is
recorded so the decision can be made on numbers rather than on the assumption
that `best` is always better.

### Recognition is sensitive to type size

Measured on the `best` model. The same line was rendered at six sizes and read
with the same engine, language set and PSM:

```
وحيث إن المدعي طلب إلزام المدعى عليه بسداد مبلغ وقدره 500000 ريال
```

| Size (pt) | `مبلغ` read correctly |
| --- | --- |
| 28 | yes |
| 30 | **no** (`glia`) |
| 32 | yes |
| 34 | yes |
| 36 | yes |
| 40 | yes |

The failure is confined to one size and is reproducible. It explains the
`body` fixture result: `body` is rendered at 30 points, and it is the only
fixture that loses that word. Every other fixture is clean.

Upscaling by 1.5× fixes the 30-point line, but it is **not** a safe global
setting. Measured across all fixtures:

| Fixture | 1.0× | 1.5× | 2.0× |
| --- | --- | --- | --- |
| body | 0.018 | 0.000 | 0.000 |
| parties | 0.101 | 0.000 | 0.000 |
| mixed | 0.000 | 0.082 | 0.082 |
| noisy | 0.195 | 0.293 | 0.512 |
| diacritics | 0.182 | 0.273 | 1.000 |
| **sum** | **0.878** | 1.053 | 2.184 |

Upscaling helps two fixtures and harms three, so it is left off. It cannot be
selected automatically either: the pass score picks 1.5× for `noisy`, where
1.5× is worse. Making it adaptive needs a better pass-selection signal than the
current score, which is a separate change.

**Consequence for reporting:** an accuracy figure is only meaningful together
with the type size it was measured at and the model it was measured on. A single
fixture cannot stand in for a size sweep, and one model cannot stand in for
another.

## What did get fixed

The investigation found two real pipeline defects that were being mistaken for
the (ال) problem.

### A line dropped by layout analysis is now recovered

At PSM 6 the page-level pass silently loses short lines. On the `mixed` fixture
it dropped `رقم القضية` entirely. The pipeline now compares the page's ink
against the words it read, and re-reads any band with no word in it as a single
line (PSM 7 and 8). A recovered line is kept only above a confidence of 0.5,
because on a noisy scan genuine lines read at 0.94-0.95 while specks read at
0.27-0.40. A warning is attached so the caller knows a line was recovered rather
than read in place.

### A bilingual page is no longer read column by column

`mixed` alternates an Arabic line on the right with an English line on the left.
That leaves a vertical gutter that looked like a two-column layout, so the page
was read as two columns: both Arabic lines first, then both English lines. The
words were all correct but in the wrong order. A column split is now only taken
when each column holds at least three lines, which keeps genuine two-column
bodies and rejects a bilingual header.

Result: `mixed` went from CER 0.301 to **0.000**.

### Preprocessing is not the cause

`prepare()` returns a byte-identical image for these fixtures: the raw and
prepared arrays have the same shape and the same number of unique pixel values.
So no preprocessing step is altering these pages, and tuning it cannot be the
fix.

### A word carrying a direction mark no longer fails to match itself

Tesseract wraps some words in U+200F (right-to-left mark). `layout._clean_word`
strips these from the displayed text, so the visible output was correct. The
search form was not stripped, though, so the same word produced two different
search forms and never matched:

```
normalize_for_search("مبلغ")        -> 'مبلغ'
normalize_for_search("مبلغ\u200f")  -> 'مبلغ\u200f'   # before the fix
```

`normalize_for_search` now removes U+200E, U+200F, U+061C and the embedding
controls U+202A-U+202E and U+2066-U+2069 itself, rather than relying on having
been called after the layout cleaner. Regression test:
`tests/test_raw_vs_pipeline.py::test_a_bidi_mark_does_not_change_the_search_form`,
which fails if the stripping is removed.

## Arabic-Indic digits: the model cannot emit them

`case_numbers` and `noisy` fail almost entirely on the digits `١٢٣٤ / ٢٠٢٥`,
which come out as `1٠2 ][ ٠١0` and `We [] ٠١70`.

This is not a tuning problem. Dumping the model's character set shows:

```
$ combine_tessdata -u /tmp/tessbest/ara.traineddata /tmp/ara_dump
$ # lstm-unicharset, 86 entries
Arabic-Indic digits present: ٠ ١        (2 of 10)
Latin digits present:        0-9        (10 of 10)
```

The `ara` model in `tessdata_best` (synth20170629) contains only `٠` and `١`.
It has **no output symbol at all** for `٢٣٤٥٦٧٨٩`, so no PSM, no preprocessing
and no confidence setting can produce them. This was confirmed over 248
configurations (6 sizes × 6 variants × 3 PSM × 3 configs) across four Arabic
fonts: zero exact matches, best CER 0.727.

Because Latin digits are fully present, the viable fix is a deliberate,
documented normalisation step that maps Arabic-Indic digits to Latin digits for
search and indexing, or a model trained with the full digit set. The first is a
product decision about how numbers should be stored and displayed; it is not
implemented here.

## Reproducing the investigation

The probes below were run from `/tmp` during the investigation and are not
checked in; the conclusions they produced are pinned by tests instead, so the
evidence survives without them.

| Command | Purpose |
| --- | --- |
| `python -m tools.benchmark --tessdata /tmp/tessbest` | CER/WER/digits/order/confidence per fixture |
| `tools/compare_models.py best` / `fast` | the two-model table above, one process per model |
| `tools/probe_al_matrix.py best` / `fast` | model x thickening x size, for the (ال) defect |
| `pytest tests/test_arabic_diacritics.py -v` | diacritized vs undiacritized, side by side |
| `pytest tests/test_raw_vs_pipeline.py -v` | raw engine output against pipeline output, and the size sweep |
| `pytest tests/test_arabic_digit_coverage.py -v` | asserts `٢` is absent from the model's character set |
| `pytest tests/test_fixture_fonts.py -v` | the fixtures are drawn with the intended font |
