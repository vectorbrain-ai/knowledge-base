"""Tests for `addons.ai_claude.check`: the fourth call of the Claude connector.

It reports when the AI will soon stop running (program or login missing, login about to expire,
expired). The login lies here in a test folder (`ai_claude.folder`); each case sets the login
environment itself. No `claude` call.
"""

from datetime import datetime
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.addons import ai_claude
from vbkb.addons.ai_claude import check, defaults
from vbkb.base import catalog, clock, processes
from vbkb.config import settings

SEVERITY = domain.Severity
TODAY = datetime(2026, 7, 3, 7, 45)
ENVIRONMENT = "CLAUDE_CODE_OAUTH_TOKEN"


@pytest.fixture(autouse=True)
def _clock_and_login(monkeypatch):
    FakeClock(TODAY).insert(monkeypatch, clock, monotonic=None, sleep=None)
    monkeypatch.setenv(ENVIRONMENT, "geheimes-token")


def _round(tmp_path: Path, claude: dict | None = None):
    folder = tmp_path / "user" / ".claude"
    folder.mkdir(parents=True, exist_ok=True)
    program = tmp_path / "bin" / "claude"
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_text("", encoding="utf-8")
    values = {"program": str(program), "folder": str(folder), **(claude or {})}
    locations = test_locations.fresh_locations(
        tmp_path / "world", config={"ai_claude": values}, example=False
    )
    start = settings.start(locations.config)
    return settings.for_round(start, addons=ai_claude.CONNECTOR.settings), folder


# --- Interface -------------------------------------------------------------------------------


def test_connector_has_the_fourth_call():
    assert ai_claude.CONNECTOR.check is check.check
    assert check.FOLDER in {e.key for e in ai_claude.CONNECTOR.settings}


def test_default_of_the_folder():
    """The location depends on the system (under Linux `%USERPROFILE%` does not exist and would
    stay literal): every system has its row, the own one is the default."""
    assert check.DEFAULTS_BY_SYSTEM["windows"] == {check.FOLDER: "%USERPROFILE%/.claude"}
    assert check.DEFAULTS_BY_SYSTEM["linux"] == {check.FOLDER: "%HOME%/.claude"}
    assert set(check.DEFAULTS_BY_SYSTEM) == set(processes.DEFAULTS_BY_SYSTEM)
    (setting,) = check.SETTINGS
    assert setting.key == check.FOLDER
    assert setting.type == "path"
    assert setting.default == check.DEFAULTS_BY_SYSTEM[processes.SYSTEM][check.FOLDER]
    assert dict(setting.by_system) == {
        system: row[check.FOLDER] for system, row in check.DEFAULTS_BY_SYSTEM.items()
    }


def test_default_of_the_program():
    """Under Linux the installer of Claude puts it in `~/.local/bin`, which is not in the search
    path of a systemd user service — so the default there is the full path; under Windows the
    name, searched in the search path."""
    (setting,) = [e for e in defaults.SETTINGS if e.key == defaults.PROGRAM]
    assert defaults.PROGRAM == "ai_claude.program"
    assert setting.type == "path"
    assert dict(setting.by_system) == {
        "windows": "claude",
        "linux": "%HOME%/.local/bin/claude",
    }
    assert setting.default == setting.by_system[processes.SYSTEM]


def test_missing_program_is_a_fault_naming_the_setting(tmp_path):
    """Not found, `claude` cannot start a single session: fault, with the setting and the value —
    the same search as at the start (`processes.program_find`)."""
    missing = tmp_path / "nowhere" / "claude"
    round_, _ = _round(tmp_path, {"program": str(missing), "token_create": "2026-01-10"})
    (finding,) = check.check(round_)
    assert finding.severity is SEVERITY.FAULT
    assert "ai_claude.program" in finding.text and str(missing) in finding.text


def test_program_found_reports_nothing(tmp_path):
    round_, _ = _round(tmp_path, {"token_create": "2026-01-10"})
    assert check.check(round_) == ()


