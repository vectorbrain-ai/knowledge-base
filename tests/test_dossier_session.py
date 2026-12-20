"""Tests for `tasks.dossier_session`: initial fill, update and refill of a dossier.

The AI is a test connector that writes into
the working copy (or, as a fault, into the real dossier); the items come from the
task list, just as the AI round gets them.
"""

import dataclasses
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import checksum, clock
from vbkb.config import page_shape, settings
from vbkb.render import case_page
from vbkb.rules import change, document_rule
from vbkb.storage import (
    dossier_parts,
    dossier_sheets,
    human_task,
    ledger,
    manifest,
    text_cache,
    working_copy,
)
from vbkb.tasks import dossier_assignment, dossier_publish, dossier_session, task_list

TYPE = "Projekt"
NUMBER = 4711
DOSSIER_ID = f"{NUMBER:012x}"
NAME = f"{NUMBER} Vorgang"
CHANGE = datetime(2026, 11, 20, 9, 0)
NEW = datetime(2026, 11, 22, 9, 0)
WAS_READ = datetime(2026, 11, 23, 22, 0)
NIGHT = datetime(2026, 11, 23, 23, 0)
RUN = "ki_runde-20261123T230000-abcdef"
RUN_2 = "ki_runde-20261124T230000-abcdef"
RUN_3 = "ki_runde-20261125T230000-abcdef"
STEP = domain.AiStep
RESULT = domain.Result

CONTRACT = "Vertrag/Vertrag 4711.txt"
JOB = "Auftrag/Auftrag Nachtrag.txt"
PHOTO = "Fotos/bild.jpg"

PAGE = [
    {"title": "Bearbeitung durch den Scan-Rechner", "source": "script", "script": "edit"},
    {
        "title": "Eckdaten",
        "source": "ai",
        "links": True,
        "snippet": [
            {
                "part": "key_figures",
                "instruction": "Ort und Leistung.",
                "fields": [
                    {"name": "location", "type": "text", "caption": "Ort"},
                    {"name": "performance", "type": "texts", "caption": "Leistung"},
                ],
            }
        ],
    },
    {
        "title": "Kurzbild",
        "source": "ai",
        "snippet": [
            {
                "part": "short_image",
                "instruction": "Worum es geht.",
                "update": False,
                "fields": [{"name": "description", "type": "text"}],
            }
        ],
    },
    {
        "title": "Lage",
        "source": "ai",
        "snippet": [
            {
                "part": "situation",
                "instruction": "Stand und offene Punkte.",
                "fields": [
                    {"name": "state", "type": "text"},
                    {
                        "name": "points",
                        "type": "entries",
                        "subfields": [
                            {"name": "what", "type": "text"},
                            {"name": "until", "type": "date", "caption": "bis"},
                        ],
                    },
                ],
            }
        ],
    },
]
CONFIG = {
    "dossier": {
        "page": PAGE,
        "header_fields": [{"name": "condition", "type": "value", "value_list": "condition"}],
        "value_lists": [{"name": "condition", "values": ["open", "done"]}],
    },
    "read": {"core_documents": ["Vertrag", "Auftrag"]},
}

KEY_FIGURES = {"location": "Nord", "performance": ["Lieferung", "Montage"]}
SHORT_IMAGE = {"description": "Ein Auftrag über eine Lieferung."}
SITUATION = {"state": "läuft", "points": [{"what": "Abnahme", "until": "2026-12-01"}]}
HEADER = {"condition": "open"}
ALL = {
    "key_figures": KEY_FIGURES,
    "short_image": SHORT_IMAGE,
    "situation": SITUATION,
    "header": HEADER,
}


def _total(text: str) -> str:
    return checksum.from_bytes(text.encode("utf-8"))


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(NIGHT)
    posed.insert(monkeypatch, clock)
    return posed


# --- AI: writes into the copy ------------------------------------------------------------------

Writer = Callable[[Path, Path], None]  # (copy, real dossier)


def _writes(**parts: Any) -> Writer:
    """The AI writes these parts into the copy: an object as JSON, text or bytes raw,
    `None` deletes the file."""

    def write(copy: Path, _dossier: Path) -> None:
        for name, value in parts.items():
            path = copy / f"{name}.json"
            if value is None:
                path.unlink(missing_ok=True)
            elif isinstance(value, bytes):
                path.write_bytes(value)
            elif isinstance(value, str):
                path.write_text(value, encoding="utf-8")
            else:
                path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    return write


def _nothing(_copy: Path, _dossier: Path) -> None:
    return None


