"""Tests for `flows.ai_round`: the AI process, round after round.

Cases of the AI round, the AI commands and the quota cases that concern the round. Cases lie on the
volume and are really read in, dossier requests are served by the service as in operation. The AI is
a test connector that writes into the working copy of the running session; yes or no and the display
come from the test quota calculator (`tests.quota_example`, chosen via `ai.quota`); what the tasks
themselves check is covered in their tests.
"""

import contextlib
import dataclasses
import json
import logging
import sys
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests import connector_example, quota_example
from tests.environment import locations as test_locations
from tests.environment import places
from tests.environment.fake_clock import FakeClock
from vbkb import cli, domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, page_shape, settings
from vbkb.flows import ai_round, requests
from vbkb.flows import run as run_module
from vbkb.render.wording import de as wording_de
from vbkb.rules import facts_list, fault_state
from vbkb.storage import (
    ai_ledger,
    dossier_parts,
    dossier_sheets,
    inbox,
    ledger,
    manifest,
    notice_folder,
    working_copy,
)
from vbkb.tasks import (
    document_ai,
    dossier_assignment,
    faults,
    key_facts,
    parties_ai,
)

DAY = datetime(2026, 11, 23, 10, 0)  # Monday, working hours
NIGHT = datetime(2026, 11, 23, 23, 0)
CHANGE = datetime(2026, 11, 20, 9, 0)
DORMANT = datetime(2026, 5, 1, 9, 0)
DOSSIER = domain.RequestType.HUB
WORKPLACE = "PC-01_nutzer"
STEP = domain.AiStep
RESULT = domain.Result
CATEGORY = domain.AiCategory
END = ai_round.End
TRIGGER = domain.FaultTrigger

PAGE = [
    {
        "title": "Eckdaten",
        "source": "ai",
        "links": True,
        "snippet": [
            {
                "part": "key_figures",
                "instruction": "Ort.",
                "fields": [{"name": "location", "type": "text"}],
            }
        ],
    }
]
KEY_FACTS = {
    "title": "Grundangaben",
    "source": "facts",
    "snippet": [
        {
            "part": "reason",
            "instruction": "Termine.",
            "fields": [{"name": "appointments", "type": "text"}],
        }
    ],
}
PARTS = {"key_figures": {"location": "Nord"}, "header": {}}


# --- The AI of the test ------------------------------------------------------------------------


@dataclasses.dataclass
class Ai:
    """A test connector: writes the parts into the copy of the running session for a dossier
    session and answers "done"; `behavior` can give a different answer per job (`None` = as
    usual). Its `may_launch` — yes, or no after `release` — is that of the test quota calculator
    (`calculator`), which the module directory composes with the connector."""

    work_dir: Path
    jobs: list[domain.AiJob] = dataclasses.field(default_factory=list)
    question: list[domain.AiCategory] = dataclasses.field(default_factory=list)
    release: Callable[[domain.AiCategory], domain.AiRelease] | None = None
    behavior: Callable[[domain.AiJob], domain.AiAnswer | None] | None = None
    on_start: Callable[[], None] | None = None

    def may_launch(self, _state, category, _size) -> domain.AiRelease:
        self.question.append(category)
        if self.release is not None:
            return self.release(category)
        return domain.AiRelease(allowed=True)

    def launch(self, _state, job: domain.AiJob) -> domain.AiAnswer:
        self.jobs.append(job)
        if self.on_start is not None:
            self.on_start()
        if self.behavior is not None:
            answer = self.behavior(job)
            if answer is not None:
                return answer
        if job.task_type == "hello":
            return domain.AiAnswer(text="Hallo")
        [session] = ai_ledger.run_end(self.work_dir)
        copy = working_copy.folder(self.work_dir, session.dossier_id)
        for name, value in PARTS.items():
            (copy / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
        return domain.AiAnswer(text="finished")

    def connector(self) -> domain.AiConnector:
        return dataclasses.replace(connector_example.connector(), launch=self.launch)

    def calculator(self) -> domain.QuotaCalculator:
        return quota_example.calculator(release=self.may_launch, recorded=[])

    def load(self, _name: str) -> domain.AiConnector:
        return self.connector()

    def types(self) -> list[str]:
        return [a.task_type for a in self.jobs]


def _no(until: datetime | None = None, *categories: domain.AiCategory):
    """No for the categories (if none given: for all), with time `until`."""

    def release(category: domain.AiCategory) -> domain.AiRelease:
        if categories and category not in categories:
            return domain.AiRelease(allowed=True)
        return domain.AiRelease(allowed=False, until=until, reason="Fenster voll")

    return release


def _error(error_type: domain.AiErrorType, *types: str):
    """Every session of the task types (if none given: except "Hallo") fails with `error_type`."""

    def behavior(job: domain.AiJob) -> domain.AiAnswer | None:
        hit = job.task_type in types if types else job.task_type != "hello"
        if not hit:
            return None
        return domain.AiAnswer(error_type=error_type, reason=f"preset: {error_type}")

    return behavior


# --- The world ---------------------------------------------------------------------------------


@dataclasses.dataclass
class World:
    location: test_locations.Locations
    fake_clock: FakeClock
    ai: Ai
    lock_time: dict = dataclasses.field(default_factory=dict)

    @property
    def start(self) -> settings.Start:
        return settings.start(self.location.config)

    @property
    def setting(self) -> settings.Settings:
        return settings.for_round(self.start)

    @property
    def inbox(self) -> Path:
        return locations.compose(self.setting).inbox

    # --- Cases and requests ---

    def case(self, number: int, *, time_: datetime = CHANGE, ingest: bool = True) -> None:
        self.location.case_create(
            "Projekt",
            f"{number}_Halle",
            {f"Vertrag {number}.txt": f"Vertrag {number} über die Lieferung.\n"},
            time=time_,
        )
        if ingest:
            result = run_module.case(self.location.config, str(number))
            assert result.outcome is run_module.Outcome.WAS_READ, result.notice

    def request(self, number: int | str) -> None:
        """A dossier request, served as by the service: read in, "wartet"."""
        folder = self.inbox / inbox.DOSSIER_FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        content = {"case": str(number), "computer": "PC-01", "type": "hub", "identifier": WORKPLACE}
        (folder / f"{number}.json").write_text(json.dumps(content), encoding="utf-8")
        requests.dossier_serve(self.setting, service=True)

    def located(self) -> list[str]:
        return [a.case for a in inbox.requests(self.inbox, DOSSIER)]

    def notice(self, number: int | str) -> dict[str, Any] | None:
        for entry in notice_folder.own(notice_folder.default(self.inbox)):
            if entry.type is DOSSIER and entry.case == str(number):
                return entry.content
        return None

    def title(self, number: int | str) -> str:
        return (self.notice(number) or {}).get("titel", "")

    # --- Dossiers ---

    def entry(self, number: int) -> manifest.StockEntry:
        stock = manifest.stock(self.start.work_dir)
        [entry] = [e for e in stock.values() if e.header.number == str(number)]
        return entry

    def dossier_id(self, number: int) -> str:
        return self.entry(number).header.dossier_id

    def dossier(self, number: int) -> Path:
        header = self.entry(number).header
        return dossier_assignment.dossier_folder(self.setting, header.type, header.dossier)

    def state(self, number: int) -> dict[str, Any]:
        return dossier_parts.state_read(self.dossier(number))

    def filled(self, number: int) -> bool:
        return dossier_parts.is_filled(self.state(number))

    def edit(self, number: int) -> str | None:
        return dossier_parts.read(self.dossier(number)).edit

    # --- Ledger ---

    def book(self) -> ledger.Ledger:
        return ledger.open_ledger(self.start.log_folder)

    def attempts(self) -> list[domain.Attempt]:
        return ledger.attempts(self.book(), types=[domain.AttemptType.AI])

    def open(self) -> dict:
        return fault_state.open_ones(ledger.fault_event(self.book()))

    # --- Round ---

    def round(self, around: datetime | None = None, *, load=None) -> ai_round.Round:
        if around is not None:
            self.fake_clock.places(around)
        return ai_round.run_round(self.start, load or self.ai.load, self.lock_time)


def _world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **config: Any) -> World:
    values = {
        "features": {"notices": {"enabled": True}},
        "dossier": {"page": PAGE},
        "read": {"core_documents": ["Vertrag"]},
        "machine": {"worker": 1},
        "ai": {"quota": quota_example.NAME},
    }
    for part, content in config.items():
        values.setdefault(part, {}).update(content)
    location = test_locations.fresh_locations(tmp_path / "locations", config=values, example=False)
    fake_clock = FakeClock(DAY)
    fake_clock.insert(monkeypatch, clock)
    ai = Ai(work_dir=location.work_dir)
    # The test quota calculator, mounted as `vbkb.addons.quota_example` for this test only.
    monkeypatch.setitem(sys.modules, quota_example.MODULE, quota_example.as_module(ai.calculator()))
    return World(location=location, fake_clock=fake_clock, ai=ai)


