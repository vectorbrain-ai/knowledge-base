"""Tests of `flows.daemon_run` and the check in the tick: the core reports the failure of an
add-on daemon as a fault, as Apache and systemd do.

With the test add-on `example`: crashed (last run "Start" without "End", lock free), stuck
(lock held longer than `times.daemon_stuck_min`), over as soon as a run closes with "End"; one
fault for all failed daemons; nothing without add-ons; the fault notice mails it like any other
(SMTP stand-in). The process start is replaced; only
`test_daemon_in_a_fresh_process_writes_end` really starts one. The clock is set.
"""

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import addon_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from tests.environment.smtp_replace import SmtpReplace
from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import module_directory, settings
from vbkb.flows import daemon_run, tick
from vbkb.render import wording
from vbkb.rules import fault_state
from vbkb.storage import ledger
from vbkb.tasks import alert

START = datetime(2026, 10, 5, 10, 0, 0)
# A tick lies beyond the grace for a crash (`daemon_run.CRASH_GRACE`).
TICK = timedelta(seconds=360)
TRIGGER = domain.FaultTrigger.DAEMON
EVENT = domain.Event
RECIPIENT = ["admin@example.org"]
PASSWORD = "Kenn-W0rt!"
HEADER = "[Wissensdatenbank Muster GmbH] Scan-Rechner: "


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


class Environment:
    """Locations, round and a tick with the test add-on's daemons; the start is replaced."""

    def __init__(self, root: Path, fake_clock: FakeClock, monkeypatch: pytest.MonkeyPatch) -> None:
        secret = root / "secret" / "geheimnisse.txt"
        secret.parent.mkdir(parents=True)
        secret.write_text(f"STOERMELDUNG_SMTP_PASS={PASSWORD}\n", encoding="utf-8")
        self.locations = test_locations.fresh_locations(
            root / "locations",
            config={
                "company": {"name": "Muster GmbH"},
                "machine": {"secrets_file": str(secret)},
                "features": {
                    "alert": {
                        "enabled": True,
                        "recipient": RECIPIENT,
                        "smtp": {"host": "mail.example.org", "user": "scan@example.org"},
                    }
                },
            },
            example=False,
        )
        self.fake_clock = fake_clock
        self.monkeypatch = monkeypatch
        self.starts: list[dict] = []
        monkeypatch.setattr(processes, "detached", self._launch)

    def _launch(self, command, *, work_dir, environment=None) -> int:
        self.starts.append({"command": list(command), "environment": environment})
        return 4000 + len(self.starts)

    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.locations.config))

    def daemon(self, name: str = "example") -> domain.Daemon:
        return addon_example.daemon(self.locations.work_dir, name=name)

    def log_of_daemon(self, name: str = "example") -> Path:
        return self.locations.log_folder / f"_{name}.log"

    def book(self) -> ledger.Ledger:
        return ledger.open_ledger(self.locations.log_folder)

    def events(self) -> list[domain.SystemEvent]:
        return [e for e in ledger.fault_event(self.book()) if e.trigger is TRIGGER]

    def open(self) -> domain.Fault | None:
        return fault_state.open_fault(ledger.fault_event(self.book()), TRIGGER)

    def tick(self, counter: tick.Tick) -> list[str]:
        """The next due tick: clock one tick ahead, check and start the daemons."""
        self.fake_clock.before_places(TICK)
        return counter.daemons(self.round())

    def run_with_end(self, daemon: domain.Daemon, tasks=lambda: None) -> int:
        """A run of the daemon as the tick starts it: log file and lock from the environment."""
        log_file = self.log_of_daemon(daemon.name)
        with self.monkeypatch.context() as environment:
            environment.setenv(log.LOG_FILE_VARIABLE, str(log_file))
            environment.setenv(daemon_run.LOCK_VARIABLE, str(daemon.lock))
            return daemon_run.execute(tasks)


@pytest.fixture
def environment(tmp_path: Path, fake_clock: FakeClock, monkeypatch: pytest.MonkeyPatch):
    env = Environment(tmp_path, fake_clock, monkeypatch)
    yield env
    ledger.close(ledger.open_ledger(env.locations.log_folder))


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


# --- Core helper for the daemon: hold the lock, write "End" ------------------------------------


