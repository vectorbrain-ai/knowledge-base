"""Setup path under Linux, `vbkb_setup.sh`: systemd user units, the command `vbkb` as a link, check
of the locations, start by the unit, reset of the config folder.

The script lies next to `vbkb.sh` and is not Python; it is tested as a real bash process. The
programs of the system it calls (`systemctl`, `loginctl`, `findmnt`) are
stand-ins in front of `PATH` that note every call, so no test touches the real user manager.
`HOME` and `XDG_CONFIG_HOME` lie in `tmp_path`; the program itself runs for real through
`vbkb.sh`.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment import stand_in
from tests.test_entry import starter_environment
from vbkb.base import log
from vbkb.tasks import docs as docs_task

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="bash und systemd")

CODE_FOLDER = Path(__file__).resolve().parent.parent
SCRIPT = CODE_FOLDER / "vbkb_setup.sh"
STARTER = CODE_FOLDER / "vbkb.sh"
KINDS = ("service", "ai", "reconcile")
TIMERS = tuple(f"vbkb-{kind}.timer" for kind in KINDS)
UNIT_NAMES = tuple(f"vbkb-{kind}.{ending}" for kind in KINDS for ending in ("service", "timer"))
USER = "probe-user"
LOG_LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} INFO setup: ")

# A stand-in program: notes its arguments as one JSON line and answers after the first rule
# whose part occurs in the call (output, return value); without a matching rule it is silent.
STAND_IN_SCRIPT = """\
import json
import sys
from pathlib import Path

record, rules = Path(sys.argv[1]), Path(sys.argv[2])
call = sys.argv[3:]
with record.open("a", encoding="utf-8") as file:
    file.write(json.dumps(call) + "\\n")
text = " ".join(call)
for part, output, code in json.loads(rules.read_text(encoding="utf-8")):
    if part in text:
        if output:
            print(output)
        sys.exit(code)
