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
        "Dateiarten (Endungen ohne Punkt), die von unterwegs abgelegt werden dürfen. Office mit "
        "Makros und Ausführbares werden nie angenommen, auch wenn sie hier stehen; ZIP wird nie "
        "entpackt."
    ),
    "config.mobile_upload.max_mb": "Größte Datei in MB, die von unterwegs abgelegt wird.",
    "config.mobile_upload.per_day": (
        "Höchstens so viele Ablagen je Kennung und Kalendertag (0: keine)."
    ),
    "config.mobile_upload.locked": (
        "Kennungen, deren Anhänge nie abgelegt werden (etwa nach einem verlorenen Handy); `vbkb "
        "storage-take-back` trägt sie ein."
    ),
}
