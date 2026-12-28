"""Tests of `flows.deep_scan_trace`: lock of the trace, requests, the one full text.

The clock is fixed (Saturday 3 a.m., rest day, hence quiet window); reading uses the real
reader for text files, the deep scan reads `txt`. Where the full text should stop, a given
stop check answers.
"""

import contextlib
import dataclasses
import json
import logging
import os
import shutil
import types
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment import places
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, settings
from vbkb.flows import deep_scan_trace, run
from vbkb.rules import time_rule
from vbkb.storage import analyses, dossier_parts, file_store, inbox, ledger, manifest
from vbkb.tasks import deep_scan, dossier_assignment, reader, web_output

PATTERN = r"^(?P<number>\d{3,5})[ _](?P<name>.+)$"
SATURDAY = datetime(2030, 6, 1, 3, 0, 0)
TUESDAY_10 = datetime(2030, 6, 4, 10, 0, 0)
SATURDAY_13 = datetime(2030, 6, 1, 13, 0, 0)
ACTIVE = SATURDAY - timedelta(days=2)
DORMANT = SATURDAY - timedelta(days=200)
DEPTH_CASE = domain.AttemptType.DEPTH_CASE


def _source(kind: str, order: int) -> dict:
    return {
        "type": kind,
        "number_pattern": PATTERN,
        "name_underscores": False,
        "order": order,
    }


@dataclasses.dataclass
class World:
    location: test_locations.Locations
    general: Path
    fake_clock: FakeClock

    @property
    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.location.config))

    def case(self, rel_path: str, files=None, *, kind="Projekt", time=ACTIVE) -> Path:
        return self.location.case_create(
            kind, rel_path, files or {"Brief.txt": f"{rel_path}\n"}, time=time
        )

    def unit(self, name: str, files: dict[str, str], *, time=DORMANT) -> Path:
        folder = self.general / name
        folder.mkdir(parents=True)
        self.volume_add()
        for file, text in files.items():
            (folder / file).write_text(text, encoding="utf-8")
            test_locations.time_set(folder / file, time)
        return folder

    def volume_add(self) -> None:
        """The general volume joins the config with its first unit (an empty volume would count
        as not reachable in the start check)."""
        volumes = self.location.config_read()["machine"]["volumes"]
        if not any(v["type"] == "Allgemein" for v in volumes):
            volumes.append({"type": "Allgemein", "path": str(self.general)})
            self.location.config_change({"machine": {"volumes": volumes}})

    def sweep(self) -> None:
        run.sweep(self.location.config)

    def full_text(self, **more) -> deep_scan_trace.FullText:
        return deep_scan_trace.full_text(self.round, service=True, **more)

    def request(self, case: str) -> None:
        folder = locations.compose(self.round).inbox
        folder.mkdir(parents=True, exist_ok=True)
        content = {"case": case, "computer": "PC-01", "type": "deep_scan"}
        (folder / f"{case}.json").write_text(json.dumps(content), encoding="utf-8")

    def located(self) -> list[str]:
        location = locations.compose(self.round).inbox
        kind = domain.RequestType.DEEP_SCAN
        return [a.file for a in inbox.requests(location, kind)]

    def book(self) -> ledger.Ledger:
        return ledger.open_ledger(self.location.log_folder)

    def depth(self) -> list[str]:
        """Folder names of the case's deep scans, in their order."""
        return [v.unit.folder_name for v in ledger.attempts(self.book(), types=[DEPTH_CASE])]

    def dossier(self, name: str, kind: str = "Projekt") -> Path:
        return locations.compose(self.round).dossier_folder(kind) / name


@pytest.fixture
def fake_clock(monkeypatch) -> FakeClock:
    posed = FakeClock(SATURDAY)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def world(tmp_path, fake_clock):
    sources = [
        _source("Projekt", 2),
        _source("Angebot", 1),
        {"type": "Allgemein", "only_text": True, "order": 3},
    ]
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={
            "storage": {"sources": sources},
            "machine": {"worker": 1},
            "features": {
                "deep_scan": {"enabled": True, "extensions": ["txt"]},
                "full_text": {"enabled": True},
            },
        },
        example=False,
    )
    general = location.file_store / "Allgemein"
    general.mkdir()
    volumes = [{"type": kind, "path": str(location.volume(kind))} for kind in location.types]
    location.config_change({"machine": {"volumes": volumes}})
    yield World(location=location, general=general, fake_clock=fake_clock)
    if (location.log_folder / ledger.FILE_NAME).exists():
        ledger.close(ledger.open_ledger(location.log_folder))


