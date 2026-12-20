"""Tests for `tasks.clean_up`: remove machine text of excluded and vanished cases, in the
sweep.

Every test reads real cases in (`case_read`), then changes the blocklist or the
exclusion list and lets the sweep clean up. The clock is fixed so that the day of the
exclusion is known.
"""

import dataclasses
import itertools
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import access
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb.base import clock
from vbkb.config import settings
from vbkb.storage import (
    analyses,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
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
    round_ = world.round
    (assignment,) = dossier_assignment.assign(
        [_folder(world, kind, rel_path)], round_=round_, book=world.book
    )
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


def _analysis(dossier: Path, rel_path: str) -> None:
    analyses.write(
        dossier,
        title=f"Tiefenscan – {rel_path} ({dossier.name})",
        source_label=f"Quelle: `{rel_path}`",
        full_text_heading="Volltext",
        rel_path=rel_path,
        kind="txt",
        text_source="text",
        truncated=False,
        scanned_at=TIME,
        source_hash="0" * 64,
        full_text="Volltext",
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
    _analysis(hall, "Privat/geheim.txt")

    assert _sweep(world) == clean_up.Result()

    assert len(_stock(world)) == 2
    assert (hall / "Privat").is_dir()
    assert (daycare / dossier_sheets.DOCUMENT_INDEX).is_file()
    assert _rel_paths(hall) == ["Privat/geheim.txt"]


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


def test_vanished_unit_is_removed(world):
    """If the server folder is missing while the volume is reachable, the dossier
    folder goes."""
    folder = world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    unit = _read(world, "Allgemein", "Vorlagen")
    shutil.rmtree(folder)

    assert _sweep(world).units == ("Vorlagen",)

    assert not unit.exists()
    assert _stock(world) == set()


def test_volume_unreachable_removes_no_unit(world):
    """If the volume is missing, the unit stays with its dossier folder."""
    world.unit("Vorlagen", {"Muster.txt": "Muster\n"})
    unit = _read(world, "Allgemein", "Vorlagen")

    with access.rel_path(world.general):
        assert _sweep(world) == clean_up.Result()

    assert unit.is_dir()
    assert len(_stock(world)) == 1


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


# === Clearing analyses (deep scan, command) =====================================================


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
