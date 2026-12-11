# Hybrid Arabic OCR — Stage 3 experiment

Status: **experimental, not adopted.** Nothing in `app/` imports it, the
installed model is unchanged, and no route exposes it. This document records
what was built, what it measured, and where it failed.

Branch: `experiment/hybrid-arabic-ocr-stage3`, cut from
`feat/judicial-arabic-ocr` with the Stage 1 and Stage 2 work intact.

## What the problem actually is

Stage 1 found that the reported defect — diacritized Arabic losing the definite
article `ال` — belongs to the `best` model alone. Stage 2 added `std` as an
independent control and confirmed that two different training sets keep the
article, so the loss is a property of `best`'s weights.

Stage 3 asks a narrower question: can a second model's reading be used to
restore the article **without ever touching anything else**? That constraint,
not the CER, is what shaped the design.

## Architecture

```
                        ┌──────────────────────────┐
  fixtures ────────────►│ model_runner (child proc)│──► best reading
                        │  TESSDATA_PREFIX=best    │
                        └──────────────────────────┘
                        ┌──────────────────────────┐
  same fixtures ───────►│ model_runner (child proc)│──► fast reading
                        │  TESSDATA_PREFIX=fast    │
                        └──────────────────────────┘
                        ┌──────────────────────────┐
  same fixtures ───────►│ model_runner (child proc)│──► std reading
                        │  TESSDATA_PREFIX=std     │
                        └──────────────────────────┘
                                   │
                     ┌─────────────┴──────────────┐
                     │ compare(base, fast, std)   │
                     │  gate: 4 conditions        │
                     └─────────────┬──────────────┘
                          applied  │  refused
                                   ▼
                    hybrid text = base text with
                    only the accepted words spliced
```

Files:

| Path | Role |
| --- | --- |
| `experiments/hybrid_ocr/model_runner.py` | runs one model per child process |
| `experiments/hybrid_ocr/compare.py` | word alignment, the review gate, text splicing |
| `tools/evaluate_hybrid_ocr.py` | the four-way measurement |
| `tests/test_hybrid_ocr.py` | safety tests |

### Why a child process per model

`TESSDATA_PREFIX` is read once per process and the engine caches its data
directory. Two models measured in one process both report the first model. This
is not theoretical: the first version of the runner passed the model path as an
argument but never applied it, so all three "models" silently measured the
installed one and produced identical readings. The runner now sets the variable
inside the child **and** asserts that the child reports the directory it was
asked for:

```python
if payload["tessdata"] != tessdata:
    raise RuntimeError(f"{model} read with {payload['tessdata']}, not {tessdata}")
```

That assertion is the difference between a measurement and a coincidence.

## The comparison mechanism

`compare()` aligns the base and candidate readings with a word-level diff, then
walks every substituted pair. A change is applied only if **all four** of these
hold:

1. **It is an article restoration.** The candidate must be the base word plus
   `ال`, or plus the alef alone. `best` loses either the whole article
   (`رحمن`) or just its alef, keeping the lam (`لرحمن`), so both forms are
   accepted. Nothing else qualifies: a substitution like `احمد` → `أحمد` is
   often a real improvement and is still refused, because the path does not get
   to choose which letter-level fixes to believe.
2. **The word is not sensitive.** Any token containing a digit in either script
   is refused, and so is any token on a line carrying a party label
   (`المدعي`, `المدعى عليه`, `الشاهد`, `وكيل`, …). A name is never corrected.
3. **The third model supports it at the same place.** The support reading is
   aligned against the candidate reading and must back the word. A word that
   happens to occur elsewhere on the page does not vote.
4. **The page is not restructured.** When the two readings differ in word count
   by more than the diff can pair, the unmatched words are simply not corrected;
   the base text is left as it was.

Anything that fails becomes a **review item** with the model it came from, the
word it would have replaced, and the reason it was refused.

### Text is spliced, never rebuilt

The first version joined the corrected token list back into a string. That
silently deleted the stray glyphs `best` emits (`|`, `I`, `[]`) and merged its
line breaks, so a page with **zero** corrections still came back different from
the base reading. The `noisy` fixture appeared to improve by 0.024 purely from
that rewrite. `_splice()` now walks the original text and substitutes only the
accepted words, so an untouched page is returned character for character:

