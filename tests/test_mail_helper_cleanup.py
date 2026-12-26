import base64
import importlib
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import cleanup, mail_store
from vbkb_mail.settings import Settings

DAY = 86400
NOW = 1_800_000_000.0
OLD = NOW - 31 * DAY
HEADER = {
    "message_id": "1@example.com",
    "subject": "Riverside",
    "from": "Anna <anna@example.com>",
    "to": [],
    "cc": [],
    "date": "",
}
MAIL = {
    "kind": "mail",
    **HEADER,
    "attachments": [{"name": "Plan.pdf", "file": "Plan.pdf"}, {"name": "x", "error": "gone"}],
}
FILES = {"mail.json": OLD, "mail.eml": OLD, "attachments/Plan.pdf": OLD}
REPLY = '{"kind": "reply", "message_id": "1@example.com", "text": "Hello"}'
APPOINTMENT = '{"kind": "appointment", "title": "Riverside", "start": "2027-01-05T10:00"}'


@pytest.fixture
def store(tmp_path):
    settings = Settings(tmp_path / "mails", tmp_path / "answers", 30)
    settings.mails.mkdir()
    settings.answers.mkdir()
    return settings


def _save(store, *names, time=OLD):
    content = base64.b64encode(b"x").decode()
    attachments = [{"name": n, "type": "application/pdf", "content": content} for n in names]
    folder = mail_store.save_mail(store, HEADER, b"mail", attachments, datetime(2026, 11, 1))
    for path in folder.rglob("*"):
        if path.is_file():
            os.utime(path, (time, time))
    return folder


def _write(path, text, time=OLD):
    path.write_text(text, "utf-8")
    os.utime(path, (time, time))
    return path


def _tree(folder):
    return sorted(folder.rglob("*"))


def _link_folder(link, target):
    if os.name == "nt":
        importlib.import_module("_winapi").CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def _expired(files=FILES, saved=OLD, keep_days=30, mail=MAIL):
    return cleanup.mail_expired(mail, files, saved, keep_days, NOW)


def test_rule_expired():
    assert _expired()
    assert _expired({"mail.json": OLD})


def test_rule_deadline():
    assert not _expired({}, NOW - 30 * DAY)
    assert _expired({}, NOW - 30 * DAY - 1)
    assert not _expired({}, NOW + DAY)


@pytest.mark.parametrize("keep_days", [0, 10**12, 10**400])
def test_rule_never(keep_days):
    assert not _expired(keep_days=keep_days)


@pytest.mark.parametrize("field", HEADER)
def test_rule_mail_json_of_another_program(field):
    assert not _expired(mail={key: value for key, value in MAIL.items() if key != field})


@pytest.mark.parametrize(
    "name", ["notes.txt", "Plan.pdf", "attachments/x", "attachments/mail.eml", "attachments"]
)
def test_rule_unknown_file(name):
    assert not _expired(FILES | {name: OLD})


@pytest.mark.parametrize("name", ["mail.eml", "attachments/Plan.pdf"])
def test_rule_newer_file(name):
    assert not _expired(FILES | {name: OLD + 3})
    # File systems with coarse times: both were written by the same save.
    assert _expired(FILES | {name: OLD + 2})


def test_removes_only_expired_mails(store):
    _save(store, "Plan.pdf", "Plan.pdf", "list.xlsx")
    _save(store)
    fresh = _save(store, "Plan.pdf", time=NOW - DAY)
    assert cleanup.clean_up(store, NOW) == 2
    assert list(store.mails.iterdir()) == [fresh]
    assert len(_tree(fresh)) == 4


@pytest.mark.parametrize("purpose", [{}, {"purpose": "conversation"}, {"purpose": "window"}])
def test_the_purpose_of_a_mail_does_not_matter(store, purpose):
    folder = _save(store, "Plan.pdf")
    mail = mail_store.read_mail(folder)
    # Mails saved by older versions do not have the field.
    mail.pop("purpose")
    _write(folder / "mail.json", json.dumps(mail | purpose))
    assert cleanup.clean_up(store, NOW) == 1
    assert not folder.exists()


@pytest.mark.parametrize("keep_days", [0, 10**400])
def test_never_removes_nothing(store, keep_days):
    _save(store, "Plan.pdf")
    _write(store.answers / "a.json", REPLY)
    before = _tree(store.mails) + _tree(store.answers)
    assert cleanup.clean_up(Settings(store.mails, store.answers, keep_days), NOW) == 0
    assert _tree(store.mails) + _tree(store.answers) == before


def _edit_attachment(folder):
    _write(folder / "attachments" / "Plan.pdf", "edited", OLD + DAY)


def _add_file(folder):
    _write(folder / "attachments" / "notes.txt", "x")


def _add_empty_folder(folder):
    (folder / "drafts").mkdir()


def _add_folder_in_attachments(folder):
    (folder / "attachments" / "drafts").mkdir()


def _replace_attachment_by_folder(folder):
    (folder / "attachments" / "Plan.pdf").rename(folder.parent / "moved.pdf")
    (folder / "attachments" / "Plan.pdf").mkdir()


def _lose_mail_json(folder):
    (folder / "mail.json").rename(folder.parent / "moved.json")


def _break_mail_json(folder):
    _write(folder / "mail.json", "{")


@pytest.mark.parametrize(
    "change",
    [
        _edit_attachment,
        _add_file,
        _add_empty_folder,
        _add_folder_in_attachments,
        _replace_attachment_by_folder,
        _lose_mail_json,
        _break_mail_json,
    ],
)
def test_whole_folder_stays(store, change):
    folder = _save(store, "Plan.pdf")
    change(folder)
    before = _tree(store.mails)
    assert cleanup.clean_up(store, NOW) == 0
    assert _tree(store.mails) == before


