"""Tests for `rules.tally_rule`: attempts per unit from log lines, "failed" and "fixed".

The log lines are built by a small in-memory ledger (`Log`) with a running `id` like the one
sequence of the ledger; a test at the end counts the same cases from the real ledger.
"""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from vbkb import domain
from vbkb.rules import tally_rule
from vbkb.storage import ledger

TYPE = domain.AttemptType
RESULT = domain.Result
START = datetime(2026, 12, 8, 9, 0, 0)

LETTER = domain.AttemptFile(rel_path="Brief.txt", checksum="letter")
BROKEN = domain.AttemptFile(rel_path="Plaene/kaputt.pdf", checksum="broken")
BROKEN_COPY = domain.AttemptFile(rel_path="Kopie von kaputt.pdf", checksum="broken")
BROKEN_NEW = domain.AttemptFile(rel_path="Plaene/kaputt.pdf", checksum="kaputt-neu")
HALL = domain.AttemptCase(folder_name="1370_Halle_Nord", state="stand-1")
HALL_NEW = domain.AttemptCase(folder_name="1370_Halle_Nord", state="stand-2")
HALL_RENAME = domain.AttemptCase(folder_name="1370_Halle_Sued", state="stand-1")
DAYCARE = domain.AttemptCase(folder_name="1371_Kita_Sonnenweg", state="stand-k")
KEY_FACTS = domain.AttemptAi(step=domain.AiStep.KEY_FACTS, inputs="e1")
KEY_FACTS_NEW = domain.AttemptAi(step=domain.AiStep.KEY_FACTS, inputs="e2")
DOCUMENTS = domain.AttemptAi(step=domain.AiStep.DOCUMENTS, inputs="e1")


class Log:
    """Log lines as in the ledger: each line gets the next number of the one sequence."""

    def __init__(self) -> None:
        self.attempts: list[domain.Attempt] = []
        self.once_more_lines: list[domain.OnceMore] = []
        self.events: list[domain.SystemEvent] = []
        self._number = 0

    def _next(self) -> tuple[int, datetime]:
        self._number += 1
        return self._number, START + timedelta(minutes=self._number)

    def attempt(
        self,
        kind: str,
        unit,
        result: str | None,
        *,
        run: str = "lauf-1",
        dossier: str | None = "akte-1",
        reason: str | None = None,
    ) -> domain.Attempt:
        number, moment = self._next()
        line = domain.Attempt(
            id=number,
            type=domain.AttemptType(kind),
            dossier_id=dossier,
            run=run,
            beginning=moment,
            unit=unit,
            end=None if result is None else moment + timedelta(seconds=30),
            result=None if result is None else domain.Result(result),
            reason=reason,
        )
        self.attempts.append(line)
        return line

    def once_more(self, dossier: str = "akte-1") -> domain.OnceMore:
        number, moment = self._next()
        line = domain.OnceMore(id=number, dossier_id=dossier, time=moment, who="von Hand")
        self.once_more_lines.append(line)
        return line

    def fault(
        self,
        event: str = domain.Event.FAULT_DETECT,
        trigger: str = domain.FaultTrigger.PRECHECK,
    ) -> domain.SystemEvent:
        number, moment = self._next()
        line = domain.SystemEvent(
            id=number,
            time=moment,
            process=domain.Process.SERVICE,
            event=domain.Event(event),
            trigger=domain.FaultTrigger(trigger),
        )
        self.events.append(line)
        return line

    def tally(
        self, kind: str, unit, *, dossier: str | None = "akte-1", run: str | None = None
    ) -> tally_rule.Tally:
        return tally_rule.tally(
            kind=kind,
            dossier_id=dossier,
            unit=unit,
            attempts=self.attempts,
            once_more=self.once_more_lines,
            events=self.events,
            run=run,
        )


@pytest.fixture
def log() -> Log:
    return Log()


# --- Two unsuccessful = given up -----------------------------------------------------------


def test_without_lines_nothing_counted(log: Log) -> None:
    """A new, empty ledger gives every unit two new attempts."""
    tally = log.tally(TYPE.READ, BROKEN)
    assert tally.unsuccessful == 0
    assert not tally.abandon
    assert not tally.suspicion
    assert tally.failures == ()


def test_first_timeout_is_only_one_attempt(log: Log) -> None:
    """After the first timeout the file is not given up, but counted."""
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="poll-1")
    tally = log.tally(TYPE.READ, BROKEN)
    assert tally.unsuccessful == 1
    assert not tally.abandon
    assert tally.failures[0].type is tally_rule.FailType.TIMEOUT


