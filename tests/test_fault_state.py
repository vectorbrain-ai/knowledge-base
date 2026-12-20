"""Tests for `rules.fault_state`: open and ended faults from lines of the system log.

`Log` builds the lines with a running `id` like the one sequence of the ledger; a test at the end
reads the same lines from the real ledger.
"""

from datetime import datetime, timedelta
from pathlib import Path

from vbkb import domain
from vbkb.rules import fault_state
from vbkb.storage import ledger

TRIGGER = domain.FaultTrigger
EVENT = domain.Event
START = datetime(2026, 12, 8, 9, 0, 0)


class Log:
    def __init__(self) -> None:
        self.lines: list[domain.SystemEvent] = []

    def _line(self, event, trigger=None, text=None, run=None, run_type=None) -> None:
        number = len(self.lines) + 1
        self.lines.append(
            domain.SystemEvent(
                id=number,
                time=START + timedelta(hours=number),
                process=domain.Process.SERVICE,
                event=event,
                trigger=trigger,
                run=run,
                run_type=run_type,
                text=text,
            )
        )

    def detect(self, trigger, text="Fehler"):
        self._line(EVENT.FAULT_DETECT, trigger, text)

    def change(self, trigger, text):
        self._line(EVENT.FAULT_CHANGE, trigger, text)

    def past(self, trigger):
        self._line(EVENT.FAULT_PAST, trigger)

    def run(self):
        self._line(EVENT.RUN_BEGIN, run="poll-1", run_type="poll")

    def time(self, number: int) -> datetime:
        return self.lines[number - 1].time


def test_without_lines_nothing_is_open():
    assert fault_state.open_ones([]) == {}
    assert fault_state.open_fault([], TRIGGER.CONNECTOR) is None


def test_open_from_detected_with_start_and_text():
    log = Log()
    log.run()
    log.detect(TRIGGER.PRECHECK, "kommt nicht an das Laufwerk heran")
    fault = fault_state.open_fault(log.lines, TRIGGER.PRECHECK)
    assert fault == domain.Fault(
        trigger=TRIGGER.PRECHECK, since=log.time(2), text="kommt nicht an das Laufwerk heran"
    )
    assert fault_state.open_fault(log.lines, TRIGGER.LOGOUT) is None


def test_over_closes_and_renewed_detection_starts_anew():
    log = Log()
    log.detect(TRIGGER.QUOTA, "first")
    log.past(TRIGGER.QUOTA)
    assert fault_state.open_ones(log.lines) == {}
    log.detect(TRIGGER.QUOTA, "secondary")
    fault = fault_state.open_fault(log.lines, TRIGGER.QUOTA)
    assert fault is not None
    assert fault.since == log.time(3)
    assert fault.text == "secondary"


def test_repeated_detection_keeps_the_start():
    log = Log()
    log.detect(TRIGGER.PRECHECK, "ein Laufwerk")
    log.detect(TRIGGER.PRECHECK, "zwei Laufwerke")
    fault = fault_state.open_fault(log.lines, TRIGGER.PRECHECK)
    assert fault is not None
    assert fault.since == log.time(1)
    assert fault.text == "zwei Laufwerke"


def test_changed_text_is_the_same_fault():
    log = Log()
    log.detect(TRIGGER.PRECHECK, "ein Laufwerk")
    log.change(TRIGGER.PRECHECK, "zwei Laufwerke")
    fault = fault_state.open_fault(log.lines, TRIGGER.PRECHECK)
    assert fault == domain.Fault(trigger=TRIGGER.PRECHECK, since=log.time(1), text="zwei Laufwerke")


def test_triggers_are_independent_and_ordered_by_start():
    log = Log()
    log.detect(TRIGGER.CONNECTOR, "läuft am 05.12.2026 ab")
    log.detect(TRIGGER.ROUND, "ValueError: x")
    log.past(TRIGGER.CONNECTOR)
    open_ones = fault_state.open_ones(log.lines)
    assert list(open_ones) == [TRIGGER.ROUND]
    assert open_ones[TRIGGER.ROUND].text == "ValueError: x"


def test_new_expiry_date_is_a_new_fault():
    log = Log()
    log.detect(TRIGGER.CONNECTOR, "läuft am 05.12.2025 ab")
    log.past(TRIGGER.CONNECTOR)
    log.detect(TRIGGER.CONNECTOR, "läuft am 05.12.2026 ab")
    fault = fault_state.open_fault(log.lines, TRIGGER.CONNECTOR)
    assert fault is not None
    assert fault.since == log.time(3)
    assert "05.12.2026" in fault.text


