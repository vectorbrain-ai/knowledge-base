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
    # Between the start and the end of a period without a year at its start; dashes always count.
    "features.facts.range_words": ["bis", "bis zum"],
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
    "structure.office_words": [
        "vorlage",
        "vorlagen",
        "muster",
        "musterprojekt",
        "musterordner",
        "urlaub*",
        "personal",
        "büro",
        "allgemein*",
        "verwaltung",
        "versicherung",
        "versicherungen",
        "intern*",
        "archiv*",
        "sonstiges",
        "test",
    ],
    "structure.template_words": [
        "muster",
        "musterprojekt",
        "vorlage",
        "kopiervorlage",
        "bitte kopieren",
        "blanko",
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
        "ist, entstehen keine Projektseiten und keine Stichwörter; das Einlesen läuft weiter. Neu "
        "anmelden kann der Administrator am Scan-Rechner."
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
        "von selbst; Anforderungen der Mitarbeiter und das Einlesen laufen weiter. "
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
    "start_check.volume_without_folders": "enthält keine Unterordner",
    "start_check.ledger_unreadable": "Logbuch nicht lesbar",
    # --- Gesamtprüfung (`vbkb check`): fehlendes Geheimnis, fremde Prüfung gescheitert ---------
    "secret.missing": (
        "Geheimnis {name} fehlt ({for_what}) — in der Verwaltung mit „Setzen“ eintragen oder als "
        "Zeile `{name}=…` in die Datei {file}."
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
    "check.volume_in_memory": (
        "Datenquelle {type} ({path}) liegt im Gedächtnis ({memory}) oder ist derselbe Ordner — so "
        "liest sich das Gedächtnis selbst ein. Nehmen Sie für beide getrennte Ordner; das "
        "Gedächtnis darf in der Datenquelle liegen, aber nicht umgekehrt."
    ),
    "check.volume_in_volume": (
        "Datenquelle {inner} ({inner_path}) liegt in der Datenquelle {outer} ({outer_path}) — "
        "die Dateien darin können doppelt gelesen werden. Tragen Sie den Ordner bei {outer} "
        "unter „Ausgenommene Ordner“ ein."
    ),
    "check.volume_same_name": (
        "Die Laufwerke {first} und {second} heißen beide „{name}“ — gleichnamige Ordner oder lose "
        "Dateien des zweiten können in der Suche fehlen. Geben Sie dem zweiten, {second}, einen "
        "eigenen Namen."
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
    "reader.ocr_pages_cut": (
        "Nur die ersten {limit} von {count} gescannten Seiten gelesen (Einstellung „Seiten je "
        "Scan“)"
    ),
    "reader.pages_late": (
        "Seiten nicht gelesen, weil die Zeit nicht reichte: {pages} (Einstellung „Zeitlimit je "
        "gescannter Seite“)"
    ),
    "reader.pages_failed": "Wegen Fehlern nicht gelesene Seiten: {pages}",
    "reader.scanned_pages_failed": (
        "Gescannte Seiten konnten nicht gelesen werden (möglicherweise betroffen: {pages})"
    ),
    "reader.attachment_without_name": "Anhang",
    "series.remark.without_text": "Stichprobe ohne Text",
    "series.remark.partial": "Stichprobe nur teilweise mit Text",
    "series.remark.outlier": "einzelne Datei neben einer Serie",
    "quote_search.ref": "hervorgegangen aus {predecessor} — Notizen dort",
    "quote_search.hint": "laut Angebotssuche aus einem von: {entries}",
    "quote_search.back_ref": "beauftragt als {successor}",
    # --- Meldungsfenster: angefordertes Lesen -------------------------------------------------
    "deep_scan.title_requested": "Vorgang {number}: Lesen angefordert · wartet",
    "deep_scan.title_running": "Vorgang {number} wird gelesen · seit {time}",
    "deep_scan.title_finished": "Vorgang {number} ist gelesen",
    "deep_scan.title_not_possible": "Vorgang {number}: Lesen nicht möglich",
    "deep_scan.text_requested": ("Der Scan-Rechner liest in den nächsten Minuten vollständig ein."),
    "deep_scan.text_running": "Das dauert einige Minuten.",
    "deep_scan.finished_count": "{count} Dokumente eingelesen.",
    # --- Blatt mit dem Volltext (Analyse in der Akte) ------------------------------------------
    "deep_scan.title": "Dokument – {name} ({dossier})",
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
    "deep_scan.page_late": (
        "Die Zeit reichte nicht (Einstellung „Zeitlimit je gescannter Seite“)."
    ),
    "deep_scan.once_more_hint": "Sagen Sie Ihrer KI ‚versuch's nochmal bei Projekt {number}‘.",
    # --- Gepackte Dateien: Warnungen im Inhaltsverzeichnis ------------------------------------
    "archives.encrypted": "{count} Datei(en) verschlüsselt, nicht gelesen",
    "archives.links": "{count} Verknüpfung(en) in der gepackten Datei, nicht gelesen",
    "archives.not_readable": "Gepackte Datei nicht lesbar ({reason})",
    # --- Meldungsfenster: für Lesen und Akte gemeinsam ----------------------------------------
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
    # --- Freier Ordner aus den Dateien direkt in einem Laufwerk -------------------------------
    "free_folder.loose_files": "{volume} (lose Dateien)",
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
    "web.activity.figure_new": "neue Vorgänge",
    "web.activity.figure_supplement": "ergänzte Vorgänge",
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
    "web.start_page.folders": "{count} Ordner",
    "web.start_page.a_folder": "1 Ordner",
    "web.start_page.locked_a": "1 gesperrter Ordner",
    "web.start_page.locked_more": "{count} gesperrte Ordner",
    "web.list.num": "Nr",
    "web.list.name": "Name",
    "web.list.filed_under": "Abgelegt unter",
    "web.list.documents": "#Dok",
    "web.list.incorporated": "Eingearbeitet bis",
    "web.list.search": "{fields} suchen …",
    "web.list.search_and": " oder ",
    "web.activity.nothing": "In diesem Zeitraum gab es keine Arbeit.",
    "web.general.title": "Allgemein",
    "web.general.name": "Name",
    "web.general.documents": "Dokumente",
    "web.general.state": "Stand",
    "web.general.not_readable": "Nicht lesbar ({count})",
    "web.general.once_more": "Sagen Sie Ihrer KI ‚versuch's nochmal bei Projekt {name}‘",
    "web.dossier.reiter_parties": "Beteiligte",
    "web.dossier.incorporated_until": "eingearbeitet bis {date}",
    "web.dossier.still_not": "Unterlagen vom {date} noch nicht eingearbeitet",
    "web.dossier.without_keywords": "noch ohne Stichwörter",
    "web.dossier.none_directory": (
        "Für diesen Vorgang gibt es kein Stichwortverzeichnis. Der Volltext lässt sich trotzdem "
        "durchsuchen."
    ),
    "web.dossier.nachzuegler_a": (
        "1 Dokument ist nicht im Stichwortverzeichnis. Der Volltext lässt sich trotzdem "
        "durchsuchen."
    ),
    "web.dossier.nachzuegler_more": (
        "{count} Dokumente sind nicht im Stichwortverzeichnis. Der Volltext lässt sich trotzdem "
        "durchsuchen."
    ),
    "web.index_ref": "[[INDEX|Projektübersicht (INDEX)]]",
    # --- Projektseite `_Project.md`: Status, Platzhalter, Kästen ------------------------------
    "case_page.status": "Status",
    "case_page.filed_under": "Abgelegt unter",
    "case_page.skeleton": "Noch nicht aufbereitet — die KI hat diese Akte noch nicht gefüllt.",
    "case_page.still_not_captured": "noch nicht erfasst",
    "case_page.excluded": "Vorgang ausgeschlossen ({date})",
    "case_page.excluded_text": (
        "Der Ordner wird nicht mehr eingelesen. "
        "Diese Seite, die Teile und die Notizen bleiben erhalten."
    ),
    "case_page.box.findings": "Offene Widersprüche ({count})",
    "case_page.box.findings_see_also": "siehe auch {document}",
    "case_page.box.findings_further_one": (
        "1 weiterer Befund ist festgehalten. Ihre KI zeigt ihn auf Nachfrage."
    ),
    "case_page.box.findings_further_more": (
        "{count} weitere Befunde sind festgehalten. Ihre KI zeigt sie auf Nachfrage."
    ),
    "case_page.box.missing": "Fehlt",
    "case_page.box.missing_entry": "fehlt: {entry}",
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
    "run.interrupted": (
        "{what} vorzeitig beendet: {was_read} gelesen, {failed} gescheitert, {overlooked} "
        "übergangen. Die nächste Runde macht gleich weiter, der Rest bleibt fällig."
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
    "heartbeat.findings": "Befunde vom Arbeitsplatz",
    "heartbeat.folder_directory": "Ordnerverzeichnis",
    # --- Abgleich: Ende (Ausgabe am Scan-Rechner) ---------------------------------------------
    "reconcile.notice.failed": "Abgleich gescheitert: {reason}",
    "reconcile.notice.finished": "Abgleich fertig: {hits} Treffer, davon {new} neu — {location}",
    # --- Permissions check (output on the scan computer) --------------------------------------
    "permissions.notice.off": (
        "Die regelmäßige Rechteprüfung ist ausgeschaltet; von Hand geht sie immer."
    ),
    "permissions.notice.not_due": (
        "Rechteprüfung noch nicht fällig: Der neueste Bericht ist vom {last}; Abstand in Tagen:"
        " {days}."
    ),
    "permissions.notice.config": (
        "Rechteprüfung nicht möglich, geprüft wurde nichts. Die Einstellung {config} ist nicht"
        " verwendbar: {reason}"
    ),
    "permissions.notice.config_by_interval": (
        "Rechteprüfung nicht möglich: Die Einstellung {config} ist nicht verwendbar. Den Grund"
        " nennt `vbkb permissions`, von Hand gestartet."
    ),
    "permissions.notice.failed_by_interval": (
        "Rechteprüfung abgebrochen. Den Grund nennt `vbkb permissions`, von Hand gestartet."
    ),
    "permissions.notice.volume_out_of_reach": (
        "Rechteprüfung ohne Bericht beendet: Ein eingetragenes Laufwerk ist nicht erreichbar oder"
        " leer. Welches, nennt `vbkb permissions`, von Hand gestartet."
    ),
    "permissions.notice.memory_out_of_reach": (
        "Rechteprüfung ohne Bericht beendet: Ein Gedächtnis gibt es nicht oder es ist nicht"
        " erreichbar. Welches, nennt `vbkb permissions`, von Hand gestartet."
    ),
    "permissions.notice.no_log_folder": (
        "Kein Bericht gespeichert: Den Log-Ordner {folder} gibt es nicht oder er ist nicht"
        " erreichbar."
    ),
    "permissions.notice.log_folder_in_memory": (
        "Kein Bericht gespeichert: Der Log-Ordner {folder} liegt in einem Gedächtnis oder wird in"
        " eines eingelesen. Dort könnten andere den Bericht lesen."
    ),
    "permissions.notice.report_written": "Vollständiger Bericht: {file}",
    "permissions.notice.report_not_written": (
        "Der vollständige Bericht wurde nicht geschrieben: {place} ({reason})"
    ),
    "permissions.report.violations": "Verstöße: {count}.",
    "permissions.report.changes": "Stellen, an denen sich die Rechte ändern: {count}.",
    "permissions.report.not_checkable": "Nicht prüfbar: {count}.",
    "permissions.report.place_unknown": (
        "Ob der Log-Ordner {folder} in ein Gedächtnis eingelesen wird, ließ sich nicht"
        " feststellen. Falls ja, könnten andere diesen Bericht dort lesen."
    ),
    "permissions.report.area": "{config} (Gedächtnis: {memory})",
    "permissions.report.one_folder": "{name}: in 1 Ordner",
    "permissions.report.folders": "{name}: in {count} Ordnern",
    "permissions.report.several": "{count} Ordner",
    "permissions.report.timing": (
        "Dauer für {path}: {folders} Ordner in {seconds} s, {each} ms je Ordner."
    ),
    "permissions.report.ways_out": (
        "Wege für Unterordner mit engeren Rechten: den Ordner vom Einlesen ausnehmen; dem"
        " Scan-Benutzer dort das Leserecht nehmen; das Gedächtnis nur denen freigeben, die alles"
        " Eingelesene öffnen dürfen; den Inhalt in ein eigenes Hauptverzeichnis mit eigenem Bereich"
        " legen. Gesperrte Ordner innerhalb eines gemeinsamen Laufwerks bildet das Programm nicht"
        " als Bereich ab."
    ),
    "permissions.report.changes_heading": "Hier ändern sich die Rechte",
    "permissions.report.changes_hint": (
        "Prüfen Sie, ob diese Ordner in ein Gedächtnis sollen, und lassen Sie die Prüfung nach dem"
        " Anlegen des Gedächtnisses noch einmal laufen."
    ),
    "permissions.report.limits": (
        "Geprüft wurden Ordner, nicht die Rechte einzelner Dateien; von Gedächtnis, Arbeits- und"
        " Log-Ordner nur der Ordner selbst. Verglichen wurden die eingetragenen Konten und Gruppen,"
        " nicht, wer Mitglied einer Gruppe ist; Rechte der Freigaben sind nicht berücksichtigt."
        " „Nichts gefunden“ ist kein Beweis: Den liefert nur ein unbeteiligter Benutzer, der den"
        " Ordner nicht öffnen kann."
    ),
    "permissions.verdict.violation": "Verstoß",
    "permissions.verdict.nothing": "nichts gefunden",
    "permissions.verdict.not_checkable": "nicht prüfbar",
    "permissions.verdict.not_read": "wird nicht eingelesen",
    "permissions.verdict.changed": "andere Rechte als der Ordner darüber",
    "permissions.question.1": "1. Kommt der Scan-Benutzer hin?",
    "permissions.question.2": "2. Landet jeder Ordner im richtigen Gedächtnis?",
    "permissions.question.3": (
        "3. Darf das Gedächtnis nur öffnen, wer auch das Original öffnen darf?"
    ),
    "permissions.label.volume": "Laufwerk ({type})",
    "permissions.label.volumes": "Laufwerke",
    "permissions.label.memory": "Gedächtnis",
    "permissions.label.work_dir": "Arbeitsordner",
    "permissions.label.log_folder": "Log-Ordner",
    "permissions.label.log_archive": "Alte Protokolle",
    "permissions.label.exchange": "Briefkasten",
    "permissions.label.sessions": "Sitzungsprotokolle der KI",
    "permissions.label.folder": "Ordner",
    "permissions.label.other": "alle übrigen Benutzer",
    "permissions.reason.no_volumes": "Es sind keine Laufwerke eingetragen.",
    "permissions.reason.no_source": (
        "Zu „{type}“ gibt es keine Datenquelle, das Laufwerk wird nicht eingelesen."
    ),
    "permissions.reason.missing": "Den Ordner gibt es nicht oder er ist nicht erreichbar.",
    "permissions.reason.missing_created": (
        "Den Ordner gibt es noch nicht oder er ist nicht erreichbar; das Einlesen legt ihn an."
    ),
    "permissions.reason.empty": "Das Laufwerk ist leer. Ist die Freigabe eingebunden?",
    "permissions.reason.refused": "Der Scan-Benutzer darf den Ordner nicht öffnen.",
    "permissions.reason.error": "Der Ordner lässt sich nicht lesen: {reason}",
    "permissions.reason.not_writable": "Der Scan-Benutzer darf hier nicht schreiben.",
    "permissions.reason.write_mount": (
        "Einbindung vom Typ {kind}: Ob das Schreiben erlaubt ist, lässt sich von hier aus nicht"
        " feststellen."
    ),
    "permissions.reason.write_unknown": (
        "Ob das Schreiben erlaubt ist, ließ sich nicht feststellen."
    ),
    "permissions.reason.only_by_name": (
        "Das Laufwerk ist leer oder nicht erreichbar; verglichen wurde nur sein eingetragener Pfad."
    ),
    "permissions.reason.reads": "Liest mit ein: {label} {path} (aus {config}).",
    "permissions.reason.reads_unknown": (
        "Ob dieses Laufwerk {label} {path} (aus {config}) mit einliest, ließ sich nicht"
        " feststellen; der Ordner ist leer, nicht erreichbar oder zeigt seine Kennung nicht."
    ),
    "permissions.reason.lies_in": "Liegt in: {label} {path} (aus {config}).",
    "permissions.reason.reads_by_link": (
        "Liest über die Verknüpfung {link} mit ein: {label} {path} (aus {config})."
    ),
    "permissions.reason.link_unknown": (
        "Ob die Verknüpfung {link} zu einem Ordner der Bereiche führt, ließ sich nicht feststellen."
    ),
    "permissions.reason.upload": (
        "Von unterwegs lässt sich dorthin ablegen, auch wenn der Ordner gesperrt ist: {label}"
        " {path} (aus {config})."
    ),
    "permissions.reason.upload_unknown": (
        "Ob sich von unterwegs dorthin ablegen lässt, ließ sich nicht feststellen: {label} {path}"
        " (aus {config})."
    ),
    "permissions.reason.shares": (
        "Derselbe Ordner wie, liegt in oder enthält: {label} {path} (aus {config})."
    ),
    "permissions.reason.shares_unknown": (
        "Ob sich dieser Ordner mit {label} {path} (aus {config}) überschneidet, ließ sich nicht"
        " feststellen; einer davon ist nicht erreichbar."
    ),
    "permissions.reason.no_connector": (
        "Der KI-Anschluss {name} ist nicht geladen, sein Ordner ist unbekannt."
    ),
    "permissions.reason.sessions_not_named": (
        "Der KI-Anschluss {name} nennt nicht, wo er seine Sitzungsprotokolle ablegt."
    ),
    "permissions.reason.private": "Darf nur der Scan-Benutzer öffnen, hier dürfen es auch: {who}.",
    "permissions.reason.own_user_hidden": (
        "Auf dieser Freigabe ist der Scan-Benutzer nicht zu erkennen; öffnen dürfen den Ordner:"
        " {who}."
    ),
    "permissions.reason.private_closed_above": (
        "Eingetragen sind auch: {who}. Der Ordner {above} darüber lässt aber nicht jeden durch; wer"
        " wirklich hinkommt, ist nicht festzustellen."
    ),
    "permissions.reason.original_closed_above": (
        "Der Ordner {above} darüber lässt nicht jeden durch; wer das Laufwerk wirklich öffnen kann,"
        " ist nicht festzustellen."
    ),
    "permissions.reason.memory_closed_above": (
        "{reason} Der Ordner {above} über dem Gedächtnis lässt aber nicht jeden durch; wer es"
        " wirklich öffnen kann, ist nicht festzustellen."
    ),
    "permissions.reason.memory_rights": (
        "Die Rechte am Gedächtnis ließen sich nicht lesen. {reason}"
    ),
    "permissions.reason.not_single": "Die Ordner darunter wurden deshalb nicht einzeln geprüft.",
    "permissions.reason.no_memory_yet": (
        "Das Gedächtnis gibt es noch nicht oder es ist nicht erreichbar. Sobald es angelegt ist,"
        " die Prüfung noch einmal laufen lassen."
    ),
    "permissions.reason.same_below": (
        "Das gilt auch für alle Ordner darunter mit denselben Rechten."
    ),
    "permissions.reason.opened_by": "Öffnen dürfen: {who}.",
    "permissions.reason.opened_by_none": (
        "Öffnen darf hier niemand außer dem Scan-Benutzer, dem System und Administratoren."
    ),
    "permissions.reason.refused_here": "Ausdrücklich ausgesperrt: {who}.",
    "permissions.reason.uncovered": (
        "Kommen ins Gedächtnis, dürfen diesen Ordner aber nicht öffnen: {who}."
    ),
    "permissions.reason.not_refused": (
        "Hier ausdrücklich ausgesperrt, am Gedächtnis aber nicht oder nicht wirksam (die Sperre"
        " steht dort hinter einer Erlaubnis oder gilt nur für den Ordner selbst): {who}."
    ),
    "permissions.reason.unknown_account": (
        "Ein Konto ohne Namen kann der Scan-Benutzer selbst sein. Tragen Sie ihn dann hier auch"
        " einzeln mit Leserecht ein; was danach noch gemeldet wird, ist jemand anderes."
    ),
    "permissions.reason.exchange.uncovered": (
        "Kommen in den Briefkasten, dürfen das Gedächtnis aber nicht öffnen: {who}."
    ),
    "permissions.reason.exchange.not_refused": (
        "Am Gedächtnis ausdrücklich ausgesperrt, am Briefkasten aber nicht oder nicht wirksam (die"
        " Sperre steht dort hinter einer Erlaubnis oder gilt nur für den Ordner selbst): {who}."
    ),
    "permissions.reason.exchange.closed_above": (
        "{reason} Der Ordner {above} über dem Briefkasten lässt aber nicht jeden durch; wer ihn"
        " wirklich öffnen kann, ist nicht festzustellen."
    ),
    "permissions.reason.exchange.doubt.kinds": (
        "Am Briefkasten und am Gedächtnis stehen verschiedene Arten von Konten (örtliche und solche"
        " des Servers), sie lassen sich nicht vergleichen: {who}."
    ),
    "permissions.reason.exchange.doubt.creator_group": (
        "Neue Ordner im Briefkasten darf über den Eintrag ERSTELLERGRUPPE (S-1-3-1) auch die"
        " Hauptgruppe des Scan-Benutzers lesen; wer dazugehört, ist von hier aus nicht bekannt."
        " Entfernen Sie den Eintrag am Briefkasten, wenn er nicht gebraucht wird."
    ),
    "permissions.reason.exchange.doubt.order": (
        "Am Gedächtnis ausgesperrt: {who}. Am Briefkasten steht diese Sperre hinter einer"
        " Erlaubnis für andere; wer beiden angehört, kommt hinein. Setzen Sie die Sperre am Ordner"
        " des Briefkastens selbst."
    ),
    "permissions.reason.exchange.doubt.files": (
        "Dürfen das Gedächtnis auflisten, das Recht gilt aber nicht für die Dateien darin; ob sie"
        " die Dateien öffnen können, ist nicht festzustellen. In den Briefkasten kommen sie:"
        " {who}."
    ),
    "permissions.reason.doubt.owner": (
        "Ein Eintrag gilt dem Eigentümer des Ordners, und der ist von hier aus nicht bekannt"
        " ({who})."
    ),
    "permissions.reason.doubt.kinds": (
        "Am Gedächtnis und am Original stehen verschiedene Arten von Konten (örtliche und solche"
        " des Servers), sie lassen sich nicht vergleichen: {who}."
    ),
    "permissions.reason.doubt.creator_group": (
        "Neue Ordner im Gedächtnis darf über den Eintrag ERSTELLERGRUPPE (S-1-3-1) auch die"
        " Hauptgruppe des Scan-Benutzers lesen; wer dazugehört, ist von hier aus nicht bekannt."
        " Entfernen Sie den Eintrag am Gedächtnis, wenn er nicht gebraucht wird."
    ),
    "permissions.reason.doubt.order": (
        "Hier ausgesperrt: {who}. Am Gedächtnis steht diese Sperre hinter einer Erlaubnis für"
        " andere; wer beiden angehört, kommt hinein. Setzen Sie die Sperre am Gedächtnisordner"
        " selbst."
    ),
    "permissions.reason.doubt.files": (
        "Dürfen diesen Ordner auflisten, das Recht gilt aber nicht für die Dateien darin; ob sie"
        " die Dateien öffnen können, ist nicht festzustellen. Ins Gedächtnis kommen sie: {who}."
    ),
    "permissions.reason.closed_folder": (
        "Der Scan-Benutzer darf den Ordner nicht öffnen. Der Inhalt fehlt im Gedächtnis, der Name"
        " kann im Ordnerverzeichnis stehen."
    ),
    "permissions.reason.junction": "Verknüpfung; was in ihrem Ziel liegt, wurde nicht geprüft.",
    "permissions.reason.rights.no_folder": "Den Ordner gibt es nicht oder er ist nicht erreichbar.",
    "permissions.reason.rights.refused": (
        "Der Scan-Benutzer darf die Rechte dieses Ordners nicht lesen."
    ),
    "permissions.reason.rights.file_system": (
        "Einbindung vom Typ {detail}: Von hier aus sind die Rechte nicht zu lesen."
    ),
    "permissions.reason.rights.no_program": (
        "Das Programm `getcifsacl` fehlt; ohne es sind die Rechte auf dieser Freigabe nicht zu"
        " lesen."
    ),
    "permissions.reason.rights.server_list": (
        "Der Server hat keine auswertbare Rechteliste geliefert."
    ),
    "permissions.reason.rights.extended_list": (
        "Der Ordner hat eine erweiterte Rechteliste, die nicht ausgewertet wird."
    ),
    "permissions.reason.rights.entry": (
        "Die Rechteliste enthält Einträge, die nicht ausgewertet werden, oder ließ sich nicht"
        " deuten."
    ),
    "permissions.reason.rights.error": "Die Rechte ließen sich nicht lesen: {detail}",
    # --- Strukturtest (Ausgabe am Scan-Rechner) -----------------------------------------------
    "structure.notice.off": (
        "Der regelmäßige Strukturtest ist ausgeschaltet; von Hand geht er immer."
    ),
    "structure.notice.not_due": (
        "Strukturtest noch nicht fällig: Der neueste Bericht ist vom {last}; Abstand in"
        " Tagen: {days}."
    ),
    "structure.notice.finished": "Strukturtest fertig.",
    "structure.notice.impossible_by_interval": (
        "Der regelmäßige Strukturtest ist mit der Einstellung {config} nicht möglich. Den Grund"
        " nennt `vbkb structure`, von Hand gestartet."
    ),
    "structure.notice.volume_out_of_reach": (
        "Strukturtest nicht gelaufen: Ein eingetragenes Laufwerk ist nicht erreichbar oder ohne"
        " Inhalt. Welches, nennt `vbkb structure`, von Hand gestartet."
    ),
    "structure.notice.no_volume": (
        "Strukturtest nicht möglich: In der Einstellung ({config}) fehlt eine Datenquelle mit"
        " Laufwerk. Bitte tragen Sie beides ein."
    ),
    "structure.notice.no_work_dir": (
        "Strukturtest nicht gestartet: Der Arbeitsordner ist noch nicht eingerichtet. Nennen Sie"
        " mit `--report <Datei>`, wohin der vollständige Bericht soll."
    ),
    "structure.notice.report_without_folder": (
        "Strukturtest nicht gestartet: Den Ordner für den Bericht gibt es nicht: {folder}"
    ),
    "structure.notice.report_exists": (
        "Strukturtest nicht gestartet: {file} gibt es schon und wird nicht überschrieben. Nennen"
        " Sie mit `--report` eine neue Datei."
    ),
    "structure.notice.report_forbidden": (
        "Strukturtest nicht gestartet: {file} liegt im Gedächtnis oder auf einem angegebenen"
        " Laufwerk. Dorthin darf der Bericht nicht, nennen Sie mit `--report` einen anderen Ort."
    ),
    "structure.notice.report_not_writable": (
        "Strukturtest nicht gestartet: Der Bericht lässt sich hier nicht schreiben: {place}"
        " ({reason}). Nennen Sie mit `--report` einen anderen Ort."
    ),
    "structure.notice.report_written": "Vollständiger Bericht: {file}",
    "structure.notice.report_not_written": (
        "Der vollständige Bericht wurde nicht geschrieben: {place} ({reason})"
    ),
    "structure.reason.junction": "Verknüpfung, nicht geprüft",
    "structure.report.note": (
        "Nur Meldungen. Verdacht kann falsch sein, vor jedem Verschieben mit der Firma klären."
    ),
    "structure.report.verdict.not_checkable": (
        "Nicht prüfbar: Mindestens ein Ordner war nicht lesbar."
    ),
    "structure.report.verdict.open": "Noch offen: Etwas würde fehlen oder falsch gelesen.",
    "structure.report.verdict.explained": (
        "Alles erklärt. Bitte bestätigen Sie die Übersicht ‚So legen Sie ab‘."
    ),
    "structure.report.verdict.explained_without_cases": "Alles erklärt.",
    "structure.report.account": ("Bestandsrechnung: {files}, nur Namen gelesen, nichts geändert"),
    "structure.report.one_file": "{count} Datei",
    "structure.report.files": "{count} Dateien",
    "structure.report.one_case": "{count} Vorgang",
    "structure.report.cases": "{count} Vorgänge",
    "structure.report.in_cases": "in Akten ({cases})",
    "structure.report.in_free_folders": "nur durchsuchbar, in freien Ordnern ({count})",
    "structure.report.outside": "nicht eingelesen, weil so eingestellt",
    "structure.report.missing": "würden fehlen",
    "structure.report.outside_folders": (
        "Ausgenommen oder nur auf Anfrage: {count} Ordner. Dateien in ausgenommenen Ordnern sind "
        "nicht mitgezählt."
    ),
    "structure.report.section.filing": "So legen Sie ab (stimmt das?)",
    "structure.report.by_number": "erkannt an der Nummer",
    "structure.report.also_without_number": "mit oder ohne Nummer",
    "structure.report.without_numbers": "ohne Nummern",
    "structure.report.named_like": "heißen wie {examples}",
    "structure.report.example": "„{name}“ ({count})",
    "structure.report.usual": "darin meist {names}",
    "structure.report.placeholder.year": "[Jahr]",
    "structure.report.placeholder.number": "[Zahl]",
    "structure.report.no_common_structure": (
        "Kein gemeinsamer Aufbau: Verschobene Ordner erkennt der Test hier schlechter."
    ),
    "structure.report.section.missing": "Würde fehlen",
    "structure.report.section.wrong": "Würde falsch eingelesen",
    "structure.report.section.look": "Bitte ansehen",
    "structure.report.many_places": "an vielen Stellen",
    "structure.report.folders": "{count} Ordner: {names}",
    "structure.report.inside": "darin: {names}",
    "structure.report.also": "unter anderem: {names}",
    "structure.report.more": "und {count} weitere, siehe vollständiger Bericht",
    "structure.report.limit": (
        "Nicht erkennbar: ein einzelner Unterordner oder eine Datei im falschen Vorgang."
    ),
    "structure.sentence.same_name": (
        "Heißt wie ein anderes Laufwerk, das zuerst gelesen wird. Gleichnamige Ordner oder lose "
        "Dateien dieses zweiten Laufwerks können in der Suche fehlen."
    ),
    "structure.sentence.loose_files": "Lose Dateien, die in keinem Vorgang liegen.",
    "structure.sentence.subfolder_beside": (
        "Name wie ein üblicher Unterordner, liegt aber neben den Vorgängen."
    ),
    "structure.sentence.subfolder_beside_as_case": (
        "Name wie ein üblicher Unterordner, liegt aber neben den Vorgängen und würde als eigener "
        "Vorgang eingelesen."
    ),
    "structure.sentence.unknown_collection_folder": (
        "Darin liegen Vorgänge, als Sammelordner ist es aber nicht eingetragen."
    ),
    "structure.sentence.unknown_collection_folder_deeper": (
        "Darin liegen Vorgänge, aber tiefer als eingestellt."
    ),
    "structure.sentence.case_without_number": (
        "Innen aufgebaut wie ein Vorgang, aber die Nummer passt nicht."
    ),
    "structure.sentence.unknown_folder": (
        "Keine Regel passt, und es sieht nicht nach einem Vorgang aus."
    ),
    "structure.sentence.read_twice": "Dieselben Dateien würden mehrfach eingelesen.",
    "structure.sentence.not_given": (
        "Liegt neben den angegebenen Laufwerken und ist selbst nicht angegeben. Die Dateien darin "
        "sind nicht gezählt."
    ),
    "structure.sentence.in_itself": "Gleicher Name wie der Vorgang, in dem der Ordner liegt.",
    "structure.sentence.case_in_case": (
        "Wohl ein eigener Vorgang, liegt aber in einem anderen und käme in dessen Akte."
    ),
    "structure.sentence.copy_in_case": (
        "Wohl die Kopie eines anderen Vorgangs: gleicher Name, liegt aber in diesem und käme in "
        "dessen Akte."
    ),
    "structure.sentence.collection_folder_as_case": (
        "Würde als ein einziger Vorgang eingelesen, obwohl eigene Vorgänge darin liegen."
    ),
    "structure.sentence.collection_folder_as_case_deeper": (
        "Würde als ein einziger Vorgang eingelesen, obwohl eigene Vorgänge darin liegen."
    ),
    "structure.sentence.subfolder_as_case": (
        "Ein Ordner für den Fall fehlt, darum würden die Unterordner zu eigenen Vorgängen."
    ),
    "structure.sentence.case_as_free_folder": (
        "Sieht nach einem Vorgang aus, würde aber nur als freier Ordner eingelesen, ohne Akte."
    ),
    "structure.sentence.copy_as_free_folder": (
        "Wohl die Kopie eines Vorgangs: gleicher Name, liegt aber in einem freien Ordner."
    ),
    "structure.sentence.exists_twice": "Denselben Vorgang gibt es wohl noch an anderer Stelle.",
    "structure.sentence.level_too_high": (
        "Name wie bei den Ordnern weiter unten, liegt also wohl zu weit oben."
    ),
    "structure.sentence.level_too_low": (
        "Name wie bei den Ordnern weiter oben, liegt also wohl zu weit unten."
    ),
    "structure.sentence.no_case": (
        "Wohl kein Vorgang, sondern ein Büro- oder Musterordner, würde aber als Vorgang eingelesen."
    ),
    "structure.sentence.looks_different": (
        "Sieht anders aus als die übrigen Vorgänge: kein üblicher Unterordner oder ein anders "
        "geschriebener Name."
    ),
    "structure.suggestion.same_name": (
        "Geben Sie diesem zweiten Laufwerk einen eigenen Namen (name), nicht dem zuerst gelesenen."
    ),
    "structure.suggestion.loose_files": (
        "Legen Sie die Dateien in den passenden Vorgang, oder lassen Sie es so, wenn es Absicht "
        "ist."
    ),
    "structure.suggestion.subfolder_beside": (
        "Liegt der Ordner in einem Sammelordner, prüfen Sie zuerst dessen Zahl der Ebenen (depth). "
        "Stimmt die Einstellung, schieben Sie den Inhalt in den richtigen Vorgang zurück, oder "
        "nehmen Sie den Ordner aus, wenn er für alle gemeinsam ist."
    ),
    "structure.suggestion.subfolder_beside_as_case": (
        "Schieben Sie den Inhalt in den richtigen Vorgang zurück, oder nehmen Sie den Ordner aus, "
        "wenn er für alle gemeinsam ist."
    ),
    "structure.suggestion.unknown_collection_folder": (
        "Tragen Sie es als Sammelordner ein. Benennen Sie es nur um, wenn sich jemand beim Namen "
        "vertippt hat."
    ),
    "structure.suggestion.unknown_collection_folder_deeper": (
        "Prüfen Sie zuerst die Zahl der Ebenen (depth) beim Sammelordner darüber. Stimmt sie, "
        "schieben Sie die Vorgänge aus dem Ordner heraus neben ihn, oder nehmen Sie den Ordner "
        "aus, wenn sie nicht eingelesen werden sollen."
    ),
    "structure.suggestion.case_without_number": (
        "Prüfen Sie zuerst, ob das Muster in der Einstellung (number_pattern) diese Schreibweise "
        "kennt. Berichtigen oder ergänzen Sie die Nummer nur, wenn sie wirklich falsch ist oder "
        "fehlt."
    ),
    "structure.suggestion.unknown_folder": (
        "Prüfen Sie zuerst, ob das Muster (number_pattern) und die Sammelordner in der Einstellung "
        "zu Ihrer Ablage passen. Passen sie, nehmen Sie den Ordner aus oder lesen Sie ihn als "
        "freien Ordner ein. Fehlt einem Vorgang nur die Nummer, ergänzen Sie sie."
    ),
    "structure.suggestion.read_twice": (
        "Vergleichen Sie die Laufwerke der Datenquellen und fassen Sie eine davon enger."
    ),
    "structure.suggestion.not_given": (
        "Geben Sie es an, wenn es mitgelesen werden soll, oder lassen Sie es so, wenn es Absicht "
        "ist."
    ),
    "structure.suggestion.in_itself": (
        "Vergleichen Sie zuerst den Inhalt. Nur wenn der innere Ordner überflüssig ist, schieben "
        "Sie seinen Inhalt eine Ebene höher, ohne etwas zu überschreiben. Sonst lassen Sie es so."
    ),
    "structure.suggestion.case_in_case": (
        "Schieben Sie es dorthin zurück, wo es hingehört, oder lassen Sie es so, wenn es Absicht "
        "ist."
    ),
    "structure.suggestion.copy_in_case": (
        "Vergleichen Sie zuerst den Inhalt mit dem Original. Nur wenn es wirklich dasselbe ist, "
        "genügt das Original."
    ),
    "structure.suggestion.collection_folder_as_case": (
        "Tragen Sie es als Sammelordner ein, oder lassen Sie es so, wenn alles darin zu einem "
        "einzigen Vorgang gehört."
    ),
    "structure.suggestion.collection_folder_as_case_deeper": (
        "Prüfen Sie zuerst die Zahl der Ebenen (depth) beim Sammelordner darüber. Stimmt sie, "
        "schieben Sie die Vorgänge aus dem Ordner heraus neben ihn, oder lassen Sie es so, wenn "
        "alles darin zu einem einzigen Vorgang gehört."
    ),
    "structure.suggestion.subfolder_as_case": (
        "Prüfen Sie zuerst die Zahl der Ebenen (depth) beim zuständigen Sammelordner in der "
        "Einstellung. Stimmt sie, legen Sie einen Ordner für den Fall an und schieben Sie die "
        "üblichen Unterordner und die losen Dateien hinein, aber keine eigenen Vorgänge."
    ),
    "structure.suggestion.case_as_free_folder": (
        "Schieben Sie es zu den Vorgängen, oder lassen Sie es so, wenn es Absicht ist."
    ),
    "structure.suggestion.copy_as_free_folder": (
        "Vergleichen Sie zuerst den Inhalt mit dem Original. Nur wenn es wirklich dasselbe ist, "
        "genügt das Original."
    ),
    "structure.suggestion.exists_twice": (
        "Vergleichen Sie zuerst den Inhalt. Nur wenn es wirklich dasselbe ist, behalten Sie eine "
        "Stelle. Verschiedene Vorgänge lassen Sie so."
    ),
    "structure.suggestion.level_too_high": (
        "Schieben Sie es dorthin zurück, wo es hingehört, oder lassen Sie es so, wenn es Absicht "
        "ist."
    ),
    "structure.suggestion.level_too_low": (
        "Schieben Sie es dorthin zurück, wo es hingehört, oder lassen Sie es so, wenn es Absicht "
        "ist."
    ),
    "structure.suggestion.no_case": "Nehmen Sie es aus, wenn es wirklich kein Vorgang ist.",
    "structure.suggestion.looks_different": "Sehen Sie es sich kurz an.",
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
    "ai_report.legacy": "Archive: {filled} befüllt, {open} offen; {forecast}",
    "ai_report.legacy_cutoff": (
        "Archive: {filled} befüllt, {open} offen, {only_text} nur Volltext; {forecast}"
    ),
    "ai_report.abandoned": "Aufgegebene Akten:",
    "ai_report.abandoned_none": "Aufgegebene Akten: keine",
    "ai_report.forecast.nothing_open": "nichts offen",
    "ai_report.forecast.paused": "ruhen (ai.legacy_prepare ist aus)",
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
    "ai.category.legacy": "Archive",
    "ai.step.initial_fill": "Erstbefüllung",
    "ai.step.update": "Fortschreibung",
    "ai.step.refill": "Nachfüllen",
    "ai.step.key_facts": "Grundangaben",
    "ai.step.documents": "Stichwörter und Angaben",
    "ai.step.parties": "Beteiligte",
    "ai.step.findings": "Widersprüche einordnen",
    "ai.step.calibration": "Kalibrierung",
    "ai.forecast_nothing": "nichts offen",
    "ai.forecast_unknown": (
        "fertig in etwa: nicht abzuschätzen (keine Erstbefüllung in {days} Tagen)"
    ),
    "ai.forecast_day": "fertig in etwa 1 Tag",
    "ai.forecast_days": "fertig in etwa {days} Tagen",
    # --- KI: Seite „KI-Kontingent“ (Kern-Teil) und ihre Karte auf der Startseite --------------
    "web.ai.title": "KI-Kontingent",
    "web.ai.manifest": "Füllstand, laufende Arbeit, was wartet, Archive",
    "web.ai.subline": "Was die KI des Scan-Rechners verbraucht und was als Nächstes ansteht",
    "web.ai.condition_ok": "Der KI-Prozess läuft.",
    "web.ai.condition_running_not": "Der KI-Prozess läuft nicht — es wird nichts aufbereitet.",
    "web.ai.without_connector": "KI abgeschaltet: kein KI-Anschluss eingestellt (ai.connector).",
    "web.ai.running": "Läuft gerade",
    "web.ai.running_none": "Gerade läuft keine KI-Sitzung.",
    "web.ai.since": "seit {time}",
    "web.ai.naechstes": "Als Nächstes",
    "web.ai.requests": "Anforderungen",
    "web.ai.open": "{count} offen",
    "web.ai.size": "{kb} KB",
    "web.ai.wait": "wartet: {reason}",
    "web.ai.wait_until": "wartet bis {time}: {reason}",
    "web.ai.maintenance": "Pflege",
    "web.ai.parties": "{count} Beteiligte nachzuholen",
    "web.ai.initial_fill_wait": "Archive warten: {reason}",
    "web.ai.initial_fill_wait_until": "Archive warten bis {time}: {reason}",
    "web.ai.legacy": "Archive",
    "web.ai.legacy_rests": (
        "Archive ruhen, soweit sie noch nie aufbereitet wurden; ihre Akten werden nicht von selbst "
        "aufbereitet (ai.legacy_prepare ist aus)."
    ),
    "web.ai.legacy_state": "{filled} befüllt, {open} offen; {forecast}",
    "web.ai.legacy_state_cutoff": (
        "{filled} befüllt, {open} offen, {only_text} nur Volltext; {forecast}"
    ),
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
        "fehlen. Bitte einmal anfordern, dass der Vorgang neu gelesen wird. Kommt diese Zeile "
        "danach wieder, bitte den Administrator informieren."
    ),
    "side_sheets.errors.many": (
        "Nicht ausgewertet: {count} Dokumente oder Notizen. Die Auswertung dieser Akte ist zweimal "
        "gescheitert ({at:%d.%m.%Y}, {reason}) und ruht deshalb. Stichwörter und Angaben daraus "
        "fehlen. Bitte einmal anfordern, dass der Vorgang neu gelesen wird. Kommt diese Zeile "
        "danach wieder, bitte den Administrator informieren."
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
        "Der Inhalt von {archive} fehlt in der Akte {dossier} — die gepackte Datei war beim "
        "Einlesen nicht lesbar."
    ),
    "reconcile.sentence.free_folder_without_folder": (
        "Zu den Inhalten von {dossier} im Gedächtnis gibt es auf dem Server keinen freigegebenen "
        "Ordner mehr — sie sind weiter durchsuchbar."
    ),
    "reconcile.sentence.loose_files": (
        "Im Bereich {type} liegen Dateien neben den Vorgängen statt darin (Dateien: {files}, "
        "Orte: {places}) — sie werden nicht eingelesen, die Suche findet sie nicht."
    ),
    "reconcile.extra.at_the_top": "ganz oben",
    "reconcile.extra.more_places": "und {count} weitere",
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
        "Ein Mitarbeiter sagt, ob der Ordner gelöscht, umbenannt oder verschoben wurde. Nennt "
        "die Meldung einen Ordner, prüft er zuerst, ob es derselbe Vorgang ist; wenn nicht, "
        "überträgt er nichts dorthin. Hat der Ordner jetzt eine neue Akte, übernimmt er die "
        "Einträge aus der Datei _Notes.md der alten Akte in die der neuen."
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
        "Liegen in dem Ordner mehrere Vorgänge, zum Beispiel in einem Jahres- oder Archivordner, "
        "trägt der Administrator ihn auf der Seite „Datenquellen“ unter „Sammelordner“ ein; "
        "umbenannt wird er dann nicht. Liegt darin nur versehentlich ein Vorgang, schiebt ein "
        "Mitarbeiter ihn eine Ebene höher. Ist der Ordner selbst ein Vorgang, benennt er ihn so "
        "um, dass er mit der Vorgangsnummer beginnt. Soll er nicht gelesen werden, gehört er "
        "unter „Ausgenommene Ordner“."
    ),
    "reconcile.fix.number_multiple": (
        "Ein Mitarbeiter sieht nach, ob ein Ordner eine Kopie ist oder die Nummer versehentlich "
        "zweimal vergeben wurde. Gehören die Ordner zu verschiedenen Mandanten oder Jahren, ist "
        "nichts zu tun."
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
        "Das geht an den Administrator: die gepackte Datei muss neu eingelesen werden. "
        "Bis dahin vor einem Zitat daraus das Original öffnen."
    ),
    "reconcile.fix.archive_unreadable": (
        "Ein Mitarbeiter prüft, ob die gepackte Datei auf dem Server beschädigt oder mit Kennwort "
        "geschützt ist, und legt eine lesbare Fassung ab; beim nächsten Einlesen kommt ihr Inhalt "
        "in die Akte."
    ),
    "reconcile.fix.free_folder_without_folder": (
        "Der Ordner ist gesperrt oder entfernt, oder sein Laufwerk ist nicht mehr eingetragen. "
        "Soll der Inhalt weg, sichert die KI am Scan-Rechner nach Rückfrage von Hand abgelegte "
        "Notizen und Dateien und nimmt ihn aus dem Gedächtnis. Im Arbeitsordner entfernt sie unter "
        "„manifests“ auch alle Dateien, deren erste Zeile diesen Ordner oder einen darunter nennt; "
        "sonst kommt die Meldung wieder. War es ein Versehen, wird die Sperre aufgehoben oder das "
        "Laufwerk wieder eingetragen."
    ),
    "reconcile.fix.loose_files": (
        "Ein Mitarbeiter legt, was zu einem Vorgang gehört, in dessen Ordner; beim nächsten "
        "Einlesen kommt es in die Akte. Was zu keinem gehört, kann liegen bleiben, es steht dann "
        "nur auf dem Server."
    ),
    # --- Nacht-Abgleich: Bericht `Reconcile_<date>.md` ---------------------------------------
    "reconcile.report.title": "Abgleich {date}",
    "reconcile.report.begin": "Beginn: {time}",
    "reconcile.report.end": "Ende: {time}",
    "reconcile.report.duration_server": "Dauer Server-Ordner: {seconds} s",
    "reconcile.report.duration_dossiers": "Dauer Akten: {seconds} s",
    "reconcile.report.folder": "Ordner: {count}",
    "reconcile.report.dossiers": "Akten: {count}",
    "reconcile.report.account": (
        "Bestand: {case_files} Dateien in {cases} Vorgängen, {free_files} in {free_folders} freien "
        "Ordnern; absichtlich draußen {outside} Ordner; übrig {loose} lose Dateien und {unknown} "
        "unbekannte Ordner; noch nicht eingelesen {not_read} Ordner"
    ),
    "reconcile.report.account_limit": (
        "Ohne Nummern gilt jeder Ordner als Vorgang; übrig bleiben dort nur lose Dateien."
    ),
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
    "cli.structure.help": (
        "Strukturtest vor dem ersten Einlesen: Was würde fehlen? Liest nur Namen, ändert nichts."
    ),
    "cli.permissions.help": (
        "Rechteprüfung: Wer darf Ordner und Gedächtnisse öffnen, und liest ein Bereich fremde"
        " Ordner mit? Ändert nichts."
    ),
    "cli.check.help": "Anpassung, Pakete, KI-Anschluss, Programme und Orte prüfen; ändert nichts.",
    "cli.set.help": (
        'Einen Wert der Anpassung setzen: <schlüssel> <wert> --reason "…"; danach prüfen. '
        "Mit --preview nur zeigen, was es für fertige Akten heißt."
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
    "cli.set.preview": "Vorschau, nichts geschrieben: {setting} = {value}",
    "cli.set.orders": "Auftrag „neu befüllen“ in dossier.refill: {parts}",
    "cli.set.refill_how": (
        "Was bleibt, lässt sich neu befüllen, das kostet KI-Kontingent. Dafür mit vbkb set den "
        "Wert von dossier.refill setzen: {value}"
    ),
    "cli.set.refill_later": (
        "Was bleibt, lässt sich danach neu befüllen, das kostet KI-Kontingent. Wie, sagt "
        "vbkb set nach dem Setzen."
    ),
    "refill.group.quota": "Das schreibt die KI in fertigen Akten neu, es kostet KI-Kontingent:",
    "refill.group.free": "Das geht ohne KI, sobald die Seiten neu gebaut werden:",
    "refill.group.keep": (
        "Das bleibt in fertigen Akten, wie es ist, bis Sie „neu befüllen“ auslösen:"
    ),
    "refill.line": "{parts}: {text}",
    "refill.part.snippet": "„{title}“ ({part})",
    "refill.part.header": "Kopf der Akte",
    "refill.part.page": "Projektseite",
    "refill.reason.type": (
        "Ein Feld hat eine andere Art. Neu geschrieben wird in allen fertigen Akten."
    ),
    "refill.reason.field_new": (
        "Ein Feld ist neu oder hat einen neuen technischen Namen. Neu geschrieben wird in allen "
        "fertigen Akten."
    ),
    "refill.reason.field_moved": (
        "Ein Feld ist von einer anderen Stelle hierher gewandert. Neu geschrieben wird in allen "
        "fertigen Akten."
    ),
    "refill.reason.ordered": (
        "„Neu befüllen“ ist ausgelöst. Neu geschrieben wird in allen fertigen Akten."
    ),
    "refill.reason.new_part": (
        "Der Schnipsel ist neu. Die KI füllt ihn in allen fertigen Akten nach."
    ),
    "refill.reason.first_facts": (
        "Der Schnipsel kommt jetzt aus den Angaben je Dokument. Neu geschrieben wird in allen "
        "fertigen Akten."
    ),
    "refill.reason.with_facts": (
        "Wird in allen fertigen Akten mitgeschrieben, weil die KI einen anderen Schnipsel „KI aus"
        " den Angaben“ neu schreibt."
    ),
    "refill.reason.type_unfit": (
        "Ein Feld hat eine andere Art, zu der der alte Inhalt nicht passt. Neu geschrieben wird "
        "nur in Akten, in denen das Feld gefüllt ist."
    ),
    "refill.reason.terms_removed": (
        "Ein Begriff ist nicht mehr erlaubt. Akten, in denen er steht, füllt die KI von selbst "
        "nach. Die übrigen bleiben, wie sie sind."
    ),
    "refill.reason.instruction": "Die Anweisung an die KI ist geändert.",
    "refill.reason.value_list": "Die erlaubten Begriffe sind geändert.",
    "refill.reason.source": "Die Herkunft ist geändert.",
    "refill.reason.order": "Die Reihenfolge ist geändert.",
    "refill.reason.title": "Die Überschrift ist geändert.",
    "refill.reason.caption": "Eine Beschriftung ist geändert.",
    "refill.reason.in_header": "Geändert ist, was auch im Kopf der Akte steht.",
    "refill.reason.field_removed": "Ein Feld ist entfernt. Es verschwindet von der Seite.",
    "refill.reason.part_removed": "Der Schnipsel ist entfernt. Er verschwindet von der Seite.",
    "refill.reason.page": "Aufbau, feste Texte oder Programmblöcke der Seite sind geändert.",
    "refill.note.reads_documents": (
        "Das ist der erste Schnipsel „KI aus den Angaben“. Die KI liest dafür zuerst die Angaben "
        "aus allen Dokumenten aller Akten. Das kostet weit mehr Kontingent als der Schnipsel "
        "selbst."
    ),
    "refill.note.facts_together": (
        "Schreibt die KI in einer Akte einen Schnipsel „KI aus den Angaben“ neu, schreibt sie "
        "dort alle Schnipsel dieser Herkunft neu."
    ),
    "refill.note.emptied": (
        "Bis die KI dran war, bleibt an diesen Stellen der bisherige Text stehen. Passt er nicht "
        "mehr zum Aufbau, steht dort „noch nicht erfasst“."
    ),
    "refill.note.nothing": "Für fertige Akten ändert sich nichts.",
    "refill.note.invalid": (
        "Der Aufbau ist so noch nicht gültig. Bis er es ist, baut das Programm keine Projektseite"
        " neu und führt keinen Auftrag „neu befüllen“ aus."
    ),
    "refill.note.waiting": (
        "Hierfür steht schon ein Auftrag „neu befüllen“ da: {parts}. Ist er noch nicht erledigt, "
        "wird der Teil trotzdem neu geschrieben."
    ),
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
    # --- Commands: `vbkb admin` ---
    "cli.admin.help": "Verwaltung im Browser öffnen (nur an diesem Rechner).",
    "cli.admin.running": "Verwaltung läuft — nur an diesem Rechner erreichbar: {address}",
    "cli.admin.end_hint": (
        "Beenden: Knopf auf der Seite, Strg+C hier oder {minutes} Minuten ohne Bedienung."
    ),
    "cli.admin.no_access": "Kein Zugang. Die Verwaltung mit vbkb admin öffnen.",
    "cli.admin.backup.restored": "Sicherung vom {time:%d.%m.%Y %H:%M:%S} zurückgespielt",
    "cli.admin.backup.before": (
        "Automatisch vor dem Zurückspielen der Sicherung vom {time:%d.%m.%Y %H:%M:%S}"
    ),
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
    "number.thousands_mark": ".",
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
    "config_reference.type.day": "Tag (JJJJ-MM-TT, leer = keiner)",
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
    # Parts of the explanations below that the admin interface leaves out: it says them itself.
    "config_reference.hint.setup_again": (
        " Führen Sie nach dem Ändern die Einrichtung erneut aus, sonst weckt der alte Plan."
    ),
    "config_reference.hint.setup_again_mode": (
        " Führen Sie nach dem Ändern die Einrichtung erneut aus, sonst wird der Rechner nicht oder "
        "nach dem alten Plan geweckt."
    ),
    "config_reference.hint.weekdays": " (0 = Montag … 6 = Sonntag)",
    # --- Einstellungen: Erklärungen (Beipackzettel) ------------------------------------------
    "config.language": (
        "Sprache aller Anzeigen (Seiten, Mails, Befehle); eine Sprache je Installation."
    ),
    "config.company.name": (
        "Eigener Firmenname in Seiten und KI-Aufträgen, damit die KI den eigenen Briefkopf nicht "
        "für den Auftraggeber hält."
    ),
    "config.company.page_title": (
        "Steht oben auf der Übersicht für die Mitarbeiter. Leer = der Text der eingestellten "
        "Sprache."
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
        "Dieses Programm öffnet RAR, 7z und seltene ZIP-Arten; andere ZIP- und TAR-Dateien liest "
        "der Scan-Rechner selbst (libarchive: unter Windows `tar.exe`, unter Linux `bsdtar`)."
    ),
    "config.machine.worker": "Gleichzeitige Leser beim Einlesen; 0 = alle Kerne.",
    "config.machine.admin_idle_min": (
        "Minuten ohne Bedienung, nach denen sich die Verwaltung (vbkb admin) beendet."
    ),
    "config.storage.sources": (
        "Je Vorgangsart eine Quelle mit ihrer Namensregel; ohne Quelle wird nichts erfasst."
    ),
    "config.storage.blocklist": "Ordner, die nie eingelesen werden; Einträge macht nur ein Mensch.",
    "config.structure.office_words": (
        "Nur für den Strukturtest: Ordner mit diesen Wörtern im Namen meldet er. Es zählt das "
        "ganze Wort, mit * am Ende auch jedes Wort, das so beginnt. Gelesen wird trotzdem "
        "alles, was nicht ausgenommen ist."
    ),
    "config.structure.template_words": (
        "Nur für den Strukturtest: Ordner mit diesen Wörtern im Namen meldet er. Es zählt das "
        "ganze Wort, mit * am Ende auch jedes Wort, das so beginnt. Gelesen wird trotzdem "
        "alles, was nicht ausgenommen ist."
    ),
    "config.structure.check_enabled": (
        "Der Scan-Rechner wiederholt den Strukturtest von selbst im eingestellten Abstand. Er "
        "liest dabei alle Datei- und Ordnernamen bis ganz unten; auf einem großen Datenserver "
        "dauert das lange. Von Hand geht der Test immer, auch wenn das hier aus ist."
    ),
    "config.structure.check_every_days": (
        "Der Strukturtest läuft wieder, wenn der neueste Bericht so viele Tage alt ist. Wählen Sie "
        "eher einen großen Abstand: Auf einem großen Datenserver dauert der Test lange."
    ),
    "config.times.quiet_window_start": (
        "Ab dieser Stunde (0–23) läuft im Dauerbetrieb die schwere Arbeit. Im Energiesparmodus "
        "richten sich danach die nächtlichen Weckzeiten, solange es keine eigene Archivzeit "
        "gibt.{setup_again}"
    ),
    "config.times.quiet_window_end": (
        "Bis zu dieser Stunde (0–23) läuft im Dauerbetrieb die schwere Arbeit; gleich dem Beginn = "
        "kein nächtliches Fenster, nur Ruhetage und Feiertage. Im Energiesparmodus richten sich "
        "danach die nächtlichen Weckzeiten, solange es keine eigene Archivzeit gibt.{setup_again}"
    ),
    "config.times.rest_days": (
        "Wochentage, die ganztägig Ruhefenster sind{weekdays}; alle sieben = "
        "Energiesparmodus.{setup_again_mode}"
    ),
    "config.times.holiday": "Tage (JJJJ-MM-TT), die wie Ruhetage ganztägig Ruhefenster sind.",
    "config.times.legacy_window_start": (
        "Ab dieser Stunde (0–23) bearbeitet die KI die Archive; gleich dem Ende = keine eigene "
        "Zeit, dann gilt das Ruhefenster mit seinen Ruhetagen. Im Energiesparmodus richten sich "
        "nach einer eigenen Archivzeit auch die nächtlichen Weckzeiten.{setup_again}"
    ),
    "config.times.legacy_window_end": (
        "Bis zu dieser Stunde (0–23) bearbeitet die KI die Archive; gleich dem Beginn = keine "
        "eigene Zeit, dann gilt das Ruhefenster mit seinen Ruhetagen. Im Energiesparmodus richten "
        "sich nach einer eigenen Archivzeit auch die nächtlichen Weckzeiten.{setup_again}"
    ),
    "config.times.legacy_rest_days": (
        "An diesen Wochentagen{weekdays} und an Feiertagen gilt eine eigene Archivzeit ganztägig; "
        "alle sieben = rund um die Uhr. Im Energiesparmodus gilt an diesen Wochentagen, nicht an "
        "Feiertagen, der Weckabstand für freie Tage, auch ohne eigene Archivzeit.{setup_again}"
    ),
    "config.times.tick_s": (
        "So viele Sekunden wartet der Dienst nach einer Runde bis zur nächsten, auch im "
        "Energiesparmodus. Bleibt sein Lebenszeichen sechs solche Abstände aus, zeigt die "
        "Startseite das rot; geplante Schlafzeit zählt nicht mit."
    ),
    "config.times.daemon_stuck_min": (
        "Läuft der Dienst eines Zusatzmoduls länger als so viele Minuten am Stück, gilt er als "
        "hängend. Der Scan-Rechner meldet dann eine Störung."
    ),
    "config.times.daemon_s": (
        "Alle so viele Sekunden starten die Dienste der Zusatzmodule, etwa der Abruf von Fragen. "
        "Das gilt immer, unabhängig vom Abstand der Runden."
    ),
    "config.times.wake_every_h": (
        "So viele Stunden liegen an Arbeitstagen zwischen zwei Weckzeiten am Tag; 0 = dann nie "
        "wecken. Wirkt nur im Energiesparmodus; Arbeitstage sind alle Tage außer den freien Tagen "
        "der Archivzeit.{setup_again}"
    ),
    "config.times.wake_free_day_every_h": (
        "So viele Stunden liegen an den freien Tagen der Archivzeit zwischen zwei Weckzeiten am "
        "Tag; 0 = dann nie wecken. Wirkt nur im Energiesparmodus; Feiertage zählen hier wie jeder "
        "andere Wochentag.{setup_again}"
    ),
    "config.times.wake_night_every_h": (
        "So viele Stunden liegen nachts zwischen zwei Weckzeiten, an allen Tagen und gezählt ab "
        "Beginn der Nacht; 0 = nachts nie wecken. Wirkt nur im Energiesparmodus; Nacht ist die "
        "eigene Archivzeit, ohne sie das Ruhefenster.{setup_again}"
    ),
    "config.times.wake_window_start": (
        "Die erste Weckzeit am Tag, an Arbeitstagen und freien Tagen; von ihr an zählt der "
        "eingestellte Abstand. Wirkt nur im Energiesparmodus.{setup_again}"
    ),
    "config.times.wake_window_end": (
        "Am Tag wird nur vor dieser Stunde geweckt; gleich der ersten Weckzeit = rund um die Uhr. "
        "Wirkt nur im Energiesparmodus; geht die Zeit über Mitternacht, gilt danach weiter der "
        "Abstand des Tages, an dem sie begann.{setup_again}"
    ),
    "config.times.afterglow_min": (
        "So viele Minuten bleibt der Rechner nach der Arbeit eines Zusatzmoduls wach, etwa für "
        "Rückfragen. Wirkt nur im Energiesparmodus, unter Linux auch im Dauerbetrieb."
    ),
    "config.times.active_days": (
        "Ohne Änderung in so vielen Tagen zählt ein Vorgang zu den Archiven. Aktive Vorgänge "
        "bearbeitet die KI zuerst."
    ),
    "config.times.overview_days": (
        "Zeitraum des Aktivitätslogs auf der Übersicht für die Mitarbeiter, in Tagen."
    ),
    "config.times.incident_days": (
        "So viele Tage steht Behobenes grün in den Vorkommnissen der Übersicht für die Mitarbeiter."
    ),
    "config.reconcile.report_keep": (
        "So viele neueste Berichte des Nacht-Abgleichs bleiben liegen; ältere werden gelöscht."
    ),
    "config.reconcile.old_starting_at_days": (
        "Treffer des Nacht-Abgleichs, die seit so vielen Tagen bestehen, stehen auf der Startseite "
        "zugeklappt."
    ),
    "config.permissions.check_enabled": (
        "Der Scan-Rechner vergleicht regelmäßig, wer die Ordner und die Gedächtnisse der Bereiche "
        "öffnen darf, und meldet Abweichungen. Er ändert keine Rechte. Einschalten in einem "
        "Bereich genügt: Geprüft werden immer alle Bereiche. Von Hand geht die Prüfung immer, auch "
        "wenn das hier aus ist."
    ),
    "config.permissions.check_every_days": (
        "Die Rechteprüfung läuft wieder, wenn der neueste Bericht so viele Tage alt ist; 1 = jeden "
        "Tag. Ist sie in mehreren Bereichen eingeschaltet, gilt der kleinste Abstand."
    ),
    "config.suspicion.last": (
        "So viele der letzten Leseversuche werden betrachtet, gleich wann sie waren; gibt es noch "
        "nicht so viele, wird nicht geprüft."
    ),
    "config.suspicion.share_percent": (
        "Mehr gescheiterte unter den letzten Leseversuchen als dieser Anteil in Prozent lösen die "
        "Warnung „Verdacht auf Verschlüsselung“ aus."
    ),
    "config.ai.connector": (
        "Über dieses Modul erreicht der Scan-Rechner die KI; leer = KI abgeschaltet."
    ),
    "config.ai.quota": (
        "Dieses Modul entscheidet, wann die KI starten darf. Vorgabe budget = Kostengrenze in "
        "Dollar je Tag und Monat."
    ),
    "config.ai.legacy_prepare": (
        "Die KI bereitet ruhende Vorgänge ohne Akte von selbst auf. Ist das aus, bekommt ein "
        "solcher Vorgang nur dann eine Akte, wenn jemand sie anfordert oder wenn sich im Vorgang "
        "etwas ändert und die KI ihn rechtzeitig schafft: Nach einer Änderung kommt er nur dran, "
        "solange er als aktiv gilt (Vorgabe: 7 Tage), danach ruht er wieder."
    ),
    "config.ai.legacy_prepare_from": (
        "Stichtag für Akten: Ruhende Vorgänge ohne Akte, deren neueste Datei vor diesem Tag "
        "zuletzt geändert wurde, bereitet die KI nicht von selbst auf. Ihr Volltext bleibt "
        "erhalten, in der Suche über alle Akten fehlen sie aber. Fertige Akten pflegt die KI "
        "weiter. Kommt eine Datei ab dem Stichtag dazu, bekommt der Vorgang eine Akte. Es zählt "
        "das Änderungsdatum der Datei, nicht der Name des Ordners. Leer gilt "
        "kein Stichtag. Wirkt nur, solange die KI ruhende Vorgänge von selbst aufbereitet."
    ),
    "config.ai.deadline_s": (
        "Dauert eine KI-Sitzung länger als so viele Sekunden, wird sie abgebrochen und gilt als "
        "gescheitert."
    ),
    "config.ai.core_document_max_kb": (
        "So viele KB Text aus den Kerndokumenten bekommt die KI je Sitzung höchstens. Was nicht "
        "hineinpasst, folgt in der nächsten Sitzung. Für Modelle mit kleinem Textfenster "
        "höchstens 100 eintragen."
    ),
    "config.ai.skill_initial_fill": (
        "Skill, nach dem die KI eine Akte erstmals schreibt; `{{tag}}` = Firmenschlagwort. "
        "Vorgabe: aus der Sprachdatei."
    ),
    "config.ai.skill_refresh": (
        "Skill, nach dem die KI eine Akte fortschreibt; `{{tag}}` = Firmenschlagwort. "
        "Vorgabe: aus der Sprachdatei."
    ),
    "config.ai.new_check_min": (
        "Darf eine KI-Sitzung nicht starten und ist keine Uhrzeit genannt, fragt der Scan-Rechner "
        "nach so vielen Minuten erneut. Lässt die gewählte Rechenweise mehrere Akten "
        "gleichzeitig zu, fragt er schon, sobald eine davon fertig ist."
    ),
    "config.ai.calibration.example.always_ingest": (
        "Diese Beispiele für „Ordner immer einzeln lesen“ sieht die KI bei der Kalibrierung; leer "
        "= die ersten drei der Liste."
    ),
    "config.ai.calibration.example.series_folder": (
        "Diese Beispiele für „Ordner mit Massendaten“ sieht die KI bei der Kalibrierung; leer = "
        "die ersten drei der Liste."
    ),
    "config.ai.calibration.example.never_series_file_word": (
        "Diese Beispiele für „Dateiname: nie Serie“ sieht die KI bei der Kalibrierung; leer = die "
        "ersten drei der Liste."
    ),
    "config.ai.calibration.example.series_file_word": (
        "Diese Beispiele für „Dateiname: Serie“ sieht die KI bei der Kalibrierung; leer = die "
        "ersten drei der Liste."
    ),
    "config.ai.calibration.example.core_documents": (
        "Diese Beispiele für „Kerndokumente“ sieht die KI bei der Kalibrierung; leer = die ersten "
        "drei der Liste."
    ),
    "config.ai.calibration.example.protocol_folder": (
        "Diese Beispiele für „Ordner mit Protokollen“ sieht die KI bei der Kalibrierung; leer = "
        "die ersten drei der Liste."
    ),
    "config.ai.calibration.example.image_folder": (
        "Diese Beispiele für „Bilderordner“ sieht die KI bei der Kalibrierung; leer = die ersten "
        "drei der Liste."
    ),
    "config.ai.calibration.example.own_tasks_extensions": (
        "Ohne Wirkung: Für „Endungen eigener Erzeugnisse“ schlägt die Kalibrierung nichts vor."
    ),
    "config.ai.calibration.example.mail_extensions": (
        "Ohne Wirkung: Für „Endungen von Mails“ schlägt die Kalibrierung nichts vor."
    ),
    "config.ai.calibration.example.ignore_file_names": (
        "Ohne Wirkung: Für „Nie erfasste Dateien“ schlägt die Kalibrierung nichts vor."
    ),
    "config.read.always_ingest": (
        "Dateien in Ordnern, deren Weg einen dieser Wortteile enthält, werden nie zu Serien "
        "zusammengefasst."
    ),
    "config.read.series_folder": (
        "Enthält der Weg eines Ordners einen dieser Wortteile, genügen darin weniger gleichartige "
        "Dateien für eine Serie."
    ),
    "config.read.never_series_file_word": (
        "Wörter im Dateinamen, die eine Datei nie zur Serie machen."
    ),
    "config.read.series_file_word": (
        "Steht eines dieser Wörter im Dateinamen, genügen weniger gleichartige Dateien für eine "
        "Serie."
    ),
    "config.read.core_documents": (
        "Begriffe der Kerndokumente in Rangfolge; aus ihnen entsteht die Akte."
    ),
    "config.read.protocol_folder": (
        "Wortteile von Ordnernamen; Dateien darin stehen in der Liste der Protokolle und Bilder, "
        "wenn sie eingeschaltet ist."
    ),
    "config.read.image_folder": (
        "Ganze Ordnernamen; Dateien darin stehen in der Liste der Protokolle und Bilder, wenn sie "
        "eingeschaltet ist."
    ),
    "config.read.own_tasks_extensions": (
        "In Dateien mit diesen Endungen wird nicht nach Beteiligten gesucht; leer = keine Ausnahme."
    ),
    "config.read.mail_extensions": "Endungen von Mails: nie Serie, Auszug mit Kopfzeilen.",
    "config.read.ignore_file_names": "Dateinamen, die nie erfasst werden (Groß/klein egal).",
    "config.read.own_tasks_folder": (
        "In Ordnern mit diesem Namensanfang wird nicht nach Beteiligten gesucht; leer = keine "
        "Ausnahme."
    ),
    "config.read.own_tasks_files": (
        "In Dateien mit diesem Namensanfang wird nicht nach Beteiligten gesucht; leer = keine "
        "Ausnahme."
    ),
    "config.read.phases": (
        "Steht einer der Wortteile im Weg einer Datei mit Text, zeigt der Dokumentindex bei ihr "
        "das Kürzel der Phase. Es zählt die erste passende."
    ),
    "config.read.series_enabled": (
        "Aus: Jede Datei steht einzeln in der Akte. Sinnvoll, wenn gleich benannte Dateien "
        "verschiedenen Inhalt haben, etwa bei Kanzlei oder Steuerbüro."
    ),
    "config.read.threshold_series": (
        "Liegen so viele gleichartige Dateien in einem Ordner, prüft der Scan-Rechner an einer "
        "Stichprobe, ob sie eine Serie sind. Dateiarten, aus denen er keinen Text liest, sind dann "
        "gleich eine Serie."
    ),
    "config.read.threshold_series_folder": (
        "So viele gleichartige Dateien genügen in Ordnern mit Massendaten und bei Dateinamen, die "
        "auf eine Serie deuten."
    ),
    "config.read.series_sample": (
        "So viele Dateien vergleicht das Einlesen, um zu prüfen, ob sie dasselbe Formular sind."
    ),
    "config.read.series_similar": (
        "Ähneln sich die Texte der Stichprobe weniger als dieser Wert (0–1), ist es keine Serie; 0 "
        "= nie ablehnen. Deutet der Ordner oder Dateiname auf eine Serie, bleibt es trotzdem eine."
    ),
    "config.read.series_outlier_share": (
        "Über diesem Anteil an Seriendateien sind Einzeldateien im Ordner Ausreißer."
    ),
    "config.read.ocr_language": "Sprache(n) der Texterkennung, etwa deu oder deu+pol.",
    "config.read.ocr_pages": (
        "Von den Seiten ohne eigenen Text liest die Texterkennung je Datei höchstens so viele; "
        "0 = ohne Grenze. Nach dem Erhöhen werden nur die abgeschnittenen Dateien neu gelesen."
    ),
    "config.read.deadline_page_s": (
        "Dauert die Erkennung einer gescannten Seite länger als so viele Sekunden, wird die Seite "
        "ausgelassen und im Volltextblatt genannt."
    ),
    "config.read.ocr_max_edge_inch": (
        "Ist die erste Seite eines Scans an einer Kante länger als so viele Zoll, gilt er als Plan "
        "und bekommt keine Texterkennung."
    ),
    "config.read.scan_threshold_char": (
        "Hat eine PDF-Seite weniger echte Zeichen als hier steht, liest die Texterkennung sie."
    ),
    "config.read.text_max_char": (
        "So viele Zeichen Text je Dokument werden gelesen; was danach kommt, fehlt."
    ),
    "config.read.xlsx_max_lines": (
        "Hat eine Tabellenmappe mehr Zeilen mit Inhalt als hier steht, wird sie nicht gelesen, nur "
        "als Massendaten vermerkt."
    ),
    "config.read.plain_text_max_bytes": (
        "Von Klartextdateien werden höchstens so viele Byte gelesen; der Rest fehlt."
    ),
    "config.read.deadline_text_s": (
        "Dauert der Auszug des Textes aus einem PDF länger als so viele Sekunden, wird abgebrochen."
    ),
    "config.read.deadline_soffice_s": (
        "Dauert die Umwandlung einer alten Word-Datei länger als so viele Sekunden, wird sie "
        "abgebrochen."
    ),
    "config.read.index_group_starting_at": (
        "So viele Dateien ohne Text mit gleicher Endung stehen je Ordner in einer Zeile statt "
        "einzeln; 0 = nie."
    ),
    "config.read.index_group_names": "So viele Namen je Gruppe im Dokumentindex nennen.",
    "config.dossier.page": (
        "Abschnitte der Projektseite in Reihenfolge; die Liste ersetzt die Vorgabe ganz."
        " Vorgabe: aus der Sprachdatei."
    ),
    "config.dossier.header_fields": (
        "Diese Felder füllt die KI im Kopf jeder Akte; möglich sind die Arten text, value und date."
    ),
    "config.dossier.value_lists": (
        "Listen erlaubter Begriffe, auf die Felder der Arten value und values verweisen. Vorgabe: "
        "aus der Sprachdatei."
    ),
    "config.dossier.required_facts": (
        "Je Vorgangsart die Begriffe, die in den Grundangaben eines Vorgangs vorkommen müssen. "
        "Fehlt einer, steht das auf der Projektseite."
    ),
    "config.dossier.misc": (
        "Dieses Feld bekommt jeder Teil der Akte zusätzlich; leer = kein Sonstiges-Feld."
    ),
    "config.dossier.misc_caption": (
        "Beschriftung des Sonstiges-Felds. Vorgabe: aus der Sprachdatei."
    ),
    "config.dossier.tags": "Schlagwörter im Kopf jeder Akte, nach dem Firmenschlagwort.",
    "config.dossier.list_columns": "Zusätzliche Spalten der Weblisten aus dem Kopf der Akte.",
    "config.dossier.web_folder": "Ordner der Webseiten im Gedächtnis.",
    "config.dossier.field_type": (
        "Name des Kopffelds mit der Vorgangsart; hängt an den Skills, nur gemeinsam ändern."
    ),
    "config.dossier.findings_filter": (
        "In eigenen Sätzen: was sich von selbst erledigt, ab welchem Betrag etwas zählt, welche "
        "Themen wichtig sind. Leer heißt: alle werden angezeigt. Nach einer Änderung ordnet die KI "
        "die offenen Widersprüche neu ein, Dokumente liest sie dafür nicht."
    ),
    "config.dossier.refill": (
        "Aufträge, einen Teil in allen fertigen Akten neu zu befüllen. Der Scan-Rechner merkt den "
        "Teil dort einmal vor, danach schreibt die KI ihn nach und nach neu. Bis dahin bleibt der "
        "bisherige Text stehen. Das kostet KI-Kontingent. Ein erledigter Eintrag darf stehen "
        "bleiben; ein neuer Text beim selben Teil ist ein neuer Auftrag. Wird ein Teil in der "
        "Verwaltung oder mit vbkb set entfernt, geht sein Eintrag mit. Wer den Aufbau der Akte "
        "direkt in der Datei der Anpassung ändert, muss den Auftrag selbst eintragen."
    ),
    "config.features.archives.enabled": (
        "Der Scan-Rechner liest auch den Inhalt von ZIP-, RAR-, 7z- und TAR-Dateien und von "
        "Anhängen in Mails. Ist das aus, stehen gepackte Dateien nur mit ihrem Namen im "
        "Dokumentindex."
    ),
    "config.features.archives.depth": (
        "So viele Ebenen tief werden gepackte Dateien geöffnet; die äußere Datei oder die Mail "
        "zählt als erste."
    ),
    "config.features.archives.deadline_s": (
        "Braucht das Hilfsprogramm für RAR, 7z und seltene ZIP-Arten länger als so viele Sekunden, "
        "wird es abgebrochen. Für andere ZIP- und TAR-Dateien gilt kein Zeitlimit."
    ),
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
    "config.features.folder_directory.enabled": (
        "Bei jedem ganzen Durchgang schreibt der Scan-Rechner ein Verzeichnis der Ordner auf dem "
        "Datenserver, in dem die KI am Arbeitsplatz sucht, wenn sie einen Vorgang sonst nicht "
        "findet. Ist das aus, wird das Verzeichnis entfernt."
    ),
    "config.features.folder_directory.depth": (
        "So viele Ebenen tief stehen im Ordnerverzeichnis auch Ordner, die zu keinem Vorgang "
        "gehören."
    ),
    "config.features.parties.enabled": (
        "Der Scan-Rechner sammelt je Vorgang die Stellen in den Dokumenten, die Beteiligte nennen "
        "könnten, dazu von jeder Mail Datum, Absender, Betreff und Pfad. Daraus macht die KI die "
        "Liste der Beteiligten in der Akte."
    ),
    "config.features.parties.context_char": (
        "Zeichen vor und nach einer Fundstelle, die mitgenommen werden."
    ),
    "config.features.parties.postal_code_pattern": (
        "Ausdruck für die Postleitzahl als Anker einer Fundstelle; leer = nur Mailadressen."
        " Vorgabe: aus der Sprachdatei."
    ),
    "config.features.parties.template": (
        "Nach dieser Vorlage entsteht die Liste der Beteiligten; leer = keine Vorlage, dann "
        "scheitert die Liste. Ein unvollständiger Weg wird im Arbeitsordner, darüber und im "
        "Benutzerprofil gesucht; `{{tag}}` = Firmenschlagwort."
    ),
    "config.features.parties.case_genitive": (
        "Wort für den Vorgang im Auftrag an die KI, wie es nach „of the“ steht (Vorgabe `case`)."
    ),
    "config.features.parties.fields": (
        "Diese Angaben stehen zu jedem Beteiligten in der Liste; die Rolle ist das erste Feld der "
        "Art values. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.appointment_types": "Erlaubte Arten von Terminen; leer = alle.",
    "config.features.facts.roles": "Erlaubte Rollen; leer = alle.",
    "config.features.facts.document_type": "Erlaubte Dokumentarten; leer = alle.",
    "config.features.facts.amount_type": "Erlaubte Arten von Beträgen; leer = alle.",
    "config.features.facts.single_role": (
        "Nennen die Dokumente für eine dieser Rollen mehrere Firmen, gilt das als Widerspruch."
    ),
    "config.features.facts.own_roles": (
        "Firmen in diesen Rollen gelten als der eigene Betrieb und fehlen in der Liste der "
        "Angaben. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.legal_forms": (
        "Wörter, die beim Vergleich von Firmennamen nicht zählen. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.similar": "Ab hier gelten zwei Firmennamen als dieselbe Firma.",
    "config.features.facts.without_fingerprint": (
        "Ändern sich nur Angaben aus Dokumenten dieser Arten oder Termine dieser Arten, wird die "
        "Akte nicht erneuert. Vorgabe: aus der Sprachdatei."
    ),
    "config.features.facts.case": (
        "Wort für den Vorgang im Auftrag an die KI, wie es nach „of the“ steht "
        "(Vorgabe `case of a company`)."
    ),
    "config.features.facts.reference": (
        "Sagt der KI, was sie zu jedem Dokument als Bezug festhalten soll; leer = kein Bezug. Nach "
        "einer Änderung liest die KI alle Dokumente neu. Das kostet viel Kontingent."
    ),
    "config.features.facts.hints": (
        "Eigenheiten Ihrer Firma, etwa was eine Abkürzung bedeutet. Nach einer Änderung liest die "
        "KI alle Dokumente neu. Das kostet viel Kontingent."
    ),
    "config.features.facts.hint_dossier": (
        "Wie die KI formulieren und worauf sie achten soll. Gilt für Akten, die danach geschrieben "
        "werden."
    ),
    "config.features.facts.keywords": (
        "Wörter, die bei Ihnen einen Vorgang ausmachen, zum Beispiel „Frist“ oder „Kündigung“. Das "
        "Programm sucht sie in langen Dokumenten und legt der KI die Stellen vor. Einzelne Wörter, "
        "keine Sätze. Nach einer Änderung liest die KI lange Kerndokumente neu und ergänzt die "
        "Eckdaten. Fertige Texte in den Akten bleiben, bis Sie „neu befüllen“ auslösen."
    ),
    "config.features.facts.core_passages_char": (
        "Höchstens so viele Zeichen haben die Stellen mit Ihren Schlüsselwörtern je Kerndokument "
        "zusammen, beim Lesen und beim Schreiben der Akte; 0 = keine Stellen. Mehr Zeichen kosten "
        "mehr Kontingent. Nach einer Änderung liest die KI lange Kerndokumente neu. Fertige Texte "
        "in den Akten bleiben, bis Sie „neu befüllen“ auslösen."
    ),
    "config.features.facts.core_passage_before_char": (
        "So viele Zeichen vor dem Schlüsselwort sieht die KI in Kerndokumenten mit. Nach einer "
        "Änderung liest die KI lange Kerndokumente neu. Fertige Texte in den Akten bleiben, bis "
        "Sie „neu befüllen“ auslösen."
    ),
    "config.features.facts.core_passage_after_char": (
        "So viele Zeichen nach dem Schlüsselwort sieht die KI in Kerndokumenten mit. Längere "
        "Stellen zeigen mehr Zusammenhang, dafür passen weniger hinein. Nach einer Änderung liest "
        "die KI lange Kerndokumente neu. Fertige Texte in den Akten bleiben, bis Sie „neu "
        "befüllen“ auslösen."
    ),
    "config.features.facts.passages_char": (
        "Höchstens so viele Zeichen haben die Stellen mit Ihren Schlüsselwörtern in jedem übrigen "
        "Dokument zusammen; 0 = keine Stellen. Mehr Zeichen kosten viel Kontingent, weil es die "
        "meisten Dokumente betrifft. Eine Änderung gilt für Dokumente, die danach gelesen werden."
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
    "config.features.facts.range_words": (
        "Wörter zwischen Anfang und Ende eines Zeitraums, an denen ein Anfang ohne Jahr erkannt "
        "wird, etwa „15.03. bis 17.03.2026“. Striche gelten immer; leer = nur Striche. "
        "Vorgabe: aus der Sprachdatei."
    ),
    "config.features.quote_search.enabled": (
        "Zu einem Nachfolger, etwa einem Auftrag, sucht der Scan-Rechner den Vorgänger, etwa das "
        "Angebot, und trägt den Verweis in die Akten ein. Dafür müssen beide Vorgangsarten "
        "eingetragen sein."
    ),
    "config.features.quote_search.from": "Vorgangsart des Vorgängers.",
    "config.features.quote_search.to": "Vorgangsart des Nachfolgers.",
    "config.features.quote_search.coverage": (
        "So groß muss der Anteil der Dateien des Vorgängers sein, die auch im Nachfolger liegen "
        "(0–1)."
    ),
    "config.features.quote_search.min_rarely": (
        "So viele der gemeinsamen Dateien müssen selten sein, damit Dateien aus vielen Vorgängen "
        "allein nicht genügen; 0 = keine nötig."
    ),
    "config.features.quote_search.rarely_limit": (
        "Liegt eine Datei in mehr als so vielen Vorgängen, zählt sie als Allerweltsdatei; 0 = alle "
        "sind Allerweltsdateien."
    ),
    "config.features.notices.enabled": (
        "Zu jeder Anforderung legt der Scan-Rechner eine Rückmeldung ab, die die KI am "
        "Arbeitsplatz lesen kann."
    ),
    "config.features.notices.folder": (
        "Hier liegen die Rückmeldungen für die Arbeitsplätze; leer = im Briefkasten."
    ),
    "config.features.notices.sender": (
        "Absendername der Rückmeldungen. Leer = der Text der eingestellten Sprache."
    ),
    "config.features.notices.retain_days": (
        "Nach so vielen Tagen wird eine Rückmeldung gelöscht. Was noch wartet, bleibt stehen, "
        "solange die Anforderung besteht."
    ),
    "config.features.alert.enabled": (
        "Störungen des Scan-Rechners gehen per Mail an die Empfänger. Ist das aus, geht keine "
        "Störmeldung per Mail hinaus; auf der Startseite stehen die Störungen trotzdem."
    ),
    "config.features.alert.recipient": (
        "Jede Störmeldung geht an alle diese Mailadressen; leer = keine Mail."
    ),
    "config.features.alert.halted_starting_at_h": (
        "„KI angehalten“ erst melden, wenn die KI so viele Stunden am Stück untätig ist; 0 = nie."
    ),
    "config.features.alert.ai_from": (
        "„KI abgeschaltet“ (drei gescheiterte Akten in Folge) sofort melden."
    ),
    "config.features.alert.quota": "„Kontingentrechner gestört“ sofort melden.",
    "config.features.alert.precheck_starting_at_min": (
        "Eine gescheiterte Startprüfung wird erst gemeldet, wenn sie so viele Minuten am Stück "
        "besteht; 0 = sofort. So bleibt ein Neustart des Datenservers still."
    ),
    "config.features.alert.retry_h": (
        "Erinnerung alle so viele Stunden, solange die Störung besteht; 0 = nur einmal."
    ),
    "config.features.alert.all_clear": "Mail „behoben: …“, wenn eine gemeldete Störung vorbei ist.",
    "config.features.alert.smtp.host": (
        "Über diesen Mailserver gehen die Störmeldungen hinaus; ohne ihn wird keine verschickt."
    ),
    "config.features.alert.smtp.port": "Port des Mailservers.",
    "config.features.alert.smtp.encryption": (
        "Verschlüsselung: ssl (gleich verschlüsselt, meist Port 465) oder starttls (erst "
        "verbinden, dann verschlüsseln, meist Port 587)."
    ),
    "config.features.alert.smtp.user": (
        "Mit diesem Anmeldenamen meldet sich der Scan-Rechner am Mailserver an; ohne ihn wird "
        "keine Störmeldung verschickt. Das Passwort steht nur in der Datei mit Passwörtern."
    ),
    "config.features.alert.smtp.sender": "Absenderadresse der Mails; leer = der Anmeldename.",
    "config.features.alert.smtp.deadline_s": (
        "Reagiert der Mailserver so viele Sekunden nicht, gilt der Versand als gescheitert und "
        "wird später wiederholt."
    ),
    "config.features.addons": (
        "Nur diese Zusatzmodule laufen neben Kern, KI-Anschluss und Rechenweise; leer = keines."
    ),
    "config.features.addon_paths": (
        "Hier sucht der Scan-Rechner zusätzlich nach Modulen (volle Pfade); leer = nur die "
        "mitgelieferten."
    ),
    "config.supplement.read.always_ingest": (
        "Diese Begriffe gelten zusätzlich zur Liste „Ordner immer einzeln lesen“ der Firma; "
        "doppelte zählen einmal."
    ),
    "config.supplement.read.series_folder": (
        "Diese Begriffe gelten zusätzlich zur Liste „Ordner mit Massendaten“ der Firma; doppelte "
        "zählen einmal."
    ),
    "config.supplement.read.never_series_file_word": (
        "Diese Begriffe gelten zusätzlich zur Liste „Dateiname: nie Serie“ der Firma; doppelte "
        "zählen einmal."
    ),
    "config.supplement.read.series_file_word": (
        "Diese Begriffe gelten zusätzlich zur Liste „Dateiname: Serie“ der Firma; doppelte zählen "
        "einmal."
    ),
    "config.supplement.read.core_documents": (
        "Diese Begriffe gelten zusätzlich zur Liste „Kerndokumente“ der Firma; doppelte zählen "
        "einmal."
    ),
    "config.supplement.read.protocol_folder": (
        "Diese Begriffe gelten zusätzlich zur Liste „Ordner mit Protokollen“ der Firma; doppelte "
        "zählen einmal."
    ),
    "config.supplement.read.image_folder": (
        "Diese Begriffe gelten zusätzlich zur Liste „Bilderordner“ der Firma; doppelte zählen "
        "einmal."
    ),
    "config.supplement.read.own_tasks_extensions": (
        "Diese Begriffe gelten zusätzlich zur Liste „Endungen eigener Erzeugnisse“ der Firma; "
        "doppelte zählen einmal."
    ),
    "config.supplement.read.mail_extensions": (
        "Diese Begriffe gelten zusätzlich zur Liste „Endungen von Mails“ der Firma; doppelte "
        "zählen einmal."
    ),
    "config.supplement.read.ignore_file_names": (
        "Diese Begriffe gelten zusätzlich zur Liste „Nie erfasste Dateien“ der Firma; doppelte "
        "zählen einmal."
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
        "Ordner ohne Nummer: `omit` (nur der Nacht-Abgleich meldet sie), `as_case` (Vorgang mit "
        "ganzem Namen) oder `general` (zu den Ordnern ohne Vorgang)."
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
        "Regeln für Ordner, deren Unterordner die Vorgänge sind (etwa ein Ordner je Jahr)."
    ),
    "config.part.collection_folder.pattern": (
        "Erkennt den Sammelordner am Anfang seines Namens; die Gruppe `year` liefert das Jahr für "
        "„Ab Jahr“."
    ),
    "config.part.collection_folder.depth": (
        "So viele Ebenen unter dem Sammelordner liegen die Vorgänge."
    ),
    "config.part.collection_folder.only_known": (
        "Von selbst werden nur Vorgänge gelesen, die der Scan-Rechner schon kennt; andere nur auf "
        "Anforderung."
    ),
    "config.part.collection_folder.starting_at_year": (
        "Sammelordner älterer Jahre werden nur auf Anforderung gelesen; 0 = alle Jahre."
    ),
    "config.part.lock.type": "Vorgangsart des Laufwerks, auf dem der gesperrte Ordner liegt.",
    "config.part.lock.rel_path": "Weg des gesperrten Ordners ab der Wurzel des Laufwerks.",
    "config.part.lock.identifier": (
        "Ordnerkennung des Dateisystems; dann bleibt die Sperre auch nach Umbenennen."
    ),
    "config.part.phase.abbreviation": "Dieses Kürzel steht im Dokumentindex bei der Datei.",
    "config.part.phase.words": "Wortteile im Weg, die diese Phase kennzeichnen.",
    "config.part.section.title": "Überschrift des Abschnitts auf der Projektseite.",
    "config.part.section.source": (
        "ai = schreibt die KI, facts = füllt die KI aus den Angaben der Dokumente, script = füllt "
        "das Programm, fixed = fester Text."
    ),
    "config.part.section.snippet": (
        "Bei Herkunft ai und facts: die Teile der Akte, aus denen der Abschnitt besteht. Ein neuer "
        "Teil wird in fertigen Akten nachgefüllt."
    ),
    "config.part.section.script": "Bei Herkunft script: inventory, further oder edit.",
    "config.part.section.text": "Bei Herkunft fixed: dieser Text steht im Abschnitt.",
    "config.part.section.links": (
        "Unter diesem Abschnitt hängen die Verweise der Akte (genau einer)."
    ),
    "config.part.snippet.part": (
        "Dateiname für diesen Teil der Akte, ohne Endung; erlaubt sind Buchstaben, Ziffern, _ und "
        "-."
    ),
    "config.part.snippet.instruction": (
        "Ein, zwei Sätze an die KI, was in diesen Teil der Akte gehört."
    ),
    "config.part.snippet.update": (
        "Bei Fortschreibungen neu schreiben; aus = nur bei der Erstbefüllung."
    ),
    "config.part.snippet.fields": (
        "Felder dieses Teils der Akte. Kommt in der Verwaltung oder mit vbkb set ein Feld dazu "
        "oder bekommt eines einen anderen Namen, schreibt die KI den Teil in allen fertigen Akten "
        "neu. Das kostet KI-Kontingent."
    ),
    "config.part.field.name": "Name des Felds.",
    "config.part.field.type": (
        "text, texts, date, period, value, values, case oder entries; im Kopf der Akte nur text, "
        "value oder date."
    ),
    "config.part.field.value_list": (
        "Bei den Arten value und values: Name der Werteliste mit den erlaubten Begriffen."
    ),
    "config.part.field.instruction": "Anweisung an die KI für dieses Feld.",
    "config.part.field.caption": (
        "Überschrift des Felds auf der Seite; leer = keine. Die KI bekommt sie auch, um das Feld "
        "zu verstehen."
    ),
    "config.part.field.header": "Das Feld steht zusätzlich im Kopf der Akte.",
    "config.part.field.subfields": "Bei der Art entries: die Felder je Eintrag.",
    "config.part.value_list.name": "Name der Werteliste, auf den Felder verweisen.",
    "config.part.value_list.values": (
        "Erlaubte Begriffe; ein anderer lässt die KI-Sitzung scheitern."
    ),
    "config.part.required_facts.type": "Vorgangsart, für die diese Angaben Pflicht sind.",
    "config.part.required_facts.facts": "Begriffe, die in den Grundangaben vorkommen müssen.",
    "config.part.list_column.field": "Kopffeld der Akte, das die Spalte zeigt.",
    "config.part.list_column.title": "Überschrift der Spalte in der Webliste.",
    "config.part.list_column.filter": "Spalte mit Ankreuzfilter; höchstens eine.",
    "config.part.refill.part": (
        "Dateiname des Schnipsels ohne Endung, oder header für den Kopf der Akte."
    ),
    "config.part.refill.mark": (
        "Beliebiger Text, zum Beispiel Datum und Uhrzeit; ein neuer Text ist ein neuer Auftrag."
    ),
    # --- Admin interface: pages, sections, names, units ----------------------------------------
    # Groups
    "admin.group.operation": "Betrieb",
    "admin.group.reading": "Einlesen",
    "admin.group.dossiers": "Akten",
    "admin.group.on_the_road": "Unterwegs",
    "admin.group.support": "Betreuung",
    "admin.group.system": "System",
    # Page times
    "admin.page.times.title": "Betriebszeiten",
    "admin.page.times.intro": (
        "Der Scan-Rechner macht zweierlei: Kleine Aufgaben wie Anforderungen und neue Dokumente "
        "erledigt er zu jeder Uhrzeit. Schwere Arbeit wie das Schreiben der Akten hebt er sich für "
        "ruhige Stunden auf. Hier legen Sie fest, wann das ist und ob der Rechner dazwischen "
        "schlafen darf."
    ),
    "admin.section.times.mode.title": "Betriebsart",
    "admin.section.times.mode.text": (
        "Die wichtigste Entscheidung auf dieser Seite. Von ihr hängt ab, was die Zeiten weiter "
        "unten bewirken."
    ),
    "admin.section.times.week.title": "So sieht die Woche aus",
    "admin.section.times.week.text": (
        "Das Ruhefenster, die Archivzeit und im Energiesparmodus die Weckzeiten, wie sie sich aus "
        "den Einstellungen ergeben."
    ),
    "admin.section.times.quiet_window.title": "Ruhefenster",
    "admin.section.times.quiet_window.text": (
        "Die ruhigen Stunden, meist nachts und am Wochenende. Im Dauerbetrieb läuft dann die "
        "schwere Arbeit: der ganze Durchgang über den Datenserver und das Schreiben der Akten. Im "
        "Energiesparmodus arbeitet der Rechner, sobald er wach ist; das Ruhefenster bestimmt dort "
        "nur, wann nachts geweckt wird, und auch das nur ohne eigene Archivzeit."
    ),
    "admin.label.times.quiet_window_start": "Beginnt um",
    "admin.unit.times.quiet_window_start": "Uhr",
    "admin.label.times.quiet_window_end": "Endet um",
    "admin.unit.times.quiet_window_end": "Uhr",
    "admin.label.times.rest_days": "Ganztägig an diesen Tagen",
    "admin.label.times.holiday": "Zusätzliche Feiertage",
    "admin.section.times.archive_hours.title": "Archivzeit",
    "admin.section.times.archive_hours.text": (
        "Archive sind ruhende Vorgänge, an denen sich länger nichts geändert hat. Die KI "
        "schreibt auch für sie Akten, aber nachrangig. Hier geben Sie ihr dafür eigene Stunden. "
        "Sind Beginn und Ende gleich, gibt es keine eigene Zeit und es gilt das Ruhefenster."
    ),
    "admin.label.times.legacy_window_start": "Beginnt um",
    "admin.unit.times.legacy_window_start": "Uhr",
    "admin.label.times.legacy_window_end": "Endet um",
    "admin.unit.times.legacy_window_end": "Uhr",
    "admin.label.times.legacy_rest_days": "Freie Tage, an denen sie rund um die Uhr gilt",
    "admin.section.times.tick.title": "Takt",
    "admin.section.times.tick.text": (
        "Wie oft der Scan-Rechner nachsieht, ob es etwas zu tun gibt. Kürzere Abstände heißen "
        "schnellere Reaktion, aber mehr Zugriffe auf den Datenserver."
    ),
    "admin.label.times.tick_s": "Abstand zwischen zwei Runden",
    "admin.unit.times.tick_s": "Sekunden",
    "admin.label.times.daemon_s": "Abstand für die Dienste der Zusatzmodule",
    "admin.unit.times.daemon_s": "Sekunden",
    "admin.label.times.daemon_stuck_min": "Dienst gilt als hängend nach",
    "admin.unit.times.daemon_stuck_min": "Minuten",
    # Page waking
    "admin.page.waking.title": "Wecken und Schlafen",
    "admin.page.waking.intro": (
        "Im Energiesparmodus schläft der Rechner und wacht nach einem festen Plan auf. Nach jedem "
        "Wecken sieht er nach neuen Dokumenten und Anforderungen, arbeitet ab, was ansteht, und "
        "darf danach wieder einschlafen. Solange er schläft, warten auch die Anforderungen der "
        "Mitarbeiter."
    ),
    "admin.section.waking.plan.title": "So sieht die Woche aus",
    "admin.section.waking.plan.text": (
        "Wann der Rechner geweckt wird, wie es sich aus den Zeiten auf dieser Seite und den "
        "Betriebszeiten ergibt. Geweckt wird nur im Energiesparmodus. Den wählen Sie bei den "
        "Betriebszeiten unter „Betriebsart“."
    ),
    "admin.section.waking.day.title": "Am Tag",
    "admin.section.waking.day.text": (
        "Je kürzer der Abstand, desto schneller sind Anforderungen der Mitarbeiter erledigt, und "
        "desto öfter läuft der Rechner. Geweckt wird ab der ersten Stunde im eingestellten Abstand."
    ),
    "admin.label.times.wake_window_start": "Erstes Wecken um",
    "admin.unit.times.wake_window_start": "Uhr",
    "admin.label.times.wake_window_end": "Kein Wecken mehr ab",
    "admin.unit.times.wake_window_end": "Uhr",
    "admin.label.times.wake_every_h": "An Arbeitstagen alle",
    "admin.unit.times.wake_every_h": "Stunden",
    "admin.label.times.wake_free_day_every_h": "An freien Tagen alle",
    "admin.unit.times.wake_free_day_every_h": "Stunden",
    "admin.section.waking.night.title": "In der Nacht",
    "admin.section.waking.night.text": (
        "Nachts geht es um die schwere Arbeit und die Archive. Als Nacht gilt die Archivzeit, ohne "
        "eigene Archivzeit das Ruhefenster."
    ),
    "admin.label.times.wake_night_every_h": "Nachts alle",
    "admin.unit.times.wake_night_every_h": "Stunden",
    "admin.section.waking.sleep.title": "Einschlafen",
    "admin.section.waking.sleep.text": (
        "Schlafen legt den Rechner das Betriebssystem, nicht dieses Programm. Im Energiesparmodus "
        "hält das Programm ihn nur wach, solange gearbeitet wird. Hier geben Sie nach der Arbeit "
        "eines Zusatzmoduls noch etwas Zeit dazu, etwa damit eine Rückfrage an die KI nicht bis "
        "zum nächsten Wecken wartet. Ohne solche Module ändert der Wert nichts."
    ),
    "admin.label.times.afterglow_min": "Nach der Arbeit eines Zusatzmoduls noch wach bleiben",
    "admin.unit.times.afterglow_min": "Minuten",
    # Page ai
    "admin.page.ai.title": "KI-Anschluss",
    "admin.page.ai.intro": (
        "Die KI liest die Dokumente und schreibt daraus die Akten. Hier wählen Sie, welche KI das "
        "macht und wie gründlich sie arbeitet. Wie viel sie verbrauchen darf, steht unter "
        "Kontingent."
    ),
    "admin.section.ai.connector.title": "Anschluss",
    "admin.section.ai.connector.text": (
        "Das Programm, über das der Scan-Rechner die KI erreicht. Ohne KI liest er weiter ein "
        "und die Suche funktioniert, aber es entstehen keine geschriebenen Akten."
    ),
    "admin.label.ai.connector": "KI-Anschluss",
    "admin.section.ai.sessions.title": "Sitzungen",
    "admin.section.ai.sessions.text": (
        "Die KI arbeitet in einzelnen Sitzungen, etwa eine je Akte. Hier stehen die Grenzen für "
        "eine Sitzung und ob sie ruhende Vorgänge, die noch keine geschriebene Akte haben, von "
        "selbst aufbereitet."
    ),
    "admin.label.ai.legacy_prepare": "Ruhende Vorgänge ohne Akte von selbst aufbereiten",
    "admin.label.ai.legacy_prepare_from": "Davon nur Vorgänge mit Dateien ab dem",
    "admin.label.ai.deadline_s": "Zeitlimit je Sitzung",
    "admin.unit.ai.deadline_s": "Sekunden",
    "admin.label.ai.core_document_max_kb": "Auszüge der Kerndokumente je Sitzung",
    "admin.unit.ai.core_document_max_kb": "KB",
    "admin.label.ai.new_check_min": "Nach einer Absage neu fragen nach",
    "admin.unit.ai.new_check_min": "Minuten",
    "admin.label.ai.skill_initial_fill": "Skill für die Erstbefüllung",
    "admin.label.ai.skill_refresh": "Skill für die Fortschreibung",
    # Page quota
    "admin.page.quota.title": "Kontingent",
    "admin.page.quota.intro": (
        "Die KI ist nicht unbegrenzt verfügbar: Je nach Anbieter gibt es feste Limits, oder jede "
        "Sitzung kostet Geld. Hier regeln Sie, wie viel der Scan-Rechner davon nimmt. "
        "Anforderungen der Mitarbeiter kommen immer zuerst, dann laufende Vorgänge, zuletzt die "
        "Archive."
    ),
    "admin.section.quota.calculator.title": "Rechenweise",
    "admin.section.quota.calculator.text": (
        "Wer entscheidet, ob eine KI-Sitzung jetzt starten darf. Welche Rechenweise passt, hängt "
        "davon ab, wie Ihr Anbieter abrechnet."
    ),
    "admin.label.ai.quota": "Rechenweise",
    # Page faults
    "admin.page.faults.title": "Störmeldungen",
    "admin.page.faults.intro": (
        "Der Scan-Rechner überwacht sich selbst: ob er den Datenserver erreicht, ob die KI "
        "arbeitet, ob etwas hängt. Auf der Startseite steht das immer. Hier legen Sie fest, wer "
        "zusätzlich eine Mail bekommt und wann."
    ),
    "admin.section.faults.mail.title": "Störmeldung per Mail",
    "admin.section.faults.mail.text": (
        "Ohne Empfänger geht keine Mail hinaus. Tragen Sie jemanden ein, der sich auch kümmern "
        "kann."
    ),
    "admin.label.features.alert.enabled": "Störungen per Mail melden",
    "admin.label.features.alert.recipient": "Empfänger",
    "admin.section.faults.reported.title": "Was gemeldet wird",
    "admin.section.faults.reported.text": (
        "Kurze Aussetzer erledigen sich oft von selbst. Mit den Wartezeiten sorgen Sie dafür, dass "
        "nicht jeder davon eine Mail auslöst. Einiges wird immer sofort gemeldet, etwa wenn die KI "
        "abgemeldet ist oder ein Verdacht auf Verschlüsselung besteht."
    ),
    "admin.label.features.alert.ai_from": "KI abgeschaltet nach drei gescheiterten Akten",
    "admin.label.features.alert.quota": "Kontingentrechner gestört",
    "admin.label.features.alert.all_clear": "Entwarnung, wenn behoben",
    "admin.label.features.alert.halted_starting_at_h": "KI untätig melden nach",
    "admin.unit.features.alert.halted_starting_at_h": "Stunden",
    "admin.label.features.alert.precheck_starting_at_min": "Startprüfung gescheitert melden nach",
    "admin.unit.features.alert.precheck_starting_at_min": "Minuten",
    "admin.label.features.alert.retry_h": "Erinnern alle",
    "admin.unit.features.alert.retry_h": "Stunden",
    "admin.section.faults.mail_server.title": "Mailserver",
    "admin.section.faults.mail_server.text": (
        "Das Postfach, von dem die Störmeldungen verschickt werden. Es dient nur diesem Zweck."
    ),
    "admin.label.features.alert.smtp.host": "Server",
    "admin.label.features.alert.smtp.port": "Port",
    "admin.label.features.alert.smtp.encryption": "Verschlüsselung",
    "admin.label.features.alert.smtp.user": "Anmeldename",
    "admin.label.features.alert.smtp.sender": "Absender",
    "admin.label.features.alert.smtp.deadline_s": "Zeitlimit je Versand",
    "admin.unit.features.alert.smtp.deadline_s": "Sekunden",
    "admin.secret.stoermeldung_smtp_pass": "Passwort",
    "admin.section.faults.encryption.title": "Verdacht auf Verschlüsselung (Ransomware)",
    "admin.section.faults.encryption.text": (
        "Ein Verschlüsselungstrojaner macht Dateien unlesbar. Scheitern ungewöhnlich viele "
        "Leseversuche, schlägt der Scan-Rechner sofort Alarm. Das ist nur ein Hinweis und ersetzt "
        "keinen Virenschutz: Dateien, die beim Verschlüsseln eine unbekannte Endung bekommen, "
        "fallen hier nicht auf. Ein niedriger Wert warnt früher, ein zu niedriger auch bei ein "
        "paar kaputten Dateien."
    ),
    "admin.label.suspicion.last": "Geprüft werden die letzten",
    "admin.unit.suspicion.last": "Leseversuche",
    "admin.label.suspicion.share_percent": "Alarm, wenn mehr gescheitert sind als",
    "admin.unit.suspicion.share_percent": "%",
    # Page sources
    "admin.page.sources.title": "Datenquellen",
    "admin.page.sources.intro": (
        "Hier sagen Sie dem Scan-Rechner, wo Ihre Dokumente liegen und woran er einen Vorgang "
        "erkennt. Ohne Quelle liest er nichts. An den Originalen auf dem Datenserver ändert er "
        "nichts."
    ),
    "admin.section.sources.case_types.title": "Vorgangsarten",
    "admin.section.sources.case_types.text": (
        "Eine Vorgangsart ist zum Beispiel „Projekt“ oder „Angebot“. Für jede steht hier, woran "
        "der Ordner eines Vorgangs zu erkennen ist, meist an einer Nummer am Anfang des Namens, "
        "und wo im Gedächtnis seine Akte liegt."
    ),
    "admin.label.storage.sources": "Quellen",
    "admin.label.storage.sources.type": "Vorgangsart",
    "admin.label.storage.sources.dossier_folder": "Ordner der Akten",
    "admin.label.storage.sources.page": "Webseite",
    "admin.label.storage.sources.icon": "Symbol",
    "admin.label.storage.sources.number_pattern": "Suchmuster der Nummer",
    "admin.label.storage.sources.name_underscores": "Unterstriche als Leerzeichen",
    "admin.label.storage.sources.key_prefix": "Vorsilbe",
    "admin.label.storage.sources.order": "Reihenfolge",
    "admin.label.storage.sources.without_number": "Ordner ohne Nummer",
    "admin.label.storage.sources.only_text": "Nur Text, keine Akte",
    "admin.label.storage.sources.exclude": "Ausgenommene Ordner",
    "admin.label.storage.sources.collection_folder": "Sammelordner",
    "admin.label.storage.sources.collection_folder.pattern": "Suchmuster des Namens",
    "admin.label.storage.sources.collection_folder.depth": "Ebenen bis zum Vorgang",
    "admin.label.storage.sources.collection_folder.only_known": "Nur bekannte Vorgänge",
    "admin.label.storage.sources.collection_folder.starting_at_year": "Ab Jahr",
    "admin.section.sources.volumes.title": "Laufwerke auf diesem Rechner",
    "admin.section.sources.volumes.text": (
        "Verbindet jede Vorgangsart mit dem Ordner, unter dem dieser Rechner sie findet. Zieht der "
        "Datenserver um, ändert man hier den Pfad. Bringen Sie vorher die Sperrliste auf den "
        "heutigen Stand: Ordner, die seit dem Sperren umbenannt oder verschoben wurden oder nur "
        "mit ihrer Kennung eingetragen sind, erkennt der Scan-Rechner am neuen Ort nicht wieder "
        "und würde sie lesen."
    ),
    "admin.label.machine.volumes": "Laufwerke",
    "admin.label.machine.volumes.type": "Vorgangsart",
    "admin.label.machine.volumes.path": "Pfad",
    "admin.label.machine.volumes.name": "Name",
    "admin.section.sources.blocklist.title": "Sperrliste",
    "admin.section.sources.blocklist.text": (
        "Für alles, was nicht ins Firmengedächtnis gehört, etwa Personalakten. Was in einem "
        "gesperrten Ordner liegt, wird nie gelesen."
    ),
    "admin.label.storage.blocklist": "Gesperrte Ordner",
    "admin.label.storage.blocklist.type": "Vorgangsart",
    "admin.label.storage.blocklist.rel_path": "Ordner",
    "admin.label.storage.blocklist.identifier": "Ordnerkennung",
    "admin.section.sources.structure.title": "Strukturtest",
    "admin.section.sources.structure.text": (
        "Der Strukturtest prüft anhand der Ordnernamen, ob Ihre Ablage zu den Datenquellen passt. "
        "Ein Wort zählt nur als ganzes Wort; mit * am Ende zählt auch der Wortanfang: „urlaub*“ "
        "trifft auch „Urlaubsplanung“. Auf Wunsch wiederholt sich der Test im Abstand von Tagen; "
        "von Hand geht er immer."
    ),
    "admin.label.structure.office_words": "Büroordner",
    "admin.label.structure.template_words": "Musterordner",
    "admin.label.structure.check_enabled": "Regelmäßig prüfen",
    "admin.label.structure.check_every_days": "Wiederholen nach",
    "admin.unit.structure.check_every_days": "Tagen",
    # Page reading
    "admin.page.reading.title": "Einlesen",
    "admin.page.reading.intro": (
        "Beim Einlesen geht der Scan-Rechner jede Datei eines Vorgangs durch, zieht den Text "
        "heraus und sortiert: Was ist wichtig, was ist Massenware? Hier passen Sie das an die "
        "Gewohnheiten Ihrer Firma an."
    ),
    "admin.section.reading.ocr.title": "Texterkennung",
    "admin.section.reading.ocr.text": (
        "Gescannte Seiten sind nur Bilder. Die Texterkennung macht daraus lesbaren Text. Mehr "
        "Seiten je Scan heißt gründlicher, aber langsamer."
    ),
    "admin.label.read.ocr_language": "Sprachen",
    "admin.label.read.ocr_pages": "Seiten je Scan",
    "admin.unit.read.ocr_pages": "Seiten",
    "admin.label.read.deadline_page_s": "Zeitlimit je gescannter Seite",
    "admin.unit.read.deadline_page_s": "Sekunden",
    "admin.label.read.ocr_max_edge_inch": "Als Plan überspringen, wenn eine Kante länger ist als",
    "admin.unit.read.ocr_max_edge_inch": "Zoll",
    "admin.label.read.scan_threshold_char": "Gilt als Scan unter",
    "admin.unit.read.scan_threshold_char": "Zeichen je Seite",
    "admin.section.reading.word_lists.title": "Wortlisten der Firma",
    "admin.section.reading.word_lists.text": (
        "Jede Firma benennt ihre Ordner und Dateien anders. Mit diesen Wörtern lernt der "
        "Scan-Rechner Ihre Bezeichnungen, etwa welche Dokumente die wichtigsten eines Vorgangs "
        "sind. Die erste Spalte pflegt die Firma. Die zweite füllt die Kalibrierung: Dabei sieht "
        "sich die KI einen Beispielvorgang an und schlägt Wörter vor. Bei den Endungen und den nie "
        "erfassten Dateien tut sie das nicht."
    ),
    "admin.row.reading.word_lists.always_ingest": "Ordner immer einzeln lesen",
    "admin.row.reading.word_lists.series_folder": "Ordner mit Massendaten",
    "admin.row.reading.word_lists.never_series_file_word": "Dateiname: nie Serie",
    "admin.row.reading.word_lists.series_file_word": "Dateiname: Serie",
    "admin.row.reading.word_lists.core_documents": "Kerndokumente",
    "admin.row.reading.word_lists.protocol_folder": "Ordner mit Protokollen",
    "admin.row.reading.word_lists.image_folder": "Bilderordner",
    "admin.row.reading.word_lists.own_tasks_extensions": "Endungen eigener Erzeugnisse",
    "admin.row.reading.word_lists.mail_extensions": "Endungen von Mails",
    "admin.row.reading.word_lists.ignore_file_names": "Nie erfasste Dateien",
    "admin.column.reading.word_lists.read": "Firma",
    "admin.column.reading.word_lists.supplement": "Durch Kalibrierung ergänzt",
    "admin.column.reading.word_lists.example": "Beispiele für die KI",
    "admin.section.reading.own_products.title": "Eigene Erzeugnisse",
    "admin.section.reading.own_products.text": (
        "Dokumente, die Ihre Firma selbst schreibt. Bei der Suche nach Beteiligten bleiben sie "
        "außen vor, sonst tauchte überall die eigene Firma auf."
    ),
    "admin.label.read.own_tasks_folder": "Ordnername beginnt mit",
    "admin.label.read.own_tasks_files": "Dateiname beginnt mit",
    "admin.label.read.phases": "Phasen im Dokumentindex",
    "admin.label.read.phases.abbreviation": "Kürzel",
    "admin.label.read.phases.words": "Wörter",
    "admin.section.reading.series.title": "Serien",
    "admin.section.reading.series.text": (
        "Hundert gleiche Messprotokolle muss niemand einzeln in der Akte sehen. Ab der "
        "eingestellten Zahl fasst der Scan-Rechner gleichartige Dateien zu einer Serie zusammen. "
        "Gelesen werden sie trotzdem alle, außer Fotos und anderen Dateiarten, aus denen er keinen "
        "Text lesen kann."
    ),
    "admin.label.read.series_enabled": "Serien erkennen",
    "admin.label.read.threshold_series": "Serie ab",
    "admin.unit.read.threshold_series": "Dateien",
    "admin.label.read.threshold_series_folder": "Im Serienordner schon ab",
    "admin.unit.read.threshold_series_folder": "Dateien",
    "admin.label.read.series_sample": "Stichprobe je Serie",
    "admin.unit.read.series_sample": "Dateien",
    "admin.label.read.series_similar": "Mindestähnlichkeit",
    "admin.unit.read.series_similar": "(0 bis 1)",
    "admin.label.read.series_outlier_share": "Einzeldatei gilt als Ausreißer bei Serienanteil über",
    "admin.unit.read.series_outlier_share": "(0 bis 1)",
    "admin.section.reading.limits.title": "Grenzen",
    "admin.section.reading.limits.text": (
        "Schützt vor einzelnen riesigen oder defekten Dateien, die sonst alles aufhalten. Die "
        "letzten beiden Werte kürzen nur die Anzeige im Dokumentindex. Hier muss man normalerweise "
        "nichts ändern."
    ),
    "admin.label.read.text_max_char": "Text je Dokument bis",
    "admin.unit.read.text_max_char": "Zeichen",
    "admin.label.read.xlsx_max_lines": "Tabellen bis",
    "admin.unit.read.xlsx_max_lines": "Zeilen",
    "admin.label.read.plain_text_max_bytes": "Von Klartextdateien höchstens",
    "admin.unit.read.plain_text_max_bytes": "Byte",
    "admin.label.read.deadline_text_s": "Zeitlimit je PDF-Auszug",
    "admin.unit.read.deadline_text_s": "Sekunden",
    "admin.label.read.deadline_soffice_s": "Zeitlimit je alter Word-Datei",
    "admin.unit.read.deadline_soffice_s": "Sekunden",
    "admin.label.read.index_group_starting_at": "Im Dokumentindex gruppieren ab",
    "admin.unit.read.index_group_starting_at": "Dateien",
    "admin.label.read.index_group_names": "Namen je Gruppe",
    "admin.unit.read.index_group_names": "Stück",
    # Page packed_files
    "admin.page.packed_files.title": "Gepackte Dateien und Verzeichnisse",
    "admin.page.packed_files.intro": (
        "Hier legen Sie fest, ob der Scan-Rechner auch liest, was in gepackten Dateien steckt, und "
        "welche Verzeichnisse und Listen er zusätzlich anlegt."
    ),
    "admin.section.packed_files.packed_files.title": "Gepackte Dateien",
    "admin.section.packed_files.packed_files.text": (
        "Manches steckt in ZIP-Dateien oder in Anhängen von Mails. Ist das an, liest der "
        "Scan-Rechner auch den Inhalt."
    ),
    "admin.label.features.archives.enabled": "In ZIP, RAR, 7z und Mailanhänge hineinsehen",
    "admin.label.features.archives.depth": "Verschachtelt bis",
    "admin.unit.features.archives.depth": "Ebenen",
    "admin.label.features.archives.deadline_s": "Zeitlimit je gepackter Datei",
    "admin.unit.features.archives.deadline_s": "Sekunden",
    "admin.section.packed_files.folder_directory.title": "Ordnerverzeichnis",
    "admin.section.packed_files.folder_directory.text": (
        "Eine Liste der Ordner auf dem Datenserver, bis hinunter zum einzelnen Vorgang; gesperrte "
        "Ordner fehlen darin. Findet die KI am Arbeitsplatz einen Vorgang nicht auf dem normalen "
        "Weg, sucht sie dort weiter."
    ),
    "admin.label.features.folder_directory.enabled": (
        "Bei jedem ganzen Durchgang ein Verzeichnis der Ordner schreiben"
    ),
    "admin.label.features.folder_directory.depth": "Tiefe unerkannter Ordner",
    "admin.unit.features.folder_directory.depth": "Ebenen",
    "admin.section.packed_files.sidecar.title": "Liste der Protokolle und Bilder",
    "admin.section.packed_files.sidecar.text": (
        "Protokolle und Fotos sind oft zu viele, um sie in der Akte einzeln zu nennen. Auf "
        "Wunsch bekommt jeder Vorgang dafür eine eigene Liste, nur mit Namen und ohne Inhalt."
    ),
    "admin.label.features.sidecar.enabled": "Je Vorgang eine Liste anlegen",
    "admin.label.features.sidecar.file_name": "Dateiname",
    "admin.label.features.sidecar.title": "Überschrift",
    "admin.label.features.sidecar.name_logs": "Überschrift Protokolle",
    "admin.label.features.sidecar.name_images": "Überschrift Bilder",
    "admin.label.features.sidecar.group_folder": "Gruppieren im Ordner",
    "admin.label.features.sidecar.identifier_pattern": "Suchmuster der Kennung",
    "admin.label.features.sidecar.name_identifier": "Wort für Dateien ohne Kennung",
    # Page dossier
    "admin.page.dossier.title": "Akte",
    "admin.page.dossier.intro": (
        "Zu jedem Vorgang schreibt die KI eine Akte. Daraus entsteht die Projektseite, die Ihre "
        "Mitarbeiter lesen. Hier legen Sie fest, was darin steht und wie es gefunden wird."
    ),
    "admin.section.dossier.page.title": "Projektseite",
    "admin.section.dossier.page.text": (
        "Die Abschnitte erscheinen auf der Projektseite in dieser Reihenfolge. Einen Teil schreibt "
        "die KI, einen Teil füllt das Programm."
    ),
    "admin.label.dossier.page": "Abschnitte der Seite",
    "admin.label.dossier.page.title": "Überschrift",
    "admin.label.dossier.page.source": "Herkunft",
    "admin.label.dossier.page.snippet": "Inhalt der KI",
    "admin.label.dossier.page.snippet.part": "Dateiname",
    "admin.label.dossier.page.snippet.instruction": "Anweisung an die KI",
    "admin.label.dossier.page.snippet.update": "Bei Fortschreibung neu schreiben",
    "admin.label.dossier.page.snippet.fields": "Felder",
    "admin.label.dossier.page.snippet.fields.name": "Name",
    "admin.label.dossier.page.snippet.fields.type": "Art",
    "admin.label.dossier.page.snippet.fields.value_list": "Werteliste",
    "admin.label.dossier.page.snippet.fields.instruction": "Anweisung an die KI",
    "admin.label.dossier.page.snippet.fields.caption": "Beschriftung",
    "admin.label.dossier.page.snippet.fields.header": "Auch im Kopf der Akte",
    "admin.label.dossier.page.snippet.fields.subfields": "Unterfelder",
    "admin.label.dossier.page.script": "Programmblock",
    "admin.label.dossier.page.text": "Fester Text",
    "admin.label.dossier.page.links": "Verweise darunter",
    "admin.label.dossier.list_columns": "Zusätzliche Spalten in den Listen",
    "admin.label.dossier.list_columns.field": "Kopffeld",
    "admin.label.dossier.list_columns.title": "Überschrift",
    "admin.label.dossier.list_columns.filter": "Mit Filter",
    "admin.section.dossier.header.title": "Kopf der Akte",
    "admin.section.dossier.header.text": (
        "Feste Angaben, die jede Akte haben soll, etwa Ansprechpartner oder Auftragssumme. Stehen "
        "sie auch als Spalte in den Listen, lassen sich Vorgänge danach sortieren und nach einer "
        "der Spalten auch filtern. Eine Werteliste erlaubt nur bestimmte Begriffe, damit nicht "
        "jede Akte es anders nennt."
    ),
    "admin.label.dossier.header_fields": "Kopffelder",
    "admin.label.dossier.header_fields.name": "Name",
    "admin.label.dossier.header_fields.type": "Art",
    "admin.label.dossier.header_fields.value_list": "Werteliste",
    "admin.label.dossier.header_fields.instruction": "Anweisung an die KI",
    "admin.label.dossier.header_fields.caption": "Beschriftung",
    "admin.label.dossier.header_fields.header": "Auch im Kopf der Akte",
    "admin.label.dossier.header_fields.subfields": "Unterfelder",
    "admin.label.dossier.value_lists": "Wertelisten",
    "admin.label.dossier.value_lists.name": "Name",
    "admin.label.dossier.value_lists.values": "Begriffe",
    "admin.label.dossier.required_facts": "Pflichtangaben je Vorgangsart",
    "admin.label.dossier.required_facts.type": "Vorgangsart",
    "admin.label.dossier.required_facts.facts": "Angaben",
    "admin.label.dossier.tags": "Schlagwörter",
    "admin.section.dossier.misc.title": "Sonstiges-Feld",
    "admin.section.dossier.misc.text": (
        "Ein zusätzliches Feld in jedem Teil der Akte, den die KI füllt, gedacht für Wichtiges, "
        "das in kein anderes Feld passt."
    ),
    "admin.label.dossier.misc_caption": "Beschriftung",
    "admin.label.dossier.misc": "Feldname",
    "admin.section.dossier.start_page.title": "Übersicht für die Mitarbeiter",
    "admin.section.dossier.start_page.text": (
        "Was die Übersicht für die Mitarbeiter zeigt. Vorsicht beim ersten Wert: Er entscheidet "
        "auch, welcher Vorgang als laufend gilt. Laufende Vorgänge bearbeitet die KI vor den "
        "Archiven."
    ),
    "admin.label.times.active_days": "Vorgang gilt als aktiv nach Änderung in den letzten",
    "admin.unit.times.active_days": "Tagen",
    "admin.label.times.overview_days": "Aktivitätslog zeigt",
    "admin.unit.times.overview_days": "Tage",
    "admin.label.times.incident_days": "Behobenes bleibt grün stehen",
    "admin.unit.times.incident_days": "Tage",
    "admin.section.dossier.technical.title": "Technik",
    "admin.section.dossier.technical.text": (
        "Namen, auf die sich andere Teile verlassen. Nur gemeinsam mit der Betreuung ändern."
    ),
    "admin.label.dossier.web_folder": "Ordner der Webseiten",
    "admin.label.dossier.field_type": "Kopffeld der Vorgangsart",
    "admin.label.dossier.findings_filter": "Welche Widersprüche angezeigt werden",
    "admin.label.dossier.refill": "Neu befüllen",
    "admin.label.dossier.refill.part": "Teil der Akte",
    "admin.label.dossier.refill.mark": "Kennzeichen",
    "admin.section.dossier.terms.title": "Erlaubte Begriffe",
    "admin.section.dossier.terms.text": (
        "Ohne Vorgabe wählt die KI ihre Begriffe selbst, dann heißt dasselbe einmal „Kunde“ und "
        "einmal „Auftraggeber“. Mit einer Liste nimmt sie nur diese. Bleibt eine der ersten vier "
        "Listen leer, ist dort alles erlaubt."
    ),
    "admin.label.features.facts.appointment_types": "Arten von Terminen",
    "admin.label.features.facts.document_type": "Dokumentarten",
    "admin.label.features.facts.amount_type": "Arten von Beträgen",
    "admin.label.features.facts.roles": "Rollen",
    "admin.label.features.facts.single_role": "Rollen mit nur einer Firma",
    "admin.label.features.facts.own_roles": "Rollen des eigenen Betriebs",
    "admin.section.dossier.hints.title": "Was Ihrer Firma wichtig ist",
    "admin.section.dossier.hints.text": (
        "Hier sagen Sie, worauf es in Ihren Unterlagen ankommt. Unter jedem Feld steht, was eine "
        "Änderung auslöst."
    ),
    "admin.label.features.facts.keywords": "Schlüsselwörter",
    "admin.label.features.facts.hints": "Hinweise beim Lesen der Dokumente",
    "admin.label.features.facts.hint_dossier": "Hinweise beim Schreiben der Akte",
    "admin.label.features.facts.reference": "Bezug je Dokument",
    "admin.label.features.facts.core_passages_char": "Kerndokumente: Platz für Stellen",
    "admin.unit.features.facts.core_passages_char": "Zeichen",
    "admin.label.features.facts.core_passage_before_char": "Kerndokumente: Text vor dem Wort",
    "admin.unit.features.facts.core_passage_before_char": "Zeichen",
    "admin.label.features.facts.core_passage_after_char": "Kerndokumente: Text nach dem Wort",
    "admin.unit.features.facts.core_passage_after_char": "Zeichen",
    "admin.label.features.facts.passages_char": "Übrige Dokumente: Platz für Stellen",
    "admin.unit.features.facts.passages_char": "Zeichen",
    "admin.section.dossier.parties.title": "Beteiligtenliste",
    "admin.section.dossier.parties.text": (
        "Eine eigene Liste je Projekt, unabhängig von den Abschnitten der Projektseite. Das "
        "Programm sucht Fundstellen, die KI macht daraus Einträge."
    ),
    "admin.label.features.parties.enabled": "Fundstellen möglicher Beteiligter sammeln",
    "admin.label.features.parties.fields": "Felder je Beteiligtem",
    "admin.label.features.parties.fields.name": "Name",
    "admin.label.features.parties.fields.type": "Art",
    "admin.label.features.parties.fields.value_list": "Werteliste",
    "admin.label.features.parties.fields.instruction": "Anweisung an die KI",
    "admin.label.features.parties.fields.caption": "Beschriftung",
    "admin.label.features.parties.fields.header": "Auch im Kopf der Akte",
    "admin.label.features.parties.fields.subfields": "Unterfelder",
    "admin.label.features.parties.template": "Vorlage der Beteiligtenliste",
    "admin.label.features.parties.context_char": "Text rund um eine Fundstelle",
    "admin.unit.features.parties.context_char": "Zeichen",
    "admin.label.features.parties.postal_code_pattern": "Suchmuster der Postleitzahl",
    "admin.label.features.parties.case_genitive": "Wort für den Vorgang",
    "admin.section.dossier.predecessor.title": "Vorgänger finden",
    "admin.section.dossier.predecessor.text": (
        "Aus einem Angebot wird oft ein Auftrag mit eigener Nummer. Der Scan-Rechner erkennt das "
        "an gemeinsamen Dateien und verweist vom einen auf das andere."
    ),
    "admin.label.features.quote_search.enabled": "Vorgänger suchen",
    "admin.label.features.quote_search.from": "Vorgänger ist ein",
    "admin.label.features.quote_search.to": "Nachfolger ist ein",
    "admin.label.features.quote_search.coverage": "Gemeinsame Dateien mindestens",
    "admin.unit.features.quote_search.coverage": "(0 bis 1)",
    "admin.label.features.quote_search.min_rarely": "Seltene gemeinsame Dateien mindestens",
    "admin.unit.features.quote_search.min_rarely": "Stück",
    "admin.label.features.quote_search.rarely_limit": "Eine Datei gilt als selten in höchstens",
    "admin.unit.features.quote_search.rarely_limit": "Vorgängen",
    "admin.section.dossier.recognition.title": "Vergleichen und nachlesen",
    "admin.section.dossier.recognition.text": (
        "Wann zwei Firmennamen als gleich gelten, wo eine fehlende Summe nachgelesen wird und was "
        "eine Akte nicht erneuert."
    ),
    "admin.section.dossier.patterns.title": "Suchmuster",
    "admin.section.dossier.patterns.text": (
        "Damit sucht das Programm selbst im Text, ohne KI. An jedem Muster steht, wofür es da ist. "
        "Datum, Postleitzahl und E-Mail-Adresse können Sie an einem eigenen Text ausprobieren. Die "
        "Felder der Schnipsel haben keine eigenen Muster: Die füllt die KI nach ihrer Anweisung."
    ),
    "admin.section.dossier.lists.title": "Wertelisten",
    "admin.section.dossier.lists.text": (
        "Feste Begriffe, aus denen die KI wählt. Nur so steht überall dasselbe Wort, und nur so "
        "lässt sich sicher danach suchen."
    ),
    "admin.label.features.facts.total_from": "Summe nachlesen bei",
    "admin.label.features.facts.legal_forms": "Rechtsformen, die beim Vergleich nicht zählen",
    "admin.label.features.facts.similar": "Gleiche Firma ab Ähnlichkeit",
    "admin.unit.features.facts.similar": "(0 bis 1)",
    "admin.label.features.facts.without_fingerprint": (
        "Dokument- und Terminarten, die keine Erneuerung der Akte auslösen"
    ),
    "admin.label.features.facts.case": "Wort für den Vorgang",
    "admin.label.features.facts.months": "Monatsnamen",
    "admin.label.features.facts.date_patterns": "Datumsformen",
    "admin.label.features.facts.range_words": "Wörter für Zeiträume",
    # Page notices
    "admin.page.notices.title": "Rückmeldungen zu Anforderungen",
    "admin.page.notices.intro": (
        "Der Scan-Rechner kann dem Arbeitsplatz zurückmelden, was aus einer Anforderung geworden "
        "ist, zum Beispiel dass ein Vorgang wie angefordert gelesen ist. Fragt ein Mitarbeiter "
        "seine KI danach, liest sie die Rückmeldung."
    ),
    "admin.section.notices.window.title": "Rückmeldungen zu Anforderungen",
    "admin.section.notices.window.text": (
        "Ist das aus, gibt es keine Rückmeldung. Dann ist am Arbeitsplatz nicht zu sehen, warum "
        "eine Anforderung gescheitert ist."
    ),
    "admin.label.features.notices.enabled": "Rückmeldungen ablegen",
    "admin.label.features.notices.sender": "Absendername",
    "admin.label.features.notices.retain_days": "Ergebnisse bleiben",
    "admin.unit.features.notices.retain_days": "Tage",
    "admin.label.features.notices.folder": "Ordner",
    # Page company
    "admin.page.company.title": "Firma und Sprache",
    "admin.page.company.intro": (
        "Grundangaben, die an vielen Stellen auftauchen: in den Akten, auf den Webseiten und in "
        "den Aufträgen an die KI."
    ),
    "admin.section.company.company.title": "Firma",
    "admin.section.company.company.text": (
        "Der Firmenname sagt der KI, wer „wir“ sind, damit sie den eigenen Briefkopf nicht für "
        "den Auftraggeber hält. Name, Schlagwort und Sprache legt man einmal bei der Einrichtung "
        "fest."
    ),
    "admin.label.company.name": "Firmenname",
    "admin.label.company.page_title": "Überschrift der Startseite",
    "admin.label.company.tag": "Firmenschlagwort",
    "admin.label.language": "Sprache",
    # Page machine
    "admin.page.machine.title": "Rechner und Ordner",
    "admin.page.machine.intro": (
        "Wo der Scan-Rechner seine Daten ablegt und welche Hilfsprogramme er benutzt. Das wird "
        "bei der Einrichtung festgelegt und ändert sich danach selten."
    ),
    "admin.section.machine.locations.title": "Speicherorte",
    "admin.section.machine.locations.text": (
        "Drei Orte, ohne die nichts läuft: das Gedächtnis mit den Akten, der Arbeitsordner für "
        "Zwischenstände und das Logbuch. Ein falscher Pfad legt alles still, deshalb ändert sie "
        "nur die Einrichtung."
    ),
    "admin.label.machine.memory": "Gedächtnis",
    "admin.label.machine.work_dir": "Arbeitsordner",
    "admin.label.machine.log_folder": "Logbuch und Protokolle",
    "admin.section.machine.more_locations.title": "Weitere Orte",
    "admin.section.machine.more_locations.text": (
        "Bleiben die Felder leer, nimmt der Scan-Rechner seine üblichen Orte. Nur die Datei mit "
        "den Passwörtern braucht einen eigenen Eintrag."
    ),
    "admin.label.machine.exchange": "Briefkasten",
    "admin.label.machine.secrets_file": "Datei mit Passwörtern",
    "admin.label.machine.log_archive": "Alte Protokolle",
    "admin.label.machine.log_max_mb": "Protokoll wechseln ab",
    "admin.unit.machine.log_max_mb": "MB",
    "admin.section.machine.performance.title": "Leistung",
    "admin.section.machine.performance.text": (
        "Mehrere Dateien gleichzeitig lesen geht schneller, belastet aber den Rechner. Begrenzen "
        "Sie es, wenn am selben Rechner noch jemand arbeitet."
    ),
    "admin.label.machine.worker": "Gleichzeitige Leser beim Einlesen",
    "admin.unit.machine.worker": "(0 = alle Kerne)",
    "admin.section.machine.programs.title": "Hilfsprogramme",
    "admin.section.machine.programs.text": (
        "Programme, die Text aus Scans, PDFs und alten Word-Dateien holen und gepackte Dateien wie "
        "RAR und 7z öffnen. Fehlt eines, bleiben diese Dateien ungelesen."
    ),
    "admin.label.machine.tesseract": "Texterkennung",
    "admin.label.machine.tessdata": "Sprachdaten der Texterkennung",
    "admin.label.machine.pdftotext": "Text aus PDFs",
    "admin.label.machine.soffice": "Alte Word-Dateien",
    "admin.label.machine.tar": "Gepackte Dateien öffnen",
    "admin.section.machine.reconcile.title": "Nacht-Abgleich",
    "admin.section.machine.reconcile.text": (
        "Jede Nacht vergleicht der Scan-Rechner, ob Datenserver und Akten noch zusammenpassen, "
        "und schreibt darüber einen Bericht."
    ),
    "admin.label.reconcile.report_keep": "Berichte aufbewahren",
    "admin.unit.reconcile.report_keep": "Stück",
    "admin.label.reconcile.old_starting_at_days": "Treffer zuklappen nach",
    "admin.unit.reconcile.old_starting_at_days": "Tagen",
    "admin.section.machine.permissions.title": "Rechteprüfung",
    "admin.section.machine.permissions.text": (
        "Der Scan-Rechner vergleicht, wer die Ordner und die Gedächtnisse der Bereiche öffnen "
        "darf, und meldet Abweichungen. Er ändert keine Rechte. Von Hand geht die Prüfung immer; "
        "damit sie regelmäßig läuft, genügt es, sie in einem Bereich einzuschalten."
    ),
    "admin.label.permissions.check_enabled": "Regelmäßig prüfen",
    "admin.label.permissions.check_every_days": "Wiederholen nach",
    "admin.unit.permissions.check_every_days": "Tagen",
    "admin.section.machine.admin.title": "Verwaltung",
    "admin.section.machine.admin.text": (
        "Diese Oberfläche läuft nur, solange sie gebraucht wird. Bedient sie niemand mehr, "
        "beendet sie sich nach der eingestellten Zeit."
    ),
    "admin.label.machine.admin_idle_min": "Verwaltung schließt sich nach",
    "admin.unit.machine.admin_idle_min": "Minuten",
    # Page modules
    "admin.page.modules.title": "Zusatzmodule",
    "admin.page.modules.intro": (
        "Der Kern liest ein und schreibt Akten. Zusätzliche Aufgaben übernehmen Module, die Sie "
        "einzeln ein- und ausschalten. Ist ein Modul aus, läuft der Rest unverändert weiter."
    ),
    "admin.section.modules.modules.title": "Module",
    "admin.section.modules.modules.text": "Was über den Kern hinaus eingeschaltet ist.",
    "admin.label.features.addons": "Eingeschaltete Module",
    "admin.section.modules.folders.title": "Weitere Ordner mit Modulen",
    "admin.section.modules.folders.text": "Für Module, die nicht mitgeliefert sind.",
    "admin.label.features.addon_paths": "Ordner",
    # Page backups
    "admin.page.backups.title": "Sicherungen",
    "admin.page.backups.intro": (
        "Hier halten Sie den jetzigen Stand der Einstellungen fest und holen einen früheren "
        "zurück. Mit einem Kommentar wissen Sie später noch, warum Sie etwas geändert haben."
    ),
    "admin.section.backups.backups.title": "Einstellungen sichern",
    "admin.section.backups.backups.text": (
        "Eine Sicherung ist eine Kopie der Datei mit den Einstellungen. Baut diese auf einer "
        "zweiten Datei im selben Ordner auf, gehört auch die dazu. Andere Dateien, Passwörter, "
        "Akten und Dokumente sind nicht dabei; sie bleiben auch beim Zurückspielen, wie sie sind."
    ),
    # The interface itself; double brackets: the page fills them, not the catalog
    "admin.ui.brand": "Wissensdatenbank",
    "admin.ui.title": "Verwaltung des Scan-Rechners",
    "admin.ui.navigation": "Bereiche",
    "admin.ui.skip": "Zum Inhalt springen",
    "admin.ui.close": "Schließen",
    "admin.ui.reload": "Neu laden",
    "admin.ui.quoted": "„{{name}}“",
    "admin.ui.nav.open": "{{n}} offen",
    "admin.ui.nav.off": "aus",
    "admin.ui.start.title": "Übersicht",
    "admin.ui.start.intro": "Was der Scan-Rechner gerade macht, und wo man es einstellt.",
    "admin.ui.plan.loading": "Der Plan wird berechnet.",
    "admin.ui.plan.refused": "Mit diesen Werten lässt sich kein Plan berechnen.",
    "admin.ui.plan.failed": "Der Plan ließ sich gerade nicht berechnen.",
    "admin.ui.plan.outdated": "Unten steht noch der letzte gültige Plan, er ist veraltet.",
    "admin.ui.plan.continuous": "Der Rechner läuft durch und wird nicht geweckt.",
    "admin.ui.plan.never": "Es ist keine Weckzeit eingestellt. Der Rechner wird nie geweckt.",
    "admin.ui.plan.not_set_up": (
        "Das Wecken ist auf diesem Rechner nicht eingerichtet, er wird deshalb nicht geweckt. "
        "Der Plan zeigt, was die Einstellungen vorsehen."
    ),
    "admin.ui.plan.once": "Der Rechner wird einmal in der Woche geweckt.",
    "admin.ui.plan.times": "Der Rechner wird {{n}}-mal in der Woche geweckt.",
    "admin.ui.plan.next": "Das nächste Mal: {{time}}.",
    "admin.ui.plan.saving": (
        "Im Energiesparmodus zählt jeder Tag ganz als Ruhetag. Beim Ruhefenster stehen hier "
        "deshalb nur die eingestellten Stunden."
    ),
    "admin.ui.plan.archive_off": (
        "„{{name}}“ ist aus, deshalb ist die Archivzeit hier nicht eingezeichnet. Archive, die "
        "schon eine geschriebene Akte haben, pflegt die KI in dieser Zeit trotzdem weiter."
    ),
    "admin.ui.plan.holiday": (
        "Zusätzliche Feiertage sind nicht eingezeichnet. An ihnen gelten Ruhefenster und "
        "Archivzeit den ganzen Tag, geweckt wird wie sonst."
    ),
    "admin.ui.plan.picture": (
        "Bild des Wochenplans, Stunde für Stunde. Darunter stehen dieselben Angaben als Text."
    ),
    "admin.ui.plan.quiet": "Ruhefenster",
    "admin.ui.plan.archive": "Archivzeit",
    "admin.ui.plan.wake": "Wecken",
    "admin.ui.plan.now": "Jetzt",
    "admin.ui.plan.day": "Tag",
    "admin.ui.plan.as_text": "Wochenplan als Text, Stunden von 0 bis 24",
    "admin.ui.plan.none": "keine",
    "admin.ui.plan.all_day": "ganztägig",
    "admin.ui.waking.continuous": (
        "Wecken gibt es nur im Energiesparmodus. Zurzeit ist der Dauerbetrieb gewählt."
    ),
    "admin.ui.waking.change": "Betriebsart ändern",
    "admin.ui.waking.free_days": (
        "Als frei gelten beim Wecken nur die Wochentage, die Sie als freie Tage der Archivzeit "
        "wählen, auch wenn es keine eigene Archivzeit gibt. Ruhetage und Feiertage zählen "
        "dabei nicht."
    ),
    "admin.ui.waking.free_days_change": "Freie Tage ändern",
    "admin.ui.overview.loading": "Die Übersicht wird geladen.",
    "admin.ui.overview.as_of": "Stand: {{time}}.",
    "admin.ui.overview.renews": "Die Übersicht erneuert sich von selbst.",
    "admin.ui.overview.not_renewed": (
        "Die Übersicht ließ sich nicht erneuern, unten steht der letzte Stand. Es wird weiter "
        "versucht."
    ),
    "admin.ui.overview.none": "Die Übersicht ließ sich nicht lesen. Es wird weiter versucht.",
    "admin.ui.overview.saved": (
        "Gezeigt ist, was gespeichert ist. Ihre offenen Änderungen sind noch nicht dabei."
    ),
    "admin.ui.overview.problem.config_unusable": (
        "Nicht lesbar, weil mit der Konfiguration etwas nicht stimmt."
    ),
    "admin.ui.overview.problem.memory_missing": (
        "Der Ordner mit den Daten der Wissensdatenbank ist nicht erreichbar."
    ),
    "admin.ui.overview.problem.pulse_missing": (
        "Der Scan-Rechner hat noch kein Lebenszeichen geschrieben. Vermutlich lief der Dienst "
        "hier noch nie."
    ),
    "admin.ui.overview.problem.pulse_unreadable": (
        "Das Lebenszeichen des Scan-Rechners ist nicht lesbar."
    ),
    "admin.ui.overview.problem.ledger_missing": (
        "Es gibt noch kein Logbuch. Der Dienst legt es beim ersten Start an."
    ),
    "admin.ui.overview.problem.ledger_unreadable": (
        "Das Logbuch ist gerade nicht lesbar. Vielleicht ist es gesperrt, unvollständig oder "
        "beschädigt."
    ),
    "admin.ui.overview.problem.ai_not_loaded": (
        "Ein KI-Anschluss ist gewählt, er oder seine Rechenweise läuft aber nicht. Den Grund "
        "nennt der Befehl vbkb check."
    ),
    "admin.ui.overview.problem.failed": "Dieser Teil ließ sich nicht lesen.",
    "admin.ui.overview.problem.other": "Dieser Teil ist zurzeit nicht verfügbar.",
    "admin.ui.overview.condition.title": "Zustand",
    "admin.ui.overview.condition.text": (
        "Ob der Scan-Rechner arbeitet. Der Dienst schreibt dafür in jeder Runde ein Lebenszeichen."
    ),
    "admin.ui.overview.alive.fine": "Läuft ohne Störung",
    "admin.ui.overview.alive.yes": "Läuft",
    "admin.ui.overview.alive.was": "Lief zuletzt",
    "admin.ui.overview.alive.see": "Nicht alles ist in Ordnung oder lesbar, siehe: {{names}}.",
    "admin.ui.overview.alive.ai_not": (
        "Der KI-Prozess läuft nicht. Kurz nach dem Start des Rechners ist das normal. Bleibt es "
        "so, sehen Sie nach, ob er gestartet wurde."
    ),
    "admin.ui.overview.alive.no": "Meldet sich nicht seit {{time}}",
    "admin.ui.overview.alive.no_text": (
        "Mehr als {{minutes}} Minuten ohne Lebenszeichen gelten als Ausfall, geplanter Schlaf "
        "ist schon eingerechnet. Sehen Sie nach, ob der Rechner an ist und der Dienst läuft."
    ),
    "admin.ui.overview.alive.last": "Letztes Lebenszeichen",
    "admin.ui.overview.mode": "Betriebsart",
    "admin.ui.overview.waking.next": "Nächstes Wecken",
    "admin.ui.overview.waking.continuous": "keins, im Dauerbetrieb läuft der Rechner durch",
    "admin.ui.overview.waking.not_set_up": (
        "keins, das Wecken ist auf diesem Rechner nicht eingerichtet"
    ),
    "admin.ui.overview.waking.no_wake_time": "keins, es ist keine Weckzeit eingestellt",
    "admin.ui.overview.waking.other": "keins geplant",
    "admin.ui.overview.faults.title": "Störungen",
    "admin.ui.overview.faults.text": (
        "Was gerade nicht klappt und noch nicht behoben ist: erst die Störungen, dann "
        "gescheiterte Vorgänge, jeweils das Neueste zuerst."
    ),
    "admin.ui.overview.faults.none": "Keine offene Störung.",
    "admin.ui.overview.faults.last_sign": (
        "Die Angaben stammen vom letzten Lebenszeichen. Was danach war, ist nicht bekannt."
    ),
    "admin.ui.overview.faults.no_sign": (
        "Ob der Rechner gerade arbeitet, ist nicht bekannt. Die Angaben können deshalb veraltet "
        "sein."
    ),
    "admin.ui.overview.faults.begun": "Begonnen: {{what}}, {{time}}. Das Ende ist nicht bekannt.",
    "admin.ui.overview.faults.failed": (
        "{{folder}}: nicht eingelesen, zweimal gescheitert, seit {{time}}."
    ),
    "admin.ui.overview.faults.running": "Läuft gerade: {{what}}, seit {{time}}.",
    "admin.ui.overview.run.case": "Einlesen einzelner Vorgänge",
    "admin.ui.overview.run.poll": "Nachsehen nach neuen und geänderten Dokumenten",
    "admin.ui.overview.run.sweep": "ganzer Durchgang über alle Vorgänge",
    "admin.ui.overview.run.deep_scan": "Lesen auf Anforderung",
    "admin.ui.overview.quota.title": "Kontingent der KI",
    "admin.ui.overview.quota.text": (
        "Wie viel von dem verbraucht ist, was Ihr Anbieter oder Ihr Budget erlaubt. Danach "
        "richtet sich, ob die KI eine neue Sitzung beginnt."
    ),
    "admin.ui.overview.quota.off": "Es ist keine KI angeschlossen, deshalb wird nichts verbraucht.",
    "admin.ui.overview.quota.empty": "Es gibt noch keine Messung.",
    "admin.ui.overview.quota.used": "{{percent}} %",
    "admin.ui.overview.quota.limit": "Grenze für Archive: {{percent}} %.",
    "admin.ui.overview.quota.until": "Beginnt neu: {{time}}.",
    "admin.ui.overview.quota.mark": (
        "Der Strich zeigt die Grenze für Archive, der Balken den gemeldeten Verbrauch. Archive "
        "können auch schon vor dem Strich warten, etwa weil laufende Sitzungen mitzählen."
    ),
    "admin.ui.overview.quota.as_text": "Rechenweise als Text",
    "admin.ui.overview.quota.change": "Kontingent einstellen",
    "admin.ui.overview.ai.title": "Arbeit der KI",
    "admin.ui.overview.ai.text": (
        "Woran die KI sitzt und was als Nächstes ansteht. Anforderungen der Mitarbeiter kommen "
        "vor allem anderen, Archive zuletzt."
    ),
    "admin.ui.overview.ai.ok": "Der KI-Prozess läuft.",
    "admin.ui.overview.ai.running_not": (
        "Der KI-Prozess läuft nicht. Solange wird nichts aufbereitet."
    ),
    "admin.ui.overview.ai.disabled": "Die KI ist abgeschaltet.",
    "admin.ui.overview.ai.logout": "Die KI ist abgemeldet.",
    "admin.ui.overview.ai.halted": "Die KI ist angehalten.",
    "admin.ui.overview.ai.other": "Der Zustand der KI ist nicht bekannt.",
    "admin.ui.overview.ai.none": (
        "Es ist kein KI-Anschluss gewählt. Lesen und Suchen gehen trotzdem."
    ),
    "admin.ui.overview.ai.since": "seit {{time}}",
    "admin.ui.overview.ai.sessions": "Laufende Sitzungen",
    "admin.ui.overview.ai.no_dossier": "ohne Akte",
    "admin.ui.overview.ai.requests": "Anforderungen in der Warteschlange",
    "admin.ui.overview.ai.waits": "wartet:",
    "admin.ui.overview.ai.waits_until": "wartet bis {{time}}:",
    "admin.ui.overview.ai.maintenance": "Laufende Vorgänge",
    "admin.ui.overview.ai.parties": "Akten, deren Beteiligte nachzuholen sind",
    "admin.ui.overview.ai.archives": "Archive",
    "admin.ui.overview.ai.archives_of": "{{filled}} aufbereitet, {{open}} offen",
    "admin.ui.overview.ai.archives_only_text": "{{n}} nur Volltext",
    "admin.ui.overview.ai.archives_off": "Archive ohne Akte werden nicht von selbst aufbereitet",
    "admin.ui.overview.ai.change": "KI einstellen",
    "admin.ui.overview.modules.title": "Module",
    "admin.ui.overview.modules.text": "Was über den Kern hinaus eingeschaltet ist.",
    "admin.ui.overview.modules.on": "eingeschaltet",
    "admin.ui.overview.modules.off": "aus",
    "admin.ui.overview.changes.title": "Letzte Änderungen an den Einstellungen",
    "admin.ui.overview.changes.text": (
        "Was hier oder mit einem Befehl geändert wurde, das Neueste zuerst. Wer die Datei von "
        "Hand ändert, steht nicht dabei."
    ),
    "admin.ui.overview.changes.none": "Es wurde noch nichts geändert.",
    "admin.ui.overview.changes.when": "Wann",
    "admin.ui.overview.changes.reason": "Grund",
    "admin.ui.search.label": "Einstellung suchen",
    "admin.ui.search.placeholder": "Einstellung suchen, zum Beispiel Feiertag",
    "admin.ui.search.one": "1 Treffer für „{{query}}“",
    "admin.ui.search.many": "{{n}} Treffer für „{{query}}“",
    "admin.ui.search.hint": "Ein Klick führt zur Einstellung.",
    "admin.ui.search.nothing": (
        "Versuchen Sie ein anderes Wort, zum Beispiel Wecken, Sprache oder Archiv."
    ),
    "admin.ui.advanced.switch": "Erweitert",
    "admin.ui.advanced.one": "1 erweiterte Einstellung zeigen",
    "admin.ui.advanced.many": "{{n}} erweiterte Einstellungen zeigen",
    "admin.ui.section.needs": "Wirkt erst, wenn „{{name}}“ an ist.",
    "admin.ui.section.setup_again": (
        "Führen Sie nach dem Ändern die Einrichtung erneut aus, sonst wird der Rechner nicht oder "
        "nach dem alten Plan geweckt."
    ),
    "admin.ui.field.differs": "Abweichend",
    "admin.ui.field.reset": "auf Vorgabe zurück",
    "admin.ui.field.reset_of": "{{name}}: auf Vorgabe zurück",
    "admin.ui.field.default": "Vorgabe: {{value}}",
    "admin.ui.field.add": "hinzufügen",
    "admin.ui.field.add_to": "{{name}}: hinzufügen",
    "admin.ui.field.remove": "{{name}} entfernen",
    "admin.ui.field.other_value": "Anderer Wert …",
    "admin.ui.field.no_number": "Hier geht nur eine Zahl.",
    "admin.ui.field.no_whole_number": "Hier geht nur eine ganze Zahl.",
    "admin.ui.field.between": "Erlaubt: {{smallest}} bis {{largest}}.",
    "admin.ui.field.at_least": "Erlaubt: ab {{smallest}}.",
    "admin.ui.field.at_most": "Erlaubt: höchstens {{largest}}.",
    "admin.ui.field.also": "Auch erlaubt: {{values}}.",
    "admin.ui.field.kept": "Es bleibt bei: {{value}}.",
    "admin.ui.field.two_readings": (
        "„{{value}}“ lässt sich auf zwei Arten lesen. Schreiben Sie Tausender ohne Trennzeichen "
        "und drei Nachkommastellen mit einer Null dahinter."
    ),
    "admin.ui.field.as_above": "wie oben",
    "admin.ui.value.on": "an",
    "admin.ui.value.off": "aus",
    "admin.ui.value.empty": "leer",
    "admin.ui.value.entry": "1 Eintrag",
    "admin.ui.value.entries": "{{n}} Einträge",
    "admin.ui.day.monday": "Mo",
    "admin.ui.day.tuesday": "Di",
    "admin.ui.day.wednesday": "Mi",
    "admin.ui.day.thursday": "Do",
    "admin.ui.day.friday": "Fr",
    "admin.ui.day.saturday": "Sa",
    "admin.ui.day.sunday": "So",
    "admin.ui.option.de": "Deutsch",
    "admin.ui.option.en": "Englisch (USA)",
    "admin.ui.option.en_gb": "Englisch (GB)",
    "admin.ui.option.es": "Spanisch",
    "admin.ui.option.ssl": "gleich verschlüsselt (SSL)",
    "admin.ui.option.starttls": "STARTTLS",
    "admin.ui.option.low": "niedrig",
    "admin.ui.option.medium": "mittel",
    "admin.ui.option.high": "hoch",
    "admin.ui.option.omit": "weglassen und melden",
    "admin.ui.option.as_case": "als Vorgang führen",
    "admin.ui.option.general": "nur als Text lesen",
    "admin.ui.entry.add": "Eintrag hinzufügen",
    "admin.ui.entry.add_to": "{{name}}: Eintrag hinzufügen",
    "admin.ui.entry.new": "Neuer Eintrag",
    "admin.ui.entry.up": "nach oben",
    "admin.ui.entry.down": "nach unten",
    "admin.ui.entry.remove": "Eintrag entfernen",
    "admin.ui.entry.added": "{{name}}: neu",
    "admin.ui.entry.removed": "{{name}}: entfällt",
    "admin.ui.entry.order": "Einträge in dieser Folge: {{names}}",
    "admin.ui.mode.continuous.title": "Dauerbetrieb",
    "admin.ui.mode.continuous.text": (
        "Der Rechner läuft immer. Nötig, wenn Fragen sofort beantwortet werden sollen."
    ),
    "admin.ui.mode.saving.title": "Energiesparmodus",
    "admin.ui.mode.saving.text": (
        "Der Rechner schläft und wacht zu festen Zeiten auf. Fragen warten bis zum nächsten Wecken."
    ),
    "admin.ui.connector.none": "Keine KI",
    "admin.ui.connector.none_text": "Nur lesen und suchen",
    "admin.ui.connector.suits": "Passt zu {{name}}.",
    "admin.ui.connector.suggest": (
        "Zu {{connector}} passt die Rechenweise „{{name}}“. Zurzeit gilt „{{current}}“."
    ),
    "admin.ui.connector.take": "Auf „{{name}}“ umstellen",
    "admin.ui.module.on": "{{name}} ist eingeschaltet",
    "admin.ui.module.off": "{{name}} ist ausgeschaltet",
    "admin.ui.module.switch": "{{name}} einschalten",
    "admin.ui.module.shared": "Gemeinsamer Teil. Schaltet sich mit {{names}} von selbst ein.",
    "admin.ui.module.stopped": "Eingeschaltet, läuft aber zurzeit nicht:",
    "admin.ui.module.unusable": (
        "Dieses Modul ist zurzeit nicht nutzbar. Nennt der Grund einen falschen Wert, ist er in "
        "der Konfigurationsdatei zu berichtigen:"
    ),
    "admin.ui.secret.set": "gesetzt",
    "admin.ui.secret.missing": "nicht gesetzt",
    "admin.ui.secret.unknown": "unbekannt, die Passwortdatei ist nicht lesbar",
    "admin.ui.secret.placeholder": "neu setzen",
    "admin.ui.secret.label": "{{name}}: neu setzen",
    "admin.ui.secret.send": "Setzen",
    "admin.ui.secret.send_of": "{{name}} setzen",
    "admin.ui.secret.hint": (
        "Wird nie angezeigt, nur ersetzt. „Setzen“ speichert sofort, ohne Prüfen und Speichern."
    ),
    "admin.ui.secret.no_file": (
        "Passwörter lassen sich noch nicht setzen, weil keine Datei dafür eingetragen ist. Tragen "
        "Sie zuerst eine ein und speichern Sie."
    ),
    "admin.ui.secret.file_unsaved": (
        "Die Datei mit Passwörtern ist ausgefüllt, aber noch nicht gespeichert. Speichern Sie "
        "zuerst, dann lassen sich Passwörter setzen."
    ),
    "admin.ui.secret.to_file": "Zu „{{name}}“ auf der Seite „{{page}}“",
    "admin.ui.secret.waiting": (
        "Eingetippt, aber noch nicht gesetzt: {{names}}. Dafür gibt es den Knopf „Setzen“ neben "
        "dem Feld."
    ),
    "admin.ui.secret.no_answer": (
        "Die Verwaltung hat nicht geantwortet. Ob der Wert gesetzt wurde, ist nicht bekannt; "
        "geben Sie ihn noch einmal ein."
    ),
    "admin.ui.action.check": "Verbindung prüfen",
    "admin.ui.action.read_pointer": "Lesezeiger anlegen",
    "admin.ui.action.read_pointer_new": "Lesezeiger neu anlegen",
    "admin.ui.action.yes": "Ja",
    "admin.ui.action.cancel": "Abbrechen",
    "admin.ui.action.running": "Läuft. Das kann eine Minute dauern.",
    "admin.ui.action.unsaved": (
        "Es gelten die gespeicherten Werte. Ihre Änderungen sind noch nicht gespeichert."
    ),
    "admin.ui.action.no_answer": (
        "Die Verwaltung hat nicht geantwortet. Ob es geklappt hat, ist nicht bekannt."
    ),
    "admin.ui.senders.title": "Unbekannte Absender",
    "admin.ui.senders.none": "Keine unbekannten Absender.",
    "admin.ui.senders.identifier": "Kennung",
    "admin.ui.senders.name": "Name",
    "admin.ui.senders.name_of": "Name für {{identifier}}",
    "admin.ui.senders.last": "Zuletzt",
    "admin.ui.senders.look_up": "Bei {{name}} nachsehen",
    "admin.ui.senders.release": "Freischalten",
    "admin.ui.senders.release_of": "{{identifier}} freischalten",
    "admin.ui.senders.no_name": "Bitte einen Namen eintragen.",
    "admin.ui.senders.waiting": "Eingetippte Namen, noch nicht freigeschaltet: {{names}}.",
    "admin.ui.foot.one": "1 Änderung ist noch nicht gespeichert.",
    "admin.ui.foot.many": "{{n}} Änderungen sind noch nicht gespeichert.",
    "admin.ui.foot.discard": "Verwerfen",
    "admin.ui.foot.review": "Prüfen und speichern",
    "admin.ui.review.title": "Änderungen prüfen",
    "admin.ui.review.setting": "Einstellung",
    "admin.ui.review.before": "Bisher",
    "admin.ui.review.after": "Neu",
    "admin.ui.review.effect": "Gilt ab der nächsten Runde des Scan-Rechners.",
    "admin.ui.review.setup": (
        "Danach muss die Einrichtung einmal laufen, sonst weckt den Rechner noch der alte Plan."
    ),
    "admin.ui.review.why": "Grund der Änderung, steht später im Protokoll",
    "admin.ui.review.back": "Zurück",
    "admin.ui.review.save": "Speichern",
    "admin.ui.review.keep": "Neu laden und meine Änderungen behalten",
    "admin.ui.review.lost": (
        "Diese Änderungen sind entfallen, weil es die Einstellung nicht mehr gibt: {{names}}."
    ),
    "admin.ui.review.nothing_left": (
        "Neu geladen. Es ist nichts mehr zu speichern, Ihre Werte stehen schon so in der "
        "Konfiguration."
    ),
    "admin.ui.review.not_reloaded": (
        "Das Neuladen hat nicht geklappt. Ihre Änderungen sind noch da, versuchen Sie es gleich "
        "noch einmal."
    ),
    "admin.ui.review.unsure": (
        "Ob gespeichert wurde, ist nicht bekannt. Laden Sie die Seite neu und sehen Sie nach, "
        "bevor Sie es noch einmal versuchen."
    ),
    "admin.ui.dossiers.title": "Was das für fertige Akten bedeutet",
    "admin.ui.dossiers.loading": "Die Folgen für fertige Akten werden berechnet.",
    "admin.ui.dossiers.unknown": (
        "Was die Änderungen für fertige Akten bedeuten, lässt sich gerade nicht berechnen."
    ),
    "admin.ui.saved": "Gespeichert. Die Änderungen gelten ab der nächsten Runde des Scan-Rechners.",
    "admin.ui.saved_setup": (
        "Führen Sie jetzt die Einrichtung einmal aus, sonst weckt den Rechner noch der alte Plan."
    ),
    "admin.ui.problem.title": "Die Konfiguration kann nicht gelesen werden",
    "admin.ui.problem.text": (
        "Der Scan-Rechner arbeitet damit ebenfalls nicht. Berichtigen Sie den genannten Wert in "
        "der Datei und laden Sie dann neu."
    ),
    "admin.ui.problem.kept": (
        "Ihre noch nicht gespeicherten Änderungen ({{n}}) bleiben erhalten, solange diese Seite "
        "offen ist."
    ),
    "admin.ui.gone.text": (
        "Die Verwaltung antwortet nicht, vermutlich ist sie beendet. Ihre Eingaben bleiben hier "
        "sichtbar, sind aber nicht gespeichert. Öffnen Sie die Verwaltung neu und tragen Sie sie "
        "dort ein."
    ),
    "admin.ui.gone.retry": "Noch einmal versuchen",
    "admin.ui.gone.saving": (
        "Die Verwaltung hat nicht geantwortet. Ob gespeichert wurde, ist nicht bekannt. Öffnen "
        "Sie die Verwaltung neu und sehen Sie dort nach."
    ),
    "admin.ui.stop.button": "Verwaltung beenden",
    "admin.ui.stop.anyway": "Trotzdem beenden",
    "admin.ui.stop.done": "Die Verwaltung ist beendet",
    "admin.ui.stop.close": (
        "Sie können diese Seite jetzt schließen. Der Scan-Rechner arbeitet weiter."
    ),
    "admin.ui.error.changed_meanwhile": (
        "Die Konfiguration hat sich inzwischen geändert. Es wurde nichts gespeichert."
    ),
    "admin.ui.error.no_reason": "Bitte einen Grund eintragen.",
    "admin.ui.error.invalid": "Es wurde nichts gespeichert:",
    "admin.ui.error.invalid_value": "Dieser Wert ist nicht möglich.",
    "admin.ui.error.read_only": "Diese Einstellung wird hier nur angezeigt.",
    "admin.ui.error.unknown_setting": "Diese Einstellung gibt es nicht mehr.",
    "admin.ui.error.set_and_removed": (
        "Diese Einstellung sollte zugleich geändert und zurückgesetzt werden."
    ),
    "admin.ui.error.module_unusable": "Dieses Modul könnte danach nicht arbeiten.",
    "admin.ui.error.config_unusable": (
        "Die Konfiguration wäre danach nicht lesbar oder ist es schon jetzt nicht."
    ),
    "admin.ui.error.aborted": "Dabei ist ein Fehler aufgetreten. Versuchen Sie es noch einmal.",
    "admin.ui.error.bad_request": (
        "Die Verwaltung hat die Anfrage nicht verstanden. Laden Sie die Seite neu."
    ),
    "admin.ui.error.too_large": "Das ist zu viel auf einmal. Speichern Sie in kleineren Schritten.",
    "admin.ui.error.no_access": (
        "Diese Seite gehört zu einer Verwaltung, die schon beendet ist. Öffnen Sie sie neu."
    ),
    "admin.ui.error.unknown_secret": "Dieses Passwort kennt die Verwaltung nicht.",
    "admin.ui.error.secret_refused": "Der Wert wurde nicht gesetzt.",
    "admin.ui.error.not_running": (
        "Das Modul läuft nicht. Schalten Sie es ein und speichern Sie, dann geht es hier weiter."
    ),
    "admin.ui.error.action_running": (
        "Es läuft schon eine andere Aktion. Versuchen Sie es, wenn sie fertig ist."
    ),
    "admin.ui.error.unknown_action": "Diese Aktion gibt es nicht.",
    "admin.ui.error.bad_arguments": "Dafür fehlt eine Angabe.",
    "admin.ui.error.no_output": "Das hat nicht geklappt. Einen Grund hat das Modul nicht genannt.",
    "admin.ui.backup.comment": "Kommentar (freiwillig)",
    "admin.ui.backup.example": "Zum Beispiel: mehr Spielraum, weil nachts zu viel liegen blieb",
    "admin.ui.backup.create": "Sicherung anlegen",
    "admin.ui.backup.created": "Die Sicherung ist angelegt.",
    "admin.ui.backup.unsaved": (
        "Gesichert wird nur, was gespeichert ist. Ihre Änderungen sind noch nicht gespeichert."
    ),
    "admin.ui.backup.reading": "Die Sicherungen werden gelesen.",
    "admin.ui.backup.none": "Es gibt noch keine Sicherung.",
    "admin.ui.backup.when": "Zeitpunkt",
    "admin.ui.backup.note": "Kommentar",
    "admin.ui.backup.comment_of": "Kommentar zur Sicherung vom {{time}}",
    "admin.ui.backup.comment_save": "Kommentar speichern",
    "admin.ui.backup.comment_save_of": "Kommentar zur Sicherung vom {{time}} speichern",
    "admin.ui.backup.comment_saved": "Der Kommentar ist gespeichert.",
    "admin.ui.backup.waiting": "Ein Kommentar zu einer Sicherung ist noch nicht gespeichert.",
    "admin.ui.backup.folder": (
        "Die Sicherungen liegen im Ordner `{{folder}}`. Die Verwaltung löscht keine davon; was Sie "
        "nicht mehr brauchen, entfernen Sie dort selbst."
    ),
    "admin.ui.backup.base": (
        "Ein Teil der Einstellungen steht in der Datei `{{file}}`. Sie liegt in einem anderen "
        "Ordner und gehört womöglich mehreren Rechnern. Deshalb wird sie weder gesichert noch "
        "zurückgespielt."
    ),
    "admin.ui.backup.restore": "Zurückspielen",
    "admin.ui.backup.restore_of": "Sicherung vom {{time}} zurückspielen",
    "admin.ui.backup.first": (
        "Sie haben Änderungen, die noch nicht gespeichert sind. Speichern oder verwerfen Sie sie "
        "zuerst."
    ),
    "admin.ui.backup.same": (
        "Diese Sicherung entspricht dem jetzigen Stand. Es gibt nichts zurückzuspielen."
    ),
    "admin.ui.backup.no_value": (
        "Keine Einstellung bekommt dadurch einen anderen Wert. Es ändert sich nur, was sonst in "
        "den Dateien steht."
    ),
    "admin.ui.backup.files": "Ersetzt werden diese Dateien: {{names}}.",
    "admin.ui.backup.before": (
        "Vorher werden die jetzt geltenden Einstellungen automatisch gesichert."
    ),
    "admin.ui.backup.not_running": (
        "Nach dem Zurückspielen läuft nicht alles, was in dieser Sicherung eingeschaltet ist. "
        "Zurückspielen können Sie trotzdem. Der Grund:"
    ),
    "admin.ui.backup.restart": (
        "Auch ein Speicherort ändert sich. Er gilt erst, wenn der Dienst auf dem Scan-Rechner neu "
        "gestartet ist."
    ),
    "admin.ui.backup.refused": "Es wurde nichts zurückgespielt:",
    "admin.ui.backup.unusable": "Diese Sicherung lässt sich nicht zurückspielen:",
    "admin.ui.backup.meanwhile": (
        "Die Einstellungen haben sich inzwischen geändert. Es wurde nichts zurückgespielt. Unten "
        "steht der Vergleich mit dem neuen Stand."
    ),
    "admin.ui.backup.unsure": (
        "Ob alles zurückgespielt wurde, ist nicht bekannt. Laden Sie die Seite neu und sehen Sie "
        "nach, bevor Sie es noch einmal versuchen."
    ),
    "admin.ui.backup.gone": (
        "Die Verwaltung hat nicht geantwortet. Ob zurückgespielt wurde, ist nicht bekannt. Öffnen "
        "Sie die Verwaltung neu und sehen Sie dort nach."
    ),
    "admin.ui.backup.done": (
        "Die Sicherung vom {{time}} ist zurückgespielt. Sie gilt ab der nächsten Runde des "
        "Scan-Rechners."
    ),
    "admin.ui.error.unknown_backup": "Diese Sicherung gibt es nicht mehr.",
    "admin.ui.error.backup_unusable": "Die Sicherung ist beschädigt oder unvollständig.",
    "admin.ui.error.backup_failed": (
        "Beim Lesen oder Schreiben der Sicherungen ist ein Fehler aufgetreten."
    ),
    "admin.ui.error.restore_failed": "Beim Zurückspielen ist ein Fehler aufgetreten.",
    "admin.ui.error.shape_invalid": (
        "Die Akte wäre danach nicht mehr gültig, die Projektseiten würden nicht mehr neu gebaut."
    ),
    "admin.ui.error.parties_invalid": (
        "Die Felder der Beteiligtenliste wären danach nicht mehr gültig."
    ),
    # The editor of the dossier
    "admin.ui.editor.intro": (
        "Links wählen, rechts ändern. Abschnitte, Schnipsel und Felder lassen sich auch an ihren "
        "Platz ziehen."
    ),
    "admin.ui.editor.rest": "Weitere Einstellungen",
    "admin.ui.editor.fine": "Feineinstellungen ({{n}})",
    "admin.ui.editor.right": "Gewählte Stelle",
    "admin.ui.editor.undo": "Rückgängig",
    "admin.ui.editor.due": (
        "Nach dem Speichern werden alle Akten einmal geprüft und ihre Seiten neu gebaut. Das "
        "allein startet keine KI."
    ),
    "admin.ui.editor.unfold": "Alles aufklappen",
    "admin.ui.editor.fold": "Alles zuklappen",
    "admin.ui.editor.copy": "Aufbau als Text kopieren",
    "admin.ui.editor.text.title": "Aufbau der Akte",
    "admin.ui.editor.templates": "Vorlagen",
    "admin.ui.editor.flawed": "Hier fehlt etwas",
    "admin.ui.editor.unnamed": "Ohne Namen",
    "admin.ui.editor.new_entry": "Neuer Eintrag",
    "admin.ui.editor.instruction": "Anweisung an die KI",
    "admin.ui.editor.remove": "„{{name}}“ entfernen",
    "admin.ui.editor.add.section": "Neuer Abschnitt",
    "admin.ui.editor.add.snippet": "Neuer Schnipsel",
    "admin.ui.editor.add.field": "Neues Feld",
    "admin.ui.editor.add.subfield": "Neues Unterfeld",
    "admin.ui.editor.add.list": "Neue Werteliste",
    "admin.ui.editor.add.pattern": "Neues Datumsmuster",
    "admin.ui.editor.see.used": "Wirkt bei:",
    "admin.ui.editor.see.used_when_on": "Wirkt erst, wenn die Liste eingeschaltet ist:",
    "admin.ui.editor.see.searched": "Gesucht wird nach:",
    "admin.ui.editor.see.found": "Dabei hilft dieses Suchmuster:",
    "admin.ui.editor.legend.section": "Abschnitt",
    "admin.ui.editor.legend.section.text": "eine Überschrift auf der Projektseite",
    "admin.ui.editor.legend.snippet": "Schnipsel",
    "admin.ui.editor.legend.snippet.text": "eine Datei, die die KI in einem Zug schreibt",
    "admin.ui.editor.legend.field": "Feld",
    "admin.ui.editor.legend.field.text": "eine einzelne Angabe darin",
    "admin.ui.editor.legend.pattern": "Suchmuster",
    "admin.ui.editor.legend.pattern.text": "findet Stellen im Text, ohne KI",
    "admin.ui.editor.legend.program": "Programm",
    "admin.ui.editor.legend.program.text": "schreibt das Programm selbst, ohne KI",
    "admin.ui.editor.about.title": "Was ist ein Schnipsel?",
    "admin.ui.editor.about.text": (
        "Eine Akte besteht aus Schnipseln. Jeder ist eine kleine Datei zu einem Thema, die die "
        "KI mit einer eigenen Anweisung füllt. Die Projektseite setzt sie unter ihren "
        "Überschriften zusammen."
    ),
    "admin.ui.editor.about.advice": (
        "Ein Schnipsel beantwortet am besten genau eine Frage. Was Sie später sicher finden "
        "wollen, gehört in ein Feld mit festen Begriffen oder Datum, nicht in freien Text."
    ),
    "admin.ui.editor.header.note": (
        "Diese Angaben stehen oben in jeder Akte. Um die Listen danach zu sortieren und zu "
        "filtern, tragen Sie sie unter „{{columns}}“ ein."
    ),
    "admin.ui.editor.parties.search": "Suche nach Fundstellen",
    "admin.ui.editor.parties.search.note": (
        "Damit findet das Programm Stellen, an denen ein Beteiligter stehen kann. Der Text "
        "rundherum geht an die KI, dazu Datum, Absender, Betreff und Pfad aller Mails des Vorgangs."
    ),
    "admin.ui.editor.parties.off": (
        "Die Liste ist ausgeschaltet. Was Sie hier einstellen, wirkt erst, wenn sie eingeschaltet "
        "ist."
    ),
    "admin.ui.editor.reading.title": "Wie die KI Dokumente liest",
    "admin.ui.editor.reading.note": (
        "Bevor eine Akte entsteht, liest die KI jedes Dokument einzeln und hält Angaben fest. "
        "Diese Einstellungen gelten für Schnipsel „KI aus den Angaben“. „Schlüsselwörter“, "
        "„Kerndokumente: Platz für Stellen“, „Kerndokumente: Text vor dem Wort“ und "
        "„Kerndokumente: Text nach dem Wort“ gelten außerdem für Schnipsel „KI aus den "
        "Dokumenten“ und für den Kopf der Akte, „Hinweise beim Schreiben der Akte“ gilt nur dort."
    ),
    "admin.ui.editor.section.title": "Überschrift",
    "admin.ui.editor.section.source": "Woher kommt der Inhalt?",
    "admin.ui.editor.section.block": "Programmblock",
    "admin.ui.editor.section.links": "Verweise auf Notizen, Dokumentindex und Beteiligte hier",
    "admin.ui.editor.section.links.hint": (
        "Genau ein Abschnitt zeigt sie. Schalten Sie ihn hier ein, geht er beim anderen aus."
    ),
    "admin.ui.editor.source.ai": "KI aus den Dokumenten",
    "admin.ui.editor.source.facts": "KI aus den Angaben",
    "admin.ui.editor.source.script": "Programm",
    "admin.ui.editor.source.fixed": "Fester Text",
    "admin.ui.editor.source.none": "Ohne Herkunft",
    "admin.ui.editor.source.ai.note": (
        "Die KI schreibt die Schnipsel dieses Abschnitts mit Blick auf die Dokumente. Sie liest "
        "dafür nur die Kerndokumente. Welche das sind, tragen Sie auf der Seite „Einlesen“ unter "
        "„Wortlisten der Firma“ in der Zeile „Kerndokumente“ ein. Ab Werk ist die Zeile leer. "
        "Solange dort nichts steht, bleiben die Schnipsel in der Regel leer."
    ),
    "admin.ui.editor.source.facts.note": (
        "Die KI schreibt die Schnipsel dieses Abschnitts aus den Angaben, die sie vorher je "
        "Dokument festgehalten hat."
    ),
    "admin.ui.editor.source.facts.limit": (
        "Die KI kennt hier nur die Angaben aus den Dokumenten: Termine, Beteiligte, Adresse, "
        "Nummern, Beträge, Fristen und Bedingungen, Leistung, meist mit dem Datum des "
        "Dokuments. Ein Thema, das dort nicht vorkommt, bleibt leer. Dafür einen Abschnitt "
        "„{{source}}“ oder einen eigenen neuen Abschnitt nehmen."
    ),
    "admin.ui.editor.source.script.note": (
        "Diesen Abschnitt schreibt das Programm selbst. Er hat keine Felder."
    ),
    "admin.ui.editor.source.fixed.note": "Dieser Text steht auf jeder Projektseite gleich.",
    "admin.ui.editor.unused.one": (
        "In der Konfiguration steht in diesem Abschnitt trotzdem 1 Schnipsel. Bei dieser Herkunft "
        "wirkt er nicht."
    ),
    "admin.ui.editor.unused.many": (
        "In der Konfiguration stehen in diesem Abschnitt trotzdem {{n}} Schnipsel. Bei dieser "
        "Herkunft wirken sie nicht."
    ),
    "admin.ui.editor.block.edit": "Bearbeitung durch den Scan-Rechner",
    "admin.ui.editor.block.inventory": "Dokumente und Ordner",
    "admin.ui.editor.block.further": "Weiteres",
    "admin.ui.editor.snippet.part": "Dateiname",
    "admin.ui.editor.snippet.part.hint": (
        "Erlaubt sind große und kleine Buchstaben ohne Umlaute, Ziffern, Binde- und Unterstrich, "
        "keine Leerzeichen. Mit einem anderen Dateinamen ist es ein neuer Schnipsel: Die KI füllt "
        "ihn in allen fertigen Akten."
    ),
    "admin.ui.editor.snippet.instruction.hint": (
        "Sagen Sie, was hier stehen soll und was nicht. Eine geänderte Anweisung gilt ab dem "
        "nächsten Schreiben, sie startet nichts von selbst."
    ),
    "admin.ui.editor.snippet.update": "Bei neuen Dokumenten neu schreiben",
    "admin.ui.editor.snippet.update.hint": (
        "Aus: Der Schnipsel bleibt, wie er beim ersten Mal geschrieben wurde."
    ),
    "admin.ui.editor.field.caption": "Beschriftung",
    "admin.ui.editor.field.type": "Art",
    "admin.ui.editor.field.list": "Werteliste",
    "admin.ui.editor.field.new_list": "Neue Werteliste",
    "admin.ui.editor.field.header": "Auch im Kopf der Akte",
    "admin.ui.editor.field.header.hint": (
        "Um die Listen danach zu sortieren und zu filtern, tragen Sie das Feld auch unter "
        "„{{columns}}“ ein."
    ),
    "admin.ui.editor.field.name": "Technischer Name",
    "admin.ui.editor.field.name.hint": (
        "So heißt das Feld in der Datei. Mit einem anderen Namen ist es ein neues Feld."
    ),
    "admin.ui.editor.field.instruction.hint": (
        "Nur nötig, wenn die Beschriftung allein nicht reicht."
    ),
    "admin.ui.editor.type.text": "Text",
    "admin.ui.editor.type.texts": "Mehrere Texte",
    "admin.ui.editor.type.date": "Datum",
    "admin.ui.editor.type.period": "Zeitraum",
    "admin.ui.editor.type.value": "Ein Begriff aus einer Liste",
    "admin.ui.editor.type.values": "Mehrere Begriffe aus einer Liste",
    "admin.ui.editor.type.case": "Andere Akte",
    "admin.ui.editor.type.entries": "Tabelle",
    "admin.ui.editor.type.none": "Ohne Art",
    "admin.ui.editor.find.title": "Was sich sicher finden lässt",
    "admin.ui.editor.find.firm": "Sicher zu finden: Hier stehen nur feste Begriffe oder Formen.",
    "admin.ui.editor.find.free": "Freier Text: Finden hängt vom Wortlaut ab.",
    "admin.ui.editor.find.table": "Eine Tabelle: Es kommt auf ihre Unterfelder an.",
    "admin.ui.editor.find.certain": "Sicher zu finden: {{names}}",
    "admin.ui.editor.find.wording": "Nur über den Wortlaut: {{names}}",
    "admin.ui.editor.find.nothing": "nichts",
    "admin.ui.editor.find.many": (
        "Dieser Schnipsel hat {{n}} Felder. Ab etwa fünf ist er geteilt oft besser: Die KI "
        "antwortet genauer, und beim Neuschreiben ändert sich weniger."
    ),
    "admin.ui.editor.stored.title": "So liegt es in der Datei",
    "admin.ui.editor.lists.name": "Name der Liste",
    "admin.ui.editor.lists.terms": "{{n}} Begriffe",
    "admin.ui.editor.lists.allowed": "Erlaubte Begriffe",
    "admin.ui.editor.lists.per_line": "Ein Begriff je Zeile.",
    "admin.ui.editor.lists.shared": (
        "Ein Begriff je Zeile. {{n}} Felder benutzen diese Liste, die Änderung gilt für alle."
    ),
    "admin.ui.editor.lists.used": "Benutzt von: {{names}}. Darum lässt sie sich nicht entfernen.",
    "admin.ui.editor.lists.unused": "Kein Feld benutzt diese Liste.",
    "admin.ui.editor.pattern.postal_code": "Postleitzahl mit Ort",
    "admin.ui.editor.pattern.postal_code.why": (
        "Wo eine Postleitzahl mit Ort steht, steht meist eine Anschrift, also ein möglicher "
        "Beteiligter."
    ),
    "admin.ui.editor.pattern.postal_code.note": (
        "Einstellbar ist nur das Muster der Postleitzahl. Den Ort dahinter sucht das Programm "
        "immer mit."
    ),
    "admin.ui.editor.pattern.address": "E-Mail-Adresse",
    "admin.ui.editor.pattern.fixed": (
        "Dieses Muster ist im Programm fest und wird hier nur gezeigt."
    ),
    "admin.ui.editor.pattern.date": "Datumsmuster {{n}}",
    "admin.ui.editor.pattern.date.like": "Wie „{{text}}“",
    "admin.ui.editor.pattern.date.examples": "13.05.2025\n3. Mai 2025",
    "admin.ui.editor.pattern.dates": "Datum",
    "admin.ui.editor.pattern.dates.note": (
        "So erkennt das Programm Datumsangaben im Text. Ein Datum wie 2025-05-03 findet es immer, "
        "alle anderen Schreibweisen stehen hier. In die Angaben je Dokument kommen nur Termine, "
        "deren Datum gefunden wurde. Bei „KI aus den Dokumenten“ und im Kopf der Akte prüft das "
        "Programm das nicht."
    ),
    "admin.ui.editor.pattern.for_dates": "für Termine",
    "admin.ui.editor.pattern.for_parties": "für Beteiligte",
    "admin.ui.editor.pattern.whole": "So sucht das Programm",
    "admin.ui.editor.pattern.try": "An einem Text ausprobieren",
    "admin.ui.editor.pattern.hits": "Treffer: {{n}}",
    "admin.ui.editor.pattern.read": "„{{text}}“ liest das Programm als {{date}}.",
    "admin.ui.editor.pattern.dropped": "„{{text}}“ ist für das Programm kein Datum.",
    "admin.ui.editor.pattern.years": (
        "Als Datum zählen nur Tage, die es gibt, in den Jahren {{first}} bis {{last}}."
    ),
    "admin.ui.editor.pattern.unread": "Welches Datum das Programm liest, ließ sich nicht prüfen.",
    "admin.ui.editor.pattern.empty": "Ohne Muster wird danach nicht gesucht.",
    "admin.ui.editor.pattern.untranslatable": (
        "Dieses Muster lässt sich im Browser nicht ausprobieren. Entweder ist es noch "
        "unvollständig, oder es enthält etwas, das nur das Programm versteht. Ob es gültig ist,"
        " zeigt das Speichern."
    ),
    "admin.ui.editor.pattern.sample": (
        "Beispiel GmbH, Musterweg 12, 12345 Musterstadt\n"
        "E-Mail: info@example.com\n"
        "Schreiben vom 03.05.2025, Termin am 7. Juni 2025"
    ),
    "admin.ui.editor.refill.button": "In allen fertigen Akten neu befüllen",
    "admin.ui.editor.refill.note": (
        "Die KI schreibt diesen Teil dann in allen fertigen Akten neu. Das kostet Kontingent. Bis "
        "sie dran war, bleibt dort der bisherige Text stehen."
    ),
    "admin.ui.editor.refill.facts": (
        "Dabei schreibt sie alle Schnipsel mit der Herkunft „{{source}}“ neu, nicht nur diesen."
    ),
    "admin.ui.editor.refill.open": (
        "Vorgemerkt: Nach dem Speichern wird dieser Teil in allen fertigen Akten neu befüllt."
    ),
    "admin.ui.editor.refill.back": "Doch nicht neu befüllen",
    "admin.ui.editor.refill.ordered": "Zuletzt ausgelöst: {{time}}",
    "admin.ui.editor.effect.new_snippet": (
        "Neuer Schnipsel: Nach dem Speichern füllt ihn die KI in allen fertigen Akten nach. Das"
        " kostet Kontingent."
    ),
    "admin.ui.editor.effect.new_snippet_facts": (
        "Neuer Schnipsel: Nach dem Speichern schreibt die KI in allen fertigen Akten alle Teile "
        "aus den Angaben neu, nicht nur diesen. Das kostet Kontingent."
    ),
    "admin.ui.editor.effect.parties": (
        "Vorhandene Einträge der Beteiligtenliste bleiben, wie sie sind. Die Änderung gilt für "
        "neu gefundene Beteiligte."
    ),
    "admin.ui.editor.flaw.no_section": "Die Projektseite hat keinen Abschnitt.",
    "admin.ui.editor.flaw.no_links": (
        "Kein Abschnitt zeigt die Verweise auf Notizen, Dokumentindex und Beteiligte. Schalten "
        "Sie sie bei einem Abschnitt ein."
    ),
    "admin.ui.editor.flaw.many_links": (
        "Mehrere Abschnitte zeigen die Verweise auf Notizen, Dokumentindex und Beteiligte. Es "
        "darf nur einer sein."
    ),
    "admin.ui.editor.flaw.no_title": "Die Überschrift fehlt.",
    "admin.ui.editor.flaw.no_source": "Es ist nicht gewählt, woher der Inhalt kommt.",
    "admin.ui.editor.flaw.no_snippet": "Der Abschnitt braucht mindestens einen Schnipsel.",
    "admin.ui.editor.flaw.no_text": "Der feste Text fehlt.",
    "admin.ui.editor.flaw.no_block": "Es ist kein Programmblock gewählt.",
    "admin.ui.editor.flaw.block_twice": (
        "Dieser Programmblock steht schon in einem anderen Abschnitt."
    ),
    "admin.ui.editor.flaw.no_instruction": "Die Anweisung an die KI fehlt.",
    "admin.ui.editor.flaw.no_fields": "Es braucht mindestens ein Feld.",
    "admin.ui.editor.flaw.no_name": "Der Name fehlt.",
    "admin.ui.editor.flaw.name_twice": "Den Namen „{{name}}“ gibt es hier schon.",
    "admin.ui.editor.flaw.header_twice": "„{{name}}“ steht schon im Kopf der Akte.",
    "admin.ui.editor.flaw.program_name": (
        "Den Namen „{{name}}“ verwendet im Kopf der Akte das Programm selbst. Ein eigenes Feld, "
        "das so heißt, erscheint dort nie. Geben Sie ihm einen anderen technischen Namen."
    ),
    "admin.ui.editor.flaw.no_type": "Diese Art ist hier nicht möglich.",
    "admin.ui.editor.flaw.no_subfields": "Die Tabelle braucht mindestens ein Unterfeld.",
    "admin.ui.editor.flaw.no_list": "Es ist keine vorhandene Werteliste gewählt.",
    "admin.ui.editor.flaw.no_terms": "Die Werteliste hat noch keine Begriffe.",
    "admin.ui.editor.flaw.columns": (
        "Diese Spalten bleiben leer, weil kein Kopffeld diesen technischen Namen hat: {{names}}. "
        "Mögliche Namen: {{possible}}."
    ),
    "admin.ui.editor.flaw.part_letters": (
        "Erlaubt sind nur Buchstaben ohne Umlaute, Ziffern, Binde- und Unterstrich."
    ),
    "admin.ui.editor.flaw.part_taken": (
        "Der Dateiname „{{name}}“ ist vergeben oder vom Programm belegt."
    ),
    "admin.ui.editor.move.to": "Verschieben nach",
    "admin.ui.editor.move.button": "Verschieben",
    "admin.ui.editor.move.name_there": "„{{name}}“ gibt es dort schon.",
    "admin.ui.editor.move.not_in_header": (
        "„{{name}}“ passt nicht in den Kopf der Akte: Dort sind nur Text, Datum und ein "
        "einzelner Begriff möglich."
    ),
    "admin.ui.editor.said.added": "Eintrag angelegt.",
    "admin.ui.editor.said.columns": "Diese Spalten der Listen bleiben damit leer: {{names}}.",
    "admin.ui.editor.said.copied": "Der Aufbau ist kopiert.",
    "admin.ui.editor.said.not_copied": "Der Browser hat das Kopieren nicht erlaubt.",
    "admin.ui.editor.said.moved": "„{{name}}“ verschoben.",
    "admin.ui.editor.said.moved_field": (
        "„{{name}}“ verschoben. Nach dem Speichern schreibt die KI den Teil am neuen Platz in "
        "allen fertigen Akten neu, das kostet Kontingent. Am alten Platz verschwindet das Feld "
        "ohne KI."
    ),
    "admin.ui.editor.said.moved_kept": (
        "„{{name}}“ verschoben. In fertigen Akten verschwindet der Inhalt am alten Platz, sobald "
        "die KI die Beteiligten dieser Akte das nächste Mal prüft. In der Datei bleibt er."
    ),
    "admin.ui.editor.said.removed": "„{{name}}“ entfernt.",
    "admin.ui.editor.said.removed_field": (
        "„{{name}}“ entfernt. In fertigen Akten verschwindet es ohne KI von der Seite. Der Inhalt "
        "bleibt in der Datei, bis die KI diesen Teil das nächste Mal schreibt."
    ),
    "admin.ui.editor.said.removed_kept": (
        "„{{name}}“ entfernt. In fertigen Akten verschwindet es von der Seite, der Inhalt "
        "bleibt in der Datei."
    ),
    "admin.ui.editor.said.removed_party": (
        "„{{name}}“ entfernt. In fertigen Akten verschwindet es, sobald die KI die Beteiligten "
        "dieser Akte das nächste Mal prüft. Der Inhalt bleibt in der Datei."
    ),
    "admin.ui.editor.said.snippet": "Schnipsel „{{name}}“ angelegt.",
    "admin.ui.editor.said.snippet_renamed": (
        "Schnipsel „{{name}}“ angelegt. Weil Namen schon vergeben waren, heißt neu: {{names}}"
    ),
    "admin.ui.editor.said.template": "Aufbau „{{name}}“ übernommen.",
    "admin.ui.editor.said.undone": "Der letzte Schritt ist zurückgenommen.",
    "admin.ui.editor.said.refill": "„{{name}}“ ist zum Neubefüllen vorgemerkt.",
    "admin.ui.editor.said.refill_back": (
        "Der Auftrag, „{{name}}“ neu zu befüllen, ist zurückgenommen."
    ),
    "admin.ui.editor.said.reset": "„{{name}}“ steht wieder auf der Vorgabe.",
    "admin.ui.editor.guide.title": "Neuer Schnipsel in fünf Schritten",
    "admin.ui.editor.guide.template": "Oder übernehmen Sie einen fertigen:",
    "admin.ui.editor.guide.question": "1. Welche Frage soll die Akte beantworten?",
    "admin.ui.editor.guide.question.hint": (
        "Nur eine Notiz für Sie, sie wird nicht gespeichert. Zum Beispiel: Welche Verfahren "
        "kamen vor?"
    ),
    "admin.ui.editor.guide.topic": "2. Wie heißt das Thema?",
    "admin.ui.editor.guide.topic.hint": "Ein oder zwei Wörter. Daraus wird der Dateiname.",
    "admin.ui.editor.guide.ask": "3. Was soll die KI heraussuchen?",
    "admin.ui.editor.guide.ask.hint": (
        "Schreiben Sie es wie für einen neuen Kollegen, auch, was nicht hineingehört."
    ),
    "admin.ui.editor.guide.fields": "4. Welche Angaben gehören hinein?",
    "admin.ui.editor.guide.field": "Beschriftung von Feld {{n}}",
    "admin.ui.editor.guide.rule": "Regel für die KI (nicht nötig)",
    "admin.ui.editor.guide.rule.hint": "Zum Beispiel: nur, was wirklich ausgeführt wurde.",
    "admin.ui.editor.guide.remove": "Feld {{n}} weglassen",
    "admin.ui.editor.guide.place": "5. Unter welche Überschrift kommt es?",
    "admin.ui.editor.guide.new_section": "Eigener neuer Abschnitt",
    "admin.ui.editor.guide.create": "Schnipsel anlegen",
    "admin.ui.editor.guide.cancel": "Abbrechen",
    "admin.ui.editor.guide.waiting": (
        "Ein neuer Schnipsel ist angefangen, aber noch nicht angelegt."
    ),
    "admin.ui.editor.guide.no_topic": "Schritt 2: Das Thema fehlt.",
    "admin.ui.editor.guide.no_ask": "Schritt 3: Die Anweisung an die KI fehlt.",
    "admin.ui.editor.guide.no_caption": "Schritt 4: Ein Feld hat keine Beschriftung.",
    "admin.ui.editor.guide.same_caption": "Schritt 4: Zwei Felder haben dieselbe Beschriftung.",
    "admin.ui.editor.guide.no_terms": "Schritt 4: Eine neue Werteliste hat noch keine Begriffe.",
    "admin.ui.editor.template.choice": "Vorlage",
    "admin.ui.editor.template.whole": "Ganzen Aufbau übernehmen",
    "admin.ui.editor.template.snippet": "Schnipsel „{{name}}“ übernehmen",
    "admin.ui.editor.template.ask": "Aufbau „{{name}}“ übernehmen?",
    "admin.ui.editor.template.replaces": (
        "Das ersetzt alle Abschnitte, Kopffelder und Wertelisten. Die Beteiligtenliste und ihre"
        " Wertelisten bleiben. Schlüsselwörter der Vorlage kommen zu Ihren hinzu. Ihr Text unter"
        " „Welche Widersprüche angezeigt werden“ bleibt; nur wenn dort nichts steht, kommt der Text"
        " der Vorlage hinein."
    ),
    "admin.ui.editor.template.dossiers": (
        "Gibt es schon fertige Akten, schreibt die KI nach dem Speichern in jeder davon alle neuen "
        "Schnipsel und alle Schnipsel, in denen ein Feld neu ist. Bei neuen Kopffeldern schreibt "
        "sie auch den Kopf neu. Das kann viel Kontingent kosten."
    ),
    "admin.ui.editor.template.columns": (
        "Diese Spalten der Listen verlieren ihr Kopffeld: {{names}}"
    ),
    "admin.ui.editor.template.unsaved": (
        "Gespeichert ist damit noch nichts. Sie können den Schritt danach zurücknehmen."
    ),
}
