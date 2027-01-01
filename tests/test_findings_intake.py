"""Tests for `tasks.findings_intake`: enter what the workstations found into the dossiers.

The cases are really read in (`case_read`), the clock is fixed. The files are written by the
workstation; the tests therefore place them by hand.
"""

import dataclasses
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.environment import access, places
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, locks
from vbkb.config import locations, settings
from vbkb.rules import findings
from vbkb.storage import (
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    human_task,
    inbox,
    ledger,
    manifest,
)
from vbkb.tasks import case_read, dossier_assignment, dossier_publish, findings_intake

TIME = datetime(2030, 3, 4, 10, 20, 30)
NOW = datetime(2030, 6, 4, 10, 0, 0)
FILTER = "Amounts below 100 EUR do not matter."
LOGGER = "vbkb.tasks.findings_intake"


@dataclasses.dataclass
class World:
    location: test_locations.Locations
    book: ledger.Ledger

    @property
    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.location.config))

    @property
    def folder(self) -> Path:
        return locations.compose(self.round).inbox / inbox.FINDINGS_FOLDER

    def dossier(self, name: str = "1001_Halle") -> Path:
        """Reads a case with two documents in and returns its dossier."""
        path = self.location.case_create(
            "Projekt", name, {"Order.txt": "18.200 €\n", "Mail/Reply.txt": "18.900 €\n"}, time=TIME
        )
        (listed,) = (o for o in file_store.subfolder(path.parent) if o.name == name)
        folder = dossier_assignment.Folder(
            type="Projekt", folder_name=name, path=path, identifier=listed.identifier
        )
        (assignment,) = dossier_assignment.assign([folder], round_=self.round, book=self.book)
        case_read.read(
            assignment,
            case_read.list_files(assignment.folder, round_=self.round),
            round_=self.round,
            book=self.book,
            run="vorgang-20300304T000001-a1b2c3",
        )
        return assignment.dossier

    def place(self, dossier_id: str, *entries: Any, name: str = "aaaaaa", **fields: Any) -> Path:
        content = {
            "dossier_id": dossier_id,
            "computer": "PC-07",
            "time": "2030-06-03T07:58:00",
            "findings": list(entries),
            **fields,
        }
        return self.place_text(f"{dossier_id}_{name}.json", json.dumps(content))

    def place_text(self, name: str, text: str) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        file = self.folder / name
        file.write_text(text, encoding="utf-8")
        return file

    def run(self) -> int:
        return findings_intake.run(self.round)

    def waiting(self) -> list[str]:
        return sorted(p.name for p in self.folder.glob("*.json"))

    def done(self) -> list[str]:
        """The names without the time of the receipt."""
        return sorted(p.name[:19] for p in (self.folder / inbox.DONE).glob("*.json"))


@pytest.fixture
def world(tmp_path, monkeypatch):
    FakeClock(NOW).insert(monkeypatch, clock)
    source = {
        "type": "Projekt",
        "number_pattern": r"^(?P<number>\d{4})_(?P<name>.+)$",
        "name_underscores": False,
    }
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={
            "storage": {"sources": [source]},
            "machine": {"worker": 1},
            "dossier": {"findings_filter": FILTER},
        },
        example=False,
    )
    book = ledger.open_ledger(location.log_folder)
    yield World(location=location, book=book)
    ledger.close(book)


def _id(dossier: Path) -> str:
    return dossier_key.read(dossier).dossier_id


def _entry(
    id_: str = "a3f9c1",
    *,
    first: str = "18.200 €",
    second: str = "18.900 €",
    paths: tuple[str, str] = ("Order.txt", "Mail/Reply.txt"),
    **fields: Any,
) -> dict[str, Any]:
    return {
        "id": id_,
        "kind": "contradiction",
        "subject": "Sum",
        "places": [
            {"rel_path": paths[0], "value": first},
            {"rel_path": paths[1], "value": second},
        ],
        "what": "Order and reply name different sums.",
        **fields,
    }


def _judgement(text: str = FILTER) -> dict[str, Any]:
    return {"show": False, "reason": "small", "checksum": findings.filter_checksum(text)}


def _listed(dossier: Path) -> tuple[findings.Finding, ...]:
    name = dossier_parts.FINDINGS
    return findings.load(dossier_parts.read(dossier, [name]).parts[name])


# --- Enter --------------------------------------------------------------------------------------


