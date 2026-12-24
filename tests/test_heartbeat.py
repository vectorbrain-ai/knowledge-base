"""Tests for `tasks.heartbeat`: `_pulse.json` in the inbox and `_state.js` in the web folder,
both derived from ledger, config and time of day, plus the suspicion of encryption.
The ledger is a real one, the files really lie in the inbox and in the web folder; the clock
of the ledger is set, the time of the state is passed in. The condition of the AI (`ai_condition`)
with the neutral test connector; the tick belongs to the service.
"""

import json
import math
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import connector_example as example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, locks, processes
from vbkb.config import locations, settings
from vbkb.storage import ai_ledger, ledger, pulse, web_folder
from vbkb.tasks import heartbeat

START = datetime(2026, 10, 5, 9, 55, 0)
NOW = datetime(2026, 10, 5, 10, 5, 0)
TRIGGER = domain.FaultTrigger
EVENT = domain.Event
PROCESS = domain.Process.SERVICE
CASE = domain.AttemptCase


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


class Environment:
    """Locations, round, open ledger; inbox and web folder lie in the memory."""

    def __init__(self, root: Path, config: dict | None = None) -> None:
        self.locations = test_locations.fresh_locations(root, config=config, example=False)
        self.round = settings.for_round(settings.start(self.locations.config))
        self.inbox = locations.compose(self.round).inbox
        self.web = self.locations.memory / "Web"
        self.inbox.mkdir()
        self.web.mkdir()
        self.book = ledger.open_ledger(self.locations.log_folder)
        self._number = 0

    def close(self) -> None:
        if self.book is not None:
            ledger.close(self.book)

    def ledger_destroy(self) -> None:
        """Afterwards the ledger is no longer a database."""
        self.close()
        self.book = None
        self.locations.log_folder.joinpath("ledger.sqlite").write_bytes(b"keine Datenbank" * 50)

    # --- Fill the ledger ---

    def identifier(self, run_type: str) -> str:
        self._number += 1
        return f"{run_type}-{self._number:04d}"

    def _event(self, event, run_type, identifier, text=None):
        ledger.event_enter(
            self.book,
            process=PROCESS,
            event=event,
            run=identifier,
            run_type=run_type,
            text=text,
        )

    def run(self, run_type: str, *, cases: int = 0, kind="case", error=None) -> str:
        """A finished run with this many cases (one attempt each with result `ok`)."""
        identifier = self.identifier(run_type)
        self._event(EVENT.RUN_BEGIN, run_type, identifier)
        for number in range(cases):
            self.attempt(f"{identifier}-{number}", f"Ordner {number}", identifier, kind=kind)
        self._event(EVENT.RUN_FINISH, run_type, identifier, error)
        return identifier

    def run_begin(self, run_type: str) -> str:
        identifier = self.identifier(run_type)
        self._event(EVENT.RUN_BEGIN, run_type, identifier)
        return identifier

    def attempt(
        self, dossier_id, folder_name, run, *, kind="case", result="ok", reason=None, state="s1"
    ):
        attempt = ledger.attempt_begin(
            self.book,
            kind=kind,
            dossier_id=dossier_id,
            run=run,
            unit=CASE(folder_name=folder_name, state=state),
        )
        ledger.attempt_finish(self.book, attempt.id, result, reason)

    def failed(self, dossier_id, folder_name, reason="ValueError: broken"):
        """Two failed attempts in two runs at the same state: the case is given up."""
        for _ in range(2):
            identifier = self.identifier("poll")
            self.attempt(dossier_id, folder_name, identifier, result="error", reason=reason)

    def succeeds(self, dossier_id, folder_name):
        self.attempt(dossier_id, folder_name, self.identifier("poll"))

    def fault(self, trigger, text, event=EVENT.FAULT_DETECT):
        ledger.event_enter(self.book, process=PROCESS, event=event, trigger=trigger, text=text)

    def past(self, trigger):
        self.fault(trigger, None, EVENT.FAULT_PAST)

    # --- Read files ---

    def pulse(self) -> dict:
        return json.loads((self.inbox / "_pulse.json").read_text(encoding="utf-8"))

    def state(self) -> dict:
        text = (self.web / "_state.js").read_text(encoding="utf-8")
        hit = re.fullmatch(r"window\.VBKB_STATE = (.*);\n", text)
        assert hit is not None
        return json.loads(hit[1])

    def incident(self) -> list[dict]:
        return self.state()["incident"]

    def texts(self) -> list[str]:
        return [entry["text"] for entry in self.incident()]

    # --- Write ---

    def pulse_write(self) -> bool:
        return heartbeat.pulse_write(self.round)

    def state_write(self, now=NOW, by_products=()) -> None:
        heartbeat.state_write(self.round, now=now, by_products=by_products)


