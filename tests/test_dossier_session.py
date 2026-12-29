"""Tests for `tasks.dossier_session`: initial fill, update and refill of a dossier.

The AI is a test connector that answers in lines (or, as a fault, writes into the real
dossier); the items come from the task list, just as the AI round gets them.
"""

import dataclasses
import json
import logging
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
from vbkb.rules import change, document_rule, findings, word_places
from vbkb.storage import (
    ai_cache,
    dossier_parts,
    dossier_sheets,
    human_task,
    ledger,
    manifest,
    text_cache,
    working_copy,
)
from vbkb.tasks import (
    dossier_assignment,
    dossier_publish,
    dossier_session,
    task_list,
)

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


# --- AI: answers in lines ----------------------------------------------------------------------

Writer = Callable[[Path], str]  # real dossier → answer
END = "=== end"


def _text(*lines: str) -> Writer:
    """The AI answers with exactly these lines."""
    return lambda _dossier: "\n".join(lines)


def _blocks(**parts: Any) -> list[str]:
    """The lines of these parts without the closing line: an object field by field (an empty
    value is a line without a value), text raw under its head, `None` has no head."""
    lines: list[str] = []
    for name, value in parts.items():
        if value is None:
            continue
        lines.append(f"=== {name}")
        if isinstance(value, str):
            lines.append(value)
            continue
        for field, content in value.items():
            for entry in (content or [""]) if isinstance(content, list) else [content]:
                text = " | ".join(entry.values()) if isinstance(entry, dict) else entry
                lines.append(f"{field}: {text}".rstrip())
    return lines


def _writes(**parts: Any) -> Writer:
    """The AI answers with these parts (`_blocks`) and the closing line."""
    return _text(*_blocks(**parts), END)


_nothing = _text(END)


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
                total,
                text_cache.Entry(
                    kind="txt",
                    text_source="plain_text",
                    text=text,
                    truncated=False,
                    **(entry or {}),
                ),
            )
            # Its keywords are there, so that no documents step is due
            ai_cache.keywords_save(self.book, checksum=total, keywords=["stored"], model="m")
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
                text_source=None if text is None else "plain_text",
                with_text=document_rule.has_text(text),
                **more,
            )
            for rel_path, (total, text, date, more) in self.files.items()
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
            self.copies.append(
                {
                    p.relative_to(self.copy).as_posix(): p.read_bytes()
                    for p in sorted(self.copy.rglob("*"))
                    if p.is_file()
                }
            )
            text = remainder.pop(0)(self.folder) if remainder else END
            if error_type is not None:
                return domain.AiAnswer(error_type=error_type, reason="preset")
            return domain.AiAnswer(text=text)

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
    # The task: initial fill with the core document in it; the copy is empty.
    [job] = world.jobs
    assert job.task_type == "initial_fill"
    assert "case 4711" in job.text and DOSSIER_ID not in job.text
    assert world.copies == [{}]
    extract = _extract(world)
    assert "Vertrag über die Lieferung." in extract and "bild.jpg" not in extract


def test_initial_fill_with_rightly_empty_section_is_ok(world):
    """A head without lines is a rightly empty section; nothing is left to refill."""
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
    assert "Vertrag im Archiv." in _extract(world)
    assert STEP.UPDATE not in world.steps()


def test_sentence_before_the_answer_does_no_harm(world):
    world.dossier()
    writer = _text("I have read everything. Here is the answer:", "", *_blocks(**ALL), END)
    assert world.session(world.item(STEP.INITIAL_FILL), writer).result is RESULT.OK
    assert dict(world.was_read_parts().parts) == ALL


# What the initial fill delivers besides situation and header, and why these two are missing
_INCOMPLETE = {
    "no head": (*_blocks(key_figures=KEY_FIGURES, short_image=SHORT_IMAGE), END),
    "nothing readable": (
        *_blocks(key_figures=KEY_FIGURES, short_image=SHORT_IMAGE, situation="geheim"),
        "=== header",
        "condition: abgegeben",
        END,
    ),
    "cut off": _blocks(key_figures=KEY_FIGURES, short_image=SHORT_IMAGE, situation=SITUATION),
}


@pytest.mark.parametrize("lines", _INCOMPLETE.values(), ids=_INCOMPLETE)
def test_incomplete_initial_fill_is_completed_by_the_refill(world, caplog, lines):
    """What was delivered is taken over; exactly the rest is due as a refill, and the log names
    it without the content of unreadable lines."""
    world.dossier()
    with caplog.at_level(logging.INFO):
        end = world.session(world.item(STEP.INITIAL_FILL), _text(*lines))
    assert end.result is RESULT.OK
    was_read = world.was_read_parts()
    assert was_read.parts == {
        "key_figures": KEY_FIGURES,
        "short_image": SHORT_IMAGE,
        "situation": None,
        "header": None,
    }
    assert was_read.state["base"] == [world.total(CONTRACT)]
    assert was_read.state["incorporated_until"] == WAS_READ.date().isoformat()
    assert "missing in the answer, left to the refill: situation, header" in caplog.text
    assert "geheim" not in caplog.text and "abgegeben" not in caplog.text

    [item] = world.items().item
    assert item.step is STEP.REFILL and item.parts == ("situation", "header")
    end = world.session(item, _writes(situation=SITUATION, header=HEADER), run=RUN_2)
    assert end.result is RESULT.OK
    assert dict(world.was_read_parts().parts) == ALL
    assert world.steps() == []


# --- Update ------------------------------------------------------------------------------------


def _filled_with_new_core(world: World, **parts: Any) -> None:
    world.dossier(filled=True, parts=parts)
    world.file(JOB, "Nachtrag: Montage im Dezember.", date=NEW)
    world.ingest(new=True)


def test_update_only_allowed_parts(world):
    """Only "Lage" is updated, the parts not named stay. Only the new core document stands in the
    job with its text."""
    _filled_with_new_core(world)
    beforehand = world.was_read_parts()
    new_situation = {**SITUATION, "state": "Montage im Dezember"}
    end = world.session(world.item(STEP.UPDATE), _writes(situation=new_situation))

    assert end.result is RESULT.OK
    was_read = world.was_read_parts()
    assert was_read.parts["situation"] == new_situation
    assert was_read.parts["short_image"] == beforehand.parts["short_image"]
    assert was_read.parts["header"] == beforehand.parts["header"]
    assert was_read.parts["key_figures"] == beforehand.parts["key_figures"]
    assert was_read.state["base"] == sorted([world.total(CONTRACT), world.total(JOB)])
    assert was_read.state["incorporated_until"] == NEW.date().isoformat()
    assert was_read.state["still_not_incorporated"] is None
    [job] = world.jobs
    assert job.task_type == "update"
    assert "=== situation" in job.text and "short_image" not in job.text
    extract = _extract(world)
    assert "Montage im Dezember" in extract and "Vertrag über die Lieferung." not in extract
    assert STEP.UPDATE not in world.steps()


def test_update_gets_todays_text_in_the_job(world):
    """The content of today stands in the job, in the lines of the answer; the working copy
    holds only whole texts."""
    _filled_with_new_core(world)
    world.session(world.item(STEP.UPDATE), _nothing)
    assert list(world.copies[0]) == ["core_texts/01.txt"]
    text = world.jobs[0].text
    assert "\nstate: läuft\npoints: Abnahme | 2026-12-01\n" in text
    assert "\ncondition: open\n" in text


