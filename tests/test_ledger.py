"""Tests for `storage.ledger`: one sequence, attempts per type, "again", system events."""

import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock
from vbkb.storage import ledger

CODE_FOLDER = Path(__file__).resolve().parent.parent
START = datetime(2026, 12, 8, 9, 55, 0)
RUN = "sweep-20261208T095500-a1b2c3"
OTHER_RUN = "poll-20261208T100000-d4e5f6"

COLUMNS = {
    "sequence": ["id"],
    "attempt": ["id", "type", "dossier_id", "run", "beginning", "end", "result", "reason"],
    "attempt_file": ["attempt_id", "rel_path", "checksum"],
    "attempt_case": ["attempt_id", "folder_name", "state"],
    "attempt_ai": ["attempt_id", "step", "inputs"],
    "once_more": ["id", "dossier_id", "time", "who", "request"],
    "system": ["id", "time", "process", "event", "trigger", "run", "run_type", "text"],
    "keyword": ["id", "checksum", "keywords", "without", "model", "date"],
    "fact": [
        "id",
        "checksum",
        "facts",
        "job",
        "full",
        "total_look_up",
        "model",
        "date",
    ],
    "mail": ["id", "time", "trigger", "mail_type", "result", "error"],
}

UNITS = {
    "read": domain.AttemptFile(rel_path="Plaene/Lageplan.pdf", checksum="aa11"),
    "case": domain.AttemptCase(folder_name="1370_Halle_Nord", state="cc33"),
    "ai": domain.AttemptAi(step=domain.AiStep.KEY_FACTS, inputs="ee55"),
}
EXTRA = {
    "read": ("attempt_file", ("Plaene/Lageplan.pdf", "aa11")),
    "case": ("attempt_case", ("1370_Halle_Nord", "cc33")),
    "ai": ("attempt_ai", ("key_facts", "ee55")),
}


# --- Helpers --------------------------------------------------------------------------------


@pytest.fixture
def log_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "log"
    folder.mkdir()
    return folder


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def book(log_folder: Path, fake_clock: FakeClock):
    open_ = ledger.open_ledger(log_folder)
    yield open_
    ledger.close(open_)


def _file(dossier_id: str = "akte-1", rel_path: str = "a.pdf", checksum: str = "p1") -> dict:
    return {
        "kind": "read",
        "dossier_id": dossier_id,
        "run": RUN,
        "unit": domain.AttemptFile(rel_path=rel_path, checksum=checksum),
    }


def _raw(path: Path, sql: str, values: tuple = ()) -> list[tuple]:
    """Reads the file around `ledger`, like a person with an SQLite tool."""
    connection = sqlite3.connect(path)
    try:
        return connection.execute(sql, values).fetchall()
    finally:
        connection.close()


def _create_raw(path: Path, *instructions: str) -> None:
    connection = sqlite3.connect(path)
    try:
        for instruction in instructions:
            connection.execute(instruction)
        connection.commit()
    finally:
        connection.close()


def _python(code: str, *arguments: str) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-c", code, *arguments],
        cwd=CODE_FOLDER,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


# --- File, location, structure --------------------------------------------------------------


def test_file_is_created_on_first_open_and_one_instance_per_path(log_folder):
    """The file is created on first open; a process holds only one connection per path."""
    path = log_folder / "ledger.sqlite"
    assert not path.exists()
    first_one = ledger.open_ledger(log_folder)
    try:
        assert path.is_file()
        assert first_one.path == path.resolve()
        assert ledger.open_ledger(log_folder) is first_one
        assert ledger.open_ledger(log_folder / ".." / "log") is first_one
        assert ledger.open_ledger(str(log_folder)) is first_one
    finally:
        ledger.close(first_one)
    second = ledger.open_ledger(log_folder)
    try:
        assert second is not first_one
    finally:
        ledger.close(second)


