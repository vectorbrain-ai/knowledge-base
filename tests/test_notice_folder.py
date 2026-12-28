"""Tests for `storage.notice_folder`: own entries `anf-<art>-<Vorgang>.json` per workstation.

The scan machine touches only its own prefixes; entries of other origin (other add-ons,
foreign senders) stay byte for byte, are never listed and never deleted. Changes happen under
the short lock; if writing fails because of the folder, nothing aborts.
"""

import json
import logging
import os
import threading
from datetime import timedelta
from pathlib import Path

import pytest

from tests.environment import fake_clock
from vbkb import domain
from vbkb.base import clock, locks
from vbkb.storage import notice_folder

DEEP_SCAN = domain.RequestType.DEEP_SCAN
HUB = domain.RequestType.HUB
IDENTIFIER = "PC-07_meier"
ENTRY = {
    "type": "notice",
    "title": "Vorgang 4779: Lesen angefordert · wartet",
    "sender": "Scanner Halle 2",
    "time": "2030-03-04T08:00:00+01:00",
}


def _locations(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "notices", notice_folder.lock_file(tmp_path / "tasks")


def _write(tmp_path: Path, identifier=IDENTIFIER, kind=DEEP_SCAN, case="4779", content=ENTRY):
    folder, lock = _locations(tmp_path)
    return notice_folder.write(folder, lock, identifier, kind, case, content)


def _foreign(folder: Path, identifier: str = IDENTIFIER) -> dict[str, bytes]:
    """Stores entries of other origin and returns their content."""
    under = folder / identifier
    under.mkdir(parents=True, exist_ok=True)
    foreign = {
        "ext-42.json": b'{"type": "meldung"}',
        "ext-server.json": b"\xef\xbb\xbf{}",
        "deep_scan-4779.json": b'{"type": "hinweis"}',
        "anf-other-4779.json": b"{}",
        "notiz.txt": "Büro".encode(),
    }
    for name, content in foreign.items():
        (under / name).write_bytes(content)
    return foreign


def _contents(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
    }


# --- Writing ----------------------------------------------------------------------------------


def test_entry_lies_in_the_workstation_folder(tmp_path):
    assert _write(tmp_path) is True
    folder, _ = _locations(tmp_path)
    target = folder / IDENTIFIER / "anf-deep_scan-4779.json"
    assert json.loads(target.read_text(encoding="utf-8")) == ENTRY


def test_dossier_entry_carries_the_kind_hub_in_its_name(tmp_path):
    _write(tmp_path, kind=HUB, case="4711")
    folder, _ = _locations(tmp_path)
    assert (folder / IDENTIFIER / "anf-hub-4711.json").is_file()


def test_sender_is_in_the_entry_as_passed(tmp_path):
    _write(tmp_path)
    (entry,) = notice_folder.own(_locations(tmp_path)[0])
    assert entry.content["sender"] == "Scanner Halle 2"


def test_existing_entry_is_replaced(tmp_path):
    _write(tmp_path, content={"title": "old"})
    _write(tmp_path, content={"title": "new"})
    (entry,) = notice_folder.own(_locations(tmp_path)[0])
    assert entry.content == {"title": "new"}


def test_one_entry_per_workstation_for_the_same_case(tmp_path):
    _write(tmp_path, identifier="PC-07_meier")
    _write(tmp_path, identifier="PC-12_schulz")
    identifiers = [e.identifier for e in notice_folder.own(_locations(tmp_path)[0])]
    assert identifiers == ["PC-07_meier", "PC-12_schulz"]


def test_folder_is_created_but_not_its_parents(tmp_path):
    folder = tmp_path / "missing" / "notices"
    lock = notice_folder.lock_file(tmp_path / "tasks")
    assert notice_folder.write(folder, lock, IDENTIFIER, DEEP_SCAN, "4779", ENTRY) is False
    assert not (tmp_path / "missing").exists()


@pytest.mark.parametrize(
    "identifier", ["", "PC 07", "a/b", "..", "PC-07\\meier", "x" * 81, "Müller"]
)
def test_invalid_id_is_rejected_and_nothing_written(tmp_path, identifier):
    with pytest.raises(ValueError):
        _write(tmp_path, identifier=identifier)
    assert not (tmp_path / "notices").exists()


@pytest.mark.parametrize("case", ["", "a/b", "a\\b", "..\\x", "a:b", "a*b", "a\nb"])
def test_case_that_is_not_a_file_name_is_rejected(tmp_path, case):
    with pytest.raises(ValueError):
        _write(tmp_path, case=case)
    assert not (tmp_path / "notices").exists()


def test_case_as_folder_name_with_space_works(tmp_path):
    _write(tmp_path, case="28-7041 Abschnitt Süd")
    (entry,) = notice_folder.own(_locations(tmp_path)[0])
    assert entry.case == "28-7041 Abschnitt Süd"


def test_invalid_kind_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        _write(tmp_path, kind="not-a-kind")


def test_without_own_notice_folder_the_entry_lies_in_the_inbox(tmp_path):
    box = tmp_path / "_Requests"
    box.mkdir()
    folder = notice_folder.default(box)
    lock = notice_folder.lock_file(tmp_path / "tasks")
    notice_folder.write(folder, lock, IDENTIFIER, DEEP_SCAN, "4779", ENTRY)
    assert (box / "_notices" / IDENTIFIER / "anf-deep_scan-4779.json").is_file()
    assert sorted(p.name for p in box.iterdir()) == ["_notices"]
    assert not (tmp_path / "notices").exists()


# --- Foreign entries stay ---------------------------------------------------------------------


def test_entries_of_other_origin_stay_byte_for_byte(tmp_path):
    folder, _ = _locations(tmp_path)
    foreign = _foreign(folder)
    _write(tmp_path)
    _write(tmp_path, kind=HUB, case="4711")
    notice_folder.delete(folder, _locations(tmp_path)[1], IDENTIFIER, DEEP_SCAN, "4779")
    afterwards = _contents(folder)
    for name, content in foreign.items():
        assert afterwards[f"{IDENTIFIER}/{name}"] == content


def test_foreign_entries_are_not_listed(tmp_path):
    folder, _ = _locations(tmp_path)
    _foreign(folder)
    (folder / "foreign_folder").mkdir()
    assert notice_folder.own(folder) == []


def test_foreign_entry_of_the_same_case_is_not_deleted(tmp_path):
    folder, lock = _locations(tmp_path)
    foreign = _foreign(folder)
    assert notice_folder.delete(folder, lock, IDENTIFIER, DEEP_SCAN, "4779") is False
    assert _contents(folder) == {f"{IDENTIFIER}/{n}": i for n, i in foreign.items()}


def test_subfolders_with_invalid_names_are_skipped(tmp_path):
    folder, _ = _locations(tmp_path)
    bad = folder / "PC 07 meier"
    bad.mkdir(parents=True)
    (bad / "anf-deep_scan-1.json").write_text("{}", encoding="utf-8")
    _write(tmp_path)
    assert [e.identifier for e in notice_folder.own(folder)] == [IDENTIFIER]


def test_foreign_entries_stay_even_after_thirty_days(tmp_path, monkeypatch):
    state = fake_clock.FakeClock(clock.now())
    state.insert(monkeypatch, clock)
    folder, lock = _locations(tmp_path)
    foreign = _foreign(folder)
    _write(tmp_path)
    for _ in range(30):
        state.before_places(timedelta(days=1))
        for entry in notice_folder.own(folder):
            notice_folder.delete(folder, lock, entry.identifier, entry.type, entry.case)
    assert _contents(folder) == {f"{IDENTIFIER}/{n}": i for n, i in foreign.items()}


# --- Reading and deleting ---------------------------------------------------------------------


def test_without_notice_folder_there_are_no_entries(tmp_path):
    assert notice_folder.own(tmp_path / "gives_it_not") == []


def test_own_entries_sorted_by_id_kind_and_case(tmp_path):
    _write(tmp_path, identifier="b", kind=DEEP_SCAN, case="2")
    _write(tmp_path, identifier="a", kind=DEEP_SCAN, case="2")
    _write(tmp_path, identifier="a", kind=HUB, case="9")
    _write(tmp_path, identifier="a", kind=DEEP_SCAN, case="1")
    items = [(e.identifier, e.type, e.case) for e in notice_folder.own(_locations(tmp_path)[0])]
    assert items == [
        ("a", DEEP_SCAN, "1"),
        ("a", DEEP_SCAN, "2"),
        ("a", HUB, "9"),
        ("b", DEEP_SCAN, "2"),
    ]


def test_broken_own_entry_is_listed_without_content(tmp_path):
    _write(tmp_path)
    folder, _ = _locations(tmp_path)
    (folder / IDENTIFIER / "anf-deep_scan-4779.json").write_text("{broken", encoding="utf-8")
    (entry,) = notice_folder.own(folder)
    assert (entry.case, entry.content) == ("4779", None)


def test_delete_removes_only_the_own_entry(tmp_path):
    _write(tmp_path, case="1")
    _write(tmp_path, case="2")
    folder, lock = _locations(tmp_path)
    assert notice_folder.delete(folder, lock, IDENTIFIER, DEEP_SCAN, "1") is True
    assert [e.case for e in notice_folder.own(folder)] == ["2"]


def test_deleting_a_missing_entry_is_no_error(tmp_path):
    folder, lock = _locations(tmp_path)
    assert notice_folder.delete(folder, lock, IDENTIFIER, DEEP_SCAN, "4779") is False


# --- Failing ----------------------------------------------------------------------------------


def test_notice_folder_that_is_a_file_aborts_nothing(tmp_path, caplog):
    folder, lock = _locations(tmp_path)
    folder.write_text("ich bin eine Datei", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        written = notice_folder.write(folder, lock, IDENTIFIER, DEEP_SCAN, "4779", ENTRY)
    assert written is False
    assert folder.read_text(encoding="utf-8") == "ich bin eine Datei"
    assert "4779" in caplog.text


def test_workstation_folder_that_is_a_file_aborts_nothing(tmp_path):
    folder, _ = _locations(tmp_path)
    folder.mkdir()
    (folder / IDENTIFIER).write_text("Datei", encoding="utf-8")
    assert _write(tmp_path) is False
    assert notice_folder.own(folder) == []


# --- Lock -------------------------------------------------------------------------------------


def test_lock_file_lies_in_the_work_in_progress(tmp_path):
    assert notice_folder.lock_file(tmp_path) == tmp_path / "running" / "notices.lock"


def test_writing_happens_under_the_short_lock(tmp_path, monkeypatch):
    states = []
    folder, lock = _locations(tmp_path)
    original = notice_folder.files.write_json

    def check(path, value, **w):
        states.append(locks.occupied(lock))
        return original(path, value, **w)

    monkeypatch.setattr(notice_folder.files, "write_json", check)
    notice_folder.write(folder, lock, IDENTIFIER, DEEP_SCAN, "4779", ENTRY)
    assert states == [True]
    assert locks.occupied(lock) is False


def test_writer_waits_briefly_for_anothers_lock_and_then_writes(tmp_path):
    folder, lock = _locations(tmp_path)
    holds = threading.Event()
    give_free = threading.Event()

    def other():
        with locks.short(lock):
            holds.set()
            give_free.wait(5)

    thread = threading.Thread(target=other)
    thread.start()
    assert holds.wait(5)
    writer = threading.Thread(
        target=notice_folder.write,
        args=(folder, lock, IDENTIFIER, DEEP_SCAN, "4779", ENTRY),
    )
    writer.start()
    writer.join(0.3)
    assert writer.is_alive()
    assert not (folder / IDENTIFIER / "anf-deep_scan-4779.json").exists()
    give_free.set()
    writer.join(5)
    thread.join(5)
    assert (folder / IDENTIFIER / "anf-deep_scan-4779.json").is_file()


def test_if_the_lock_stays_taken_nothing_is_written_without_lock(tmp_path, monkeypatch):
    folder, lock = _locations(tmp_path)

    def occupied(path, *, deadline_s=0):
        raise locks.Occupied("Sperre belegt")

    monkeypatch.setattr(notice_folder.locks, "short", occupied)
    with pytest.raises(locks.Occupied):
        notice_folder.write(folder, lock, IDENTIFIER, DEEP_SCAN, "4779", ENTRY)
    assert not os.path.exists(folder)
