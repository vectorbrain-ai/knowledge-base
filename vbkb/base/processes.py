"""Start foreign programs — with a deadline over the whole process tree or detached — and keep
the computer awake.

A run with deadline puts the program with all children and grandchildren into a process tree
(under Windows a job object, otherwise a session of its own). When the program ends or the
deadline runs out, the whole tree ends; so no grandchild keeps the output open, and the caller
never waits forever. If this process ends while a daemon thread still waits for its program, that
tree ends too: Windows closes the job object, elsewhere `_end_running` does it at exit (not after a
signal that ends Python at once, such as SIGTERM or SIGKILL, and not for a program whose start still
hangs then). A timeout is no `OSError`: it counts as an attempt, whereas a missing program
(`FileNotFoundError`) counts as environment.
`machine_registry` reads a value of the Windows registry for programs that keep their settings
there (none elsewhere).

Keeping awake (`awake_held`): Windows notes it for the running thread, Linux by a lock process
(`systemd-inhibit`) that ends with this one, however this one ends. `wake_set_up` tells whether
something wakes the machine again, `held_in_continuous_operation` whether it is to stay awake in
the pauses of continuous operation too.
"""

import atexit
import contextlib
import ctypes
import importlib
import logging
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from vbkb.base import variables

_log = logging.getLogger(__name__)

PathLike = str | os.PathLike[str]

WINDOWS = os.name == "nt"
# The defaults of the foreign programs for every system: the config reference of each system is
# generated from here on every system; the own system takes its row.
DEFAULTS_BY_SYSTEM: Mapping[str, Mapping[str, str]] = {
    "windows": {"tar": "%SYSTEMROOT%\\System32\\tar.exe", "soffice": ""},
    "linux": {"tar": "bsdtar", "soffice": "soffice"},
}
SYSTEM = "windows" if WINDOWS else "linux"
DEFAULT_TAR: str = DEFAULTS_BY_SYSTEM[SYSTEM]["tar"]
DEFAULT_SOFFICE: str = DEFAULTS_BY_SYSTEM[SYSTEM]["soffice"]
IT_CONTINUOUS = 0x80000000
# The registry exists only under Windows; loaded by its fixed name, as `base.locks` does.
_winreg = importlib.import_module("winreg") if WINDOWS else None
IT_SYSTEM_REQUIRED = 0x00000001
# For this long after the end of the tree the rest of the output is still waited for.
FOLLOW_UP_S = 5.0
# For this long the end of the process waits for starts that are under way. An ordinary one takes
# milliseconds; one that hangs is left behind.
START_AT_END_S = 2.0
# Linux: keeps the machine from going idle as long as `cat` runs, and that is as long as its input
# is open. `idle` needs no rights, unlike `sleep`.
IDLE_LOCK_COMMAND: Sequence[str] = (
    "systemd-inhibit",
    "--what=idle",
    "--mode=block",
    "--who=vbkb",
    "--why=vbkb is working",
    "cat",
)
# For this long the answer that the lock is taken is waited for.
IDLE_LOCK_ANSWER_S = 10.0
WAKE_TIMERS = "vbkb-wake*.timer"

_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_NO_WINDOW = 0x08000000
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_PROCESS_TERMINATE = 0x0001
_PROCESS_SET_QUOTA = 0x0100


class Timeout(Exception):
    """The program was not finished after its deadline; the whole tree was ended."""

    def __init__(self, command: Sequence[str], deadline_s: float) -> None:
        super().__init__(f"Deadline of {deadline_s:g} s exceeded: {command[0]}")
        self.command = list(command)
        self.deadline_s = deadline_s


@dataclass(frozen=True)
class Result:
    return_value: int
    output: bytes
    error_output: bytes


# --- Run with deadline -----------------------------------------------------------------------


