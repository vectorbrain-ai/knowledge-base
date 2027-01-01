"""Tests for `tasks.task_list`: what the AI round is to do at which level and category.

The cases of the AI list, the delta, key facts, keywords, the project page and the parties, as
far as they concern the list; what the sessions themselves do is
checked by their workflows.
"""

import dataclasses
import json
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.addons.quota_brake import brake
from vbkb.base import catalog, checksum, clock
from vbkb.config import locations, registry, settings
from vbkb.render import ai_jobs
from vbkb.rules import (
    change,
    document_rule,
    facts_list,
    findings,
    tally_rule,
    time_rule,
    word_places,
)
from vbkb.storage import (
    ai_cache,
    dossier_parts,
    human_task,
    inbox,
    ledger,
    manifest,
    text_cache,
)
from vbkb.tasks import ai_features, dossier_assignment, dossier_publish, task_list

DAY = datetime(2026, 11, 23, 10, 0)  # Monday, working hours
NIGHT = datetime(2026, 11, 23, 23, 0)
CHANGE = datetime(2026, 11, 20, 9, 0)
RESTING = NIGHT - timedelta(days=300)
TYPE = "Projekt"
STEP = domain.AiStep
LEVEL = task_list.Level
CATEGORY = domain.AiCategory
END = task_list.End
OK = domain.Result.OK
ERROR = domain.Result.ERROR
WITHOUT = task_list.Switch()
FACTS = task_list.Switch(facts=True)
EVERYTHING = task_list.Switch(facts=True, parties=True)
CONTRACT = {"Vertrag.txt": "Vertrag über die Lieferung."}


def _snippet(part: str, field: str, kind: str = "text", **more: Any) -> dict[str, Any]:
    return {
        "part": part,
        "instruction": f"{part}.",
        "fields": [{"name": field, "type": kind}],
        **more,
    }


PAGE = [
    {
        "title": "Eckdaten",
        "source": "ai",
        "links": True,
        "snippet": [_snippet("key_figures", "x")],
    },
    {
        "title": "Worum es geht",
        "source": "ai",
        "snippet": [_snippet("about_what", "description", update=False)],
    },
    {"title": "Grundangaben", "source": "facts", "snippet": [_snippet("reason", "appointments")]},
]
CONFIG = {
    "dossier": {
        "page": PAGE,
        "header_fields": [{"name": "situation", "type": "value", "value_list": "situation"}],
        "value_lists": [{"name": "situation", "values": ["Offen", "Erledigt"]}],
    },
    "read": {"core_documents": ["Vertrag", "Auftrag"]},
}
FULL_PARTS = {"key_figures": {"x": "Lieferung"}, "about_what": {}, "header": {"situation": "Offen"}}


def _total(text: str) -> str:
    return checksum.from_bytes(text.encode("utf-8"))


def _id(number: int) -> str:
    return f"{number:012x}"


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(CHANGE)
    posed.insert(monkeypatch, clock)
    return posed


class World:
    """Memory, work folder and ledger with dossiers, manifests and texts for the list."""

    def __init__(
        self, root: Path, fake_clock: FakeClock, config: dict[str, Any] | None = None
    ) -> None:
        values = json.loads(json.dumps(CONFIG))
        for part, content in (config or {}).items():
            values.setdefault(part, {}).update(content)
        self.fake_clock = fake_clock
        self.locations = test_locations.fresh_locations(root, example=False, config=values)
        self.round = settings.for_round(settings.start(self.locations.config))
        self.book = ledger.open_ledger(self.round.start.log_folder)
        # dossier ID → path → (checksum, text, date, further fields of the manifest)
        self.files: dict[str, dict[str, tuple[str, str | None, datetime, dict[str, Any]]]] = {}
        self.occurrences: dict[str, manifest.Occurrences | None] = {}

    # --- Dossiers ---

    def name(self, number: int) -> str:
        return f"{number} Vorgang {number}"

    def folder(self, number: int) -> Path:
        return dossier_assignment.dossier_folder(self.round, TYPE, self.name(number))

    def dossier(
        self,
        number: int,
        files: dict[str, str | None] | None = None,
        *,
        filled: bool = False,
        base: list[str] | None = None,
        change: datetime = CHANGE,
        parts: dict[str, Any] | None = None,
        state: dict[str, Any] | None = None,
        keywords: bool = True,
    ) -> str:
        """A dossier with its manifest; `files`: path → text (`None` = without text). Filled
        means with a basis (default: all files) and valid AI parts; `keywords`: those of its
        files are already stored."""
        dossier_id = _id(number)
        folder = self.folder(number)
        folder.mkdir(parents=True)
        new = dossier_parts.new_state(
            self.round, kind=TYPE, num=str(number), name=f"Vorgang {number}", folder_path=folder
        )
        dossier_parts.state_create(folder, new)
        self.files[dossier_id] = {}
        for rel_path, text in (CONTRACT if files is None else files).items():
            self.file(number, rel_path, text, date=change, write=False, keywords=keywords)
        self.manifest_write(number)
        fields = dict(state or {})
        if filled:
            fields.setdefault("base", base if base is not None else self.totals(number))
            self.parts(number, {**FULL_PARTS, **(parts or {})})
        elif parts:
            self.parts(number, parts)
        if fields:
            self.state(number, **fields)
        return dossier_id

    def file(
        self,
        number: int,
        rel_path: str,
        text: str | None,
        *,
        date: datetime = CHANGE,
        total: str | None = None,
        write: bool = True,
        keywords: bool = True,
        **more: Any,
    ) -> str:
        total = total or _total(f"{number}/{rel_path}/{text}")
        self.files[_id(number)][rel_path] = (total, text, date, more)
        if text is not None:
            text_cache.store(
                self.round.start.work_dir,
                total,
                text_cache.Entry(kind="txt", text_source="plain_text", text=text, truncated=False),
            )
            if keywords:
                self.keywords(total)
        if write:
            self.manifest_write(number)
        return total

    def rel_path(self, number: int, rel_path: str) -> None:
        del self.files[_id(number)][rel_path]
        self.manifest_write(number)

    def total(self, number: int, rel_path: str) -> str:
        return self.files[_id(number)][rel_path][0]

    def totals(self, number: int) -> list[str]:
        return [total for total, *_ in self.files[_id(number)].values()]

    def manifest_write(self, number: int) -> None:
        dossier_id = _id(number)
        files = tuple(
            domain.ManifestEntry(
                rel_path=rel_path,
                name=rel_path.rsplit("/", 1)[-1],
                extension="txt",
                date=date,
                size=10,
                checksum=total,
                kind="txt",
                text_source=None if text is None else "plain_text",
                with_text=document_rule.has_text(text),
                **more,
            )
            for rel_path, (total, text, date, more) in self.files[dossier_id].items()
        )
        header = manifest.Header(
            dossier_id=dossier_id,
            dossier=self.name(number),
            type=TYPE,
            number=str(number),
            folder_name=f"{number}_Vorgang_{number}",
            folder_path=Path("P:/Vorgaenge") / f"{number}_Vorgang_{number}",
            folder_time=CHANGE,
            was_read=CHANGE,
            rating=change.rating(self.round.value),
        )
        case = manifest.Manifest(
            header=header, files=files, occurrences=self.occurrences.get(dossier_id)
        )
        manifest.write(self.round.start.work_dir, case)

    def parts(self, number: int, parts: dict[str, Any]) -> None:
        dossier_parts.change(self.folder(number), lambda _: dossier_parts.Change(parts=parts))

    def state(self, number: int, **fields: Any) -> None:
        dossier_parts.change(self.folder(number), lambda _: dossier_parts.Change(state=fields))

    def notes(self, number: int, *lines: str) -> tuple[human_task.Entry, ...]:
        text = "# Notizen\n\n## Änderungen an der Akte\n" + "".join(f"{z}\n" for z in lines)
        (self.folder(number) / human_task.NOTES).write_text(text, encoding="utf-8")
        return human_task.note_read(self.folder(number), dossier_publish.notes_blocks())

    # --- AI store and ledger ---

    def keywords(self, total: str) -> None:
        ai_cache.keywords_save(self.book, checksum=total, keywords=["Lieferung"], model="m")

    def facts(
        self,
        total: str,
        facts: dict[str, Any] | None = None,
        *,
        job: str = "a1",
        look_up: bool = False,
    ) -> None:
        ai_cache.facts_save(
            self.book,
            checksum=total,
            facts=facts if facts is not None else {"performance": "Lieferung"},
            job=job,
            total_look_up=look_up,
            model="m",
        )

    def ingest(self, dossier_id: str) -> None:
        attempt = ledger.attempt_begin(
            self.book,
            kind=domain.AttemptType.CASE,
            dossier_id=dossier_id,
            run="vorgang-20261120T090000-aaaaaa",
            unit=domain.AttemptCase(folder_name=dossier_id, state="s"),
        )
        ledger.attempt_finish(self.book, attempt.id, OK)

    def request(
        self,
        file: str,
        *,
        dossier_id: str | None,
        time_: datetime = CHANGE,
        ingest: bool = True,
    ) -> None:
        """A dossier request in the inbox; with a dossier as after the service: "once more"
        with its name and (with `ingest`) a successful ingest afterwards."""
        hub = locations.compose(self.round).inbox / "hub"
        hub.mkdir(parents=True, exist_ok=True)
        content = {"case": file[:-5], "computer": "PC1", "time": time_.isoformat()}
        (hub / file).write_text(json.dumps(content), encoding="utf-8")
        if dossier_id is not None:
            ledger.once_more_enter(self.book, dossier_id=dossier_id, who="PC1", request=file)
            if ingest:
                self.ingest(dossier_id)

    def ai(
        self,
        dossier_id: str,
        step: domain.AiStep,
        inputs: str,
        result: domain.Result,
        *,
        run: str = "ki_runde-20261120T090000-aaaaaa",
        reason: str | None = None,
    ) -> None:
        attempt = ledger.attempt_begin(
            self.book,
            kind=domain.AttemptType.AI,
            dossier_id=dossier_id,
            run=run,
            unit=domain.AttemptAi(step=step, inputs=inputs),
        )
        ledger.attempt_finish(self.book, attempt.id, result, reason)

    def case_read(
        self, dossier_id: str, run_type: str, when: datetime = datetime(2026, 11, 22, 9, 0)
    ) -> None:
        """A successful reading of the case at time `when` in a run of the run type."""
        beforehand = clock.now()
        self.fake_clock.places(when)
        run = f"{run_type}-20261122T090000-bbbbbb"
        ledger.event_enter(
            self.book,
            process=domain.Process.SERVICE,
            event=domain.Event.RUN_BEGIN,
            run=run,
            run_type=run_type,
        )
        attempt = ledger.attempt_begin(
            self.book,
            kind=domain.AttemptType.CASE,
            dossier_id=dossier_id,
            run=run,
            unit=domain.AttemptCase(folder_name=dossier_id, state="t"),
        )
        ledger.attempt_finish(self.book, attempt.id, OK)
        self.fake_clock.places(beforehand)

    # --- List ---

    def items(
        self,
        now: datetime = NIGHT,
        switch: task_list.Switch = WITHOUT,
        run: str | None = None,
    ) -> task_list.List:
        return task_list.build(self.round, self.book, now=now, switch=switch, run=run)


@pytest.fixture
def world(tmp_path: Path, fake_clock: FakeClock):
    built = World(tmp_path, fake_clock)
    yield built
    ledger.close(built.book)


def _short(items: task_list.List) -> list[tuple[str, Any, int]]:
    """Per item: dossier ID, step (or end) and level."""
    return [(p.dossier_id, p.step or p.end, int(p.level)) for p in items.item]


def _steps(items: task_list.List, dossier_id: str) -> list[Any]:
    return [p.step or p.end for p in items.item if p.dossier_id == dossier_id]


def _item(items: task_list.List, dossier_id: str, step: Any) -> task_list.Item:
    (hit,) = [p for p in items.item if p.dossier_id == dossier_id and p.step == step]
    return hit


# --- Day and night -------------------------------------------------------------------------------


def test_by_day_only_requests_at_night_documents_key_facts_update_initial_fill(
    world: World,
):
    """By day only level 1; at night first documents, then update before
    initial fill; keywords of a case read without a request only at night."""
    depth = world.dossier(3301, filled=True, keywords=False)
    world.case_read(depth, time_rule.RUN_TYPE_SWEEP)
    new = world.dossier(3302)
    old = world.dossier(3303, filled=True, base=[])
    requested = world.dossier(3304)
    world.request("3304.json", dossier_id=requested)

    day = world.items(DAY)
    assert not day.night
    assert _short(day) == [(requested, STEP.INITIAL_FILL, 1)]

    night = world.items(NIGHT)
    assert night.night
    assert _short(night) == [
        (requested, STEP.INITIAL_FILL, 1),
        (depth, STEP.DOCUMENTS, 2),
        (old, STEP.UPDATE, 2),
        (new, STEP.INITIAL_FILL, 4),
    ]