def test_two_timeouts_mean_given_up(log: Log) -> None:
    """Took too long twice — the third run does not touch the file any more."""
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="poll-1", reason="Frist")
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="poll-2", reason="Frist")
    tally = log.tally(TYPE.READ, BROKEN)
    assert tally.abandon
    assert [f.type for f in tally.failures] == [tally_rule.FailType.TIMEOUT] * 2
    assert [f.reason for f in tally.failures] == ["Frist", "Frist"]


def test_error_and_timeout_count_the_same(log: Log) -> None:
    """Whether error or timeout — two unsuccessful ones are enough; a single error does
    not give up at once (unlike the base scan add-on 6.1)."""
    log.attempt(TYPE.READ, BROKEN, RESULT.ERROR, run="poll-1", reason="PDF kaputt")
    assert not log.tally(TYPE.READ, BROKEN).abandon
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="poll-2")
    tally = log.tally(TYPE.READ, BROKEN)
    assert tally.abandon
    assert tally.failures[0].type is tally_rule.FailType.ERROR
    assert tally.failures[0].reason == "PDF kaputt"


def test_ok_does_not_count(log: Log) -> None:
    log.attempt(TYPE.READ, LETTER, RESULT.OK, run="poll-1")
    log.attempt(TYPE.READ, LETTER, RESULT.OK, run="poll-2")
    assert log.tally(TYPE.READ, LETTER).unsuccessful == 0


@pytest.mark.parametrize(
    ("kind", "unit"),
    [
        (TYPE.READ, BROKEN),
        (TYPE.DEPTH, BROKEN),
        (TYPE.CASE, HALL),
        (TYPE.DEPTH_CASE, HALL),
        (TYPE.AI, KEY_FACTS),
    ],
)
def test_environment_never_counts(log: Log, kind: str, unit) -> None:
    """Environment counts in no kind, however often it comes."""
    for number in range(4):
        log.attempt(kind, unit, RESULT.ENVIRONMENT, run=f"lauf-{number}", reason="Netz weg")
    tally = log.tally(kind, unit)
    assert tally.unsuccessful == 0
    assert not tally.abandon


# --- Crashes ---------------------------------------------------------------------------------


def test_two_crashes_mean_given_up(log: Log) -> None:
    """Two attempts left open in earlier runs are two unsuccessful ones."""
    log.attempt(TYPE.READ, LETTER, RESULT.OK, run="poll-1")
    log.attempt(TYPE.READ, BROKEN, None, run="poll-1")
    log.attempt(TYPE.READ, BROKEN, None, run="poll-2")
    tally = log.tally(TYPE.READ, BROKEN, run="poll-3")
    assert tally.abandon
    assert tally.suspicion
    assert [f.type for f in tally.failures] == [tally_rule.FailType.CRASHED] * 2
    assert log.tally(TYPE.READ, LETTER, run="poll-3").unsuccessful == 0


def test_open_attempt_of_the_own_run_does_not_count(log: Log) -> None:
    """An open attempt of the own run is still running; from another run it is a crash; with a
    result it is no crash any more."""
    open_ = log.attempt(TYPE.READ, BROKEN, None, run="poll-1")
    assert log.tally(TYPE.READ, BROKEN, run="poll-1").unsuccessful == 0
    assert not log.tally(TYPE.READ, BROKEN, run="poll-1").suspicion
    assert log.tally(TYPE.READ, BROKEN, run="poll-2").unsuccessful == 1
    assert log.tally(TYPE.READ, BROKEN).unsuccessful == 1

    log.attempts[log.attempts.index(open_)] = domain.Attempt(
        id=open_.id,
        type=open_.type,
        dossier_id=open_.dossier_id,
        run=open_.run,
        beginning=open_.beginning,
        unit=open_.unit,
        end=open_.beginning + timedelta(seconds=5),
        result=domain.Result.OK,
    )
    tally = log.tally(TYPE.READ, BROKEN, run="poll-2")
    assert tally.unsuccessful == 0
    assert not tally.suspicion


def test_neighbor_of_a_crash_stays_readable(log: Log) -> None:
    """Both open files are suspect and are read one by one; only the guilty one crashes
    again and is given up, the neighbor never."""
    log.attempt(TYPE.READ, BROKEN, None, run="poll-1")
    log.attempt(TYPE.READ, LETTER, None, run="poll-1")
    assert log.tally(TYPE.READ, BROKEN, run="poll-2").suspicion
    assert log.tally(TYPE.READ, LETTER, run="poll-2").suspicion

    log.attempt(TYPE.READ, LETTER, RESULT.OK, run="poll-2")
    log.attempt(TYPE.READ, BROKEN, None, run="poll-2")
    assert log.tally(TYPE.READ, BROKEN, run="poll-3").abandon
    neighbor = log.tally(TYPE.READ, LETTER, run="poll-3")
    assert neighbor.unsuccessful == 1
    assert not neighbor.abandon


