"""Package `questions`, watcher: one pass of a channel.

Written with a channel stand-in and the test connector (never `claude`): read pointer as package
table `<channel>_read_pointer`, deadline from the attempts of the package type `<channel>_message`,
remembered answer and list of unknown senders in the state folder `<log folder>\\questions\\`,
lock of the service instead of `waechter_<channel>.lock`, no command line of the watcher. What the
channel itself does (mail, Telegram, speech recognition) is tested with the channel add-ons; here
the stand-in tells the watcher via `watcher.Incoming` what it fetched.
"""

import dataclasses
import json
import logging
import types
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import addon_example, connector_example
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import answer, channel, state, watcher, wording
from vbkb.base import clock, locks, log, processes
from vbkb.config import settings
from vbkb.flows import daemon_run
from vbkb.storage import ledger

DE = wording.CATALOG.per_language["de"]  # the answer texts under `de` (defaults are empty)
CHANNEL = "test"
TYPE = state.message_type(CHANNEL)
TABLE = state.read_pointer_table(CHANNEL)
BOSS = "chef@beispiel.test"
SECONDARY = "zweite@beispiel.test"
FOREIGN = "fremd@anderswo.test"
CODE = "Sesam4711"
QUESTION = f"{CODE} Wie ist der Stand bei 4711?"
ITEMS = ({"identifier": BOSS, "name": "Chef"}, {"identifier": SECONDARY, "name": "Zweite"})
BEGINNING = datetime(2026, 12, 12, 8, 0, 0)
DEADLINE_MIN = 5  # AI not reachable and drive not reachable
BLOCKADE_MIN = 60  # dispatch fault, not fetchable, any other error

NOT_REACHABLE = object()
TOO_COMPLEX = object()
BROKEN = object()


# --- Environment ------------------------------------------------------------------------------


