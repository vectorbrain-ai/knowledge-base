"""Tests for `tasks.parties_ai`: the parties of a dossier from the occurrences.

The occurrences are in the manifest, as the reading leaves
them; the AI is a test connector that gives a fixed answer. The items come from the work list.
The examples are neutral (roles customer, client, planner).
"""

import dataclasses
import json
import logging
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, files
from vbkb.config import page_shape, settings
from vbkb.rules import change, findings
from vbkb.storage import dossier_parts, dossier_sheets, human_task, ledger, manifest
from vbkb.tasks import dossier_assignment, parties_ai, task_list

TYPE = "Projekt"
NUMBER = 4711
DOSSIER_ID = f"{NUMBER:012x}"
NAME = f"{NUMBER} Vorgang"
CHANGE = datetime(2026, 11, 20, 9, 0)
WAS_READ = datetime(2026, 11, 23, 22, 0)
NIGHT = datetime(2026, 11, 23, 23, 0)
RUN = "ki_runde-20261123T230000-abcdef"
RUN_2 = "ki_runde-20261124T230000-abcdef"
RUN_3 = "ki_runde-20261125T230000-abcdef"
STEP = domain.AiStep
RESULT = domain.Result
SWITCH = task_list.Switch(parties=True)
ROLES = ["Kunde", "Auftraggeber", "Planer"]

# German fields of the parties, set explicitly (the default in the registry is English).
GERMAN_FIELDS = tuple(
    page_shape.Field(
        name=name,
        type=kind,
        value_list=value_list,
        instruction=instruction,
        caption=caption,
        header=False,
        subfields=(),
    )
    for name, kind, value_list, instruction, caption in (
        ("role", "values", "roles", "Rolle(n) am Vorgang.", "Rolle"),
        ("company", "text", "", "Name der Firma oder Person.", "Firma"),
    )
)
CUSTOMER = {"role": ["Kunde"], "company": "Muster AG"}
PLANNER = {"role": ["Planer"], "company": "Nord GmbH"}


def place(text: str = "Muster AG\nHauptstr. 1\n12345 Musterstadt", rel_path: str = "Briefe/a.txt"):
    return manifest.Occurrence(
        rel_path=rel_path,
        name=rel_path.rsplit("/", 1)[-1],
        date=date(2026, 11, 1),
        anchor=("postal_code",),
        text=text,
        count=1,
        further_occurrence_locations=(),
    )


FIRST = place()
SECONDARY = place("Nord GmbH\nWeg 2\n54321 Nordstadt", rel_path="Briefe/b.txt")


def answer(*new: dict[str, Any], found: Sequence[str] = ()) -> str:
    """The answer in lines: a block per party, the contradictions, the closing line."""
    lines: list[str] = []
    for party in new:
        lines.append("=== party")
        for name, value in party.items():
            lines.append(f"{name}: {'; '.join(value) if isinstance(value, list) else value}")
    if found:
        lines += ["=== findings", *found]
    return "\n".join([*lines, "=== end"])


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(NIGHT)
    posed.insert(monkeypatch, clock)
    return posed


