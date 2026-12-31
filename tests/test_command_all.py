"""Tests of the remaining commands: `vbkb check`, `vbkb set`, `vbkb value`, `vbkb config-reference`,
`vbkb test-mail`, `vbkb calibration`, `vbkb structure`, plus what applies to every
command in the table.

The work itself is tested by the module tests (full check, writing, config reference, fault
notice, calibration); this file covers what is visible on the command line: output and
return value.
"""

import io
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

import vbkb.addons
from tests import addon_example, connector_example
from tests.environment import locations as test_locations
from tests.environment import places
from tests.environment.mail_world import MailWorld
from tests.environment.smtp_replace import SmtpReplace
from tests.environment.telegram_world import TelegramWorld
from vbkb import cli, domain
from vbkb.base import catalog, log
from vbkb.config import config_reference, locations, module_directory, registry, write
from vbkb.render import wording
from vbkb.rules import time_rule

# Without configured add-ons and without AI, the check reports nothing on fresh locations.
WITHOUT_PROGRAMS = {"tesseract": "", "pdftotext": "", "soffice": "", "tar": ""}
REASON = {"machine": WITHOUT_PROGRAMS, "ai": {"connector": ""}}
RECIPIENT = ["admin@example.org", "vertretung@example.org"]
LOG_LINE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} [A-Z]+ ")
GERMAN = {"Befehl", "Anpassung", "Pakete"}
UMLAUTS = set("äöüÄÖÜß")


@pytest.fixture
def location(tmp_path, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    return test_locations.fresh_locations(tmp_path / "locations", config=REASON, example=False)


def _vbkb(*arguments: str) -> int:
    return cli.main(list(arguments))


def _with_config(location: test_locations.Locations, command: str, *arguments: str) -> int:
    return cli.main([command, *arguments, "--config", str(location.config)])


def _default(tmp_path: Path, monkeypatch) -> Path:
    """The config at the usual location, which is missing here (config folder present, file not)."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    file = tmp_path / "Programme" / locations.CONFIGURATION / "pipeline" / "config.json"
    file.parent.mkdir(parents=True)
    monkeypatch.setattr(locations, "config_default", lambda code_folder=None: file)
    return file


def _output(capsys) -> list[str]:
    """The command's lines on standard output, without the log lines."""
    lines = capsys.readouterr().out.splitlines()
    return [line for line in lines if not LOG_LINE.match(line)]


def _changes(location: test_locations.Locations) -> list[str]:
    log = location.config.with_name(write.CHANGE_LOG)
    return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []


# --- vbkb structure ---------------------------------------------------------------------------


@pytest.fixture
def filing(location) -> Path:
    """A volume with one case and a folder that would be missing."""
    volume = location.volume("Projekt")
    for name in ("4711_Halle", "Größe→"):
        (volume / name).mkdir(parents=True)
        (volume / name / "a.txt").write_text("x\n", encoding="utf-8")
    return volume


def test_structure_prints_the_short_report_and_stores_the_full_one(location, filing, capsys):
    assert _with_config(location, "structure") == 0  # also with something found

    (file,) = (location.work_dir / "structure").iterdir()
    output = capsys.readouterr().out
    assert str(filing / "Größe→") in output
    assert output.rstrip().endswith(str(file))


def test_structure_report_to_a_named_file(location, filing, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert _with_config(location, "structure", "--report", "x.json") == 0

    assert json.loads((tmp_path / "x.json").read_text(encoding="ascii"))["verdict"] == "open"
    assert not (location.work_dir / "structure").exists()
    capsys.readouterr()
    assert _with_config(location, "structure", "--report", "x.json") == 1
    assert "x.json" in capsys.readouterr().out


def test_structure_without_place_for_the_report_ends_with_1(location, filing, capsys):
    place = location.work_dir / "structure"
    place.parent.mkdir(parents=True, exist_ok=True)
    place.write_text("x\n", encoding="utf-8")

    assert _with_config(location, "structure") == 1
    assert str(place) in capsys.readouterr().out


def test_structure_without_config_names_the_way_back(tmp_path, capsys, monkeypatch):
    file = _default(tmp_path, monkeypatch)

    assert _vbkb("structure") == 1
    assert cli.rel_path_back(file) in capsys.readouterr().out


@pytest.mark.parametrize("charset", ["cp1252", "cp850", "ascii", "utf-8"])
def test_structure_output_in_every_character_set(location, filing, monkeypatch, charset):
    """An old console or a pipe: what it does not know becomes `?`."""
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding=charset))

    assert _with_config(location, "structure") == 0

    sys.stdout.flush()
    output = raw.getvalue().decode(charset)
    assert str(filing / "Größe→").encode(charset, "replace").decode(charset) in output


def test_structure_output_never_goes_into_a_log_file(
    location, filing, tmp_path, capsys, monkeypatch
):
    monkeypatch.setenv(log.LOG_FILE_VARIABLE, str(tmp_path / "vbkb.log"))

    assert _with_config(location, "structure") == 0

    assert not (tmp_path / "vbkb.log").exists()
    assert "Größe→" in capsys.readouterr().out


