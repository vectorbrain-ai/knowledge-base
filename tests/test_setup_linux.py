"""Setup path under Linux, `vbkb_setup.sh`: systemd user units, the command `vbkb` as a link, check
of the locations, start by the unit, reset of the config folder, update.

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
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment import stand_in
from tests.test_entry import starter_environment
from tests.test_setup import NEW_PYPROJECT, OLD_PYPROJECT, _git
from vbkb.base import log
from vbkb.tasks import docs as docs_task

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="bash und systemd")

CODE_FOLDER = Path(__file__).resolve().parent.parent
SCRIPT = CODE_FOLDER / "vbkb_setup.sh"
STARTER = CODE_FOLDER / "vbkb.sh"
AREA_KINDS = ("service", "ai", "reconcile", "structure")
KINDS = (*AREA_KINDS, "permissions")
# An update always switches these on: whether they check anything is up to the config.
CHECKS = ("structure", "permissions")
TIMERS = tuple(f"vbkb-{kind}.timer" for kind in KINDS)
UNIT_NAMES = tuple(f"vbkb-{kind}.{ending}" for kind in KINDS for ending in ("service", "timer"))
WAKE_TIMER = "vbkb-wake.timer"
WAKE_NAMES = ("vbkb-wake.service", WAKE_TIMER)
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
        "--update",
        "--commit",
        "--extra",
        "--area",
    ):
        assert switch in result.stdout


# --- Display and setup ----------------------------------------------------------------------


def test_without_switch_shows_the_units_and_changes_nothing(bench):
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
    assert f"{STARTER} structure --when-due" in output
    assert f"{STARTER} permissions --when-due" in output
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
    without `systemd-inhibit`: the program itself holds a lock of the kind `idle` while it works
    (`processes.awake_held`). One of the kind `sleep` around the whole unit would be refused by
    logind without a session (linger, after a reboot), and the unit would end before the program
    starts."""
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
    for kind, at in (("reconcile", "04:30"), ("structure", "05:45"), ("permissions", "05:30")):
        daily = texts[f"vbkb-{kind}.service"].splitlines()
        assert "Type=oneshot" in daily
        assert f"WorkingDirectory={CODE_FOLDER}" in daily
        timer = texts[f"vbkb-{kind}.timer"].splitlines()
        assert f"OnCalendar=*-*-* {at}" in timer
        assert "Persistent=true" in timer
        assert "WantedBy=timers.target" in timer
    # The permission check looks up the configs of all areas itself.
    check = texts["vbkb-permissions.service"].splitlines()
    assert f'ExecStart="{SCRIPT}" --run permissions' in check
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


# --- Waking the computer --------------------------------------------------------------------

WAKE_ON = [
    ["--user", "enable", "--now", WAKE_TIMER],
    ["--user", "is-active", "--quiet", WAKE_TIMER],
]
WAKE_REFUSED = [[f"enable --now {WAKE_TIMER}", "", 1]]
ALL_DAYS = "Mon,Tue,Wed,Thu,Fri,Sat,Sun"


def _times(bench: Bench, **values) -> None:
    """These settings below `times` in the config."""
    bench.location.config_change({"times": values})


def _energy_saving(bench: Bench, **values) -> None:
    _times(bench, rest_days=list(range(7)), **values)


def _wake_files(bench: Bench) -> list[str]:
    return sorted(p.name for p in bench.units.iterdir() if p.name.startswith("vbkb-wake"))


def test_setup_with_a_wake_plan_wakes_by_a_timer_of_its_own(bench):
    """One line per time with its weekdays. The timer starts a short unit, never the lasting service
    itself, otherwise it would not be armed again."""
    _energy_saving(bench)

    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 0, output
    assert "Done." in output
    assert bench.calls("systemctl") == [
        ["--user", "daemon-reload"],
        ["--user", "enable", "--now", *TIMERS],
        *WAKE_ON,
    ]
    assert sorted(p.name for p in bench.units.iterdir()) == sorted((*UNIT_NAMES, *WAKE_NAMES))
    timer = (bench.units / WAKE_TIMER).read_text(encoding="utf-8").splitlines()
    hours = ("04", "08", "10", "12", "14", "16", "18", "22")
    assert [line for line in timer if line.startswith("OnCalendar=")] == [
        f"OnCalendar={ALL_DAYS} *-*-* {hour}:00" for hour in hours
    ]
    assert "WakeSystem=true" in timer
    assert "WantedBy=timers.target" in timer
    assert not any(line.startswith(("Persistent", "Unit=")) for line in timer)
    service = (bench.units / "vbkb-wake.service").read_text(encoding="utf-8").splitlines()
    assert "Type=oneshot" in service
    assert "ExecStart=systemctl --user start --no-block vbkb-service.service" in service


def test_wake_times_are_grouped_by_time_with_their_weekdays(bench):
    """Free days have their own interval; a weekday without a wake time appears nowhere."""
    _energy_saving(
        bench,
        legacy_rest_days=[5, 6],
        wake_every_h=0,
        wake_free_day_every_h=24,
        wake_night_every_h=0,
    )

    assert bench.run("--setup").returncode == 0

    timer = (bench.units / WAKE_TIMER).read_text(encoding="utf-8").splitlines()
    assert [line for line in timer if line.startswith("OnCalendar=")] == [
        "OnCalendar=Sat,Sun *-*-* 08:00"
    ]


def test_systemd_accepts_the_wake_units(bench):
    if not shutil.which("systemd-analyze"):
        pytest.skip("systemd-analyze is not installed")
    _energy_saving(bench)
    assert bench.run("--setup").returncode == 0
    timer = (bench.units / WAKE_TIMER).read_text(encoding="utf-8").splitlines()

    for line in timer:
        if line.startswith("OnCalendar="):
            expression = line.removeprefix("OnCalendar=")
            check = subprocess.run(
                ["systemd-analyze", "calendar", expression], capture_output=True, text=True
            )
            assert check.returncode == 0, _output(check)
    units = [str(bench.units / name) for name in (*WAKE_NAMES, "vbkb-service.service")]
    check = subprocess.run(
        ["systemd-analyze", "--user", "verify", *units], capture_output=True, text=True
    )
    assert "vbkb-wake" not in _output(check)


def test_without_switch_shows_the_wake_timer_and_the_sleep_hint(bench):
    _energy_saving(bench)

    result = bench.run()

    output = _output(result)
    assert result.returncode == 0, output
    for name in WAKE_NAMES:
        assert f"{bench.units}/{name}:" in output
    assert "WakeSystem=true" in output
    assert "IdleAction" in output
    _nothing_set_up(bench)


def test_without_a_wake_plan_no_wake_timer_and_the_reason(bench):
    """Continuous operation. If the computer sleeps there all the same, the start page turns red;
    the hint says so."""
    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 0, output
    assert "No wake timer vbkb-wake." in output
    assert "times.rest_days" in output
    assert "it stays awake" in output
    assert "the start page turns red after six ticks" in output
    assert _wake_files(bench) == []


def test_setup_takes_the_wake_timer_out_without_a_wake_plan(bench):
    _energy_saving(bench)
    assert bench.run("--setup").returncode == 0
    _times(bench, rest_days=[5, 6])
    bench.forget_calls()

    trial = bench.run("--setup", "--dry-run")

    assert trial.returncode == 0, _output(trial)
    assert "would be taken out" in _output(trial)
    assert _wake_files(bench) == sorted(WAKE_NAMES)
    assert bench.calls("systemctl") == []

    result = bench.run("--setup")

    assert result.returncode == 0, _output(result)
    today = date.today().isoformat()
    assert _wake_files(bench) == sorted(f"{name}.removed-{today}" for name in WAKE_NAMES)
    calls = [call for call in bench.calls("systemctl") if not call[1].startswith("is-")]
    assert calls == [
        ["--user", "disable", "--now", WAKE_TIMER],
        ["--user", "daemon-reload"],
        ["--user", "enable", "--now", *TIMERS],
    ]


# Next to the setup script: `wake-times` answers as the test says, the rest is the real starter.
WAKE_STARTER = f"""\
#!/usr/bin/env bash
if [[ $1 == wake-times ]]; then
    printf '%s' "$STAND_IN_WAKE"
    echo "the reason" >&2
    exit "$STAND_IN_WAKE_CODE"
fi
exec "{STARTER}" "$@"
"""


