"""Tests for `flows.ai_round`: the AI process, round after round.

Cases of the AI round, the AI commands and the quota cases that concern the round. Cases lie on the
volume and are really read in, dossier requests are served by the service as in operation. The AI is
a test connector that answers a dossier session in lines; yes or no and the display
come from the test quota calculator (`tests.quota_example`, chosen via `ai.quota`); what the tasks
themselves check is covered in their tests.
"""

import contextlib
import dataclasses
import json
import logging
import re
import sys
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests import connector_example, quota_example
from tests.environment import locations as test_locations
from tests.environment import places, playback
from tests.environment.fake_clock import FakeClock
from vbkb import cli, domain
from vbkb.base import checksum, clock, locks, log, processes
from vbkb.config import locations, page_shape, registry, settings
from vbkb.flows import ai_round, quota_report, requests
from vbkb.flows import run as run_module
from vbkb.render import ai_jobs
from vbkb.render.wording import de as wording_de
from vbkb.rules import facts_list, fault_state, findings, word_places
from vbkb.storage import (
    ai_cache,
    ai_ledger,
    dossier_parts,
    dossier_sheets,
    inbox,
    ledger,
    manifest,
    notice_folder,
    text_cache,
    working_copy,
)
from vbkb.tasks import (
    ai_features,
    document_ai,
    document_errors,
    dossier_assignment,
    dossier_publish,
    dossier_session,
    faults,
    feedback,
    key_facts,
    parties_ai,
    task_list,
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
PROCESSING = {
    "title": "Bearbeitung durch den Scan-Rechner",
    "source": "script",
    "script": "edit",
}
PARTS = "=== key_figures\nlocation: Nord\n=== header\n=== end"


# --- The AI of the test ------------------------------------------------------------------------


@dataclasses.dataclass
class Ai:
    """A test connector: answers a dossier session with the parts (`PARTS`); `behavior` can give
    a different answer per job (`None` = as usual). Its `may_launch` — yes, or no after
    `release` — is that of the test quota calculator (`calculator`), which the
    module directory composes with the connector."""

    work_dir: Path
    jobs: list[domain.AiJob] = dataclasses.field(default_factory=list)
    question: list[domain.AiCategory] = dataclasses.field(default_factory=list)
    task_types: list[str | None] = dataclasses.field(default_factory=list)  # asked with
    release: Callable[[domain.AiCategory], domain.AiRelease] | None = None
    behavior: Callable[[domain.AiJob], domain.AiAnswer | None] | None = None
    on_start: Callable[[], None] | None = None

    def may_launch(self, _state, category, _size, task_type) -> domain.AiRelease:
        self.question.append(category)
        self.task_types.append(task_type)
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
        assert working_copy.folder(self.work_dir, session.dossier_id).is_dir()
        return domain.AiAnswer(text=PARTS)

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

    def case(
        self,
        number: int,
        *,
        time_: datetime = CHANGE,
        ingest: bool = True,
        keywords: bool = True,
    ) -> None:
        """`keywords`: those of its document are already stored, so no documents step is due."""
        text = f"Vertrag {number} über die Lieferung.\n"
        self.location.case_create(
            "Projekt", f"{number}_Halle", {f"Vertrag {number}.txt": text}, time=time_
        )
        if keywords:
            total = checksum.from_bytes(text.encode())
            ai_cache.keywords_save(self.book(), checksum=total, keywords=["Lieferung"], model="m")
        if ingest:
            result = run_module.case(self.location.config, str(number))
            assert result.outcome is run_module.Outcome.WAS_READ, result.notice

    def request(self, number: int | str) -> None:
        """A dossier request, served as by the service: read in, "wartet"."""
        folder = self.inbox / inbox.DOSSIER_FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        content = {"case": str(number), "computer": "PC-01", "type": "hub", "identifier": WORKPLACE}
        (folder / f"{number}.json").write_text(json.dumps(content), encoding="utf-8")
        requests.serve(self.setting, DOSSIER)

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

    def errors(self, number: int) -> str | None:
        return dossier_parts.read(self.dossier(number)).errors

    def pages(self, number: int) -> tuple[str, str]:
        """The case page and its web page."""
        folder = self.dossier(number)
        return tuple(
            (folder / name).read_text(encoding="utf-8")
            for name in (dossier_sheets.PAGE, dossier_sheets.WEB_PAGE)
        )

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
    assert world.ai.task_types == [STEP.INITIAL_FILL]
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


def _raise_runtime_error(_settings):
    raise RuntimeError("preset")


@pytest.mark.parametrize(
    ("agents", "number", "usable"),
    [
        (None, 1, True),
        (lambda _: 5, 5, True),
        (lambda _: 70, domain.AGENTS_AT_MOST, True),
        (lambda _: 0, 1, True),
        (lambda _: -3, 1, True),
        (lambda _: "5", 1, False),
        (lambda _: True, 1, False),
        (_raise_runtime_error, 1, False),
    ],
)
def test_agents_number(world, agents, number, usable):
    """The number the quota calculator names, held between 1 and 20; without one, or with one
    that is not usable (and named as such), one agent."""
    assert domain.AGENTS_AT_MOST == 20
    connector = dataclasses.replace(connector_example.CONNECTOR, agents=agents)
    allowed, unusable = ai_round._agents_number(world.setting, connector)
    assert allowed == number
    assert (unusable is None) is usable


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
    assert world.ai.task_types == [None]  # no particular session yet

    world.ai.question.clear()
    world.round(NIGHT + timedelta(minutes=29))
    assert world.ai.question == []
    world.ai.release = None
    further = world.round(NIGHT + timedelta(minutes=31))
    assert further.end is END.FINISHED and len(built.calls) == 1
    assert world.filled(3301)


# --- The time counts before every item -----------------------------------------------------------


def _own_legacy_window(world: World) -> None:
    """Quiet window 22 to 4 o'clock, legacy from 20 to 8 o'clock, legacy cases prepared."""
    world.location.config_change(
        {
            "times": {
                "quiet_window_start": 22,
                "quiet_window_end": 4,
                "legacy_window_start": 20,
                "legacy_window_end": 8,
            },
            "ai": {"legacy_prepare": True},
        }
    )


def _during_first_job(world: World, time_: datetime) -> None:
    """The clock stands at `time_` as soon as the first session runs."""

    def start() -> None:
        if len(world.ai.jobs) == 1:
            world.fake_clock.places(time_)

    world.ai.on_start = start


def test_after_the_quiet_window_no_upkeep_but_legacy(world):
    """The quiet window ends at 4 o'clock during the first session: it is finished, the second
    running case is skipped, the resting one behind it still has its time."""
    _own_legacy_window(world)
    world.case(3301)
    world.case(3302)
    world.case(3303, time_=DORMANT)
    _during_first_job(world, datetime(2026, 11, 24, 4, 1))

    round_ = world.round(datetime(2026, 11, 24, 3, 50))

    assert round_.end is END.FINISHED
    assert len(round_.edit) == 2
    assert world.filled(3301) != world.filled(3302)
    assert world.filled(3303)


def test_after_the_legacy_window_no_legacy(world):
    """Legacy ends with its own window as well, without asking the calculator."""
    _own_legacy_window(world)
    world.case(3301, time_=DORMANT)
    world.case(3302, time_=DORMANT)
    _during_first_job(world, datetime(2026, 11, 24, 8, 1))

    round_ = world.round(datetime(2026, 11, 24, 7, 50))

    assert round_.end is END.FINISHED
    assert len(round_.edit) == 1


def test_parties_do_not_begin_after_the_quiet_window(world, monkeypatch):
    """The parties after an initial fill are a session of their own: not after the end."""
    world.location.config_change({"times": {"quiet_window_start": 22, "quiet_window_end": 4}})
    world.case(3301)
    asked = []
    monkeypatch.setattr(parties_ai, "after_dossier_session", lambda *a, **m: asked.append(1))
    _during_first_job(world, datetime(2026, 11, 24, 4, 1))

    world.round(datetime(2026, 11, 24, 3, 50))

    assert world.filled(3301)
    assert asked == []


def test_fresh_category_without_time_does_not_run(world, monkeypatch):
    """The fresh check turns a legacy item into upkeep; outside the quiet window it waits."""
    _own_legacy_window(world)
    world.case(3301, time_=DORMANT)
    still_open = task_list.still_open

    def changed(*arguments, **more):
        fresh = still_open(*arguments, **more)
        return dataclasses.replace(fresh, category=CATEGORY.MAINTENANCE)

    monkeypatch.setattr(task_list, "still_open", changed)

    round_ = world.round(datetime(2026, 11, 24, 5, 0))

    assert round_.end is END.FINISHED and round_.edit == ()
    assert world.ai.jobs == []


def _documents_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bundle: int = 1) -> World:
    """A world that reads facts, `bundle` documents per session; the key facts are a stand-in."""
    world = _world(tmp_path, monkeypatch, dossier={"page": [*PAGE, KEY_FACTS, PROCESSING]})
    _own_legacy_window(world)
    features = ai_features.features

    def small(round_):
        built = features(round_)
        values = dataclasses.replace(built.value_documents, bundle_max_documents=bundle)
        return dataclasses.replace(built, value_documents=values)

    monkeypatch.setattr(ai_features, "features", small)
    done = key_facts.SessionEnd(result=RESULT.OK)
    monkeypatch.setattr(key_facts, "execute", lambda *a, **m: done)
    world.ai.behavior = _facts_answer
    return world


