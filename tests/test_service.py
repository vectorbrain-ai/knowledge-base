"""Tests for `flows.service`: lock, wakefulness, round, faults and pause.

The clock is fixed and advances only when sleeping (a pause is a tick). Reading uses the real
reader for text files. How many rounds a service runs is set by the test (`rounds`);
otherwise it would run forever.
"""

import contextlib
import dataclasses
import json
import logging
import queue
import shutil
import sys
import threading
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import addon_example, connector_example, quota_example
from tests.environment import locations as test_locations
from tests.environment import places
from tests.environment.fake_clock import FakeClock
from tests.environment.smtp_replace import SmtpReplace
from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, settings
from vbkb.flows import ai_round, run, service, tick
from vbkb.render import wording
from vbkb.rules import fault_state
from vbkb.storage import (
    dossier_key,
    dossier_parts,
    inbox,
    ledger,
    manifest,
    notice_folder,
    pulse,
    web_folder,
)
from vbkb.tasks import faults, feedback, web_output

PATTERN = r"^(?P<number>\d{3,5})[ _](?P<name>.+)$"
TUESDAY_10 = datetime(2030, 6, 4, 10, 0, 0)
TUESDAY_23 = datetime(2030, 6, 4, 23, 0, 0)
SATURDAY_10 = datetime(2030, 6, 8, 10, 0, 0)
TICK_S = 300
DAEMON_S = 60  # default of `times.daemon_s`: the step of the pause
STEPS = TICK_S // DAEMON_S
TRIGGER = domain.FaultTrigger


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

    def launch(self, rounds: int = 1, **more) -> service.Result:
        return service.launch(self.location.config, rounds=rounds, **more)

    def case(self, rel_path: str, files=None, *, kind="Projekt", time=test_locations.EXAMPLE_TIME):
        return self.location.case_create(
            kind, rel_path, files or {"Brief.txt": f"{rel_path}\n"}, time=time
        )

    def volume_add(self) -> None:
        """The general volume joins the config with its first unit (an empty one is "not
        mounted" in the start check)."""
        volumes = self.location.config_read()["machine"]["volumes"]
        if not any(v["type"] == "Allgemein" for v in volumes):
            volumes.append({"type": "Allgemein", "path": str(self.general)})
            self.location.config_change({"machine": {"volumes": volumes}})

    def unit(self, name: str, text: str) -> Path:
        folder = self.general / name
        folder.mkdir(parents=True)
        self.volume_add()
        (folder / "Notiz.txt").write_text(text, encoding="utf-8")
        test_locations.time_set(folder / "Notiz.txt", test_locations.EXAMPLE_TIME)
        return folder

    def book(self) -> ledger.Ledger:
        return ledger.open_ledger(self.location.log_folder)

    def runs(self) -> list[str]:
        """Run kinds of the service's runs, in their order."""
        return [
            str(e.run_type)
            for e in ledger.events(
                self.book(),
                process=domain.Process.SERVICE,
                event=domain.Event.RUN_BEGIN,
            )
        ]

    def open(self) -> dict:
        return fault_state.open_ones(ledger.fault_event(self.book()))

    def fault_steps(self, trigger: domain.FaultTrigger) -> list[domain.Event]:
        return [e.event for e in ledger.events(self.book(), trigger=trigger)]

    def request(self, case: str, kind: str = "deep_scan", **more) -> None:
        folder = locations.compose(self.round).inbox
        if kind == "hub":
            folder = folder / inbox.DOSSIER_FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        content = {"case": case, "computer": "PC-01", **more}
        (folder / f"{case}.json").write_text(json.dumps(content), encoding="utf-8")

    def located(self, kind: domain.RequestType) -> list[str]:
        location = locations.compose(self.round).inbox
        return [a.file for a in inbox.requests(location, kind)]

    def dossier(self, name: str, kind: str = "Projekt") -> Path:
        return locations.compose(self.round).dossier_folder(kind) / name

    def reading(self) -> list[domain.Attempt]:
        return ledger.attempts(self.book(), types=[domain.AttemptType.CASE])


@pytest.fixture
def fake_clock(monkeypatch) -> FakeClock:
    posed = FakeClock(TUESDAY_10)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def world(tmp_path, fake_clock, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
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
            "ai": {"connector": "claude", "quota": "brake"},
            "times": {"tick_s": TICK_S},
        },
        example=False,
    )
    general = location.file_store / "Allgemein"
    general.mkdir()
    yield World(location=location, general=general, fake_clock=fake_clock)
    log.setup()
    if (location.log_folder / ledger.FILE_NAME).exists():
        ledger.close(ledger.open_ledger(location.log_folder))


# --- Start, lock, wakefulness -------------------------------------------------------------------


def test_second_service_does_nothing(world, caplog, monkeypatch):
    """If one holds the lock, a second
    does nothing, and the log warns "läuft bereits"; afterwards the lock is free, a new one
    runs."""
    world.case("1001_Halle")
    held = locks.take(service.lock_file(world.location.work_dir))
    try:
        trap = places.trap(monkeypatch, "vbkb.flows.run.traverse")
        result = world.launch()
        assert result.outcome is service.Outcome.OCCUPIED
        assert "läuft bereits" in result.notice
        assert "dieser Start endet" in result.notice
        assert trap.calls == []
        assert "Service does not start: already running" in caplog.text
        log = world.location.log_folder / service.LOG
        assert "Service does not start: already running" in log.read_text(encoding="utf-8")
    finally:
        locks.release(held)
    monkeypatch.undo()
    world.fake_clock.insert(monkeypatch, clock)

    result = world.launch()

    assert result.outcome is service.Outcome.FINISH
    assert world.runs() == ["poll"]
    assert not locks.occupied(service.lock_file(world.location.work_dir))


@pytest.mark.skipif(sys.platform != "win32", reason="Wachzustand gibt es nur unter Windows")
def test_service_keeps_the_machine_awake_between_runs_too(world, monkeypatch):
    """In continuous operation the machine stays awake between runs, at every step of the pause;
    only the end of the service releases it. Outside the service the end of a run releases
    it."""
    world.case("1001_Halle")
    conditions: list[int] = []
    monkeypatch.setattr(processes, "_execution_condition", conditions.append)
    in_pause: list[int] = []
    sleep = clock.sleep

    def pause(seconds: float) -> None:
        in_pause.append(processes.awake_depth())
        sleep(seconds)

    monkeypatch.setattr(clock, "sleep", pause)

    world.launch(rounds=3)

    assert in_pause == [1] * (2 * STEPS)
    assert conditions == [
        processes.IT_CONTINUOUS | processes.IT_SYSTEM_REQUIRED,
        processes.IT_CONTINUOUS,
    ]
    assert processes.awake_depth() == 0

    run.poll(world.location.config)
    assert processes.awake_depth() == 0
    assert conditions[-1] == processes.IT_CONTINUOUS


def test_start_without_config_ends_immediately(world, monkeypatch):
    """If the config is missing, the start ends with the message; no round."""
    world.location.config_raw(None)
    trap = places.trap(monkeypatch, "vbkb.flows.service.run_round")

    result = world.launch()

    assert result.outcome is service.Outcome.IMPOSSIBLE
    assert str(world.location.config) in result.notice
    assert trap.calls == []


def test_start_without_log_dir_ends_immediately(world):
    """A required location is missing in the config → end with a message naming it."""
    values = world.location.config_read()
    del values["machine"]["log_folder"]
    world.location.config_write(values)

    result = world.launch()

    assert result.outcome is service.Outcome.IMPOSSIBLE
    assert "machine.log_folder" in result.notice


def test_service_log_in_the_log_dir(world):
    """The log `_service.log` lies in the log dir."""
    world.case("1001_Halle")

    world.launch()

    text = (world.location.log_folder / service.LOG).read_text(encoding="utf-8")
    assert "Service started" in text
    assert "INFO vbkb.flows.run: Run poll-" in text


def test_abort_releases_lock_and_wakefulness(world, monkeypatch):
    """Fault point from 0.3: if the process dies in the middle of reading, the abort passes
    through; lock and wakefulness are free, the tick of the notices stands, and the next start
    rereads."""
    world.case("1001_Halle")
    world.location.config_change({"features": {"notices": {"enabled": True}}})
    places.feed(monkeypatch, "vbkb.storage.manifest.write")

    with pytest.raises(places.ProcessDies):
        world.launch(rounds=3)

    assert not locks.occupied(service.lock_file(world.location.work_dir))
    assert processes.awake_depth() == 0
    assert not any(f.name == service.NOTIFY_TICK for f in threading.enumerate())
    monkeypatch.undo()
    world.fake_clock.insert(monkeypatch, clock)

    assert world.launch().outcome is service.Outcome.FINISH
    assert len(manifest.stock(world.location.work_dir)) == 1


# --- Start check --------------------------------------------------------------------------------


def test_nothing_is_started_without_the_company_memory(world, monkeypatch):
    """Memory not reachable → neither sweep nor poll, and nothing arises;
    the fault "vorpruefung" is in the system log."""
    world.case("1001_Halle")
    world.location.memory.rmdir()
    trap = places.trap(monkeypatch, "vbkb.flows.run.traverse")

    result = world.launch(rounds=2)

    assert trap.calls == []
    assert not world.location.memory.exists()
    assert manifest.stock(world.location.work_dir) == {}
    assert world.runs() == []
    fault = world.open()[TRIGGER.PRECHECK]
    assert fault.text.startswith("Gedächtnis: nicht erreichbar")
    assert world.fault_steps(TRIGGER.PRECHECK) == [domain.Event.FAULT_DETECT]
    assert [r.start_check for r in result.rounds] == [(fault.text,), (fault.text,)]