def test_run_holds_the_lock_and_writes_end(environment):
    """The core helper holds the daemon's lock while the work runs, and at the end writes "End" in
    its log."""
    daemon = environment.daemon()
    seen = []

    def tasks():
        seen.append(locks.occupied(daemon.lock))

    assert environment.run_with_end(daemon, tasks) == 0
    assert seen == [True]
    assert not locks.occupied(daemon.lock)
    (line,) = _lines(environment.log_of_daemon())
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} INFO [\w.]+: End", line)


def test_end_even_after_an_error_in_the_work(environment):
    """If an error aborts the work, it is in the daemon's log, followed by "End"; the lock is free,
    and the process ends with 1."""
    daemon = environment.daemon()

    def broken():
        raise RuntimeError("Server antwortet nicht")

    assert environment.run_with_end(daemon, broken) == 1
    lines = _lines(environment.log_of_daemon())
    assert " ERROR " in lines[0] and "Server antwortet nicht" in lines[0]
    assert "Work aborted (RuntimeError: " in lines[0] and "abgebrochen" not in lines[0]
    assert lines[-1].endswith(": End")
    assert not locks.occupied(daemon.lock)


def test_lock_held_does_not_run_and_writes_end(environment):
    """If another run already holds the lock, the second does nothing and closes with "End"."""
    daemon = environment.daemon()
    running = []
    with locks.held(daemon.lock):
        assert environment.run_with_end(daemon, lambda: running.append(True)) == 0
    assert running == []
    assert "already running (" in _lines(environment.log_of_daemon())[0]
    assert _lines(environment.log_of_daemon())[-1].endswith(": End")


def test_the_tick_tells_the_daemon_its_lock(environment):
    """The tick passes log file, lock, the location of the config and the valid folders of
    `features.addon_paths` (none here) to the daemon through the environment (also a config at
    a place other than the usual one, `--config`)."""
    daemon = environment.daemon()
    round_ = environment.round()
    assert tick.Tick(daemons=[daemon]).daemons(round_) == ["example"]
    (start,) = environment.starts
    assert start["environment"] == {
        log.LOG_FILE_VARIABLE: str(environment.log_of_daemon()),
        daemon_run.LOCK_VARIABLE: str(daemon.lock),
        daemon_run.CONFIG_VARIABLE: str(round_.start.config),
        module_directory.PATHS_VARIABLE: "",
    }


def test_config_from_the_environment(tmp_path, monkeypatch):
    """The daemon reads the location of the config that the tick gives it; none without it."""
    monkeypatch.delenv(daemon_run.CONFIG_VARIABLE, raising=False)
    assert daemon_run.config() is None
    monkeypatch.setenv(daemon_run.CONFIG_VARIABLE, str(tmp_path / "config.json"))
    assert daemon_run.config() == tmp_path / "config.json"


# --- Crashed, stuck, over ---------------------------------------------------------------------


def test_without_addons_nothing(environment):
    """Without daemons the tick checks and starts nothing; nothing in the system log."""
    counter = tick.Tick()
    assert environment.tick(counter) == []
    assert environment.events() == []
    assert environment.starts == []


def test_first_run_and_run_with_end_no_fault(environment):
    """Never run before or last closed with "End": no fault."""
    daemon = environment.daemon()
    counter = tick.Tick(daemons=[daemon])
    assert environment.tick(counter) == ["example"]
    environment.run_with_end(daemon)
    assert environment.tick(counter) == ["example"]
    assert environment.events() == []


def test_crashed_one_fault_with_addon_name(environment):
    """Start without end, lock free: one fault of the core (process service), its text names add-on
    and daemon; the tick restarts the daemon anyway."""
    counter = tick.Tick(daemons=[environment.daemon()])
    environment.tick(counter)
    assert environment.tick(counter) == ["example"]
    (event,) = environment.events()
    assert event.event is EVENT.FAULT_DETECT
    assert event.process == domain.Process.SERVICE
    crashed = wording.text("daemon.crashed", addon="example", daemon="example")
    assert event.text == crashed
    assert "Paket example" in event.text and "abgestürzt" in event.text
    assert len(environment.starts) == 2


def test_start_younger_than_the_grace_is_no_crash(environment):
    """The tick writes "Start" before the process takes the lock: "Start" without "End" with a free
    lock counts as a crash only once the first "Start" since the last "End" is older than
    `CRASH_GRACE`, also if ticks in between started the daemon again."""
    counter = tick.Tick(daemons=[environment.daemon()])
    environment.tick(counter)
    environment.fake_clock.before_places(daemon_run.CRASH_GRACE)
    assert counter.daemons(environment.round()) == ["example"]
    assert environment.events() == []
    environment.fake_clock.before_places(timedelta(seconds=60))  # the next due tick
    counter.daemons(environment.round())
    assert [e.event for e in environment.events()] == [EVENT.FAULT_DETECT]