class World:
    """A filled dossier with manifest and occurrences, a template and a test connector."""

    def __init__(self, root: Path, *, enabled: bool = True) -> None:
        values = {
            "features": {"parties": {"enabled": enabled}},
            "dossier": {"value_lists": [{"name": "roles", "values": ROLES}]},
        }
        self.locations = test_locations.fresh_locations(
            root / "locations", example=False, config=values
        )
        self.round = settings.for_round(settings.start(self.locations.config))
        self.book = ledger.open_ledger(self.round.start.log_folder)
        self.template = root / "template.md"
        self.template.write_text("# Liste der Beteiligten\n| Rolle | Firma |\n", encoding="utf-8")
        self.values = parties_ai.Values(
            template=str(self.template), fields=GERMAN_FIELDS, case="Vorgangs"
        )
        self.jobs: list[str] = []
        self.categories: list[domain.AiCategory] = []

    @property
    def folder(self) -> Path:
        return dossier_assignment.dossier_folder(self.round, TYPE, NAME)

    @property
    def list_location(self) -> Path:
        return dossier_parts.parts_folder(self.folder) / f"{dossier_parts.PARTIES}.json"

    def dossier(self, *, occurrences=(FIRST,), mail_headers=(), filled: bool = True) -> None:
        self.folder.mkdir(parents=True)
        new = dossier_parts.new_state(
            self.round, kind=TYPE, num=str(NUMBER), name="Vorgang", folder_path=self.folder
        )
        if filled:
            new["base"] = []
        dossier_parts.state_create(self.folder, new)
        dossier_parts.change(
            self.folder,
            lambda _: dossier_parts.Change(parts={"about_what": {"summary": "Ein Vorgang."}}),
        )
        (self.folder / human_task.NOTES).write_text("# Notizen\n", encoding="utf-8")
        self.manifest_write(occurrences, mail_headers)

    def manifest_write(self, occurrences, mail_headers=(), was_read: datetime = WAS_READ) -> None:
        paths = dict.fromkeys(["Briefe/a.txt", *(o.rel_path for o in occurrences or ())])
        entries = tuple(
            domain.ManifestEntry(
                rel_path=path,
                name=path.rsplit("/", 1)[-1],
                extension=path.rsplit(".", 1)[-1],
                date=CHANGE,
                size=10,
                checksum=f"{number:x}" * 64,
                kind="txt",
            )
            for number, path in enumerate(paths, start=10)
        )
        header = manifest.Header(
            dossier_id=DOSSIER_ID,
            dossier=NAME,
            type=TYPE,
            number=str(NUMBER),
            folder_name=f"{NUMBER}_Vorgang",
            folder_path=Path("P:/Vorgaenge") / f"{NUMBER}_Vorgang",
            folder_time=CHANGE,
            was_read=was_read,
            rating=change.rating(self.round.value),
        )
        find = None
        if occurrences is not None:
            find = manifest.Occurrences(
                occurrences=tuple(occurrences), mail_header_data=tuple(mail_headers)
            )
        manifest.write(
            self.round.start.work_dir,
            manifest.Manifest(header=header, files=entries, occurrences=find),
        )

    def imprint(self) -> str | None:
        return manifest.occurrence_imprint(manifest.read(self.round.start.work_dir, DOSSIER_ID))

    def list_set(self, value: Any = None, *, raw: bytes | None = None) -> bytes:
        data = raw if raw is not None else json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.list_location.write_bytes(data)
        return data

    def tasks(self, run: str | None = None) -> list[task_list.Item]:
        items = task_list.build(self.round, self.book, now=NIGHT, switch=SWITCH, run=run)
        return [p for p in items.item if p.step is STEP.PARTIES]

    def item(self, run: str | None = None) -> task_list.Item:
        [item] = self.tasks(run)
        return item

    def connector(self, *answers: str, error_type=None) -> domain.AiConnector:
        remainder = list(answers)

        def may_launch(_state, category, _size, task_type) -> domain.AiRelease:
            self.categories.append(category)
            return domain.AiRelease(allowed=True)

        def launch(_state, job: domain.AiJob) -> domain.AiAnswer:
            self.jobs.append(job.text)
            assert job.task_type == "parties"
            if error_type is not None:
                return domain.AiAnswer(error_type=error_type, reason="Prompt is too long")
            return domain.AiAnswer(text=remainder.pop(0) if remainder else answer())

        return dataclasses.replace(
            connector_example.connector(), may_launch=may_launch, launch=launch
        )

    def session(
        self,
        *answers: str,
        item: task_list.Item | None = None,
        run: str = RUN,
        values: parties_ai.Values | None = None,
        **more: Any,
    ) -> parties_ai.SessionEnd:
        return parties_ai.execute(
            self.round,
            self.book,
            self.connector(*answers, **more),
            item or self.item(run),
            run=run,
            names=lambda _: NAME,
            values=values or self.values,
        )

    def items(self) -> Any:
        return json.loads(self.list_location.read_bytes()) if self.list_location.exists() else None

    def findings(self) -> tuple[findings.Finding, ...]:
        parts = dossier_parts.read(self.folder, [dossier_parts.FINDINGS]).parts
        return findings.load(parts[dossier_parts.FINDINGS])

    def page(self) -> str | None:
        location = self.folder / dossier_sheets.PARTIES
        return location.read_text(encoding="utf-8") if location.exists() else None

    def project(self) -> str:
        return dossier_sheets.page(self.folder).read_text(encoding="utf-8")

    def state(self) -> dict[str, Any]:
        return dossier_parts.state_read(self.folder)

    def steps(self) -> list[tuple[str, str]]:
        return [
            (str(v.unit.step), str(v.result))
            for v in ledger.attempts(
                self.book, dossier_id=DOSSIER_ID, types=[domain.AttemptType.AI]
            )
        ]


@pytest.fixture
def world(tmp_path: Path, fake_clock: FakeClock) -> World:
    built = World(tmp_path)
    built.dossier()
    return built


# --- Feature -----------------------------------------------------------------------------------


def test_all_off_asks_for_no_parties(tmp_path: Path, fake_clock: FakeClock):
    """A switched-off feature starts no AI: the question returns with „aus“."""
    world = World(tmp_path, enabled=False)
    world.dossier()
    end = world.session(answer(CUSTOMER))
    assert end.result is None and "is off" in end.reason
    assert world.jobs == [] and world.items() is None and world.steps() == []


# --- New, append, roles ------------------------------------------------------------------------


def test_request_creates_list_page_and_link(world: World):
    """List with exactly the entry, page with header, title, role as heading, reference."""
    end = world.session(answer(CUSTOMER))
    assert end.result is RESULT.OK
    assert world.items() == {"parties": [CUSTOMER]}
    page = world.page()
    assert page.startswith('---\nnum: "4711"\n---\n\n# Beteiligte — 4711 Vorgang\n')
    assert "\n## Kunde\n" in page and "- **Firma:** Muster AG" in page
    assert "Rolle" not in page
    project = world.project()
    assert project.count("[[_Parties]]") == 1 and "- [[_Notes]]\n- [[_Parties]]" in project
    assert world.state()["parties_base"] == world.imprint()
    assert world.categories == [domain.AiCategory.MAINTENANCE]


