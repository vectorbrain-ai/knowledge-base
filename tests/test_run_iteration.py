"""Tests for `flows.run`, sweep and poll.

Sweep: all cases (without `starting_at_year` and unknown ones under `only_known`), clean-up
first, then quote search, web output and folder directory. Poll: only the active set, folders
without a manifest and folders with a changed folder time; it never cleans up. Both read only
what is due, changed cases first, then the youngest; start and end are in the system log with the
run kind. Manual runs write no heartbeat.
"""

import contextlib
import dataclasses
import logging
import re
import sys
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import access, places
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, settings
from vbkb.flows import run
from vbkb.rules import findings, time_rule
from vbkb.storage import (
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    ledger,
    manifest,
    pulse,
    web_folder,
)
from vbkb.tasks import case_read, dossier_publish

PATTERN = r"^(?P<number>\d{3,5})[ _](?P<name>.+)$"
NOW = datetime.now().replace(microsecond=0)
FRESH = NOW - timedelta(days=1)
DORMANT = NOW - timedelta(days=200)

needs_windows = pytest.mark.skipif(sys.platform != "win32", reason="Sperren gibt es nur hier")


def _source(kind: str, **more) -> dict:
    return {"type": kind, "number_pattern": PATTERN, "name_underscores": False, **more}


@dataclasses.dataclass
class World:
    test_locations: test_locations.Locations

    @property
    def config(self) -> Path:
        return self.test_locations.config

    @property
    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.test_locations.config))

    @property
    def location(self) -> locations.Locations:
        return locations.compose(self.round)

    def case(
        self, kind: str, rel_path: str, files: dict | None = None, *, time: datetime = DORMANT
    ) -> Path:
        return self.test_locations.case_create(
            kind, rel_path, files or {"a.txt": f"{rel_path}\n"}, time=time
        )

    def file(self, case: Path, rel_path: str, content: str, *, time: datetime, folder=None):
        file = case / rel_path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
        test_locations.time_set(file, time)
        if folder is not None:
            test_locations.time_set(case, folder)

    def sweep(self, **more) -> run.Iteration:
        return run.sweep(self.config, **more)

    def poll(self, **more) -> run.Iteration:
        return run.poll(self.config, **more)

    def dossiers(self, kind: str) -> list[str]:
        folder = self.location.dossier_folder(kind)
        if not folder.exists():
            return []
        return sorted(p.name for p in folder.iterdir() if p.is_dir())

    def dossier(self, kind: str, name: str) -> Path:
        return self.location.dossier_folder(kind) / name

    def book(self) -> ledger.Ledger:
        return ledger.open_ledger(self.test_locations.log_folder)

    def attempts(self) -> list[domain.Attempt]:
        return ledger.attempts(self.book(), types=[domain.AttemptType.CASE])

    def was_read(self) -> list[str]:
        """Folder names of the case attempts, in their order."""
        return [v.unit.folder_name for v in self.attempts()]

    def events(self) -> list[domain.SystemEvent]:
        return ledger.events(self.book())

    def stock(self) -> dict[str, manifest.StockEntry]:
        return manifest.stock(self.test_locations.work_dir)

    def manifests(self) -> list[str]:
        return sorted(e.header.folder_name for e in self.stock().values())

    def index(self, kind: str, name: str) -> str:
        return (self.dossier(kind, name) / dossier_sheets.DOCUMENT_INDEX).read_text(
            encoding="utf-8"
        )


@pytest.fixture
def world(tmp_path):
    config = {
        "storage": {
            "sources": [
                _source("Projekt", collection_folder=[{"pattern": r"^Archiv (?P<year>\d{4})"}]),
                _source("Angebot"),
            ]
        },
        "machine": {"worker": 2},
    }
    location = test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)
    yield World(test_locations=location)
    if (location.log_folder / ledger.FILE_NAME).exists():
        ledger.close(ledger.open_ledger(location.log_folder))


def _all_files(*folder: Path) -> dict[Path, int]:
    return {
        path: path.stat().st_mtime_ns
        for root in folder
        for path in root.rglob("*")
        if path.is_file()
    }


# === Sweep ======================================================================================


def test_sweep_reads_all_cases_with_system_log(world):
    """Every case is read,
    even dormant ones; start and end in the system log with run kind `sweep`, end without text."""
    world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    world.case("Angebot", "25001_Anfrage")

    result = world.sweep()

    assert result.outcome is run.Outcome.FINISHED
    assert result.run_type == time_rule.RUN_TYPE_SWEEP
    assert re.fullmatch(r"sweep-\d{8}T\d{6}-[0-9a-f]{6}", result.run)
    assert world.dossiers("Projekt") == ["1001_Halle", "1002_Lager"]
    assert world.dossiers("Angebot") == ["25001_Anfrage"]
    assert (world.dossier("Projekt", "1001_Halle") / dossier_sheets.PAGE).is_file()
    assert len(result.was_read) == 3 and result.failed == ()
    begin, end = world.events()
    assert (begin.event, end.event) == (
        domain.Event.RUN_BEGIN,
        domain.Event.RUN_FINISH,
    )
    for entry in (begin, end):
        assert (entry.process, entry.run_type, entry.run) == (
            domain.Process.HAND,
            time_rule.RUN_TYPE_SWEEP,
            result.run,
        )
    assert end.text is None
    assert {v.run for v in world.attempts()} == {result.run}
    assert not locks.occupied(run.lock_file(world.test_locations.work_dir))


def test_second_sweep_unchanged_reads_and_hashes_nothing(world, monkeypatch):
    """Same file list against the manifest → nothing due."""
    world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    world.sweep()
    read = places.trap(monkeypatch, "vbkb.tasks.case_read.read")
    totals = places.trap(monkeypatch, "vbkb.storage.file_store.checksum_read")

    result = world.sweep()

    assert result.outcome is run.Outcome.FINISHED
    assert result.was_read == ()
    assert read.calls == [] and totals.calls == []


@pytest.mark.parametrize("change", ["new", "rel_path", "size", "date"])
def test_change_makes_only_the_affected_case_due(world, change):
    """A new file, a vanished file, a changed size or a changed time flags only the affected
    case."""
    hall = world.case("Projekt", "1001_Halle", {"a.txt": "eins\n", "b.txt": "zwei\n"})
    world.case("Projekt", "1002_Lager")
    world.sweep()
    if change == "new":
        world.file(hall, "Unter/c.txt", "drei\n", time=DORMANT)
    elif change == "rel_path":
        (hall / "b.txt").unlink()
    elif change == "size":
        world.file(hall, "b.txt", "zwei und mehr\n", time=DORMANT)
    else:
        test_locations.time_set(hall / "b.txt", DORMANT + timedelta(hours=1))
    test_locations.time_set(hall, DORMANT)

    result = world.sweep()

    assert world.was_read()[2:] == ["1001_Halle"]
    assert result.was_read == ("Projekt 1001_Halle",)


def test_office_lock_file_is_no_change(world):
    """`~$Brief.docx` changes nothing, the dossier stays byte-identical and names the lock
    file nowhere."""
    hall = world.case("Projekt", "1001_Halle", {"Brief.txt": "Brief\n"})
    world.sweep()
    beforehand = _all_files(world.dossier("Projekt", "1001_Halle"))
    world.file(hall, "~$Brief.txt", "Besitzer\n", time=DORMANT)
    test_locations.time_set(hall, DORMANT)

    assert world.sweep().was_read == ()
    (hall / "~$Brief.txt").unlink()
    test_locations.time_set(hall, DORMANT)
    assert world.sweep().was_read == ()

    assert _all_files(world.dossier("Projekt", "1001_Halle")) == beforehand
    for sheet in world.dossier("Projekt", "1001_Halle").rglob("*.md"):
        assert "~$" not in sheet.read_text(encoding="utf-8")


def test_all_reads_unchanged_too_and_takes_over_checksums(world, monkeypatch):
    """`--all`: every case is read, but the checksum is taken over from
    the manifest when date and size are the same."""
    world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    world.sweep()
    totals = places.with_write(monkeypatch, "vbkb.storage.file_store.checksum_read")

    result = world.sweep(all_=True)

    assert sorted(result.was_read) == ["Projekt 1001_Halle", "Projekt 1002_Lager"]
    assert len(world.attempts()) == 4
    assert totals.calls == []


