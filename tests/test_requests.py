"""Tests for `flows.requests`: deep-scan and dossier requests through to the result.

Each test puts requests in the inbox and serves them like the service does: deep-scan
requests through the deep-scan trace (it holds the lock and the run), dossier requests
directly. Reading uses the real reader for text files; the deep scan reads `txt`, the notice
board is switched on.
"""

import contextlib
import dataclasses
import json
import logging
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import fake_clock, places
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, settings
from vbkb.flows import deep_scan_trace, requests, run
from vbkb.storage import analyses, dossier_key, inbox, ledger, manifest, notice_folder
from vbkb.tasks import case_read, deep_scan, feedback, reader, web_output

PATTERN = r"^(?P<number>\d{3,5})[ _](?P<name>.+)$"
DORMANT = datetime.now().replace(microsecond=0) - timedelta(days=200)
DEPTH = domain.RequestType.DEEP_SCAN
DOSSIER = domain.RequestType.HUB
WORKPLACE = "PC-01_nutzer"


def _source(kind: str, **more) -> dict:
    return {"type": kind, "number_pattern": PATTERN, "name_underscores": False, **more}


@dataclasses.dataclass
class World:
    location: test_locations.Locations
    general: Path

    @property
    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.location.config))

    @property
    def inbox(self) -> Path:
        return locations.compose(self.round).inbox

    def case(self, rel_path: str, files: dict | None = None, kind: str = "Projekt") -> Path:
        content = files or {"Brief.txt": f"Brief zu {rel_path}\n"}
        return self.location.case_create(kind, rel_path, content, time=DORMANT)

    def unit(self, name: str, files: dict[str, str]) -> Path:
        folder = self.general / name
        folder.mkdir(parents=True)
        self.volume_add()
        for file, text in files.items():
            (folder / file).write_text(text, encoding="utf-8")
        return folder

    def volume_add(self) -> None:
        """The general volume joins the config with its first unit (an empty volume would count
        as not reachable in the start check)."""
        volumes = self.location.config_read()["machine"]["volumes"]
        if not any(v["type"] == "Allgemein" for v in volumes):
            volumes.append({"type": "Allgemein", "path": str(self.general)})
            self.location.config_change({"machine": {"volumes": volumes}})

    def request(self, kind: domain.RequestType, case: str, *, computer="PC-01") -> str:
        folder = self.inbox / inbox.DOSSIER_FOLDER if kind is DOSSIER else self.inbox
        folder.mkdir(parents=True, exist_ok=True)
        content = {"case": case, "computer": computer, "type": str(kind), "identifier": WORKPLACE}
        name = f"{case}.json"
        (folder / name).write_text(json.dumps(content), encoding="utf-8")
        return name

    def located(self, kind: domain.RequestType) -> list[str]:
        return [a.file for a in inbox.requests(self.inbox, kind)]

    def depth(self, **more) -> requests.Result:
        return deep_scan_trace.request_serve(self.round, service=True, **more)

    def dossiers(self, **more) -> requests.Result:
        return requests.dossier_serve(self.round, service=True, **more)

    def notice(self, kind: domain.RequestType, case: str) -> dict | None:
        folder = notice_folder.default(self.inbox)
        for entry in notice_folder.own(folder):
            if entry.type is kind and entry.case == case:
                return entry.content
        return None

    def book(self) -> ledger.Ledger:
        return ledger.open_ledger(self.location.log_folder)

    def attempts(self, kind: domain.AttemptType) -> list[domain.Attempt]:
        return ledger.attempts(self.book(), types=[kind])

    def once_more(self) -> list[domain.OnceMore]:
        return ledger.once_more_lines(self.book())

    def dossier(self, name: str, kind: str = "Projekt") -> Path:
        return locations.compose(self.round).dossier_folder(kind) / name

    def dossier_names(self, kind: str = "Projekt") -> list[str]:
        folder = locations.compose(self.round).dossier_folder(kind)
        return sorted(p.name for p in folder.iterdir() if p.is_dir()) if folder.exists() else []