def _environment(tmp_path: Path, fake_clock: FakeClock, config: dict | None = None):
    environment = Environment(tmp_path / "locations", config)
    return environment


@pytest.fixture
def env(tmp_path: Path, fake_clock: FakeClock):
    environment = _environment(tmp_path, fake_clock)
    yield environment
    environment.close()


@pytest.fixture
def build(tmp_path: Path, fake_clock: FakeClock):
    """An environment with its own config."""
    built: list[Environment] = []

    def build(config: dict) -> Environment:
        environment = _environment(tmp_path, fake_clock, config)
        built.append(environment)
        return environment

    yield build
    for environment in built:
        environment.close()


# --- _pulse.json: traces -----------------------------------------------------------------------


def test_trace_baseline_scan_even_without_work(env, fake_clock):
    fake_clock.before_places(timedelta(minutes=5))
    env.run("poll")
    assert env.pulse_write()
    assert env.pulse()["base_scan"] == {"time": "2026-10-05T10:00:00", "process": 0}


def test_processed_counts_the_cases_of_the_run(env):
    env.run("poll", cases=3)
    env.run("poll", cases=1)
    env.pulse_write()
    assert env.pulse()["base_scan"]["process"] == 1


def test_traces_do_not_overwrite_each_other(env, fake_clock):
    env.run("poll", cases=2)
    fake_clock.before_places(timedelta(hours=2))
    env.run("deep_scan", cases=1, kind="depth_case")
    env.pulse_write()
    content = env.pulse()
    assert content["base_scan"] == {"time": "2026-10-05T09:55:00", "process": 2}
    assert content["deep_scan"] == {"time": "2026-10-05T11:55:00", "process": 1}


def test_every_run_type_of_the_import_is_the_baseline_scan(env, fake_clock):
    env.run("sweep", cases=4)
    fake_clock.before_places(timedelta(minutes=5))
    env.run("case")
    env.pulse_write()
    assert env.pulse()["base_scan"] == {"time": "2026-10-05T10:00:00", "process": 0}


def test_without_run_the_traces_are_missing(env):
    env.pulse_write()
    content = env.pulse()
    assert "base_scan" not in content
    assert "deep_scan" not in content


def test_failed_run_does_not_advance_the_trace(env, fake_clock):
    env.run("poll", cases=1)
    fake_clock.before_places(timedelta(minutes=5))
    env.run("poll", error="Startprüfung gescheitert")
    env.pulse_write()
    assert env.pulse()["base_scan"]["time"] == "2026-10-05T09:55:00"


def test_running_run_does_not_advance_the_trace_and_is_named(env, fake_clock):
    env.run("poll")
    fake_clock.before_places(timedelta(minutes=5))
    env.run_begin("sweep")
    env.pulse_write()
    content = env.pulse()
    assert content["base_scan"]["time"] == "2026-10-05T09:55:00"
    assert content["running"] == {"run_type": "sweep", "since": "2026-10-05T10:00:00"}


def test_finished_run_is_no_longer_running(env):
    env.run("poll")
    env.pulse_write()
    assert "running" not in env.pulse()
    env.state_write()
    assert "running" not in env.state()


def test_aborted_run_is_not_the_running_one(env, fake_clock):
    env.run_begin("sweep")  # crash: never finished
    fake_clock.before_places(timedelta(minutes=5))
    env.run("poll")
    env.pulse_write()
    assert "running" not in env.pulse()


def test_state_names_what_runs_since_when(env, fake_clock):
    fake_clock.before_places(timedelta(minutes=5))
    env.run_begin("deep_scan")
    env.state_write()
    assert env.state()["running"] == {"run_type": "deep_scan", "since": "2026-10-05T10:00:00"}


# --- _pulse.json: quiet window, alarm, notices -------------------------------------------------


def test_window_in_the_form_of_the_data_formats(env):
    env.pulse_write()
    assert env.pulse()["window"] == {
        "start": "22:00",
        "end": "06:00",
        "rest_days": ["saturday", "sunday"],
    }


def test_window_carries_the_config(build):
    env = build({"times": {"quiet_window_start": 20, "quiet_window_end": 5, "rest_days": [5, 6]}})
    env.pulse_write()
    assert env.pulse()["window"] == {
        "start": "20:00",
        "end": "05:00",
        "rest_days": ["saturday", "sunday"],
    }


def test_rest_days_of_the_scan_machine_not_those_of_the_reader(build):
    env = build({"times": {"rest_days": [6]}})
    env.pulse_write()
    assert env.pulse()["window"]["rest_days"] == ["sunday"]


@pytest.mark.parametrize(("tick", "alarm"), [(300, 30), (900, 90), (60, 6), (100, 10)])
def test_alarm_is_six_ticks_in_minutes(build, tick, alarm):
    env = build({"times": {"tick_s": tick}})
    env.pulse_write()
    env.state_write()
    assert env.pulse()["alarm_min"] == alarm
    assert env.state()["alarm_min"] == alarm


