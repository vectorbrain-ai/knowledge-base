"""Tests for `tasks.case_read`: read a case up to the dossier, the manifest last.

A run is re-enacted here as in operation: find folders, assign
(`dossier_assignment`), list, then `case_read.read`. Whether a case is due and
"nochmal" is decided by the run; here every case is read, as with `vbkb
run --case`.
"""

import contextlib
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
from vbkb.base import checksum, files, log, rel_path_text
from vbkb.config import locations, settings
from vbkb.flows import ai_round
from vbkb.rules import change, document_rule
from vbkb.storage import (
    ai_cache,
    analyses,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    ledger,
    manifest,
    text_cache,
)
from vbkb.tasks import (
    case_read,
    document_ai,
    dossier_assignment,
    parties_occurrences,
    read_pipeline,
    reader,
)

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
        facts=features.switch.facts,
        max_bundle=0,
    )
    assert result.bundle == 0
    return _index(dossier)


@pytest.mark.parametrize("facts_on", [True, False])
def test_read_in_and_documents_run_write_the_same_index(world, facts_on):
    """Same case, same text from both, also the number without facts; if the project page has no
    section from facts, the facts are switched off and the number is missing in both."""
    config = {}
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


def test_both_write_a_series_in_the_root_folder_and_its_remark_the_same(world):
    files = {f"Leer_{day:02d}.txt": "\n" for day in range(1, 11)}
    world.case("Projekt", "1001_Halle", files)
    result = _read(world, "Projekt", "1001_Halle")

    dossier = _dossier(world, "Projekt", "1001_Halle")
    index = _index(dossier)
    assert "## (Stammordner)\n- Serie: leer_#.txt — 10 Dateien" in index
    assert " · Stichprobe ohne Text\n" in index
    assert _index_of_the_documents_run(world, result.assignment.dossier_id, dossier) == index


def test_both_count_a_locked_loose_file_the_same(world, monkeypatch):
    """The loose file gives no result this time and its content also lies in the archive: that copy
    does not take its place, neither in the state nor in the index of either writer, nor on the
    web page."""
    world.config({"features": {"archives": {"enabled": True}}})
    case = world.case(
        "Projekt",
        "1001_Halle",
        {"Bericht.txt": "Bericht\n", "Paket.zip": _zip({"Bericht.txt": b"Bericht\n"})},
    )
    # Otherwise the documents run would note the archive without text under the name of its AI
    _facts_store(world, (case / "Paket.zip").read_bytes(), {})
    real = reader.read
    loose = (case / "Bericht.txt").resolve()

    def read(path, **arguments):
        if Path(path).resolve() == loose:
            raise domain.Environment("locked")
        return real(path, **arguments)

    monkeypatch.setattr(reader, "read", read)
    result = _read(world, "Projekt", "1001_Halle")

    assert [o.rel_path for o in result.manifest.without_result] == ["Bericht.txt"]
    assert "Paket.zip › Bericht.txt" in {d.rel_path for d in result.manifest.files}
    dossier = _dossier(world, "Projekt", "1001_Halle")
    index = _index(dossier)
    assert "Dateien: 1 ·" in index
    assert dossier_parts.state_read(dossier)["count_documents"] == 1
    assert _index_of_the_documents_run(world, result.assignment.dossier_id, dossier) == index
    assert "Dateien (1)" in (dossier / dossier_sheets.WEB_PAGE).read_text(encoding="utf-8")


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
    assert series.rel_path == manifest.STEM_FOLDER
    assert {d.series for d in result.manifest.files} == {manifest.STEM_FOLDER}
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

    assert [(o.rel_path, o.checksum) for o in result.manifest.without_result] == [
        ("offen.txt", None)
    ]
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
    assert [(o.rel_path, o.checksum) for o in first_one.manifest.without_result] == [
        ("lang.txt", checksum.from_bytes(b"zwei\n"))
    ]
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


def test_occurrences_only_from_the_beginning(world):
    """The whole text is read, but the parties get the occurrences of its beginning only."""
    letter = "Muster GmbH\nHauptstraße 1\n{} Musterstadt\n"
    text = letter.format("12345") + "x\n" * document_rule.BEGINNING_CHAR + letter.format("54321")
    world.case("Projekt", "1001_Halle", {"Brief.txt": text})
    result = _read(
        world, "Projekt", "1001_Halle", features=case_read.Features(parties=_parties(world))
    )
    (discovery,) = result.manifest.occurrences.occurrences
    assert "12345" in discovery.text
    total = result.manifest.files[0].checksum
    assert text_cache.read(world.test_locations.work_dir, total).text == text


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


