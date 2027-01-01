"""Deutsche Anzeigetexte des Pakets `quota_brake`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Namen der Grenzen, Wochentage, Zeit an einem anderen Tag
    "quota_brake.limit": "Grenze {name}",
    "quota_brake.limit_name.week": "Woche",
    "quota_brake.weekday.0": "Mo",
    "quota_brake.weekday.1": "Di",
    "quota_brake.weekday.2": "Mi",
    "quota_brake.weekday.3": "Do",
    "quota_brake.weekday.4": "Fr",
    "quota_brake.weekday.5": "Sa",
    "quota_brake.weekday.6": "So",
    "quota_brake.time_other_day": "{weekday} {moment:%d.%m. %H:%M}",
    # Gründe der Freigabe (`brake.decide`)
    "quota_brake.rejects": "{title}: Anbieter lehnt ab",
    "quota_brake.full": "{title} voll: {state} belegt, Grenze {limit}",
    "quota_brake.outside_window": (
        "Archive werden nur von {start}:00 bis {end}:00 Uhr und an Ruhetagen bearbeitet"
    ),
    "quota_brake.outside_window_own": (
        "Archive werden nur von {start}:00 bis {end}:00 Uhr und an den freien Tagen der Archivzeit "
        "bearbeitet"
    ),
    "quota_brake.silent": "die letzte KI-Sitzung hat keinen Stand des Kontingents gemeldet",
    "quota_brake.unknown_running": (
        "noch kein Stand der Grenzen bekannt, laufende KI-Sitzungen: {running}"
    ),
    "quota_brake.week_limit": "{title}: {state} belegt, Grenze für Archive {limit}",
    "quota_brake.share_5h": "{title}: {state} belegt, Anteil für Archive {limit}",
    "quota_brake.share_day": "Archive heute: {used} der Woche verbraucht, Tagesanteil {limit}",
    # Anzeige (`brake.display`)
    "quota_brake.display.title": "Kontingent-Bremse",
    "quota_brake.display.limits": "Grenzen:",
    "quota_brake.display.no_limits": "Grenzen: noch keine Messung",
    "quota_brake.display.without_measure": "- {title}: noch keine Messung",
    "quota_brake.display.used": "{title}: {percent} belegt",
    "quota_brake.display.reset": "Reset {time}",
    "quota_brake.display.rejects": "Der Anbieter lehnt ab: keine KI-Sitzung bis {time}",
    "quota_brake.display.expired": "- {title}: zurückgesetzt seit {time}",
    "quota_brake.display.thresholds": (
        "Grenzen für Archive: {share_5h} im 5-Stunden-Fenster, {share_day} der Woche je Tag, Woche "
        "bis {week_limit}"
    ),
    "quota_brake.display.day_share": "Archive heute: {used} von {limit} der Woche verbraucht",
    "quota_brake.display.legacy_runs": "Archive werden bearbeitet",
    "quota_brake.display.legacy_stops": "Archive stehen: {reason}",
    "quota_brake.display.legacy_stops_until": "Archive stehen bis {time}: {reason}",
    # Prüfmeldung (`check`)
    "quota_brake.check.silent": (
        "Die letzte KI-Sitzung hat keinen Stand des Kontingents gemeldet — ohne ihn kann die "
        "Bremse nicht bremsen, deshalb stehen die Archive. Mitarbeiterfragen und laufende Vorgänge "
        "gehen weiter. Sobald eine Sitzung wieder einen Stand meldet, geht es mit den Archiven von "
        "selbst weiter; ist sonst nichts mehr offen, fordern Sie dafür eine Akte an."
    ),
    # Einstellungen
    "config.quota_brake.legacy_share_5h": (
        "Sind so viel Prozent des 5-Stunden-Fensters verbraucht, startet bis zu dessen Ende keine "
        "Sitzung für Archive mehr; es zählt alles, was über das Abo verbraucht wird. 0 = keine "
        "Sitzungen für Archive, sobald das Abo einen Stand gemeldet hat."
    ),
    "config.quota_brake.legacy_share_day": (
        "So viel Prozent des Wochenlimits dürfen die Archive je Tag verbrauchen; der Tag beginnt "
        "mit der Archivzeit, ohne eigene Archivzeit mit dem Ruhefenster. 0 = keine Sitzungen für "
        "Archive, sobald das Abo einen Stand gemeldet hat."
    ),
    "config.quota_brake.legacy_week_limit": (
        "Sind so viel Prozent des Wochenlimits verbraucht, startet keine Sitzung für Archive "
        "mehr, bis die neue Woche des Abos beginnt; es zählt alles, was über das Abo verbraucht "
        "wird. 0 = keine Sitzungen für Archive, sobald das Abo einen Stand gemeldet hat."
    ),
    # Befehl `vbkb ai-quota` (`command`)
    "quota_brake.cli.ai_quota.help": (
        "die drei Zahlen der Bremse und das Zeitfenster der schweren Arbeit einstellen"
    ),
    "quota_brake.cli.ai_quota.show": "nur die Warnung und die gültigen Werte zeigen",
    "quota_brake.cli.ai_quota.config": (
        "die Anpassung an diesem Ort nehmen statt der im Konfigurationsordner neben dem Programm"
    ),
    "quota_brake.command.ask_share_5h": "Anteil der Archive am 5-Stunden-Fenster, in Prozent",
    "quota_brake.command.ask_share_day": "Tagesanteil der Archive an der Woche, in Prozent",
    "quota_brake.command.ask_week_limit": "Wochengrenze für Archive, in Prozent",
    "quota_brake.command.numbers": (
        "Drei Zahlen bremsen die Archive: ihr Anteil am 5-Stunden-Fenster, ihr Tagesanteil an der "
        "Woche und die Wochengrenze, ab der sie stehen bleiben. Für Mitarbeiterfragen und "
        "laufende Vorgänge gelten diese Zahlen nicht."
    ),
    "quota_brake.command.heavy_work": "Wann soll die schwere Arbeit laufen?",
    "quota_brake.command.ask_start": "Beginn, volle Stunde (0–23)",
    "quota_brake.command.ask_end": "Ende, volle Stunde (0–23)",
    "quota_brake.command.invalid": "Bitte eine Zahl von {smallest} bis {largest} eingeben.",
    "quota_brake.command.valid": "Gültige Werte:",
    "quota_brake.command.window": "Schwere Arbeit läuft von {start}:00 bis {end}:00",
    "quota_brake.command.legacy_window": (
        "Die KI bearbeitet Archive von {start}:00 bis {end}:00 und an den freien Tagen der "
        "Archivzeit"
    ),
    "quota_brake.command.written": "Gespeichert: {values}",
    "quota_brake.command.unchanged": "Nichts geändert.",
    "quota_brake.command.later": (
        'Später ändern mit: {example} --reason "…" — wirkt ab der nächsten Runde.'
    ),
    "quota_brake.command.nothing_written": "Nichts geschrieben: {reason}",
    "quota_brake.command.not_chosen": (
        "diese Konfiguration nutzt die Bremse nicht oder sie lässt sich nicht laden — "
        "erst vbkb check"
    ),
    # Seite der Admin-Oberfläche
    "admin.page.quota_brake.title": "Bremse",
    "admin.page.quota_brake.intro": "Feste Grenzen für ein Claude-Abo.",
    "admin.section.quota_brake.limits.title": "Grenzen für Archive",
    "admin.section.quota_brake.limits.text": (
        "Feste Obergrenzen, damit die Archive nur einen Teil Ihres Abos verbrauchen. "
        "Anforderungen und laufende Vorgänge bremst das nicht."
    ),
    "admin.label.quota_brake.legacy_share_5h": "Im 5-Stunden-Fenster bis",
    "admin.unit.quota_brake.legacy_share_5h": "%",
    "admin.label.quota_brake.legacy_share_day": "Je Tag höchstens",
    "admin.unit.quota_brake.legacy_share_day": "% der Woche",
    "admin.label.quota_brake.legacy_week_limit": "Archive stehen ab",
    "admin.unit.quota_brake.legacy_week_limit": "% der Woche",
}