@pytest.fixture
def world(tmp_path):
    sources = [_source("Projekt"), _source("Angebot"), {"type": "Allgemein", "only_text": True}]
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={
            "storage": {"sources": sources},
            "machine": {"worker": 1},
            "features": {
                "deep_scan": {"enabled": True, "extensions": ["txt"]},
                "notices": {"enabled": True},
            },
        },
        example=False,
    )
    general = location.file_store / "Allgemein"
    general.mkdir()
    volumes = [{"type": kind, "path": str(location.volume(kind))} for kind in location.types]
    location.config_change({"machine": {"volumes": volumes}})
    yield World(location=location, general=general)
    if (location.log_folder / ledger.FILE_NAME).exists():
        ledger.close(ledger.open_ledger(location.log_folder))


# === Deep-scan request ============================================================================


def test_deep_scan_request_reads_scans_reports_and_receipts(world, monkeypatch):
    """A request without an event gets feedback, also for a folder never read (deep scan): first
    "läuft",
    then "fertig"; the result is there before the receipt; no state store in the work dir."""
    world.case("4779 Halle")
    world.request(DEPTH, "4779")
    seen = {}
    real_scan, real_acknowledge = deep_scan.scan, inbox.acknowledge

    def scan(*arguments, **more):
        seen["during"] = world.notice(DEPTH, "4779")["titel"]
        return real_scan(*arguments, **more)

    def acknowledge(*arguments):
        seen["before_receipt"] = world.notice(DEPTH, "4779")["titel"]
        return real_acknowledge(*arguments)

    monkeypatch.setattr(deep_scan, "scan", scan)
    monkeypatch.setattr(inbox, "acknowledge", acknowledge)

    result = world.depth()

    (served,) = result.served
    assert served.outcome is requests.Outcome.FINISHED and served.acknowledged
    assert seen["during"].startswith("Tiefenscan 4779 läuft · seit ")
    assert seen["before_receipt"] == "Tiefenscan 4779 fertig"
    assert world.notice(DEPTH, "4779")["text"] == "1 Dokumente eingelesen."
    assert world.located(DEPTH) == []
    assert (world.inbox / inbox.DONE).is_dir()
    assert [a.rel_path for a in analyses.existing_one(world.dossier("4779 Halle"))] == ["Brief.txt"]
    (line,) = world.once_more()
    assert (line.who, line.request) == ("PC-01", "4779.json")
    content = sorted(p.name for p in world.location.work_dir.iterdir())
    assert set(content) <= {"manifests", "texts", "running"}


@pytest.mark.parametrize(("language", "shown"), [("de", "Webausgabe"), ("en", "Web output")])
def test_web_output_after_the_request_fails_silently(world, monkeypatch, caplog, language, shown):
    """Residual search R1: name of the by-product from the catalog, log line fixed in English."""
    world.location.config_change({"language": language})
    world.case("4779 Halle")
    world.request(DEPTH, "4779")

    def breaks(*arguments, **more):
        raise RuntimeError("broken")

    monkeypatch.setattr(web_output, "maintain", breaks)
    log.forget_by_products()
    caplog.set_level(logging.WARNING)

    (served,) = world.depth().served

    assert served.outcome is requests.Outcome.FINISHED
    assert [what for what, _ in log.failure_by_products()] == [shown]
    assert "web output skipped (broken)" in caplog.text
    log.forget_by_products()


def test_deep_scan_request_also_scans_a_current_case(world):
    world.case("4779 Halle")
    world.request(DEPTH, "4779")
    world.depth()
    world.request(DEPTH, "4779")

    (served,) = world.depth().served

    assert served.outcome is requests.Outcome.FINISHED
    assert len(world.attempts(domain.AttemptType.DEPTH_CASE)) == 2
    assert len(world.once_more()) == 2
    assert world.located(DEPTH) == []


def test_deep_scan_in_the_trace_run_with_system_log(world):
    """The trace serves in a run of kind `deep_scan`; reading and deep scan carry its ID;
    without a request, no run."""
    assert world.depth() == requests.Result()
    assert ledger.events(world.book()) == []
    world.case("4779 Halle")
    world.request(DEPTH, "4779")

    result = world.depth()

    begin, finish = ledger.events(world.book())
    assert (begin.run_type, begin.run) == ("deep_scan", result.run)
    assert begin.process is domain.Process.SERVICE
    assert finish.event is domain.Event.RUN_FINISH and finish.text is None
    types = (domain.AttemptType.CASE, domain.AttemptType.DEPTH_CASE)
    assert {v.run for v in ledger.attempts(world.book(), types=types)} == {result.run}


