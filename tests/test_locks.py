"""Tests for `base.locks`: long locks without waiting, short ones with a deadline, byte lock."""

import logging
import os
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pytest

from tests.environment.fake_clock import FakeClock
from vbkb.base import clock, locks

CODE_FOLDER = Path(__file__).resolve().parent.parent

HOLDER = """
import os
import sys
from vbkb.base import locks
lock = locks.take(sys.argv[1])
print("held" if lock else "occupied", os.getpid(), flush=True)
sys.stdin.readline()
"""


class Holder:
    """The foreign process; `pid` is the number of the Python that holds the lock."""

    def __init__(self, process: subprocess.Popen, pid: int) -> None:
        self.process = process
        self.pid = pid

    def finish_hard(self) -> None:
        os.kill(self.pid, signal.SIGTERM)
        self.process.wait(timeout=30)


ATTEMPT = """
import sys
from vbkb.base import locks
print("gets" if locks.take(sys.argv[1]) else "occupied", flush=True)
"""

PROBE = """
import sys
from vbkb.base import locks
print("occupied" if locks.occupied(sys.argv[1]) else "free", flush=True)
"""


@contextmanager
def _foreign_holder(path: Path):
    """A second process holds the lock until the block ends."""
    process = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(path)],
        cwd=CODE_FOLDER,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        condition, pid = process.stdout.readline().split()
        assert condition == "held"
        yield Holder(process, int(pid))
    finally:
        if process.poll() is None:
            process.stdin.close()
            process.wait(timeout=30)


def _attempt_in_foreign_process(path: Path, script: str = ATTEMPT) -> str:
    result = subprocess.run(
        [sys.executable, "-c", script, str(path)],
        cwd=CODE_FOLDER,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


# --- long lock -------------------------------------------------------------------------------


def test_first_lock_is_acquired(tmp_path):
    lock = locks.take(tmp_path / "ingest.lock")
    try:
        assert lock is not None
    finally:
        locks.release(lock)


def test_content_names_process_number_and_time(tmp_path, monkeypatch):
    """Content `<process number> <time>`, for diagnosis only."""
    FakeClock(datetime(2026, 1, 5, 10, 0, 0)).insert(monkeypatch, clock)
    path = tmp_path / "ai.lock"
    lock = locks.take(path)
    try:
        assert locks.holder(path) == f"{os.getpid()} 2026-01-05T10:00:00"
    finally:
        locks.release(lock)


def test_second_lock_is_refused(tmp_path):
    """A second process does not get a held long lock, and it does not wait."""
    path = tmp_path / "service.lock"
    lock = locks.take(path)
    try:
        begin = time.monotonic()
        assert _attempt_in_foreign_process(path) == "occupied"
        assert time.monotonic() - begin < 20
        assert locks.take(path) is None, "auch im selben Prozess nicht"
    finally:
        locks.release(lock)


def test_acquirable_again_after_release(tmp_path):
    path = tmp_path / "ingest.lock"
    locks.release(locks.take(path))
    assert _attempt_in_foreign_process(path) == "gets"
    lock = locks.take(path)
    assert lock is not None
    locks.release(lock)


def test_after_the_holder_ends_the_lock_is_free(tmp_path):
    """A second start does nothing; after the first one ends, the lock is free."""
    path = tmp_path / "service.lock"
    with _foreign_holder(path):
        assert locks.take(path) is None
    lock = locks.take(path)
    assert lock is not None
    locks.release(lock)


def test_crash_leaves_no_dangling_lock(tmp_path):
    """The system releases the byte lock at process end, even on a hard kill."""
    path = tmp_path / "ai.lock"
    with _foreign_holder(path) as foreign:
        foreign.finish_hard()
        lock = locks.take(path)
    assert lock is not None
    locks.release(lock)
    assert path.exists(), "die Datei bleibt liegen, sie bedeutet nichts"


def test_leftover_file_is_not_a_lock(tmp_path):
    path = tmp_path / "ingest.lock"
    path.write_text("4711 2020-01-01T00:00:00", encoding="utf-8")
    lock = locks.take(path)
    assert lock is not None
    locks.release(lock)


def test_holder_info_names_pid_despite_the_held_lock(tmp_path):
    path = tmp_path / "service.lock"
    with _foreign_holder(path) as foreign:
        text = locks.holder(path)
        assert text is not None
        assert text.split()[0] == str(foreign.pid)
        clock.time_fact_read(text.split()[1])
    assert locks.holder(tmp_path / "gives_it_not.lock") is None


def test_occupied_says_whether_someone_holds_the_lock(tmp_path):
    path = tmp_path / "ai.lock"
    assert not locks.occupied(path)
    with _foreign_holder(path):
        assert locks.occupied(path)
    assert not locks.occupied(path)


def test_occupied_keeps_own_lock(tmp_path):
    """Probing a lock this process holds reports it and leaves it held (under `lockf` the probe
    released it silently)."""
    path = tmp_path / "ai.lock"
    lock = locks.take(path)
    try:
        assert locks.occupied(path) is True
        handle = os.open(path, os.O_RDWR | getattr(os, "O_BINARY", 0))
        try:
            assert locks._byte_free(handle) is False, "auch an der Liste gehaltener vorbei"
        finally:
            os.close(handle)
        assert _attempt_in_foreign_process(path, PROBE) == "occupied"
        assert _attempt_in_foreign_process(path) == "occupied"
    finally:
        locks.release(lock)


def test_second_handle_in_the_same_process_is_refused(tmp_path):
    """The lock belongs to the open file, not to the process: a second handle does not get it."""
    path = tmp_path / "service.lock"
    path.write_bytes(b"")
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0)
    first = os.open(path, flags)
    second = os.open(path, flags)
    try:
        assert locks._byte_locks(first) is True
        try:
            assert locks._byte_locks(second) is False
        finally:
            locks._byte_release(first)
    finally:
        os.close(second)
        os.close(first)


