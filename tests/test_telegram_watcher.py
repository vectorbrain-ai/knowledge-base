"""Add-on `telegram` with the watcher: one pass against the Telegram stand-in and
the test connector — never the real Telegram, never `claude`, never a real language model.

Cases that only show with the real channel: reply to 4711, memo list, speech recognition
missing (deadline 0), numbers new after a rest, bot blocked, long reply, unusable messages,
"Verstanden" and notices, and the daemon as a process of its own.
"""

import json
import logging
import os
import subprocess
import sys
from datetime import datetime, timedelta

import pytest

from tests import connector_example
from tests.environment import fake_clock
from tests.environment.telegram_replace import KEY
from tests.environment.telegram_world import BOSS, FOREIGN, SECONDARY, T0, TelegramWorld
from vbkb.addons import telegram as addon
from vbkb.addons.questions import state, watcher
from vbkb.addons.telegram import channel
from vbkb.base import clock, log, processes
from vbkb.flows import daemon_run
from vbkb.storage import ledger

ANSWER = "4711 läuft, Abnahme am Freitag."
WEEK = 7 * 24 * 3600


@pytest.fixture
def world(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=watcher.__name__)
    caplog.set_level(logging.INFO, logger=channel.__name__)
    world = TelegramWorld.create(tmp_path, monkeypatch)
    world.a_places(
        {
            "ai": {"connector": connector_example.NAME},
            connector_example.ADDON: {
                "answer": json.dumps({"text": ANSWER, "files": []}, ensure_ascii=False)
            },
        }
    )
    with connector_example.mounted():
        yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


def _ledger(world: TelegramWorld) -> ledger.Ledger:
    return ledger.open_ledger(
        world.locations.log_folder, addons=addon.ADDON_TYPES, tables=addon.TABLES
    )


def _create(world: TelegramWorld, mark: str) -> None:
    state.read_pointer_set(_ledger(world), addon.TABLES[0], mark)


def _read_pointer(world: TelegramWorld) -> str | None:
    pointer = state.read_pointer(_ledger(world), addon.TABLES[0])
    return pointer.mark if pointer else None


def _cycle(world: TelegramWorld) -> watcher.Balance:
    return watcher.tasks(addon.ADDON, channel.access, world.locations.config)


def _lines(caplog, part: str = "") -> list[str]:
    names = {watcher.__name__, channel.__name__}
    return [r.getMessage() for r in caplog.records if r.name in names and part in r.getMessage()]


def _detector(text: str):
    def detect(data: bytes) -> str:
        return text

    return detect


def test_text_question_is_answered_the_rest_stays_silent(world, caplog):
    """4711 asks "Stand 4711?" → reply to 4711; group, edited and a stranger silent;
    the read pointer stands on the last message. The stranger is noted. The photo with
    a caption is a message with an attachment: without `mobile_upload`
    the attachment is skipped and the caption is answered like a question."""
    _create(world, "0:")
    world.telegram.text("Stand 4711?", date=T0, number=1)
    world.telegram.group("Stand?", date=T0 + 1)
    world.telegram.photo(date=T0 + 2, signature="Stand?", content=b"JPEG")
    world.telegram.edit("Stand?", date=T0 + 3)
    world.telegram.text("hello", from_=FOREIGN, name="foreign", date=T0 + 4)
    balance = _cycle(world)
    assert (balance.seen, balance.answered, balance.quiet, balance.abort) == (5, 2, 3, "")
    assert world.telegram.sent == [(str(BOSS), ANSWER)] * 2
    assert _read_pointer(world) == f"5:{T0 + 4}"
    assert len(_lines(caplog, "reason=latch")) == 3
    (foreign,) = state.unknown(world.locations.log_folder, "telegram")
    assert (foreign.identifier, foreign.name) == (str(FOREIGN), "@foreign")
    # The next run confirms what is done and sees nothing new.
    assert _cycle(world).seen == 0 and world.telegram.numbers == []


