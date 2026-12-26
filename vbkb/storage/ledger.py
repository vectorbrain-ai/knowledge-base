"""Ledger in the log folder: attempts per type, "once more" and system events, append-only.

The only place with SQL. Besides attempts, "once more" and system events it carries the tables
`keyword` and `fact` of the AI store (per checksum the last line counts) and the mails of the
alert (`mail`, one line per dispatch).
Every line of every table takes its `id` from the one sequence (`sequence`);
"after" means higher `id`, never the clock. Only the result of an attempt is changed, exactly
once, as long as `end` is empty. Every write is firmly on the disk before the function
returns (full synchronization).

If the file is not a database, an existing table has a different structure or the file cannot
be opened, the ledger is not readable (`NotReadable`); nothing is changed then.
A process holds one connection per file, which its threads share; between processes
SQLite orders the writing.

Whoever only looks (`open_read_only`) gets a connection of its own that SQLite opens read-only: it
creates and fills in nothing, waits only briefly for a lock and is closed by the caller. It can
also read registered tables without an attempt; one that does not exist yet has no lines.

Extension point: packages above the core register their attempt types (`domain.AddonType`)
on opening; each gets its own table `addon_<type>`, one column per field. Likewise packages
and AI connectors register tables without an attempt (`domain.AddonTable`, `addon_<name>`: `id`
from the sequence, each column a text). Without packages there are only the tables of the core.
Lines of a package that is not registered (switched off) stay in the file and are skipped when
reading.
"""

import functools
import json
import os
import re
import sqlite3
import threading
import urllib.parse
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from vbkb import domain
from vbkb.base import clock

FILE_NAME = "ledger.sqlite"
WAIT_S = 30.0
# How long a read-only connection waits for locks, over all its queries together; when that is used
# up, each further query still waits the least time, enough for a write of the service to pass.
READ_WAIT_S = 2.0
READ_WAIT_LEAST_S = 0.05
READ_AGAIN_S = 0.02

_TABLES = {
    "sequence": "id INTEGER PRIMARY KEY",
    "attempt": "id INTEGER PRIMARY KEY, type TEXT NOT NULL, dossier_id TEXT, run TEXT NOT NULL, "
    "beginning TEXT NOT NULL, end TEXT, result TEXT, reason TEXT",
    "attempt_file": "attempt_id INTEGER PRIMARY KEY REFERENCES attempt (id), "
    "rel_path TEXT NOT NULL, checksum TEXT NOT NULL",
    "attempt_case": "attempt_id INTEGER PRIMARY KEY REFERENCES attempt (id), "
    "folder_name TEXT NOT NULL, state TEXT NOT NULL",
    "attempt_ai": "attempt_id INTEGER PRIMARY KEY REFERENCES attempt (id), "
    "step TEXT NOT NULL, inputs TEXT NOT NULL",
    "once_more": "id INTEGER PRIMARY KEY, dossier_id TEXT NOT NULL, time TEXT NOT NULL, "
    "who TEXT NOT NULL, request TEXT",
    "system": "id INTEGER PRIMARY KEY, time TEXT NOT NULL, process TEXT NOT NULL, "
    "event TEXT NOT NULL, trigger TEXT, run TEXT, run_type TEXT, text TEXT",
    "keyword": "id INTEGER PRIMARY KEY, checksum TEXT NOT NULL, keywords TEXT NOT NULL, "
    "without TEXT NOT NULL, model TEXT NOT NULL, date TEXT NOT NULL",
    "fact": "id INTEGER PRIMARY KEY, checksum TEXT NOT NULL, facts TEXT NOT NULL, "
    "job TEXT NOT NULL, full TEXT NOT NULL, total_look_up TEXT NOT NULL, "
    "model TEXT NOT NULL, date TEXT NOT NULL",
    "mail": "id INTEGER PRIMARY KEY, time TEXT NOT NULL, trigger TEXT NOT NULL, "
    "mail_type TEXT NOT NULL, result TEXT NOT NULL, error TEXT",
}
_INDEX = (
    "CREATE INDEX IF NOT EXISTS attempt_dossier ON attempt (dossier_id)",
    "CREATE INDEX IF NOT EXISTS once_more_dossier ON once_more (dossier_id)",
    "CREATE INDEX IF NOT EXISTS keyword_checksum ON keyword (checksum)",
    "CREATE INDEX IF NOT EXISTS fact_checksum ON fact (checksum)",
)
_YES = "yes"
_NO = "no"
_SEND = "send"
_FAILED = "failed"

_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
ADDON_PREFIX = "addon_"

_UNIT = {
    domain.AttemptType.READ: domain.AttemptFile,
    domain.AttemptType.DEPTH: domain.AttemptFile,
    domain.AttemptType.CASE: domain.AttemptCase,
    domain.AttemptType.DEPTH_CASE: domain.AttemptCase,
    domain.AttemptType.AI: domain.AttemptAi,
}
_RUN_EVENT = frozenset({domain.Event.RUN_BEGIN, domain.Event.RUN_FINISH})

_ATTEMPT_COLUMNS = (
    "v.id, v.type, v.dossier_id, v.run, v.beginning, v.end, v.result, v.reason, "
    "d.rel_path, d.checksum, g.folder_name, g.state, k.step, k.inputs"
)
_CORE_COLUMN = 14
_ATTEMPT_CONNECTION = (
    "attempt AS v "
    "LEFT JOIN attempt_file AS d ON d.attempt_id = v.id "
    "LEFT JOIN attempt_case AS g ON g.attempt_id = v.id "
    "LEFT JOIN attempt_ai AS k ON k.attempt_id = v.id"
)

_T = TypeVar("_T")

_open: dict[str, "Ledger"] = {}
_open_lock = threading.Lock()


class NotReadable(domain.Environment):
    """The ledger is not a database, has a different structure or cannot be opened.

    Environment, not a fault of a unit: the start check reports it, nothing is read.
    """