def test_memory_gone_and_back(world):
    """Fault point "memory gone" from 0.3: the round without memory reads nothing and writes no
    heartbeat; once it is back, the fault is over and it goes on."""
    world.case("1001_Halle")
    world.launch()
    inbox_location = locations.compose(world.round).inbox
    beforehand = (inbox_location / pulse.FILE).read_bytes()
    rel_path = world.location.memory.with_name("gedaechtnis-weg")
    world.location.memory.rename(rel_path)
    world.case("1002_Kita")

    world.fake_clock.before_places(timedelta(minutes=5))
    world.launch()

    assert TRIGGER.PRECHECK in world.open()
    assert len(manifest.stock(world.location.work_dir)) == 1
    rel_path.rename(world.location.memory)
    assert (inbox_location / pulse.FILE).read_bytes() == beforehand

    world.fake_clock.before_places(timedelta(minutes=5))
    world.launch()

    assert TRIGGER.PRECHECK not in world.open()
    assert world.fault_steps(TRIGGER.PRECHECK)[-1] is domain.Event.FAULT_PAST
    assert len(manifest.stock(world.location.work_dir)) == 2
    assert (inbox_location / pulse.FILE).read_bytes() != beforehand


def test_volume_gone_services_and_heartbeat_keep_running(world, monkeypatch):
    """If a volume is missing, nothing is read, but
    the services of the add-ons start and the heartbeat names the fault."""
    world.case("1001_Halle")
    shutil.rmtree(world.location.volume("Angebot"))
    started: list[list[str]] = []
    monkeypatch.setattr(
        processes, "detached", lambda command, **more: started.append(list(command)) or 4711
    )
    trap = places.trap(monkeypatch, "vbkb.flows.run.traverse")
    daemon = domain.Daemon(name="example", addon="example", module="tests.addon_example.daemon")

    world.launch(daemons=[daemon])

    assert trap.calls == []
    assert len(started) == 1 and started[0][-1] == "tests.addon_example.daemon"
    inbox_location = locations.compose(world.round).inbox
    content = json.loads((inbox_location / pulse.FILE).read_text(encoding="utf-8"))
    assert "Laufwerk Angebot" in content["faults"]["precheck"]["text"]


def test_service_round_sets_language(world):
    """The language applies from the next round, without a restart."""
    world.location.config_change({"language": "en"})
    world.launch(rounds=1)
    assert wording.language() == "en"
    world.location.config_change({"language": "de"})
    world.launch(rounds=1)
    assert wording.language() == "de"


def test_config_broken_in_the_round(world, monkeypatch):
    """If the config breaks during operation, the start check of the round has
    failed (fault, nothing read); once it is intact again, the fault is over."""
    world.case("1001_Halle")
    intact = world.location.config.read_text(encoding="utf-8")
    round_ = service.run_round
    counter = {"round": 0}

    def broken_in_first(start, tick):
        counter["round"] += 1
        world.location.config_raw("{broken" if counter["round"] == 1 else intact)
        return round_(start, tick)

    monkeypatch.setattr(service, "run_round", broken_in_first)

    result = world.launch(rounds=2)

    first, secondary = result.rounds
    assert first.start_check and first.start_check[0].startswith("Anpassung: ")
    assert first.was_read is None
    assert secondary.start_check == ()
    assert world.fault_steps(TRIGGER.PRECHECK) == [
        domain.Event.FAULT_DETECT,
        domain.Event.FAULT_PAST,
    ]


def test_config_broken_under_en(world, monkeypatch, caplog):
    """Residual search R1: the prefix of the fault line comes from the catalog, the log line is
    fixed in English."""
    world.location.config_change({"language": "en"})
    round_ = service.run_round

    def broken(start, tick):
        world.location.config_raw("{broken")
        return round_(start, tick)

    monkeypatch.setattr(service, "run_round", broken)
    caplog.set_level(logging.ERROR)

    (first,) = world.launch(rounds=1).rounds

    assert first.start_check[0].startswith("Config: ")
    assert "Start check failed: config: " in caplog.text


def test_start_check_log_without_catalog_lines(world, caplog):
    """Residual search R1: the log line names only the number of error lines (display text)."""
    world.case("1001_Halle")
    world.location.memory.rmdir()
    caplog.set_level(logging.ERROR)

    (first,) = world.launch(rounds=1).rounds

    assert first.start_check[0].startswith("Gedächtnis: nicht erreichbar")
    assert "Start check failed: 1 finding" in caplog.text
    assert "nicht erreichbar" not in caplog.text


# --- Reading: sweep, poll -----------------------------------------------------------------------


def test_poll_by_day_sweep_once_at_night(world):
    """By day only poll; in the quiet window one sweep
    per night, then the poll again; the next evening a sweep again."""
    world.case("1001_Halle")

    world.launch(rounds=2)
    assert world.runs() == ["poll", "poll"]

    world.fake_clock.places(TUESDAY_23)
    world.launch(rounds=3)
    assert world.runs()[2:] == ["sweep", "poll", "poll"]

    world.fake_clock.places(TUESDAY_23 + timedelta(days=1))
    world.launch()
    assert world.runs()[-1] == "sweep"


def test_one_sweep_per_day_at_the_weekend(world):
    """On rest days quiet window all day, one sweep
    per day (interval over 20 hours)."""
    world.case("1001_Halle")
    world.fake_clock.places(SATURDAY_10)

    world.launch(rounds=3)
    world.fake_clock.places(SATURDAY_10 + timedelta(hours=8))
    world.launch()
    world.fake_clock.places(SATURDAY_10 + timedelta(days=1))
    world.launch()

    assert world.runs() == ["sweep", "poll", "poll", "poll", "sweep"]


def test_new_case_comes_with_the_sweep(world, caplog):
    """A new folder with old files is read after the nightly sweep,
    its dossier with `_Project.md` exists; the log shows the sweep."""
    world.case("1001_Halle", time=datetime(2015, 1, 2, 3, 4, 5))
    world.fake_clock.places(TUESDAY_23)

    world.launch()

    assert (world.dossier("1001_Halle") / "_Project.md").is_file()
    ends = ledger.events(world.book(), event=domain.Event.RUN_FINISH)
    assert [(e.run_type, e.text) for e in ends] == [("sweep", None)]
    assert "Round: sweep" in caplog.text


def test_service_without_manifests_rereads_and_the_dossier_stays(world):
    """Work dir empty, dossiers already in the memory → the case is
    reread (manifest arises), the dossier ID stays, no duplicate dossier, `_Project.md` exists."""
    world.case("1001_Halle")
    world.launch()
    dossier_id = dossier_key.read(world.dossier("1001_Halle")).dossier_id
    shutil.rmtree(world.location.work_dir)

    world.fake_clock.before_places(timedelta(minutes=5))
    world.launch()

    assert list(manifest.stock(world.location.work_dir)) == [dossier_id]
    dossiers = [p.name for p in world.dossier("1001_Halle").parent.iterdir() if p.is_dir()]
    assert dossiers == ["1001_Halle"]
    assert dossier_key.read(world.dossier("1001_Halle")).dossier_id == dossier_id
    assert (world.dossier("1001_Halle") / "_Project.md").is_file()
    assert len(world.reading()) == 2


# --- The tick beside requests and reading -------------------------------------------------------


def _threads_of_the_tick() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == tick.THREAD]


def test_tick_runs_beside_requests_and_reading_only(world, monkeypatch):
    """Requests of both kinds and reading have the thread of the tick beside them; the heartbeat at
    the end of the round comes after its end."""
    beside: list[tuple[str, int]] = []
    for name in ("requests.serve", "run.traverse", "tick._heartbeat_write"):
        places.feed(
            monkeypatch,
            f"vbkb.flows.{name}",
            error=None,
            action=lambda name=name: beside.append((name, len(_threads_of_the_tick()))),
            permanent=True,
        )

    world.launch()

    assert beside == [
        ("requests.serve", 1),
        ("requests.serve", 1),
        ("run.traverse", 1),
        ("tick._heartbeat_write", 0),
    ]


def test_heartbeat_goes_on_during_a_long_case(world, monkeypatch):
    """One case lasts longer than two ticks: meanwhile two heartbeats are written, and they say
    that a run is going on."""
    monkeypatch.setattr(tick, "_interval_s", lambda round_: 0.01)
    world.case("1001_Halle")
    _web(world).mkdir()  # as after the first run
    written: queue.Queue[dict] = queue.Queue()
    write = web_folder.state_write

    def record(web, content):
        write(web, content)
        written.put(content)

    monkeypatch.setattr(web_folder, "state_write", record)
    during: list[dict] = []

    def long_case() -> None:
        for _ in range(2):
            during.append(written.get(timeout=30))
            world.fake_clock.before_places(timedelta(seconds=TICK_S))

    _during(monkeypatch, "vbkb.tasks.case_read.read", long_case)

    result = world.launch()

    times = [datetime.fromisoformat(content["time"]) for content in during]
    assert times[1] - times[0] >= timedelta(seconds=TICK_S)
    assert during[1]["running"]["run_type"] == "poll"
    assert result.rounds[0].iteration.outcome is run.Outcome.FINISHED


