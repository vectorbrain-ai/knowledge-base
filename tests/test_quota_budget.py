"""Tests for the quota calculator `quota_budget`: the state file (survives a restart, unreadable
→ warning and written anew), recording the cost of a session, the day from the start of the time
window and the calendar month, the rules of the release with the special values -1 and 0, the
halt after a session without cost and its check message, the legacy window, the display, the
calculator at the extension point and its config reference.

Fixed times through `tests.environment.fake_clock`, the state file in `tmp_path`; no AI session,
no network.
"""

import dataclasses
import json
import logging
import re
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from tests.environment import fake_clock
from vbkb import domain
from vbkb.addons import quota_budget
from vbkb.addons.quota_budget import budget, command, defaults, wording
from vbkb.base import catalog, clock
from vbkb.config import config_reference, module_directory
from vbkb.rules import time_rule

CATEGORY = domain.AiCategory
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
# A Wednesday 23:00, inside the night window 22–6; Sunday is the rest day
WEDNESDAY_NIGHT = datetime(2026, 12, 16, 23, 0)
NIGHT = time_rule.Rest(start=22, end=6, rest_days=frozenset({6}), holiday=frozenset())
LANGUAGES = ("de", "en", "en_gb", "es")
YES = domain.AiRelease(allowed=True)
_JOB = domain.AiJob(task_type="update", text="hello")
_FAILED = domain.AiAnswer(error_type=next(iter(domain.AiErrorType)), reason="stopped")


@pytest.fixture(autouse=True)
def _english():
    catalog.use("en")


_DEFAULT_VALUES = {
    defaults.DAY_USD: 2.0,
    defaults.MONTH_USD: 20.0,
    defaults.LEGACY_SHARE_DAY: 50,
    defaults.LEGACY_MONTH_LIMIT: 80,
    "times.quiet_window_start": 22,
    "times.quiet_window_end": 6,
    "times.rest_days": [6],
    "times.holiday": [],
    "times.legacy_window_start": 0,
    "times.legacy_window_end": 0,
    "times.legacy_rest_days": [5, 6],
}


class _Settings:
    def __init__(self, values=None, *, work_dir=None):
        self.values = {**_DEFAULT_VALUES, **(values or {})}
        self.start = SimpleNamespace(work_dir=work_dir)

    def value(self, key):
        return self.values[key]


@pytest.fixture
def world(tmp_path, monkeypatch):
    """The calculator with the default settings, its clock at Wednesday 23:00."""
    the_clock = fake_clock.FakeClock(WEDNESDAY_NIGHT)
    monkeypatch.setattr(clock, "now", the_clock.now)
    return SimpleNamespace(clock=the_clock, settings=_Settings(work_dir=tmp_path), dir=tmp_path)


def _spend(world, cost, *, failed=False):
    answer = dataclasses.replace(_FAILED if failed else domain.AiAnswer(text=""), cost=cost)
    quota_budget.record(world.settings, _JOB, answer, clock.now())


def _may(world, category):
    return quota_budget.may_launch(world.settings, category, 10, None)


# --- Budget 2 $: legacy, requests, the next day ---------------------------------------------


def test_legacy_stops_at_half_requests_run_until_the_budget_then_nothing_until_the_next_day(world):
    _spend(world, 0.99)
    assert _may(world, CATEGORY.LEGACY).allowed
    _spend(world, 0.01)
    legacy = _may(world, CATEGORY.LEGACY)
    assert not legacy.allowed and legacy.reason
    assert legacy.until == datetime(2026, 12, 17, 22, 0)
    assert _may(world, CATEGORY.REQUEST).allowed
    assert _may(world, CATEGORY.MAINTENANCE).allowed
    _spend(world, 0.99)
    assert _may(world, CATEGORY.REQUEST).allowed
    _spend(world, 0.01)
    for category in CATEGORY:
        release = _may(world, category)
        assert not release.allowed, category
        assert release.until == datetime(2026, 12, 17, 22, 0)
        assert "$2.00" in release.reason
    world.clock.places(datetime(2026, 12, 17, 21, 59))
    assert not _may(world, CATEGORY.REQUEST).allowed
    world.clock.places(datetime(2026, 12, 17, 22, 0))
    for category in CATEGORY:
        assert _may(world, category).allowed, category


