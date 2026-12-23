"""Add-on `telegram`, sending originals (level B): one pass of the watcher against the Telegram
stand-in, the test connector and a file store in the test folder — never the real Telegram.

After the text the file goes as a document (`sendDocument`, form) to the same chat, only to the
verified identifier (latch d); the limit is `telegram.attachment_mb`. The stand-in knows
`sendDocument` here through a subclass that takes the form apart like Telegram.
"""

import json
import logging
import urllib.request
from email.parser import BytesParser
from email.policy import HTTP

import pytest

from tests import connector_example
from tests.environment import telegram_replace
from tests.environment.telegram_world import BOSS, FOREIGN, T0, TelegramWorld
from vbkb.addons import questions
from vbkb.addons import telegram as addon
from vbkb.addons.questions import channel as interface
from vbkb.addons.questions import state, watcher
from vbkb.addons.telegram import bot, channel
from vbkb.storage import ledger

CONTRACT = "1001_Halle/Verträge/Übergabe.pdf"
CONTENT = b"%PDF-1.4 Uebergabeprotokoll"


def _form_read(query: urllib.request.Request) -> dict[str, tuple[str | None, bytes]]:
    """The form like a server: field → (file name, content)."""
    header = f"Content-Type: {query.headers['Content-type']}\r\n\r\n".encode()
    message = BytesParser(policy=HTTP).parsebytes(header + query.data)
    return {
        part.get_param("name", header="content-disposition"): (
            part.get_filename(),
            part.get_payload(decode=True),
        )
        for part in message.iter_parts()
    }


class WithDocuments(telegram_replace.TelegramReplace):
    """The stand-in with `sendDocument`; `document_status` makes it fail for a chat."""

    def __init__(self) -> None:
        super().__init__()
        self.documents: list[tuple[str, str, bytes]] = []
        self.document_status: dict[str, int] = {}

    def _open(self, query, timeout=None, context=None):
        address = query.full_url if isinstance(query, urllib.request.Request) else query
        if not address.endswith("/sendDocument"):
            return super()._open(query, timeout, context)
        fields = _form_read(query)
        chat = fields["chat_id"][1].decode("utf-8")
        name, content = fields["document"]
        self.queries.append(telegram_replace.Query("sendDocument", {}, timeout, context, address))
        if f"/bot{self.key}/" not in address:
            raise telegram_replace._http_error(address, 401, "Unauthorized")
        if chat in self.document_status:
            raise telegram_replace._http_error(address, self.document_status[chat], "Forbidden")
        self.documents.append((chat, name, content))
        answer = {"ok": True, "result": {"message_id": 1, "chat": {"id": int(chat)}}}
        return telegram_replace._Answer(json.dumps(answer).encode("utf-8"))


@pytest.fixture
def world(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=watcher.__name__)
    world = TelegramWorld.create(tmp_path, monkeypatch)
    world.telegram = WithDocuments().insert(monkeypatch)
    world.a_places({"ai": {"connector": connector_example.NAME}})
    _ai(world, "Hier das Protokoll.", CONTRACT)
    with connector_example.mounted():
        yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


def _ai(world: TelegramWorld, text: str, *files: str) -> None:
    lines = ["=== files", *(f"file: {file}" for file in files)] if files else []
    answer = "\n".join([*lines, "=== answer", text, "=== end"])
    world.a_places({connector_example.ADDON: {"answer": answer}})


def _file(world: TelegramWorld, rel_path: str = CONTRACT, content: bytes = CONTENT):
    path = world.locations.volume("Projekt") / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _ledger(world: TelegramWorld) -> ledger.Ledger:
    return ledger.open_ledger(
        world.locations.log_folder,
        addons=addon.ADDON_TYPES,
        tables=(*addon.TABLES, *questions.TABLES),
    )


def _cycle(world: TelegramWorld) -> watcher.Balance:
    book = _ledger(world)
    if state.read_pointer(book, addon.TABLES[0]) is None:
        state.read_pointer_set(book, addon.TABLES[0], "0:")
    return watcher.tasks(addon.ADDON, channel.access, world.locations.config)


def test_a_hit_comes_as_a_document_after_the_text(world):
    path = _file(world)
    world.telegram.text("Schick mir das Übergabeprotokoll von 1001", date=T0)
    assert _cycle(world).answered == 1
    ((target, text),) = world.telegram.sent
    assert target == str(BOSS) and text.startswith("Hier das Protokoll.\n\nAnbei: Übergabe.pdf")
    assert world.telegram.documents == [(str(BOSS), "Übergabe.pdf", CONTENT)]
    methods = [a.method for a in world.telegram.queries if a.method.startswith("send")]
    assert methods == ["sendMessage", "sendDocument"]
    lines = [dict(z.values) for z in ledger.addon_lines(_ledger(world), questions.DISPATCH)]
    assert [(z["channel"], z["identifier"], z["path"]) for z in lines] == [
        ("telegram", str(BOSS), str(path))
    ]


def test_bot_blocked_on_the_document_is_skipped(world):
    """403 on the document (bot blocked) is permanent: skipped, nothing counted."""
    _file(world)
    world.telegram.text("Protokoll 1001?", date=T0)
    world.telegram.document_status[str(BOSS)] = 403
    balance = _cycle(world)
    assert balance.skipped == 1
    assert ledger.addon_lines(_ledger(world), questions.DISPATCH) == []


def test_too_large_for_telegram(world):
    world.a_places({"telegram": {"attachment_mb": 1}})
    _file(world, content=b"x" * 1_000_001)
    world.telegram.text("Protokoll 1001?", date=T0)
    _cycle(world)
    assert world.telegram.documents == []
    assert "zu groß" in world.telegram.sent[0][1]


def test_sending_only_to_the_list(world):
    """Latch d: a document never goes to an identifier outside the list."""
    world.telegram.text("Protokoll?", from_=FOREIGN, name="foreign", date=T0)
    attachment = interface.Attachment(name="Übergabe.pdf", content=CONTENT)
    with channel.access(world.round(), world.secrets_file).open() as open_:
        (incoming,) = open_.fetch("0:")
        with pytest.raises(interface.TargetNotAllowed):
            open_.answer(str(FOREIGN), "Anbei", incoming, attachments=[attachment])
    assert world.telegram.documents == [] and world.telegram.sent == []


def test_form_carries_field_names_and_content():
    """The form is readable for any server; a quotation mark in the name breaks nothing."""
    query = urllib.request.Request(
        "https://api.telegram.org/botx/sendDocument",
        data=bot.form("limit1", {"chat_id": "4711"}, ("document", 'a"b.pdf', b"\x00\xff")),
        headers={"Content-Type": "multipart/form-data; boundary=limit1"},
    )
    assert _form_read(query) == {
        "chat_id": (None, b"4711"),
        "document": ("a%22b.pdf", b"\x00\xff"),
    }


def test_access_names_the_limit(world):
    assert channel.access(world.round(), world.secrets_file).attachment_mb == 50
