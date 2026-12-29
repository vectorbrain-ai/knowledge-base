"""Tests for `vbkb.tasks.read_pipeline`: form or take over checksums, read files, in parallel, text
cache first, suspects one by one, every read attempt in the ledger."""

import dataclasses
import email.message
import email.policy
import importlib
import io
import logging
import os
import sys
import threading
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import docx
import pytest

from tests.environment import access, places
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.base import checksum
from vbkb.config import settings
from vbkb.rules import document_rule, series_rule, tally_rule
from vbkb.storage import file_store, ledger, text_cache
from vbkb.tasks import archives, attempt, read_pipeline, reader

DOSSIER = "a1b2c3d4e5f6"
RUNS = [f"poll-20301208T10{number:02d}00-{number:06x}" for number in range(1, 10)]
ENVIRONMENT = domain.Result.ENVIRONMENT
ERROR = domain.Result.ERROR
TIME = domain.Result.TIMEOUT
ONLY_WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Sperren nur unter Windows")


@dataclasses.dataclass
class World:
    locations: test_locations.Locations
    book: ledger.Ledger

    def values(self, **config) -> settings.Settings:
        if config:
            self.locations.config_change(config)
        return settings.for_round(settings.start(self.locations.config))

    def case(self, files: dict, name: str = "1370_Halle") -> Path:
        return self.locations.case_create("Projekt", name, files)

    def read(
        self,
        case: Path,
        run: str,
        *,
        values: settings.Settings | None = None,
        known: dict | None = None,
        dossier: str = DOSSIER,
        again: bool = False,
    ) -> dict:
        """The whole path: file list, checksums, reading; results of both stages by path."""
        values = values or self.values()
        items = file_store.file_list(case)
        totals = read_pipeline.check_totals(case, items.files, known=known or {}, values=values)
        jobs = _jobs(case, totals)
        was_read = read_pipeline.read(
            jobs, book=self.book, dossier_id=dossier, run=run, values=values, again=again
        )
        without = {
            rel_path: total
            for rel_path, total in totals.items()
            if isinstance(total, read_pipeline.Without)
        }
        return {**without, **was_read}

    def attempts(self) -> list[domain.Attempt]:
        return ledger.attempts(self.book)

    def in_cache(self, total: str) -> text_cache.Entry | None:
        return text_cache.read(self.locations.work_dir, total)


@pytest.fixture
def world(tmp_path):
    locations = test_locations.fresh_locations(tmp_path / "locations", example=False)
    book = ledger.open_ledger(locations.log_folder)
    yield World(locations, book)
    ledger.close(book)


def _jobs(case: Path, totals: dict) -> list[read_pipeline.Job]:
    return [
        read_pipeline.Job(rel_path=rel_path, path=case / rel_path, checksum=total)
        for rel_path, total in totals.items()
        if isinstance(total, str)
    ]


def _total(text: str | bytes) -> str:
    return checksum.from_bytes(test_locations.as_bytes(text))


class Replace:
    """Replaces `reader.read`: records every call, counts simultaneous readers and allows one effect
    per file name (raise an exception, do something beforehand)."""

    def __init__(self, monkeypatch, effect: dict | None = None, *, wait: float = 0.0):
        self.real = reader.read
        self.effect = dict(effect or {})
        self.wait = wait
        self.calls: list[str] = []
        self.active = 0
        self.at_most = 0
        self.alone: dict[str, bool] = {}
        self._lock = threading.Lock()
        monkeypatch.setattr(reader, "read", self)

    def __call__(self, path, *, values):
        name = Path(path).name
        with self._lock:
            self.calls.append(name)
            self.active += 1
            self.at_most = max(self.at_most, self.active)
        try:
            if self.wait:
                time.sleep(self.wait)
            with self._lock:
                self.alone[name] = self.active == 1 and self.alone.get(name, True)
            action = self.effect.get(name)
            if action is not None:
                action(Path(path))
            return self.real(path, values=values)
        finally:
            with self._lock:
                self.active -= 1


def _raises(kind, *arguments):
    def action(_path):
        raise kind(*arguments)

    return action


def _raise(error):
    raise error


def _dies(_path):
    raise places.ProcessDies("Prozess stirbt beim Lesen")


# --- Reading, text cache, ledger ------------------------------------------------------------


def test_reads_every_file_stores_it_and_writes_the_attempt(world):
    case = world.case({"a.txt": "Alpha", "Unter/b.txt": "Beta"})
    result = world.read(case, RUNS[0])
    assert list(result) == ["a.txt", "Unter/b.txt"]
    a = result["a.txt"]
    assert isinstance(a, read_pipeline.WasRead)
    assert (a.rel_path, a.checksum, a.from_cache) == ("a.txt", _total("Alpha"), False)
    assert a.entry.text == "Alpha" and a.entry.kind == "txt"
    assert world.in_cache(_total("Beta")).text == "Beta"
    attempts = world.attempts()
    assert {(v.type, v.dossier_id, v.run, v.result) for v in attempts} == {
        (domain.AttemptType.READ, DOSSIER, RUNS[0], domain.Result.OK)
    }
    assert {(v.unit.rel_path, v.unit.checksum) for v in attempts} == {
        ("a.txt", _total("Alpha")),
        ("Unter/b.txt", _total("Beta")),
    }


def test_cache_skips_extraction_after_abort(world, monkeypatch):
    """Abort before the end of the case: the rerun takes the text from the cache."""
    case = world.case({"a.txt": "Alpha", "b.txt": "Beta"})
    world.read(case, RUNS[0])
    beforehand = len(world.attempts())
    places.trap(monkeypatch, "vbkb.tasks.reader.read")
    result = world.read(case, RUNS[1])
    assert all(r.from_cache for r in result.values())
    assert result["b.txt"].entry.text == "Beta"
    assert len(world.attempts()) == beforehand


def _read_at_a_limit(world, monkeypatch, *, ocr_limit: int, ocr_pages: int) -> list[str]:
    """Three files in the text cache, the scan broken off at `ocr_limit`; what is opened when the
    case is read again with `ocr_pages`."""
    files = {"a.txt": "Alpha", "brief.pdf": "Brief", "scan.pdf": "Scan"}
    case = world.case(files)
    for name, content in files.items():
        limit = ocr_limit if name == "scan.pdf" else None
        entry = text_cache.Entry(
            kind="pdf",
            text_source="ocr",
            text=content,
            truncated=limit is not None,
            ocr_limit=limit,
        )
        assert text_cache.store(world.locations.work_dir, _total(content), entry)
    opened = []

    def read(path, *, values):
        opened.append(Path(path).name)
        return reader.WasRead(kind="scan-pdf", text_source="ocr", text="ganz")

    monkeypatch.setattr(reader, "read", read)
    result = world.read(case, RUNS[0], values=world.values(read={"ocr_pages": ocr_pages}))
    assert result["scan.pdf"].entry == world.in_cache(_total("Scan"))
    assert result["scan.pdf"].entry.text == ("ganz" if opened else "Scan")
    return opened


