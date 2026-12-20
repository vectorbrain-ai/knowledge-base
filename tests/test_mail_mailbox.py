"""Add-on `mail`, mailbox: IMAP only directly encrypted with checked certificate, read-only,
one folder; UID, UIDVALIDITY and arrival time; which text of a mail counts.

Also: which text counts, mailbox gone, a mail that does not load. Written against the IMAP
replacement `tests\\environment\\imap_replace.py`, never against a real mailbox. The cases that only
become visible with the channel are in `test_mail_channel.py`, the log in `test_mail_watcher.py`.
"""

import ssl
from datetime import UTC, datetime
from email.message import EmailMessage

import pytest

from tests.environment.imap_replace import ImapReplace
from vbkb import domain
from vbkb.addons.mail import imap_mailbox

T0 = int(datetime(2026, 12, 12, 8, 0, tzinfo=UTC).timestamp())
ACCESS = imap_mailbox.Access(
    host="imap.example.test",
    port=993,
    user="fragen@beispiel.test",
    password="Kenn-W0rt!",
    folder="INBOX",
    deadline_s=17,
)


def mail(
    text: str = "Wie ist der Stand bei 4711?",
    sender: str = "Kurt Chef <Chef@Beispiel.TEST>",
    subject: str = "Stand",
    identifier: str = "<frage-1@beispiel.test>",
) -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "fragen@beispiel.test"
    message["Subject"] = subject
    message["Message-ID"] = identifier
    message.set_content(text)
    return message.as_bytes()


def multipart(*parts: tuple[str, str, bytes, str | None]) -> bytes:
    """Multipart mail from (main type, subtype, content, file name)."""
    message = EmailMessage()
    message["From"] = "chef@beispiel.test"
    message["Subject"] = "Mehrteilig"
    message.make_mixed()
    for main, under, content, name in parts:
        part = EmailMessage()
        if main == "text":
            part.set_content(content.decode("utf-8"), subtype=under)
        else:
            part.set_content(content, maintype=main, subtype=under)
        if name:
            part.add_header("Content-Disposition", "attachment", filename=name)
        message.attach(part)
    return message.as_bytes()


@pytest.fixture
def replace(monkeypatch) -> ImapReplace:
    return ImapReplace().insert(monkeypatch)


# --- Connection ---------------------------------------------------------------------------------


def test_connection_directly_encrypted_with_checked_certificate_and_deadline(replace):
    """IMAP4_SSL (never STARTTLS), with
    checked certificate and hostname and the timeout of the setting (17 s)."""
    with imap_mailbox.connection(ACCESS):
        pass
    (connection,) = replace.connections
    assert (connection.host, connection.port, connection.deadline) == ("imap.example.test", 993, 17)
    assert isinstance(connection.context, ssl.SSLContext)
    assert connection.context.check_hostname
    assert connection.context.verify_mode is ssl.CERT_REQUIRED
    assert connection.login == ("fragen@beispiel.test", "Kenn-W0rt!")


def test_folder_opened_read_only_and_logged_out_on_cleanup(replace):
    """One folder, read-only; on leaving,
    the mailbox logs out - also after an error."""
    with pytest.raises(RuntimeError):
        with imap_mailbox.connection(ACCESS):
            raise RuntimeError("mitten im Lauf")
    (connection,) = replace.connections
    assert (connection.folder, connection.only_read) == ("INBOX", True)
    assert connection.logout


def test_mailbox_offers_nothing_to_change_it(replace):
    """The channel offers no way to change the mailbox."""
    public = {n for n in dir(imap_mailbox.Mailbox) if not n.startswith("_")}
    assert public == {
        "valid",
        "highest_uid",
        "uid_to",
        "uid_since",
        "incoming_time",
        "fetch",
    }


@pytest.mark.parametrize(
    "fault_place",
    ["fault", "reject", "folder"],
    ids=["server_rel_path", "login_fails", "folder_missing"],
)
def test_mailbox_not_reachable_is_environment(replace, fault_place):
    """Mailbox password changed or server gone - the run fails before the first
    message, as environment; the message never names the password."""
    if fault_place == "fault":
        replace.fault = ConnectionRefusedError("Verbindung abgelehnt")
    elif fault_place == "reject":
        replace.reject = "[AUTHENTICATIONFAILED] Anmeldung abgelehnt"
    else:
        replace.folder = "Posteingang"
    with pytest.raises(imap_mailbox.MailboxError) as error:
        with imap_mailbox.connection(ACCESS):
            pass
    assert isinstance(error.value, domain.Environment)
    assert "Kenn-W0rt!" not in str(error.value)
    assert "imap.example.test" in str(error.value)


