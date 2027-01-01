"""Tests for the quota calculator `quota_brake`: the state file, the day of the daily share, the
expiry of the limits, the rules of the release (1, 1b, 2, 2b, 3–8 of `decide`), recording after
a session, the halt after a session without a level and its check message, the legacy window, the
display, the calculator at the extension point and its config reference.

The limits are `domain.AiLimit` with neutral names (`short`, `long`, `requests_minute`): the
brake takes the shortest reported limit as the 5-hour window and the longest as the week.
Fixed times, the state file in `tmp_path`; no `claude` session, no network.
"""

import dataclasses
import json
import logging
import os
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from vbkb import domain
from vbkb.addons import quota_brake
from vbkb.addons.quota_brake import brake, command, defaults, wording
from vbkb.base import catalog, clock
from vbkb.config import config_reference, module_directory
from vbkb.rules import time_rule
from vbkb.storage import ai_ledger

CATEGORY = domain.AiCategory
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
FIVE_HOURS = 5 * HOUR
WEEK = 7 * DAY
SHORT = "short"
LONG = "long"
# A Wednesday; Sunday is the rest day
WEDNESDAY = datetime(2026, 12, 16, 0, 0)
LANGUAGES = ("de", "en", "en_gb", "es")
NIGHT = time_rule.Rest(start=22, end=6, rest_days=frozenset({6}), holiday=frozenset())
DAYTIME = time_rule.Rest(start=9, end=17, rest_days=frozenset({6}), holiday=frozenset())
THRESHOLDS = brake.Thresholds(share_5h=50.0, share_day=2.0, week_limit=80.0)
YES = domain.AiRelease(allowed=True)


@pytest.fixture(autouse=True)
def _english():
    catalog.use("en")


def _limit(used, reset=None, *, measured=None, rejected=False, length=FIVE_HOURS):
    return brake.LimitState(
        used=used, measured=measured, reset=reset, rejected=rejected, length=length
    )


def _short(used, reset=None, *, measured=None, rejected=False):
    return _limit(used, reset, measured=measured, rejected=rejected, length=FIVE_HOURS)


def _long(used, reset=None, *, measured=None, rejected=False):
    return _limit(used, reset, measured=measured, rejected=rejected, length=WEEK)


def _state(short=None, long=None, *, day=None, used=0.0):
    limits = {}
    if short is not None:
        limits[SHORT] = short
    series = None
    if long is not None:
        limits[LONG] = long
        marks = () if long.measured is None else (_mark(long.used, long.measured, long.reset),)
        series = brake.Series(name=LONG, length=WEEK, marks=marks)
    return brake.State(limits=limits, day=day, legacy_used=used, series=series)


def _mark(used, measured, reset=None):
    return brake.Mark(used=used, measured=measured, reset=reset)


def _reported(name, used, reset=None, *, rejected=False, length=WEEK):
    return domain.AiLimit(name=name, used=used, reset=reset, rejected=rejected, length=length)


def _decide(category, state, now, *, rest=NIGHT, thresholds=THRESHOLDS, running=0):
    return brake.decide(category, state, now, thresholds, rest, running)


def _record(tmp_path, before, after, category, now, start=22, *, begin=None):
    """Stores `before`, records `after` of a session that began at `begin` (default: now)."""
    brake.write(tmp_path, before)
    brake.record(tmp_path, tuple(after), category, now, start, now if begin is None else begin)
    return brake.read(tmp_path)


# --- Night, first start, rejection -----------------------------------------------------------


def test_night_over_midnight_is_the_same_day(tmp_path):
    """Window 22–6, 1.5 % used at 23:30, at 01:00 only 0.5 % remain."""
    evening = WEDNESDAY.replace(hour=23, minute=30)
    reset_week = WEDNESDAY + 3 * DAY
    before = _state(long=_long(10.0, reset_week, measured=evening - HOUR))
    after = [_reported(LONG, 11.5, reset_week)]
    state = _record(tmp_path, before, after, CATEGORY.LEGACY, evening)
    assert state.day == date(2026, 12, 16)
    assert state.legacy_used == 1.5

    night = WEDNESDAY + DAY + HOUR  # Thursday 01:00
    assert time_rule.day_key(night, NIGHT.start) == date(2026, 12, 16)
    assert _decide(CATEGORY.LEGACY, state, night) == YES

    after = [_reported(LONG, 12.1, reset_week)]
    state = _record(tmp_path, state, after, CATEGORY.LEGACY, night)
    assert round(state.legacy_used, 6) == 2.1
    no = _decide(CATEGORY.LEGACY, state, night)
    assert not no.allowed
    assert no.until == datetime(2026, 12, 17, 22, 0)
    assert "2.1 %" in no.reason and "2 %" in no.reason


def test_first_start_without_state_file(tmp_path):
    """No state file, one session running."""
    state = brake.read(tmp_path)
    assert state == brake.State()
    now = WEDNESDAY.replace(hour=23)
    no = _decide(CATEGORY.LEGACY, state, now, running=1)
    assert not no.allowed and no.until is None and no.reason
    assert _decide(CATEGORY.REQUEST, state, now, running=1) == YES
    assert _decide(CATEGORY.LEGACY, state, now, running=0) == YES


def test_rejected_holds_every_category_until_reset():
    """Week rejects, reset tomorrow; afterwards yes without a new state."""
    now = WEDNESDAY.replace(hour=23)
    reset = now + DAY
    state = _state(long=_long(100.0, reset, measured=now - HOUR, rejected=True))
    for category in CATEGORY:
        no = _decide(category, state, now)
        assert not no.allowed and no.until == reset and no.reason
    later = reset + timedelta(minutes=1)
    for category in CATEGORY:
        assert _decide(category, state, later) == YES