def test_structure_when_due_with_the_check_off_ends_at_once(location, filing, capsys):
    assert _with_config(location, "structure", "--when-due") == 0

    assert len(_output(capsys)) == 1
    assert not (location.work_dir / "structure").exists()


def test_structure_when_due_names_only_its_report_and_then_rests(location, filing, capsys):
    location.config_change({"structure": {"check_enabled": True}})

    assert _with_config(location, "structure", "--when-due") == 0
    (file,) = (location.work_dir / "structure").iterdir()
    output = capsys.readouterr()
    assert str(file) in output.out and len(output.out.splitlines()) == 1
    for name in ("Größe", "Gr??e", "4711", "a.txt", str(filing)):
        assert name not in output.out + output.err
    assert _with_config(location, "structure", "--when-due") == 0
    assert len(_output(capsys)) == 1
    assert len(list((location.work_dir / "structure").iterdir())) == 1


def test_structure_when_due_impossible_ends_with_1(location, filing, capsys):
    location.config_change({"structure": {"check_enabled": True}})
    place = location.work_dir / "structure"
    place.parent.mkdir(parents=True, exist_ok=True)
    place.write_text("x\n", encoding="utf-8")

    assert _with_config(location, "structure", "--when-due") == 1
    assert str(place) in capsys.readouterr().out


def test_structure_when_due_with_a_named_report_is_an_argument_error(
    location, filing, tmp_path, capsys
):
    """A report elsewhere does not count for the due date: the check would run every day."""
    report = tmp_path / "x.json"

    assert _with_config(location, "structure", "--when-due", "--report", str(report)) == 2

    assert "does not go together with --report" in capsys.readouterr().err
    assert not report.exists()


# --- For every command in the table ----------------------------------------------------------

ALL = sorted(cli.COMMANDS)


def test_the_commands_of_this_batch_are_in_the_table(capsys):
    for name in ("check", "set", "value", "config-reference", "test-mail", "calibration"):
        assert name in cli.COMMANDS
    assert cli.main([]) == 0
    items = capsys.readouterr().out
    assert all(f"  {name} " in items for name in cli.COMMANDS)


@pytest.mark.parametrize("name", ALL)
def test_every_command_has_a_start_part(name, capsys, monkeypatch):
    """Target, prefix (list), help text; the help does no
    work and begins with "usage: vbkb <command> "."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    command = cli.COMMANDS[name]
    assert callable(command.target)
    assert isinstance(command.preamble, tuple)
    assert command.help.strip()
    places.trap(monkeypatch, "vbkb.config.load.load")

    assert cli.main([name, "--help"]) == 0
    assert capsys.readouterr().out.startswith(f"usage: vbkb {name} ")


@pytest.mark.parametrize("name", ALL)
def test_command_help_english(name, capsys, monkeypatch):
    """A command's help does not read the config and is therefore always English, even when `de`
    was set before."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    places.trap(monkeypatch, "vbkb.config.load.load")
    catalog.use("de")

    assert cli.main([name, "--help"]) == 0
    output = capsys.readouterr().out
    assert not any(word in output for word in GERMAN), output
    assert not UMLAUTS & set(output), output


ADDON_COMMANDS = {
    "mail-check": "mail",
    "mail-read-pointer": "mail",
    "telegram-check": "telegram",
    "telegram-read-pointer": "telegram",
    "telegram-look-up": "telegram",
    "release": "telegram",
    "storage-take-back": "mobile_upload",
}


def _addon_config(addon: str, tmp_path, monkeypatch) -> Path:
    """The config of a world in which the add-on is switched on."""
    if addon == "mail":
        return MailWorld.create(tmp_path, monkeypatch).locations.config
    if addon == "telegram":
        return TelegramWorld.create(tmp_path, monkeypatch).locations.config
    config = {"ai": {"connector": ""}, "features": {"addons": ["questions", addon]}}
    return test_locations.fresh_locations(tmp_path / "world", config=config, example=False).config


def test_addon_commands_in_the_table(tmp_path):
    """Every add-on command of the three add-ons is in the check's table."""
    for name, addon in ADDON_COMMANDS.items():
        directory = module_directory.directory(["questions", addon], "", "", tmp_path / "work_dir")
        assert name in {command.name for command in directory.commands}, name