_SAVING = {"rest_days": [0, 1, 2, 3, 4, 5, 6], "tick_s": 300, "wake_every_h": 2}


def test_alarm_in_energy_saving_reaches_to_next_wake(build, monkeypatch):
    # next wake 10:00 (08, 10, ...) is 90 min after 08:30 -> 90 + 6 * 5
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    env = build({"times": _SAVING})
    env.state_write(now=datetime(2026, 10, 5, 8, 30))
    assert env.state()["alarm_min"] == 120


def test_alarm_in_energy_saving_reaches_to_the_wake_time_of_the_night(build, monkeypatch):
    # quiet window from 22, every 6 hours: 22:00 and 04:00. 22:30 to 04:00 is 330 min, plus 6 * 5
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    env = build({"times": _SAVING})
    env.state_write(now=datetime(2026, 10, 5, 22, 30))
    assert env.state()["alarm_min"] == 360


def test_alarm_in_energy_saving_uses_the_distance_of_the_free_day(build, monkeypatch):
    # Saturday, every 4 hours from 08: 08:30 to 12:00 is 210 min, plus 6 * 5
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    env = build({"times": {**_SAVING, "wake_free_day_every_h": 4}})
    env.state_write(now=datetime(2026, 10, 10, 8, 30))
    assert env.state()["alarm_min"] == 240


def test_alarm_in_energy_saving_uses_the_clock_for_the_pulse(build, monkeypatch, fake_clock):
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    env = build({"times": _SAVING})
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 10, 5, 8, 30))
    env.pulse_write()
    assert env.pulse()["alarm_min"] == 120


@pytest.fixture
def summer_time(monkeypatch):
    """A local zone with summer time: Europe/Berlin where the zone can be set (`time.tzset`),
    otherwise the zone of the machine."""
    if hasattr(time, "tzset"):
        monkeypatch.setenv("TZ", "Europe/Berlin")
        time.tzset()
        yield
        monkeypatch.undo()
        time.tzset()
    else:
        yield


def test_alarm_in_energy_saving_counts_the_change_of_summer_time(build, monkeypatch, summer_time):
    """Saturday 22:05 before the end of summer time to the wake time Sunday 04:00: the threshold
    is the real time in between (one hour more than by the wall clock) plus six ticks."""
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    moment = datetime(2026, 10, 24, 22, 5)
    wake = datetime(2026, 10, 25, 4, 0)
    real_s = wake.timestamp() - moment.timestamp()
    if real_s == (wake - moment).total_seconds():
        pytest.skip("the local zone has no change of summer time")
    env = build({"times": _SAVING})
    env.state_write(now=moment)
    assert env.state()["alarm_min"] == math.ceil((real_s + 6 * 300) / 60)
    assert env.state()["alarm_min"] == 5 * 60 + 55 + 60 + 30


def test_alarm_unchanged_in_continuous_operation(build, monkeypatch):
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    env = build({"times": {"tick_s": 300, "rest_days": [5, 6]}})
    env.state_write(now=datetime(2026, 10, 5, 8, 30))
    assert env.state()["alarm_min"] == 30


def test_alarm_unchanged_without_waking(build, monkeypatch):
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    never = {"wake_every_h": 0, "wake_free_day_every_h": 0, "wake_night_every_h": 0}
    env = build({"times": {**_SAVING, **never}})
    env.state_write(now=datetime(2026, 10, 5, 8, 30))
    assert env.state()["alarm_min"] == 30


def test_alarm_unchanged_where_waking_is_not_set_up(build, monkeypatch):
    monkeypatch.setattr(processes, "wake_set_up", lambda: False)
    env = build({"times": _SAVING})
    env.state_write(now=datetime(2026, 10, 5, 8, 30))
    assert env.state()["alarm_min"] == 30


def test_notices_off(env):
    env.pulse_write()
    assert env.pulse()["notices"] == {"enabled": False}


def test_notices_on_with_sender_validity_and_folder(build):
    env = build({"features": {"notices": {"enabled": True, "sender": "Scanner Halle"}}})
    env.pulse_write()
    assert env.pulse()["notices"] == {
        "enabled": True,
        "sender": "Scanner Halle",
        "valid_min": 15,
        "folder": "_notices",
    }


def test_notices_validity_follows_the_tick(build):
    env = build({"times": {"tick_s": 600}, "features": {"notices": {"enabled": True}}})
    env.pulse_write()
    assert env.pulse()["notices"]["valid_min"] == 30


def test_notice_folder_relative_to_the_inbox(build):
    env = build({"features": {"notices": {"enabled": True, "folder": "Meldungen/new"}}})
    env.pulse_write()
    assert env.pulse()["notices"]["folder"] == "Meldungen/new"