def test_tables_and_columns_as_in_the_format(book):
    """One table per topic, each column with exactly one meaning."""
    tables = {
        name for (name,) in _raw(book.path, "SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert tables == set(COLUMNS)
    for table, columns in COLUMNS.items():
        assert [z[1] for z in _raw(book.path, f"PRAGMA table_info({table})")] == columns


@pytest.mark.parametrize("location", [None, "", Path("log"), "log"])
def test_without_a_location_no_ledger_is_ever_created(tmp_path, monkeypatch, location):
    """Without a complete log folder there is no ledger, not even in the current directory."""
    (tmp_path / "log").mkdir()
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        ledger.open_ledger(location)
    assert not list(tmp_path.rglob("*.sqlite"))


def test_missing_log_folder_is_not_readable_and_not_created(tmp_path):
    """The log folder is one of the three locations; if it is missing, the ledger
    does not create it."""
    with pytest.raises(ledger.NotReadable, match="^Ledger"):
        ledger.open_ledger(tmp_path / "missing")
    assert not (tmp_path / "missing").exists()


def test_broken_file_is_not_readable_and_stays_unchanged(log_folder):
    """Garbage instead of a database -> own error class (environment),
    nothing overwritten."""
    path = log_folder / "ledger.sqlite"
    garbage = b"das ist keine Datenbank\n" * 200
    path.write_bytes(garbage)
    with pytest.raises(ledger.NotReadable, match="^Ledger") as error:
        ledger.open_ledger(log_folder)
    assert isinstance(error.value, domain.Environment)
    assert not isinstance(error.value, domain.RunImpossible)
    assert str(path.resolve()) in str(error.value)
    assert path.read_bytes() == garbage
    assert sorted(p.name for p in log_folder.iterdir()) == ["ledger.sqlite"]
    with pytest.raises(ledger.NotReadable):
        ledger.open_ledger(log_folder)
    assert path.read_bytes() == garbage


@pytest.mark.parametrize(
    "instruction",
    [
        "CREATE TABLE attempt (id INTEGER PRIMARY KEY, type TEXT, core TEXT, file TEXT, "
        "state TEXT, result TEXT)",
        "CREATE TABLE system (id INTEGER PRIMARY KEY, time TEXT NOT NULL, process TEXT NOT NULL, "
        "event TEXT NOT NULL, trigger TEXT, run TEXT, text TEXT)",
        "CREATE TABLE sequence (id TEXT PRIMARY KEY)",
        "CREATE TABLE attempt_ai (attempt_id INTEGER PRIMARY KEY, step TEXT, input TEXT)",
    ],
    ids=["attempt_old_ones_pforte", "system_without_run_type", "sequence_other_kind", "ai_rename"],
)
def test_table_with_wrong_structure_is_not_readable(log_folder, instruction):
    """A database with a different table structure is equally not readable, checked per table."""
    path = log_folder / "ledger.sqlite"
    _create_raw(path, instruction)
    beforehand = path.read_bytes()
    with pytest.raises(ledger.NotReadable, match="^Ledger"):
        ledger.open_ledger(log_folder)
    assert path.read_bytes() == beforehand


def test_foreign_table_does_not_interfere(log_folder):
    """Other tables (later topics) stay untouched; the ledger's own tables are added."""
    path = log_folder / "ledger.sqlite"
    _create_raw(path, "CREATE TABLE different (id INTEGER PRIMARY KEY, value TEXT)")
    book = ledger.open_ledger(log_folder)
    try:
        assert ledger.attempts(book) == []
    finally:
        ledger.close(book)
    assert _raw(path, "SELECT count(*) FROM different") == [(0,)]


# --- Extension point: add-on types with their own table -------------------------------------

EXAMPLE = domain.AddonType(name="example", addon="example_addon", fields=("sender", "message"))


def _tables(path: Path) -> set[str]:
    return {name for (name,) in _raw(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_addon_type_gets_its_own_table(log_folder):
    """A registered add-on type gets `addon_<type>`: attempt and one column per field."""
    book = ledger.open_ledger(log_folder, addons=[EXAMPLE])
    try:
        assert "addon_example" in _tables(book.path)
        columns = _raw(book.path, "PRAGMA table_info(addon_example)")
        assert [z[1] for z in columns] == ["attempt_id", "sender", "message"]
    finally:
        ledger.close(book)


def test_without_add_ons_no_addon_table(log_folder):
    """The core runs without add-ons: there are only its own tables."""
    book = ledger.open_ledger(log_folder)
    try:
        assert not {t for t in _tables(book.path) if t.startswith("addon_")}
    finally:
        ledger.close(book)


def test_addon_is_added_on_next_open(log_folder):
    """An add-on switched on later gets its table on the next open."""
    book = ledger.open_ledger(log_folder)
    try:
        assert ledger.open_ledger(log_folder, addons=[EXAMPLE]) is book
        assert "addon_example" in _tables(book.path)
    finally:
        ledger.close(book)


@pytest.mark.parametrize(
    "addon_type",
    [
        domain.AddonType(name="Gross", addon="p", fields=("a",)),
        domain.AddonType(name="mit-strich", addon="p", fields=("a",)),
        domain.AddonType(name="x; DROP TABLE attempt", addon="p", fields=("a",)),
        domain.AddonType(name="ok", addon="p", fields=("a b",)),
        domain.AddonType(name="ok", addon="p", fields=()),
        domain.AddonType(name="ok", addon="p", fields=("a", "a")),
        domain.AddonType(name="ok", addon="p", fields=("attempt_id",)),
        domain.AddonType(name="read", addon="p", fields=("a",)),
        domain.AddonType(name="ai", addon="p", fields=("a",)),
    ],
    ids=[
        "large",
        "strich",
        "sql",
        "field_empty_char",
        "without_fields",
        "field_duplicate",
        "field_attempt_id",
        "core_type_read",
        "core_type_ai",
    ],
)
def test_invalid_addon_type_is_rejected(log_folder, addon_type):
    """Names only from lowercase letters, digits and `_`; no clash with the core."""
    with pytest.raises(ValueError, match="Add-on type"):
        ledger.open_ledger(log_folder, addons=[addon_type])
    assert not (log_folder / "ledger.sqlite").exists() or "addon_" not in str(
        _tables(log_folder / "ledger.sqlite")
    )


def test_duplicate_addon_type_is_rejected(log_folder):
    secondary = domain.AddonType(name="example", addon="different", fields=("a",))
    with pytest.raises(ValueError, match="Add-on type"):
        ledger.open_ledger(log_folder, addons=[EXAMPLE, secondary])


def test_addon_table_with_different_structure_is_not_readable(log_folder):
    """As with the core tables: a different structure means not readable, the file stays."""
    path = log_folder / "ledger.sqlite"
    ledger.close(ledger.open_ledger(log_folder))
    _create_raw(path, "CREATE TABLE addon_example (attempt_id INTEGER PRIMARY KEY, x TEXT)")
    beforehand = path.read_bytes()
    with pytest.raises(ledger.NotReadable, match="addon_example"):
        ledger.open_ledger(log_folder, addons=[EXAMPLE])
    assert path.read_bytes() == beforehand


def test_rejected_addon_type_stays_unregistered(log_folder, fake_clock):
    """If the check of its table fails on a later open, the add-on type is not registered:
    the core's attempts remain readable."""
    book = ledger.open_ledger(log_folder)
    try:
        attempt = ledger.attempt_begin(
            book,
            kind=domain.AttemptType.READ,
            dossier_id="0123456789ab",
            run=RUN,
            unit=domain.AttemptFile(rel_path="a.txt", checksum="a" * 64),
        )
        _create_raw(
            book.path, "CREATE TABLE addon_example (attempt_id INTEGER PRIMARY KEY, x TEXT)"
        )
        with pytest.raises(ledger.NotReadable, match="addon_example"):
            ledger.open_ledger(log_folder, addons=[EXAMPLE])
        assert book.addons == {}
        assert ledger.attempts(book) == [attempt]
    finally:
        ledger.close(book)


@pytest.mark.parametrize("field", ["age", "index", "order", "select", "group"])
def test_field_names_may_be_sql_keywords(log_folder, fake_clock, field):
    """Fields and columns of an add-on are arbitrary names of lowercase letters, digits and `_`
    - even words that mean something in SQL."""
    kind = domain.AddonType(name="word", addon="example_addon", fields=(field,))
    table = domain.AddonTable(name="word_lines", addon="example_addon", columns=(field,))
    book = ledger.open_ledger(log_folder, addons=[kind], tables=[table])
    try:
        unit = domain.AttemptAddon(values=((field, "w"),))
        attempt = ledger.attempt_begin(book, kind="word", dossier_id=None, run=RUN, unit=unit)
        assert ledger.attempts(book, types=["word"]) == [attempt]
        line = ledger.addon_line_enter(book, table, {field: "z"})
        assert ledger.addon_lines(book, table) == [line]
        ledger.close(book)
        book = ledger.open_ledger(log_folder, addons=[kind], tables=[table])
        assert ledger.attempts(book, types=["word"]) == [attempt]
    finally:
        ledger.close(book)


WITH_DOSSIER = domain.AddonType(
    name="with_dossier", addon="example_addon", fields=("source",), with_dossier=True
)


def _addon_unit(sender: str = "platz-1", message: str = "n-7") -> domain.AttemptAddon:
    return domain.AttemptAddon(values=(("sender", sender), ("message", message)))


@pytest.fixture
def addon_ledger(log_folder: Path, fake_clock: FakeClock):
    open_ = ledger.open_ledger(log_folder, addons=[EXAMPLE, WITH_DOSSIER])
    yield open_
    ledger.close(open_)


def test_addon_attempt_write_and_read(addon_ledger, fake_clock):
    """An attempt of an add-on type is stored in `attempt` and in `addon_<type>` and reads back."""
    attempt = ledger.attempt_begin(
        addon_ledger, kind="example", dossier_id=None, run=RUN, unit=_addon_unit()
    )
    assert attempt.type == "example"
    assert attempt.unit == _addon_unit()
    assert _raw(addon_ledger.path, "SELECT * FROM addon_example") == [
        (attempt.id, "platz-1", "n-7")
    ]
    assert ledger.attempts(addon_ledger) == [attempt]
    fake_clock.before_places(timedelta(seconds=3))
    assert ledger.attempt_finish(addon_ledger, attempt.id, "ok")
    (was_read,) = ledger.attempts(addon_ledger, types=["example"])
    assert was_read.result is domain.Result.OK
    assert was_read.unit == _addon_unit()


def test_addon_unit_in_the_order_of_the_fields(addon_ledger):
    """The values may come in any order; they are read in the order of the fields."""
    rotated = domain.AttemptAddon(values=(("message", "n-7"), ("sender", "platz-1")))
    attempt = ledger.attempt_begin(
        addon_ledger, kind="example", dossier_id=None, run=RUN, unit=rotated
    )
    assert attempt.unit == _addon_unit()
    assert ledger.attempts(addon_ledger)[0].unit == _addon_unit()


def test_addon_type_with_dossier(addon_ledger):
    """`with_dossier` says whether an attempt of the type has a dossier; otherwise the dossier
    is empty."""
    unit = domain.AttemptAddon(values=(("source", "q1"),))
    attempt = ledger.attempt_begin(
        addon_ledger, kind="with_dossier", dossier_id="akte-1", run=RUN, unit=unit
    )
    assert ledger.attempts(addon_ledger, dossier_id="akte-1") == [attempt]
    with pytest.raises(ValueError, match="dossier ID"):
        ledger.attempt_begin(addon_ledger, kind="with_dossier", dossier_id=None, run=RUN, unit=unit)
    with pytest.raises(ValueError, match="has no dossier"):
        ledger.attempt_begin(
            addon_ledger, kind="example", dossier_id="akte-1", run=RUN, unit=_addon_unit()
        )


@pytest.mark.parametrize(
    "values",
    [
        (("sender", "platz-1"),),
        (("sender", "platz-1"), ("message", "n-7"), ("more", "x")),
        (("sender", "platz-1"), ("sender", "platz-2")),
        (("sender", "platz-1"), ("message", None)),
    ],
    ids=["field_missing", "field_too_viel", "field_duplicate", "value_empty"],
)
def test_addon_unit_must_match_the_fields(addon_ledger, values):
    """Exactly one text per field of the add-on type; otherwise `ValueError` and nothing written."""
    with pytest.raises(ValueError, match="example"):
        ledger.attempt_begin(
            addon_ledger,
            kind="example",
            dossier_id=None,
            run=RUN,
            unit=domain.AttemptAddon(values=values),
        )
    assert _raw(addon_ledger.path, "SELECT count(*) FROM attempt") == [(0,)]


def test_unit_and_type_must_match(addon_ledger):
    """An add-on unit on a core type and vice versa is a `ValueError`."""
    with pytest.raises(ValueError, match="does not match"):
        ledger.attempt_begin(
            addon_ledger, kind="read", dossier_id="akte-1", run=RUN, unit=_addon_unit()
        )
    with pytest.raises(ValueError, match="does not match"):
        ledger.attempt_begin(
            addon_ledger,
            kind="example",
            dossier_id=None,
            run=RUN,
            unit=domain.AttemptFile(rel_path="a.pdf", checksum="p1"),
        )


def test_unregistered_addon_type_is_unknown(book):
    """Without registration the type does not exist: writing and filtering are a `ValueError`."""
    with pytest.raises(ValueError):
        ledger.attempt_begin(book, kind="example", dossier_id=None, run=RUN, unit=_addon_unit())
    with pytest.raises(ValueError):
        ledger.attempts(book, types=["example"])


def test_switched_off_addon_rows_stay_and_are_skipped(log_folder, fake_clock):
    """A switched-off add-on: its rows stay in the file, reading skips them;
    once switched on they are back."""
    book = ledger.open_ledger(log_folder, addons=[EXAMPLE])
    addon_attempt = ledger.attempt_begin(
        book, kind="example", dossier_id=None, run=RUN, unit=_addon_unit()
    )
    core_attempt = ledger.attempt_begin(book, **_file())
    ledger.close(book)

    without = ledger.open_ledger(log_folder)
    try:
        assert ledger.attempts(without) == [core_attempt]
        assert _raw(without.path, "SELECT count(*) FROM addon_example") == [(1,)]
    finally:
        ledger.close(without)

    again = ledger.open_ledger(log_folder, addons=[EXAMPLE])
    try:
        assert ledger.attempts(again) == [addon_attempt, core_attempt]
    finally:
        ledger.close(again)


def test_filter_by_types_mixes_core_and_addon(addon_ledger):
    addon_attempt = ledger.attempt_begin(
        addon_ledger, kind="example", dossier_id=None, run=RUN, unit=_addon_unit()
    )
    core_attempt = ledger.attempt_begin(addon_ledger, **_file())
    assert ledger.attempts(addon_ledger, types=["read", "example"]) == [addon_attempt, core_attempt]
    assert ledger.attempts(addon_ledger, types=["read"]) == [core_attempt]
    assert ledger.attempts(addon_ledger, types=["with_dossier"]) == []


# --- Extension point: tables without attempt ------------------------------------------------

COUNTER = domain.AddonTable(
    name="example_counter", addon="example_addon", columns=("time", "quantity", "note")
)


@pytest.fixture
def table_ledger(log_folder: Path, fake_clock: FakeClock):
    open_ = ledger.open_ledger(log_folder, addons=[EXAMPLE], tables=[COUNTER])
    yield open_
    ledger.close(open_)


def test_addon_table_gets_its_own_table(log_folder):
    """A table without attempt is called `addon_<name>`: `id` and one text per column."""
    book = ledger.open_ledger(log_folder, tables=[COUNTER])
    try:
        columns = _raw(book.path, "PRAGMA table_info(addon_example_counter)")
        assert [(z[1], z[2], z[3], z[5]) for z in columns] == [
            ("id", "INTEGER", 0, 1),
            ("time", "TEXT", 0, 0),
            ("quantity", "TEXT", 0, 0),
            ("note", "TEXT", 0, 0),
        ]
        assert ledger.attempts(book) == []
    finally:
        ledger.close(book)


def test_without_tables_only_those_of_the_core(log_folder):
    book = ledger.open_ledger(log_folder)
    try:
        assert "addon_example_counter" not in _tables(book.path)
        with pytest.raises(ValueError, match="example_counter"):
            ledger.addon_line_enter(book, COUNTER, {"time": "x"})
        with pytest.raises(ValueError, match="example_counter"):
            ledger.addon_lines(book, "example_counter")
    finally:
        ledger.close(book)


def test_addon_line_write_and_read_with_id_from_the_sequence(table_ledger):
    """The line takes its `id` from the one sequence, shared with the attempts; empty columns
    stay empty; read in the order of the columns."""
    beforehand = ledger.attempt_begin(table_ledger, **_file())
    line = ledger.addon_line_enter(
        table_ledger, COUNTER, {"quantity": "12", "time": "2026-12-08T09:55:00"}
    )
    afterwards = ledger.attempt_begin(table_ledger, **_file(rel_path="b.pdf"))
    assert beforehand.id < line.id < afterwards.id
    assert line.values == (("time", "2026-12-08T09:55:00"), ("quantity", "12"), ("note", None))
    assert ledger.addon_lines(table_ledger, COUNTER) == [line]
    assert ledger.addon_lines(table_ledger, "example_counter") == [line]
    assert _raw(table_ledger.path, "SELECT * FROM addon_example_counter") == [
        (line.id, "2026-12-08T09:55:00", "12", None)
    ]


def test_addon_lines_by_one_id(table_ledger):
    first = ledger.addon_line_enter(table_ledger, COUNTER, {"quantity": "1"})
    secondary = ledger.addon_line_enter(table_ledger, COUNTER, {"quantity": "2"})
    assert ledger.addon_lines(table_ledger, COUNTER) == [first, secondary]
    assert ledger.addon_lines(table_ledger, COUNTER, to=first.id) == [secondary]


@pytest.mark.parametrize(
    "values",
    [{"unknown": "x"}, {"quantity": 12}, {"quantity": b"12"}],
    ids=["column_unknown", "figure_instead_text", "bytes"],
)
def test_addon_line_must_match_the_columns(table_ledger, values):
    """Only columns of the table, only texts or empty; otherwise `ValueError`, nothing written."""
    with pytest.raises(ValueError, match="example_counter"):
        ledger.addon_line_enter(table_ledger, COUNTER, values)
    assert _raw(table_ledger.path, "SELECT count(*) FROM addon_example_counter") == [(0,)]


def test_table_only_as_registered(table_ledger):
    different = domain.AddonTable(name="example_counter", addon="example_addon", columns=("x",))
    with pytest.raises(ValueError, match="example_counter"):
        ledger.addon_line_enter(table_ledger, different, {"x": "1"})


@pytest.mark.parametrize(
    "table",
    [
        domain.AddonTable(name="Gross", addon="p", columns=("a",)),
        domain.AddonTable(name="x; DROP TABLE attempt", addon="p", columns=("a",)),
        domain.AddonTable(name="ok", addon="p", columns=("a b",)),
        domain.AddonTable(name="ok", addon="p", columns=()),
        domain.AddonTable(name="ok", addon="p", columns=("a", "a")),
        domain.AddonTable(name="ok", addon="p", columns=("id",)),
        domain.AddonTable(name="example", addon="p", columns=("a",)),
    ],
    ids=[
        "large",
        "sql",
        "column_empty_char",
        "without_columns",
        "duplicate",
        "id",
        "like_addon_type",
    ],
)
def test_invalid_addon_table_is_rejected(log_folder, table):
    """Names as for add-on types; `id` belongs to the sequence; no name twice under `addon_`."""
    with pytest.raises(ValueError, match="Add-on table"):
        ledger.open_ledger(log_folder, addons=[EXAMPLE], tables=[table])
    assert not (log_folder / "ledger.sqlite").exists()


def test_addon_table_duplicate_or_against_later_addon_type(log_folder):
    """Also across two opens: a name under `addon_` belongs to exactly one registration."""
    with pytest.raises(ValueError, match="Add-on table"):
        ledger.open_ledger(log_folder, tables=[COUNTER, COUNTER])
    book = ledger.open_ledger(log_folder, tables=[COUNTER])
    try:
        assert ledger.open_ledger(log_folder, tables=[COUNTER]) is book
        same_name = domain.AddonType(name="example_counter", addon="p", fields=("a",))
        with pytest.raises(ValueError, match="example_counter"):
            ledger.open_ledger(log_folder, addons=[same_name])
        different = domain.AddonTable(name="example_counter", addon="p", columns=("a",))
        with pytest.raises(ValueError, match="example_counter"):
            ledger.open_ledger(log_folder, tables=[different])
    finally:
        ledger.close(book)


def test_addon_table_with_different_structure_is_not_readable_without_attempt(log_folder):
    """Checked like the core tables: a different structure means not readable, the file stays."""
    path = log_folder / "ledger.sqlite"
    ledger.close(ledger.open_ledger(log_folder))
    _create_raw(path, "CREATE TABLE addon_example_counter (id INTEGER PRIMARY KEY, time TEXT)")
    beforehand = path.read_bytes()
    with pytest.raises(ledger.NotReadable, match="addon_example_counter"):
        ledger.open_ledger(log_folder, tables=[COUNTER])
    assert path.read_bytes() == beforehand


def test_deregistered_table_stays_in_the_file(log_folder, fake_clock):
    """A connector that was not chosen: its rows stay, without registration nothing is read."""
    book = ledger.open_ledger(log_folder, tables=[COUNTER])
    line = ledger.addon_line_enter(book, COUNTER, {"quantity": "5"})
    ledger.close(book)
    without = ledger.open_ledger(log_folder)
    try:
        assert _raw(without.path, "SELECT count(*) FROM addon_example_counter") == [(1,)]
        with pytest.raises(ValueError):
            ledger.addon_lines(without, COUNTER)
    finally:
        ledger.close(without)
    again = ledger.open_ledger(log_folder, tables=[COUNTER])
    try:
        assert ledger.addon_lines(again, COUNTER) == [line]
    finally:
        ledger.close(again)


def test_old_ledger_is_never_read(log_folder):
    """New name; an old `_ledger.sqlite` next to it is neither read nor touched."""
    old = log_folder / "_ledger.sqlite"
    old.write_bytes(b"alter Inhalt")
    book = ledger.open_ledger(log_folder)
    try:
        assert ledger.attempts(book) == []
        assert book.path.name == "ledger.sqlite"
    finally:
        ledger.close(book)
    assert old.read_bytes() == b"alter Inhalt"


def test_reading_does_not_change_the_file(book):
    """Idle and hits in the text cache: opening and reading writes nothing, the file stays."""
    ledger.attempt_begin(book, **_file())
    beforehand = book.path.read_bytes()
    assert ledger.open_ledger(book.path.parent) is book
    ledger.attempts(book)
    ledger.events(book)
    ledger.once_more_lines(book)
    assert book.path.read_bytes() == beforehand


CHECKSUM_INDEX = "attempt_file_checksum"


def _indexes(path: Path) -> set[str]:
    return {name for (name,) in _raw(path, "SELECT name FROM sqlite_master WHERE type = 'index'")}


def _all_lines(path: Path) -> dict[str, list[tuple]]:
    return {table: _raw(path, f"SELECT * FROM {table} ORDER BY 1") for table in COLUMNS}


def test_missing_index_is_added_on_open_and_the_lines_stay(filled):
    """A ledger from before the index has all tables; opening it is enough."""
    _create_raw(filled, f"DROP INDEX IF EXISTS {CHECKSUM_INDEX}")
    beforehand = _all_lines(filled)
    assert beforehand["attempt_file"]
    book = ledger.open_ledger(filled.parent)
    try:
        assert CHECKSUM_INDEX in _indexes(filled)
        assert _all_lines(filled) == beforehand
        assert [a.unit.checksum for a in ledger.attempts(book, checksums=["p1"])] == ["p1"]
    finally:
        ledger.close(book)


def test_second_open_after_the_index_writes_nothing(filled):
    _create_raw(filled, f"DROP INDEX IF EXISTS {CHECKSUM_INDEX}")
    ledger.close(ledger.open_ledger(filled.parent))
    assert CHECKSUM_INDEX in _indexes(filled)
    beforehand = filled.read_bytes()
    book = ledger.open_ledger(filled.parent)
    try:
        asked: list[str] = []
        book._connection.set_trace_callback(asked.append)
        assert ledger.open_ledger(filled.parent) is book
        assert asked
        assert not [sql for sql in asked if sql.startswith(("BEGIN", "CREATE"))]
    finally:
        ledger.close(book)
    assert filled.read_bytes() == beforehand


def test_only_the_one_file_in_the_log_folder(book):
    """No memory next to the log: after all kinds of rows only `ledger.sqlite` lies there."""
    attempt = ledger.attempt_begin(book, **_file())
    ledger.attempt_finish(book, attempt.id, "error", "UnitError: broken")
    ledger.once_more_enter(book, dossier_id="akte-1", who="von Hand")
    ledger.event_enter(
        book,
        process="service",
        event="fault_detect",
        trigger="precheck",
        text="Laufwerk P fehlt",
    )
    assert sorted(p.name for p in book.path.parent.iterdir()) == ["ledger.sqlite"]


# --- Opening read-only -----------------------------------------------------------------------


@pytest.fixture
def filled(log_folder):
    """A ledger with one attempt that nobody holds open, like after the end of the service."""
    book = ledger.open_ledger(log_folder)
    ledger.attempt_begin(book, **_file())
    ledger.close(book)
    return log_folder / ledger.FILE_NAME


def test_read_only_reads_without_the_service_and_leaves_no_trace(filled):
    beforehand = filled.read_bytes()
    book = ledger.open_read_only(filled.parent)
    assert [attempt.dossier_id for attempt in ledger.attempts(book)] == ["akte-1"]
    assert [path.name for path in filled.parent.iterdir()] == [ledger.FILE_NAME]
    ledger.close(book)
    assert filled.read_bytes() == beforehand
    filled.rename(filled.with_name("elsewhere"))  # nothing holds the file


def test_read_only_reads_a_ledger_without_the_index(filled):
    """Looking does not fail because of the missing index and does not create it."""
    _create_raw(filled, f"DROP INDEX IF EXISTS {CHECKSUM_INDEX}")
    beforehand = filled.read_bytes()
    book = ledger.open_read_only(filled.parent)
    try:
        assert [a.unit.checksum for a in ledger.attempts(book, checksums=["p1"])] == ["p1"]
        assert ledger.attempts(book, checksums=["p2"]) == []
    finally:
        ledger.close(book)
    assert filled.read_bytes() == beforehand


def test_read_only_never_writes(filled):
    book = ledger.open_read_only(filled.parent)
    try:
        with pytest.raises(ledger.NotReadable, match="readonly"):
            ledger.attempt_begin(book, **_file())
    finally:
        ledger.close(book)


def test_read_only_is_a_connection_of_its_own(filled):
    """The shared connection of the process stays open and writable."""
    shared = ledger.open_ledger(filled.parent)
    try:
        own = ledger.open_read_only(filled.parent)
        assert own is not shared
        ledger.close(own)
        ledger.attempt_begin(shared, **_file())
    finally:
        ledger.close(shared)


@pytest.mark.parametrize("content", [b"", b"no database" * 90])
def test_read_only_of_an_empty_or_broken_file_is_not_readable(log_folder, content):
    path = log_folder / ledger.FILE_NAME
    path.write_bytes(content)
    with pytest.raises(ledger.NotReadable):
        ledger.open_read_only(log_folder)
    assert path.read_bytes() == content


def test_read_only_names_a_missing_table_and_does_not_create_it(filled):
    _create_raw(filled, "DROP TABLE once_more")
    beforehand = filled.read_bytes()
    with pytest.raises(ledger.NotReadable, match="once_more"):
        ledger.open_read_only(filled.parent)
    assert filled.read_bytes() == beforehand


def test_read_only_does_not_create_a_missing_file(log_folder):
    with pytest.raises(ledger.NotReadable):
        ledger.open_read_only(log_folder)
    assert list(log_folder.iterdir()) == []


def test_read_only_finds_a_folder_with_special_characters(tmp_path):
    folder = tmp_path / "log #1 %41 ü"
    folder.mkdir()
    ledger.close(ledger.open_ledger(folder))
    ledger.close(ledger.open_read_only(folder))


def _with_lines(path, *notes):
    """The ledger with the table `COUNTER` and one line per note."""
    book = ledger.open_ledger(path.parent, tables=[COUNTER])
    for note in notes:
        ledger.addon_line_enter(book, COUNTER, {"note": note})
    ledger.close(book)


def test_read_only_reads_a_registered_table(filled):
    _with_lines(filled, "a", "b")
    beforehand = filled.read_bytes()
    book = ledger.open_read_only(filled.parent, tables=[COUNTER])
    try:
        lines = [dict(line.values)["note"] for line in ledger.addon_lines(book, COUNTER)]
        last = ledger.last_addon_line(book, COUNTER)
    finally:
        ledger.close(book)
    assert lines == ["a", "b"] and dict(last.values)["note"] == "b"
    assert filled.read_bytes() == beforehand


def test_read_only_takes_a_table_that_is_not_there_yet_as_empty(filled):
    """The package is switched on, but nothing has opened the ledger with it since."""
    beforehand = filled.read_bytes()
    book = ledger.open_read_only(filled.parent, tables=[COUNTER])
    try:
        assert ledger.addon_lines(book, COUNTER) == []
        assert ledger.last_addon_line(book, COUNTER) is None
    finally:
        ledger.close(book)
    assert filled.read_bytes() == beforehand


def test_read_only_refuses_a_registered_table_of_another_structure(filled):
    _create_raw(filled, "CREATE TABLE addon_example_counter (id INTEGER PRIMARY KEY, x TEXT)")
    beforehand = filled.read_bytes()
    with pytest.raises(ledger.NotReadable, match="addon_example_counter"):
        ledger.open_read_only(filled.parent, tables=[COUNTER])
    assert filled.read_bytes() == beforehand


@pytest.mark.parametrize("empty", [True, False])
def test_read_only_takes_an_incomplete_ledger_only_on_request(filled, empty):
    """For whoever needs only its own table: missing tables of the core are no obstacle then, and
    still nothing is created. A table of another structure stays one."""
    if empty:
        filled.write_bytes(b"")
    else:
        _with_lines(filled, "a")
        _create_raw(filled, "DROP TABLE once_more")
    beforehand = filled.read_bytes()
    with pytest.raises(ledger.NotReadable, match="missing tables"):
        ledger.open_read_only(filled.parent, tables=[COUNTER])
    book = ledger.open_read_only(filled.parent, tables=[COUNTER], incomplete=True)
    try:
        assert len(ledger.addon_lines(book, COUNTER)) == (0 if empty else 1)
    finally:
        ledger.close(book)
    assert filled.read_bytes() == beforehand
    _create_raw(filled, "CREATE TABLE once_more (x)")
    with pytest.raises(ledger.NotReadable, match="different structure"):
        ledger.open_read_only(filled.parent, tables=[COUNTER], incomplete=True)


def test_read_only_refuses_an_invalid_registration(filled):
    invalid = domain.AddonTable(name="Gross", addon="p", columns=("a",))
    with pytest.raises(ValueError, match="Gross"):
        ledger.open_read_only(filled.parent, tables=[invalid])


def test_read_only_waits_until_a_short_lock_is_gone(filled, monkeypatch):
    book = ledger.open_read_only(filled.parent)
    other = sqlite3.connect(filled, isolation_level=None)
    monkeypatch.setattr(clock, "sleep", lambda seconds: other.execute("ROLLBACK"))
    try:
        other.execute("BEGIN EXCLUSIVE")
        assert len(ledger.attempts(book)) == 1
    finally:
        other.close()
        ledger.close(book)


def test_read_only_waits_only_once_in_total(filled):
    """The wait holds for all queries together, not anew for each."""
    book = ledger.open_read_only(filled.parent, wait_s=0.5)
    other = sqlite3.connect(filled, isolation_level=None)
    try:
        other.execute("BEGIN EXCLUSIVE")
        begin = time.perf_counter()
        for _ in range(4):
            with pytest.raises(ledger.NotReadable, match="locked"):
                ledger.attempts(book)
        assert 0.3 < time.perf_counter() - begin < 1.2
    finally:
        other.close()
        ledger.close(book)


# --- Attempts -------------------------------------------------------------------------------


BEGIN_AND_DIES = """
import os
import sys
from pathlib import Path
from vbkb import domain
from vbkb.storage import ledger
book = ledger.open_ledger(Path(sys.argv[1]))
ledger.attempt_begin(
    book,
    kind="read",
    dossier_id="akte-1",
    run="sweep-20261208T095500-a1b2c3",
    unit=domain.AttemptFile(rel_path="Plan.pdf", checksum="abc"),
)
os._exit(3)
"""


def test_start_is_on_disk_before_the_work(log_folder):
    """The start is firmly on disk before work begins: if the process dies afterwards,
    the attempt stands open (this is how a crash is counted)."""
    process = _python(BEGIN_AND_DIES, str(log_folder))
    _, error = process.communicate(timeout=60)
    assert process.returncode == 3, error
    book = ledger.open_ledger(log_folder)
    try:
        (attempt,) = ledger.attempts(book)
    finally:
        ledger.close(book)
    assert attempt.type is domain.AttemptType.READ
    assert attempt.dossier_id == "akte-1"
    assert attempt.unit == domain.AttemptFile(rel_path="Plan.pdf", checksum="abc")
    assert (attempt.end, attempt.result, attempt.reason) == (None, None, None)


@pytest.mark.parametrize("kind", list(UNITS))
def test_start_per_type_with_its_own_extra_table(book, kind):
    """Each type writes its unit into its extra table with the same `id`; end empty."""
    dossier_id = "akte-1"
    attempt = ledger.attempt_begin(
        book, kind=kind, dossier_id=dossier_id, run=RUN, unit=UNITS[kind]
    )
    assert attempt == domain.Attempt(
        id=attempt.id,
        type=domain.AttemptType(kind),
        dossier_id=dossier_id,
        run=RUN,
        beginning=START,
        unit=UNITS[kind],
    )
    assert ledger.attempts(book) == [attempt]
    table, values = EXTRA[kind]
    for other in {z for z, _ in EXTRA.values()}:
        lines = _raw(book.path, f"SELECT * FROM {other}")
        assert lines == ([(attempt.id, *values)] if other == table else [])
    assert _raw(book.path, "SELECT * FROM attempt") == [
        (attempt.id, kind, dossier_id, RUN, "2026-12-08T09:55:00", None, None, None)
    ]


@pytest.mark.parametrize(
    ("kind", "unit"),
    [
        ("read", UNITS["case"]),
        ("case", UNITS["read"]),
        ("ai", UNITS["read"]),
        ("read", UNITS["ai"]),
        ("ai", domain.AttemptAi(step="raten", inputs="x")),
    ],
)
def test_unit_must_match_the_type(book, kind, unit):
    """A unit that does not match the type is rejected; nothing is written."""
    with pytest.raises(ValueError):
        ledger.attempt_begin(book, kind=kind, dossier_id="akte-1", run=RUN, unit=unit)
    assert ledger.attempts(book) == []
    assert _raw(book.path, "SELECT count(*) FROM sequence") == [(0,)]


@pytest.mark.parametrize(
    ("kind", "dossier_id"),
    [("read", None), ("read", ""), ("ai", None), ("case", None)],
)
def test_core_types_need_a_dossier(book, kind, dossier_id):
    with pytest.raises(ValueError):
        ledger.attempt_begin(book, kind=kind, dossier_id=dossier_id, run=RUN, unit=UNITS[kind])
    assert ledger.attempts(book) == []


@pytest.mark.parametrize("kind", ["raten", "", "Lesen"])
def test_unknown_type_raises(book, kind):
    with pytest.raises(ValueError):
        ledger.attempt_begin(book, kind=kind, dossier_id="akte-1", run=RUN, unit=UNITS["read"])
    assert ledger.attempts(book) == []


def test_without_run_id_raises(book):
    with pytest.raises(ValueError):
        ledger.attempt_begin(book, **{**_file(), "run": ""})
    assert ledger.attempts(book) == []


def test_result_is_added_exactly_once(book, fake_clock):
    """The result stands exactly once; a second addition changes nothing."""
    attempt = ledger.attempt_begin(book, **_file())
    fake_clock.before_places(timedelta(minutes=2))
    assert ledger.attempt_finish(book, attempt.id, "error", "UnitError: broken") is True
    fake_clock.before_places(timedelta(minutes=2))
    assert ledger.attempt_finish(book, attempt.id, domain.Result.OK) is False
    (was_read,) = ledger.attempts(book)
    assert was_read.end == START + timedelta(minutes=2)
    assert was_read.result is domain.Result.ERROR
    assert was_read.reason == "UnitError: broken"
    assert was_read.beginning == START


def test_result_without_reason_is_empty(book):
    attempt = ledger.attempt_begin(book, **_file())
    assert ledger.attempt_finish(book, attempt.id, "ok", "")
    (was_read,) = ledger.attempts(book)
    assert (was_read.result, was_read.reason) == (domain.Result.OK, None)


@pytest.mark.parametrize("result", ["quatsch", "", None, "OK", "abgebrochen"])
def test_unknown_result_raises(book, result):
    """Only `ok`, `error`, `timeout`, `environment`; otherwise the attempt stays open."""
    attempt = ledger.attempt_begin(book, **_file())
    with pytest.raises(ValueError):
        ledger.attempt_finish(book, attempt.id, result)
    assert ledger.attempts(book) == [attempt]


def test_ending_an_unknown_attempt_raises(book):
    with pytest.raises(ValueError):
        ledger.attempt_finish(book, 4711, "ok")


def test_one_sequence_for_all_tables(book):
    """All tables take their `id` from one sequence; "after" means a higher `id`."""
    first = ledger.attempt_begin(book, **_file())
    event = ledger.event_enter(book, process="hand", event="run_begin", run=RUN, run_type="case")
    once_more = ledger.once_more_enter(book, dossier_id="akte-1", who="von Hand")
    second = ledger.attempt_begin(book, **_file())
    ledger.attempt_finish(book, first.id, "ok")
    ids = [first.id, event.id, once_more.id, second.id]
    assert ids == sorted(ids) and len(set(ids)) == 4
    assert [i for (i,) in _raw(book.path, "SELECT id FROM sequence ORDER BY id")] == ids


def test_again_appends_and_deletes_nothing(book, fake_clock):
    """ "Again" appends a line; what comes after it starts at zero, the attempts before it
    and other dossiers stay untouched (timeout, AI and case alike)."""
    old = []
    for kind, dossier_id in (("read", "akte-1"), ("ai", "akte-1"), ("case", "akte-1")):
        for _ in range(2):
            attempt = ledger.attempt_begin(
                book, kind=kind, dossier_id=dossier_id, run=RUN, unit=UNITS[kind]
            )
            ledger.attempt_finish(book, attempt.id, "timeout", "zu lange")
            old.append(attempt.id)
    foreign = ledger.attempt_begin(book, **_file(dossier_id="akte-2"))
    ledger.attempt_finish(book, foreign.id, "error", "broken")
    fake_clock.before_places(timedelta(minutes=5))

    once_more = ledger.once_more_enter(
        book, dossier_id="akte-1", who="PC-07", request="2026-12-08_1001_PC-07.json"
    )

    assert once_more == domain.OnceMore(
        id=once_more.id,
        dossier_id="akte-1",
        time=START + timedelta(minutes=5),
        who="PC-07",
        request="2026-12-08_1001_PC-07.json",
    )
    assert once_more.id > max([*old, foreign.id])
    assert [v.id for v in ledger.attempts(book, dossier_id="akte-1")] == old
    assert ledger.attempts(book, dossier_id="akte-1", to=once_more.id) == []
    assert [v.id for v in ledger.attempts(book, dossier_id="akte-2")] == [foreign.id]
    assert ledger.once_more_lines(book, dossier_id="akte-2") == []

    new = ledger.attempt_begin(
        book, kind="ai", dossier_id="akte-1", run=OTHER_RUN, unit=UNITS["ai"]
    )
    assert [v.id for v in ledger.attempts(book, dossier_id="akte-1", to=once_more.id)] == [new.id]
    second = ledger.once_more_enter(book, dossier_id="akte-1", who="von Hand")
    assert second.request is None
    assert ledger.once_more_lines(book, dossier_id="akte-1") == [once_more, second]
    assert ledger.once_more_lines(book, to=once_more.id) == [second]
    assert _raw(book.path, "SELECT count(*) FROM attempt") == [(len(old) + 2,)]


@pytest.mark.parametrize(("dossier_id", "who"), [("", "von Hand"), (None, "von Hand"), ("a", "")])
def test_again_needs_dossier_and_who(book, dossier_id, who):
    with pytest.raises(ValueError):
        ledger.once_more_enter(book, dossier_id=dossier_id, who=who)
    assert ledger.once_more_lines(book) == []


def test_attempts_filter_by_dossier_type_and_id(book):
    read = ledger.attempt_begin(book, **_file())
    ai = ledger.attempt_begin(book, kind="ai", dossier_id="akte-1", run=RUN, unit=UNITS["ai"])
    case = ledger.attempt_begin(book, kind="case", dossier_id="akte-3", run=RUN, unit=UNITS["case"])
    other = ledger.attempt_begin(book, **_file(dossier_id="akte-2"))
    assert ledger.attempts(book) == [read, ai, case, other]
    assert ledger.attempts(book, dossier_id="akte-1") == [read, ai]
    assert ledger.attempts(book, types=["case"]) == [case]
    assert ledger.attempts(book, types=[domain.AttemptType.READ, "ai"]) == [read, ai, other]
    assert ledger.attempts(book, types=["read"], dossier_id="akte-2") == [other]
    assert ledger.attempts(book, to=ai.id) == [case, other]
    assert ledger.attempts(book, types=[]) == []
    with pytest.raises(ValueError):
        ledger.attempts(book, types=["raten"])


def test_attempts_filter_by_checksum(book):
    """Only the attempts at these contents, across dossiers; an empty selection delivers nothing."""
    first = ledger.attempt_begin(book, **_file())
    ledger.attempt_begin(book, **_file(rel_path="b.pdf", checksum="p2"))
    third = ledger.attempt_begin(book, **_file(rel_path="c.pdf", checksum="p3"))
    ledger.attempt_begin(book, kind="ai", dossier_id="akte-1", run=RUN, unit=UNITS["ai"])
    other = ledger.attempt_begin(book, **_file(dossier_id="akte-2", rel_path="d.pdf"))
    assert ledger.attempts(book, checksums=["p1"]) == [first, other]
    assert ledger.attempts(book, checksums=(c for c in ("p3", "p1"))) == [first, third, other]
    assert ledger.attempts(book, checksums=["p1"], dossier_id="akte-2") == [other]
    assert ledger.attempts(book, checksums=["p1"], types=["read"], to=first.id) == [other]
    assert ledger.attempts(book, checksums=["unknown"]) == []
    assert ledger.attempts(book, checksums=[]) == []
    assert len(ledger.attempts(book, checksums=None)) == 5


def test_attempts_by_checksum_use_the_index(book):
    """The query as it is really asked goes through neither `attempt` nor `attempt_file` whole."""
    asked: list[str] = []
    book._connection.set_trace_callback(asked.append)
    ledger.attempts(book, types=["read"], checksums=["p1", "p2"])
    book._connection.set_trace_callback(None)
    (query,) = asked
    plan = [line[-1] for line in _raw(book.path, f"EXPLAIN QUERY PLAN {query}")]
    assert any("INDEX attempt_file_checksum (checksum=?)" in step for step in plan), plan
    assert not [step for step in plan if step.startswith("SCAN") and "json_each" not in step], plan


def test_old_depth_attempts_are_skipped(book):
    """Lines of the types `depth` and `depth_case` from before the one reading stay in the file
    and are not delivered."""
    read = ledger.attempt_begin(book, **_file())
    _create_raw(
        book.path,
        *(
            "INSERT INTO attempt (id, type, dossier_id, run, beginning) "
            f"VALUES ({number}, '{kind}', 'akte-1', 'deep_scan-1', '2026-12-01T09:00:00')"
            for number, kind in ((1001, "depth"), (1002, "depth_case"))
        ),
        "INSERT INTO attempt_file (attempt_id, rel_path, checksum) VALUES (1001, 'a.pdf', 'bb22')",
        "INSERT INTO attempt_case (attempt_id, folder_name, state) VALUES (1002, '1371', 'dd44')",
    )
    assert _raw(book.path, "SELECT count(*) FROM attempt") == [(3,)]
    assert ledger.attempts(book) == [read]
    assert ledger.attempts(book, dossier_id="akte-1") == [read]


# --- System events --------------------------------------------------------------------------


def test_system_events_run_and_fault(book, fake_clock):
    """Run with run type (sweep and poll in a column of their own), fault with reason and text."""
    begin = ledger.event_enter(
        book, process="service", event="run_begin", run=RUN, run_type="sweep"
    )
    fake_clock.before_places(timedelta(minutes=1))
    detect = ledger.event_enter(
        book,
        process=domain.Process.SERVICE,
        event=domain.Event.FAULT_DETECT,
        trigger="precheck",
        text="Laufwerk P fehlt",
    )
    finish = ledger.event_enter(
        book,
        process="service",
        event="run_finish",
        run=RUN,
        run_type="sweep",
        text="Vorprüfung gescheitert",
    )
    assert begin == domain.SystemEvent(
        id=begin.id,
        time=START,
        process=domain.Process.SERVICE,
        event=domain.Event.RUN_BEGIN,
        run=RUN,
        run_type="sweep",
    )
    assert detect.trigger is domain.FaultTrigger.PRECHECK
    assert detect.time == START + timedelta(minutes=1)
    assert (detect.run, detect.run_type) == (None, None)
    assert ledger.events(book) == [begin, detect, finish]
    assert _raw(book.path, "SELECT * FROM system WHERE id = ?", (detect.id,)) == [
        (
            detect.id,
            "2026-12-08T09:56:00",
            "service",
            "fault_detect",
            "precheck",
            None,
            None,
            "Laufwerk P fehlt",
        )
    ]


@pytest.mark.parametrize(
    "fields",
    [
        {"process": "hand", "event": "run_started", "run": RUN},
        {"process": "hand", "event": "", "run": RUN},
        {"process": "tick", "event": "run_begin", "run": RUN},
        {"process": "ai", "event": "fault_detect", "trigger": "fixed_disk"},
        {"process": "ai", "event": "fault_detect"},
        {"process": "ai", "event": "fault_past", "trigger": None},
        {"process": "hand", "event": "run_begin"},
        {"process": "hand", "event": "run_finish", "run": RUN, "trigger": "round"},
    ],
    ids=[
        "event_unknown",
        "event_empty",
        "process_unknown",
        "trigger_unknown",
        "fault_without_trigger",
        "past_without_trigger",
        "run_without_run_identifier",
        "run_with_trigger",
    ],
)
def test_system_log_takes_only_defined_events(book, fields):
    with pytest.raises(ValueError):
        ledger.event_enter(book, **fields)
    assert ledger.events(book) == []
    assert _raw(book.path, "SELECT count(*) FROM sequence") == [(0,)]


def test_filter_events(book):
    detect = ledger.event_enter(
        book, process="ai", event="fault_detect", trigger="logout", text="expire"
    )
    run = ledger.event_enter(book, process="ai", event="run_begin", run=RUN, run_type="ai_round")
    round_ = ledger.event_enter(
        book, process="service", event="fault_detect", trigger="round", text="Absturz"
    )
    past = ledger.event_enter(book, process="ai", event="fault_past", trigger="logout")
    assert ledger.events(book, process="ai") == [detect, run, past]
    assert ledger.events(book, event="fault_detect") == [detect, round_]
    assert ledger.events(book, trigger=domain.FaultTrigger.LOGOUT) == [detect, past]
    assert ledger.events(book, to=run.id) == [round_, past]
    assert ledger.events(book, process="ai", to=round_.id) == [past]
    with pytest.raises(ValueError):
        ledger.events(book, event="run_started")


def test_fault_survives_restart(log_folder, fake_clock):
    """ "since 09:55" stands unchanged after a restart."""
    book = ledger.open_ledger(log_folder)
    detect = ledger.event_enter(
        book,
        process="service",
        event="fault_detect",
        trigger="round",
        text="Runde gescheitert",
    )
    ledger.close(book)
    fake_clock.before_places(timedelta(minutes=5))
    book = ledger.open_ledger(log_folder)
    try:
        assert ledger.events(book) == [detect]
        assert detect.time == START
        past = ledger.event_enter(book, process="service", event="fault_past", trigger="round")
        assert past.time == START + timedelta(minutes=5)
        assert past.id > detect.id
    finally:
        ledger.close(book)


def test_ledger_deleted_a_new_one_appears(log_folder):
    """If the ledger is gone, a new, empty one appears; nothing from before."""
    book = ledger.open_ledger(log_folder)
    for _ in range(2):
        ledger.attempt_begin(book, **_file())
    ledger.close(book)
    (log_folder / "ledger.sqlite").unlink()
    book = ledger.open_ledger(log_folder)
    try:
        assert ledger.attempts(book) == []
        new = ledger.attempt_begin(book, **_file())
        assert ledger.attempts(book) == [new]
    finally:
        ledger.close(book)


# --- Concurrent -----------------------------------------------------------------------------


def test_two_threads_lose_nothing(book):
    """Concurrent writers (read workers) lose no line and no number."""
    threads, per_thread = 8, 25
    start = threading.Barrier(threads)

    def work(number: int) -> None:
        start.wait()
        for i in range(per_thread):
            attempt = ledger.attempt_begin(
                book, **_file(dossier_id=f"akte-{number}", rel_path=f"d{i}.pdf")
            )
            ledger.attempt_finish(book, attempt.id, "ok")
            if i % 5 == 0:
                ledger.once_more_enter(book, dossier_id=f"akte-{number}", who="von Hand")

    items = [threading.Thread(target=work, args=(n,)) for n in range(threads)]
    for thread in items:
        thread.start()
    for thread in items:
        thread.join(timeout=120)
    attempts = ledger.attempts(book)
    assert len(attempts) == threads * per_thread
    assert all(v.result is domain.Result.OK for v in attempts)
    for number in range(threads):
        rel_paths = [v.unit.rel_path for v in ledger.attempts(book, dossier_id=f"akte-{number}")]
        assert rel_paths == [f"d{i}.pdf" for i in range(per_thread)]
    once_more = ledger.once_more_lines(book)
    assert len(once_more) == threads * 5
    ids = [v.id for v in attempts] + [n.id for n in once_more]
    assert len(set(ids)) == len(ids)
    assert _raw(book.path, "SELECT count(*) FROM sequence") == [(len(ids),)]


WRITER = """
import sys
from pathlib import Path
from vbkb.storage import ledger
book = ledger.open_ledger(Path(sys.argv[1]))
for i in range(int(sys.argv[3])):
    ledger.event_enter(
        book, process="hand", event="run_begin", run=f"{sys.argv[2]}-{i}"
    )
"""


def test_two_processes_lose_nothing(log_folder):
    """Two processes write at the same time; every line stays whole, no number twice."""
    count = 40
    processes = [_python(WRITER, str(log_folder), name, str(count)) for name in ("a", "b")]
    for process in processes:
        _, error = process.communicate(timeout=120)
        assert process.returncode == 0, error
    book = ledger.open_ledger(log_folder)
    try:
        events = ledger.events(book)
    finally:
        ledger.close(book)
    assert sorted(e.run for e in events) == sorted(
        f"{name}-{i}" for name in ("a", "b") for i in range(count)
    )
    assert len({e.id for e in events}) == 2 * count


# --- Keywords and facts of the AI store -----------------------------------------------------

TOTAL_A = "a" * 64
TOTAL_B = "b" * 64


def test_keyword_per_checksum_the_last_line_wins(book):
    """Per checksum the line appended last wins, in sequence order."""
    first = ledger.keyword_enter(
        book, checksum=TOTAL_A, keywords='["Lageplan"]', without=False, model="m1"
    )
    ledger.keyword_enter(book, checksum=TOTAL_B, keywords="[]", without=True, model="m1")
    last = ledger.keyword_enter(
        book, checksum=TOTAL_A, keywords='["Vertrag"]', without=False, model="m2"
    )
    lines = ledger.keyword_lines(book)
    assert [z.checksum for z in lines] == [TOTAL_B, TOTAL_A]
    assert lines[1] == last
    assert last.id > first.id
    assert last.keywords == '["Vertrag"]'
    assert lines[0].without is True
    assert lines[1].date == START
    assert _raw(book.path, "SELECT count(*) FROM keyword") == [(3,)]


def test_fact_per_checksum_the_last_line_wins(book):
    ledger.fact_enter(
        book,
        checksum=TOTAL_A,
        facts="{}",
        job="v1",
        total_look_up=False,
        model="m1",
    )
    last = ledger.fact_enter(
        book,
        checksum=TOTAL_A,
        facts='{"amount": 5}',
        job="v1",
        total_look_up=True,
        model="m2",
    )
    assert ledger.fact_lines(book) == [last]
    assert last.total_look_up is True
    assert _raw(book.path, "SELECT full, total_look_up FROM fact ORDER BY id DESC") == [
        ("yes", "yes"),
        ("yes", "no"),
    ]


def test_without_lines_the_lists_are_empty(book):
    assert ledger.keyword_lines(book) == []
    assert ledger.fact_lines(book) == []


@pytest.mark.parametrize(
    "wrong",
    [
        {"checksum": ""},
        {"keywords": ""},
        {"model": ""},
        {"without": "yes"},
        {"checksum": None},
    ],
)
def test_keyword_with_wrong_value_writes_nothing(book, wrong):
    values = {"checksum": TOTAL_A, "keywords": "[]", "without": False, "model": "m"}
    with pytest.raises(ValueError):
        ledger.keyword_enter(book, **{**values, **wrong})
    assert _raw(book.path, "SELECT count(*) FROM keyword") == [(0,)]
    assert _raw(book.path, "SELECT count(*) FROM sequence") == [(0,)]


@pytest.mark.parametrize(
    "wrong",
    [{"job": ""}, {"facts": ""}, {"total_look_up": "no"}, {"model": ""}],
)
def test_fact_with_wrong_value_writes_nothing(book, wrong):
    values = {
        "checksum": TOTAL_A,
        "facts": "{}",
        "job": "v1",
        "total_look_up": False,
        "model": "m",
    }
    with pytest.raises(ValueError):
        ledger.fact_enter(book, **{**values, **wrong})
    assert _raw(book.path, "SELECT count(*) FROM fact") == [(0,)]
    assert _raw(book.path, "SELECT count(*) FROM sequence") == [(0,)]


# --- Mails of the alert ---------------------------------------------------------------------


def test_mail_enter_and_read_with_id_from_the_sequence(book, fake_clock):
    """One line per mail: time, reason, type, sent or failed, error or empty."""
    beforehand = ledger.attempt_begin(book, **_file())
    first = ledger.mail_enter(
        book,
        trigger=domain.FaultTrigger.LOGOUT,
        mail_type=domain.MailType.NEW,
        send=False,
        error="Server weg",
    )
    fake_clock.before_places(timedelta(hours=1))
    secondary = ledger.mail_enter(book, trigger="logout", mail_type="new", send=True, error=None)
    assert first.id > beforehand.id and secondary.id > first.id
    assert (first.time, secondary.time) == (START, START + timedelta(hours=1))
    assert ledger.mails(book) == [first, secondary]
    assert first.trigger is domain.FaultTrigger.LOGOUT
    assert secondary.mail_type is domain.MailType.NEW
    assert (first.send, first.error) == (False, "Server weg")
    assert (secondary.send, secondary.error) == (True, None)
    assert _raw(book.path, "SELECT result, error FROM mail ORDER BY id") == [
        ("failed", "Server weg"),
        ("send", None),
    ]


def test_mails_by_one_id_and_per_reason(book):
    first = ledger.mail_enter(book, trigger="quota", mail_type="new", send=True)
    secondary = ledger.mail_enter(book, trigger="ai_from", mail_type="new", send=True)
    third = ledger.mail_enter(book, trigger="quota", mail_type="all_clear", send=True)
    assert ledger.mails(book, to=first.id) == [secondary, third]
    assert ledger.mails(book, trigger=domain.FaultTrigger.QUOTA) == [first, third]


@pytest.mark.parametrize(
    "wrong",
    [
        {"trigger": "token"},
        {"mail_type": "test"},
        {"send": "yes"},
        {"send": True, "error": "doch ein Fehler"},
        {"send": False, "error": None},
    ],
)
def test_mail_with_wrong_value_writes_nothing(book, wrong):
    """Only the fixed reasons and types; a failed mail has an error, a sent one has none."""
    values = {"trigger": "quota", "mail_type": "new", "send": False, "error": "rel_path"}
    with pytest.raises(ValueError):
        ledger.mail_enter(book, **{**values, **wrong})
    assert _raw(book.path, "SELECT count(*) FROM mail") == [(0,)]
    assert _raw(book.path, "SELECT count(*) FROM sequence") == [(0,)]


def test_old_ledger_without_mail_gets_the_table(log_folder):
    """A ledger that does not have the table yet gets it on open; the rest stays."""
    book = ledger.open_ledger(log_folder)
    ledger.event_enter(book, process="hand", event="run_begin", run=RUN)
    ledger.close(book)
    _create_raw(log_folder / "ledger.sqlite", "DROP TABLE mail")
    book = ledger.open_ledger(log_folder)
    try:
        assert ledger.mails(book) == []
        assert len(ledger.events(book)) == 1
    finally:
        ledger.close(book)