def test_one_reads_only_the_next_pending_case(world):
    """`--one`: only the next pending case (the newest file first)."""
    world.case("Projekt", "1001_Halle", time=DORMANT)
    world.case("Projekt", "1002_Lager", time=FRESH)

    assert world.sweep(one=True).was_read == ("Projekt 1002_Lager",)
    assert world.sweep(one=True).was_read == ("Projekt 1001_Halle",)
    assert world.sweep(one=True).was_read == ()


def test_newest_file_first(world):
    """The most recently changed case first; for equal age by rank of the source, highest number
    first, cases from collection folders last."""
    world.case("Projekt", "1001_Alt", time=DORMANT)
    world.case("Projekt", "1002_Mitte", time=DORMANT + timedelta(days=50))
    world.case("Projekt", "1000_Neu", time=FRESH)
    world.case("Projekt", "Archiv 2022/0900_Archiv", time=FRESH - timedelta(days=5))
    world.case("Projekt", "0950_Gleich", time=FRESH - timedelta(days=5))
    world.case("Angebot", "0990_Gleich", time=FRESH - timedelta(days=5))

    world.sweep()

    assert world.was_read() == [
        "1000_Neu",
        "0950_Gleich",
        "0990_Gleich",
        "Archiv 2022/0900_Archiv",
        "1002_Mitte",
        "1001_Alt",
    ]


def test_empty_case_does_not_abort_the_run(world):
    """A new, empty project folder (e.g. from a template) aborts nothing; its age is that of the
    folder."""
    world.test_locations.case_create("Projekt", "1002_Leer", {}, time=FRESH)
    world.case("Projekt", "1001_Halle", time=DORMANT)

    world.sweep()

    assert world.was_read() == ["1002_Leer", "1001_Halle"]


def test_same_number_one_dossier_per_folder(world):
    world.case("Projekt", "100 Muster-Anfrage")
    world.case("Projekt", "200 Nur Anfrage")
    world.case("Angebot", "100 Muster")

    world.sweep()

    assert world.dossiers("Projekt") == ["100 Muster-Anfrage", "200 Nur Anfrage"]
    assert world.dossiers("Angebot") == ["100 Muster"]
    ids = {v.dossier_id for v in world.attempts()}
    assert len(ids) == 3


def test_folder_gone_dossier_stays(world):
    """The dossier stays
    completely in place in the sweep and in the list."""
    world.case("Projekt", "1001_Halle")
    warehouse = world.case("Projekt", "1002_Lager")
    world.sweep()
    dossier = world.dossier("Projekt", "1002_Lager")
    beforehand = {p: p.read_bytes() for p in dossier.rglob("*") if p.is_file()}
    for path in sorted(warehouse.rglob("*"), reverse=True):
        path.unlink() if path.is_file() else path.rmdir()
    warehouse.rmdir()

    world.sweep()

    assert {p: p.read_bytes() for p in dossier.rglob("*") if p.is_file()} == beforehand
    assert "1002_Lager" in world.manifests()
    items = (world.test_locations.memory / "Web").glob("*.html")
    assert any("1002_Lager" in page.read_text(encoding="utf-8") for page in items)


# === Collection folder, `starting_at_year`, `only_known` ========================================


def _collect(world: World, **rule) -> None:
    world.test_locations.config_change(
        {
            "storage": {
                "sources": [
                    _source("Projekt", collection_folder=[{"pattern": r"^Archiv", **rule}]),
                    _source("Angebot"),
                ]
            }
        }
    )


def test_only_known_off_reads_everything(world):
    _collect(world, only_known=False)
    world.case("Projekt", "Archiv/300 Alt")
    world.case("Projekt", "400 Neu")

    world.sweep()

    assert world.dossiers("Projekt") == ["300 Alt", "400 Neu"]


def test_only_known_on_keeps_unknown_ones_out(world):
    """Neither sweep nor
    poll reads the unknown case; `--case` does."""
    _collect(world, only_known=True)
    world.case("Projekt", "Archiv/300 Alt")
    world.case("Projekt", "400 Neu")

    world.sweep()
    world.poll()

    assert world.dossiers("Projekt") == ["400 Neu"]
    assert run.case(world.config, "300").outcome is run.Outcome.WAS_READ
    assert world.dossiers("Projekt") == ["300 Alt", "400 Neu"]


def test_only_known_known_ones_stay_in_the_stock(world):
    """Known cases in the collection
    folder are still read and keep their manifest, even after the manifest was lost (the key of
    the dossier decides); a new unknown one stays out."""
    archive = world.case("Projekt", "Archiv 2022 (6212-6271)/6215 Torfeld")
    world.case("Projekt", "Archiv 2022 (6212-6271)/6216 Ostau")
    world.sweep()
    _collect(world, only_known=True)
    world.case("Projekt", "Archiv 2022 (6212-6271)/6223 Neu")
    world.file(archive, "neu.txt", "neu\n", time=DORMANT)
    dossier_id = dossier_key.read(world.dossier("Projekt", "6216 Ostau")).dossier_id
    manifest.delete(world.test_locations.work_dir, dossier_id)

    result = world.sweep()

    assert sorted(result.was_read) == [
        "Projekt Archiv 2022 (6212-6271)/6215 Torfeld",
        "Projekt Archiv 2022 (6212-6271)/6216 Ostau",
    ]
    assert world.dossiers("Projekt") == ["6215 Torfeld", "6216 Ostau"]
    assert len(world.manifests()) == 2
    assert "neu.txt" in world.index("Projekt", "6215 Torfeld")


def test_starting_at_year_not_by_itself(world):
    """No run reads collection folders before `starting_at_year` by itself."""
    world.test_locations.config_change(
        {
            "storage": {
                "sources": [
                    _source(
                        "Projekt",
                        collection_folder=[
                            {"pattern": r"^Alt (?P<year>\d{4})", "starting_at_year": 2020}
                        ],
                    ),
                    _source("Angebot"),
                ]
            }
        }
    )
    world.case("Projekt", "Alt 2010/301 Uralt", time=FRESH)
    world.case("Projekt", "Alt 2021/302 Jung", time=FRESH)

    world.sweep()
    world.poll()

    assert world.dossiers("Projekt") == ["302 Jung"]


# === Exclusion, lock, clean-up ==================================================================


def test_excluded_and_blocked_cases_get_no_dossier(world):
    """Exclusion (also in the collection folder; a whole collection folder in different spelling)
    and blocklist (by ID, also after renaming; by path without ID)."""
    world.case("Projekt", "Archiv 2022/4711 Garantie")
    world.case("Projekt", "Archiv 2022/4712 Frei")
    world.case("Projekt", "Archiv 2023/4800 Alles")
    world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    world.case("Projekt", "1003_Werk")
    identifier = {
        o.name: o.identifier for o in file_store.subfolder(world.test_locations.volume("Projekt"))
    }["1003_Werk"]
    world.test_locations.config_change(
        {
            "storage": {
                "blocklist": [
                    {"type": "Projekt", "rel_path": "1001_Halle"},
                    {"type": "Projekt", "rel_path": "", "identifier": identifier},
                ],
                "sources": [
                    _source(
                        "Projekt",
                        collection_folder=[{"pattern": r"^Archiv (?P<year>\d{4})"}],
                        exclude=["archiv 2022/4711 garantie", "ARCHIV 2023"],
                    ),
                    _source("Angebot"),
                ],
            }
        }
    )
    volume = world.test_locations.volume("Projekt")
    (volume / "1003_Werk").rename(volume / "1004_Werk")

    world.sweep()
    world.poll()

    assert world.dossiers("Projekt") == ["1002_Lager", "4712 Frei"]
    assert world.manifests() == ["1002_Lager", "Archiv 2022/4712 Frei"]


