import importlib
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import filing, mail_store
from vbkb_mail.formats import MailError
from vbkb_mail.settings import Settings

EML = b"Subject: Offer\r\n\r\nText\r\n"
HEADER = {
    "message_id": "1@example.com",
    "subject": "Offer v1.2",
    "from": "Anna <anna@example.com>",
    "to": ["office@example.com"],
    "cc": [],
    "date": "2026-12-24T09:30:00.000Z",
}
ATTACHMENTS = [
    {"name": "Plan.pdf", "type": "application/pdf", "content": "b25l"},
    {"name": "gone.pdf", "type": "application/pdf", "error": "deleted"},
]


@pytest.fixture
def store(tmp_path):
    return Settings(tmp_path / "mails", tmp_path / "answers", 30)


@pytest.fixture
def mail(store):
    now = datetime(2026, 12, 25, 10, 0, 0)
    return mail_store.save_mail(store, HEADER, EML, ATTACHMENTS, now)


@pytest.fixture
def target(tmp_path):
    folder = tmp_path / "3715 Riverside"
    folder.mkdir()
    return folder


def _refused(code, *arguments):
    with pytest.raises(MailError) as caught:
        filing.file_mail(*arguments)
    assert caught.value.code == code
    assert all(isinstance(value, str) for value in caught.value.values.values())
    return caught.value


def test_whole_mail_is_named_after_its_folder(store, mail, target):
    path = filing.file_mail(store, mail, None, target, None)
    assert path == target / "2026-12-25_100000_Offer_v1.2.eml"
    assert path.read_bytes() == EML
    assert (mail / "mail.eml").exists()


def test_attachment_keeps_its_name(store, mail, target):
    path = filing.file_mail(store, mail, 1, target, None)
    assert path == target / "Plan.pdf"
    assert path.read_bytes() == b"one"


def test_other_name(store, mail, target):
    path = filing.file_mail(store, mail, 1, target, "Pläne Riverside.pdf")
    assert path == target / "Pläne Riverside.pdf"
    assert path.read_bytes() == b"one"


def test_existing_file_stays_unchanged(store, mail, target):
    (target / "Plan.pdf").write_bytes(b"old")
    _refused("target_exists", store, mail, 1, target, None)
    assert (target / "Plan.pdf").read_bytes() == b"old"


def test_folder_with_the_same_name(store, mail, target):
    (target / "Plan.pdf").mkdir()
    _refused("target_exists", store, mail, 1, target, None)
    assert (target / "Plan.pdf").is_dir()


def test_missing_target_folder_is_not_created(store, mail, target):
    _refused("target_folder_missing", store, mail, 1, target / "new", None)
    assert list(target.iterdir()) == []


def test_target_must_be_absolute(store, mail, target, monkeypatch):
    monkeypatch.chdir(target.parent)
    _refused("path_not_absolute", store, mail, 1, Path(target.name), None)
    assert list(target.iterdir()) == []


@pytest.mark.parametrize("number", [-1, 0, 2, 3])
def test_no_such_attachment(store, mail, target, number):
    _refused("no_such_attachment", store, mail, number, target, None)
    assert list(target.iterdir()) == []


def test_missing_files_in_the_mail_folder(store, mail, target):
    (mail / "attachments").rename(mail / "elsewhere")
    _refused("no_such_attachment", store, mail, 1, target, None)
    (mail / "mail.eml").rename(mail / "elsewhere.eml")
    _refused("not_a_mail", store, mail, None, target, None)
    assert list(target.iterdir()) == []


@pytest.mark.parametrize("file", ["../mail.eml", "..\\mail.eml", "C:x", "..", 5])
def test_attachment_entry_with_a_path(store, mail, target, file):
    content = {"kind": "mail", "attachments": [{"name": "x", "file": file}]}
    (mail / "mail.json").write_text(json.dumps(content), "utf-8")
    _refused("not_a_mail", store, mail, 1, target, None)


def test_only_folders_directly_in_the_mail_folder(store, mail, target, tmp_path):
    outside = tmp_path / "outside"
    shutil.copytree(mail, outside)
    shutil.copytree(mail, mail / "inner")
    shutil.copy(mail / "mail.json", store.mails)
    shutil.copy(mail / "mail.eml", store.mails)
    for folder in (
        outside,
        store.mails / ".." / "outside",
        mail / "inner",
        store.mails,
        mail / "..",
        store.mails / "missing",
    ):
        _refused("not_a_mail", store, folder, None, target, None)
    assert list(target.iterdir()) == []


def test_incomplete_mail(store, mail, target):
    (mail / "mail.json").rename(mail / "mail.json.tmp")
    _refused("not_a_mail", store, mail, None, target, None)


def test_linked_mail_folder(store, mail, target, tmp_path):
    outside = tmp_path / "outside"
    shutil.copytree(mail, outside)
    link = store.mails / "link"
    if os.name == "nt":
        importlib.import_module("_winapi").CreateJunction(str(outside), str(link))
    else:
        link.symlink_to(outside)
    assert mail_store.read_mail(link)
    _refused("not_a_mail", store, link, None, target, None)


@pytest.mark.parametrize(
    "name",
    ["", ".", "..", "../x.pdf", "a/x.pdf", "a\\x.pdf", "C:x.pdf", "x.pdf:y", "a?.pdf"]
    + ["a\n.pdf", "a\0.pdf", "x.pdf.", "x.pdf ", "NUL", "con.pdf"],
)
def test_bad_name(store, mail, target, name):
    _refused("bad_file_name", store, mail, 1, target, name)
    assert list(target.iterdir()) == []
    assert not (target.parent / "x.pdf").exists()


def test_different_size(store, mail, target, monkeypatch):
    monkeypatch.setattr(shutil, "copyfileobj", lambda source, copy: copy.write(b"o"))
    (target / "other.pdf").write_bytes(b"old")
    _refused("copy_incomplete", store, mail, 1, target, None)
    assert [path.name for path in target.iterdir()] == ["other.pdf"]


def test_failed_copy_leaves_nothing(store, mail, target, monkeypatch):
    def fail(source, copy):
        copy.write(b"o")
        raise OSError(28, "disk full")

    monkeypatch.setattr(shutil, "copyfileobj", fail)
    error = _refused("copy_incomplete", store, mail, 1, target, None)
    assert error.values["reason"] == "disk full"
    assert list(target.iterdir()) == []


def test_interrupted_copy_leaves_nothing(store, mail, target, monkeypatch):
    def interrupt(source, copy):
        copy.write(b"o")
        raise KeyboardInterrupt

    monkeypatch.setattr(shutil, "copyfileobj", interrupt)
    with pytest.raises(KeyboardInterrupt):
        filing.file_mail(store, mail, 1, target, None)
    assert list(target.iterdir()) == []


@pytest.mark.skipif(os.name != "nt", reason="Windows marks downloaded files")
def test_internet_mark(store, mail, target):
    path = filing.file_mail(store, mail, 1, target, None)
    with open(f"{path}:Zone.Identifier", encoding="ascii") as mark:
        assert mark.read() == "[ZoneTransfer]\nZoneId=3\n"


def test_without_internet_mark(store, mail, target):
    # A mail folder on a drive that cannot store the mark.
    (mail / "attachments" / "plain.pdf").write_bytes(b"two")
    content = {"kind": "mail", "attachments": [{"name": "plain.pdf", "file": "plain.pdf"}]}
    (mail / "mail.json").write_text(json.dumps(content), "utf-8")
    path = filing.file_mail(store, mail, 1, target, None)
    assert path.read_bytes() == b"two"