@pytest.mark.parametrize("present", [True, False])
@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ("", 1),
        ("", 2),
        ("", 3),
        ("Mon 04:00\n", 1),
        ("Mon 4:00\n", 0),
        ("Mo 04:00\n", 0),
        ("Mon", 0),
    ],
)
def test_an_unknown_wake_plan_leaves_the_wake_timer_as_it_is(bench, present, answer, code):
    """Every exit code but 0, and an answer that is no wake plan: not the same as "never wake"."""
    if present:
        _energy_saving(bench)
        assert bench.run("--setup").returncode == 0
    folder = bench.root / "wake_code"
    folder.mkdir()
    (folder / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    (folder / STARTER.name).write_text(WAKE_STARTER, encoding="utf-8")
    (folder / STARTER.name).chmod(0o755)
    before = (bench.units / WAKE_TIMER).read_text(encoding="utf-8") if present else None
    bench.forget_calls()

    result = subprocess.run(
        ["bash", str(folder / SCRIPT.name), "--setup", "--config", str(bench.location.config)],
        cwd=bench.root,
        env=bench.environment(STAND_IN_WAKE=answer, STAND_IN_WAKE_CODE=str(code)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )

    output = _output(result)
    assert result.returncode == 0, output
    assert "Wake plan unknown" in output
    assert (f"exit code {code}: the reason" if code else "unexpected line: Mo") in output
    assert not any("disable" in call for call in bench.calls("systemctl"))
    if present:
        assert _wake_files(bench) == sorted(WAKE_NAMES)
        assert (bench.units / WAKE_TIMER).read_text(encoding="utf-8") == before
        assert WAKE_ON[0] in bench.calls("systemctl")
    else:
        assert _wake_files(bench) == []


@pytest.mark.parametrize(
    "rules", [WAKE_REFUSED, [[f"is-active --quiet {WAKE_TIMER}", "", 3]]], ids=["start", "state"]
)
def test_without_the_right_to_wake_the_rest_runs(bench, rules):
    """The timer file goes aside: the program takes it as the sign that something wakes the
    computer. A second setup leaves no second copy."""
    _energy_saving(bench)
    bench.rules("systemctl", rules)

    for _ in range(2):
        result = bench.run("--setup")

        output = _output(result)
        assert result.returncode == 0, output
        assert "This computer cannot be woken by vbkb" in output
        assert "Done." in output
        assert ["--user", "enable", "--now", *TIMERS] in bench.calls("systemctl")
        assert _wake_files(bench) == sorted(f"{name}.refused" for name in WAKE_NAMES)


def test_remove_takes_the_wake_timer_out(bench):
    _energy_saving(bench)
    assert bench.run("--setup").returncode == 0
    bench.forget_calls()

    result = bench.run("--remove")

    assert result.returncode == 0, _output(result)
    disabled = [*TIMERS[:-1], WAKE_TIMER, TIMERS[-1]]
    assert ["--user", "disable", "--now", *disabled] in bench.calls("systemctl")
    today = date.today().isoformat()
    assert _wake_files(bench) == sorted(f"{name}.removed-{today}" for name in WAKE_NAMES)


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
def test_agent_comes_before_quota_and_both_only_show(bench, arguments):
    result, calls = _quota_run(bench, *arguments)

    output = _output(result)
    assert result.returncode == 0, output
    assert calls[0].startswith("ai-agent --show")
    assert calls[0].endswith(str(bench.location.config))
    assert calls[1].startswith("ai-quota --show")
    assert calls[1].endswith(str(bench.location.config))
    assert output.index(AGENT_MARK) < output.index(QUOTA_MARK) < output.index("OnBootSec")


def test_agent_and_quota_are_always_shown_even_with_a_real_setup(bench):
    """Plain `--setup` only shows too: it never asks again; the stand-in of ai-quota answers 1, so
    the setup stops after both."""
    result, calls = _quota_run(bench, "--setup", code=1)

    assert result.returncode == 1
    assert calls[0].startswith("ai-agent --show")
    assert calls[1].startswith("ai-quota --show")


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
    """`--remove` stops the programs, switches the timers off and renames unit files and link, it
    deletes nothing."""
    assert bench.run("--setup").returncode == 0
    texts = {name: (bench.units / name).read_text(encoding="utf-8") for name in UNIT_NAMES}
    bench.forget_calls()
    today = date.today().isoformat()

    result = bench.run("--remove")

    output = _output(result)
    assert result.returncode == 0, output
    assert bench.calls("systemctl") == [
        ["--user", "stop", *TIMERS],
        ["--user", "stop", *(f"vbkb-{kind}.service" for kind in KINDS)],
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


def test_log_folder_under_volume_is_refused(bench):
    volume = bench.location.volume(bench.location.types[0])
    under = volume / "_vbkb"
    under.mkdir()
    bench.location.config_change({"machine": {"log_folder": str(under)}})

    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 1, output
    kind = bench.location.types[0]
    assert f"machine.log_folder lies under the volume {kind} ({volume}): {under}" in output
    assert "Nothing set up." in output
    assert not bench.units.exists()
    assert not bench.link.exists() and not bench.link.is_symlink()
    assert bench.calls("systemctl") == []
    assert not (under / docs_task.FOLDER).exists()


def test_memory_under_volume_is_fine(bench):
    """The program leaves its own folders out when reading in."""
    under = bench.location.volume(bench.location.types[0]) / "_vbkb"
    under.mkdir()
    bench.location.config_change({"machine": {"memory": str(under)}})

    result = bench.run()

    assert result.returncode == 0, _output(result)
    assert "Locations fine." in _output(result)


@pytest.mark.parametrize("below", ["", "Daten"], ids=["the memory itself", "in the memory"])
def test_volume_in_the_memory_is_refused(bench, below):
    root = bench.location.memory / below
    root.mkdir(exist_ok=True)
    kind = bench.location.types[0]
    bench.location.config_change({"machine": {"volumes": [{"type": kind, "path": str(root)}]}})

    result = bench.run("--setup")

    output = _output(result)
    assert result.returncode == 1, output
    assert f"The volume {kind} ({root}) is machine.memory or lies in it" in output
    assert "Nothing set up." in output
    assert bench.calls("systemctl") == []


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


# --- Update -----------------------------------------------------------------------------------

# The starter of the clone: `hold` runs until it is stopped, `docs` ends with STAND_IN_DOCS_CODE if
# that is set, the checks are noted, the AI commands are silent; everything else goes to the real
# `vbkb.sh`.
UPDATE_STARTER = f"""\
#!/usr/bin/env bash
case "$1 ${{2-}}" in
    "hold "*) sleep "$2"; exit 0 ;;
    "ai-agent "* | "ai-quota "* | "value ai.connector") exit 0 ;;
    "permissions "* | "structure "*) printf '%s\\n' "$*" >>"$UPDATE_LOG"; exit 0 ;;
    "docs "*)
        if [[ -n ${{STAND_IN_UV_FAILS_AFTER_DOCS-}} ]]; then touch "$UV_FAILS_ALWAYS"; fi
        if [[ -n ${{STAND_IN_DOCS_CODE-}} ]]; then exit "$STAND_IN_DOCS_CODE"; fi
        ;;
esac
exec "{STARTER}" "$@"
"""

# The setup script of the new state: shorter than the running one, it notes how it is called.
NEW_SETUP = """\
#!/usr/bin/env bash
printf '%s\\n' "setup hold=${VBKB_SETUP_HOLD-} $*" >>"$UPDATE_LOG"
# Like a program that ends with an error when its output is closed.
echo "new setup says hello" || exit 9
if [[ ${STAND_IN_WAITS-} == setup ]]; then
    sleep 60
fi
exit "${STAND_IN_SETUP_CODE:-0}"
"""

UV_STAND_IN = """\
#!/usr/bin/env bash
if [[ $1 == python ]]; then
    exec "$REAL_UV" "$@"
fi
printf '%s\\n' "uv $* at $(git rev-parse HEAD)" >>"$UPDATE_LOG"
# Only the first call waits, not the one of the way back.
if [[ ${STAND_IN_WAITS-} == uv && ! -e $UV_FAILS.waited ]]; then
    touch "$UV_FAILS.waited"
    sleep 60
fi
if [[ -e $UV_FAILS_ALWAYS || (-n ${STAND_IN_NO_HALF-} && $* == *"--extra half"*) ]]; then
    exit 1
fi
if [[ -e $UV_FAILS ]]; then
    mv -- "$UV_FAILS" "$UV_FAILS.done"
    echo "no route to the index" >&2
    exit 1
fi
"""


class UpdateBench:
    """A clone of a small release repository with the real script, on branch `main` at `v0.8.9`, its
    units set up and running; the origin has gone on to `v0.8.10`, whose script is only a
    stand-in that notes its call. `uv` and the starter are stand-ins as well."""

    def __init__(self, bench: Bench, script: str | None = None) -> None:
        """`script`: the text of the setup script of `v0.8.9`, if not the real one."""
        self.bench = bench
        self.origin = bench.root / "origin"
        self.code = bench.root / "code folder"
        self.log = bench.root / "update.log"
        self.uv_fails = bench.root / "uv_fails"
        self.uv_fails_always = bench.root / "uv_fails_always"
        self.origin.mkdir()
        _git(self.origin, "init", "-q", "-b", "main")
        files = {
            SCRIPT.name: script or SCRIPT.read_text(encoding="ascii"),
            STARTER.name: UPDATE_STARTER,
            "pyproject.toml": OLD_PYPROJECT,
            ".gitignore": ".venv/\n",
        }
        self.old = self.commit("old", **files)
        _git(self.origin, "tag", "v0.8.9")
        _git(bench.root, "clone", "-q", str(self.origin), str(self.code))
        files = {SCRIPT.name: NEW_SETUP, "pyproject.toml": NEW_PYPROJECT, "new.txt": "new\n"}
        self.new = self.commit("new", **files)
        # Annotated: the tag is an object of its own, the target is its commit.
        _git(self.origin, "tag", "-a", "-m", "release", "v0.8.10")
        self.unreleased = self.commit("later", **{"later.txt": "later\n"})
        for tag in ("v0.9.0-beta", "v0.8.11rc1", "nightly"):
            _git(self.origin, "tag", tag)
        packages = self.code / ".venv" / "lib" / "python3.14" / "site-packages"
        for name in ("faster_whisper-1.2.0", "imap_tools-1.0", "html2text-2025.4.15", "olefile-1"):
            (packages / f"{name}.dist-info").mkdir(parents=True)
        self.real_uv = shutil.which("uv", path=bench.environment()["PATH"]) or ""
        uv = bench.bin / "uv"
        uv.write_text(UV_STAND_IN, encoding="ascii")
        uv.chmod(0o755)
        self.setup("--reconcile-at", "03:15")
        self.states(ran=("service", "ai"))

    def commit(self, message: str, **files: str) -> str:
        for name, text in files.items():
            (self.origin / name).write_text(text, encoding="ascii")
            if name.endswith(".sh"):
                (self.origin / name).chmod(0o755)
        _git(self.origin, "add", "-A")
        _git(self.origin, "commit", "-q", "-m", message)
        return _git(self.origin, "rev-parse", "HEAD")

    def setup(self, *arguments: str) -> None:
        """The units of this clone, as after an earlier `--setup`."""
        result = self.run("--setup", "--config", str(self.bench.location.config), *arguments)
        assert result.returncode == 0, _output(result)
        self.bench.forget_calls()

    def states(
        self, *, ran: tuple[str, ...] = (), off: tuple[str, ...] = (), stopped: bool = False
    ) -> None:
        """What `systemctl` answers: these services run, these timers are off; `stopped`: the others
        are enabled, but do not run."""
        rules = []
        for kind in KINDS:
            code = 0 if kind in ran else 3
            rules.append([f"is-active vbkb-{kind}.service", "inactive" if code else "active", code])
        for kind in off:
            rules.append([f"is-enabled --quiet vbkb-{kind}.timer", "", 1])
            rules.append([f"is-active --quiet vbkb-{kind}.timer", "", 3])
        if stopped:
            rules.append(["is-active --quiet", "", 3])
        self.bench.rules("systemctl", rules)

    def environment(self, **extra: str) -> dict[str, str]:
        environment = {
            "UPDATE_LOG": str(self.log),
            "UV_FAILS": str(self.uv_fails),
            "UV_FAILS_ALWAYS": str(self.uv_fails_always),
            "REAL_UV": self.real_uv,
            "GIT_CONFIG_GLOBAL": os.devnull,
            **extra,
        }
        return self.bench.environment(**environment)

    def run(self, *arguments: str, **extra: str):
        return subprocess.run(
            ["bash", str(self.code / SCRIPT.name), *arguments],
            cwd=self.bench.root,
            env=self.environment(**extra),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )

    def update(self, *arguments: str, **extra: str):
        return self.run("--update", *arguments, **extra)

    def release_with_the_script(self, tag: str = "v0.8.12") -> str:
        """A newest release that carries the real setup script, as in earnest."""
        text = SCRIPT.read_text(encoding="ascii")
        commit = self.commit("real", **{SCRIPT.name: text, "real.txt": f"{tag}\n"})
        _git(self.origin, "tag", tag)
        return commit

    def end_with(self, number: int, waits: str, until: str) -> str:
        """An update that gets this signal, with everything below it, when it has come as far as
        this note of the stand-ins; its output."""
        output = self.bench.root / "output.txt"
        with output.open("wb") as file:
            process = subprocess.Popen(
                ["bash", str(self.code / SCRIPT.name), "--update"],
                cwd=self.bench.root,
                env=self.environment(STAND_IN_WAITS=waits),
                stdin=subprocess.DEVNULL,
                stdout=file,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        try:
            limit = time.monotonic() + 60
            while not any(line.startswith(until) for line in self.noted()):
                assert process.poll() is None, output.read_text(encoding="utf-8")
                assert time.monotonic() < limit
                time.sleep(0.2)
            time.sleep(0.5)
            os.killpg(process.pid, number)
            process.wait(timeout=60)
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
        return output.read_text(encoding="utf-8")

    def update_unread(self, **extra: str) -> int:
        """An update whose output is closed as soon as it stops the units, as with `| tee` and
        Ctrl+C; its exit code."""
        process = subprocess.Popen(
            ["bash", str(self.code / SCRIPT.name), "--update"],
            cwd=self.bench.root,
            env=self.environment(**extra),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            assert any(line.startswith(b"Stopping the units") for line in process.stdout)
            process.stdout.close()
            return process.wait(timeout=60)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    def changes(self) -> list[str]:
        """The calls of `systemctl` that change something."""
        calls = [" ".join(call[1:]) for call in self.bench.calls("systemctl")]
        return [call for call in calls if not call.startswith("is-")]

    def noted(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def head(self) -> str:
        return _git(self.code, "rev-parse", "HEAD")

    def branch(self) -> str:
        return _git(self.code, "branch", "--show-current")

    def unit_texts(self) -> dict[str, str]:
        return {p.name: p.read_text(encoding="utf-8") for p in self.bench.units.iterdir()}

    def untouched(self) -> bool:
        state = (self.head(), self.branch(), self.changes(), self.noted())
        return state == (self.old, "main", [], [])


@pytest.fixture
def update_bench(bench) -> UpdateBench:
    return UpdateBench(bench)


STANDS_STILL = "vbkb stands still, its service does not run: "
ALL_OFF = f"{STANDS_STILL}the area without a name (--setup)."
CHECKS_ON = "enable --now " + " ".join(f"vbkb-{kind}.timer" for kind in CHECKS)
SERVICES_STOPPED = "stop " + " ".join(f"vbkb-{kind}.service" for kind in KINDS)
STOPPED = ["stop " + " ".join(TIMERS), SERVICES_STOPPED]
STARTED = [
    CHECKS_ON,
    "start vbkb-service.timer vbkb-ai.timer vbkb-reconcile.timer",
    "start --no-block vbkb-service.service vbkb-ai.service",
]


def test_update_to_a_commit(update_bench):
    """Stop, switch, uv sync, setup with the new script, start. The new script is shorter than the
    running one: the rest of the update still runs, bash has read it before. The place of the config
    and the time of the reconcile come from the present units."""
    result = update_bench.update("--commit", update_bench.unreleased)

    output = _output(result)
    assert result.returncode == 0, output
    assert update_bench.head() == update_bench.unreleased
    assert "new setup says hello" in output
    assert output.rstrip().endswith("Then vbkb check.")
    config = update_bench.bench.location.config
    assert update_bench.noted() == [
        f"uv sync --frozen --extra telegram at {update_bench.unreleased}",
        f"setup hold=1 --setup --reconcile-at 03:15 --config {config}",
    ]
    assert update_bench.changes() == STOPPED + STARTED


def test_update_takes_the_newest_release_by_version_order(update_bench):
    """v0.8.10 comes after v0.8.9; pre-releases and other tags do not count."""
    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 0, output
    assert "v0.8.10" in output
    assert update_bench.head() == update_bench.new


def test_update_already_on_the_newest_release_stops_nothing(update_bench):
    _git(update_bench.origin, "tag", "-d", "v0.8.10")

    result = update_bench.update()

    assert result.returncode == 0, _output(result)
    assert "Already on the target (release v0.8.9" in _output(result)
    assert "nothing changed" in _output(result)
    assert update_bench.untouched()


def test_update_to_the_present_commit_renews_the_setup(update_bench):
    """Add-ons outside the code folder may have changed: the units stop, the setup runs, they start
    again. The code, its branch and the installed packages stay."""
    before = update_bench.unit_texts()

    result = update_bench.update("--commit", update_bench.old[:10])

    output = _output(result)
    assert result.returncode == 0, output
    first = output.splitlines()[0]
    assert first.startswith("Already on the target (")
    assert first.endswith("setup renewed.")
    assert (update_bench.head(), update_bench.branch()) == (update_bench.old, "main")
    assert update_bench.noted() == []
    assert update_bench.changes() == [*STOPPED, "daemon-reload", CHECKS_ON, *STARTED]
    assert update_bench.unit_texts() == before


def test_update_to_the_present_commit_with_given_extras_syncs(update_bench):
    result = update_bench.update("--commit", update_bench.old, "--extra", "mail")

    assert result.returncode == 0, _output(result)
    assert update_bench.noted() == [f"uv sync --frozen --extra mail at {update_bench.old}"]
    assert update_bench.branch() == "main"


def test_update_to_the_present_commit_as_dry_run_shows_the_steps(update_bench):
    result = update_bench.update("--commit", update_bench.old, "--dry-run")

    output = _output(result)
    assert result.returncode == 0, output
    assert "setup would be renewed" in output.splitlines()[0]
    assert "1. stop the units" in output
    assert "2. vbkb_setup.sh --setup" in output
    assert "3. start the units" in output
    assert "checkout" not in output
    assert "uv sync" not in output
    assert update_bench.untouched()


def test_update_to_the_present_commit_with_a_failing_setup_brings_the_units_back(update_bench):
    before = update_bench.unit_texts()

    result = update_bench.update("--commit", update_bench.old, STAND_IN_DOCS_CODE="4")

    output = _output(result)
    assert result.returncode == 1, output
    assert "old state is back" in output
    assert update_bench.noted() == []
    assert update_bench.branch() == "main"
    assert update_bench.changes()[-3:] == STARTED
    assert update_bench.unit_texts() == before


def test_update_of_a_dirty_clone_changes_nothing(update_bench):
    (update_bench.code / "pyproject.toml").write_text("own = 1\n", encoding="ascii")
    (update_bench.code / "own.txt").write_text("own\n", encoding="ascii")

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 1, output
    assert "pyproject.toml" in output
    assert "own.txt" in output
    assert update_bench.untouched()


@pytest.mark.parametrize("commit", ["0123456789abcdef0123456789abcdef01234567", "deadbee"])
def test_update_to_an_unknown_commit_changes_nothing(update_bench, commit):
    result = update_bench.update("--commit", commit)

    assert result.returncode == 1, _output(result)
    assert commit in _output(result)
    assert update_bench.untouched()


@pytest.mark.parametrize("on_branch", [True, False])
def test_update_failing_uv_sync_brings_the_old_state_back(update_bench, on_branch):
    if not on_branch:
        _git(update_bench.code, "checkout", "-q", "--detach")
    update_bench.uv_fails.touch()

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 1, output
    assert "no route to the index" in output
    assert "old state is back" in output
    assert update_bench.head() == update_bench.old
    assert update_bench.branch() == ("main" if on_branch else "")
    assert _git(update_bench.code, "status", "--porcelain") == ""
    assert update_bench.noted() == [
        f"uv sync --frozen --extra telegram at {update_bench.new}",
        f"uv sync --frozen --extra mail --extra telegram at {update_bench.old}",
    ]
    assert update_bench.changes() == STOPPED + STARTED
    assert "Docs" not in output


@pytest.mark.parametrize("renew", [True, False])
def test_update_with_an_extra_that_cannot_be_installed_goes_back(update_bench, renew):
    """The way back installs what was there before, not the extra that has just failed."""
    commit = update_bench.old if renew else update_bench.new

    result = update_bench.update("--commit", commit, "--extra", "half", STAND_IN_NO_HALF="1")

    output = _output(result)
    assert result.returncode == 1, output
    assert "old state is back" in output
    assert update_bench.noted() == [
        f"uv sync --frozen --extra half at {commit}",
        f"uv sync --frozen --extra mail --extra telegram at {update_bench.old}",
    ]
    assert (update_bench.head(), update_bench.branch()) == (update_bench.old, "main")
    assert update_bench.changes() == STOPPED + STARTED


@pytest.mark.parametrize(("waits", "until"), [("uv", "uv sync"), ("setup", "setup ")])
def test_update_interrupted_with_ctrl_c_goes_back(update_bench, waits, until):
    before = update_bench.unit_texts()

    output = update_bench.end_with(signal.SIGINT, waits, until)

    assert "Reason: interrupted" in output
    assert (update_bench.head(), update_bench.branch()) == (update_bench.old, "main")
    assert _git(update_bench.code, "status", "--porcelain") == ""
    assert update_bench.unit_texts() == before
    assert update_bench.changes()[-3:] == STARTED


def test_after_a_killed_update_the_setup_starts_the_timers(update_bench):
    """Killed, no way back runs and the timers stay stopped. The next update leaves them so, but
    says how they are switched on."""
    update_bench.release_with_the_script()
    update_bench.end_with(signal.SIGKILL, "uv", "uv sync")
    update_bench.states(stopped=True)
    update_bench.bench.forget_calls()

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 0, output
    assert "nothing changed" in output
    assert ALL_OFF in output.splitlines()[-1]
    assert update_bench.changes() == []

    result = update_bench.run("--setup", "--config", str(update_bench.bench.location.config))

    assert result.returncode == 0, _output(result)
    assert "enable --now " + " ".join(TIMERS) in update_bench.changes()


@pytest.mark.parametrize("to", ["new", "old"])
@pytest.mark.parametrize("on", [True, False])
def test_update_says_at_the_end_that_the_service_is_off(update_bench, to, on):
    """Only if it really does not run."""
    update_bench.states(off=("ai", "reconcile") if on else KINDS)

    result = update_bench.update("--commit", getattr(update_bench, to))

    output = _output(result)
    assert result.returncode == 0, output
    assert (ALL_OFF in output.splitlines()[-1]) is not on


@pytest.mark.parametrize("switched", [True, False])
@pytest.mark.parametrize("on", [True, False])
def test_update_that_gives_up_says_that_the_service_is_off(update_bench, switched, on):
    """After a killed update the next one may fail too: the old state or the unchanged code is
    there again, and still the service does not run."""
    update_bench.states(off=("ai", "reconcile") if on else KINDS)
    process = None
    if switched:
        update_bench.uv_fails.touch()
        result = update_bench.update()
    else:
        starter = update_bench.code / STARTER.name
        process = subprocess.Popen(["bash", str(starter), "hold", "30"], stdout=subprocess.DEVNULL)
        try:
            result = update_bench.update("--wait-seconds", "1")
        finally:
            process.terminate()
            process.wait()

    output = _output(result)
    assert result.returncode == 1, output
    assert ("old state is back" if switched else "the code is unchanged") in output
    assert (ALL_OFF in output.splitlines()[-1]) is not on


def test_a_running_check_is_no_sign_that_vbkb_runs(update_bench):
    update_bench.states(off=("service", "ai", "reconcile"))

    result = update_bench.update("--commit", update_bench.old)

    assert result.returncode == 0, _output(result)
    assert ALL_OFF in _output(result).splitlines()[-1]


def test_update_with_a_location_the_setup_refuses_stops_nothing(update_bench):
    """The setup would end with an error and the update go back again."""
    update_bench.bench.rules("findmnt", [["", "cifs", 0]])

    result = update_bench.update()

    assert result.returncode == 1, _output(result)
    assert "lies on the network (cifs)" in _output(result)
    assert update_bench.untouched()


def test_update_failing_setup_brings_the_old_state_and_units_back(update_bench):
    """Timers that were off before stay off."""
    update_bench.states(ran=("service",), off=("ai",))
    before = update_bench.unit_texts()

    result = update_bench.update(STAND_IN_SETUP_CODE="7")

    output = _output(result)
    assert result.returncode == 1, output
    assert "exit code 7" in output
    assert "Docs the new setup has already put into the memory stay" in output
    assert "old state is back" in output
    assert (update_bench.head(), update_bench.branch()) == (update_bench.old, "main")
    assert update_bench.unit_texts() == before
    assert update_bench.changes()[-4:] == [
        "disable --now vbkb-ai.timer",
        CHECKS_ON,
        "start vbkb-service.timer vbkb-reconcile.timer",
        "start --no-block vbkb-service.service",
    ]


@pytest.mark.parametrize("timer_active", [False, True])
@pytest.mark.parametrize("ends", ["updated", "setup fails", "uv fails", "still running"])
def test_update_leaves_a_service_off_that_still_ran(update_bench, ends, timer_active):
    """Its timer was switched off while it ran: it is stopped for the update and not started again,
    on every way out. `timer_active`: disabled without --now; a start of the timer would start the
    service at once, its time after the boot is long past."""
    update_bench.states(ran=("service", "ai"), off=("ai",))
    if timer_active:
        update_bench.bench.rules(
            "systemctl",
            [
                ["is-enabled --quiet vbkb-ai.timer", "", 1],
                ["is-active vbkb-service.service", "active", 0],
                ["is-active vbkb-ai.service", "active", 0],
                ["is-active vbkb-", "inactive", 3],
            ],
        )
    process = None
    if ends == "uv fails":
        update_bench.uv_fails.touch()
    elif ends == "still running":
        starter = update_bench.code / STARTER.name
        process = subprocess.Popen(["bash", str(starter), "hold", "30"], stdout=subprocess.DEVNULL)

    try:
        result = update_bench.update(
            *(("--wait-seconds", "1") if process else ()),
            STAND_IN_SETUP_CODE="7" if ends == "setup fails" else "0",
        )
    finally:
        if process:
            process.terminate()
            process.wait()

    output = _output(result)
    assert result.returncode == (0 if ends == "updated" else 1), output
    assert "Timers stay off as before: vbkb-ai.timer" in output
    assert SERVICES_STOPPED in update_bench.changes()
    assert update_bench.changes()[-4:] == [
        "disable --now vbkb-ai.timer",
        CHECKS_ON,
        "start vbkb-service.timer vbkb-reconcile.timer",
        "start --no-block vbkb-service.service",
    ]


def test_a_service_off_that_still_ran_is_named_and_then_stands_still(update_bench):
    """The trial names it among what it would stop; the end says that it does not run any more."""
    update_bench.states(ran=("service",), off=KINDS)

    trial = update_bench.update("--dry-run")

    assert trial.returncode == 0, _output(trial)
    assert re.search(r"1\. stop the units \( ?vbkb-service\.service\)", _output(trial))

    done = update_bench.update()

    assert done.returncode == 0, _output(done)
    assert ALL_OFF in _output(done).splitlines()[-1]


def test_the_way_by_hand_leaves_off_what_was_off(update_bench):
    """The setup switches everything on and so starts it: what was off is named, and switched off
    and stopped again. Not the checks, they are always switched on."""
    update_bench.states(ran=("service", "ai"), off=("ai", "reconcile", *CHECKS))
    update_bench.uv_fails_always.touch()

    output = _output(update_bench.update())

    assert "Off before the update: vbkb-ai.timer vbkb-reconcile.timer;" in output
    lines = output[output.index("  4. ") : output.index("  5. ")].splitlines()
    assert lines[0].startswith("  4. ./vbkb_setup.sh --setup")
    steps = [line[5:] for line in lines]
    assert steps[1:] == [
        f"systemctl --user disable --now vbkb-{kind}.timer; "
        f"systemctl --user stop vbkb-{kind}.service"
        for kind in ("ai", "reconcile")
    ]
    update_bench.bench.forget_calls()
    for step in steps[1:]:
        done = subprocess.run(["bash", "-c", step], env=update_bench.environment())
        assert done.returncode == 0
    assert update_bench.changes() == [
        "disable --now vbkb-ai.timer",
        "stop vbkb-ai.service",
        "disable --now vbkb-reconcile.timer",
        "stop vbkb-reconcile.service",
    ]


def test_update_says_what_to_do_when_the_way_back_fails(update_bench):
    update_bench.uv_fails_always.touch()

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 1, output
    assert "Off before" not in output
    assert "disable" not in output
    assert "By hand" in output
    assert "checkout --force main" in output
    assert "uv sync --frozen --extra mail --extra telegram" in output
    assert "--setup (step 4) switches them on" in output
    assert "wake" not in output
    assert "repeat" not in output


def test_update_takes_the_extras_of_the_call(update_bench):
    """Given extras count instead of the ones found; one the target no longer has is reported."""
    result = update_bench.update("--extra", "half", "mail")

    output = _output(result)
    assert result.returncode == 0, output
    assert update_bench.noted()[0] == f"uv sync --frozen --extra half at {update_bench.new}"
    assert "Extra no longer there in the target, left out: mail" in output


def test_update_with_an_extra_nobody_knows_changes_nothing(update_bench):
    result = update_bench.update("--extra", "telegramm")

    assert result.returncode == 1, _output(result)
    assert "telegramm" in _output(result)
    assert update_bench.untouched()


def test_update_as_dry_run_changes_nothing(update_bench):
    before = update_bench.unit_texts()

    result = update_bench.update("--dry-run")

    output = _output(result)
    assert result.returncode == 0, output
    assert update_bench.new in output
    assert "Extras: telegram" in output
    assert f"2. git checkout --detach {update_bench.new}" in output
    assert "3. uv sync --frozen --extra telegram" in output
    assert "Trial: nothing changed." in output
    assert update_bench.untouched()
    assert update_bench.unit_texts() == before


def test_update_leaves_units_of_another_installation_alone(update_bench):
    """The setup would replace units of the same name: with those of another code folder the
    update stops before any change."""
    unit = update_bench.bench.units / "vbkb-service.service"
    text = unit.read_text(encoding="utf-8")
    unit.write_text(text.replace("code folder", "code folder 2"), encoding="utf-8")

    result = update_bench.update()

    assert result.returncode == 1, _output(result)
    assert "another code folder" in _output(result)
    assert "vbkb-service.service" in _output(result)
    assert update_bench.untouched()


def test_update_gives_up_while_vbkb_still_runs(update_bench):
    """Nothing is killed: after the time limit the units run again and nothing is switched."""
    starter = update_bench.code / STARTER.name
    process = subprocess.Popen(["bash", str(starter), "hold", "30"], stdout=subprocess.DEVNULL)
    try:
        result = update_bench.update("--wait-seconds", "1")
        still_running = process.poll() is None
    finally:
        process.terminate()
        process.wait()

    output = _output(result)
    assert result.returncode == 1, output
    assert still_running
    assert str(process.pid) in output
    assert "after 1 s" in output
    assert (update_bench.head(), update_bench.noted()) == (update_bench.old, [])
    assert update_bench.changes() == STOPPED + STARTED


def test_update_without_linger_changes_nothing(update_bench):
    """The setup would end with an error and the update go back again."""
    update_bench.bench.rules("loginctl", [["Linger", "Linger=no", 0]])

    result = update_bench.update()

    assert result.returncode == 1, _output(result)
    assert "enable-linger" in _output(result)
    assert update_bench.untouched()


# --- Update with the wake timer --------------------------------------------------------------

WAKE_STOPPED = [
    "stop " + " ".join((*TIMERS[:-1], *WAKE_NAMES, TIMERS[-1])),
    SERVICES_STOPPED,
]
WAKE_START = f"enable --now {WAKE_TIMER}"


def _with_wake_timer(update_bench: UpdateBench) -> None:
    _energy_saving(update_bench.bench)
    update_bench.setup("--reconcile-at", "03:15")
    assert _wake_files(update_bench.bench) == sorted(WAKE_NAMES)


def _wake_rules(update_bench: UpdateBench, *rules: list) -> None:
    """In addition to the services that run."""
    update_bench.states(ran=("service", "ai"))
    file = update_bench.bench.notes / "systemctl.rules.json"
    present = json.loads(file.read_text(encoding="utf-8"))
    update_bench.bench.rules("systemctl", [*rules, *present])


WAKE_OFF = (
    [f"is-enabled --quiet {WAKE_TIMER}", "", 1],
    [f"is-active --quiet {WAKE_TIMER}", "", 3],
)


def test_update_stops_the_wake_timer_and_starts_it_again(update_bench):
    """The short unit stops with the timers: it would start the service again."""
    _with_wake_timer(update_bench)
    before = update_bench.unit_texts()

    result = update_bench.update()

    assert result.returncode == 0, _output(result)
    assert update_bench.changes() == [*WAKE_STOPPED, *STARTED, WAKE_START]
    assert update_bench.unit_texts() == before


@pytest.mark.parametrize("code", ["0", "7"])
def test_update_leaves_a_wake_timer_off_that_was_off(update_bench, code):
    _with_wake_timer(update_bench)
    _wake_rules(update_bench, *WAKE_OFF)

    result = update_bench.update(STAND_IN_SETUP_CODE=code)

    output = _output(result)
    assert result.returncode == (1 if code == "7" else 0), output
    assert f"Timers stay off as before: {WAKE_TIMER}" in output
    assert WAKE_START not in update_bench.changes()
    assert _wake_files(update_bench.bench) == sorted(WAKE_NAMES)


@pytest.mark.parametrize("fails", [True, False])
def test_update_after_the_wake_plan_is_gone(update_bench, fails):
    """The setup takes the wake timer out; the start does not trip over it. On the way back it is
    there again and enabled, not only started."""
    _with_wake_timer(update_bench)
    before = update_bench.unit_texts()
    _times(update_bench.bench, rest_days=[5, 6])
    update_bench.release_with_the_script()

    result = update_bench.update(**({"STAND_IN_DOCS_CODE": "4"} if fails else {}))

    output = _output(result)
    changes = update_bench.changes()
    assert f"disable --now {WAKE_TIMER}" in changes
    if fails:
        assert result.returncode == 1, output
        assert "old state is back" in output
        assert before.items() <= update_bench.unit_texts().items()
        assert changes[-1] == WAKE_START
    else:
        assert result.returncode == 0, output
        assert not set(WAKE_NAMES) & set(update_bench.unit_texts())
        assert changes[-3:] == STARTED


@pytest.mark.parametrize("fails", [True, False])
def test_update_that_brings_the_first_wake_timer(update_bench, fails):
    """The new setup switches it on itself: the running script may be from before the wake timer."""
    _energy_saving(update_bench.bench)
    update_bench.release_with_the_script()

    result = update_bench.update(**({"STAND_IN_DOCS_CODE": "4"} if fails else {}))

    output = _output(result)
    changes = update_bench.changes()
    assert changes.count(WAKE_START) == 1
    if fails:
        assert result.returncode == 1, output
        assert "old state is back" in output
        assert f"disable {WAKE_TIMER}" in changes
        assert not set(WAKE_NAMES) & set(update_bench.unit_texts())
    else:
        assert result.returncode == 0, output
        assert _wake_files(update_bench.bench) == sorted(WAKE_NAMES)
    assert changes[-3:] == STARTED


def test_update_switches_no_first_wake_timer_on_while_vbkb_is_off(update_bench):
    """Waking would start the service somebody has switched off."""
    _energy_saving(update_bench.bench)
    update_bench.release_with_the_script()
    update_bench.states(off=KINDS)

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 0, output
    assert f"{WAKE_TIMER} stays off, like vbkb-service.timer." in output
    assert WAKE_START not in update_bench.changes()


def test_update_goes_on_when_the_wake_timer_is_refused(update_bench):
    _with_wake_timer(update_bench)
    _wake_rules(update_bench, *WAKE_REFUSED)

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 0, output
    assert "This computer cannot be woken by vbkb" in output
    assert "Updated to" in output
    assert _wake_files(update_bench.bench) == sorted(f"{name}.refused" for name in WAKE_NAMES)


# --- Update without a reader ----------------------------------------------------------------------


@pytest.mark.parametrize("real_setup", [False, True])
def test_update_whose_output_is_closed_runs_to_its_end(update_bench, real_setup):
    """Neither the script nor the setup it calls ends at the closed output."""
    target = update_bench.release_with_the_script() if real_setup else update_bench.new

    assert update_bench.update_unread() == 0

    assert update_bench.head() == target
    assert update_bench.changes()[-3:] == STARTED


@pytest.mark.parametrize("fails", ["uv", "setup"])
def test_update_whose_output_is_closed_still_goes_back(update_bench, fails):
    before = update_bench.unit_texts()
    extra = {}
    if fails == "uv":
        update_bench.uv_fails.touch()
    else:
        extra["STAND_IN_SETUP_CODE"] = "7"

    assert update_bench.update_unread(**extra) == 1

    assert (update_bench.head(), update_bench.branch()) == (update_bench.old, "main")
    assert _git(update_bench.code, "status", "--porcelain") == ""
    assert update_bench.unit_texts() == before
    assert update_bench.changes()[-3:] == STARTED


@pytest.mark.parametrize("rules", [WAKE_OFF, WAKE_REFUSED], ids=["off", "refused"])
def test_a_message_nobody_reads_is_no_failed_start(update_bench, rules):
    """The start of the units ends with a message on the wake timer; that it cannot be written is
    no reason to go back."""
    _with_wake_timer(update_bench)
    _wake_rules(update_bench, *rules)

    assert update_bench.update_unread() == 0

    assert update_bench.head() == update_bench.new


# --- Several areas ----------------------------------------------------------------------------

AREA = "Accounting"


def _area_names(area: str = AREA) -> list[str]:
    return [f"vbkb-{kind}-{area}.{end}" for kind in AREA_KINDS for end in ("service", "timer")]


def _area_config(bench: Bench, area: str = AREA) -> Path:
    """A config with a memory, log and work folder of its own."""
    folder = bench.root / "areas" / area
    if not folder.exists():
        return test_locations.fresh_locations(folder, example=False).config
    return folder / bench.location.config.relative_to(bench.root / "locations")


def _setup_area(bench: Bench, *arguments: str, area: str = AREA):
    config = str(_area_config(bench, area))
    return bench.run("--setup", "--area", area, "--config", config, *arguments, config=False)


def _texts(bench: Bench) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in bench.units.iterdir()}


def _rest_days(config: Path, days: list[int]) -> None:
    """All seven: energy saving mode, so there is a wake plan."""
    values = json.loads(config.read_text(encoding="utf-8"))
    values["times"] = {"rest_days": days}
    config.write_text(json.dumps(values), encoding="utf-8")


def _put_aside(bench: Bench, *names: str) -> None:
    for name in names:
        (bench.units / name).rename(bench.units / f"{name}.removed-2030-01-02")


def test_an_area_gets_units_of_its_own_and_the_others_stay(bench):
    assert bench.run("--setup").returncode == 0
    before = _texts(bench)
    bench.forget_calls()

    result = _setup_area(bench, "--reconcile-at", "03:40")

    output = _output(result)
    assert result.returncode == 0, output
    texts = _texts(bench)
    assert sorted(texts) == sorted([*UNIT_NAMES, *_area_names()])
    assert before.items() <= texts.items()
    config = _area_config(bench)
    for kind in AREA_KINDS:
        lines = texts[f"vbkb-{kind}-{AREA}.service"].splitlines()
        assert f'ExecStart="{SCRIPT}" --run {kind} --area {AREA} --config "{config}"' in lines
        assert f"Unit vbkb-{kind}-{AREA} (" in output
    assert "OnCalendar=*-*-* 03:40" in texts[f"vbkb-reconcile-{AREA}.timer"]
    timers = [f"vbkb-{kind}-{AREA}.timer" for kind in AREA_KINDS]
    enable = ["--user", "enable", "--now", *timers, "vbkb-permissions.timer"]
    assert enable in bench.calls("systemctl")
    assert f"Done (area {AREA})." in output


def test_the_wake_timer_of_an_area_starts_its_service(bench):
    _rest_days(_area_config(bench), list(range(7)))

    result = _setup_area(bench)

    output = _output(result)
    assert result.returncode == 0, output
    assert f"Wake timer enabled: vbkb-wake-{AREA}.timer" in output
    service = _texts(bench)[f"vbkb-wake-{AREA}.service"]
    assert f"start --no-block vbkb-service-{AREA}.service" in service
    assert not (bench.units / WAKE_TIMER).exists()


def test_a_name_that_differs_only_in_case_is_refused(bench):
    assert _setup_area(bench).returncode == 0
    before = _texts(bench)

    result = _setup_area(bench, area=AREA.lower())

    assert result.returncode == 1, _output(result)
    assert f"there is an area {AREA} already" in _output(result)
    assert _texts(bench) == before


@pytest.mark.parametrize("area", ["", AREA])
@pytest.mark.parametrize("trial", [True, False])
def test_setup_does_not_replace_units_with_another_config(bench, area, trial):
    """A forgotten `--area` would take the units away from another area."""
    words = ["--setup", "--area", area] if area else ["--setup"]
    assert bench.run(*words).returncode == 0
    before = _texts(bench)
    bench.forget_calls()
    other = _area_config(bench, "Other")
    if trial:
        words.append("--dry-run")

    result = bench.run(*words, "--config", str(other), config=False)

    output = _output(result)
    assert result.returncode == 1, output
    assert "Nothing set up:" in output
    assert str(bench.location.config) in output
    assert str(other) in output
    assert "--area NAME" in output
    assert (f"If the area {AREA} is to" if area else "If the area without a name is to") in output
    assert (f"--remove --area {AREA}," if area else "--remove,") in output
    assert _texts(bench) == before
    assert bench.calls("systemctl") == []
    memory = json.loads(other.read_text(encoding="utf-8"))["machine"]["memory"]
    assert not (Path(memory) / docs_task.FOLDER).exists()


def test_the_same_config_by_another_path_is_no_other_config(bench):
    assert bench.run("--setup").returncode == 0
    link = bench.root / "link.json"
    link.symlink_to(bench.location.config)

    result = bench.run("--setup", "--config", str(link), config=False)

    assert result.returncode == 0, _output(result)


def test_without_config_the_usual_place_is_compared(update_bench):
    usual = update_bench.bench.root / "_Config" / "pipeline" / "config.json"

    result = update_bench.run("--setup")

    assert result.returncode == 1
    assert f"this call names {usual}." in _output(result)

    usual.parent.mkdir(parents=True)
    usual.symlink_to(update_bench.bench.location.config)

    assert "already runs with the config" not in _output(update_bench.run("--setup"))


@pytest.mark.parametrize("trial", [True, False])
@pytest.mark.parametrize(("area", "other"), [("", AREA), (AREA, ""), (AREA, "Other")])
def test_setup_refuses_the_config_of_another_area(bench, area, other, trial):
    """Two areas on one config: the service of the second would end at the lock of the first."""
    assert bench.run("--setup", *(("--area", other) if other else ())).returncode == 0
    before = _texts(bench)
    bench.forget_calls()
    link = bench.root / "link.json"
    link.symlink_to(bench.location.config)
    words = ["--setup", *(("--area", area) if area else ()), *(("--dry-run",) if trial else ())]

    result = bench.run(*words, "--config", str(link), config=False)

    output = _output(result)
    assert result.returncode == 1, output
    assert "Nothing set up" in output
    which = f"the area {other}" if other else "the area without a name"
    assert f"{which} already uses the config {bench.location.config}." in output
    assert (f"--setup --area {area} --config FILE" if area else "--setup --config FILE") in output
    assert (f"--remove --area {other}." if other else "--remove.") in output
    assert _texts(bench) == before
    assert bench.calls("systemctl") == []


def test_setup_of_a_further_area_without_config_is_refused_at_the_usual_place(update_bench):
    usual = update_bench.bench.root / "_Config" / "pipeline" / "config.json"
    usual.parent.mkdir(parents=True)
    usual.symlink_to(update_bench.bench.location.config)
    before = update_bench.unit_texts()

    result = update_bench.run("--setup", "--area", AREA)

    output = _output(result)
    assert result.returncode == 1, output
    assert f"already uses the config {update_bench.bench.location.config}." in output
    assert update_bench.unit_texts() == before


@pytest.mark.parametrize("case", ["no service", "other folder"])
def test_only_an_own_service_unit_makes_an_area_with_a_config(bench, case):
    """A reconcile unit added by hand is no area: a company without areas must not notice."""
    assert bench.run("--setup").returncode == 0
    kind = "reconcile" if case == "no service" else "service"
    text = (bench.units / f"vbkb-{kind}.service").read_text(encoding="utf-8")
    if case == "other folder":
        text = text.replace(str(SCRIPT), "/elsewhere/vbkb_setup.sh")
    (bench.units / f"vbkb-{kind}-noon.service").write_text(text, encoding="utf-8")

    result = bench.run("--setup")

    assert result.returncode == 0, _output(result)


def test_new_kinds_are_switched_on_when_an_older_script_updates(bench):
    """It does not know them, so the setup it calls does it."""
    assert bench.run("--setup").returncode == 0
    new = [n for n in UNIT_NAMES if n.startswith(("vbkb-structure", "vbkb-permissions"))]
    _put_aside(bench, *new)
    bench.forget_calls()

    result = bench.run("--setup", VBKB_SETUP_HOLD="1")

    assert result.returncode == 0, _output(result)
    changes = [call for call in bench.calls("systemctl") if not call[1].startswith("is-")]
    assert changes == [
        ["--user", "daemon-reload"],
        ["--user", "enable", "--now", "vbkb-structure.timer", "vbkb-permissions.timer"],
    ]


def test_the_checks_come_on_again_after_a_failed_first_update(bench):
    """The older script does not know them: on its way back it leaves their files, switched off.
    Every later update switches them on, whichever script runs it."""
    text = SCRIPT.read_text(encoding="ascii")
    older = re.sub(r"(?m)^add_kind (structure|permissions) .*\n", "", text)
    assert older.count("\nadd_kind ") == text.count("\nadd_kind ") - len(CHECKS)
    update_bench = UpdateBench(bench, older)
    assert not any("structure" in name for name in update_bench.unit_texts())
    update_bench.release_with_the_script()

    failed = update_bench.update(STAND_IN_DOCS_CODE="4")

    assert failed.returncode == 1, _output(failed)
    assert "old state is back" in _output(failed)
    assert "vbkb-structure.timer" in update_bench.unit_texts()
    assert not any("vbkb-structure" in change for change in update_bench.changes())

    update_bench.states(ran=("service", "ai"), off=CHECKS)
    bench.forget_calls()
    second = update_bench.update()

    assert second.returncode == 0, _output(second)
    assert CHECKS_ON in update_bench.changes()

    update_bench.release_with_the_script("v0.8.13")
    bench.forget_calls()
    third = update_bench.update()

    assert third.returncode == 0, _output(third)
    assert CHECKS_ON in update_bench.changes()
    assert not any(change.startswith("disable") for change in update_bench.changes())


def test_remove_takes_one_area_and_the_shared_things_with_the_last(bench):
    assert bench.run("--setup").returncode == 0
    assert _setup_area(bench).returncode == 0
    bench.forget_calls()

    trial = bench.run("--remove", "--area", AREA, "--dry-run", config=False)

    output = _output(trial)
    assert trial.returncode == 0, output
    assert bench.calls("systemctl") == []
    would = [line for line in output.splitlines() if line.startswith("would take out: ")]
    assert f"would take out: {bench.units}/vbkb-service-{AREA}.service" in would
    assert not any("vbkb-permissions" in line or line.endswith("bin/vbkb") for line in would)

    result = bench.run("--remove", "--area", AREA, config=False)

    output = _output(result)
    assert result.returncode == 0, output
    assert "Other areas stay set up: the one without a name;" in output
    timers = [f"vbkb-{kind}-{AREA}.timer" for kind in AREA_KINDS]
    assert bench.calls("systemctl") == [
        ["--user", "stop", *timers],
        ["--user", "stop", *(f"vbkb-{kind}-{AREA}.service" for kind in AREA_KINDS)],
        ["--user", "disable", "--now", *timers],
        ["--user", "daemon-reload"],
    ]
    assert {name for name in _texts(bench) if ".removed-" not in name} == set(UNIT_NAMES)
    assert bench.link.is_symlink()

    last = bench.run("--remove")

    assert last.returncode == 0, _output(last)
    assert "Other areas" not in _output(last)
    assert all(".removed-" in name for name in _texts(bench))
    assert not bench.link.is_symlink()


@pytest.mark.parametrize("trial", [True, False])
@pytest.mark.parametrize(("area", "named"), [("", AREA), (AREA, ""), ("Other", AREA)])
def test_remove_refuses_the_config_of_another_area(bench, area, named, trial):
    """A forgotten `--area` would stop the area without a name, though another one was meant."""
    assert bench.run("--setup").returncode == 0
    assert _setup_area(bench).returncode == 0
    before = _texts(bench)
    bench.forget_calls()
    config = _area_config(bench) if named else bench.location.config
    words = ["--remove", *(("--area", area) if area else ()), *(("--dry-run",) if trial else ())]

    result = bench.run(*words, "--config", str(config), config=False)

    output = _output(result)
    assert result.returncode == 1, output
    assert "Nothing taken out: " in output
    assert ("is not set up" if area == "Other" else "does not run with the config") in output
    lines = output.splitlines()
    assert f"  (without a name): {bench.location.config}" in lines
    assert f"  {AREA}: {_area_config(bench)}" in lines
    assert "--remove --area NAME" in output
    assert _texts(bench) == before
    assert bench.calls("systemctl") == []


def test_remove_names_the_call_that_sets_the_area_up_again(bench):
    """Also with the config by another path; the printed call works as it stands there."""
    assert bench.run("--setup").returncode == 0
    old = _area_config(bench)
    spaced = old.with_name("old config.json")
    spaced.write_bytes(old.read_bytes())
    words = ["--area", AREA, "--config"]
    assert bench.run("--setup", *words, str(spaced), config=False).returncode == 0
    before = _texts(bench)
    link = bench.root / "link.json"
    link.symlink_to(spaced)

    result = bench.run("--remove", *words, str(link), config=False)

    output = _output(result)
    assert result.returncode == 0, output
    start = "Set up again with "
    last = output.splitlines()[-1]
    assert last.startswith(f"{start}--setup --area {AREA} --config ")
    again = subprocess.run(
        ["bash", "-c", f'bash "$0" {last.removeprefix(start)}', str(SCRIPT)],
        cwd=bench.root,
        env=bench.environment(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )
    assert again.returncode == 0, _output(again)
    assert {n: t for n, t in _texts(bench).items() if ".removed-" not in n} == before

    unnamed = bench.run("--remove", config=False)

    assert unnamed.returncode == 0, _output(unnamed)
    call = f"{start}--setup --config {bench.location.config}"
    assert _output(unnamed).splitlines()[-1] == call


@pytest.mark.parametrize("fails", ["daemon-reload", "link"])
def test_remove_names_the_call_also_when_it_fails_after_the_units(bench, fails):
    """The units are out then, so nothing else names the config any more."""
    assert _setup_area(bench).returncode == 0
    if fails == "link":
        bench.link.parent.chmod(0o555)
    else:
        bench.rules("systemctl", [["daemon-reload", "", 1]])

    try:
        result = bench.run("--remove", "--area", AREA, config=False)
    finally:
        bench.link.parent.chmod(0o755)

    output = _output(result)
    assert result.returncode == 1, output
    assert ("not renamed" if fails == "link" else "daemon-reload failed") in output
    assert all(".removed-" in name for name in _texts(bench))
    call = f"Set up again with --setup --area {AREA} --config {_area_config(bench)}"
    assert result.stdout.splitlines()[-1].endswith(call)


def test_remove_of_the_only_area_takes_any_config(bench):
    assert bench.run("--setup").returncode == 0

    result = bench.run("--remove", "--config", str(bench.root / "moved.json"), config=False)

    assert result.returncode == 0, _output(result)
    assert _output(result).splitlines()[-1] == "Set up again with --setup."


def test_remove_takes_nothing_out_when_the_programs_cannot_be_stopped(bench):
    assert bench.run("--setup").returncode == 0
    bench.rules("systemctl", [["stop", "", 1]])

    result = bench.run("--remove")

    assert result.returncode == 1, _output(result)
    assert "nothing taken out" in _output(result)
    assert sorted(_texts(bench)) == sorted(UNIT_NAMES)
    assert bench.link.is_symlink()


def test_remove_leaves_units_of_another_code_folder(bench):
    assert bench.run("--setup").returncode == 0
    for kind in KINDS:
        unit = bench.units / f"vbkb-{kind}.service"
        text = unit.read_text(encoding="utf-8")
        unit.write_text(text.replace(str(SCRIPT), "/elsewhere/vbkb_setup.sh"), encoding="utf-8")
    (bench.units / WAKE_TIMER).write_text("[Timer]\n", encoding="utf-8")
    before = _texts(bench)
    bench.forget_calls()

    result = bench.run("--remove")

    assert result.returncode == 0, _output(result)
    assert "belongs to another code folder" in _output(result)
    assert _texts(bench) == before
    assert bench.calls("systemctl") == []


class AreasBench(UpdateBench):
    """In addition the area `Accounting`, reconcile at 03:40."""

    def __init__(self, bench: Bench) -> None:
        super().__init__(bench)
        self.config = bench.location.config
        self.area_config = _area_config(bench)
        self.setup_area()

    def setup_area(self, area: str = AREA) -> None:
        config = str(_area_config(self.bench, area))
        words = ["--setup", "--area", area, "--config", config, "--reconcile-at", "03:40"]
        result = self.run(*words)
        assert result.returncode == 0, _output(result)
        self.bench.forget_calls()

    def unnamed_put_aside(self) -> None:
        """All units of the area without a name; the permission check is of the code folder."""
        _put_aside(self.bench, *(name for name in UNIT_NAMES if "permissions" not in name))


@pytest.fixture
def areas_bench(bench) -> AreasBench:
    return AreasBench(bench)


def test_update_takes_every_area_with_its_config_and_time(areas_bench):
    off = f"vbkb-ai-{AREA}.timer"
    rules = [
        [f"is-enabled --quiet {off}", "", 1],
        [f"is-active --quiet {off}", "", 3],
        [f"is-active vbkb-service-{AREA}.service", "active", 0],
        ["is-active vbkb-", "inactive", 3],
    ]
    areas_bench.bench.rules("systemctl", rules)

    result = areas_bench.update()

    output = _output(result)
    assert result.returncode == 0, output
    again = "--reconcile-at 03:40 --config"
    assert areas_bench.noted()[1:] == [
        f"setup hold=1 --setup --reconcile-at 03:15 --config {areas_bench.config}",
        f"setup hold=1 --setup --area {AREA} {again} {areas_bench.area_config}",
    ]
    timers, services, disabled, checks, started, ran = areas_bench.changes()
    assert timers.startswith("stop vbkb-service.timer ")
    assert services.startswith("stop vbkb-service.service ")
    stopped = {*timers.split()[1:], *services.split()[1:]}
    assert stopped == {*UNIT_NAMES, *_area_names()}
    assert disabled == f"disable --now {off}"
    all_timers = {*TIMERS, *(name for name in _area_names() if name.endswith(".timer"))}
    check_timers = {name for name in all_timers if name.startswith(("vbkb-str", "vbkb-per"))}
    assert checks.startswith("enable --now ")
    assert set(checks.split()[2:]) == check_timers
    assert started.startswith("start ")
    assert set(started.split()[1:]) == all_timers - check_timers - {off}
    assert ran == f"start --no-block vbkb-service-{AREA}.service"


@pytest.mark.parametrize("begun", [False, True])
@pytest.mark.parametrize("area", ["", AREA])
def test_the_steps_by_hand_work_after_an_update_with_another_config(bench, area, begun):
    """They go back to the config from before, which the setup would refuse if the units already had
    the new one (`begun`)."""
    update_bench = AreasBench(bench) if area else UpdateBench(bench)
    if area:
        update_bench.unnamed_put_aside()
    old = update_bench.area_config if area else bench.location.config
    spaced = old.with_name("old config.json")
    spaced.write_bytes(old.read_bytes())
    service = f"vbkb-service-{area}.service" if area else "vbkb-service.service"
    for unit in bench.units.iterdir():
        unit.write_text(unit.read_text(encoding="utf-8").replace(str(old), str(spaced)), "utf-8")
    new = old.with_name("new config.json")
    new.write_bytes(old.read_bytes())
    update_bench.release_with_the_script()
    if begun:
        failing = {"STAND_IN_DOCS_CODE": "4", "STAND_IN_UV_FAILS_AFTER_DOCS": "1"}
    else:
        failing = {}
        update_bench.uv_fails_always.touch()

    result = update_bench.update("--config", str(new), **failing)

    output = _output(result)
    assert result.returncode == 1, output
    assert "The way back failed too" in output
    assert str(new if begun else spaced) in update_bench.unit_texts()[service]
    lines = output[output.index("  1. ") : output.index("  5. ")].splitlines()
    steps = [line[5:] for line in lines]
    option = f" --area {area}" if area else ""
    assert [step for step in steps if "--remove" in step] == (
        [f"./vbkb_setup.sh --remove{option}"] if begun else []
    )
    update_bench.uv_fails_always.rename(bench.root / "uv_works_again")
    bench.forget_calls()
    for step in steps:
        done = subprocess.run(
            ["bash", "-c", step],
            cwd=update_bench.code,
            env=update_bench.environment(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
        )
        assert done.returncode == 0, f"{step}\n{_output(done)}"
    assert (update_bench.head(), update_bench.branch()) == (update_bench.old, "main")
    assert str(spaced) in update_bench.unit_texts()[service]
    assert str(new) not in update_bench.unit_texts()[service]
    enabled = [change for change in update_bench.changes() if change.startswith("enable --now")]
    assert service.replace(".service", ".timer") in enabled[-1]


@pytest.mark.parametrize("fails", [False, True])
def test_update_and_way_back_pass_with_two_areas_on_one_config(areas_bench, fails):
    """With the real setup script, which refuses this when called by hand."""
    for unit in areas_bench.bench.units.iterdir():
        text = unit.read_text(encoding="utf-8")
        text = text.replace(str(areas_bench.area_config), str(areas_bench.config))
        unit.write_text(text, encoding="utf-8")
    before = areas_bench.unit_texts()
    areas_bench.release_with_the_script()

    result = areas_bench.update(**({"STAND_IN_DOCS_CODE": "4"} if fails else {}))

    output = _output(result)
    assert result.returncode == (1 if fails else 0), output
    assert ("old state is back" in output) is fails
    assert "already uses" not in output
    assert (areas_bench.head() == areas_bench.old) is fails
    assert areas_bench.unit_texts() == before


def test_the_steps_by_hand_work_with_several_areas(areas_bench):
    before = areas_bench.unit_texts()
    areas_bench.uv_fails_always.touch()
    output = _output(areas_bench.update())
    assert "The way back failed too" in output
    lines = output[output.index("  1. ") : output.index("  5. ")].splitlines()
    areas_bench.uv_fails_always.rename(areas_bench.bench.root / "uv_works_again")

    for step in [line[5:] for line in lines]:
        done = subprocess.run(
            ["bash", "-c", step],
            cwd=areas_bench.code,
            env=areas_bench.environment(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
        )
        assert done.returncode == 0, f"{step}\n{_output(done)}"

    assert sum("--setup" in line for line in lines) == 2
    assert areas_bench.unit_texts() == before


@pytest.mark.parametrize("off", ["", AREA])
def test_update_names_the_area_that_stands_still(areas_bench, off):
    """That another one runs is no sign for it."""
    timer = f"vbkb-service-{off}.timer" if off else "vbkb-service.timer"
    areas_bench.bench.rules("systemctl", [[f"is-active --quiet {timer}", "", 3]])

    result = areas_bench.update("--commit", areas_bench.old)

    assert result.returncode == 0, _output(result)
    named = (
        f"the area {AREA} (--setup --area {AREA})" if off else "the area without a name (--setup)"
    )
    assert f"{STANDS_STILL}{named}." in _output(result).splitlines()[-1]


def test_update_as_dry_run_shows_the_setup_of_every_area(areas_bench):
    result = areas_bench.update("--dry-run")

    output = _output(result)
    assert result.returncode == 0, output
    assert f"4. vbkb_setup.sh --setup --reconcile-at 03:15 --config {areas_bench.config}" in output
    assert f"5. vbkb_setup.sh --setup --area {AREA} --reconcile-at 03:40" in output
    assert areas_bench.untouched()


@pytest.mark.parametrize("option", ["--config", "--reconcile-at"])
def test_update_of_several_areas_refuses_what_would_count_for_all(areas_bench, option):
    value = str(areas_bench.config) if option == "--config" else "02:00"

    result = areas_bench.update(option, value)

    assert result.returncode == 1, _output(result)
    assert "several areas" in _output(result)
    assert areas_bench.untouched()


def test_update_with_another_config_changes_the_only_area(update_bench):
    other = _area_config(update_bench.bench, "Other")
    update_bench.release_with_the_script()

    result = update_bench.update("--config", str(other))

    assert result.returncode == 0, _output(result)
    assert f'--config "{other}"' in update_bench.unit_texts()["vbkb-service.service"]


def test_update_that_fails_in_the_second_area_brings_everything_back(areas_bench):
    before = areas_bench.unit_texts()
    text = f"""\
#!/usr/bin/env bash
if [[ "$*" == *"--area {AREA}"* ]]; then exit 7; fi
echo changed >>"{areas_bench.bench.units}/vbkb-service.service"
"""
    areas_bench.commit("fails", **{SCRIPT.name: text})
    _git(areas_bench.origin, "tag", "v0.8.13")

    result = areas_bench.update()

    output = _output(result)
    assert result.returncode == 1, output
    assert f"for the area {AREA} ended with exit code 7" in output
    assert "old state is back" in output
    assert areas_bench.unit_texts() == before
    assert areas_bench.head() == areas_bench.old


def test_the_way_by_hand_switches_off_right_after_the_setup_of_the_area(areas_bench):
    """Not after the setups of all areas: until then what was off would run."""
    names = ("vbkb-ai", f"vbkb-ai-{AREA}", f"vbkb-wake-{AREA}")
    _rest_days(areas_bench.area_config, list(range(7)))
    areas_bench.setup_area()
    areas_bench.bench.rules(
        "systemctl", [[f"is-enabled --quiet {name}.timer", "", 1] for name in names]
    )
    areas_bench.uv_fails_always.touch()

    output = _output(areas_bench.update())

    listed = " ".join(f"{name}.timer" for name in names)
    assert f"Off before the update: {listed};" in output
    lines = output[output.index("  4. ") : output.index("  5. ")].splitlines()
    first, off, second, *off_area = [line[5:] for line in lines]
    assert first.startswith("./vbkb_setup.sh --setup --reconcile-at")
    assert second.startswith(f"./vbkb_setup.sh --setup --area {AREA}")
    assert off == (
        "systemctl --user disable --now vbkb-ai.timer; systemctl --user stop vbkb-ai.service"
    )
    assert off_area == [
        f"systemctl --user disable --now vbkb-ai-{AREA}.timer; "
        f"systemctl --user stop vbkb-ai-{AREA}.service",
        f"systemctl --user disable --now vbkb-wake-{AREA}.timer",
    ]


def test_the_way_by_hand_names_every_area_and_only_present_units(areas_bench):
    areas_bench.uv_fails_always.touch()

    output = _output(areas_bench.update())

    first = f"  4. ./vbkb_setup.sh --setup --reconcile-at 03:15 --config {areas_bench.config}"
    assert first in output.splitlines()
    assert f"\n     ./vbkb_setup.sh --setup --area {AREA} --reconcile-at 03:40 --config" in output
    stop = next(line for line in output.splitlines() if line.startswith("  1. systemctl"))
    assert set(stop.split()[4:]) == {*UNIT_NAMES, *_area_names()}


@pytest.mark.parametrize("gone", ["", AREA])
@pytest.mark.parametrize("fails", [True, False])
def test_update_never_starts_a_wake_timer_like_an_ordinary_one(areas_bench, gone, fails):
    """Of no area: one its setup has taken out would make the update fail, and the way back too."""
    for config in (areas_bench.config, areas_bench.area_config):
        _rest_days(config, list(range(7)))
    areas_bench.setup("--reconcile-at", "03:15")
    areas_bench.setup_area()
    before = areas_bench.unit_texts()
    _rest_days(areas_bench.area_config if gone else areas_bench.config, [5, 6])
    areas_bench.release_with_the_script()

    result = areas_bench.update(**({"STAND_IN_DOCS_CODE": "4"} if fails else {}))

    output = _output(result)
    changes = areas_bench.changes()
    started = [change for change in changes if change.startswith("start ")]
    assert started
    assert not any("vbkb-wake" in change for change in started)
    stays, out = WAKE_TIMER, f"vbkb-wake-{AREA}.timer"
    if not gone:
        stays, out = out, stays
    if fails:
        assert result.returncode == 1, output
        assert "old state is back" in output
        assert before.items() <= areas_bench.unit_texts().items()
        assert set(changes[-2:]) == {f"enable --now {stays}", f"enable --now {out}"}
    else:
        assert result.returncode == 0, output
        assert changes[-1] == f"enable --now {stays}"
        assert f"enable --now {out}" not in changes
        assert out not in areas_bench.unit_texts()


def test_the_permission_check_alone_is_no_area_without_a_name(areas_bench):
    areas_bench.unnamed_put_aside()

    result = areas_bench.update("--dry-run")

    output = _output(result)
    assert result.returncode == 0, output
    assert output.count("vbkb_setup.sh --setup") == 1
    assert f"vbkb_setup.sh --setup --area {AREA}" in output


def test_the_permission_check_gets_the_config_of_every_area(areas_bench):
    """Looked up at the start: first the area without a name, then by the alphabet, whatever the
    case. The start log lies in the log folder of the first one."""
    for area in ("Zoo", "aerial"):
        areas_bench.setup_area(area)

    result = areas_bench.run("--run", "permissions")

    assert result.returncode == 0, _output(result)
    named = [_area_config(areas_bench.bench, area) for area in (AREA, "aerial", "Zoo")]
    words = [f"--config {config}" for config in (areas_bench.config, *named)]
    assert areas_bench.noted()[-1] == " ".join(["permissions --when-due", *words])
    log_folder = areas_bench.bench.location.log_folder
    assert "ended with 0" in (log_folder / "_permissions.log").read_text(encoding="utf-8")

    areas_bench.unnamed_put_aside()

    assert areas_bench.run("--run", "permissions").returncode == 0
    assert areas_bench.noted()[-1] == " ".join(["permissions --when-due", *words[1:]])


def test_the_structure_check_of_an_area(areas_bench):
    config = areas_bench.area_config

    result = areas_bench.run("--run", "structure", "--area", AREA, "--config", str(config))

    assert result.returncode == 0, _output(result)
    assert areas_bench.noted()[-1] == f"structure --when-due --config {config}"
    folder = json.loads(config.read_text(encoding="utf-8"))["machine"]["log_folder"]
    text = (Path(folder) / "_structure.log").read_text(encoding="utf-8")
    assert f"structure --when-due (area {AREA})" in text
    assert "waiting for the memory" not in text


def test_reset_names_the_units_of_the_area_with_this_config(areas_bench):
    places = _scan_machine(areas_bench.bench.root / "reset", setup={"computer_kind": "scan"})
    folder = places["configuration"]
    unit = areas_bench.bench.units / f"vbkb-service-{AREA}.service"
    text = unit.read_text(encoding="utf-8")
    config = str(folder / "pipeline" / "config.json")
    unit.write_text(text.replace(str(areas_bench.area_config), config), encoding="utf-8")

    result = areas_bench.run("--reset", "config", "--config-folder", str(folder))

    output = _output(result)
    assert result.returncode == 0, output
    assert f"systemctl --user stop vbkb-service-{AREA}.service vbkb-ai-{AREA}.service)" in output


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
        ("--update", "--setup"),
        ("--update", "--commit", "main"),
        ("--update", "--commit", "v0.8.10"),
        ("--update", "--extra", "--bad"),
        ("--setup", "--commit", "deadbeef"),
        ("--setup", "--extra", "telegram"),
        ("setup",),
        ("--setup", "--area", "B\u00fcro"),
        ("--setup", "--area", "a b"),
        ("--setup", "--area", "x.y"),
        ("--setup", "--area", "a/b"),
        ("--setup", "--area", "-x"),
        ("--setup", "--area", "_x"),
        ("--setup", "--area", "a" * 62),
        ("--update", "--area", "Accounting"),
        ("--reset", "config", "--config-folder", "x", "--area", "Accounting"),
        ("--run", "permissions", "--area", "Accounting"),
        ("--run", "permissions", "--config", "x"),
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