def test_with_text_says_whether_more_than_blanks_was_read(world):
    world.config({"features": {"archives": {"enabled": True}}})
    world.case(
        "Projekt",
        "1001_Halle",
        {
            "voll.txt": "Text",
            "leer.txt": " \n\t",
            "bild.jpg": b"JPG",
            "Paket.zip": _zip({"innen.txt": b"Innen"}),
        },
    )
    result = _read(world, "Projekt", "1001_Halle")
    assert {d.rel_path: d.with_text for d in result.manifest.files} == {
        "voll.txt": True,
        "leer.txt": False,
        "bild.jpg": False,
        "Paket.zip": False,
        "Paket.zip › innen.txt": True,
    }


@pytest.mark.parametrize("kind", [domain.UnitError, domain.Timeout, domain.Environment])
def test_failed_rereading_of_a_cut_text_leaves_the_manifest_lines(world, monkeypatch, kind):
    """After `read.ocr_pages` was raised, a scan cut off before cannot be read: its line, its text
    and its occurrences stay, and it is listed as without result until it is given up."""
    world.config({"features": {"archives": {"enabled": True}}})
    archive = _zip({"innen.txt": b"Innen 12345 Neustadt"})
    world.case(
        "Projekt",
        "1001_Halle",
        {"a.txt": "eins", "scan.txt": "Lose 12345 Neustadt", "Paket.zip": archive},
    )
    real = reader.read
    names = {"scan.txt", "innen.txt"}

    def cut(path, **arguments):
        was_read = real(path, **arguments)
        if Path(path).name not in names:
            return was_read
        return dataclasses.replace(was_read, truncated=True, ocr_limit=30)

    def fails(path, **arguments):
        if Path(path).name in names:
            raise kind("geht nicht")
        return real(path, **arguments)

    features = case_read.Features(parties=_parties(world))
    monkeypatch.setattr(reader, "read", cut)
    before = _read(world, "Projekt", "1001_Halle", features=features).manifest
    assert before.without_result == () and before.occurrences.occurrences
    dossier = _dossier(world, "Projekt", "1001_Halle")
    index, inventory = _index(dossier), _inventory_text(dossier)

    world.config({"read": {"ocr_pages": 300}})
    monkeypatch.setattr(reader, "read", fails)
    for _ in range(2):
        after = _read(world, "Projekt", "1001_Halle", features=features).manifest
        assert (after.files, after.occurrences) == (before.files, before.occurrences)
        assert {(o.rel_path, o.checksum) for o in after.without_result} == {
            ("scan.txt", checksum.from_bytes(b"Lose 12345 Neustadt")),
            ("Paket.zip", checksum.from_bytes(archive)),
        }
        (inside,) = [o.reason for o in after.without_result if o.rel_path == "Paket.zip"]
        assert inside.startswith("Paket.zip › innen.txt: ")
        assert all(o.was_read for o in after.without_result)
        assert _without_state(_index(dossier)) == _without_state(index)
        assert _inventory_text(dossier) == inventory
    if kind is not domain.Environment:
        third = _read(world, "Projekt", "1001_Halle", features=features).manifest
        assert (third.files, third.without_result) == (before.files, ())
        assert _inventory_text(dossier) == inventory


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


# === Full-text sheets ===========================================================================


def _archives_on(world: World) -> None:
    world.config({"features": {"archives": {"enabled": True}}})


def _sheets(dossier: Path) -> list[str]:
    return sorted(a.rel_path for a in analyses.existing_one(dossier))


def _sheet(dossier: Path, rel_path: str) -> str:
    return analyses.path(dossier, rel_path).read_text(encoding="utf-8")


def _change(case: Path, rel_path: str, content: str | bytes, *, hour: int = 1) -> None:
    (case / rel_path).write_bytes(test_locations.as_bytes(content))
    _times(case, {rel_path: TIME + timedelta(hours=hour)}, folder_time=TIME + timedelta(hours=hour))


def _reader_fails(monkeypatch, kind: type[Exception], *names: str) -> None:
    real = reader.read

    def read(path, **arguments):
        if Path(path).name in names:
            raise kind("geht nicht")
        return real(path, **arguments)

    monkeypatch.setattr(reader, "read", read)


