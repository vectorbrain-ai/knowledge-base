"""Deutsche Anzeigetexte des Pakets `quota_brake`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Namen der Grenzen, Wochentage, Zeit an einem anderen Tag
    "quota_brake.limit": "Grenze {name}",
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
        "Erstbefüllung und Altbestand laufen nur von {start}:00 bis {end}:00 Uhr und an Ruhetagen"
    ),
    "quota_brake.unknown_running": (
        "noch kein Stand der Grenzen bekannt, laufende KI-Sitzungen: {running}"
    ),
    "quota_brake.week_limit": (
        "{title}: {state} belegt, Grenze für Erstbefüllung und Altbestand {limit}"
    ),
    "quota_brake.share_5h": (
        "{title}: {state} belegt, Anteil für Erstbefüllung und Altbestand {limit}"
    ),
    "quota_brake.share_day": (
        "Erstbefüllung und Altbestand heute: {used} der Woche verbraucht, Tagesanteil {limit}"
    ),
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
        "Grenzen für Erstbefüllung und Altbestand: {share_5h} im 5-Stunden-Fenster, {share_day} "
        "der Woche je Tag, Woche bis {week_limit}"
    ),
    "quota_brake.display.day_share": (
        "Erstbefüllung und Altbestand heute: {used} von {limit} der Woche verbraucht"
    ),
    "quota_brake.display.legacy_runs": "Erstbefüllung und Altbestand laufen",
    "quota_brake.display.legacy_stops": "Erstbefüllung und Altbestand stehen: {reason}",
    "quota_brake.display.legacy_stops_until": (
        "Erstbefüllung und Altbestand stehen bis {time}: {reason}"
    ),
    # Einstellungen
    "config.quota_brake.legacy_share_5h": (
        "Höchster Stand des 5-Stunden-Fensters in Prozent, bis zu dem Erstbefüllung und Altbestand "
        "im Zeitfenster times.quiet_window_* starten; Mitarbeiterfragen und Aktualisierungen "
        "laufen immer."
    ),
    "config.quota_brake.legacy_share_day": (
        "Anteil am Wochenfenster in Prozent, den Erstbefüllung und Altbestand je 24 Stunden ab "
        "Beginn des Zeitfensters verbrauchen dürfen; Mitarbeiterfragen und Aktualisierungen laufen "
        "immer."
    ),
    "config.quota_brake.legacy_week_limit": (
        "Stand des Wochenfensters in Prozent, ab dem Erstbefüllung und Altbestand ganz stehen; "
        "Mitarbeiterfragen und Aktualisierungen laufen immer."
    ),
    # Befehl `vbkb ai-quota` (`command`)
    "quota_brake.cli.ai_quota.help": (
        "die drei Zahlen der Bremse und das Zeitfenster der schweren Arbeit einstellen"
    ),
    "quota_brake.cli.ai_quota.show": "nur die Warnung und die gültigen Werte zeigen",
    "quota_brake.cli.ai_quota.config": (
        "die Anpassung an diesem Ort nehmen statt der im Konfigurationsordner neben dem Programm"
    ),
    "quota_brake.command.ask_share_5h": (
        "Anteil von Erstbefüllung und Altbestand am 5-Stunden-Fenster, in Prozent"
    ),
    "quota_brake.command.ask_share_day": (
        "Tagesanteil von Erstbefüllung und Altbestand an der Woche, in Prozent"
    ),
    "quota_brake.command.ask_week_limit": (
        "Wochengrenze für Erstbefüllung und Altbestand, in Prozent"
    ),
    "quota_brake.command.numbers": (
        "Drei Zahlen bremsen Erstbefüllung und Altbestand: ihr Anteil am 5-Stunden-Fenster, ihr "
        "Tagesanteil an der Woche und die Wochengrenze, ab der sie stehen bleiben. "
        "Mitarbeiterfragen und Aktualisierungen laufen immer."
    ),
    "quota_brake.command.heavy_work": "Wann soll die schwere Arbeit laufen?",
    "quota_brake.command.ask_start": "Beginn, volle Stunde (0–23)",
    "quota_brake.command.ask_end": "Ende, volle Stunde (0–23)",
    "quota_brake.command.invalid": "Bitte eine Zahl von {smallest} bis {largest} eingeben.",
    "quota_brake.command.valid": "Gültige Werte:",
    "quota_brake.command.window": "Schwere Arbeit läuft von {start}:00 bis {end}:00",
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
}