def test_deep_scan_off_serves_nothing(world):
    """Every part can be switched off on its own (the tick writes "abgeschaltet"): reason "aus",
    nothing read, the request stays."""
    world.case("4779 Halle")
    world.request(DEPTH, "4779")
    world.location.config_change({"features": {"deep_scan": {"enabled": False}}})

    assert world.depth() == requests.Result(reason="disabled")
    part = requests.deep_scan_serve(
        world.round, book=world.book(), run="tiefenscan-20300101T000000-abcdef", service=True
    )
    assert part == requests.Result(reason="disabled")
    assert world.located(DEPTH) == ["4779.json"]
    assert world.attempts(domain.AttemptType.CASE) == []


@pytest.mark.parametrize("kind", [DEPTH, DOSSIER])
def test_busy_reading_leaves_the_request_in_place(world, kind):
    """No notice, no
    "nochmal", no receipt; afterwards one "nochmal" and served."""
    world.case("4779 Halle")
    world.request(kind, "4779")
    serve = world.depth if kind is DEPTH else world.dossiers
    lock = locks.take(run.lock_file(world.location.work_dir))
    try:
        for _ in range(2):
            result = serve()
            assert result.reason == "occupied" and result.served == ()
    finally:
        locks.release(lock)
    assert world.located(kind) == ["4779.json"]
    assert world.notice(kind, "4779") is None
    assert world.once_more() == []
    assert world.attempts(domain.AttemptType.DEPTH_CASE) == []

    (served,) = serve().served

    expected = requests.Outcome.FINISHED if kind is DEPTH else requests.Outcome.WAIT
    assert served.outcome is expected
    assert len(world.once_more()) == 1


def test_reading_raises_reports_error_without_deep_scan(world, monkeypatch):
    world.case("4779 Halle")
    world.request(DEPTH, "4779")
    places.feed(monkeypatch, "vbkb.tasks.case_read.read", error=domain.Environment("Netz weg"))

    (served,) = world.depth().served

    assert served.outcome is requests.Outcome.ERROR
    notice = world.notice(DEPTH, "4779")
    assert notice["titel"] == "Tiefenscan 4779 nicht möglich"
    assert "Netz weg" in notice["text"]
    assert world.located(DEPTH) == []
    assert world.attempts(domain.AttemptType.DEPTH_CASE) == []


def test_deep_scan_fails_reports_error_and_receipts(world, monkeypatch):
    """Deep scan 4: if the deep scan itself fails, "nicht möglich" with the reason, receipted."""
    world.case("4779 Halle")
    world.request(DEPTH, "4779")
    places.feed(monkeypatch, "vbkb.tasks.clean_up.analysis_clean_up", error=ValueError("broken"))

    (served,) = world.depth().served

    assert served.outcome is requests.Outcome.ERROR and "broken" in served.reason
    assert "broken" in world.notice(DEPTH, "4779")["text"]
    assert world.located(DEPTH) == []


def test_once_more_rereads_failed_file(world, monkeypatch):
    """A file fails twice (given up); once the reader works again, the request rereads it
    immediately, the text is in the dossier."""
    world.case("4779 Halle", {"Brief.txt": "Brief an die Halle\n"})
    real = reader.read

    def broken(path, *, depth, values):
        raise domain.UnitError("Datei kaputt")

    monkeypatch.setattr(reader, "read", broken)
    for _ in range(2):
        run.sweep(world.location.config, all_=True)
    monkeypatch.setattr(reader, "read", real)
    world.request(DEPTH, "4779")

    (served,) = world.depth().served

    assert served.outcome is requests.Outcome.FINISHED
    analysis = analyses.path(world.dossier("4779 Halle"), "Brief.txt").read_text(encoding="utf-8")
    assert "Brief an die Halle" in analysis
    new = [v for v in world.attempts(domain.AttemptType.READ) if v.run == served_run(world)]
    assert [v.result for v in new] == [domain.Result.OK]


def served_run(world: World) -> str:
    """The ID of the last run of the deep-scan trace."""
    return [e.run for e in ledger.events(world.book()) if e.run_type == "deep_scan"][-1]