class Preset:
    """Replaces the stop check: answers in order, then always "continue"."""

    def __init__(self, monkeypatch, answers: list[str | None]) -> None:
        self.answers = list(answers)
        self.questions = 0
        monkeypatch.setattr(deep_scan_trace, "Halt", lambda round_: self)

    def __call__(self) -> str | None:
        self.questions += 1
        return self.answers.pop(0) if self.answers else None


# === Stop check, switch, quiet window ===========================================================


def test_stop_checks_budget_and_window(world, fake_clock):
    world.location.config_change({"features": {"full_text": {"budget_min": 10}}})
    halt = deep_scan_trace.Halt(world.round)
    assert halt() is None
    fake_clock.before_places(timedelta(minutes=10))
    assert halt() == "budget"
    fake_clock.places(TUESDAY_10)
    assert deep_scan_trace.Halt(world.round)() == "window"


def test_full_text_only_in_the_quiet_window(world, fake_clock):
    """Never during the day, in the service neither (two rounds); on the weekend during the day
    too."""
    world.case("1001 Halle")
    world.sweep()
    fake_clock.places(TUESDAY_10)

    for _ in range(2):
        assert world.full_text() == deep_scan_trace.FullText(reason="window")
    assert world.depth() == []

    fake_clock.places(SATURDAY_13)
    assert world.full_text().scanned == ("Projekt 1001 Halle",)


@pytest.mark.parametrize(
    "change",
    [
        {"full_text": {"enabled": False}},
        {"deep_scan": {"enabled": False}},
        {"full_text": {"budget_min": 0}},
    ],
)
def test_full_text_off(world, change):
    """Off by the switch, off without the add-on or without the deep scan, every part on its own,
    and budget 0: only on request."""
    world.case("1001 Halle")
    world.unit("Geräte", {"Liste.txt": "Liste\n"})
    world.sweep()
    world.location.config_change({"features": change})

    for _ in range(2):
        assert world.full_text() == deep_scan_trace.FullText(reason="disabled")
    assert world.depth() == []

    if "budget_min" in change.get("full_text", {}):
        world.request("Geräte")
        deep_scan_trace.request_serve(world.round, service=True)
        assert world.depth() == ["Geräte"]


def test_without_source_with_text_only_no_full_text_of_the_units(world):
    """Without folders without a case only the
    active ones."""
    world.case("1001 Halle")
    world.sweep()
    assert world.full_text().scanned == ("Projekt 1001 Halle",)


# === Queue ======================================================================================


def test_queue_cases_by_source_newest_first_then_units(world):
    """At night quotes before projects, newest first, a dormant case behind the newer ones of its
    source; then the units: priority in its order (case ignored), then the most recently
    changed."""
    world.case("1001 Alt", time=ACTIVE - timedelta(days=5))
    world.case("1002 Neu", time=ACTIVE)
    world.case("1003 Ruht", time=DORMANT)
    world.case("501 Angebot", kind="Angebot", time=ACTIVE - timedelta(days=9))
    world.unit("Alpha", {"a.txt": "a\n"}, time=DORMANT)
    world.unit("Beta", {"b.txt": "b\n"}, time=ACTIVE)
    world.unit("Gamma", {"c.txt": "c\n"}, time=DORMANT)
    world.unit("Delta", {"d.txt": "d\n"}, time=DORMANT + timedelta(days=1))
    world.location.config_change({"features": {"full_text": {"precedence": ["gamma", "ALPHA"]}}})
    world.sweep()

    result = world.full_text()

    assert result.scanned == (
        "Angebot 501 Angebot",
        "Projekt 1002 Neu",
        "Projekt 1001 Alt",
        "Projekt 1003 Ruht",
        "Allgemein Gamma",
        "Allgemein Alpha",
        "Allgemein Beta",
        "Allgemein Delta",
    )
    assert result.reason is None and result.remainder == 0
    assert len(analyses.existing_one(world.dossier("1003 Ruht"))) == 1


def test_dormant_case_already_scanned_is_not_in_the_queue(world, fake_clock):
    """The next night a dormant case with a current deep scan is left out, one read in since is
    scanned."""
    world.case("1001 Ruht", time=DORMANT)
    world.sweep()
    assert world.full_text().scanned == ("Projekt 1001 Ruht",)

    fake_clock.before_places(timedelta(days=1))
    world.case("1002 Ruht auch", time=DORMANT)
    world.sweep()

    assert world.full_text().scanned == ("Projekt 1002 Ruht auch",)
    assert world.depth() == ["1001 Ruht", "1002 Ruht auch"]


