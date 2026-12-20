"""Extension point for check and commands of an add-on.

Only enabled add-ons are checked.
An add-on brings the fixed names `check(round, secrets)` and `COMMANDS` (name →
function with help text); the module directory loads and checks both, the overall check lines up
the check messages, the entry point passes a name it does not know on to the enabled
add-ons. All with the test add-on (`tests.addon_example`) and add-on modules that a case
builds itself.
"""

import types
from pathlib import Path

import pytest

from tests import addon_example
from tests.environment import locations as test_locations
from vbkb import cli, domain
from vbkb.base import catalog, log
from vbkb.config import locations, module_directory
from vbkb.tasks import overall_check

SEVERITY = domain.Severity
HEADER = "Aufruf: vbkb <befehl> [arguments]\n\nBefehle:"
ADDON_COMMANDS = "Befehle der Pakete:"
# Without configured programs and without AI the check on fresh locations reports nothing.
WITHOUT_PROGRAMS = {"tesseract": "", "pdftotext": "", "soffice": "", "tar": ""}
REASON = {"machine": WITHOUT_PROGRAMS, "ai": {"connector": ""}}


def _addon(name: str = "second", **supply) -> types.ModuleType:
    """An add-on module with the fixed names that the module directory reads."""
    module = types.ModuleType(f"vbkb.addons.{name}")
    for field, value in supply.items():
        setattr(module, field, value)
    return module


def _without_command(arguments: list[str]) -> int:
    return 0


def _directory(tmp_path: Path, enabled: list[str]) -> module_directory.Directory:
    return module_directory.directory(enabled, "", "", tmp_path / "work_dir")


