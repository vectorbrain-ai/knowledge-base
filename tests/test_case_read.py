"""Tests for `tasks.case_read`: read a case up to the dossier, the manifest last.

A run is re-enacted here as in operation: find folders, assign
(`dossier_assignment`), list, then `case_read.read`. Whether a case is due and
"nochmal" is decided by the run; here every case is read, as with `vbkb
run --case`.
"""

import dataclasses
import email.message
import email.policy
import io
import itertools
import json
import logging
import re
import shutil
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import access, places
from tests.environment import locations as test_locations
from tests.environment.locations import time_set
from vbkb import domain
from vbkb.base import checksum, log
from vbkb.config import locations, settings
from vbkb.flows import ai_round
from vbkb.rules import change
from vbkb.storage import (
    ai_cache,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    ledger,
    manifest,
)
from vbkb.tasks import case_read, document_ai, dossier_assignment, parties_occurrences, reader

TIME = datetime(2030, 3, 4, 10, 20, 30)
PATTERN = r"^(?P<number>\d{4,5})[ _](?P<name>.+)$"
RUN = "vorgang-20300304T102030-a1b2c3"
_RUNS = itertools.count(1)
REPORT = "Tagesbericht Wetter sonnig Arbeiten wie geplant erledigt keine besonderen Vorkommnisse"
SIDECAR = case_read.Sidecar(
    file_name="_Logs_and_Images.md",
    title="Protokolle & Bilder",
    name_logs="Protokolle",
    name_images="Bilder",
)


@dataclasses.dataclass
class World:
    test_locations: test_locations.Locations
    book: ledger.Ledger

    @property
    def round(self) -> settings.Settings:
        """The config is read anew as in every round."""
        return settings.for_round(settings.start(self.test_locations.config))

    def dossier_folder(self, kind: str) -> Path:
        return locations.compose(self.round).dossier_folder(kind)

    def dossiers(self, kind: str) -> list[str]:
        folder = self.dossier_folder(kind)
        if not folder.exists():
            return []
        return sorted(p.name for p in folder.iterdir() if p.is_dir())

    def case(self, kind: str, rel_path: str, files: dict, *, time: datetime = TIME) -> Path:
        return self.test_locations.case_create(kind, rel_path, files, time=time)

    def config(self, change_: dict) -> None:
        self.test_locations.config_change(change_)


def _source(kind: str, **more) -> dict:
    return {
        "type": kind,
        "number_pattern": PATTERN,
        "name_underscores": False,
        "collection_folder": [{"pattern": r"^Archiv (?P<year>\d{4})"}],
        **more,
    }


@pytest.fixture
def world(tmp_path):
    config = {
        "storage": {
            "sources": [
                _source("Projekt"),
                _source("Angebot"),
                {"type": "Allgemein", "only_text": True},
            ]
        },
        "machine": {"worker": 2},
    }
    location = test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)
    (location.file_store / "Allgemein").mkdir()
    book = ledger.open_ledger(location.log_folder)
    yield World(test_locations=location, book=book)
    ledger.close(book)


# --- Helpers: a re-enacted run ----------------------------------------------------------------


def _folder(world: World, kind: str, rel_path: str) -> dossier_assignment.Folder:
    root = world.test_locations.file_store / "Allgemein" if kind == "Allgemein" else None
    root = root or world.test_locations.volume(kind)
    path = root.joinpath(*rel_path.split("/"))
    listed = {o.name: o for o in file_store.subfolder(path.parent)}
    return dossier_assignment.Folder(
        type=kind, folder_name=rel_path, path=path, identifier=listed[path.name].identifier
    )


def _assign(world: World, *rel_paths: tuple[str, str]) -> tuple[dossier_assignment.Assignment, ...]:
    folder = [_folder(world, kind, rel_path) for kind, rel_path in rel_paths]
    return dossier_assignment.assign(folder, round_=world.round, book=world.book)


def _read(
    world: World,
    kind: str,
    rel_path: str,
    *,
    features: case_read.Features | None = None,
    run: str | None = None,
) -> case_read.Result:
    (assignment,) = _assign(world, (kind, rel_path))
    return _read_assigned(world, assignment, features=features, run=run)


def _read_assigned(world, assignment, *, features=None, run=None) -> case_read.Result:
    """Every call is a run of its own (the counting rule counts one failure per run)."""
    round_ = world.round
    run = run or f"vorgang-20300304T{next(_RUNS):06d}-a1b2c3"
    items = case_read.list_files(assignment.folder, round_=round_)
    return case_read.read(
        assignment,
        items,
        round_=round_,
        book=world.book,
        run=run,
        features=features or case_read.Features(),
    )


def _dossier(world: World, kind: str, name: str) -> Path:
    return world.dossier_folder(kind) / name


def _index(dossier: Path) -> str:
    return (dossier / dossier_sheets.DOCUMENT_INDEX).read_text(encoding="utf-8")


def _without_state(text: str) -> str:
    return re.sub(r"(?m)^Stand: .*$", "Stand: <Zeit>", text)


def _snapshot(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file() and p.name != dossier_parts.LOCK
    }


def _case_attempts(world: World) -> list[domain.Attempt]:
    return ledger.attempts(world.book, types=[domain.AttemptType.CASE])


def _times(case: Path, times: dict[str, datetime], folder_time: datetime = TIME) -> None:
    for rel_path, time in times.items():
        test_locations.time_set(case / rel_path, time)
    test_locations.time_set(case, folder_time)


def _report(count: int) -> dict[str, str]:
    return {
        f"Berichte/Bericht_{day:02d}.txt": f"{REPORT} Nr. {day}\n" for day in range(1, count + 1)
    }


def _report_times(count: int) -> dict[str, datetime]:
    return {
        f"Berichte/Bericht_{day:02d}.txt": datetime(2030, 3, day, 8, 0, 0)
        for day in range(1, count + 1)
    }


# === A new case ================================================================================


def test_new_case_gets_dossier_key_page_index_and_manifest(world):
    """Dossier with key (dossier ID
    12 hex, number, type, path, folder name, identifier), page of the unfilled
    dossier, notes, document index, inventory; the manifest last."""
    case = world.case(
        "Projekt",
        "1001_Halle Nord",
        {"Angebot.txt": "Angebot Halle Nord\n", "Plaene/Grundriss.txt": "Grundriss EG\n"},
    )
    result = _read(world, "Projekt", "1001_Halle Nord")

    assert result.was_read
    dossier = _dossier(world, "Projekt", "1001_Halle Nord")
    key = dossier_key.read(dossier)
    assert re.fullmatch(r"[0-9a-f]{12}", key.dossier_id)
    assert key.dossier_id == result.assignment.dossier_id
    assert (key.number, key.type, key.folder_name) == (
        "1001",
        "Projekt",
        "1001_Halle Nord",
    )
    assert key.path == case
    assert key.folder_identifier == _folder(world, "Projekt", "1001_Halle Nord").identifier

    state = dossier_parts.state_read(dossier)
    assert state["type"] == "Projekt"
    assert state["num"] == "1001"
    assert state["name"] == "Halle Nord"
    assert state["folder_path"] == str(case)
    assert state["count_documents"] == 2
    assert state["base"] is None
    assert state["still_not_incorporated"] is None

    page = (dossier / dossier_sheets.PAGE).read_text(encoding="utf-8")
    assert "Noch nicht aufbereitet" in page
    assert "count_documents: 2" in page
    notes = (dossier / "_Notes.md").read_text(encoding="utf-8")
    assert notes.startswith("# Notizen – 1001 Halle Nord\n")  # word from the language file (de)
    assert (dossier / "Plaene" / "_Folder.md").is_file()

    index = _index(dossier)
    assert "# Dokumentindex — 1001 — 1001_Halle Nord" in index
    assert "- Angebot.txt — txt · 2030-03-04" in index
    assert "## Plaene\n- Grundriss.txt — txt · 2030-03-04" in index
    inventory = (dossier / dossier_parts.PARTS / "inventory.md").read_text(encoding="utf-8")
    assert "Gesamt: 2 Dateien einzeln · 0 Serien mit 0 Dateien" in inventory

    was_read = manifest.read(world.test_locations.work_dir, key.dossier_id)
    assert was_read == result.manifest
    assert was_read.header.dossier == "1001_Halle Nord"
    assert was_read.header.number == "1001"
    assert was_read.header.folder_path == case
    assert was_read.header.folder_time == TIME
    assert was_read.header.rating == change.rating(world.round.value)
    assert [d.rel_path for d in was_read.files] == ["Angebot.txt", "Plaene/Grundriss.txt"]
    assert [o.rel_path for o in was_read.folder] == ["Plaene"]
    assert was_read.without_result == ()