def test_file_with_mobile_upload_lands_in_the_file_store(world):
    """A document "bitte zu 1001 ablegen" goes via the temp folder to `mobile_upload`; the
    file lies in the file store, the reply names the full path."""
    world.a_places(
        {
            "features": {"addons": ["questions", "telegram", "mobile_upload"]},
            connector_example.ADDON: {"answer": json.dumps({"target": "1001/Verträge"})},
        }
    )
    folder = world.locations.volume("Projekt") / "1001" / "Verträge"
    folder.mkdir(parents=True)
    _create(world, "0:")
    world.telegram.document(b"%PDF-1.4 Vertrag", signature="bitte zu 1001 ablegen", date=T0)
    balance = _cycle(world)
    assert (balance.seen, balance.answered, balance.abort) == (1, 1, "")
    target = folder / "vertrag.pdf"
    assert target.read_bytes() == b"%PDF-1.4 Vertrag"
    ((chat, text),) = world.telegram.sent
    assert chat == str(BOSS) and str(target) in text


def test_memo_list_counts_up_unknown_ones_not_known_ones(world):
    """A stranger writes twice (name the first time), an authorized sender once — only the
    stranger is in the memo list, with count 2; none of the strangers gets a reply."""
    _create(world, "0:")
    world.telegram.text("hello", from_=FOREIGN, name="foreign", date=T0)
    world.telegram.text("noch mal", from_=FOREIGN, name="foreign", date=T0 + 1)
    world.telegram.text("Stand?", from_=SECONDARY, name="secondary", date=T0 + 2)
    _cycle(world)
    (foreign,) = state.unknown(world.locations.log_folder, "telegram")
    assert (foreign.identifier, foreign.count) == (str(FOREIGN), 2)
    assert [target for target, _ in world.telegram.sent] == [str(SECONDARY)]


def test_long_reply_goes_in_pieces(world):
    """Over 4096 characters → several messages, together the reply."""
    long = "".join(f"Zeile {i}: " + "z" * 60 + "\n" for i in range(100)).strip()
    world.a_places({connector_example.ADDON: {"answer": json.dumps({"text": long, "files": []})}})
    _create(world, "0:")
    world.telegram.text("Stand?", date=T0)
    assert _cycle(world).answered == 1
    parts = world.telegram.sent_to(str(BOSS))
    assert len(parts) > 1 and "".join(parts) == long


def test_voice_message_with_understood(world, monkeypatch):
    """Recognized → "Verstanden: „…““ before the reply."""
    monkeypatch.setattr(channel, "detector", lambda round_: _detector("Stand bei 4711"))
    _create(world, "0:")
    world.telegram.language(date=T0)
    assert _cycle(world).answered == 1
    ((target, text),) = world.telegram.sent
    assert (
        target == str(BOSS) and text.startswith("Verstanden: „Stand bei 4711“") and ANSWER in text
    )


def test_notices_on_the_voice_message(world, monkeypatch):
    """Too long, nothing understood, not retrievable — each the fixed notice,
    without AI."""
    monkeypatch.setattr(channel, "detector", lambda round_: _detector("  "))
    _create(world, "0:")
    world.telegram.language(duration=41, date=T0)
    world.telegram.language(date=T0 + 1)
    number = world.telegram.language(date=T0 + 2)
    world.telegram.file_status[f"stimme-{number}"] = 404
    balance = _cycle(world)
    assert (balance.abandon, balance.answered) == (3, 0)
    texts = world.telegram.sent_to(str(BOSS))
    assert [t.split()[1] for t in texts] == ["Sprachnachricht", "Ihrer", "Nachricht"]
    assert "zu lang" in texts[0] and "nichts zu verstehen" in texts[1] and "abrufen" in texts[2]


def test_without_speech_recognition_waits_until_the_deadline(world, caplog, monkeypatch):
    """Question one, voice message, question two; speech recognition missing. Run 1: one
    answered, then it waits; after the deadline (clock set) run 2: "nicht beantwortbar", then
    question two — three messages to the sender in all."""
    posed = fake_clock.FakeClock(datetime(2026, 12, 12, 9, 0))
    posed.insert(monkeypatch, clock)
    world.a_places({"questions": {"deadline_blockade_min": 1}})
    _create(world, "0:")
    world.telegram.text("Frage eins", date=T0)
    world.telegram.language(date=T0 + 1)
    world.telegram.text("Frage zwei", date=T0 + 2)
    first = _cycle(world)
    assert first.answered == 1 and "Run ends at mark=2" in first.abort
    assert "SpeechRecognitionMissing" in first.abort
    assert _read_pointer(world) == f"1:{T0}"
    posed.before_places(timedelta(minutes=2))
    secondary = _cycle(world)
    assert (secondary.abandon, secondary.answered) == (1, 1)
    texts = world.telegram.sent_to(str(BOSS))
    assert len(texts) == 3 and texts[1] == "Ihre Frage konnte nicht beantwortet werden."
    assert len(_lines(caplog, "reason=deadline_expire")) == 1


