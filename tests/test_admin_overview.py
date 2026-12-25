"""Tests of `cli.admin.overview`: the data of the overview page, every part on its own.

Config, ledger and memory are real ones in the temp folder, the heartbeat is written by
`tasks.heartbeat` like the service does; the clock is set. Connector and calculator are the
neutral test ones, no AI session starts.
"""

import dataclasses
import json
import sqlite3
import threading
import time
import types
from datetime import datetime, timedelta

import pytest

from tests import connector_example, quota_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, processes
from vbkb.cli.admin import overview
from vbkb.config import locations, settings, write
from vbkb.rules import time_rule
from vbkb.storage import ledger
from vbkb.tasks import heartbeat

# A Monday, by day
NOW = datetime(2026, 10, 5, 10, 5, 0)
EVENT = domain.Event
TRIGGER = domain.FaultTrigger
SAVING = {"times": {"rest_days": [0, 1, 2, 3, 4, 5, 6]}}
WITH_AI = {"ai": {"connector": connector_example.NAME, "quota": quota_example.NAME}}
PARTS = {"alive", "faults", "quota", "ai", "next_wake", "changes"}


class World:
    def __init__(self, root, the_clock, config=None):
        self.locations = test_locations.fresh_locations(root, config=config, example=False)
        self.config = self.locations.config
        self.clock = the_clock
        self.round = settings.for_round(settings.start(self.config))
        locations.compose(self.round).inbox.mkdir()
        self.web = self.locations.memory / "Web"
        self.web.mkdir()
        self._book = None

    @property
    def book(self):
        """The ledger, created with the first use."""
        if self._book is None:
            self._book = ledger.open_ledger(self.locations.log_folder)
        return self._book

    def beat(self):
        heartbeat.state_write(self.round, now=clock.now())

    def fault(self, trigger, text):
        ledger.event_enter(
            self.book,
            process=domain.Process.SERVICE,
            event=EVENT.FAULT_DETECT,
            trigger=trigger,
            text=text,
        )

    def read(self):
        result = overview.read(self.config)
        json.dumps(result)  # goes to the browser as it is
        assert set(result) == PARTS
        return result

    def close(self):
        if (self.locations.log_folder / ledger.FILE_NAME).is_file() and self._book is not None:
            ledger.close(self._book)


@pytest.fixture
def build(tmp_path, monkeypatch):
    the_clock = FakeClock(NOW)
    the_clock.insert(monkeypatch, clock)
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    worlds = []

    def create(config=None):
        worlds.append(World(tmp_path / f"world{len(worlds)}", the_clock, config))
        return worlds[-1]

    with connector_example.mounted(), quota_example.mounted():
        yield create
    for world in worlds:
        world.close()


@pytest.fixture
def world(build):
    return build()