class FakeClock:
    """Wall clock and monotonic clock, which only move on request."""

    def __init__(self) -> None:
        self.now = BEGINNING

    def __call__(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return (self.now - BEGINNING).total_seconds()

    def further(self, **duration: float) -> None:
        self.now += timedelta(**duration)


class Ai:
    """Test connector with a script: the next step for each start (text, not reachable, too complex,
    broken), otherwise "answer <n>". Counts the starts."""

    def __init__(self, fake_clock: FakeClock) -> None:
        self.fake_clock = fake_clock
        self.plan: list[object] = []
        self.jobs: list[str] = []

    def connector(self) -> domain.AiConnector:
        return dataclasses.replace(connector_example.CONNECTOR, launch=self._launch)

    def _launch(self, round_, job):
        self.jobs.append(job.text)
        step = self.plan.pop(0) if self.plan else f"Antwort {len(self.jobs)}"
        if step is NOT_REACHABLE:
            return domain.AiAnswer(
                error_type=domain.AiErrorType.ENVIRONMENT, reason="Anmeldung abgelaufen"
            )
        if step is TOO_COMPLEX:
            self.fake_clock.further(seconds=round_.value("ai.deadline_s"))
            return domain.AiAnswer(error_type=domain.AiErrorType.JOB, reason="abgebrochen")
        if step is BROKEN:
            return domain.AiAnswer(error_type=domain.AiErrorType.JOB, reason="broken")
        return domain.AiAnswer(text=step)

    @property
    def runs(self) -> int:
        return len(self.jobs)


class ReplaceChannel(channel.Channel):
    """A channel without network: inbox as a list, marks are numbers; `fault[mark]` makes every send
    for that message fail until the entry is gone."""

    def __init__(self, items) -> None:
        super().__init__(items)
        self.incoming: list[channel.Message] = []
        self.sent: list[tuple[str, str, str]] = []
        self.fetched: list[str] = []
        self.fault: dict[str, Exception] = {}

    def fetch(self, mark):
        self.fetched.append(mark)
        return [n for n in self.incoming if int(n.mark) > int(mark)]

    def newest_mark(self):
        if not self.incoming:
            return "0", ""
        return self.incoming[-1].mark, self.incoming[-1].time

    def _send(self, target, text, reference):
        if reference.mark in self.fault:
            raise self.fault[reference.mark]
        self.sent.append((target, text, reference.mark))


class World:
    """Config, ledger, channel stand-in and AI of a channel `probe`."""

    def __init__(self, locations, fake_clock: FakeClock, caplog) -> None:
        self.locations = locations
        self.fake_clock = fake_clock
        self.caplog = caplog
        self.ai = Ai(fake_clock)
        self.channel = ReplaceChannel(ITEMS)
        self.opened = 0
        self.items = ITEMS
        self.with_code = True
        self.remember = False
        self.gaps: tuple[str, ...] = ()
        self.attachments = None
        self.name = CHANNEL

    # Inbox
    def new(self, mark: int, text: str = QUESTION, sender: str = BOSS, **further) -> None:
        self.channel.incoming.append(
            watcher.Incoming(
                mark=str(mark),
                sender=sender,
                text=text,
                time=f"2026-12-12T07:{mark % 60:02d}:00",
                **further,
            )
        )

    # Config, ledger
    def a_places(self, change: dict) -> None:
        self.locations.config_change(change)

    def round(self):
        return settings.for_round(
            settings.start(self.locations.config),
            addons=questions.SETTINGS + connector_example.SETTINGS,
        )

    @contextmanager
    def book(self, name: str = CHANNEL):
        open_ = ledger.open_ledger(
            self.locations.log_folder,
            addons=[state.message_type(name)],
            tables=[state.read_pointer_table(name)],
        )
        try:
            yield open_
        finally:
            ledger.close(open_)

    def create(self, mark: str = "10") -> None:
        with self.book(self.name) as book:
            state.read_pointer_set(book, state.read_pointer_table(self.name), mark)

    def read_pointer(self) -> state.ReadPointer | None:
        with self.book(self.name) as book:
            return state.read_pointer(book, state.read_pointer_table(self.name))

    # Watcher
    @contextmanager
    def _open(self):
        self.opened += 1
        yield self.channel

    def access(self) -> watcher.Access:
        return watcher.Access(
            channel=self.name,
            items=self.items,
            open=self._open,
            with_code=self.with_code,
            secret_code=CODE,
            remember_unknown=self.remember,
            gaps=self.gaps,
        )

    def context(self, book) -> watcher.Context:
        return watcher.Context(
            round=self.round(),
            book=book,
            connector=self.ai.connector(),
            attachments=self.attachments,
        )

    def run(self) -> watcher.Balance:
        with self.book(self.name) as book:
            return watcher.cycle(self.access(), self.context(book))

    # Observe
    @property
    def sent(self) -> list[tuple[str, str, str]]:
        return self.channel.sent

    def lines(self) -> list[str]:
        return [r.getMessage() for r in self.caplog.records if r.name == watcher.__name__]

    def line_with(self, part: str) -> list[str]:
        return [z for z in self.lines() if part in z]


@pytest.fixture
def fake_clock(monkeypatch):
    posed = FakeClock()
    monkeypatch.setattr(clock, "now", posed)
    monkeypatch.setattr(clock, "monotonic", posed.monotonic)
    return posed


@pytest.fixture
def world(tmp_path, fake_clock, caplog):
    caplog.set_level(logging.INFO, logger=watcher.__name__)
    reason = {"ai": {"connector": ""}, "features": {"addons": [questions.ADDON]}}
    locations = test_locations.fresh_locations(tmp_path / "world", config=reason, example=False)
    yield World(locations, fake_clock, caplog)
    ledger.close(ledger.open_ledger(locations.log_folder))


# --- Rule path --------------------------------------------------------------------------------


def test_valid_message_is_answered_to_the_sender(world):
    """Read pointer 11, message 12 with code from an authorized sender → the AI's answer goes to
    them, read from 11, read pointer afterwards 12 with time, one answered message."""
    world.create("11")
    world.new(12)
    world.ai.plan = ["4711 läuft."]
    balance = world.run()
    assert world.sent == [(BOSS, "4711 läuft.", "12")]
    assert world.channel.fetched == ["11"]
    assert world.read_pointer() == state.ReadPointer(mark="12", time="2026-12-12T07:12:00")
    assert (balance.seen, balance.answered, balance.mark) == (1, 1, "12")
    assert not balance.abort
    assert world.lines()[-1] == "[test] seen=1 answered=1 skipped=0 abandoned=0 quiet=0 mark=12"


def test_question_goes_to_the_ai_without_code_and_quote(world):
    """The AI receives only the extracted question: code and quote are gone."""
    world.create()
    world.new(11, text=f"{CODE}  Stand\nbei 4711?\n> alte Frage {CODE}")
    world.run()
    [job] = world.ai.jobs
    assert job.partition("\n\n## Answer\n")[0].endswith("Stand bei 4711?")
    assert CODE not in job and "alte Frage" not in job


def test_two_authorized_senders_each_get_their_own_answer(world):
    """One answer each in the order of the inbox; the read pointer advances per message."""
    world.create()
    world.new(11)
    world.new(12, sender=SECONDARY)
    world.ai.plan = ["für Chef", "für Zweite"]
    world.run()
    assert world.sent == [(BOSS, "für Chef", "11"), (SECONDARY, "für Zweite", "12")]
    with world.book() as book:
        assert [dict(z.values)["mark"] for z in ledger.addon_lines(book, TABLE)] == [
            "10",
            "11",
            "12",
        ]


def test_stranger_gets_nothing_and_read_pointer_advances(world):
    """Stranger with the right code → nothing sent, no AI, read pointer advanced, nothing
    answered; log `QUIET … reason=latch`."""
    world.create()
    world.new(11, sender=FOREIGN)
    balance = world.run()
    assert world.sent == [] and world.ai.runs == 0
    assert world.read_pointer().mark == "11"
    assert (balance.answered, balance.quiet) == (0, 1)
    assert world.line_with("QUIET") == ["[test] QUIET mark=11 reason=latch"]


def test_empty_inbox_does_nothing(world):
    """Nothing sent, read pointer stays, no error; the summary says so."""
    world.create("10")
    balance = world.run()
    assert world.sent == [] and balance.seen == 0 and not balance.abort
    assert world.read_pointer().mark == "10"
    assert world.lines()[-1].endswith("quiet=0 mark=10")


def test_channel_without_code_answers_without_code(world):
    """A channel without a secret code (Telegram) — the list is enough."""
    world.with_code = False
    world.items = ({"identifier": "4711", "name": "Chef"},)
    world.channel = ReplaceChannel(world.items)
    world.create()
    world.new(11, text="Stand bei 1001?", sender="4711")
    world.run()
    assert world.sent == [("4711", "Antwort 1", "11")]
    assert world.read_pointer().mark == "11"


def test_mail_channel_requires_the_secret_code(world):
    """Authorized sender without code → unanswered, no AI, read pointer advanced, quiet
    because of the latch."""
    world.create()
    world.new(11, text="Wie ist der Stand bei 4711?")
    world.run()
    assert world.sent == [] and world.ai.runs == 0
    assert world.read_pointer().mark == "11"
    assert world.line_with("QUIET") == ["[test] QUIET mark=11 reason=latch"]


# --- Quiet --------------------------------------------------------------------------------------


def test_quiet_reasons_are_told_apart(world):
    """Stranger; authorized sender with nothing left after code and quote; authorized sender
    whose question the AI says nothing about → nobody gets anything, AI only for the third,
    read pointer on the last one, three quiet messages with three reasons."""
    world.create()
    world.new(11, sender=FOREIGN)
    world.new(12, text=f"  {CODE} \n> Am Montag fragte ich")
    world.new(13)
    world.ai.plan = ["   "]
    balance = world.run()
    assert world.sent == [] and world.ai.runs == 1
    assert world.read_pointer().mark == "13"
    assert (balance.quiet, balance.answered) == (3, 0)
    assert world.line_with("QUIET") == [
        "[test] QUIET mark=11 reason=latch",
        "[test] QUIET mark=12 reason=none_question",
        "[test] QUIET mark=13 reason=none_answer",
    ]


def test_answer_of_heads_without_content_stays_quiet(world):
    """An empty agent answer sends nothing and the mark advances: also heads without content."""
    world.create()
    world.new(11)
    world.ai.plan = ["=== answer\n=== end"]
    world.run()
    assert world.sent == [] and world.read_pointer().mark == "11"


def test_unusable_message_of_an_authorized_sender_is_quiet(world):
    """Group, photo, edited message: quiet because of the latch, even from the
    authorized sender, no AI."""
    world.create()
    world.new(11, type=watcher.Type.UNUSABLE)
    world.run()
    assert world.sent == [] and world.ai.runs == 0
    assert world.line_with("QUIET") == ["[test] QUIET mark=11 reason=latch"]


@pytest.mark.parametrize(
    ("kind", "line"),
    [(watcher.Type.WITHOUT_TEXT, "[test] NO TEXT mark=11"), (watcher.Type.UNREADABLE, None)],
)
def test_mail_without_text_or_unreadable_does_not_stop_the_channel(world, kind, line):
    """A mail with only a PDF
    (without text) or one that cannot be parsed (without sender) stays quiet with its own line; the
    next one is answered, both are in the read pointer."""
    world.create()
    sender = BOSS if kind is watcher.Type.WITHOUT_TEXT else ""
    world.new(11, text="", sender=sender, type=kind)
    world.new(12)
    balance = world.run()
    assert world.sent == [(BOSS, "Antwort 1", "12")]
    assert world.read_pointer().mark == "12"
    assert (balance.quiet, balance.answered) == (1, 1)
    expected = line or "[test] UNREADABLE mark=11"
    assert expected in world.lines()
    assert "[test] QUIET mark=11 reason=latch" in world.lines()


# --- Sending: fault and permanent --------------------------------------------------------------


def test_send_error_on_the_second_stops_only_there(world):
    """Sending the second fails temporarily → the first is answered and is in the read
    pointer, the run ends with an error; the next one fetches only the second, the first is
    not sent twice."""
    world.create()
    world.new(11)
    world.new(12)
    world.channel.fault["12"] = domain.Environment("Postausgang nicht erreichbar")
    balance = world.run()
    assert balance.abort and "mark=12" in balance.abort
    assert world.sent == [(BOSS, "Antwort 1", "11")]
    assert world.read_pointer().mark == "11"
    assert not world.line_with("seen=")
    assert world.line_with("Postausgang nicht erreichbar")
    del world.channel.fault["12"]
    world.run()
    assert world.channel.fetched == ["10", "11"]
    assert world.sent == [(BOSS, "Antwort 1", "11"), (BOSS, "Antwort 2", "12")]
    assert world.read_pointer().mark == "12"


def test_permanently_rejected_message_is_skipped(world):
    """The answer to the first cannot be sent permanently → skipped without notice (`SKIPPED`),
    read pointer over both, the second is answered."""
    world.create()
    world.new(11)
    world.new(12)
    world.channel.fault["11"] = domain.UnitError("Empfänger abgewiesen")
    balance = world.run()
    assert world.sent == [(BOSS, "Antwort 2", "12")]
    assert world.read_pointer().mark == "12"
    assert (balance.skipped, balance.answered) == (1, 1)
    [line] = world.line_with("SKIPPED")
    assert line.startswith("[test] SKIPPED mark=11") and "Empfänger abgewiesen" in line


def test_notice_goes_only_to_the_verified_identifier(world):
    """If the message carries a foreign reply address in its raw data, the notice "too complex"
    still goes only to the verified sender."""
    world.create()
    world.new(11, facts={"answer_enabled": FOREIGN})
    world.ai.plan = [TOO_COMPLEX]
    world.run()
    [(target, _, _)] = world.sent
    assert target == BOSS


def test_permanently_unsendable_notice_is_skipped(world):
    """The notice "too complex" cannot be sent permanently → skipped, read pointer advanced,
    nothing sent."""
    world.create()
    world.new(11)
    world.ai.plan = [TOO_COMPLEX]
    world.channel.fault["11"] = domain.UnitError("Steuerzeichen im Betreff")
    balance = world.run()
    assert world.sent == [] and world.read_pointer().mark == "11"
    assert balance.skipped == 1


# --- AI: too complex, not reachable, deadline --------------------------------------------------


def test_timeout_gives_notice_without_second_attempt(world):
    """The AI exceeds the answer time → exactly one notice "too complex", no second attempt,
    read pointer advanced, one abandoned and no answered message."""
    world.create()
    world.new(11)
    world.ai.plan = [TOO_COMPLEX]
    balance = world.run()
    assert world.sent == [(BOSS, DE[questions.TIMEOUT].format(minutes=3), "11")]
    assert world.ai.runs == 1 and world.read_pointer().mark == "11"
    assert (balance.abandon, balance.answered) == (1, 0)
    assert world.line_with("ABANDONED") == ["[test] ABANDONED mark=11 reason=timeout"]
    world.run()
    assert world.ai.runs == 1 and len(world.sent) == 1


def test_ai_session_error_gives_notice_without_second_attempt(world):
    """The AI session fails at this question (such as "Prompt is too long") → at once the
    sentence "not answerable", no second AI run; the log names the reason and the next message
    is answered in the same run."""
    world.create()
    world.new(11)
    world.new(12)
    world.ai.plan = [BROKEN]
    balance = world.run()
    assert world.sent == [
        (BOSS, DE[questions.NOT_ANSWERABLE], "11"),
        (BOSS, "Antwort 2", "12"),
    ]
    assert world.ai.runs == 2 and world.read_pointer().mark == "12"
    assert (balance.abandon, balance.answered) == (1, 1)
    assert world.line_with("ABANDONED") == ["[test] ABANDONED mark=11 reason=ai_failed"]
    assert world.line_with("AI FAILED") == ["[test] AI FAILED mark=11: AI answer failed: broken"]


@pytest.mark.parametrize(
    "raw", ['{"text": "Fertig.", "files": []}', "=== files\nVertrag.pdf\n=== answer\n=== end"]
)
@pytest.mark.parametrize("kind", [watcher.Type.TEXT, watcher.Type.LANGUAGE])
def test_unusable_answer_gives_notice_without_second_attempt(world, raw, kind):
    """JSON or format lines without content never reach the employee: at once the sentence "not
    answerable", no second AI run, no waiting; the log does not carry the answer."""
    world.create()
    world.new(11, type=kind)
    world.ai.plan = [raw]
    balance = world.run()
    assert world.sent == [(BOSS, DE[questions.NOT_ANSWERABLE], "11")]
    assert world.ai.runs == 1 and world.read_pointer().mark == "11"
    assert (balance.abandon, balance.answered) == (1, 0)
    assert world.line_with("ABANDONED") == ["[test] ABANDONED mark=11 reason=unusable"]
    world.run()
    assert world.ai.runs == 1 and len(world.sent) == 1


def test_timeout_names_the_minutes_of_the_answer_time(world):
    """300 s answer time → "5 Minuten"."""
    world.a_places({"questions": {"answer_time_s": 300}})
    world.create()
    world.new(11)
    world.ai.plan = [TOO_COMPLEX]
    world.run()
    [(_, text, _)] = world.sent
    assert "länger als 5 Minuten" in text


def test_ai_not_reachable_within_the_deadline_waits(world, fake_clock):
    """Nothing sent, the read pointer stays before the message, the run ends with an error, the
    messages behind it wait; the next run tries the same message again."""
    world.create()
    world.new(11)
    world.new(12)
    world.ai.plan = [NOT_REACHABLE]
    balance = world.run()
    assert world.sent == [] and world.read_pointer().mark == "10"
    assert balance.abort and "Anmeldung abgelaufen" in balance.abort
    assert world.ai.runs == 1
    [line] = world.line_with("mark=11")
    assert "Anmeldung abgelaufen" in line
    fake_clock.further(minutes=DEADLINE_MIN)
    world.ai.plan = [NOT_REACHABLE]
    assert world.run().abort
    assert world.ai.runs == 2 and world.read_pointer().mark == "10"
    world.run()
    assert [g[2] for g in world.sent] == ["11", "12"]


def test_ai_not_reachable_past_the_deadline_gives_up_and_moves_on(world, fake_clock):
    """Past the deadline (from the first failure of this message) → "not answerable"
    without reason, read pointer advanced, one abandoned message, the next is tried — and waits
    a full deadline again."""
    world.create()
    world.new(11)
    world.new(12)
    world.ai.plan = [NOT_REACHABLE]
    world.run()
    fake_clock.further(minutes=DEADLINE_MIN, seconds=1)
    world.ai.plan = [NOT_REACHABLE, NOT_REACHABLE]
    balance = world.run()
    assert world.sent == [(BOSS, DE[questions.NOT_ANSWERABLE], "11")]
    assert world.read_pointer().mark == "11"
    assert balance.abandon == 1 and balance.abort
    [line] = world.line_with("ABANDONED")
    assert line.startswith("[test] ABANDONED mark=11 reason=deadline_expire")
    assert "Anmeldung abgelaufen" in line
    for word in ("Minuten", "enger", "Anmeldung"):
        assert word not in DE[questions.NOT_ANSWERABLE]


def test_answer_texts_come_from_the_config(world, fake_clock):
    """ "Geht gerade nicht." instead of the default, the AI gone past the deadline."""
    world.a_places({"questions": {"texts": {"not_answerable": "Geht gerade nicht."}}})
    world.create()
    world.new(11)
    world.ai.plan = [NOT_REACHABLE]
    world.run()
    fake_clock.further(minutes=DEADLINE_MIN + 1)
    world.ai.plan = [NOT_REACHABLE]
    world.run()
    assert world.sent == [(BOSS, "Geht gerade nicht.", "11")]


@pytest.mark.parametrize("language", ["de", "en"])
def test_empty_answer_text_comes_from_the_language_file(world, fake_clock, language):
    """The default of `questions.texts.not_answerable` is empty: the text of the configured language
    from the package catalog applies."""
    world.a_places({"language": language})
    world.create()
    world.new(11)
    world.ai.plan = [NOT_REACHABLE]
    world.run()
    fake_clock.further(minutes=DEADLINE_MIN + 1)
    world.ai.plan = [NOT_REACHABLE]
    world.run()
    expected = wording.CATALOG.per_language[language][questions.NOT_ANSWERABLE]
    assert world.sent == [(BOSS, expected, "11")]


def test_configured_answer_text_also_wins_under_en(world, fake_clock):
    world.a_places({"language": "en", "questions": {"texts": {"not_answerable": "Not now."}}})
    world.create()
    world.new(11)
    world.ai.plan = [NOT_REACHABLE]
    world.run()
    fake_clock.further(minutes=DEADLINE_MIN + 1)
    world.ai.plan = [NOT_REACHABLE]
    world.run()
    assert world.sent == [(BOSS, "Not now.", "11")]


def test_deadline_comes_from_the_config(world, fake_clock):
    """`questions.deadline_ai_min` sets the deadline: 20 instead of 5 minutes."""
    world.a_places({"questions": {"deadline_ai_min": 20}})
    world.create()
    world.new(11)
    world.ai.plan = [NOT_REACHABLE, NOT_REACHABLE, NOT_REACHABLE]
    world.run()
    fake_clock.further(minutes=6)
    assert world.run().abort and world.sent == []
    fake_clock.further(minutes=15)
    world.run()
    assert world.sent == [(BOSS, DE[questions.NOT_ANSWERABLE], "11")]


def test_ai_not_reachable_has_its_own_deadline(world, fake_clock):
    """W4b: `questions.deadline_ai_min` (5 min by default) alone rules an unreachable AI; neither
    the blockade deadline (60) nor the drive deadline changes it."""
    world.a_places({"questions": {"deadline_blockade_min": 90, "deadline_drive_min": 90}})
    world.create()
    world.new(11)
    world.ai.plan = [NOT_REACHABLE, NOT_REACHABLE, NOT_REACHABLE]
    assert world.run().abort and world.sent == []
    fake_clock.further(minutes=DEADLINE_MIN)
    assert world.run().abort and world.sent == []
    fake_clock.further(minutes=1)
    world.run()
    assert world.sent == [(BOSS, DE[questions.NOT_ANSWERABLE], "11")]


def test_dispatch_fault_waits_the_blockade_deadline(world, fake_clock):
    """W4b: a dispatch that hangs (mail/Telegram gone) is not given up after the 5 minutes of AI
    and drive, only after `questions.deadline_blockade_min` (60 by default); the finished answer
    is kept until then."""
    world.create()
    world.new(11)
    world.channel.fault["11"] = domain.Environment("Server antwortet nicht")
    world.run()
    fake_clock.further(minutes=DEADLINE_MIN + 1)
    assert world.run().abort
    assert world.read_pointer().mark == "10" and world.sent == [] and world.ai.runs == 1
    assert world.line_with("ABANDONED") == []
    fake_clock.further(minutes=BLOCKADE_MIN - DEADLINE_MIN)
    world.run()
    assert world.read_pointer().mark == "11" and world.sent == []
    assert world.line_with("ABANDONED")


def _drive_gone(world, monkeypatch):
    """Sending is on and the file store (drive) is not reachable."""

    def fail(*_):
        raise domain.Environment("Laufwerk Q: nicht erreichbar")

    monkeypatch.setattr(watcher, "_send_query", lambda run, incoming: object())
    monkeypatch.setattr(watcher.send, "selection", fail)


def test_drive_not_reachable_has_its_own_deadline_and_text(world, fake_clock, monkeypatch):
    """A missing drive waits `questions.deadline_drive_min` (5 min by default), then the fixed
    drive text — not the AI text; the AI deadline does not apply to it."""
    world.a_places({"questions": {"deadline_ai_min": 60}})
    _drive_gone(world, monkeypatch)
    world.create()
    world.new(11)
    assert world.run().abort and world.sent == []
    fake_clock.further(minutes=DEADLINE_MIN)
    assert world.run().abort and world.sent == []
    fake_clock.further(minutes=1)
    world.run()
    assert world.sent == [(BOSS, DE["questions.texts.drive_unavailable"], "11")]
    assert world.read_pointer().mark == "11"


def test_drive_deadline_comes_from_the_config(world, fake_clock, monkeypatch):
    """`questions.deadline_drive_min` alone sets the drive deadline; the other deadlines stay."""
    world.a_places({"questions": {"deadline_drive_min": 30}})
    _drive_gone(world, monkeypatch)
    world.create()
    world.new(11)
    world.run()
    fake_clock.further(minutes=10)
    assert world.run().abort and world.sent == []
    fake_clock.further(minutes=21)
    world.run()
    assert [g[1] for g in world.sent] == [DE["questions.texts.drive_unavailable"]]


def test_unsendable_notice_after_the_deadline_does_not_stop_the_queue(world, fake_clock):
    """AI gone past the deadline and "not answerable" cannot be sent → the message is skipped
    (the deadline is over), the next one is answered."""
    world.create()
    world.new(11)
    world.new(12)
    world.ai.plan = [NOT_REACHABLE]
    world.run()
    fake_clock.further(minutes=DEADLINE_MIN + 1)
    world.ai.plan = [NOT_REACHABLE, "für zwölf"]
    world.channel.fault["11"] = domain.Environment("Postausgang weg")
    balance = world.run()
    assert world.sent == [(BOSS, "für zwölf", "12")]
    assert world.read_pointer().mark == "12" and not balance.abort
    assert world.line_with("ABANDONED") == [
        "[test] ABANDONED mark=11 reason=dispatch_permanent: Postausgang weg"
    ]


# --- Remembered answer --------------------------------------------------------------------------


def test_send_error_costs_no_ai_run_on_the_next_attempt(world):
    """Default state folder: the finished answer is remembered in the state folder
    `<log folder>\\questions\\` before sending; the second run only sends it (`REMEMBERED`), exactly
    one AI run; afterwards it is forgotten and the read pointer is on the message."""
    world.create()
    world.new(11)
    world.channel.fault["11"] = domain.Environment("Netz weg")
    world.run()
    file = world.locations.log_folder / "questions" / "answer_test.json"
    assert json.loads(file.read_text(encoding="utf-8")) == {"mark": "11", "answer": "Antwort 1"}
    del world.channel.fault["11"]
    world.run()
    assert world.ai.runs == 1
    assert world.sent == [(BOSS, "Antwort 1", "11")]
    assert world.line_with("REMEMBERED") == ["[test] REMEMBERED mark=11"]
    assert not file.exists() and world.read_pointer().mark == "11"


def test_send_error_past_the_deadline_is_skipped(world, fake_clock):
    """Sending the first fails, deadline expired → skipped without notice, the second is
    answered, read pointer over both, line "abandoned, sending permanent"."""
    world.create()
    world.new(11)
    world.new(12)
    world.channel.fault["11"] = domain.Environment("Server antwortet nicht")
    world.run()
    fake_clock.further(minutes=BLOCKADE_MIN + 1)
    balance = world.run()
    assert world.sent == [(BOSS, "Antwort 2", "12")]
    assert world.read_pointer().mark == "12"
    assert (balance.abandon, balance.answered) == (1, 1)
    [line] = world.line_with("ABANDONED")
    assert line.startswith("[test] ABANDONED mark=11 reason=dispatch_permanent")
    assert not (world.locations.log_folder / "questions" / "answer_test.json").exists()


def test_send_error_on_the_notice_past_the_deadline(world, fake_clock):
    """ "too complex" does not go out because of a send error, deadline expired → skipped, read
    pointer advanced, no second AI run."""
    world.create()
    world.new(11)
    world.ai.plan = [TOO_COMPLEX]
    world.channel.fault["11"] = domain.Environment("Netz weg")
    world.run()
    fake_clock.further(minutes=BLOCKADE_MIN + 1)
    world.run()
    assert world.sent == [] and world.ai.runs == 1
    assert world.read_pointer().mark == "11"


def test_outbox_permanently_rejected_one_ai_run_then_move_on(world, fake_clock):
    """Logging in to the outbox always fails (fault, not "permanent") — three runs until the
    deadline is over: exactly one AI run, afterwards the read pointer is on it."""
    world.create()
    world.new(11)
    world.channel.fault["11"] = domain.Environment("535 Anmeldung abgelehnt")
    world.run()
    fake_clock.further(minutes=30)
    world.run()
    assert world.read_pointer().mark == "10"
    fake_clock.further(minutes=31)
    world.run()
    assert world.ai.runs == 1 and world.sent == []
    assert world.read_pointer().mark == "11"


def test_too_complex_is_remembered_no_second_ai_run(world):
    """ "too complex" cannot go out temporarily, the deadline is still running → in the
    second run the remembered notice goes out, without "Understood" even for a voice message;
    one abandoned message, read pointer advanced, the remembered answer forgotten."""
    world.create()
    world.new(11, text="stand bei 6378", type=watcher.Type.LANGUAGE)
    world.with_code = False
    world.ai.plan = [TOO_COMPLEX]
    world.channel.fault["11"] = domain.Environment("Netz weg")
    world.run()
    del world.channel.fault["11"]
    balance = world.run()
    assert world.ai.runs == 1
    assert world.sent == [(BOSS, DE[questions.TIMEOUT].format(minutes=3), "11")]
    assert balance.abandon == 1 and world.read_pointer().mark == "11"
    assert state.remember_answer(world.locations.log_folder, CHANNEL, "11") is None


def test_remembered_answer_of_a_removed_sender_does_not_go_out(world):
    """Whoever is removed from the list between two runs does not get the remembered answer either
    (the list is read anew per run): first the latch, then it."""
    world.create()
    world.new(11)
    world.channel.fault["11"] = domain.Environment("Netz weg")
    world.run()
    del world.channel.fault["11"]
    world.items = (ITEMS[1],)
    world.run()
    assert world.sent == [] and world.read_pointer().mark == "11"


# --- Unexpected errors --------------------------------------------------------------------------


def test_unexpected_error_within_the_deadline_stops_the_run(world):
    """A text that arrives as bytes (single-part PDF mail) → the run ends with this error,
    nothing sent, nothing advanced; the
    message comes again in the next run, it does not count as skipped."""
    world.create()
    world.new(11, text=b"%PDF-1.7")
    with pytest.raises(TypeError):
        world.run()
    assert world.sent == [] and world.read_pointer().mark == "10"
    with pytest.raises(TypeError):
        world.run()
    assert world.channel.fetched == ["10", "10"]


def test_unexpected_error_past_the_deadline_is_skipped_without_notice(world, fake_clock):
    """Past the deadline → skipped without notice (nobody knows whether the latch was passed),
    line "abandoned, error: TypeError", the next one is answered."""
    world.create()
    world.new(11, text=b"%PDF-1.7")
    world.new(12)
    with pytest.raises(TypeError):
        world.run()
    fake_clock.further(minutes=BLOCKADE_MIN + 1)
    balance = world.run()
    assert world.sent == [(BOSS, "Antwort 1", "12")]
    assert world.read_pointer().mark == "12" and balance.abandon == 1
    [line] = world.line_with("ABANDONED")
    assert line.startswith("[test] ABANDONED mark=11 reason=error: TypeError")


# --- Voice messages ----------------------------------------------------------------------------


@pytest.fixture
def telegram(world):
    """A channel without secret code with the identifier 4711 (like Telegram)."""
    world.with_code = False
    world.items = ({"identifier": "4711", "name": "Chef"},)
    world.channel = ReplaceChannel(world.items)
    world.create()
    return world


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        (watcher.Type.TOO_LONG, DE[questions.TOO_LONG]),
        (watcher.Type.NOTHING_UNDERSTOOD, DE[questions.NOTHING_UNDERSTOOD]),
        (watcher.Type.NOT_RETRIEVABLE, DE[questions.NOT_RETRIEVABLE]),
    ],
)
def test_voice_message_gets_a_fixed_notice_without_ai(telegram, kind, text):
    """A voice error does not call the thinker: too long, nothing understood, not
    fetchable → fixed notice, no AI, read pointer advanced, the batch continues, one abandoned
    message with the cause as reason."""
    telegram.new(11, text="", sender="4711", type=kind)
    telegram.new(12, text="Stand bei 1001?", sender="4711")
    balance = telegram.run()
    assert telegram.sent == [("4711", text, "11"), ("4711", "Antwort 1", "12")]
    assert telegram.ai.runs == 1
    assert (balance.abandon, balance.answered) == (1, 1)
    assert telegram.line_with("ABANDONED") == [f"[test] ABANDONED mark=11 reason={kind}"]


