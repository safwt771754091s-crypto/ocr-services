# Session handoff — Arabic OCR (ال) investigation

Branch: `feat/judicial-arabic-ocr`, four commits ahead of `origin/main`:

- `5012557` Fix Arabic OCR accuracy measurement and the (ال) diagnosis
- `1c0380b` Promote the type-size section out of the (ال) section
- `b511253` Add session handoff for the (ال) investigation
- Phase 2 (three-model comparison) is uncommitted at the time of writing

**Not pushed.** Every push path returns 403: the `GITHUB_TOKEN` is an
integration token with `pull`/`push` on the repo metadata but no write access
to git refs (`Resource not accessible by integration` on
`POST /git/refs`, `Permission ... denied` on `git push`). A bundle of the
branch is at `/tmp/ocr-services-feat.bundle`.

To publish, with a token that can write:

```bash
cd /workspace/ocr-services
git push origin feat/judicial-arabic-ocr
# or, from the bundle:
git fetch /tmp/ocr-services-feat.bundle feat/judicial-arabic-ocr
```

## What changed and why

The reported defect (diacritized text drops `ال`) reproduces, but the recorded
cause was wrong. It is not an engine limitation. The article is lost by the
`best` Arabic model only; `fast` reads the same image correctly at CER 0.000,
same engine, same pipeline, same reported version string. Only
`TESSDATA_PREFIX` differs.

Neither model keeps the article on a raw reading at any of eight sizes. A
one-pixel thickening recovers it on both, on more sizes with `fast`. That is the
pipeline's existing recovery path.

Model totals across ten fixtures: `best` 0.878, `fast` 1.085, `std` 1.005.
`best` wins overall and loses the fixture under investigation, so the model
choice is left to the owner with the numbers recorded.

Phase 2 added a third model, `std` (`github.com/tesseract-ocr/tessdata`, md5
`8418fff7fad2513d3b13ff020b710702`). It wins no fixture outright but is never
the worst except on `rotated`, and it keeps the article while misreading one
letter. Two independent models keeping the article is what proves the loss is a
property of `best`'s weights. The installed model and the pipeline are
unchanged.

Also fixed: `normalize_for_search` did not strip bidi control marks, so
`'مبلغ\u200f'` never matched `'مبلغ'` and those words were unsearchable.

Security: `.env` was tracked and held a live database password. Untracked,
`.gitignore` added, `.env.example` has empty values. **The password is still in
git history and must be rotated.**

## Verification

```bash
# the model is selected by TESSDATA_PREFIX and cached per process,
# so each model needs its own run
for m in best fast std; do
  APP_ENV=test TESSDATA_PREFIX=/tmp/tessmodels/$m \
    .venv/bin/python -m pytest tests/ -q
done
# best: 48 passed
# fast: 47 passed, 1 skipped
# std:  47 passed, 1 skipped
```

The skipped test asserts the defect exists; `fast` and `std` do not have it.
`tests/models.py` identifies the installed model by md5 so those tests state
their scope instead of failing when the defect is absent.

## Open accuracy gaps

- `case_numbers` CER 0.241: the `ara` model has no output symbol for `٢٣٤٥٦٧٨٩`,
  only `٠` and `١`. Not fixable by tuning; needs a different model or a
  documented digit-normalisation decision.
- `diacritics` on `best`: CER 0.182, article lost.
- `parties` on `best`: CER 0.101, names degrade.
- Upscaling was measured and rejected (sum 0.878 at 1x against 1.053 at 1.5x);
  it cannot be selected automatically because the pass score prefers it on
  `noisy`, where it is worse.

## Next step if the owner approves

Decide the model on the numbers in `docs/arabic-ocr-accuracy.md`. The evidence
favours `fast` if the reported defect is the priority, and `best` if total page
accuracy is. `std` is a control, not a candidate: it is never the best model.

The alternative to changing the model is to make the thickened pass a
first-class path for diacritized pages rather than a recovery fallback. That is
a pipeline change and is **not** made here.

---

## Stage 3 — hybrid experiment (2026-10-03)

Branch `experiment/hybrid-arabic-ocr-stage3` at `9131c66` plus uncommitted new
files. `feat/judicial-arabic-ocr` is unchanged at `9131c66`.

New, all untracked at the time of writing:

- `experiments/hybrid_ocr/{__init__,model_runner,compare}.py`
- `tools/evaluate_hybrid_ocr.py`
- `tests/test_hybrid_ocr.py` (31 tests)
- `docs/hybrid-arabic-ocr-stage3.md`

To restart:

```bash
cd /workspace/ocr-services
APP_ENV=test .venv/bin/python -m pytest tests/test_hybrid_ocr.py -q   # no engine needed
.venv/bin/python -m tools.evaluate_hybrid_ocr                        # needs /tmp/tessmodels
```

The models live in `/tmp/tessmodels/{best,fast,std}` and are **not** restored
automatically; a fresh container needs the download loop in
`docs/hybrid-arabic-ocr-stage3.md`. Verify md5s before trusting any number —
a wrong model directory silently produces plausible readings.

Three traps worth carrying forward:

1. `TESSDATA_PREFIX` must be set **inside** the child process. Passing the path
   as an argument does nothing, and all three models then measure as the
   installed one. `model_runner` asserts the reported directory.
2. A page must be returned **character for character** when no correction is
   applied. Rebuilding from a token list deletes `best`'s stray glyphs and
   merges line breaks, which shows up as a fake improvement.
3. CER **cannot** see an article restoration. `best` puts a stray `|` where the
   alef is missing, so the edit distance is identical either way. Always report
   article recall next to CER for this defect.

Outcome: the path fixes the article (recall 0.333 → 1.000 on `diacritics`), makes
no wrong correction, and does not reduce total CER. Not adopted. If the article
loss is to be acted on, installing `fast` remains the cheaper and better
evidenced change.
