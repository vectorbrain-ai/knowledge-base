"""Tally rule, purely additive: start of the first failure of a unit, for a deadline.

A file of its own so that the committed tests of the tally rule stay untouched.
"""

from datetime import datetime, timedelta

import pytest

from vbkb import domain
from vbkb.rules import tally_rule

TYPE = domain.AddonType(name="example_message", addon="example", fields=("mark",))
WITH_DOSSIER = domain.AddonType(
    name="with_dossier", addon="example", fields=("mark",), with_dossier=True
)
BEGINNING = datetime(2026, 12, 12, 8, 0, 0)
RESULT = domain.Result


def _unit(mark: str) -> domain.AttemptAddon:
    return domain.AttemptAddon(values=(("mark", mark),))


def _attempt(number, mark, result, *, run="l1", kind=TYPE, minutes=None):
    begin = BEGINNING + timedelta(minutes=number if minutes is None else minutes)
    return domain.Attempt(
        id=number,
        type=kind.name,
        dossier_id=None,
        run=run,
        beginning=begin,
        unit=_unit(mark),
        end=None if result is None else begin + timedelta(seconds=30),
        result=result,
    )


def _begin(attempts, mark="4711", run=None):
    return tally_rule.first_one_fail(
        kind=TYPE, dossier_id=None, unit=_unit(mark), attempts=attempts, run=run
    )


def test_without_attempts_no_start():
    assert _begin([]) is None


@pytest.mark.parametrize("result", [RESULT.ERROR, RESULT.TIMEOUT, RESULT.ENVIRONMENT])
def test_every_result_except_ok_is_a_failure(result):
    """Also `environment` — unlike when counting the failures, the deadline then runs."""
    assert _begin([_attempt(1, "4711", result)]) == BEGINNING + timedelta(minutes=1)


def test_start_of_the_first_not_of_the_last():
    attempts = [
        _attempt(3, "4711", RESULT.ENVIRONMENT),
        _attempt(9, "4711", RESULT.ERROR, run="l2"),
        _attempt(20, "4711", RESULT.ENVIRONMENT, run="l3"),
    ]
    assert _begin(attempts) == BEGINNING + timedelta(minutes=3)


def test_only_the_own_unit_and_kind():
    other_type = domain.AddonType(name="other", addon="example", fields=("mark",))
    attempts = [
        _attempt(1, "4712", RESULT.ENVIRONMENT),
        _attempt(2, "4711", RESULT.ENVIRONMENT, kind=other_type),
        _attempt(5, "4711", RESULT.ENVIRONMENT),
    ]
    assert _begin(attempts) == BEGINNING + timedelta(minutes=5)


def test_after_a_success_it_starts_anew():
    attempts = [
        _attempt(1, "4711", RESULT.ENVIRONMENT),
        _attempt(2, "4711", RESULT.OK),
    ]
    assert _begin(attempts) is None
    attempts.append(_attempt(7, "4711", RESULT.ERROR, run="l2"))
    assert _begin(attempts) == BEGINNING + timedelta(minutes=7)


def test_order_of_the_sequence_not_of_the_handover():
    later = _attempt(4, "4711", RESULT.ENVIRONMENT)
    earlier = _attempt(2, "4711", RESULT.ENVIRONMENT)
    assert _begin([later, earlier]) == BEGINNING + timedelta(minutes=2)


def test_open_attempt_of_another_run_yes_own_no():
    open_ = _attempt(1, "4711", None, run="l1")
    assert _begin([open_], run="l1") is None
    assert _begin([open_], run="l2") == BEGINNING + timedelta(minutes=1)
    assert _begin([open_]) == BEGINNING + timedelta(minutes=1)


def test_unit_must_fit_the_kind():
    with pytest.raises(ValueError):
        tally_rule.first_one_fail(
            kind=TYPE,
            dossier_id=None,
            unit=domain.AttemptAddon(values=(("source", "x"),)),
            attempts=[],
        )
    with pytest.raises(ValueError):
        tally_rule.first_one_fail(
            kind=WITH_DOSSIER, dossier_id=None, unit=_unit("4711"), attempts=[]
        )