def test_rejected_without_reset_expires_after_its_length():
    now = WEDNESDAY.replace(hour=23)
    state = _state(long=_long(None, measured=now - 6 * DAY, rejected=True))
    assert _decide(CATEGORY.REQUEST, state, now).until == now + DAY
    state = _state(long=_long(None, measured=now - 7 * DAY - HOUR, rejected=True))
    assert _decide(CATEGORY.REQUEST, state, now) == YES


# --- Rule 1b: full limit --------------------------------------------------------------------


def test_full_short_limit_holds_every_category():
    now = WEDNESDAY.replace(hour=23)
    reset = now + 2 * HOUR
    state = _state(short=_short(100.0, reset, measured=now - HOUR))
    for category in CATEGORY:
        no = _decide(category, state, now)
        assert not no.allowed and no.until == reset
        assert "100 %" in no.reason
    almost = _state(short=_short(99.9, reset, measured=now - HOUR))
    assert _decide(CATEGORY.REQUEST, almost, now) == YES
    assert _decide(CATEGORY.MAINTENANCE, almost, now) == YES
    assert _decide(CATEGORY.REQUEST, state, reset) == YES


def test_full_limit_without_reset_expires_after_its_length():
    now = WEDNESDAY.replace(hour=23)
    state = _state(short=_short(100.0, measured=now - 4 * HOUR))
    assert _decide(CATEGORY.REQUEST, state, now).until == now + HOUR
    state = _state(short=_short(100.0, measured=now - 5 * HOUR))
    assert _decide(CATEGORY.REQUEST, state, now) == YES


def test_only_a_full_minute_limit_holds_every_category_until_its_reset(tmp_path, monkeypatch):
    """The connector reports only `requests_minute` (100 %, reset in 30 s, length 1 min) → no
    for every category until the reset (rule 1b)."""
    now = WEDNESDAY.replace(hour=23)
    reset = now + timedelta(seconds=30)
    settings = _Settings({}, work_dir=tmp_path)
    monkeypatch.setattr(clock, "now", lambda: now)
    monkeypatch.setattr(ai_ledger, "run_end", lambda work_dir: [])
    limit = _reported("requests_minute", 100.0, reset, length=timedelta(minutes=1))
    quota_brake.record(settings, _JOB, domain.AiAnswer(text="ok", limits=(limit,)), now)
    for category in CATEGORY:
        no = quota_brake.may_launch(settings, category, 10, None)
        assert not no.allowed and no.until == reset and "requests_minute" in no.reason
    monkeypatch.setattr(clock, "now", lambda: reset)
    for category in CATEGORY:
        assert quota_brake.may_launch(settings, category, 10, None) == YES


# --- Rule 3: time window --------------------------------------------------------------------


def test_legacy_outside_the_time_window_waits_for_its_start():
    morning = WEDNESDAY.replace(hour=8, minute=30)
    state = _state(short=_short(10.0, morning + HOUR, measured=morning))
    no = _decide(CATEGORY.LEGACY, state, morning, rest=DAYTIME)
    assert not no.allowed and no.until == WEDNESDAY.replace(hour=9) and no.reason
    assert _decide(CATEGORY.LEGACY, state, WEDNESDAY.replace(hour=9), rest=DAYTIME) == YES
    assert _decide(CATEGORY.MAINTENANCE, state, morning, rest=DAYTIME) == YES
    evening = WEDNESDAY.replace(hour=17)
    no = _decide(CATEGORY.LEGACY, state, evening, rest=DAYTIME)
    assert no.until == WEDNESDAY.replace(hour=9) + DAY


def test_rest_day_belongs_wholly_to_the_window():
    saturday = datetime(2026, 12, 19, 17, 30)
    state = _state(short=_short(10.0, saturday + HOUR, measured=saturday))
    no = _decide(CATEGORY.LEGACY, state, saturday, rest=DAYTIME)
    assert no.until == datetime(2026, 12, 20, 0, 0)
    sunday_night = datetime(2026, 12, 20, 3, 0)
    assert _decide(CATEGORY.LEGACY, state, sunday_night, rest=DAYTIME) == YES


def test_no_window_start_within_eight_days_gives_no_time():
    never = time_rule.Rest(start=9, end=9, rest_days=frozenset(), holiday=frozenset())
    assert time_rule.next_window_start(WEDNESDAY, never) is None
    no = _decide(CATEGORY.LEGACY, brake.State(), WEDNESDAY, rest=never)
    assert not no.allowed and no.until is None


# --- Rule 4: no known state -----------------------------------------------------------------


def test_no_limit_reported_counts_as_no_known_state(tmp_path, monkeypatch):
    """A failed session that reports no limit leaves no known state: rule 4 of `decide`
    decides. A successful one halts legacy (rule 2b)."""
    now = WEDNESDAY.replace(hour=23)
    settings = _Settings({}, work_dir=tmp_path)
    monkeypatch.setattr(clock, "now", lambda: now)
    running = [_session(os.getpid() + 1, CATEGORY.REQUEST)]
    monkeypatch.setattr(ai_ledger, "run_end", lambda work_dir: running)
    quota_brake.record(settings, _JOB, _FAILED, now)
    assert brake.read(tmp_path).limits == {}
    no = quota_brake.may_launch(settings, CATEGORY.LEGACY, 10, None)
    assert not no.allowed and no.until is None and no.reason
    assert quota_brake.may_launch(settings, CATEGORY.REQUEST, 10, None) == YES
    running.clear()
    assert quota_brake.may_launch(settings, CATEGORY.LEGACY, 10, None) == YES
    quota_brake.record(settings, _JOB, domain.AiAnswer(text="ok"), now)
    no = quota_brake.may_launch(settings, CATEGORY.LEGACY, 10, None)
    assert no == domain.AiRelease(allowed=False, reason=wording.text("quota_brake.silent"))