def test_case_is_recorded_as_an_attempt_in_the_ledger(world):
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    result = _read(world, "Projekt", "1001_Halle", run=RUN)

    (entry,) = _case_attempts(world)
    assert entry.dossier_id == result.assignment.dossier_id
    assert entry.run == RUN
    assert entry.result is domain.Result.OK
    items = case_read.list_files(result.assignment.folder, round_=world.round)
    assert entry.unit == domain.AttemptCase(folder_name="1001_Halle", state=case_read.state(items))


def test_state_depends_on_folder_time_and_file_list(world):
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    (assignment,) = _assign(world, ("Projekt", "1001_Halle"))
    beforehand = case_read.state(case_read.list_files(assignment.folder, round_=world.round))
    assert beforehand == case_read.state(
        case_read.list_files(assignment.folder, round_=world.round)
    )
    assert re.fullmatch(r"[0-9a-f]{64}", beforehand)

    (case / "b.txt").write_text("zwei\n", encoding="utf-8")
    _times(case, {"b.txt": TIME})
    afterwards = case_read.state(case_read.list_files(assignment.folder, round_=world.round))
    assert afterwards != beforehand


def test_quote_and_project_land_in_separate_dossier_folders(world):
    world.case("Projekt", "1001_Halle", {"a.txt": "Projekt\n"})
    world.case("Angebot", "25001_Anfrage", {"b.txt": "Angebot\n"})
    _read(world, "Projekt", "1001_Halle")
    _read(world, "Angebot", "25001_Anfrage")

    assert world.dossiers("Projekt") == ["1001_Halle"]
    assert world.dossiers("Angebot") == ["25001_Anfrage"]
    page = (_dossier(world, "Angebot", "25001_Anfrage") / dossier_sheets.PAGE).read_text("utf-8")
    assert "type: Angebot" in page
    assert "Status: **Angebot**" in page


def test_notes_md_and_thumbs_db_not_in_the_inventory(world):
    """`_Notes.md` on the server like `Thumbs.db`."""
    world.case(
        "Projekt",
        "1001_Halle",
        {"_Notes.md": "Notiz auf dem Server\n", "Thumbs.db": b"\x00", "Brief.txt": "Brief\n"},
    )
    _read(world, "Projekt", "1001_Halle")

    dossier = _dossier(world, "Projekt", "1001_Halle")
    index = _index(dossier)
    assert "Brief.txt" in index
    assert "_Notes" not in index.replace("[[_Project]]", "")
    assert "Thumbs.db" not in index
    inventory = (dossier / dossier_parts.PARTS / "inventory.md").read_text(encoding="utf-8")
    assert "Gesamt: 1 Datei einzeln" in inventory
    assert dossier_parts.state_read(dossier)["count_documents"] == 1


def test_three_folders_with_the_same_number_three_dossiers(world):
    """A second run changes nothing."""
    rel_paths = ["1001_Halle", "1001_Halle Nord", "1001_Lager"]
    for rel_path in rel_paths:
        world.case("Projekt", rel_path, {"a.txt": f"{rel_path}\n"})
    assignments = _assign(world, *[("Projekt", rel_path) for rel_path in rel_paths])
    for assignment in assignments:
        _read_assigned(world, assignment)

    assert world.dossiers("Projekt") == sorted(rel_paths)
    key = [dossier_key.read(_dossier(world, "Projekt", w)) for w in rel_paths]
    assert len({s.dossier_id for s in key}) == 3
    assert {s.number for s in key} == {"1001"}

    beforehand = _snapshot(world.dossier_folder("Projekt"))
    for assignment in _assign(world, *[("Projekt", rel_path) for rel_path in rel_paths]):
        items = case_read.list_files(assignment.folder, round_=world.round)
        assert case_read.due(assignment, items, round_=world.round) is None
    assert _snapshot(world.dossier_folder("Projekt")) == beforehand


def test_old_project_in_the_collection_folder_lies_flat(world):
    """Without `_Project.html`
    (`web_output`)."""
    rel_path = "Archiv 2022 (6212-6271)/6212 Nacharbeiten 2022"
    world.case("Projekt", rel_path, {"1. Unterlagen/Brief.txt": "Brief\n"})
    _read(world, "Projekt", rel_path)

    assert world.dossiers("Projekt") == ["6212 Nacharbeiten 2022"]
    dossier = _dossier(world, "Projekt", "6212 Nacharbeiten 2022")
    assert (dossier / dossier_sheets.PAGE).is_file()
    assert (dossier / "1. Unterlagen" / "_Folder.md").is_file()
    assert dossier_key.read(dossier).folder_name == rel_path
    assert not any("Archiv" in p.name for p in world.test_locations.memory.rglob("*"))


def test_same_name_in_two_collection_folders_bracket(world):
    one, two = "Archiv 2021/6212 Nacharbeiten", "Archiv 2022/6212 Nacharbeiten"
    world.case("Projekt", one, {"a.txt": "eins\n"})
    world.case("Projekt", two, {"b.txt": "zwei\n"})
    for assignment in _assign(world, ("Projekt", one), ("Projekt", two)):
        _read_assigned(world, assignment)

    assert world.dossiers("Projekt") == ["6212 Nacharbeiten", "6212 Nacharbeiten (Archiv 2022)"]
    secondary = dossier_key.read(_dossier(world, "Projekt", "6212 Nacharbeiten (Archiv 2022)"))
    assert secondary.folder_name == two
    assert (
        secondary.path
        == world.test_locations.volume("Projekt") / "Archiv 2022" / "6212 Nacharbeiten"
    )


# === Reading again ==============================================================================


def test_without_manifests_same_dossiers_notes_stay(world):
    """Manifests gone (new computer) → the same
    dossiers with the same ID, notes byte-identical, the next run changes nothing."""
    for rel_path in ("1001_Halle", "1002_Lager"):
        world.case("Projekt", rel_path, {"a.txt": f"{rel_path}\n"})
        _read(world, "Projekt", rel_path)
    note = _dossier(world, "Projekt", "1001_Halle") / "_Notes.md"
    note.write_bytes(b"# Notizen\r\n\r\n## 2030-03-05\r\nAuftraggeber ruft zur\xc3\xbcck.\r\n")
    ids = {
        w: dossier_key.read(_dossier(world, "Projekt", w)).dossier_id
        for w in world.dossiers("Projekt")
    }
    note_beforehand = note.read_bytes()

    shutil.rmtree(world.test_locations.work_dir / manifest.MANIFEST_FOLDER)
    for rel_path in ("1001_Halle", "1002_Lager"):
        _read(world, "Projekt", rel_path)

    assert world.dossiers("Projekt") == ["1001_Halle", "1002_Lager"]
    for rel_path, dossier_id in ids.items():
        assert dossier_key.read(_dossier(world, "Projekt", rel_path)).dossier_id == dossier_id
        assert manifest.read(world.test_locations.work_dir, dossier_id) is not None
    assert note.read_bytes() == note_beforehand

    beforehand = _snapshot(world.dossier_folder("Projekt"))
    for assignment in _assign(world, ("Projekt", "1001_Halle"), ("Projekt", "1002_Lager")):
        items = case_read.list_files(assignment.folder, round_=world.round)
        assert case_read.due(assignment, items, round_=world.round) is None
    assert _snapshot(world.dossier_folder("Projekt")) == beforehand