def test_new_entries_are_appended(world: World):
    """The first entry stays character for character, the new one follows; the AI saw
    the list."""
    world.session(answer(CUSTOMER))
    first = json.dumps(world.items()["parties"][0], ensure_ascii=False)
    world.manifest_write([place(), SECONDARY])
    end = world.session(answer(PLANNER), run=RUN_2)
    assert end.result is RESULT.OK
    items = world.items()["parties"]
    assert json.dumps(items[0], ensure_ascii=False) == first and items[1] == PLANNER
    page = world.page()
    assert page.count("\n## ") == 2 and page.index("## Kunde") < page.index("## Planer")
    already = world.jobs[-1].split("## Already on the list")[1].split("## Occurrences")[0]
    assert "Muster AG" in already and "Kunde" in already


def test_one_company_two_roles(world: World):
    """A company with two roles has exactly one heading with both."""
    world.session(answer({"role": ["Kunde", "Auftraggeber"], "company": "Muster AG"}))
    page = world.page()
    assert page.count("\n## ") == 1 and "\n## Kunde, Auftraggeber\n" in page


@pytest.mark.parametrize("entry", [{"company": "Ohne AG"}, {"role": [], "company": "Ohne AG"}])
def test_entry_without_role_is_listed_under_no_role(world: World, entry):
    """A party without role is listed under „Ohne Rolle“."""
    world.session(answer(entry))
    assert "\n## Ohne Rolle\n\n- **Firma:** Ohne AG" in world.page()


def test_role_outside_the_list_drops_out_alone(world: World, caplog: pytest.LogCaptureFixture):
    """Role outside the value list — the party and its other role stay; the log only counts."""
    with caplog.at_level(logging.WARNING):
        end = world.session(answer({"role": ["Pförtner", "Kunde"], "company": "Tor AG"}))
    assert end.result is RESULT.OK
    assert world.items()["parties"] == [{"role": ["Kunde"], "company": "Tor AG"}]
    assert "1 unreadable" in caplog.text
    assert "Pförtner" not in caplog.text and "Tor AG" not in caplog.text


READABLE = "=== party\ncompany: A AG\n"
UNUSABLE = {
    "no_lines": "Keine neuen Beteiligten.",
    "json": '{"parties": [{"company": "A AG"}]}',
    "broken_off": READABLE + "=== party\ncompany: B A",
    "broken_off_after_a_block": READABLE,
    "unknown_head": "=== person\ncompany: A AG\n=== end",
    "no_known_field": "=== party\ntelefon: 123\n=== end",
    "only_a_foreign_role": "=== party\nrole: Pförtner\n=== end",
    "no_party_but_findings": (
        "=== person\ncompany: A AG\n=== findings\nunclear: Name | 1 | zwei | Zwei.\n=== end"
    ),
    "findings_without_field": READABLE + "=== findings\n- zwei Kunden\n=== end",
    "findings_without_field_alone": "=== findings\n- zwei Kunden\n=== end",
    "findings_misspelled": READABLE + "=== finding\nzwei Kunden\n=== end",
    "findings_under_another_name": READABLE + "=== contradictions\nzwei Kunden\n=== end",
    "finding_in_the_head": READABLE + "=== findings: zwei Kunden\n=== end",
    "contradiction_in_the_party": READABLE + "- contradiction: Kunde | 1 | zwei\n=== end",
    "unclear_in_the_party": READABLE + "**unclear**: Kunde | 1 | zwei\n=== end",
}


@pytest.mark.parametrize("text", UNUSABLE.values(), ids=UNUSABLE)
def test_unusable_answer_is_an_error_and_writes_nothing(world: World, text):
    """Broken off, nothing readable of the parties or unreadable contradictions — the list stays
    byte-identical, no page, failure; the base does not advance, the dossier stays due."""
    beforehand = world.list_set({"parties": [CUSTOMER]})
    end = world.session(text)
    assert end.result is RESULT.ERROR
    assert "zwei" not in end.reason and "A AG" not in end.reason
    assert world.list_location.read_bytes() == beforehand and world.page() is None
    assert world.state()["parties_base"] is None
    assert world.tasks(RUN_2)


def test_unreadable_party_leaves_the_others(world: World, caplog: pytest.LogCaptureFixture):
    """One party of three without a readable line, an empty block: the others count and the base
    advances; the log only counts, nothing is made up."""
    lost = "=== party\nFirma ohne Feld GmbH\n=== party\n"
    with caplog.at_level(logging.WARNING):
        end = world.session(answer(CUSTOMER).replace("=== end", lost) + answer(PLANNER))
    assert end.result is RESULT.OK
    assert world.items() == {"parties": [CUSTOMER, PLANNER]}
    assert world.state()["parties_base"] == world.imprint() and world.tasks(RUN_2) == []
    assert "1 unreadable" in caplog.text and "Firma ohne Feld" not in caplog.text