@pytest.mark.parametrize("error", [RuntimeError("broken"), domain.RunImpossible("share gone")])
def test_error_in_the_tick_does_not_cost_the_run(world, monkeypatch, caplog, error):
    """The error costs only its tick: the next one tries again, the case is read."""
    monkeypatch.setattr(tick, "_interval_s", lambda round_: 0.01)
    world.case("1001_Halle")
    twice = threading.Event()
    heartbeat = tick.Tick.heartbeat
    tries: list[int] = []

    def fails_beside(self, round_, *, immediately=False):
        if immediately:
            return heartbeat(self, round_, immediately=True)
        tries.append(1)
        if len(tries) == 2:
            twice.set()
        raise error

    monkeypatch.setattr(tick.Tick, "heartbeat", fails_beside)
    waited: list[bool] = []
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: waited.append(twice.wait(30)))

    result = world.launch()

    assert waited == [True]
    assert result.rounds[0].failed is None
    assert result.rounds[0].iteration.outcome is run.Outcome.FINISHED
    assert len(world.reading()) == 1
    assert f"Tick skipped ({error})" in caplog.text


def test_reading_and_tick_at_the_same_time(world, monkeypatch, caplog):
    """Many cases with web output after each, beside them ticks without a pause: ledger,
    overview, page "KI-Kontingent", daemons and the settings read anew get along. Nothing fails, and
    the page and its card are there together at the end."""
    names = [f"{number}_Halle" for number in range(1001, 1013)]
    for name in names:
        world.case(name)
    world.request("1001")
    monkeypatch.setattr(tick, "_interval_s", lambda round_: 0)
    monkeypatch.setattr(tick._Counter, "due", lambda counter, interval_s: True)
    monkeypatch.setattr(run, "OVERVIEW_S", 0)
    started: list[object] = []
    monkeypatch.setattr(
        processes, "detached", lambda *arguments, **more: started.append(arguments) or 4711
    )
    during: list[int] = []
    ticks = places.with_write(monkeypatch, "vbkb.tasks.heartbeat.state_write")
    _during(
        monkeypatch,
        "vbkb.tasks.case_read.read",
        *[lambda: during.append(len(ticks.calls))] * (len(names) + 1),
    )
    daemon = addon_example.daemon(world.location.work_dir)

    result = world.launch(rounds=2, load=_ai_load(), daemons=[daemon])

    assert [r.failed for r in result.rounds] == [None, None]
    assert sorted(set(_names_read(world))) == names
    assert all(attempt.result is domain.Result.OK for attempt in world.reading())
    assert during[-1] > during[0] and started
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []
    web = _web(world)
    assert (web / AI_PAGE).is_file()
    assert f'href="{AI_PAGE}"' in (web / "index.html").read_text(encoding="utf-8")
    assert web_folder.state_read(web)["incident"] == []


# --- A request during reading -------------------------------------------------------------------


def _during(monkeypatch, name: str, *actions) -> places.Place:
    """Runs one of `actions` at each of the first calls of the place."""
    steps = iter(actions)
    return places.feed(
        monkeypatch,
        name,
        error=None,
        action=lambda: next(steps, lambda: None)(),
        permanent=True,
    )


def _names_read(world: World) -> list[str]:
    return [attempt.unit.folder_name for attempt in world.reading()]


def test_run_ends_after_the_case_when_a_request_arrives(world, monkeypatch):
    """The case being read is finished, the next round follows without a pause, serves the
    request and then goes on with the rest."""
    for name in ("1001_Halle", "1002_Lager", "1003_Turm"):
        world.case(name)
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: world.request("1001"))

    first, second = world.launch(rounds=2).rounds

    assert first.iteration.outcome is run.Outcome.INTERRUPTED
    assert len(first.iteration.was_read) == 1
    assert first.pause is False and first.failed is None
    assert world.fake_clock.pauses == []
    assert second.iteration.outcome is run.Outcome.FINISHED and second.pause is True
    assert _names_read(world) == ["1003_Turm", "1001_Halle", "1002_Lager"]
    assert world.runs() == ["poll", "deep_scan", "poll"]
    assert world.located(domain.RequestType.DEEP_SCAN) == []
    assert TRIGGER.ROUND not in world.open()


def test_run_ends_while_listing_when_a_request_arrives(world, monkeypatch):
    for name in ("1001_Halle", "1002_Lager", "1003_Turm"):
        world.case(name)
    _during(monkeypatch, "vbkb.tasks.case_read.list_files", lambda: world.request("1001", "hub"))

    first, _ = world.launch(rounds=2).rounds

    assert first.iteration.outcome is run.Outcome.INTERRUPTED
    assert first.iteration.was_read == () and first.pause is False
    assert _names_read(world) == ["1001_Halle", "1003_Turm", "1002_Lager"]


def test_request_that_stays_does_not_end_the_next_run(world, monkeypatch):
    """A dossier request waits for the AI and stays; it ends one run, not every later one."""
    for name in ("1001_Halle", "1002_Lager", "1003_Turm", "1004_Tor"):
        world.case(name)
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: world.request("1001", "hub"))

    result = world.launch(rounds=2)

    assert [r.iteration.outcome for r in result.rounds] == [
        run.Outcome.INTERRUPTED,
        run.Outcome.FINISHED,
    ]
    assert len(result.rounds[1].iteration.was_read) == 2
    assert world.located(domain.RequestType.HUB) == ["1001.json"]


def test_request_during_the_serving_ends_the_run_after_it(world, monkeypatch):
    """What arrives while another request is served was not there before: it is next."""
    for name in ("1001_Halle", "1002_Lager", "1003_Turm"):
        world.case(name)
    world.request("1001")
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: world.request("1002"))

    result = world.launch(rounds=2)

    assert result.rounds[0].iteration.outcome is run.Outcome.INTERRUPTED
    assert _names_read(world) == ["1001_Halle", "1002_Lager", "1003_Turm"]


def test_same_request_asked_again_ends_the_run(world, monkeypatch):
    """The same file with a new time is a new request."""
    for name in ("1001_Halle", "1002_Lager", "1003_Turm"):
        world.case(name)
    world.request("1001", "hub")
    file = locations.compose(world.round).inbox / inbox.DOSSIER_FOLDER / "1001.json"
    test_locations.time_set(file, TUESDAY_10)
    _during(
        monkeypatch,
        "vbkb.tasks.case_read.read",
        lambda: None,  # the request itself
        lambda: test_locations.time_set(file, TUESDAY_10 + timedelta(minutes=1)),
    )

    result = world.launch(rounds=2)

    assert [r.iteration.outcome for r in result.rounds] == [
        run.Outcome.INTERRUPTED,
        run.Outcome.FINISHED,
    ]


def test_interrupted_sweep_is_due_again_in_the_window(world, monkeypatch):
    """An interrupted sweep does not count as complete: the next round goes on with a sweep."""
    for name in ("1001_Halle", "1002_Lager", "1003_Turm"):
        world.case(name)
    world.fake_clock.places(TUESDAY_23)
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: world.request("1001"))

    world.launch(rounds=3)

    assert world.runs() == ["sweep", "deep_scan", "sweep", "poll"]


def test_unreadable_inbox_does_not_stop_the_run(world, monkeypatch, caplog):
    """One warning per round, the reading goes through."""
    world.case("1001_Halle")
    world.case("1002_Lager")
    places.feed(
        monkeypatch, "vbkb.storage.inbox.pending", error=OSError("share gone"), permanent=True
    )

    (only,) = world.launch().rounds

    assert only.iteration.outcome is run.Outcome.FINISHED and only.pause is True
    assert len(only.iteration.was_read) == 2
    assert caplog.text.count("share gone") == 1


def test_interrupted_run_leaves_the_round_fault_in_place(world, monkeypatch):
    """Neither failed nor gone through: an open "round" fault stays open until a run ends."""
    world.case("1001_Halle")
    world.case("1002_Lager")
    places.feed(monkeypatch, "vbkb.storage.manifest.stock", error=RuntimeError("broken"))
    world.launch()
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: world.request("1001"))

    world.launch()
    assert TRIGGER.ROUND in world.open()
    world.launch()
    assert TRIGGER.ROUND not in world.open()


# --- A changed config or the next sweep during reading ------------------------------------------


LOCK = {"type": "Projekt", "rel_path": "1002_Lager"}


def _three_cases(world: World) -> None:
    """Read in the order 1003, 1002, 1001."""
    for name in ("1001_Halle", "1002_Lager", "1003_Turm"):
        world.case(name)


def _base_use(world: World) -> Path:
    """The storage settings move from the config into a base beside it; result: the base."""
    values = world.location.config_read()
    base = world.location.config.with_name("base.json")
    base.write_text(json.dumps({"storage": values.pop("storage")}), encoding="utf-8")
    world.location.config_write({"base": base.name, **values})
    return base


def test_lock_set_while_reading_ends_the_run(world, monkeypatch, caplog):
    """The case being read is finished, the locked one is never read; the next round follows
    without a pause."""
    _three_cases(world)
    caplog.set_level(logging.INFO)
    _during(
        monkeypatch,
        "vbkb.tasks.case_read.read",
        lambda: world.location.config_change({"storage": {"blocklist": [LOCK]}}),
    )

    first, second = world.launch(rounds=2).rounds

    assert first.iteration.outcome is run.Outcome.INTERRUPTED and first.pause is False
    assert second.iteration.outcome is run.Outcome.FINISHED
    assert world.fake_clock.pauses == []
    assert _names_read(world) == ["1003_Turm", "1001_Halle"]
    assert caplog.text.count("Reading ends early: sources or blocklist changed.") == 1


def test_exclusion_set_only_in_the_base_ends_the_run(world, monkeypatch):
    _three_cases(world)
    base = _base_use(world)

    def exclude() -> None:
        values = json.loads(base.read_text(encoding="utf-8"))
        values["storage"]["sources"][0]["exclude"] = ["1002_Lager"]
        base.write_text(json.dumps(values), encoding="utf-8")

    _during(monkeypatch, "vbkb.tasks.case_read.read", exclude)

    first, second = world.launch(rounds=2).rounds

    assert first.iteration.outcome is run.Outcome.INTERRUPTED and first.pause is False
    assert second.iteration.outcome is run.Outcome.FINISHED
    assert _names_read(world) == ["1003_Turm", "1001_Halle"]


