"""Addon `questions`, sending originals: check paths from `files` of the answer without AI and
attach them only to the checked ID.

One pass of the watcher with a channel replacement, the test connector (never `claude`) and a
file store in the test folder (volumes `Projekte` and `Angebote` from
`tests.environment.locations`).
Checked: one, several, no hit; choice „2“ within and after the deadline; path outside,
absolute, with `..`; too large; daily upper limit; sending off; sending only to the list.
"""

import dataclasses
import io
import json
import logging
import shutil
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import channel, send, state, watcher
from vbkb.base import checksum, clock
from vbkb.config import settings
from vbkb.storage import ledger

CHANNEL = "test"
BOSS = "4711"
SECONDARY = "4712"
ITEMS = ({"identifier": BOSS, "name": "Chef"}, {"identifier": SECONDARY, "name": "Zweite"})
BEGINNING = datetime(2026, 12, 12, 8, 0, 0)
FILE_TIME = datetime(2026, 11, 3, 9, 30, 0)
CASE = "1001_Halle"
CONTRACT = f"{CASE}/Verträge/vertrag.pdf"
DRAFT = f"{CASE}/Verträge/vertrag_entwurf.pdf"
CONTENT = b"%PDF-1.4 unterschriebener Vertrag"


# --- Environment ------------------------------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.now = BEGINNING

    def __call__(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return (self.now - BEGINNING).total_seconds()

    def further(self, **duration: float) -> None:
        self.now += timedelta(**duration)


class ReplaceChannel(channel.Channel):
    """A channel without network that can send files; `fault` makes every send fail."""

    def __init__(self, items) -> None:
        super().__init__(items)
        self.incoming: list[channel.Message] = []
        self.sent: list[tuple[str, str, tuple[channel.Attachment, ...]]] = []
        self.fault: Exception | None = None

    def fetch(self, mark):
        return [n for n in self.incoming if int(n.mark) > int(mark)]

    def newest_mark(self):
        return (self.incoming[-1].mark, "") if self.incoming else ("0", "")

    def _send(self, target, text, reference):
        self._send_with_attachment(target, text, reference, ())

    def _send_with_attachment(self, target, text, reference, attachments):
        if self.fault is not None:
            raise self.fault
        self.sent.append((target, text, attachments))


class World:
    def __init__(self, locations: test_locations.Locations, fake_clock: FakeClock, caplog) -> None:
        self.locations = locations
        self.fake_clock = fake_clock
        self.caplog = caplog
        self.channel = ReplaceChannel(ITEMS)
        self.attachment_mb: int | None = 20
        self.ai_runs = 0
        self.ai_plan: list[str] = []
        self.mark = 10

    # File store
    def file(self, rel_path: str, content: bytes = CONTENT, kind: str = "Projekt") -> Path:
        path = self.locations.volume(kind) / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        test_locations.time_set(path, FILE_TIME)
        return path

    # Inbox and AI
    def question(self, text: str = "Schick mir den Vertrag von 1001", sender: str = BOSS) -> None:
        self.mark += 1
        self.channel.incoming.append(
            watcher.Incoming(mark=str(self.mark), sender=sender, text=text)
        )

    def ai(self, text: str, *files: str) -> None:
        lines = ["=== files", *(f"file: {file}" for file in files)] if files else []
        self.ai_plan.append("\n".join([*lines, "=== answer", text, "=== end"]))

    def _launch(self, round_, job):
        self.ai_runs += 1
        return domain.AiAnswer(text=self.ai_plan.pop(0) if self.ai_plan else "Antwort")

    # Config, ledger
    def a_places(self, change: dict) -> None:
        self.locations.config_change(change)

    def round(self):
        return settings.for_round(
            settings.start(self.locations.config),
            addons=questions.SETTINGS + connector_example.SETTINGS,
        )

    @contextmanager
    def book(self):
        open_ = ledger.open_ledger(
            self.locations.log_folder,
            addons=[state.message_type(CHANNEL)],
            tables=[state.read_pointer_table(CHANNEL), *questions.TABLES],
        )
        try:
            yield open_
        finally:
            ledger.close(open_)

    def dispatch(self) -> list[dict[str, str | None]]:
        with self.book() as book:
            return [dict(z.values) for z in ledger.addon_lines(book, questions.DISPATCH)]

    # Watcher
    @contextmanager
    def _open(self):
        yield self.channel

    def run(self) -> watcher.Balance:
        access = watcher.Access(
            channel=CHANNEL,
            items=ITEMS,
            open=self._open,
            attachment_mb=self.attachment_mb,
        )
        connector = dataclasses.replace(connector_example.CONNECTOR, launch=self._launch)
        with self.book() as book:
            if state.read_pointer(book, state.read_pointer_table(CHANNEL)) is None:
                state.read_pointer_set(book, state.read_pointer_table(CHANNEL), "10")
            context = watcher.Context(round=self.round(), book=book, connector=connector)
            return watcher.cycle(access, context)

    # Observing
    @property
    def sent(self):
        return self.channel.sent

    def last(self) -> tuple[str, str, tuple[channel.Attachment, ...]]:
        return self.channel.sent[-1]

    def lines(self, part: str = "") -> list[str]:
        names = {watcher.__name__, send.__name__}
        return [
            r.getMessage()
            for r in self.caplog.records
            if r.name in names and part in r.getMessage()
        ]


@pytest.fixture
def fake_clock(monkeypatch):
    posed = FakeClock()
    monkeypatch.setattr(clock, "now", posed)
    monkeypatch.setattr(clock, "monotonic", posed.monotonic)
    return posed


@pytest.fixture
def world(tmp_path, fake_clock, caplog):
    caplog.set_level(logging.INFO, logger=watcher.__name__)
    caplog.set_level(logging.INFO, logger=send.__name__)
    reason = {"ai": {"connector": ""}, "features": {"addons": [questions.ADDON]}}
    locations = test_locations.fresh_locations(tmp_path / "world", config=reason, example=False)
    yield World(locations, fake_clock, caplog)
    ledger.close(ledger.open_ledger(locations.log_folder))


# --- One hit ----------------------------------------------------------------------------------


def test_one_hit_is_attached_with_case_name_and_date(world):
    """Exactly one safe hit → attach; the text names case, file name and date, so that a
    wrongly heard number is noticed at once. The send is recorded in `questions_dispatch` and in
    the log of the service."""
    path = world.file(CONTRACT)
    world.question()
    world.ai("Hier der Vertrag.", CONTRACT)
    balance = world.run()
    assert balance.answered == 1
    target, text, attachments = world.last()
    assert target == BOSS
    assert attachments == (channel.Attachment(name="vertrag.pdf", content=CONTENT),)
    assert text.startswith("Hier der Vertrag.\n\nAnbei: vertrag.pdf vom 03.11.2026 — ")
    assert f"Projekt {CASE}" in text and str(path.parent) in text
    [line] = world.dispatch()
    assert line == {
        "channel": CHANNEL,
        "identifier": BOSS,
        "path": str(path),
        "checksum": checksum.from_bytes(CONTENT),
        "time": clock.time_fact(BEGINNING),
    }
    [log] = world.lines("SENT")
    assert f"identifier={BOSS}" in log and str(path) in log


def test_english_hit_and_no_hit_texts_in_english(world):
    """With language `en`: notice, date as ISO day and reason in English."""
    world.a_places({"language": "en"})
    world.file(CONTRACT)
    world.question()
    world.ai("Here is the contract.", CONTRACT)
    world.run()
    _, text, _ = world.last()
    assert text.startswith("Here is the contract.\n\nAttached: vertrag.pdf from 2026-11-03 — ")
    world.question()
    world.ai("Not here:", "gibt/es/nicht.pdf")
    world.run()
    _, text, attachments = world.last()
    assert attachments == ()
    assert "No matching file found, nothing attached." in text
    assert "- gibt/es/nicht.pdf: does not exist" in text


def test_answer_with_only_a_file_has_only_the_notice(world):
    """Empty text with a file is not empty: the file goes with the sentence „Anbei …“."""
    world.file(CONTRACT)
    world.question()
    world.ai("", CONTRACT)
    world.run()
    _, text, attachments = world.last()
    assert text.startswith("Anbei: vertrag.pdf") and len(attachments) == 1


def test_path_with_backslash_and_from_the_volume_root(world):
    """The AI may write `\\`, and „root of the file store“ may be the root of the volume
    or of the share (as with the references of the web page): both find the same file."""
    path = world.file(CONTRACT)
    starting_at_root = path.relative_to(Path(path.anchor)).as_posix()
    for rel_path in (CONTRACT.replace("/", "\\"), starting_at_root):
        world.question()
        world.ai("", rel_path)
    world.run()
    assert [len(a) for _, _, a in world.sent] == [1, 1]


# --- Several hits and choice --------------------------------------------------------------------


def _several(world) -> tuple[Path, Path]:
    draft = world.file(DRAFT, b"Entwurf")
    contract = world.file(CONTRACT)
    world.question()
    world.ai("Es gibt zwei Fassungen.", DRAFT, CONTRACT)
    world.run()
    return draft, contract


def test_several_hits_nothing_sent_numbered_list(world):
    """Several hits (draft and signed version) → send nothing, numbered list
    with name, date and folder; remembered per channel and ID."""
    draft, contract = _several(world)
    target, text, attachments = world.last()
    assert target == BOSS and attachments == ()
    assert "1. vertrag_entwurf.pdf — 03.11.2026 — " + str(draft.parent) in text
    assert "2. vertrag.pdf — 03.11.2026 — " + str(contract.parent) in text
    assert "30 Minuten" in text
    assert state.selection(world.locations.log_folder, CHANNEL, BOSS, 30) == (
        str(draft),
        str(contract),
    )
    assert world.dispatch() == []
    assert world.lines("SELECTION") == [f"[{CHANNEL}] SELECTION identifier={BOSS} hits=2"]


def test_choice_two_within_the_deadline_sends_the_file_without_ai(world):
    _, contract = _several(world)
    world.fake_clock.further(minutes=29)
    world.question(" 2 ")
    world.run()
    assert world.ai_runs == 1
    _, text, attachments = world.last()
    assert attachments == (channel.Attachment(name="vertrag.pdf", content=CONTENT),)
    assert text.startswith("Anbei: vertrag.pdf vom 03.11.2026")
    assert [z["path"] for z in world.dispatch()] == [str(contract)]


@pytest.mark.parametrize(
    "answer",
    ["2 Von meinem iPhone gesendet", "2. Von: Chef Gesendet: Montag", "2\tMit freundlichen Grüßen"],
)
def test_choice_number_at_the_start_with_signature_sends_the_file(world, answer):
    """The number at the start counts, whatever the mail program appends."""
    _, contract = _several(world)
    world.question(answer)
    world.run()
    assert world.ai_runs == 1
    assert [z["path"] for z in world.dispatch()] == [str(contract)]


@pytest.mark.parametrize("answer", ["2,5 m Bewehrung?", "2026 Rechnungen", "2x Plan"])
def test_number_that_is_not_a_choice_goes_to_the_ai(world, answer):
    _several(world)
    world.question(answer)
    world.run()
    assert world.ai_runs == 2


def test_choice_after_the_deadline_goes_to_the_ai(world):
    _several(world)
    world.fake_clock.further(minutes=31)
    world.question("2")
    world.ai("Was meinst du mit 2?")
    world.run()
    assert world.ai_runs == 2
    assert world.last() == (BOSS, "Was meinst du mit 2?", ())


def test_choice_applies_only_to_the_own_id_and_the_list(world):
    """Another ID or a number that is not in the list is a question."""
    _several(world)
    world.question("2", sender=SECONDARY)
    world.question("3")
    world.run()
    assert world.ai_runs == 3
    assert all(attachments == () for _, _, attachments in world.sent)


def test_choice_of_a_meanwhile_removed_file_says_so(world):
    _, contract = _several(world)
    contract.unlink()
    world.question("2")
    world.run()
    _, text, attachments = world.last()
    assert attachments == () and "Keine passende Datei" in text and "nicht vorhanden" in text


# --- No hit, unsafe paths, size -----------------------------------------------------------------


def test_no_hit_says_where_it_was_searched(world):
    world.question()
    world.ai("Den Vertrag finde ich hier:", CONTRACT)
    world.run()
    _, text, attachments = world.last()
    assert attachments == ()
    assert text.startswith("Den Vertrag finde ich hier:\n\nKeine passende Datei gefunden")
    assert str(world.locations.volume("Projekt")) in text
    assert str(world.locations.volume("Angebot")) in text
    assert f"- {CONTRACT}: nicht vorhanden" in text
    [info] = [r for r in world.caplog.records if "PATH REFUSED" in r.getMessage()]
    assert info.levelno == logging.INFO and info.getMessage().endswith(": missing")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("  ", ("", "empty")),
        ("/etc/passwd", ("", "absolute")),
        ("C:geheim.pdf", ("", "outside")),
        ("a/../b.pdf", ("", "up")),
        ("a\\.\\b.pdf", ("a/b.pdf", "")),
    ],
)
def test_path_check_returns_english_keywords(text, expected):
    """`rel_path_check` gives keywords for the log, `rel_path_read` the catalog text."""
    assert send.rel_path_check(text) == expected
    rel_path, reason = send.rel_path_read(text)
    assert rel_path == expected[0] and bool(reason) == bool(expected[1])
    assert reason != expected[1] or not reason