# --- Rule 2b: halt after a session without a level ------------------------------------------


@pytest.fixture
def round_(tmp_path, monkeypatch):
    """The settings of a round at night; no session in the ledger."""
    monkeypatch.setattr(clock, "now", lambda: WEDNESDAY.replace(hour=23))
    monkeypatch.setattr(ai_ledger, "run_end", lambda work_dir: [])
    return _Settings({}, work_dir=tmp_path)


def _session_reports(settings, *limits, failed=False, category=None):
    answer = dataclasses.replace(_FAILED if failed else domain.AiAnswer(text="ok"), limits=limits)
    job = dataclasses.replace(_JOB, category=category)
    quota_brake.record(settings, job, answer, clock.now())


def _level(used):
    return _reported(LONG, used, WEDNESDAY + 3 * DAY)


@pytest.mark.parametrize("limits", [(), (_level(None),)], ids=["no limit", "no level"])
def test_a_silent_session_halts_only_legacy(round_, limits):
    assert quota_brake.may_launch(round_, CATEGORY.LEGACY, 10, None) == YES
    _session_reports(round_, *limits)
    no = quota_brake.may_launch(round_, CATEGORY.LEGACY, 10, None)
    assert no == domain.AiRelease(allowed=False, reason=wording.text("quota_brake.silent"))
    assert quota_brake.may_launch(round_, CATEGORY.REQUEST, 10, None) == YES
    assert quota_brake.may_launch(round_, CATEGORY.MAINTENANCE, 10, None) == YES
    assert no.reason in quota_brake.display(round_).splitlines()[-1]


def test_one_limit_with_a_level_is_enough_and_lifts_the_halt(round_):
    _session_reports(round_)
    assert not quota_brake.may_launch(round_, CATEGORY.LEGACY, 10, None).allowed
    short = _reported(SHORT, None, WEDNESDAY + DAY, length=FIVE_HOURS)
    _session_reports(round_, short, _level(0.0))
    assert quota_brake.may_launch(round_, CATEGORY.LEGACY, 10, None) == YES


def test_a_failed_session_neither_halts_nor_lifts_the_halt(round_):
    _session_reports(round_, _level(10.0))
    _session_reports(round_, failed=True)
    assert quota_brake.may_launch(round_, CATEGORY.LEGACY, 10, None) == YES
    _session_reports(round_)
    _session_reports(round_, _level(11.0), failed=True)
    assert brake.read(round_.start.work_dir).limits[LONG].used == 11.0
    assert not quota_brake.may_launch(round_, CATEGORY.LEGACY, 10, None).allowed


def test_the_halt_comes_after_rejected_and_full_and_before_the_window():
    now = WEDNESDAY.replace(hour=12)
    reset = now + HOUR
    for limit in (
        _short(None, reset, measured=now, rejected=True),
        _short(100.0, reset, measured=now),
    ):
        state = brake.State(limits={SHORT: limit}, silent=True)
        assert _decide(CATEGORY.LEGACY, state, now).until == reset
    no = _decide(CATEGORY.LEGACY, brake.State(silent=True), now)
    assert no.until is None and no.reason == wording.text("quota_brake.silent")


def test_check_reports_the_halt_and_falls_silent(round_):
    check = quota_brake.CALCULATOR.check
    assert list(check(round_)) == []
    _session_reports(round_)
    assert list(check(round_)) == [
        domain.CheckFinding(
            text=wording.text("quota_brake.check.silent"), severity=domain.Severity.FAULT
        )
    ]
    _session_reports(round_, failed=True)
    assert len(check(round_)) == 1
    _session_reports(round_, _level(10.0))
    assert list(check(round_)) == []


def test_a_state_file_without_the_field_does_not_halt(tmp_path):
    brake.write(tmp_path, brake.State(silent=True))
    assert brake.read(tmp_path).silent
    path = tmp_path / brake.FILE_NAME
    content = json.loads(path.read_text(encoding="utf-8"))
    content.pop("silent")
    path.write_text(json.dumps(content), encoding="utf-8")
    assert brake.read(tmp_path) == brake.State()


# --- Rules 5, 6, 7 --------------------------------------------------------------------------


def test_week_limit():
    now = WEDNESDAY.replace(hour=23)
    reset = now + 3 * DAY
    short = _short(10.0, now + HOUR, measured=now)
    no = _decide(CATEGORY.LEGACY, _state(short, _long(80.0, reset, measured=now)), now)
    assert not no.allowed and no.until == reset
    assert "80 %" in no.reason
    assert _decide(CATEGORY.LEGACY, _state(short, _long(79.9, reset, measured=now)), now) == YES


def test_share_of_the_short_limit():
    now = WEDNESDAY.replace(hour=23)
    reset = now + 2 * HOUR
    week = _long(10.0, now + 3 * DAY, measured=now)
    no = _decide(CATEGORY.LEGACY, _state(_short(50.0, reset, measured=now), week), now)
    assert not no.allowed and no.until == reset
    assert "50 %" in no.reason
    assert _decide(CATEGORY.LEGACY, _state(_short(49.9, reset, measured=now), week), now) == YES