class World:
    """Memory, work dir and ledger with one dossier, its manifest and the texts."""

    def __init__(
        self, root: Path, fake_clock: FakeClock, config: dict[str, Any] | None = None
    ) -> None:
        values = json.loads(json.dumps(CONFIG))
        for part, content in (config or {}).items():
            values.setdefault(part, {}).update(content)
        self.fake_clock = fake_clock
        self.locations = test_locations.fresh_locations(root, example=False, config=values)
        self.round = settings.for_round(settings.start(self.locations.config))
        self.book = ledger.open_ledger(self.round.start.log_folder)
        self.files: dict[str, tuple[str, str | None, datetime, dict[str, Any]]] = {}
        self.was_read = WAS_READ
        self.jobs: list[domain.AiJob] = []
        self.copies: list[dict[str, bytes]] = []

    @property
    def folder(self) -> Path:
        return dossier_assignment.dossier_folder(self.round, TYPE, NAME)

    @property
    def work_dir(self) -> Path:
        return self.round.start.work_dir

    @property
    def copy(self) -> Path:
        return working_copy.folder(self.work_dir, DOSSIER_ID)

    def dossier(
        self,
        files: dict[str, str | None] | None = None,
        *,
        filled: bool = False,
        parts: dict[str, Any] | None = None,
    ) -> None:
        """The dossier as after the import; filled means with basis (all core documents) and
        the parts `ALLE` that `teile` changes (`None` = file gone)."""
        self.folder.mkdir(parents=True)
        new = dossier_parts.new_state(
            self.round, kind=TYPE, num=str(NUMBER), name="Vorgang", folder_path=self.folder
        )
        dossier_parts.state_create(self.folder, new)
        for rel_path, text in (
            {CONTRACT: "Vertrag über die Lieferung.", PHOTO: None} if files is None else files
        ).items():
            self.file(rel_path, text, write=False)
        self.manifest_write()
        if filled:
            content = {**ALL, **(parts or {})}
            self.parts(**content)
            self.state(base=sorted(self.cores()), incorporated_until=CHANGE.date().isoformat())
        elif parts:
            self.parts(**parts)
        self.ingest()

    def file(
        self,
        rel_path: str,
        text: str | None,
        *,
        date: datetime = CHANGE,
        write: bool = True,
        entry: dict[str, Any] | None = None,
        **more: Any,
    ) -> str:
        total = _total(f"{rel_path}/{text}")
        self.files[rel_path] = (total, text, date, more)
        if text is not None:
            text_cache.store(
                self.work_dir,
                text_cache.BEGINNING,
                total,
                text_cache.Entry(
                    kind="txt",
                    text_source="plain_text",
                    text=text,
                    truncated=False,
                    **(entry or {}),
                ),
            )
        if write:
            self.manifest_write()
        return total

    def total(self, rel_path: str) -> str:
        return self.files[rel_path][0]

    def cores(self) -> list[str]:
        return [
            self.total(w)
            for w in self.files
            if self.files[w][1] and w.split("/")[0] in ("Vertrag", "Auftrag")
        ]

    def manifest_write(self) -> None:
        files = tuple(
            domain.ManifestEntry(
                rel_path=rel_path,
                name=rel_path.rsplit("/", 1)[-1],
                extension=rel_path.rsplit(".", 1)[-1],
                date=date,
                size=10,
                checksum=total,
                kind="txt",
                **more,
            )
            for rel_path, (total, _, date, more) in self.files.items()
        )
        header = manifest.Header(
            dossier_id=DOSSIER_ID,
            dossier=NAME,
            type=TYPE,
            number=str(NUMBER),
            folder_name=f"{NUMBER}_Vorgang",
            folder_path=Path("P:/Vorgaenge") / f"{NUMBER}_Vorgang",
            folder_time=CHANGE,
            was_read=self.was_read,
            rating=change.rating(self.round.value),
        )
        manifest.write(self.work_dir, manifest.Manifest(header=header, files=files))

    def ingest(self, *, new: bool = False) -> None:
        """What the import writes into the dossier: number of documents, inventory, open
        documents (only for a filled dossier)."""
        if new:
            self.was_read = NEW.replace(hour=23)
            self.manifest_write()
        lines = [
            domain.ManifestEntry(
                rel_path=w, name=w, extension="txt", date=d, size=1, checksum=s, kind="txt"
            )
            for w, (s, _, d, _m) in self.files.items()
        ]

        def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change:
            state: dict[str, Any] = {"count_documents": document_rule.count_documents(lines)}
            if dossier_parts.is_filled(parts.state):
                base = set(parts.state["base"])
                open_ = [
                    self.files[w][2]
                    for w in self.files
                    if self.files[w][0] in set(self.cores()) - base
                ]
                state["still_not_incorporated"] = max(open_).date().isoformat() if open_ else None
            return dossier_parts.Change(
                state=state, texts={dossier_parts.INVENTORY: f"Gesamt: {len(lines)} Dateien\n"}
            )

        dossier_parts.change(self.folder, calculate)

    def parts(self, **parts: Any) -> None:
        dossier_parts.change(self.folder, lambda _: dossier_parts.Change(parts=parts))

    def state(self, **fields: Any) -> None:
        dossier_parts.change(self.folder, lambda _: dossier_parts.Change(state=fields))

    def was_read_parts(self) -> dossier_parts.Parts:
        return dossier_parts.read(
            self.folder, ["key_figures", "short_image", "situation", "header"]
        )

    def content(self) -> dict[str, bytes]:
        """All files of the dossier (without the lock file) for the byte comparison."""
        return {
            p.relative_to(self.folder).as_posix(): p.read_bytes()
            for p in sorted(self.folder.rglob("*"))
            if p.is_file() and p.name != dossier_parts.LOCK
        }

    # --- List and session ---

    def items(self) -> task_list.List:
        return task_list.build(self.round, self.book, now=NIGHT, switch=task_list.Switch())

    def steps(self) -> list[domain.AiStep]:
        return [p.step for p in self.items().item if p.dossier_id == DOSSIER_ID]

    def item(self, step: domain.AiStep) -> task_list.Item:
        [item] = [p for p in self.items().item if p.step is step]
        return item

    def connector(
        self,
        *writer: Writer,
        error_type: domain.AiErrorType | None = None,
        no: bool = False,
    ) -> domain.AiConnector:
        remainder = list(writer)

        def launch(_state, job: domain.AiJob) -> domain.AiAnswer:
            self.jobs.append(job)
            self.copies.append({p.name: p.read_bytes() for p in sorted(self.copy.iterdir())})
            if remainder:
                remainder.pop(0)(self.copy, self.folder)
            if error_type is not None:
                return domain.AiAnswer(error_type=error_type, reason="preset")
            return domain.AiAnswer(text="finished")

        base = connector_example.connector(no=no)
        return dataclasses.replace(base, launch=launch)

    def session(
        self,
        item: task_list.Item,
        *writer: Writer,
        run: str = RUN,
        connector: domain.AiConnector | None = None,
    ) -> dossier_session.SessionEnd:
        return dossier_session.execute(
            self.round,
            self.book,
            connector or self.connector(*writer),
            item,
            run=run,
            names=lambda dossier_id: NAME,
        )

    def attempts(self) -> list[domain.Attempt]:
        return ledger.attempts(self.book, types=[domain.AttemptType.AI])


