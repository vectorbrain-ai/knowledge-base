"""Deutsche Anzeigetexte des Pakets `mobile_upload`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Antworten an den Absender
    "mobile_upload.store": "Abgelegt: {path}",
    "mobile_upload.not_store": "Nicht abgelegt: {name} — {reason}",
    "mobile_upload.locked": "Diese Kennung ist für die Ablage gesperrt; nichts abgelegt.",
    # Gründe, warum eine Datei nicht abgelegt wird
    "mobile_upload.reason.macro": "Office-Dokument mit Makros, wird nie angenommen",
    "mobile_upload.reason.executable": "ausführbare Datei, wird nie angenommen",
    "mobile_upload.reason.extension": "Dateiart „{extension}“ ist nicht freigegeben",
    "mobile_upload.reason.none_extension": "Datei ohne Endung, Dateiart unbekannt",
    "mobile_upload.reason.none_office": "kein lesbares Office-Dokument",
    "mobile_upload.reason.too_large": "größer als {limit} MB",
    "mobile_upload.reason.upper_limit": "Obergrenze von {limit} Ablagen je Tag erreicht",
    "mobile_upload.reason.none_target": "die KI hat kein Ziel genannt",
    "mobile_upload.reason.too_long": "die KI hat in {seconds} s kein Ziel gefunden",
    "mobile_upload.reason.target": "Ziel „{target}“ gilt nicht: {reason}",
    "mobile_upload.reason.folder_missing": (
        "den Ordner „{rel_path}“ gibt es in keinem Laufwerk des Datenservers (gesucht in: "
        "{locations}); angelegt wird nie einer"
    ),
    "mobile_upload.reason.several_folders": (
        "den Ordner „{rel_path}“ gibt es mehrmals ({places}); bitte die Datei noch einmal schicken "
        "und in der Nachricht den Ort dazuschreiben"
    ),
    "mobile_upload.reason.present": (
        "am Ziel liegt schon eine Datei dieses Namens ({path}); überschrieben wird nie"
    ),
    "mobile_upload.reason.forbidden": "Ziel nicht zulässig ({reason})",
    "mobile_upload.reason.write_permission": "keine Schreibrechte im Datenserver ({reason})",
    "mobile_upload.none_volume": "(kein Laufwerk eingetragen)",
    # Befehle: Kurztext in der Befehlsliste
    "mobile_upload.cli.storage_take_back.help": (
        "Kennung für die Ablage von unterwegs sperren und ihre Ablagen seit einem Zeitpunkt in die "
        "Quarantäne nehmen (unveränderte heraus, bearbeitete nur auflisten)."
    ),
    # Befehle: Meldungen im Terminal
    "mobile_upload.cli.identifier_empty": "Keine Kennung genannt; nichts gesperrt.",
    "mobile_upload.cli.not_readable": "Anpassung nicht lesbar: {reason}",
    "mobile_upload.cli.not_enabled": (
        "Die Ablage von unterwegs ist nicht eingeschaltet ({setting})."
    ),
    "mobile_upload.cli.not_written": "Sperre nicht geschrieben, nichts zurückgenommen: {reason}",
    "mobile_upload.cli.locked_new": "Kennung {identifier} für die Ablage gesperrt ({setting}).",
    "mobile_upload.cli.already_locked": "Kennung {identifier} ist schon gesperrt ({setting}).",
    "mobile_upload.cli.remove": "QUARANTÄNE {path} → {new}",
    "mobile_upload.cli.change": (
        "GEÄNDERT {path}: seit der Ablage bearbeitet, bleibt liegen — bitte von Hand prüfen"
    ),
    "mobile_upload.cli.missing": "FEHLT {path}: nicht mehr im Datenserver",
    "mobile_upload.cli.summary": (
        "Rücknahme für {identifier} seit {since}: {out} in die Quarantäne ({folder}), "
        "{change} geändert, {missing} fehlen."
    ),
    # Erklärungen der Einstellungen (Beipackzettel, `vbkb config-reference`)
    "config.mobile_upload.file_type": (
        "Dateiarten, die von unterwegs abgelegt werden dürfen, als Endungen ohne Punkt. Bekannte "
        "Programmarten und Office-Dateien mit Makros werden auch dann abgewiesen, wenn sie hier "
        "stehen; ZIP-Dateien werden nicht entpackt, Programme darin fallen nicht auf."
    ),
    "config.mobile_upload.max_mb": "Größte Datei in MB, die von unterwegs abgelegt wird.",
    "config.mobile_upload.per_day": (
        "So viele Dateien darf eine Person höchstens je Kalendertag ablegen, für Mail und "
        "Telegram getrennt gezählt; 0 = keine."
    ),
    "config.mobile_upload.blocked_folders": (
        "An = von unterwegs kann auch in Ordner abgelegt werden, die für das Einlesen gesperrt "
        "oder ausgenommen sind. Aus = die Datei wird dort nicht abgelegt, und der Absender "
        "bekommt die Antwort, dass es den Ordner nicht gibt; den wahren Grund nennt nur das "
        "Protokoll."
    ),
    "config.mobile_upload.locked": (
        "Mailadressen und Telegram-Kennungen, von denen nichts mehr abgelegt wird. Wer Ablagen "
        "einer Person zurücknimmt, sperrt sie damit; sie steht dann auch hier."
    ),
    # Seite der Admin-Oberfläche
    "admin.page.mobile_upload.title": "Ablage von unterwegs",
    "admin.page.mobile_upload.intro": (
        "Mitarbeiter können Fotos und Dokumente per Mail oder Telegram schicken und in einen "
        "Vorgang legen lassen. Hier begrenzen Sie, was angenommen wird."
    ),
    "admin.section.mobile_upload.limits.title": "Grenzen",
    "admin.section.mobile_upload.limits.text": (
        "Begrenzt, was auf den Datenserver kommt: Größe, Anzahl und Art der Dateien, dazu "
        "die Ablage in gesperrte Ordner. Eine Virenprüfung ist das nicht."
    ),
    "admin.section.mobile_upload.locked.title": "Gesperrte Personen",
    "admin.section.mobile_upload.locked.text": (
        "Zum Beispiel nach einem verlorenen Handy: Von diesen Personen wird nichts mehr "
        "abgelegt. Was schon abgelegt ist, nimmt ein Eintrag von Hand nicht zurück. Ob sie noch "
        "Fragen stellen dürfen, regelt die Liste bei Mail und Telegram."
    ),
    "admin.label.mobile_upload.max_mb": "Größte Datei",
    "admin.unit.mobile_upload.max_mb": "MB",
    "admin.label.mobile_upload.per_day": "Dateien je Person und Tag",
    "admin.unit.mobile_upload.per_day": "Stück",
    "admin.label.mobile_upload.file_type": "Erlaubte Dateiarten",
    "admin.label.mobile_upload.blocked_folders": "Ablage in gesperrte Ordner",
    "admin.label.mobile_upload.locked": "Gesperrte Kennungen",
}
