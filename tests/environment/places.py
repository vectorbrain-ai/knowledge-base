"""Inject a fault at a named place.

A place is the full name of a function or method, e.g. `vbkb.storage.manifest.write` or
`vbkb.storage.ledger.addon_line_enter`. Because everyone in the core accesses it through the
module (`manifest.write(...)`, never `from … import write`), replacing it on the module takes
effect for every caller.

On the `on`-th call (and with `permanent` on every later one) `action` runs first, then
`error` is raised; without `error` the real function runs afterwards. The default is
`ProcessDies`: the process ends here, nothing after it runs, and no `except Exception`
stops it. Every call is recorded.
"""

import errno
import importlib
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest


class ProcessDies(BaseException):
    """The process ends at this place (crash, power gone, terminated)."""


class TrapReachable(BaseException):
    """A place that the test declared unreachable was reached."""


def disk_full() -> OSError:
    return OSError(errno.ENOSPC, "Auf dem Datenträger ist nicht genügend Speicherplatz.")


@dataclass(frozen=True)
class Call:
    args: tuple[Any, ...]
    kwargs: dict[str, Any]


@dataclass
class Place:
    name: str
    calls: list[Call] = field(default_factory=list)
    triggered: int = 0


def _resolve(name: str) -> tuple[Any, str]:
    """Longest importable module name first, the rest through attributes."""
    parts = name.split(".")
    for end in range(len(parts) - 1, 0, -1):
        module_name = ".".join(parts[:end])
        try:
            target = importlib.import_module(module_name)
        except ModuleNotFoundError as error:
            if error.name == module_name and end > 1:
                continue
            raise
        for part in parts[end:-1]:
            target = getattr(target, part)
        getattr(target, parts[-1])
        return target, parts[-1]
    raise ValueError(f"keine Stelle: {name}")


def _error_build(error: BaseException | type[BaseException]) -> BaseException:
    return error() if isinstance(error, type) else error


def feed(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    *,
    error: BaseException | type[BaseException] | None = ProcessDies,
    action: Callable[[], object] | None = None,
    on: int = 1,
    permanent: bool = False,
) -> Place:
    target, attribute = _resolve(name)
    real = getattr(target, attribute)
    place = Place(name)
    lock = threading.Lock()

    def replace(*args: Any, **kwargs: Any) -> Any:
        with lock:
            place.calls.append(Call(args, kwargs))
            number = len(place.calls)
            match = (error is not None or action is not None) and (
                number == on or (permanent and number > on)
            )
            if match:
                place.triggered += 1
        if match:
            if action is not None:
                action()
            if error is not None:
                raise _error_build(error)
        return real(*args, **kwargs)

    monkeypatch.setattr(target, attribute, replace)
    return place


def with_write(monkeypatch: pytest.MonkeyPatch, name: str) -> Place:
    return feed(monkeypatch, name, error=None)


def trap(monkeypatch: pytest.MonkeyPatch, name: str) -> Place:
    return feed(
        monkeypatch,
        name,
        error=TrapReachable(f"darf nicht erreicht werden: {name}"),
        permanent=True,
    )
