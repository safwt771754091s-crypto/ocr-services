# Progress — Arabic OCR

## Phase 2 — third-model comparison (2026-10-03)

**Scope.** Evaluate a third Arabic model against `best` and `fast` on the same
fixtures and settings, in separate processes. No change to the installed model,
the pipeline, the database or any migration.

### Environment

The sandbox had been reset: no tesseract, no models, no Arabic fonts. Rebuilt
with `apt-get update && apt-get install tesseract-ocr tesseract-ocr-ara
fonts-noto-core`. Engine is tesseract 5.5.0 / leptonica 1.84.1.

### Model chosen

`std`, the "standard" model from `github.com/tesseract-ocr/tessdata`
(`main/ara.traineddata`, 2 494 806 B, md5
`8418fff7fad2513d3b13ff020b710702`). Chosen because it is a different training
set from both models already measured, so it is an independent data point
rather than a resized copy. `best` and `fast` were re-fetched and their md5s
matched the Phase-1 records exactly, which confirms the source.

### Isolation

Each model lives in its own directory and is measured in its own process:

```bash
for m in best fast std; do
  APP_ENV=test TESSDATA_PREFIX=/tmp/tessmodels/$m \
    .venv/bin/python tools/compare_models.py $m > /tmp/run_$m.json
done
```

`TESSDATA_PREFIX` is read once per process, so measuring two models in one
process reports the first model twice.

### Results — fixture CER

| Fixture | `best` | `fast` | `std` |
| --- | --- | --- | --- |
| `heading` | **0.000** | 0.134 | 0.072 |
| `body` | 0.018 | **0.000** | 0.018 |
| `numbers` | **0.000** | **0.000** | **0.000** |
| `mixed` | **0.000** | **0.000** | **0.000** |
| `diacritics_plain` | **0.000** | **0.000** | **0.000** |
| `parties` | 0.101 | **0.000** | **0.000** |
| `rotated` | **0.141** | 0.406 | 0.422 |
| `diacritics` | 0.182 | **0.000** | 0.045 |
| `noisy` | **0.195** | 0.244 | **0.195** |
| `case_numbers` | **0.241** | 0.301 | 0.253 |
| **sum** | **0.878** | 1.085 | 1.005 |

### Results — isolated Arabic features

| Feature | `best` | `fast` | `std` |
| --- | --- | --- | --- |
| article | 0.000 | 0.000 | 0.000 |
| hamza | 0.049 | 0.098 | 0.049 |
| joined forms | 0.000 | 0.000 | 0.000 |
| diacritics | 0.182 | 0.136 | **0.045** |
| Arabic-Indic digits | 0.900 | 1.000 | 0.900 |
| Western digits | 0.000 | 0.000 | 0.000 |
| RTL mixed | 0.000 | 0.000 | 0.000 |

### What this establishes

- The article loss belongs to `best` alone. `fast` and `std` are different
  training sets and both keep it, so it is a property of `best`'s weights, not
  of the engine, the script or the pipeline.
- `std` is a control, not a candidate: it wins no fixture outright, is worst on
  `rotated`, and is mid-pack on the total.
- Arabic-Indic digits fail on all three models. The `ara` family has no output
  symbol for `٢٣٤٥٦٧٨٩`. No tuning fixes this.
- Hamza forms and joined forms are read by all three. Neither is the defect.

### Measurement bug found and fixed during Phase 2

The first version of the feature probe rendered a line on a 1600x120 canvas and
read it with PSM 7. That canvas is far wider than the text, and layout analysis
dropped the line entirely, producing empty reads on all three models — which
looked like a model failure and was not one. A single very short line such as
`أحمد قائد` also reads empty on PSM 6 and 7 regardless of canvas, which is a
real short-line behaviour and not a probe bug.

The probe now renders through `fixtures.render`, the same path the fixture
benchmark uses, so a probe cannot measure its own canvas. Any future probe must
do the same.

### Verification

| Model | Suite |
| --- | --- |
| `best` | 48 passed |
| `fast` | 47 passed, 1 skipped |
| `std` | 47 passed, 1 skipped |

The skip is the test asserting the (ال) defect exists; `fast` and `std` do not
have it. `tests/test_model_comparison.py` adds six assertions that hold on all
three models, so the suite does not pin the installed model.

### Security