def test_mail_does_not_load_is_environment(replace):
    """If a mail does not load within the deadline, the fetch fails as
    environment (the run ends before the first reply, without deadline)."""
    replace.store(mail(), T0, uid=7)
    replace.load_not.add(7)
    with imap_mailbox.connection(ACCESS) as compartment:
        with pytest.raises(imap_mailbox.MailboxError, match="timed out"):
            compartment.fetch(7)


# --- Numbers, validity, arrival time ------------------------------------------------------------


def test_reads_only_newer_uids(replace):
    """Read pointer at 10 -> only UID 11 ("second"), with its
    UID; the highest UID is 11."""
    replace.store(mail("first"), T0, uid=10)
    replace.store(mail("secondary"), T0 + 60, uid=11)
    with imap_mailbox.connection(ACCESS) as compartment:
        assert compartment.uid_to(10) == [11]
        raw = compartment.fetch(11)
        assert compartment.highest_uid() == 11
    assert raw.uid == 11
    assert imap_mailbox.split(raw.raw).text.strip() == "secondary"


def test_uids_after_the_highest_is_empty(replace):
    """ "n:*" always hits the highest UID at the server; it does not count as new."""
    replace.store(mail(), T0, uid=10)
    with imap_mailbox.connection(ACCESS) as compartment:
        assert compartment.uid_to(10) == []


def test_highest_uid_without_contents(replace):
    """Only searched, no content loaded."""
    replace.store(mail(), T0, uid=3)
    replace.store(mail(), T0, uid=9)
    with imap_mailbox.connection(ACCESS) as compartment:
        assert compartment.highest_uid() == 9
    assert replace.command_with("FETCH") == []


def test_highest_uid_empty_mailbox(replace):
    with imap_mailbox.connection(ACCESS) as compartment:
        assert compartment.highest_uid() == 0


def test_validity_is_read_read_only(replace):
    with imap_mailbox.connection(ACCESS) as compartment:
        assert compartment.valid() == "555"
    assert replace.connections[0].only_read is True


def test_validity_without_a_statement_of_the_server_is_empty(monkeypatch):
    ImapReplace(valid=None).insert(monkeypatch)
    with imap_mailbox.connection(ACCESS) as compartment:
        assert compartment.valid() == ""


def test_arrival_time_is_carried_per_mail(replace):
    """If the server lacks it, it is empty."""
    replace.store(mail(), T0, uid=1)
    replace.store(mail(), None, uid=2)
    with imap_mailbox.connection(ACCESS) as compartment:
        assert compartment.fetch(1).incoming == T0
        assert compartment.fetch(2).incoming is None


def test_arrival_time_also_after_the_content(replace):
    """Also if the server puts it behind the content."""
    replace.time_back = True
    replace.store(mail("Frage"), T0 + 5, uid=4)
    with imap_mailbox.connection(ACCESS) as compartment:
        raw = compartment.fetch(4)
    assert raw.incoming == T0 + 5
    assert imap_mailbox.split(raw.raw).text.strip() == "Frage"


def test_arrival_time_of_a_single_mail(replace):
    """By UID, without loading the content."""
    replace.store(mail(), T0 + 42, uid=12)
    with imap_mailbox.connection(ACCESS) as compartment:
        assert compartment.incoming_time(12) == T0 + 42
        assert compartment.incoming_time(99) is None
    assert all("BODY.PEEK[]" not in " ".join(b) for b in replace.command_with("FETCH"))