@pytest.fixture
def location(tmp_path, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    find = test_locations.fresh_locations(tmp_path / "locations", config=REASON, example=False)
    yield find
    log.setup()


def _enable(location: test_locations.Locations, *addons: str, **sections) -> None:
    location.config_change({"features": {"addons": list(addons)}, **sections})


def _as_default(location: test_locations.Locations, monkeypatch) -> None:
    """The location's config counts as the one at the usual place (for `vbkb` without
    `--config`)."""
    monkeypatch.setattr(locations, "config_default", lambda code_folder=None: location.config)


# --- Module directory: loading `check` and `COMMANDS` ------------------------------------------


def test_loads_check_and_commands_of_the_addon(tmp_path):
    with addon_example.mounted():
        directory = _directory(tmp_path, [addon_example.ADDON])
    (addon,) = directory.addons
    assert addon.check is addon_example.check
    assert directory.commands == (
        module_directory.AddonCommand(
            name=addon_example.COMMAND,
            addon=addon_example.ADDON,
            function=addon_example.display,
            help=addon_example.COMMAND_HELP,
        ),
    )
    assert directory.findings == ()


def test_addon_without_check_and_commands_is_complete(tmp_path):
    with addon_example.mounted(_addon(), name="second"):
        directory = _directory(tmp_path, ["second"])
    (addon,) = directory.addons
    assert addon.check is None and addon.commands == () and directory.commands == ()
    assert directory.findings == ()


def test_commands_as_list_of_pairs_also_work(tmp_path):
    """Name → pair of function and help text; the pair may also be a list."""
    with addon_example.mounted(
        _addon(COMMANDS={"zweites-tun": [_without_command, "Tut nichts."]}), name="second"
    ):
        directory = _directory(tmp_path, ["second"])
    assert [(b.name, b.addon, b.help) for b in directory.commands] == [
        ("zweites-tun", "second", "Tut nichts.")
    ]


HELP_KEY = "second.cli.second_do.help"


def test_command_of_an_addon_with_catalog_carries_the_key(tmp_path):
    """An add-on with catalog (`WORDING`) names the key of the short text in the pair; the
    command carries it with the catalog (the resolution in the command list is checked by
    `test_entry.py`)."""
    own = catalog.Catalog(de={HELP_KEY: "Tut nichts."}, en={HELP_KEY: "Does nothing."})
    with addon_example.mounted(
        _addon(COMMANDS={"second-do": (_without_command, HELP_KEY)}, WORDING=own), name="second"
    ):
        directory = _directory(tmp_path, ["second"])
    (command,) = directory.commands
    assert (command.help, command.wording) == (HELP_KEY, own)
    assert directory.findings == ()


@pytest.mark.parametrize("de, en", [({}, {}), ({HELP_KEY: "Tut nichts."}, {})])
def test_key_missing_in_addon_catalog_drops_the_addon(tmp_path, de, en):
    """If the key of the short text is missing in a language of the add-on catalog, the add-on
    does not load — with a reason, not silently."""
    own = catalog.Catalog(de=de, en=en)
    with (
        addon_example.mounted(),
        addon_example.mounted(
            _addon(COMMANDS={"second-do": (_without_command, HELP_KEY)}, WORDING=own),
            name="second",
        ),
    ):
        directory = _directory(tmp_path, ["second", addon_example.ADDON])
    assert [p.name for p in directory.addons] == [addon_example.ADDON]
    (finding,) = directory.findings
    assert finding.severity is SEVERITY.FAULT
    assert "second" in finding.text and HELP_KEY in finding.text


@pytest.mark.parametrize(
    "supply",
    [
        {"check": "keine Funktion"},
        {"COMMANDS": [("zweites-tun", _without_command, "Hilfe")]},
        {"COMMANDS": {"zweites-tun": _without_command}},
        {"COMMANDS": {"zweites-tun": (_without_command,)}},
        {"COMMANDS": {"zweites-tun": ("keine Funktion", "Hilfe")}},
        {"COMMANDS": {"zweites-tun": (_without_command, " ")}},
        {"COMMANDS": {"zweites-tun": (_without_command, 7)}},
        {"COMMANDS": {"Gross": (_without_command, "Hilfe")}},
        {"COMMANDS": {"mit leer": (_without_command, "Hilfe")}},
        {"COMMANDS": {"-hilfe": (_without_command, "Hilfe")}},
        {"COMMANDS": {"": (_without_command, "Hilfe")}},
    ],
    ids=[
        "check",
        "none_assignment",
        "without_pair",
        "without_help",
        "none_function",
        "empty_help",
        "help_none_text",
        "large",
        "empty_char",
        "strich_front",
        "empty",
    ],
)
def test_malformed_check_or_commands_drop_only_their_addon(tmp_path, supply):
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(**supply), name="second"),
    ):
        directory = _directory(tmp_path, ["second", addon_example.ADDON])
    assert [p.name for p in directory.addons] == [addon_example.ADDON]
    (finding,) = directory.findings
    assert finding.severity is SEVERITY.FAULT
    assert finding.text.startswith("Add-on second is not running: ")


def test_command_with_the_name_of_a_core_command_drops_the_addon(tmp_path):
    """Collision with the core: the add-on drops out entirely (also its other commands), as with
    a key; the other add-on runs."""
    commands_ = {"zweites-tun": (_without_command, "Hilfe"), "check": (_without_command, "Hilfe")}
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(COMMANDS=commands_), name="second"),
    ):
        directory = _directory(tmp_path, ["second", addon_example.ADDON])
    assert [p.name for p in directory.addons] == [addon_example.ADDON]
    assert [b.name for b in directory.commands] == [addon_example.COMMAND]
    (finding,) = directory.findings
    assert finding.severity is SEVERITY.FAULT
    assert finding.text == (
        "Add-on second is not running: Command 'check' already belongs to the core"
    )


def test_command_of_another_addon_drops_the_later_one(tmp_path):
    equal = {addon_example.COMMAND: (_without_command, "Derselbe Name.")}
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(COMMANDS=equal), name="second"),
    ):
        directory = _directory(tmp_path, [addon_example.ADDON, "second"])
    assert [p.name for p in directory.addons] == [addon_example.ADDON]
    assert [b.function for b in directory.commands] == [addon_example.display]
    (finding,) = directory.findings
    assert finding.text == (
        f"Add-on second is not running: Command {addon_example.COMMAND!r} already belongs to "
        f"the add-on {addon_example.ADDON}"
    )