def test_rest_day_is_night(world: World):
    world.dossier(3301)
    sunday = datetime(2026, 11, 22, 11, 0)
    assert world.items(sunday).night
    assert _short(world.items(sunday)) == [(_id(3301), STEP.INITIAL_FILL, 4)]


def test_category_per_item():
    """Running cases are maintenance, resting ones legacy, whatever the step."""
    assert [(int(level), task_list.CATEGORY[level]) for level in LEVEL] == [
        (1, CATEGORY.REQUEST),
        (2, CATEGORY.MAINTENANCE),
        (3, CATEGORY.MAINTENANCE),
        (4, CATEGORY.MAINTENANCE),
        (5, CATEGORY.LEGACY),
        (6, CATEGORY.LEGACY),
        (7, CATEGORY.LEGACY),
    ]


def test_order_of_the_levels(tmp_path: Path, fake_clock: FakeClock):
    """All seven levels: request; of running cases documents, key facts and update, then refill,
    then initial fill; of resting cases first everything of the prepared ones, then the initial
    fill of the others, last their documents and key facts."""
    world = World(tmp_path, fake_clock, {"ai": {"legacy_prepare": True}})
    read = {"reason": {}}
    unprepared = world.dossier(3301, change=RESTING)
    prepared = world.dossier(3302, filled=True, base=[], change=RESTING, parts=read)
    gap = world.dossier(3303, filled=True, change=RESTING, parts={**read, "key_figures": None})
    new = world.dossier(3304)
    refill = world.dossier(3305, filled=True, parts={**read, "key_figures": None})
    on = world.dossier(3306, filled=True, base=[], parts=read)
    requested = world.dossier(3307)
    world.request("3307.json", dossier_id=requested)
    for number in (3303, 3305, 3306, 3307):
        world.facts(world.total(number, "Vertrag.txt"))
        world.state(number, facts_fingerprint=_fingerprint(world, number))
    world.parts(3307, read)

    items = world.items(NIGHT, FACTS)

    assert _short(items) == [
        (requested, STEP.INITIAL_FILL, 1),
        (new, STEP.DOCUMENTS, 2),
        (new, STEP.KEY_FACTS, 2),
        (on, STEP.UPDATE, 2),
        (refill, STEP.REFILL, 3),
        (new, STEP.INITIAL_FILL, 4),
        (prepared, STEP.DOCUMENTS, 5),
        (prepared, STEP.KEY_FACTS, 5),
        (prepared, STEP.UPDATE, 5),
        (gap, STEP.REFILL, 5),
        (unprepared, STEP.INITIAL_FILL, 6),
        (unprepared, STEP.DOCUMENTS, 7),
        (unprepared, STEP.KEY_FACTS, 7),
    ]
    assert [p.category for p in items.item] == [
        CATEGORY.REQUEST,
        *[CATEGORY.MAINTENANCE] * 5,
        *[CATEGORY.LEGACY] * 7,
    ]
    ledger.close(world.book)


def test_legacy_only_with_legacy_prepare(tmp_path: Path, fake_clock: FakeClock):
    """Without "legacy prepare" only the resting cases never prepared rest (levels 6 and 7);
    a resting one already prepared goes on (level 5)."""
    world = World(tmp_path, fake_clock, {"ai": {"legacy_prepare": False}})
    world.dossier(3301, change=RESTING)
    prepared = world.dossier(3302, filled=True, base=[], change=RESTING, parts={"reason": {}})
    assert world.round.value("ai.legacy_prepare") is False
    assert _short(world.items(NIGHT, FACTS)) == [
        (prepared, STEP.DOCUMENTS, 5),
        (prepared, STEP.KEY_FACTS, 5),
        (prepared, STEP.UPDATE, 5),
    ]
    ledger.close(world.book)


def _with_cutoff(root: Path, fake_clock: FakeClock, day: str, **ai: Any) -> World:
    return World(root, fake_clock, {"ai": {"legacy_prepare_from": day, **ai}})


def test_cutoff_date_leaves_out_what_is_older(tmp_path: Path, fake_clock: FakeClock):
    """Levels 6 and 7 only from the cutoff date on, which itself counts as new; the question of
    the AI page goes by the same rule. Without a cutoff date all of them come."""
    day = datetime(2026, 1, 27)
    for cutoff in ("2026-01-27", ""):
        world = _with_cutoff(tmp_path / (cutoff or "none"), fake_clock, cutoff)
        before = world.dossier(3301, change=day - timedelta(minutes=1))
        same = world.dossier(3302, change=day)
        after = world.dossier(3303, change=day + timedelta(days=1))
        expected = [after, same] if cutoff else [after, same, before]
        assert _short(world.items(NIGHT, FACTS)) == [
            *[(d, STEP.INITIAL_FILL, 6) for d in expected],
            *[(d, STEP.DOCUMENTS, 7) for d in expected],
            *[(d, STEP.KEY_FACTS, 7) for d in expected],
        ]
        ledger.close(world.book)
    just_before = day - timedelta(minutes=1)
    for number, (cutoff, newest, waits) in enumerate(
        [
            ("2026-01-27", just_before, False),
            ("2026-01-27", day, True),
            ("2026-01-27", day + timedelta(days=1), True),
            ("", just_before, True),
        ]
    ):
        world = _with_cutoff(tmp_path / f"single{number}", fake_clock, cutoff)
        world.dossier(3301, change=newest)
        assert task_list.initial_fill_waits(world.round, world.book, now=DAY) is waits
        ledger.close(world.book)


def test_cutoff_date_holds_neither_requests_nor_running_nor_prepared_cases(
    tmp_path: Path, fake_clock: FakeClock
):
    """A cutoff date after all files: only the resting case never prepared is left out."""
    world = _with_cutoff(tmp_path, fake_clock, "2026-12-31")
    world.dossier(3301, change=RESTING)
    requested = world.dossier(3302, change=RESTING)
    world.request("3302.json", dossier_id=requested)
    running = world.dossier(3303)
    prepared = world.dossier(3304, filled=True, base=[], change=RESTING)
    assert _short(world.items()) == [
        (requested, STEP.INITIAL_FILL, 1),
        (running, STEP.INITIAL_FILL, 4),
        (prepared, STEP.UPDATE, 5),
    ]
    ledger.close(world.book)


def test_old_case_with_a_new_file_stays_due(tmp_path: Path, fake_clock: FakeClock):
    """A file from after the cutoff date came into an old case: it is still on the list long after
    `times.active_days`, until the AI has got to it."""
    world = _with_cutoff(tmp_path, fake_clock, "2026-01-01")
    taken_up = world.dossier(3301, change=datetime(2019, 5, 6))
    assert world.items().item == ()
    world.file(3301, "Nachtrag.txt", "Nachtrag.", date=CHANGE)
    assert _short(world.items()) == [(taken_up, STEP.INITIAL_FILL, 4)]
    later = NIGHT + timedelta(days=100)
    assert _short(world.items(later)) == [(taken_up, STEP.INITIAL_FILL, 6)]
    ledger.close(world.book)


def test_cutoff_date_changes_nothing_without_legacy_prepare(tmp_path: Path, fake_clock: FakeClock):
    world = _with_cutoff(tmp_path, fake_clock, "2026-01-01", legacy_prepare=False)
    world.dossier(3301, change=RESTING)  # after the cutoff date, but it rests like all others
    assert world.items().item == ()
    ledger.close(world.book)


def test_refill_of_a_resting_case_is_legacy(world: World):
    dossier = world.dossier(3301, filled=True, change=RESTING, parts={"key_figures": None})
    (item,) = world.items().item
    assert (item.dossier_id, item.step) == (dossier, STEP.REFILL)
    assert (item.level, item.category) == (LEVEL.LEGACY, CATEGORY.LEGACY)


@pytest.mark.parametrize(
    ("now", "running", "resting"),
    [
        (datetime(2026, 11, 23, 23, 0), True, True),  # quiet window only
        (datetime(2026, 11, 24, 2, 0), True, True),  # both
        (datetime(2026, 11, 24, 7, 0), False, True),  # legacy window only
        (datetime(2026, 11, 24, 10, 0), False, False),  # neither
        (datetime(2026, 11, 25, 10, 0), False, True),  # free day of the legacy window
        (datetime(2026, 11, 22, 10, 0), True, True),  # rest day of the quiet window
    ],
)
def test_legacy_window_brings_only_legacy(
    tmp_path: Path, fake_clock: FakeClock, now: datetime, running: bool, resting: bool
):
    """Running cases come in the quiet window, resting ones in the quiet window or in the legacy
    window. A correction on a resting case is maintenance and waits for the quiet window."""
    times = {
        "quiet_window_start": 22,
        "quiet_window_end": 4,
        "rest_days": [5, 6],
        "legacy_window_start": 1,
        "legacy_window_end": 9,
        "legacy_rest_days": [2],
    }
    world = World(tmp_path, fake_clock, {"ai": {"legacy_prepare": True}, "times": times})
    new = world.dossier(3301)
    corrected = world.dossier(3302, filled=True, change=RESTING)
    world.notes(3302, "- 2026-11-20 10:00 Anna: Lieferzeit ist das Wichtigste.")
    prepared = world.dossier(3303, filled=True, base=[], change=RESTING)
    unprepared = world.dossier(3304, change=RESTING)

    items = world.items(now)

    expected = [(corrected, STEP.UPDATE, 2), (new, STEP.INITIAL_FILL, 4)] if running else []
    if resting:
        expected += [(prepared, STEP.UPDATE, 5), (unprepared, STEP.INITIAL_FILL, 6)]
    assert _short(items) == expected
    assert items.night is running
    ledger.close(world.book)


def test_initial_fill_waits_only_for_resting_cases(tmp_path: Path, fake_clock: FakeClock):
    """At any time of day; those of running cases do not wait for the brake. Without "legacy
    prepare" there are none."""
    for prepare in (True, False):
        world = World(tmp_path / str(prepare), fake_clock, {"ai": {"legacy_prepare": prepare}})
        world.dossier(3301)
        assert task_list.initial_fill_waits(world.round, world.book, now=DAY) is False
        world.dossier(3302, change=RESTING)
        assert task_list.initial_fill_waits(world.round, world.book, now=DAY) is prepare
        ledger.close(world.book)