def test_a_finding_gets_checksum_and_date_from_the_manifest(world):
    dossier = world.dossier()
    world.place(_id(dossier), _entry())

    assert world.run() == 1

    (item,) = _listed(dossier)
    case = manifest.read(world.location.work_dir, _id(dossier))
    known = {file.rel_path: file.checksum for file in case.files}
    assert item.id == "a3f9c1"
    assert item.places == (
        findings.Place(
            checksum=known["Order.txt"], rel_path="Order.txt", date="2030-03-04", value="18.200 €"
        ),
        findings.Place(
            checksum=known["Mail/Reply.txt"],
            rel_path="Mail/Reply.txt",
            date="2030-03-04",
            value="18.900 €",
        ),
    )
    assert (item.found_by, item.found_on) == ("PC-07", "2030-06-03")
    assert item.resolved is None and item.filter is None
    assert world.waiting() == []
    assert world.done() == [f"{_id(dossier)}_aaaaaa"]


def test_137_findings_in_one_file(world):
    dossier = world.dossier()
    entries = [
        _entry(f"a{n:05x}", first=f"{n},00 €", second=f"{n + 1000},00 €") for n in range(1, 138)
    ]
    world.place(_id(dossier), *entries)

    assert world.run() == 1
    assert [item.id for item in _listed(dossier)] == [entry["id"] for entry in entries]


def test_two_workstations_report_the_same(world):
    dossier = world.dossier()
    world.place(_id(dossier), _entry("a3f9c1"), name="aaaaaa")
    swapped = _entry(
        "b00000", first="18.900,00 EUR", second="18200 €", paths=("Mail/Reply.txt", "Order.txt")
    )
    world.place(_id(dossier), swapped, name="bbbbbb", computer="PC-08")

    assert world.run() == 2

    (item,) = _listed(dossier)
    assert (item.id, item.also, item.found_by) == ("a3f9c1", ("b00000",), "PC-07")


def test_the_older_file_comes_first(world):
    dossier = world.dossier()
    world.place(_id(dossier), _entry("a3f9c1"), name="aaaaaa", time="2030-06-03T09:00:00")
    world.place(_id(dossier), _entry("b00000"), name="bbbbbb", time="2030-06-03T08:00:00")
    world.run()
    assert _listed(dossier)[0].id == "b00000"


def test_a_note_written_before_settles_the_finding_at_once(world):
    dossier = world.dossier()
    blocks = dossier_publish.notes_blocks()
    (dossier / human_task.NOTES).write_text(
        f"# Notes\n\n## {blocks.open}\n\n- 2030-06-03 08:00 Meier: [a3f9c1] 18.900 €\n\n"
        f"{blocks.end}\n",
        encoding="utf-8",
    )
    world.place(_id(dossier), _entry())
    world.run()

    (item,) = _listed(dossier)
    marks = findings.marks(human_task.note_read(dossier, blocks), [item])
    assert findings.state(item, marks, findings.filter_checksum(FILTER)) is findings.State.SETTLED


def test_a_document_not_yet_read_in_counts_with_its_path(world):
    dossier = world.dossier()
    world.place(_id(dossier), _entry(paths=("Order.txt", "New/Today.txt")))
    world.run()
    assert _listed(dossier)[0].places[1] == findings.Place(
        checksum="", rel_path="New/Today.txt", date="", value="18.900 €"
    )


def test_a_path_in_windows_form_finds_its_document(world):
    dossier = world.dossier()
    world.place(_id(dossier), _entry(paths=("Order.txt", "Mail\\Reply.txt")))
    world.run()
    place = _listed(dossier)[0].places[1]
    assert place.rel_path == "Mail/Reply.txt" and place.checksum


@pytest.mark.parametrize(
    ("reported", "listed"),
    [
        ("1:50 Grundriss.pdf", "1:50 Grundriss.pdf"),
        ("1:50 Plans\\Grundriss.pdf", "1:50 Plans/Grundriss.pdf"),
    ],
)
def test_a_file_of_the_manifest_is_usable_though_it_looks_like_a_drive(
    world, monkeypatch, reported, listed
):
    """Under Linux a name may have a colon at second place; no Windows file can, so the manifest
    is made up."""
    dossier = world.dossier()
    case = manifest.read(world.location.work_dir, _id(dossier))
    plan = dataclasses.replace(case.files[0], rel_path=listed)
    case = dataclasses.replace(case, files=(*case.files, plan))
    monkeypatch.setattr(manifest, "read", lambda *_: case)
    world.place(_id(dossier), _entry(paths=(reported, "Order.txt")))

    assert world.run() == 1

    place = _listed(dossier)[0].places[0]
    assert (place.rel_path, place.checksum) == (listed, plan.checksum)


