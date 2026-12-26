import base64
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import mail_store
from vbkb_mail.formats import MailError
from vbkb_mail.settings import Settings

NOW = datetime(2026, 12, 25, 10, 0, 0)
HEADER = {
    "message_id": "1@example.com",
    "subject": "Offer: Riverside",
    "from": "Anna <anna@example.com>",
    "to": ["office@example.com"],
    "cc": [],
    "date": "2026-12-24T09:30:00.000Z",
}
EML = b"Subject: Offer\r\n\r\nText\r\n"


@pytest.fixture
def store(tmp_path):
    return Settings(tmp_path / "mails", tmp_path / "answers", 30)


def _attachment(name, content):
    encoded = base64.b64encode(content).decode()
    return {"name": name, "type": "application/pdf", "content": encoded}


def test_saves_mail_and_attachments(store):
    attachments = [
        _attachment("Plan 1.pdf", b"one"),
        _attachment("Plan 1.pdf", b"two"),
        _attachment("..\\PLAN_1.PDF", b"three"),
        {"name": "gone.pdf", "type": "application/pdf", "error": "deleted"},
        _attachment("empty.pdf", b""),
    ]
    folder = mail_store.save_mail(store, HEADER, EML, attachments, NOW)

    assert folder == store.mails / "2026-12-25_100000_Offer_Riverside"
    assert (folder / "mail.eml").read_bytes() == EML
    mail = json.loads((folder / "mail.json").read_text("utf-8"))
    entries = mail.pop("attachments")
    head = {"kind": "mail", "purpose": "conversation", "sent": False}
    assert mail == {**head, **HEADER, "reply_to": ""}
    assert entries[0] == {"name": "Plan 1.pdf", "type": "application/pdf", "file": "Plan_1.pdf"}
    assert entries[1]["file"] == "Plan_1_2.pdf"
    assert entries[3] == attachments[3]
    contents = [
        (folder / "attachments" / entry["file"]).read_bytes()
        for entry in entries
        if "file" in entry
    ]
    assert contents == [b"one", b"two", b"three", b""]
    assert {path.name for path in folder.iterdir()} == {"mail.eml", "mail.json", "attachments"}
    assert mail_store.read_mail(folder) == {**mail, "attachments": entries}


def test_only_known_header_fields(store):
    folder = mail_store.save_mail(store, HEADER | {"extra": 1}, EML, [], NOW)
    known = {"kind", "purpose", "sent", *HEADER, "reply_to", "attachments"}
    assert set(mail_store.read_mail(folder)) == known


def test_purpose(store):
    folder = mail_store.save_mail(store, HEADER, EML, [], NOW, "window")
    mail = mail_store.read_mail(folder)
    assert mail.pop("purpose") == "window"
    # Mails saved by older versions do not have the field.
    (folder / "mail.json").write_text(json.dumps(mail), "utf-8")
    assert mail_store.read_mail(folder) == mail


def test_same_second(store):
    names = [mail_store.save_mail(store, HEADER, EML, [], NOW).name for _ in range(3)]
    first = "2026-12-25_100000_Offer_Riverside"
    assert names == [first, first + "_2", first + "_3"]


@pytest.mark.parametrize(
    ("subject", "name"),
    [
        ("", "no_subject"),
        ("  ", "no_subject"),
        ("?! -- ...", "no_subject"),
        ("a" * 41, "a" * 40),
        ("../../x", "x"),
        ("Re: Offer no. 5 and the plans for Riverside", "Re_Offer_no._5_and_the_plans_for_Riversi"),
    ],
)
def test_folder_name(store, subject, name):
    folder = mail_store.save_mail(store, HEADER | {"subject": subject}, EML, [], NOW)
    assert folder == store.mails / f"2026-12-25_100000_{name}"
    assert mail_store.read_mail(folder)["subject"] == subject


@pytest.mark.parametrize("message_id", ["", " "])
def test_without_message_id_nothing_is_created(store, message_id):
    with pytest.raises(MailError) as caught:
        mail_store.save_mail(store, HEADER | {"message_id": message_id}, EML, [], NOW)
    assert caught.value.code == "no_message_id"
    assert not store.mails.exists()


def test_failure_leaves_an_incomplete_folder(store, monkeypatch):
    write = Path.write_bytes

    def fail(path, data):
        if path.name == "Plan.pdf":
            raise OSError("disk full")
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", fail)
    with pytest.raises(OSError, match="disk full"):
        mail_store.save_mail(store, HEADER, EML, [_attachment("Plan.pdf", b"x")], NOW)
    [folder] = store.mails.iterdir()
    assert (folder / "mail.eml").exists()
    assert not (folder / "mail.json").exists()
    with pytest.raises(MailError) as caught:
        mail_store.read_mail(folder)
    assert caught.value.code == "mail_unreadable"