@pytest.mark.parametrize("ocr_pages", [300, 0])
def test_raised_limit_reads_only_what_was_cut(world, monkeypatch, ocr_pages):
    opened = _read_at_a_limit(world, monkeypatch, ocr_limit=30, ocr_pages=ocr_pages)
    assert opened == ["scan.pdf"]


@pytest.mark.parametrize("ocr_pages", [30, 300])
def test_lowered_limit_keeps_what_was_read(world, monkeypatch, ocr_pages):
    assert _read_at_a_limit(world, monkeypatch, ocr_limit=300, ocr_pages=ocr_pages) == []


def _cut_in_cache(world, content: str) -> text_cache.Entry:
    entry = text_cache.Entry(
        kind="scan-pdf",
        text_source="ocr",
        text="Anfang",
        truncated=True,
        warning="nur 30 Seiten",
        ocr_limit=30,
    )
    assert text_cache.store(world.locations.work_dir, _total(content), entry)
    return entry


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (domain.UnitError("kaputt"), ERROR),
        (domain.Timeout("Frist"), TIME),
        (domain.Environment("gesperrt"), ENVIRONMENT),
    ],
    ids=["error", "timeout", "environment"],
)
def test_failed_rereading_keeps_the_cut_text(world, monkeypatch, error, kind):
    """Loose, twice in the case, as an attachment and in an archive: the text cut off at the lower
    limit stays, and the failure is reported with it until the content is given up."""
    member = _zip_bytes({"tief.pdf": b"Tief"})
    case = world.case(
        {
            "scan.pdf": "Scan",
            "Kopie/scan.pdf": "Scan",
            "Post.eml": _post({"anlage.pdf": b"Anlage"}),
            "paket.zip": _zip_bytes({"innen.zip": member}),
            "neu.pdf": "Neu",
        }
    )
    cut = {
        "scan.pdf": _cut_in_cache(world, "Scan"),
        "Kopie/scan.pdf": _cut_in_cache(world, "Scan"),
        "Post.eml › anlage.pdf": _cut_in_cache(world, "Anlage"),
        "paket.zip › innen.zip › tief.pdf": _cut_in_cache(world, "Tief"),
    }
    names = ("scan.pdf", "anlage.pdf", "tief.pdf", "neu.pdf")
    replace = Replace(monkeypatch, dict.fromkeys(names, lambda path: _raise(error)))
    values = world.values(
        read={"ocr_pages": 300}, features={"archives": {"enabled": True, "depth": 3}}
    )

    for run in RUNS[:2]:
        result = world.read(case, run, values=values)
        for rel_path, entry in cut.items():
            kept = result[rel_path]
            assert isinstance(kept, read_pipeline.WasRead), rel_path
            assert (kept.rel_path, kept.entry, kept.from_cache) == (rel_path, entry, True)
            assert str(error) in kept.failed
        assert result["Post.eml › anlage.pdf"].archive == "Post.eml"
        assert result["Post.eml › anlage.pdf"].member.path == "anlage.pdf"
        assert result["neu.pdf"].error_type is kind
        assert result["Post.eml"].failed is None
    assert world.in_cache(_total("Scan")) == cut["scan.pdf"]

    replace.calls.clear()
    third = world.read(case, RUNS[2], values=values)
    if kind is ENVIRONMENT:  # never counts, is tried again
        assert "scan.pdf" in replace.calls and third["scan.pdf"].failed
        return
    assert not set(names) & set(replace.calls)
    assert third["neu.pdf"].abandon is not None
    for rel_path, entry in cut.items():
        assert third[rel_path].entry == entry and third[rel_path].failed is None


def test_successful_rereading_replaces_the_cut_text(world):
    _cut_in_cache(world, "Alpha")
    case = world.case({"a.txt": "Alpha"})
    result = world.read(case, RUNS[0], values=world.values(read={"ocr_pages": 300}))["a.txt"]
    assert (result.entry.text, result.failed, result.from_cache) == ("Alpha", None, False)


def test_reader_result_keeps_its_page_limit_in_the_cache(world, monkeypatch):
    cut = reader.WasRead(
        kind="scan-pdf", text_source="ocr", text="Anfang", truncated=True, ocr_limit=30
    )
    monkeypatch.setattr(reader, "read", lambda path, *, values: cut)
    world.read(world.case({"scan.pdf": "Scan"}), RUNS[0])
    assert world.in_cache(_total("Scan")).ocr_limit == 30


def _with_failed_pages(world, content: str, text: str = "Seite 1 und 3") -> text_cache.Entry:
    entry = text_cache.Entry(
        kind="scan-pdf",
        text_source="ocr",
        text=text,
        truncated=True,
        warning="Seite 2 fehlt",
        pages_failed=True,
    )
    assert text_cache.store(world.locations.work_dir, _total(content), entry)
    return entry


def _reads(monkeypatch, **fields) -> list[str]:
    opened = []

    def read(path, *, values):
        opened.append(Path(path).name)
        return reader.WasRead(kind="scan-pdf", text_source="ocr", **fields)

    monkeypatch.setattr(reader, "read", read)
    return opened


def test_only_a_request_reads_files_with_failed_pages_again(world, monkeypatch):
    """Also in an archive; a complete text and one cut off at the page limit stay."""
    member = _zip_bytes({"innen.pdf": b"Innen"})
    case = world.case({"scan.pdf": "Scan", "cut.pdf": "Cut", "a.txt": "A", "paket.zip": member})
    values = world.values(features={"archives": {"enabled": True}})
    world.read(case, RUNS[0], values=values)
    _with_failed_pages(world, "Scan")
    _with_failed_pages(world, "Innen")
    _cut_in_cache(world, "Cut")
    opened = _reads(monkeypatch, text="ganz")

    result = world.read(case, RUNS[1], values=values)
    assert opened == [] and result["scan.pdf"].entry.pages_failed

    result = world.read(case, RUNS[1], values=values, again=True)
    assert opened == ["scan.pdf", "innen.pdf"]
    for name, content in (("scan.pdf", "Scan"), ("paket.zip › innen.pdf", "Innen")):
        assert result[name].entry.text == "ganz" and not result[name].from_cache
        assert world.in_cache(_total(content)) == result[name].entry


@pytest.mark.parametrize("error", [domain.UnitError("kaputt"), domain.Environment("gesperrt")])
def test_failed_reading_on_request_keeps_the_text_and_is_not_due_again(world, monkeypatch, error):
    before = _with_failed_pages(world, "Scan")
    case = world.case({"scan.pdf": "Scan"})
    replace = Replace(monkeypatch, {"scan.pdf": lambda path: _raise(error)})
    kept = world.read(case, RUNS[0], again=True)["scan.pdf"]
    assert replace.calls == ["scan.pdf"]
    assert (kept.entry, kept.from_cache, kept.failed) == (before, True, None)
    assert world.in_cache(_total("Scan")) == before


def _ocr_text(*pages: int) -> str:
    return "".join(f"===== Page {n} =====\nText {n}\n" for n in pages)


