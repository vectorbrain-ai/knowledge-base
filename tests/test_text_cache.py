"""Tests for `storage.text_cache`: read text by checksum.

The text cache holds only read text, never an error, and no reader version. An entry is valid
or not there; writing is atomic. If storing fails, that costs only a new reading, never the
run.
"""

import json
import logging
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.environment import access, places
from vbkb import domain
from vbkb.base import checksum, clock, files
from vbkb.storage import text_cache

only_windows = pytest.mark.skipif(sys.platform != "win32", reason="Sperren nach Windows-Art")

TOTAL = checksum.from_bytes(b"Inhalt der Datei")
OTHER = checksum.from_bytes(b"anderer Inhalt")


def _total(text: str) -> str:
    return checksum.from_bytes(text.encode("utf-8"))


def _entry(**fields: Any) -> text_cache.Entry:
    values: dict[str, Any] = {
        "kind": "txt",
        "text_source": "text",
        "text": "Bauvertrag zwischen den Parteien",
        "truncated": False,
    }
    values.update(fields)
    return text_cache.Entry(**values)


def _mail() -> text_cache.Entry:
    return _entry(
        kind="eml",
        text_source="mail",
        text="Guten Tag,\nanbei die Pläne für Brückenlager „Süd“.\n",
        truncated=True,
        warning="Text gekappt",
        subject="Anfrage Brückenlager",
        sender="Müller <mueller@example.org>",
        date_mail=datetime(2030, 2, 1, 9, 15, 0),
        attachments=(domain.Attachment(name="Plan.pdf", checksum=_total("plan")),),
    )


def _archive() -> text_cache.Entry:
    return _entry(
        kind="archive",
        text_source="zip",
        text="",
        content=(
            text_cache.ArchiveContent(
                path="Berichte/Bericht 1.txt",
                size=120,
                date=datetime(2029, 1, 2, 3, 4, 5),
                checksum=_total("bericht 1"),
            ),
            text_cache.ArchiveContent(
                path="leer.txt", size=0, date=datetime(2029, 1, 2, 3, 4, 6), checksum=OTHER
            ),
        ),
    )


def _pdf() -> text_cache.Entry:
    return _entry(
        kind="scan-pdf",
        text_source="ocr",
        text="Seite 1\fSeite 2",
        truncated=True,
        ocr_limit=2,
        pages_failed=True,
    )


def _path(work_dir: Path, total: str = TOTAL) -> Path:
    return work_dir / "texts" / f"{total}.json"


def _file_in_cache(work_dir: Path) -> list[str]:
    return sorted(
        str(Path(root, name).relative_to(work_dir)).replace("\\", "/")
        for root, _, names in os.walk(work_dir)
        for name in names
    )


