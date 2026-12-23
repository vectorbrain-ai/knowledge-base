"""Add-on `mobile_upload`, intake: an attachment sent from on the road ends up checked in the
file store.

One pass of the watcher of `questions` with a channel stand-in, the test connector (never
`claude`) as the AI that only proposes the target, and a file store in the test folder
(volumes `Projekte` and `Angebote` from `tests.environment.locations`). Checked: valid upload;
target exists (no overwriting); extension not allowed; macro Office; ZIP stays ZIP; target
outside; locked identifier; size; cap; without the add-on attachments are silently skipped.
"""

import dataclasses
import io
import logging
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons import mobile_upload, questions
from vbkb.addons.mobile_upload import file_check, intake, key
from vbkb.addons.questions import channel, state, watcher
from vbkb.base import checksum, clock
from vbkb.config import module_directory, settings
from vbkb.storage import file_store, ledger

CHANNEL = "test"
BOSS = "4711"
SECONDARY = "4712"
ITEMS = ({"identifier": BOSS, "name": "Chef"}, {"identifier": SECONDARY, "name": "Zweite"})
BEGINNING = datetime(2026, 12, 12, 8, 0, 0)
# As in the folder listing: path relative to the volume of the kind (here `Projekte`).
FOLDER = "1001/Verträge"
TARGET = FOLDER
PDF = b"%PDF-1.4 unterschriebener Vertrag"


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
    """A channel without network; what is sent is in `sent`."""

    def __init__(self, items) -> None:
        super().__init__(items)
        self.incoming: list[channel.Message] = []
        self.sent: list[tuple[str, str]] = []

    def fetch(self, mark):
        return [n for n in self.incoming if int(n.mark) > int(mark)]

    def newest_mark(self):
        return (self.incoming[-1].mark, "") if self.incoming else ("0", "")

    def _send(self, target, text, reference):
        self.sent.append((target, text))


