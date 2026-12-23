"""Add-on `mail`, sending originals (tier B): one pass of the watcher against the replacement
servers for IMAP and SMTP, the test connector and a file store in the test folder.

The file goes as an attachment of the reply via `storage.mail_dispatch`, only to the checked
sender (latch d); the limit is `mail.attachment_mb`. A choice "2" comes by mail with the
secret code.
"""

import logging

import pytest

from tests import connector_example
from tests.environment.mail_world import BOSS, CODE, FOREIGN, T0, MailWorld, mail
from vbkb.addons import mail as addon
from vbkb.addons import questions
from vbkb.addons.mail import channel
from vbkb.addons.questions import channel as interface
from vbkb.addons.questions import state, watcher
from vbkb.storage import ledger

CONTRACT = "1001_Halle/Verträge/vertrag.pdf"
DRAFT = "1001_Halle/Verträge/vertrag_entwurf.pdf"
CONTENT = b"%PDF-1.4 unterschriebener Vertrag"


@pytest.fixture
def world(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=watcher.__name__)
    world = MailWorld.create(tmp_path, monkeypatch)
    world.a_places({"ai": {"connector": connector_example.NAME}})
    _ai(world, "Hier der Vertrag.", CONTRACT)
    with connector_example.mounted():
        yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


def _ai(world: MailWorld, text: str, *files: str) -> None:
    lines = ["=== files", *(f"file: {file}" for file in files)] if files else []
    answer = "\n".join([*lines, "=== answer", text, "=== end"])
    world.a_places({connector_example.ADDON: {"answer": answer}})


def _file(world: MailWorld, rel_path: str, content: bytes = CONTENT):
    path = world.locations.volume("Projekt") / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _ledger(world: MailWorld) -> ledger.Ledger:
    return ledger.open_ledger(
        world.locations.log_folder,
        addons=addon.ADDON_TYPES,
        tables=(*addon.TABLES, *questions.TABLES),
    )


def _cycle(world: MailWorld) -> watcher.Balance:
    book = _ledger(world)
    if state.read_pointer(book, addon.TABLES[0]) is None:
        state.read_pointer_set(book, addon.TABLES[0], f"10:555:{T0}")
    return watcher.tasks(addon.ADDON, channel.access, world.locations.config)


def _attachments(message) -> list[tuple[str, bytes]]:
    return [(part.get_filename(), part.get_content()) for part in message.iter_attachments()]


def test_a_hit_arrives_as_an_attachment_at_the_sender(world):
    """A hit by mail with attachment, to the checked sender, "Re: ..."; the text names
    file and case; the dispatch is recorded in `fragen_versand`."""
    path = _file(world, CONTRACT)
    world.store(mail(f"{CODE} Schick mir den Vertrag von 1001"), T0 + 11, uid=11)
    assert _cycle(world).answered == 1
    (message,) = world.smtp.messages
    assert message["To"] == BOSS and message["Subject"] == "Re: Stand"
    assert _attachments(message) == [("vertrag.pdf", CONTENT)]
    text = message.get_body(preferencelist=("plain",)).get_content()
    assert "Hier der Vertrag." in text and "Anbei: vertrag.pdf" in text and "1001_Halle" in text
    lines = [dict(z.values) for z in ledger.addon_lines(_ledger(world), questions.DISPATCH)]
    assert [(z["channel"], z["identifier"], z["path"]) for z in lines] == [
        ("mail", BOSS, str(path))
    ]


def test_several_then_choice_two_by_mail(world):
    """Several -> list without attachment; the reply "2" (with code, the quote of the list below)
    sends the second file, without AI."""
    _file(world, DRAFT, b"Entwurf")
    _file(world, CONTRACT)
    _ai(world, "Zwei Fassungen.", DRAFT, CONTRACT)
    world.store(mail(f"{CODE} Vertrag 1001?"), T0 + 11, uid=11)
    _cycle(world)
    (items,) = world.smtp.messages
    assert _attachments(items) == []
    assert "2. vertrag.pdf" in items.get_content()
    _ai(world, "Das darf nicht kommen.")
    world.store(mail(f"{CODE} 2\n\n> 1. vertrag_entwurf.pdf"), T0 + 12, uid=12)
    _cycle(world)
    secondary = world.smtp.messages[1]
    assert _attachments(secondary) == [("vertrag.pdf", CONTENT)]
    assert (
        "Das darf nicht kommen." not in secondary.get_body(preferencelist=("plain",)).get_content()
    )


def test_too_large_for_mail(world):
    """`mail.attachment_mb` 1: a larger file does not go out, the reply says why."""
    world.a_places({"mail": {"attachment_mb": 1}})
    _file(world, CONTRACT, b"x" * 1_500_000)
    world.store(mail(), T0 + 11, uid=11)
    _cycle(world)
    (message,) = world.smtp.messages
    assert _attachments(message) == [] and "zu groß" in message.get_content()


def test_dispatch_only_to_the_list(world):
    """Latch d: even with an attachment nothing goes out to a foreign address."""
    world.store(mail(sender=FOREIGN), T0 + 11, uid=11)
    round_ = world.round()
    attachment = interface.Attachment(name="vertrag.pdf", content=CONTENT)
    with channel.access(round_, world.secrets_file).open() as open_:
        (incoming,) = open_.fetch(f"10:555:{T0}")
        with pytest.raises(interface.TargetNotAllowed):
            open_.answer(FOREIGN, "Anbei", incoming, attachments=[attachment])
        open_.answer(BOSS, "Anbei", incoming, attachments=[attachment])
    (message,) = world.smtp.messages
    assert message["To"] == BOSS and _attachments(message) == [("vertrag.pdf", CONTENT)]


def test_access_names_the_limit(world):
    assert channel.access(world.round(), world.secrets_file).attachment_mb == 20
    world.a_places({"mail": {"attachment_mb": 25}})
    assert channel.access(world.round(), world.secrets_file).attachment_mb == 25