@pytest.mark.parametrize(
    ("before", "now", "kept"),
    [
        ((1, 3), (1,), True),
        ((1, 3), (1, 2), True),
        ((1, 3), (1, 3), False),
        ((1, 3), (1, 2, 3), False),
    ],
)
@pytest.mark.parametrize("raised", [True, False], ids=["limit_raised", "request"])
def test_reading_again_never_loses_a_recognized_page(world, monkeypatch, before, now, kept, raised):
    """Whatever the reason for reading again; the attempt that loses a page has failed."""
    entry = text_cache.Entry(
        kind="scan-pdf",
        text_source="ocr",
        text=_ocr_text(*before),
        truncated=True,
        warning="Seite 2 fehlt",
        ocr_limit=3 if raised else None,
        pages_failed=True,
    )
    text_cache.store(world.locations.work_dir, _total("Scan"), entry)
    case = world.case({"scan.pdf": "Scan"})
    values = world.values(read={"ocr_pages": 8})
    opened = _reads(monkeypatch, text=_ocr_text(*now), truncated=True, pages_failed=True)

    result = world.read(case, RUNS[0], values=values, again=not raised)["scan.pdf"]
    assert opened == ["scan.pdf"] and result.from_cache is kept
    assert result.entry.text == _ocr_text(*(before if kept else now))
    assert (result.entry == entry) is kept
    assert world.in_cache(_total("Scan")) == result.entry
    assert (result.failed is not None) is (kept and raised)  # only then due again

    for run in RUNS[1:3]:
        result = world.read(case, run, values=values)["scan.pdf"]
    assert result.failed is None and len(opened) == (2 if kept and raised else 1)


def test_request_after_lowering_the_limit_keeps_the_pages_beyond_it(world, monkeypatch):
    before = _with_failed_pages(world, "Scan", _ocr_text(1, 3, 4, 5))
    _reads(monkeypatch, text=_ocr_text(1, 2, 3), truncated=True, ocr_limit=3)
    case = world.case({"scan.pdf": "Scan"})
    values = world.values(read={"ocr_pages": 3})
    result = world.read(case, RUNS[0], values=values, again=True)["scan.pdf"]
    assert result.entry == before == world.in_cache(_total("Scan")) and result.failed is None


def test_same_content_is_read_once(world, monkeypatch):
    replace = Replace(monkeypatch)
    case = world.case({"a.txt": "equal", "Kopie/a.txt": "equal", "b.txt": "different"})
    result = world.read(case, RUNS[0])
    assert sorted(replace.calls) == ["a.txt", "b.txt"]
    assert result["Kopie/a.txt"].rel_path == "Kopie/a.txt"
    assert result["Kopie/a.txt"].entry == result["a.txt"].entry
    assert len(world.attempts()) == 2


def test_parallel_extraction_complete_and_ordered(world):
    files = {f"Ordner{n % 3}/datei_{n:02d}.txt": f"Inhalt {n}" for n in range(40)}
    case = world.case(files)
    values = world.values(machine={"worker": 4})
    items = file_store.file_list(case)
    totals = read_pipeline.check_totals(case, items.files, known={}, values=values)
    jobs = _jobs(case, totals)
    result = read_pipeline.read(
        jobs, book=world.book, dossier_id=DOSSIER, run=RUNS[0], values=values
    )
    assert list(result) == [a.rel_path for a in jobs]
    assert sorted(result) == sorted(files)
    assert all(result[rel_path].entry.text == text for rel_path, text in files.items())
    assert len(world.attempts()) == 40


@pytest.mark.parametrize("worker", [1, 3])
def test_number_of_workers_takes_effect(world, monkeypatch, worker):
    replace = Replace(monkeypatch, wait=0.15)
    case = world.case({f"d{n}.txt": f"Text {n}" for n in range(6)})
    world.read(case, RUNS[0], values=world.values(machine={"worker": worker}))
    assert replace.at_most == worker


# --- Checksums ------------------------------------------------------------------------------


def test_every_file_is_hashed_only_once_per_run(world, monkeypatch):
    case = world.case({"a.txt": "A", "b.txt": "B"})
    hashed = places.with_write(monkeypatch, "vbkb.storage.file_store.checksum_read")
    result = world.read(case, RUNS[0])
    assert sorted(Path(a.args[0]).name for a in hashed.calls) == ["a.txt", "b.txt"]
    assert set(result) == {"a.txt", "b.txt"}


def test_routine_run_hashes_every_file_only_once(world, monkeypatch):
    files = {"a.txt": "A", "x/b.txt": "B", "x/y/c.txt": "C", "x/y/z/d.txt": "A"}
    case = world.case(files)
    hashed = places.with_write(monkeypatch, "vbkb.storage.file_store.checksum_read")
    result = world.read(case, RUNS[0])
    rel_paths = sorted(Path(a.args[0]).relative_to(case).as_posix() for a in hashed.calls)
    assert rel_paths == sorted(files)
    assert set(result) == set(files)


def test_checksum_is_taken_over_for_same_date_and_same_size(world, monkeypatch):
    case = world.case({"a.txt": "neu!", "b.txt": "B"})
    items = file_store.file_list(case)
    a, b = items.files
    old = "f" * 64
    known = {
        (a.rel_path, a.date, a.size): old,
        (b.rel_path, b.date - timedelta(seconds=2), b.size): old,
    }
    hashed = places.with_write(monkeypatch, "vbkb.storage.file_store.checksum_read")
    totals = read_pipeline.check_totals(case, items.files, known=known, values=world.values())
    assert totals == {"a.txt": old, "b.txt": _total("B")}
    assert [Path(call.args[0]).name for call in hashed.calls] == ["b.txt"]


def test_different_size_is_hashed_again(world):
    case = world.case({"a.txt": "AAA"})
    (file,) = file_store.file_list(case).files
    known = {(file.rel_path, file.date, file.size + 1): "f" * 64}
    totals = read_pipeline.check_totals(case, [file], known=known, values=world.values())
    assert totals == {"a.txt": _total("AAA")}


def test_setting_ignore_file_names(world):
    """`read.ignore_file_names` replaces the default; upper/lower case does not matter."""
    case = world.case({"Thumbs.db": "x", "NOTIZ.TXT": "n", "a.txt": "A"})
    values = world.values(read={"ignore_file_names": ["notiz.txt"]})
    items = file_store.file_list(case, ignore=values.value("read.ignore_file_names"))
    totals = read_pipeline.check_totals(case, items.files, known={}, values=values)
    assert sorted(totals) == ["Thumbs.db", "a.txt"]


# --- Kinds of error ---------------------------------------------------------------------------


def _a_result(world, monkeypatch, effect, *, name="datei.txt", run=RUNS[0]):
    case = world.case({name: "Inhalt", "nachbar.txt": "Nachbar"})
    Replace(monkeypatch, {name: effect})
    result = world.read(case, run)
    assert isinstance(result["nachbar.txt"], read_pipeline.WasRead)
    return case, result[name]


def _result_in_ledger(world, rel_path):
    return [v.result for v in world.attempts() if v.unit.rel_path == rel_path]


