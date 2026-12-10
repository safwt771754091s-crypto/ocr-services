"""Tests for the accuracy measures the benchmark is built on.

A wrong metric is worse than a wrong reading: it hides the defect and reports
success. These pin the behaviour, including the case where a metric used to
return 1.0 for any input because its body had been broken.
"""

from __future__ import annotations


from tests import metrics


def test_digit_accuracy_counts_only_digits_present_in_the_hypothesis():
    assert metrics.digit_accuracy("رقم ١٢٣٤", "رقم ١٢٣٤") == 1.0
    assert metrics.digit_accuracy("رقم ١٢٣٤", "رقم ٩٩٩٩") == 0.0


def test_digit_accuracy_is_not_one_for_unrelated_text():
    """Guards the shape of the function, not just its numbers."""
    assert metrics.digit_accuracy("رقم ١٢٣٤", "") == 0.0


def test_digit_accuracy_is_one_when_the_reference_has_no_digits():
    assert metrics.digit_accuracy("لا أرقام هنا", "أي نص") == 1.0


def test_date_accuracy_requires_the_date_to_be_present():
    assert metrics.date_accuracy("2025/03/14", "2025/03/14") == 1.0
    assert metrics.date_accuracy("2025/03/14", "2025/03/15") == 0.0


def test_character_error_rate_is_zero_for_identical_text():
    assert metrics.character_error_rate("نص", "نص") == 0.0


def test_character_error_rate_penalises_a_missing_line():
    reference = "السطر الأول\nالسطر الثاني"
    assert metrics.character_error_rate(reference, "السطر الأول") > 0.2


def test_reading_order_tolerates_a_missing_line():
    reference = ["one", "two", "three"]
    assert metrics.reading_order_accuracy(reference, ["one", "three"]) == 0.6667