def test_a_single_limit_is_both_short_and_long():
    now = WEDNESDAY.replace(hour=23)
    reset = now + DAY
    state = brake.State(limits={"day": _limit(60.0, reset, measured=now, length=DAY)})
    no = _decide(CATEGORY.LEGACY, state, now)
    assert not no.allowed and no.until == reset and "50 %" in no.reason
    state = brake.State(limits={"day": _limit(85.0, reset, measured=now, length=DAY)})
    assert "80 %" in _decide(CATEGORY.LEGACY, state, now).reason


def test_shortest_and_longest_by_length_whatever_the_names():
    now = WEDNESDAY.replace(hour=23)
    limits = {
        "a": _limit(90.0, now + DAY, measured=now, length=DAY),
        "b": _limit(10.0, now + HOUR, measured=now, length=HOUR),
        "c": _limit(20.0, now + WEEK, measured=now, length=WEEK),
    }
    state = brake.State(limits=limits)
    assert brake.shortest(state) == "b" and brake.longest(state) == "c"
    assert _decide(CATEGORY.LEGACY, state, now) == YES


def test_daily_share():
    now = WEDNESDAY.replace(hour=23)
    week = _long(20.0, now + 3 * DAY, measured=now)
    state = _state(long=week, day=date(2026, 12, 16), used=2.0)
    no = _decide(CATEGORY.LEGACY, state, now)
    assert not no.allowed and no.until == datetime(2026, 12, 17, 22, 0)
    below = _state(long=week, day=date(2026, 12, 16), used=1.99)
    assert _decide(CATEGORY.LEGACY, below, now) == YES
    other_day = _state(long=week, day=date(2026, 12, 15), used=5.0)
    assert _decide(CATEGORY.LEGACY, other_day, now) == YES
    assert brake.day_used(other_day, now, NIGHT.start) == 0.0
    assert brake.day_used(state, now, NIGHT.start) == 2.0


def test_expired_limit_counts_as_empty():
    now = WEDNESDAY.replace(hour=23)
    state = _state(long=_long(95.0, now - HOUR, measured=now - 2 * DAY))
    assert _decide(CATEGORY.LEGACY, state, now) == YES


def test_day_key_starts_with_the_time_window():
    assert time_rule.day_key(datetime(2026, 12, 17, 21, 59), 22) == date(2026, 12, 16)
    assert time_rule.day_key(datetime(2026, 12, 17, 22, 0), 22) == date(2026, 12, 17)


# --- Recording after the session ------------------------------------------------------------


def test_recording_counts_legacy_but_not_maintenance(tmp_path):
    now = WEDNESDAY.replace(hour=23)
    reset = now + 3 * DAY
    short = _short(20.0, now + 2 * HOUR, measured=now - HOUR)
    before = _state(short, _long(30.0, reset, measured=now - HOUR))
    after = [_reported(LONG, 31.0, reset)]
    state = _record(tmp_path, before, after, CATEGORY.MAINTENANCE, now)
    assert state.legacy_used == 0.0
    assert state.limits[LONG] == _long(31.0, reset, measured=now)
    state = _record(tmp_path, state, after, CATEGORY.LEGACY, now)
    assert state.legacy_used == 0.0  # no increase
    after = [_reported(LONG, 32.5, reset)]
    state = _record(tmp_path, state, after, CATEGORY.LEGACY, now)
    assert state.legacy_used == 1.5


def test_recording_overwrites_only_reported_limits(tmp_path):
    now = WEDNESDAY.replace(hour=23)
    reset_short = now + 2 * HOUR
    first = [
        _reported(SHORT, 20.0, reset_short, length=FIVE_HOURS),
        _reported(LONG, 30.0, now + DAY),
    ]
    before = _record(tmp_path, brake.State(), first, CATEGORY.REQUEST, now - HOUR)
    after = [_reported(LONG, 33.0, None, rejected=True)]
    state = _record(tmp_path, before, after, CATEGORY.REQUEST, now)
    assert state.limits[LONG] == _long(33.0, None, measured=now, rejected=True)
    assert state.limits[SHORT] == _short(20.0, reset_short, measured=now - HOUR)


def test_recording_without_level_keeps_the_known_level_of_the_same_window(tmp_path):
    now = WEDNESDAY.replace(hour=23)
    reset = now + 2 * DAY
    first = [_reported(LONG, 85.0, reset)]
    before = _record(tmp_path, brake.State(), first, CATEGORY.REQUEST, now - HOUR)
    state = _record(tmp_path, before, [_reported(LONG, None, reset)], CATEGORY.REQUEST, now)
    assert state.limits[LONG] == _long(85.0, reset, measured=now - HOUR)
    assert state.series.marks[-1] == _mark(85.0, now, reset)
    assert state.silent  # the kept level is not one the session reported
    assert _decide(CATEGORY.LEGACY, state, now).until is None
    no = _decide(CATEGORY.LEGACY, dataclasses.replace(state, silent=False), now)
    assert not no.allowed and no.until == reset
    assert "85 %" in no.reason


def test_recording_without_level_in_a_new_window_knows_no_level(tmp_path):
    now = WEDNESDAY.replace(hour=23)
    first = [_reported(LONG, 85.0, now + 2 * DAY)]
    before = _record(tmp_path, brake.State(), first, CATEGORY.REQUEST, now - HOUR)
    reset = now + 7 * DAY
    state = _record(tmp_path, before, [_reported(LONG, None, reset)], CATEGORY.REQUEST, now)
    assert state.limits[LONG] == _long(None, reset, measured=now)