@pytest.mark.parametrize("with_base", [False, True])
def test_unchanged_config_does_not_end_the_run(world, with_base):
    """Defaults and conversion are the same on both sides, also for fields the file leaves out."""
    _three_cases(world)
    world.location.config_change({"storage": {"blocklist": [{"type": "Projekt", "rel_path": "x"}]}})
    if with_base:
        _base_use(world)

    (only,) = world.launch().rounds

    assert only.iteration.outcome is run.Outcome.FINISHED
    assert len(only.iteration.was_read) == 3


def test_other_changed_settings_do_not_end_the_run(world, monkeypatch):
    """Neither a time nor a location: the locations are those from the start of the service."""
    _three_cases(world)
    change = {"times": {"active_days": 7}, "machine": {"memory": str(world.general)}}
    _during(
        monkeypatch,
        "vbkb.tasks.case_read.read",
        lambda: world.location.config_change(change),
    )

    (only,) = world.launch().rounds

    assert only.iteration.outcome is run.Outcome.FINISHED
    assert len(only.iteration.was_read) == 3


@pytest.mark.parametrize(
    "broken",
    [
        None,
        "{broken",
        {"times": {"tick_s": "often"}},
        {"quota_brake": {"legacy_share_5h": 500}},  # only the add-on knows its limit
    ],
)
def test_unusable_config_does_not_end_the_run(world, monkeypatch, broken):
    """Missing, no JSON or with an invalid value, even if a lock was added with it."""
    _three_cases(world)

    def destroy() -> None:
        if isinstance(broken, dict):
            world.location.config_change({"storage": {"blocklist": [LOCK]}, **broken})
        else:
            world.location.config_raw(broken)

    _during(monkeypatch, "vbkb.tasks.case_read.read", destroy)

    (only,) = world.launch().rounds

    assert only.iteration.outcome is run.Outcome.FINISHED
    assert len(only.iteration.was_read) == 3


def test_poll_ends_in_the_evening_for_the_sweep(world, monkeypatch, caplog):
    _three_cases(world)
    caplog.set_level(logging.INFO)
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: world.fake_clock.places(TUESDAY_23))

    first, second = world.launch(rounds=2).rounds

    assert first.iteration.outcome is run.Outcome.INTERRUPTED and first.pause is False
    assert second.iteration.outcome is run.Outcome.FINISHED
    assert world.fake_clock.pauses == []
    assert world.runs() == ["poll", "sweep"]
    assert _names_read(world) == ["1003_Turm", "1002_Lager", "1001_Halle"]
    assert caplog.text.count("Reading ends early: the next sweep is due.") == 1


def test_poll_after_the_sweep_of_the_night_reads_until_the_next_evening(world, monkeypatch):
    """For the poll the last complete sweep counts."""
    world.fake_clock.places(TUESDAY_23)
    world.launch()
    _three_cases(world)
    _during(
        monkeypatch,
        "vbkb.tasks.case_read.read",
        lambda: world.fake_clock.places(TUESDAY_23 + timedelta(hours=1)),
        lambda: world.fake_clock.places(TUESDAY_23 + timedelta(days=1)),
    )

    first, second = world.launch(rounds=2).rounds

    assert first.iteration.outcome is run.Outcome.INTERRUPTED
    assert len(first.iteration.was_read) == 2
    assert second.iteration.outcome is run.Outcome.FINISHED
    assert world.runs() == ["sweep", "poll", "sweep"]


def test_sweep_over_two_evenings_cleans_up_twice(world, monkeypatch):
    _three_cases(world)
    world.fake_clock.places(TUESDAY_23)
    clean_up = places.with_write(monkeypatch, "vbkb.tasks.clean_up.in_sweep")
    _during(
        monkeypatch,
        "vbkb.tasks.case_read.read",
        lambda: world.fake_clock.places(TUESDAY_23 + timedelta(days=1)),
    )

    first, second = world.launch(rounds=2).rounds

    assert first.iteration.outcome is run.Outcome.INTERRUPTED and first.pause is False
    assert second.iteration.outcome is run.Outcome.FINISHED
    assert world.runs() == ["sweep", "sweep"]
    assert len(clean_up.calls) == 2


def test_sweep_does_not_end_itself_right_after_its_start(world):
    """Its own start counts, not the last complete sweep: here there has never been one."""
    _three_cases(world)
    world.fake_clock.places(TUESDAY_23)

    (only,) = world.launch().rounds

    assert only.iteration.outcome is run.Outcome.FINISHED
    assert world.runs() == ["sweep"] and len(only.iteration.was_read) == 3


# --- Requests -----------------------------------------------------------------------------------


def test_dossier_request_in_the_service(world, monkeypatch):
    """The same dossier request, two rounds → read once, reported "wartet"
    once, the request stays in place and does not hold up the round."""
    world.case("1001_Halle")
    world.request("1001", "hub")
    notify = places.with_write(monkeypatch, "vbkb.tasks.feedback.notify")

    world.launch(rounds=2)

    wait = [a for a in notify.calls if a.args[2] is feedback.State.WAIT]
    assert len(wait) == 1
    assert len(world.reading()) == 1
    assert world.located(domain.RequestType.HUB) == ["1001.json"]
    assert world.runs() == ["case", "poll", "poll"]


def test_ambiguous_dossier_request_is_receipted_by_the_service(world, monkeypatch):
    """An ambiguous dossier request (three folders) is receipted by the
    service once with "mehrdeutig" and all three names, not every round."""
    for rel_path in ("1370 A Halle", "1370 B Halle", "1370 C Halle"):
        world.case(rel_path)
    world.request("1370", "hub")
    notify = places.with_write(monkeypatch, "vbkb.tasks.feedback.notify")

    world.launch(rounds=2)

    several = [a for a in notify.calls if a.args[2] is feedback.State.SEVERAL]
    assert len(several) == 1
    assert set(several[0].kwargs["folder"]) == {"1370 A Halle", "1370 B Halle", "1370 C Halle"}
    assert world.located(domain.RequestType.HUB) == []


def test_error_in_the_requests_costs_only_that_step(world, monkeypatch, caplog):
    """An error when serving the requests of one kind costs only that step (line in the
    log); the other kind and the poll still come, no "round" fault."""
    world.case("1001_Halle")
    world.request("1001", "hub")
    places.feed(
        monkeypatch,
        "vbkb.flows.requests.serve",
        error=RuntimeError("Briefkasten kaputt"),
    )

    result = world.launch()

    assert world.runs() == ["case", "poll"]
    assert TRIGGER.ROUND not in world.open()
    assert result.rounds[0].failed is None
    assert "Briefkasten kaputt" in caplog.text


# --- Contradictions of the workstations -------------------------------------------------------


def _findings_place(
    world: World, dossier: Path, *, entry_id: str = "a3f9c1", subject: str = "Doors"
) -> Path:
    dossier_id = dossier_key.read(dossier).dossier_id
    folder = locations.compose(world.round).inbox / inbox.FINDINGS_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    place = {"rel_path": "Brief.txt", "value": "3 or 4"}
    entry = {"id": entry_id, "kind": "unclear", "subject": subject, "places": [place], "what": ""}
    content = {"dossier_id": dossier_id, "computer": "PC-01", "findings": [entry]}
    file = folder / f"{dossier_id}_{entry_id}.json"
    file.write_text(json.dumps(content), encoding="utf-8")
    return file


def _finding_ids(dossier: Path) -> list[str]:
    name = dossier_parts.FINDINGS
    content = dossier_parts.read(dossier, [name]).parts[name] or {"findings": []}
    return [entry["id"] for entry in content["findings"]]


def test_findings_are_entered_in_the_round(world):
    world.case("1001_Halle")
    world.launch()
    file = _findings_place(world, world.dossier("1001_Halle"))

    (only,) = world.launch().rounds

    assert _finding_ids(world.dossier("1001_Halle")) == ["a3f9c1"]
    assert not file.exists() and only.failed is None and only.pause is True


def _dossier_and_unread(world: World) -> Path:
    """The dossier of a case already read; three more cases wait to be read."""
    world.case("1001_Halle")
    world.launch()
    for name in ("1002_Lager", "1003_Turm", "1004_Tor"):
        world.case(name)
    return world.dossier("1001_Halle")


@pytest.mark.parametrize("place", ["read", "list_files"])
def test_findings_that_arrive_while_reading_are_entered_in_between(world, monkeypatch, place):
    """A first pass that takes days does not hold them up, and they do not end it, not even while
    it is listing."""
    dossier = _dossier_and_unread(world)
    _during(monkeypatch, f"vbkb.tasks.case_read.{place}", lambda: _findings_place(world, dossier))

    (only,) = world.launch().rounds

    assert only.iteration.outcome is run.Outcome.FINISHED
    assert len(only.iteration.was_read) == 3
    assert _finding_ids(dossier) == ["a3f9c1"]


def test_findings_together_with_a_request_end_the_run(world, monkeypatch, caplog):
    dossier = _dossier_and_unread(world)
    caplog.set_level(logging.INFO)

    def both() -> None:
        _findings_place(world, dossier)
        world.request("1002")

    _during(monkeypatch, "vbkb.tasks.case_read.read", both)

    first, second = world.launch(rounds=2).rounds

    assert first.iteration.outcome is run.Outcome.INTERRUPTED and first.pause is False
    assert second.iteration.outcome is run.Outcome.FINISHED
    assert _finding_ids(dossier) == ["a3f9c1"]
    assert caplog.text.count("Reading ends early: a new request waits.") == 1


