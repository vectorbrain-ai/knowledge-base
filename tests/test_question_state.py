"""Package `questions`, state: read pointer, deadline per message, remembered answer, list of
remembered unknown senders.

Cases on the read pointer, the blockade and the unknown senders, with a ledger in `tmp_path`: the
read pointer is the package table `<channel>_read_pointer`, the deadline comes from the attempts of
the package type `<channel>_message`, instead of `cursor_*.json` and `blockade_*.json`. Plus the
remembered answer and the state folder `<log folder>\\questions\\`.
"""

import json
from datetime import datetime, timedelta

import pytest

from vbkb import domain
from vbkb.addons.questions import state
from vbkb.base import clock
from vbkb.storage import ledger

CHANNEL = "test"
TYPE = state.message_type(CHANNEL)
TABLE = state.read_pointer_table(CHANNEL)
OTHER = "second"
OTHER_TABLE = state.read_pointer_table(OTHER)
BEGINNING = datetime(2026, 12, 12, 8, 0, 0)


class FakeClock:
    """A clock that only moves on request."""

    def __init__(self) -> None:
        self.now = BEGINNING

    def __call__(self) -> datetime:
        return self.now

    def further(self, **duration: float) -> None:
        self.now += timedelta(**duration)


@pytest.fixture
def fake_clock(monkeypatch):
    posed = FakeClock()
    monkeypatch.setattr(clock, "now", posed)
    return posed


@pytest.fixture
def book(tmp_path):
    open_ = ledger.open_ledger(tmp_path, addons=[TYPE], tables=[TABLE, OTHER_TABLE])
    yield open_
    ledger.close(open_)


def _fail(book, mark, result=domain.Result.ENVIRONMENT, run="lauf-1"):
    attempt = ledger.attempt_begin(
        book, kind=TYPE.name, dossier_id=None, run=run, unit=state.message_free_folder(mark)
    )
    ledger.attempt_finish(book, attempt.id, result, "KI nicht erreichbar")
    return attempt


# --- Registration -----------------------------------------------------------------------------


def test_package_type_and_table_carry_the_channel():
    """The channel package registers both; the form is the same for every channel."""
    assert TYPE == domain.AddonType(name="test_message", addon=CHANNEL, fields=("mark",))
    assert TABLE == domain.AddonTable(
        name="test_read_pointer", addon=CHANNEL, columns=("mark", "time")
    )
    assert not TYPE.with_dossier


@pytest.mark.parametrize("channel", ["", "Mail", "a b", "../x", "1kanal"])
def test_invalid_channel_name_is_a_programming_error(channel):
    with pytest.raises(ValueError):
        state.message_type(channel)
    with pytest.raises(ValueError):
        state.read_pointer_table(channel)


# --- Read pointer -----------------------------------------------------------------------------


def test_missing_row_gives_no_read_pointer(book):
    """Missing file gives an empty mark: no row yet means "never created"."""
    assert state.read_pointer(book, TABLE) is None


def test_set_mark_is_read_back(book):
    state.read_pointer_set(book, TABLE, "4711", "2026-12-12T07:59:00")
    assert state.read_pointer(book, TABLE) == state.ReadPointer(
        mark="4711", time="2026-12-12T07:59:00"
    )
    assert state.read_pointer(book, OTHER_TABLE) is None


def test_new_mark_is_a_new_row_and_counts(book):
    """Mark is overwritten: the newest row is read; the ledger never deletes."""
    state.read_pointer_set(book, TABLE, "4711", "2026-12-12T07:59:00")
    state.read_pointer_set(book, TABLE, "4712")
    assert state.read_pointer(book, TABLE) == state.ReadPointer(mark="4712", time="")
    assert [dict(z.values)["mark"] for z in ledger.addon_lines(book, TABLE)] == [
        "4711",
        "4712",
    ]


@pytest.mark.parametrize("empty", ["", "   "])
def test_empty_mark_is_never_stored(book, empty):
    """An empty mark is not stored and does not overwrite an existing mark."""
    with pytest.raises(ValueError):
        state.read_pointer_set(book, TABLE, empty)
    assert ledger.addon_lines(book, TABLE) == []
    state.read_pointer_set(book, TABLE, "4711")
    with pytest.raises(ValueError):
        state.read_pointer_set(book, TABLE, empty)
    assert state.read_pointer(book, TABLE).mark == "4711"
    assert len(ledger.addon_lines(book, TABLE)) == 1


def test_row_without_mark_counts_as_no_read_pointer(book):
    """A row without a mark (put into the ledger by hand) is no read pointer, never an empty one:
    the watcher then aborts instead of answering the whole inbox."""
    state.read_pointer_set(book, TABLE, "4711")
    ledger.addon_line_enter(book, TABLE, {"time": "2026-12-12T08:00:00"})
    assert state.read_pointer(book, TABLE) is None


# --- Deadline ---------------------------------------------------------------------------------


def test_without_attempt_there_is_no_deadline(book, fake_clock):
    """Missing file counts as no blockage: better to try once too often."""
    assert state.deadline_begin(book, TYPE, "4711") is None
    fake_clock.further(days=3)
    assert not state.deadline_expire(book, TYPE, "4711", 60)


