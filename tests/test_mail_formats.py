import json

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import VERSION, formats

REPLY = {"kind": "reply", "message_id": "1@example.com", "text": "Hello Anna"}
APPOINTMENT = {"kind": "appointment", "title": "Riverside", "start": "2027-01-05T10:00"}


def encode(data: object) -> bytes:
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def rejected(data: bytes) -> formats.MailError:
    with pytest.raises(formats.MailError) as info:
        formats.parse_answer(data)
    return info.value


def test_version():
    assert VERSION == "3"


def test_reply_gets_the_defaults():
    assert formats.parse_answer(encode(REPLY)) == {
        **REPLY,
        "to": "",
        "subject": "",
        "reply_all": False,
        "attachments": [],
    }


@pytest.mark.parametrize("written", ["<1@example.com>", " < 1@example.com >\n"])
def test_brackets_around_the_message_id_are_removed(written):
    answer = formats.parse_answer(encode({**REPLY, "message_id": written}))
    assert answer["message_id"] == "1@example.com"


def test_reply_keeps_what_it_says():
    full = {
        **REPLY,
        "to": "Anna",
        "subject": "Re: 3715",
        "reply_all": True,
        "attachments": ["Z:\\templates\\terms.pdf"],
    }
    assert formats.parse_answer(encode(full)) == full


def test_appointment_gets_the_defaults():
    assert formats.parse_answer(encode(APPOINTMENT)) == {
        **APPOINTMENT,
        "end": "2027-01-05T11:00",
        "all_day": False,
        "location": "",
        "note": "",
    }


def test_all_day_appointment_without_end_is_that_day():
    data = {**APPOINTMENT, "start": "2027-01-05", "all_day": True}
    assert formats.parse_answer(encode(data))["end"] == "2027-01-05"


@pytest.mark.parametrize("data", [REPLY, APPOINTMENT])
def test_bom_and_crlf_are_read(data):
    edited = b"\xef\xbb\xbf" + json.dumps(data, indent=2).replace("\n", "\r\n").encode("utf-8")
    assert formats.parse_answer(edited) == formats.parse_answer(encode(data))


@pytest.mark.parametrize(
    "data",
    [b"", b"{", b"\xff\xfe{}", b"[1]", b'"reply"', b"[" * 100_000, b"1" * 10_000],
)
def test_not_json(data):
    assert rejected(data).code == "not_json"


@pytest.mark.parametrize("kind", ["mail", "Reply", ""])
def test_unknown_kind(kind):
    assert rejected(encode({**REPLY, "kind": kind})).code == "unknown_kind"


@pytest.mark.parametrize(
    ("data", "code", "field"),
    [
        ({**REPLY, "attachment": []}, "unknown_field", "attachment"),
        ({**APPOINTMENT, "text": "x"}, "unknown_field", "text"),
        ({"message_id": "1", "text": "x"}, "missing_field", "kind"),
        ({"kind": "reply", "text": "x"}, "missing_field", "message_id"),
        ({"kind": "reply", "message_id": "1"}, "missing_field", "text"),
        ({**REPLY, "message_id": ""}, "missing_field", "message_id"),
        ({**REPLY, "message_id": "< >"}, "missing_field", "message_id"),
        ({**REPLY, "text": " \r\n\t"}, "missing_field", "text"),
        ({"kind": "appointment", "start": "2027-01-05T10:00"}, "missing_field", "title"),
        ({"kind": "appointment", "title": "x"}, "missing_field", "start"),
        ({**APPOINTMENT, "title": " "}, "missing_field", "title"),
        ({**REPLY, "kind": 1}, "wrong_type", "kind"),
        ({**REPLY, "text": True}, "wrong_type", "text"),
        ({**REPLY, "message_id": 7}, "wrong_type", "message_id"),
        ({**REPLY, "to": ["Anna"]}, "wrong_type", "to"),
        ({**REPLY, "subject": None}, "wrong_type", "subject"),
        ({**REPLY, "reply_all": 1}, "wrong_type", "reply_all"),
        ({**REPLY, "attachments": "a.pdf"}, "wrong_type", "attachments"),
        ({**REPLY, "attachments": ["a.pdf", True]}, "wrong_type", "attachments"),
        ({**REPLY, "attachments": ["a.pdf", ""]}, "wrong_type", "attachments"),
        ({**APPOINTMENT, "all_day": "no"}, "wrong_type", "all_day"),
        ({**APPOINTMENT, "start": 2027}, "wrong_type", "start"),
        ({**APPOINTMENT, "end": False}, "wrong_type", "end"),
    ],
)
def test_field_errors_name_the_field(data, code, field):
    error = rejected(encode(data))
    assert (error.code, error.values) == (code, {"field": field})


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"start": "tomorrow"}, "start"),
        ({"start": "2027-01-05"}, "start"),
        ({"start": "2027-02-30T10:00"}, "start"),
        ({"start": "2027-01-05T10:00+01:00"}, "start"),
        ({"start": "2027-01-05 10:00"}, "start"),
        ({"end": "2027-01-05T09:59"}, "end"),
        ({"end": "2027-01-06"}, "end"),
        ({"all_day": True}, "start"),
        ({"all_day": True, "start": "2027-01-05", "end": "2027-01-05T11:00"}, "end"),
        ({"all_day": True, "start": "2027-01-05", "end": "2027-01-04"}, "end"),
        ({"start": "9999-12-31T23:30"}, "start"),
    ],
)
def test_bad_time(changes, field):
    error = rejected(encode({**APPOINTMENT, **changes}))
    assert (error.code, error.values) == ("bad_time", {"field": field})


@pytest.mark.parametrize(
    ("data", "code", "field"),
    [
        ({**REPLY, "text": "a\ud800"}, "wrong_type", "text"),
        ({**REPLY, "attachments": ["\ud800.pdf"]}, "wrong_type", "attachments"),
        ({**APPOINTMENT, "note": "\udc00"}, "wrong_type", "note"),
        ({**REPLY, "x\ud800": ""}, "unknown_field", "x?"),
    ],
    ids=["text", "attachments", "note", "field name"],
)
def test_half_an_emoji_is_rejected(data, code, field):
    error = rejected(json.dumps(data).encode())
    assert (error.code, error.values) == (code, {"field": field})


def test_escaped_emoji_is_read():
    data = json.dumps({**REPLY, "text": "\U0001f600"}).encode()
    assert formats.parse_answer(data)["text"] == "\U0001f600"


def test_too_large_from_500_000_bytes():
    data = encode(REPLY)
    assert formats.parse_answer(data.ljust(499_999))["text"] == "Hello Anna"
    assert rejected(data.ljust(500_000)).code == "too_large"