@pytest.fixture
def world(tmp_path: Path, fake_clock: FakeClock):
    built = World(tmp_path, fake_clock)
    yield built
    ledger.close(built.book)


def _world(tmp_path: Path, fake_clock: FakeClock, config: dict[str, Any]) -> World:
    return World(tmp_path, fake_clock, config)


def _shape(world: World) -> page_shape.PageShape:
    return page_shape.shape(world.round)


# --- Initial fill ------------------------------------------------------------------------------


def test_initial_fill_publishes_and_sets_state(world):
    world.dossier()
    item = world.item(STEP.INITIAL_FILL)
    end = world.session(item, _writes(**ALL))

    assert end.result is RESULT.OK and end.reason is None and not end.abandon
    was_read = world.was_read_parts()
    assert dict(was_read.parts) == ALL
    state = was_read.state
    assert state["base"] == [world.total(CONTRACT)]
    assert state["incorporated_until"] == WAS_READ.date().isoformat()
    assert state["still_not_incorporated"] is None
    assert state["count_documents"] == 2
    assert was_read.inventory == "Gesamt: 2 Dateien\n"
    page = dossier_sheets.page(world.folder).read_text(encoding="utf-8")
    assert case_page.skeleton() not in page
    assert f"incorporated_until: {WAS_READ.date().isoformat()}" in page
    assert "Lieferung" in page
    assert (world.folder / dossier_sheets.WEB_PAGE).is_file()
    assert not world.copy.exists()
    [attempt] = world.attempts()
    assert (attempt.result, attempt.unit.step) == (RESULT.OK, STEP.INITIAL_FILL)
    # The task: initial fill, the copy empty except for the extract with the core document.
    [job] = world.jobs
    assert job.task_type == "initial_fill"
    assert "case 4711" in job.text and DOSSIER_ID not in job.text
    assert working_copy.CORE_DOCUMENTS in job.text
    [copy] = world.copies
    assert list(copy) == [working_copy.CORE_DOCUMENTS]
    extract = copy[working_copy.CORE_DOCUMENTS].decode("utf-8")
    assert "Vertrag über die Lieferung." in extract and "bild.jpg" not in extract


def test_initial_fill_with_rightly_empty_section_is_ok(world):
    """An empty file is a rightly empty section; nothing is left to refill."""
    world.dossier()
    end = world.session(world.item(STEP.INITIAL_FILL), _writes(**{**ALL, "situation": {}}))
    assert end.result is RESULT.OK
    assert world.was_read_parts().parts["situation"] == {}
    assert STEP.REFILL not in world.steps()


def test_case_without_core_documents_is_filled_after_initial_fill(world):
    """Without a core document the basis is empty, the dossier still counts as filled."""
    world.dossier({"Fotos/notiz.txt": "Nur ein Foto-Text.", PHOTO: None})
    end = world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
    assert end.result is RESULT.OK
    state = world.was_read_parts().state
    assert state["base"] == [] and dossier_parts.is_filled(state)
    assert STEP.INITIAL_FILL not in world.steps()


def test_core_document_only_in_archive_enters_the_basis(world):
    """A core document that lies only in an archive is in the extract
    and in the basis; the next run brings no update."""
    world.dossier({PHOTO: None})
    rel_path = "Paket.zip › Unterlagen/Vertrag 4711.txt"
    total = world.file(rel_path, "Vertrag im Archiv.", archive="Paket.zip")
    end = world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))

    assert end.result is RESULT.OK
    assert world.was_read_parts().state["base"] == [total]
    [copy] = world.copies
    assert "Vertrag im Archiv." in copy[working_copy.CORE_DOCUMENTS].decode("utf-8")
    assert STEP.UPDATE not in world.steps()


# --- Update ------------------------------------------------------------------------------------


def _filled_with_new_core(world: World, **parts: Any) -> None:
    world.dossier(filled=True, parts=parts)
    world.file(JOB, "Nachtrag: Montage im Dezember.", date=NEW)
    world.ingest(new=True)