def test_once_per_night_and_only_changed_ones_in_the_next(world, fake_clock):
    """Time budget and progress per night (if everything is done, the round does nothing); a
    second round of the same night reads nothing again; units once per night; a current deep
    scan is skipped; the second night computes only changed ones; a case read after its deep
    scan is scanned again; a real deep scan over the whole path."""
    hall = world.case("1001 Halle")
    world.case("1002 Lager")
    world.unit("Geräte", {"Liste.txt": "Liste\n"})
    world.sweep()

    assert len(world.full_text().scanned) == 3
    state = dossier_parts.state_read(world.dossier("1001 Halle"))
    assert state["deep_scan_state"] == clock.time_fact(SATURDAY)
    assert world.full_text().scanned == ()

    fake_clock.places(SATURDAY + timedelta(days=2, hours=20))  # Monday 11 p.m.: new night
    (hall / "Neu.txt").write_text("neu\n", encoding="utf-8")
    test_locations.time_set(hall / "Neu.txt", ACTIVE)
    test_locations.time_set(hall, SATURDAY + timedelta(days=2))
    run.poll(world.location.config)

    assert world.full_text().scanned == ("Projekt 1001 Halle", "Allgemein Geräte")
    rel_paths = sorted(a.rel_path for a in analyses.existing_one(world.dossier("1001 Halle")))
    assert rel_paths == ["Brief.txt", "Neu.txt"]


def test_folder_moved_to_another_main_folder_keeps_its_dossier_there(world, fake_clock):
    """The full text takes the place from the manifest: without a new reading it pulled the
    dossier back every night."""
    folder = world.case("1001 Halle", kind="Angebot")
    world.case("1002 Lager", kind="Angebot")
    world.sweep()
    world.full_text()
    folder.rename(world.location.volume("Projekt") / folder.name)
    fake_clock.places(SATURDAY + timedelta(days=2, hours=20))  # Monday 11 p.m.: new night
    world.sweep()

    world.full_text()

    assert world.dossier("1001 Halle").is_dir()
    assert not world.dossier("1001 Halle", "Angebot").exists()


@pytest.mark.parametrize(("language", "shown"), [("de", "Webausgabe"), ("en", "Web output")])
def test_web_output_after_the_full_text_fails_silently(world, monkeypatch, caplog, language, shown):
    """Residual search R1: name of the by-product from the catalog; log lines always English. The
    overview is written by the full text after scanned units."""
    world.unit("Geräte", {"Liste.txt": "Liste\n"})
    world.sweep()
    world.location.config_change({"language": language})

    def breaks(*arguments, **more):
        raise RuntimeError("broken")

    monkeypatch.setattr(web_output, "overview_write", breaks)
    log.forget_by_products()
    caplog.set_level(logging.INFO)

    assert world.full_text().scanned == ("Allgemein Geräte",)

    assert [what for what, _ in log.failure_by_products()] == [shown]
    assert "web output skipped (broken)" in caplog.text
    assert "end: all done" in caplog.text
    log.forget_by_products()


def test_without_deep_scan_state_it_is_scanned(world):
    """A case that was already
    scanned but whose dossier has no deep scan state is due too."""
    world.case("1001 Halle")
    world.sweep()
    deep_scan_trace.request_serve(world.round, service=True)
    assert world.full_text().scanned == ("Projekt 1001 Halle",)


def test_type_from_the_manifest_and_vanished_folder_drops_out(world):
    """The type comes from the head when folder names are equal, and a row without a folder of
    its type drops out: if the folder is only on the drive of the
    other type, it is not scanned under the wrong type."""
    folder = world.case("1001 Halle")
    world.sweep()
    target = world.location.volume("Angebot") / "1001 Halle"
    folder.rename(target)

    result = world.full_text()

    assert result.scanned == () and result.failed == ()
    assert world.depth() == []


def _loose_files(world) -> None:
    """Two loose files in the general volume next to a folder, all read in."""
    world.case("1001 Halle")
    world.unit("Rechnungen", {"R1.txt": "Rechnung\n"})
    for name in ("Notiz.txt", "Preisliste.txt"):
        (world.general / name).write_text(f"{name}\n", encoding="utf-8")
    world.sweep()