"""

STAND_INS = {
    "systemctl": [],
    "loginctl": [["Linger", "Linger=yes", 0]],
    "findmnt": [["", "ext4", 0]],
}


@dataclass
class Bench:
    root: Path
    location: test_locations.Locations
    home: Path
    config_home: Path
    bin: Path
    notes: Path

    @property
    def units(self) -> Path:
        return self.config_home / "systemd" / "user"

    @property
    def link(self) -> Path:
        return self.home / ".local" / "bin" / "vbkb"

    def rules(self, name: str, rules: list) -> None:
        (self.notes / f"{name}.rules.json").write_text(json.dumps(rules), encoding="utf-8")

    def calls(self, name: str) -> list[list[str]]:
        record = self.notes / f"{name}.calls.jsonl"
        if not record.exists():
            return []
        return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]

    def forget_calls(self) -> None:
        for name in STAND_INS:
            (self.notes / f"{name}.calls.jsonl").unlink(missing_ok=True)

    def environment(self, **extra: str) -> dict[str, str]:
        """Without a foreign log file; `HOME` in the test folder, the data of `uv` (its
        Pythons) stay where they are, so that `vbkb.sh` still finds a Python."""
        environment = starter_environment()
        environment.pop(log.LOG_FILE_VARIABLE, None)
        environment["PATH"] = os.pathsep.join(
            p for p in (str(self.bin), environment.get("PATH", "")) if p
        )
        environment["XDG_DATA_HOME"] = os.environ.get("XDG_DATA_HOME") or str(
            Path.home() / ".local" / "share"
        )
        environment["HOME"] = str(self.home)
        environment["XDG_CONFIG_HOME"] = str(self.config_home)
        environment["USER"] = USER
        environment.update(extra)
        return environment

    def run(self, *arguments: str, config: bool = True, **extra: str):
        words = list(arguments)
        if config:
            words += ["--config", str(self.location.config)]
        return subprocess.run(
            ["bash", str(SCRIPT), *words],
            cwd=self.root,
            env=self.environment(**extra),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )


@pytest.fixture
def bench(tmp_path) -> Bench:
    home = tmp_path / "home"
    home.mkdir()
    notes = tmp_path / "stand_in"
    notes.mkdir()
    script = notes / "stand_in.py"
    script.write_text(STAND_IN_SCRIPT, encoding="utf-8")
    bench = Bench(
        root=tmp_path,
        location=test_locations.fresh_locations(tmp_path / "locations", example=False),
        home=home,
        config_home=tmp_path / "config_home",
        bin=tmp_path / "bin",
        notes=notes,
    )
    for name, rules in STAND_INS.items():
        bench.rules(name, rules)
        stand_in.write(
            bench.bin,
            name,
            script,
            str(notes / f"{name}.calls.jsonl"),
            str(notes / f"{name}.rules.json"),
        )
    return bench


def _output(result) -> str:
    return result.stdout + result.stderr


def _nothing_set_up(bench: Bench) -> None:
    assert not bench.units.exists()
    assert not bench.link.exists() and not bench.link.is_symlink()
    assert bench.calls("systemctl") == []
    assert list(bench.location.memory.iterdir()) == []


# --- The script itself ----------------------------------------------------------------------


def test_script_is_valid_bash():
    """`bash -n` finds nothing."""
    syntax = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr


def test_shellcheck_finds_nothing():
    """`shellcheck` finds nothing, not even notes; without it the test is skipped with its reason,
    so that a missing check shows up in the test summary."""
    if not shutil.which("shellcheck"):
        pytest.skip("shellcheck is not installed (Ubuntu: apt install shellcheck)")
    check = subprocess.run(["shellcheck", str(SCRIPT)], capture_output=True, text=True)
    assert check.returncode == 0, check.stdout + check.stderr


def test_help_names_every_switch():
    result = subprocess.run(["bash", str(SCRIPT), "--help"], capture_output=True, text=True)

    assert result.returncode == 0
    for switch in (
        "--setup",
        "--dry-run",
        "--remove",
        "--reconcile-at",
        "--config",
        "--reset config",
        "--config-folder",
        "--machine-type",
        "--run",
        "--wait-seconds",
    ):
        assert switch in result.stdout


# --- Display and setup ----------------------------------------------------------------------


def test_without_switch_shows_three_units_and_changes_nothing(bench):
    result = bench.run()

    output = _output(result)
    assert result.returncode == 0, output
    for name in UNIT_NAMES:
        assert f"{bench.units}/{name}" in output
    assert "OnBootSec=1min" in output
    assert "OnUnitActiveSec=15min" in output
    assert "OnCalendar=*-*-* 04:30" in output
    assert f"{STARTER} service" in output
    assert f"{STARTER} ai-run" in output
    assert f"{STARTER} reconcile" in output
    assert "Locations fine." in output
    assert "nothing changed" in output
    _nothing_set_up(bench)
    assert bench.calls("loginctl") == []


def test_setup_writes_units_and_enables_timers(bench):
    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 0, output
    assert bench.calls("systemctl") == [
        ["--user", "daemon-reload"],
        ["--user", "enable", "--now", *TIMERS],
    ]
    assert sorted(p.name for p in bench.units.iterdir()) == sorted(UNIT_NAMES)
    assert (bench.location.memory / docs_task.FOLDER / "LIESMICH.md").is_file()
    assert "enable-linger" not in output
    assert "Done." in output


def test_setup_as_dry_run_writes_no_unit_but_the_docs(bench):
    result = bench.run("--setup", "--dry-run")

    output = _output(result)
    assert result.returncode == 0, output
    assert "Trial: no unit written, no link created." in output
    assert not bench.units.exists()
    assert not bench.link.exists() and not bench.link.is_symlink()
    assert bench.calls("systemctl") == []
    assert (bench.location.memory / docs_task.FOLDER / "LIESMICH.md").is_file()


def test_units_service_is_simple_without_time_limit(bench):
    """Type=simple: as long as the service runs, the timer starts no second one (like
    `IgnoreNew`); no time limit. The units call the script by its full path, never the link, and
    without `systemd-inhibit`: without a session (linger, after a reboot) logind refuses it and
    the unit ends before the program starts; Linux is not kept awake (`processes.awake_held`)."""
    assert bench.run("--setup").returncode == 0
    config = bench.location.config

    texts = {name: (bench.units / name).read_text(encoding="utf-8") for name in UNIT_NAMES}

    for kind in ("service", "ai"):
        lines = texts[f"vbkb-{kind}.service"].splitlines()
        assert "Type=simple" in lines
        assert f"WorkingDirectory={CODE_FOLDER}" in lines
        assert f'ExecStart="{SCRIPT}" --run {kind} --config "{config}"' in lines
        timer = texts[f"vbkb-{kind}.timer"].splitlines()
        assert "OnBootSec=1min" in timer
        assert "OnUnitActiveSec=15min" in timer
        assert "WantedBy=timers.target" in timer
    reconcile = texts["vbkb-reconcile.service"].splitlines()
    assert "Type=oneshot" in reconcile
    assert f"WorkingDirectory={CODE_FOLDER}" in reconcile
    timer = texts["vbkb-reconcile.timer"].splitlines()
    assert "OnCalendar=*-*-* 04:30" in timer
    assert "Persistent=true" in timer
    assert "WantedBy=timers.target" in timer
    for name, text in texts.items():
        for limit in ("RuntimeMaxSec", "TimeoutStartSec", "TimeoutSec"):
            assert limit not in text, name
        assert ".local/bin" not in text, name
        assert "systemd-inhibit" not in text, name


def test_reconcile_time_is_selectable(bench):
    result = bench.run("--reconcile-at", "03:15")

    assert result.returncode == 0, _output(result)
    assert "OnCalendar=*-*-* 03:15" in _output(result)
    assert "04:30" not in _output(result)

    assert bench.run("--setup", "--reconcile-at", "03:15").returncode == 0
    timer = (bench.units / "vbkb-reconcile.timer").read_text(encoding="utf-8").splitlines()
    assert "OnCalendar=*-*-* 03:15" in timer


def test_without_linger_setup_reports_an_error_and_names_the_command(bench):
    """Without linger the user units run only while the user is logged in: the setup goes
    through (units, docs), but ends with an error naming the command, not with "Done."."""
    bench.rules("loginctl", [["Linger", "Linger=no", 0]])

    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 1, output
    assert "Done." not in output
    assert f"sudo loginctl enable-linger {USER}" in output
    assert (bench.location.memory / docs_task.FOLDER / "LIESMICH.md").is_file()
    assert bench.calls("loginctl") == [["show-user", USER, "-p", "Linger"]]
    assert ["--user", "enable", "--now", *TIMERS] in bench.calls("systemctl")


def test_setup_links_the_command(bench):
    """The command `vbkb` is a link in `~/.local/bin` to `vbkb.sh` of this code folder; something
    else already lying there stays untouched, with a message."""
    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 0, output
    assert bench.link.is_symlink()
    assert os.readlink(bench.link) == str(STARTER)
    assert f"{bench.link.parent} is not on PATH" in output

    bench.link.unlink()
    bench.link.write_text("foreign\n", encoding="utf-8")
    path = os.pathsep.join([str(bench.link.parent), bench.environment()["PATH"]])

    second = bench.run("--setup", PATH=path)

    output = _output(second)
    assert second.returncode == 0, output
    assert not bench.link.is_symlink()
    assert bench.link.read_text(encoding="utf-8") == "foreign\n"
    assert f"{bench.link} exists and is not a link to {STARTER}: left as it is." in output
    assert "is not on PATH" not in output

    third = bench.run("--remove")

    assert third.returncode == 0, _output(third)
    assert bench.link.read_text(encoding="utf-8") == "foreign\n"
    assert sorted(p.name for p in bench.link.parent.iterdir()) == ["vbkb"]


# --- `vbkb ai-quota` first ------------------------------------------------------------------

QUOTA_MARK = "QUOTA-CALLED"
AGENT_MARK = "AGENT-CALLED"
CONNECTOR_READ = "value ai.connector"

# A stand-in `vbkb.sh`: notes every call in a file, answers `ai-agent` (a mark and the return value
# from `STAND_IN_AGENT_CODE`), answers `ai-quota` itself (a mark and the
# return value from `STAND_IN_QUOTA_CODE`), answers the read of `ai.connector` (empty with
# `STAND_IN_CONNECTOR=none`, an error with `STAND_IN_CONNECTOR_CODE`) and passes everything else
# on to the real `vbkb.sh`.
QUOTA_STARTER = f"""\
#!/usr/bin/env bash
printf '%s\\n' "$*" >>"$STAND_IN_LOG"
if [[ $1 == ai-agent ]]; then
    echo "{AGENT_MARK} $*"
    exit "$STAND_IN_AGENT_CODE"