def test_the_day_changes_exactly_at_the_start_of_the_time_window(tmp_path):
    """Spent at 21:59 belongs to the day before; from 22:00 a new day starts at 0."""
    budget.record(tmp_path, 2.0, datetime(2026, 12, 17, 21, 59), 22)
    state = budget.read(tmp_path)
    assert state.day == date(2026, 12, 16)
    assert budget.spent_day(state, datetime(2026, 12, 17, 21, 59), 22) == 2.0
    assert budget.spent_day(state, datetime(2026, 12, 17, 22, 0), 22) == 0.0
    budget.record(tmp_path, 0.5, datetime(2026, 12, 17, 22, 0), 22)
    state = budget.read(tmp_path)
    assert (state.day, state.day_usd) == (date(2026, 12, 17), 0.5)
    assert state.month_usd == 2.5


def test_a_full_month_holds_everything_until_the_first_of_the_next_month(world):
    world.settings.values[defaults.DAY_USD] = -1
    world.settings.values[defaults.MONTH_USD] = 5.0
    _spend(world, 3.99)
    assert _may(world, CATEGORY.LEGACY).allowed  # 79.8 % < 80 %
    _spend(world, 0.01)
    legacy = _may(world, CATEGORY.LEGACY)
    assert not legacy.allowed and legacy.until == datetime(2027, 1, 1)
    assert _may(world, CATEGORY.REQUEST).allowed
    _spend(world, 1.0)
    for category in CATEGORY:
        release = _may(world, category)
        assert not release.allowed and release.until == datetime(2027, 1, 1), category
    world.clock.places(datetime(2026, 12, 31, 23, 59))
    assert not _may(world, CATEGORY.REQUEST).allowed
    world.clock.places(datetime(2027, 1, 1, 0, 0))
    assert _may(world, CATEGORY.REQUEST).allowed


def test_a_full_month_wins_over_a_full_day(tmp_path):
    state = budget.State(
        day=date(2026, 12, 16), day_usd=2.0, month=date(2026, 12, 1), month_usd=20.0
    )
    limits = budget.Budget(day_usd=2.0, month_usd=20.0, legacy_share_day=50, legacy_month_limit=80)
    release = budget.decide(CATEGORY.REQUEST, state, WEDNESDAY_NIGHT, limits, NIGHT)
    assert release.until == datetime(2027, 1, 1)


def test_minus_one_never_says_no_for_money(world):
    world.settings.values[defaults.DAY_USD] = -1
    world.settings.values[defaults.MONTH_USD] = -1
    _spend(world, 1000.0)
    for category in CATEGORY:
        assert _may(world, category).allowed, category


@pytest.mark.parametrize(("day", "month"), [(0, 20.0), (2.0, 0), (0, 0), (0, -1), (-1, 0)])
def test_zero_holds_everything_without_a_time(world, day, month):
    """Before anything is spent and before a used-up budget, which would name a time."""
    world.settings.values[defaults.DAY_USD] = day
    world.settings.values[defaults.MONTH_USD] = month
    no = domain.AiRelease(allowed=False, reason=wording.text("quota_budget.zero"))
    for cost in (None, 1000.0):
        for category in CATEGORY:
            assert _may(world, category) == no, category
        _spend(world, cost)
    assert _may(world, CATEGORY.REQUEST) == no