def _files(root):
    return {
        str(path.relative_to(root)): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


def _with_levels(levels, refusal=None):
    calculator = dataclasses.replace(quota_example.calculator(), levels=levels, refusal=refusal)
    return quota_example.mounted(quota_example.as_module(calculator))


# --- Every part on its own ----------------------------------------------------------------------


def test_overview_without_ledger_still_shows_the_rest(build):
    world = build(WITH_AI)
    world.beat()  # creates the ledger
    ledger.close(ledger.open_ledger(world.locations.log_folder))
    (world.locations.log_folder / ledger.FILE_NAME).write_bytes(b"no database" * 90)
    write.set_values(world.config, {"times.tick_s": 77}, "test")

    result = world.read()

    for part in ("faults", "ai"):
        assert result[part]["problem"]["code"] == "ledger_unreadable"
        assert "Ledger unreadable" in result[part]["problem"]["detail"]
    for part in PARTS - {"faults", "ai"}:
        assert result[part]["problem"] is None, part
    assert result["alive"]["alive"] is True
    assert result["quota"]["text"] == quota_example.DISPLAY
    assert [change["key"] for change in result["changes"]["entries"]] == ["times.tick_s"]


def test_a_locked_ledger_costs_only_its_parts(world, monkeypatch):
    world.beat()
    ledger.close(ledger.open_ledger(world.locations.log_folder))
    monkeypatch.setattr(ledger, "READ_WAIT_S", 0.3)
    other = sqlite3.connect(world.locations.log_folder / ledger.FILE_NAME, isolation_level=None)
    try:
        other.execute("BEGIN EXCLUSIVE")
        begin = time.perf_counter()
        result = world.read()
        assert time.perf_counter() - begin < 5  # far below the wait of the service
    finally:
        other.close()
    assert "locked" in result["faults"]["problem"]["detail"]
    assert "locked" in result["ai"]["problem"]["detail"]
    assert result["alive"]["problem"] is None


def test_an_empty_ledger_is_not_free_of_faults(world):
    path = world.locations.log_folder / ledger.FILE_NAME
    path.write_bytes(b"")
    assert world.read()["faults"]["problem"]["code"] == "ledger_unreadable"
    assert path.read_bytes() == b""


def test_an_incomplete_ledger_is_named_and_stays_as_it_is(world):
    path = world.locations.log_folder / ledger.FILE_NAME
    ledger.close(ledger.open_ledger(path.parent))
    connection = sqlite3.connect(path)
    connection.execute("DROP TABLE once_more")
    connection.close()
    before = path.read_bytes()
    problem = world.read()["faults"]["problem"]
    assert problem["code"] == "ledger_unreadable"
    assert "once_more" in problem["detail"]
    assert path.read_bytes() == before


@pytest.mark.parametrize("fails", [False, True])
def test_the_ledger_is_closed_afterwards(world, monkeypatch, fails):
    def aborted(*arguments):
        raise KeyboardInterrupt

    ledger.close(ledger.open_ledger(world.locations.log_folder))
    if fails:
        monkeypatch.setattr(overview, "_faults", aborted)
        with pytest.raises(KeyboardInterrupt):
            world.read()
    else:
        world.read()
    path = world.locations.log_folder / ledger.FILE_NAME
    path.rename(path.with_name("elsewhere"))


def test_a_missing_ledger_is_named_and_not_created(world):
    before = _files(world.locations.root)
    result = world.read()
    assert result["faults"]["problem"]["code"] == "ledger_missing"
    assert result["alive"]["problem"]["code"] == "pulse_missing"
    assert _files(world.locations.root) == before


def test_reading_writes_nothing(build):
    world = build(WITH_AI)
    world.fault(TRIGGER.ROUND, "disk full")
    world.beat()
    before = _files(world.locations.root)
    world.read()
    assert _files(world.locations.root) == before


def test_without_memory_the_rest_still_appears(world):
    world.fault(TRIGGER.PRECHECK, "memory gone")
    world.locations.memory.rename(world.locations.root / "elsewhere")
    result = world.read()
    assert result["alive"]["problem"]["code"] == "memory_missing"
    assert result["ai"]["problem"]["code"] == "memory_missing"
    assert [fault["trigger"] for fault in result["faults"]["entries"]] == ["precheck"]
    assert result["next_wake"]["problem"] is None


def test_a_broken_config_still_shows_the_changes(world):
    write.set_values(world.config, {"times.tick_s": 77}, "test")
    world.locations.config_raw("{broken")
    result = world.read()
    for part in PARTS - {"changes"}:
        assert result[part]["problem"]["code"] == "config_unusable", part
        assert "config" in result[part]["problem"]["detail"]
    assert len(result["changes"]["entries"]) == 1


# --- Sign of life -------------------------------------------------------------------------------


def test_sleeping_as_planned_is_not_an_outage(build):
    world = build(SAVING)
    world.beat()
    wake = time_rule.next_wake(NOW, time_rule.wake_from(world.round.value))
    assert wake - NOW > timedelta(minutes=30)

    # Shortly before the planned waking someone looks at the page: the silence was planned.
    world.clock.places(wake - timedelta(minutes=1))
    alive = world.read()["alive"]
    assert alive["alive"] is True
    assert alive["time"] == "2026-10-05T10:05:00"

    world.clock.places(wake + timedelta(hours=2))
    assert world.read()["alive"]["alive"] is False


def test_silence_in_continuous_operation_is_an_outage(world):
    world.beat()
    limit = timedelta(minutes=heartbeat.alarm_min(world.round, NOW))
    world.clock.places(NOW + limit)
    assert world.read()["alive"]["alive"] is True
    world.clock.places(NOW + limit + timedelta(seconds=1))
    assert world.read()["alive"]["alive"] is False


@pytest.mark.parametrize(
    "text",
    [
        "",
        "window.VBKB_STATE = {broken;\n",
        "window.VBKB_STATE = [];\n",
        'window.VBKB_STATE = {"time":"yesterday","alarm_min":6};\n',
        'window.VBKB_STATE = {"time":"2026-10-05T10:05:00"};\n',
        'window.VBKB_STATE = {"time":"2026-10-05T10:05:00","alarm_min":true};\n',
    ],
)
def test_an_unreadable_sign_of_life_is_named(world, text):
    (world.web / "_state.js").write_text(text, encoding="utf-8")
    assert world.read()["alive"]["problem"]["code"] == "pulse_unreadable"


# --- Faults -------------------------------------------------------------------------------------


def test_open_fault_is_named(world):
    world.fault(TRIGGER.ROUND, "disk full")
    entry = world.read()["faults"]["entries"][0]
    assert entry["trigger"] == "round"
    assert entry["since"] == "2026-10-05T10:05:00"
    assert entry["text"] == "disk full"
    assert "disk full" in entry["line"]


def test_the_mail_fault_is_there_and_the_newest_comes_first(world):
    """The heartbeat for the workstations leaves it out; this page is for the administrator."""
    world.fault(TRIGGER.ROUND, "disk full")
    world.clock.places(NOW + timedelta(minutes=1))
    world.fault(TRIGGER.MAIL, "login refused")
    assert [f["trigger"] for f in world.read()["faults"]["entries"]] == ["mail", "round"]


# --- Quota and AI -------------------------------------------------------------------------------


def test_calculator_without_levels_shows_its_text(build):
    quota = build(WITH_AI).read()["quota"]
    assert quota == {
        "problem": None,
        "calculator": quota_example.NAME,
        "levels": [],
        "refusal": None,
        "text": quota_example.DISPLAY,
    }


def test_levels_come_with_the_text(build):
    level = domain.QuotaLevel(label="Week", percent=12.5, legacy_mark=80.0, until=NOW)
    world = build(WITH_AI)
    with _with_levels(lambda settings_: (level,)):
        quota = world.read()["quota"]
    assert quota["levels"] == [
        {"label": "Week", "percent": 12.5, "legacy_mark": 80.0, "until": "2026-10-05T10:05:00"}
    ]
    assert quota["text"] == quota_example.DISPLAY


@pytest.mark.parametrize("sentence", ["", "The provider declines until 11:05"])
def test_the_calculator_says_itself_whether_the_provider_declines(build, sentence):
    """Nothing is guessed from the text; without the field (`None`) nobody knows."""
    world = build(WITH_AI)
    with _with_levels(lambda settings_: (), lambda settings_: sentence):
        assert world.read()["quota"]["refusal"] == sentence
    with _with_levels(lambda settings_: ()):
        assert world.read()["quota"]["refusal"] is None


def test_a_failing_calculator_costs_only_the_quota(build):
    def broken(settings_):
        raise RuntimeError("state file odd")

    world = build(WITH_AI)
    world.fault(TRIGGER.ROUND, "disk full")
    with _with_levels(broken):
        result = world.read()
    assert result["quota"]["problem"] == {"code": "failed", "detail": "state file odd"}
    assert result["faults"]["problem"] is None
    assert result["ai"]["problem"] is None


def test_ai_that_does_not_load_is_named(build):
    world = build(WITH_AI)
    world.fault(TRIGGER.ROUND, "disk full")
    with quota_example.mounted(types.ModuleType("empty")):
        result = world.read()
    assert result["quota"]["problem"]["code"] == "ai_not_loaded"
    assert result["ai"]["problem"]["code"] == "ai_not_loaded"


def test_only_reading_the_config_makes_it_unusable(build):
    def impossible(settings_):
        raise domain.RunImpossible("disk gone")

    world = build(WITH_AI)
    with _with_levels(impossible):
        quota = world.read()["quota"]
    assert quota["problem"] == {"code": "failed", "detail": "disk gone"}


def test_a_refusal_carries_its_time(build):
    world = build(WITH_AI)
    world.fault(TRIGGER.ROUND, "disk full")
    refusing = quota_example.calculator(no=True, until=NOW + timedelta(hours=1))
    with quota_example.mounted(quota_example.as_module(refusing)):
        ai = world.read()["ai"]
    assert ai["maintenance"] == {
        "category": "maintenance",
        "until": "2026-10-05T11:05:00",
        "reason": quota_example.REASON_NO,
    }


def test_ai_switched_off_is_no_problem(build):
    world = build({"ai": {"connector": ""}})
    world.fault(TRIGGER.ROUND, "disk full")
    result = world.read()
    assert result["quota"] == {
        "problem": None,
        "calculator": None,
        "levels": [],
        "refusal": None,
        "text": "",
    }
    assert result["ai"]["problem"] is None
    assert result["ai"]["condition"] == "disabled"


def test_ai_part_has_requests_and_archives(build):
    world = build({"ai": {**WITH_AI["ai"], "legacy_prepare": True}})
    world.fault(TRIGGER.HALTED, "no answer")
    ai = world.read()["ai"]
    assert ai["problem"] is None
    assert ai["condition"] == "halted"
    assert ai["since"] == "2026-10-05T10:05:00"
    assert ai["requests"] == []
    assert (ai["legacy"]["filled"], ai["legacy"]["open"]) == (0, 0)


# --- Next waking and changes --------------------------------------------------------------------


def test_next_wake_in_energy_saving_mode(build):
    world = build(SAVING)
    wake = time_rule.next_wake(NOW, time_rule.wake_from(world.round.value))
    assert world.read()["next_wake"] == {
        "problem": None,
        "time": clock.time_fact(wake),
        "without": None,
    }


def test_no_waking_in_continuous_operation_or_where_nothing_wakes(build, monkeypatch):
    assert build().read()["next_wake"]["without"] == "continuous"
    monkeypatch.setattr(processes, "wake_set_up", lambda: False)
    part = build(SAVING).read()["next_wake"]
    assert (part["time"], part["without"]) == (None, "not_set_up")


def test_at_most_eight_changes(world):
    for number in range(10):
        write.set_values(world.config, {"times.tick_s": 60 + number}, f"reason {number}")
    entries = world.read()["changes"]["entries"]
    assert [entry["reason"] for entry in entries] == [f"reason {n}" for n in range(9, 1, -1)]
    assert entries[0] == {
        "time": "2026-10-05T10:05:00",
        "key": "times.tick_s",
        "value": "69",
        "reason": "reason 9",
    }


def test_only_the_config_is_read_under_the_lock(world, monkeypatch):
    """Whoever saves meanwhile must not wait for the ledger."""
    world.beat()
    ledger.close(world.book)
    lock = threading.Lock()
    seen = []

    def noted(module, name):
        real = getattr(module, name)
        monkeypatch.setattr(
            module, name, lambda *a, **k: (seen.append((name, lock.locked())), real(*a, **k))[1]
        )

    noted(overview.module_directory, "read")
    noted(overview.ledger, "open_read_only")
    noted(overview.write, "changes")
    assert set(overview.read(world.config, lock)) == PARTS
    assert seen == [("read", True), ("open_read_only", False), ("changes", False)]
    assert not lock.locked()