def test_recording_after_week_reset_counts_the_state_afterwards(tmp_path):
    now = WEDNESDAY.replace(hour=23)
    before = _state(long=_long(70.0, now - HOUR, measured=now - 2 * HOUR))
    after = [_reported(LONG, 3.0, now + 7 * DAY)]
    state = _record(tmp_path, before, after, CATEGORY.LEGACY, now)
    assert state.legacy_used == 3.0


def test_recording_on_a_new_day_starts_at_zero(tmp_path):
    evening = WEDNESDAY.replace(hour=23)
    reset = evening + 3 * DAY
    before = _state(long=_long(10.0, reset, measured=evening))
    after = [_reported(LONG, 11.9, reset)]
    state = _record(tmp_path, before, after, CATEGORY.LEGACY, evening)
    assert round(state.legacy_used, 6) == 1.9
    next_evening = evening + DAY
    after = [_reported(LONG, 12.4, reset)]
    state = _record(tmp_path, state, after, CATEGORY.LEGACY, next_evening)
    assert state.day == date(2026, 12, 17)
    assert round(state.legacy_used, 6) == 0.5
    state = _record(tmp_path, state, [], CATEGORY.MAINTENANCE, next_evening + DAY)
    assert state.day == date(2026, 12, 18) and state.legacy_used == 0.0


def test_recording_takes_the_last_mark_before_the_begin(tmp_path):
    now = WEDNESDAY.replace(hour=23)
    reset = now + 3 * DAY
    brake.record(tmp_path, (_reported(LONG, 10.0, reset),), CATEGORY.REQUEST, now, 22, now)
    brake.record(tmp_path, (_reported(LONG, 10.75, reset),), CATEGORY.LEGACY, now, 22, now)
    assert brake.read(tmp_path).legacy_used == 0.75


def test_concurrent_sessions_count_towards_the_legacy_growth(tmp_path):
    """Own legacy session from 23:00 to 01:00; another session records at 00:00 in between →
    the growth of the own session is after minus the state before its begin (both count)."""
    begin = WEDNESDAY.replace(hour=23)
    reset = begin + 3 * DAY
    brake.record(
        tmp_path,
        (_reported(LONG, 10.0, reset),),
        CATEGORY.REQUEST,
        begin - HOUR,
        22,
        begin - 2 * HOUR,
    )
    brake.record(
        tmp_path, (_reported(LONG, 12.0, reset),), CATEGORY.REQUEST, begin + HOUR, 22, begin
    )
    end = begin + 2 * HOUR
    brake.record(tmp_path, (_reported(LONG, 15.0, reset),), CATEGORY.LEGACY, end, 22, begin)
    state = brake.read(tmp_path)
    assert state.legacy_used == 5.0
    assert [mark.used for mark in state.series.marks] == [10.0, 12.0, 15.0]


def test_without_a_mark_before_the_begin_nothing_is_booked(tmp_path):
    now = WEDNESDAY.replace(hour=23)
    reset = now + 3 * DAY
    brake.record(tmp_path, (_reported(LONG, 10.0, reset),), CATEGORY.REQUEST, now, 22, now)
    later = now + HOUR
    brake.record(tmp_path, (_reported(LONG, 12.0, reset),), CATEGORY.LEGACY, later, 22, now - HOUR)
    assert brake.read(tmp_path).legacy_used == 0.0


def test_the_series_keeps_the_last_twenty_marks(tmp_path):
    start = WEDNESDAY.replace(hour=23)
    reset = start + 3 * DAY
    for number in range(25):
        moment = start + number * timedelta(minutes=1)
        after = (_reported(LONG, float(number), reset),)
        brake.record(tmp_path, after, CATEGORY.REQUEST, moment, 22, moment)
    series = brake.read(tmp_path).series
    assert series.name == LONG and series.length == WEEK
    assert len(series.marks) == brake.SERIES_AT_MOST == 20
    assert [mark.used for mark in series.marks] == [float(n) for n in range(5, 25)]


def test_a_legacy_session_reporting_only_the_short_limit_books_nothing(tmp_path):
    """Growth only from the same limit before and after: the longest limit is not reported."""
    now = WEDNESDAY.replace(hour=23)
    before = _state(
        _short(10.0, now + 2 * HOUR, measured=now - HOUR),
        _long(20.0, now + 3 * DAY, measured=now - HOUR),
    )
    after = [_reported(SHORT, 25.0, now + 2 * HOUR, length=FIVE_HOURS)]
    state = _record(tmp_path, before, after, CATEGORY.LEGACY, now)
    assert state.legacy_used == 0.0
    assert state.limits[SHORT].used == 25.0
    assert state.series == before.series


def test_a_new_longest_limit_starts_a_new_series(tmp_path):
    """The series belongs to the longest limit by name and length: another one → no state before."""
    now = WEDNESDAY.replace(hour=23)
    before = _state(long=_long(20.0, now + 3 * DAY, measured=now - HOUR))
    after = [_reported("month", 40.0, now + 20 * DAY, length=30 * DAY)]
    state = _record(tmp_path, before, after, CATEGORY.LEGACY, now)
    assert state.legacy_used == 0.0
    assert state.series == brake.Series(
        name="month", length=30 * DAY, marks=(_mark(40.0, now, now + 20 * DAY),)
    )


def test_a_single_reported_limit_is_the_longest(tmp_path):
    now = WEDNESDAY.replace(hour=23)
    reset = now + 2 * HOUR
    first = [_reported(SHORT, 10.0, reset, length=FIVE_HOURS)]
    state = _record(tmp_path, brake.State(), first, CATEGORY.REQUEST, now - HOUR)
    after = [_reported(SHORT, 13.0, reset, length=FIVE_HOURS)]
    state = _record(tmp_path, state, after, CATEGORY.LEGACY, now)
    assert state.legacy_used == 3.0