@pytest.mark.parametrize("between", ["", "---", "2."])
def test_two_parties_without_a_head_between_them_are_an_error(world: World, between):
    """They must not become one party, nor may the base advance without them, even if another
    party is readable."""
    beforehand = world.list_set({"parties": [CUSTOMER]})
    mixed = f"=== party\nrole: Kunde\ncompany: A AG\n{between}\nrole: Planer\ncompany: B AG\n"
    end = world.session(mixed + answer(PLANNER))
    assert end.result is RESULT.ERROR
    assert "several in one block" in end.reason and "A AG" not in end.reason
    assert world.list_location.read_bytes() == beforehand and world.page() is None
    assert world.state()["parties_base"] is None


def test_text_of_a_party_over_several_lines_is_one_party(world: World):
    text = "=== party\nrole: Kunde\nrole: Planer\ncompany: A AG\ncompany: Weg 1\n=== end"
    assert world.session(text).result is RESULT.OK
    assert world.items()["parties"] == [{"role": ["Kunde", "Planer"], "company": "A AG\nWeg 1"}]


def test_answer_with_bom_and_code_fence_is_read(world: World):
    """Leading BOM, whitespace and code fence around a valid answer."""
    end = world.session("\ufeff  \n```text\n" + answer(CUSTOMER) + "\n```\n")
    assert end.result is RESULT.OK and world.items()["parties"] == [CUSTOMER]


def test_the_same_is_stored_as_from_json(world: World):
    """Contact persons and several roles: the list holds what the answer in JSON brought, also
    in the order of the fields and with every character of the values."""
    before = {
        "parties": [
            {
                "role": ["Kunde", "Auftraggeber"],
                "company": "Muster Bau- und Handels  GmbH * Co.",
                "persons": [
                    {"name": "A. Beispiel", "function": "Leitung", "mail": "a@b.de"},
                    {"name": "B. Beispiel", "mail": "b@b.de"},
                ],
            },
            {"role": ["Planer"], "company": "Nord GmbH"},
        ]
    }
    text = """=== party
role: Kunde; Auftraggeber
company: Muster Bau- und Handels  GmbH * Co.
persons: A. Beispiel | Leitung | a@b.de
persons: B. Beispiel | | b@b.de
=== party
role: Planer
company: Nord GmbH
=== end"""
    values = dataclasses.replace(world.values, fields=(*GERMAN_FIELDS, PERSONS))
    assert world.session(text, values=values).result is RESULT.OK
    assert json.dumps(world.items()) == json.dumps(before)


def test_known_party_with_empty_fields_is_not_appended_again(world: World):
    """A list from the time of the JSON answers may hold empty fields, a new entry never does."""
    old = {"role": [], "company": "Muster AG", "persons": None}
    beforehand = world.list_set({"parties": [old]})
    assert world.session(answer({"company": "Muster AG"})).result is RESULT.OK
    assert world.list_location.read_bytes() == beforehand


def test_inputs_are_the_same_as_before_the_answer_in_lines(world: World):
    """The checksum of the inputs, taken from the code before the change: nothing is due again
    only because the job reads differently."""
    assert world.item().inputs == (
        "b132103997533329444e99677118493e22dbddc1b38cf649d02acb40162f86e4"
    )


# --- Nothing new -------------------------------------------------------------------------------


def test_nothing_new(world: World):
    """Nothing new — list and page byte-identical, done; the reference appears once."""
    world.session(answer(CUSTOMER))
    items, page = world.list_location.read_bytes(), world.page()
    world.manifest_write([place(), SECONDARY])
    end = world.session(answer(), run=RUN_2)
    assert end.result is RESULT.OK
    assert world.list_location.read_bytes() == items and world.page() == page
    assert world.state()["parties_base"] == world.imprint()
    assert world.project().count("[[_Parties]]") == 1
    assert world.tasks(RUN_3) == []


def test_nothing_new_creates_missing_page(world: World):
    """List present, page missing (failed earlier) — list byte-identical, page is created."""
    beforehand = world.list_set({"parties": [CUSTOMER]})
    world.session(answer())
    assert world.list_location.read_bytes() == beforehand and "\n## Kunde\n" in world.page()
    assert "[[_Parties]]" in world.project()


def test_nothing_new_without_list_creates_an_empty_one(world: World):
    """Empty list, no page, no reference, the basis is in place, no longer due."""
    end = world.session(answer())
    assert end.result is RESULT.OK
    assert world.items() == {"parties": []} and world.page() is None
    assert "[[_Parties]]" not in world.project()
    assert world.state()["parties_base"] == world.imprint()
    assert world.tasks(RUN_2) == []


# --- Contradictions ----------------------------------------------------------------------------


