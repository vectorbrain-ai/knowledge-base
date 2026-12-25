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
        "Archive werden nur von {start}:00 bis {end}:00 Uhr und an Ruhetagen bearbeitet"
    ),
    "quota_budget.outside_window_own": (
        "Archive werden nur von {start}:00 bis {end}:00 Uhr und an den freien Tagen der Archivzeit "
        "bearbeitet"
    ),
    "quota_budget.legacy_day": (
        "Archive stehen ab {share} des Tagesbudgets: heute {spent} von {budget} verbraucht"
    ),
    "quota_budget.legacy_month": (
        "Archive stehen ab {share} des Monatsbudgets: diesen Monat {spent} von {budget} verbraucht"
    ),
    # Anzeige (`budget.display`)
    "quota_budget.display.title": "KI-Budget",
    "quota_budget.display.today": "Heute: {spent} von {budget}",
    "quota_budget.display.today_unlimited": "Heute: {spent}, unbegrenzt",
    "quota_budget.display.month": "Diesen Monat: {spent} von {budget}",
    "quota_budget.display.month_unlimited": "Diesen Monat: {spent}, unbegrenzt",
    "quota_budget.display.legacy_runs": "Archive werden bearbeitet",
    "quota_budget.display.legacy_waits": "Archive warten: {reason}",
    "quota_budget.display.legacy_waits_until": "Archive warten bis {time}: {reason}",
    # Prüfmeldung (`check`)
    "quota_budget.check.silent": (
        "Die letzte KI-Sitzung hat keine Kosten gemeldet — ohne sie kann das Budget nicht bremsen, "
        "deshalb stehen die Archive. Mitarbeiterfragen und laufende Vorgänge gehen weiter. Kostet "
        "Ihr Modell nichts, stellen Sie Tages- und Monatslimit auf -1. Sonst geht es mit den "
        "Archiven von selbst weiter, sobald eine Sitzung wieder Kosten meldet; ist sonst nichts "
        "mehr offen, fordern Sie dafür eine Akte an."
    ),
    # Einstellungen
    "config.quota_budget.day_usd": (
        "So viele US-Dollar dürfen die KI-Sitzungen je Tag kosten, danach startet bis zum "
        "nächsten Tag keine mehr; -1 = unbegrenzt, 0 = nichts ausgeben, die KI steht ganz. Der "
        "Tag beginnt mit der Archivzeit, ohne eigene Archivzeit mit dem Ruhefenster."
    ),
    "config.quota_budget.month_usd": (
        "So viele US-Dollar dürfen die KI-Sitzungen je Kalendermonat kosten, danach startet bis "
        "zum Ersten des nächsten Monats keine mehr; -1 = unbegrenzt, 0 = nichts ausgeben, die KI "
        "steht ganz."
    ),
    "config.quota_budget.legacy_share_day": (
        "Sind so viel Prozent des Tagesbudgets verbraucht, startet bis zum nächsten Tag keine "
        "Sitzung für Archive mehr; 0 = keine Sitzungen für Archive. Es zählen die Kosten aller "
        "KI-Sitzungen; ist das Tagesbudget unbegrenzt, wirkt das nicht."
    ),
    "config.quota_budget.legacy_month_limit": (
        "Sind so viel Prozent des Monatsbudgets verbraucht, startet bis zum nächsten Monat keine "
        "Sitzung für Archive mehr; 0 = keine Sitzungen für Archive. Es zählen die Kosten aller "
        "KI-Sitzungen; ist das Monatsbudget unbegrenzt, wirkt das nicht."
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
        "Die KI bearbeitet Archive von {start}:00 bis {end}:00 und an den freien Tagen der "
        "Archivzeit"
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
    # Seite der Admin-Oberfläche
    "admin.page.quota_budget.title": "Kostengrenze",
    "admin.page.quota_budget.intro": "Festes Budget in US-Dollar.",
    "admin.section.quota_budget.budget.title": "Budget",
    "admin.section.quota_budget.budget.text": (
        "So viel darf die KI kosten. Ist das Budget verbraucht, startet bis zum nächsten Tag oder "
        "Monat keine Sitzung mehr, auch nicht für Anforderungen."
    ),
    "admin.label.quota_budget.day_usd": "Je Tag",
    "admin.unit.quota_budget.day_usd": "US-Dollar",
    "admin.label.quota_budget.month_usd": "Je Monat",
    "admin.unit.quota_budget.month_usd": "US-Dollar",
    "admin.label.quota_budget.legacy_share_day": "Archive bis",
    "admin.unit.quota_budget.legacy_share_day": "% des Tagesbudgets",
    "admin.label.quota_budget.legacy_month_limit": "Archive stehen ab",
    "admin.unit.quota_budget.legacy_month_limit": "% des Monatsbudgets",
}
