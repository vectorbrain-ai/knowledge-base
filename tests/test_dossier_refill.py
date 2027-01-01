"""Tests for `tasks.dossier_refill`: refill orders (`dossier.refill`) in the AI round.

The world is that of `test_ai_round`: really read cases, a test connector and the real round. An
order notes the part in all prepared dossiers once, before the first session of the round; the
existing refill and key facts steps write it anew, and until then the old text stays.
"""

import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from tests import test_ai_round as rounds
from tests.test_ai_round import DAY, DORMANT, END, FIRST_NIGHT, NIGHT, RESULT, STEP
from vbkb import domain
from vbkb.cli import settings_change
from vbkb.storage import dossier_key, dossier_parts, human_task, ledger, manifest
from vbkb.tasks import dossier_publish, dossier_refill, start_check, task_list

ORDER = domain.Event.DOSSIER_REFILL
HEADER = "header"
FIXED = {
    "title": "Fest",
    "source": "ai",
    "snippet": [
        {
            "part": "fixed",
            "instruction": "Nur einmal.",
            "update": False,
            "fields": [{"name": "text", "type": "text"}],
        }
    ],
}
HEADER_FIELDS = [{"name": "contact", "type": "text", "instruction": "Wer?"}]


def _answer(**parts: str):
    """Every dossier session answers with these parts, those not asked for left out."""

    def behavior(job: domain.AiJob) -> domain.AiAnswer | None:
        if job.task_type not in (STEP.INITIAL_FILL, STEP.UPDATE, STEP.REFILL):
            return None
        asked = parts if job.task_type != STEP.REFILL else _asked(job, parts)
        blocks = [f"=== {name}\n{text}".rstrip() for name, text in asked.items()]
        return domain.AiAnswer(text="\n".join([*blocks, "=== end"]))

    return behavior


def _asked(job: domain.AiJob, parts: dict[str, str]) -> dict[str, str]:
    return {name: text for name, text in parts.items() if f"=== {name}" in job.text}


FIRST = {"key_figures": "location: Nord", "fixed": "text: alt", HEADER: "contact: Alt"}
SECOND = {"key_figures": "location: Süd", "fixed": "text: neu", HEADER: "contact: Neu"}


@pytest.fixture
def world(tmp_path, monkeypatch):
    dossier = {"page": [*rounds.PAGE, FIXED], "header_fields": HEADER_FIELDS}
    built = rounds._world(tmp_path, monkeypatch, dossier=dossier)
    built.ai.behavior = _answer(**FIRST)
    yield built
    if (built.location.log_folder / ledger.FILE_NAME).exists():
        ledger.close(built.book())


def _order(world, *orders: tuple[str, str]) -> None:
    entries = [{"part": part, "mark": mark} for part, mark in orders]
    world.location.config_change({"dossier": {"refill": entries}})


def _part(world, number: int, name: str):
    return dossier_parts.read(world.dossier(number), [name]).parts[name]


def _noted(world, number: int) -> list[str] | None:
    return world.state(number).get("rewrite")


def _done(world) -> list[list[str]]:
    return [json.loads(e.text) for e in ledger.events(world.book(), event=ORDER)]


def _night(world, day: int):
    """The round of this night, with an empty list of jobs before."""
    world.ai.jobs.clear()
    return world.round(NIGHT + timedelta(days=day))


def _prepared(world, *numbers: int) -> None:
    for number in numbers:
        world.case(number)
    _night(world, 0)
    assert all(world.filled(number) for number in numbers)


# --- Once per mark -----------------------------------------------------------------------------


def test_order_is_carried_out_exactly_once(world):
    _prepared(world, 3301, 3302)
    state = world.state(3301)
    world.ai.behavior = _answer(**SECOND)
    _order(world, ("key_figures", "1"))

    _night(world, 1)

    assert world.ai.types() == [STEP.REFILL, STEP.REFILL]
    for number in (3301, 3302):
        assert _part(world, number, "key_figures")["location"] == "Süd"
        assert _part(world, number, "fixed")["text"] == "alt"
        assert all("Süd" in page for page in world.pages(number)[:1])
    assert _done(world) == [["key_figures", "1"]]
    assert world.state(3301) == {**state, "rewrite": []}

    for day in (2, 3):
        assert _night(world, day).end is END.FINISHED
        assert world.ai.jobs == []
    assert _done(world) == [["key_figures", "1"]]


