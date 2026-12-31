"""Tests for `base.processes`: deadline including process tree, locating programs, starting
detached, keeping the machine awake."""

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.environment.replace_program import Answer, ReplaceProgram
from vbkb.base import processes

only_windows = pytest.mark.skipif(sys.platform != "win32", reason="Verhalten nach Windows-Art")

PY = sys.executable

GRANDCHILD_HOLDS_OUTPUT = """
import subprocess, sys
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print(grandchild.pid, flush=True)
"""


def _alive(pid: int) -> bool:
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102  # WAIT_TIMEOUT
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


def _end_soon(pid: int, seconds: float = 10) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not _alive(pid):
            return True
        time.sleep(0.1)
    return False


# --- Run with deadline -----------------------------------------------------------------------


def test_run_with_deadline_returns_output_and_input():
    script = (
        "import sys; d = sys.stdin.buffer.read(); sys.stdout.buffer.write(d.upper()); "
        "sys.stderr.write('auf stderr'); sys.exit(3)"
    )
    result = processes.run_with_deadline([PY, "-c", script], deadline_s=60, input_="hello")
    assert result.return_value == 3
    assert result.output == b"HELLO"
    assert result.error_output == b"auf stderr"


def test_input_goes_in_as_utf8_and_without_input_stdin_is_empty():
    echo = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
    assert processes.run_with_deadline([PY, "-c", echo], deadline_s=60, input_="Grüße").output == (
        "Grüße".encode()
    )
    assert processes.run_with_deadline([PY, "-c", echo], deadline_s=60).output == b""


def test_tree_end_normal_run_returns_returncode():
    assert processes.run_with_deadline([PY, "-c", "pass"], deadline_s=60).return_value == 0


def test_run_in_the_work_folder(tmp_path):
    script = "import os; print(os.getcwd(), end='')"
    result = processes.run_with_deadline([PY, "-c", script], deadline_s=60, work_dir=tmp_path)
    assert Path(result.output.decode()).resolve() == tmp_path.resolve()


def test_run_with_deadline_ends_a_hanging_process():
    begin = time.monotonic()
    with pytest.raises(processes.Timeout) as error:
        processes.run_with_deadline([PY, "-c", "import time; time.sleep(120)"], deadline_s=1)
    assert time.monotonic() - begin < 30
    assert error.value.deadline_s == 1
    assert str(error.value).startswith("Deadline of 1 s exceeded: ")


def test_timeout_is_not_an_environment_error():
    """A timeout counts in the counting rule; it must not look like `OSError` (environment)."""
    assert not issubclass(processes.Timeout, OSError)


def test_time_limit_ends_the_whole_process_tree(tmp_path):
    """After the deadline the grandchild that keeps the output open also ends (like `soffice.bin`
    behind `soffice.exe` or a child of `claude`)."""
    replace = ReplaceProgram(tmp_path / "replace")
    replace.preset(Answer(stdout="never", stuck_s=120))
    begin = time.monotonic()
    with pytest.raises(processes.Timeout):
        processes.run_with_deadline([str(replace.program)], deadline_s=3)
    assert time.monotonic() - begin < 30
    children = replace.child_processes()
    assert len(children) == 1
    assert _end_soon(children[0])


def test_run_with_deadline_does_not_wait_for_grandchild_processes():
    """If the program ends but a grandchild keeps the output open, the caller does not wait for it;
    the grandchild is ended too."""
    begin = time.monotonic()
    result = processes.run_with_deadline([PY, "-c", GRANDCHILD_HOLDS_OUTPUT], deadline_s=60)
    assert time.monotonic() - begin < 30
    assert result.return_value == 0
    grandchild = int(result.output.split()[0])
    assert _end_soon(grandchild)


def test_missing_program_is_an_environment_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        processes.run_with_deadline([str(tmp_path / "missing.exe")], deadline_s=10)


def test_subprogram_environment_without_changing_the_parent_process(monkeypatch):
    """A subprogram gets a new value (e.g. a renewed token), the parent process stays untouched;
    `None` means: what was inherited stays."""
    monkeypatch.setenv("VBKB_PROBE", "old")
    script = "import os; print(os.environ.get('VBKB_PROBE'), end='')"
    new = processes.run_with_deadline(
        [PY, "-c", script], deadline_s=60, environment={"VBKB_PROBE": "new"}
    )
    assert new.output == b"new"
    assert os.environ["VBKB_PROBE"] == "old"
    inherited = processes.run_with_deadline(
        [PY, "-c", script], deadline_s=60, environment={"VBKB_PROBE": None}
    )
    assert inherited.output == b"old"