def test_core_commands_of_the_directory_are_those_of_the_entry_point():
    """The module directory sits below the entry point and therefore knows the names of the core
    commands as its own list; it must be exactly the command table."""
    assert module_directory.CORE_COMMAND == frozenset(cli.COMMANDS)


# --- Overall check: the check messages of the add-ons -------------------------------------------


def _check(location: test_locations.Locations) -> tuple[domain.CheckFinding, ...]:
    return overall_check.check(location.config, programs={})


def test_check_of_the_addon_without_issue(location):
    _enable(location, addon_example.ADDON)
    with addon_example.mounted():
        assert _check(location) == ()


def test_check_of_the_addon_with_one_issue_comes_last(location):
    """The check message of the add-on is lined up like one of its own, after those of the core."""
    _enable(location, addon_example.ADDON, example={"limit": 12}, read={"serienordnr": []})
    with addon_example.mounted():
        findings = _check(location)
    assert findings == (
        domain.CheckFinding(
            text="unknown key: read.serienordnr (has no effect)", severity=SEVERITY.WARNING
        ),
        addon_example.warning(12),
    )


def test_throwing_check_is_a_fault_and_does_not_stop_the_others(location):
    def check(round_, secrets):
        raise RuntimeError("geht nicht")

    _enable(location, "second", addon_example.ADDON, example={"limit": 12})
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(check=check), name="second"),
    ):
        findings = _check(location)
    assert findings == (
        domain.CheckFinding(
            text="Paket second: Prüfung nicht möglich (RuntimeError: geht nicht)",
            severity=SEVERITY.FAULT,
        ),
        addon_example.warning(12),
    )


def test_check_that_returns_no_list_is_a_fault(location):
    _enable(location, "second")
    with addon_example.mounted(
        _addon(check=lambda round_, secrets: ["kein Befund"]), name="second"
    ):
        (finding,) = _check(location)
    assert finding.severity is SEVERITY.FAULT
    assert finding.text.startswith("Paket second: Prüfung nicht möglich (")
    assert "kein Befund" in finding.text


def test_check_gets_the_round_with_its_keys_and_the_secrets_file(location, tmp_path):
    seen = []

    def check(round_, secrets):
        limit = round_.value(addon_example.KEY)
        seen.append((round_.start.memory, limit, secrets))
        return []

    module = _addon(name=addon_example.ADDON, SETTINGS=addon_example.SETTINGS, check=check)
    _enable(location, addon_example.ADDON, example={"limit": 4})
    with addon_example.mounted(module):
        assert _check(location) == ()
        secret = tmp_path / "secret" / "geheimnisse.txt"
        location.config_change({"machine": {"secrets_file": str(secret)}})
        assert _check(location) == ()
    assert seen == [(location.memory, 4, None), (location.memory, 4, secret)]


def test_disabled_addon_is_not_checked(location):
    """Only what is enabled is checked."""

    def check(round_, secrets):
        raise AssertionError("ein ausgeschaltetes Paket wird nicht geprüft")

    with addon_example.mounted(_addon(check=check), name="second"):
        assert _check(location) == ()
        _enable(location, addon_example.ADDON)
        with addon_example.mounted():
            assert _check(location) == ()


# --- Entry point: commands of the add-ons ------------------------------------------------------


def _vbkb(*arguments: str) -> int:
    return cli.main(list(arguments))


def test_command_of_the_addon_runs_through_vbkb(location, capsys):
    """`vbkb <name>` passes on to the enabled add-on: arguments unchanged (also
    `--config`), its return value is that of the command."""
    _enable(location, addon_example.ADDON)
    arguments = ["x", "ä ö", "--config", str(location.config)]
    with addon_example.mounted():
        assert _vbkb(addon_example.COMMAND, *arguments) == addon_example.COMMAND_RETURN_VALUE
    assert f"{addon_example.COMMAND_LINE}: {arguments}" in capsys.readouterr().out


