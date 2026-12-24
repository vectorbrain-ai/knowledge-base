"""Tests for `flows.ai_agents`: threads side by side, each on its own dossier.

No fixed waiting times: the agents wait for events, and every wait has a deadline after which the
test fails.
"""

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from vbkb.flows.ai_agents import Pool

DEADLINE_S = 10
CODE_FOLDER = Path(__file__).resolve().parent.parent


@pytest.fixture
def release():
    """Agents that wait for this event end with the test at the latest."""
    event = threading.Event()
    yield event
    event.set()


def _finish(pool, dossier_id, work=lambda: None):
    """Start an agent and wait until its thread is over; `next` has not returned it yet."""
    threads = []

    def noted():
        threads.append(threading.current_thread())
        begun.set()
        return work()

    begun = threading.Event()
    pool.start(dossier_id, noted)
    assert begun.wait(DEADLINE_S)
    threads[0].join(DEADLINE_S)
    assert not threads[0].is_alive()


def _next_is_waiting(pool, monkeypatch):
    """An event that is set as soon as `next` waits.

    `next` still holds the lock then, so whoever acts on the event gets the lock only once
    `next` is registered as waiting."""
    waiting = threading.Event()
    wait = pool._change.wait

    def noted(timeout=None):
        waiting.set()
        return wait(timeout)

    monkeypatch.setattr(pool._change, "wait", noted)
    return waiting


def test_agents_run_at_the_same_time():
    pool = Pool()
    here = {"A": threading.Event(), "B": threading.Event()}

    def meet(own, other):
        here[own].set()
        return here[other].wait(DEADLINE_S)

    pool.start("A", lambda: meet("A", "B"))
    pool.start("B", lambda: meet("B", "A"))
    assert pool.count() == 2
    done = [pool.next(DEADLINE_S), pool.next(DEADLINE_S)]
    assert sorted((one.dossier_id, one.value, one.error) for one in done) == [
        ("A", True, None),
        ("B", True, None),
    ]
    assert pool.count() == 0


def test_a_busy_dossier_is_refused(release):
    pool = Pool()
    pool.start("A", lambda: release.wait(DEADLINE_S))
    assert pool.busy("A") and not pool.busy("B")
    with pytest.raises(ValueError, match="A"):
        pool.start("A", lambda: None)
    assert pool.count() == 1
    release.set()
    assert pool.next(DEADLINE_S).value is True
    assert not pool.busy("A")
    pool.start("A", lambda: "again")
    assert pool.next(DEADLINE_S).value == "again"


def test_a_dossier_stays_busy_until_its_agent_is_returned():
    pool = Pool()
    _finish(pool, "A")
    assert pool.busy("A") and pool.count() == 1
    with pytest.raises(ValueError):
        pool.start("A", lambda: None)
    assert pool.next(0).dossier_id == "A"
    assert not pool.busy("A") and pool.count() == 0


@pytest.mark.parametrize("error", [RuntimeError("broken"), SystemExit(3), KeyboardInterrupt()])
def test_an_error_comes_back_with_its_dossier(error):
    pool = Pool()

    def fail():
        raise error

    pool.start("A", fail)
    done = pool.next(DEADLINE_S)
    assert (done.dossier_id, done.value) == ("A", None)
    assert done.error is error
    assert not pool.busy("A")


def test_a_thread_that_does_not_start_leaves_the_dossier_free(monkeypatch):
    pool = Pool()

    def refuse(_thread):
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", refuse)
        with pytest.raises(RuntimeError):
            pool.start("A", lambda: None)
    assert not pool.busy("A") and pool.count() == 0
    pool.start("A", lambda: "now")
    assert pool.next(DEADLINE_S).value == "now"


def test_next_returns_after_the_deadline(release):
    pool = Pool()
    pool.start("A", lambda: release.wait(DEADLINE_S))
    assert pool.next(0.05) is None
    assert pool.next(-1) is None  # deadline already over
    assert pool.busy("A")
    release.set()
    assert pool.next(DEADLINE_S).dossier_id == "A"


def test_a_finished_agent_ends_the_wait(monkeypatch):
    pool = Pool()
    waiting = _next_is_waiting(pool, monkeypatch)
    pool.start("A", lambda: waiting.wait(DEADLINE_S))
    begin = time.monotonic()
    assert pool.next(DEADLINE_S).value is True
    assert time.monotonic() - begin < DEADLINE_S / 2


def test_wake_ends_the_wait(release, monkeypatch):
    pool = Pool()
    waiting = _next_is_waiting(pool, monkeypatch)

    def wake_and_work():
        assert waiting.wait(DEADLINE_S)
        pool.wake()
        return release.wait(DEADLINE_S)

    pool.start("A", wake_and_work)
    begin = time.monotonic()
    assert pool.next(DEADLINE_S) is None
    assert time.monotonic() - begin < DEADLINE_S / 2
    assert pool.busy("A")


def test_wake_before_next_is_kept_and_counts_once(release):
    pool = Pool()
    pool.start("A", lambda: release.wait(DEADLINE_S))
    pool.wake()
    pool.wake()
    begin = time.monotonic()
    assert pool.next(DEADLINE_S) is None
    assert time.monotonic() - begin < DEADLINE_S / 2
    release.set()
    assert pool.next(DEADLINE_S).dossier_id == "A"


def test_wake_swallows_no_finished_agent():
    pool = Pool()
    _finish(pool, "A")
    _finish(pool, "B")
    pool.wake()
    assert [pool.next(DEADLINE_S).dossier_id for _ in range(2)] == ["A", "B"]
    begin = time.monotonic()
    assert pool.next(DEADLINE_S) is None  # the wake itself is not lost either
    assert time.monotonic() - begin < DEADLINE_S / 2


WORKING_AT_THE_END = """
import threading
from vbkb.flows.ai_agents import Pool

working = threading.Event()

def work():
    working.set()
    threading.Event().wait(60)

pool = Pool()
pool.start("A", work)
assert working.wait(10)
print("end")
"""


def test_the_process_ends_while_an_agent_still_works():
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", WORKING_AT_THE_END],
        cwd=CODE_FOLDER,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=DEADLINE_S,
    )
    assert (result.returncode, result.stdout.strip()) == (0, "end"), result.stderr