# --- Locating programs -------------------------------------------------------------------------


def _tool(folder: Path, name: str = "tool") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        file = folder / f"{name}.cmd"
        file.write_text("@echo off\r\n", encoding="ascii")
    else:
        file = folder / name
        file.write_text("#!/bin/sh\n", encoding="ascii")
        file.chmod(0o755)
    return file


def test_program_name_is_found_on_the_search_path(tmp_path, monkeypatch):
    file = _tool(tmp_path / "bin")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    find = processes.program_find("tool")
    assert find is not None
    assert Path(find).resolve() == file.resolve()
    assert processes.program_find("gives_it_nirgends_4711") is None


def test_path_must_exist_as_a_file(tmp_path):
    file = _tool(tmp_path / "bin")
    assert processes.program_find(str(file)) == str(file)
    assert processes.program_find(str(tmp_path / "bin" / "missing.exe")) is None
    assert processes.program_find(str(tmp_path / "bin")) is None, "ein Ordner ist kein Programm"


@only_windows
def test_path_with_environment_variable(tmp_path, monkeypatch):
    file = _tool(tmp_path / "bin")
    monkeypatch.setenv("VBKB_PROBE_ORT", str(tmp_path))
    find = processes.program_find(r"%VBKB_PROBE_ORT%\bin\tool.cmd")
    assert find is not None
    assert Path(find) == file


def test_empty_or_missing_means_not_configured():
    for value in (None, "", "   "):
        assert not processes.configured(value)
        assert processes.program_find(value) is None
    assert processes.configured("tar")
    assert processes.configured(r"C:\fehlt\tar.exe")


def test_tar_as_program_name_is_found_via_the_path():
    expected = shutil.which("tar")
    if expected is None:
        pytest.skip("tar liegt auf diesem Rechner nicht im Suchpfad")
    assert processes.program_find("tar") == expected


# --- Code folder, start command, detached ----------------------------------------------------


def test_code_folder():
    folder = processes.code_folder()
    assert (folder / "vbkb" / "base" / "processes.py").is_file()
    assert (folder / "pyproject.toml").is_file()


def test_start_command_with_uv_and_extra_packages(monkeypatch):
    monkeypatch.setenv("UV", r"C:\werkzeuge\uv.exe")
    command = processes.start_command("vbkb.cli", extra_addon=["messenger"])
    assert command == [
        r"C:\werkzeuge\uv.exe",
        "run",
        "--quiet",
        "--no-dev",
        "--project",
        str(processes.code_folder()),
        "--extra",
        "messenger",
        "python",
        "-X",
        "utf8",
        "-m",
        "vbkb.cli",
    ]


def test_start_command_without_uv_takes_the_running_python(monkeypatch):
    monkeypatch.delenv("UV", raising=False)
    command = processes.start_command("vbkb.cli", extra_addon=["messenger"])
    assert command == [sys.executable, "-X", "utf8", "-m", "vbkb.cli"]


def test_start_command_loads_in_a_fresh_process():
    """The start command loads its module in a fresh process, with the code folder as working
    directory. The command list comes in the language of the config at the usual place
    (the default if none is readable) — so a command name is checked, not the heading."""
    result = processes.run_with_deadline(
        processes.start_command("vbkb.cli"), deadline_s=120, work_dir=processes.code_folder()
    )
    assert result.return_value == 0, result.error_output
    assert b"\n  run " in result.output


def test_detached_does_not_wait_and_takes_folder_and_environment(tmp_path):
    target = tmp_path / "ergebnis.txt"
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    script = (
        "import os, sys, time; time.sleep(3); "
        "text = os.getcwd() + '|' + os.environ['VBKB_PROBE']; "
        "open(sys.argv[1], 'w', encoding='utf-8').write(text)"
    )
    begin = time.monotonic()
    pid = processes.detached(
        [PY, "-c", script, str(target)], work_dir=tasks, environment={"VBKB_PROBE": "tick"}
    )
    assert time.monotonic() - begin < 2.5
    assert isinstance(pid, int)
    end = time.monotonic() + 60
    while not (target.exists() and target.read_text(encoding="utf-8")) and time.monotonic() < end:
        time.sleep(0.1)
    folder, value = target.read_text(encoding="utf-8").split("|")
    assert Path(folder).resolve() == tasks.resolve()
    assert value == "tick"


# --- Keeping the machine awake ---------------------------------------------------------------


