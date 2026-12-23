"""Tests for `addons.ai_opencode.output`: read the output of `opencode run --format json`.

Against the shortened recordings of the trial runs (`ai_opencode_tests`): answer text of the
last finished step, cost as the sum of the steps, the deciding `retry` and `error` events and
what the observer stops on.
"""

import pytest

from tests import ai_opencode_tests as rec
from vbkb.addons.ai_opencode import output


def test_answer_is_the_text_of_the_last_finished_step():
    read = output.read(rec.ANSWER)
    assert read.text == rec.ANSWER_TEXT
    assert read.work and read.retry is None and read.error is None


def test_cost_is_the_sum_of_all_steps():
    assert output.read(rec.ANSWER).cost == pytest.approx(rec.ANSWER_COST)
    assert output.read(rec.SHORT).cost == 0


def test_cost_unknown_without_finished_step():
    assert output.read(rec.NO_ROUTE).cost is None
    assert output.read(rec.step_start() + rec.step_finish("stop", None)).cost is None


def test_one_step_answer():
    assert output.read(rec.SHORT).text == "LEMON-4711"


def test_several_text_parts_of_the_last_step_are_joined():
    stdout = rec.step_start() + rec.text("one ") + rec.text("two") + rec.step_finish("stop")
    assert output.read(stdout).text == "one two"


def test_step_without_stop_is_no_answer():
    stdout = rec.step_start() + rec.text("half") + rec.step_finish("tool-calls")
    read = output.read(stdout)
    assert read.text is None and read.work


STEP = rec.step_start() + rec.text("half")


@pytest.mark.parametrize(
    ("stdout", "cut_off"),
    [
        (STEP + rec.step_finish("length"), "length"),
        (rec.SHORT + STEP + rec.step_finish("length"), "length"),
        # a word nobody knows yet is an end too
        (STEP + rec.step_finish("something-new"), "something-new"),
        # broken off: between two steps, or within a step
        (STEP + rec.step_finish("tool-calls"), None),
        (STEP, None),
        (STEP + rec.step_finish("length") + rec.step_start(), None),
        # without a word it is not known how the step ended
        (STEP + rec.step_finish("length").replace('"length"', "null"), None),
        (STEP + rec.step_finish(""), None),
        ("", None),
    ],
)
def test_cut_off_is_the_last_step_that_ended_otherwise(stdout, cut_off):
    read = output.read(stdout)
    assert read.cut_off == cut_off and read.text is None


def test_answer_after_a_step_cut_off_without_text_counts():
    read = output.read(rec.step_start() + rec.step_finish("length") + rec.SHORT)
    assert read.text == "LEMON-4711" and read.cut_off is None


def test_rest_after_a_cut_off_text_is_no_answer():
    # opencode lets the AI go on after a length limit; the last step holds only the rest
    first = rec.step_start() + rec.text("=== header\ncond") + rec.step_finish("length")
    rest = rec.step_start() + rec.text("=== end") + rec.step_finish("stop")
    read = output.read(first + rest)
    assert read.text is None and read.cut_off == "length"


@pytest.mark.parametrize("word", ["error", "unknown"])
def test_fault_of_the_provider_is_not_a_cut_off_answer(word):
    read = output.read(rec.step_start() + rec.text("half") + rec.step_finish(word))
    assert read.text is None and read.cut_off is None


def test_answer_before_a_step_that_broke_off_does_not_count():
    read = output.read(rec.SHORT + rec.step_start() + rec.text("half"))
    assert read.text is None and read.cut_off is None


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\x85"])
def test_unicode_line_separator_in_the_text_keeps_the_event_whole(separator):
    # JSON leaves these characters raw in a string; only "\n" ends an event line.
    answer = f"first{separator}second"
    stdout = rec.step_start() + rec.text(answer) + rec.step_finish("stop")
    assert output.read(stdout).text == answer


def test_refused_tool_does_not_end_the_answer():
    assert output.read(rec.REFUSED_TOOL).text == "Step 1: refused"


def test_broken_and_foreign_lines_are_skipped():
    stdout = "not json\n" + '{"no_type": 1}\n' + "[1, 2]\n" + rec.SHORT + '{"type": "text"'
    assert output.read(stdout).text == "LEMON-4711"


def test_empty_output():
    read = output.read("")
    assert not read.events and not read.work and read.text is None and read.cost is None


def test_start_step_alone_is_no_work():
    assert not output.read(rec.step_start()).work
    assert not output.read(rec.FREE_LIMIT).work


def test_first_deciding_retry_and_first_error():
    read = output.read(rec.UNREACHABLE)
    assert read.retry == rec.TRANSPORT_ERROR
    assert read.error == rec.TRANSPORT_ERROR
    assert output.read(rec.RATE_LIMIT + rec.RATE_LIMIT_END).retry == rec.RATE_LIMIT_ERROR


@pytest.mark.parametrize(
    ("error", "decision"),
    [
        (rec.RATE_LIMIT_ERROR, output.QUOTA),
        ({"type": "provider.other", "message": "Payment required", "status": 402}, output.QUOTA),
        (rec.TRANSPORT_ERROR, output.ENVIRONMENT),
        ({"type": "provider.overloaded", "message": "busy", "status": 529}, None),
        ({"message": "no type"}, None),
        ("not a dict", None),
    ],
)
def test_retry_decision(error, decision):
    assert output.retry_decision(error) == decision


@pytest.mark.parametrize(
    ("stdout", "decision"),
    [
        (rec.retry(rec.RATE_LIMIT_ERROR), output.QUOTA),
        (rec.retry(rec.TRANSPORT_ERROR), output.ENVIRONMENT),
        (rec.retry({"type": "provider.overloaded", "status": 529}), None),
        (rec.error(rec.FREE_LIMIT_ERROR), None),
        (rec.step_start(), None),
        (rec.text("rate-limit 429 provider.transport"), None),
        ("garbage", None),
        ("", None),
    ],
)
def test_observer_stops_only_on_a_deciding_retry(stdout, decision):
    assert output.observe(stdout.rstrip("\n")) == decision


def test_notice_with_status():
    assert output.notice(rec.FREE_LIMIT_ERROR).startswith("429 Free usage limit reached.")
    assert output.notice(rec.TRANSPORT_ERROR).startswith("ECONNREFUSED")
    assert output.notice({"type": "provider.x"}) == "provider.x"
    assert output.notice({}) == ""
