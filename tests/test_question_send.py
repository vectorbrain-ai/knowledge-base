"""Addon `questions`, sending originals: check paths from `files` of the answer without AI and
attach them only to the checked ID.

One pass of the watcher with a channel replacement, the test connector (never `claude`) and a
file store in the test folder (volumes `Projekte` and `Angebote` from
`tests.environment.locations`).
Checked: one, several, no hit; choice „2“ within and after the deadline; path outside,
absolute, with `..`; too large; daily upper limit; sending off; sending only to the list;
files that reading in does not touch (exclusion list, blocklist, ignored names) look like missing
ones; the way as the memory shows it, over the key of the dossier or as a free folder.
"""

import dataclasses
import errno
import importlib
import io
import json
import logging
import os
import shutil
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path, PureWindowsPath

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import channel, send, state, watcher
from vbkb.base import checksum, clock
from vbkb.config import settings
from vbkb.storage import dossier_key, ledger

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


# --- One comes, another does not ----------------------------------------------------------------

ANNEX = f"{CASE}/Verträge/anlage.pdf"
TOO_LARGE = "zu groß (1,0 MB, Grenze 1 MB"
PARTLY = "Nicht verschickt werden kann:"


def test_too_large_second_file_is_named_under_the_attached_one(world):
    world.attachment_mb = 1
    world.file(CONTRACT)
    world.file(ANNEX, b"x" * 1_000_001)
    text = _ask(world, CONTRACT, ANNEX, ANNEX)
    assert [a.name for a in world.last()[2]] == ["vertrag.pdf"]
    assert text.startswith("Anbei: vertrag.pdf")
    assert f"\n\n{PARTLY}\n- {ANNEX}: {TOO_LARGE}" in text
    assert text.count(ANNEX) == 1


def test_missing_second_file_is_named_and_a_blocked_one_looks_the_same(world):
    _block(world, "**/Personal")
    world.file(CONTRACT)
    missing = _ask(world, CONTRACT, SECRET)
    assert missing.endswith(f"\n\n{PARTLY}\n- {SECRET}: nicht vorhanden")
    world.file(SECRET)
    assert _ask(world, CONTRACT, SECRET) == missing


def test_refused_file_is_named_under_the_list(world):
    world.attachment_mb = 1
    world.file(CONTRACT)
    world.file(DRAFT, b"Entwurf")
    world.file(ANNEX, b"x" * 1_000_001)
    text = _ask(world, DRAFT, CONTRACT, ANNEX)
    assert world.last()[2] == () and "2. vertrag.pdf" in text
    assert f"\n\n{PARTLY}\n- {ANNEX}: {TOO_LARGE}" in text


def test_path_that_goes_from_another_volume_is_not_named(world):
    world.attachment_mb = 1
    world.file(CONTRACT, b"x" * 1_000_001)
    world.file(CONTRACT, kind="Angebot")
    text = _ask(world, CONTRACT)
    assert len(world.last()[2]) == 1 and PARTLY not in text and TOO_LARGE not in text


@pytest.mark.parametrize("files", [(CONTRACT,), (CONTRACT, "  ")])
def test_nothing_is_added_without_a_refused_path(world, files):
    path = world.file(CONTRACT)
    text = _ask(world, *files)
    assert text.startswith("Anbei: vertrag.pdf") and text.endswith(str(path.parent))
    assert PARTLY not in text


# --- Blocked folders ----------------------------------------------------------------------------

SECRET = f"{CASE}/Personal/akte.pdf"


def _block(world, *exclude: str, blocklist=(), kind: str = "Projekt") -> None:
    """Enters exclusions at the source `kind` and locks into the config of the company."""
    config = json.loads(world.locations.config.read_text(encoding="utf-8"))
    sources = config["storage"]["sources"]
    for source in sources:
        if source["type"] == kind:
            source["exclude"] = list(exclude)
    world.a_places({"storage": {"sources": sources, "blocklist": list(blocklist)}})


def _lock(rel_path: str = "", identifier: str = "", kind: str = "Projekt") -> dict:
    return {"type": kind, "rel_path": rel_path, "identifier": identifier}


def _link(link: Path, target: Path) -> None:
    """A link to a folder: a junction on Windows (needs no rights), otherwise a symlink."""
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        importlib.import_module("_winapi").CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def _ask(world, *files: str) -> str:
    world.question()
    world.ai("", *files)
    world.run()
    return world.last()[1]


def _nothing_sent(world) -> None:
    """Nothing went out, and the log names the block as relevant to security."""
    assert all(attachments == () for _, _, attachments in world.sent)
    assert world.dispatch() == []
    refused = [r for r in world.caplog.records if r.getMessage().endswith(": blocked")]
    assert refused and all(r.levelno == logging.WARNING for r in refused)
    assert all("PATH REFUSED" in r.getMessage() for r in refused)


@pytest.mark.parametrize(
    ("exclude", "blocklist"),
    [
        (["**/Personal"], []),
        ([f"{CASE}/personal"], []),
        (["*\\Personal"], []),
        ([CASE], []),
        ([], [_lock(f"{CASE}/Personal")]),
        ([], [_lock(CASE.upper())]),
    ],
)
def test_file_from_a_blocked_folder_looks_like_a_missing_one(world, exclude, blocklist):
    """What reading in never touches is never sent; the answer is letter for letter that of a
    file that does not exist."""
    _block(world, *exclude, blocklist=blocklist)
    missing = _ask(world, SECRET)
    world.file(SECRET)
    assert _ask(world, SECRET) == missing
    _nothing_sent(world)


