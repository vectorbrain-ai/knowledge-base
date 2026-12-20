"""Tests for `storage.text_cache`: read text by checksum and depth (beginning, full).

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
DEPTHS = (text_cache.BEGINNING, text_cache.FULL)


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


def _pdf_full() -> text_cache.Entry:
    return _entry(
        kind="scan-pdf", text_source="ocr", text="Seite 1\fSeite 2", ocr_mode="alle-seiten"
    )


def _path(work_dir: Path, depth: str, total: str = TOTAL) -> Path:
    return work_dir / "texts" / depth / f"{total}.json"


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


@pytest.mark.parametrize("depth", DEPTHS)
def test_unknown_checksum_is_not_there(tmp_path, depth):
    """An unknown checksum means "not there", not an error,
    even without `texts\\`."""
    assert text_cache.read(tmp_path, depth, TOTAL) is None
    assert text_cache.present(tmp_path, depth, TOTAL) is False
    assert text_cache.store(tmp_path, depth, OTHER, _entry())
    assert text_cache.read(tmp_path, depth, TOTAL) is None


@pytest.mark.parametrize(
    "entry",
    [
        _entry(),
        _entry(truncated=True, text="x" * 5000),
        _entry(text=""),
        _mail(),
        _archive(),
        _entry(kind="doc", text_source="libreoffice", text="Ein Brief mit Text."),
        _entry(text="Umlaute äöüß „Zitat“ – €\r\nZeile\tTab\x00Null"),
        _entry(text="Ersatzzeichen \udc80 aus einem Windows-Pfad"),
    ],
    ids=["simply", "truncated", "empty", "mail", "archive", "doc", "umlauts", "replace_char"],
)
def test_round_trip_beginning(tmp_path, entry):
    """Read text comes back unchanged."""
    assert text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, entry) is True
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL) == entry
    assert text_cache.present(tmp_path, text_cache.BEGINNING, TOTAL) is True


@pytest.mark.parametrize("entry", [_pdf_full(), _entry(), _mail(), _archive()])
def test_round_trip_full(tmp_path, entry):
    """The same for the full text; for PDF with `ocr_mode`."""
    assert text_cache.store(tmp_path, text_cache.FULL, TOTAL, entry) is True
    assert text_cache.read(tmp_path, text_cache.FULL, TOTAL) == entry


def test_location_and_shape_of_the_file(tmp_path):
    """`texts\\<depth>\\<checksum>.json` with exactly the fields, empty
    means `null` or empty list; no reader version, no error field, no location of the file."""
    text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, _mail())
    assert _file_in_cache(tmp_path) == [f"texts/beginning/{TOTAL}.json"]
    value = json.loads(_path(tmp_path, "beginning").read_text(encoding="utf-8"))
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
        "ocr_mode": None,
    }


def test_shape_of_the_archive_content(tmp_path):
    text_cache.store(tmp_path, text_cache.FULL, TOTAL, _archive())
    value = json.loads(_path(tmp_path, "full").read_text(encoding="utf-8"))
    assert value["content"][0] == {
        "path": "Berichte/Bericht 1.txt",
        "size": 120,
        "date": "2029-01-02T03:04:05",
        "checksum": _total("bericht 1"),
    }


def test_new_entry_replaces_the_old_one(tmp_path):
    text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, _entry(text="old"))
    text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, _entry(text="new"))
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL).text == "new"
    assert _file_in_cache(tmp_path) == [f"texts/beginning/{TOTAL}.json"]


# --- Beginning and full kept apart -----------------------------------------------------------


def test_beginning_and_full_are_stored_separately(tmp_path):
    """ "Full" never overwrites "beginning" and vice versa."""
    beginning = _entry(text="Anfang", truncated=True)
    full = _entry(text="Anfang und der ganze Rest", truncated=False)
    text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, beginning)
    text_cache.store(tmp_path, text_cache.FULL, TOTAL, full)
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL) == beginning
    assert text_cache.read(tmp_path, text_cache.FULL, TOTAL) == full

    text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, _entry(text="neuer Anfang"))
    assert text_cache.read(tmp_path, text_cache.FULL, TOTAL) == full
    text_cache.store(tmp_path, text_cache.FULL, TOTAL, _entry(text="neu voll"))
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL).text == "neuer Anfang"


def test_only_beginning_means_full_is_not_there(tmp_path):
    """Whether the full text is present is
    told by the cache per depth, without loading any text."""
    text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, _entry())
    assert text_cache.present(tmp_path, text_cache.BEGINNING, TOTAL) is True
    assert text_cache.present(tmp_path, text_cache.FULL, TOTAL) is False
    assert text_cache.read(tmp_path, text_cache.FULL, TOTAL) is None


def test_present_loads_no_text(tmp_path, monkeypatch):
    """`present` opens no entry."""
    text_cache.store(tmp_path, text_cache.FULL, TOTAL, _entry(text="x" * 100_000))
    trap = places.trap(monkeypatch, "vbkb.base.files.read_bytes")
    assert text_cache.present(tmp_path, text_cache.FULL, TOTAL) is True
    assert text_cache.present(tmp_path, text_cache.FULL, OTHER) is False
    assert trap.calls == []


def test_entry_without_text_is_an_entry(tmp_path):
    """Read but without text (scan with nothing recognized, empty file) is an entry;
    it exists and comes back with empty text; the cache does not turn it into "not there"."""
    for depth in DEPTHS:
        empty = _entry(kind="scan-pdf", text_source="ocr", text="")
        assert text_cache.store(tmp_path, depth, TOTAL, empty) is True
        assert text_cache.present(tmp_path, depth, TOTAL) is True
        assert text_cache.read(tmp_path, depth, TOTAL) == empty


# --- Only read text --------------------------------------------------------------------------


@pytest.mark.parametrize("depth", DEPTHS)
@pytest.mark.parametrize(
    "entry",
    [
        _entry(kind="doc", text_source=None, text=""),
        _entry(kind="doc", text_source="", text=""),
        _entry(kind="error", text_source="libreoffice", text=""),
    ],
    ids=["without_source", "empty_source", "error"],
)
def test_substitute_entry_is_not_stored(tmp_path, depth, entry):
    """A substitute entry without a reading (reading failed) is
    not read text. It is a caller error: `ValueError`, nothing is created."""
    with pytest.raises(ValueError):
        text_cache.store(tmp_path, depth, TOTAL, entry)
    assert text_cache.read(tmp_path, depth, TOTAL) is None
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
        _entry(ocr_mode="alle-seiten"),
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
        "ocr_mode_at_beginning",
    ],
)
def test_what_would_not_come_back_valid_is_rejected(tmp_path, entry):
    """What would not come back exactly like this on reading is `ValueError`;
    the old entry stays."""
    old = _entry(text="old")
    text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, old)
    with pytest.raises(ValueError):
        text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, entry)
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL) == old


@pytest.mark.parametrize("total", [None, "", "abc", TOTAL.upper(), TOTAL + "0", "../" + TOTAL])
def test_no_entry_without_a_valid_checksum(tmp_path, total):
    for call in (
        lambda: text_cache.store(tmp_path, text_cache.BEGINNING, total, _entry()),
        lambda: text_cache.read(tmp_path, text_cache.BEGINNING, total),
        lambda: text_cache.present(tmp_path, text_cache.BEGINNING, total),
    ):
        with pytest.raises(ValueError):
            call()
    assert _file_in_cache(tmp_path) == []


@pytest.mark.parametrize("depth", [None, "", "depth", "Anfang", "v1", "../manifests"])
def test_only_two_depths(tmp_path, depth):
    """No reader version, no reading mode: only `beginning` and `full`."""
    with pytest.raises(ValueError):
        text_cache.store(tmp_path, depth, TOTAL, _entry())
    with pytest.raises(ValueError):
        text_cache.read(tmp_path, depth, TOTAL)
    assert _file_in_cache(tmp_path) == []


def test_no_entry_is_no_entry(tmp_path):
    with pytest.raises(ValueError):
        text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, {"kind": "txt"})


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
        "ocr_mode": None,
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
    "without_ocr_mode": _without("ocr_mode"),
    "kind_error": _with(kind="error"),
    "kind_empty": _with(kind=""),
    "source_empty": _with(text_source=None),
    "text_figure": _with(text=3),
    "truncated_null": _with(truncated=None),
    "truncated_figure": _with(truncated=1),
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
    "ocr_mode_at_beginning": _with(ocr_mode="alle-seiten"),
}


@pytest.mark.parametrize("content", CORRUPT.values(), ids=CORRUPT.keys())
def test_broken_entry_counts_as_not_there(tmp_path, content):
    """A half-written or broken entry is "not there" (is read again),
    not a crash; an old format is not present."""
    path = _path(tmp_path, "beginning")
    path.parent.mkdir(parents=True)
    path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL) is None


def test_control_sample_valid_by_hand(tmp_path):
    path = _path(tmp_path, "beginning")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(_valid()).encode())
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL) == _entry(text="Inhalt")


def test_ocr_mode_in_the_full_entry_is_valid(tmp_path):
    path = _path(tmp_path, "full")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_with(ocr_mode="alle-seiten")), encoding="utf-8")
    assert text_cache.read(tmp_path, text_cache.FULL, TOTAL).ocr_mode == "alle-seiten"


def test_half_written_entry_is_valid_again_after_storing_anew(tmp_path):
    path = _path(tmp_path, "beginning")
    path.parent.mkdir(parents=True)
    path.write_bytes(json.dumps(_valid()).encode()[:30])
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL) is None
    assert text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, _entry())
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL) == _entry()


@only_windows
def test_locked_entry_raises_oserror_instead_of_not_there(tmp_path):
    """Not readable is not "not there": a locked entry raises `OSError`."""
    text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, _entry())
    with access.locked(_path(tmp_path, "beginning")), pytest.raises(OSError):
        text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL)


# --- Atomic, and storing never costs the run -------------------------------------------------


@pytest.mark.parametrize("depth", DEPTHS)
def test_no_tmp_leftover(tmp_path, depth):
    """Atomic writing leaves no `.tmp`."""
    text_cache.store(tmp_path, depth, TOTAL, _entry())
    text_cache.store(tmp_path, depth, TOTAL, _entry(text="twice"))
    assert _file_in_cache(tmp_path) == [f"texts/{depth}/{TOTAL}.json"]


def test_creates_its_folders_but_not_the_work_dir(tmp_path, caplog):
    """The cache creates the folder `texts\\`; a missing work dir costs only the entry (warning),
    it is not created anew."""
    work_dir = tmp_path / "tasks"
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert text_cache.store(work_dir, text_cache.FULL, TOTAL, _entry()) is False
    assert not work_dir.exists()
    assert TOTAL in caplog.text
    work_dir.mkdir()
    assert text_cache.store(work_dir, text_cache.FULL, TOTAL, _entry()) is True
    assert _path(work_dir, "full").is_file()


@pytest.mark.parametrize("depth", DEPTHS)
def test_short_conflict_on_replace_is_retried(tmp_path, monkeypatch, without_pause, depth):
    """A briefly held target (Windows
    `PermissionError`) does not cost the entry."""
    text_cache.store(tmp_path, depth, TOTAL, _entry(text="old"))
    place = places.feed(
        monkeypatch, "os.replace", error=PermissionError(13, "Zugriff verweigert"), on=1
    )
    assert text_cache.store(tmp_path, depth, TOTAL, _entry(text="new")) is True
    assert place.triggered == 1
    assert len(place.calls) == 2
    assert without_pause == [files.REPLACE_PAUSE_S]
    assert text_cache.read(tmp_path, depth, TOTAL).text == "new"
    assert _file_in_cache(tmp_path) == [f"texts/{depth}/{TOTAL}.json"]


@pytest.mark.parametrize("depth", DEPTHS)
def test_permanently_held_target_does_not_abort_the_run(
    tmp_path, monkeypatch, caplog, without_pause, depth
):
    """Storing does not raise, reports a
    warning, the old entry stays, no `.tmp` is left behind."""
    text_cache.store(tmp_path, depth, TOTAL, _entry(text="old"))
    places.feed(
        monkeypatch,
        "os.replace",
        error=PermissionError(13, "Zugriff verweigert"),
        on=1,
        permanent=True,
    )
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert text_cache.store(tmp_path, depth, TOTAL, _entry(text="new")) is False
    assert len(without_pause) == files.REPLACE_ATTEMPTS - 1
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    assert TOTAL in caplog.text and depth in caplog.text
    assert "Zugriff verweigert" in caplog.text
    monkeypatch.undo()
    assert text_cache.read(tmp_path, depth, TOTAL).text == "old"
    assert _file_in_cache(tmp_path) == [f"texts/{depth}/{TOTAL}.json"]


@only_windows
@pytest.mark.parametrize("depth", DEPTHS)
def test_really_locked_target(tmp_path, without_pause, caplog, depth):
    """The same with a real lock on the target (a reader holds the file open)."""
    text_cache.store(tmp_path, depth, TOTAL, _entry(text="old"))
    with access.locked(_path(tmp_path, depth)), caplog.at_level(logging.WARNING, logger="vbkb"):
        assert text_cache.store(tmp_path, depth, TOTAL, _entry(text="new")) is False
    assert TOTAL in caplog.text
    assert text_cache.read(tmp_path, depth, TOTAL).text == "old"
    assert _file_in_cache(tmp_path) == [f"texts/{depth}/{TOTAL}.json"]


def test_full_disk_costs_only_the_entry(tmp_path, monkeypatch, caplog):
    """Part of the text cache for "a write error is no read error": disk full -> no
    error upwards, a warning in the log, nothing is left half there."""
    places.feed(monkeypatch, "vbkb.base.files._file_write", error=places.disk_full())
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert text_cache.store(tmp_path, text_cache.BEGINNING, TOTAL, _entry()) is False
    assert "nicht genügend Speicherplatz" in caplog.text
    assert caplog.records[0].name == "vbkb.storage.text_cache"
    assert _file_in_cache(tmp_path) == []
    assert text_cache.read(tmp_path, text_cache.BEGINNING, TOTAL) is None


def test_crash_during_replace_leaves_the_old_entry(tmp_path, monkeypatch):
    """If the process dies during the replace, the old entry is fully there; the crash is not
    swallowed."""
    text_cache.store(tmp_path, text_cache.FULL, TOTAL, _entry(text="old"))
    places.feed(monkeypatch, "os.replace")
    with pytest.raises(places.ProcessDies):
        text_cache.store(tmp_path, text_cache.FULL, TOTAL, _entry(text="new"))
    monkeypatch.undo()
    assert text_cache.read(tmp_path, text_cache.FULL, TOTAL).text == "old"


@pytest.mark.parametrize("depth", DEPTHS)
def test_eight_threads_on_the_same_entry(tmp_path, depth):
    """Eight readers store the same entry at the same time
    (empty files, same checksum), without error; afterwards it is readable."""
    empty = _entry(text="")
    start = threading.Barrier(8)
    error: list[Exception] = []
    results: list[bool] = []

    def store() -> None:
        start.wait()
        try:
            results.append(text_cache.store(tmp_path, depth, TOTAL, empty))
        except Exception as failure:
            error.append(failure)

    threads = [threading.Thread(target=store) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert error == []
    assert results == [True] * 8
    assert text_cache.read(tmp_path, depth, TOTAL) == empty
    assert _file_in_cache(tmp_path) == [f"texts/{depth}/{TOTAL}.json"]


def test_many_threads_many_entries(tmp_path):
    totals = [_total(f"datei {i}") for i in range(16)]
    threads = [
        threading.Thread(
            target=text_cache.store,
            args=(tmp_path, DEPTHS[i % 2], total, _entry(text=f"Text {i}")),
        )
        for i, total in enumerate(totals)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for i, total in enumerate(totals):
        assert text_cache.read(tmp_path, DEPTHS[i % 2], total).text == f"Text {i}"
