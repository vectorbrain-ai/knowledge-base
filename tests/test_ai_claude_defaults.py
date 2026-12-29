"""Tests for `addons.ai_claude.defaults`: keys of the connector, model and effort per task
type, state of the login.

Cases: model and effort per task type from the config, Opus as the default everywhere, the
model switchable per task type, the effort settable separately, an unknown task type is a
programming error, the defaults of single task types, the model of the "Hallo" in the log, and
the state of the login.
"""

from datetime import date

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons.ai_claude import defaults
from vbkb.config import registry, settings

Choice = defaults.ModelChoice


def _round(tmp_path, config=None):
    locations = test_locations.fresh_locations(tmp_path, config=config, example=False)
    return settings.for_round(settings.start(locations.config), addons=defaults.SETTINGS)


def test_keys_under_ai_claude_and_accepted_by_the_registry():
    entries = registry.entries(defaults.SETTINGS)
    own = {e.key for e in defaults.SETTINGS}
    assert all(name.startswith("ai_claude.") for name in own)
    assert own <= set(entries)
    assert not own & set(registry.ENTRIES)
    assert {
        "ai_claude.token_create",
        "ai_claude.token_valid_days",
        "ai_claude.token_early_warning_days",
        "ai_claude.login_account",
        "ai_claude.initial_fill.model",
        "ai_claude.initial_fill.effort",
    } <= own


def test_task_types_are_the_core_steps_and_the_hello():
    expected = {s.value for s in domain.AiStep} | {"hello", "check", "inquiry"}
    assert expected == set(defaults.SETTING_FROM)


@pytest.mark.parametrize(
    ("task_type", "choice"),
    [
        ("initial_fill", Choice("sonnet", "low")),
        ("update", Choice("opus", "high")),
        ("refill", Choice("sonnet", "low")),
        ("key_facts", Choice("sonnet", "medium")),
        ("parties", Choice("sonnet", "medium")),
        ("findings", Choice("sonnet", "low")),
        ("calibration", Choice("sonnet", "medium")),
        ("documents", Choice("claude-haiku-5-5", "low")),
        ("hello", Choice("sonnet", "low")),
        ("check", Choice("opus", "medium")),
    ],
)
def test_defaults_per_task_type(tmp_path, task_type, choice):
    """The measured defaults: initial fill Sonnet/low, key facts and parties Sonnet/medium,
    keywords and facts per document Haiku 5.5/low; update large/high,
    calibration medium/medium; refill and "hello" like the initial fill."""
    assert defaults.model(_round(tmp_path), task_type) == choice


def test_model_can_be_changed_per_task_type(tmp_path):
    """The update can be set cheaper, the initial fill stays."""
    round_ = _round(tmp_path, {"ai_claude": {"update": {"model": "sonnet"}}})
    assert defaults.model(round_, "update") == Choice("sonnet", "high")
    assert defaults.model(round_, "initial_fill") == Choice("sonnet", "low")


def test_effort_is_separately_configurable(tmp_path):
    round_ = _round(tmp_path, {"ai_claude": {"parties": {"effort": "low"}}})
    assert defaults.model(round_, "parties") == Choice("sonnet", "low")
    assert defaults.model(round_, "key_facts") == Choice("sonnet", "medium")


def test_hello_follows_the_model_of_the_dossier_work(tmp_path):
    round_ = _round(tmp_path, {"ai_claude": {"initial_fill": {"model": "different"}}})
    assert defaults.model(round_, "hello").model == "different"


@pytest.mark.parametrize("task_type", ["not-a-task", "", "Erstbefuellung", "hub"])
def test_unknown_task_type_is_a_programming_error(tmp_path, task_type):
    with pytest.raises(ValueError, match="unknown task type"):
        defaults.model(_round(tmp_path), task_type)


def test_with_tools_only_the_dossier_session():
    assert defaults.WITH_TOOL == {"initial_fill", "update", "refill"}


# --- Login ----------------------------------------------------------------------------------


def test_token_state_valid_one_year_and_warning_thirty_days_before(tmp_path):
    round_ = _round(tmp_path, {"ai_claude": {"token_create": "2026-01-15"}})
    until = date(2027, 1, 15)
    assert defaults.token_state(round_, date(2026, 12, 15)) == defaults.TokenState(until, False)
    assert defaults.token_state(round_, date(2026, 12, 16)) == defaults.TokenState(until, True)
    assert defaults.token_state(round_, date(2027, 2, 1)).warning is True


def test_token_state_is_configurable(tmp_path):
    round_ = _round(
        tmp_path,
        {
            "ai_claude": {
                "token_create": "2026-12-01",
                "token_valid_days": 10,
                "token_early_warning_days": 0,
            }
        },
    )
    state = defaults.token_state(round_, date(2026, 12, 10))
    assert state == defaults.TokenState(date(2026, 12, 11), False)


@pytest.mark.parametrize("value", ["", "  ", "15.01.2026", "2026-13-01", "tomorrow", "20260115"])
def test_token_state_without_or_with_nonsensical_date_gives_nothing(tmp_path, value):
    round_ = _round(tmp_path, {"ai_claude": {"token_create": value}})
    assert defaults.token_state(round_, date(2026, 12, 10)) is None


def test_nonsensical_validity_fails_the_round(tmp_path):
    """An impossible value is a failed check, not a default."""
    with pytest.raises(domain.RunImpossible, match="token_valid_days"):
        _round(tmp_path, {"ai_claude": {"token_valid_days": 0}})


# Settings of the quota calculators that once lived in the connector (the calculators bring their
# own now).
QUOTA_KEYS = (
    "planner",
    "legacy_share_5h",
    "legacy_share_day",
    "legacy_week_limit",
    "reserve_5h",
    "buffer",
    "learning_week",
    "reserve_week_start",
    "minimum_line",
    "deviation_factor",
    "reset_at_most_5h",
    "reset_at_most_week",
)


def test_no_quota_settings_in_the_connector():
    """The connector keeps only its own settings: no planner switch, no brake numbers, no planner
    values or start values — and nothing hidden."""
    own = {e.key.removeprefix("ai_claude.") for e in defaults.SETTINGS}
    assert not own & set(QUOTA_KEYS)
    assert not [key for key in own if ".baseline_" in key or ".per_100kb_" in key]
    assert not [e.key for e in defaults.SETTINGS if e.hidden]
    for name in ("PLANNER", "_PLANNER", "LEGACY_SHARE_5H", "LEGACY_SHARE_DAY", "LEGACY_WEEK_LIMIT"):
        assert not hasattr(defaults, name), name