def test_a_broken_series_counts_as_unreadable(tmp_path, caplog):
    path = tmp_path / brake.FILE_NAME
    path.write_text(
        '{"limits": {}, "series": {"name": "long", "length": 60, "marks": [{"used": "x"}]}}',
        encoding="utf-8",
    )
    with caplog.at_level(logging.WARNING):
        assert brake.read(tmp_path) == brake.State()
    assert brake.FILE_NAME in caplog.text


def test_broken_file_counts_as_empty_and_is_replaced(tmp_path, caplog):
    path = tmp_path / brake.FILE_NAME
    assert brake.FILE_NAME == "quota_brake.json"
    path.write_text("{ not json", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert brake.read(tmp_path) == brake.State()
    assert brake.FILE_NAME in caplog.text

    path.write_text('{"limits": {"short": {"used": "much"}}}', encoding="utf-8")
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert brake.read(tmp_path) == brake.State()
    assert brake.FILE_NAME in caplog.text

    now = WEDNESDAY.replace(hour=23)
    after = (_reported(SHORT, 5.0, now + HOUR, length=FIVE_HOURS),)
    brake.write(tmp_path, brake.State())
    brake.record(tmp_path, after, CATEGORY.REQUEST, now, 22, now)
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        state = brake.read(tmp_path)
    assert caplog.text == ""
    assert state.limits[SHORT] == _short(5.0, now + HOUR, measured=now)
    content = json.loads(path.read_text(encoding="utf-8"))
    assert set(content) == {"limits", "day", "legacy_used", "series", "silent"}
    assert set(content["series"]) == {"name", "length", "marks"}
    assert set(content["series"]["marks"][0]) == {"used", "measured", "reset"}
    assert set(content["limits"][SHORT]) == {"used", "measured", "reset", "rejected", "length"}
    assert not (tmp_path / "ai_claude_brake.json").exists()


def test_category_comes_from_the_job(tmp_path, monkeypatch):
    """Two sessions of this process run at once: the legacy session still counts towards its daily
    share, the one of a request does not."""
    now = WEDNESDAY.replace(hour=23)
    reset = now + 3 * DAY
    settings = _Settings({}, work_dir=tmp_path)
    monkeypatch.setattr(clock, "now", lambda: now)
    own = [_session(os.getpid(), CATEGORY.LEGACY), _session(os.getpid(), CATEGORY.REQUEST)]
    monkeypatch.setattr(ai_ledger, "run_end", lambda work_dir: own)
    legacy = dataclasses.replace(_JOB, category=CATEGORY.LEGACY)
    request = dataclasses.replace(_JOB, category=CATEGORY.REQUEST)
    for job, used, share in ((legacy, 10.0, 0.0), (legacy, 11.0, 1.0), (request, 12.0, 1.0)):
        answer = domain.AiAnswer(text="ok", limits=(_reported(LONG, used, reset),))
        quota_brake.record(settings, job, answer, now)
        assert brake.read(tmp_path).legacy_used == share


# --- Display --------------------------------------------------------------------------------


def test_display_names_the_limits_thresholds_and_legacy():
    now = WEDNESDAY.replace(hour=23)
    state = _state(
        _short(20.0, now + 2 * HOUR, measured=now),
        _long(30.0, now + 3 * DAY, measured=now),
        day=date(2026, 12, 16),
        used=0.5,
    )
    text = brake.display(state, now, THRESHOLDS, NIGHT, 0)
    assert "short" in text and "long" in text
    assert "20 %" in text and "30 %" in text
    assert "50 %" in text and "2 %" in text and "80 %" in text
    assert "0.5 %" in text
    assert text.splitlines()[-1] == wording.text("quota_brake.display.legacy_runs")
    assert "planner" not in text.lower()


def test_display_says_why_legacy_stops():
    now = WEDNESDAY.replace(hour=23)
    state = _state(long=_long(85.0, now + DAY, measured=now))
    text = brake.display(state, now, THRESHOLDS, NIGHT, 0)
    reason = _decide(CATEGORY.LEGACY, state, now).reason
    assert reason in text.splitlines()[-1]
    empty = brake.display(brake.State(), now, THRESHOLDS, NIGHT, 1)
    assert wording.text("quota_brake.display.no_limits") in empty


def test_display_of_the_calculator_reads_the_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: WEDNESDAY.replace(hour=23))
    monkeypatch.setattr(ai_ledger, "run_end", lambda work_dir: [])
    text = quota_brake.display(_Settings({defaults.LEGACY_WEEK_LIMIT: 100}, work_dir=tmp_path))
    assert "100 %" in text


# --- Values from the settings ---------------------------------------------------------------


_JOB = domain.AiJob(task_type="update", text="hello")
_FAILED = domain.AiAnswer(error_type=next(iter(domain.AiErrorType)), reason="stopped")

_DEFAULT_VALUES = {
    defaults.LEGACY_SHARE_5H: 50,
    defaults.LEGACY_SHARE_DAY: 2.0,
    defaults.LEGACY_WEEK_LIMIT: 80,
    "times.quiet_window_start": 22,
    "times.quiet_window_end": 6,
    "times.rest_days": [6],
    "times.holiday": [],
    "times.legacy_window_start": 0,
    "times.legacy_window_end": 0,
    "times.legacy_rest_days": [5, 6],
}


class _Settings:
    def __init__(self, values, *, work_dir=None):
        self.values = {**_DEFAULT_VALUES, **values}
        self.start = SimpleNamespace(work_dir=work_dir)

    def value(self, key):
        return self.values[key]