@pytest.fixture
def world(tmp_path, monkeypatch):
    built = _world(tmp_path, monkeypatch)
    yield built
    if (built.location.log_folder / ledger.FILE_NAME).exists():
        ledger.close(built.book())


def _short(round_: ai_round.Round) -> list[tuple[str, Any, Any]]:
    return [(b.dossier_id, b.step or b.end, b.result) for b in round_.edit]


# --- Request during the day --------------------------------------------------------------------


def test_daytime_request_is_handled_at_once_before_anything_else(world):
    """The request for 3301 is handled at once during the day, the
    window shows "läuft", then "Akte 3301 ist aufbereitet" under the name of the request
    (the number, not the dossier ID); it is acknowledged, the basis names the core document,
    3302 is left for the night. One "nochmal" line per request across both processes."""
    world.case(3301)
    world.case(3302)
    world.request(3301)
    assert "wartet" in world.title(3301)
    during = []
    world.ai.on_start = lambda: during.append(world.title(3301))

    round_ = world.round(DAY)

    assert round_.end is END.FINISHED
    dossier_id = world.dossier_id(3301)
    assert dossier_id != "3301"
    assert _short(round_) == [(dossier_id, STEP.INITIAL_FILL, RESULT.OK)]
    assert during and "läuft" in during[0]
    assert world.title(3301) == "Akte 3301 ist aufbereitet"
    assert world.located() == []
    [core] = [d.checksum for d in manifest.read(world.start.work_dir, dossier_id).files]
    assert world.state(3301)["base"] == [core]
    assert not world.filled(3302)
    lines = ledger.once_more_lines(world.book(), dossier_id=dossier_id)
    assert [z.request for z in lines if z.request] == ["3301.json"]


def test_daytime_only_requests_at_night_everything(world):
    """Part of the round: during the day no work without a request;
    at night all due dossiers are prepared."""
    world.case(3301)
    world.case(3302)

    day = world.round(DAY)
    assert day.end is END.FINISHED and day.edit == ()
    assert world.ai.jobs == []

    night = world.round(NIGHT)
    assert night.end is END.FINISHED
    assert sorted(_short(night)) == sorted(
        [
            (world.dossier_id(3301), STEP.INITIAL_FILL, RESULT.OK),
            (world.dossier_id(3302), STEP.INITIAL_FILL, RESULT.OK),
        ]
    )
    assert world.filled(3301) and world.filled(3302)


def test_request_takes_precedence_over_upkeep(world):
    """As long as a request is pending, no upkeep starts — not at night either."""
    world.case(3301)
    world.case(3302)
    world.request(3301)
    world.ai.behavior = _error(domain.AiErrorType.JOB)

    round_ = world.round(NIGHT)

    assert _short(round_) == [(world.dossier_id(3301), STEP.INITIAL_FILL, RESULT.ERROR)]
    assert world.located() == ["3301"]
    assert not world.filled(3302)


# --- AI does not answer ------------------------------------------------------------------------


def test_ai_does_not_answer(world):
    """Environment → fault "KI angehalten", nothing counted, the request is
    pending; afterwards only "Hallo"; once the AI answers again, the fault is over
    and the dossier is prepared."""
    world.case(3301)
    world.request(3301)
    world.ai.behavior = _error(domain.AiErrorType.ENVIRONMENT, "initial_fill", "hello")

    first = world.round(DAY)

    assert first.end is END.CIRCUIT_BREAKER
    assert TRIGGER.HALTED in world.open()
    [attempt] = world.attempts()
    assert attempt.result is RESULT.ENVIRONMENT
    assert world.located() == ["3301"]
    assert "wartet" in world.title(3301)

    world.ai.jobs.clear()
    secondary = world.round(DAY + timedelta(minutes=5))
    assert secondary.end is END.NOT_REACHABLE
    assert world.ai.types() == ["hello"]
    assert len(world.attempts()) == 1

    world.ai.behavior = None
    world.ai.jobs.clear()
    third = world.round(DAY + timedelta(minutes=10))
    assert world.ai.types() == ["hello", "initial_fill"]
    assert third.end is END.FINISHED
    assert TRIGGER.HALTED not in world.open()
    assert world.title(3301) == "Akte 3301 ist aufbereitet"
    assert world.located() == []


def test_empty_answer_does_not_end_the_fault(world):
    """A "Hallo" without content is no answer; the fault stays, no attempt is lost."""
    world.case(3301)
    world.request(3301)
    world.ai.behavior = _error(domain.AiErrorType.ENVIRONMENT, "initial_fill")
    world.round(DAY)
    world.ai.behavior = lambda job: domain.AiAnswer(text="  ")

    round_ = world.round(DAY + timedelta(minutes=5))

    assert round_.end is END.NOT_REACHABLE
    assert TRIGGER.HALTED in world.open()
    assert [v.result for v in world.attempts()] == [RESULT.ENVIRONMENT]


def test_known_wait_time_sends_no_hallo(world):
    """If circuit breaker 1 is open and the connector names a wait time, no
    "Hallo" goes out before it ends — not in the following rounds either."""
    world.case(3301)
    world.request(3301)
    world.ai.behavior = _error(domain.AiErrorType.QUOTA, "initial_fill")
    world.round(DAY)
    until = DAY.replace(hour=14)
    world.ai.release = _no(until)
    world.ai.jobs.clear()

    for minutes in (5, 10):
        round_ = world.round(DAY + timedelta(minutes=minutes))
        assert round_.end is END.WAIT and round_.until == until
    assert world.ai.jobs == []
    assert world.located() == ["3301"]


# --- AI switched off, quota says no ------------------------------------------------------------