def test_block_by_identifier_holds_after_renaming(world):
    folder = world.file(SECRET).parent
    _block(world, blocklist=[_lock(identifier=str(folder.stat().st_ino))])
    folder.rename(folder.with_name("Allgemein"))
    _ask(world, f"{CASE}/Allgemein/akte.pdf")
    _nothing_sent(world)


@pytest.mark.parametrize("change", [str, str.upper, lambda text: text.replace("/", "\\")])
def test_blocked_in_every_spelling(world, change):
    _block(world, "**/Personal")
    path = world.file(SECRET)
    _ask(world, change(SECRET), change(path.relative_to(path.anchor).as_posix()))
    assert world.last()[2] == () and world.dispatch() == []
    if change is not str.upper or os.name == "nt":
        _nothing_sent(world)


def test_blocked_does_not_betray_itself_by_its_size(world):
    """The block is checked before the size: "too large" would say that the file exists."""
    _block(world, "**/Personal")
    world.attachment_mb = 1
    world.file(SECRET, b"x" * 1_000_001)
    assert f"- {SECRET}: nicht vorhanden" in _ask(world, SECRET)
    _nothing_sent(world)


def test_only_the_free_file_of_several_goes(world):
    _block(world, "**/Personal")
    world.file(SECRET)
    world.file(CONTRACT)
    text = _ask(world, SECRET, CONTRACT)
    assert [a.name for a in world.last()[2]] == ["vertrag.pdf"]
    assert f"- {SECRET}: nicht vorhanden" in text


def test_same_path_free_on_another_volume_goes_without_a_hint(world):
    """The block belongs to its volume: the same path on another volume is another file. The
    answer does not mention the blocked one, the log does."""
    _block(world, "**/Personal")
    world.file(SECRET, b"secret")
    free = world.file(SECRET, kind="Angebot")
    text = _ask(world, SECRET)
    assert [z["path"] for z in world.dispatch()] == [str(free)]
    assert "nicht vorhanden" not in text and world.lines(": blocked")


def test_choice_blocked_in_the_meantime_is_missing(world):
    """The block entered between list and answer counts."""
    _several(world)
    _block(world, "**/Verträge")
    world.question("2")
    world.run()
    text = world.last()[1]
    assert "Keine passende Datei" in text and "nicht vorhanden" in text
    _nothing_sent(world)


def _remembered(world) -> None:
    """The dispatch is disturbed: the answer with the file waits as remembered."""
    world.file(SECRET)
    world.question()
    world.ai("Hier.", SECRET)
    world.channel.fault = domain.Environment("Server weg")
    world.run()
    assert world.sent == [] and world.ai_runs == 1


def test_block_entered_while_the_answer_waits_counts(world):
    """The dispatch was disturbed, then the folder is blocked: the remembered file does not go.
    Dropping the answer has a line of its own, also if the AI no longer names the file."""
    _remembered(world)
    world.channel.fault = None
    _block(world, "**/Personal")
    world.ai("Dazu habe ich nichts.")
    world.run()
    assert world.last()[1:] == ("Dazu habe ich nichts.", ())
    _nothing_sent(world)
    [line] = world.lines(": blocked")
    assert line.startswith(f"[{CHANNEL}] REMEMBERED PATH REFUSED mark=11 identifier={BOSS} path=")


def test_block_during_several_disturbed_runs_costs_one_ai_run(world):
    """The new answer is remembered without the file; further disturbed runs do not ask again."""
    _remembered(world)
    _block(world, "**/Personal")
    world.ai("Hier.", SECRET)
    for _ in range(4):
        assert "Run ends" in world.run().abort
    world.channel.fault = None
    assert world.run().answered == 1
    assert world.ai_runs == 2 and len(world.sent) == 1
    assert "nicht vorhanden" in world.last()[1]
    assert len(world.lines("REMEMBERED PATH REFUSED")) == 1
    _nothing_sent(world)


def test_remembered_answer_waits_while_a_volume_is_gone(world):
    """Nobody knows then whether the file is blocked: nothing goes, nothing is dropped."""
    _remembered(world)
    world.channel.fault = None
    _block(world, "**/Allgemein")
    volume = world.locations.volume("Projekt")
    away = volume.rename(volume.with_name("away"))
    assert "File store unreadable" in world.run().abort and world.sent == []
    away.rename(volume)
    assert world.run().answered == 1
    assert world.ai_runs == 1 and len(world.last()[2]) == 1


def test_remembered_answer_without_sending_does_not_ask_the_file_store(world):
    """Sending was switched off meanwhile: no file goes, so a missing volume stops nothing."""
    _remembered(world)
    world.channel.fault = None
    _block(world, "**/Personal")
    world.a_places({"questions": {"send": {"enabled": False}}})
    volume = world.locations.volume("Projekt")
    volume.rename(volume.with_name("away"))
    assert world.run().answered == 1
    assert world.ai_runs == 1 and world.last()[2] == () and world.dispatch() == []


# --- Blocked folder the account may not read ----------------------------------------------------