def _case_with_documents(world: World, number: int, count: int, time_: datetime = CHANGE) -> None:
    files = {f"Vertrag {n}.txt": f"Vertrag {n} zu {number}.\n" for n in range(count)}
    world.location.case_create("Projekt", f"{number}_Halle", files, time=time_)
    result = run_module.case(world.location.config, str(number))
    assert result.outcome is run_module.Outcome.WAS_READ, result.notice


def _facts_answer(job: domain.AiJob) -> domain.AiAnswer | None:
    if job.task_type != document_ai.TASK_TYPE:
        return None
    return domain.AiAnswer(text=_every_document(job, "Vertrag"))


def _every_document(job: domain.AiJob, document_type: str) -> str:
    """The answer in lines that gives every entry of the job this type and a keyword."""
    numbers = [number for number, _, _ in playback.new_entries(job.text)]
    entry = {"keywords": ["Lieferung"], "document_type": document_type}
    return playback.in_lines(dict.fromkeys(numbers, entry))


def _document_jobs(world: World, number: int) -> list[str]:
    jobs = [a.text for a in world.ai.jobs if a.task_type == document_ai.TASK_TYPE]
    return [text for text in jobs if f" zu {number}." in text]


def test_every_case_read_gets_its_keywords_once(world):
    """Without a deep scan and without facts on the page."""
    world.case(3301, keywords=False)
    world.ai.behavior = lambda job: (
        domain.AiAnswer(text="=== 1\nkeywords: Lieferung\n=== end")
        if job.task_type == document_ai.TASK_TYPE
        else None
    )
    [job] = _night(world, 0)
    assert "## Keywords" in job.text and "## Facts" not in job.text
    index = world.dossier(3301) / dossier_sheets.DOCUMENT_INDEX
    assert "mit Stichwörtern: 1" in index.read_text(encoding="utf-8")
    assert _night(world, 1) == []


def test_after_the_quiet_window_no_further_bundle(tmp_path, monkeypatch):
    """The quiet window ends during the first of three bundles: it is finished and stored, the
    others wait for the next night without a failure, a fault or a lock; legacy goes on."""
    world = _documents_world(tmp_path, monkeypatch)
    _case_with_documents(world, 3301, 3)
    _case_with_documents(world, 3303, 2, DORMANT)
    _during_first_job(world, datetime(2026, 11, 24, 4, 1))

    round_ = world.round(datetime(2026, 11, 24, 3, 50))

    assert len(_document_jobs(world, 3301)) == 1
    assert len(_document_jobs(world, 3303)) == 2 and world.filled(3303)
    assert round_.end is END.FINISHED and round_.worked
    assert world.lock_time == {} and world.open() == {}
    assert not {a.result for a in world.attempts()} & {RESULT.ERROR, RESULT.TIMEOUT}

    assert world.round(datetime(2026, 11, 24, 22, 30)).end is END.FINISHED
    jobs = _document_jobs(world, 3301)
    assert len(jobs) == len(set(jobs)) == 3
    assert world.filled(3301)


def test_after_the_quiet_window_no_second_attempt(tmp_path, monkeypatch):
    """Asking again for what an answer left out is a session of its own: not after the end."""
    world = _documents_world(tmp_path, monkeypatch, bundle=2)
    _case_with_documents(world, 3301, 2)
    world.ai.behavior = lambda job: domain.AiAnswer(text="{}")
    _during_first_job(world, datetime(2026, 11, 24, 4, 1))

    round_ = world.round(datetime(2026, 11, 24, 3, 50))

    assert len(world.ai.jobs) == 1
    assert round_.end is END.FINISHED and not round_.worked

    world.ai.behavior = _facts_answer
    world.round(datetime(2026, 11, 24, 22, 30))
    assert len(_document_jobs(world, 3301)) == 2 and world.filled(3301)


def _night_of_documents(world: World, day: int, *, window_ends: bool) -> list[str]:
    """The documents asked in the night `day`, one per bundle ("0", "1", ...); `window_ends`: the
    quiet window ends during the first session."""
    world.ai.jobs.clear()
    world.ai.on_start = None
    if window_ends:
        _during_first_job(world, datetime(2026, 11, 24, 4, 1) + timedelta(days=day))
    world.round(datetime(2026, 11, 24, 3, 50) + timedelta(days=day))
    return [re.search(r"Vertrag (\d) zu", text)[1] for text in _document_jobs(world, 3301)]


def _fails_for(*numbers: str) -> Callable[[domain.AiJob], domain.AiAnswer | None]:
    """The documents with these numbers get an unusable answer, the others their facts."""

    def behavior(job: domain.AiJob) -> domain.AiAnswer | None:
        if any(f"Vertrag {n} zu" in job.text for n in numbers):
            return domain.AiAnswer(text="unusable")
        return _facts_answer(job)

    return behavior


def test_second_attempt_begins_with_the_last_bundle(tmp_path, monkeypatch):
    """The first of two bundles fails and the window ends: the next night asks the second one
    first and stores it. The bad bundle gets its two attempts at the new state, then it rests."""
    world = _documents_world(tmp_path, monkeypatch)
    _case_with_documents(world, 3301, 2)
    world.ai.behavior = _fails_for("0")

    assert _night_of_documents(world, 0, window_ends=True) == ["0"]
    assert ai_cache.facts_load(world.book()) == {}

    assert _night_of_documents(world, 1, window_ends=True) == ["1"]
    assert len(ai_cache.facts_load(world.book())) == 1

    nights = [_night_of_documents(world, day, window_ends=True) for day in range(2, 6)]
    assert nights == [["0"], ["0"], [], []]
    assert len(ai_cache.facts_load(world.book())) == 1


def test_only_the_second_attempt_turns_the_bundles_round(tmp_path, monkeypatch):
    """The first attempt at a state keeps the order; after two failed attempts nothing is asked."""
    world = _documents_world(tmp_path, monkeypatch)
    _case_with_documents(world, 3301, 3)
    world.ai.behavior = _fails_for("0", "1", "2")

    nights = [_night_of_documents(world, day, window_ends=False) for day in range(4)]

    assert nights == [["0", "1", "2"], ["2", "1", "0"], [], []]


def test_after_the_legacy_window_no_further_bundle(tmp_path, monkeypatch):
    """The same for legacy at the end of its own window, whatever the calculator says."""
    world = _documents_world(tmp_path, monkeypatch)
    _case_with_documents(world, 3301, 3, DORMANT)

    def start() -> None:  # never prepared: the initial fill comes before the documents
        if world.ai.types()[-1] == document_ai.TASK_TYPE:
            world.fake_clock.places(datetime(2026, 11, 24, 8, 1))

    world.ai.on_start = start

    round_ = world.round(datetime(2026, 11, 24, 7, 50))

    assert world.filled(3301) and len(_document_jobs(world, 3301)) == 1
    assert round_.end is END.FINISHED and world.lock_time == {}


def _quote_answer(job: domain.AiJob) -> domain.AiAnswer | None:
    """Every document is a quote without an amount; the look-up finds its total."""
    if job.task_type != document_ai.TASK_TYPE:
        return None
    if not _is_look_up(job):
        return domain.AiAnswer(text=_every_document(job, "Eigenes Angebot"))
    content = {"amounts": [{"type": "Angebotssumme", "value": "12.000 €", "net": "yes"}]}
    numbers = [number for number, _, _ in playback.new_entries(job.text)]
    return domain.AiAnswer(text=playback.in_lines(dict.fromkeys(numbers, content)))


def _is_look_up(job: domain.AiJob) -> bool:
    return "# Read amounts" in job.text


@pytest.mark.parametrize("cause", ["time over", "refusal", "fault"])
def test_look_up_that_was_cut_off_is_made_up_for(tmp_path, monkeypatch, cause):
    """The only bundle is stored, then the time is over, the calculator says no or the AI does not
    answer: the look-up of the total comes in the next night, before the key facts of the same
    round, and only once."""
    world = _documents_world(tmp_path, monkeypatch)
    _case_with_documents(world, 3301, 1)
    world.ai.behavior = _quote_answer
    if cause == "time over":
        _during_first_job(world, datetime(2026, 11, 24, 4, 1))
    elif cause == "refusal":
        no = _no(None, CATEGORY.MAINTENANCE)
        yes = domain.AiRelease(allowed=True)
        world.ai.release = lambda category: no(category) if world.ai.jobs else yes
    else:
        fault = domain.AiAnswer(error_type=domain.AiErrorType.ENVIRONMENT, reason="preset")
        world.ai.behavior = lambda job: fault if _is_look_up(job) else _quote_answer(job)

    world.round(datetime(2026, 11, 24, 3, 50))
    dossier_id = world.dossier_id(3301)
    [total] = [d.checksum for d in manifest.read(world.start.work_dir, dossier_id).files]
    assert not ai_cache.facts_load(world.book())[total].total_look_up
    world.ai.behavior, world.ai.release, world.ai.on_start = _quote_answer, None, None
    world.ai.jobs.clear()

    second = world.round(datetime(2026, 11, 24, 22, 30))

    assert [_is_look_up(job) for job in world.ai.jobs if job.task_type == STEP.DOCUMENTS] == [True]
    assert [b.step for b in second.edit][:2] == [STEP.DOCUMENTS, STEP.KEY_FACTS]
    read = ai_cache.facts_load(world.book())[total]
    assert read.total_look_up and read.facts["amounts"][0]["value"] == "12.000 €"

    world.ai.jobs.clear()
    world.round(datetime(2026, 11, 25, 22, 30))
    assert STEP.DOCUMENTS not in world.ai.types()


