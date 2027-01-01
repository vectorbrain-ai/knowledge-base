"""Tests for the round with several agents (`flows.ai_round`, quota calculator with `agents`).

The task list is given by the test; every step on it is a stand-in with one real session
(`ai_session`), so that question, running session, attempt and fault come about as in operation. The
AI of the test answers only when the test lets it. No fixed waiting times: every wait has a
deadline after which the test fails, and at the end of each test no agent may be left.
"""

import contextlib
import dataclasses
import logging
import sys
import threading
import time
import types
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest

from tests import connector_example, quota_example
from tests.test_ai_round import (
    DORMANT,
    PARTS,
    World,
    _case_with_documents,
    _documents_world,
    _facts_answer,
    _loop,
    _own_legacy_window,
    _world,
)
from vbkb import domain
from vbkb.base import clock, locks, processes
from vbkb.config import locations
from vbkb.flows import ai_agents, ai_round, requests
from vbkb.storage import ledger
from vbkb.tasks import (
    ai_session,
    document_ai,
    dossier_session,
    feedback,
    key_facts,
    parties_ai,
    task_list,
)

# Only a round that hangs reaches it; one on a machine with a slow disk may take 20 seconds.
DEADLINE_S = 60
DAY = datetime(2026, 11, 23, 10, 0)
NIGHT = datetime(2026, 11, 23, 23, 0)
STEP = domain.AiStep
RESULT = domain.Result
CATEGORY = domain.AiCategory
END = ai_round.End
YES = domain.AiRelease(allowed=True)
NO = domain.AiRelease(allowed=False, reason="Window full")


@dataclasses.dataclass
class Table:
    """The round on a given list, seen and steered by the test. An item is called after its dossier
    (a letter) and a number ("A1"); its session answers after `finish`."""

    world: Any
    agents: int | None = None
    items: list[task_list.Item] = dataclasses.field(default_factory=list)
    release: Callable[[domain.AiCategory], domain.AiRelease] = lambda _category: YES
    # Runs in the agent before its session, with the name of the item
    before: Callable[[str], None] = lambda _name: None

    def __post_init__(self) -> None:
        self.change = threading.Condition()  # guards everything below
        self.begun: list[str] = []
        self.running: list[str] = []
        self.done: list[str] = []
        self.most = 0
        self.twice: list[str] = []  # begun although a session of the dossier was running
        self.asked: list[domain.AiCategory] = []
        self.threads: set[threading.Thread] = set()
        self.passes = 0  # how often the thread of the round looked at its agents
        self.collected = 0
        self.free: dict[str, threading.Event] = {}
        self.thread: threading.Thread | None = None
        self.outcome: list[ai_round.Round | BaseException] = []

    # --- The list ---

    def item(self, name: str, category=CATEGORY.MAINTENANCE, step=STEP.INITIAL_FILL) -> None:
        self.items.append(
            task_list.Item(
                dossier_id=_dossier_id(name),
                dossier=self.world.location.work_dir / name[0],
                name=name,
                level=task_list.Level.MAINTENANCE,
                category=category,
                step=step,
                inputs=name,
            )
        )

    # --- Called by the round and its agents ---

    def may_launch(self, _settings, category, _size, task_type) -> domain.AiRelease:
        if task_type is None:  # the preliminary question of the round
            return YES
        with self.change:
            self.asked.append(category)
            self.change.notify_all()
        return self.release(category)

    def launch(self, _settings, job: domain.AiJob) -> domain.AiAnswer:
        name = job.text
        with self.change:
            if any(other[0] == name[0] for other in self.running):
                self.twice.append(name)
            self.begun.append(name)
            self.running.append(name)
            self.most = max(self.most, len(self.running))
            self.threads.add(threading.current_thread())
            self.change.notify_all()
        try:
            if not self.gate(name).wait(DEADLINE_S):
                raise AssertionError(f"{name} was never let go")
        finally:
            with self.change:
                self.running.remove(name)
                self.change.notify_all()
        return domain.AiAnswer(text="done")

    def step(self, settings, book, connector, item, *, run, names, **_values) -> ai_session.Session:
        self.before(item.name)
        session = ai_session.execute(
            settings,
            book,
            connector,
            dossier_id=item.dossier_id,
            step=item.step,
            inputs=item.inputs,
            category=item.category,
            run=run,
            job=lambda: domain.AiJob(task_type=item.step, text=item.name),
            evaluate=lambda text: text,
            names=names,
        )
        if session.result is RESULT.OK:
            with self.change:
                self.done.append(item.name)
                self.change.notify_all()
        return session

    # --- Steering ---

    def gate(self, name: str) -> threading.Event:
        with self.change:
            return self.free.setdefault(name, threading.Event())

    def finish(self, *names: str) -> None:
        for name in names:
            self.gate(name).set()

    def until(self, condition: Callable[[], Any], what: str) -> None:
        with self.change:
            fulfilled = self.change.wait_for(condition, DEADLINE_S)
            state = f"begun {self.begun}, running {self.running}, asked {len(self.asked)}"
        assert fulfilled, f"{what}: {state}, {self.outcome}"

    def until_begun(self, *names: str) -> None:
        """Until exactly these sessions have begun, in any order."""
        self.until(lambda: len(self.begun) >= len(names), f"waiting for {names}")
        assert sorted(self.begun) == sorted(names)

    def until_looked(self) -> None:
        """Until the round has looked twice more: whatever it would start now, it has started."""
        with self.change:
            goal = self.passes + 2
        self.until(lambda: self.passes >= goal, "the round no longer looks")

    def until_collected(self, count: int) -> None:
        self.until(lambda: self.collected >= count, f"waiting for {count} agents to end")
        self.until_looked()

    # --- The round ---

    def begin(self) -> None:
        """The round in a thread of its own, so that the test can steer it."""

        def run() -> None:
            try:
                self.outcome.append(self.world.round(NIGHT, load=self.load))
            except BaseException as error:
                self.outcome.append(error)

        self.thread = threading.Thread(target=run, name="round", daemon=True)
        self.thread.start()

    def end(self) -> ai_round.Round:
        self.thread.join(DEADLINE_S)
        assert not self.thread.is_alive(), f"the round hangs: running {self.running}"
        [outcome] = self.outcome
        assert isinstance(outcome, ai_round.Round), outcome
        return outcome

    def load(self, _name: str) -> domain.AiConnector:
        return dataclasses.replace(connector_example.connector(), launch=self.launch)

    def results(self) -> dict[str, domain.Result]:
        """The last result per item that ran."""
        return {v.unit.inputs: v.result for v in self.world.attempts()}