def _forget_text(world: World, content: str) -> None:
    total = checksum.from_bytes(test_locations.as_bytes(content))
    (world.test_locations.work_dir / text_cache.FOLDER / f"{total}{text_cache.EXTENSION}").unlink()


def test_every_read_file_gets_a_sheet(world):
    """The mail, its attachments and the contents of a packed file too, the packed file itself and
    a file without a reader not."""
    _archives_on(world)
    long_text = "Zeile\n" * document_rule.BEGINNING_CHAR
    world.case(
        "Projekt",
        "1001_Halle",
        {
            "Plaene/Brief.txt": long_text,
            "Liste.csv": "a;b\n",
            "Bild.jpg": b"JPG",
            "Post.eml": _post({"Eins.txt": b"Inhalt eins\n"}),
            "Paket.zip": _zip({"Unter/Neu.txt": b"neu\n", "Bild2.jpg": b"JPG 2"}),
        },
    )
    result = _read(world, "Projekt", "1001_Halle")

    dossier = _dossier(world, "Projekt", "1001_Halle")
    assert _sheets(dossier) == [
        "Liste.csv",
        "Paket.zip › Unter/Neu.txt",
        "Plaene/Brief.txt",
        "Post.eml",
        "Post.eml › Eins.txt",
    ]
    assert (dossier / "Plaene" / "Analysis_Brief.txt.md").is_file()
    assert long_text in _sheet(dossier, "Plaene/Brief.txt")
    inside = _sheet(dossier, "Paket.zip › Unter/Neu.txt")
    assert "# Dokument – Neu.txt (1001_Halle)" in inside
    assert "Quelle: `Paket.zip › Unter/Neu.txt` · [[_Project]]" in inside
    assert result.manifest.without_result == ()


def test_attachment_that_also_lies_loose_gets_no_second_sheet(world):
    """It loses the one it had as soon as the content lies loose too."""
    case = world.case("Projekt", "1001_Halle", {"Post.eml": _post({"Eins.txt": b"Inhalt eins\n"})})
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    assert _sheets(dossier) == ["Post.eml", "Post.eml › Eins.txt"]

    _change(case, "Eins.txt", "Inhalt eins\n")
    _read(world, "Projekt", "1001_Halle")
    assert _sheets(dossier) == ["Eins.txt", "Post.eml"]


def test_series_are_read_whole(world):
    world.case("Projekt", "1001_Halle", _report(10))
    result = _read(world, "Projekt", "1001_Halle")

    lines = result.manifest.files
    assert len(lines) == 10
    assert all(line.series == "Berichte" and line.with_text for line in lines)
    work_dir = world.test_locations.work_dir
    assert all(text_cache.read(work_dir, line.checksum) is not None for line in lines)
    assert _sheets(_dossier(world, "Projekt", "1001_Halle")) == sorted(_report(10))


def test_series_members_give_no_occurrences(world):
    world.case(
        "Projekt",
        "1001_Halle",
        {name: f"{text}12345 Musterstadt\n" for name, text in _report(10).items()},
    )
    result = _read(
        world, "Projekt", "1001_Halle", features=case_read.Features(parties=_parties(world))
    )
    assert {line.series for line in result.manifest.files} == {"Berichte"}
    assert result.manifest.occurrences.occurrences == ()


def test_photos_stay_unread(world):
    world.case(
        "Projekt", "1001_Halle", {f"Fotos/IMG_{n:02d}.jpg": f"JPG {n}".encode() for n in range(10)}
    )
    result = _read(world, "Projekt", "1001_Halle")

    assert len(result.manifest.files) == 10
    assert ledger.attempts(world.book, types=[domain.AttemptType.READ]) == []
    assert list(_dossier(world, "Projekt", "1001_Halle").rglob("Analysis_*")) == []