def _quote_added(world: World, number: int) -> str:
    """A quote that joins the case later; returns its checksum."""
    work_dir, text = world.start.work_dir, "Angebot neu"
    case = manifest.read(work_dir, world.dossier_id(number))
    total = checksum.from_bytes(text.encode())
    entry = text_cache.read(work_dir, case.files[0].checksum)
    entry = dataclasses.replace(entry, text=text)
    text_cache.store(work_dir, total, entry)
    quote = dataclasses.replace(
        case.files[0], rel_path="Angebot.txt", name="Angebot.txt", checksum=total
    )
    manifest.write(work_dir, dataclasses.replace(case, files=(*case.files, quote)))
    return total


@pytest.mark.parametrize(
    ("answer", "nights"),
    [("found", [1, 0, 0, 0]), ("nothing found", [1, 0, 0, 0]), ("unusable", [1, 1, 0, 0])],
)
def test_look_up_beside_a_given_up_document(tmp_path, monkeypatch, answer, nights):
    """A document was given up long ago, a quote joins the case and the calculator says no right
    after its facts are stored: from the next night on only the look-up is asked, never the
    given-up document, whose attempts stay as they are; then no session comes any more."""
    world = _documents_world(tmp_path, monkeypatch)
    _case_with_documents(world, 3301, 1)
    [broken] = [
        d.checksum for d in manifest.read(world.start.work_dir, world.dossier_id(3301)).files
    ]
    given_up = " zu 3301."  # the text of the document; the job names no checksum
    unusable = domain.AiAnswer(text="unusable")

    def behavior(job: domain.AiJob) -> domain.AiAnswer | None:
        if job.task_type != document_ai.TASK_TYPE:
            return None
        if given_up in job.text or (_is_look_up(job) and answer == "unusable"):
            return unusable
        if _is_look_up(job) and answer == "nothing found":
            return domain.AiAnswer(text="=== 1\n=== end")
        return _quote_answer(job)

    def night(day: int) -> list[domain.AiJob]:
        world.ai.jobs.clear()
        world.round(datetime(2026, 11, 24, 22, 30) + timedelta(days=day))
        return [job for job in world.ai.jobs if job.task_type == STEP.DOCUMENTS]

    def failed() -> int:
        unit = domain.AttemptAi(step=STEP.DOCUMENTS, inputs=checksum.from_bytes(broken.encode()))
        return sum(a.unit == unit and a.result is RESULT.ERROR for a in world.attempts())

    world.ai.behavior = behavior
    assert [len(night(day)) for day in (0, 1, 2)] == [1, 1, 0]
    assert failed() == 2

    quote = _quote_added(world, 3301)
    world.ai.release = lambda _: domain.AiRelease(
        allowed=quote not in ai_cache.facts_load(world.book())
    )
    night(3)
    assert not ai_cache.facts_load(world.book())[quote].total_look_up
    world.ai.release = None

    asked = [night(day) for day in (4, 5, 6, 7)]

    assert [len(jobs) for jobs in asked] == nights
    assert all(_is_look_up(job) and given_up not in job.text for jobs in asked for job in jobs)
    assert failed() == 2
    read = ai_cache.facts_load(world.book())[quote]
    assert read.total_look_up is (answer != "unusable")
    amounts = [a["value"] for a in read.facts.get("amounts", [])]
    assert amounts == (["12.000 €"] if answer == "found" else [])


def test_requested_documents_go_on_after_the_window(tmp_path, monkeypatch):
    """A request does not depend on the time of day: all bundles run."""
    world = _documents_world(tmp_path, monkeypatch)
    _case_with_documents(world, 3301, 3)
    world.request(3301)
    _during_first_job(world, datetime(2026, 11, 24, 8, 1))

    round_ = world.round(datetime(2026, 11, 24, 3, 50))

    assert len(_document_jobs(world, 3301)) == 3
    assert round_.end is END.FINISHED
    assert world.title(3301) == "Akte 3301 ist aufbereitet"


def test_list_older_than_an_hour_is_built_anew(world, monkeypatch):
    """After more than an hour nothing starts from the old list; the next round builds it anew."""
    world.case(3301)
    world.case(3302)
    built = places.with_write(monkeypatch, "vbkb.tasks.task_list.build")
    _during_first_job(world, NIGHT + timedelta(minutes=61))

    first = world.round(NIGHT)
    assert first.end is END.FINISHED and len(first.edit) == 1

    second = world.round()
    assert second.end is END.FINISHED and len(second.edit) == 1
    assert len(built.calls) == 2
    assert world.filled(3301) and world.filled(3302)


def test_only_legacy_window_prepares_only_legacy(world):
    """Outside the quiet window but in the legacy window: the preliminary question is for legacy,
    the running case waits for the night."""
    _own_legacy_window(world)
    world.case(3301)
    world.case(3302, time_=DORMANT)

    round_ = world.round(datetime(2026, 11, 24, 5, 0))

    assert round_.end is END.FINISHED
    assert world.ai.question[0] is CATEGORY.LEGACY
    assert CATEGORY.MAINTENANCE not in world.ai.question
    assert world.filled(3302) and not world.filled(3301)


def test_legacy_refused_in_its_window_reads_no_dossiers(world, monkeypatch):
    """If only legacy has its time and the connector refuses it, no dossier is read — not in the
    next round either."""
    _own_legacy_window(world)
    world.case(3301, time_=DORMANT)
    world.ai.release = _no(None, CATEGORY.LEGACY)
    read = places.with_write(monkeypatch, "vbkb.tasks.task_list._dossier_read")
    built = places.with_write(monkeypatch, "vbkb.tasks.task_list.build")

    morning = datetime(2026, 11, 24, 5, 0)
    round_ = world.round(morning)
    again = world.round(morning + timedelta(minutes=5))

    assert round_.end is END.WAIT and round_.category is CATEGORY.LEGACY
    assert again.end is END.WAIT and again.category is CATEGORY.LEGACY
    assert world.ai.question == [CATEGORY.LEGACY]
    assert read.calls == [] and len(built.calls) == 2


def test_locked_legacy_reads_no_dossiers_for_a_waiting_request(world, monkeypatch):
    """A request that stays in the inbox does not make every round read the dossiers of legacy,
    as long as legacy is known to be locked."""
    _own_legacy_window(world)
    world.case(3301, time_=DORMANT)
    world.ai.release = _no(None, CATEGORY.LEGACY)
    morning = datetime(2026, 11, 24, 5, 0)
    world.round(morning)
    monkeypatch.setattr(ai_round._Round, "request_located", lambda self: True)
    read = places.with_write(monkeypatch, "vbkb.tasks.task_list._dossier_read")

    round_ = world.round(morning + timedelta(minutes=5))

    assert read.calls == []
    assert round_.end is END.WAIT and round_.category is CATEGORY.LEGACY


def test_legacy_refused_in_its_window_does_not_hold_up_requested_work(world, monkeypatch):
    """Work of the category `request` without a dossier request in the inbox (documents of a
    requested deep scan) runs although legacy is refused; the round then waits for legacy."""
    _own_legacy_window(world)
    world.case(3301, time_=DORMANT)
    world.ai.release = _no(None, CATEGORY.LEGACY)
    build = task_list.build

    def with_request(*arguments, **more):
        full = build(*arguments, **{**more, "legacy": True})
        requested = {"level": task_list.Level.REQUEST, "category": CATEGORY.REQUEST}
        item = tuple(dataclasses.replace(i, **requested) for i in full.item)
        return dataclasses.replace(full, item=item)

    monkeypatch.setattr(task_list, "build", with_request)

    round_ = world.round(datetime(2026, 11, 24, 5, 0))

    assert world.filled(3301)
    assert round_.end is END.WAIT and round_.category is CATEGORY.LEGACY
    assert not round_.worked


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
def test_earlier_item_failed_twice(tmp_path, monkeypatch, step):
    """An earlier item of the sequence fails twice in the second round: the sequence goes on, the
    last item succeeds. Key facts: the request ends "nicht möglich" (with reason) in the same run,
    never "ist aufbereitet". Documents: "ist aufbereitet", the dossier says what is missing."""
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
    assert world.filled(3301)
    end = "ist aufbereitet" if step is STEP.DOCUMENTS else "nicht möglich"
    assert world.title(3301) == f"Akte 3301 {end}"
    assert world.notice(3301)["text"]
    if step is STEP.KEY_FACTS:
        _names_the_cause(world, "die KI-Sitzung ist mit einem Fehler abgebrochen")
    assert world.located() == []


def _ends(monkeypatch) -> list[feedback.State]:
    """The ends reported to requests, in order."""
    seen = []
    finish = requests.dossier_finish

    def finished(round_, request, state, **more):
        seen.append(state)
        return finish(round_, request, state, **more)

    monkeypatch.setattr(requests, "dossier_finish", finished)
    return seen


