import base64
import json
import os
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import answers
from vbkb_mail.formats import MailError
from vbkb_mail.settings import Settings

REPLY = {"kind": "reply", "message_id": "1@example.com", "text": "Hello Anna"}
APPOINTMENT = {"kind": "appointment", "title": "Riverside", "start": "2027-01-05T10:00"}
TIME = 1_798_192_800  # 2026-12-25T10:00:00Z


@pytest.fixture
def store(tmp_path):
    settings = Settings(tmp_path / "mails", tmp_path / "answers", 30)
    settings.answers.mkdir()
    return settings


def _write(store, name, data, time=TIME):
    path = store.answers / name
    path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
    os.utime(path, (time, time))
    return path


def _link(path, target):
    try:
        path.symlink_to(target)
    except OSError:
        pytest.skip("no right to create links")


def _error(function, *args):
    with pytest.raises(MailError) as info:
        function(*args)
    return info.value.code, info.value.values


def test_list_has_the_newest_first(store, tmp_path):
    attached = str(tmp_path / "files" / "terms.pdf")
    reply = {**REPLY, "to": "Anna", "subject": "Re: 3715", "attachments": [attached]}
    _write(store, "b.json", reply)
    _write(store, "a.json", APPOINTMENT, TIME - 60)
    _write(store, "c.json", b"{", TIME + 60)
    _write(store, "notes.txt", b"x")
    (store.answers / "folder.json").mkdir()

    assert answers.list_answers(store) == [
        {
            "file": "c.json",
            "time": "2026-12-25T10:01:00+00:00",
            "error": {"code": "not_json", "values": {}},
        },
        {
            "file": "b.json",
            "time": "2026-12-25T10:00:00+00:00",
            "kind": "reply",
            "to": "Anna",
            "subject": "Re: 3715",
            "attachments": ["terms.pdf"],
        },
        {
            "file": "a.json",
            "time": "2026-12-25T09:59:00+00:00",
            "kind": "appointment",
            "title": "Riverside",
            "start": "2027-01-05T10:00",
        },
    ]


def test_list_stops_at_50(store):
    for number in range(51):
        _write(store, f"{number}.json", REPLY, TIME + number)
    files = [entry["file"] for entry in answers.list_answers(store)]
    assert files == [f"{number}.json" for number in range(50, 0, -1)]


@pytest.mark.parametrize(
    "data",
    [
        {
            **REPLY,
            "to": "\x01" * 20_000,
            "subject": "\U0001f600" * 20_000,
            "attachments": [str(Path.cwd() / ("\U0001f600" * 120))] * 30,
        },
        {**APPOINTMENT, "title": "\x01" * 80_000},
        {**REPLY, "\x01" * 80_000: ""},
        {**REPLY, "attachments": ["\x01" * 80_000]},
    ],
    ids=["reply", "appointment", "unknown field", "attachment without folder"],
)
def test_list_of_the_largest_answers_stays_below_1_mb(store, data):
    for number in range(50):
        _write(store, f"{number:03}{'x' * 100}.json", data)
    entries = answers.list_answers(store)
    assert len(entries) == 50
    assert all(entry.get("error", {}).get("code") != "too_large" for entry in entries)
    assert len(json.dumps(entries)) < 1_000_000


def test_list_marks_what_it_cuts(store, tmp_path):
    attached = [str(tmp_path / f"{number}.pdf") for number in range(11)]
    _write(store, "a.json", {**REPLY, "subject": "x" * 101, "attachments": attached})
    [entry] = answers.list_answers(store)
    assert entry["subject"] == "x" * 100 + "…"
    assert entry["attachments"] == [f"{number}.pdf" for number in range(10)] + ["…"]


def test_time_after_the_year_9999_leaves_the_list_usable(store):
    _write(store, "late.json", REPLY, 253_402_300_800)
    _write(store, "a.json", REPLY)
    assert [entry["file"] for entry in answers.list_answers(store)] == ["late.json", "a.json"]


def test_list_goes_on_when_a_file_disappears(store, tmp_path, monkeypatch):
    gone = _write(store, "gone.json", REPLY, TIME + 60)
    _write(store, "a.json", REPLY)
    listed = answers._newest_first

    def list_then_lose(folder):
        found = listed(folder)
        gone.rename(tmp_path / "moved.json")
        return found

    monkeypatch.setattr(answers, "_newest_first", list_then_lose)
    assert [entry["file"] for entry in answers.list_answers(store)] == ["a.json"]