def test_command_of_the_addon_with_config_in_one_argument(location, capsys):
    _enable(location, addon_example.ADDON)
    arguments = [f"--config={location.config}"]
    with addon_example.mounted():
        assert _vbkb(addon_example.COMMAND, *arguments) == addon_example.COMMAND_RETURN_VALUE
    assert f"{addon_example.COMMAND_LINE}: {arguments}" in capsys.readouterr().out


def test_command_of_the_addon_after_the_config_at_the_usual_place(location, capsys, monkeypatch):
    _enable(location, addon_example.ADDON)
    _as_default(location, monkeypatch)
    with addon_example.mounted():
        assert _vbkb(addon_example.COMMAND) == addon_example.COMMAND_RETURN_VALUE
    assert f"{addon_example.COMMAND_LINE}: []" in capsys.readouterr().out


def test_command_of_a_disabled_addon_is_unknown(location, capsys):
    with addon_example.mounted():
        assert _vbkb(addon_example.COMMAND, "--config", str(location.config)) == 2
    output = capsys.readouterr()
    assert f"Unbekannter Befehl: {addon_example.COMMAND}" in output.err
    assert addon_example.COMMAND_LINE not in output.out


def test_unknown_command_without_readable_config_names_the_reason(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    missing = tmp_path / "config.json"

    assert _vbkb("quatsch", "--config", str(missing)) == 2

    error = capsys.readouterr().err
    assert "Unbekannter Befehl: quatsch" in error
    assert f"Befehle der Pakete nicht bekannt: The config is missing: {missing}" in error


def test_colliding_addon_does_not_run_the_core_command_stays(location, capsys):
    """An add-on with the command `check`: `vbkb check` stays the core command and reports the
    add-on as a fault; the other commands of the add-on are unknown."""
    commands_ = {"zweites-tun": (_without_command, "Hilfe"), "check": (_without_command, "Hilfe")}
    _enable(location, "second")
    with addon_example.mounted(_addon(COMMANDS=commands_), name="second"):
        assert _vbkb("check", str(location.config)) == 1
        lines = capsys.readouterr().out.splitlines()
        assert (
            "Störung: Add-on second is not running: Command 'check' already belongs to the core"
            in lines
        )
        assert _vbkb("zweites-tun", "--config", str(location.config)) == 2
    assert "Unbekannter Befehl: zweites-tun" in capsys.readouterr().err


def test_command_list_names_the_commands_of_the_enabled_addons(location, capsys, monkeypatch):
    """`vbkb` without argument: first the core commands as before, then under its own heading the
    commands of the enabled add-ons."""
    _enable(location, addon_example.ADDON)
    _as_default(location, monkeypatch)
    with addon_example.mounted():
        assert _vbkb() == 0
    output = capsys.readouterr().out
    core, _, addons = output.partition(f"\n\n{ADDON_COMMANDS}\n")
    assert core.startswith(HEADER)
    assert all(f"  {name} " in core for name in cli.COMMANDS)
    assert addon_example.COMMAND not in core
    assert addons.splitlines() == [f"  {addon_example.COMMAND}  {addon_example.COMMAND_HELP}"]


@pytest.mark.parametrize("help_", ["--help", "-h"])
def test_help_names_the_commands_of_the_addons_likewise(location, capsys, monkeypatch, help_):
    _enable(location, addon_example.ADDON)
    _as_default(location, monkeypatch)
    with addon_example.mounted():
        assert _vbkb(help_) == 0
    assert f"{ADDON_COMMANDS}\n  {addon_example.COMMAND}  " in capsys.readouterr().out


def test_command_list_without_addons_without_own_heading(location, capsys, monkeypatch):
    _as_default(location, monkeypatch)
    with addon_example.mounted():
        assert _vbkb() == 0
    output = capsys.readouterr().out
    assert output == cli.command_list() + "\n"
    assert ADDON_COMMANDS not in output


def test_command_list_without_readable_config_names_only_the_core(tmp_path, capsys, monkeypatch):
    missing = tmp_path / "config.json"
    monkeypatch.setattr(locations, "config_default", lambda code_folder=None: missing)
    assert _vbkb() == 0
    output = capsys.readouterr()
    assert output.out == cli.command_list() + "\n"
    assert "Traceback" not in output.out + output.err