def _with_write(monkeypatch) -> list[int]:
    calls: list[int] = []
    monkeypatch.setattr(processes, "WINDOWS", True)
    monkeypatch.setattr(processes, "_execution_condition", calls.append)
    return calls


def test_nested_only_the_outer_releases(monkeypatch):
    """The service keeps awake, runs inside it too; only the end of the outer one releases."""
    calls = _with_write(monkeypatch)
    awake = processes.IT_CONTINUOUS | processes.IT_SYSTEM_REQUIRED
    with processes.awake_held():
        assert calls == [awake]
        for _run in range(3):
            with processes.awake_held():
                assert processes.awake_depth() == 2
        assert calls == [awake], "zwischen den Läufen bleibt der Rechner wach"
    assert calls == [awake, processes.IT_CONTINUOUS]
    assert processes.awake_depth() == 0


def test_keep_awake_releases_also_on_error(monkeypatch):
    calls = _with_write(monkeypatch)
    with pytest.raises(RuntimeError), processes.awake_held():
        raise RuntimeError("Lauf scheitert")
    assert calls[-1] == processes.IT_CONTINUOUS
    assert processes.awake_depth() == 0


def test_awake_refused_is_a_warning_on_windows_too(monkeypatch, caplog):
    """Neither a refused take nor a refused release costs the work; one warning for the take
    until it works again."""
    refused = [True]

    def condition(flags: int) -> None:
        if refused[0]:
            raise OSError(87, "the parameter is incorrect")

    monkeypatch.setattr(processes, "WINDOWS", True)
    monkeypatch.setattr(processes, "_awake_warned", False)
    monkeypatch.setattr(processes, "_execution_condition", condition)
    done = []
    for number in range(2):
        with processes.awake_held():
            done.append(number)
    assert done == [0, 1]
    assert processes.awake_depth() == 0
    taken = [text for text in _warnings(caplog) if "not kept awake" in text]
    released = [text for text in _warnings(caplog) if "not released" in text]
    assert (len(taken), len(released)) == (1, 2)

    refused[0] = False
    with processes.awake_held():
        pass
    refused[0] = True
    with processes.awake_held():
        pass
    assert len([text for text in _warnings(caplog) if "not kept awake" in text]) == 2


# Stands in for `systemd-inhibit … cat`: gives back what it reads and ends with its input.
IDLE_LOCK = """
import os
while data := os.read(0, 100):
    os.write(1, data)
"""

# A process that takes the hold, names the lock process and then hangs in the block.
HOLDS_THEN_HANGS = """
import sys, time
from vbkb.base import processes
processes.WINDOWS = False
processes.IDLE_LOCK_COMMAND = (sys.executable, "-c", sys.argv[1])
with processes.awake_held():
    print(processes._idle_lock.pid, flush=True)
    time.sleep(120)
"""


def _with_idle_lock(monkeypatch, script: str = IDLE_LOCK) -> list:
    """Linux with `script` in place of `systemd-inhibit`; returns the started lock processes."""
    monkeypatch.setattr(processes, "WINDOWS", False)
    monkeypatch.setattr(processes, "IDLE_LOCK_COMMAND", (PY, "-c", script))
    monkeypatch.setattr(processes, "_awake_warned", False)
    monkeypatch.setattr(processes._Tree, "finish", lambda tree: tree._process.kill())
    started: list = []
    popen = processes.subprocess.Popen

    def recorded(*arguments, **more):
        started.append(popen(*arguments, **more))
        return started[-1]

    monkeypatch.setattr(processes.subprocess, "Popen", recorded)
    return started


def _warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


def test_idle_lock_is_the_one_of_the_system():
    """Only `idle`: it needs no rights; `cat` keeps the lock until its input ends."""
    command = processes.IDLE_LOCK_COMMAND
    assert command[0] == "systemd-inhibit"
    assert {"--what=idle", "--mode=block"} <= set(command)
    assert command[-1] == "cat"


def test_linux_only_the_outer_block_holds_one_idle_lock(monkeypatch, caplog):
    started = _with_idle_lock(monkeypatch)
    with processes.awake_held():
        assert processes.awake_depth() == 1
        with processes.awake_held():
            assert processes.awake_depth() == 2
        assert len(started) == 1
        assert started[0].poll() is None, "innen fertig, außen weiter gehalten"
    assert started[0].returncode == 0, "endet von selbst, ohne Abschuss"
    assert processes.awake_depth() == 0
    assert _warnings(caplog) == []