@pytest.mark.parametrize(
    "error",
    [
        PermissionError(13, "Zugriff verweigert"),
        FileNotFoundError(2, "Datei nicht gefunden"),
        TimeoutError(121, "Das Zeitlimit für die Semaphore wurde erreicht"),
        ConnectionResetError(10054, "Verbindung getrennt"),
        domain.Environment("pdftotext not found — on the computer"),
    ],
    ids=["locked", "missing", "time_of_systems", "netz", "program_missing"],
)
def test_access_errors_are_environment(world, monkeypatch, error):
    def action(_path):
        raise error

    _, without = _a_result(world, monkeypatch, action)
    assert isinstance(without, read_pipeline.Without)
    assert without.error_type is ENVIRONMENT
    assert without.checksum == _total("Inhalt")
    assert world.in_cache(_total("Inhalt")) is None
    assert _result_in_ledger(world, "datei.txt") == [ENVIRONMENT]


def test_unclear_error_without_file_is_environment(world, monkeypatch):
    def action(path):
        path.unlink()
        raise ValueError("irgendwas")

    _, without = _a_result(world, monkeypatch, action)
    assert without.error_type is ENVIRONMENT
    assert "not reachable" in without.warning


def test_pdftotext_deadline_is_a_timeout(world, monkeypatch):
    action = _raises(domain.Timeout, "pdftotext: Frist von 600 s überschritten")
    _, without = _a_result(world, monkeypatch, action, name="plan.pdf")
    assert without.error_type is TIME
    assert world.in_cache(_total("Inhalt")) is None
    assert _result_in_ledger(world, "plan.pdf") == [TIME]


@pytest.mark.parametrize(
    ("return_value", "kind"),
    [(0xC000013A, ENVIRONMENT), (-9, ENVIRONMENT), (1, ERROR)],
    ids=["strg_c", "signal", "normaler_error"],
)
def test_tool_killed_from_outside_is_environment(world, monkeypatch, return_value, kind):
    action = _raises(reader.ToolError, "pdftotext endete", return_value)
    _, without = _a_result(world, monkeypatch, action, name="plan.pdf")
    assert without.error_type is kind
    assert _result_in_ledger(world, "plan.pdf") == [kind]


def test_tool_error_on_unreachable_file_is_environment(world, monkeypatch):
    """Network glitch: the tool fails, and the file is not reachable right now."""

    def action(path):
        path.rename(path.with_suffix(".rel_path"))
        raise reader.ToolError("pdftotext ended with return value 1", 1)

    _, without = _a_result(world, monkeypatch, action, name="plan.pdf")
    assert without.error_type is ENVIRONMENT


def test_oserror_on_readable_file_is_an_error(world):
    """A broken `.msg` (real olefile) is an error of the file."""
    case = world.case({"kaputt.msg": b"keine OLE-Ablage", "a.txt": "A"})
    result = world.read(case, RUNS[0])
    without = result["kaputt.msg"]
    assert isinstance(without, read_pipeline.Without) and without.error_type is ERROR
    assert _result_in_ledger(world, "kaputt.msg") == [ERROR]


def test_oserror_on_unreachable_file_is_environment(world, monkeypatch):
    def action(path):
        path.unlink()
        raise OSError(5, "E/A-Fehler")

    _, without = _a_result(world, monkeypatch, action, name="kaputt.msg")
    assert without.error_type is ENVIRONMENT


class _BreaksOnRead(io.BytesIO):
    def read(self, *args):
        raise OSError(5, "E/A-Fehler")


def test_read_error_after_opening_means_not_reachable(tmp_path, monkeypatch):
    """A read error after opening is the environment, like an error when opening —
    `_reachable` says no instead of letting the `OSError` through."""
    monkeypatch.setattr(file_store, "open_file", lambda path: _BreaksOnRead(b"x"))
    assert read_pipeline._reachable(tmp_path / "a.pdf") is False


def test_error_entry_says_whether_remembered(world, monkeypatch):
    case = world.case({"fehler.pdf": "F", "umgebung.pdf": "U", "a.txt": "A"})
    Replace(
        monkeypatch,
        {
            "fehler.pdf": _raises(reader.ToolError, "pdftotext ended with return value 1", 1),
            "umgebung.pdf": _raises(domain.Environment, "pdftotext not found — on the computer"),
        },
    )
    result = world.read(case, RUNS[0])
    error, environment = result["fehler.pdf"], result["umgebung.pdf"]
    assert error.error_type is ERROR and "return value 1" in error.warning
    assert "not remembered" not in error.warning
    assert environment.error_type is ENVIRONMENT and "on the computer" in environment.warning
    assert "not remembered" in environment.warning
    assert error.abandon is None and environment.abandon is None


def test_timeout_is_its_own_kind_and_counts(world, monkeypatch):
    case = world.case({"plan.pdf": "P", "a.txt": "A"})
    Replace(monkeypatch, {"plan.pdf": _raises(domain.Timeout, "Frist")})
    assert world.read(case, RUNS[0])["plan.pdf"].error_type is TIME
    assert world.read(case, RUNS[1])["plan.pdf"].error_type is TIME
    third = world.read(case, RUNS[2])["plan.pdf"]
    assert third.abandon is tally_rule.FailType.TIMEOUT


def test_broken_pdf_is_an_error_and_remembered(world, monkeypatch):
    """Permanently broken does not mean reading endlessly again: given up after two errors."""
    case = world.case({"kaputt.pdf": "%PDF kaputt", "a.txt": "A"})
    replace = Replace(monkeypatch, {"kaputt.pdf": _raises(reader.ToolError, "Syntax Error", 1)})
    for run in RUNS[:2]:
        assert world.read(case, run)["kaputt.pdf"].error_type is ERROR
    replace.calls.clear()
    third = world.read(case, RUNS[2])["kaputt.pdf"]
    assert third.abandon is tally_rule.FailType.ERROR
    assert third.error_type is None
    assert "kaputt.pdf" not in replace.calls
    assert _result_in_ledger(world, "kaputt.pdf") == [ERROR, ERROR]


def test_blocked_library_is_environment(world, monkeypatch):
    real = importlib.import_module

    def blocked(name, *args, **kwargs):
        if name == "docx":
            raise OSError(4551, "Eine Anwendungssteuerungsrichtlinie hat diese Datei blockiert")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", blocked)
    case = world.case({"bericht.docx": b"PK nicht wichtig", "a.txt": "A"})
    result = world.read(case, RUNS[0])
    without = result["bericht.docx"]
    assert without.error_type is ENVIRONMENT and "on this computer" in without.warning
    assert world.in_cache(_total(b"PK nicht wichtig")) is None


def test_cache_write_error_is_no_read_error(world, monkeypatch, caplog):
    case = world.case({"a.txt": "Alpha"})
    places.feed(
        monkeypatch,
        "vbkb.base.files.write_json",
        error=places.disk_full(),
        permanent=True,
    )
    with caplog.at_level(logging.WARNING):
        result = world.read(case, RUNS[0])
    assert result["a.txt"].entry.text == "Alpha"
    assert [v.result for v in world.attempts()] == [domain.Result.OK]
    assert world.in_cache(_total("Alpha")) is None
    assert any("not stored" in r.getMessage() for r in caplog.records)


# --- Locked files -----------------------------------------------------------------------------