def test_update_only_allowed_parts(world):
    """Only "Lage" is updated; short picture, broken head and a foreign file
    stay out. The session gets only the extract of the new core document."""
    _filled_with_new_core(world)
    beforehand = world.was_read_parts()
    new_situation = {**SITUATION, "state": "Montage im Dezember"}
    writer = _writes(
        short_image={"description": "Anders."},
        situation=new_situation,
        header="{broken",
        foreign={"x": 1},
    )
    end = world.session(world.item(STEP.UPDATE), writer)

    assert end.result is RESULT.OK
    was_read = world.was_read_parts()
    assert was_read.parts["situation"] == new_situation
    assert was_read.parts["short_image"] == beforehand.parts["short_image"]
    assert was_read.parts["header"] == beforehand.parts["header"]
    assert was_read.parts["key_figures"] == beforehand.parts["key_figures"]
    assert not (dossier_parts.parts_folder(world.folder) / "foreign.json").exists()
    assert was_read.state["base"] == sorted([world.total(CONTRACT), world.total(JOB)])
    assert was_read.state["incorporated_until"] == NEW.date().isoformat()
    assert was_read.state["still_not_incorporated"] is None
    [job] = world.jobs
    assert job.task_type == "update"
    assert "`situation.json`" in job.text and "`short_image.json`" not in job.text
    extract = world.copies[0][working_copy.CORE_DOCUMENTS].decode("utf-8")
    assert "Montage im Dezember" in extract and "Vertrag über die Lieferung." not in extract
    assert STEP.UPDATE not in world.steps()


def test_update_gets_todays_text_in_the_copy(world):
    _filled_with_new_core(world)
    world.session(world.item(STEP.UPDATE), _nothing)
    copy = world.copies[0]
    assert json.loads(copy["situation.json"]) == SITUATION
    assert json.loads(copy["header.json"]) == HEADER
    assert "läuft" in world.jobs[0].text


def test_update_does_not_write_invalid_head(world):
    """An invalid head is neither named nor written and stays as it was."""
    _filled_with_new_core(world, header={"condition": "abgegeben"})
    end = world.session(
        world.item(STEP.UPDATE), _writes(header=HEADER, situation={**SITUATION, "state": "new"})
    )
    assert end.result is RESULT.OK
    assert world.was_read_parts().parts["header"] == {"condition": "abgegeben"}
    assert "header.json" not in world.copies[0]
    assert "`header.json`" not in world.jobs[0].text


@pytest.mark.parametrize("writer", [_nothing, _writes(short_image={"description": "Neu."})])
def test_update_without_change_is_ok(world, writer):
    """Nothing or only non-updatable parts written: ok, the AI files stay,
    state and basis follow the documents, the dossier does not return to the list."""
    _filled_with_new_core(world)
    beforehand = world.content()
    end = world.session(world.item(STEP.UPDATE), writer)
    assert end.result is RESULT.OK
    afterwards = world.content()
    for part in ("key_figures", "short_image", "situation", "header"):
        assert afterwards[f"_Parts/{part}.json"] == beforehand[f"_Parts/{part}.json"]
    state = world.was_read_parts().state
    assert state["base"] == sorted([world.total(CONTRACT), world.total(JOB)])
    assert state["incorporated_until"] == NEW.date().isoformat()
    assert STEP.UPDATE not in world.steps()


def test_emptied_snippet_in_update_leaves_the_old_one(world):
    _filled_with_new_core(world)
    end = world.session(world.item(STEP.UPDATE), _writes(situation={}, key_figures=None))
    assert end.result is RESULT.OK
    parts = world.was_read_parts().parts
    assert parts["situation"] == SITUATION and parts["key_figures"] == KEY_FIGURES


def test_update_does_not_fill_a_missing_snippet(world):
    """A missing part is not taken over (the refill does that), the others
    are updated, no fault."""
    _filled_with_new_core(world, situation=None)
    new = {**KEY_FIGURES, "location": "Süd"}
    end = world.session(world.item(STEP.UPDATE), _writes(situation=SITUATION, key_figures=new))
    assert end.result is RESULT.OK
    parts = world.was_read_parts().parts
    assert parts["situation"] is None and parts["key_figures"] == new
    assert "situation.json" not in world.copies[0]
    assert STEP.REFILL in world.steps()


def test_removed_field_drops_out_before_the_session(world):
    """A field the config no longer knows is not seen by the AI; the update
    goes through and publishes without the field."""
    _filled_with_new_core(world, key_figures={**KEY_FIGURES, "old_field": "weg damit"})
    copy_beforehand: dict[str, Any] = {}

    def writer(copy: Path, _dossier: Path) -> None:
        copy_beforehand.update(json.loads((copy / "key_figures.json").read_text(encoding="utf-8")))
        _writes(key_figures={**copy_beforehand, "location": "Süd"})(copy, _dossier)

    end = world.session(world.item(STEP.UPDATE), writer)
    assert end.result is RESULT.OK
    assert "old_field" not in copy_beforehand
    assert world.was_read_parts().parts["key_figures"] == {**KEY_FIGURES, "location": "Süd"}


def test_update_without_allowed_file_starts_no_session(world):
    """If all updatable parts are missing, no AI runs; the basis follows the
    documents, the update is no longer due, the refill fetches the parts."""
    _filled_with_new_core(world, key_figures=None, situation=None)
    connector = world.connector(error_type=domain.AiErrorType.JOB)
    end = world.session(world.item(STEP.UPDATE), connector=connector)
    assert end.result is RESULT.OK and end.session is None
    assert world.jobs == []
    state = world.was_read_parts().state
    assert state["base"] == sorted([world.total(CONTRACT), world.total(JOB)])
    assert state["incorporated_until"] == NEW.date().isoformat()
    steps = world.steps()
    assert STEP.UPDATE not in steps and STEP.REFILL in steps
    assert not world.copy.exists()


