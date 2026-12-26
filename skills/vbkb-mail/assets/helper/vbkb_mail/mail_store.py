"""Saves a mail as a folder the AI can read: `mail.eml`, `attachments`, `mail.json`."""

import base64
import email
import email.policy
import json
import os
import re
from datetime import datetime
from email.errors import InvalidHeaderDefect
from email.message import EmailMessage
from html.parser import HTMLParser
from pathlib import Path

from . import names
from .formats import MailError
from .settings import Settings, write_json

_HEADER = ("message_id", "subject", "from", "to", "cc", "date")


def save_mail(
    settings: Settings,
    header: dict,
    eml: bytes,
    attachments: list[dict],
    now: datetime,
    purpose: str = "conversation",
    sent: bool = False,
) -> Path:
    """The new folder. If saving fails halfway, it stays behind without `mail.json`.

    `purpose` is `window` for a mail that is only worked on in the window of the add-on.
    `sent`: the sender is the user, with one of the addresses set up in Thunderbird.
    """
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
    mail = {"kind": "mail", "purpose": purpose, "sent": sent}
    mail |= {field: header[field] for field in _HEADER}
    # Every address besides `from` an answer may go to; the add-on does not hand them over.
    mail |= {"reply_to": _reply_to(eml), "attachments": entries}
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


def read_text(path: Path) -> str:
    """Sender, recipient, date, subject and the whole text of a mail file, HTML without its tags.

    A line in square brackets names a part: a file, or the text that follows.
    """
    unreadable = MailError("mail_unreadable", folder=str(path.parent))
    try:
        message = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
        lost = message.get_content_maintype() == "multipart" and not message.is_multipart()
        parts = _parts(message)
    except Exception:
        # On a line it does not expect, the parser of Python fails in many ways.
        raise unreadable from None
    if lost or not message.keys():
        raise unreadable
    head = []
    for name in ("From", "To", "Date", "Subject"):
        raw = [value for key, value in message.raw_items() if key.lower() == name.lower()]
        head.append(f"{name}: {_decoded(name, raw)}")
    body = []
    for _, name, text in parts:
        body += [line for line in (name and f"[{name}]", text) if line.strip()]
    return "\n".join([*head, "", *(body or ["NO TEXT"])])


def _parts(part: EmailMessage) -> list[tuple[str, str, str]]:
    """What there is to read, in order: kind (`plain`, `html` …, `file`), name and text."""
    kind = part.get_content_type()
    name = " ".join((part.get_filename() or "").split())
    if kind.startswith("multipart/") and part.is_multipart() and not part.is_attachment():
        versions = [_parts(child) for child in part.iter_parts()]
        if kind == "multipart/alternative":
            return _one_version(versions)
        return [entry for version in versions for entry in version]
    if not kind.startswith("text/") or part.is_attachment():
        # An attached mail too: it lies in `attachments` and is read from there, with its sender.
        return [("file", "", f"[{kind}: {name}]" if name else f"[{kind}]")]

    data = part.get_payload(decode=True)
    try:
        text = data.decode(part.get_content_charset("utf-8"), "replace")
    except (LookupError, ValueError):
        # A charset Python does not know.
        text = data.decode("utf-8", "replace")
    if kind == "text/html":
        text = _without_tags(text)
    return [(part.get_content_subtype(), name, text.replace("\r\n", "\n").strip("\n"))]


class _WithoutTags(HTMLParser):
    """The text of an HTML mail: blocks and line breaks as lines, a space between table cells."""

    LINES = frozenset(
        "address article blockquote br caption center dd div dl dt footer h1 h2 h3 h4 h5 h6 "
        "header hr li ol p pre section table tr ul".split()
    )
    CELLS = frozenset({"td", "th"})
    # Not `head`: if its end is missing, the whole mail would be lost.
    SILENT = frozenset({"script", "style", "title"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pieces: list[str] = []
        self._silent = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._silent = tag in self.SILENT
        self._separate(tag)
        if tag == "img" and (alt := dict(attrs).get("alt")):
            # What the mail says in place of the picture; some mails consist of pictures only.
            self.pieces.append(f" {alt} ")

    def handle_endtag(self, tag: str) -> None:
        self._silent = False
        self._separate(tag)

    def handle_data(self, data: str) -> None:
        if not self._silent:
            self.pieces.append(data)

    def _separate(self, tag: str) -> None:
        if tag in self.LINES:
            self.pieces.append("\n")
        elif tag in self.CELLS:
            self.pieces.append(" ")


def _without_tags(source: str) -> str:
    """The text a person sees in the HTML; the source itself if it cannot be converted."""
    parser = _WithoutTags()
    try:
        parser.feed(source)
        parser.close()
    except Exception:
        # The mail stays readable, only with its tags.
        return source
    lines = (" ".join(line.split()) for line in "".join(parser.pieces).splitlines())
    return "\n".join(line for line in lines if line)


def _one_version(versions: list[list[tuple[str, str, str]]]) -> list[tuple[str, str, str]]:
    """One of several versions of the same text: plain before HTML, an empty one last."""

    def rank(version: list[tuple[str, str, str]]) -> int:
        kinds = [kind for kind, _, text in version if kind != "file" and text.strip()]
        return {"plain": 0, "html": 1}.get(kinds[0], 2) if kinds else 3

    best = min(versions, key=rank)
    result = best
    for version in versions:
        if version is best:
            continue
        # Apple Mail puts the files into the HTML version, an invitation is a version of its own.
        more = [
            (kind, name, text) if name or kind == "file" else ("file", "", f"[text/{kind}]")
            for kind, name, text in version
            if name or kind not in ("plain", "html")
        ]
        result = result + [entry for entry in more if entry not in result]
    return result


def _reply_to(eml: bytes) -> str:
    # Python ends the header at the first damaged line, Thunderbird reads on. The answer would go
    # to an address nobody was told about.
    text = "\n" + eml.decode("ascii", "surrogateescape").replace("\r\n", "\n").replace("\r", "\n")
    head = text.partition("\n\n")[0]
    # All three, whichever wins: "Reply" or "Reply All" is not decided yet.
    names_ = "reply-to|mail-reply-to|mail-followup-to"
    found = re.findall(rf"\n(?:{names_})[^\S\n]*:(.*(?:\n[ \t].*)*)", head, re.IGNORECASE)
    return _decoded("Reply-To", [value.strip() for value in found])


def _decoded(name: str, raw: list[str]) -> str:
    """The decoded header on one line. If it cannot be taken apart, raw: no address gets lost."""
    # For a senseless line of 100 KB, Python needs half a minute.
    if sum(map(len, raw)) <= 10_000:
        try:
            values = [email.policy.default.header_fetch_parse(name, value) for value in raw]
            if not any(isinstance(flaw, InvalidHeaderDefect) for v in values for flaw in v.defects):
                return " ".join(", ".join(values).split())
        except Exception:
            # On a line it does not expect, the parser of Python fails in many ways.
            pass
    text = ", ".join(raw).encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    return " ".join(text.split())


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