def test_request_stays_pending_when_ai_is_off(world):
    """Without a connector (AI switched off) the request stays pending, nothing is asked."""
    world.case(3301)
    world.request(3301)

    round_ = world.round(DAY, load=lambda name: None)

    assert round_.end is END.DISABLED
    assert world.located() == ["3301"] and world.attempts() == []
    assert "wartet" in world.title(3301)


def test_quota_no_stops_cleanly(world):
    """If the connector says no, the round ends cleanly — nothing counted, no fault, the
    request is pending; until the named time nothing is asked again, afterwards it goes on."""
    world.case(3301)
    world.request(3301)
    until = datetime(2026, 11, 24, 3, 0)
    world.ai.release = _no(until)

    round_ = world.round(NIGHT)

    assert round_.end is END.WAIT and round_.until == until
    assert round_.category is CATEGORY.REQUEST
    assert world.open() == {}
    assert all(v.result is RESULT.ENVIRONMENT for v in world.attempts())
    assert world.located() == ["3301"]
    assert "wartet" in world.title(3301)

    world.ai.question.clear()
    later = world.round(datetime(2026, 11, 24, 1, 0))
    assert later.end is END.WAIT and world.ai.question == []

    world.ai.release = None
    further = world.round(datetime(2026, 11, 24, 3, 5))
    assert further.end is END.FINISHED
    assert world.title(3301) == "Akte 3301 ist aufbereitet"


def test_upkeep_waits_then_no_night_list(world, monkeypatch):
    """If the upkeep waits according to
    the connector, the night list is not even built. A refusal without a time counts
    as the recheck deadline."""
    world.case(3301)
    world.ai.release = _no(None, CATEGORY.MAINTENANCE, CATEGORY.LEGACY)
    built = places.with_write(monkeypatch, "vbkb.tasks.task_list.build")

    round_ = world.round(NIGHT)

    assert (
        round_.end is END.WAIT and round_.category is CATEGORY.MAINTENANCE and round_.until is None
    )
    assert built.calls == []
    assert world.ai.question == [CATEGORY.MAINTENANCE]

    world.ai.question.clear()
    world.round(NIGHT + timedelta(minutes=29))
    assert world.ai.question == []
    world.ai.release = None
    further = world.round(NIGHT + timedelta(minutes=31))
    assert further.end is END.FINISHED and len(built.calls) == 1
    assert world.filled(3301)


# --- Reasons for waiting of the round in the notice board --------------------------------------


def test_quota_no_reports_waiting_for_quota_until(world):
    """Over the whole path: if the connector says no for the
    request until 14:00, the window shows "Akte 3301 · wartet auf KI-Kontingent bis
    14:00" (kind `meldung`, with expiry time); the request is pending. Once the
    quota is back, it is prepared."""
    world.case(3301)
    world.request(3301)
    until = DAY.replace(hour=14)
    world.ai.release = _no(until)

    round_ = world.round(DAY)

    assert round_.end is END.WAIT and round_.category is CATEGORY.REQUEST
    notice = world.notice(3301)
    assert notice["titel"] == "Akte 3301 · wartet auf KI-Kontingent bis 14:00"
    assert notice["text"] == "Geht dann von selbst weiter. Sie müssen nichts tun."
    assert notice["art"] == "meldung" and "gueltig_bis" in notice
    assert world.located() == ["3301"]

    world.round(DAY + timedelta(minutes=5))  # blocked until 14:00, without asking the connector
    assert world.title(3301) == "Akte 3301 · wartet auf KI-Kontingent bis 14:00"

    world.ai.release = None
    assert world.round(until + timedelta(minutes=1)).end is END.FINISHED
    assert world.title(3301) == "Akte 3301 ist aufbereitet"


def test_quota_no_without_time_and_on_another_day(world):
    """Without a time it only says "wartet auf KI-Kontingent"; a time on another
    day carries the weekday."""
    world.case(3301)
    world.request(3301)
    world.ai.release = _no(None)

    world.round(DAY)
    assert world.title(3301) == "Akte 3301 · wartet auf KI-Kontingent"

    world.lock_time.clear()
    world.ai.release = _no(datetime(2026, 11, 24, 3, 0))
    world.round(NIGHT)
    assert world.title(3301) == "Akte 3301 · wartet auf KI-Kontingent bis Di 03:00"


def test_limit_with_end_reports_quota_not_unreachable(world):
    """Over the whole path: if the session ends at the
    limit and the connector then names an end (16:00), the window shows "wartet auf
    KI-Kontingent bis 16:00" and not "KI gerade nicht erreichbar", in the following round
    too."""
    world.case(3301)
    world.request(3301)
    world.ai.behavior = _error(domain.AiErrorType.QUOTA, "initial_fill")
    world.round(DAY)  # circuit breaker 1: the request stays pending
    until = DAY.replace(hour=16)
    world.ai.release = _no(until)

    for minutes in (5, 10):
        round_ = world.round(DAY + timedelta(minutes=minutes))
        assert round_.end is END.WAIT and round_.until == until
        assert world.title(3301) == "Akte 3301 · wartet auf KI-Kontingent bis 16:00"


def test_ai_off_reports_ai_switched_off(world):
    """Over the whole path: without a connector, "Akte 3301 · wartet, KI abgeschaltet
    (Störung)" stands in the window as a fault; the request is pending."""
    world.case(3301)
    world.request(3301)

    round_ = world.round(DAY, load=lambda name: None)

    assert round_.end is END.DISABLED
    notice = world.notice(3301)
    assert notice["titel"] == "Akte 3301 · wartet, KI abgeschaltet (Störung)"
    assert notice["art"] == "stoerung" and "gueltig_bis" in notice
    assert world.located() == ["3301"]


def test_ai_not_answering_reports_unreachable(world):
    """If the "Hallo" stays unanswered, "Akte 3301 · wartet, KI gerade nicht
    erreichbar" is shown; once the AI answers again, the dossier is prepared."""
    world.case(3301)
    world.request(3301)
    world.ai.behavior = _error(domain.AiErrorType.ENVIRONMENT, "initial_fill", "hello")
    world.round(DAY)

    round_ = world.round(DAY + timedelta(minutes=5))

    assert round_.end is END.NOT_REACHABLE
    notice = world.notice(3301)
    assert notice["titel"] == "Akte 3301 · wartet, KI gerade nicht erreichbar"
    assert notice["art"] == "meldung"

    world.ai.behavior = None
    world.round(DAY + timedelta(minutes=10))
    assert world.title(3301) == "Akte 3301 ist aufbereitet"


def test_ai_logged_out_reports_logged_out(world):
    """Fault sheet 5.2: If the fault "KI abgemeldet" is open and the "Hallo" stays unanswered,
    "Akte 3301 · wartet, KI des Scan-Rechners abgemeldet (Störung)" is shown — even if the
    connector names a wait time."""
    world.case(3301)
    world.request(3301)
    faults.ai_notify(
        world.book(), process=domain.Process.AI, trigger=TRIGGER.LOGOUT, text="Anmeldung fehlt"
    )
    world.ai.behavior = _error(domain.AiErrorType.ENVIRONMENT, "hello")

    round_ = world.round(DAY)

    assert round_.end is END.LOGOUT and round_.reason == "Anmeldung fehlt"
    notice = world.notice(3301)
    assert notice["titel"] == "Akte 3301 · wartet, KI des Scan-Rechners abgemeldet (Störung)"
    assert notice["art"] == "stoerung"

    world.ai.release = _no(DAY.replace(hour=18))
    assert world.round(DAY + timedelta(minutes=5)).end is END.LOGOUT
    assert world.title(3301) == "Akte 3301 · wartet, KI des Scan-Rechners abgemeldet (Störung)"
    assert world.located() == ["3301"]


