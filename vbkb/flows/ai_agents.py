"""Agents: threads side by side, each on its own dossier, never two on the same.

This module knows neither the AI nor the round; it only runs the given work. A dossier is busy
from `start` until `next` has returned its agent, even if the thread is over before that. So
whoever starts the next agent has always seen the result of the previous one.

Every exception of the work comes back in `Done.error`, `BaseException` too; it ends neither the
process nor the wait for the other agents. The threads are daemon threads: if the process ends, it
does not wait for them (that is why there is no `ThreadPoolExecutor` here).
"""

import dataclasses
import threading
from collections import deque
from collections.abc import Callable
from typing import Generic, TypeVar

_T = TypeVar("_T")


@dataclasses.dataclass(frozen=True, kw_only=True)
class Done(Generic[_T]):
    """A finished agent: the value of its work or the exception that ended it."""

    dossier_id: str
    value: _T | None = None
    error: BaseException | None = None


class Pool(Generic[_T]):
    """Threads, each working on one dossier. Used by one thread only (the main thread).

    Only `wake` may be called from every thread.
    """

    def __init__(self) -> None:
        self._busy: set[str] = set()  # only the main thread reads and changes it
        self._change = threading.Condition()  # guards the two below
        self._finished: deque[Done[_T]] = deque()
        self._woken = False

    def start(self, dossier_id: str, work: Callable[[], _T]) -> None:
        """Run `work` in a thread of its own; `ValueError` if the dossier is busy."""
        if dossier_id in self._busy:
            raise ValueError(f"an agent is already working on dossier {dossier_id}")
        thread = threading.Thread(
            target=self._run, args=(dossier_id, work), name=f"agent {dossier_id}", daemon=True
        )
        self._busy.add(dossier_id)
        try:
            thread.start()
        except Exception:  # no thread, so nothing would ever free the dossier
            self._busy.discard(dossier_id)
            raise

    def busy(self, dossier_id: str) -> bool:
        """Has the dossier an agent that `next` has not returned yet?"""
        return dossier_id in self._busy

    def count(self) -> int:
        """Number of agents that `next` has not returned yet."""
        return len(self._busy)

    def next(self, timeout_s: float) -> Done[_T] | None:
        """The agent that finished first; `None` after the deadline or a `wake`.

        A finished agent goes before a `wake`; the `wake` then ends the following call.
        """
        with self._change:
            self._change.wait_for(lambda: self._finished or self._woken, timeout_s)
            if not self._finished:
                self._woken = False
                return None
            done = self._finished.popleft()
        self._busy.discard(done.dossier_id)
        return done

    def wake(self) -> None:
        """End the wait in `next` at once, from every thread.

        If nobody is waiting, it ends the next wait; several calls until then count as one.
        """
        with self._change:
            self._woken = True
            self._change.notify_all()

    def _run(self, dossier_id: str, work: Callable[[], _T]) -> None:
        done = _outcome(dossier_id, work)
        with self._change:
            self._finished.append(done)
            self._change.notify_all()


def _outcome(dossier_id: str, work: Callable[[], _T]) -> Done[_T]:
    try:
        return Done(dossier_id=dossier_id, value=work())
    except BaseException as error:  # SystemExit too: otherwise the dossier would stay busy forever
        return Done(dossier_id=dossier_id, error=error)