def _dossiers_read(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """The dossiers the task list reads from now on."""
    was_read = []
    original = dossier_parts.read

    def read(dossier: Path, names: Iterable[str] = ()) -> dossier_parts.Parts:
        was_read.append(Path(dossier))
        return original(dossier, names)

    monkeypatch.setattr(dossier_parts, "read", read)
    return was_read


def test_initial_fill_waits_reads_up_to_the_first_that_can_have_one(
    tmp_path: Path, fake_clock: FakeClock, monkeypatch: pytest.MonkeyPatch
):
    """The AI page asks at every tick: running cases and those from before the cutoff date are
    not read, nor anything after the first hit; without "legacy prepare" nothing at all."""
    for prepare in (True, False):
        world = _with_cutoff(
            tmp_path / str(prepare), fake_clock, "2026-01-01", legacy_prepare=prepare
        )
        world.dossier(3301)
        world.dossier(3302, change=datetime(2019, 5, 6))
        world.dossier(3303, filled=True, change=RESTING)
        world.dossier(3304, change=RESTING)
        world.dossier(3305, change=RESTING)
        with monkeypatch.context() as patch:
            was_read = _dossiers_read(patch)
            assert task_list.initial_fill_waits(world.round, world.book, now=DAY) is prepare
        assert was_read == ([world.folder(3303), world.folder(3304)] if prepare else [])
        ledger.close(world.book)


class _Counted(list):
    """A list that counts how often it is gone through."""

    passes = 0

    def __iter__(self):
        self.passes += 1
        return super().__iter__()


def test_attempts_are_not_gone_through_per_dossier(
    tmp_path: Path, fake_clock: FakeClock, monkeypatch: pytest.MonkeyPatch
):
    """The ledger is never shortened: with more dossiers the list goes through all attempts and
    `once_more` lines just as often."""
    passes = []
    for count in (1, 4):
        world = World(tmp_path / str(count), fake_clock)
        for number in range(3301, 3301 + count):
            dossier = world.dossier(number)
            world.ai(dossier, STEP.INITIAL_FILL, "0" * 64, OK)
            ledger.once_more_enter(world.book, dossier_id=dossier, who="PC1", request=None)
        attempts = _Counted(ledger.attempts(world.book, types=[domain.AttemptType.AI]))
        once_more = _Counted(ledger.once_more_lines(world.book))
        original = ledger.attempts
        with monkeypatch.context() as patch:
            patch.setattr(
                ledger,
                "attempts",
                lambda book, types, attempts=attempts, original=original: (
                    attempts if types == [domain.AttemptType.AI] else original(book, types=types)
                ),
            )
            patch.setattr(ledger, "once_more_lines", lambda _, once_more=once_more: once_more)
            assert len(world.items(run="ki_runde-20261121T090000-cccccc").item) == count
        passes.append((attempts.passes, once_more.passes))
        ledger.close(world.book)
    assert passes[0] == passes[1]


def test_last_changed_first(tmp_path: Path, fake_clock: FakeClock):
    """Within one level, here all of running cases, the last changed one comes first."""
    world = World(tmp_path, fake_clock, {"times": {"active_days": 75}})
    older = world.dossier(3301, change=CHANGE - timedelta(days=5))
    newest = world.dossier(3302, change=CHANGE)
    middle = world.dossier(3303, change=CHANGE - timedelta(days=1))
    assert [p.dossier_id for p in world.items().item] == [newest, middle, older]
    ledger.close(world.book)


def test_a_file_date_of_1970_comes_last_and_stops_nothing(tmp_path: Path, fake_clock: FakeClock):
    """Under Windows such a time has no `timestamp()`; the list is built all the same."""
    world = World(tmp_path, fake_clock, {"ai": {"legacy_prepare": True}})
    epoch = world.dossier(3301, change=datetime(1970, 1, 1))
    assert task_list.initial_fill_waits(world.round, world.book, now=DAY) is True
    healthy = world.dossier(3302, change=RESTING)
    assert [p.dossier_id for p in world.items().item] == [healthy, epoch]
    ledger.close(world.book)


def test_dormant_by_active_days(tmp_path: Path, fake_clock: FakeClock):
    """ "Dormant" is measured by `times.active_days`: the initial fill of a dormant case waits
    for "legacy prepare", that of an active one does not."""
    off = {"legacy_prepare": False}
    world = World(tmp_path / "a", fake_clock, {"ai": off, "times": {"active_days": 75}})
    world.dossier(3301, change=NIGHT - timedelta(days=76))
    assert world.items().item == ()
    ledger.close(world.book)

    world = World(tmp_path / "b", fake_clock, {"ai": off, "times": {"active_days": 80}})
    dossier = world.dossier(3301, change=NIGHT - timedelta(days=76))
    assert _short(world.items()) == [(dossier, STEP.INITIAL_FILL, 4)]
    ledger.close(world.book)


# --- Running or resting --------------------------------------------------------------------------


def test_initial_fill_of_an_active_case_is_maintenance(world: World):
    """What counts is that the case is running, not the kind of work."""
    dossier = world.dossier(3301)
    item = _item(world.items(), dossier, STEP.INITIAL_FILL)
    assert (item.level, item.category) == (LEVEL.INITIAL_FILL, CATEGORY.MAINTENANCE)


def test_update_of_an_active_case_stays_maintenance(world: World):
    dossier = world.dossier(3301, filled=True, base=[])
    item = _item(world.items(), dossier, STEP.UPDATE)
    assert (item.level, item.category) == (LEVEL.MAINTENANCE, CATEGORY.MAINTENANCE)


def test_initial_fill_before_the_legacy(tmp_path: Path, fake_clock: FakeClock):
    """The initial fill of a running case comes before all resting ones; among these the prepared
    ones first, then the initial fill of the others before their documents and key facts."""
    world = World(tmp_path, fake_clock, {"ai": {"legacy_prepare": True}})
    old = world.dossier(3301, filled=True, change=RESTING, parts={"reason": {}})
    resting = world.dossier(3302, change=RESTING)
    new = world.dossier(3303)

    items = world.items(NIGHT, FACTS)

    assert _short(items) == [
        (new, STEP.DOCUMENTS, 2),
        (new, STEP.KEY_FACTS, 2),
        (new, STEP.INITIAL_FILL, 4),
        (old, STEP.DOCUMENTS, 5),
        (old, STEP.KEY_FACTS, 5),
        (resting, STEP.INITIAL_FILL, 6),
        (resting, STEP.DOCUMENTS, 7),
        (resting, STEP.KEY_FACTS, 7),
    ]
    assert [p.category for p in items.item] == [CATEGORY.MAINTENANCE] * 3 + [CATEGORY.LEGACY] * 5
    ledger.close(world.book)


def test_brake_outside_the_window_holds_the_initial_fill_not_the_request(
    tmp_path: Path, fake_clock: FakeClock
):
    """The brake says no outside its window: the initial fill of a resting case waits, the
    request and the initial fill of a running case do not wait for it."""
    world = World(tmp_path, fake_clock, {"ai": {"legacy_prepare": True}})
    resting = world.dossier(3301, change=RESTING)
    requested = world.dossier(3302)
    running = world.dossier(3303)
    world.request("3302.json", dossier_id=requested)
    items = world.items()

    rest = time_rule.Rest(start=22, end=6, rest_days=frozenset(), holiday=frozenset())
    thresholds = brake.Thresholds(share_5h=50.0, share_day=2.0, week_limit=80.0)

    def allowed(dossier_id: str) -> bool:
        category = _item(items, dossier_id, STEP.INITIAL_FILL).category
        return brake.decide(category, brake.State(), DAY, thresholds, rest, 0).allowed

    before = catalog.language()
    catalog.use("en")
    try:
        assert allowed(requested)
        assert allowed(running)
        assert not allowed(resting)
    finally:
        catalog.use(before)
    ledger.close(world.book)


def test_without_documents_and_nothing_new_no_item(world: World):
    world.dossier(3301, {})
    world.dossier(3302, filled=True)
    assert world.items().item == ()


def test_broken_state_is_noted_and_skipped(world: World, caplog: pytest.LogCaptureFixture):
    broken = world.dossier(3301)
    good = world.dossier(3302)
    (world.folder(3301) / dossier_parts.PARTS / dossier_parts.STATE).write_text("{broken", "utf-8")

    items = world.items()

    assert _short(items) == [(good, STEP.INITIAL_FILL, 4)]
    assert items.skipped == (broken,)
    assert any(world.name(3301) in r.getMessage() for r in caplog.records)


def test_dossier_that_cannot_be_read_is_skipped(world: World, monkeypatch: pytest.MonkeyPatch):
    locked = world.dossier(3301)
    good = world.dossier(3302)
    read = dossier_parts.read

    def read_with_lock(folder, names=()):
        if Path(folder) == world.folder(3301):
            raise PermissionError("locked")
        return read(folder, names)

    monkeypatch.setattr(dossier_parts, "read", read_with_lock)
    items = world.items()
    assert _short(items) == [(good, STEP.INITIAL_FILL, 4)]
    assert items.skipped == (locked,)


# --- Requests --------------------------------------------------------------------------------


def test_request_waits_for_ingest(world: World):
    """Only after an ingest that is younger than its `once_more` line."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier, ingest=False)
    assert world.items(DAY).item == ()
    assert world.items(DAY).wait == 1

    world.ingest(dossier)
    assert _short(world.items(DAY)) == [(dossier, STEP.INITIAL_FILL, 1)]


def test_ingest_before_the_request_does_not_count(world: World):
    dossier = world.dossier(3301)
    world.ingest(dossier)
    world.request("3301.json", dossier_id=dossier, ingest=False)
    assert world.items(DAY).item == ()


def _acknowledge(world: World, file: str) -> None:
    box = locations.compose(world.round).inbox
    located = inbox.requests(box, domain.RequestType.HUB)
    (request,) = [a for a in located if a.file == file]
    inbox.acknowledge(box, request)


def test_second_request_after_receipt_waits_for_its_own_ingest(world: World):
    """The `once_more` line and the ingest of the first request lie before
    its receipt; the second one with the same file name is ready only after its own line
    and an ingest afterwards."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    world.fake_clock.before_places(timedelta(minutes=1))
    _acknowledge(world, "3301.json")
    world.fake_clock.before_places(timedelta(minutes=1))

    world.request("3301.json", dossier_id=None)  # lies there, the service has not read it yet
    assert world.items(DAY).item == ()
    assert world.items(DAY).wait == 1

    world.request("3301.json", dossier_id=dossier, ingest=False)
    assert world.items(DAY).item == ()
    world.ingest(dossier)
    assert _short(world.items(DAY)) == [(dossier, STEP.INITIAL_FILL, 1)]


def test_second_request_without_done_as_before(world: World):
    """Without `_done` the line of the first request counts as before."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    world.fake_clock.before_places(timedelta(minutes=1))
    _acknowledge(world, "3301.json")
    done = locations.compose(world.round).inbox / inbox.DOSSIER_FOLDER / inbox.DONE
    for file in done.iterdir():
        file.unlink()
    done.rmdir()

    world.request("3301.json", dossier_id=None)
    assert _short(world.items(DAY)) == [(dossier, STEP.INITIAL_FILL, 1)]


def test_request_without_case_is_skipped(world: World):
    """The service reports "nicht gefunden"; the round skips it."""
    dossier = world.dossier(3301)
    world.request("9999.json", dossier_id=None)
    world.request("3301.json", dossier_id=dossier)
    items = world.items(DAY)
    assert _short(items) == [(dossier, STEP.INITIAL_FILL, 1)]
    assert items.wait == 2


def test_requests_in_order_of_arrival(world: World):
    """By their arrival, not by name."""
    first = world.dossier(3302)
    secondary = world.dossier(3301)
    world.request("b.json", dossier_id=first, time_=CHANGE)
    world.request("a.json", dossier_id=secondary, time_=CHANGE + timedelta(minutes=5))
    items = world.items(DAY)
    assert [p.dossier_id for p in items.item] == [first, secondary]
    assert [p.request.file for p in items.item] == ["b.json", "a.json"]


def test_request_hits_the_dossier_of_its_once_more_line(world: World):
    """Which dossier is meant was decided by the service (living folder, unique
    number, dossier ID); the list takes the dossier of the `once_more` line of the
    request."""
    world.dossier(3072)
    meant = world.dossier(3073)
    world.request("3072.json", dossier_id=None)  # ambiguous: receipted, no line
    world.request(f"{meant}.json", dossier_id=meant)
    items = world.items(DAY)
    assert _short(items) == [(meant, STEP.INITIAL_FILL, 1)]
    assert items.item[0].request.file == f"{meant}.json"


def test_request_filled_dossier_with_nothing_due_is_prepared(world: World):
    """Nothing due → at once "prepared", no session."""
    dossier = world.dossier(3301, filled=True)
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY).item
    assert item.end is END.PREPARE
    assert item.step is None
    assert item.last
    assert item.category is CATEGORY.REQUEST


def test_request_with_new_core_document_updates(world: World):
    """Update as the last item."""
    dossier = world.dossier(3301, filled=True)
    new = world.file(3301, "Auftrag.txt", "Auftrag vom Montag.")
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY).item
    assert item.step is STEP.UPDATE
    assert item.core_documents == (new,)
    assert item.last


def test_request_case_without_documents_is_empty(world: World):
    """ "empty", without a session."""
    dossier = world.dossier(3301, {})
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY).item
    assert (item.end, item.last, item.step) == (END.EMPTY, True, None)


def test_request_is_a_sequence_with_a_last_item(world: World):
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    items = world.items(DAY, FACTS)
    assert _steps(items, dossier) == [
        STEP.DOCUMENTS,
        STEP.KEY_FACTS,
        STEP.INITIAL_FILL,
    ]
    assert [p.last for p in items.item] == [False, False, True]
    assert {p.level for p in items.item} == {LEVEL.REQUEST}


def test_request_with_feature_off_is_a_single_last_item(world: World):
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY, WITHOUT).item
    assert (item.step, item.last) == (STEP.INITIAL_FILL, True)


def test_request_given_up_dossier_session_is_not_possible(world: World):
    """After "once more" failed twice: "not possible" with the reason."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    inputs = world.items(DAY).item[0].inputs
    world.ai(dossier, STEP.INITIAL_FILL, inputs, ERROR, run="ki_runde-1", reason="only_then")
    world.ai(dossier, STEP.INITIAL_FILL, inputs, ERROR, run="ki_runde-2", reason="second")
    (item,) = world.items(DAY).item
    assert (item.end, item.failure.reason, item.last) == (END.NOT_POSSIBLE, "second", True)


def _failed_twice(
    world: World, dossier: str, step: domain.AiStep, inputs: str, reason: str | None = "second"
) -> None:
    world.ai(dossier, step, inputs, ERROR, run="ki_runde-1", reason="only_then")
    world.ai(dossier, step, inputs, ERROR, run="ki_runde-2", reason=reason)


def _sequence_of(listed: task_list.List) -> list[tuple[domain.AiStep | None, bool]]:
    return [(i.step, i.last) for i in listed.item]


def test_request_given_up_documents_do_not_hold_up_the_rest(world: World):
    """Given-up documents are skipped, the rest of the sequence comes; nothing else due: the
    request ends as prepared (the dossier itself says what was not evaluated)."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    documents = _item(world.items(DAY, FACTS), dossier, STEP.DOCUMENTS)
    _failed_twice(world, dossier, STEP.DOCUMENTS, documents.inputs)
    listed = world.items(DAY, FACTS)
    assert _sequence_of(listed) == [(STEP.KEY_FACTS, False), (STEP.INITIAL_FILL, True)]
    last = listed.item[-1]
    assert task_list.given_up(world.round, world.book, last, switch=FACTS) is None

    world.state(3301, base=world.totals(3301), facts_fingerprint=_fingerprint(world, 3301))
    world.parts(3301, {**FULL_PARTS, "reason": {}})
    fresh = task_list.still_open(world.round, world.book, last, switch=FACTS)
    assert (fresh.end, fresh.failure, fresh.last) == (END.PREPARE, None, True)


@pytest.mark.parametrize("reason", ["second", None])
def test_request_given_up_key_facts_end_not_possible_after_the_rest(world: World, reason):
    """The rest of the sequence still comes; only then the request ends as not possible, with the
    failure — also if that has no reason (the AI process died)."""
    dossier = world.dossier(3301)
    world.facts(world.total(3301, "Vertrag.txt"))
    world.request("3301.json", dossier_id=dossier)
    key_facts = _item(world.items(DAY, FACTS), dossier, STEP.KEY_FACTS)
    _failed_twice(world, dossier, STEP.KEY_FACTS, key_facts.inputs, reason)
    (last,) = world.items(DAY, FACTS).item
    assert (last.step, last.last) == (STEP.INITIAL_FILL, True)
    given_up = task_list.given_up(world.round, world.book, last, switch=FACTS)
    assert (given_up.type, given_up.reason) == (tally_rule.FailType.ERROR, reason)

    world.state(3301, base=world.totals(3301))
    world.parts(3301, FULL_PARTS)
    (item,) = world.items(DAY, FACTS).item
    assert (item.end, item.failure, item.last) == (END.NOT_POSSIBLE, given_up, True)


def test_request_given_up_initial_fill_and_the_last_step_drops_out(world: World):
    """The initial fill is given up, the key facts behind the documents turn out not to be due:
    the request ends as not possible, never as prepared."""
    dossier = world.dossier(3301, parts={"reason": {}})
    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    world.request("3301.json", dossier_id=dossier)
    initial_fill = _item(world.items(DAY, FACTS), dossier, STEP.INITIAL_FILL)
    _failed_twice(world, dossier, STEP.INITIAL_FILL, initial_fill.inputs)
    listed = world.items(DAY, FACTS)
    assert _sequence_of(listed) == [(STEP.DOCUMENTS, False), (STEP.KEY_FACTS, True)]
    last = listed.item[-1]
    fresh = task_list.still_open(world.round, world.book, last, switch=FACTS)
    assert (fresh.end, fresh.failure.reason, fresh.step) == (END.NOT_POSSIBLE, "second", None)
    assert fresh.last and fresh.request == last.request


def test_request_given_up_key_facts_stay_behind_open_documents(world: World):
    """What the documents bring can change the state of given-up key facts: they stay in the
    sequence, and the check before the session decides."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    key_facts = _item(world.items(DAY, FACTS), dossier, STEP.KEY_FACTS)
    _failed_twice(world, dossier, STEP.KEY_FACTS, key_facts.inputs)
    listed = world.items(DAY, FACTS)
    assert _sequence_of(listed) == [
        (STEP.DOCUMENTS, False),
        (STEP.KEY_FACTS, False),
        (STEP.INITIAL_FILL, True),
    ]
    again = listed.item[1]
    assert task_list.still_open(world.round, world.book, again, switch=FACTS) is None
    world.facts(
        world.total(3301, "Vertrag.txt"),
        {"document_type": "Vertrag", "numbers": [{"type": "Auftragsnummer", "value": "A-1"}]},
    )
    fresh = task_list.still_open(world.round, world.book, again, switch=FACTS)
    assert fresh.step is STEP.KEY_FACTS and fresh.inputs != key_facts.inputs


def test_request_gives_new_attempts(world: World):
    """Failed twice, then requested: due again."""
    dossier = world.dossier(3301)
    inputs = world.items().item[0].inputs
    world.ai(dossier, STEP.INITIAL_FILL, inputs, ERROR, run="ki_runde-1")
    world.ai(dossier, STEP.INITIAL_FILL, inputs, ERROR, run="ki_runde-2")
    assert world.items().item == ()
    world.request("3301.json", dossier_id=dossier)
    assert _short(world.items(DAY)) == [(dossier, STEP.INITIAL_FILL, 1)]


def test_request_dossier_does_not_come_twice_at_night(world: World):
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    world.request("3301b.json", dossier_id=dossier)
    assert _short(world.items()) == [(dossier, STEP.INITIAL_FILL, 1)]


# --- Update and initial fill -------------------------------------------------------------------


def test_new_core_document_triggers_a_session(world: World):
    dossier = world.dossier(3301, filled=True)
    new = world.file(3301, "Auftrag.txt", "Auftrag.")
    item = _item(world.items(), dossier, STEP.UPDATE)
    assert item.core_documents == (new,)
    assert item.parts == ("key_figures",)  # only parts with `update`
    assert item.corrections == ()


def test_changed_core_document_triggers_a_session(world: World):
    dossier = world.dossier(3301, filled=True)
    world.file(3301, "Vertrag.txt", "Vertrag, neue Fassung.")
    assert _steps(world.items(), dossier) == [STEP.UPDATE]


def test_core_document_only_in_archive_triggers_a_session_and_then_no_more(world: World):
    """A core document that lies only in an archive counts like a
    loose one; if it is in the basis, no new update comes."""
    dossier = world.dossier(3301, filled=True)
    new = world.file(3301, "Paket.zip › Auftrag.txt", "Auftrag im Archiv.", archive="Paket.zip")
    item = _item(world.items(), dossier, STEP.UPDATE)
    assert item.core_documents == (new,)
    world.state(3301, base=world.totals(3301))
    assert world.items().item == ()


def test_core_document_without_text_triggers_no_session(world: World):
    world.dossier(3301, filled=True)
    world.file(3301, "Auftrag Scan.pdf", None)
    world.file(3301, "Auftrag leer.txt", "   ")
    assert world.items().item == ()


def test_moved_core_document_triggers_no_session(world: World):
    world.dossier(3301, filled=True)
    total = world.total(3301, "Vertrag.txt")
    world.rel_path(3301, "Vertrag.txt")
    world.file(3301, "Alt/Vertrag umbenannt.txt", "Vertrag über die Lieferung.", total=total)
    assert world.items().item == ()


def test_removed_core_document_alone_triggers_no_session(world: World):
    world.dossier(3301, {**CONTRACT, "Auftrag.txt": "Auftrag."}, filled=True)
    world.rel_path(3301, "Auftrag.txt")
    assert world.items().item == ()


def test_new_file_without_core_document_and_series_trigger_no_session(world: World):
    world.dossier(3301, filled=True)
    world.file(3301, "Notiz Telefon.txt", "Rückruf.")
    world.file(3301, "Messungen/Messung 9.txt", "Wert 9", series="Messungen")
    assert world.items().item == ()


def test_first_run_is_initial_fill_not_update(world: World):
    dossier = world.dossier(3301)
    item = _item(world.items(), dossier, STEP.INITIAL_FILL)
    assert item.core_documents == (world.total(3301, "Vertrag.txt"),)
    assert item.parts == ("key_figures", "about_what")


def test_without_terms_no_core_document_and_no_update(tmp_path: Path, fake_clock: FakeClock):
    world = World(tmp_path, fake_clock, {"read": {"core_documents": []}})
    dossier = world.dossier(3301, filled=True, base=[])
    new = world.dossier(3302)
    items = world.items()
    assert _short(items) == [(new, STEP.INITIAL_FILL, 4)]
    assert items.item[0].core_documents == ()
    assert dossier not in [p.dossier_id for p in items.item]
    ledger.close(world.book)


def test_core_document_is_not_lost_on_second_read(world: World):
    """Against the basis, not against the last ingest."""
    dossier = world.dossier(3301, filled=True)
    world.file(3301, "Auftrag.txt", "Auftrag.")
    world.manifest_write(3301)
    world.manifest_write(3301)
    assert _steps(world.items(), dossier) == [STEP.UPDATE]


def test_filled_means_basis_set_even_if_empty(world: World):
    empty = world.dossier(3301, {}, filled=True, base=[])
    without = world.dossier(3302, {"Brief.txt": "Brief."})
    items = world.items()
    assert _steps(items, empty) == []
    assert _steps(items, without) == [STEP.INITIAL_FILL]


# --- Attempts ----------------------------------------------------------------------------------


def test_failed_dossier_skipped_others_not(world: World):
    a = world.dossier(3301)
    other = world.dossier(3302)
    item = _item(world.items(), a, STEP.INITIAL_FILL)
    world.ai(a, STEP.INITIAL_FILL, item.inputs, ERROR, run="ki_runde-1")
    assert _steps(world.items(), a) == [STEP.INITIAL_FILL]
    world.ai(a, STEP.INITIAL_FILL, item.inputs, ERROR, run="ki_runde-2")
    assert _short(world.items()) == [(other, STEP.INITIAL_FILL, 4)]


def test_new_documents_give_new_attempts(world: World):
    """After two failures rest; a photo changes nothing, a new core document does."""
    dossier = world.dossier(3301)
    inputs = world.items().item[0].inputs
    world.ai(dossier, STEP.INITIAL_FILL, inputs, ERROR, run="ki_runde-1")
    world.ai(dossier, STEP.INITIAL_FILL, inputs, ERROR, run="ki_runde-2")
    assert world.items().item == ()
    world.file(3301, "Fotos/Bild 1.jpg", None)
    assert world.items().item == ()
    world.file(3301, "Auftrag.txt", "Auftrag.")
    assert _steps(world.items(), dossier) == [STEP.INITIAL_FILL]


def test_at_most_one_attempt_per_run(world: World):
    dossier = world.dossier(3301)
    inputs = world.items().item[0].inputs
    world.ai(dossier, STEP.INITIAL_FILL, inputs, ERROR, run="ki_runde-1")
    assert world.items(run="ki_runde-1").item == ()
    assert _steps(world.items(run="ki_runde-2"), dossier) == [STEP.INITIAL_FILL]


# --- Refill ------------------------------------------------------------------------------------


def test_rightly_empty_section_gives_no_refill(world: World):
    """`{}` is rightly empty; if the file is missing altogether, it is refilled."""
    world.dossier(3301, filled=True, parts={"about_what": {}})
    assert world.items().item == ()
    missing = world.dossier(3302, filled=True, parts={"about_what": None})
    item = _item(world.items(), missing, STEP.REFILL)
    assert item.parts == ("about_what",)
    assert item.level is LEVEL.REFILL


def test_invalid_header_gives_refill_of_the_header(world: World):
    """Exactly one refill that asks for the header."""
    dossier = world.dossier(
        3301, filled=True, parts={"header": {"situation": "Abgelehnt (22.03.2024)"}}
    )
    (item,) = world.items().item
    assert (item.dossier_id, item.step, item.parts) == (
        dossier,
        STEP.REFILL,
        ("header",),
    )


def test_part_noted_by_a_refill_order_is_due_like_a_missing_one(world: World):
    """Same parts, same inputs: a noted part counts its attempts like a missing one."""
    dossier = world.dossier(3301, filled=True, parts={"about_what": None})
    missing = _item(world.items(), dossier, STEP.REFILL)
    world.parts(3301, {"about_what": {"description": "x"}})
    assert world.items().item == ()
    world.state(3301, rewrite=["about_what"])
    noted = _item(world.items(), dossier, STEP.REFILL)
    assert (noted.parts, noted.inputs, noted.level) == (
        missing.parts,
        missing.inputs,
        missing.level,
    )


def test_new_section_does_not_make_a_filled_dossier_an_initial_fill(
    tmp_path: Path, fake_clock: FakeClock
):
    world = World(tmp_path, fake_clock)
    dossier = world.dossier(3301, filled=True)
    page = [*PAGE, {"title": "Neu", "source": "ai", "snippet": [_snippet("new", "y")]}]
    world.locations.config_change({"dossier": {"page": page}})
    world.round = settings.for_round(settings.start(world.locations.config))
    (item,) = world.items().item
    assert (item.dossier_id, item.step, item.parts) == (dossier, STEP.REFILL, ("new",))
    ledger.close(world.book)


def test_new_part_gives_new_attempts_when_refilling(world: World):
    dossier = world.dossier(3301, filled=True, parts={"about_what": None})
    inputs = _item(world.items(), dossier, STEP.REFILL).inputs
    world.ai(dossier, STEP.REFILL, inputs, ERROR, run="ki_runde-1")
    world.ai(dossier, STEP.REFILL, inputs, ERROR, run="ki_runde-2")
    assert world.items().item == ()
    world.parts(3301, {"key_figures": None})
    assert _item(world.items(), dossier, STEP.REFILL).parts == ("key_figures", "about_what")


# --- Documents ---------------------------------------------------------------------------------


def test_requested_case_stays_in_front_for_three_days(world: World):
    """A case read on request within the last three days has its documents on level 1;
    too old, failed and stored ones do not."""
    dossier = world.dossier(3301, filled=True, keywords=False)
    world.case_read(dossier, task_list.RUN_TYPE_DEEP_SCAN)

    (item,) = world.items(DAY).item
    assert (item.step, item.level, item.category) == (
        STEP.DOCUMENTS,
        LEVEL.REQUEST,
        CATEGORY.REQUEST,
    )
    assert item.documents == (world.total(3301, "Vertrag.txt"),)

    finished = datetime(2026, 11, 22, 9, 0)
    limit = finished + task_list.FRESH
    assert len(world.items(limit).item) == 1
    assert world.items(limit + timedelta(minutes=1)).item == ()

    world.ai(dossier, STEP.DOCUMENTS, item.inputs, ERROR, run="ki_runde-1")
    world.ai(dossier, STEP.DOCUMENTS, item.inputs, ERROR, run="ki_runde-2")
    assert world.items(DAY).item == ()


def test_stored_keywords_are_no_longer_open(world: World):
    dossier = world.dossier(3301, filled=True, keywords=False)
    world.case_read(dossier, task_list.RUN_TYPE_DEEP_SCAN)
    world.keywords(world.total(3301, "Vertrag.txt"))
    assert world.items(DAY).item == ()
    assert world.items(NIGHT).item == ()


@pytest.mark.parametrize("run_type", [time_rule.RUN_TYPE_SWEEP, "case"])
def test_case_read_without_request_comes_at_night(world: World, run_type: str):
    """A reading nobody asked for lifts nothing to level 1; at night the list finds the
    documents through the state."""
    dossier = world.dossier(3301, filled=True, keywords=False)
    world.case_read(dossier, run_type)
    assert world.items(DAY).item == ()
    assert _short(world.items(NIGHT)) == [(dossier, STEP.DOCUMENTS, 2)]


@pytest.mark.parametrize("deep_scan_state", [{}, {"deep_scan_state": "2026-11-20T09:00:00"}])
def test_every_case_read_gets_keywords(world: World, deep_scan_state: dict[str, str]):
    """Whatever an old state says about a deep scan."""
    dossier = world.dossier(3301, filled=True, state=deep_scan_state, keywords=False)
    item = _item(world.items(NIGHT), dossier, STEP.DOCUMENTS)
    assert item.documents == (world.total(3301, "Vertrag.txt"),)


@pytest.mark.parametrize(
    ("keywords", "job", "with_facts", "edition", "expected"),
    [
        (False, None, True, "v2", (True, True)),
        (False, None, False, None, (True, False)),
        (True, None, True, None, (False, True)),
        (True, "v1", True, "v2", (False, True)),
        (True, "v1", False, "v2", (False, False)),
        (True, "v1", True, None, (False, False)),
        (False, "v2", True, "v2", (True, False)),
    ],
)
def test_open_questions(world: World, keywords, job, with_facts, edition, expected):
    total = _total("x")
    if keywords:
        world.keywords(total)
    if job is not None:
        world.facts(total, job=job)
    assert expected == task_list.open_questions(
        total,
        keywords=ai_cache.keywords_load(world.book),
        facts=ai_cache.facts_load(world.book),
        with_facts=with_facts,
        edition=edition,
        words="w2",
        core=True,
    )


@pytest.mark.parametrize(
    ("job", "edition", "core", "expected"),
    [
        ("v1:w1", "v1", True, True),
        ("v1:w1", "v1", False, False),
        ("v1:w2", "v1", True, False),
        ("v1", "v1", True, False),
        ("v1:w2", "v2", False, True),
        ("v1:w1", None, True, False),
    ],
)
def test_list_of_words_counts_only_for_long_core_documents(
    world: World, job, edition, core, expected
):
    total = _total("x")
    world.facts(total, job=job)
    _, facts = task_list.open_questions(
        total,
        keywords={},
        facts=ai_cache.facts_load(world.book),
        with_facts=True,
        edition=edition,
        words="w2",
        core=core,
    )
    assert facts is expected


def test_only_facts_open_gives_documents_and_key_facts(world: World):
    """Once the documents are read, only key facts remain."""
    dossier = world.dossier(3301, filled=True, parts={"reason": {}})
    items = world.items(NIGHT, FACTS)
    assert _steps(items, dossier) == [STEP.DOCUMENTS, STEP.KEY_FACTS]
    assert {p.level for p in items.item} == {LEVEL.MAINTENANCE}
    world.facts(world.total(3301, "Vertrag.txt"))
    assert _steps(world.items(NIGHT, FACTS), dossier) == [STEP.KEY_FACTS]


def test_only_facts_on_does_not_count_as_off(world: World):
    dossier = world.dossier(3301, filled=True, parts={"reason": {}})
    assert _steps(world.items(NIGHT, FACTS), dossier)[0] is STEP.DOCUMENTS


EDITION_VALUES = ai_jobs.FactsValue(location="location", hints=("Summen netto.",))
WITH_EDITION = task_list.Switch(facts=True, facts_value=EDITION_VALUES)


def test_other_version_of_the_facts_is_open(world: World):
    dossier = world.dossier(3301, {"Vertrag.txt": "Vertrag.", "Brief.txt": "Brief."}, filled=True)
    contract, letter = world.total(3301, "Vertrag.txt"), world.total(3301, "Brief.txt")
    now = ai_jobs.version(EDITION_VALUES)
    world.facts(contract, job=now)
    world.facts(letter, job="old")
    (note,) = world.notes(3301, "- 2026-11-20 10:00 Anna: Lieferung verschoben.")
    world.facts(note.checksum, {}, job="old")
    item = _item(world.items(NIGHT, WITH_EDITION), dossier, STEP.DOCUMENTS)
    assert item.documents == (letter, note.checksum)
    # Until re-reading, the old facts stay.
    assert ai_cache.facts_load(world.book)[letter].job == "old"

    world.facts(letter, job=now)
    world.facts(note.checksum, {}, job=now)
    assert STEP.DOCUMENTS not in _steps(world.items(NIGHT, WITH_EDITION), dossier)


ROOM = word_places.Room(before=200, after=600, at_most=10_000)


def _with_words(*words: str, room: word_places.Room = ROOM) -> task_list.Switch:
    return dataclasses.replace(WITH_EDITION, words=word_places.edition(words, room))


def _four_documents(world: World) -> tuple[str, tuple[str, ...]]:
    """Read with the list "Frist", "Termin": a long and a short core document, a long and a short
    other one, and a long note."""
    names = "Vertrag lang.txt", "Vertrag kurz.txt", "Brief lang.txt", "Brief kurz.txt"
    dossier = world.dossier(3301, {name: name for name in names}, filled=True)
    (note,) = world.notes(3301, "- 2026-11-20 10:00 Anna: Lieferung verschoben.")
    now = ai_jobs.version(EDITION_VALUES)
    long = f"{now}:{word_places.edition(['Frist', 'Termin'], ROOM)}"
    for name in names:
        world.facts(world.total(3301, name), job=long if "lang" in name else now)
    world.facts(note.checksum, {}, job=long)
    return dossier, (*(world.total(3301, name) for name in names), note.checksum)


def test_changed_list_opens_only_long_core_documents(world: World):
    dossier, (long_core, *_) = _four_documents(world)
    item = _item(world.items(NIGHT, _with_words("Frist")), dossier, STEP.DOCUMENTS)
    assert item.documents == (long_core,)


@pytest.mark.parametrize("value", ["before", "after", "at_most"])
def test_changed_core_value_opens_only_long_core_documents(world: World, value):
    dossier, (long_core, *_) = _four_documents(world)
    room = dataclasses.replace(ROOM, **{value: 900})
    switch = _with_words("Frist", "Termin", room=room)
    item = _item(world.items(NIGHT, switch), dossier, STEP.DOCUMENTS)
    assert item.documents == (long_core,)


def test_reordering_or_case_opens_nothing(world: World):
    dossier, _ = _four_documents(world)
    switch = _with_words("TERMIN", "frist", "Frist")
    assert STEP.DOCUMENTS not in _steps(world.items(NIGHT, switch), dossier)


def test_changed_hint_still_opens_everything(world: World):
    dossier, totals = _four_documents(world)
    different = dataclasses.replace(EDITION_VALUES, hints=("Summen brutto.",))
    switch = dataclasses.replace(_with_words("Frist", "Termin"), facts_value=different)
    item = _item(world.items(NIGHT, switch), dossier, STEP.DOCUMENTS)
    assert set(item.documents) == set(totals)


def test_without_facts_open_as_before_even_with_version(world: World):
    dossier = world.dossier(3301, filled=True)
    item = _item(world.items(NIGHT, WITH_EDITION), dossier, STEP.DOCUMENTS)
    assert item.documents == (world.total(3301, "Vertrag.txt"),)


def test_only_counted_documents_with_text_are_open(world: World):
    dossier = world.dossier(
        3301,
        {"Brief.txt": "Brief.", "Foto.jpg": None, "Messungen/M1.txt": "1"},
        filled=True,
        parts={"reason": {}},
    )
    world.file(3301, "Messungen/M1.txt", "1", series="Messungen")
    item = _item(world.items(NIGHT, FACTS), dossier, STEP.DOCUMENTS)
    assert item.documents == (world.total(3301, "Brief.txt"),)


def test_keyword_and_facts_store_once_per_list(world: World, monkeypatch: pytest.MonkeyPatch):
    for number in (3301, 3302, 3303):
        world.dossier(number, filled=True, keywords=False)
        world.case_read(_id(number), task_list.RUN_TYPE_DEEP_SCAN)
    loaded: list[str] = []
    keywords, facts = ai_cache.keywords_load, ai_cache.facts_load

    def tally(name, real):
        def replace(book):
            loaded.append(name)
            return real(book)

        return replace

    monkeypatch.setattr(ai_cache, "keywords_load", tally("keyword", keywords))
    monkeypatch.setattr(ai_cache, "facts_load", tally("fact", facts))
    items = world.items(NIGHT, FACTS)
    assert len(items.item) >= 3
    assert sorted(loaded) == ["fact", "keyword"]


# --- Look-up of a missing total ----------------------------------------------------------------

LOOK_UP = task_list.Switch(facts=True, total_from=("Eigenes Angebot",))
QUOTE = {"document_type": "Eigenes Angebot"}


def _quote(world: World, number: int = 3301, **more: Any) -> tuple[str, str]:
    """A prepared dossier whose only document is a read quote without an amount; the key facts
    are up to date."""
    more = {"filled": True, "parts": {"reason": {}}, **more}
    dossier = world.dossier(number, {"Angebot.txt": "Angebot."}, **more)
    total = world.total(number, "Angebot.txt")
    world.facts(total, QUOTE)
    world.state(number, facts_fingerprint=_fingerprint(world, number))
    return dossier, total


def _look_up_failed(world: World, dossier: str, total: str, times: int) -> None:
    inputs = task_list.look_up_inputs([total])
    for number in range(times):
        world.ai(dossier, STEP.DOCUMENTS, inputs, ERROR, run=f"ki_runde-{number}", reason="x")


def test_due_look_up_alone_gives_documents_and_key_facts(world: World):
    """No document is open, only the look-up of a total: the documents step comes with the state
    of the look-up, the key facts provisionally behind it. Without the types nothing is due."""
    dossier, total = _quote(world)
    assert world.items(NIGHT, FACTS).item == ()
    documents, reason = world.items(NIGHT, LOOK_UP).item
    assert (documents.step, reason.step) == (STEP.DOCUMENTS, STEP.KEY_FACTS)
    assert documents.inputs == task_list.look_up_inputs([total])
    assert documents.documents == ()

    fresh = task_list.still_open(world.round, world.book, documents, switch=LOOK_UP)
    assert fresh == documents
    world.facts(total, {**QUOTE, "amounts": []}, look_up=True)
    for item in (documents, reason):
        assert task_list.still_open(world.round, world.book, item, switch=LOOK_UP) is None


def test_look_up_without_a_total_found_is_not_due_again(world: World):
    dossier, total = _quote(world)
    assert STEP.DOCUMENTS in _steps(world.items(NIGHT, LOOK_UP), dossier)
    world.facts(total, {**QUOTE, "amounts": []}, look_up=True)
    assert world.items(NIGHT, LOOK_UP).item == ()


def test_look_up_failed_twice_is_given_up_and_holds_up_no_request(world: World):
    """Failed once it comes again, but not in the same run; failed twice it is not due any more,
    and a request ends as prepared."""
    dossier, total = _quote(world)
    world.request("3301.json", dossier_id=dossier)
    _look_up_failed(world, dossier, total, 1)
    assert STEP.DOCUMENTS in _steps(world.items(DAY, LOOK_UP), dossier)
    assert STEP.DOCUMENTS not in _steps(world.items(DAY, LOOK_UP, run="ki_runde-0"), dossier)

    _look_up_failed(world, dossier, total, 2)
    (item,) = world.items(DAY, LOOK_UP).item
    assert (item.end, item.last) == (END.PREPARE, True)
    assert task_list.given_up(world.round, world.book, item, switch=LOOK_UP) is None


def test_look_up_given_up_is_not_due_at_night(world: World):
    dossier, total = _quote(world)
    _look_up_failed(world, dossier, total, 2)
    assert world.items(NIGHT, LOOK_UP).item == ()


def _broken_beside(world: World, dossier: str, times: int, run: str = "ki_runde-a") -> str:
    """A second, unread document beside the quote whose reading failed `times`; its state."""
    inputs = checksum.from_bytes(world.file(3301, "Kaputt.txt", "Kaputt.").encode())
    for number in range(times):
        world.ai(dossier, STEP.DOCUMENTS, inputs, ERROR, run=f"{run}{number}", reason="broken")
    return inputs


def test_look_up_beside_a_given_up_document(world: World):
    """Only once the open document is given up does the look-up get its own step, at night as
    well as after a requested deep scan; failed once, the one documents step does both."""
    dossier, total = _quote(world)
    inputs = _broken_beside(world, dossier, 1)
    once = _item(world.items(NIGHT, LOOK_UP), dossier, STEP.DOCUMENTS)
    assert once.inputs == inputs

    _broken_beside(world, dossier, 1, "ki_runde-b")
    alone = _item(world.items(NIGHT, LOOK_UP), dossier, STEP.DOCUMENTS)
    assert (alone.inputs, alone.documents) == (task_list.look_up_inputs([total]), ())
    assert task_list.still_open(world.round, world.book, alone, switch=LOOK_UP) == alone
    assert task_list.still_open(world.round, world.book, once, switch=LOOK_UP) == alone

    world.case_read(dossier, task_list.RUN_TYPE_DEEP_SCAN)
    raised = _item(world.items(DAY, LOOK_UP), dossier, STEP.DOCUMENTS)
    assert (raised.level, raised.inputs) == (LEVEL.REQUEST, alone.inputs)

    _look_up_failed(world, dossier, total, 2)
    assert STEP.DOCUMENTS not in _steps(world.items(NIGHT, LOOK_UP), dossier)


@pytest.mark.parametrize("look_up_failed", [0, 2])
def test_request_with_a_given_up_document_and_a_look_up(world: World, look_up_failed: int):
    """The look-up behind the given-up document still runs, given up itself it is skipped as well;
    in both cases the request ends as prepared."""
    dossier, total = _quote(world)
    world.request("3301.json", dossier_id=dossier)
    _broken_beside(world, dossier, 2)
    _look_up_failed(world, dossier, total, look_up_failed)
    *ahead, last = world.items(DAY, LOOK_UP).item
    look_up = [] if look_up_failed else [task_list.look_up_inputs([total])]
    assert [(i.step, i.inputs) for i in ahead] == [(STEP.DOCUMENTS, i) for i in look_up]
    assert (last.step, last.last) == (STEP.KEY_FACTS, True)
    world.facts(total, {**QUOTE, "amounts": []}, look_up=True)
    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    fresh = task_list.still_open(world.round, world.book, last, switch=LOOK_UP)
    assert (fresh.end, fresh.last) == (END.PREPARE, True)
    assert task_list.given_up(world.round, world.book, last, switch=LOOK_UP) is None


def test_look_up_only_with_text(world: World):
    """A quote without readable text gives no step."""
    dossier = world.dossier(3301, {"Angebot.pdf": None}, filled=True, parts={"reason": {}})
    total = world.total(3301, "Angebot.pdf")
    world.facts(total, QUOTE)
    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    assert world.items(NIGHT, LOOK_UP).item == ()
    for text, steps in ((" ", []), ("Angebot.", [STEP.DOCUMENTS, STEP.KEY_FACTS])):
        world.file(3301, "Angebot.pdf", text, total=total)
        assert _steps(world.items(NIGHT, LOOK_UP), dossier) == steps


def test_the_list_opens_no_text(world: World, monkeypatch: pytest.MonkeyPatch):
    """Whether a document has text says the manifest: documents, core documents and look-up."""
    dossier, total = _quote(world)
    filled = world.dossier(3302, filled=True, base=[])

    def read(*_):
        raise AssertionError("text opened")

    monkeypatch.setattr(text_cache, "read", read)
    items = world.items(NIGHT, LOOK_UP)
    assert _item(items, dossier, STEP.DOCUMENTS).inputs == task_list.look_up_inputs([total])
    update = _item(items, filled, STEP.UPDATE)
    assert update.core_documents == (world.total(3302, "Vertrag.txt"),)


def test_look_up_category_like_the_case(tmp_path: Path, fake_clock: FakeClock):
    """Running: maintenance; resting: legacy at level 5, never prepared at level 7, that only
    with `ai.legacy_prepare`; requested: request."""
    for prepare in (True, False):
        world = World(tmp_path / str(prepare), fake_clock, {"ai": {"legacy_prepare": prepare}})
        running, _ = _quote(world, 3301)
        resting, _ = _quote(world, 3302, change=RESTING)
        never, _ = _quote(world, 3303, change=RESTING, filled=False)
        requested, _ = _quote(world, 3304, change=RESTING)
        world.request("3304.json", dossier_id=requested)
        found = {
            p.dossier_id: (p.level, p.category)
            for p in world.items(NIGHT, LOOK_UP).item
            if p.step is STEP.DOCUMENTS
        }
        expected = {
            requested: (LEVEL.REQUEST, CATEGORY.REQUEST),
            running: (LEVEL.MAINTENANCE, CATEGORY.MAINTENANCE),
            resting: (LEVEL.LEGACY, CATEGORY.LEGACY),
        }
        if prepare:
            expected[never] = (LEVEL.LEGACY_DOCUMENTS, CATEGORY.LEGACY)
        assert found == expected
        ledger.close(world.book)


# --- Notes and key facts -----------------------------------------------------------------------


def test_note_without_line_gives_documents_item(world: World):
    """An entry of the notes without a read line makes the documents step open, even
    without a request and when all documents are read."""
    dossier = world.dossier(3301, filled=True, parts={"reason": {}})
    world.facts(world.total(3301, "Vertrag.txt"))
    (note,) = world.notes(3301, "- 2026-11-19 08:00 Anna: Abnahme am 2026-12-01.")
    item = _item(world.items(NIGHT, FACTS), dossier, STEP.DOCUMENTS)
    assert item.documents == (note.checksum,)


def test_note_on_dormant_dossier_comes_at_level_2(world: World):
    """A correction on a long-dormant dossier is due the next night (maintenance),
    even without "legacy prepare"; after reading, the key facts are due."""
    dormant = NIGHT - timedelta(days=300)
    dossier = world.dossier(3301, filled=True, change=dormant, parts={"reason": {}})
    world.facts(world.total(3301, "Vertrag.txt"))
    world.ai(dossier, STEP.UPDATE, "e", OK)
    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    assert world.items(NIGHT, FACTS).item == ()

    (note,) = world.notes(3301, "- 2026-11-20 10:00 Anna: Abnahme am 2026-12-01.")
    items = world.items(NIGHT, FACTS)
    assert [(p.step, p.level) for p in items.item if p.step is not STEP.UPDATE] == [
        (STEP.DOCUMENTS, LEVEL.MAINTENANCE),
        (STEP.KEY_FACTS, LEVEL.MAINTENANCE),
    ]

    world.facts(note.checksum, {"appointments": [{"type": "Abnahme", "from": "2026-12-01"}]})
    items = world.items(NIGHT, FACTS)
    reason = _item(items, dossier, STEP.KEY_FACTS)
    assert (reason.level, reason.corrections) == (LEVEL.MAINTENANCE, (note.checksum,))
    assert STEP.DOCUMENTS not in _steps(items, dossier)


def test_read_change_younger_than_state_gives_key_facts(world: World):
    """Read, not yet worked in → key facts (maintenance); worked in → nothing."""
    dossier = world.dossier(
        3301, filled=True, change=NIGHT - timedelta(days=300), parts={"reason": {}}
    )
    world.facts(world.total(3301, "Vertrag.txt"))
    (note,) = world.notes(3301, "- 2026-11-20 10:00 Anna: Abnahme am 2026-12-01.")
    world.facts(note.checksum, {"appointments": [{"type": "Abnahme", "from": "2026-12-01"}]})
    world.ai(dossier, STEP.UPDATE, "e", OK, run="ki_runde-spaeter")
    world.state(3301, facts_fingerprint=_fingerprint(world, 3301), change_until="2026-11-19T00:00")
    _text_session_afterwards(world, dossier)

    reason = _item(world.items(NIGHT, FACTS), dossier, STEP.KEY_FACTS)
    assert reason.level is LEVEL.MAINTENANCE
    assert reason.only_advance  # the fact is already in the fingerprint

    world.state(3301, change_until="2026-11-20T10:00")
    assert world.items(NIGHT, FACTS).item == ()


def test_change_without_fact_only_advances(world: World):
    """A read correction without a fact needs no key-facts
    session, only the read position."""
    dossier = world.dossier(3301, filled=True, parts={"reason": {}})
    world.facts(world.total(3301, "Vertrag.txt"))
    (note,) = world.notes(3301, "- 2026-11-20 10:00 Anna: Das Wichtigste ist die Lieferzeit.")
    world.facts(note.checksum, {})
    _text_session_afterwards(world, dossier)
    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    reason = _item(world.items(NIGHT, FACTS), dossier, STEP.KEY_FACTS)
    assert reason.only_advance
    assert reason.corrections == (note.checksum,)


def test_key_facts_due_by_fingerprint(world: World):
    """Same fingerprint → nothing; new appointment or missing
    part → due again."""
    dossier = world.dossier(3301, filled=True, parts={"reason": {}})
    world.facts(world.total(3301, "Vertrag.txt"))
    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    assert world.items(NIGHT, FACTS).item == ()

    new = world.file(3301, "Brief.txt", "Termin am 1.12.")
    world.facts(
        new, {"document_type": "Brief", "appointments": [{"type": "Abnahme", "from": "2026-12-01"}]}
    )
    assert _steps(world.items(NIGHT, FACTS), dossier) == [STEP.KEY_FACTS]

    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    world.parts(3301, {"reason": None})
    reason = _item(world.items(NIGHT, FACTS), dossier, STEP.KEY_FACTS)
    assert reason.parts == ("reason",)


def test_no_key_facts_without_feature_section_or_state(tmp_path: Path, fake_clock: FakeClock):
    """Feature off, page form without facts section or dossier
    without state → nothing due."""
    world = World(tmp_path / "a", fake_clock)
    world.dossier(3301, filled=True, parts={"reason": {}})
    world.facts(world.total(3301, "Vertrag.txt"))
    assert world.items(NIGHT, WITHOUT).item == ()
    ledger.close(world.book)

    world = World(tmp_path / "b", fake_clock, {"dossier": {"page": PAGE[:2]}})
    world.dossier(3301, filled=True)
    world.facts(world.total(3301, "Vertrag.txt"))
    assert world.items(NIGHT, FACTS).item == ()
    ledger.close(world.book)


def _plain(value: Any) -> Any:
    """A default of the registry (read-only mappings, tuples) as plain JSON values."""
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def test_default_page_shape_reads_documents_and_key_facts(tmp_path: Path, fake_clock: FakeClock):
    """With the default page shape the switch `facts` is on, and the list holds
    reading the documents and the key facts — a company on defaults gets both."""
    entry = registry.ENTRIES["dossier.page"]
    page = _plain(
        registry.default_value("dossier.page", entry, registry.ENTRIES["language"].default)
    )
    world = World(tmp_path, fake_clock, {"dossier": {"page": page}})
    switch = ai_features.features(world.round).switch
    assert switch.facts
    dossier = world.dossier(3301, filled=True)
    steps = _steps(world.items(NIGHT, switch), dossier)
    assert STEP.DOCUMENTS in steps and STEP.KEY_FACTS in steps
    ledger.close(world.book)


def test_correction_makes_text_sections_due(world: World, fake_clock: FakeClock):
    """A correction makes the text sections due; the session writes all AI parts
    with it. A successful update begun afterwards has worked it in."""
    dossier = world.dossier(3301, filled=True)
    fake_clock.places(datetime(2026, 11, 19, 8, 0))
    world.ai(dossier, STEP.INITIAL_FILL, "e", OK)
    (note,) = world.notes(
        3301, "- 2026-11-20 10:00 Anna: Du hast vergessen, dass die Lieferzeit das Wichtigste ist."
    )

    item = _item(world.items(NIGHT, WITHOUT), dossier, STEP.UPDATE)
    assert item.corrections == (note.checksum,)
    assert item.parts == ("key_figures", "about_what")
    assert item.core_documents == ()
    assert item.level is LEVEL.MAINTENANCE

    fake_clock.places(datetime(2026, 11, 20, 23, 0))
    world.ai(dossier, STEP.UPDATE, item.inputs, OK)
    assert world.items(NIGHT, WITHOUT).item == ()


def test_correction_before_the_initial_fill_is_worked_in(world: World, fake_clock: FakeClock):
    dossier = world.dossier(3301, filled=True)
    world.notes(3301, "- 2026-11-18 10:00 Anna: Lieferzeit ist das Wichtigste.")
    fake_clock.places(datetime(2026, 11, 19, 8, 0))
    world.ai(dossier, STEP.INITIAL_FILL, "e", OK)
    assert world.items(NIGHT, WITHOUT).item == ()


def test_correction_on_a_resting_case_updates_at_level_2(world: World):
    """An open correction raises the update of a resting case; new core documents alone do not."""
    dossier = world.dossier(3301, filled=True, base=[], change=RESTING)
    item = _item(world.items(), dossier, STEP.UPDATE)
    assert (item.level, item.category) == (LEVEL.LEGACY, CATEGORY.LEGACY)

    world.notes(3301, "- 2026-11-20 10:00 Anna: Lieferzeit ist das Wichtigste.")
    item = _item(world.items(), dossier, STEP.UPDATE)
    assert (item.level, item.category) == (LEVEL.MAINTENANCE, CATEGORY.MAINTENANCE)


# --- Settled in the notes ----------------------------------------------------------------------

ACCEPTANCE = {"appointments": [{"type": "Abnahme", "from": "2026-12-01"}]}
APPLIES = "- 2026-11-20 10:00 Anna: [a3f9c1] Abnahme am 2026-12-01."


def _worked_in(world: World, fake_clock: FakeClock, *lines: str) -> str:
    """A dossier whose key facts and text sections know these lines."""
    dossier = world.dossier(3301, filled=True, parts={"reason": {}})
    world.facts(world.total(3301, "Vertrag.txt"))
    for entry in world.notes(3301, *lines):
        world.facts(entry.checksum, ACCEPTANCE)
    fake_clock.places(datetime(2026, 11, 20, 11, 0))
    world.ai(dossier, STEP.UPDATE, "e", OK)
    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    if lines:
        world.state(3301, change_until="2026-11-20T10:00")
    assert world.items(NIGHT, FACTS).item == ()
    return dossier


@pytest.mark.parametrize("text", ["[a3f9c1-] ist egal", "[a3f9c1-]"])
def test_settled_as_none_only_advances(world: World, fake_clock: FakeClock, text: str):
    """The page is built without AI, nothing is read and no text section is written."""
    dossier = _worked_in(world, fake_clock)
    (note,) = world.notes(3301, f"- 2026-11-20 12:00 Anna: {text}")
    (item,) = world.items(NIGHT, FACTS).item
    assert (item.step, item.only_advance) == (STEP.KEY_FACTS, True)
    assert item.corrections == (note.checksum,)

    world.state(3301, change_until="2026-11-20T12:00")
    assert world.items(NIGHT, FACTS).item == ()
    assert _steps(world.items(NIGHT, WITHOUT), dossier) == []


@pytest.mark.parametrize("id_", ["a3f9c1", "b00000"])
def test_reopened_makes_key_facts_and_update_due(world: World, fake_clock: FakeClock, id_: str):
    """Also under another id of the entry, and without a filter text."""
    dossier = _worked_in(world, fake_clock, APPLIES)
    world.parts(3301, _found(_finding(also=("b00000",))))
    again, _ = world.notes(3301, f"- 2026-11-20 12:00 Anna: [{id_}?] doch nicht sicher", APPLIES)
    items = world.items(NIGHT, FACTS)
    assert set(_steps(items, dossier)) == {STEP.KEY_FACTS, STEP.UPDATE}
    assert not _item(items, dossier, STEP.KEY_FACTS).only_advance
    assert _item(items, dossier, STEP.UPDATE).corrections == (again.checksum,)


def test_value_that_applies_is_read_and_worked_in(world: World, fake_clock: FakeClock):
    dossier = _worked_in(world, fake_clock)
    (note,) = world.notes(3301, "- 2026-11-20 12:00 Anna: [a3f9c1] Abnahme am 2026-12-01.")
    items = world.items(NIGHT, FACTS)
    assert _item(items, dossier, STEP.DOCUMENTS).documents == (note.checksum,)
    assert _item(items, dossier, STEP.UPDATE).corrections == (note.checksum,)


# --- Parties -----------------------------------------------------------------------------------


def _occurrences(text: str) -> manifest.Occurrences:
    discovery = manifest.Occurrence(
        rel_path="Brief.txt",
        name="Brief.txt",
        date=None,
        anchor=("12345",),
        text=text,
        count=1,
        further_occurrence_locations=(),
    )
    return manifest.Occurrences(occurrences=(discovery,), mail_header_data=())


def test_parties_at_level_2(world: World):
    """Changed occurrences bring parties to level 2; identical ones with a missing list too.
    Of a resting case they are legacy."""
    world.occurrences[_id(3301)] = _occurrences("Muster GmbH, 12345 Ort")
    world.occurrences[_id(3302)] = _occurrences("Muster GmbH, 12345 Ort")
    dossier = world.dossier(3301, filled=True)
    parties = task_list.Switch(parties=True)
    item = _item(world.items(NIGHT, parties), dossier, STEP.PARTIES)
    assert (item.level, item.category) == (LEVEL.MAINTENANCE, CATEGORY.MAINTENANCE)

    imprint = manifest.occurrence_imprint(manifest.read(world.round.start.work_dir, dossier))
    world.state(3301, parties_base=imprint)
    world.parts(3301, {dossier_parts.PARTIES: {"parties": []}})
    assert world.items(NIGHT, parties).item == ()

    world.parts(3301, {dossier_parts.PARTIES: None})
    assert _steps(world.items(NIGHT, parties), dossier) == [STEP.PARTIES]
    assert world.items(NIGHT, WITHOUT).item == ()

    resting = world.dossier(3302, filled=True, change=RESTING)
    item = _item(world.items(NIGHT, parties), resting, STEP.PARTIES)
    assert (item.level, item.category) == (LEVEL.LEGACY, CATEGORY.LEGACY)


def test_parties_without_occurrences_not_due(world: World):
    """Without occurrences (not searched) the AI is not asked."""
    world.dossier(3301, filled=True)
    assert world.items(NIGHT, task_list.Switch(parties=True)).item == ()


def test_captions_in_the_jobs_make_nothing_due(tmp_path: Path, fake_clock: FakeClock):
    """The stored values are those of the time before the jobs named the captions: neither a
    document nor the key facts nor the parties nor the dossier may become due by that alone."""
    page = json.loads(json.dumps(PAGE))
    for section in page:
        section["snippet"][0]["fields"][0]["caption"] = "Überschrift: A"
    header = {**CONFIG["dossier"]["header_fields"][0], "caption": "Lage"}
    world = World(tmp_path, fake_clock, {"dossier": {"page": page, "header_fields": [header]}})
    world.occurrences[_id(3301)] = _occurrences("Muster GmbH, 12345 Ort")
    world.dossier(
        3301,
        filled=True,
        parts={"reason": {}, dossier_parts.PARTIES: {"parties": []}},
        state={
            "facts_fingerprint": "53df588fef48a28004cdf0f1bc379388e23193370dd6aeffc38c5e052441a45c",
            "parties_base": "659f9428e02f0e46f037d86d285786bf523f2a0e9fbac92386ff2618b4d78847",
        },
    )
    world.facts(
        world.total(3301, "Vertrag.txt"),
        {"document_type": "Vertrag", "numbers": [{"type": "Auftragsnummer", "value": "A-1"}]},
        job="11e66f986389",
    )
    assert world.items(NIGHT, dataclasses.replace(WITH_EDITION, parties=True)).item == ()
    ledger.close(world.book)


# --- Filter of the contradictions ----------------------------------------------------------------

FILTER = "Sums from 100 € on count."


def _finding(id_: str = "a3f9c1", *, text: str | None = None, **more: Any) -> findings.Finding:
    """An open contradiction; `text`: the filter text it was judged under."""
    judged = None
    if text is not None:
        checksum_ = findings.filter_checksum(text)
        judged = findings.Judgement(show=False, reason="small", checksum=checksum_)
    return findings.Finding(
        id=id_,
        kind=findings.CONTRADICTION,
        subject="Summe",
        places=tuple(
            findings.Place(checksum="", rel_path="Vertrag.txt", date="", value=value)
            for value in ("18.200 €", "18.900 €")
        ),
        what="Zwei Summen.",
        found_by="key_facts",
        found_on="2026-11-20",
        filter=judged,
        **more,
    )


def _found(*items: findings.Finding) -> dict[str, Any]:
    return {dossier_parts.FINDINGS: findings.dump(items)}


@pytest.fixture
def filtering(tmp_path: Path, fake_clock: FakeClock):
    built = World(tmp_path, fake_clock, {"dossier": {"findings_filter": FILTER}})
    yield built
    ledger.close(built.book)


def test_without_filter_text_nothing_is_to_filter(world: World):
    world.dossier(3301, filled=True, parts=_found(_finding(), _finding("b00000", text="old")))
    assert world.items().item == ()


def test_filter_text_makes_exactly_the_dossiers_with_open_findings_due(filtering: World):
    """Judged under another text: due again, also of a resting case, and no other step with it.
    Not due: judged under this text, resolved, settled, reopened, not yet filled."""
    open_ = filtering.dossier(3301, filled=True, parts=_found(_finding(text="old")))
    resting = filtering.dossier(3302, filled=True, change=RESTING, parts=_found(_finding()))
    filtering.dossier(3303, filled=True, parts=_found(_finding(text=FILTER)))
    resolved = findings.Resolved(rel_path="Vertrag.txt", reason="names it", on="2026-11-20")
    filtering.dossier(3304, filled=True, parts=_found(_finding(resolved=resolved)))
    for number, sign in ((3305, "-"), (3306, "?")):
        dossier = filtering.dossier(number, filled=True, parts=_found(_finding()))
        filtering.notes(number, f"- 2026-11-20 10:00 Anna: [a3f9c1{sign}] Text.")
        _text_session_afterwards(filtering, dossier)
    empty = filtering.dossier(3307, parts=_found(_finding()))
    filtering.dossier(3308, filled=True)
    assert _short(filtering.items()) == [
        (open_, STEP.FINDINGS, 2),
        (empty, STEP.INITIAL_FILL, 4),
        (resting, STEP.FINDINGS, 5),
    ]


def test_filter_comes_last_and_its_state_is_text_and_findings(filtering: World):
    filtering.occurrences[_id(3301)] = _occurrences("Muster GmbH, 12345 Ort")
    dossier = filtering.dossier(3301, filled=True, base=[], parts=_found(_finding()))
    listed = filtering.items(NIGHT, task_list.Switch(parties=True))
    assert _steps(listed, dossier) == [STEP.UPDATE, STEP.PARTIES, STEP.FINDINGS]
    before = _item(listed, dossier, STEP.FINDINGS).inputs
    filtering.parts(3301, _found(_finding(), _finding("b00000", text="old")))
    assert _item(filtering.items(), dossier, STEP.FINDINGS).inputs != before


def test_filter_given_up_leaves_no_trace(filtering: World):
    """Failed twice: not due any more, no line "Nicht möglich"; a new entry tries again."""
    dossier = filtering.dossier(3301, filled=True, parts=_found(_finding()))
    _failed_twice(
        filtering, dossier, STEP.FINDINGS, _item(filtering.items(), dossier, STEP.FINDINGS).inputs
    )
    listed = filtering.items()
    assert (listed.item, listed.not_possible, listed.errors) == ((), (), ())
    lines = task_list.not_possible_lines(filtering.round, filtering.book, dossier, switch=WITHOUT)
    assert lines == ()
    filtering.parts(3301, _found(_finding(), _finding("b00000")))
    assert _steps(filtering.items(), dossier) == [STEP.FINDINGS]


@pytest.mark.parametrize("given_up", [False, True])
def test_request_does_not_wait_for_the_filter(filtering: World, given_up):
    dossier = filtering.dossier(3301, filled=True, parts=_found(_finding()))
    if given_up:
        inputs = _item(filtering.items(), dossier, STEP.FINDINGS).inputs
        _failed_twice(filtering, dossier, STEP.FINDINGS, inputs)
    filtering.request("3301.json", dossier_id=dossier)
    (item,) = filtering.items(DAY).item
    assert (item.end, item.failure) == (END.PREPARE, None)


# --- Before the session ------------------------------------------------------------------------


def test_still_open_checks_the_one_dossier(world: World):
    dossier = world.dossier(3301, filled=True, base=[])
    (item,) = world.items().item
    assert task_list.still_open(world.round, world.book, item, switch=WITHOUT) == item

    world.state(3301, base=world.totals(3301))
    assert task_list.still_open(world.round, world.book, item, switch=WITHOUT) is None
    assert dossier == item.dossier_id


def test_still_open_computes_documents_and_key_facts_fresh(world: World):
    dossier = world.dossier(3301, filled=True, parts={"reason": {}})
    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    items = world.items(NIGHT, FACTS)
    documents = _item(items, dossier, STEP.DOCUMENTS)
    reason = _item(items, dossier, STEP.KEY_FACTS)

    world.facts(
        world.total(3301, "Vertrag.txt"),
        {"document_type": "Vertrag", "numbers": [{"type": "Auftragsnummer", "value": "A-1"}]},
    )
    assert task_list.still_open(world.round, world.book, documents, switch=FACTS) is None
    fresh = task_list.still_open(world.round, world.book, reason, switch=FACTS)
    assert fresh is not None and fresh.inputs != reason.inputs

    world.state(3301, facts_fingerprint=_fingerprint(world, 3301))
    assert task_list.still_open(world.round, world.book, reason, switch=FACTS) is None


def test_still_open_leaves_items_without_session_standing(world: World):
    dossier = world.dossier(3301, filled=True)
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY).item
    assert task_list.still_open(world.round, world.book, item, switch=WITHOUT) is item