def test_a_damaged_mark_line_is_skipped(tmp_path):
    """A line in the form of a mark but with an impossible date is skipped; the other marks still
    count, so the outage check of the daemon goes on."""
    log_file = tmp_path / "_example.log"
    name = daemon_run.__name__
    log_file.write_text(
        f"2026-13-40 10:00:00,000 INFO {name}: Start\n2026-12-20 10:00:00,000 INFO {name}: Start\n",
        encoding="utf-8",
        newline="\n",
    )
    assert daemon_run._marks(log_file) == [("Start", datetime(2026, 12, 20, 10, 0))]


def test_run_in_progress_after_a_young_start_is_no_crash(environment):
    """A second "Start" while the first run already holds the lock (it was slow to take it): no
    crash as long as the first "Start" is younger than the grace."""
    daemon = environment.daemon()
    counter = tick.Tick(daemons=[daemon])
    environment.tick(counter)
    environment.fake_clock.before_places(timedelta(seconds=60))
    counter.daemons(environment.round())
    with locks.held(daemon.lock):
        environment.fake_clock.before_places(timedelta(seconds=60))
        assert counter.daemons(environment.round()) == []
        assert environment.events() == []
        environment.fake_clock.before_places(daemon_run.CRASH_GRACE)
        counter.daemons(environment.round())
    assert [e.event for e in environment.events()] == [EVENT.FAULT_DETECT]


def test_same_failure_writes_nothing_new(environment):
    """If the daemon crashes again, the fault stays as it is: no new entry."""
    counter = tick.Tick(daemons=[environment.daemon()])
    for _ in range(4):
        environment.tick(counter)
    assert [e.event for e in environment.events()] == [EVENT.FAULT_DETECT]


def test_stuck_lock_over_the_limit(environment):
    """If a run holds the lock longer than `times.daemon_stuck_min` (60), the daemon is stuck: fault
    with add-on, daemon and since when; it is not started."""
    daemon = environment.daemon()
    counter = tick.Tick(daemons=[daemon])
    environment.tick(counter)
    since = clock.now()
    lock = locks.take(daemon.lock)
    try:
        environment.fake_clock.before_places(timedelta(minutes=60) - TICK)
        assert environment.tick(counter) == []
        assert environment.events() == []
        assert environment.tick(counter) == []
    finally:
        locks.release(lock)
    (event,) = environment.events()
    assert event.text == wording.text(
        "daemon.stuck", addon="example", daemon="example", time=wording.time_text(since)
    )
    assert "Paket example" in event.text and "hängt" in event.text


def test_limit_is_configurable(environment):
    environment.locations.config_change({"times": {"daemon_stuck_min": 10}})
    daemon = environment.daemon()
    counter = tick.Tick(daemons=[daemon])
    with locks.held(daemon.lock):
        environment.fake_clock.before_places(timedelta(minutes=10))
        environment.tick(counter)
    assert environment.open() is not None


def test_next_run_with_end_fault_over(environment):
    """After the crash the next tick restarts; while this run is still running, the fault stays
    open; as soon as it closes with "End", it is over."""
    daemon = environment.daemon()
    counter = tick.Tick(daemons=[daemon])
    environment.tick(counter)
    environment.tick(counter)
    assert environment.open() is not None
    with locks.held(daemon.lock):
        assert environment.tick(counter) == []
    assert environment.open() is not None
    environment.run_with_end(daemon)
    environment.tick(counter)
    assert environment.open() is None
    assert [e.event for e in environment.events()] == [
        EVENT.FAULT_DETECT,
        EVENT.FAULT_PAST,
    ]


def test_stuck_daemon_ends_with_end_fault_over(environment):
    daemon = environment.daemon()
    counter = tick.Tick(daemons=[daemon])
    with locks.held(daemon.lock):
        environment.fake_clock.before_places(timedelta(minutes=61))
        environment.tick(counter)
    assert environment.open() is not None
    environment.run_with_end(daemon)
    environment.tick(counter)
    assert environment.open() is None