def test_crash_followed_by_fault_does_not_count(log: Log) -> None:
    """After the open attempt a fault was
    detected before the unit was tried again — aborted by the environment."""
    log.attempt(TYPE.READ, BROKEN, None, run="poll-1")
    log.fault()
    tally = log.tally(TYPE.READ, BROKEN, run="poll-2")
    assert tally.unsuccessful == 0
    assert not tally.suspicion

    log.attempt(TYPE.READ, BROKEN, None, run="poll-2")
    log.attempt(TYPE.READ, BROKEN, None, run="poll-3")
    assert log.tally(TYPE.READ, BROKEN, run="poll-4").unsuccessful == 2


def test_fault_after_the_next_attempt_does_not_excuse(log: Log) -> None:
    """The fault must lie before the next attempt of the same unit."""
    log.attempt(TYPE.READ, BROKEN, None, run="poll-1")
    log.attempt(TYPE.READ, BROKEN, RESULT.ERROR, run="poll-2")
    log.fault()
    tally = log.tally(TYPE.READ, BROKEN, run="poll-3")
    assert tally.unsuccessful == 2
    assert tally.abandon


def test_other_unit_in_between_does_not_hide_the_fault(log: Log) -> None:
    """Attempts of other units (also of another kind) between the
    crash and the fault change nothing."""
    log.attempt(TYPE.AI, KEY_FACTS, None, run="ki-1")
    log.attempt(TYPE.READ, LETTER, RESULT.OK, run="poll-1")
    log.attempt(TYPE.AI, DOCUMENTS, RESULT.ERROR, run="ki-2")
    log.fault(trigger=domain.FaultTrigger.HALTED)
    assert log.tally(TYPE.AI, KEY_FACTS, run="ki-3").unsuccessful == 0


def test_fault_excuses_only_open_attempts(log: Log) -> None:
    """The exception applies to the attempt left open; error and
    timeout are already classified when entered (environment never counts there)."""
    log.attempt(TYPE.READ, BROKEN, RESULT.ERROR, run="poll-1")
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="poll-2")
    log.fault()
    assert log.tally(TYPE.READ, BROKEN, run="poll-3").unsuccessful == 2


def test_time_of_the_failure(log: Log) -> None:
    """A finished attempt counts with its end, a crashed one with its start."""
    error = log.attempt(TYPE.READ, BROKEN, RESULT.ERROR, run="poll-1")
    open_ = log.attempt(TYPE.READ, BROKEN, None, run="poll-2")
    tally = log.tally(TYPE.READ, BROKEN, run="poll-3")
    assert [f.time for f in tally.failures] == [error.end, open_.beginning]
    assert [f.attempt_id for f in tally.failures] == [error.id, open_.id]
    assert [f.run for f in tally.failures] == ["poll-1", "poll-2"]


# --- Unit of a file: the content -------------------------------------------------------------


def test_new_content_gets_new_attempts(log: Log) -> None:
    """Saved anew (new checksum) counts from scratch."""
    log.attempt(TYPE.READ, BROKEN, None, run="poll-1")
    log.attempt(TYPE.READ, BROKEN, None, run="poll-2")
    assert log.tally(TYPE.READ, BROKEN).abandon
    tally = log.tally(TYPE.READ, BROKEN_NEW)
    assert tally.unsuccessful == 0
    assert not tally.suspicion


def test_crash_applies_to_the_content_in_every_case(log: Log) -> None:
    """The same file in two cases crashes once each — both copies are given up, also under
    another path."""
    log.attempt(TYPE.READ, BROKEN, None, run="poll-1", dossier="akte-1")
    log.attempt(TYPE.READ, BROKEN_COPY, None, run="poll-2", dossier="akte-2")
    assert log.tally(TYPE.READ, BROKEN, dossier="akte-1", run="poll-3").abandon
    assert log.tally(TYPE.READ, BROKEN_COPY, dossier="akte-2", run="poll-3").abandon


def test_two_identical_files_in_the_same_run_are_one_attempt(log: Log) -> None:
    """Counting is per run: two files with identical content in one crash are one attempt."""
    log.attempt(TYPE.READ, BROKEN, None, run="poll-1")
    log.attempt(TYPE.READ, BROKEN_COPY, None, run="poll-1")
    tally = log.tally(TYPE.READ, BROKEN, run="poll-2")
    assert tally.unsuccessful == 1
    assert not tally.abandon