```python
result.text = _splice(base_text, base_tokens, out) if result.applied else base_text
```

## Results

All ten fixtures, same images, same settings, same normalisation as Stages 1
and 2. `hybrid` uses the `article` support mode (see below).

| Fixture | `best` | `fast` | `std` | `hybrid` |
| --- | --- | --- | --- | --- |
| `heading` | **0.000** | 0.134 | 0.072 | **0.000** |
| `body` | 0.018 | **0.000** | 0.018 | 0.018 |
| `parties` | 0.101 | **0.000** | **0.000** | 0.101 |
| `rotated` | **0.141** | 0.406 | 0.422 | **0.141** |
| `diacritics` | 0.182 | **0.000** | 0.045 | 0.182 |
| `case_numbers` | **0.241** | 0.301 | 0.253 | **0.241** |
| `numbers` | **0.000** | **0.000** | **0.000** | **0.000** |
| `mixed` | **0.000** | **0.000** | **0.000** | **0.000** |
| `diacritics_plain` | **0.000** | **0.000** | **0.000** | **0.000** |
| `noisy` | **0.195** | 0.244 | **0.195** | **0.195** |
| **sum** | **0.878** | 1.085 | 1.005 | **0.878** |

Article recall — the measure the defect is actually about:

| Fixture | `best` | `fast` | `std` | `hybrid` |
| --- | --- | --- | --- | --- |
| `diacritics` | 0.333 | 1.000 | 0.667 | **1.000** |
| `parties` | 0.600 | 1.000 | 1.000 | 0.600 |
| `heading` | 1.000 | 0.909 | 0.909 | 1.000 |
| `rotated` | 1.000 | 0.667 | 0.667 | 1.000 |
| all others | 1.000 | 1.000 | 1.000 | 1.000 |

Sensitive-data accuracy, `case_numbers`:

| Measure | `best` | `hybrid` |
| --- | --- | --- |
| digit accuracy | 0.5 | 0.5 |
| date accuracy | 0.0 | 0.0 |

Corrections and review:

| Measure | Value |
| --- | --- |
| corrections applied | 2 |
| corrections correct | 2 |
| corrections wrong | 0 |
| review items raised | 13 |
| pages sent to review | 5 / 10 (50%) |

Timing, mean seconds per page:

| Path | Seconds |
| --- | --- |
| `best` | 0.93 |
| `fast` | 1.41 |
| `std` | 1.72 |
| `hybrid` | 2.34 |

## What this shows, honestly

**The targeted defect is fixed.** On `diacritics`, article recall goes from
0.333 to 1.000. Both missing articles are restored, both corrections are
correct, and the text around them is untouched.

**Total CER does not move.** 0.878 before, 0.878 after. This is not a bug and it
is worth understanding, because it is the single most misleading number here:

```
reference     بسم الله الرحمن الرحيم
best          بسم الله | لرحمن I لرحيم     CER 0.182
articles      بسم الله | الرحمن I الرحيم   CER 0.182   ← article restored
noise         بسم الله لرحمن لرحيم         CER 0.091   ← noise removed
both          بسم الله الرحمن الرحيم       CER 0.000
```

The stray `|` sits exactly where the missing alef was, so Levenshtein counts the
`|`→`ا` substitution as one edit either way. Restoring the article and deleting
the noise glyph are each worth about the same, and fixing only one leaves the
distance unchanged. A CER-only evaluation would report this path as useless. The
article-recall measure is what makes the improvement visible, and that is why
the directive asked for it separately.

**No sensitive category regressed.** `case_numbers` is unchanged at 0.241, digit
accuracy unchanged at 0.5, date accuracy unchanged at 0.0. Names are unchanged:
`parties` stays at 0.101 because the party line is blocked from correction, and
that is the intended behaviour rather than a miss.

**It costs 2.5× the time and half the pages go to review.** The path runs two
models per page instead of one, and it refuses to settle half the fixture set.

## The failure that mattered