def _dossier_id(name: str) -> str:
    return f"{ord(name[0]):012x}"


@pytest.fixture
def table(tmp_path, monkeypatch):
    built = Table(_world(tmp_path, monkeypatch))
    calculator = quota_example.calculator(
        release=built.may_launch, recorded=[], agents=lambda _settings: built.agents
    )
    _mount(monkeypatch, calculator)
    monkeypatch.setattr(ai_round, "STEP_S", 0.02)
    monkeypatch.setattr(
        task_list, "build", lambda *a, **m: task_list.List(item=tuple(built.items), night=True)
    )
    monkeypatch.setattr(task_list, "still_open", lambda _round, _book, item, **m: item)
    monkeypatch.setattr(parties_ai, "after_dossier_session", lambda *a, **m: None)
    for module in (dossier_session, key_facts):

        def execute(*arguments, _end=module.SessionEnd, **values):
            session = built.step(*arguments, **values)
            return _end(result=session.result, session=session)

        monkeypatch.setattr(module, "execute", execute)

    move_up, collect = ai_round._SideBySide.move_up, ai_round._SideBySide.collect

    def counted(side_by_side) -> None:
        move_up(side_by_side)
        with built.change:
            built.passes += 1
            built.change.notify_all()

    def collected(side_by_side, done) -> None:
        collect(side_by_side, done)
        with built.change:
            built.collected += 1
            built.change.notify_all()

    monkeypatch.setattr(ai_round._SideBySide, "move_up", counted)
    monkeypatch.setattr(ai_round._SideBySide, "collect", collected)
    yield built
    built.finish(*(item.name for item in built.items))
    if built.thread is not None:
        built.thread.join(DEADLINE_S)
    left = [t for t in threading.enumerate() if t.name.startswith("agent ") or t is built.thread]
    for thread in left:
        thread.join(DEADLINE_S)
    alive = [t.name for t in left if t.is_alive()]
    if (built.world.location.log_folder / ledger.FILE_NAME).exists():
        ledger.close(built.world.book())
    assert alive == []


def _mount(monkeypatch, calculator: domain.QuotaCalculator) -> None:
    monkeypatch.setitem(sys.modules, quota_example.MODULE, quota_example.as_module(calculator))


# --- Number and order --------------------------------------------------------------------------


def test_never_more_than_allowed_and_never_two_on_one_dossier(table):
    """Three agents, five dossiers with two items each: as many sessions as allowed, never more,
    never two on one dossier, its items in the order of the list."""
    table.agents = 3
    for number, step in (("1", STEP.KEY_FACTS), ("2", STEP.INITIAL_FILL)):
        for dossier in "ABCDE":
            table.item(dossier + number, step=step)
    table.begin()

    for ended in range(10):
        dossiers = len({i.name[0] for i in table.items} - {n[0] for n in table.done if "2" in n})
        count = min(3, dossiers)
        table.until(lambda n=count: len(table.running) >= n, f"{count} sessions at once")
        first = table.running[0]
        table.finish(first)
        table.until(lambda n=ended: len(table.done) > n, f"{first} ends")
    round_ = table.end()

    assert round_.end is END.FINISHED and round_.worked
    assert table.most == 3
    assert table.twice == []
    assert sorted(table.begun) == sorted(i.name for i in table.items)
    assert all(table.begun.index(d + "1") < table.begun.index(d + "2") for d in "ABCDE")
    assert len(round_.edit) == 10
    assert set(table.results().values()) == {RESULT.OK}


def test_a_dossier_in_two_categories_is_passed_over_while_taken(table):
    """The second group of a dossier waits for the first one, the group behind it does not."""
    table.agents = 3
    table.item("A1")
    table.item("A2", CATEGORY.LEGACY)
    table.item("B1", CATEGORY.LEGACY)
    table.begin()
    table.until_begun("A1", "B1")
    table.until_looked()
    assert sorted(table.running) == ["A1", "B1"]

    table.finish("A1")
    table.until_begun("A1", "B1", "A2")
    table.finish("A2", "B1")
    assert table.end().end is END.FINISHED
    assert table.twice == []


def test_the_next_begins_as_soon_as_one_is_done(table):
    """The fourth dossier begins while two of the first three are still running."""
    table.agents = 3
    for name in ("A1", "B1", "C1", "D1"):
        table.item(name)
    table.begin()
    table.until_begun("A1", "B1", "C1")

    table.finish("B1")

    table.until_begun("A1", "B1", "C1", "D1")
    assert sorted(table.running) == ["A1", "C1", "D1"]
    table.finish("A1", "C1", "D1")
    round_ = table.end()
    assert round_.end is END.FINISHED
    # In the order in which they ended
    assert round_.edit[0].dossier_id == _dossier_id("B1")


def test_the_number_may_rise_and_fall_within_the_round(table):
    """1 → 3: two join. 3 → 1: nobody is stopped, and nobody moves up before only one place is
    taken."""
    table.agents = 1
    for name in ("A1", "B1", "C1", "D1", "E1"):
        table.item(name)
    table.begin()
    table.until_begun("A1")
    table.until_looked()
    assert table.begun == ["A1"]

    table.agents = 3
    table.until_begun("A1", "B1", "C1")

    table.agents = 1
    table.until_looked()
    assert sorted(table.running) == ["A1", "B1", "C1"]
    table.finish("A1")
    table.until_collected(1)
    table.finish("B1")
    table.until_collected(2)
    assert table.running == ["C1"] and len(table.begun) == 3

    table.finish("C1")
    table.until_begun("A1", "B1", "C1", "D1")
    table.until_looked()
    assert table.running == ["D1"]
    table.finish("D1", "E1")
    assert table.end().end is END.FINISHED
    assert set(table.results().values()) == {RESULT.OK} and len(table.results()) == 5