def test_removed_entry_is_named_in_the_reason(world):
    """Removed list entries: the update goes through, the reason names them as the
    page shows them (at most 300 characters)."""
    _filled_with_new_core(world)
    new_corner = {**KEY_FIGURES, "performance": ["Montage"]}
    new_situation = {"state": "läuft", "points": []}
    end = world.session(
        world.item(STEP.UPDATE), _writes(key_figures=new_corner, situation=new_situation)
    )
    assert end.result is RESULT.OK
    assert end.reason == "remove: Leistung: Lieferung; points: Abnahme · bis: 01.12.2026"
    assert world.was_read_parts().parts["key_figures"] == new_corner


def test_removed_entries_only_from_lists_and_not_new_ones(world):
    """A changed text and new entries do not count as removed; the reason stays empty."""
    _filled_with_new_core(world)
    new_corner = {"location": "Süd", "performance": ["Lieferung", "Montage", "Wartung"]}
    end = world.session(world.item(STEP.UPDATE), _writes(key_figures=new_corner))
    assert end.result is RESULT.OK and end.reason is None


def test_removed_entries_at_most_300_characters(world):
    many = {
        **KEY_FIGURES,
        "performance": [f"Leistung Nummer {i} mit langem Text" for i in range(30)],
    }
    _filled_with_new_core(world, key_figures=many)
    end = world.session(world.item(STEP.UPDATE), _writes(key_figures={**many, "performance": []}))
    assert end.result is RESULT.OK
    assert end.reason.startswith("remove: Leistung: Leistung Nummer 0")
    assert len(end.reason) == 300


def test_correction_rewrites_all_text_sections(world):
    """A correction from the notes makes all AI parts updatable, also those without
    "fortschreiben"; the task carries them."""
    world.dossier(filled=True)
    note = "- 2026-11-23 10:00 Muster: Die Montage ist das Wichtigste am Auftrag.\n"
    (world.folder / human_task.NOTES).write_text(
        "# Notizen\n\n## Änderungen an der Akte\n" + note, encoding="utf-8"
    )
    new = {"description": "Vor allem Montage."}
    end = world.session(world.item(STEP.UPDATE), _writes(short_image=new))
    assert end.result is RESULT.OK
    assert world.was_read_parts().parts["short_image"] == new
    text = world.jobs[0].text
    assert "Die Montage ist das Wichtigste am Auftrag." in text
    assert "`short_image.json`" in text
    assert STEP.UPDATE not in world.steps()


def test_dossier_hints_from_config_land_in_the_task(tmp_path, fake_clock):
    """`features.facts.dossier_hints` lands in the dossier task."""
    hint = "Fristen immer mit Wochentag nennen."
    world = _world(tmp_path, fake_clock, {"features": {"facts": {"hint_dossier": [hint]}}})
    try:
        world.dossier()
        world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
        [job] = world.jobs
        assert hint in job.text
    finally:
        ledger.close(world.book)


# --- Refill ------------------------------------------------------------------------------------


def test_refill_does_not_change_the_basis(world):
    """The missing part arrives, another written one stays out, basis and day
    stay."""
    _filled_with_new_core(world, situation=None)
    beforehand = world.was_read_parts().state
    end = world.session(
        world.item(STEP.REFILL), _writes(situation=SITUATION, key_figures={"location": "Süd"})
    )
    assert end.result is RESULT.OK
    was_read = world.was_read_parts()
    assert was_read.parts["situation"] == SITUATION and was_read.parts["key_figures"] == KEY_FIGURES
    for field in ("base", "incorporated_until", "still_not_incorporated"):
        assert was_read.state[field] == beforehand[field]
    assert world.jobs[0].task_type == "refill"
    assert "situation.json" not in world.copies[0] and "key_figures.json" in world.copies[0]


@pytest.mark.parametrize("header", [None, {"condition": "abgegeben"}])
def test_refill_writes_the_missing_head(world, header):
    """A missing or invalid head is refilled; snippets and basis stay."""
    world.dossier(filled=True, parts={"header": header})
    beforehand = world.was_read_parts()
    end = world.session(world.item(STEP.REFILL), _writes(header=HEADER))
    assert end.result is RESULT.OK
    was_read = world.was_read_parts()
    assert was_read.parts["header"] == HEADER
    assert not _shape(world).header_missing(was_read.parts["header"])
    for part in ("key_figures", "short_image", "situation"):
        assert was_read.parts[part] == beforehand.parts[part]
    assert was_read.state["base"] == beforehand.state["base"]
    assert "`header.json`" in world.jobs[0].text


def test_refill_with_invalid_head_is_fault_old_head_stays(world):
    world.dossier(filled=True, parts={"header": {"condition": "abgegeben"}})
    beforehand = world.content()
    end = world.session(world.item(STEP.REFILL), _writes(header={"condition": "finished"}))
    assert end.result is RESULT.ERROR
    assert "condition" in end.reason and "finished" in end.reason
    assert world.content() == beforehand


def test_refill_with_empty_part_is_ok(world):
    world.dossier(filled=True, parts={"situation": None})
    end = world.session(world.item(STEP.REFILL), _writes(situation={}))
    assert end.result is RESULT.OK
    assert world.was_read_parts().parts["situation"] == {}
    assert STEP.REFILL not in world.steps()


# --- Unusable results --------------------------------------------------------------------------


def _only_then(world: World) -> task_list.Item:
    world.dossier()
    return world.item(STEP.INITIAL_FILL)