def test_once_more_gives_timeout_two_new_attempts(world, monkeypatch):
    """Too long
    twice → blocked; "nochmal" reads once immediately, the next run once more, then blocked."""
    world.case("4779 Halle", {"Brief.txt": "Brief\n"})
    calls = []

    def too_long(path, *, depth, values):
        calls.append(depth)
        raise domain.Timeout("zu lange")

    monkeypatch.setattr(reader, "read", too_long)
    world.location.config_change({"features": {"deep_scan": {"extensions": ["pdf"]}}})
    for _ in range(3):
        run.sweep(world.location.config, all_=True)
    assert len(calls) == 2
    world.request(DOSSIER, "4779")

    world.dossiers()
    assert len(calls) == 3
    run.sweep(world.location.config, all_=True)
    run.sweep(world.location.config, all_=True)
    assert len(calls) == 4


# === Looking up ==================================================================================


def test_ambiguous_number_names_all_folders_reads_nothing_and_receipts(world):
    """Also for a dossier request in the service."""
    for name in ("1370 A", "1370 B", "1370 C", "6437 Torfeld X"):
        world.case(name)
    world.request(DEPTH, "1370")
    world.request(DOSSIER, "1370")

    (depth,) = world.depth().served
    (dossier,) = world.dossiers().served

    for served, kind in ((depth, DEPTH), (dossier, DOSSIER)):
        assert served.outcome is requests.Outcome.AMBIGUOUS
        assert served.hit == ("1370 A", "1370 B", "1370 C")
        notice = world.notice(kind, "1370")
        assert notice["titel"] == "Mehrere Ordner"
        assert "1370 A, 1370 B, 1370 C" in notice["text"]
        assert world.located(kind) == []
    assert world.dossiers() == requests.Result()
    assert world.attempts(domain.AttemptType.CASE) == []
    assert world.dossier_names() == []


@pytest.mark.parametrize("kind", [DEPTH, DOSSIER])
def test_not_found_is_receipted(world, kind):
    """For both kinds."""
    world.request(kind, "9999")
    serve = world.depth if kind is DEPTH else world.dossiers

    (served,) = serve().served

    assert served.outcome is requests.Outcome.NOT_FIND
    assert world.notice(kind, "9999")["text"] == "Den Vorgang 9999 gibt es nicht."
    assert world.located(kind) == []


def test_folder_known_only_to_the_directory_does_not_exist(world):
    """The rule does not
    find the folder → "gibt es nicht" for both, nothing read, no "mehrdeutig"."""
    world.case("Ablage/Kunde X/120 Versteckt")
    world.request(DEPTH, "120")
    world.request(DOSSIER, "120")

    world.depth()
    world.dossiers()

    for kind in (DEPTH, DOSSIER):
        assert world.notice(kind, "120")["text"] == "Den Vorgang 120 gibt es nicht."
        assert world.located(kind) == []
    assert world.dossier_names() == []


def test_finding_by_number_name_and_dossier_id(world):
    """All hits by name, none → empty; the
    dossier ID of a dossier (key) and of a folder without a case (manifest)."""
    world.case("1370 B")
    world.case("1370 A")
    world.unit("Geräte", {"Liste.txt": "Liste\n"})
    run.sweep(world.location.config)
    round_ = world.round

    assert [o.folder_name for o in requests.find(round_, "1370")] == ["1370 A", "1370 B"]
    assert [o.folder_name for o in requests.find(round_, "1370 B")] == ["1370 B"]
    dossier_id = dossier_key.read(world.dossier("1370 B")).dossier_id
    assert [o.folder_name for o in requests.find(round_, dossier_id)] == ["1370 B"]
    stock = manifest.stock(world.location.work_dir).values()
    (unit,) = [e for e in stock if e.header.type == "Allgemein"]
    assert [o.folder_name for o in requests.find(round_, unit.header.dossier_id)] == ["Geräte"]
    assert requests.find(round_, "4711") == ()