def test_upkeep_waiting_changes_no_request(world):
    """If only the upkeep waits, a dossier without a request stays without an entry in
    the window."""
    world.case(3301)
    world.ai.release = _no(None, CATEGORY.MAINTENANCE, CATEGORY.LEGACY)

    round_ = world.round(NIGHT)

    assert round_.end is END.WAIT and round_.category is CATEGORY.MAINTENANCE
    assert notice_folder.own(notice_folder.default(world.inbox)) == []


# --- Circuit breaker 2 and `--ai-reenable` -----------------------------------------------------


def test_three_in_a_row_ai_off_and_on_again(world, caplog):
    """Three dossiers fail in a row → "KI abgeschaltet" with their names; the request before
    does not trigger it, the three do not count; the following round does not work;
    `--ai-reenable` names the dossiers, afterwards the round works them off."""
    for number in (3300, 3301, 3302, 3303):
        world.case(number)
    world.request(3300)
    world.ai.behavior = _error(domain.AiErrorType.JOB)

    world.round(NIGHT)  # the request fails for the first time, upkeep waits
    secondary = world.round(NIGHT + timedelta(minutes=5))

    assert world.located() == []  # the request is "nicht möglich" after the second time
    assert secondary.end is END.CIRCUIT_BREAKER
    fault = world.open()[TRIGGER.AI_FROM]
    for number in (3301, 3302, 3303):
        assert world.entry(number).header.dossier in fault.text
    assert world.entry(3300).header.dossier not in fault.text

    world.ai.jobs.clear()
    third = world.round(NIGHT + timedelta(minutes=10))
    assert third.end is END.DISABLED and world.ai.jobs == []

    with caplog.at_level(logging.INFO, logger="vbkb"):
        output = ai_round.ai_reenable(world.location.config)
    assert output.possible and world.entry(3301).header.dossier in output.text
    (line,) = [r.getMessage() for r in caplog.records if "Switched back" in r.getMessage()]
    assert line == "[AI] Switched back on by hand."
    assert TRIGGER.AI_FROM not in world.open()
    world.ai.behavior = None
    fourth = world.round(NIGHT + timedelta(minutes=15))
    assert fourth.end is END.FINISHED
    assert all(world.filled(n) for n in (3301, 3302, 3303))
    assert not world.filled(3300)  # failed twice, until something changes


def test_ai_reenable_without_shutdown(world):
    world.case(3301)
    output = ai_round.ai_reenable(world.location.config)
    assert output.possible and "nicht abgeschaltet" in output.text


# --- Giving up ---------------------------------------------------------------------------------


def test_giving_up_writes_the_reason_into_the_dossier(world):
    """After the first failure nothing is in the dossier, after the second the line "Nicht
    möglich: Akte am … zweimal nicht aufbereitet — …"; without a request no notice."""
    world.case(3301)
    world.ai.behavior = _error(domain.AiErrorType.JOB)

    world.round(NIGHT)
    assert world.edit(3301) is None
    world.round(NIGHT + timedelta(minutes=5))

    line = world.edit(3301)
    assert line.startswith("Nicht möglich: Akte am 23.11. zweimal nicht aufbereitet — ")
    assert "die KI-Sitzung ist mit einem Fehler abgebrochen" in line
    assert world.notice(3301) is None


def test_requested_give_up_reports_and_a_successful_session_removes_it(world):
    """If the dossier session of a request fails for the
    first time, it stays pending ("wartet"); the second time the window reports
    "Akte … nicht möglich" with the dossier's line and the pointer to the
    administrator, the request is acknowledged. A new request gives two new
    attempts; if the session succeeds, the line is gone."""
    world.case(3301)
    world.request(3301)
    world.ai.behavior = _error(domain.AiErrorType.JOB)

    world.round(DAY)
    assert world.located() == ["3301"]
    assert "wartet" in world.title(3301)

    world.round(DAY + timedelta(minutes=5))
    notice = world.notice(3301)
    assert notice["titel"] == "Akte 3301 nicht möglich"
    assert "die KI-Sitzung ist mit einem Fehler abgebrochen" in notice["text"]
    assert "Administrator" in notice["text"] and "VectorBrain" not in notice["text"]
    assert world.located() == []
    line = world.edit(3301).strip()
    assert line in notice["text"]

    # The new request names the folder: Two requests with the same file name are held by the
    # read-in as one.
    world.ai.behavior = None
    world.request("3301_Halle")
    world.round(DAY + timedelta(minutes=10))
    assert world.title("3301_Halle") == "Akte 3301_Halle ist aufbereitet"
    assert world.edit(3301) is None


def test_dossier_not_writable_does_not_stop_giving_up(world, monkeypatch):
    """If the line cannot be written into the dossier (disk full), the notice
    still comes, and the request is acknowledged."""
    world.case(3301)
    world.request(3301)
    world.ai.behavior = _error(domain.AiErrorType.JOB)
    world.round(DAY)
    places.feed(
        monkeypatch,
        "vbkb.tasks.dossier_publish.change",
        error=places.disk_full(),
        permanent=True,
    )

    round_ = world.round(DAY + timedelta(minutes=5))

    assert round_.end is END.FINISHED
    notice = world.notice(3301)
    assert notice["titel"] == "Akte 3301 nicht möglich"
    assert "die KI-Sitzung ist mit einem Fehler abgebrochen" in notice["text"]
    assert world.located() == []
    assert world.edit(3301) is None


# --- Sequence of a request ---------------------------------------------------------------------


@dataclasses.dataclass
class _Walk:
    """Stand-in for the tasks documents and key facts: writes an attempt with the given
    result and remembers the notice that is in the window meanwhile."""

    world: World
    results: dict[domain.AiStep, list[domain.Result]]
    seen: list[tuple[domain.AiStep, str]] = dataclasses.field(default_factory=list)

    def attempt(self, book, item, run: str) -> domain.Result:
        self.seen.append((item.step, self.world.title(3301)))
        result = self.results[item.step].pop(0)
        attempt = ledger.attempt_begin(
            book,
            kind=domain.AttemptType.AI,
            dossier_id=item.dossier_id,
            run=run,
            unit=domain.AttemptAi(step=item.step, inputs=item.inputs),
        )
        ledger.attempt_finish(book, attempt.id, result, None if result is RESULT.OK else "x")
        return result

    def documents(self, round_, book, connector, item, *, run, names, values, switch):
        result = self.attempt(book, item, run)
        return document_ai.Result(error=None if result is RESULT.OK else "broken")

    def key_facts(self, round_, book, connector, item, *, run, names, values):
        return key_facts.SessionEnd(result=self.attempt(book, item, run))


def _sequence_world(tmp_path, monkeypatch, results) -> tuple[World, _Walk]:
    world = _world(tmp_path, monkeypatch, dossier={"page": [*PAGE, KEY_FACTS]})
    walk = _Walk(world, results)
    monkeypatch.setattr(document_ai, "execute", walk.documents)
    monkeypatch.setattr(key_facts, "execute", walk.key_facts)
    world.case(3301)
    world.request(3301)
    return world, walk


