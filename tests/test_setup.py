"""Setup path `vbkb_setup.ps1`: dry run of the tasks, check of the locations, start, reset.

The script lies next to `vbkb.cmd` and is not Python. It is tested as a real PowerShell
process; no test creates a task in the Task Scheduler (dry run and display write them only
as text). Plus the guard: no Python module sets up the Task Scheduler, queries it or
presupposes it.
"""

import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import cli
from vbkb.base import log
from vbkb.tasks import docs as docs_task

CODE_FOLDER = Path(__file__).resolve().parent.parent
SCRIPT = CODE_FOLDER / "vbkb_setup.ps1"
NAMES = ("vbkb-service", "vbkb-ai", "vbkb-reconcile")
# Names up to 0.8.0; -Setup and -Remove take tasks of these names out.
OLD_NAMES = ("Wissensdatenbank Dauerbetrieb", "Wissensdatenbank KI", "Wissensdatenbank Abgleich")

only_windows = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell and Task Scheduler")


def _environment(**extra: str) -> dict[str, str]:
    # Without PSModulePath: started from PowerShell 7 (as on the GitHub runner), Windows
    # PowerShell would inherit its module paths and miss its own commands.
    environment = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("PYTHONPATH", "VIRTUAL_ENV", "PSMODULEPATH", log.LOG_FILE_VARIABLE)
    }
    environment.update(extra)
    return environment


def _script(*arguments: str, environment: dict[str, str] | None = None):
    return subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(SCRIPT),
            *arguments,
        ],
        cwd=CODE_FOLDER,
        env=environment or _environment(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )


