"""Deutsche Anzeigetexte des Pakets `mail`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Prüfung (`vbkb check`) und Lücken der Einrichtung
    "mail.missing": "missing: {setting}",
    "mail.read_pointer_missing": (
        "Kanal mail: Lesezeiger fehlt — anlegen mit: vbkb mail-read-pointer (alles bis dahin "
        "Eingegangene bleibt unbeantwortet)"
    ),
    # Geheimnisse: wofür (in der Meldung über ein fehlendes Geheimnis)
    "mail.secret.imap_pass": "Passwort des Posteingangs der Fragen per Mail",
    "mail.secret.smtp_pass": "Passwort des Postausgangs der Fragen per Mail",
    "mail.secret.secret_code": "Geheimcode, der im Text jeder Frage per Mail stehen muss",
    "mail.secret_missing": (
        "Geheimnis {name} fehlt in der Geheimnisdatei {file} ({for_what}) — dort als "
        "Zeile `{name}=…` eintragen."
    ),
    "mail.secret_missing_without_file": (
        "Geheimnis {name} fehlt ({for_what}): In der Anpassung ist keine Geheimnisdatei "
        "eingetragen ({setting})."
    ),
    # Befehle: Kurztext in der Befehlsliste, Meldungen im Terminal
    "mail.cli.mail_check.help": (
        "Verbindung eines Kanals prüfen: Posteingang (nur lesend) und Postausgang (ohne zu senden)."
    ),
    "mail.cli.mail_read_pointer.help": (
        "Lesezeiger eines Kanals auf die neueste Nachricht anlegen (--new: einen vorhandenen neu); "
        "alles bis dahin Eingegangene bleibt unbeantwortet."
    ),
    "mail.cli.not_enabled": "Paket mail steht nicht in {setting} — der Kanal ist aus.",
    "mail.cli.not_readable": "Anpassung nicht lesbar: {reason}",
    "mail.cli.busy": (
        "Der Kanal mail arbeitet gerade (Dauerbetrieb) — in einer Minute noch einmal versuchen."
    ),
    "mail.cli.created": (
        "Lesezeiger des Kanals mail angelegt: marke={mark}. Alles bis dahin Eingegangene bleibt "
        "unbeantwortet."
    ),
    "mail.cli.exists": (
        "Lesezeiger des Kanals mail besteht schon (marke={mark}) — unverändert. Neu anlegen nur "
        "mit --new; Fragen seit dem letzten Lauf blieben dann unbeantwortet."
    ),
    "mail.cli.mailbox_not_reachable": "Kanal mail: {reason}",
    "mail.cli.incomplete": "Kanal mail ist nicht vollständig eingerichtet — {reason}",
    "mail.cli.setup_missing": "Kanal mail ist nicht vollständig eingerichtet — {gaps}",
    "mail.cli.incoming_ok": (
        "Posteingang {host}: Anmeldung in Ordnung, Ordner {folder} nur lesend geöffnet "
        "(Gültigkeit {valid}, höchste Nummer {uid})."
    ),
    "mail.cli.incoming_failed": "Posteingang: {reason}",
    "mail.cli.outgoing_ok": "Postausgang {host}: Anmeldung in Ordnung (nichts gesendet).",
    "mail.cli.outgoing_failed": "Postausgang {host}: {reason}",
    "mail.cli.without_fact": "keine Angabe",
    # Erklärungen der Einstellungen (Beipackzettel, `vbkb config-reference`)
    "config.mail.whitelist": (
        "Wer per Mail fragen darf: je Eintrag die Absenderadresse (kennung, Groß/klein egal) und "
        "ein Name. Pflicht; dazu muss der Geheimcode im Text der Mail stehen."
    ),
    "config.mail.whitelist.identifier": "Absenderadresse des Berechtigten.",
    "config.mail.whitelist.name": "Name des Berechtigten, für Menschen.",
    "config.mail.imap.host": "Posteingang (IMAP), nur direkt verschlüsselt; Pflicht.",
    "config.mail.imap.user": "Anmeldename am Posteingang; Pflicht. Das Passwort ist IMAP_PASS.",
    "config.mail.imap.port": "Port des Posteingangs, direkt verschlüsselt (üblich 993).",
    "config.mail.imap.folder": "Der eine Ordner, der gelesen wird (nur lesend).",
    "config.mail.imap.deadline_s": "Zeitlimit je Verbindung zum Posteingang in Sekunden.",
    "config.mail.smtp.host": (
        "Postausgang (SMTP) für die Antworten, nur direkt verschlüsselt; Pflicht."
    ),
    "config.mail.smtp.user": "Anmeldename am Postausgang; Pflicht. Das Passwort ist SMTP_PASS.",
    "config.mail.smtp.port": "Port des Postausgangs, direkt verschlüsselt (üblich 465).",
    "config.mail.smtp.sender": "Absender der Antworten; leer = der Anmeldename am Postausgang.",
    "config.mail.smtp.deadline_s": "Zeitlimit je Versand in Sekunden.",
    "config.mail.attachment_mb": (
        "Größte Datei in MB (1 MB = 1.000.000 Byte), die als Original an eine Antwort gehängt "
        "wird; größere werden nicht verschickt."
    ),
    "config.mail.forwarding_prefix": (
        "Vorsilben im Betreff, an denen eine weitergeleitete Mail erkannt wird (Groß/klein egal)."
        " Hängt die ursprüngliche Mail nicht als Datei an, sagt die Ablage-Antwort, dass nur die "
        "Anhänge abgelegt sind."
    ),
}