def test_notice_folder_outside_is_null(build, tmp_path):
    outside = tmp_path / "elsewhere" / "notices"
    env = build({"features": {"notices": {"enabled": True, "folder": str(outside)}}})
    env.pulse_write()
    notices = env.pulse()["notices"]
    assert notices["enabled"] is True
    assert notices["folder"] is None


# --- _pulse.json: faults and failed cases ------------------------------------------------------


def test_without_fault_faults_is_empty(env):
    env.pulse_write()
    assert env.pulse()["faults"] == {}


def test_all_open_faults_not_the_finished_one(env, fake_clock):
    env.fault(TRIGGER.PRECHECK, "Laufwerk Projekt: weg")
    fake_clock.before_places(timedelta(minutes=1))
    env.fault(TRIGGER.ROUND, "OSError: full")
    env.fault(TRIGGER.CONNECTOR, "2026-10-20")
    env.fault(TRIGGER.QUOTA, "Quota calc broken")
    env.past(TRIGGER.QUOTA)
    env.pulse_write()
    assert env.pulse()["faults"] == {
        "precheck": {"since": "2026-10-05T09:55:00", "text": "Laufwerk Projekt: weg"},
        "round": {"since": "2026-10-05T09:56:00", "text": "OSError: full"},
        "connector": {"since": "2026-10-05T09:56:00", "text": "2026-10-20"},
    }


def test_mail_not_sent_only_on_the_start_page_not_in_the_pulse(env):
    """Fault sheet 8: "Mail geht nicht raus" stands in the system log and on the start page, not
    in the heartbeat for the skills."""
    env.fault(TRIGGER.MAIL, "Server weg")
    env.fault(TRIGGER.ROUND, "OSError: full")
    env.pulse_write()
    env.state_write()
    assert set(env.pulse()["faults"]) == {"round"}
    assert any(t.startswith("Störmeldung: Mail nicht verschickt (Server weg)") for t in env.texts())


def test_fault_names_its_last_text_and_its_first_since(env, fake_clock):
    env.fault(TRIGGER.PRECHECK, "one")
    fake_clock.before_places(timedelta(minutes=5))
    env.fault(TRIGGER.PRECHECK, "two", EVENT.FAULT_CHANGE)
    env.pulse_write()
    assert env.pulse()["faults"] == {"precheck": {"since": "2026-10-05T09:55:00", "text": "two"}}


def test_failed_cases_most_recent_first_with_folder_name(env, fake_clock):
    env.failed("akte-1", "4711 Halle", "ValueError: first")
    fake_clock.before_places(timedelta(minutes=10))
    env.failed("akte-2", "4712 Kai", "KeyError: second")
    env.attempt("akte-3", "4713 Steg", env.identifier("poll"), result="error", reason="x")
    env.pulse_write()
    failed = env.pulse()["failed"]
    assert [entry["folder"] for entry in failed] == ["4712 Kai", "4711 Halle"]
    assert failed[0] == {
        "folder": "4712 Kai",
        "since": "2026-10-05T10:05:00",
        "reason": "KeyError: second",
    }
    assert "akte-1" not in json.dumps(failed)


def test_failed_is_the_empty_list_without_a_case(env):
    env.pulse_write()
    assert env.pulse()["failed"] == []


def test_case_that_ran_afterwards_is_no_longer_failed(env):
    env.failed("akte-1", "4711 Halle")
    env.succeeds("akte-1", "4711 Halle")
    env.pulse_write()
    assert env.pulse()["failed"] == []


def test_precheck_stands_in_the_heartbeat_and_the_run_does_not_advance(env):
    env.fault(TRIGGER.PRECHECK, "Laufwerk Projekt: nicht erreichbar (P:\\Projekte)")
    env.pulse_write()
    content = env.pulse()
    assert "base_scan" not in content
    assert "P:\\Projekte" in content["faults"]["precheck"]["text"]


def test_suspicion_of_encryption_stands_exactly_once(env):
    warning = (
        "Verdacht auf Verschlüsselung (Ransomware): 25 % der letzten 1000 gelesenen Dateien "
        "nicht lesbar (250)"
    )
    env.fault(TRIGGER.ENCRYPTION, warning)
    env.pulse_write()
    env.state_write()
    assert env.pulse()["faults"]["encryption"]["text"] == warning
    assert env.texts() == [f"{warning} · seit Montag, 5.10., 09:55 Uhr"]
    assert json.dumps(env.pulse(), ensure_ascii=False).count("Verdacht auf Verschlüsselung") == 1
    assert json.dumps(env.state(), ensure_ascii=False).count("Verdacht auf Verschlüsselung") == 1


def test_ai_condition_comes_only_with_the_ai(env):
    env.pulse_write()
    assert "ai_condition" not in env.pulse()


# --- _pulse.json: condition of the AI (core part plus display) ---------------------------------