def test_connector_fault_stays_the_same_and_is_over_after_renewal():
    log = Log()
    log.detect(TRIGGER.CONNECTOR, "läuft am 05.12.2026 ab")
    log.run()
    assert fault_state.open_fault(log.lines, TRIGGER.CONNECTOR).since == log.time(1)
    log.past(TRIGGER.CONNECTOR)
    assert fault_state.open_fault(log.lines, TRIGGER.CONNECTOR) is None
    (finish,) = fault_state.finish(log.lines, START)
    assert (finish.begin, finish.end) == (log.time(1), log.time(3))


def test_ai_triggers_and_hello():
    assert fault_state.AI_TRIGGERS == frozenset({TRIGGER.LOGOUT, TRIGGER.HALTED, TRIGGER.AI_FROM})
    assert fault_state.HELLO_TRIGGERS == frozenset({TRIGGER.LOGOUT, TRIGGER.HALTED})


def test_ai_shut_down_only_with_open_ai_fault():
    log = Log()
    assert fault_state.ai_shut_down(log.lines) is False
    log.detect(TRIGGER.QUOTA)
    log.detect(TRIGGER.PRECHECK)
    assert fault_state.ai_shut_down(log.lines) is False
    log.detect(TRIGGER.AI_FROM)
    assert fault_state.ai_shut_down(log.lines) is True
    log.past(TRIGGER.AI_FROM)
    assert fault_state.ai_shut_down(log.lines) is False


def test_hello_only_when_signed_off_and_stopped():
    log = Log()
    log.detect(TRIGGER.AI_FROM)
    assert fault_state.hello_allowed(log.lines) is False
    log.detect(TRIGGER.HALTED)
    assert fault_state.hello_allowed(log.lines) is False  # `AI_FROM` stays, only by hand
    log.past(TRIGGER.AI_FROM)
    assert fault_state.hello_allowed(log.lines) is True
    log.past(TRIGGER.HALTED)
    assert fault_state.hello_allowed(log.lines) is False  # nothing shut down: no "hello"


def test_round_has_a_fixed_word_in_the_system_log():
    assert TRIGGER.ROUND.value == "round"
    log = Log()
    log.detect(TRIGGER.ROUND, "ValueError: x")
    assert fault_state.open_fault(log.lines, TRIGGER.ROUND) is not None
    assert fault_state.ai_shut_down(log.lines) is False


def test_ended_since_a_point_in_time():
    log = Log()
    log.detect(TRIGGER.LOGOUT, "old")  # 1
    log.past(TRIGGER.LOGOUT)  # 2: before the point in time
    log.detect(TRIGGER.QUOTA, "Quota")  # 3
    log.detect(TRIGGER.QUOTA, "Quota again")  # 4
    log.detect(TRIGGER.HALTED, "Limit")  # 5
    log.past(TRIGGER.QUOTA)  # 6
    log.past(TRIGGER.HALTED)  # 7
    log.detect(TRIGGER.CONNECTOR, "open")  # 8: not ended
    finish = fault_state.finish(log.lines, log.time(3))
    assert [(b.trigger, b.begin, b.end) for b in finish] == [
        (TRIGGER.HALTED, log.time(5), log.time(7)),  # most recent ending first
        (TRIGGER.QUOTA, log.time(3), log.time(6)),  # start stays the first detection
    ]
    assert finish[1].text == "Quota again"
    assert fault_state.finish(log.lines, log.time(7))[0].trigger is TRIGGER.HALTED


def test_lines_in_any_order_count_by_the_sequence():
    log = Log()
    log.detect(TRIGGER.QUOTA)
    log.past(TRIGGER.QUOTA)
    assert fault_state.open_ones(list(reversed(log.lines))) == {}


def test_from_the_real_ledger(tmp_path: Path):
    book = ledger.open_ledger(tmp_path)
    process = domain.Process.SERVICE
    ledger.event_enter(
        book,
        process=process,
        event=EVENT.FAULT_DETECT,
        trigger=TRIGGER.LOGOUT,
        text="x",
    )
    ledger.event_enter(book, process=process, event=EVENT.RUN_BEGIN, run="poll-1")
    lines = ledger.events(book)
    assert fault_state.open_fault(lines, TRIGGER.LOGOUT) is not None
    assert fault_state.ai_shut_down(lines) is True
    ledger.event_enter(book, process=process, event=EVENT.FAULT_PAST, trigger=TRIGGER.LOGOUT)
    assert fault_state.open_ones(ledger.events(book)) == {}