MOVED = dataclasses.replace(
    place("Muster AG\nWeg 9\n12345 Musterstadt", rel_path="Briefe/neu.txt"),
    date=date(2026, 11, 15),
    further_occurrence_locations=("Briefe/kopie.txt",),
)
# Newest first, as the job numbers them: 1 is the newer letter although it comes second.
ADDRESSES = "contradiction: Address | 1 | Weg 9 | 2 | Hauptstr. 1 | Two addresses of Muster AG."


def test_two_addresses_of_a_company_are_a_finding_with_both_documents(world: World):
    world.manifest_write([FIRST, MOVED])
    assert world.session(answer(CUSTOMER, found=[ADDRESSES])).result is RESULT.OK
    [found] = world.findings()
    assert found.places == (
        findings.Place(
            checksum="b" * 64, rel_path="Briefe/neu.txt", date="2026-11-20", value="Weg 9"
        ),
        findings.Place(
            checksum="a" * 64, rel_path="Briefe/a.txt", date="2026-11-20", value="Hauptstr. 1"
        ),
    )
    assert (found.kind, found.subject) == (findings.CONTRADICTION, "Address")
    assert (found.found_by, found.found_on) == ("parties", "2026-11-23")
    assert "### Occurrence 1: Briefe/neu.txt" in world.jobs[0]
    assert "### Occurrence 2: Briefe/a.txt" in world.jobs[0]
    assert world.items() == {"parties": [CUSTOMER]}


def test_findings_alone_leave_list_and_page_alone(world: World):
    """Neither the parties nor the page know of them; the box and its button are gone."""
    world.manifest_write([FIRST, MOVED])
    beforehand = world.list_set({"parties": [CUSTOMER]})
    assert world.session(answer(found=[ADDRESSES])).result is RESULT.OK
    assert len(world.findings()) == 1 and world.list_location.read_bytes() == beforehand
    assert "[!warning]" not in world.page() and "Address" not in world.page()
    html = (world.folder / dossier_sheets.WEB_PAGE).read_text(encoding="utf-8")
    assert "data-goto" not in html and "warn-link" not in html


def test_findings_without_any_party_make_no_page(world: World):
    world.manifest_write([FIRST, MOVED])
    assert world.session(answer(found=[ADDRESSES])).result is RESULT.OK
    assert world.items() == {"parties": []} and world.page() is None and world.findings()


def test_a_block_per_finding_is_read(world: World):
    """The head repeated for every contradiction, like that of the parties: none is lost."""
    lines = [f"unclear: {w} | 1 | {w} | Which one?" for w in ("one", "two")]
    blocks = "".join(f"=== findings\n{line}\n" for line in lines)
    assert world.session(blocks + answer(CUSTOMER)).result is RESULT.OK
    assert [f.subject for f in world.findings()] == ["one", "two"]


def test_finding_with_an_unknown_occurrence_is_only_counted(
    world: World, caplog: pytest.LogCaptureFixture
):
    line = "contradiction: Geheim | 1 | drei | 9 | vier | Secret."
    with caplog.at_level(logging.WARNING):
        assert world.session(answer(CUSTOMER, found=[line])).result is RESULT.OK
    assert world.findings() == () and world.items()["parties"] == [CUSTOMER]
    assert "1 line(s) of the findings" in caplog.text and "Geheim" not in caplog.text


def test_known_finding_stands_in_the_job_and_is_not_entered_twice(world: World):
    world.manifest_write([FIRST, MOVED])
    world.session(answer(CUSTOMER, found=[ADDRESSES]))
    [before] = world.findings()
    note = f"- 2026-11-23 14:30 Müller: [{before.id}-] ist egal"
    notes = f"# Notizen\n\n## Änderungen an der Akte\n\n{note}\n"
    (world.folder / human_task.NOTES).write_text(notes, encoding="utf-8")
    world.manifest_write([FIRST, MOVED, SECONDARY])
    again = "contradiction: Address | 1 | weg 9 | 2 | Hauptstr. 1 | Again."
    world.session(answer(found=[again]), run=RUN_2)
    assert f"- {before.id} — settled — Address: Weg 9 (Briefe/neu.txt, 2026-11-20)" in world.jobs[1]
    assert world.findings() == (before,)


def test_finding_entered_during_the_session_stays(world: World):
    world.manifest_write([FIRST, MOVED])
    item, connector = world.item(), world.connector(answer(CUSTOMER, found=[ADDRESSES]))
    other = findings.Finding(
        id="a3f9c1",
        kind=findings.UNCLEAR,
        subject="Other",
        places=(findings.Place(checksum="", rel_path="z.txt", date="", value="soon"),),
        what="When?",
        found_by="workplace",
        found_on="2026-11-23",
    )

    def launch(state, job):
        part = {dossier_parts.FINDINGS: findings.dump([other])}
        dossier_parts.change(world.folder, lambda _: dossier_parts.Change(parts=part))
        return connector.launch(state, job)

    parties_ai.execute(
        world.round,
        world.book,
        dataclasses.replace(connector, launch=launch),
        item,
        run=RUN,
        names=lambda _: NAME,
        values=world.values,
    )
    assert [f.subject for f in world.findings()] == ["Other", "Address"]


# --- Without occurrences, without template -----------------------------------------------------