def _ai(env, connector=example.CONNECTOR) -> heartbeat.Ai:
    return heartbeat.Ai(connector=connector, lock=env.locations.work_dir / "ai-lock.lock")


@pytest.fixture
def ai_process(env):
    """The AI process runs: it holds its lock."""
    lock = locks.take(_ai(env).lock)
    yield lock
    locks.release(lock)


def _ai_condition(env, ai=None) -> dict:
    assert heartbeat.pulse_write(env.round, ai=ai or _ai(env))
    return env.pulse()["ai_condition"]


def test_ai_without_fault_is_ok_with_name_and_display_of_the_connector(env, ai_process):
    """AI process runs, no fault: "ok", `faults` empty. The connector part is
    name and display, passed through unread."""
    assert _ai_condition(env) == {
        "condition": "ok",
        "running": [],
        "connector": {"name": "example", "display": "Beispiel-Anschluss: bereit"},
    }
    assert env.pulse()["faults"] == {}


def test_ai_process_not_running_and_the_lock_stays_free(env):
    """Nobody holds the lock, no fault: "running_not"; afterwards it is still free."""
    ai = _ai(env)
    assert _ai_condition(env, ai)["condition"] == "running_not"
    lock = locks.take(ai.lock)
    assert lock is not None
    locks.release(lock)


def test_without_connector_the_ai_is_off_even_if_the_process_runs(env, ai_process):
    """ "disabled", without connector part."""
    condition = _ai_condition(env, _ai(env, connector=None))
    assert condition == {"condition": "disabled", "running": [], "connector": None}


def test_precedence_off_over_logout_over_halted(env, fake_clock, ai_process):
    """Open "precheck", "halted", "ai_from", finished "logout": under
    `faults` the three open ones; `ai_condition` "disabled" with "since" and reason of "ai_from"."""
    env.fault(TRIGGER.LOGOUT, "4711 (erstbefuellung): OAuth abgelaufen")
    env.past(TRIGGER.LOGOUT)
    env.fault(TRIGGER.PRECHECK, "Laufwerk Projekt: weg")
    env.fault(TRIGGER.HALTED, "4711 Halle: keine Antwort")
    fake_clock.before_places(timedelta(minutes=5))
    env.fault(TRIGGER.AI_FROM, "drei Akten hintereinander gescheitert: A, B, C")
    condition = _ai_condition(env)
    assert set(env.pulse()["faults"]) == {"precheck", "halted", "ai_from"}
    assert (condition["condition"], condition["since"]) == ("disabled", "2026-10-05T10:00:00")
    assert condition["reason"].startswith("drei Akten")

    env.fault(TRIGGER.LOGOUT, "OAuth abgelaufen")
    env.fault(TRIGGER.AI_FROM, None, EVENT.FAULT_PAST)
    condition = _ai_condition(env)
    assert (condition["condition"], condition["reason"]) == ("logout", "OAuth abgelaufen")
    env.past(TRIGGER.LOGOUT)
    assert _ai_condition(env)["condition"] == "halted"


def test_logout_with_since_and_reason_the_rest_is_said_by_the_connector(env, ai_process):
    """ "logout" with "since" and "reason". Validity of the sign-in and account are known only to
    the connector: they stand in its display (deliberate deviation, core part plus display)."""
    env.fault(TRIGGER.LOGOUT, "4711 (erstbefuellung): OAuth abgelaufen")
    condition = _ai_condition(env)
    assert condition["condition"] == "logout"
    assert condition["since"] == "2026-10-05T09:55:00"
    assert condition["reason"] == "4711 (erstbefuellung): OAuth abgelaufen"
    assert set(condition) == {"condition", "since", "reason", "running", "connector"}


def test_volume_gone_and_ai_process_off(env):
    """Fault "precheck" stands, the trace does not advance, `ai_condition` "running_not"."""
    env.fault(TRIGGER.PRECHECK, "Laufwerk Projekt: nicht erreichbar (P:\\Projekte)")
    condition = _ai_condition(env)
    assert condition["condition"] == "running_not"
    assert "base_scan" not in env.pulse()
    assert "precheck" in env.pulse()["faults"]


def test_waiting_category_with_until_and_reason_not_after_the_reset(env, ai_process):
    """Refusal "voll" until 12:00: under `wait` the category with "until" and "reason"; if the
    connector says yes after the reset, "wait" is missing."""
    until = datetime(2026, 10, 5, 12, 0)
    no = example.connector(no=True, until=until, reason="Fenster voll")
    condition = _ai_condition(env, _ai(env, connector=no))
    assert condition["wait"] == {
        "request": {"until": "2026-10-05T12:00:00", "reason": "Fenster voll"},
        "maintenance": {"until": "2026-10-05T12:00:00", "reason": "Fenster voll"},
        "legacy": {"until": "2026-10-05T12:00:00", "reason": "Fenster voll"},
    }
    assert "wait" not in _ai_condition(env)