def test_answer_to_voice_message_starts_with_what_was_understood(telegram):
    """ "Verstanden: „…““ before the AI's answer; a text message without it."""
    telegram.new(11, text="stand bei 6378", sender="4711", type=watcher.Type.LANGUAGE)
    telegram.new(12, text="stand bei 6378", sender="4711")
    telegram.ai.plan = ["6378 läuft.", "6378 läuft."]
    telegram.run()
    language, text = (g[1] for g in telegram.sent)
    assert language == "Verstanden: „stand bei 6378“\n\n6378 läuft."
    assert text == "6378 läuft."
    assert telegram.ai.jobs[0].partition("\n\n## Answer\n")[0].endswith("stand bei 6378")


def test_understood_prefix_comes_from_the_config(telegram):
    telegram.a_places({"questions": {"texts": {"understood": "Gehört: {text}"}}})
    telegram.new(11, text="stand bei {question}", sender="4711", type=watcher.Type.LANGUAGE)
    telegram.ai.plan = ["Ja."]
    telegram.run()
    assert telegram.sent[0][1] == "Gehört: stand bei {question}\n\nJa."


def _stack(world) -> None:
    """Question, voice message that could not be recognized, question."""
    world.new(11, text="erste Frage", sender="4711")
    world.new(
        12, text="", sender="4711", type=watcher.Type.FETCH_ERROR, reason="Spracherkennung fehlt"
    )
    world.new(13, text="dritte Frage", sender="4711")


