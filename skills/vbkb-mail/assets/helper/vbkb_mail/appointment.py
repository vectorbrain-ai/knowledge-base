"""Turns an appointment file into a message Thunderbird offers to add to the calendar."""

import re
from datetime import UTC, date, datetime, timedelta
from email.header import Header
from email.utils import format_datetime

from .formats import MailError


def to_message(appointment: dict, uid: str, now: datetime) -> bytes:
    """`appointment` comes from `formats.parse_answer`; `now` carries its time zone.

    Thunderbird recognises an appointment it already has by `uid`.
    """
    now = now.astimezone(UTC)
    # Always encoded, so nothing in the title can act as a header of its own.
    title = _clean(" ".join(appointment["title"].split()))
    subject = Header(title, "utf-8", header_name="Subject").encode(linesep="\r\n")
    lines = [
        "From: Mail assistant <mail-assistant@vbkb-mail.invalid>",
        "To: Mail assistant <mail-assistant@vbkb-mail.invalid>",
        f"Subject: {subject}",
        f"Date: {format_datetime(now)}",
        "MIME-Version: 1.0",
        "Content-Type: text/calendar; method=PUBLISH; charset=utf-8",
        "Content-Transfer-Encoding: 8bit",
        "",
        *(_fold(line) for line in _calendar(appointment, uid, now)),
        "",
    ]
    return "\r\n".join(lines).encode("utf-8")


def _calendar(appointment: dict, uid: str, now: datetime) -> list[str]:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//vbkb-mail//EN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{_escape(uid)}",
        f"DTSTAMP:{now:%Y%m%dT%H%M%SZ}",
        *_times(appointment),
        f"SUMMARY:{_escape(appointment['title'])}",
    ]
    if appointment["location"]:
        lines.append(f"LOCATION:{_escape(appointment['location'])}")
    if appointment["note"]:
        lines.append(f"DESCRIPTION:{_escape(appointment['note'])}")
    return [*lines, "END:VEVENT", "END:VCALENDAR"]


def _times(appointment: dict) -> list[str]:
    start, end = appointment["start"], appointment["end"]
    if not appointment["all_day"]:
        # Without a zone the time means local time.
        return [f"DTSTART:{_digits(start)}00", f"DTEND:{_digits(end)}00"]
    try:
        # The calendar format names the first day that is no longer part of it.
        after = date.fromisoformat(end) + timedelta(days=1)
    except OverflowError:
        raise MailError("bad_time", field="end") from None
    return [
        f"DTSTART;VALUE=DATE:{_digits(start)}",
        f"DTEND;VALUE=DATE:{_digits(after.isoformat())}",
    ]


def _digits(time: str) -> str:
    return time.replace("-", "").replace(":", "")


def _clean(text: str) -> str:
    """Without control characters and halves of surrogate pairs, which JSON lets through."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    return text.encode("utf-8", "replace").decode("utf-8")


def _escape(text: str) -> str:
    text = re.sub(r"([\\;,])", r"\\\1", _clean(text))
    return re.sub(r"\r\n|\r|\n", r"\\n", text)


def _fold(line: str) -> str:
    """At most 75 bytes per line; a continuation starts with a space."""
    folded, size = [], 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > 75:
            folded.append("\r\n ")
            size = 1
        folded.append(char)
        size += width
    return "".join(folded)
