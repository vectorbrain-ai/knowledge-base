"""Tests of the command `vbkb run --case <no.>`: arguments, output, return value.

The work itself is tested by `test_run.py`; this file covers what is visible on the command
line.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment import places
from tests.test_entry import starter, starter_environment
from vbkb import cli
from vbkb.base import locks, log
from vbkb.config import locations, settings
from vbkb.flows import run, service
from vbkb.storage import dossier_key, pulse
from vbkb.tasks import web_output

PATTERN = r"^(?P<number>\d{3,5})[ _](?P<name>.+)$"


@pytest.fixture
def location(tmp_path, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    config = {
        "storage": {
            "sources": [
                {"type": kind, "number_pattern": PATTERN, "name_underscores": False}
                for kind in ("Projekt", "Angebot")
            ]
        },
        "machine": {"worker": 2},
        "ai": {"connector": "claude", "quota": "brake"},
    }
    return test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)


def _run(location: test_locations.Locations, *arguments: str) -> int:
    return cli.main(["run", *arguments, "--config", str(location.config)])


def test_run_is_in_the_command_table(capsys):
    """Target, prefix arguments (list), help text."""
    command = cli.COMMANDS["run"]
    assert callable(command.target)
    assert isinstance(command.preamble, tuple)
    assert command.help
    assert cli.main([]) == 0
    assert "  run  " in capsys.readouterr().out


def test_case_read_returns_0(location, capsys):
    location.case_create("Projekt", "1001_Halle", {"a.txt": "eins\n"})

    assert _run(location, "--case", "1001") == 0

    output = capsys.readouterr()
    assert "1001_Halle" in output.out
    assert "gelesen" in output.out
    assert "Traceback" not in output.out + output.err


def test_ambiguous_names_the_folders_returns_1(location, capsys):
    """The folder names on the console, never a dossier ID."""
    for rel_path in ("1370 A Halle", "1370 B Halle"):
        location.case_create("Projekt", rel_path, {"a.txt": rel_path})
    assert _run(location, "--case", "1370 A Halle") == 0
    dossier = location.memory / "Projekt" / "1370 A Halle"
    dossier_id = dossier_key.read(dossier).dossier_id
    capsys.readouterr()

    assert _run(location, "--case", "1370") == 1

    output = capsys.readouterr().out
    assert "1370 A Halle" in output and "1370 B Halle" in output
    assert dossier_id not in output


def test_unknown_names_the_input_returns_1(location, capsys):
    assert _run(location, "--case", "9999") == 1
    assert "Den Vorgang 9999 gibt es nicht." in capsys.readouterr().out
    assert list(location.memory.iterdir()) == []


def test_error_with_traceback_returns_1_then_0(location, capsys, monkeypatch):
    """If reading fails, the error
    with the full traceback is in the output (return 1); if it succeeds, return 0 and no
    traceback."""
    location.case_create("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    places.feed(
        monkeypatch, "vbkb.storage.manifest.write", error=RuntimeError("broken"), permanent=True
    )

    assert _run(location, "--case", "1001") == 1
    output = capsys.readouterr().out
    assert "Traceback (most recent call last):" in output
    assert "RuntimeError: broken" in output

    monkeypatch.undo()
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    assert _run(location, "--case", "1001") == 0
    assert "Traceback" not in capsys.readouterr().out


def test_busy_lock_reports_ingest_process_returns_1(location, capsys):
    location.case_create("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    lock = locks.take(run.lock_file(location.work_dir))
    try:
        assert _run(location, "--case", "1001") == 1
    finally:
        locks.release(lock)
    assert "Es läuft bereits ein Ingest-Prozess" in capsys.readouterr().out


def test_startup_check_failed_returns_1(location, capsys):
    location.case_create("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    quotes = location.volume("Angebot")
    shutil.rmtree(quotes)

    assert _run(location, "--case", "1001") == 1
    assert f"Laufwerk Angebot: nicht erreichbar ({quotes})" in capsys.readouterr().out


@pytest.mark.parametrize(
    "arguments",
    [["--help"], ["--help"], ["-h"], ["--case", "1001", "--help"], ["--case", "1", "-h"]],
)
def test_help_does_no_work(arguments, capsys, monkeypatch):
    """Help even after further arguments, return 0, begins with
    "usage: vbkb run ", and no work is done."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    places.trap(monkeypatch, "vbkb.flows.run.case")

    assert cli.main(["run", *arguments]) == 0
    assert capsys.readouterr().out.startswith("usage: vbkb run ")