def test_fetch_error_within_the_deadline_stops_only_at_this_message(telegram):
    """The first is answered and recorded; from the voice message on the run ends with an
    error, everything behind it waits; no AI for the voice message."""
    _stack(telegram)
    balance = telegram.run()
    assert telegram.sent == [("4711", "Antwort 1", "11")]
    assert telegram.read_pointer().mark == "11"
    assert "Spracherkennung fehlt" in balance.abort
    assert telegram.ai.runs == 1


def test_fetch_error_past_the_deadline_gives_up_with_notice(telegram, fake_clock):
    """The first run answers the first and waits; after the deadline the
    voice message gets "not answerable" without AI, the third is answered, read pointer on the
    last; the log names what is missing. Three messages in total."""
    _stack(telegram)
    telegram.run()
    fake_clock.further(minutes=BLOCKADE_MIN + 1)
    telegram.run()
    assert telegram.sent == [
        ("4711", "Antwort 1", "11"),
        ("4711", DE[questions.NOT_ANSWERABLE], "12"),
        ("4711", "Antwort 2", "13"),
    ]
    assert telegram.read_pointer().mark == "13" and telegram.ai.runs == 2
    [line] = telegram.line_with("ABANDONED")
    assert "reason=deadline_expire" in line and "Spracherkennung fehlt" in line