@pytest.mark.parametrize("name", ADDON_COMMANDS)
def test_command_help_english_addon(name, tmp_path, capsys, monkeypatch):
    """The help of an add-on command is English too, even when the config sets `de`."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    config = _addon_config(ADDON_COMMANDS[name], tmp_path, monkeypatch)
    monkeypatch.setattr(locations, "config_default", lambda code_folder=None: config)
    catalog.use("de")

    assert cli.main([name, "--help"]) == 0
    # The log lines when loading the add-ons are log lines (always English).
    output = "\n".join(_output(capsys))
    assert output.startswith(f"usage: vbkb {name} "), output
    assert not any(word in output for word in GERMAN), output
    assert not UMLAUTS & set(output), output


def test_unknown_command_message_en(location, monkeypatch, capsys):
    """An unknown command reports in the language of the config at the usual location."""
    location.config_change({"language": "en"})
    monkeypatch.setattr(locations, "config_default", lambda code_folder=None: location.config)

    assert _vbkb("gibt-es-nicht") == 2
    catalog.use("en")
    assert wording.text("cli.unknown_command", name="gibt-es-nicht") in capsys.readouterr().err


@pytest.mark.parametrize("name", ALL)
def test_every_start_part_sets_up_the_log(name, monkeypatch):
    """Before anything else, even before
    help."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    places.trap(monkeypatch, "vbkb.base.log.setup")
    with pytest.raises(places.TrapReachable):
        cli.main([name, "--help"])


@pytest.mark.parametrize("name", ALL)
def test_prefix_for_all_commands(name, monkeypatch):
    """Every command calls its target and passes prefix and
    arguments through unchanged."""
    preserved: list[list[str]] = []
    old = cli.COMMANDS[name]

    def target(arguments: list[str]) -> int:
        preserved.append(arguments)
        return 7

    monkeypatch.setitem(cli.COMMANDS, name, old._replace(target=target))

    assert cli.main([name, "x", "--y", "ä ö"]) == 7
    assert preserved == [[*old.preamble, "x", "--y", "ä ö"]]


# --- vbkb check -------------------------------------------------------------------------------


def test_check_ok_returns_0(location, capsys):
    """Without a message, return 0 and "in Ordnung"."""
    assert _vbkb("check", str(location.config)) == 0
    output = capsys.readouterr().out
    assert f"in Ordnung — {location.config}" in output


def test_check_typo_returns_1_and_names_the_key(location, capsys):
    """A typo `read.serienordnr` returns 1; the message names the key, and at the end the
    number of messages and the file."""
    location.config_change({"read": {"serienordnr": ["Fotos"]}})

    assert _vbkb("check", str(location.config)) == 1

    lines = capsys.readouterr().out.splitlines()
    assert "Warnung: unknown key: read.serienordnr (has no effect)" in lines
    assert lines[-1] == f"1 Meldung(en) — {location.config}"


def test_check_without_config_names_the_way_back(tmp_path, capsys, monkeypatch):
    """No config at the usual location, `vbkb check` without a file returns 1 and the way back
    (reset)."""
    file = _default(tmp_path, monkeypatch)

    assert _vbkb("check") == 1

    output = capsys.readouterr().out
    assert f"Die Anpassung fehlt: {file}" in output
    assert "-Reset Config" in output