def _deny(monkeypatch, *, folder_too: bool = False) -> list[str]:
    """Rebuilds a folder `Personal` without permission to read: what exists below it is refused,
    what is missing is missing. `folder_too`: the folder itself does not show its state either.
    Returns the refused paths."""
    refused: list[str] = []
    real = os.stat

    def stat(path, *args, **kwargs):
        state = real(path, *args, **kwargs)
        if not isinstance(path, int):
            way = Path(os.path.realpath(path))
            if "Personal" in (way if folder_too else way.parent).parts:
                refused.append(str(path))
                raise PermissionError(errno.EACCES, "Access is denied", str(path))
        return state

    monkeypatch.setattr(send.file_store.os, "stat", stat)
    return refused


@pytest.mark.parametrize("way", ["exclude", "path", "identifier", "no_identifier", "link"])
def test_unreadable_blocked_folder_does_not_betray_the_file(world, monkeypatch, way):
    """An existing and a missing file get the same answer at once; the file is not touched."""
    folder = world.file(SECRET).parent
    identifier = str(folder.stat().st_ino)
    if way in ("exclude", "link"):
        _block(world, "**/Personal")
    elif way == "path":
        _block(world, blocklist=[_lock(f"{CASE}/Personal")])
    else:
        _block(world, blocklist=[_lock(identifier=identifier)])
    name = "Offen" if way == "link" else "Personal"
    if way == "link":
        _link(folder.with_name(name), folder)
    refused = _deny(monkeypatch, folder_too=way == "no_identifier")
    present = _ask(world, f"{CASE}/{name}/akte.pdf")
    missing = _ask(world, f"{CASE}/{name}/fehlt.pdf")
    assert present.replace("akte.pdf", "fehlt.pdf") == missing
    assert "nicht vorhanden" in missing and len(world.sent) == 2
    assert not [path for path in refused if path.endswith(".pdf")]
    assert len(world.lines(": blocked")) == 2
    _nothing_sent(world)


@pytest.mark.parametrize("present", [True, False])
def test_unreadable_blocked_folder_by_number(world, monkeypatch, present):
    path = world.file(SECRET)
    world.file(CONTRACT)
    _ask(world, SECRET, CONTRACT)
    if not present:
        path.rename(path.with_name("anders.pdf"))
    _block(world, "**/Personal")
    refused = _deny(monkeypatch)
    world.question("1")
    assert world.run().answered == 1
    assert f"- {path}: nicht vorhanden" in world.last()[1]
    assert refused == [] and world.ai_runs == 1
    _nothing_sent(world)


@pytest.mark.skipif(os.name != "nt", reason="only Windows reads a colon in a name as a stream")
@pytest.mark.parametrize("stream", ["::$INDEX_ALLOCATION", ":$I30:$INDEX_ALLOCATION"])
def test_a_colon_in_a_name_is_no_way_to_a_file(world, stream):
    """A second spelling of a folder: no block would recognize it without permission to read."""
    world.file(CONTRACT)
    folder, _, rest = CONTRACT.partition("/")
    assert "nicht vorhanden" in _ask(world, f"{folder}{stream}/{rest}")
    assert world.sent[-1][2] == ()


# --- Volumes in one another ---------------------------------------------------------------------


def _second_volume(world, path: Path) -> None:
    """Puts the volume of `Angebot` to `path`."""
    projects = world.locations.volume("Projekt")
    volumes = [{"type": "Projekt", "path": str(projects)}, {"type": "Angebot", "path": str(path)}]
    world.a_places({"machine": {"volumes": volumes}})


@pytest.mark.parametrize("rel_path", ["2001_X/a.pdf", "Angebote/2001_X/a.pdf"])
def test_own_source_inside_a_blocked_folder_goes(world, rel_path):
    """As when reading in, the deepest volume counts: the company entered it as its own source."""
    _second_volume(world, world.locations.volume("Projekt") / "Angebote")
    _block(world, "Angebote")
    path = world.file("Angebote/2001_X/a.pdf")
    _ask(world, rel_path)
    assert [line["path"] for line in world.dispatch()] == [str(path)]


@pytest.mark.parametrize("rel_path", ["2001_X/Personal/a.pdf", "Angebote/2001_X/Personal/a.pdf"])
def test_block_of_the_inner_volume_holds_over_the_outer_one(world, rel_path):
    _second_volume(world, world.locations.volume("Projekt") / "Angebote")
    _block(world, "**/Personal", kind="Angebot")
    world.file("Angebote/2001_X/Personal/a.pdf")
    _ask(world, rel_path)
    _nothing_sent(world)


@pytest.mark.parametrize("resolved", [True, False])
def test_deepest_is_the_real_folder_not_the_longest_spelling(world, monkeypatch, resolved):
    """A volume above the blocked one, written with more parts, does not open the block."""
    projects = world.locations.volume("Projekt")
    alias = projects.parent.parent.joinpath("a", "b", "c", "d", "e", "Alles")
    _link(alias, projects.parent)
    _second_volume(world, alias)
    _block(world, "**/Personal")
    world.file(SECRET)
    path = alias / projects.name / SECRET
    assert path.is_file() and len(alias.parts) > len(projects.parts)
    if not resolved:
        monkeypatch.setattr(send.file_store.os.path, "realpath", lambda path, **_: str(path))
    assert send.blocked(world.round(), path)