@pytest.mark.parametrize(
    ("system", "present", "absent"),
    [
        ("windows", "setx CLAUDE_CODE_OAUTH_TOKEN", "environment.d"),
        ("linux", "~/.config/environment.d/", "setx"),
    ],
)
def test_new_login_names_the_way_of_the_system(tmp_path, monkeypatch, system, present, absent):
    """How the token is adopted depends on the system: `setx` only under Windows; under Linux the
    systemd user manager reads it from `~/.config/environment.d/` after `daemon-reexec`, and the
    running services only see it after a restart (tried on Ubuntu LTS)."""
    monkeypatch.setattr(processes, "SYSTEM", system)
    monkeypatch.delenv(ENVIRONMENT)
    round_, _ = _round(tmp_path)
    for language in catalog.languages():
        catalog.use(language)
        (finding,) = check.check(round_)
        assert present in finding.text and absent not in finding.text, (language, finding.text)
        if system == "linux":
            assert "systemctl --user daemon-reexec" in finding.text, language
            # The patterns also hit the units of every area (`vbkb-service-<Area>`).
            restart = "systemctl --user restart 'vbkb-service*.service' 'vbkb-ai*.service'"
            assert restart in finding.text, language


def test_everything_in_order_reports_nothing(tmp_path):
    round_, _ = _round(tmp_path, {"token_create": "2026-01-10"})
    assert check.check(round_) == ()


def test_messages_in_english(tmp_path, monkeypatch):
    monkeypatch.delenv(ENVIRONMENT)
    round_, _ = _round(tmp_path, {"login_account": "ki@firma.test"})
    catalog.use("en")
    (finding,) = check.check(round_)
    assert finding.text.startswith("AI login missing on this computer")
    assert "(account ki@firma.test)" in finding.text and "YYYY-MM-DD" in finding.text


# --- Login -----------------------------------------------------------------------------------


def test_missing_login_is_a_fault(tmp_path, monkeypatch):
    monkeypatch.delenv(ENVIRONMENT)
    round_, folder = _round(tmp_path, {"login_account": "ki@firma.test"})
    (finding,) = check.check(round_)
    assert finding.severity is SEVERITY.FAULT
    assert finding.text.startswith("Anmeldung der KI fehlt auf diesem Rechner")
    assert "claude setup-token" in finding.text and "ki@firma.test" in finding.text


def test_empty_environment_counts_as_none(tmp_path, monkeypatch):
    monkeypatch.setenv(ENVIRONMENT, "  ")
    round_, _ = _round(tmp_path)
    assert [b.severity for b in check.check(round_)] == [SEVERITY.FAULT]


def test_login_file_in_claude_folder_suffices(tmp_path, monkeypatch):
    monkeypatch.delenv(ENVIRONMENT)
    round_, folder = _round(tmp_path)
    (folder / ".credentials.json").write_text("{}", encoding="utf-8")
    assert check.check(round_) == ()


def test_login_about_to_expire_is_a_warning_with_date(tmp_path):
    """In fewer than `token_early_warning_days` (default 30) the login expires: warning with the
    expiry date (day of the login plus 365 days)."""
    round_, _ = _round(tmp_path, {"token_create": "2025-07-20"})
    (finding,) = check.check(round_)
    assert finding.severity is SEVERITY.WARNING
    assert finding.text.startswith("Anmeldung der KI läuft am 2026-07-20 ab (noch 17 Tage)")


def test_early_warning_is_configurable(tmp_path):
    round_, _ = _round(tmp_path, {"token_create": "2025-07-20", "token_early_warning_days": 10})
    assert check.check(round_) == ()


def test_expired_login_is_a_fault(tmp_path):
    for day in ("2025-07-03", "2025-01-01"):
        round_, _ = _round(tmp_path / day, {"token_create": day})
        (finding,) = check.check(round_)
        assert finding.severity is SEVERITY.FAULT
        assert finding.text.startswith("Anmeldung der KI ist abgelaufen (")


def test_without_login_day_no_early_warning(tmp_path):
    round_, _ = _round(tmp_path, {"token_create": ""})
    assert check.check(round_) == ()


def test_nonsensical_login_day_is_a_warning(tmp_path):
    round_, _ = _round(tmp_path, {"token_create": "20.07.2025"})
    (finding,) = check.check(round_)
    assert finding.severity is SEVERITY.WARNING
    assert "ai_claude.token_create" in finding.text and "20.07.2025" in finding.text
