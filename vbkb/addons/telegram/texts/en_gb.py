"""Britisch-englische Anzeigetexte des Pakets `telegram`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Prüfung (`vbkb check`) und Lücken der Einrichtung
    "telegram.missing": "missing: {setting}",
    "telegram.read_pointer_missing": (
        "Telegram channel: read pointer missing — create it with: vbkb telegram-read-pointer "
        "(anything received until then stays unanswered)"
    ),
    "telegram.speech_recognition_not_installed": (
        "Telegram channel: speech recognition not installed — voice messages stay pending until "
        "the deadline, then count as “cannot be answered”; set up with: uv sync --extra telegram"
    ),
    # Geheimnisse: wofür (in der Meldung über ein fehlendes Geheimnis)
    "telegram.secret.key": "key of the bot for questions by Telegram",
    "telegram.secret_missing": (
        "Secret {name} is missing ({for_what}) — set it in the administration with “Set”, or add "
        "the line `{name}=…` to the file {file}."
    ),
    "telegram.secret_missing_without_file": (
        "Secret {name} is missing ({for_what}): no secrets file is set in the config ({setting})."
    ),
    # Befehle: Kurztext in der Befehlsliste
    "telegram.cli.telegram_check.help": (
        "Check the connection of the telegram channel: queries the bot, reads nothing."
    ),
    "telegram.cli.telegram_read_pointer.help": (
        "Create the read pointer of the telegram channel at the newest message (--new: create an "
        "existing one again); anything received until then stays unanswered."
    ),
    "telegram.cli.telegram_look_up.help": (
        "Look up at Telegram who wrote and is not on the list; remembers them, answers and "
        "confirms nothing."
    ),
    "telegram.cli.release.help": (
        "Put a Telegram identifier with a name on the list (telegram.whitelist) and take it off "
        "the watch list; takes effect from the next run."
    ),
    # Commands: messages in the terminal
    "telegram.cli.not_enabled": "Package telegram is not in {setting} — the channel is off.",
    "telegram.cli.not_readable": "Config not readable: {reason}",
    "telegram.cli.work_just": (
        "The telegram channel is working right now (service) — try again in a minute."
    ),
    "telegram.cli.created": (
        "Read pointer of the telegram channel created: mark={mark}. Anything received until "
        "then stays unanswered."
    ),
    "telegram.cli.exists": (
        "Read pointer of the telegram channel already exists (mark={mark}) — unchanged. If it is "
        "created again, questions since the last run stay unanswered."
    ),
    "telegram.cli.exists_command": "Create it again with: vbkb telegram-read-pointer --new",
    "telegram.cli.not_reachable": "Telegram channel: {reason}",
    "telegram.cli.incomplete": "Telegram channel is not fully set up — {reason}",
    "telegram.cli.setup_missing": "Telegram channel is not fully set up — {gaps}",
    "telegram.cli.bot_ok": "Telegram: bot @{name} answers (nothing read, nothing confirmed).",
    "telegram.cli.key_reject": "Telegram: key of the bot rejected ({reason})",
    "telegram.cli.bot_failed": "Telegram: {reason}",
    "telegram.cli.unknown": "unknown: {identifier} ({name})",
    "telegram.cli.unknown_figure": "{figure} unknown sender(s) remembered.",
    "telegram.cli.unknown_command": "Release with: vbkb release telegram <identifier> <name>",
    "telegram.cli.without_name": "no name",
    "telegram.cli.identifier_invalid": "Not a Telegram identifier: {identifier!r} — digits only.",
    "telegram.cli.name_empty": "The name is missing — it is listed next to the identifier.",
    "telegram.cli.already_release": "{identifier} is already on the list — no second entry.",
    "telegram.cli.release": "{identifier} ({name}) released. Takes effect from the next run.",
    "telegram.cli.not_written": "List not written: {reason}",
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.telegram.whitelist": (
        "Who may ask by Telegram: per entry the Telegram identifier and a name. Without an entry "
        "no question is answered."
    ),
    "config.telegram.whitelist.identifier": "Telegram identifier of the person, digits only.",
    "config.telegram.whitelist.name": "Name of the person, only for the overview.",
    "config.telegram.deadline_s": (
        "The scan computer waits at most this many seconds for Telegram at every call."
    ),
    "config.telegram.language.max_duration_s": (
        "Longest voice message in seconds that is turned into text. For a longer one the "
        "employee is told that it was too long."
    ),
    "config.telegram.language.language": (
        "Language that is spoken, as a code, for example de or en. It is not detected "
        "automatically."
    ),
    "config.telegram.language.model": (
        "Model with which the scan computer turns speech into text. It is downloaded from the "
        "internet the first time it is used, which takes a while."
    ),
    "config.telegram.language.beam": (
        "The speech recognition follows this many possible readings side by side; more is more "
        "thorough and takes longer."
    ),
    "config.telegram.language.pause_detect": (
        "On = pauses are skipped, so that the speech recognition does not invent text during "
        "silence."
    ),
    "config.telegram.attachment_mb": (
        "Largest original file in MB that is sent with an answer; larger ones are not sent. "
        "Telegram accepts at most 50 MB from a bot."
    ),
    # Page of the admin interface
    "admin.page.telegram.title": "Telegram",
    "admin.page.telegram.intro": (
        "Employees ask in the Telegram app, typed or as a voice message. For this the company "
        "creates a bot of its own at Telegram. The scan computer fetches the questions there and "
        "answers in the same chat."
    ),
    "admin.section.telegram.allowed.title": "Who may ask",
    "admin.section.telegram.allowed.text": (
        "Anyone can write to the bot, but only people on the list get answers. New colleagues "
        "send it one text message. Then you look them up at Telegram here, they appear among the "
        "unknown senders and you release them."
    ),
    "admin.section.telegram.connection.title": "Connection",
    "admin.section.telegram.connection.text": (
        "You get the key from Telegram when you create the bot. Treat it like a password."
    ),
    "admin.section.telegram.voice.title": "Voice messages",
    "admin.section.telegram.voice.text": (
        "The scan computer turns speech into text itself. Long messages take correspondingly "
        "longer."
    ),
    "admin.section.telegram.actions.title": "Check and start",
    "admin.section.telegram.actions.text": (
        "The check queries the bot with the saved key and reads no messages. Finally, once "
        "someone is on the list, you create the read pointer once: only what arrives after that "
        "is answered."
    ),
    "admin.confirm.telegram.read_pointer": (
        "Everything received until now stays unanswered. Create the read pointer?"
    ),
    "admin.secret.telegram_token": "Key of the bot",
    "admin.label.telegram.whitelist": "People allowed",
    "admin.label.telegram.whitelist.identifier": "Identifier",
    "admin.label.telegram.whitelist.name": "Name",
    "admin.label.telegram.deadline_s": "Time limit per call",
    "admin.unit.telegram.deadline_s": "seconds",
    "admin.label.telegram.attachment_mb": "Largest file in an answer",
    "admin.unit.telegram.attachment_mb": "MB",
    "admin.label.telegram.language.max_duration_s": "Longest voice message",
    "admin.unit.telegram.language.max_duration_s": "seconds",
    "admin.label.telegram.language.language": "Language",
    "admin.label.telegram.language.model": "Model of the speech recognition",
    "admin.label.telegram.language.beam": "Search width",
    "admin.label.telegram.language.pause_detect": "Detect pauses",
}