@pytest.mark.parametrize("step", [STEP.DOCUMENTS, STEP.KEY_FACTS])
def test_given_up_step_does_not_hold_up_the_initial_fill(tmp_path, monkeypatch, step):
    """The step is given up while the initial fill still has an attempt left: the next round skips
    the step, fills the dossier and ends the request, exactly once."""
    good = [RESULT.OK] * 3
    results = {STEP.DOCUMENTS: list(good), STEP.KEY_FACTS: list(good)}
    results[step] = [RESULT.ERROR, RESULT.ERROR]
    world, walk = _sequence_world(tmp_path, monkeypatch, results)
    ends = _ends(monkeypatch)
    if step is STEP.KEY_FACTS:  # the documents are read, so that only the key facts are due
        monkeypatch.setattr(document_ai, "execute", document_ai_done(world, walk))
    refused = domain.AiAnswer(error_type=domain.AiErrorType.JOB, reason="preset")
    world.ai.behavior = lambda job: refused
    world.round(DAY)
    # The second attempt of the initial fill does not come about: only the step is given up.
    with monkeypatch.context() as patch:
        patch.setattr(dossier_session, "execute", _raise_os_error)
        world.round(DAY + timedelta(minutes=5))
    assert ends == [] and world.located() == ["3301"]

    world.ai.behavior = None
    round_ = world.round(DAY + timedelta(minutes=10))

    assert [s for s, _ in walk.seen].count(step) == 2
    assert round_.edit[-1].step is STEP.INITIAL_FILL and world.filled(3301)
    documents = step is STEP.DOCUMENTS
    assert ends == [feedback.State.FINISHED if documents else feedback.State.ERROR]
    assert world.title(3301) == f"Akte 3301 {'ist aufbereitet' if documents else 'nicht möglich'}"
    assert world.notice(3301)["text"]
    assert world.located() == []


def document_ai_done(world: World, walk: _Walk):
    """The documents step of the walk that also stores facts for the documents."""

    def execute(round_, book, connector, item, *, run, names, values, switch):
        for total in item.documents:
            ai_cache.facts_save(
                book,
                checksum=total,
                facts={},
                job=ai_jobs.version(switch.facts_value),
                total_look_up=False,
                model="test",
            )
        walk.attempt(book, item, run)
        return document_ai.Result()

    return execute


def test_initial_fill_given_up_and_the_last_step_drops_out(tmp_path, monkeypatch):
    """The initial fill was given up; of the rest the last step is no longer due before it starts:
    the request ends once, as not possible with the reason of the initial fill."""
    world, walk = _sequence_world(
        tmp_path, monkeypatch, {STEP.DOCUMENTS: [RESULT.OK], STEP.KEY_FACTS: []}
    )
    ends = _ends(monkeypatch)
    listed = task_list.build(
        world.setting,
        world.book(),
        now=DAY,
        switch=ai_features.features(world.setting).switch,
    )
    [initial_fill] = [i for i in listed.item if i.step is STEP.INITIAL_FILL]
    for number in range(2):
        attempt = ledger.attempt_begin(
            world.book(),
            kind=domain.AttemptType.AI,
            dossier_id=initial_fill.dossier_id,
            run=f"earlier-{number}",
            unit=domain.AttemptAi(step=STEP.INITIAL_FILL, inputs=initial_fill.inputs),
        )
        ledger.attempt_finish(world.book(), attempt.id, RESULT.ERROR, "preset")
    due = task_list._due

    def without_key_facts(dossier, context, *, provisional=True):
        steps = due(dossier, context, provisional=provisional)
        return [s for s in steps if provisional or s.step is not STEP.KEY_FACTS]

    monkeypatch.setattr(task_list, "_due", without_key_facts)

    round_ = world.round(DAY)

    assert [s for s, _ in walk.seen] == [STEP.DOCUMENTS]
    assert round_.edit[-1].end is task_list.End.NOT_POSSIBLE
    assert ends == [feedback.State.ERROR]
    # No session wrote the line of the earlier failure: the round made up for it.
    assert world.edit(3301).startswith("Nicht möglich: Akte am 23.11. zweimal nicht aufbereitet")
    _names_the_cause(world, "die KI-Sitzung ist mit einem Fehler abgebrochen")
    assert world.located() == []


def _names_the_cause(world: World, cause: str) -> None:
    """The window says "nicht möglich" with the sentence for the staff, nothing technical."""
    assert world.title(3301) == "Akte 3301 nicht möglich"
    text = world.notice(3301)["text"]
    assert text.startswith(f"Die KI hat die Akte zweimal nicht geschafft — {cause}. ")
    assert "Einlesen" not in text and "Technisch" not in text and "preset" not in text


@pytest.mark.parametrize(
    ("result", "cause"),
    [
        (RESULT.ERROR, "die KI-Sitzung ist mit einem Fehler abgebrochen"),
        (RESULT.TIMEOUT, "die KI hat zu lange gebraucht"),
        (None, "die KI-Sitzung ist abgestürzt"),
    ],
)
def test_given_up_key_facts_keep_their_cause_after_the_initial_fill(
    tmp_path, monkeypatch, result, cause
):
    """The key facts were given up on an earlier day (`None`: their attempts never ended), the
    initial fill succeeds, no line stands in the dossier: the window still names the type and the
    day of that failure."""
    world, walk = _sequence_world(tmp_path, monkeypatch, {STEP.DOCUMENTS: [RESULT.OK]})
    monkeypatch.setattr(document_ai, "execute", document_ai_done(world, walk))

    def failing(round_, book, connector, item, *, run, names, values):
        unit = domain.AttemptAi(step=item.step, inputs=item.inputs)
        attempt = ledger.attempt_begin(
            book, kind=domain.AttemptType.AI, dossier_id=item.dossier_id, run=run, unit=unit
        )
        if result is not None:
            ledger.attempt_finish(book, attempt.id, result, "preset: job")
        return key_facts.SessionEnd(result=result or RESULT.ERROR)

    monkeypatch.setattr(key_facts, "execute", failing)
    with monkeypatch.context() as patch:  # the initial fill does not come about yet
        patch.setattr(dossier_session, "execute", _raise_os_error)
        world.round(DAY)
        world.round(DAY + timedelta(minutes=5))
    assert world.located() == ["3301"]

    round_ = world.round(DAY + timedelta(days=1))

    assert [b.step for b in round_.edit] == [STEP.INITIAL_FILL] and world.filled(3301)
    assert world.edit(3301) is None
    _names_the_cause(world, cause)
    assert "Akte am 23.11. zweimal nicht aufbereitet" in world.notice(3301)["text"]
    assert world.located() == []


# --- Ledger lost -------------------------------------------------------------------------------


def test_ledger_deleted_no_duplicate_work(world):
    """If the ledger is lost, no dossier that was initially filled is filled again
    — the state of the dossier governs. The keywords stood in the ledger and are read again."""
    world.case(3301)
    world.round(NIGHT)
    assert world.filled(3301)
    ledger.close(world.book())
    (world.location.log_folder / ledger.FILE_NAME).unlink()
    world.ai.jobs.clear()

    round_ = world.round(NIGHT + timedelta(minutes=5))

    assert round_.end is END.FINISHED
    assert [done.step for done in round_.edit] == [STEP.DOCUMENTS]
    assert STEP.INITIAL_FILL not in world.ai.types()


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
    switch = ai_features.features(world.setting).switch
    assert call.kwargs["switch"] == switch
    assert not switch.facts  # test page without facts
    assert call.kwargs["values"] == _parties_default_german()


def _parties_default_german() -> parties_ai.Values:
    """The default of the parties in `de` (the test environment): fields of the registry, captions
    from the German language file (Punkt 12)."""
    entry = registry.ENTRIES["features.parties.fields"]
    fields = tuple(
        page_shape.Field(
            name=raw["name"],
            type=raw["type"],
            value_list=raw.get("value_list", ""),
            instruction=raw["instruction"],
            caption=german["caption"],
            header=False,
            subfields=(),
        )
        for raw, german in zip(
            registry.default_value("features.parties.fields", entry, "en"),
            wording_de.DEFAULTS["features.parties.fields"],
            strict=True,
        )
    )
    return parties_ai.Values(template="", fields=fields, case="case")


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
    built = ai_features.features(default.setting)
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
    values = ai_features.features(world.setting).value_parties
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
    built = ai_features.features(world.setting)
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
    default = ai_features.features(_world(tmp_path / "default", monkeypatch).setting)
    german = wording_de.DEFAULTS
    assert default.value_documents == document_ai.Values(
        location=default.value_documents.location,
        keywords=tuple(german["features.facts.keywords"]),
        months=tuple(german["features.facts.months"]),
        total_from=tuple(german["features.facts.total_from"]),
        date_patterns=tuple(german["features.facts.date_patterns"]),
        range_words=tuple(german["features.facts.range_words"]),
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
                "core_passages_char": 7000,
                "core_passage_before_char": 70,
                "core_passage_after_char": 700,
                "passages_char": 1700,
            }
        },
    )
    built = ai_features.features(world.setting)
    documents = built.value_documents
    assert documents.hints == ("Nur unterschriebene Fassungen zählen.",)
    assert (documents.case, documents.reference) == ("Auftrags", "Auftragsnummer")
    assert documents.lists.appointment_types == ("Abgabe", "Lieferung")
    assert documents.lists.roles is None
    assert documents.lists.appointment_types == built.value_key_facts.rules.appointment_types
    assert built.switch.facts_value == documents.facts_value()
    room = word_places.Room(before=70, after=700, at_most=7000)
    assert (documents.core_room, documents.passages_char) == (room, 1700)
    assert built.switch.words == word_places.edition(documents.keywords, room)
    assert built.switch.total_from == documents.total_from != ()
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
    answer = "=== party\nrole: Auftraggeber\ncompany: Muster GmbH\n=== end"

    def parties(job: domain.AiJob) -> domain.AiAnswer | None:
        if job.task_type == document_ai.TASK_TYPE:
            return _facts_answer(job)
        if job.task_type != "parties":
            return None
        assert "| Rolle | Firma |" in job.text and "12345 Musterstadt" in job.text
        return domain.AiAnswer(text=answer)

    world.ai.behavior = parties
    world.request(3301)

    round_ = world.round(DAY)

    assert _short(round_) == [
        (dossier_id, STEP.DOCUMENTS, RESULT.OK),
        (dossier_id, STEP.INITIAL_FILL, RESULT.OK),
        (dossier_id, STEP.PARTIES, RESULT.OK),
    ]
    assert world.state(3301)["parties_base"]
    page = (world.dossier(3301) / dossier_sheets.PARTIES).read_text(encoding="utf-8")
    assert "## Auftraggeber" in page and "Muster GmbH" in page
    assert world.title(3301) == "Akte 3301 ist aufbereitet"