def docx(*names: str) -> bytes:
    """An Office document in ZIP format with these parts."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        for name in names:
            archive.writestr(name, "content")
    return buffer.getvalue()


def ole(*cache: str) -> bytes:
    """The beginning of an old Office document (compound file) with these storage names."""
    header = bytes.fromhex("d0cf11e0a1b11ae1") + bytes(504)
    return header + b"".join(name.encode("utf-16-le") + bytes(8) for name in cache)


class World:
    def __init__(
        self,
        locations: test_locations.Locations,
        fake_clock: FakeClock,
        caplog,
        incoming_folder: Path,
    ) -> None:
        self.locations = locations
        self.fake_clock = fake_clock
        self.caplog = caplog
        self.incoming_folder = incoming_folder
        self.channel = ReplaceChannel(ITEMS)
        self.ai_plan: list[str] = []
        self.jobs: list[str] = []
        self.connector = dataclasses.replace(connector_example.CONNECTOR, launch=self._launch)
        self.mark = 10
        self.with_addon = True

    # File store and inbox
    def folder(self, rel_path: str = FOLDER, kind: str = "Projekt") -> Path:
        path = self.locations.volume(kind) / rel_path
        path.mkdir(parents=True, exist_ok=True)
        return path

    def attachment(self, name: str, content: bytes = PDF) -> Path:
        path = self.incoming_folder / f"{self.mark + 1}" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def message(self, *attachments: Path, text="Leg das unter 1001 ab", sender=BOSS) -> None:
        self.mark += 1
        self.channel.incoming.append(
            watcher.Incoming(
                mark=str(self.mark), sender=sender, text=text, attachments=tuple(attachments)
            )
        )

    def ai(self, target: str = TARGET, raw: str | None = None) -> None:
        self.ai_plan.append(raw if raw is not None else f"=== target\nfolder: {target}\n=== end")

    def _launch(self, round_, job):
        self.jobs.append(job.text)
        return domain.AiAnswer(text=self.ai_plan.pop(0) if self.ai_plan else "{}")

    # Config, ledger
    def a_places(self, change: dict) -> None:
        self.locations.config_change(change)

    def round(self):
        return settings.for_round(
            settings.start(self.locations.config),
            addons=questions.SETTINGS + mobile_upload.SETTINGS + connector_example.SETTINGS,
        )

    @contextmanager
    def book(self):
        open_ = ledger.open_ledger(
            self.locations.log_folder,
            addons=[state.message_type(CHANNEL), *mobile_upload.ADDON_TYPES],
            tables=[state.read_pointer_table(CHANNEL), *questions.TABLES],
        )
        try:
            yield open_
        finally:
            ledger.close(open_)

    def storage(self) -> list[intake.Storage]:
        with self.book() as book:
            return intake.storage(book)

    def attempts(self) -> list[domain.Attempt]:
        with self.book() as book:
            return ledger.attempts(book, types=[key.STORAGE])

    # Watcher
    @contextmanager
    def _open(self):
        yield self.channel

    def run(self) -> watcher.Balance:
        access = watcher.Access(channel=CHANNEL, items=ITEMS, open=self._open)
        with self.book() as book:
            if state.read_pointer(book, state.read_pointer_table(CHANNEL)) is None:
                state.read_pointer_set(book, state.read_pointer_table(CHANNEL), "10")
            context = watcher.Context(
                round=self.round(),
                book=book,
                connector=self.connector,
                attachments=mobile_upload.ATTACHMENTS if self.with_addon else None,
            )
            return watcher.cycle(access, context)

    # Observing
    def answer(self) -> str:
        (target, text) = self.channel.sent[-1]
        assert target == BOSS
        return text

    def files(self, kind: str = "Projekt") -> list[str]:
        root = self.locations.volume(kind)
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())

    def lines(self, part: str = "") -> list[str]:
        return [
            r.getMessage()
            for r in self.caplog.records
            if r.name == intake.__name__ and part in r.getMessage()
        ]


@pytest.fixture
def fake_clock(monkeypatch):
    posed = FakeClock()
    monkeypatch.setattr(clock, "now", posed)
    monkeypatch.setattr(clock, "monotonic", posed.monotonic)
    return posed


@pytest.fixture
def world(tmp_path, fake_clock, caplog):
    caplog.set_level(logging.INFO, logger=intake.__name__)
    caplog.set_level(logging.INFO, logger=watcher.__name__)
    reason = {
        "ai": {"connector": ""},
        "features": {"addons": [questions.ADDON, mobile_upload.ADDON]},
    }
    locations = test_locations.fresh_locations(tmp_path / "world", config=reason, example=False)
    yield World(locations, fake_clock, caplog, tmp_path / "incoming")
    ledger.close(ledger.open_ledger(locations.log_folder))


# --- Valid upload -----------------------------------------------------------------------------


def test_valid_upload_lands_in_file_store_and_reply_names_full_path(world):
    """The AI only proposes the target; the file is stored without AI, unchanged, and the reply
    names the full path. The upload is in the ledger and in the log as an attempt of the
    add-on type."""
    folder = world.folder()
    world.message(world.attachment("vertrag.pdf"), text="Sortier das als Vertrag unter 1001 ein")
    world.ai(TARGET)
    balance = world.run()
    target = folder / "vertrag.pdf"
    assert target.read_bytes() == PDF
    assert balance.answered == 1
    assert str(target) in world.answer()
    (storage,) = world.storage()
    assert (storage.identifier, storage.channel, storage.source, storage.target) == (
        BOSS,
        CHANNEL,
        "vertrag.pdf",
        str(target),
    )
    assert storage.checksum == checksum.from_bytes(PDF)
    assert storage.time == BEGINNING
    (line,) = world.lines("STORED")
    assert BOSS in line and str(target) in line and CHANNEL in line


def test_english_answers_in_english(world):
    """With language `en`: the replies to the sender are in English."""
    world.locations.config_change({"language": "en"})
    folder = world.folder()
    world.message(world.attachment("vertrag.pdf"), world.attachment("setup.exe"))
    world.ai(TARGET)
    world.ai(TARGET)
    world.run()
    answer = world.answer()
    assert f"Filed: {folder / 'vertrag.pdf'}" in answer
    assert "Not filed: setup.exe — executable file, never accepted" in answer


def test_ai_request_names_text_files_and_folder_listing(world):
    world.folder()
    world.message(world.attachment("vertrag.pdf"), text="Vertrag zu 1001")
    world.ai(TARGET)
    world.run()
    (job,) = world.jobs
    assert "Vertrag zu 1001" in job and "vertrag.pdf" in job
    assert "_Folder_Directory.txt" in job and str(world.locations.memory) in job
    assert "=== target\nfolder: <" in job and "JSON only" not in job
    assert job.rstrip().endswith("write the line `=== end`.")


def test_request_is_english_and_names_no_language(world):
    """The request is in English; it names no language, because a path is never translated."""
    world.locations.config_change({"language": "de"})
    world.folder()
    world.message(world.attachment("vertrag.pdf"), text="")
    world.ai(TARGET)
    world.run()
    (job,) = world.jobs
    assert "German" not in job
    assert "(no text)" in job
    assert "Suche" not in job


def test_target_with_backslashes_and_on_second_volume(world):
    """`\\` separates like `/`; the search runs under every volume of the file store."""
    folder = world.folder("2002/Unterlagen", kind="Angebot")
    world.message(world.attachment("vertrag.pdf"))
    world.ai("2002\\Unterlagen")
    world.run()
    assert (folder / "vertrag.pdf").read_bytes() == PDF


def test_several_attachments_one_ai_question_per_file_one_line(world):
    folder = world.folder()
    world.message(
        world.attachment("a.pdf"), world.attachment("b.png", b"\x89PNG"), world.attachment("c.exe")
    )
    world.ai(TARGET)
    world.run()
    assert len(world.jobs) == 1
    assert sorted(p.name for p in folder.iterdir()) == ["a.pdf", "b.png"]
    answer = world.answer()
    assert str(folder / "a.pdf") in answer and str(folder / "b.png") in answer
    assert "c.exe" in answer and "nicht abgelegt" in answer.lower()


# --- Target exists ----------------------------------------------------------------------------


def test_existing_target_is_never_overwritten(world):
    folder = world.folder()
    (folder / "vertrag.pdf").write_bytes(b"old")
    world.message(world.attachment("vertrag.pdf"))
    world.ai(TARGET)
    world.run()
    assert (folder / "vertrag.pdf").read_bytes() == b"old"
    assert sorted(p.name for p in folder.iterdir()) == ["vertrag.pdf"]
    answer = world.answer()
    assert "vertrag.pdf" in answer and "liegt schon" in answer
    assert world.storage() == []


def test_missing_folder_nothing_created(world):
    world.folder()
    world.message(world.attachment("vertrag.pdf"))
    world.ai("1001/Neu")
    world.run()
    assert not (world.locations.volume("Projekt") / "1001" / "Neu").exists()
    assert world.files() == []
    assert "1001/Neu" in world.answer()


def test_ai_without_target_nothing_filed(world):
    world.folder()
    world.message(world.attachment("vertrag.pdf"))
    world.ai(raw="Ich lege es unter 1001 ab.")
    world.run()
    world.message(world.attachment("vertrag.pdf"))
    world.ai("")
    world.run()
    assert world.files() == []
    assert len(world.channel.sent) == 2
    assert all("kein Ziel" in text for _, text in world.channel.sent)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        '{"target": "1001/Verträge"}',
        "folder: 1001/Verträge",
        "=== end",
        "=== target\n=== end",
        "=== target\nfolder: 1001/Verträge",
        "=== target\nfolder: 1001/Verträge\n=== target",
        "=== target\nfolder: 1001/Verträge\nfolder: 1001\n=== end",
        "=== target\nfolder: 1001/Verträge\nfolder: 1001/Verträge\n=== end",
        "=== target\nfolder: 1001\n/Verträge\n=== end",
        "=== target\nfolder: 1001/Verträge\n=== target\nfolder: 1001\n=== end",
        "=== target\nfolder: 1001/Verträge\n=== other\nfolder: 1001\n=== end",
        "=== target\nfolder: 1001/Verträge\n=== end\nfolder: 1001",
        "folder: 1001\n=== target\nfolder: 1001/Verträge\n=== end",
        "=== target: 1001\n=== target\nfolder: 1001/Verträge\n=== end",
        "=== target 1001/Verträge\n=== target\nfolder: 1001\n=== end",
        "=== target\nThe folder is 1001/Verträge.\n=== end",
    ],
)
def test_ambiguous_target_counts_as_none(world, raw):
    """The folder counts only with exactly one `folder:` line with content, the closing line, an
    undamaged block and nothing in a wrong place. Otherwise an answer at once, no waiting."""
    world.folder()
    world.message(world.attachment("vertrag.pdf"))
    world.ai(raw=raw)
    world.run()
    assert world.files() == []
    assert len(world.jobs) == 1 and "kein Ziel" in world.answer()


@pytest.mark.parametrize(
    "raw",
    [
        "```\n=== target\nfolder: 1001/Verträge\n=== end\n```",
        "I found it.\n\n=== target\nfolder: 1001/Verträge\n\n=== end",
        "=== target\nfolder:\nfolder: 1001/Verträge\n=== end",
    ],
)
def test_clear_target_counts_also_with_something_around_it(world, raw):
    folder = world.folder()
    world.message(world.attachment("vertrag.pdf"))
    world.ai(raw=raw)
    world.run()
    assert (folder / "vertrag.pdf").read_bytes() == PDF


# --- File types -------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["program.exe", "notiz.txt", "script.ps1", "without_extension"])
def test_extension_not_allowed(world, name):
    """Only the positive list; no extension never passes. The AI is not even asked."""
    world.folder()
    world.message(world.attachment(name))
    world.run()
    assert world.files() == []
    assert world.jobs == []
    assert name in world.answer() and "nicht abgelegt" in world.answer().lower()


def test_executable_never_even_if_list_names_it(world):
    world.a_places({"mobile_upload": {"file_type": ["pdf", "exe", "docm"]}})
    world.folder()
    world.message(
        world.attachment("program.exe", b"MZ\x90\x00"), world.attachment("letter.docm", docx())
    )
    world.run()
    assert world.files() == []


def test_executable_under_wrong_extension_never(world):
    world.folder()
    world.message(world.attachment("rechnung.pdf", b"MZ\x90\x00 Programm"))
    world.run()
    assert world.files() == []
    assert "rechnung.pdf" in world.answer()


def test_uppercase_extension_is_accepted(world):
    folder = world.folder()
    world.message(world.attachment("SCAN.PDF"))
    world.ai(TARGET)
    world.run()
    assert (folder / "SCAN.PDF").is_file()


# --- Macro Office -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("tabelle.xlsm", docx("xl/workbook.xml")),
        ("brief.docx", docx("word/document.xml", "word/vbaProject.bin")),
        ("folien.pptx", docx("ppt/presentation.xml", "ppt/vbaProject.bin")),
        ("brief.doc", ole("Root Entry", "WordDocument", "Macros", "VBA")),
        ("tabelle.xls", ole("Root Entry", "Workbook", "_VBA_PROJECT_CUR")),
    ],
)
def test_office_with_macros_never(world, name, content):
    """Macros by extension or by content (also disguised as `.docx`); never stored."""
    world.folder()
    world.message(world.attachment(name, content))
    world.run()
    assert world.files() == []
    assert name in world.answer() and "Makro" in world.answer()


def test_office_without_macros_accepted(world):
    folder = world.folder()
    world.message(
        world.attachment("brief.docx", docx("word/document.xml")),
        world.attachment("alt.doc", ole("Root Entry", "WordDocument")),
    )
    world.ai(TARGET)
    world.run()
    assert sorted(p.name for p in folder.iterdir()) == ["alt.doc", "brief.docx"]


def test_office_zip_format_that_is_no_zip_is_not_accepted(world):
    world.folder()
    world.message(world.attachment("brief.docx", b"kein zip"))
    world.run()
    assert world.files() == []


@pytest.mark.parametrize("name", ["brief.doc", "tabelle.xls", "plan.pdf", "unterlagen.zip"])
def test_office_zip_format_with_macros_never_under_any_extension(world, name):
    """An Office file in ZIP format with `vbaProject.bin` is never accepted, whatever
    extension it arrives with."""
    world.folder()
    world.message(world.attachment(name, docx("word/document.xml", "word/vbaProject.bin")))
    world.ai(TARGET)
    world.run()
    assert world.files() == []
    assert name in world.answer() and "Makro" in world.answer()


def test_office_zip_format_with_broken_part_name_is_rejected(world):
    """Not a valid ZIP (here a part name that is not UTF-8 although the ZIP says
    it is) → rejected, with a reply; the message does not wait."""
    world.folder()
    content = docx("word/document.xml", "word/ää.xml")
    content = content.replace("word/ää.xml".encode(), b"word/\xff\xfe\xff\xfe.xml")
    world.message(world.attachment("brief.docx", content))
    world.ai(TARGET)
    world.run()
    assert world.files() == []
    assert "brief.docx" in world.answer()


# --- ZIP stays ZIP ----------------------------------------------------------------------------


def test_zip_stays_zip(world):
    """A ZIP is accepted but never unpacked — even with programs inside; afterwards the file is
    byte for byte the one that was sent, and nothing lies next to it."""
    folder = world.folder()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("plaene/plan.pdf", "%PDF")
        archive.writestr("program.exe", "MZ")
    content = buffer.getvalue()
    world.message(world.attachment("unterlagen.zip", content))
    world.ai(TARGET)
    world.run()
    assert [p.name for p in folder.iterdir()] == ["unterlagen.zip"]
    assert (folder / "unterlagen.zip").read_bytes() == content
    assert world.files() == ["1001/Verträge/unterlagen.zip"]


# --- Target outside ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("target", "code"),
    [
        ("../../outside", "up"),
        ("1001/../../../outside", "up"),
        ("C:/Windows", "absolute"),
        ("/etc", "absolute"),
        ("\\\\rechner\\freigabe", "absolute"),
    ],
)
def test_target_outside_nothing_filed(world, target, code):
    world.folder()
    outside = world.locations.file_store.parent / "outside"
    outside.mkdir()
    world.message(world.attachment("vertrag.pdf"))
    world.ai(target)
    world.run()
    assert list(outside.iterdir()) == []
    assert world.files() == []
    assert "nicht abgelegt" in world.answer().lower()
    (line,) = world.lines("TARGET REFUSED")
    assert line.endswith(f": {code}")


# --- Locked identifier ------------------------------------------------------------------------


def test_locked_identifier_nothing_filed_no_ai(world):
    world.a_places({"mobile_upload": {"locked": [BOSS]}})
    world.folder()
    world.message(world.attachment("vertrag.pdf"))
    world.ai(TARGET)
    world.run()
    assert world.files() == []
    assert world.jobs == []
    assert "gesperrt" in world.answer()
    (line,) = world.lines("LOCKED")
    assert BOSS in line


def test_lock_applies_only_to_the_named_identifier(world):
    world.a_places({"mobile_upload": {"locked": [BOSS]}})
    folder = world.folder()
    world.message(world.attachment("vertrag.pdf"), sender=SECONDARY)
    world.ai(TARGET)
    world.run()
    assert (folder / "vertrag.pdf").is_file()


def test_lock_compares_like_the_latch(world):
    """Upper/lower case and whitespace do not count (as with the list of authorized senders)."""
    world.a_places({"mobile_upload": {"locked": [" Chef@Beispiel.test "]}})
    world.folder()
    world.ai(TARGET)
    with world.book() as book:
        job = attachment_job(world, book, "chef@beispiel.TEST", world.attachment("a.pdf"))
        text = mobile_upload.accept(job)
    assert "gesperrt" in text and world.files() == [] and world.jobs == []


# --- Size and cap -----------------------------------------------------------------------------


def test_too_large(world):
    world.a_places({"mobile_upload": {"max_mb": 1}})
    world.folder()
    world.message(world.attachment("gross.pdf", b"%PDF" + bytes(file_check.MB)))
    world.run()
    assert world.files() == []
    assert world.jobs == []
    assert "gross.pdf" in world.answer() and "1 MB" in world.answer()


def test_cap_per_identifier_and_day(world, fake_clock):
    world.a_places({"mobile_upload": {"per_day": 2}})
    folder = world.folder()
    world.message(world.attachment("a.pdf"), world.attachment("b.pdf"), world.attachment("c.pdf"))
    world.ai(TARGET)
    world.run()
    assert sorted(p.name for p in folder.iterdir()) == ["a.pdf", "b.pdf"]
    assert "c.pdf" in world.answer() and "Obergrenze" in world.answer()
    world.message(world.attachment("d.pdf"))
    world.run()
    assert len(world.jobs) == 1
    assert "Obergrenze" in world.answer()
    world.message(world.attachment("e.pdf"), sender=SECONDARY)
    world.ai(TARGET)
    world.run()
    assert (folder / "e.pdf").is_file()
    fake_clock.further(days=1)
    world.message(world.attachment("f.pdf"))
    world.ai(TARGET)
    world.run()
    assert (folder / "f.pdf").is_file()


def test_cap_zero_means_never(world):
    world.a_places({"mobile_upload": {"per_day": 0}})
    world.folder()
    world.message(world.attachment("a.pdf"))
    world.run()
    assert world.files() == [] and world.jobs == []


# --- AI and file store ------------------------------------------------------------------------


def test_ai_unreachable_the_message_waits(world):
    world.connector = connector_example.connector(no=True)
    world.folder()
    world.message(world.attachment("vertrag.pdf"))
    balance = world.run()
    assert balance.abort and balance.mark == "10"
    assert world.channel.sent == [] and world.files() == []


def test_ai_too_slow_nothing_filed_with_reason(world, fake_clock):
    def slow(round_, job):
        fake_clock.further(seconds=500)
        return domain.AiAnswer(error_type=domain.AiErrorType.JOB, reason="Frist")

    world.connector = dataclasses.replace(connector_example.CONNECTOR, launch=slow)
    world.folder()
    world.message(world.attachment("vertrag.pdf"))
    balance = world.run()
    assert balance.answered == 1
    assert world.files() == []
    assert "vertrag.pdf" in world.answer()


def test_no_write_permission(world, monkeypatch):
    def denied(source, target, *, root):
        raise file_store.NotWritable("Zugriff verweigert")

    monkeypatch.setattr(file_store, "store", denied)
    world.folder()
    world.message(world.attachment("vertrag.pdf"))
    world.ai(TARGET)
    world.run()
    assert "Schreibrecht" in world.answer()
    assert world.storage() == []


# --- Without the add-on -----------------------------------------------------------------------


def test_without_the_addon_attachments_are_silently_skipped(world):
    """If `mobile_upload` is not switched on, the directory hands out no intake; the watcher
    silently skips the attachment (a question in the text stays a question)."""
    world.a_places({"features": {"addons": [questions.ADDON]}})
    _, directory = module_directory.read(settings.start(world.locations.config))
    assert directory.attachments is None
    world.with_addon = False
    world.folder()
    world.message(world.attachment("vertrag.pdf"), text="")
    balance = world.run()
    assert balance.quiet == 1
    assert world.channel.sent == [] and world.jobs == [] and world.files() == []


def test_with_the_addon_it_accepts_the_attachments(world):
    _, directory = module_directory.read(settings.start(world.locations.config))
    assert directory.attachments is mobile_upload.accept
    assert key.STORAGE in directory.addon_types


# --- Helpers ----------------------------------------------------------------------------------


def attachment_job(world: World, book, identifier: str, *files: Path) -> watcher.AttachmentJob:
    """The request that the intake watcher gives for a message with these attachments."""
    incoming = watcher.Incoming(mark="99", sender=identifier, text="store", attachments=files)
    return watcher.AttachmentJob(
        round=world.round(),
        connector=world.connector,
        book=book,
        run="probe-lauf",
        channel=CHANNEL,
        identifier=identifier,
        text=incoming.text,
        files=incoming.attachments,
        message=incoming,
    )
