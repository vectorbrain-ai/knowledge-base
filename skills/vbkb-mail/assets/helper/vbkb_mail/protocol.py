"""The add-on's side: messages from Thunderbird, each with its length in front."""

import base64
import hashlib
import json
import struct
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from . import VERSION, answers, appointment, cleanup, mail_store, settings
from .formats import MailError

# Thunderbird closes the connection when it gets more.
MAX_REPLY = 1024 * 1024

_LENGTH = struct.Struct("=I")
_TEXT_FIELDS = ("message_id", "subject", "from", "date")
_LIST_FIELDS = ("to", "cc")


def serve(stdin: BinaryIO, stdout: BinaryIO, home: Path) -> None:
    """Answers every message until the input closes."""
    while len(length := stdin.read(_LENGTH.size)) == _LENGTH.size:
        (size,) = _LENGTH.unpack(length)
        message = stdin.read(size)
        if len(message) < size:
            return
        reply = _encoded(_answer(message, home))
        if len(reply) > MAX_REPLY:
            reply = _encoded(failure(ValueError("the reply is too large")))
        stdout.write(_LENGTH.pack(len(reply)) + reply)
        stdout.flush()


def failure(error: Exception) -> dict:
    """The reply for a command that failed, for both sides."""
    if isinstance(error, MailError):
        code, values = error.code, error.values
    elif isinstance(error, OSError):
        # Failed reads already are a `MailError`. A swap of two files names the target second.
        path = error.filename2 or error.filename or ""
        code, values = "write_failed", {"path": str(path), "reason": error.strerror or str(error)}
    else:
        reason = traceback.format_exception_only(error)[-1].strip()
        code, values = "internal", {"reason": reason[:500]}
    return {"version": VERSION, "error": {"code": code, "values": values}}


def saved_settings(home: Path) -> settings.Settings:
    saved = settings.load(home)
    if saved is None:
        raise MailError("not_configured")
    return saved


def _answer(message: bytes, home: Path) -> dict:
    try:
        try:
            request = json.loads(message)
        except (ValueError, RecursionError):
            raise MailError("bad_request", field="") from None
        if not isinstance(request, dict):
            raise MailError("bad_request", field="")
        command = _field(request, "command", str)
        if command not in _COMMANDS:
            raise MailError("unknown_command", command=command)
        return {"version": VERSION, "ok": _COMMANDS[command](home, request)}
    except Exception as error:
        return failure(error)


def _encoded(reply: dict) -> bytes:
    # Half an emoji cannot be written as UTF-8; as a `\u` escape it is valid JSON.
    return json.dumps(reply, ensure_ascii=False).encode("utf-8", "backslashreplace")


def _field(values: dict, name: str, kind: type):
    # `type`, because `True` is an `int` in Python.
    if type(values.get(name)) is not kind:
        raise MailError("bad_request", field=name)
    return values[name]


def _number(values: dict, name: str) -> int:
    number = _field(values, name, int)
    if number < 0:
        raise MailError("bad_request", field=name)
    return number


def _bytes(values: dict, name: str) -> bytes:
    text = _field(values, name, str)
    try:
        return base64.b64decode(text, validate=True)
    except ValueError:
        raise MailError("bad_request", field=name) from None


def _settings_read(home: Path, request: dict) -> dict:
    saved = settings.load(home)
    return _shown(saved or settings.proposal(home), configured=saved is not None)


def _settings_write(home: Path, request: dict) -> dict:
    mails, answers_folder = _field(request, "mails", str), _field(request, "answers", str)
    saved = settings.save(home, mails, answers_folder, request.get("keep_days"))
    return _shown(saved, configured=True)


def _shown(values: settings.Settings, configured: bool) -> dict:
    return {
        "configured": configured,
        "mails": str(values.mails),
        "answers": str(values.answers),
        "keep_days": values.keep_days,
    }


def _mail_save(home: Path, request: dict) -> dict:
    header = _field(request, "header", dict)
    for name in _TEXT_FIELDS:
        _field(header, name, str)
    for name in _LIST_FIELDS:
        if not all(isinstance(address, str) for address in _field(header, name, list)):
            raise MailError("bad_request", field=name)
    eml = _bytes(request, "eml")
    attachments = _field(request, "attachments", list)
    for attachment in attachments:
        if not isinstance(attachment, dict):
            raise MailError("bad_request", field="attachments")
        _field(attachment, "name", str)
        _field(attachment, "type", str)
        if "error" in attachment:
            _field(attachment, "error", str)
        else:
            # Checked before the folder exists, so a bad one does not leave half a mail.
            _bytes(attachment, "content")

    saved = saved_settings(home)
    folder = mail_store.save_mail(saved, header, eml, attachments, datetime.now())
    _clean_up(saved)
    failed = [attachment["name"] for attachment in attachments if "error" in attachment]
    return {"folder": str(folder), "failed": failed}


def _answers_list(home: Path, request: dict) -> list[dict]:
    saved = saved_settings(home)
    entries = answers.list_answers(saved)
    _clean_up(saved)
    return entries


def _clean_up(saved: settings.Settings) -> None:
    try:
        cleanup.clean_up(saved, time.time())
    except Exception:
        # The mail is saved or the list is read; that must not look like a failure.
        traceback.print_exc()


def _answer_read(home: Path, request: dict) -> dict:
    file = _field(request, "file", str)
    return answers.read_answer(saved_settings(home), file)


def _attachment_read(home: Path, request: dict) -> dict:
    file = _field(request, "file", str)
    index, offset = _number(request, "index"), _number(request, "offset")
    return answers.read_attachment(saved_settings(home), file, index, offset)


def _appointment_read(home: Path, request: dict) -> dict:
    file = _field(request, "file", str)
    content = answers.read_answer(saved_settings(home), file)
    if content["kind"] != "appointment":
        raise MailError("not_an_appointment", file=file)
    # The same file stays the same appointment, a changed one is new.
    digest = hashlib.sha256(json.dumps([file, content]).encode()).hexdigest()
    message = appointment.to_message(content, f"{digest}@vbkb-mail.invalid", datetime.now(UTC))
    return {"content": base64.b64encode(message).decode("ascii")}


_COMMANDS = {
    "settings_read": _settings_read,
    "settings_write": _settings_write,
    "mail_save": _mail_save,
    "answers_list": _answers_list,
    "answer_read": _answer_read,
    "attachment_read": _attachment_read,
    "appointment_read": _appointment_read,
}