def test_new_mark_is_a_new_order(world):
    _prepared(world, 3301)
    _order(world, ("key_figures", "1"))
    _night(world, 1)
    world.ai.behavior = _answer(**SECOND)
    _order(world, ("key_figures", "1"), ("key_figures", "2"))

    _night(world, 2)

    assert world.ai.types() == [STEP.REFILL]
    assert _part(world, 3301, "key_figures")["location"] == "Süd"
    assert _done(world) == [["key_figures", "1"], ["key_figures", "2"]]
    _night(world, 3)
    assert world.ai.jobs == []


def test_nothing_found_is_not_asked_again(world):
    """The AI finds nothing: the part is rightly empty and stays so."""
    _prepared(world, 3301)
    world.ai.behavior = _answer(key_figures="")
    _order(world, ("key_figures", "1"))

    _night(world, 1)
    assert world.ai.types() == [STEP.REFILL]
    assert _part(world, 3301, "key_figures") is not None
    _night(world, 2)
    assert world.ai.jobs == []


# --- Which parts and dossiers ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("part", "field", "value"), [(HEADER, "contact", "Neu"), ("fixed", "text", "neu")]
)
def test_header_and_snippet_without_updates(world, part, field, value):
    _prepared(world, 3301)
    world.ai.behavior = _answer(**SECOND)
    _order(world, (part, "1"))

    _night(world, 1)

    assert world.ai.types() == [STEP.REFILL]
    assert _part(world, 3301, part)[field] == value
    assert _part(world, 3301, "key_figures")["location"] == "Nord"


def test_part_from_the_facts(tmp_path, monkeypatch):
    world = rounds._prepared_dossier(tmp_path, monkeypatch)
    assert _part(world, 3301, "reason")["appointments"] == "Abnahme"
    new = rounds.KEY_FACTS_ANSWER.replace("Abnahme", "Übergabe")
    world.ai.behavior = lambda job: (
        domain.AiAnswer(text=new) if job.task_type == STEP.KEY_FACTS else None
    )
    _order(world, ("reason", "1"))

    rounds._night(world, 1)

    assert world.ai.types() == [STEP.KEY_FACTS]
    assert _part(world, 3301, "reason")["appointments"] == "Übergabe"
    rounds._night(world, 2)
    assert world.ai.jobs == []
    ledger.close(world.book())


KEY_FACTS_NEW = rounds.KEY_FACTS_ANSWER.replace("Abnahme", "Übergabe")


@pytest.fixture
def facts_before_fill(tmp_path, monkeypatch):
    """A running case whose key facts are written while its initial fill is still pending; the
    header and an AI part lie there as well."""
    real = rounds.key_facts.execute
    world = rounds._documents_world(tmp_path, monkeypatch, bundle=10)
    monkeypatch.setattr(rounds.key_facts, "execute", real)
    world.location.config_change({"dossier": {"header_fields": HEADER_FIELDS}})
    rounds._case_with_documents(world, 3301, 1)
    fails = rounds._error(domain.AiErrorType.JOB, STEP.INITIAL_FILL)
    world.ai.behavior = lambda job: fails(job) or rounds._all_steps_answer(job)
    rounds._night(world, 0)
    folder = dossier_parts.parts_folder(world.dossier(3301))
    (folder / "key_figures.json").write_text('{"location": "x"}', encoding="utf-8")
    (folder / f"{HEADER}.json").write_text('{"contact": "y"}', encoding="utf-8")
    assert not world.filled(3301)
    assert _part(world, 3301, "reason")["appointments"] == "Abnahme"
    world.ai.behavior = lambda job: (
        domain.AiAnswer(text=KEY_FACTS_NEW) if job.task_type == STEP.KEY_FACTS else fails(job)
    )
    yield world
    ledger.close(world.book())


ALL_PARTS = (("reason", "1"), ("key_figures", "1"), (HEADER, "1"))