class Ledger:
    """The one connection of a process to a ledger file; use only through the functions
    of this module."""

    def __init__(self, path: Path, connection: sqlite3.Connection) -> None:
        self.path = path
        self._connection = connection
        self._lock = threading.RLock()
        self.addons: dict[str, domain.AddonType] = {}
        self.tables: dict[str, domain.AddonTable] = {}
        # Registered tables without an attempt that a read-only connection did not find
        self._absent: frozenset[str] = frozenset()
        # What is left of the wait of a read-only connection; none: the wait of the connection
        self._wait_left_s: float | None = None


# --- Opening and structure ------------------------------------------------------------------


def open_ledger(
    log_folder: Path | str | None,
    *,
    addons: Iterable[domain.AddonType] = (),
    tables: Iterable[domain.AddonTable] = (),
) -> Ledger:
    """The ledger in the log folder; on first opening the file is created together with its tables.

    There is one connection per file in the process; every opening checks the structure anew.
    Without a complete location `ValueError` (never in the current directory); the log folder
    itself is not created by the ledger. `addons`: the attempt types of the switched-on packages;
    `tables`: their tables without an attempt (also those of the chosen AI connector). Both are
    added to those already registered, their tables are created or checked. An invalid
    registration is a `ValueError` before anything is opened.
    """
    if not log_folder or not Path(log_folder).is_absolute():
        raise ValueError(f"Ledger without a complete log folder: {log_folder!r}")
    new = _addon_type_check(addons)
    new_tables = _addon_table_check(tables, new)
    path = Path(log_folder).resolve() / FILE_NAME
    key = os.path.normcase(str(path))
    with _open_lock:
        book = _open.get(key)
        if book is None:
            book = _connection(path, new, new_tables)
            _open[key] = book
        else:
            _login_and_check(book, new, new_tables)
    return book


def open_read_only(
    log_folder: Path | str,
    *,
    tables: Iterable[domain.AddonTable] = (),
    incomplete: bool = False,
    wait_s: float | None = None,
) -> Ledger:
    """The ledger in the log folder only for reading, on a connection of its own; the caller closes
    it (`close`). Nothing is created: a missing file, a missing table of the core and an empty file
    are `NotReadable`, and writing through it is too. It waits at most `wait_s` (default
    `READ_WAIT_S`) for locks, all queries together.

    `tables`: tables without an attempt to be read as well, checked as in `open_ledger`. One that is
    not there yet (its package was only just switched on) has no lines until the next opening.
    `incomplete`: missing tables of the core and an empty file are no obstacle, for whoever reads
    only `tables`; a query of a missing core table is `NotReadable`.
    """
    registered = _addon_table_check(tables, {})
    path = Path(log_folder).resolve() / FILE_NAME
    left = READ_WAIT_S if wait_s is None else wait_s
    with _access(path):
        connection = sqlite3.connect(
            _read_only_uri(path),
            uri=True,
            timeout=0,
            isolation_level=None,
            check_same_thread=False,
        )
    book = Ledger(path, connection)
    book.tables = registered
    book._wait_left_s = left
    succeeded = False
    try:
        with book._lock, _access(path):
            missing = _waiting(book, lambda: _missing_tables(connection, path, _tables(book)))
        book._absent = frozenset(name for name in registered if ADDON_PREFIX + name in missing)
        of_the_core = [name for name in missing if name in _TABLES]
        if of_the_core and not incomplete:
            raise NotReadable(
                f"Ledger unreadable: {path} (missing tables: {', '.join(of_the_core)})"
            )
        succeeded = True
    finally:
        if not succeeded:
            connection.close()
    return book


def _read_only_uri(path: Path) -> str:
    """The file as SQLite takes it with `mode=ro`; a network path keeps its two slashes behind the
    empty host (`file:////server/…`)."""
    text = path.as_posix()
    slash = "" if text.startswith("/") else "/"
    return f"file://{slash}{urllib.parse.quote(text, safe='/:')}?mode=ro"


def _waiting(book: Ledger, query: Callable[[], _T]) -> _T:
    """The result of the query. A read-only connection tries again while the file is locked, only as
    long as something of its wait is left, and what the query took is deducted. SQLite's own wait
    is not used for that: under Windows it lasts half as long again and more. Any other connection
    just asks."""
    if book._wait_left_s is None:
        return query()
    begin = clock.monotonic()
    limit = begin + max(book._wait_left_s, READ_WAIT_LEAST_S)
    try:
        while True:
            try:
                return query()
            except sqlite3.OperationalError as error:
                locked = error.sqlite_errorcode & 0xFF == sqlite3.SQLITE_BUSY
                if not locked or clock.monotonic() >= limit:
                    raise
            clock.sleep(READ_AGAIN_S)
    finally:
        book._wait_left_s -= clock.monotonic() - begin


def _login_and_check(
    book: Ledger,
    new: dict[str, domain.AddonType],
    new_tables: dict[str, domain.AddonTable],
) -> None:
    """Add the new registrations and check the structure; if the check fails, only the earlier
    registrations apply again — otherwise every query would ask for a table that does not fit."""
    beforehand = dict(book.addons), dict(book.tables)
    succeeded = False
    try:
        _login_additionally(book, new, new_tables)
        _structure_establish(book)
        succeeded = True
    finally:
        if not succeeded:
            book.addons, book.tables = beforehand


def close(book: Ledger) -> None:
    """Closes the connection; the next `open` connects anew."""
    with _open_lock:
        for key, open_ in list(_open.items()):
            if open_ is book:
                del _open[key]
    with book._lock:
        book._connection.close()