def test_request_finds_before_starting_year_and_free_folder(world):
    """A request finds a case in the
    collection folder before `starting_at_year` and a free folder by its name."""
    world.location.config_change(
        {
            "storage": {
                "sources": [
                    _source("Projekt"),
                    _source(
                        "Angebot",
                        collection_folder=[
                            {"pattern": r"^Angebote (?P<year>\d{4})", "starting_at_year": 2024}
                        ],
                    ),
                    {"type": "Allgemein", "only_text": True},
                ]
            }
        }
    )
    world.case("Angebote 2021/121 Altbau", kind="Angebot")
    world.case("Angebote 2021/122 Garage", kind="Angebot")
    world.case("Angebote 2025/250 Neubau", kind="Angebot")
    world.unit("Maschinen", {"Liste.txt": "Liste der Maschinen\n"})
    run.sweep(world.location.config)
    assert world.dossier_names("Angebot") == ["250 Neubau"]
    world.request(DEPTH, "121")
    world.request(DEPTH, "Maschinen")

    assert [b.outcome for b in world.depth().served] == [requests.Outcome.FINISHED] * 2

    assert [a.rel_path for a in analyses.existing_one(world.dossier("121 Altbau", "Angebot"))] == [
        "Brief.txt"
    ]
    unit = world.location.memory / "Allgemein" / "Maschinen"
    analysis = analyses.path(unit, "Liste.txt").read_text(encoding="utf-8")
    assert "Liste der Maschinen" in analysis and "_Project" not in analysis
    run.sweep(world.location.config)
    assert world.dossier_names("Angebot") == ["121 Altbau", "250 Neubau"]


def test_request_for_the_loose_files_of_a_volume(world):
    world.case("4779 Halle")
    world.unit("Rechnungen", {"R1.txt": "Rechnung\n"})
    (world.general / "Notiz.txt").write_text("Notiz\n", encoding="utf-8")
    world.request(DEPTH, "Allgemein (lose Dateien)")

    (served,) = world.depth().served

    assert served.outcome is requests.Outcome.FINISHED and served.acknowledged
    unit = world.location.memory / "Allgemein" / "Allgemein (lose Dateien)"
    assert [a.rel_path for a in analyses.existing_one(unit)] == ["Notiz.txt"]


# === Dossier request =============================================================================


def test_dossier_request_reads_waits_and_stays_in_place(world):
    """Read but not receipted, also in the service (two rounds); a unique number as before; a
    folder never read is found over the drive."""
    world.case("6437 Torfeld")
    world.request(DOSSIER, "6437")

    (first,) = world.dossiers().served
    (secondary,) = world.dossiers().served

    assert first.outcome is requests.Outcome.WAIT and not first.acknowledged
    assert secondary.outcome is requests.Outcome.INGEST
    assert world.notice(DOSSIER, "6437")["titel"] == "Akte 6437 wird aufbereitet · wartet"
    assert world.located(DOSSIER) == ["6437.json"]
    assert world.dossier_names() == ["6437 Torfeld"]
    assert len(manifest.stock(world.location.work_dir)) == 1
    assert len(world.attempts(domain.AttemptType.CASE)) == 1
    (line,) = world.once_more()
    assert line.request == "6437.json"
    assert [e.run_type for e in ledger.events(world.book())] == ["case", "case"]


def test_dossier_request_with_dossier_id_reads_exactly_that(world):
    for name in ("1370 A", "1370 B", "1370 C"):
        world.case(name)
    run.sweep(world.location.config)
    dossier_id = dossier_key.read(world.dossier("1370 B")).dossier_id
    world.request(DOSSIER, dossier_id)

    (served,) = world.dossiers().served

    assert served.outcome is requests.Outcome.WAIT and served.dossier_id == dossier_id
    new = world.attempts(domain.AttemptType.CASE)[-1]
    assert new.unit.folder_name == "1370 B"


def test_removed_folder_does_not_count(world):
    rel_path = world.case("1001 Alt")
    stays = world.case("1001 Neu")
    run.sweep(world.location.config)
    rel_path.rename(rel_path.parent.parent / "aside_old")
    world.request(DOSSIER, "1001")

    (served,) = world.dossiers().served
    assert served.outcome is requests.Outcome.WAIT
    assert world.attempts(domain.AttemptType.CASE)[-1].unit.folder_name == "1001 Neu"
    figure = len(world.attempts(domain.AttemptType.CASE))
    world.dossiers()
    assert len(world.attempts(domain.AttemptType.CASE)) == figure

    stays.rename(stays.parent.parent / "aside_new")
    world.request(DOSSIER, "1001")
    (served,) = world.dossiers().served
    assert served.outcome is requests.Outcome.NOT_FIND