def test_part_from_the_facts_before_the_initial_fill(facts_before_fill):
    """The initial fill does not write it: only this part is noted, and the key facts write it
    anew, once."""
    world = facts_before_fill
    _order(world, *ALL_PARTS)

    rounds._night(world, 1)

    assert world.ai.types().count(STEP.KEY_FACTS) == 1
    assert not world.filled(3301)
    assert _part(world, 3301, "reason")["appointments"] == "Übergabe"
    assert _part(world, 3301, "key_figures") == {"location": "x"}
    assert _part(world, 3301, HEADER) == {"contact": "y"}
    assert _noted(world, 3301) == []
    assert _done(world) == [list(order) for order in ALL_PARTS]

    world.ai.behavior = lambda job: (
        domain.AiAnswer(text=KEY_FACTS_NEW) if job.task_type == STEP.KEY_FACTS else None
    )
    rounds._night(world, 2)
    assert STEP.KEY_FACTS not in world.ai.types()


def test_part_from_the_facts_without_documents_keeps_its_text(facts_before_fill):
    world = facts_before_fill
    dossier_parts.change(
        world.dossier(3301), lambda _: dossier_parts.Change(state={"count_documents": 0})
    )
    _order(world, ("reason", "1"))
    rounds._night(world, 1)
    assert STEP.KEY_FACTS not in world.ai.types()
    assert _part(world, 3301, "reason")["appointments"] == "Abnahme"


@pytest.mark.parametrize(("part", "waits"), [("reason", True), ("key_figures", False)])
def test_part_from_the_facts_without_manifests_keeps_the_order_open(facts_before_fill, part, waits):
    """Not lost: the part is there and would be noted if the manifest were."""
    world = facts_before_fill
    _order(world, (part, "1"))
    _manifests_away(world)
    rounds._night(world, 1)
    assert _done(world) == ([] if waits else [[part, "1"]])


def test_unprepared_dossier_stays_untouched(world):
    """No initial fill yet: it writes the AI parts with the shape of today, the order takes none."""
    _prepared(world, 3301)
    world.case(3302, time_=DORMANT)
    world.location.config_change({"ai": {"legacy_prepare": False}})
    folder = dossier_parts.parts_folder(world.dossier(3302))
    (folder / "key_figures.json").write_text('{"location": "x"}', encoding="utf-8")
    _order(world, ("key_figures", "1"))

    _night(world, 1)

    assert not world.filled(3302)
    assert _part(world, 3302, "key_figures") == {"location": "x"}
    assert _done(world) == [["key_figures", "1"]]


def test_dossier_without_documents_keeps_its_text(world):
    """Nothing is due on it, so nobody would write the part again."""
    _prepared(world, 3301)
    dossier_parts.change(
        world.dossier(3301), lambda _: dossier_parts.Change(state={"count_documents": 0})
    )
    world.ai.behavior = _answer(**SECOND)
    _order(world, ("key_figures", "1"))
    _night(world, 1)
    assert world.ai.jobs == []
    assert _part(world, 3301, "key_figures")["location"] == "Nord"


def test_notes_and_parties_list_stay(world):
    _prepared(world, 3301)
    dossier = world.dossier(3301)
    parties = dossier_parts.parts_folder(dossier) / f"{dossier_parts.PARTIES}.json"
    parties.write_text('{"entries": []}', encoding="utf-8")
    notes = dossier / human_task.NOTES
    before = notes.read_bytes()
    _order(world, ("key_figures", "1"), (HEADER, "1"))
    _night(world, 1)
    assert parties.read_text(encoding="utf-8") == '{"entries": []}'
    assert notes.read_bytes() == before


@pytest.mark.parametrize("part", ["gone", "", "parties_list"])
def test_part_that_does_not_exist_is_passed_over(world, part):
    _prepared(world, 3301)
    _order(world, (part, "1"))
    assert _night(world, 1).end is END.FINISHED
    assert world.ai.jobs == [] and _done(world) == []


# --- The old text stays until the new one is there ---------------------------------------------


def _old_text_stays(world, number: int) -> None:
    assert _part(world, number, "key_figures")["location"] == "Nord"
    assert all("Nord" in page for page in world.pages(number)[:1])
    assert _noted(world, number) == ["key_figures"]