`.env` is untracked, `.gitignore` covers it, `.env.example` holds empty values.
No secret is present in any tracked file. **The password is still in git
history** (`4d2e05c`). It targets `127.0.0.1:5432/ocrdb`, so it is not a
reachable host, but it must still be rotated. Not done here: rotation is a
database change.

### Not done, by instruction

- No change to the installed model or the default `TESSDATA_PREFIX`.
- No pipeline change.
- No migration, no database change.
- No push, no PR.

---

## Stage 3 — hybrid Arabic OCR experiment (2026-10-03)

Branch `experiment/hybrid-arabic-ocr-stage3`, cut from `feat/judicial-arabic-ocr`
at `9131c66`. **Nothing in `app/` changed**; the installed model and the default
`TESSDATA_PREFIX` are untouched.

### What was built

| Path | Role |
| --- | --- |
| `experiments/hybrid_ocr/model_runner.py` | one model per child process, `TESSDATA_PREFIX` applied and asserted |
| `experiments/hybrid_ocr/compare.py` | word diff, the review gate, text splicing |
| `tools/evaluate_hybrid_ocr.py` | four-way measurement, `--support-mode`, `--json` |
| `tests/test_hybrid_ocr.py` | 31 safety tests, no engine required |
| `docs/hybrid-arabic-ocr-stage3.md` | full report |

### Results (10 fixtures, CER normalised)

| Path | sum CER | diacritics article recall | mean s/page |
| --- | --- | --- | --- |
| `best` | 0.878 | 0.333 | 0.93 |
| `fast` | 1.085 | 1.000 | 1.41 |
| `std` | 1.005 | 0.667 | 1.72 |
| `hybrid` | **0.878** | **1.000** | 2.34 |

Corrections applied 2, correct 2, **wrong 0**. Review items 13, pages sent to
review 5/10. `case_numbers` unchanged: CER 0.241, digit accuracy 0.5, date
accuracy 0.0. No sensitive category regressed.

### Findings that matter

1. **The article fix is real but invisible to CER.** `best` emits a stray `|`
   exactly where the alef is missing, so `|` to `ا` costs one edit either way.
   Restoring the article takes the line from 0.182 to 0.091 and deleting the
   noise takes it from 0.182 to 0.091; fixing only one leaves 0.182. A CER-only
   evaluation would call this path useless. Article recall is the measure that
   shows it.
2. **The first run produced a wrong correction**: `لحميرى` to `الحميرى` on a
   party line — a surname. `is_sensitive` tested digits and legal labels but not
   names. Fixed with party-label detection matched on stems, because `best`
   drops the article from the label itself (`المدعى` to `لمدعى`).
3. **The hybrid rewrote pages it did not correct.** Joining the token list back
   into a string deleted `best`'s stray glyphs and merged its line breaks, so
   the `noisy` fixture looked 0.024 better with zero corrections applied. Now
   `_splice()` substitutes only accepted words, and an untouched page returns
   character for character.
4. **The correction-accuracy metric was itself wrong.** It indexed the reference
   by the base reading's word index, but the base drops tokens, so the index
   pointed at the wrong word. It now checks whether the corrected word appears
   in the reference at all.
5. **`std` has its own ح/ج confusion** (`الرحيم` to `الرجيم`). Voting on the whole
   word refused a correct fix; voting on the article accepted it. Both modes are
   implemented and measured, not silently chosen.

### Verification

| Run | Result |
| --- | --- |
| `pytest tests/` default model | 78 passed, 1 skipped |
| `TESSDATA_PREFIX=best` | 79 passed |
| `TESSDATA_PREFIX=fast` | 78 passed, 1 skipped |
| `TESSDATA_PREFIX=std` | 78 passed, 1 skipped |
| `git status app/` | empty |
| wrong corrections, both support modes | 0 |

### Decision

**Not adopted.** It meets every safety criterion but does not reduce CER,
doubles the runtime, and its one success rests on a single fixture. The cheaper
route remains Stage 1's finding: install `fast`, which reaches article recall
1.000 at 0.000 CER with no second pass and no review queue.

### Still open

- `.env` with the database password is in pushed history (`4d2e05c`). Targets
  `127.0.0.1:5432/ocrdb` only, but it must be rotated. Not done here.
- Arabic-Indic digits are unreadable on all three models. The `ara` family has
  no output symbol for them; no OCR configuration fixes this.
- Nothing pushed. Every push returns 403 on git refs.