def test_without_manifest_the_paths_are_enough(world, monkeypatch):
    dossier = world.dossier()
    monkeypatch.setattr(manifest, "read", lambda *_: None)
    world.place(_id(dossier), _entry())
    assert world.run() == 1
    assert [p.checksum for p in _listed(dossier)[0].places] == ["", ""]


def test_page_and_web_page_are_rebuilt(world):
    dossier = world.dossier()
    assert not (dossier / dossier_sheets.WEB_PAGE).exists()  # only the run writes it
    page = (dossier / dossier_sheets.PAGE).read_bytes()
    (dossier / dossier_sheets.PAGE).write_text("old", encoding="utf-8")
    world.place(_id(dossier), _entry())
    world.run()
    assert (dossier / dossier_sheets.PAGE).read_bytes() == page
    assert (dossier / dossier_sheets.WEB_PAGE).is_file()


def test_no_attempt_in_the_ledger(world):
    dossier = world.dossier()
    before = len(ledger.attempts(world.book, types=list(domain.AttemptType)))
    world.place(_id(dossier), _entry())
    world.run()
    assert len(ledger.attempts(world.book, types=list(domain.AttemptType))) == before


# --- Judgement ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("today", "sent", "taken"),
    [(FILTER, FILTER, True), (FILTER, "an older text", False), ("", "", False)],
)
def test_a_judgement_counts_only_with_the_filter_text_of_today(world, today, sent, taken):
    world.location.config_change({"dossier": {"findings_filter": today}})
    dossier = world.dossier()
    world.place(_id(dossier), _entry(filter=_judgement(sent)))
    world.run()
    (item,) = _listed(dossier)
    assert (item.filter is not None) is taken


def test_a_judgement_of_today_replaces_an_old_one(world):
    dossier = world.dossier()
    world.place(_id(dossier), _entry(filter=_judgement()))
    world.run()
    new = "Only dates matter."
    world.location.config_change({"dossier": {"findings_filter": new}})
    world.place(_id(dossier), _entry(filter=_judgement(new)))
    world.run()
    (item,) = _listed(dossier)
    assert item.filter == findings.Judgement(**_judgement(new))


def test_what_only_the_scan_machine_says_is_not_taken_over(world):
    dossier = world.dossier()
    resolved = {"rel_path": "Order.txt", "reason": "newer", "on": "2030-06-03"}
    world.place(_id(dossier), _entry(resolved=resolved, touched=resolved, also=["c00000"]))
    world.run()
    (item,) = _listed(dossier)
    assert item.resolved is None and item.touched is None and item.also == ()


# --- Unusable -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        _entry("b00000", paths=("../1002_Other/Order.txt", "Order.txt")),
        _entry("b00000", paths=("Mail\\..\\..\\Order.txt", "Order.txt")),
        _entry("b00000", paths=("C:\\Order.txt", "Order.txt")),
        _entry("b00000", paths=("/etc/Order.txt", "Order.txt")),
        _entry("B0"),
        _entry("b00000", kind="other"),
        "text",
    ],
)
def test_an_unusable_finding_costs_only_itself(world, caplog, bad):
    dossier = world.dossier()
    world.place(_id(dossier), bad, _entry())
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert world.run() == 1
    assert [item.id for item in _listed(dossier)] == ["a3f9c1"]
    assert world.waiting() == [] and len(world.done()) == 1
    assert "1 of 2" in caplog.text
    assert "18.200" not in caplog.text and "Order.txt" not in caplog.text


def test_a_broken_file_does_not_hold_up_the_next(world, caplog):
    dossier = world.dossier()
    id_ = _id(dossier)
    world.place_text(f"{id_}_000000.json", "{broken secret")
    world.place(id_, _entry(), name="bbbbbb")
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert world.run() == 1
    assert len(_listed(dossier)) == 1
    assert world.waiting() == []
    assert world.done() == [f"{id_}_000000", f"{id_}_bbbbbb"]
    assert f"{id_}_000000.json" in caplog.text and "secret" not in caplog.text