def test_excluded_subfolder_missing_and_sweep_cleans_nothing_without_list(world):
    """An excluded subfolder is nowhere; with an empty list everything is captured and the sweep
    removes nothing."""
    world.case("Projekt", "1001_Halle", {"Privat/geheim.txt": "x\n", "offen.txt": "y\n"})
    world.case("Projekt", "1002_Lager", {"Privat/auch.txt": "z\n"})

    world.sweep()
    assert "geheim.txt" in world.index("Projekt", "1001_Halle")
    world.sweep()
    assert world.manifests() == ["1001_Halle", "1002_Lager"]

    world.test_locations.config_change(
        {"storage": {"sources": [_source("Projekt", exclude=["*/Privat"]), _source("Angebot")]}}
    )
    world.sweep()

    index = world.index("Projekt", "1001_Halle")
    assert "geheim.txt" not in index and "Privat" not in index and "offen.txt" in index
    assert not (world.dossier("Projekt", "1001_Halle") / "Privat").exists()
    assert world.manifests() == ["1001_Halle", "1002_Lager"]


def _locks(world: World, rel_path: str | None) -> None:
    entries = [] if rel_path is None else [{"type": "Projekt", "rel_path": rel_path}]
    world.test_locations.config_change({"storage": {"blocklist": entries}})


def test_poll_does_not_clean_up_only_the_sweep_and_unblocked_comes_back(world):
    """The poll cleans nothing up; the sweep cleans with a note; unblocked: note gone, case back
    in the stock and in the list, files back again."""
    world.case("Projekt", "1001_Halle", time=FRESH)
    world.case("Projekt", "1002_Lager", time=FRESH)
    world.sweep()
    dossier = world.dossier("Projekt", "1001_Halle")
    _locks(world, "1001_Halle")

    world.poll()
    assert world.manifests() == ["1001_Halle", "1002_Lager"]
    assert (dossier / dossier_sheets.DOCUMENT_INDEX).is_file()

    world.sweep()
    assert world.manifests() == ["1002_Lager"]
    assert not (dossier / dossier_sheets.DOCUMENT_INDEX).exists()
    assert dossier_parts.state_read(dossier)["excluded"]
    assert "excluded" in (dossier / dossier_sheets.PAGE).read_text(encoding="utf-8")
    items = world.test_locations.memory / "Web"
    assert not any("1001_Halle" in s.read_text(encoding="utf-8") for s in items.glob("Pro*.html"))

    _locks(world, None)
    result = world.sweep()

    assert "Projekt 1001_Halle" in result.was_read
    assert world.manifests() == ["1001_Halle", "1002_Lager"]
    assert not dossier_parts.state_read(dossier).get("excluded")
    assert "excluded" not in (dossier / dossier_sheets.PAGE).read_text(encoding="utf-8")
    assert "a.txt" in world.index("Projekt", "1001_Halle")
    assert any("1001_Halle" in s.read_text(encoding="utf-8") for s in items.glob("Pro*.html"))


# === Poll =======================================================================================


def test_poll_reads_new_case_immediately(world):
    """A folder without a manifest is due, even if it is dormant."""
    world.case("Projekt", "1001_Halle")
    world.sweep()
    world.case("Projekt", "1002_Neu", time=DORMANT)

    result = world.poll()

    assert result.run_type == run.RUN_TYPE_POLL
    assert result.was_read == ("Projekt 1002_Neu",)
    assert world.dossiers("Projekt") == ["1001_Halle", "1002_Neu"]
    assert world.events()[-1].run_type == run.RUN_TYPE_POLL


def test_poll_limits_itself_to_the_active_set(world, monkeypatch):
    """A
    dormant case without a time change is not even listed; an active one is listed, but not
    read if unchanged."""
    world.case("Projekt", "1001_Ruhend", time=DORMANT)
    world.case("Projekt", "1002_Aktiv", time=FRESH)
    world.sweep()
    items = places.with_write(monkeypatch, "vbkb.storage.file_store.file_list")
    read = places.trap(monkeypatch, "vbkb.tasks.case_read.read")

    result = world.poll()

    assert result.was_read == ()
    assert [Path(a.args[0]).name for a in items.calls] == ["1002_Aktiv"]
    assert read.calls == []


def test_poll_reads_dormant_case_when_folder_time_changed(world):
    """The folder time advances → the next poll reads;
    without a time change it does not."""
    dormant = world.case("Projekt", "1001_Ruhend")
    world.case("Projekt", "1002_Still")
    world.sweep()

    world.file(dormant, "neu.txt", "neu\n", time=DORMANT, folder=DORMANT + timedelta(days=1))
    assert world.poll().was_read == ("Projekt 1001_Ruhend",)
    assert "neu.txt" in world.index("Projekt", "1001_Ruhend")

    test_locations.time_set(dormant, DORMANT + timedelta(days=2))
    assert world.poll().was_read == ("Projekt 1001_Ruhend",)
    assert world.poll().was_read == ()


def test_poll_misses_deep_file_in_dormant_case_only_the_sweep_sees_it(world):
    """Filed deep inside a dormant case, the folder time does not change; only the
    sweep reads it. Afterwards the case is active."""
    dormant = world.case("Projekt", "1001_Ruhend", {"Unter/a.txt": "a\n"})
    world.sweep()
    world.file(dormant, "Unter/b.txt", "b\n", time=FRESH)
    test_locations.time_set(dormant / "Unter", FRESH)
    test_locations.time_set(dormant, DORMANT)

    assert world.poll().was_read == ()
    assert world.sweep().was_read == ("Projekt 1001_Ruhend",)
    world.file(dormant, "Unter/c.txt", "c\n", time=FRESH)
    test_locations.time_set(dormant, DORMANT)
    assert world.poll().was_read == ("Projekt 1001_Ruhend",)


def test_poll_reads_new_case_in_collection_folder(world):
    world.case("Projekt", "Archiv 2022/300 Alt")
    world.sweep()
    world.case("Projekt", "Archiv 2022/301 Neu")

    assert world.poll().was_read == ("Projekt Archiv 2022/301 Neu",)
    assert world.dossiers("Projekt") == ["300 Alt", "301 Neu"]


def test_poll_without_change_writes_nothing(world):
    """An idle
    run leaves no new or changed file (only lines in the system log), and a poll without work
    writes no pages. The manual run writes no heartbeat."""
    world.case("Projekt", "1001_Aktiv", time=FRESH)
    world.sweep()
    ledger.close(world.book())
    t = world.test_locations
    without_ledger = [t.work_dir, t.memory]
    beforehand = _all_files(*without_ledger)
    log_beforehand = sorted(p.name for p in t.log_folder.iterdir())

    assert world.poll().was_read == ()
    assert world.sweep().was_read == ()

    # The lock under `running\` belongs to the running process and means nothing.
    def without_running(files: dict[Path, int]) -> dict[Path, int]:
        return {p: z for p, z in files.items() if "running" not in p.parts}

    assert without_running(_all_files(*without_ledger)) == without_running(beforehand)
    assert sorted(p.name for p in t.log_folder.iterdir()) == log_beforehand
    assert not (world.location.inbox / pulse.FILE).exists()
    assert [e.run_type for e in world.events()] == ["sweep"] * 2 + ["poll"] * 2 + ["sweep"] * 2


def test_renamed_during_the_day_next_poll(world):
    """The dossier follows in the
    next poll, with the same ID; the other one stays untouched; the poll after that changes
    nothing."""
    hall = world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    world.sweep()
    dossier_id = dossier_key.read(world.dossier("Projekt", "1001_Halle")).dossier_id
    warehouse = _all_files(world.dossier("Projekt", "1002_Lager"))
    hall.rename(hall.with_name("1001_Halle Nord"))

    assert world.poll().was_read == ("Projekt 1001_Halle Nord",)

    assert world.dossiers("Projekt") == ["1001_Halle Nord", "1002_Lager"]
    assert dossier_key.read(world.dossier("Projekt", "1001_Halle Nord")).dossier_id == dossier_id
    assert _all_files(world.dossier("Projekt", "1002_Lager")) == warehouse
    assert world.poll().was_read == ()


# === Failing =====================================================================================


