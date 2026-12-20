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
        "daemon-reexec` und danach `systemctl --user restart vbkb-service vbkb-ai` ausführen "
        "(laufende Dienste sehen das Token sonst nicht) und den Tag mit "
        "`vbkb set {setting} JJJJ-MM-TT` eintragen"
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
    "ai_claude.check.settings_unreadable": (
        "Claude-Einstellungen {file}: nicht prüfbar ({error}) — ob eine Erlaubnisregel den "
        "Schreibschutz der Akten-Sitzung aufhebt, ist unbekannt."
    ),
    "ai_claude.check.rule_allows_write": (
        "Claude-Einstellungen {file}: die Erlaubnisregel „{rule}“ erlaubt Schreiben im "
        "Gedächtnis ({memory}) — der Schreibschutz der Akten-Sitzung ist aufgehoben; die Regel "
        "dort entfernen."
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
        "Modell der Erstbefüllung einer Akte (auch Nachfüllen und „Hallo“)."
    ),
    "config.ai_claude.initial_fill.effort": (
        "Denkstufe der Erstbefüllung einer Akte (auch Nachfüllen und „Hallo“) (low, medium, high)."
    ),
    "config.ai_claude.update.model": "Modell der Fortschreibung einer Akte.",
    "config.ai_claude.update.effort": (
        "Denkstufe der Fortschreibung einer Akte (low, medium, high)."
    ),
    "config.ai_claude.key_facts.model": "Modell der Grundangaben aus den Angaben der Dokumente.",
    "config.ai_claude.key_facts.effort": (
        "Denkstufe der Grundangaben aus den Angaben der Dokumente (low, medium, high)."
    ),
    "config.ai_claude.parties.model": "Modell der Beteiligten aus den Fundstellen.",
    "config.ai_claude.parties.effort": (
        "Denkstufe der Beteiligten aus den Fundstellen (low, medium, high)."
    ),
    "config.ai_claude.calibration.model": "Modell der Kalibrierung.",
    "config.ai_claude.calibration.effort": "Denkstufe der Kalibrierung (low, medium, high).",
    "config.ai_claude.documents.model": "Modell der Stichwörter und Angaben je Dokument.",
    "config.ai_claude.documents.effort": (
        "Denkstufe der Stichwörter und Angaben je Dokument (low, medium, high)."
    ),
    "config.ai_claude.check.model": "Modell der Prüfung eines fremden Textes (ohne Werkzeuge).",
    "config.ai_claude.check.effort": (
        "Denkstufe der Prüfung eines fremden Textes (ohne Werkzeuge) (low, medium, high)."
    ),
    "config.ai_claude.inquiry.model": "Modell der Auskunft aus dem Gedächtnis (nur lesend).",
    "config.ai_claude.inquiry.effort": (
        "Denkstufe der Auskunft aus dem Gedächtnis (nur lesend) (low, medium, high)."
    ),
    "config.ai_claude.token_create": (
        "Tag der Anmeldung der KI auf diesem Rechner (JJJJ-MM-TT); leer = keine Vorwarnung."
    ),
    "config.ai_claude.token_valid_days": "So viele Tage gilt die Anmeldung der KI.",
    "config.ai_claude.token_early_warning_days": (
        "So viele Tage vor dem Ablauf der Anmeldung wird gewarnt."
    ),
    "config.ai_claude.login_account": (
        "Mailadresse des KI-Kontos, die eine abgelaufene Anmeldung nennt; leer = keine."
    ),
    "config.ai_claude.program": (
        "Das Programm Claude Code: ein Name wird im Suchpfad gesucht, ein Pfad muss als Datei "
        "dastehen."
    ),
    "config.ai_claude.folder": (
        "Claude-Ordner des Benutzers, unter dem der Dauerbetrieb läuft: seine Einstellungen und "
        "seine Anmeldedatei."
    ),
    "config.ai_claude.computer_settings": (
        "Claude-Einstellungen für alle Benutzer dieses Rechners; leer = keine."
    ),
}