@pytest.mark.parametrize("prepare", [False, True])
def test_legacy_category_waits_with_and_without_preparing_the_legacy(build, fake_clock, prepare):
    """Initial fills of active cases run in `legacy` without "Altbestand aufbereiten" too: a
    refusal of the brake shows its reason either way."""
    env = build({"ai": {"legacy_prepare": prepare}})
    no = example.connector(no=True)
    condition = _ai_condition(env, _ai(env, connector=no))
    assert set(condition["wait"]) == {"request", "maintenance", "legacy"}
    assert condition["wait"]["legacy"] == {"until": None, "reason": example.REASON_NO}


def test_running_session_with_category_and_step(env, fake_clock, ai_process):
    """Core part "a session is running": dossier, category, step (from the open attempt),
    since when; without manifest the dossier ID stands."""
    dossier_id = "a1b2c3d4e5f6"
    ledger.attempt_begin(
        env.book,
        kind=domain.AttemptType.AI,
        dossier_id=dossier_id,
        run="ki_runde-1",
        unit=domain.AttemptAi(step=domain.AiStep.KEY_FACTS, inputs="e1"),
    )
    login = ai_ledger.login(
        env.locations.work_dir, dossier_id=dossier_id, category=domain.AiCategory.REQUEST
    )
    try:
        [session] = _ai_condition(env)["running"]
    finally:
        ai_ledger.logout(login)
    assert session["dossier"] == dossier_id
    assert (session["category"], session["step"]) == ("request", "key_facts")
    assert session["since"] is not None
    assert _ai_condition(env)["running"] == []


def test_unreadable_ledger_leaves_the_ai_condition_too(env):
    """Never "ok" from a failed read; the file stays as it was."""
    pulse.write(env.inbox, {"ai_condition": {"condition": "halted"}})
    beforehand = (env.inbox / "_pulse.json").read_bytes()
    env.ledger_destroy()
    assert heartbeat.pulse_write(env.round, ai=_ai(env)) is False
    assert (env.inbox / "_pulse.json").read_bytes() == beforehand


# --- _pulse.json: file -------------------------------------------------------------------------


def test_pulse_lies_in_the_inbox_not_in_the_work_dir(env):
    env.pulse_write()
    assert (env.inbox / "_pulse.json").is_file()
    assert not list(env.locations.work_dir.rglob("_pulse.json"))


def test_broken_pulse_file_is_replaced(env):
    (env.inbox / "_pulse.json").write_text("{kein json", encoding="utf-8")
    env.pulse_write()
    assert "alarm_min" in env.pulse()


def test_pulse_replaces_the_whole_file(env):
    pulse.write(env.inbox, {"old": True, "base_scan": {"time": "x", "process": 9}})
    env.pulse_write()
    assert "old" not in env.pulse()


def test_unreadable_ledger_leaves_the_pulse_file_unchanged(env):
    pulse.write(env.inbox, {"old": True})
    beforehand = (env.inbox / "_pulse.json").read_bytes()
    env.ledger_destroy()
    assert env.pulse_write() is False
    assert (env.inbox / "_pulse.json").read_bytes() == beforehand


def test_unreadable_ledger_creates_no_pulse_file(env):
    env.ledger_destroy()
    assert env.pulse_write() is False
    assert not (env.inbox / "_pulse.json").exists()


def test_read_error_in_the_middle_of_the_query_changes_nothing(env, monkeypatch):
    pulse.write(env.inbox, {"old": True})
    beforehand = (env.inbox / "_pulse.json").read_bytes()

    def read_error(book):
        raise ledger.NotReadable("Lesefehler")

    monkeypatch.setattr(ledger, "fault_event", read_error)
    assert env.pulse_write() is False
    assert (env.inbox / "_pulse.json").read_bytes() == beforehand


def test_missing_inbox_is_not_created(env):
    env.inbox.rmdir()
    with pytest.raises(OSError):
        env.pulse_write()
    assert not env.inbox.exists()


# --- _state.js: structure ----------------------------------------------------------------------


def test_state_without_incidents(env):
    env.state_write()
    assert env.state() == {
        "time": "2026-10-05T10:05:00",
        "time_text": "Montag, 5.10., 10:05 Uhr",
        "alarm_min": 30,
        "incident": [],
    }


def test_state_takes_the_passed_time_and_the_last_one_wins(env):
    env.state_write(NOW)
    env.state_write(NOW + timedelta(minutes=5))
    assert env.state()["time"] == "2026-10-05T10:10:00"
    assert env.state()["time_text"] == "Montag, 5.10., 10:10 Uhr"
    assert len(list(env.web.iterdir())) == 1