@ONLY_WINDOWS
def test_locked_file_is_environment(world):
    case = world.case({"offen.docx": b"PK offen", "a.txt": "A"})
    known = {}
    for file in file_store.file_list(case).files:
        known[(file.rel_path, file.date, file.size)] = checksum.from_bytes(
            (case / file.rel_path).read_bytes()
        )
    with access.locked(case / "offen.docx"):
        without = world.read(case, RUNS[0], known=known)["offen.docx"]
    assert without.error_type is ENVIRONMENT
    assert _result_in_ledger(world, "offen.docx") == [ENVIRONMENT]
    assert world.in_cache(_total(b"PK offen")) is None


@ONLY_WINDOWS
def test_environment_error_no_receipt_no_counter(world, monkeypatch):
    """A file open at a workstation never counts; once it is free, exactly it is read."""
    case = world.case({"offen.txt": "Offen", "a.txt": "A", "b.txt": "B"})
    for run in RUNS[:3]:
        with access.locked(case / "offen.txt"):
            result = world.read(case, run)
        assert result["offen.txt"].error_type is ENVIRONMENT
        assert result["offen.txt"].checksum is None
        assert result["a.txt"].entry.text == "A"
    assert _result_in_ledger(world, "offen.txt") == []
    replace = Replace(monkeypatch)
    result = world.read(case, RUNS[3])
    assert result["offen.txt"].entry.text == "Offen"
    assert replace.calls == ["offen.txt"]


@ONLY_WINDOWS
def test_poll_read_error_topples_only_that_one_case(world, caplog):
    """The other case is read, in the locked one the file alone is missing."""
    locked = world.case({"plan.txt": "Plan", "brief.txt": "Brief"}, name="1370_Eins")
    free = world.case({"c.txt": "C"}, name="1371_Zwei")
    with access.locked(locked / "plan.txt"), caplog.at_level(logging.WARNING):
        one = world.read(locked, RUNS[0])
        two = world.read(free, RUNS[0], dossier="0f9e8d7c6b5a")
    assert one["plan.txt"].error_type is ENVIRONMENT
    assert one["brief.txt"].entry.text == "Brief"
    assert two["c.txt"].entry.text == "C"
    assert any(
        "plan.txt" in r.getMessage() and "stays open for the next run" in r.getMessage()
        for r in caplog.records
    )
    afterwards = world.read(locked, RUNS[1])
    assert afterwards["plan.txt"].entry.text == "Plan"


# --- Crashes and suspects ---------------------------------------------------------------------


def test_crashed_twice_is_final(world, monkeypatch):
    """After two crashes the file is no longer read; the rest is."""
    case = world.case({"Brief.txt": "Brief", "Absturz.txt": "Absturz"})
    replace = Replace(monkeypatch, {"Absturz.txt": _dies})
    for run in RUNS[:2]:
        with pytest.raises(places.ProcessDies):
            world.read(case, run)
    replace.calls.clear()
    result = world.read(case, RUNS[2])
    assert result["Brief.txt"].entry.text == "Brief"
    without = result["Absturz.txt"]
    assert without.abandon is tally_rule.FailType.CRASHED
    assert "Absturz.txt" not in replace.calls
    assert world.in_cache(_total("Absturz")) is None

    # Saved again (new content, new date) → read again, only it
    replace.effect.clear()
    file = case / "Absturz.txt"
    file.write_text("Absturz, neu gespeichert", encoding="utf-8")
    test_locations.time_set(file, test_locations.EXAMPLE_TIME + timedelta(days=1))
    replace.calls.clear()
    result = world.read(case, RUNS[3])
    assert result["Absturz.txt"].entry.text == "Absturz, neu gespeichert"
    assert replace.calls == ["Absturz.txt"]


def test_neighbour_of_a_crash_stays_readable(world, monkeypatch):
    """If both die at the same time, the next run reads both one by one; only the
    guilty one is given up, the neighbour never."""
    case = world.case({"a_unschuldig.txt": "Nachbar", "b_schuldig.txt": "Schuld"})
    values = world.values(machine={"worker": 2})
    together = threading.Barrier(2, timeout=10)

    def both_dies(_path):
        together.wait()
        raise places.ProcessDies("beide zugleich")

    replace = Replace(monkeypatch, {"a_unschuldig.txt": both_dies, "b_schuldig.txt": both_dies})
    with pytest.raises(places.ProcessDies):
        world.read(case, RUNS[0], values=values)
    assert [v.result for v in world.attempts()] == [None, None]

    replace.effect = {"b_schuldig.txt": _dies}
    replace.calls.clear()
    replace.at_most = 0
    replace.wait = 0.05
    with pytest.raises(places.ProcessDies):
        world.read(case, RUNS[1], values=values)
    assert replace.at_most == 1
    assert replace.calls == ["a_unschuldig.txt", "b_schuldig.txt"]

    replace.calls.clear()
    result = world.read(case, RUNS[2], values=values)
    assert result["a_unschuldig.txt"].entry.text == "Nachbar"
    assert result["b_schuldig.txt"].abandon is tally_rule.FailType.CRASHED
    assert replace.calls == []
    assert {v.type for v in world.attempts()} == {domain.AttemptType.READ}


def test_again_does_not_reset_the_crash(world, monkeypatch):
    """After "again" the file that crashed twice is read again, and first on its own; if it
    crashes twice more, it is given up again."""
    case = world.case({"a.txt": "A", "b.txt": "B", "c.txt": "C"})
    values = world.values(machine={"worker": 3})
    unit = domain.AttemptFile(rel_path="b.txt", checksum=_total("B"))
    for run in ("hand-20301201T100000-000001", "hand-20301201T110000-000002"):
        with pytest.raises(places.ProcessDies):
            with attempt.attempt(world.book, kind="read", dossier_id=DOSSIER, run=run, unit=unit):
                raise places.ProcessDies
    assert world.read(case, RUNS[0], values=values)["b.txt"].abandon
    ledger.once_more_enter(world.book, dossier_id=DOSSIER, who="von Hand")

    replace = Replace(monkeypatch, {"b.txt": _dies})
    for run in RUNS[1:3]:
        replace.calls.clear()
        with pytest.raises(places.ProcessDies):
            world.read(case, run, values=values)
        assert replace.calls == ["b.txt"]
    replace.calls.clear()
    result = world.read(case, RUNS[3], values=values)
    assert result["b.txt"].abandon is tally_rule.FailType.CRASHED
    assert "b.txt" not in replace.calls
    assert result["a.txt"].entry.text == "A"


def test_suspects_come_before_the_others(world, monkeypatch):
    case = world.case({"a.txt": "A", "b.txt": "B", "z.txt": "Z"})
    unit = domain.AttemptFile(rel_path="z.txt", checksum=_total("Z"))
    with pytest.raises(places.ProcessDies):
        with attempt.attempt(world.book, kind="read", dossier_id=DOSSIER, run="x-1", unit=unit):
            raise places.ProcessDies
    replace = Replace(monkeypatch, wait=0.05)
    world.read(case, RUNS[0], values=world.values(machine={"worker": 3}))
    assert replace.calls[0] == "z.txt" and replace.alone["z.txt"]


# --- Series -----------------------------------------------------------------------------------


