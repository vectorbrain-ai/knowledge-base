"""How the admin interface runs the commands of an add-on: which ones, with which arguments, under
which lock, and what of their log is the answer. `logic.Admin.action` decides whether one runs.

**Answer:** what a command reports in the log of its own add-on, without the lines that only help at
the command line (`log.COMMAND_LINE`).

**Lock:** an action holds the lock of the requests only until it opens a connection (`Turn`):
waiting for a server must not stop anybody.
"""

import functools
import logging
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from vbkb.base import log

# The commands of the add-ons that `Admin.action` may run: `<add-on>-<action>`, only the release is
# called the same everywhere and gets the name of the add-on as its first argument.
CHECK = "check"
READ_POINTER = "read-pointer"
LOOK_UP = "look-up"
RELEASE = "release"
ACTIONS = (CHECK, READ_POINTER, LOOK_UP, RELEASE)
# What Python reports (`sys.audit`) when a connection is opened, whatever library does it.
NETWORK = frozenset({"socket.getaddrinfo", "socket.connect"})
# The switch that creates an existing read pointer anew.
NEW = "--new"


def action_name(addon: str, kind: str) -> str:
    return kind if kind == RELEASE else f"{addon}-{kind}"


def action_kind(addon: str, action: str) -> str | None:
    """Which of `ACTIONS` this command of the add-on is, or none."""
    return next((kind for kind in ACTIONS if action_name(addon, kind) == action), None)


def arguments_fit(kind: str, arguments: Sequence[str]) -> bool:
    if kind == RELEASE:
        return len(arguments) == 2
    return not arguments or (kind == READ_POINTER and list(arguments) == [NEW])


def command_line(kind: str, addon: str, arguments: Sequence[str]) -> list[str]:
    """The arguments as the command expects them. Behind `--` an identifier or a name is never
    taken for a switch, whatever it begins with."""
    return ["--", addon, *arguments] if kind == RELEASE else list(arguments)


class Turn:
    """The lock of the requests for this thread: held until the end of the block, or until the
    thread opens a connection. By then a command has read its config, which sets language and
    search path of the process."""

    _here = threading.local()

    def __init__(self, lock: threading.Lock) -> None:
        self._lock = lock

    def __enter__(self) -> None:
        _listen()
        self._lock.acquire()
        self._here.turn = self

    def __exit__(self, *_: object) -> None:
        self.give_up()

    @classmethod
    def give_up(cls) -> None:
        turn = getattr(cls._here, "turn", None)
        if turn is not None:
            cls._here.turn = None
            turn._lock.release()


@functools.cache
def _listen() -> None:
    """Lets `Turn` hear of connections; only once, Python never lets go of an audit hook."""

    def heard(event: str, _: object) -> None:
        if event in NETWORK:
            Turn.give_up()

    sys.addaudithook(heard)


def run(
    function: Callable[[Sequence[str]], int], config: Path, arguments: Sequence[str]
) -> tuple[int, list[str]]:
    """Runs a command in this process; its return value and what its add-on reports meanwhile, not
    the core below it."""
    with _Collect(function.__module__.rpartition(".")[0]) as lines:
        code = function(["--config", str(config), *arguments])
    return code, lines


class _Collect(logging.Handler):
    """Collects what the modules of `package` log in this thread. Beside it the overview may be
    asking the same add-on, and saving goes on: the loggers of the others stay untouched."""

    def __init__(self, package: str) -> None:
        super().__init__(logging.INFO)
        self.lines: list[str] = []
        self.thread_id = threading.get_ident()
        self.package = logging.getLogger(package)
        self.before = self.package.level

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread == self.thread_id and not getattr(record, log.COMMAND_LINE, False):
            self.lines.append(record.getMessage())

    def __enter__(self) -> list[str]:
        # The lines of the command come at INFO, even where the log is not set up (yet).
        if not self.package.isEnabledFor(logging.INFO):
            self.package.setLevel(logging.INFO)
        self.package.addHandler(self)
        return self.lines

    def __exit__(self, *_: object) -> None:
        self.package.removeHandler(self)
        self.package.setLevel(self.before)