@pytest.mark.parametrize(
    ("scenario", "in_reason"),
    [
        ("part_missing", "situation: missing"),
        ("header_broken", "header: not a JSON object"),
        ("ai_notifies_error", "preset"),
        ("refill_without_part", "situation: missing"),
    ],
)
def test_unusable_result_is_fault_dossier_unchanged(world, scenario, in_reason):
    """Fault with reason, the dossier byte-identical, the copy gone."""
    if scenario == "refill_without_part":
        world.dossier(filled=True, parts={"situation": None})
        item = world.item(STEP.REFILL)
        connector = world.connector(_writes(key_figures={"location": "Süd"}))
    else:
        item = _only_then(world)
        if scenario == "part_missing":
            connector = world.connector(_writes(**{**ALL, "situation": None}))
        elif scenario == "header_broken":
            connector = world.connector(_writes(**{**ALL, "header": "{"}))
        else:
            connector = world.connector(_writes(**ALL), error_type=domain.AiErrorType.JOB)
    beforehand = world.content()
    end = world.session(item, connector=connector)
    assert end.result is RESULT.ERROR
    assert in_reason in end.reason
    assert world.content() == beforehand
    assert not world.copy.exists()
    [attempt] = world.attempts()
    assert attempt.result is RESULT.ERROR and in_reason in attempt.reason


def test_term_outside_the_value_list_fails(world):
    item = _only_then(world)
    beforehand = world.content()
    end = world.session(item, _writes(**{**ALL, "header": {"condition": "abgegeben"}}))
    assert end.result is RESULT.ERROR
    assert "condition" in end.reason and "abgegeben" in end.reason
    assert world.content() == beforehand
    assert not dossier_parts.is_filled(world.was_read_parts().state)


def test_bom_yes_code_fence_no(world):
    """A BOM does not disturb; a code fence breaks the file."""
    item = _only_then(world)
    with_bom = b"\xef\xbb\xbf" + json.dumps(SITUATION, ensure_ascii=False).encode("utf-8")
    fence = "```json\n" + json.dumps(SITUATION) + "\n```\n"
    beforehand = world.content()
    end = world.session(item, _writes(**{**ALL, "situation": fence}))
    assert end.result is RESULT.ERROR and "situation" in end.reason
    assert world.content() == beforehand
    end = world.session(item, _writes(**{**ALL, "situation": with_bom}), run=RUN_2)
    assert end.result is RESULT.OK
    assert world.was_read_parts().parts["situation"] == SITUATION


def test_code_fence_in_update_fails(world):
    _filled_with_new_core(world)
    beforehand = world.content()
    fence = "```json\n" + json.dumps({**SITUATION, "state": "new"}) + "\n```\n"
    end = world.session(
        world.item(STEP.UPDATE), _writes(situation=fence, key_figures={"location": "Süd"})
    )
    assert end.result is RESULT.ERROR
    assert world.content() == beforehand


def test_foreign_field_fails(world):
    item = _only_then(world)
    beforehand = world.content()
    end = world.session(item, _writes(**{**ALL, "key_figures": {**KEY_FIGURES, "wetter": "kalt"}}))
    assert end.result is RESULT.ERROR and "wetter" in end.reason
    assert world.content() == beforehand


def test_invalid_head_in_update_fails(world):
    _filled_with_new_core(world)
    beforehand = world.content()
    end = world.session(
        world.item(STEP.UPDATE),
        _writes(header={"condition": "abgegeben"}, situation={**SITUATION, "state": "new"}),
    )
    assert end.result is RESULT.ERROR
    assert "condition" in end.reason and "abgegeben" in end.reason
    assert world.content() == beforehand


def test_environment_leaves_the_dossier_and_clears_the_copy(world):
    item = _only_then(world)
    beforehand = world.content()
    connector = world.connector(_writes(**ALL), error_type=domain.AiErrorType.ENVIRONMENT)
    end = world.session(item, connector=connector)
    assert end.result is RESULT.ENVIRONMENT and not end.abandon
    assert world.content() == beforehand and not world.copy.exists()


# --- Abort and writing into the real dossier ---------------------------------------------------


def test_abort_in_session_dossier_unchanged(world):
    """Ctrl+C in the middle of the session with a half copy and a file in the real dossier: the
    dossier stays byte-identical, the copy is gone, the abort goes on."""
    _filled_with_new_core(world)
    beforehand = world.content()

    def abort(copy: Path, dossier: Path) -> None:
        (copy / "situation.json").write_text("{half", encoding="utf-8")
        (dossier_parts.parts_folder(dossier) / "key_figures.json").write_text(
            "{}", encoding="utf-8"
        )
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        world.session(world.item(STEP.UPDATE), abort)
    assert world.content() == beforehand
    assert not world.copy.exists()


def test_writing_into_real_dossier_is_reset(world):
    """The AI changes a file of the real dossier: reset, fault, nothing
    published."""
    _filled_with_new_core(world)
    beforehand = world.content()

    def writer(copy: Path, dossier: Path) -> None:
        _writes(situation={**SITUATION, "state": "new"})(copy, dossier)
        (dossier_parts.parts_folder(dossier) / "key_figures.json").write_text(
            json.dumps({"location": "Süd"}), encoding="utf-8"
        )

    end = world.session(world.item(STEP.UPDATE), writer)
    assert end.result is RESULT.ERROR
    assert end.reason == dossier_session.WRITE_IN_DOSSIER
    assert world.content() == beforehand