def test_filter_runs_in_the_round_and_not_for_a_request(tmp_path, monkeypatch):
    """The request ends without it; at night the open contradiction is judged."""
    world = _world(tmp_path, monkeypatch, dossier={"findings_filter": "Sums count."})
    world.case(3301)
    places_ = tuple(
        findings.Place(checksum="", rel_path="Vertrag 3301.txt", date="", value=value)
        for value in ("1 €", "2 €")
    )
    found = findings.Finding(
        kind=findings.CONTRADICTION,
        subject="Summe",
        places=places_,
        what="",
        found_by="key_facts",
        found_on="2026-11-23",
    )
    listed = {dossier_parts.FINDINGS: findings.dump(findings.insert((), [found]))}
    dossier_parts.change(world.dossier(3301), lambda _: dossier_parts.Change(parts=listed))
    world.ai.behavior = lambda job: (
        domain.AiAnswer(text="=== 1\nshow: no | small\n=== end")
        if job.task_type == "findings"
        else None
    )
    world.request(3301)
    dossier_id = world.dossier_id(3301)
    assert _short(world.round(DAY)) == [(dossier_id, STEP.INITIAL_FILL, RESULT.OK)]
    assert world.title(3301) == "Akte 3301 ist aufbereitet"

    assert _short(world.round(NIGHT)) == [(dossier_id, STEP.FINDINGS, RESULT.OK)]
    parts = dossier_parts.read(world.dossier(3301), [dossier_parts.FINDINGS]).parts
    [judged] = findings.load(parts[dossier_parts.FINDINGS])
    assert (judged.filter.show, judged.filter.reason) == (False, "small")
    assert world.round(NIGHT).edit == ()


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


def _loop(
    world: World, monkeypatch, rounds: int = 2, hook=None, *, held_throughout: bool = True
) -> Holds:
    """Runs the AI process for `rounds` rounds with the recording hold; `hook(number)` runs before
    every sleep with its number. `held_throughout`: continuous operation holds in the pauses too
    (Windows)."""
    holds = Holds()
    monkeypatch.setattr(processes, "awake_held", holds.held)
    monkeypatch.setattr(processes, "held_in_continuous_operation", lambda: held_throughout)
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


def test_ai_process_continuous_operation_on_linux_does_not_hold_the_pause(world, monkeypatch):
    """Continuous operation where the machine is held only for the work: like energy saving mode
    the first round is held, pause and next round are not."""
    holds = _loop(world, monkeypatch, held_throughout=False)

    assert holds.at_round == [1, 0]
    assert holds.at_sleep == [0] * 5
    assert holds.depth == 0


def test_ai_process_energy_saving_holds_only_the_first_round(world, monkeypatch):
    """Energy saving mode: the first round after the start is held, pause and next round are
    not — the AI process has no afterglow (the service keeps it)."""
    _energy_saving(world)

    holds = _loop(world, monkeypatch)

    assert holds.at_round == [1, 0]
    assert holds.at_sleep == [0] * 5
    assert holds.depth == 0


def test_ai_process_stays_awake_after_work(world, monkeypatch):
    """Energy saving mode: after a round that prepared a dossier the pause and the next round are
    held; that one finds nothing, so the machine may sleep again."""
    _energy_saving(world)
    world.case(3301)

    holds = _loop(world, monkeypatch, rounds=3)

    assert world.filled(3301)
    assert holds.at_round == [1, 1, 0]
    assert holds.at_sleep == [1] * 5 + [0] * 5
    assert holds.events == ["take", "release"]


def test_ai_process_does_not_stay_awake_after_a_refusal(world, monkeypatch):
    """The round got work done, but ended on a refusal: the machine may sleep."""
    _energy_saving(world)
    world.location.config_change({"ai": {"legacy_prepare": True}})
    world.case(3301)
    world.case(3302, time_=DORMANT)
    world.ai.release = _no(None, CATEGORY.LEGACY)

    holds = _loop(world, monkeypatch)

    assert world.filled(3301) and not world.filled(3302)
    assert holds.at_round == [1, 0]
    assert holds.at_sleep == [0] * 5


def test_ai_process_does_not_stay_awake_after_failed_work(world, monkeypatch):
    """Nothing but a failed session: no reason to stay awake."""
    _energy_saving(world)
    world.case(3301)
    world.ai.behavior = _error(domain.AiErrorType.JOB)

    holds = _loop(world, monkeypatch)

    assert not world.filled(3301)
    assert holds.at_round == [1, 0]


def test_documents_without_a_stored_answer_are_no_work(tmp_path, monkeypatch):
    """Documents whose bundles all stay open end without an error, but got nothing done."""
    world, walk = _sequence_world(tmp_path, monkeypatch, {})
    item = task_list.Item(
        dossier_id="x",
        dossier=tmp_path,
        name="x",
        level=task_list.Level.MAINTENANCE,
        category=CATEGORY.MAINTENANCE,
        step=STEP.DOCUMENTS,
    )
    location = locations.compose(world.setting)
    round_ = ai_round._Round(world.setting, location, world.ai.connector(), {})
    round_.features = ai_features.features(world.setting)
    round_.book = world.book()

    for result, idle in (
        (document_ai.Result(), True),
        (document_ai.Result(facts=1), False),
    ):
        monkeypatch.setattr(document_ai, "execute", lambda *a, _r=result, **m: _r)
        assert round_.agent.execute(item).idle is idle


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
    """Energy saving mode, waking is set up: the planned wake time 12:00 passes in the pause of
    the AI process; the pause ends there and the next round is held."""
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    world.fake_clock.places(DAY + timedelta(hours=1, minutes=58))
    _energy_saving(world)

    with caplog.at_level(logging.INFO, logger="vbkb"):
        holds = _loop(world, monkeypatch)

    assert holds.at_round == [1, 1]
    assert world.fake_clock.pauses == [60, 60]
    assert "Planned wake time 2026-11-23T12:00:00 passed" in caplog.text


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
    assert callable(command.target) and command.help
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
    "Archive:"), without a round and without writing anything; below it the display of the
    quota calculator. `vbkb run` and `vbkb ingest` do not know the switch."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    world.case(3301)
    _example(world)
    places.trap(monkeypatch, "vbkb.flows.ai_round.run_round")
    beforehand = sorted(p.relative_to(world.location.root) for p in world.location.root.rglob("*"))

    assert _ai_run(world, "--quota-report") == 0

    text = capsys.readouterr().out
    assert "KI-Kontingent — Stand" in text and "Archive:" in text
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
    report = quota_report.quota_report(world.location.config, load=world.ai.load)
    assert "Aufgegebene Akten: keine" in report.text

    world.ai.behavior = lambda a: (
        domain.AiAnswer(error_type=domain.AiErrorType.JOB, reason="x")
        if world.dossier_id(3301) == ai_ledger.run_end(world.location.work_dir)[0].dossier_id
        else None
    )
    world.round(NIGHT)
    world.round(NIGHT + timedelta(minutes=5))

    text = quota_report.quota_report(world.location.config, load=world.ai.load).text
    name = world.entry(3301).header.dossier
    line = world.edit(3301).strip()
    assert "Aufgegebene Akten: keine" not in text
    assert f"- {name}: {line}" in text
    assert world.entry(3302).header.dossier not in text


def test_quota_report_names_the_task_of_a_running_session(world):
    """Known steps by their name, another task type as it is; an entry without one (an older
    version) shows only the category."""
    world.case(3301)
    logins = [
        ai_ledger.login(
            world.location.work_dir, dossier_id=None, category="legacy", task_type=task_type
        )
        for task_type in ("key_facts", "other_task", None)
    ]
    try:
        text = quota_report.quota_report(world.location.config, load=world.ai.load).text
    finally:
        for login in logins:
            ai_ledger.logout(login)
    assert "(Archive, Grundangaben)" in text
    assert "(Archive, other_task)" in text
    assert "(Archive)" in text


