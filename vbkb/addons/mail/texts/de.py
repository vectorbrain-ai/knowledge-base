"""Deutsche Anzeigetexte des Pakets `mail`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Prüfung (`vbkb check`) und Lücken der Einrichtung
    "mail.missing": "fehlt: {setting}",
    "mail.read_pointer_missing": (
        "Kanal mail: Lesezeiger fehlt — anlegen mit: vbkb mail-read-pointer (alles bis dahin "
        "Eingegangene bleibt unbeantwortet)"
    ),
    # Geheimnisse: wofür (in der Meldung über ein fehlendes Geheimnis)
    "mail.secret.imap_pass": "Passwort des Posteingangs der Fragen per Mail",
    "mail.secret.smtp_pass": "Passwort des Postausgangs der Fragen per Mail",
    "mail.secret.secret_code": "Geheimcode, der im Text jeder Frage per Mail stehen muss",
    "mail.secret_missing": (
        "Geheimnis {name} fehlt ({for_what}) — in der Verwaltung mit „Setzen“ eintragen oder als "
        "Zeile `{name}=…` in die Datei {file}."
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
        "Lesezeiger des Kanals mail besteht schon (marke={mark}) — unverändert. Wird er neu "
        "angelegt, bleiben Fragen seit dem letzten Lauf unbeantwortet."
    ),
    "mail.cli.exists_command": "Neu anlegen mit: vbkb mail-read-pointer --new",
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
        "Wer per Mail fragen darf, zusätzlich zum Geheimcode in der Mail: je Eintrag die "
        "Absenderadresse und ein Name, Groß- und Kleinschreibung der Adresse ist egal. Ohne "
        "Eintrag wird keine Mail abgerufen."
    ),
    "config.mail.whitelist.identifier": "Adresse, von der die Fragen kommen.",
    "config.mail.whitelist.name": "Name der Person, nur für die Übersicht.",
    "config.mail.imap.host": (
        "Server des Posteingangs (IMAP); Pflicht. Die Verbindung ist immer direkt verschlüsselt."
    ),
    "config.mail.imap.user": "Anmeldename am Posteingang; Pflicht.",
    "config.mail.imap.port": "Port des Posteingangs, direkt verschlüsselt; üblich ist 993.",
    "config.mail.imap.folder": (
        "Ordner im Postfach, aus dem die Fragen gelesen werden. Geändert wird darin nichts."
    ),
    "config.mail.imap.deadline_s": (
        "So viele Sekunden wartet der Scan-Rechner höchstens auf eine Antwort des Posteingangs."
    ),
    "config.mail.smtp.host": (
        "Server des Postausgangs (SMTP) für die Antworten; Pflicht. Die Verbindung ist immer "
        "direkt verschlüsselt."
    ),
    "config.mail.smtp.user": "Anmeldename am Postausgang; Pflicht.",
    "config.mail.smtp.port": "Port des Postausgangs, direkt verschlüsselt; üblich ist 465.",
    "config.mail.smtp.sender": (
        "Absenderadresse der Antworten; leer = der Anmeldename am Postausgang."
    ),
    "config.mail.smtp.deadline_s": (
        "So viele Sekunden wartet der Scan-Rechner höchstens auf eine Antwort des Postausgangs."
    ),
    "config.mail.attachment_mb": (
        "Größte Originaldatei in MB, die an eine Antwort gehängt wird. Größere werden nicht "
        "verschickt."
    ),
    "config.mail.forwarding_prefix": (
        "Beginnt der Betreff mit einer dieser Vorsilben, gilt die Mail als weitergeleitet; Groß- "
        "und Kleinschreibung ist egal. Hängt die ursprüngliche Mail nicht als Datei an, sagt die "
        "Antwort auf eine Ablage, dass nur die Anhänge abgelegt sind."
    ),
    # Seite der Admin-Oberfläche
    "admin.page.mail.title": "Mail",
    "admin.page.mail.intro": (
        "Mitarbeiter schreiben ihre Frage an ein eigenes Postfach und bekommen die Antwort als "
        "Mail zurück. Dafür braucht der Scan-Rechner einen Posteingang zum Abholen und einen "
        "Postausgang zum Antworten."
    ),
    "admin.section.mail.allowed.title": "Wer fragen darf",
    "admin.section.mail.allowed.text": (
        "Eine Absenderadresse lässt sich fälschen. Deshalb müssen zwei Dinge stimmen: Die "
        "Adresse steht auf der Liste, und der Geheimcode steht im Text der Mail."
    ),
    "admin.section.mail.incoming.title": "Posteingang",
    "admin.section.mail.incoming.text": (
        "Das Postfach, an das die Fragen geschickt werden. Der Scan-Rechner liest darin nur."
    ),
    "admin.section.mail.outgoing.title": "Postausgang",
    "admin.section.mail.outgoing.text": (
        "Der Server, über den die Antworten verschickt werden. Oft derselbe Anbieter wie beim "
        "Posteingang."
    ),
    "admin.section.mail.attachments.title": "Anhänge",
    "admin.section.mail.attachments.text": (
        "Bis zu welcher Größe eine Originaldatei an eine Antwort gehängt wird. Viele Postfächer "
        "nehmen sehr große Mails nicht an."
    ),
    "admin.section.mail.actions.title": "Prüfen und starten",
    "admin.section.mail.actions.text": (
        "Die Prüfung meldet sich mit den gespeicherten Werten an und zeigt, ob die Anmeldung an "
        "beiden Servern gelingt; verschickt wird dabei nichts. Zum Schluss legen Sie einmal den "
        "Lesezeiger an: Beantwortet wird nur, was danach eingeht."
    ),
    "admin.confirm.mail.read_pointer": (
        "Alles, was bis jetzt eingegangen ist, bleibt unbeantwortet. Lesezeiger anlegen?"
    ),
    "admin.secret.geheimcode": "Geheimcode im Text der Mail",
    "admin.secret.imap_pass": "Passwort des Posteingangs",
    "admin.secret.smtp_pass": "Passwort des Postausgangs",
    "admin.label.mail.whitelist": "Berechtigte",
    "admin.label.mail.whitelist.identifier": "Mailadresse",
    "admin.label.mail.whitelist.name": "Name",
    "admin.label.mail.imap.host": "Server",
    "admin.label.mail.imap.user": "Anmeldename",
    "admin.label.mail.imap.port": "Port",
    "admin.label.mail.imap.folder": "Ordner",
    "admin.label.mail.imap.deadline_s": "Zeitlimit",
    "admin.unit.mail.imap.deadline_s": "Sekunden",
    "admin.label.mail.smtp.host": "Server",
    "admin.label.mail.smtp.user": "Anmeldename",
    "admin.label.mail.smtp.port": "Port",
    "admin.label.mail.smtp.sender": "Absender",
    "admin.label.mail.smtp.deadline_s": "Zeitlimit",
    "admin.unit.mail.smtp.deadline_s": "Sekunden",
    "admin.label.mail.attachment_mb": "Größte Datei in einer Antwort",
    "admin.unit.mail.attachment_mb": "MB",
    "admin.label.mail.forwarding_prefix": "Vorsilben weitergeleiteter Mails",
}
