"""Britisch-englische Anzeigetexte des Pakets `ai_claude`: nur `TEXTS`, kein Code."""

TEXTS: dict[str, str] = {
    # Label in the choice of `vbkb ai-agent`
    "ai_claude.agent_label": "Claude Code – with a Claude subscription",
    # Prüfmeldungen des Anschlusses (`vbkb check`)
    "ai_claude.check.new_login": (
        "run `claude setup-token` as the user of the continuous operation{account}, adopt the "
        'token with `setx CLAUDE_CODE_OAUTH_TOKEN "<token>"` and enter the day with '
        "`vbkb set {setting} YYYY-MM-DD`"
    ),
    "ai_claude.check.new_login_linux": (
        "run `claude setup-token` as the user of the continuous operation{account}, write the "
        "token as the line `CLAUDE_CODE_OAUTH_TOKEN=<token>` into a file under "
        "`~/.config/environment.d/` (for example `vbkb.conf`, readable only by the user), run "
        "`systemctl --user daemon-reexec` and then `systemctl --user restart vbkb-service "
        "vbkb-ai` (running services do not see the token otherwise) and enter the day with "
        "`vbkb set {setting} YYYY-MM-DD`"
    ),
    "ai_claude.check.new_login_account": " (account {account})",
    "ai_claude.check.program_missing": (
        "AI program not found ({setting}: {program}) — no AI session can start; install "
        "Claude Code or enter the path with `vbkb set {setting} <path>`."
    ),
    "ai_claude.check.login_missing": (
        "AI login missing on this computer (neither CLAUDE_CODE_OAUTH_TOKEN nor {file}) "
        "— {new_login}."
    ),
    "ai_claude.check.day_invalid": (
        "{setting}: “{text}” is not a day (YYYY-MM-DD) — without it there is no advance "
        "warning before the login expires."
    ),
    "ai_claude.check.login_expired": (
        "AI login has expired ({until}) — log in again: {new_login}."
    ),
    "ai_claude.check.login_expires": (
        "AI login expires on {until} ({days} days left) — log in again before then: {new_login}."
    ),
    "ai_claude.check.settings_unreadable": (
        "Claude's settings {file}: cannot be checked ({error}) — it is unknown whether a "
        "permission rule lifts the write protection of the dossier session."
    ),
    "ai_claude.check.rule_allows_write": (
        "Claude's settings {file}: the permission rule “{rule}” allows writing in the memory "
        "({memory}) — the write protection of the dossier session is lifted; remove the rule "
        "there."
    ),
    # Gründe einer gescheiterten Sitzung (`call`) — Störung „KI angehalten“, Meldungsfenster
    "ai_claude.reason.program_missing": "Program {program} not found",
    "ai_claude.reason.start_failed": "Could not start {program}: {reason}",
    "ai_claude.reason.login_expired": "AI login expired{account}: {notice}",
    "ai_claude.reason.login_account": " (account {account})",
    "ai_claude.reason.limit": "Limit: {notice}",
    "ai_claude.reason.overload": "Overloaded: {notice}",
    "ai_claude.reason.without_text": "error without text",
    "ai_claude.reason.no_answer": "no answer (exit code {return_value})",
    "ai_claude.reason.no_answer_notice": "no answer (exit code {return_value}): {notice}",
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.ai_claude.initial_fill.model": (
        "Model for the initial fill of a dossier (also refill and “Hello”)."
    ),
    "config.ai_claude.initial_fill.effort": (
        "Effort for the initial fill of a dossier (also refill and “Hello”) (low, medium, high)."
    ),
    "config.ai_claude.update.model": "Model for the update of a dossier.",
    "config.ai_claude.update.effort": "Effort for the update of a dossier (low, medium, high).",
    "config.ai_claude.key_facts.model": "Model for the key facts from the facts of the documents.",
    "config.ai_claude.key_facts.effort": (
        "Effort for the key facts from the facts of the documents (low, medium, high)."
    ),
    "config.ai_claude.parties.model": "Model for the parties from the occurrences.",
    "config.ai_claude.parties.effort": (
        "Effort for the parties from the occurrences (low, medium, high)."
    ),
    "config.ai_claude.calibration.model": "Model for the calibration.",
    "config.ai_claude.calibration.effort": "Effort for the calibration (low, medium, high).",
    "config.ai_claude.documents.model": "Model for the keywords and facts per document.",
    "config.ai_claude.documents.effort": (
        "Effort for the keywords and facts per document (low, medium, high)."
    ),
    "config.ai_claude.check.model": "Model for the check of a third-party text (without tools).",
    "config.ai_claude.check.effort": (
        "Effort for the check of a third-party text (without tools) (low, medium, high)."
    ),
    "config.ai_claude.inquiry.model": "Model for the inquiry from the memory (read only).",
    "config.ai_claude.inquiry.effort": (
        "Effort for the inquiry from the memory (read only) (low, medium, high)."
    ),
    "config.ai_claude.token_create": (
        "Day of the AI login on this computer (YYYY-MM-DD); empty = no early warning."
    ),
    "config.ai_claude.token_valid_days": "The AI login is valid for this many days.",
    "config.ai_claude.token_early_warning_days": (
        "A warning comes this many days before the login expires."
    ),
    "config.ai_claude.login_account": (
        "Email address of the AI account that an expired login names; empty = none."
    ),
    "config.ai_claude.program": (
        "The program Claude Code: a name is searched in the search path, a path must exist as a "
        "file."
    ),
    "config.ai_claude.folder": (
        "Folder with the Claude settings and login file of the user the service runs under."
    ),
    "config.ai_claude.computer_settings": (
        "Settings of Claude for all users of this computer; empty = none."
    ),
}