@pytest.mark.skipif(os.name != "nt", reason="Windows marks downloaded files")
def test_files_carry_the_internet_mark(store):
    folder = mail_store.save_mail(store, HEADER, EML, [_attachment("Plan.pdf", b"x")], NOW)
    for path in (folder / "mail.eml", folder / "attachments" / "Plan.pdf"):
        with open(f"{path}:Zone.Identifier", encoding="ascii") as mark:
            assert mark.read() == "[ZoneTransfer]\nZoneId=3\n"


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "[]",
        '{"kind": "reply"}',
        '{"kind": "mail"}',
        '{"kind": "mail", "attachments": [1]}',
        '{"kind": "mail", "attachments": [{"file": "../x"}]}',
        '{"kind": "mail", "attachments": [{"file": "..\\\\x"}]}',
        '{"kind": "mail", "attachments": [{"file": "C:x"}]}',
        '{"kind": "mail", "attachments": [{"file": ".."}]}',
        '{"kind": "mail", "attachments": [{"file": 5}]}',
    ],
)
def test_unreadable_mail(tmp_path, content):
    (tmp_path / "mail.json").write_text(content, "utf-8")
    with pytest.raises(MailError) as caught:
        mail_store.read_mail(tmp_path)
    assert caught.value.code == "mail_unreadable"


@pytest.mark.parametrize(
    ("line", "reply_to"),
    [
        ("Reply-To: Anna Smith <Other@Example.org>", "Anna Smith <Other@Example.org>"),
        ("reply-to: =?utf-8?q?M=C3=BCller?=\r\n <m@example.org>", "Müller <m@example.org>"),
        ("Reply-To: Müller <m@example.org>", "Müller <m@example.org>"),
        ("Reply-To: a@example.org\r\nReply-To: b@example.org", "a@example.org, b@example.org"),
        # Thunderbird reads both all the same.
        ("Reply-To : x@example.org", "x@example.org"),
        ("damaged line\r\nReply-To: Anna\r\n\t<x@example.org>", "Anna <x@example.org>"),
        # Too long to be taken apart in a reasonable time.
        ("Reply-To: " + "a " * 9000 + "<x@example.org>", "a " * 9000 + "<x@example.org>"),
        ("Reply-To:", ""),
        ("X-Other: 1", ""),
        # Thunderbird answers to these too: "Reply" and "Reply All".
        ("Mail-Reply-To: x@example.org", "x@example.org"),
        ("mail-followup-to: list@example.org", "list@example.org"),
        (
            "Mail-Reply-To: eve@example.org\r\nReply-To: a@example.org\r\n"
            "Mail-Followup-To: b@example.org,\r\n c@example.org",
            "eve@example.org, a@example.org, b@example.org, c@example.org",
        ),
        ("X-Mail-Reply-To: x@example.org", ""),
        # Cannot be taken apart: raw, so that no address in it gets lost.
        ("Reply-To: anna@example.com\r\n <x@example.org>", "anna@example.com <x@example.org>"),
        ("Reply-To: Größe <<", "Größe <<"),
        ("Reply-To: =?utf-8?q?A=0AB?= <x@example.org>", "=?utf-8?q?A=0AB?= <x@example.org>"),
    ],
)
def test_reply_address(store, line, reply_to):
    eml = f"Subject: Offer\r\n{line}\r\n\r\nReply-To: text@example.org\r\n".encode()
    folder = mail_store.save_mail(store, HEADER, eml, [], NOW)
    assert mail_store.read_mail(folder)["reply_to"] == reply_to


@pytest.mark.parametrize(
    "eml",
    [
        b"",
        b"\xff\x00\r\n",
        b"Reply-To: " + b"(" * 5000,
        # The strict parser of Python fails on this line.
        b"Content-Type: text/plain; name*\r\n\r\nText",
    ],
)
def test_a_strange_mail_is_saved_all_the_same(store, eml):
    folder = mail_store.save_mail(store, HEADER, eml, [], NOW)
    assert (folder / "mail.eml").read_bytes() == eml
    assert "reply_to" in mail_store.read_mail(folder)


HEAD = (
    "From: Anna <anna@example.com>\nTo: office@example.com\n"
    "Date: Thu, 24 Dec 2026 09:30:00 +0100\nSubject: Offer\n"
)