def test_links_are_not_read(store, tmp_path):
    target = tmp_path / "other.json"
    target.write_text(json.dumps(REPLY))
    _link(store.answers / "link.json", target)
    assert answers.list_answers(store) == []
    assert _error(answers.read_answer, store, "link.json") == (
        "answer_unreadable",
        {"file": "link.json"},
    )


def test_read_gives_attachments_as_names(store, tmp_path):
    attached = str(tmp_path / "terms.pdf")
    _write(store, "a.json", {**REPLY, "attachments": [attached]})
    assert answers.read_answer(store, "a.json") == {
        **REPLY,
        "to": "",
        "subject": "",
        "reply_all": False,
        "attachments": ["terms.pdf"],
    }


def test_read_checks_the_answer(store):
    _write(store, "a.json", {**REPLY, "text": 1})
    _write(store, "large.json", b" " * 600_000)
    assert _error(answers.read_answer, store, "a.json") == ("wrong_type", {"field": "text"})
    assert _error(answers.read_answer, store, "large.json") == ("too_large", {})


@pytest.mark.parametrize(
    "file",
    [
        "../x.json",
        "..\\x.json",
        "a.json:b",
        "a:b.json",
        "C:\\x.json",
        "C:x.json",
        "/x.json",
        "x.txt",
        "x.json ",
        ".json",
        "",
        "a\0.json",
        "\ud800.json",
    ],
    ids=ascii,
)
def test_bad_file_name(store, file):
    (store.answers.parent / "x.json").write_text(json.dumps(REPLY))
    assert _error(answers.read_answer, store, file) == ("bad_file_name", {})
    assert _error(answers.read_attachment, store, file, 0, 0) == ("bad_file_name", {})


def test_folder_missing(tmp_path):
    store = Settings(tmp_path / "mails", tmp_path / "answers", 30)
    expected = ("folder_missing", {"folder": str(store.answers)})
    assert _error(answers.list_answers, store) == expected
    assert _error(answers.read_answer, store, "a.json") == expected


def test_missing_answer(store):
    assert _error(answers.read_answer, store, "a.json") == (
        "answer_unreadable",
        {"file": "a.json"},
    )


def test_attachment_without_full_path(store):
    _write(store, "a.json", {**REPLY, "attachments": ["files/terms.pdf"]})
    expected = ("path_not_absolute", {"folder": "files/terms.pdf"})
    assert _error(answers.read_answer, store, "a.json") == expected
    assert _error(answers.read_attachment, store, "a.json", 0, 0) == expected
    [entry] = answers.list_answers(store)
    assert entry["error"] == {"code": expected[0], "values": expected[1]}


@pytest.mark.parametrize(("size", "chunks"), [(1_500_000, 3), (0, 1), (700_000, 1)])
def test_attachment_in_chunks(store, tmp_path, size, chunks):
    content = os.urandom(size)
    path = tmp_path / "plan.pdf"
    path.write_bytes(content)
    _write(store, "a.json", {**REPLY, "attachments": [str(path)]})

    received = b""
    for _ in range(chunks):
        chunk = answers.read_attachment(store, "a.json", 0, len(received))
        assert (chunk["name"], chunk["size"]) == ("plan.pdf", size)
        assert len(json.dumps(chunk)) < 1_000_000
        received += base64.b64decode(chunk["content"])
    assert received == content


@pytest.mark.parametrize("index", [-1, 1])
def test_no_such_attachment(store, tmp_path, index):
    _write(store, "a.json", {**REPLY, "attachments": [str(tmp_path / "plan.pdf")]})
    assert _error(answers.read_attachment, store, "a.json", index, 0) == ("no_such_attachment", {})


def test_appointment_has_no_attachment(store):
    _write(store, "a.json", APPOINTMENT)
    assert _error(answers.read_attachment, store, "a.json", 0, 0) == ("no_such_attachment", {})


def test_attachment_missing(store, tmp_path):
    (tmp_path / "folder").mkdir()
    names = ["gone.pdf", "folder", "a\0.pdf"]
    _write(store, "a.json", {**REPLY, "attachments": [str(tmp_path / name) for name in names]})
    for index, name in enumerate(names):
        assert _error(answers.read_attachment, store, "a.json", index, 0) == (
            "attachment_missing",
            {"name": name},
        )