def test_one_broken_case_does_not_stop_the_run(world, monkeypatch):
    """When listing the one,
    access is denied; the other is read, the one has no manifest and is due again in the
    next run, without being counted."""
    world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    real = file_store.file_list

    def file_list(case, **more):
        if Path(case).name == "1001_Halle":
            raise domain.Environment(f"Datenserver nicht lesbar: {case} (Zugriff verweigert)")
        return real(case, **more)

    monkeypatch.setattr(file_store, "file_list", file_list)
    result = world.sweep()

    assert result.outcome is run.Outcome.FINISHED
    assert result.was_read == ("Projekt 1002_Lager",)
    assert len(result.overlooked) == 1 and "Zugriff verweigert" in result.overlooked[0]
    assert world.manifests() == ["1002_Lager"]
    assert world.events()[-1].text is None

    monkeypatch.undo()
    assert world.poll().was_read == ("Projekt 1001_Halle",)


def test_error_while_processing_keeps_the_case_open(world, monkeypatch):
    """Environment error while reading → no manifest, does not count; the next poll takes it
    again."""
    world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    places.feed(
        monkeypatch,
        "vbkb.storage.manifest.write",
        error=domain.Environment("Arbeitsordner: Zugriff verweigert"),
    )

    result = world.poll()

    assert len(result.failed) == 1 and len(result.was_read) == 1
    assert "Zugriff verweigert" in result.failed[0]
    assert len(world.manifests()) == 1
    assert domain.Result.ENVIRONMENT in [v.result for v in world.attempts()]
    monkeypatch.undo()
    assert len(world.poll().was_read) == 1
    assert len(world.manifests()) == 2


def test_crash_mid_case_rereads_without_reading_continuously(world, monkeypatch):
    """The process dies before
    the manifest; the next poll rereads, the new document is in the index; after that
    nothing more."""
    hall = world.case("Projekt", "1001_Halle", time=FRESH)
    world.sweep()
    world.file(hall, "Gutachten.txt", "Gutachten\n", time=FRESH)
    places.feed(monkeypatch, "vbkb.storage.manifest.write")

    with pytest.raises(places.ProcessDies):
        world.poll()
    assert world.events()[-1].event is domain.Event.RUN_BEGIN
    monkeypatch.undo()

    assert world.poll().was_read == ("Projekt 1001_Halle",)
    assert "Gutachten.txt" in world.index("Projekt", "1001_Halle")
    assert world.poll().was_read == ()


def test_given_up_case_is_not_touched(world, monkeypatch):
    """Failed twice at the same state → no longer touched until the folder
    changes; the run names it under "gescheitert"."""
    world.case("Projekt", "1001_Halle")
    places.feed(
        monkeypatch, "vbkb.storage.manifest.write", error=RuntimeError("broken"), permanent=True
    )
    world.sweep()
    world.sweep()

    result = world.sweep()

    assert len(world.attempts()) == 2
    assert result.was_read == ()
    assert result.failed == ("Projekt 1001_Halle: an diesem Stand zweimal gescheitert",)


@needs_windows
def test_locked_file_missing_individually_and_comes_with_the_sweep(world, caplog):
    """A read error affects only its own case: the other case is read, in the
    locked one the file is missing individually, warning "bleibt für den nächsten Lauf offen".
    The poll therefore does not reread it (due only in the sweep); the next sweep reads it fully."""
    hall = world.case("Projekt", "1001_Halle", {"a.txt": "a\n", "offen.txt": "b\n"}, time=FRESH)
    world.case("Projekt", "1002_Lager", time=FRESH)
    caplog.set_level(logging.WARNING)

    with access.locked(hall / "offen.txt"):
        result = world.poll()

    assert sorted(result.was_read) == ["Projekt 1001_Halle", "Projekt 1002_Lager"]
    assert "offen.txt" not in world.index("Projekt", "1001_Halle")
    assert "stays open for the next run" in caplog.text
    assert world.poll().was_read == ()
    assert world.sweep().was_read == ("Projekt 1001_Halle",)
    assert "offen.txt" in world.index("Projekt", "1001_Halle")


def test_run_impossible_mid_run(world, monkeypatch):
    world.case("Projekt", "1001_Halle")
    places.feed(
        monkeypatch,
        "vbkb.tasks.case_read.read",
        error=domain.RunImpossible("Gedächtnis weg"),
    )

    result = world.sweep()

    assert result.outcome is run.Outcome.IMPOSSIBLE
    assert result.notice == "Gedächtnis weg"
    end = world.events()[-1]
    assert (end.event, end.text) == (domain.Event.RUN_FINISH, "Gedächtnis weg")
    assert not locks.occupied(run.lock_file(world.test_locations.work_dir))


def test_program_error_outside_a_case_ends_the_run_with_reason(world, monkeypatch):
    world.case("Projekt", "1001_Halle")
    places.feed(monkeypatch, "vbkb.tasks.dossier_assignment.assign", error=RuntimeError("broken"))

    result = world.poll()

    assert result.outcome is run.Outcome.FAILED
    assert "broken" in result.notice
    assert "RuntimeError: broken" in result.error
    assert world.events()[-1].text == result.notice


def test_failed_start_check_reads_nothing(world):
    world.case("Projekt", "1001_Halle")
    quotes = world.test_locations.volume("Angebot")
    quotes.rename(quotes.with_name("rel_path"))

    result = world.sweep()

    assert result.outcome is run.Outcome.IMPOSSIBLE
    assert "Laufwerk Angebot" in result.notice
    assert world.dossiers("Projekt") == [] and world.events() == []


# === Lock, service ==============================================================================


def test_busy_lock_skips(world):
    """Poll and sweep skip while locked and run normally after release: "übersprungen", empty set,
    nothing in the system log."""
    world.case("Projekt", "1001_Halle")
    lock = locks.take(run.lock_file(world.test_locations.work_dir))
    try:
        poll = world.poll()
        sweep = world.sweep()
    finally:
        locks.release(lock)

    for result in (poll, sweep):
        assert result.outcome is run.Outcome.OCCUPIED
        assert "Es läuft bereits ein Ingest-Prozess" in result.notice
        assert result.was_read == () and result.run is None
    assert world.events() == [] and world.dossiers("Projekt") == []
    assert world.sweep().was_read == ("Projekt 1001_Halle",)


def test_run_of_the_service_enters_its_process(world):
    """The run with the round of the service writes its process into the system log."""
    world.case("Projekt", "1001_Halle")

    result = run.traverse(
        world.round, run_type=time_rule.RUN_TYPE_SWEEP, process=domain.Process.SERVICE
    )

    assert len(result.was_read) == 1
    assert {e.process for e in world.events()} == {domain.Process.SERVICE}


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


def test_sweep_holds_the_machine_awake_as_a_whole(world, holds, monkeypatch):
    """The sweep is held from the clean-up to the folder directory, once, and released after the
    run (replaces the depth check that only ran under Windows)."""
    world.case("Projekt", "1001_Halle")
    seen = _depth_at(
        monkeypatch,
        holds,
        "vbkb.tasks.clean_up.in_sweep",
        "vbkb.tasks.case_read.read",
        "vbkb.tasks.folder_directory.maintain",
    )

    world.sweep()

    assert seen == {
        "vbkb.tasks.clean_up.in_sweep": [1],
        "vbkb.tasks.case_read.read": [1],
        "vbkb.tasks.folder_directory.maintain": [1],
    }
    assert holds.events == ["take", "release"]


def test_sweep_without_due_cases_is_held_too(world, holds):
    """The sweep is held also when nothing is due (clean-up and folder directory are work)."""
    world.sweep()
    assert holds.events == ["take", "release"]


def test_poll_with_due_cases_holds_reading_and_byproducts(world, holds, monkeypatch):
    """A poll that finds a due case holds over reading and the web output."""
    world.case("Projekt", "1001_Halle")
    world.sweep()
    world.case("Projekt", "1002_Neu", time=DORMANT)
    holds.events.clear()
    seen = _depth_at(
        monkeypatch, holds, "vbkb.tasks.case_read.read", "vbkb.tasks.web_output.maintain"
    )

    result = world.poll()

    assert result.was_read == ("Projekt 1002_Neu",)
    assert seen == {"vbkb.tasks.case_read.read": [1], "vbkb.tasks.web_output.maintain": [1]}
    assert holds.events == ["take", "release"]