def test_new_file_in_real_dossier_is_removed(world):
    item = _only_then(world)
    beforehand = world.content()

    def writer(copy: Path, dossier: Path) -> None:
        _writes(**ALL)(copy, dossier)
        (dossier_parts.parts_folder(dossier) / "situation.json").write_text("{}", encoding="utf-8")

    end = world.session(item, writer)
    assert end.result is RESULT.ERROR
    assert end.reason == dossier_session.WRITE_IN_DOSSIER
    assert world.content() == beforehand


def test_employee_writes_further_during_the_session_text_stays(world):
    """Employees write `weiteres.md` at any time; what one enters
    there during the session stays, and the session succeeds."""
    item = _only_then(world)
    further = dossier_parts.parts_folder(world.folder) / human_task.FURTHER
    entry = "Ansprechpartner: chef@beispiel.test\n"

    def writer(copy: Path, dossier: Path) -> None:
        _writes(**ALL)(copy, dossier)
        further.write_text(entry, encoding="utf-8")

    end = world.session(item, writer)
    assert end.result is RESULT.OK
    assert further.read_text(encoding="utf-8") == entry


def test_session_destroys_the_state_it_stays_intact(world):
    item = _only_then(world)
    beforehand = world.was_read_parts().state

    def writer(copy: Path, dossier: Path) -> None:
        _writes(**ALL)(copy, dossier)
        (dossier_parts.parts_folder(dossier) / dossier_parts.STATE).write_text(
            "{}", encoding="utf-8"
        )

    end = world.session(item, writer)
    assert end.result is RESULT.ERROR
    state = world.was_read_parts().state
    assert state is not None
    for field in ("type", "num", "name", "folder_path"):
        assert state[field] == beforehand[field]


def test_session_sets_only_the_basis_it_is_reset(world):
    """The basis comes back (not filled), the document count of the import stays."""
    item = _only_then(world)

    def writer(copy: Path, dossier: Path) -> None:
        _writes(**ALL)(copy, dossier)
        world.state(base=[world.total(CONTRACT)])
        world.state(count_documents=7)  # the import in between

    end = world.session(item, writer)
    assert end.result is RESULT.ERROR
    state = world.was_read_parts().state
    assert not dossier_parts.is_filled(state)
    assert state["count_documents"] == 7


def test_state_not_written_is_fault(world, monkeypatch):
    """If writing the state fails, the attempt is a fault, not ok; the parts
    come back."""
    item = _only_then(world)
    beforehand = world.content()
    real = dossier_parts._store

    def store(path: Path, data: bytes | None) -> None:
        if path.name == dossier_parts.STATE:
            raise OSError("Platte voll")
        real(path, data)

    monkeypatch.setattr(dossier_parts, "_store", store)
    with pytest.raises(OSError, match="Platte voll"):
        world.session(item, _writes(**ALL))
    monkeypatch.undo()
    [attempt] = world.attempts()
    assert attempt.result is RESULT.ERROR
    assert world.content() == beforehand
    assert not world.copy.exists()


# --- Snapshot of the real dossier --------------------------------------------------------------


def test_snapshot_restores_old_parts_and_removes_new_ones(world):
    world.dossier(filled=True, parts={"situation": None})
    beforehand = world.content()
    parts = dossier_parts.parts_folder(world.folder)
    image = dossier_session.Snapshot.include(
        world.folder, dossier_session.protected_names(_shape(world))
    )
    (parts / "key_figures.json").write_text("{}", encoding="utf-8")
    (parts / "short_image.json").unlink()
    (parts / "situation.json").write_text("{}", encoding="utf-8")
    assert set(image.defer()) == {"key_figures.json", "short_image.json", "situation.json"}
    assert world.content() == beforehand
    assert image.defer() == ()


def test_restore_only_single_files(world):
    world.dossier(filled=True)
    parts = dossier_parts.parts_folder(world.folder)
    image = dossier_session.Snapshot.include(
        world.folder, dossier_session.protected_names(_shape(world))
    )
    (parts / "key_figures.json").write_text("{}", encoding="utf-8")
    (parts / "situation.json").write_text("{}", encoding="utf-8")
    assert image.defer(only=["key_figures.json"]) == ("key_figures.json",)
    assert json.loads((parts / "key_figures.json").read_text(encoding="utf-8")) == KEY_FIGURES
    assert (parts / "situation.json").read_text(encoding="utf-8") == "{}"


# --- Core document extract ---------------------------------------------------------------------


def _extract(world: World) -> str:
    return world.copies[0][working_copy.CORE_DOCUMENTS].decode("utf-8")


def test_mail_with_text_counts_and_brings_the_head(world):
    world.dossier(
        {
            "Auftrag/Auftrag per Mail.eml": "Bitte liefern Sie bis Freitag.",
            "Auftrag/Auftrag leer.eml": None,
        }
    )
    total = world.total("Auftrag/Auftrag per Mail.eml")
    text_cache.store(
        world.work_dir,
        text_cache.BEGINNING,
        total,
        text_cache.Entry(
            kind="eml",
            text_source="mail",
            text="Bitte liefern Sie bis Freitag.",
            truncated=False,
            sender="kunde@example.org",
            subject="Auftrag Lieferung",
        ),
    )
    world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
    extract = _extract(world)
    assert "Von: kunde@example.org" in extract and "Betreff: Auftrag Lieferung" in extract
    assert "Bitte liefern Sie bis Freitag." in extract
    assert "Auftrag leer.eml" not in extract
    assert world.was_read_parts().state["base"] == [total]