def _connection(
    path: Path,
    addons: dict[str, domain.AddonType],
    tables: dict[str, domain.AddonTable],
) -> Ledger:
    with _access(path):
        connection = sqlite3.connect(
            path, timeout=WAIT_S, isolation_level=None, check_same_thread=False
        )
    book = Ledger(path, connection)
    book.addons = dict(addons)
    book.tables = dict(tables)
    try:
        with _access(path):
            connection.execute("PRAGMA synchronous = FULL")
        _structure_establish(book)
    except NotReadable:
        connection.close()
        raise
    return book


def _addon_type_check(addons: Iterable[domain.AddonType]) -> dict[str, domain.AddonType]:
    """One attempt type per name; names and fields only of lowercase letters, digits and `_`, no
    name of a core type, fields without duplicates and without `attempt_id`."""
    check: dict[str, domain.AddonType] = {}
    for kind in addons:
        if not _NAME.match(kind.name) or kind.name in {core.value for core in domain.AttemptType}:
            raise ValueError(f"Add-on type {kind.name!r}: invalid name or a core type")
        fields = kind.fields
        if (
            not fields
            or len(set(fields)) != len(fields)
            or "attempt_id" in fields
            or not all(_NAME.match(field) for field in fields)
        ):
            raise ValueError(f"Add-on type {kind.name!r}: invalid fields {fields!r}")
        if kind.name in check:
            raise ValueError(f"Add-on type {kind.name!r} registered twice")
        check[kind.name] = kind
    return check


def _addon_table_check(
    tables: Iterable[domain.AddonTable], types: dict[str, domain.AddonType]
) -> dict[str, domain.AddonTable]:
    """One table per name; names and columns as for attempt types, no column `id` (that belongs
    to the sequence), no name that one of the attempt types already carries under `addon_`."""
    check: dict[str, domain.AddonTable] = {}
    for table in tables:
        if not _NAME.match(table.name) or table.name in types or table.name in check:
            raise ValueError(f"Add-on table {table.name!r}: invalid name or already registered")
        columns = table.columns
        if (
            not columns
            or len(set(columns)) != len(columns)
            or "id" in columns
            or not all(_NAME.match(column) for column in columns)
        ):
            raise ValueError(f"Add-on table {table.name!r}: invalid columns {columns!r}")
        check[table.name] = table
    return check


def _login_additionally(
    book: Ledger,
    new: dict[str, domain.AddonType],
    new_tables: dict[str, domain.AddonTable],
) -> None:
    """New registrations on top of those already registered; the same one again is nothing new, a
    name under `addon_` with a different description or a different kind is a `ValueError`."""
    for name, kind in new.items():
        if book.addons.get(name, kind) != kind or name in book.tables:
            raise ValueError(f"Add-on type {name!r} registered twice, with a different description")
    for name, table in new_tables.items():
        if book.tables.get(name, table) != table or name in book.addons:
            raise ValueError(
                f"Add-on table {name!r} registered twice, with a different description"
            )
    book.addons.update(new)
    book.tables.update(new_tables)


def _column(name: str) -> str:
    """A field or column name of a package in SQL: in quotation marks, so that even a word that
    means something in SQL (`alter`, `index`) is only a name. The names are checked
    (lowercase letters, digits, `_`), a quotation mark never occurs in them."""
    return f'"{name}"'


def _tables(book: Ledger) -> dict[str, str]:
    """The tables of the core, per registered attempt type `addon_<type>` and per registered
    table without an attempt `addon_<name>`."""
    tables = dict(_TABLES)
    for kind in book.addons.values():
        columns = ", ".join(f"{_column(field)} TEXT NOT NULL" for field in kind.fields)
        tables[ADDON_PREFIX + kind.name] = (
            f"attempt_id INTEGER PRIMARY KEY REFERENCES attempt (id), {columns}"
        )
    for table in book.tables.values():
        columns = ", ".join(f"{_column(column)} TEXT" for column in table.columns)
        tables[ADDON_PREFIX + table.name] = f"id INTEGER PRIMARY KEY, {columns}"
    return tables


def _structure_establish(book: Ledger) -> None:
    """Checks every existing table against the fixed structure and creates missing ones."""
    tables = _tables(book)
    with book._lock, _access(book.path):
        connection = book._connection
        if _missing_tables(connection, book.path, tables):
            with _transaction(connection):
                for name, columns in tables.items():
                    connection.execute(f"CREATE TABLE IF NOT EXISTS {name} ({columns})")
                for index in _INDEX:
                    connection.execute(index)
            _missing_tables(connection, book.path, tables)