def test_fetch_error_of_a_stranger_stays_at_the_latch(telegram):
    """Neither notice nor waiting time for a stranger; quiet, all three in the read pointer."""
    telegram.new(11, text="erste Frage", sender="4711")
    telegram.new(12, text="", sender="9999", type=watcher.Type.FETCH_ERROR, reason="missing")
    telegram.new(13, text="dritte Frage", sender="4711")
    balance = telegram.run()
    assert [g[2] for g in telegram.sent] == ["11", "13"]
    assert telegram.read_pointer().mark == "13" and balance.quiet == 1


def test_notice_for_unfetchable_message_not_sendable(telegram, fake_clock):
    """Not fetchable, deadline over, notice not sendable → skipped, the next one answered."""
    _stack(telegram)
    telegram.run()
    fake_clock.further(minutes=BLOCKADE_MIN + 1)
    telegram.channel.fault["12"] = domain.UnitError("Bot blockiert")
    telegram.run()
    assert [g[2] for g in telegram.sent] == ["11", "13"]
    assert telegram.read_pointer().mark == "13"


# --- List of unknown senders ----------------------------------------------------------------------


def test_remembers_unknown_senders_only_for_text_messages(telegram):
    """A stranger writes twice (name the first time, then counted up), an acquaintance does
    not, a voice message or a photo of a stranger does not either; no stranger gets an answer.
    Never the text."""
    telegram.remember = True
    telegram.new(11, text="hello", sender="9999", name="@foreign")
    telegram.new(12, text="noch mal", sender="9999")
    telegram.new(13, text="", sender="8888", type=watcher.Type.FETCH_ERROR, reason="missing")
    telegram.new(14, text="", sender="7777", type=watcher.Type.UNUSABLE)
    telegram.new(15, text="Stand?", sender="4711")
    telegram.run()
    assert [g[0] for g in telegram.sent] == ["4711"]
    [entry] = state.unknown(telegram.locations.log_folder, CHANNEL)
    assert (entry.identifier, entry.name, entry.count) == ("9999", "@foreign", 2)
    file = telegram.locations.log_folder / "questions" / "unknown_test.json"
    assert "hello" not in file.read_text(encoding="utf-8")


