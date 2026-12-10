"""Character and word error rate, plus targeted accuracy measures.

CER and WER are computed on the search-normalised form. That is deliberate: the
recogniser cannot be expected to reproduce a tatweel or a haraka, and scoring
those as errors would understate real accuracy. The raw text is scored too, so
the difference between the two numbers is visible instead of hidden.

Arabic orthography also allows a word to be written with a different alef
variant without changing it, which the normalised score already absorbs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.vision.normalize import normalize_for_search

_WORD = re.compile(r"\S+")
_DIGITS = re.compile(r"\d+")
_DATE = re.compile(r"\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}")


def edit_distance(reference: str, hypothesis: str) -> int:
    """Levenshtein distance, iterating over the shorter string's rows."""
    if reference == hypothesis:
        return 0
    if not reference:
        return len(hypothesis)
    if not hypothesis:
        return len(reference)

    previous = list(range(len(hypothesis) + 1))
    for i, ref_char in enumerate(reference, 1):
        current = [i]
        for j, hyp_char in enumerate(hypothesis, 1):
            insert = current[j - 1] + 1
            delete = previous[j] + 1
            substitute = previous[j - 1] + (ref_char != hyp_char)
            current.append(min(insert, delete, substitute))
        previous = current
    return previous[-1]


def character_error_rate(reference: str, hypothesis: str) -> float:
    if not reference:
        return 0.0 if not hypothesis else 1.0
    return edit_distance(reference, hypothesis) / len(reference)


def word_error_rate(reference: str, hypothesis: str) -> float:
    ref_words = _WORD.findall(reference)
    hyp_words = _WORD.findall(hypothesis)
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    return edit_distance(ref_words, hyp_words) / len(ref_words)


@dataclass(frozen=True)
class Accuracy:
    cer_normalized: float
    wer_normalized: float
    cer_raw: float
    wer_raw: float


def score(reference: str, hypothesis: str) -> Accuracy:
    ref_norm = normalize_for_search(reference)
    hyp_norm = normalize_for_search(hypothesis)
    return Accuracy(
        cer_normalized=round(character_error_rate(ref_norm, hyp_norm), 4),
        wer_normalized=round(word_error_rate(ref_norm, hyp_norm), 4),
        cer_raw=round(character_error_rate(reference, hypothesis), 4),
        wer_raw=round(word_error_rate(reference, hypothesis), 4),
    )


def digit_accuracy(reference: str, hypothesis: str) -> float:
    """Fraction of reference digit runs that appear in the hypothesis.

    Arabic OCR commonly confuses ٠/٥ and ٦/٧, and a wrong digit in a case number
    or an amount is the most damaging error this service can make, so it is
    measured separately from overall accuracy.

    Known engine gap, measured rather than assumed: the `ara` model in
    tessdata_best cannot read Arabic-Indic digits (U+0660-U+0669). An isolated
    `١٢٣٤` at 64px returns `١١١`, `٢٠٢٥` returns `0`, and the full set
    `١٢٣٤٥٦٧٨٩٠` returns `7١01/٠`, while the same image in Latin digits reads
    correctly. The failure is in the model, not in preprocessing, size, page
    segmentation or language order. A page whose numbers are Arabic-Indic will
    therefore score low here no matter how clean the scan is; that is a real
    limitation to report to the user of the text, never to paper over.
    """
    ref_numbers = _DIGITS.findall(normalize_for_search(reference))
    if not ref_numbers:
        return 1.0
    hyp_numbers = set(_DIGITS.findall(normalize_for_search(hypothesis)))
    hits = sum(1 for number in ref_numbers if number in hyp_numbers)
    return round(hits / len(ref_numbers), 4)


def date_accuracy(reference: str, hypothesis: str) -> float:
    ref_dates = _DATE.findall(normalize_for_search(reference))
    if not ref_dates:
        return 1.0
    hyp_dates = set(_DATE.findall(normalize_for_search(hypothesis)))
    hits = sum(1 for date in ref_dates if date in hyp_dates)
    return round(hits / len(ref_dates), 4)


def reading_order_accuracy(reference_lines: list[str], extracted_lines: list[str]) -> float:
    """Fraction of reference lines found in the same relative order.

    Uses the longest common subsequence over normalised lines: it tolerates a
    missing or extra line without penalising everything after it, which a
    positional comparison would.
    """
    ref = [normalize_for_search(line) for line in reference_lines if line.strip()]
    hyp = [normalize_for_search(line) for line in extracted_lines if line.strip()]
    if not ref:
        return 1.0
    if not hyp:
        return 0.0

    previous = [0] * (len(hyp) + 1)
    for ref_line in ref:
        current = [0]
        for index, hyp_line in enumerate(hyp, 1):
            if ref_line == hyp_line:
                current.append(previous[index - 1] + 1)
            else:
                current.append(max(previous[index], current[index - 1]))
        previous = current
    return round(previous[-1] / len(ref), 4)