def test_state_is_one_line_of_valid_javascript_with_special_characters(env):
    name = 'Ordner </script><script>alert(1)</script> "zitiert" & Größe\nzweite Zeile'
    env.failed("akte-1", name, "ValueError: <b>")
    env.state_write()
    text = (env.web / "_state.js").read_text(encoding="utf-8")
    assert text.count("\n") == 1
    assert "</script>" not in text
    assert "Größe" in text
    assert env.texts()[0].startswith(f"{name}: nicht eingelesen")


def test_state_with_single_surrogate_writes_valid_utf8(env):
    path = "C:\\Ablage\\a\udc80b"
    env.state_write(by_products=[("Seite", f"OSError: {path}")])
    (env.web / "_state.js").read_bytes().decode("utf-8")
    assert path in env.texts()[0]
    assert [file.name for file in env.web.iterdir()] == ["_state.js"]


def test_state_without_memory_creates_nothing(env):
    env.locations.memory.rename(env.locations.memory.with_name("memory_rel_path"))
    with pytest.raises(FileNotFoundError):
        env.state_write()
    assert not env.locations.memory.exists()


# --- _state.js: incidents ----------------------------------------------------------------------


def test_open_fault_stands_there_even_without_mail(env):
    env.fault(TRIGGER.ROUND, "OSError: kein Speicherplatz")
    env.state_write()
    assert env.incident() == [
        {
            "text": "Runde des Dauerbetriebs gescheitert (OSError: kein Speicherplatz) "
            "· seit Montag, 5.10., 09:55 Uhr",
            "fix": False,
        }
    ]


def test_connector_fault_stands_open_and_turns_green_when_fixed(env, fake_clock):
    env.fault(TRIGGER.CONNECTOR, "2026-10-20")
    env.state_write()
    assert env.texts() == [
        "KI-Anschluss meldet eine Störung (2026-10-20) · seit Montag, 5.10., 09:55 Uhr"
    ]
    fake_clock.before_places(timedelta(minutes=10))
    env.past(TRIGGER.CONNECTOR)
    env.state_write()
    assert env.incident() == [
        {
            "text": "behoben: KI-Anschluss meldet eine Störung (2026-10-20) · Montag, 5.10., "
            "09:55 – 10:05 Uhr",
            "fix": True,
        }
    ]


def test_failed_case_open_and_fixed(env, fake_clock):
    env.failed("akte-1", "28-7041 Abschnitt")
    env.state_write()
    assert env.texts() == [
        "28-7041 Abschnitt: nicht eingelesen, zweimal gescheitert (ValueError: broken) "
        "· seit Montag, 5.10., 09:55 Uhr"
    ]
    fake_clock.before_places(timedelta(minutes=85))
    env.succeeds("akte-1", "28-7041 Abschnitt")
    env.state_write()
    assert env.incident() == [
        {
            "text": "behoben: 28-7041 Abschnitt: nicht eingelesen, zweimal gescheitert "
            "(ValueError: broken) · Montag, 5.10., 09:55 – 11:20 Uhr",
            "fix": True,
        }
    ]


def test_round_open_before_fixed(env, fake_clock):
    env.fault(TRIGGER.ROUND, "OSError: kein Speicherplatz")
    fake_clock.before_places(timedelta(minutes=5))
    env.past(TRIGGER.ROUND)
    fake_clock.before_places(timedelta(minutes=5))
    env.fault(TRIGGER.ROUND, "RuntimeError: rel_path")
    env.state_write()
    open_, fix = env.incident()
    assert open_["text"].startswith("Runde des Dauerbetriebs gescheitert (RuntimeError: rel_path)")
    assert open_["fix"] is False
    assert fix["text"].startswith("behoben: Runde des Dauerbetriebs gescheitert (OSError")
    assert "09:55 – 10:00 Uhr" in fix["text"]


def test_by_products_with_time_of_the_round_without_since_and_fixed(env):
    env.state_write(NOW, by_products=[("Übersicht", "Laufwerk weg"), ("Dokumentindex", "KeyError")])
    assert env.incident() == [
        {
            "text": "Übersicht nicht geschrieben (Laufwerk weg) · Montag, 5.10., 10:05 Uhr",
            "fix": False,
        },
        {
            "text": "Dokumentindex nicht geschrieben (KeyError) · Montag, 5.10., 10:05 Uhr",
            "fix": False,
        },
    ]


def test_by_product_stands_only_in_the_state_it_is_passed_to(env):
    env.state_write(by_products=[("Seite", "locked")])
    assert len(env.incident()) == 1
    env.state_write(NOW + timedelta(minutes=5))
    assert env.incident() == []