def _session(process, category):
    return ai_ledger.Session(num=1, process=process, since=None, dossier_id=None, category=category)


def test_thresholds_and_rest_from_the_settings():
    settings = _Settings(
        {
            defaults.LEGACY_SHARE_5H: 40,
            defaults.LEGACY_SHARE_DAY: 1.5,
            defaults.LEGACY_WEEK_LIMIT: 100,
            "times.quiet_window_start": 22,
            "times.quiet_window_end": 6,
            "times.rest_days": [6],
            "times.holiday": ["2026-12-25"],
        }
    )
    assert brake.thresholds(settings) == brake.Thresholds(
        share_5h=40.0, share_day=1.5, week_limit=100.0
    )
    assert brake.rest(settings) == time_rule.Rest(
        start=22, end=6, rest_days=frozenset({6}), holiday=frozenset({date(2026, 12, 25)})
    )
    settings.values |= {"times.legacy_window_start": 20, "times.legacy_window_end": 7}
    assert brake.rest(settings) == time_rule.Rest(
        start=20, end=7, rest_days=frozenset({5, 6}), holiday=frozenset({date(2026, 12, 25)})
    )


@pytest.mark.parametrize(("own", "start"), [(False, 22), (True, 20)])
def test_the_legacy_window_moves_release_and_day(tmp_path, monkeypatch, own, start):
    """Own hours 20–7: legacy runs from 20:00 and the daily share starts there, in the state
    file as in the release; without them both follow the quiet window 22–6."""
    hours = {"times.legacy_window_start": 20, "times.legacy_window_end": 7} if own else {}
    settings = _Settings(hours, work_dir=tmp_path)
    evening = WEDNESDAY.replace(hour=start)
    now = [evening - timedelta(minutes=1)]
    monkeypatch.setattr(clock, "now", lambda: now[0])
    legacy = [_session(os.getpid(), CATEGORY.LEGACY)]
    monkeypatch.setattr(ai_ledger, "run_end", lambda work_dir: legacy)
    reset = WEDNESDAY + 3 * DAY
    _session_reports(settings, _reported(LONG, 10.0, reset), category=CATEGORY.LEGACY)
    assert brake.read(tmp_path).day == date(2026, 12, 15)
    assert quota_brake.may_launch(settings, CATEGORY.LEGACY, 10, None).until == evening
    now[0] = evening
    assert quota_brake.may_launch(settings, CATEGORY.LEGACY, 10, None) == YES
    _session_reports(settings, _reported(LONG, 12.0, reset), category=CATEGORY.LEGACY)
    assert brake.read(tmp_path).day == date(2026, 12, 16)
    assert quota_brake.may_launch(settings, CATEGORY.LEGACY, 10, None).until == evening + DAY


_FREE_DAYS = {
    "de": ("an Ruhetagen", "an den freien Tagen der Archivzeit"),
    "en": ("on rest days", "on the free days set for archived cases"),
    "en_gb": ("on rest days", "on the free days set for archived cases"),
    "es": ("en días de reposo", "en los días libres de los casos archivados"),
}


@pytest.mark.parametrize(
    ("language", "days"),
    [
        ("de", "an den freien Tagen der Archivzeit"),
        ("en", "on the free days set for archived cases"),
        ("en_gb", "on the free days set for archived cases"),
        ("es", "en sus días libres"),
    ],
)
def test_the_command_names_the_free_days_with_own_hours(language, days):
    """The line only appears with hours of their own; then the free days apply."""
    catalog.use(language)
    try:
        line = wording.text("quota_brake.command.legacy_window", start=20, end=7)
    finally:
        catalog.use("en")
    assert line.endswith(days) and "20:00" in line and "7:00" in line


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("own", [False, True])
def test_the_reason_names_the_days_that_apply(tmp_path, monkeypatch, language, own):
    """Own hours: the free days of legacy cases, not the rest days, which in energy saving mode are
    all seven. The display gives the same reason."""
    values = {
        "times.legacy_window_start": 20,
        "times.legacy_window_end": 7,
        "times.rest_days": [0, 1, 2, 3, 4, 5, 6],
    }
    settings = _Settings(values if own else {}, work_dir=tmp_path)
    monkeypatch.setattr(clock, "now", lambda: WEDNESDAY.replace(hour=12))
    monkeypatch.setattr(ai_ledger, "run_end", lambda work_dir: [])
    catalog.use(language)
    try:
        reason = quota_brake.may_launch(settings, CATEGORY.LEGACY, 10, None).reason
        assert _FREE_DAYS[language][own] in reason
        assert ("20:00" if own else "22:00") in reason
        assert reason in quota_brake.display(settings)
    finally:
        catalog.use("en")


# --- The calculator at the extension point and its reference --------------------------------


def test_the_module_directory_loads_the_brake():
    loaded = module_directory.calculator("brake")
    assert loaded is quota_brake.CALCULATOR
    assert loaded.name == "brake" and loaded.wording is wording.CATALOG
    assert loaded.may_launch is quota_brake.may_launch
    assert loaded.record is quota_brake.record and loaded.display is quota_brake.display
    assert loaded.check is quota_brake.check
    assert loaded.settings == defaults.SETTINGS
    (ai_quota,) = loaded.commands
    assert ai_quota.function is command.run and ai_quota.addon == "quota_brake"
    part, reason = module_directory.alone("quota_brake")
    assert part is quota_brake.CALCULATOR and reason is None