@pytest.mark.parametrize("blocked", ["target", "link"])
def test_blocked_over_a_link(world, blocked):
    """A link into a blocked folder does not open it, nor does a blocked link to a free folder."""
    names = ("Offen", "Personal") if blocked == "target" else ("Personal", "Offen")
    _block(world, "**/Personal")
    path = world.file(f"{CASE}/{names[1]}/akte.pdf")
    _link(path.parent.with_name(names[0]), path.parent)
    _ask(world, f"{CASE}/{names[0]}/akte.pdf")
    _nothing_sent(world)


@pytest.mark.parametrize("resolved", [True, False])
def test_blocked_over_a_second_volume(world, monkeypatch, resolved):
    """The block of one type also holds where the same folder is reached over the volume of
    another type — also if the paths cannot be resolved to each other (two shares of one server),
    then by the identity of the folder."""
    _block(world, "Personal")
    world.file("Personal/akte.pdf")
    alias = world.locations.volume("Angebot") / "Alles"
    _link(alias, world.locations.volume("Projekt"))
    world.a_places(
        {
            "machine": {
                "volumes": [
                    {"type": "Projekt", "path": str(world.locations.volume("Projekt"))},
                    {"type": "Angebot", "path": str(alias)},
                ]
            }
        }
    )
    if not resolved:
        monkeypatch.setattr(send.file_store.os.path, "realpath", lambda path, **_: str(path))
    query = send.Query(
        round=world.round(),
        book=None,
        log_folder=world.locations.log_folder,
        channel=CHANNEL,
        identifier=BOSS,
        attachment_mb=20,
    )
    hit, refuse, all_ = send.search(query, ["Personal/akte.pdf"])
    assert len(all_) == 2 and hit == []
    assert [entry.code for entry in refuse] == ["blocked"]


def test_ignored_file_name_is_not_sent(world):
    """File names that reading in never records (`read.ignore_file_names`) stay where they are."""
    world.a_places({"read": {"ignore_file_names": ["Gehalt.pdf"]}})
    world.file(f"{CASE}/gehalt.pdf")
    _ask(world, f"{CASE}/gehalt.pdf")
    _nothing_sent(world)


def test_block_hits_folders_and_not_similar_names(world):
    """As when reading in: whole folder names count; a neighbour or a file of that name is free."""
    _block(world, "**/Personal", f"{CASE}/*")
    for rel_path in (f"{CASE}/personal.pdf", "1002_Halle/Personalplanung/plan.pdf"):
        world.file(rel_path)
        _ask(world, rel_path)
        assert len(world.last()[2]) == 1


# --- The way as the memory shows it -------------------------------------------------------------

DOSSIER_ID = "0123456789ab"
GENERAL = "Allgemein"


def _sources(world, volumes: list[tuple[str, Path, str]], **projects) -> None:
    """Sources with dossier folders that are called differently from the folders of the server
    (`Akten`, `Angebote`), a free source `Allgemein`, and the `volumes` (type, path, name)."""
    pattern = test_locations.NUMBER_PATTERN
    sources = [
        {"type": "Projekt", "number_pattern": pattern, "dossier_folder": "Akten", **projects},
        {"type": "Angebot", "number_pattern": pattern, "dossier_folder": "Angebote"},
        {"type": GENERAL, "only_text": True, "key_prefix": "A:"},
    ]
    entries = []
    for kind, path, name in volumes:
        path.mkdir(parents=True, exist_ok=True)
        entries.append({"type": kind, "path": str(path), "name": name})
    world.a_places({"storage": {"sources": sources}, "machine": {"volumes": entries}})


def _store(world, *parts: str) -> Path:
    return world.locations.file_store.joinpath(*parts)


def _own_volumes(world, *above: str, **projects) -> tuple[Path, Path, Path]:
    """A volume per type (`P`, `Q`, `R`), below the folders `above`."""
    roots = tuple(_store(world, *above, name) for name in "PQR")
    kinds = ("Projekt", "Angebot", GENERAL)
    _sources(world, [(kind, root, "") for kind, root in zip(kinds, roots, strict=True)], **projects)
    return roots