The first complete run applied two corrections and one was **wrong**:
`لحميرى` → `الحميرى` on the `parties` line. That is a person's surname, and the
directive forbids correcting names automatically. The gate did not catch it
because `is_sensitive` only tested for digits and legal labels, not for names.

Two fixes followed. Party-label detection now blocks every word on a line
carrying `المدعي`, `المدعى عليه`, `الشاهد`, `وكيل` and similar. The label match
is on stems, not full words, because `best` drops the article from the label
itself (`المدعى` → `لمدعى`), and an exact match would have missed the very line
it was meant to protect.

The scoring was wrong too. Corrections were judged by looking up the word at the
change's index in the reference, but the base reading drops tokens, so an index
into the base does not address the same word in the reference. The check now
asks whether the corrected word appears in the reference at all.

## Support modes

The third model can be asked to back a correction in two ways, and the choice
changes the result:

| Mode | Rule | Corrections | Wrong | Review items | `diacritics` recall |
| --- | --- | --- | --- | --- | --- |
| `word` | support must read the same word | 1 | 0 | 14 | 0.667 |
| `article` | support must have an article there | 2 | 0 | 13 | 1.000 |

`word` is stricter and refuses the second correction because `std` reads
`الرحيم` as `الرجيم` — it has its own ح/ج confusion. `article` votes on the
thing being corrected rather than on letters the path is not changing. Both are
implemented and selectable; `article` is the default in this report because it
is the one that meets the objective, and the difference is recorded rather than
hidden.

## Limitations

- **One fixture.** The improvement rests on a single line of diacritized text.
  That is not enough to claim the path generalises.
- **CER cannot see the fix.** As shown above, the noise glyphs mask it. Any
  future evaluation must report article recall alongside CER.
- **Half the pages need a human.** The path raises 13 review items over 10
  pages. For a court document that may be acceptable; for throughput it is not.
- **Arabic-Indic digits remain unreadable on all three models.** The `ara`
  family has no output symbol for `٢٣٤٥٦٧٨٩`. No part of this path addresses
  that, and it is why `case_numbers` stays at 0.241.
- **The gate is conservative by design.** It refuses more than it accepts. That
  is the right trade for legal text, but it means the path cannot be sold as a
  general accuracy improvement.
- **No real documents were used.** All fixtures are generated by
  `tests/fixtures.py`. Nothing here has been tested on a de-identified judgment.

## Re-testing

```bash
# fetch the three models (md5 must match the table in
# docs/arabic-ocr-accuracy.md)
for m in best fast std; do mkdir -p /tmp/tessmodels/$m; done
B=https://raw.githubusercontent.com/tesseract-ocr
for f in ara eng osd; do
  curl -sSL -o /tmp/tessmodels/best/$f.traineddata $B/tessdata_best/main/$f.traineddata
  curl -sSL -o /tmp/tessmodels/fast/$f.traineddata $B/tessdata_fast/main/$f.traineddata
  curl -sSL -o /tmp/tessmodels/std/$f.traineddata  $B/tessdata/main/$f.traineddata
done

# the four-way comparison
.venv/bin/python -m tools.evaluate_hybrid_ocr                    # article mode
.venv/bin/python -m tools.evaluate_hybrid_ocr --support-mode word
.venv/bin/python -m tools.evaluate_hybrid_ocr --json             # full trace

# the safety tests, which need no engine
APP_ENV=test .venv/bin/python -m pytest tests/test_hybrid_ocr.py -v
```

## Decision

**Not adopted.** The experiment meets every safety criterion — no wrong
correction in the final configuration, no sensitive regression, every change
traceable — but it does not reduce CER, it doubles the cost per page, and its
one success rests on a single fixture. Adopting it would be a change justified
by a measurement that does not support it.

If the article loss is judged important enough to act on, the cheaper route is
still the one Stage 1 identified: install `fast` as the model. It reaches
article recall 1.000 on `diacritics` at 0.000 CER, with no second pass and no
review queue. The hybrid path is worth revisiting only if a broader set of real
de-identified documents shows the article loss is frequent enough to be worth
2.5× the runtime.
