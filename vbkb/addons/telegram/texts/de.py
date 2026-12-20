"""Deutsche Anzeigetexte des Pakets `telegram`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Prüfung (`vbkb check`) und Lücken der Einrichtung
    "telegram.missing": "missing: {setting}",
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
        "Geheimnis {name} fehlt in der Geheimnisdatei {file} ({for_what}) — dort als "
        "Zeile `{name}=…` eintragen."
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
        "Lesezeiger des Kanals telegram besteht schon (marke={mark}) — unverändert. Neu anlegen "
        "nur mit --new; Fragen seit dem letzten Lauf blieben dann unbeantwortet."
    ),
    "telegram.cli.not_reachable": "Kanal telegram: {reason}",
    "telegram.cli.incomplete": "Kanal telegram ist nicht vollständig eingerichtet — {reason}",
    "telegram.cli.setup_missing": "Kanal telegram ist nicht vollständig eingerichtet — {gaps}",
    "telegram.cli.bot_ok": "Telegram: Bot @{name} antwortet (nichts gelesen, nichts bestätigt).",
    "telegram.cli.key_reject": "Telegram: Schlüssel des Bots abgelehnt ({reason})",
    "telegram.cli.bot_failed": "Telegram: {reason}",
    "telegram.cli.unknown": "unknown: {identifier} ({name})",
    "telegram.cli.unknown_figure": (
        "{figure} unbekannte(r) Absender gemerkt — freischalten mit: vbkb release telegram "
        "<kennung> <name>"
    ),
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
        "Wer per Telegram fragen darf: je Eintrag die Telegram-Kennung (Ziffern, als Text in "
        "Anführungszeichen) und ein Name. Pflicht; neue Kollegen über vbkb telegram-look-up und "
        "vbkb release."
    ),
    "config.telegram.whitelist.identifier": (
        "Telegram-Kennung des Berechtigten (Ziffern, als Text)."
    ),
    "config.telegram.whitelist.name": "Name des Berechtigten, für Menschen.",
    "config.telegram.deadline_s": "Zeitlimit je Aufruf bei Telegram in Sekunden.",
    "config.telegram.language.max_duration_s": (
        "Längste Sprachnachricht in Sekunden, die ausgewertet wird; längere bekommen den Hinweis "
        "„zu lang“, ohne Download."
    ),
    "config.telegram.language.language": (
        "Sprache der Spracherkennung (fest, keine automatische Erkennung)."
    ),
    "config.telegram.language.model": "Modell der Spracherkennung.",
    "config.telegram.language.beam": "Suchbreite der Spracherkennung.",
    "config.telegram.language.pause_detect": (
        "Pausenerkennung der Spracherkennung (gegen erfundenen Text bei Stille)."
    ),
    "config.telegram.attachment_mb": (
        "Größte Datei in MB (1 MB = 1.000.000 Byte), die als Original an eine Antwort geht; "
        "größere werden nicht verschickt (Telegram nimmt von Bots höchstens 50 MB)."
    ),
}