fi
if [[ $1 == ai-quota ]]; then
    echo "{QUOTA_MARK} $*"
    exit "$STAND_IN_QUOTA_CODE"
fi
if [[ $1 == value && $2 == ai.connector ]]; then
    if [[ -n ${{STAND_IN_CONNECTOR_CODE-}} ]]; then
        echo "no connector" >&2
        exit "$STAND_IN_CONNECTOR_CODE"
    fi
    if [[ ${{STAND_IN_CONNECTOR-}} != none ]]; then
        echo probe_connector
    fi
    exit 0
fi
exec "{STARTER}" "$@"
"""


def _quota_run(
    bench: Bench,
    *arguments: str,
    code: int = 0,
    agent_code: int = 0,
    config: bool = True,
    **stand_in: str,
):
    """The script in a copy next to the stand-in starter; returns the result and the calls of the
    starter (without the read of `ai.connector`)."""
    folder = bench.root / "quota_code"
    folder.mkdir()
    (folder / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    starter = folder / "vbkb.sh"
    starter.write_text(QUOTA_STARTER, encoding="utf-8")
    starter.chmod(0o755)
    log_file = bench.root / "starter_calls.log"
    environment = {
        "STAND_IN_LOG": str(log_file),
        "STAND_IN_QUOTA_CODE": str(code),
        "STAND_IN_AGENT_CODE": str(agent_code),
        **stand_in,
    }
    words = list(arguments)
    if config:
        words += ["--config", str(bench.location.config)]
    result = subprocess.run(
        ["bash", str(folder / SCRIPT.name), *words],
        cwd=bench.root,
        env=bench.environment(**environment),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    lines = log_file.read_text(encoding="utf-8").splitlines() if log_file.exists() else []
    return result, [line for line in lines if not line.startswith(CONNECTOR_READ)]


@pytest.mark.parametrize("arguments", [("--setup", "--dry-run"), ()])
def test_quota_comes_first_and_only_shows_without_a_real_setup(bench, arguments):
    result, calls = _quota_run(bench, *arguments)

    output = _output(result)
    assert result.returncode == 0, output
    assert calls[0].startswith("ai-agent --show")
    assert calls[0].endswith(str(bench.location.config))
    assert calls[1].startswith("ai-quota --show")
    assert calls[1].endswith(str(bench.location.config))
    assert output.index(AGENT_MARK) < output.index(QUOTA_MARK) < output.index("OnBootSec")


def test_quota_without_dry_run_is_called_without_show(bench):
    """Plain `--setup` lets the program ask; the stand-in answers 1, so nothing is set up."""
    result, calls = _quota_run(bench, "--setup", code=1)

    assert result.returncode == 1
    assert calls[0].startswith("ai-agent")
    assert "--show" not in calls[0]
    assert calls[1].startswith("ai-quota")
    assert "--show" not in calls[1]


@pytest.mark.parametrize("arguments", [("--setup", "--dry-run"), ("--setup",), ()])
def test_quota_failing_sets_nothing_up(bench, arguments):
    result, calls = _quota_run(bench, *arguments, code=1)

    output = _output(result)
    assert result.returncode == 1
    assert "Nothing set up: vbkb ai-quota" in output
    assert "OnBootSec" not in output
    assert len(calls) == 2
    _nothing_set_up(bench)


@pytest.mark.parametrize("arguments", [("--setup", "--dry-run"), ("--setup",), ()])
def test_agent_failing_sets_nothing_up_and_quota_is_not_called(bench, arguments):
    result, calls = _quota_run(bench, *arguments, agent_code=1)

    output = _output(result)
    assert result.returncode == 1
    assert "Nothing set up: vbkb ai-agent" in output
    assert "vbkb check" in output
    assert QUOTA_MARK not in output
    assert "OnBootSec" not in output
    assert len(calls) == 1
    assert calls[0].startswith("ai-agent")
    _nothing_set_up(bench)


def test_without_a_connector_quota_is_skipped_and_the_setup_goes_on(bench):
    result, calls = _quota_run(bench, "--setup", "--dry-run", code=1, STAND_IN_CONNECTOR="none")

    output = _output(result)
    assert result.returncode == 0, output
    assert calls[0].startswith("ai-agent")
    assert not any(call.startswith("ai-quota") for call in calls)
    assert QUOTA_MARK not in output
    assert "Trial: no unit written, no link created." in output


def test_an_unreadable_connector_stops_the_setup(bench):
    result, calls = _quota_run(bench, "--setup", "--dry-run", STAND_IN_CONNECTOR_CODE="1")

    output = _output(result)
    assert result.returncode == 1
    assert "Nothing set up: config not readable (vbkb value ai.connector" in output
    assert "vbkb check" in output
    assert not any(call.startswith("ai-quota") for call in calls)
    assert "OnBootSec" not in output
    _nothing_set_up(bench)


def test_no_quota_call_for_run_remove_and_reset(bench):
    cases = [
        (("--run", "reconcile"), True),
        (("--remove", "--dry-run"), True),
        (("--reset", "config", "--config-folder", str(bench.root / "missing")), False),
    ]
    for number, (arguments, config) in enumerate(cases):
        folder = bench.root / f"case{number}"
        folder.mkdir()
        _result, calls = _quota_run(replace(bench, root=folder), *arguments, code=1, config=config)

        assert not any(call.startswith(("ai-agent", "ai-quota")) for call in calls), arguments


# --- Removal --------------------------------------------------------------------------------


def test_remove_disables_and_renames(bench):
    """`--remove` switches the timers off and renames unit files and link, it deletes nothing."""
    assert bench.run("--setup").returncode == 0
    texts = {name: (bench.units / name).read_text(encoding="utf-8") for name in UNIT_NAMES}
    bench.forget_calls()
    today = date.today().isoformat()

    result = bench.run("--remove")

    output = _output(result)
    assert result.returncode == 0, output
    assert bench.calls("systemctl") == [
        ["--user", "disable", "--now", *TIMERS],
        ["--user", "daemon-reload"],
    ]
    assert sorted(p.name for p in bench.units.iterdir()) == sorted(
        f"{name}.removed-{today}" for name in UNIT_NAMES
    )
    for name, text in texts.items():
        assert (bench.units / f"{name}.removed-{today}").read_text(encoding="utf-8") == text
    assert not bench.link.exists() and not bench.link.is_symlink()
    renamed = bench.link.with_name(f"vbkb.removed-{today}")
    assert renamed.is_symlink()
    assert os.readlink(renamed) == str(STARTER)
    assert "systemctl --user stop vbkb-service.service vbkb-ai.service" in output

    bench.forget_calls()
    again = bench.run("--remove")

    assert again.returncode == 0, _output(again)
    assert "not set up: vbkb-service.timer" in _output(again)
    assert len(list(bench.units.iterdir())) == len(UNIT_NAMES)
    assert ["--user", "disable", "--now", *TIMERS] not in bench.calls("systemctl")


def test_remove_as_dry_run_changes_nothing(bench):
    assert bench.run("--setup").returncode == 0
    bench.forget_calls()

    result = bench.run("--remove", "--dry-run")

    output = _output(result)
    assert result.returncode == 0, output
    assert "Trial: nothing taken out." in output
    for name in UNIT_NAMES:
        assert name in output
    assert sorted(p.name for p in bench.units.iterdir()) == sorted(UNIT_NAMES)
    assert bench.link.is_symlink()
    assert bench.calls("systemctl") == []


# --- Check of the locations -------------------------------------------------------------------


@pytest.mark.parametrize("key", ["memory", "log_folder"])
def test_memory_under_volume_is_refused(bench, key):
    """If the memory or the log folder lies under a volume of the file store, the scan machine
    reads itself in."""
    volume = bench.location.volume(bench.location.types[0])
    under = volume / "_vbkb"
    under.mkdir()
    bench.location.config_change({"machine": {key: str(under)}})

    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 1, output
    kind = bench.location.types[0]
    assert f"machine.{key} lies under the volume {kind} ({volume}): {under}" in output
    assert "Nothing set up." in output
    assert not bench.units.exists()
    assert not bench.link.exists() and not bench.link.is_symlink()
    assert bench.calls("systemctl") == []
    assert not (under / docs_task.FOLDER).exists()


def test_a_neighbor_with_the_same_beginning_is_not_below(bench):
    neighbor = Path(str(bench.location.volume(bench.location.types[0])) + "_vbkb")
    neighbor.mkdir()
    bench.location.config_change({"machine": {"log_folder": str(neighbor)}})

    result = bench.run()

    assert result.returncode == 0, _output(result)
    assert "Locations fine." in _output(result)


@pytest.mark.parametrize("key", ["work_dir", "log_folder"])
def test_work_dir_on_cifs_is_refused(bench, key):
    """Work and log folder (locks, ledger) belong on this machine; network = file system type of
    `findmnt -T`."""
    location = getattr(bench.location, key)
    bench.rules("findmnt", [[str(location), "cifs", 0], ["", "ext4", 0]])

    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 1, output
    assert f"machine.{key} lies on the network (cifs): {location}" in output
    assert "Nothing set up." in output
    assert ["-n", "-o", "FSTYPE", "-T", str(location)] in bench.calls("findmnt")
    assert not bench.units.exists()
    assert bench.calls("systemctl") == []


def test_without_a_readable_config_it_sets_nothing_up(bench, tmp_path):
    missing = tmp_path / "missing" / "config.json"

    result = bench.run("--setup", "--config", str(missing), config=False)

    output = _output(result)
    assert result.returncode == 1, output
    assert "Nothing set up: vbkb ai-agent" in output
    assert "The config is missing" in output
    _nothing_set_up(bench)


# --- Start by the unit ----------------------------------------------------------------------


def _line_with(lines: list[str], part: str) -> int:
    hits = [i for i, line in enumerate(lines) if part in line]
    assert hits, f"no line with {part!r} in {lines}"
    return hits[0]


def test_run_waits_for_memory_then_starts(bench):
    """The memory on the share is not mounted yet: the start waits at most `--wait-seconds`,
    notes it in the start log and then starts the program anyway."""
    missing = bench.root / "memory_not_mounted"
    bench.location.config_change({"machine": {"memory": str(missing), "work_dir": ""}})

    result = bench.run("--run", "service", "--wait-seconds", "2")

    assert result.returncode == 1, _output(result)
    text = (bench.location.log_folder / "_service_start.log").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert LOG_LINE.match(lines[0]), lines[0]
    start = _line_with(lines, f"Start by the unit: {STARTER} service")
    waiting = _line_with(lines, f"waiting for the memory {missing} (at most 2 s)")
    gave_up = _line_with(lines, f"memory {missing} not reachable after 2 s, starting anyway")
    ended = _line_with(lines, f"{STARTER} service ended with 1")
    assert start < waiting < gave_up < ended
    assert "machine.work_dir" in text
    assert not (bench.location.log_folder / "_service.log").exists()


def test_run_without_config_writes_to_the_default_folder(bench, tmp_path):
    missing = tmp_path / "missing" / "config.json"

    result = bench.run("--run", "ai", "--wait-seconds", "0", "--config", str(missing), config=False)

    assert result.returncode == 1, _output(result)
    text = (bench.home / "vbkb-logs" / "_ai_start.log").read_text(encoding="utf-8")
    assert "Log folder not readable" in text
    assert f"{STARTER} ai-run ended with 1" in text


def test_run_does_not_create_a_missing_log_folder(bench):
    """No self-healing: a lost log folder is never replaced by an empty one at start.
    The start log goes to the default folder with a note; the program's start check reports
    the missing folder."""
    bench.location.log_folder.rmdir()

    result = bench.run("--run", "reconcile")

    assert not bench.location.log_folder.exists(), _output(result)
    text = (bench.home / "vbkb-logs" / "_reconcile.log").read_text(encoding="utf-8")
    assert f"Log folder missing: {bench.location.log_folder}" in text
    assert f"{STARTER} reconcile ended with {result.returncode}" in text


def test_setup_creates_a_missing_log_folder_once(bench):
    """The log folder is created in the setup path, not at every start; a present one stays
    untouched."""
    bench.location.log_folder.rmdir()

    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 0, output
    assert bench.location.log_folder.is_dir()
    assert f"Log folder created: {bench.location.log_folder}" in output

    again = bench.run("--setup")

    assert again.returncode == 0, _output(again)
    assert "Log folder created" not in _output(again)


def test_setup_as_dry_run_creates_no_log_folder_but_reports_it(bench):
    """A trial creates nothing: a missing log folder is only named as one that would be created."""
    bench.location.log_folder.rmdir()

    result = bench.run("--setup", "--dry-run")

    output = _output(result)
    assert result.returncode == 0, output
    assert not bench.location.log_folder.exists()
    assert f"Log folder would be created: {bench.location.log_folder}" in output
    assert "Log folder created:" not in output


def test_run_of_the_reconcile_does_not_wait(bench):
    missing = bench.root / "memory_not_mounted"
    bench.location.config_change({"machine": {"memory": str(missing)}})

    result = bench.run("--run", "reconcile")

    text = (bench.location.log_folder / "_reconcile.log").read_text(encoding="utf-8")
    assert "waiting for the memory" not in text
    assert f"{STARTER} reconcile ended with {result.returncode}" in text
    assert len(text.splitlines()) > 2


# --- Reset ----------------------------------------------------------------------------------


def _scan_machine(
    root: Path, *, setup: dict | None, pipeline: bool = True, delivered: bool = True
) -> dict[str, Path]:
    """Work directory with config folder and, next to it, the delivered state of the scan
    machine."""
    configuration = root / "program" / "Konfig"
    original = root / "program" / "Konfig.delivered"
    if delivered:
        original.mkdir(parents=True)
    if delivered and pipeline:
        (original / "pipeline").mkdir()
        (original / "pipeline" / "config.json").write_text('{"new": 1}\n', encoding="utf-8")
    (configuration / "pipeline").mkdir(parents=True)
    (configuration / "pipeline" / "config.json").write_text('{"old": 1}\n', encoding="utf-8")
    if setup is not None:
        (configuration / "workplace").mkdir()
        (configuration / "workplace" / "setup.json").write_text(json.dumps(setup), encoding="utf-8")
    return {"configuration": configuration}


def _unchanged(configuration: Path) -> bool:
    siblings = sorted(
        p.name for p in configuration.parent.iterdir() if p.name != "Konfig.delivered"
    )
    old = json.loads((configuration / "pipeline" / "config.json").read_text("utf-8"))
    return siblings == ["Konfig"] and old == {"old": 1}


def test_reset_config_renames_never_deletes(bench):
    places = _scan_machine(bench.root / "reset", setup=None)
    configuration = places["configuration"]
    (configuration / "workplace").mkdir()
    (configuration / "workplace" / "setup.json").write_text(
        json.dumps({"computer_kind": "scan"}),
        encoding="utf-8",
    )
    (configuration / "pipeline" / "own.txt").write_text("kept\n", encoding="utf-8")
    today = date.today().isoformat()

    result = bench.run("--reset", "config", "--config-folder", str(configuration), config=False)

    output = _output(result)
    assert result.returncode == 0, output
    backup = configuration.parent / f"Konfig.{today}"
    assert json.loads((backup / "pipeline" / "config.json").read_text("utf-8")) == {"old": 1}
    assert (backup / "pipeline" / "own.txt").read_text("utf-8") == "kept\n"
    assert json.loads((configuration / "pipeline" / "config.json").read_text("utf-8")) == {"new": 1}
    assert "is reset to the delivered state (scan)" in output
    assert str(backup) in output

    for counter in (2, 3):
        again = bench.run(
            "--reset",
            "config",
            "--config-folder",
            str(configuration),
            "--machine-type",
            "scan",
            config=False,
        )

        assert again.returncode == 0, _output(again)
        assert (configuration.parent / f"Konfig.{today}-{counter}" / "pipeline").is_dir()
    assert (backup / "pipeline" / "own.txt").read_text("utf-8") == "kept\n"
    assert sorted(p.name for p in configuration.parent.iterdir()) == [
        "Konfig",
        f"Konfig.{today}",
        f"Konfig.{today}-2",
        f"Konfig.{today}-3",
        "Konfig.delivered",
    ]


@pytest.mark.parametrize(
    ("setup", "pipeline", "delivered", "machine_type", "message"),
    [
        ({}, True, True, None, "Reset aborted: machine type unknown"),
        ({"computer_kind": "workplace"}, True, True, None, "resets only the scan machine"),
        ({"computer_kind": "scan"}, True, False, None, "the delivered state is missing"),
        ({"computer_kind": "scan"}, False, True, None, "pipeline/ is missing"),
        (None, True, True, "arbeitsplatz", "resets only the scan machine"),
    ],
)
def test_reset_aborts_and_changes_nothing(bench, setup, pipeline, delivered, machine_type, message):
    places = _scan_machine(
        bench.root / "reset", setup=setup, pipeline=pipeline, delivered=delivered
    )
    further = []
    if machine_type:
        further += ["--machine-type", machine_type]

    result = bench.run(
        "--reset",
        "config",
        "--config-folder",
        str(places["configuration"]),
        *further,
        config=False,
    )

    assert result.returncode == 1, _output(result)
    assert message in _output(result)
    assert _unchanged(places["configuration"])


def test_reset_without_work_directory_aborts(bench, tmp_path):
    folder = tmp_path / "gives_it_not" / "Konfig"

    result = bench.run(
        "--reset", "config", "--config-folder", str(folder), "--machine-type", "scan", config=False
    )

    assert result.returncode == 1
    assert "Reset aborted: the work directory" in _output(result)
    assert not (tmp_path / "gives_it_not").exists()


# --- Wrong call -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "arguments",
    [
        ("--setup", "--remove"),
        ("--run", "service", "--reset", "config", "--config-folder", "x"),
        ("--dry-run", "--run", "reconcile"),
        ("--dry-run",),
        ("--setup", "--reconcile-at", "25:00"),
        ("--setup", "--reconcile-at", "4:30"),
        ("--run", "nonsense"),
        ("--run", "service", "--wait-seconds", "soon"),
        ("--run", "service", "--wait-seconds", "86401"),
        ("--reset", "everything", "--config-folder", "x"),
        ("--reset", "config"),
        ("--reset", "config", "--config-folder", "x", "--machine-type", "laptop"),
        ("--setup", "--config"),
        ("--nonsense",),
        ("setup",),
    ],
)
def test_wrong_call_returns_2(bench, arguments):
    result = bench.run(*arguments, config=False)

    output = _output(result)
    assert result.returncode == 2, output
    assert "Wrong call:" in output
    _nothing_set_up(bench)
    assert not bench.location.log_folder.joinpath("_service_start.log").exists()
    assert bench.calls("findmnt") == []
