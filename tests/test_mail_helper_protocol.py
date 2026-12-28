import base64
import importlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from email import message_from_bytes
from pathlib import Path

import pytest

from tests import mail_helper_path
from tests.test_mail_helper_sorting import HILLTOP, RIVERSIDE, World, attached

# isort: split
from vbkb_mail import ai_run, protocol, settings, workstation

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


class Port:
    """The input as from an open window: the next message, or the end, comes after the reply."""

    def __init__(self, *requests):
        self.messages = [packed(request) for request in requests]
        self.data = b""
        self.answered = threading.Semaphore(1)

    def read(self, size):
        if not self.data:
            assert self.answered.acquire(timeout=60)
            self.data = self.messages.pop(0) if self.messages else b""
        part, self.data = self.data[:size], self.data[size:]
        return part


class Replies(io.BytesIO):
    def __init__(self, port):
        super().__init__()
        self.port = port

    def flush(self):
        self.port.answered.release()


def serve(home, *requests) -> list[dict]:
    ai_run.closed.clear()
    port = Port(*requests)
    out = Replies(port)
    protocol.serve(port, out, home)
    return unpacked(out.getvalue())


def ask(home, command, **values):
    (reply,) = serve(home, {"command": command, **values})
    assert reply.pop("version") == "3"
    assert len(reply) == 1
    return reply


def error(home, command, **values) -> tuple[str, dict]:
    failure = ask(home, command, **values)["error"]
    return failure["code"], failure["values"]


def mail(**changes) -> dict:
    values = {"purpose": "window", "sent": False, "header": HEADER, "eml": b64(b"Text")}
    return values | {"attachments": []} | changes


@pytest.fixture(autouse=True)
def user(tmp_path_factory, monkeypatch):
    """An empty home folder, an empty `PATH`, and `closed` as in a new process."""
    folder = tmp_path_factory.mktemp("user")
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    monkeypatch.setenv("PATH", str(folder / "bin"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    # Windows also searches the current folder.
    monkeypatch.chdir(folder)
    monkeypatch.setattr(ai_run, "closed", threading.Event())
    return folder


@pytest.fixture
def home(tmp_path):
    settings.save(tmp_path, str(tmp_path / "mails"), str(tmp_path / "answers"), 30)
    return tmp_path


def write_answer(home, name, content):
    (home / "answers" / name).write_text(json.dumps(content), "utf-8")


class Process:
    """The helper as Thunderbird starts it."""

    def __init__(self, home, *arguments, helper=mail_helper_path.HELPER):
        self.process = subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "utf8", str(helper), *arguments],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=home,
            env=os.environ | {"VBKB_MAIL_HOME": str(home)},
        )

    def send(self, *requests):
        self.process.stdin.write(packed(*requests))
        self.process.stdin.flush()

    def ask(self, command, **values):
        self.send({"command": command, **values})
        (size,) = struct.unpack("=I", self.process.stdout.read(4))
        return json.loads(self.process.stdout.read(size))

    def end(self):
        """Closes the input. The exit code, what still comes, and the error output."""
        output, errors = self.process.communicate(timeout=60)
        return self.process.returncode, output, errors


@pytest.mark.parametrize("arguments", [[], ["C:\\x y\\vbkb_mail.json", "mail@vbkb.example"]])
def test_as_a_process(tmp_path, arguments):
    place = tmp_path / "Öl & 100% x"
    helper = place / "program"
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(mail_helper_path.HELPER, helper, ignore=ignore)
    # Without binary mode Windows would turn each byte 10 into two, in the size as well.
    requests = [{"command": "settings_read"}] + [{"command": "x" * n} for n in range(300)]
    process = Process(place, *arguments, helper=helper)
    replies = [process.ask(**request) for request in requests]
    assert process.end() == (0, b"", b"")
    assert replies[0]["ok"]["mails"] == str(place / "mails")
    assert [reply["error"]["values"]["command"] for reply in replies[1:]] == [
        request["command"] for request in requests[1:]
    ]


