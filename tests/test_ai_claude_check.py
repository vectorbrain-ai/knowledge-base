"""Tests for `addons.ai_claude.check`: the fourth call of the Claude connector.

It reports when the AI will soon stop running (login missing, about to expire, expired) and
when a permission rule in the Claude settings of the computer lifts the write protection of the
dossier session over the memory (the settings of the user do not apply in that session). The
Claude settings and the login lie here in a test folder (`ai_claude.folder`,
`ai_claude.computer_settings`); each case sets the login environment itself. No `claude` call.
"""

import json
import sys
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


def _round(tmp_path: Path, claude: dict | None = None, *, computer: Path | None = None):
    folder = tmp_path / "user" / ".claude"
    folder.mkdir(parents=True, exist_ok=True)
    program = tmp_path / "bin" / "claude"
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_text("", encoding="utf-8")
    values = {
        "program": str(program),
        "folder": str(folder),
        "computer_settings": str(computer or _computer(tmp_path)),
        **(claude or {}),
    }
    locations = test_locations.fresh_locations(
        tmp_path / "world", config={"ai_claude": values}, example=False
    )
    start = settings.start(locations.config)
    return settings.for_round(start, addons=ai_claude.CONNECTOR.settings), folder


def _computer(tmp_path: Path) -> Path:
    """The Claude settings of the computer as `_round` enters them."""
    return tmp_path / "computer" / "managed-settings.json"


def _settings(file: Path, *allowed: str, raw: dict | None = None) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    content = raw if raw is not None else {"permissions": {"allow": list(allowed)}}
    file.write_text(json.dumps(content), encoding="utf-8")


def _posix(path: Path) -> str:
    """A path as Claude writes it in a rule: `//c/Users/…`, under Linux `//home/…`."""
    if not path.drive:
        return "/" + path.as_posix()
    return "//" + path.drive[0].lower() + path.as_posix()[2:]


# --- Interface -------------------------------------------------------------------------------


def test_connector_has_the_fourth_call():
    assert ai_claude.CONNECTOR.check is check.check
    own = {e.key for e in ai_claude.CONNECTOR.settings}
    assert {check.FOLDER, check.COMPUTER_SETTINGS} <= own