def run_with_deadline(
    command: Sequence[PathLike],
    *,
    deadline_s: float,
    input_: bytes | str | None = None,
    work_dir: PathLike | None = None,
    environment: Mapping[str, str | None] | None = None,
) -> Result:
    """Starts the program, feeds `input` (text as UTF-8) into it and returns return value and
    outputs. After `deadline_s` the whole tree ends with `Timeout`; if the program ends earlier,
    whatever it still left running ends with it.

    `environment` only changes the environment of the program; `None` as a value leaves the
    inherited one.
    """
    command_text = [os.fspath(part) for part in command]
    data = input_.encode("utf-8") if isinstance(input_, str) else input_
    process, tree = _start_tree(command_text, data, work_dir, environment)
    output: list[bytes] = []
    error_output: list[bytes] = []
    try:
        threads = [
            threading.Thread(target=_read, args=(process.stdout, output), daemon=True),
            threading.Thread(target=_read, args=(process.stderr, error_output), daemon=True),
        ]
        if data is not None:
            threads.append(threading.Thread(target=_write, args=(process.stdin, data), daemon=True))
        for thread in threads:
            thread.start()
        try:
            return_value: int | None = process.wait(timeout=deadline_s)
        except subprocess.TimeoutExpired:
            return_value = None
        tree.finish()
        process.wait()
        for thread in threads:
            thread.join(FOLLOW_UP_S)
    finally:
        tree.close()
    if return_value is None:
        raise Timeout(command_text, deadline_s)
    return Result(return_value, b"".join(output), b"".join(error_output))


@dataclass(frozen=True)
class ObservedResult:
    """Result of `run_observed`. `return_value` is `None` if the tree was ended from outside
    (deadline or observer)."""

    return_value: int | None
    timed_out: bool
    stop_reason: str | None
    output: bytes
    error_output: bytes


def run_observed(
    command: Sequence[PathLike],
    *,
    deadline_s: float,
    observer: Callable[[str], str | None],
    input_: bytes | str | None = None,
    work_dir: PathLike | None = None,
    environment: Mapping[str, str | None] | None = None,
) -> ObservedResult:
    """Like `run_with_deadline`, but hands stdout line by line (UTF-8, without line end) to
    `observer` (called in the calling thread) while the program runs. `None` from the observer
    means go on; a text is the reason to stop: the whole tree ends at once and the reason is in
    the result. A deadline does not raise but is told by `timed_out`. If the observer raises, the
    tree ends and the error goes on. A missing program raises `FileNotFoundError`.
    """
    command_text = [os.fspath(part) for part in command]
    data = input_.encode("utf-8") if isinstance(input_, str) else input_
    process, tree = _start_tree(command_text, data, work_dir, environment)
    output: list[bytes] = []
    error_output: list[bytes] = []
    lines: queue.Queue[bytes | None] = queue.Queue()
    stop_reason: str | None = None
    timed_out = False
    try:
        threads = [
            threading.Thread(target=_read_lines, args=(process.stdout, output, lines), daemon=True),
            threading.Thread(target=_read, args=(process.stderr, error_output), daemon=True),
        ]
        if data is not None:
            threads.append(threading.Thread(target=_write, args=(process.stdin, data), daemon=True))
        for thread in threads:
            thread.start()
        end = time.monotonic() + deadline_s
        program_ended = False
        while True:
            if not program_ended and process.poll() is not None:
                # What the program left running ends with it; the rest of the output is still read.
                program_ended = True
                tree.finish()
                end = min(end, time.monotonic() + FOLLOW_UP_S)
            remaining = end - time.monotonic()
            if remaining <= 0:
                timed_out = not program_ended
                break
            try:
                raw = lines.get(timeout=min(remaining, 0.05))
            except queue.Empty:
                continue
            if raw is None:
                break
            stop_reason = observer(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
            if stop_reason is not None:
                break
        tree.finish()
        process.wait()
        for thread in threads:
            thread.join(FOLLOW_UP_S)
    finally:
        # Also if the observer raised: no orphan stays behind.
        tree.close()
    ended_outside = timed_out or stop_reason is not None
    return ObservedResult(
        None if ended_outside else process.returncode,
        timed_out,
        stop_reason,
        b"".join(output),
        b"".join(error_output),
    )


def _read_lines(stream: IO[bytes], target: list[bytes], lines: "queue.Queue[bytes | None]") -> None:
    with stream:
        for raw in stream:
            target.append(raw)
            lines.put(raw)
    lines.put(None)


def _read(stream: IO[bytes], target: list[bytes]) -> None:
    with stream:
        target.append(stream.read())


def _write(stream: IO[bytes], data: bytes) -> None:
    # If the program does not read everything, the pipe breaks; the return value tells the result.
    with contextlib.suppress(OSError):
        with stream:
            stream.write(data)


def _environment(changes: Mapping[str, str | None] | None) -> dict[str, str] | None:
    if changes is None:
        return None
    environment = dict(os.environ)
    environment.update({name: value for name, value in changes.items() if value is not None})
    return environment


def _start_type(*, detached: bool) -> dict:
    if WINDOWS:
        flags = _CREATE_NO_WINDOW | (_CREATE_NEW_PROCESS_GROUP if detached else 0)
        return {"creationflags": flags}
    return {"start_new_session": True}


def _start_tree(
    command: list[str],
    data: bytes | None,
    work_dir: PathLike | None,
    environment: Mapping[str, str | None] | None,
) -> "tuple[subprocess.Popen, _Tree]":
    """Starts the program and notes its tree in `_running` until `_Tree.close`.

    `_trees_lock` is free while the program starts: a start can hang (work folder on a share that
    does not answer) and must not keep others from ending their trees. If the process ends
    meanwhile, the tree ends right after its start (if that comes in time, see `_end_running`),
    and the thread stops at the lock.
    """
    start = object()
    with _trees_lock:
        _starting.add(start)
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL if data is None else subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=work_dir,
            env=_environment(environment),
            **_start_type(detached=False),
        )
        tree = _Tree(process)
        if not WINDOWS:
            # First noted, then asked: `_end_running` does it the other way round, so one of the
            # two always ends the tree.
            _running.add(tree)
            if _ending.is_set():
                tree.kill_group()
    finally:
        _starting.discard(start)
        with _trees_lock:
            pass  # Also after a failed start no thread goes on once the process ends.
    return process, tree