@pytest.mark.parametrize(
    ("rel_path", "reason", "code"),
    [
        ("{secret}", "absoluter Pfad", "absolute"),
        ("{inside}", "absoluter Pfad", "absolute"),
        ("/etc/passwd", "absoluter Pfad", "absolute"),
        ("\\\\rechner\\freigabe\\geheim.pdf", "absoluter Pfad", "absolute"),
        ("C:geheim.pdf", "außerhalb des Datenservers", "outside"),
        ("../../geheim.pdf", "„..“ im Pfad", "up"),
        (f"{CASE}\\..\\..\\..\\geheim.pdf", "„..“ im Pfad", "up"),
    ],
)
def test_unsafe_paths_are_never_sent(world, rel_path, reason, code):
    """Path outside, absolute (also inside the file store), with `..`: nothing attached,
    although the file is there; the answer names the reason, the log warns with the English
    keyword instead of the catalog text."""
    secret = world.locations.root / "geheim.pdf"
    secret.write_bytes(b"secret")
    inside = world.file(CONTRACT)
    rel_path = rel_path.format(secret=secret, inside=inside)
    world.question()
    world.ai("", rel_path)
    world.run()
    _, text, attachments = world.last()
    assert attachments == () and f"- {rel_path}: {reason}" in text
    assert world.dispatch() == []
    [warning] = [r for r in world.caplog.records if "PATH REFUSED" in r.getMessage()]
    assert warning.levelno == logging.WARNING
    assert warning.getMessage().endswith(f": {code}") and reason not in warning.getMessage()