def test_dossier_request_for_free_folder_without_dossier(world):
    """A dossier request for a free folder without a dossier is receipted."""
    world.unit("Geräte", {"Liste.txt": "Liste\n"})
    world.request(DOSSIER, "Geräte")

    (served,) = world.dossiers().served

    assert served.outcome is requests.Outcome.ERROR
    notice = world.notice(DOSSIER, "Geräte")
    assert notice["titel"] == "Akte Geräte nicht möglich"
    assert "keine Akte" in notice["text"]
    assert world.located(DOSSIER) == []


def test_reading_fails_silently(world, monkeypatch):
    """Reading without a fresh manifest: the dossier request is receipted."""
    world.case("6437 Torfeld")
    world.request(DOSSIER, "6437")

    def quiet(assignment, items, **more):
        return case_read.Result(assignment=assignment, was_read=False, manifest=None)

    monkeypatch.setattr(case_read, "read", quiet)

    (served,) = world.dossiers().served

    assert served.outcome is requests.Outcome.ERROR
    notice = world.notice(DOSSIER, "6437")
    assert "Fehler" in notice["text"] and "konnte nicht eingelesen werden" in notice["text"]
    assert world.located(DOSSIER) == []


def test_ledger_unreadable_changes_nothing(world, monkeypatch):
    world.case("4779 Halle")
    world.request(DEPTH, "4779")
    world.request(DOSSIER, "4779")

    def unreadable(*arguments, **more):
        raise ledger.NotReadable("Logbuch nicht lesbar: kaputt")

    monkeypatch.setattr(ledger, "open_ledger", unreadable)
    with pytest.raises(ledger.NotReadable):
        world.depth()
    with pytest.raises(ledger.NotReadable):
        world.dossiers()
    monkeypatch.undo()

    assert world.located(DEPTH) == ["4779.json"] and world.located(DOSSIER) == ["4779.json"]
    assert world.notice(DEPTH, "4779") is None and world.notice(DOSSIER, "4779") is None
    assert world.dossier_names() == []


def test_checkmark_before_every_reading_and_deep_scan(world):
    """Requests pass the hook to every reading, and the deep scan trace passes the sign of life to
    every deep scan (before the case; per document the tick writes)."""
    world.case("4779 Halle")
    world.case("6437 Torfeld")
    world.request(DEPTH, "4779")
    world.request(DOSSIER, "6437")
    called = []

    world.depth(meanwhile=lambda: called.append("depth"))
    world.dossiers(meanwhile=lambda: called.append("dossier"))

    assert called == ["depth", "depth", "dossier"]


def test_request_does_not_start_full_text(world, monkeypatch):
    """Even in the quiet window with full text
    switched on, only the requested case is scanned."""
    world.location.config_change(
        {
            "features": {"full_text": {"enabled": True}},
            "times": {"rest_days": [0, 1, 2, 3, 4, 5, 6]},
        }
    )
    world.location.case_create("Projekt", "1001 Aktiv", {"a.txt": "a\n"}, time=datetime.now())
    world.case("4779 Halle")
    run.sweep(world.location.config)
    world.request(DEPTH, "4779")

    world.depth()

    (attempt,) = world.attempts(domain.AttemptType.DEPTH_CASE)
    assert attempt.unit.folder_name == "4779 Halle"


# === AI part of the dossier request =========================================================


def _serve_dossier_request(world) -> domain.Request:
    world.case("6437 Torfeld")
    world.request(DOSSIER, "6437")
    world.dossiers()
    (request,) = inbox.requests(world.inbox, DOSSIER)
    return request


def test_ai_part_runs_waits_and_end_is_posted_before_the_receipt(world, monkeypatch):
    """AI part: "läuft seit …", back to "wartet", and the end is on the notice board
    before the request is receipted (a crash in between loses nothing)."""
    request = _serve_dossier_request(world)
    since = datetime(2026, 11, 23, 10, 5)

    requests.dossier_running(world.round, request, since=since)
    assert world.notice(DOSSIER, "6437")["titel"] == "Akte 6437 wird aufbereitet · läuft seit 10:05"
    requests.dossier_wait(world.round, request)
    assert world.notice(DOSSIER, "6437")["titel"] == "Akte 6437 wird aufbereitet · wartet"
    assert world.located(DOSSIER) == ["6437.json"]

    seen = []
    real = inbox.acknowledge

    def acknowledge(location, meant):
        seen.append(world.notice(DOSSIER, "6437")["titel"])
        real(location, meant)

    monkeypatch.setattr(inbox, "acknowledge", acknowledge)
    requests.dossier_finish(world.round, request, feedback.State.FINISHED)

    assert seen == ["Akte 6437 ist aufbereitet"]
    assert world.located(DOSSIER) == []
    assert len(world.once_more()) == 1  # the AI writes no `nochmal` line