def test_request_done_only_after_last_item(tmp_path, monkeypatch):
    """Sequence documents, key facts, initial fill; the documents fail. The earlier items
    only report "läuft", do not acknowledge and do not stop the sequence; "aufbereitet"
    comes after the last item, the basis is in the dossier."""
    world, walk = _sequence_world(
        tmp_path,
        monkeypatch,
        {STEP.DOCUMENTS: [RESULT.ERROR], STEP.KEY_FACTS: [RESULT.OK]},
    )
    last = []
    world.ai.on_start = lambda: last.append((world.title(3301), world.located()))

    round_ = world.round(DAY)

    assert [s for s, _ in walk.seen] == [STEP.DOCUMENTS, STEP.KEY_FACTS]
    assert all("läuft" in title for _, title in walk.seen)
    assert last == [(last[0][0], ["3301"])] and "läuft" in last[0][0]
    assert [b.step for b in round_.edit] == [
        STEP.DOCUMENTS,
        STEP.KEY_FACTS,
        STEP.INITIAL_FILL,
    ]
    assert world.title(3301) == "Akte 3301 ist aufbereitet"
    assert world.located() == []
    assert len(world.state(3301)["base"]) == 1


def test_failed_last_item_is_not_done(tmp_path, monkeypatch):
    """Documents and key facts go well, the initial fill fails for the first time:
    nothing is done, the request is pending, the window shows "wartet"."""
    world, _ = _sequence_world(
        tmp_path,
        monkeypatch,
        {STEP.DOCUMENTS: [RESULT.OK], STEP.KEY_FACTS: [RESULT.OK]},
    )
    world.ai.behavior = _error(domain.AiErrorType.JOB)

    world.round(DAY)

    assert world.located() == ["3301"]
    assert "wartet" in world.title(3301)


@pytest.mark.parametrize("step", [STEP.DOCUMENTS, STEP.KEY_FACTS])
def test_earlier_item_failed_twice_ends_not_possible(tmp_path, monkeypatch, step):
    """An earlier item of the sequence fails twice in the second round: the sequence
    goes on, the last item succeeds — but the request ends "nicht möglich" (with reason) in the
    same run, never "ist aufbereitet"."""
    other = STEP.KEY_FACTS if step is STEP.DOCUMENTS else STEP.DOCUMENTS
    world, walk = _sequence_world(
        tmp_path,
        monkeypatch,
        {step: [RESULT.ERROR, RESULT.ERROR], other: [RESULT.OK, RESULT.OK]},
    )
    world.ai.behavior = _error(domain.AiErrorType.JOB)
    world.round(DAY)
    assert "nicht möglich" not in world.title(3301)
    assert world.located() == ["3301"]

    world.ai.behavior = None
    world.round(DAY + timedelta(minutes=5))

    assert [s for s, _ in walk.seen].count(step) == 2
    assert "nicht möglich" in world.title(3301)
    assert world.notice(3301)["text"]
    assert world.located() == []


# --- Ledger lost -------------------------------------------------------------------------------


def test_ledger_deleted_no_duplicate_work(world):
    """If the ledger is lost, no dossier that was initially filled is filled again
    — the state of the dossier governs."""
    world.case(3301)
    world.round(NIGHT)
    assert world.filled(3301)
    ledger.close(world.book())
    (world.location.log_folder / ledger.FILE_NAME).unlink()
    world.ai.jobs.clear()

    round_ = world.round(NIGHT + timedelta(minutes=5))

    assert round_.end is END.FINISHED and round_.edit == ()
    assert world.ai.jobs == []


# --- Parties right after the initial fill ------------------------------------------------------


def test_parties_asked_right_after_initial_fill(world, monkeypatch):
    """After a successful initial fill the
    round asks for the parties of the same dossier right away, in the same category."""
    world.case(3301)
    world.request(3301)
    question = places.with_write(monkeypatch, "vbkb.tasks.parties_ai.after_dossier_session")

    world.round(DAY)

    [call] = question.calls
    item = call.args[3]
    assert item.dossier_id == world.dossier_id(3301)
    assert item.step is STEP.INITIAL_FILL and item.category is CATEGORY.REQUEST
    assert call.args[4] is RESULT.OK
    switch = ai_round.features(world.setting).switch
    assert call.kwargs["switch"] == switch
    assert switch.keywords and not switch.facts  # deep scan on by default, test page without facts
    assert call.kwargs["values"] == _parties_default_german()


def _parties_default_german() -> parties_ai.Values:
    """The default of the parties in `de` (the test environment): fields of the task, captions
    from the German language file (Punkt 12)."""
    captions = [f["caption"] for f in wording_de.DEFAULTS["features.parties.fields"]]
    fields = tuple(
        dataclasses.replace(field, caption=caption)
        for field, caption in zip(parties_ai.DEFAULT.fields, captions, strict=True)
    )
    return dataclasses.replace(parties_ai.DEFAULT, fields=fields)


FIELDS_OF_COMPANY = [
    {"name": "role", "type": "values", "value_list": "roles", "caption": "Funktion"},
    {"name": "company", "type": "text", "instruction": "Name.", "caption": "Name"},
    {"name": "location", "type": "text"},
]


def test_features_with_the_values_of_the_config(tmp_path, monkeypatch):
    """The round gives the parties template, word for the case and
    fields from the config; due date and key facts get the same rules. Without a setting the
    defaults of the tasks remain; those that depend on the language come from the language file
    (the test environment runs in `de`)."""
    default = _world(tmp_path / "default", monkeypatch)
    built = ai_round.features(default.setting)
    assert built.value_parties == _parties_default_german()
    german = wording_de.DEFAULTS
    rules = facts_list.Rules(
        own_roles=tuple(german["features.facts.own_roles"]),
        legal_forms=tuple(german["features.facts.legal_forms"]),
        without_fingerprint=tuple(german["features.facts.without_fingerprint"]),
    )
    assert built.value_key_facts == dataclasses.replace(key_facts.DEFAULT, rules=rules)
    assert built.switch.rules == built.value_key_facts.rules

    parties = {"template": "{tag}-liste.md", "case_genitive": "Auftrags"}
    world = _world(
        tmp_path / "company",
        monkeypatch,
        features={"parties": {**parties, "fields": FIELDS_OF_COMPANY}},
    )
    values = ai_round.features(world.setting).value_parties
    assert (values.template, values.case) == ("{tag}-liste.md", "Auftrags")
    assert [(f.name, f.type, f.value_list, f.caption) for f in values.fields] == [
        ("role", "values", "roles", "Funktion"),
        ("company", "text", "", "Name"),
        ("location", "text", "", ""),
    ]
    assert all(isinstance(f, page_shape.Field) for f in values.fields)
    assert values.fields[1].instruction == "Name."


def test_rules_of_the_facts_from_the_config(tmp_path, monkeypatch):
    """The rules of the facts list come from `features.facts.*` and go
    right on to due date and key facts; an empty list of terms allows all."""
    world = _world(
        tmp_path / "company",
        monkeypatch,
        features={
            "facts": {
                "roles": ["Auftraggeber", "eigene Firma"],
                "own_roles": ["eigene Firma"],
                "similar": 0.9,
                "without_fingerprint": [],
            }
        },
    )
    built = ai_round.features(world.setting)
    rules = built.value_key_facts.rules
    assert rules.roles == ("Auftraggeber", "eigene Firma")
    assert rules.appointment_types is None
    assert rules.similar == 0.9
    assert rules.without_fingerprint == ()
    assert built.switch.rules == rules