def _missing_tables(
    connection: sqlite3.Connection, path: Path, tables: dict[str, str]
) -> list[str]:
    present = {
        name
        for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    expected_value = _expected_value_structure(tuple(tables.items()))
    for name in tables:
        if name in present and _structure(connection, name) != expected_value[name]:
            raise NotReadable(f"Ledger unreadable: {path} (table {name} has a different structure)")
    return [name for name in tables if name not in present]


@functools.cache
def _expected_value_structure(tables: tuple[tuple[str, str], ...]) -> dict[str, list[tuple]]:
    """The structure as SQLite reports it for these tables."""
    connection = sqlite3.connect(":memory:")
    try:
        for name, columns in tables:
            connection.execute(f"CREATE TABLE {name} ({columns})")
        return {name: _structure(connection, name) for name, _ in tables}
    finally:
        connection.close()


def _structure(connection: sqlite3.Connection, table: str) -> list[tuple]:
    return connection.execute(f"PRAGMA table_info({table})").fetchall()


@contextmanager
def _access(path: Path) -> Iterator[None]:
    """Turns an unreadable or unreachable file into `NotReadable`; program errors
    (wrong statement, violated constraint) pass through unchanged."""
    try:
        yield
    except sqlite3.DatabaseError as error:
        if type(error) not in (sqlite3.DatabaseError, sqlite3.OperationalError):
            raise
        raise NotReadable(f"Ledger unreadable: {path} ({error})") from error


@contextmanager
def _transaction(connection: sqlite3.Connection) -> Iterator[None]:
    """All or nothing; the write lock of the file applies from the start."""
    connection.execute("BEGIN IMMEDIATE")
    finished = False
    try:
        yield
        connection.execute("COMMIT")
        finished = True
    finally:
        if not finished and connection.in_transaction:
            connection.execute("ROLLBACK")


@contextmanager
def _write(book: Ledger) -> Iterator[sqlite3.Connection]:
    with book._lock, _access(book.path), _transaction(book._connection):
        yield book._connection


def _read(book: Ledger, sql: str, values: Iterable[object] = ()) -> list[tuple]:
    fixed = tuple(values)
    with book._lock, _access(book.path):
        return _waiting(book, lambda: book._connection.execute(sql, fixed).fetchall())


def _new_id(connection: sqlite3.Connection) -> int:
    """The next number of the one sequence."""
    return connection.execute("INSERT INTO sequence DEFAULT VALUES").lastrowid


def _now() -> tuple[str, datetime]:
    """The time as the text of the column and as the value that is read back exactly like this."""
    text = clock.time_fact(clock.now())
    return text, clock.time_fact_read(text)


def _moment(text: str | None) -> datetime | None:
    return None if text is None else clock.time_fact_read(text)


def _where(criteria: list[str]) -> str:
    return f" WHERE {' AND '.join(criteria)}" if criteria else ""


# --- Attempts -------------------------------------------------------------------------------


def attempt_type(
    book: Ledger, kind: domain.AttemptType | str
) -> domain.AttemptType | domain.AddonType:
    """A core type or a registered attempt type (as name or description); otherwise
    `ValueError`."""
    if isinstance(kind, domain.AttemptType):
        return kind
    if isinstance(kind, domain.AddonType):
        if book.addons.get(kind.name) != kind:
            raise ValueError(f"Add-on type {kind.name!r} not registered this way")
        return kind
    addon_type = book.addons.get(kind)
    return addon_type if addon_type is not None else domain.AttemptType(kind)


def _type_name(kind: domain.AttemptType | domain.AddonType) -> str:
    return kind.name if isinstance(kind, domain.AddonType) else kind.value


def _addon_unit(kind: domain.AddonType, unit: object) -> domain.AttemptAddon:
    """The unit with exactly one text per field, in the order of the fields."""
    if not isinstance(unit, domain.AttemptAddon):
        raise ValueError(f"Unit {unit.__class__.__name__} does not match type {kind.name}")
    values = dict(unit.values)
    if (
        len(values) != len(unit.values)
        or set(values) != set(kind.fields)
        or not all(isinstance(value, str) for value in values.values())
    ):
        raise ValueError(f"Unit does not match fields {kind.fields!r} of add-on type {kind.name!r}")
    return domain.AttemptAddon(values=tuple((field, values[field]) for field in kind.fields))


def attempt_begin(
    book: Ledger,
    *,
    kind: domain.AttemptType | str,
    dossier_id: str | None,
    run: str,
    unit: domain.AttemptFile | domain.AttemptCase | domain.AttemptAi | domain.AttemptAddon,
) -> domain.Attempt:
    """Records the beginning of an attempt, with an empty end; it is firm before work is done.

    `type` is a core type or a registered attempt type. The unit must fit the type;
    `dossier_id` is empty exactly for attempt types without `with_dossier`.
    """
    kind = attempt_type(book, kind)
    if isinstance(kind, domain.AddonType):
        unit = _addon_unit(kind, unit)
        with_dossier = kind.with_dossier
    else:
        if not isinstance(unit, _UNIT[kind]):
            raise ValueError(f"Unit {unit.__class__.__name__} does not match type {kind}")
        if isinstance(unit, domain.AttemptAi):
            unit = domain.AttemptAi(step=domain.AiStep(unit.step), inputs=unit.inputs)
        with_dossier = True
    name = _type_name(kind)
    if not with_dossier:
        if dossier_id is not None:
            raise ValueError(f"Attempt of type {name} has no dossier, not {dossier_id!r}")
    elif not dossier_id:
        raise ValueError(f"attempt of kind {name} without dossier ID")
    if not run:
        raise ValueError("attempt without run ID")
    text, beginning = _now()
    with _write(book) as connection:
        attempt_id = _new_id(connection)
        connection.execute(
            "INSERT INTO attempt (id, type, dossier_id, run, beginning) VALUES (?, ?, ?, ?, ?)",
            (attempt_id, name, dossier_id, run, text),
        )
        if isinstance(unit, domain.AttemptAddon):
            columns = ", ".join(_column(field) for field, _ in unit.values)
            slot = ", ".join("?" * len(unit.values))
            connection.execute(
                f"INSERT INTO {ADDON_PREFIX}{name} (attempt_id, {columns}) VALUES (?, {slot})",
                (attempt_id, *(value for _, value in unit.values)),
            )
        else:
            _free_folder_enter(connection, attempt_id, unit)
    return domain.Attempt(
        id=attempt_id,
        type=name if isinstance(kind, domain.AddonType) else kind,
        dossier_id=dossier_id,
        run=run,
        beginning=beginning,
        unit=unit,
    )


def _free_folder_enter(
    connection: sqlite3.Connection,
    attempt_id: int,
    unit: domain.AttemptFile | domain.AttemptCase | domain.AttemptAi,
) -> None:
    if isinstance(unit, domain.AttemptFile):
        connection.execute(
            "INSERT INTO attempt_file (attempt_id, rel_path, checksum) VALUES (?, ?, ?)",
            (attempt_id, unit.rel_path, unit.checksum),
        )
    elif isinstance(unit, domain.AttemptCase):
        connection.execute(
            "INSERT INTO attempt_case (attempt_id, folder_name, state) VALUES (?, ?, ?)",
            (attempt_id, unit.folder_name, unit.state),
        )
    else:
        connection.execute(
            "INSERT INTO attempt_ai (attempt_id, step, inputs) VALUES (?, ?, ?)",
            (attempt_id, unit.step.value, unit.inputs),
        )


def attempt_finish(
    book: Ledger,
    attempt_id: int,
    result: domain.Result | str,
    reason: str | None = None,
) -> bool:
    """Records end, result and reason afterwards, exactly once.

    `True` if recorded; `False` if the result was already there (then nothing changes).
    A result outside the fixed values and an unknown attempt are `ValueError`.
    """
    result = domain.Result(result)
    text, _ = _now()
    with _write(book) as connection:
        change = connection.execute(
            "UPDATE attempt SET end = ?, result = ?, reason = ? WHERE id = ? AND end IS NULL",
            (text, result.value, reason or None, attempt_id),
        ).rowcount
        if not change:
            present = connection.execute("SELECT 1 FROM attempt WHERE id = ?", (attempt_id,))
            if present.fetchone() is None:
                raise ValueError(f"no attempt {attempt_id} in the ledger")
    return change == 1


def attempts(
    book: Ledger,
    *,
    dossier_id: str | None = None,
    types: Iterable[domain.AttemptType | str] | None = None,
    to: int | None = None,
) -> list[domain.Attempt]:
    """Attempts with their unit in the order of the sequence; optionally only of one dossier, only
    of certain types (of the core or registered packages), only with `id` after `to`.
    Attempts of unregistered attempt types are skipped."""
    if types is None:
        names = [kind.value for kind in domain.AttemptType] + list(book.addons)
    else:
        names = [_type_name(attempt_type(book, kind)) for kind in types]
    criteria = [f"v.type IN ({', '.join('?' * len(names))})"]
    values: list[object] = list(names)
    if dossier_id is not None:
        criteria.append("v.dossier_id = ?")
        values.append(dossier_id)
    if to is not None:
        criteria.append("v.id > ?")
        values.append(to)
    addons = list(book.addons.values())
    columns = "".join(
        f", p{number}.{_column(field)}"
        for number, kind in enumerate(addons)
        for field in kind.fields
    )
    connection = "".join(
        f" LEFT JOIN {ADDON_PREFIX}{kind.name} AS p{number} ON p{number}.attempt_id = v.id"
        for number, kind in enumerate(addons)
    )
    sql = (
        f"SELECT {_ATTEMPT_COLUMNS}{columns} FROM {_ATTEMPT_CONNECTION}{connection}"
        f"{_where(criteria)} ORDER BY v.id"
    )
    return [_attempt(book, line) for line in _read(book, sql, values)]


def _addon_value(book: Ledger, name: str, extra: tuple) -> domain.AttemptAddon:
    """The values of the attempt type `name` from the appended columns of all registered
    packages."""
    beginning = 0
    for kind in book.addons.values():
        if kind.name == name:
            values = extra[beginning : beginning + len(kind.fields)]
            return domain.AttemptAddon(values=tuple(zip(kind.fields, values, strict=True)))
        beginning += len(kind.fields)
    raise ValueError(f"Add-on type {name!r} not registered")


def _attempt(book: Ledger, line: tuple) -> domain.Attempt:
    core, extra = line[:_CORE_COLUMN], line[_CORE_COLUMN:]
    if core[1] in book.addons:
        return _header(core, core[1], _addon_value(book, core[1], extra))
    kind = domain.AttemptType(core[1])
    return _header(core, kind, _core_unit(kind, core))


def _header(
    core: tuple,
    kind: domain.AttemptType | str,
    unit: domain.AttemptFile | domain.AttemptCase | domain.AttemptAi | domain.AttemptAddon,
) -> domain.Attempt:
    attempt_id, _, dossier_id, run, beginning, end, result, reason = core[:8]
    return domain.Attempt(
        id=attempt_id,
        type=kind,
        dossier_id=dossier_id,
        run=run,
        beginning=clock.time_fact_read(beginning),
        unit=unit,
        end=_moment(end),
        result=None if result is None else domain.Result(result),
        reason=reason,
    )


def _core_unit(
    kind: domain.AttemptType, line: tuple
) -> domain.AttemptFile | domain.AttemptCase | domain.AttemptAi:
    rel_path, checksum, folder_name, state, step, inputs = line[8:]
    free_folder_type = _UNIT[kind]
    if free_folder_type is domain.AttemptFile:
        return domain.AttemptFile(rel_path=rel_path, checksum=checksum)
    if free_folder_type is domain.AttemptCase:
        return domain.AttemptCase(folder_name=folder_name, state=state)
    return domain.AttemptAi(step=domain.AiStep(step), inputs=inputs)


def dossier_with_result_to(
    book: Ledger,
    *,
    kind: domain.AttemptType | str,
    result: domain.Result | str,
    to: int,
) -> list[str]:
    """Dossiers with an attempt of this type and this result with `id` after `to`, each dossier
    once, ordered by their last such attempt; open ones do not count. `type` is a
    core type or a registered attempt type."""
    name = _type_name(attempt_type(book, kind))
    result = domain.Result(result)
    lines = _read(
        book,
        "SELECT dossier_id FROM attempt WHERE type = ? AND result = ? AND id > ? "
        "GROUP BY dossier_id ORDER BY max(id)",
        (name, result.value, to),
    )
    return [dossier_id for (dossier_id,) in lines]


# --- Tables without an attempt --------------------------------------------------------------


def _addon_table(book: Ledger, table: domain.AddonTable | str) -> domain.AddonTable:
    """A registered table without an attempt (as name or description); otherwise `ValueError`."""
    name = table.name if isinstance(table, domain.AddonTable) else table
    login = book.tables.get(name)
    if login is None or (isinstance(table, domain.AddonTable) and table != login):
        raise ValueError(f"Add-on table {name!r} not registered this way")
    return login


def addon_line_enter(
    book: Ledger,
    table: domain.AddonTable | str,
    values: Mapping[str, str | None],
) -> domain.AddonLine:
    """Appends a line to a registered table without an attempt; `id` from the sequence.

    `values`: column → text; columns not named stay empty. A foreign column or a
    value that is not a text is a `ValueError`; nothing is written then.
    """
    table = _addon_table(book, table)
    foreign = set(values) - set(table.columns)
    if foreign or not all(value is None or isinstance(value, str) for value in values.values()):
        raise ValueError(
            f"Row does not match columns {table.columns!r} of add-on table "
            f"{table.name!r}: {dict(values)!r}"
        )
    row = tuple((column, values.get(column)) for column in table.columns)
    columns = ", ".join(_column(column) for column in table.columns)
    slot = ", ".join("?" * len(table.columns))
    with _write(book) as connection:
        line_id = _new_id(connection)
        connection.execute(
            f"INSERT INTO {ADDON_PREFIX}{table.name} (id, {columns}) VALUES (?, {slot})",
            (line_id, *(value for _, value in row)),
        )
    return domain.AddonLine(id=line_id, values=row)


def addon_lines(
    book: Ledger, table: domain.AddonTable | str, *, to: int | None = None
) -> list[domain.AddonLine]:
    """The lines of a registered table without an attempt in the order of the sequence,
    optionally only with `id` after `to`."""
    table = _addon_table(book, table)
    if table.name in book._absent:
        return []
    criteria: list[str] = []
    values: list[object] = []
    if to is not None:
        criteria.append("id > ?")
        values.append(to)
    lines = _read(
        book,
        f"SELECT id, {', '.join(map(_column, table.columns))} FROM {ADDON_PREFIX}{table.name}"
        f"{_where(criteria)} ORDER BY id",
        values,
    )
    return [
        domain.AddonLine(id=line[0], values=tuple(zip(table.columns, line[1:], strict=True)))
        for line in lines
    ]


def last_addon_line(book: Ledger, table: domain.AddonTable | str) -> domain.AddonLine | None:
    """The latest line (highest `id`) of a registered table without an attempt; `None` if it is
    empty. For tables in which the last line counts (such as a read pointer)."""
    table = _addon_table(book, table)
    if table.name in book._absent:
        return None
    lines = _read(
        book,
        f"SELECT id, {', '.join(map(_column, table.columns))} FROM {ADDON_PREFIX}{table.name}"
        " ORDER BY id DESC LIMIT 1",
    )
    if not lines:
        return None
    line_id, *values = lines[0]
    return domain.AddonLine(id=line_id, values=tuple(zip(table.columns, values, strict=True)))


# --- Once more ------------------------------------------------------------------------------


def once_more_enter(
    book: Ledger, *, dossier_id: str, who: str, request: str | None = None
) -> domain.OnceMore:
    """Appends a `once_more` line: every path of the dossier gets two new attempts.

    `who` is the machine name or `by hand`, `request` the file name of the request.
    """
    if not dossier_id:
        raise ValueError('"again" without dossier ID')
    if not who:
        raise ValueError('"again" without who said it')
    text, now = _now()
    with _write(book) as connection:
        once_more_id = _new_id(connection)
        connection.execute(
            "INSERT INTO once_more (id, dossier_id, time, who, request) VALUES (?, ?, ?, ?, ?)",
            (once_more_id, dossier_id, text, who, request or None),
        )
    return domain.OnceMore(
        id=once_more_id, dossier_id=dossier_id, time=now, who=who, request=request or None
    )


def once_more_lines(
    book: Ledger, *, dossier_id: str | None = None, to: int | None = None
) -> list[domain.OnceMore]:
    """`once_more` lines in the order of the sequence; optionally of one dossier, after `to`."""
    criteria: list[str] = []
    values: list[object] = []
    if dossier_id is not None:
        criteria.append("dossier_id = ?")
        values.append(dossier_id)
    if to is not None:
        criteria.append("id > ?")
        values.append(to)
    lines = _read(
        book,
        f"SELECT id, dossier_id, time, who, request FROM once_more{_where(criteria)} ORDER BY id",
        values,
    )
    return [
        domain.OnceMore(
            id=once_more_id,
            dossier_id=dossier,
            time=clock.time_fact_read(moment),
            who=who,
            request=request,
        )
        for once_more_id, dossier, moment, who, request in lines
    ]


# --- Keywords and facts of the AI store -----------------------------------------------------


@dataclass(frozen=True)
class KeywordLine:
    """A line of `keyword`; `keywords` is the text that the writer passed."""

    id: int
    checksum: str
    keywords: str
    without: bool
    model: str
    date: datetime


@dataclass(frozen=True)
class FactLine:
    """A line of `fact`; `facts` is the text that the writer passed."""

    id: int
    checksum: str
    facts: str
    job: str
    full: bool
    total_look_up: bool
    model: str
    date: datetime


def _yes_no(value: bool) -> str:
    if not isinstance(value, bool):
        raise ValueError(f"yes or no expected, not {value!r}")
    return _YES if value else _NO


def _text_required(name: str, value: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty text, not {value!r}")
    return value


def keyword_enter(
    book: Ledger, *, checksum: str, keywords: str, without: bool, model: str
) -> KeywordLine:
    """Appends a line to `keyword`; `date` is the time of the entry. For a checksum only the last
    line counts later. An empty text or a value that is not a text is a
    `ValueError`; nothing is written then."""
    _text_required("checksum", checksum)
    _text_required("keywords", keywords)
    _text_required("model", model)
    without_text = _yes_no(without)
    text, now = _now()
    with _write(book) as connection:
        line_id = _new_id(connection)
        connection.execute(
            "INSERT INTO keyword (id, checksum, keywords, without, model, date) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (line_id, checksum, keywords, without_text, model, text),
        )
    return KeywordLine(
        id=line_id,
        checksum=checksum,
        keywords=keywords,
        without=without,
        model=model,
        date=now,
    )


def _named(checksums: Iterable[str] | None) -> tuple[str, tuple[str, ...]]:
    """The condition on `checksum` and its value; `None` is no condition. The checksums go in as
    one JSON value, so that their number has no limit."""
    if checksums is None:
        return "", ()
    return "WHERE checksum IN (SELECT value FROM json_each(?)) ", (json.dumps(list(checksums)),)


def keyword_lines(book: Ledger, checksums: Iterable[str] | None = None) -> list[KeywordLine]:
    """Per checksum the last line of `keyword`, in the order of the sequence; `checksums`: only
    these (`None` = all)."""
    named, values = _named(checksums)
    lines = _read(
        book,
        "SELECT id, checksum, keywords, without, model, date FROM keyword "
        f"WHERE id IN (SELECT max(id) FROM keyword {named}GROUP BY checksum) ORDER BY id",
        values,
    )
    return [
        KeywordLine(
            id=line_id,
            checksum=checksum,
            keywords=keywords,
            without=without == _YES,
            model=model,
            date=clock.time_fact_read(date),
        )
        for line_id, checksum, keywords, without, model, date in lines
    ]


def fact_enter(
    book: Ledger,
    *,
    checksum: str,
    facts: str,
    job: str,
    full: bool,
    total_look_up: bool,
    model: str,
) -> FactLine:
    """Appends a line to `fact`; `date` is the time of the entry. For a checksum only the last
    line counts later. An empty text or a value that is neither a text nor a
    yes/no is a `ValueError`; nothing is written then."""
    _text_required("checksum", checksum)
    _text_required("facts", facts)
    _text_required("job", job)
    _text_required("model", model)
    full_text = _yes_no(full)
    look_up_text = _yes_no(total_look_up)
    text, now = _now()
    with _write(book) as connection:
        line_id = _new_id(connection)
        connection.execute(
            "INSERT INTO fact (id, checksum, facts, job, full, total_look_up, "
            "model, date) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                line_id,
                checksum,
                facts,
                job,
                full_text,
                look_up_text,
                model,
                text,
            ),
        )
    return FactLine(
        id=line_id,
        checksum=checksum,
        facts=facts,
        job=job,
        full=full,
        total_look_up=total_look_up,
        model=model,
        date=now,
    )


def fact_lines(book: Ledger, checksums: Iterable[str] | None = None) -> list[FactLine]:
    """Per checksum the last line of `fact`, in the order of the sequence; `checksums`: only
    these (`None` = all)."""
    named, values = _named(checksums)
    lines = _read(
        book,
        "SELECT id, checksum, facts, job, full, total_look_up, model, date FROM fact "
        f"WHERE id IN (SELECT max(id) FROM fact {named}GROUP BY checksum) ORDER BY id",
        values,
    )
    return [
        FactLine(
            id=line_id,
            checksum=checksum,
            facts=facts,
            job=job,
            full=full == _YES,
            total_look_up=look_up == _YES,
            model=model,
            date=clock.time_fact_read(date),
        )
        for (
            line_id,
            checksum,
            facts,
            job,
            full,
            look_up,
            model,
            date,
        ) in lines
    ]


# --- Mails of the alert ---------------------------------------------------------------------


@dataclass(frozen=True)
class MailLine:
    """A line of `mail`: a dispatch of the alert for a fault, sent or
    failed; `error` is set only for a failed one."""

    id: int
    time: datetime
    trigger: domain.FaultTrigger
    mail_type: domain.MailType
    send: bool
    error: str | None


def mail_enter(
    book: Ledger,
    *,
    trigger: domain.FaultTrigger | str,
    mail_type: domain.MailType | str,
    send: bool,
    error: str | None = None,
) -> MailLine:
    """Appends a dispatch to `mail`; `time` is the time of the entry. Only the fixed
    triggers and types; a failed dispatch has an error text, a sent one has none.
    Otherwise `ValueError`, nothing is written then."""
    trigger = domain.FaultTrigger(trigger)
    mail_type = domain.MailType(mail_type)
    if not isinstance(send, bool):
        raise ValueError(f"send must be yes or no, not {send!r}")
    if send and error is not None:
        raise ValueError("a sent mail has no error")
    if not send:
        _text_required("error", error)
    time_text, now = _now()
    with _write(book) as connection:
        line_id = _new_id(connection)
        connection.execute(
            "INSERT INTO mail (id, time, trigger, mail_type, result, error) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                line_id,
                time_text,
                trigger.value,
                mail_type.value,
                _SEND if send else _FAILED,
                error,
            ),
        )
    return MailLine(
        id=line_id,
        time=now,
        trigger=trigger,
        mail_type=mail_type,
        send=send,
        error=error,
    )


