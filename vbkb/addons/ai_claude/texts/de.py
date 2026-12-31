"""Deutsche Anzeigetexte des Pakets `ai_claude`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Label in the choice of `vbkb ai-agent`
    "ai_claude.agent_label": "Claude Code – mit Claude-Abo",
    # Prüfmeldungen des Anschlusses (`vbkb check`)
    "ai_claude.check.new_login": (
        "als Benutzer des Dauerbetriebs `claude setup-token` ausführen{account}, das Token mit "
        '`setx CLAUDE_CODE_OAUTH_TOKEN "<Token>"` übernehmen und den Tag mit '
        "`vbkb set {setting} JJJJ-MM-TT` eintragen"
    ),
    "ai_claude.check.new_login_linux": (
        "als Benutzer des Dauerbetriebs `claude setup-token` ausführen{account}, das Token als "
        "Zeile `CLAUDE_CODE_OAUTH_TOKEN=<Token>` in eine Datei unter `~/.config/environment.d/` "
        "schreiben (etwa `vbkb.conf`, nur für den Benutzer lesbar), `systemctl --user "
        "daemon-reexec` und danach `systemctl --user restart 'vbkb-service*.service' "
        "'vbkb-ai*.service'` ausführen (laufende Dienste sehen das Token sonst nicht) und den Tag "
        "mit `vbkb set {setting} JJJJ-MM-TT` eintragen"
    ),
    "ai_claude.check.new_login_account": " (Konto {account})",
    "ai_claude.check.program_missing": (
        "Programm der KI nicht gefunden ({setting}: {program}) — so startet keine KI-Sitzung; "
        "Claude Code einrichten oder den Pfad mit `vbkb set {setting} <Pfad>` eintragen."
    ),
    "ai_claude.check.login_missing": (
        "Anmeldung der KI fehlt auf diesem Rechner (weder CLAUDE_CODE_OAUTH_TOKEN noch {file}) "
        "— {new_login}."
    ),
    "ai_claude.check.day_invalid": (
        "{setting}: „{text}“ ist kein Tag (JJJJ-MM-TT) — so gibt es keine Vorwarnung vor dem "
        "Ablauf der Anmeldung."
    ),
    "ai_claude.check.login_expired": (
        "Anmeldung der KI ist abgelaufen ({until}) — neu anmelden: {new_login}."
    ),
    "ai_claude.check.login_expires": (
        "Anmeldung der KI läuft am {until} ab (noch {days} Tage) — vorher neu anmelden: "
        "{new_login}."
    ),
    # Gründe einer gescheiterten Sitzung (`call`) — Störung „KI angehalten“, Meldungsfenster
    "ai_claude.reason.program_missing": "Programm {program} nicht gefunden",
    "ai_claude.reason.start_failed": "Start von {program} gescheitert: {reason}",
    "ai_claude.reason.login_expired": "Anmeldung der KI abgelaufen{account}: {notice}",
    "ai_claude.reason.login_account": " (Konto {account})",
    "ai_claude.reason.limit": "Limit: {notice}",
    "ai_claude.reason.overload": "Überlast: {notice}",
    "ai_claude.reason.without_text": "Fehler ohne Text",
    "ai_claude.reason.no_answer": "keine Antwort (Rückgabe {return_value})",
    "ai_claude.reason.no_answer_notice": "keine Antwort (Rückgabe {return_value}): {notice}",
    # Erklärungen der Einstellungen (Beipackzettel, `vbkb config-reference`)
    "config.ai_claude.initial_fill.model": (
        "Modell für das erste Schreiben einer Akte, auch für fehlende Teile und für die "
        "Testfrage, ob die KI wieder antwortet."
    ),
    "config.ai_claude.initial_fill.effort": (
        "Denkstufe (etwa low, medium oder high) für das erste Schreiben einer Akte, auch für "
        "fehlende Teile und für die Testfrage, ob die KI wieder antwortet."
    ),
    "config.ai_claude.update.model": "Modell für das Fortschreiben einer bestehenden Akte.",
    "config.ai_claude.update.effort": (
        "Denkstufe (etwa low, medium oder high) für das Fortschreiben einer bestehenden Akte."
    ),
    "config.ai_claude.key_facts.model": (
        "Modell für die Grundangaben einer Akte aus den Angaben der Dokumente."
    ),
    "config.ai_claude.key_facts.effort": (
        "Denkstufe (etwa low, medium oder high) für die Grundangaben einer Akte aus den Angaben "
        "der Dokumente."
    ),
    "config.ai_claude.parties.model": (
        "Modell für die Beteiligten eines Vorgangs aus den Fundstellen."
    ),
    "config.ai_claude.parties.effort": (
        "Denkstufe (etwa low, medium oder high) für die Beteiligten eines Vorgangs aus den "
        "Fundstellen."
    ),
    "config.ai_claude.findings.model": (
        "Modell für das Einordnen der offenen Widersprüche nach dem Filtertext der Firma."
    ),
    "config.ai_claude.findings.effort": (
        "Denkstufe (etwa low, medium oder high) für das Einordnen der offenen Widersprüche nach "
        "dem Filtertext der Firma."
    ),
    "config.ai_claude.calibration.model": (
        "Modell für die Kalibrierung, also die Vorschläge für die Wortlisten."
    ),
    "config.ai_claude.calibration.effort": (
        "Denkstufe (etwa low, medium oder high) für die Kalibrierung, also die Vorschläge für die "
        "Wortlisten."
    ),
    "config.ai_claude.documents.model": "Modell für die Stichwörter und Angaben je Dokument.",
    "config.ai_claude.documents.effort": (
        "Denkstufe (etwa low, medium oder high) für die Stichwörter und Angaben je Dokument."
    ),
    "config.ai_claude.check.model": (
        "Modell für das Prüfen eines fremden Textes; das nutzen nur Zusatzmodule."
    ),
    "config.ai_claude.check.effort": (
        "Denkstufe (etwa low, medium oder high) für das Prüfen eines fremden Textes; das nutzen "
        "nur Zusatzmodule."
    ),
    "config.ai_claude.inquiry.model": (
        "Modell für Auskünfte aus den Akten, bei denen die KI nur liest; das nutzen nur "
        "Zusatzmodule."
    ),
    "config.ai_claude.inquiry.effort": (
        "Denkstufe (etwa low, medium oder high) für Auskünfte aus den Akten, bei denen die KI nur "
        "liest; das nutzen nur Zusatzmodule."
    ),
    "config.ai_claude.token_create": (
        "Tag der Anmeldung der KI auf diesem Rechner (JJJJ-MM-TT); leer = keine Vorwarnung."
    ),
    "config.ai_claude.token_valid_days": "So viele Tage gilt die Anmeldung der KI.",
    "config.ai_claude.token_early_warning_days": (
        "So viele Tage vor dem Ablauf der Anmeldung wird gewarnt; 0 = keine Warnung vorher."
    ),
    "config.ai_claude.login_account": (
        "Mailadresse des KI-Kontos; sie steht in den Meldungen zur Anmeldung, damit klar ist, "
        "welches Konto gemeint ist. Leer = die Meldungen nennen kein Konto."
    ),
    "config.ai_claude.program": (
        "Das Programm Claude Code: ein Name wird im Suchpfad gesucht, ein Pfad muss als Datei "
        "dastehen."
    ),
    "config.ai_claude.folder": (
        "In diesem Ordner sucht der Scan-Rechner die Anmeldedatei von Claude Code. Er gehört dem "
        "Benutzer, unter dem der Scan-Rechner arbeitet."
    ),
    # Seite der Admin-Oberfläche
    "admin.page.ai_claude.title": "Claude Code",
    "admin.page.ai_claude.intro": "Arbeitet mit einem Claude-Abo.",
    "admin.section.ai_claude.models.title": "Modell und Denkstufe je Aufgabe",
    "admin.section.ai_claude.models.text": (
        "Nicht jede Aufgabe braucht das stärkste Modell. Stärkere Modelle und höhere Denkstufen "
        "arbeiten gründlicher, verbrauchen aber mehr vom Kontingent. Die Vorgaben sind unsere "
        "Empfehlung. Beim ersten Schreiben einer Akte, bei den Grundangaben, den Beteiligten und "
        "den Stichwörtern je Dokument ist es die sparsamste Einstellung, die in unseren "
        "Testfällen ein richtiges Ergebnis brachte."
    ),
    "admin.row.ai_claude.models.initial_fill": "Akte erstmals schreiben",
    "admin.row.ai_claude.models.update": "Akte fortschreiben",
    "admin.row.ai_claude.models.key_facts": "Grundangaben",
    "admin.row.ai_claude.models.parties": "Beteiligte",
    "admin.row.ai_claude.models.findings": "Widersprüche einordnen",
    "admin.row.ai_claude.models.documents": "Stichwörter und Angaben je Dokument",
    "admin.row.ai_claude.models.calibration": "Kalibrierung",
    "admin.row.ai_claude.models.check": "Fremden Text prüfen",
    "admin.row.ai_claude.models.inquiry": "Auskunft aus den Akten",
    "admin.column.ai_claude.models.model": "Modell",
    "admin.column.ai_claude.models.effort": "Denkstufe",
    "admin.section.ai_claude.login.title": "Anmeldung",
    "admin.section.ai_claude.login.text": (
        "Die KI ist mit einem Konto angemeldet, und diese Anmeldung läuft irgendwann ab. Mit dem "
        "Datum kann der Scan-Rechner rechtzeitig vorher warnen, bevor die KI stehen bleibt."
    ),
    "admin.label.ai_claude.login_account": "Konto",
    "admin.label.ai_claude.token_create": "Angemeldet am",
    "admin.label.ai_claude.token_valid_days": "Anmeldung gilt",
    "admin.unit.ai_claude.token_valid_days": "Tage",
    "admin.label.ai_claude.token_early_warning_days": "Vorher warnen",
    "admin.unit.ai_claude.token_early_warning_days": "Tage",
    "admin.label.ai_claude.program": "Programm Claude Code",
    "admin.label.ai_claude.folder": "Claude-Ordner des Benutzers",
}