def test_channel_without_unknown_list_remembers_nobody(world):
    """With mail nobody is remembered."""
    world.create()
    world.new(11, sender=FOREIGN)
    world.run()
    assert state.unknown(world.locations.log_folder, CHANNEL) == []
    assert not (world.locations.log_folder / "questions").exists()


def test_remember_error_does_not_stop_the_run(telegram, monkeypatch):
    """The list of unknown senders cannot be written → the run continues, the authorized
    message is answered, read pointer over both, warning "unknown sender not remembered"."""
    telegram.remember = True

    def locked(*_a, **_k):
        raise PermissionError("Datei gerade offen")

    monkeypatch.setattr(state, "unknown_remember", locked)
    telegram.new(11, text="hello", sender="9999")
    telegram.new(12, text="Stand?", sender="4711")
    telegram.run()
    assert [g[2] for g in telegram.sent] == ["12"]
    assert telegram.read_pointer().mark == "12"
    [warning] = telegram.line_with("not remembered")
    assert "Datei gerade offen" in warning
    assert [r.levelname for r in telegram.caplog.records if "not remembered" in r.getMessage()] == [
        "WARNING"
    ]


# --- Setup, read pointer, fetching ---------------------------------------------------------------


def test_without_read_pointer_abort_without_connection(world):
    """Without a read pointer the channel is not even opened; the message says how to
    create it, and that everything received until then stays unanswered."""
    world.new(11)
    balance = world.run()
    assert world.opened == 0 and world.sent == [] and world.ai.runs == 0
    assert balance.abort
    [line] = world.lines()
    assert line.startswith("[test] No progress mark")
    assert "vbkb test-read-pointer" in line and "unanswered" in line
    assert [r.levelname for r in world.caplog.records if r.name == watcher.__name__] == ["ERROR"]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"gaps": ("Geheimnis TELEGRAM_TOKEN fehlt in der Geheimnisdatei",)}, "TELEGRAM_TOKEN"),
        ({"list": ()}, "fehlt: test.whitelist"),
        ({"pattern": ["(offen"]}, "questions.citation_pattern[0]"),
    ],
)
def test_incomplete_setup_aborts_before_fetching(world, change, expected):
    """If a secret is missing (says the channel package), the list is empty or the
    quote pattern is invalid, the watcher aborts before fetching — nothing answered, remembered or
    advanced; the line names the channel and what is missing, in every run anew."""
    world.create()
    world.new(11)
    world.gaps = change.get("gaps", ())
    world.items = change.get("list", ITEMS)
    if "pattern" in change:
        world.a_places({"questions": {"citation_pattern": change["pattern"]}})
    for _ in range(2):
        balance = world.run()
        assert balance.abort and expected in balance.abort
    assert world.opened == 0 and world.read_pointer().mark == "10"
    lines = world.lines()
    assert len(lines) == 2 and all(z.startswith("[test] ") and expected in z for z in lines)


def test_fetching_fails_without_deadline(world, fake_clock):
    """If even fetching fails, the
    run ends before the first message — without deadline, without notice to anybody."""
    world.create()
    world.new(11)

    def fetch(mark):
        raise domain.Environment("Anmeldung am Posteingang abgelehnt")

    world.channel.fetch = fetch
    for _ in range(2):
        balance = world.run()
        fake_clock.further(hours=2)
    assert "Anmeldung am Posteingang abgelehnt" in balance.abort
    assert world.sent == [] and world.read_pointer().mark == "10"
    with world.book() as book:
        assert ledger.attempts(book, types=[TYPE]) == []


def test_two_channels_share_neither_read_pointer_nor_deadline(world, fake_clock):
    """Blockage file carries the channel name: read pointer, deadline and remembered answer apply
    per channel; two channels never affect each other."""
    world.create()
    world.new(11)
    world.ai.plan = [NOT_REACHABLE]
    world.run()
    fake_clock.further(minutes=DEADLINE_MIN + 1)
    world.name = "second"
    world.create("10")
    world.ai.plan = [NOT_REACHABLE]
    balance = world.run()
    assert balance.abort and world.sent == []
    assert world.read_pointer().mark == "10"
    world.name = CHANNEL
    assert world.read_pointer().mark == "10"


# --- Attachments -------------------------------------------------------------------------------


def test_attachments_go_to_the_package_that_accepts_them(world, tmp_path):
    """If a package offers `ANHAENGE`, it receives message, question and files of an authorized
    sender; its answer goes out like an answer, without its own question to the AI."""
    file = tmp_path / "vertrag.pdf"
    file.write_bytes(b"%PDF")
    seen = []

    def accept(job: watcher.AttachmentJob) -> str:
        seen.append(job)
        return "Abgelegt unter Projekte/1001/Verträge/vertrag.pdf"

    world.attachments = accept
    world.create()
    world.new(11, text=f"{CODE} zu 1001", attachments=(file,))
    world.new(12, text=f"{CODE} zu 1001", sender=FOREIGN, attachments=(file,))
    world.run()
    assert world.sent == [(BOSS, "Abgelegt unter Projekte/1001/Verträge/vertrag.pdf", "11")]
    [job] = seen
    assert (job.channel, job.identifier, job.text, job.files) == (
        CHANNEL,
        BOSS,
        "zu 1001",
        (file,),
    )
    assert job.message.mark == "11" and job.run
    assert world.ai.runs == 0


def test_without_accepting_package_attachments_are_silently_ignored(world, tmp_path):
    """Without a storage package: the files are ignored, the question is answered as usual."""
    world.create()
    world.new(11, attachments=(tmp_path / "bild.jpg",))
    world.run()
    assert world.sent == [(BOSS, "Antwort 1", "11")]


def test_intake_without_ai_waits_like_a_question(world):
    """If the AI is not reachable for the storage, the message waits until the deadline."""

    def accept(job):
        raise answer.AiNotReachable("KI nicht erreichbar: Reserve")

    world.attachments = accept
    world.create()
    world.new(11, attachments=(Path("a.pdf"),))
    balance = world.run()
    assert balance.abort and world.read_pointer().mark == "10"