def test_poll_without_due_cases_does_not_hold(world, holds):
    """A poll that finds nothing due does not hold the machine awake."""
    world.case("Projekt", "1001_Halle")
    world.sweep()
    holds.events.clear()

    result = world.poll()

    assert result.outcome is run.Outcome.FINISHED and result.was_read == ()
    assert holds.events == []


def test_poll_releases_the_hold_after_a_crash(world, holds, monkeypatch):
    """An abort while reading passes through; the hold is released all the same."""
    world.case("Projekt", "1001_Halle")
    places.feed(monkeypatch, "vbkb.tasks.case_read.read")

    with pytest.raises(places.ProcessDies):
        world.poll()

    assert holds.events == ["take", "release"]
    assert holds.depth == 0


def test_deep_scan_request_stays_in_place(world):
    """The base scan does not touch a deep scan request."""
    world.case("Projekt", "1001_Halle")
    inbox = world.location.inbox
    inbox.mkdir(parents=True, exist_ok=True)
    request = inbox / "depth-1001.json"
    request.write_text('{"type": "tiefenscan", "case": "1001"}', encoding="utf-8")

    world.sweep()
    world.poll()

    assert request.read_text(encoding="utf-8") == '{"type": "tiefenscan", "case": "1001"}'


# === Order and end after a case =================================================================


def _case_place(monkeypatch, action) -> places.Place:
    """Runs `action` with every reading of a case."""
    return places.feed(
        monkeypatch, "vbkb.tasks.case_read.read", error=None, action=action, permanent=True
    )


def _traverse(world: World, run_type: str = run.RUN_TYPE_POLL, **more) -> run.Iteration:
    return run.traverse(world.round, run_type=run_type, process=domain.Process.SERVICE, **more)


def test_changed_cases_come_first(world):
    """A known case with a change comes before younger ones that were never read; in both groups
    the youngest comes first."""
    changed = world.case("Projekt", "1001_Halle", time=DORMANT)
    younger = world.case("Projekt", "1002_Lager", time=DORMANT)
    world.sweep()
    world.file(changed, "b.txt", "neu\n", time=DORMANT + timedelta(days=1), folder=DORMANT)
    world.file(younger, "b.txt", "neu\n", time=DORMANT + timedelta(days=2), folder=DORMANT)
    world.case("Projekt", "1003_Neu", time=FRESH - timedelta(days=1))
    world.case("Projekt", "1004_Neu", time=FRESH)

    result = world.sweep()

    assert result.was_read == (
        "Projekt 1002_Lager",
        "Projekt 1001_Halle",
        "Projekt 1004_Neu",
        "Projekt 1003_Neu",
    )


def test_new_folder_with_old_files_counts_as_young(world):
    """The age is that of the folder itself if it is younger than its newest file."""
    world.case("Projekt", "1002_Lager", time=DORMANT + timedelta(days=50))
    filed = world.case("Projekt", "1001_Halle", time=DORMANT)
    test_locations.time_set(filed, FRESH)

    assert world.sweep().was_read == ("Projekt 1001_Halle", "Projekt 1002_Lager")


def test_raised_page_limit_does_not_count_as_changed(world):
    """A case that is due only because of the config does not come before the others."""
    world.case("Projekt", "1001_Halle", time=DORMANT)
    world.sweep()
    world.case("Projekt", "1002_Neu", time=FRESH)
    world.test_locations.config_change({"read": {"ocr_pages": 300}})

    assert world.sweep().was_read == ("Projekt 1002_Neu", "Projekt 1001_Halle")


def test_stopped_run_publishes_what_it_read(world, monkeypatch, caplog):
    """`stop` is asked before every case: the case being read is finished and gets its web page,
    the others stay due. The end carries a reason, but it is no error."""
    for name in ("1001_Halle", "1002_Lager", "1003_Turm"):
        world.case("Projekt", name)
    reading = _case_place(monkeypatch, None)
    caplog.set_level(logging.INFO)

    result = _traverse(world, stop=lambda: bool(reading.calls))

    assert result.outcome is run.Outcome.INTERRUPTED
    assert result.was_read == ("Projekt 1003_Turm",) and result.failed == ()
    assert (world.dossier("Projekt", "1003_Turm") / dossier_sheets.WEB_PAGE).is_file()
    assert (world.test_locations.memory / "Web" / "index.html").is_file()
    end = world.events()[-1]
    assert (end.event, end.text) == (domain.Event.RUN_FINISH, result.notice)
    (line,) = [r for r in caplog.records if "finished: interrupted" in r.getMessage()]
    assert line.levelno == logging.INFO
    assert not locks.occupied(run.lock_file(world.test_locations.work_dir))
    assert world.poll().was_read == ("Projekt 1002_Lager", "Projekt 1001_Halle")


def test_stop_is_asked_before_every_listing(world, monkeypatch):
    """The run also ends between two folders while listing; nothing is read then."""
    world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    world.case("Projekt", "1003_Turm")
    listing = places.with_write(monkeypatch, "vbkb.tasks.case_read.list_files")

    result = _traverse(world, stop=lambda: len(listing.calls) == 2)

    assert result.outcome is run.Outcome.INTERRUPTED
    assert len(listing.calls) == 2 and world.attempts() == []


def test_overview_after_clean_up_is_not_lost_when_stopped(world, monkeypatch):
    """The next sweep finds nothing more to clean up, so the stopped one writes the overview."""
    world.case("Projekt", "1001_Halle")
    monkeypatch.setattr("vbkb.tasks.clean_up.in_sweep", lambda round_: None)

    result = _traverse(world, time_rule.RUN_TYPE_SWEEP, stop=lambda: True)

    assert result.outcome is run.Outcome.INTERRUPTED and result.was_read == ()
    assert (world.test_locations.memory / "Web" / "index.html").is_file()


def test_overview_is_written_during_a_long_run(world, monkeypatch):
    """At most once an hour while reading, for the cases read since; at the end the rest."""
    for number in range(1001, 1006):
        world.case("Projekt", f"{number}_Halle")
    posed = FakeClock(NOW)
    posed.insert(monkeypatch, clock)
    _case_place(monkeypatch, lambda: posed.before_places(timedelta(minutes=25)))
    maintain = places.with_write(monkeypatch, "vbkb.tasks.web_output.maintain")

    result = world.sweep()

    assert len(result.was_read) == 5
    assert [len(call.kwargs["process"]) for call in maintain.calls] == [3, 2]
    ids = [i for call in maintain.calls for i in call.kwargs["process"]]
    assert len(set(ids)) == 5


def test_folder_directory_is_there_before_the_reading(world, monkeypatch):
    """The first run can read for days; the search at the workstation needs the folders at once."""
    world.test_locations.config_change({"features": {"folder_directory": {"enabled": True}}})
    world.case("Projekt", "1001_Halle")
    directory = world.test_locations.memory / web_folder.FOLDER_DIRECTORY
    there: list[bool] = []
    _case_place(monkeypatch, lambda: there.append(directory.is_file()))

    world.sweep()

    assert there == [True]


# === Afterwards: quote search, web output, folder directory =====================================


def _quote_search_on(world: World, **more) -> None:
    values = {"enabled": True, "from": "Angebot", "to": "Projekt", "min_rarely": 2, **more}
    world.test_locations.config_change({"features": {"quote_search": values}})


def _remarks(world: World, kind: str, name: str) -> list[str]:
    return dossier_parts.state_read(world.dossier(kind, name))["remarks"]


QUOTE = {"Anfrage.txt": "Anfrage Halle\n", "Preis.txt": "Preis 12\n"}
PROJECT = {**QUOTE, "Auftrag.txt": "Auftrag\n"}


def test_quote_search_only_after_the_sweep(world):
    """The poll reads the project, the next sweep links it, though it reads nothing; the web pages
    of both follow."""
    _quote_search_on(world)
    world.case("Angebot", "25001_Anfrage", QUOTE)
    world.sweep()
    world.case("Projekt", "1001_Halle", PROJECT)

    assert world.poll().was_read == ("Projekt 1001_Halle",)
    assert _remarks(world, "Projekt", "1001_Halle") == []
    pages = [
        world.dossier(kind, name) / dossier_sheets.WEB_PAGE
        for kind, name in (("Projekt", "1001_Halle"), ("Angebot", "25001_Anfrage"))
    ]
    for page in pages:
        page.write_text("old", encoding="utf-8")

    assert world.sweep().was_read == ()

    # The boxes are in the state; the page of an unfilled dossier shows them only after the AI.
    (remark,) = _remarks(world, "Projekt", "1001_Halle")
    assert "hervorgegangen aus Angebot **25001**" in remark
    (against,) = _remarks(world, "Angebot", "25001_Anfrage")
    assert "beauftragt als Projekt **1001**" in against
    assert all(page.read_text(encoding="utf-8") != "old" for page in pages)


