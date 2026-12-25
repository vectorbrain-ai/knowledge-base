"""British English display texts of the package `quota_budget`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Amounts, weekdays, time on another day
    "quota_budget.usd": "${amount:.2f}",
    "quota_budget.no_limit": "no limit",
    "quota_budget.weekday.0": "Mon",
    "quota_budget.weekday.1": "Tue",
    "quota_budget.weekday.2": "Wed",
    "quota_budget.weekday.3": "Thu",
    "quota_budget.weekday.4": "Fri",
    "quota_budget.weekday.5": "Sat",
    "quota_budget.weekday.6": "Sun",
    "quota_budget.time_other_day": "{weekday} {moment:%H:%M}",
    # Reasons of the release (`budget.decide`)
    "quota_budget.zero": "the daily or monthly budget is set to 0, so no AI session starts",
    "quota_budget.month_full": "monthly budget used up: {spent} of {budget}",
    "quota_budget.day_full": "daily budget used up: {spent} of {budget}",
    "quota_budget.silent": "the last AI session reported no cost",
    "quota_budget.outside_window": (
        "archived cases run only from {start}:00 to {end}:00 and on rest days"
    ),
    "quota_budget.outside_window_own": (
        "archived cases run only from {start}:00 to {end}:00 and on the free days set for archived "
        "cases"
    ),
    "quota_budget.legacy_day": (
        "archived cases stop at {share} of the daily budget: {spent} of {budget} spent today"
    ),
    "quota_budget.legacy_month": (
        "archived cases stop at {share} of the monthly budget: {spent} of {budget} spent this month"
    ),
    # Display (`budget.display`)
    "quota_budget.display.title": "AI budget",
    "quota_budget.display.today": "Today: {spent} of {budget}",
    "quota_budget.display.today_unlimited": "Today: {spent}, no limit",
    "quota_budget.display.month": "This month: {spent} of {budget}",
    "quota_budget.display.month_unlimited": "This month: {spent}, no limit",
    "quota_budget.display.legacy_runs": "Archived cases run",
    "quota_budget.display.legacy_waits": "Archived cases wait: {reason}",
    "quota_budget.display.legacy_waits_until": "Archived cases wait until {time}: {reason}",
    # Check message (`check`)
    "quota_budget.check.silent": (
        "The last AI session reported no cost — without it the budget cannot hold anything back, "
        "so archived cases are paused. Staff questions and active cases go on. If your model costs "
        "nothing, set the daily and monthly limit to -1. Otherwise archived cases resume by "
        "themselves as soon as a session reports a cost again; if only archived cases are left, "
        "request a dossier to trigger one."
    ),
    # Settings
    "config.quota_budget.day_usd": (
        "The AI sessions may cost this many US dollars per day, after that none starts until the "
        "next day; -1 = no limit, 0 = spend nothing, the AI stands still. The day begins with the "
        "hours for archived cases, without hours of their own with the quiet window."
    ),
    "config.quota_budget.month_usd": (
        "The AI sessions may cost this many US dollars per calendar month, after that none starts "
        "until the first of the next month; -1 = no limit, 0 = spend nothing, the AI stands "
        "still."
    ),
    "config.quota_budget.legacy_share_day": (
        "Once this many percent of the daily budget are used, no session for archived cases "
        "starts until the next day; 0 = no sessions for archived cases. The cost of all AI "
        "sessions counts; if the daily budget has no limit, this has no effect."
    ),
    "config.quota_budget.legacy_month_limit": (
        "Once this many percent of the monthly budget are used, no session for archived cases "
        "starts until the next month; 0 = no sessions for archived cases. The cost of all AI "
        "sessions counts; if the monthly budget has no limit, this has no effect."
    ),
    # Command `vbkb ai-quota` (`command`)
    "quota_budget.cli.ai_quota.help": (
        "set the daily and monthly AI budget and the time window for the heavy work"
    ),
    "quota_budget.cli.ai_quota.show": "only show the warning and the valid values",
    "quota_budget.cli.ai_quota.config": (
        "use the config at this place instead of the one in the configuration folder next to the "
        "program"
    ),
    "quota_budget.command.ask_day": "Daily budget in US dollars (-1 = no limit, 0 = spend nothing)",
    "quota_budget.command.ask_month": (
        "Monthly budget in US dollars (-1 = no limit, 0 = spend nothing)"
    ),
    "quota_budget.command.heavy_work": "When should the heavy work run?",
    "quota_budget.command.ask_start": "Start, full hour (0–23)",
    "quota_budget.command.ask_end": "End, full hour (0–23)",
    "quota_budget.command.invalid": "Please enter a number from {smallest} to {largest}.",
    "quota_budget.command.invalid_at_least": (
        "Please enter a number of {smallest} or more (0 = spend nothing), or -1 = no limit."
    ),
    "quota_budget.command.valid": "Valid values:",
    "quota_budget.command.window": "Heavy work runs from {start}:00 to {end}:00",
    "quota_budget.command.legacy_window": (
        "Archived cases run from {start}:00 to {end}:00 and on the free days set for archived cases"
    ),
    "quota_budget.command.written": "Saved: {values}",
    "quota_budget.command.unchanged": "Nothing changed.",
    "quota_budget.command.later": (
        'Change it later with vbkb set; {example} --reason "…" means no daily limit. '
        "Takes effect from the next round."
    ),
    "quota_budget.command.nothing_written": "Nothing written: {reason}",
    "quota_budget.command.not_chosen": (
        "this config does not use the budget or it cannot be loaded — run vbkb check first"
    ),
    # Page of the admin interface
    "admin.page.quota_budget.title": "Cost limit",
    "admin.page.quota_budget.intro": "Fixed budget in US dollars.",
    "admin.section.quota_budget.budget.title": "Budget",
    "admin.section.quota_budget.budget.text": (
        "This is what the AI may cost. Once the budget is used up, no session starts until the "
        "next day or month, not even for requests."
    ),
    "admin.label.quota_budget.day_usd": "Per day",
    "admin.unit.quota_budget.day_usd": "US dollars",
    "admin.label.quota_budget.month_usd": "Per month",
    "admin.unit.quota_budget.month_usd": "US dollars",
    "admin.label.quota_budget.legacy_share_day": "Archived cases up to",
    "admin.unit.quota_budget.legacy_share_day": "% of the daily budget",
    "admin.label.quota_budget.legacy_month_limit": "Archived cases stop at",
    "admin.unit.quota_budget.legacy_month_limit": "% of the monthly budget",
}