def test_log_is_set_up_before_anything_else(monkeypatch):
    """Also before the help is evaluated."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    places.trap(monkeypatch, "vbkb.base.log.setup")
    with pytest.raises(places.TrapReachable):
        cli.main(["run", "--help"])


def test_log_file_from_the_environment(location, tmp_path, monkeypatch):
    """If the log file is set, the command's
    output ends up there."""
    file = tmp_path / "run.log"
    monkeypatch.setenv(log.LOG_FILE_VARIABLE, str(file))
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)

    assert _run(location, "--case", "9999") == 1
    sys.stdout.flush()
    assert "Den Vorgang 9999 gibt es nicht." in file.read_text(encoding="utf-8")


def test_without_case_is_an_argument_error(capsys, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    places.trap(monkeypatch, "vbkb.flows.run.case")
    assert cli.main(["run"]) == 2
    assert "--case" in capsys.readouterr().err


# --- Config missing at the usual location: the way back -----------------------------------


def _default(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    file = tmp_path / "Programme" / locations.CONFIGURATION / "pipeline" / "config.json"
    monkeypatch.setattr(locations, "config_default", lambda code_folder=None: file)
    return file


def test_without_config_the_way_back_folder_present(tmp_path, capsys, monkeypatch):
    """Abort with the
    way back, not with the missing value for the memory. Config folder present, only the file
    is missing."""
    file = _default(tmp_path, monkeypatch)
    configuration = file.parent.parent
    file.parent.mkdir(parents=True)

    assert cli.main(["run", "--case", "1001"]) == 1

    output = capsys.readouterr().out
    assert f"The config is missing: {file}" in output
    assert f"Der Konfigurationsordner {configuration} ist da" in output
    assert "-Reset Config" in output
    assert str(configuration) in output
    assert "machine.memory" not in output
    assert not (tmp_path / "Programme" / "memory").exists()


def test_without_config_the_way_back_folder_missing(tmp_path, capsys, monkeypatch):
    """Variant "folder missing entirely": only visible after a renamed folder."""
    file = _default(tmp_path, monkeypatch)
    configuration = file.parent.parent

    assert cli.main(["run", "--case", "1001"]) == 1

    output = capsys.readouterr().out
    assert f"der Konfigurationsordner {configuration} fehlt ganz" in output
    assert f"im Arbeitsordner {configuration.parent} nach {locations.CONFIGURATION}*" in output
    assert "-MachineType scan" in output
    assert "machine.memory" not in output


def test_explicit_config_missing_without_way_back(tmp_path, capsys, monkeypatch):
    """If the file is named explicitly, there is no shipped state for it."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    missing = tmp_path / "config.json"

    assert cli.main(["run", "--case", "1", "--config", str(missing)]) == 1

    output = capsys.readouterr().out
    assert f"The config is missing: {missing}" in output
    assert "-Reset" not in output


def test_through_vbkb_cmd_return_value_and_umlauts(location):
    """A real process through the starter of this system (`vbkb.cmd`, `vbkb.sh`): read returns 0,
    unknown 1; the text comes out with umlauts and em dash."""
    location.case_create("Projekt", "1001_Häuser", {"a.txt": "eins\n"})
    environment = {
        k: v for k, v in starter_environment().items() if k.upper() != log.LOG_FILE_VARIABLE
    }

    def vbkb(*arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [*starter(), "run", *arguments, "--config", str(location.config)],
            cwd=location.root,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
        )

    was_read = vbkb("--case", "1001")
    assert was_read.returncode == 0, was_read.stdout + was_read.stderr
    assert "Projekt 1001_Häuser: gelesen —" in was_read.stdout

    unknown = vbkb("--case", "9999")
    assert unknown.returncode == 1
    assert "Den Vorgang 9999 gibt es nicht." in unknown.stdout


