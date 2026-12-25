import base64
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import mail_store
from vbkb_mail.formats import MailError
from vbkb_mail.settings import Settings

NOW = datetime(2026, 12, 25, 10, 0, 0)
HEADER = {
    "message_id": "1@example.com",
    "subject": "Offer: Riverside",
    "from": "Anna <anna@example.com>",
    "to": ["office@example.com"],
    "cc": [],
    "date": "2026-12-24T09:30:00.000Z",
}
EML = b"Subject: Offer\r\n\r\nText\r\n"


@pytest.fixture
def store(tmp_path):
    return Settings(tmp_path / "mails", tmp_path / "answers", 30)


def _attachment(name, content):
    encoded = base64.b64encode(content).decode()
    return {"name": name, "type": "application/pdf", "content": encoded}


def test_saves_mail_and_attachments(store):
    attachments = [
        _attachment("Plan 1.pdf", b"one"),
        _attachment("Plan 1.pdf", b"two"),
        _attachment("..\\PLAN_1.PDF", b"three"),
        {"name": "gone.pdf", "type": "application/pdf", "error": "deleted"},
        _attachment("empty.pdf", b""),
    ]
    folder = mail_store.save_mail(store, HEADER, EML, attachments, NOW)

    assert folder == store.mails / "2026-12-25_100000_Offer_Riverside"
    assert (folder / "mail.eml").read_bytes() == EML
    mail = json.loads((folder / "mail.json").read_text("utf-8"))
    entries = mail.pop("attachments")
    assert mail == {"kind": "mail", **HEADER}
    assert entries[0] == {"name": "Plan 1.pdf", "type": "application/pdf", "file": "Plan_1.pdf"}
    assert entries[1]["file"] == "Plan_1_2.pdf"
    assert entries[3] == attachments[3]
    contents = [
        (folder / "attachments" / entry["file"]).read_bytes()
        for entry in entries
        if "file" in entry
    ]
    assert contents == [b"one", b"two", b"three", b""]
    assert {path.name for path in folder.iterdir()} == {"mail.eml", "mail.json", "attachments"}
    assert mail_store.read_mail(folder) == {**mail, "attachments": entries}


def test_only_known_header_fields(store):
    folder = mail_store.save_mail(store, HEADER | {"extra": 1}, EML, [], NOW)
    assert set(mail_store.read_mail(folder)) == {"kind", *HEADER, "attachments"}


def test_same_second(store):
    names = [mail_store.save_mail(store, HEADER, EML, [], NOW).name for _ in range(3)]
    first = "2026-12-25_100000_Offer_Riverside"
    assert names == [first, first + "_2", first + "_3"]


@pytest.mark.parametrize(
    ("subject", "name"),
    [
        ("", "no_subject"),
        ("  ", "no_subject"),
        ("?! -- ...", "no_subject"),
        ("a" * 41, "a" * 40),
        ("../../x", "x"),
        ("Re: Offer no. 5 and the plans for Riverside", "Re_Offer_no._5_and_the_plans_for_Riversi"),
    ],
)
def test_folder_name(store, subject, name):
    folder = mail_store.save_mail(store, HEADER | {"subject": subject}, EML, [], NOW)
    assert folder == store.mails / f"2026-12-25_100000_{name}"
    assert mail_store.read_mail(folder)["subject"] == subject


@pytest.mark.parametrize("message_id", ["", " "])
def test_without_message_id_nothing_is_created(store, message_id):
    with pytest.raises(MailError) as caught:
        mail_store.save_mail(store, HEADER | {"message_id": message_id}, EML, [], NOW)
    assert caught.value.code == "no_message_id"
    assert not store.mails.exists()


def test_failure_leaves_an_incomplete_folder(store, monkeypatch):
    write = Path.write_bytes

    def fail(path, data):
        if path.name == "Plan.pdf":
            raise OSError("disk full")
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", fail)
    with pytest.raises(OSError, match="disk full"):
        mail_store.save_mail(store, HEADER, EML, [_attachment("Plan.pdf", b"x")], NOW)
    [folder] = store.mails.iterdir()
    assert (folder / "mail.eml").exists()
    assert not (folder / "mail.json").exists()
    with pytest.raises(MailError) as caught:
        mail_store.read_mail(folder)
    assert caught.value.code == "mail_unreadable"


@pytest.mark.skipif(os.name != "nt", reason="Windows marks downloaded files")
def test_files_carry_the_internet_mark(store):
    folder = mail_store.save_mail(store, HEADER, EML, [_attachment("Plan.pdf", b"x")], NOW)
    for path in (folder / "mail.eml", folder / "attachments" / "Plan.pdf"):
        with open(f"{path}:Zone.Identifier", encoding="ascii") as mark:
            assert mark.read() == "[ZoneTransfer]\nZoneId=3\n"


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "[]",
        '{"kind": "reply"}',
        '{"kind": "mail"}',
        '{"kind": "mail", "attachments": [1]}',
        '{"kind": "mail", "attachments": [{"file": "../x"}]}',
        '{"kind": "mail", "attachments": [{"file": "..\\\\x"}]}',
        '{"kind": "mail", "attachments": [{"file": "C:x"}]}',
        '{"kind": "mail", "attachments": [{"file": ".."}]}',
        '{"kind": "mail", "attachments": [{"file": 5}]}',
    ],
)
def test_unreadable_mail(tmp_path, content):
    (tmp_path / "mail.json").write_text(content, "utf-8")
    with pytest.raises(MailError) as caught:
        mail_store.read_mail(tmp_path)
    assert caught.value.code == "mail_unreadable"