def mails(
    book: Ledger,
    *,
    trigger: domain.FaultTrigger | str | None = None,
    to: int | None = None,
) -> list[MailLine]:
    """The lines of `mail` in the order of the sequence, optionally per trigger or after an
    `id`."""
    criteria: list[str] = []
    values: list[object] = []
    if trigger is not None:
        criteria.append("trigger = ?")
        values.append(domain.FaultTrigger(trigger).value)
    if to is not None:
        criteria.append("id > ?")
        values.append(to)
    lines = _read(
        book,
        f"SELECT id, time, trigger, mail_type, result, error FROM mail{_where(criteria)} "
        "ORDER BY id",
        values,
    )
    return [
        MailLine(
            id=line_id,
            time=clock.time_fact_read(moment),
            trigger=domain.FaultTrigger(trigger_text),
            mail_type=domain.MailType(mail_type_text),
            send=result == _SEND,
            error=error,
        )
        for line_id, moment, trigger_text, mail_type_text, result, error in lines
    ]


# --- System events --------------------------------------------------------------------------


def event_enter(
    book: Ledger,
    *,
    process: domain.Process | str,
    event: domain.Event | str,
    trigger: domain.FaultTrigger | str | None = None,
    run: str | None = None,
    run_type: str | None = None,
    text: str | None = None,
) -> domain.SystemEvent:
    """Appends a system event.

    Only the fixed processes, events and triggers. A run event carries its
    run ID and no trigger, a fault event always its trigger, a refill order its text and no
    trigger.
    """
    process = domain.Process(process)
    event = domain.Event(event)
    trigger = None if trigger is None else domain.FaultTrigger(trigger)
    if event in _RUN_EVENT:
        if trigger is not None:
            raise ValueError(f"{event} has no trigger, not {trigger}")
        if not run:
            raise ValueError(f"{event} without run ID")
    elif event is domain.Event.DOSSIER_REFILL:
        if trigger is not None:
            raise ValueError(f"{event} has no trigger, not {trigger}")
        if not text:
            raise ValueError(f"{event} without text")
    elif trigger is None:
        raise ValueError(f"{event} without trigger")
    time_text, now = _now()
    with _write(book) as connection:
        event_id = _new_id(connection)
        connection.execute(
            "INSERT INTO system (id, time, process, event, trigger, run, run_type, text) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                event_id,
                time_text,
                process.value,
                event.value,
                None if trigger is None else trigger.value,
                run or None,
                run_type or None,
                text or None,
            ),
        )
    return domain.SystemEvent(
        id=event_id,
        time=now,
        process=process,
        event=event,
        trigger=trigger,
        run=run or None,
        run_type=run_type or None,
        text=text or None,
    )


