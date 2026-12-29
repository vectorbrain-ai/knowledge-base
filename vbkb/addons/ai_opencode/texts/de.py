"""Deutsche Anzeigetexte des Pakets `ai_opencode`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Beschriftung in der Auswahl von `vbkb ai-agent`
    "ai_opencode.agent_label": "opencode – beliebiges Modell: API-Schlüssel, lokal oder gratis",
    # Hinweis zu Gratis-Modellen (Einrichtungsfragen, Prüfung)
    "ai_opencode.free_hint": (
        "Modelle mit -free im Namen und Gratis-Anbieter schicken Ihre Daten an einen fremden "
        "Server — nutzen Sie sie nur für Probedaten."
    ),
    # Einrichtungsfragen (`vbkb ai-agent`)
    "ai_opencode.questions.ask": "Modell für alle Auftragsarten (anbieter/modell, Enter behält es)",
    "ai_opencode.questions.invalid": (
        "Bitte geben Sie das Modell als anbieter/modell ein, ohne Leerzeichen."
    ),
    "ai_opencode.questions.written": "Gespeichert: {values}",
    "ai_opencode.questions.unchanged": "Modell unverändert.",
    "ai_opencode.questions.nothing_written": "Nichts geschrieben: {reason}",
    "ai_opencode.questions.not_chosen": "diese Konfiguration nutzt den opencode-Anschluss nicht",
    "ai_opencode.questions.later": (
        'Später ändern mit: {example} <anbieter/modell> --reason "…" — ein Modell je Auftragsart '
        "mit ai_opencode.<auftragsart>.model; wirkt ab der nächsten Runde."
    ),
    # Prüfmeldungen des Anschlusses (`vbkb check`)
    "ai_opencode.check.program_missing": (
        "Programm {program} nicht gefunden — installieren Sie opencode oder tragen Sie den Pfad "
        'ein mit vbkb set {setting} <pfad> --reason "…"'
    ),
    "ai_opencode.check.no_model_all": (
        "Kein Modell eingetragen — kein KI-Lauf startet. Tragen Sie eines ein mit "
        'vbkb set {setting} <anbieter/modell> --reason "…"'
    ),
    "ai_opencode.check.no_model": (
        "Kein Modell eingetragen für: {task_types} — diese KI-Läufe starten nicht. Tragen Sie "
        'eines ein mit vbkb set {setting} <anbieter/modell> --reason "…" oder je Auftragsart '
        "mit ai_opencode.<auftragsart>.model"
    ),
    "ai_opencode.check.free_model": "Gratis-Modell eingetragen ({models}): {hint}",
    "ai_opencode.check.managed": (
        "Zentrale opencode-Konfiguration gefunden ({place}) — sie kann die Schreibgrenze der "
        "KI-Läufe aufheben"
    ),
    "ai_opencode.check.managed_rules": (
        "Zentrale opencode-Konfiguration {place} setzt Berechtigungen oder Agenten — sie kann die "
        "Schreibgrenze der KI-Läufe aufheben; entfernen Sie diese Einträge dort"
    ),
    "ai_opencode.check.environment": (
        "{variables} in der Umgebung gesetzt — die KI-Läufe leeren den Wert, anderswo kann er "
        "die opencode-Konfiguration aber überstimmen"
    ),
    "ai_opencode.check.user_file_unreadable": (
        "Die globale opencode-Konfiguration ist nicht lesbar — Anbieter-Einträge werden nicht "
        "übernommen: {reason}"
    ),
    "ai_opencode.check.agents_skills": (
        "Skills in {folder} werden auch in KI-Läufe geladen — legen Sie Skills anderswo ab, etwa "
        "im Konfigurationsordner von opencode"
    ),
    # Gründe einer gescheiterten Sitzung (`call`) — Störung „KI angehalten“, Meldungsfenster
    "ai_opencode.reason.no_model": (
        "Kein Modell eingetragen — tragen Sie eines ein mit "
        '`vbkb set {setting} <anbieter/modell> --reason "…"`'
    ),
    "ai_opencode.reason.program_missing": "Programm {program} nicht gefunden",
    "ai_opencode.reason.start_failed": "Start von {program} gescheitert: {reason}",
    "ai_opencode.reason.limit": "Limit: {notice}",
    "ai_opencode.reason.unreachable": "Anbieter nicht erreichbar: {notice}",
    "ai_opencode.reason.no_route": "Modell nicht verfügbar: {notice}",
    "ai_opencode.reason.login": "Anmeldung beim Anbieter abgelehnt: {notice}",
    "ai_opencode.reason.error": "Fehler der KI: {notice}",
    "ai_opencode.reason.deadline": "Frist von {deadline_s} s überschritten",
    "ai_opencode.reason.cut_off": "Antwort der KI nicht zu Ende geschrieben (opencode: {word})",
    "ai_opencode.reason.no_answer": "keine Antwort (Rückgabe {return_value})",
    "ai_opencode.reason.no_answer_notice": "keine Antwort (Rückgabe {return_value}): {notice}",
    # Erklärungen der Einstellungen (Beipackzettel, `vbkb config-reference`)
    "config.ai_opencode.model": (
        "Modell für alle Aufgaben, so wie opencode es nennt (anbieter/modell); leer = es starten "
        "nur Aufgaben, für die ein eigenes Modell eingetragen ist."
    ),
    "config.ai_opencode.initial_fill.model": (
        "Modell für das erste Schreiben einer Akte, auch für fehlende Teile und für die "
        "Testfrage, ob die KI wieder antwortet. Leer = das Modell für alle Aufgaben."
    ),
    "config.ai_opencode.update.model": (
        "Modell für das Fortschreiben einer bestehenden Akte. Leer = das Modell für alle Aufgaben."
    ),
    "config.ai_opencode.key_facts.model": (
        "Modell für die Grundangaben einer Akte aus den Angaben der Dokumente. Leer = das Modell "
        "für alle Aufgaben."
    ),
    "config.ai_opencode.parties.model": (
        "Modell für die Beteiligten eines Vorgangs aus den Fundstellen. Leer = das Modell für "
        "alle Aufgaben."
    ),
    "config.ai_opencode.findings.model": (
        "Modell für das Einordnen der offenen Widersprüche nach dem Filtertext der Firma. Leer = "
        "das Modell für alle Aufgaben."
    ),
    "config.ai_opencode.calibration.model": (
        "Modell für die Kalibrierung, also die Vorschläge für die Wortlisten. Leer = das Modell "
        "für alle Aufgaben."
    ),
    "config.ai_opencode.documents.model": (
        "Modell für die Stichwörter und Angaben je Dokument. Leer = das Modell für alle Aufgaben."
    ),
    "config.ai_opencode.check.model": (
        "Modell für das Prüfen eines fremden Textes; das nutzen nur Zusatzmodule. Leer = das "
        "Modell für alle Aufgaben."
    ),
    "config.ai_opencode.inquiry.model": (
        "Modell für Auskünfte aus den Akten, bei denen die KI nur liest; das nutzen nur "
        "Zusatzmodule. Leer = das Modell für alle Aufgaben."
    ),
    "config.ai_opencode.program": (
        "Das Programm opencode: ein Name wird im Suchpfad gesucht, ein Pfad muss als Datei "
        "dastehen."
    ),
    # Seite der Admin-Oberfläche
    "admin.page.ai_opencode.title": "opencode",
    "admin.page.ai_opencode.intro": "Für andere Anbieter und eigene Modelle.",
    "admin.section.ai_opencode.model.title": "Modell",
    "admin.section.ai_opencode.model.text": (
        "Ein Modell reicht für alles. Solange gar keines eingetragen ist, arbeitet die KI nicht."
    ),
    "admin.label.ai_opencode.model": "Modell für alle Aufgaben",
    "admin.label.ai_opencode.program": "Programm opencode",
    "admin.section.ai_opencode.tasks.title": "Modell je Aufgabe",
    "admin.section.ai_opencode.tasks.text": (
        "Nur wenn eine Aufgabe ein anderes Modell braucht, tragen Sie es in ihrer Zeile ein. "
        "Bleibt die Zeile leer, gilt das Modell für alle Aufgaben."
    ),
    "admin.row.ai_opencode.tasks.initial_fill": "Akte erstmals schreiben",
    "admin.row.ai_opencode.tasks.update": "Akte fortschreiben",
    "admin.row.ai_opencode.tasks.key_facts": "Grundangaben",
    "admin.row.ai_opencode.tasks.parties": "Beteiligte",
    "admin.row.ai_opencode.tasks.findings": "Widersprüche einordnen",
    "admin.row.ai_opencode.tasks.documents": "Stichwörter und Angaben je Dokument",
    "admin.row.ai_opencode.tasks.calibration": "Kalibrierung",
    "admin.row.ai_opencode.tasks.check": "Fremden Text prüfen",
    "admin.row.ai_opencode.tasks.inquiry": "Auskunft aus den Akten",
    "admin.column.ai_opencode.tasks.model": "Modell",
}
