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
    # of March 2026", "10 Mar 2026"; "March 3, 2026", "March 15-17, 2026" (its end);
    # British "03/03/2026" (day first).
    "features.facts.date_patterns": [
        r"(?<![\d.])(?P<day>\d{1,2})(?:st|nd|rd|th)?(?:\s+day\s+of)?\s+"
        r"(?P<month_name>{month_name})\b\.?,?\s+(?P<year>\d{4})(?!\d)",
        r"(?<![\w.])(?P<month_name>{month_name})\b\.?\s+"
        r"(?:\d{1,2}(?:st|nd|rd|th)?\s*[\-–—]\s*)?"
        r"(?P<day>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<year>\d{4})(?!\d)",
        r"(?<![\d/])(?P<day>\d{1,2})/(?P<month>\d{1,2})/(?P<year>\d{4})(?![\d/])",
    ],
    # Between the start and the end of a period without a year at its start; dashes always count.
    "features.facts.range_words": ["to", "until", "through"],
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
    "structure.office_words": [
        "template",
        "templates",
        "office",
        "staff",
        "admin",
        "archive",
        "misc",
        "holiday",
        "holidays",
        "test",
    ],
    "structure.template_words": ["template"],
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
        "logged in again, no case pages and no keywords are created; ingest keeps running. The "
        "administrator can log it in again on the scan computer."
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
        "dossiers by itself; staff requests and ingest keep running. Please have someone look at "
        "the scan computer."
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
    "start_check.volume_without_folders": "contains no subfolders",
    "start_check.ledger_unreadable": "ledger not readable",
    # --- Overall check (`vbkb check`): missing secret, foreign check failed ---------------------
    "secret.missing": (
        "Secret {name} is missing ({for_what}) — set it in the administration with “Set”, or add "
        "the line `{name}=…` to the file {file}."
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
    "check.volume_in_memory": (
        "Data source {type} ({path}) lies inside the memory ({memory}) or is the same folder — the "
        "memory reads itself in that way. Use separate folders; the memory may lie inside the data "
        "source, but not the other way round."
    ),
    "check.volume_in_volume": (
        "Data source {inner} ({inner_path}) lies inside data source {outer} ({outer_path}) — "
        "the files in it may be read twice. Enter the folder under “Excluded folders” of {outer}."
    ),
    "check.volume_same_name": (
        "The volumes {first} and {second} are both called “{name}” — folders with the same name or "
        "loose files of the second one may be missing from search. Give the second one, {second}, "
        "a name of its own."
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
    "reader.ocr_pages_cut": (
        "Only the first {limit} of {count} scanned pages read (setting “Pages per scan”)"
    ),
    "reader.pages_late": (
        "Pages not read because time ran out: {pages} (setting “Time limit per scanned page”)"
    ),
    "reader.pages_failed": "Pages not read because of errors: {pages}",
    "reader.scanned_pages_failed": "Scanned pages could not be read (possibly affected: {pages})",
    "reader.attachment_without_name": "Attachment",
    "series.remark.without_text": "sample without text",
    "series.remark.partial": "sample only partly has text",
    "series.remark.outlier": "single file next to a series",
    "quote_search.ref": "derived from {predecessor} — notes there",
    "quote_search.hint": "per quote search, from one of: {entries}",
    "quote_search.back_ref": "commissioned as {successor}",
    # --- Notice board: requested reading ------------------------------------------------------
    "deep_scan.title_requested": "Case {number}: reading requested · waiting",
    "deep_scan.title_running": "Case {number} is being read · since {time}",
    "deep_scan.title_finished": "Case {number} has been read",
    "deep_scan.title_not_possible": "Case {number}: reading not possible",
    "deep_scan.text_requested": "The scan computer will ingest everything in the next few minutes.",
    "deep_scan.text_running": "This takes a few minutes.",
    "deep_scan.finished_count": "{count} documents ingested.",
    # --- Full-text sheet (analysis in the dossier) --------------------------------------------
    "deep_scan.title": "Document – {name} ({dossier})",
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
    "deep_scan.page_late": "Time ran out (setting “Time limit per scanned page”).",
    "deep_scan.once_more_hint": "Tell your AI “try again for project {number}”.",
    # --- Archives: warnings in the table of contents ------------------------------------------
    "archives.encrypted": "{count} file(s) encrypted, not read",
    "archives.links": "{count} link(s) in the packed file, not read",
    "archives.not_readable": "Packed file not readable ({reason})",
    # --- Notice board: shared by reading and dossier ------------------------------------------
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
    # --- Free folder made of the files directly in a volume -----------------------------------
    "free_folder.loose_files": "{volume} (loose files)",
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
    "web.activity.figure_new": "new cases",
    "web.activity.figure_supplement": "updated cases",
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
    "web.start_page.folders": "{count} folders",
    "web.start_page.a_folder": "1 folder",
    "web.start_page.locked_a": "1 locked folder",
    "web.start_page.locked_more": "{count} locked folders",
    "web.list.num": "No.",
    "web.list.name": "Name",
    "web.list.filed_under": "Filed under",
    "web.list.documents": "#Docs",
    "web.list.incorporated": "Incorporated up to",
    "web.list.search": "Search {fields} …",
    "web.list.search_and": " or ",
    "web.activity.nothing": "There was no work in this period.",
    "web.general.title": "General",
    "web.general.name": "Name",
    "web.general.documents": "Documents",
    "web.general.state": "As of",
    "web.general.not_readable": "Not readable ({count})",
    "web.general.once_more": "Tell your AI “try again for project {name}”",
    "web.dossier.reiter_parties": "Parties",
    "web.dossier.incorporated_until": "incorporated up to {date}",
    "web.dossier.still_not": "Papers from {date} not yet incorporated",
    "web.dossier.without_keywords": "no keywords yet",
    "web.dossier.none_directory": (
        "There is no keyword index for this case. Its full text can be searched all the same."
    ),
    "web.dossier.nachzuegler_a": (
        "1 document is not in the keyword index. Its full text can be searched all the same."
    ),
    "web.dossier.nachzuegler_more": (
        "{count} documents are not in the keyword index. Their full text can be searched all "
        "the same."
    ),
    "web.index_ref": "[[INDEX|Project overview (INDEX)]]",
    # --- Project page `_Project.md`: status, placeholders, boxes ------------------------------
    "case_page.status": "Status",
    "case_page.filed_under": "Filed under",
    "case_page.skeleton": "Not prepared yet — the AI has not filled this dossier.",
    "case_page.still_not_captured": "not captured yet",
    "case_page.excluded": "Case excluded ({date})",
    "case_page.excluded_text": (
        "The folder is no longer read. This page, the parts and the notes are kept."
    ),
    "case_page.box.findings": "Open contradictions ({count})",
    "case_page.box.findings_see_also": "see also {document}",
    "case_page.box.findings_further_one": (
        "1 more finding is on record. Your AI shows it on request."
    ),
    "case_page.box.findings_further_more": (
        "{count} more findings are on record. Your AI shows them on request."
    ),
    "case_page.box.missing": "Missing",
    "case_page.box.missing_entry": "missing: {entry}",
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
    "run.interrupted": (
        "{what} ended early: {was_read} read, {failed} failed, {overlooked} skipped. "
        "The next round continues at once, the rest stays due."
    ),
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
    "heartbeat.findings": "Findings from the workstations",
    "heartbeat.folder_directory": "Folder directory",
    # --- Reconcile: end (output on the scan computer) -----------------------------------------
    "reconcile.notice.failed": "Reconcile failed: {reason}",
    "reconcile.notice.finished": "Reconcile done: {hits} hits, {new} of them new — {location}",
    # --- Permissions check (output on the scan computer) --------------------------------------
    "permissions.notice.off": (
        "The regular permissions check is switched off; by hand it always runs."
    ),
    "permissions.notice.not_due": (
        "Permissions check not due yet: the newest report is from {last}; interval in days: {days}."
    ),
    "permissions.notice.config": (
        "Permissions check not possible, nothing was checked. The config {config} cannot be used:"
        " {reason}"
    ),
    "permissions.notice.config_by_interval": (
        "Permissions check not possible: the config {config} cannot be used. By hand, `vbkb"
        " permissions` names the reason."
    ),
    "permissions.notice.failed_by_interval": (
        "Permissions check stopped by an error. By hand, `vbkb permissions` names the reason."
    ),
    "permissions.notice.volume_out_of_reach": (
        "Permissions check ended without a report: one of the volumes entered is not reachable or"
        " is empty. By hand, `vbkb permissions` names it."
    ),
    "permissions.notice.memory_out_of_reach": (
        "Permissions check ended without a report: a memory does not exist or is not reachable. By"
        " hand, `vbkb permissions` names it."
    ),
    "permissions.notice.no_log_folder": (
        "No report stored: the log folder {folder} does not exist or is not reachable."
    ),
    "permissions.notice.log_folder_in_memory": (
        "No report stored: the log folder {folder} lies in a memory or is read into one. Others"
        " could read the report there."
    ),
    "permissions.notice.report_written": "Full report: {file}",
    "permissions.notice.report_not_written": "The full report was not written: {place} ({reason})",
    "permissions.report.violations": "Violations: {count}.",
    "permissions.report.changes": "Places where the permissions change: {count}.",
    "permissions.report.not_checkable": "Not checkable: {count}.",
    "permissions.report.place_unknown": (
        "Whether the log folder {folder} is read into a memory could not be determined. If so,"
        " others could read this report there."
    ),
    "permissions.report.area": "{config} (memory: {memory})",
    "permissions.report.one_folder": "{name}: in 1 folder",
    "permissions.report.folders": "{name}: in {count} folders",
    "permissions.report.several": "{count} folders",
    "permissions.report.timing": (
        "Time for {path}: {folders} folders in {seconds} s, {each} ms per folder."
    ),
    "permissions.report.ways_out": (
        "Ways to deal with subfolders that fewer people may open: exclude the folder from reading"
        " in; take the read permission there from the scan user; share the memory only with those"
        " who may open everything that is read in; move the content to a main folder of its own"
        " with an area of its own. The program does not turn locked folders within a shared volume"
        " into an area."
    ),
    "permissions.report.changes_heading": "The permissions change here",
    "permissions.report.changes_hint": (
        "Decide whether these folders belong in a memory, and run the check again once the memory"
        " has been created."
    ),
    "permissions.report.limits": (
        "Folders were checked, not the permissions of single files; of memory, work and log folder"
        " only the folder itself. Compared were the accounts and groups entered, not who is a"
        " member of a group; permissions of the shares are not considered. “Nothing found” is no"
        " proof: only an uninvolved user who cannot open the folder provides it."
    ),
    "permissions.verdict.violation": "Violation",
    "permissions.verdict.nothing": "nothing found",
    "permissions.verdict.not_checkable": "not checkable",
    "permissions.verdict.not_read": "not read in",
    "permissions.verdict.changed": "other permissions than the folder above",
    "permissions.question.1": "1. Does the scan user get there?",
    "permissions.question.2": "2. Does every folder end up in the right memory?",
    "permissions.question.3": (
        "3. Can the memory be opened only by those who may open the original?"
    ),
    "permissions.label.volume": "Volume ({type})",
    "permissions.label.volumes": "Volumes",
    "permissions.label.memory": "Memory",
    "permissions.label.work_dir": "Work folder",
    "permissions.label.log_folder": "Log folder",
    "permissions.label.log_archive": "Old logs",
    "permissions.label.exchange": "Inbox",
    "permissions.label.sessions": "Session records of the AI",
    "permissions.label.folder": "Folder",
    "permissions.label.other": "all other users",
    "permissions.reason.no_volumes": "No volumes are entered.",
    "permissions.reason.no_source": (
        "There is no data source for “{type}”, the volume is not read in."
    ),
    "permissions.reason.missing": "The folder does not exist or is not reachable.",
    "permissions.reason.missing_created": (
        "The folder does not exist yet or is not reachable; reading in creates it."
    ),
    "permissions.reason.empty": "The volume is empty. Is the share mounted?",
    "permissions.reason.refused": "The scan user may not open the folder.",
    "permissions.reason.error": "The folder cannot be read: {reason}",
    "permissions.reason.not_writable": "The scan user may not write here.",
    "permissions.reason.write_mount": (
        "Mount of type {kind}: whether writing is allowed cannot be determined from here."
    ),
    "permissions.reason.write_unknown": "Whether writing is allowed could not be determined.",
    "permissions.reason.only_by_name": (
        "The volume is empty or not reachable; only its path as entered was compared."
    ),
    "permissions.reason.reads": "Also reads in: {label} {path} (of {config}).",
    "permissions.reason.reads_unknown": (
        "Whether this volume also reads in {label} {path} (of {config}) could not be determined;"
        " the folder is empty, not reachable or does not show its identifier."
    ),
    "permissions.reason.lies_in": "Lies in: {label} {path} (of {config}).",
    "permissions.reason.reads_by_link": (
        "Also reads in through the link {link}: {label} {path} (of {config})."
    ),
    "permissions.reason.link_unknown": (
        "Whether the link {link} leads to a folder of the areas could not be determined."
    ),
    "permissions.reason.upload": (
        "Uploads from the road can be stored there, even if the folder is blocked: {label} {path}"
        " (of {config})."
    ),
    "permissions.reason.upload_unknown": (
        "Whether uploads from the road can be stored there could not be determined: {label} {path}"
        " (of {config})."
    ),
    "permissions.reason.shares": (
        "Is the same folder as, lies in or contains: {label} {path} (of {config})."
    ),
    "permissions.reason.shares_unknown": (
        "Whether this folder overlaps with {label} {path} (of {config}) could not be determined;"
        " one of them is not reachable."
    ),
    "permissions.reason.no_connector": (
        "The AI connector {name} is not loaded, its folder is unknown."
    ),
    "permissions.reason.sessions_not_named": (
        "The AI connector {name} does not say where it keeps its session records."
    ),
    "permissions.reason.private": (
        "Only the scan user should be able to open it, but these can too: {who}."
    ),
    "permissions.reason.own_user_hidden": (
        "On this share the scan user cannot be recognised; the folder may be opened by: {who}."
    ),
    "permissions.reason.private_closed_above": (
        "Also entered: {who}. But the folder {above} above it does not let everyone pass; who"
        " really gets there cannot be determined."
    ),
    "permissions.reason.original_closed_above": (
        "The folder {above} above it does not let everyone pass; who can really open the volume"
        " cannot be determined."
    ),
    "permissions.reason.memory_closed_above": (
        "{reason} But the folder {above} above the memory does not let everyone pass; who can"
        " really open it cannot be determined."
    ),
    "permissions.reason.memory_rights": "The permissions of the memory could not be read. {reason}",
    "permissions.reason.not_single": "The folders below were therefore not checked one by one.",
    "permissions.reason.no_memory_yet": (
        "The memory does not exist yet or is not reachable. Once it has been created, run the check"
        " again."
    ),
    "permissions.reason.same_below": (
        "The same goes for all folders below with the same permissions."
    ),
    "permissions.reason.opened_by": "May be opened by: {who}.",
    "permissions.reason.opened_by_none": (
        "Nobody may open it except the scan user, the system and administrators."
    ),
    "permissions.reason.refused_here": "Expressly refused: {who}.",
    "permissions.reason.uncovered": "Get into the memory, but may not open this folder: {who}.",
    "permissions.reason.not_refused": (
        "Expressly refused here, but not at the memory, or not effectively (the refusal there"
        " comes after a permission or applies only to the folder itself): {who}."
    ),
    "permissions.reason.unknown_account": (
        "An account without a name may be the scan user itself. If so, enter it here on its own as"
        " well, with the right to read; whatever is still reported after that is someone else."
    ),
    "permissions.reason.exchange.uncovered": (
        "Get into the inbox, but may not open the memory: {who}."
    ),
    "permissions.reason.exchange.not_refused": (
        "Expressly refused at the memory, but not at the inbox, or not effectively (the refusal"
        " there comes after a permission or applies only to the folder itself): {who}."
    ),
    "permissions.reason.exchange.closed_above": (
        "{reason} But the folder {above} above the inbox does not let everyone pass; who can"
        " really open it cannot be determined."
    ),
    "permissions.reason.exchange.doubt.kinds": (
        "Inbox and memory carry different kinds of accounts (local ones and those of the server),"
        " they cannot be compared: {who}."
    ),
    "permissions.reason.exchange.doubt.creator_group": (
        "Through the entry CREATOR GROUP (S-1-3-1), the primary group of the scan user may also"
        " read new folders in the inbox; who belongs to it is not known from here. Remove the"
        " entry at the inbox if it is not needed."
    ),
    "permissions.reason.exchange.doubt.order": (
        "Refused at the memory: {who}. At the inbox this refusal comes after a permission for"
        " others; whoever belongs to both gets in. Set the refusal at the folder of the inbox"
        " itself."
    ),
    "permissions.reason.exchange.doubt.files": (
        "May list the memory, but the permission does not apply to the files in it; whether they"
        " can open the files cannot be determined. They do get into the inbox: {who}."
    ),
    "permissions.reason.doubt.owner": (
        "One entry is for the owner of the folder, who is not known from here ({who})."
    ),
    "permissions.reason.doubt.kinds": (
        "Memory and original carry different kinds of accounts (local ones and those of the"
        " server), they cannot be compared: {who}."
    ),
    "permissions.reason.doubt.creator_group": (
        "Through the entry CREATOR GROUP (S-1-3-1), the primary group of the scan user may also"
        " read new folders in the memory; who belongs to it is not known from here. Remove the"
        " entry at the memory if it is not needed."
    ),
    "permissions.reason.doubt.order": (
        "Refused here: {who}. At the memory this refusal comes after a permission for others;"
        " whoever belongs to both gets in. Set the refusal at the memory folder itself."
    ),
    "permissions.reason.doubt.files": (
        "May list this folder, but the permission does not apply to the files in it; whether they"
        " can open the files cannot be determined. They do get into the memory: {who}."
    ),
    "permissions.reason.closed_folder": (
        "The scan user may not open the folder. Its content is missing from the memory, its name"
        " can appear in the folder directory."
    ),
    "permissions.reason.junction": "Link; what lies in its target was not checked.",
    "permissions.reason.rights.no_folder": "The folder does not exist or is not reachable.",
    "permissions.reason.rights.refused": (
        "The scan user may not read the permissions of this folder."
    ),
    "permissions.reason.rights.file_system": (
        "Mount of type {detail}: the permissions cannot be read from here."
    ),
    "permissions.reason.rights.no_program": (
        "The program `getcifsacl` is missing; without it the permissions on this share cannot be"
        " read."
    ),
    "permissions.reason.rights.server_list": (
        "The server gave no permission list that can be evaluated."
    ),
    "permissions.reason.rights.extended_list": (
        "The folder has an extended permission list, which is not evaluated."
    ),
    "permissions.reason.rights.entry": (
        "The permission list has entries that are not evaluated, or could not be understood."
    ),
    "permissions.reason.rights.error": "The permissions could not be read: {detail}",
    # --- Structure test (output on the scan computer) -----------------------------------------
    "structure.notice.off": "The regular structure check is switched off; by hand it always runs.",
    "structure.notice.not_due": (
        "Structure check not due yet: the newest report is from {last}; interval in days: {days}."
    ),
    "structure.notice.finished": "Structure check finished.",
    "structure.notice.impossible_by_interval": (
        "The regular structure check is not possible with the config {config}. By hand,"
        " `vbkb structure` names the reason."
    ),
    "structure.notice.volume_out_of_reach": (
        "Structure check not run: one of the volumes entered is not reachable or has no content."
        " By hand, `vbkb structure` names it."
    ),
    "structure.notice.no_volume": (
        "Structure test not possible: the config ({config}) has no data source with a volume."
        " Please enter both."
    ),
    "structure.notice.no_work_dir": (
        "Structure test not started: the work folder is not set up yet. Say with `--report <file>`"
        " where the full report should go."
    ),
    "structure.notice.report_without_folder": (
        "Structure test not started: the folder for the report does not exist: {folder}"
    ),
    "structure.notice.report_exists": (
        "Structure test not started: {file} already exists and is not overwritten. Name a new file"
        " with `--report`."
    ),
    "structure.notice.report_forbidden": (
        "Structure test not started: {file} lies in the memory or in one of the given volumes. The"
        " report must not go there, name another place with `--report`."
    ),
    "structure.notice.report_not_writable": (
        "Structure test not started: the report cannot be written here: {place} ({reason}). Name"
        " another place with `--report`."
    ),
    "structure.notice.report_written": "Full report: {file}",
    "structure.notice.report_not_written": "The full report was not written: {place} ({reason})",
    "structure.reason.junction": "link, not checked",
    "structure.report.note": (
        "Only messages. A suspicion can be wrong: check with the company before moving anything."
    ),
    "structure.report.verdict.not_checkable": (
        "Not checkable: at least one folder was not readable."
    ),
    "structure.report.verdict.open": "Still open: something would be missing or read wrongly.",
    "structure.report.verdict.explained": (
        "Everything is explained. Please confirm the overview “How you file”."
    ),
    "structure.report.verdict.explained_without_cases": "Everything is explained.",
    "structure.report.account": "Account: {files}, only names read, nothing changed",
    "structure.report.one_file": "{count} file",
    "structure.report.files": "{count} files",
    "structure.report.one_case": "{count} case",
    "structure.report.cases": "{count} cases",
    "structure.report.in_cases": "in dossiers ({cases})",
    "structure.report.in_free_folders": "only searchable, in free folders ({count})",
    "structure.report.outside": "not read in, because it is set that way",
    "structure.report.missing": "would be missing",
    "structure.report.outside_folders": (
        "Folders excluded or read only on request: {count}. Files in excluded folders are not "
        "counted."
    ),
    "structure.report.section.filing": "How you file (is this right?)",
    "structure.report.by_number": "recognised by the number",
    "structure.report.also_without_number": "with or without a number",
    "structure.report.without_numbers": "without numbers",
    "structure.report.named_like": "named like {examples}",
    "structure.report.example": "“{name}” ({count})",
    "structure.report.usual": "mostly containing {names}",
    "structure.report.placeholder.year": "[year]",
    "structure.report.placeholder.number": "[number]",
    "structure.report.no_common_structure": (
        "No common structure: the test is worse at noticing misplaced folders here."
    ),
    "structure.report.section.missing": "Would be missing",
    "structure.report.section.wrong": "Would be read in wrongly",
    "structure.report.section.look": "Please take a look",
    "structure.report.many_places": "in many places",
    "structure.report.folders": "{count} folders: {names}",
    "structure.report.inside": "in it: {names}",
    "structure.report.also": "among other places: {names}",
    "structure.report.more": "and {count} more, see the full report",
    "structure.report.limit": (
        "Cannot be noticed: a single subfolder or a file in the wrong case."
    ),
    "structure.sentence.same_name": (
        "Called like another volume that is read first. Folders with the same name or loose files "
        "of this second volume may be missing from search."
    ),
    "structure.sentence.loose_files": "Loose files that are not in any case.",
    "structure.sentence.subfolder_beside": (
        "Named like a usual subfolder, but lies next to the cases."
    ),
    "structure.sentence.subfolder_beside_as_case": (
        "Named like a usual subfolder, but lies next to the cases and would be read in as a case "
        "of its own."
    ),
    "structure.sentence.unknown_collection_folder": (
        "Contains cases, but is not entered as a collection folder."
    ),
    "structure.sentence.unknown_collection_folder_deeper": (
        "Contains cases, but they lie further down than the setting says."
    ),
    "structure.sentence.case_without_number": (
        "Structured like a case inside, but the number does not fit."
    ),
    "structure.sentence.unknown_folder": "No rule fits, and it does not look like a case.",
    "structure.sentence.read_twice": "The same files would be read in more than once.",
    "structure.sentence.not_given": (
        "Lies next to the given volumes, but was not given itself. The files in it are not counted."
    ),
    "structure.sentence.in_itself": "Same name as the case the folder lies in.",
    "structure.sentence.case_in_case": (
        "Probably a case of its own, but lies in another one and would go into its dossier."
    ),
    "structure.sentence.copy_in_case": (
        "Probably the copy of another case: same name, but lies in this one and would go into its "
        "dossier."
    ),
    "structure.sentence.collection_folder_as_case": (
        "Would be read in as one single case, although there are separate cases in it."
    ),
    "structure.sentence.collection_folder_as_case_deeper": (
        "Would be read in as one single case, although there are separate cases in it."
    ),
    "structure.sentence.subfolder_as_case": (
        "A folder for the case itself is missing, so the subfolders would become cases of their "
        "own."
    ),
    "structure.sentence.case_as_free_folder": (
        "Looks like a case, but would only be read in as a free folder, without a dossier."
    ),
    "structure.sentence.copy_as_free_folder": (
        "Probably the copy of a case: same name, but lies in a free folder."
    ),
    "structure.sentence.exists_twice": "The same case probably exists elsewhere too.",
    "structure.sentence.level_too_high": (
        "Named like the folders further down, so it probably lies too far up."
    ),
    "structure.sentence.level_too_low": (
        "Named like the folders further up, so it probably lies too far down."
    ),
    "structure.sentence.no_case": (
        "Probably not a case but an office or template folder, yet it would be read in as a case."
    ),
    "structure.sentence.looks_different": (
        "Looks different from the other cases: no usual subfolder, or a name written differently."
    ),
    "structure.suggestion.same_name": (
        "Give this second volume a name of its own (name), not the one that is read first."
    ),
    "structure.suggestion.loose_files": (
        "Put the files into the right case, or leave it if it is meant to be so."
    ),
    "structure.suggestion.subfolder_beside": (
        "If the folder lies in a collection folder, first check the number of levels (depth) of "
        "that one. If the setting is right, move the content back into the right case, or exclude "
        "the folder if everyone shares it."
    ),
    "structure.suggestion.subfolder_beside_as_case": (
        "Move the content back into the right case, or exclude the folder if everyone shares it."
    ),
    "structure.suggestion.unknown_collection_folder": (
        "Enter it as a collection folder. Rename it only if someone mistyped the name."
    ),
    "structure.suggestion.unknown_collection_folder_deeper": (
        "First check the number of levels (depth) of the collection folder above it. If it is "
        "right, move the cases out of the folder so that they lie beside it, or exclude the folder "
        "if they should not be read in."
    ),
    "structure.suggestion.case_without_number": (
        "First check whether the pattern in the setting (number_pattern) covers this way of "
        "writing it. Correct or add the number only if it really is wrong or missing."
    ),
    "structure.suggestion.unknown_folder": (
        "First check whether the pattern (number_pattern) and the collection folders in the "
        "setting fit your filing. If they do, exclude the folder or read it in as a free folder. "
        "If a case only lacks its number, add it."
    ),
    "structure.suggestion.read_twice": (
        "Compare the volumes of the data sources and narrow down one of them."
    ),
    "structure.suggestion.not_given": (
        "Add it if it should be read in too, or leave it if it is meant to be so."
    ),
    "structure.suggestion.in_itself": (
        "Compare the content first. Only if the inner folder is not needed, move its content up "
        "one level without overwriting anything. Otherwise leave it as it is."
    ),
    "structure.suggestion.case_in_case": (
        "Move it back to where it belongs, or leave it if it is meant to be so."
    ),
    "structure.suggestion.copy_in_case": (
        "Compare the content with the original first. If it really is the same, the original is "
        "enough."
    ),
    "structure.suggestion.collection_folder_as_case": (
        "Enter it as a collection folder, or leave it if everything in it belongs to one single "
        "case."
    ),
    "structure.suggestion.collection_folder_as_case_deeper": (
        "First check the number of levels (depth) of the collection folder above it. If it is "
        "right, move the cases out of the folder so that they lie beside it, or leave it if "
        "everything in it belongs to one single case."
    ),
    "structure.suggestion.subfolder_as_case": (
        "First check the number of levels (depth) of the matching collection folder in the "
        "setting. If it is right, create a folder for the case and move the usual subfolders and "
        "the loose files into it, but no separate cases."
    ),
    "structure.suggestion.case_as_free_folder": (
        "Move it to the cases, or leave it if it is meant to be so."
    ),
    "structure.suggestion.copy_as_free_folder": (
        "Compare the content with the original first. If it really is the same, the original is "
        "enough."
    ),
    "structure.suggestion.exists_twice": (
        "Compare the content first. Only if it really is the same, keep one place. Leave different "
        "cases as they are."
    ),
    "structure.suggestion.level_too_high": (
        "Move it back to where it belongs, or leave it if it is meant to be so."
    ),
    "structure.suggestion.level_too_low": (
        "Move it back to where it belongs, or leave it if it is meant to be so."
    ),
    "structure.suggestion.no_case": "Exclude it if it really is not a case.",
    "structure.suggestion.looks_different": "Take a quick look at it.",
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
    "ai_report.legacy": "Archived cases: {filled} filled, {open} open; {forecast}",
    "ai_report.legacy_cutoff": (
        "Archived cases: {filled} filled, {open} open, {only_text} full text only; {forecast}"
    ),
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
    "ai.category.legacy": "Archived cases",
    "ai.step.initial_fill": "Initial fill",
    "ai.step.update": "Update",
    "ai.step.refill": "Refill",
    "ai.step.key_facts": "Key facts",
    "ai.step.documents": "Keywords and facts",
    "ai.step.parties": "Parties",
    "ai.step.findings": "Sort contradictions",
    "ai.step.calibration": "Calibration",
    "ai.forecast_nothing": "nothing open",
    "ai.forecast_unknown": ("done in about: cannot be estimated (no initial fill in {days} days)"),
    "ai.forecast_day": "done in about 1 day",
    "ai.forecast_days": "done in about {days} days",
    # --- AI: page "AI quota" (core part) and its card on the start page -----------------------
    "web.ai.title": "AI quota",
    "web.ai.manifest": "Fill level, current work, what is waiting, archived cases",
    "web.ai.subline": "What the AI of the scan computer uses and what comes next",
    "web.ai.condition_ok": "The AI process is running.",
    "web.ai.condition_running_not": "The AI process is not running — nothing is being prepared.",
    "web.ai.without_connector": "AI switched off: no AI connector set (ai.connector).",
    "web.ai.running": "Running now",
    "web.ai.running_none": "No AI session is running right now.",
    "web.ai.since": "since {time}",
    "web.ai.naechstes": "Next",
    "web.ai.requests": "Requests",
    "web.ai.open": "{count} open",
    "web.ai.size": "{kb} KB",
    "web.ai.wait": "waiting: {reason}",
    "web.ai.wait_until": "waiting until {time}: {reason}",
    "web.ai.maintenance": "Maintenance",
    "web.ai.parties": "{count} parties to catch up",
    "web.ai.initial_fill_wait": "Archived cases waiting: {reason}",
    "web.ai.initial_fill_wait_until": "Archived cases waiting until {time}: {reason}",
    "web.ai.legacy": "Archived cases",
    "web.ai.legacy_rests": (
        "Archived cases that have never been prepared stay as they are; they are not prepared on "
        "their own (ai.legacy_prepare is off)."
    ),
    "web.ai.legacy_state": "{filled} filled, {open} open; {forecast}",
    "web.ai.legacy_state_cutoff": (
        "{filled} filled, {open} open, {only_text} full text only; {forecast}"
    ),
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
        "this document or note are missing. Please request once that the case is read again. If "
        "this line comes back afterwards, please inform the administrator."
    ),
    "side_sheets.errors.many": (
        "Not evaluated: {count} documents or notes. The evaluation of this case failed twice "
        "({at:%Y-%m-%d}, {reason}) and is therefore paused. Keywords and facts from "
        "these documents or notes are missing. Please request once that the case is read again. "
        "If this line comes back afterwards, please inform the administrator."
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
        "The content of {archive} is missing from the dossier {dossier} — the packed file was "
        "not readable during ingest."
    ),
    "reconcile.sentence.free_folder_without_folder": (
        "For the content of {dossier} in the memory there is no released folder on the server "
        "any more — it can still be searched."
    ),
    "reconcile.sentence.loose_files": (
        "In the area {type} there are files next to the cases instead of in them (files: {files}, "
        "places: {places}) — they are not ingested, search does not find them."
    ),
    "reconcile.extra.at_the_top": "at the top",
    "reconcile.extra.more_places": "and {count} more",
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
        "A staff member says whether the folder was deleted, renamed or moved. If the message "
        "names a folder, they first check whether it is the same case; if not, they copy "
        "nothing there. If the folder now has a new dossier, they copy the "
        "entries from the file _Notes.md of the old dossier into that of the new one."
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
        "If the folder holds several cases, for example a year or archive folder, the "
        "administrator enters it on the page “Data sources” under “Collection folders”; it is "
        "then not renamed. If a case is in it only by mistake, a staff member moves that case up "
        "one level. If the folder itself is a case, they rename it so that it starts with the "
        "case number. If it is not to be read, it belongs under “Excluded folders”."
    ),
    "reconcile.fix.number_multiple": (
        "A staff member checks whether one folder is a copy or the number was assigned twice by "
        "mistake. If the folders belong to different clients or years, there is nothing to do."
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
        "This goes to the administrator: the packed file must be ingested again. Until then, "
        "open the original before quoting from it."
    ),
    "reconcile.fix.archive_unreadable": (
        "A staff member checks whether the packed file on the server is damaged or protected "
        "by a password and stores a readable version; on the next ingest its content goes into the "
        "dossier."
    ),
    "reconcile.fix.free_folder_without_folder": (
        "The folder is blocked or removed, or its drive is no longer entered in the settings. If "
        "its content should go, the AI on the scan computer, after asking, saves notes and files "
        "that people added and takes the content out of the memory. In the work folder, under "
        "“manifests”, it also removes every file whose first line names this folder or one below "
        "it; otherwise this message comes back. If it was a mistake, the block is lifted or the "
        "drive is entered again."
    ),
    "reconcile.fix.loose_files": (
        "A staff member puts what belongs to a case into its folder; the next time files are "
        "ingested, it enters the dossier. What belongs to no case can stay where it is; it is "
        "then only on the server."
    ),
    # --- Nightly reconcile: report ------------------------------------------------------------
    "reconcile.report.title": "Reconcile {date}",
    "reconcile.report.begin": "Start: {time}",
    "reconcile.report.end": "End: {time}",
    "reconcile.report.duration_server": "Duration server folders: {seconds} s",
    "reconcile.report.duration_dossiers": "Duration dossiers: {seconds} s",
    "reconcile.report.folder": "Folders: {count}",
    "reconcile.report.dossiers": "Dossiers: {count}",
    "reconcile.report.account": (
        "File store: {case_files} files in {cases} cases, {free_files} in {free_folders} free "
        "folders; left out on purpose {outside} folders; left over {loose} loose files and "
        "{unknown} unknown folders; not ingested yet {not_read} folders"
    ),
    "reconcile.report.account_limit": (
        "Without numbers every folder counts as a case; only loose files are left over there."
    ),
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
    "cli.structure.help": (
        "Structure test before the first reading in: what would be missing? Reads only names, "
        "changes nothing."
    ),
    "cli.permissions.help": (
        "Permissions check: who may open folders and memories, and does an area read folders of"
        " others? Changes nothing."
    ),
    "cli.check.help": (
        "Check config, add-ons, AI connector, programs and places; changes nothing."
    ),
    "cli.set.help": (
        'Set a value of the config: <key> <value> --reason "…"; then check. '
        "With --preview only show what it means for finished dossiers."
    ),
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
    "cli.set.preview": "preview, nothing written: {setting} = {value}",
    "cli.set.orders": "order “fill anew” in dossier.refill: {parts}",
    "cli.set.refill_how": (
        "What stays can be filled anew, that uses AI quota. To do so, set the value of "
        "dossier.refill with vbkb set: {value}"
    ),
    "cli.set.refill_later": (
        "What stays can be filled anew afterwards, that uses AI quota. How, vbkb set says "
        "after setting the value."
    ),
    "refill.group.quota": "The AI writes this anew in finished dossiers, it uses AI quota:",
    "refill.group.free": "This works without AI, as soon as the pages are rebuilt:",
    "refill.group.keep": "This stays as it is in finished dossiers until you order “fill anew”:",
    "refill.line": "{parts}: {text}",
    "refill.part.snippet": "“{title}” ({part})",
    "refill.part.header": "Header of the dossier",
    "refill.part.page": "Project page",
    "refill.reason.type": "A field has another type. It is written anew in all finished dossiers.",
    "refill.reason.field_new": (
        "A field is new or has a new technical name. It is written anew in all finished dossiers."
    ),
    "refill.reason.field_moved": (
        "A field has moved here from another place. It is written anew in all finished dossiers."
    ),
    "refill.reason.ordered": "“Fill anew” is ordered. It is written anew in all finished dossiers.",
    "refill.reason.new_part": "The snippet is new. The AI fills it in all finished dossiers.",
    "refill.reason.first_facts": (
        "The snippet now comes from the facts per document. It is written anew in all finished "
        "dossiers."
    ),
    "refill.reason.with_facts": (
        "Is written along in all finished dossiers because the AI writes another snippet “AI from"
        " the facts” anew."
    ),
    "refill.reason.type_unfit": (
        "A field has another type that the old content does not fit. It is written anew only in "
        "dossiers in which the field is filled."
    ),
    "refill.reason.terms_removed": (
        "A term is no longer allowed. Dossiers that contain it are filled again by the AI without"
        " an order. The others stay as they are."
    ),
    "refill.reason.instruction": "The instruction to the AI has changed.",
    "refill.reason.value_list": "The allowed terms have changed.",
    "refill.reason.source": "The origin has changed.",
    "refill.reason.order": "The order has changed.",
    "refill.reason.title": "The heading has changed.",
    "refill.reason.caption": "A label has changed.",
    "refill.reason.in_header": "What also appears in the header of the dossier has changed.",
    "refill.reason.field_removed": "A field is removed. It disappears from the page.",
    "refill.reason.part_removed": "The snippet is removed. It disappears from the page.",
    "refill.reason.page": "The structure, fixed texts or program blocks of the page have changed.",
    "refill.note.reads_documents": (
        "This is the first snippet “AI from the facts”. For it, the AI first reads the facts from"
        " all documents of all dossiers. That uses far more quota than the snippet itself."
    ),
    "refill.note.facts_together": (
        "When the AI writes one snippet “AI from the facts” anew in a dossier, it writes all "
        "snippets of this origin anew there."
    ),
    "refill.note.emptied": (
        "Until the AI gets to it, the text so far stays in these places. If it no longer fits the "
        "structure, it says “not captured yet” there."
    ),
    "refill.note.nothing": "Nothing changes for finished dossiers.",
    "refill.note.invalid": (
        "The structure is not valid yet. Until it is, the program rebuilds no project page and "
        "carries out no order “fill anew”."
    ),
    "refill.note.waiting": (
        "There is already an order “fill anew” for: {parts}. If it is not done yet, the part is "
        "written anew all the same."
    ),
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
    # --- Commands: `vbkb admin` ---
    "cli.admin.help": "Open the administration in the browser (only on this computer).",
    "cli.admin.running": "Administration running — only reachable on this computer: {address}",
    "cli.admin.end_hint": (
        "Close: button on the page, Ctrl+C here or {minutes} minutes without use."
    ),
    "cli.admin.no_access": "No access. Open the administration with vbkb admin.",
    "cli.admin.backup.restored": "Backup of {time:%Y-%m-%d %H:%M:%S} restored",
    "cli.admin.backup.before": (
        "Automatic, before restoring the backup of {time:%Y-%m-%d %H:%M:%S}"
    ),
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
    "number.thousands_mark": ",",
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
    "config_reference.type.day": "Day (YYYY-MM-DD, empty = none)",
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
    # Parts of the explanations below that the admin interface leaves out: it says them itself.
    "config_reference.hint.setup_again": (
        " Run the setup again after a change, otherwise the old plan wakes the computer."
    ),
    "config_reference.hint.setup_again_mode": (
        " Run the setup again after a change, otherwise the computer is not woken or is woken by "
        "the old plan."
    ),
    "config_reference.hint.weekdays": " (0 = Monday … 6 = Sunday)",
    # --- Settings: explanations (config reference) --------------------------------------------
    "config.language": (
        "Language of everything shown (pages, mails, commands); one language per installation."
    ),
    "config.company.name": (
        "Your own company name in pages and AI jobs, so the AI does not mistake your own "
        "letterhead for the client."
    ),
    "config.company.page_title": (
        "Shown at the top of the overview for staff. Empty = the text in the configured language."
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
        "This program opens RAR, 7z and rare kinds of ZIP; the scan computer reads other ZIP and "
        "TAR files itself (libarchive: `tar.exe` under Windows, `bsdtar` under Linux)."
    ),
    "config.machine.worker": "Parallel readers when ingesting; 0 = all cores.",
    "config.machine.admin_idle_min": (
        "Minutes without use after which the administration (vbkb admin) closes."
    ),
    "config.storage.sources": (
        "One source per case type with its naming rule; without a source nothing is captured."
    ),
    "config.storage.blocklist": (
        "Folders that are never ingested; entries are made by a person only."
    ),
    "config.structure.office_words": (
        "Only for the structure check: it reports folders with these words in their name. The "
        "whole word counts, with * at its end also every word that begins like this. Everything "
        "that is not excluded is still read."
    ),
    "config.structure.template_words": (
        "Only for the structure check: it reports folders with these words in their name. The "
        "whole word counts, with * at its end also every word that begins like this. Everything "
        "that is not excluded is still read."
    ),
    "config.structure.check_enabled": (
        "The scan computer repeats the structure check by itself at the interval set. It reads all "
        "file and folder names down to the bottom, which takes long on a big file server. By hand "
        "the check always runs, even if this is off."
    ),
    "config.structure.check_every_days": (
        "The structure check runs again when the newest report is this many days old. Better "
        "choose a large interval: on a big file server the check takes long."
    ),
    "config.times.quiet_window_start": (
        "From this hour (0–23) on, the heavy work runs in continuous operation. In energy saving "
        "mode the night wake times follow it as long as archived cases have no hours of their "
        "own.{setup_again}"
    ),
    "config.times.quiet_window_end": (
        "Until this hour (0–23) the heavy work runs in continuous operation; equal to the start = "
        "no nightly window, only rest days and holidays. In energy saving mode the night wake "
        "times follow it as long as archived cases have no hours of their own.{setup_again}"
    ),
    "config.times.rest_days": (
        "Weekdays that are quiet windows all day{weekdays}; all seven = energy saving "
        "mode.{setup_again_mode}"
    ),
    "config.times.holiday": "Days (YYYY-MM-DD) that are quiet windows all day, like rest days.",
    "config.times.legacy_window_start": (
        "From this hour (0–23) on, the AI works on archived cases; equal to the end = no hours of "
        "their own, then the quiet window with its rest days applies. In energy saving mode, if "
        "archived cases have their own hours, the night wake times follow them too.{setup_again}"
    ),
    "config.times.legacy_window_end": (
        "Until this hour (0–23) the AI works on archived cases; equal to the start = no hours of "
        "their own, then the quiet window with its rest days applies. In energy saving mode, if "
        "archived cases have their own hours, the night wake times follow them too.{setup_again}"
    ),
    "config.times.legacy_rest_days": (
        "On these weekdays{weekdays} and on holidays, the hours for archived cases, if set, apply "
        "all day; all seven = around the clock. In energy saving mode the wake interval for free "
        "days applies on these weekdays, not on holidays, even if no such hours are "
        "set.{setup_again}"
    ),
    "config.times.tick_s": (
        "The service waits this many seconds after one round before the next, also in energy "
        "saving mode. If its heartbeat is missing for six such intervals, the start page shows "
        "this in red; planned sleep does not count."
    ),
    "config.times.daemon_stuck_min": (
        "If the service of an add-on runs longer than this many minutes at a stretch, it counts as "
        "stuck. The scan computer then reports a fault."
    ),
    "config.times.daemon_s": (
        "The services of the add-ons start every this many seconds, such as fetching questions. "
        "This always applies, independent of the interval between rounds."
    ),
    "config.times.wake_every_h": (
        "On working days this many hours lie between two wake times during the day; 0 = never wake "
        "then. Only applies in energy saving mode; working days are all days except the free days "
        "set for archived cases.{setup_again}"
    ),
    "config.times.wake_free_day_every_h": (
        "On the free days set for archived cases this many hours lie between two wake times during "
        "the day; 0 = never wake then. Only applies in energy saving mode; holidays count here "
        "like any other weekday.{setup_again}"
    ),
    "config.times.wake_night_every_h": (
        "At night this many hours lie between two wake times, on all days and counted from the "
        "start of the night; 0 = never wake at night. Only applies in energy saving mode; night "
        "means the hours for archived cases or, without such hours, the quiet window.{setup_again}"
    ),
    "config.times.wake_window_start": (
        "The first wake time during the day, on working days and free days; the interval set "
        "counts from it. Only applies in energy saving mode.{setup_again}"
    ),
    "config.times.wake_window_end": (
        "During the day the computer is woken only before this hour; equal to the first wake time "
        "= around the clock. Only applies in energy saving mode; if the time runs past midnight, "
        "the interval of the day on which it began still holds.{setup_again}"
    ),
    "config.times.afterglow_min": (
        "The computer stays awake this many minutes after an add-on has finished its work, such as "
        "for follow-up questions. Only applies in energy saving mode, under Linux in continuous "
        "operation too."
    ),
    "config.times.active_days": (
        "Without a change within this many days, a case counts as archived. The AI works on active "
        "cases first."
    ),
    "config.times.overview_days": "Period of the activity log on the overview for staff, in days.",
    "config.times.incident_days": (
        "For this many days, resolved items stay green in the incidents on the overview for staff."
    ),
    "config.reconcile.report_keep": (
        "This many of the newest reconcile reports are kept; older ones are deleted."
    ),
    "config.reconcile.old_starting_at_days": (
        "Reconcile findings that have existed for this many days are shown collapsed on the start "
        "page."
    ),
    "config.permissions.check_enabled": (
        "The scan computer compares regularly who may open the folders and the memories of the "
        "areas, and reports differences. It changes no permissions. Switching it on in one area is "
        "enough: the check always covers all areas. By hand it always runs, even if this is off."
    ),
    "config.permissions.check_every_days": (
        "The permissions check runs again when the newest report is this many days old; 1 = every "
        "day. If several areas have switched it on, the smallest interval counts."
    ),
    "config.suspicion.last": (
        "This many of the latest read attempts are considered, no matter when they were; while "
        "there are fewer, nothing is checked."
    ),
    "config.suspicion.share_percent": (
        "More failed attempts among the latest reads than this share in percent trigger the "
        "warning “Suspected encryption”."
    ),
    "config.ai.connector": (
        "The scan computer reaches the AI through this add-on; empty = AI switched off."
    ),
    "config.ai.quota": (
        "This add-on decides when the AI may start. Default budget = a dollar limit per day and "
        "month."
    ),
    "config.ai.legacy_prepare": (
        "The AI prepares dormant cases without a dossier on its own. If this is off, such a case "
        "only gets a dossier when somebody requests it, or when something changes in the case and "
        "the AI gets to it in time: after a change it has its turn only while it counts as active "
        "(default: 7 days), then it rests again."
    ),
    "config.ai.legacy_prepare_from": (
        "Cutoff date for dossiers: dormant cases without a dossier whose newest file was last "
        "changed before this day are not prepared by the AI on its own. Their full text "
        "stays, but a search across all dossiers does not find them. Finished dossiers are "
        "still kept up to date. If a file from this day or later is added, the case gets a "
        "dossier. What counts is the date the file was changed, not the name of the folder. "
        "Empty means no cutoff date. Only has an effect while the AI prepares dormant cases on "
        "its own."
    ),
    "config.ai.deadline_s": (
        "If an AI session takes longer than this many seconds, it is broken off and counts as "
        "failed."
    ),
    "config.ai.core_document_max_kb": (
        "The AI gets at most this many KB of text from the core documents per session. What does "
        "not fit follows in the next session. For models with a small context window enter 100 at "
        "most."
    ),
    "config.ai.skill_initial_fill": (
        "Skill the AI follows to write a dossier for the first time; `{{tag}}` = company tag. "
        "Default: from the language file."
    ),
    "config.ai.skill_refresh": (
        "Skill the AI follows to update a dossier; `{{tag}}` = company tag. "
        "Default: from the language file."
    ),
    "config.ai.new_check_min": (
        "If an AI session may not start and no time is given, the scan computer asks again after "
        "this many minutes. If the chosen calculation allows several dossiers at once, it "
        "already asks as soon as one of them is done."
    ),
    "config.ai.calibration.example.always_ingest": (
        "The AI sees these examples for “Folders always read one by one” during the calibration; "
        "empty = the first three of the list."
    ),
    "config.ai.calibration.example.series_folder": (
        "The AI sees these examples for “Folders with bulk data” during the calibration; empty = "
        "the first three of the list."
    ),
    "config.ai.calibration.example.never_series_file_word": (
        "The AI sees these examples for “File name: never a series” during the calibration; empty "
        "= the first three of the list."
    ),
    "config.ai.calibration.example.series_file_word": (
        "The AI sees these examples for “File name: series” during the calibration; empty = the "
        "first three of the list."
    ),
    "config.ai.calibration.example.core_documents": (
        "The AI sees these examples for “Core documents” during the calibration; empty = the first "
        "three of the list."
    ),
    "config.ai.calibration.example.protocol_folder": (
        "The AI sees these examples for “Folders with logs” during the calibration; empty = the "
        "first three of the list."
    ),
    "config.ai.calibration.example.image_folder": (
        "The AI sees these examples for “Image folders” during the calibration; empty = the first "
        "three of the list."
    ),
    "config.ai.calibration.example.own_tasks_extensions": (
        "No effect: the calibration suggests nothing for “Extensions of own products”."
    ),
    "config.ai.calibration.example.mail_extensions": (
        "No effect: the calibration suggests nothing for “Extensions of mails”."
    ),
    "config.ai.calibration.example.ignore_file_names": (
        "No effect: the calibration suggests nothing for “Files never captured”."
    ),
    "config.read.always_ingest": (
        "Files in folders whose path contains one of these word parts are never grouped into "
        "series."
    ),
    "config.read.series_folder": (
        "If the path of a folder contains one of these word parts, fewer similar files in it are "
        "enough for a series."
    ),
    "config.read.never_series_file_word": (
        "Words in a file name that never make a file part of a series."
    ),
    "config.read.series_file_word": (
        "If one of these words is in the file name, fewer similar files are enough for a series."
    ),
    "config.read.core_documents": (
        "Terms of the core documents in order of rank; the dossier is built from them."
    ),
    "config.read.protocol_folder": (
        "Word parts of folder names; files in them appear in the list of logs and images if it is "
        "switched on."
    ),
    "config.read.image_folder": (
        "Full folder names; files in them appear in the list of logs and images if it is switched "
        "on."
    ),
    "config.read.own_tasks_extensions": (
        "Files with these extensions are not searched for parties; empty = no exception."
    ),
    "config.read.mail_extensions": (
        "Extensions of mails: never a series, excerpt with header lines."
    ),
    "config.read.ignore_file_names": "File names that are never captured (case does not matter).",
    "config.read.own_tasks_folder": (
        "Folders whose name begins like this are not searched for parties; empty = no exception."
    ),
    "config.read.own_tasks_files": (
        "Files whose name begins like this are not searched for parties; empty = no exception."
    ),
    "config.read.phases": (
        "If one of the word parts is in the path of a file with text, the document index shows the "
        "abbreviation of the phase next to it. The first match counts."
    ),
    "config.read.series_enabled": (
        "Off: every file is listed on its own in the dossier. Useful when files with similar names "
        "have different content, for example in a law firm or an accountancy practice."
    ),
    "config.read.threshold_series": (
        "If a folder holds this many similar files, the scan computer checks with a sample whether "
        "they are a series. File types it reads no text from are a series right away."
    ),
    "config.read.threshold_series_folder": (
        "This many similar files are enough in folders with bulk data and for file names that "
        "point to a series."
    ),
    "config.read.series_sample": (
        "Reading in compares this many files to check whether they are the same form."
    ),
    "config.read.series_similar": (
        "If the texts of the sample are less similar than this value (0–1), it is not a series; 0 "
        "= never reject. If the folder or file name points to a series, it stays one all the same."
    ),
    "config.read.series_outlier_share": (
        "Above this share of series files, single files in the folder are outliers."
    ),
    "config.read.ocr_language": "Language(s) of the text recognition, such as deu or deu+pol.",
    "config.read.ocr_pages": (
        "Of the pages without text of their own, the text recognition reads at most this many per "
        "file; 0 = no limit. After raising it, only the files that were cut off are read again."
    ),
    "config.read.deadline_page_s": (
        "If the recognition of a scanned page takes longer than this many seconds, the page is "
        "left out and named in the full-text sheet."
    ),
    "config.read.ocr_max_edge_inch": (
        "If one edge of the first page of a scan is longer than this many inches, it counts as a "
        "plan and gets no text recognition."
    ),
    "config.read.scan_threshold_char": (
        "If a PDF page has fewer real characters than this, the text recognition reads it."
    ),
    "config.read.text_max_char": (
        "This many characters of text per document are read; what comes after that is missing."
    ),
    "config.read.xlsx_max_lines": (
        "If a workbook has more rows with content than this, it is not read, only noted as bulk "
        "data."
    ),
    "config.read.plain_text_max_bytes": (
        "At most this many bytes of a plain text file are read; the rest is missing."
    ),
    "config.read.deadline_text_s": (
        "If the extract of the text from a PDF takes longer than this many seconds, it is broken "
        "off."
    ),
    "config.read.deadline_soffice_s": (
        "If the conversion of an old Word file takes longer than this many seconds, it is broken "
        "off."
    ),
    "config.read.index_group_starting_at": (
        "In each folder, this many files without text and with the same extension share one line "
        "instead of one each; 0 = never."
    ),
    "config.read.index_group_names": "Name this many files per group in the document index.",
    "config.dossier.page": (
        "Sections of the project page in order; the list replaces the default completely. Default: "
        "from the language file."
    ),
    "config.dossier.header_fields": (
        "The AI fills these fields in the header of every dossier; the types text, value and date "
        "are possible."
    ),
    "config.dossier.value_lists": (
        "Lists of allowed terms that fields of the types value and values refer to. Default: from "
        "the language file."
    ),
    "config.dossier.required_facts": (
        "Per case type, the terms that must occur in the key facts of a case. If one is missing, "
        "the project page says so."
    ),
    "config.dossier.misc": (
        "Every part of the dossier gets this field in addition; empty = no misc field."
    ),
    "config.dossier.misc_caption": "Caption of the misc field. Default: from the language file.",
    "config.dossier.tags": "Tags in the header of every dossier, after the company tag.",
    "config.dossier.list_columns": "Extra columns of the web lists, taken from the dossier header.",
    "config.dossier.web_folder": "Folder of the web pages in the memory.",
    "config.dossier.field_type": (
        "Name of the header field holding the case type; the skills depend on it, change only "
        "together."
    ),
    "config.dossier.findings_filter": (
        "In your own sentences: what settles itself, from what amount on something counts, which "
        "topics matter. Empty means: all are shown. After a change the AI sorts the open "
        "contradictions again; it reads no documents for that."
    ),
    "config.dossier.refill": (
        "Orders to fill one part anew in all finished dossiers. The scan computer notes the part "
        "there once, then the AI writes it again bit by bit. Until then the text so far stays. "
        "This uses AI quota. An entry that is done may stay; a new text for the same part is a new "
        "order. If a part is removed in the administration or with vbkb set, its entry is removed "
        "with it. Whoever changes the structure of the dossier directly in the config file has to "
        "enter the order themselves."
    ),
    "config.features.archives.enabled": (
        "The scan computer also reads the content of ZIP, RAR, 7z and TAR files and of mail "
        "attachments. If this is off, packed files appear in the document index with their name "
        "only."
    ),
    "config.features.archives.depth": (
        "Packed files are opened down to this many levels; the outer file or the mail counts as "
        "the first."
    ),
    "config.features.archives.deadline_s": (
        "If the helper program for RAR, 7z and rare kinds of ZIP takes longer than this many "
        "seconds, it is broken off. There is no time limit for other ZIP and TAR files."
    ),
    "config.features.sidecar.enabled": (
        "Per case, a list of the log and image files in the dossier, without content."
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
        "Part of the name of a log folder whose files are grouped by identifier."
    ),
    "config.features.sidecar.identifier_pattern": (
        "Finds the identifier in the file name (group 1 or the whole match)."
    ),
    "config.features.sidecar.name_identifier": (
        "Word for files without an identifier in a group. Empty = the text in the configured "
        "language."
    ),
    "config.features.folder_directory.enabled": (
        "With every full pass the scan computer writes a directory of the folders on the file "
        "server, which the AI at the workstation searches if it does not find a case otherwise. If "
        "this is off, the directory is removed."
    ),
    "config.features.folder_directory.depth": (
        "Folders that belong to no case are listed in the folder directory down to this many "
        "levels."
    ),
    "config.features.parties.enabled": (
        "For each case the scan computer collects the places in the documents that may name "
        "parties, and the date, sender, subject and path of every mail. From them the AI makes the "
        "list of parties in the dossier."
    ),
    "config.features.parties.context_char": (
        "Characters before and after an occurrence that are taken along."
    ),
    "config.features.parties.postal_code_pattern": (
        "Expression for the postal code as the anchor of an occurrence; empty = mail addresses "
        "only. Default: from the language file."
    ),
    "config.features.parties.template": (
        "The list of parties is made from this template; empty = no template, then the list fails. "
        "A relative path is looked for in the work folder, above it and in the user profile; "
        "`{{tag}}` = company tag."
    ),
    "config.features.parties.case_genitive": (
        "Word for the case in the AI job, as it reads after “of the” (default `case`)."
    ),
    "config.features.parties.fields": (
        "The list holds these facts about each party; the role is the first field of the type "
        "values. Default: from the language file."
    ),
    "config.features.facts.appointment_types": "Allowed types of appointments; empty = all.",
    "config.features.facts.roles": "Allowed roles; empty = all.",
    "config.features.facts.document_type": "Allowed document types; empty = all.",
    "config.features.facts.amount_type": "Allowed types of amounts; empty = all.",
    "config.features.facts.single_role": (
        "If the documents name several companies for one of these roles, that counts as a "
        "contradiction."
    ),
    "config.features.facts.own_roles": (
        "Companies in these roles count as your own company and are left out of the list of facts. "
        "Default: from the language file."
    ),
    "config.features.facts.legal_forms": (
        "Words that do not count when comparing company names. Default: from the language file."
    ),
    "config.features.facts.similar": (
        "From this value on, two company names count as the same company."
    ),
    "config.features.facts.without_fingerprint": (
        "If only facts from documents of these types or appointments of these types change, the "
        "dossier is not renewed. Default: from the language file."
    ),
    "config.features.facts.case": (
        "Word for the case in the AI job, as it reads after “of the” (default `case of a company`)."
    ),
    "config.features.facts.reference": (
        "Tells the AI what to record as the reference for each document; empty = no reference. "
        "After a change the AI reads all documents again. That uses a lot of quota."
    ),
    "config.features.facts.hints": (
        "Particularities of your company, such as what an abbreviation means. After a change the "
        "AI reads all documents again. That uses a lot of quota."
    ),
    "config.features.facts.hint_dossier": (
        "How the AI should phrase things and what it should watch for. Applies to dossiers written "
        "after that."
    ),
    "config.features.facts.keywords": (
        "Words that define a case for you, for example “deadline” or “termination”. The program "
        "looks for them in long documents and shows the AI those places. Single words, no "
        "sentences. After a change the AI reads long core documents again and adds to the key "
        "facts. Finished texts in the dossiers stay until you order “fill anew”."
    ),
    "config.features.facts.core_passages_char": (
        "The passages with your keywords have at most this many characters together per core "
        "document, for reading and for writing the dossier; 0 = no passages. More characters use "
        "more quota. After a change the AI reads long core documents again. Finished texts in the "
        "dossiers stay until you order “fill anew”."
    ),
    "config.features.facts.core_passage_before_char": (
        "In core documents the AI also sees this many characters before the keyword. After a "
        "change the AI reads long core documents again. Finished texts in the dossiers stay until "
        "you order “fill anew”."
    ),
    "config.features.facts.core_passage_after_char": (
        "In core documents the AI also sees this many characters after the keyword. Longer "
        "passages show more context, but fewer of them fit in. After a change the AI reads long "
        "core documents again. Finished texts in the dossiers stay until you order “fill anew”."
    ),
    "config.features.facts.passages_char": (
        "The passages with your keywords have at most this many characters together in every other "
        "document; 0 = no passages. More characters use a lot of quota, because this concerns most "
        "documents. A change applies to documents that are read after it."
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
    "config.features.facts.range_words": (
        "Words between the start and the end of a period by which a start without a year is "
        "recognised, as in “15 to 17 March 2026”. Dashes always count; empty = only "
        "dashes. Default: from the language file."
    ),
    "config.features.quote_search.enabled": (
        "For a successor, such as an order, the scan computer searches for the predecessor, such "
        "as the quote, and enters the link in the dossiers. Both case types must be entered for "
        "this."
    ),
    "config.features.quote_search.from": "Case type of the predecessor.",
    "config.features.quote_search.to": "Case type of the successor.",
    "config.features.quote_search.coverage": (
        "This share of the files of the predecessor must also be in the successor (0–1)."
    ),
    "config.features.quote_search.min_rarely": (
        "This many of the shared files must be rare, so that files found in many cases are not "
        "enough on their own; 0 = none needed."
    ),
    "config.features.quote_search.rarely_limit": (
        "If a file is in more than this many cases, it counts as a common file; 0 = all are common "
        "files."
    ),
    "config.features.notices.enabled": (
        "For every request the scan computer writes feedback that the AI at the workstation can "
        "read."
    ),
    "config.features.notices.folder": (
        "The feedback for the workstations is kept here; empty = in the inbox."
    ),
    "config.features.notices.sender": (
        "Sender name of the feedback. Empty = the text in the configured language."
    ),
    "config.features.notices.retain_days": (
        "Feedback is deleted after this many days. What is still waiting stays as long as the "
        "request exists."
    ),
    "config.features.alert.enabled": (
        "Faults of the scan computer go to the recipients by mail. If this is off, no fault "
        "message goes out by mail; the start page shows the faults all the same."
    ),
    "config.features.alert.recipient": (
        "Every fault message goes to all of these mail addresses; empty = no mail."
    ),
    "config.features.alert.halted_starting_at_h": (
        "Report “AI halted” only once the AI has been idle for this many hours at a stretch; 0 = "
        "never."
    ),
    "config.features.alert.ai_from": (
        "Report “AI switched off” (three failed dossiers in a row) immediately."
    ),
    "config.features.alert.quota": "Report “Quota calculator faulty” immediately.",
    "config.features.alert.precheck_starting_at_min": (
        "A failed start check is only reported once it has lasted this many minutes at a stretch; "
        "0 = immediately. This way a restart of the file server stays silent."
    ),
    "config.features.alert.retry_h": (
        "Reminder every this many hours while the fault lasts; 0 = only once."
    ),
    "config.features.alert.all_clear": "Mail “fixed: …” when a reported fault is over.",
    "config.features.alert.smtp.host": (
        "The fault messages go out through this mail server; without it none is sent."
    ),
    "config.features.alert.smtp.port": "Port of the mail server.",
    "config.features.alert.smtp.encryption": (
        "Encryption: ssl (encrypted from the start, usually port 465) or starttls (connect first, "
        "then encrypt, usually port 587)."
    ),
    "config.features.alert.smtp.user": (
        "The scan computer logs in to the mail server with this login name; without it no fault "
        "message is sent. The password is only in the file with passwords."
    ),
    "config.features.alert.smtp.sender": "Sender address of the mails; empty = the login name.",
    "config.features.alert.smtp.deadline_s": (
        "If the mail server does not respond for this many seconds, sending counts as failed and "
        "is repeated later."
    ),
    "config.features.addons": (
        "Only these add-ons run beside the core, the AI connector and the quota calculation; empty "
        "= none."
    ),
    "config.features.addon_paths": (
        "The scan computer also looks for add-ons here (full paths); empty = only the shipped ones."
    ),
    "config.supplement.read.always_ingest": (
        "These terms apply in addition to the company's list “Folders always read one by one”; "
        "duplicates count once."
    ),
    "config.supplement.read.series_folder": (
        "These terms apply in addition to the company's list “Folders with bulk data”; duplicates "
        "count once."
    ),
    "config.supplement.read.never_series_file_word": (
        "These terms apply in addition to the company's list “File name: never a series”; "
        "duplicates count once."
    ),
    "config.supplement.read.series_file_word": (
        "These terms apply in addition to the company's list “File name: series”; duplicates count "
        "once."
    ),
    "config.supplement.read.core_documents": (
        "These terms apply in addition to the company's list “Core documents”; duplicates count "
        "once."
    ),
    "config.supplement.read.protocol_folder": (
        "These terms apply in addition to the company's list “Folders with logs”; duplicates count "
        "once."
    ),
    "config.supplement.read.image_folder": (
        "These terms apply in addition to the company's list “Image folders”; duplicates count "
        "once."
    ),
    "config.supplement.read.own_tasks_extensions": (
        "These terms apply in addition to the company's list “Extensions of own products”; "
        "duplicates count once."
    ),
    "config.supplement.read.mail_extensions": (
        "These terms apply in addition to the company's list “Extensions of mails”; duplicates "
        "count once."
    ),
    "config.supplement.read.ignore_file_names": (
        "These terms apply in addition to the company's list “Files never captured”; duplicates "
        "count once."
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
        "Folders without a number: `omit` (only the reconcile reports them), `as_case` (case with "
        "the whole name) or `general` (to the folders without a case)."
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
        "Rules for folders whose subfolders are the cases (such as one folder per year)."
    ),
    "config.part.collection_folder.pattern": (
        "Recognises the collection folder by the start of its name; the group `year` gives the "
        "year for “From year”."
    ),
    "config.part.collection_folder.depth": (
        "The cases lie this many levels below the collection folder."
    ),
    "config.part.collection_folder.only_known": (
        "Only cases the scan computer already knows are read on its own; others only on request."
    ),
    "config.part.collection_folder.starting_at_year": (
        "Collection folders of earlier years are only read on request; 0 = all years."
    ),
    "config.part.lock.type": "Case type of the volume on which the blocked folder lies.",
    "config.part.lock.rel_path": "Path of the blocked folder from the root of the volume.",
    "config.part.lock.identifier": (
        "Folder identifier of the file system; then the folder stays blocked even after renaming."
    ),
    "config.part.phase.abbreviation": (
        "This abbreviation stands next to the file in the document index."
    ),
    "config.part.phase.words": "Word parts in the path that mark this phase.",
    "config.part.section.title": "Heading of the section on the project page.",
    "config.part.section.source": (
        "ai = written by the AI, facts = filled by the AI from the facts of the documents, script "
        "= filled by the program, fixed = fixed text."
    ),
    "config.part.section.snippet": (
        "For origin ai and facts: the parts of the dossier that make up the section. A new part is "
        "filled in later in finished dossiers."
    ),
    "config.part.section.script": "For origin script: inventory, further or edit.",
    "config.part.section.text": "For origin fixed: this text stands in the section.",
    "config.part.section.links": "The links of the dossier go below this section (exactly one).",
    "config.part.snippet.part": (
        "File name for this part of the dossier, without extension; letters, digits, _ and - are "
        "allowed."
    ),
    "config.part.snippet.instruction": (
        "One or two sentences to the AI on what belongs in this part of the dossier."
    ),
    "config.part.snippet.update": "Rewrite on updates; off = only at the initial fill.",
    "config.part.snippet.fields": (
        "Fields of this part of the dossier. If a field is added or renamed in the admin interface "
        "or with vbkb set, the AI writes the part anew in all finished dossiers. This uses AI "
        "quota."
    ),
    "config.part.field.name": "Name of the field.",
    "config.part.field.type": (
        "text, texts, date, period, value, values, case or entries; in the header of the dossier "
        "only text, value or date."
    ),
    "config.part.field.value_list": (
        "For the types value and values: name of the value list with the allowed terms."
    ),
    "config.part.field.instruction": "Instruction to the AI for this field.",
    "config.part.field.caption": (
        "Heading of the field on the page; empty = none. The AI gets it too, to understand the "
        "field."
    ),
    "config.part.field.header": "The field also appears in the header of the dossier.",
    "config.part.field.subfields": "For the type entries: the fields per entry.",
    "config.part.value_list.name": "Name of the value list that fields refer to.",
    "config.part.value_list.values": "Allowed terms; any other makes the AI session fail.",
    "config.part.required_facts.type": "Case type for which these facts are required.",
    "config.part.required_facts.facts": "Terms that must appear in the key facts.",
    "config.part.list_column.field": "Header field of the dossier that the column shows.",
    "config.part.list_column.title": "Heading of the column in the web list.",
    "config.part.list_column.filter": "Column with a checkbox filter; at most one.",
    "config.part.refill.part": (
        "File name of the snippet without its ending, or header for the header of the dossier."
    ),
    "config.part.refill.mark": ("Any text, for example date and time; a new text is a new order."),
    # --- Admin interface: pages, sections, names, units ----------------------------------------
    # Groups
    "admin.group.operation": "Operation",
    "admin.group.reading": "Reading",
    "admin.group.dossiers": "Dossiers",
    "admin.group.on_the_road": "On the road",
    "admin.group.support": "Support",
    "admin.group.system": "System",
    # Page times
    "admin.page.times.title": "Operating times",
    "admin.page.times.intro": (
        "The scan computer does two kinds of work: small tasks such as requests and new documents "
        "are done at any hour. Heavy work such as writing the dossiers is kept for quiet hours. "
        "Here you set when that is and whether the computer may sleep in between."
    ),
    "admin.section.times.mode.title": "Operating mode",
    "admin.section.times.mode.text": (
        "The most important decision on this page. What the times further down do depends on it."
    ),
    "admin.section.times.week.title": "What the week looks like",
    "admin.section.times.week.text": (
        "The quiet window, the hours for archived cases and, in energy saving mode, the wake times "
        "that follow from the settings."
    ),
    "admin.section.times.quiet_window.title": "Quiet window",
    "admin.section.times.quiet_window.text": (
        "The quiet hours, mostly at night and at the weekend. In continuous operation the heavy "
        "work runs then: the full pass over the file server and the writing of the dossiers. In "
        "energy saving mode the computer works as soon as it is awake; there the quiet window only "
        "sets when it is woken at night, and only if archived cases have no hours of their own."
    ),
    "admin.label.times.quiet_window_start": "Starts at",
    "admin.unit.times.quiet_window_start": "o’clock",
    "admin.label.times.quiet_window_end": "Ends at",
    "admin.unit.times.quiet_window_end": "o’clock",
    "admin.label.times.rest_days": "All day on these days",
    "admin.label.times.holiday": "Additional holidays",
    "admin.section.times.archive_hours.title": "Hours for archived cases",
    "admin.section.times.archive_hours.text": (
        "Archived cases are dormant cases in which nothing has changed for some time. The AI "
        "writes dossiers for them too, but with lower priority. Here you give it hours of its "
        "own for them. If start and end are the same, there are no such hours and the quiet "
        "window applies."
    ),
    "admin.label.times.legacy_window_start": "Starts at",
    "admin.unit.times.legacy_window_start": "o’clock",
    "admin.label.times.legacy_window_end": "Ends at",
    "admin.unit.times.legacy_window_end": "o’clock",
    "admin.label.times.legacy_rest_days": "Free days on which they apply around the clock",
    "admin.section.times.tick.title": "Intervals",
    "admin.section.times.tick.text": (
        "How often the scan computer checks whether there is something to do. Shorter intervals "
        "mean a faster reaction, but more access to the file server."
    ),
    "admin.label.times.tick_s": "Interval between two rounds",
    "admin.unit.times.tick_s": "seconds",
    "admin.label.times.daemon_s": "Interval for the services of the add-ons",
    "admin.unit.times.daemon_s": "seconds",
    "admin.label.times.daemon_stuck_min": "Service counts as stuck after",
    "admin.unit.times.daemon_stuck_min": "minutes",
    # Page waking
    "admin.page.waking.title": "Waking and sleeping",
    "admin.page.waking.intro": (
        "In energy saving mode the computer sleeps and wakes up on a fixed plan. After each waking "
        "it looks for new documents and requests, works through what is due and may then go back "
        "to sleep. While it sleeps, requests from staff wait too."
    ),
    "admin.section.waking.plan.title": "What the week looks like",
    "admin.section.waking.plan.text": (
        "When the computer is woken, as it follows from the times on this page and the operating "
        "times. It is only woken in energy saving mode. You choose that mode with the operating "
        "times, under “Operating mode”."
    ),
    "admin.section.waking.day.title": "During the day",
    "admin.section.waking.day.text": (
        "The shorter the interval, the sooner requests from staff are done and the more often the "
        "computer runs. It is woken from the first hour on, at the interval set."
    ),
    "admin.label.times.wake_window_start": "First waking at",
    "admin.unit.times.wake_window_start": "o’clock",
    "admin.label.times.wake_window_end": "No more waking from",
    "admin.unit.times.wake_window_end": "o’clock",
    "admin.label.times.wake_every_h": "On working days every",
    "admin.unit.times.wake_every_h": "hours",
    "admin.label.times.wake_free_day_every_h": "On free days every",
    "admin.unit.times.wake_free_day_every_h": "hours",
    "admin.section.waking.night.title": "At night",
    "admin.section.waking.night.text": (
        "At night it is about the heavy work and the archived cases. Night means the hours for "
        "archived cases or, without such hours, the quiet window."
    ),
    "admin.label.times.wake_night_every_h": "At night every",
    "admin.unit.times.wake_night_every_h": "hours",
    "admin.section.waking.sleep.title": "Going to sleep",
    "admin.section.waking.sleep.text": (
        "The operating system puts the computer to sleep, not this program. In energy saving mode "
        "the program only keeps it awake while there is work. Here you add some time after the "
        "work of an add-on, for example so that a follow-up question to the AI does not wait until "
        "the next waking. Without such add-ons the value changes nothing."
    ),
    "admin.label.times.afterglow_min": "Stay awake after the work of an add-on for",
    "admin.unit.times.afterglow_min": "minutes",
    # Page ai
    "admin.page.ai.title": "AI connector",
    "admin.page.ai.intro": (
        "The AI reads the documents and writes the dossiers from them. Here you choose which AI "
        "does this and how thoroughly it works. How much it may use is set under Quota."
    ),
    "admin.section.ai.connector.title": "Connector",
    "admin.section.ai.connector.text": (
        "The program through which the scan computer reaches the AI. Without AI it keeps reading "
        "and the search works, but no written dossiers are created."
    ),
    "admin.label.ai.connector": "AI connector",
    "admin.section.ai.sessions.title": "Sessions",
    "admin.section.ai.sessions.text": (
        "The AI works in single sessions, for example one per dossier. Here are the limits for a "
        "session and whether it prepares, on its own, dormant cases that have no written dossier "
        "yet."
    ),
    "admin.label.ai.legacy_prepare": "Prepare dormant cases without a dossier on its own",
    "admin.label.ai.legacy_prepare_from": "Of these only cases with files from",
    "admin.label.ai.deadline_s": "Time limit per session",
    "admin.unit.ai.deadline_s": "seconds",
    "admin.label.ai.core_document_max_kb": "Excerpts of the core documents per session",
    "admin.unit.ai.core_document_max_kb": "KB",
    "admin.label.ai.new_check_min": "Ask again after a refusal in",
    "admin.unit.ai.new_check_min": "minutes",
    "admin.label.ai.skill_initial_fill": "Skill for the initial fill",
    "admin.label.ai.skill_refresh": "Skill for the update",
    # Page quota
    "admin.page.quota.title": "Quota",
    "admin.page.quota.intro": (
        "The AI is not available without limit: depending on the provider there are fixed "
        "limits, or every session costs money. Here you set how much of it the scan computer "
        "takes. Requests from staff always come first, then active cases, archived cases last."
    ),
    "admin.section.quota.calculator.title": "Calculation",
    "admin.section.quota.calculator.text": (
        "What decides whether an AI session may start now. Which calculation fits depends on how "
        "your provider charges."
    ),
    "admin.label.ai.quota": "Calculation",
    # Page faults
    "admin.page.faults.title": "Fault alerts",
    "admin.page.faults.intro": (
        "The scan computer monitors itself: whether it reaches the file server, whether the AI "
        "works, whether something is stuck. The start page always shows this. Here you set who "
        "also gets a mail, and when."
    ),
    "admin.section.faults.mail.title": "Fault alert by mail",
    "admin.section.faults.mail.text": (
        "Without a recipient no mail goes out. Enter someone who can also take care of it."
    ),
    "admin.label.features.alert.enabled": "Report faults by mail",
    "admin.label.features.alert.recipient": "Recipients",
    "admin.section.faults.reported.title": "What is reported",
    "admin.section.faults.reported.text": (
        "Short dropouts often resolve themselves. With the waiting times you make sure that not "
        "each of them causes a mail. Some things are always reported at once, for example when the "
        "AI is logged out or encryption is suspected."
    ),
    "admin.label.features.alert.ai_from": "AI switched off after three failed dossiers",
    "admin.label.features.alert.quota": "Quota calculator faulty",
    "admin.label.features.alert.all_clear": "All-clear when resolved",
    "admin.label.features.alert.halted_starting_at_h": "Report AI halted after",
    "admin.unit.features.alert.halted_starting_at_h": "hours",
    "admin.label.features.alert.precheck_starting_at_min": "Report failed start check after",
    "admin.unit.features.alert.precheck_starting_at_min": "minutes",
    "admin.label.features.alert.retry_h": "Remind every",
    "admin.unit.features.alert.retry_h": "hours",
    "admin.section.faults.mail_server.title": "Mail server",
    "admin.section.faults.mail_server.text": (
        "The mailbox the fault alerts are sent from. It serves only this purpose."
    ),
    "admin.label.features.alert.smtp.host": "Server",
    "admin.label.features.alert.smtp.port": "Port",
    "admin.label.features.alert.smtp.encryption": "Encryption",
    "admin.label.features.alert.smtp.user": "User name",
    "admin.label.features.alert.smtp.sender": "Sender",
    "admin.label.features.alert.smtp.deadline_s": "Time limit per dispatch",
    "admin.unit.features.alert.smtp.deadline_s": "seconds",
    "admin.secret.stoermeldung_smtp_pass": "Password",
    "admin.section.faults.encryption.title": "Suspected encryption (ransomware)",
    "admin.section.faults.encryption.text": (
        "Ransomware makes files unreadable. If unusually many read attempts fail, the scan "
        "computer raises the alarm at once. This is only a hint and does not replace virus "
        "protection: files that get an unknown extension when they are encrypted are not noticed "
        "here. A low value warns earlier, one that is too low also warns about a few broken files."
    ),
    "admin.label.suspicion.last": "Checks the last",
    "admin.unit.suspicion.last": "read attempts",
    "admin.label.suspicion.share_percent": "Alarm if more have failed than",
    "admin.unit.suspicion.share_percent": "%",
    # Page sources
    "admin.page.sources.title": "Data sources",
    "admin.page.sources.intro": (
        "Here you tell the scan computer where your documents are and how it recognises a case. "
        "Without a source it reads nothing. It changes nothing in the originals on the file "
        "server."
    ),
    "admin.section.sources.case_types.title": "Case types",
    "admin.section.sources.case_types.text": (
        "A case type is, for example, “Project” or “Quote”. For each one this says how the "
        "folder of a case is recognised, mostly by a number at the start of its name, and where "
        "in the memory its dossier is."
    ),
    "admin.label.storage.sources": "Sources",
    "admin.label.storage.sources.type": "Case type",
    "admin.label.storage.sources.dossier_folder": "Folder of the dossiers",
    "admin.label.storage.sources.page": "Web page",
    "admin.label.storage.sources.icon": "Icon",
    "admin.label.storage.sources.number_pattern": "Search pattern of the number",
    "admin.label.storage.sources.name_underscores": "Underscores as spaces",
    "admin.label.storage.sources.key_prefix": "Prefix",
    "admin.label.storage.sources.order": "Order",
    "admin.label.storage.sources.without_number": "Folders without a number",
    "admin.label.storage.sources.only_text": "Text only, no dossier",
    "admin.label.storage.sources.exclude": "Excluded folders",
    "admin.label.storage.sources.collection_folder": "Collection folders",
    "admin.label.storage.sources.collection_folder.pattern": "Search pattern of the name",
    "admin.label.storage.sources.collection_folder.depth": "Levels down to the case",
    "admin.label.storage.sources.collection_folder.only_known": "Known cases only",
    "admin.label.storage.sources.collection_folder.starting_at_year": "From year",
    "admin.section.sources.volumes.title": "Volumes on this computer",
    "admin.section.sources.volumes.text": (
        "Connects each case type with the folder where this computer finds it. If the file server "
        "moves, the path is changed here. Bring the blocklist up to date before that: folders that "
        "were renamed or moved since they were blocked, or that are entered only with their "
        "identifier, are not recognised by the scan computer at the new place, and it would read "
        "them."
    ),
    "admin.label.machine.volumes": "Volumes",
    "admin.label.machine.volumes.type": "Case type",
    "admin.label.machine.volumes.path": "Path",
    "admin.label.machine.volumes.name": "Name",
    "admin.section.sources.blocklist.title": "Blocklist",
    "admin.section.sources.blocklist.text": (
        "For everything that does not belong in the company memory, such as personnel files. "
        "What is in a blocked folder is never read."
    ),
    "admin.label.storage.blocklist": "Blocked folders",
    "admin.label.storage.blocklist.type": "Case type",
    "admin.label.storage.blocklist.rel_path": "Folder",
    "admin.label.storage.blocklist.identifier": "Folder identifier",
    "admin.section.sources.structure.title": "Structure check",
    "admin.section.sources.structure.text": (
        "The structure check uses the folder names to see whether your filing fits the data "
        "sources. A word only counts as a whole word; with * at the end the beginning of a word "
        "counts too: “archive*” also matches “archived”. If you want, the check repeats itself at "
        "an interval of days; by hand it always runs."
    ),
    "admin.label.structure.office_words": "Office folders",
    "admin.label.structure.template_words": "Template folders",
    "admin.label.structure.check_enabled": "Check regularly",
    "admin.label.structure.check_every_days": "Repeat after",
    "admin.unit.structure.check_every_days": "days",
    # Page reading
    "admin.page.reading.title": "Reading",
    "admin.page.reading.intro": (
        "When reading, the scan computer goes through every file of a case, extracts the text "
        "and sorts: what is important, what is bulk? Here you adapt this to the habits of your "
        "company."
    ),
    "admin.section.reading.ocr.title": "Text recognition",
    "admin.section.reading.ocr.text": (
        "Scanned pages are only images. Text recognition turns them into readable text. More "
        "pages per scan means more thorough, but slower."
    ),
    "admin.label.read.ocr_language": "Languages",
    "admin.label.read.ocr_pages": "Pages per scan",
    "admin.unit.read.ocr_pages": "pages",
    "admin.label.read.deadline_page_s": "Time limit per scanned page",
    "admin.unit.read.deadline_page_s": "seconds",
    "admin.label.read.ocr_max_edge_inch": "Skip as a plan if an edge is longer than",
    "admin.unit.read.ocr_max_edge_inch": "inches",
    "admin.label.read.scan_threshold_char": "Counts as a scan below",
    "admin.unit.read.scan_threshold_char": "characters per page",
    "admin.section.reading.word_lists.title": "Word lists of the company",
    "admin.section.reading.word_lists.text": (
        "Every company names its folders and files differently. With these words the scan computer "
        "learns your names, for example which documents are the most important ones of a case. The "
        "company maintains the first column. The calibration fills the second: the AI looks at an "
        "example case and suggests words. It does not do this for the extensions and the files "
        "never captured."
    ),
    "admin.row.reading.word_lists.always_ingest": "Folders always read one by one",
    "admin.row.reading.word_lists.series_folder": "Folders with bulk data",
    "admin.row.reading.word_lists.never_series_file_word": "File name: never a series",
    "admin.row.reading.word_lists.series_file_word": "File name: series",
    "admin.row.reading.word_lists.core_documents": "Core documents",
    "admin.row.reading.word_lists.protocol_folder": "Folders with logs",
    "admin.row.reading.word_lists.image_folder": "Image folders",
    "admin.row.reading.word_lists.own_tasks_extensions": "Extensions of own products",
    "admin.row.reading.word_lists.mail_extensions": "Extensions of mails",
    "admin.row.reading.word_lists.ignore_file_names": "Files never captured",
    "admin.column.reading.word_lists.read": "Company",
    "admin.column.reading.word_lists.supplement": "Added by the calibration",
    "admin.column.reading.word_lists.example": "Examples for the AI",
    "admin.section.reading.own_products.title": "Own products",
    "admin.section.reading.own_products.text": (
        "Documents your company writes itself. They are left out of the search for parties, "
        "otherwise your own company would turn up everywhere."
    ),
    "admin.label.read.own_tasks_folder": "Folder name begins with",
    "admin.label.read.own_tasks_files": "File name begins with",
    "admin.label.read.phases": "Phases in the document index",
    "admin.label.read.phases.abbreviation": "Abbreviation",
    "admin.label.read.phases.words": "Words",
    "admin.section.reading.series.title": "Series",
    "admin.section.reading.series.text": (
        "Nobody needs to see a hundred identical measurement logs one by one in the dossier. From "
        "the number set, the scan computer groups files of the same kind into a series. They "
        "are still all read, except photos and other file types it cannot read any text from."
    ),
    "admin.label.read.series_enabled": "Recognise series",
    "admin.label.read.threshold_series": "Series from",
    "admin.unit.read.threshold_series": "files",
    "admin.label.read.threshold_series_folder": "In a series folder already from",
    "admin.unit.read.threshold_series_folder": "files",
    "admin.label.read.series_sample": "Sample per series",
    "admin.unit.read.series_sample": "files",
    "admin.label.read.series_similar": "Minimum similarity",
    "admin.unit.read.series_similar": "(0 to 1)",
    "admin.label.read.series_outlier_share": (
        "Single file counts as an outlier if the share of series is above"
    ),
    "admin.unit.read.series_outlier_share": "(0 to 1)",
    "admin.section.reading.limits.title": "Limits",
    "admin.section.reading.limits.text": (
        "Protects against single huge or broken files that would otherwise hold everything up. The "
        "last two values only shorten what the document index shows. Normally nothing needs "
        "changing here."
    ),
    "admin.label.read.text_max_char": "Text per document up to",
    "admin.unit.read.text_max_char": "characters",
    "admin.label.read.xlsx_max_lines": "Spreadsheets up to",
    "admin.unit.read.xlsx_max_lines": "rows",
    "admin.label.read.plain_text_max_bytes": "Of plain text files at most",
    "admin.unit.read.plain_text_max_bytes": "bytes",
    "admin.label.read.deadline_text_s": "Time limit per PDF extract",
    "admin.unit.read.deadline_text_s": "seconds",
    "admin.label.read.deadline_soffice_s": "Time limit per old Word file",
    "admin.unit.read.deadline_soffice_s": "seconds",
    "admin.label.read.index_group_starting_at": "Group in the document index from",
    "admin.unit.read.index_group_starting_at": "files",
    "admin.label.read.index_group_names": "Names per group",
    "admin.unit.read.index_group_names": "items",
    # Page packed_files
    "admin.page.packed_files.title": "Packed files and directories",
    "admin.page.packed_files.intro": (
        "Here you set whether the scan computer also reads what is inside packed files, and which "
        "directories and lists it creates in addition."
    ),
    "admin.section.packed_files.packed_files.title": "Packed files",
    "admin.section.packed_files.packed_files.text": (
        "Some things are inside ZIP files or mail attachments. If this is on, the scan computer "
        "reads their content too."
    ),
    "admin.label.features.archives.enabled": "Look into ZIP, RAR, 7z and mail attachments",
    "admin.label.features.archives.depth": "Nested up to",
    "admin.unit.features.archives.depth": "levels",
    "admin.label.features.archives.deadline_s": "Time limit per packed file",
    "admin.unit.features.archives.deadline_s": "seconds",
    "admin.section.packed_files.folder_directory.title": "Folder directory",
    "admin.section.packed_files.folder_directory.text": (
        "A list of the folders on the file server, down to the single case; blocked folders are "
        "missing from it. If the AI at the workstation does not find a case in the normal way, it "
        "continues searching there."
    ),
    "admin.label.features.folder_directory.enabled": (
        "Write a directory of the folders with every full pass"
    ),
    "admin.label.features.folder_directory.depth": "Depth of folders not assigned to a case",
    "admin.unit.features.folder_directory.depth": "levels",
    "admin.section.packed_files.sidecar.title": "List of logs and images",
    "admin.section.packed_files.sidecar.text": (
        "There are often too many logs and photos to name each one in the dossier. If you wish, "
        "every case gets a separate list for them, with names only and without content."
    ),
    "admin.label.features.sidecar.enabled": "Create a list per case",
    "admin.label.features.sidecar.file_name": "File name",
    "admin.label.features.sidecar.title": "Heading",
    "admin.label.features.sidecar.name_logs": "Heading for logs",
    "admin.label.features.sidecar.name_images": "Heading for images",
    "admin.label.features.sidecar.group_folder": "Group in the folder",
    "admin.label.features.sidecar.identifier_pattern": "Search pattern of the identifier",
    "admin.label.features.sidecar.name_identifier": "Word for files without an identifier",
    # Page dossier
    "admin.page.dossier.title": "Dossier",
    "admin.page.dossier.intro": (
        "For every case the AI writes a dossier. The project page that your staff read is made "
        "from it. Here you set what it contains and how it is found."
    ),
    "admin.section.dossier.page.title": "Project page",
    "admin.section.dossier.page.text": (
        "The sections appear on the project page in this order. The AI writes some of them, the "
        "program fills the others."
    ),
    "admin.label.dossier.page": "Sections of the page",
    "admin.label.dossier.page.title": "Heading",
    "admin.label.dossier.page.source": "Origin",
    "admin.label.dossier.page.snippet": "Content from the AI",
    "admin.label.dossier.page.snippet.part": "File name",
    "admin.label.dossier.page.snippet.instruction": "Instruction to the AI",
    "admin.label.dossier.page.snippet.update": "Rewrite on updates",
    "admin.label.dossier.page.snippet.fields": "Fields",
    "admin.label.dossier.page.snippet.fields.name": "Name",
    "admin.label.dossier.page.snippet.fields.type": "Type",
    "admin.label.dossier.page.snippet.fields.value_list": "Value list",
    "admin.label.dossier.page.snippet.fields.instruction": "Instruction to the AI",
    "admin.label.dossier.page.snippet.fields.caption": "Caption",
    "admin.label.dossier.page.snippet.fields.header": "Also in the header of the dossier",
    "admin.label.dossier.page.snippet.fields.subfields": "Subfields",
    "admin.label.dossier.page.script": "Program block",
    "admin.label.dossier.page.text": "Fixed text",
    "admin.label.dossier.page.links": "Links below",
    "admin.label.dossier.list_columns": "Additional columns in the lists",
    "admin.label.dossier.list_columns.field": "Header field",
    "admin.label.dossier.list_columns.title": "Heading",
    "admin.label.dossier.list_columns.filter": "With filter",
    "admin.section.dossier.header.title": "Head of the dossier",
    "admin.section.dossier.header.text": (
        "Fixed facts that every dossier should have, such as contact person or order total. If "
        "they are also a column in the lists, cases can be sorted by them and filtered by one of "
        "the columns. A value list allows only certain terms, so that not every dossier calls it "
        "something else."
    ),
    "admin.label.dossier.header_fields": "Header fields",
    "admin.label.dossier.header_fields.name": "Name",
    "admin.label.dossier.header_fields.type": "Type",
    "admin.label.dossier.header_fields.value_list": "Value list",
    "admin.label.dossier.header_fields.instruction": "Instruction to the AI",
    "admin.label.dossier.header_fields.caption": "Caption",
    "admin.label.dossier.header_fields.header": "Also in the header of the dossier",
    "admin.label.dossier.header_fields.subfields": "Subfields",
    "admin.label.dossier.value_lists": "Value lists",
    "admin.label.dossier.value_lists.name": "Name",
    "admin.label.dossier.value_lists.values": "Terms",
    "admin.label.dossier.required_facts": "Required facts per case type",
    "admin.label.dossier.required_facts.type": "Case type",
    "admin.label.dossier.required_facts.facts": "Facts",
    "admin.label.dossier.tags": "Tags",
    "admin.section.dossier.misc.title": "Misc field",
    "admin.section.dossier.misc.text": (
        "An additional field in every part of the dossier that the AI fills, meant for important "
        "things that fit in no other field."
    ),
    "admin.label.dossier.misc_caption": "Caption",
    "admin.label.dossier.misc": "Field name",
    "admin.section.dossier.start_page.title": "Overview for staff",
    "admin.section.dossier.start_page.text": (
        "What the overview for staff shows. Be careful with the first value: it also decides "
        "which case counts as active. The AI works on active cases before the archived ones."
    ),
    "admin.label.times.active_days": "Case counts as active after a change in the last",
    "admin.unit.times.active_days": "days",
    "admin.label.times.overview_days": "Activity log shows",
    "admin.unit.times.overview_days": "days",
    "admin.label.times.incident_days": "Resolved items stay green for",
    "admin.unit.times.incident_days": "days",
    "admin.section.dossier.technical.title": "Technical",
    "admin.section.dossier.technical.text": (
        "Names that other parts rely on. Only change them together with your support."
    ),
    "admin.label.dossier.web_folder": "Folder of the web pages",
    "admin.label.dossier.field_type": "Header field of the case type",
    "admin.label.dossier.findings_filter": "Which contradictions are shown",
    "admin.label.dossier.refill": "Fill anew",
    "admin.label.dossier.refill.part": "Part of the dossier",
    "admin.label.dossier.refill.mark": "Mark",
    "admin.section.dossier.terms.title": "Allowed terms",
    "admin.section.dossier.terms.text": (
        "Without guidance the AI chooses its own terms, and the same thing is called “customer” in "
        "one place and “client” in another. With a list it uses only those terms. If one of the "
        "first four lists stays empty, everything is allowed there."
    ),
    "admin.label.features.facts.appointment_types": "Types of appointments",
    "admin.label.features.facts.document_type": "Document types",
    "admin.label.features.facts.amount_type": "Types of amounts",
    "admin.label.features.facts.roles": "Roles",
    "admin.label.features.facts.single_role": "Roles with only one company",
    "admin.label.features.facts.own_roles": "Roles of your own company",
    "admin.section.dossier.hints.title": "What matters to your company",
    "admin.section.dossier.hints.text": (
        "Here you say what matters in your documents. Below each field it says what a change sets "
        "off."
    ),
    "admin.label.features.facts.keywords": "Keywords",
    "admin.label.features.facts.hints": "Hints for reading the documents",
    "admin.label.features.facts.hint_dossier": "Hints for writing the dossier",
    "admin.label.features.facts.reference": "Reference per document",
    "admin.label.features.facts.core_passages_char": "Core documents: room for passages",
    "admin.unit.features.facts.core_passages_char": "characters",
    "admin.label.features.facts.core_passage_before_char": "Core documents: text before the word",
    "admin.unit.features.facts.core_passage_before_char": "characters",
    "admin.label.features.facts.core_passage_after_char": "Core documents: text after the word",
    "admin.unit.features.facts.core_passage_after_char": "characters",
    "admin.label.features.facts.passages_char": "Other documents: room for passages",
    "admin.unit.features.facts.passages_char": "characters",
    "admin.section.dossier.parties.title": "List of parties",
    "admin.section.dossier.parties.text": (
        "A list of its own per project, independent of the sections of the project page. The "
        "program looks for places in the text, the AI turns them into entries."
    ),
    "admin.label.features.parties.enabled": "Collect places that may name parties",
    "admin.label.features.parties.fields": "Fields per party",
    "admin.label.features.parties.fields.name": "Name",
    "admin.label.features.parties.fields.type": "Type",
    "admin.label.features.parties.fields.value_list": "Value list",
    "admin.label.features.parties.fields.instruction": "Instruction to the AI",
    "admin.label.features.parties.fields.caption": "Caption",
    "admin.label.features.parties.fields.header": "Also in the header of the dossier",
    "admin.label.features.parties.fields.subfields": "Subfields",
    "admin.label.features.parties.template": "Template of the list of parties",
    "admin.label.features.parties.context_char": "Text around a place found",
    "admin.unit.features.parties.context_char": "characters",
    "admin.label.features.parties.postal_code_pattern": "Search pattern of the postal code",
    "admin.label.features.parties.case_genitive": "Word for the case",
    "admin.section.dossier.predecessor.title": "Find the predecessor",
    "admin.section.dossier.predecessor.text": (
        "A quote often becomes an order with a number of its own. The scan computer recognises "
        "this by shared files and links one to the other."
    ),
    "admin.label.features.quote_search.enabled": "Search for the predecessor",
    "admin.label.features.quote_search.from": "Type of the predecessor",
    "admin.label.features.quote_search.to": "Type of the successor",
    "admin.label.features.quote_search.coverage": "Shared files at least",
    "admin.unit.features.quote_search.coverage": "(0 to 1)",
    "admin.label.features.quote_search.min_rarely": "Rare shared files at least",
    "admin.unit.features.quote_search.min_rarely": "items",
    "admin.label.features.quote_search.rarely_limit": "A file counts as rare in at most",
    "admin.unit.features.quote_search.rarely_limit": "cases",
    "admin.section.dossier.recognition.title": "Comparing and looking up",
    "admin.section.dossier.recognition.text": (
        "When two company names count as the same, where a missing total is looked up again and "
        "what does not renew a dossier."
    ),
    "admin.section.dossier.patterns.title": "Search patterns",
    "admin.section.dossier.patterns.text": (
        "With these the program itself searches the text, without AI. Each pattern says what it is "
        "for. You can try out date, postal code and email address on a text of your own. The "
        "fields of the snippets have no patterns of their own: the AI fills them as instructed."
    ),
    "admin.section.dossier.lists.title": "Value lists",
    "admin.section.dossier.lists.text": (
        "Fixed terms the AI chooses from. Only then is the same word used everywhere, and only "
        "then can it be searched for reliably."
    ),
    "admin.label.features.facts.total_from": "Look up the total for",
    "admin.label.features.facts.legal_forms": "Legal forms ignored when comparing",
    "admin.label.features.facts.similar": "Same company from similarity",
    "admin.unit.features.facts.similar": "(0 to 1)",
    "admin.label.features.facts.without_fingerprint": (
        "Document and appointment types that do not cause a renewal of the dossier"
    ),
    "admin.label.features.facts.case": "Word for the case",
    "admin.label.features.facts.months": "Month names",
    "admin.label.features.facts.date_patterns": "Date forms",
    "admin.label.features.facts.range_words": "Words for periods",
    # Page notices
    "admin.page.notices.title": "Feedback on requests",
    "admin.page.notices.intro": (
        "The scan computer can report back to the workstation what has become of a request, for "
        "example that a case has been read as requested. When staff ask their AI about it, it "
        "reads this feedback."
    ),
    "admin.section.notices.window.title": "Feedback on requests",
    "admin.section.notices.window.text": (
        "If this is off, there is no feedback. The workstation then does not show why a request "
        "has failed."
    ),
    "admin.label.features.notices.enabled": "Write feedback",
    "admin.label.features.notices.sender": "Sender name",
    "admin.label.features.notices.retain_days": "Results stay for",
    "admin.unit.features.notices.retain_days": "days",
    "admin.label.features.notices.folder": "Folder",
    # Page company
    "admin.page.company.title": "Company and language",
    "admin.page.company.intro": (
        "Basic facts that appear in many places: in the dossiers, on the web pages and in the jobs "
        "to the AI."
    ),
    "admin.section.company.company.title": "Company",
    "admin.section.company.company.text": (
        "The company name tells the AI who “we” are, so that it does not take your own "
        "letterhead for the client. Name, tag and language are set once during setup."
    ),
    "admin.label.company.name": "Company name",
    "admin.label.company.page_title": "Heading of the start page",
    "admin.label.company.tag": "Company tag",
    "admin.label.language": "Language",
    # Page machine
    "admin.page.machine.title": "Computer and folders",
    "admin.page.machine.intro": (
        "Where the scan computer stores its data and which helper programs it uses. This is set "
        "during setup and rarely changes afterwards."
    ),
    "admin.section.machine.locations.title": "Storage locations",
    "admin.section.machine.locations.text": (
        "Three locations without which nothing runs: the memory with the dossiers, the work "
        "folder for intermediate data and the ledger. A wrong path brings everything to a stop, "
        "so only the setup changes them."
    ),
    "admin.label.machine.memory": "Memory",
    "admin.label.machine.work_dir": "Work folder",
    "admin.label.machine.log_folder": "Ledger and logs",
    "admin.section.machine.more_locations.title": "Further locations",
    "admin.section.machine.more_locations.text": (
        "If the fields stay empty, the scan computer uses its usual locations. Only the file "
        "with the passwords needs an entry of its own."
    ),
    "admin.label.machine.exchange": "Inbox",
    "admin.label.machine.secrets_file": "File with passwords",
    "admin.label.machine.log_archive": "Old logs",
    "admin.label.machine.log_max_mb": "Start a new log from",
    "admin.unit.machine.log_max_mb": "MB",
    "admin.section.machine.performance.title": "Performance",
    "admin.section.machine.performance.text": (
        "Reading several files at the same time is faster, but puts load on the computer. Limit "
        "it if someone else works on the same computer."
    ),
    "admin.label.machine.worker": "Parallel readers when reading",
    "admin.unit.machine.worker": "(0 = all cores)",
    "admin.section.machine.programs.title": "Helper programs",
    "admin.section.machine.programs.text": (
        "Programs that get text out of scans, PDFs and old Word files and open packed files such "
        "as RAR and 7z. If one is missing, those files stay unread."
    ),
    "admin.label.machine.tesseract": "Text recognition",
    "admin.label.machine.tessdata": "Language data of the text recognition",
    "admin.label.machine.pdftotext": "Text from PDFs",
    "admin.label.machine.soffice": "Old Word files",
    "admin.label.machine.tar": "Open packed files",
    "admin.section.machine.reconcile.title": "Night reconcile",
    "admin.section.machine.reconcile.text": (
        "Every night the scan computer compares whether file server and dossiers still match, "
        "and writes a report on it."
    ),
    "admin.label.reconcile.report_keep": "Reports to keep",
    "admin.unit.reconcile.report_keep": "items",
    "admin.label.reconcile.old_starting_at_days": "Collapse findings after",
    "admin.unit.reconcile.old_starting_at_days": "days",
    "admin.section.machine.permissions.title": "Permissions check",
    "admin.section.machine.permissions.text": (
        "The scan computer compares who may open the folders and the memories of the areas, and "
        "reports differences. It changes no permissions. By hand the check always runs; for it to "
        "run regularly, switching it on in one area is enough."
    ),
    "admin.label.permissions.check_enabled": "Check regularly",
    "admin.label.permissions.check_every_days": "Repeat after",
    "admin.unit.permissions.check_every_days": "days",
    "admin.section.machine.admin.title": "Administration",
    "admin.section.machine.admin.text": (
        "This interface only runs while it is needed. If nobody uses it any more, it closes "
        "after the time set."
    ),
    "admin.label.machine.admin_idle_min": "Administration closes after",
    "admin.unit.machine.admin_idle_min": "minutes",
    # Page modules
    "admin.page.modules.title": "Add-ons",
    "admin.page.modules.intro": (
        "The core reads documents and writes dossiers. Additional tasks are done by add-ons that "
        "you switch on and off one by one. If an add-on is off, the rest keeps running unchanged."
    ),
    "admin.section.modules.modules.title": "Add-ons",
    "admin.section.modules.modules.text": "What is switched on beyond the core.",
    "admin.label.features.addons": "Add-ons switched on",
    "admin.section.modules.folders.title": "Further folders with add-ons",
    "admin.section.modules.folders.text": "For add-ons that are not shipped with the program.",
    "admin.label.features.addon_paths": "Folders",
    # Page backups
    "admin.page.backups.title": "Backups",
    "admin.page.backups.intro": (
        "Here you keep the present state of the settings and bring back an earlier one. With a "
        "comment you still know later why you changed something."
    ),
    "admin.section.backups.backups.title": "Back up the settings",
    "admin.section.backups.backups.text": (
        "A backup is a copy of the file with the settings. If that builds on a second file in the "
        "same folder, this one is included too. Other files, passwords, dossiers and documents are "
        "not part of it; they also stay as they are when a backup is restored."
    ),
    # The interface itself; double brackets: the page fills them, not the catalog
    "admin.ui.brand": "Knowledge base",
    "admin.ui.title": "Administration of the scan computer",
    "admin.ui.navigation": "Areas",
    "admin.ui.skip": "Skip to the content",
    "admin.ui.close": "Close",
    "admin.ui.reload": "Reload",
    "admin.ui.quoted": "“{{name}}”",
    "admin.ui.nav.open": "{{n}} open",
    "admin.ui.nav.off": "off",
    "admin.ui.start.title": "Overview",
    "admin.ui.start.intro": "What the scan computer is doing right now, and where to set it.",
    "admin.ui.plan.loading": "The plan is being calculated.",
    "admin.ui.plan.refused": "No plan can be calculated with these values.",
    "admin.ui.plan.failed": "The plan could not be calculated just now.",
    "admin.ui.plan.outdated": "Below is still the last valid plan, it is outdated.",
    "admin.ui.plan.continuous": "The computer runs all the time and is not woken.",
    "admin.ui.plan.never": "No wake time is set. The computer is never woken.",
    "admin.ui.plan.not_set_up": (
        "Waking is not set up on this computer, so it is not woken. The plan shows what the "
        "settings intend."
    ),
    "admin.ui.plan.once": "The computer is woken once a week.",
    "admin.ui.plan.times": "The computer is woken {{n}} times a week.",
    "admin.ui.plan.next": "The next time: {{time}}.",
    "admin.ui.plan.saving": (
        "In energy saving mode every day counts as a rest day as a whole. For the quiet window "
        "only the hours that are set are shown here."
    ),
    "admin.ui.plan.archive_off": (
        "“{{name}}” is off, so the hours for archived cases are not drawn here. Archived cases "
        "that already have a written dossier are still kept up to date by the AI in these hours."
    ),
    "admin.ui.plan.holiday": (
        "Additional holidays are not drawn. On them the quiet window and the hours for archived "
        "cases apply all day, waking stays as usual."
    ),
    "admin.ui.plan.picture": "Picture of the week, hour by hour. The same is given as text below.",
    "admin.ui.plan.quiet": "Quiet window",
    "admin.ui.plan.archive": "Hours for archived cases",
    "admin.ui.plan.wake": "Waking",
    "admin.ui.plan.now": "Now",
    "admin.ui.plan.day": "Day",
    "admin.ui.plan.as_text": "Plan of the week as text, hours from 0 to 24",
    "admin.ui.plan.none": "none",
    "admin.ui.plan.all_day": "all day",
    "admin.ui.waking.continuous": (
        "Waking only exists in energy saving mode. At the moment continuous operation is chosen."
    ),
    "admin.ui.waking.change": "Change the operating mode",
    "admin.ui.waking.free_days": (
        "For waking, only the weekdays that you choose as free days of the hours for archived "
        "cases count as free, even if these have no hours of their own. Rest days and holidays "
        "do not count for this."
    ),
    "admin.ui.waking.free_days_change": "Change the free days",
    "admin.ui.overview.loading": "The overview is loading.",
    "admin.ui.overview.as_of": "As of {{time}}.",
    "admin.ui.overview.renews": "The overview renews itself.",
    "admin.ui.overview.not_renewed": (
        "The overview could not be renewed, below is the last state. It keeps trying."
    ),
    "admin.ui.overview.none": "The overview could not be read. It keeps trying.",
    "admin.ui.overview.saved": "This shows what is saved. Your open changes are not included yet.",
    "admin.ui.overview.problem.config_unusable": (
        "Not readable, because something is wrong with the configuration."
    ),
    "admin.ui.overview.problem.memory_missing": (
        "The folder with the data of the knowledge base cannot be reached."
    ),
    "admin.ui.overview.problem.pulse_missing": (
        "The scan computer has not written a sign of life yet. The service has probably never "
        "run here."
    ),
    "admin.ui.overview.problem.pulse_unreadable": (
        "The sign of life of the scan computer is not readable."
    ),
    "admin.ui.overview.problem.ledger_missing": (
        "There is no ledger yet. The service creates it when it starts for the first time."
    ),
    "admin.ui.overview.problem.ledger_unreadable": (
        "The ledger is not readable right now. It may be locked, incomplete or damaged."
    ),
    "admin.ui.overview.problem.ai_not_loaded": (
        "An AI connector is chosen, but it or its calculation does not run. The command vbkb "
        "check tells why."
    ),
    "admin.ui.overview.problem.failed": "This part could not be read.",
    "admin.ui.overview.problem.other": "This part is not available at the moment.",
    "admin.ui.overview.condition.title": "Condition",
    "admin.ui.overview.condition.text": (
        "Whether the scan computer is working. For this the service writes a sign of life in "
        "every round."
    ),
    "admin.ui.overview.alive.fine": "Runs without a fault",
    "admin.ui.overview.alive.yes": "Is running",
    "admin.ui.overview.alive.was": "Was running last",
    "admin.ui.overview.alive.see": "Not everything is in order or readable, see: {{names}}.",
    "admin.ui.overview.alive.ai_not": (
        "The AI process is not running. That is normal shortly after the computer starts. If it "
        "stays that way, check whether it was started."
    ),
    "admin.ui.overview.alive.no": "No sign of life since {{time}}",
    "admin.ui.overview.alive.no_text": (
        "More than {{minutes}} minutes without a sign of life count as an outage, planned sleep "
        "is already included. Check that the computer is on and the service is running."
    ),
    "admin.ui.overview.alive.last": "Last sign of life",
    "admin.ui.overview.mode": "Operating mode",
    "admin.ui.overview.waking.next": "Next waking",
    "admin.ui.overview.waking.continuous": (
        "none, in continuous operation the computer runs all the time"
    ),
    "admin.ui.overview.waking.not_set_up": "none, waking is not set up on this computer",
    "admin.ui.overview.waking.no_wake_time": "none, no wake time is set",
    "admin.ui.overview.waking.other": "none planned",
    "admin.ui.overview.faults.title": "Faults",
    "admin.ui.overview.faults.text": (
        "What is not working right now and not fixed yet: first the faults, then failed cases, "
        "the newest first in each."
    ),
    "admin.ui.overview.faults.none": "No open fault.",
    "admin.ui.overview.faults.last_sign": (
        "This is what was known at the last sign of life. What came after is not known."
    ),
    "admin.ui.overview.faults.no_sign": (
        "It is not known whether the computer is working right now. So this may be out of date."
    ),
    "admin.ui.overview.faults.begun": "Started: {{what}}, {{time}}. Its end is not known.",
    "admin.ui.overview.faults.failed": "{{folder}}: not read in, failed twice, since {{time}}.",
    "admin.ui.overview.faults.running": "Running now: {{what}}, since {{time}}.",
    "admin.ui.overview.run.case": "reading in single cases",
    "admin.ui.overview.run.poll": "looking for new and changed documents",
    "admin.ui.overview.run.sweep": "full pass over all cases",
    "admin.ui.overview.run.deep_scan": "reading on request",
    "admin.ui.overview.quota.title": "Quota of the AI",
    "admin.ui.overview.quota.text": (
        "How much is used of what your provider or your budget allows. It decides whether the AI "
        "starts a new session."
    ),
    "admin.ui.overview.quota.off": "No AI is connected, so nothing is used.",
    "admin.ui.overview.quota.empty": "There is no measurement yet.",
    "admin.ui.overview.quota.used": "{{percent}}%",
    "admin.ui.overview.quota.limit": "Limit for archived cases: {{percent}}%.",
    "admin.ui.overview.quota.until": "Starts again: {{time}}.",
    "admin.ui.overview.quota.mark": (
        "The line shows the limit for archived cases, the bar the reported use. Archived cases can "
        "also wait before the line is reached, for example because running sessions count as well."
    ),
    "admin.ui.overview.quota.as_text": "Calculation as text",
    "admin.ui.overview.quota.change": "Set the quota",
    "admin.ui.overview.ai.title": "Work of the AI",
    "admin.ui.overview.ai.text": (
        "What the AI is working on and what comes next. Requests of the staff come before "
        "everything else, archived cases last."
    ),
    "admin.ui.overview.ai.ok": "The AI process is running.",
    "admin.ui.overview.ai.running_not": (
        "The AI process is not running. Nothing is prepared until it runs again."
    ),
    "admin.ui.overview.ai.disabled": "The AI is switched off.",
    "admin.ui.overview.ai.logout": "The AI is logged out.",
    "admin.ui.overview.ai.halted": "The AI is halted.",
    "admin.ui.overview.ai.other": "The condition of the AI is not known.",
    "admin.ui.overview.ai.none": (
        "No AI connector is chosen. Reading and searching work all the same."
    ),
    "admin.ui.overview.ai.since": "since {{time}}",
    "admin.ui.overview.ai.sessions": "Running sessions",
    "admin.ui.overview.ai.no_dossier": "without a dossier",
    "admin.ui.overview.ai.requests": "Requests in the queue",
    "admin.ui.overview.ai.waits": "waiting:",
    "admin.ui.overview.ai.waits_until": "waiting until {{time}}:",
    "admin.ui.overview.ai.maintenance": "Active cases",
    "admin.ui.overview.ai.parties": "Dossiers whose parties are to be caught up on",
    "admin.ui.overview.ai.archives": "Archived cases",
    "admin.ui.overview.ai.archives_of": "{{filled}} prepared, {{open}} open",
    "admin.ui.overview.ai.archives_only_text": "{{n}} full text only",
    "admin.ui.overview.ai.archives_off": (
        "archived cases without a dossier are not prepared on their own"
    ),
    "admin.ui.overview.ai.change": "Set the AI",
    "admin.ui.overview.modules.title": "Modules",
    "admin.ui.overview.modules.text": "What is switched on beyond the core.",
    "admin.ui.overview.modules.on": "switched on",
    "admin.ui.overview.modules.off": "off",
    "admin.ui.overview.changes.title": "Last changes to the settings",
    "admin.ui.overview.changes.text": (
        "What was changed here or with a command, the newest first. Changes made to the file by "
        "hand are not listed."
    ),
    "admin.ui.overview.changes.none": "Nothing has been changed yet.",
    "admin.ui.overview.changes.when": "When",
    "admin.ui.overview.changes.reason": "Reason",
    "admin.ui.search.label": "Search for a setting",
    "admin.ui.search.placeholder": "Search for a setting, for example holiday",
    "admin.ui.search.one": "1 result for “{{query}}”",
    "admin.ui.search.many": "{{n}} results for “{{query}}”",
    "admin.ui.search.hint": "A click leads to the setting.",
    "admin.ui.search.nothing": "Try another word, for example waking, language or archived.",
    "admin.ui.advanced.switch": "Advanced",
    "admin.ui.advanced.one": "Show 1 advanced setting",
    "admin.ui.advanced.many": "Show {{n}} advanced settings",
    "admin.ui.section.needs": "Only takes effect when “{{name}}” is on.",
    "admin.ui.section.setup_again": (
        "Run the setup again after a change, otherwise the computer is not woken or is woken by "
        "the old plan."
    ),
    "admin.ui.field.differs": "Changed from default",
    "admin.ui.field.reset": "back to default",
    "admin.ui.field.reset_of": "{{name}}: back to default",
    "admin.ui.field.default": "Default: {{value}}",
    "admin.ui.field.add": "add",
    "admin.ui.field.add_to": "{{name}}: add",
    "admin.ui.field.remove": "Remove {{name}}",
    "admin.ui.field.other_value": "Other value …",
    "admin.ui.field.no_number": "Only a number is possible here.",
    "admin.ui.field.no_whole_number": "Only a whole number is possible here.",
    "admin.ui.field.between": "Allowed: {{smallest}} to {{largest}}.",
    "admin.ui.field.at_least": "Allowed: {{smallest}} or more.",
    "admin.ui.field.at_most": "Allowed: {{largest}} at most.",
    "admin.ui.field.also": "Also allowed: {{values}}.",
    "admin.ui.field.kept": "The value stays: {{value}}.",
    "admin.ui.field.two_readings": (
        "“{{value}}” can be read in two ways. Write thousands without a separator, and three "
        "decimal places with a zero behind them."
    ),
    "admin.ui.field.as_above": "as above",
    "admin.ui.value.on": "on",
    "admin.ui.value.off": "off",
    "admin.ui.value.empty": "empty",
    "admin.ui.value.entry": "1 entry",
    "admin.ui.value.entries": "{{n}} entries",
    "admin.ui.day.monday": "Mon",
    "admin.ui.day.tuesday": "Tue",
    "admin.ui.day.wednesday": "Wed",
    "admin.ui.day.thursday": "Thu",
    "admin.ui.day.friday": "Fri",
    "admin.ui.day.saturday": "Sat",
    "admin.ui.day.sunday": "Sun",
    "admin.ui.option.de": "German",
    "admin.ui.option.en": "English (US)",
    "admin.ui.option.en_gb": "English (UK)",
    "admin.ui.option.es": "Spanish",
    "admin.ui.option.ssl": "encrypted from the start (SSL)",
    "admin.ui.option.starttls": "STARTTLS",
    "admin.ui.option.low": "low",
    "admin.ui.option.medium": "medium",
    "admin.ui.option.high": "high",
    "admin.ui.option.omit": "leave out and report",
    "admin.ui.option.as_case": "keep as a case",
    "admin.ui.option.general": "only read as text",
    "admin.ui.entry.add": "Add entry",
    "admin.ui.entry.add_to": "{{name}}: add entry",
    "admin.ui.entry.new": "New entry",
    "admin.ui.entry.up": "move up",
    "admin.ui.entry.down": "move down",
    "admin.ui.entry.remove": "Remove entry",
    "admin.ui.entry.added": "{{name}}: new",
    "admin.ui.entry.removed": "{{name}}: dropped",
    "admin.ui.entry.order": "Entries in this order: {{names}}",
    "admin.ui.mode.continuous.title": "Continuous operation",
    "admin.ui.mode.continuous.text": (
        "The computer is always on. Needed if questions are to be answered at once."
    ),
    "admin.ui.mode.saving.title": "Energy saving mode",
    "admin.ui.mode.saving.text": (
        "The computer sleeps and wakes up at fixed times. Questions wait until it wakes next."
    ),
    "admin.ui.connector.none": "No AI",
    "admin.ui.connector.none_text": "Only reading and searching",
    "admin.ui.connector.suits": "Suits {{name}}.",
    "admin.ui.connector.suggest": (
        "The calculation “{{name}}” suits {{connector}}. At the moment “{{current}}” applies."
    ),
    "admin.ui.connector.take": "Change to “{{name}}”",
    "admin.ui.module.on": "{{name}} is switched on",
    "admin.ui.module.off": "{{name}} is switched off",
    "admin.ui.module.switch": "Switch on {{name}}",
    "admin.ui.module.shared": "Shared part. Switches itself on with {{names}}.",
    "admin.ui.module.stopped": "Switched on, but not running at the moment:",
    "admin.ui.module.unusable": (
        "This cannot be used at the moment. If the reason names a wrong value, correct it in the "
        "config file:"
    ),
    "admin.ui.secret.set": "set",
    "admin.ui.secret.missing": "not set",
    "admin.ui.secret.unknown": "unknown, the secrets file cannot be read",
    "admin.ui.secret.placeholder": "set anew",
    "admin.ui.secret.label": "{{name}}: set anew",
    "admin.ui.secret.send": "Set",
    "admin.ui.secret.send_of": "Set {{name}}",
    "admin.ui.secret.hint": (
        "Is never shown, only replaced. “Set” saves at once, without reviewing and saving."
    ),
    "admin.ui.secret.no_file": (
        "Passwords cannot be set yet because no file for them is entered. Enter one first and save."
    ),
    "admin.ui.secret.file_unsaved": (
        "The file with passwords is filled in but not saved yet. Save first, then passwords can be "
        "set."
    ),
    "admin.ui.secret.to_file": "To “{{name}}” on the page “{{page}}”",
    "admin.ui.secret.waiting": (
        "Typed but not set yet: {{names}}. The button “Set” next to the field does that."
    ),
    "admin.ui.secret.no_answer": (
        "The administration did not answer. Whether the value was set is not known; enter it again."
    ),
    "admin.ui.action.check": "Check connection",
    "admin.ui.action.read_pointer": "Create read pointer",
    "admin.ui.action.read_pointer_new": "Create read pointer anew",
    "admin.ui.action.yes": "Yes",
    "admin.ui.action.cancel": "Cancel",
    "admin.ui.action.running": "Running. This can take a minute.",
    "admin.ui.action.unsaved": "The saved values apply. Your changes are not saved yet.",
    "admin.ui.action.no_answer": (
        "The administration did not answer. Whether it worked is not known."
    ),
    "admin.ui.senders.title": "Unknown senders",
    "admin.ui.senders.none": "No unknown senders.",
    "admin.ui.senders.identifier": "Identifier",
    "admin.ui.senders.name": "Name",
    "admin.ui.senders.name_of": "Name for {{identifier}}",
    "admin.ui.senders.last": "Last seen",
    "admin.ui.senders.look_up": "Look in {{name}}",
    "admin.ui.senders.release": "Release",
    "admin.ui.senders.release_of": "Release {{identifier}}",
    "admin.ui.senders.no_name": "Please enter a name.",
    "admin.ui.senders.waiting": "Names typed but not released yet: {{names}}.",
    "admin.ui.foot.one": "1 change is not saved yet.",
    "admin.ui.foot.many": "{{n}} changes are not saved yet.",
    "admin.ui.foot.discard": "Discard",
    "admin.ui.foot.review": "Review and save",
    "admin.ui.review.title": "Review changes",
    "admin.ui.review.setting": "Setting",
    "admin.ui.review.before": "Before",
    "admin.ui.review.after": "New",
    "admin.ui.review.effect": "Takes effect with the next round of the scan computer.",
    "admin.ui.review.setup": (
        "After that the setup has to run once, otherwise the old plan still wakes the computer."
    ),
    "admin.ui.review.why": "Reason for the change, kept in the change log",
    "admin.ui.review.back": "Back",
    "admin.ui.review.save": "Save",
    "admin.ui.review.keep": "Reload and keep my changes",
    "admin.ui.review.lost": (
        "These changes were dropped because the setting no longer exists: {{names}}."
    ),
    "admin.ui.review.nothing_left": (
        "Reloaded. Nothing is left to save, your values already stand in the config."
    ),
    "admin.ui.review.not_reloaded": (
        "Reloading did not work. Your changes are still here, try again in a moment."
    ),
    "admin.ui.review.unsure": (
        "Whether anything was saved is not known. Reload the page and check before you try again."
    ),
    "admin.ui.dossiers.title": "What this means for finished dossiers",
    "admin.ui.dossiers.loading": "The consequences for finished dossiers are being calculated.",
    "admin.ui.dossiers.unknown": (
        "What the changes mean for finished dossiers cannot be calculated just now."
    ),
    "admin.ui.saved": "Saved. The changes take effect with the next round of the scan computer.",
    "admin.ui.saved_setup": (
        "Now run the setup once, otherwise the old plan still wakes the computer."
    ),
    "admin.ui.problem.title": "The config cannot be read",
    "admin.ui.problem.text": (
        "The scan computer does not work with it either. Correct the value named below in the "
        "file, then reload."
    ),
    "admin.ui.problem.kept": (
        "Your changes that are not saved yet ({{n}}) are kept as long as this page is open."
    ),
    "admin.ui.gone.text": (
        "The administration does not answer, it has probably ended. Your entries stay visible "
        "here but are not saved. Open the administration again and enter them there."
    ),
    "admin.ui.gone.retry": "Try again",
    "admin.ui.gone.saving": (
        "The administration did not answer. Whether anything was saved is not known. Open the "
        "administration again and check there."
    ),
    "admin.ui.stop.button": "Close the administration",
    "admin.ui.stop.anyway": "Close anyway",
    "admin.ui.stop.done": "The administration is closed",
    "admin.ui.stop.close": "You can close this page now. The scan computer keeps working.",
    "admin.ui.error.changed_meanwhile": (
        "The config has changed in the meantime. Nothing was saved."
    ),
    "admin.ui.error.no_reason": "Please enter a reason.",
    "admin.ui.error.invalid": "Nothing was saved:",
    "admin.ui.error.invalid_value": "This value is not possible.",
    "admin.ui.error.read_only": "This setting is only shown here.",
    "admin.ui.error.unknown_setting": "This setting no longer exists.",
    "admin.ui.error.set_and_removed": "This setting was to be changed and reset at the same time.",
    "admin.ui.error.module_unusable": "This could not work afterwards.",
    "admin.ui.error.config_unusable": (
        "The config would not be readable afterwards, or is not readable even now."
    ),
    "admin.ui.error.aborted": "An error occurred. Try again.",
    "admin.ui.error.bad_request": (
        "The administration did not understand the request. Reload the page."
    ),
    "admin.ui.error.too_large": "That is too much at once. Save in smaller steps.",
    "admin.ui.error.no_access": (
        "This page belongs to an administration that has already ended. Open it again."
    ),
    "admin.ui.error.unknown_secret": "The administration does not know this password.",
    "admin.ui.error.secret_refused": "The value was not set.",
    "admin.ui.error.not_running": (
        "The add-on is not running. Switch it on and save, then continue here."
    ),
    "admin.ui.error.action_running": (
        "Another action is already running. Try again when it has finished."
    ),
    "admin.ui.error.unknown_action": "This action does not exist.",
    "admin.ui.error.bad_arguments": "Something is missing for this.",
    "admin.ui.error.no_output": "That did not work. The add-on gave no reason.",
    "admin.ui.backup.comment": "Comment (optional)",
    "admin.ui.backup.example": "For example: more headroom, because too much was left at night",
    "admin.ui.backup.create": "Create backup",
    "admin.ui.backup.created": "The backup has been created.",
    "admin.ui.backup.unsaved": ("Only what is saved is backed up. Your changes are not saved yet."),
    "admin.ui.backup.reading": "The backups are being read.",
    "admin.ui.backup.none": "There is no backup yet.",
    "admin.ui.backup.when": "Time",
    "admin.ui.backup.note": "Comment",
    "admin.ui.backup.comment_of": "Comment on the backup of {{time}}",
    "admin.ui.backup.comment_save": "Save comment",
    "admin.ui.backup.comment_save_of": "Save the comment on the backup of {{time}}",
    "admin.ui.backup.comment_saved": "The comment is saved.",
    "admin.ui.backup.waiting": "A comment typed for a backup is not saved.",
    "admin.ui.backup.folder": (
        "The backups are in the folder `{{folder}}`. The administration deletes none of them; "
        "remove there yourself what you no longer need."
    ),
    "admin.ui.backup.base": (
        "Some of the settings are in the file `{{file}}`. It is in another folder and may belong "
        "to several computers. That is why it is neither backed up nor restored."
    ),
    "admin.ui.backup.restore": "Restore",
    "admin.ui.backup.restore_of": "Restore the backup of {{time}}",
    "admin.ui.backup.first": (
        "You have changes that are not saved yet. Save or discard them first."
    ),
    "admin.ui.backup.same": "This backup matches the present state. There is nothing to restore.",
    "admin.ui.backup.no_value": (
        "No setting gets another value by this. Only what else is in the files changes."
    ),
    "admin.ui.backup.files": "These files are replaced: {{names}}.",
    "admin.ui.backup.before": "The settings that apply now are backed up automatically first.",
    "admin.ui.backup.not_running": (
        "After restoring, not everything that is switched on in this backup will run. You can "
        "restore it all the same. The reason:"
    ),
    "admin.ui.backup.restart": (
        "A storage location changes too. It only applies once the service on the scan computer has "
        "been restarted."
    ),
    "admin.ui.backup.refused": "Nothing was restored:",
    "admin.ui.backup.unusable": "This backup cannot be restored:",
    "admin.ui.backup.meanwhile": (
        "The settings have changed in the meantime. Nothing was restored. Below is the comparison "
        "with the new state."
    ),
    "admin.ui.backup.unsure": (
        "Whether everything was restored is not known. Reload the page and check before you try "
        "again."
    ),
    "admin.ui.backup.gone": (
        "The administration did not answer. Whether anything was restored is not known. Open the "
        "administration again and check there."
    ),
    "admin.ui.backup.done": (
        "The backup of {{time}} has been restored. It takes effect with the next round of the scan "
        "computer."
    ),
    "admin.ui.error.unknown_backup": "This backup no longer exists.",
    "admin.ui.error.backup_unusable": "The backup is damaged or incomplete.",
    "admin.ui.error.backup_failed": "An error occurred while reading or writing the backups.",
    "admin.ui.error.restore_failed": "An error occurred while restoring.",
    "admin.ui.error.shape_invalid": (
        "The dossier would no longer be valid afterwards, the project pages would no longer be "
        "rebuilt."
    ),
    "admin.ui.error.parties_invalid": (
        "The fields of the list of parties would no longer be valid afterwards."
    ),
    # The editor of the dossier
    "admin.ui.editor.intro": (
        "Choose on the left, change on the right. Sections, snippets and fields can also be "
        "dragged to where they belong."
    ),
    "admin.ui.editor.rest": "More settings",
    "admin.ui.editor.fine": "Fine settings ({{n}})",
    "admin.ui.editor.right": "Chosen place",
    "admin.ui.editor.undo": "Undo",
    "admin.ui.editor.due": (
        "After saving, all dossiers are checked once and their pages rebuilt. That alone does "
        "not start the AI."
    ),
    "admin.ui.editor.unfold": "Unfold all",
    "admin.ui.editor.fold": "Fold all",
    "admin.ui.editor.copy": "Copy structure as text",
    "admin.ui.editor.text.title": "Structure of the dossier",
    "admin.ui.editor.templates": "Templates",
    "admin.ui.editor.flawed": "Something is missing here",
    "admin.ui.editor.unnamed": "Without a name",
    "admin.ui.editor.new_entry": "New entry",
    "admin.ui.editor.instruction": "Instruction to the AI",
    "admin.ui.editor.remove": "Remove “{{name}}”",
    "admin.ui.editor.add.section": "New section",
    "admin.ui.editor.add.snippet": "New snippet",
    "admin.ui.editor.add.field": "New field",
    "admin.ui.editor.add.subfield": "New subfield",
    "admin.ui.editor.add.list": "New value list",
    "admin.ui.editor.add.pattern": "New date pattern",
    "admin.ui.editor.see.used": "Takes effect in:",
    "admin.ui.editor.see.used_when_on": "Only takes effect once the list is switched on:",
    "admin.ui.editor.see.searched": "It searches for:",
    "admin.ui.editor.see.found": "This search pattern helps with it:",
    "admin.ui.editor.legend.section": "Section",
    "admin.ui.editor.legend.section.text": "a heading on the project page",
    "admin.ui.editor.legend.snippet": "Snippet",
    "admin.ui.editor.legend.snippet.text": "a file the AI writes in one go",
    "admin.ui.editor.legend.field": "Field",
    "admin.ui.editor.legend.field.text": "a single fact in it",
    "admin.ui.editor.legend.pattern": "Search pattern",
    "admin.ui.editor.legend.pattern.text": "finds places in the text, without AI",
    "admin.ui.editor.legend.program": "Program",
    "admin.ui.editor.legend.program.text": "written by the program itself, without AI",
    "admin.ui.editor.about.title": "What is a snippet?",
    "admin.ui.editor.about.text": (
        "A dossier consists of snippets. Each one is a small file on one topic, filled by the "
        "AI with its own instruction. The project page puts them together under its headings."
    ),
    "admin.ui.editor.about.advice": (
        "A snippet is best when it answers exactly one question. Whatever you want to find "
        "reliably later belongs in a field with fixed terms or a date, not in free text."
    ),
    "admin.ui.editor.header.note": (
        "These facts are at the top of every dossier. To sort and filter the lists by them, add "
        "them under “{{columns}}”."
    ),
    "admin.ui.editor.parties.search": "Search for places in the text",
    "admin.ui.editor.parties.search.note": (
        "This is how the program finds places where a party may be named. The text around them "
        "goes to the AI, and so do the date, sender, subject and path of all mails of the case."
    ),
    "admin.ui.editor.parties.off": (
        "The list is switched off. What you set here only takes effect once it is switched on."
    ),
    "admin.ui.editor.reading.title": "How the AI reads documents",
    "admin.ui.editor.reading.note": (
        "Before a dossier is written, the AI reads each document on its own and records facts. "
        "These settings apply to snippets “AI from the facts”. “Keywords”, “Core documents: room "
        "for passages”, “Core documents: text before the word” and “Core documents: text after "
        "the word” also apply to snippets “AI from the documents” and to the head of the dossier; "
        "“Hints for writing the dossier” applies only there."
    ),
    "admin.ui.editor.section.title": "Heading",
    "admin.ui.editor.section.source": "Where does the content come from?",
    "admin.ui.editor.section.block": "Program block",
    "admin.ui.editor.section.links": "Links to notes, document index and parties here",
    "admin.ui.editor.section.links.hint": (
        "Exactly one section shows them. Turning it on here turns it off at the other one."
    ),
    "admin.ui.editor.source.ai": "AI from the documents",
    "admin.ui.editor.source.facts": "AI from the facts",
    "admin.ui.editor.source.script": "Program",
    "admin.ui.editor.source.fixed": "Fixed text",
    "admin.ui.editor.source.none": "Without an origin",
    "admin.ui.editor.source.ai.note": (
        "The AI writes the snippets of this section by looking at the documents. For this it reads "
        "only the core documents. You enter which ones these are on the page “Reading”, under "
        "“Word lists of the company”, in the row “Core documents”. The row is empty at first. As "
        "long as nothing is in it, the snippets usually stay empty."
    ),
    "admin.ui.editor.source.facts.note": (
        "The AI writes the snippets of this section from the facts it has recorded per document"
        " beforehand."
    ),
    "admin.ui.editor.source.facts.limit": (
        "Here the AI knows only the facts from the documents: appointments, parties, address, "
        "numbers, amounts, deadlines and conditions, performance, mostly with the date of the "
        "document. A topic that is not among them stays empty. For that, use a section "
        "“{{source}}” or a new section of its own."
    ),
    "admin.ui.editor.source.script.note": (
        "The program writes this section itself. It has no fields."
    ),
    "admin.ui.editor.source.fixed.note": "This text is the same on every project page.",
    "admin.ui.editor.unused.one": (
        "The configuration still has 1 snippet in this section. With this origin it has no effect."
    ),
    "admin.ui.editor.unused.many": (
        "The configuration still has {{n}} snippets in this section. With this origin they have no "
        "effect."
    ),
    "admin.ui.editor.block.edit": "Processing by the scan computer",
    "admin.ui.editor.block.inventory": "Documents and folders",
    "admin.ui.editor.block.further": "Further information",
    "admin.ui.editor.snippet.part": "File name",
    "admin.ui.editor.snippet.part.hint": (
        "Allowed are capital and small letters without accents, digits, hyphens and underscores, "
        "no spaces. With another file name it is a new snippet: the AI fills it in all finished "
        "dossiers."
    ),
    "admin.ui.editor.snippet.instruction.hint": (
        "Say what belongs here and what does not. A changed instruction applies from the next "
        "writing on, it starts nothing by itself."
    ),
    "admin.ui.editor.snippet.update": "Rewrite when there are new documents",
    "admin.ui.editor.snippet.update.hint": (
        "Off: the snippet stays as it was written the first time."
    ),
    "admin.ui.editor.field.caption": "Caption",
    "admin.ui.editor.field.type": "Type",
    "admin.ui.editor.field.list": "Value list",
    "admin.ui.editor.field.new_list": "New value list",
    "admin.ui.editor.field.header": "Also in the head of the dossier",
    "admin.ui.editor.field.header.hint": (
        "To sort and filter the lists by it, also add the field under “{{columns}}”."
    ),
    "admin.ui.editor.field.name": "Technical name",
    "admin.ui.editor.field.name.hint": (
        "This is the name of the field in the file. With another name it is a new field."
    ),
    "admin.ui.editor.field.instruction.hint": "Only needed if the caption alone is not enough.",
    "admin.ui.editor.type.text": "Text",
    "admin.ui.editor.type.texts": "Several texts",
    "admin.ui.editor.type.date": "Date",
    "admin.ui.editor.type.period": "Period",
    "admin.ui.editor.type.value": "One term from a list",
    "admin.ui.editor.type.values": "Several terms from a list",
    "admin.ui.editor.type.case": "Another dossier",
    "admin.ui.editor.type.entries": "Table",
    "admin.ui.editor.type.none": "Without a type",
    "admin.ui.editor.find.title": "What can be found reliably",
    "admin.ui.editor.find.firm": (
        "Can be found reliably: only fixed terms or forms are entered here."
    ),
    "admin.ui.editor.find.free": "Free text: finding it depends on the wording.",
    "admin.ui.editor.find.table": "A table: it depends on its subfields.",
    "admin.ui.editor.find.certain": "Can be found reliably: {{names}}",
    "admin.ui.editor.find.wording": "Only by the wording: {{names}}",
    "admin.ui.editor.find.nothing": "nothing",
    "admin.ui.editor.find.many": (
        "This snippet has {{n}} fields. From about five on it is often better divided: the AI "
        "answers more precisely, and less changes when it is rewritten."
    ),
    "admin.ui.editor.stored.title": "How it is stored in the file",
    "admin.ui.editor.lists.name": "Name of the list",
    "admin.ui.editor.lists.terms": "{{n}} terms",
    "admin.ui.editor.lists.allowed": "Allowed terms",
    "admin.ui.editor.lists.per_line": "One term per line.",
    "admin.ui.editor.lists.shared": (
        "One term per line. {{n}} fields use this list, the change applies to all of them."
    ),
    "admin.ui.editor.lists.used": "Used by: {{names}}. That is why it cannot be removed.",
    "admin.ui.editor.lists.unused": "No field uses this list.",
    "admin.ui.editor.pattern.postal_code": "Postal code with place",
    "admin.ui.editor.pattern.postal_code.why": (
        "Where there is a postal code with a place, there is usually an address, and so a possible "
        "party."
    ),
    "admin.ui.editor.pattern.postal_code.note": (
        "Only the pattern of the postal code can be set. The program always looks for the place"
        " after it as well."
    ),
    "admin.ui.editor.pattern.address": "Email address",
    "admin.ui.editor.pattern.fixed": "This pattern is fixed in the program and is only shown here.",
    "admin.ui.editor.pattern.date": "Date pattern {{n}}",
    "admin.ui.editor.pattern.date.like": "Like “{{text}}”",
    "admin.ui.editor.pattern.date.examples": "May 3, 2025\n3 May 2025\n05/13/2025\n13/05/2025",
    "admin.ui.editor.pattern.dates": "Date",
    "admin.ui.editor.pattern.dates.note": (
        "This is how the program recognises dates in the text. It always finds a date such as "
        "2025-05-03, all other forms are listed here. The facts recorded per document only "
        "include appointments whose date was found. For “AI from the documents” and in the head of "
        "the dossier the program does not check this."
    ),
    "admin.ui.editor.pattern.for_dates": "for appointments",
    "admin.ui.editor.pattern.for_parties": "for parties",
    "admin.ui.editor.pattern.whole": "This is what the program searches for",
    "admin.ui.editor.pattern.try": "Try it on a text",
    "admin.ui.editor.pattern.hits": "Matches: {{n}}",
    "admin.ui.editor.pattern.read": "The program reads “{{text}}” as {{date}}.",
    "admin.ui.editor.pattern.dropped": "“{{text}}” is not a date for the program.",
    "admin.ui.editor.pattern.years": (
        "Only days that exist count as a date, in the years {{first}} to {{last}}."
    ),
    "admin.ui.editor.pattern.unread": "Which dates the program reads could not be checked.",
    "admin.ui.editor.pattern.empty": "Without a pattern this is not searched for.",
    "admin.ui.editor.pattern.untranslatable": (
        "This pattern cannot be tried out in the browser. Either it is still incomplete, or it "
        "contains something only the program understands. Saving shows whether it is valid."
    ),
    "admin.ui.editor.pattern.sample": (
        "Example Ltd, 12 Sample Street, London SW1A 1AA\n"
        "Office: 12345 Sampletown, email: info@example.com\n"
        "Letter of 3 May 2025, meeting on 06/07/2025"
    ),
    "admin.ui.editor.refill.button": "Fill anew in all finished dossiers",
    "admin.ui.editor.refill.note": (
        "The AI then writes this part anew in all finished dossiers. That uses quota. Until the AI "
        "gets to it, the text so far stays there."
    ),
    "admin.ui.editor.refill.facts": (
        "In doing so it writes all snippets with the origin “{{source}}” anew, not only this one."
    ),
    "admin.ui.editor.refill.open": (
        "Noted: after saving, this part is filled anew in all finished dossiers."
    ),
    "admin.ui.editor.refill.back": "Do not fill anew after all",
    "admin.ui.editor.refill.ordered": "Last ordered: {{time}}",
    "admin.ui.editor.effect.new_snippet": (
        "New snippet: after saving, the AI fills it in all finished dossiers. That uses quota."
    ),
    "admin.ui.editor.effect.new_snippet_facts": (
        "New snippet: after saving, the AI rewrites all parts from the facts in all finished "
        "dossiers, not only this one. That uses quota."
    ),
    "admin.ui.editor.effect.parties": (
        "Existing entries of the list of parties stay as they are. The change applies to newly "
        "found parties."
    ),
    "admin.ui.editor.flaw.no_section": "The project page has no section.",
    "admin.ui.editor.flaw.no_links": (
        "No section shows the links to notes, document index and parties. Turn them on at one "
        "section."
    ),
    "admin.ui.editor.flaw.many_links": (
        "Several sections show the links to notes, document index and parties. There may be only "
        "one."
    ),
    "admin.ui.editor.flaw.no_title": "The heading is missing.",
    "admin.ui.editor.flaw.no_source": "It is not chosen where the content comes from.",
    "admin.ui.editor.flaw.no_snippet": "The section needs at least one snippet.",
    "admin.ui.editor.flaw.no_text": "The fixed text is missing.",
    "admin.ui.editor.flaw.no_block": "No program block is chosen.",
    "admin.ui.editor.flaw.block_twice": "This program block is already in another section.",
    "admin.ui.editor.flaw.no_instruction": "The instruction to the AI is missing.",
    "admin.ui.editor.flaw.no_fields": "At least one field is needed.",
    "admin.ui.editor.flaw.no_name": "The name is missing.",
    "admin.ui.editor.flaw.name_twice": "The name “{{name}}” already exists here.",
    "admin.ui.editor.flaw.header_twice": "“{{name}}” is already in the head of the dossier.",
    "admin.ui.editor.flaw.program_name": (
        "The program itself uses the name “{{name}}” in the head of the dossier. A field of your "
        "own with this name never appears there. Give it another technical name."
    ),
    "admin.ui.editor.flaw.no_type": "This type is not possible here.",
    "admin.ui.editor.flaw.no_subfields": "The table needs at least one subfield.",
    "admin.ui.editor.flaw.no_list": "No existing value list is chosen.",
    "admin.ui.editor.flaw.no_terms": "The value list has no terms yet.",
    "admin.ui.editor.flaw.columns": (
        "These columns stay empty because no header field has this technical name: {{names}}. "
        "Possible names: {{possible}}."
    ),
    "admin.ui.editor.flaw.part_letters": (
        "Only letters without accents, digits, hyphens and underscores are allowed."
    ),
    "admin.ui.editor.flaw.part_taken": "The file name “{{name}}” is taken or used by the program.",
    "admin.ui.editor.move.to": "Move to",
    "admin.ui.editor.move.button": "Move",
    "admin.ui.editor.move.name_there": "“{{name}}” already exists there.",
    "admin.ui.editor.move.not_in_header": (
        "“{{name}}” does not fit into the head of the dossier: only text, date and a single "
        "term are possible there."
    ),
    "admin.ui.editor.said.added": "Entry added.",
    "admin.ui.editor.said.columns": "These columns of the lists stay empty now: {{names}}.",
    "admin.ui.editor.said.copied": "The structure has been copied.",
    "admin.ui.editor.said.not_copied": "The browser did not allow copying.",
    "admin.ui.editor.said.moved": "“{{name}}” moved.",
    "admin.ui.editor.said.moved_field": (
        "“{{name}}” moved. After saving, the AI writes the part in the new place anew in all "
        "finished dossiers, that uses quota. From the old place the field disappears without AI."
    ),
    "admin.ui.editor.said.moved_kept": (
        "“{{name}}” moved. In finished dossiers the content disappears from its old place as soon "
        "as the AI checks the parties of that dossier the next time. It stays in the file."
    ),
    "admin.ui.editor.said.removed": "“{{name}}” removed.",
    "admin.ui.editor.said.removed_field": (
        "“{{name}}” removed. In finished dossiers it disappears from the page without AI. The "
        "content stays in the file until the AI writes this part the next time."
    ),
    "admin.ui.editor.said.removed_kept": (
        "“{{name}}” removed. In finished dossiers it disappears from the page, the content "
        "stays in the file."
    ),
    "admin.ui.editor.said.removed_party": (
        "“{{name}}” removed. In finished dossiers it disappears as soon as the AI checks the "
        "parties of that dossier the next time. The content stays in the file."
    ),
    "admin.ui.editor.said.snippet": "Snippet “{{name}}” added.",
    "admin.ui.editor.said.snippet_renamed": (
        "Snippet “{{name}}” added. Because names were already taken, these are new: {{names}}"
    ),
    "admin.ui.editor.said.template": "Structure “{{name}}” taken over.",
    "admin.ui.editor.said.undone": "The last step has been taken back.",
    "admin.ui.editor.said.refill": "“{{name}}” is noted to be filled anew.",
    "admin.ui.editor.said.refill_back": "The order to fill “{{name}}” anew has been taken back.",
    "admin.ui.editor.said.reset": "“{{name}}” is back to its default.",
    "admin.ui.editor.guide.title": "A new snippet in five steps",
    "admin.ui.editor.guide.template": "Or take over a finished one:",
    "admin.ui.editor.guide.question": "1. Which question should the dossier answer?",
    "admin.ui.editor.guide.question.hint": (
        "Only a note for you, it is not saved. For example: which methods were used?"
    ),
    "admin.ui.editor.guide.topic": "2. What is the topic called?",
    "admin.ui.editor.guide.topic.hint": "One or two words. They become the file name.",
    "admin.ui.editor.guide.ask": "3. What should the AI look for?",
    "admin.ui.editor.guide.ask.hint": (
        "Write it as you would for a new colleague, including what does not belong."
    ),
    "admin.ui.editor.guide.fields": "4. Which facts belong in it?",
    "admin.ui.editor.guide.field": "Caption of field {{n}}",
    "admin.ui.editor.guide.rule": "Rule for the AI (optional)",
    "admin.ui.editor.guide.rule.hint": "For example: only what was actually carried out.",
    "admin.ui.editor.guide.remove": "Leave out field {{n}}",
    "admin.ui.editor.guide.place": "5. Under which heading does it go?",
    "admin.ui.editor.guide.new_section": "A new section of its own",
    "admin.ui.editor.guide.create": "Add snippet",
    "admin.ui.editor.guide.cancel": "Cancel",
    "admin.ui.editor.guide.waiting": "A new snippet has been started but not added yet.",
    "admin.ui.editor.guide.no_topic": "Step 2: the topic is missing.",
    "admin.ui.editor.guide.no_ask": "Step 3: the instruction to the AI is missing.",
    "admin.ui.editor.guide.no_caption": "Step 4: a field has no caption.",
    "admin.ui.editor.guide.same_caption": "Step 4: two fields have the same caption.",
    "admin.ui.editor.guide.no_terms": "Step 4: a new value list has no terms yet.",
    "admin.ui.editor.template.choice": "Template",
    "admin.ui.editor.template.whole": "Take over the whole structure",
    "admin.ui.editor.template.snippet": "Take over snippet “{{name}}”",
    "admin.ui.editor.template.ask": "Take over structure “{{name}}”?",
    "admin.ui.editor.template.replaces": (
        "This replaces all sections, header fields and value lists. The list of parties and its"
        " value lists stay. Keywords of the template are added to yours. Your text under “Which"
        " contradictions are shown” stays; only if it is empty is that of the template put in."
    ),
    "admin.ui.editor.template.dossiers": (
        "If there are finished dossiers already, after saving the AI writes all new snippets and "
        "all snippets with a new field in each of them. With new header fields it also writes the "
        "header anew. That can use a lot of quota."
    ),
    "admin.ui.editor.template.columns": (
        "These columns of the lists lose their header field: {{names}}"
    ),
    "admin.ui.editor.template.unsaved": (
        "Nothing is saved by this yet. You can undo the step afterwards."
    ),
}
