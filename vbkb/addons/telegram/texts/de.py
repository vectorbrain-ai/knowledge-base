"""Deutsche Anzeigetexte des Pakets `telegram`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Prüfung (`vbkb check`) und Lücken der Einrichtung
    "telegram.missing": "fehlt: {setting}",
    "telegram.read_pointer_missing": (
        "Kanal telegram: Lesezeiger fehlt — anlegen mit: vbkb telegram-read-pointer (alles bis "
        "dahin Eingegangene bleibt unbeantwortet)"
    ),
    "telegram.speech_recognition_not_installed": (
        "Kanal telegram: Spracherkennung nicht installiert — Sprachnachrichten bleiben bis zur "
        "Frist liegen, dann „nicht beantwortbar“; einrichten mit: uv sync --extra telegram"
    ),
    # Geheimnisse: wofür (in der Meldung über ein fehlendes Geheimnis)
    "telegram.secret.key": "Schlüssel des Bots der Fragen per Telegram",
    "telegram.secret_missing": (
        "Geheimnis {name} fehlt ({for_what}) — in der Verwaltung mit „Setzen“ eintragen oder als "
        "Zeile `{name}=…` in die Datei {file}."
    ),
    "telegram.secret_missing_without_file": (
        "Geheimnis {name} fehlt ({for_what}): In der Anpassung ist keine Geheimnisdatei "
        "eingetragen ({setting})."
    ),
    # Befehle: Kurztext in der Befehlsliste
    "telegram.cli.telegram_check.help": (
        "Verbindung des Kanals telegram prüfen: fragt den Bot ab, liest nichts."
    ),
    "telegram.cli.telegram_read_pointer.help": (
        "Lesezeiger des Kanals telegram auf die neueste Nachricht anlegen (--new: einen "
        "vorhandenen neu); alles bis dahin Eingegangene bleibt unbeantwortet."
    ),
    "telegram.cli.telegram_look_up.help": (
        "Bei Telegram nachsehen, wer geschrieben hat und nicht auf der Liste steht; merkt sie, "
        "antwortet und bestätigt nichts."
    ),
    "telegram.cli.release.help": (
        "Eine Telegram-Kennung mit Namen auf die Liste setzen (telegram.whitelist) und aus der "
        "Merkliste nehmen; wirkt ab dem nächsten Lauf."
    ),
    # Befehle: Meldungen im Terminal
    "telegram.cli.not_enabled": "Paket telegram steht nicht in {setting} — der Kanal ist aus.",
    "telegram.cli.not_readable": "Anpassung nicht lesbar: {reason}",
    "telegram.cli.work_just": (
        "Der Kanal telegram arbeitet gerade (Dauerbetrieb) — in einer Minute noch einmal versuchen."
    ),
    "telegram.cli.created": (
        "Lesezeiger des Kanals telegram angelegt: marke={mark}. Alles bis dahin Eingegangene "
        "bleibt unbeantwortet."
    ),
    "telegram.cli.exists": (
        "Lesezeiger des Kanals telegram besteht schon (marke={mark}) — unverändert. Wird er neu "
        "angelegt, bleiben Fragen seit dem letzten Lauf unbeantwortet."
    ),
    "telegram.cli.exists_command": "Neu anlegen mit: vbkb telegram-read-pointer --new",
    "telegram.cli.not_reachable": "Kanal telegram: {reason}",
    "telegram.cli.incomplete": "Kanal telegram ist nicht vollständig eingerichtet — {reason}",
    "telegram.cli.setup_missing": "Kanal telegram ist nicht vollständig eingerichtet — {gaps}",
    "telegram.cli.bot_ok": "Telegram: Bot @{name} antwortet (nichts gelesen, nichts bestätigt).",
    "telegram.cli.key_reject": "Telegram: Schlüssel des Bots abgelehnt ({reason})",
    "telegram.cli.bot_failed": "Telegram: {reason}",
    "telegram.cli.unknown": "Unbekannt: {identifier} ({name})",
    "telegram.cli.unknown_figure": "{figure} unbekannte(r) Absender gemerkt.",
    "telegram.cli.unknown_command": ("Freischalten mit: vbkb release telegram <kennung> <name>"),
    "telegram.cli.without_name": "ohne Namen",
    "telegram.cli.identifier_invalid": "Keine Telegram-Kennung: {identifier!r} — nur Ziffern.",
    "telegram.cli.name_empty": "Der Name fehlt — er steht auf der Liste neben der Kennung.",
    "telegram.cli.already_release": (
        "{identifier} steht schon auf der Liste — kein zweiter Eintrag."
    ),
    "telegram.cli.release": "{identifier} ({name}) freigeschaltet. Wirkt ab dem nächsten Lauf.",
    "telegram.cli.not_written": "Liste nicht geschrieben: {reason}",
    # Erklärungen der Einstellungen (Beipackzettel, `vbkb config-reference`)
    "config.telegram.whitelist": (
        "Wer per Telegram fragen darf: je Eintrag die Kennung bei Telegram und ein Name. Ohne "
        "Eintrag wird keine Frage beantwortet."
    ),
    "config.telegram.whitelist.identifier": "Kennung der Person bei Telegram, nur Ziffern.",
    "config.telegram.whitelist.name": "Name der Person, nur für die Übersicht.",
    "config.telegram.deadline_s": (
        "So viele Sekunden wartet der Scan-Rechner bei jedem Aufruf höchstens auf Telegram."
    ),
    "config.telegram.language.max_duration_s": (
        "Längste Sprachnachricht in Sekunden, die in Text umgewandelt wird. Bei einer längeren "
        "bekommt der Mitarbeiter den Hinweis, dass sie zu lang war."
    ),
    "config.telegram.language.language": (
        "Sprache, in der gesprochen wird, als Kürzel, zum Beispiel de oder en. Automatisch "
        "erkannt wird sie nicht."
    ),
    "config.telegram.language.model": (
        "Modell, mit dem der Scan-Rechner Sprache in Text umwandelt. Beim ersten Gebrauch wird "
        "es aus dem Internet geladen, das dauert eine Weile."
    ),
    "config.telegram.language.beam": (
        "So viele mögliche Deutungen verfolgt die Spracherkennung nebeneinander; mehr ist "
        "gründlicher und dauert länger."
    ),
    "config.telegram.language.pause_detect": (
        "An = Pausen werden übersprungen, damit die Spracherkennung bei Stille keinen Text "
        "erfindet."
    ),
    "config.telegram.attachment_mb": (
        "Größte Originaldatei in MB, die mit einer Antwort verschickt wird; größere werden nicht "
        "verschickt. Telegram nimmt von einem Bot höchstens 50 MB an."
    ),
    # Seite der Admin-Oberfläche
    "admin.page.telegram.title": "Telegram",
    "admin.page.telegram.intro": (
        "Mitarbeiter fragen in der App Telegram, getippt oder als Sprachnachricht. Dafür legt "
        "die Firma bei Telegram einen eigenen Bot an. Der Scan-Rechner holt die Fragen dort ab "
        "und antwortet im selben Chat."
    ),
    "admin.section.telegram.allowed.title": "Wer fragen darf",
    "admin.section.telegram.allowed.text": (
        "Jeder kann dem Bot schreiben, Antworten bekommt nur, wer auf der Liste steht. Neue "
        "Kollegen schicken ihm einmal eine Textnachricht. Danach sehen Sie hier bei Telegram "
        "nach, dann erscheinen sie unter den unbekannten Absendern und Sie schalten sie frei."
    ),
    "admin.section.telegram.connection.title": "Verbindung",
    "admin.section.telegram.connection.text": (
        "Den Schlüssel bekommen Sie von Telegram, wenn Sie den Bot anlegen. Er ist wie ein "
        "Passwort zu behandeln."
    ),
    "admin.section.telegram.voice.title": "Sprachnachrichten",
    "admin.section.telegram.voice.text": (
        "Der Scan-Rechner wandelt Sprache selbst in Text um. Lange Nachrichten brauchen dafür "
        "entsprechend Zeit."
    ),
    "admin.section.telegram.actions.title": "Prüfen und starten",
    "admin.section.telegram.actions.text": (
        "Die Prüfung fragt den Bot mit dem gespeicherten Schlüssel ab und liest keine "
        "Nachrichten. Zum Schluss, wenn jemand auf der Liste steht, legen Sie einmal den "
        "Lesezeiger an: Beantwortet wird nur, was danach eingeht."
    ),
    "admin.confirm.telegram.read_pointer": (
        "Alles, was bis jetzt eingegangen ist, bleibt unbeantwortet. Lesezeiger anlegen?"
    ),
    "admin.secret.telegram_token": "Schlüssel des Bots",
    "admin.label.telegram.whitelist": "Berechtigte",
    "admin.label.telegram.whitelist.identifier": "Kennung",
    "admin.label.telegram.whitelist.name": "Name",
    "admin.label.telegram.deadline_s": "Zeitlimit je Aufruf",
    "admin.unit.telegram.deadline_s": "Sekunden",
    "admin.label.telegram.attachment_mb": "Größte Datei in einer Antwort",
    "admin.unit.telegram.attachment_mb": "MB",
    "admin.label.telegram.language.max_duration_s": "Längste Sprachnachricht",
    "admin.unit.telegram.language.max_duration_s": "Sekunden",
    "admin.label.telegram.language.language": "Sprache",
    "admin.label.telegram.language.model": "Modell der Spracherkennung",
    "admin.label.telegram.language.beam": "Suchbreite",
    "admin.label.telegram.language.pause_detect": "Pausen erkennen",
}
