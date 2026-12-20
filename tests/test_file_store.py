"""Tests for `storage.file_store`: list folders and files, open read-only.

What is not reachable or not readable raises `Environment` — never a shorter list.
"""

import hashlib
import io
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.environment import access, places
from tests.environment import locations as test_locations
from tests.environment.locations import EXAMPLE_TIME, time_set
from vbkb import domain
from vbkb.base import long_rel_path
from vbkb.storage import file_store

only_windows_long_paths = pytest.mark.skipif(
    sys.platform != "win32", reason="lange Pfade (\\\\?\\) gibt es nur unter Windows"
)

IGNORE = ("thumbs.db", "_Notes.md")


def _locations(tmp_path: Path) -> test_locations.Locations:
    return test_locations.fresh_locations(tmp_path)


def _snapshot(root: Path) -> dict[str, tuple[int, int]]:
    """Path → (modification time in ns, size) for everything under the root, including the root."""
    snapshot = {".": (root.stat().st_mtime_ns, 0)}
    for path in root.rglob("*"):
        state = path.stat()
        size = state.st_size if path.is_file() else 0
        snapshot[path.relative_to(root).as_posix()] = (state.st_mtime_ns, size)
    return snapshot


# --- Folders of a volume -----------------------------------------------------------------------


def test_subfolders_lists_folders_with_time_and_id(tmp_path):
    locations = _locations(tmp_path)
    volume = locations.volume("Projekt")
    (volume / "lose Datei.txt").write_text("liegt lose auf dem Laufwerk\n", encoding="utf-8")

    folder = file_store.subfolder(volume)

    assert [o.name for o in folder] == ["1370_Halle_Nord", "1371_Kita_Sonnenweg", "Vorlagen"]
    first = folder[0]
    assert first.path == volume / "1370_Halle_Nord"
    assert first.time == EXAMPLE_TIME
    assert first.identifier == str(os.stat(first.path).st_ino)
    assert first.identifier != "0"


def test_subfolders_finds_a_never_read_folder(tmp_path):
    """A folder that no manifest names lies on the volume and is found."""
    locations = _locations(tmp_path)
    beforehand = {o.name for o in file_store.subfolder(locations.volume("Projekt"))}
    locations.case_create("Projekt", "1399_Neu_Angelegt", {"Brief.txt": "neu\n"})

    afterwards = {o.name for o in file_store.subfolder(locations.volume("Projekt"))}

    assert afterwards - beforehand == {"1399_Neu_Angelegt"}


def test_subfolders_not_reachable_raises_environment(tmp_path):
    """A volume that is not reachable never returns an empty list."""
    locations = _locations(tmp_path)
    volume = locations.volume("Projekt")

    with access.rel_path(volume), pytest.raises(domain.Environment) as error:
        file_store.subfolder(volume)

    assert str(volume) in str(error.value)
    assert isinstance(error.value.__cause__, OSError)


def test_unreadable_intermediate_level_raises_only_for_itself(tmp_path):
    """Collection folder with depth 2: Each level is listed on its own; the locked one raises,
    the others return their folders (the loose file drops out)."""
    locations = _locations(tmp_path)
    for rel_path in ("Archiv 2022/Kunde A/1201_Dach", "Archiv 2022/Kunde B/1202_Keller"):
        locations.case_create("Projekt", rel_path, {"Plan.txt": "Plan\n"})
    collect = locations.volume("Projekt") / "Archiv 2022"
    (collect / "Kunde A" / "Liste.txt").write_text("lose\n", encoding="utf-8")

    assert [o.name for o in file_store.subfolder(collect)] == ["Kunde A", "Kunde B"]
    with access.locked(collect / "Kunde B"):
        assert [o.name for o in file_store.subfolder(collect / "Kunde A")] == ["1201_Dach"]
        with pytest.raises(domain.Environment):
            file_store.subfolder(collect / "Kunde B")


def test_folder_time_before_1970_does_not_abort(tmp_path):
    """An impossible folder time comes out as a time; the other folders too."""
    locations = _locations(tmp_path)
    old = locations.volume("Projekt") / "1371_Kita_Sonnenweg"
    seconds = datetime(1960, 5, 1, 12, 0, tzinfo=UTC) - datetime(1970, 1, 1, tzinfo=UTC)
    os.utime(old, (seconds.total_seconds(), seconds.total_seconds()))

    times = {o.name: o.time for o in file_store.subfolder(locations.volume("Projekt"))}

    assert times["1371_Kita_Sonnenweg"].year == 1960
    assert times["1371_Kita_Sonnenweg"] < datetime(1970, 1, 1)
    assert times["1370_Halle_Nord"] == EXAMPLE_TIME