def test_only_touched_file_leaves_the_dossier_the_same(world):
    """File saved anew, content the same → dossier
    byte-identical except the line "Stand:"."""
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n", "b.txt": "zwei\n"})
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    beforehand = _snapshot(dossier)

    _times(case, {"a.txt": TIME + timedelta(hours=1)})
    (assignment,) = _assign(world, ("Projekt", "1001_Halle"))
    items = case_read.list_files(assignment.folder, round_=world.round)
    assert case_read.due(assignment, items, round_=world.round) is change.Reason.FOLDER_CHANGE
    _read_assigned(world, assignment)

    afterwards = _snapshot(dossier)
    assert set(afterwards) == set(beforehand)
    for rel_path, content in beforehand.items():
        if rel_path == dossier_sheets.DOCUMENT_INDEX:
            assert _without_state(afterwards[rel_path].decode()) == _without_state(content.decode())
        else:
            assert afterwards[rel_path] == content, rel_path


def test_checksum_is_taken_over_with_same_date_and_size(world, monkeypatch):
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n", "b.txt": "zwei\n"})
    _read(world, "Projekt", "1001_Halle")

    place = places.feed(monkeypatch, "vbkb.storage.file_store.checksum_read", error=None)
    _read(world, "Projekt", "1001_Halle")
    assert place.calls == []


def test_new_single_file_is_in_the_document_index(world):
    """Index part: the new file is in the document index, without keywords."""
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    _read(world, "Projekt", "1001_Halle")
    (case / "Neu.txt").write_text("neue Unterlage\n", encoding="utf-8")
    _times(case, {"Neu.txt": datetime(2030, 3, 6, 9, 0, 0)}, folder_time=datetime(2030, 3, 6))
    _read(world, "Projekt", "1001_Halle")

    index = _index(_dossier(world, "Projekt", "1001_Halle"))
    assert "- Neu.txt — txt · 2030-03-06\n" in index
    assert "noch ohne Stichwörter: 2" in index


def test_read_in_keeps_the_keywords_in_the_document_index(world):
    """The read-in writes the document index with the keywords from the
    cache, like the documents run — they do not vanish until the next AI run."""
    world.config({"features": {"deep_scan": {"enabled": True}}})
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    _read(world, "Projekt", "1001_Halle")
    ai_cache.keywords_save(
        world.book,
        checksum=checksum.from_bytes(b"eins\n"),
        keywords=["Lieferung"],
        model="example",
    )
    (case / "Neu.txt").write_text("neue Unterlage\n", encoding="utf-8")
    _times(case, {"Neu.txt": datetime(2030, 3, 6, 9, 0, 0)}, folder_time=datetime(2030, 3, 6))
    _read(world, "Projekt", "1001_Halle")

    index = _index(_dossier(world, "Projekt", "1001_Halle"))
    assert "Lieferung" in index
    assert "mit Stichwörtern: 1" in index
    assert "noch ohne Stichwörter: 1" in index


def _facts_store(world: World, content: bytes, facts: dict) -> None:
    ai_cache.facts_save(
        world.book,
        checksum=checksum.from_bytes(content),
        facts=facts,
        job="example",
        full=False,
        total_look_up=False,
        model="example",
    )


def _index_of_the_documents_run(world: World, dossier_id: str, dossier: Path) -> str:
    """The index as the documents run writes it, with the switches of the AI round, no AI."""
    round_ = world.round
    features = ai_round.features(round_)
    (dossier / dossier_sheets.DOCUMENT_INDEX).write_text("", encoding="utf-8")
    result = document_ai.edit(
        round_,
        world.book,
        None,
        dossier_id=dossier_id,
        category=domain.AiCategory.MAINTENANCE,
        run=RUN,
        names=lambda _: "1001_Halle",
        values=features.value_documents,
        keywords=features.switch.keywords,
        facts=features.switch.facts,
        max_bundle=0,
    )
    assert result.index and result.bundle == 0
    return _index(dossier)


@pytest.mark.parametrize("facts_on", [True, False])
def test_read_in_and_documents_run_write_the_same_index(world, facts_on):
    """Same case, same text from both, also the number without facts; if the project page has no
    section from facts, the facts are switched off and the number is missing in both."""
    config = {"features": {"deep_scan": {"enabled": True}}}
    if not facts_on:
        config["dossier"] = {"page": [{"title": "Text", "source": "fixed", "text": "Hallo"}]}
    world.config(config)
    files = {"a.txt": "eins\n", "b.txt": "zwei\n", "c.txt": "drei\n", "d.txt": "vier\n"}
    world.case("Projekt", "1001_Halle", files)
    _facts_store(world, b"eins\n", {})
    _facts_store(world, b"zwei\n", {"document_type": "", "parties": [], "amounts": []})
    _facts_store(world, b"drei\n", {"document_type": "Vertrag", "parties": []})
    result = _read(world, "Projekt", "1001_Halle")

    dossier = _dossier(world, "Projekt", "1001_Halle")
    index = _index(dossier)
    figure = "von der KI ohne Angaben (z. B. Art, Datum, Beteiligte, Beträge): 2 ·"
    assert (figure in index) == facts_on
    assert ("ohne Angaben" in index) == facts_on
    assert _index_of_the_documents_run(world, result.assignment.dossier_id, dossier) == index


def test_series_growth_changes_only_counter_and_period(world):
    """Index part of the growth of a series."""
    case = world.case("Projekt", "1001_Halle", {**_report(10), "Vertrag.txt": "Vertrag\n"})
    _times(case, _report_times(10))
    result = _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")

    index = _index(dossier)
    assert "- Serie: bericht_#.txt — 10 Dateien · 2030-03-01 – 2030-03-10" in index
    assert "Bericht_05.txt" not in index
    assert dossier_parts.state_read(dossier)["count_documents"] == 11
    (series,) = result.manifest.series_list
    assert (series.rel_path, series.count, series.pattern) == ("Berichte", 10, "bericht_#.txt")
    members = [d for d in result.manifest.files if d.series is not None]
    assert len(members) == 10 and {d.series for d in members} == {"Berichte"}

    (case / "Berichte" / "Bericht_11.txt").write_text(f"{REPORT} Nr. 11\n", encoding="utf-8")
    _times(case, {"Berichte/Bericht_11.txt": datetime(2030, 3, 11, 8, 0, 0)})
    _read(world, "Projekt", "1001_Halle")

    new = _index(dossier)
    assert "- Serie: bericht_#.txt — 11 Dateien · 2030-03-01 – 2030-03-11" in new
    assert _without_state(new).replace(
        "11 Dateien · 2030-03-01 – 2030-03-11", "X"
    ) == _without_state(index).replace("10 Dateien · 2030-03-01 – 2030-03-10", "X")
    assert dossier_parts.state_read(dossier)["count_documents"] == 12


def test_remarks_of_series_and_outlier_in_the_set_language(world):
    """The rule names keys; the manifest carries the text of the set language."""
    empty = {f"Leer/Leer_{day:02d}.txt": "\n" for day in range(1, 11)}
    world.case("Projekt", "1001_Halle", {**_report(10), **empty, "Berichte/Notiz.txt": "Notiz\n"})
    result = _read(world, "Projekt", "1001_Halle")

    remarks = {series.rel_path: series.remark for series in result.manifest.series_list}
    assert remarks == {"Berichte": None, "Leer": "Stichprobe ohne Text"}
    (note,) = [d for d in result.manifest.files if d.rel_path == "Berichte/Notiz.txt"]
    assert note.remark == "einzelne Datei neben einer Serie"


def test_series_in_the_root_folder(world):
    """A series directly in the case stands in the index under "(Stammordner)", in the
    manifest with `.`."""
    files = {f"Bericht_{day:02d}.txt": f"{REPORT} Nr. {day}\n" for day in range(1, 9)}
    world.case("Projekt", "1001_Halle", files)
    result = _read(world, "Projekt", "1001_Halle")

    (series,) = result.manifest.series_list
    assert series.rel_path == case_read.STEM_FOLDER
    assert {d.series for d in result.manifest.files} == {case_read.STEM_FOLDER}
    index = _index(_dossier(world, "Projekt", "1001_Halle"))
    assert "## (Stammordner)\n- Serie: bericht_#.txt — 8 Dateien" in index