def test_findings_that_stay_are_not_tried_before_every_case(world, monkeypatch):
    """The dossier is locked: one attempt, the reading goes on, the file waits for the next
    round."""
    dossier = _dossier_and_unread(world)
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: _findings_place(world, dossier))
    enter = places.feed(
        monkeypatch, "vbkb.tasks.findings_intake._enter", error=OSError("locked"), permanent=True
    )

    (only,) = world.launch().rounds

    assert only.iteration.outcome is run.Outcome.FINISHED
    assert len(only.iteration.was_read) == 3
    assert len(enter.calls) == 1
    assert len(inbox.findings(locations.compose(world.round).inbox)) == 1


def test_findings_that_arrive_during_the_entering_are_not_lost(world, monkeypatch):
    dossier = _dossier_and_unread(world)
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: _findings_place(world, dossier))
    _during(
        monkeypatch,
        "vbkb.tasks.findings_intake._enter",
        lambda: _findings_place(world, dossier, entry_id="b4e8d2", subject="Windows"),
    )

    (only,) = world.launch().rounds

    assert only.iteration.outcome is run.Outcome.FINISHED
    assert sorted(_finding_ids(dossier)) == ["a3f9c1", "b4e8d2"]


def test_error_in_the_findings_costs_only_that_step(world, monkeypatch, caplog):
    world.case("1001_Halle")
    places.feed(monkeypatch, "vbkb.tasks.findings_intake.run", error=RuntimeError("inbox broken"))
    (only,) = world.launch().rounds
    assert only.failed is None and len(only.iteration.was_read) == 1
    assert "inbox broken" in caplog.text


# --- Round failed -------------------------------------------------------------------------------


def test_an_error_in_a_round_does_not_end_the_service(world, monkeypatch):
    """If the poll raises a program error, the service does not end; the fault
    "Runde des Dauerbetriebs gescheitert" is open, without mail, and over with the first round
    that runs through; the next round comes after a tick."""
    world.case("1001_Halle")
    places.feed(monkeypatch, "vbkb.storage.manifest.stock", error=RuntimeError("broken"))
    open_to_first: list = []
    sleep = clock.sleep

    def pause(seconds: float) -> None:
        open_to_first.append(dict(world.open()))
        sleep(seconds)

    monkeypatch.setattr(clock, "sleep", pause)

    result = world.launch(rounds=2)

    assert result.outcome is service.Outcome.FINISH
    first, secondary = result.rounds
    assert first.failed == "RuntimeError: broken"
    assert secondary.failed is None
    assert open_to_first[0][TRIGGER.ROUND].text == "RuntimeError: broken"
    assert world.fault_steps(TRIGGER.ROUND) == [
        domain.Event.FAULT_DETECT,
        domain.Event.FAULT_PAST,
    ]
    assert world.fake_clock.pauses == [DAEMON_S] * STEPS
    assert len(world.reading()) == 1


def test_program_error_outside_reading_is_round_failed(world, monkeypatch):
    """A program error in the round (here in the suspicion check) opens the fault "round";
    the heartbeat still comes, the next round runs."""
    world.case("1001_Halle")
    order: list[str] = []
    places.feed(
        monkeypatch,
        "vbkb.tasks.faults.suspicion_check",
        error=ValueError("schief"),
        action=lambda: order.append("suspicion"),
    )
    places.feed(
        monkeypatch,
        "vbkb.tasks.heartbeat.state_write",
        error=None,
        action=lambda: order.append("heartbeat"),
        permanent=True,
    )

    result = world.launch(rounds=2)

    assert [r.failed for r in result.rounds] == ["ValueError: schief", None]
    first_round = order[: order.index("suspicion") + 2]
    assert first_round[-2:] == ["suspicion", "heartbeat"]
    assert world.fault_steps(TRIGGER.ROUND)[-1] is domain.Event.FAULT_PAST


def test_busy_reading_leaves_the_round_fault_in_place(world, monkeypatch):
    """A manual run holds the read lock: the poll is skipped; that is neither failing nor
    running through — an open "round" fault stays open."""
    world.case("1001_Halle")
    places.feed(monkeypatch, "vbkb.storage.manifest.stock", error=RuntimeError("broken"))
    world.launch()
    held = locks.take(run.lock_file(world.location.work_dir))
    try:
        world.launch()
    finally:
        locks.release(held)

    assert TRIGGER.ROUND in world.open()


# --- Suspicion, heartbeat, tick -----------------------------------------------------------------


def test_suspicion_is_checked_after_reading(world, monkeypatch):
    """After reading, the round checks the suspicion of encryption with the values of the
    config; not after a failed start check."""
    world.case("1001_Halle")
    world.location.config_change({"suspicion": {"last": 50, "share_percent": 3.5}})
    suspicion = places.with_write(monkeypatch, "vbkb.tasks.faults.suspicion_check")

    world.launch()
    shutil.rmtree(world.location.volume("Angebot"))
    world.launch()

    assert len(suspicion.calls) == 1
    assert suspicion.calls[0].kwargs["last"] == 50
    assert suspicion.calls[0].kwargs["share_percent"] == 3.5
    assert suspicion.calls[0].kwargs["process"] is domain.Process.SERVICE


def test_heartbeat_at_the_end_of_every_round(world, monkeypatch):
    """The heartbeat at the end of every round, also after a failed
    start check (as long as the memory is there)."""
    world.case("1001_Halle")
    shutil.rmtree(world.location.volume("Angebot"))
    state = places.with_write(monkeypatch, "vbkb.tasks.heartbeat.state_write")

    world.launch(rounds=3)

    assert len(state.calls) == 3


def test_one_tick_for_all_rounds(world, monkeypatch):
    """Two rounds shortly after each other start the
    service once, not per round."""
    world.case("1001_Halle")
    run_round = service.run_round
    monkeypatch.setattr(
        service,
        "run_round",
        lambda *arguments: dataclasses.replace(run_round(*arguments), pause=False),
    )
    started: list[int] = []
    monkeypatch.setattr(processes, "detached", lambda command, **more: started.append(1) or 1)
    daemon = domain.Daemon(name="example", addon="example", module="tests.addon_example.daemon")

    world.launch(rounds=2, daemons=[daemon])

    assert world.fake_clock.pauses == []
    assert started == [1]


def test_tick_of_the_notices_runs_immediately_and_stops(world, monkeypatch):
    """With the feature `notices` the tick of the notices runs right at the start and
    ends with the service; "meldungen" is in the heartbeat. Without the feature no tick."""
    world.case("1001_Halle")
    ticks = places.with_write(monkeypatch, "vbkb.tasks.feedback.tick")

    world.launch()
    assert ticks.calls == []

    world.location.config_change({"features": {"notices": {"enabled": True}}})
    world.launch()

    assert len(ticks.calls) >= 1
    assert ticks.calls[0].args[0] is not None
    assert not any(f.name == service.NOTIFY_TICK for f in threading.enumerate())
    inbox_location = locations.compose(world.round).inbox
    content = json.loads((inbox_location / pulse.FILE).read_text(encoding="utf-8"))
    assert content["notices"]["enabled"] is True


# --- AI: connector, heartbeat, page "KI-Kontingent", notice board -----------------------------

AI_PAGE = web_output.AI_PAGE


def _ai_load(connector: domain.AiConnector | None = connector_example.CONNECTOR):
    return lambda name: connector


def _calculator(
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    calculator: domain.QuotaCalculator = quota_example.CALCULATOR,
) -> None:
    """Chooses the test quota calculator via `ai.quota` and mounts it for this test only: release
    and display of the composed connector come from it."""
    world.location.config_change({"ai": {"quota": quota_example.NAME}})
    monkeypatch.setitem(sys.modules, quota_example.MODULE, quota_example.as_module(calculator))


def _pulse(world: World) -> dict:
    inbox_location = locations.compose(world.round).inbox
    return json.loads((inbox_location / pulse.FILE).read_text(encoding="utf-8"))


def _web(world: World) -> Path:
    return world.location.memory / world.round.value("dossier.web_folder")


def test_round_with_connector_ai_condition_page_and_card(world):
    """Across the whole path: the service loads the connector from `ai.connector`; after a
    round with work (the run writes the overview) `ai_condition` is in `_pulse.json`, the
    page "KI-Kontingent" and its card on the start page."""
    world.case("1001_Halle")

    world.launch(load=_ai_load())

    assert len(world.reading()) == 1
    condition = _pulse(world)["ai_condition"]
    assert condition["condition"] == "running_not"
    assert condition["connector"]["name"] == connector_example.NAME
    web = _web(world)
    assert "KI-Anschluss: example" in (web / AI_PAGE).read_text(encoding="utf-8")
    assert f'href="{AI_PAGE}"' in (web / "index.html").read_text(encoding="utf-8")


def test_service_without_connector_ai_switched_off(world):
    """If no connector loads, heartbeat and page say "KI abgeschaltet"."""
    world.case("1001_Halle")

    world.launch(load=_ai_load(None))

    assert _pulse(world)["ai_condition"]["condition"] == "disabled"
    page = (_web(world) / AI_PAGE).read_text(encoding="utf-8")
    assert "KI abgeschaltet: kein KI-Anschluss eingestellt" in page


def test_service_without_loading_no_ai_part(world):
    """Off means off: without the path to the connector (AI round off) neither `ai_condition`
    nor page."""
    world.case("1001_Halle")

    world.launch()

    assert "ai_condition" not in _pulse(world)
    assert not (_web(world) / AI_PAGE).exists()


