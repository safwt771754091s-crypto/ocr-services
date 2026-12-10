"""Safety tests for the experimental hybrid Arabic OCR path.

These tests exist to prevent the failures the directive names explicitly:

* the installed model must not change;
* a model's original reading must not be overwritten;
* names, case numbers, dates and amounts must never be auto-corrected;
* incompatible readings must not be merged without review;
* document text and secrets must not reach the logs.

The last one is tested by capturing what the modules emit and asserting that no
recognised text and no configured secret appears in it.

None of these tests need the OCR engine. They exercise the decision layer, which
is where a wrong merge would happen, so they run in every environment.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.hybrid_ocr import compare as compare_mod
from experiments.hybrid_ocr.compare import compare

REPO_ROOT = Path(__file__).resolve().parents[1]


def _read(base: str, candidate: str, support: str | None = None):
    return compare(base, candidate, "best", "fast", support)


# --- the installed model and the production pipeline are untouched ----------


def test_default_model_is_not_changed():
    """`app/` must not pin a model, and the default must stay empty."""
    source = (REPO_ROOT / "app" / "core" / "config.py").read_text()
    assert 'tessdata_prefix: str = Field(default="")' in source, (
        "the default tessdata prefix changed; the hybrid path must not "
        "change the installed model"
    )


def test_production_pipeline_does_not_import_the_experiment():
    """The experiment may import production; production may not import it."""
    offenders = []
    for path in (REPO_ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "experiments" in text or "hybrid_ocr" in text:
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == [], f"production imports the experiment: {offenders}"


def test_hybrid_is_not_wired_into_the_api():
    """No route may call the hybrid path."""
    for path in (REPO_ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert "hybrid" not in text.lower(), f"{path} mentions the hybrid path"


# --- original readings are never overwritten --------------------------------


def test_base_reading_is_not_mutated():
    """The base text passed in must come back unchanged."""
    base = "بسم الله لرحمن I لرحيم"
    original = base
    _read(base, "بسم الله الرحمن الرحيم", "بسم الله الرحمن الرحيم")
    assert base == original


def test_result_records_both_readings():
    """Every applied change carries the word it replaced and its source."""
    result = _read(
        "بسم الله لرحمن", "بسم الله الرحمن", "بسم الله الرحمن"
    )
    assert result.applied, "the article was not restored"
    change = result.applied[0]
    assert change.base == "لرحمن"
    assert change.candidate == "الرحمن"
    assert change.source == "fast"
    assert change.kind == "article_restored"


def test_text_outside_the_change_is_untouched():
    """A correction must not rewrite the rest of the page."""
    base = "بسم الله لرحمن الرحيم"
    result = _read(base, "بسم الله الرحمن الرحيم", "بسم الله الرحمن الرحيم")
    assert result.text.startswith("بسم الله ")
    assert result.text.endswith(" الرحيم")
    assert "I" not in result.text


# --- sensitive data is never auto-corrected ---------------------------------


@pytest.mark.parametrize(
    "base,candidate",
    [
        ("رقم القضية: ١٢٣٤", "رقم القضية: ١٢٣٥"),
        ("المبلغ: 1250000", "المبلغ: 1520000"),
        ("التاريخ: 2025/03/14", "التاريخ: 2025/03/15"),
        ("المادة ٣٤", "المادة ٤٣"),
    ],
)
def test_numbers_are_never_corrected(base, candidate):
    result = _read(base, candidate, candidate)
    assert result.applied == []
    assert result.text == base
    assert result.requires_review


@pytest.mark.parametrize(
    "base,candidate",
    [
        # the article on a name: the failure that a CER-only check would miss
        ("المدعي: لحميرى", "المدعي: الحميرى"),
        ("المدعى عليه: شركة النور", "المدعى عليه: الشركة النور"),
        ("الشاهد: لسالم", "الشاهد: السالم"),
    ],
)
def test_names_are_never_corrected(base, candidate):
    result = _read(base, candidate, candidate)
    assert result.applied == [], "a name was corrected"
    assert result.text == base


def test_name_line_is_detected_even_when_the_label_lost_its_article():
    """`best` drops the article from the label too, so the label must still match."""
    lines = compare_mod._name_lines("| لمدعى I حمد بن محمدا لحميرى")
    assert lines == {0}


def test_name_and_number_take_precedence_over_an_article_restoration():
    """A word that is both a plausible article fix and a number stays put."""
    result = _read("المدعي: ل123", "المدعي: ال123", "المدعي: ال123")
    assert result.applied == []


# --- incompatible readings are not merged ----------------------------------


def test_no_support_means_no_correction():
    """Without a third reading, nothing may be applied."""
    result = _read("بسم الله لرحمن", "بسم الله الرحمن", None)
    assert result.applied == []
    assert result.text == "بسم الله لرحمن"


def test_unsupported_correction_is_refused():
    """The third model disagreeing at that word blocks the change."""
    result = _read(
        "بسم الله لرحمن", "بسم الله الرحمن", "بسم الله الرحيم"
    )
    assert result.applied == []


def test_support_must_be_at_the_same_place():
    """A word occurring elsewhere on the page is not a vote for this position."""
    result = _read(
        "الرحمن لرحمن", "الرحمن الرحمن", "الرحمن الرحيم"
    )
    assert result.applied == []


def test_substitution_is_not_applied_even_when_supported():
    """Only article restoration is applied; other fixes are left to a human."""
    result = _read("احمد بن محمد", "أحمد بن محمد", "أحمد بن محمد")
    assert result.applied == []
    assert result.text == "احمد بن محمد"


def test_mismatched_word_counts_do_not_corrupt_the_page():
    """A page the models laid out differently must not be rewritten."""
    base = "بسم الله لرحمن I لرحيم"
    result = _read(base, "بسم الله", "بسم الله")
    assert len(result.text.split()) >= len(base.split()) - 3


# --- no document text or secret reaches the logs ---------------------------


def test_comparison_logs_nothing(caplog):
    """The decision layer must not log recognised text."""
    with caplog.at_level(logging.DEBUG):
        _read("المدعي: لحميرى السري", "المدعي: الحميرى السري", "المدعي: الحميرى السري")
    assert caplog.records == [], f"the comparison logged: {caplog.records}"


def test_no_secret_is_read_by_the_experiment():
    """The experiment must not open a credential file or name a secret key.

    Matched as file access and as key names, not as bare substrings: `os.environ`
    contains ".env", so a substring test would pass on the wrong thing and fail
    on the right one.
    """
    import re

    sources = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore")
        for path in (REPO_ROOT / "experiments").rglob("*.py")
    )
    assert not re.search(r"""open\([^)]*['"]\.env""", sources), "the experiment opens .env"
    assert not re.search(r"Path\([^)]*\.env", sources), "the experiment reads .env"
    for key in ("DATABASE_URL", "API_KEY", "PASSWORD", "SECRET_KEY"):
        assert key not in sources, f"the experiment references {key}"


def test_runner_does_not_inherit_the_parent_environment():
    """An inherited TESSDATA_PREFIX is the contamination the runner prevents."""
    source = (REPO_ROOT / "experiments" / "hybrid_ocr" / "model_runner.py").read_text()
    assert "os.environ" not in source or "_CHILD_ENV" in source
    assert "_CHILD_ENV" in source


# --- the whole experiment is removable ------------------------------------


def test_experiment_is_isolated_from_the_application_package():
    """Nothing under `app/` may depend on the experiment for imports."""
    completed = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", "APP_ENV": "test"},
    )
    assert completed.returncode == 0, completed.stderr[-2000:]