def test_series_reads_only_the_sample(world, monkeypatch):
    """Of a series only the samples are read, a rejected one entirely, nothing twice."""
    report = "Wochenbericht des Teams mit Wetter Gruppe Werkzeug und Leistung heute"
    equal = {f"WB/Wochenbericht_{n:02d}.txt": f"{report} {n}" for n in range(1, 11)}
    different = {
        f"Div/Notiz_{n:02d}.txt": f"{word} ganz eigener Text Nummer"
        for n, word in enumerate(
            [
                "Apfel",
                "Birne",
                "Kirsche",
                "Pflaume",
                "Traube",
                "Melone",
                "Banane",
                "Zitrone",
                "Mango",
            ]
        )
    }
    case = world.case({**equal, **different, "Brief.txt": "Ein Brief"})
    values = world.values()
    replace = Replace(monkeypatch)
    items = file_store.file_list(case)
    totals = read_pipeline.check_totals(case, items.files, known={}, values=values)
    rules = series_rule.SeriesRule.disabled(
        values.value,
        text_extensions=reader.EXTENSIONS,
        archive_extensions=archives.EXTENSIONS,
    )
    proposal = series_rule.proposal(
        [series_rule.File(rel_path=d.rel_path, date=d.date) for d in items.files], rules
    )
    jobs = {a.rel_path: a for a in _jobs(case, totals)}

    def read(rel_paths, run):
        return read_pipeline.read(
            [jobs[w] for w in rel_paths],
            book=world.book,
            dossier_id=DOSSIER,
            run=run,
            values=values,
        )

    samples = read(proposal.too_read, RUNS[0])
    result = series_rule.decide(
        proposal, {rel_path: r.entry.text for rel_path, r in samples.items()}
    )
    assert [s.rel_path for s in result.series_list] == ["WB"]
    assert [a.rel_path for a in result.reject] == ["Div"]
    read(result.single, RUNS[0])
    was_read_wb = [name for name in replace.calls if name.startswith("Wochenbericht")]
    assert len(was_read_wb) == 3
    assert sorted(n for n in replace.calls if n.startswith("Notiz")) == sorted(
        Path(w).name for w in different
    )
    assert len(replace.calls) == len(set(replace.calls))


def test_result_carries_only_the_beginning_of_a_text(world):
    """A large case has thousands of files; the whole text is in the text cache."""
    text = " " * document_rule.BEGINNING_CHAR + "Ende"
    case = world.case({"a.txt": text, "leer.txt": " \n", "Paket.zip": _zip_bytes({"b.txt": b"B"})})
    for run in RUNS[:2]:  # read, then from the text cache
        result = world.read(case, run)
        assert (result["a.txt"].entry.text, result["a.txt"].with_text) == (text[:-4], True)
        assert not result["leer.txt"].with_text and not result["Paket.zip"].with_text
        assert world.in_cache(_total(text)).text == text


# --- Archives ---------------------------------------------------------------------------------


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, content in members.items():
            zf.writestr(zipfile.ZipInfo(name, (2030, 3, 4, 10, 20, 30)), content)
    return buffer.getvalue()


def _with_archives(world, **config):
    return world.values(features={"archives": {"enabled": True, **config}})


def _archive_empty(values):
    root = archives.working_root(values)
    return not root.exists() or not any(root.iterdir())


def test_archive_members_are_read_like_loose_files(world):
    addon = _zip_bytes({"a.txt": b"Alpha", "Unter/b.txt": b"Beta", "bild.jpg": b"JPG"})
    case = world.case({"paket.zip": addon, "lose.txt": "Lose"})
    values = _with_archives(world)
    result = world.read(case, RUNS[0], values=values)
    assert list(result) == [
        "lose.txt",
        "paket.zip",
        "paket.zip › a.txt",
        "paket.zip › bild.jpg",
        "paket.zip › Unter/b.txt",
    ]
    archive = result["paket.zip"]
    assert archive.entry.kind == "archive" and archive.archive is None
    b = result["paket.zip › Unter/b.txt"]
    assert (b.entry.text, b.archive, b.member.path) == ("Beta", "paket.zip", "Unter/b.txt")
    assert b.member.date == datetime(2030, 3, 4, 10, 20, 30)
    assert result["paket.zip › bild.jpg"].entry.text == ""
    rel_paths = sorted(v.unit.rel_path for v in world.attempts())
    assert "paket.zip › Unter/b.txt" in rel_paths and "paket.zip" in rel_paths
    assert all(v.result is domain.Result.OK for v in world.attempts())
    assert _archive_empty(values)


def test_archive_is_read_only_once(world, monkeypatch):
    case = world.case({"paket.zip": _zip_bytes({"a.txt": b"Alpha"})})
    values = _with_archives(world)
    only_then = world.read(case, RUNS[0], values=values)
    places.trap(monkeypatch, "vbkb.tasks.archives.content")
    places.trap(monkeypatch, "vbkb.tasks.archives.fetch")
    then = world.read(case, RUNS[1], values=values)
    assert {w: r.entry for w, r in then.items()} == {w: r.entry for w, r in only_then.items()}
    assert all(r.from_cache for r in then.values())


def test_if_only_the_extract_is_missing_only_the_file_is_fetched(world, monkeypatch):
    addon = _zip_bytes({"a.txt": b"Alpha", "b.txt": b"Beta", "c.txt": b"Gamma"})
    case = world.case({"paket.zip": addon})
    values = _with_archives(world)
    world.read(case, RUNS[0], values=values)
    entry = world.locations.work_dir / text_cache.FOLDER / f"{_total(b'Beta')}.json"
    entry.unlink()
    fetched = places.with_write(monkeypatch, "vbkb.tasks.archives.fetch")
    places.trap(monkeypatch, "vbkb.tasks.archives.content")
    result = world.read(case, RUNS[1], values=values)
    assert [list(a.args[1]) for a in fetched.calls] == [["b.txt"]]
    assert result["paket.zip › b.txt"].entry.text == "Beta"
    assert _archive_empty(values)


def test_archive_content_without_path_is_not_remembered(world):
    addon = _zip_bytes({"a.txt": b"Alpha"})
    case = world.case({"paket.zip": addon})
    values = _with_archives(world)
    vanished = text_cache.ArchiveContent(
        path="weg.txt", size=3, date=datetime(2030, 1, 1), checksum=_total(b"rel_path")
    )
    text_cache.store(
        world.locations.work_dir,
        _total(addon),
        text_cache.Entry(
            kind="archive", text_source="zipfile", text="", truncated=False, content=(vanished,)
        ),
    )
    without = world.read(case, RUNS[0], values=values)["paket.zip › weg.txt"]
    assert without.error_type is ENVIRONMENT
    assert "not readable from the archive" in without.warning
    assert world.in_cache(_total(b"rel_path")) is None
    assert _result_in_ledger(world, "paket.zip › weg.txt") == [ENVIRONMENT]


