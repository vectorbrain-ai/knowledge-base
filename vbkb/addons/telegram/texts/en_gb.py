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
        "Secret {name} is missing from the secrets file {file} ({for_what}) — add the "
        "line `{name}=…` there."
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
        "Read pointer of the telegram channel already exists (mark={mark}) — unchanged. Create "
        "it again only with --new; questions since the last run would then stay unanswered."
    ),
    "telegram.cli.not_reachable": "Telegram channel: {reason}",
    "telegram.cli.incomplete": "Telegram channel is not fully set up — {reason}",
    "telegram.cli.setup_missing": "Telegram channel is not fully set up — {gaps}",
    "telegram.cli.bot_ok": "Telegram: bot @{name} answers (nothing read, nothing confirmed).",
    "telegram.cli.key_reject": "Telegram: key of the bot rejected ({reason})",
    "telegram.cli.bot_failed": "Telegram: {reason}",
    "telegram.cli.unknown": "unknown: {identifier} ({name})",
    "telegram.cli.unknown_figure": (
        "{figure} unknown sender(s) remembered — release with: vbkb release telegram "
        "<identifier> <name>"
    ),
    "telegram.cli.without_name": "no name",
    "telegram.cli.identifier_invalid": "Not a Telegram identifier: {identifier!r} — digits only.",
    "telegram.cli.name_empty": "The name is missing — it is listed next to the identifier.",
    "telegram.cli.already_release": "{identifier} is already on the list — no second entry.",
    "telegram.cli.release": "{identifier} ({name}) released. Takes effect from the next run.",
    "telegram.cli.not_written": "List not written: {reason}",
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.telegram.whitelist": (
        "Who may ask by Telegram: per entry the Telegram identifier (digits, as text in quotes) "
        "and a name. Required; add new colleagues with vbkb telegram-look-up and vbkb release."
    ),
    "config.telegram.whitelist.identifier": (
        "Telegram identifier of the authorized person (digits, as text)."
    ),
    "config.telegram.whitelist.name": "Name of the authorized person, for people.",
    "config.telegram.deadline_s": "Time limit per call to Telegram in seconds.",
    "config.telegram.language.max_duration_s": (
        "Longest voice message in seconds that is evaluated; longer ones get the notice “too "
        "long”, without download."
    ),
    "config.telegram.language.language": (
        "Language of the speech recognition (fixed, no automatic detection)."
    ),
    "config.telegram.language.model": "Model of the speech recognition.",
    "config.telegram.language.beam": "Search width of the speech recognition.",
    "config.telegram.language.pause_detect": (
        "Pause detection of the speech recognition (against invented text during silence)."
    ),
    "config.telegram.attachment_mb": (
        "Largest file in MB (1 MB = 1,000,000 bytes) that goes with an answer as the original; "
        "larger ones are not sent (Telegram accepts at most 50 MB from bots)."
    ),
}