@pytest.fixture
def without_pause(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Retrying the replace does not really wait; the pauses are recorded."""
    pauses: list[float] = []
    monkeypatch.setattr(clock, "sleep", pauses.append)
    return pauses


# --- Round trip ------------------------------------------------------------------------------


def test_unknown_checksum_is_not_there(tmp_path):
    """An unknown checksum means "not there", not an error,
    even without `texts\\`."""
    assert text_cache.read(tmp_path, TOTAL) is None
    assert text_cache.store(tmp_path, OTHER, _entry())
    assert text_cache.read(tmp_path, TOTAL) is None


@pytest.mark.parametrize(
    "entry",
    [
        _entry(),
        _entry(truncated=True, text="x" * 5000),
        _entry(text=""),
        _mail(),
        _archive(),
        _pdf(),
        _entry(kind="doc", text_source="libreoffice", text="Ein Brief mit Text."),
        _entry(text="Umlaute äöüß „Zitat“ – €\r\nZeile\tTab\x00Null"),
        _entry(text="Ersatzzeichen \udc80 aus einem Windows-Pfad"),
    ],
    ids=[
        "simply",
        "truncated",
        "empty",
        "mail",
        "archive",
        "pdf",
        "doc",
        "umlauts",
        "replace_char",
    ],
)
def test_round_trip(tmp_path, entry):
    """Read text comes back unchanged."""
    assert text_cache.store(tmp_path, TOTAL, entry) is True
    assert text_cache.read(tmp_path, TOTAL) == entry


def test_location_and_shape_of_the_file(tmp_path):
    """`texts\\<checksum>.json` with exactly the fields, empty
    means `null` or empty list; no reader version, no error field, no location of the file."""
    text_cache.store(tmp_path, TOTAL, _mail())
    assert _file_in_cache(tmp_path) == [f"texts/{TOTAL}.json"]
    value = json.loads(_path(tmp_path).read_text(encoding="utf-8"))
    assert value == {
        "kind": "eml",
        "text_source": "mail",
        "text": "Guten Tag,\nanbei die Pläne für Brückenlager „Süd“.\n",
        "truncated": True,
        "warning": "Text gekappt",
        "subject": "Anfrage Brückenlager",
        "sender": "Müller <mueller@example.org>",
        "date_mail": "2030-02-01T09:15:00",
        "attachments": [{"name": "Plan.pdf", "checksum": _total("plan")}],
        "content": [],
        "ocr_limit": None,
        "pages_failed": False,
    }


def test_shape_of_the_archive_content(tmp_path):
    text_cache.store(tmp_path, TOTAL, _archive())
    value = json.loads(_path(tmp_path).read_text(encoding="utf-8"))
    assert value["content"][0] == {
        "path": "Berichte/Bericht 1.txt",
        "size": 120,
        "date": "2029-01-02T03:04:05",
        "checksum": _total("bericht 1"),
    }


def test_new_entry_replaces_the_old_one(tmp_path):
    text_cache.store(tmp_path, TOTAL, _entry(text="old"))
    text_cache.store(tmp_path, TOTAL, _entry(text="new"))
    assert text_cache.read(tmp_path, TOTAL).text == "new"
    assert _file_in_cache(tmp_path) == [f"texts/{TOTAL}.json"]


def test_entry_without_text_is_an_entry(tmp_path):
    """Read but without text (scan with nothing recognized, empty file) is an entry;
    it exists and comes back with empty text; the cache does not turn it into "not there"."""
    empty = _entry(kind="scan-pdf", text_source="ocr", text="")
    assert text_cache.store(tmp_path, TOTAL, empty) is True
    assert text_cache.read(tmp_path, TOTAL) == empty


# --- Only read text --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry",
    [
        _entry(kind="doc", text_source=None, text=""),
        _entry(kind="doc", text_source="", text=""),
        _entry(kind="error", text_source="libreoffice", text=""),
    ],
    ids=["without_source", "empty_source", "error"],
)
def test_substitute_entry_is_not_stored(tmp_path, entry):
    """A substitute entry without a reading (reading failed) is
    not read text. It is a caller error: `ValueError`, nothing is created."""
    with pytest.raises(ValueError):
        text_cache.store(tmp_path, TOTAL, entry)
    assert text_cache.read(tmp_path, TOTAL) is None
    assert not (tmp_path / "texts").exists()


@pytest.mark.parametrize(
    "entry",
    [
        _entry(kind=""),
        _entry(text=None),
        _entry(truncated="no"),
        _entry(warning=""),
        _entry(subject=""),
        _entry(date_mail=datetime(2030, 1, 1, 8, 0, 0, 500)),
        _entry(attachments=[domain.Attachment(name="a.pdf", checksum=OTHER)]),
        _entry(attachments=(domain.Attachment(name="a.pdf", checksum="abc"),)),
        _entry(
            content=(
                text_cache.ArchiveContent(
                    path="a.txt", size=-1, date=datetime(2029, 1, 1), checksum=OTHER
                ),
            )
        ),
    ],
    ids=[
        "kind_empty",
        "text_none",
        "truncated_text",
        "warning_empty",
        "subject_empty",
        "time_fraction",
        "list_instead_tuple",
        "attachment_checksum",
        "size_negativ",
    ],
)
def test_what_would_not_come_back_valid_is_rejected(tmp_path, entry):
    """What would not come back exactly like this on reading is `ValueError`;
    the old entry stays."""
    old = _entry(text="old")
    text_cache.store(tmp_path, TOTAL, old)
    with pytest.raises(ValueError):
        text_cache.store(tmp_path, TOTAL, entry)
    assert text_cache.read(tmp_path, TOTAL) == old


@pytest.mark.parametrize("total", [None, "", "abc", TOTAL.upper(), TOTAL + "0", "../" + TOTAL])
def test_no_entry_without_a_valid_checksum(tmp_path, total):
    for call in (
        lambda: text_cache.store(tmp_path, total, _entry()),
        lambda: text_cache.read(tmp_path, total),
    ):
        with pytest.raises(ValueError):
            call()
    assert _file_in_cache(tmp_path) == []


def test_no_entry_is_no_entry(tmp_path):
    with pytest.raises(ValueError):
        text_cache.store(tmp_path, TOTAL, {"kind": "txt"})


# --- Valid or not there ----------------------------------------------------------------------


def _valid() -> dict[str, Any]:
    return {
        "kind": "txt",
        "text_source": "text",
        "text": "Inhalt",
        "truncated": False,
        "warning": None,
        "subject": None,
        "sender": None,
        "date_mail": None,
        "attachments": [],
        "content": [],
        "ocr_limit": None,
        "pages_failed": False,
    }


def _with(**fields: Any) -> dict[str, Any]:
    value = _valid()
    value.update(fields)
    return value


def _without(field: str) -> dict[str, Any]:
    value = _valid()
    del value[field]
    return value


CORRUPT: dict[str, Any] = {
    "empty": b"",
    "none_json": b"{nicht json",
    "truncate": json.dumps(_valid()).encode()[:40],
    "none_utf8": b'{"kind": "\xff"}',
    "null": b"null",
    "list": b"[]",
    "figure": b"42",
    "nan": json.dumps(_with(text="x")).replace('"x"', "NaN").encode(),
    "field_too_much": _with(version=2),
    "error_type": _with(error_type="error"),
    "depth": _with(depth=True),
    "without_kind": _without("kind"),
    "without_text": _without("text"),
    "without_truncated": _without("truncated"),
    "without_mail_field": _without("subject"),
    "without_content": _without("content"),
    "without_ocr_limit": _without("ocr_limit"),
    "without_pages_failed": _without("pages_failed"),
    "pages_failed_figure": _with(pages_failed=1),
    "kind_error": _with(kind="error"),
    "kind_empty": _with(kind=""),
    "source_empty": _with(text_source=None),
    "text_figure": _with(text=3),
    "truncated_null": _with(truncated=None),
    "truncated_figure": _with(truncated=1),
    "ocr_limit_zero": _with(ocr_limit=0),
    "ocr_limit_yes": _with(ocr_limit=True),
    "ocr_limit_text": _with(ocr_limit="30"),
    "warning_leerer_text": _with(warning=""),
    "date_mail_zone": _with(date_mail="2030-01-01T08:00:00+01:00"),
    "date_mail_day": _with(date_mail="2030-01-01"),
    "attachment_null": _with(attachments=None),
    "attachment_field_too_much": _with(attachments=[{"name": "a", "checksum": OTHER, "x": 1}]),
    "content_hash": _with(
        content=[{"path": "a", "size": 1, "date": "2029-01-01T00:00:00", "hash": OTHER}]
    ),
    "content_size_bool": _with(
        content=[{"path": "a", "size": True, "date": "2029-01-01T00:00:00", "checksum": OTHER}]
    ),
    "content_without_date": _with(
        content=[{"path": "a", "size": 1, "date": None, "checksum": OTHER}]
    ),
}


@pytest.mark.parametrize("content", CORRUPT.values(), ids=CORRUPT.keys())
def test_broken_entry_counts_as_not_there(tmp_path, content):
    """A half-written or broken entry is "not there" (is read again),
    not a crash; an old format is not present."""
    path = _path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())
    assert text_cache.read(tmp_path, TOTAL) is None


def test_control_sample_valid_by_hand(tmp_path):
    path = _path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(_valid()).encode())
    assert text_cache.read(tmp_path, TOTAL) == _entry(text="Inhalt")


def test_half_written_entry_is_valid_again_after_storing_anew(tmp_path):
    path = _path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(json.dumps(_valid()).encode()[:30])
    assert text_cache.read(tmp_path, TOTAL) is None
    assert text_cache.store(tmp_path, TOTAL, _entry())
    assert text_cache.read(tmp_path, TOTAL) == _entry()


@only_windows
def test_locked_entry_raises_oserror_instead_of_not_there(tmp_path):
    """Not readable is not "not there": a locked entry raises `OSError`."""
    text_cache.store(tmp_path, TOTAL, _entry())
    with access.locked(_path(tmp_path)), pytest.raises(OSError):
        text_cache.read(tmp_path, TOTAL)


# --- Atomic, and storing never costs the run -------------------------------------------------


def test_no_tmp_leftover(tmp_path):
    """Atomic writing leaves no `.tmp`."""
    text_cache.store(tmp_path, TOTAL, _entry())
    text_cache.store(tmp_path, TOTAL, _entry(text="twice"))
    assert _file_in_cache(tmp_path) == [f"texts/{TOTAL}.json"]


def test_creates_its_folders_but_not_the_work_dir(tmp_path, caplog):
    """The cache creates the folder `texts\\`; a missing work dir costs only the entry (warning),
    it is not created anew."""
    work_dir = tmp_path / "tasks"
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert text_cache.store(work_dir, TOTAL, _entry()) is False
    assert not work_dir.exists()
    assert TOTAL in caplog.text
    work_dir.mkdir()
    assert text_cache.store(work_dir, TOTAL, _entry()) is True
    assert _path(work_dir).is_file()


def test_short_conflict_on_replace_is_retried(tmp_path, monkeypatch, without_pause):
    """A briefly held target (Windows
    `PermissionError`) does not cost the entry."""
    text_cache.store(tmp_path, TOTAL, _entry(text="old"))
    place = places.feed(
        monkeypatch, "os.replace", error=PermissionError(13, "Zugriff verweigert"), on=1
    )
    assert text_cache.store(tmp_path, TOTAL, _entry(text="new")) is True
    assert place.triggered == 1
    assert len(place.calls) == 2
    assert without_pause == [files.REPLACE_PAUSE_S]
    assert text_cache.read(tmp_path, TOTAL).text == "new"
    assert _file_in_cache(tmp_path) == [f"texts/{TOTAL}.json"]


def test_permanently_held_target_does_not_abort_the_run(
    tmp_path, monkeypatch, caplog, without_pause
):
    """Storing does not raise, reports a
    warning, the old entry stays, no `.tmp` is left behind."""
    text_cache.store(tmp_path, TOTAL, _entry(text="old"))
    places.feed(
        monkeypatch,
        "os.replace",
        error=PermissionError(13, "Zugriff verweigert"),
        on=1,
        permanent=True,
    )
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert text_cache.store(tmp_path, TOTAL, _entry(text="new")) is False
    assert len(without_pause) == files.REPLACE_ATTEMPTS - 1
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    assert TOTAL in caplog.text
    assert "Zugriff verweigert" in caplog.text
    monkeypatch.undo()
    assert text_cache.read(tmp_path, TOTAL).text == "old"
    assert _file_in_cache(tmp_path) == [f"texts/{TOTAL}.json"]


@only_windows
def test_really_locked_target(tmp_path, without_pause, caplog):
    """The same with a real lock on the target (a reader holds the file open)."""
    text_cache.store(tmp_path, TOTAL, _entry(text="old"))
    with access.locked(_path(tmp_path)), caplog.at_level(logging.WARNING, logger="vbkb"):
        assert text_cache.store(tmp_path, TOTAL, _entry(text="new")) is False
    assert TOTAL in caplog.text
    assert text_cache.read(tmp_path, TOTAL).text == "old"
    assert _file_in_cache(tmp_path) == [f"texts/{TOTAL}.json"]


def test_full_disk_costs_only_the_entry(tmp_path, monkeypatch, caplog):
    """Part of the text cache for "a write error is no read error": disk full -> no
    error upwards, a warning in the log, nothing is left half there."""
    places.feed(monkeypatch, "vbkb.base.files._file_write", error=places.disk_full())
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert text_cache.store(tmp_path, TOTAL, _entry()) is False
    assert "nicht genügend Speicherplatz" in caplog.text
    assert caplog.records[0].name == "vbkb.storage.text_cache"
    assert _file_in_cache(tmp_path) == []
    assert text_cache.read(tmp_path, TOTAL) is None


def test_crash_during_replace_leaves_the_old_entry(tmp_path, monkeypatch):
    """If the process dies during the replace, the old entry is fully there; the crash is not
    swallowed."""
    text_cache.store(tmp_path, TOTAL, _entry(text="old"))
    places.feed(monkeypatch, "os.replace")
    with pytest.raises(places.ProcessDies):
        text_cache.store(tmp_path, TOTAL, _entry(text="new"))
    monkeypatch.undo()
    assert text_cache.read(tmp_path, TOTAL).text == "old"


def test_eight_threads_on_the_same_entry(tmp_path):
    """Eight readers store the same entry at the same time
    (empty files, same checksum), without error; afterwards it is readable."""
    empty = _entry(text="")
    start = threading.Barrier(8)
    error: list[Exception] = []
    results: list[bool] = []

    def store() -> None:
        start.wait()
        try:
            results.append(text_cache.store(tmp_path, TOTAL, empty))
        except Exception as failure:
            error.append(failure)

    threads = [threading.Thread(target=store) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert error == []
    assert results == [True] * 8
    assert text_cache.read(tmp_path, TOTAL) == empty
    assert _file_in_cache(tmp_path) == [f"texts/{TOTAL}.json"]


def test_many_threads_many_entries(tmp_path):
    totals = [_total(f"datei {i}") for i in range(16)]
    threads = [
        threading.Thread(
            target=text_cache.store,
            args=(tmp_path, total, _entry(text=f"Text {i}")),
        )
        for i, total in enumerate(totals)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for i, total in enumerate(totals):
        assert text_cache.read(tmp_path, total).text == f"Text {i}"
