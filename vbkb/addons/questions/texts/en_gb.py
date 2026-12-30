"""Britisch-englische Anzeigetexte des Pakets `questions`: `TEXTS` und `DEFAULTS`, kein Code."""

# Default of the citation pattern, one expression per line, German and English
# together (mixed mail is recognised): "Am … schrieb …:" and "On … wrote:" (on a single line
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
    # Gap of the setup
    "questions.missing": "missing: {setting}",
    # Datum für Menschen
    "questions.date": "{time:%Y-%m-%d}",
    # Verschicken von Originalen: Antworten an den Absender
    "questions.hit": "Attached: {name} from {date} — {origin}",
    "questions.origin_case": "{type} {case}, folder {folder}",
    "questions.origin_folder": "Folder {folder}",
    "questions.several": (
        "Several files match, so none is attached. Reply with just the number and that file "
        "will be sent (valid for {minutes} minutes):"
    ),
    "questions.several_line": "{number}. {name} — {date} — {folder}",
    "questions.none": "No matching file found, nothing attached. Searched in: {locations}",
    "questions.none_line": "- {rel_path}: {reason}",
    "questions.partly": "Cannot be sent:",
    "questions.none_volume": "(no drive set up)",
    "questions.upper_limit": (
        "{count} files have already been sent to you today; no more than {limit} are sent per "
        "day. Nothing attached."
    ),
    # Warum ein Pfad der KI nicht gilt
    "questions.reason.empty": "empty path",
    "questions.reason.absolute": "absolute path — only paths from the root of the data server",
    "questions.reason.up": '".." in the path',
    "questions.reason.outside": "outside the data server",
    "questions.reason.missing": "does not exist",
    "questions.decimal_mark": ".",
    "questions.reason.too_large": "too large ({mb} MB, limit {limit} MB for this channel)",
    "questions.sending_off": "Files are not sent this way.",
    # Feste Antworttexte, wenn ihre Einstellung (gleicher Schlüssel) leer ist
    "questions.texts.timeout": (
        "Your question could not be answered — it took longer than {minutes} minutes. Please "
        "narrow it down, for example to a single case."
    ),
    "questions.texts.not_answerable": "Your question could not be answered.",
    "questions.texts.drive_unavailable": (
        "The drive is not available at the moment, please ask again later."
    ),
    "questions.texts.drive_not_filed": (
        "Nothing filed: a drive of the data server is not available at the moment. Please send "
        "your message with the files again later."
    ),
    "questions.texts.ai_not_filed": (
        "Nothing filed: the AI could not process your message. Please send it with the files "
        "again later."
    ),
    "questions.texts.too_long": (
        "Your voice message was too long and was not processed. Please keep it shorter — one "
        "question per message."
    ),
    "questions.texts.nothing_understood": (
        "Nothing could be understood in your voice message. Please record it again, ideally "
        "without background noise."
    ),
    "questions.texts.not_retrievable": (
        "Your message could not be retrieved and was not processed. Please send it again."
    ),
    "questions.texts.understood": "Understood: “{text}”",
    "questions.texts.forwarding_not_store": (
        "The forwarded mail itself is not stored. To put it in the dossier, "
        "forward it again with “Forward as attachment”."
    ),
    # Prüfung (`vbkb check`)
    "questions.pattern_invalid": (
        '{setting}[{place}] is not a valid regular expression: "{expression}" ({reason}) — '
        "please correct it"
    ),
    "questions.job_with_form": (
        "{setting} still names an answer format (JSON or “files”). The program appends the answer "
        "format itself — please remove it from the text"
    ),
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.questions.job": (
        "Job for the AI for every question; for {{question}}, {{company}}, {{memory}} and "
        "{{language}} the program fills in the question, the company name, the folder of the "
        "memory and the language of the answer. The answer format does not belong in it, the "
        "program appends it itself."
    ),
    "config.questions.answer_time_s": (
        "The AI may work on an answer for this many seconds, after that the employee is told "
        "that it took too long. For an upload from the road the time applies to the search for "
        "the matching folder."
    ),
    "config.questions.deadline_ai_min": (
        "For this many minutes from the first failure a message is tried again while the AI is "
        "not reachable. After that the employee is told that the question could not be answered "
        "or that the files were not filed."
    ),
    "config.questions.deadline_drive_min": (
        "Applies when an answer is to include original files, or files sent in are to be filed, "
        "and the data server is not reachable: it is tried again for this many minutes from the "
        "first failure. After that the employee is told that the drive is not available or that "
        "nothing was filed."
    ),
    "config.questions.deadline_blockade_min": (
        "For this many minutes from the first failure a message is tried again when sending is "
        "stuck, it cannot be fetched or another error occurs. After that it is skipped; the "
        "employee is only told if it could not be fetched or a voice message could not be turned "
        "into text."
    ),
    "config.questions.texts.timeout": (
        "Answer when the AI takes longer than allowed; {{minutes}} = allowed computing time in "
        "minutes. Empty = the text in the configured language."
    ),
    "config.questions.texts.not_answerable": (
        "Answer when a question could not be answered, for example because the AI was not "
        "reachable for too long. Empty = the text in the configured language."
    ),
    "config.questions.texts.too_long": (
        "Answer to a voice message that is too long. Empty = the text in the configured language."
    ),
    "config.questions.texts.nothing_understood": (
        "Answer to a voice message in which nothing was recognised. Empty = the text in the "
        "configured language."
    ),
    "config.questions.texts.not_retrievable": (
        "Answer to a voice message or file that could not be fetched from Telegram. Empty = the "
        "text in the configured language."
    ),
    "config.questions.texts.understood": (
        "Line before every answer to a voice message; {{text}} = the recognised text. Empty = "
        "the text in the configured language."
    ),
    "config.questions.texts.forwarding_not_store": (
        "Line below every answer to a mail with attachments that was forwarded the normal way, "
        "also if none was filed. The mail itself is not stored. Empty = the text in the "
        "configured language."
    ),
    "config.questions.citation_pattern": (
        "Regular expressions, each for one line: from the first line that one of them matches, "
        "the rest of the message counts as a quotation and is cut off. Empty list ([]) = cut off "
        "nothing; the default recognises German and English mails."
    ),
    "config.questions.send.enabled": (
        "On = whoever asks for a document gets the original file from the data server with the "
        "answer. Off = text only."
    ),
    "config.questions.send.per_day": (
        "A person gets at most this many files per calendar day, counted separately for mail and "
        "Telegram; 0 = none."
    ),
    "config.questions.send.selection_min": (
        "If several files match, the employee gets a numbered list. For this many minutes the "
        "number is then enough as an answer to get the file."
    ),
    # Page of the admin interface
    "admin.page.questions.title": "Questions and answers",
    "admin.page.questions.intro": (
        "Employees can send a question from the road, and the AI answers from the company "
        "memory. Here is what applies to mail and Telegram alike. You set up the accounts on the "
        "pages Mail and Telegram."
    ),
    "admin.section.questions.answers.title": "Answers",
    "admin.section.questions.answers.text": (
        "How long the AI may work on an answer and whether it also sends the original file on "
        "request."
    ),
    "admin.section.questions.unreachable.title": "When something is not reachable",
    "admin.section.questions.unreachable.text": (
        "If something fails for a short time, the scan computer tries again instead of giving up "
        "at once. After the time set here the employee is told, except when sending is stuck or "
        "another error occurs. While a message is waiting, the later ones of the same channel "
        "wait too."
    ),
    "admin.section.questions.texts.title": "Your own answer texts",
    "admin.section.questions.texts.text": (
        "Sentences that employees get in special cases, mostly when a question could not be "
        "answered. Empty means: the supplied text is used."
    ),
    "admin.section.questions.technical.title": "Technical",
    "admin.section.questions.technical.text": (
        "The job with which the AI answers every question, and how quotations from old mails are "
        "recognised. Change with care only."
    ),
    "admin.label.questions.answer_time_s": "Computing time per question",
    "admin.unit.questions.answer_time_s": "seconds",
    "admin.label.questions.send.enabled": "Send original files on request",
    "admin.label.questions.send.per_day": "Files per person and day",
    "admin.unit.questions.send.per_day": "files",
    "admin.label.questions.send.selection_min": "Choice from a list is valid for",
    "admin.unit.questions.send.selection_min": "minutes",
    "admin.label.questions.deadline_ai_min": "AI not reachable",
    "admin.unit.questions.deadline_ai_min": "minutes",
    "admin.label.questions.deadline_drive_min": "Data server not reachable",
    "admin.unit.questions.deadline_drive_min": "minutes",
    "admin.label.questions.deadline_blockade_min": "Sending stuck or another error",
    "admin.unit.questions.deadline_blockade_min": "minutes",
    "admin.label.questions.texts.timeout": "Time exceeded",
    "admin.label.questions.texts.not_answerable": "Cannot be answered",
    "admin.label.questions.texts.too_long": "Voice message too long",
    "admin.label.questions.texts.nothing_understood": "Nothing understood",
    "admin.label.questions.texts.not_retrievable": "Cannot be fetched",
    "admin.label.questions.texts.understood": "Line before the answer to a voice message",
    "admin.label.questions.texts.forwarding_not_store": "Note on a forwarded mail",
    "admin.label.questions.job": "Job for the AI",
    "admin.label.questions.citation_pattern": "Search patterns for quotations",
}