def test_resting_dossier_keeps_its_text_until_its_turn(world):
    """Nothing of the daily share is left for resting cases, night after night."""
    world.case(3301, time_=DORMANT)
    _night(world, 0)
    assert world.filled(3301)
    world.ai.behavior = _answer(**SECOND)
    _order(world, ("key_figures", "1"))
    world.ai.release = rounds._no(None, domain.AiCategory.LEGACY)
    for day in (1, 2):
        _night(world, day)
        assert world.ai.jobs == []
        _old_text_stays(world, 3301)
    assert _done(world) == [["key_figures", "1"]]

    world.ai.release = None
    world.lock_time.clear()
    _night(world, 3)
    assert world.ai.types() == [STEP.REFILL]
    assert _part(world, 3301, "key_figures")["location"] == "Süd"
    assert _noted(world, 3301) == []


def test_ai_not_reachable_leaves_the_old_text(world):
    _prepared(world, 3301)
    _order(world, ("key_figures", "1"))
    world.ai.behavior = rounds._error(domain.AiErrorType.ENVIRONMENT, STEP.REFILL, "hello")
    for day in (1, 2, 3):
        _night(world, day)
        _old_text_stays(world, 3301)

    world.ai.behavior = _answer(**SECOND)
    _night(world, 4)
    assert _part(world, 3301, "key_figures")["location"] == "Süd"
    assert _noted(world, 3301) == []


def test_ai_that_fails_twice_leaves_the_old_text(world):
    _prepared(world, 3301)
    _order(world, ("key_figures", "1"))
    world.ai.behavior = rounds._error(domain.AiErrorType.JOB)
    for day in (1, 2, 3):
        _night(world, day)
        _old_text_stays(world, 3301)
    assert world.ai.jobs == [] and world.edit(3301) is not None


def test_ai_switched_off_leaves_the_old_text(world):
    _prepared(world, 3301)
    _order(world, ("key_figures", "1"))
    world.ai.behavior = rounds._error(domain.AiErrorType.JOB)
    _night(world, 1)
    for day in (2, 3):
        off = world.round(NIGHT + timedelta(days=day), load=lambda _name: None)
        assert off.end is END.DISABLED
        _old_text_stays(world, 3301)


def test_part_from_the_facts_stays_until_the_key_facts_succeed(tmp_path, monkeypatch):
    world = rounds._prepared_dossier(tmp_path, monkeypatch)
    _order(world, ("reason", "1"))
    world.ai.behavior = rounds._error(domain.AiErrorType.JOB, STEP.KEY_FACTS)
    rounds._night(world, 1)
    assert STEP.KEY_FACTS in world.ai.types()
    assert _part(world, 3301, "reason")["appointments"] == "Abnahme"
    assert _noted(world, 3301) == ["reason"]

    world.ai.behavior = lambda job: (
        domain.AiAnswer(text=KEY_FACTS_NEW) if job.task_type == STEP.KEY_FACTS else None
    )
    rounds._night(world, 2)
    assert _part(world, 3301, "reason")["appointments"] == "Übergabe"
    assert _noted(world, 3301) == []
    ledger.close(world.book())


@pytest.mark.parametrize("part", ["key_figures", HEADER])
def test_noted_part_that_the_shape_lost_is_not_due(world, part):
    _prepared(world, 3301)
    dossier_parts.change(
        world.dossier(3301), lambda _: dossier_parts.Change(state={"rewrite": [part]})
    )
    if part == HEADER:
        world.location.config_change({"dossier": {"header_fields": []}})
    else:
        world.location.config_change({"dossier": {"page": [FIXED]}})
    _night(world, 1)
    assert world.ai.jobs == []


# --- Given up earlier --------------------------------------------------------------------------


def test_part_given_up_earlier_gets_two_new_attempts(world):
    _prepared(world, 3301)
    (dossier_parts.parts_folder(world.dossier(3301)) / "key_figures.json").write_text("")
    world.ai.behavior = rounds._error(domain.AiErrorType.JOB)
    for day in (1, 2):
        _night(world, day)
        assert world.ai.types() == [STEP.REFILL]
    _night(world, 3)
    assert world.ai.jobs == [] and world.edit(3301) is not None
    lines = ledger.once_more_lines(world.book())

    _order(world, ("key_figures", "1"))
    for day in (4, 5):
        _night(world, day)
        assert world.ai.types() == [STEP.REFILL]
    _night(world, 6)
    assert world.ai.jobs == []

    _order(world, ("key_figures", "2"))
    world.ai.behavior = _answer(**SECOND)
    _night(world, 7)
    assert _part(world, 3301, "key_figures")["location"] == "Süd"
    assert world.edit(3301) is None
    assert ledger.once_more_lines(world.book()) == lines  # nothing else counts anew


