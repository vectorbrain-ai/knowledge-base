import base64
import io
import json
import os
import shutil
import struct
import subprocess
import sys
from email import message_from_bytes
from pathlib import Path

import pytest

from tests import mail_helper_path

# isort: split
from vbkb_mail import protocol, settings

HEADER = {
    "message_id": "1@example.com",
    "subject": "Offer Riverside",
    "from": "Anna <anna@example.com>",
    "to": ["office@example.com"],
    "cc": [],
    "date": "2026-12-24T09:30:00.000Z",
}
APPOINTMENT = {"kind": "appointment", "title": "Grüße", "start": "2027-01-05T10:00"}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def packed(*requests) -> bytes:
    data = b""
    for request in requests:
        body = request if isinstance(request, bytes) else json.dumps(request).encode()
        data += struct.pack("=I", len(body)) + body
    return data


def unpacked(data: bytes) -> list[dict]:
    replies = []
    while data:
        (size,) = struct.unpack("=I", data[:4])
        assert len(data) >= 4 + size
        replies.append(json.loads(data[4 : 4 + size]))
        data = data[4 + size :]
    return replies


def serve(home, *requests) -> list[dict]:
    out = io.BytesIO()
    protocol.serve(io.BytesIO(packed(*requests)), out, home)
    return unpacked(out.getvalue())


def ask(home, command, **values):
    (reply,) = serve(home, {"command": command, **values})
    assert reply.pop("version") == "1"
    assert len(reply) == 1
    return reply


def error(home, command, **values) -> tuple[str, dict]:
    failure = ask(home, command, **values)["error"]
    return failure["code"], failure["values"]


def mail(**changes) -> dict:
    return {"header": HEADER, "eml": b64(b"Text"), "attachments": []} | changes


@pytest.fixture
def home(tmp_path):
    settings.save(tmp_path, str(tmp_path / "mails"), str(tmp_path / "answers"), 30)
    return tmp_path


def write_answer(home, name, content):
    (home / "answers" / name).write_text(json.dumps(content), "utf-8")


@pytest.mark.parametrize("arguments", [[], ["C:\\x y\\vbkb_mail.json", "mail@vbkb.example"]])
def test_as_a_process(tmp_path, arguments):
    place = tmp_path / "Öl & 100% x"
    helper = place / "program"
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(mail_helper_path.HELPER, helper, ignore=ignore)
    # Without binary mode Windows would turn each byte 10 into two, in the size as well.
    requests = [{"command": "settings_read"}] + [{"command": "x" * n} for n in range(300)]
    done = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(helper), *arguments],
        input=packed(*requests),
        capture_output=True,
        cwd=place,
        env=os.environ | {"VBKB_MAIL_HOME": str(place)},
        timeout=60,
    )
    assert (done.returncode, done.stderr) == (0, b"")
    replies = unpacked(done.stdout)
    assert replies[0]["ok"]["mails"] == str(place / "mails")
    assert [reply["error"]["values"]["command"] for reply in replies[1:]] == [
        request["command"] for request in requests[1:]
    ]


def test_input_that_ends_halfway(tmp_path):
    for data in (b"\x05", packed({"command": "settings_read"})[:-1]):
        out = io.BytesIO()
        protocol.serve(io.BytesIO(data), out, tmp_path)
        assert out.getvalue() == b""


@pytest.mark.parametrize("command", ["nonsense", "file", "sender_find", "sender_assign", "check"])
def test_unknown_command(home, command):
    assert error(home, command) == ("unknown_command", {"command": command})


def test_bad_messages(home):
    replies = serve(home, b"{", b"\xff", b"[]", {}, {"command": 5}, {"command": "answers_list"})
    assert [reply["error"]["code"] for reply in replies[:-1]] == ["bad_request"] * 5
    assert replies[-1]["ok"] == []


def test_the_process_survives_an_unexpected_error(home, monkeypatch):
    def fail(*_):
        raise RuntimeError("x" * 2_000_000)

    monkeypatch.setattr(protocol.answers, "list_answers", fail)
    first, second = serve(home, {"command": "answers_list"}, {"command": "settings_read"})
    assert first["error"]["code"] == "internal"
    assert first["error"]["values"]["reason"].startswith("RuntimeError: xxx")
    assert second["ok"]["configured"] is True