def test_first_failure_starts_the_deadline_not_expired(book, fake_clock):
    """The first blockage does not expire immediately."""
    _fail(book, "4711")
    assert state.deadline_begin(book, TYPE, "4711") == BEGINNING
    assert not state.deadline_expire(book, TYPE, "4711", 60)


def test_deadline_expires_after_the_configured_time(book, fake_clock):
    """Counted from the first failure, not the last: an outage of half an hour runs through."""
    _fail(book, "4711")
    fake_clock.further(minutes=30)
    _fail(book, "4711", run="lauf-2")
    fake_clock.further(minutes=29)
    assert state.deadline_begin(book, TYPE, "4711") == BEGINNING
    assert not state.deadline_expire(book, TYPE, "4711", 60)
    fake_clock.further(minutes=2)
    assert state.deadline_expire(book, TYPE, "4711", 60)
    assert not state.deadline_expire(book, TYPE, "4711", 90)


def test_other_mark_resets_the_deadline(book, fake_clock):
    """The deadline applies per message; the next one does not inherit the waiting time of the
    old one."""
    _fail(book, "4711")
    fake_clock.further(minutes=61)
    assert state.deadline_expire(book, TYPE, "4711", 60)
    _fail(book, "4712", run="lauf-2")
    assert state.deadline_begin(book, TYPE, "4712") == BEGINNING + timedelta(minutes=61)
    assert not state.deadline_expire(book, TYPE, "4712", 60)


@pytest.mark.parametrize(
    "result",
    [
        domain.Result.ERROR,
        domain.Result.TIMEOUT,
        domain.Result.ENVIRONMENT,
    ],
)
def test_every_failure_starts_the_deadline(book, fake_clock, result):
    """The environment too (AI unreachable, fault while sending): it does not count as a failure,
    but the deadline runs."""
    _fail(book, "4711", result)
    assert state.deadline_begin(book, TYPE, "4711") == BEGINNING


def test_open_attempt_of_another_run_starts_the_deadline(book, fake_clock):
    """A crashed run leaves the message hanging; the own open attempt is still running."""
    ledger.attempt_begin(
        book, kind=TYPE.name, dossier_id=None, run="lauf-1", unit=state.message_free_folder("4711")
    )
    assert state.deadline_begin(book, TYPE, "4711", run="lauf-1") is None
    assert state.deadline_begin(book, TYPE, "4711", run="lauf-2") == BEGINNING


def test_finished_message_starts_the_deadline_anew(book, fake_clock):
    """After a successful attempt of the same mark (numbers started over), only what failed
    afterwards counts."""
    _fail(book, "4711")
    done = ledger.attempt_begin(
        book, kind=TYPE.name, dossier_id=None, run="lauf-1", unit=state.message_free_folder("4711")
    )
    ledger.attempt_finish(book, done.id, domain.Result.OK)
    assert state.deadline_begin(book, TYPE, "4711") is None
    fake_clock.further(hours=2)
    _fail(book, "4711", run="lauf-2")
    assert state.deadline_begin(book, TYPE, "4711") == BEGINNING + timedelta(hours=2)


# --- Remembered answer ------------------------------------------------------------------------


def test_folder_is_the_packages_folder_in_the_log_folder(tmp_path):
    assert state.folder(tmp_path) == tmp_path / "questions"


def test_remembered_answer_applies_only_to_its_mark(tmp_path):
    assert state.remember_answer(tmp_path, CHANNEL, "4711") is None
    state.answer_remember(tmp_path, CHANNEL, "4711", "Projekte/1001/Verträge liegt bereit.")
    assert state.remember_answer(tmp_path, CHANNEL, "4711") == state.RememberAnswer(
        mark="4711", answer="Projekte/1001/Verträge liegt bereit.", reason=""
    )
    assert state.remember_answer(tmp_path, CHANNEL, "4712") is None
    assert state.remember_answer(tmp_path, OTHER, "4711") is None


def test_remembered_answer_has_the_data_format_shape(tmp_path):
    """`answer_<channel>.json`: `{"mark", "answer", "reason"?}`, a notice with a reason."""
    state.answer_remember(tmp_path, CHANNEL, "4711", "Deine Frage …", reason="timeout")
    file = tmp_path / "questions" / "answer_test.json"
    assert json.loads(file.read_text(encoding="utf-8")) == {
        "mark": "4711",
        "answer": "Deine Frage …",
        "reason": "timeout",
    }
    assert state.remember_answer(tmp_path, CHANNEL, "4711").reason == "timeout"
    state.answer_remember(tmp_path, CHANNEL, "4712", "Neu.")
    assert json.loads(file.read_text(encoding="utf-8")) == {"mark": "4712", "answer": "Neu."}
    assert [p.name for p in file.parent.iterdir()] == ["answer_test.json"]


def test_remembered_answer_is_forgotten_after_sending(tmp_path):
    state.answer_remember(tmp_path, CHANNEL, "4711", "Antwort.")
    state.answer_forget(tmp_path, CHANNEL)
    assert state.remember_answer(tmp_path, CHANNEL, "4711") is None
    assert not (tmp_path / "questions" / "answer_test.json").exists()
    state.answer_forget(tmp_path, CHANNEL)