def test_since_returns_only_later_ones_sorted_by_arrival_time(replace):
    """Searched with SINCE, not the
    whole mailbox; only mails after the time, sorted by arrival time (not by number)."""
    replace.store(mail(), T0 - 40 * 86400, uid=1)  # weeks before: not even looked at
    replace.store(mail(), T0 - 60, uid=2)  # before
    replace.store(mail(), T0 + 120, uid=3)
    replace.store(mail(), T0 + 60, uid=4)
    with imap_mailbox.connection(ACCESS) as compartment:
        assert compartment.uid_since(T0) == [4, 3]
    (search,) = replace.command_with("SEARCH")
    assert "SINCE" in search and "ALL" not in search
    question = {b[1] for b in replace.command_with("FETCH")}
    assert "1" not in question


# --- Which text counts --------------------------------------------------------------------------


def test_split_basic_fields():
    """Sender (address), subject, text, message identifier."""
    split = imap_mailbox.split(mail("Frage 4711", subject="Stand 4711"))
    assert split.sender == "Chef@Beispiel.TEST"
    assert split.subject == "Stand 4711"
    assert split.text.strip() == "Frage 4711"
    assert split.identifier == "<frage-1@beispiel.test>"


def test_first_text_part_counts():
    raw = multipart(
        ("text", "plain", b"erster Teil", None),
        ("text", "plain", b"zweiter Teil", None),
    )
    assert imap_mailbox.split(raw).text.strip() == "erster Teil"


def test_html_only_multipart_has_no_text():
    raw = multipart(("text", "html", b"<p>Frage</p>", None))
    assert imap_mailbox.split(raw).text == ""


def test_html_with_a_text_attachment_takes_the_attachment():
    raw = multipart(
        ("text", "html", b"<p>Hallo</p>", None),
        ("text", "plain", b"Sesam4711 Frage im Anhang", "frage.txt"),
    )
    assert imap_mailbox.split(raw).text.strip() == "Sesam4711 Frage im Anhang"


def test_html_with_an_attached_mail_takes_its_text():
    message = EmailMessage()
    message["From"] = "chef@beispiel.test"
    message.set_content("<p>siehe Anhang</p>", subtype="html")
    inside = EmailMessage()
    inside["From"] = "chef@beispiel.test"
    inside.set_content("Text der weitergeleiteten Mail")
    message.add_attachment(inside)
    assert message.get_content_type() == "multipart/mixed"
    assert imap_mailbox.split(message.as_bytes()).text.strip() == "Text der weitergeleiteten Mail"


def test_single_part_html_is_the_source_text():
    message = EmailMessage()
    message["From"] = "chef@beispiel.test"
    message.set_content("<p>Sesam4711 Frage</p>", subtype="html")
    assert imap_mailbox.split(message.as_bytes()).text.strip() == "<p>Sesam4711 Frage</p>"


@pytest.mark.parametrize("error", [AttributeError("broken"), RecursionError("zu tief")])
def test_any_error_while_splitting_is_unsplittable(monkeypatch, error):
    """`split` works only on bytes in memory;
    any error there means "this mail cannot be split" (path UNLESBAR)."""

    def raises(message):
        raise error

    monkeypatch.setattr(imap_mailbox, "_text", raises)
    with pytest.raises(imap_mailbox.Split):
        imap_mailbox.split(mail("Frage 4711"))


def test_only_a_pdf_or_image_has_no_text():
    raw = multipart(("application", "pdf", b"%PDF-1.4", "plan.pdf"))
    assert imap_mailbox.split(raw).text == ""
    image = EmailMessage()
    image["From"] = "chef@beispiel.test"
    image.set_content(b"\x89PNG", maintype="image", subtype="png")
    assert imap_mailbox.split(image.as_bytes()).text == ""


def test_unknown_charset_does_not_raise():
    """Single-part and multipart: sender and text arrive."""
    single_part = (
        b"From: spam@werbung.test\r\nSubject: Angebot\r\n"
        b'Content-Type: text/plain; charset="x-unbekannt"\r\n\r\nGuten Tag\r\n'
    )
    multipart_ = (
        b"From: spam@werbung.test\r\nSubject: Angebot\r\nMIME-Version: 1.0\r\n"
        b'Content-Type: multipart/alternative; boundary="g"\r\n\r\n--g\r\n'
        b'Content-Type: text/plain; charset="x-unbekannt"\r\n\r\nGuten Tag\r\n--g--\r\n'
    )
    for raw in (single_part, multipart_):
        split = imap_mailbox.split(raw)
        assert split.sender == "spam@werbung.test"
        assert "Guten Tag" in split.text