def _part(kind, content="x", disposition=None):
    lines = [f"Content-Type: {kind}"]
    if disposition:
        lines.append(f"Content-Disposition: {disposition}")
    return "\n".join([*lines, "", content])


def _multi(kind, *parts):
    mark = f"={kind}{len(''.join(parts))}="
    body = "".join(f"--{mark}\n{part}\n" for part in parts)
    return f'Content-Type: multipart/{kind}; boundary="{mark}"\n\n{body}--{mark}--\n'


def _body(tmp_path, message):
    """What `read_text` gives below the four header lines."""
    path = tmp_path / "mail.eml"
    data = message if isinstance(message, bytes) else message.encode()
    path.write_bytes(HEAD.encode() + data)
    text = mail_store.read_text(path)
    assert text.startswith(HEAD + "\n")
    return text.removeprefix(HEAD + "\n")


PLAIN = _part("text/plain; charset=utf-8", "Größe")
HTML = _part("text/html", "<p>Hello</p>")
PHOTO = _part("image/jpeg; name=a.jpg", "x", "inline; filename=a.jpg")
PDF = _part("application/pdf", "x", "attachment; filename=Plan.pdf")
NOTES = _part("text/plain", "minutes", "inline; filename=notes.txt")
PHOTO_LINE = "[image/jpeg: a.jpg]"
PDF_LINE = "[application/pdf: Plan.pdf]"


@pytest.mark.parametrize(
    ("message", "lines"),
    [
        (PLAIN, ["Größe"]),
        (HTML, ["Hello"]),
        # Text around a photo, as phones send it.
        (
            _multi("mixed", PLAIN, PHOTO, _part("text/plain", "below")),
            ["Größe", PHOTO_LINE, "below"],
        ),
        (_multi("mixed", PHOTO, _part("text/plain", "below")), [PHOTO_LINE, "below"]),
        # A mailing list adds its footer.
        (_multi("mixed", HTML, _part("text/plain", "footer")), ["Hello", "footer"]),
        # Text files shown inside the mail.
        (
            _multi("mixed", HTML, _part("text/plain", "minutes", "inline; filename=log.txt")),
            ["Hello", "[log.txt]", "minutes"],
        ),
        (
            _multi("mixed", PLAIN, _part("text/csv", "1;2", "inline; filename=List.csv")),
            ["Größe", "[List.csv]", "1;2"],
        ),
        (
            _multi("mixed", PLAIN, _part("text/plain", "no", "attachment; filename=log.txt")),
            ["Größe", "[text/plain: log.txt]"],
        ),
        # Outlook.
        (
            _multi("mixed", _multi("related", _multi("alternative", PLAIN, HTML), PHOTO), PDF),
            ["Größe", PHOTO_LINE, PDF_LINE],
        ),
        # Apple Mail: the files are only in the HTML version.
        (_multi("alternative", PLAIN, _multi("mixed", HTML, PDF, HTML)), ["Größe", PDF_LINE]),
        (_multi("alternative", PLAIN, _multi("related", HTML, PHOTO)), ["Größe", PHOTO_LINE]),
        # Signed.
        (
            _multi("signed", PLAIN, _part("application/pgp-signature; name=signature.asc")),
            ["Größe", "[application/pgp-signature: signature.asc]"],
        ),
        # Forwarded as an attachment: named, not opened.
        (
            _multi("mixed", PLAIN, _part("message/rfc822; name=Request.eml", HEAD + "\ninner")),
            ["Größe", "[message/rfc822: Request.eml]"],
        ),
        (
            _multi("mixed", PLAIN, _part("message/rfc822", HEAD + "\ninner")),
            ["Größe", "[message/rfc822]"],
        ),
        # The preferred version says nothing.
        (_multi("alternative", _part("text/plain", " \n"), HTML), ["Hello"]),
        (_multi("alternative", HTML, PLAIN), ["Größe"]),
        # A footer inside the HTML version does not make it the plain one.
        (
            _multi("alternative", _multi("mixed", HTML, _part("text/plain", "footer")), PLAIN),
            ["Größe"],
        ),
        # Text files in the version not taken, as Apple Mail sends them.
        (
            _multi("alternative", PLAIN, _multi("mixed", HTML, NOTES, HTML)),
            ["Größe", "[notes.txt]", "minutes"],
        ),
        (
            _multi("alternative", PLAIN, HTML, _part("text/calendar", "BEGIN:VCALENDAR")),
            ["Größe", "[text/calendar]"],
        ),
        # The same files in both versions, two photos without a name in one.
        (
            _multi(
                "alternative", _multi("mixed", PLAIN, NOTES, PDF), _multi("mixed", HTML, NOTES, PDF)
            ),
            ["Größe", "[notes.txt]", "minutes", PDF_LINE],
        ),
        (
            _multi(
                "alternative",
                PLAIN,
                _multi("related", HTML, _part("image/png"), _part("image/png")),
            ),
            ["Größe", "[image/png]", "[image/png]"],
        ),
        (_part("application/pkcs7-mime; name=smime.p7m"), ["[application/pkcs7-mime: smime.p7m]"]),
        (_part("text/plain", ""), ["NO TEXT"]),
    ],
)
def test_read_text(tmp_path, message, lines):
    assert _body(tmp_path, message).split("\n") == lines