def test_relative_config_is_relative_to_the_current_folder(location, monkeypatch, capsys):
    location.case_create("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    monkeypatch.chdir(location.config.parent)
    rel = os.path.basename(location.config)

    assert cli.main(["run", "--case", "1001", "--config", rel]) == 0
    assert (location.memory / "Projekt" / "1001_Halle").is_dir()


# --- vbkb run --sweep / --poll --------------------------------------------------------------


def test_poll_by_hand_reads_and_returns_0(location, capsys):
    """`vbkb run --poll`: new cases read, return 0, the run's sentence in the output."""
    location.case_create("Projekt", "1001_Halle", {"a.txt": "eins\n"})

    assert _run(location, "--poll") == 0

    assert "Poll fertig: 1 gelesen, 0 gescheitert, 0 übergangen." in capsys.readouterr().out
    assert (location.memory / "Projekt" / "1001_Halle" / "_Project.md").is_file()


def test_sweep_by_hand_reads_and_returns_0(location, capsys, monkeypatch):
    """`vbkb run --sweep` (with `--all` every case): return 0; process `hand` in the system log."""
    location.case_create("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    called = places.with_write(monkeypatch, "vbkb.flows.run.sweep")

    assert _run(location, "--sweep") == 0
    assert _run(location, "--sweep", "--all") == 0

    output = capsys.readouterr().out
    assert "Sweep fertig: 1 gelesen" in output
    assert [a.kwargs["all_"] for a in called.calls] == [False, True]


def test_sweep_busy_returns_1(location, capsys):
    """If another ingest holds the lock, the run is skipped: return 1."""
    lock = locks.take(run.lock_file(location.work_dir))
    try:
        assert _run(location, "--sweep") == 1
    finally:
        locks.release(lock)
    assert "übersprungen" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("language", "beginning", "line"),
    [
        ("de", "Startprüfung gescheitert:\n", "Laufwerk Angebot: nicht erreichbar"),
        ("en", "Start check failed:\n", "Volume Angebot: not reachable"),
    ],
)
def test_calibration_startup_check_failed(location, capsys, language, beginning, line):
    """`vbkb calibration` shows the failed startup check like the run, in the language of the
    config, not the English text of the exception."""
    location.config_change({"language": language})
    shutil.rmtree(location.volume("Angebot"))

    assert cli.main(["calibration", "--case", "1001", "--config", str(location.config)]) == 1
    out = capsys.readouterr().out
    assert out.startswith(beginning + line), out


def test_poll_startup_check_failed_returns_1(location, capsys):
    shutil.rmtree(location.volume("Angebot"))

    assert _run(location, "--poll") == 1
    assert "Laufwerk Angebot: nicht erreichbar" in capsys.readouterr().out


@pytest.mark.parametrize(
    "arguments",
    [
        ["--poll", "--sweep"],
        ["--poll", "--case", "1"],
        ["--poll", "--all"],
        ["--case", "1", "--all"],
        ["--case", "1", "--one"],
    ],
)
def test_run_wrong_combination_is_an_argument_error(arguments, capsys, monkeypatch):
    """Exactly one of `--case`, `--sweep`, `--poll`; `--all` only with `--sweep`, `--one` not with
    `--case`: otherwise return 2 and no work done."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    for place in ("case", "sweep", "poll"):
        places.trap(monkeypatch, f"vbkb.flows.run.{place}")

    assert cli.main(["run", *arguments]) == 2
    assert capsys.readouterr().err


def test_poll_without_config_the_way_back(tmp_path, capsys, monkeypatch):
    """For the run of a case: without a config at the usual location, the way back."""
    file = _default(tmp_path, monkeypatch)

    assert cli.main(["run", "--poll"]) == 1

    output = capsys.readouterr().out
    assert f"The config is missing: {file}" in output
    assert "machine.memory" not in output


# --- vbkb service ---------------------------------------------------------------------------


def test_service_is_in_the_command_table(capsys, monkeypatch):
    """Every command has a start part; help does no work."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    command = cli.COMMANDS["service"]
    assert callable(command.target) and isinstance(command.preamble, tuple) and command.help
    places.trap(monkeypatch, "vbkb.flows.service.launch")

    assert cli.main(["service", "--help"]) == 0
    assert capsys.readouterr().out.startswith("usage: vbkb service ")
    cli.main([])
    assert "  service  " in capsys.readouterr().out


def test_service_sets_up_the_log_before_anything_else(monkeypatch):
    """Every start part sets up the log."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    places.trap(monkeypatch, "vbkb.base.log.setup")
    with pytest.raises(places.TrapReachable):
        cli.main(["service", "--help"])


def test_second_service_ends_with_0(location, capsys):
    """On the command line: if one is already running, the second ends at once,
    harmlessly."""
    lock = locks.take(service.lock_file(location.work_dir))
    try:
        assert cli.main(["service", "--config", str(location.config)]) == 0
    finally:
        locks.release(lock)
        log.setup()
    assert "läuft bereits" in capsys.readouterr().out


def test_service_without_config_the_way_back(tmp_path, capsys, monkeypatch):
    """If the config is missing at the usual location, it ends with the way back (1)."""
    file = _default(tmp_path, monkeypatch)

    assert cli.main(["service"]) == 1

    output = capsys.readouterr().out
    assert f"The config is missing: {file}" in output
    assert "-Reset Config" in output


def test_service_runs_rounds_until_aborted(location, monkeypatch):
    """`vbkb service` runs round after round; an abort during the pause goes through, and the lock
    is free afterwards."""
    location.case_create("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    places.feed(monkeypatch, "vbkb.base.clock.sleep")

    try:
        with pytest.raises(places.ProcessDies):
            cli.main(["service", "--config", str(location.config)])
    finally:
        log.setup()

    assert (location.memory / "Projekt" / "1001_Halle" / "_Project.md").is_file()
    assert not locks.occupied(service.lock_file(location.work_dir))


def test_service_gets_the_connector_after_the_config(location, monkeypatch):
    """`vbkb service` passes the path to the AI connector on; the tick loads the connector
    named by `ai.connector` and writes its state into the heartbeat."""
    location.config_change({"ai": {"connector": connector_example.NAME}})
    places.feed(monkeypatch, "vbkb.base.clock.sleep")

    with connector_example.mounted():
        try:
            with pytest.raises(places.ProcessDies):
                cli.main(["service", "--config", str(location.config)])
        finally:
            log.setup()

    round_ = settings.for_round(settings.start(location.config))
    content = json.loads((locations.compose(round_).inbox / pulse.FILE).read_text(encoding="utf-8"))
    assert content["ai_condition"]["connector"]["name"] == connector_example.NAME
    web = location.memory / round_.value("dossier.web_folder")
    assert (web / web_output.AI_PAGE).is_file()


# --- Way back and dispatcher ---------------------------------------------------------------


@pytest.mark.parametrize("folder_present", [True, False])
def test_way_back_names_no_script_of_the_workstation(tmp_path, folder_present):
    """The memory is the interface to the workstation: the way back names the setup route, no
    script under `.claude` and no place in the user profile."""
    file = tmp_path / locations.CONFIGURATION / "pipeline" / "config.json"
    if folder_present:
        file.parent.mkdir(parents=True)

    text = cli.rel_path_back(file)

    assert ".claude" not in text
    assert "USERPROFILE" not in text
    assert "Einrichtungsweg" in text


def test_dispatcher_does_not_overwrite_sys_argv(monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    monkeypatch.setattr(sys, "argv", ["vbkb", "x"])

    cli.main(["run", "--help"])

    assert sys.argv == ["vbkb", "x"]
