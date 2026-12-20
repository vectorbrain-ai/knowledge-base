"""Set clock for tests: wall clock and monotonic clock separate, sleeping without waiting.

The clock stands still until it is set (`places`, `before_places`) or sleeps. With
`per_query_params` it advances by that step on every query ("the clock runs during the work").
`insert` replaces the time functions of a module (default: `now`, `monotonic`, `sleep`) for the
duration of the test.
"""

import threading
from datetime import datetime, timedelta
from types import ModuleType

import pytest


class FakeClock:
    def __init__(self, start: datetime, *, per_query_params: timedelta = timedelta(0)) -> None:
        self._wall = start
        self._monotonic = 0.0
        self._step = per_query_params
        self._lock = threading.Lock()
        self.pauses: list[float] = []

    def _further(self, duration: timedelta) -> None:
        self._wall += duration
        self._monotonic += duration.total_seconds()

    def now(self) -> datetime:
        with self._lock:
            value = self._wall
            self._further(self._step)
            return value

    def monotonic(self) -> float:
        with self._lock:
            value = self._monotonic
            self._further(self._step)
            return value

    def sleep(self, seconds: float) -> None:
        with self._lock:
            self.pauses.append(seconds)
            self._further(timedelta(seconds=seconds))

    def before_places(self, duration: timedelta) -> None:
        with self._lock:
            self._further(duration)

    def places(self, time: datetime) -> None:
        """Only the wall clock jumps; the monotonic clock stays."""
        with self._lock:
            self._wall = time

    def insert(
        self,
        monkeypatch: pytest.MonkeyPatch,
        module: ModuleType,
        *,
        now: str | None = "now",
        monotonic: str | None = "monotonic",
        sleep: str | None = "sleep",
    ) -> None:
        """Replaces the named functions of `module`; a missing name is an error."""
        for name, replace in (
            (now, self.now),
            (monotonic, self.monotonic),
            (sleep, self.sleep),
        ):
            if name is not None:
                monkeypatch.setattr(module, name, replace)