# --- the support modes are both implemented and behave differently ----------


def test_article_mode_accepts_a_correction_the_word_mode_refuses():
    """`std` misreading the letters must not veto the article it agrees on.

    This is the exact case from the report: `best` loses the article, `fast`
    has it, `std` has it but with ح/ج swapped. Voting on the word refuses a
    correct fix; voting on the article accepts it.
    """
    base = "بسم الله لرحيم"
    candidate = "بسم الله الرحيم"
    support = "بسم الله الرجيم"

    strict = compare(base, candidate, "best", "fast", support, support_mode="word")
    loose = compare(base, candidate, "best", "fast", support, support_mode="article")

    assert strict.applied == []
    assert len(loose.applied) == 1
    assert loose.text == "بسم الله الرحيم"


def test_article_mode_still_requires_an_article_in_support():
    """The looser mode must not accept a correction the support model lacks."""
    result = compare(
        "بسم الله لرحيم", "بسم الله الرحيم", "best", "fast",
        "بسم الله رحيم", support_mode="article",
    )
    assert result.applied == []


def test_article_mode_still_refuses_names():
    """Loosening the vote must not loosen the name block."""
    result = compare(
        "المدعي: لحميرى", "المدعي: الحميرى", "best", "fast",
        "المدعي: الحميرى", support_mode="article",
    )
    assert result.applied == []