class _Tree:
    """The program with all descendants: job object (Windows) or process group."""

    def __init__(self, process: subprocess.Popen) -> None:
        self._process = process
        self._job: int | None = None
        if not WINDOWS:
            return
        finished = False
        try:
            self._job = _job_create()
            _job_assign(self._job, process)
            finished = True
        finally:
            if not finished:
                process.kill()
                self.close()

    def finish(self) -> None:
        if WINDOWS:
            if self._job is not None and not _k32.TerminateJobObject(self._job, 1):
                raise ctypes.WinError(ctypes.get_last_error())
            return
        with _trees_lock:
            self.kill_group()

    def kill_group(self) -> None:
        """Not under Windows; without the lock, which `_end_running` keeps."""
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self._process.pid, signal.SIGKILL)

    def close(self) -> None:
        if not WINDOWS:
            with _trees_lock:
                self.finish()
                _running.discard(self)
            return
        job, self._job = self._job, None
        if job is not None:
            _k32.CloseHandle(job)


# The trees that still run, not under Windows: there the system ends them with this process.
_running: set[_Tree] = set()
# The starts under way, one entry each; `_ending` is set as soon as the process ends.
_starting: set[object] = set()
_ending = threading.Event()
_trees_lock = contextlib.nullcontext() if WINDOWS else threading.RLock()


def _end_running() -> None:
    """At the end of the process: ends the trees whose daemon threads no longer get to their
    `finally`.

    The lock is never released: a daemon thread that sees its program end, or wants to start the
    next one, stops at it. So it records no result, and its attempt stays open as after a crash.

    A start under way ends its tree itself; it gets `START_AT_END_S` for that. What remains: if a
    start hangs for longer, its program is not known yet and runs on by itself, should the start
    still succeed after the end of this process.
    """
    _trees_lock.acquire()
    _ending.set()
    for tree in list(_running):
        tree.finish()
    end = time.monotonic() + START_AT_END_S
    while _starting and time.monotonic() < end:
        time.sleep(0.01)


if not WINDOWS:
    atexit.register(_end_running)