def test_check_explicit_file_missing_without_way_back(tmp_path, capsys, monkeypatch):
    """An explicitly named, missing file has no shipped state, so "fehlt" without
    the way back."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    missing = tmp_path / "config.json"

    assert _vbkb("check", str(missing)) == 1

    output = capsys.readouterr().out
    assert f"The config is missing: {missing}" in output
    assert "-Reset" not in output


@pytest.mark.parametrize("content", ["", "{broken", "[1, 2]"])
def test_check_broken_config_is_one_message(location, capsys, content):
    """Empty, not JSON, not an object: exactly the one message from loading, return 1, no
    traceback."""
    location.config_raw(content)

    assert _vbkb("check", str(location.config)) == 1

    output = capsys.readouterr()
    assert f"The config is not readable: {location.config}" in output.out
    assert "Traceback" not in output.out + output.err


def test_check_reports_exclusions_without_folder(location, capsys):
    """Every entry of the exclusion list without a folder, with type and
    entry, but none for a type that cannot be reached."""
    (location.volume("Projekt") / "Muster").mkdir()
    shutil.rmtree(location.volume("Angebot"))
    sources = [
        {
            "type": "Projekt",
            "number_pattern": test_locations.NUMBER_PATTERN,
            "exclude": ["Muster", "Gibtsnicht"],
        },
        {"type": "Angebot", "number_pattern": test_locations.NUMBER_PATTERN, "exclude": ["Weg"]},
    ]
    location.config_change({"storage": {"sources": sources}})

    assert _vbkb("check", str(location.config)) == 1

    output = capsys.readouterr().out
    assert "Exclusion without a folder: Projekt Gibtsnicht — matches no folder" in output
    assert "Projekt Muster" not in output
    assert "Exclusion without a folder: Angebot" not in output


def test_check_reports_an_addon_that_does_not_run(location, capsys):
    """There are no module files; an add-on is switched on in the config. A
    switched-on add-on that is not installed is a fault with its name; a healthy one next to it
    stays quiet."""
    location.config_change({"features": {"addons": ["signal", addon_example.ADDON]}})

    with addon_example.mounted():
        assert _vbkb("check", str(location.config)) == 1

    lines = capsys.readouterr().out.splitlines()
    notify = [z for z in lines if z.startswith("Störung: Add-on signal is not running")]
    assert len(notify) == 1
    assert not any(addon_example.ADDON in z for z in lines if z.startswith("Störung"))


def test_check_takes_the_connector_via_the_module_directory(location, capsys):
    """The check of the AI connector comes as a message of its own, with its severity."""
    location.config_change({"ai": {"connector": connector_example.NAME, "quota": "brake"}})
    warning = connector_example.connector(notice=domain.Severity.WARNING)

    class Module:
        CONNECTOR = warning

    with connector_example.mounted(Module):
        assert _vbkb("check", str(location.config)) == 1

    text = connector_example.NOTICE_TEXT[domain.Severity.WARNING]
    assert f"Warnung: {text}" in capsys.readouterr().out.splitlines()


# --- vbkb value -------------------------------------------------------------------------------


def test_value_prints_exactly_one_line(location, capsys):
    """A path as entered, a list of numbers as JSON."""
    location.config_change({"machine": {"log_folder": "L:\\logs"}})

    assert _with_config(location, "value", "machine.log_folder") == 0
    assert capsys.readouterr().out == "L:\\logs\n"
    assert _with_config(location, "value", "times.rest_days") == 0
    assert capsys.readouterr().out == "[5, 6]\n"
    assert _with_config(location, "value", "features.archives.enabled") == 0
    assert capsys.readouterr().out == "true\n"


def test_value_unknown_key_returns_2(location, capsys):
    assert _with_config(location, "value", "times.gives_not") == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "times.gives_not" in output.err


def test_value_knows_the_keys_of_enabled_addons(location, capsys):
    """Via the module directory: the key of a switched-on add-on has a value, that of an add-on
    that is not switched on is unknown."""
    with addon_example.mounted():
        assert _with_config(location, "value", addon_example.KEY) == 2
        location.config_change({"features": {"addons": [addon_example.ADDON]}})
        capsys.readouterr()
        assert _with_config(location, "value", addon_example.KEY) == 0
    assert capsys.readouterr().out == "3\n"


def test_value_without_config_names_the_way_back(tmp_path, capsys, monkeypatch):
    file = _default(tmp_path, monkeypatch)

    assert _vbkb("value", "machine.log_folder") == 1

    output = capsys.readouterr()
    assert output.out == ""
    assert f"Die Anpassung fehlt: {file}" in output.err
    assert "-Reset Config" in output.err


# --- vbkb wake-times --------------------------------------------------------------------------

ALL_DAYS = [0, 1, 2, 3, 4, 5, 6]
NEVER = {"wake_every_h": 0, "wake_free_day_every_h": 0, "wake_night_every_h": 0}


def _wake_times(location, capsys, **times) -> tuple[list[str], str]:
    """Lines on the standard output and the last line of the error output, as the setup reads
    them; `times` is set in energy saving mode."""
    location.config_change({"times": {"rest_days": ALL_DAYS, **times}})
    capsys.readouterr()
    assert _with_config(location, "wake-times") == 0
    output = capsys.readouterr()
    return output.out.splitlines(), (output.err.splitlines() or [""])[-1]


def test_wake_times_one_line_per_weekday(location, capsys):
    """With the defaults: every two hours by day, at 22 and 4 in the quiet window."""
    lines, _ = _wake_times(location, capsys)

    hours = "04:00 08:00 10:00 12:00 14:00 16:00 18:00 22:00"
    assert lines == [f"{day} {hours}" for day in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")]


def test_wake_times_differ_by_weekday(location, capsys):
    """Free days have their own distance; the night follows the legacy window of its own."""
    lines, _ = _wake_times(
        location,
        capsys,
        wake_every_h=6,
        wake_free_day_every_h=12,
        wake_night_every_h=12,
        legacy_window_start=20,
        legacy_window_end=7,
    )

    assert lines[4:] == ["Fri 08:00 14:00 20:00", "Sat 08:00 20:00", "Sun 08:00 20:00"]


def test_wake_times_leaves_out_a_weekday_without_wake_time(location, capsys):
    lines, _ = _wake_times(location, capsys, **{**NEVER, "wake_free_day_every_h": 24})

    assert lines == ["Sat 08:00", "Sun 08:00"]


def test_wake_times_in_continuous_operation_only_the_reason(location, capsys):
    lines, reason = _wake_times(location, capsys, rest_days=[5, 6])

    assert lines == []
    assert reason.startswith("Kein Wecken: Dauerbetrieb")


def test_wake_times_never_only_the_reason(location, capsys):
    lines, reason = _wake_times(location, capsys, **NEVER)

    assert lines == []
    assert reason.startswith("Kein Wecken: ")
    assert all(f"times.{key}" in reason for key in NEVER)


def test_wake_times_without_config_returns_1(tmp_path, capsys, monkeypatch):
    """Not to be confused with "no wake time", which returns 0."""
    file = _default(tmp_path, monkeypatch)

    assert _vbkb("wake-times") == 1

    output = capsys.readouterr()
    assert output.out == ""
    assert f"Die Anpassung fehlt: {file}" in output.err


def test_wake_keys_are_exactly_the_settings_of_the_wake_plan():
    read = set()

    def value(key):
        read.add(key)
        return registry.ENTRIES[key].default

    time_rule.energy_saving(time_rule.quiet_rest(value))
    time_rule.wake_from(value)

    assert read - {"times.holiday"} == time_rule.WAKE_KEYS


# --- vbkb set ---------------------------------------------------------------------------------


def test_set_writes_logs_and_checks_afterwards(location, capsys):
    """ "gesetzt: …", then the check ("in Ordnung", return 0); the value applies at the next
    read, and the change log has a line with the reason."""
    assert _with_config(location, "set", "times.quiet_window_end", "5", "--reason", "Nacht") == 0

    output = _output(capsys)
    assert output[0] == "gesetzt: times.quiet_window_end = 5"
    assert output[-1] == f"in Ordnung — {location.config}"
    assert location.config_read()["times"]["quiet_window_end"] == 5
    (line,) = _changes(location)
    assert line.split("\t")[1:] == ["config.json:times.quiet_window_end", "5", "Nacht"]
    assert _with_config(location, "value", "times.quiet_window_end") == 0
    assert capsys.readouterr().out == "5\n"


SETUP_AGAIN = "Jetzt die Einrichtung erneut starten, sonst weckt der alte Plan."


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("times.rest_days", "[0, 1, 2, 3, 4, 5, 6]"),
        ("times.wake_night_every_h", "3"),
        ("times.legacy_window_start", "20"),
        ("times.quiet_window_end", "5"),
    ],
)
def test_set_of_the_wake_plan_asks_for_the_setup(location, capsys, key, value):
    assert _with_config(location, "set", key, value, "--reason", "Probe") == 0
    assert _output(capsys)[1] == SETUP_AGAIN

    assert _with_config(location, "set", key, value, "--reason", "Probe") == 0
    assert SETUP_AGAIN not in _output(capsys)


def test_set_of_another_setting_does_not_ask_for_the_setup(location, capsys):
    assert _with_config(location, "set", "times.tick_s", "240", "--reason", "Probe") == 0
    assert SETUP_AGAIN not in _output(capsys)


def test_set_already_equal_is_unchanged(location, capsys):
    """If the key already has this value, nothing is written; the check still runs."""
    beforehand = location.config.read_bytes()

    assert _with_config(location, "set", "times.quiet_window_end", "6", "--reason", "Probe") == 0

    output = _output(capsys)
    assert output[0] == "unverändert: times.quiet_window_end ist schon 6"
    assert output[-1] == f"in Ordnung — {location.config}"
    assert location.config.read_bytes() == beforehand
    assert _changes(location) == []


def test_set_with_message_afterwards_returns_1(location, capsys):
    """What is written is written; if the check afterwards has messages, the return is 1."""
    assert (
        _with_config(location, "set", "features.quote_search.enabled", "true", "--reason", "x") == 1
    )

    output = _output(capsys)
    assert output[0] == "gesetzt: features.quote_search.enabled = true"
    assert output[-1].endswith(f"Meldung(en) — {location.config}")
    assert location.config_read()["features"]["quote_search"]["enabled"] is True


def test_set_invalid_value_writes_nothing(location, capsys):
    """ "fünf" for a number returns 2, "nichts geschrieben", file byte-identical."""
    beforehand = location.config.read_bytes()

    assert _with_config(location, "set", "times.quiet_window_end", "fünf", "--reason", "x") == 2

    error = capsys.readouterr().err
    assert error.startswith("nichts geschrieben: times.quiet_window_end")
    assert location.config.read_bytes() == beforehand
    assert not location.config.with_name("config.json" + write.BACKUP).exists()


@pytest.fixture
def budget_location(tmp_path, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    config = {"machine": WITHOUT_PROGRAMS, "ai": {"connector": "claude", "quota": "budget"}}
    return test_locations.fresh_locations(tmp_path / "budget", config=config, example=False)


def test_set_minus_one_writes_no_limit(budget_location, capsys):
    """-1 is read as the value, not as an option."""
    arguments = ("quota_budget.day_usd", "-1", "--reason", "x")
    assert _with_config(budget_location, "set", *arguments) in (0, 1)

    assert _output(capsys)[0] == "gesetzt: quota_budget.day_usd = -1"
    assert budget_location.config_read()["quota_budget"]["day_usd"] == -1


def test_set_another_negative_budget_writes_nothing(budget_location, capsys):
    beforehand = budget_location.config.read_bytes()
    arguments = ("quota_budget.day_usd", "-0.5", "--reason", "x")

    assert _with_config(budget_location, "set", *arguments) == 2

    assert capsys.readouterr().err.startswith("nichts geschrieben: quota_budget.day_usd")
    assert budget_location.config.read_bytes() == beforehand


def test_set_unknown_key_is_rejected(location, capsys):
    """Return 2, the key name on standard error."""
    beforehand = location.config.read_bytes()

    assert _with_config(location, "set", "times.gives_not", "1", "--reason", "x") == 2

    error = capsys.readouterr().err
    assert error.startswith("nichts geschrieben: not in the config register")
    assert "times.gives_not" in error
    assert location.config.read_bytes() == beforehand


def test_set_without_reason_aborts(location, capsys):
    """Without `--reason` an argument error (2); an empty reason is rejected (2)."""
    beforehand = location.config.read_bytes()

    assert _with_config(location, "set", "times.quiet_window_end", "5") == 2
    assert "--reason" in capsys.readouterr().err
    assert _with_config(location, "set", "times.quiet_window_end", "5", "--reason", " ") == 2
    assert "nichts geschrieben: Reason missing" in capsys.readouterr().err
    assert location.config.read_bytes() == beforehand


def test_set_list_as_json(location, capsys):
    """A list comes as JSON and is set as a whole."""
    assert _with_config(location, "set", "times.rest_days", "[6]", "--reason", "Samstag") == 0

    assert _output(capsys)[0] == "gesetzt: times.rest_days = [6]"
    assert location.config_read()["times"]["rest_days"] == [6]


def test_set_text_stays_text(location, capsys):
    """What is not JSON is text; a text that looks like a number comes with `"`."""
    assert _with_config(location, "set", "company.name", "Muster GmbH", "--reason", "x") == 0
    assert _with_config(location, "set", "company.tag", '"5"', "--reason", "x") == 0

    assert location.config_read()["company"] == {"name": "Muster GmbH", "tag": "5"}


def test_set_value_from_a_file(location, capsys, tmp_path):
    """`--value-file` instead of VALUE: the file is read as UTF-8 and then exactly like the value
    on the command line — so quotes, `<`, `>` and umlauts never pass a shell."""
    rest_days = tmp_path / "rest_days.json"
    rest_days.write_text("[3]\n", encoding="utf-8")
    name = tmp_path / "name.txt"
    name.write_text('Müller & "Söhne" <GmbH>\n', encoding="utf-8")

    assert (
        _with_config(
            location, "set", "times.rest_days", "--value-file", str(rest_days), "--reason", "x"
        )
        == 0
    )
    assert _output(capsys)[0] == "gesetzt: times.rest_days = [3]"
    assert (
        _with_config(location, "set", "company.name", "--value-file", str(name), "--reason", "x")
        == 0
    )

    assert location.config_read()["times"]["rest_days"] == [3]
    assert location.config_read()["company"]["name"] == 'Müller & "Söhne" <GmbH>'


def test_set_value_file_unreadable_writes_nothing(location, capsys, tmp_path):
    beforehand = location.config.read_bytes()
    missing = tmp_path / "missing.json"

    assert (
        _with_config(
            location, "set", "times.rest_days", "--value-file", str(missing), "--reason", "x"
        )
        == 2
    )

    error = capsys.readouterr().err
    assert error.startswith("nichts geschrieben: Wertdatei nicht lesbar")
    assert str(missing) in error
    assert location.config.read_bytes() == beforehand


def test_set_value_and_value_file_exactly_one(location, capsys, tmp_path):
    """Both or neither is an argument error (2); nothing is written."""
    file = tmp_path / "value.json"
    file.write_text("5", encoding="utf-8")
    beforehand = location.config.read_bytes()

    assert (
        _with_config(
            location,
            "set",
            "times.quiet_window_end",
            "5",
            "--value-file",
            str(file),
            "--reason",
            "x",
        )
        == 2
    )
    assert _with_config(location, "set", "times.quiet_window_end", "--reason", "x") == 2
    assert location.config.read_bytes() == beforehand


def test_set_switching_on_an_addon_and_its_key(location, capsys):
    """An add-on is switched on in the config (`features.addons`), after which its
    key can be set; both with a line in the change log."""
    with addon_example.mounted():
        value = json.dumps([addon_example.ADDON])
        assert _with_config(location, "set", "features.addons", value, "--reason", "Ein") == 0
        assert _with_config(location, "set", addon_example.KEY, "5", "--reason", "x") == 0

    assert location.config_read()[addon_example.ADDON] == {"limit": 5}
    lines = [z.split("\t")[1:] for z in _changes(location)]
    assert lines == [
        ["config.json:features.addons", value, "Ein"],
        [f"config.json:{addon_example.KEY}", "5", "x"],
    ]


def test_set_key_of_a_disabled_addon_is_rejected(location, capsys):
    """A key of an add-on that is not switched on is not in the register: return 2
    with the name; there is no `--module` (argument error with the name)."""
    beforehand = location.config.read_bytes()

    with addon_example.mounted():
        assert _with_config(location, "set", addon_example.KEY, "5", "--reason", "x") == 2
    assert addon_example.KEY in capsys.readouterr().err
    assert (
        _with_config(location, "set", "enabled", "true", "--modules", "gives_not", "--reason", "x")
        == 2
    )
    assert "gives_not" in capsys.readouterr().err
    assert location.config.read_bytes() == beforehand


def test_set_never_overwrites_a_broken_config(location, capsys):
    location.config_raw("{broken")

    assert _with_config(location, "set", "times.quiet_window_end", "5", "--reason", "x") == 2

    error = capsys.readouterr().err
    assert error.startswith(f"nichts geschrieben: The config is not readable: {location.config}")
    assert location.config.read_text(encoding="utf-8") == "{broken"


def test_set_without_config_folder_names_the_way_back(tmp_path, capsys, monkeypatch):
    file = _default(tmp_path, monkeypatch)
    file.parent.rmdir()

    assert _vbkb("set", "times.quiet_window_end", "5", "--reason", "x") == 2

    error = capsys.readouterr().err
    assert error.startswith(f"nichts geschrieben: Die Anpassung fehlt: {file}")
    assert not file.exists()


# --- vbkb config-reference --------------------------------------------------------------------


def test_config_reference_into_a_folder(tmp_path, capsys, monkeypatch):
    """Core part: the config reference of the config, byte-identical to the generated one."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    target = tmp_path / "target"
    target.mkdir()

    assert _vbkb("config-reference", str(target)) == 0

    location = target / config_reference.FILE_NAME
    assert location.read_bytes() == config_reference.core(wording.CORE).encode("utf-8")
    names = config_reference.addon_names()
    places = [location, *(target / f"config_reference.{name}.json" for name in names)]
    places.append(target / config_reference.OVERVIEW_NAME)
    assert places[-1].read_text(encoding="utf-8") == config_reference.overview(wording.CORE)[0]
    assert capsys.readouterr().out == "".join(
        f"Beipackzettel geschrieben: {place}\n" for place in places
    )
    assert sorted(p.name for p in target.iterdir()) == sorted(p.name for p in places)