def test_article_mode_still_refuses_numbers():
    result = compare(
        "المبلغ: 1250000", "المبلغ: 1520000", "best", "fast",
        "المبلغ: 1520000", support_mode="article",
    )
    assert result.applied == []


# --- an untouched page is returned byte for byte ---------------------------


def test_page_without_corrections_is_returned_unchanged():
    """No correction must mean no rewrite, including stray glyphs and breaks."""
    base = "الجمهورية اليمنية\nرقم القضية: 12 [] ٠١70"
    result = compare(base, base, "best", "fast", base)
    assert result.text == base


def test_uncorrectable_page_keeps_its_noise_glyphs():
    """A page the path declines to touch keeps everything `best` emitted."""
    base = "بسم الله | لرحمن I لرحيم"
    result = compare(base, "بسم الله الرحيم", "best", "fast", "بسم الله الرحيم")
    assert "|" in result.text and "I" in result.text


def test_splice_replaces_only_the_corrected_word():
    result = compare(
        "بسم الله لرحمن I لرحيم", "بسم الله الرحمن الرحيم", "best", "fast",
        "بسم الله الرحمن الرحيم",
    )
    assert result.text == "بسم الله الرحمن I الرحيم"


# --- article detection must not count prepositions -------------------------


@pytest.mark.parametrize("word", ["الى", "الا"])
def test_prepositions_are_not_articles(word):
    """`الى` and `الا` carry the letters but are not the definite article.

    Counting them inflates the recall measure on ordinary legal prose, where
    `الى` appears on almost every page.
    """
    assert not compare_mod.has_article(word)


@pytest.mark.parametrize("word", ["الله", "الرحمن", "الأول", "الآن", "الذي", "البيت"])
def test_real_articles_are_detected(word):
    assert compare_mod.has_article(word)


@pytest.mark.parametrize("base", ["الى", "الا"])
def test_article_is_never_added_to_a_preposition(base):
    """`الالى` is not a word, so the letters lining up is not enough."""
    assert not compare_mod.restores_article(base, "ال" + base)


def test_preposition_is_not_rewritten_in_a_page():
    result = compare("سافر الى المحكمة", "سافر الالى المحكمة", "best", "fast",
                     "سافر الالى المحكمة")
    assert result.applied == []
    assert result.text == "سافر الى المحكمة"


# --- the tools run as scripts, not only as modules -------------------------


def test_evaluator_runs_as_a_plain_script_from_another_directory():
    """The evaluator must import `app` when run as a script, from anywhere.

    It previously used `parents[2]`, which is `/workspace`, so it only worked
    by accident under `python -m`, where the working directory is already on
    the path. A path bug in a measurement tool is a wrong measurement waiting
    to happen.
    """
    completed = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "evaluate_hybrid_ocr.py"), "--help"],
        cwd="/tmp",
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr[-1500:]
    assert "--support-mode" in completed.stdout


# --- the party-label match must be precise in both directions --------------


@pytest.mark.parametrize(
    "line",
    ["باسم الشعب اليمني", "باسم المحكمة الابتدائية", "بسم الله الرحمن الرحيم"],
)
def test_ordinary_heading_is_not_a_name_line(line):
    """`اسم` occurs inside `باسم`, so a substring match flags real headings.

    That produced a false review item on a page with no name on it, which is a
    cost with no benefit and hides the real name lines among noise.
    """
    assert compare_mod._name_lines(line) == set()


@pytest.mark.parametrize(
    "line",
    [
        "المدعي: احمد",
        "المدعى عليه: شركة النور",
        "الاسم: شركة النور",
        "| لمدعى I حمد بن محمدا لحميرى",
        "لمدعى عليه: شركة",
    ],
)
def test_name_line_is_detected_with_or_without_the_article(line):
    """`best` drops the article from the label, so the prefix must be optional."""
    assert compare_mod._name_lines(line) == {0}
