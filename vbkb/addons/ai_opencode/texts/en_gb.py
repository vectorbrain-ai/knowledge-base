"""British English display texts of the package `ai_opencode`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Label in the choice of `vbkb ai-agent`
    "ai_opencode.agent_label": "opencode – any model: API key, local or free",
    # Hint on free models (setup questions, check)
    "ai_opencode.free_hint": (
        "Models with -free in their name and free providers send your data to a third-party "
        "server — use them only for test data."
    ),
    # Setup questions (`vbkb ai-agent`)
    "ai_opencode.questions.ask": "Model for all task types (provider/model, Enter keeps it)",
    "ai_opencode.questions.invalid": "Please enter the model as provider/model, without spaces.",
    "ai_opencode.questions.written": "Saved: {values}",
    "ai_opencode.questions.unchanged": "Model unchanged.",
    "ai_opencode.questions.nothing_written": "Nothing written: {reason}",
    "ai_opencode.questions.not_chosen": "this configuration does not use the opencode connector",
    "ai_opencode.questions.later": (
        'Change it later with: {example} <provider/model> --reason "…" — a model per task type '
        "with ai_opencode.<task type>.model; takes effect from the next round."
    ),
    # Check notices (`vbkb check`)
    "ai_opencode.check.program_missing": (
        "Program {program} not found — install opencode or enter its path with "
        'vbkb set {setting} <path> --reason "…"'
    ),
    "ai_opencode.check.no_model_all": (
        "No model entered — no AI session starts. Enter one with "
        'vbkb set {setting} <provider/model> --reason "…"'
    ),
    "ai_opencode.check.no_model": (
        "No model entered for: {task_types} — these AI sessions do not start. Enter one with "
        'vbkb set {setting} <provider/model> --reason "…" or per task type with '
        "ai_opencode.<task type>.model"
    ),
    "ai_opencode.check.free_model": "Free model entered ({models}): {hint}",
    "ai_opencode.check.managed": (
        "Central opencode configuration found ({place}) — it can lift the write boundary of the "
        "AI sessions"
    ),
    "ai_opencode.check.managed_rules": (
        "Central opencode configuration {place} sets permissions or agents — it can lift the "
        "write boundary of the AI sessions; remove these entries there"
    ),
    "ai_opencode.check.environment": (
        "{variables} set in the environment — the AI sessions clear it, but elsewhere it can "
        "override the opencode configuration"
    ),
    "ai_opencode.check.user_file_unreadable": (
        "The global opencode configuration cannot be read — provider entries are not taken "
        "over: {reason}"
    ),
    "ai_opencode.check.agents_skills": (
        "Skills in {folder} are also loaded into the AI sessions — keep skills elsewhere, for "
        "example in the configuration folder of opencode"
    ),
    # Reasons of a failed session (`call`) — fault "AI stopped", notice board
    "ai_opencode.reason.no_model": (
        'No model entered — enter one with `vbkb set {setting} <provider/model> --reason "…"`'
    ),
    "ai_opencode.reason.program_missing": "Program {program} not found",
    "ai_opencode.reason.start_failed": "Could not start {program}: {reason}",
    "ai_opencode.reason.limit": "Limit: {notice}",
    "ai_opencode.reason.unreachable": "Provider not reachable: {notice}",
    "ai_opencode.reason.no_route": "Model not available: {notice}",
    "ai_opencode.reason.login": "Login at the provider refused: {notice}",
    "ai_opencode.reason.error": "AI error: {notice}",
    "ai_opencode.reason.deadline": "Deadline of {deadline_s} s exceeded",
    "ai_opencode.reason.cut_off": "AI answer not finished (opencode: {word})",
    "ai_opencode.reason.no_answer": "no answer (exit code {return_value})",
    "ai_opencode.reason.no_answer_notice": "no answer (exit code {return_value}): {notice}",
    # Explanations of the settings (config reference, `vbkb config-reference`)
    "config.ai_opencode.model": (
        "Model for all task types, as opencode names it (provider/model); empty = no AI session "
        "starts."
    ),
    "config.ai_opencode.initial_fill.model": (
        "Model for the initial fill of a dossier (also refill and “Hello”); empty = "
        "ai_opencode.model."
    ),
    "config.ai_opencode.update.model": (
        "Model for the update of a dossier; empty = ai_opencode.model."
    ),
    "config.ai_opencode.key_facts.model": (
        "Model for the key facts from the facts of the documents; empty = ai_opencode.model."
    ),
    "config.ai_opencode.parties.model": (
        "Model for the parties from the occurrences; empty = ai_opencode.model."
    ),
    "config.ai_opencode.calibration.model": (
        "Model for the calibration; empty = ai_opencode.model."
    ),
    "config.ai_opencode.documents.model": (
        "Model for the keywords and facts per document; empty = ai_opencode.model."
    ),
    "config.ai_opencode.check.model": (
        "Model for the check of a third-party text (without tools); empty = ai_opencode.model."
    ),
    "config.ai_opencode.inquiry.model": (
        "Model for the inquiry from the memory (read only); empty = ai_opencode.model."
    ),
    "config.ai_opencode.program": (
        "The program opencode: a name is searched in the search path, a path must exist as a file."
    ),
}