def test_order_for_another_part_gives_no_new_attempts(world):
    _prepared(world, 3301)
    (dossier_parts.parts_folder(world.dossier(3301)) / "key_figures.json").write_text("")
    world.ai.behavior = rounds._error(domain.AiErrorType.JOB)
    for day in (1, 2):
        _night(world, day)
        assert world.ai.types() == [STEP.REFILL]

    # The order for the other part is through, only the part given up is still missing.
    _order(world, ("fixed", "1"))
    ledger.event_enter(world.book(), process="ai", event=ORDER, text='["fixed", "1"]')
    _night(world, 3)
    assert world.ai.jobs == []


# --- Order of events ---------------------------------------------------------------------------


def test_abort_in_between_starts_no_session_and_is_repeated(world, monkeypatch):
    _prepared(world, 3301, 3302)
    _order(world, ("key_figures", "1"))
    change = dossier_publish.change
    calls = []

    def abort_at_the_second(dossier, *arguments, **more):
        calls.append(dossier)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return change(dossier, *arguments, **more)

    for day in (1, 2):
        calls.clear()
        with monkeypatch.context() as patch:
            patch.setattr(dossier_publish, "change", abort_at_the_second)
            with pytest.raises(KeyboardInterrupt):
                _night(world, day)
        assert world.ai.jobs == [] and _done(world) == []

    _night(world, 3)
    assert world.ai.types() == [STEP.REFILL, STEP.REFILL]
    assert _done(world) == [["key_figures", "1"]]


def test_event_stands_before_the_first_session(world):
    _prepared(world, 3301, 3302)
    _order(world, ("key_figures", "1"))
    during = []
    world.ai.on_start = lambda: during.append(_done(world))
    _night(world, 1)
    assert during == [[["key_figures", "1"]]] * 2


def _fails_for(monkeypatch, dossier, error):
    change = dossier_publish.change

    def fails(folder, *arguments, **more):
        if folder == dossier:
            raise error
        return change(folder, *arguments, **more)

    monkeypatch.setattr(dossier_publish, "change", fails)


@pytest.mark.parametrize(
    "error",
    [
        PermissionError("locked"),
        domain.UnitError("other folder"),
        ValueError("broken"),
        TypeError("program error"),
        KeyError("program error"),
    ],
)
def test_dossier_that_cannot_be_changed_does_not_hold_up_the_event(
    world, monkeypatch, caplog, error
):
    _prepared(world, 3301, 3302)
    _order(world, ("key_figures", "1"))
    dossier = world.dossier(3301)
    _fails_for(monkeypatch, dossier, error)
    caplog.set_level("INFO")

    _night(world, 1)

    assert f"{dossier.name}: not noted for the refill" in caplog.text
    assert "noted in 1 dossiers" in caplog.text
    assert _done(world) == [["key_figures", "1"]]
    assert world.ai.types() == [STEP.REFILL]  # only 3302


def test_web_page_that_fails_is_not_called_not_noted(world, monkeypatch, caplog):
    _prepared(world, 3301)
    _order(world, ("key_figures", "1"))
    caplog.set_level("INFO")
    name = world.dossier(3301).name

    def fails(*_arguments, **_more):
        raise PermissionError("locked")

    # Only during the order: the refill writes the web page again.
    work = dossier_refill.work

    def work_without_web_page(*arguments):
        with monkeypatch.context() as patch:
            patch.setattr(dossier_publish, "web_page", fails)
            return work(*arguments)

    monkeypatch.setattr(dossier_refill, "work", work_without_web_page)
    _night(world, 1)

    assert "not noted" not in caplog.text
    assert f"{name}: noted for the refill, but its web page was not rebuilt" in caplog.text
    assert "noted in 1 dossiers" in caplog.text
    assert _done(world) == [["key_figures", "1"]]
    assert world.ai.types() == [STEP.REFILL]


