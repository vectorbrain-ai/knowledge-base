"""Tests for `tasks.key_facts`: the key facts of a dossier from the facts.

The facts of the documents and notes stand in the AI cache as the documents session leaves them; the
AI is a test connector that gives a fixed answer. The items come from the task list.
"""

import dataclasses
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import checksum, clock
from vbkb.config import settings
from vbkb.render import ai_jobs
from vbkb.rules import change, facts_list
from vbkb.storage import (
    ai_cache,
    dossier_parts,
    dossier_sheets,
    human_task,
    ledger,
    manifest,
    text_cache,
)
from vbkb.tasks import document_ai, dossier_assignment, key_facts, task_list

TYPE = "Projekt"
NUMBER = 4711
DOSSIER_ID = f"{NUMBER:012x}"
NAME = f"{NUMBER} Vorgang"
CHANGE = datetime(2026, 11, 20, 9, 0)
WAS_READ = datetime(2026, 11, 23, 22, 0)
NIGHT = datetime(2026, 11, 23, 23, 0)
RUN = "ki_runde-20261123T230000-abcdef"
RUN_2 = "ki_runde-20261124T230000-abcdef"
STEP = domain.AiStep
RESULT = domain.Result
SWITCH = task_list.Switch(facts=True)

PAGE = [
    {"title": "Bearbeitung durch den Scan-Rechner", "source": "script", "script": "edit"},
    {
        "title": "Eckdaten",
        "source": "facts",
        "links": True,
        "snippet": [
            {
                "part": "appointments",
                "instruction": "Die Termine.",
                "fields": [
                    {
                        "name": "appointments",
                        "type": "entries",
                        "caption": "Termine",
                        "subfields": [
                            {"name": "type", "type": "text"},
                            {"name": "date", "type": "date", "caption": "at"},
                        ],
                    }
                ],
            },
            {
                "part": "parties",
                "instruction": "Wer beteiligt ist.",
                "fields": [
                    {
                        "name": "parties",
                        "type": "entries",
                        "caption": "Beteiligte",
                        "subfields": [
                            {"name": "role", "type": "value", "value_list": "roles"},
                            {"name": "name", "type": "text"},
                        ],
                    }
                ],
            },
        ],
    },
]
CONFIG = {
    "dossier": {
        "page": PAGE,
        "value_lists": [{"name": "roles", "values": ["Auftraggeber", "Lieferant"]}],
    },
}

DELIVERY = {"type": "Zustellung", "from": "2026-07-17", "until": "", "change": "no", "what": ""}


def _total(text: str) -> str:
    return checksum.from_bytes(text.encode("utf-8"))


def appointment_part(*data: str) -> dict[str, Any]:
    return {"appointments": [{"type": "Zustellung", "date": day} for day in data]}


def answer(parts: dict[str, Any] | None = None, **more: Any) -> str:
    parts = (
        {"appointments": appointment_part("2026-07-17"), "parties": {}} if parts is None else parts
    )
    return json.dumps({"parts": parts, **more}, ensure_ascii=False)


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(NIGHT)
    posed.insert(monkeypatch, clock)
    return posed