def test_empty_extract_calls_nothing_and_creates_an_empty_list(
    tmp_path: Path, fake_clock: FakeClock
):
    """No occurrences — no AI, empty list without page, done."""
    world = World(tmp_path)
    world.dossier(occurrences=())
    end = world.session()
    assert end.result is RESULT.OK and world.jobs == []
    assert world.items() == {"parties": []} and world.page() is None
    assert world.steps() == [("parties", "ok")] and world.tasks(RUN_2) == []


def test_empty_extract_leaves_an_existing_list_alone(tmp_path: Path, fake_clock: FakeClock):
    """No occurrences, filled list — it stays byte-identical."""
    world = World(tmp_path)
    world.dossier(occurrences=())
    beforehand = world.list_set({"parties": [CUSTOMER]})
    world.session()
    assert world.list_location.read_bytes() == beforehand and world.jobs == []


def test_empty_extract_writes_the_page_with_the_fields_passed_in(
    tmp_path: Path, fake_clock: FakeClock
):
    """Without occurrences the page has the columns of the set language (passed in by the
    round), not those of the default language."""
    world = World(tmp_path)
    world.dossier(occurrences=())
    world.list_set({"parties": [CUSTOMER]})
    world.session()
    page = world.page()
    assert "- **Firma:** Muster AG" in page and "Company" not in page


def test_mail_headers_alone_go_to_the_ai(tmp_path: Path, fake_clock: FakeClock):
    """Without an occurrence but with mail headers the AI is asked: the senders are addresses."""
    world = World(tmp_path)
    header = manifest.MailHeader(
        rel_path="m.eml", sender="a@muster.de", subject="Frage", date=CHANGE
    )
    world.dossier(occurrences=(), mail_headers=(header,))
    world.session(answer(CUSTOMER))
    assert len(world.jobs) == 1 and "a@muster.de" in world.jobs[0]


def test_missing_extract_calls_nothing(world: World):
    """Without an occurrences entry (case not yet read) no AI and no page."""
    item = world.item()
    world.manifest_write(None)
    end = world.session(answer(CUSTOMER), item=item)
    assert end.result is None and world.jobs == [] and world.page() is None
    assert world.steps() == []


def test_missing_template_calls_nothing_and_stays_open(world: World, tmp_path: Path):
    """Missing template: no AI, error, the message names the template and the setting."""
    missing = tmp_path / "gives_it_not.md"
    end = world.session(
        answer(CUSTOMER), values=dataclasses.replace(world.values, template=str(missing))
    )
    assert end.result is RESULT.ERROR and world.jobs == []
    assert "gives_it_not.md" in end.reason and "features.parties.template" in end.reason
    assert world.items() is None and world.state()["parties_base"] is None


def test_without_configured_template_no_request(world: World):
    """Without a configured template no request."""
    end = world.session(answer(CUSTOMER), values=dataclasses.replace(world.values, template=""))
    assert end.result is RESULT.ERROR and world.jobs == []
    assert "features.parties.template" in end.reason


def test_template_is_in_the_order_with_placeholders(world: World):
    """The template (placeholders filled in), the occurrences and the roles go to the AI."""
    world.template.write_text("Vorlage der Firma {company}.\n", encoding="utf-8")
    world.session(answer(CUSTOMER))
    [text] = world.jobs
    assert "Vorlage der Firma ." in text and "{company}" not in text
    assert "12345 Musterstadt" in text and "Kunde, Auftraggeber, Planer" in text
    assert "\n=== findings\ncontradiction: " in text and "resolved" not in text


# --- Errors and faults -------------------------------------------------------------------------


def test_halt_error_stops_and_writes_nothing(world: World):
    """Limit — no list, not done, the round stops."""
    end = world.session(error_type=domain.AiErrorType.QUOTA)
    assert end.result is RESULT.ENVIRONMENT and end.session.round_end
    assert world.items() is None and world.state()["parties_base"] is None


@pytest.mark.parametrize("text", ["", "   \n"])
def test_empty_answer_is_an_error(world: World, text):
    """Empty answer — no list, failure."""
    end = world.session(text)
    assert end.result is RESULT.ERROR and world.items() is None


@pytest.mark.parametrize("raw", [b"{broken", b'{"parties": "Muster AG"}', b"[]"])
def test_broken_list_is_not_overwritten(world: World, raw):
    """Broken list — no AI, content unchanged, fault."""
    world.list_set(raw=raw)
    end = world.session(answer(CUSTOMER), item=world.item())
    assert end.result is RESULT.ENVIRONMENT and world.jobs == []
    assert world.list_location.read_bytes() == raw and world.page() is None


def test_unreadable_list_is_not_overwritten(world: World, monkeypatch: pytest.MonkeyPatch):
    """List just not readable — no AI, fault, nothing written."""
    beforehand = world.list_set({"parties": [CUSTOMER]})
    item = world.item()
    read = files.read_bytes

    def locked(path):
        if Path(path).name == world.list_location.name:
            raise PermissionError("locked")
        return read(path)

    monkeypatch.setattr(files, "read_bytes", locked)
    end = world.session(answer(PLANNER), item=item)
    monkeypatch.undo()
    assert end.result is RESULT.ENVIRONMENT and "locked" in end.reason
    assert world.jobs == [] and world.list_location.read_bytes() == beforehand


