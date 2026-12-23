"""Britisch-englische Anzeigetexte des Pakets `questions`: `TEXTS` und `DEFAULTS`, kein Code."""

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
    # Feste Antworttexte, wenn ihre Einstellung (gleicher Schlüssel) leer ist
    "questions.texts.timeout": (
        "Your question could not be answered — it took longer than {minutes} minutes. Please "
        "narrow it down, for example to a single case."
    ),
    "questions.texts.not_answerable": "Your question could not be answered.",
    "questions.texts.drive_unavailable": (
        "The drive is not available at the moment, please ask again later."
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
        "The forwarded mail itself is not stored, only its attachments. To put it in the dossier, "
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
        "Job for the AI per question; {{question}}, {{company}} (company.name), {{memory}} "
        "(machine.memory) and {{language}} (the sentence naming the answer language) are filled "
        "in. The answer format does not belong in it, the program appends it itself."
    ),
    "config.questions.answer_time_s": (
        "Computing time of the AI per question in seconds, then the notice “too complex”."
    ),
    "config.questions.deadline_ai_min": (
        "Minutes during which a message is retried from its first failure while the AI is not "
        "reachable; after that “not answerable”."
    ),
    "config.questions.deadline_drive_min": (
        "Minutes during which a message is retried from its first failure while the data server "
        "or drive is not reachable; after that the fixed notice that the drive is not available."
    ),
    "config.questions.deadline_blockade_min": (
        "Minutes during which a message is retried from its first failure when sending is stuck "
        "(mail or Telegram not reachable), the message cannot be fetched or any other error "
        "occurs; after that “not answerable” or skipped. The AI and the drive have their own "
        "deadlines."
    ),
    "config.questions.texts.timeout": (
        "Answer when the AI exceeds the answer time; {{minutes}} = answer time in minutes. "
        "Empty = the text in the configured language."
    ),
    "config.questions.texts.not_answerable": (
        "Answer when a message could not be answered within the deadline. Empty = the text in "
        "the configured language."
    ),
    "config.questions.texts.too_long": (
        "Answer to a voice message that is too long. Empty = the text in the configured language."
    ),
    "config.questions.texts.nothing_understood": (
        "Answer to a voice message in which nothing was recognized. Empty = the text in the "
        "configured language."
    ),
    "config.questions.texts.not_retrievable": (
        "Answer to a message (voice message or file) that could not be retrieved. Empty = the "
        "text in the configured language."
    ),
    "config.questions.texts.understood": (
        "Line before every answer to a voice message; {{text}} = the recognized text. Empty = "
        "the text in the configured language."
    ),
    "config.questions.texts.forwarding_not_store": (
        "Line below the storage answer when a mail was forwarded normally (not as an attachment):"
        " only its attachments are stored, not the mail itself. Empty = the text in the "
        "configured language."
    ),
    "config.questions.citation_pattern": (
        "Regular expressions, each for one line: from the first line one of them matches, the "
        "rest of the message counts as a citation and is cut off; [] = cut off nothing. The "
        "default (from the language file) recognizes German and English headers "
        "(“Am … schrieb …:”, “-- Ursprüngliche …”, “On … wrote:”, “-----Original Message-----”, "
        "“>”), whatever language the installation uses."
    ),
    "config.questions.send.enabled": (
        "Send originals from the file store to the person asking on request; off = text only."
    ),
    "config.questions.send.per_day": "At most this many sent files per identifier and day.",
    "config.questions.send.selection_min": (
        "Minutes during which an answer with the number from a list of several hits sends that "
        "file."
    ),
    # Administration page (vbkb admin)
    "config.questions.admin_idle_min": (
        "Minutes without use after which the administration page (vbkb admin) closes."
    ),
    "questions.cli.admin.help": (
        "Open the administration page of the channels in the browser (only on this computer)."
    ),
    "questions.cli.admin.no_browser": "Do not open a browser, only show the address.",
    "questions.cli.admin.port": (
        "Listen on this port (default: a free one); for forwarding over SSH."
    ),
    "questions.cli.admin.config": "Use the config at this location instead of the usual one.",
    "questions.cli.admin.show_help": "Show this help.",
    "questions.admin.title": "Administration — questions from on the road",
    "questions.admin.only_here": (
        "Only reachable on this computer. Closes after {minutes} minutes without use."
    ),
    "questions.admin.no_channel": (
        "No channel is switched on (features.addons: mail or telegram, together with questions)."
    ),
    "questions.admin.stop": "Close administration",
    "questions.admin.stopped": "The administration is closed. This window can be closed.",
    "questions.admin.settings": "Settings",
    "questions.admin.save": "Save",
    "questions.admin.remove": "remove",
    "questions.admin.secrets": "Passwords and keys",
    "questions.admin.secret_note": "Values are only written, never shown.",
    "questions.admin.secret_set": "set",
    "questions.admin.secret_missing": "not set",
    "questions.admin.secret_button": "Set",
    "questions.admin.actions": "Actions",
    "questions.admin.check": "Check connection",
    "questions.admin.read_pointer": "Create read pointer",
    "questions.admin.read_pointer_confirm": (
        "Everything received until now stays unanswered. Create the read pointer?"
    ),
    "questions.admin.read_pointer_new": "also if there is one already (create anew)",
    "questions.admin.yes": "Yes, create",
    "questions.admin.cancel": "Cancel",
    "questions.admin.look_up": "Look up unknown senders",
    "questions.admin.unknown": "Unknown senders",
    "questions.admin.unknown_none": "No unknown senders remembered.",
    "questions.admin.identifier": "Identifier",
    "questions.admin.name": "Name",
    "questions.admin.last": "Last seen",
    "questions.admin.count": "Messages",
    "questions.admin.release": "Release",
    "questions.admin.not_a_number": "{setting}: not a number: {value}",
    "questions.admin.idle_end": "No use for {minutes} minutes — administration closed.",
    "questions.admin.no_secrets_file": (
        "No secrets file is set in the config ({setting}) — passwords cannot be set."
    ),
    "questions.admin.no_access": "No access. Open the administration with vbkb admin.",
    "questions.admin.not_found": "Not found.",
    "questions.admin.not_readable": "The config cannot be read: {reason}",
    "questions.admin.aborted": "Action aborted: {reason}. Please check and try again.",
    "questions.admin.unknown_channel": "Unknown channel: {channel}",
    "questions.admin.changed_meanwhile": (
        "Nothing saved: the config was changed in the meantime. The page now shows the new state "
        "— please enter the changes again."
    ),
    "questions.admin.not_saved": "Nothing saved: {reason}",
    "questions.admin.reason": "administration page",
    "questions.admin.unchanged": "No change.",
    "questions.admin.saved": "Saved: {keys}.",
    "questions.admin.secret_unknown": "{name} does not belong to this channel — nothing set.",
    "questions.admin.secret_done": "{name} set.",
    "questions.admin.no_output": "Finished with code {code}, without a message.",
    "questions.admin.running": (
        "Administration running — only reachable on this computer: {address}"
    ),
    "questions.admin.end_hint": (
        "Close: button on the page, Ctrl+C here or {minutes} minutes without use."
    ),
}