def test_two_failed_daemons_one_fault_text_names_both(environment):
    """One fault for all failed daemons, one line per daemon; if one recovers, the fault changes and
    names only the other."""
    first, second = environment.daemon("example"), environment.daemon("second")
    counter = tick.Tick(daemons=[first, second])
    environment.tick(counter)
    environment.tick(counter)
    (event,) = environment.events()
    assert event.text.splitlines() == [
        wording.text("daemon.crashed", addon="example", daemon="example"),
        wording.text("daemon.crashed", addon="example", daemon="second"),
    ]
    environment.run_with_end(first)
    environment.tick(counter)
    open_ = environment.open()
    assert open_ is not None
    assert open_.text == wording.text("daemon.crashed", addon="example", daemon="second")
    assert environment.events()[-1].event is EVENT.FAULT_CHANGE


def test_error_while_checking_costs_only_the_check(environment, monkeypatch, caplog):
    """If the check fails, that is in the log; the daemons start anyway."""

    def broken(*_args, **_kwargs):
        raise OSError(13, "Zugriff verweigert")

    monkeypatch.setattr(daemon_run, "outage", broken)
    with caplog.at_level(logging.INFO, logger="vbkb"):
        assert environment.tick(tick.Tick(daemons=[environment.daemon()])) == ["example"]
    assert any("Zugriff verweigert" in r.getMessage() for r in caplog.records)


def test_old_start_line_without_core_helper_does_not_count(environment):
    """Only "Start" and "End" of the core helper are counted; a "Start" line from another sender
    (say, from the daemon itself) is not a run."""
    file = environment.log_of_daemon()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("2026-10-05 09:00:00,000 INFO tests.irgendwas: Start\n", encoding="utf-8")
    environment.tick(tick.Tick(daemons=[environment.daemon()]))
    assert environment.events() == []


# --- Fault state and fault notice take part ----------------------------------------------------


def test_fault_notice_mails_the_fault_like_any_other(environment, monkeypatch):
    """The fault goes out by mail at once (title in the subject, add-on in the text); when it is
    over, the all-clear comes; the test mail names the occasion."""
    replace = SmtpReplace().insert(monkeypatch)
    daemon = environment.daemon()
    counter = tick.Tick(daemons=[daemon])
    environment.tick(counter)
    environment.tick(counter)
    alert.run_round(environment.round())
    title = wording.text("fault.daemon")
    assert replace.subjects() == [HEADER + title]
    assert "Paket example: Dienst example abgestürzt" in replace.mails[0].text
    environment.run_with_end(daemon)
    environment.tick(counter)
    alert.run_round(environment.round())
    assert replace.subjects()[-1] == HEADER + "behoben: " + title
    alert.test_mail(environment.round())
    assert f"- {title}: sofort" in replace.mails[-1].text


def test_fault_is_in_the_fault_state(environment):
    counter = tick.Tick(daemons=[environment.daemon()])
    environment.tick(counter)
    environment.tick(counter)
    open_ones = fault_state.open_ones(ledger.fault_event(environment.book()))
    assert set(open_ones) == {TRIGGER}
    line = wording.incident_open(TRIGGER, open_ones[TRIGGER].text, open_ones[TRIGGER].since)
    assert line.startswith(wording.text("fault.daemon") + " (Paket example")


# --- Really start ----------------------------------------------------------------------------


def test_daemon_in_a_fresh_process_writes_end(tmp_path, monkeypatch):
    """The test add-on's daemon runs through the core helper: in a fresh process its line and "End"
    follow "Start"; the next tick reports nothing."""
    monkeypatch.delenv("UV", raising=False)
    locations = test_locations.fresh_locations(tmp_path, example=False)
    round_ = settings.for_round(settings.start(locations.config))
    daemon = addon_example.daemon(locations.work_dir)
    counter = tick.Tick(daemons=[daemon])
    assert counter.daemons(round_) == ["example"]
    log_file = locations.log_folder / "_example.log"
    end = clock.monotonic() + 60
    while clock.monotonic() < end:
        if log_file.read_text(encoding="utf-8").rstrip().endswith(": End"):
            break
        clock.sleep(0.2)
    lines = _lines(log_file)
    assert lines[0].endswith(": Start")
    assert addon_example.LINE in lines
    assert lines[-1].endswith(": End")
    while locks.occupied(daemon.lock) and clock.monotonic() < end:
        clock.sleep(0.2)
    limit = timedelta(minutes=round_.value("times.daemon_stuck_min"))
    assert daemon_run.outage(daemon, log_file, now=clock.now(), limit=limit) is None
