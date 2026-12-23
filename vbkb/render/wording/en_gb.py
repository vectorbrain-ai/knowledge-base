"""British English wording of the core: `NAME` and `TEXTS`, no code."""

# The name of the language in the (English) job to the AI.
NAME = "English (UK)"

# Defaults of settings that depend on the language (key = setting, `registry.default_value`).
# Every setting marked in the registry stands here; a company value overrides it.
DEFAULTS: dict[str, object] = {
    "features.facts.months": [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ],
    # Date forms besides ISO (fixed in the code): "3 March 2026", "19th February 2026", "3rd day
    # of March 2026", "10 Mar 2026"; "March 3, 2026"; British "03/03/2026" (day first).
    "features.facts.date_patterns": [
        r"(?<![\d.])(?P<day>\d{1,2})(?:st|nd|rd|th)?(?:\s+day\s+of)?\s+"
        r"(?P<month_name>{month_name})\b\.?,?\s+(?P<year>\d{4})(?!\d)",
        r"(?<![\w.])(?P<month_name>{month_name})\b\.?\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?,?\s+"
        r"(?P<year>\d{4})(?!\d)",
        r"(?<![\d/])(?P<day>\d{1,2})/(?P<month>\d{1,2})/(?P<year>\d{4})(?![\d/])",
    ],
    "features.facts.keywords": ["Deadline", "Appointment", "Total", "Amount", "Date"],
    "features.facts.total_from": ["Own quote"],
    "features.facts.own_roles": ["Own company"],
    "features.facts.without_fingerprint": ["Misc"],
    "features.facts.legal_forms": [
        "public limited company",
        "limited liability partnership",
        "limited",
        "ltd",
        "plc",
        "llp",
        "lp",
        "llc",
        "incorporated",
        "inc",
        "corporation",
        "corp",
        "co",
        "and",
    ],
    "features.parties.postal_code_pattern": r"[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}",
    "dossier.misc_caption": "Misc",
    "ai.skill_initial_fill": "{tag}-initial-fill",
    "ai.skill_refresh": "{tag}-refresh",
    "dossier.value_lists": [{"name": "roles", "values": ["Client", "Own company"]}],
    # The project page (sections): only titles and captions are
    # translated; the instructions are the job to the AI and stay English.
    "dossier.page": [
        {
            "title": "Edited by the scan computer",
            "source": "script",
            "script": "edit",
        },
        {
            "title": "A. Key data",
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
                            "caption": "Project",
                            "instruction": (
                                "Name of the project, from the folder name and the documents."
                            ),
                        },
                        {
                            "name": "scope",
                            "type": "text",
                            "caption": "Scope",
                            "instruction": (
                                "What our own company delivers and does in this case, in one "
                                "sentence."
                            ),
                        },
                        {
                            "name": "numbers",
                            "type": "entries",
                            "caption": "Numbers",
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
                            "caption": "Dates",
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
                            "caption": "Amounts",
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
                            "caption": "Location",
                        },
                        {
                            "name": "postcode",
                            "type": "text",
                            "caption": "Postcode",
                        },
                        {
                            "name": "address",
                            "type": "text",
                            "caption": "Address",
                            "instruction": "Street and house number or description.",
                        },
                    ],
                },
            ],
        },
        {
            "title": "B. What it is about",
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
            "title": "C. Parties",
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
                                    "caption": "Role",
                                    "value_list": "roles",
                                },
                                {
                                    "name": "company",
                                    "type": "text",
                                    "caption": "Company",
                                },
                                {
                                    "name": "note",
                                    "type": "text",
                                    "caption": "Note",
                                    "instruction": "Short note on the entry, if needed.",
                                },
                            ],
                        },
                    ],
                },
            ],
        },
        {
            "title": "D. File & folder inventory",
            "source": "script",
            "script": "inventory",
        },
        {
            "title": "E. Status / Open points",
            "source": "ai",
            "snippet": [
                {
                    "part": "status",
                    "instruction": "Current state of the case and the open points.",
                    "fields": [
                        {
                            "name": "state",
                            "type": "texts",
                            "caption": "State",
                        },
                        {
                            "name": "open_points",
                            "type": "texts",
                            "caption": "Open points",
                        },
                    ],
                },
            ],
        },
        {
            "title": "F. Links",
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
                                    "caption": "Case",
                                },
                                {
                                    "name": "identifier",
                                    "type": "text",
                                    "caption": "Identifier",
                                    "instruction": (
                                        "Shared identifier or project number of another party."
                                    ),
                                },
                                {
                                    "name": "reason",
                                    "type": "text",
                                    "caption": "Reason",
                                    "instruction": "Short reason for the relation.",
                                },
                            ],
                        },
                    ],
                },
            ],
        },
        {
            "title": "Further",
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
            "caption": "Role",
        },
        {
            "name": "company",
            "type": "text",
            "instruction": "Name of the company or person.",
            "caption": "Company",
        },
    ],
}

