"""Saves a mail as a folder the AI can read: `mail.eml`, `attachments`, `mail.json`."""

import base64
import json
import os
import re
from datetime import datetime
from pathlib import Path

from . import names
from .formats import MailError
from .settings import Settings, write_json

_HEADER = ("message_id", "subject", "from", "to", "cc", "date")


def save_mail(
    settings: Settings, header: dict, eml: bytes, attachments: list[dict], now: datetime
) -> Path:
    """The new folder. If saving fails halfway, it stays behind without `mail.json`."""
    if not header["message_id"].strip():
        raise MailError("no_message_id")
    subject = names.safe_title(header["subject"], 40) or "no_subject"
    folder = names.free_path(settings.mails / f"{now:%Y-%m-%d_%H%M%S}_{subject}")
    (folder / "attachments").mkdir(parents=True)
    _write_marked(folder / "mail.eml", eml)

    entries = []
    for attachment in attachments:
        entry = {"name": attachment["name"], "type": attachment["type"]}
        if "error" in attachment:
            entry["error"] = attachment["error"]
        else:
            name = names.safe_name(attachment["name"], 80)
            path = names.free_path(folder / "attachments" / name)
            _write_marked(path, base64.b64decode(attachment["content"], validate=True))
            entry["file"] = path.name
        entries.append(entry)

    # Last: a folder with `mail.json` is complete.
    mail = {"kind": "mail", **{field: header[field] for field in _HEADER}, "attachments": entries}
    write_json(folder / "mail.json", mail)
    return folder


def read_mail(folder: Path) -> dict:
    """The content of `mail.json`; every `file` in it is a plain name."""
    try:
        mail = json.loads((folder / "mail.json").read_bytes().decode("utf-8-sig"))
        if mail["kind"] == "mail" and all(_plain(entry) for entry in mail["attachments"]):
            return mail
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    raise MailError("mail_unreadable", folder=str(folder))


def _plain(entry: dict) -> bool:
    if "file" not in entry:
        return isinstance(entry, dict)
    return re.fullmatch(r"(?!\.\.?$)[^/\\:]+", entry["file"]) is not None


def _write_marked(path: Path, data: bytes) -> None:
    path.write_bytes(data)
    if os.name == "nt":
        try:
            # "From the internet": Office opens the file in protected view.
            with open(f"{path}:Zone.Identifier", "w", encoding="ascii") as mark:
                mark.write("[ZoneTransfer]\nZoneId=3\n")
        except OSError:
            # Some network drives and USB sticks cannot store the mark.
            pass