def test_quota_report_backlog_and_forecast(tmp_path, monkeypatch):
    """Core part: "Archive:" with the number of filled and open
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

    text = quota_report.quota_report(world.location.config, load=world.ai.load).text
    assert "Archive: 1 befüllt, 2 offen; fertig in etwa 14 Tagen" in text
    without = quota_report.quota_report(world.location.config, load=lambda name: None).text
    assert "KI-Anschluss: keiner — KI abgeschaltet" in without


def test_quota_report_counts_cases_before_the_cutoff_date_on_their_own(tmp_path, monkeypatch):
    """Neither open nor in the forecast; without a cutoff date the number is not there."""
    world = _world(tmp_path, monkeypatch)
    world.case(3301, time_=DORMANT)
    world.case(3302, time_=DORMANT - timedelta(days=1))

    def report() -> str:
        return quota_report.quota_report(world.location.config, load=world.ai.load).text

    assert "Archive: 0 befüllt, 2 offen; " in report()
    world.location.config_change({"ai": {"legacy_prepare_from": DORMANT.date().isoformat()}})
    assert "Archive: 0 befüllt, 1 offen, 1 nur Volltext; " in report()
    world.location.config_change({"ai": {"legacy_prepare_from": "2026-06-01"}})
    assert "Archive: 0 befüllt, 0 offen, 2 nur Volltext; nichts offen" in report()


def test_quota_report_english(world):
    """With `language: en` the report comes in English, the date as an ISO date."""
    world.case(3301)
    world.location.config_change({"language": "en"})

    text = quota_report.quota_report(world.location.config, load=lambda name: None).text

    assert text.startswith("AI quota — as of 2026-11-23 10:00")
    assert "AI connector: none — AI switched off" in text
    assert "Archived cases:" in text and "Abandoned dossiers: none" in text
    assert "KI" not in text


def test_quota_report_running_not_prepared(tmp_path, monkeypatch):
    """Running cases that are not prepared yet: number and text of their core documents; a
    resting one does not count. None: "keine"."""
    world = _world(tmp_path, monkeypatch)

    def report() -> str:
        return quota_report.quota_report(world.location.config, load=world.ai.load).text

    assert "\nLaufend, noch nicht aufbereitet: keine\nNachzufüllen: keine\n" in report()
    world.case(3301)
    world.case(3302, time_=DORMANT)
    assert "Laufend, noch nicht aufbereitet: 1 Akte, 1 KB Text\n" in report()
    world.case(3303)
    assert "Laufend, noch nicht aufbereitet: 2 Akten, 2 KB Text\n" in report()

    world.round(NIGHT)

    assert "Laufend, noch nicht aufbereitet: keine\n" in report()


def test_quota_report_to_be_refilled(tmp_path, monkeypatch):
    """Prepared dossiers, running or resting, in which an AI part or the header is missing:
    "Nachzufüllen"."""
    world = _world(tmp_path, monkeypatch, ai={"legacy_prepare": True})
    world.case(3301)
    world.case(3302, time_=DORMANT)
    world.round(NIGHT)
    assert world.filled(3301) and world.filled(3302)

    def report() -> str:
        return quota_report.quota_report(world.location.config, load=world.ai.load).text

    def lose(number: int, part: str) -> None:
        file = dossier_parts.parts_folder(world.dossier(number)) / f"{part}.json"
        file.replace(file.with_suffix(".away"))

    assert "Nachzufüllen: keine\n" in report()
    shape = page_shape.shape(world.setting)
    lose(3301, shape.snippet("ai")[0].part)
    assert "Nachzufüllen: 1 Akte\n" in report()
    lose(3302, dossier_parts.HEADER)
    assert "Nachzufüllen: 2 Akten\n" in report()

    # Noted by a refill order: its old text still stands there, but it waits all the same.
    world.case(3303)
    world.round(NIGHT + timedelta(days=1))
    assert "Nachzufüllen: keine\n" in report()
    for name, count in ((shape.snippet("ai")[0].part, "1 Akte"), ("gone", "keine")):
        noted = dossier_parts.Change(state={"rewrite": [name]})
        dossier_parts.change(world.dossier(3303), lambda _, noted=noted: noted)
        assert f"Nachzufüllen: {count}\n" in report()
    lose(3301, shape.snippet("ai")[0].part)
    lose(3302, dossier_parts.HEADER)

    world.location.config_change({"language": "en"})
    assert "\nRunning, not yet prepared: none\nTo be refilled: 2 dossiers\n" in report()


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
    text = quota_report.quota_report(world.location.config, load=world.ai.load).text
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


# --- Documents given up: `_Parts/errors.md` -----------------------------------------------------

FIRST_NIGHT = datetime(2026, 11, 24, 22, 30)
NOT_EVALUATED = "Nicht ausgewertet: "
NO_KEYWORDS = "Stichwortverzeichnis"  # the note on missing keywords


def _night(world: World, day: int) -> list[domain.AiJob]:
    """The round of this night; its document jobs."""
    world.ai.jobs.clear()
    world.round(FIRST_NIGHT + timedelta(days=day))
    return [job for job in world.ai.jobs if job.task_type == STEP.DOCUMENTS]


def _unusable(*types: str):
    """The answers of these task types are no good; the others as usual."""

    def behavior(job: domain.AiJob) -> domain.AiAnswer | None:
        if job.task_type in types:
            return domain.AiAnswer(error_type=domain.AiErrorType.JOB, reason="preset")
        return _facts_answer(job)

    return behavior


def _given_up_documents(tmp_path, monkeypatch, count: int = 2) -> World:
    """A dossier whose documents failed in two nights."""
    world = _documents_world(tmp_path, monkeypatch, bundle=10)
    _case_with_documents(world, 3301, count)
    world.ai.behavior = _unusable(STEP.DOCUMENTS)
    assert len(_night(world, 0)) == 1
    assert world.errors(3301) is None
    assert not any(NOT_EVALUATED in page for page in world.pages(3301))
    assert NO_KEYWORDS in world.pages(3301)[1]
    assert len(_night(world, 1)) == 1
    return world


def test_documents_failed_twice_stand_in_the_dossier(tmp_path, monkeypatch):
    """Once failed: nothing. Twice: one line in `errors.md`, on both pages; `edit.md` stays
    missing."""
    world = _given_up_documents(tmp_path, monkeypatch)

    line = world.errors(3301)
    assert line == (
        "Nicht ausgewertet: 2 Dokumente oder Notizen. Die Auswertung dieser Akte ist zweimal "
        "gescheitert (25.11.2026, die KI-Sitzung ist mit einem Fehler abgebrochen) und ruht "
        "deshalb. Stichwörter und Angaben daraus fehlen. Bitte einmal anfordern, dass "
        "der Vorgang neu gelesen wird. Kommt diese Zeile danach "
        "wieder, bitte den Administrator informieren.\n"
    )
    assert world.edit(3301) is None
    page, web = world.pages(3301)
    assert "## Bearbeitung durch den Scan-Rechner\n\n" + line in page
    assert web.count(NOT_EVALUATED) == 2  # in the section of the case page and above the files
    assert f'<p class="hint">{line.strip()}</p>' in web
    assert NO_KEYWORDS not in web

    assert _night(world, 2) == []
    assert world.errors(3301) == line and world.pages(3301) == (page, web)


def _case_with_month(world: World, number: int, month: str) -> None:
    files = {"Vertrag 0.txt": f"Vertrag 0 zu {number}. Lieferung {month} 2026\n"}
    world.location.case_create("Projekt", f"{number}_Halle", files, time=CHANGE)
    result = run_module.case(world.location.config, str(number))
    assert result.outcome is run_module.Outcome.WAS_READ, result.notice


@pytest.mark.parametrize("month", ["JUN\u0130", "JUNI"])
def test_failed_date_calculation_stands_in_the_dossier(tmp_path, monkeypatch, month):
    """The dates of "JUN\u0130 2026" cannot be calculated: two nights, then the dossier says so; the
    AI is never asked. With "JUNI 2026" the document is evaluated in the first night."""
    world = _documents_world(tmp_path, monkeypatch)
    _case_with_month(world, 3301, month)

    if month == "JUNI":
        assert len(_night(world, 0)) == 1
        assert _night(world, 1) == [] and world.errors(3301) is None
        return
    assert _night(world, 0) == [] and world.errors(3301) is None
    assert _night(world, 1) == []
    line = world.errors(3301)
    assert line == (
        "Nicht ausgewertet: 1 Dokument oder Notiz. Die Auswertung dieser Akte ist zweimal "
        "gescheitert (25.11.2026, die KI-Sitzung ist mit einem Fehler abgebrochen) und ruht "
        "deshalb. Stichwörter und Angaben daraus fehlen. Bitte einmal anfordern, dass "
        "der Vorgang neu gelesen wird. Kommt diese Zeile danach "
        "wieder, bitte den Administrator informieren.\n"
    )
    assert all(line.strip() in page for page in world.pages(3301))
    attempts = [v.result for v in world.attempts() if v.unit.step is STEP.DOCUMENTS]
    assert attempts == [RESULT.ERROR] * 2
    assert _night(world, 2) == [] and world.errors(3301) == line


@pytest.mark.parametrize("month", ["JUN\u0130", "JUNI"])
def test_failed_date_calculation_holds_up_neither_request_nor_other_dossiers(world, month):
    """Without facts on the page the documents are the last step of a request for a filled dossier.
    If their dates cannot be calculated, the request ends after two attempts and the night work of
    another dossier goes on."""
    world.ai.behavior = lambda job: (
        domain.AiAnswer(text="=== 1\nkeywords: Lieferung\n=== end")
        if job.task_type == document_ai.TASK_TYPE
        else None
    )
    _case_with_month(world, 3301, month)
    world.round(NIGHT - timedelta(days=1))
    assert world.filled(3301)
    world.fake_clock.places(DAY)
    world.case(3302)
    world.request(3301)
    run_module.case(world.location.config, "3301")

    world.round(DAY + timedelta(minutes=5))
    world.round(DAY + timedelta(minutes=10))

    assert world.located() == []
    good = month == "JUNI"
    end = "ist aufbereitet" if good else "nicht möglich"
    assert world.title(3301) == f"Akte 3301 {end}"
    assert (world.errors(3301) is None) is good
    assert world.ai.types().count(document_ai.TASK_TYPE) == good
    world.round(NIGHT)
    assert world.filled(3302)


def test_documents_succeed_later_and_the_snippet_goes(tmp_path, monkeypatch):
    """A new document joins, the next documents step succeeds: file and lines are gone."""
    world = _given_up_documents(tmp_path, monkeypatch, count=1)
    _quote_added(world, 3301)
    world.ai.behavior = _facts_answer

    assert len(_night(world, 2)) == 1

    assert world.errors(3301) is None
    assert not (dossier_parts.parts_folder(world.dossier(3301)) / "errors.md").exists()
    assert not any(NOT_EVALUATED in page for page in world.pages(3301))


def test_nothing_given_up_is_open_any_more(tmp_path, monkeypatch):
    """The documents are no longer open (as after deleting them) and no documents step runs: the
    snippet goes all the same."""
    world = _given_up_documents(tmp_path, monkeypatch, count=2)
    work_dir = world.start.work_dir
    case = manifest.read(work_dir, world.dossier_id(3301))
    version = ai_jobs.version(ai_features.features(world.setting).switch.facts_value)
    for file in case.files:
        ai_cache.facts_save(
            world.book(),
            checksum=file.checksum,
            facts={},
            job=version,
            total_look_up=False,
            model="test",
        )
        ai_cache.keywords_save(
            world.book(), checksum=file.checksum, keywords=["Lieferung"], model="test"
        )

    assert _night(world, 2) == []

    assert world.errors(3301) is None
    assert not any(NOT_EVALUATED in page for page in world.pages(3301))


@pytest.mark.parametrize("how", ["request", "by hand"])
def test_asked_anew_the_snippet_goes_at_once(tmp_path, monkeypatch, how):
    """A request and "once more" by hand remove the line before the AI runs again; if it then
    succeeds, it stays away."""
    world = _given_up_documents(tmp_path, monkeypatch)

    if how == "request":
        world.request(3301)
    else:
        run_module.case(world.location.config, "3301")

    assert world.errors(3301) is None
    assert not any(NOT_EVALUATED in page for page in world.pages(3301))
    world.ai.behavior = _facts_answer
    assert len(_night(world, 2)) == 1
    assert world.errors(3301) is None
    assert not any(NOT_EVALUATED in page for page in world.pages(3301))


def test_asked_anew_and_failed_twice_the_snippet_comes_back(tmp_path, monkeypatch):
    world = _given_up_documents(tmp_path, monkeypatch)
    world.request(3301)
    done = key_facts.execute
    failed = key_facts.SessionEnd(result=RESULT.ERROR)
    monkeypatch.setattr(key_facts, "execute", lambda *a, **m: failed)
    _night(world, 2)
    assert world.errors(3301) is None and world.located() == ["3301"]
    monkeypatch.setattr(key_facts, "execute", done)

    seen = []
    finish = requests.dossier_finish

    def finished(*arguments, **more):
        seen.append((world.errors(3301), NOT_EVALUATED in world.pages(3301)[1]))
        return finish(*arguments, **more)

    monkeypatch.setattr(requests, "dossier_finish", finished)
    _night(world, 3)

    [(line, in_web_page)] = seen  # both before the end of the request is reported
    assert line.startswith(NOT_EVALUATED) and in_web_page
    assert "27.11.2026" in line
    assert world.title(3301) == "Akte 3301 ist aufbereitet"


def test_dossier_session_succeeds_and_the_snippet_stays(tmp_path, monkeypatch):
    """The initial fill succeeds after the documents were given up: `edit.md` goes, the snippet of
    the documents stays."""
    world = _documents_world(tmp_path, monkeypatch, bundle=10)
    _case_with_documents(world, 3301, 1)
    world.ai.behavior = _unusable(STEP.DOCUMENTS, STEP.INITIAL_FILL)
    _night(world, 0)
    _night(world, 1)

    # Both side by side: neither is taken for the other.
    edit, errors = world.edit(3301), world.errors(3301)
    assert edit.startswith("Nicht möglich: ")
    assert errors.startswith("Nicht ausgewertet: 1 Dokument ")
    assert errors.strip() in world.pages(3301)[1]
    report = quota_report.quota_report(world.location.config, load=world.ai.load).text
    assert edit.strip() in report and NOT_EVALUATED not in report

    _quote_added(world, 3301)  # a further core document: the initial fill counts anew
    case = manifest.read(world.start.work_dir, world.dossier_id(3301))
    renamed = [
        dataclasses.replace(f, rel_path="Vertrag neu.txt", name="Vertrag neu.txt")
        if f.name == "Angebot.txt"
        else f
        for f in case.files
    ]
    manifest.write(world.start.work_dir, dataclasses.replace(case, files=tuple(renamed)))
    world.ai.behavior = _unusable(STEP.DOCUMENTS)
    _night(world, 2)
    _night(world, 3)

    assert world.filled(3301) and world.edit(3301) is None
    assert world.errors(3301).startswith("Nicht ausgewertet: 2 Dokumente ")
    page, _ = world.pages(3301)
    assert "Nicht möglich:" not in page and NOT_EVALUATED in page


def test_both_lines_stand_on_the_page(tmp_path, monkeypatch):
    """The dossier is prepared, then documents and an update are given up: both lines in the one
    section."""
    world = _given_up_documents(tmp_path, monkeypatch)
    line = "Nicht möglich: Akte am 25.11. zweimal nicht aufbereitet — preset."
    folder = world.dossier(3301)
    dossier_parts.change(
        folder, lambda _: dossier_parts.Change(texts={dossier_parts.EDIT: line + "\n"})
    )
    dossier_publish.maintain(
        folder,
        dossier_id=world.dossier_id(3301),
        values=dossier_publish.values(world.setting),
    )
    page, _ = world.pages(3301)
    assert f"{line}\n\n{world.errors(3301)}" in page
    assert page.count("## Bearbeitung durch den Scan-Rechner") == 1


def test_second_attempt_crashed(tmp_path, monkeypatch):
    """The AI process died in the second attempt: no documents step runs any more, the next round
    still writes the line."""
    world = _documents_world(tmp_path, monkeypatch, bundle=10)
    _case_with_documents(world, 3301, 1)
    world.ai.behavior = _unusable(STEP.DOCUMENTS)
    _night(world, 0)
    [failed] = [a for a in world.attempts() if a.unit.step is STEP.DOCUMENTS]
    ledger.attempt_begin(
        world.book(), kind="ai", dossier_id=failed.dossier_id, run="ai-died", unit=failed.unit
    )

    assert _night(world, 1) == []

    assert "die KI-Sitzung ist abgestürzt) und ruht" in world.errors(3301)


def test_given_up_look_up_stays_quiet_and_keeps_the_snippet(tmp_path, monkeypatch):
    """The look-up of a total counts as a documents step in the ledger: given up it says nothing,
    succeeded it does not remove the line on the given-up documents."""
    world = _documents_world(tmp_path, monkeypatch)
    _case_with_documents(world, 3301, 1)
    unusable = domain.AiAnswer(text="unusable")
    world.ai.behavior = lambda job: unusable if _is_look_up(job) else _quote_answer(job)
    for day in range(3):
        _night(world, day)
    assert world.errors(3301) is None
    assert not any(NOT_EVALUATED in page for page in world.pages(3301))

    _case_with_documents(world, 3302, 1)

    def behavior(job: domain.AiJob) -> domain.AiAnswer | None:
        if job.task_type == document_ai.TASK_TYPE and " zu 3302." in job.text:
            return unusable
        return _quote_answer(job)

    world.ai.behavior = behavior
    for day in (3, 4):
        _night(world, day)
    line = world.errors(3302)
    assert line.startswith("Nicht ausgewertet: 1 Dokument ")
    quote = _quote_added(world, 3302)
    _night(world, 5)
    _night(world, 6)

    assert ai_cache.facts_load(world.book())[quote].total_look_up
    assert world.errors(3302) == line
    assert all(NOT_EVALUATED in page for page in world.pages(3302))


def test_snippet_not_writable_does_not_stop_the_round(tmp_path, monkeypatch):
    """The line cannot be written: the round goes on; the next one makes up for it."""
    world = _documents_world(tmp_path, monkeypatch, bundle=10)
    _case_with_documents(world, 3301, 1)
    world.ai.behavior = _unusable(STEP.DOCUMENTS)
    _night(world, 0)
    with monkeypatch.context() as patch:
        patch.setattr(document_errors.dossier_publish, "change", _raise_os_error)
        assert len(_night(world, 1)) == 1
    assert world.errors(3301) is None

    assert _night(world, 2) == []
    assert world.errors(3301).startswith(NOT_EVALUATED)


def _raise_os_error(*_arguments, **_more):
    raise OSError("preset")


# --- Key facts, update, refill given up: `_Parts/edit.md` ----------------------------------------

KEY_FACTS_ANSWER = "=== reason\nappointments: Abnahme\n=== end"
CRASHED = "die KI-Sitzung ist abgestürzt"


def _all_steps_answer(job: domain.AiJob) -> domain.AiAnswer | None:
    if job.task_type == STEP.KEY_FACTS:
        return domain.AiAnswer(text=KEY_FACTS_ANSWER)
    return _quote_answer(job)


def _prepared_dossier(tmp_path, monkeypatch) -> World:
    """A prepared dossier with real key facts, nothing is due any more."""
    real = key_facts.execute
    world = _documents_world(tmp_path, monkeypatch, bundle=10)
    monkeypatch.setattr(key_facts, "execute", real)
    _case_with_documents(world, 3301, 1)
    world.ai.behavior = _all_steps_answer
    _night(world, 0)
    assert world.filled(3301) and _due_items(world, 0) == {}
    return world


def _due_items(world: World, day: int) -> dict[domain.AiStep, task_list.Item]:
    items = task_list.build(
        world.setting,
        world.book(),
        now=FIRST_NIGHT + timedelta(days=day),
        switch=ai_features.features(world.setting).switch,
    )
    return {item.step: item for item in items.item}


def _state_set(world: World, **state: Any) -> None:
    dossier_parts.change(world.dossier(3301), lambda _: dossier_parts.Change(state=state))


def _make_due(world: World, step: domain.AiStep) -> None:
    if step is STEP.KEY_FACTS:
        _state_set(world, facts_fingerprint=checksum.from_bytes(b"older"))
    elif step is STEP.UPDATE:
        _state_set(world, base=[], still_not_incorporated="2026-11-20")
    else:
        (dossier_parts.parts_folder(world.dossier(3301)) / "key_figures.json").write_text("")


def _process_died(world: World, step: domain.AiStep, day: int) -> None:
    """The AI process ends in the middle of the step: its attempt stays open."""
    world.fake_clock.places(FIRST_NIGHT + timedelta(days=day))
    item = _due_items(world, day)[step]
    ledger.attempt_begin(
        world.book(),
        kind="ai",
        dossier_id=item.dossier_id,
        run=f"ai-died-{day}",
        unit=domain.AttemptAi(step=step, inputs=item.inputs),
    )


def _published(monkeypatch) -> list[Path]:
    """The dossiers whose parts are written from now on."""
    written = []
    change = dossier_publish.change

    def noted(dossier, *arguments, **more):
        written.append(dossier)
        return change(dossier, *arguments, **more)

    monkeypatch.setattr(dossier_publish, "change", noted)
    return written


@pytest.mark.parametrize(
    ("step", "what"),
    [
        (STEP.KEY_FACTS, "Akte am 26.11. zweimal nicht aufbereitet"),
        (STEP.UPDATE, "Unterlagen vom 20.11. am 26.11. zweimal nicht eingearbeitet"),
        (STEP.REFILL, "Akte am 26.11. zweimal nicht aufbereitet"),
    ],
)
def test_process_died_twice_stands_in_the_dossier(tmp_path, monkeypatch, step, what):
    """No session is left that could write the line: the next round does, and only once."""
    world = _prepared_dossier(tmp_path, monkeypatch)
    _make_due(world, step)
    _process_died(world, step, 1)
    _process_died(world, step, 2)
    assert world.edit(3301) is None

    _night(world, 3)

    assert world.ai.jobs == []  # given up stays given up
    line = world.edit(3301)
    assert line == f"Nicht möglich: {what} — {CRASHED}.\n"
    assert all(line.strip() in page for page in world.pages(3301))
    report = quota_report.quota_report(world.location.config, load=world.ai.load).text
    assert line.strip() in report

    written = _published(monkeypatch)
    _night(world, 4)
    assert written == [] and world.edit(3301) == line


def test_line_that_does_not_fit_the_ledger_is_replaced(tmp_path, monkeypatch):
    world = _prepared_dossier(tmp_path, monkeypatch)
    _make_due(world, STEP.UPDATE)
    _process_died(world, STEP.UPDATE, 1)
    _process_died(world, STEP.UPDATE, 2)
    old = "Nicht möglich: Akte am 01.10. zweimal nicht aufbereitet — preset.\n"
    dossier_parts.change(
        world.dossier(3301), lambda _: dossier_parts.Change(texts={dossier_parts.EDIT: old})
    )

    _night(world, 3)

    assert "Unterlagen vom 20.11. am 26.11." in world.edit(3301)


def test_process_died_once_writes_nothing(tmp_path, monkeypatch):
    world = _prepared_dossier(tmp_path, monkeypatch)
    _make_due(world, STEP.KEY_FACTS)
    _process_died(world, STEP.KEY_FACTS, 1)
    world.ai.release = _no()

    items = task_list.build(
        world.setting,
        world.book(),
        now=FIRST_NIGHT + timedelta(days=2),
        switch=ai_features.features(world.setting).switch,
    )
    assert items.not_possible == ()
    _night(world, 2)

    assert world.edit(3301) is None


def test_line_of_a_failed_session_is_the_one_of_the_ledger(tmp_path, monkeypatch):
    """A session that failed writes its line itself: the next round has nothing to correct."""
    world = _prepared_dossier(tmp_path, monkeypatch)
    _make_due(world, STEP.KEY_FACTS)
    _make_due(world, STEP.UPDATE)
    world.ai.behavior = _unusable(STEP.KEY_FACTS, STEP.UPDATE)
    _night(world, 1)
    _night(world, 2)
    line = world.edit(3301)
    assert line.startswith("Nicht möglich: Unterlagen vom 20.11. am 26.11.")

    written = _published(monkeypatch)
    _night(world, 3)
    assert written == [] and world.edit(3301) == line


def _new_quote(world: World) -> None:
    """A quote with a total of its own joins the case: the facts change, the core documents do
    not."""
    _quote_added(world, 3301)

    def behavior(job: domain.AiJob) -> domain.AiAnswer | None:
        answer = _all_steps_answer(job)
        if answer is None:
            return None
        return dataclasses.replace(answer, text=answer.text.replace("12.000", "15.000"))

    world.ai.behavior = behavior


def test_key_facts_succeed_later_and_the_line_goes(tmp_path, monkeypatch):
    world = _prepared_dossier(tmp_path, monkeypatch)
    _make_due(world, STEP.KEY_FACTS)
    _process_died(world, STEP.KEY_FACTS, 1)
    _process_died(world, STEP.KEY_FACTS, 2)
    _night(world, 3)
    line = world.edit(3301).strip()

    _new_quote(world)
    _night(world, 4)
    _night(world, 5)  # given up when that list was built: the key facts follow now

    assert STEP.KEY_FACTS in world.ai.types()
    assert world.edit(3301) is None
    assert not any("Nicht möglich:" in page for page in world.pages(3301))
    report = quota_report.quota_report(world.location.config, load=world.ai.load).text
    assert line not in report


def test_key_facts_succeed_and_the_given_up_update_keeps_its_line(tmp_path, monkeypatch):
    """Both given up, then the key facts succeed: the line of the update stands in the dossier at
    the end of the same round."""
    world = _prepared_dossier(tmp_path, monkeypatch)
    _make_due(world, STEP.KEY_FACTS)
    _make_due(world, STEP.UPDATE)
    for step, day in ((STEP.KEY_FACTS, 1), (STEP.KEY_FACTS, 2), (STEP.UPDATE, 3), (STEP.UPDATE, 4)):
        _process_died(world, step, day)
    _night(world, 5)
    assert "am 26.11." in world.edit(3301)  # the key facts, first in the order of the steps

    _new_quote(world)
    _night(world, 6)
    _night(world, 7)  # given up when that list was built: the key facts follow now

    assert STEP.KEY_FACTS in world.ai.types() and STEP.UPDATE not in world.ai.types()
    line = world.edit(3301)
    assert line == (
        f"Nicht möglich: Unterlagen vom 20.11. am 28.11. zweimal nicht eingearbeitet — {CRASHED}.\n"
    )
    assert all(line.strip() in page for page in world.pages(3301))


def test_line_not_writable_does_not_stop_the_round(tmp_path, monkeypatch):
    world = _prepared_dossier(tmp_path, monkeypatch)
    _make_due(world, STEP.UPDATE)
    _process_died(world, STEP.UPDATE, 1)
    _process_died(world, STEP.UPDATE, 2)
    with monkeypatch.context() as patch:
        patch.setattr(dossier_publish, "change", _raise_os_error)
        assert world.round(FIRST_NIGHT + timedelta(days=3)).end is END.FINISHED
    assert world.edit(3301) is None

    _night(world, 4)
    assert CRASHED in world.edit(3301)