def test_fixed_stands_only_incident_days_long(build, fake_clock):
    env = build({"times": {"incident_days": 2}})
    env.fault(TRIGGER.ROUND, "old")
    env.past(TRIGGER.ROUND)  # end four days ago
    env.failed("akte-1", "old")
    env.succeeds("akte-1", "old")  # likewise
    fake_clock.before_places(timedelta(days=3))
    env.fault(TRIGGER.ROUND, "new")
    env.past(TRIGGER.ROUND)  # end one day ago
    env.failed("akte-2", "new")
    env.succeeds("akte-2", "new")
    fake_clock.before_places(timedelta(days=1))
    env.state_write(datetime(2026, 10, 9, 9, 55, 0))
    texts = env.texts()
    assert len(texts) == 2
    assert any("gescheitert (new)" in text for text in texts)
    assert any("behoben: new: nicht eingelesen" in text for text in texts)
    assert len(ledger.fault_event(env.book)) == 4  # everything stays in the ledger


def test_with_seven_days_all_stand_there(env, fake_clock):
    env.fault(TRIGGER.ROUND, "old")
    env.past(TRIGGER.ROUND)
    fake_clock.before_places(timedelta(days=3))
    env.fault(TRIGGER.ROUND, "new")
    env.past(TRIGGER.ROUND)
    env.state_write(START + timedelta(days=4))
    assert len(env.texts()) == 2


def test_order_open_youngest_first_then_fixed_by_end(env, fake_clock):
    env.fault(TRIGGER.ROUND, "a")
    env.past(TRIGGER.ROUND)  # fixed 09:55
    fake_clock.before_places(timedelta(minutes=1))
    env.fault(TRIGGER.PRECHECK, "Laufwerk Projekt: weg")  # open since 09:56
    fake_clock.before_places(timedelta(minutes=1))
    env.fault(TRIGGER.CONNECTOR, "2026-10-20")  # open since 09:57
    fake_clock.before_places(timedelta(minutes=1))
    env.fault(TRIGGER.ROUND, "b")
    env.past(TRIGGER.ROUND)  # fixed 09:58
    env.state_write(by_products=[("Seite", "locked")])
    texts = env.texts()
    assert texts[0].startswith("Seite nicht geschrieben")
    assert texts[1].startswith("KI-Anschluss meldet eine Störung")
    assert texts[2].startswith("Kommt nicht an")
    assert texts[3].startswith("behoben: Runde des Dauerbetriebs gescheitert (b)")
    assert texts[4].startswith("behoben: Runde des Dauerbetriebs gescheitert (a)")
    assert [e["fix"] for e in env.incident()] == [False, False, False, True, True]


def test_reason_is_shortened_to_200_everywhere(env):
    long = "x" * 201
    env.fault(TRIGGER.ROUND, long)
    env.failed("akte-1", "Ordner", long)
    env.state_write(by_products=[("Seite", long)])
    for text in env.texts():
        assert "x" * 199 + "…" in text
        assert "x" * 200 not in text


def test_reason_of_exactly_200_stays(env):
    env.fault(TRIGGER.ROUND, "y" * 200)
    env.state_write()
    assert "y" * 200 in env.texts()[0]
    assert "…" not in env.texts()[0]


def test_ledger_in_the_pulse_stays_unshortened(env):
    env.fault(TRIGGER.ROUND, "z" * 500)
    env.pulse_write()
    assert env.pulse()["faults"]["round"]["text"] == "z" * 500


def test_unreadable_ledger_is_the_first_incident(env):
    env.ledger_destroy()
    env.state_write(by_products=[("Seite", "locked")])
    texts = env.texts()
    assert texts[0].startswith("Logbuch nicht lesbar (")
    assert texts[0].endswith(") — Vorkommnisse unvollständig")
    assert "Ledger unreadable" not in texts[0]
    assert texts[1].startswith("Seite nicht geschrieben (locked)")
    assert env.incident()[0]["fix"] is False
    assert env.state()["time"] == "2026-10-05T10:05:00"


def test_read_error_in_the_middle_of_the_query_is_the_same_incident(env, monkeypatch):
    env.fault(TRIGGER.ROUND, "Fehler")

    def read_error(book):
        raise ledger.NotReadable("Lesefehler")

    monkeypatch.setattr(ledger, "fault_event", read_error)
    env.state_write()
    assert env.texts() == ["Logbuch nicht lesbar (Lesefehler) — Vorkommnisse unvollständig"]


def test_writing_state_after_the_pulse_leaves_the_pulse_alone(env):
    env.pulse_write()
    beforehand = (env.inbox / "_pulse.json").read_bytes()
    env.state_write()
    assert (env.inbox / "_pulse.json").read_bytes() == beforehand
    assert web_folder.STATE == "_state.js"


def test_notices_validity_in_energy_saving_reaches_to_next_wake(build, monkeypatch, fake_clock):
    """08:30 to the wake time 10:00 plus three ticks, as the entries of the service itself."""
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    env = build({"times": _SAVING, "features": {"notices": {"enabled": True}}})
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 10, 5, 8, 30))
    env.pulse_write()
    assert env.pulse()["notices"]["valid_min"] == 105