TEXTS: dict[str, str] = {
    # --- Start page: heartbeat and incidents --------------------------------------------------
    "state.last": "Last update {time}",
    "state.quiet": "The scan computer has not reported since {time}.",
    "state.missing": "No heartbeat from the scan computer found",
    "incident.none": "No incidents",
    "incident.without_state": "No details without a heartbeat",
    "incident.open": "{title} · since {time}",
    "incident.fix": "fixed: {title} · {period}",
    "incident.with_reason": "{title} ({reason})",
    "incident.case_failed": "{folder}: not ingested, failed twice ({reason}) · since {time}",
    "incident.not_written": "{what} not written ({reason}) · {time}",
    "incident.case_fix": "fixed: {folder}: not ingested, failed twice ({reason}) · {period}",
    "incident.without_reason": "no details",
    "incident.ledger_not_readable": "Ledger not readable ({error}) — incidents incomplete",
    # What the tick writes, as "<what> not written"
    "heartbeat.overview": "Heartbeat of the overview",
    "heartbeat.inbox": "Heartbeat in the inbox",
    # --- Fault titles -------------------------------------------------------------------------
    "fault.precheck": "Cannot reach {affected}",
    "fault.logout": "AI logged out",
    "fault.halted": "AI halted",
    "fault.ai_from": "AI switched off",
    "fault.quota": "Quota calculator faulty",
    "fault.connector": "AI connector reports a fault",
    "fault.round": "Service round failed",
    "fault.encryption": "Suspected encryption (ransomware)",
    "fault.mail": "Alert: mail not sent",
    "fault.daemon": "Add-on daemon not running",
    "daemon.crashed": "Add-on {addon}: daemon {daemon} crashed",
    "daemon.stuck": "Add-on {addon}: daemon {daemon} stuck since {time}",
    # --- Alert mails --------------------------------------------------------------------------
    "alert.subject": "[Knowledge base{company}] Scan computer: {preamble}{title}",
    "alert.preamble.new": "",
    "alert.preamble.reminder": "Reminder: ",
    "alert.preamble.all_clear": "fixed: ",
    "alert.title.precheck": "cannot reach {affected}",
    "alert.reminder": "The fault is still there.",
    "alert.text.precheck": (
        "Since {time} the scan computer cannot reach {affected}:\n{reason}\n\n"
        "Until then it ingests nothing and retries every few minutes; as soon as everything is "
        "reachable again, it carries on by itself. Please check the volume, network or server."
    ),
    "alert.text.logout": (
        "The AI of the scan computer has been logged out since {time} ({reason}). Until it is "
        "logged in again, no case pages and no keywords are created; ingest and deep scan keep "
        "running. The administrator can log it in again on the scan computer."
    ),
    "alert.text.halted": (
        "The AI of the scan computer has been halted since {time} ({reason}). Please have someone "
        "check whether the AI is reachable and has credit; if the reason mentions the login, it "
        "must be logged in again."
    ),
    "alert.text.ai_from": (
        "AI switched off: three dossiers failed in a row — please check, then run "
        "`vbkb ai-run --ai-reenable`.\nReason: {reason}\nSince {time}."
    ),
    "alert.text.quota": (
        "The quota calculator has been failing since {time} ({reason}): the AI writes no "
        "dossiers by itself; staff requests, ingest and deep scan keep running. Please have "
        "someone look at the scan computer."
    ),
    "alert.text.connector": "Since {time} the AI connector reports a fault:\n{reason}",
    "alert.text.round": "The service round has been failing since {time}:\n{reason}",
    "alert.text.encryption": (
        "{reason}\nSince {time}. The scan computer only reports this; what follows from it is up "
        "to the company."
    ),
    "alert.text.mail": "Since {time} the alert cannot send any mail:\n{reason}",
    "alert.text.daemon": (
        "An add-on daemon has not been running since {time}:\n{reason}\n\nThe scan computer "
        "restarts it on every tick; the details are in the daemon's log in the log folder."
    ),
    "alert.display": "State of the AI connector:\n{display}",
    "alert.fix": "Resolved: {title} ({period}).",
    "alert.fix.quota": ("The quota calculator is working again; the AI works by itself again."),
    "alert.fuss": (
        "The scan computer sends this mail by itself. The alert settings are in the config "
        "under features.alert."
    ),
    "alert.test.title": "Test mail",
    "alert.test.text": (
        "Test mail of the alert: sending works. When the alert is on, the scan computer reports "
        "these events:\n{triggers}"
    ),
    "alert.test.trigger": "- {title}: {when}",
    "alert.test.precheck": "cannot reach the company memory, the ledger or a volume",
    "alert.test.immediately": "immediately",
    "alert.test.to_min": "after {count} minutes in a row",
    "alert.test.to_h": "after {count} hours in a row",
    "alert.test.disabled": "switched off",
    "alert.test.enabled": "The alert is on.",
    "alert.test.is_from": "The alert is off; no mail is sent until it is on.",
    # --- Places of the start check ------------------------------------------------------------
    "place.memory": "the company memory",
    "place.ledger": "the ledger in the work folder",
    "place.volume": "the {type}",
    "place.and": " and ",
    # --- Start check: error lines "<place>: <state> (<path>) — <reason>" ---------------------
    "start_check.memory": "Company memory",
    "start_check.work_dir": "Work folder",
    "start_check.log_folder": "Log folder",
    "start_check.volume": "Volume {type}",
    "start_check.not_reachable": "not reachable",
    "start_check.not_writable": "not writable",
    "start_check.none_folder": "not a folder",
    "start_check.volume_empty": "empty",
    "start_check.ledger_unreadable": "ledger not readable",
    # --- Overall check (`vbkb check`): missing secret, foreign check failed ---------------------
    "secret.missing": (
        "Secret {name} is missing from the secrets file {file} ({for_what}) — add the "
        "line `{name}=…` there."
    ),
    "secret.missing_without_file": (
        "Secret {name} is missing ({for_what}): no secrets file is set in the config ({setting})."
    ),
    "secret.for_what_alert": "sending fault alerts",
    "check.connector_not_possible": "AI connector {name}: check not possible ({reason})",
    "check.addon_not_possible": "Add-on {name}: check not possible ({reason})",
    "check.required_missing": "Required value missing: {name}",
    "check.path_incomplete": (
        "{name} is not a complete path: “{text}” — enter it with a drive or root"
    ),
    "check.quota_missing": "No quota calculator chosen (ai.quota is empty) — the AI is disabled",
    "check.quota_unloadable": (
        "Quota calculator {name} cannot be loaded — the AI is disabled (reason in the log)"
    ),
    "check.quota_unfit": "Quota calculator {name} does not fit ({reason}) — the AI is disabled",
    "check.addon_path_relative": (
        "features.addon_paths: “{path}” must be absolute — the entry is not used"
    ),
    "check.addon_path_missing": (
        "features.addon_paths: the folder {path} does not exist — the entry is not used"
    ),
    "check.addon_twice": (
        "Package {name} lies in more than one add-on folder ({places}) — it is not loaded"
    ),
    "check.no_language_file": "it has no language file for {language}",
    # --- Reading: analyses, series, quote search ----------------------------------------------
    "reader.dimension": "{width}×{height} inch",
    "reader.large_format": "large-format scan ({dimension}) - no OCR",
    "reader.large_format_page": "page {page} large-format scan ({dimension}) - no OCR",
    "reader.attachment_without_name": "Attachment",
    "series.remark.without_text": "sample without text",
    "series.remark.partial": "sample only partly has text",
    "series.remark.outlier": "probably misplaced",
    "quote_search.ref": "derived from {predecessor} — notes there",
    "quote_search.hint": "per quote search, from one of: {entries}",
    "quote_search.back_ref": "commissioned as {successor}",
    # --- Notice board: deep scan --------------------------------------------------------------
    "deep_scan.title_requested": "Deep scan {number} requested · waiting",
    "deep_scan.title_running": "Deep scan {number} running · since {time}",
    "deep_scan.title_finished": "Deep scan {number} finished",
    "deep_scan.title_not_possible": "Deep scan {number} not possible",
    "deep_scan.text_requested": "The scan computer will ingest everything in the next few minutes.",
    "deep_scan.text_running": "This takes a few minutes.",
    "deep_scan.finished_count": "{count} documents ingested.",
    "deep_scan.finished_already_complete": "The case was already fully ingested.",
    "deep_scan.disabled": (
        "Deep scan is switched off on the scan computer. Please ask the administrator on site."
    ),
    # --- Deep scan sheet (analysis in the dossier) --------------------------------------------
    "deep_scan.title": "Deep scan – {name} ({dossier})",
    "deep_scan.source": "Source: `{rel_path}`",
    "deep_scan.full_text": "Full text",
    "human_task.notes": "Notes",
    "human_task.block_open": "Changes to the dossier",
    "human_task.block_adopt": "Changes to the dossier — taken over",
    "human_task.block_end": "<!-- End of changes -->",
    "human_task.placeholder": (
        "%%Placeholder — put detailed analyses of documents from this subfolder here. "
        "Overview: [[_Project]].%%"
    ),
    "deep_scan.not_readable_sentence": ("There is no text from this file. It {reason}."),
    "deep_scan.just_not_readable": (
        "This file cannot be read right now (for example, it is open), so there is no text "
        "from it. It will be tried again in the next run."
    ),
    "deep_scan.once_more_hint": "Tell your AI “try again for project {number}”.",
    # --- Archives: warnings in the table of contents ------------------------------------------
    "archives.encrypted": "{count} file(s) encrypted, not read",
    "archives.links": "{count} link(s) in the archive, not read",
    "archives.not_readable": "Archive not readable ({reason})",
    # --- Notice board: shared by deep scan and dossier ----------------------------------------
    "request.gives_it_not": "Case {number} does not exist.",
    "request.error": (
        "An error occurred during ingest. Please inform the administrator. "
        "(Technical: {technology})"
    ),
    "request.title_several_folder": "Several folders",
    "request.several_folder": (
        "There are several folders for {number}: {folder} — please be more specific."
    ),
    # Special cases in the technical part of a dossier request
    "request.none_dossier": (
        "There is no dossier for the folder {folder}, only the full text of its documents"
    ),
    "request.not_ingest": (
        "{folder} could not be ingested (volume or files not readable right now)"
    ),
    # --- Notice board: preparing a dossier ----------------------------------------------------
    "dossier.title_wait": "Dossier {number} is being prepared · waiting",
    "dossier.title_running": "Dossier {number} is being prepared · running since {time}",
    "dossier.title_finished": "Dossier {number} is ready",
    "dossier.title_empty": "Dossier {number} is still empty",
    "dossier.title_not_possible": "Dossier {number} not possible",
    "dossier.title_ai_not_reachable": "Dossier {number} · waiting, AI not reachable right now",
    "dossier.title_logout": (
        "Dossier {number} · waiting, AI of the scan computer logged out (fault)"
    ),
    "dossier.title_ai_disabled": "Dossier {number} · waiting, AI switched off (fault)",
    "dossier.text_wait": "The dossier will be prepared in the next few minutes.",
    "dossier.text_running": "The dossier is being prepared right now.",
    "dossier.text_finished": "You can now ask about the case.",
    "dossier.text_empty": "There are no documents in the folder yet. Please try again later.",
    "dossier.ai_not_reachable": "The AI is not answering right now. It will carry on by itself.",
    "dossier.logout": (
        "The AI of the scan computer is logged out; waiting will not help. "
        "Ask your AI: “How do I log the scan computer in again?”"
    ),
    "dossier.logout_confirmation": "The confirmation goes to {account}.",
    "dossier.ai_disabled": (
        "The AI of the scan computer is switched off; the request stays pending. "
        "Please inform the administrator."
    ),
    "dossier.disabled": (
        "Preparing dossiers is switched off on the scan computer. "
        "Please ask the administrator on site."
    ),
    "dossier.twice_failed": (
        "The AI failed to prepare the dossier twice — {cause}. "
        "Please inform the administrator; they will check on the scan computer."
    ),
    "dossier.line_of_dossier": "The dossier says: {line}",
    "dossier.not_possible_without_reason": (
        "The dossier could not be prepared. Please inform the administrator."
    ),
    "dossier.title_quota": "Dossier {number} · waiting for AI quota",
    "dossier.title_quota_until": "Dossier {number} · waiting for AI quota until {time}",
    "dossier.quota": "It will then carry on by itself. You do not need to do anything.",
    # --- Page "General": full text state per free folder --------------------------------------
    "full_text.finished": "done",
    "full_text.pending": "pending ({count})",
    "full_text.disabled": "off",
    # --- Web pages in the recorded form -------------------------------------------------------
    "web.create": "created {time}",
    "web.back": "← Back to overview",
    "web.start_page.title": "Knowledge base — Start",
    # Heading of the start page when `company.page_title` is empty
    "company.page_title": "Knowledge base",
    "web.start_page.subline": "Overview of the scan computer",
    "web.start_page.operation": "Operation",
    "web.start_page.activity_title": "Activity log",
    "web.start_page.activity_text": "What the scan computer did recently (last {days} days)",
    "web.activity.title": "Activity log",
    "web.activity.subline": "What the scan computer did · last {days} days",
    "web.activity.timeline": "Timeline",
    "web.activity.search": "Search case …",
    "web.activity.case_new": "Created",
    "web.activity.case_supplement": "Supplemented",
    "web.activity.deep_scan_requested": "Deep scan requested",
    "web.activity.deep_scan_executed": "Deep scan done",
    "web.activity.figure_new": "new cases",
    "web.activity.figure_supplement": "updated cases",
    "web.activity.figure_deep_scan": "deep scans",
    "web.dossier.start": "← Start",
    "web.dossier.reiter_project": "📄 Project overview",
    "web.dossier.reiter_files": "🗂 Files ({count})",
    "web.dossier.documents": "Documents — direct access ({count} files, deduplicated)",
    "web.dossier.search": "Search file or keyword …",
    "web.dossier.stem_folder": "· Root folder ·",
    "web.dossier.series": "{count} × {pattern} (series)",
    "web.dossier.in_archive": "{name} (in {archive})",
    "web.dossier.path": "⧉ Path",
    "web.dossier.fusszeile": (
        "File links point to the source folders · PDF/images inline, Office directly in the app, "
        '"⧉ Path" copies the Windows path'
    ),
    # --- Web pages: overview, lists, general, dossier -----------------------------------------
    "web.start_page.faults": "Faults",
    "web.start_page.cases": "{count} cases · searchable",
    "web.start_page.a_case": "1 case · searchable",
    "web.start_page.was_read": "{was_read} of {overall} folders read",
    "web.start_page.locked_a": "1 locked folder",
    "web.start_page.locked_more": "{count} locked folders",
    "web.list.num": "No.",
    "web.list.name": "Name",
    "web.list.documents": "#Docs",
    "web.list.incorporated": "Incorporated up to",
    "web.list.search": "Search {fields} …",
    "web.list.search_and": " or ",
    "web.activity.nothing": "There was no work in this period.",
    "web.general.title": "General",
    "web.general.name": "Name",
    "web.general.documents": "Documents",
    "web.general.full_text": "Full text",
    "web.general.state": "As of",
    "web.general.not_readable": "Not readable ({count})",
    "web.general.once_more": "Tell your AI “try again for project {name}”",
    "web.dossier.reiter_parties": "Parties",
    "web.dossier.incorporated_until": "incorporated up to {date}",
    "web.dossier.still_not": "Papers from {date} not yet incorporated",
    "web.dossier.without_keywords": "no keywords yet",
    "web.dossier.none_directory": (
        "There is no keyword index for this case yet. It is created by the deep scan — "
        "request it when you open the case in your AI."
    ),
    "web.dossier.nachzuegler_a": (
        "1 document is not in the keyword index yet. Request a new deep scan when you open the "
        "case in your AI."
    ),
    "web.dossier.nachzuegler_more": (
        "{count} documents are not in the keyword index yet. Request a new deep scan when you "
        "open the case in your AI."
    ),
    "web.index_ref": "[[INDEX|Project overview (INDEX)]]",
    # --- Project page `_Project.md`: status, placeholders, boxes ------------------------------
    "case_page.status": "Status",
    "case_page.skeleton": "Not prepared yet — the scan computer fills this dossier.",
    "case_page.still_not_captured": "not captured yet",
    "case_page.excluded": "Case excluded ({date})",
    "case_page.excluded_text": (
        "The folder is no longer read. This page, the parts and the notes are kept."
    ),
    "case_page.box.missing": "Missing",
    "case_page.box.missing_entry": "missing: {entry}",
    "case_page.box.uncertain": "Uncertain",
    "case_page.box.from_notes": "Taken from the notes",
    "case_page.box.not_adopt": "Not taken over ({count})",
    "case_page.period_from": "from {date}",
    "case_page.period_until": "until {date}",
    # --- Suspected encryption -----------------------------------------------------------------
    "suspicion.warning": (
        "Suspected encryption (ransomware): {share} % of the last {last} files read "
        "not readable ({count})"
    ),
    # --- Sweep and poll: result of a run (output on the scan computer) ------------------------
    "run.sweep": "Sweep",
    "run.poll": "Poll",
    "run.finished": ("{what} finished: {was_read} read, {failed} failed, {overlooked} skipped."),
    "run.twice_failed": "failed twice at this state",
    "run.not_assigned": "not assigned ({reason})",
    "run.read_error": "read error at {reason}",
    "run.failed": "Run failed: {reason}",
    "run.skipped": "{reason} — skipped.",
    "run.start_check_failed": "Start check failed:\n{lines}",
    "run.occupied": "An ingest process is already running",
    "run.occupied_by": "An ingest process is already running ({holder})",
    # --- Ingest by hand (`vbkb run --case`): result (output on the scan computer) --------------
    "run.case.occupied": "{occupied} — nothing read, no “try again”.",
    "run.case.not_read": "Not read: {reason}",
    "run.case.unknown": "There is no case {search}.",
    "run.case.ambiguous": (
        "There are several folders for {search}: {names} — please be more specific."
    ),
    "run.case.not_assigned": "{named}: not assigned ({reason}) — nothing read.",
    "run.case.read_error": "{named}: read error at {reason} — not read.",
    "run.case.failed": "{named}: not read ({reason})",
    "run.case.twice_failed": "{named}: failed twice at this state — not read.",
    "run.case.was_read": "{named}: read — {dossier}",
    # --- Dossier assignment: reason for “not assigned” ----------------------------------------
    "assignment.keys_unreadable": "Dossier keys not readable ({reason})",
    "assignment.key_taken": "Key already taken by {owner}",
    # --- Service: end (output on the scan computer) -------------------------------------------
    "service.lock_failed": "Could not take the lock of the service ({reason})",
    "service.occupied": "[Service] already running ({holder}) — this start ends.",
    "service.finished": "Service finished after {count} rounds.",
    # Prefix of the fault line when the config of the round is not usable
    "service.config": "Config",
    "heartbeat.page": "Page {name}",
    "heartbeat.occurrences": "Occurrences in {name}",
    "heartbeat.document_index": "Document index of {name}",
    "heartbeat.sidecar": "List of logs and images of {name}",
    "heartbeat.web_page": "Web page of {name}",
    "heartbeat.dossier_structure": "Dossier structure",
    "heartbeat.customization": "Customisation",
    "heartbeat.web_output": "Web output",
    "heartbeat.clean_up": "Clean-up",
    "heartbeat.quote_search": "Quote search",
    "heartbeat.folder_directory": "Folder directory",
    # --- Reconcile: end (output on the scan computer) -----------------------------------------
    "reconcile.notice.failed": "Reconcile failed: {reason}",
    "reconcile.notice.finished": "Reconcile done: {hits} hits, {new} of them new — {location}",
    # --- AI process: end, “AI back on” (output on the scan computer) --------------------------
    "ai_process.lock_failed": "Could not take the lock of the AI process ({reason})",
    "ai_process.occupied": "[AI round] already running ({holder}) — this start ends.",
    "ai_process.finished": "AI process finished after {count} rounds.",
    "ai_process.not_disabled": "The AI was not switched off.",
    "ai_process.reenabled": "The AI is switched on again. It had been switched off: {text}",
    # --- AI process: quota report (`vbkb ai-run --quota-report`) -------------------------------
    # --- Warning of `vbkb ai-quota` (framed by `quota_warning`) -------------------------------
    "ai_quota.warning": (
        "IMPORTANT! IMPORTANT! From now on this computer uses your AI credit if you are not "
        "careful!!!"
    ),
    "ai_report.title": "AI quota — as of {time}",
    "ai_report.connector": "AI connector: {name}",
    "ai_report.connector_none": "AI connector: none — AI switched off",
    "ai_report.fault": "Fault {trigger}: {text}",
    "ai_report.no_display": "No connector display.",
    "ai_report.sessions": "Running sessions:",
    "ai_report.sessions_none": "Running sessions: none",
    "ai_report.session_since": " since {time:%H:%M}",
    "ai_report.without_dossier": "no dossier",
    "ai_report.requests": "Requests: {count}",
    "ai_report.requests_none": "Requests: none",
    "ai_report.running_none": "Running, not yet prepared: none",
    "ai_report.running_one": "Running, not yet prepared: 1 dossier, {size} KB of text",
    "ai_report.running": "Running, not yet prepared: {count} dossiers, {size} KB of text",
    "ai_report.refill_none": "To be refilled: none",
    "ai_report.refill_one": "To be refilled: 1 dossier",
    "ai_report.refill": "To be refilled: {count} dossiers",
    "ai_report.legacy": "Legacy stock: {filled} filled, {open} open; {forecast}",
    "ai_report.abandoned": "Abandoned dossiers:",
    "ai_report.abandoned_none": "Abandoned dossiers: none",
    "ai_report.forecast.nothing_open": "nothing open",
    "ai_report.forecast.paused": "paused (ai.legacy_prepare is off)",
    "ai_report.forecast.unknown": (
        "done in about: cannot be estimated (no initial fill in {days} days)"
    ),
    "ai_report.forecast.day": "done in about {days} day",
    "ai_report.forecast.days": "done in about {days} days",
    # --- AI: connector declines before the start ----------------------------------------------
    "ai.wait": "waiting ({reason})",
    "ai.wait_until": "waiting until {time} ({reason})",
    "ai.quota_faulty": "Quota calculator faulty ({error})",
    # --- AI: categories and work steps in plain words -----------------------------------------
    "ai.category.request": "Request",
    "ai.category.maintenance": "Maintenance",
    "ai.category.legacy": "Legacy",
    "ai.step.initial_fill": "Initial fill",
    "ai.step.update": "Update",
    "ai.step.refill": "Refill",
    "ai.step.key_facts": "Key facts",
    "ai.step.documents": "Keywords and facts",
    "ai.step.parties": "Parties",
    "ai.step.calibration": "Calibration",
    "ai.forecast_nothing": "nothing open",
    "ai.forecast_unknown": ("done in about: cannot be estimated (no initial fill in {days} days)"),
    "ai.forecast_day": "done in about 1 day",
    "ai.forecast_days": "done in about {days} days",
    # --- AI: page "AI quota" (core part) and its card on the start page -----------------------
    "web.ai.title": "AI quota",
    "web.ai.manifest": "Fill level, current work, what is waiting, legacy",
    "web.ai.subline": "What the AI of the scan computer uses and what comes next",
    "web.ai.condition_ok": "The AI process is running.",
    "web.ai.condition_running_not": "The AI process is not running — nothing is being prepared.",
    "web.ai.without_connector": "AI switched off: no AI connector set (ai.connector).",
    "web.ai.running": "Running now",
    "web.ai.running_none": "No AI session is running right now.",
    "web.ai.session": "{dossier} · {category} · {type}",
    "web.ai.since": "since {time}",
    "web.ai.naechstes": "Next",
    "web.ai.requests": "Requests",
    "web.ai.open": "{count} open",
    "web.ai.size": "{kb} KB",
    "web.ai.wait": "waiting: {reason}",
    "web.ai.wait_until": "waiting until {time}: {reason}",
    "web.ai.maintenance": "Maintenance",
    "web.ai.parties": "{count} parties to catch up",
    "web.ai.initial_fill_wait": "Legacy waiting: {reason}",
    "web.ai.initial_fill_wait_until": "Legacy waiting until {time}: {reason}",
    "web.ai.legacy": "Legacy",
    "web.ai.legacy_rests": (
        "Resting cases that have never been prepared stay as they are; they are not prepared on "
        "their own (ai.legacy_prepare is off)."
    ),
    "web.ai.legacy_state": "{filled} filled, {open} open; {forecast}",
    "web.ai.connector": "AI connector: {name}",
    "web.ai.fusszeile": (
        "At the top the state of the scan computer, below it the display of the AI connector. "
        "Rewritten as soon as something changes."
    ),
    # --- AI: fault text from the circuit breakers (names dossiers) ----------------------------
    "circuit_breaker.halted": "{dossier}: {reason}",
    "circuit_breaker.ai_from": "three dossiers failed in a row: {dossiers}",
    # --- AI: box "Taken from the notes" in the key facts --------------------------------------
    "key_facts.adopt": "{thing} — {source}",
    "key_facts.widerrufen": "Revoked: {thing} — {source}",
    "key_facts.source_change": "{who}, {time}",
    "key_facts.source_day_note": "Note from {date}",
    "key_facts.source_note": "Note",
    # --- Side sheets of the dossier: inventory, edit line, logs and images -------------------
    # Defaults of the list when `features.sidecar.*` is empty
    "side_sheets.sidecar.title": "Logs & images",
    "side_sheets.sidecar.name_logs": "Logs",
    "side_sheets.sidecar.name_images": "Images",
    "side_sheets.sidecar.name_identifier": "Identifier",
    # Sender of the entries in the notice window when `features.notices.sender` is empty
    "feedback.sender": "Scan computer",
    "side_sheets.inventory.hint": (
        "> [!note] Set by the script: the number of files per folder, series as a number. Only "
        "the top two folder levels are shown; deeper folders are counted there. All single "
        "documents with keywords are in the [[_Document_Index]]."
    ),
    "side_sheets.inventory.total": "Total: {files} individually · {series}",
    "side_sheets.inventory.subfolders": "(incl. subfolders)",
    "side_sheets.file": "{count} file",
    "side_sheets.files": "{count} files",
    "side_sheets.series": "{count} series with {files}",
    "side_sheets.series_list": "{count} series with {files}",
    "side_sheets.not_readable": "### Not readable ({count})",
    "side_sheets.not_readable.error": "could not be read",
    "side_sheets.not_readable.timeout": "took too long twice",
    "side_sheets.not_readable.crashed": "made reading crash twice",
    "side_sheets.new_save": (
        "Please open it by hand at your workstation and save it again; then it will be read again."
    ),
    "side_sheets.edit.not_possible": "Not possible:",
    "side_sheets.edit.papers": (
        "incorporating papers from {papers_from:%Y-%m-%d} failed twice on {at:%Y-%m-%d}"
    ),
    "side_sheets.edit.dossier": "preparing the dossier failed twice on {at:%Y-%m-%d}",
    "side_sheets.edit.timeout": "the AI took too long.",
    "side_sheets.edit.error": "the AI session stopped with an error.",
    "side_sheets.edit.crashed": "the AI session crashed.",
    "side_sheets.errors.one": (
        "Not evaluated: 1 document or note. The evaluation of this case failed twice "
        "({at:%Y-%m-%d}, {reason}) and is therefore paused. Keywords and facts from "
        "this document or note are missing. Please request a new deep scan once. If this "
        "line comes back afterwards, please inform the administrator."
    ),
    "side_sheets.errors.many": (
        "Not evaluated: {count} documents or notes. The evaluation of this case failed twice "
        "({at:%Y-%m-%d}, {reason}) and is therefore paused. Keywords and facts from "
        "these documents or notes are missing. Please request a new deep scan once. If this "
        "line comes back afterwards, please inform the administrator."
    ),
    "side_sheets.sidecar.hint": (
        "> [!note] Created automatically during ingest — **do not edit by hand** (overwritten on "
        "every run). A pure list of which files exist, no content."
    ),
    "side_sheets.sidecar.state": "As of: {time}",
    "side_sheets.sidecar.empty": "No {logs} or {images} left in the case.",
    "side_sheets.sidecar.date": "(date {date})",
    "side_sheets.sidecar.without": "(without {name})",
    # --- Document index of the dossier `_Document_Index.md` -----------------------------------
    "document_index.title": "Document index — {title}",
    "document_index.hint": (
        "> [!note] Created automatically during ingest — **do not edit by hand** (overwritten on "
        "every run). Per line: name — type · date · phase · keywords."
    ),
    "document_index.state": "As of: {time}",
    "document_index.figure.files": "Files: {count}",
    "document_index.figure.series_list": "Series: {count}",
    "document_index.figure.with": "with keywords: {count}",
    "document_index.figure.ai_without": "no keywords from the AI: {count}",
    "document_index.figure.open": "keywords still open: {count}",
    "document_index.figure.without_facts": (
        "no facts from the AI (such as type, date, parties, amounts): {count}"
    ),
    "document_index.figure.without_text": "without text: {count}",
    "document_index.stem_folder": "(root folder)",
    "document_index.without_text": "without text",
    "document_index.without_keywords": "no keywords",
    "document_index.group": "{count} files without text (.{extension}): {names}",
    "document_index.group_more": "{names} and others",
    "document_index.series": "Series: {pattern}",
    "document_index.file": "{count} file",
    "document_index.files": "{count} files",
    # --- AI: page `_Parties.md` ------------------------------------------------------------
    "parties.title": "Parties — {case}",
    "parties.contradictions": "Contradictions",
    "parties.without_role": "Without role",
    # --- AI: calibration (output on the scan computer) ----------------------------------------
    "calibration.without_manifest": (
        "There is no manifest for this case — ingest it first. The AI was not asked."
    ),
    "calibration.trigger": "Calibration on case {case}",
    "calibration.unknown_list": "unknown list",
    "calibration.none_term_list": "no term list that the calibration adds to",
    "calibration.unreadable": "line not readable",
    "calibration.other_form": "line not in the required form; add it by hand if needed",
    "calibration.several_terms": "several terms in one line (comma or semicolon)",
    "calibration.empty": "empty",
    "calibration.too_short": "too short (under {minimum} characters)",
    "calibration.duplicate": "already in the list",
    # --- Nightly reconcile: sentence per check and extras of the hits -------------------------
    "reconcile.sentence.folder_without_dossier": (
        "There is no dossier for the folder {folder} — search will not find this case."
    ),
    "reconcile.sentence.two_dossiers": (
        "There are two dossiers for the folder {folder} ({dossiers}) — notes may be in the wrong "
        "one, the overview shows only one."
    ),
    "reconcile.sentence.dossier_without_folder": (
        "The dossier {dossier} no longer has a folder on the server — it shows the last "
        "ingested state."
    ),
    "reconcile.sentence.remark_trotz_folder": (
        "The dossier {dossier} is marked as excluded, but the folder is there and not blocked — "
        "its content is missing from the memory."
    ),
    "reconcile.sentence.deviates": (
        "The dossier {dossier} names a different number or folder than the one on the "
        "server — a search for the right number may miss it."
    ),
    "reconcile.sentence.locked_with_content": (
        "Content from the blocked folder {folder} is in the memory and can be searched."
    ),
    "reconcile.sentence.without_number": (
        "The folder {folder} does not match the name rule — it is not ingested."
    ),
    "reconcile.sentence.number_multiple": (
        "There are {count} folders for the number {num} — a request for this number is ambiguous."
    ),
    "reconcile.sentence.key_unreadable": (
        "The dossier {dossier} has no readable key — it cannot be matched to a folder, a second "
        "dossier may be created."
    ),
    "reconcile.sentence.error_notice_without_folder": (
        "The error notice for {folder} is still there, but the folder is gone — it can be removed."
    ),
    "reconcile.sentence.folder_time_impossible": (
        "The folder {folder} has an impossible date — ingest may fail on it completely."
    ),
    "reconcile.sentence.row_without_text": (
        "In the dossier {dossier} the document series {row} is only counted, not read — "
        "intended for plans and images, for letters their text is missing from search."
    ),
    "reconcile.sentence.two_bereiche": (
        "The folder {folder} exists in two areas ({types}) — it is read needlessly in every round."
    ),
    "reconcile.sentence.archive_duplicate": (
        "In the dossier {dossier} a document from {archive} may show the text of another one."
    ),
    "reconcile.sentence.archive_unreadable": (
        "The content of {archive} is missing from the dossier {dossier} — the archive was not "
        "readable during ingest."
    ),
    "reconcile.sentence.free_folder_without_folder": (
        "For the content of {dossier} in the memory there is no released folder on the server "
        "any more — it can still be searched."
    ),
    "reconcile.extra.rename_from": "probably renamed from {dossier}",
    "reconcile.extra.renamed_to": "probably renamed to {folder}",
    "reconcile.extra.large_small": "same except for upper/lower case: {folder}",
    "reconcile.extra.number": "number of the dossier {dossier}, per folder {folder}",
    "reconcile.extra.folder": "folder of the dossier {dossier}, per server {folder}",
    "reconcile.extra.name": "name of the dossier {dossier}, per folder {folder}",
    "reconcile.extra.excluded": "excluded on {date}",
    "reconcile.extra.folder_delete": "folder deleted on {date}",
    "reconcile.extra.key_missing": "key missing",
    "reconcile.extra.key_unreadable": "unreadable ({reason})",
    "reconcile.extra.row": "{folder} › {pattern}",
    # --- Nightly reconcile: "Fix" per check ---------------------------------------------------
    "reconcile.fix.folder_without_dossier": (
        "Usually the folder is new or was renamed. The AI on the scan computer checks on site "
        "whether an old dossier belongs to it and, after asking, has the folder ingested again."
    ),
    "reconcile.fix.two_dossiers": (
        "After asking, the AI on the scan computer merges the two dossiers into one on site; "
        "the notes of both dossiers are kept."
    ),
    "reconcile.fix.dossier_without_folder": (
        "A staff member says whether the folder was deleted or moved. The AI on the scan "
        "computer then links the dossier to the new folder on site or, after asking, retires it."
    ),
    "reconcile.fix.remark_trotz_folder": (
        "After asking, the AI on the scan computer lifts the remark on site; on the next "
        "ingest the content of the folder goes into the dossier."
    ),
    "reconcile.fix.deviates": (
        "After asking, the AI on the scan computer aligns the number and folder of the dossier "
        "with the folder on the on-site server."
    ),
    "reconcile.fix.locked_with_content": (
        "After asking, the AI on the scan computer removes the content of the blocked folder "
        "from the memory on site. If the folder was blocked by mistake, the block is lifted "
        "instead."
    ),
    "reconcile.fix.without_number": (
        "A staff member renames the folder on the server so that it starts with the case "
        "number; it is then picked up on the next ingest. On request the AI names the right "
        "spelling."
    ),
    "reconcile.fix.number_multiple": (
        "A staff member checks whether the folders really belong to the same case and merges "
        "them or gives one the right number. On request the AI shows what is in the folders."
    ),
    "reconcile.fix.key_unreadable": (
        "This goes to the administrator: the key of the dossier must be restored by hand "
        "before a second dossier is created during ingest."
    ),
    "reconcile.fix.error_notice_without_folder": (
        "After asking, the AI on the scan computer removes the old error notice on site."
    ),
    "reconcile.fix.folder_time_impossible": (
        "A staff member puts a file into the folder on the server and deletes it again; the "
        "folder then has today's date. If that does not help, it goes to the administrator."
    ),
    "reconcile.fix.row_without_text": (
        "For plans and images there is nothing to do. If letters are missing from search, a "
        "staff member tells the AI; after asking, the AI has the series read in full."
    ),
    "reconcile.fix.two_bereiche": (
        "A staff member checks which area the folder belongs to and renames or clears away "
        "the other one."
    ),
    "reconcile.fix.archive_duplicate": (
        "This goes to the administrator: the archive must be ingested again. Until then, open "
        "the original before quoting from this archive."
    ),
    "reconcile.fix.archive_unreadable": (
        "A staff member checks whether the archive on the server is damaged or protected by a "
        "password and stores a readable version; on the next ingest its content goes into the "
        "dossier."
    ),
    "reconcile.fix.free_folder_without_folder": (
        "The AI on the scan computer checks on site whether the folder is blocked or removed "
        "and, after asking, takes the content out of the memory. If the folder was blocked by "
        "mistake, the block is lifted instead."
    ),
    # --- Nightly reconcile: report ------------------------------------------------------------
    "reconcile.report.title": "Reconcile {date}",
    "reconcile.report.begin": "Start: {time}",
    "reconcile.report.end": "End: {time}",
    "reconcile.report.duration_server": "Duration server folders: {seconds} s",
    "reconcile.report.duration_dossiers": "Duration dossiers: {seconds} s",
    "reconcile.report.folder": "Folders: {count}",
    "reconcile.report.dossiers": "Dossiers: {count}",
    "reconcile.report.dossier_selection": "Dossiers: {count} of {all} (selection)",
    "reconcile.report.not_check": "not checked: {what}",
    "reconcile.report.not_check_type": "{type} ({reason})",
    "reconcile.report.nothing": "—",
    "reconcile.report.ledger": "List of failed cases",
    "reconcile.report.unreadable": "Collection folder unreadable: {type} {rel_path}",
    "reconcile.report.check": "{text} (vbkb check)",
    "reconcile.report.failed": "Check {identifiers} on {type} {name} failed ({reason})",
    "reconcile.report.dossier_folder": "Dossier folder not readable: {folder} ({reason})",
    "reconcile.report.manifests": "Manifests of the free folders not readable ({reason})",
    "reconcile.report.overall_check": "Check not possible ({reason})",
    "reconcile.report.important": "Important",
    "reconcile.report.hints": "Hints",
    "reconcile.report.fix": "Fix: {text}",
    "reconcile.report.since": "since {date}",
    "reconcile.report.summary": "Summary",
    "reconcile.report.count": "{identifier}: {count} (new {new})",
    "reconcile.report.none_findings": "no findings",
    # --- Start page: part "Night run" ---------------------------------------------------------
    "web.night_run.all": "All",
    "web.night_run.title": "Night run",
    "web.night_run.none_report": "Night run: no report yet",
    "web.night_run.none_findings": "Night run: no findings",
    "web.night_run.outage": "Night run has not run since {date} — the findings are from that day",
    "web.night_run.report_date": "Report of {time}",
    "web.night_run.folder": "Folders: {count}",
    "web.night_run.dossiers": "Dossiers: {count}",
    "web.night_run.dossier_selection": "Dossiers: {count} of {all} (selection)",
    "web.night_run.not_check": "not checked: {what} ({reason})",
    "web.night_run.effect": "Effect",
    "web.night_run.only_important": "important",
    "web.night_run.only_hint": "hint",
    "web.night_run.all_findings": "all",
    "web.night_run.new_since": "new since",
    "web.night_run.back_set": "Reset",
    "web.night_run.none_selection": "No findings for this selection",
    "web.night_run.important": "Important",
    "web.night_run.hints": "Hints",
    "web.night_run.group": "{identifier} · {count}",
    "web.night_run.group_new": "{identifier} · {count} · {new} new",
    "web.night_run.new": "new",
    "web.night_run.date": "{y}-{m}-{d}",
    "web.night_run.since": "since {date} ({duration})",
    "web.night_run.since_today": "since today",
    "web.night_run.since_a_day": "for 1 day",
    "web.night_run.since_days": "for {count} days",
    "web.night_run.older_a": "1 older finding (more than {days} days old)",
    "web.night_run.older_more": "{count} older findings (more than {days} days old)",
    # --- Docs in the memory -----------------------------------------------------------------
    "docs.missing": (
        "The docs are missing from the program: {source} — the package is incomplete, please "
        "redeliver it."
    ),
    "docs.memory_missing": "The memory is not reachable: {memory} — docs not stored.",
    # --- Commands: command list (`vbkb`, `vbkb --help`) ------------------------------------------
    "cli.list.header": "Usage: vbkb <command> [arguments]\n\nCommands:",
    "cli.list.addons": "Add-on commands:",
    "cli.run.help": (
        "Ingest by hand: --case <no> exactly this case, --sweep all, --poll the new, changed and "
        "active ones."
    ),
    "cli.service.help": "Service: ingest round after round until the process ends.",
    "cli.ai_run.help": (
        "AI process: prepare the dossiers round after round; --once one round, --quota-report "
        "the status, --ai-reenable switch the AI back on."
    ),
    "cli.reconcile.help": (
        "Nightly reconcile: server folders against dossiers and `vbkb check`, write the report."
    ),
    "cli.check.help": (
        "Check config, add-ons, AI connector, programs and places; changes nothing."
    ),
    "cli.set.help": 'Set a value of the config: <key> <value> --reason "…"; then check.',
    "cli.value.help": "Show a value of the config, exactly one line.",
    "cli.wake_times.help": (
        "Show the wake times of the energy saving mode per weekday (for the setup)."
    ),
    "cli.config_reference.help": (
        "Create the config reference again (after a change to the program)."
    ),
    "cli.test_mail.help": "Send the test mail of the alert to all recipients, even if it is off.",
    "cli.calibration.help": (
        "Let the AI suggest terms for the term lists: --case <no>, --dry only show them."
    ),
    "cli.docs.help": "Put the docs of the program into the memory (setup and add-on update).",
    "cli.unknown_command": "Unknown command: {name}",
    "cli.addon_commands_unknown": "Add-on commands not known: {reason}",
    # --- Commands: output -----------------------------------------------------------------------
    "cli.severity.hint": "Hint",
    "cli.severity.warning": "Warning",
    "cli.severity.fault": "Fault",
    "cli.check.ok": "OK — {config}",
    "cli.check.count": "{count} finding(s) — {config}",
    "cli.set.nothing_written": "nothing written: {reason}",
    "cli.set.value_file_unreadable": "value file not readable: {file} ({error})",
    "cli.set.done": "set: {setting} = {value}",
    "cli.set.setup_again": ("Now run the setup again, otherwise the old plan wakes the computer."),
    "cli.set.unchanged": "unchanged: {setting} is already {value}",
    "cli.value.not_in_registry": "vbkb value: not in the registry of the config: {setting}",
    "cli.wake_times.continuous": (
        "No waking: continuous operation (times.rest_days does not hold all seven weekdays)."
    ),
    "cli.wake_times.never": (
        "No waking: times.wake_every_h, times.wake_free_day_every_h and "
        "times.wake_night_every_h give no wake time (0 = never wake)."
    ),
    "cli.config_reference.written": "Config reference written: {location}",
    "cli.config_reference.not_written": "Config reference not written: {folder} ({reason})",
    "cli.config_reference.not_loaded": "Config reference of an add-on not written: {reason}",
    "cli.test_mail.sent": "Test mail sent to {recipient}",
    "cli.test_mail.not_sent": "Test mail not sent: {reason}",
    "cli.docs.stored": "Docs stored: {target}",
    # --- Commands: `vbkb ai-agent` ---
    "cli.ai_agent.help": (
        "Choose the AI agent that fills the dossiers, then answer its own setup questions."
    ),
    "cli.ai_agent.list": "AI agents:",
    "cli.ai_agent.entry": "  {number}. {name} — {label}",
    "cli.ai_agent.unavailable": "  {number}. {name}: not available ({reason})",
    "cli.ai_agent.current": "AI agent set: {name}",
    "cli.ai_agent.ask": "Which AI agent fills the dossiers?",
    "cli.ai_agent.invalid": "Please enter one of these: {names}.",
    "cli.ai_agent.written": "Saved: {values}",
    "cli.ai_agent.unchanged": "AI agent unchanged.",
    "cli.ai_agent.nothing_written": "Nothing written: {reason}",
    "cli.calibration.ai_off": (
        "AI switched off (ai.connector empty or cannot be loaded) — no calibration."
    ),
    "cli.calibration.failed": "Calibration failed: {error}",
    "cli.calibration.valid": "valid: {items}: {term}",
    "cli.calibration.reject": "rejected: {items}: {term} — {reason}",
    "cli.calibration.dry": "dry run: nothing added",
    "cli.calibration.added": "added: {count} term(s) under {place}",
    "cli.calibration.several_folders": (
        "There are several folders for {search}: {names} — please be more specific."
    ),
    # --- Commands: way back when the config is missing at the usual place --------------------
    "cli.config_missing.call": (
        "the reset of the setup path (switch -Reset Config, configuration folder {configuration})"
    ),
    "cli.config_missing.folder_there": (
        "The config is missing: {config}. The configuration folder {configuration} is there, "
        "only {inside} is missing in it (deleted or moved?). If it is still somewhere else, put "
        "it back after asking the administrator. Otherwise, with the administrator's yes, bring "
        "back the shipped state: {call} — if the setup is missing there too, add -MachineType "
        "scan. The existing folder is renamed, not deleted. Then run the setup "
        "again."
    ),
    "cli.config_missing.folder_missing": (
        "The config is missing: {config}, the configuration folder {configuration} is missing "
        "completely. Usually it was only renamed or moved: look in the work folder {work_dir} "
        "for {name}*. A folder with a foreign suffix (such as -weg, -alt) is usually the lost "
        "one: rename it back to {name} — nothing more is needed, do not reset afterwards. A "
        "folder {name}.<date> is the backup of an earlier reset: tell the administrator the "
        "date, do not rename it back yourself. Only if there is no usable folder, bring back the "
        "shipped state with the administrator's yes: {call} with -MachineType scan. "
        "Then run the setup again."
    ),
    # --- Times --------------------------------------------------------------------------------
    "weekday.0": "Monday",
    "weekday.1": "Tuesday",
    "weekday.2": "Wednesday",
    "weekday.3": "Thursday",
    "weekday.4": "Friday",
    "weekday.5": "Saturday",
    "weekday.6": "Sunday",
    "weekday_short.0": "Mon",
    "weekday_short.1": "Tue",
    "weekday_short.2": "Wed",
    "weekday_short.3": "Thu",
    "weekday_short.4": "Fri",
    "weekday_short.5": "Sat",
    "weekday_short.6": "Sun",
    "time.day": "{weekday}, {time:%Y-%m-%d, %H:%M}",
    "time.clock": "{day}",
    "time.period_same_day": "{begin} – {end:%H:%M}",
    "time.period": "{begin} – {end}",
    "time.date_time": "{time:%Y-%m-%d %H:%M}",
    "time.date": "{time:%Y-%m-%d}",
    "time.month": "{time:%Y-%m}",
    # --- Numbers ---------------------------------------------------------------------------------
    "number.decimal_mark": ".",
    # --- Config reference: header, types and limits -------------------------------------------
    "config_reference.header_core": (
        "All settings of the config with default and explanation, generated from the registry; "
        "do not edit by hand. Put into the config only what differs from the default. `base` "
        "names the file with the values for the whole company (a name without a path lies next "
        "to the config); learned terms are under `supplement` and are appended to their list."
    ),
    "config_reference.header_addon": (
        "Settings of the addon {name} with default and explanation, generated from its registry; "
        "do not edit by hand. In the config they are in their own section and only take effect "
        "when the addon is switched on."
    ),
    "config_reference.type.text": "Text",
    "config_reference.type.path": "Path (environment variables like %NAME% are resolved)",
    "config_reference.type.figure": "Whole number",
    "config_reference.type.decimal": "Number",
    "config_reference.type.switch": "Switch (true or false)",
    "config_reference.type.list": "List of texts",
    "config_reference.type.pattern": "Regular expression (empty = none)",
    "config_reference.type.selection": "Selection",
    "config_reference.type.object": "List of objects",
    "config_reference.type.figure_list": "List of whole numbers",
    "config_reference.type.data_list": "List of days (YYYY-MM-DD)",
    "config_reference.type.date_patterns": "List of regular expressions for a date",
    "config_reference.allowed": "allowed: {words}",
    "config_reference.fields_under": "fields under {place}",
    "config_reference.from_to": "{smallest:g} to {largest:g}",
    "config_reference.at_least": "at least {smallest:g}",
    "config_reference.at_most": "at most {largest:g}",
    "config_reference.or_also": "{limits} or {values}",
    "config_reference.with_default": "{type}, default {value}",
    "config_reference.overview.title": "Configuration",
    "config_reference.overview.intro": (
        "Every setting with its default and explanation: the core first, then the fields of the "
        "object lists, then every add-on. Generated by `vbkb config-reference` from the program; "
        "do not edit. A company's config holds only what differs from the default. Set a value "
        'with `vbkb set <key> <value> --reason "…"`, show it with `vbkb value <key>`. The same '
        "as JSON: `vbkb/config/config_reference.json` (Linux: `config_reference_linux.json`) and "
        "`config_reference.json` in the folder of each add-on."
    ),
    "config_reference.overview.core": "Core",
    "config_reference.overview.parts": "Fields of the object lists",
    "config_reference.overview.addon": "Add-on `{name}`",
    "config_reference.overview.addon_note": (
        "Its settings are in its own section of the config and take effect only when it is "
        "switched on."
    ),
    "config_reference.overview.key": "Key",
    "config_reference.overview.field": "Field",
    "config_reference.overview.default": "Default",
    "config_reference.overview.explanation": "Explanation",
    "config_reference.overview.per_system": "Windows: {windows}<br>Linux: {linux}",
    "config_reference.customization.title": "Customisation of this installation",
    "config_reference.customization.intro": (
        "How this installation is set. The scan computer rewrites this page in every run as "
        "soon as the customisation changes. It names the add-ons that are switched on and "
        "every setting that differs from its default; all others are at their default (see "
        "Configuration). Some values, for example excluded folders, sender and login details, "
        "are kept only on the scan computer and appear here only as set, without their value."
    ),
    "config_reference.customization.addons": "Add-ons switched on",
    "config_reference.customization.no_addons": "None.",
    "config_reference.customization.settings": "Differing from the default",
    "config_reference.customization.no_settings": "None — every setting is at its default.",
    "config_reference.customization.value": "Value",
    "config_reference.customization.not_shown": "set, value not shown",
    # --- Settings: explanations (config reference) --------------------------------------------
    "config.language": (
        "Language of everything shown (pages, mails, commands); one language per installation."
    ),
    "config.company.name": (
        "Your own company name in pages and AI jobs, so the AI does not mistake your own "
        "letterhead for the client."
    ),
    "config.company.page_title": (
        "Heading of the start page in the web folder. Empty = the text in the configured language."
    ),
    "config.company.tag": (
        "Placed first in the tags of all generated files; also the prefix of the names of the "
        "company skills."
    ),
    "config.machine.memory": "Root of the company memory (dossiers, web pages, inbox); required.",
    "config.machine.volumes": (
        "For each case type the path to its source on this computer; only the type of the folders "
        "without a case may have several."
    ),
    "config.machine.work_dir": (
        "Working data (manifests, texts, locks); local, never in the memory, never next to the "
        "program or the config; required."
    ),
    "config.machine.exchange": "Inbox for requests and heartbeats; empty = in the memory.",
    "config.machine.log_folder": "Local folder for the ledger and the logs of the runs; required.",
    "config.machine.log_max_mb": "At this size a log file is rotated and compressed; 0 = never.",
    "config.machine.log_archive": (
        "Where rotated logs are kept, never deleted; empty = in the log folder."
    ),
    "config.machine.secrets_file": "Location of the file with passwords and keys.",
    "config.machine.tesseract": "Program for text recognition (OCR) of scanned pages.",
    "config.machine.tessdata": "Folder of the OCR language data; empty = the bundled one.",
    "config.machine.pdftotext": "Program that extracts text from PDFs.",
    "config.machine.soffice": "Program for old Word files; empty = these remain a named gap.",
    "config.machine.tar": (
        "Program for opening archives (libarchive: `tar.exe` under Windows, `bsdtar` under Linux)."
    ),
    "config.machine.worker": "Parallel readers when ingesting; 0 = all cores.",
    "config.machine.worker_depth": "Parallel readers in the deep scan; 0 = same as when ingesting.",
    "config.storage.sources": (
        "One source per case type with its naming rule; without a source nothing is captured."
    ),
    "config.storage.blocklist": (
        "Folders that are never ingested; entries are made by a person only."
    ),
    "config.times.quiet_window_start": (
        "Hour (0–23) from which work is done at night. In energy saving mode (all seven days rest "
        "days), without hours of their own for legacy cases these hours also set the night wake "
        "times. Run the setup again after a change, otherwise the old plan wakes the computer."
    ),
    "config.times.quiet_window_end": (
        "Hour (0–23) until which work is done at night; equal to the start = no nightly window, "
        "only rest days and holidays. In energy saving mode (all seven days rest days), without "
        "hours of their own for legacy cases these hours also set the night wake times. Run the "
        "setup again after a change, otherwise the old plan wakes the computer."
    ),
    "config.times.rest_days": (
        "Weekdays that are quiet windows all day (0 = Monday … 6 = Sunday); all seven = energy "
        "saving mode. Run the setup again after a change, otherwise the computer is not woken or "
        "is woken by the old plan."
    ),
    "config.times.holiday": "Days (YYYY-MM-DD) that are quiet windows all day, like rest days.",
    "config.times.legacy_window_start": (
        "Hour (0–23) from which the AI prepares legacy cases; equal to the end = no hours of "
        "their own, the quiet window with its rest days applies. In energy saving mode (all seven "
        "days rest days), hours of their own also set the night wake times. Run the setup again "
        "after a change, otherwise the old plan wakes the computer."
    ),
    "config.times.legacy_window_end": (
        "Hour (0–23) until which the AI prepares legacy cases; equal to the start = no hours of "
        "their own, the quiet window with its rest days applies. In energy saving mode (all seven "
        "days rest days), hours of their own also set the night wake times. Run the setup again "
        "after a change, otherwise the old plan wakes the computer."
    ),
    "config.times.legacy_rest_days": (
        "Free days (0 = Monday … 6 = Sunday). If legacy cases have hours of their own "
        "(`times.legacy_window_start` differs from `times.legacy_window_end`), the AI prepares "
        "them all day on these days and on holidays; all seven = around the clock. In energy "
        "saving mode, even without hours of their own, the computer is woken on these weekdays, "
        "not on holidays, at the interval `times.wake_free_day_every_h`; there, run the setup "
        "again after a change, otherwise the old plan wakes the computer."
    ),
    "config.times.tick_s": (
        "Seconds between two rounds of the service, also in energy saving mode; also the tick of "
        "the heartbeat (valid for 3 ticks, outage alarm after 6 ticks). The addon daemons start "
        "at their own interval `times.daemon_s`."
    ),
    "config.times.daemon_stuck_min": (
        "Minutes an addon daemon may run at a stretch at most; if it holds its lock longer, it is "
        "stuck and the scan computer reports a fault."
    ),
    "config.times.daemon_s": (
        "Seconds between two starts of the addon daemons (such as fetching questions); always "
        "applies, independent of the interval between rounds (`times.tick_s`)."
    ),
    "config.times.wake_every_h": (
        "On working days, wake the computer every this many hours within the wake window; 0 = "
        "never wake then. Working days are all days except the free days "
        "(`times.legacy_rest_days`). Only applies in energy saving mode (all seven days rest "
        "days). Run the setup again after a change, otherwise the old plan wakes the computer."
    ),
    "config.times.wake_free_day_every_h": (
        "On free days (`times.legacy_rest_days`), wake the computer every this many hours within "
        "the wake window; 0 = never wake then. Holidays do not count as free days for waking. Only "
        "applies in energy saving mode (all seven days rest days). Run the setup again after a "
        "change, otherwise the old plan wakes the computer."
    ),
    "config.times.wake_night_every_h": (
        "At night, wake the computer every this many hours, on all days; 0 = never wake at night. "
        "Night means the hours of their own for legacy cases (`times.legacy_window_start` to "
        "`times.legacy_window_end`), without them the quiet window; counted from the start. Only "
        "applies in energy saving mode (all seven days rest days). Run the setup again after a "
        "change, also of these hours, otherwise the old plan wakes the computer."
    ),
    "config.times.wake_window_start": (
        "Hour of the first wake time in the wake window, on working days and free days. Only "
        "applies in energy saving mode (all seven days rest days). Run the setup again after a "
        "change, otherwise the old plan wakes the computer."
    ),
    "config.times.wake_window_end": (
        "Hour before which the last wake in the wake window happens; equal to the start = around "
        "the clock. If the wake window runs past midnight, the hours after it belong to the day "
        "of the start. Only applies in energy saving mode (all seven days rest days). Run the "
        "setup again after a change, otherwise the old plan wakes the computer."
    ),
    "config.times.afterglow_min": (
        "Minutes the computer stays awake after an addon attempt ends, for instance for follow-up "
        "questions. Only applies in energy saving mode (all seven days rest days), under Linux in "
        "continuous operation too."
    ),
    "config.times.active_days": "Cases with a change within this many days count as active.",
    "config.times.overview_days": "Period of the activity log on the start page, in days.",
    "config.times.incident_days": (
        "For this many days, resolved items stay green in the incidents on the start page."
    ),
    "config.reconcile.report_keep": (
        "This many of the newest reconcile reports are kept; older ones are deleted."
    ),
    "config.reconcile.old_starting_at_days": (
        "Reconcile findings that have existed for this many days are shown collapsed on the start "
        "page."
    ),
    "config.suspicion.last": (
        "This many of the latest read attempts are considered, no matter when they were; while "
        "there are fewer, nothing is checked."
    ),
    "config.suspicion.share_percent": (
        "More failed attempts among the latest reads than this share in percent trigger the "
        "warning “Suspected encryption”."
    ),
    "config.ai.connector": "Name of the AI connector among the addons; empty = AI switched off.",
    "config.ai.quota": (
        "Name of the quota calculator among the addons, which decides when the AI may start; "
        "default budget = a dollar limit per day and month."
    ),
    "config.ai.legacy_prepare": "Prepare resting cases that have never been prepared, on its own.",
    "config.ai.deadline_s": "Time limit per AI session in seconds.",
    "config.ai.core_document_max_kb": "Size of the core document excerpts per session in KB.",
    "config.ai.skill_initial_fill": (
        "Skill the AI follows to write a dossier for the first time; `{{tag}}` = company tag. "
        "Default: from the language file."
    ),
    "config.ai.skill_refresh": (
        "Skill the AI follows to update a dossier; `{{tag}}` = company tag. "
        "Default: from the language file."
    ),
    "config.ai.new_check_min": "Minutes after which to ask again when a decline gives no time.",
    "config.ai.calibration.example.always_ingest": (
        "Example words for `read.always_ingest` in the calibration job; empty = the first three."
    ),
    "config.ai.calibration.example.series_folder": (
        "Example words for `read.series_folder` in the calibration job; empty = the first three."
    ),
    "config.ai.calibration.example.never_series_file_word": (
        "Example words for `read.never_series_file_word` in the calibration job; empty = the first "
        "three."
    ),
    "config.ai.calibration.example.series_file_word": (
        "Example words for `read.series_file_word` in the calibration job; empty = the first three."
    ),
    "config.ai.calibration.example.core_documents": (
        "Example words for `read.core_documents` in the calibration job; empty = the first three."
    ),
    "config.ai.calibration.example.protocol_folder": (
        "Example words for `read.protocol_folder` in the calibration job; empty = the first three."
    ),
    "config.ai.calibration.example.image_folder": (
        "Example words for `read.image_folder` in the calibration job; empty = the first three."
    ),
    "config.ai.calibration.example.own_tasks_extensions": (
        "Example words for `read.own_tasks_extensions` in the calibration job; empty = the first "
        "three."
    ),
    "config.ai.calibration.example.mail_extensions": (
        "Example words for `read.mail_extensions` in the calibration job; empty = the first three."
    ),
    "config.ai.calibration.example.ignore_file_names": (
        "Example words for `read.ignore_file_names` in the calibration job; empty = the first "
        "three."
    ),
    "config.read.always_ingest": "Folders whose documents are never grouped into series.",
    "config.read.series_folder": "Word parts of the names of folders with bulk data.",
    "config.read.never_series_file_word": (
        "Words in a file name that never make a file part of a series."
    ),
    "config.read.series_file_word": "Words in a file name that point to a series.",
    "config.read.core_documents": (
        "Terms of the core documents in order of rank; the dossier is built from them."
    ),
    "config.read.protocol_folder": "Word parts of the names of protocol folders (for the sidecar).",
    "config.read.image_folder": "Full names of the image folders (for the sidecar).",
    "config.read.own_tasks_extensions": (
        "Extensions of your own products; these files are not read for the parties."
    ),
    "config.read.mail_extensions": (
        "Extensions of mails: never a series, excerpt with header lines."
    ),
    "config.read.ignore_file_names": "File names that are never captured (case does not matter).",
    "config.read.own_tasks_folder": (
        "Folder name of your own products; nothing there is read for the parties."
    ),
    "config.read.own_tasks_files": (
        "File names of your own products; they are not read for the parties."
    ),
    "config.read.phases": "Abbreviations and word parts that mark a phase in the file inventory.",
    "config.read.threshold_series": (
        "From this many similar files in a folder on, they are a series."
    ),
    "config.read.threshold_series_folder": "In a series folder, a series from this many on.",
    "config.read.series_sample": "Members per sample of a series.",
    "config.read.series_similar": (
        "Minimum similarity of the sample for “same form”; 0 = never reject."
    ),
    "config.read.series_outlier_share": (
        "Above this share of series files, single files in the folder are outliers."
    ),
    "config.read.ocr_language": "Language(s) of the text recognition, such as deu or deu+pol.",
    "config.read.ocr_pages": "This many pages of a scan are recognised.",
    "config.read.ocr_max_edge_inch": "Scans with a longer edge (inches) are drawings, no OCR.",
    "config.read.scan_threshold_char": "Fewer real characters per page means a scan, then OCR.",
    "config.read.text_truncate": "Characters per document when ingesting.",
    "config.read.depth_truncate": "Characters per document in the full text.",
    "config.read.xlsx_max_lines": (
        "Rows with content per workbook; above that only a bulk data note."
    ),
    "config.read.plain_text_max_bytes": "Largest plain text file read, in bytes.",
    "config.read.deadline_text_s": "Time limit per PDF extract or text recognition in seconds.",
    "config.read.deadline_soffice_s": "Time limit per conversion of old Word files in seconds.",
    "config.read.index_group_starting_at": (
        "From this many similar files on, group them in the document index."
    ),
    "config.read.index_group_names": "Name this many files per group in the document index.",
    "config.dossier.page": (
        "Sections of the case page in order; the list replaces the default completely."
        " Default: from the language file."
    ),
    "config.dossier.header_fields": (
        "Fields in the header of every dossier, filled by the AI (text, value, date)."
    ),
    "config.dossier.value_lists": (
        "Named lists of allowed terms for fields of the types value and values."
        " Default: from the language file."
    ),
    "config.dossier.required_facts": "Per case type, terms that must appear in the key facts.",
    "config.dossier.misc": "Name of the field added to every snippet; empty = none.",
    "config.dossier.misc_caption": "Caption of the misc field. Default: from the language file.",
    "config.dossier.tags": "Tags in the header of every dossier, after the company tag.",
    "config.dossier.list_columns": "Extra columns of the web lists, taken from the dossier header.",
    "config.dossier.web_folder": "Folder of the web pages in the memory.",
    "config.dossier.field_type": (
        "Name of the header field holding the case type; the skills depend on it, change only "
        "together."
    ),
    "config.features.archives.enabled": (
        "Look inside ZIP, RAR, 7z and TAR archives and into mail attachments."
    ),
    "config.features.archives.depth": "How deep nested archives are opened.",
    "config.features.archives.deadline_s": "Time limit per archive in seconds.",
    "config.features.sidecar.enabled": (
        "Per case, a list of the protocol and image files in the dossier, without content."
    ),
    "config.features.sidecar.file_name": "File name of the list in the dossier.",
    "config.features.sidecar.title": (
        "Heading of the list. Empty = the text in the configured language."
    ),
    "config.features.sidecar.name_logs": (
        "Heading of the logs. Empty = the text in the configured language."
    ),
    "config.features.sidecar.name_images": (
        "Heading of the images. Empty = the text in the configured language."
    ),
    "config.features.sidecar.group_folder": (
        "Part of the name of a protocol folder whose files are grouped by identifier."
    ),
    "config.features.sidecar.identifier_pattern": (
        "Finds the identifier in the file name (group 1 or the whole match)."
    ),
    "config.features.sidecar.name_identifier": (
        "Word for files without an identifier in a group. Empty = the text in the configured "
        "language."
    ),
    "config.features.deep_scan.enabled": "Full text of a case on request.",
    "config.features.deep_scan.extensions": (
        "File types (extensions; case and dot do not matter) that are read in depth."
    ),
    "config.features.full_text.enabled": (
        "Full text in advance at night: first all cases, resting ones too, then folders without a "
        "case (needs the deep scan; for folders without a case a source with `only_text`)."
    ),
    "config.features.full_text.budget_min": (
        "Minutes per night round for the full text; 0 = only on request."
    ),
    "config.features.full_text.precedence": "Folders without a case that are read first.",
    "config.features.folder_directory.enabled": (
        "Write a directory of all folders at night as a fallback for searching."
    ),
    "config.features.folder_directory.depth": (
        "Depth up to which unrecognised folders are listed in the directory."
    ),
    "config.features.parties.enabled": (
        "Per case, collect the occurrences of possible parties for the dossier."
    ),
    "config.features.parties.context_char": (
        "Characters before and after an occurrence that are taken along."
    ),
    "config.features.parties.postal_code_pattern": (
        "Expression for the postal code as the anchor of an occurrence; empty = mail addresses "
        "only. Default: from the language file."
    ),
    "config.features.parties.template": (
        "Template of the list of parties for the AI: path with `{{tag}}`, relative to the working "
        "folder, above it or in the user profile; empty = none (the parties fail)."
    ),
    "config.features.parties.case_genitive": (
        "Word for the case in the AI job, as it reads after “of the” (default `case`)."
    ),
    "config.features.parties.fields": (
        "Fields per party in the list; the role is the first field of type values."
        " Default: from the language file."
    ),
    "config.features.facts.appointment_types": "Allowed types of appointments; empty = all.",
    "config.features.facts.roles": "Allowed roles; empty = all.",
    "config.features.facts.document_type": "Allowed document types; empty = all.",
    "config.features.facts.amount_type": "Allowed types of amounts; empty = all.",
    "config.features.facts.single_role": "Roles that only one company can have.",
    "config.features.facts.own_roles": (
        "Roles that mean your own company. Default: from the language file."
    ),
    "config.features.facts.legal_forms": (
        "Words that do not count when comparing company names. Default: from the language file."
    ),
    "config.features.facts.similar": (
        "From this value on, two company names count as the same company."
    ),
    "config.features.facts.without_fingerprint": (
        "Types whose facts do not change the fingerprint of the facts list."
        " Default: from the language file."
    ),
    "config.features.facts.case": (
        "Word for the case in the AI job, as it reads after “of the” (default `case of a company`)."
    ),
    "config.features.facts.reference": (
        "What the AI names for each fact in the field `reference`; empty = no reference."
    ),
    "config.features.facts.hints": (
        "Extra hints for the AI when reading the facts and the key facts."
    ),
    "config.features.facts.hint_dossier": "Extra hints for the AI in the dossier job.",
    "config.features.facts.keywords": (
        "Words around which excerpts are taken for the AI. Default: from the language file."
    ),
    "config.features.facts.total_from": (
        "Document types whose total is looked up again when it is missing."
        " Default: from the language file."
    ),
    "config.features.facts.date_patterns": (
        "Date forms in the text besides YYYY-MM-DD, each a regular expression with the groups "
        "`day`, `year` and `month` (number) or `month_name`; `{{month_name}}` stands for the "
        "month names and their abbreviations. Default: from the language file."
    ),
    "config.features.facts.months": (
        "Month names by which dates are recognised in the text. Default: from the language file."
    ),
    "config.features.quote_search.enabled": (
        "For a case of type `to`, find the predecessor of type `from` and link to it."
    ),
    "config.features.quote_search.from": "Case type of the predecessor.",
    "config.features.quote_search.to": "Case type of the successor.",
    "config.features.quote_search.coverage": (
        "Minimum coverage (0–1) of shared files for a predecessor."
    ),
    "config.features.quote_search.min_rarely": "Minimum number of rare shared files.",
    "config.features.quote_search.rarely_limit": (
        "Files in this many cases or more are common files; 0 = all."
    ),
    "config.features.notices.enabled": (
        "Feedback on requests on the notice board of the workstations."
    ),
    "config.features.notices.folder": "Folder of the notice board; empty = in the inbox.",
    "config.features.notices.sender": (
        "Sender name of the entries. Empty = the text in the configured language."
    ),
    "config.features.notices.retain_days": "For this many days results stay on the notice board.",
    "config.features.alert.enabled": "Mail faults of the scan computer to the recipients.",
    "config.features.alert.recipient": "Mail addresses of the recipients.",
    "config.features.alert.logout": "Report “AI logged out” immediately.",
    "config.features.alert.halted_starting_at_h": (
        "Report “AI halted” only once the AI has been idle for this many hours at a stretch; 0 = "
        "never."
    ),
    "config.features.alert.ai_from": (
        "Report “AI switched off” (three failed dossiers in a row) immediately."
    ),
    "config.features.alert.quota": "Report “Quota calculator faulty” immediately.",
    "config.features.alert.precheck_starting_at_min": (
        "Report a failed start check only once it has lasted this many minutes at a stretch (a "
        "restart of the file store stays silent)."
    ),
    "config.features.alert.retry_h": (
        "Reminder every this many hours while the fault lasts; 0 = only once."
    ),
    "config.features.alert.all_clear": "Mail “fixed: …” when a reported fault is over.",
    "config.features.alert.smtp.host": "Mail server for sending; required when on.",
    "config.features.alert.smtp.port": "Port of the mail server.",
    "config.features.alert.smtp.encryption": (
        "Encryption: ssl (encrypted from the start, usually port 465) or starttls (connect first, "
        "then encrypt, usually port 587)."
    ),
    "config.features.alert.smtp.user": (
        "Login name at the mail server; required when on. The password is only in the secrets file "
        "(STOERMELDUNG_SMTP_PASS)."
    ),
    "config.features.alert.smtp.sender": "Sender address of the mails; empty = the login name.",
    "config.features.alert.smtp.deadline_s": "Time limit per sending in seconds.",
    "config.features.addons": "Names of the addons switched on above the core; empty = none.",
    "config.features.addon_paths": (
        "Further absolute folders searched for add-on packages; empty = only the shipped ones."
    ),
    "config.supplement.read.always_ingest": (
        "Added terms, appended to `read.always_ingest` (duplicates count once)."
    ),
    "config.supplement.read.series_folder": (
        "Added terms, appended to `read.series_folder` (duplicates count once)."
    ),
    "config.supplement.read.never_series_file_word": (
        "Added terms, appended to `read.never_series_file_word` (duplicates count once)."
    ),
    "config.supplement.read.series_file_word": (
        "Added terms, appended to `read.series_file_word` (duplicates count once)."
    ),
    "config.supplement.read.core_documents": (
        "Added terms, appended to `read.core_documents` (duplicates count once)."
    ),
    "config.supplement.read.protocol_folder": (
        "Added terms, appended to `read.protocol_folder` (duplicates count once)."
    ),
    "config.supplement.read.image_folder": (
        "Added terms, appended to `read.image_folder` (duplicates count once)."
    ),
    "config.supplement.read.own_tasks_extensions": (
        "Added terms, appended to `read.own_tasks_extensions` (duplicates count once)."
    ),
    "config.supplement.read.mail_extensions": (
        "Added terms, appended to `read.mail_extensions` (duplicates count once)."
    ),
    "config.supplement.read.ignore_file_names": (
        "Added terms, appended to `read.ignore_file_names` (duplicates count once)."
    ),
    "config.part.volume.type": "Case type whose folders are on this volume.",
    "config.part.volume.path": "Root of the volume on this computer.",
    "config.part.volume.name": (
        "Name of a further volume of the folders without a case; required from the second one on, "
        "do not change later."
    ),
    "config.part.source.type": "Name of the case type; appears in dossier, web pages and AI jobs.",
    "config.part.source.dossier_folder": (
        "Folder of the dossiers of this type in the memory; empty = name of the type."
    ),
    "config.part.source.page": (
        "Web page with the list of the cases; empty = from the dossier folder."
    ),
    "config.part.source.icon": "Icon of the tile on the start page; empty = folder icon.",
    "config.part.source.number_pattern": (
        "Finds the case number (group `number`) and the name at the start of the folder name."
    ),
    "config.part.source.name_underscores": "Read underscores in the name as spaces.",
    "config.part.source.key_prefix": (
        "Prefix before the number if two types can have the same numbers; do not change later."
    ),
    "config.part.source.order": "Rank when listing and when assigning without a type.",
    "config.part.source.without_number": (
        "Folders without a number: omit (only the reconcile reports them), as_case (case with the "
        "whole name) or general (to the folders without a case)."
    ),
    "config.part.source.only_text": (
        "Every first-level folder is a unit without a dossier, captured as text only; at most one "
        "such source."
    ),
    "config.part.source.exclude": (
        "Folders that are never read: paths from the root, `*` for exactly one folder name, `**` "
        "for any number of levels (`**/Personal`: every folder named Personal, however deep)."
    ),
    "config.part.source.collection_folder": (
        "Rules for folders whose subfolders are the cases (such as yearly archives)."
    ),
    "config.part.collection_folder.pattern": (
        "Name pattern of the collection folder; group `year` for `starting_at_year`."
    ),
    "config.part.collection_folder.depth": (
        "The cases lie this many levels below the collection folder."
    ),
    "config.part.collection_folder.only_known": (
        "On its own, read only cases already known (cut-off date against legacy cases)."
    ),
    "config.part.collection_folder.starting_at_year": (
        "Do not read older collection folders on their own; 0 = all years."
    ),
    "config.part.lock.type": "Case type of the volume on which the locked folder lies.",
    "config.part.lock.rel_path": "Path of the locked folder from the root of the volume.",
    "config.part.lock.identifier": (
        "Folder identifier of the file system; then the lock stays even after renaming."
    ),
    "config.part.phase.abbreviation": "Abbreviation of the phase in the file inventory.",
    "config.part.phase.words": "Word parts in the path that mark this phase.",
    "config.part.section.title": "Heading of the section on the case page.",
    "config.part.section.source": "Origin: ai, facts, script or fixed.",
    "config.part.section.snippet": (
        "Snippets for ai and facts, one file of the parts per snippet. A new snippet is "
        "refilled in finished dossiers."
    ),
    "config.part.section.script": "Program block for script: inventory, further or edit.",
    "config.part.section.text": "Fixed text for source fixed.",
    "config.part.section.links": "The links of the dossier go below this section (exactly one).",
    "config.part.snippet.part": (
        "File name of the snippet without extension; letters, digits, _ and -."
    ),
    "config.part.snippet.instruction": (
        "One or two sentences to the AI on what belongs in this snippet."
    ),
    "config.part.snippet.update": "Rewrite on updates; off = only at the initial fill.",
    "config.part.snippet.fields": (
        "Fields of the snippet. Put a new detail for finished dossiers into a new snippet: "
        "only a missing snippet is refilled."
    ),
    "config.part.field.name": "Name of the field.",
    "config.part.field.type": "text, texts, date, period, value, values, case or entries.",
    "config.part.field.value_list": "Name of the value list for the types value and values.",
    "config.part.field.instruction": "Instruction to the AI for this field.",
    "config.part.field.caption": "Heading of the field on the page; empty = none.",
    "config.part.field.header": "The field also appears in the header of the dossier.",
    "config.part.field.subfields": "Fields per entry for the type entries.",
    "config.part.value_list.name": "Name of the value list that fields refer to.",
    "config.part.value_list.values": "Allowed terms; any other makes the AI session fail.",
    "config.part.required_facts.type": "Case type for which these facts are required.",
    "config.part.required_facts.facts": "Terms that must appear in the key facts.",
    "config.part.list_column.field": "Header field of the dossier that the column shows.",
    "config.part.list_column.title": "Heading of the column in the web list.",
    "config.part.list_column.filter": "Column with a checkbox filter; at most one.",
}