def test_ai_part_empty_and_not_possible(world):
    request = _serve_dossier_request(world)
    requests.dossier_finish(
        world.round, request, feedback.State.ERROR, reason="Nicht möglich: Akte am 23.11."
    )
    notice = world.notice(DOSSIER, "6437")
    assert notice["titel"] == "Akte 6437 nicht möglich"
    assert "Nicht möglich: Akte am 23.11." in notice["text"] and "Administrator" in notice["text"]
    assert world.located(DOSSIER) == []


@pytest.mark.parametrize(
    "state", [feedback.State.WAIT, feedback.State.RUNNING, feedback.State.SEVERAL]
)
def test_ai_part_knows_only_the_ends_of_a_dossier_request(world, state):
    request = _serve_dossier_request(world)
    with pytest.raises(ValueError):
        requests.dossier_finish(world.round, request, state)
    assert world.located(DOSSIER) == ["6437.json"]


def test_ai_part_waits_with_reason_and_stays_in_place(world):
    """What the request is waiting for at the AI is shown in the window (waiting, with expiry
    time); it stays in place."""
    request = _serve_dossier_request(world)
    until = datetime.now().replace(hour=23, minute=0, second=0, microsecond=0)
    requests.dossier_wait(world.round, request, feedback.State.QUOTA, until=until)
    notice = world.notice(DOSSIER, "6437")
    assert notice["titel"].startswith("Akte 6437 · wartet auf KI-Kontingent bis ")
    assert "gueltig_bis" in notice

    requests.dossier_wait(world.round, request, feedback.State.AI_FROM)
    notice = world.notice(DOSSIER, "6437")
    assert notice["titel"] == "Akte 6437 · wartet, KI abgeschaltet (Störung)"
    assert notice["art"] == "stoerung"
    assert world.located(DOSSIER) == ["6437.json"]


_SAVING = {"rest_days": [0, 1, 2, 3, 4, 5, 6], "tick_s": 300, "wake_every_h": 2}


def _valid_until(notice: dict) -> datetime:
    return datetime.fromisoformat(notice["gueltig_bis"]).astimezone().replace(tzinfo=None)


def test_ai_part_waits_beyond_the_planned_sleep(world, monkeypatch):
    """The AI round writes at 12:03, the machine sleeps until 14:00: valid until three ticks
    after that."""
    request = _serve_dossier_request(world)
    world.location.config_change({"times": _SAVING})
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    monkeypatch.setattr(clock, "now", lambda: datetime(2030, 6, 3, 12, 3))
    requests.dossier_wait(world.round, request, feedback.State.QUOTA)
    assert _valid_until(world.notice(DOSSIER, "6437")) == datetime(2030, 6, 3, 14, 15)


def test_validity_counts_from_the_writing_not_from_the_begin_of_the_work(world, monkeypatch):
    """The work on the requests begins at 11:58, the entry arises at 12:03, after the wake time
    12:00: it is valid beyond the following one (14:00)."""
    world.location.config_change({"times": _SAVING})
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    world.request(DEPTH, "4779")
    (request,) = inbox.requests(world.inbox, DEPTH)
    monkeypatch.setattr(clock, "now", lambda: datetime(2030, 6, 3, 11, 58))
    tasks = requests._Tasks(world.round, world.book(), True, None, None)
    monkeypatch.setattr(clock, "now", lambda: datetime(2030, 6, 3, 12, 3))
    tasks.notify(request, feedback.State.WAIT)
    assert _valid_until(world.notice(DEPTH, "4779")) == datetime(2030, 6, 3, 14, 15)


# === Second request per case ====================================================================