def test_without_tar_exe_nothing_is_remembered(world, tmp_path):
    case = world.case({"paket.7z": b"7z irgendwas", "a.txt": "A"})
    values = world.values(
        features={"archives": {"enabled": True}},
        machine={"tar": str(tmp_path / "missing" / "tar.exe")},
    )
    without = world.read(case, RUNS[0], values=values)["paket.7z"]
    assert without.error_type is ENVIRONMENT and "tar missing" in without.warning
    assert world.in_cache(_total(b"7z irgendwas")) is None
    assert _result_in_ledger(world, "paket.7z") == [ENVIRONMENT]


def test_broken_archive_is_no_error(world):
    case = world.case({"kaputt.zip": b"PK\x03\x04 kein Archiv"})
    result = world.read(case, RUNS[0], values=_with_archives(world))
    archive = result["kaputt.zip"]
    assert archive.entry.content == () and archive.entry.warning.startswith(
        "Gepackte Datei nicht lesbar"
    )
    assert list(result) == ["kaputt.zip"]
    assert _result_in_ledger(world, "kaputt.zip") == [domain.Result.OK]


def test_feature_archives_off_opens_nothing(world, monkeypatch):
    case = world.case({"paket.zip": _zip_bytes({"a.txt": b"A"})})
    places.trap(monkeypatch, "vbkb.tasks.archives.content")
    values = world.values(features={"archives": {"enabled": False}})
    result = world.read(case, RUNS[0], values=values)
    assert list(result) == ["paket.zip"]
    archive = result["paket.zip"]
    assert archive.entry.kind == "archive"
    assert archive.entry.warning == "feature archive off — content not read"
    assert world.attempts() == []
    assert world.in_cache(archive.checksum) is None


def test_nested_archives_down_to_the_depth_limit(world):
    inside = _zip_bytes({"c.zip": _zip_bytes({"x.txt": b"depth"}), "b.txt": b"Mitte"})
    case = world.case({"a.zip": _zip_bytes({"b.zip": inside})})
    values = _with_archives(world, depth=2)
    result = world.read(case, RUNS[0], values=values)
    assert list(result) == [
        "a.zip",
        "a.zip › b.zip",
        "a.zip › b.zip › b.txt",
        "a.zip › b.zip › c.zip",
    ]
    assert result["a.zip › b.zip › b.txt"].entry.text == "Mitte"
    assert result["a.zip › b.zip › b.txt"].archive == "a.zip › b.zip"
    too_depth = result["a.zip › b.zip › c.zip"]
    assert too_depth.entry.warning == "nested too deeply, content not captured"
    assert world.in_cache(too_depth.checksum) is None
    assert _archive_empty(values)
    once_more = world.read(case, RUNS[1], values=values)
    assert {w: r.entry for w, r in once_more.items()} == {w: r.entry for w, r in result.items()}


def test_given_up_member_is_not_fetched(world, monkeypatch):
    case = world.case({"paket.zip": _zip_bytes({"a.txt": b"A", "b.txt": b"B"})})
    values = _with_archives(world)
    replace = Replace(monkeypatch, {"b.txt": _raises(reader.ToolError, "broken", 1)})
    for run in RUNS[:2]:
        assert world.read(case, run, values=values)["paket.zip › b.txt"].error_type is ERROR
    replace.calls.clear()
    fetched = places.with_write(monkeypatch, "vbkb.tasks.archives.fetch")
    result = world.read(case, RUNS[2], values=values)
    assert result["paket.zip › b.txt"].abandon is tally_rule.FailType.ERROR
    assert fetched.calls == [] and replace.calls == []


def _post(attachments: dict[str, bytes], *, inside: dict[str, bytes] | None = None) -> bytes:
    """A mail with PDF attachments; `innen` adds a forwarded mail."""
    message = email.message.EmailMessage(policy=email.policy.default)
    message["Subject"] = "Unterlagen"
    message["From"] = "erika@example.org"
    message["Date"] = "Mon, 13 May 2024 10:15:00 +0200"
    message.set_content("Guten Tag,\nanbei die Unterlagen.\n")
    for name, data in attachments.items():
        message.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    if inside is not None:
        forwarding = email.message.EmailMessage(policy=email.policy.default)
        forwarding["Subject"] = "Weitergeleitet"
        forwarding.set_content("Innen.\n")
        for name, data in inside.items():
            forwarding.add_attachment(data, maintype="application", subtype="pdf", filename=name)
        message.add_attachment(forwarding)
    return message.as_bytes()


class _PdfReader:
    """Replaces `reader.read` for PDF (the text is the content of the file) and counts every call
    per content; the real reader reads other files."""

    def __init__(self, monkeypatch) -> None:
        self.real = reader.read
        self.was_read: list[bytes] = []
        monkeypatch.setattr(reader, "read", self)

    def __call__(self, path, *, values):
        if Path(path).suffix != ".pdf":
            return self.real(path, values=values)
        data = Path(path).read_bytes()
        self.was_read.append(data)
        return reader.WasRead(kind="pdf", text_source="pdftotext", text=data.decode())


def test_mail_attachments_are_read_like_archive_members(world, monkeypatch):
    pdf = _PdfReader(monkeypatch)
    post = _post({"Eins.pdf": b"Text eins", "Zwei.pdf": b"Text zwei"})
    case = world.case({"Post.eml": post})
    values = _with_archives(world)
    places.trap(monkeypatch, "vbkb.tasks.archives.fetch")
    places.trap(monkeypatch, "vbkb.tasks.archives.content")
    result = world.read(case, RUNS[0], values=values)
    assert list(result) == ["Post.eml", "Post.eml › Eins.pdf", "Post.eml › Zwei.pdf"]
    mail = result["Post.eml"]
    assert mail.entry.kind == "eml" and mail.entry.subject == "Unterlagen"
    assert [a.name for a in mail.entry.attachments] == ["Eins.pdf", "Zwei.pdf"]
    one = result["Post.eml › Eins.pdf"]
    assert (one.archive, one.member.path, one.entry.text) == (
        "Post.eml",
        "Eins.pdf",
        "Text eins",
    )
    assert world.in_cache(_total(b"Text zwei")).text == "Text zwei"
    assert [m.path for m in world.in_cache(_total(post)).content] == ["Eins.pdf", "Zwei.pdf"]
    assert sorted(pdf.was_read) == [b"Text eins", b"Text zwei"]
    assert _archive_empty(values)


def test_loose_attachment_is_not_read_twice(world, monkeypatch):
    pdf = _PdfReader(monkeypatch)
    post = _post({"Eins.pdf": b"Text eins", "Zwei.pdf": b"Text zwei"})
    case = world.case({"Post.eml": post, "Ablage/Eins.pdf": b"Text eins"})
    fetched = places.with_write(monkeypatch, "vbkb.tasks.reader.attachment_fetch")
    result = world.read(case, RUNS[0], values=_with_archives(world))
    assert sorted(pdf.was_read) == [b"Text eins", b"Text zwei"]
    assert [list(a.args[1]) for a in fetched.calls] == [["Zwei.pdf"]]
    assert result["Post.eml › Eins.pdf"].from_cache
    rel_paths = [v.unit.rel_path for v in world.attempts()]
    assert "Post.eml › Eins.pdf" not in rel_paths and rel_paths.count("Post.eml › Zwei.pdf") == 1


