"""Britisch-englische Anzeigetexte des Pakets `mail`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Prüfung (`vbkb check`) und Lücken der Einrichtung
    "mail.missing": "missing: {setting}",
    "mail.read_pointer_missing": (
        "Mail channel: read pointer missing — create it with: vbkb mail-read-pointer (anything "
        "received until then stays unanswered)"
    ),
    # Geheimnisse: wofür (in der Meldung über ein fehlendes Geheimnis)
    "mail.secret.imap_pass": "password of the incoming mail for questions by mail",
    "mail.secret.smtp_pass": "password of the outgoing mail for questions by mail",
    "mail.secret.secret_code": "secret code that must appear in the text of every question by mail",
    "mail.secret_missing": (
        "Secret {name} is missing ({for_what}) — set it in the administration with “Set”, or add "
        "the line `{name}=…` to the file {file}."
    ),
    "mail.secret_missing_without_file": (
        "Secret {name} is missing ({for_what}): no secrets file is set in the config ({setting})."
    ),
    # Befehle: Kurztext in der Befehlsliste, Meldungen im Terminal
    "mail.cli.mail_check.help": (
        "Check the connection of a channel: incoming mail (read only) and outgoing mail (without "
        "sending)."
    ),
    "mail.cli.mail_read_pointer.help": (
        "Create the read pointer of a channel at the newest message (--new: create an existing "
        "one again); anything received until then stays unanswered."
    ),
    "mail.cli.not_enabled": "Add-on mail is not in {setting} — the channel is off.",
    "mail.cli.not_readable": "Config not readable: {reason}",
    "mail.cli.busy": "The mail channel is working right now (service) — try again in a minute.",
    "mail.cli.created": (
        "Read pointer of the mail channel created: mark={mark}. Anything received until then "
        "stays unanswered."
    ),
    "mail.cli.exists": (
        "Read pointer of the mail channel already exists (mark={mark}) — unchanged. If it is "
        "created again, questions since the last run stay unanswered."
    ),
    "mail.cli.exists_command": "Create it again with: vbkb mail-read-pointer --new",
    "mail.cli.mailbox_not_reachable": "Mail channel: {reason}",
    "mail.cli.incomplete": "Mail channel is not fully set up — {reason}",
    "mail.cli.setup_missing": "Mail channel is not fully set up — {gaps}",
    "mail.cli.incoming_ok": (
        "Incoming mail {host}: login OK, folder {folder} opened read only (validity {valid}, "
        "highest number {uid})."
    ),
    "mail.cli.incoming_failed": "Incoming mail: {reason}",
    "mail.cli.outgoing_ok": "Outgoing mail {host}: login OK (nothing sent).",
    "mail.cli.outgoing_failed": "Outgoing mail {host}: {reason}",
    "mail.cli.without_fact": "not stated",
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.mail.whitelist": (
        "Who may ask by mail, in addition to the secret code in the mail: per entry the sender "
        "address and a name, upper and lower case in the address does not matter. Without an "
        "entry no mail is fetched."
    ),
    "config.mail.whitelist.identifier": "Address the questions come from.",
    "config.mail.whitelist.name": "Name of the person, only for the overview.",
    "config.mail.imap.host": (
        "Server for incoming mail (IMAP); required. The connection is always directly encrypted."
    ),
    "config.mail.imap.user": "Login name for incoming mail; required.",
    "config.mail.imap.port": "Port for incoming mail, directly encrypted; usually 993.",
    "config.mail.imap.folder": (
        "Folder in the mailbox from which the questions are read. Nothing is changed in it."
    ),
    "config.mail.imap.deadline_s": (
        "The scan computer waits at most this many seconds for an answer from the incoming mail "
        "server."
    ),
    "config.mail.smtp.host": (
        "Server for outgoing mail (SMTP) for the answers; required. The connection is always "
        "directly encrypted."
    ),
    "config.mail.smtp.user": "Login name for outgoing mail; required.",
    "config.mail.smtp.port": "Port for outgoing mail, directly encrypted; usually 465.",
    "config.mail.smtp.sender": (
        "Sender address of the answers; empty = the login name for outgoing mail."
    ),
    "config.mail.smtp.deadline_s": (
        "The scan computer waits at most this many seconds for an answer from the outgoing mail "
        "server."
    ),
    "config.mail.attachment_mb": (
        "Largest original file in MB that is attached to an answer. Larger ones are not sent."
    ),
    "config.mail.forwarding_prefix": (
        "If the subject begins with one of these prefixes, the mail counts as forwarded; upper "
        "and lower case does not matter. If the original mail is not attached as a file, the "
        "answer to an upload says that only the attachments are stored."
    ),
    # Page of the admin interface
    "admin.page.mail.title": "Mail",
    "admin.page.mail.intro": (
        "Employees write their question to a mailbox of its own and get the answer back by mail. "
        "For this the scan computer needs incoming mail to fetch the questions and outgoing mail "
        "to answer them."
    ),
    "admin.section.mail.allowed.title": "Who may ask",
    "admin.section.mail.allowed.text": (
        "A sender address can be forged. That is why two things must be right: the address is on "
        "the list, and the secret code is in the text of the mail."
    ),
    "admin.section.mail.incoming.title": "Incoming mail",
    "admin.section.mail.incoming.text": (
        "The mailbox the questions are sent to. The scan computer only reads in it."
    ),
    "admin.section.mail.outgoing.title": "Outgoing mail",
    "admin.section.mail.outgoing.text": (
        "The server through which the answers are sent. Often the same provider as for incoming "
        "mail."
    ),
    "admin.section.mail.attachments.title": "Attachments",
    "admin.section.mail.attachments.text": (
        "Up to which size an original file is attached to an answer. Many mailboxes do not "
        "accept very large mails."
    ),
    "admin.section.mail.actions.title": "Check and start",
    "admin.section.mail.actions.text": (
        "The check logs in with the saved values and shows whether the login works on both "
        "servers; nothing is sent. Finally you create the read pointer once: only what arrives "
        "after that is answered."
    ),
    "admin.confirm.mail.read_pointer": (
        "Everything received until now stays unanswered. Create the read pointer?"
    ),
    "admin.secret.geheimcode": "Secret code in the text of the mail",
    "admin.secret.imap_pass": "Password for incoming mail",
    "admin.secret.smtp_pass": "Password for outgoing mail",
    "admin.label.mail.whitelist": "People allowed",
    "admin.label.mail.whitelist.identifier": "Mail address",
    "admin.label.mail.whitelist.name": "Name",
    "admin.label.mail.imap.host": "Server",
    "admin.label.mail.imap.user": "Login name",
    "admin.label.mail.imap.port": "Port",
    "admin.label.mail.imap.folder": "Folder",
    "admin.label.mail.imap.deadline_s": "Time limit",
    "admin.unit.mail.imap.deadline_s": "seconds",
    "admin.label.mail.smtp.host": "Server",
    "admin.label.mail.smtp.user": "Login name",
    "admin.label.mail.smtp.port": "Port",
    "admin.label.mail.smtp.sender": "Sender",
    "admin.label.mail.smtp.deadline_s": "Time limit",
    "admin.unit.mail.smtp.deadline_s": "seconds",
    "admin.label.mail.attachment_mb": "Largest file in an answer",
    "admin.unit.mail.attachment_mb": "MB",
    "admin.label.mail.forwarding_prefix": "Prefixes of forwarded mails",
}
