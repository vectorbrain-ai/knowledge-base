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
        "Secret {name} is missing from the secrets file {file} ({for_what}) — add the "
        "line `{name}=…` there."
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
        "Read pointer of the mail channel already exists (mark={mark}) — unchanged. Create it "
        "again only with --new; questions since the last run would then stay unanswered."
    ),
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
        "Who may ask by mail: per entry the sender address (identifier, case does not matter) and"
        " a name. Required; the secret code must also be in the text of the mail."
    ),
    "config.mail.whitelist.identifier": "Sender address of the authorized person.",
    "config.mail.whitelist.name": "Name of the authorized person, for people.",
    "config.mail.imap.host": "Incoming mail (IMAP), directly encrypted only; required.",
    "config.mail.imap.user": "Login name for incoming mail; required. The password is IMAP_PASS.",
    "config.mail.imap.port": "Port for incoming mail, directly encrypted (usually 993).",
    "config.mail.imap.folder": "The one folder that is read (read only).",
    "config.mail.imap.deadline_s": "Time limit per connection to incoming mail in seconds.",
    "config.mail.smtp.host": (
        "Outgoing mail (SMTP) for the answers, directly encrypted only; required."
    ),
    "config.mail.smtp.user": "Login name for outgoing mail; required. The password is SMTP_PASS.",
    "config.mail.smtp.port": "Port for outgoing mail, directly encrypted (usually 465).",
    "config.mail.smtp.sender": "Sender of the answers; empty = the login name for outgoing mail.",
    "config.mail.smtp.deadline_s": "Time limit per sending in seconds.",
    "config.mail.attachment_mb": (
        "Largest file in MB (1 MB = 1,000,000 bytes) attached to an answer as the original; "
        "larger ones are not sent."
    ),
    "config.mail.forwarding_prefix": (
        "Prefixes in the subject that mark a forwarded mail (case does not matter). If the "
        "original mail is not attached as a file, the storage answer says that only the "
        "attachments were stored."
    ),
}