def test_volume_gone_after_reading_leaves_no_manifest(world, monkeypatch):
    """The attempt does not count, sheets and page stay, and the texts need not be read again."""
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n", "b.txt": "zwei\n"})
    first_one = _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    manifest.delete(world.test_locations.work_dir, first_one.assignment.dossier_id)
    (case / "b.txt").unlink()
    _change(case, "c.txt", "drei\n")
    before = _snapshot(dossier)
    gone = access.rel_path(case, immediately=False)
    real = read_pipeline.read

    def read(jobs, **arguments):
        result = real(jobs, **arguments)
        gone.leave()
        return result

    with monkeypatch.context() as patch, _back_again(gone):
        patch.setattr(read_pipeline, "read", read)
        for _ in range(3):
            if gone.is_rel_path:
                gone.return_again()
            with pytest.raises(domain.Environment):
                _read(world, "Projekt", "1001_Halle")

    assert _case_attempts(world)[-1].result is domain.Result.ENVIRONMENT
    assert manifest.stock(world.test_locations.work_dir) == {}
    assert _snapshot(dossier) == before
    total = checksum.from_bytes(b"drei\n")
    assert text_cache.read(world.test_locations.work_dir, total).text == "drei\n"
    assert _read(world, "Projekt", "1001_Halle").was_read
    assert _sheets(dossier) == ["a.txt", "c.txt"]


@contextlib.contextmanager
def _back_again(removal: access.Removal):
    try:
        yield
    finally:
        if removal.is_rel_path:
            removal.return_again()


def test_locked_archive_keeps_the_sheets_of_its_members(world):
    """The night after it is read again, what is no longer in it loses its sheet: the manifest of
    the night before does not know the contents."""
    _archives_on(world)
    case = world.case(
        "Projekt", "1001_Halle", {"Paket.zip": _zip({"a.txt": b"eins\n", "b.txt": b"zwei\n"})}
    )
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    both = ["Paket.zip › a.txt", "Paket.zip › b.txt"]
    assert _sheets(dossier) == both

    _change(case, "Paket.zip", _zip({"a.txt": b"eins\n"}))
    with access.locked(case / "Paket.zip"):
        result = _read(world, "Projekt", "1001_Halle")
    assert [o.rel_path for o in result.manifest.without_result] == ["Paket.zip"]
    assert _sheets(dossier) == both

    _read(world, "Projekt", "1001_Halle")
    assert _sheets(dossier) == ["Paket.zip › a.txt"]


@pytest.mark.parametrize("kind", [domain.UnitError, domain.Timeout, domain.Environment])
def test_failed_rereading_keeps_the_good_sheet(world, monkeypatch, kind):
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    good = _sheet(dossier, "a.txt")

    _forget_text(world, "eins\n")
    _reader_fails(monkeypatch, kind, "a.txt")
    for _ in range(3):
        _read(world, "Projekt", "1001_Halle")
        assert _sheet(dossier, "a.txt") == good


def test_unreadable_file_gets_a_placeholder_with_the_reason(world, monkeypatch):
    """A first timeout and a problem of the machine are provisional; a given-up file says so."""
    _archives_on(world)
    world.case(
        "Projekt",
        "1001_Halle",
        {
            "kaputt.txt": "eins\n",
            "Paket.zip": _zip({"innen.txt": b"zwei\n"}),
            "lang.txt": "drei\n",
            "weg.txt": "vier\n",
        },
    )
    kinds = {
        "kaputt.txt": domain.UnitError,
        "innen.txt": domain.UnitError,
        "lang.txt": domain.Timeout,
        "weg.txt": domain.Environment,
    }

    def read(path, **arguments):
        raise kinds[Path(path).name]("geht nicht")

    monkeypatch.setattr(reader, "read", read)
    dossier = _dossier(world, "Projekt", "1001_Halle")

    def reasons() -> dict[str, str]:
        return {w: analyses.header_read(dossier, w)["reason"] for w in _sheets(dossier)}

    _read(world, "Projekt", "1001_Halle")
    expected = {
        "Paket.zip › innen.txt": "error",
        "kaputt.txt": "error",
        "lang.txt": "timeout",
        "weg.txt": "environment",
    }
    assert reasons() == expected
    for rel_path in ("lang.txt", "weg.txt"):
        assert "gerade nicht lesbar" in _sheet(dossier, rel_path)
    broken = _sheet(dossier, "kaputt.txt")
    assert "Sie ließ sich nicht lesen." in broken
    assert "‚versuch's nochmal bei Projekt 1001‘" in broken

    _read(world, "Projekt", "1001_Halle")
    third = _read(world, "Projekt", "1001_Halle").manifest
    assert [o.rel_path for o in third.without_result] == ["weg.txt"]
    assert reasons() == expected
    assert "gerade nicht lesbar" not in _sheet(dossier, "lang.txt")

    # Read in another case in the meantime (after "try again" there): the sheet gets the text.
    entry = text_cache.Entry(kind="txt", text_source="klartext", text="eins", truncated=False)
    text_cache.store(world.test_locations.work_dir, checksum.from_bytes(b"eins\n"), entry)
    _read(world, "Projekt", "1001_Halle")
    assert "## Volltext\n\n```\neins\n```" in _sheet(dossier, "kaputt.txt")