def test_still_open_keeps_request_and_last(world: World):
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY).item
    fresh = task_list.still_open(world.round, world.book, item, switch=WITHOUT)
    assert fresh == item


def test_still_open_last_item_no_longer_due_is_prepared(world: World):
    """If the last step of a request drops out on the way (for instance after given-up
    documents), the request gets its end "prepared" instead of `None`."""
    dossier = world.dossier(3301, filled=True, base=[])
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY).item
    assert item.last and item.step is not None

    world.state(3301, base=world.totals(3301))
    fresh = task_list.still_open(world.round, world.book, item, switch=WITHOUT)
    assert fresh is not None
    assert fresh.end is END.PREPARE
    assert fresh.step is None
    assert fresh.last and fresh.request == item.request


def _without_state(folder, names=()):
    return dossier_parts.Parts(state=None, parts={}, inventory=None, edit=None, errors=None)


def _locked(folder, names=()):
    raise PermissionError("locked")


def test_still_open_last_item_unreadable_dossier_is_not_possible(
    world: World, monkeypatch: pytest.MonkeyPatch
):
    """If the state of the dossier before the last step is invalid, the request ends with
    "not possible"; an item without a request drops out as before."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY).item

    monkeypatch.setattr(dossier_parts, "read", _without_state)
    fresh = task_list.still_open(world.round, world.book, item, switch=WITHOUT)
    assert fresh is not None
    assert fresh.end is END.NOT_POSSIBLE
    assert fresh.reason == task_list.DOSSIER_NOT_READABLE
    assert fresh.last and fresh.request == item.request

    without = dataclasses.replace(item, request=None, last=False)
    assert task_list.still_open(world.round, world.book, without, switch=WITHOUT) is None


def test_still_open_dossier_just_not_readable_waits(world: World, monkeypatch: pytest.MonkeyPatch):
    """Principle "environment waits": If the dossier cannot be read right now (network,
    lock), the request does not end — the item drops out only for this round."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY).item

    monkeypatch.setattr(dossier_parts, "read", _locked)
    assert task_list.still_open(world.round, world.book, item, switch=WITHOUT) is None


