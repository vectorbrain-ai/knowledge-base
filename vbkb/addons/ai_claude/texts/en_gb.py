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
        "`systemctl --user daemon-reexec` and then `systemctl --user restart "
        "'vbkb-service*.service' 'vbkb-ai*.service'` (running services do not see the token "
        "otherwise) and enter the day with `vbkb set {setting} YYYY-MM-DD`"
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
        "Model for writing a dossier for the first time, also for missing parts and for the test "
        "question whether the AI answers again."
    ),
    "config.ai_claude.initial_fill.effort": (
        "Effort (for example low, medium or high) for writing a dossier for the first time, also "
        "for missing parts and for the test question whether the AI answers again."
    ),
    "config.ai_claude.update.model": "Model for updating an existing dossier.",
    "config.ai_claude.update.effort": (
        "Effort (for example low, medium or high) for updating an existing dossier."
    ),
    "config.ai_claude.key_facts.model": (
        "Model for the key facts of a dossier from the facts of the documents."
    ),
    "config.ai_claude.key_facts.effort": (
        "Effort (for example low, medium or high) for the key facts of a dossier from the facts "
        "of the documents."
    ),
    "config.ai_claude.parties.model": "Model for the parties of a case from the occurrences.",
    "config.ai_claude.parties.effort": (
        "Effort (for example low, medium or high) for the parties of a case from the occurrences."
    ),
    "config.ai_claude.findings.model": (
        "Model for sorting the open contradictions by the filter text of the company."
    ),
    "config.ai_claude.findings.effort": (
        "Effort (for example low, medium or high) for sorting the open contradictions by the "
        "filter text of the company."
    ),
    "config.ai_claude.calibration.model": (
        "Model for the calibration, that is the proposals for the word lists."
    ),
    "config.ai_claude.calibration.effort": (
        "Effort (for example low, medium or high) for the calibration, that is the proposals for "
        "the word lists."
    ),
    "config.ai_claude.documents.model": "Model for the keywords and facts per document.",
    "config.ai_claude.documents.effort": (
        "Effort (for example low, medium or high) for the keywords and facts per document."
    ),
    "config.ai_claude.check.model": "Model for checking a third-party text; only add-ons use this.",
    "config.ai_claude.check.effort": (
        "Effort (for example low, medium or high) for checking a third-party text; only add-ons "
        "use this."
    ),
    "config.ai_claude.inquiry.model": (
        "Model for answers from the dossiers, for which the AI only reads; only add-ons use this."
    ),
    "config.ai_claude.inquiry.effort": (
        "Effort (for example low, medium or high) for answers from the dossiers, for which the AI "
        "only reads; only add-ons use this."
    ),
    "config.ai_claude.token_create": (
        "Day of the AI login on this computer (YYYY-MM-DD); empty = no early warning."
    ),
    "config.ai_claude.token_valid_days": "The AI login is valid for this many days.",
    "config.ai_claude.token_early_warning_days": (
        "A warning comes this many days before the login expires; 0 = no warning beforehand."
    ),
    "config.ai_claude.login_account": (
        "Email address of the AI account; the messages about the login name it, so that it is "
        "clear which account is meant. Empty = the messages name no account."
    ),
    "config.ai_claude.program": (
        "The program Claude Code: a name is searched in the search path, a path must exist as a "
        "file."
    ),
    "config.ai_claude.folder": (
        "In this folder the scan computer looks for the login file of Claude Code. It belongs to "
        "the user under whom the scan computer works."
    ),
    # Page of the admin interface
    "admin.page.ai_claude.title": "Claude Code",
    "admin.page.ai_claude.intro": "Works with a Claude subscription.",
    "admin.section.ai_claude.models.title": "Model and effort per task",
    "admin.section.ai_claude.models.text": (
        "Not every task needs the strongest model. Stronger models and higher effort work more "
        "thoroughly but use more of the quota. The defaults are our recommendation. For writing a "
        "dossier for the first time, the key facts, the parties and the keywords per document, "
        "each default is the most economical setting that gave a correct result in our test cases."
    ),
    "admin.row.ai_claude.models.initial_fill": "Write a dossier for the first time",
    "admin.row.ai_claude.models.update": "Update a dossier",
    "admin.row.ai_claude.models.key_facts": "Key facts",
    "admin.row.ai_claude.models.parties": "Parties",
    "admin.row.ai_claude.models.findings": "Sort contradictions",
    "admin.row.ai_claude.models.documents": "Keywords and facts per document",
    "admin.row.ai_claude.models.calibration": "Calibration",
    "admin.row.ai_claude.models.check": "Check a third-party text",
    "admin.row.ai_claude.models.inquiry": "Answers from the dossiers",
    "admin.column.ai_claude.models.model": "Model",
    "admin.column.ai_claude.models.effort": "Effort",
    "admin.section.ai_claude.login.title": "Login",
    "admin.section.ai_claude.login.text": (
        "The AI is logged in with an account, and this login expires at some point. With the "
        "date, the scan computer can warn in good time before the AI stops."
    ),
    "admin.label.ai_claude.login_account": "Account",
    "admin.label.ai_claude.token_create": "Logged in on",
    "admin.label.ai_claude.token_valid_days": "Login is valid for",
    "admin.unit.ai_claude.token_valid_days": "days",
    "admin.label.ai_claude.token_early_warning_days": "Warn beforehand",
    "admin.unit.ai_claude.token_early_warning_days": "days",
    "admin.label.ai_claude.program": "Program Claude Code",
    "admin.label.ai_claude.folder": "User's Claude folder",
}