def _analyses(world) -> dict[str, list[str]]:
    """Per free folder in the memory the documents with a full text."""
    root = world.location.memory / "Allgemein"
    return {
        folder.name: sorted(a.rel_path for a in analyses.existing_one(folder))
        for folder in sorted(root.iterdir())
        if folder.is_dir()
    }


def test_loose_files_of_a_volume_are_scanned_without_the_folder_above(world, monkeypatch):
    """The folder above the volume may not exist (a share) or may not be listable."""
    _loose_files(world)
    real = os.scandir

    def scandir(path):
        if Path(path) == world.general.parent:
            raise PermissionError(13, "not listable")
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)

    result = world.full_text()

    assert "Allgemein Allgemein (lose Dateien)" in result.scanned
    assert _analyses(world) == {
        "Allgemein (lose Dateien)": ["Notiz.txt", "Preisliste.txt"],
        "Rechnungen": ["R1.txt"],
    }


def test_loose_files_under_a_former_name_are_not_scanned(world, caplog):
    """After a change of language the old entry would mean the whole volume; it is left out until
    the sweep has replaced it."""
    _loose_files(world)
    world.location.config_change({"language": "en"})
    caplog.set_level(logging.INFO, logger="vbkb")

    result = world.full_text()

    assert "Allgemein Allgemein (lose Dateien)" not in result.scanned
    assert result.failed == ()
    assert "1 left out (first: Allgemein Allgemein (lose Dateien): " in caplog.text
    assert _analyses(world) == {"Allgemein (lose Dateien)": [], "Rechnungen": ["R1.txt"]}

    world.sweep()
    world.full_text()

    assert _analyses(world) == {
        "Allgemein (loose files)": ["Notiz.txt", "Preisliste.txt"],
        "Rechnungen": ["R1.txt"],
    }


@pytest.mark.parametrize("swept", [False, True], ids=["at_once", "after_a_sweep"])
@pytest.mark.parametrize("moved", [False, True], ids=["removed", "other_path"])
def test_loose_files_of_a_volume_no_longer_given_are_not_scanned(world, moved, swept):
    """The volume is taken out of the config or given under another path while the old one can
    still be reached: its former entry never reads the subfolders, also not the excluded ones.
    The ordinary folders are scanned as before."""
    sources = world.location.config_read()["storage"]["sources"]
    sources[-1]["exclude"] = ["Geheim"]
    world.location.config_change({"storage": {"sources": sources}})
    (world.general / "Geheim").mkdir()
    (world.general / "Geheim" / "G.txt").write_text("geheim\n", encoding="utf-8")
    _loose_files(world)
    volumes = world.location.config_read()["machine"]["volumes"]
    volumes = [v for v in volumes if v["type"] != "Allgemein"]
    if moved:
        new = world.location.file_store / "Neu" / "Allgemein"
        shutil.copytree(world.general, new)
        volumes.append({"type": "Allgemein", "path": str(new)})
    world.location.config_change({"machine": {"volumes": volumes}})
    if swept:
        world.sweep()

    result = world.full_text()

    assert result.failed == ()
    texts = _analyses(world)
    assert set(texts["Allgemein (lose Dateien)"]) <= {"Notiz.txt", "Preisliste.txt"}
    assert texts["Rechnungen"] == ["R1.txt"]
    assert set(texts) == {"Allgemein (lose Dateien)", "Rechnungen"}


def test_projects_left_out_are_counted_in_the_closing_line(world, caplog):
    """Cases whose folder cannot be reached get no line of their own: the closing line of the
    round gives their number and the first one with its reason. A folder that is back is scanned
    in the next round."""
    first = world.case("1001 Halle")
    second = world.case("1002 Lager")
    world.sweep()
    away = world.location.file_store / "away"
    away.mkdir()
    first.rename(away / first.name)
    second.rename(away / second.name)
    caplog.set_level(logging.INFO, logger="vbkb")

    result = world.full_text()

    assert result.scanned == () and result.failed == ()
    lines = [r.getMessage() for r in caplog.records if r.name == deep_scan_trace.__name__]
    (closing,) = [line for line in lines if "1001 Halle" in line or "1002 Lager" in line]
    assert "0 scanned, 0 failed, 2 left out (first: Projekt 100" in closing
    assert "), end: all done, open: 0." in closing

    (away / first.name).rename(first)
    caplog.clear()

    assert world.full_text().scanned == ("Projekt 1001 Halle",)
    assert "1 left out (first: Projekt 1002 Lager: " in caplog.text