# === Dossier and key ===========================================================================


def test_abort_before_the_manifest_no_second_dossier(world, monkeypatch):
    """Abort after the dossier
    is created, before the manifest → next run: the same dossier ID, exactly one
    dossier."""
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    places.feed(monkeypatch, "vbkb.storage.manifest.write")
    with pytest.raises(places.ProcessDies):
        _read(world, "Projekt", "1001_Halle")
    monkeypatch.undo()

    dossier = _dossier(world, "Projekt", "1001_Halle")
    dossier_id = dossier_key.read(dossier).dossier_id
    assert manifest.stock(world.test_locations.work_dir) == {}
    (open_,) = _case_attempts(world)
    assert open_.result is None

    result = _read(world, "Projekt", "1001_Halle")
    assert result.assignment.dossier_id == dossier_id
    assert world.dossiers("Projekt") == ["1001_Halle"]
    assert manifest.read(world.test_locations.work_dir, dossier_id) is not None


def test_manifest_comes_last(world, monkeypatch):
    """If the page fails, there is no manifest: the next run reads the case anew."""
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    places.feed(monkeypatch, "vbkb.tasks.dossier_publish.change", error=RuntimeError("broken"))
    with pytest.raises(RuntimeError):
        _read(world, "Projekt", "1001_Halle")

    assert manifest.stock(world.test_locations.work_dir) == {}
    (entry,) = _case_attempts(world)
    assert entry.result is domain.Result.ERROR
    assert "broken" in entry.reason


def test_unreadable_key_is_rewritten_with_the_same_id(world):
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    result = _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    dossier_key.file(dossier).write_text("{broken", encoding="utf-8")

    (case / "b.txt").write_text("zwei\n", encoding="utf-8")
    _times(case, {"b.txt": TIME})
    _read(world, "Projekt", "1001_Halle")

    assert dossier_key.read(dossier).dossier_id == result.assignment.dossier_id
    assert world.dossiers("Projekt") == ["1001_Halle"]


def test_dossier_renamed_by_hand_bears_the_folder_name_again(world):
    """Run part: no second dossier."""
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    result = _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    (dossier / "_Notes.md").write_text("# Notizen\nwichtig\n", encoding="utf-8")
    dossier.rename(dossier.parent / "Von Hand")

    second = _read(world, "Projekt", "1001_Halle")
    assert world.dossiers("Projekt") == ["1001_Halle"]
    assert second.assignment.dossier_id == result.assignment.dossier_id
    assert (dossier / "_Notes.md").read_text(encoding="utf-8") == "# Notizen\nwichtig\n"


def _due(world: World, kind: str, rel_path: str) -> change.Reason | None:
    (assignment,) = _assign(world, (kind, rel_path))
    round_ = world.round
    items = case_read.list_files(assignment.folder, round_=round_)
    return case_read.due(assignment, items, round_=round_)


def test_folder_moved_to_another_main_folder_is_read_once_more(world):
    """A quote becomes a project: same name, identifier and folder time."""
    source = world.case("Angebot", "1001_Halle", {"a.txt": "eins\n"})
    old = _read(world, "Angebot", "1001_Halle").assignment.dossier_id
    source.rename(world.test_locations.volume("Projekt") / source.name)

    assert _due(world, "Projekt", "1001_Halle") is change.Reason.FOLDER_CHANGE
    _read(world, "Projekt", "1001_Halle")
    assert _due(world, "Projekt", "1001_Halle") is None

    assert manifest.read(world.test_locations.work_dir, old).header.type == "Projekt"
    assert dossier_key.read(_dossier(world, "Projekt", "1001_Halle")).type == "Projekt"
    assert world.dossiers("Angebot") == []


@pytest.mark.parametrize("more", [{}, {"dossier_folder": "Akten"}], ids=["apart", "shared"])
def test_folder_that_was_not_moved_is_not_due(world, more):
    free = {"type": "Allgemein", "only_text": True}
    world.config(
        {"storage": {"sources": [_source("Projekt", **more), _source("Angebot", **more), free]}}
    )
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    world.case("Angebot", "25001_Anfrage", {"b.txt": "zwei\n"})
    folder = world.test_locations.file_store / "Allgemein" / "Vorlagen"
    folder.mkdir()
    (folder / "c.txt").write_text("drei\n", encoding="utf-8")
    cases = [("Projekt", "1001_Halle"), ("Angebot", "25001_Anfrage"), ("Allgemein", "Vorlagen")]
    for kind, rel_path in cases:
        _read(world, kind, rel_path)

    assert [_due(world, kind, rel_path) for kind, rel_path in cases] == [None, None, None]


def test_dossier_removed_by_hand_new_dossier_id(world):
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    old = _read(world, "Projekt", "1001_Halle").assignment.dossier_id
    shutil.rmtree(_dossier(world, "Projekt", "1001_Halle"))

    new = _read(world, "Projekt", "1001_Halle").assignment.dossier_id
    assert new != old
    assert dossier_key.read(_dossier(world, "Projekt", "1001_Halle")).dossier_id == new


def test_dossier_of_another_folder_is_not_touched(world):
    """If the dossier bears the key of another ID: failure at the case, nothing written."""
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    world.case("Projekt", "1002_Lager", {"b.txt": "zwei\n"})
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    beforehand = _snapshot(dossier)
    (foreign,) = _assign(world, ("Projekt", "1002_Lager"))
    foreign = dataclasses.replace(
        foreign,
        dossier=dossier,
        dossier_name=dossier.name,
        new=False,
        marker=dossier_assignment.Marker.FAILED,
    )

    with pytest.raises(domain.UnitError, match="belongs to another folder"):
        _read_assigned(world, foreign)

    assert _snapshot(dossier) == beforehand
    assert manifest.read(world.test_locations.work_dir, foreign.dossier_id) is None
    assert _case_attempts(world)[-1].result is domain.Result.ERROR


def test_skipped_folder_is_not_read(world):
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    (assignment,) = _assign(world, ("Projekt", "1001_Halle"))
    overlooked = dataclasses.replace(
        assignment,
        dossier_id=None,
        dossier=None,
        dossier_name=None,
        marker=dossier_assignment.Marker.OVERLOOKED,
    )
    items = case_read.list_files(assignment.folder, round_=world.round)
    with pytest.raises(ValueError):
        case_read.read(overlooked, items, round_=world.round, book=world.book, run=RUN)
    assert world.dossiers("Projekt") == []


# === Two attempts per case ======================================================================


def test_case_failed_twice_is_not_touched(world, monkeypatch):
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    places.feed(
        monkeypatch, "vbkb.storage.manifest.write", error=RuntimeError("broken"), permanent=True
    )
    for _ in range(2):
        with pytest.raises(RuntimeError):
            _read(world, "Projekt", "1001_Halle")
    monkeypatch.undo()
    dossier = _dossier(world, "Projekt", "1001_Halle")
    beforehand = _snapshot(dossier)

    result = _read(world, "Projekt", "1001_Halle")
    assert not result.was_read
    assert result.abandon is not None and result.abandon.abandon
    assert result.manifest is None
    assert len(_case_attempts(world)) == 2
    assert _snapshot(dossier) == beforehand


# === Files that cannot be read ==================================================================


def test_locked_file_is_missing_singly(world):
    """The locked file is missing in index and inventory, the rest is read; the manifest
    names it under "ohne Ergebnis", and the case is due again only in the sweep."""
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n", "offen.txt": "zwei\n"})
    with access.locked(case / "offen.txt"):
        result = _read(world, "Projekt", "1001_Halle")

    assert [o.rel_path for o in result.manifest.without_result] == ["offen.txt"]
    assert [d.rel_path for d in result.manifest.files] == ["a.txt"]
    dossier = _dossier(world, "Projekt", "1001_Halle")
    index = _index(dossier)
    assert "a.txt" in index and "offen.txt" not in index
    assert dossier_parts.state_read(dossier)["count_documents"] == 1
    (assignment,) = _assign(world, ("Projekt", "1001_Halle"))
    items = case_read.list_files(assignment.folder, round_=world.round)
    reason = case_read.due(assignment, items, round_=world.round)
    assert reason is change.Reason.WITHOUT_RESULT and reason.only_in_sweep

    result = _read(world, "Projekt", "1001_Halle")
    assert result.manifest.without_result == ()
    assert "offen.txt" in _index(dossier)