def test_foreign_files_and_folders_stay(store):
    _write(store.mails / "letter.txt", "x")
    _write(store.mails / "mail.json", json.dumps(MAIL))
    _write(store.mails / "reply.json", REPLY)
    (store.mails / "empty").mkdir()
    (store.mails / "other").mkdir()
    _write(store.mails / "other" / "mail.json", '{"kind": "mail", "attachments": []}')
    (store.mails / "Riverside" / "plans").mkdir(parents=True)
    _write(store.mails / "Riverside" / "plans" / "a.pdf", "x")
    # A mail that was moved one level down no longer lies directly in `mails`.
    _save(store, "Plan.pdf").rename(store.mails / "Riverside" / "mail")
    before = _tree(store.mails)
    assert cleanup.clean_up(store, NOW) == 0
    assert _tree(store.mails) == before


def test_linked_mail_folder_stays(store, tmp_path):
    target = _save(store, "Plan.pdf").rename(tmp_path / "elsewhere")
    _link_folder(store.mails / "link", target)
    before = _tree(target)
    assert cleanup.clean_up(store, NOW) == 0
    assert (store.mails / "link").exists()
    assert _tree(target) == before


@pytest.mark.parametrize("name", ["attachments", "link"])
def test_link_inside_a_mail_folder_is_not_followed(store, tmp_path, name):
    folder = _save(store, "Plan.pdf")
    target = (folder / "attachments").rename(tmp_path / "elsewhere")
    if name != "attachments":
        (folder / "attachments").mkdir()
    _link_folder(folder / name, target)
    assert cleanup.clean_up(store, NOW) == 0
    assert (folder / name / "Plan.pdf").exists()
    assert (folder / "mail.eml").exists()


def test_linked_files_stay(store, tmp_path):
    folder = _save(store, "Plan.pdf")
    attachment = folder / "attachments" / "Plan.pdf"
    target = _write(tmp_path / "target.json", REPLY)
    attachment.rename(tmp_path / "Plan.pdf")
    try:
        attachment.symlink_to(target)
        (store.answers / "a.json").symlink_to(target)
    except OSError:
        pytest.skip("this account may not create symbolic links")
    assert cleanup.clean_up(store, NOW) == 0
    assert attachment.is_symlink()
    assert (store.answers / "a.json").is_symlink()
    assert target.exists()


@pytest.mark.parametrize("name", ["../x", "../../x"])
def test_path_in_mail_json_removes_nothing(store, name):
    folder = _save(store)
    outside = _write(folder / "attachments" / name, "x")
    mail = MAIL | {"attachments": [{"name": "x", "file": name}]}
    _write(folder / "mail.json", json.dumps(mail))
    assert cleanup.clean_up(store, NOW) == 0
    assert outside.exists()
    assert (folder / "mail.eml").exists()


def test_answers(store, tmp_path):
    plan = _write(tmp_path / "Plan.pdf", "x")
    beside = _write(store.answers / "Offer.pdf", "x")
    reply = json.loads(REPLY) | {"attachments": [str(plan), str(beside)]}
    _write(store.answers / "reply.json", json.dumps(reply))
    _write(store.answers / "appointment.json", APPOINTMENT)
    (store.answers / "folder").mkdir()
    (store.answers / "folder.json").mkdir()
    kept = [
        beside,
        store.answers / "folder",
        store.answers / "folder.json",
        _write(store.answers / "folder" / "reply.json", REPLY),
        _write(store.answers / "fresh.json", REPLY, NOW - DAY),
        _write(store.answers / "broken.json", "{"),
        _write(store.answers / "unknown.json", '{"kind": "reply", "x": 1}'),
        _write(store.answers / "reply.txt", REPLY),
    ]
    assert cleanup.clean_up(store, NOW) == 2
    assert _tree(store.answers) == sorted(kept)
    assert plan.exists()


def test_sender_memory_stays(store, tmp_path):
    folder = _save(store)
    kept = [
        _write(place / "senders.json", '{"anna@example.com": []}')
        for place in (tmp_path, store.mails, store.answers, folder)
    ]
    assert cleanup.clean_up(store, NOW) == 0
    assert all(path.read_text("utf-8") == '{"anna@example.com": []}' for path in kept)


def test_locked_file_keeps_mail_json_and_does_not_stop_the_rest(store, monkeypatch):
    locked = _save(store, "locked.pdf", "Plan.pdf")
    _save(store, "Plan.pdf")
    _write(store.answers / "a.json", REPLY)
    unlink = Path.unlink

    def fail(path, *args, **kwargs):
        if path.name == "locked.pdf":
            raise PermissionError("in use")
        unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail)
        assert cleanup.clean_up(store, NOW) == 2
    assert list(store.mails.iterdir()) == [locked]
    assert (locked / "mail.json").exists()
    assert (locked / "mail.eml").exists()

    # The next run finishes the job.
    assert cleanup.clean_up(store, NOW) == 1
    assert not locked.exists()


@pytest.mark.parametrize("name", ["missing", "bad\0name"])
def test_unreachable_mails_do_not_keep_answers(store, tmp_path, name):
    _write(store.answers / "a.json", REPLY)
    assert cleanup.clean_up(Settings(tmp_path / name, store.answers, 30), NOW) == 1
    assert cleanup.clean_up(Settings(tmp_path / name, tmp_path / name, 30), NOW) == 0