def test_never_the_most_similar(world):
    """A misspelled name hits nothing, even if a similar file lies next to it."""
    world.file(CONTRACT)
    world.question()
    world.ai("", f"{CASE}/Verträge/Vertrag.PDF.pdf")
    world.run()
    assert world.last()[2] == ()


def test_too_large_for_the_channel(world):
    """Above the size limit of the channel (here 1 MB) nothing is attached; the reason names both
    sizes."""
    world.attachment_mb = 1
    world.file(CONTRACT, b"x" * 1_000_001)
    world.question()
    world.ai("", CONTRACT)
    world.run()
    _, text, attachments = world.last()
    assert attachments == () and "zu groß (1,0 MB, Grenze 1 MB" in text


# --- Upper limit, off, latch d ------------------------------------------------------------------


def test_upper_limit_per_day_and_id(world):
    """`send.per_day` 1: the first file goes, the second on the same day does not (notice, nothing
    attached); another ID and the next day count anew."""
    world.a_places({"questions": {"send": {"per_day": 1}}})
    world.file(CONTRACT)
    for sender in (BOSS, BOSS, SECONDARY):
        world.question(sender=sender)
        world.ai("", CONTRACT)
    world.run()
    assert [len(a) for _, _, a in world.sent] == [1, 0, 1]
    assert "mehr als 1 je Tag" in world.sent[1][1]
    assert world.lines("UPPER LIMIT") == [
        f"[{CHANNEL}] UPPER LIMIT identifier={BOSS} today=1 limit=1"
    ]
    world.fake_clock.further(days=1)
    world.question()
    world.ai("", CONTRACT)
    world.run()
    assert len(world.last()[2]) == 1