def _inventory_text(dossier: Path) -> str:
    return (dossier / dossier_parts.PARTS / "inventory.md").read_text(encoding="utf-8")


def test_given_up_file_is_listed_as_unreadable_in_the_inventory(world, monkeypatch):
    """A failure on a file: the page calls it "nicht lesbar" already after the first
    failure (index "ohne Text", inventory, number of documents) and tries it again
    in the next sweep; after the second it is given up."""
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n", "kaputt.txt": "zwei\n"})
    real = reader.read

    def read(path, **arguments):
        if Path(path).name == "kaputt.txt":
            raise domain.UnitError("Datei kaputt")
        return real(path, **arguments)

    monkeypatch.setattr(reader, "read", read)
    dossier = _dossier(world, "Projekt", "1001_Halle")

    first_one = _read(world, "Projekt", "1001_Halle")
    assert [o.rel_path for o in first_one.manifest.without_result] == ["kaputt.txt"]
    (line,) = [d for d in first_one.manifest.files if d.rel_path == "kaputt.txt"]
    assert line.text_source is None and "could not be read" in line.warning
    assert "- kaputt.txt — ohne Text" in _index(dossier)
    assert "### Nicht lesbar (1)\n\n- kaputt.txt — ließ sich nicht lesen" in _inventory_text(
        dossier
    )
    assert dossier_parts.state_read(dossier)["count_documents"] == 2

    _read(world, "Projekt", "1001_Halle")
    third = _read(world, "Projekt", "1001_Halle")
    assert third.manifest.without_result == ()
    (line,) = [d for d in third.manifest.files if d.rel_path == "kaputt.txt"]
    assert line.text_source is None and "given up" in line.warning
    assert "- kaputt.txt — ohne Text" in _index(dossier)
    inventory = _inventory_text(dossier)
    assert "### Nicht lesbar (1)\n\n- kaputt.txt — ließ sich nicht lesen" in inventory
    assert "Sagen Sie Ihrer KI ‚versuch's nochmal bei Projekt 1001‘." in inventory
    assert dossier_parts.state_read(dossier)["count_documents"] == 2


def test_first_timeout_is_missing_only_singly(world, monkeypatch):
    """A first timeout is provisional: the file is missing singly, not under "Nicht lesbar" (only
    after the second time "zweimal zu lange gebraucht")."""
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n", "lang.txt": "zwei\n"})
    real = reader.read

    def read(path, **arguments):
        if Path(path).name == "lang.txt":
            raise domain.Timeout("Frist überschritten")
        return real(path, **arguments)

    monkeypatch.setattr(reader, "read", read)
    dossier = _dossier(world, "Projekt", "1001_Halle")

    first_one = _read(world, "Projekt", "1001_Halle")
    assert [o.rel_path for o in first_one.manifest.without_result] == ["lang.txt"]
    assert [d.rel_path for d in first_one.manifest.files] == ["a.txt"]
    assert "lang.txt" not in _index(dossier)
    assert "Nicht lesbar" not in _inventory_text(dossier)
    assert dossier_parts.state_read(dossier)["count_documents"] == 1


# === Exclusion =================================================================================


def _exclude(world: World, *pattern: str) -> None:
    world.config(
        {
            "storage": {
                "sources": [
                    _source("Projekt", exclude=list(pattern)),
                    _source("Angebot"),
                    {"type": "Allgemein", "only_text": True},
                ]
            }
        }
    )


def test_base_scan_does_not_enter_excluded_folder(world):
    """Excluded folders are not
    even entered when listing; without exclusion everything is listed."""
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n", "Privat/geheim.txt": "x\n"})
    (assignment,) = _assign(world, ("Projekt", "1001_Halle"))

    items = case_read.list_files(assignment.folder, round_=world.round)
    assert [d.rel_path for d in items.files] == ["a.txt", "Privat/geheim.txt"]

    _exclude(world, "*/Privat")
    with access.locked(case / "Privat"):
        items = case_read.list_files(assignment.folder, round_=world.round)
    assert [d.rel_path for d in items.files] == ["a.txt"]
    assert items.folder == ()


def test_excluded_subfolder_not_in_the_index_and_not_in_the_dossier(world):
    _exclude(world, "*\\Privat")
    world.case(
        "Projekt", "1001_Halle", {"Brief.txt": "Brief\n", "Privat/Gehalt Liste.txt": "geheim\n"}
    )
    result = _read(world, "Projekt", "1001_Halle")

    dossier = _dossier(world, "Projekt", "1001_Halle")
    index = _index(dossier)
    assert "Privat" not in index and "Gehalt" not in index
    assert not (dossier / "Privat").exists()
    assert [d.rel_path for d in result.manifest.files] == ["Brief.txt"]
    assert result.manifest.folder == ()


def test_sidecar_does_not_read_excluded_folder(world):
    _exclude(world, "*/Privat")
    world.config({"read": {"image_folder": ["Fotos"]}})
    world.case(
        "Projekt",
        "1001_Halle",
        {"Fotos/Aussen.jpg": b"\xff\xd8", "Privat/Fotos/Feier.jpg": b"\xff\xd8"},
    )
    _read(world, "Projekt", "1001_Halle", features=case_read.Features(sidecar=SIDECAR))

    items = (_dossier(world, "Projekt", "1001_Halle") / SIDECAR.file_name).read_text("utf-8")
    assert "Aussen.jpg" in items
    assert "Feier.jpg" not in items


# === Extras ==================================================================================


def test_list_of_minutes_and_pictures_only_with_feature(world):
    world.config({"read": {"protocol_folder": ["protokoll"], "image_folder": ["Fotos"]}})
    world.case(
        "Projekt",
        "1001_Halle",
        {"Protokolle/P1.txt": "Protokoll\n", "Fotos/Bild.jpg": b"\xff\xd8"},
    )
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    assert not (dossier / SIDECAR.file_name).exists()

    _read(world, "Projekt", "1001_Halle", features=case_read.Features(sidecar=SIDECAR))
    items = (dossier / SIDECAR.file_name).read_text(encoding="utf-8")
    assert "## Protokolle" in items and "P1.txt" in items
    assert "## Bilder" in items and "Bild.jpg" in items


@pytest.mark.parametrize(
    ("language", "heading", "logs", "images"),
    [
        ("de", "# Protokolle & Bilder — 1001 — Halle\n", "## Protokolle", "## Bilder"),
        ("en", "# Logs & images — 1001 — Halle\n", "## Logs", "## Images"),
    ],
)
def test_sidecar_title_from_catalog(world, language, heading, logs, images):
    """Default empty: the headings come from the language file of the configured language."""
    world.config(
        {
            "language": language,
            "read": {"protocol_folder": ["protokoll"], "image_folder": ["Fotos"]},
            "features": {"sidecar": {"enabled": True}},
        }
    )
    world.case(
        "Projekt", "1001_Halle", {"Protokolle/P1.txt": "Protokoll\n", "Fotos/Bild.jpg": b"\xff\xd8"}
    )
    assert case_read.from_round(world.round).sidecar.title == ""
    _read(world, "Projekt", "1001_Halle", features=case_read.from_round(world.round))
    text = (_dossier(world, "Projekt", "1001_Halle") / "_Logs_and_Images.md").read_text("utf-8")
    assert heading in text and logs in text and images in text