def test_two_timeouts_in_the_same_run_are_one_attempt(log: Log) -> None:
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="poll-1")
    log.attempt(TYPE.READ, BROKEN_COPY, RESULT.TIMEOUT, run="poll-1")
    assert log.tally(TYPE.READ, BROKEN).unsuccessful == 1


def test_open_twin_in_the_same_run_is_no_next_attempt(log: Log) -> None:
    """The fault after a crash excuses both files of the run with identical content."""
    log.attempt(TYPE.READ, BROKEN, None, run="poll-1")
    log.attempt(TYPE.READ, BROKEN_COPY, None, run="poll-1")
    log.fault()
    assert log.tally(TYPE.READ, BROKEN, run="poll-2").unsuccessful == 0


def test_deep_scan_counts_its_own_attempts(log: Log) -> None:
    """Reading and deep scan count separately; whoever wants both asks for both kinds."""
    log.attempt(TYPE.READ, BROKEN, RESULT.ERROR, run="poll-1")
    log.attempt(TYPE.READ, BROKEN, RESULT.ERROR, run="poll-2")
    assert log.tally(TYPE.READ, BROKEN).abandon
    assert log.tally(TYPE.DEPTH, BROKEN).unsuccessful == 0

    log.attempt(TYPE.DEPTH, BROKEN, None, run="volltext-1")
    log.attempt(TYPE.DEPTH, BROKEN, None, run="volltext-2")
    assert log.tally(TYPE.DEPTH, BROKEN, run="volltext-3").abandon


# --- "Once more" -----------------------------------------------------------------------------


def test_once_more_gives_two_new_attempts(log: Log) -> None:
    """After "once more" only what comes afterwards counts; after two new failures the file is
    given up again. Nothing is deleted."""
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="poll-1")
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="poll-2")
    log.once_more()
    assert log.tally(TYPE.READ, BROKEN).unsuccessful == 0
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="anforderung-1")
    assert not log.tally(TYPE.READ, BROKEN).abandon
    log.attempt(TYPE.READ, BROKEN, RESULT.TIMEOUT, run="poll-3")
    assert log.tally(TYPE.READ, BROKEN).abandon
    assert len(log.attempts) == 4


def test_once_more_applies_only_to_the_own_dossier(log: Log) -> None:
    log.attempt(TYPE.READ, BROKEN, RESULT.ERROR, run="poll-1", dossier="akte-1")
    log.attempt(TYPE.READ, BROKEN, RESULT.ERROR, run="poll-2", dossier="akte-1")
    log.attempt(TYPE.CASE, DAYCARE, RESULT.ERROR, run="poll-1", dossier="akte-2")
    log.attempt(TYPE.CASE, DAYCARE, RESULT.ERROR, run="poll-2", dossier="akte-2")
    log.once_more("akte-2")
    assert log.tally(TYPE.READ, BROKEN, dossier="akte-1").abandon
    assert log.tally(TYPE.CASE, DAYCARE, dossier="akte-2").unsuccessful == 0
    assert log.tally(TYPE.READ, BROKEN, dossier="akte-2").unsuccessful == 0


def test_once_more_applies_to_every_path_of_the_dossier(log: Log) -> None:
    """Reading, deep scan and AI of the dossier all get two new attempts."""
    for kind, unit in ((TYPE.READ, BROKEN), (TYPE.DEPTH, BROKEN), (TYPE.AI, KEY_FACTS)):
        log.attempt(kind, unit, RESULT.ERROR, run="lauf-1")
        log.attempt(kind, unit, RESULT.ERROR, run="lauf-2")
        assert log.tally(kind, unit).abandon
    log.once_more()
    for kind, unit in ((TYPE.READ, BROKEN), (TYPE.DEPTH, BROKEN), (TYPE.AI, KEY_FACTS)):
        assert log.tally(kind, unit).unsuccessful == 0


def test_once_more_after_crashes_reads_individually_first(log: Log) -> None:
    """Even after two crashes "once more" gives two new attempts; the file stays suspect and is
    read individually; two new crashes give it up again."""
    log.attempt(TYPE.READ, BROKEN, None, run="poll-1")
    log.attempt(TYPE.READ, BROKEN, None, run="poll-2")
    log.once_more()
    tally = log.tally(TYPE.READ, BROKEN, run="anforderung-1")
    assert tally.unsuccessful == 0
    assert tally.suspicion
    log.attempt(TYPE.READ, BROKEN, None, run="anforderung-1")
    log.attempt(TYPE.READ, BROKEN, None, run="poll-3")
    assert log.tally(TYPE.READ, BROKEN, run="poll-4").abandon