@pytest.mark.parametrize(
    ("change", "before", "after", "category"),
    [
        (CHANGE, LEVEL.MAINTENANCE, LEVEL.INITIAL_FILL, CATEGORY.MAINTENANCE),
        (RESTING, LEVEL.LEGACY, LEVEL.LEGACY_INITIAL_FILL, CATEGORY.LEGACY),
    ],
    ids=["running", "resting"],
)
def test_still_open_update_turned_initial_fill_keeps_the_category(
    world: World, change: datetime, before: Any, after: Any, category: Any
):
    """If the basis is gone before the session, the update becomes an initial fill — with the
    level of the initial fill; whether the case is running stays as in the list."""
    dossier = world.dossier(3301, filled=True, base=[], change=change)
    item = _item(world.items(), dossier, STEP.UPDATE)
    assert (item.level, item.category) == (before, category)

    world.state(3301, base=None)
    fresh = task_list.still_open(world.round, world.book, item, switch=WITHOUT)
    assert fresh is not None and fresh.step is STEP.INITIAL_FILL
    assert (fresh.level, fresh.category) == (after, category)


@pytest.mark.parametrize(
    ("change", "correction", "level", "category"),
    [
        (CHANGE, False, LEVEL.MAINTENANCE, CATEGORY.MAINTENANCE),
        (RESTING, False, LEVEL.LEGACY, CATEGORY.LEGACY),
        (RESTING, True, LEVEL.MAINTENANCE, CATEGORY.MAINTENANCE),
    ],
    ids=["running", "resting", "resting with correction"],
)
def test_still_open_initial_fill_turned_update(
    tmp_path: Path,
    fake_clock: FakeClock,
    change: datetime,
    correction: bool,
    level: Any,
    category: Any,
):
    """If the dossier was filled meanwhile and a core document is still new, the initial fill
    becomes an update — legacy for a resting case, unless a correction is open."""
    world = World(tmp_path, fake_clock, {"ai": {"legacy_prepare": True}})
    dossier = world.dossier(3301, change=change)
    item = _item(world.items(), dossier, STEP.INITIAL_FILL)

    world.parts(3301, FULL_PARTS)
    world.state(3301, base=[])
    if correction:
        world.notes(3301, "- 2026-11-20 10:00 Anna: Lieferzeit ist das Wichtigste.")
    fresh = task_list.still_open(world.round, world.book, item, switch=WITHOUT)
    assert fresh is not None and fresh.step is STEP.UPDATE
    assert (fresh.level, fresh.category) == (level, category)
    ledger.close(world.book)