def test_empty_term_list_no_core_documents(tmp_path, fake_clock):
    world = _world(tmp_path, fake_clock, {"read": {"core_documents": []}})
    try:
        world.dossier()
        world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
        extract = _extract(world)
        assert working_copy.NONE_DOCUMENT in extract and "Vertrag über" not in extract
        assert world.was_read_parts().state["base"] == []
    finally:
        ledger.close(world.book)


def test_upper_limit_caps_and_lists_the_rest_with_names(tmp_path, fake_clock):
    world = _world(tmp_path, fake_clock, {"ai": {"core_document_max_kb": 1}})
    try:
        world.dossier({CONTRACT: "V" * 700, JOB: "A" * 700})
        world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
        extract = _extract(world)
        include, _, remainder = extract.partition("## Not included")
        assert "V" * 700 in include and "A" * 700 not in extract
        assert "- Auftrag Nachtrag.txt" in remainder
        # The basis still names both (otherwise the dossier would return every night).
        assert len(world.was_read_parts().state["base"]) == 2
    finally:
        ledger.close(world.book)


def test_too_large_document_does_not_block_the_smaller_ones_behind_it(tmp_path, fake_clock):
    world = _world(tmp_path, fake_clock, {"ai": {"core_document_max_kb": 1}})
    try:
        world.dossier({CONTRACT: "V" * 2000, JOB: "Kleiner Nachtrag."})
        world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
        include, _, remainder = _extract(world).partition("## Not included")
        assert "Kleiner Nachtrag." in include
        assert "- Vertrag 4711.txt" in remainder
    finally:
        ledger.close(world.book)


def test_delta_text_against_basis_takes_the_entries_from_the_stock(world):
    """The update gets the core documents that are not in the
    basis from the full stock of the manifest — even if the last import no longer
    knows them as new."""
    _filled_with_new_core(world)
    world.ingest(new=True)  # another import without change
    world.session(world.item(STEP.UPDATE), _nothing)
    assert "Montage im Dezember" in _extract(world)


# --- Test_ai_list: new documents in the middle of the session ----------------------------------


def test_new_manifest_during_session_is_updated(world):
    world.dossier()

    def writer(copy: Path, dossier: Path) -> None:
        _writes(**ALL)(copy, dossier)
        world.file(JOB, "Nachtrag: Montage im Dezember.", date=NEW)
        world.ingest(new=True)

    end = world.session(world.item(STEP.INITIAL_FILL), writer)
    assert end.result is RESULT.OK
    state = world.was_read_parts().state
    assert state["base"] == [world.total(CONTRACT)]
    assert state["incorporated_until"] == WAS_READ.date().isoformat()
    assert state["still_not_incorporated"] == NEW.date().isoformat()
    assert world.item(STEP.UPDATE).core_documents == (world.total(JOB),)


# --- Failed twice ------------------------------------------------------------------------------


def test_failed_twice_writes_the_line_into_the_dossier(world):
    item = _only_then(world)
    broken = _writes(**{**ALL, "situation": None})
    first_one = world.session(item, broken)
    assert first_one.result is RESULT.ERROR and not first_one.abandon
    assert world.was_read_parts().edit is None
    second = world.session(item, broken, run=RUN_2)
    assert second.abandon
    line = "Nicht möglich: Akte am 23.11. zweimal nicht aufbereitet — die KI-Sitzung ist mit "
    assert world.was_read_parts().edit == line + "einem Fehler abgebrochen.\n"
    assert world.steps() == []
    # If the dossier session succeeds later (new attempts), the line is gone.
    ledger.once_more_enter(world.book, dossier_id=DOSSIER_ID, who="PC1")
    world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL), run=RUN_3)
    assert world.was_read_parts().edit is None


def test_update_failed_twice_names_the_documents(world):
    _filled_with_new_core(world)
    item = world.item(STEP.UPDATE)
    broken = _writes(situation="{")
    world.session(item, broken)
    end = world.session(item, broken, run=RUN_2)
    assert end.abandon
    assert world.was_read_parts().edit.startswith(
        "Nicht möglich: Unterlagen vom 22.11. am 23.11. zweimal nicht eingearbeitet — "
    )
    page = dossier_sheets.page(world.folder).read_text(encoding="utf-8")
    assert "Nicht möglich: Unterlagen vom 22.11." in page


# --- Limits ------------------------------------------------------------------------------------


def test_key_facts_is_not_a_step_of_the_dossier_session(world):
    world.dossier(filled=True)
    item = dataclasses.replace(_any(world), step=STEP.KEY_FACTS)
    with pytest.raises(ValueError, match="not a dossier session step"):
        world.session(item)
    assert world.attempts() == []


def _any(world: World) -> task_list.Item:
    return task_list.Item(
        dossier_id=DOSSIER_ID,
        dossier=world.folder,
        name=NAME,
        level=task_list.Level.MAINTENANCE,
        category=domain.AiCategory.MAINTENANCE,
    )


def test_entry_is_rendered_as_on_the_page():
    """The entry of a list field as one line, as the page shows it."""
    field = page_shape.Field(
        name="points",
        type="entries",
        value_list="",
        instruction="",
        caption="Punkte",
        header=False,
        subfields=(
            page_shape.Field("what", "text", "", "", "", False, ()),
            page_shape.Field("until", "date", "", "", "bis", False, ()),
        ),
    )
    entry = {"what": "Abnahme", "until": "2026-12-01"}
    assert dossier_publish.entry_render(field, entry) == "Abnahme · bis: 01.12.2026"
    texts = dataclasses.replace(field, type="texts", subfields=())
    assert dossier_publish.entry_render(texts, "Montage") == "Montage"