# --- Case: folder name and state -------------------------------------------------------------


def test_case_given_up_after_two_errors(log: Log) -> None:
    """Failed twice at the same state — not touched any more; other cases run."""
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-1")
    assert not log.tally(TYPE.CASE, HALL).abandon
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-2")
    assert log.tally(TYPE.CASE, HALL).abandon
    assert log.tally(TYPE.CASE, DAYCARE, dossier="akte-2").unsuccessful == 0


def test_case_counts_only_errors(log: Log) -> None:
    """Open case attempts do not count (the crash is carried by the open attempt of the file),
    environment never, errors of another kind not."""
    log.attempt(TYPE.CASE, HALL, None, run="poll-1")
    log.attempt(TYPE.CASE, HALL, None, run="poll-2")
    log.attempt(TYPE.CASE, HALL, RESULT.ENVIRONMENT, run="poll-3")
    log.attempt(TYPE.DEPTH_CASE, HALL, RESULT.ERROR, run="volltext-1")
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.ERROR, run="ki-1")
    tally = log.tally(TYPE.CASE, HALL, run="poll-4")
    assert tally.unsuccessful == 0
    assert not tally.suspicion
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-4")
    assert log.tally(TYPE.CASE, HALL).unsuccessful == 1


def test_case_new_state_counts_anew(log: Log) -> None:
    """A changed folder (new state) gets two new attempts."""
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-1")
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-2")
    assert log.tally(TYPE.CASE, HALL_NEW).unsuccessful == 0
    log.attempt(TYPE.CASE, HALL_NEW, RESULT.ERROR, run="poll-3")
    log.attempt(TYPE.CASE, HALL_NEW, RESULT.ERROR, run="poll-4")
    assert log.tally(TYPE.CASE, HALL_NEW).abandon


def test_case_key_with_folder_name(log: Log) -> None:
    """The unit is dossier, folder name and state."""
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-1")
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-2")
    assert log.tally(TYPE.CASE, HALL_RENAME).unsuccessful == 0
    assert log.tally(TYPE.CASE, HALL, dossier="akte-2").unsuccessful == 0


def test_deep_scan_of_a_case_is_counted(log: Log) -> None:
    """Own line, two attempts."""
    log.attempt(TYPE.DEPTH_CASE, HALL, RESULT.ERROR, run="volltext-1")
    log.attempt(TYPE.DEPTH_CASE, HALL, RESULT.TIMEOUT, run="volltext-2")
    assert log.tally(TYPE.DEPTH_CASE, HALL).abandon
    assert log.tally(TYPE.CASE, HALL).unsuccessful == 0


# --- AI: dossier, step, inputs ---------------------------------------------------------------


def test_ai_counts_per_dossier_step_and_inputs(log: Log) -> None:
    """Another state of the inputs, another step or another dossier does not count along."""
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.ERROR, run="ki-1")
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.TIMEOUT, run="ki-2")
    assert log.tally(TYPE.AI, KEY_FACTS).abandon
    assert log.tally(TYPE.AI, KEY_FACTS_NEW).unsuccessful == 0
    assert log.tally(TYPE.AI, DOCUMENTS).unsuccessful == 0
    assert log.tally(TYPE.AI, KEY_FACTS, dossier="akte-2").unsuccessful == 0


def test_ai_step_as_text(log: Log) -> None:
    """The step may come as text, as it stands in the ledger."""
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.ERROR, run="ki-1")
    unit = domain.AttemptAi(step="key_facts", inputs="e1")
    assert log.tally(TYPE.AI, unit).unsuccessful == 1


def test_ai_open_from_another_run_counts(log: Log) -> None:
    log.attempt(TYPE.AI, KEY_FACTS, None, run="ki-1")
    assert log.tally(TYPE.AI, KEY_FACTS, run="ki-2").unsuccessful == 1
    assert log.tally(TYPE.AI, KEY_FACTS, run="ki-1").unsuccessful == 0


def test_ai_twice_too_long_then_rest_until_once_more(log: Log) -> None:
    """After two attempts rest; a request gives two new attempts."""
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.TIMEOUT, run="ki-1")
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.TIMEOUT, run="ki-2")
    assert log.tally(TYPE.AI, KEY_FACTS).abandon
    log.once_more()
    assert log.tally(TYPE.AI, KEY_FACTS).unsuccessful == 0
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.TIMEOUT, run="ki-3")
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.TIMEOUT, run="ki-4")
    assert log.tally(TYPE.AI, KEY_FACTS).abandon


# --- Add-on types: unit = all fields, dossier by `with_dossier` ------------------------------