def test_update_does_not_write_invalid_head(world):
    """An invalid head is not named and stays as it was; an answer with it all the same fails,
    like every block that was not asked for."""
    _filled_with_new_core(world, header={"condition": "abgegeben"})
    item = world.item(STEP.UPDATE)
    beforehand = world.content()
    new = {**SITUATION, "state": "new"}
    end = world.session(item, _writes(header=HEADER, situation=new))
    assert end.result is RESULT.ERROR
    assert world.content() == beforehand
    end = world.session(item, _writes(situation=new), run=RUN_2)
    assert end.result is RESULT.OK
    parts = world.was_read_parts().parts
    assert parts["header"] == {"condition": "abgegeben"} and parts["situation"] == new
    assert "header" not in world.jobs[0].text.casefold()


@pytest.mark.parametrize(
    "writer",
    [
        _nothing,
        _text("Nothing changes.", END),
        _writes(situation=SITUATION, header=HEADER),
        _writes(situation={}),
    ],
)
def test_update_without_change_is_ok(world, writer):
    """Nothing written or only what stands there already: ok, the AI files stay,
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


@pytest.mark.parametrize("emptied", [{}, {"state": "", "points": []}])
def test_emptied_snippet_in_update_leaves_the_old_one(world, emptied):
    _filled_with_new_core(world)
    end = world.session(world.item(STEP.UPDATE), _writes(situation=emptied, key_figures=None))
    assert end.result is RESULT.OK and end.reason is None
    parts = world.was_read_parts().parts
    assert parts["situation"] == SITUATION and parts["key_figures"] == KEY_FIGURES


def test_field_left_out_in_update_keeps_its_content(world):
    _filled_with_new_core(world)
    end = world.session(
        world.item(STEP.UPDATE),
        _writes(situation={"state": "Montage"}, key_figures={"performance": ["Wartung"]}),
    )
    assert end.result is RESULT.OK
    parts = world.was_read_parts().parts
    assert parts["situation"] == {**SITUATION, "state": "Montage"}
    assert parts["key_figures"] == {**KEY_FIGURES, "performance": ["Wartung"]}


def test_field_without_a_value_in_update_is_emptied(world):
    _filled_with_new_core(world)
    end = world.session(
        world.item(STEP.UPDATE), _writes(situation={"points": []}, key_figures={"location": ""})
    )
    assert end.result is RESULT.OK
    assert end.reason == "remove: points: Abnahme · bis: 01.12.2026"
    parts = world.was_read_parts().parts
    assert parts["situation"] == {"state": SITUATION["state"]}
    assert parts["key_figures"] == {"performance": KEY_FIGURES["performance"]}


def test_list_with_an_unreadable_line_in_update_is_only_extended(world, caplog):
    """If something in a block is unreadable, nobody knows what is missing in its lists: the old
    entries stay in front, only new ones are added, nothing is emptied. Other blocks are not
    concerned."""
    _filled_with_new_core(world)
    with caplog.at_level(logging.INFO):
        end = world.session(
            world.item(STEP.UPDATE),
            _text(
                "=== situation",
                "state: läuft",
                "points: Übergabe | 2027-01-05",
                "points: geheim | demnächst",
                "points: Abnahme | 2026-12-01",
                "=== key_figures",
                "location:",
                "performance: Montage",
                END,
            ),
        )
    assert end.result is RESULT.OK
    parts = world.was_read_parts().parts
    assert parts["situation"] == {
        "state": SITUATION["state"],
        "points": [*SITUATION["points"], {"what": "Übergabe", "until": "2027-01-05"}],
    }
    assert parts["key_figures"] == {"performance": ["Montage"]}
    assert end.reason == "remove: Leistung: Lieferung"
    assert "1 unreadable line(s)" in caplog.text
    assert "geheim" not in caplog.text and "demnächst" not in caplog.text


def test_unreadable_line_in_update_empties_nothing(world):
    _filled_with_new_core(world)
    end = world.session(
        world.item(STEP.UPDATE),
        _text("=== situation", "state:", "points: Übergabe", "Rest folgt", END),
    )
    assert end.result is RESULT.OK and end.reason is None
    assert world.was_read_parts().parts["situation"] == {
        "state": SITUATION["state"],
        "points": [*SITUATION["points"], {"what": "Übergabe"}],
    }


def test_old_entry_in_another_form_does_not_count_as_removed(world):
    """Empty subfields, line breaks and `|` in the old content do not come back like that from
    the answer: nothing is reported as removed, and what is the same is not written."""
    old = {
        "state": "läuft",
        "points": [{"what": "Abnahme\nTeil 1 | Nord", "until": ""}, {"what": "Montage"}],
    }
    _filled_with_new_core(world, situation=old)
    item = world.item(STEP.UPDATE)
    before = world.content()["_Parts/situation.json"]
    lines = [z for z in _today(world, item) if z.startswith("points: ")]
    assert len(lines) == 2
    end = world.session(item, _text("=== situation", "state: läuft", *lines, END))
    assert end.result is RESULT.OK and end.reason is None
    assert world.content()["_Parts/situation.json"] == before


_OLD_FORM = {
    "state": "Absatz eins\n\n- a\n  - b",
    "points": [
        {"what": "[[Plan|Der Plan]]", "until": ""},
        {"what": "Abnahme\nNord", "until": "2026-12-01"},
        {"what": "Montage"},
    ],
}


def test_what_is_written_back_unchanged_keeps_its_old_value(world):
    """Per field and per list entry: blank lines, indentation, `|` and empty subfields stay as
    they were beside a change; the removed entry is the only one in the reason."""
    _filled_with_new_core(world, situation=_OLD_FORM)
    item = world.item(STEP.UPDATE)
    today = [z for z in _today(world, item) if z.startswith(("state: ", "points: "))]
    assert len(today) == 6
    lines = [z for z in today if "Abnahme" not in z]
    end = world.session(item, _text("=== situation", "points: Neu | 2027", *lines, END))
    assert end.result is RESULT.OK
    assert end.reason == "remove: points: Abnahme Nord · bis: 01.12.2026"
    plan, _, montage = _OLD_FORM["points"]
    assert world.was_read_parts().parts["situation"] == {
        "state": _OLD_FORM["state"],
        "points": [{"what": "Neu", "until": "2027"}, plan, montage],
    }


def test_change_in_one_field_leaves_the_others_byte_for_byte(world):
    _filled_with_new_core(world, situation=_OLD_FORM)
    item = world.item(STEP.UPDATE)
    points = [z for z in _today(world, item) if z.startswith("points: ")]
    before = world.content()["_Parts/situation.json"]
    end = world.session(item, _text("=== situation", "state: neu", *points, END))
    assert end.result is RESULT.OK and end.reason is None
    old, new = (json.dumps(text).encode("utf-8") for text in (_OLD_FORM["state"], "neu"))
    assert before.count(old) == 1
    assert world.content()["_Parts/situation.json"] == before.replace(old, new)


def test_damaged_list_keeps_the_old_values_of_its_entries(world):
    _filled_with_new_core(world, situation=_OLD_FORM)
    lines = ("points: Montage", "points: Neu", "points: x | bald")
    end = world.session(world.item(STEP.UPDATE), _text("=== situation", *lines, END))
    assert end.result is RESULT.OK and end.reason is None
    assert world.was_read_parts().parts["situation"] == {
        **_OLD_FORM,
        "points": [*_OLD_FORM["points"], {"what": "Neu"}],
    }


def _today(world: World, item: task_list.Item) -> list[str]:
    """The lines of the job of an update without its answer section, from a session that is not
    answered."""
    world.session(item, connector=world.connector(error_type=domain.AiErrorType.ENVIRONMENT))
    text, _, answer = world.jobs[-1].text.partition("\n## Answer\n")
    assert answer
    return text.splitlines()


_NEW_SITUATION = _blocks(situation={**SITUATION, "state": "new"})
_FAILED_UPDATE = {
    "no closing line": (_NEW_SITUATION, "no closing line"),
    "nothing readable in a block": (
        [*_NEW_SITUATION, "=== header", "condition: abgegeben", END],
        "header: nothing readable",
    ),
    "wrong head": ([*_NEW_SITUATION, "=== key_figurs", "location: Süd", END], "unusable head"),
    "part not allowed": (
        [*_NEW_SITUATION, "=== short_image", "description: Neu.", END],
        "unusable head",
    ),
    "part twice": ([*_NEW_SITUATION, *_NEW_SITUATION, END], "unusable head"),
    "first head forgotten": (["location: Süd", *_NEW_SITUATION, END], "unusable head"),
    "second paragraph without its field name": (
        ["=== situation", "state: new", "second paragraph", END],
        "situation: unreadable lines beside the changed state",
    ),
    "second paragraph looks like a head": (
        ["=== situation", "state: new", "**second paragraph**", END],
        "situation: unreadable lines beside the changed state",
    ),
    "head between two parts forgotten": (
        [*_NEW_SITUATION, "location: Süd", END],
        "outside of the blocks",
    ),
    "field after the closing line": ([*_NEW_SITUATION, END, "location: Süd"], "unusable head"),
    "fact on the line of the head": (
        [*_NEW_SITUATION, "=== header: open", END],
        "unusable head",
    ),
    "JSON": (
        ["=== situation", json.dumps(SITUATION, ensure_ascii=False), END],
        "situation: nothing readable",
    ),
    "no answer in lines": (["finished"], "no usable answer"),
}


@pytest.mark.parametrize(("lines", "in_reason"), _FAILED_UPDATE.values(), ids=_FAILED_UPDATE)
def test_update_that_may_lack_something_fails(world, caplog, lines, in_reason):
    """Otherwise the new documents would count as incorporated although something is missing."""
    _filled_with_new_core(world)
    beforehand = world.content()
    with caplog.at_level(logging.INFO):
        end = world.session(world.item(STEP.UPDATE), _text(*lines))
    assert end.result is RESULT.ERROR and in_reason in end.reason
    assert world.content() == beforehand
    assert STEP.UPDATE in world.steps()
    for content in ("abgegeben", "Süd", "Abnahme"):
        assert content not in end.reason and content not in caplog.text


def test_update_does_not_fill_a_missing_snippet(world):
    """A missing part is not asked for (the refill does that), the others
    are updated, no fault."""
    _filled_with_new_core(world, situation=None)
    new = {**KEY_FIGURES, "location": "Süd"}
    end = world.session(world.item(STEP.UPDATE), _writes(key_figures=new))
    assert end.result is RESULT.OK
    parts = world.was_read_parts().parts
    assert parts["situation"] is None and parts["key_figures"] == new
    assert "situation" not in world.jobs[0].text
    assert STEP.REFILL in world.steps()


def test_removed_field_drops_out_before_the_session(world):
    """A field the config no longer knows is not seen by the AI; the update
    goes through and publishes without the field."""
    _filled_with_new_core(world, key_figures={**KEY_FIGURES, "old_field": "weg damit"})
    end = world.session(world.item(STEP.UPDATE), _writes(key_figures={"location": "Süd"}))
    assert end.result is RESULT.OK
    assert "old_field" not in world.jobs[0].text and "weg damit" not in world.jobs[0].text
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
    assert "=== short_image" in text
    assert "No new core documents." in _extract(world)
    assert _texts(world) == {"core_texts/01.txt": "Vertrag über die Lieferung."}
    assert STEP.UPDATE not in world.steps()


def test_only_lines_that_correct_go_into_the_task_and_without_their_mark(world):
    world.dossier(filled=True)
    lines = (
        "- 2026-11-23 13:00 Muster: [b00000?] Der Termin ist wieder offen.",
        "- 2026-11-23 12:00 Muster: [c00000-] Die Schreibweise ist egal.",
        "- 2026-11-23 11:00 Muster: [a3f9c1] Es gelten 18.200 €.",
        "- 2026-11-23 10:00 Muster: [b00000] Es gilt der 10. Dezember.",
    )
    (world.folder / human_task.NOTES).write_text(
        "# Notizen\n\n## Änderungen an der Akte\n" + "\n".join(lines) + "\n", encoding="utf-8"
    )
    end = world.session(world.item(STEP.UPDATE), _writes(short_image={"description": "Neu."}))
    assert end.result is RESULT.OK
    text = world.jobs[0].text
    assert "- Der Termin ist wieder offen.\n- Es gelten 18.200 €.\n" in text
    assert not any(gone in text for gone in ("[a3f9c1", "[b00000", "egal", "10. Dezember"))
    assert STEP.UPDATE not in world.steps()


def test_reopened_under_another_id_takes_the_older_line_out_of_the_task(world):
    world.dossier(filled=True)
    found = findings.Finding(
        id="a3f9c1",
        also=("b00000",),
        kind=findings.UNCLEAR,
        subject="Delivery",
        places=(findings.Place(checksum="", rel_path=CONTRACT, date="", value="soon"),),
        what="",
        found_by="key_facts",
        found_on="2026-11-20",
    )
    world.parts(**{dossier_parts.FINDINGS: findings.dump([found])})
    (world.folder / human_task.NOTES).write_text(
        "# Notizen\n\n## Änderungen an der Akte\n"
        "- 2026-11-23 13:00 Muster: [a3f9c1?] Der Termin ist wieder offen.\n"
        "- 2026-11-23 10:00 Muster: [b00000] Es gilt der 10. Dezember.\n",
        encoding="utf-8",
    )
    world.session(world.item(STEP.UPDATE), _writes(short_image={"description": "Neu."}))
    text = world.jobs[0].text
    assert "- Der Termin ist wieder offen.\n" in text and "10. Dezember" not in text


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


# --- Contradictions ----------------------------------------------------------------------------

_SUM = "contradiction: Sum | 1 | 18.200 € | 2 | 18.900 € | The sums differ."


def _findings(world: World) -> tuple[findings.Finding, ...]:
    parts = dossier_parts.read(world.folder, [dossier_parts.FINDINGS]).parts
    return findings.load(parts[dossier_parts.FINDINGS])


def test_update_can_name_an_incorporated_document(world):
    """Document 1 stands in the job only under "Further core documents"."""
    _filled_with_new_core(world)
    end = world.session(world.item(STEP.UPDATE), _text(*_NEW_SITUATION, "=== findings", _SUM, END))
    assert end.result is RESULT.OK
    assert world.was_read_parts().parts["situation"]["state"] == "new"
    [found] = _findings(world)
    assert found.places == (
        findings.Place(
            checksum=world.total(CONTRACT),
            rel_path=CONTRACT,
            date=CHANGE.date().isoformat(),
            value="18.200 €",
        ),
        findings.Place(
            checksum=world.total(JOB),
            rel_path=JOB,
            date=NEW.date().isoformat(),
            value="18.900 €",
        ),
    )
    assert (found.found_by, found.found_on) == ("update", NIGHT.date().isoformat())


def test_initial_fill_enters_findings(world):
    world.dossier()
    line = "unclear: Delivery | 1 | soon | Day or week."
    end = world.session(
        world.item(STEP.INITIAL_FILL), _text(*_blocks(**ALL), "=== findings", line, END)
    )
    assert end.result is RESULT.OK
    [found] = _findings(world)
    assert (found.kind, found.subject, found.found_by) == ("unclear", "Delivery", "initial_fill")
    assert world.was_read_parts().parts == ALL


_BROKEN_FINDINGS = {
    "nothing readable": (["=== findings", "Vertrag und Auftrag", "| 3 |", END], 0),
    "unknown number": (["=== findings", _SUM.replace("| 2 |", "| 7 |"), END], 0),
    "head missing": ([_SUM, END], 1),
    "head missing and broke off": ([_SUM, "unclear: Delivery | 1 | so"], 1),
    "mistyped head without content": (["=== finding", "ein Satz", END], 0),
    "mistyped head": (["=== finding", _SUM, END], 1),
    "other name": (["=== contradictions", _SUM, END], 1),
    "bold name": (["**Findings:**", _SUM, END], 1),
    "heading inside": (["=== findings", "### Money", _SUM, END], 1),
    "head twice": (["=== findings", _SUM, "=== findings", "ein Satz", END], 1),
    "fact on the line of the head": ([f"=== findings: {_SUM}", END], 1),
    "broke off in the second line": (["=== findings", _SUM, "unclear: Delivery | 1 | so"], 1),
    "broke off in the only line": (["=== findings", "contradiction: Sum | 1 | 18.2"], 0),
    "broke off behind the head": (["=== findings"], 0),
}


@pytest.mark.parametrize(("lines", "count"), _BROKEN_FINDINGS.values(), ids=_BROKEN_FINDINGS)
def test_unreadable_findings_do_not_hold_up_the_update(world, caplog, lines, count):
    _filled_with_new_core(world)
    with caplog.at_level(logging.INFO):
        end = world.session(world.item(STEP.UPDATE), _text(*_NEW_SITUATION, *lines))
    assert end.result is RESULT.OK
    was_read = world.was_read_parts()
    assert was_read.parts == {**ALL, "situation": {**SITUATION, "state": "new"}}
    assert was_read.state["base"] == sorted(world.cores())
    assert len(_findings(world)) == count
    assert "18.2" not in caplog.text and "ein Satz" not in caplog.text


def test_unreadable_findings_are_one_line_in_the_log(world, caplog):
    _filled_with_new_core(world)
    lines = ["=== findings", "ein Satz", _SUM.replace("| 2 |", "| 7 |"), _SUM, END]
    world.session(world.item(STEP.UPDATE), _text(*lines))
    [message] = [r.getMessage() for r in caplog.records if "discarded" in r.getMessage()]
    assert "2 line(s)" in message


_LOST_BESIDE_FINDINGS = {
    "head of a part behind it forgotten": ["=== findings", _SUM, "location: Süd", END],
    "head of a part behind it mistyped": ["=== findings", _SUM, "=== key_figurs", "x", END],
    "fact on an unusable head before it": ["=== location: Süd", _SUM, END],
    "broke off in a part behind it": ["=== findings", _SUM, "=== header", "condition: open"],
}


@pytest.mark.parametrize("lines", _LOST_BESIDE_FINDINGS.values(), ids=_LOST_BESIDE_FINDINGS)
def test_facts_lost_beside_the_findings_still_fail_the_update(world, lines):
    _filled_with_new_core(world)
    beforehand = world.content()
    end = world.session(world.item(STEP.UPDATE), _text(*_NEW_SITUATION, *lines))
    assert end.result is RESULT.ERROR
    assert world.content() == beforehand


def test_update_that_broke_off_in_findings_without_a_part_before_fails(world):
    """Whether parts were still to come cannot be told."""
    _filled_with_new_core(world)
    end = world.session(world.item(STEP.UPDATE), _text("=== findings", _SUM))
    assert end.result is RESULT.ERROR and "no closing line" in end.reason
    assert not _findings(world)


def test_initial_fill_that_broke_off_in_the_findings_is_whole(world):
    world.dossier()
    lines = [*_blocks(**ALL), "=== findings", "unclear: Delivery | 1 | so"]
    assert world.session(world.item(STEP.INITIAL_FILL), _text(*lines)).result is RESULT.OK
    assert world.was_read_parts().parts == ALL


def test_finding_entered_during_the_session_survives(world):
    _filled_with_new_core(world)
    other = findings.Finding(
        id="a3f9c1",
        kind=findings.UNCLEAR,
        subject="Other",
        places=(findings.Place(checksum="", rel_path="z.txt", date="", value="soon"),),
        what="",
        found_by="workplace",
        found_on="2026-11-23",
    )

    def writer(_dossier: Path) -> str:
        world.parts(**{dossier_parts.FINDINGS: findings.dump([other])})
        return "\n".join(["=== findings", _SUM, END])

    end = world.session(world.item(STEP.UPDATE), writer)
    assert end.result is RESULT.OK
    assert [f.subject for f in _findings(world)] == ["Other", "Sum"]
    shape = page_shape.shape(world.round)
    assert "findings.json" not in dossier_session.protected_names(shape)


@pytest.mark.parametrize(
    ("date", "field"), [("2026-01-02", "resolved"), ("", "touched")], ids=["newer", "no date"]
)
def test_known_finding_stands_in_the_job_and_can_be_resolved(world, date, field):
    _filled_with_new_core(world)
    found = findings.Finding(
        id="a3f9c1",
        kind=findings.UNCLEAR,
        subject="Delivery",
        places=(findings.Place(checksum="", rel_path=CONTRACT, date=date, value="soon"),),
        what="",
        found_by="key_facts",
        found_on="2026-11-20",
    )
    world.parts(**{dossier_parts.FINDINGS: findings.dump([found])})
    lines = ["=== findings", "resolved: a3f9c1 | 2 | Names the day.", END]
    world.session(world.item(STEP.UPDATE), _text(*lines))
    where = f"{CONTRACT}, {date}" if date else CONTRACT
    assert f"- a3f9c1 — open — Delivery: soon ({where})" in world.jobs[0].text
    how = findings.Resolved(rel_path=JOB, reason="Names the day.", on="2026-11-23")
    assert _findings(world) == (dataclasses.replace(found, **{field: how}),)


def test_refill_asks_for_no_findings(world):
    _filled_with_new_core(world, situation=None)
    world.session(world.item(STEP.REFILL), _writes(situation=SITUATION))
    assert "findings" not in world.jobs[0].text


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
    assert "=== situation" in world.jobs[0].text and "key_figures" not in world.jobs[0].text


def test_refill_without_one_of_the_parts_takes_the_others(world):
    world.dossier(filled=True, parts={"key_figures": None, "situation": None})
    base = world.was_read_parts().state["base"]
    end = world.session(world.item(STEP.REFILL), _writes(situation=SITUATION))
    assert end.result is RESULT.OK
    was_read = world.was_read_parts()
    assert was_read.parts["situation"] == SITUATION and was_read.parts["key_figures"] is None
    assert was_read.state["base"] == base
    assert world.item(STEP.REFILL).parts == ("key_figures",)


def test_refill_without_the_closing_line_lacks_the_last_part(world):
    world.dossier(filled=True, parts={"key_figures": None, "situation": None})
    lines = _blocks(key_figures=KEY_FIGURES, situation=SITUATION)
    end = world.session(world.item(STEP.REFILL), _text(*lines))
    assert end.result is RESULT.OK
    parts = world.was_read_parts().parts
    assert parts["key_figures"] == KEY_FIGURES and parts["situation"] is None
    assert world.item(STEP.REFILL).parts == ("situation",)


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
    assert "=== header" in world.jobs[0].text


def test_refill_with_invalid_head_is_fault_old_head_stays(world):
    world.dossier(filled=True, parts={"header": {"condition": "abgegeben"}})
    beforehand = world.content()
    end = world.session(world.item(STEP.REFILL), _writes(header={"condition": "finished"}))
    assert end.result is RESULT.ERROR
    assert "header: nothing readable" in end.reason and "finished" not in end.reason
    assert world.content() == beforehand


def test_refill_with_empty_part_is_ok(world):
    world.dossier(filled=True, parts={"situation": None})
    end = world.session(world.item(STEP.REFILL), _writes(situation={}))
    assert end.result is RESULT.OK
    assert world.was_read_parts().parts["situation"] == {}
    assert STEP.REFILL not in world.steps()


def test_refill_replaces_noted_parts_and_takes_them_off_the_note(world):
    """What was delivered is replaced as a whole; what was not keeps its content and its note."""
    world.dossier(filled=True)
    world.state(rewrite=["header", "situation", "gone"])
    item = world.item(STEP.REFILL)
    assert item.parts == ("situation", "header")

    assert world.session(item, _writes(situation={"state": "neu"})).result is RESULT.OK
    was_read = world.was_read_parts()
    assert was_read.parts["situation"] == {"state": "neu"}
    assert was_read.parts["header"] == HEADER
    assert was_read.state["rewrite"] == ["header", "gone"]

    item = world.item(STEP.REFILL)
    assert item.parts == ("header",)
    assert world.session(item, _writes(header={"condition": "done"}), run="ki_runde-2").result is (
        RESULT.OK
    )
    assert world.was_read_parts().state["rewrite"] == ["gone"]
    assert STEP.REFILL not in world.steps()


def test_refill_that_cannot_be_stored_leaves_part_and_note(world, monkeypatch):
    world.dossier(filled=True)
    world.state(rewrite=["situation"])
    item = world.item(STEP.REFILL)
    beforehand = world.content()
    real = dossier_parts._store

    def store(path: Path, data: bytes | None) -> None:
        if path.name == dossier_parts.STATE:
            raise OSError("Platte voll")
        real(path, data)

    monkeypatch.setattr(dossier_parts, "_store", store)
    with pytest.raises(OSError, match="Platte voll"):
        world.session(item, _writes(situation={"state": "neu"}))
    monkeypatch.undo()
    assert world.content() == beforehand


OLD_SITUATION = {
    "state": "läuft",
    "old_state": "wartet auf Freigabe",
    "points": [{"what": "Abnahme", "until": "2026-12-01"}],
    "contacts": [{"who": "Einkauf", "since": "2026-11-01"}],
}


@pytest.mark.parametrize("fits", [False, True])
def test_refill_shows_the_old_content_only_if_a_core_document_is_left_out(
    tmp_path, fake_clock, caplog, fits
):
    """Also the fields the config no longer knows: a renamed one has its value there."""
    world = _world(tmp_path, fake_clock, {"ai": {"core_document_max_kb": 2 if fits else 1}})
    try:
        world.dossier(
            {CONTRACT: "V" * 700, JOB: "A" * 700}, filled=True, parts={"situation": OLD_SITUATION}
        )
        world.state(rewrite=["situation"])
        with caplog.at_level(logging.INFO):
            end = world.session(world.item(STEP.REFILL), _writes(situation={"state": "neu"}))
        assert end.result is RESULT.OK
        [job] = world.jobs
        old = (
            "state: läuft",
            "points: Abnahme | 2026-12-01",
            "old_state: wartet auf Freigabe",
            "contacts: who: Einkauf; since: 2026-11-01",
            "still correct",
        )
        assert [text in job.text for text in old] == [not fits] * len(old)
        assert "Lieferung" not in job.text  # the other parts are not shown
        assert world.was_read_parts().parts["situation"] == {"state": "neu"}
        # What went all the same stands in the log, as for the update.
        dropped = "fields the config does not know are dropped: old_state, contacts"
        assert (dropped in caplog.text) is not fits
        assert (end.reason is None) is fits
        assert fits or ("Abnahme" in end.reason and end.reason in caplog.text)
    finally:
        ledger.close(world.book)


def test_refill_shows_old_content_that_no_longer_fits(tmp_path, fake_clock):
    world = _world(tmp_path, fake_clock, {"ai": {"core_document_max_kb": 1}})
    try:
        world.dossier(
            {CONTRACT: "V" * 700, JOB: "A" * 700},
            filled=True,
            parts={"situation": {"state": ["läuft", "ruht"], "points": "Abnahme"}},
        )
        end = world.session(world.item(STEP.REFILL), _writes(situation=SITUATION))
        assert end.result is RESULT.OK
        assert "state: läuft\nstate: ruht\npoints: Abnahme\n" in world.jobs[0].text
    finally:
        ledger.close(world.book)


@pytest.fixture
def long_dossier(tmp_path, fake_clock):
    """Not all core documents fit into the extract; the part is noted for the refill."""
    world = _world(tmp_path, fake_clock, {"ai": {"core_document_max_kb": 1}})
    world.dossier({CONTRACT: "V" * 700, JOB: "A" * 700}, filled=True)
    world.state(rewrite=["situation"])
    yield world
    ledger.close(world.book)


EMPTY = ["=== situation"]
DAMAGED = ["=== situation", "state: neu", "points: Abnahme | 1.12.2026", "old_state: wartet"]


@pytest.mark.parametrize("lines", [EMPTY, [*EMPTY, "state:"], DAMAGED])
def test_refill_of_a_long_dossier_keeps_the_old_text_if_the_new_one_is_empty_or_damaged(
    long_dossier, lines
):
    """The AI has not read everything: such a part counts as not delivered. After two attempts the
    step is given up, with the old text and the note."""
    world = long_dossier
    for run in ("ki_runde-1", "ki_runde-2"):
        end = world.session(world.item(STEP.REFILL), _text(*lines, END), run=run)
        assert end.result is RESULT.ERROR and "situation: " in end.reason
        assert end.abandon is (run == "ki_runde-2")
        was_read = world.was_read_parts()
        assert was_read.parts["situation"] == SITUATION
        assert was_read.state["rewrite"] == ["situation"]
    assert "Nicht möglich" in was_read.edit
    assert STEP.REFILL not in world.steps()


def test_refill_of_a_long_dossier_takes_the_whole_parts_beside_a_damaged_one(long_dossier, caplog):
    world = long_dossier
    world.state(rewrite=["situation", "key_figures"])
    new = {"location": "Süd", "performance": ["Lieferung"]}
    end = world.session(world.item(STEP.REFILL), _text(*_blocks(key_figures=new), *DAMAGED, END))
    assert end.result is RESULT.OK
    was_read = world.was_read_parts()
    assert was_read.parts["key_figures"] == new and was_read.parts["situation"] == SITUATION
    assert was_read.state["rewrite"] == ["situation"]
    assert "the old content stays: situation" in caplog.text
    assert world.item(STEP.REFILL).parts == ("situation",)


def test_refill_shows_the_old_content_if_a_document_of_the_basis_is_gone(world):
    """What came from it stands nowhere else any more."""
    world.dossier(filled=True)
    world.state(rewrite=["situation"])
    world.files.pop(CONTRACT)
    world.manifest_write()
    end = world.session(world.item(STEP.REFILL), _text(*EMPTY, END))
    assert "points: Abnahme | 2026-12-01" in world.jobs[0].text
    assert end.result is RESULT.ERROR
    was_read = world.was_read_parts()
    assert was_read.parts["situation"] == SITUATION
    assert was_read.state["rewrite"] == ["situation"]


def test_program_that_ends_between_part_and_state_refills_once_more(world, monkeypatch):
    """The state is written last: the new text is there, its note still stands."""
    world.dossier(filled=True)
    world.state(rewrite=["situation"])
    real = dossier_parts._store
    on_disk: dict[str, bytes] = {}

    def store(path: Path, data: bytes | None) -> None:
        if path.name == dossier_parts.STATE:
            on_disk.update(world.content())
        real(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(dossier_parts, "_store", store)
        world.session(world.item(STEP.REFILL), _writes(situation={"state": "neu"}))
    for name, data in on_disk.items():
        (world.folder / name).write_bytes(data)

    was_read = world.was_read_parts()
    assert was_read.parts["situation"] == {"state": "neu"}
    assert was_read.state["rewrite"] == ["situation"]
    end = world.session(world.item(STEP.REFILL), _writes(situation=SITUATION), run="ki_runde-2")
    assert end.result is RESULT.OK
    assert world.was_read_parts().parts["situation"] == SITUATION
    assert world.was_read_parts().state["rewrite"] == []
    assert STEP.REFILL not in world.steps()


def test_update_keeps_unknown_fields_of_a_noted_part_for_the_refill(tmp_path, fake_clock):
    """In the same night the update comes first: the value of a renamed field is still there for
    the refill, also in a changed entry."""
    world = _world(tmp_path, fake_clock, {"ai": {"core_document_max_kb": 1}})
    try:
        entry = {"what": "Abnahme", "until": "2026-12-01", "who": "Einkauf"}
        old = {"state": "läuft", "old_state": "wartet auf Freigabe", "points": [entry]}
        world.dossier({CONTRACT: "V" * 700}, filled=True, parts={"situation": old})
        world.file(JOB, "A" * 700, date=NEW)
        world.ingest(new=True)
        world.state(rewrite=["situation"])
        new = {"state": "neu", "points": [{"what": "Abnahme", "until": "2026-12-08"}]}
        end = world.session(world.item(STEP.UPDATE), _writes(situation=new))
        assert end.result is RESULT.OK
        was_read = world.was_read_parts()
        assert was_read.parts["situation"] == {
            "state": "neu",
            "old_state": "wartet auf Freigabe",
            "points": [{"what": "Abnahme", "until": "2026-12-08", "who": "Einkauf"}],
        }
        assert was_read.state["rewrite"] == ["situation"]

        world.session(world.item(STEP.REFILL), _writes(situation=SITUATION), run="ki_runde-2")
        assert "old_state: wartet auf Freigabe" in world.jobs[-1].text
        assert "who: Einkauf" in world.jobs[-1].text
        assert world.was_read_parts().parts["situation"] == SITUATION
        assert world.was_read_parts().state["rewrite"] == []
    finally:
        ledger.close(world.book)


def test_update_drops_unknown_fields_of_a_part_that_is_not_noted(world):
    old = {**SITUATION, "old_state": "wartet"}
    _filled_with_new_core(world, situation=old)
    world.session(world.item(STEP.UPDATE), _writes(situation={"state": "neu"}))
    assert world.was_read_parts().parts["situation"] == {**SITUATION, "state": "neu"}


@pytest.mark.parametrize("noted", [["situation"], None])
def test_session_that_changes_the_note_is_reset(world, noted):
    world.dossier(filled=True, parts={"key_figures": None})
    if noted:
        world.state(rewrite=noted)

    def writer(dossier: Path) -> str:
        world.state(rewrite=["short_image"] if noted is None else [])
        return _writes(key_figures=KEY_FIGURES, situation=SITUATION)(dossier)

    end = world.session(world.item(STEP.REFILL), writer)
    assert end.result is RESULT.ERROR
    assert end.reason == dossier_session.WRITE_IN_DOSSIER
    assert world.was_read_parts().state["rewrite"] == noted


# --- Unusable results --------------------------------------------------------------------------


def _only_then(world: World) -> task_list.Item:
    world.dossier()
    return world.item(STEP.INITIAL_FILL)


@pytest.mark.parametrize(
    ("scenario", "in_reason"),
    [
        ("no_answer_in_lines", "no usable answer"),
        ("only_the_closing_line", "situation: missing"),
        ("only_a_part_cut_off", "key_figures: missing"),
        ("nothing_readable", "header: nothing readable"),
        ("ai_notifies_error", "preset"),
        ("refill_without_part", "situation: missing"),
        ("refill_only_the_closing_line", "situation: missing"),
    ],
)
def test_unusable_result_is_fault_dossier_unchanged(world, scenario, in_reason):
    """No part delivered at all: fault with reason, the dossier byte-identical, the copy gone."""
    if scenario.startswith("refill"):
        world.dossier(filled=True, parts={"situation": None})
        item = world.item(STEP.REFILL)
        other = _writes(key_figures={"location": "Süd"})
        connector = world.connector(other if scenario == "refill_without_part" else _nothing)
    else:
        item = _only_then(world)
        if scenario == "no_answer_in_lines":
            connector = world.connector(_text("finished"))
        elif scenario == "only_the_closing_line":
            connector = world.connector(_nothing)
        elif scenario == "only_a_part_cut_off":
            connector = world.connector(_text(*_blocks(key_figures=KEY_FIGURES)))
        elif scenario == "nothing_readable":
            connector = world.connector(_writes(header={"condition": "abgegeben"}))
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


def test_term_outside_the_value_list_is_never_taken_over(world, caplog):
    """It drops out alone; the header, of which nothing remains, is refilled."""
    item = _only_then(world)
    with caplog.at_level(logging.INFO):
        end = world.session(item, _writes(**{**ALL, "header": {"condition": "abgegeben"}}))
    assert end.result is RESULT.OK
    assert dict(world.was_read_parts().parts) == {**ALL, "header": None}
    assert world.item(STEP.REFILL).parts == ("header",)
    assert "1 unreadable line(s) or term(s)" in caplog.text and "abgegeben" not in caplog.text


@pytest.mark.parametrize("fence", ["```", "```text"])
def test_bom_and_code_fence_do_not_disturb(world, fence):
    item = _only_then(world)
    end = world.session(item, _text("\ufeff" + fence, *_blocks(**ALL), END, "```"))
    assert end.result is RESULT.OK
    assert dict(world.was_read_parts().parts) == ALL


def test_code_fence_in_update_does_not_disturb(world):
    _filled_with_new_core(world)
    new = {**SITUATION, "state": "new"}
    end = world.session(world.item(STEP.UPDATE), _text("```", *_blocks(situation=new), END, "```"))
    assert end.result is RESULT.OK
    assert world.was_read_parts().parts["situation"] == new


def test_foreign_field_drops_out_alone(world, caplog):
    item = _only_then(world)
    with caplog.at_level(logging.INFO):
        end = world.session(
            item, _writes(**{**ALL, "key_figures": {**KEY_FIGURES, "wetter": "kalt"}})
        )
    assert end.result is RESULT.OK
    assert dict(world.was_read_parts().parts) == ALL
    assert "1 unreadable line(s)" in caplog.text and "kalt" not in caplog.text


def test_invalid_head_in_update_fails(world):
    _filled_with_new_core(world)
    beforehand = world.content()
    end = world.session(
        world.item(STEP.UPDATE),
        _writes(header={"condition": "abgegeben"}, situation={**SITUATION, "state": "new"}),
    )
    assert end.result is RESULT.ERROR
    assert "header: nothing readable" in end.reason and "abgegeben" not in end.reason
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
    """Ctrl+C in the middle of the session with a file in the real dossier: the
    dossier stays byte-identical, the copy is gone, the abort goes on."""
    _filled_with_new_core(world)
    beforehand = world.content()

    def abort(dossier: Path) -> str:
        assert world.copy.exists()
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

    def writer(dossier: Path) -> str:
        (dossier_parts.parts_folder(dossier) / "key_figures.json").write_text(
            json.dumps({"location": "Süd"}), encoding="utf-8"
        )
        return _writes(situation={**SITUATION, "state": "new"})(dossier)

    end = world.session(world.item(STEP.UPDATE), writer)
    assert end.result is RESULT.ERROR
    assert end.reason == dossier_session.WRITE_IN_DOSSIER
    assert world.content() == beforehand


def test_new_file_in_real_dossier_is_removed(world):
    item = _only_then(world)
    beforehand = world.content()

    def writer(dossier: Path) -> str:
        (dossier_parts.parts_folder(dossier) / "situation.json").write_text("{}", encoding="utf-8")
        return _writes(**ALL)(dossier)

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

    def writer(dossier: Path) -> str:
        further.write_text(entry, encoding="utf-8")
        return _writes(**ALL)(dossier)

    end = world.session(item, writer)
    assert end.result is RESULT.OK
    assert further.read_text(encoding="utf-8") == entry


def test_session_destroys_the_state_it_stays_intact(world):
    item = _only_then(world)
    beforehand = world.was_read_parts().state

    def writer(dossier: Path) -> str:
        (dossier_parts.parts_folder(dossier) / dossier_parts.STATE).write_text(
            "{}", encoding="utf-8"
        )
        return _writes(**ALL)(dossier)

    end = world.session(item, writer)
    assert end.result is RESULT.ERROR
    state = world.was_read_parts().state
    assert state is not None
    for field in ("type", "num", "name", "folder_path"):
        assert state[field] == beforehand[field]


def test_session_sets_only_the_basis_it_is_reset(world):
    """The basis comes back (not filled), the document count of the import stays."""
    item = _only_then(world)

    def writer(dossier: Path) -> str:
        world.state(base=[world.total(CONTRACT)])
        world.state(count_documents=7)  # the import in between
        return _writes(**ALL)(dossier)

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
    """The section of the core documents in the first job."""
    return world.jobs[0].text.split("\n## Core documents\n")[1].split("\n## Parts\n")[0]


def _texts(world: World) -> dict[str, str]:
    return {name: data.decode("utf-8") for name, data in world.copies[0].items()}


def test_every_included_beginning_is_in_the_job_text(tmp_path, fake_clock):
    """Numbered by rank; beside the beginning the places of the keywords further back."""
    facts = {"keywords": ["Kündigung"]}
    world = _world(tmp_path, fake_clock, {"features": {"facts": facts}})
    long = "a" * 30_000 + " Die Kündigung ist bis Mai möglich. " + "b" * 5000
    try:
        world.dossier({CONTRACT: long, JOB: "Nachtrag."})
        world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
    finally:
        ledger.close(world.book)
    first, second = _extract(world).split("### Document ")[1:]
    day = CHANGE.date().isoformat()
    assert first.startswith(f"1 — {day} — Vertrag 4711.txt\nSource: {CONTRACT} · Whole text: ")
    assert long[: document_rule.BEGINNING_CHAR] in first
    assert "\n[Kündigung] … " in first and "Die Kündigung ist bis Mai möglich." in first
    assert second.startswith(f"2 — {day} — Auftrag Nachtrag.txt\n")
    assert "Complete below.\n\nNachtrag.\n" in second
    assert _texts(world) == {"core_texts/01.txt": long}


@pytest.mark.parametrize(
    ("values", "cut"),
    [
        ({}, "a" * 200 + "Frist" + "b" * 600),
        (
            {"core_passage_before_char": 10, "core_passage_after_char": 30},
            "a" * 10 + "Frist" + "b" * 30,
        ),
        ({"core_passages_char": 0}, None),
    ],
)
def test_places_in_the_job_follow_the_settings(tmp_path, fake_clock, values, cut):
    """`passages_char` is for the facts of other documents only."""
    facts = {"keywords": ["Frist"], "passages_char": 0, **values}
    world = _world(tmp_path, fake_clock, {"features": {"facts": facts}})
    try:
        world.dossier({CONTRACT: "a" * 10_000 + "Frist" + "b" * 10_000})
        world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
    finally:
        ledger.close(world.book)
    extract = _extract(world)
    if cut is None:
        assert "Frist" not in extract
    else:
        assert f"[Frist] … {cut} …" in extract


def test_update_lists_the_incorporated_documents_with_their_number(world):
    """The number is the rank among all core documents, also of the one that is new."""
    _filled_with_new_core(world)
    world.session(world.item(STEP.UPDATE), _nothing)
    extract = _extract(world)
    assert f"### Document 2 — {NEW.date().isoformat()} — Auftrag Nachtrag.txt" in extract
    _, _, further = extract.partition("### Further core documents")
    assert f"- Document 1 — {CHANGE.date().isoformat()} — Vertrag 4711.txt" in further
    assert "Document 2" not in further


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
    assert "From: kunde@example.org" in extract and "Subject: Auftrag Lieferung" in extract
    assert "Bitte liefern Sie bis Freitag." in extract
    assert "Auftrag leer.eml" not in extract
    assert world.was_read_parts().state["base"] == [total]


def test_missing_text_starts_no_session(world):
    """Left out, the document would not get into the base and be due again after every session."""
    world.dossier()
    item = world.item(STEP.INITIAL_FILL)
    entry = f"{world.total(CONTRACT)}{text_cache.EXTENSION}"
    (world.work_dir / text_cache.FOLDER / entry).write_bytes(b"")  # invalid counts as missing
    with pytest.raises(FileNotFoundError):
        world.session(item, _writes(**ALL))
    assert world.jobs == [] and world.attempts() == []
    assert not dossier_parts.is_filled(world.was_read_parts().state)


def test_core_documents_bring_their_beginning(world):
    text = "a" * document_rule.BEGINNING_CHAR + "Ende"
    world.dossier({"Auftrag/Auftrag.txt": text})
    world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
    extract = _extract(world)
    assert text.removesuffix("Ende") in extract and "aEnde" not in extract


@pytest.mark.parametrize(
    "number", ["1.250.000,00", "1 250 000", "1\u00a0250\u00a0000", "12.03.2024"]
)
def test_beginning_and_place_of_a_core_document_cut_no_number(number):
    room = word_places.Room(before=200, after=600, at_most=10_000)
    for shift in range(len(number) + 1):
        head = "a" * (document_rule.BEGINNING_CHAR - 1 - shift)
        core = dossier_session._Core(
            number=1,
            checksum="c",
            date=CHANGE,
            rel_path=CONTRACT,
            text=f"{head} {number} Frist {'b' * 5000}",
        )
        document = dossier_session._core_document(core, ["Frist"], room, new=True)
        whole = shift == len(number)
        assert document.beginning == (f"{head} {number}" if whole else f"{head} ")
        [(word, place)] = document.places
        assert word == "Frist" and place.startswith(" Frist" if whole else f"{number} Frist")


def test_whole_text_from_archive_and_mail_lies_in_the_copy_until_the_end(world):
    whole = "a" * 100_000 + "Ende"
    world.dossier({PHOTO: None})
    world.file("Paket.zip › Unterlagen/Vertrag 4711.txt", whole, archive="Paket.zip")
    mail = {"sender": "kunde@example.org"}
    world.file("Auftrag/Auftrag.eml", whole + " Mail", entry=mail)
    end = world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
    assert end.result is RESULT.OK
    texts = _texts(world)
    assert sorted(texts) == ["core_texts/01.txt", "core_texts/02.txt"]
    assert sorted(texts.values()) == sorted([whole, f"From: kunde@example.org\n\n{whole} Mail"])
    extract = _extract(world)
    assert "Ende" not in extract
    for name, text in texts.items():
        assert f"Whole text: `{name}` ({len(text)} characters)" in extract
    assert "`core_texts`" in world.jobs[0].text
    # The extract counts, the whole texts do not.
    assert 8 < world.jobs[0].size_kb < 20
    assert not world.copy.exists()


def test_empty_term_list_no_core_documents(tmp_path, fake_clock):
    world = _world(tmp_path, fake_clock, {"read": {"core_documents": []}})
    try:
        world.dossier()
        world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
        extract = _extract(world)
        assert "No document of the dossier is a core document." in extract
        assert "Vertrag über" not in extract
        assert world.was_read_parts().state["base"] == []
    finally:
        ledger.close(world.book)


def test_whole_texts_of_all_not_complete_documents_lie_beside(tmp_path, fake_clock, caplog):
    """What does not fit is only named, in the job and in the log."""
    world = _world(tmp_path, fake_clock, {"ai": {"core_document_max_kb": 1}})
    try:
        world.dossier({CONTRACT: "V" * 700, JOB: "A" * 700})
        with caplog.at_level(logging.INFO):
            world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
        extract = _extract(world)
        include, _, remainder = extract.partition("### Further core documents")
        assert "V" * 700 in include and "A" * 700 not in extract
        assert "- Document 2 — " in remainder and "Auftrag Nachtrag.txt" in remainder
        assert _texts(world) == {"core_texts/02.txt": "A" * 700}
        assert "not included (over 1 KB): Auftrag Nachtrag.txt" in caplog.text
    finally:
        ledger.close(world.book)


def test_document_over_the_limit_goes_in_alone(tmp_path, fake_clock):
    """The first one always goes in, so that every session gets ahead."""
    world = _world(tmp_path, fake_clock, {"ai": {"core_document_max_kb": 1}})
    try:
        world.dossier({CONTRACT: "V" * 2000, JOB: "Kleiner Nachtrag."})
        world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL))
        include, _, remainder = _extract(world).partition("### Further core documents")
        assert "V" * 2000 in include and "Kleiner Nachtrag." not in include
        assert "Auftrag Nachtrag.txt" in remainder
    finally:
        ledger.close(world.book)


# --- Incorporated is only what stood in the job ------------------------------------------------

LETTERS = {
    CONTRACT: "V" * 700,
    "Auftrag/Auftrag 1.txt": "A" * 700,
    "Auftrag/Auftrag 2.txt": "B" * 700,
}


@pytest.fixture
def limited(tmp_path, fake_clock):
    """Builds the world with this limit for the core documents."""
    built: list[World] = []

    def build(max_kb: int) -> World:
        built.append(_world(tmp_path, fake_clock, {"ai": {"core_document_max_kb": max_kb}}))
        return built[-1]

    yield build
    for world in built:
        ledger.close(world.book)


def _until_nothing_is_due(world: World, refill: Writer = _nothing) -> list[domain.AiStep]:
    """One session per round, always the first of the list; the steps in their order."""
    answers = {STEP.INITIAL_FILL: _writes(**ALL), STEP.UPDATE: _nothing, STEP.REFILL: refill}
    steps: list[domain.AiStep] = []
    while items := world.items().item:
        assert len(steps) < 12, "no end"
        step = items[0].step
        run = f"ki_runde-{len(steps)}"
        assert world.session(items[0], answers[step], run=run).result is RESULT.OK
        steps.append(step)
    return steps


def test_document_that_did_not_fit_stays_due(limited):
    world = limited(2)
    world.dossier(LETTERS)
    first, second, third = world.cores()
    assert world.session(world.item(STEP.INITIAL_FILL), _writes(**ALL)).result is RESULT.OK
    state = world.was_read_parts().state
    assert state["base"] == sorted([first, second])
    assert state["incorporated_until"] == WAS_READ.date().isoformat()
    assert state["still_not_incorporated"] == CHANGE.date().isoformat()
    page = dossier_sheets.page(world.folder).read_text(encoding="utf-8")
    assert f"still_not_incorporated: {CHANGE.date().isoformat()}" in page
    assert world.item(STEP.UPDATE).core_documents == (third,)

    assert world.session(world.item(STEP.UPDATE), _nothing, run=RUN_2).result is RESULT.OK
    state = world.was_read_parts().state
    assert state["base"] == sorted([first, second, third])
    assert state["still_not_incorporated"] is None
    assert world.steps() == []


@pytest.mark.parametrize("large", range(4))
def test_sessions_reach_the_end_even_with_the_smallest_limit(limited, large):
    """One document per session, also one that alone is over the limit, wherever it stands."""
    world = limited(1)
    names = [CONTRACT, *(f"Auftrag/Auftrag {n}.txt" for n in range(1, 4))]
    letters = "VABC"
    world.dossier(
        {name: letters[n] * (5000 if n == large else 700) for n, name in enumerate(names)}
    )
    assert _until_nothing_is_due(world) == [STEP.INITIAL_FILL, *[STEP.UPDATE] * 3]
    state = world.was_read_parts().state
    assert state["base"] == sorted(world.cores())
    assert state["still_not_incorporated"] is None
    for job, letter in zip(world.jobs, letters, strict=True):
        assert [other for other in letters if other * 700 in job.text] == [letter]


def test_refill_gives_back_what_it_did_not_see(limited):
    """What it did not see leaves the basis, nothing else changes there: a document that is gone
    stays in it, a new one that the refill saw does not get into it."""
    world = limited(2)
    world.dossier(LETTERS, filled=True, parts={"situation": None})
    first, second, third = world.cores()
    world.state(base=sorted([first, third, _total("gone")]))
    end = world.session(world.item(STEP.REFILL), _writes(situation=SITUATION))
    assert end.result is RESULT.OK
    state = world.was_read_parts().state
    assert state["base"] == sorted([first, _total("gone")])
    assert state["incorporated_until"] == CHANGE.date().isoformat()
    assert state["still_not_incorporated"] == CHANGE.date().isoformat()
    assert world.item(STEP.UPDATE).core_documents == (second, third)


def test_refill_and_update_come_to_an_end(limited):
    """Every refill delivers a part, so the documents it gives back come back only as often as
    there are parts: here two, one after the other."""
    world = limited(1)
    world.dossier(LETTERS, filled=True)
    world.state(rewrite=["key_figures", "situation"])

    def one_by_one(_dossier: Path) -> str:
        noted = world.was_read_parts().state["rewrite"][0]
        return "\n".join([*_blocks(**{noted: ALL[noted]}), END])

    turn = [STEP.REFILL, STEP.UPDATE, STEP.UPDATE]
    assert _until_nothing_is_due(world, one_by_one) == turn * 2
    state = world.was_read_parts().state
    assert state["base"] == sorted(world.cores()) and state["rewrite"] == []


def test_failed_session_books_nothing(limited):
    world = limited(1)
    world.dossier(LETTERS)
    broken = _text("finished")
    assert world.session(world.item(STEP.INITIAL_FILL), broken).result is RESULT.ERROR
    assert not dossier_parts.is_filled(world.was_read_parts().state)

    world.parts(**{**ALL, "situation": None})
    world.state(base=sorted(world.cores()[:2]))
    beforehand = world.was_read_parts().state
    for step in (STEP.UPDATE, STEP.REFILL):
        assert world.session(world.item(step), broken).result is RESULT.ERROR
        assert world.was_read_parts().state == beforehand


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

    def writer(dossier: Path) -> str:
        world.file(JOB, "Nachtrag: Montage im Dezember.", date=NEW)
        world.ingest(new=True)
        return _writes(**ALL)(dossier)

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
    broken = _nothing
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
    broken = _text(*_blocks(situation=SITUATION))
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