def test_mail_is_read_only_once(world, monkeypatch):
    post = _post({"Eins.pdf": b"Text eins"}, inside={"Innen.pdf": b"Text innen"})
    case = world.case({"Post.eml": post})
    _PdfReader(monkeypatch)
    values = _with_archives(world)
    only_then = world.read(case, RUNS[0], values=values)
    assert list(only_then) == [
        "Post.eml",
        "Post.eml › Eins.pdf",
        "Post.eml › Weitergeleitet/Innen.pdf",
    ]
    assert only_then["Post.eml › Weitergeleitet/Innen.pdf"].entry.text == "Text innen"
    places.trap(monkeypatch, "vbkb.tasks.reader.read")
    places.trap(monkeypatch, "vbkb.tasks.reader.attachment_fetch")
    then = world.read(case, RUNS[1], values=values)
    assert {w: r.entry for w, r in then.items()} == {w: r.entry for w, r in only_then.items()}
    assert all(r.from_cache for r in then.values())


def test_feature_archives_off_reads_the_mail_as_before(world, monkeypatch):
    pdf = _PdfReader(monkeypatch)
    case = world.case({"Post.eml": _post({"Eins.pdf": b"Text eins"})})
    places.trap(monkeypatch, "vbkb.tasks.reader.attachment_fetch")
    values = world.values(features={"archives": {"enabled": False}})
    result = world.read(case, RUNS[0], values=values)
    assert list(result) == ["Post.eml"]
    assert result["Post.eml"].entry.text == "Guten Tag,\nanbei die Unterlagen.\n"
    assert pdf.was_read == []
    assert [v.unit.rel_path for v in world.attempts()] == ["Post.eml"]


def test_members_are_read_as_whole_as_loose_files(world):
    """Contents of mails and archives come whole into the text cache, not only their beginning."""
    texts = {name: f"{name} " * 2000 for name in ("Lose", "Anhang", "Inhalt")}
    assert all(len(text) > document_rule.BEGINNING_CHAR for text in texts.values())
    case = world.case(
        {
            "Lose.txt": texts["Lose"],
            "Post.eml": _post({"Anhang.txt": texts["Anhang"].encode()}),
            "paket.zip": _zip_bytes({"Inhalt.txt": texts["Inhalt"].encode()}),
        }
    )
    result = world.read(case, RUNS[0], values=_with_archives(world))
    for rel_path, name in (
        ("Lose.txt", "Lose"),
        ("Post.eml › Anhang.txt", "Anhang"),
        ("paket.zip › Inhalt.txt", "Inhalt"),
    ):
        entry = world.in_cache(_total(texts[name]))
        beginning = texts[name][: document_rule.BEGINNING_CHAR]
        assert dataclasses.replace(entry, text=beginning) == result[rel_path].entry
        assert entry.text == texts[name] and not entry.truncated


def test_work_dir_stays_free_of_leftovers(world):
    case = world.case({"a.txt": "A", "paket.zip": _zip_bytes({"b.txt": b"B"})})
    world.read(case, RUNS[0], values=world.values(features={"archives": {"enabled": False}}))
    assert os.listdir(world.locations.work_dir) == ["texts"]


def _docx_bytes(text: str) -> bytes:
    document = docx.Document()
    document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("name", "content"),
    [("Vertrag.txt", b"Werkvertrag"), ("Vertrag.docx", _docx_bytes("Werkvertrag"))],
    ids=["txt", "docx"],
)
def test_added_extension_gets_the_text(world, name, content):
    case = world.case({"Vertrag": content})
    assert world.read(case, RUNS[0])["Vertrag"].entry.text == ""
    (case / "Vertrag").rename(case / name)
    result = world.read(case, RUNS[1])[name]
    assert "Werkvertrag" in result.entry.text and not result.from_cache
    assert "Werkvertrag" in world.in_cache(_total(content)).text


def test_added_extension_opens_a_container(world):
    content = _zip_bytes({"a.txt": b"Alpha"})
    case = world.case({"Paket": content})
    values = _with_archives(world)
    world.read(case, RUNS[0], values=values)
    (case / "Paket").rename(case / "Paket.zip")
    result = world.read(case, RUNS[1], values=values)
    assert result["Paket.zip › a.txt"].entry.text == "Alpha"


@pytest.mark.parametrize("bare_first", [True, False], ids=["bare-first", "bare-last"])
def test_same_content_with_and_without_extension_in_two_cases(world, bare_first):
    bare = (world.case({"Angebot": "Angebotstext"}, "1370_Halle"), "Angebot", DOSSIER)
    named = (world.case({"Angebot.txt": "Angebotstext"}, "1371_Lager"), "Angebot.txt", "f" * 12)
    order = [bare, named] if bare_first else [named, bare]
    results = [
        world.read(case, run, dossier=dossier)[name]
        for (case, name, dossier), run in zip([*order, bare], RUNS, strict=False)
    ]
    # Read before the named file, the bare one has no text yet; it never takes it away again.
    first_text = "" if bare_first else "Angebotstext"
    assert [r.entry.text for r in results] == [first_text, "Angebotstext", "Angebotstext"]
    assert world.in_cache(_total("Angebotstext")).text == "Angebotstext"


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("Post.eml", _post({"Vertrag": b"Werkvertrag"})),
        ("paket.zip", _zip_bytes({"Vertrag": b"Werkvertrag"})),
    ],
    ids=["mail", "archive"],
)
def test_bare_attachment_leaves_the_loose_file_its_text(world, name, content):
    values = _with_archives(world)
    inside = world.read(world.case({name: content}, "1370_Halle"), RUNS[0], values=values)
    assert inside[f"{name} › Vertrag"].entry.text == ""
    loose = world.case({"Vertrag.txt": "Werkvertrag"}, "1371_Lager")
    result = world.read(loose, RUNS[1], values=values, dossier="f" * 12)
    assert result["Vertrag.txt"].entry.text == "Werkvertrag"


def test_file_without_reader_is_tried_only_once(world):
    case = world.case({"bild.jpg": b"JPG", "Vertrag": "Werkvertrag"})
    world.read(case, RUNS[0])
    beforehand = world.attempts()
    result = world.read(case, RUNS[1])
    assert all(r.from_cache and r.entry.text_source == "ohne-leser" for r in result.values())
    assert world.attempts() == beforehand


def test_mail_extension_without_reader_is_tried_only_once(world):
    case = world.case({"x.p7m": b"Signiert"})
    _with_archives(world)
    values = world.values(read={"mail_extensions": ["msg", "eml", "p7m"]})
    world.read(case, RUNS[0], values=values)
    beforehand = world.attempts()
    result = world.read(case, RUNS[1], values=values)
    assert result["x.p7m"].from_cache
    assert world.attempts() == beforehand


def test_member_named_like_an_extension_is_tried_only_once(world):
    case = world.case({"paket.zip": _zip_bytes({".pdf": b"PDF"})})
    values = _with_archives(world)
    world.read(case, RUNS[0], values=values)
    beforehand = world.attempts()
    result = world.read(case, RUNS[1], values=values)
    assert result["paket.zip › .pdf"].from_cache
    assert world.attempts() == beforehand