@pytest.mark.parametrize("error_type", [domain.AiErrorType.ENVIRONMENT, domain.AiErrorType.QUOTA])
def test_transient_problem_is_a_fault(world: World, error_type):
    """Network gone, limit — fault, no failure, nothing written."""
    end = world.session(error_type=error_type)
    assert end.result is RESULT.ENVIRONMENT and world.items() is None
    assert world.steps() == [("parties", "environment")]


def test_failed_list_write_is_a_fault(world: World, monkeypatch: pytest.MonkeyPatch):
    """If writing the list fails, it is a fault; nothing is left behind."""
    write = files.write_bytes

    def full(path, data, **more):
        if Path(path).name == world.list_location.name:
            raise OSError(28, "Platte voll")
        return write(path, data, **more)

    monkeypatch.setattr(files, "write_bytes", full)
    end = world.session(answer(CUSTOMER))
    monkeypatch.undo()
    assert end.result is RESULT.ENVIRONMENT and "Platte voll" in end.reason
    assert world.items() is None and world.state()["parties_base"] is None


def test_page_fails_then_it_stays_due_and_is_made_up(world: World, monkeypatch: pytest.MonkeyPatch):
    """If the page fails, the list is there but not the basis: the dossier stays due, and
    the next time the page is created."""
    write = dossier_sheets.write

    def full(folder, sheet, text):
        if sheet == dossier_sheets.PARTIES:
            raise OSError(28, "Platte voll")
        return write(folder, sheet, text)

    monkeypatch.setattr(dossier_sheets, "write", full)
    end = world.session(answer(CUSTOMER))
    monkeypatch.undo()
    assert end.result is RESULT.ENVIRONMENT
    assert world.items()["parties"] == [CUSTOMER] and world.page() is None
    assert world.state()["parties_base"] is None
    world.session(answer(), run=RUN_2)
    assert "\n## Kunde\n" in world.page() and world.items()["parties"] == [CUSTOMER]


@pytest.mark.parametrize(
    ("error_type", "result"),
    [
        (domain.AiErrorType.ENVIRONMENT, RESULT.ENVIRONMENT),
        (domain.AiErrorType.QUOTA, RESULT.ENVIRONMENT),
        (domain.AiErrorType.JOB, RESULT.ERROR),
    ],
)
def test_parties_translates_the_status_and_keeps_the_basis(world: World, error_type, result):
    """Environment and limit are environment, an error of the order is an error; the basis stays,
    nothing is written, the dossier stays due."""
    end = world.session(error_type=error_type)
    assert end.result is result
    assert world.state()["parties_base"] is None and world.items() is None
    assert world.tasks(RUN_2)


def test_error_line_names_the_order_size(world: World, caplog: pytest.LogCaptureFixture):
    """„Prompt is too long“ is an error of the unit: it counts, given up after two attempts;
    the log line names dossier, result and size in KB."""
    with caplog.at_level(logging.WARNING):
        end = world.session(error_type=domain.AiErrorType.JOB)
    assert end.result is RESULT.ERROR
    line = next(r.getMessage() for r in caplog.records if "parties" in r.getMessage())
    assert NAME in line and "error" in line and "KB" in line
    world.session(error_type=domain.AiErrorType.JOB, run=RUN_2)
    assert world.tasks(RUN_3) == []


def test_circuit_breaker_2_does_not_count_the_parties(world: World):
    """Parties do not trigger circuit breaker 2."""
    end = world.session(error_type=domain.AiErrorType.JOB)
    assert end.session.circuit_breaker is None


# --- Work list and follow-up after the dossier session ----------------------------------------


def test_parties_at_tier_2_and_unchanged_extract(world: World):
    """A new extract brings an item at tier 2; the same extract after a new scan is not due;
    if the list is missing with the same checksum, it is refilled."""
    item = world.item()
    assert (
        item.level is task_list.Level.MAINTENANCE and item.category is domain.AiCategory.MAINTENANCE
    )
    world.session(answer(CUSTOMER), item=item)
    world.manifest_write([place()], was_read=datetime(2026, 11, 23, 22, 30))
    assert world.tasks(RUN_2) == []
    world.manifest_write([place(), SECONDARY])
    assert world.item(RUN_2).level is task_list.Level.MAINTENANCE
    world.session(answer(), run=RUN_2)
    world.list_location.unlink()
    assert world.state()["parties_base"] == world.imprint()
    assert world.item(RUN_3).level is task_list.Level.MAINTENANCE
    world.session(answer(), run=RUN_3)
    assert world.items() == {"parties": []}