def test_facts_values_from_the_config(tmp_path, monkeypatch):
    """Hints, word for the case, reference and the allowed terms from
    `features.facts.*` go to the reading of the facts and to the key facts; job and facts
    list calculate with the same terms. Without an entry the defaults remain; keywords, month
    names and types for the total from the language file (the test environment runs in `de`)."""
    default = ai_round.features(_world(tmp_path / "default", monkeypatch).setting)
    german = wording_de.DEFAULTS
    assert default.value_documents == document_ai.Values(
        location=default.value_documents.location,
        keywords=tuple(german["features.facts.keywords"]),
        months=tuple(german["features.facts.months"]),
        total_from=tuple(german["features.facts.total_from"]),
        date_patterns=tuple(german["features.facts.date_patterns"]),
    )

    world = _world(
        tmp_path / "company",
        monkeypatch,
        features={
            "facts": {
                "hints": ["Nur unterschriebene Fassungen zählen."],
                "case": "Auftrags",
                "reference": "Auftragsnummer",
                "appointment_types": ["Abgabe", "Lieferung"],
            }
        },
    )
    built = ai_round.features(world.setting)
    documents = built.value_documents
    assert documents.hints == ("Nur unterschriebene Fassungen zählen.",)
    assert (documents.case, documents.reference) == ("Auftrags", "Auftragsnummer")
    assert documents.lists.appointment_types == ("Abgabe", "Lieferung")
    assert documents.lists.roles is None
    assert documents.lists.appointment_types == built.value_key_facts.rules.appointment_types
    assert built.switch.facts_value == documents.facts_value()
    reason = built.value_key_facts
    assert reason.hints == ("Nur unterschriebene Fassungen zählen.",)
    assert reason.case == "Auftrags"


def test_parties_run_in_the_run(tmp_path, monkeypatch):
    """With `features.parties.enabled` and a template the read-in
    looks for the occurrences, and right after the initial fill the round writes the parties
    — without a test passing values."""
    template = tmp_path / "Vorlage Beteiligte.md"
    template.write_text("| Rolle | Firma |\n", encoding="utf-8")
    world = _world(
        tmp_path / "world",
        monkeypatch,
        features={
            "notices": {"enabled": True},
            "parties": {"enabled": True, "template": str(template)},
        },
        # German roles, set explicitly (the default in the registry is English).
        dossier={"value_lists": [{"name": "roles", "values": ["Auftraggeber", "Auftraggeber"]}]},
    )
    world.location.case_create(
        "Projekt",
        "3301_Halle",
        {"Vertrag 3301.txt": "Vertrag 3301.\nMuster GmbH\nHauptstraße 1\n12345 Musterstadt\n"},
        time=CHANGE,
    )
    assert run_module.case(world.location.config, "3301").outcome is run_module.Outcome.WAS_READ
    dossier_id = world.dossier_id(3301)
    assert manifest.read(world.start.work_dir, dossier_id).occurrences.occurrences
    answer = {"parties": [{"role": ["Auftraggeber"], "company": "Muster GmbH"}]}

    def parties(job: domain.AiJob) -> domain.AiAnswer | None:
        if job.task_type != "parties":
            return None
        assert "| Rolle | Firma |" in job.text and "12345 Musterstadt" in job.text
        return domain.AiAnswer(text=json.dumps(answer))

    world.ai.behavior = parties
    world.request(3301)

    round_ = world.round(DAY)

    assert _short(round_) == [
        (dossier_id, STEP.INITIAL_FILL, RESULT.OK),
        (dossier_id, STEP.PARTIES, RESULT.OK),
    ]
    assert world.state(3301)["parties_base"]
    page = (world.dossier(3301) / dossier_sheets.PARTIES).read_text(encoding="utf-8")
    assert "## Auftraggeber" in page and "Muster GmbH" in page
    assert world.title(3301) == "Akte 3301 ist aufbereitet"


# --- Errors in the round -----------------------------------------------------------------------


def test_oserror_counts_as_failure_and_costs_only_the_item(world, caplog):
    """An exception from the work ("network gone")
    is a failure and counts; the round goes on with the next item."""
    world.case(3301)
    world.case(3302)
    first = []

    def behavior(job):
        if not first:
            first.append(1)
            raise OSError("Netz weg")
        return None

    world.ai.behavior = behavior
    with caplog.at_level(logging.ERROR, logger="vbkb"):
        round_ = world.round(NIGHT)

    assert round_.end is END.FINISHED
    assert sorted(v.result for v in world.attempts()) == sorted([RESULT.ERROR, RESULT.OK])
    assert "Netz weg" in caplog.text


def test_unreadable_ledger_ends_the_round_loudly(world, monkeypatch, caplog):
    """An access error counts as a failure, second part: an unreadable ledger ends the
    round with a line in the log."""
    world.case(3301)
    places.feed(monkeypatch, "vbkb.tasks.task_list.still_open", error=ledger.NotReadable("broken"))
    with caplog.at_level(logging.ERROR, logger="vbkb"):
        round_ = world.round(NIGHT)

    assert round_.end is END.FAILED and "broken" in round_.reason
    assert "Round failed" in caplog.text
    assert world.ai.jobs == []


def test_exception_in_round_does_not_end_the_loop(world, monkeypatch):
    """An exception ends only the round;
    the next one runs after the tick (in steps of `times.daemon_s`)."""
    world.case(3301)
    places.feed(monkeypatch, "vbkb.tasks.start_check.check", error=RuntimeError("broken"), on=1)
    try:
        result = ai_round.launch(world.location.config, load=world.ai.load, rounds=2)
    finally:
        log.setup()

    assert [r.end for r in result.rounds] == [END.FAILED, END.FINISHED]
    assert world.fake_clock.pauses == [60] * 5
    assert not locks.occupied(ai_round.lock_file(world.location.work_dir))


def test_startup_check_without_volumes(world, caplog):
    """Missing volumes do not stop the AI; if
    the memory is missing, the round ends quietly, without a fault."""
    world.case(3301)
    for kind in world.location.types:
        volume = world.location.volume(kind)
        volume.rename(volume.with_name(volume.name + "_rel_path"))
    assert world.round(NIGHT).end is END.FINISHED
    assert world.filled(3301)

    world.location.memory.rename(world.location.memory.with_name("rel_path"))
    with caplog.at_level(logging.INFO, logger="vbkb"):
        quiet = world.round(NIGHT + timedelta(minutes=5))
    assert quiet.end is END.QUIET
    assert world.open() == {}
    assert "[AI] Start check failed (" in caplog.text and "round ends quietly" in caplog.text
    assert "Gedächtnis" not in caplog.text
    assert "[AI] Round over: quiet (0 items)." in caplog.text


# --- Awake: per round and per step of the pause --------------------------------------------------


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


