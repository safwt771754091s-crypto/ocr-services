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