def test_known_charset_is_read_correctly():
    raw = (
        b"From: chef@beispiel.test\r\nSubject: =?iso-8859-1?q?Gr=FC=DFe?=\r\n"
        b'Content-Type: text/plain; charset="iso-8859-1"\r\n'
        b"Content-Transfer-Encoding: 8bit\r\n\r\n" + "Grüße ä".encode("latin-1") + b"\r\n"
    )
    split = imap_mailbox.split(raw)
    assert split.text.strip() == "Grüße ä"
    assert split.subject == "Grüße"


def test_single_part_forwarded_mail_has_no_text():
    """A mail whose only part is a forwarded mail arrives with sender and
    empty text."""
    inside = mail("inside")
    raw = (
        b"From: chef@beispiel.test\r\nSubject: Fwd\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: message/rfc822\r\n\r\n" + inside
    )
    split = imap_mailbox.split(raw)
    assert (split.sender, split.text) == ("chef@beispiel.test", "")


# --- Attachments --------------------------------------------------------------------------------


def test_split_returns_the_attachments_with_name_and_content():
    """Text stays the first text part; each attachment comes with name and content."""
    message = EmailMessage()
    message["From"] = "chef@beispiel.test"
    message.set_content("Sesam4711 bitte zu 1001 ablegen")
    message.add_attachment(
        b"%PDF-1.4 eins", maintype="application", subtype="pdf", filename="scan.pdf"
    )
    message.add_attachment(b"\x89PNG", maintype="image", subtype="png", filename="foto.png")
    split = imap_mailbox.split(message.as_bytes())
    assert split.text.strip() == "Sesam4711 bitte zu 1001 ablegen"
    assert split.attachments == (("scan.pdf", b"%PDF-1.4 eins"), ("foto.png", b"\x89PNG"))
    assert imap_mailbox.split(mail()).attachments == ()


def test_attachment_without_a_name_is_called_attachment_number():
    """A part without a name is called `attachment_<n>` (the storage visibly rejects it: no
    extension)."""
    raw = multipart(
        ("text", "plain", b"Sesam4711 ablegen", None),
        ("application", "pdf", b"%PDF-1.4 mit", "plan.pdf"),
        ("application", "octet-stream", b"ohne Namen", None),
    )
    split = imap_mailbox.split(raw)
    assert [name for name, _ in split.attachments] == ["plan.pdf", "attachment_2"]
    assert split.attachments[1][1] == b"ohne Namen"


def _as_enclosure(inside: bytes, file_name: str | None) -> bytes:
    """A mail with code to which a mail "forwarded as attachment" is attached (message/rfc822)."""
    header = (
        b'Content-Disposition: attachment; filename="%s"\r\n' % file_name.encode()
        if file_name
        else b""
    )
    return (
        b"From: chef@beispiel.test\r\nSubject: WG: Freigabe\r\nMIME-Version: 1.0\r\n"
        b'Content-Type: multipart/mixed; boundary="G"\r\n\r\n'
        b"--G\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nSesam4711 bitte zu 1001 ablegen\r\n"
        b"--G\r\nContent-Type: message/rfc822\r\n" + header + b"\r\n" + inside + b"\r\n--G--\r\n"
    )


@pytest.mark.parametrize(
    ("file_name", "expected"),
    [
        (None, "Freigabe Los 2.eml"),  # without a name: the subject of the attached mail
        ("Freigabe Los 2", "Freigabe Los 2.eml"),  # Exchange: subject without extension
        ("freigabe.EML", "freigabe.EML"),  # extension already there
    ],
)
def test_mail_forwarded_as_attachment_is_called_eml(file_name, expected):
    """An attached mail ("forwarded as attachment") is a finished mail file and always gets the
    extension `.eml`, so that the mobile upload accepts it; content is the mail unchanged."""
    inside = mail("Freigabe erteilt", subject="Freigabe Los 2")
    (attachment,) = imap_mailbox.split(_as_enclosure(inside, file_name)).attachments
    assert attachment[0] == expected
    attached = imap_mailbox.split(attachment[1])
    assert (attached.subject, attached.text.strip()) == ("Freigabe Los 2", "Freigabe erteilt")
    assert b"Sesam4711" not in attachment[1]