def events(
    book: Ledger,
    *,
    process: domain.Process | str | None = None,
    event: domain.Event | str | None = None,
    trigger: domain.FaultTrigger | str | None = None,
    to: int | None = None,
) -> list[domain.SystemEvent]:
    """System events in the order of the sequence, optionally filtered."""
    criteria: list[str] = []
    values: list[object] = []
    if process is not None:
        criteria.append("process = ?")
        values.append(domain.Process(process).value)
    if event is not None:
        criteria.append("event = ?")
        values.append(domain.Event(event).value)
    if trigger is not None:
        criteria.append("trigger = ?")
        values.append(domain.FaultTrigger(trigger).value)
    if to is not None:
        criteria.append("id > ?")
        values.append(to)
    return _system_line(book, _where(criteria), values)


def fault_event(book: Ledger) -> list[domain.SystemEvent]:
    """All events about faults (detected, changed, over) in the order of the sequence.

    From them `fault_state.open_ones` computes the open faults; the rule is only there.
    """
    names = (
        domain.Event.FAULT_DETECT,
        domain.Event.FAULT_CHANGE,
        domain.Event.FAULT_PAST,
    )
    return _system_line(book, " WHERE event IN (?, ?, ?)", [name.value for name in names])


@dataclass(frozen=True)
class LastRun:
    """The latest started run of a run type; `finish` is `None` as long as no end is
    recorded (still running or aborted)."""

    begin: domain.SystemEvent
    finish: domain.SystemEvent | None