def test_occupied_does_not_take_the_lock(tmp_path, monkeypatch):
    """`occupied` does not take the lock even briefly - otherwise a concurrent
    `take` by another would think "already running"."""
    path = tmp_path / "ai.lock"
    with _foreign_holder(path):
        pass  # the lock file is there, nobody holds it

    def taken(handle):
        raise AssertionError("belegt hat die Sperre genommen")

    monkeypatch.setattr(locks, "_byte_locks", taken)
    assert not locks.occupied(path)
    monkeypatch.undo()
    with _foreign_holder(path):
        monkeypatch.setattr(locks, "_byte_locks", taken)
        assert locks.occupied(path)


def test_creates_a_missing_directory(tmp_path):
    path = tmp_path / "work_dir" / "running" / "ingest.lock"
    lock = locks.take(path)
    assert lock is not None
    locks.release(lock)
    assert path.parent.is_dir()


def test_release_tolerates_none():
    locks.release(None)


def test_releasing_twice_does_no_harm(tmp_path):
    lock = locks.take(tmp_path / "x.lock")
    locks.release(lock)
    locks.release(lock)


def test_different_files_do_not_lock_each_other(tmp_path):
    """Reading in and deep scan do not lock each other; two deep scans cannot run together."""
    depth = locks.take(tmp_path / "deep_scan.lock")
    ingest = locks.take(tmp_path / "ingest.lock")
    try:
        assert depth is not None and ingest is not None
        assert _attempt_in_foreign_process(tmp_path / "deep_scan.lock") == "occupied"
    finally:
        locks.release(ingest)
        locks.release(depth)


def test_held_releases_also_on_error(tmp_path):
    path = tmp_path / "ingest.lock"
    with pytest.raises(RuntimeError), locks.held(path) as gets:
        assert gets
        raise RuntimeError("Fehler im Block")
    assert not locks.occupied(path)
    assert _attempt_in_foreign_process(path) == "gets"


def test_held_occupied_yields_false(tmp_path):
    """The one who did not get it reports "not obtained" and does not release the foreign lock."""
    path = tmp_path / "ingest.lock"
    with _foreign_holder(path):
        with locks.held(path) as gets:
            assert gets is False
        assert locks.occupied(path)
        assert _attempt_in_foreign_process(path) == "occupied"


def test_long_lock_in_the_same_process_also_not_from_another_thread(tmp_path):
    path = tmp_path / "service.lock"
    lock = locks.take(path)
    result = []
    thread = threading.Thread(target=lambda: result.append(locks.take(path)))
    thread.start()
    thread.join()
    locks.release(lock)
    assert result == [None]


# --- short lock ------------------------------------------------------------------------------


def test_short_lock_when_free_is_taken_at_once(tmp_path, monkeypatch):
    fake_clock = FakeClock(datetime(2026, 1, 5, 10, 0, 0))
    fake_clock.insert(monkeypatch, clock)
    path = tmp_path / ".lock"
    with locks.short(path):
        assert locks.occupied(path)
    assert fake_clock.pauses == []
    assert not locks.occupied(path)


def test_short_lock_without_report_warns_in_the_log(tmp_path, monkeypatch, caplog):
    """Short means: wait at most the deadline; then loudly into the log and up as an error, never
    write on without the lock (the step counts as environment)."""
    fake_clock = FakeClock(datetime(2026, 1, 5, 10, 0, 0))
    fake_clock.insert(monkeypatch, clock)
    path = tmp_path / ".lock"
    written = []
    with _foreign_holder(path) as foreign, caplog.at_level(logging.WARNING):
        with pytest.raises(locks.Occupied), locks.short(path):
            written.append("ohne Sperre")
        assert written == []
        assert issubclass(locks.Occupied, OSError)
        assert sum(fake_clock.pauses) == pytest.approx(locks.SHORT_DEADLINE_S, abs=0.5)
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert str(path) in warnings[0].getMessage()
        assert f"held by {foreign.pid} " in warnings[0].getMessage()


def test_lock_waits_for_the_other_process(tmp_path):
    """A writer briefly waits for the lock of another process and writes afterwards."""
    path = tmp_path / ".lock"
    with _foreign_holder(path) as foreign:
        threading.Timer(1.0, foreign.process.stdin.close).start()
        begin = time.monotonic()
        with locks.short(path):
            waited = time.monotonic() - begin
    assert 0.5 < waited < locks.SHORT_DEADLINE_S


def test_short_lock_is_reentrant_in_the_same_thread(tmp_path, monkeypatch):
    """Taken again in the same flow, without waiting; others do not get in."""
    fake_clock = FakeClock(datetime(2026, 1, 5, 10, 0, 0))
    fake_clock.insert(monkeypatch, clock)
    path = tmp_path / ".lock"
    with locks.short(path):
        with locks.short(path):
            assert fake_clock.pauses == []
        assert locks.occupied(path), "die innere gibt nicht frei"
        assert _attempt_in_foreign_process(path) == "occupied"
        foreign = []

        def other_thread():
            try:
                with locks.short(path, deadline_s=0.3):
                    foreign.append("into")
            except locks.Occupied:
                foreign.append("occupied")

        thread = threading.Thread(target=other_thread)
        thread.start()
        thread.join()
        assert foreign == ["occupied"]
    assert not locks.occupied(path)


def test_short_lock_also_releases_on_error(tmp_path):
    path = tmp_path / ".lock"
    with pytest.raises(KeyError), locks.short(path):
        raise KeyError("x")
    assert not locks.occupied(path)
