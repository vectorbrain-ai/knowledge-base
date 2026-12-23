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
        "Die weitergeleitete Mail selbst ist nicht abgelegt, nur ihre Anhänge. Soll sie in die "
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
        "Auftrag an die KI je Frage; {{question}}, {{company}} (company.name), {{memory}} "
        "(machine.memory) und {{language}} (der Satz, der die Sprache der Antwort nennt) werden "
        "eingesetzt. Das Antwortformat gehört nicht hinein, das Programm hängt es selbst an."
    ),
    "config.questions.answer_time_s": (
        "Rechenzeit der KI je Frage in Sekunden, danach der Hinweis „zu komplex“."
    ),
    "config.questions.deadline_ai_min": (
        "Minuten, die eine Nachricht erneut versucht wird, solange die KI nicht erreichbar ist "
        "(ab dem ersten Scheitern); danach „nicht beantwortbar“."
    ),
    "config.questions.deadline_drive_min": (
        "Minuten, die eine Nachricht erneut versucht wird, solange der Datenserver bzw. das "
        "Laufwerk nicht erreichbar ist (ab dem ersten Scheitern); danach der feste Hinweis, dass "
        "das Laufwerk nicht verfügbar ist."
    ),
    "config.questions.deadline_blockade_min": (
        "Minuten, die eine Nachricht erneut versucht wird (ab dem ersten Scheitern), wenn der "
        "Versand hängt (Mail oder Telegram nicht erreichbar), die Nachricht nicht abrufbar ist "
        "oder ein anderer Fehler auftritt; danach „nicht beantwortbar“ bzw. übersprungen. Für "
        "KI und Laufwerk gelten eigene Fristen."
    ),
    "config.questions.texts.timeout": (
        "Antwort, wenn die KI die Antwortzeit überschreitet; {{minutes}} = Antwortzeit in Minuten."
        " Leer = der Text der eingestellten Sprache."
    ),
    "config.questions.texts.not_answerable": (
        "Antwort, wenn eine Nachricht über die Frist nicht beantwortet werden konnte. Leer = der "
        "Text der eingestellten Sprache."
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
        "Antwort auf eine Nachricht (Sprachnachricht oder Datei), die sich nicht abrufen ließ. "
        "Leer = der Text der eingestellten Sprache."
    ),
    "config.questions.texts.understood": (
        "Zeile vor jeder Antwort auf eine Sprachnachricht; {{text}} = der erkannte Text. Leer = "
        "der Text der eingestellten Sprache."
    ),
    "config.questions.texts.forwarding_not_store": (
        "Zeile unter der Ablage-Antwort, wenn eine Mail normal (nicht als Anlage) weitergeleitet "
        "wurde: abgelegt sind nur ihre Anhänge, nicht die Mail selbst. Leer = der Text der "
        "eingestellten Sprache."
    ),
    "config.questions.citation_pattern": (
        "Reguläre Ausdrücke, je für eine Zeile: ab der ersten Zeile, die einer trifft, gilt der "
        "Rest der Nachricht als Zitat und wird abgeschnitten; [] = nichts abschneiden. Die "
        "Vorgabe (aus der Sprachdatei) erkennt deutsche und englische Köpfe („Am … schrieb …:“, "
        "„-- Ursprüngliche …“, „On … wrote:“, „-----Original Message-----“, „>“), gleich in "
        "welcher Sprache die Installation läuft."
    ),
    "config.questions.send.enabled": (
        "Originale aus dem Datenserver auf Wunsch an den Fragenden schicken; aus = nur Text."
    ),
    "config.questions.send.per_day": "Höchstens so viele verschickte Dateien je Kennung und Tag.",
    "config.questions.send.selection_min": (
        "Minuten, in denen eine Antwort mit der Nummer aus einer Liste mehrerer Treffer diese "
        "Datei schickt."
    ),
    # Verwaltungsseite (vbkb admin)
    "config.questions.admin_idle_min": (
        "Minuten ohne Bedienung, nach denen sich die Verwaltung (vbkb admin) beendet."
    ),
    "questions.cli.admin.help": "Verwaltung der Kanäle im Browser öffnen (nur an diesem Rechner).",
    "questions.cli.admin.no_browser": "Keinen Browser öffnen, nur die Adresse zeigen.",
    "questions.cli.admin.port": (
        "Auf diesem Port lauschen (Vorgabe: ein freier); für die Weiterleitung über SSH."
    ),
    "questions.cli.admin.config": "Die Anpassung an diesem Ort nehmen statt der üblichen.",
    "questions.cli.admin.show_help": "Diese Hilfe zeigen.",
    "questions.admin.title": "Verwaltung — Fragen von unterwegs",
    "questions.admin.only_here": (
        "Nur an diesem Rechner erreichbar. Beendet sich nach {minutes} Minuten ohne Bedienung."
    ),
    "questions.admin.no_channel": (
        "Kein Kanal eingeschaltet (features.addons: mail oder telegram, zusammen mit questions)."
    ),
    "questions.admin.stop": "Verwaltung beenden",
    "questions.admin.stopped": (
        "Die Verwaltung ist beendet. Dieses Fenster kann geschlossen werden."
    ),
    "questions.admin.settings": "Einstellungen",
    "questions.admin.save": "Speichern",
    "questions.admin.remove": "entfernen",
    "questions.admin.secrets": "Passwörter und Schlüssel",
    "questions.admin.secret_note": "Werte werden nur geschrieben, nie angezeigt.",
    "questions.admin.secret_set": "gesetzt",
    "questions.admin.secret_missing": "nicht gesetzt",
    "questions.admin.secret_button": "Setzen",
    "questions.admin.actions": "Aktionen",
    "questions.admin.check": "Verbindung prüfen",
    "questions.admin.read_pointer": "Lesezeiger anlegen",
    "questions.admin.read_pointer_confirm": (
        "Alles bis jetzt Eingegangene bleibt unbeantwortet. Lesezeiger anlegen?"
    ),
    "questions.admin.read_pointer_new": "auch wenn schon einer da ist (neu anlegen)",
    "questions.admin.yes": "Ja, anlegen",
    "questions.admin.cancel": "Abbrechen",
    "questions.admin.look_up": "Unbekannte Absender nachsehen",
    "questions.admin.unknown": "Unbekannte Absender",
    "questions.admin.unknown_none": "Keine unbekannten Absender vermerkt.",
    "questions.admin.identifier": "Kennung",
    "questions.admin.name": "Name",
    "questions.admin.last": "Zuletzt gesehen",
    "questions.admin.count": "Nachrichten",
    "questions.admin.release": "Freischalten",
    "questions.admin.not_a_number": "{setting}: keine Zahl: {value}",
    "questions.admin.idle_end": "Seit {minutes} Minuten keine Bedienung — Verwaltung beendet.",
    "questions.admin.no_secrets_file": (
        "In der Anpassung ist keine Geheimnisdatei eingetragen ({setting}) — Passwörter lassen "
        "sich nicht setzen."
    ),
    "questions.admin.no_access": "Kein Zugang. Die Verwaltung mit vbkb admin öffnen.",
    "questions.admin.not_found": "Nicht gefunden.",
    "questions.admin.not_readable": "Die Anpassung ist nicht lesbar: {reason}",
    "questions.admin.aborted": (
        "Aktion abgebrochen: {reason}. Bitte prüfen und noch einmal versuchen."
    ),
    "questions.admin.unknown_channel": "Unbekannter Kanal: {channel}",
    "questions.admin.changed_meanwhile": (
        "Nichts gespeichert: Die Anpassung wurde inzwischen geändert. Die Seite zeigt jetzt den "
        "neuen Stand — Änderungen bitte noch einmal eintragen."
    ),
    "questions.admin.not_saved": "Nichts gespeichert: {reason}",
    "questions.admin.reason": "Verwaltungsseite",
    "questions.admin.unchanged": "Keine Änderung.",
    "questions.admin.saved": "Gespeichert: {keys}.",
    "questions.admin.secret_unknown": "{name} gehört nicht zu diesem Kanal — nichts gesetzt.",
    "questions.admin.secret_done": "{name} gesetzt.",
    "questions.admin.no_output": "Beendet mit Code {code}, ohne Meldung.",
    "questions.admin.running": "Verwaltung läuft — nur an diesem Rechner erreichbar: {address}",
    "questions.admin.end_hint": (
        "Beenden: Knopf auf der Seite, Strg+C hier oder {minutes} Minuten ohne Bedienung."
    ),
}