def test_placeholder_names_the_setting_if_the_time_per_page_ran_out(world, monkeypatch):
    """After the first timeout and after giving up; a deadline of another program has no setting
    the sheet could name."""
    world.case("Projekt", "1001_Halle", {"scan.txt": "eins\n", "lang.txt": "zwei\n"})
    texts = {"scan.txt": "Tesseract (read.deadline_page_s)", "lang.txt": "pdftotext"}

    def read(path, **arguments):
        raise domain.Timeout(texts[Path(path).name])

    monkeypatch.setattr(reader, "read", read)
    dossier = _dossier(world, "Projekt", "1001_Halle")
    for expected in ("gerade nicht lesbar", "zweimal zu lange gebraucht"):
        if expected.startswith("zweimal"):
            _read(world, "Projekt", "1001_Halle")
        _read(world, "Projekt", "1001_Halle")
        scan, other = _sheet(dossier, "scan.txt"), _sheet(dossier, "lang.txt")
        assert expected in scan and expected in other
        assert "(Einstellung „Zeitlimit je gescannter Seite“)" in scan
        assert "Einstellung" not in other


def test_more_text_read_in_another_case_reaches_the_sheet(world, monkeypatch):
    """One text per content: after `read.ocr_pages` was raised, the other case reads more of it."""
    for name in ("1001_Halle", "1002_Lager"):
        world.case("Projekt", name, {"scan.txt": "Seite 1, Seite 2\n"})
    real = reader.read

    def cut(path, **arguments):
        was_read = real(path, **arguments)
        return dataclasses.replace(was_read, text="Seite 1", truncated=True, ocr_limit=1)

    with monkeypatch.context() as patch:
        patch.setattr(reader, "read", cut)
        _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    assert "Seite 2" not in _sheet(dossier, "scan.txt")

    world.config({"read": {"ocr_pages": 300}})
    _read(world, "Projekt", "1002_Lager")
    _read(world, "Projekt", "1001_Halle")
    assert "Seite 2" in _sheet(dossier, "scan.txt")


def test_sheet_that_cannot_be_written_does_not_cost_the_case(world, caplog):
    """The next sweep writes it; for the content of a packed file its container is named."""
    _archives_on(world)
    case = world.case(
        "Projekt", "1001_Halle", {"a.txt": "eins\n", "Paket.zip": _zip({"b.txt": b"zwei\n"})}
    )
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    packed = _zip({"b.txt": b"zwei neu\n"})
    _change(case, "a.txt", "eins neu\n")
    _change(case, "Paket.zip", packed)

    inside = "Paket.zip › b.txt"
    with (
        access.locked(analyses.path(dossier, "a.txt")),
        access.locked(analyses.path(dossier, inside)),
    ):
        result = _read(world, "Projekt", "1001_Halle")
    assert {(o.rel_path, o.checksum) for o in result.manifest.without_result} == {
        ("a.txt", checksum.from_bytes(b"eins neu\n")),
        ("Paket.zip", checksum.from_bytes(packed)),
    }
    assert all(o.was_read for o in result.manifest.without_result)
    assert {line.rel_path for line in result.manifest.files} == {"a.txt", "Paket.zip", inside}
    assert _case_attempts(world)[-1].result is domain.Result.OK
    assert any(inside in r.getMessage() for r in caplog.records if r.levelname == "WARNING")
    assert "neu" not in _sheet(dossier, "a.txt")

    assert _due(world, "Projekt", "1001_Halle") is change.Reason.WITHOUT_RESULT
    assert _read(world, "Projekt", "1001_Halle").manifest.without_result == ()
    assert "eins neu" in _sheet(dossier, "a.txt")
    assert "zwei neu" in _sheet(dossier, inside)


