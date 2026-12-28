"""The add-on's side: messages from Thunderbird, each with its length in front."""

import base64
import hashlib
import json
import os
import queue
import struct
import threading
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from . import (
    VERSION,
    ai_run,
    answers,
    appointment,
    cases,
    cleanup,
    instruction,
    mail_store,
    settings,
    sorting,
    workstation,
)
from .formats import MailError

# Thunderbird closes the connection when it gets more.
MAX_REPLY = 1024 * 1024

_LENGTH = struct.Struct("=I")
_TEXT_FIELDS = ("message_id", "subject", "from", "date")
_LIST_FIELDS = ("to", "cc")
_AI_FIELDS = ("setup", "ai", "ai_program", "ai_model")


def serve(stdin: BinaryIO, stdout: BinaryIO, home: Path) -> None:
    """Answers every message until the input closes.

    A command that was read is carried out even if the input closes right after it: Thunderbird
    may do that for a single message. What still waits behind it is not begun.
    """
    messages = queue.SimpleQueue()
    # Read apart from the work: a closed window must end a running AI.
    reader = threading.Thread(target=_receive, args=(stdin, messages), daemon=True)
    reader.start()
    while (message := messages.get()) is not None:
        reply = _encoded(_answer(message, home))
        if len(reply) > MAX_REPLY:
            reply = _encoded(failure(ValueError("the reply is too large")))
        try:
            stdout.write(_LENGTH.pack(len(reply)) + reply)
            stdout.flush()
        except OSError:
            # Nobody is there to read it; the work is done all the same.
            break
        if ai_run.closed.is_set():
            break
    # Python crashes if it ends while a thread still reads the standard input.
    reader.join()


def _receive(stdin: BinaryIO, messages: queue.SimpleQueue) -> None:
    try:
        while len(length := stdin.read(_LENGTH.size)) == _LENGTH.size:
            (size,) = _LENGTH.unpack(length)
            message = stdin.read(size)
            if len(message) < size:
                break
            messages.put(message)
    finally:
        ai_run.closed.set()
        messages.put(None)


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


def _complete_settings(home: Path) -> tuple[settings.Settings, bool]:
    """The settings with what is found here for the empty ones, and whether they are saved."""
    saved = settings.load(home)
    return workstation.complete(saved or settings.proposal(home)), saved is not None


def _case_settings(home: Path) -> settings.Settings:
    """For the commands that need the cases or the AI."""
    values, configured = _complete_settings(home)
    if not configured:
        raise MailError("not_configured")
    return values


def _settings_read(home: Path, request: dict) -> dict:
    values, configured = _complete_settings(home)
    return {
        "configured": configured,
        "mails": str(values.mails),
        "answers": str(values.answers),
        "keep_days": values.keep_days,
        "setup": values.setup,
        "ai": values.ai,
        "ai_program": values.ai_program,
        "ai_model": values.ai_model,
    }


def _settings_write(home: Path, request: dict) -> dict:
    mails, answers_folder = _field(request, "mails", str), _field(request, "answers", str)
    ai_fields = {name: _field(request, name, str) for name in _AI_FIELDS}
    # `save` checks the days itself: an empty field of the page has its own message.
    settings.save(home, mails, answers_folder, request.get("keep_days"), **ai_fields)
    return _settings_read(home, request)


def _mail_save(home: Path, request: dict) -> dict:
    purpose = _field(request, "purpose", str)
    if purpose not in ("conversation", "window"):
        raise MailError("bad_request", field="purpose")
    sent = _field(request, "sent", bool)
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
    folder = mail_store.save_mail(saved, header, eml, attachments, datetime.now(), purpose, sent)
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


def _mail_folder(home: Path, request: dict) -> Path:
    """The folder of a saved mail; only its name comes from the add-on."""
    given = _field(request, "folder", str)
    name = given.replace("\\", "/").rpartition("/")[2]
    mails = saved_settings(home).mails
    # On Windows, `:` is a drive or a hidden stream.
    if ":" not in name:
        try:
            # Different for a link, for `..`, and for an empty name.
            real = os.path.realpath(mails)
            if os.path.realpath(mails / name) == os.path.join(real, name):
                return mails / name
        except (OSError, ValueError):
            pass
    raise MailError("not_a_mail", folder=given)


def _case_find(home: Path, request: dict) -> dict:
    folder = _mail_folder(home, request)
    hint, language = _field(request, "hint", str), _field(request, "language", str)
    return sorting.find_case(_case_settings(home), home, folder, hint, language)


def _case_list(home: Path, request: dict) -> list[str]:
    return cases.with_cases(cases.company(_case_settings(home)))


def _case_remember(home: Path, request: dict) -> dict:
    folder = _mail_folder(home, request)
    case, instead_of = _field(request, "case", str), _field(request, "instead_of", str)
    return sorting.remember(_case_settings(home), home, folder, case, instead_of)


def _folders_choose(home: Path, request: dict) -> dict:
    folder = _mail_folder(home, request)
    case, what, hint = (_field(request, name, str) for name in ("case", "what", "hint"))
    confirmed = _field(request, "confirmed", bool)
    return sorting.choose_folders(_case_settings(home), folder, case, what, hint, confirmed)


def _put_files(home: Path, request: dict) -> list[dict]:
    folder = _mail_folder(home, request)
    # `sorting` checks the entries, as `instruction` does with the dialog.
    case, files = _field(request, "case", str), _field(request, "files", list)
    return sorting.put_files(_case_settings(home), folder, case, files)


def _instruction_run(home: Path, request: dict) -> dict:
    folder = _mail_folder(home, request)
    text, dialog = _field(request, "instruction", str), _field(request, "dialog", list)
    may_ask, language = _field(request, "may_ask", bool), _field(request, "language", str)
    return instruction.carry_out(_case_settings(home), folder, text, dialog, may_ask, language)


_COMMANDS = {
    "settings_read": _settings_read,
    "settings_write": _settings_write,
    "mail_save": _mail_save,
    "case_find": _case_find,
    "case_list": _case_list,
    "case_remember": _case_remember,
    "folders_choose": _folders_choose,
    "put_files": _put_files,
    "instruction_run": _instruction_run,
    "answers_list": _answers_list,
    "answer_read": _answer_read,
    "attachment_read": _attachment_read,
    "appointment_read": _appointment_read,
}