def _loop(world: World, monkeypatch, rounds: int = 2, hook=None) -> Holds:
    """Runs the AI process for `rounds` rounds with the recording hold; `hook(number)` runs before
    every sleep with its number."""
    holds = Holds()
    monkeypatch.setattr(processes, "awake_held", holds.held)
    run_round = ai_round.run_round

    def round_(*arguments):
        holds.at_round.append(holds.depth)
        return run_round(*arguments)

    sleep = clock.sleep

    def pause(seconds: float) -> None:
        holds.at_sleep.append(holds.depth)
        if hook is not None:
            hook(len(holds.at_sleep))
        sleep(seconds)

    monkeypatch.setattr(ai_round, "run_round", round_)
    monkeypatch.setattr(clock, "sleep", pause)
    try:
        ai_round.launch(world.location.config, load=world.ai.load, rounds=rounds)
    finally:
        log.setup()
    return holds


def _energy_saving(world: World, on: bool = True) -> None:
    world.location.config_change({"times": {"rest_days": list(range(7)) if on else [5, 6]}})


def test_ai_process_continuous_operation_holds_once(world, monkeypatch):
    """Continuous operation: the hold is taken once over rounds and every step of the pause and
    released only at the end."""
    holds = _loop(world, monkeypatch, rounds=3)

    assert holds.events == ["take", "release"]
    assert holds.at_round == [1, 1, 1]
    assert holds.at_sleep == [1] * 10
    assert world.fake_clock.pauses == [60] * 10


def test_ai_process_energy_saving_holds_only_the_first_round(world, monkeypatch):
    """Energy saving mode: the first round after the start is held, pause and next round are
    not — the AI process has no afterglow (the service keeps it)."""
    _energy_saving(world)

    holds = _loop(world, monkeypatch)

    assert holds.at_round == [1, 0]
    assert holds.at_sleep == [0] * 5
    assert holds.depth == 0


def test_ai_process_waking_ends_the_pause(world, monkeypatch, caplog):
    """The wall clock jumps an hour within one step: the pause ends, the next round follows at
    once and is held."""
    _energy_saving(world)

    def asleep(number: int) -> None:
        if number == 2:
            world.fake_clock.before_places(timedelta(hours=1))

    with caplog.at_level(logging.INFO, logger="vbkb"):
        holds = _loop(world, monkeypatch, hook=asleep)

    assert world.fake_clock.pauses == [60, 60]
    assert holds.at_round == [1, 1]
    assert "Machine woke after" in caplog.text


def test_ai_process_switching_the_mode_works_from_the_next_step(world, monkeypatch):
    """Switched to continuous operation during the pause: held from the next step on."""
    _energy_saving(world)

    def switch(number: int) -> None:
        if number == 2:
            _energy_saving(world, on=False)

    holds = _loop(world, monkeypatch, hook=switch)

    assert holds.at_sleep == [0, 0, 1, 1, 1]
    assert holds.at_round == [1, 1]


def test_ai_process_waking_within_the_pause(world, monkeypatch, caplog):
    """The wall clock jumps an hour within one step of a long pause (three hours): the pause
    ends at once, before its end, the next round follows and is held."""
    _energy_saving(world)
    world.location.config_change({"times": {"tick_s": 3 * 3600}})

    def asleep(number: int) -> None:
        if number == 2:
            world.fake_clock.before_places(timedelta(hours=1))

    with caplog.at_level(logging.INFO, logger="vbkb"):
        holds = _loop(world, monkeypatch, hook=asleep)

    assert world.fake_clock.pauses == [60, 60]
    assert holds.at_round == [1, 1]
    assert "Machine woke after" in caplog.text


def _recorded(monkeypatch) -> Holds:
    holds = Holds()
    monkeypatch.setattr(processes, "awake_held", holds.held)
    return holds


def test_round_with_items_holds_over_the_items(world, monkeypatch):
    """A round with work holds the machine awake over its items (the AI runs held) and
    releases it at the end."""
    world.case(3301)
    world.request(3301)
    holds = _recorded(monkeypatch)
    during: list[int] = []
    world.ai.on_start = lambda: during.append(holds.depth)

    round_ = world.round(DAY)

    assert round_.end is END.FINISHED
    assert during and set(during) == {1}
    assert holds.events == ["take", "release"]


def test_round_without_items_does_not_hold(world, monkeypatch):
    """Nothing to do: the round does not hold the machine awake."""
    holds = _recorded(monkeypatch)

    round_ = world.round(DAY)

    assert round_.end is END.FINISHED
    assert holds.events == []


def test_round_releases_the_hold_after_an_error(world, monkeypatch):
    """An unreadable ledger in the middle of the items ends the round; the hold is released."""
    world.case(3301)
    world.case(3302)
    places.feed(
        monkeypatch, "vbkb.tasks.task_list.still_open", error=ledger.NotReadable("broken"), on=2
    )
    holds = _recorded(monkeypatch)

    round_ = world.round(NIGHT)

    assert round_.end is END.FAILED
    assert holds.events == ["take", "release"]
    assert holds.depth == 0


def test_round_whose_first_item_is_locked_does_not_hold(tmp_path, monkeypatch):
    """Energy saving mode, legacy refused by the quota and locked in the process: the next round
    finds only locked legacy items and does not hold at all (holding would reset the idle timer
    of the system every round, the machine would never sleep)."""
    world = _world(tmp_path, monkeypatch, ai={"legacy_prepare": True})
    _energy_saving(world)
    world.case(3301, time_=DORMANT)
    world.ai.release = lambda category: domain.AiRelease(
        allowed=category is not CATEGORY.LEGACY, reason="Woche verbraucht"
    )
    first = world.round(NIGHT)
    assert first.end is END.WAIT and first.category is CATEGORY.LEGACY
    holds = _recorded(monkeypatch)

    again = world.round(NIGHT + timedelta(minutes=5))

    assert again.end is END.WAIT and again.category is CATEGORY.LEGACY
    assert holds.events == []


def test_round_whose_items_are_done_does_not_hold(world, monkeypatch):
    """The fresh check finds the item already done: no work, no hold."""
    world.case(3301)
    monkeypatch.setattr("vbkb.tasks.task_list.still_open", lambda *arguments, **more: None)
    holds = _recorded(monkeypatch)

    round_ = world.round(NIGHT)

    assert round_.end is END.FINISHED
    assert holds.events == []


def test_ai_process_wake_time_passed_in_the_pause(world, monkeypatch, caplog):
    """Energy saving mode, keeping awake works: the planned wake time 12:00 passes in the pause of
    the AI process; the pause ends there and the next round is held."""
    monkeypatch.setattr(processes, "awake_effective", lambda: True)
    world.fake_clock.places(DAY + timedelta(hours=1, minutes=58))
    _energy_saving(world)

    with caplog.at_level(logging.INFO, logger="vbkb"):
        holds = _loop(world, monkeypatch)

    assert holds.at_round == [1, 1]
    assert world.fake_clock.pauses == [60, 60]
    assert "Planned wake time 2026-11-23T12:00:00 passed" in caplog.text


def test_ai_process_failed_hold_is_a_warning(world, monkeypatch, caplog):
    """`SetThreadExecutionState` fails on taking the hold: a warning, the process goes on with
    its rounds."""

    @contextlib.contextmanager
    def failing() -> Iterator[None]:
        raise OSError(87, "the parameter is incorrect")
        yield

    monkeypatch.setattr(processes, "awake_held", failing)
    with caplog.at_level(logging.INFO, logger="vbkb"):
        try:
            result = ai_round.launch(world.location.config, load=world.ai.load, rounds=2)
        finally:
            log.setup()

    assert len(result.rounds) == 2
    assert "Keeping the machine awake failed" in caplog.text