def test_input_that_ends_halfway(tmp_path):
    for data in (b"\x05", packed({"command": "settings_read"})[:-1]):
        out = io.BytesIO()
        protocol.serve(io.BytesIO(data), out, tmp_path)
        assert out.getvalue() == b""


@pytest.mark.parametrize("command", ["nonsense", "file", "sender-find", "sender-assign", "check"])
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
    proposal |= {"setup": "", "ai": "claude", "ai_program": "", "ai_model": "sonnet"}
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
    for name in ("setup", "ai", "ai_program", "ai_model"):
        missing = {key: value for key, value in chosen.items() if key != name}
        for values in (missing, chosen | {name: None}, chosen | {name: 5}):
            assert error(home, "settings_write", **values) == ("bad_request", {"field": name})
    (home / "settings.json").write_text("{")
    assert error(home, "settings_read") == ("settings_unreadable", {})


def test_settings_keep_the_ai_and_show_what_was_found(tmp_path, user):
    program = tmp_path / "opencode.exe"
    program.write_text("")
    setup = tmp_path / "setup.json"
    setup.write_text("{}")
    chosen = {
        "mails": str(tmp_path / "mails"),
        "answers": str(tmp_path / "answers"),
        "keep_days": 30,
        "setup": str(setup),
        "ai": "opencode",
        "ai_program": str(program),
        "ai_model": "vendor/model",
    }
    assert ask(tmp_path, "settings_write", **chosen) == {"ok": {"configured": True, **chosen}}
    assert ask(tmp_path, "settings_read") == {"ok": {"configured": True, **chosen}}

    found = user / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
    found.parent.mkdir(parents=True)
    found.write_text("")
    empty = chosen | {"ai": "", "ai_program": "", "ai_model": ""}
    shown = chosen | {"ai": "claude", "ai_program": str(found), "ai_model": "sonnet"}
    assert ask(tmp_path, "settings_write", **empty) == {"ok": {"configured": True, **shown}}
    # Empty stays empty in the file: later the program may be somewhere else.
    assert settings.load(tmp_path).ai_program == ""


CASE = "Projects/3715_Riverside"
# With valid fields, without `folder`.
CASE_COMMANDS = {
    "case_find": {"hint": "", "language": "en"},
    "case_remember": {"case": CASE, "instead_of": ""},
    "folders_choose": {"case": CASE, "what": "both", "hint": "", "confirmed": False},
    "put_files": {"case": CASE, "files": []},
    "instruction_run": {
        "instruction": "answer",
        "dialog": [],
        "may_ask": True,
        "language": "en",
    },
}


def test_all_commands():
    others = {"settings_read", "settings_write", "mail_save", "case_list", "answers_list"}
    others |= {"answer_read", "attachment_read", "appointment_read"}
    assert protocol._COMMANDS.keys() == others | CASE_COMMANDS.keys()