class World:
    """A dossier with manifest, texts, stored facts and notes."""

    def __init__(
        self, root: Path, fake_clock: FakeClock, config: dict[str, Any] | None = None
    ) -> None:
        values = json.loads(json.dumps(CONFIG))
        for part, content in (config or {}).items():
            values.setdefault(part, {}).update(content)
        self.locations = test_locations.fresh_locations(root, example=False, config=values)
        self.round = settings.for_round(settings.start(self.locations.config))
        self.book = ledger.open_ledger(self.round.start.log_folder)
        self.files: dict[str, str] = {}
        self.jobs: list[str] = []

    @property
    def folder(self) -> Path:
        return dossier_assignment.dossier_folder(self.round, TYPE, NAME)

    @property
    def work_dir(self) -> Path:
        return self.round.start.work_dir

    def dossier(self, *, state: bool = True) -> None:
        self.folder.mkdir(parents=True)
        if state:
            new = dossier_parts.new_state(
                self.round, kind=TYPE, num=str(NUMBER), name="Vorgang", folder_path=self.folder
            )
            new["base"] = []
            dossier_parts.state_create(self.folder, new)
        self.manifest_write()

    def document(self, rel_path: str, facts: dict[str, Any] | None) -> str:
        """A document with text; `angaben` as read (`None` = not yet read), with a
        document type (without it a document does not count for the fingerprint)."""
        if facts is not None:
            facts = {"document_type": "Vertrag", **facts}
        total = _total(rel_path)
        text_cache.store(
            self.work_dir,
            text_cache.BEGINNING,
            total,
            text_cache.Entry(kind="txt", text_source="plain_text", text=rel_path, truncated=False),
        )
        self.files[rel_path] = total
        self.manifest_write()
        if facts is not None:
            self.was_read(total, facts)
        return total

    def was_read(self, total: str, facts: dict[str, Any]) -> None:
        ai_cache.facts_save(
            self.book,
            checksum=total,
            facts=facts,
            job=ai_jobs.version(ai_jobs.FactsValue(location="location")),
            full=False,
            total_look_up=False,
            model="m",
        )

    def manifest_write(self) -> None:
        files = tuple(
            domain.ManifestEntry(
                rel_path=rel_path,
                name=rel_path.rsplit("/", 1)[-1],
                extension="txt",
                date=CHANGE,
                size=10,
                checksum=total,
                kind="txt",
            )
            for rel_path, total in self.files.items()
        )
        header = manifest.Header(
            dossier_id=DOSSIER_ID,
            dossier=NAME,
            type=TYPE,
            number=str(NUMBER),
            folder_name=f"{NUMBER}_Vorgang",
            folder_path=Path("P:/Vorgaenge") / f"{NUMBER}_Vorgang",
            folder_time=CHANGE,
            was_read=WAS_READ,
            rating=change.rating(self.round.value),
        )
        manifest.write(self.work_dir, manifest.Manifest(header=header, files=files))

    def notes(self, text: str, facts: dict[str, dict[str, Any]] | None = None) -> None:
        """Writes `_Notes.md`; `angaben` per text of an entry its read facts."""
        (self.folder / human_task.NOTES).write_text(text, encoding="utf-8")
        for entry in human_task.note_read(self.folder, task_list.notes_blocks()):
            if facts is not None and entry.text in facts:
                self.was_read(entry.checksum, facts[entry.text])

    def items(self) -> task_list.List:
        return task_list.build(self.round, self.book, now=NIGHT, switch=SWITCH)

    def steps(self) -> list[domain.AiStep]:
        return [p.step for p in self.items().item if p.dossier_id == DOSSIER_ID]

    def item(self) -> task_list.Item:
        [item] = [p for p in self.items().item if p.step is STEP.KEY_FACTS]
        return item

    def connector(self, *answers: str, error_type=None) -> domain.AiConnector:
        remainder = list(answers)

        def launch(_state, job: domain.AiJob) -> domain.AiAnswer:
            self.jobs.append(job.text)
            assert job.task_type == "key_facts"
            if error_type is not None:
                return domain.AiAnswer(error_type=error_type, reason="preset")
            return domain.AiAnswer(text=remainder.pop(0) if remainder else answer())

        return dataclasses.replace(connector_example.connector(), launch=launch)

    def session(
        self,
        *answers: str,
        item: task_list.Item | None = None,
        run: str = RUN,
        **more: Any,
    ) -> key_facts.SessionEnd:
        return key_facts.execute(
            self.round,
            self.book,
            self.connector(*answers, **more),
            item or self.item(),
            run=run,
            names=lambda _: NAME,
        )

    def state(self) -> dict[str, Any]:
        return dossier_parts.state_read(self.folder)

    def parts(self) -> dict[str, Any]:
        return dict(dossier_parts.read(self.folder, ["appointments", "parties"]).parts)

    def page(self) -> str:
        return dossier_sheets.page(self.folder).read_text(encoding="utf-8")

    def content(self) -> dict[str, bytes]:
        return {
            p.relative_to(self.folder).as_posix(): p.read_bytes()
            for p in sorted(self.folder.rglob("*"))
            if p.is_file() and p.name != dossier_parts.LOCK
        }

    def list_of_facts(self) -> facts_list.FactsList:
        return key_facts.facts_list_of_dossier(
            manifest.read(self.work_dir, DOSSIER_ID),
            human_task.note_read(self.folder, task_list.notes_blocks()),
            ai_cache.facts_load(self.book),
            self.round,
        )


