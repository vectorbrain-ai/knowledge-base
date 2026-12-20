"""Tests for `addons.ai_claude.output`: read the output of `claude`.

Cases: result line, windows, interleaved and broken lines, odd values, "has worked".
"""

from datetime import datetime

import pytest

from tests import ai_claude_tests as tests
from vbkb.addons.ai_claude import output

RESET_5H = datetime(2026, 12, 10, 15, 0)
RESET_WEEK = datetime(2026, 12, 14, 0, 0)


def test_recording_gives_same_result_as_the_result_line_alone():
    """The whole recording yields the same result as the bare result line, plus the windows."""
    whole = output.read(tests.answer('{"a": 1}', reset_5h=RESET_5H, reset_week=RESET_WEEK))
    alone = output.read(tests.result('{"a": 1}'))
    assert whole.result == alone.result
    assert whole.result == output.Result(
        text='{"a": 1}',
        error=False,
        status=None,
        rounds=1,
        cost=0.0123,
        usage={"input_tokens": 1200, "output_tokens": 340},
    )
    assert set(whole.window) == {"5h", "week"} and alone.window == {}


def test_recording_yields_both_windows():
    was_read = output.read(tests.answer(reset_5h=RESET_5H, reset_week=RESET_WEEK))
    assert was_read.window == {
        "5h": output.Window(state=42.0, reset=RESET_5H, reject=False),
        "week": output.Window(state=70.0, reset=RESET_WEEK, reject=False),
    }


def test_error_401_with_status_and_plain_text():
    text = 'Failed to authenticate. API Error: 401 {"type":"error"}'
    was_read = output.read(tests.init() + tests.result(text, error=True, status=401))
    assert was_read.result.error and was_read.result.status == 401
    assert "authenticate" in was_read.result.text


@pytest.mark.parametrize("text", ["", "kein JSON", '{"type": "result", "is_err', "\x00\xff"])
def test_without_result_line_no_result(text):
    """Broken or empty output gives "no answer" instead of a crash."""
    assert output.read(text).result is None


def test_interleaved_event_in_the_middle_of_a_line():
    """Older versions push the limit event into the middle of another line."""
    front = tests.assistant("hallo welt")
    middle = len(front) // 2
    event = tests.window(reset_5h=RESET_5H)
    text = tests.init() + front[:middle] + event + front[middle:] + tests.result("ok")
    was_read = output.read(text)
    assert was_read.window["5h"].state == 42.0
    assert was_read.result.text == "ok"


def test_interleaved_event_without_line_break():
    front = tests.assistant("hallo welt").rstrip("\n")
    event = tests.window(reset_5h=RESET_5H).rstrip("\n")
    text = tests.init() + front[:20] + event + front[20:] + tests.result("ok").rstrip("\n")
    was_read = output.read(text)
    assert was_read.window["week"].state == 70.0
    assert was_read.result.text == "ok"


def test_botched_line_is_skipped():
    text = (
        tests.init()
        + '{"type": "assistant", "message": kaputt\n'
        + "eine fremde Zeile\n"
        + '["type", "result"]\n'
        + tests.window(reset_5h=RESET_5H)
        + tests.result("ok")
    )
    was_read = output.read(text)
    assert was_read.result.text == "ok" and was_read.window["5h"].state == 42.0


def test_rejection_with_reset_of_the_rejected_window():
    """The rejected window stands with reset at 100 %; the other one is not rejected."""
    text = tests.window(state_5h=None, reset_5h=RESET_5H, reset_week=RESET_WEEK, reject="five_hour")
    was_read = output.read(text)
    assert was_read.window["5h"] == output.Window(state=100.0, reset=RESET_5H, reject=True)
    assert was_read.window["week"].reject is False


def test_older_form_without_window_list():
    """Without a list of windows: a rejected window without a level, but with a reset."""
    text = tests.line(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": "rejected",
                "resetsAt": tests.seconds(RESET_5H),
                "rateLimitType": "five_hour",
            },
        }
    )
    assert output.read(text).window == {
        "5h": output.Window(state=None, reset=RESET_5H, reject=True)
    }


def test_allowed_without_fill_level():
    """If the fill level is missing at "allowed", the level stays empty and the window free."""
    text = tests.window(state_5h=None, reset_5h=RESET_5H, state_week=None)
    was_read = output.read(text)
    assert was_read.window["5h"] == output.Window(state=None, reset=RESET_5H, reject=False)


def test_several_events_the_last_one_counts():
    """Per window the last event counts; one that is not named keeps its level."""
    only_5h = tests.line(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": "allowed",
                "rateLimitType": "five_hour",
                "unifiedWindows": {"five_hour": {"utilization": 0.5, "status": "allowed"}},
            },
        }
    )
    text = tests.window(state_5h=0.1, state_week=0.3) + only_5h
    was_read = output.read(text)
    assert was_read.window["5h"].state == 50.0
    assert was_read.window["week"].state == 30.0


@pytest.mark.parametrize(
    "info",
    [
        {"unifiedWindows": {"five_hour": {"utilization": "viel", "status": "allowed"}}},
        {"unifiedWindows": {"five_hour": {"utilization": True, "resetsAt": "tomorrow"}}},
        {"unifiedWindows": {"five_hour": {"utilization": 0.5, "resetsAt": 10**30}}},
        {"unifiedWindows": {"five_hour": "full"}},
        {"unifiedWindows": [1, 2], "rateLimitType": 5},
        {"rateLimitType": "five_hour", "utilization": float("nan"), "resetsAt": -(10**20)},
        "kein Objekt",
        None,
    ],
)
def test_odd_values_do_not_raise(info):
    """Nonsensical values never raise; they yield "no level"."""
    was_read = output.read(tests.line({"type": "rate_limit_event", "rate_limit_info": info}))
    for window in was_read.window.values():
        assert window.state is None or window.state == 50.0
        assert window.reset is None


def test_foreign_windows_are_passed_over():
    text = tests.line(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "unifiedWindows": {"seven_day_opus": {"utilization": 0.9, "status": "rejected"}}
            },
        }
    )
    assert output.read(text).window == {}


def test_has_worked_on_the_recording():
    """The start line alone does not mean worked, with the first answer line it does."""
    assert output.has_work("") is False
    assert output.has_work(tests.init()) is False
    assert output.has_work(tests.init() + tests.window()) is False
    assert output.has_work(tests.init() + tests.assistant("ich lese")) is True
    assert output.has_work(tests.result("ok")) is True


def test_events_in_order():
    text = tests.answer()
    types = [event["type"] for event in output.events(text)]
    assert types == ["system", "assistant", "rate_limit_event", "result"]


def test_result_line_with_type_not_first():
    """Claude Code 2.1.337 writes the result line with a different order of keys: `"type"` is not
    first. It still counts as the result."""
    line = (
        '{"duration_api_ms":1532,"stop_reason":"end_turn","total_cost_usd":0.012672,'
        '"usage":{"input_tokens":2643,"output_tokens":40},"is_error":false,"num_turns":1,'
        '"subtype":"success","api_error_status":null,"result":"Hallo!","type":"result",'
        '"duration_ms":1600}\n'
    )
    text = tests.init() + tests.assistant("Hallo!") + tests.window(reset_5h=RESET_5H) + line
    was_read = output.read(text)
    assert was_read.result == output.Result(
        text="Hallo!",
        error=False,
        status=None,
        rounds=1,
        cost=0.012672,
        usage={"input_tokens": 2643, "output_tokens": 40},
    )
    types = [event["type"] for event in output.events(text)]
    assert types == ["system", "assistant", "rate_limit_event", "result"]