@pytest.mark.parametrize(
    "content",
    [
        b"{kein json",
        b"\xff\xfe\x00",
        b'["4711"]',
        b'{"mark": "4711"}',
        b'{"mark": "4711", "answer": 3}',
        b'{"mark": "4711", "answer": "a", "reason": 1}',
    ],
)
def test_broken_remembered_answer_counts_as_none(tmp_path, content):
    """Then the next run asks the AI once more: better paid twice than never answered; the next
    remembering rewrites the file."""
    (tmp_path / "questions").mkdir()
    (tmp_path / "questions" / "answer_test.json").write_bytes(content)
    assert state.remember_answer(tmp_path, CHANNEL, "4711") is None
    state.answer_remember(tmp_path, CHANNEL, "4711", "Antwort.")
    assert state.remember_answer(tmp_path, CHANNEL, "4711").answer == "Antwort."


def test_empty_mark_is_not_remembered(tmp_path):
    with pytest.raises(ValueError):
        state.answer_remember(tmp_path, CHANNEL, " ", "Antwort.")
    assert not (tmp_path / "questions").exists()


# --- List of unknown senders ------------------------------------------------------------------


def test_remembering_puts_newest_first_and_counts(tmp_path, fake_clock):
    state.unknown_remember(tmp_path, CHANNEL, " 4711 ", "@kurt")
    fake_clock.further(minutes=5)
    state.unknown_remember(tmp_path, CHANNEL, "4712", "@erna")
    fake_clock.further(minutes=5)
    state.unknown_remember(tmp_path, CHANNEL, "4711")
    assert state.unknown(tmp_path, CHANNEL) == [
        state.Unknown(identifier="4711", name="@kurt", last="2026-12-12T08:10:00", count=2),
        state.Unknown(identifier="4712", name="@erna", last="2026-12-12T08:05:00", count=1),
    ]
    state.unknown_remember(tmp_path, CHANNEL, "4712", "@erna_new")
    assert state.unknown(tmp_path, CHANNEL)[0].name == "@erna_new"
    assert state.unknown(tmp_path, OTHER) == []


def test_unknown_list_has_the_data_format_shape_without_text(tmp_path, fake_clock):
    """`unknown_<channel>.json`: `[{identifier, name, last, count}]` — never the text; remembering
    does not even receive it."""
    state.unknown_remember(tmp_path, CHANNEL, "4711", "@kurt")
    file = tmp_path / "questions" / "unknown_test.json"
    assert json.loads(file.read_text(encoding="utf-8")) == [
        {"identifier": "4711", "name": "@kurt", "last": "2026-12-12T08:00:00", "count": 1}
    ]


def test_at_most_50_and_never_an_empty_identifier(tmp_path, fake_clock):
    for number in range(55):
        state.unknown_remember(tmp_path, CHANNEL, str(1000 + number))
        fake_clock.further(seconds=1)
    state.unknown_remember(tmp_path, CHANNEL, "  ", "@niemand")
    state.unknown_remember(tmp_path, CHANNEL, "")
    items = state.unknown(tmp_path, CHANNEL)
    assert len(items) == state.REMEMBER_AT_MOST == 50
    assert [u.identifier for u in items] == [str(1000 + n) for n in range(54, 4, -1)]


def test_forgetting_removes_exactly_one_identifier(tmp_path, fake_clock):
    state.unknown_remember(tmp_path, CHANNEL, "4711")
    state.unknown_remember(tmp_path, CHANNEL, "4712")
    assert state.unknown_forget(tmp_path, CHANNEL, " 4711 ")
    assert [u.identifier for u in state.unknown(tmp_path, CHANNEL)] == ["4712"]
    assert not state.unknown_forget(tmp_path, CHANNEL, "4711")
    assert not state.unknown_forget(tmp_path, OTHER, "4712")


@pytest.mark.parametrize(
    "content",
    [
        b"[kein json",
        b"\xff\xfe\x00",
        b'{"identifier": "4711"}',
        b'[{"identifier": "4711"}]',
        b'[{"identifier": "", "name": "", "last": "2026-12-12T08:00:00", "count": 1}]',
        b'[{"identifier": "4711", "name": "", "last": "gestern", "count": 1}]',
        b'[{"identifier": "4711", "name": "", "last": "2026-12-12T08:00:00", "count": "1"}]',
    ],
)
def test_broken_unknown_list_counts_as_empty(tmp_path, fake_clock, content):
    """The list is only an aid: broken means empty, without error, started anew when remembering."""
    (tmp_path / "questions").mkdir()
    (tmp_path / "questions" / "unknown_test.json").write_bytes(content)
    assert state.unknown(tmp_path, CHANNEL) == []
    assert not state.unknown_forget(tmp_path, CHANNEL, "4711")
    state.unknown_remember(tmp_path, CHANNEL, "4712", "@erna")
    assert state.unknown(tmp_path, CHANNEL) == [
        state.Unknown(identifier="4712", name="@erna", last="2026-12-12T08:00:00", count=1)
    ]
