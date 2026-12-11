"""Evaluate the hybrid Arabic OCR path against the three single models.

Every model is read in its own process (see model_runner). The hybrid path then
compares the readings word by word and applies only the corrections that pass
the review gate in compare.py.

Scoring reuses the production metrics and the production normalisation, so the
numbers are comparable with the Phase 1 and Phase 2 results. Two extra numbers
are reported that the earlier phases did not have:

* **article recall** — of the words that carry `ال` in the reference, how many
  carry it in the reading. This is the defect under investigation, and a total
  CER can improve while this gets worse.
* **human review rate** — the fraction of pages the hybrid path refuses to
  settle. A path that lowers CER by guessing would show a low review rate; the
  review rate is what makes that visible.

Usage:
    python -m experiments.hybrid_ocr.evaluate [--models-dir /tmp/tessmodels]
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from app.vision.normalize import normalize_for_search  # noqa: E402
from experiments.hybrid_ocr import compare as compare_mod  # noqa: E402
from experiments.hybrid_ocr.compare import (  # noqa: E402
    strip_diacritics,
    strip_display_noise,
)
from experiments.hybrid_ocr.model_runner import read_with  # noqa: E402
from tests import fixtures  # noqa: E402
from tests.metrics import score  # noqa: E402

# The categories the directive names. All ten fixtures are measured; these are
# the six that must be reported individually.
REPORTED = ["heading", "body", "parties", "rotated", "diacritics", "case_numbers"]

_WORD = re.compile(r"\S+")
_DIGITS = re.compile(r"[\d\u0660-\u0669]+")
_DATE = re.compile(r"\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}")


@dataclass
class CategoryScore:
    fixture: str
    cer: float
    wer: float
    cer_raw: float
    article_recall: float
    digit_accuracy: float
    date_accuracy: float
    seconds: float


def article_recall(reference: str, hypothesis: str) -> float:
    """Fraction of reference words carrying `ال` that still carry it.

    Compared on the search form so alef variants and teh marbuta do not count as
    a difference, but with the article itself intact: normalisation keeps `ال`,
    which is why the measure is meaningful at all.
    """
    ref_words = [normalize_for_search(w) for w in _WORD.findall(reference)]
    hyp_words = [normalize_for_search(w) for w in _WORD.findall(hypothesis)]
    ref_articles = [w for w in ref_words if compare_mod.has_article(w)]
    if not ref_articles:
        return 1.0
    hyp_set = set(hyp_words)
    hits = sum(1 for word in ref_articles if word in hyp_set)
    return round(hits / len(ref_articles), 4)


def _digit_hits(reference: str, hypothesis: str) -> float:
    ref_numbers = _DIGITS.findall(normalize_for_search(reference))
    if not ref_numbers:
        return 1.0
    hyp_numbers = set(_DIGITS.findall(normalize_for_search(hypothesis)))
    return round(sum(1 for n in ref_numbers if n in hyp_numbers) / len(ref_numbers), 4)


def _date_hits(reference: str, hypothesis: str) -> float:
    ref_dates = _DATE.findall(normalize_for_search(reference))
    if not ref_dates:
        return 1.0
    hyp_dates = set(_DATE.findall(normalize_for_search(hypothesis)))
    return round(sum(1 for d in ref_dates if d in hyp_dates) / len(ref_dates), 4)


def score_text(fixture: str, reference: str, hypothesis: str, seconds: float) -> CategoryScore:
    accuracy = score(reference, hypothesis)
    return CategoryScore(
        fixture=fixture,
        cer=accuracy.cer_normalized,
        wer=accuracy.wer_normalized,
        cer_raw=accuracy.cer_raw,
        article_recall=article_recall(reference, hypothesis),
        digit_accuracy=_digit_hits(reference, hypothesis),
        date_accuracy=_date_hits(reference, hypothesis),
        seconds=round(seconds, 4),
    )


def _hybrid_page(
    base: str, fast: str, std: str, support_mode: str
) -> tuple[str, compare_mod.Comparison]:
    """Run the hybrid decision for one page and return the text plus its record."""
    result = compare_mod.compare(
        base_text=base,
        candidate_text=fast,
        base_model="best",
        candidate_model="fast",
        support_text=std,
        support_mode=support_mode,
    )
    return result.text, result


def evaluate(models_dir: Path, support_mode: str = "word") -> dict:
    readings = {
        model: read_with(model, str(models_dir / model))
        for model in ("best", "fast", "std")
    }

    references = readings["best"].references
    per_path: dict[str, dict[str, CategoryScore]] = {
        "best": {},
        "fast": {},
        "std": {},
        "hybrid": {},
    }
    corrections = {"applied": 0, "correct": 0, "wrong": 0, "review_items": 0}
    review_pages = 0
    trace: list[dict] = []

    for name in fixtures.FIXTURES:
        reference = references[name]

        for model in ("best", "fast", "std"):
            reading = readings[model]
            per_path[model][name] = score_text(
                name, reference, reading.text(name), reading.seconds_per_page
            )

        hybrid_text, record = _hybrid_page(
            readings["best"].text(name),
            readings["fast"].text(name),
            readings["std"].text(name),
            support_mode,
        )
        per_path["hybrid"][name] = score_text(
            name,
            reference,
            hybrid_text,
            # The hybrid costs the base pass plus the candidate pass, which is
            # the honest figure: both models run on every page.
            readings["best"].seconds_per_page + readings["fast"].seconds_per_page,
        )

        if record.requires_review:
            review_pages += 1
        corrections["review_items"] += len(record.review)

        # Judge each correction by the word it replaced, not by its index in
        # the reference. The base reading drops tokens, so an index into the
        # base does not address the same word in the reference, and an index
        # check would score corrections by luck.
        ref_bare = {
            strip_diacritics(strip_display_noise(w)) for w in reference.split()
        }
        for change in record.applied:
            corrections["applied"] += 1
            cand_bare = strip_diacritics(strip_display_noise(change.candidate))
            if cand_bare in ref_bare:
                corrections["correct"] += 1
            else:
                corrections["wrong"] += 1
                corrections.setdefault("wrong_detail", []).append(
                    {"fixture": name, "base": change.base, "candidate": change.candidate}
                )

        for change in record.applied + record.review:
            trace.append(
                {
                    "fixture": name,
                    "index": change.base_index,
                    "base": change.base,
                    "candidate": change.candidate,
                    "source": change.source,
                    "kind": change.kind,
                    "reason": change.reason,
                    "action": "applied" if change in record.applied else "review",
                }
            )

    return {
        "per_path": {
            path: {name: asdict(s) for name, s in scores.items()}
            for path, scores in per_path.items()
        },
        "totals": {
            path: round(sum(s.cer for s in scores.values()), 4)
            for path, scores in per_path.items()
        },
        "corrections": corrections,
        "review_pages": review_pages,
        "pages": len(fixtures.FIXTURES),
        "review_rate": round(review_pages / len(fixtures.FIXTURES), 4),
        "timing": {
            path: round(
                statistics.mean(s.seconds for s in scores.values()), 4
            )
            for path, scores in per_path.items()
        },
        "trace": trace,
    }


def render(result: dict) -> str:
    lines = []
    header = f"{'fixture':<16}{'best':>9}{'fast':>9}{'std':>9}{'hybrid':>9}"
    lines.append(header)
    lines.append("-" * len(header))
    for name in REPORTED:
        row = f"{name:<16}"
        for path in ("best", "fast", "std", "hybrid"):
            row += f"{result['per_path'][path][name]['cer']:>9.3f}"
        lines.append(row)
    lines.append("-" * len(header))
    row = f"{'sum':<16}"
    for path in ("best", "fast", "std", "hybrid"):
        row += f"{result['totals'][path]:>9.3f}"
    lines.append(row)

    lines.append("")
    lines.append("article recall (higher is better)")
    for name in REPORTED:
        row = f"{name:<16}"
        for path in ("best", "fast", "std", "hybrid"):
            row += f"{result['per_path'][path][name]['article_recall']:>9.3f}"
        lines.append(row)

    lines.append("")
    c = result["corrections"]
    lines.append(
        f"corrections applied {c['applied']}, correct {c['correct']}, "
        f"wrong {c['wrong']}, review items {c['review_items']}, "
        f"pages sent to review {result['review_pages']}/{result['pages']} "
        f"({result['review_rate']:.0%})"
    )
    lines.append(
        "mean seconds per page: "
        + ", ".join(f"{p} {t:.2f}" for p, t in result["timing"].items())
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models-dir", default="/tmp/tessmodels")
    parser.add_argument("--json", action="store_true", help="emit the full result")
    parser.add_argument(
        "--support-mode",
        choices=["word", "article"],
        default="word",
        help="how the third model must back a correction",
    )
    args = parser.parse_args()

    result = evaluate(Path(args.models_dir), args.support_mode)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