def test_a_reply_that_is_too_large(home, monkeypatch):
    # Two bytes per letter and some for the frame around it.
    fits = "ü" * (protocol.MAX_REPLY // 2 - 50)
    monkeypatch.setattr(protocol.answers, "list_answers", lambda _: [fits])
    assert ask(home, "answers_list") == {"ok": [fits]}
    monkeypatch.setattr(protocol.answers, "list_answers", lambda _: [fits + "ü" * 50])
    assert error(home, "answers_list")[0] == "internal"


def test_settings(tmp_path):
    home = tmp_path / "new"
    proposal = {"mails": str(home / "mails"), "answers": str(home / "answers"), "keep_days": 30}
    assert ask(home, "settings_read") == {"ok": {"configured": False, **proposal}}
    assert not home.exists()
    chosen = proposal | {"mails": str(tmp_path / "Büro"), "keep_days": 0}
    assert ask(home, "settings_write", **chosen) == {"ok": {"configured": True, **chosen}}
    assert ask(home, "settings_read") == {"ok": {"configured": True, **chosen}}
    assert error(home, "settings_write", **chosen | {"mails": None}) == (
        "bad_request",
        {"field": "mails"},
    )
    assert error(home, "settings_write", **chosen | {"keep_days": "7"}) == ("bad_keep_days", {})
    (home / "settings.json").write_text("{")
    assert error(home, "settings_read") == ("settings_unreadable", {})


def test_not_configured(tmp_path):
    for command, values in {
        "mail_save": mail(),
        "answers_list": {},
        "answer_read": {"file": "a.json"},
        "attachment_read": {"file": "a.json", "index": 0, "offset": 0},
        "appointment_read": {"file": "a.json"},
    }.items():
        assert error(tmp_path, command, **values) == ("not_configured", {})
    assert not list(tmp_path.iterdir())


def test_mail_save(home):
    attachments = [
        {"name": "Plan.pdf", "type": "application/pdf", "content": b64(b"plan")},
        {"name": "Größe.pdf", "type": "application/pdf", "error": "deleted"},
    ]
    saved = ask(home, "mail_save", **mail(attachments=attachments))["ok"]
    assert saved["failed"] == ["Größe.pdf"]
    folder = Path(saved["folder"])
    assert folder.parent == home / "mails"
    assert folder.name.endswith("_Offer_Riverside")
    assert (folder / "mail.eml").read_bytes() == b"Text"
    assert (folder / "attachments" / "Plan.pdf").read_bytes() == b"plan"


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"header": None}, "header"),
        *[({"header": HEADER | {name: None}}, name) for name in HEADER],
        ({"header": HEADER | {"to": "anna@example.com"}}, "to"),
        ({"header": HEADER | {"cc": [5]}}, "cc"),
        ({"eml": "not base64!"}, "eml"),
        ({"eml": "ü"}, "eml"),
        ({"attachments": {}}, "attachments"),
        ({"attachments": ["x"]}, "attachments"),
        ({"attachments": [{"type": "", "content": ""}]}, "name"),
        ({"attachments": [{"name": "x", "content": ""}]}, "type"),
        ({"attachments": [{"name": "x", "type": ""}]}, "content"),
        ({"attachments": [{"name": "x", "type": "", "content": "a"}]}, "content"),
        ({"attachments": [{"name": "x", "type": "", "error": 5}]}, "error"),
    ],
)
def test_mail_save_checks_its_input(home, changes, field):
    assert error(home, "mail_save", **mail(**changes)) == ("bad_request", {"field": field})
    assert not list((home / "mails").iterdir())


def test_mail_save_reports_a_folder_that_cannot_be_written(home):
    (home / "mails").rename(home / "old")
    (home / "mails").write_text("a file")
    code, values = error(home, "mail_save", **mail())
    assert code == "write_failed"
    assert str(home / "mails") in values["path"] and values["reason"]


@pytest.mark.parametrize("command", ["mail_save", "answers_list"])
def test_cleaning_up(home, monkeypatch, command):
    write_answer(home, "old.json", APPOINTMENT)
    os.utime(home / "answers" / "old.json", (0, 0))
    assert "ok" in ask(home, command, **mail())
    assert not list((home / "answers").iterdir())

    def fail(*_):
        raise RuntimeError

    monkeypatch.setattr(protocol.cleanup, "clean_up", fail)
    assert "ok" in ask(home, command, **mail())


def test_answers(home):
    plan = home / "Plan.pdf"
    plan.write_bytes(b"0123456789")
    reply = {"kind": "reply", "message_id": "1", "text": "Grüße", "attachments": [str(plan)]}
    write_answer(home, "a.json", reply)
    (entry,) = ask(home, "answers_list")["ok"]
    assert (entry["file"], entry["kind"]) == ("a.json", "reply")
    answer = ask(home, "answer_read", file="a.json")["ok"]
    assert (answer["text"], answer["attachments"]) == ("Grüße", ["Plan.pdf"])
    part = ask(home, "attachment_read", file="a.json", index=0, offset=4)
    assert part == {"ok": {"name": "Plan.pdf", "size": 10, "content": b64(b"456789")}}


@pytest.mark.parametrize("name", ["index", "offset"])
@pytest.mark.parametrize("value", [-1, 1.0, "0", True, None])
def test_attachment_read_checks_its_numbers(home, name, value):
    values = {"file": "a.json", "index": 0, "offset": 0} | {name: value}
    assert error(home, "attachment_read", **values) == ("bad_request", {"field": name})


@pytest.mark.parametrize("command", ["answer_read", "attachment_read", "appointment_read"])
def test_file_must_be_text(home, command):
    values = {"index": 0, "offset": 0}
    assert error(home, command, **values) == ("bad_request", {"field": "file"})


def calendar(home, file) -> str:
    content = ask(home, "appointment_read", file=file)["ok"]["content"]
    message = message_from_bytes(base64.b64decode(content))
    assert message.get_content_type() == "text/calendar"
    return message.get_payload(decode=True).decode()


def test_appointment_keeps_its_uid_until_it_changes(home):
    def uid(file):
        text = calendar(home, file).replace("\r\n ", "")
        return next(line for line in text.splitlines() if line.startswith("UID:"))

    write_answer(home, "a.json", APPOINTMENT)
    first = uid("a.json")
    assert uid("a.json") == first
    write_answer(home, "b.json", APPOINTMENT)
    assert uid("b.json") != first
    write_answer(home, "a.json", APPOINTMENT | {"start": "2027-01-06T10:00"})
    assert uid("a.json") != first


def test_a_reply_is_not_an_appointment(home):
    write_answer(home, "a.json", {"kind": "reply", "message_id": "1", "text": "x"})
    assert error(home, "appointment_read", file="a.json") == (
        "not_an_appointment",
        {"file": "a.json"},
    )
