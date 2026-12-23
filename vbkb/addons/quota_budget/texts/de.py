"""Deutsche Anzeigetexte des Pakets `quota_budget`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Beträge, Wochentage, Zeit an einem anderen Tag
    "quota_budget.usd": "{amount:.2f} $",
    "quota_budget.no_limit": "unbegrenzt",
    "quota_budget.weekday.0": "Mo",
    "quota_budget.weekday.1": "Di",
    "quota_budget.weekday.2": "Mi",
    "quota_budget.weekday.3": "Do",
    "quota_budget.weekday.4": "Fr",
    "quota_budget.weekday.5": "Sa",
    "quota_budget.weekday.6": "So",
    "quota_budget.time_other_day": "{weekday} {moment:%d.%m. %H:%M}",
    # Gründe der Freigabe (`budget.decide`)
    "quota_budget.zero": "Tages- oder Monatsbudget steht auf 0, deshalb startet keine KI-Sitzung",
    "quota_budget.month_full": "Monatsbudget verbraucht: {spent} von {budget}",
    "quota_budget.day_full": "Tagesbudget verbraucht: {spent} von {budget}",
    "quota_budget.silent": "die letzte KI-Sitzung hat keine Kosten gemeldet",
    "quota_budget.outside_window": (
        "der Altbestand läuft nur von {start}:00 bis {end}:00 Uhr und an Ruhetagen"
    ),
    "quota_budget.outside_window_own": (
        "der Altbestand läuft nur von {start}:00 bis {end}:00 Uhr und an den freien Tagen des "
        "Altbestands"
    ),
    "quota_budget.legacy_day": (
        "der Altbestand stoppt bei {share} des Tagesbudgets: heute {spent} von {budget} verbraucht"
    ),
    "quota_budget.legacy_month": (
        "der Altbestand stoppt bei {share} des Monatsbudgets: diesen Monat {spent} von {budget} "
        "verbraucht"
    ),
    # Anzeige (`budget.display`)
    "quota_budget.display.title": "KI-Budget",
    "quota_budget.display.today": "Heute: {spent} von {budget}",
    "quota_budget.display.today_unlimited": "Heute: {spent}, unbegrenzt",
    "quota_budget.display.month": "Diesen Monat: {spent} von {budget}",
    "quota_budget.display.month_unlimited": "Diesen Monat: {spent}, unbegrenzt",
    "quota_budget.display.legacy_runs": "Der Altbestand läuft",
    "quota_budget.display.legacy_waits": "Der Altbestand wartet: {reason}",
    "quota_budget.display.legacy_waits_until": "Der Altbestand wartet bis {time}: {reason}",
    # Prüfmeldung (`check`)
    "quota_budget.check.silent": (
        "Die letzte KI-Sitzung hat keine Kosten gemeldet — ohne sie kann das Budget nicht bremsen, "
        "deshalb steht der Altbestand. Mitarbeiterfragen und laufende Vorgänge gehen weiter. "
        "Kostet Ihr Modell nichts, stellen Sie Tages- und Monatslimit auf -1. Sonst läuft der "
        "Altbestand von selbst weiter, sobald eine Sitzung wieder Kosten meldet; ist sonst nichts "
        "mehr offen, fordern Sie dafür eine Akte an."
    ),
    # Einstellungen
    "config.quota_budget.day_usd": (
        "Was die KI-Sitzungen je Tag kosten dürfen, in US-Dollar; der Tag läuft 24 Stunden ab "
        "Beginn der Zeit für den Altbestand (times.legacy_window_start, ohne eigene Zeit "
        "times.quiet_window_start). Ist es verbraucht, startet bis zum nächsten Tag keine "
        "KI-Sitzung. -1 = unbegrenzt, 0 = nichts ausgeben, die KI steht ganz."
    ),
    "config.quota_budget.month_usd": (
        "Was die KI-Sitzungen je Kalendermonat kosten dürfen, in US-Dollar. Ist es verbraucht, "
        "startet bis zum Ersten des nächsten Monats keine KI-Sitzung. -1 = unbegrenzt, 0 = nichts "
        "ausgeben, die KI steht ganz."
    ),
    "config.quota_budget.legacy_share_day": (
        "Anteil am Tagesbudget in Prozent, bis zu dem der Altbestand in seiner Zeit startet "
        "(times.legacy_window_*, ohne eigene Zeit times.quiet_window_*); Mitarbeiterfragen und "
        "laufende Vorgänge gehen weiter, bis das Budget verbraucht ist."
    ),
    "config.quota_budget.legacy_month_limit": (
        "Anteil am Monatsbudget in Prozent, ab dem der Altbestand steht; Mitarbeiterfragen und "
        "laufende Vorgänge gehen weiter, bis das Budget verbraucht ist."
    ),
    # Befehl `vbkb ai-quota` (`command`)
    "quota_budget.cli.ai_quota.help": (
        "das KI-Budget je Tag und Monat und das Zeitfenster der schweren Arbeit einstellen"
    ),
    "quota_budget.cli.ai_quota.show": "nur die Warnung und die gültigen Werte zeigen",
    "quota_budget.cli.ai_quota.config": (
        "die Anpassung an diesem Ort nehmen statt der im Konfigurationsordner neben dem Programm"
    ),
    "quota_budget.command.ask_day": (
        "Tagesbudget in US-Dollar (-1 = unbegrenzt, 0 = nichts ausgeben)"
    ),
    "quota_budget.command.ask_month": (
        "Monatsbudget in US-Dollar (-1 = unbegrenzt, 0 = nichts ausgeben)"
    ),
    "quota_budget.command.heavy_work": "Wann soll die schwere Arbeit laufen?",
    "quota_budget.command.ask_start": "Beginn, volle Stunde (0–23)",
    "quota_budget.command.ask_end": "Ende, volle Stunde (0–23)",
    "quota_budget.command.invalid": "Bitte eine Zahl von {smallest} bis {largest} eingeben.",
    "quota_budget.command.invalid_at_least": (
        "Bitte eine Zahl ab {smallest} eingeben (0 = nichts ausgeben) oder -1 = unbegrenzt."
    ),
    "quota_budget.command.valid": "Gültige Werte:",
    "quota_budget.command.window": "Schwere Arbeit läuft von {start}:00 bis {end}:00",
    "quota_budget.command.legacy_window": (
        "Der Altbestand läuft von {start}:00 bis {end}:00 und an seinen freien Tagen"
    ),
    "quota_budget.command.written": "Gespeichert: {values}",
    "quota_budget.command.unchanged": "Nichts geändert.",
    "quota_budget.command.later": (
        'Später ändern mit vbkb set; {example} --reason "…" heißt: kein Tageslimit. '
        "Wirkt ab der nächsten Runde."
    ),
    "quota_budget.command.nothing_written": "Nichts geschrieben: {reason}",
    "quota_budget.command.not_chosen": (
        "diese Konfiguration nutzt das Budget nicht oder sie lässt sich nicht laden — "
        "erst vbkb check"
    ),
}