class _ReasonLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _EaCounter(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_uint64)
        for name in (
            "ReadOperationCount",
            "WriteOperationCount",
            "OtherOperationCount",
            "ReadTransferCount",
            "WriteTransferCount",
            "OtherTransferCount",
        )
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _ReasonLimits),
        ("IoInfo", _EaCounter),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _kernel32():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, dword, bool_ = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int
    for name, arguments, return_value in (
        ("CreateJobObjectW", [handle, ctypes.c_wchar_p], handle),
        ("SetInformationJobObject", [handle, ctypes.c_int, handle, dword], bool_),
        ("OpenProcess", [dword, bool_, dword], handle),
        ("AssignProcessToJobObject", [handle, handle], bool_),
        ("TerminateJobObject", [handle, ctypes.c_uint], bool_),
        ("CloseHandle", [handle], bool_),
        ("SetThreadExecutionState", [dword], dword),
    ):
        function = getattr(k32, name)
        function.argtypes = arguments
        function.restype = return_value
    return k32


_k32 = _kernel32() if WINDOWS else None


def _job_create() -> int:
    job = _k32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = _ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not _k32.SetInformationJobObject(
        job,
        _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
        ctypes.addressof(limits),
        ctypes.sizeof(limits),
    ):
        error = ctypes.WinError(ctypes.get_last_error())
        _k32.CloseHandle(job)
        raise error
    return job


def _job_assign(job: int, process: subprocess.Popen) -> None:
    handle = _k32.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, process.pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # An already ended program can no longer be assigned; then there is nothing to do.
        if not _k32.AssignProcessToJobObject(job, handle) and process.poll() is None:
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        _k32.CloseHandle(handle)


# --- Locate programs ------------------------------------------------------------------------


def configured(value: str | None) -> bool:
    """Whether a program is configured; empty or missing means "not configured"."""
    return bool(value and value.strip())


def program_find(value: str | None) -> str | None:
    """The path to the program or `None`. A name without folder is searched in the search path; a
    path (also with `%VAR%`) must exist as a file. The same rule applies in the check and
    in the run."""
    if not configured(value):
        return None
    text = variables.expand(value.strip())
    if os.path.dirname(text) or os.path.splitdrive(text)[0]:
        return text if os.path.isfile(text) else None
    return shutil.which(text)


def machine_registry(key: str, value: str) -> str | None:
    """The value `value` under `HKEY_LOCAL_MACHINE\\<key>` as text; none if it is missing or the
    system has no registry."""
    if _winreg is None:
        return None
    try:
        with _winreg.OpenKey(_winreg.HKEY_LOCAL_MACHINE, key) as opened:
            found, _ = _winreg.QueryValueEx(opened, value)
    except OSError:
        return None
    return None if found is None else str(found)


# --- Start detached --------------------------------------------------------------------------


def code_folder() -> Path:
    """The folder in which the own code lies (working directory of detached processes)."""
    return Path(__file__).resolve().parents[2]


def start_command(module: str, *, extra_addon: Sequence[str] = ()) -> list[str]:
    """Command that starts `module` in a fresh process: via `uv` with the extra packages if this
    process ran via `uv`, otherwise with the running Python."""
    uv = os.environ.get("UV")
    python = ["-X", "utf8", "-m", module]
    if not uv:
        return [sys.executable, *python]
    command = [uv, "run", "--quiet", "--no-dev", "--project", str(code_folder())]
    for addon in extra_addon:
        command += ["--extra", addon]
    return [*command, "python", *python]


_started: list[subprocess.Popen] = []


def detached(
    command: Sequence[PathLike],
    *,
    work_dir: PathLike,
    environment: Mapping[str, str | None] | None = None,
) -> int:
    """Starts the program without window and without waiting; returns the process number.

    Input and output go nowhere; where the program logs is told to it by `environment`.
    """
    _started[:] = [process for process in _started if process.poll() is None]
    process = subprocess.Popen(
        [os.fspath(part) for part in command],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=work_dir,
        env=_environment(environment),
        **_start_type(detached=True),
    )
    _started.append(process)
    return process.pid


# --- Keep awake ------------------------------------------------------------------------------

_awake_lock = threading.Lock()
_awake_depth = 0
_idle_lock: subprocess.Popen | None = None
_awake_warned = False