def test_a_reference_makes_no_case_due(world):
    """Remarks lie in the memory: neither folder nor manifest changes."""
    _quote_search_on(world)
    world.case("Angebot", "25001_Anfrage", QUOTE)
    world.case("Projekt", "1001_Halle", PROJECT)
    world.sweep()
    assert _remarks(world, "Projekt", "1001_Halle")

    assert world.sweep().was_read == () and world.poll().was_read == ()


def _stopped_after(world: World, monkeypatch, count: int) -> run.Iteration:
    """A sweep that ends after `count` cases."""
    with monkeypatch.context() as patch:
        reading = _case_place(patch, None)
        return _traverse(world, time_rule.RUN_TYPE_SWEEP, stop=lambda: len(reading.calls) >= count)


def test_project_read_before_its_quote_is_linked_by_the_next_whole_sweep(world, monkeypatch):
    _quote_search_on(world)
    world.case("Angebot", "25001_Anfrage", QUOTE, time=DORMANT)
    world.case("Projekt", "1001_Halle", PROJECT, time=FRESH)

    assert _stopped_after(world, monkeypatch, 1).was_read == ("Projekt 1001_Halle",)
    assert _remarks(world, "Projekt", "1001_Halle") == []

    assert world.sweep().was_read == ("Angebot 25001_Anfrage",)
    (remark,) = _remarks(world, "Projekt", "1001_Halle")
    assert "hervorgegangen aus Angebot **25001**" in remark


def test_two_quotes_of_which_one_is_read_give_no_wrong_reference(world, monkeypatch):
    """The stopped sweep knows only one of the two and notes nothing; the whole one the hint."""
    _quote_search_on(world)
    world.case("Projekt", "1001_Halle", PROJECT, time=FRESH)
    world.case("Angebot", "25001_Anfrage", QUOTE, time=FRESH - timedelta(days=5))
    world.case("Angebot", "25002_Variante", QUOTE, time=DORMANT)

    assert len(_stopped_after(world, monkeypatch, 2).was_read) == 2
    assert _remarks(world, "Projekt", "1001_Halle") == []
    assert _remarks(world, "Angebot", "25001_Anfrage") == []

    world.sweep()
    (remark,) = _remarks(world, "Projekt", "1001_Halle")
    assert "**25001**" in remark and "**25002**" in remark
    assert _remarks(world, "Angebot", "25001_Anfrage") == []


def test_templates_count_as_common_once_all_cases_are_read(world, monkeypatch):
    """While few cases are read, every template looks rare; the search waits for all of them."""
    _quote_search_on(world, rarely_limit=2)
    world.case("Projekt", "1001_Halle", PROJECT, time=FRESH)
    world.case("Angebot", "25001_Anfrage", QUOTE, time=FRESH - timedelta(days=5))
    world.case("Projekt", "1002_Lager", QUOTE, time=DORMANT)

    _stopped_after(world, monkeypatch, 2)
    world.sweep()

    assert _remarks(world, "Projekt", "1001_Halle") == []


def test_no_quote_search_without_a_whole_sweep(world, monkeypatch):
    """Neither a poll nor a stopped sweep nor one for the next pending case only."""
    for number in range(1001, 1004):
        world.case("Projekt", f"{number}_Halle", time=FRESH)
    search = places.with_write(monkeypatch, "vbkb.tasks.quote_search.search")

    _stopped_after(world, monkeypatch, 1)
    world.sweep(one=True)
    world.poll()
    assert search.calls == []

    world.sweep()
    assert len(search.calls) == 1


def test_no_quote_search_if_a_case_could_not_be_read(world, monkeypatch, caplog):
    """The drive went away while reading: the stock is incomplete. A case that is given up does
    not hold up the search for good."""
    world.case("Projekt", "1001_Halle")
    search = places.with_write(monkeypatch, "vbkb.tasks.quote_search.search")
    caplog.set_level(logging.INFO)

    for error in (domain.Environment("drive gone"), RuntimeError("broken")):
        with monkeypatch.context() as patch:
            places.feed(patch, "vbkb.tasks.case_read.read", error=error)
            assert world.sweep().failed
    assert search.calls == []
    assert "Quote search: waits for the next sweep" in caplog.text

    def given_up(assignment, *_, **__):
        return case_read.Result(assignment=assignment, was_read=False, manifest=None)

    with monkeypatch.context() as patch:
        patch.setattr("vbkb.tasks.case_read.read", given_up)
        assert world.sweep().failed
    assert len(search.calls) == 1


@pytest.mark.parametrize("mount_point", [False, True])
def test_no_quote_search_if_the_volume_went_away_while_listing(
    world, monkeypatch, caplog, mount_point
):
    """Many cases are missing at once. Without its share a mount point is an empty folder."""
    world.case("Projekt", "1001_Halle")
    volume = world.test_locations.volume("Projekt")
    away = volume.with_name("away")
    search = places.with_write(monkeypatch, "vbkb.tasks.quote_search.search")
    caplog.set_level(logging.INFO)
    real = case_read.list_files

    def gone(*args, **more):
        volume.rename(away)
        if mount_point:
            volume.mkdir()
        return real(*args, **more)

    with monkeypatch.context() as patch:
        patch.setattr(case_read, "list_files", gone)
        assert world.sweep().overlooked
    assert search.calls == []
    assert "Quote search: waits for the next sweep" in caplog.text

    if mount_point:
        volume.rmdir()
    away.rename(volume)
    world.sweep()
    assert len(search.calls) == 1


def test_quote_search_runs_though_one_folder_cannot_be_listed(world, monkeypatch):
    """A folder without read permission may stay so for good; it must not switch off the search."""
    world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    search = places.with_write(monkeypatch, "vbkb.tasks.quote_search.search")
    places.feed(
        monkeypatch, "vbkb.tasks.case_read.list_files", error=domain.Environment("access denied")
    )

    result = world.sweep()

    assert len(result.overlooked) == len(result.was_read) == 1
    assert len(search.calls) == 1


@pytest.mark.parametrize("mount_point", [False, True])
def test_no_quote_search_if_the_volume_went_away_in_a_collection_folder(
    world, monkeypatch, mount_point
):
    """The collection folder is passed over, so none of its cases is ever listed."""
    world.case("Projekt", "Archiv 2024/1001_Halle")
    volume = world.test_locations.volume("Projekt")
    search = places.with_write(monkeypatch, "vbkb.tasks.quote_search.search")
    real = file_store.subfolder

    def gone(path):
        if path.name == "Archiv 2024" and path.exists():
            volume.rename(volume.with_name("away"))
            if mount_point:
                volume.mkdir()
        return real(path)

    monkeypatch.setattr(file_store, "subfolder", gone)
    result = world.sweep()

    assert result.outcome is run.Outcome.FINISHED
    assert result.overlooked == result.was_read == ()
    assert search.calls == []


def test_volumes_are_asked_once_after_listing_and_only_in_the_sweep(world, monkeypatch):
    """However many folders cannot be listed. `--one` has no quote search either."""
    for number in range(1001, 1004):
        world.case("Projekt", f"{number}_Halle")
    monkeypatch.setattr("vbkb.tasks.folder_directory.maintain", lambda _: None)
    real = file_store.subfolder
    steps = []

    def not_listed(*_, **__):
        steps.append("listed")
        raise domain.Environment("access denied")

    def subfolder(path):
        steps.append(path)
        return real(path)

    monkeypatch.setattr(case_read, "list_files", not_listed)
    monkeypatch.setattr(file_store, "subfolder", subfolder)

    def since_listing(iterate, **more):
        steps.clear()
        iterate(**more)
        return steps[steps.index("listed") :]

    assert since_listing(world.poll) == ["listed"] * 3
    assert since_listing(world.sweep, one=True) == ["listed"] * 3
    *listed, first, second = since_listing(world.sweep)
    assert listed == ["listed"] * 3
    assert {first, second} == {world.test_locations.volume(k) for k in ("Projekt", "Angebot")}