def test_new_party_in_mail(world: World):
    """New occurrence in a mail — the new role is there, the old ones stay, the AI saw the full
    occurrence; no dossier session ran."""
    world.session(answer(CUSTOMER))
    mail = place("Neu Bau GmbH\nGasse 3\n99999 Neustadt\nneu@neu.de", rel_path="Mails/m.eml")
    world.manifest_write([place(), mail])
    new = {"role": ["Auftraggeber"], "company": "Neu Bau GmbH"}
    world.session(answer(new), run=RUN_2)
    page = world.page()
    assert "## Auftraggeber" in page and "## Kunde" in page
    assert "Neu Bau GmbH\nGasse 3\n99999 Neustadt\nneu@neu.de" in world.jobs[-1]
    assert {s for s, _ in world.steps()} == {"parties"}


def _initial_fill(world: World) -> task_list.Item:
    items = task_list.build(world.round, world.book, now=NIGHT, switch=SWITCH)
    [item] = [p for p in items.item if p.step is STEP.INITIAL_FILL]
    dossier_parts.change(world.folder, lambda _: dossier_parts.Change(state={"base": []}))
    return item


def test_after_initial_fill_the_parties_follow_right_away(tmp_path: Path, fake_clock: FakeClock):
    """After the initial fill of the same dossier the parties follow right away, if due, in
    the same category and as an attempt of their own."""
    world = World(tmp_path)
    world.dossier(filled=False)
    item = dataclasses.replace(
        _initial_fill(world),
        level=task_list.Level.REQUEST,
        category=domain.AiCategory.REQUEST,
        last=True,
    )
    end = parties_ai.after_dossier_session(
        world.round,
        world.book,
        world.connector(answer(CUSTOMER)),
        item,
        RESULT.OK,
        switch=SWITCH,
        run=RUN,
        names=lambda _: NAME,
        values=world.values,
    )
    assert end.result is RESULT.OK and world.items()["parties"] == [CUSTOMER]
    assert world.categories == [domain.AiCategory.REQUEST]
    assert world.steps() == [("parties", "ok")]


@pytest.mark.parametrize(
    ("step", "result"),
    [
        (STEP.INITIAL_FILL, RESULT.ERROR),
        (STEP.REFILL, RESULT.OK),
        (STEP.KEY_FACTS, RESULT.OK),
    ],
)
def test_after_the_dossier_session_only_if_it_succeeded(
    tmp_path: Path, fake_clock: FakeClock, step, result
):
    """Only after a successful initial fill or update."""
    world = World(tmp_path)
    world.dossier(filled=False)
    item = dataclasses.replace(_initial_fill(world), step=step)
    end = parties_ai.after_dossier_session(
        world.round,
        world.book,
        world.connector(answer(CUSTOMER)),
        item,
        result,
        switch=SWITCH,
        run=RUN,
        names=lambda _: NAME,
        values=world.values,
    )
    assert end is None and world.jobs == []


def test_after_the_update_not_if_not_due(world: World):
    """If the parties are done, nothing follows after an update."""
    world.session(answer(CUSTOMER))
    end = parties_ai.after_dossier_session(
        world.round,
        world.book,
        world.connector(answer(PLANNER)),
        dataclasses.replace(_item_from(world), step=STEP.UPDATE),
        RESULT.OK,
        switch=SWITCH,
        run=RUN_2,
        names=lambda _: NAME,
        values=world.values,
    )
    assert end is None and len(world.jobs) == 1


def _item_from(world: World) -> task_list.Item:
    """Any item of the dossier (here the refill), as a template for another step."""
    items = task_list.build(world.round, world.book, now=NIGHT, switch=SWITCH, run=RUN_2)
    return next(p for p in items.item if p.dossier_id == DOSSIER_ID)


# --- Rendering like the project page ------------------------------------------------------------


def _field_page(name, kind, caption, subfields=()):
    return page_shape.Field(
        name=name,
        type=kind,
        value_list="",
        instruction="",
        caption=caption,
        header=False,
        subfields=tuple(subfields),
    )


PERSONS = _field_page(
    "persons",
    "entries",
    "Ansprechpartner",
    [
        _field_page("name", "text", ""),
        _field_page("function", "text", ""),
        _field_page("mail", "text", "E-Mail"),
    ],
)


def test_page_shows_contact_persons_indented():
    items = {
        "parties": [
            {
                "role": ["Auftraggeber"],
                "company": "Muster GmbH",
                "persons": [{"name": "A. Beispiel", "function": "Leitung", "mail": "a@b.de"}],
            }
        ]
    }
    fields = [_field_page("company", "text", "Firma"), PERSONS]
    text = parties_ai.page_text({"num": "4711", "name": "Vorgang"}, items, fields)
    assert "- **Ansprechpartner:**\n  - A. Beispiel · Leitung · E-Mail: a@b.de" in text


def test_whitespace_in_a_value_stays():
    items = {"parties": [{"role": ["Auftraggeber"], "company": "Muster  GmbH"}]}
    text = parties_ai.page_text(
        {"num": "4711", "name": "Vorgang"}, items, [_field_page("company", "text", "Firma")]
    )
    assert "- **Firma:** Muster  GmbH" in text