def test_defaults_of_the_locations():
    """The locations depend on the system (under Linux `%USERPROFILE%` does not exist and would
    stay literal): every system has its row, the own one is the default."""
    assert check.DEFAULTS_BY_SYSTEM["windows"] == {
        check.FOLDER: "%USERPROFILE%/.claude",
        check.COMPUTER_SETTINGS: "%ProgramFiles%/ClaudeCode/managed-settings.json",
    }
    assert check.DEFAULTS_BY_SYSTEM["linux"] == {
        check.FOLDER: "%HOME%/.claude",
        check.COMPUTER_SETTINGS: "/etc/claude-code/managed-settings.json",
    }
    assert set(check.DEFAULTS_BY_SYSTEM) == set(processes.DEFAULTS_BY_SYSTEM)
    defaults = {e.key: e for e in check.SETTINGS}
    for key in (check.FOLDER, check.COMPUTER_SETTINGS):
        assert defaults[key].type == "path"
        assert defaults[key].default == check.DEFAULTS_BY_SYSTEM[processes.SYSTEM][key]
        assert dict(defaults[key].by_system) == {
            system: row[key] for system, row in check.DEFAULTS_BY_SYSTEM.items()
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
            assert "systemctl --user restart vbkb-service vbkb-ai" in finding.text, language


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


# --- Write protection of the dossier session -------------------------------------------------


@pytest.mark.parametrize(
    "rule",
    [
        "Edit",
        "Edit()",
        "Write",
        "Edit({memory}/**)",
        "Edit({memory})",
        "Edit({memory}/Projekte/**)",
        "Edit({memory}/*.md)",
        pytest.param(
            "Edit({volume}/**)",
            marks=pytest.mark.skipif(sys.platform != "win32", reason="Laufwerksbuchstabe"),
        ),
        "Edit({parent}/*/**)",
        "Edit({parent})",
        "Edit({parent}/)",
        "Edit({parent}/*)",
        "Edit({parent}/{start}*)",
        pytest.param(
            "Edit({volume})",
            marks=pytest.mark.skipif(sys.platform != "win32", reason="Laufwerksbuchstabe"),
        ),
        "MultiEdit({MEMORY}/**)",
        "Edit(~/memory/**)",
    ],
)
def test_permission_rule_over_memory_is_a_fault_with_occurrence(tmp_path, rule):
    """A rule on a folder above the memory covers the memory too (`Edit(//c/Daten)` for
    `C:\\Daten\\…`), with or without a pattern that reaches it."""
    round_, folder = _round(tmp_path)
    memory = round_.start.memory
    rule = rule.format(
        memory=_posix(memory),
        MEMORY=_posix(memory).upper(),
        volume="//" + memory.drive[:1].lower(),
        parent=_posix(memory.parent),
        start=memory.name[:2],
    )
    if rule.startswith("Edit(~/"):
        memory_home = folder.parent / "memory"
        memory_home.mkdir()
        locations = test_locations.fresh_locations(tmp_path / "secondary", example=False)
        locations.config_change(
            {
                "machine": {"memory": str(memory_home)},
                "ai_claude": {
                    "folder": str(folder),
                    "computer_settings": str(_computer(tmp_path)),
                    "program": round_.value(defaults.PROGRAM),
                },
            }
        )
        round_ = settings.for_round(
            settings.start(locations.config), addons=ai_claude.CONNECTOR.settings
        )
    file = _computer(tmp_path)
    _settings(file, "Read(**)", rule)
    (finding,) = check.check(round_)
    assert finding.severity is SEVERITY.FAULT
    assert str(file) in finding.text and f"„{rule}“" in finding.text
    assert "Schreibschutz" in finding.text


@pytest.mark.parametrize(
    "rule",
    [
        "Read",
        "Read({memory}/**)",
        "Edit(./**)",
        "Edit(**)",
        "Edit(/src/**)",
        "Edit({different}/**)",
        "Edit({memory}x/**)",
        "Edit({parent}/anderes/*.md)",
        "Bash(git status)",
        "mcp__server",
    ],
)
def test_other_rules_do_not_lift_the_write_protection(tmp_path, rule):
    round_, _ = _round(tmp_path)
    memory = round_.start.memory
    rule = rule.format(
        memory=_posix(memory),
        different=_posix(tmp_path / "elsewhere"),
        parent=_posix(memory.parent),
    )
    _settings(_computer(tmp_path), rule)
    assert check.check(round_) == ()


def test_rule_at_computer_level_is_found(tmp_path):
    computer = _computer(tmp_path)
    round_, _ = _round(tmp_path, computer=computer)
    rule = f"Write({_posix(round_.start.memory)}/**)"
    _settings(computer, rule)
    (finding,) = check.check(round_)
    assert str(computer) in finding.text and rule in finding.text


def test_rule_in_user_settings_does_not_count(tmp_path):
    """The dossier session starts without the settings files of the user (`--setting-sources ""`),
    so a rule there lifts nothing — the admin keeps his permissions for his own Claude, and the
    setup skill, which enters such rules, does not end in a fault."""
    round_, folder = _round(tmp_path)
    _settings(folder / "settings.json", "Edit", f"Edit({_posix(round_.start.memory)}/**)")
    assert check.check(round_) == ()


def test_each_rule_once(tmp_path):
    round_, _ = _round(tmp_path)
    _settings(_computer(tmp_path), "Edit", "Write")
    findings = check.check(round_)
    assert len(findings) == 2
    assert {b.severity for b in findings} == {SEVERITY.FAULT}


@pytest.mark.parametrize(
    "raw",
    [{}, {"permissions": {}}, {"permissions": {"allow": "Edit"}}, {"permissions": []}, []],
)
def test_settings_without_rules_report_nothing(tmp_path, raw):
    round_, _ = _round(tmp_path)
    _settings(_computer(tmp_path), raw=raw)
    assert check.check(round_) == ()


def test_unreadable_settings_are_a_warning(tmp_path):
    round_, _ = _round(tmp_path)
    file = _computer(tmp_path)
    file.parent.mkdir(parents=True)
    file.write_text("{broken", encoding="utf-8")
    (finding,) = check.check(round_)
    assert finding.severity is SEVERITY.WARNING
    assert str(file) in finding.text and "nicht prüfbar" in finding.text


def test_without_complete_memory_no_rule_check(tmp_path):
    round_, _ = _round(tmp_path)
    _settings(_computer(tmp_path), "Edit")
    empty = settings.Settings(
        start=settings.Start(
            config=round_.start.config,
            memory=Path(),
            work_dir=round_.start.work_dir,
            log_folder=round_.start.log_folder,
        ),
        _values={name: round_.value(name) for name in _key(round_)},
    )
    assert check.check(empty) == ()


def _key(round_) -> list[str]:
    return [
        *settings.LOCATIONS,
        *(e.key for e in ai_claude.CONNECTOR.settings),
    ]


def test_check_only_reads(tmp_path):
    round_, _ = _round(tmp_path)
    file = _computer(tmp_path)
    _settings(file, "Edit")
    beforehand = file.read_bytes()
    check.check(round_)
    assert file.read_bytes() == beforehand
    assert sorted(p.name for p in file.parent.iterdir()) == ["managed-settings.json"]