def test_web_output_after_a_run_with_work(world):
    """After the run the web page of the read dossier and the overview."""
    world.case("Projekt", "1001_Halle")

    world.sweep()

    web = world.test_locations.memory / "Web"
    assert (web / "index.html").is_file()
    assert (world.dossier("Projekt", "1001_Halle") / dossier_sheets.WEB_PAGE).is_file()
    assert (world.test_locations.memory / web_folder.DOSSIER_STRUCTURE).is_file()


def test_customization_follows_in_a_run_without_work(world):
    """A changed customization is on the page after the next run, even if it read nothing; an
    unchanged one leaves the file as it is."""
    world.case("Projekt", "1001_Halle")
    world.sweep()
    page = world.test_locations.memory / web_folder.CUSTOMIZATION
    assert "`times.tick_s`" not in page.read_text(encoding="utf-8")

    world.test_locations.config_change({"times": {"tick_s": 120}})
    assert world.poll().was_read == ()
    assert "| `times.tick_s` | `120` |" in page.read_text(encoding="utf-8")

    time_beforehand = page.stat().st_mtime_ns
    assert world.poll().was_read == ()
    assert page.stat().st_mtime_ns == time_beforehand


def test_filter_text_follows_in_a_run_without_work(world):
    """The AI at the workstation judges with it."""
    world.case("Projekt", "1001_Halle")
    world.sweep()
    file = world.test_locations.memory / web_folder.DOSSIER_STRUCTURE

    world.test_locations.config_change({"dossier": {"findings_filter": "Only sums count."}})
    assert world.poll().was_read == ()
    assert "Only sums count." in file.read_text(encoding="utf-8")

    time_beforehand = file.stat().st_mtime_ns
    assert world.poll().was_read == ()
    assert file.stat().st_mtime_ns == time_beforehand


def test_emptied_filter_text_shows_all_in_a_run_without_work(world):
    """Also of a dormant case, and without AI."""
    world.test_locations.config_change({"dossier": {"findings_filter": "Only sums count."}})
    world.case("Projekt", "1001_Halle", time=DORMANT)
    world.sweep()
    dossier = world.dossier("Projekt", "1001_Halle")
    hidden = findings.Finding(
        id="a3f9c1",
        kind=findings.UNCLEAR,
        subject="Liefertag",
        places=(findings.Place(checksum="", rel_path="a.txt", date="", value="Woche 5"),),
        what="",
        found_by="key_facts",
        found_on="2026-12-28",
        filter=findings.Judgement(
            show=False, reason="", checksum=findings.filter_checksum("Only sums count.")
        ),
    )
    parts = {"about_what": {"summary": "Halle"}, dossier_parts.FINDINGS: findings.dump([hidden])}
    dossier_publish.change(
        dossier,
        lambda _: dossier_parts.Change(state={"base": []}, parts=parts),
        dossier_id=dossier_key.read(dossier).dossier_id,
        values=dossier_publish.values(world.round),
    )
    pages = [dossier / dossier_sheets.PAGE, dossier / dossier_sheets.WEB_PAGE]
    assert "Woche 5" not in pages[0].read_text(encoding="utf-8")

    world.test_locations.config_change({"dossier": {"findings_filter": ""}})
    assert world.poll().was_read == ()
    assert ["Woche 5" in page.read_text(encoding="utf-8") for page in pages] == [True, True]


def test_dossier_structure_failing_in_a_run_without_work_costs_only_it(world):
    """With an invalid page shape there is no structure; the customization is written anyway."""
    world.test_locations.config_change({"language": "en", "dossier": {"page": []}})
    log.forget_by_products()

    assert world.poll().outcome is run.Outcome.FINISHED

    assert [what for what, _ in log.failure_by_products()] == ["Dossier structure"]
    assert (world.test_locations.memory / web_folder.CUSTOMIZATION).is_file()
    log.forget_by_products()


def test_customization_failing_in_a_run_without_work_costs_only_it(world, monkeypatch, caplog):
    """Encapsulated like the other by-products: a line in English, the name in the list."""
    world.test_locations.config_change({"language": "en"})
    monkeypatch.setattr("vbkb.tasks.web_output.customization_write", _breaks)
    log.forget_by_products()
    caplog.set_level(logging.WARNING)

    assert world.poll().outcome is run.Outcome.FINISHED

    assert [what for what, _ in log.failure_by_products()] == ["Customization"]
    assert "customization skipped (broken)" in caplog.text
    log.forget_by_products()


def test_folder_directory_only_in_the_sweep(world):
    """In every sweep (also by hand), never in the poll."""
    world.test_locations.config_change({"features": {"folder_directory": {"enabled": True}}})
    world.case("Projekt", "1001_Halle")
    directory = world.test_locations.memory / web_folder.FOLDER_DIRECTORY

    world.poll()
    assert not directory.exists()

    world.sweep()
    assert "1001_Halle" in directory.read_text(encoding="utf-8")


# === Free folders ===============================================================================


def _units(world: World) -> Path:
    general = world.test_locations.file_store / "Allgemein"
    general.mkdir()
    # The tests create the project folders they count; Angebot keeps its placeholder.
    (world.test_locations.volume("Projekt") / "_volume_marker").rmdir()
    world.test_locations.config_change(
        {
            "machine": {
                "volumes": [
                    {"type": "Projekt", "path": str(world.test_locations.volume("Projekt"))},
                    {"type": "Angebot", "path": str(world.test_locations.volume("Angebot"))},
                    {"type": "Allgemein", "path": str(general)},
                ]
            },
            "storage": {
                "sources": [
                    _source("Projekt", without_number="general"),
                    _source("Angebot"),
                    {"type": "Allgemein", "only_text": True},
                ]
            },
        }
    )
    return general


def test_free_folders_only_document_index_and_poll_finds_new_ones(world):
    """A free folder gets only text, no dossier; the poll sees both drives. Plus the web page
    (document index and web page, only the Files tab) and the subfolders with the full texts."""
    general = _units(world)
    (general / "Geräte" / "Schweißgerät").mkdir(parents=True)
    (general / "Geräte" / "Schweißgerät" / "Prüfbericht.txt").write_text("P\n", encoding="utf-8")
    world.case("Projekt", "Vorlagen", {"Kopf.txt": "Kopf\n"})
    world.case("Projekt", "101 Alpha")

    world.sweep()

    root = world.test_locations.memory / "Allgemein"
    assert sorted(p.name for p in root.iterdir()) == ["Geräte", "Projekte – Vorlagen"]
    assert sorted(p.name for p in (root / "Geräte").iterdir()) == [
        "Schweißgerät",
        dossier_sheets.DOCUMENT_INDEX,
        dossier_sheets.WEB_PAGE,
    ]
    assert "Prüfbericht.txt" in (root / "Geräte" / dossier_sheets.DOCUMENT_INDEX).read_text(
        encoding="utf-8"
    )
    assert world.dossiers("Projekt") == ["101 Alpha"]
    assert world.sweep().was_read == ()

    (general / "Versicherung").mkdir()
    (general / "Versicherung" / "Police.txt").write_text("V\n", encoding="utf-8")
    world.case("Projekt", "Hausordnung", {"Regeln.txt": "R\n"})

    assert sorted(world.poll().was_read) == [
        "Allgemein Projekte – Hausordnung",
        "Allgemein Versicherung",
    ]