def test_volume_gone_ai_page_is_written(world, monkeypatch):
    """If a volume is missing, nothing is read, but
    the page "KI-Kontingent" is written and `ai_condition` is in the heartbeat."""
    world.case("1001_Halle")
    shutil.rmtree(world.location.volume("Angebot"))
    trap = places.trap(monkeypatch, "vbkb.flows.run.traverse")

    world.launch(load=_ai_load())

    assert trap.calls == []
    assert (_web(world) / AI_PAGE).exists()
    assert "ai_condition" in _pulse(world)


def test_quota_waits_in_the_window_ai_round_and_tick_of_the_notices(world, monkeypatch):
    """Across the whole path: the service reads in the dossier request
    ("wartet"); the AI round gets a no from the (composed) connector — from its quota calculator —
    until 12:00 and reports "wartet auf
    KI-Kontingent bis 12:00"; the next tick of the service renews only the expiry time, and
    `ai_condition` names the waiting request."""
    world.location.config_change({"features": {"notices": {"enabled": True}}})
    world.case("1001_Halle")
    world.request("1001", "hub", identifier="PC-01_nutzer")
    until = TUESDAY_10.replace(hour=12)
    _calculator(
        world,
        monkeypatch,
        quota_example.calculator(no=True, until=until, reason="Fenster voll", recorded=[]),
    )
    world.launch(load=_ai_load())
    assert "wird aufbereitet · wartet" in _notice(world, "1001")["titel"]

    ai = ai_round.launch(world.location.config, load=_ai_load(), once=True)

    [round_] = ai.rounds
    assert round_.end is ai_round.End.WAIT and round_.until == until
    beforehand = _notice(world, "1001")
    assert beforehand["titel"] == "Akte 1001 · wartet auf KI-Kontingent bis 12:00"
    assert world.located(domain.RequestType.HUB) == ["1001.json"]

    world.fake_clock.before_places(timedelta(minutes=5))
    world.launch(load=_ai_load())

    afterwards = _notice(world, "1001")
    assert afterwards["titel"] == beforehand["titel"] and afterwards["text"] == beforehand["text"]
    assert afterwards["gueltig_bis"] > beforehand["gueltig_bis"]
    wait = _pulse(world)["ai_condition"]["wait"]
    assert wait["request"] == {"until": "2030-06-04T12:00:00", "reason": "Fenster voll"}


def _notice(world: World, case: str) -> dict:
    target = feedback.target(world.round)
    [entry] = [
        e
        for e in notice_folder.own(target.folder)
        if e.type is domain.RequestType.HUB and e.case == case
    ]
    return entry.content


# --- Alert per round (start check) ------------------------------------------------------------

HEADER = "[Wissensdatenbank Muster GmbH] Scan-Rechner: "
MONDAY_0100 = datetime(2026, 11, 30, 1, 0)


def _mail_to(world: World, monkeypatch) -> SmtpReplace:
    """Alert on, one recipient, mail account with password in the secrets file; it is sent
    to the SMTP substitute."""
    secret = world.location.root / "geheimnisse.txt"
    secret.write_text("STOERMELDUNG_SMTP_PASS=secret\n", encoding="utf-8")
    world.location.config_change(
        {
            "company": {"name": "Muster GmbH"},
            "machine": {"secrets_file": str(secret)},
            "features": {
                "alert": {
                    "enabled": True,
                    "recipient": ["admin@example.org"],
                    "smtp": {"host": "mail.example.org", "user": "scan@example.org"},
                }
            },
        }
    )
    return SmtpReplace().insert(monkeypatch)


def _rel_path(folder: Path) -> Path:
    rel_path = folder.with_name(folder.name + "-weg")
    folder.rename(rel_path)
    return rel_path


def _round_around(world: World, moment: datetime) -> None:
    world.fake_clock.places(moment)
    world.launch()


def test_file_store_gone_at_night_mail_after_one_hour(world, monkeypatch):
    """Start check: a volume is missing from 01:00, rounds every 5 minutes.
    After 59 minutes no mail, after 60 one with "seit", the error line with path and the
    sentence that it will retry; after another 24 h "Erinnerung: …"; the whole time nothing is
    read. Once the volume is back, "behoben: …" comes, the round reads again; no second
    all-clear."""
    replace = _mail_to(world, monkeypatch)
    world.case("1001_Halle")
    quote = world.location.volume("Angebot")
    rel_path = _rel_path(quote)
    for minute in (*range(0, 60, 5), 59):
        _round_around(world, MONDAY_0100 + timedelta(minutes=minute))
    assert replace.mails == []
    _round_around(world, MONDAY_0100 + timedelta(minutes=60))
    title = "kommt nicht an das Laufwerk Angebot heran"
    assert replace.subjects() == [HEADER + title]
    text = replace.mails[0].text
    assert "seit 30.11.2026 01:00" in text
    assert f"Laufwerk Angebot: nicht erreichbar ({quote})" in text
    assert "alle paar Minuten neu" in text
    _round_around(world, MONDAY_0100 + timedelta(hours=25))
    assert replace.subjects()[1:] == [HEADER + "Erinnerung: " + title]
    assert world.runs() == [] and manifest.stock(world.location.work_dir) == {}
    rel_path.rename(quote)
    _round_around(world, MONDAY_0100 + timedelta(hours=25, minutes=5))
    assert replace.subjects()[2:] == [HEADER + "behoben: " + title]
    assert world.runs() != []
    _round_around(world, MONDAY_0100 + timedelta(hours=25, minutes=10))
    assert len(replace.mails) == 3


def test_second_volume_drops_out_reminder_names_both(world, monkeypatch):
    """Start check: after the first mail a second volume drops out; the reminder names both
    in the subject, both paths in the text and the same "seit"; in the system log the change is
    the second line, "erkannt" only once."""
    replace = _mail_to(world, monkeypatch)
    quote = world.location.volume("Angebot")
    _rel_path(quote)
    _round_around(world, MONDAY_0100)
    _round_around(world, MONDAY_0100 + timedelta(hours=1))
    world.volume_add()
    _rel_path(world.general)
    _round_around(world, MONDAY_0100 + timedelta(hours=2))
    _round_around(world, MONDAY_0100 + timedelta(hours=25))
    assert replace.subjects()[1:] == [
        HEADER + "Erinnerung: kommt nicht an das Laufwerk Angebot und das Laufwerk Allgemein heran"
    ]
    text = replace.mails[1].text
    assert str(quote) in text and str(world.general) in text
    assert "seit 30.11.2026 01:00" in text
    assert world.fault_steps(TRIGGER.PRECHECK) == [
        domain.Event.FAULT_DETECT,
        domain.Event.FAULT_CHANGE,
    ]


def test_alert_per_round_also_without_memory(world, monkeypatch):
    """The service calls the alert in every round, even if
    the company memory is not reachable — otherwise exactly this fault would stay silent."""
    replace = _mail_to(world, monkeypatch)
    world.location.memory.rmdir()
    world.launch()
    assert replace.mails == []
    world.fake_clock.before_places(timedelta(minutes=60))
    world.launch()
    assert replace.subjects() == [HEADER + "kommt nicht an das Gedächtnis heran"]


def test_ai_fault_is_mailed_in_the_service(world, monkeypatch):
    replace = _mail_to(world, monkeypatch)
    _calculator(world, monkeypatch)
    faults.ai_notify(world.book(), process=domain.Process.AI, trigger=TRIGGER.LOGOUT, text="reject")
    world.launch(load=_ai_load())
    assert replace.subjects() == [HEADER + "KI abgemeldet"]
    # the mail carries the display of the composed connector, which its calculator supplies
    assert quota_example.DISPLAY in replace.mails[0].text


def test_connector_fault_in_the_service_also_without_mail(world):
    """The check of the connector runs per round, even if the alert is off."""
    world.launch(load=_ai_load(connector_example.connector(notice=domain.Severity.FAULT)))
    assert TRIGGER.CONNECTOR in world.open()
    world.fake_clock.before_places(timedelta(minutes=5))
    world.launch(load=_ai_load())
    assert TRIGGER.CONNECTOR not in world.open()


def test_error_in_the_alert_costs_only_it(world, monkeypatch, caplog):
    """An error in the alert does not end the round; reading still happens."""
    world.case("1001_Halle")
    places.feed(
        monkeypatch, "vbkb.tasks.alert.run_round", error=RuntimeError("broken"), permanent=True
    )
    result = world.launch()
    assert result.rounds[0].failed is None
    assert world.runs() == ["poll"]
    assert "Alert skipped" in caplog.text


# --- Awake: per round and per step of the pause -------------------------------------------------

ALL_DAYS = list(range(7))
ADDON_TYPE = domain.AddonType(name="example_message", addon="example", fields=("sender",))


class Holds:
    """Replacement for `processes.awake_held`: records the outermost take and release; the depth
    at every start of a round and at every sleep of the pause."""

    def __init__(self) -> None:
        self.depth = 0
        self.events: list[str] = []
        self.at_round: list[int] = []
        self.at_sleep: list[int] = []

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
def holds(world, monkeypatch) -> Holds:
    recorded = Holds()
    monkeypatch.setattr(processes, "awake_held", recorded.held)
    # as on Windows; the test for Linux sets it to no
    monkeypatch.setattr(processes, "held_in_continuous_operation", lambda: True)
    run_round = service.run_round

    def round_(*arguments):
        recorded.at_round.append(recorded.depth)
        return run_round(*arguments)

    monkeypatch.setattr(service, "run_round", round_)
    return recorded


def _sleep_hook(world: World, monkeypatch, holds: Holds, hook=None) -> None:
    """Records the depth at every sleep; `hook(number)` runs before the sleep with its number."""
    sleep = clock.sleep

    def pause(seconds: float) -> None:
        holds.at_sleep.append(holds.depth)
        if hook is not None:
            hook(len(holds.at_sleep))
        sleep(seconds)

    monkeypatch.setattr(clock, "sleep", pause)