def test_config_reference_without_target_goes_to_the_shipped_place(tmp_path, capsys, monkeypatch):
    """Without a target: core slip next to the config module, each add-on into its folder."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    # Extra folders hidden: their add-ons would write into their real folders, never under tmp.
    monkeypatch.setattr(vbkb.addons, "__path__", [str(module_directory.OWN_FOLDER)])
    ship = tmp_path / "vbkb" / "config" / config_reference.FILE_NAME
    ship.parent.mkdir(parents=True)
    names = config_reference.addon_names()
    for name in names:
        (tmp_path / "vbkb" / "addons" / name).mkdir(parents=True)
    monkeypatch.setattr(config_reference, "SHIP", ship)
    overview = tmp_path / "docs" / config_reference.OVERVIEW_NAME
    overview.parent.mkdir()
    monkeypatch.setattr(config_reference, "OVERVIEW", overview)

    assert _vbkb("config-reference") == 0

    assert overview.read_text(encoding="utf-8") == config_reference.overview(wording.CORE)[0]
    assert ship.read_text(encoding="utf-8") == config_reference.core(wording.CORE, system="windows")
    linux = ship.with_name("config_reference_linux.json")
    assert linux.read_text(encoding="utf-8") == config_reference.core(wording.CORE, system="linux")
    windows, _ = config_reference.addons(wording.CORE, system="windows")
    linux_slips, _ = config_reference.addons(wording.CORE, system="linux")
    for name in names:
        own = tmp_path / "vbkb" / "addons" / name / config_reference.FILE_NAME
        assert own.read_text(encoding="utf-8") == windows[name], name
        own_linux = own.with_name("config_reference_linux.json")
        if linux_slips[name] == windows[name]:
            assert not own_linux.exists(), name
        else:
            assert own_linux.read_text(encoding="utf-8") == linux_slips[name], name
    assert (tmp_path / "vbkb" / "addons" / "ai_claude" / "config_reference_linux.json").is_file()


def test_config_reference_missing_target_returns_1(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)

    assert _vbkb("config-reference", str(tmp_path / "missing")) == 1

    assert "Beipackzettel nicht geschrieben" in capsys.readouterr().err
    assert not (tmp_path / "missing").exists()


# --- vbkb test-mail ---------------------------------------------------------------------------


@pytest.fixture
def mail_location(location, tmp_path, monkeypatch):
    secret = tmp_path / "geheim.txt"
    secret.write_text("STOERMELDUNG_SMTP_PASS=Kenn-W0rt!\n", encoding="utf-8")
    location.config_change(
        {
            "company": {"name": "Muster GmbH"},
            "machine": {"secrets_file": str(secret)},
            "features": {
                "alert": {
                    "enabled": False,
                    "recipient": RECIPIENT,
                    "smtp": {"host": "mail.example.org", "user": "scan@example.org"},
                }
            },
        }
    )
    return location, SmtpReplace().insert(monkeypatch)


def test_test_mail_goes_out(mail_location, capsys):
    """The test mail goes to all recipients, even when the fault notice is switched off."""
    location, replace = mail_location

    assert _with_config(location, "test-mail") == 0

    (mail,) = replace.mails
    assert mail.recipient == tuple(RECIPIENT)
    assert _output(capsys) == [f"Probemail verschickt an {', '.join(RECIPIENT)}"]


def test_test_mail_fails_with_reason(mail_location, capsys):
    location, replace = mail_location
    replace.fault = ConnectionRefusedError("Server weg")

    assert _with_config(location, "test-mail") == 1

    (line,) = _output(capsys)
    assert line.startswith("Probemail nicht verschickt:")
    assert "Server weg" in line
    assert "Kenn-W0rt!" not in line


# --- vbkb calibration -------------------------------------------------------------------------

PROPOSALS = "=== terms\ncore_documents: Gutachten\ncore_documents: ab\nfantasie: Wort\n=== end"


@pytest.fixture
def calibration_location(location):
    """A case that was read, and the test connector that returns the suggestions."""
    location.config_change(
        {
            "ai": {"connector": connector_example.NAME, "quota": "brake"},
            connector_example.ADDON: {"answer": PROPOSALS},
        }
    )
    location.case_create("Projekt", "1001_Halle", {"Bericht/a.txt": "eins\n"})
    with connector_example.mounted():
        assert _with_config(location, "run", "--case", "1001") == 0
        yield location


def test_calibration_dry_prints_the_suggestions(calibration_location, capsys):
    """One valid and one too short suggestion and one for an unknown list; `--dry` returns 0, the
    output names each, the rejected ones with reason, the config stays unchanged."""
    capsys.readouterr()
    beforehand = calibration_location.config.read_bytes()

    assert _with_config(calibration_location, "calibration", "--case", "1001", "--dry") == 0

    output = capsys.readouterr().out
    assert "gültig: core_documents: Gutachten" in output
    assert "abgelehnt: core_documents: ab — zu kurz" in output
    assert "abgelehnt: fantasie: Wort — unbekannte Liste" in output
    assert calibration_location.config.read_bytes() == beforehand
    assert _changes(calibration_location) == []


def test_calibration_enters_the_valid_ones(calibration_location, capsys):
    """Without `--dry`, the valid suggestions go under `supplement.read.<list>`, one line per term
    with the occasion in the change log."""
    assert _with_config(calibration_location, "calibration", "--case", "1001_Halle") == 0

    assert calibration_location.config_read()["supplement"]["read"]["core_documents"] == [
        "Gutachten"
    ]
    trigger = wording.text("calibration.trigger", case="1001_Halle")
    (line,) = _changes(calibration_location)
    assert line.split("\t")[1:] == [
        "config.json:supplement.read.core_documents",
        "Gutachten",
        trigger,
    ]
    assert "eingetragen: 1 Begriff(e)" in capsys.readouterr().out


def test_calibration_with_a_cut_off_answer_is_an_error(calibration_location, capsys):
    """Without the closing line: return value 1 and a message; nothing is shown as valid or
    entered."""
    calibration_location.config_change(
        {connector_example.ADDON: {"answer": PROPOSALS.removesuffix("\n=== end")}}
    )
    capsys.readouterr()
    beforehand = calibration_location.config.read_bytes()

    assert _with_config(calibration_location, "calibration", "--case", "1001") == 1

    output = capsys.readouterr().out
    assert "Kalibrierung nicht gelungen: " in output
    assert "gültig" not in output and "eingetragen" not in output
    assert calibration_location.config.read_bytes() == beforehand
    assert _changes(calibration_location) == []


def test_calibration_unknown_case_does_not_ask_the_ai(calibration_location, capsys, monkeypatch):
    """For a number without a case, a clear message; the AI is not asked."""
    places.trap(monkeypatch, "vbkb.tasks.calibration.execute")
    capsys.readouterr()

    assert _with_config(calibration_location, "calibration", "--case", "9999") == 1

    assert _output(capsys) == ["Den Vorgang 9999 gibt es nicht."]


def test_calibration_without_manifest_does_not_ask_the_ai(
    calibration_location, capsys, monkeypatch
):
    calibration_location.case_create("Projekt", "1002_Lager", {"a.txt": "zwei\n"})
    places.trap(monkeypatch, "vbkb.tasks.calibration.execute")
    capsys.readouterr()

    assert _with_config(calibration_location, "calibration", "--case", "1002") == 1

    assert _output(capsys) == [wording.text("calibration.without_manifest")]


def test_calibration_without_ai_does_not_ask(calibration_location, capsys, monkeypatch):
    calibration_location.config_change({"ai": {"connector": ""}})
    places.trap(monkeypatch, "vbkb.tasks.calibration.execute")
    capsys.readouterr()

    assert _with_config(calibration_location, "calibration", "--case", "1001") == 1

    assert "KI abgeschaltet" in capsys.readouterr().out


def test_calibration_without_config_names_the_way_back(tmp_path, capsys, monkeypatch):
    file = _default(tmp_path, monkeypatch)

    assert _vbkb("calibration", "--case", "1001") == 1

    output = capsys.readouterr().out
    assert f"Die Anpassung fehlt: {file}" in output
    assert "-Reset Config" in output
