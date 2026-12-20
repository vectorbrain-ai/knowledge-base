"""British English display texts of the package `quota_brake`: only `TEXTS`, no code."""

TEXTS: dict[str, str] = {
    # Names of the limits, weekdays, time on another day
    "quota_brake.limit": "Limit {name}",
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
        "initial fill and legacy run only from {start}:00 to {end}:00 and on rest days"
    ),
    "quota_brake.unknown_running": "no limit state known yet, AI sessions running: {running}",
    "quota_brake.week_limit": "{title}: {state} used, limit for initial fill and legacy {limit}",
    "quota_brake.share_5h": "{title}: {state} used, share for initial fill and legacy {limit}",
    "quota_brake.share_day": (
        "initial fill and legacy today: {used} of the week used, daily share {limit}"
    ),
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
        "Limits for initial fill and legacy: {share_5h} of the 5-hour window, {share_day} of the "
        "week per day, week up to {week_limit}"
    ),
    "quota_brake.display.day_share": (
        "Initial fill and legacy today: {used} of {limit} of the week used"
    ),
    "quota_brake.display.legacy_runs": "Initial fill and legacy run",
    "quota_brake.display.legacy_stops": "Initial fill and legacy paused: {reason}",
    "quota_brake.display.legacy_stops_until": (
        "Initial fill and legacy paused until {time}: {reason}"
    ),
    # Settings
    "config.quota_brake.legacy_share_5h": (
        "Highest level of the 5-hour window, in percent, up to which initial fill and legacy start "
        "in the time window times.quiet_window_*; staff questions and updates always run."
    ),
    "config.quota_brake.legacy_share_day": (
        "Share of the week window, in percent, that initial fill and legacy may use per 24 hours "
        "from the start of the time window; staff questions and updates always run."
    ),
    "config.quota_brake.legacy_week_limit": (
        "Level of the week window, in percent, from which initial fill and legacy stop completely; "
        "staff questions and updates always run."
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
    "quota_brake.command.ask_share_5h": (
        "Share of initial fill and legacy in the 5-hour window, in percent"
    ),
    "quota_brake.command.ask_share_day": (
        "Daily share of initial fill and legacy in the week, in percent"
    ),
    "quota_brake.command.ask_week_limit": "Weekly limit for initial fill and legacy, in percent",
    "quota_brake.command.numbers": (
        "Three numbers hold back initial fill and legacy: their share of the 5-hour window, their "
        "daily share of the week and the weekly limit at which they stop. Staff questions and "
        "updates always run."
    ),
    "quota_brake.command.heavy_work": "When should the heavy work run?",
    "quota_brake.command.ask_start": "Start, full hour (0–23)",
    "quota_brake.command.ask_end": "End, full hour (0–23)",
    "quota_brake.command.invalid": "Please enter a number from {smallest} to {largest}.",
    "quota_brake.command.valid": "Valid values:",
    "quota_brake.command.window": "Heavy work runs from {start}:00 to {end}:00",
    "quota_brake.command.written": "Saved: {values}",
    "quota_brake.command.unchanged": "Nothing changed.",
    "quota_brake.command.later": (
        'Change it later with: {example} --reason "…" — takes effect from the next round.'
    ),
    "quota_brake.command.nothing_written": "Nothing written: {reason}",
    "quota_brake.command.not_chosen": (
        "this config does not use the brake or it cannot be loaded — run vbkb check first"
    ),
}
