import email
import email.policy
from datetime import UTC, datetime, timedelta, timezone

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import appointment, formats

UID = "riverside-1@vbkb-mail"
NOW = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)


def message(**fields) -> bytes:
    data = {
        "kind": "appointment",
        "title": "Riverside",
        "start": "2027-01-05T10:00",
        "end": "2027-01-05T11:30",
        "all_day": False,
        "location": "",
        "note": "",
    }
    return appointment.to_message({**data, **fields}, UID, NOW)


def all_day(start: str, end: str) -> bytes:
    return message(all_day=True, start=start, end=end)


def headers(data: bytes) -> bytes:
    return data.partition(b"\r\n\r\n")[0]


def calendar(data: bytes) -> list[str]:
    """The lines of the calendar part, unfolded."""
    body = data.partition(b"\r\n\r\n")[2]
    return body.replace(b"\r\n ", b"").decode("utf-8").split("\r\n")


def subject(data: bytes) -> str:
    return email.message_from_bytes(data, policy=email.policy.default)["Subject"]


def test_message():
    assert calendar(message()) == [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//vbkb-mail//EN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{UID}",
        "DTSTAMP:20261225T100000Z",
        "DTSTART:20270105T100000",
        "DTEND:20270105T113000",
        "SUMMARY:Riverside",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]


def test_headers():
    lines = headers(message()).split(b"\r\n")
    assert b"Content-Type: text/calendar; method=PUBLISH; charset=utf-8" in lines
    assert b"Date: Fri, 25 Dec 2026 10:00:00 +0000" in lines
    assert subject(message()) == "Riverside"
    # Thunderbird shows this name in every language.
    assert b"From: vbkb-mail <mail-assistant@vbkb-mail.invalid>" in lines
    assert b"To: vbkb-mail <mail-assistant@vbkb-mail.invalid>" in lines


def test_the_time_stamp_is_in_utc():
    now = datetime(2026, 12, 25, 11, 0, tzinfo=timezone(timedelta(hours=1)))
    data = appointment.to_message(formats_example(), UID, now)
    assert "DTSTAMP:20261225T100000Z" in calendar(data)


def formats_example() -> dict:
    return formats.parse_answer(
        b'{"kind": "appointment", "title": "Riverside", "start": "2027-01-05T10:00"}'
    )


def test_takes_what_parse_answer_returns():
    assert "DTEND:20270105T110000" in calendar(appointment.to_message(formats_example(), UID, NOW))


@pytest.mark.parametrize(
    ("start", "end", "after"),
    [("2027-01-05", "2027-01-05", "20270106"), ("2027-01-30", "2027-01-31", "20270201")],
)
def test_all_day_ends_on_the_following_day(start, end, after):
    lines = calendar(all_day(start, end))
    assert f"DTSTART;VALUE=DATE:{start.replace('-', '')}" in lines
    assert f"DTEND;VALUE=DATE:{after}" in lines


def test_all_day_on_the_last_possible_day():
    with pytest.raises(formats.MailError) as info:
        all_day("9999-12-31", "9999-12-31")
    assert (info.value.code, info.value.values) == ("bad_time", {"field": "end"})


def test_text_is_escaped():
    lines = calendar(message(title="a, b; c\\n", location="x\ry", note="one\r\ntwo\nthree\x00"))
    assert "SUMMARY:a\\, b\\; c\\\\n" in lines
    assert "LOCATION:x\\ny" in lines
    assert "DESCRIPTION:one\\ntwo\\nthree" in lines


def test_long_lines_are_folded_between_characters():
    note = "aäß€😀" * 60
    data = message(note=note)
    body = data.partition(b"\r\n\r\n")[2]
    for line in body.split(b"\r\n"):
        assert len(line) <= 75
        line.decode("utf-8")
    assert f"DESCRIPTION:{note}" in calendar(data)


@pytest.mark.parametrize("newline", ["\r\n", "\n", "\r", "\u2028", "\x85", "\x0b"])
def test_a_title_cannot_add_lines(newline):
    data = message(title=f"Riverside{newline}ATTENDEE:mailto:anna@example.com")
    assert not any(line.startswith("ATTENDEE") for line in calendar(data))
    assert len(email.message_from_bytes(data)) == len(email.message_from_bytes(message()))
    assert subject(data) == "Riverside ATTENDEE:mailto:anna@example.com"


def test_a_uid_cannot_add_lines():
    data = appointment.to_message(formats_example(), "1\r\nATTENDEE:x", NOW)
    assert "UID:1\\nATTENDEE:x" in calendar(data)


@pytest.mark.parametrize("title", ["Müller & Søn", "Prüfung €😀 " * 20 + "x", "=?utf-8?q?x?="])
def test_subject_is_encoded(title):
    data = message(title=title)
    assert headers(data).isascii()
    assert max(map(len, headers(data).split(b"\r\n"))) <= 78
    assert subject(data) == title


def test_half_a_surrogate_pair_does_not_break_the_message():
    assert "SUMMARY:x?" in calendar(message(title="x\ud83d"))