def test_linux_idle_lock_ends_also_on_error(monkeypatch):
    started = _with_idle_lock(monkeypatch)
    with pytest.raises(RuntimeError), processes.awake_held():
        raise RuntimeError("Lauf scheitert")
    assert started[0].poll() is not None
    assert processes.awake_depth() == 0


def test_linux_idle_lock_that_does_not_end_is_killed(monkeypatch):
    stubborn = IDLE_LOCK + "import time; time.sleep(120)"
    started = _with_idle_lock(monkeypatch, stubborn)
    monkeypatch.setattr(processes, "FOLLOW_UP_S", 0.5)
    with processes.awake_held():
        pass
    assert started[0].poll() is not None


def test_linux_idle_lock_ends_when_the_process_is_killed():
    """A hard end runs no `finally`: the input of the lock process closes with the holder."""
    holder = subprocess.Popen(
        [PY, "-c", HOLDS_THEN_HANGS, IDLE_LOCK],
        stdout=subprocess.PIPE,
        cwd=processes.code_folder(),
    )
    try:
        lock_pid = int(holder.stdout.readline())
        assert _alive(lock_pid)
    finally:
        holder.kill()
        holder.wait()
        holder.stdout.close()
    end = time.monotonic() + 20
    while _alive(lock_pid) and time.monotonic() < end:
        time.sleep(0.05)
    assert not _alive(lock_pid)


def test_linux_without_the_program_one_warning_and_the_work_goes_on(monkeypatch, caplog):
    _with_idle_lock(monkeypatch)
    monkeypatch.setattr(processes, "IDLE_LOCK_COMMAND", ("vbkb-no-such-program",))
    done = []
    for number in range(3):
        with processes.awake_held():
            done.append(number)
    assert done == [0, 1, 2]
    (warning,) = _warnings(caplog)
    assert "not kept awake" in warning
    assert processes.awake_depth() == 0


def test_linux_refused_lock_warns_with_the_reason_and_again_after_a_success(monkeypatch, caplog):
    refused = "import sys; sys.exit('Failed to inhibit: Access denied')"
    started = _with_idle_lock(monkeypatch, refused)
    with processes.awake_held():
        assert started[0].poll() is not None
    (warning,) = _warnings(caplog)
    assert "Access denied" in warning

    for script in (IDLE_LOCK, refused):
        monkeypatch.setattr(processes, "IDLE_LOCK_COMMAND", (PY, "-c", script))
        with processes.awake_held():
            pass
    assert len(_warnings(caplog)) == 2


def test_linux_lock_without_answer_is_ended_after_the_deadline(monkeypatch, caplog):
    started = _with_idle_lock(monkeypatch, "import time; time.sleep(120)")
    monkeypatch.setattr(processes, "IDLE_LOCK_ANSWER_S", 0.5)
    monkeypatch.setattr(processes, "FOLLOW_UP_S", 0.5)
    with processes.awake_held():
        assert started[0].poll() is not None
    (warning,) = _warnings(caplog)
    assert "no answer" in warning


def test_waking_is_set_up_on_windows_always_on_linux_with_the_timer(monkeypatch, tmp_path):
    monkeypatch.setattr(processes, "WINDOWS", True)
    assert processes.wake_set_up() is True

    monkeypatch.setattr(processes, "WINDOWS", False)
    monkeypatch.setattr(processes.Path, "home", lambda: tmp_path)
    assert processes.wake_set_up() is False
    units = tmp_path / ".config" / "systemd" / "user"
    units.mkdir(parents=True)
    assert processes.wake_set_up() is False
    (units / "vbkb-wake.timer").write_text("[Timer]\n", encoding="utf-8")
    assert processes.wake_set_up() is True


@pytest.mark.parametrize(
    ("name", "set_up"),
    [
        ("vbkb-wake.timer", True),
        ("vbkb-wake-Accounting.timer", True),
        ("vbkb-wake-Accounting.timer.removed-2030-01-02", False),
        ("vbkb-wake.timer.refused", False),
        ("vbkb-wake-Accounting.service", False),
        ("vbkb-service-Accounting.timer", False),
    ],
)
def test_the_wake_timer_of_any_area_counts_on_linux(monkeypatch, tmp_path, name, set_up):
    """What the setup has put aside does not."""
    monkeypatch.setattr(processes, "WINDOWS", False)
    monkeypatch.setattr(processes.Path, "home", lambda: tmp_path)
    units = tmp_path / ".config" / "systemd" / "user"
    units.mkdir(parents=True)
    (units / name).write_text("[Timer]\n", encoding="utf-8")

    assert processes.wake_set_up() is set_up