def test_upper_limit_zero_never_sends(world):
    world.a_places({"questions": {"send": {"per_day": 0}}})
    world.file(CONTRACT)
    world.question()
    world.ai("", CONTRACT)
    world.run()
    assert world.last()[2] == () and world.dispatch() == []


@pytest.mark.parametrize("disabled", ["switch", "channel"])
def test_sending_off_skips_the_paths(world, disabled):
    """`send.enabled` off (or a channel that sends no files): only text, no file,
    no list; without text the message stays quiet."""
    if disabled == "switch":
        world.a_places({"questions": {"send": {"enabled": False}}})
    else:
        world.attachment_mb = None
    world.file(CONTRACT)
    world.file(DRAFT)
    world.question()
    world.ai("Der Vertrag liegt im Ordner Verträge.", CONTRACT)
    world.question()
    world.ai("", CONTRACT, DRAFT)
    balance = world.run()
    assert world.sent == [(BOSS, "Der Vertrag liegt im Ordner Verträge.", ())]
    assert balance.quiet == 1 and world.dispatch() == []
    assert state.selection(world.locations.log_folder, CHANNEL, BOSS, 30) is None


def test_send_only_to_the_list():
    """Latch d applies to files too: nothing goes to an ID outside the list, not even an
    attachment; to one on the list exactly what was passed."""
    open_ = ReplaceChannel(ITEMS)
    reference = channel.Message(mark="1", sender=BOSS, text="")
    attachment = channel.Attachment(name="vertrag.pdf", content=CONTENT)
    for foreign in ("9999", "", " "):
        with pytest.raises(channel.TargetNotAllowed):
            open_.answer(foreign, "Anbei", reference, attachments=[attachment])
    assert open_.sent == []
    assert open_.answer(f" {BOSS} ", "Anbei", reference, attachments=[attachment]) == BOSS
    assert open_.sent == [(BOSS, "Anbei", (attachment,))]