def _task_in_computer() -> list[str]:
    """The tasks of this name in the Task Scheduler, read only."""
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Get-ScheduledTask -TaskName 'vbkb-*', 'Wissensdatenbank*' "
            "-ErrorAction SilentlyContinue | ForEach-Object { $_.TaskPath + $_.TaskName }",
        ],
        env=_environment(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    return sorted(result.stdout.split())


def _output(result) -> str:
    return result.stdout + result.stderr


@pytest.fixture
def location(tmp_path):
    return test_locations.fresh_locations(
        tmp_path / "locations",
        config={"ai": {"connector": "claude", "quota": "brake"}},
        example=False,
    )


# --- The script itself --------------------------------------------------------------------------


def test_script_lies_next_to_vbkb_cmd_and_is_pure_ascii():
    """Windows PowerShell reads a script without a byte mark as ANSI: umlauts in it would be
    garbled. The script therefore writes ae, oe, ue like `vbkb.cmd`."""
    assert SCRIPT.parent == (CODE_FOLDER / "vbkb.cmd").parent
    raw = SCRIPT.read_bytes()
    assert raw.isascii()
    assert not raw.startswith(b"\xef\xbb\xbf")


def test_linux_script_lies_next_to_vbkb_sh_with_lf():
    """Under Linux `vbkb_setup.sh` takes the part of the script, next to `vbkb.sh`: bash, line ends
    LF (on both systems, `.gitattributes`), ASCII like its Windows sibling; it names neither
    Python nor the AI."""
    linux = CODE_FOLDER / "vbkb_setup.sh"
    assert linux.parent == (CODE_FOLDER / "vbkb.sh").parent
    raw = linux.read_bytes()
    assert raw.startswith(b"#!/usr/bin/env bash\n")
    assert b"\r" not in raw
    assert raw.isascii()
    text = raw.decode("ascii").lower()
    assert "python" not in text
    assert "claude" not in text


def test_script_names_neither_python_nor_the_ai():
    """No Python in the setup path; it does not know the AI (only the connector)."""
    text = SCRIPT.read_text(encoding="ascii").lower()
    assert "python" not in text
    assert "claude" not in text


GERMAN_WORDS = re.compile(
    r"\b(?:Aufgaben?|nicht|nichts|Fertig|Startet|bisherige|Probe|Orte|Ordnung|geaendert|"
    r"angelegt|eingerichtet|herausgenommen|wuerde|taeglich|Gedaechtnis|Anpassung|Rueckgabe|"
    r"Zuruecksetzen|abgebrochen|Rechnertyp|liegt|Laufwerk|endete|warte|einrichtung|Aufruf|"
    r"falsch|Dauerbetrieb|Abgleich)\b",
    re.IGNORECASE,
)


def _string_literals(script: str) -> list[str]:
    """The string literals of the script, without the help block at the top."""
    code = script.split("#>", 1)[1]
    code = "\n".join(line for line in code.splitlines() if not line.lstrip().startswith("#"))
    return re.findall(r"'[^'\n]*'|\"(?:[^\"`\n]|`.)*\"", code)


def test_the_script_speaks_english():
    """The package is English: what the script shows, reports and logs carries no German word;
    only the task names up to 0.8.0 stay, so that the setup can take them out."""
    script = SCRIPT.read_text(encoding="ascii")
    hits = [
        literal
        for literal in _string_literals(script)
        if GERMAN_WORDS.search(literal) and literal.strip("'\"") not in OLD_NAMES
    ]
    assert hits == []
    assert not GERMAN_WORDS.search(script.split("#>", 1)[0])


def test_the_old_task_names_stand_in_one_place_and_are_taken_out():
    """An update from 0.8.0 would otherwise leave the old tasks next to the new ones: -Setup and
    -Remove take them out; the old names stand in exactly one place."""
    script = SCRIPT.read_text(encoding="ascii")
    for name in OLD_NAMES:
        assert script.count(f"'{name}'") == 1, name
    place = script.index(f"'{OLD_NAMES[0]}'")
    assert "names up to 0.8.0" in script[script.rfind("\n\n", 0, place) : place]
    for action in ("Invoke-Setup", "Invoke-Remove"):
        body = script.split(f"function {action} {{", 1)[1].split("\nfunction ", 1)[0]
        assert "Remove-OldTask" in body, action


@only_windows
def test_removal_as_dry_run_takes_no_old_task_out(location):
    """A trial only names old tasks that are present; it removes nothing."""
    beforehand = _task_in_computer()

    result = _script("-Remove", "-DryRun")

    output = _output(result)
    assert result.returncode == 0, output
    assert "Old task taken out" not in output
    for line in output.splitlines():
        if line.startswith("would take out (name up to 0.8.0): "):
            assert line.split(": ", 1)[1] in OLD_NAMES
    assert _task_in_computer() == beforehand


def test_the_way_back_names_the_switches_of_the_script():
    """What `vbkb` names as the way back, the script understands."""
    text = cli.rel_path_back(Path("C:/a/Konfig/pipeline/anpassung.json"))
    switch = set(re.findall(r"(?<!\S)-([A-Z][A-Za-z]+)\b", text))
    assert switch == {"Reset", "MachineType"}
    script = SCRIPT.read_text("ascii")
    for name in switch:
        assert re.search(rf"\[\w+\]\${name}\b", script), name


# --- Display and dry run ---------------------------------------------------------------------


@only_windows
def test_without_switch_it_shows_the_three_tasks_and_changes_nothing(location):
    beforehand = _task_in_computer()

    result = _script("-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 0, output
    for name in NAMES:
        assert f'Task "{name}"' in output
    assert "at logon of" in output
    assert "then every 15 minutes" in output
    assert "daily at 04:30" in output
    assert "-Run Service" in output
    assert "-Run Ai" in output
    assert "-Run Reconcile" in output
    assert "vbkb.cmd service" in output
    assert "vbkb.cmd ai-run" in output
    assert "vbkb.cmd reconcile" in output
    assert "Locations fine" in output
    assert "nothing changed" in output
    assert list(location.memory.iterdir()) == []
    assert _task_in_computer() == beforehand


@only_windows
def test_time_of_the_reconcile_is_selectable(location):
    result = _script("-Config", str(location.config), "-ReconcileAt", "03:15")

    assert result.returncode == 0, _output(result)
    assert "daily at 03:15" in _output(result)
    assert "04:30" not in _output(result)


@only_windows
def test_a_nonsensical_time_sets_nothing_up(location):
    result = _script("-Config", str(location.config), "-ReconcileAt", "25:00", "-Setup")

    assert result.returncode != 0
    assert list(location.memory.iterdir()) == []


@only_windows
def test_setup_as_dry_run_creates_no_task_but_the_docs(location):
    """Dry-run mode: the tasks only as text; everything else as with setup — afterwards the docs
    are in the memory."""
    beforehand = _task_in_computer()

    result = _script("-Setup", "-DryRun", "-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 0, output
    for name in NAMES:
        assert f'Task "{name}"' in output
    assert "Trial: no task created" in output
    assert "Task created" not in output
    docs = location.memory / docs_task.FOLDER
    assert (docs / "LIESMICH.md").is_file()
    assert _task_in_computer() == beforehand


@only_windows
def test_setup_as_dry_run_a_second_time_renews_the_docs(location):
    """The same script serves the package update: setting up once more replaces the docs
    completely."""
    assert _script("-Setup", "-DryRun", "-Config", str(location.config)).returncode == 0
    docs = location.memory / docs_task.FOLDER
    (docs / "old.md").write_text("alt\n", encoding="utf-8")

    result = _script("-Setup", "-DryRun", "-Config", str(location.config))

    assert result.returncode == 0, _output(result)
    assert not (docs / "old.md").exists()
    assert (docs / "LIESMICH.md").is_file()


@only_windows
def test_removal_as_dry_run_names_the_three_and_removes_nothing(location):
    beforehand = _task_in_computer()

    result = _script("-Remove", "-DryRun")

    output = _output(result)
    assert result.returncode == 0, output
    for name in NAMES:
        assert name in output
    assert "Trial: nothing taken out" in output
    assert _task_in_computer() == beforehand


@only_windows
def test_the_tasks_name_only_existing_files_in_their_spelling(location):
    """Every file that the tasks start exists in the code folder, in lower case like the file;
    service and AI start at logon."""
    result = _script("-Config", str(location.config))

    mentioned = set(re.findall(r"[\w.-]+\.(?:cmd|ps1)\b", result.stdout))
    assert mentioned == {"vbkb.cmd", "vbkb_setup.ps1"}
    present = {p.name for p in CODE_FOLDER.iterdir() if p.is_file()}
    assert mentioned <= present
    assert all(name == name.lower() and name.startswith("vbkb") for name in mentioned)
    blocks = result.stdout.split('Task "')[1:]
    near_login = sorted(b.split('"')[0] for b in blocks if "at logon of" in b)
    assert near_login == ["vbkb-ai", "vbkb-service"]


@only_windows
def test_without_a_readable_config_it_sets_nothing_up(tmp_path):
    missing = tmp_path / "missing" / "config.json"

    result = _script("-Setup", "-DryRun", "-Config", str(missing))

    assert result.returncode == 1
    # The first step of the setup (vbkb ai-agent) already stops on the unreadable config.
    assert "Nothing set up: vbkb ai-agent" in _output(result)


# --- Check of the locations ------------------------------------------------------------------


@only_windows
@pytest.mark.parametrize("key", ["memory", "log_folder"])
def test_memory_or_log_dir_under_a_file_store_root(location, key):
    """Taken out of the start check of the service: if the memory or the log dir lies under a
    volume of the file store, the scan machine reads itself in."""
    under = location.volume(location.types[0]) / "_vbkb"
    under.mkdir()
    location.config_change({"machine": {key: str(under)}})

    result = _script("-Setup", "-DryRun", "-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 1, output
    assert f"machine.{key} lies under the volume" in output
    assert "Nothing set up" in output
    assert not (location.memory / docs_task.FOLDER).exists()


@only_windows
def test_same_root_in_another_spelling_counts_too(location):
    """Windows does not distinguish upper and lower case in the path; a trailing slash does not
    count."""
    root = str(location.volume(location.types[0]))
    location.config_change({"machine": {"log_folder": root.upper() + "\\"}})

    result = _script("-Config", str(location.config))

    assert result.returncode == 1
    assert "machine.log_folder lies under the volume" in _output(result)


@only_windows
def test_a_neighbor_with_the_same_beginning_is_not_below(location):
    neighbor = Path(str(location.volume(location.types[0])) + "_vbkb")
    neighbor.mkdir()
    location.config_change({"machine": {"log_folder": str(neighbor)}})

    result = _script("-Config", str(location.config))

    assert result.returncode == 0, _output(result)
    assert "Locations fine" in _output(result)


@only_windows
def test_umlauts_in_the_path_are_compared_correctly(tmp_path):
    """The values come as UTF-8 from `vbkb value`; an umlaut must not upset the comparison."""
    location = test_locations.fresh_locations(
        tmp_path / "Häuser Übersicht",
        config={"ai": {"connector": "claude", "quota": "brake"}},
        example=False,
    )
    under = location.volume(location.types[0]) / "Gedächtnis"
    under.mkdir()
    location.config_change({"machine": {"memory": str(under)}})

    result = _script("-Config", str(location.config))

    assert result.returncode == 1, _output(result)
    assert "machine.memory lies under the volume" in _output(result)


@only_windows
@pytest.mark.parametrize("key", ["work_dir", "log_folder"])
def test_work_and_log_dir_not_on_the_network(location, key):
    """The work dir and the log dir (ledger, SQLite) must lie locally, no UNC path; reported at
    setup, not in the run."""
    location.config_change({"machine": {key: "\\\\rechner\\freigabe\\vbkb"}})

    result = _script("-Config", str(location.config))

    assert result.returncode == 1
    assert f"machine.{key} lies on the network" in _output(result)


# --- Start by the task -----------------------------------------------------------------------


@only_windows
def test_start_waits_for_the_memory_and_writes_the_start_log(location):
    """If the memory is missing, the start waits at most the waiting time and starts anyway; what
    happens before the program and what the service reports at start is in
    `_service_start.log` in the log dir."""
    rel_path = location.root / "memory_rel_path"
    location.config_change({"machine": {"memory": str(rel_path), "work_dir": ""}})

    result = _script("-Run", "Service", "-Config", str(location.config), "-WaitSeconds", "2")

    assert result.returncode == 1, _output(result)
    log = (location.log_folder / "_service_start.log").read_text(encoding="utf-8-sig")
    assert f"waiting for the memory {rel_path}" in log
    assert "not reachable after 2 s, starting anyway" in log
    assert "machine.work_dir" in log
    assert "vbkb.cmd service ended with 1" in log
    assert not (location.log_folder / "_service.log").exists()


@only_windows
def test_start_without_config_writes_to_the_default_folder(tmp_path):
    """Without a readable config there is no set log dir: then
    `%USERPROFILE%\\vbkb-logs`."""
    profile = tmp_path / "profile"
    profile.mkdir()
    missing = tmp_path / "missing" / "config.json"

    result = _script(
        "-Run",
        "Ai",
        "-Config",
        str(missing),
        "-WaitSeconds",
        "0",
        environment=_environment(USERPROFILE=str(profile)),
    )

    assert result.returncode == 1, _output(result)
    log = (profile / "vbkb-logs" / "_ai_start.log").read_text(encoding="utf-8-sig")
    assert "Log folder not readable" in log
    assert "vbkb.cmd ai-run ended with 1" in log


@only_windows
def test_start_does_not_create_a_missing_log_folder(location, tmp_path):
    """No self-healing: a lost log folder is never replaced by an empty one at start.
    The start log goes to the default folder with a note; the program's start check reports
    the missing folder."""
    location.log_folder.rmdir()
    profile = tmp_path / "profile"
    profile.mkdir()

    result = _script(
        "-Run",
        "Reconcile",
        "-Config",
        str(location.config),
        environment=_environment(USERPROFILE=str(profile)),
    )

    assert not location.log_folder.exists(), _output(result)
    log = (profile / "vbkb-logs" / "_reconcile.log").read_text(encoding="utf-8-sig")
    assert f"Log folder missing: {location.log_folder}" in log
    assert f"vbkb.cmd reconcile ended with {result.returncode}" in log


@only_windows
def test_setup_as_dry_run_creates_no_log_folder_but_reports_it(location):
    """A trial creates nothing: a missing log folder is only named as one that would be created
    (the real setup creates it once; no test runs it, it would create tasks)."""
    location.log_folder.rmdir()

    result = _script("-Setup", "-DryRun", "-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 0, output
    assert not location.log_folder.exists()
    assert f"Log folder would be created: {location.log_folder}" in output
    assert "Log folder created:" not in output


@only_windows
def test_start_of_the_reconcile_names_its_log_file(location):
    """The reconcile gets `_reconcile.log` via the environment variable of the log file and does
    not wait for the memory."""
    rel_path = location.root / "memory_rel_path"
    location.config_change({"machine": {"memory": str(rel_path)}})

    result = _script("-Run", "Reconcile", "-Config", str(location.config))

    log = (location.log_folder / "_reconcile.log").read_text(encoding="utf-8-sig")
    assert "waiting for the memory" not in log
    assert f"vbkb.cmd reconcile ended with {result.returncode}" in log
    assert len(log.splitlines()) > 2


# --- `vbkb ai-quota` first ------------------------------------------------------------------

QUOTA_MARK = "QUOTA-CALLED"
AGENT_MARK = "AGENT-CALLED"
CONNECTOR_READ = '"value" "ai.connector"'


def _quota_bench(tmp_path: Path) -> tuple[Path, Path]:
    """A copy of the script next to a stand-in `vbkb.cmd`: it notes every call in a file, answers
    `ai-agent` (a mark and `STAND_IN_AGENT_CODE`) and `ai-quota` itself (a mark and the return
    value from `STAND_IN_QUOTA_CODE`) and passes
    everything else on to the real `vbkb.cmd`."""
    code = tmp_path / "code"
    code.mkdir()
    (code / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    (code / "vbkb.cmd").write_text(
        "@echo off\r\n"
        'echo %*>>"%STAND_IN_LOG%"\r\n'
        'if /i "%~1"=="ai-agent" goto agent\r\n'
        'if /i "%~1"=="ai-quota" goto quota\r\n'
        'if /i "%~1"=="value" if /i "%~2"=="ai.connector" goto connector\r\n'
        f'call "{CODE_FOLDER / "vbkb.cmd"}" %*\r\n'
        "exit /b %ERRORLEVEL%\r\n"
        ":agent\r\n"
        f"echo {AGENT_MARK} %*\r\n"
        "exit /b %STAND_IN_AGENT_CODE%\r\n"
        ":quota\r\n"
        f"echo {QUOTA_MARK} %*\r\n"
        "exit /b %STAND_IN_QUOTA_CODE%\r\n"
        ":connector\r\n"
        "if defined STAND_IN_CONNECTOR_CODE echo no connector 1>&2\r\n"
        "if defined STAND_IN_CONNECTOR_CODE exit /b %STAND_IN_CONNECTOR_CODE%\r\n"
        'if /i not "%STAND_IN_CONNECTOR%"=="none" echo probe_connector\r\n'
        "exit /b 0\r\n",
        encoding="ascii",
    )
    return code / SCRIPT.name, tmp_path / "calls.log"


def _quota_run(
    tmp_path: Path, *arguments: str, code: int = 0, agent_code: int = 0, **stand_in: str
):
    script, log_file = _quota_bench(tmp_path)
    environment = _environment(
        STAND_IN_LOG=str(log_file),
        STAND_IN_QUOTA_CODE=str(code),
        STAND_IN_AGENT_CODE=str(agent_code),
        **stand_in,
    )
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            *arguments,
        ],
        cwd=CODE_FOLDER,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    calls = log_file.read_text(encoding="ascii").splitlines() if log_file.exists() else []
    # The read of `ai.connector` always comes first and is not what the tests look at.
    return result, [c.strip() for c in calls if not c.strip().startswith(CONNECTOR_READ)]


@only_windows
def test_quota_comes_first_and_only_shows_without_a_real_setup(location, tmp_path):
    for arguments in (("-Setup", "-DryRun"), ()):
        folder = tmp_path / f"run{len(arguments)}"
        folder.mkdir()
        result, calls = _quota_run(folder, *arguments, "-Config", str(location.config))

        output = _output(result)
        assert result.returncode == 0, output
        assert calls[0].startswith("ai-agent --show")
        assert calls[0].endswith(str(location.config) + '"')
        assert calls[1].startswith("ai-quota --show")
        assert calls[1].endswith(str(location.config) + '"')
        assert output.index(AGENT_MARK) < output.index(QUOTA_MARK) < output.index('Task "')


@only_windows
def test_quota_without_dry_run_is_called_without_show(location, tmp_path):
    """Plain `-Setup` lets the program ask; the stand-in answers 1, so nothing is set up."""
    result, calls = _quota_run(tmp_path, "-Setup", "-Config", str(location.config), code=1)

    assert result.returncode == 1
    assert calls[0].startswith("ai-agent")
    assert "--show" not in calls[0]
    assert calls[1].startswith("ai-quota")
    assert "--show" not in calls[1]


@pytest.mark.parametrize("arguments", [("-Setup", "-DryRun"), ("-Setup",), ()])
@only_windows
def test_quota_failing_sets_nothing_up(location, tmp_path, arguments):
    result, calls = _quota_run(tmp_path, *arguments, "-Config", str(location.config), code=1)

    output = _output(result)
    assert result.returncode == 1
    assert "Nothing set up: vbkb ai-quota" in output
    assert 'Task "' not in output
    assert len(calls) == 2
    assert list(location.memory.iterdir()) == []


@pytest.mark.parametrize("arguments", [("-Setup", "-DryRun"), ("-Setup",), ()])
@only_windows
def test_agent_failing_sets_nothing_up_and_quota_is_not_called(location, tmp_path, arguments):
    result, calls = _quota_run(tmp_path, *arguments, "-Config", str(location.config), agent_code=1)

    output = _output(result)
    assert result.returncode == 1
    assert "Nothing set up: vbkb ai-agent" in output
    assert "vbkb check" in output
    assert QUOTA_MARK not in output
    assert 'Task "' not in output
    assert len(calls) == 1
    assert calls[0].startswith("ai-agent")
    assert list(location.memory.iterdir()) == []


@only_windows
def test_without_a_connector_quota_is_skipped_and_the_setup_goes_on(location, tmp_path):
    result, calls = _quota_run(
        tmp_path,
        "-Setup",
        "-DryRun",
        "-Config",
        str(location.config),
        code=1,
        STAND_IN_CONNECTOR="none",
    )

    output = _output(result)
    assert result.returncode == 0, output
    assert calls[0].startswith("ai-agent")
    assert not any(call.startswith("ai-quota") for call in calls)
    assert QUOTA_MARK not in output
    assert "Trial: no task created" in output


@only_windows
def test_an_unreadable_connector_stops_the_setup(location, tmp_path):
    result, calls = _quota_run(
        tmp_path,
        "-Setup",
        "-DryRun",
        "-Config",
        str(location.config),
        STAND_IN_CONNECTOR_CODE="1",
    )

    output = _output(result)
    assert result.returncode == 1
    assert "Nothing set up: config not readable (vbkb value ai.connector" in output
    assert "vbkb check" in output
    assert not any(call.startswith("ai-quota") for call in calls)
    assert 'Task "' not in output
    assert list(location.memory.iterdir()) == []


@only_windows
def test_no_quota_call_for_run_remove_and_reset(location, tmp_path):
    cases = [
        ("-Run", "Reconcile", "-Config", str(location.config)),
        ("-Remove", "-DryRun", "-Config", str(location.config)),
        ("-Reset", "Config", "-ConfigFolder", str(tmp_path / "missing")),
    ]
    for number, arguments in enumerate(cases):
        folder = tmp_path / f"case{number}"
        folder.mkdir()
        _result, calls = _quota_run(folder, *arguments, code=1)

        assert not any(call.startswith(("ai-agent", "ai-quota")) for call in calls), arguments


# --- Reset ----------------------------------------------------------------------------------


def _scan_computer(root: Path, *, setup: dict | None, pipeline: bool = True) -> dict:
    """Work directory with config folder and, next to it, the delivered state of the scan
    machine."""
    configuration = root / "program" / "Konfig"
    original = root / "program" / "Konfig.delivered"
    original.mkdir(parents=True)
    if pipeline:
        (original / "pipeline").mkdir()
        (original / "pipeline" / "config.json").write_text('{"new": 1}\n', encoding="utf-8")
    (configuration / "pipeline").mkdir(parents=True)
    (configuration / "pipeline" / "config.json").write_text('{"old": 1}\n', encoding="utf-8")
    if setup is not None:
        (configuration / "workplace").mkdir()
        (configuration / "workplace" / "setup.json").write_text(json.dumps(setup), encoding="utf-8")
    return {"configuration": configuration}


def _back_set(configuration: Path, *further: str):
    return _script("-Reset", "Config", "-ConfigFolder", str(configuration), *further)


@only_windows
def test_reset_renames_and_installs_the_delivered_state(tmp_path):
    locations = _scan_computer(tmp_path, setup=None)
    (locations["configuration"] / "workplace").mkdir()
    (locations["configuration"] / "workplace" / "setup.json").write_text(
        json.dumps({"computer_kind": "scan"}),
        encoding="utf-8",
    )
    configuration = locations["configuration"]
    today = date.today().isoformat()

    result = _back_set(configuration)

    output = _output(result)
    assert result.returncode == 0, output
    backup = configuration.parent / f"Konfig.{today}"
    assert json.loads((backup / "pipeline" / "config.json").read_text("utf-8")) == {"old": 1}
    assert json.loads((configuration / "pipeline" / "config.json").read_text("utf-8")) == {"new": 1}
    assert "is reset to the delivered state (scan)" in output
    assert str(backup) in output

    second = _back_set(configuration, "-MachineType", "scan")

    assert second.returncode == 0, _output(second)
    assert (configuration.parent / f"Konfig.{today}-2" / "pipeline" / "config.json").is_file()


@only_windows
def test_reset_without_a_previous_folder(tmp_path):
    locations = _scan_computer(tmp_path, setup=None)
    configuration = locations["configuration"]
    (configuration / "pipeline" / "config.json").unlink()
    (configuration / "pipeline").rmdir()
    configuration.rmdir()

    result = _back_set(configuration, "-MachineType", "scan")

    assert result.returncode == 0, _output(result)
    assert (configuration / "pipeline" / "config.json").is_file()
    assert "The previous version is in" not in _output(result)


def _unchanged(configuration: Path) -> bool:
    siblings = sorted(p.name for p in configuration.parent.iterdir())
    old = json.loads((configuration / "pipeline" / "config.json").read_text("utf-8"))
    return siblings == ["Konfig", "Konfig.delivered"] and old == {"old": 1}


@only_windows
def test_reset_without_machine_type_aborts(tmp_path):
    locations = _scan_computer(tmp_path, setup={})

    result = _back_set(locations["configuration"])

    assert result.returncode == 1
    assert "Reset aborted: machine type unknown" in _output(result)
    assert _unchanged(locations["configuration"])


@only_windows
def test_reset_only_for_the_scan_machine(tmp_path):
    locations = _scan_computer(tmp_path, setup={"computer_kind": "workplace"})

    result = _back_set(locations["configuration"])

    assert result.returncode == 1
    assert "resets only the scan machine" in _output(result)
    assert _unchanged(locations["configuration"])


@only_windows
def test_reset_without_the_delivered_state_aborts(tmp_path):
    locations = _scan_computer(tmp_path, setup={"computer_kind": "scan"})
    (locations["configuration"].parent / "Konfig.delivered" / "pipeline" / "config.json").unlink()
    (locations["configuration"].parent / "Konfig.delivered" / "pipeline").rmdir()
    (locations["configuration"].parent / "Konfig.delivered").rmdir()

    result = _back_set(locations["configuration"])

    assert result.returncode == 1
    assert "the delivered state is missing" in _output(result)
    assert json.loads(
        (locations["configuration"] / "pipeline" / "config.json").read_text("utf-8")
    ) == {"old": 1}


@only_windows
def test_reset_without_pipeline_in_the_delivered_state_aborts(tmp_path):
    locations = _scan_computer(tmp_path, setup={"computer_kind": "scan"}, pipeline=False)

    result = _back_set(locations["configuration"])

    assert result.returncode == 1
    assert "pipeline\\ is missing" in _output(result)
    assert _unchanged(locations["configuration"])


@only_windows
def test_reset_without_work_directory_aborts(tmp_path):
    result = _back_set(tmp_path / "gives_it_not" / "Konfig", "-MachineType", "scan")

    assert result.returncode == 1
    assert "Reset aborted: the work directory" in _output(result)
    assert not (tmp_path / "gives_it_not").exists()


@only_windows
def test_two_actions_at_once_are_a_call_error(location):
    beforehand = _task_in_computer()

    result = _script("-Setup", "-Remove", "-Config", str(location.config))

    assert result.returncode == 2
    assert "only one action at a time" in _output(result)
    assert list(location.memory.iterdir()) == []
    assert _task_in_computer() == beforehand


@only_windows
def test_dry_run_only_with_setup_or_removal(location):
    result = _script("-DryRun", "-Run", "Reconcile", "-Config", str(location.config))

    assert result.returncode == 2
    assert not (location.log_folder / "_reconcile.log").exists()


# --- Guard: no Python module names the Task Scheduler ----------------------------------------

TASK_SCHEDULER = re.compile(
    r"schtasks|scheduledtask|schedule\.service|taskschd|shell:startup|\\startup\b"
    r"|vbkb_setup",
    re.IGNORECASE,
)


def mentioned_task_scheduler(text: str) -> list[str]:
    """What in a Python text points to setting up, querying or presupposing the Task Scheduler
    or autostart."""
    return [hit[0] for hit in TASK_SCHEDULER.finditer(text)]


def test_guard_finds_the_means_of_the_task_scheduler():
    test = (
        'subprocess.run(["schtasks", "/create"])\n'
        "# Register-ScheduledTask -TaskName x\n"
        'win32com.client.Dispatch("Schedule.Service")\n'
        'ORT = "shell:startup"\n'
        'SKRIPT = "vbkb_setup.ps1"\n'
    )
    assert mentioned_task_scheduler(test) == [
        "schtasks",
        "ScheduledTask",
        "Schedule.Service",
        "shell:startup",
        "vbkb_setup",
    ]
    assert mentioned_task_scheduler('"""Gestartet von außen; die Aufgabenplanung."""') == []


def test_no_python_module_names_the_task_scheduler():
    """The program is only started and ends; setting up, querying and presupposing the Task
    Scheduler appears only in the setup path."""
    discoveries = {
        file.relative_to(CODE_FOLDER).as_posix(): hit
        for file in sorted((CODE_FOLDER / "vbkb").rglob("*.py"))
        if (hit := mentioned_task_scheduler(file.read_text(encoding="utf-8")))
    }
    assert discoveries == {}