def test_as_attachment_without_name_and_subject_is_called_attachment_number_eml():
    """Without file name and without subject: `attachment_<n>.eml`."""
    inside = b"From: a@beispiel.test\r\n\r\nnur Text\r\n"
    (attachment,) = imap_mailbox.split(_as_enclosure(inside, None)).attachments
    assert attachment[0] == "attachment_1.eml"


def test_attachments_of_the_attached_mail_come_along_individually():
    """The attachments of a mail forwarded as attachment additionally come along individually, so
    that they are stored and read next to the mail - one level deep: a mail inside the attached
    mail comes as `.eml`, its own attachments do not."""
    whole_inside = EmailMessage()
    whole_inside["Subject"] = "Alt"
    whole_inside.set_content("ältere Mail")
    whole_inside.add_attachment(
        b"%PDF alt", maintype="application", subtype="pdf", filename="alt.pdf"
    )
    inside = EmailMessage()
    inside["Subject"] = "Freigabe Los 2"
    inside.set_content("Freigabe erteilt")
    inside.add_attachment(b"%PDF-1.4 LV", maintype="application", subtype="pdf", filename="lv.pdf")
    inside.add_attachment(
        b"%PDF-1.4 Plan", maintype="application", subtype="pdf", filename="plan.pdf"
    )
    inside.add_attachment(whole_inside)
    attachments = imap_mailbox.split(_as_enclosure(inside.as_bytes(), None)).attachments
    assert [name for name, _ in attachments] == [
        "Freigabe Los 2.eml",
        "lv.pdf",
        "plan.pdf",
        "Alt.eml",
    ]
    assert attachments[1][1] == b"%PDF-1.4 LV"
    assert [n for n, _ in imap_mailbox.split(attachments[3][1]).attachments] == ["alt.pdf"]


def _signed(inside: EmailMessage, log: str, sig: str) -> bytes:
    """A signed mail (`multipart/signed`): part 1 the content, part 2 the signature."""
    message = EmailMessage()
    message["From"] = "chef@beispiel.test"
    message["Subject"] = "Signiert"
    message.set_type("multipart/signed")
    message.set_param("protocol", log)
    signature = EmailMessage()
    main, under = log.split("/")
    signature.set_content(b"SIGNATUR", maintype=main, subtype=under)
    signature.add_header("Content-Disposition", "attachment", filename=sig)
    message.set_payload([inside, signature])
    return message.as_bytes()


@pytest.mark.parametrize(
    ("log", "sig"),
    [("application/pkcs7-signature", "smime.p7s"), ("application/pgp-signature", "signature.asc")],
)
def test_signed_question_has_no_attachment(log, sig):
    """With `multipart/signed` only the signed content counts; the signature
    (S/MIME or PGP) is not an attachment."""
    inside = EmailMessage()
    inside.set_content("Sesam4711 Stand 1001?")
    split = imap_mailbox.split(_signed(inside, log, sig))
    assert split.attachments == ()
    assert split.text.strip() == "Sesam4711 Stand 1001?"


def test_signed_mail_with_a_pdf_returns_exactly_the_pdf():
    """If the signed content contains a PDF, exactly this one arrives."""
    inside = EmailMessage()
    inside.set_content("Bitte ablegen unter Projekte/1001/Verträge")
    inside.add_attachment(b"%PDF-1.4", maintype="application", subtype="pdf", filename="plan.pdf")
    split = imap_mailbox.split(_signed(inside, "application/pkcs7-signature", "smime.p7s"))
    assert split.attachments == (("plan.pdf", b"%PDF-1.4"),)


def test_embedded_image_is_not_an_attachment():
    """An image the HTML text points to via its Content-ID (signature logo) is not an
    attachment - otherwise every question with a signature logo would go to the storage
    instead of the AI."""
    message = EmailMessage()
    message["From"] = "chef@beispiel.test"
    message.set_content("<p>Sesam4711 Stand 1001?<img src='cid:logo'></p>", subtype="html")
    message.add_related(
        b"\x89PNG", maintype="image", subtype="png", cid="<logo>", filename="image001.png"
    )
    assert message.get_content_type() == "multipart/related"
    assert imap_mailbox.split(message.as_bytes()).attachments == ()
