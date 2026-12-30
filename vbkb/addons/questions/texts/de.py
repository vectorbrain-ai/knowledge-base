"""Deutsche Anzeigetexte des Pakets `questions`: `TEXTS` und `DEFAULTS`, kein Code."""

# Default of the citation pattern, one expression per line, German and English
# together (mixed mail is recognized): "Am … schrieb …:" and "On … wrote:" (on a single line
# only), "-- Ursprüngliche …", "-----Original Message-----", ">".
DEFAULTS: dict[str, object] = {
    "questions.citation_pattern": [
        "^\\s*Am\\s.*\\sschrieb\\s.*:\\s*$",
        "^\\s*-{2,}\\s*Ursprüngliche",
        "^\\s*On\\s.*\\swrote\\s*:\\s*$",
        "^\\s*-{2,}\\s*Original Message",
        "^\\s*>",
    ],
}

TEXTS: dict[str, str] = {
    # Lücke der Einrichtung
    "questions.missing": "fehlt: {setting}",
    # Datum für Menschen
    "questions.date": "{time:%d.%m.%Y}",
    # Verschicken von Originalen: Antworten an den Absender
    "questions.hit": "Anbei: {name} vom {date} — {origin}",
    "questions.origin_case": "{type} {case}, Ordner {folder}",
    "questions.origin_folder": "Ordner {folder}",
    "questions.several": (
        "Mehrere Dateien passen, darum ist keine angehängt. Antworten Sie nur mit der Nummer, "
        "dann kommt diese Datei (gilt {minutes} Minuten):"
    ),
    "questions.several_line": "{number}. {name} — {date} — {folder}",
    "questions.none": "Keine passende Datei gefunden, nichts angehängt. Gesucht in: {locations}",
    "questions.none_line": "- {rel_path}: {reason}",
    "questions.partly": "Nicht verschickt werden kann:",
    "questions.none_volume": "(kein Laufwerk eingetragen)",
    "questions.upper_limit": (
        "Heute sind schon {count} Dateien an Sie gegangen; mehr als {limit} je Tag werden nicht "
        "verschickt. Nichts angehängt."
    ),
    # Warum ein Pfad der KI nicht gilt
    "questions.reason.empty": "leerer Pfad",
    "questions.reason.absolute": "absoluter Pfad — nur Pfade ab der Wurzel des Datenservers",
    "questions.reason.up": "„..“ im Pfad",
    "questions.reason.outside": "außerhalb des Datenservers",
    "questions.reason.missing": "nicht vorhanden",
    "questions.decimal_mark": ",",
    "questions.reason.too_large": "zu groß ({mb} MB, Grenze {limit} MB für diesen Kanal)",
    "questions.sending_off": "Dateien werden auf diesem Weg nicht verschickt.",
    # Feste Antworttexte, wenn ihre Einstellung (gleicher Schlüssel) leer ist.
    # `{minutes}` und `{text}` füllt, wer den Text benutzt.
    "questions.texts.timeout": (
        "Ihre Frage konnte nicht beantwortet werden — sie hat länger als {minutes} Minuten "
        "gebraucht. Stellen Sie sie bitte enger, zum Beispiel auf einen einzelnen Vorgang "
        "begrenzt."
    ),
    "questions.texts.not_answerable": "Ihre Frage konnte nicht beantwortet werden.",
    "questions.texts.drive_unavailable": (
        "Das Laufwerk ist gerade nicht verfügbar, bitte fragen Sie später noch einmal."
    ),
    "questions.texts.drive_not_filed": (
        "Nichts abgelegt: Ein Laufwerk des Datenservers ist gerade nicht erreichbar. Bitte "
        "schicken Sie Ihre Nachricht mit den Dateien später noch einmal."
    ),
    "questions.texts.ai_not_filed": (
        "Nichts abgelegt: Die KI konnte Ihre Nachricht nicht bearbeiten. Bitte schicken Sie sie "
        "mit den Dateien später noch einmal."
    ),
    "questions.texts.too_long": (
        "Ihre Sprachnachricht war zu lang und wurde nicht ausgewertet. Bitte fassen Sie sich "
        "kürzer — eine Frage je Nachricht."
    ),
    "questions.texts.nothing_understood": (
        "Aus Ihrer Sprachnachricht war nichts zu verstehen. Bitte sprechen Sie sie noch einmal, "
        "möglichst ohne Nebengeräusche."
    ),
    "questions.texts.not_retrievable": (
        "Ihre Nachricht ließ sich nicht abrufen und wurde nicht ausgewertet. Bitte schicken Sie "
        "sie noch einmal."
    ),
    "questions.texts.understood": "Verstanden: „{text}“",
    "questions.texts.forwarding_not_store": (
        "Die weitergeleitete Mail selbst ist nicht abgelegt. Soll sie in die "
        "Akte, leiten Sie sie noch einmal mit „Als Anlage weiterleiten“ weiter."
    ),
    # Prüfung (`vbkb check`)
    "questions.pattern_invalid": (
        "{setting}[{place}] ist kein gültiger regulärer Ausdruck: „{expression}“ ({reason}) — "
        "korrigieren"
    ),
    "questions.job_with_form": (
        "{setting} nennt noch ein Antwortformat (JSON oder „files“). Das Programm hängt das "
        "Antwortformat selbst an — bitte aus dem Text entfernen"
    ),
    # Erklärungen der Einstellungen (Beipackzettel, `vbkb config-reference`)
    "config.questions.job": (
        "Auftrag an die KI für jede Frage; für {{question}}, {{company}}, {{memory}} und "
        "{{language}} setzt das Programm die Frage, den Firmennamen, den Ordner des "
        "Gedächtnisses und die Sprache der Antwort ein. Das Antwortformat gehört nicht hinein, "
        "das Programm hängt es selbst an."
    ),
    "config.questions.answer_time_s": (
        "So viele Sekunden darf die KI an einer Antwort rechnen, danach bekommt der Mitarbeiter "
        "den Hinweis, dass es zu lange gedauert hat. Bei einer Ablage von unterwegs gilt die "
        "Zeit für die Suche nach dem passenden Ordner."
    ),
    "config.questions.deadline_ai_min": (
        "So viele Minuten ab dem ersten Fehlschlag wird eine Nachricht erneut versucht, solange "
        "die KI nicht erreichbar ist. Danach bekommt der Mitarbeiter Bescheid, dass seine Frage "
        "nicht beantwortet werden konnte oder seine Dateien nicht abgelegt wurden."
    ),
    "config.questions.deadline_drive_min": (
        "Gilt, wenn eine Antwort Originaldateien mitschicken soll oder geschickte Dateien "
        "abzulegen sind und der Datenserver nicht erreichbar ist: So viele Minuten ab dem ersten "
        "Fehlschlag wird es erneut versucht. Danach bekommt der Mitarbeiter Bescheid, dass das "
        "Laufwerk nicht verfügbar ist oder nichts abgelegt wurde."
    ),
    "config.questions.deadline_blockade_min": (
        "So viele Minuten ab dem ersten Fehlschlag wird eine Nachricht erneut versucht, wenn der "
        "Versand hängt, sie sich nicht abrufen lässt oder ein anderer Fehler auftritt. Danach "
        "wird sie übergangen; Bescheid bekommt der Mitarbeiter nur, wenn sie sich nicht abrufen "
        "oder eine Sprachnachricht nicht in Text umwandeln ließ."
    ),
    "config.questions.texts.timeout": (
        "Antwort, wenn die KI länger rechnet als erlaubt; {{minutes}} = erlaubte Rechenzeit in "
        "Minuten. Leer = der Text der eingestellten Sprache."
    ),
    "config.questions.texts.not_answerable": (
        "Antwort, wenn eine Frage nicht beantwortet werden konnte, zum Beispiel weil die KI zu "
        "lange nicht erreichbar war. Leer = der Text der eingestellten Sprache."
    ),
    "config.questions.texts.too_long": (
        "Antwort auf eine Sprachnachricht, die zu lang ist. Leer = der Text der eingestellten "
        "Sprache."
    ),
    "config.questions.texts.nothing_understood": (
        "Antwort auf eine Sprachnachricht, in der nichts erkannt wurde. Leer = der Text der "
        "eingestellten Sprache."
    ),
    "config.questions.texts.not_retrievable": (
        "Antwort auf eine Sprachnachricht oder Datei, die sich bei Telegram nicht abrufen ließ. "
        "Leer = der Text der eingestellten Sprache."
    ),
    "config.questions.texts.understood": (
        "Zeile vor jeder Antwort auf eine Sprachnachricht; {{text}} = der erkannte Text. Leer = "
        "der Text der eingestellten Sprache."
    ),
    "config.questions.texts.forwarding_not_store": (
        "Zeile unter jeder Antwort auf eine normal weitergeleitete Mail mit Anhängen, auch wenn "
        "keiner abgelegt wurde. Die Mail selbst wird nicht abgelegt. Leer = der Text der "
        "eingestellten Sprache."
    ),
    "config.questions.citation_pattern": (
        "Reguläre Ausdrücke, je einer für eine Zeile: Ab der ersten Zeile, auf die einer passt, "
        "gilt der Rest der Nachricht als Zitat und wird abgeschnitten. Leere Liste ([]) = nichts "
        "abschneiden; die Vorgabe erkennt deutsche und englische Mails."
    ),
    "config.questions.send.enabled": (
        "An = wer nach einem Dokument fragt, bekommt die Originaldatei vom Datenserver "
        "mitgeschickt. Aus = nur Text."
    ),
    "config.questions.send.per_day": (
        "So viele Dateien bekommt eine Person höchstens je Kalendertag, für Mail und Telegram "
        "getrennt gezählt; 0 = keine."
    ),
    "config.questions.send.selection_min": (
        "Passen mehrere Dateien, bekommt der Mitarbeiter eine nummerierte Liste. So viele "
        "Minuten lang genügt dann die Nummer als Antwort, um die Datei zu bekommen."
    ),
    # Seite der Admin-Oberfläche
    "admin.page.questions.title": "Fragen und Antworten",
    "admin.page.questions.intro": (
        "Mitarbeiter können von unterwegs eine Frage schicken, und die KI antwortet aus dem "
        "Firmengedächtnis. Hier steht, was für Mail und Telegram gleichermaßen gilt. Die Zugänge "
        "richten Sie auf den Seiten Mail und Telegram ein."
    ),
    "admin.section.questions.answers.title": "Antworten",
    "admin.section.questions.answers.text": (
        "Wie lange die KI für eine Antwort rechnen darf und ob sie auf Wunsch auch die "
        "Originaldatei mitschickt."
    ),
    "admin.section.questions.unreachable.title": "Wenn etwas nicht erreichbar ist",
    "admin.section.questions.unreachable.text": (
        "Fällt etwas kurz aus, versucht der Scan-Rechner es erneut, statt gleich aufzugeben. "
        "Nach der eingestellten Zeit bekommt der Mitarbeiter Bescheid, außer wenn der Versand "
        "hängt oder ein anderer Fehler auftritt. Solange eine Nachricht wartet, bleiben die "
        "späteren desselben Kanals liegen."
    ),
    "admin.section.questions.texts.title": "Eigene Antworttexte",
    "admin.section.questions.texts.text": (
        "Sätze, die Mitarbeiter in besonderen Fällen bekommen, meist wenn eine Frage nicht "
        "beantwortet werden konnte. Leer heißt: Der mitgelieferte Text wird verwendet."
    ),
    "admin.section.questions.technical.title": "Technik",
    "admin.section.questions.technical.text": (
        "Der Auftrag, mit dem die KI jede Frage beantwortet, und wie Zitate aus alten Mails "
        "erkannt werden. Nur mit Vorsicht ändern."
    ),
    "admin.label.questions.answer_time_s": "Rechenzeit je Frage",
    "admin.unit.questions.answer_time_s": "Sekunden",
    "admin.label.questions.send.enabled": "Originaldateien auf Wunsch mitschicken",
    "admin.label.questions.send.per_day": "Dateien je Person und Tag",
    "admin.unit.questions.send.per_day": "Stück",
    "admin.label.questions.send.selection_min": "Auswahl aus einer Liste gilt",
    "admin.unit.questions.send.selection_min": "Minuten",
    "admin.label.questions.deadline_ai_min": "KI nicht erreichbar",
    "admin.unit.questions.deadline_ai_min": "Minuten",
    "admin.label.questions.deadline_drive_min": "Datenserver nicht erreichbar",
    "admin.unit.questions.deadline_drive_min": "Minuten",
    "admin.label.questions.deadline_blockade_min": "Versand hängt oder anderer Fehler",
    "admin.unit.questions.deadline_blockade_min": "Minuten",
    "admin.label.questions.texts.timeout": "Zeit überschritten",
    "admin.label.questions.texts.not_answerable": "Nicht beantwortbar",
    "admin.label.questions.texts.too_long": "Sprachnachricht zu lang",
    "admin.label.questions.texts.nothing_understood": "Nichts verstanden",
    "admin.label.questions.texts.not_retrievable": "Nicht abrufbar",
    "admin.label.questions.texts.understood": "Zeile vor der Antwort auf Sprache",
    "admin.label.questions.texts.forwarding_not_store": "Hinweis bei Weiterleitung",
    "admin.label.questions.job": "Auftrag an die KI",
    "admin.label.questions.citation_pattern": "Suchmuster für Zitate",
}
