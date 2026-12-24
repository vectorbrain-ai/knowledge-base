"""Tests for loading the AI connector in the entry point and the test connector `example`.

The entry point loads the connector that `ai.connector` names, as `vbkb.addons.ai_<name>`, and
passes it on explicitly. If it cannot be loaded, "AI switched off" applies, with the reason
in the log.
"""

import logging
import types
from datetime import datetime

import pytest

from tests import addon_example, connector_example, quota_example
from tests.environment import locations as test_locations
from vbkb import cli, domain
from vbkb.config import module_directory, settings
from vbkb.storage import ledger


def _was_read(caplog) -> str:
    return "\n".join(r.getMessage() for r in caplog.records)


# --- Loading in the entry point --------------------------------------------------------------


def test_loads_the_named_connector_by_its_name():
    with connector_example.mounted():
        loaded = cli.ai_connector("example")
    assert loaded is connector_example.CONNECTOR
    assert loaded.name == "example"


def test_empty_name_means_ai_switched_off(caplog):
    with caplog.at_level(logging.INFO, logger="vbkb"):
        assert cli.ai_connector("") is None
    assert "AI disabled" in _was_read(caplog)
    assert "ai.connector" in _was_read(caplog)


def test_missing_connector_is_ai_switched_off_with_reason(caplog):
    """No crash: the reason is in the log."""
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert cli.ai_connector("gives_not") is None
    text = _was_read(caplog)
    assert "AI disabled" in text and "gives_not" in text
    assert "vbkb.addons.ai_gives_not" in text


@pytest.mark.parametrize("name", ["../foreign", "Gross", "mit point.x", "a-b"])
def test_invalid_name_is_not_loaded(caplog, name):
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert cli.ai_connector(name) is None
    assert "AI disabled" in _was_read(caplog)


def test_broken_connector_shuts_down_only_the_ai(caplog):
    """A broken module file shuts down only the module, the core runs."""

    class Broken(types.ModuleType):
        def __getattr__(self, name):
            raise RuntimeError("beim Laden kaputt")

    with connector_example.mounted(Broken(connector_example.MODULE)):
        with caplog.at_level(logging.WARNING, logger="vbkb"):
            assert cli.ai_connector("example") is None
    assert "AI disabled" in _was_read(caplog) and "beim Laden kaputt" in _was_read(caplog)


def test_module_without_connector_is_ai_switched_off(caplog):
    with connector_example.mounted(types.ModuleType("empty")):
        with caplog.at_level(logging.WARNING, logger="vbkb"):
            assert cli.ai_connector("example") is None
    assert "AI disabled" in _was_read(caplog) and "CONNECTOR" in _was_read(caplog)


def test_blocked_module_is_ai_switched_off(caplog):
    """If Python does not let the module load, the same applies as for a missing one."""
    with connector_example.mounted(None):
        with caplog.at_level(logging.WARNING, logger="vbkb"):
            assert cli.ai_connector("example") is None
    assert "AI disabled" in _was_read(caplog)


# --- The test connector ----------------------------------------------------------------------


@pytest.fixture
def round_(tmp_path):
    locations = test_locations.fresh_locations(
        tmp_path, config={"ai_example": {"answer": "aus der Anpassung"}}, example=False
    )
    start = settings.start(locations.config)
    state = settings.for_round(start, addons=connector_example.SETTINGS)
    yield state
    ledger.close(ledger.open_ledger(start.log_folder))


JOB = domain.AiJob(task_type="key_facts", text="Lies die Unterlagen.")


def test_says_yes(round_):
    release = connector_example.CONNECTOR.may_launch(
        round_, domain.AiCategory.MAINTENANCE, 120, None
    )
    assert release == domain.AiRelease(allowed=True)


def test_says_no_as_configured_until_time_of_day_or_without(round_):
    until = datetime(2026, 12, 10, 19, 0)
    no = connector_example.connector(no=True, until=until, reason="full")
    assert no.may_launch(round_, domain.AiCategory.REQUEST, 1, None) == domain.AiRelease(
        allowed=False, until=until, reason="full"
    )
    without = connector_example.connector(no=True).may_launch(
        round_, domain.AiCategory.LEGACY, 1, None
    )
    assert without.allowed is False and without.until is None and without.reason


def test_answers_from_the_config_or_the_default(round_):
    assert connector_example.CONNECTOR.launch(round_, JOB) == domain.AiAnswer(
        text="aus der Anpassung"
    )
    preset = connector_example.connector(answer='{"location": "Nord"}')
    assert preset.launch(round_, JOB).text == '{"location": "Nord"}'