def test_memory_gone_in_between_ends_the_round_without_event(world, monkeypatch):
    _prepared(world, 3301, 3302)
    _order(world, ("key_figures", "1"))
    with monkeypatch.context() as patch:
        _fails_for(patch, world.dossier(3301), FileNotFoundError("gone"))
        answers = iter([(), ("memory gone",)])
        patch.setattr(start_check, "check", lambda *a, **m: next(answers))
        round_ = _night(world, 1)
    assert (round_.end, round_.reason) == (END.QUIET, "memory gone")
    assert world.ai.jobs == [] and _done(world) == []

    _night(world, 2)
    assert world.ai.types() == [STEP.REFILL, STEP.REFILL]


def _manifests_away(world) -> tuple[Path, Path]:
    """The work folder was deleted and created anew: no manifest is there."""
    folder = world.location.work_dir / manifest.MANIFEST_FOLDER
    away = folder.with_name("away")
    folder.rename(away)
    return away, folder


def test_without_manifests_the_order_stays_open(world):
    """Prepared dossiers are there, only their manifests are missing."""
    _prepared(world, 3301)
    world.ai.behavior = _answer(**SECOND)
    _order(world, ("key_figures", "1"))
    dossier = world.dossier(3301)
    away, folder = _manifests_away(world)

    assert _night(world, 1).end is END.FINISHED
    assert _done(world) == [] and world.ai.jobs == []
    assert dossier_parts.read(dossier, ["key_figures"]).parts["key_figures"]["location"] == "Nord"

    if folder.exists():
        folder.rename(folder.with_name("empty"))
    away.rename(folder)
    _night(world, 2)
    assert _done(world) == [["key_figures", "1"]]
    assert _part(world, 3301, "key_figures")["location"] == "Süd"


def test_new_company_without_dossiers_is_through_at_once(world):
    """Otherwise the first fill would be followed by a refill of everything."""
    _order(world, ("key_figures", "1"))
    assert _night(world, 0).end is END.FINISHED
    assert _done(world) == [["key_figures", "1"]]

    world.case(3301)
    _night(world, 1)
    assert world.ai.types() == [STEP.INITIAL_FILL]
    _night(world, 2)
    assert world.ai.jobs == []


def test_dossiers_without_initial_fill_and_manifests_do_not_keep_the_order_open(world):
    world.case(3301)
    _order(world, ("key_figures", "1"))
    _manifests_away(world)
    _night(world, 0)
    assert _done(world) == [["key_figures", "1"]]


def test_memory_gone_without_manifests_leaves_the_order_open(world, monkeypatch):
    _order(world, ("key_figures", "1"))
    with monkeypatch.context() as patch:
        answers = iter([(), ("memory gone",)])
        patch.setattr(start_check, "check", lambda *a, **m: next(answers))
        round_ = _night(world, 0)
    assert (round_.end, round_.reason) == (END.QUIET, "memory gone")
    assert _done(world) == []


def test_dossiers_not_readable_without_manifests_leave_the_order_open(world, monkeypatch):
    _prepared(world, 3301)
    _order(world, ("key_figures", "1"))
    _manifests_away(world)

    def fails(*_arguments):
        raise PermissionError("locked")

    monkeypatch.setattr(dossier_key, "dossiers_of_type", fails)
    assert _night(world, 1).end is END.FINISHED
    assert _done(world) == []


# --- When --------------------------------------------------------------------------------------


def test_only_when_maintenance_or_legacy_may_start(world):
    _prepared(world, 3301)
    _order(world, ("key_figures", "1"))

    assert world.round(DAY + timedelta(days=1)).end is END.FINISHED
    assert _done(world) == [] and _part(world, 3301, "key_figures")

    world.ai.release = rounds._no(None, domain.AiCategory.MAINTENANCE)
    world.case(3302)
    world.request(3302)  # with a request the round does not end at the refusal
    _night(world, 1)
    assert world.filled(3302)
    assert _done(world) == [] and _part(world, 3301, "key_figures")

    world.ai.release = None
    world.lock_time.clear()
    _night(world, 2)
    assert _done(world) == [["key_figures", "1"]]