@pytest.mark.parametrize(
    ("error", "deadline", "other", "text"),
    [
        (
            domain.Environment("Laufwerk Q: nicht erreichbar"),
            "deadline_drive_min",
            "deadline_ai_min",
            "questions.texts.drive_not_filed",
        ),
        (
            answer.AiNotReachable("KI nicht erreichbar: Reserve"),
            "deadline_ai_min",
            "deadline_drive_min",
            "questions.texts.ai_not_filed",
        ),
    ],
)
def test_intake_drive_and_ai_each_with_own_deadline_and_text(
    world, fake_clock, error, deadline, other, text
):
    """Drive and AI are told apart: each waits its own deadline, then its own fixed text; an own
    text of the company for unanswered questions does not apply to files."""

    def accept(job):
        raise error

    texts = {"not_answerable": "Geht gerade nicht."}
    world.a_places({"questions": {deadline: 10, other: 60, "texts": texts}})
    world.attachments = accept
    world.create()
    world.new(11, attachments=(Path("a.pdf"),))
    assert world.run().abort
    fake_clock.further(minutes=9)
    assert world.run().abort and world.sent == []
    fake_clock.further(minutes=2)
    world.run()
    assert world.sent == [(BOSS, DE[text], "11")]
    assert world.read_pointer().mark == "11"


def test_without_intake_a_question_with_files_keeps_the_question_texts(world, fake_clock):
    """Files, but storage switched off: only the question counts, also when the AI fails."""
    world.create()
    world.new(11, attachments=(Path("a.pdf"),))
    world.ai.plan = [NOT_REACHABLE, NOT_REACHABLE]
    world.run()
    fake_clock.further(minutes=DEADLINE_MIN + 1)
    world.run()
    assert world.sent == [(BOSS, DE[questions.NOT_ANSWERABLE], "11")]


def test_inquiry_names_the_ai_as_not_reachable(world):
    """`inquiry` has its own error for the AI, so that a drive can be told apart from it."""
    with pytest.raises(answer.AiNotReachable):
        answer.inquiry(world.round(), None, "job")


def test_intake_with_failed_ai_session_gives_notice(world):
    """If the AI session of the storage fails at this message, the sender learns it at once."""

    def accept(job):
        raise domain.UnitError("AI answer failed: broken")

    world.attachments = accept
    world.create()
    world.new(11, attachments=(Path("a.pdf"),))
    world.run()
    assert world.sent == [(BOSS, DE["questions.texts.ai_not_filed"], "11")]
    assert world.read_pointer().mark == "11"
    assert world.line_with("ABANDONED") == ["[test] ABANDONED mark=11 reason=ai_failed"]


# --- Create read pointer (path comes from the command-line argument) ----------------------------


def test_create_jumps_to_the_newest_message(world):
    """Read pointer of the channel from `Access.channel` on the newest mark with time;
    everything up to then stays unanswered."""
    world.new(76)
    world.new(77)
    with world.book() as book:
        pointer = watcher.create_read_pointer(world.access(), book)
    assert pointer == state.ReadPointer(mark="77", time="2026-12-12T07:17:00")
    assert world.read_pointer() == pointer
    world.run()
    assert world.sent == []


def test_create_with_empty_inbox_takes_the_initial_mark(world):
    """A new channel without a message → the initial mark of the channel ("0"), never empty;
    every later message counts as new."""
    with world.book() as book:
        assert watcher.create_read_pointer(world.access(), book).mark == "0"
    world.new(1)
    world.run()
    assert [g[2] for g in world.sent] == ["1"]


def test_existing_read_pointer_is_only_recreated_with_new(world):
    """An existing read pointer is recreated only explicitly (`--new`);
    otherwise it stays, and the channel is not opened."""
    world.create("10")
    world.new(12)
    with world.book() as book:
        assert watcher.create_read_pointer(world.access(), book) is None
        assert world.opened == 0
        assert watcher.create_read_pointer(world.access(), book, new=True).mark == "12"
    assert world.read_pointer().mark == "12"


def test_create_only_with_complete_setup(world):
    """Created only for a completely set-up channel; otherwise the message saying
    what is missing, and nothing written."""
    world.items = ()
    with world.book() as book:
        with pytest.raises(watcher.Incomplete, match="test.whitelist"):
            watcher.create_read_pointer(world.access(), book)
    assert world.read_pointer() is None and world.opened == 0


# --- As a service (a real blockage is passed through) --------------------------------------------


def _test_addon() -> types.ModuleType:
    """A channel package `probe` that only registers package type and table and needs
    `questions`."""
    module = types.ModuleType("vbkb.addons.test")
    module.NEED = (questions.ADDON,)
    module.ADDON_TYPES = (TYPE,)
    module.TABLES = (TABLE,)
    return module


@pytest.fixture
def daemon_world(world):
    world.a_places({"features": {"addons": [questions.ADDON, CHANNEL]}})
    built = []

    def access(round_, secrets_file):
        built.append((round_.value(questions.DEADLINE_AI), secrets_file))
        return world.access()

    world.built = built
    world.access_build = access
    with addon_example.mounted(_test_addon(), name=CHANNEL):
        yield world


def test_work_reads_the_config_and_wires_deadline_and_state(daemon_world, fake_clock):
    """A real blockage is passed through: the run as a service reads the config like a round
    (deadline from `questions.deadline_ai_min`), opens the ledger with package type and table
    of the channel package and takes the AI from the config (here none → not reachable)."""
    daemon_world.a_places({"questions": {"deadline_ai_min": 5}})
    daemon_world.create()
    daemon_world.new(11)
    first = watcher.tasks(CHANNEL, daemon_world.access_build, daemon_world.locations.config)
    assert "AI not reachable" in first.abort
    assert [deadline for deadline, _ in daemon_world.built] == [5]
    fake_clock.further(minutes=6)
    secondary = watcher.tasks(CHANNEL, daemon_world.access_build, daemon_world.locations.config)
    assert secondary.abandon == 1
    assert daemon_world.sent == [(BOSS, DE[questions.NOT_ANSWERABLE], "11")]


def test_switched_off_package_has_no_pass(daemon_world, caplog):
    """If the channel package is not in `features.addons`, it is off — no pass, nothing opened,
    nothing written, only one line."""
    daemon_world.a_places({"features": {"addons": [questions.ADDON]}})
    daemon_world.new(11)
    assert watcher.tasks(CHANNEL, daemon_world.access_build, daemon_world.locations.config) is None
    assert daemon_world.built == [] and daemon_world.opened == 0
    [line] = daemon_world.lines()
    assert "test" in line and "features.addons" in line


def test_unreadable_config_means_no_pass(daemon_world):
    daemon_world.locations.config_raw("{broken")
    assert watcher.tasks(CHANNEL, daemon_world.access_build, daemon_world.locations.config) is None
    assert daemon_world.built == [] and daemon_world.lines()


def test_only_one_watcher_per_channel(daemon_world, monkeypatch, tmp_path):
    """If a run holds the lock of the service, a second one does not open the channel and
    reports "already running"; after the first ends, the lock is free and the run goes."""
    lock_path = tmp_path / "running" / "test.lock"
    log_file = tmp_path / "_test.log"
    monkeypatch.setenv(daemon_run.LOCK_VARIABLE, str(lock_path))
    monkeypatch.setenv(log.LOG_FILE_VARIABLE, str(log_file))
    daemon_world.create()
    daemon_world.new(11)
    lock = locks.take(lock_path)
    try:
        assert watcher.run(CHANNEL, daemon_world.access_build, daemon_world.locations.config) == 0
    finally:
        locks.release(lock)
    assert daemon_world.opened == 0
    assert "already running" in log_file.read_text(encoding="utf-8")
    assert watcher.run(CHANNEL, daemon_world.access_build, daemon_world.locations.config) == 0
    assert daemon_world.opened == 1


