"""Tests for `tasks.clean_up`: remove machine text of excluded and vanished cases, in the
sweep.

Every test reads real cases in (`case_read`), then changes the blocklist or the
exclusion list and lets the sweep clean up. The clock is fixed so that the day of the
exclusion is known.
"""

import contextlib
import dataclasses
import errno
import itertools
import os
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import access
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb.base import clock, files, rel_path_text
from vbkb.config import locations, module_directory, settings
from vbkb.flows import reconcile, run
from vbkb.render import wording
from vbkb.storage import (
    analyses,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    inbox,
    ledger,
    manifest,
)
from vbkb.tasks import case_read, clean_up, dossier_assignment, dossier_publish

PATTERN = r"^(?P<number>\d{4,5})[ _](?P<name>.+)$"
TIME = datetime(2030, 3, 4, 10, 20, 30)
START = datetime(2030, 6, 1, 3, 0, 0)
LIST_FILE = "_Logs_and_Images.md"
_RUNS = itertools.count(1)


@dataclasses.dataclass
class World:
    location: test_locations.Locations
    book: ledger.Ledger
    general: Path

    @property
    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.location.config))

    def case(self, rel_path: str, files: dict[str, str]) -> Path:
        return self.location.case_create("Projekt", rel_path, files, time=TIME)

    def unit(self, rel_path: str, files: dict[str, str]) -> Path:
        folder = self.general.joinpath(*rel_path.split("/"))
        folder.mkdir(parents=True)
        for name, content in files.items():
            (folder / name).write_text(content, encoding="utf-8")
        return folder

    def locks(self, *entries: dict[str, str]) -> None:
        self.location.config_change({"storage": {"blocklist": list(entries)}})

    def exclude(self, kind: str, *pattern: str) -> None:
        self.location.config_change({"storage": {"sources": _sources({kind: list(pattern)})}})


def _source(kind: str, **more) -> dict:
    return {"type": kind, "number_pattern": PATTERN, "name_underscores": False, **more}


def _sources(excludes: dict[str, list[str]] | None = None) -> list[dict]:
    disabled = excludes or {}
    return [
        _source("Projekt", exclude=disabled.get("Projekt", [])),
        _source("Angebot"),
        {"type": "Allgemein", "only_text": True, "exclude": disabled.get("Allgemein", [])},
    ]


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def world(tmp_path: Path, fake_clock: FakeClock):
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"storage": {"sources": _sources()}, "machine": {"worker": 2}},
        example=False,
    )
    general = location.file_store / "Allgemein"
    general.mkdir()
    volumes = [{"type": kind, "path": str(location.volume(kind))} for kind in location.types]
    volumes.append({"type": "Allgemein", "path": str(general)})
    location.config_change({"machine": {"volumes": volumes}})
    book = ledger.open_ledger(location.log_folder)
    yield World(location=location, book=book, general=general)
    ledger.close(book)


# --- Helpers ----------------------------------------------------------------------------------


def _folder(world: World, kind: str, rel_path: str) -> dossier_assignment.Folder:
    root = world.general if kind == "Allgemein" else world.location.volume(kind)
    path = root.joinpath(*rel_path.split("/"))
    listed = {o.name: o for o in file_store.subfolder(path.parent)}
    return dossier_assignment.Folder(
        type=kind, folder_name=rel_path, path=path, identifier=listed[path.name].identifier
    )


def _read(world: World, kind: str, rel_path: str) -> Path:
    """Reads the case (or the unit) in and returns the folder in the memory."""
    return _read_folder(world, _folder(world, kind, rel_path))


def _read_folder(world: World, folder: dossier_assignment.Folder) -> Path:
    round_ = world.round
    (assignment,) = dossier_assignment.assign([folder], round_=round_, book=world.book)
    items = case_read.list_files(assignment.folder, round_=round_)
    run = f"vorgang-20300304T{next(_RUNS):06d}-a1b2c3"
    case_read.read(
        assignment,
        items,
        round_=round_,
        book=world.book,
        run=run,
        features=case_read.Features(),
    )
    return assignment.dossier


def _dossier_id(dossier: Path) -> str:
    key = dossier_key.read(dossier)
    assert key is not None
    return key.dossier_id


def _analysis(
    dossier: Path, rel_path: str, text: str = "Volltext", source_hash: str | None = "0" * 64
) -> None:
    analyses.write(
        dossier,
        title=f"Dokument – {rel_path} ({dossier.name})",
        source_label=f"Quelle: `{rel_path}`",
        full_text_heading="Volltext",
        rel_path=rel_path,
        kind="txt",
        text_source="text",
        truncated=False,
        scanned_at=TIME,
        source_hash=source_hash,
        full_text=text,
    )


def _rel_paths(dossier: Path) -> list[str]:
    return sorted(a.rel_path for a in analyses.existing_one(dossier))


def _stock(world: World) -> set[str]:
    return set(manifest.stock(world.location.work_dir))


def _sweep(world: World) -> clean_up.Result:
    return clean_up.in_sweep(world.round)


def _page(dossier: Path) -> str:
    return (dossier / dossier_sheets.PAGE).read_text(encoding="utf-8")


def _hall(world: World) -> Path:
    world.case(
        "1001_Halle Nord",
        {"Plan.txt": "Plan der Halle\n", "Privat/geheim.txt": "Nur für mich\n"},
    )
    return _read(world, "Projekt", "1001_Halle Nord")


# === Nothing to do ===============================================================================


def test_without_exclusion_the_sweep_removes_nothing(world):
    """An empty exclusion list covers everything; the sweep leaves both cases in the stock."""
    hall = _hall(world)
    world.case("1002_Kita", {"Brief.txt": "Brief\n"})
    daycare = _read(world, "Projekt", "1002_Kita")

    assert _sweep(world) == clean_up.Result()

    assert len(_stock(world)) == 2
    assert (hall / "Privat").is_dir()
    assert (daycare / dossier_sheets.DOCUMENT_INDEX).is_file()
    assert _rel_paths(hall) == ["Plan.txt", "Privat/geheim.txt"]


# === Subfolder ===================================================================================


