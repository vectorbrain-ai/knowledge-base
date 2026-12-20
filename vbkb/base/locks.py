"""Locks via file locks of the operating system: long ones without waiting, short ones with
a deadline.

Under Windows one byte far behind the content of the lock file is locked, otherwise the whole
file with `flock`; both belong to the open file, not to the process, and the operating system
releases them at process end, even after a crash. Only a held lock counts: a leftover file means
nothing and is not cleaned up. The content `<process number> <time>` serves diagnosis only
("already running (…)").

Long: whoever does not get the lock does not wait (`take`, `held`). Short (`short`): waits at
most the deadline, is re-enterable in the same thread and afterwards reports loudly `Occupied` —
nothing is ever written without the lock.
"""

import contextlib
import errno
import importlib
import logging
import os
import threading
from collections.abc import Iterator
from pathlib import Path

from vbkb.base import clock, files

PathLike = str | os.PathLike[str]

SHORT_DEADLINE_S = 10.0
SHORT_PAUSE_S = 0.1
# Windows only: the locked byte lies far behind the diagnostic text, so that others can read it.
LOCK_PLACE = 2**30

_WINDOWS = os.name == "nt"
_msvcrt = importlib.import_module("msvcrt") if _WINDOWS else None
_fcntl = None if _WINDOWS else importlib.import_module("fcntl")
_OCCUPIED_ERROR = {
    errno.EACCES,
    errno.EAGAIN,
    errno.EWOULDBLOCK,
    errno.EDEADLK,
    getattr(errno, "EDEADLOCK", -1),
}

_log = logging.getLogger(__name__)
_registry = threading.Lock()
_held: dict[str, "Lock"] = {}


class Occupied(OSError):
    """A short lock could not be obtained after its deadline."""


class Lock:
    """A held lock; `release` gives it back."""

    def __init__(self, path: Path, handle: int) -> None:
        self.path = path
        self._handle: int | None = handle
        self.thread: int | None = None
        self.depth = 1

    def _close(self) -> None:
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            _byte_release(handle)
        finally:
            os.close(handle)


# --- long lock -------------------------------------------------------------------------------


def take(path: PathLike) -> Lock | None:
    """Takes the lock without waiting; `None` if somebody holds it (this process too).

    If the folder of the lock file is missing, it is created.
    """
    key = _key(path)
    with _registry:
        if key in _held:
            return None
        lock = _attempt(Path(path))
        if lock is not None:
            _held[key] = lock
        return lock


def release(lock: Lock | None) -> None:
    """Releases a held lock; `None` (not obtained) and releasing twice are silent."""
    if lock is None:
        return
    with _registry:
        key = _key(lock.path)
        if _held.get(key) is lock:
            del _held[key]
        lock._close()


@contextlib.contextmanager
def held(path: PathLike) -> Iterator[bool]:
    """Long lock as a block: yields whether it was obtained and releases it at the end."""
    lock = take(path)
    try:
        yield lock is not None
    finally:
        release(lock)


def holder(path: PathLike) -> str | None:
    """The diagnostic text `<process number> <time>` of the lock file, also while it is held."""
    text = files.read_text(path)
    if text is None:
        return None
    return text.strip() or None


def occupied(path: PathLike) -> bool:
    """Whether somebody holds the lock (this process too); creates nothing and writes nothing."""
    with _registry:
        if _key(path) in _held:
            return True
        try:
            handle = os.open(files.long(path), os.O_RDWR | getattr(os, "O_BINARY", 0))
        except FileNotFoundError:
            return False
        try:
            return not _byte_free(handle)
        finally:
            os.close(handle)


# --- short lock ------------------------------------------------------------------------------


@contextlib.contextmanager
def short(path: PathLike, *, deadline_s: float = SHORT_DEADLINE_S) -> Iterator[None]:
    """Short lock as a block: waits at most `deadline_s`, otherwise log line and `Occupied`.

    If the same thread already holds it, it enters without waiting, and only the outer block
    releases.
    """
    key = _key(path)
    thread = threading.get_ident()
    with _registry:
        present = _held.get(key)
        if present is not None and present.thread == thread:
            present.depth += 1
        else:
            present = None
    if present is not None:
        try:
            yield
        finally:
            with _registry:
                present.depth -= 1
        return

    lock = _wait(Path(path), key, thread, deadline_s)
    try:
        yield
    finally:
        release(lock)


def _wait(path: Path, key: str, thread: int, deadline_s: float) -> Lock:
    end = clock.monotonic() + deadline_s
    while True:
        with _registry:
            lock = None if key in _held else _attempt(path)
            if lock is not None:
                lock.thread = thread
                _held[key] = lock
                return lock
        if clock.monotonic() >= end:
            break
        clock.sleep(SHORT_PAUSE_S)
    text = f"lock not obtained after {deadline_s:g} s: {os.fspath(path)}"
    _log.warning("%s (held by %s)", text, holder(path) or "unknown")
    raise Occupied(errno.EAGAIN, text, os.fspath(path))


# --- byte lock -------------------------------------------------------------------------------


def _key(path: PathLike) -> str:
    return os.path.normcase(os.path.abspath(path))


def _attempt(path: Path) -> Lock | None:
    os.makedirs(files.long(path.parent), exist_ok=True)
    handle = os.open(files.long(path), os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
    lock: Lock | None = None
    finished = False
    try:
        if not _byte_locks(handle):
            return None
        lock = Lock(path, handle)
        os.ftruncate(handle, 0)
        os.lseek(handle, 0, os.SEEK_SET)
        holder = f"{os.getpid()} {clock.time_fact(clock.now())}"
        os.write(handle, holder.encode("utf-8"))
        finished = True
        return lock
    finally:
        if not finished and lock is not None:
            lock._close()
        elif not finished:
            os.close(handle)


def _byte_locks(handle: int) -> bool:
    """Locks without waiting; `False` if another handle holds it (this process too)."""
    try:
        if _msvcrt is not None:
            os.lseek(handle, LOCK_PLACE, os.SEEK_SET)
            _msvcrt.locking(handle, _msvcrt.LK_NBLCK, 1)
        else:
            _fcntl.flock(handle, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
    except OSError as error:
        if error.errno in _OCCUPIED_ERROR:
            return False
        raise
    return True


def _byte_free(handle: int) -> bool:
    """Whether the lock is free; `handle` is a fresh one of the caller, never the one of a held
        lock. Under Windows reading a byte locked by another handle fails, so nothing is locked.
    `flock` has no probe without locking: there the fresh handle locks and
        releases at once, which leaves every other lock of this process untouched."""
    if _msvcrt is None:
        try:
            _fcntl.flock(handle, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
        except OSError as error:
            if error.errno in _OCCUPIED_ERROR:
                return False
            raise
        _fcntl.flock(handle, _fcntl.LOCK_UN)
        return True
    os.lseek(handle, LOCK_PLACE, os.SEEK_SET)
    try:
        os.read(handle, 1)
    except OSError as error:
        if error.errno in _OCCUPIED_ERROR:
            return False
        raise
    return True


def _byte_release(handle: int) -> None:
    if _msvcrt is not None:
        os.lseek(handle, LOCK_PLACE, os.SEEK_SET)
        _msvcrt.locking(handle, _msvcrt.LK_UNLCK, 1)
    else:
        _fcntl.flock(handle, _fcntl.LOCK_UN)
