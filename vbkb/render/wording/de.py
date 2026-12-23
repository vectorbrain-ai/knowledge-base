"""Deutsche Wortlaute des Kerns: `NAME` und `TEXTS`, kein Code."""

# The name of the language in the (English) job to the AI.
NAME = "German"

# Defaults of settings that depend on the language (key = setting, `registry.default_value`).
# Every setting marked in the registry stands here; a company value overrides it.
DEFAULTS: dict[str, object] = {
    "features.facts.months": [
        "Januar",
        "Februar",
        "März",
        "April",
        "Mai",
        "Juni",
        "Juli",
        "August",
        "September",
        "Oktober",
        "November",
        "Dezember",
    ],
    # Date forms besides ISO (fixed in the code): D.M.YYYY and D.M.YY, "D. Monat YYYY".
    "features.facts.date_patterns": [
        r"(?<![\d.])(?P<day>\d{1,2})\.(?P<month>\d{1,2})\.(?P<year>\d{4}|\d{2})(?![\d.]\d)(?!\d)",
        r"(?<![\d.])(?P<day>\d{1,2})\.?\s+(?P<month_name>{month_name})\b\.?\s+(?P<year>\d{4})(?!\d)",
    ],
    "features.facts.keywords": ["Frist", "Termin", "Summe", "Betrag", "Datum"],
    "features.facts.total_from": ["Eigenes Angebot"],
    "features.facts.own_roles": ["Eigene Firma"],
    "features.facts.without_fingerprint": ["Sonstiges"],
    "features.facts.legal_forms": [
        "gesellschaft mit beschraenkter haftung",
        "aktiengesellschaft",
        "kommanditgesellschaft",
        "gmbh",
        "mbh",
        "ag",
        "kg",
        "ohg",
        "gbr",
        "ug",
        "eg",
        "ek",
        "se",
        "co",
        "und",
    ],
    "features.parties.postal_code_pattern": r"\d{5}",
    "dossier.misc_caption": "Sonstiges",
    "ai.skill_initial_fill": "{tag}-erstbefuellung",
    "ai.skill_refresh": "{tag}-aktualisierung",
    "dossier.value_lists": [{"name": "roles", "values": ["Auftraggeber", "Eigene Firma"]}],
    # The project page (sections): only titles and captions are
    # translated; the instructions are the job to the AI and stay English.
    "dossier.page": [
        {
            "title": "Bearbeitung durch den Scan-Rechner",
            "source": "script",
            "script": "edit",
        },
        {
            "title": "A. Eckdaten",
            "source": "facts",
            "snippet": [
                {
                    "part": "key_data",
                    "instruction": (
                        "Key data of the case: project, scope, numbers, dates and amounts."
                    ),
                    "fields": [
                        {
                            "name": "project",
                            "type": "text",
                            "caption": "Bezeichnung",
                            "instruction": (
                                "Name of the project, from the folder name and the documents."
                            ),
                        },
                        {
                            "name": "scope",
                            "type": "text",
                            "caption": "Leistungsumfang",
                            "instruction": (
                                "What our own company delivers and does in this case, in one "
                                "sentence."
                            ),
                        },
                        {
                            "name": "numbers",
                            "type": "entries",
                            "caption": "Nummern",
                            "instruction": (
                                "Numbers of the case: whose number it is and what it reads."
                            ),
                            "subfields": [
                                {
                                    "name": "whose",
                                    "type": "text",
                                },
                                {
                                    "name": "number",
                                    "type": "text",
                                },
                            ],
                        },
                        {
                            "name": "dates",
                            "type": "entries",
                            "caption": "Termine",
                            "instruction": (
                                "Dates of the case (validity of the quote, delivery, handover),"
                                " one occasion per line with date or period."
                            ),
                            "subfields": [
                                {
                                    "name": "what",
                                    "type": "text",
                                },
                                {
                                    "name": "date",
                                    "type": "date",
                                },
                                {
                                    "name": "period",
                                    "type": "period",
                                },
                                {
                                    "name": "moved_from",
                                    "type": "date",
                                },
                            ],
                        },
                        {
                            "name": "amounts",
                            "type": "entries",
                            "caption": "Beträge",
                            "instruction": (
                                "Every version of the quote, the order, additions and the final"
                                " invoice, each with its sum; instalments not one by one."
                            ),
                            "subfields": [
                                {
                                    "name": "what",
                                    "type": "text",
                                },
                                {
                                    "name": "date",
                                    "type": "date",
                                },
                                {
                                    "name": "sum",
                                    "type": "text",
                                },
                            ],
                        },
                    ],
                },
                {
                    "part": "place",
                    "instruction": (
                        "Where the work of the case is carried out, if it has a place."
                    ),
                    "fields": [
                        {
                            "name": "location",
                            "type": "text",
                            "caption": "Ort",
                        },
                        {
                            "name": "postcode",
                            "type": "text",
                            "caption": "Postleitzahl",
                        },
                        {
                            "name": "address",
                            "type": "text",
                            "caption": "Adresse",
                            "instruction": "Street and house number or description.",
                        },
                    ],
                },
            ],
        },
        {
            "title": "B. Worum es geht",
            "source": "ai",
            "snippet": [
                {
                    "part": "about_what",
                    "instruction": "What the case is about, in one to three sentences.",
                    "fields": [
                        {
                            "name": "summary",
                            "type": "text",
                        },
                    ],
                },
            ],
        },
        {
            "title": "C. Beteiligte",
            "source": "facts",
            "snippet": [
                {
                    "part": "parties",
                    "update": False,
                    "instruction": (
                        "Short version: who takes part in the case in which role, the most "
                        "important first. The full list with sources is on the parties page and"
                        " is not copied here."
                    ),
                    "fields": [
                        {
                            "name": "parties",
                            "type": "entries",
                            "subfields": [
                                {
                                    "name": "roles",
                                    "type": "values",
                                    "caption": "Rolle",
                                    "value_list": "roles",
                                },
                                {
                                    "name": "company",
                                    "type": "text",
                                    "caption": "Firma",
                                },
                                {
                                    "name": "note",
                                    "type": "text",
                                    "caption": "Notiz",
                                    "instruction": "Short note on the entry, if needed.",
                                },
                            ],
                        },
                    ],
                },
            ],
        },
        {
            "title": "D. Datei- & Ordner-Inventar",
            "source": "script",
            "script": "inventory",
        },
        {
            "title": "E. Status / Offene Punkte",
            "source": "ai",
            "snippet": [
                {
                    "part": "status",
                    "instruction": "Current state of the case and the open points.",
                    "fields": [
                        {
                            "name": "state",
                            "type": "texts",
                            "caption": "Stand",
                        },
                        {
                            "name": "open_points",
                            "type": "texts",
                            "caption": "Offene Punkte",
                        },
                    ],
                },
            ],
        },
        {
            "title": "F. Verknüpfungen",
            "source": "ai",
            "links": True,
            "snippet": [
                {
                    "part": "links",
                    "instruction": (
                        "Relations to other cases (follow-up and related cases, the quote of a "
                        "project and vice versa) and cross-references such as shared "
                        "identifiers or project numbers of other parties, one line each with a "
                        "short reason. No documents - they are all in the document index."
                    ),
                    "fields": [
                        {
                            "name": "links",
                            "type": "entries",
                            "subfields": [
                                {
                                    "name": "case",
                                    "type": "case",
                                    "caption": "Vorgang",
                                },
                                {
                                    "name": "identifier",
                                    "type": "text",
                                    "caption": "Kennung",
                                    "instruction": (
                                        "Shared identifier or project number of another party."
                                    ),
                                },
                                {
                                    "name": "reason",
                                    "type": "text",
                                    "caption": "Grund",
                                    "instruction": "Short reason for the relation.",
                                },
                            ],
                        },
                    ],
                },
            ],
        },
        {
            "title": "Weiteres",
            "source": "script",
            "script": "further",
        },
    ],
    # Fields of the parties list; the instructions stay English (job to the AI).
    "features.parties.fields": [
        {
            "name": "role",
            "type": "values",
            "value_list": "roles",
            "instruction": "Role(s) in the case.",
            "caption": "Rolle",
        },
        {
            "name": "company",
            "type": "text",
            "instruction": "Name of the company or person.",
            "caption": "Firma",
        },
    ],
}