def test_in_the_legacy_window(world):
    _prepared(world, 3301)
    rounds._own_legacy_window(world)
    _order(world, ("key_figures", "1"))
    world.round(FIRST_NIGHT.replace(hour=20, minute=30))
    assert _done(world) == [["key_figures", "1"]]
    # A running case: its turn is at night, until then the old text stays.
    assert _part(world, 3301, "key_figures")["location"] == "Nord"
    assert _noted(world, 3301) == ["key_figures"]


def test_without_entries_nothing_happens(world, monkeypatch):
    _prepared(world, 3301)
    monkeypatch.setattr(dossier_refill, "work", None)
    questions = len(world.ai.question)
    assert _night(world, 1).end is END.FINISHED
    assert world.ai.jobs == [] and len(world.ai.question) == questions + 1
    assert _done(world) == []


def test_inputs_without_entries_are_the_old_ones(world):
    """Failures from before the setting existed go on counting."""
    _prepared(world, 3301)
    (dossier_parts.parts_folder(world.dossier(3301)) / "key_figures.json").write_text("")
    items = task_list.build(world.setting, world.book(), now=NIGHT, switch=task_list.Switch()).item
    assert [i.inputs for i in items] == [task_list._total(["teil:key_figures"])]


# --- Several areas with a shared base ----------------------------------------------------------


@pytest.mark.parametrize("own_orders", [False, True])
def test_change_in_the_shared_base_reaches_finished_dossiers(tmp_path, monkeypatch, own_orders):
    """The structure lies in the base two areas share and is changed there once: each area writes
    the part anew in its finished dossiers. An area with a `dossier.refill` of its own does not
    get the order, since its list replaces that of the base."""
    page = [*rounds.PAGE, FIXED]
    base = tmp_path / "shared.json"
    base.write_text(json.dumps({"dossier": {"page": page}}), encoding="utf-8")

    def night(area, day: int) -> None:
        # Clock and quota calculator are patched globally, so each area brings its own.
        area.fake_clock.insert(monkeypatch, rounds.clock)
        quota = rounds.quota_example
        monkeypatch.setitem(sys.modules, quota.MODULE, quota.as_module(area.ai.calculator()))
        _night(area, day)

    areas = []
    for name in ("one", "two"):
        area = rounds._world(tmp_path / name, monkeypatch)
        config = json.loads(area.location.config.read_text(encoding="utf-8"))
        config["dossier"].pop("page")
        if own_orders:
            config["dossier"]["refill"] = [{"part": "gone", "mark": "before"}]
        area.location.config.write_text(json.dumps({"base": str(base), **config}), encoding="utf-8")
        area.ai.behavior = _answer(key_figures="location: Nord", fixed="text: alt")
        area.case(3301)
        night(area, 0)
        assert area.filled(3301)
        areas.append(area)

    changed = json.loads(json.dumps(page))
    changed[-1]["snippet"][0]["fields"].append({"name": "more", "type": "text"})
    settings_change.set_values(base, {"dossier.page": changed}, "test")

    for area in areas:
        area.ai.behavior = _answer(key_figures="location: Nord", fixed="text: neu\nmore: ja")
        night(area, 1)
        assert _part(area, 3301, "fixed")["text"] == ("alt" if own_orders else "neu")
        ledger.close(area.book())


# --- Ledger ------------------------------------------------------------------------------------


def test_event_in_a_ledger_that_does_not_know_it_yet(world):
    """The table stays as it is: a ledger of an earlier version takes the new event."""
    _prepared(world, 3301)
    book = world.book()
    assert ledger.events(book, event=ORDER) == []
    ledger.close(book)
    _order(world, ("key_figures", "1"))
    _night(world, 1)
    [event] = ledger.events(world.book(), event=ORDER)
    assert (event.process, event.trigger, event.run) == (domain.Process.AI, None, None)
    assert [a.result for a in world.attempts()] == [RESULT.OK, RESULT.OK]


@pytest.mark.parametrize("fields", [{}, {"text": ""}, {"text": "x", "trigger": "round"}])
def test_event_needs_its_text_and_no_trigger(world, fields):
    with pytest.raises(ValueError):
        ledger.event_enter(world.book(), process="ai", event=ORDER, **fields)