def test_subfolder_excluded_afterwards_is_cleaned(world):
    """Analyses in the subfolder and the empty folder go, the analysis outside
    stays, the case stays in the stock; on the next read the subfolder is missing in
    the document index."""
    dossier = _hall(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Privat/geheim.txt")
    assert "geheim.txt" in (dossier / dossier_sheets.DOCUMENT_INDEX).read_text(encoding="utf-8")
    world.exclude("Projekt", "*/Privat")

    result = _sweep(world)

    assert result.analyses == 1
    assert result.excluded == ()
    assert _rel_paths(dossier) == ["Plan.txt"]
    assert not (dossier / "Privat").exists()
    assert len(_stock(world)) == 1

    _read(world, "Projekt", "1001_Halle Nord")
    index = (dossier / dossier_sheets.DOCUMENT_INDEX).read_text(encoding="utf-8")
    assert "Plan.txt" in index
    assert "geheim.txt" not in index


def test_blocked_subfolder_clears_analyses_and_file_list_without_it(world):
    """The analysis in "Privat" goes, the file list of the case has only the file
    outside left."""
    dossier = _hall(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Privat/geheim.txt")
    world.locks({"type": "Projekt", "rel_path": "1001_Halle Nord/Privat", "identifier": ""})

    _sweep(world)

    assert _rel_paths(dossier) == ["Plan.txt"]
    items = case_read.list_files(_folder(world, "Projekt", "1001_Halle Nord"), round_=world.round)
    assert [d.rel_path for d in items.files] == ["Plan.txt"]


def test_subfolder_with_hand_written_content_stays(world):
    """A blocked subfolder in which a person has put something is not deleted."""
    dossier = _hall(world)
    (dossier / "Privat" / "Eigene Notiz.md").write_text("von Hand\n", encoding="utf-8")
    world.exclude("Projekt", "*/Privat")

    _sweep(world)

    assert (dossier / "Privat" / "Eigene Notiz.md").is_file()


# === Another folder on the path ==================================================================


def test_displaced_dossier_keeps_its_analyses(world):
    """The folder of the dossier is gone; another one, with a dossier of its own, has its name."""
    world.case("1001_Beratung", {"Klage.txt": "Klage Anna\n"})
    anna = _read(world, "Projekt", "1001_Beratung")
    _analysis(anna, "Klage.txt")
    world.case("1002_Beratung", {"Miete.txt": "Miete Max\n"})
    _read(world, "Projekt", "1002_Beratung")
    root = world.location.volume("Projekt")
    (root / "1001_Beratung").rename(world.location.file_store / "weggelegt")
    (root / "1002_Beratung").rename(root / "1001_Beratung")

    assert _sweep(world).analyses == 0
    assert _rel_paths(anna) == ["Klage.txt"]


def _restored(world: World) -> None:
    """The volume as after a restored backup or on a new server: same names, files and times, every
    folder with a new identifier."""
    root = world.location.volume("Projekt")
    old = world.location.file_store / "alter Server"
    root.rename(old)
    shutil.copytree(old, root)


def _with_full_text(world: World, rel_path: str, file: str) -> Path:
    """A case that was read in, with the full text of its only file."""
    world.case(rel_path, {file: f"{file} von {rel_path}\n"})
    dossier = _read(world, "Projekt", rel_path)
    _analysis(dossier, file)
    return dossier


def _anna_and_max(world: World) -> tuple[Path, Path, Path]:
    """Two dossiers with full texts, and the volume."""
    anna = _with_full_text(world, "1001_Beratung", "Klage.txt")
    max_ = _with_full_text(world, "1002_Beratung", "Miete.txt")
    return anna, max_, world.location.volume("Projekt")


def _moves_up(world: World, root: Path) -> None:
    """The folder of Anna leaves the volume, the one of Max gets its name."""
    (root / "1001_Beratung").rename(world.location.file_store / "weggelegt")
    (root / "1002_Beratung").rename(root / "1001_Beratung")


def _key_change(dossier: Path, **fields) -> None:
    dossier_key.write(dossier, dataclasses.replace(dossier_key.read(dossier), **fields))


def _without_identifiers(monkeypatch: pytest.MonkeyPatch) -> None:
    real = file_store.subfolder
    monkeypatch.setattr(
        file_store,
        "subfolder",
        lambda path: tuple(dataclasses.replace(o, identifier=None) for o in real(path)),
    )


def test_after_a_new_server_an_excluded_subfolder_is_cleaned(world):
    """The key still carries the old identifier: the case was not read since."""
    dossier = _hall(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Privat/geheim.txt")
    before = dossier_key.read(dossier).folder_identifier
    _restored(world)
    assert _folder(world, "Projekt", "1001_Halle Nord").identifier != before
    world.exclude("Projekt", "**/Privat")

    assert _sweep(world).analyses == 1
    assert _rel_paths(dossier) == ["Plan.txt"]


def test_after_a_new_server_the_text_of_a_file_that_is_gone_goes(world):
    dossier = _hall(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Privat/geheim.txt")
    _restored(world)
    plan = world.location.volume("Projekt") / "1001_Halle Nord" / "Plan.txt"
    plan.rename(world.location.file_store / "Plan.txt")

    assert _sweep(world).analyses == 1
    assert _rel_paths(dossier) == ["Privat/geheim.txt"]


def test_swapped_folders_keep_the_analyses_of_both_dossiers(world):
    anna, max_, root = _anna_and_max(world)
    (root / "1001_Beratung").rename(root / "beiseite")
    (root / "1002_Beratung").rename(root / "1001_Beratung")
    (root / "beiseite").rename(root / "1002_Beratung")

    assert _sweep(world).analyses == 0
    assert (_rel_paths(anna), _rel_paths(max_)) == (["Klage.txt"], ["Miete.txt"])


def test_two_dossiers_on_one_path_only_the_one_of_the_folder_is_cleaned(world):
    """The state after the folder that moved up was read under its new name."""
    anna, max_, root = _anna_and_max(world)
    _moves_up(world, root)
    there = root / "1001_Beratung"
    _key_change(max_, folder_name=there.name, path=there)
    (there / "Miete.txt").rename(world.location.file_store / "Miete.txt")

    assert _sweep(world).analyses == 1
    assert (_rel_paths(anna), _rel_paths(max_)) == (["Klage.txt"], [])


def test_unknown_identifier_with_a_broken_key_somewhere_deletes_nothing(world):
    """The broken key may be the one that carries it."""
    anna, max_, root = _anna_and_max(world)
    _moves_up(world, root)
    dossier_key.file(max_).write_text("{", encoding="utf-8")

    assert _sweep(world).analyses == 0
    assert _rel_paths(anna) == ["Klage.txt"]


@pytest.mark.parametrize("target", ["1001_Beratung alt", "Archiv/1001_Beratung"])
def test_new_folder_on_the_path_while_the_old_one_lies_elsewhere_deletes_nothing(world, target):
    """The new folder has no dossier yet; the one of this dossier was renamed or moved."""
    _with_full_text(world, "Archiv/1000_Kita", "Brief.txt")
    anna, _, root = _anna_and_max(world)
    (root / "1001_Beratung").rename(root / target)
    world.case("1001_Beratung", {"Neu.txt": "Neu\n"})

    assert _sweep(world).analyses == 0
    assert _rel_paths(anna) == ["Klage.txt"]


def test_new_folder_on_the_path_and_the_old_one_nowhere_counts_as_restored(world):
    """Nothing tells it from a restored backup: reading in gives it this dossier too."""
    anna, _, root = _anna_and_max(world)
    (root / "1001_Beratung").rename(world.location.file_store / "weggelegt")
    world.case("1001_Beratung", {"Neu.txt": "Neu\n"})

    assert _sweep(world).analyses == 1
    assert _rel_paths(anna) == []
    folder = _folder(world, "Projekt", "1001_Beratung")
    (assignment,) = dossier_assignment.assign([folder], round_=world.round, book=world.book)
    assert assignment.dossier == anna


@pytest.mark.parametrize("remembered", [True, False], ids=["old_identifier", "none"])
def test_server_without_identifiers_is_cleaned_by_the_path(world, monkeypatch, remembered):
    dossier = _hall(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Privat/geheim.txt")
    if not remembered:
        _key_change(dossier, folder_identifier=None)
    _without_identifiers(monkeypatch)
    world.exclude("Projekt", "**/Privat")

    assert _sweep(world).analyses == 1
    assert _rel_paths(dossier) == ["Plan.txt"]


def test_server_without_identifiers_two_dossiers_on_one_path_delete_nothing(world, monkeypatch):
    """Whose folder it is cannot be told."""
    anna, max_, root = _anna_and_max(world)
    there = root / "1001_Beratung"
    _key_change(max_, folder_name=there.name, path=there)
    _without_identifiers(monkeypatch)

    assert _sweep(world).analyses == 0
    assert (_rel_paths(anna), _rel_paths(max_)) == (["Klage.txt"], ["Miete.txt"])


def test_after_a_new_server_name_an_excluded_subfolder_is_cleaned(world):
    """The key still names the old path, nothing lies there: only the text excluded by name goes."""
    dossier = _hall(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Privat/geheim.txt")
    (dossier / "_Notes.md").write_text("von Hand\n", encoding="utf-8")
    root = world.location.volume("Projekt")
    root.rename(world.location.file_store / "neuer Server")
    world.exclude("Projekt", "**/Privat")

    assert _sweep(world).analyses == 1

    assert _rel_paths(dossier) == ["Plan.txt"]
    assert not (dossier / "Privat").exists()
    assert (dossier / "_Notes.md").read_text(encoding="utf-8") == "von Hand\n"
    assert _sweep(world) == clean_up.Result()


def test_in_doubt_only_the_full_texts_in_excluded_subfolders_go(world):
    """A broken key puts every dossier with an unknown identifier in doubt. What lies in the
    subfolder shows the path of the text; an archive counts with its own place, not its content."""
    dossier = _hall(world)
    going = ["Privat/geheim.txt", "Privat/Alt/Lohn.txt", "Privat/Pakete.zip › innen.txt"]
    staying = ["Fort.txt", "Pakete.zip › Privat/innen.txt", "Plan.txt", "Privat.txt"]
    (dossier / "Privat" / "Alt").mkdir()
    (dossier / "Pakete.zip › Privat").mkdir()
    for rel_path in going + staying:
        _analysis(dossier, rel_path)
    by_hand = dossier / "Privat" / "Analysis_Gesehen.md"
    by_hand.write_text("Meine Analyse\n", encoding="utf-8")
    (dossier / "_Notes.md").write_text("von Hand\n", encoding="utf-8")
    world.case("1002_Kita", {"Brief.txt": "Brief\n"})
    dossier_key.file(_read(world, "Projekt", "1002_Kita")).write_text("{", encoding="utf-8")
    _restored(world)
    world.exclude("Projekt", "**/Privat")

    assert _sweep(world).analyses == len(going)

    assert _rel_paths(dossier) == sorted(staying)
    assert by_hand.read_text(encoding="utf-8") == "Meine Analyse\n"
    assert (dossier / "_Notes.md").read_text(encoding="utf-8") == "von Hand\n"


def test_an_exclusion_of_folders_leaves_the_text_of_a_file_it_would_fit(world):
    """Exclusions hold for folders: reading in never puts a file to them."""
    dossier = _hall(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Privat/geheim.txt")
    world.exclude("Projekt", "*/*")

    assert _sweep(world).analyses == 1
    assert _rel_paths(dossier) == ["Plan.txt"]


# === Whole case ==================================================================================


def test_case_blocked_afterwards_disappears_in_the_sweep(world):
    """Analyses, index, web page, list of the minutes and the manifest are gone; notes,
    parts and parties stay; the other case stays untouched."""
    hall = _hall(world)
    world.case("1002_Kita", {"Brief.txt": "Brief\n"})
    daycare = _read(world, "Projekt", "1002_Kita")
    for sheet in (dossier_sheets.WEB_PAGE, dossier_sheets.PARTIES, LIST_FILE):
        dossier_sheets.write(hall, sheet, "Text\n")
    (hall / "_Notes.md").write_text("# Notizen\nvon Hand ergänzt\n", encoding="utf-8")
    _analysis(hall, "Plan.txt")
    _analysis(hall, "Privat/geheim.txt")
    daycare_beforehand = (daycare / dossier_sheets.DOCUMENT_INDEX).read_bytes()
    hall_id = _dossier_id(hall)
    world.locks({"type": "Projekt", "rel_path": "1001_Halle Nord", "identifier": ""})

    result = _sweep(world)

    assert result.excluded == (hall_id,)
    for sheet in (dossier_sheets.DOCUMENT_INDEX, dossier_sheets.WEB_PAGE, LIST_FILE):
        assert not (hall / sheet).exists()
    assert _rel_paths(hall) == []
    assert not (hall / "Privat").exists()
    assert (hall / "_Notes.md").read_text(encoding="utf-8").endswith("von Hand ergänzt\n")
    assert (hall / dossier_sheets.PARTIES).is_file()
    assert dossier_parts.state_read(hall)["excluded"] == "2030-06-01"
    assert hall_id not in _stock(world)
    assert (daycare / dossier_sheets.DOCUMENT_INDEX).read_bytes() == daycare_beforehand
    assert len(_stock(world)) == 1


def test_findings_of_an_excluded_case_go_waiting_and_done(world):
    """Those of another dossier stay; one that arrives later goes with the next sweep."""
    hall = _dossier_id(_hall(world))
    world.case("1002_Kita", {"Brief.txt": "Brief\n"})
    daycare = _dossier_id(_read(world, "Projekt", "1002_Kita"))
    folder = locations.compose(world.round).inbox / inbox.FINDINGS_FOLDER
    (folder / inbox.DONE).mkdir(parents=True)

    def place() -> None:
        for dossier_id in (hall, daycare):
            (folder / f"{dossier_id}_aaaaaa.json").write_text("{}", encoding="utf-8")
            done = folder / inbox.DONE / f"{dossier_id}_bbbbbb_20300304_102030_123456.json"
            done.write_text("{}", encoding="utf-8")

    def owners() -> list[str]:
        return sorted(path.name[:12] for path in folder.rglob("*.json"))

    place()
    _sweep(world)
    assert owners() == sorted([hall, hall, daycare, daycare])

    world.locks({"type": "Projekt", "rel_path": "1001_Halle Nord", "identifier": ""})
    _sweep(world)
    assert owners() == [daycare, daycare]

    place()
    _sweep(world)
    assert owners() == [daycare, daycare]


def test_case_excluded_afterwards_bears_the_remark_on_the_page(world):
    """The page stays and bears "ausgeschlossen"; analyses also in subfolders go,
    what a person wrote and the parts stay."""
    dossier = _hall(world)
    _analysis(dossier, "Privat/geheim.txt")
    (dossier / "Privat" / "Analysis_Hand.md").write_text("Von Hand\n", encoding="utf-8")
    world.exclude("Projekt", "1001_Halle Nord")

    result = _sweep(world)

    assert result.excluded == (_dossier_id(dossier),)
    page = _page(dossier)
    assert "excluded: 2030-06-01" in page
    assert _rel_paths(dossier) == []
    assert (dossier / "Privat" / "Analysis_Hand.md").is_file()
    assert (dossier_parts.parts_folder(dossier) / dossier_parts.STATE).is_file()
    assert _stock(world) == set()


def test_page_of_a_filled_dossier_shows_the_box(world):
    dossier = _hall(world)
    dossier_publish.change(
        dossier,
        lambda _: dossier_parts.Change(parts={"about_what": {"summary": "Halle Nord"}}),
        dossier_id=_dossier_id(dossier),
        values=dossier_publish.values(world.round),
    )
    world.locks({"type": "Projekt", "rel_path": "1001_Halle Nord", "identifier": ""})

    _sweep(world)

    assert "> [!warning] Vorgang ausgeschlossen" in _page(dossier)


def test_excluded_case_is_remarked_only_once(world, fake_clock):
    """The day of the exclusion stays; a second sweep does nothing more."""
    dossier = _hall(world)
    world.locks({"type": "Projekt", "rel_path": "1001_Halle Nord", "identifier": ""})
    _sweep(world)
    page = _page(dossier)

    fake_clock.before_places(timedelta(days=1))

    assert _sweep(world) == clean_up.Result()
    assert _page(dossier) == page
    assert dossier_parts.state_read(dossier)["excluded"] == "2030-06-01"


def test_renamed_then_blocked_by_identifier_is_cleaned_under_the_old_key(world):
    """The folder is now named differently, the block names the new path and the
    old identifier; the dossier under the old key is cleaned, its notes stay."""
    dossier = _hall(world)
    identifier = dossier_key.read(dossier).folder_identifier
    assert identifier
    case = world.location.volume("Projekt") / "1001_Halle Nord"
    case.rename(case.with_name("1001_Halle Sued"))
    world.locks({"type": "Projekt", "rel_path": "1001_Halle Sued", "identifier": identifier})

    result = _sweep(world)

    assert result.excluded == (_dossier_id(dossier),)
    assert not (dossier / dossier_sheets.DOCUMENT_INDEX).exists()
    assert (dossier / "_Notes.md").is_file()
    assert _stock(world) == set()


def test_block_by_identifier_only_takes_hold_with_the_identifier_from_the_key(world):
    """Without a key there is no identifier; no fallback to the manifest takes place."""
    dossier = _hall(world)
    identifier = dossier_key.read(dossier).folder_identifier
    dossier_key.file(dossier).unlink()
    world.locks({"type": "Projekt", "rel_path": "", "identifier": identifier})

    assert _sweep(world) == clean_up.Result()

    assert (dossier / dossier_sheets.DOCUMENT_INDEX).is_file()
    assert len(_stock(world)) == 1


def test_vanished_case_is_never_cleaned_up(world):
    """If the server folder was renamed or moved, the dossier stays with its stock."""
    dossier = _hall(world)
    case = world.location.volume("Projekt") / "1001_Halle Nord"
    case.rename(case.with_name("1001_Halle Sued"))

    assert _sweep(world) == clean_up.Result()

    assert (dossier / dossier_sheets.DOCUMENT_INDEX).is_file()
    assert len(_stock(world)) == 1


# === Exclusion lifted ============================================================================


def test_blocked_later_is_cleaned_and_unblocked_comes_back(world):
    """Blocked is cleaned with a remark; unblocked, the remark goes, the case
    comes back into the stock on reading."""
    dossier = _hall(world)
    dossier_id = _dossier_id(dossier)
    world.locks({"type": "Projekt", "rel_path": "1001_Halle Nord", "identifier": ""})
    _sweep(world)
    assert "excluded: 2030-06-01" in _page(dossier)

    world.locks()
    result = _sweep(world)

    assert result.release == (dossier_id,)
    assert "excluded" not in _page(dossier)
    assert dossier_parts.state_read(dossier)["excluded"] is None
    _read(world, "Projekt", "1001_Halle Nord")
    assert _stock(world) == {dossier_id}
    assert (dossier / dossier_sheets.DOCUMENT_INDEX).is_file()


def test_remark_hangs_on_the_dossier_not_on_a_marker(world):
    """If a dossier bears the remark and the folder is free, the sweep takes it away."""
    dossier = _hall(world)
    dossier_id = _dossier_id(dossier)
    dossier_publish.change(
        dossier,
        lambda _: dossier_parts.Change(state={"excluded": "2030-01-01"}),
        dossier_id=dossier_id,
        values=dossier_publish.values(world.round),
    )
    assert "excluded: 2030-01-01" in _page(dossier)

    result = _sweep(world)

    assert result.release == (dossier_id,)
    assert "excluded" not in _page(dossier)
    assert _stock(world) == {dossier_id}


# === Manifest last ===============================================================================


def test_if_cleaning_aborts_the_manifest_stays_and_the_next_sweep_goes_on(world, monkeypatch):
    dossier = _hall(world)
    dossier_id = _dossier_id(dossier)
    world.locks({"type": "Projekt", "rel_path": "1001_Halle Nord", "identifier": ""})
    real = dossier_publish.change

    def broken(*_args, **_kwargs):
        raise RuntimeError("Schreiben scheitert")

    monkeypatch.setattr(dossier_publish, "change", broken)
    with pytest.raises(RuntimeError, match="Schreiben scheitert"):
        _sweep(world)
    assert _stock(world) == {dossier_id}

    monkeypatch.setattr(dossier_publish, "change", real)
    assert _sweep(world).excluded == (dossier_id,)
    assert _stock(world) == set()


# === A file in the memory that cannot be read ====================================================

ANSI = "Prüfung\n".encode("cp1252")


def _unreadable(dossier: Path, name: str = "Analysis_Gesehen.md") -> Path:
    file = dossier / name
    file.write_bytes(ANSI)
    return file


def _named_in_warning(caplog: pytest.LogCaptureFixture, *names: str) -> bool:
    return any(
        all(name in record.getMessage() for name in names)
        for record in caplog.records
        if record.levelname == "WARNING"
    )


def test_unreadable_analysis_stops_neither_other_cases_nor_free_folders(world, caplog):
    """In the first pass, before the cases that are blocked: they and the free folders still go, and
    in the case itself everything but the unreadable file is cleaned up."""
    hall = _hall(world)
    for rel_path in ("Plan.txt", "Fort.txt", "Privat/geheim.txt"):
        _analysis(hall, rel_path)
    by_hand = _unreadable(hall)
    blocked = _with_full_text(world, "1002_Kita", "Brief.txt")
    blocked_id = _dossier_id(blocked)
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    templates = _read(world, "Allgemein", "Vorlagen")
    shutil.move(world.general / "Vorlagen", world.location.file_store / "weggelegt")
    world.exclude("Projekt", "1002_Kita", "*/Privat")

    result = _sweep(world)

    assert result.excluded == (blocked_id,)
    assert result.units == ("Vorlagen",)
    assert result.analyses == 2
    assert list(blocked.glob("Analysis_*")) == []
    assert not templates.exists()
    assert by_hand.read_bytes() == ANSI
    assert sorted(p.name for p in hall.glob("Analysis_*")) == [
        "Analysis_Gesehen.md",
        "Analysis_Plan.txt.md",
    ]
    assert not (hall / "Privat").exists()
    assert _named_in_warning(caplog, hall.name, by_hand.name)


def test_blocked_case_with_an_unreadable_analysis_loses_everything_else(world, caplog):
    hall = _hall(world)
    _analysis(hall, "Plan.txt")
    _analysis(hall, "Privat/geheim.txt")
    by_hand = _unreadable(hall)
    hall_id = _dossier_id(hall)
    world.exclude("Projekt", "1001_Halle Nord")

    assert _sweep(world).excluded == (hall_id,)

    assert [p.name for p in hall.rglob("Analysis_*")] == [by_hand.name]
    assert by_hand.read_bytes() == ANSI
    assert not (hall / dossier_sheets.DOCUMENT_INDEX).exists()
    assert "excluded: 2030-06-01" in _page(hall)
    assert _stock(world) == set()
    assert _named_in_warning(caplog, hall.name, by_hand.name)

    caplog.clear()
    assert _sweep(world) == clean_up.Result()
    assert _named_in_warning(caplog, hall.name, by_hand.name)


def test_locked_analysis_of_a_blocked_case_goes_in_the_next_sweep(world, caplog):
    hall = _hall(world)
    _analysis(hall, "Plan.txt")
    _analysis(hall, "Privat/geheim.txt")
    world.exclude("Projekt", "1001_Halle Nord")

    with access.locked(analyses.path(hall, "Plan.txt")):
        assert _sweep(world).excluded == (_dossier_id(hall),)
        assert _named_in_warning(caplog, hall.name, "Analysis_Plan.txt.md")
    assert _rel_paths(hall) == ["Plan.txt"]

    assert _sweep(world).excluded == (_dossier_id(hall),)
    assert _rel_paths(hall) == []


def test_changed_placeholder_in_an_old_character_set_stops_nothing(world, caplog):
    hall = _hall(world)
    by_hand = _unreadable(hall / "Privat", "_Folder.md")
    blocked = _with_full_text(world, "1002_Kita", "Brief.txt")
    world.exclude("Projekt", "1002_Kita", "*/Privat")

    assert _sweep(world).excluded == (_dossier_id(blocked),)

    assert by_hand.read_bytes() == ANSI
    assert _named_in_warning(caplog, hall.name)


def test_memory_not_writable_still_ends_the_clean_up(world):
    hall = _hall(world)
    _analysis(hall, "Plan.txt")
    world.exclude("Projekt", "1001_Halle Nord")

    with access.not_writable(hall), pytest.raises(OSError):
        _sweep(world)
    assert len(_stock(world)) == 1


def test_memory_gone_in_between_still_ends_the_clean_up(world, monkeypatch):
    hall = _hall(world)
    _analysis(hall, "Plan.txt")
    world.exclude("Projekt", "1001_Halle Nord")
    text = analyses.path(hall, "Plan.txt")
    real = files.read_text

    def gone(path):
        if Path(path) == text:
            raise files.Unreadable(errno.ENOENT, "location above cannot be checked", str(path))
        return real(path)

    monkeypatch.setattr(files, "read_text", gone)
    with pytest.raises(files.Unreadable):
        _sweep(world)
    assert len(_stock(world)) == 1


# === A file in the memory that cannot be deleted =================================================

# Under Linux the folder decides about deleting, not the file.
only_windows = pytest.mark.skipif(not access.WINDOWS, reason="nur Windows hält die Datei fest")


@contextlib.contextmanager
def _write_protected(file: Path):
    file.chmod(0o444)
    try:
        yield
        assert not file.stat().st_mode & 0o222, "the write protection was removed"
    finally:
        if file.exists():
            file.chmod(0o666)


@only_windows
def test_write_protected_full_text_stops_neither_other_cases_nor_free_folders(world, caplog):
    hall = _hall(world)
    for rel_path in ("Privat/a.txt", "Privat/geheim.txt", "Fort.txt"):
        _analysis(hall, rel_path)
    blocked = _with_full_text(world, "1002_Kita", "Brief.txt")
    folder = world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    unit = _read(world, "Allgemein", folder.name)
    (unit / "Privat").mkdir()
    _analysis(unit, "Privat/b.txt")
    world.locks({"type": "Allgemein", "rel_path": "Vorlagen/Privat", "identifier": ""})
    world.exclude("Projekt", "1002_Kita", "*/Privat")
    before = sorted(world.location.memory.iterdir())

    with _write_protected(analyses.path(hall, "Privat/a.txt")):
        result = _sweep(world)
        assert result.excluded == (_dossier_id(blocked),)
        assert result.analyses == 3
        assert _rel_paths(hall) == ["Plan.txt", "Privat/a.txt"]
        assert _rel_paths(unit) == ["Muster.txt"]
        assert _named_in_warning(caplog, hall.name, "Analysis_a.txt.md")
        assert sorted(world.location.memory.iterdir()) == before
        assert list(world.location.memory.rglob("*.tmp")) == []

    assert _sweep(world).analyses == 1
    assert not (hall / "Privat").exists()


@only_windows
def test_write_protected_files_of_a_blocked_case_keep_nothing_else(world, caplog):
    """The document index is one of them; both go in the first sweep that may delete them."""
    hall = _hall(world)
    for rel_path in ("Plan.txt", "Privat/geheim.txt"):
        _analysis(hall, rel_path)
    index = hall / dossier_sheets.DOCUMENT_INDEX
    world.exclude("Projekt", "1001_Halle Nord")

    with _write_protected(index), _write_protected(analyses.path(hall, "Plan.txt")):
        assert _sweep(world).excluded == (_dossier_id(hall),)
        assert _rel_paths(hall) == ["Plan.txt"]
        assert "excluded: 2030-06-01" in _page(hall)
        assert _stock(world) == set()
        assert _named_in_warning(caplog, hall.name, index.name)
        assert _named_in_warning(caplog, hall.name, "Analysis_Plan.txt.md")

    assert _sweep(world).excluded == (_dossier_id(hall),)
    assert _rel_paths(hall) == []
    assert not index.exists()


@only_windows
def test_placeholder_held_open_stops_nothing_and_goes_in_the_next_sweep(world, caplog):
    hall = _hall(world)
    dossier_sheets.subfolder_create(hall, ["Privat"], wording.text("human_task.placeholder"))
    blocked = _with_full_text(world, "1002_Kita", "Brief.txt")
    world.exclude("Projekt", "1002_Kita", "*/Privat")

    with access.locked(hall / "Privat" / "_Folder.md"):
        assert _sweep(world).excluded == (_dossier_id(blocked),)
        assert _named_in_warning(caplog, hall.name, "_Folder.md")
    assert (hall / "Privat").is_dir()

    _sweep(world)
    assert not (hall / "Privat").exists()


@only_windows
def test_write_protected_file_keeps_only_its_free_folder(world, caplog):
    """It stays in the stock too, so that the next sweep tries again."""
    for name in ("Technik", "Vorlagen"):
        world.unit(name, {"Muster.txt": "Muster\n"})
    technology = _read(world, "Allgemein", "Technik")
    templates = _read(world, "Allgemein", "Vorlagen")
    for unit in (technology, templates):
        _analysis(unit, "Muster.txt")
    world.exclude("Allgemein", "Technik", "Vorlagen")

    with _write_protected(analyses.path(technology, "Muster.txt")):
        assert _sweep(world).units == ("Vorlagen",)
        assert _named_in_warning(caplog, "Technik", "Analysis_Muster.txt.md")
        assert not templates.exists()
        assert _units(world) == ["Technik"]

    assert _sweep(world).units == ("Technik",)
    assert not technology.exists()
    assert _units(world) == []


@only_windows
@pytest.mark.parametrize("kind", ["Projekt", "Allgemein"])
def test_nothing_deletable_in_a_memory_not_writable_still_ends_the_clean_up(world, kind):
    if kind == "Projekt":
        memory = _hall(world)
        _analysis(memory, "Privat/geheim.txt")
        world.exclude("Projekt", "*/Privat")
        file = analyses.path(memory, "Privat/geheim.txt")
    else:
        world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
        memory = _read(world, "Allgemein", "Vorlagen")
        file = memory / dossier_sheets.DOCUMENT_INDEX
        world.exclude("Allgemein", "Vorlagen")

    with (
        _write_protected(file),
        access.not_writable(memory.parent),
        pytest.raises(PermissionError),
    ):
        _sweep(world)
    assert file.is_file()
    assert len(_stock(world)) == 1


# === Units =======================================================================================


def test_excluded_unit_is_removed_completely(world):
    """Folder in the memory and stock entry are gone."""
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    world.unit("Technik", {"Handbuch.txt": "Handbuch\n"})
    templates = _read(world, "Allgemein", "Vorlagen")
    technology = _read(world, "Allgemein", "Technik")
    world.exclude("Allgemein", "Vorlagen")

    result = _sweep(world)

    assert result.units == ("Vorlagen",)
    assert not templates.exists()
    assert technology.is_dir()
    assert len(_stock(world)) == 1


@pytest.mark.parametrize("by_lock", [True, False], ids=["blocklist", "exclusion"])
def test_blocked_subfolder_of_a_unit_loses_its_full_texts(world, monkeypatch, by_lock):
    """Without reading and without asking the server; what a person wrote stays."""
    folder = world.unit("Archiv/Vorlagen", {"Muster.txt": "Muster\n"})
    for name in ("Privat", "Leer"):
        (folder / name).mkdir()
        (folder / name / "geheim.txt").write_text("geheim\n", encoding="utf-8")
    unit = _read(world, "Allgemein", "Archiv/Vorlagen")
    dossier_sheets.subfolder_create(
        unit, ["Privat", "Leer"], wording.text("human_task.placeholder")
    )
    for rel_path in ("Muster.txt", "Fort.txt", "Privat/geheim.txt", "Leer/geheim.txt"):
        _analysis(unit, rel_path)
    by_hand = [_unreadable(unit / "Privat"), unit / "Privat" / "Notiz.md"]
    by_hand[1].write_text("von Hand\n", encoding="utf-8")
    if by_lock:
        world.locks(
            *(
                {"type": "Allgemein", "rel_path": f"Archiv/Vorlagen/{name}", "identifier": ""}
                for name in ("Privat", "Leer")
            )
        )
    else:
        world.exclude("Allgemein", "**/Privat", "Archiv/*/Leer")

    def never(*_args, **_kwargs):
        raise AssertionError("the server is asked")

    monkeypatch.setattr(case_read, "list_files", never)
    result = _sweep(world)

    assert (result.units, result.analyses) == ((), 2)
    assert sorted(p.name for p in unit.rglob("Analysis_*")) == [
        "Analysis_Fort.txt.md",
        "Analysis_Gesehen.md",
        "Analysis_Muster.txt.md",
    ]
    assert not (unit / "Leer").exists()
    assert all(file.is_file() for file in by_hand)
    assert len(_stock(world)) == 1
    assert _sweep(world) == clean_up.Result()


@pytest.mark.parametrize("kind", ["Projekt", "Allgemein"])
def test_subfolder_with_a_forbidden_name_is_cleaned_only_when_blocked(world, monkeypatch, kind):
    """Linux allows `:` on the server. Windows cannot create it, so `#` stands for it here."""
    forbidden = re.compile(r'[\x00-\x1f<>:"/\\|?*#]')
    monkeypatch.setattr(rel_path_text, "FORBIDDEN_IN_FILE_NAMES", forbidden)
    if kind == "Projekt":
        name = "1001_Halle"
        folder = world.case(name, {"Plan.txt": "Plan\n"})
    else:
        name = "Vorlagen#1"
        folder = world.unit(name, {"Plan.txt": "Plan\n"})
    _put(folder, "Privat#/Tief/g.txt", "Offen#/o.txt")
    memory = _read(world, kind, name)
    texts = ["Offen#/o.txt", "Plan.txt", "Privat#/Tief/g.txt"]
    assert _rel_paths(memory) == texts
    subfolder = dossier_sheets.unit(memory, "Privat#")

    assert _sweep(world) == clean_up.Result()
    assert _rel_paths(memory) == texts

    world.exclude(kind, "*/Privat#")
    assert _sweep(world).analyses == 1
    assert _rel_paths(memory) == texts[:2]
    assert not subfolder.exists()
    assert _sweep(world) == clean_up.Result()

    world.exclude(kind, name)
    _sweep(world)
    assert _rel_paths(memory) == [] if kind == "Projekt" else not memory.exists()


def test_blocked_subfolder_of_a_unit_counts_from_the_root_of_its_volume(world):
    """The entry is called "P – Hallen", the folder on the volume "Hallen"; a unit that waits under
    its former name is cleaned up too."""
    former = _former_name(world)
    today = former.with_name("P – Hallen")
    _analysis(former, "H2.txt")
    for entry in (former, today):
        (entry / "Privat").mkdir()
        _analysis(entry, "Privat/geheim.txt")
    world.locks({"type": "Allgemein", "rel_path": "Hallen/Privat", "identifier": ""})

    result = _sweep(world)

    assert (result.units, result.analyses) == ((), 2)
    assert _rel_paths(former) == ["H1.txt", "H2.txt"]
    assert _rel_paths(today) == ["H1.txt"]


def test_unit_on_a_case_volume_follows_the_blocks_of_that_volume(world):
    """The blocks of the free folders do not hold there, those of the cases do."""
    name = "Allgemeines"
    folder = world.location.volume("Projekt") / name
    folder.mkdir()
    (folder / "A.txt").write_text("A\n", encoding="utf-8")
    unit = _read_folder(
        world,
        dossier_assignment.Folder(type="Allgemein", folder_name=name, path=folder, identifier=None),
    )
    for rel_path in ("Privat/a.txt", "Lohn/b.txt"):
        (unit / rel_path).parent.mkdir()
        _analysis(unit, rel_path)
    disabled = {"Projekt": ["*/Privat"], "Allgemein": ["*/Lohn"]}
    world.location.config_change({"storage": {"sources": _sources(disabled)}})

    assert _sweep(world).analyses == 1
    assert _rel_paths(unit) == ["A.txt", "Lohn/b.txt"]


def test_unit_whose_folder_in_the_memory_is_gone_stops_nothing(world):
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    unit = _read(world, "Allgemein", "Vorlagen")
    unit.rename(world.location.file_store / "weggelegt")
    world.exclude("Allgemein", "**/Privat")

    assert _sweep(world) == clean_up.Result()


def test_vanished_unit_is_removed(world):
    """If the server folder is missing while the volume is reachable, the dossier
    folder goes."""
    folder = world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    unit = _read(world, "Allgemein", "Vorlagen")
    shutil.rmtree(folder)

    assert _sweep(world).units == ("Vorlagen",)

    assert not unit.exists()
    assert _stock(world) == set()


@pytest.mark.parametrize("file", ["_Notes.md", "Privat/Skizze.dwg"])
def test_vanished_unit_stays_with_what_a_person_put_into_it(world, caplog, file):
    """With its entry in the stock; excluded subfolders are still cleaned. The others go."""
    rel_paths = ("Archiv/Vorlagen", "Archiv/Muster")
    folders = [world.unit(rel_path, {"Muster.txt": "Muster\n"}) for rel_path in rel_paths]
    unit, other = (_read(world, "Allgemein", rel_path) for rel_path in rel_paths)
    placeholder = wording.text("human_task.placeholder")
    for memory in (unit, other):
        dossier_sheets.subfolder_create(memory, ["Privat"], placeholder)
    for rel_path in ("Muster.txt", "Privat/geheim.txt"):
        _analysis(unit, rel_path)
    by_hand = unit / file
    by_hand.write_bytes(b"\x00von Hand")
    for folder in folders:
        shutil.move(folder, world.location.file_store.parent / f"gone {folder.name}")
    world.exclude("Allgemein", "**/Privat")

    assert _sweep(world) == clean_up.Result(units=("Archiv/Muster",), analyses=1)

    assert by_hand.read_bytes() == b"\x00von Hand"
    assert _rel_paths(unit) == ["Muster.txt"]
    assert not other.exists()
    assert _units(world) == ["Archiv/Vorlagen"]
    assert _named_in_warning(caplog, "Archiv/Vorlagen", "no longer on the server", "did not write")
    assert _sweep(world) == clean_up.Result()

    shutil.move(by_hand, world.location.file_store.parent / "saved")
    assert _sweep(world).units == ("Archiv/Vorlagen",)
    assert not unit.exists()


@pytest.mark.parametrize("gone", [False, True])
def test_excluded_unit_goes_with_what_a_person_put_into_it(world, gone):
    folder = world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    unit = _read(world, "Allgemein", "Vorlagen")
    _note(world, "Vorlagen")
    if gone:
        shutil.move(folder, world.location.file_store.parent / "gone")
    world.exclude("Allgemein", "Vorlagen")

    assert _sweep(world).units == ("Vorlagen",)

    assert not unit.exists()
    assert _units(world) == []


@pytest.mark.parametrize("end", [".", " "], ids=["dot", "space"])
def test_whole_nights_an_excluded_unit_leaves_the_one_whose_name_lacks_only_its_end(
    world, fake_clock, end
):
    """A Linux server has both; Windows drops the end when it opens a folder."""
    server = world.unit("Alt", {"Plan.txt": "Plan\n"})
    os.mkdir(f"{files.long(server)}{end}")
    for _ in range(2):
        _next_night(world, fake_clock)
    assert _units(world) == ["Alt", f"Alt{end}"]
    memory = world.location.memory / "Allgemein" / "Alt"
    _note(world, "Alt")
    before = {file: file.read_bytes() for file in memory.rglob("*") if file.is_file()}
    assert analyses.path(memory, "Plan.txt") in before

    world.exclude("Allgemein", f"Alt{end}")
    for _ in range(2):
        _next_night(world, fake_clock)
        assert _units(world) == ["Alt"]
        assert {f: f.read_bytes() for f in memory.rglob("*") if f.is_file()} == before


def test_whole_nights_keep_a_vanished_unit_with_a_note_until_it_is_back(world, fake_clock):
    """The full texts stay too; the reconcile reports the unit as long as it is gone."""
    folder = world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    (folder / "Alt").mkdir()
    (folder / "Alt" / "A.txt").write_text("Alt\n", encoding="utf-8")
    world.unit("Rest", {"R.txt": "Rest\n"})
    names = ["Rest", "Vorlagen"]
    assert _next_night(world, fake_clock) == names
    unit = world.location.memory / "Allgemein" / "Vorlagen"
    note = _note(world, "Vorlagen")
    texts = ["Alt/A.txt", "Muster.txt"]
    assert _rel_paths(unit) == texts
    before = _stock(world)
    assert not _without_folder(world)

    away = world.location.file_store.parent / "away"
    shutil.move(folder, away)
    for _ in range(2):
        assert _next_night(world, fake_clock) == names
        assert note.is_file()
        assert _rel_paths(unit) == texts
        assert _stock(world) == before
    assert _without_folder(world)

    shutil.move(away, folder)
    (folder / "Neu.txt").write_text("Neu\n", encoding="utf-8")
    assert _next_night(world, fake_clock) == names
    assert _rel_paths(unit) == [*texts, "Neu.txt"]
    assert note.is_file()
    assert _stock(world) == before
    assert not _without_folder(world)


@pytest.mark.parametrize("changed", [False, True])
def test_vanished_unit_goes_with_placeholders_of_another_language(world, changed):
    """A placeholder is never written anew; one that a person changed is still theirs."""
    folder = world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    unit = _read(world, "Allgemein", "Vorlagen")
    dossier_sheets.subfolder_create(unit, ["Alt"], wording.text("human_task.placeholder"))
    if changed:
        with (unit / "Alt" / "_Folder.md").open("a", encoding="utf-8") as placeholder:
            placeholder.write("von Hand\n")
    shutil.move(folder, world.location.file_store.parent / "gone")
    world.location.config_change({"language": "en"})

    assert _sweep(world).units == (() if changed else ("Vorlagen",))

    assert unit.exists() == changed


@pytest.mark.parametrize("changed", [False, True])
def test_blocked_subfolder_goes_with_a_placeholder_of_another_language(world, changed):
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    unit = _read(world, "Allgemein", "Vorlagen")
    dossier_sheets.subfolder_create(unit, ["Privat"], wording.text("human_task.placeholder"))
    if changed:
        with (unit / "Privat" / "_Folder.md").open("a", encoding="utf-8") as placeholder:
            placeholder.write("von Hand\n")
    world.exclude("Allgemein", "**/Privat")
    world.location.config_change({"language": "en"})

    _sweep(world)

    assert (unit / "Privat").exists() == changed


def test_volume_unreachable_removes_no_unit(world):
    """If the volume is missing, the unit stays with its dossier folder."""
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    unit = _read(world, "Allgemein", "Vorlagen")

    with access.rel_path(world.general):
        assert _sweep(world) == clean_up.Result()

    assert unit.is_dir()
    assert len(_stock(world)) == 1


@pytest.mark.parametrize("reachable", [True, False])
def test_each_folder_of_the_server_is_listed_once_per_clean_up(world, monkeypatch, reachable):
    """However many units lie in it. One that cannot be listed is not asked again either, but
    never counts as empty."""
    names = ["Archiv/A", "Archiv/B", "Archiv/C", "Technik", "Vorlagen"]
    for name in names:
        world.unit(name, {"Muster.txt": "Muster\n"})
        _read(world, "Allgemein", name)
    shutil.move(world.general / "Archiv" / "B", world.location.file_store.parent / "gone")
    listed = []
    real = file_store.subfolder

    def counted(path):
        listed.append(Path(path))
        return real(path)

    monkeypatch.setattr(file_store, "subfolder", counted)
    archive = world.general / "Archiv"
    with contextlib.nullcontext() if reachable else access.not_listable(archive):
        assert _sweep(world).units == (("Archiv/B",) if reachable else ())

    assert sorted(p for p in listed if p.is_relative_to(world.general)) == [world.general, archive]
    assert _units(world) == [n for n in names if n != "Archiv/B" or not reachable]


def test_unit_under_full_path_clears_empty_intermediate_folders(world):
    """Empty intermediate folders go with the unit, one with a second unit stays."""
    first = world.unit("Archiv 2022/Vorlagen", {"a.txt": "a\n"})
    secondary = world.unit("Archiv 2023/Vorlagen", {"b.txt": "b\n"})
    world.unit("Archiv 2023/Muster", {"c.txt": "c\n"})
    for rel_path in ("Archiv 2022/Vorlagen", "Archiv 2023/Vorlagen", "Archiv 2023/Muster"):
        _read(world, "Allgemein", rel_path)
    shutil.rmtree(first)
    shutil.rmtree(secondary)

    result = _sweep(world)

    assert sorted(result.units) == ["Archiv 2022/Vorlagen", "Archiv 2023/Vorlagen"]
    root = world.location.memory / "Allgemein"
    assert not (root / "Archiv 2022").exists()
    assert sorted(p.name for p in (root / "Archiv 2023").iterdir()) == ["Muster"]
    assert len(_stock(world)) == 1


# === Loose files of a volume =====================================================================

LOOSE = "Allgemein (lose Dateien)"


def _loose(world: World, *names: str) -> Path:
    """Loose files next to the unit `Rechnungen`, both read in; the folder of the loose files."""
    for name in names:
        (world.general / name).write_text(f"{name}\n", encoding="utf-8")
    world.unit("Rechnungen", {"R1.txt": "Rechnung\n"})
    _read(world, "Allgemein", "Rechnungen")
    return _read_folder(
        world,
        dossier_assignment.Folder(
            type="Allgemein", folder_name=LOOSE, path=world.general, identifier=None
        ),
    )


def _units(world: World) -> list[str]:
    stock = manifest.stock(world.location.work_dir)
    return sorted(entry.header.folder_name for entry in stock.values())


def test_loose_files_go_with_the_last_counting_file(world):
    unit = _loose(world, "Notiz.txt", "Preisliste.txt")
    (world.general / "Notiz.txt").unlink()
    assert _sweep(world) == clean_up.Result()
    assert unit.is_dir()

    (world.general / "Preisliste.txt").unlink()
    (world.general / "Thumbs.db").write_text("x", encoding="utf-8")
    assert _sweep(world).units == (LOOSE,)

    assert not unit.exists()
    assert _units(world) == ["Rechnungen"]
    assert (world.location.memory / "Allgemein" / "Rechnungen").is_dir()


def test_whole_nights_keep_vanished_loose_files_with_a_note_until_one_is_back(
    world, fake_clock, caplog
):
    unit = _loose(world, "Preisliste.txt")
    assert _next_night(world, fake_clock) == [LOOSE, "Rechnungen"]
    assert _rel_paths(unit) == ["Preisliste.txt"]
    note = _note(world, LOOSE)
    shutil.move(world.general / "Preisliste.txt", world.location.file_store.parent / "gone.txt")
    before = _stock(world)

    for _ in range(2):
        assert _next_night(world, fake_clock) == [LOOSE, "Rechnungen"]
        assert note.is_file()
        assert _stock(world) == before
    assert _named_in_warning(caplog, LOOSE, "no longer on the server", "did not write")
    assert _without_folder(world)

    (world.general / "Neu.txt").write_text("Neu\n", encoding="utf-8")
    assert _next_night(world, fake_clock) == [LOOSE, "Rechnungen"]
    assert _rel_paths(unit) == ["Neu.txt"]
    assert note.is_file()
    assert _stock(world) == before
    assert not _without_folder(world)


@pytest.mark.parametrize("change", [{}, {"language": "en"}], ids=["same_name", "other_name"])
def test_volume_unreachable_removes_no_loose_files(world, change):
    """Not readable never means gone, neither for the current nor for a former name."""
    unit = _loose(world, "Notiz.txt")
    world.location.config_change(change)

    with access.rel_path(world.general):
        assert _sweep(world) == clean_up.Result()

    assert unit.is_dir()
    assert _units(world) == [LOOSE, "Rechnungen"]


def test_volume_not_listable_removes_no_loose_files(world):
    unit = _loose(world, "Notiz.txt")
    with access.not_listable(world.general):
        assert _sweep(world) == clean_up.Result()
    assert unit.is_dir()


def test_loose_files_under_a_former_name_are_removed(world):
    unit = _loose(world, "Notiz.txt")
    world.location.config_change({"language": "en"})

    assert _sweep(world).units == (LOOSE,)

    assert not unit.exists()
    assert _units(world) == ["Rechnungen"]


def _volume(world: World, path: Path, name: str = "") -> None:
    """The general volume is given under this path and name from now on."""
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes = [v for v in volumes if v["type"] != "Allgemein"]
    volumes.append({"type": "Allgemein", "path": str(path), "name": name})
    world.location.config_change({"machine": {"volumes": volumes}})


def _only_the_new_one_stays(world: World, old: str, new: str) -> None:
    """Both names were read in; the sweep removes the entry `old`. Where case does not count they
    share one folder in the memory, elsewhere the old folder goes."""
    root = world.location.memory / "Allgemein"
    assert _units(world) == sorted([old, new])

    assert _sweep(world).units == (old,)

    assert _units(world) == [new]
    assert (root / new / dossier_sheets.DOCUMENT_INDEX).is_file()
    assert len([p for p in root.iterdir() if p.name.casefold() == new.casefold()]) == 1
    assert _sweep(world) == clean_up.Result()


def test_volume_name_changed_only_in_case_keeps_the_folder_of_the_new_entry(world):
    """A poll reads the new name before the sweep removes the old one."""
    (world.general / "Notiz.txt").write_text("Notiz\n", encoding="utf-8")
    names = ("austausch", "Austausch")
    for name in names:
        _volume(world, world.general, name)
        _read_folder(
            world,
            dossier_assignment.Folder(
                type="Allgemein",
                folder_name=f"{name} (lose Dateien)",
                path=world.general,
                identifier=None,
            ),
        )

    _only_the_new_one_stays(world, *(f"{name} (lose Dateien)" for name in names))


def test_unit_renamed_only_in_case_keeps_the_folder_of_the_new_entry(world):
    folder = world.unit("Rechnungen", {"R1.txt": "Rechnung\n"})
    _read(world, "Allgemein", "Rechnungen")
    folder.rename(world.general / "rechnungen")
    _read(world, "Allgemein", "rechnungen")

    _only_the_new_one_stays(world, "Rechnungen", "rechnungen")


def test_both_entries_of_one_folder_gone_remove_the_folder(world):
    folder = world.unit("Rechnungen", {"R1.txt": "Rechnung\n"})
    _read(world, "Allgemein", "Rechnungen")
    renamed = folder.rename(world.general / "rechnungen")
    unit = _read(world, "Allgemein", "rechnungen")
    renamed.rename(world.location.file_store / "away")

    assert sorted(_sweep(world).units) == ["Rechnungen", "rechnungen"]

    assert not unit.exists()
    assert _units(world) == []


def test_loose_files_of_a_volume_no_longer_given_go_if_another_volume_holds_it(world):
    """`Scans` was a volume of its own and is only a unit of the other one now."""
    folder = world.unit("Scans", {"S1.txt": "Scan\n"})
    _volume(world, folder)
    name = "Scans (lose Dateien)"
    entry = _read_folder(
        world,
        dossier_assignment.Folder(type="Allgemein", folder_name=name, path=folder, identifier=None),
    )
    _volume(world, world.general)
    unit = _read(world, "Allgemein", "Scans")

    assert _sweep(world).units == (name,)

    assert not entry.exists()
    assert unit.is_dir()
    assert _units(world) == ["Scans"]


def _former_volume_without_its_folder(world: World) -> Path:
    """`Scans` in the general volume was read as a volume of its own, then taken out of the
    settings, and its folder is gone; the folder of its loose files in the memory."""
    folder = world.unit("Scans", {"S1.txt": "Scan\n"})
    _volume(world, folder)
    entry = _read_folder(
        world,
        dossier_assignment.Folder(
            type="Allgemein", folder_name="Scans (lose Dateien)", path=folder, identifier=None
        ),
    )
    _volume(world, world.general)
    shutil.move(folder, world.location.file_store.parent / "moved away")
    return entry


def test_loose_files_of_a_volume_no_longer_given_go_with_their_folder(world):
    entry = _former_volume_without_its_folder(world)

    assert _sweep(world).units == ("Scans (lose Dateien)",)

    assert not entry.exists()
    assert _units(world) == []


def test_loose_files_of_a_volume_no_longer_given_stay_while_the_outer_one_is_unreadable(world):
    entry = _former_volume_without_its_folder(world)

    with access.rel_path(world.general):
        assert _sweep(world) == clean_up.Result()

    assert entry.is_dir()
    assert _units(world) == ["Scans (lose Dateien)"]


def test_unit_that_is_a_volume_of_its_own_too_stays(world):
    """`Scans` is a unit of the first volume and is given as a volume itself: its name is that of
    the unit, not a former one of loose files."""
    folder = world.unit("Scans", {"S1.txt": "Scan\n"})
    unit = _read(world, "Allgemein", "Scans")
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes.append({"type": "Allgemein", "path": str(folder)})
    world.location.config_change({"machine": {"volumes": volumes}})

    assert _sweep(world) == clean_up.Result()

    assert unit.is_dir()
    assert _units(world) == ["Scans"]


def _volume_in_volume(world: World, outer: Path, rel_path: str) -> dict[str, Path]:
    """The folder `rel_path` of the volume `outer` is a volume too; both free folders that mean its
    folder `Fest` are read in with the same full texts, by name."""
    folder = outer.joinpath(*rel_path.split("/")) / "Fest"
    for name in ("Privat", "Lohn", "Offen"):
        (folder / name).mkdir(parents=True)
        (folder / name / "a.txt").write_text("a\n", encoding="utf-8")
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes.append({"type": "Allgemein", "path": str(folder.parent), "name": "Q"})
    world.location.config_change({"machine": {"volumes": volumes}})
    prefix = "" if outer == world.general else "P – "
    names = (f"{prefix}{rel_path}/Fest", "Q – Fest")
    return {name: _read_folder(world, _entry(name, folder)) for name in names}


def _entry(name: str, path: Path) -> dossier_assignment.Folder:
    return dossier_assignment.Folder(type="Allgemein", folder_name=name, path=path, identifier=None)


@pytest.mark.parametrize("named", [False, True], ids=["first volume", "volume with a name"])
def test_volume_in_a_volume_each_entry_follows_the_blocks_it_is_read_with(world, named):
    outer = _second_volume(world, "P") if named else world.general
    entries = _volume_in_volume(world, outer, "Archiv")
    folder = outer / "Archiv" / "Fest"
    world.exclude("Allgemein", "Archiv/*/Privat", "Fest/Lohn")

    assert _sweep(world).analyses == 2

    left = {name: _rel_paths(unit) for name, unit in entries.items()}
    assert sorted(left.values()) == [["Lohn/a.txt", "Offen/a.txt"], ["Offen/a.txt", "Privat/a.txt"]]
    for name, rel_paths in left.items():
        listed = case_read.list_files(_entry(name, folder), round_=world.round).files
        assert sorted(file.rel_path for file in listed) == rel_paths
    assert _sweep(world) == clean_up.Result()


@pytest.mark.parametrize(("pattern", "gone"), [("Archiv/Fest", []), ("Fest", ["Q – Fest"])])
def test_volume_in_a_volume_only_a_block_of_the_inner_one_removes_an_entry(world, pattern, gone):
    entries = _volume_in_volume(world, world.general, "Archiv")
    world.exclude("Allgemein", pattern)

    assert list(_sweep(world).units) == gone
    assert [name for name, unit in entries.items() if not unit.exists()] == gone


def test_unit_that_is_a_volume_of_its_own_too_follows_the_blocks_of_the_outer_one(world):
    folder = world.unit("Hallen", {"H.txt": "Halle\n"})
    unit = _read(world, "Allgemein", "Hallen")
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes.append({"type": "Allgemein", "path": str(folder)})
    world.location.config_change({"machine": {"volumes": volumes}})
    loose = _read_folder(world, _entry("Hallen (lose Dateien)", folder))
    for rel_path in ("H.txt", "Privat/a.txt", "Lohn/b.txt"):
        (unit / rel_path).parent.mkdir(exist_ok=True)
        _analysis(unit, rel_path)
    _analysis(loose, "H.txt")
    world.exclude("Allgemein", "Hallen/Privat", "*/Lohn")

    assert _sweep(world).analyses == 2
    assert _rel_paths(unit) == ["H.txt"]

    # Blocked as a whole by the outer volume, the entry stays all the same.
    world.exclude("Allgemein", "Hallen")
    assert _sweep(world) == clean_up.Result()
    assert _units(world) == ["Hallen", "Hallen (lose Dateien)"]
    assert _rel_paths(loose) == ["H.txt"]


def _note(world: World, name: str) -> Path:
    """What a person put into the folder of this free folder."""
    note = dossier_sheets.unit(world.location.memory / "Allgemein", name) / "Notiz.md"
    note.write_text("von Hand\n", encoding="utf-8")
    return note


@pytest.mark.parametrize("label", ["Halle 1/2", "Hallen/Innen"])
def test_whole_nights_with_a_slash_in_the_name_of_the_inner_volume_lose_nothing(world, label):
    """`Hallen` is excluded in the outer volume, as the check recommends."""
    folder = world.unit("Hallen", {"H.txt": "Halle\n"})
    (folder / "Nord" / "Tief").mkdir(parents=True)
    (folder / "Nord" / "Tief" / "t.txt").write_text("t\n", encoding="utf-8")
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes.append({"type": "Allgemein", "path": str(folder), "name": label})
    world.location.config_change({"machine": {"volumes": volumes}})
    names = sorted(["Hallen", f"{label} (lose Dateien)", f"{label} – Nord"])
    assert _night(world) == names
    notes = [_note(world, name) for name in names]
    north = dossier_sheets.unit(world.location.memory / "Allgemein", f"{label} – Nord")
    before = _stock(world)
    world.exclude("Allgemein", "Hallen")

    for _ in range(2):
        assert _night(world) == names
        assert all(note.is_file() for note in notes)
        assert _rel_paths(north) == ["Tief/t.txt"]
        assert _stock(world) == before


def test_whole_nights_follow_the_exclusions_of_a_volume_with_a_slash_in_its_name(world):
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    folder = _second_volume(world, "Halle 1/2") / "Nord"
    for rel_path in ("Offen/o.txt", "Privat/p.txt"):
        (folder / rel_path).parent.mkdir(parents=True)
        (folder / rel_path).write_text("x\n", encoding="utf-8")
    name = "Halle 1/2 – Nord"
    assert _night(world) == [name, "Vorlagen"]
    note = _note(world, name)
    assert _rel_paths(note.parent) == ["Offen/o.txt", "Privat/p.txt"]
    world.exclude("Allgemein", "*/Privat")

    assert _night(world) == [name, "Vorlagen"]

    listed = case_read.list_files(_entry(name, folder), round_=world.round).files
    assert [file.rel_path for file in listed] == ["Offen/o.txt"]
    assert _rel_paths(note.parent) == ["Offen/o.txt"]
    assert note.is_file()


@pytest.mark.parametrize("outer", ["renamed", "no longer given"])
def test_former_name_of_a_folder_that_is_a_case_volume_now_keeps_the_exclusions(world, outer):
    """Such an entry is still read: never by the exclusions of the volume it is."""
    folder = _second_volume(world, "P") / "Hallen"
    for rel_path in ("Offen/o.txt", "Privat/p.txt"):
        (folder / rel_path).parent.mkdir(parents=True)
        (folder / rel_path).write_text("x\n", encoding="utf-8")
    world.exclude("Allgemein", "*/Privat")
    if outer == "renamed":
        _second_volume(world, "Ablage")
    volumes = world.location.config_read()["machine"]["volumes"]
    if outer == "no longer given":
        volumes = [v for v in volumes if v["path"] != str(folder.parent)]
    volumes.append({"type": "Projekt", "path": str(folder), "name": "Q"})
    world.location.config_change({"machine": {"volumes": volumes}})

    listed = case_read.list_files(_entry("P – Hallen", folder), round_=world.round).files

    assert [file.rel_path for file in listed] == ["Offen/o.txt"]


@pytest.mark.parametrize("by_hand", [True, False])
def test_whole_nights_after_a_new_name_of_the_outer_volume_keep_a_note(world, caplog, by_hand):
    """`P – Hallen` then counts as a former name of the loose files of the inner volume."""
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    folder = _second_volume(world, "P") / "Hallen"
    folder.mkdir(parents=True)
    (folder / "H.txt").write_text("Halle\n", encoding="utf-8")
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes.append({"type": "Allgemein", "path": str(folder), "name": "Q"})
    world.location.config_change({"machine": {"volumes": volumes}})
    today = ["Q (lose Dateien)", "Vorlagen"]
    assert _night(world) == ["P – Hallen", *today]
    unit = world.location.memory / "Allgemein" / "P – Hallen"
    note = _note(world, "P – Hallen") if by_hand else None

    _second_volume(world, "Ablage")
    for _ in range(2):
        left = _night(world)

    assert left == ["Ablage – Hallen", *(["P – Hallen"] if by_hand else []), *today]
    assert unit.exists() == by_hand
    assert note is None or note.is_file()
    assert _named_in_warning(caplog, "P – Hallen", "did not write") == by_hand


# === Two sources on one path ====================================================================

both_orders = pytest.mark.parametrize("cases_first", [True, False], ids=["cases first", "last"])


def _shared(world: World, cases_first: bool, *, name: str = "", **more) -> Path:
    """`Projekt` and `Allgemein` read the same volume, in this order of the sources; `more` are the
    fields of `Projekt`, `general` the exclusions of `Allgemein`."""
    path = world.location.file_store / "Ganz"
    general = {"type": "Allgemein", "only_text": True, "exclude": more.pop("general", [])}
    sources = [_source("Projekt", **more), general]
    volumes = [
        {"type": "Projekt", "path": str(path), "name": name},
        {"type": "Allgemein", "path": str(path)},
    ]
    step = 1 if cases_first else -1
    world.location.config_change(
        {"machine": {"volumes": volumes[::step]}, "storage": {"sources": sources[::step]}}
    )
    return path


def _put(folder: Path, *rel_paths: str) -> None:
    for rel_path in rel_paths:
        file = folder / rel_path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"{rel_path}\n", encoding="utf-8")


def _read_files(world: World) -> dict[str, list[str]]:
    """Per folder read in the paths of its files."""
    work_dir = world.location.work_dir
    return {
        entry.header.folder_name: sorted(d.rel_path for d in manifest.read(work_dir, i).files)
        for i, entry in manifest.stock(work_dir).items()
    }


@both_orders
def test_whole_nights_two_sources_on_one_path_follow_their_own_exclusions(world, cases_first):
    path = _shared(world, cases_first)
    _put(path / "1001_Halle", "Brief.txt", "Plan/g.txt", "Privat/p.txt")
    _put(path / "Verwaltung", "V.txt", "Plan/g.txt", "Privat/p.txt")
    _put(path / "Alt", "A.txt")
    assert _night(world) == ["1001_Halle", "Alt", "Verwaltung"]
    halle = world.location.memory / "Projekt" / "1001_Halle"
    memory = world.location.memory / "Allgemein"
    notes = [_note(world, "Verwaltung"), halle / "_Notes.md"]
    notes[1].write_text("von Hand\n", encoding="utf-8")
    _note(world, "Alt")
    assert _rel_paths(halle) == ["Brief.txt", "Plan/g.txt", "Privat/p.txt"]
    assert _rel_paths(memory / "Verwaltung") == ["Plan/g.txt", "Privat/p.txt", "V.txt"]

    _shared(
        world,
        cases_first,
        exclude=["Verwaltung", "*/Privat"],
        general=["1001_Halle", "Alt", "*/Plan"],
    )
    for _ in range(2):
        assert _night(world) == ["Verwaltung"]
        assert _read_files(world) == {
            "1001_Halle": ["Brief.txt", "Plan/g.txt"],
            "Verwaltung": ["Privat/p.txt", "V.txt"],
        }
        assert _rel_paths(halle) == ["Brief.txt", "Plan/g.txt"]
        assert _rel_paths(memory / "Verwaltung") == ["Privat/p.txt", "V.txt"]
        assert all(note.is_file() for note in notes)
        assert not (memory / "Alt").exists()
    assert run.sweep(world.location.config).was_read == ()


@both_orders
def test_free_folder_read_through_both_sources_on_one_path_follows_each(world, cases_first):
    more = {"without_number": "general", "exclude": ["*/Privat"], "general": ["*/Lohn"]}
    path = _shared(world, cases_first, **more)
    _put(path / "Buero", "Lohn/l.txt", "Privat/p.txt")
    names = ["Buero", "Ganz – Buero"]
    assert _night(world) == names
    units = [world.location.memory / "Allgemein" / name for name in names]
    for unit in units:
        for rel_path in ("Lohn/l.txt", "Privat/p.txt"):
            (unit / rel_path).parent.mkdir(exist_ok=True)
            _analysis(unit, rel_path)

    assert _night(world) == names

    assert _read_files(world) == {"Buero": ["Privat/p.txt"], "Ganz – Buero": ["Lohn/l.txt"]}
    assert [_rel_paths(unit) for unit in units] == [["Privat/p.txt"], ["Lohn/l.txt"]]


@both_orders
def test_former_name_on_a_shared_path_follows_the_volume_that_had_a_name(world, cases_first):
    """The first open volume puts no name before its folders: it never read `P – Buero`."""
    more = {"without_number": "general", "exclude": ["*/Privat"]}
    path = _shared(world, cases_first, name="P", **more)
    _put(path / "Buero", "Lohn/l.txt", "Privat/p.txt")
    assert _night(world) == ["Buero", "P – Buero"]
    note = _note(world, "P – Buero")

    _shared(world, cases_first, name="Q", **more, general=["Buero"])
    for _ in range(2):
        assert _night(world) == ["P – Buero", "Q – Buero"]
        assert note.is_file()
    listed = case_read.list_files(_entry("P – Buero", path / "Buero"), round_=world.round).files
    assert [file.rel_path for file in listed] == ["Lohn/l.txt"]


@both_orders
@pytest.mark.parametrize("excluded_by", ["Projekt", "Allgemein"])
def test_loose_files_on_a_shared_path_follow_their_own_source(world, cases_first, excluded_by):
    path = _shared(world, cases_first)
    _put(path, "Lose.txt", "Buero/b.txt")
    name = "Ganz (lose Dateien)"
    assert _night(world) == ["Buero", name]
    note = _note(world, name)

    _shared(world, cases_first, **{"exclude" if excluded_by == "Projekt" else "general": ["**"]})

    kept = excluded_by == "Projekt"
    assert _night(world) == (["Buero", name] if kept else [])
    assert note.is_file() == kept


@both_orders
def test_former_dossier_on_a_shared_path_follows_its_own_source(world, cases_first):
    """`Projekt` is a source for the search only by now, its volume the second one of it."""
    path = _shared(world, cases_first, general=["1001_Halle"])
    _put(path / "1001_Halle", "Brief.txt")
    assert _night(world) == []
    dossier = world.location.memory / "Projekt" / "1001_Halle"
    _analysis(dossier, "Brief.txt")
    note = dossier / "_Notes.md"
    note.write_text("von Hand\n", encoding="utf-8")
    other = world.location.file_store / "Neu"
    other.mkdir()
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes = [{"type": "Projekt", "path": str(other)}, *volumes]
    general = _source("Allgemein", without_number="general", exclude=["1001_Halle"])
    sources = [{"type": "Projekt", "only_text": True}, general]
    world.location.config_change(
        {
            "machine": {"volumes": volumes},
            "storage": {"sources": sources[:: 1 if cases_first else -1]},
        }
    )

    _sweep(world)

    assert _rel_paths(dossier) == ["Brief.txt"]
    assert note.is_file()


# === Units under a former name ===================================================================

FORMER = " – Hallen"  # so on a volume without a folder of its own, before the drive letter counted


def _second_volume(world: World, name: str) -> Path:
    """A second open volume, given under this name from now on."""
    path = world.location.file_store / "Laufwerk"
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes = [v for v in volumes if v["path"] != str(path)]
    volumes.append({"type": "Allgemein", "path": str(path), "name": name})
    world.location.config_change({"machine": {"volumes": volumes}})
    return path


def _former_name(world: World, *, new: bool = True) -> Path:
    """`Hallen` lies on a second open volume called `P` and was read in under the former name, with
    `new` under the one of today too, each with its full text; the folder of the former name in
    the memory."""
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    _read(world, "Allgemein", "Vorlagen")
    folder = _second_volume(world, "P") / "Hallen"
    folder.mkdir(parents=True)
    (folder / "H1.txt").write_text("Halle\n", encoding="utf-8")
    entries = [
        _read_folder(
            world,
            dossier_assignment.Folder(
                type="Allgemein", folder_name=name, path=folder, identifier=None
            ),
        )
        for name in ([FORMER, "P – Hallen"] if new else [FORMER])
    ]
    for entry in entries:
        _analysis(entry, "H1.txt")
    return entries[0]


def _night(world: World) -> list[str]:
    """A whole sweep; the free folders after it."""
    result = run.sweep(world.location.config)
    assert result.outcome is run.Outcome.FINISHED, result.notice
    stock = manifest.stock(world.location.work_dir).values()
    return sorted(e.header.folder_name for e in stock if e.header.type == "Allgemein")


def _next_night(world: World, fake_clock: FakeClock) -> list[str]:
    """The night of the next day; the free folders after it."""
    fake_clock.before_places(timedelta(days=1))
    return _night(world)


def _without_folder(world: World) -> int:
    """How often the newest reconcile reports a free folder without a folder on the server."""
    config = {"machine": {"tesseract": "", "pdftotext": "", "soffice": "", "tar": ""}}
    world.location.config_change({**config, "ai": {"connector": ""}})
    result = reconcile.running(world.location.config, load=module_directory.connector)
    assert result.outcome is reconcile.Outcome.FINISHED, result.notice
    report = max((world.location.memory / "Web" / "Reconcile").glob("Reconcile_*.md"))
    return report.read_text(encoding="utf-8").count("NL-20")


def test_unit_under_a_former_name_goes_once_it_is_read_under_the_one_of_today(world):
    former = _former_name(world)
    assert _without_folder(world)

    assert _sweep(world).units == (FORMER,)

    assert not former.exists()
    assert _units(world) == ["P – Hallen", "Vorlagen"]
    root = world.location.memory / "Allgemein"
    assert (root / "P – Hallen" / dossier_sheets.DOCUMENT_INDEX).is_file()
    assert _sweep(world) == clean_up.Result()
    assert not _without_folder(world)


def test_whole_nights_remove_the_former_name(world):
    """With everything a sweep writes into the folder of a free folder: the web page, the full
    texts and the placeholders of the subfolders."""
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    folder = _second_volume(world, "Alt") / "Hallen"
    _put(folder, "H1.txt", "Alt/H2.txt")
    assert _night(world) == ["Alt – Hallen", "Vorlagen"]
    former = world.location.memory / "Allgemein" / "Alt – Hallen"
    assert (former / dossier_sheets.WEB_PAGE).is_file()
    assert _rel_paths(former) == ["Alt/H2.txt", "H1.txt"]

    _second_volume(world, "P")
    assert _night(world) == ["Alt – Hallen", "P – Hallen", "Vorlagen"]
    assert _night(world) == ["P – Hallen", "Vorlagen"]

    assert not former.exists()
    assert _rel_paths(former.with_name("P – Hallen")) == ["Alt/H2.txt", "H1.txt"]
    assert not _without_folder(world)
    assert _night(world) == ["P – Hallen", "Vorlagen"]


@pytest.mark.parametrize("placeholder", [False, True])
def test_unit_under_a_former_name_stays_until_each_full_text_is_in_the_new_one(world, placeholder):
    former = _former_name(world)
    today = former.with_name("P – Hallen")
    _analysis(former, "H2.txt")
    if placeholder:
        analyses.placeholder_write(
            today,
            title="Dokument",
            source_label="Quelle",
            rel_path="H2.txt",
            kind="txt",
            scanned_at=TIME,
            source_hash="0" * 64,
            reason="timeout",
            sentence="Nicht lesbar.",
        )

    assert _sweep(world) == clean_up.Result()
    assert _rel_paths(former) == ["H1.txt", "H2.txt"]

    _analysis(today, "H2.txt")
    assert _sweep(world).units == (FORMER,)


@pytest.mark.parametrize("name", [FORMER, "P – Hallen"])
def test_unreadable_file_keeps_only_the_unit_under_its_former_name(world, caplog, name):
    """In an old character set, in either folder: the other free folders are still cleaned up."""
    former = _former_name(world)
    by_hand = former.with_name(name) / "Analysis_Gesehen.md"
    by_hand.write_bytes("Prüfung\n".encode("cp1252"))
    world.unit("Rest", {"R.txt": "Rest\n"})
    shutil.move(world.general / "Vorlagen", world.location.file_store / "moved away")

    assert _sweep(world).units == ("Vorlagen",)

    assert by_hand.read_bytes() == "Prüfung\n".encode("cp1252")
    assert (former / "Analysis_H1.txt.md").is_file()
    assert _units(world) == [FORMER, "P – Hallen"]
    assert any(FORMER in r.getMessage() for r in caplog.records if r.levelname == "WARNING")


def test_unit_under_a_former_name_stays_until_the_one_of_today_is_read(world):
    former = _former_name(world, new=False)

    assert _sweep(world) == clean_up.Result()
    assert _rel_paths(former) == ["H1.txt"]


def test_volume_unreachable_removes_no_unit_under_a_former_name(world):
    former = _former_name(world)

    with access.rel_path(world.location.file_store / "Laufwerk"):
        assert _sweep(world) == clean_up.Result()

    assert _rel_paths(former) == ["H1.txt"]
    assert _units(world) == [FORMER, "P – Hallen", "Vorlagen"]


@pytest.mark.parametrize(
    "file", ["Notiz.md", "Analysis_Gesehen.md", "Alt/_Folder.md", "_Parts/x.md"]
)
def test_unit_under_a_former_name_stays_with_what_a_person_wrote(world, file):
    """Its folder on the server is still there: nobody expects the text to go."""
    former = _former_name(world)
    by_hand = former / file
    by_hand.parent.mkdir(exist_ok=True)
    by_hand.write_text("von Hand\n", encoding="utf-8")

    assert _sweep(world) == clean_up.Result()

    assert by_hand.read_text(encoding="utf-8") == "von Hand\n"
    assert _units(world) == [FORMER, "P – Hallen", "Vorlagen"]


def test_unit_under_a_former_name_goes_with_placeholders_and_system_files(world):
    former = _former_name(world)
    dossier_sheets.subfolder_create(former, ["Alt/Neu"], wording.text("human_task.placeholder"))
    (former / "Thumbs.db").write_text("x", encoding="utf-8")

    assert _sweep(world).units == (FORMER,)
    assert not former.exists()


def test_loose_files_stay_next_to_the_unit_of_the_same_folder(world):
    """`Scans` is a unit of the first volume and a volume itself, whose loose files have an entry
    of their own: two entries with one path, both called as today."""
    folder = world.unit("Scans", {"S1.txt": "Scan\n"})
    _read(world, "Allgemein", "Scans")
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes.append({"type": "Allgemein", "path": str(folder)})
    world.location.config_change({"machine": {"volumes": volumes}})
    name = "Scans (lose Dateien)"
    _read_folder(
        world,
        dossier_assignment.Folder(type="Allgemein", folder_name=name, path=folder, identifier=None),
    )

    assert _sweep(world) == clean_up.Result()
    assert _units(world) == ["Scans", name]


# === A dossier behind the entry of a free folder =================================================


def _projects(world: World, *exclude: str, only_text: bool, **more) -> None:
    """The source `Projekt`, with dossiers or for the search only."""
    source = {"type": "Projekt", "only_text": True} if only_text else _source("Projekt")
    source |= {"exclude": list(exclude), **more}
    world.location.config_change({"storage": {"sources": [source, *_sources()[1:]]}})


def _ready_for_nights(world: World, rel_path: str) -> None:
    """The case to be excluded later, one more and a free folder."""
    world.case(rel_path, {"Plan.txt": "Plan\n"})
    world.case("1002_Kita", {"Brief.txt": "Brief\n"})
    world.unit("Rest", {"R.txt": "Rest\n"})


def _by_person(dossier: Path) -> dict[str, bytes]:
    """What must outlast an exclusion, after a note of a person."""
    with (dossier / "_Notes.md").open("a", encoding="utf-8") as notes:
        notes.write("von Hand\n")
    return {name: (dossier / name).read_bytes() for name in ("_Notes.md", "_Parts/key.json")}


def _only_kept(dossier: Path, kept: dict[str, bytes]) -> None:
    """The dossier is there without its machine text."""
    assert {name: (dossier / name).read_bytes() for name in kept} == kept
    assert (dossier / dossier_sheets.PAGE).is_file()
    assert list(dossier.rglob("Analysis_*")) == []
    for sheet in (dossier_sheets.DOCUMENT_INDEX, dossier_sheets.WEB_PAGE, LIST_FILE):
        assert not (dossier / sheet).exists()


def _switched(world: World) -> tuple[Path, dict[str, bytes]]:
    """`1001_Halle Nord` read as a case and then, with its source for the search only, as a free
    folder; its dossier and what is to be kept of it."""
    hall = _hall(world)
    kept = _by_person(hall)
    _projects(world, only_text=True)
    assert _read(world, "Projekt", "1001_Halle Nord") == hall
    for rel_path in ("Plan.txt", "Privat/geheim.txt"):
        _analysis(hall, rel_path)
    (entry,) = manifest.stock(world.location.work_dir).values()
    assert entry.header.dossier is None
    return hall, kept


@pytest.mark.parametrize("text_first", [True, False], ids=["text, cases", "cases, text"])
def test_whole_nights_an_excluded_dossier_keeps_its_notes_after_a_switch(
    world, fake_clock, text_first
):
    _ready_for_nights(world, "1001_Halle Nord")
    for only_text in (text_first, not text_first):
        _projects(world, only_text=only_text)
        _next_night(world, fake_clock)
    hall, kita = (world.location.memory / "Projekt" / n for n in ("1001_Halle Nord", "1002_Kita"))
    assert _rel_paths(hall) == ["Plan.txt"]
    kept = _by_person(hall)

    _projects(world, "1001_Halle Nord", only_text=not text_first)
    for _ in range(2):
        _next_night(world, fake_clock)
        _only_kept(hall, kept)
        assert "1001_Halle Nord" not in _units(world)
    assert _rel_paths(kita) == ["Brief.txt"]
    assert "1002_Kita" in _units(world)


@pytest.mark.parametrize("at_once", [False, True], ids=["later", "at once"])
def test_whole_nights_an_excluded_dossier_with_a_name_to_clean_loses_its_full_texts(
    world, fake_clock, monkeypatch, at_once
):
    """A dossier may end with a dot ("e.V."), other names are cleaned of it. Windows cannot create
    such a folder, so `#` stands for the dot here."""
    clean = rel_path_text.file_name
    monkeypatch.setattr(rel_path_text, "file_name", lambda text: clean(text.replace("#", "_")))
    _ready_for_nights(world, "1001_Halle#")
    _projects(world, only_text=False)
    _next_night(world, fake_clock)
    root = world.location.memory / "Projekt"
    hall = root / "1001_Halle#"
    assert _rel_paths(hall) == ["Plan.txt"]
    kept = _by_person(hall)
    if not at_once:
        _projects(world, only_text=True)
        _next_night(world, fake_clock)
        assert _rel_paths(hall) == ["Plan.txt"]
        assert list(root.glob("1001*")) == [hall]

    _projects(world, "1001_Halle#", only_text=True)
    for _ in range(2):
        _next_night(world, fake_clock)
        _only_kept(hall, kept)
        assert "1001_Halle#" not in _units(world)


@pytest.mark.parametrize("at_once", [False, True], ids=["later", "at once"])
@pytest.mark.parametrize("excluded", ["Archiv", "Archiv/1001_Halle Nord"])
def test_whole_nights_an_excluded_dossier_of_a_collection_folder_is_cleaned_after_a_switch(
    world, fake_clock, excluded, at_once
):
    """For the search only, the collection folder is one free folder; the dossier is next to it."""
    _ready_for_nights(world, "Archiv/1001_Halle Nord")
    _projects(world, only_text=False, collection_folder=[{"pattern": "^Archiv$", "depth": 1}])
    _next_night(world, fake_clock)
    hall = world.location.memory / "Projekt" / "1001_Halle Nord"
    assert _rel_paths(hall) == ["Plan.txt"]
    kept = _by_person(hall)
    if not at_once:
        _projects(world, only_text=True)
        _next_night(world, fake_clock)
        assert _rel_paths(hall) == ["Plan.txt"]

    _projects(world, excluded, only_text=True)
    _next_night(world, fake_clock)

    _only_kept(hall, kept)
    texts = (world.location.memory / "Projekt").rglob("Analysis_*")
    assert [file.name for file in texts] == ["Analysis_Brief.txt.md"]
    assert "Archiv/1001_Halle Nord" not in _units(world)


def test_dossier_of_a_source_for_the_search_only_stays_until_it_is_excluded(world):
    """Also if its folder on the server is gone; only its blocked subfolders are cleaned."""
    hall = _hall(world)
    for rel_path in ("Plan.txt", "Privat/geheim.txt"):
        _analysis(hall, rel_path)
    shutil.move(world.location.volume("Projekt") / hall.name, world.general.parent / "gone")
    _projects(world, "*/Privat", only_text=True)

    assert _sweep(world) == clean_up.Result(analyses=1)

    assert _rel_paths(hall) == ["Plan.txt"]
    assert (hall / dossier_sheets.DOCUMENT_INDEX).is_file()
    assert _units(world) == ["1001_Halle Nord"]


@pytest.mark.parametrize("pattern", ["1001_Halle Nord.", "*/Privat"])
def test_dossier_whose_name_lacks_only_the_dot_keeps_its_full_texts(world, pattern):
    """The entry of the other one is left; Windows drops the dot when it opens a folder."""
    hall = _hall(world)
    (dossier_id,) = _stock(world)
    case = manifest.read(world.location.work_dir, dossier_id)
    header = dataclasses.replace(
        case.header,
        dossier=f"{hall.name}.",
        folder_name=f"{hall.name}.",
        folder_path=case.header.folder_path.with_name(f"{hall.name}."),
    )
    manifest.write(world.location.work_dir, dataclasses.replace(case, header=header))
    texts = _rel_paths(hall)
    assert texts == ["Plan.txt", "Privat/geheim.txt"]
    _projects(world, pattern, only_text=True)

    assert _sweep(world).analyses == 0

    assert _rel_paths(hall) == texts
    assert (hall / dossier_sheets.DOCUMENT_INDEX).is_file()


@pytest.mark.parametrize("key", ["missing", "broken", "locked"])
def test_excluded_dossier_is_recognized_without_a_readable_key(world, key):
    hall, kept = _switched(world)
    file = dossier_key.file(hall)
    if key == "missing":
        shutil.move(file, world.general.parent / "key.json")
        del kept["_Parts/key.json"]
    elif key == "broken":
        file.write_bytes(b"{")
        kept["_Parts/key.json"] = b"{"
    _projects(world, hall.name, only_text=True)

    with access.locked(file) if key == "locked" else contextlib.nullcontext():
        assert _sweep(world).units == (hall.name,)

    _only_kept(hall, kept)
    assert not (hall / "Privat").exists()
    assert _units(world) == []


@pytest.mark.parametrize("folder", ["", "_Parts", "Privat"])
def test_excluded_folder_that_cannot_be_listed_loses_nothing(world, caplog, folder):
    hall, kept = _switched(world)
    page = hall / dossier_sheets.PAGE
    if folder == "_Parts":  # the page alone would already tell
        shutil.move(page, world.general.parent / "page")
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    templates = _read(world, "Allgemein", "Vorlagen")
    before = sorted(hall.rglob("*"))
    source = {"type": "Projekt", "only_text": True, "exclude": [hall.name]}
    sources = [source, *_sources({"Allgemein": ["Vorlagen"]})[1:]]
    world.location.config_change({"storage": {"sources": sources}})

    with access.not_listable(hall / folder):
        assert _sweep(world).units == ("Vorlagen",)
        assert _named_in_warning(caplog, hall.name, "not cleaned up")
    assert sorted(hall.rglob("*")) == before
    assert _units(world) == [hall.name]
    assert not templates.exists()

    if folder == "_Parts":
        shutil.move(world.general.parent / "page", page)
    assert _sweep(world).units == (hall.name,)
    _only_kept(hall, kept)


def test_unreadable_full_text_keeps_the_entry_of_an_excluded_dossier(world, caplog):
    hall, kept = _switched(world)
    _projects(world, hall.name, only_text=True)

    with access.locked(analyses.path(hall, "Plan.txt")):
        assert _sweep(world).units == ()
        assert _named_in_warning(caplog, hall.name, "Analysis_Plan.txt.md")
    assert _rel_paths(hall) == ["Plan.txt"]
    assert _units(world) == [hall.name]

    assert _sweep(world).units == (hall.name,)
    _only_kept(hall, kept)
    assert _units(world) == []


@only_windows
@pytest.mark.parametrize("sheet", [dossier_sheets.DOCUMENT_INDEX, "Analysis_Plan.txt.md"])
def test_write_protected_file_keeps_the_entry_of_an_excluded_dossier(world, sheet):
    hall, kept = _switched(world)
    _projects(world, hall.name, only_text=True)

    with _write_protected(hall / sheet):
        assert _sweep(world).units == ()
        assert _units(world) == [hall.name]

    assert _sweep(world).units == (hall.name,)
    _only_kept(hall, kept)


COLLECTION = [{"pattern": "^Archiv$", "depth": 1}]


def test_whole_nights_an_excluded_dossier_missing_in_the_memory_stops_nothing(
    world, fake_clock, caplog
):
    """The others go, and the blocked subfolder of another source too; its entry goes with a
    warning, because its full texts may lie under another name."""
    names = ["1001_Halle Nord", "1003_Halle Ost", "1004_Halle West"]
    _ready_for_nights(world, f"Archiv/{names[0]}")
    for name in names[1:]:
        world.case(f"Archiv/{name}", {"Plan.txt": f"{name}\n"})
    private = world.general / "Rest" / "Privat"
    private.mkdir()
    (private / "Lohn.txt").write_text("Lohn\n", encoding="utf-8")
    _projects(world, only_text=False, collection_folder=COLLECTION)
    _next_night(world, fake_clock)
    root = world.location.memory / "Projekt"
    rest = world.location.memory / "Allgemein" / "Rest"
    assert _rel_paths(rest) == ["Privat/Lohn.txt", "R.txt"]
    shutil.move(root / names[1], world.location.file_store.parent / "gone")
    source = {"type": "Projekt", "only_text": True, "exclude": ["Archiv"]}
    sources = [source, *_sources({"Allgemein": ["*/Privat"]})[1:]]
    world.location.config_change({"storage": {"sources": sources}})

    _next_night(world, fake_clock)

    assert _rel_paths(rest) == ["R.txt"]
    for name in (names[0], names[2]):
        assert _rel_paths(root / name) == []
        assert (root / name / "_Notes.md").is_file()
    assert [name for name in _units(world) if name.startswith("Archiv")] == []
    assert _named_in_warning(caplog, f"Archiv/{names[1]}", "not in the memory")


def test_whole_nights_a_free_folder_in_the_place_of_an_excluded_dossier_keeps_its_own(
    world, fake_clock
):
    """Both are called alike in the memory. The full texts of the free folder stay; what came from
    the blocked folder goes, also the text of a file of the same name. Index and web page are those
    of the free folder after the same night."""
    _ready_for_nights(world, "Archiv/1001_Halle Nord")
    world.case("Archiv/1001_Halle Nord/Alt", {"Geheim.txt": "Geheim\n"})
    _projects(world, only_text=False, collection_folder=COLLECTION)
    _next_night(world, fake_clock)
    hall = world.location.memory / "Projekt" / "1001_Halle Nord"
    kept = _by_person(hall)
    own = {"Plan.txt": "Neuer Plan\n", "Eigen.txt": "Eigenes\n"}
    world.case("1001_Halle Nord", own)
    _projects(world, only_text=True)
    _next_night(world, fake_clock)
    texts = ["Eigen.txt", "Plan.txt"]
    assert _rel_paths(hall) == texts

    _projects(world, "Archiv", only_text=True)
    for _ in range(2):
        _next_night(world, fake_clock)
        assert _rel_paths(hall) == texts
        for sheet in (dossier_sheets.DOCUMENT_INDEX, dossier_sheets.WEB_PAGE):
            text = (hall / sheet).read_text(encoding="utf-8")
            assert "Eigen.txt" in text
            assert "Geheim" not in text
            assert "Archiv" not in text
        assert {name: (hall / name).read_bytes() for name in kept} == kept
        assert "1001_Halle Nord" in _units(world)
        assert [name for name in _units(world) if name.startswith("Archiv")] == []

    assert "Neuer Plan" in analyses.path(hall, "Plan.txt").read_text(encoding="utf-8")


def test_memory_gone_in_between_keeps_the_entries_of_excluded_folders(world, monkeypatch):
    hall, kept = _switched(world)
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    templates = _read(world, "Allgemein", "Vorlagen")
    source = {"type": "Projekt", "only_text": True, "exclude": [hall.name]}
    sources = [source, *_sources({"Allgemein": ["Vorlagen"]})[1:]]
    world.location.config_change({"storage": {"sources": sources}})
    real = clean_up._units

    def gone(*arguments):
        with access.rel_path(world.location.memory):
            return real(*arguments)

    with monkeypatch.context() as patch:
        patch.setattr(clean_up, "_units", gone)
        assert _sweep(world) == clean_up.Result()
    assert _units(world) == [hall.name, "Vorlagen"]

    assert set(_sweep(world).units) == {hall.name, "Vorlagen"}
    _only_kept(hall, kept)
    assert not templates.exists()


# === Clearing analyses ==========================================================================


def _folder_and_dossier(world: World, rel_path: str = "1001_Halle Nord"):
    dossier = _hall(world)
    return _folder(world, "Projekt", rel_path), dossier


def test_analysis_without_original_is_deleted(world):
    """The original is missing, the analysis goes; the other stays."""
    folder, dossier = _folder_and_dossier(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Privat/geheim.txt")
    (folder.path / "Privat" / "geheim.txt").unlink()

    delete = clean_up.analysis_clean_up(world.round, folder=folder, dossier=dossier)

    assert delete == ("Privat/geheim.txt",)
    assert _rel_paths(dossier) == ["Plan.txt"]


def test_unreadable_analysis_keeps_no_other_from_being_deleted(world, caplog):
    folder, dossier = _folder_and_dossier(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Fort.txt")
    by_hand = _unreadable(dossier)

    gone = clean_up.analysis_clean_up(world.round, folder=folder, dossier=dossier)

    assert gone == ("Fort.txt",)
    assert by_hand.read_bytes() == ANSI
    assert _named_in_warning(caplog, dossier.name, by_hand.name)


def test_analysis_of_archive_content_stays_as_long_as_the_archive_is_there(world):
    world.case("1001_Halle Nord", {"Plan.txt": "Plan\n", "Pakete.zip": "kein echtes Archiv"})
    dossier = _read(world, "Projekt", "1001_Halle Nord")
    folder = _folder(world, "Projekt", "1001_Halle Nord")
    _analysis(dossier, "Pakete.zip › innen.txt")

    assert clean_up.analysis_clean_up(world.round, folder=folder, dossier=dossier) == ()

    (folder.path / "Pakete.zip").unlink()
    assert clean_up.analysis_clean_up(world.round, folder=folder, dossier=dossier) == (
        "Pakete.zip › innen.txt",
    )


def test_source_unreachable_deletes_no_analysis(world):
    """If the folder of the case is not reachable, everything stays."""
    folder, dossier = _folder_and_dossier(world)
    _analysis(dossier, "Plan.txt")
    _analysis(dossier, "Privat/geheim.txt")

    with access.rel_path(folder.path):
        assert clean_up.analysis_clean_up(world.round, folder=folder, dossier=dossier) == ()

    assert _rel_paths(dossier) == ["Plan.txt", "Privat/geheim.txt"]


def test_hand_made_analysis_stays(world):
    folder, dossier = _folder_and_dossier(world)
    (dossier / "Analysis_Gesehen.md").write_text("Meine Analyse\n", encoding="utf-8")

    assert clean_up.analysis_clean_up(world.round, folder=folder, dossier=dossier) == ()

    assert (dossier / "Analysis_Gesehen.md").is_file()
