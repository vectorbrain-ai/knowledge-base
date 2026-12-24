"""Neutral test quota calculator `example` on top of the core: stands for every quota calculator.

It always allows a session, or refuses as specified (optionally until a time), notes every
`record` in a list, supplies a fixed display, brings one command and, when checked, reports
nothing or one message as specified. `record` can be made to raise. The core does not know it
by name: it is passed in, or a test mounts it as `vbkb.addons.quota_example`.
"""

import sys
import types
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from vbkb import domain
from vbkb.config import module_directory

NAME = "example"
PACKAGE = "quota_example"
MODULE = f"vbkb.addons.{PACKAGE}"
DISPLAY = "Example calculator: ready"
REASON_NO = "Example calculator says no"
COMMAND = "example-quota"
NOTICE_TEXT = "Example calculator: quota runs low"
KEY = f"{PACKAGE}.share"

SETTINGS = (
    domain.AddonSettings(
        key=KEY,
        type="figure",
        default=50,
        explanation="Number without meaning, at which limits are checked.",
        smallest=0,
        largest=100,
    ),
)

# What `record` of `CALCULATOR` noted: one triple (job, answer, begin) per session.
RECORDED: list[tuple[domain.AiJob, domain.AiAnswer, datetime]] = []


def _show(arguments: list[str]) -> int:
    return 0


def calculator(
    *,
    no: bool = False,
    until: datetime | None = None,
    reason: str = REASON_NO,
    recorded: list | None = None,
    record_raises: Exception | None = None,
    notice: domain.Severity | None = None,
    command: str = COMMAND,
    release: Callable[[Any, domain.AiCategory, int, str | None], domain.AiRelease] | None = None,
    agents: int | Callable[[Any], int] | None = None,
) -> domain.QuotaCalculator:
    """The calculator as specified: `no` (optionally `until`) for a refusal; `recorded` is the
    list `record` appends to (default `RECORDED`); `record_raises` makes `record` raise it;
    `notice`: `check` reports exactly one message of this severity, otherwise none; `command`:
    the name of its one command; `release`: a test's own `may_launch` (settings, category,
    size, task_type) that decides instead of `no`; `agents`: how many sessions may run side by
    side, a number or a function of the settings (default: names none)."""
    into = RECORDED if recorded is None else recorded

    def may_launch(
        settings, category: domain.AiCategory, size: int, task_type: str | None
    ) -> domain.AiRelease:
        if release is not None:
            return release(settings, category, size, task_type)
        if no:
            return domain.AiRelease(allowed=False, until=until, reason=reason)
        return domain.AiRelease(allowed=True)

    def record(settings, job: domain.AiJob, answer: domain.AiAnswer, begin: datetime) -> None:
        if record_raises is not None:
            raise record_raises
        into.append((job, answer, begin))

    def display(settings) -> str:
        return DISPLAY

    def check(settings) -> list[domain.CheckFinding]:
        if notice is None:
            return []
        return [domain.CheckFinding(text=NOTICE_TEXT, severity=notice)]

    return domain.QuotaCalculator(
        name=NAME,
        agents=(lambda settings: agents) if isinstance(agents, int) else agents,
        may_launch=may_launch,
        record=record,
        display=display,
        check=check,
        settings=SETTINGS,
        commands=(
            module_directory.AddonCommand(
                name=command, addon=PACKAGE, function=_show, help="Shows the example quota."
            ),
        ),
    )


CALCULATOR = calculator()


def as_module(calculator_: domain.QuotaCalculator) -> types.ModuleType:
    """A module offering `calculator_` as `CALCULATOR`, to be mounted (`mounted`, or
    `monkeypatch.setitem(sys.modules, MODULE, …)`) instead of this module."""
    module = types.ModuleType(MODULE)
    module.CALCULATOR = calculator_
    return module


_ITSELF = object()


@contextmanager
def mounted(module: object = _ITSELF) -> Iterator[None]:
    """Mounts this module (or another one; `None` blocks the name for Python) for the duration
    as `vbkb.addons.quota_example`, as if it were a bundled calculator under `vbkb\\addons\\`."""
    present = MODULE in sys.modules
    beforehand = sys.modules.get(MODULE)
    sys.modules[MODULE] = sys.modules[__name__] if module is _ITSELF else module
    try:
        yield
    finally:
        if present:
            sys.modules[MODULE] = beforehand
        else:
            del sys.modules[MODULE]