def test_still_open_keeps_the_level_of_a_resting_case(tmp_path: Path, fake_clock: FakeClock):
    """Unchanged step: the level stays — the documents of a resting case remain legacy, its
    initial fill remains an initial fill."""
    world = World(tmp_path, fake_clock, {"ai": {"legacy_prepare": True}})
    resting = world.dossier(3301, change=NIGHT - timedelta(days=300))
    items = world.items(NIGHT, FACTS)
    for step, level in (
        (STEP.DOCUMENTS, LEVEL.LEGACY_DOCUMENTS),
        (STEP.INITIAL_FILL, LEVEL.LEGACY_INITIAL_FILL),
    ):
        item = _item(items, resting, step)
        assert item.level is level
        fresh = task_list.still_open(world.round, world.book, item, switch=FACTS)
        assert fresh is not None and (fresh.level, fresh.category) == (level, CATEGORY.LEGACY)
    ledger.close(world.book)


def test_still_open_request_stays_a_request_when_the_step_changes(world: World):
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)
    (item,) = world.items(DAY).item
    assert (item.step, item.level) == (STEP.INITIAL_FILL, LEVEL.REQUEST)

    world.parts(3301, FULL_PARTS)
    world.state(3301, base=[])
    fresh = task_list.still_open(world.round, world.book, item, switch=WITHOUT)
    assert fresh is not None and fresh.step is STEP.UPDATE
    assert (fresh.level, fresh.category) == (LEVEL.REQUEST, CATEGORY.REQUEST)
    assert fresh.request == item.request and fresh.last == item.last