def _put(path: Path, content: bytes = CONTENT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    test_locations.time_set(path, FILE_TIME)
    return path


def _dossier(
    world, name: str, folder: Path | str | None, kind: str = "Akten", folder_name: str | None = None
) -> Path:
    """A dossier that consists of its key only, as before the AI has filled it."""
    dossier = world.locations.memory / kind / name
    dossier.mkdir(parents=True)
    dossier_key.write(
        dossier,
        dossier_key.Key(
            dossier_id=DOSSIER_ID,
            number=None,
            type=None,
            path=Path(folder) if folder else None,
            folder_name=folder_name,
            folder_identifier=None,
        ),
    )
    return dossier


def _goes(world, path: Path, *files: str) -> str:
    """The AI names `files`; exactly the file `path` goes out."""
    text = _ask(world, *files)
    assert [line["path"] for line in world.dispatch()] == [str(path)], text
    assert len(world.last()[2]) == 1
    return text


def _missing(world, *files: str) -> None:
    text = _ask(world, *files)
    assert world.last()[2] == () and world.dispatch() == []
    assert "nicht vorhanden" in text


@pytest.mark.parametrize("above", [(), ("server", "Daten", "Firma")])
@pytest.mark.parametrize("front", ["Akten/", "Akten\\", ""])
def test_way_over_a_dossier_goes_wherever_the_volume_lies(world, above, front):
    """A volume per type, also deep down; the dossier has a key only and lies in a folder that is
    called differently from the one on the server."""
    projects, _, _ = _own_volumes(world, *above)
    path = _put(projects / CONTRACT)
    _dossier(world, CASE, projects / CASE)
    text = _goes(world, path, front + CONTRACT)
    assert f"Projekt {CASE}" in text


@pytest.mark.parametrize("front", ["Akten/", ""])
def test_case_in_a_collection_folder(world, front):
    projects, _, _ = _own_volumes(world)
    path = _put(projects / "Archiv 2024" / CONTRACT)
    _dossier(world, CASE, projects / "Archiv 2024" / CASE)
    _goes(world, path, front + CONTRACT)


def test_dossier_with_a_bracket_means_its_own_folder(world):
    """Two cases of the same name: with the dossier folder in front only the place from the key
    counts, although the other file is there too."""
    projects, _, _ = _own_volumes(world)
    first = _put(projects / CONTRACT)
    second = _put(projects / "Archiv 2024" / CONTRACT, b"alt")
    _dossier(world, CASE, first.parents[1])
    _dossier(world, f"{CASE} (Archiv 2024)", second.parents[1])
    _goes(world, second, f"Akten/{CASE} (Archiv 2024)/Verträge/vertrag.pdf")


@pytest.mark.parametrize("front", ["", "Akten/"])
def test_after_a_change_of_the_drive_the_way_from_the_volume_counts(world, front):
    """The path in the key is renewed only when the case is read again; type and way from the
    volume stay right. The case lies in a collection folder."""
    projects, _, _ = _own_volumes(world, "neu")
    path = _put(projects / "Archiv 2024" / CASE / "02 Vertrag" / "v.pdf")
    old = _store(world, "alt", "P", "Archiv 2024", CASE)
    _dossier(world, CASE, old, folder_name=f"Archiv 2024/{CASE}")
    _goes(world, path, f"{front}{CASE}/02 Vertrag/v.pdf")


def test_after_two_drives_were_swapped_the_file_of_the_own_type_goes(world):
    """The old path in the key now lies under the volume of the other type."""
    projects, quotes, _ = _own_volumes(world)
    path = _put(projects / CASE / "v.pdf")
    _put(quotes / CASE / "v.pdf", b"andere")
    _dossier(world, CASE, quotes / CASE, folder_name=CASE)
    _goes(world, path, f"Akten/{CASE}/v.pdf")


@pytest.mark.parametrize("name", [f"../Q/{CASE}", f"/{CASE}", f"C:/{CASE}"])
def test_way_from_the_volume_in_the_key_never_leads_out(world, name):
    _, quotes, _ = _own_volumes(world, "neu")
    _put(quotes / CASE / "v.pdf")
    _dossier(world, CASE, _store(world, "alt", CASE), folder_name=name)
    _missing(world, f"Akten/{CASE}/v.pdf")


def test_with_the_dossier_folder_only_the_place_of_the_key_counts(world):
    """The same way also exists from a volume: it does not count, even if the right file is gone."""
    projects, _, _ = _own_volumes(world)
    _put(projects / "Akten" / CONTRACT, b"andere")
    (projects / CASE).mkdir()
    _dossier(world, CASE, projects / CASE)
    _missing(world, f"Akten/{CONTRACT}")


def test_without_the_dossier_folder_different_files_give_the_list(world):
    projects, _, _ = _own_volumes(world)
    near = _put(projects / CONTRACT)
    far = _put(projects / "Archiv 2024" / CONTRACT, b"alt")
    _dossier(world, CASE, far.parents[1])
    text = _ask(world, CONTRACT)
    assert world.last()[2] == ()
    assert f"1. vertrag.pdf — 03.11.2026 — {near.parent}" in text
    assert f"2. vertrag.pdf — 03.11.2026 — {far.parent}" in text


@pytest.mark.parametrize("linked", [False, True])
def test_same_file_over_two_ways_counts_once(world, linked):
    projects, _, _ = _own_volumes(world)
    if linked:
        path = _put(projects / "Archiv 2024" / CONTRACT)
        _link(projects / CASE, path.parents[1])
        _dossier(world, CASE, path.parents[1])
        path = projects / CONTRACT
    else:
        path = _put(projects / CONTRACT)
        _dossier(world, CASE, projects / CASE)
    _goes(world, path, CONTRACT)


def test_way_from_the_memory_and_from_the_server_together_count_once(world):
    projects, _, _ = _own_volumes(world)
    path = _put(projects / CONTRACT)
    _dossier(world, CASE, projects / CASE)
    _goes(world, path, CONTRACT, f"Akten/{CONTRACT}")


@pytest.mark.skipif(os.name == "nt", reason="Windows allows no such folder name")
def test_folder_name_the_memory_cannot_carry_comes_from_the_key(world):
    projects, _, _ = _own_volumes(world)
    path = _put(projects / "1001_Halle: Nord" / "vertrag.pdf")
    _dossier(world, "1001_Halle_ Nord", path.parent)
    _goes(world, path, "Akten/1001_Halle_ Nord/vertrag.pdf")


def test_same_dossier_name_in_two_types(world):
    """The dossier folder in front tells which one, also if only the other one has the file;
    without it both stand in the list."""
    projects, offers, _ = _own_volumes(world)
    project, offer = _put(projects / "2024" / CONTRACT), _put(offers / "2024" / CONTRACT, b"alt")
    _put(projects / "2024" / DRAFT)
    _dossier(world, CASE, project.parents[1])
    _dossier(world, CASE, offer.parents[1], kind="Angebote")
    ways = (f"Akten/{CONTRACT}", f"Angebote/{CONTRACT}", CONTRACT, f"Angebote/{DRAFT}")
    find = [[hit.path for hit in send.search(_query(world), [way])[0]] for way in ways]
    assert find == [[project], [offer], [project, offer], []]


# The folder of the memory in front.


@pytest.mark.parametrize("front", ["memory/", "world/memory/", "memory\\"])
def test_folder_of_the_memory_in_front(world, front):
    projects, _, general = _own_volumes(world, "server", "Daten")
    path = _put(projects / "Archiv 2024" / CONTRACT)
    form = _put(general / "Formulare" / "antrag.pdf")
    _dossier(world, CASE, path.parents[1])
    _goes(world, path, f"{front}Akten/{CONTRACT}")
    _ask(world, f"{front}{GENERAL}/Formulare/antrag.pdf")
    assert [line["path"] for line in world.dispatch()] == [str(path), str(form)]


@pytest.mark.parametrize("key", [True, False])
def test_server_folder_called_like_the_memory_is_not_lost(world, key):
    """The shortened way leads to no file: the way counts as it is written."""
    projects, _, _ = _own_volumes(world)
    path = _put(projects / "memory" / "Akten" / CONTRACT)
    if key:
        _dossier(world, CASE, projects / CASE)
    _goes(world, path, f"memory/Akten/{CONTRACT}")


def test_blocked_folder_stays_blocked_with_the_memory_in_front(world):
    projects, _, _ = _own_volumes(world, exclude=["**/Personal"])
    _put(projects / SECRET)
    _dossier(world, CASE, projects / CASE)
    _ask(world, f"memory/Akten/{SECRET}")
    _nothing_sent(world)


# Paths of the server, as the pages of the dossiers show them, mixed with the memory.


@pytest.mark.parametrize("kind", ["dossier", "no dossier"])
@pytest.mark.parametrize(
    "front",
    ["P/2024/", "Daten/P/2024/", "file_store/Daten/P/2024/", "Akten/2024/", "memory/Akten/2024/"],
)
def test_known_place_in_front_of_the_way_on_the_server(world, front, kind):
    projects, _, _ = _own_volumes(world, "Daten")
    path = _put(projects / "2024" / CONTRACT)
    if kind == "dossier":
        _dossier(world, CASE, path.parents[1])
    _goes(world, path, front + CONTRACT)


@pytest.mark.parametrize("front", ["P/", "Daten/P/"])
def test_end_of_the_volume_in_front_of_a_dossier(world, front):
    """The collection folder is left out: the place comes from the key."""
    projects, _, _ = _own_volumes(world, "Daten")
    path = _put(projects / "2024" / CONTRACT)
    _dossier(world, CASE, path.parents[1])
    _goes(world, path, front + CONTRACT)


def test_free_folder_as_on_the_server_on_a_further_volume(world):
    first, second = _store(world, "R"), _store(world, "tief", "S")
    _sources(world, [(GENERAL, first, ""), (GENERAL, second, "Technik")])
    _put(first / "Formulare" / "antrag.pdf", b"andere")
    path = _put(second / "Formulare" / "antrag.pdf")
    plan = _put(second / "Listen" / "plan.pdf")
    _goes(world, path, "S/Formulare/antrag.pdf")
    find = send.search(_query(world), [f"{GENERAL}/Listen/plan.pdf"])[0]
    assert [hit.path for hit in find] == [plan]


@pytest.mark.parametrize("way", [f"P/{CONTRACT}", f"memory/{CONTRACT}"])
def test_known_place_in_front_different_files_give_the_list(world, way):
    """A folder of the server with that name, the volume and the key: never silently one of them."""
    projects, _, _ = _own_volumes(world)
    paths = {
        _put(projects / way, b"eins"),
        _put(projects / CONTRACT, b"zwei"),
        _put(projects / "2024" / CONTRACT, b"drei"),
    }
    _dossier(world, CASE, projects / "2024" / CASE)
    hit, _, _ = send.search(_query(world), [way])
    assert {found.path for found in hit} == paths and len(hit) == 3


def test_place_in_front_is_only_that_volume(world):
    """`P/…` does not mean the file of the same way on another volume."""
    _, offers, _ = _own_volumes(world)
    _put(offers / CONTRACT)
    _missing(world, f"P/{CONTRACT}")


@pytest.mark.parametrize("front", ["P/", "Akten/2024/../"])
def test_known_place_in_front_never_leads_out(world, front):
    projects, _, _ = _own_volumes(world)
    secret = _put(world.locations.root / "geheim" / "x.pdf")
    _link(projects / "2024" / "Link", secret.parent)
    _ask(world, f"{front}2024/Link/x.pdf")
    assert world.last()[2] == () and world.dispatch() == []


@pytest.mark.parametrize("front", ["P/", "Akten/"])
def test_blocked_folder_stays_blocked_with_a_known_place_in_front(world, front):
    projects, _, _ = _own_volumes(world, exclude=["**/Personal"])
    _put(projects / "2024" / SECRET)
    _ask(world, f"{front}2024/{SECRET}")
    _nothing_sent(world)


@pytest.mark.parametrize(
    ("folder", "way", "rest"),
    [
        ("P:\\", "P/a/x.pdf", [("a", "x.pdf")]),
        ("\\\\server\\P", "P/a/x.pdf", [("a", "x.pdf")]),
        ("\\\\server\\P", "server/P/a/x.pdf", [("a", "x.pdf")]),
        ("P:\\Daten", "Daten", []),
        ("P:\\Daten", "a/x.pdf", []),
    ],
)
def test_drive_and_share_are_parts_of_the_volume(folder, way, rest):
    assert send._behind_end(tuple(way.split("/")), PureWindowsPath(folder)) == rest


# Without a usable key: searched as before.


def _broken(world, dossier: Path, text: str) -> None:
    dossier_key.file(dossier).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("key", ["none", "json", "id", "field", "path", "foreign", "relative"])
def test_without_a_usable_key_it_is_searched_as_before(world, key):
    projects, _, _ = _own_volumes(world)
    foreign = {"foreign": world.locations.root / "fremd" / CASE, "relative": Path(CASE)}
    if key == "none":
        (world.locations.memory / "Akten" / CASE).mkdir(parents=True)
    else:
        dossier = _dossier(world, CASE, foreign.get(key))
        texts = {
            "json": "{",
            "id": '{"path": "x"}',
            "field": f'{{"dossier_id": "{DOSSIER_ID}", "path": 1}}',
        }
        if key in texts:
            _broken(world, dossier, texts[key])
    path = _put(projects / "Akten" / CONTRACT)
    _goes(world, path, f"Akten/{CONTRACT}")


@pytest.mark.parametrize(
    "way",
    [
        "Akten/gibt es nicht/x.pdf",
        "Akten/Hinweis.md/x.pdf",
        "Akten/x.pdf",
        "Akten",
        "Akten/" + "n" * 300 + "/x.pdf",
        "n" * 300 + "/x.pdf",
        "Akten/a?b/x.pdf",
        "a\x00b/x.pdf",
    ],
)
def test_way_over_no_dossier_is_missing_and_does_not_wait(world, way):
    """What the AI invents never looks like an unreachable memory."""
    _own_volumes(world)
    _put(world.locations.memory / "Akten" / "Hinweis.md")
    query = _query(world)
    hit, refuse, _ = send.search(query, [way])
    assert hit == [] and [entry.code for entry in refuse] == ["missing"]


def _query(world) -> send.Query:
    return send.Query(
        round=world.round(),
        book=None,
        log_folder=world.locations.log_folder,
        channel=CHANNEL,
        identifier=BOSS,
        attachment_mb=20,
    )


@pytest.mark.parametrize("front", ["Akten/", ""])
def test_unreadable_memory_waits(world, monkeypatch, front):
    projects, _, _ = _own_volumes(world)
    _put(projects / CONTRACT)
    _dossier(world, CASE, projects / CASE)

    def refused(_dossier):
        raise PermissionError(errno.EACCES, "refused")

    monkeypatch.setattr(send.dossier_key, "read", refused)
    with pytest.raises(domain.Environment, match="Memory unreadable"):
        send.search(_query(world), [front + CONTRACT])


def test_missing_memory_waits(world):
    projects, _, _ = _own_volumes(world)
    _put(projects / CONTRACT)
    query = _query(world)
    world.locations.memory.rename(world.locations.memory.with_name("weg"))
    with pytest.raises(domain.Environment, match="Memory unreadable"):
        send.search(query, [f"Akten/{CONTRACT}"])


# The key is trusted no more than the AI.


@pytest.mark.parametrize("front", ["Akten/", ""])
@pytest.mark.parametrize("way", ["outside", "up", "up_inside"])
def test_key_never_leads_out_of_the_volumes(world, front, way):
    projects, _, _ = _own_volumes(world)
    _put(world.locations.root / "geheim" / CASE / "x.pdf")
    _put(projects / "Andere" / "x.pdf")
    place = {
        "outside": world.locations.root / "geheim" / CASE,
        "up": projects.joinpath("..", "..", "geheim", CASE),
        "up_inside": projects.joinpath("a", "..", "Andere"),
    }[way]
    dossier = _dossier(world, CASE, projects)
    _broken(world, dossier, json.dumps({"dossier_id": DOSSIER_ID, "path": str(place)}))
    _missing(world, f"{front}{CASE}/x.pdf")


@pytest.mark.parametrize("front", ["Akten/", ""])
def test_rest_of_the_way_never_leads_out(world, front):
    projects, _, _ = _own_volumes(world)
    _put(world.locations.root / "geheim.pdf")
    _dossier(world, CASE, projects / CASE)
    text = _ask(world, f"{front}{CASE}/../../../geheim.pdf")
    assert "„..“ im Pfad" in text and world.last()[2] == ()


def test_link_in_the_case_never_leads_out(world):
    projects, _, _ = _own_volumes(world)
    secret = _put(world.locations.root / "geheim" / "x.pdf")
    _link(projects / CASE / "Link", secret.parent)
    _dossier(world, CASE, projects / CASE)
    _missing(world, f"Akten/{CASE}/Link/x.pdf")


@pytest.mark.parametrize("front", ["Akten/", ""])
@pytest.mark.parametrize("place", [CASE, f"{CASE}/Personal"])
def test_blocked_folder_stays_blocked_over_the_key(world, front, place):
    projects, _, _ = _own_volumes(world, exclude=["**/Personal"])
    _put(projects / SECRET)
    _dossier(world, CASE, projects / place)
    _ask(world, f"{front}{CASE}/{SECRET.removeprefix(f'{place}/')}")
    _nothing_sent(world)


@pytest.mark.skipif(os.name != "nt", reason="only Windows reads a colon in a name as a stream")
def test_a_colon_in_the_key_is_no_way_to_a_file(world):
    projects, _, _ = _own_volumes(world, exclude=["**/Personal"])
    _put(projects / SECRET)
    _dossier(world, CASE, f"{projects / CASE / 'Personal'}::$INDEX_ALLOCATION")
    _missing(world, f"Akten/{CASE}/akte.pdf")


# Free folders have no key.


@pytest.mark.parametrize("above", [(), ("server", "Daten", "Firma")])
def test_free_folder_goes_wherever_the_volume_lies(world, above):
    _, _, general = _own_volumes(world, *above)
    path = _put(general / "Formulare" / "Urlaub" / "antrag.pdf")
    _goes(world, path, f"{GENERAL}/Formulare/Urlaub/antrag.pdf")


def test_free_folder_on_a_further_volume(world):
    """Further volumes stand in front of the folder; the first one has a folder of the same name."""
    first, second = _store(world, "R"), _store(world, "tief", "S")
    _sources(world, [(GENERAL, first, ""), (GENERAL, second, "Technik")])
    _put(first / "Formulare" / "antrag.pdf", b"andere")
    path = _put(second / "Formulare" / "antrag.pdf")
    _goes(world, path, f"{GENERAL}/Technik – Formulare/antrag.pdf")


def test_free_folder_without_the_folder_of_its_source_in_front(world):
    """The AI leaves out the folder of the source: a further volume and a loose file."""
    first, second = _store(world, "tief", "R"), _store(world, "tief", "S")
    _sources(world, [(GENERAL, first, ""), (GENERAL, second, "Technik")])
    path = _put(second / "Formulare" / "antrag.pdf")
    loose = _put(first / "Scan.pdf")
    ways = ("Technik – Formulare/antrag.pdf", "R (lose Dateien)/Scan.pdf")
    find = [send.search(_query(world), [way])[0] for way in ways]
    assert [[hit.path for hit in hits] for hits in find] == [[path], [loose]]


def test_folder_without_number_of_a_case_volume(world):
    projects = _store(world, "tief", "P")
    volumes = [("Projekt", projects, ""), (GENERAL, _store(world, "R"), "")]
    _sources(world, volumes, without_number="general")
    path = _put(projects / "Vorlagen" / "brief.pdf")
    _goes(world, path, f"{GENERAL}/P – Vorlagen/brief.pdf")


@pytest.mark.parametrize("number", [0, 1])
def test_loose_file(world, number):
    roots = _store(world, "R"), _store(world, "tief", "S")
    _sources(world, [(GENERAL, roots[0], ""), (GENERAL, roots[1], "Technik")])
    path = _put(roots[number] / "preise.pdf")
    label = ("R", "Technik")[number]
    _goes(world, path, f"{GENERAL}/{label} (lose Dateien)/preise.pdf")


@pytest.mark.parametrize("way", ["Technik – ../S/a/x.pdf", f"{GENERAL}/Technik – ../S/a/x.pdf"])
def test_up_behind_the_name_of_a_volume_never_counts(world, way):
    """`Technik – ..` is no `..` for `rel_path_check`; without the name of the volume it is."""
    _sources(world, [(GENERAL, _store(world, "R"), ""), (GENERAL, _store(world, "S"), "Technik")])
    _put(_store(world, "S", "a", "x.pdf"))
    _missing(world, way)


def test_blocked_free_folder_stays_blocked(world):
    _, _, general = _own_volumes(world)
    _put(general / "Personal" / "akte.pdf")
    config = world.locations.config_read()
    config["storage"]["sources"][2]["exclude"] = ["Personal"]
    world.locations.config_write(config)
    _ask(world, f"{GENERAL}/Personal/akte.pdf")
    _nothing_sent(world)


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
    """`send.enabled` off (or a channel that sends no files): no file, no list; if the AI
    named files, a fixed sentence says so (alone if there is no text); without files the
    answer stays as it is and without text the message stays quiet."""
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
    world.question()
    world.ai("Der Vertrag gilt bis Ende März.")
    world.question()
    world.ai("")
    balance = world.run()
    off = "Dateien werden auf diesem Weg nicht verschickt."
    assert world.sent == [
        (BOSS, f"Der Vertrag liegt im Ordner Verträge.\n\n{off}", ()),
        (BOSS, off, ()),
        (BOSS, "Der Vertrag gilt bis Ende März.", ()),
    ]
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