def _in_the_queue_again(world, folder: Path) -> None:
    """A week later: the folder changed and was read in after its last deep scan."""
    world.fake_clock.places(SATURDAY + timedelta(days=7))
    (folder / "Neu.txt").write_text("neu\n", encoding="utf-8")
    test_locations.time_set(folder / "Neu.txt", ACTIVE)
    test_locations.time_set(folder, ACTIVE)
    world.sweep()


@pytest.mark.parametrize("apart", [timedelta(0), timedelta(minutes=1)])
def test_folder_moved_up_before_the_reading_leaves_the_other_dossier_alone(world, caplog, apart):
    """1001 is gone and 1002 moved up to its name, not read in yet: the dossier of 1001 keeps its
    full texts and gets none of the other folder; after the reading the folder is scanned into
    its own dossier, in the same night."""
    anna = world.case("1001 Beratung", {"Anna.txt": "Anna\n"})
    max_ = world.case("1002 Beratung", {"Max.txt": "Max\n"}, time=ACTIVE + apart)
    world.sweep()
    world.full_text()
    _in_the_queue_again(world, anna)
    dossier = world.dossier("1001 Beratung")
    beforehand = [a.rel_path for a in analyses.existing_one(dossier)]
    assert beforehand == ["Anna.txt"]
    dossiers = {p.name for p in dossier.parent.iterdir()}
    anna.rename(world.location.file_store / "weggelegt")
    max_.rename(anna)

    assert world.full_text().scanned == ()

    assert "Projekt 1001 Beratung not assigned — left out" in caplog.text
    assert [a.rel_path for a in analyses.existing_one(dossier)] == beforehand
    assert {p.name for p in dossier.parent.iterdir()} == dossiers

    world.sweep()

    assert world.full_text().scanned == ("Projekt 1001 Beratung",)
    assert [a.rel_path for a in analyses.existing_one(dossier)] == beforehand
    (new,) = {p.name for p in dossier.parent.iterdir()} - dossiers
    assert [a.rel_path for a in analyses.existing_one(world.dossier(new))] == ["Max.txt"]


def test_volume_not_listable_leaves_the_case_out_until_it_is(world, monkeypatch, caplog):
    """Without a look at the folder nobody knows whose it is: left out, scanned next round."""
    world.case("1001 Halle")
    world.sweep()
    caplog.set_level(logging.INFO, logger="vbkb")

    def refused(path):
        raise domain.Environment(f"File store unreadable: {path}")

    with monkeypatch.context() as patch:
        patch.setattr(file_store, "folder_if_present", refused)
        result = world.full_text()

    assert result.scanned == () and result.failed == ()
    assert "1 left out (first: Projekt 1001 Halle: " in caplog.text
    assert world.full_text().scanned == ("Projekt 1001 Halle",)


def test_server_without_identifier_is_scanned_by_its_path(world, monkeypatch):
    real = file_store._folder
    monkeypatch.setattr(
        file_store, "_folder", lambda path: dataclasses.replace(real(path), identifier=None)
    )
    folder = world.case("1001 Halle")
    world.sweep()
    test_locations.time_set(folder, ACTIVE + timedelta(days=1))

    assert world.full_text().scanned == ("Projekt 1001 Halle",)


# === Budget and stopping ========================================================================


def test_budget_in_the_middle_of_a_case_and_on_in_the_next_round(world, monkeypatch):
    """Stop between documents and go on: the end of the quiet window stops cleanly, also in the
    middle of a unit; a restart in the same night skips what was already read (the stopped one
    comes first)."""
    world.case("1001 Halle", {"A.txt": "a\n", "B.txt": "b\n", "C.txt": "c\n"})
    world.case("1002 Lager", time=ACTIVE - timedelta(days=1))
    world.sweep()
    was_read = []
    real = reader.read

    def tally(path, *, depth, values):
        was_read.append(Path(path).name)
        return real(path, depth=depth, values=values)

    monkeypatch.setattr(reader, "read", tally)
    real_halt = deep_scan_trace.Halt
    # Case, start of the pass, first piece, then the end of the quiet window.
    Preset(monkeypatch, [None, None, None, "window"])

    first = world.full_text()

    assert (first.reason, first.halted, first.remainder) == ("window", "Projekt 1001 Halle", 2)
    dossier = world.dossier("1001 Halle")
    (finished,) = analyses.existing_one(dossier)
    beforehand = finished.path.stat().st_mtime_ns
    assert dossier_parts.state_read(dossier).get("deep_scan_state") is None
    monkeypatch.setattr(deep_scan_trace, "Halt", real_halt)

    secondary = world.full_text()

    assert secondary.scanned == ("Projekt 1001 Halle", "Projekt 1002 Lager")
    assert sorted(was_read) == ["A.txt", "B.txt", "Brief.txt", "C.txt"]  # each exactly once
    assert finished.path.stat().st_mtime_ns == beforehand
    assert dossier_parts.state_read(dossier).get("deep_scan_state")
    third = world.full_text()
    assert (third.reason, third.scanned, third.remainder) == (None, (), 0)