def test_request_dossier_just_not_readable_waits(world: World, monkeypatch: pytest.MonkeyPatch):
    """If the dossier of a request cannot be read right now while building, it gets no
    final item: it stays in the inbox and comes again in the next round."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)

    monkeypatch.setattr(dossier_parts, "read", _locked)
    items = world.items(DAY)
    assert items.item == ()
    assert items.skipped == (dossier,)


def test_request_unreadable_dossier_is_not_possible(world: World, monkeypatch: pytest.MonkeyPatch):
    """If the state of the dossier of a request is already invalid while building, it gets
    a final item "not possible" instead of none at all."""
    dossier = world.dossier(3301)
    world.request("3301.json", dossier_id=dossier)

    monkeypatch.setattr(dossier_parts, "read", _without_state)
    items = world.items(DAY)
    (item,) = items.item
    assert item.dossier_id == dossier
    assert item.end is END.NOT_POSSIBLE
    assert item.reason == task_list.DOSSIER_NOT_READABLE
    assert item.last and item.step is None
    assert item.request is not None and item.request.file == "3301.json"
    assert item.dossier == world.folder(3301)
    assert items.skipped == (dossier,)


# --- Helpers -----------------------------------------------------------------------------------


def _fingerprint(world: World, number: int) -> str:
    """The fingerprint, as the key facts write it into the state after a session."""
    save = ai_cache.facts_load(world.book)
    entries = human_task.note_read(world.folder(number), dossier_publish.notes_blocks())
    headers = {e.checksum: e for e in entries}
    sources = [
        facts_list.Source(checksum=total, rel_path=rel_path, facts=save[total].facts)
        for rel_path, (total, text, *_remainder) in world.files[_id(number)].items()
        if total in save and text is not None
    ]
    for note in human_task.as_documents(entries):
        if note.checksum in save:
            header = headers[note.checksum]
            sources.append(
                facts_list.Source(
                    checksum=note.checksum,
                    rel_path=note.rel_path,
                    facts=save[note.checksum].facts,
                    note=facts_list.NoteHeader(
                        author=header.author, time=header.time, date=header.date
                    ),
                )
            )
    return facts_list.compose(sources).fingerprint


def _text_session_afterwards(world: World, dossier_id: str) -> None:
    """A successful update after the correction: the text sections are worked in."""
    beforehand = clock.now()
    world.fake_clock.places(datetime(2026, 11, 21, 23, 0))
    world.ai(dossier_id, STEP.UPDATE, "afterwards", OK, run="ki_runde-nachher")
    world.fake_clock.places(beforehand)
