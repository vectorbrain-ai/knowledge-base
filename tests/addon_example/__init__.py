"""Neutral test add-on `example` on top of the core: registers an add-on type, a table, a key, a
daemon, its check and a command at the extension point.

It stands for every later add-on; the core does not know it by name, it is passed to the core
explicitly or loaded from the module directory as `vbkb.addons.example` (a test mounts it there
with `mounted`). What it provides is found under the fixed names `ADDON_TYPES`, `TABLES`,
`SETTINGS`, `daemons`, `check` and `COMMANDS`. Its daemon (`daemon.py`) only writes one line to
its log; its check reports a warning when the limit is high; its command only displays the
arguments it receives.
"""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from vbkb import domain

ADDON = "example"
MODULE = f"{__name__}.daemon"
LINE = "Dienst des Beispielpakets läuft"
KEY = f"{ADDON}.limit"
UP = 10  # from here on the check reports a warning
COMMAND = f"{ADDON}-zeigen"
COMMAND_HELP = "Zeigt die Argumente, die der Befehl des Beispielpakets bekommt."
COMMAND_LINE = "Befehl des Beispielpakets bekommt"
COMMAND_RETURN_VALUE = 3

ADDON_TYPES = (domain.AddonType(name=f"{ADDON}_message", addon=ADDON, fields=("sender",)),)
TABLES = (domain.AddonTable(name=f"{ADDON}_counter", addon=ADDON, columns=("quantity",)),)
SETTINGS = (
    domain.AddonSettings(
        key=KEY,
        type="figure",
        default=3,
        explanation="Eine Grenze des Beispielpakets ohne Bedeutung.",
        smallest=1,
    ),
)


def daemon(work_dir: Path, *, name: str = "example") -> domain.Daemon:
    """The add-on's daemon; its lock lies in the work directory."""
    return domain.Daemon(
        name=name,
        addon=ADDON,
        module=MODULE,
        lock=Path(work_dir) / "running" / f"{name}.lock",
    )


def daemons(work_dir: Path) -> tuple[domain.Daemon, ...]:
    """The add-on's daemons for this work directory (fixed name for the module directory)."""
    return (daemon(work_dir),)


def warning(limit: int) -> domain.CheckFinding:
    return domain.CheckFinding(
        text=f"Die Grenze des Beispielpakets ist hoch: {limit}", severity=domain.Severity.WARNING
    )


def check(round_: Any, secrets: Path | None) -> list[domain.CheckFinding]:
    """The add-on's check (fixed name): a warning from the limit `UP` on, nothing otherwise."""
    limit = round_.value(KEY)
    return [warning(limit)] if limit >= UP else []


def display(arguments: list[str]) -> int:
    """The add-on's command: prints what it receives."""
    print(f"{COMMAND_LINE}: {arguments}")
    return COMMAND_RETURN_VALUE


COMMANDS = {COMMAND: (display, COMMAND_HELP)}


_ITSELF = object()


@contextmanager
def mounted(module: object = _ITSELF, *, name: str = ADDON) -> Iterator[None]:
    """Mounts this module (or another one; `None` blocks the name for Python) for the duration
    as `vbkb.addons.<name>`, as if it were a bundled add-on under `vbkb\\addons\\`."""
    location = f"vbkb.addons.{name}"
    present = location in sys.modules
    beforehand = sys.modules.get(location)
    sys.modules[location] = sys.modules[__name__] if module is _ITSELF else module
    try:
        yield
    finally:
        if present:
            sys.modules[location] = beforehand
        else:
            del sys.modules[location]