def _energy_saving(world: World, on: bool = True, **times) -> None:
    world.location.config_change({"times": {"rest_days": ALL_DAYS if on else [5, 6], **times}})


def _addon_attempt_ended_five_minutes_ago(world: World, monkeypatch) -> None:
    book = ledger.open_ledger(world.location.log_folder, addons=[ADDON_TYPE])
    attempt = ledger.attempt_begin(
        book,
        kind=ADDON_TYPE.name,
        dossier_id=None,
        run="example-1",
        unit=domain.AttemptAddon(values=(("sender", "a"),)),
    )
    ledger.attempt_finish(book, attempt.id, domain.Result.OK)
    world.fake_clock.before_places(timedelta(minutes=5))
    afterglow = service._Afterglow
    monkeypatch.setattr(service, "_Afterglow", lambda kinds: afterglow([*kinds, ADDON_TYPE]))


def test_continuous_operation_holds_once_without_gap(world, holds, monkeypatch):
    """Continuous operation: over the rounds and every step of the pauses the hold is taken once
    and released only at the end; the pause runs in steps of `times.daemon_s`."""
    world.case("1001_Halle")
    _sleep_hook(world, monkeypatch, holds)

    world.launch(rounds=3)

    assert holds.events == ["take", "release"]
    assert holds.at_round == [1, 1, 1]
    assert holds.at_sleep == [1] * (2 * STEPS)
    assert world.fake_clock.pauses == [DAEMON_S] * (2 * STEPS)
    assert holds.depth == 0


def test_continuous_operation_on_linux_does_not_hold_the_pause(world, holds, monkeypatch):
    """Continuous operation where the machine is held only for the work: the first round is held,
    pause and next round are not."""
    monkeypatch.setattr(processes, "held_in_continuous_operation", lambda: False)
    _sleep_hook(world, monkeypatch, holds)

    world.launch(rounds=2)

    assert holds.at_round == [1, 0]
    assert holds.at_sleep == [0] * STEPS
    assert holds.depth == 0


def test_afterglow_in_continuous_operation_on_linux(world, holds, monkeypatch):
    """Continuous operation where the machine is held only for the work: the afterglow after an
    addon attempt holds here too."""
    monkeypatch.setattr(processes, "held_in_continuous_operation", lambda: False)
    world.location.config_change({"times": {"tick_s": 20 * 60}})
    _addon_attempt_ended_five_minutes_ago(world, monkeypatch)
    _sleep_hook(world, monkeypatch, holds)

    world.launch(rounds=2)

    assert holds.at_sleep == [1] * 10 + [0] * 10
    assert holds.at_round == [1, 0]


def test_energy_saving_holds_only_the_first_round(world, holds, monkeypatch):
    """Energy saving mode without afterglow: the first round after the start is held, the pause
    and the next round are not."""
    _energy_saving(world)
    _sleep_hook(world, monkeypatch, holds)

    world.launch(rounds=2)

    assert holds.at_round == [1, 0]
    assert holds.at_sleep == [0] * STEPS
    assert holds.depth == 0


def test_afterglow_after_an_addon_attempt(world, holds, monkeypatch):
    """Energy saving mode with an addon attempt that ended five minutes ago: the pause is held
    until `times.afterglow_min` (15) after its end, then released; the next round is not held."""
    _energy_saving(world, tick_s=20 * 60)
    _addon_attempt_ended_five_minutes_ago(world, monkeypatch)
    _sleep_hook(world, monkeypatch, holds)

    world.launch(rounds=2)

    # steps at 5, 6, …, 24 minutes after the end: held while less than 15 minutes
    assert holds.at_sleep == [1] * 10 + [0] * 10
    assert holds.at_round == [1, 0]
    assert holds.events[:2] == ["take", "release"]


def test_afterglow_reads_only_new_and_still_open_attempts(world):
    """The afterglow keeps the latest end; an attempt still open is read again until it ends;
    a later attempt of the core does not count."""
    book = ledger.open_ledger(world.location.log_folder, addons=[ADDON_TYPE])
    unit = domain.AttemptAddon(values=(("sender", "a"),))
    first = ledger.attempt_begin(book, kind=ADDON_TYPE.name, dossier_id=None, run="r", unit=unit)
    still = ledger.attempt_begin(book, kind=ADDON_TYPE.name, dossier_id=None, run="r", unit=unit)
    ledger.attempt_finish(book, first.id, domain.Result.OK)
    glow = service._Afterglow([ADDON_TYPE])

    assert glow.end(world.round) == TUESDAY_10
    assert glow.to == first.id
    world.fake_clock.before_places(timedelta(minutes=3))
    ledger.attempt_finish(book, still.id, domain.Result.OK)
    assert glow.end(world.round) == TUESDAY_10 + timedelta(minutes=3)
    assert glow.to == still.id

    world.fake_clock.before_places(timedelta(minutes=2))
    case = domain.AttemptCase(folder_name="1001_Halle", state="3" * 64)
    core = ledger.attempt_begin(book, kind="case", dossier_id="0f9e8d7c6b5a", run="r", unit=case)
    ledger.attempt_finish(book, core.id, domain.Result.OK)
    assert glow.end(world.round) == TUESDAY_10 + timedelta(minutes=3)


def test_afterglow_passes_an_attempt_open_longer_than_a_daemon_may_be_stuck(world):
    """An addon attempt never ended (crash), begun longer ago than `times.daemon_stuck_min` (60):
    it counts as done, `to` moves on past it; one open for less is still read again."""
    book = ledger.open_ledger(world.location.log_folder, addons=[ADDON_TYPE])
    unit = domain.AttemptAddon(values=(("sender", "a"),))
    crashed = ledger.attempt_begin(book, kind=ADDON_TYPE.name, dossier_id=None, run="r", unit=unit)
    world.fake_clock.before_places(timedelta(minutes=30))
    later = ledger.attempt_begin(book, kind=ADDON_TYPE.name, dossier_id=None, run="r", unit=unit)
    ledger.attempt_finish(book, later.id, domain.Result.OK)
    glow = service._Afterglow([ADDON_TYPE])

    assert glow.end(world.round) == TUESDAY_10 + timedelta(minutes=30)
    assert glow.to == crashed.id - 1
    world.fake_clock.before_places(timedelta(minutes=31))
    glow.end(world.round)
    assert glow.to == later.id


def test_afterglow_with_unreadable_ledger_warns_once(world, monkeypatch, caplog):
    """An unreadable ledger means no afterglow and one warning per pause, never an abort."""
    places.feed(
        monkeypatch,
        "vbkb.storage.ledger.attempts",
        error=ledger.NotReadable("broken"),
        permanent=True,
    )
    glow = service._Afterglow([ADDON_TYPE])
    assert glow.end(world.round) is None
    assert glow.end(world.round) is None
    assert caplog.text.count("Afterglow: ledger not readable") == 1


@pytest.mark.parametrize("tick_s", [TICK_S, 3 * 3600])
def test_waking_ends_the_pause_next_round_held(world, holds, monkeypatch, caplog, tick_s):
    """The wall clock jumps an hour within one step (the machine slept), past the end of the
    pause or within it: the pause ends at once, the next round follows and is held as a whole."""
    _energy_saving(world, tick_s=tick_s)

    def asleep(number: int) -> None:
        if number == 2:
            world.fake_clock.before_places(timedelta(hours=1))

    _sleep_hook(world, monkeypatch, holds, asleep)

    with caplog.at_level(logging.INFO, logger="vbkb"):
        world.launch(rounds=2)

    assert world.fake_clock.pauses == [DAEMON_S, DAEMON_S]
    assert holds.at_round == [1, 1]
    assert "Machine woke after" in caplog.text


def test_switching_the_mode_works_from_the_next_step(world, holds, monkeypatch):
    """Energy saving mode switched to continuous operation during the pause: held from the next
    step on, without a restart."""
    _energy_saving(world)

    def switch(number: int) -> None:
        if number == 2:
            _energy_saving(world, on=False)

    _sleep_hook(world, monkeypatch, holds, switch)

    world.launch(rounds=2)

    assert holds.at_sleep == [0, 0] + [1] * (STEPS - 2)
    assert holds.at_round == [1, 1]


def test_switching_to_energy_saving_releases_from_the_next_step(world, holds, monkeypatch):
    """Continuous operation switched to energy saving mode during the pause: released from the
    next step on, without a restart; the next round does not start held."""

    def switch(number: int) -> None:
        if number == 2:
            _energy_saving(world)

    _sleep_hook(world, monkeypatch, holds, switch)

    world.launch(rounds=2)

    assert holds.at_sleep == [1, 1] + [0] * (STEPS - 2)
    assert holds.at_round == [1, 0]
    # released in the pause; the sweep of round 2 then holds itself while it works
    assert holds.events == ["take", "release", "take", "release"]


def test_round_without_pause_decides_with_the_config_read_anew(world, holds, monkeypatch):
    """A round without a pause is followed at once by the next; the
    mode switched to continuous operation during the first round counts for the second."""
    _energy_saving(world)
    run_round = service.run_round

    def first_without_pause(*arguments):
        result = run_round(*arguments)
        if len(holds.at_round) == 1:
            _energy_saving(world, on=False)
            return dataclasses.replace(result, pause=False)
        return result

    monkeypatch.setattr(service, "run_round", first_without_pause)

    world.launch(rounds=2)

    assert holds.at_round == [1, 1]