@pytest.fixture
def world(tmp_path: Path, fake_clock: FakeClock):
    built = World(tmp_path, fake_clock)
    yield built
    ledger.close(built.book)


def _filled(world: World) -> None:
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    assert world.session().result is RESULT.OK


# --- Session and state -------------------------------------------------------------------------


def test_first_session_writes_parts_and_state(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    end = world.session(answer(uncertain=["Zustellung\nunklar"]))
    assert end.result is RESULT.OK and not end.abandon
    assert world.parts()["appointments"] == appointment_part("2026-07-17")
    assert (world.folder / "_Parts" / "appointments.json").is_file()
    state = world.state()
    assert state["facts_fingerprint"] == world.list_of_facts().fingerprint
    assert state["facts_uncertain"] == ["Zustellung unklar"]
    assert state["facts_missing"] == [] and state["facts_from_notes"] == []
    page = world.page()
    assert "17.07.2026" in page and "> [!question] Unsicher" in page
    assert (world.folder / dossier_sheets.WEB_PAGE).is_file()
    [job] = world.jobs
    assert "Zustellung: 17.07.2026" in job or "Zustellung: 2026-07-17" in job


def test_same_fingerprint_not_due(world):
    _filled(world)
    assert STEP.KEY_FACTS not in world.steps()
    (world.folder / "_Parts" / "appointments.json").unlink()
    assert STEP.KEY_FACTS in world.steps()
    world.session()
    assert STEP.KEY_FACTS not in world.steps()
    (world.folder / "_Parts" / "appointments.json").write_text("[]", encoding="utf-8")
    assert STEP.KEY_FACTS in world.steps()
    world.session(run=RUN_2)
    new = {**DELIVERY, "type": "Abnahme", "from": "2026-08-01"}
    world.document("Abnahme/a.txt", {"appointments": [new]})
    assert STEP.KEY_FACTS in world.steps()


def test_empty_part_is_allowed(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    end = world.session(answer({"appointments": {}, "parties": {}}))
    assert end.result is RESULT.OK
    assert world.parts() == {"appointments": {}, "parties": {}}
    assert STEP.KEY_FACTS not in world.steps()


def test_second_session_replaces_the_state(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    world.session(answer(uncertain=["ein Punkt"]))
    assert world.state()["facts_uncertain"] == ["ein Punkt"]
    new = {**DELIVERY, "type": "Abnahme", "from": "2026-08-01"}
    world.document("Abnahme/a.txt", {"appointments": [new]})
    both = {"appointments": appointment_part("2026-07-17", "2026-08-01"), "parties": {}}
    end = world.session(answer(both), run=RUN_2)
    assert end.result is RESULT.OK
    assert world.state()["facts_uncertain"] == []
    assert world.parts()["appointments"] == appointment_part("2026-07-17", "2026-08-01")
    assert STEP.KEY_FACTS not in world.steps()


# --- Read state of the corrections -------------------------------------------------------------

BLOCK = "# Notizen\n\n## Änderungen an der Akte\n\n{lines}\n"
# Under `en` only the English block names count (no mix of languages).
BLOCK_EN = "# Notes\n\n## Changes to the dossier\n\n{lines}\n"


def test_change_without_fact_only_advances(world):
    _filled(world)
    world.notes(
        BLOCK.format(lines="- 2026-12-01 14:30 Müller: Bitte freundlich bleiben"),
        {"Bitte freundlich bleiben": {}},
    )
    beforehand = world.content()
    item = world.item()
    assert item.only_advance
    end = world.session(item=item, run=RUN_2)
    assert end.result is RESULT.OK and end.session is None
    assert len(world.jobs) == 1  # only the first session
    assert world.state()["change_until"] == "2026-12-01T14:30"
    afterwards = world.content()
    assert set(afterwards) == set(beforehand)
    assert afterwards["_Parts/appointments.json"] == beforehand["_Parts/appointments.json"]
    assert STEP.KEY_FACTS not in world.steps()


def _corrections(world: World, text: str) -> tuple[human_task.Entry, ...]:
    (world.folder / human_task.NOTES).write_text(text, encoding="utf-8")
    return human_task.note_read(world.folder, task_list.notes_blocks())


def test_changes_until_never_advances_past_an_unread_one(world):
    world.dossier()
    notes = _corrections(
        world,
        BLOCK.format(
            lines="- 2026-12-01 10:00 Müller: eins\n"
            "- 2026-12-02 10:00 Müller: zwei\n"
            "- 2026-12-03 10:00 Müller: drei"
        ),
    )
    was_read = [notes[0].checksum, notes[2].checksum]
    assert key_facts.change_until(notes, was_read, None) == "2026-12-01T10:00"
    assert key_facts.change_until(notes, [], None) is None
    assert key_facts.change_until(notes, was_read, "2026-12-02T10:00") == "2026-12-03T10:00"
    all_ = [n.checksum for n in notes]
    assert key_facts.change_until(notes, all_, "2026-12-05T10:00") == "2026-12-05T10:00"


def test_adopted_change_counts_too(world):
    world.dossier()
    notes = _corrections(
        world,
        BLOCK.format(lines="- 2026-12-02 10:00 Müller: offen")
        + "\n## Änderungen an der Akte — übernommen\n\n- 2026-12-01 09:00 Meier: alt\n",
    )
    [open_, old] = notes
    assert old.adopt
    was_read = [open_.checksum, old.checksum]
    assert key_facts.change_until(notes, was_read, None) == "2026-12-02T10:00"
    assert key_facts.change_until(notes, [open_.checksum], None) is None


# --- Unusable answers --------------------------------------------------------------------------

UNUSABLE = {
    "part_missing": (answer({"appointments": appointment_part("2026-07-17")}), "parties: missing"),
    "none_object": (answer({"appointments": [], "parties": {}}), "appointments: not an object"),
    "ungueltiges_date": (
        answer({"appointments": appointment_part("17.07.2026"), "parties": {}}),
        "appointments",
    ),
    "foreign_field": (
        answer({"appointments": {"appointments": [], "foreign": "x"}, "parties": {}}),
        "unknown field",
    ),
    "uncertain_none_list": (answer(uncertain="ein Satz"), "uncertain"),
    "none_json": ("das ist kein JSON", "not JSON"),
}


@pytest.mark.parametrize("scenario", sorted(UNUSABLE))
def test_missing_part_or_foreign_term_fails(tmp_path, fake_clock, scenario):
    world = World(tmp_path, fake_clock)
    try:
        _filled(world)
        new = {**DELIVERY, "type": "Abnahme", "from": "2026-08-01"}
        world.document("Abnahme/a.txt", {"appointments": [new]})
        beforehand = world.content()
        text, reason = UNUSABLE[scenario]
        end = world.session(text, run=RUN_2)
        assert end.result is RESULT.ERROR and reason in end.reason
        assert world.content() == beforehand
    finally:
        ledger.close(world.book)


def test_term_outside_the_value_list_fails(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"parties": [{"role": "Lieferant", "name": "A GmbH"}]})
    wrong = {"parties": {"parties": [{"role": "Erfunden", "name": "A GmbH"}]}}
    end = world.session(answer({"appointments": {}, **wrong}))
    assert end.result is RESULT.ERROR and "parties" in end.reason
    assert world.parts()["parties"] is None
    correct = {"parties": {"parties": [{"role": "Lieferant", "name": "A GmbH"}]}}
    end = world.session(answer({"appointments": {}, **correct}), run=RUN_2)
    assert end.result is RESULT.OK
    assert world.parts()["parties"] == correct["parties"]


# --- Boxes -------------------------------------------------------------------------------------


def test_missing_by_case_type(tmp_path, fake_clock):
    required = [{"type": "Projekt", "facts": ["Rechnung"]}, {"type": "Angebot", "facts": ["X"]}]
    world = World(tmp_path, fake_clock, {"dossier": {"required_facts": required}})
    try:
        _filled(world)
        assert world.state()["facts_missing"] == ["Rechnung"]
        assert "> fehlt: Rechnung" in world.page()
        assert facts_list.required_facts_of_type(required, "Angebot") == ("X",)
    finally:
        ledger.close(world.book)


def test_without_required_facts_nothing_is_missing(world):
    _filled(world)
    assert world.state()["facts_missing"] == []
    assert "fehlt:" not in world.page()


def test_not_adopted_in_the_state(world):
    world.dossier()
    world.document(
        "Vertrag/v.txt",
        {
            "appointments": [DELIVERY, {**DELIVERY, "type": "Abnahme", "from": "2026-09-30"}],
            "parties": [{"role": "Lieferant", "name": "Muster Handel GmbH", "postal_address": ""}],
            "amounts": [{"type": "Summe", "value": "12.000 €", "net": "yes"}],
        },
    )
    world.session()
    not_ = world.state()["facts_not_adopt"]
    assert len(not_) == 3
    assert not any("Zustellung" in line for line in not_)
    assert "Abnahme 30.09.2026" in not_  # date in the language of the company, not ISO
    assert all("\n" not in line for line in not_)
    assert "> [!note]- Nicht übernommen (3)" in world.page()


# --- From the notes ----------------------------------------------------------------------------


def test_adopted_from_notes_in_the_state(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    move = {**DELIVERY, "from": "2026-07-24", "change": "yes"}
    world.notes(
        BLOCK.format(lines="- 2026-12-01 14:30 Müller: Zustellung auf den 24.07. verschoben"),
        {"Zustellung auf den 24.07. verschoben": {"appointments": [move]}},
    )
    world.session(answer({"appointments": appointment_part("2026-07-24"), "parties": {}}))
    assert world.parts()["appointments"] == appointment_part("2026-07-24")
    assert world.state()["facts_from_notes"] == ["Zustellung 24.07.2026 — Müller, 01.12.2026 14:30"]
    assert world.state()["change_until"] == "2026-12-01T14:30"


def test_box_from_notes_only_from_the_block_not_from_day_notes(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    acceptance = {**DELIVERY, "type": "Abnahme", "from": "2026-08-01"}
    move = {**DELIVERY, "from": "2026-07-24", "change": "yes"}
    world.notes(
        BLOCK.format(lines="- 2026-12-01 14:30 Müller: Zustellung verschoben")
        + "\n## 2026-12-03\n\nAbnahme am 1.8.\n",
        {
            "Zustellung verschoben": {"appointments": [move]},
            "Abnahme am 1.8.": {"appointments": [acceptance]},
        },
    )
    parts = {
        "appointments": {
            "appointments": [
                {"type": "Zustellung", "date": "2026-07-24"},
                {"type": "Abnahme", "date": "2026-08-01"},
            ]
        },
        "parties": {},
    }
    world.session(answer(parts))
    assert world.state()["facts_from_notes"] == ["Zustellung 24.07.2026 — Müller, 01.12.2026 14:30"]


def test_revocation_never_stands_in_the_part_and_in_the_text(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    revoke = {"revokes": [{"group": "appointment", "type": "Zustellung", "value": "2026-07-17"}]}
    world.notes(
        BLOCK.format(lines="- 2026-12-01 14:30 Müller: Zustellung gilt nicht"),
        {"Zustellung gilt nicht": revoke},
    )
    items = world.list_of_facts()
    assert not [e for e in items.entries if e.group == "appointment"]
    world.session(answer({"appointments": {}, "parties": {}}))
    state = world.state()
    assert state["facts_from_notes"] == [
        "Widerrufen: Zustellung 17.07.2026 — Müller, 01.12.2026 14:30"
    ]
    assert not any("Zustellung" in z for z in state["facts_not_adopt"])


def test_box_shows_revocation_from_day_note(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"parties": [{"role": "Lieferant", "name": "A GmbH"}]})
    day_note = {
        "revokes": [{"group": "party", "type": "Lieferant", "value": "A GmbH"}],
        "appointments": [{**DELIVERY, "from": "2026-08-01"}],
    }
    world.notes(
        "# Notizen\n\n## 2026-12-03\n\nLieferant ist nicht mehr A, Zustellung 1.8.\n",
        {"Lieferant ist nicht mehr A, Zustellung 1.8.": day_note},
    )
    world.session(answer({"appointments": appointment_part("2026-08-01"), "parties": {}}))
    assert world.state()["facts_from_notes"] == [
        "Widerrufen: Lieferant A GmbH — Notiz vom 03.12.2026"
    ]


def test_box_revocation_without_date_says_only_note(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    revoke = {"revokes": [{"group": "appointment", "type": "Zustellung", "value": "2026-07-17"}]}
    world.notes(BLOCK.format(lines="- Zustellung fällt aus"), {"Zustellung fällt aus": revoke})
    world.session(answer({"appointments": {}, "parties": {}}))
    assert world.state()["facts_from_notes"] == ["Widerrufen: Zustellung 17.07.2026 — Notiz"]


def test_box_english_with_iso_date(world):
    world.locations.config_change({"language": "en"})
    world.round = settings.for_round(settings.start(world.locations.config))
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    revoke = {"revokes": [{"group": "appointment", "type": "Zustellung", "value": "2026-07-17"}]}
    world.notes(
        BLOCK_EN.format(lines="- 2026-12-01 14:30 Müller: Zustellung gilt nicht"),
        {"Zustellung gilt nicht": revoke},
    )
    world.session(answer({"appointments": {}, "parties": {}}))
    assert world.state()["facts_from_notes"] == [
        "Revoked: Zustellung 2026-07-17 — Müller, 2026-12-01 14:30"
    ]


def test_box_shows_both_revocations_when_changing_back(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"parties": [{"role": "Lieferant", "name": "A GmbH"}]})
    toward = {
        "revokes": [{"group": "party", "type": "Lieferant", "value": "A GmbH"}],
        "parties": [{"role": "Lieferant", "name": "B AG"}],
    }
    back = {
        "revokes": [{"group": "party", "type": "Lieferant", "value": "B AG"}],
        "parties": [{"role": "Lieferant", "name": "A GmbH"}],
    }
    world.notes(
        BLOCK.format(
            lines="- 2026-12-01 09:00 Meier: Lieferant ist B\n"
            "- 2026-12-02 10:00 Schulz: Lieferant doch wieder A"
        ),
        {"Lieferant ist B": toward, "Lieferant doch wieder A": back},
    )
    names = [e.content["name"] for e in world.list_of_facts().entries]
    assert names == ["A GmbH"]
    parts = {
        "appointments": {},
        "parties": {"parties": [{"role": "Lieferant", "name": "A GmbH"}]},
    }
    world.session(answer(parts))
    box = world.state()["facts_from_notes"]
    assert "Widerrufen: Lieferant A GmbH — Meier, 01.12.2026 09:00" in box
    assert "Widerrufen: Lieferant B AG — Schulz, 02.12.2026 10:00" in box


# --- Uncertain facts, missing state, task after two failures -----------------------------------


def test_uncertain_at_most_five_single_line(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    points = ["", "  "] + [f"Punkt {num}\nmit Umbruch" for num in range(8)]
    world.session(answer(uncertain=points))
    uncertain = world.state()["facts_uncertain"]
    assert uncertain == [f"Punkt {num} mit Umbruch" for num in range(5)]


def test_dossier_without_state_is_fault(world):
    world.dossier(state=False)
    item = task_list.Item(
        dossier_id=DOSSIER_ID,
        dossier=world.folder,
        name=NAME,
        level=task_list.Level.MAINTENANCE,
        category=domain.AiCategory.MAINTENANCE,
        step=STEP.KEY_FACTS,
        inputs=_total("x"),
    )
    beforehand = world.content()
    end = world.session(item=item)
    assert end.result is RESULT.ERROR and end.reason == key_facts.WITHOUT_STATE
    assert world.jobs == [] and world.content() == beforehand


def test_failed_twice_writes_not_possible(world):
    world.dossier()
    world.document("Vertrag/v.txt", {"appointments": [DELIVERY]})
    item = world.item()
    assert not world.session("broken", item=item).abandon
    end = world.session("broken", item=item, run=RUN_2)
    assert end.abandon
    edit = dossier_parts.read(world.folder).edit
    assert edit.startswith("Nicht möglich:")
    assert STEP.KEY_FACTS not in world.steps()


def test_no_other_step(world):
    world.dossier()
    item = task_list.Item(
        dossier_id=DOSSIER_ID,
        dossier=world.folder,
        name=NAME,
        level=task_list.Level.MAINTENANCE,
        category=domain.AiCategory.MAINTENANCE,
        step=STEP.DOCUMENTS,
    )
    with pytest.raises(ValueError):
        world.session(item=item)


# --- Task list with documents and key facts ----------------------------------------------------


def test_old_dossier_without_deep_scan_gets_documents_and_key_facts(world):
    world.dossier()
    total = world.document("Vertrag/v.txt", None)

    def steps() -> list[domain.AiStep]:
        search = (STEP.DOCUMENTS, STEP.KEY_FACTS)
        return [s for s in world.steps() if s in search]

    assert steps() == [STEP.DOCUMENTS, STEP.KEY_FACTS]
    [item] = [p for p in world.items().item if p.step is STEP.DOCUMENTS]
    result = document_ai.execute(
        world.round,
        world.book,
        connector_example.connector(
            answer=json.dumps({total: {"facts": {"appointments": []}}}),
        ),
        item,
        run=RUN,
        names=lambda _: NAME,
        values=document_ai.Values(location="location"),
        switch=SWITCH,
    )
    assert result.facts == 1
    assert steps() == [STEP.KEY_FACTS]


def test_read_change_younger_than_state_gives_key_facts_level_2(world):
    _filled(world)
    world.notes(
        BLOCK.format(lines="- 2026-12-01 14:30 Müller: Zustellung am 24.07."),
        {"Zustellung am 24.07.": {"appointments": [{**DELIVERY, "from": "2026-07-24"}]}},
    )
    item = world.item()
    assert (
        item.level is task_list.Level.MAINTENANCE and item.category is domain.AiCategory.MAINTENANCE
    )
    world.session(item=item, run=RUN_2)
    assert STEP.KEY_FACTS not in world.steps()
    assert world.state()["change_until"] == "2026-12-01T14:30"