WITHOUT_DOSSIER = domain.AddonType(
    name="example", addon="example_addon", fields=("source", "state")
)
WITH_DOSSIER = domain.AddonType(
    name="with_dossier", addon="example_addon", fields=("source", "state"), with_dossier=True
)
ADDON_FREE_FOLDER = domain.AttemptAddon(values=(("source", "q1"), ("state", "s1")))
ADDON_ROTATED = domain.AttemptAddon(values=(("state", "s1"), ("source", "q1")))
ADDON_OTHER_STATE = domain.AttemptAddon(values=(("source", "q1"), ("state", "s2")))


def _addon_attempt(
    log: Log, kind: domain.AddonType, unit, result, *, run: str, dossier: str | None = None
) -> None:
    number, moment = log._next()
    log.attempts.append(
        domain.Attempt(
            id=number,
            type=kind.name,
            dossier_id=dossier,
            run=run,
            beginning=moment,
            unit=unit,
            end=None if result is None else moment + timedelta(seconds=30),
            result=None if result is None else domain.Result(result),
        )
    )


def _addon_tally(
    log: Log, kind: domain.AddonType, unit, *, dossier: str | None = None, run=None
) -> tally_rule.Tally:
    return tally_rule.tally(
        kind=kind,
        dossier_id=dossier,
        unit=unit,
        attempts=log.attempts,
        once_more=log.once_more_lines,
        events=log.events,
        run=run,
    )


def test_addon_type_unit_is_all_fields(log: Log) -> None:
    """Two failures on the same values give up; another value is a new unit, the order of the values
    does not matter."""
    _addon_attempt(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, RESULT.ERROR, run="l1")
    _addon_attempt(log, WITHOUT_DOSSIER, ADDON_ROTATED, RESULT.TIMEOUT, run="l2")
    assert _addon_tally(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER).abandon
    assert _addon_tally(log, WITHOUT_DOSSIER, ADDON_ROTATED).abandon
    assert _addon_tally(log, WITHOUT_DOSSIER, ADDON_OTHER_STATE).unsuccessful == 0


def test_addon_type_counts_errors_time_and_open_across_runs(log: Log) -> None:
    _addon_attempt(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, RESULT.ERROR, run="l1")
    _addon_attempt(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, None, run="l2")
    assert _addon_tally(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, run="l2").unsuccessful == 1
    tally = _addon_tally(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, run="l3")
    assert tally.unsuccessful == 2
    assert tally.abandon
    _addon_attempt(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, RESULT.TIMEOUT, run="l3")
    assert _addon_tally(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, run="l4").unsuccessful == 3


def test_addon_type_environment_never_counts(log: Log) -> None:
    for number in range(4):
        _addon_attempt(
            log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, RESULT.ENVIRONMENT, run=f"l{number}"
        )
    assert _addon_tally(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER).unsuccessful == 0


def test_addon_type_open_attempt_of_another_run_is_a_crash(log: Log) -> None:
    _addon_attempt(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, None, run="l1")
    assert _addon_tally(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, run="l1").unsuccessful == 0
    tally = _addon_tally(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, run="l2")
    assert tally.unsuccessful == 1
    assert tally.suspicion


def test_addon_type_with_dossier_counts_per_dossier_and_after_once_more(log: Log) -> None:
    _addon_attempt(log, WITH_DOSSIER, ADDON_FREE_FOLDER, RESULT.ERROR, run="l1", dossier="akte-1")
    _addon_attempt(log, WITH_DOSSIER, ADDON_FREE_FOLDER, RESULT.ERROR, run="l2", dossier="akte-1")
    assert _addon_tally(log, WITH_DOSSIER, ADDON_FREE_FOLDER, dossier="akte-1").abandon
    assert _addon_tally(log, WITH_DOSSIER, ADDON_FREE_FOLDER, dossier="akte-2").unsuccessful == 0
    log.once_more("akte-1")
    assert _addon_tally(log, WITH_DOSSIER, ADDON_FREE_FOLDER, dossier="akte-1").unsuccessful == 0


def test_addon_type_does_not_mix_with_other_kinds(log: Log) -> None:
    """The same values on another add-on type are another unit."""
    other = domain.AddonType(name="other", addon="p", fields=("source", "state"))
    _addon_attempt(log, other, ADDON_FREE_FOLDER, RESULT.ERROR, run="l1")
    _addon_attempt(log, other, ADDON_FREE_FOLDER, RESULT.ERROR, run="l2")
    log.attempt(TYPE.READ, BROKEN, RESULT.ERROR)
    assert _addon_tally(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER).unsuccessful == 0