@pytest.mark.parametrize("error_type", list(domain.AiErrorType))
def test_fails_with_the_given_failure_kind(round_, error_type):
    answer = connector_example.connector(error_type=error_type).launch(round_, JOB)
    assert answer.text is None and answer.error_type is error_type and answer.reason


def test_notes_every_start_in_its_table(round_):
    """As a connector notes its consumption: one row per start in its own table."""
    connector_example.CONNECTOR.launch(round_, JOB)
    connector_example.connector(error_type=domain.AiErrorType.QUOTA).launch(round_, JOB)
    book = ledger.open_ledger(round_.start.log_folder, tables=[connector_example.CALLS])
    lines = [dict(z.values) for z in ledger.addon_lines(book, connector_example.CALLS)]
    assert [(z["task_type"], z["result"]) for z in lines] == [
        ("key_facts", "ok"),
        ("key_facts", "quota"),
    ]


def test_fixed_display(round_):
    assert connector_example.CONNECTOR.display(round_) == connector_example.DISPLAY


# --- Fourth call `check` ---------------------------------------------------------------------


def test_check_by_default_reports_nothing(round_):
    """A connector without deadlines reports nothing: an empty list."""
    assert list(connector_example.CONNECTOR.check(round_)) == []


@pytest.mark.parametrize("severity", [domain.Severity.WARNING, domain.Severity.FAULT])
def test_check_by_default_one_warning_or_one_fault(round_, severity):
    notices = list(connector_example.connector(notice=severity).check(round_))
    assert notices == [
        domain.CheckFinding(text=connector_example.NOTICE_TEXT[severity], severity=severity)
    ]


def test_connector_without_check_is_complete():
    """`check` is optional: a connector without the fourth call has nothing to report."""
    without = domain.AiConnector(
        name="without",
        may_launch=lambda e, k, g, t: domain.AiRelease(allowed=True),
        launch=lambda e, a: domain.AiAnswer(text="ok"),
        display=lambda e: "",
    )
    assert without.check is None


# --- Commands come from the quota calculator ------------------------------------------------


def test_connector_brings_neither_commands_nor_may_launch_nor_display():
    """A connector needs only `launch`; `may_launch` and `display` come from the calculator."""
    plain = domain.AiConnector(name="plain", launch=lambda e, a: domain.AiAnswer(text="ok"))
    assert plain.may_launch is None and plain.display is None
    assert not hasattr(plain, "commands")


def test_new_fields_are_optional_and_empty():
    """`cost` and `calculated_cost` of the answer are unknown, a connector recommends no
    calculator and asks nothing unless it says so — the test connector brings none of them."""
    answer = domain.AiAnswer(text="x")
    assert answer.cost is None and answer.calculated_cost is None
    assert connector_example.CONNECTOR.quota == ""
    assert connector_example.CONNECTOR.questions is None


def _directory(tmp_path, enabled, calculator: domain.QuotaCalculator):
    return module_directory.directory(
        enabled,
        "example",
        "example",
        tmp_path / "work_dir",
        ai_load=lambda name: connector_example.CONNECTOR,
        quota_load=lambda name: calculator,
    )


def test_command_of_the_calculator_is_in_the_directory_before_the_add_ons(tmp_path):
    with addon_example.mounted():
        directory = _directory(tmp_path, [addon_example.ADDON], quota_example.CALCULATOR)
    assert [c.name for c in directory.commands] == [quota_example.COMMAND, addon_example.COMMAND]
    assert directory.findings == ()


def test_add_on_with_the_command_name_of_the_calculator_drops_out_like_two_add_ons(tmp_path):
    same = quota_example.calculator(command=addon_example.COMMAND)
    with addon_example.mounted():
        directory = _directory(tmp_path, [addon_example.ADDON], same)
    assert directory.connector is not None and directory.addons == ()
    assert [c.name for c in directory.commands] == [addon_example.COMMAND]
    (finding,) = directory.findings
    assert "already belongs to the add-on quota_example" in finding.text


def test_calculator_with_a_core_command_name_is_ai_switched_off(tmp_path):
    directory = _directory(tmp_path, [], quota_example.calculator(command="set"))
    assert directory.connector is None and directory.commands == ()
    (finding,) = directory.findings
    assert "already belongs to the core" in finding.text
