"""The AI ledger: the running AI sessions under `<work_dir>\\running\\ai\\<number>.lock`.

Every session holds a long lock `<number>.lock` (smallest free number from 1) and writes into
the file who runs since when with which dossier, category, task type and amount of text. Only a
**held** lock counts: the entry of a crashed process does not count, leftover files mean
nothing and are not cleaned up; the next session takes the number again.

Consumption, fill level and "refused until" are kept not by this module but by the AI
connector.
"""

import contextlib
import dataclasses
import json
import os
import re
from datetime import datetime
from pathlib import Path

from vbkb import domain
from vbkb.base import clock, files, locks, log
from vbkb.storage import dossier_key

RUNNING = "running"
SUBFOLDER = "ai"
EXTENSION = ".lock"
HIGHEST_NUMBER = 999
NUMBER = re.compile(r"[1-9][0-9]{0,2}")

_log = log.logger(__name__)

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Session:
    """A running session. What the lock file does not (yet) say is `None`: a session that
    is just logging in already counts. `task_type` and `size_kb` (amount of text in KB) are also
    missing in the entry of an older version."""

    num: int
    process: int | None
    since: datetime | None
    dossier_id: str | None
    category: domain.AiCategory | None
    task_type: str | None = None
    size_kb: int | None = None


class Login:
    """The login of a session of this process; `logout` returns it."""

    def __init__(self, num: int, lock: locks.Lock) -> None:
        self.num = num
        self._lock: locks.Lock | None = lock


# --- Log in and log out ----------------------------------------------------------------------


def login(
    work_dir: Path,
    *,
    dossier_id: str | None,
    category: domain.AiCategory | str,
    task_type: str | None = None,
    size_kb: int | None = None,
) -> Login:
    """Logs a session in at the start: takes the smallest free number and enters dossier,
    category, task type and amount of text. `dossier_id` is empty for work without a dossier. If
    all numbers are taken, that is `OSError`; a dossier ID that is not one, or a foreign
    category, is `ValueError`."""
    category = domain.AiCategory(category)
    if dossier_id is not None and dossier_key.DOSSIER_ID.fullmatch(dossier_id) is None:
        raise ValueError(f"not a dossier ID: {dossier_id!r}"[:200])
    for num in range(1, HIGHEST_NUMBER + 1):
        lock = locks.take(_path(work_dir, num))
        if lock is None:
            continue
        enter = False
        try:
            _enter(
                lock,
                {
                    "dossier_id": dossier_id,
                    "category": category.value,
                    "task_type": task_type,
                    "size_kb": size_kb,
                },
            )
            enter = True
        finally:
            if not enter:
                locks.release(lock)
        return Login(num, lock)
    raise OSError(f"all {HIGHEST_NUMBER} numbers for running AI sessions are taken")


def logout(login: Login) -> None:
    """Logs the session out; logging out twice is silent. The file stays."""
    lock, login._lock = login._lock, None
    locks.release(lock)


def _enter(lock: locks.Lock, details: dict[str, str | int | None]) -> None:
    """Appends the details of the session behind the diagnostic text of the lock (process number
    and time)."""
    extra = json.dumps(details, ensure_ascii=False)
    handle = os.open(files.long(lock.path), os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0))
    try:
        os.write(handle, ("\n" + extra).encode("utf-8"))
    finally:
        os.close(handle)


# --- Read ------------------------------------------------------------------------------------


def run_end(work_dir: Path) -> list[Session]:
    """The sessions whose lock is currently held (also by this process), by number.

    A missing folder `running\\ai\\` is no session. If a location cannot be checked, that is
    `OSError`.
    """
    folder = Path(work_dir) / RUNNING / SUBFOLDER
    try:
        names = os.listdir(files.long(folder))
    except FileNotFoundError:
        return []
    result = []
    for num in sorted(_number(name) for name in names if _number(name) is not None):
        path = _path(work_dir, num)
        if locks.occupied(path):
            result.append(_session(num, path))
    return result


def _number(name: str) -> int | None:
    if not name.endswith(EXTENSION) or NUMBER.fullmatch(name[: -len(EXTENSION)]) is None:
        return None
    return int(name[: -len(EXTENSION)])


def _path(work_dir: Path, num: int) -> Path:
    return Path(work_dir) / RUNNING / SUBFOLDER / f"{num}{EXTENSION}"


def _session(num: int, path: Path) -> Session:
    """The session from the text of the lock file; what cannot be read stays empty."""
    process: int | None = None
    since: datetime | None = None
    dossier_id: str | None = None
    category: domain.AiCategory | None = None
    task_type: str | None = None
    size_kb: int | None = None
    try:
        text = locks.holder(path)
    except OSError as error:
        reason = log.error_text(error)
        _log.warning("AI session %s: lock file not readable (%s)", num, reason)
        text = None
    header, _, remainder = (text or "").partition("\n")
    parts = header.split(" ")
    if len(parts) == 2 and parts[0].isdigit():
        process = int(parts[0])
        with contextlib.suppress(ValueError):
            since = clock.time_fact_read(parts[1])
    with contextlib.suppress(ValueError):
        extra = json.loads(remainder)
        if isinstance(extra, dict):
            category = domain.AiCategory(extra.get("category"))
            dossier_id = extra.get("dossier_id")
            if not (dossier_id is None or isinstance(dossier_id, str)):
                dossier_id = None
            if isinstance(extra.get("task_type"), str):
                task_type = extra["task_type"]
            if type(extra.get("size_kb")) is int:  # a `bool` is none
                size_kb = extra["size_kb"]
    return Session(
        num=num,
        process=process,
        since=since,
        dossier_id=dossier_id,
        category=category,
        task_type=task_type,
        size_kb=size_kb,
    )