def test_sheet_of_a_member_that_cannot_be_deleted_goes_the_next_time(world):
    _archives_on(world)
    case = world.case(
        "Projekt", "1001_Halle", {"Paket.zip": _zip({"a.txt": b"eins\n", "b.txt": b"zwei\n"})}
    )
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    _change(case, "Paket.zip", _zip({"a.txt": b"eins\n"}))

    with access.locked(analyses.path(dossier, "Paket.zip › b.txt")):
        result = _read(world, "Projekt", "1001_Halle")
    assert [(o.rel_path, o.was_read) for o in result.manifest.without_result] == [
        ("Paket.zip", True)
    ]

    assert _read(world, "Projekt", "1001_Halle").manifest.without_result == ()
    assert _sheets(dossier) == ["Paket.zip › a.txt"]


def test_entry_without_result_says_whether_the_content_was_read(world, monkeypatch):
    """A failed content and a locked sheet of the same container are two entries. A placeholder
    that cannot be written does not turn a failed content into a read one."""
    _archives_on(world)
    package = _zip({"gut.txt": b"eins\n", "weg.txt": b"zwei\n"})
    case = world.case("Projekt", "1001_Halle", {"Paket.zip": package, "weg.txt": "drei\n"})
    _reader_fails(monkeypatch, domain.Environment, "weg.txt")
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    _change(case, "Paket.zip", _zip({"gut.txt": b"eins neu\n", "weg.txt": b"zwei\n"}))
    _change(case, "weg.txt", "drei neu\n")

    with (
        access.locked(analyses.path(dossier, "Paket.zip › gut.txt")),
        access.locked(analyses.path(dossier, "weg.txt")),
    ):
        without = _read(world, "Projekt", "1001_Halle").manifest.without_result
    assert sorted((o.rel_path, o.was_read) for o in without) == [
        ("Paket.zip", False),
        ("Paket.zip", True),
        ("weg.txt", False),
        ("weg.txt", False),
    ]


def test_text_that_could_not_be_stored_leaves_the_sheet_for_the_next_time(world, monkeypatch):
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    with monkeypatch.context() as patch:
        patch.setattr(text_cache, "store", lambda *_: False)
        result = _read(world, "Projekt", "1001_Halle")
    assert [o.rel_path for o in result.manifest.without_result] == ["a.txt"]
    dossier = _dossier(world, "Projekt", "1001_Halle")
    assert _sheets(dossier) == []

    assert _read(world, "Projekt", "1001_Halle").manifest.without_result == ()
    assert _sheets(dossier) == ["a.txt"]


@pytest.mark.parametrize("during", ["tasks.reader.read", "storage.analyses.write"])
def test_memory_gone_before_or_while_the_sheets_are_written_does_not_count(
    world, monkeypatch, during
):
    """Nothing is said about the single files then, and the case is not given up."""
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    memory = access.rel_path(world.test_locations.memory, immediately=False)
    with _back_again(memory):
        places.feed(monkeypatch, f"vbkb.{during}", error=None, action=memory.leave)
        with pytest.raises(domain.Environment):
            _read(world, "Projekt", "1001_Halle")
    assert _case_attempts(world)[-1].result is domain.Result.ENVIRONMENT
    assert manifest.stock(world.test_locations.work_dir) == {}


def test_second_reading_opens_only_the_sheet_that_changed(world, monkeypatch):
    _archives_on(world)
    plans = {f"Plan {n}.txt": f"Plan Nummer {n}\n" for n in "abcdef"}
    case = world.case(
        "Projekt",
        "1001_Halle",
        {**plans, "Bild.jpg": b"JPG", "Post.eml": _post({"Eins.txt": b"Inhalt eins\n"})},
    )
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    _change(case, "Plan c.txt", "Plan neu\n")
    opened: list[str] = []
    real = files.read_bytes

    def read_bytes(path):
        if Path(path).name.startswith(analyses.PREFIX):
            opened.append(Path(path).name)
        return real(path)

    monkeypatch.setattr(files, "read_bytes", read_bytes)
    _read(world, "Projekt", "1001_Halle")

    assert opened == ["Analysis_Plan c.txt.md"]
    assert "Plan neu" in _sheet(dossier, "Plan c.txt")


def test_sheet_deleted_by_hand_comes_back(world):
    world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    analyses.path(dossier, "a.txt").unlink()
    _read(world, "Projekt", "1001_Halle")
    assert _sheets(dossier) == ["a.txt"]


