"""Tests for `rules.due`: when a check with an interval has its turn again."""

from datetime import date

import pytest

from vbkb.rules import due

TODAY = date(2026, 12, 31)


def test_without_a_report_due():
    assert due.due(None, today=TODAY, every_days=30)


@pytest.mark.parametrize(
    "last, every_days, expected",
    [
        (date(2026, 12, 31), 1, False),
        (date(2026, 12, 30), 1, True),
        (date(2026, 12, 2), 30, False),
        (date(2026, 12, 1), 30, True),
        (date(2025, 12, 31), 30, True),
    ],
)
def test_due_from_the_interval_on(last, every_days, expected):
    assert due.due(last, today=TODAY, every_days=every_days) is expected