def test_not_configured(tmp_path):
    for command, values in {
        "mail_save": mail(),
        "answers_list": {},
        "answer_read": {"file": "a.json"},
        "attachment_read": {"file": "a.json", "index": 0, "offset": 0},
        "appointment_read": {"file": "a.json"},
        "case_list": {},
        **{command: values | {"folder": "x"} for command, values in CASE_COMMANDS.items()},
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
        *[({"purpose": purpose}, "purpose") for purpose in (None, "", "Window")],
        *[({"sent": sent}, "sent") for sent in (None, "true", 1)],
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


@pytest.mark.parametrize("purpose", ["conversation", "window"])
def test_mail_save_notes_the_purpose(home, purpose):
    saved = ask(home, "mail_save", **mail(purpose=purpose))["ok"]
    content = json.loads((Path(saved["folder"]) / "mail.json").read_text("utf-8"))
    assert content["purpose"] == purpose


@pytest.mark.parametrize("sent", [True, False])
def test_mail_save_notes_whether_the_user_sent_it(home, sent):
    saved = ask(home, "mail_save", **mail(sent=sent))["ok"]
    content = json.loads((Path(saved["folder"]) / "mail.json").read_text("utf-8"))
    assert content["sent"] is sent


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


# --- cases, folders, copying ---


@pytest.fixture
def world(tmp_path, monkeypatch):
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    for name in ("TEMP", "TMP", "TMPDIR"):
        monkeypatch.setenv(name, str(temp))
    world = World(tmp_path)
    chosen = world.settings
    fields = {name: getattr(chosen, name) for name in ("setup", "ai", "ai_program", "ai_model")}
    settings.save(world.home, str(chosen.mails), str(chosen.answers), 30, **fields)
    return world


@pytest.mark.parametrize(
    ("command", "changes", "field"),
    [
        *[(command, {"folder": 5}, "folder") for command in CASE_COMMANDS],
        *[
            (command, {name: None}, name)
            for command, values in CASE_COMMANDS.items()
            for name in values
        ],
        ("folders_choose", {"confirmed": 1}, "confirmed"),
        ("put_files", {"files": {}}, "files"),
        ("put_files", {"files": ["x"]}, "files"),
        ("put_files", {"files": [{"to": "."}]}, "file"),
        ("put_files", {"files": [{"file": True, "to": "."}]}, "file"),
        ("put_files", {"files": [{"file": 1, "to": "."}]}, "file"),
        ("put_files", {"files": [{"file": 0, "to": 5}]}, "to"),
        ("instruction_run", {"dialog": ["x"]}, "dialog"),
        ("instruction_run", {"dialog": [{"question": "x", "answer": 5}]}, "dialog"),
        ("instruction_run", {"may_ask": 0}, "may_ask"),
    ],
)
def test_case_commands_check_their_input(world, command, changes, field):
    values = {"folder": str(world.mail()), **CASE_COMMANDS[command], **changes}
    assert error(world.home, command, **values) == ("bad_request", {"field": field})
    assert world.asked is None


@pytest.mark.parametrize(
    "folder",
    ["", ".", "..", "...", ".. ", "x/..", "x\\..", "C:", "C:x", "C:\\", "x/", "x:y"],
)
def test_folder_that_is_not_a_mail(world, folder):
    world.mail()
    for command, values in CASE_COMMANDS.items():
        code, given = error(world.home, command, folder=folder, **values)
        # Windows drops dots and spaces at the end; elsewhere these are names like any other.
        if os.name != "nt" and folder in ("...", ".. "):
            assert code == "mail_unreadable"
        else:
            assert (code, given) == ("not_a_mail", {"folder": folder})


def test_linked_folder_is_not_a_mail(world, tmp_path):
    target = world.mail().rename(tmp_path / "elsewhere")
    link = world.settings.mails / "link"
    if os.name == "nt":
        importlib.import_module("_winapi").CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    values = {"folder": "link", **CASE_COMMANDS["case_find"]}
    assert error(world.home, "case_find", **values) == ("not_a_mail", {"folder": "link"})


@pytest.mark.parametrize("form", ["{0}", "{1}", "/somewhere/else/{1}", "D:\\other\\{1}"])
def test_only_the_name_of_the_folder_counts(world, form):
    folder = world.mail("3715: plans")
    values = {"folder": form.format(folder, folder.name), **CASE_COMMANDS["case_find"]}
    assert ask(world.home, "case_find", **values)["ok"]["cases"] == [RIVERSIDE]


@pytest.mark.parametrize("name", ["gone", "a\0b"])
def test_mail_that_is_not_there(world, name):
    world.mail()
    code, _ = error(world.home, "case_find", folder=name, **CASE_COMMANDS["case_find"])
    assert code in ("mail_unreadable", "not_a_mail")


def test_case_list(world):
    assert ask(world.home, "case_list") == {
        "ok": ["Projects/3715_Riverside", "Projects/3719_Hilltop", "Projects/Office"]
    }


def test_case_list_offers_only_groups_with_cases(world):
    (world.memory / "Archive" / "Letters").mkdir(parents=True)
    assert len(ask(world.home, "case_list")["ok"]) == 3
    world.without_cases()
    assert ask(world.home, "case_list") == {"ok": []}


def test_correcting_a_case(world):
    folder = world.mail().name
    wrong, right = "Projects/3719_Hilltop", "Projects/3715_Riverside"
    noted = {"ok": {"remembered": True, "new": True, "reason": "", "several": False}}
    fields = {"folder": folder, "case": wrong, "instead_of": ""}
    assert ask(world.home, "case_remember", **fields) == noted
    fields = {"folder": folder, "case": right, "instead_of": wrong}
    assert ask(world.home, "case_remember", **fields) == noted
    assert world.assigned() == {"3715"}
    fields = {"folder": folder, "case": wrong, "instead_of": ""}
    assert ask(world.home, "case_remember", **fields)["ok"]["several"] is True


def test_what_the_settings_leave_open_is_found(world, monkeypatch):
    settings.save(world.home, str(world.settings.mails), str(world.settings.answers), 30)
    assert error(world.home, "case_list") == ("no_setup", {})
    monkeypatch.setattr(workstation, "find_setup", lambda: world.settings.setup)
    assert len(ask(world.home, "case_list")["ok"]) == 3


def test_instruction(world):
    world.answers(reply={"text": "Hello Anna"}, file="none", not_done=[])
    values = CASE_COMMANDS["instruction_run"] | {"folder": world.mail().name}
    done = ask(world.home, "instruction_run", **values)["ok"]
    assert done["state"] == "done"
    filing = {"file", "file_now", "file_case", "file_folder", "file_ask"}
    assert done.keys() == {"state", "drafts", "not_done"} | filing
    assert len(done["drafts"]) == 1


def test_from_the_mail_to_the_file(world):
    process = Process(world.home)

    def ok(command, **values):
        reply = process.ask(command, **values)
        assert reply.keys() == {"version", "ok"}, reply
        return reply["ok"]

    eml = b"From: Anna <anna@example.com>\r\nSubject: Plans\r\n\r\nThe text\r\n"
    values = mail(eml=b64(eml), attachments=[attached("Plan.pdf", b"plan")])
    values["header"] = HEADER | {"subject": "Plans"}
    folder = ok("mail_save", **values)["folder"]
    world.answers(sure=True, cases=[RIVERSIDE["id"]], reason="The river.")
    find = {"folder": folder, "hint": "", "language": "en"}
    found = ok("case_find", **find)
    assert (found["state"], found["cases"], found["by"]) == ("sure", [RIVERSIDE], "ai")
    assert found["known"] is False
    case = {"folder": folder, "case": RIVERSIDE["id"]}
    noted = {"remembered": True, "new": True, "reason": "", "several": False}
    assert ok("case_remember", **case, instead_of="") == noted
    assert ok("case_find", **find)["known"] is True

    files = [{"file": 0, "folder": 1}, {"file": 1, "folder": 2}]
    world.answers(wrong_case=False, files=files)
    chosen = ok("folders_choose", **case, what="both", hint="", confirmed=True)
    assert chosen["ai_error"] is None
    assert [entry["state"] for entry in chosen["files"]] == ["place", "place"]
    to_put = [{"file": entry["file"], "to": entry["to"]} for entry in chosen["files"]]
    filed = ok("put_files", **case, files=to_put)
    assert [entry["state"] for entry in filed] == ["filed", "filed"]
    assert Path(filed[0]["path"]).read_bytes() == eml
    assert Path(filed[1]["path"]).read_bytes() == b"plan"
    assert all(Path(entry["path"]).is_relative_to(world.store) for entry in filed)
    assert process.end() == (0, b"", b"")


def test_the_project_named_in_the_text_field_counts_more_than_the_sender(world):
    for name in ("Contracts", "Plans"):
        (world.store / "3719_Hilltop" / name).mkdir()
    world.assign("3715")
    folder = world.mail().name
    process = Process(world.home)

    def ok(command, **values):
        reply = process.ask(command, folder=folder, **values)
        assert reply.keys() == {"version", "ok"}, reply
        return reply["ok"]

    assert ok("case_find", hint="", language="en")["cases"] == [RIVERSIDE]
    text = "Leg die Mail unter 3719 im Ordner Contracts ab"
    world.answers(file="mail", not_done=[], file_case="3719", file_folder="Contracts")
    fields = CASE_COMMANDS["instruction_run"] | {"instruction": text}
    done = ok("instruction_run", **fields)
    assert (done["file_now"], done["file_case"]) == (True, "3719")
    assert done["file_folder"] == "Contracts"

    # What the window does with it.
    found = ok("case_find", hint=done["file_case"], language="en")
    assert (found["state"], found["cases"], found["by"]) == ("sure", [HILLTOP], "user")
    case = found["cases"][0]["id"]
    world.answers(wrong_case=False, files=[{"file": 0, "folder": 2}])
    hint = f"{done['file_case']}, {done['file_folder']}"
    chosen = ok("folders_choose", case=case, what="mail", hint=hint, confirmed=True)
    assert world.asked["data"]["hint"] == "3719, Contracts"
    [entry] = chosen["files"]
    [filed] = ok("put_files", case=case, files=[{"file": 0, "to": entry["to"]}])
    assert process.end() == (0, b"", b"")
    assert filed["state"] == "filed"
    assert [path.parent.name for path in world.store.rglob("*.eml")] == ["Contracts"]


# --- the connection closes ---

BEATING = """
import sys, time
from pathlib import Path
beat = Path(__file__).with_name("beat")
while True:
    with open(beat, "a") as file:
        file.write("x")
    time.sleep(0.05)
"""


def wait_until(condition):
    end = time.monotonic() + 30
    while not condition():
        assert time.monotonic() < end
        time.sleep(0.02)


def test_closing_the_window_ends_the_ai(world, tmp_path):
    folder = world.mail()
    (world.ai / "fake.py").write_text(BEATING, "utf-8")
    process = Process(world.home)
    find = {"command": "case_find", "folder": folder.name, "hint": "", "language": "en"}
    process.send(find, {"command": "mail_save", **mail()})
    beat = world.ai / "beat"
    wait_until(beat.exists)
    code, output, errors = process.end()
    assert (code, errors) == (0, b"")
    # The mail that still waited was not saved.
    assert [reply["error"]["code"] for reply in unpacked(output)] == ["ai_cancelled"]
    assert list(world.settings.mails.iterdir()) == [folder]
    size = beat.stat().st_size
    time.sleep(0.4)
    assert beat.stat().st_size == size
    assert list((tmp_path / "temp").iterdir()) == []


def test_copying_goes_on_after_the_input_closed(world, monkeypatch):
    folder = world.mail(attachments=["Plan.pdf"])
    put_files = protocol.sorting.put_files

    def wait_first(*arguments):
        assert ai_run.closed.wait(30)
        return put_files(*arguments)

    monkeypatch.setattr(protocol.sorting, "put_files", wait_first)
    files = [{"file": 0, "to": "mails"}, {"file": 1, "to": "plans"}]
    values = {"folder": folder.name, "case": RIVERSIDE["id"], "files": files}
    out = io.BytesIO()
    waiting = {"command": "mail_save", **mail()}
    protocol.serve(io.BytesIO(packed({"command": "put_files", **values}, waiting)), out, world.home)
    (reply,) = unpacked(out.getvalue())
    assert [entry["state"] for entry in reply["ok"]] == ["filed", "filed"]
    assert list(world.settings.mails.iterdir()) == [folder]


def test_single_message_with_the_input_closed_at_once(home):
    process = Process(home)
    process.send({"command": "mail_save", **mail()})
    code, output, errors = process.end()
    assert (code, errors) == (0, b"")
    assert "ok" in unpacked(output)[0]
    assert len(list((home / "mails").iterdir())) == 1


@pytest.mark.parametrize("input_first", [True, False])
def test_closed_output_is_no_crash(home, input_first):
    process = Process(home).process
    process.stdout.close()
    process.stdin.write(packed({"command": "mail_save", **mail()}))
    process.stdin.flush()
    if not input_first:
        wait_until(lambda: list((home / "mails").glob("*/mail.json")))
        # Now it fails to answer while its input is still open.
        time.sleep(0.3)
    process.stdin.close()
    errors = process.stderr.read()
    process.stderr.close()
    assert (process.wait(60), errors) == (0, b"")
    assert len(list((home / "mails").iterdir())) == 1