TEXTS: dict[str, str] = {
    # --- Startseite: Lebenszeichen und Vorkommnisse -------------------------------------------
    "state.last": "Letzter Stand {time}",
    "state.quiet": "Der Scan-Rechner meldet sich seit {time} nicht mehr.",
    "state.missing": "Kein Lebenszeichen des Scan-Rechners gefunden",
    "incident.none": "Keine Vorkommnisse",
    "incident.without_state": "Ohne Lebenszeichen keine Angaben",
    "incident.open": "{title} · seit {time}",
    "incident.fix": "behoben: {title} · {period}",
    "incident.with_reason": "{title} ({reason})",
    "incident.case_failed": (
        "{folder}: nicht eingelesen, zweimal gescheitert ({reason}) · seit {time}"
    ),
    "incident.not_written": "{what} nicht geschrieben ({reason}) · {time}",
    "incident.case_fix": (
        "behoben: {folder}: nicht eingelesen, zweimal gescheitert ({reason}) · {period}"
    ),
    "incident.without_reason": "ohne Angabe",
    "incident.ledger_not_readable": ("Logbuch nicht lesbar ({error}) — Vorkommnisse unvollständig"),
    # Was der Takt schreibt, als „<was> nicht geschrieben“
    "heartbeat.overview": "Lebenszeichen der Übersicht",
    "heartbeat.inbox": "Lebenszeichen im Briefkasten",
    # --- Titel der Störungen ------------------------------------------------------------------
    "fault.precheck": "Kommt nicht an {affected} heran",
    "fault.logout": "KI abgemeldet",
    "fault.halted": "KI angehalten",
    "fault.ai_from": "KI abgeschaltet",
    "fault.quota": "Kontingentrechner gestört",
    "fault.connector": "KI-Anschluss meldet eine Störung",
    "fault.round": "Runde des Dauerbetriebs gescheitert",
    "fault.encryption": "Verdacht auf Verschlüsselung (Ransomware)",
    "fault.mail": "Störmeldung: Mail nicht verschickt",
    "fault.daemon": "Dienst eines Pakets läuft nicht",
    "daemon.crashed": "Paket {addon}: Dienst {daemon} abgestürzt",
    "daemon.stuck": "Paket {addon}: Dienst {daemon} hängt seit {time}",
    # --- Mails der Störmeldung ----------------------------------------------------------------
    "alert.subject": "[Wissensdatenbank{company}] Scan-Rechner: {preamble}{title}",
    "alert.preamble.new": "",
    "alert.preamble.reminder": "Erinnerung: ",
    "alert.preamble.all_clear": "behoben: ",
    "alert.title.precheck": "kommt nicht an {affected} heran",
    "alert.reminder": "Die Störung besteht weiter.",
    "alert.text.precheck": (
        "Der Scan-Rechner kommt seit {time} nicht an {affected} heran:\n{reason}\n\n"
        "Er liest so lange nichts ein und versucht es alle paar Minuten neu; sobald alles wieder "
        "erreichbar ist, geht es von selbst weiter. Bitte Laufwerk, Netz oder Server prüfen."
    ),
    "alert.text.logout": (
        "Die KI des Scan-Rechners ist seit {time} abgemeldet ({reason}). Bis sie neu angemeldet "
        "ist, entstehen keine Projektseiten und keine Stichwörter; Einlesen und Tiefenscan laufen "
        "weiter. Neu anmelden kann der Administrator am Scan-Rechner."
    ),
    "alert.text.halted": (
        "Die KI des Scan-Rechners ist seit {time} angehalten ({reason}). Bitte prüfen lassen, ob "
        "die KI erreichbar ist und Guthaben hat; nennt der Grund die Anmeldung, muss sie neu "
        "angemeldet werden."
    ),
    "alert.text.ai_from": (
        "KI abgeschaltet: drei Akten hintereinander gescheitert — bitte prüfen, danach "
        "`vbkb ai-run --ai-reenable`.\nGrund: {reason}\nSeit {time}."
    ),
    "alert.text.quota": (
        "Der Kontingentrechner scheitert seit {time} ({reason}): Die KI schreibt keine Akten "
        "von selbst; Anforderungen der Mitarbeiter, Einlesen und Tiefenscan laufen weiter. "
        "Bitte am Scan-Rechner nachsehen lassen."
    ),
    "alert.text.connector": "Der KI-Anschluss meldet seit {time} eine Störung:\n{reason}",
    "alert.text.round": "Die Runde des Dauerbetriebs scheitert seit {time}:\n{reason}",
    "alert.text.encryption": (
        "{reason}\nSeit {time}. Der Scan-Rechner meldet das nur; was daraus folgt, entscheidet "
        "die Firma."
    ),
    "alert.text.mail": "Die Störmeldung kann seit {time} keine Mail verschicken:\n{reason}",
    "alert.text.daemon": (
        "Ein Dienst eines Pakets läuft seit {time} nicht:\n{reason}\n\nDer Scan-Rechner startet "
        "ihn in jedem Takt neu; die Einzelheiten stehen im Protokoll des Dienstes im Log-Ordner."
    ),
    "alert.display": "Stand des KI-Anschlusses:\n{display}",
    "alert.fix": "Vorbei: {title} ({period}).",
    "alert.fix.quota": ("Der Kontingentrechner rechnet wieder; die KI arbeitet wieder von selbst."),
    "alert.fuss": (
        "Diese Mail schickt der Scan-Rechner von selbst. Die Einstellungen der Störmeldung "
        "stehen in der Anpassung unter features.alert."
    ),
    "alert.test.title": "Probemail",
    "alert.test.text": (
        "Probemail der Störmeldung: Der Versand klappt. Ist die Störmeldung an, meldet der "
        "Scan-Rechner diese Anlässe:\n{triggers}"
    ),
    "alert.test.trigger": "- {title}: {when}",
    "alert.test.precheck": "kommt nicht an das Gedächtnis, das Logbuch oder ein Laufwerk",
    "alert.test.immediately": "sofort",
    "alert.test.to_min": "nach {count} Minuten am Stück",
    "alert.test.to_h": "nach {count} Stunden am Stück",
    "alert.test.disabled": "abgeschaltet",
    "alert.test.enabled": "Die Störmeldung ist an.",
    "alert.test.is_from": "Die Störmeldung ist aus; bis sie an ist, geht keine Mail.",
    # --- Stellen der Startprüfung -------------------------------------------------------------
    "place.memory": "das Gedächtnis",
    "place.ledger": "das Logbuch im Arbeitsordner",
    "place.volume": "das {type}",
    "place.and": " und ",
    # --- Startprüfung: Fehlerzeilen „<Stelle>: <Zustand> (<Pfad>) — <Grund>“ -----------------
    "start_check.memory": "Gedächtnis",
    "start_check.work_dir": "Arbeitsordner",
    "start_check.log_folder": "Log-Ordner",
    "start_check.volume": "Laufwerk {type}",
    "start_check.not_reachable": "nicht erreichbar",
    "start_check.not_writable": "lässt sich nicht beschreiben",
    "start_check.none_folder": "kein Ordner",
    "start_check.volume_empty": "leer",
    "start_check.ledger_unreadable": "Logbuch nicht lesbar",
    # --- Gesamtprüfung (`vbkb check`): fehlendes Geheimnis, fremde Prüfung gescheitert ---------
    "secret.missing": (
        "Geheimnis {name} fehlt in der Geheimnisdatei {file} ({for_what}) — dort als "
        "Zeile `{name}=…` eintragen."
    ),
    "secret.missing_without_file": (
        "Geheimnis {name} fehlt ({for_what}): In der Anpassung ist keine Geheimnisdatei "
        "eingetragen ({setting})."
    ),
    "secret.for_what_alert": "Versand der Störmeldung",
    "check.connector_not_possible": "KI-Anschluss {name}: Prüfung nicht möglich ({reason})",
    "check.addon_not_possible": "Paket {name}: Prüfung nicht möglich ({reason})",
    "check.required_missing": "Pflichtwert fehlt: {name}",
    "check.path_incomplete": (
        "{name} ist kein vollständiger Pfad: „{text}“ — mit Laufwerk oder Wurzel angeben"
    ),
    "check.quota_missing": "Kein Kontingentrechner gewählt (ai.quota ist leer) — KI abgeschaltet",
    "check.quota_unloadable": (
        "Kontingentrechner {name} lässt sich nicht laden — KI abgeschaltet (Grund im Protokoll)"
    ),
    "check.quota_unfit": "Kontingentrechner {name} passt nicht ({reason}) — KI abgeschaltet",
    "check.addon_path_relative": (
        "features.addon_paths: „{path}“ muss absolut sein — der Eintrag wird nicht benutzt"
    ),
    "check.addon_path_missing": (
        "features.addon_paths: den Ordner {path} gibt es nicht — der Eintrag wird nicht benutzt"
    ),
    "check.addon_twice": (
        "Paket {name} liegt in mehr als einem Paketordner ({places}) — es wird nicht geladen"
    ),
    "check.no_language_file": "es fehlt die Sprachdatei für {language}",
    # --- Lesen: Analysen, Serien, Angebotssuche -----------------------------------------------
    "reader.dimension": "{width}×{height} Zoll",
    "reader.large_format": "großformatiger Scan ({dimension}) - kein OCR",
    "reader.large_format_page": "Seite {page} großformatiger Scan ({dimension}) - kein OCR",
    "reader.attachment_without_name": "Anhang",
    "series.remark.without_text": "Stichprobe ohne Text",
    "series.remark.partial": "Stichprobe nur teilweise mit Text",
    "series.remark.outlier": "liegt vermutlich falsch",
    "quote_search.ref": "hervorgegangen aus {predecessor} — Notizen dort",
    "quote_search.hint": "laut Angebotssuche aus einem von: {entries}",
    "quote_search.back_ref": "beauftragt als {successor}",
    # --- Meldungsfenster: Tiefenscan ----------------------------------------------------------
    "deep_scan.title_requested": "Tiefenscan {number} angefordert · wartet",
    "deep_scan.title_running": "Tiefenscan {number} läuft · seit {time}",
    "deep_scan.title_finished": "Tiefenscan {number} fertig",
    "deep_scan.title_not_possible": "Tiefenscan {number} nicht möglich",
    "deep_scan.text_requested": ("Der Scan-Rechner liest in den nächsten Minuten vollständig ein."),
    "deep_scan.text_running": "Das dauert einige Minuten.",
    "deep_scan.finished_count": "{count} Dokumente eingelesen.",
    "deep_scan.finished_already_complete": "Der Vorgang war schon vollständig eingelesen.",
    "deep_scan.disabled": (
        "Der Tiefenscan ist auf dem Scan-Rechner abgeschaltet. Bitte den Administrator vor Ort "
        "fragen."
    ),
    # --- Blatt des Tiefenscans (Analyse in der Akte) -------------------------------------------
    "deep_scan.title": "Tiefenscan – {name} ({dossier})",
    "deep_scan.source": "Quelle: `{rel_path}`",
    "deep_scan.full_text": "Volltext",
    "human_task.notes": "Notizen",
    "human_task.block_open": "Änderungen an der Akte",
    "human_task.block_adopt": "Änderungen an der Akte — übernommen",
    "human_task.block_end": "<!-- Ende der Änderungen -->",
    "human_task.placeholder": (
        "%%Platzhalter — Detailanalysen zu Dokumenten aus diesem Unterordner hier ablegen. "
        "Übersicht: [[_Project]].%%"
    ),
    "deep_scan.not_readable_sentence": (
        "Diese Datei konnte nicht gelesen werden, deshalb gibt es von ihr keinen Text. "
        "Sie {reason}."
    ),
    "deep_scan.just_not_readable": (
        "Diese Datei ist gerade nicht lesbar (z. B. geöffnet), deshalb gibt es von ihr keinen "
        "Text. Das wird beim nächsten Durchgang neu versucht."
    ),
    "deep_scan.once_more_hint": "Sagen Sie Ihrer KI ‚versuch's nochmal bei Projekt {number}‘.",
    # --- Archive: Warnungen im Inhaltsverzeichnis ---------------------------------------------
    "archives.encrypted": "{count} Datei(en) verschlüsselt, nicht gelesen",
    "archives.links": "{count} Verknüpfung(en) im Archiv, nicht gelesen",
    "archives.not_readable": "Archiv nicht lesbar ({reason})",
    # --- Meldungsfenster: für Tiefenscan und Akte gemeinsam -----------------------------------
    "request.gives_it_not": "Den Vorgang {number} gibt es nicht.",
    "request.error": (
        "Beim Einlesen ist ein Fehler aufgetreten. Bitte den Administrator informieren. "
        "(Technisch: {technology})"
    ),
    "request.title_several_folder": "Mehrere Ordner",
    "request.several_folder": (
        "Zu {number} gibt es mehrere Ordner: {folder} — bitte genauer angeben."
    ),
    # Sonderfälle im Technischen einer Akten-Anforderung
    "request.none_dossier": (
        "Zum Ordner {folder} gibt es keine Akte, nur den Volltext seiner Dokumente"
    ),
    "request.not_ingest": (
        "{folder} konnte nicht eingelesen werden (Laufwerk oder Dateien gerade nicht lesbar)"
    ),
    # --- Meldungsfenster: Akte aufbereiten ----------------------------------------------------
    "dossier.title_wait": "Akte {number} wird aufbereitet · wartet",
    "dossier.title_running": "Akte {number} wird aufbereitet · läuft seit {time}",
    "dossier.title_finished": "Akte {number} ist aufbereitet",
    "dossier.title_empty": "Akte {number} ist noch leer",
    "dossier.title_not_possible": "Akte {number} nicht möglich",
    "dossier.title_ai_not_reachable": "Akte {number} · wartet, KI gerade nicht erreichbar",
    "dossier.title_logout": "Akte {number} · wartet, KI des Scan-Rechners abgemeldet (Störung)",
    "dossier.title_ai_disabled": "Akte {number} · wartet, KI abgeschaltet (Störung)",
    "dossier.text_wait": "Die Akte wird in den nächsten Minuten aufbereitet.",
    "dossier.text_running": "Die Akte wird gerade aufbereitet.",
    "dossier.text_finished": "Sie können jetzt zum Vorgang fragen.",
    "dossier.text_empty": "Im Ordner liegen noch keine Dokumente. Bitte später erneut aufrufen.",
    "dossier.ai_not_reachable": "Die KI antwortet gerade nicht. Es geht von selbst weiter.",
    "dossier.logout": (
        "Die KI des Scan-Rechners ist abgemeldet, Warten hilft nicht. "
        "Fragen Sie Ihre KI: „Wie melde ich den Scan-Rechner neu an?“"
    ),
    "dossier.logout_confirmation": "Die Bestätigung kommt an {account}.",
    "dossier.ai_disabled": (
        "Die KI des Scan-Rechners ist abgeschaltet, die Anforderung bleibt liegen. "
        "Bitte den Administrator informieren."
    ),
    "dossier.disabled": (
        "Das Aufbereiten von Akten ist auf dem Scan-Rechner abgeschaltet. "
        "Bitte den Administrator vor Ort fragen."
    ),
    "dossier.twice_failed": (
        "Die KI hat die Akte zweimal nicht geschafft — {cause}. "
        "Bitte den Administrator informieren, er sieht am Scan-Rechner nach."
    ),
    "dossier.line_of_dossier": "In der Akte steht: {line}",
    "dossier.not_possible_without_reason": (
        "Die Akte konnte nicht aufbereitet werden. Bitte den Administrator informieren."
    ),
    "dossier.title_quota": "Akte {number} · wartet auf KI-Kontingent",
    "dossier.title_quota_until": "Akte {number} · wartet auf KI-Kontingent bis {time}",
    "dossier.quota": "Geht dann von selbst weiter. Sie müssen nichts tun.",
    # --- Seite „Allgemein“: Stand des Volltexts je Einheit ------------------------------------
    "full_text.finished": "fertig",
    "full_text.pending": "ausstehend ({count})",
    "full_text.disabled": "aus",
    # --- Webseiten in der Form der Aufzeichnung -----------------------------------------------
    "web.create": "erzeugt {time}",
    "web.back": "← Zurück zur Übersicht",
    "web.start_page.title": "Wissensdatenbank — Start",
    # Überschrift der Startseite, wenn `company.page_title` leer ist
    "company.page_title": "Wissensdatenbank",
    "web.start_page.subline": "Übersicht des Scan-Rechners",
    "web.start_page.operation": "Betrieb",
    "web.start_page.activity_title": "Aktivitätslog",
    "web.start_page.activity_text": "Was der Scan-Rechner zuletzt getan hat (letzte {days} Tage)",
    "web.activity.title": "Aktivitätslog",
    "web.activity.subline": "Was der Scan-Rechner getan hat · letzte {days} Tage",
    "web.activity.timeline": "Zeitleiste",
    "web.activity.search": "Vorgang suchen …",
    "web.activity.case_new": "Neu angelegt",
    "web.activity.case_supplement": "Ergänzt",
    "web.activity.deep_scan_requested": "Tiefenscan angefordert",
    "web.activity.deep_scan_executed": "Tiefenscan ausgeführt",
    "web.activity.figure_new": "neue Vorgänge",
    "web.activity.figure_supplement": "ergänzte Vorgänge",
    "web.activity.figure_deep_scan": "Tiefenscans",
    "web.dossier.start": "← Start",
    "web.dossier.reiter_project": "📄 Projektübersicht",
    "web.dossier.reiter_files": "🗂 Dateien ({count})",
    "web.dossier.documents": "Dokumente — Direktzugriff ({count} Dateien, dedupliziert)",
    "web.dossier.search": "Datei oder Stichwort suchen …",
    "web.dossier.stem_folder": "· Stammordner ·",
    "web.dossier.series": "{count} × {pattern} (Serie)",
    "web.dossier.in_archive": "{name} (in {archive})",
    "web.dossier.path": "⧉ Pfad",
    "web.dossier.fusszeile": (
        "Dateilinks zeigen auf die Quellordner · PDF/Bilder inline, Office direkt in der App, "
        '„⧉ Pfad" kopiert den Windows-Pfad'
    ),
    # --- Webseiten: Übersicht, Listen, Allgemein, Akte -------------------------------------
    "web.start_page.faults": "Störungen",
    "web.start_page.cases": "{count} Vorgänge · durchsuchbar",
    "web.start_page.a_case": "1 Vorgang · durchsuchbar",
    "web.start_page.was_read": "{was_read} von {overall} Ordnern gelesen",
    "web.start_page.locked_a": "1 gesperrter Ordner",
    "web.start_page.locked_more": "{count} gesperrte Ordner",
    "web.list.num": "Nr",
    "web.list.name": "Name",
    "web.list.documents": "#Dok",
    "web.list.incorporated": "Eingearbeitet bis",
    "web.list.search": "{fields} suchen …",
    "web.list.search_and": " oder ",
    "web.activity.nothing": "In diesem Zeitraum gab es keine Arbeit.",
    "web.general.title": "Allgemein",
    "web.general.name": "Name",
    "web.general.documents": "Dokumente",
    "web.general.full_text": "Volltext",
    "web.general.state": "Stand",
    "web.general.not_readable": "Nicht lesbar ({count})",
    "web.general.once_more": "Sagen Sie Ihrer KI ‚versuch's nochmal bei Projekt {name}‘",
    "web.dossier.reiter_parties": "Beteiligte",
    "web.dossier.incorporated_until": "eingearbeitet bis {date}",
    "web.dossier.still_not": "Unterlagen vom {date} noch nicht eingearbeitet",
    "web.dossier.without_keywords": "noch ohne Stichwörter",
    "web.dossier.none_directory": (
        "Für diesen Vorgang gibt es noch kein Stichwortverzeichnis. Es entsteht mit dem "
        "Tiefenscan — beim Öffnen des Vorgangs in Ihrer KI anfordern."
    ),
    "web.dossier.nachzuegler_a": (
        "1 Dokument ist noch nicht im Stichwortverzeichnis. Neuen Tiefenscan beim Öffnen des "
        "Vorgangs in Ihrer KI anfordern."
    ),
    "web.dossier.nachzuegler_more": (
        "{count} Dokumente sind noch nicht im Stichwortverzeichnis. Neuen Tiefenscan beim Öffnen "
        "des Vorgangs in Ihrer KI anfordern."
    ),
    "web.index_ref": "[[INDEX|Projektübersicht (INDEX)]]",
    # --- Projektseite `_Project.md`: Status, Platzhalter, Kästen ------------------------------
    "case_page.status": "Status",
    "case_page.skeleton": "Noch nicht aufbereitet — der Scan-Rechner füllt diese Akte.",
    "case_page.still_not_captured": "noch nicht erfasst",
    "case_page.excluded": "Vorgang ausgeschlossen ({date})",
    "case_page.excluded_text": (
        "Der Ordner wird nicht mehr eingelesen. "
        "Diese Seite, die Teile und die Notizen bleiben erhalten."
    ),
    "case_page.box.missing": "Fehlt",
    "case_page.box.missing_entry": "fehlt: {entry}",
    "case_page.box.uncertain": "Unsicher",
    "case_page.box.from_notes": "Aus den Notizen übernommen",
    "case_page.box.not_adopt": "Nicht übernommen ({count})",
    "case_page.period_from": "ab {date}",
    "case_page.period_until": "bis {date}",
    # --- Verdacht auf Verschlüsselung ---------------------------------------------------------
    "suspicion.warning": (
        "Verdacht auf Verschlüsselung (Ransomware): {share} % der letzten {last} gelesenen "
        "Dateien nicht lesbar ({count})"
    ),
    # --- Sweep und Poll: Ergebnis eines Laufs (Ausgabe am Scan-Rechner) -----------------------
    "run.sweep": "Sweep",
    "run.poll": "Poll",
    "run.finished": (
        "{what} fertig: {was_read} gelesen, {failed} gescheitert, {overlooked} übergangen."
    ),
    "run.twice_failed": "an diesem Stand zweimal gescheitert",
    "run.not_assigned": "nicht zugeordnet ({reason})",
    "run.read_error": "Lesefehler an {reason}",
    "run.failed": "Lauf gescheitert: {reason}",
    "run.skipped": "{reason} — übersprungen.",
    "run.start_check_failed": "Startprüfung gescheitert:\n{lines}",
    "run.occupied": "Es läuft bereits ein Ingest-Prozess",
    "run.occupied_by": "Es läuft bereits ein Ingest-Prozess ({holder})",
    # --- Einlesen von Hand (`vbkb run --case`): Ergebnis (Ausgabe am Scan-Rechner) -------------
    "run.case.occupied": "{occupied} — nichts gelesen, kein „nochmal“.",
    "run.case.not_read": "Nicht gelesen: {reason}",
    "run.case.unknown": "Den Vorgang {search} gibt es nicht.",
    "run.case.ambiguous": "Zu {search} gibt es mehrere Ordner: {names} — bitte genauer angeben.",
    "run.case.not_assigned": "{named}: nicht zugeordnet ({reason}) — nichts gelesen.",
    "run.case.read_error": "{named}: Lesefehler an {reason} — nicht gelesen.",
    "run.case.failed": "{named}: nicht gelesen ({reason})",
    "run.case.twice_failed": "{named}: an diesem Stand zweimal gescheitert — nicht gelesen.",
    "run.case.was_read": "{named}: gelesen — {dossier}",
    # --- Zuordnung der Akten: Grund für „nicht zugeordnet“ ------------------------------------
    "assignment.keys_unreadable": "Schlüssel der Akten nicht lesbar ({reason})",
    "assignment.key_taken": "Schlüssel schon vergeben an {owner}",
    # --- Dauerbetrieb: Ende (Ausgabe am Scan-Rechner) -----------------------------------------
    "service.lock_failed": "Sperre des Dauerbetriebs nicht zu nehmen ({reason})",
    "service.occupied": "[Dauerbetrieb] läuft bereits ({holder}) — dieser Start endet.",
    "service.finished": "Dauerbetrieb beendet nach {count} Runden.",
    # Vorsatz der Störungszeile, wenn die Anpassung der Runde nicht taugt
    "service.config": "Anpassung",
    "heartbeat.page": "Seite {name}",
    "heartbeat.occurrences": "Fundstellen von {name}",
    "heartbeat.document_index": "Dokumentindex von {name}",
    "heartbeat.sidecar": "Liste der Protokolle und Bilder von {name}",
    "heartbeat.web_page": "Webseite von {name}",
    "heartbeat.dossier_structure": "Aktenaufbau",
    "heartbeat.customization": "Anpassung",
    "heartbeat.web_output": "Webausgabe",
    "heartbeat.clean_up": "Aufräumen",
    "heartbeat.quote_search": "Angebotssuche",
    "heartbeat.folder_directory": "Ordnerverzeichnis",
    # --- Abgleich: Ende (Ausgabe am Scan-Rechner) ---------------------------------------------
    "reconcile.notice.failed": "Abgleich gescheitert: {reason}",
    "reconcile.notice.finished": "Abgleich fertig: {hits} Treffer, davon {new} neu — {location}",
    # --- KI-Prozess: Ende, „KI wieder an“ (Ausgabe am Scan-Rechner) ---------------------------
    "ai_process.lock_failed": "Sperre des KI-Prozesses nicht zu nehmen ({reason})",
    "ai_process.occupied": "[KI-Runde] läuft bereits ({holder}) — dieser Start endet.",
    "ai_process.finished": "KI-Prozess beendet nach {count} Runden.",
    "ai_process.not_disabled": "Die KI war nicht abgeschaltet.",
    "ai_process.reenabled": "Die KI ist wieder eingeschaltet. Abgeschaltet war sie: {text}",
    # --- KI-Prozess: Kontingent-Bericht (`vbkb ai-run --quota-report`) -------------------------
    # --- Warnung von `vbkb ai-quota` (gerahmt von `quota_warning`) ----------------------------
    "ai_quota.warning": (
        "WICHTIG! WICHTIG! Ab jetzt verbraucht dieser Rechner Ihr KI-Guthaben, wenn Sie "
        "nicht aufpassen!!!"
    ),
    "ai_report.title": "KI-Kontingent — Stand {time}",
    "ai_report.connector": "KI-Anschluss: {name}",
    "ai_report.connector_none": "KI-Anschluss: keiner — KI abgeschaltet",
    "ai_report.fault": "Störung {trigger}: {text}",
    "ai_report.no_display": "Keine Anzeige eines Anschlusses.",
    "ai_report.sessions": "Laufende Sitzungen:",
    "ai_report.sessions_none": "Laufende Sitzungen: keine",
    "ai_report.session_since": " seit {time:%H:%M}",
    "ai_report.without_dossier": "ohne Akte",
    "ai_report.requests": "Anforderungen: {count}",
    "ai_report.requests_none": "Anforderungen: keine",
    "ai_report.running_none": "Laufend, noch nicht aufbereitet: keine",
    "ai_report.running_one": "Laufend, noch nicht aufbereitet: 1 Akte, {size} KB Text",
    "ai_report.running": "Laufend, noch nicht aufbereitet: {count} Akten, {size} KB Text",
    "ai_report.refill_none": "Nachzufüllen: keine",
    "ai_report.refill_one": "Nachzufüllen: 1 Akte",
    "ai_report.refill": "Nachzufüllen: {count} Akten",
    "ai_report.legacy": "Altbestand: {filled} befüllt, {open} offen; {forecast}",
    "ai_report.abandoned": "Aufgegebene Akten:",
    "ai_report.abandoned_none": "Aufgegebene Akten: keine",
    "ai_report.forecast.nothing_open": "nichts offen",
    "ai_report.forecast.paused": "ruht (ai.legacy_prepare ist aus)",
    "ai_report.forecast.unknown": (
        "fertig in etwa: nicht abzuschätzen (keine Erstbefüllung in {days} Tagen)"
    ),
    "ai_report.forecast.day": "fertig in etwa {days} Tag",
    "ai_report.forecast.days": "fertig in etwa {days} Tagen",
    # --- KI: Absage des Anschlusses vor dem Start ---------------------------------------------
    "ai.wait": "wartet ({reason})",
    "ai.wait_until": "wartet bis {time} ({reason})",
    "ai.quota_faulty": "Kontingentrechner gestört ({error})",
    # --- KI: Klassen und Arbeitsschritte in Alltagsdeutsch ------------------------------------
    "ai.category.request": "Anforderung",
    "ai.category.maintenance": "Pflege",
    "ai.category.legacy": "Altbestand",
    "ai.step.initial_fill": "Erstbefüllung",
    "ai.step.update": "Fortschreibung",
    "ai.step.refill": "Nachfüllen",
    "ai.step.key_facts": "Grundangaben",
    "ai.step.documents": "Stichwörter und Angaben",
    "ai.step.parties": "Beteiligte",
    "ai.step.calibration": "Kalibrierung",
    "ai.forecast_nothing": "nichts offen",
    "ai.forecast_unknown": (
        "fertig in etwa: nicht abzuschätzen (keine Erstbefüllung in {days} Tagen)"
    ),
    "ai.forecast_day": "fertig in etwa 1 Tag",
    "ai.forecast_days": "fertig in etwa {days} Tagen",
    # --- KI: Seite „KI-Kontingent“ (Kern-Teil) und ihre Karte auf der Startseite --------------
    "web.ai.title": "KI-Kontingent",
    "web.ai.manifest": "Füllstand, laufende Arbeit, was wartet, Altbestand",
    "web.ai.subline": "Was die KI des Scan-Rechners verbraucht und was als Nächstes ansteht",
    "web.ai.condition_ok": "Der KI-Prozess läuft.",
    "web.ai.condition_running_not": "Der KI-Prozess läuft nicht — es wird nichts aufbereitet.",
    "web.ai.without_connector": "KI abgeschaltet: kein KI-Anschluss eingestellt (ai.connector).",
    "web.ai.running": "Läuft gerade",
    "web.ai.running_none": "Gerade läuft keine KI-Sitzung.",
    "web.ai.session": "{dossier} · {category} · {type}",
    "web.ai.since": "seit {time}",
    "web.ai.naechstes": "Als Nächstes",
    "web.ai.requests": "Anforderungen",
    "web.ai.open": "{count} offen",
    "web.ai.size": "{kb} KB",
    "web.ai.wait": "wartet: {reason}",
    "web.ai.wait_until": "wartet bis {time}: {reason}",
    "web.ai.maintenance": "Pflege",
    "web.ai.parties": "{count} Beteiligte nachzuholen",
    "web.ai.initial_fill_wait": "Altbestand wartet: {reason}",
    "web.ai.initial_fill_wait_until": "Altbestand wartet bis {time}: {reason}",
    "web.ai.legacy": "Altbestand",
    "web.ai.legacy_rests": (
        "Der Altbestand ruht, soweit er noch nie aufbereitet wurde; diese Akten werden nicht von "
        "selbst aufbereitet (ai.legacy_prepare ist aus)."
    ),
    "web.ai.legacy_state": "{filled} befüllt, {open} offen; {forecast}",
    "web.ai.connector": "KI-Anschluss: {name}",
    "web.ai.fusszeile": (
        "Oben der Stand des Scan-Rechners, darunter die Anzeige des KI-Anschlusses. "
        "Neu geschrieben, sobald sich etwas ändert."
    ),
    # --- KI: Text der Störungen aus den Notbremsen (nennt Akten beim Namen) ------------------
    "circuit_breaker.halted": "{dossier}: {reason}",
    "circuit_breaker.ai_from": "drei Akten hintereinander gescheitert: {dossiers}",
    # --- KI: Kasten „Aus den Notizen übernommen“ der Grundangaben -----------------------------
    "key_facts.adopt": "{thing} — {source}",
    "key_facts.widerrufen": "Widerrufen: {thing} — {source}",
    "key_facts.source_change": "{who}, {time}",
    "key_facts.source_day_note": "Notiz vom {date}",
    "key_facts.source_note": "Notiz",
    # --- Nebenblätter der Akte: Inventar, Bearbeitungszeile, Protokolle und Bilder -----------
    # Vorgaben der Liste, wenn `features.sidecar.*` leer ist
    "side_sheets.sidecar.title": "Protokolle & Bilder",
    "side_sheets.sidecar.name_logs": "Protokolle",
    "side_sheets.sidecar.name_images": "Bilder",
    "side_sheets.sidecar.name_identifier": "Kennung",
    # Absender der Einträge im Meldungsfenster, wenn `features.notices.sender` leer ist
    "feedback.sender": "Scan-Rechner",
    "side_sheets.inventory.hint": (
        "> [!note] Vom Skript gesetzt: je Ordner die Zahl der Dateien, Serien als Zahl. Gezeigt "
        "werden nur die zwei obersten Ordnerebenen, tiefere Ordner sind dort mitgezählt. Alle "
        "einzelnen Dokumente mit Stichwörtern stehen im [[_Document_Index]]."
    ),
    "side_sheets.inventory.total": "Gesamt: {files} einzeln · {series}",
    "side_sheets.inventory.subfolders": "(inkl. Unterordner)",
    "side_sheets.file": "{count} Datei",
    "side_sheets.files": "{count} Dateien",
    "side_sheets.series": "{count} Serie mit {files}",
    "side_sheets.series_list": "{count} Serien mit {files}",
    "side_sheets.not_readable": "### Nicht lesbar ({count})",
    "side_sheets.not_readable.error": "ließ sich nicht lesen",
    "side_sheets.not_readable.timeout": "hat zweimal zu lange gebraucht",
    "side_sheets.not_readable.crashed": "hat das Einlesen zweimal abstürzen lassen",
    "side_sheets.new_save": (
        "Bitte am Arbeitsplatz von Hand öffnen und neu speichern, danach wird sie wieder gelesen."
    ),
    "side_sheets.edit.not_possible": "Nicht möglich:",
    "side_sheets.edit.papers": (
        "Unterlagen vom {papers_from:%d.%m.} am {at:%d.%m.} zweimal nicht eingearbeitet"
    ),
    "side_sheets.edit.dossier": "Akte am {at:%d.%m.} zweimal nicht aufbereitet",
    "side_sheets.edit.timeout": "die KI hat zu lange gebraucht.",
    "side_sheets.edit.error": "die KI-Sitzung ist mit einem Fehler abgebrochen.",
    "side_sheets.edit.crashed": "die KI-Sitzung ist abgestürzt.",
    "side_sheets.errors.one": (
        "Nicht ausgewertet: 1 Dokument oder Notiz. Die Auswertung dieser Akte ist zweimal "
        "gescheitert ({at:%d.%m.%Y}, {reason}) und ruht deshalb. Stichwörter und Angaben daraus "
        "fehlen. Bitte einmal einen neuen Tiefenscan anfordern. Kommt diese Zeile danach wieder, "
        "bitte den Administrator informieren."
    ),
    "side_sheets.errors.many": (
        "Nicht ausgewertet: {count} Dokumente oder Notizen. Die Auswertung dieser Akte ist zweimal "
        "gescheitert ({at:%d.%m.%Y}, {reason}) und ruht deshalb. Stichwörter und Angaben daraus "
        "fehlen. Bitte einmal einen neuen Tiefenscan anfordern. Kommt diese Zeile danach wieder, "
        "bitte den Administrator informieren."
    ),
    "side_sheets.sidecar.hint": (
        "> [!note] Automatisch beim Ingest erzeugt — **nicht von Hand bearbeiten** (wird bei "
        "jedem Lauf überschrieben). Reine Existenz-Liste (welche Dateien da sind), kein Inhalt."
    ),
    "side_sheets.sidecar.state": "Stand: {time}",
    "side_sheets.sidecar.empty": "Keine {logs} oder {images} mehr im Vorgang.",
    "side_sheets.sidecar.date": "(Datum {date})",
    "side_sheets.sidecar.without": "(ohne {name})",
    # --- Dokumentindex der Akte `_Document_Index.md` -------------------------------------------
    "document_index.title": "Dokumentindex — {title}",
    "document_index.hint": (
        "> [!note] Automatisch beim Ingest erzeugt — **nicht von Hand bearbeiten** (wird bei "
        "jedem Lauf neu geschrieben). Je Zeile: Name — Typ · Datum · Phase · Stichwörter."
    ),
    "document_index.state": "Stand: {time}",
    "document_index.figure.files": "Dateien: {count}",
    "document_index.figure.series_list": "Serien: {count}",
    "document_index.figure.with": "mit Stichwörtern: {count}",
    "document_index.figure.ai_without": "von der KI ohne Stichwörter: {count}",
    "document_index.figure.open": "noch ohne Stichwörter: {count}",
    "document_index.figure.without_facts": (
        "von der KI ohne Angaben (z. B. Art, Datum, Beteiligte, Beträge): {count}"
    ),
    "document_index.figure.without_text": "ohne Text: {count}",
    "document_index.stem_folder": "(Stammordner)",
    "document_index.without_text": "ohne Text",
    "document_index.without_keywords": "ohne Stichwörter",
    "document_index.group": "{count} Dateien ohne Text (.{extension}): {names}",
    "document_index.group_more": "{names} u. a.",
    "document_index.series": "Serie: {pattern}",
    "document_index.file": "{count} Datei",
    "document_index.files": "{count} Dateien",
    # --- KI: Seite `_Parties.md` ----------------------------------------------------------
    "parties.title": "Beteiligte — {case}",
    "parties.contradictions": "Widersprüche",
    "parties.without_role": "Ohne Rolle",
    # --- KI: Kalibrierung (Ausgabe am Scan-Rechner) ------------------------------------------
    "calibration.without_manifest": "Zu diesem Vorgang gibt es keine Karte — erst einlesen. Die KI "
    "wurde nicht gefragt.",
    "calibration.trigger": "Kalibrierung am Vorgang {case}",
    "calibration.unknown_list": "unbekannte Liste",
    "calibration.none_term_list": "keine Begriffsliste, die die Kalibrierung ergänzt",
    "calibration.unreadable": "Zeile nicht lesbar",
    "calibration.other_form": "Zeile nicht in der verlangten Form; bei Bedarf von Hand eintragen",
    "calibration.several_terms": "mehrere Begriffe in einer Zeile (Komma oder Semikolon)",
    "calibration.empty": "leer",
    "calibration.too_short": "zu kurz (unter {minimum} Zeichen)",
    "calibration.duplicate": "steht schon in der Liste",
    # --- Nacht-Abgleich: Satz je Prüfung und Zusätze der Treffer ------------------------------
    "reconcile.sentence.folder_without_dossier": (
        "Zum Ordner {folder} gibt es keine Akte — die Suche findet diesen Vorgang nicht."
    ),
    "reconcile.sentence.two_dossiers": (
        "Zum Ordner {folder} gibt es zwei Akten ({dossiers}) — Notizen können in der falschen "
        "stehen, die Übersicht zeigt nur eine."
    ),
    "reconcile.sentence.dossier_without_folder": (
        "Die Akte {dossier} hat keinen Ordner mehr auf dem Server — sie zeigt den zuletzt "
        "eingelesenen Stand."
    ),
    "reconcile.sentence.remark_trotz_folder": (
        "Die Akte {dossier} steht als ausgeschlossen, der Ordner ist aber da und nicht gesperrt — "
        "ihr Inhalt fehlt im Gedächtnis."
    ),
    "reconcile.sentence.deviates": (
        "Die Akte {dossier} nennt eine andere Nummer oder einen anderen Ordner als den auf dem "
        "Server — die Suche nach der richtigen Nummer kann sie verfehlen."
    ),
    "reconcile.sentence.locked_with_content": (
        "Aus dem gesperrten Ordner {folder} stehen Inhalte im Gedächtnis und sind durchsuchbar."
    ),
    "reconcile.sentence.without_number": (
        "Der Ordner {folder} passt nicht zur Namensregel — er wird nicht eingelesen."
    ),
    "reconcile.sentence.number_multiple": (
        "Zur Nummer {num} gibt es {count} Ordner — eine Anforderung dieser Nummer ist nicht "
        "eindeutig."
    ),
    "reconcile.sentence.key_unreadable": (
        "Die Akte {dossier} hat keinen lesbaren Schlüssel — sie kann keinem Ordner zugeordnet "
        "werden, es droht eine zweite Akte."
    ),
    "reconcile.sentence.error_notice_without_folder": (
        "Die Fehlermeldung zu {folder} steht noch, den Ordner gibt es nicht mehr — sie kann weg."
    ),
    "reconcile.sentence.folder_time_impossible": (
        "Der Ordner {folder} trägt ein unmögliches Datum — das Einlesen kann daran ganz scheitern."
    ),
    "reconcile.sentence.row_without_text": (
        "In der Akte {dossier} ist die Dokumentreihe {row} nur gezählt, nicht gelesen — bei "
        "Plänen und Bildern gewollt, bei Briefen fehlt ihr Text in der Suche."
    ),
    "reconcile.sentence.two_bereiche": (
        "Den Ordner {folder} gibt es in zwei Bereichen ({types}) — er wird bei jeder Runde "
        "unnötig gelesen."
    ),
    "reconcile.sentence.archive_duplicate": (
        "In der Akte {dossier} kann ein Dokument aus {archive} den Text eines anderen zeigen."
    ),
    "reconcile.sentence.archive_unreadable": (
        "Der Inhalt von {archive} fehlt in der Akte {dossier} — das Archiv war beim Einlesen nicht "
        "lesbar."
    ),
    "reconcile.sentence.free_folder_without_folder": (
        "Zu den Inhalten von {dossier} im Gedächtnis gibt es auf dem Server keinen freigegebenen "
        "Ordner mehr — sie sind weiter durchsuchbar."
    ),
    "reconcile.extra.rename_from": "wohl umbenannt aus {dossier}",
    "reconcile.extra.renamed_to": "wohl umbenannt in {folder}",
    "reconcile.extra.large_small": "gleich bis auf Groß/Klein: {folder}",
    "reconcile.extra.number": "Nummer der Akte {dossier}, laut Ordner {folder}",
    "reconcile.extra.folder": "Ordner der Akte {dossier}, laut Server {folder}",
    "reconcile.extra.name": "Name der Akte {dossier}, laut Ordner {folder}",
    "reconcile.extra.excluded": "ausgeschlossen am {date}",
    "reconcile.extra.folder_delete": "Ordner gelöscht am {date}",
    "reconcile.extra.key_missing": "Schlüssel fehlt",
    "reconcile.extra.key_unreadable": "unlesbar ({reason})",
    "reconcile.extra.row": "{folder} › {pattern}",
    # --- Nacht-Abgleich: „Beheben“ je Prüfung (ohne Anbieter und Betreuer) --------------------
    "reconcile.fix.folder_without_dossier": (
        "Meist ist der Ordner neu oder wurde umbenannt. Die KI am Scan-Rechner prüft vor Ort, "
        "ob eine alte Akte zu ihm gehört, und lässt den Ordner nach Rückfrage neu einlesen."
    ),
    "reconcile.fix.two_dossiers": (
        "Die KI am Scan-Rechner führt die beiden Akten vor Ort nach Rückfrage zu einer zusammen; "
        "die Notizen beider Akten bleiben erhalten."
    ),
    "reconcile.fix.dossier_without_folder": (
        "Ein Mitarbeiter sagt, ob der Ordner gelöscht oder verschoben wurde. Die KI am "
        "Scan-Rechner verbindet die Akte dann vor Ort mit dem neuen Ordner oder legt sie nach "
        "Rückfrage still."
    ),
    "reconcile.fix.remark_trotz_folder": (
        "Die KI am Scan-Rechner hebt den Vermerk vor Ort nach Rückfrage auf; beim nächsten "
        "Einlesen kommt der Inhalt des Ordners in die Akte."
    ),
    "reconcile.fix.deviates": (
        "Die KI am Scan-Rechner gleicht Nummer und Ordner der Akte vor Ort nach Rückfrage an den "
        "Ordner auf dem Server an."
    ),
    "reconcile.fix.locked_with_content": (
        "Die KI am Scan-Rechner entfernt die Inhalte des gesperrten Ordners vor Ort nach "
        "Rückfrage aus dem Gedächtnis. Ist der Ordner nur versehentlich gesperrt, wird "
        "stattdessen die Sperre aufgehoben."
    ),
    "reconcile.fix.without_number": (
        "Ein Mitarbeiter benennt den Ordner auf dem Server so um, dass er mit der Vorgangsnummer "
        "beginnt; danach wird er beim nächsten Einlesen erfasst. Die KI nennt auf Nachfrage die "
        "passende Schreibweise."
    ),
    "reconcile.fix.number_multiple": (
        "Ein Mitarbeiter prüft, ob die Ordner wirklich zum selben Vorgang gehören, und legt sie "
        "zusammen oder gibt einem die richtige Nummer. Die KI zeigt auf Nachfrage, was in den "
        "Ordnern liegt."
    ),
    "reconcile.fix.key_unreadable": (
        "Das geht an den Administrator: der Schlüssel der Akte muss von Hand wiederhergestellt "
        "werden, bevor beim Einlesen eine zweite Akte entsteht."
    ),
    "reconcile.fix.error_notice_without_folder": (
        "Die KI am Scan-Rechner entfernt die alte Fehlermeldung vor Ort nach Rückfrage."
    ),
    "reconcile.fix.folder_time_impossible": (
        "Ein Mitarbeiter legt im Ordner auf dem Server eine Datei ab und löscht sie wieder; dann "
        "trägt der Ordner das heutige Datum. Hilft das nicht, geht es an den Administrator."
    ),
    "reconcile.fix.row_without_text": (
        "Bei Plänen und Bildern ist nichts zu tun. Fehlen Briefe in der Suche, sagt ein "
        "Mitarbeiter der KI Bescheid; die KI lässt die Reihe nach Rückfrage ganz lesen."
    ),
    "reconcile.fix.two_bereiche": (
        "Ein Mitarbeiter prüft, in welchen Bereich der Ordner gehört, und benennt den anderen um "
        "oder räumt ihn weg."
    ),
    "reconcile.fix.archive_duplicate": (
        "Das geht an den Administrator: das Archiv muss neu eingelesen werden. Bis dahin vor "
        "einem Zitat aus diesem Archiv das Original öffnen."
    ),
    "reconcile.fix.archive_unreadable": (
        "Ein Mitarbeiter prüft, ob das Archiv auf dem Server beschädigt oder mit Kennwort "
        "geschützt ist, und legt eine lesbare Fassung ab; beim nächsten Einlesen kommt ihr "
        "Inhalt in die Akte."
    ),
    "reconcile.fix.free_folder_without_folder": (
        "Die KI am Scan-Rechner prüft vor Ort, ob der Ordner gesperrt oder entfernt ist, und "
        "nimmt die Inhalte nach Rückfrage aus dem Gedächtnis. Ist der Ordner nur versehentlich "
        "gesperrt, wird stattdessen die Sperre aufgehoben."
    ),
    # --- Nacht-Abgleich: Bericht `Reconcile_<date>.md` ---------------------------------------
    "reconcile.report.title": "Abgleich {date}",
    "reconcile.report.begin": "Beginn: {time}",
    "reconcile.report.end": "Ende: {time}",
    "reconcile.report.duration_server": "Dauer Server-Ordner: {seconds} s",
    "reconcile.report.duration_dossiers": "Dauer Akten: {seconds} s",
    "reconcile.report.folder": "Ordner: {count}",
    "reconcile.report.dossiers": "Akten: {count}",
    "reconcile.report.dossier_selection": "Akten: {count} von {all} (Auswahl)",
    "reconcile.report.not_check": "nicht geprüft: {what}",
    "reconcile.report.not_check_type": "{type} ({reason})",
    "reconcile.report.nothing": "—",
    "reconcile.report.ledger": "Liste der gescheiterten Vorgänge",
    "reconcile.report.unreadable": "Sammelordner unlesbar: {type} {rel_path}",
    "reconcile.report.check": "{text} (vbkb check)",
    "reconcile.report.failed": ("Prüfung {identifiers} an {type} {name} fehlgeschlagen ({reason})"),
    "reconcile.report.dossier_folder": "Akten-Ordner nicht lesbar: {folder} ({reason})",
    "reconcile.report.manifests": "Karten der Einheiten nicht lesbar ({reason})",
    "reconcile.report.overall_check": "Prüfung nicht möglich ({reason})",
    "reconcile.report.important": "Wichtig",
    "reconcile.report.hints": "Hinweise",
    "reconcile.report.fix": "Beheben: {text}",
    "reconcile.report.since": "seit {date}",
    "reconcile.report.summary": "Zusammenfassung",
    "reconcile.report.count": "{identifier}: {count} (neu {new})",
    "reconcile.report.none_findings": "keine Befunde",
    # --- Startseite: Teil „Nachtlauf“ ---------------------------------------------------------
    "web.night_run.all": "Alle",
    "web.night_run.title": "Nachtlauf",
    "web.night_run.none_report": "Nachtlauf: noch kein Bericht",
    "web.night_run.none_findings": "Nachtlauf: keine Befunde",
    "web.night_run.outage": (
        "Nachtlauf seit {date} nicht mehr gelaufen — die Befunde sind von diesem Tag"
    ),
    "web.night_run.report_date": "Bericht vom {time}",
    "web.night_run.folder": "Ordner: {count}",
    "web.night_run.dossiers": "Akten: {count}",
    "web.night_run.dossier_selection": "Akten: {count} von {all} (Auswahl)",
    "web.night_run.not_check": "nicht geprüft: {what} ({reason})",
    "web.night_run.effect": "Auswirkung",
    "web.night_run.only_important": "wichtig",
    "web.night_run.only_hint": "Hinweis",
    "web.night_run.all_findings": "alle",
    "web.night_run.new_since": "neu seit",
    "web.night_run.back_set": "Zurücksetzen",
    "web.night_run.none_selection": "Keine Befunde für diese Auswahl",
    "web.night_run.important": "Wichtig",
    "web.night_run.hints": "Hinweise",
    "web.night_run.group": "{identifier} · {count}",
    "web.night_run.group_new": "{identifier} · {count} · {new} neu",
    "web.night_run.new": "neu",
    "web.night_run.date": "{d}.{m}.{y}",
    "web.night_run.since": "seit {date} ({duration})",
    "web.night_run.since_today": "seit heute",
    "web.night_run.since_a_day": "seit 1 Tag",
    "web.night_run.since_days": "seit {count} Tagen",
    "web.night_run.older_a": "1 älterer Befund (seit über {days} Tagen)",
    "web.night_run.older_more": "{count} ältere Befunde (seit über {days} Tagen)",
    # --- Doku im Gedächtnis ------------------------------------------------------------------
    "docs.missing": (
        "Die Doku fehlt im Programm: {source} — das Paket ist unvollständig, bitte neu ausliefern."
    ),
    "docs.memory_missing": "Das Gedächtnis ist nicht erreichbar: {memory} — Doku nicht abgelegt.",
    # --- Befehle: Befehlsliste (`vbkb`, `vbkb --help`) -------------------------------------------
    "cli.list.header": "Aufruf: vbkb <befehl> [arguments]\n\nBefehle:",
    "cli.list.addons": "Befehle der Pakete:",
    "cli.run.help": (
        "Einlesen von Hand: --case <Nr> genau diesen Vorgang, --sweep alle, --poll die neuen, "
        "geänderten und aktiven."
    ),
    "cli.service.help": "Dauerbetrieb: Runde um Runde einlesen, bis der Prozess endet.",
    "cli.ai_run.help": (
        "KI-Prozess: Runde um Runde die Akten aufbereiten; --once eine Runde, --quota-report den "
        "Stand, --ai-reenable die abgeschaltete KI wieder an."
    ),
    "cli.reconcile.help": (
        "Nacht-Abgleich: Server-Ordner gegen Akten und `vbkb check`, Bericht schreiben."
    ),
    "cli.check.help": "Anpassung, Pakete, KI-Anschluss, Programme und Orte prüfen; ändert nichts.",
    "cli.set.help": (
        'Einen Wert der Anpassung setzen: <schlüssel> <wert> --reason "…"; danach prüfen.'
    ),
    "cli.value.help": "Einen Wert der Anpassung ausgeben, genau eine Zeile.",
    "cli.wake_times.help": (
        "Weckzeiten des Energiesparmodus je Wochentag ausgeben (für die Einrichtung)."
    ),
    "cli.config_reference.help": (
        "Den Beipackzettel der Anpassung neu erzeugen (nach einer Änderung am Programm)."
    ),
    "cli.test_mail.help": "Probemail der Störmeldung an alle Empfänger, auch wenn sie aus ist.",
    "cli.calibration.help": (
        "Begriffe für die Begriffslisten von der KI vorschlagen lassen: --case <Nr>, --dry nur "
        "zeigen."
    ),
    "cli.docs.help": (
        "Die Doku des Programms ins Gedächtnis legen (Einrichtung und Paket-Update)."
    ),
    "cli.unknown_command": "Unbekannter Befehl: {name}",
    "cli.addon_commands_unknown": "Befehle der Pakete nicht bekannt: {reason}",
    # --- Befehle: Ausgaben -----------------------------------------------------------------------
    "cli.severity.hint": "Hinweis",
    "cli.severity.warning": "Warnung",
    "cli.severity.fault": "Störung",
    "cli.check.ok": "in Ordnung — {config}",
    "cli.check.count": "{count} Meldung(en) — {config}",
    "cli.set.nothing_written": "nichts geschrieben: {reason}",
    "cli.set.value_file_unreadable": "Wertdatei nicht lesbar: {file} ({error})",
    "cli.set.done": "gesetzt: {setting} = {value}",
    "cli.set.setup_again": ("Jetzt die Einrichtung erneut starten, sonst weckt der alte Plan."),
    "cli.set.unchanged": "unverändert: {setting} ist schon {value}",
    "cli.value.not_in_registry": "vbkb value: nicht im Register der Anpassung: {setting}",
    "cli.wake_times.continuous": (
        "Kein Wecken: Dauerbetrieb (in times.rest_days stehen nicht alle sieben Wochentage)."
    ),
    "cli.wake_times.never": (
        "Kein Wecken: times.wake_every_h, times.wake_free_day_every_h und "
        "times.wake_night_every_h ergeben keine Weckzeit (0 = nie wecken)."
    ),
    "cli.config_reference.written": "Beipackzettel geschrieben: {location}",
    "cli.config_reference.not_written": "Beipackzettel nicht geschrieben: {folder} ({reason})",
    "cli.config_reference.not_loaded": "Beipackzettel eines Pakets nicht geschrieben: {reason}",
    "cli.test_mail.sent": "Probemail verschickt an {recipient}",
    "cli.test_mail.not_sent": "Probemail nicht verschickt: {reason}",
    "cli.docs.stored": "Doku abgelegt: {target}",
    # --- Commands: `vbkb ai-agent` ---
    "cli.ai_agent.help": (
        "KI-Agenten wählen, der die Akten füllt, dann seine eigenen Einrichtungsfragen beantworten."
    ),
    "cli.ai_agent.list": "KI-Agenten:",
    "cli.ai_agent.entry": "  {number}. {name} — {label}",
    "cli.ai_agent.unavailable": "  {number}. {name}: nicht verfügbar ({reason})",
    "cli.ai_agent.current": "Eingestellter KI-Agent: {name}",
    "cli.ai_agent.ask": "Welcher KI-Agent füllt die Akten?",
    "cli.ai_agent.invalid": "Bitte geben Sie einen davon ein: {names}.",
    "cli.ai_agent.written": "Gespeichert: {values}",
    "cli.ai_agent.unchanged": "KI-Agent unverändert.",
    "cli.ai_agent.nothing_written": "Nichts geschrieben: {reason}",
    "cli.calibration.ai_off": (
        "KI abgeschaltet (ai.connector leer oder nicht ladbar) — keine Kalibrierung."
    ),
    "cli.calibration.failed": "Kalibrierung nicht gelungen: {error}",
    "cli.calibration.valid": "gültig: {items}: {term}",
    "cli.calibration.reject": "abgelehnt: {items}: {term} — {reason}",
    "cli.calibration.dry": "trocken: nichts eingetragen",
    "cli.calibration.added": "eingetragen: {count} Begriff(e) unter {place}",
    "cli.calibration.several_folders": (
        "Zu {search} gibt es mehrere Ordner: {names} — bitte genauer angeben."
    ),
    # --- Befehle: Weg zurück, wenn die Anpassung am üblichen Ort fehlt ------------------------
    "cli.config_missing.call": (
        "das Zurücksetzen des Einrichtungswegs (Schalter -Reset Config, "
        "Konfigurationsordner {configuration})"
    ),
    "cli.config_missing.folder_there": (
        "Die Anpassung fehlt: {config}. Der Konfigurationsordner {configuration} ist da, nur "
        "darin fehlt {inside} (gelöscht oder verschoben?). Liegt sie noch woanders, nach "
        "Rückfrage beim Administrator zurücklegen. Sonst mit Ja des Administrators den "
        "ausgelieferten Stand zurückholen: {call} — fehlt dort auch die Einrichtung, -MachineType "
        "scan anhängen. Der vorhandene Ordner wird dabei umbenannt, nicht gelöscht. "
        "Danach die Einrichtung neu laufen lassen."
    ),
    "cli.config_missing.folder_missing": (
        "Die Anpassung fehlt: {config}, der Konfigurationsordner {configuration} fehlt ganz. "
        "Meist ist er nur umbenannt oder verschoben: im Arbeitsordner {work_dir} nach {name}* "
        "sehen. Ein Ordner mit fremdem Anhang (etwa -weg, -alt) ist meist der verlorene: in "
        "{name} zurückbenennen — mehr ist nicht nötig, danach nicht zusätzlich zurücksetzen. "
        "Ein Ordner {name}.<Datum> ist die Sicherung eines früheren Zurücksetzens: dem "
        "Administrator das Datum nennen, nicht von selbst zurückbenennen. Nur wenn kein "
        "brauchbarer Ordner da ist, mit Ja des Administrators den ausgelieferten Stand "
        "zurückholen: {call} mit -MachineType scan. Danach die Einrichtung neu "
        "laufen lassen."
    ),
    # --- Zeiten ----------------------------------------------------------------------------------
    "weekday.0": "Montag",
    "weekday.1": "Dienstag",
    "weekday.2": "Mittwoch",
    "weekday.3": "Donnerstag",
    "weekday.4": "Freitag",
    "weekday.5": "Samstag",
    "weekday.6": "Sonntag",
    "weekday_short.0": "Mo",
    "weekday_short.1": "Di",
    "weekday_short.2": "Mi",
    "weekday_short.3": "Do",
    "weekday_short.4": "Fr",
    "weekday_short.5": "Sa",
    "weekday_short.6": "So",
    "time.day": "{weekday}, {time.day}.{time.month}., {time:%H:%M}",
    "time.clock": "{day} Uhr",
    "time.period_same_day": "{begin} – {end:%H:%M} Uhr",
    "time.period": "{begin} – {end} Uhr",
    "time.date_time": "{time:%d.%m.%Y %H:%M}",
    "time.date": "{time:%d.%m.%Y}",
    "time.month": "{time:%m.%Y}",
    # --- Zahlen ----------------------------------------------------------------------------------
    "number.decimal_mark": ",",
    # --- Beipackzettel: Kopf, Arten und Grenzen ------------------------------------------------
    "config_reference.header_core": (
        "Alle Einstellungen der Anpassung mit Vorgabe und Erklärung, aus dem Register erzeugt; "
        "nicht von Hand ändern. In die Anpassung kommt nur, was von der Vorgabe abweicht. `base` "
        "nennt die Datei mit den Werten der ganzen Firma (ein Name ohne Pfad liegt neben der "
        "Anpassung); gelernte Begriffe stehen unter `supplement` und werden hinten an ihre Liste "
        "gehängt."
    ),
    "config_reference.header_addon": (
        "Einstellungen des Pakets {name} mit Vorgabe und Erklärung, aus seinem Register erzeugt; "
        "nicht von Hand ändern. Sie stehen in der Anpassung in ihrem eigenen Abschnitt und wirken "
        "nur, wenn das Paket eingeschaltet ist."
    ),
    "config_reference.type.text": "Text",
    "config_reference.type.path": "Pfad (Umgebungsvariablen wie %NAME% werden aufgelöst)",
    "config_reference.type.figure": "ganze Zahl",
    "config_reference.type.decimal": "Zahl",
    "config_reference.type.switch": "Schalter (true oder false)",
    "config_reference.type.list": "Liste von Texten",
    "config_reference.type.pattern": "regulärer Ausdruck (leer = keiner)",
    "config_reference.type.selection": "Auswahl",
    "config_reference.type.object": "Liste von Objekten",
    "config_reference.type.figure_list": "Liste ganzer Zahlen",
    "config_reference.type.data_list": "Liste von Tagen (JJJJ-MM-TT)",
    "config_reference.type.date_patterns": "Liste regulärer Ausdrücke für ein Datum",
    "config_reference.allowed": "erlaubt: {words}",
    "config_reference.fields_under": "Felder unter {place}",
    "config_reference.from_to": "von {smallest:g} bis {largest:g}",
    "config_reference.at_least": "mindestens {smallest:g}",
    "config_reference.at_most": "höchstens {largest:g}",
    "config_reference.or_also": "{limits} oder {values}",
    "config_reference.with_default": "{type}, Vorgabe {value}",
    "config_reference.overview.title": "Konfiguration",
    "config_reference.overview.intro": (
        "Alle Einstellungen mit Vorgabe und Erklärung: zuerst der Kern, dann die Felder der "
        "Objektlisten, dann jedes Zusatzmodul. Von `vbkb config-reference` aus dem Programm "
        "erzeugt; nicht von Hand ändern. In die Anpassung einer Firma kommt nur, was von der "
        'Vorgabe abweicht. Einen Wert setzen Sie mit `vbkb set <key> <value> --reason "…"`, '
        "anzeigen mit `vbkb value <key>`. Dasselbe als JSON: `vbkb/config/config_reference.json` "
        "(Linux: `config_reference_linux.json`) und `config_reference.json` im Ordner jedes "
        "Zusatzmoduls."
    ),
    "config_reference.overview.core": "Kern",
    "config_reference.overview.parts": "Felder der Objektlisten",
    "config_reference.overview.addon": "Zusatzmodul `{name}`",
    "config_reference.overview.addon_note": (
        "Seine Einstellungen stehen in der Anpassung in einem eigenen Abschnitt und wirken nur, "
        "wenn es eingeschaltet ist."
    ),
    "config_reference.overview.key": "Schlüssel",
    "config_reference.overview.field": "Feld",
    "config_reference.overview.default": "Vorgabe",
    "config_reference.overview.explanation": "Erklärung",
    "config_reference.overview.per_system": "Windows: {windows}<br>Linux: {linux}",
    "config_reference.customization.title": "Anpassung dieser Installation",
    "config_reference.customization.intro": (
        "So ist diese Installation eingestellt. Der Scan-Rechner schreibt die Seite bei jedem "
        "Lauf neu, sobald sich die Anpassung ändert. Sie nennt die eingeschalteten "
        "Zusatzmodule und jede Einstellung, die von der Vorgabe abweicht; alle übrigen stehen "
        "auf ihrer Vorgabe (siehe Konfiguration). Einige Werte, zum Beispiel gesperrte Ordner, "
        "Absender- und Anmeldedaten, stehen nur auf dem Scan-Rechner und hier nur als gesetzt, "
        "ohne Wert."
    ),
    "config_reference.customization.addons": "Eingeschaltete Zusatzmodule",
    "config_reference.customization.no_addons": "Keine.",
    "config_reference.customization.settings": "Abweichend von der Vorgabe",
    "config_reference.customization.no_settings": (
        "Keine — alle Einstellungen stehen auf ihrer Vorgabe."
    ),
    "config_reference.customization.value": "Wert",
    "config_reference.customization.not_shown": "gesetzt, Wert nicht gezeigt",
    # --- Einstellungen: Erklärungen (Beipackzettel) ------------------------------------------
    "config.language": (
        "Sprache aller Anzeigen (Seiten, Mails, Befehle); eine Sprache je Installation."
    ),
    "config.company.name": (
        "Eigener Firmenname in Seiten und KI-Aufträgen, damit die KI den eigenen Briefkopf nicht "
        "für den Auftraggeber hält."
    ),
    "config.company.page_title": (
        "Überschrift der Startseite im Web-Ordner. Leer = der Text der eingestellten Sprache."
    ),
    "config.company.tag": (
        "Vorn in den Schlagwörtern aller erzeugten Dateien; zugleich Vorsilbe der Namen der "
        "Firmen-Skills."
    ),
    "config.machine.memory": "Wurzel des Gedächtnisses (Akten, Webseiten, Briefkasten); Pflicht.",
    "config.machine.volumes": (
        "Je Vorgangsart der Pfad ihrer Quelle auf diesem Rechner; nur die Art der Ordner ohne "
        "Vorgang darf mehrere haben."
    ),
    "config.machine.work_dir": (
        "Laufdaten (Karten, Texte, Sperren); lokal, nie im Gedächtnis, nie neben Programm oder "
        "Konfiguration; Pflicht."
    ),
    "config.machine.exchange": (
        "Briefkasten für Anforderungen und Lebenszeichen; leer = im Gedächtnis."
    ),
    "config.machine.log_folder": "Lokaler Ordner für Logbuch und Protokolle der Läufe; Pflicht.",
    "config.machine.log_max_mb": (
        "Ab dieser Größe wird eine Protokolldatei gewechselt und gepackt; 0 = nie."
    ),
    "config.machine.log_archive": (
        "Ablage der gewechselten Protokolle, wird nie gelöscht; leer = im Protokollordner."
    ),
    "config.machine.secrets_file": "Ort der Datei mit Passwörtern und Schlüsseln.",
    "config.machine.tesseract": "Programm für die Texterkennung gescannter Seiten.",
    "config.machine.tessdata": "Ordner der Sprachdaten der Texterkennung; leer = mitgeliefert.",
    "config.machine.pdftotext": "Programm, das Text aus PDFs zieht.",
    "config.machine.soffice": (
        "Programm für alte Word-Dateien; leer = diese bleiben eine benannte Lücke."
    ),
    "config.machine.tar": (
        "Programm zum Öffnen von Archiven (libarchive: unter Windows `tar.exe`, unter Linux "
        "`bsdtar`)."
    ),
    "config.machine.worker": "Gleichzeitige Leser beim Einlesen; 0 = alle Kerne.",
    "config.machine.worker_depth": "Gleichzeitige Leser beim Tiefenscan; 0 = wie beim Einlesen.",
    "config.storage.sources": (
        "Je Vorgangsart eine Quelle mit ihrer Namensregel; ohne Quelle nichts erfasst."
    ),
    "config.storage.blocklist": "Ordner, die nie eingelesen werden; Einträge macht nur ein Mensch.",
    "config.times.quiet_window_start": (
        "Stunde (0–23), ab der nachts gearbeitet wird. Im Energiesparmodus (alle sieben Tage "
        "Ruhetag) bestimmen die Stunden ohne eigene Zeit für den Altbestand auch die nächtlichen "
        "Weckzeiten. Führen Sie nach dem Ändern die Einrichtung erneut aus, sonst weckt der alte "
        "Plan."
    ),
    "config.times.quiet_window_end": (
        "Stunde (0–23), bis zu der nachts gearbeitet wird; gleich dem Beginn = kein nächtliches "
        "Fenster, nur Ruhetage und Feiertage. Im Energiesparmodus (alle sieben Tage Ruhetag) "
        "bestimmen die Stunden ohne eigene Zeit für den Altbestand auch die nächtlichen "
        "Weckzeiten. Führen Sie nach dem Ändern die Einrichtung erneut aus, sonst weckt der alte "
        "Plan."
    ),
    "config.times.rest_days": (
        "Wochentage, die ganztägig Ruhefenster sind (0 = Montag … 6 = Sonntag); alle sieben = "
        "Energiesparmodus. Führen Sie nach dem Ändern die Einrichtung erneut aus, sonst wird der "
        "Rechner nicht oder nach dem alten Plan geweckt."
    ),
    "config.times.holiday": "Tage (JJJJ-MM-TT), die wie Ruhetage ganztägig Ruhefenster sind.",
    "config.times.legacy_window_start": (
        "Stunde (0–23), ab der die KI den Altbestand aufbereitet; gleich dem Ende = keine eigene "
        "Zeit, dann gilt das Ruhefenster mit seinen Ruhetagen. Im Energiesparmodus (alle sieben "
        "Tage Ruhetag) bestimmen die Stunden einer eigenen Zeit auch die nächtlichen Weckzeiten. "
        "Führen Sie nach dem Ändern die Einrichtung erneut aus, sonst weckt der alte Plan."
    ),
    "config.times.legacy_window_end": (
        "Stunde (0–23), bis zu der die KI den Altbestand aufbereitet; gleich dem Beginn = keine "
        "eigene Zeit, dann gilt das Ruhefenster mit seinen Ruhetagen. Im Energiesparmodus (alle "
        "sieben Tage Ruhetag) bestimmen die Stunden einer eigenen Zeit auch die nächtlichen "
        "Weckzeiten. Führen Sie nach dem Ändern die Einrichtung erneut aus, sonst weckt der alte "
        "Plan."
    ),
    "config.times.legacy_rest_days": (
        "Freie Tage (0 = Montag … 6 = Sonntag). Hat der Altbestand eine eigene Zeit "
        "(`times.legacy_window_start` ungleich `times.legacy_window_end`), bereitet die KI ihn an "
        "diesen Tagen und an Feiertagen ganztägig auf; alle sieben = rund um die Uhr. Im "
        "Energiesparmodus gilt an diesen Wochentagen, nicht an Feiertagen, der Weckabstand "
        "`times.wake_free_day_every_h`, auch ohne eigene Zeit; führen Sie dort nach dem Ändern "
        "die Einrichtung erneut aus, sonst weckt der alte Plan."
    ),
    "config.times.tick_s": (
        "Sekunden zwischen zwei Runden des Dienstes, auch im Energiesparmodus; zugleich der "
        "Takt des Lebenszeichens (Gültigkeit 3 Takte, Ausfallalarm 6 Takte). Die Dienste der "
        "Pakete starten im eigenen Abstand `times.daemon_s`."
    ),
    "config.times.daemon_stuck_min": (
        "Minuten, die ein Dienst eines Pakets höchstens am Stück läuft; hält er seine Sperre "
        "länger, hängt er, und der Scan-Rechner meldet eine Störung."
    ),
    "config.times.daemon_s": (
        "Sekunden zwischen zwei Starts der Dienste der Pakete (etwa der Abruf von Fragen); gilt "
        "immer, unabhängig vom Abstand der Runden (`times.tick_s`)."
    ),
    "config.times.wake_every_h": (
        "An Arbeitstagen den Rechner alle so viele Stunden im Weckfenster wecken; 0 = dann nie "
        "wecken. Arbeitstage sind alle Tage außer den freien (`times.legacy_rest_days`). Wirkt nur "
        "im Energiesparmodus (alle sieben Tage Ruhetag). Führen Sie nach dem Ändern die "
        "Einrichtung erneut aus, sonst weckt der alte Plan."
    ),
    "config.times.wake_free_day_every_h": (
        "An freien Tagen (`times.legacy_rest_days`) den Rechner alle so viele Stunden im "
        "Weckfenster wecken; 0 = dann nie wecken. Feiertage zählen beim Wecken nicht als freie "
        "Tage. Wirkt nur im Energiesparmodus (alle sieben Tage Ruhetag). Führen Sie nach dem "
        "Ändern die Einrichtung erneut aus, sonst weckt der alte Plan."
    ),
    "config.times.wake_night_every_h": (
        "Nachts den Rechner alle so viele Stunden wecken, an allen Tagen; 0 = nachts nie wecken. "
        "Nacht ist die eigene Zeit für den Altbestand (`times.legacy_window_start` bis "
        "`times.legacy_window_end`), ohne eigene Zeit das Ruhefenster; gezählt wird ab dem Beginn. "
        "Wirkt nur im Energiesparmodus (alle sieben Tage Ruhetag). Führen Sie nach dem Ändern, "
        "auch dieser Stunden, die Einrichtung erneut aus, sonst weckt der alte Plan."
    ),
    "config.times.wake_window_start": (
        "Stunde der ersten Weckzeit im Weckfenster, an Arbeitstagen und freien Tagen. Wirkt nur im "
        "Energiesparmodus (alle sieben Tage Ruhetag). Führen Sie nach dem Ändern die Einrichtung "
        "erneut aus, sonst weckt der alte Plan."
    ),
    "config.times.wake_window_end": (
        "Stunde, vor der im Weckfenster zuletzt geweckt wird; gleich dem Beginn = rund um die Uhr. "
        "Geht das Weckfenster über Mitternacht, zählen die Stunden danach zum Tag des Beginns. "
        "Wirkt nur im Energiesparmodus (alle sieben Tage Ruhetag). Führen Sie nach dem Ändern die "
        "Einrichtung erneut aus, sonst weckt der alte Plan."
    ),
    "config.times.afterglow_min": (
        "Minuten, die der Rechner nach dem Ende eines Versuchs eines Pakets noch wach bleibt, "
        "etwa für Rückfragen. Wirkt nur im Energiesparmodus (alle sieben Tage Ruhetag), unter "
        "Linux auch im Dauerbetrieb."
    ),
    "config.times.active_days": "Vorgänge mit Änderung in so vielen Tagen gelten als aktiv.",
    "config.times.overview_days": "Zeitraum des Aktivitätslogs auf der Startseite in Tagen.",
    "config.times.incident_days": (
        "So viele Tage steht Behobenes grün in den Vorkommnissen der Startseite."
    ),
    "config.reconcile.report_keep": (
        "So viele neueste Berichte des Nacht-Abgleichs bleiben liegen; ältere werden gelöscht."
    ),
    "config.reconcile.old_starting_at_days": (
        "Treffer des Nacht-Abgleichs, die seit so vielen Tagen bestehen, stehen auf der Startseite "
        "zugeklappt."
    ),
    "config.suspicion.last": (
        "So viele der letzten Leseversuche werden betrachtet, gleich wann sie waren; gibt es noch "
        "nicht so viele, wird nicht geprüft."
    ),
    "config.suspicion.share_percent": (
        "Mehr gescheiterte unter den letzten Leseversuchen als dieser Anteil in Prozent lösen die "
        "Warnung „Verdacht auf Verschlüsselung“ aus."
    ),
    "config.ai.connector": "Name des KI-Anschlusses unter den Paketen; leer = KI abgeschaltet.",
    "config.ai.quota": (
        "Name des Kontingentrechners unter den Paketen, der entscheidet, wann die KI starten "
        "darf; Vorgabe budget = Kostengrenze in Dollar je Tag und Monat."
    ),
    "config.ai.legacy_prepare": (
        "Ruhende Akten, die noch nie aufbereitet wurden, von selbst aufbereiten."
    ),
    "config.ai.deadline_s": "Zeitlimit je KI-Sitzung in Sekunden.",
    "config.ai.core_document_max_kb": "Umfang der Auszüge der Kerndokumente je Sitzung in KB.",
    "config.ai.skill_initial_fill": (
        "Skill, nach dem die KI eine Akte erstmals schreibt; `{{tag}}` = Firmenschlagwort. "
        "Vorgabe: aus der Sprachdatei."
    ),
    "config.ai.skill_refresh": (
        "Skill, nach dem die KI eine Akte fortschreibt; `{{tag}}` = Firmenschlagwort. "
        "Vorgabe: aus der Sprachdatei."
    ),
    "config.ai.new_check_min": (
        "Minuten, nach denen bei einer Absage ohne Uhrzeit neu gefragt wird."
    ),
    "config.ai.calibration.example.always_ingest": (
        "Beispielwörter zu `lesen.always_ingest` im Kalibrierungsauftrag; leer = die ersten drei."
    ),
    "config.ai.calibration.example.series_folder": (
        "Beispielwörter zu `lesen.series_folder` im Kalibrierungsauftrag; leer = die ersten drei."
    ),
    "config.ai.calibration.example.never_series_file_word": (
        "Beispielwörter zu `lesen.never_series_file_word` im Kalibrierungsauftrag; leer = die "
        "ersten drei."
    ),
    "config.ai.calibration.example.series_file_word": (
        "Beispielwörter zu `lesen.series_file_word` im Kalibrierungsauftrag; leer = die ersten "
        "drei."
    ),
    "config.ai.calibration.example.core_documents": (
        "Beispielwörter zu `lesen.core_documents` im Kalibrierungsauftrag; leer = die ersten drei."
    ),
    "config.ai.calibration.example.protocol_folder": (
        "Beispielwörter zu `lesen.protocol_folder` im Kalibrierungsauftrag; leer = die ersten drei."
    ),
    "config.ai.calibration.example.image_folder": (
        "Beispielwörter zu `lesen.image_folder` im Kalibrierungsauftrag; leer = die ersten drei."
    ),
    "config.ai.calibration.example.own_tasks_extensions": (
        "Beispielwörter zu `lesen.own_tasks_extensions` im Kalibrierungsauftrag; leer = die ersten "
        "drei."
    ),
    "config.ai.calibration.example.mail_extensions": (
        "Beispielwörter zu `lesen.mail_extensions` im Kalibrierungsauftrag; leer = die ersten drei."
    ),
    "config.ai.calibration.example.ignore_file_names": (
        "Beispielwörter zu `lesen.ignore_file_names` im Kalibrierungsauftrag; leer = die ersten "
        "drei."
    ),
    "config.read.always_ingest": "Ordner, deren Dokumente nie zu Serien zusammengefasst werden.",
    "config.read.series_folder": "Wortteile von Ordnernamen mit Massendaten.",
    "config.read.never_series_file_word": (
        "Wörter im Dateinamen, die eine Datei nie zur Serie machen."
    ),
    "config.read.series_file_word": "Wörter im Dateinamen, die auf eine Serie deuten.",
    "config.read.core_documents": (
        "Begriffe der Kerndokumente in Rangfolge; aus ihnen entsteht die Akte."
    ),
    "config.read.protocol_folder": "Wortteile der Ordner mit Protokollen (für den Beiwagen).",
    "config.read.image_folder": "Ganze Namen der Bilderordner (für den Beiwagen).",
    "config.read.own_tasks_extensions": (
        "Endungen eigener Erzeugnisse; diese Dateien werden für die Beteiligten nicht gelesen."
    ),
    "config.read.mail_extensions": "Endungen von Mails: nie Serie, Auszug mit Kopfzeilen.",
    "config.read.ignore_file_names": "Dateinamen, die nie erfasst werden (Groß/klein egal).",
    "config.read.own_tasks_folder": (
        "Ordnername eigener Erzeugnisse; dort wird für die Beteiligten nichts gelesen."
    ),
    "config.read.own_tasks_files": (
        "Dateinamen eigener Erzeugnisse; sie werden für die Beteiligten nicht gelesen."
    ),
    "config.read.phases": "Kürzel und Wortteile, die eine Phase im Dateiinventar kennzeichnen.",
    "config.read.threshold_series": "Gleichartige Dateien je Ordner ab hier sind eine Serie.",
    "config.read.threshold_series_folder": "Im Serienordner schon ab hier eine Serie.",
    "config.read.series_sample": "Glieder je Stichprobe einer Serie.",
    "config.read.series_similar": (
        "Mindestähnlichkeit der Stichprobe für „gleiches Formular“; 0 = nie ablehnen."
    ),
    "config.read.series_outlier_share": (
        "Über diesem Anteil an Seriendateien sind Einzeldateien im Ordner Ausreißer."
    ),
    "config.read.ocr_language": "Sprache(n) der Texterkennung, etwa deu oder deu+pol.",
    "config.read.ocr_pages": "So viele Seiten eines Scans werden erkannt.",
    "config.read.ocr_max_edge_inch": "Scans mit längerer Kante (Zoll) sind Pläne, ohne OCR.",
    "config.read.scan_threshold_char": "Weniger echte Zeichen je Seite heißt Scan, dann OCR.",
    "config.read.text_truncate": "Zeichen je Dokument beim Einlesen.",
    "config.read.depth_truncate": "Zeichen je Dokument im Volltext.",
    "config.read.xlsx_max_lines": (
        "Zeilen mit Inhalt je Tabellenmappe; darüber nur ein Massendaten-Vermerk."
    ),
    "config.read.plain_text_max_bytes": "Größte gelesene Klartextdatei in Byte.",
    "config.read.deadline_text_s": "Zeitlimit je PDF-Auszug oder Texterkennung in Sekunden.",
    "config.read.deadline_soffice_s": "Zeitlimit je Wandlung alter Word-Dateien in Sekunden.",
    "config.read.index_group_starting_at": (
        "Gleichartige Dateien im Dokumentindex ab hier gruppieren."
    ),
    "config.read.index_group_names": "So viele Namen je Gruppe im Dokumentindex nennen.",
    "config.dossier.page": (
        "Abschnitte der Projektseite in Reihenfolge; die Liste ersetzt die Vorgabe ganz."
        " Vorgabe: aus der Sprachdatei."
    ),
    "config.dossier.header_fields": (
        "Felder im Kopf jeder Akte, von der KI gefüllt (text, wert, datum)."
    ),
    "config.dossier.value_lists": (
        "Benannte Listen erlaubter Begriffe für Felder der Arten wert und werte."
        " Vorgabe: aus der Sprachdatei."
    ),
    "config.dossier.required_facts": (
        "Je Vorgangsart Begriffe, die in den Grundangaben vorkommen müssen."
    ),
    "config.dossier.misc": "Name des Felds, das jedem Schnipsel angehängt wird; leer = keins.",
    "config.dossier.misc_caption": (
        "Beschriftung des Sonstiges-Felds. Vorgabe: aus der Sprachdatei."
    ),
    "config.dossier.tags": "Schlagwörter im Kopf jeder Akte, nach dem Firmenschlagwort.",
    "config.dossier.list_columns": "Zusätzliche Spalten der Weblisten aus dem Kopf der Akte.",
    "config.dossier.web_folder": "Ordner der Webseiten im Gedächtnis.",
    "config.dossier.field_type": (
        "Name des Kopffelds mit der Vorgangsart; hängt an den Skills, nur gemeinsam ändern."
    ),
    "config.features.archives.enabled": (
        "In ZIP-, RAR-, 7z- und TAR-Archive und in Anhänge von Mails hineinsehen."
    ),
    "config.features.archives.depth": "Wie tief verschachtelte Archive geöffnet werden.",
    "config.features.archives.deadline_s": "Zeitlimit je Archiv in Sekunden.",
    "config.features.sidecar.enabled": (
        "Je Vorgang eine Liste der Protokoll- und Bilddateien in der Akte, ohne Inhalt."
    ),
    "config.features.sidecar.file_name": "Dateiname der Liste in der Akte.",
    "config.features.sidecar.title": (
        "Überschrift der Liste. Leer = der Text der eingestellten Sprache."
    ),
    "config.features.sidecar.name_logs": (
        "Überschrift der Protokolle. Leer = der Text der eingestellten Sprache."
    ),
    "config.features.sidecar.name_images": (
        "Überschrift der Bilder. Leer = der Text der eingestellten Sprache."
    ),
    "config.features.sidecar.group_folder": (
        "Wortteil eines Protokollordners, dessen Dateien nach Kennung gruppiert werden."
    ),
    "config.features.sidecar.identifier_pattern": (
        "Erkennt die Kennung im Dateinamen (Gruppe 1 oder der ganze Treffer)."
    ),
    "config.features.sidecar.name_identifier": (
        "Wort für Dateien ohne Kennung in einer Gruppe. Leer = der Text der eingestellten Sprache."
    ),
    "config.features.deep_scan.enabled": "Volltext eines Vorgangs auf Anforderung.",
    "config.features.deep_scan.extensions": (
        "Dateiarten (Endungen, Groß/klein und Punkt egal), die tief gelesen werden."
    ),
    "config.features.full_text.enabled": (
        "Volltext nachts auf Vorrat: erst alle Vorgänge, auch ruhende, dann Ordner ohne Vorgang "
        "(braucht den Tiefenscan; für Ordner ohne Vorgang eine Quelle mit `only_text`)."
    ),
    "config.features.full_text.budget_min": (
        "Minuten je Nachtrunde für den Volltext; 0 = nur auf Anforderung."
    ),
    "config.features.full_text.precedence": "Ordner ohne Vorgang, die zuerst gelesen werden.",
    "config.features.folder_directory.enabled": (
        "Nachts ein Verzeichnis aller Ordner als Rückfall der Suche schreiben."
    ),
    "config.features.folder_directory.depth": (
        "Tiefe, bis zu der unerkannte Ordner im Verzeichnis stehen."
    ),
    "config.features.parties.enabled": (
        "Je Vorgang die Fundstellen möglicher Beteiligter für die Akte sammeln."
    ),
    "config.features.parties.context_char": (
        "Zeichen vor und nach einer Fundstelle, die mitgenommen werden."
    ),
    "config.features.parties.postal_code_pattern": (
        "Ausdruck für die Postleitzahl als Anker einer Fundstelle; leer = nur Mailadressen."
        " Vorgabe: aus der Sprachdatei."
    ),
    "config.features.parties.template": (
        "Vorlage der Liste der Beteiligten für die KI: Weg mit `{{tag}}`, relativ zum "
        "Arbeitsordner, darüber oder im Benutzerprofil; leer = keine (die Beteiligten scheitern)."
    ),
    "config.features.parties.case_genitive": (
        "Wort für den Vorgang im Auftrag an die KI, wie es nach „of the“ steht (Vorgabe `case`)."
    ),
    "config.features.parties.fields": (
        "Felder je Beteiligtem in der Liste; die Rolle ist das erste Feld der Art werte."
        " Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.appointment_types": "Erlaubte Arten von Terminen; leer = alle.",
    "config.features.facts.roles": "Erlaubte Rollen; leer = alle.",
    "config.features.facts.document_type": "Erlaubte Dokumentarten; leer = alle.",
    "config.features.facts.amount_type": "Erlaubte Arten von Beträgen; leer = alle.",
    "config.features.facts.single_role": "Rollen, die nur eine Firma haben kann.",
    "config.features.facts.own_roles": (
        "Rollen, die den eigenen Betrieb meinen. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.legal_forms": (
        "Wörter, die beim Vergleich von Firmennamen nicht zählen. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.similar": "Ab hier gelten zwei Firmennamen als dieselbe Firma.",
    "config.features.facts.without_fingerprint": (
        "Arten, deren Angaben den Fingerabdruck der Angabenliste nicht ändern."
        " Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.case": (
        "Wort für den Vorgang im Auftrag an die KI, wie es nach „of the“ steht "
        "(Vorgabe `case of a company`)."
    ),
    "config.features.facts.reference": (
        "Was die KI je Angabe im Feld `reference` nennt; leer = kein Bezug."
    ),
    "config.features.facts.hints": (
        "Zusatzhinweise an die KI beim Lesen der Angaben und der Grundangaben."
    ),
    "config.features.facts.hint_dossier": "Zusatzhinweise an die KI im Akten-Auftrag.",
    "config.features.facts.keywords": (
        "Wörter, um die herum Ausschnitte für die KI genommen werden. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.total_from": (
        "Dokumentarten, deren Summe nachgelesen wird, wenn sie fehlt. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.date_patterns": (
        "Datumsformen im Text neben JJJJ-MM-TT, je ein regulärer Ausdruck mit den Gruppen "
        "`day`, `year` und `month` (Zahl) oder `month_name`; `{{month_name}}` steht für die "
        "Monatsnamen und ihre Abkürzungen. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.months": (
        "Monatsnamen, an denen Datumsangaben im Text erkannt werden. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.quote_search.enabled": (
        "Zu einem Vorgang der Art `to` den Vorgänger der Art `from` finden und verweisen."
    ),
    "config.features.quote_search.from": "Vorgangsart des Vorgängers.",
    "config.features.quote_search.to": "Vorgangsart des Nachfolgers.",
    "config.features.quote_search.coverage": (
        "Mindestdeckung (0–1) gemeinsamer Dateien für einen Vorgänger."
    ),
    "config.features.quote_search.min_rarely": "Mindestzahl seltener gemeinsamer Dateien.",
    "config.features.quote_search.rarely_limit": (
        "Dateien in so vielen Vorgängen oder mehr sind Allerweltsdateien; 0 = alle."
    ),
    "config.features.notices.enabled": (
        "Rückmeldung zu Anforderungen im Meldungsfenster der Arbeitsplätze."
    ),
    "config.features.notices.folder": "Ordner des Meldungsfensters; leer = im Briefkasten.",
    "config.features.notices.sender": (
        "Absendername der Einträge. Leer = der Text der eingestellten Sprache."
    ),
    "config.features.notices.retain_days": "So viele Tage bleiben Ergebnisse im Meldungsfenster.",
    "config.features.alert.enabled": "Störungen des Scan-Rechners an die Empfänger mailen.",
    "config.features.alert.recipient": "Mailadressen der Empfänger.",
    "config.features.alert.logout": "„KI abgemeldet“ sofort melden.",
    "config.features.alert.halted_starting_at_h": (
        "„KI angehalten“ erst melden, wenn die KI so viele Stunden am Stück untätig ist; 0 = nie."
    ),
    "config.features.alert.ai_from": (
        "„KI abgeschaltet“ (drei gescheiterte Akten in Folge) sofort melden."
    ),
    "config.features.alert.quota": "„Kontingentrechner gestört“ sofort melden.",
    "config.features.alert.precheck_starting_at_min": (
        "Eine gescheiterte Startprüfung erst melden, wenn sie so viele Minuten am Stück besteht "
        "(ein Neustart des Datenservers bleibt still)."
    ),
    "config.features.alert.retry_h": (
        "Erinnerung alle so viele Stunden, solange die Störung besteht; 0 = nur einmal."
    ),
    "config.features.alert.all_clear": "Mail „behoben: …“, wenn eine gemeldete Störung vorbei ist.",
    "config.features.alert.smtp.host": "Mailserver für den Versand; Pflicht, wenn an.",
    "config.features.alert.smtp.port": "Port des Mailservers.",
    "config.features.alert.smtp.encryption": (
        "Verschlüsselung: ssl (gleich verschlüsselt, meist Port 465) oder starttls (erst "
        "verbinden, dann verschlüsseln, meist Port 587)."
    ),
    "config.features.alert.smtp.user": (
        "Anmeldename am Mailserver; Pflicht, wenn an. Das Passwort steht nur in der Geheimnisdatei "
        "(STOERMELDUNG_SMTP_PASS)."
    ),
    "config.features.alert.smtp.sender": "Absenderadresse der Mails; leer = der Anmeldename.",
    "config.features.alert.smtp.deadline_s": "Zeitlimit je Versand in Sekunden.",
    "config.features.addons": "Namen der eingeschalteten Pakete über dem Kern; leer = keines.",
    "config.features.addon_paths": (
        "Weitere absolute Ordner, in denen Pakete gesucht werden; leer = nur die mitgelieferten."
    ),
    "config.supplement.read.always_ingest": (
        "Ergänzte Begriffe, hinten an `lesen.always_ingest` gehängt (Doppelte zählen einmal)."
    ),
    "config.supplement.read.series_folder": (
        "Ergänzte Begriffe, hinten an `lesen.series_folder` gehängt (Doppelte zählen einmal)."
    ),
    "config.supplement.read.never_series_file_word": (
        "Ergänzte Begriffe, hinten an `lesen.never_series_file_word` gehängt (Doppelte zählen "
        "einmal)."
    ),
    "config.supplement.read.series_file_word": (
        "Ergänzte Begriffe, hinten an `lesen.series_file_word` gehängt (Doppelte zählen einmal)."
    ),
    "config.supplement.read.core_documents": (
        "Ergänzte Begriffe, hinten an `lesen.core_documents` gehängt (Doppelte zählen einmal)."
    ),
    "config.supplement.read.protocol_folder": (
        "Ergänzte Begriffe, hinten an `lesen.protocol_folder` gehängt (Doppelte zählen einmal)."
    ),
    "config.supplement.read.image_folder": (
        "Ergänzte Begriffe, hinten an `lesen.image_folder` gehängt (Doppelte zählen einmal)."
    ),
    "config.supplement.read.own_tasks_extensions": (
        "Ergänzte Begriffe, hinten an `lesen.own_tasks_extensions` gehängt (Doppelte zählen "
        "einmal)."
    ),
    "config.supplement.read.mail_extensions": (
        "Ergänzte Begriffe, hinten an `lesen.mail_extensions` gehängt (Doppelte zählen einmal)."
    ),
    "config.supplement.read.ignore_file_names": (
        "Ergänzte Begriffe, hinten an `lesen.ignore_file_names` gehängt (Doppelte zählen einmal)."
    ),
    "config.part.volume.type": "Vorgangsart, deren Ordner auf diesem Laufwerk liegen.",
    "config.part.volume.path": "Wurzel des Laufwerks auf diesem Rechner.",
    "config.part.volume.name": (
        "Name eines weiteren Laufwerks der Ordner ohne Vorgang; Pflicht ab dem zweiten, später "
        "nicht mehr ändern."
    ),
    "config.part.source.type": (
        "Name der Vorgangsart; erscheint in Akte, Webseiten und KI-Aufträgen."
    ),
    "config.part.source.dossier_folder": (
        "Ordner der Akten dieser Art im Gedächtnis; leer = Name der Art."
    ),
    "config.part.source.page": "Webseite mit der Liste der Vorgänge; leer = aus dem Akten-Ordner.",
    "config.part.source.icon": "Symbol der Kachel auf der Startseite; leer = Ordnersymbol.",
    "config.part.source.number_pattern": (
        "Erkennt Vorgangsnummer (Gruppe `number`) und Namen am Anfang des Ordnernamens."
    ),
    "config.part.source.name_underscores": "Unterstriche im Namen als Leerzeichen lesen.",
    "config.part.source.key_prefix": (
        "Vorsilbe vor der Nummer, wenn zwei Arten gleiche Nummern haben können; später nicht "
        "ändern."
    ),
    "config.part.source.order": "Rang beim Auflisten und beim Zuordnen ohne Art.",
    "config.part.source.without_number": (
        "Ordner ohne Nummer: omit (nur der Nacht-Abgleich meldet sie), as_case (Vorgang mit ganzem "
        "Namen) oder general (zu den Ordnern ohne Vorgang)."
    ),
    "config.part.source.only_text": (
        "Jeder Ordner der ersten Ebene ist eine Einheit ohne Akte, nur als Text erfasst; höchstens "
        "eine solche Quelle."
    ),
    "config.part.source.exclude": (
        "Ordner, die nie gelesen werden: Wege ab der Wurzel, `*` für genau einen Ordnernamen, `**` "
        "für beliebig viele Ebenen (`**/Personal`: jeder Ordner Personal, gleich wie tief)."
    ),
    "config.part.source.collection_folder": (
        "Regeln für Ordner, deren Unterordner die Vorgänge sind (etwa Jahres-Archive)."
    ),
    "config.part.collection_folder.pattern": (
        "Namensmuster des Sammelordners; Gruppe `year` für `starting_at_year`."
    ),
    "config.part.collection_folder.depth": (
        "So viele Ebenen unter dem Sammelordner liegen die Vorgänge."
    ),
    "config.part.collection_folder.only_known": (
        "Von selbst nur schon bekannte Vorgänge lesen (Stichtag gegen Altbestand)."
    ),
    "config.part.collection_folder.starting_at_year": (
        "Ältere Sammelordner nicht von selbst lesen; 0 = alle Jahre."
    ),
    "config.part.lock.type": "Vorgangsart des Laufwerks, auf dem der gesperrte Ordner liegt.",
    "config.part.lock.rel_path": "Weg des gesperrten Ordners ab der Wurzel des Laufwerks.",
    "config.part.lock.identifier": (
        "Ordnerkennung des Dateisystems; dann bleibt die Sperre auch nach Umbenennen."
    ),
    "config.part.phase.abbreviation": "Kürzel der Phase im Dateiinventar.",
    "config.part.phase.words": "Wortteile im Weg, die diese Phase kennzeichnen.",
    "config.part.section.title": "Überschrift des Abschnitts auf der Projektseite.",
    "config.part.section.source": "Herkunft: ki, angaben, skript oder fest.",
    "config.part.section.snippet": (
        "Schnipsel bei ki und angaben, je Schnipsel eine Datei der Teile. Ein neuer "
        "Schnipsel wird in fertigen Akten nachgefüllt."
    ),
    "config.part.section.script": "Programmblock bei skript: inventar, weiteres oder bearbeitung.",
    "config.part.section.text": "Fester Text bei quelle fest.",
    "config.part.section.links": (
        "Unter diesem Abschnitt hängen die Verweise der Akte (genau einer)."
    ),
    "config.part.snippet.part": (
        "Dateiname des Schnipsels ohne Endung; Buchstaben, Ziffern, _ und -."
    ),
    "config.part.snippet.instruction": "Ein, zwei Sätze an die KI, was in diesen Schnipsel gehört.",
    "config.part.snippet.update": (
        "Bei Fortschreibungen neu schreiben; aus = nur bei der Erstbefüllung."
    ),
    "config.part.snippet.fields": (
        "Felder des Schnipsels. Eine neue Angabe für fertige Akten gehört in einen neuen "
        "Schnipsel: Nachgefüllt wird nur ein fehlender Schnipsel."
    ),
    "config.part.field.name": "Name des Felds.",
    "config.part.field.type": "text, texte, datum, zeitraum, wert, werte, vorgang oder eintraege.",
    "config.part.field.value_list": "Name der Werteliste bei den Arten wert und werte.",
    "config.part.field.instruction": "Anweisung an die KI für dieses Feld.",
    "config.part.field.caption": "Überschrift des Felds auf der Seite; leer = keine.",
    "config.part.field.header": "Das Feld steht zusätzlich im Kopf der Akte.",
    "config.part.field.subfields": "Felder je Eintrag bei der Art eintraege.",
    "config.part.value_list.name": "Name der Werteliste, auf den Felder verweisen.",
    "config.part.value_list.values": (
        "Erlaubte Begriffe; ein anderer lässt die KI-Sitzung scheitern."
    ),
    "config.part.required_facts.type": "Vorgangsart, für die diese Angaben Pflicht sind.",
    "config.part.required_facts.facts": "Begriffe, die in den Grundangaben vorkommen müssen.",
    "config.part.list_column.field": "Kopffeld der Akte, das die Spalte zeigt.",
    "config.part.list_column.title": "Überschrift der Spalte in der Webliste.",
    "config.part.list_column.filter": "Spalte mit Ankreuzfilter; höchstens eine.",
}