def test_numbers_begun_anew_after_rest(world, caplog):
    """Read pointer at 900 from the first day, a week later 305 and 306 — each answered exactly
    once, the read pointers carry the new numbers with send time, log `READ_POINTER`."""
    _create(world, f"900:{T0}")
    world.telegram.new_begin(305)
    world.telegram.text("erste neue", date=T0 + WEEK)
    world.telegram.text("zweite neue", date=T0 + WEEK + 60)
    assert _cycle(world).answered == 2
    assert _read_pointer(world) == f"306:{T0 + WEEK + 60}"
    assert _cycle(world).answered == 0
    assert len(world.telegram.sent) == 2
    assert len(_lines(caplog, "READ POINTER")) == 1


def test_bot_blocked_is_skipped(world, caplog):
    """403 on sending → skipped, without notice; go on."""
    _create(world, "0:")
    world.telegram.text("Stand?", date=T0)
    world.telegram.text("Stand?", from_=SECONDARY, name="secondary", date=T0 + 1)
    world.telegram.send_status[str(BOSS)] = 403
    balance = _cycle(world)
    assert (balance.skipped, balance.answered) == (1, 1)
    assert _read_pointer(world) == f"2:{T0 + 1}"
    assert "HTTP 403" in _lines(caplog, "SKIPPED")[0]


def test_fault_on_sending_waits_and_sends_the_noted_reply(world, caplog):
    """429 → the message waits; the next run sends the noted reply without an AI run."""
    _create(world, "0:")
    world.telegram.text("Stand?", date=T0)
    world.telegram.send_status[str(BOSS)] = 429
    assert "Run ends at mark=1" in _cycle(world).abort
    del world.telegram.send_status[str(BOSS)]
    assert _cycle(world).answered == 1
    assert _lines(caplog, "REMEMBERED") == [f"[telegram] REMEMBERED mark=1:{T0}"]


def test_fetch_rejected_ends_without_deadline(world):
    """Key rejected (401) or bot blocked (403) on fetching → environment, the run
    ends before the first message; the key appears nowhere."""
    _create(world, "0:")
    world.telegram.text("Stand?", date=T0)
    for status in (401, 403):
        world.telegram.fetch_status = status
        balance = _cycle(world)
        assert "Fetch failed" in balance.abort and f"HTTP {status}" in balance.abort
        assert KEY not in balance.abort
    assert world.telegram.sent == [] and _read_pointer(world) == "0:"


def test_daemon_as_process_without_read_pointer(world):
    """The daemon (`python -m vbkb.addons.telegram.daemon`) holds the lock of the service and writes
    into `_channel_telegram.log` — here "No progress mark" together with the command, then "End".
    Without a read pointer it does not ask Telegram (no network in the test)."""
    world.a_places({"ai": {"connector": ""}})
    (daemon,) = addon.daemons(world.locations.work_dir)
    log_file = world.locations.log_folder / f"_{daemon.name}.log"
    environment = {
        **os.environ,
        log.LOG_FILE_VARIABLE: str(log_file),
        daemon_run.LOCK_VARIABLE: str(daemon.lock),
        daemon_run.CONFIG_VARIABLE: str(world.locations.config),
    }
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", daemon.module],
        cwd=processes.code_folder(),
        env=environment,
        capture_output=True,
        timeout=120,
    )
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    text = log_file.read_text(encoding="utf-8")
    assert "[telegram] No progress mark" in text and "vbkb telegram-read-pointer" in text
    assert text.rstrip().endswith(": End")
    assert KEY not in text