@pytest.mark.parametrize("with_manifest", [True, False])
def test_sheet_of_a_removed_file_goes_own_notes_stay(world, with_manifest):
    case = world.case(
        "Projekt", "1001_Halle", {"a.txt": "eins\n", "Alt/b.txt": "zwei\n", "Alt/c.txt": "drei\n"}
    )
    result = _read(world, "Projekt", "1001_Halle")
    dossier = _dossier(world, "Projekt", "1001_Halle")
    by_hand = {
        dossier / "Alt" / "Analysis_Gesehen.md": "von Hand\n",
        dossier / "Alt" / "Analysis_c.txt.md": "---\ntype: note\n---\nvon Hand\n",
        dossier / "_Notes.md": "# Notizen\nwichtig\n",
    }
    for path, text in by_hand.items():
        path.write_text(text, encoding="utf-8")
    (case / "Alt" / "b.txt").unlink()
    (case / "Alt" / "c.txt").unlink()
    if not with_manifest:
        manifest.delete(world.test_locations.work_dir, result.assignment.dossier_id)

    _read(world, "Projekt", "1001_Halle")
    assert _sheets(dossier) == ["a.txt"]
    assert {path: path.read_text(encoding="utf-8") for path in by_hand} == by_hand


def test_sheet_stays_when_only_the_case_of_the_name_changes(world):
    """On Windows both names mean the same sheet."""
    case = world.case("Projekt", "1001_Halle", {"Plan.txt": "Plan\n"})
    _read(world, "Projekt", "1001_Halle")
    (case / "Plan.txt").rename(case / "plan.txt")
    _times(case, {}, folder_time=TIME + timedelta(hours=1))
    _read(world, "Projekt", "1001_Halle")

    dossier = _dossier(world, "Projekt", "1001_Halle")
    assert [p.name for p in dossier.glob("Analysis_*")] == ["Analysis_plan.txt.md"]
    assert analyses.header_read(dossier, "plan.txt")["source"] == "plan.txt"


@pytest.mark.parametrize(
    "own", [b"---\ntype: note\n---\nvon Hand\n", "Pr\u00fcfung\n".encode("cp1252")]
)
def test_sheet_of_a_person_under_the_name_stays_and_costs_nothing(world, caplog, own):
    case = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n"})
    dossier = _dossier(world, "Projekt", "1001_Halle")
    dossier.mkdir(parents=True)
    sheet = dossier / "Analysis_a.txt.md"
    sheet.write_bytes(own)

    result = _read(world, "Projekt", "1001_Halle")
    assert sheet.read_bytes() == own
    assert result.manifest.without_result == ()
    assert any(sheet.name in r.getMessage() for r in caplog.records if r.levelname == "WARNING")
    assert _due(world, "Projekt", "1001_Halle") is None

    (case / "a.txt").unlink()
    _read(world, "Projekt", "1001_Halle")
    assert sheet.read_bytes() == own


def test_free_folder_gets_its_sheets_in_subfolders(world):
    folder = world.test_locations.file_store / "Allgemein" / "Vorlagen"
    (folder / "Briefe" / "Alt").mkdir(parents=True)
    (folder / "Leer").mkdir()
    (folder / "Kopf.txt").write_text("Briefkopf\n", encoding="utf-8")
    (folder / "Briefe" / "Alt" / "Gruss.txt").write_text("Gruß\n", encoding="utf-8")
    _read(world, "Allgemein", "Vorlagen")

    unit = world.test_locations.memory / "Allgemein" / "Vorlagen"
    assert _sheets(unit) == ["Briefe/Alt/Gruss.txt", "Kopf.txt"]
    assert "[[_Project]]" not in _sheet(unit, "Kopf.txt")
    assert not (unit / "Leer").exists()


@pytest.mark.parametrize("kind", ["Projekt", "Allgemein"])
def test_subfolder_with_a_forbidden_name_gets_its_sheets(world, monkeypatch, kind):
    """Linux allows `:` on the server. Windows cannot create it, so `#` stands for it here."""
    forbidden = re.compile(r'[\x00-\x1f<>:"/\\|?*#]')
    monkeypatch.setattr(rel_path_text, "FORBIDDEN_IN_FILE_NAMES", forbidden)
    name = "1001_Halle" if kind == "Projekt" else "Vorlagen"
    texts = {f"{folder}/a.txt": f"{folder}\n" for folder in ("Plan#1", "Plan_1", "Plan#1/Alt#")}
    for rel_path, text in texts.items():
        file = world.test_locations.file_store / "Allgemein" / name / rel_path
        if kind == "Projekt":
            file = world.test_locations.volume(kind) / name / rel_path
        file.parent.mkdir(parents=True)
        file.write_text(text, encoding="utf-8")

    for _ in range(2):
        result = _read(world, kind, name)
        assert result.manifest.without_result == ()
        memory = (
            _dossier(world, kind, name)
            if kind == "Projekt"
            else (world.test_locations.memory / kind / name)
        )
        assert _sheets(memory) == sorted(texts)
        assert not list(memory.rglob("*#*"))
        assert all(text in _sheet(memory, rel_path) for rel_path, text in texts.items())

    file.unlink()
    _read(world, kind, name)
    assert _sheets(memory) == ["Plan#1/a.txt", "Plan_1/a.txt"]


