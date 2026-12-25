"""Checks the answer and appointment files the AI writes."""

import json
import re
from datetime import datetime, timedelta

MAX_BYTES = 500_000

# Field name -> default; `None` marks a required field.
_FIELDS = {
    "reply": {
        "message_id": None,
        "to": "",
        "subject": "",
        "text": None,
        "reply_all": False,
        "attachments": [],
    },
    "appointment": {
        "title": None,
        "start": None,
        "end": "",
        "all_day": False,
        "location": "",
        "note": "",
    },
}


class MailError(Exception):
    """A failure the user gets to see: the add-on builds the sentence from `code` and `values`."""

    def __init__(self, code: str, **values: str) -> None:
        super().__init__(code, values)
        self.code = code
        self.values = values


def parse_answer(data: bytes) -> dict:
    """The content of an answer file, complete with defaults."""
    if len(data) >= MAX_BYTES:
        raise MailError("too_large")
    try:
        # `utf-8-sig`: an editor may have saved the file with a BOM.
        raw = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise MailError("not_json") from None
    if not isinstance(raw, dict):
        raise MailError("not_json")

    if "kind" not in raw:
        raise MailError("missing_field", field="kind")
    kind = raw["kind"]
    if not isinstance(kind, str):
        raise MailError("wrong_type", field="kind")
    if kind not in _FIELDS:
        raise MailError("unknown_kind")

    fields = _FIELDS[kind]
    for name in raw:
        if name != "kind" and name not in fields:
            raise MailError("unknown_field", field=name.encode("utf-8", "replace").decode())

    answer = {"kind": kind}
    for name, default in fields.items():
        if name not in raw:
            if default is None:
                raise MailError("missing_field", field=name)
            answer[name] = list(default) if isinstance(default, list) else default
            continue
        value = raw[name]
        expected = str if default is None else type(default)
        if not isinstance(value, expected):
            raise MailError("wrong_type", field=name)
        if expected is list and not all(isinstance(item, str) and item for item in value):
            raise MailError("wrong_type", field=name)
        if expected is not bool and has_surrogate("".join(value)):
            raise MailError("wrong_type", field=name)
        if name == "message_id":
            value = _without_brackets(value)
        if default is None and not value.strip():
            raise MailError("missing_field", field=name)
        answer[name] = value

    if kind == "appointment":
        _check_times(answer, has_end="end" in raw)
    return answer


def _without_brackets(message_id: str) -> str:
    """Thunderbird compares the bare ID; an AI may write it as in the header of a mail."""
    text = message_id.strip()
    return text[1:-1].strip() if text.startswith("<") and text.endswith(">") else message_id


def has_surrogate(text: str) -> bool:
    """Half an emoji: valid as a `\\u` escape in JSON, but it cannot be written as UTF-8."""
    return any("\ud800" <= char <= "\udfff" for char in text)


def _check_times(answer: dict, has_end: bool) -> None:
    all_day = answer["all_day"]
    start = _time(answer["start"], all_day, "start")
    if not has_end:
        if all_day:
            answer["end"] = answer["start"]
            return
        try:
            end = start + timedelta(hours=1)
        except OverflowError:
            raise MailError("bad_time", field="start") from None
        answer["end"] = end.isoformat(timespec="minutes")
    elif _time(answer["end"], all_day, "end") < start:
        raise MailError("bad_time", field="end")


def _time(value: str, all_day: bool, field: str) -> datetime:
    """Local time: `2027-01-05T10:00`, for an all-day appointment `2027-01-05`."""
    pattern = r"\d{4}-\d\d-\d\d" if all_day else r"\d{4}-\d\d-\d\dT\d\d:\d\d"
    if re.fullmatch(pattern, value, re.ASCII):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    raise MailError("bad_time", field=field)