@contextlib.contextmanager
def awake_held() -> Iterator[None]:
    """Keeps the computer awake as long as the block runs; nested, only the outer one takes and
    releases, also after an error. A hold that cannot be taken is a warning (one until it works
    again) and the block runs without; one that cannot be released is a warning too."""
    global _awake_depth
    with _awake_lock:
        if _awake_depth == 0:
            _awake_take()
        _awake_depth += 1
    try:
        yield
    finally:
        with _awake_lock:
            _awake_depth -= 1
            if _awake_depth == 0:
                _awake_release()


def wake_set_up() -> bool:
    """Whether something wakes the computer at the planned times: under Windows always (the setup
    creates the task), under Linux if a unit `vbkb-wake.timer` or `vbkb-wake-NAME.timer` (of an
    area) is in the usual folder of the user, `~/.config/systemd/user`."""
    if WINDOWS:
        return True
    # The program does not know its area, so the timer of one area counts for all: an area in energy
    # saving mode without a timer of its own is taken for woken when another one has a timer.
    units = Path.home() / ".config" / "systemd" / "user"
    return any(unit.is_file() for unit in units.glob(WAKE_TIMERS))


def held_in_continuous_operation() -> bool:
    """Whether the computer is kept awake in the pauses of continuous operation too (only under
    Windows). Under Linux it is held only for the work; when it sleeps is up to its settings."""
    return WINDOWS


def awake_depth() -> int:
    """How many blocks currently keep the computer awake."""
    return _awake_depth


def _execution_condition(flags: int) -> None:
    if not _k32.SetThreadExecutionState(flags):
        raise ctypes.WinError(ctypes.get_last_error())


def _awake_take() -> None:
    global _idle_lock, _awake_warned
    try:
        if WINDOWS:
            _execution_condition(IT_CONTINUOUS | IT_SYSTEM_REQUIRED)
        else:
            _idle_lock = _idle_lock_take()
    except OSError as error:
        if not _awake_warned:
            _log.warning("The machine is not kept awake (%s); the work goes on.", error)
        _awake_warned = True
    else:
        _awake_warned = False


def _awake_release() -> None:
    global _idle_lock
    try:
        if WINDOWS:
            _execution_condition(IT_CONTINUOUS)
            return
        process, _idle_lock = _idle_lock, None
        if process is not None:
            _idle_lock_end(process)
    except OSError as error:
        _log.warning("The awake hold is not released (%s).", error)


def _idle_lock_take() -> subprocess.Popen:
    """Starts the lock process and waits until the lock is taken; `OSError` if it is not.

    The program (`cat`) starts only once the lock is taken, so its echo of one line is the proof.
    Its input is a pipe whose other end only this process has: if this process ends, even by
    SIGKILL, the system closes the pipe, `cat` ends and the lock with it. A session of its own
    keeps a Ctrl+C in the terminal away from it, so the lock lasts to the end of the block."""
    process = subprocess.Popen(
        IDLE_LOCK_COMMAND,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        **_start_type(detached=False),
    )
    answer: list[bytes] = []
    taken = False
    try:
        reader = threading.Thread(target=lambda: answer.append(process.stdout.read(1)), daemon=True)
        reader.start()
        with contextlib.suppress(OSError):  # already ended: the missing answer tells
            process.stdin.write(b"\n")
        reader.join(IDLE_LOCK_ANSWER_S)
        if not answer:
            raise OSError(f"{IDLE_LOCK_COMMAND[0]}: no answer after {IDLE_LOCK_ANSWER_S:g} s")
        if not answer[0]:
            reason = process.stderr.read(2000).decode("utf-8", "replace").strip()
            raise OSError(f"{IDLE_LOCK_COMMAND[0]}: {reason or 'ended without a reason'}")
        taken = True
    finally:
        if not taken:
            _idle_lock_end(process)
    return process


def _idle_lock_end(process: subprocess.Popen) -> None:
    """Ends the lock process by closing its input; if it does not end, its whole group is
    killed."""
    process.stdin.close()
    try:
        process.wait(FOLLOW_UP_S)
    except subprocess.TimeoutExpired:
        _Tree(process).finish()
        process.wait()
    process.stdout.close()
    process.stderr.close()
