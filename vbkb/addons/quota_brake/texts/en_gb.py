"""British English display texts of the package `quota_brake`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Names of the limits, weekdays, time on another day
    "quota_brake.limit": "Limit {name}",
    "quota_brake.limit_name.week": "week",
    "quota_brake.weekday.0": "Mon",
    "quota_brake.weekday.1": "Tue",
    "quota_brake.weekday.2": "Wed",
    "quota_brake.weekday.3": "Thu",
    "quota_brake.weekday.4": "Fri",
    "quota_brake.weekday.5": "Sat",
    "quota_brake.weekday.6": "Sun",
    "quota_brake.time_other_day": "{weekday} {moment:%H:%M}",
    # Reasons of the release (`brake.decide`)
    "quota_brake.rejects": "{title}: the provider declines",
    "quota_brake.full": "{title} full: {state} used, limit {limit}",
    "quota_brake.outside_window": (
        "archived cases run only from {start}:00 to {end}:00 and on rest days"
    ),
    "quota_brake.outside_window_own": (
        "archived cases run only from {start}:00 to {end}:00 and on the free days set for archived "
        "cases"
    ),
    "quota_brake.silent": "the last AI session reported no quota level",
    "quota_brake.unknown_running": "no limit state known yet, AI sessions running: {running}",
    "quota_brake.week_limit": "{title}: {state} used, limit for archived cases {limit}",
    "quota_brake.share_5h": "{title}: {state} used, share for archived cases {limit}",
    "quota_brake.share_day": "archived cases today: {used} of the week used, daily share {limit}",
    # Display (`brake.display`)
    "quota_brake.display.title": "Quota brake",
    "quota_brake.display.limits": "Limits:",
    "quota_brake.display.no_limits": "Limits: no measurement yet",
    "quota_brake.display.without_measure": "- {title}: no measurement yet",
    "quota_brake.display.used": "{title}: {percent} used",
    "quota_brake.display.reset": "Reset {time}",
    "quota_brake.display.rejects": "The provider declines: no AI session until {time}",
    "quota_brake.display.expired": "- {title}: reset since {time}",
    "quota_brake.display.thresholds": (
        "Limits for archived cases: {share_5h} of the 5-hour window, {share_day} of the week per "
        "day, week up to {week_limit}"
    ),
    "quota_brake.display.day_share": "Archived cases today: {used} of {limit} of the week used",
    "quota_brake.display.legacy_runs": "Archived cases run",
    "quota_brake.display.legacy_stops": "Archived cases paused: {reason}",
    "quota_brake.display.legacy_stops_until": "Archived cases paused until {time}: {reason}",
    # Check message (`check`)
    "quota_brake.check.silent": (
        "The last AI session reported no quota level — without it the brake cannot hold anything "
        "back, so archived cases are paused. Staff questions and active cases go on. As soon as a "
        "session reports a level again, archived cases resume by themselves; if only archived "
        "cases are left, request a dossier to trigger one."
    ),
    # Settings
    "config.quota_brake.legacy_share_5h": (
        "Once this many percent of the 5-hour window are used, no session for archived cases "
        "starts until the window ends; everything used through the subscription counts. 0 = no "
        "sessions for archived cases once the subscription has reported a level."
    ),
    "config.quota_brake.legacy_share_day": (
        "Archived cases may use this many percent of the weekly limit per day; the day begins "
        "with the hours for archived cases, without hours of their own with the quiet window. 0 = "
        "no sessions for archived cases once the subscription has reported a level."
    ),
    "config.quota_brake.legacy_week_limit": (
        "Once this many percent of the weekly limit are used, no session for archived cases "
        "starts until the new week of the subscription begins; everything used through the "
        "subscription counts. 0 = no sessions for archived cases once the subscription has "
        "reported a level."
    ),
    # Command `vbkb ai-quota` (`command`)
    "quota_brake.cli.ai_quota.help": (
        "set the three numbers of the brake and the time window for the heavy work"
    ),
    "quota_brake.cli.ai_quota.show": "only show the warning and the valid values",
    "quota_brake.cli.ai_quota.config": (
        "use the config at this place instead of the one in the configuration folder next to the "
        "program"
    ),
    "quota_brake.command.ask_share_5h": "Share of archived cases in the 5-hour window, in percent",
    "quota_brake.command.ask_share_day": "Daily share of archived cases in the week, in percent",
    "quota_brake.command.ask_week_limit": "Weekly limit for archived cases, in percent",
    "quota_brake.command.numbers": (
        "Three numbers hold back archived cases: their share of the 5-hour window, their daily "
        "share of the week and the weekly limit at which they stop. They do not hold back staff "
        "questions and active cases."
    ),
    "quota_brake.command.heavy_work": "When should the heavy work run?",
    "quota_brake.command.ask_start": "Start, full hour (0–23)",
    "quota_brake.command.ask_end": "End, full hour (0–23)",
    "quota_brake.command.invalid": "Please enter a number from {smallest} to {largest}.",
    "quota_brake.command.valid": "Valid values:",
    "quota_brake.command.window": "Heavy work runs from {start}:00 to {end}:00",
    "quota_brake.command.legacy_window": (
        "Archived cases run from {start}:00 to {end}:00 and on the free days set for archived cases"
    ),
    "quota_brake.command.written": "Saved: {values}",
    "quota_brake.command.unchanged": "Nothing changed.",
    "quota_brake.command.later": (
        'Change it later with: {example} --reason "…" — takes effect from the next round.'
    ),
    "quota_brake.command.nothing_written": "Nothing written: {reason}",
    "quota_brake.command.not_chosen": (
        "this config does not use the brake or it cannot be loaded — run vbkb check first"
    ),
    # Page of the admin interface
    "admin.page.quota_brake.title": "Brake",
    "admin.page.quota_brake.intro": "Fixed limits for a Claude subscription.",
    "admin.section.quota_brake.limits.title": "Limits for archived cases",
    "admin.section.quota_brake.limits.text": (
        "Fixed upper limits, so that archived cases use only a part of your subscription. This "
        "does not hold back requests and active cases."
    ),
    "admin.label.quota_brake.legacy_share_5h": "In the 5-hour window up to",
    "admin.unit.quota_brake.legacy_share_5h": "%",
    "admin.label.quota_brake.legacy_share_day": "Per day at most",
    "admin.unit.quota_brake.legacy_share_day": "% of the week",
    "admin.label.quota_brake.legacy_week_limit": "Archived cases stop at",
    "admin.unit.quota_brake.legacy_week_limit": "% of the week",
}