def test_unknown_dossier_goes_to_done(world, caplog):
    dossier = world.dossier()
    world.place("0" * 12, _entry())
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert world.run() == 0
    assert world.waiting() == [] and world.done() == [f"{'0' * 12}_aaaaaa"]
    assert _listed(dossier) == ()
    assert "unknown" in caplog.text


def test_unknown_dossier_waits_while_a_key_is_unreadable(world):
    """The broken key may be the one of this dossier."""
    dossier = world.dossier()
    id_ = _id(dossier)
    key = dossier_key.file(dossier)
    content = key.read_bytes()
    key.write_text("{broken", encoding="utf-8")
    world.place(id_, _entry())
    assert world.run() == 0
    assert len(world.waiting()) == 1

    key.write_bytes(content)
    assert world.run() == 1
    assert len(_listed(dossier)) == 1


def test_an_excluded_dossier_gets_nothing(world):
    dossier = world.dossier()
    dossier_parts.change(dossier, lambda _: dossier_parts.Change(state={"excluded": "2030-06-01"}))
    world.place(_id(dossier), _entry())
    assert world.run() == 0
    assert _listed(dossier) == () and world.waiting() == []


# --- Stays --------------------------------------------------------------------------------------


def test_locked_dossier_the_file_stays_and_the_next_round_enters_it(world, monkeypatch):
    """Tried once per round, however many files wait for it; other dossiers go on."""
    hall, tower = world.dossier(), world.dossier("1002_Tower")
    for name in ("aaaaaa", "bbbbbb"):
        world.place(_id(hall), _entry(), name=name)
    world.place(_id(tower), _entry())
    tries = []
    short = locks.short

    def occupied(path, **more):
        if Path(path).parent.parent == hall:
            tries.append(path)
            raise locks.Occupied(11, "lock not obtained", str(path))
        return short(path, **more)

    with monkeypatch.context() as patch:
        patch.setattr(locks, "short", occupied)
        assert world.run() == 1
    assert len(tries) == 1
    assert world.waiting() == [f"{_id(hall)}_aaaaaa.json", f"{_id(hall)}_bbbbbb.json"]
    assert _listed(hall) == () and len(_listed(tower)) == 1

    assert world.run() == 2
    assert len(_listed(hall)) == 1 and world.waiting() == []


def test_locked_file_costs_only_itself(world):
    dossier = world.dossier()
    file = world.place(_id(dossier), _entry(), name="aaaaaa")
    world.place(_id(dossier), _entry("b00000", first="1,00 €"), name="bbbbbb")
    with access.locked(file):
        assert world.run() == 1
    assert [item.id for item in _listed(dossier)] == ["b00000"]
    assert world.waiting() == [file.name]


def test_failed_web_page_leaves_the_file_and_the_repetition_changes_nothing(world, monkeypatch):
    dossier = world.dossier()
    world.place(_id(dossier), _entry())
    places.feed(monkeypatch, "vbkb.tasks.dossier_publish.web_page", error=OSError("share gone"))
    assert world.run() == 0
    assert len(world.waiting()) == 1
    before = _listed(dossier)

    assert world.run() == 1
    assert _listed(dossier) == before and len(before) == 1
    assert world.waiting() == []


def test_program_error_costs_only_this_file(world, monkeypatch):
    dossier = world.dossier()
    world.place(_id(dossier), _entry(), name="aaaaaa")
    world.place(_id(dossier), _entry("b00000", first="1,00 €"), name="bbbbbb")
    places.feed(monkeypatch, "vbkb.rules.findings.insert", error=RuntimeError("broken"))
    assert world.run() == 1
    assert [item.id for item in _listed(dossier)] == ["b00000"]
    assert world.waiting() == [f"{_id(dossier)}_aaaaaa.json"]


def test_memory_gone_keeps_the_files(world, monkeypatch):
    dossier = world.dossier()
    world.place(_id(dossier), _entry())
    places.feed(monkeypatch, "vbkb.storage.dossier_key.read_all", error=OSError("share gone"))
    with pytest.raises(OSError):
        world.run()
    assert len(world.waiting()) == 1


def test_nothing_waiting_reads_no_key(world, monkeypatch):
    place = places.with_write(monkeypatch, "vbkb.storage.dossier_key.read_all")
    assert world.run() == 0
    assert place.calls == []