@needs_windows
def test_free_folder_with_blocked_file_keeps_its_id(world):
    """The same free folder,
    afterwards the file is in the index (in the sweep), a further round changes nothing."""
    general = _units(world)
    world.case("Projekt", "101 Alpha")  # numbered case: the volume is not empty (start check)
    (general / "Technik").mkdir()
    file = general / "Technik" / "Plan.txt"
    file.write_text("Plan\n", encoding="utf-8")

    with access.locked(file):
        world.sweep()
    world.sweep()

    root = world.test_locations.memory / "Allgemein"
    assert sorted(p.name for p in root.iterdir()) == ["Technik"]
    assert "Plan.txt" in (root / "Technik" / dossier_sheets.DOCUMENT_INDEX).read_text(
        encoding="utf-8"
    )
    assert (
        len(
            {v.dossier_id for v in [a for a in world.attempts() if a.unit.folder_name == "Technik"]}
        )
        == 1
    )
    assert world.sweep().was_read == ()


def test_duplicate_free_folder_is_skipped(world, caplog):
    """Two free folders of the same name — the first counts, the second is
    skipped and reported in the log as "EINHEIT DOPPELT"."""
    general = _units(world)
    (general / "Projekte – Vorlagen").mkdir()
    (general / "Projekte – Vorlagen" / "Erste.txt").write_text("1\n", encoding="utf-8")
    world.case("Projekt", "Vorlagen", {"Zweite.txt": "2\n"})
    caplog.set_level(logging.WARNING)

    result = world.sweep()

    assert result.was_read == ("Allgemein Projekte – Vorlagen",)
    assert "FREE FOLDER DUPLICATE" in caplog.text
    index = world.test_locations.memory / "Allgemein" / "Projekte – Vorlagen"
    text = (index / dossier_sheets.DOCUMENT_INDEX).read_text(encoding="utf-8")
    # The sources are run through in their order: first the project volume.
    assert "Zweite.txt" in text and "Erste.txt" not in text


def test_blocked_subfolder_of_a_free_folder_is_missing_on_a_foreign_volume_too(world):
    """Lock and exclusion apply everywhere. A blocked subfolder is missing in the
    case — also for a free folder that lies on a volume of another kind (here the project
    volume); on the own volume of the free folders likewise."""
    general = _units(world)
    (general / "Technik" / "Intern").mkdir(parents=True)
    (general / "Technik" / "Plan.txt").write_text("Plan\n", encoding="utf-8")
    (general / "Technik" / "Intern" / "Geheim.txt").write_text("G\n", encoding="utf-8")
    world.case("Projekt", "Verwaltung", {"Ordnung.txt": "O\n", "Personal/Gehalt.txt": "Gehalt\n"})
    world.test_locations.config_change(
        {
            "storage": {
                "blocklist": [
                    {"type": "Projekt", "rel_path": "Verwaltung/Personal"},
                    {"type": "Allgemein", "rel_path": "Technik/Intern"},
                ]
            }
        }
    )

    world.sweep()

    root = world.test_locations.memory / "Allgemein"
    foreign = (root / "Projekte – Verwaltung" / dossier_sheets.DOCUMENT_INDEX).read_text(
        encoding="utf-8"
    )
    own = (root / "Technik" / dossier_sheets.DOCUMENT_INDEX).read_text(encoding="utf-8")
    assert "Ordnung.txt" in foreign and "Gehalt.txt" not in foreign
    assert "Plan.txt" in own and "Geheim.txt" not in own
    rel_paths = [
        file.rel_path
        for dossier_id in world.stock()
        for file in manifest.read(world.test_locations.work_dir, dossier_id).files
    ]
    assert "Ordnung.txt" in rel_paths and "Plan.txt" in rel_paths
    assert not [rel_path for rel_path in rel_paths if "Gehalt" in rel_path or "Geheim" in rel_path]


def test_broken_key_and_renamed_folder_do_not_stop_the_run(world, monkeypatch, caplog):
    """The folder of a dossier is
    renamed (the first follow-up failed, the manifest already knows the new name), after that
    its key is broken. Both cases are read, the marker fails with a warning line, the key is
    rewritten with the same ID; the next run follows up the marker."""
    hall = world.case("Projekt", "1001_Halle")
    warehouse = world.case("Projekt", "1002_Lager")
    world.sweep()
    dossier = world.dossier("Projekt", "1001_Halle")
    dossier_id = dossier_key.read(dossier).dossier_id
    hall = hall.rename(hall.with_name("1001_Halle Nord"))
    places.feed(
        monkeypatch,
        "vbkb.storage.dossier_sheets.rename",
        error=PermissionError("Zugriff verweigert"),
    )
    assert world.sweep().was_read == ("Projekt 1001_Halle Nord",)
    assert world.dossiers("Projekt") == ["1001_Halle", "1002_Lager"]
    dossier_key.file(dossier).write_text("{broken", encoding="utf-8")
    world.file(hall, "b.txt", "neu\n", time=FRESH, folder=FRESH)
    world.file(warehouse, "b.txt", "neu\n", time=FRESH, folder=FRESH)
    caplog.set_level(logging.WARNING)
    caplog.clear()

    result = world.sweep()

    assert result.outcome is not run.Outcome.FAILED, result.notice
    assert sorted(result.was_read) == ["Projekt 1001_Halle Nord", "Projekt 1002_Lager"]
    assert result.failed == ()
    assert world.dossiers("Projekt") == ["1001_Halle", "1002_Lager"]
    assert dossier_key.read(dossier).dossier_id == dossier_id
    assert "1001_Halle not renamed" in caplog.text and "next run" in caplog.text

    world.sweep()

    assert world.dossiers("Projekt") == ["1001_Halle Nord", "1002_Lager"]
    assert dossier_key.read(world.dossier("Projekt", "1001_Halle Nord")).dossier_id == dossier_id


# === Residual search R1: by-products and log lines ==============================================


def _breaks(*arguments, **more):
    raise RuntimeError("broken")


@pytest.mark.parametrize(
    ("language", "shown"),
    [
        ("de", ["Aufräumen", "Ordnerverzeichnis", "Angebotssuche", "Webausgabe"]),
        ("en", ["Clean-up", "Folder directory", "Quote search", "Web output"]),
    ],
)
def test_sweep_by_products_display_from_catalog_log_in_english(
    world, monkeypatch, caplog, language, shown
):
    """The name of a failed by-product goes into the list (heartbeat) in the set language, the
    log line is fixed in English (`log_as`)."""
    world.test_locations.config_change(
        {
            "language": language,
            "features": {
                "quote_search": {"enabled": True, "from": "Angebot", "to": "Projekt"},
                "folder_directory": {"enabled": True},
            },
        }
    )
    world.case("Projekt", "1001_Halle")
    for name in ("clean_up.in_sweep", "quote_search.search", "folder_directory.maintain"):
        monkeypatch.setattr(f"vbkb.tasks.{name}", _breaks)
    monkeypatch.setattr("vbkb.tasks.web_output.maintain", _breaks)
    log.forget_by_products()
    caplog.set_level(logging.WARNING)

    world.sweep()

    assert [what for what, _ in log.failure_by_products()] == shown
    for name in ("clean-up", "quote search", "web output", "folder directory"):
        assert f"{name} skipped (broken)" in caplog.text
    log.forget_by_products()


def test_web_output_after_clean_up_without_reads_logs_in_english(world, monkeypatch, caplog):
    """Without a read dossier, but after the clean-up: the overview; if it fails, in English."""
    world.test_locations.config_change({"language": "en"})
    monkeypatch.setattr("vbkb.tasks.clean_up.in_sweep", lambda round_: None)
    monkeypatch.setattr("vbkb.tasks.web_output.overview_write", _breaks)
    log.forget_by_products()
    caplog.set_level(logging.WARNING)

    world.sweep()

    assert [what for what, _ in log.failure_by_products()] == ["Web output"]
    assert "web output skipped (broken)" in caplog.text
    log.forget_by_products()


def test_read_error_when_listing_log_without_catalog_text(world, monkeypatch, caplog):
    """The log line names the error text in English, not the display "Lesefehler an …"."""
    world.case("Projekt", "1001_Halle")
    places.feed(
        monkeypatch, "vbkb.storage.file_store.file_list", error=domain.Environment("drive gone")
    )
    caplog.set_level(logging.WARNING)

    result = world.sweep()

    assert result.overlooked == ("Projekt 1001_Halle: Lesefehler an drive gone",)
    assert "Projekt 1001_Halle: read error (drive gone) — next run." in caplog.text
    assert "Lesefehler" not in caplog.text