def test_legacy_outside_the_time_window_waits_for_its_start(world):
    world.clock.places(datetime(2026, 12, 16, 10, 0))
    release = _may(world, CATEGORY.LEGACY)
    assert not release.allowed and release.until == datetime(2026, 12, 16, 22, 0)
    assert "22:00" in release.reason
    assert _may(world, CATEGORY.REQUEST).allowed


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
        line = wording.text("quota_budget.command.legacy_window", start=20, end=7)
    finally:
        catalog.use("en")
    assert line.endswith(days) and "20:00" in line and "7:00" in line


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("own", [False, True])
def test_the_reason_names_the_days_that_apply(world, language, own):
    """Own hours: the free days of legacy cases, not the rest days, which in energy saving mode are
    all seven. The display gives the same reason."""
    if own:
        world.settings.values |= {
            "times.legacy_window_start": 20,
            "times.legacy_window_end": 7,
            "times.rest_days": [0, 1, 2, 3, 4, 5, 6],
        }
    world.clock.places(datetime(2026, 12, 16, 10, 0))
    catalog.use(language)
    try:
        reason = _may(world, CATEGORY.LEGACY).reason
        assert _FREE_DAYS[language][own] in reason
        assert ("20:00" if own else "22:00") in reason
        assert reason in quota_budget.display(world.settings)
    finally:
        catalog.use("en")


def test_a_failed_session_without_cost_does_not_touch_the_file(world):
    _spend(world, None, failed=True)
    assert not budget.path(world.dir).exists()
    _spend(world, 0.5)
    before = budget.path(world.dir).read_bytes()
    _spend(world, None, failed=True)
    assert budget.path(world.dir).read_bytes() == before


def test_a_successful_session_without_cost_keeps_the_sums_and_is_noted(world):
    _spend(world, 0.5)
    before = budget.read(world.dir)
    _spend(world, None)
    assert budget.read(world.dir) == dataclasses.replace(before, silent=True)


def test_the_state_survives_a_restart(world):
    _spend(world, 0.75)
    _spend(world, 0.5)
    text = json.loads(budget.path(world.dir).read_text(encoding="utf-8"))
    assert text == {
        "day": "2026-12-16",
        "day_usd": 1.25,
        "month": "2026-12",
        "month_usd": 1.25,
        "silent": False,
    }
    state = budget.read(world.dir)  # a new process reads only the file
    assert state == budget.State(
        day=date(2026, 12, 16), day_usd=1.25, month=date(2026, 12, 1), month_usd=1.25
    )
    assert not _may(world, CATEGORY.LEGACY).allowed


def test_small_costs_add_up_without_float_noise(tmp_path):
    for _ in range(10):
        budget.record(tmp_path, 0.1, WEDNESDAY_NIGHT, 22)
    assert budget.read(tmp_path).day_usd == 1.0