class _WithoutIdentifier:
    """Result of `os.stat`, only with folder id 0."""

    st_ino = 0

    def __init__(self, real: os.stat_result) -> None:
        self._real = real

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)


def test_folder_id_zero_is_none(tmp_path, monkeypatch):
    locations = _locations(tmp_path)
    target = locations.volume("Projekt") / "Vorlagen"
    real = os.stat

    def stat(path, *args, **kwargs):
        result = real(path, *args, **kwargs)
        return _WithoutIdentifier(result) if Path(path) == target else result

    monkeypatch.setattr(os, "stat", stat)

    identifiers = {o.name: o.identifier for o in file_store.subfolder(locations.volume("Projekt"))}

    assert identifiers["Vorlagen"] is None
    assert identifiers["1370_Halle_Nord"] is not None


# --- File list of a case -----------------------------------------------------------------------


def test_file_list_only_this_case_with_size_and_date(tmp_path):
    locations = _locations(tmp_path)
    locations.case_create("Projekt", "1370_Halle_Nord_alt", {"Fremd.txt": "anderer Vorgang\n"})
    case = locations.volume("Projekt") / "1370_Halle_Nord"

    items = file_store.file_list(case)

    assert items.folder_time == EXAMPLE_TIME
    assert [d.rel_path for d in items.files] == [
        "Angebot.txt",
        "Plaene/Grundriss EG.txt",
        "Plaene/Schnitt A-A.txt",
        "Schriftverkehr/Brief Auftraggeber.txt",
    ]
    assert items.folder == ("Plaene", "Schriftverkehr")
    floor_plan = items.files[1]
    assert floor_plan.name == "Grundriss EG.txt"
    assert floor_plan.date == EXAMPLE_TIME
    assert floor_plan.size == len("Grundriss Erdgeschoss, Maßstab 1:100\n".encode())
    assert not hasattr(floor_plan, "checksum")


class _LinkEntry:
    """A directory entry as `os.scandir` gives it for a symlink to a file: a file only if the
    link is followed."""

    def __init__(self, entry):
        self._entry = entry
        self.name = entry.name
        self.path = entry.path

    def is_dir(self, *, follow_symlinks=True):
        return False

    def is_file(self, *, follow_symlinks=True):
        return follow_symlinks

    def stat(self, *, follow_symlinks=True):
        return self._entry.stat()


def test_file_list_skips_symlinks_to_files(tmp_path, monkeypatch):
    """A symlink is no part of the filing: it is not listed, its target never read twice or
    from outside (also without the right to create symlinks, through a stand-in entry)."""
    case = tmp_path / "1001"
    case.mkdir()
    (case / "Angebot.txt").write_text("Angebot\n", encoding="utf-8")
    (case / "Verweis.txt").write_text("fremd\n", encoding="utf-8")
    real_scandir = os.scandir

    class _Stream:
        def __init__(self, path):
            self._stream = real_scandir(path)

        def __enter__(self):
            entries = list(self._stream.__enter__())
            return [_LinkEntry(e) if e.name == "Verweis.txt" else e for e in entries]

        def __exit__(self, *arguments):
            return self._stream.__exit__(*arguments)

    monkeypatch.setattr(os, "scandir", _Stream)
    items = file_store.file_list(case)
    assert [d.rel_path for d in items.files] == ["Angebot.txt"]


def test_file_list_reads_no_content(tmp_path):
    """A file that is locked right now stands in the list with its size: only the
    directory is read, never the content."""
    locations = _locations(tmp_path)
    case = locations.volume("Projekt") / "1370_Halle_Nord"

    with access.locked(case / "Angebot.txt"):
        items = file_store.file_list(case)

    quote = items.files[0]
    assert quote.rel_path == "Angebot.txt"
    assert quote.size == (case / "Angebot.txt").stat().st_size


def test_file_list_whole_seconds(tmp_path):
    locations = _locations(tmp_path)
    case = locations.case_create("Projekt", "1380_Sekunde", {"Brief.txt": "x\n"})
    seconds = EXAMPLE_TIME.timestamp() + 0.75
    os.utime(case / "Brief.txt", (seconds, seconds))

    assert file_store.file_list(case).files[0].date == EXAMPLE_TIME