def test_continuous_operation_is_held_only_on_windows(monkeypatch):
    monkeypatch.setattr(processes, "WINDOWS", False)
    assert processes.held_in_continuous_operation() is False
    monkeypatch.setattr(processes, "WINDOWS", True)
    assert processes.held_in_continuous_operation() is True


@only_windows
def test_keep_awake_real():
    with processes.awake_held():
        assert processes.awake_depth() == 1
    assert processes.awake_depth() == 0


# --- Run observed ----------------------------------------------------------------------------

# Writes numbered lines, then hangs; with `child` a grandchild hangs too and its number comes first.
LINES_THEN_HANG = """
import subprocess, sys, time
if "child" in sys.argv:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    print("pid", child.pid, flush=True)
for number in range(1, 6):
    print(f"line {number}", flush=True)
time.sleep(120)
"""


def _pid_of(result: "processes.ObservedResult") -> int:
    line = next(line for line in result.output.decode().splitlines() if line.startswith("pid "))
    return int(line.split()[1])


def test_observer_stop_ends_the_tree_fast_and_keeps_the_lines():
    seen: list[str] = []

    def observer(line: str) -> str | None:
        seen.append(line)
        return "enough" if line == "line 3" else None

    begin = time.monotonic()
    result = processes.run_observed(
        [PY, "-c", LINES_THEN_HANG, "child"], deadline_s=30, observer=observer
    )
    assert time.monotonic() - begin < 15
    assert result.stop_reason == "enough"
    assert not result.timed_out
    assert result.return_value is None
    assert seen[-1] == "line 3"
    lines = result.output.decode().splitlines()
    assert lines[:4] == ["pid " + str(_pid_of(result)), "line 1", "line 2", "line 3"]
    assert _end_soon(_pid_of(result))


def test_deadline_ends_the_tree_when_the_observer_never_stops():
    begin = time.monotonic()
    result = processes.run_observed(
        [PY, "-c", LINES_THEN_HANG, "child"], deadline_s=3, observer=lambda line: None
    )
    assert time.monotonic() - begin < 20
    assert result.timed_out
    assert result.stop_reason is None
    assert result.return_value is None
    assert b"line 5" in result.output
    assert _end_soon(_pid_of(result))


def test_normal_end_returns_code_whole_output_and_every_line_was_seen():
    script = "import sys; print('a'); print('b'); sys.stderr.write('oops'); sys.exit(4)"
    seen: list[str] = []
    result = processes.run_observed(
        [PY, "-c", script], deadline_s=30, observer=lambda line: seen.append(line)
    )
    assert result.return_value == 4
    assert not result.timed_out
    assert result.stop_reason is None
    assert seen == ["a", "b"]
    assert result.output.replace(b"\r\n", b"\n") == b"a\nb\n"
    assert result.error_output == b"oops"


def test_input_arrives_and_umlauts_and_dash_stay_intact(tmp_path):
    script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); print()"
    seen: list[str] = []
    text = "Grüße – ñandú"
    result = processes.run_observed(
        [PY, "-c", script],
        deadline_s=30,
        observer=lambda line: seen.append(line),
        input_=text,
        work_dir=tmp_path,
        environment={"VBKB_TEST": "1"},
    )
    assert seen == [text]
    assert result.output.decode("utf-8").strip() == text


def test_error_in_the_observer_still_ends_the_tree_and_is_raised():
    pids: list[int] = []

    def observer(line: str) -> str | None:
        if line.startswith("pid "):
            pids.append(int(line.split()[1]))
        if line == "line 2":
            raise ValueError("observer broke")
        return None

    begin = time.monotonic()
    with pytest.raises(ValueError, match="observer broke"):
        processes.run_observed(
            [PY, "-c", LINES_THEN_HANG, "child"], deadline_s=30, observer=observer
        )
    assert time.monotonic() - begin < 15
    assert _end_soon(pids[0])


def test_missing_program_in_observed_run_is_an_environment_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        processes.run_observed(
            [str(tmp_path / "does-not-exist")], deadline_s=5, observer=lambda line: None
        )


# --- The process ends while a daemon thread still waits for its program -----------------------

PROGRAM_WITH_GRANDCHILD = """
import subprocess, sys, time
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print("pid", grandchild.pid, flush=True)
time.sleep(120)
"""