# --- Command `vbkb ai-run` ----------------------------------------------------------------------


def _example(world: World) -> None:
    world.location.config_change({"ai": {"connector": connector_example.NAME}})


def _ai_run(world: World, *arguments: str) -> int:
    try:
        with connector_example.mounted():
            return cli.main(["ai-run", *arguments, "--config", str(world.location.config)])
    finally:
        log.setup()


def test_ai_run_is_in_the_command_table(capsys, monkeypatch):
    """Every command has a start part, and every start part sets up the log."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    command = cli.COMMANDS["ai-run"]
    assert callable(command.target) and isinstance(command.preamble, tuple) and command.help
    places.trap(monkeypatch, "vbkb.flows.ai_round.launch")
    assert cli.main(["ai-run", "--help"]) == 0
    assert capsys.readouterr().out.startswith("usage: vbkb ai-run ")
    cli.main([])
    assert "  ai-run  " in capsys.readouterr().out
    places.trap(monkeypatch, "vbkb.base.log.setup")
    with pytest.raises(places.TrapReachable):
        cli.main(["ai-run", "--help"])


def test_second_process_does_not_start(world, capsys, monkeypatch):
    """If an AI process is already running, a second one (also with `--once`) ends at once
    with 0 and "läuft bereits", without a round; if the lock is free, `--once` makes exactly
    one round."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    world.case(3301)
    _example(world)
    lock = locks.take(ai_round.lock_file(world.location.work_dir))
    try:
        assert _ai_run(world, "--once") == 0
        assert _ai_run(world) == 0
    finally:
        locks.release(lock)
    assert capsys.readouterr().out.count("läuft bereits") == 2
    assert world.attempts() == []

    rounds = places.with_write(monkeypatch, "vbkb.flows.ai_round.run_round")
    assert _ai_run(world, "--once") == 0
    assert len(rounds.calls) == 1
    assert "nach 1 Runden" in capsys.readouterr().out


def test_quota_report_in_the_ai_process(world, capsys, monkeypatch):
    """`vbkb ai-run --quota-report` prints the report with forecast ("KI-Kontingent — Stand",
    "Altbestand:"), without a round and without writing anything; below it the display of the
    quota calculator. `vbkb run` and `vbkb ingest` do not know the switch."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    world.case(3301)
    _example(world)
    places.trap(monkeypatch, "vbkb.flows.ai_round.run_round")
    beforehand = sorted(p.relative_to(world.location.root) for p in world.location.root.rglob("*"))

    assert _ai_run(world, "--quota-report") == 0

    text = capsys.readouterr().out
    assert "KI-Kontingent — Stand" in text and "Altbestand:" in text
    assert "KI-Anschluss: example" in text
    assert quota_example.DISPLAY in text
    afterwards = sorted(p.relative_to(world.location.root) for p in world.location.root.rglob("*"))
    assert afterwards == beforehand
    assert cli.main(["ingest", "--quota-report"]) == 2
    assert cli.main(["run", "--quota-report"]) == 2


def test_quota_report_names_given_up_dossiers(world):
    """Before giving up it says "Aufgegebene Akten: keine", afterwards the dossier given up
    with its line, not the other one."""
    world.case(3301)
    world.case(3302)
    report = ai_round.quota_report(world.location.config, load=world.ai.load)
    assert "Aufgegebene Akten: keine" in report.text

    world.ai.behavior = lambda a: (
        domain.AiAnswer(error_type=domain.AiErrorType.JOB, reason="x")
        if world.dossier_id(3301) == ai_ledger.run_end(world.location.work_dir)[0].dossier_id
        else None
    )
    world.round(NIGHT)
    world.round(NIGHT + timedelta(minutes=5))

    text = ai_round.quota_report(world.location.config, load=world.ai.load).text
    name = world.entry(3301).header.dossier
    line = world.edit(3301).strip()
    assert "Aufgegebene Akten: keine" not in text
    assert f"- {name}: {line}" in text
    assert world.entry(3302).header.dossier not in text


def test_quota_report_backlog_and_forecast(tmp_path, monkeypatch):
    """Core part: "Altbestand:" with the number of filled and open
    dormant dossiers and "fertig in etwa" from the successful initial fills of the
    last days; without a connector "KI abgeschaltet"."""
    world = _world(tmp_path, monkeypatch, ai={"legacy_prepare": True})
    for number in (3301, 3302, 3303):
        world.case(number, time_=DORMANT)
    allowed = []

    def a_dossier(category: domain.AiCategory) -> domain.AiRelease:
        if category is CATEGORY.LEGACY:
            allowed.append(category)
            if len(allowed) > 1:
                return domain.AiRelease(allowed=False, reason="Woche verbraucht")
        return domain.AiRelease(allowed=True)

    world.ai.release = a_dossier
    round_ = world.round(NIGHT)
    assert round_.end is END.WAIT and round_.category is CATEGORY.LEGACY

    text = ai_round.quota_report(world.location.config, load=world.ai.load).text
    assert "Altbestand: 1 befüllt, 2 offen; fertig in etwa 14 Tagen" in text
    without = ai_round.quota_report(world.location.config, load=lambda name: None).text
    assert "KI-Anschluss: keiner — KI abgeschaltet" in without


def test_quota_report_english(world):
    """With `language: en` the report comes in English, the date as an ISO date."""
    world.case(3301)
    world.location.config_change({"language": "en"})

    text = ai_round.quota_report(world.location.config, load=lambda name: None).text

    assert text.startswith("AI quota — as of 2026-11-23 10:00")
    assert "AI connector: none — AI switched off" in text
    assert "Legacy stock:" in text and "Abandoned dossiers: none" in text
    assert "KI" not in text


@pytest.mark.parametrize("language", ["de", "en"])
def test_not_possible_round_trip(world, language):
    """After failing twice the line "Nicht möglich:" stands in the dossier in the
    prefix of the configured language; the next round reads it: the dossier counts
    as given up (report) and the notice carries the wording "zweimal nicht
    geschafft" or the catalog text of the language."""
    prefix = {"de": "Nicht möglich:", "en": "Not possible:"}[language]
    expected = {"de": "zweimal nicht geschafft", "en": "failed to prepare the dossier twice"}
    world.location.config_change({"language": language})
    world.case(3301)
    world.request(3301)
    world.ai.behavior = _error(domain.AiErrorType.JOB)

    world.round(DAY)
    assert world.edit(3301) is None
    world.round(DAY + timedelta(minutes=5))

    line = world.edit(3301).strip()
    assert line.startswith(prefix + " ")
    other = {"de": "Not possible:", "en": "Nicht möglich:"}[language]
    assert other not in line

    # Next round: reads the line; the report shows the given-up dossier.
    world.ai.jobs.clear()
    world.round(DAY + timedelta(minutes=10))
    text = ai_round.quota_report(world.location.config, load=world.ai.load).text
    name = world.entry(3301).header.dossier
    assert f"- {name}: {line}" in text

    notice = world.notice(3301)
    assert expected[language] in notice["text"]
    assert line in notice["text"]


def test_ai_run_ai_reenable_on_the_command_line(world, capsys, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    world.case(3301)
    assert _ai_run(world, "--ai-reenable") == 0
    assert "nicht abgeschaltet" in capsys.readouterr().out
    assert _ai_run(world, "--once", "--quota-report") == 2