def test_channel_without_files_cannot_send_any():
    """A channel that does not have `_send_with_attachment` sends nothing with attachments
    (error)."""

    class OnlyText(channel.Channel):
        def fetch(self, mark):
            return []

        def newest_mark(self):
            return "0", ""

        def _send(self, target, text, reference):
            raise AssertionError("darf nicht senden")

    reference = channel.Message(mark="1", sender=BOSS, text="")
    with pytest.raises(NotImplementedError):
        OnlyText(ITEMS).answer(
            BOSS, "x", reference, attachments=[channel.Attachment(name="a", content=b"")]
        )


# --- Faults -------------------------------------------------------------------------------------


def test_send_fault_sends_the_remembered_answer_with_the_file(world):
    """If the send is disturbed, the message waits; the next run sends the remembered answer with
    the same file, without a second AI run — only what went out is counted."""
    world.file(CONTRACT)
    world.question()
    world.ai("Hier.", CONTRACT)
    world.channel.fault = domain.Environment("Server weg")
    assert "Run ends" in world.run().abort
    assert world.dispatch() == []
    world.channel.fault = None
    assert world.run().answered == 1
    assert world.ai_runs == 1 and len(world.last()[2]) == 1
    assert len(world.dispatch()) == 1


def test_file_store_unreachable_waits(world):
    """If a volume is gone, that is the environment, not „no file“: the message waits."""
    shutil.rmtree(world.locations.volume("Angebot"))
    world.question()
    world.ai("", CONTRACT)
    balance = world.run()
    assert "Run ends" in balance.abort and "File store unreadable" in balance.abort
    assert world.sent == []


# --- State: choice ----------------------------------------------------------------------------


def test_choice_per_id_replaces_and_broken_is_none(world):
    folder = world.locations.log_folder
    state.selection_remember(folder, CHANNEL, BOSS, ["a", "b"])
    state.selection_remember(folder, CHANNEL, SECONDARY, ["c"])
    state.selection_remember(folder, CHANNEL, BOSS, ["d"])
    assert state.selection(folder, CHANNEL, BOSS, 30) == ("d",)
    assert state.selection(folder, CHANNEL, SECONDARY, 30) == ("c",)
    assert state.selection(folder, "other", BOSS, 30) is None
    (folder / "questions" / f"selection_{CHANNEL}.json").write_text(
        '{"4711": []}', encoding="utf-8"
    )
    assert state.selection(folder, CHANNEL, BOSS, 30) is None
    with pytest.raises(ValueError):
        state.selection_remember(folder, CHANNEL, BOSS, [])


def test_remembered_answer_carries_the_files(tmp_path):
    state.answer_remember(tmp_path, CHANNEL, "11", "Anbei", files=["P:/a.pdf"])
    assert state.remember_answer(tmp_path, CHANNEL, "11") == state.RememberAnswer(
        mark="11", answer="Anbei", files=("P:/a.pdf",)
    )
    file = tmp_path / "questions" / f"answer_{CHANNEL}.json"
    assert json.loads(file.read_text(encoding="utf-8"))["files"] == ["P:/a.pdf"]
    file.write_text('{"mark": "11", "answer": "a", "files": "x"}', encoding="utf-8")
    assert state.remember_answer(tmp_path, CHANNEL, "11") is None


def test_read_error_after_opening_is_environment(tmp_path, monkeypatch):
    """If reading breaks off after opening, that is the environment;
    the message waits (no raw `OSError`)."""

    class BreaksOnRead(io.BytesIO):
        def read(self, *args):
            raise OSError(64, "Netzname nicht mehr verfügbar")

    monkeypatch.setattr(send.file_store, "open", lambda *a, **k: BreaksOnRead(b"x"), raising=False)
    with pytest.raises(domain.Environment):
        send.read([tmp_path / "Projekte" / "1001" / "plan.pdf"])