def test_stop_before_the_first_document_in_parallel_too(world, monkeypatch):
    world.location.config_change({"machine": {"worker": 2}})
    world.case("1001 Halle", {"A.txt": "a\n", "B.txt": "b\n", "C.txt": "c\n"})
    world.sweep()
    was_read = []
    monkeypatch.setattr(reader, "read", lambda path, **more: was_read.append(path))
    Preset(monkeypatch, [None, "budget"])

    result = world.full_text()

    assert (result.reason, result.halted) == ("budget", "Projekt 1001 Halle")
    assert was_read == []
    assert analyses.existing_one(world.dossier("1001 Halle")) == []


def test_aborted_unit_is_pending(world, monkeypatch):
    world.unit("Geräte", {f"{n}.txt": f"{n}\n" for n in "ABCD"})
    world.sweep()
    Preset(monkeypatch, [None, None, None, "window"])

    world.full_text()

    page = (world.location.memory / "Web" / "Allgemein.html").read_text(encoding="utf-8")
    assert "ausstehend (3)" in page


def test_given_up_file_of_a_unit_is_done(world, monkeypatch):
    world.unit("Geräte", {f"{n}.txt": f"{n}\n" for n in "ABCDE"})
    real = reader.read

    def broken(path, *, depth, values):
        if Path(path).name == "E.txt":
            raise domain.UnitError("Datei kaputt")
        return real(path, depth=depth, values=values)

    monkeypatch.setattr(reader, "read", broken)
    world.sweep()
    run.sweep(world.location.config, all_=True)

    result = world.full_text()

    assert result.scanned == ("Allgemein Geräte",)
    unit = world.location.memory / "Allgemein" / "Geräte"
    assert "## Volltext" not in analyses.path(unit, "E.txt").read_text(encoding="utf-8")
    assert "## Volltext" in analyses.path(unit, "A.txt").read_text(encoding="utf-8")
    page = (world.location.memory / "Web" / "Allgemein.html").read_text(encoding="utf-8")
    assert "fertig" in page and "ausstehend" not in page


def test_failed_case_does_not_stop_the_full_text(world, monkeypatch):
    """On with the next; the failed one
    counts as done for this night (counted in the ledger)."""
    world.case("1001 Halle")
    world.case("1002 Lager", time=ACTIVE - timedelta(days=1))
    world.sweep()
    real = deep_scan.clean_up.analysis_clean_up

    def clean_up(round_, *, folder, dossier):
        if folder.folder_name == "1001 Halle":
            raise ValueError("broken")
        return real(round_, folder=folder, dossier=dossier)

    monkeypatch.setattr(deep_scan.clean_up, "analysis_clean_up", clean_up)

    result = world.full_text()

    assert result.scanned == ("Projekt 1002 Lager",)
    assert len(result.failed) == 1 and "broken" in result.failed[0]
    assert world.full_text().scanned == ()
    assert world.depth() == ["1001 Halle", "1002 Lager"]


WEEK = [0, 1, 2, 3, 4, 5, 6]


def _rest(rest_days: list[int]) -> time_rule.Rest:
    return time_rule.Rest(start=22, end=4, rest_days=frozenset(rest_days), holiday=frozenset())


@pytest.mark.parametrize(
    ("rest_days", "now", "begin"),
    [
        # Continuous operation: the quiet window, over a weekend of rest days back to Friday
        ([5, 6], TUESDAY_10.replace(hour=3, minute=30), datetime(2030, 6, 3, 22, 0)),
        ([5, 6], SATURDAY_13, datetime(2030, 5, 31, 22, 0)),
        # Energy saving mode: the window never ends, the night is the current day from 22 on
        (WEEK, TUESDAY_10, datetime(2030, 6, 3, 22, 0)),
        (WEEK, TUESDAY_10.replace(hour=23), datetime(2030, 6, 4, 22, 0)),
        (WEEK, SATURDAY, datetime(2030, 5, 31, 22, 0)),
    ],
)
def test_night_begin(rest_days, now, begin):
    """In energy saving mode the night begins at the start of the current day, not 31 days back;
    in continuous operation (also over rest days) at the start of the quiet window as before."""
    assert deep_scan_trace._night_begin(now, _rest(rest_days)) == begin


