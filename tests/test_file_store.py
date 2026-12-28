"""Tests for `storage.file_store`: list folders and files, open read-only.

What is not reachable or not readable raises `Environment` — never a shorter list.
"""

import contextlib
import hashlib
import importlib
import io
import os
import sys
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.environment import access, places
from tests.environment import locations as test_locations
from tests.environment.locations import EXAMPLE_TIME, time_set
from vbkb import domain
from vbkb.base import long_rel_path
from vbkb.rules import name_rule
from vbkb.storage import file_store

only_windows_long_paths = pytest.mark.skipif(
    sys.platform != "win32", reason="lange Pfade (\\\\?\\) gibt es nur unter Windows"
)

only_windows_junctions = pytest.mark.skipif(
    sys.platform != "win32", reason="Junctions gibt es nur unter Windows"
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


@pytest.mark.parametrize(("listed", "server"), [("NFC", "NFD"), ("NFD", "NFC")])
def test_ignored_names_hit_the_other_unicode_form(tmp_path, listed, server):
    ignore = [unicodedata.normalize(listed, "übersicht.db")]
    name = unicodedata.normalize(server, "Übersicht.db")
    kept = unicodedata.normalize(server, "Prüfung.pdf")
    for file in (name, kept):
        (tmp_path / file).write_bytes(b"x")
    files = file_store.file_list(tmp_path, ignore=ignore).files
    assert [file.rel_path for file in files] == [kept]  # the path stays as on the server
    assert file_store.ignored(tmp_path / name, ignore)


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


# --- Loose files and a single folder -------------------------------------------------------------


def test_loose_files_only_directly_in_the_folder_with_one_listing(tmp_path, monkeypatch):
    volume = tmp_path / "Austausch"
    (volume / "Rechnungen").mkdir(parents=True)
    (volume / "Rechnungen" / "R1.txt").write_text("Rechnung\n", encoding="utf-8")
    for name in ("Preisliste.txt", "Notiz.txt", "THUMBS.DB", "~$Brief.docx"):
        (volume / name).write_text("abc", encoding="utf-8")
        time_set(volume / name, EXAMPLE_TIME)
    listed = []
    real_scandir = os.scandir
    monkeypatch.setattr(os, "scandir", lambda path: listed.append(path) or real_scandir(path))
    monkeypatch.setattr(file_store, "_folder", lambda path: pytest.fail(f"asked for {path}"))

    files = file_store.loose_files(volume, ignore=["Thumbs.db"])

    assert files == tuple(
        file_store.File(rel_path=name, name=name, date=EXAMPLE_TIME, size=3)
        for name in ("Notiz.txt", "Preisliste.txt")
    )
    assert len(listed) == 1


def test_loose_files_skip_symlinks(tmp_path, monkeypatch):
    (tmp_path / "Angebot.txt").write_text("Angebot\n", encoding="utf-8")
    (tmp_path / "Verweis.txt").write_text("fremd\n", encoding="utf-8")
    with os.scandir(tmp_path) as stream:
        entries = [_LinkEntry(e) if e.name == "Verweis.txt" else e for e in stream]
    monkeypatch.setattr(os, "scandir", lambda _: contextlib.nullcontext(entries))

    assert [d.name for d in file_store.loose_files(tmp_path)] == ["Angebot.txt"]


def test_folder_gives_time_and_id_of_a_single_folder(tmp_path):
    locations = _locations(tmp_path)
    volume = locations.volume("Projekt")

    assert file_store.folder(volume / "1370_Halle_Nord") in file_store.subfolder(volume)


@pytest.mark.parametrize("name", ["loose_files", "folder"])
def test_loose_files_and_folder_not_reachable_raise_environment(tmp_path, name):
    with pytest.raises(domain.Environment):
        getattr(file_store, name)(tmp_path / "weg")


@pytest.mark.parametrize("name", ["1370_Halle_Nord", "Vorlagen"])
def test_folder_if_present_as_in_the_listing(tmp_path, name):
    volume = _locations(tmp_path).volume("Projekt")
    listed = {folder.name: folder for folder in file_store.subfolder(volume)}

    assert file_store.folder_if_present(volume / name) == listed[name]


def test_folder_if_present_none_for_a_missing_folder_and_a_file(tmp_path):
    _files(tmp_path, "1001/Brief.txt", "lose.txt")

    assert file_store.folder_if_present(tmp_path / "1002") is None
    assert file_store.folder_if_present(tmp_path / "lose.txt") is None
    with pytest.raises(domain.Environment):
        file_store.folder_if_present(tmp_path / "1002" / "Brief")


@pytest.mark.skipif(sys.platform != "win32", reason="nur Windows setzt Schreibweisen gleich")
def test_folder_if_present_in_another_case(tmp_path):
    _files(tmp_path, "1001 Halle/Brief.txt")

    here = file_store.folder_if_present(tmp_path / "1001 HALLE")

    assert here is not None
    assert here.identifier == file_store.folder(tmp_path / "1001 Halle").identifier


@only_windows_junctions
def test_folder_if_present_of_a_junction_is_its_target(tmp_path):
    target = _files(tmp_path / "Ziel", "a.txt")
    _junction(tmp_path / "1001", target)
    listed = {folder.name: folder for folder in file_store.subfolder(tmp_path)}

    here = file_store.folder_if_present(tmp_path / "1001")

    assert here == listed["1001"]
    assert here.identifier == file_store.folder(target).identifier


# --- Names of a whole volume -------------------------------------------------------------------


def _files(root: Path, *rel_paths: str) -> Path:
    for rel_path in rel_paths:
        (root / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (root / rel_path).write_bytes(b"x")
    return root


def _names(path: Path, **more) -> dict[str, file_store.NamesOf]:
    listed = list(file_store.names(path, **more))
    by_path = {entry.rel_path: entry for entry in listed}
    assert len(by_path) == len(listed)
    return by_path


def test_names_lists_every_folder_once_without_asking_for_files(tmp_path, monkeypatch):
    volume = _files(tmp_path / "v", "lose.txt", "1001/b.txt", "1001/A.txt", "1001/Tief/c.txt")
    (volume / "1002").mkdir()
    listed = []
    real_scandir = os.scandir
    monkeypatch.setattr(os, "scandir", lambda path: listed.append(path) or real_scandir(path))
    monkeypatch.setattr(file_store, "_folder", lambda path: pytest.fail(f"asked for {path}"))
    monkeypatch.setattr(file_store, "_file", lambda *_: pytest.fail("asked for a file"))

    entries = list(file_store.names(volume))

    assert entries == [
        file_store.NamesOf("", folder=("1001", "1002"), files=("lose.txt",)),
        file_store.NamesOf("1001", folder=("Tief",), files=("A.txt", "b.txt")),
        file_store.NamesOf("1001/Tief", files=("c.txt",)),
        file_store.NamesOf("1002"),
    ]
    assert len(listed) == 4


def test_names_leaves_out_what_does_not_count(tmp_path):
    _files(tmp_path, "THUMBS.DB", "1/desktop.ini", "1/.DS_Store", "1/~$Brief.docx", "1/Brief.docx")

    entries = _names(tmp_path, ignore=name_rule.NOT_COUNTED)

    assert [entry.files for entry in entries.values()] == [(), ("Brief.docx",)]


def test_names_names_an_excluded_folder_without_entering_it(tmp_path):
    _files(tmp_path, "1001/Privat/Tief/Lohn.txt", "1001/Brief.txt")
    seen = []

    def excluded(folder: file_store.Folder) -> bool:
        seen.append(folder.path)
        return folder.name == "Privat"

    with access.locked(tmp_path / "1001" / "Privat"):
        entries = _names(tmp_path, excluded=excluded)

    assert entries["1001"].folder == ("Privat",)
    assert entries["1001/Privat"] == file_store.NamesOf("1001/Privat", excluded=True)
    assert seen == [tmp_path / "1001", tmp_path / "1001" / "Privat"]
    assert list(entries) == ["", "1001", "1001/Privat"]


def test_names_fetches_time_and_identifier_only_when_the_checker_asks(tmp_path, monkeypatch):
    _files(tmp_path, "1001/Brief.txt", "1002/Brief.txt")
    by_name = {folder.name: folder for folder in file_store.subfolder(tmp_path)}
    asked = []
    real = file_store._folder
    monkeypatch.setattr(file_store, "_folder", lambda path: asked.append(path.name) or real(path))

    assert not _names(tmp_path, excluded=lambda folder: folder.name == "x")["1001"].excluded
    assert asked == []

    locked = by_name["1002"].identifier
    entries = _names(tmp_path, excluded=lambda folder: folder.identifier == locked)
    assert [path for path, entry in entries.items() if entry.excluded] == ["1002"]
    assert asked == ["1001", "1002"]

    seen = []
    _names(tmp_path, excluded=lambda folder: seen.append(folder) or False)
    assert [folder.time for folder in seen] == [folder.time for folder in by_name.values()]


def test_names_unreadable_subfolder_comes_with_reason_and_stops_nothing(tmp_path):
    _files(tmp_path, "1001/a.txt", "1002/b.txt", "1003/c.txt")

    with access.locked(tmp_path / "1002"):
        entries = _names(tmp_path)

    assert list(entries) == ["", "1001", "1002", "1003"]
    assert entries["1002"].reason
    assert str(tmp_path) not in entries["1002"].reason
    assert entries["1002"].files == ()
    assert [entry.reason for path, entry in entries.items() if path != "1002"] == [""] * 3


def test_names_never_enters_a_folder_whose_lock_cannot_be_checked(tmp_path, monkeypatch):
    _files(tmp_path, "1001/a.txt")

    def gone(path):
        raise PermissionError(13, "refused")

    monkeypatch.setattr(file_store, "_folder", gone)
    entries = _names(tmp_path, excluded=lambda folder: folder.identifier == "7")

    assert entries["1001"] == file_store.NamesOf("1001", reason="refused")


def test_names_root_unreadable_raises_environment(tmp_path):
    with pytest.raises(domain.Environment):
        list(file_store.names(tmp_path / "weg"))


def _junction(link: Path, target: Path) -> None:
    importlib.import_module("_winapi").CreateJunction(str(target), str(link))


@only_windows_junctions
def test_names_names_a_junction_without_entering_it(tmp_path):
    """As a case, in a case, to a folder above itself, and without its target."""
    volume = _files(tmp_path / "v", "1001/a.txt")
    target = _files(tmp_path / "Ziel", "b.txt")
    gone = tmp_path / "weg"
    gone.mkdir()
    for link, to in {
        "1002": target,
        "1001/Plaene": target,
        "1001/Kreis": volume,
        "1003": gone,
    }.items():
        _junction(volume / link, to)
    gone.rmdir()

    entries = _names(volume)

    assert entries[""].folder == ("1001", "1002", "1003")
    assert entries["1001"] == file_store.NamesOf(
        "1001", folder=("Kreis", "Plaene"), files=("a.txt",)
    )
    links = ("1001/Kreis", "1001/Plaene", "1002", "1003")
    assert [entries[link] for link in links] == [
        file_store.NamesOf(link, reason=file_store.JUNCTION) for link in links
    ]
    assert len(entries) == 6


@only_windows_junctions
def test_names_excluded_junction_is_only_excluded(tmp_path):
    _junction(tmp_path / "1001", _files(tmp_path / "Ziel", "a.txt"))

    entries = _names(tmp_path, excluded=lambda folder: folder.name == "1001")

    assert entries["1001"] == file_store.NamesOf("1001", excluded=True)


@only_windows_junctions
def test_names_junction_whose_lock_cannot_be_checked_is_still_a_junction(tmp_path):
    gone = tmp_path / "weg"
    gone.mkdir()
    _junction(tmp_path / "1001", gone)
    gone.rmdir()

    entries = _names(tmp_path, excluded=lambda folder: folder.identifier == "7")

    assert entries["1001"] == file_store.NamesOf("1001", reason=file_store.JUNCTION)


def test_names_leaves_out_symbolic_links(tmp_path, monkeypatch):
    volume = _files(tmp_path / "v", "1001/a.txt", "1001/Verweis.txt")
    if sys.platform != "win32":
        (volume / "1001" / "Kreis").symlink_to(volume, target_is_directory=True)
    real_scandir = os.scandir

    def scandir(path):
        with real_scandir(path) as stream:
            entries = [_LinkEntry(e) if e.name == "Verweis.txt" else e for e in stream]
        return contextlib.nullcontext(entries)

    monkeypatch.setattr(os, "scandir", scandir)

    assert _names(volume)["1001"] == file_store.NamesOf("1001", files=("a.txt",))
    assert list(_names(volume)) == ["", "1001"]


def test_names_goes_26_levels_deep_and_over_260_characters(tmp_path):
    parts = [f"Ebene_{level:02}_mit_Namen" for level in range(1, 27)]
    deepest = tmp_path.joinpath(*parts)
    assert len(str(deepest)) > 260
    os.makedirs(long_rel_path.long(deepest))
    with open(long_rel_path.long(deepest / "Bericht.txt"), "wb") as stream:
        stream.write(b"x")

    entries = _names(tmp_path, excluded=lambda folder: folder.identifier == "0")

    assert len(entries) == 27
    assert entries["/".join(parts)].files == ("Bericht.txt",)
    assert not any(entry.reason for entry in entries.values())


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
            assert list(file_store.names(folder.path))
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