def test_addon_type_dossier_by_with_dossier(log: Log) -> None:
    with pytest.raises(ValueError, match="dossier ID"):
        _addon_tally(log, WITH_DOSSIER, ADDON_FREE_FOLDER)
    with pytest.raises(ValueError, match="has no dossier"):
        _addon_tally(log, WITHOUT_DOSSIER, ADDON_FREE_FOLDER, dossier="akte-1")


def test_addon_type_unit_must_fit(log: Log) -> None:
    with pytest.raises(ValueError, match="does not match"):
        _addon_tally(log, WITHOUT_DOSSIER, BROKEN)
    with pytest.raises(ValueError, match="does not match"):
        log.tally(TYPE.READ, ADDON_FREE_FOLDER)
    with pytest.raises(ValueError, match="example"):
        _addon_tally(log, WITHOUT_DOSSIER, domain.AttemptAddon(values=(("source", "q1"),)))


# --- Checking inputs -------------------------------------------------------------------------


def test_unit_must_fit_the_kind(log: Log) -> None:
    with pytest.raises(ValueError):
        log.tally(TYPE.READ, HALL)
    with pytest.raises(ValueError):
        log.tally(TYPE.AI, BROKEN)
    with pytest.raises(ValueError):
        log.tally("unknown", BROKEN)


@pytest.mark.parametrize("kind", [TYPE.READ, TYPE.DEPTH, TYPE.CASE, TYPE.AI])
def test_core_kinds_need_a_dossier(log: Log, kind) -> None:
    unit = {TYPE.READ: BROKEN, TYPE.DEPTH: BROKEN, TYPE.CASE: HALL, TYPE.AI: KEY_FACTS}
    with pytest.raises(ValueError, match="dossier ID"):
        log.tally(kind, unit[kind], dossier=None)


# --- Failed and fixed ------------------------------------------------------------------------


def _failures(log: Log, kind: str = TYPE.CASE) -> list[tally_rule.Failed]:
    return tally_rule.failures(kind=kind, attempts=log.attempts, once_more=log.once_more_lines)


def _fix(log: Log, since: datetime = START) -> list[tally_rule.Fix]:
    return tally_rule.fix(
        kind=TYPE.CASE, attempts=log.attempts, once_more=log.once_more_lines, since=since
    )


def test_failed_only_after_two_errors(log: Log) -> None:
    """Not after the first error; "since" is the end of the second
    error, with the last reason and the folder name; the youngest first."""
    assert _failures(log) == []
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-1", reason="one")
    log.attempt(TYPE.CASE, DAYCARE, RESULT.ERROR, run="poll-1", dossier="akte-2", reason="a")
    assert _failures(log) == []
    hall = log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-2", reason="two")
    daycare = log.attempt(TYPE.CASE, DAYCARE, RESULT.ERROR, run="poll-2", dossier="akte-2")
    log.attempt(
        TYPE.CASE,
        domain.AttemptCase(folder_name="1372_Bad", state="s"),
        RESULT.ERROR,
        run="poll-2",
        dossier="akte-3",
    )
    assert _failures(log) == [
        tally_rule.Failed(
            dossier_id="akte-2", folder_name="1371_Kita_Sonnenweg", since=daycare.end, reason=None
        ),
        tally_rule.Failed(
            dossier_id="akte-1", folder_name="1370_Halle_Nord", since=hall.end, reason="two"
        ),
    ]


def test_failed_not_through_environment_or_crash(log: Log) -> None:
    log.attempt(TYPE.CASE, HALL, RESULT.ENVIRONMENT, run="poll-1")
    log.attempt(TYPE.CASE, HALL, None, run="poll-2")
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-3")
    assert _failures(log) == []


def test_failed_disappears_after_ok_and_is_fixed(log: Log) -> None:
    """Read with a new state, the case drops out of "failed" and is fixed with
    start, end and reason; fixed before the requested point in time it does not appear."""
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-1", reason="one")
    second = log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-2", reason="two")
    log.attempt(TYPE.CASE, HALL_NEW, RESULT.ERROR, run="poll-3", reason="three")
    assert _failures(log)[0].since == second.end
    assert _failures(log)[0].reason == "three"
    was_read = log.attempt(TYPE.CASE, HALL_NEW, RESULT.OK, run="poll-4")
    assert _failures(log) == []
    assert _fix(log) == [
        tally_rule.Fix(
            dossier_id="akte-1",
            folder_name="1370_Halle_Nord",
            begin=second.end,
            end=was_read.end,
            reason="three",
        )
    ]
    assert _fix(log, since=was_read.end) != []
    assert _fix(log, since=was_read.end + timedelta(seconds=1)) == []