@pytest.mark.parametrize(
    ("source", "lines"),
    [
        (
            "<html><head><title>Portal</title><style>p { color: red }</style></head>"
            "<body><p>Good&nbsp;day,</p><script>track()</script>one<br>two &lt;three&gt;</body>",
            ["Good day,", "one", "two <three>"],
        ),
        # The cells of a table stay apart, its rows are lines.
        (
            "<table><tr><th>Project</th><th>Date</th></tr><tr><td>3715</td><td>May</td></tr></table>",
            ["Project Date", "3715 May"],
        ),
        (
            "one<ul><li>two</li></ul>three<blockquote>four</blockquote>",
            ["one", "two", "three", "four"],
        ),
        # Mark-up inside a word does not split it.
        ("<p>River<b>side</b></p>", ["Riverside"]),
        # The end of `head` is missing.
        ("<html><head><style>p {}</style><body><p>Hello</p>", ["Hello"]),
        ("<!--[if mso]><p>Outlook</p><![endif]--><![if !mso]>Hello<![endif]>", ["Hello"]),
        ("Not finished: <b>Hello</b> <a href=", ["Not finished: Hello"]),
        ("<html><body><img src='cid:logo'></body></html>", ["NO TEXT"]),
        # The text that stands in for a picture.
        (
            "<img src='a' alt='Order 3715'><img alt='shipped'/><img src='c' alt=''><img alt>",
            ["Order 3715 shipped"],
        ),
        ("one<center>two</center>three", ["one", "two", "three"]),
    ],
)
def test_html_is_read_as_text(tmp_path, source, lines):
    assert _body(tmp_path, _part("text/html", source)).split("\n") == lines


def test_html_without_text_is_not_preferred(tmp_path):
    message = _multi("alternative", _part("text/html", "<p> </p>"), _part("text/enriched", "Hello"))
    assert _body(tmp_path, message) == "Hello"


def test_html_that_cannot_be_converted_stays_as_it_is(tmp_path, monkeypatch):
    def fail(self, data):
        raise AssertionError("unexpected mark-up")

    monkeypatch.setattr(mail_store.HTMLParser, "feed", fail)
    assert _body(tmp_path, HTML) == "<p>Hello</p>"


@pytest.mark.parametrize("charset", ["x-unknown", "hex", '"a\0b"', "us-ascii"])
def test_a_strange_charset_does_not_stop_reading(tmp_path, charset):
    odd = _part(f"text/plain; charset={charset}", "Gr\udcf6\udcdfe")
    message = _multi("mixed", odd, PLAIN).encode("utf-8", "surrogateescape")
    assert _body(tmp_path, message).split("\n") == ["Gr\ufffd\ufffde", "Größe"]


def test_names_and_headers_stay_on_their_line(tmp_path):
    path = tmp_path / "mail.eml"
    path.write_bytes(
        b"Subject: =?utf-8?q?Offer=0AFrom:_boss?=\r\n"
        b"From: a@example.com\r\n <x@example.org>\r\n\r\none\r\ntwo"
    )
    assert mail_store.read_text(path) == (
        "From: a@example.com <x@example.org>\nTo: \nDate: \nSubject: Offer From: boss\n\none\ntwo"
    )


@pytest.mark.parametrize(
    "data",
    [
        None,
        b"",
        b"\x00\xff\xfe",
        b"Content-Type: multipart/mixed; boundary=a\r\n\r\ntext",
        b"Content-Type: text/plain; name*\r\n\r\ntext",
    ],
)
def test_a_damaged_mail_cannot_be_read(tmp_path, data):
    if data is not None:
        (tmp_path / "mail.eml").write_bytes(data)
    with pytest.raises(MailError) as caught:
        mail_store.read_text(tmp_path / "mail.eml")
    assert caught.value.code == "mail_unreadable"