def test_round_without_pause_keeps_the_hold_after_waking(world, holds, monkeypatch):
    """Energy saving mode: the round that follows an interrupted one at once is its continuation
    and held like it; only after a pause the machine may sleep."""
    _energy_saving(world)
    world.case("1001_Halle")
    world.case("1002_Lager")
    _during(monkeypatch, "vbkb.tasks.case_read.read", lambda: world.request("1001"))

    world.launch(rounds=3)

    assert holds.at_round == [1, 1, 0]


def test_wake_time_passed_in_the_pause_ends_it_next_round_held(world, holds, monkeypatch, caplog):
    """Energy saving mode, the machine awake: the planned wake time 12:00 passes in the pause (no
    gap shows it). The pause ends there, the next round follows at once, held as a whole, and
    writes a new heartbeat with the threshold to the wake time after it (14:00)."""
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    world.fake_clock.places(TUESDAY_10 + timedelta(hours=1, minutes=58))
    _energy_saving(world)
    _sleep_hook(world, monkeypatch, holds)

    with caplog.at_level(logging.INFO, logger="vbkb"):
        world.launch(rounds=2)

    assert holds.at_round == [1, 1]
    assert world.fake_clock.pauses == [DAEMON_S, DAEMON_S]
    assert "Planned wake time 2030-06-04T12:00:00 passed" in caplog.text
    assert "Machine woke after" not in caplog.text
    assert _pulse(world)["alarm_min"] == 2 * 60 + 30


def test_wake_time_passed_during_a_round_holds_the_next(world, holds, monkeypatch, caplog):
    """The wake time passes during an unheld round (the machine slept there and was woken): the
    pause ends at its first step, the next round is held."""
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    world.fake_clock.places(TUESDAY_10 + timedelta(hours=1, minutes=50))
    _energy_saving(world)
    run_round = service.run_round

    def over_the_wake_time(*arguments):
        result = run_round(*arguments)
        if len(holds.at_round) == 2:
            world.fake_clock.before_places(timedelta(minutes=20))
        return result

    monkeypatch.setattr(service, "run_round", over_the_wake_time)
    _sleep_hook(world, monkeypatch, holds)

    with caplog.at_level(logging.INFO, logger="vbkb"):
        world.launch(rounds=3)

    assert holds.at_round == [1, 0, 1]
    assert "Planned wake time 2030-06-04T12:00:00 passed" in caplog.text


def _notices_without_thread(world: World, monkeypatch) -> None:
    """Notices on, waking set up; the thread of the notices tick never gets its turn."""
    world.location.config_change({"features": {"notices": {"enabled": True}}})
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    monkeypatch.setattr(service._NotifyTick, "_running", lambda self: None)


def _valid_until(world: World, case: str) -> datetime:
    text = _notice(world, case)["gueltig_bis"]
    return datetime.fromisoformat(text).astimezone().replace(tzinfo=None)


def test_round_after_waking_renews_the_notices(world, holds, monkeypatch):
    """The machine sleeps from 12:03 to 14:00 and may fall asleep again right after the round: the
    round itself renews the waiting entry, still held, so that it is valid beyond 16:00."""
    _notices_without_thread(world, monkeypatch)
    _energy_saving(world)
    world.case("1001_Halle")
    world.request("1001", "hub", identifier="PC-01_nutzer")
    world.fake_clock.places(TUESDAY_10.replace(hour=12, minute=3))
    before_waking: list[datetime] = []

    def asleep(number: int) -> None:
        if number == 1:
            before_waking.append(_valid_until(world, "1001"))
            world.fake_clock.places(TUESDAY_10.replace(hour=14))

    _sleep_hook(world, monkeypatch, holds, asleep)
    tick_, at_tick = feedback.tick, []

    def recorded(*arguments, **more):
        at_tick.append(holds.depth)
        return tick_(*arguments, **more)

    monkeypatch.setattr(feedback, "tick", recorded)

    world.launch(rounds=2)

    assert before_waking == [TUESDAY_10.replace(hour=14, minute=15)]
    assert _valid_until(world, "1001") == TUESDAY_10.replace(hour=16, minute=15)
    assert at_tick == [0, 1, 1]  # at the start of the service, then at the end of each round


def test_notice_from_just_before_the_wake_time_is_renewed_after_it(world, holds, monkeypatch):
    """Written at 11:58 it is valid until 12:15; the wake time 12:00 passes awake, and the round
    that follows extends it beyond the next one (14:00)."""
    _notices_without_thread(world, monkeypatch)
    _energy_saving(world)
    world.case("1001_Halle")
    world.request("1001", "hub", identifier="PC-01_nutzer")
    world.fake_clock.places(TUESDAY_10.replace(hour=11, minute=58))

    world.launch(rounds=2)

    assert world.fake_clock.now() == TUESDAY_10.replace(hour=12)
    assert _valid_until(world, "1001") == TUESDAY_10.replace(hour=14, minute=15)


def test_error_in_the_notices_tick_does_not_cost_the_round(world, monkeypatch, caplog):
    _notices_without_thread(world, monkeypatch)
    world.case("1001_Halle")
    calls = []

    def broken(*arguments, **more):
        calls.append(1)
        raise RuntimeError("broken")

    monkeypatch.setattr(feedback, "tick", broken)

    result = world.launch(rounds=2)

    assert result.outcome is service.Outcome.FINISH
    assert [round_.failed for round_ in result.rounds] == [None, None]
    assert len(calls) == 3  # start and both rounds
    assert caplog.text.count("Notice tick skipped: ") == 3


def test_no_notices_tick_at_the_end_of_the_round_without_the_feature(world, monkeypatch):
    world.case("1001_Halle")
    trap = places.trap(monkeypatch, "vbkb.flows.service._NotifyTick.once")
    world.launch(rounds=2)
    assert trap.calls == []


def test_two_notices_ticks_never_run_at_the_same_time(world, monkeypatch):
    """The thread and the end of the round: an older tick must not overwrite the validity of a
    newer one, so the second waits for the first."""
    world.location.config_change({"features": {"notices": {"enabled": True}}})
    inside, second, overlap = threading.Event(), threading.Event(), []

    def slow(*arguments, **more):
        if inside.is_set():
            second.set()
            return
        inside.set()
        overlap.append(second.wait(0.5))

    monkeypatch.setattr(feedback, "tick", slow)
    notify_tick = service._NotifyTick(settings.start(world.location.config))
    thread = threading.Thread(target=notify_tick.once)
    thread.start()
    assert inside.wait(10)
    notify_tick.once()
    thread.join(10)
    assert overlap == [False] and second.is_set()


def test_no_wake_time_where_waking_is_not_set_up(world, holds, monkeypatch, caplog):
    """Where nothing wakes the machine, no wake time is remembered: it passes unnoticed."""
    monkeypatch.setattr(processes, "wake_set_up", lambda: False)
    world.fake_clock.places(TUESDAY_10 + timedelta(hours=1, minutes=58))
    _energy_saving(world)
    _sleep_hook(world, monkeypatch, holds)

    with caplog.at_level(logging.INFO, logger="vbkb"):
        world.launch(rounds=2)

    assert holds.at_round == [1, 0]
    assert "Planned wake time" not in caplog.text


@pytest.mark.skipif(sys.platform != "win32", reason="SetThreadExecutionState is Windows only")
def test_failed_hold_is_a_warning_the_loop_goes_on(world, monkeypatch, caplog):
    """`SetThreadExecutionState` fails on taking the hold and on releasing it: warnings, the
    service runs on."""

    def refused(flags: int) -> None:
        raise OSError(87, "the parameter is incorrect")

    monkeypatch.setattr(processes, "_awake_warned", False)
    monkeypatch.setattr(processes, "_execution_condition", refused)
    world.case("1001_Halle")

    result = world.launch(rounds=2)

    assert [r.failed for r in result.rounds] == [None, None]
    assert len(world.reading()) == 1
    assert caplog.text.count("The machine is not kept awake") == 1
    assert "The awake hold is not released" in caplog.text
    assert processes.awake_depth() == 0


def test_pause_step_is_at_most_a_minute(world, monkeypatch):
    """`times.daemon_s` = 300: the pause still runs in steps of 60 s (`clock.PAUSE_STEP_MAX_S`),
    so that waking by the wake timer is noticed before Windows sends the machine back to sleep."""
    world.location.config_change({"times": {"daemon_s": 300}})

    world.launch(rounds=2)

    assert clock.PAUSE_STEP_MAX_S == 60
    assert world.fake_clock.pauses == [60] * (TICK_S // 60)


def test_waking_is_measured_against_the_short_step(world, holds, monkeypatch, caplog):
    """`times.daemon_s` = 300, the wall clock jumps three minutes within one step: with the step
    of 60 s that is waking (above `clock.SLEPT_MIN_S`), the pause ends, the next round is held."""
    _energy_saving(world, daemon_s=300)

    def asleep(number: int) -> None:
        if number == 2:
            world.fake_clock.before_places(timedelta(minutes=3))

    _sleep_hook(world, monkeypatch, holds, asleep)

    with caplog.at_level(logging.INFO, logger="vbkb"):
        world.launch(rounds=2)

    assert world.fake_clock.pauses == [60, 60]
    assert holds.at_round == [1, 1]
    assert "Machine woke after" in caplog.text


def test_daemons_start_in_the_pause_per_daemon_s(world, monkeypatch):
    """In the pause the daemons start every `times.daemon_s`, not only once per tick."""
    started: list[int] = []
    monkeypatch.setattr(processes, "detached", lambda command, **more: started.append(1) or 1)
    daemon = domain.Daemon(name="example", addon="example", module="tests.addon_example.daemon")

    world.launch(rounds=2, daemons=[daemon])

    # round 1, the steps at 60, 120, 180 and 240 s, round 2
    assert len(started) == 1 + (STEPS - 1) + 1