def test_once_more_by_hand_then_ok_is_fixed(log: Log) -> None:
    """Until the `ok` the case stays failed; never-failed ones do not appear as
    fixed; the youngest end first."""
    log.attempt(TYPE.CASE, DAYCARE, RESULT.ERROR, run="poll-1", dossier="akte-2")
    log.attempt(TYPE.CASE, DAYCARE, RESULT.ERROR, run="poll-2", dossier="akte-2")
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-1")
    log.attempt(TYPE.CASE, HALL, RESULT.ERROR, run="poll-2")
    bad = domain.AttemptCase(folder_name="1372_Bad", state="s")
    log.attempt(TYPE.CASE, bad, RESULT.OK, dossier="akte-3")
    log.once_more("akte-2")
    log.once_more()
    assert [g.dossier_id for g in _failures(log)] == ["akte-1", "akte-2"]
    log.attempt(TYPE.CASE, DAYCARE, RESULT.OK, run="hand-1", dossier="akte-2")
    log.attempt(TYPE.CASE, HALL, RESULT.OK, run="hand-2")
    assert _failures(log) == []
    assert [b.dossier_id for b in _fix(log)] == ["akte-1", "akte-2"]


def test_failed_only_for_cases(log: Log) -> None:
    log.attempt(TYPE.DEPTH_CASE, HALL, RESULT.ERROR, run="volltext-1")
    log.attempt(TYPE.DEPTH_CASE, HALL, RESULT.ERROR, run="volltext-2")
    assert _failures(log) == []
    assert [g.dossier_id for g in _failures(log, TYPE.DEPTH_CASE)] == ["akte-1"]
    with pytest.raises(ValueError):
        _failures(log, TYPE.READ)


# --- Environment repeated after the answer to "Hallo" ----------------------------------------


def _retry(log: Log, unit=KEY_FACTS) -> bool:
    return tally_rule.environment_retry(
        kind=TYPE.AI,
        dossier_id="akte-1",
        unit=unit,
        attempts=log.attempts,
        once_more=log.once_more_lines,
        events=log.events,
    )


def test_environment_repeated_after_over(log: Log) -> None:
    """If the item ended on the environment and the fault is over afterwards, a repeat
    is due on the dossier."""
    assert not _retry(log)
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.ENVIRONMENT, run="ki-1")
    assert not _retry(log)
    log.fault(trigger=domain.FaultTrigger.HALTED)
    assert not _retry(log)
    log.fault(domain.Event.FAULT_PAST, domain.FaultTrigger.HALTED)
    assert _retry(log)
    assert not _retry(log, KEY_FACTS_NEW)
    assert not _retry(log, DOCUMENTS)


def test_environment_not_repeated_on_new_fault_or_after_once_more(log: Log) -> None:
    log.attempt(TYPE.AI, KEY_FACTS, RESULT.ENVIRONMENT, run="ki-1")
    log.fault(trigger=domain.FaultTrigger.HALTED)
    log.fault(domain.Event.FAULT_PAST, domain.FaultTrigger.HALTED)
    log.fault(trigger=domain.FaultTrigger.LOGOUT)
    assert not _retry(log)
    log.fault(domain.Event.FAULT_PAST, domain.FaultTrigger.LOGOUT)
    assert _retry(log)
    log.once_more()
    assert not _retry(log)


# --- Together with the ledger ----------------------------------------------------------------


def test_counts_from_the_real_ledger(tmp_path: Path) -> None:
    """The lines of the ledger go unchanged into the tally rule."""
    book = ledger.open_ledger(tmp_path)
    try:
        for run in ("poll-1", "poll-2"):
            attempt = ledger.attempt_begin(
                book, kind="read", dossier_id="akte-1", run=run, unit=BROKEN
            )
            ledger.attempt_finish(book, attempt.id, "error", "broken")
        ledger.attempt_begin(book, kind="ai", dossier_id="akte-1", run="ki-1", unit=KEY_FACTS)
        ledger.event_enter(book, process="service", event="fault_detect", trigger="precheck")

        def tally(kind: str, unit) -> tally_rule.Tally:
            return tally_rule.tally(
                kind=kind,
                dossier_id="akte-1",
                unit=unit,
                attempts=ledger.attempts(book),
                once_more=ledger.once_more_lines(book),
                events=ledger.events(book),
                run="poll-3",
            )

        assert tally("read", BROKEN).abandon
        assert tally("ai", KEY_FACTS).unsuccessful == 0
        ledger.once_more_enter(book, dossier_id="akte-1", who="von Hand")
        assert tally("read", BROKEN).unsuccessful == 0
    finally:
        ledger.close(book)