def test_energy_saving_failed_case_again_the_next_day(world, monkeypatch):
    """In energy saving mode a failed case counts as done only for the current day; the next day
    it is tried again (not only after 31 days)."""
    world.location.config_change({"times": {"rest_days": WEEK}})
    world.case("1001 Halle")
    world.sweep()
    _clean_up_fails(monkeypatch)

    assert len(world.full_text().failed) == 1
    assert world.full_text().failed == ()
    world.fake_clock.before_places(timedelta(days=1))
    assert len(world.full_text().failed) == 1
    assert world.depth() == ["1001 Halle", "1001 Halle"]


def _clean_up_fails(monkeypatch) -> None:
    def clean_up(round_, *, folder, dossier):
        raise ValueError("broken")

    monkeypatch.setattr(deep_scan.clean_up, "analysis_clean_up", clean_up)


# === Requests and lock ==========================================================================


def test_request_between_two_cases_in_the_same_run(world, monkeypatch):
    """A request is served between two cases; both count in one run of the deep scan trace."""
    world.case("1001 Halle")
    world.case("1002 Lager", time=ACTIVE - timedelta(days=1))
    world.case("3000 Ruht", time=DORMANT)
    world.sweep()
    real = deep_scan.scan

    def scan(assignment, **more):
        if assignment.folder.folder_name == "1001 Halle":
            world.request("3000")
        return real(assignment, **more)

    monkeypatch.setattr(deep_scan, "scan", scan)

    result = world.full_text()

    assert world.depth() == ["1001 Halle", "3000 Ruht", "1002 Lager"]
    assert world.located() == []
    assert [b.request.case for b in result.served] == ["3000"]
    runs = {v.run for v in ledger.attempts(world.book(), types=[DEPTH_CASE])}
    assert runs == {result.run}
    begin = ledger.events(world.book(), event=domain.Event.RUN_BEGIN)
    assert (begin[-1].run_type, begin[-1].run) == ("full_text", result.run)


def test_lock_of_the_trace(world, monkeypatch):
    """The trace respects the deep scan lock and holds it during the scan; the deep scan lock is
    independent of the base scan lock; the deep scan run serves the marker and uses its own
    lock."""
    world.case("1001 Halle")
    world.sweep()
    world.request("1001")
    file = deep_scan_trace.lock_file(world.location.work_dir)
    held = locks.take(file)
    try:
        assert world.full_text() == deep_scan_trace.FullText(reason="locked")
        result = deep_scan_trace.request_serve(world.round, service=True)
        assert result.reason == "locked" and world.located() == ["1001.json"]
    finally:
        locks.release(held)
    seen = []
    real = deep_scan.scan

    def scan(assignment, **more):
        seen.append(locks.occupied(file))
        ingest = locks.take(run.lock_file(world.location.work_dir))
        seen.append(ingest is not None)
        locks.release(ingest)
        return real(assignment, **more)

    monkeypatch.setattr(deep_scan, "scan", scan)

    deep_scan_trace.request_serve(world.round, service=True)
    world.full_text()

    assert seen == [True, True]  # the request; the case is due in this night afterwards
    assert world.located() == []
    assert not locks.occupied(file)


def test_no_ai_process_and_nothing_queued(world, monkeypatch):
    """No process is started."""
    world.case("1001 Halle")
    world.sweep()
    places.feed(monkeypatch, "vbkb.base.processes.detached", error=AssertionError("Prozess"))

    assert world.full_text().scanned == ("Projekt 1001 Halle",)
    assert manifest.stock(world.location.work_dir)


# === Awake ======================================================================================


class Holds:
    """Replacement for `processes.awake_held`: records the outermost take and release."""

    def __init__(self) -> None:
        self.depth = 0
        self.events: list[str] = []

    @contextlib.contextmanager
    def held(self) -> Iterator[None]:
        if self.depth == 0:
            self.events.append("take")
        self.depth += 1
        try:
            yield
        finally:
            self.depth -= 1
            if self.depth == 0:
                self.events.append("release")


@pytest.fixture
def holds(monkeypatch) -> Holds:
    recorded = Holds()
    monkeypatch.setattr(processes, "awake_held", recorded.held)
    return recorded