def _done_dossier_request(world, monkeypatch) -> None:
    """A dossier request, read and finished by the AI (receipted). The clock advances one second
    per query, so that the receipt and the `nochmal` lines never fall into the same second."""
    posed = fake_clock.FakeClock(
        datetime.now().replace(microsecond=0), per_query_params=timedelta(seconds=1)
    )
    posed.insert(monkeypatch, clock, monotonic=None, sleep=None)
    request = _serve_dossier_request(world)
    requests.dossier_finish(world.round, request, feedback.State.FINISHED)
    assert world.located(DOSSIER) == []


def test_second_dossier_request_after_the_receipt_rereads(world, monkeypatch):
    """Requesting the same file a second time means one new "nochmal" and one new
    read; the `nochmal` line of the first lies before its receipt and does not count. The new
    line remains the own one over the rounds: no further "nochmal", no rereading."""
    _done_dossier_request(world, monkeypatch)
    world.request(DOSSIER, "6437")

    (first,) = world.dossiers().served
    (secondary,) = world.dossiers().served

    assert first.outcome is requests.Outcome.WAIT
    assert secondary.outcome is requests.Outcome.INGEST
    assert [z.request for z in world.once_more()] == ["6437.json", "6437.json"]
    assert len(world.attempts(domain.AttemptType.CASE)) == 2
    assert world.located(DOSSIER) == ["6437.json"]


def test_second_dossier_request_without_done_as_before(world, monkeypatch):
    """If `_erledigt` is missing (emptied), the old behavior applies — the line of
    the first request counts, nothing is reread, and no loop arises."""
    _done_dossier_request(world, monkeypatch)
    done = world.inbox / inbox.DOSSIER_FOLDER / inbox.DONE
    for file in done.iterdir():
        file.unlink()
    done.rmdir()
    world.request(DOSSIER, "6437")

    (first,) = world.dossiers().served
    (secondary,) = world.dossiers().served

    assert first.outcome is requests.Outcome.INGEST
    assert secondary.outcome is requests.Outcome.INGEST
    assert len(world.once_more()) == 1
    assert len(world.attempts(domain.AttemptType.CASE)) == 1


@pytest.mark.parametrize(
    "state", [feedback.State.RUNNING, feedback.State.FINISHED, feedback.State.ERROR]
)
def test_ai_part_waits_only_with_a_waiting_reason(world, state):
    request = _serve_dossier_request(world)
    with pytest.raises(ValueError):
        requests.dossier_wait(world.round, request, state)
    assert world.located(DOSSIER) == ["6437.json"]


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


def test_deep_scan_request_is_held_while_served(world, holds, monkeypatch):
    """A deep scan request: held over ingest, deep scan and web output, once (the ingest nests
    inside)."""
    world.case("4779 Halle")
    world.request(DEPTH, "4779")
    seen = _depth_at(
        monkeypatch, holds, "vbkb.tasks.deep_scan.scan", "vbkb.tasks.web_output.maintain"
    )

    (served,) = world.depth().served

    assert served.outcome is requests.Outcome.FINISHED
    assert seen == {"vbkb.tasks.deep_scan.scan": [1], "vbkb.tasks.web_output.maintain": [1]}
    assert holds.events == ["take", "release"]


def test_dossier_request_is_held_while_served(world, holds, monkeypatch):
    """A dossier request: held over reading and web output."""
    world.case("6437 Torfeld")
    world.request(DOSSIER, "6437")
    seen = _depth_at(monkeypatch, holds, "vbkb.tasks.web_output.maintain")

    (served,) = world.dossiers().served

    assert served.outcome is requests.Outcome.WAIT
    assert seen == {"vbkb.tasks.web_output.maintain": [1]}
    assert holds.events == ["take", "release"]


def test_no_request_no_hold(world, holds):
    """Looking for requests in an empty inbox does not hold the machine awake."""
    world.case("4779 Halle")

    assert world.depth().served == () and world.dossiers().served == ()
    assert holds.events == []


def test_hold_is_released_after_a_crash(world, holds, monkeypatch):
    """An abort while serving passes through; the hold is released."""
    world.case("4779 Halle")
    world.request(DEPTH, "4779")
    places.feed(monkeypatch, "vbkb.tasks.deep_scan.scan")

    with pytest.raises(places.ProcessDies):
        world.depth()

    assert holds.events == ["take", "release"]
    assert holds.depth == 0