---

## Stage 3b — verification and fixes (2026-10-03)

Owner approved "fix everything". Everything below was found by re-checking the
Stage 3 work rather than by reading it, and each fix has a test that fails
without it.

### Defects found and fixed

| Where | Defect | Consequence |
| --- | --- | --- |
| `compare.has_article` | `الى` and `الا` counted as the article | inflated the recall measure the experiment exists to report |
| `compare.restores_article` | accepted `الى` → `الالى` | would emit a word no writer produces |
| `compare._PARTY_LABEL` | matched `اسم` inside `باسم` | `باسم الشعب` flagged as a name line; real names drowned in noise |
| `compare._PARTY_LABEL` | missed `لمدعى` | the label loses its article too, so the guard missed its own case |
| `evaluate_hybrid_ocr` | `parents[2]` | resolved to `/workspace`; worked only by accident under `-m` |
| `config.validate_runtime` | tested the raw `API_KEYS` string | **`API_KEYS='tenant:'` started production with no usable key** |
| `test_endpoints.sh` | carried the real API key | published it |
| `SETUP.md`, `update_tesseract_path.ps1` | shipped a working default | taught users to reuse it |
| `tools/scan_history_for_secrets.py` | new | scans every blob; separates live from history-only |

### The auth defect, stated plainly

`validate_runtime` refused production when `api_keys` was empty. `tenant:`
is not empty, parses to `{}`, so the check passed and `require_principal`
then fell through to its "unconfigured" branch. In production that branch
raises 503, so the failure is a denial of service rather than an open door —
but the process was accepting a configuration that cannot authenticate
anyone, and the operator would see a healthy start. Now checked on
`parsed_api_keys()`.

### Verification

| Run | Result |
| --- | --- |
| `pytest tests/` default | 124 passed, 1 skipped |
| `TESSDATA_PREFIX=best` | 125 passed |
| `TESSDATA_PREFIX=fast` | 124 passed, 1 skipped |
| `TESSDATA_PREFIX=std` | 124 passed, 1 skipped |
| `compileall app experiments tools tests` | clean |
| `scan_history_for_secrets.py` | 6 hits, **0 still in HEAD** |
| `git diff app/` | one file, 7 insertions |

Hybrid numbers are unchanged by the fixes: 2 corrections, 2 correct, 0 wrong,
total CER 0.878.

### Still open — owner action

- **Rotate the local database password and `API_KEY`.** Both are in pushed
  history (`4d2e05c`) of a **public** repository. Rewriting history does not
  un-publish a value that has already been fetched, so rotation is the only
  fix that works. The password is loopback-only, which limits the damage but
  does not remove it.
- Nothing pushed: the token has `admin` on the repo API but ref writes return
  `Resource not accessible by integration` (403). Verified, not assumed.

---

## Secret rotation performed (2026-10-03)

Owner approved removing the unused database entry and generating a real key.

### What changed in `.env` (local, untracked, mode 600)

| Before | After | Why |
| --- | --- | --- |
| `DATABASE_URL=...postgres:<pw>@127.0.0.1:5432/ocrdb` | removed | no code path opens a connection; the password was the only thing making rotation necessary |
| `API_KEY=dev-local-key` | `API_KEYS=court-a:<43-char token_urlsafe>` | the singular name was never read, and the old value is public in history |

A backup sits at `.env.backup.before_fix` (mode 600, matched by `.gitignore`
line 4). Delete it once you are satisfied.

### Proof the rotation took effect

The service was started and queried over HTTP. `/api/v1/ocr/capabilities`:

| Presented key | Status |
| --- | --- |
| none | 401 |
| a wrong key | 401 |
| `dev-local-key` (the published one) | **401** |
| the new key | **200** |

This is the check that matters: the leaked value is now refused by a running
process, not merely absent from a file.

### To send it from a client

```bash
KEY=$(grep '^API_KEYS=' .env | cut -d= -f2- | sed 's/^[^:]*://')
curl -H "x-api-key: $KEY" http://127.0.0.1:8000/api/v1/ocr/capabilities
```

The tenant (`court-a`) stays out of the header; it is derived from the key.

### Note for production

`.env` is for local work. In a deployment, export `APP_ENV=production` and
`API_KEYS` from the platform's secret store. The service refuses to start
without a usable key, so a missing secret fails loudly instead of silently
accepting everyone.