def _depth_at(monkeypatch, holds: Holds, *names: str) -> dict[str, list[int]]:
    """The depth of the hold at every call of the named places."""
    seen: dict[str, list[int]] = {name: [] for name in names}
    for name in names:
        places.feed(
            monkeypatch,
            name,
            error=None,
            action=lambda name=name: seen[name].append(holds.depth),
            permanent=True,
        )
    return seen


def test_full_text_holds_only_with_a_queue(world, holds, monkeypatch):
    """With a queue the full text holds the machine awake over the scans; with an empty queue
    (everything done this night) it does not hold; the trace itself takes no hold. The hold
    begins when the pass really works (its first halt question), so it covers the reading."""
    world.case("1001 Halle")
    world.sweep()
    holds.events.clear()
    seen = _depth_at(monkeypatch, holds, "vbkb.tasks.read_pipeline.read")

    assert world.full_text().scanned == ("Projekt 1001 Halle",)
    assert seen["vbkb.tasks.read_pipeline.read"] == [1]
    assert holds.events == ["take", "release"]

    holds.events.clear()
    assert world.full_text().scanned == ()
    assert holds.events == []


def test_full_text_with_a_case_left_out_does_not_hold(world, holds, monkeypatch, caplog):
    """A case in the queue that is no longer assigned to its dossier is left out without a scan:
    no hold (it stays in the queue, holding would reset the idle timer every round)."""
    world.case("1001 Halle")
    world.sweep()
    holds.events.clear()
    other = types.SimpleNamespace(dossier_id="other", dossier=None)
    monkeypatch.setattr(dossier_assignment, "assign", lambda folders, **more: [other])

    result = world.full_text()

    assert result.scanned == ()
    assert "not assigned — left out" in caplog.text
    assert holds.events == []


def test_given_up_case_in_the_queue_does_not_hold(world, holds, monkeypatch, caplog):
    """A case given up at its state comes into the queue every day in energy saving mode; the
    deep scan leaves it untouched, and it does not hold (that would reset the idle timer every
    round)."""
    world.location.config_change({"times": {"rest_days": WEEK}})
    world.case("1001 Halle")
    world.sweep()
    _clean_up_fails(monkeypatch)
    world.full_text()
    world.fake_clock.before_places(timedelta(days=1))
    world.full_text()
    world.fake_clock.before_places(timedelta(days=1))
    holds.events.clear()

    with caplog.at_level(logging.INFO, logger="vbkb"):
        result = world.full_text()

    assert "given up at this state" in caplog.text
    assert result.scanned == () and result.failed == ()
    assert world.depth() == ["1001 Halle", "1001 Halle"]
    assert holds.events == []


def test_refused_hold_is_a_warning_not_a_failure_of_the_case(world, monkeypatch, caplog):
    """If the system refuses to keep the machine awake, the case is scanned anyway and does not
    count as failed; the log has a warning."""
    world.case("1001 Halle")
    world.sweep()

    @contextlib.contextmanager
    def refused() -> Iterator[None]:
        raise OSError(5, "Zugriff verweigert")
        yield

    monkeypatch.setattr(processes, "awake_held", refused)
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        result = world.full_text()

    assert result.scanned == ("Projekt 1001 Halle",)
    assert result.failed == ()
    assert "Keeping the machine awake failed" in caplog.text


def test_request_in_the_trace_is_held_by_the_requests(world, holds, monkeypatch):
    """A deep scan request without a full text: held by the requests (the trace no longer
    holds); without a request the trace does not even begin."""
    world.case("1001 Halle")
    world.sweep()
    holds.events.clear()
    assert deep_scan_trace.request_serve(world.round, service=True).served == ()
    assert holds.events == []
    world.request("1001")
    seen = _depth_at(monkeypatch, holds, "vbkb.tasks.deep_scan.scan")

    (served,) = deep_scan_trace.request_serve(world.round, service=True).served

    assert served.request.case == "1001"
    assert seen["vbkb.tasks.deep_scan.scan"] == [1]
    assert holds.events == ["take", "release"]


def test_full_text_releases_the_hold_after_a_crash(world, holds, monkeypatch):
    """An abort in the middle of the queue passes through; the hold is released."""
    world.case("1001 Halle")
    world.sweep()
    holds.events.clear()
    places.feed(monkeypatch, "vbkb.tasks.read_pipeline.read")

    with pytest.raises(places.ProcessDies):
        world.full_text()

    assert holds.events == ["take", "release"]
    assert holds.depth == 0