# `atexit` runs the last registered first: the wait stands before the import, so it comes after the
# end of the trees and gives the thread the time to go on, if it can.
AGENT_THEN_SIGNAL = """
import atexit, os, signal, sys, threading
went_on = threading.Event()
atexit.register(went_on.wait, 1)
from vbkb.base import processes

# A suite started in the background of a script passes on an ignored SIGINT
signal.signal(signal.SIGINT, signal.default_int_handler)
started = threading.Event()

def observer(line):
    print(os.getpid(), line, flush=True)
    started.set()

def agent():
    try:
        program = [sys.executable, "-c", sys.argv[1]]
        processes.run_observed(program, deadline_s=100, observer=observer)
    finally:
        print("went on", flush=True)
        went_on.set()

threading.Thread(target=agent, daemon=True).start()
if not started.wait(40):
    sys.exit("the program did not start")
if sys.argv[2] == "signal":
    signal.raise_signal(signal.SIGINT)
"""


@pytest.mark.parametrize("end", ["signal", "normal"])
def test_end_of_the_process_ends_the_trees_of_its_daemon_threads(end):
    """No `finally` of a daemon thread runs then. The thread does not go on either: what it was
    working on stays open, as after a crash."""
    result = subprocess.run(
        [PY, "-c", AGENT_THEN_SIGNAL, PROGRAM_WITH_GRANDCHILD, end],
        capture_output=True,
        cwd=processes.code_folder(),
        timeout=60,
    )
    lines = result.stdout.decode().splitlines()
    assert len(lines) == 1, (lines, result.stderr)
    assert (b"KeyboardInterrupt" in result.stderr) == (end == "signal")
    assert _end_soon(int(lines[0].split()[-1]))


# One start is held back in `Popen`, as by a work folder on a share that does not answer. Under
# Windows, where the system ends the trees, the branch of the other systems is switched on.
HELD_START = """
import atexit, os, signal, subprocess, sys, threading
went_on = threading.Event()
mode = sys.argv[1]
if mode != "succeeds":  # There nothing else may give the start the time to end its tree.
    atexit.register(went_on.wait, 1)
from vbkb.base import processes

if processes.WINDOWS:
    processes.WINDOWS = False
    processes._trees_lock = threading.RLock()
    os.killpg, signal.SIGKILL = os.kill, signal.SIGTERM
    atexit.register(processes._end_running)

PROGRAM = "import time; print('up', flush=True); time.sleep(120)"
real_popen = subprocess.Popen
starting, go = threading.Event(), threading.Event()

def popen(command, **rest):
    if command[-1] != "held":
        return real_popen(command, **rest)
    starting.set()
    if not go.wait(10):
        print("gave up", flush=True)
    if mode == "fails":
        raise FileNotFoundError(command[0])
    process = real_popen(command, **rest)
    print("late", process.pid, flush=True)
    return process

subprocess.Popen = popen

def agent():
    try:
        # Without output: it would end by itself at the closed pipe.
        program = [sys.executable, "-c", "import time; time.sleep(120)", "held"]
        processes.run_with_deadline(program, deadline_s=100)
    finally:
        print("went on", flush=True)
        went_on.set()

def start_held(line=None):
    threading.Thread(target=agent, daemon=True).start()
    if not starting.wait(10):
        sys.exit("the held start did not begin")

def answer_at_the_end():
    if processes._ending.wait(10):
        go.set()

if mode == "hangs":
    program = [sys.executable, "-c", PROGRAM]
    result = processes.run_observed(program, deadline_s=3, observer=start_held)
    if not starting.is_set():
        sys.exit("the program timed out before the held start began")
    print("timed out", result.timed_out, flush=True)
else:
    if mode == "succeeds":  # A slow computer must not turn this start into one that hangs.
        processes.START_AT_END_S = 20
    threading.Thread(target=answer_at_the_end, daemon=True).start()
    start_held()
"""


def _held_start(mode: str) -> list[str]:
    result = subprocess.run(
        [PY, "-c", HELD_START, mode],
        capture_output=True,
        cwd=processes.code_folder(),
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.decode().splitlines()


def test_hanging_start_holds_up_neither_another_deadline_nor_the_end_of_the_process():
    assert _held_start("hangs") == ["timed out True"]


def test_start_that_succeeds_while_the_process_ends_leaves_no_tree():
    lines = _held_start("succeeds")
    assert [line.split()[0] for line in lines] == ["late"], lines
    assert _end_soon(int(lines[0].split()[1]))


def test_start_that_fails_while_the_process_ends_does_not_let_its_thread_go_on():
    assert _held_start("fails") == []