def test_file_list_skips_thumbs_db_and_notes(tmp_path):
    """`Thumbs.db` and `_Notes.md` do not exist for the import (case does not matter),
    not even in subfolders."""
    locations = _locations(tmp_path)
    case = locations.case_create(
        "Projekt",
        "1381_Mit_Beiwerk",
        {
            "Plan.pdf": b"%PDF-1.4\n",
            "Thumbs.db": b"\x00\x01",
            "_Notes.md": "Notiz eines Menschen\n",
            "Fotos/THUMBS.DB": b"\x00",
            "Fotos/_notes.md": "noch eine\n",
            "Fotos/Bild.jpg": b"\xff\xd8",
        },
    )

    with_ = file_store.file_list(case, ignore=IGNORE)
    without = file_store.file_list(case)

    assert [d.rel_path for d in with_.files] == ["Fotos/Bild.jpg", "Plan.pdf"]
    assert len(without.files) == 6


def test_file_list_skips_office_lock_files(tmp_path):
    """`~$Brief.docx` is neither listed nor read; if it arises and disappears
    again, the file list is the same."""
    locations = _locations(tmp_path)
    case = locations.case_create("Projekt", "1382_Brief", {"Brief.docx": b"PK\x03\x04"})
    beforehand = file_store.file_list(case).files

    lock_file = case / "~$Brief.docx"
    lock_file.write_bytes(b"\x05Meier")
    meanwhile = file_store.file_list(case).files
    lock_file.unlink()
    afterwards = file_store.file_list(case).files

    assert [d.rel_path for d in beforehand] == ["Brief.docx"]
    assert meanwhile == beforehand
    assert afterwards == beforehand


def test_excluded_folder_is_not_entered(tmp_path):
    """An excluded subfolder is not even opened (locked here: no
    fault) and is missing with everything below it; without a checker everything is listed."""
    locations = _locations(tmp_path)
    case = locations.case_create(
        "Projekt",
        "1383_Mit_Privat",
        {"Brief.txt": "a\n", "Privat/Lohn.txt": "geheim\n", "Privat/Tief/Mehr.txt": "b\n"},
    )
    seen = []

    def excluded(folder: file_store.Folder) -> bool:
        seen.append(folder.name)
        return folder.name == "Privat"

    everything = file_store.file_list(case)
    with access.locked(case / "Privat"):
        without_private = file_store.file_list(case, excluded=excluded)

    assert [d.rel_path for d in everything.files] == [
        "Brief.txt",
        "Privat/Lohn.txt",
        "Privat/Tief/Mehr.txt",
    ]
    assert everything.folder == ("Privat", "Privat/Tief")
    assert [d.rel_path for d in without_private.files] == ["Brief.txt"]
    assert without_private.folder == ()
    assert seen == ["Privat"]


def test_exclusion_gets_the_full_path(tmp_path):
    locations = _locations(tmp_path)
    case = locations.volume("Projekt") / "1370_Halle_Nord"
    paths = []

    def excluded(folder: file_store.Folder) -> bool:
        paths.append(folder.path)
        return False

    file_store.file_list(case, excluded=excluded)

    assert sorted(paths) == [case / "Plaene", case / "Schriftverkehr"]


def test_unreadable_subfolder_raises_instead_of_silently_less(tmp_path):
    locations = _locations(tmp_path)
    case = locations.volume("Projekt") / "1370_Halle_Nord"

    with access.locked(case / "Plaene"), pytest.raises(domain.Environment) as error:
        file_store.file_list(case)

    assert "Plaene" in str(error.value)


def test_vanished_case_raises_environment(tmp_path):
    locations = _locations(tmp_path)

    with pytest.raises(domain.Environment):
        file_store.file_list(locations.volume("Projekt") / "1399_Gibt_Es_Nicht")


def test_folder_time_is_read_before_the_list(tmp_path, monkeypatch):
    """The manifest takes the time of the folder immediately before its list: If listing
    moves the folder time on (NTFS), the time before it counts."""
    locations = _locations(tmp_path)
    case = locations.volume("Projekt") / "1370_Halle_Nord"
    later = datetime(2030, 3, 5, 8, 0, 0)
    places.feed(monkeypatch, "os.scandir", error=None, action=lambda: time_set(case, later))

    items = file_store.file_list(case)

    assert items.folder_time == EXAMPLE_TIME
    assert file_store.subfolder(locations.volume("Projekt"))[0].time == later


# --- Open read-only ----------------------------------------------------------------------------