def test_order_of_the_categories_stays(table, monkeypatch):
    """Requests, then running work with its notes, then dormant cases. As long as the request
    lies in the inbox nothing else begins, though places are free."""
    monkeypatch.setattr(ai_round._Round, "request_located", lambda self: "R1" not in table.done)
    table.agents = 2
    table.item("R1", CATEGORY.REQUEST)
    table.item("A1")
    table.item("B1")
    table.item("A2", step=STEP.KEY_FACTS)  # "A" again, behind "B" in the list
    table.item("C1", CATEGORY.LEGACY)
    table.item("D1", CATEGORY.LEGACY)
    table.begin()
    table.until_begun("R1")
    table.until_looked()
    assert table.begun == ["R1"]

    table.finish("R1")
    table.until_begun("R1", "A1", "B1")
    table.finish("A1")
    table.until_begun("R1", "A1", "B1", "A2")
    table.until_looked()
    assert sorted(table.running) == ["A2", "B1"]
    table.finish("B1")
    table.until_begun("R1", "A1", "B1", "A2", "C1")
    table.finish("A2", "C1", "D1")

    assert table.end().end is END.FINISHED
    assert table.begun[-1] == "D1"


# --- A no of the calculator --------------------------------------------------------------------


def test_a_no_beside_others_locks_nothing(table):
    """The second session is refused while the first one runs: no lock, no fault, no failure.
    Nobody begins until the first one has ended. The refused dossier is through for this round, its
    dormant part included; the others go on."""
    table.agents = 2
    for name in ("A1", "B1", "C1"):
        table.item(name)
    for name in ("A2", "B2"):
        table.item(name, CATEGORY.LEGACY)
    table.release = lambda _category: NO if len(table.asked) == 2 else YES
    table.begin()
    table.until(lambda: len(table.asked) == 2 and len(table.begun) == 1, "one yes, one no")
    table.until_collected(1)
    [first] = table.begun
    refused = {"A1": "B1", "B1": "A1"}[first]
    assert len(table.asked) == 2
    assert table.world.lock_time == {}

    table.finish(*(item.name for item in table.items))
    round_ = table.end()

    assert round_.end is END.FINISHED and round_.worked
    assert sorted(table.begun[1:]) == sorted(["C1", first[0] + "2"])
    assert table.world.lock_time == {} and table.world.open() == {}
    assert table.results() == {
        first: RESULT.OK,
        refused: RESULT.ENVIRONMENT,
        "C1": RESULT.OK,
        first[0] + "2": RESULT.OK,
    }


def test_a_no_alone_locks_as_before(table):
    """Nobody else works: the category is locked until the time and the round ends with it."""
    until = NIGHT + timedelta(hours=2)
    table.agents = 1
    table.item("A1")
    table.item("B1")
    table.release = lambda _category: dataclasses.replace(NO, until=until)
    table.begin()

    round_ = table.end()

    assert (round_.end, round_.category, round_.until) == (END.WAIT, CATEGORY.MAINTENANCE, until)
    assert round_.reason == NO.reason and not round_.worked
    assert table.world.lock_time == {CATEGORY.MAINTENANCE: until}
    assert len(table.asked) == 1 and table.begun == []
    assert table.world.open() == {}


def test_two_refused_at_once_end_the_round(table):
    """Both agents stand before their question and both get a no: neither may take the other for
    the one still working. The second no counts as one without others, the round ends."""
    table.agents = 2
    table.item("A1")
    table.item("B1")
    together = threading.Barrier(2)
    table.before = lambda _name: together.wait(DEADLINE_S)
    table.release = lambda _category: NO
    table.begin()

    round_ = table.end()

    assert round_.end is END.WAIT and round_.category is CATEGORY.MAINTENANCE
    assert len(table.asked) == 2 and table.begun == []
    recheck = timedelta(minutes=table.world.setting.value("ai.new_check_min"))
    assert table.world.lock_time == {CATEGORY.MAINTENANCE: NIGHT + recheck}
    assert table.world.open() == {}
    assert set(table.results().values()) == {RESULT.ENVIRONMENT}


# --- Threads -----------------------------------------------------------------------------------


def test_the_hold_is_taken_and_released_by_the_main_thread(table, monkeypatch):
    """Windows notes the awake hold per thread: the thread of the round takes it while the agents
    work and releases it once they are done; no agent does."""
    events: list[tuple[str, threading.Thread, tuple[str, ...]]] = []

    def noted(event: str) -> None:
        with table.change:
            events.append((event, threading.current_thread(), tuple(table.running)))
            table.change.notify_all()

    @contextlib.contextmanager
    def held() -> Iterator[None]:
        noted("take")
        try:
            yield
        finally:
            noted("release")

    monkeypatch.setattr(processes, "awake_held", held)
    table.agents = 2
    table.item("A1")
    table.item("B1")
    table.begin()
    table.until_begun("A1", "B1")
    table.until(lambda: events, "the hold is taken while the sessions run")
    table.until_looked()
    assert [event for event, _, _ in events] == ["take"]

    table.finish("A1", "B1")
    table.end()

    assert [event for event, _, _ in events] == ["take", "release"]
    assert {thread for _, thread, _ in events} == {table.thread}
    assert events[-1][2] == ()
    assert table.thread not in table.threads


def test_without_a_number_no_thread_is_started(table, monkeypatch):
    """A calculator without `agents`: item by item in the order of the list, in the thread of the
    round, without groups."""
    _mount(monkeypatch, quota_example.calculator(release=table.may_launch, recorded=[]))

    def none(*_arguments) -> None:
        raise AssertionError("a thread was started")

    monkeypatch.setattr(ai_agents.Pool, "start", none)
    names = ["A1", "B1", "A2", "C1"]
    for name in names:
        table.item(name)
    table.finish(*names)

    round_ = table.world.round(NIGHT, load=table.load)

    assert round_.end is END.FINISHED and len(round_.edit) == 4
    assert table.begun == names
    assert table.threads == {threading.current_thread()}


# --- A no beside others, with real dossiers ----------------------------------------------------