@pytest.mark.parametrize("content", ["{ broken", "[1, 2]", '{"day": "yesterday"}', '{"silent": 1}'])
def test_unreadable_state_warns_counts_as_empty_and_is_written_anew(world, caplog, content):
    budget.path(world.dir).write_text(content, encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert budget.read(world.dir) == budget.State()
    assert budget.FILE_NAME in caplog.text
    _spend(world, 0.5)
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        state = budget.read(world.dir)
    assert caplog.text == ""
    assert state.day_usd == 0.5 and state.month_usd == 0.5


def test_a_new_month_starts_at_zero(tmp_path):
    budget.record(tmp_path, 3.0, datetime(2026, 12, 31, 23, 0), 22)
    budget.record(tmp_path, 1.0, datetime(2027, 1, 1, 0, 30), 22)
    state = budget.read(tmp_path)
    assert (state.month, state.month_usd) == (date(2027, 1, 1), 1.0)
    assert (state.day, state.day_usd) == (date(2026, 12, 31), 4.0)  # same day from 22:00


def test_window_helpers_live_in_the_time_rule():
    assert time_rule.day_key(datetime(2026, 12, 17, 21, 59), 22) == date(2026, 12, 16)
    assert time_rule.day_key(datetime(2026, 12, 17, 22, 0), 22) == date(2026, 12, 17)
    assert time_rule.next_day(datetime(2026, 12, 17, 21, 59), 22) == datetime(2026, 12, 17, 22)
    assert time_rule.next_day(datetime(2026, 12, 17, 22, 0), 22) == datetime(2026, 12, 18, 22)
    assert time_rule.next_window_start(datetime(2026, 12, 16, 10, 30), NIGHT) == datetime(
        2026, 12, 16, 22
    )
    assert budget.next_month(datetime(2026, 12, 16, 23)) == datetime(2027, 1, 1)
    assert budget.next_month(datetime(2026, 2, 1, 0)) == datetime(2026, 3, 1)


# --- Halt after a session without cost ------------------------------------------------------


@pytest.mark.parametrize("cost", [None, 0.0])
def test_a_silent_session_halts_only_legacy(world, cost):
    assert _may(world, CATEGORY.LEGACY) == YES
    _spend(world, cost)
    no = _may(world, CATEGORY.LEGACY)
    assert no == domain.AiRelease(allowed=False, reason=wording.text("quota_budget.silent"))
    assert _may(world, CATEGORY.REQUEST) == YES
    assert _may(world, CATEGORY.MAINTENANCE) == YES
    assert no.reason in quota_budget.display(world.settings).splitlines()[-1]
    _spend(world, 0.01)
    assert _may(world, CATEGORY.LEGACY) == YES


def test_a_failed_session_neither_halts_nor_lifts_the_halt(world):
    _spend(world, None, failed=True)
    _spend(world, 0.0, failed=True)
    assert _may(world, CATEGORY.LEGACY) == YES
    _spend(world, None)
    _spend(world, 0.25, failed=True)
    assert budget.read(world.dir).day_usd == 0.25  # its cost counts all the same
    assert not _may(world, CATEGORY.LEGACY).allowed


def test_the_halt_comes_after_a_used_up_budget_and_before_the_window(world):
    _spend(world, None)
    world.clock.places(datetime(2026, 12, 16, 10, 0))
    no = _may(world, CATEGORY.LEGACY)
    assert no.until is None and no.reason == wording.text("quota_budget.silent")
    _spend(world, 2.0)
    _spend(world, None)
    assert _may(world, CATEGORY.LEGACY).until == datetime(2026, 12, 16, 22, 0)


def test_only_both_limits_at_minus_one_lift_the_halt(world):
    """Asked at the release, not noted at the session: a changed setting works at once."""
    _spend(world, None)
    check = quota_budget.CALCULATOR.check
    for day, month, halted in ((-1, 20.0, True), (2.0, -1, True), (-1, -1, False)):
        world.settings.values[defaults.DAY_USD] = day
        world.settings.values[defaults.MONTH_USD] = month
        assert _may(world, CATEGORY.LEGACY).allowed is not halted, (day, month)
        assert bool(check(world.settings)) is halted, (day, month)


def test_check_reports_the_halt_and_falls_silent(world):
    check = quota_budget.CALCULATOR.check
    assert list(check(world.settings)) == []
    _spend(world, None)
    assert list(check(world.settings)) == [
        domain.CheckFinding(
            text=wording.text("quota_budget.check.silent"), severity=domain.Severity.FAULT
        )
    ]
    _spend(world, None, failed=True)
    assert len(check(world.settings)) == 1
    _spend(world, 0.01)
    assert list(check(world.settings)) == []


def test_check_is_quiet_while_a_limit_of_zero_holds_everything(world):
    _spend(world, None)
    world.settings.values[defaults.DAY_USD] = 0
    assert list(quota_budget.CALCULATOR.check(world.settings)) == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_check_message_names_minus_one(language):
    assert "-1" in wording.CATALOG.per_language[language]["quota_budget.check.silent"]


def test_a_state_file_without_the_field_does_not_halt(tmp_path):
    budget.write(tmp_path, budget.State(silent=True))
    assert budget.read(tmp_path).silent
    path = budget.path(tmp_path)
    content = json.loads(path.read_text(encoding="utf-8"))
    content.pop("silent")
    path.write_text(json.dumps(content), encoding="utf-8")
    assert budget.read(tmp_path) == budget.State()


# --- Display ----------------------------------------------------------------------------------


def test_display_names_today_the_month_and_whether_legacy_runs(world):
    _spend(world, 0.5)
    text = quota_budget.display(world.settings)
    assert "Today: $0.50 of $2.00" in text
    assert "This month: $0.50 of $20.00" in text
    assert wording.text("quota_budget.display.legacy_runs") in text
    _spend(world, 0.5)
    text = quota_budget.display(world.settings)
    assert "until Thu 22:00" in text or "until 22:00" in text
    assert "$1.00" in text


def test_display_says_unlimited_for_minus_one(world):
    world.settings.values[defaults.DAY_USD] = -1
    world.settings.values[defaults.MONTH_USD] = -1
    _spend(world, 3.0)
    text = quota_budget.display(world.settings)
    assert "Today: $3.00, no limit" in text
    assert "This month: $3.00, no limit" in text


def test_display_shows_the_amount_for_zero(world):
    world.settings.values[defaults.DAY_USD] = 0
    text = quota_budget.display(world.settings)
    assert "Today: $0.00 of $0.00" in text
    assert wording.text("quota_budget.zero") in text


@pytest.mark.parametrize("language", LANGUAGES)
def test_display_in_every_language_with_two_decimals(world, language):
    catalog.use(language)
    _spend(world, 1.5)
    text = quota_budget.display(world.settings)
    assert "1.50" in text and "2.00" in text and "20.00" in text
    catalog.use("en")


# --- The calculator at the extension point and its reference ----------------------------------


def test_budget_and_rest_from_the_settings():
    settings = _Settings({"times.holiday": ["2026-12-25"], defaults.DAY_USD: 3})
    assert budget.budget(settings) == budget.Budget(
        day_usd=3.0, month_usd=20.0, legacy_share_day=50.0, legacy_month_limit=80.0
    )
    assert budget.rest(settings) == time_rule.Rest(
        start=22, end=6, rest_days=frozenset({6}), holiday=frozenset({date(2026, 12, 25)})
    )
    settings.values |= {"times.legacy_window_start": 20, "times.legacy_window_end": 7}
    assert budget.rest(settings) == time_rule.Rest(
        start=20, end=7, rest_days=frozenset({5, 6}), holiday=frozenset({date(2026, 12, 25)})
    )


@pytest.mark.parametrize(("own", "start"), [(False, 22), (True, 20)])
def test_the_legacy_window_moves_release_and_day(world, own, start):
    """Own hours 20–7: legacy runs from 20:00 and the day of the budget starts there, in the
    state file as in the release; without them both follow the quiet window 22–6."""
    if own:
        world.settings.values |= {"times.legacy_window_start": 20, "times.legacy_window_end": 7}
    evening = datetime(2026, 12, 16, start, 0)
    world.clock.places(evening - timedelta(minutes=1))
    _spend(world, 0.5)
    assert budget.read(world.dir).day == date(2026, 12, 15)
    assert _may(world, CATEGORY.LEGACY).until == evening
    world.clock.places(evening)
    assert _may(world, CATEGORY.LEGACY) == YES
    _spend(world, 1.0)
    state = budget.read(world.dir)
    assert (state.day, state.day_usd) == (date(2026, 12, 16), 1.0)
    assert _may(world, CATEGORY.LEGACY).until == evening + DAY


def test_the_module_directory_loads_the_budget():
    loaded = module_directory.calculator("budget")
    assert loaded is quota_budget.CALCULATOR
    assert loaded.name == "budget" and loaded.wording is wording.CATALOG
    assert loaded.may_launch is quota_budget.may_launch
    assert loaded.record is quota_budget.record and loaded.display is quota_budget.display
    assert loaded.check is quota_budget.check
    assert loaded.settings == defaults.SETTINGS
    (ai_quota,) = loaded.commands
    assert ai_quota.function is command.run and ai_quota.addon == "quota_budget"


def test_settings_are_visible_with_their_limits():
    by_key = {setting.key: setting for setting in defaults.SETTINGS}
    assert {
        key: (s.type, s.default, s.smallest, s.largest, s.also_allowed) for key, s in by_key.items()
    } == {
        "quota_budget.day_usd": ("decimal", 2.0, 0.0, None, (-1,)),
        "quota_budget.month_usd": ("decimal", 20.0, 0.0, None, (-1,)),
        "quota_budget.legacy_share_day": ("figure", 50, 0, 100, ()),
        "quota_budget.legacy_month_limit": ("figure", 80, 0, 100, ()),
    }
    assert not any(setting.hidden for setting in defaults.SETTINGS)


def test_shipped_reference_has_exactly_the_four_numbers():
    text = config_reference.place("quota_budget").read_text(encoding="utf-8")
    slip = json.loads(text)["quota_budget"]
    values = {key: value for key, value in slip.items() if not key.startswith("_")}
    assert values == {
        "day_usd": 2.0,
        "month_usd": 20.0,
        "legacy_share_day": 50,
        "legacy_month_limit": 80,
    }


def test_texts_in_all_four_languages():
    keys = {lang: set(wording.CATALOG.keys(lang)) for lang in LANGUAGES}
    assert "quota_budget.display.title" in keys["en"]
    assert all(keys[lang] == keys["en"] for lang in LANGUAGES)
    own = re.compile(r"((config|admin\.\w+)\.)?quota_budget\.")
    assert all(own.match(key) for key in keys["en"])


@pytest.mark.parametrize(
    ("language", "initial_fill"),
    [
        ("de", "erstbefüllung"),
        ("en", "initial fill"),
        ("en_gb", "initial fill"),
        ("es", "carga inicial"),
    ],
)
def test_no_text_names_the_initial_fill(language, initial_fill):
    """Only resting cases run as `legacy`; the initial fill of an active case is not held back."""
    texts = wording.CATALOG.per_language[language]
    assert [key for key, text in texts.items() if initial_fill in text.lower()] == []


# --- Levels ---------------------------------------------------------------------------------


def test_levels_of_the_budget(world):
    """Day and month as bars with the mark at which legacy stops; without a limit no bar."""
    _spend(world, 0.5)
    assert quota_budget.levels(world.settings) == (
        domain.QuotaLevel(
            label="Today: $0.50 of $2.00",
            percent=25.0,
            legacy_mark=50.0,
            until=datetime(2026, 12, 17, 22, 0),
        ),
        domain.QuotaLevel(
            label="This month: $0.50 of $20.00",
            percent=2.5,
            legacy_mark=80.0,
            until=datetime(2027, 1, 1),
        ),
    )

    world.settings.values[defaults.DAY_USD] = -1.0
    assert [level.percent for level in quota_budget.levels(world.settings)] == [2.5]
    world.settings.values[defaults.MONTH_USD] = -1.0
    assert quota_budget.levels(world.settings) == ()


def test_refusal_of_the_budget(world):
    """The provider's word is not known here; what stops every session is a budget used up."""
    _spend(world, 1.5)
    assert quota_budget.refusal(world.settings) == ""  # stops legacy only
    _spend(world, 0.5)
    release = quota_budget.may_launch(world.settings, domain.AiCategory.REQUEST, 0, None)
    assert not release.allowed and release.reason
    assert quota_budget.refusal(world.settings) == release.reason


def test_a_budget_of_zero_is_a_full_bar_without_a_time(world):
    world.settings.values[defaults.DAY_USD] = 0.0
    day, _ = quota_budget.levels(world.settings)
    assert (day.percent, day.until) == (100.0, None)