def test_settings_are_visible_with_their_limits():
    by_key = {setting.key: setting for setting in defaults.SETTINGS}
    assert set(by_key) == {
        "quota_brake.legacy_share_5h",
        "quota_brake.legacy_share_day",
        "quota_brake.legacy_week_limit",
    }
    assert not any(setting.hidden for setting in defaults.SETTINGS)
    share_5h = by_key["quota_brake.legacy_share_5h"]
    assert (share_5h.type, share_5h.default, share_5h.smallest, share_5h.largest) == (
        "figure",
        50,
        0,
        100,
    )
    share_day = by_key["quota_brake.legacy_share_day"]
    assert (share_day.type, share_day.default, share_day.smallest, share_day.largest) == (
        "decimal",
        2.0,
        0.0,
        100.0,
    )
    week = by_key["quota_brake.legacy_week_limit"]
    assert (week.type, week.default, week.smallest, week.largest) == ("figure", 80, 0, 100)


def test_shipped_reference_has_exactly_the_three_numbers():
    """The shipped reference of the brake has its three numbers and nothing else."""
    text = config_reference.place("quota_brake").read_text(encoding="utf-8")
    slip = json.loads(text)["quota_brake"]
    values = {key: value for key, value in slip.items() if not key.startswith("_")}
    assert values == {"legacy_share_5h": 50, "legacy_share_day": 2.0, "legacy_week_limit": 80}


# --- Levels ---------------------------------------------------------------------------------


def test_levels_of_the_brake(tmp_path, monkeypatch):
    """One bar per measured limit, shortest first, with the mark at which legacy stops; an
    expired one is empty, a rejected one without a level full."""
    now = WEDNESDAY + 12 * HOUR
    monkeypatch.setattr(clock, "now", lambda: now)
    settings = _Settings({}, work_dir=tmp_path)
    marks = brake.thresholds(settings)

    assert quota_brake.levels(settings) == ()

    brake.write(
        tmp_path,
        _state(_short(30.0, now + HOUR, measured=now), _long(61.5, now + DAY, measured=now)),
    )
    assert quota_brake.levels(settings) == (
        domain.QuotaLevel(
            label="Limit short", percent=30.0, legacy_mark=marks.share_5h, until=now + HOUR
        ),
        domain.QuotaLevel(
            label="Limit long", percent=61.5, legacy_mark=marks.week_limit, until=now + DAY
        ),
    )

    brake.write(
        tmp_path,
        _state(
            _short(90.0, now - HOUR, measured=now - 2 * HOUR),
            _long(None, now + DAY, measured=now, rejected=True),
        ),
    )
    short, long = quota_brake.levels(settings)
    assert (short.percent, short.until) == (0.0, None)
    assert (long.percent, long.until) == (100.0, now + DAY)

    brake.write(tmp_path, _state(_short(None, now + HOUR, measured=now)))
    assert quota_brake.levels(settings) == ()


def test_refusal_of_the_brake(tmp_path, monkeypatch):
    """Only while the provider rejects: neither a full limit nor an expired rejection counts."""
    now = WEDNESDAY + 12 * HOUR
    monkeypatch.setattr(clock, "now", lambda: now)
    settings = _Settings({}, work_dir=tmp_path)
    assert quota_brake.refusal(settings) == ""
    old = _long(None, now - HOUR, measured=now - DAY, rejected=True)
    brake.write(tmp_path, _state(_short(100.0, now + HOUR, measured=now), old))
    assert quota_brake.refusal(settings) == ""
    both = (
        _short(100.0, now + HOUR, measured=now, rejected=True),
        _long(None, now + 2 * HOUR, measured=now, rejected=True),
    )
    brake.write(tmp_path, _state(*both))
    until = brake.time_fact(now + 2 * HOUR, now)
    sentence = wording.text("quota_brake.display.rejects", time=until)
    assert quota_brake.refusal(settings) == sentence
    assert sentence in quota_brake.display(settings)


def test_a_single_limit_carries_the_lower_mark(tmp_path, monkeypatch):
    now = WEDNESDAY + 12 * HOUR
    monkeypatch.setattr(clock, "now", lambda: now)
    settings = _Settings({}, work_dir=tmp_path)
    marks = brake.thresholds(settings)
    brake.write(tmp_path, _state(_short(30.0, now + HOUR, measured=now)))
    (only,) = quota_brake.levels(settings)
    assert only.legacy_mark == min(marks.share_5h, marks.week_limit)


# --- Names of the limits in the display -----------------------------------------------------

_WEEK_TITLE = {
    "de": "Grenze Woche",
    "en": "Limit week",
    "en_gb": "Limit week",
    "es": "Límite semanal",
}


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_week_limit_is_named_in_the_set_language(tmp_path, monkeypatch, language):
    """The bars and the sentences show the same translated name; the stored key stays `week`,
    and a name the brake does not know stays as reported."""
    now = WEDNESDAY + 12 * HOUR
    monkeypatch.setattr(clock, "now", lambda: now)
    catalog.use(language)
    settings = _Settings({}, work_dir=tmp_path)
    limits = {
        "week": _long(100.0, now + DAY, measured=now),
        "opus_week": _limit(30.0, now + HOUR, measured=now, length=FIVE_HOURS),
    }
    brake.write(tmp_path, brake.State(limits=limits, day=None, legacy_used=0.0, series=None))

    unknown, week = (level.label for level in quota_brake.levels(settings))
    assert week == _WEEK_TITLE[language]
    assert unknown.endswith(" opus_week")

    shown = quota_brake.display(settings)
    assert f"- {week}" in shown
    assert f"- {unknown}" in shown
    reason = _decide(CATEGORY.LEGACY, brake.read(tmp_path), now).reason
    assert week in reason
    assert set(brake.read(tmp_path).limits) == {"week", "opus_week"}