class Dossiers:
    """Several agents on real dossiers with the real fresh check (`task_list.still_open`).
    `session` runs in the agent while its session counts as running, with the job; its answer is
    that of the AI, `None` stands for the usual one. "Hallo" is always answered."""

    def __init__(self, world: World, monkeypatch: pytest.MonkeyPatch, agents: int = 2) -> None:
        self.world = world
        self.agents = agents
        self.session: Callable[[domain.AiJob], domain.AiAnswer | None] = lambda _job: None
        # Runs in the thread of the round every time it has looked at its agents
        self.look: Callable[[ai_round._SideBySide], None] = lambda _side_by_side: None
        self.change = threading.Condition()  # guards everything below
        self.jobs: list[domain.AiJob] = []
        self.ends: list[tuple[str, feedback.State]] = []
        self.closing: frozenset[ai_round._Closing] = frozenset()  # as the round last saw it
        self.alone = 0  # how often in a row the round looked and only one agent worked
        self.collected = 0
        calculator = quota_example.calculator(
            release=self.may_launch, recorded=[], agents=lambda _settings: self.agents
        )
        _mount(monkeypatch, calculator)
        move_up, collect = ai_round._SideBySide.move_up, ai_round._SideBySide.collect
        finish = requests.dossier_finish

        def looked(side_by_side) -> None:
            move_up(side_by_side)
            self.look(side_by_side)
            with self.change:
                self.closing = side_by_side.common.closing_now()
                self.alone = self.alone + 1 if side_by_side.pool.count() == 1 else 0
                self.change.notify_all()

        def collected(side_by_side, done) -> None:
            collect(side_by_side, done)
            with self.change:
                self.collected += 1
                self.change.notify_all()

        def finished(round_, request, state, **more) -> None:
            self.ends.append((request.case, state))
            finish(round_, request, state, **more)

        monkeypatch.setattr(ai_round._SideBySide, "move_up", looked)
        monkeypatch.setattr(ai_round._SideBySide, "collect", collected)
        monkeypatch.setattr(requests, "dossier_finish", finished)
        monkeypatch.setattr(ai_round, "STEP_S", 0.02)
        # The clock of the world stands still and lets every wait for a short lock pass at once;
        # here threads really wait for each other, also for the ledger another one writes into.
        real = types.SimpleNamespace(**vars(clock))
        real.now = lambda: clock.now()
        real.monotonic, real.sleep = time.monotonic, time.sleep
        monkeypatch.setattr(locks, "clock", real)
        monkeypatch.setattr(ledger, "clock", real)

    def may_launch(self, _settings, _category, _size, _task_type) -> domain.AiRelease:
        return YES

    def launch(self, _settings, job: domain.AiJob) -> domain.AiAnswer:
        if job.task_type == "hello":
            return domain.AiAnswer(text="Hallo")
        with self.change:
            self.jobs.append(job)
            self.change.notify_all()
        return self.session(job) or _facts_answer(job) or domain.AiAnswer(text=PARTS)

    def load(self, _name: str) -> domain.AiConnector:
        return dataclasses.replace(connector_example.connector(), launch=self.launch)

    def until(self, condition: Callable[[], Any], what: str) -> None:
        with self.change:
            assert self.change.wait_for(condition, DEADLINE_S), f"waiting: {what}"

    def round(self, around: datetime) -> ai_round.Round:
        """A round in a thread of its own: if it hangs, the test fails. An abort goes on upwards."""
        outcome: list[ai_round.Round | BaseException] = []

        def run() -> None:
            try:
                outcome.append(self.world.round(around, load=self.load))
            except BaseException as error:
                outcome.append(error)

        thread = threading.Thread(target=run, name="round", daemon=True)
        thread.start()
        thread.join(DEADLINE_S)
        assert not thread.is_alive(), f"the round hangs: {self.types()}"
        if isinstance(outcome[0], BaseException):
            raise outcome[0]
        assert _agents() == []
        return outcome[0]

    def types(self, number: int | None = None) -> list[str]:
        """The task types of the sessions so far, those of one case or of all."""
        of = None if number is None else self.world.dossier_id(number)
        return [str(job.task_type) for job in self.jobs if of is None or job.dossier_id == of]


def _agents() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.startswith("agent ")]