def test_unexpected_error_in_the_service_aborts_the_work(daemon_world, monkeypatch, tmp_path):
    """As a service: the error is in the service log with traceback, return 1, "Ende" follows
    (core helper); nothing advanced."""
    log_file = tmp_path / "_test.log"
    monkeypatch.setenv(log.LOG_FILE_VARIABLE, str(log_file))
    daemon_world.create()
    daemon_world.new(11, text=b"%PDF")
    assert watcher.run(CHANNEL, daemon_world.access_build, daemon_world.locations.config) == 1
    text = log_file.read_text(encoding="utf-8")
    assert "TypeError" in text and text.rstrip().endswith(daemon_run.END)
    assert daemon_world.read_pointer().mark == "10"


# --- Shape --------------------------------------------------------------------------------------


def test_incoming_is_a_message_of_the_interface():
    """The channel delivers `Incoming` (a `channel.Message` with type, name, reason, attachments); a
    plain `Message` is a text message."""
    incoming = watcher.Incoming(mark="1", sender=" 4711 ", text="x", name="@kurt")
    assert isinstance(incoming, channel.Message)
    assert (incoming.sender, incoming.type, incoming.attachments) == ("4711", watcher.Type.TEXT, ())
    with pytest.raises(dataclasses.FrozenInstanceError):
        incoming.type = watcher.Type.LANGUAGE


def test_plain_message_counts_as_text(world):
    world.create()
    world.channel.incoming.append(channel.Message(mark="11", sender=BOSS, text=QUESTION))
    world.run()
    assert world.sent == [(BOSS, "Antwort 1", "11")]


# --- Put a file from a channel down safely -----------------------------------------------------


@pytest.mark.parametrize(
    ("name", "secure"),
    [
        ("..\\..\\boese.pdf", "boese.pdf"),
        ("ordner/plan.pdf", "plan.pdf"),
        ('a:b*c?d"e<f>g|h.pdf', "a_b_c_d_e_f_g_h.pdf"),
        ("zeile\nneu\x7f.pdf", "zeile_neu_.pdf"),
        ("ende.pdf. . ", "ende.pdf"),
        ("..", "file"),
        ("", "file"),
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
    ],
)
def test_secure_name(name, secure):
    assert watcher.secure_name(name) == secure


@pytest.mark.parametrize(
    ("name", "extension"),
    [("a" * 300 + ".pdf", ".pdf"), ("\U0001f600" * 200 + ".docx", ".docx"), ("b" * 300, "")],
)
def test_secure_name_shortens_too_long_names_keeping_the_extension(tmp_path, name, extension):
    """An attachment name over 255 characters does not stop the channel; the name is shortened, the
    extension stays, and the file can be put down."""
    secure = watcher.secure_name(name)
    assert len(secure.encode("utf-8")) <= watcher.LONGEST_NAME_BYTES
    assert secure.endswith(extension) and len(secure) > len(extension)
    file = watcher.file_put(tmp_path, "11:555:9", 1, name, b"content")
    assert file.read_bytes() == b"content" and file.name == secure


@pytest.mark.parametrize(
    ("name", "extension"),
    [("\U0001f600" * 150 + ".docx", ".docx"), ("ä" * 150 + ".pdf", ".pdf"), ("a" * 300, "")],
)
def test_secure_name_at_most_255_bytes(tmp_path, name, extension):
    """A mail attachment with emojis or umlauts in its name is stored under a name of at most
    `LONGEST_NAME_BYTES` bytes UTF-8 (a name part may have 255 under Linux), the stem cut at a
    character boundary, the extension kept — no `OSError` 36 (name too long)."""
    secure = watcher.secure_name(name)
    data = secure.encode("utf-8")
    assert watcher.LONGEST_NAME_BYTES <= 200
    assert len(data) <= watcher.LONGEST_NAME_BYTES
    assert data.decode("utf-8") == secure
    assert secure.endswith(extension) and len(secure) > len(extension)
    assert name.startswith(secure[: len(secure) - len(extension)])
    file = watcher.file_put(tmp_path, "11:555:9", 1, name, b"content")
    assert file.read_bytes() == b"content" and file.name == secure


def test_secure_name_replaces_a_single_surrogate():
    """A single surrogate (such as from an undecodable header) has no UTF-8: it becomes `_`."""
    secure = watcher.secure_name("plan\udcfc.pdf")
    assert secure == "plan_.pdf" and secure.encode("utf-8")


def test_file_put_keeps_names_differing_only_in_case(tmp_path):
    """`Akte.pdf` next to `akte.pdf`: both are kept, under their own spelling."""
    upper = watcher.file_put(tmp_path, "11:555:9", 1, "Akte.pdf", b"upper")
    lower = watcher.file_put(tmp_path, "11:555:9", 2, "akte.pdf", b"lower")
    assert (upper.name, lower.name) == ("Akte.pdf", "akte.pdf")
    assert (upper.read_bytes(), lower.read_bytes()) == (b"upper", b"lower")


def test_file_put_per_message_and_number_without_overwriting(tmp_path):
    one = watcher.file_put(tmp_path, "11:555:9", 1, "scan.pdf", b"one")
    two = watcher.file_put(tmp_path, "11:555:9", 2, "scan.pdf", b"two")
    assert (one.read_bytes(), two.read_bytes()) == (b"one", b"two")
    assert one.parent.parent == two.parent.parent == tmp_path and one.parent != two.parent
    with pytest.raises(FileExistsError):
        watcher.file_put(tmp_path, "11:555:9", 1, "anders.pdf", b"three")


# --- Awake ------------------------------------------------------------------------------------


class Holds:
    """Replacement for `processes.awake_held`: records the outermost take and release."""

    def __init__(self) -> None:
        self.depth = 0
        self.events: list[str] = []

    @contextmanager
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


@pytest.fixture
def holds(monkeypatch) -> Holds:
    recorded = Holds()
    monkeypatch.setattr(processes, "awake_held", recorded.held)
    return recorded


def _depth_seen(world, holds: Holds) -> dict[str, list[int]]:
    """The depth of the hold at every fetch, AI start and send of the stand-ins."""
    seen: dict[str, list[int]] = {"fetch": [], "ai": [], "send": []}
    for name, owner, attribute in (
        ("fetch", world.channel, "fetch"),
        ("ai", world.ai, "_launch"),
        ("send", world.channel, "_send"),
    ):
        real = getattr(owner, attribute)

        def recorded(*arguments, real=real, name=name):
            seen[name].append(holds.depth)
            return real(*arguments)

        setattr(owner, attribute, recorded)
    return seen


def test_messages_are_answered_held_fetching_is_not(world, holds):
    """Fetched messages are worked off with the machine held awake (AI and sending); fetching
    itself is not held. One place for every channel: the watcher names none."""
    world.create()
    world.new(11)
    world.new(12, sender=SECONDARY)
    seen = _depth_seen(world, holds)

    balance = world.run()

    assert balance.answered == 2
    assert seen == {"fetch": [0], "ai": [1, 1], "send": [1, 1]}
    assert holds.events == ["take", "release"]


def test_empty_inbox_is_not_held(world, holds):
    """Nothing fetched: the machine is not held awake."""
    world.create("10")
    assert world.run().seen == 0
    assert holds.events == []


def test_hold_is_released_when_the_run_stops_with_an_error(world, holds):
    """An unexpected error ends the run; the hold is released."""
    world.create()
    world.new(11, text=b"%PDF-1.7")
    with pytest.raises(TypeError):
        world.run()
    assert holds.events == ["take", "release"]
    assert holds.depth == 0