def test_subfolder_that_cannot_be_created_costs_a_free_folder_only_its_sheets(world):
    """A file of a person is called like the subfolder."""
    folder = world.test_locations.file_store / "Allgemein" / "Vorlagen"
    (folder / "Briefe").mkdir(parents=True)
    (folder / "Kopf.txt").write_text("Briefkopf\n", encoding="utf-8")
    (folder / "Briefe" / "Gruss.txt").write_text("Gruß\n", encoding="utf-8")
    unit = world.test_locations.memory / "Allgemein" / "Vorlagen"
    unit.mkdir(parents=True)
    (unit / "Briefe").write_text("von Hand\n", encoding="utf-8")

    result = _read(world, "Allgemein", "Vorlagen")

    assert _sheets(unit) == ["Kopf.txt"]
    assert [o.rel_path for o in result.manifest.without_result] == ["Briefe/Gruss.txt"]


# === Units ====================================================================================


def test_unit_gets_only_the_document_index_and_the_sheets(world):
    folder = world.test_locations.file_store / "Allgemein" / "Vorlagen"
    (folder / "Briefe").mkdir(parents=True)
    (folder / "Briefe" / "Kopf.txt").write_text("Briefkopf\n", encoding="utf-8")
    result = _read(world, "Allgemein", "Vorlagen")

    unit = world.test_locations.memory / "Allgemein" / "Vorlagen"
    assert result.was_read
    assert set(_snapshot(unit)) == {
        dossier_sheets.DOCUMENT_INDEX,
        "Briefe/_Folder.md",
        "Briefe/Analysis_Kopf.txt.md",
    }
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


def _scans_read_as(monkeypatch, **fields) -> None:
    """`reader.read` delivers `fields` for every PDF; everything else is read as usual."""
    real = reader.read

    def read(path, *, values):
        if Path(path).suffix != ".pdf":
            return real(path, values=values)
        return reader.WasRead(kind="scan-pdf", text_source="ocr", text="Seite 1", **fields)

    monkeypatch.setattr(reader, "read", read)


def _warnings(caplog) -> list[str]:
    return sorted(r.getMessage() for r in caplog.records if r.levelno == logging.WARNING)


@pytest.mark.parametrize(
    "files, rel_paths",
    [
        ({"scan.pdf": "Scan"}, ["scan.pdf"]),
        ({"a.pdf": "Scan", "Kopie/a.pdf": "Scan"}, ["Kopie/a.pdf", "a.pdf"]),
        ({"Paket.zip": _zip({"innen.pdf": b"Scan"})}, ["Paket.zip › innen.pdf"]),
    ],
)
def test_pages_not_read_are_logged_once_per_path(world, monkeypatch, caplog, files, rel_paths):
    """Only when really read: the next run takes the text from the text cache."""
    world.config({"features": {"archives": {"enabled": True}}})
    world.case("Projekt", "1001_Halle", files)
    _scans_read_as(monkeypatch, warning="Seite 2 fehlt", truncated=True, pages_failed=True)
    expected = [f"Case Projekt 1001_Halle: {p} — Seite 2 fehlt" for p in rel_paths]
    with caplog.at_level(logging.WARNING):
        _read(world, "Projekt", "1001_Halle")
        assert _warnings(caplog) == expected
        caplog.clear()
        _read(world, "Projekt", "1001_Halle")
        assert _warnings(caplog) == []


def test_text_cut_only_at_the_page_limit_is_not_logged(world, monkeypatch, caplog):
    world.case("Projekt", "1001_Halle", {"scan.pdf": "Scan"})
    _scans_read_as(monkeypatch, warning="Nur 1 Seite", truncated=True, ocr_limit=1)
    with caplog.at_level(logging.WARNING):
        _read(world, "Projekt", "1001_Halle")
    assert _warnings(caplog) == []