class Refusal(Dossiers):
    """Two agents; the question `refuse` picks (its number, the task type) gets a no. The first
    session lasts until the refused agent is back at the round, so that the no always falls beside
    another one."""

    def __init__(self, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__(world, monkeypatch)
        self.refuse: Callable[[int, str], bool] = lambda number, _task_type: number == 2
        self.session = self.first_waits
        self._asked = 0

    def may_launch(self, _settings, _category, _size, task_type) -> domain.AiRelease:
        if task_type is None:
            return YES
        with self.change:
            self._asked += 1
            return NO if self.refuse(self._asked, task_type) else YES

    def first_waits(self, job: domain.AiJob) -> None:
        if job is self.jobs[0]:
            self.until(lambda: self.collected, "an agent comes back while the first session runs")

    def first_and_refused(self) -> tuple[int, int]:
        """The case whose session came first, and the other one of 3301 and 3302."""
        if self.jobs[0].dossier_id == self.world.dossier_id(3301):
            return 3301, 3302
        return 3302, 3301


@pytest.fixture
def close_book():
    """Closes the ledger of the worlds handed to it."""
    worlds: list[World] = []
    yield worlds.append
    for world in worlds:
        ledger.close(world.book())


def _no_failure(world: World) -> bool:
    return {a.result for a in world.attempts()} <= {RESULT.OK, RESULT.ENVIRONMENT}


def test_a_refused_request_waits_for_the_next_round(tmp_path, monkeypatch, close_book):
    """The second of two requests is refused beside the first: neither done nor failed, it stays
    in the inbox with "wartet", and nothing lower begins. The next round prepares it and
    reports it, once."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    refusal = Refusal(world, monkeypatch)
    for number in (3301, 3302, 3303):
        world.case(number)
    world.request(3301)
    world.request(3302)

    round_ = refusal.round(NIGHT)

    first, refused = refusal.first_and_refused()
    assert round_.end is END.FINISHED
    assert world.filled(first) and not world.filled(refused) and not world.filled(3303)
    assert refusal.ends == [(str(first), feedback.State.FINISHED)]
    assert world.located() == [str(refused)]
    assert "wartet" in world.title(refused)
    assert world.lock_time == {}

    assert refusal.round(NIGHT + timedelta(minutes=5)).end is END.FINISHED
    assert world.filled(refused) and world.filled(3303)
    assert refusal.ends[1:] == [(str(refused), feedback.State.FINISHED)]
    assert world.located() == []
    assert world.title(refused) == f"Akte {refused} ist aufbereitet"
    assert _no_failure(world)


def test_the_inbox_is_not_read_while_an_agent_reports(tmp_path, monkeypatch):
    """Windows refuses to open a file that is just being replaced or taken away. So the agents and
    the thread of the round go to the inbox and the notice board one after the other."""
    world = _world(tmp_path, monkeypatch)
    location = locations.compose(world.setting)
    round_ = ai_round._Round(world.setting, location, connector_example.connector(), {})
    order: list[str] = []
    writing, tried, let_go = threading.Event(), threading.Event(), threading.Event()

    class Noted:
        """The lock of the round; notes when somebody comes to it during the report."""

        lock = round_.post

        def __enter__(self) -> None:
            if writing.is_set():
                tried.set()
            self.lock.acquire()

        def __exit__(self, *_error: object) -> None:
            self.lock.release()

    def report(*_arguments, **_more) -> None:
        writing.set()
        assert let_go.wait(DEADLINE_S)
        order.append("reported")

    def read(*_arguments) -> list[domain.Request]:
        order.append("read")
        return []

    round_.post = Noted()
    monkeypatch.setattr(requests, "dossier_finish", report)
    monkeypatch.setattr(ai_round.inbox, "requests", read)
    request = domain.Request(file="1.json", type=domain.RequestType.HUB, case="1")
    reporter = threading.Thread(
        target=round_.request_end, args=(request, feedback.State.FINISHED), daemon=True
    )
    reader = threading.Thread(target=round_.request_located, daemon=True)
    reporter.start()
    assert writing.wait(DEADLINE_S)
    reader.start()
    came = tried.wait(DEADLINE_S)
    let_go.set()
    reporter.join(DEADLINE_S)
    reader.join(DEADLINE_S)

    assert came and order == ["reported", "read"]


def test_refused_work_follows_after_one_pause(tmp_path, monkeypatch, close_book):
    """Running work refused beside other work: not tried again in this round, prepared in the next
    one, which begins after exactly one tick; no failure."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    refusal = Refusal(world, monkeypatch)
    world.case(3301)
    world.case(3302)
    world.fake_clock.places(NIGHT)
    world.ai = refusal  # the AI process loads the connector from here

    _loop(world, monkeypatch, rounds=2)

    first, refused = refusal.first_and_refused()
    assert [(a.dossier_id, a.result) for a in world.attempts()].count(
        (world.dossier_id(refused), RESULT.ENVIRONMENT)
    ) == 1
    assert world.filled(first) and world.filled(refused)
    [run_of_no] = {a.run for a in world.attempts() if a.result is RESULT.ENVIRONMENT}
    [run_of_ok] = {
        a.run
        for a in world.attempts()
        if a.dossier_id == world.dossier_id(refused) and a.result is RESULT.OK
    }
    assert run_of_no != run_of_ok
    assert sum(world.fake_clock.pauses) == world.setting.value("times.tick_s")
    assert _no_failure(world)


def test_nothing_follows_refused_documents_in_the_round(tmp_path, monkeypatch, close_book):
    """The first bundle of a dossier is refused: its key facts and its initial fill do not go on
    without the documents. The next round reads them all, then fills."""
    world = _documents_world(tmp_path, monkeypatch)
    close_book(world)
    refusal = Refusal(world, monkeypatch)
    for number in (3301, 3302):
        _case_with_documents(world, number, 2)
        world.request(number)

    refusal.round(DAY)

    first, refused = refusal.first_and_refused()
    of_refused = world.dossier_id(refused)
    assert world.filled(first) and not world.filled(refused)
    assert not [job for job in refusal.jobs if job.dossier_id == of_refused]
    assert [a.unit.step for a in world.attempts() if a.dossier_id == of_refused] == [STEP.DOCUMENTS]
    assert refusal.ends == [(str(first), feedback.State.FINISHED)]
    assert world.located() == [str(refused)]

    refusal.round(DAY + timedelta(minutes=5))
    types_ = [job.task_type for job in refusal.jobs if job.dossier_id == of_refused]
    assert types_ == [document_ai.TASK_TYPE] * 2 + [str(STEP.INITIAL_FILL)]
    assert world.filled(refused) and world.located() == []
    assert refusal.ends[1:] == [(str(refused), feedback.State.FINISHED)]
    assert _no_failure(world)


def test_refused_parties_do_not_report_the_request_again(tmp_path, monkeypatch, close_book):
    """The request is through, only the parties behind it are refused: its end is reported and
    acknowledged once."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    refusal = Refusal(world, monkeypatch)
    for number in (3301, 3302):
        world.case(number)
        world.request(number)
    late = world.dossier_id(3302)
    refused = threading.Event()

    def refuse(_number: int, task_type: str) -> bool:
        return task_type == parties_ai.TASK_TYPE

    def session(job: domain.AiJob) -> None:
        if job.dossier_id == late and not refused.wait(DEADLINE_S):
            raise AssertionError("the parties of 3301 were not refused")

    def parties(round_, book, connector, item, _result, *, switch, run, names, values):
        if item.dossier_id == late:
            return None
        session = ai_session.execute(
            round_,
            book,
            connector,
            dossier_id=item.dossier_id,
            step=STEP.PARTIES,
            inputs="parties",
            category=item.category,
            run=run,
            job=lambda: domain.AiJob(task_type=parties_ai.TASK_TYPE, text="Who?"),
            evaluate=lambda text: text,
            names=names,
        )
        refused.set()
        return parties_ai.SessionEnd(result=session.result, session=session)

    refusal.refuse, refusal.session = refuse, session
    monkeypatch.setattr(parties_ai, "after_dossier_session", parties)

    round_ = refusal.round(DAY)

    assert round_.end is END.FINISHED
    assert sorted(refusal.ends) == [
        ("3301", feedback.State.FINISHED),
        ("3302", feedback.State.FINISHED),
    ]
    assert world.located() == [] and world.lock_time == {}
    assert [a.unit.step for a in world.attempts() if a.result is RESULT.ENVIRONMENT] == [
        STEP.PARTIES
    ]


class OnePlace(Dossiers):
    """The calculator allows one session at a time, though it names two agents as soon as the first
    session runs, that of the case `long`. Each of its sessions lasts until the round has twice
    seen it work alone: whoever the round starts beside it has been refused and collected by
    then."""

    def __init__(self, world: World, monkeypatch: pytest.MonkeyPatch, long: int) -> None:
        super().__init__(world, monkeypatch, agents=1)
        self.long = world.dossier_id(long)
        self.taken = False
        self.refused: list[str] = []  # the agents, each called after its dossier
        self.session = self.one

    def may_launch(self, _settings, _category, _size, task_type) -> domain.AiRelease:
        if task_type is None:
            return YES
        name = threading.current_thread().name.removeprefix("agent ")
        with self.change:
            if self.taken:
                self.refused.append(name)
                return NO
            self.taken = True
            return YES

    def one(self, job: domain.AiJob) -> None:
        assert self.jobs[0].dossier_id == self.long
        if job.dossier_id == self.long:
            with self.change:
                self.alone = 0
                self.agents = 2
            self.until(lambda: self.refused and self.alone >= 2, "the long case works alone")
        with self.change:
            self.taken = False


def test_a_long_dossier_takes_only_one_other_out_of_the_round(tmp_path, monkeypatch, close_book):
    """One place only, and a request with four bundles holds it: the second agent is refused once.
    The next one begins when the long dossier is through, not after each of its bundles."""
    world = _documents_world(tmp_path, monkeypatch)
    close_book(world)
    _case_with_documents(world, 3301, 4)
    world.request(3301)
    others = (3302, 3303, 3304, 3305)
    for number in others:
        world.case(number)
        world.request(number)
    place = OnePlace(world, monkeypatch, long=3301)
    refused: list[int] = []  # so many until the session of the long case with this place

    def session(job: domain.AiJob) -> None:
        place.one(job)
        if job.dossier_id == place.long:
            refused.append(len(place.refused))

    place.session = session

    round_ = place.round(DAY)

    assert round_.end is END.FINISHED and world.filled(3301)
    assert place.types(3301) == [document_ai.TASK_TYPE] * 4 + [str(STEP.INITIAL_FILL)]
    assert refused == [1] * 5
    assert not world.filled(3302)
    # Then two begin at once for the one place; which of them asks first is open
    assert any(world.filled(number) for number in others[1:])
    assert "3302" in world.located()
    assert world.lock_time == {} and _no_failure(world)


# --- The end of a round, with real dossiers ----------------------------------------------------


def test_a_request_stops_the_legacy_without_failed_attempts(tmp_path, monkeypatch, close_book):
    """A request comes while two dormant cases read their documents: both sessions finish and
    count, no further bundle begins, nothing fails. The next round begins with the request and
    then reads the rest."""
    world = _documents_world(tmp_path, monkeypatch)
    close_book(world)
    for number in (3301, 3302):
        _case_with_documents(world, number, 3, DORMANT)
    world.case(3303)
    dossiers = Dossiers(world, monkeypatch)

    def documents() -> list[str]:
        return [job.dossier_id for job in dossiers.jobs if job.task_type == document_ai.TASK_TYPE]

    def look(_side_by_side) -> None:
        # Both agents wait in their session, so nobody else is at the inbox now
        if len(set(documents())) == 2 and not world.located():
            world.request(3303)

    def session(job: domain.AiJob) -> None:
        if job.task_type == document_ai.TASK_TYPE:
            dossiers.until(
                lambda: ai_round._Closing.REQUEST in dossiers.closing, "the request closes"
            )

    dossiers.look, dossiers.session = look, session
    evening = datetime(2026, 11, 23, 21, 0)  # only the window of the dormant cases is open

    round_ = dossiers.round(evening)

    assert round_.end is END.FINISHED and round_.worked
    assert sorted(documents()) == sorted(world.dossier_id(n) for n in (3301, 3302))
    assert world.located() == ["3303"] and "wartet" in world.title(3303)
    assert _no_failure(world) and world.open() == {} and world.lock_time == {}

    before = len(dossiers.jobs)
    dossiers.look = lambda _side_by_side: None
    dossiers.session = lambda _job: None
    assert dossiers.round(evening + timedelta(minutes=5)).end is END.FINISHED
    assert dossiers.jobs[before].dossier_id == world.dossier_id(3303)
    assert world.title(3303) == "Akte 3303 ist aufbereitet" and world.located() == []
    for number in (3301, 3302):
        assert dossiers.types(number).count(document_ai.TASK_TYPE) == 3
    assert _no_failure(world)


def test_three_requests_run_at_the_same_time_and_report_each(tmp_path, monkeypatch, close_book):
    """Three requests, three agents: their sessions run at the same time and end together. Each
    one is reported and acknowledged once, no notice gets lost."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    numbers = (3301, 3302, 3303)
    for number in numbers:
        world.case(number)
        world.request(number)
    dossiers = Dossiers(world, monkeypatch, agents=3)
    together = threading.Barrier(3)
    during: list[str] = []

    def session(_job: domain.AiJob) -> None:
        if together.wait(DEADLINE_S) == 0:
            during.extend(world.title(number) for number in numbers)
        together.wait(DEADLINE_S)

    dossiers.session = session

    round_ = dossiers.round(DAY)

    assert round_.end is END.FINISHED and len(round_.edit) == 3
    assert len(during) == 3 and all("läuft" in title for title in during)
    assert sorted(dossiers.ends) == [(str(n), feedback.State.FINISHED) for n in numbers]
    for number in numbers:
        assert world.filled(number)
        assert world.title(number) == f"Akte {number} ist aufbereitet"
    assert world.located() == []


def test_an_outage_of_all_twice_costs_no_dossier_an_attempt(tmp_path, monkeypatch, close_book):
    """The AI fails while five sessions run, answers "Hallo", and fails for all five again: no
    dossier is to blame. One fault is open, the AI is not switched off; once it answers, all five
    are prepared."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    numbers = range(3301, 3306)
    for number in numbers:
        world.case(number)
    dossiers = Dossiers(world, monkeypatch, agents=5)
    # All five are running, then time passes: the sessions lie side by side in the ledger too
    together = threading.Barrier(
        5, action=lambda: world.fake_clock.before_places(timedelta(seconds=30))
    )

    def outage(_job: domain.AiJob) -> domain.AiAnswer:
        together.wait(DEADLINE_S)
        return domain.AiAnswer(error_type=domain.AiErrorType.ENVIRONMENT, reason="gone")

    dossiers.session = outage

    for time_, sessions in ((NIGHT, 5), (NIGHT + timedelta(minutes=5), 10)):
        assert dossiers.round(time_).end is END.CIRCUIT_BREAKER
        assert [a.result for a in world.attempts()] == [RESULT.ENVIRONMENT] * sessions
        assert len(dossiers.jobs) == sessions
        assert list(world.open()) == [domain.FaultTrigger.HALTED]
    faults = [e.event for e in ledger.fault_event(world.book())]
    # Opened, over with "Hallo", opened again: once per outage, not once per session
    assert faults == [
        domain.Event.FAULT_DETECT,
        domain.Event.FAULT_PAST,
        domain.Event.FAULT_DETECT,
    ]

    dossiers.session = lambda _job: None
    assert dossiers.round(NIGHT + timedelta(minutes=10)).end is END.FINISHED
    assert all(world.filled(number) for number in numbers) and world.open() == {}


def test_a_circuit_breaker_lets_the_sessions_finish(tmp_path, monkeypatch, close_book):
    """The AI fails for one of two sessions while two more dossiers wait: none of them begins. The
    other session finishes and counts, without a further bundle; the round ends as a circuit
    breaker."""
    world = _documents_world(tmp_path, monkeypatch)
    close_book(world)
    numbers = (3301, 3302, 3303, 3304)
    for number in numbers:
        _case_with_documents(world, number, 2)
        world.request(number)
    dossiers = Dossiers(world, monkeypatch)
    failing, other = world.dossier_id(3301), world.dossier_id(3302)
    together = threading.Barrier(2)

    def session(job: domain.AiJob) -> domain.AiAnswer | None:
        if len(dossiers.jobs) <= 2:
            together.wait(DEADLINE_S)
        if job.dossier_id == failing:
            return domain.AiAnswer(error_type=domain.AiErrorType.ENVIRONMENT, reason="gone")
        dossiers.until(lambda: dossiers.collected and dossiers.alone >= 2, "3301 is back")
        return None

    dossiers.session = session

    round_ = dossiers.round(DAY)

    assert round_.end is END.CIRCUIT_BREAKER
    assert sorted(job.dossier_id for job in dossiers.jobs) == sorted([failing, other])
    results = [(a.dossier_id, a.result) for a in world.attempts()]
    assert (failing, RESULT.ENVIRONMENT) in results and (other, RESULT.OK) in results
    assert _no_failure(world) and world.lock_time == {}
    assert list(world.open()) == [domain.FaultTrigger.HALTED]
    assert world.located() == [str(number) for number in numbers]


def test_a_circuit_breaker_no_agent_reports_closes_the_round(tmp_path, monkeypatch, close_book):
    """Three program errors in a row switch the AI off, but none of the three agents reports it:
    the round finds the open fault in the ledger. The fourth session finishes and counts, the
    fifth dossier does not begin."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    numbers = (3301, 3302, 3303, 3304, 3305)
    for number in numbers:
        world.case(number)
    dossiers = Dossiers(world, monkeypatch, agents=4)

    def fewer() -> None:  # so that nobody moves up before all three have failed
        dossiers.agents = 1

    together = threading.Barrier(4, action=fewer)

    def session(job: domain.AiJob) -> None:
        good = job is dossiers.jobs[0]
        if len(dossiers.jobs) <= 4:
            together.wait(DEADLINE_S)
            if not good:
                raise RuntimeError("a mistake in the program")
            dossiers.until(lambda: dossiers.collected == 3 and dossiers.alone >= 2, "three failed")

    dossiers.session = session

    round_ = dossiers.round(NIGHT)

    assert round_.end is END.CIRCUIT_BREAKER
    assert len(dossiers.jobs) == 4
    assert list(world.open()) == [domain.FaultTrigger.AI_FROM]
    results = [a.result for a in world.attempts()]
    assert results.count(RESULT.OK) == 1 and results.count(RESULT.ERROR) == 3
    assert [world.dossier_id(n) for n in numbers if world.filled(n)] == [
        dossiers.jobs[0].dossier_id
    ]


def test_an_unreadable_ledger_ends_the_round_loudly(tmp_path, monkeypatch, close_book):
    """One agent cannot read the ledger: the round fails, but only once the session beside it is
    through and counts; the case behind them does not begin."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    for number in (3301, 3302, 3303):
        world.case(number)
        world.request(number)
    dossiers = Dossiers(world, monkeypatch)
    broken = world.dossier_id(3301)
    still_open = task_list.still_open

    def checked(round_, book, item, **more):
        if item.dossier_id == broken:
            dossiers.until(lambda: dossiers.jobs, "3302 runs")
            raise ledger.NotReadable("broken")
        return still_open(round_, book, item, **more)

    monkeypatch.setattr(task_list, "still_open", checked)
    dossiers.session = lambda _job: dossiers.until(lambda: dossiers.collected, "3301 is back")

    round_ = dossiers.round(DAY)

    assert round_.end is END.FAILED and "broken" in round_.reason
    assert [job.dossier_id for job in dossiers.jobs] == [world.dossier_id(3302)]
    assert world.filled(3302) and not world.filled(3303)


def test_work_whose_time_is_over_does_not_begin(tmp_path, monkeypatch, close_book):
    """The quiet window ends while two sessions run: both finish, the third running case is
    skipped, the dormant one behind it still has its time."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    _own_legacy_window(world)
    for number in (3301, 3302, 3303):
        world.case(number)
    world.case(3304, time_=DORMANT)
    dossiers = Dossiers(world, monkeypatch)
    together = threading.Barrier(
        2, action=lambda: world.fake_clock.places(datetime(2026, 11, 24, 4, 1))
    )

    def session(_job: domain.AiJob) -> None:
        if len(dossiers.jobs) <= 2:
            together.wait(DEADLINE_S)

    dossiers.session = session

    round_ = dossiers.round(datetime(2026, 11, 24, 3, 50))

    assert round_.end is END.FINISHED and len(dossiers.jobs) == 3
    assert sum(world.filled(number) for number in (3301, 3302, 3303)) == 2
    assert world.filled(3304)
    assert _no_failure(world) and world.lock_time == {}


def test_an_unusable_number_is_reported_once(tmp_path, monkeypatch, close_book, caplog):
    """The calculator names no usable number: one agent, and one line in the log per round, though
    the round asks again and again."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    for number in (3301, 3302):
        world.case(number)
    dossiers = Dossiers(world, monkeypatch)
    dossiers.agents = "2"

    def session(_job: domain.AiJob) -> None:
        with dossiers.change:
            dossiers.alone = 0
        dossiers.until(lambda: dossiers.alone >= 3, "one agent works alone")

    dossiers.session = session

    with caplog.at_level(logging.INFO, logger="vbkb"):
        round_ = dossiers.round(NIGHT)

    assert round_.end is END.FINISHED and len(dossiers.jobs) == 2
    lines = [r.getMessage() for r in caplog.records if "number of agents" in r.getMessage()]
    assert lines == ["AI quota calculator: number of agents not usable ('2'); one agent."]


def test_list_too_old_lets_the_sessions_finish(tmp_path, monkeypatch, close_book):
    """The list gets older than an hour while two sessions run: both finish and count, no other
    dossier begins. The next round prepares the rest from a new list."""
    world = _world(tmp_path, monkeypatch)
    close_book(world)
    numbers = (3301, 3302, 3303, 3304)
    for number in numbers:
        world.case(number)
    dossiers = Dossiers(world, monkeypatch)
    together = threading.Barrier(
        2, action=lambda: world.fake_clock.before_places(timedelta(minutes=61))
    )

    def session(_job: domain.AiJob) -> None:
        together.wait(DEADLINE_S)
        dossiers.until(lambda: ai_round._Closing.LIST_OLD in dossiers.closing, "the list is old")

    dossiers.session = session

    round_ = dossiers.round(NIGHT)

    assert round_.end is END.FINISHED and round_.worked
    assert [edit.result for edit in round_.edit] == [RESULT.OK] * 2
    assert len(dossiers.jobs) == 2 and sum(world.filled(n) for n in numbers) == 2
    assert [a.result for a in world.attempts()] == [RESULT.OK] * 2

    dossiers.session = lambda _job: None
    assert dossiers.round(NIGHT + timedelta(minutes=66)).end is END.FINISHED
    assert len(dossiers.jobs) == 4 and all(world.filled(n) for n in numbers)


def test_an_error_in_one_agent_costs_only_its_item(tmp_path, monkeypatch, close_book):
    """A program error in the documents of one request, beside a running session: one failure for
    this item. Its own initial fill, the session beside it and the case behind them go on."""
    world = _documents_world(tmp_path, monkeypatch)
    close_book(world)
    numbers = (3301, 3302, 3303)
    for number in numbers:
        _case_with_documents(world, number, 1)
        world.request(number)
    dossiers = Dossiers(world, monkeypatch)
    broken = world.dossier_id(3301)
    together = threading.Barrier(2)

    def session(job: domain.AiJob) -> None:
        if len(dossiers.jobs) <= 2:
            together.wait(DEADLINE_S)
        if job.dossier_id == broken and job.task_type == document_ai.TASK_TYPE:
            raise RuntimeError("a mistake in the program")

    dossiers.session = session

    round_ = dossiers.round(DAY)

    assert round_.end is END.FINISHED and round_.worked
    failed = [a for a in world.attempts() if a.result is not RESULT.OK]
    assert [(a.dossier_id, a.unit.step, a.result) for a in failed] == [
        (broken, STEP.DOCUMENTS, RESULT.ERROR)
    ]
    assert all(world.filled(number) for number in numbers)
    assert dossiers.types(3303) == [document_ai.TASK_TYPE, str(STEP.INITIAL_FILL)]
    assert world.open() == {} and world.lock_time == {}


@pytest.mark.parametrize("where", ["agent", "round"])
def test_ctrl_c_leaves_no_round_hanging(tmp_path, monkeypatch, close_book, where):
    """Ctrl+C in an agent or in the thread of the round, while another session runs: the abort goes
    up at once, without waiting for that session, and no further one begins, not even the next
    bundle of the same dossier. The next round takes up what the abort left open, without a
    failure."""
    world = _documents_world(tmp_path, monkeypatch)
    close_book(world)
    numbers = (3301, 3302, 3303)
    for number in numbers:
        _case_with_documents(world, number, 2)
        world.request(number)
    dossiers = Dossiers(world, monkeypatch)
    together, let_go = threading.Barrier(2), threading.Event()

    def session(_job: domain.AiJob) -> None:
        if together.wait(DEADLINE_S) == 0 and where == "agent":
            raise KeyboardInterrupt
        assert let_go.wait(DEADLINE_S)

    def look(_side_by_side) -> None:
        if where == "round" and len(dossiers.jobs) == 2:
            raise KeyboardInterrupt

    dossiers.session, dossiers.look = session, look
    try:
        with pytest.raises(KeyboardInterrupt):
            dossiers.round(DAY)
        still_running = len(_agents())
    finally:
        let_go.set()
        for thread in _agents():
            thread.join(DEADLINE_S)
    assert _agents() == []
    assert still_running >= 1
    assert len(dossiers.jobs) == 2

    dossiers.session = lambda _job: None
    dossiers.look = lambda _side_by_side: None
    assert dossiers.round(DAY + timedelta(minutes=5)).end is END.FINISHED
    assert all(world.filled(number) for number in numbers)
    assert RESULT.ERROR not in {a.result for a in world.attempts()}