def test_open_read_only(tmp_path):
    locations = _locations(tmp_path)
    file = locations.volume("Projekt") / "1370_Halle_Nord" / "Angebot.txt"

    with file_store.open_file(file) as stream:
        content = stream.read()
        with pytest.raises(io.UnsupportedOperation):
            stream.write(b"x")

    assert content == file.read_bytes()


def test_open_missing_file_is_environment(tmp_path):
    locations = _locations(tmp_path)

    with pytest.raises(domain.Environment):
        file_store.open_file(locations.volume("Projekt") / "1370_Halle_Nord" / "fehlt.pdf")


def test_locked_file_is_environment(tmp_path):
    locations = _locations(tmp_path)
    file = locations.volume("Projekt") / "1370_Halle_Nord" / "Angebot.txt"

    with access.locked(file):
        with pytest.raises(domain.Environment):
            file_store.open_file(file)
        with pytest.raises(domain.Environment):
            file_store.checksum_read(file)


def test_read_checksum(tmp_path):
    locations = _locations(tmp_path)
    file = locations.volume("Projekt") / "1370_Halle_Nord" / "Angebot.txt"

    assert file_store.checksum_read(file) == hashlib.sha256(file.read_bytes()).hexdigest()


def test_nothing_on_the_server_changes(tmp_path):
    """Listing, opening and checksum leave the file store as it is."""
    locations = _locations(tmp_path)
    beforehand = _snapshot(locations.file_store)

    for volume in (locations.volume("Projekt"), locations.volume("Angebot")):
        for folder in file_store.subfolder(volume):
            items = file_store.file_list(folder.path)
            for file in items.files:
                file_store.checksum_read(folder.path / file.rel_path)
                with file_store.open_file(folder.path / file.rel_path) as stream:
                    stream.read()

    assert _snapshot(locations.file_store) == beforehand


# --- long paths --------------------------------------------------------------------------------


def _long_case(root: Path) -> Path:
    folder = root
    while len(str(folder)) < 300:
        folder = folder / ("Unterordner_mit_langem_Namen_" + "x" * 20)
    return folder


@only_windows_long_paths
def test_path_over_260_characters_is_opened_and_listed(tmp_path):
    """The file store sets the prefix itself; `LongPathsEnabled` is not needed."""
    case = _long_case(tmp_path / "1380_Lager")
    os.makedirs(long_rel_path.long(case))
    file = case / "Bericht.txt"
    with open(long_rel_path.long(file), "wb") as stream:
        stream.write(b"Inhalt")
    assert len(str(file)) > 260

    items = file_store.file_list(tmp_path / "1380_Lager")
    assert [d.name for d in items.files] == ["Bericht.txt"]
    assert file_store.subfolder(case.parent)[0].name == case.name
    with file_store.open_file(file) as stream:
        assert stream.read() == b"Inhalt"
    assert file_store.checksum_read(file) == hashlib.sha256(b"Inhalt").hexdigest()


def test_every_access_goes_through_the_prefix_for_long_paths(tmp_path, monkeypatch):
    """Substitute for the switch: every access takes the path from `long`, even without Windows."""
    locations = _locations(tmp_path)
    case = locations.volume("Projekt") / "1370_Halle_Nord"
    question: list[str] = []

    def long_remark(path):
        question.append(os.fspath(path))
        return os.fspath(path)

    monkeypatch.setattr(long_rel_path, "long_if_necessary", long_remark)

    items = file_store.file_list(case)
    file_store.subfolder(case.parent)
    file = case / items.files[0].rel_path
    file_store.open_file(file).close()
    file_store.checksum_read(file)

    assert os.fspath(case) in question
    assert os.fspath(case.parent) in question
    assert question.count(os.fspath(file)) == 2


def test_content_read_whole_and_read_error_is_environment(tmp_path, monkeypatch):
    """`content_read`: the whole content; if reading breaks off after opening
    or the file is missing, that is the environment."""
    path = tmp_path / "Projekte" / "1001" / "plan.pdf"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"%PDF-1.4")
    assert file_store.content_read(path) == b"%PDF-1.4"
    with pytest.raises(domain.Environment):
        file_store.content_read(path.with_name("fehlt.pdf"))

    class BreaksOnRead(io.BytesIO):
        def read(self, *args):
            raise OSError(64, "Netzname nicht mehr verfügbar")

    monkeypatch.setattr(file_store, "open", lambda *a, **k: BreaksOnRead(b"x"), raising=False)
    with pytest.raises(domain.Environment, match="File store unreadable"):
        file_store.content_read(path)