def test_list_of_minutes_and_pictures_from_the_config(world):
    """Without features passed in, `features.sidecar` of the config applies;
    the folder line carries the full path on the file store (golden master)."""
    world.config(
        {
            "read": {"protocol_folder": ["protokoll"], "image_folder": ["Fotos"]},
            "features": {
                "sidecar": {"enabled": True, "file_name": "_Liste.md", "title": "Liste"},
            },
        }
    )
    case = world.case("Projekt", "1001_Halle", {"Protokolle/P1.txt": "Protokoll\n"})

    def without_features_read():
        (assignment,) = _assign(world, ("Projekt", "1001_Halle"))
        round_ = world.round
        items = case_read.list_files(assignment.folder, round_=round_)
        run = f"vorgang-20300304T{next(_RUNS):06d}-a1b2c3"
        case_read.read(assignment, items, round_=round_, book=world.book, run=run)

    without_features_read()
    file = _dossier(world, "Projekt", "1001_Halle") / "_Liste.md"
    text = file.read_text("utf-8")
    assert "# Liste — 1001 — Halle\n" in text
    assert f"**{case / 'Protokolle'}** — 1 Datei\nP1.txt\n" in text

    world.config({"features": {"sidecar": {"enabled": False}}})
    file.unlink()
    without_features_read()
    assert not file.exists()


def _parties(world: World) -> parties_occurrences.Values:
    return parties_occurrences.values(
        world.round, enabled=True, context_char=40, postal_code_pattern=r"\d{5}"
    )


def test_occurrences_are_in_the_manifest(world):
    world.case(
        "Projekt",
        "1001_Halle",
        {"Brief.txt": "Muster GmbH\nHauptstraße 1\n12345 Musterstadt\nTel. 0123\n"},
    )
    without = _read(world, "Projekt", "1001_Halle")
    assert without.manifest.occurrences is None

    with_ = _read(
        world,
        "Projekt",
        "1001_Halle",
        features=case_read.Features(parties=_parties(world)),
    )
    (discovery,) = with_.manifest.occurrences.occurrences
    assert discovery.rel_path == "Brief.txt" and "postal_code" in discovery.anchor
    assert (
        manifest.read(world.test_locations.work_dir, with_.assignment.dossier_id) == with_.manifest
    )


def test_occurrences_from_the_config(world):
    """Without features passed in, the read-in looks for the
    occurrences if `features.parties.enabled`; environment and postal code pattern
    come from the config."""
    world.case(
        "Projekt",
        "1001_Halle",
        {"Brief.txt": "Muster GmbH\nHauptstraße 1\n12345 Musterstadt\nTel. 0123\n"},
    )
    assert case_read.from_round(world.round).parties is None
    world.config({"features": {"parties": {"enabled": True, "context_char": 7}}})
    round_ = world.round
    assert case_read.from_round(round_).parties == parties_occurrences.values(
        round_, enabled=True, context_char=7, postal_code_pattern=r"\d{5}"
    )

    (assignment,) = _assign(world, ("Projekt", "1001_Halle"))
    items = case_read.list_files(assignment.folder, round_=round_)
    run = f"vorgang-20300304T{next(_RUNS):06d}-a1b2c3"
    result = case_read.read(assignment, items, round_=round_, book=world.book, run=run)

    (discovery,) = result.manifest.occurrences.occurrences
    assert discovery.rel_path == "Brief.txt" and "postal_code" in discovery.anchor
    assert "Musterstadt" in discovery.text and "Tel. 0123" not in discovery.text


def test_failure_of_the_occurrences_does_not_cost_the_case(world, monkeypatch, caplog):
    """If the search for occurrences fails,
    the case still gets its manifest, warning in the log."""
    world.case("Projekt", "1001_Halle", {"Brief.txt": "12345 Musterstadt\n"})
    places.feed(
        monkeypatch,
        "vbkb.tasks.parties_occurrences.find",
        error=RuntimeError("Suche kaputt"),
    )
    with caplog.at_level(logging.WARNING):
        result = _read(
            world,
            "Projekt",
            "1001_Halle",
            features=case_read.Features(parties=_parties(world)),
        )

    assert result.was_read
    assert result.manifest.occurrences is None
    assert manifest.read(world.test_locations.work_dir, result.assignment.dossier_id) is not None
    assert "Suche kaputt" in caplog.text
    assert _case_attempts(world)[-1].result is domain.Result.OK


def test_failure_in_the_document_index_topples_nothing(world, monkeypatch, caplog):
    """If the index fails (unusable entry), the case still gets its
    completion; only a warning."""
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    places.feed(
        monkeypatch,
        "vbkb.render.document_index.create",
        error=ValueError("unbrauchbarer Eintrag"),
    )
    with caplog.at_level(logging.WARNING):
        result = _read(world, "Projekt", "1001_Halle")

    assert result.was_read
    assert manifest.read(world.test_locations.work_dir, result.assignment.dossier_id) is not None
    dossier = _dossier(world, "Projekt", "1001_Halle")
    assert not (dossier / dossier_sheets.DOCUMENT_INDEX).exists()
    assert (dossier / dossier_sheets.PAGE).is_file()
    assert "unbrauchbarer Eintrag" in caplog.text


def test_document_index_wrapper_swallows_write_error(world, monkeypatch, caplog):
    """If writing the index throws, it
    goes on with a warning."""
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    places.feed(monkeypatch, "vbkb.storage.dossier_sheets.write", error=places.disk_full())
    with caplog.at_level(logging.WARNING):
        result = _read(world, "Projekt", "1001_Halle")

    assert result.was_read
    # Log fixed in English, the display of the heartbeat in the catalog.
    assert "document index of 1001_Halle skipped (" in caplog.text
    assert "Dokumentindex von 1001_Halle" in [w for w, _ in log.failure_by_products()]
    assert manifest.read(world.test_locations.work_dir, result.assignment.dossier_id) is not None


# === Archives and duplicates ===================================================================