def last_runs(book: Ledger) -> dict[str, LastRun]:
    """Per run type the last run, the oldest first; runs without a run type do not count."""
    begin = _system_line(
        book,
        " WHERE event = ? AND run_type IS NOT NULL AND id IN (SELECT max(id) FROM system "
        "WHERE event = ? AND run_type IS NOT NULL GROUP BY run_type)",
        [domain.Event.RUN_BEGIN.value] * 2,
    )
    if not begin:
        return {}
    identifiers = [run.run for run in begin]
    ends = _system_line(
        book,
        f" WHERE event = ? AND run IN ({', '.join('?' * len(identifiers))})",
        [domain.Event.RUN_FINISH.value, *identifiers],
    )
    last_ends = {end.run: end for end in ends}  # ascending: the latest end counts
    return {str(run.run_type): LastRun(begin=run, finish=last_ends.get(run.run)) for run in begin}


def last_reading(book: Ledger, count: int) -> tuple[int, int]:
    """The last `count` finished read attempts (`read`, `depth`; result `ok`, `error` or
    `timeout`) as (read, failed); failed means `error` or `timeout`.
    Open ones and `environment` do not count; if there are fewer, all count."""
    types = (domain.AttemptType.READ, domain.AttemptType.DEPTH)
    results = (
        domain.Result.OK,
        domain.Result.ERROR,
        domain.Result.TIMEOUT,
    )
    lines = _read(
        book,
        "SELECT count(*), coalesce(sum(result != ?), 0) FROM ("
        "SELECT result FROM attempt WHERE type IN (?, ?) AND result IN (?, ?, ?) "
        "ORDER BY id DESC LIMIT ?)",
        [
            domain.Result.OK.value,
            *(kind.value for kind in types),
            *(e.value for e in results),
            count,
        ],
    )
    was_read, failed = lines[0]
    return was_read, failed


def _system_line(book: Ledger, where: str, values: Iterable[object]) -> list[domain.SystemEvent]:
    lines = _read(
        book,
        f"SELECT id, time, process, event, trigger, run, run_type, text FROM system{where} "
        "ORDER BY id",
        values,
    )
    return [
        domain.SystemEvent(
            id=event_id,
            time=clock.time_fact_read(moment),
            process=domain.Process(process_text),
            event=domain.Event(event_text),
            trigger=None if trigger_text is None else domain.FaultTrigger(trigger_text),
            run=run,
            run_type=run_type,
            text=text,
        )
        for (
            event_id,
            moment,
            process_text,
            event_text,
            trigger_text,
            run,
            run_type,
            text,
        ) in lines
    ]