def _zip(content: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in content.items():
            archive.writestr(zipfile.ZipInfo(name, date_time=(2030, 3, 1, 12, 0, 0)), data)
    return buffer.getvalue()


def test_archive_content_and_duplicates_are_in_the_manifest(world):
    world.config({"features": {"archives": {"enabled": True}}})
    world.case(
        "Projekt",
        "1001_Halle",
        {
            "Brief.txt": "Brief an alle\n",
            "Kopie/Brief.txt": "Brief an alle\n",
            "Paket.zip": _zip({"Unterlagen/Brief.txt": b"Brief an alle\n", "Neu.txt": b"neu\n"}),
        },
    )
    result = _read(world, "Projekt", "1001_Halle")

    members = [d for d in result.manifest.files if d.archive == "Paket.zip"]
    assert [d.rel_path for d in members] == [
        "Paket.zip › Neu.txt",
        "Paket.zip › Unterlagen/Brief.txt",
    ]
    assert members[0].name == "Neu.txt"
    assert members[0].date == datetime(2030, 3, 1, 12, 0, 0)
    (duplicate,) = result.manifest.duplicates
    assert set(duplicate.rel_paths) == {
        "Brief.txt",
        "Kopie/Brief.txt",
        "Paket.zip › Unterlagen/Brief.txt",
    }
    dossier = _dossier(world, "Projekt", "1001_Halle")
    index = _index(dossier)
    # The content directly in the archive is at the archive's folder only by name (golden master).
    assert "- Neu.txt — txt" in index
    assert "Paket.zip › Unterlagen" not in index
    # Three loose files and the archive content that is in the index (golden master).
    assert dossier_parts.state_read(dossier)["count_documents"] == 4


def test_unreadable_file_stays_without_text_when_its_content_is_read_in_the_archive(
    world, monkeypatch
):
    """The loose file fails (say a path the tool does not open), the same content in
    the archive is read: the index still calls the loose file "ohne Text"."""
    world.config({"features": {"archives": {"enabled": True}}})
    case = world.case(
        "Projekt",
        "1001_Halle",
        {"Bericht.txt": "Bericht\n", "Paket.zip": _zip({"Bericht.txt": b"Bericht\n"})},
    )
    real = reader.read
    loose = (case / "Bericht.txt").resolve()

    def read(path, **arguments):
        if Path(path).resolve() == loose:
            raise domain.UnitError("Weg nicht zu öffnen")
        return real(path, **arguments)

    monkeypatch.setattr(reader, "read", read)
    _read(world, "Projekt", "1001_Halle")

    index = _index(_dossier(world, "Projekt", "1001_Halle"))
    assert "- Bericht.txt — ohne Text" in index
    assert "ohne Text: 2" in index  # the loose file and the archive itself


def test_archive_is_read_only_once(world, monkeypatch):
    """A second run does not open an unchanged archive
    again; the result is the same."""
    world.config({"features": {"archives": {"enabled": True}}})
    world.case("Projekt", "1001_Halle", {"Paket.zip": _zip({"a.txt": b"eins\n"})})
    first_one = _read(world, "Projekt", "1001_Halle")

    place = places.feed(monkeypatch, "vbkb.tasks.archives.content", error=None)
    second = _read(world, "Projekt", "1001_Halle")
    assert place.calls == []
    assert second.manifest.files == first_one.manifest.files


def test_broken_archive_is_in_the_warnings(world):
    world.config({"features": {"archives": {"enabled": True}}})
    world.case("Projekt", "1001_Halle", {"Kaputt.zip": b"kein Archiv"})
    result = _read(world, "Projekt", "1001_Halle")

    (line,) = result.manifest.files
    assert line.rel_path == "Kaputt.zip"
    assert line.warning.startswith("Gepackte Datei nicht lesbar")
    assert result.manifest.without_result == ()


def test_archive_with_feature_off(world):
    world.config({"features": {"archives": {"enabled": False}}})
    world.case("Projekt", "1001_Halle", {"Paket.zip": _zip({"a.txt": b"eins\n"})})
    result = _read(world, "Projekt", "1001_Halle")
    (line,) = result.manifest.files
    assert line.warning == "feature archive off — content not read"


def _post(
    attachments: dict[str, bytes],
    *,
    logo: bool = False,
    inside: dict[str, bytes] | None = None,
) -> bytes:
    """A mail with text attachments; `logo` sets a signature image with Content-ID that the HTML
    text uses; `innen` attaches a forwarded mail with attachments of its own."""
    message = email.message.EmailMessage(policy=email.policy.default)
    message["Subject"] = "Unterlagen"
    message["From"] = "erika@example.org"
    message["Date"] = "Mon, 13 May 2024 10:15:00 +0200"
    message.set_content("Guten Tag,\nanbei die Unterlagen.\n")
    if logo:
        message.add_alternative('<p>Guten Tag</p><img src="cid:logo@example.org">', subtype="html")
        message.add_attachment(
            b"\x89PNG Logo",
            maintype="image",
            subtype="png",
            filename="logo.png",
            cid="<logo@example.org>",
        )
    for name, data in attachments.items():
        message.add_attachment(data, maintype="text", subtype="plain", filename=name)
    if inside is not None:
        forwarding = email.message.EmailMessage(policy=email.policy.default)
        forwarding["Subject"] = "Weitergeleitet"
        forwarding.set_content("Innen.\n")
        for name, data in inside.items():
            forwarding.add_attachment(data, maintype="text", subtype="plain", filename=name)
        message.add_attachment(forwarding)
    return message.as_bytes()


def test_mail_attachments_are_in_manifest_and_index(world):
    """The attachments of a mail are members as with an archive; a signature logo is not one, the
    attachments of a forwarded mail stand under their name."""
    world.case(
        "Projekt",
        "1001_Halle",
        {
            "Post/Unterlagen.eml": _post(
                {"Eins.txt": b"Inhalt eins\n", "Zwei.txt": b"Inhalt zwei\n"},
                logo=True,
                inside={"Liste.txt": b"Liste innen\n"},
            )
        },
    )
    result = _read(world, "Projekt", "1001_Halle")

    members = [d for d in result.manifest.files if d.archive == "Post/Unterlagen.eml"]
    assert [d.rel_path for d in members] == [
        "Post/Unterlagen.eml › Eins.txt",
        "Post/Unterlagen.eml › Zwei.txt",
        "Post/Unterlagen.eml › Weitergeleitet/Liste.txt",
    ]
    assert members[0].name == "Eins.txt"
    (mail,) = [d for d in result.manifest.files if d.rel_path == "Post/Unterlagen.eml"]
    assert [a.name for a in mail.attachments] == ["logo.png", "Eins.txt", "Zwei.txt", "Anhang"]
    dossier = _dossier(world, "Projekt", "1001_Halle")
    index = _index(dossier)
    assert "- Eins.txt — txt" in index and "- Zwei.txt — txt" in index
    assert "logo.png" not in index.replace("Unterlagen.eml", "")
    assert "Liste.txt" in index
    assert dossier_parts.state_read(dossier)["count_documents"] == 4


def test_loose_attachment_is_in_the_index_only_once(world, monkeypatch):
    world.case(
        "Projekt",
        "1001_Halle",
        {
            "Post/Unterlagen.eml": _post({"Eins.txt": b"Inhalt eins\n"}),
            "Ablage/Eins.txt": "Inhalt eins\n",
        },
    )
    real = reader.read
    was_read: list[str] = []

    def read(path, **arguments):
        was_read.append(Path(path).name)
        return real(path, **arguments)

    monkeypatch.setattr(reader, "read", read)
    result = _read(world, "Projekt", "1001_Halle")

    assert sorted(was_read) == ["Eins.txt", "Unterlagen.eml"]
    assert "Post/Unterlagen.eml › Eins.txt" in {d.rel_path for d in result.manifest.files}
    dossier = _dossier(world, "Projekt", "1001_Halle")
    assert _index(dossier).count("Eins.txt") == 1
    assert dossier_parts.state_read(dossier)["count_documents"] == 2


def test_mail_with_feature_off_without_members(world):
    world.config({"features": {"archives": {"enabled": False}}})
    world.case("Projekt", "1001_Halle", {"Unterlagen.eml": _post({"Eins.txt": b"eins\n"})})
    result = _read(world, "Projekt", "1001_Halle")
    (line,) = result.manifest.files
    assert line.rel_path == "Unterlagen.eml" and line.archive is None
    assert [a.name for a in line.attachments] == ["Eins.txt"]


# === Units ====================================================================================


def test_unit_gets_only_the_document_index(world):
    folder = world.test_locations.file_store / "Allgemein" / "Vorlagen"
    (folder / "Briefe").mkdir(parents=True)
    (folder / "Briefe" / "Kopf.txt").write_text("Briefkopf\n", encoding="utf-8")
    result = _read(world, "Allgemein", "Vorlagen")

    unit = world.test_locations.memory / "Allgemein" / "Vorlagen"
    assert result.was_read
    assert sorted(p.name for p in unit.iterdir()) == [dossier_sheets.DOCUMENT_INDEX]
    index = _index(unit)
    assert "[[_Project]]" not in index
    assert "- Kopf.txt — txt" in index
    assert result.manifest.header.dossier is None
    assert result.manifest.header.number is None
    (entry,) = _case_attempts(world)
    assert entry.unit.folder_name == "Vorlagen"


def _loose(world: World) -> dossier_assignment.Folder:
    """The entry of the loose files of the volume `Allgemein`, as the run hands it over."""
    volume = world.test_locations.file_store / "Allgemein"
    projects, quotes = (world.test_locations.volume(kind) for kind in ("Projekt", "Angebot"))
    world.config(
        {
            "machine": {
                "volumes": [
                    {"type": "Projekt", "path": str(projects)},
                    {"type": "Angebot", "path": str(quotes)},
                    {"type": "Allgemein", "path": str(volume)},
                ]
            }
        }
    )
    return dossier_assignment.Folder(
        type="Allgemein",
        folder_name="Allgemein (lose Dateien)",
        path=volume,
        identifier=file_store.folder(volume).identifier,
    )


def test_loose_files_list_only_what_lies_directly_in_the_volume(world):
    folder = _loose(world)
    (folder.path / "Rechnungen").mkdir()
    (folder.path / "Rechnungen" / "R1.txt").write_text("Rechnung\n", encoding="utf-8")
    for name in ("Notiz.txt", "Preis.txt", "Thumbs.db", "desktop.ini", ".DS_Store", "~$B.docx"):
        (folder.path / name).write_text(f"{name}\n", encoding="utf-8")
    time_set(folder.path, TIME)

    items = case_read.list_files(folder, round_=world.round)

    assert [d.rel_path for d in items.files] == ["Notiz.txt", "Preis.txt"]
    assert items.folder == () and items.folder_time == TIME


def test_system_files_still_count_in_a_case_and_a_free_folder(world):
    """Otherwise every case that holds one would be read anew."""
    _loose(world)
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n", "desktop.ini": "x"})
    templates = world.test_locations.file_store / "Allgemein" / "Vorlagen"
    templates.mkdir()
    (templates / "desktop.ini").write_text("x", encoding="utf-8")
    for kind, name in (("Projekt", "1001_Halle"), ("Allgemein", "Vorlagen")):
        items = case_read.list_files(_folder(world, kind, name), round_=world.round)
        assert "desktop.ini" in [d.name for d in items.files]


def test_index_of_loose_files_is_headed_with_the_name_of_the_entry(world):
    folder = _loose(world)
    (folder.path / "Notiz.txt").write_text("Notiz\n", encoding="utf-8")
    (assignment,) = dossier_assignment.assign([folder], round_=world.round, book=world.book)

    result = _read_assigned(world, assignment)

    unit = world.test_locations.memory / "Allgemein" / "Allgemein (lose Dateien)"
    assert "# Dokumentindex — Allgemein (lose Dateien)\n" in _index(unit)
    assert result.manifest.header.folder_path == folder.path
    assert result.manifest.header.folder_name == "Allgemein (lose Dateien)"


@pytest.mark.parametrize("cases_first", [True, False])
def test_two_sources_on_one_path_list_by_their_own_exclusions(world, cases_first):
    """The path alone does not tell whose blocks hold, in no order of the sources."""
    root = world.test_locations.volume("Projekt")
    general = {"type": "Allgemein", "only_text": True, "exclude": ["1001_Halle", "*/Plan"]}
    sources = [_source("Projekt", exclude=["Verwaltung", "*/Privat"]), general]
    world.config(
        {
            "machine": {"volumes": [{"type": s["type"], "path": str(root)} for s in sources]},
            "storage": {"sources": sources if cases_first else sources[::-1]},
        }
    )
    for name in ("1001_Halle", "Verwaltung"):
        world.case("Projekt", name, {"a.txt": "a\n", "Plan/g.txt": "g\n", "Privat/p.txt": "p\n"})

    listed = {}
    for kind, name in (("Projekt", "1001_Halle"), ("Allgemein", "Verwaltung")):
        folder = dataclasses.replace(_folder(world, "Projekt", name), type=kind)
        items = case_read.list_files(folder, round_=world.round)
        listed[name] = sorted(file.rel_path for file in items.files)

    assert listed == {
        "1001_Halle": ["Plan/g.txt", "a.txt"],
        "Verwaltung": ["Privat/p.txt", "a.txt"],
    }


# === Due ======================================================================================


def test_due_without_manifest_and_with_another_rating(world):
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    (assignment,) = _assign(world, ("Projekt", "1001_Halle"))
    items = case_read.list_files(assignment.folder, round_=world.round)
    assert case_read.due(assignment, items, round_=world.round) is change.Reason.MANIFEST_MISSING

    _read_assigned(world, assignment)
    assert case_read.due(assignment, items, round_=world.round) is None
    world.config({"read": {"core_documents": ["Vertrag"]}})
    assert case_read.due(assignment, items, round_=world.round) is change.Reason.RATING_DEVIATES


def test_due_once_after_a_rename_that_only_a_later_run_managed(world, monkeypatch):
    """The manifest names the dossier as it was called when it was read."""
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    _read(world, "Projekt", "1001_Halle")
    case.rename(case.parent / "1001_Lager")

    def locked(_now, _new):
        raise PermissionError(13, "locked")

    def assign():
        (assignment,) = _assign(world, ("Projekt", "1001_Lager"))
        return assignment, case_read.list_files(assignment.folder, round_=world.round)

    with monkeypatch.context() as patch:
        patch.setattr(dossier_sheets, "rename", locked)
        _read(world, "Projekt", "1001_Lager")
        for _ in range(2):
            assignment, items = assign()
            assert assignment.dossier_name == "1001_Halle"
            assert case_read.due(assignment, items, round_=world.round) is None

    assignment, items = assign()
    assert assignment.dossier_name == "1001_Lager"
    assert case_read.due(assignment, items, round_=world.round) is change.Reason.FOLDER_CHANGE
    _read_assigned(world, assignment)
    assignment, items = assign()
    assert case_read.due(assignment, items, round_=world.round) is None


def test_removed_header_field_leaves_the_page_of_a_case_at_rest(world):
    """The reading alone rebuilds the page from the parts; the value stays in its file."""
    field = {"name": "customer", "type": "text"}
    world.config({"dossier": {"header_fields": [field]}})
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    (assignment,) = _assign(world, ("Projekt", "1001_Halle"))
    items = case_read.list_files(assignment.folder, round_=world.round)
    _read_assigned(world, assignment)
    dossier = _dossier(world, "Projekt", "1001_Halle")
    header = {dossier_parts.HEADER: {"customer": "Erika Muster"}}
    dossier_parts.change(dossier, lambda _: dossier_parts.Change(state={"base": []}, parts=header))
    _read_assigned(world, assignment)
    page = dossier / dossier_sheets.PAGE
    assert "Erika Muster" in page.read_text(encoding="utf-8")
    assert case_read.due(assignment, items, round_=world.round) is None

    world.config({"dossier": {"header_fields": []}})
    assert case_read.due(assignment, items, round_=world.round) is change.Reason.RATING_DEVIATES
    _read_assigned(world, assignment)
    text = page.read_text(encoding="utf-8")
    assert "Erika Muster" not in text and "customer" not in text
    kept = dossier_parts.read(dossier, [dossier_parts.HEADER]).parts[dossier_parts.HEADER]
    assert kept == {"customer": "Erika Muster"}
    assert case_read.due(assignment, items, round_=world.round) is None


# === Not yet worked in =========================================================================


def test_not_yet_worked_in_only_for_a_filled_dossier(world):
    world.config({"read": {"core_documents": ["Vertrag"]}})
    case = world.case("Projekt", "1001_Halle", {"Vertrag.txt": "Vertrag über die Halle\n"})
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    assert dossier_parts.state_read(dossier)["still_not_incorporated"] is None

    dossier_parts.change(dossier, lambda _: dossier_parts.Change(state={"base": []}))
    (case / "Vertrag Nachtrag.txt").write_text("Nachtrag zum Vertrag\n", encoding="utf-8")
    _times(case, {"Vertrag Nachtrag.txt": datetime(2030, 3, 7, 9, 0, 0)})
    _read(world, "Projekt", "1001_Halle")

    state = dossier_parts.state_read(dossier)
    assert state["still_not_incorporated"] == "2030-03-07"
    assert (
        json.loads((dossier / dossier_parts.PARTS / dossier_parts.STATE).read_text("utf-8"))["base"]
        == []
    )


def test_core_document_only_in_the_archive_counts_for_not_yet_worked_in(world):
    """A core document that lies only in an archive counts like a loose
    one — open as long as it is not in the basis, afterwards no longer."""
    world.config(
        {"features": {"archives": {"enabled": True}}, "read": {"core_documents": ["Vertrag"]}}
    )
    world.case("Projekt", "1001_Halle", {"Paket.zip": _zip({"Vertrag.txt": b"Vertrag\n"})})
    result = _read(world, "Projekt", "1001_Halle")
    [core] = [d for d in result.manifest.files if d.archive == "Paket.zip"]
    dossier = _dossier(world, "Projekt", "1001_Halle")

    dossier_parts.change(dossier, lambda _: dossier_parts.Change(state={"base": []}))
    _read(world, "Projekt", "1001_Halle")
    assert dossier_parts.state_read(dossier)["still_not_incorporated"] == "2030-03-01"

    base = {"base": [core.checksum]}
    dossier_parts.change(dossier, lambda _: dossier_parts.Change(state=base))
    _read(world, "Projekt", "1001_Halle")
    assert dossier_parts.state_read(dossier)["still_not_incorporated"] is None
