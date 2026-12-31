"""When a check with an interval in days has its turn again: judged by the day of its newest
report alone, so nothing needs to be remembered."""

from datetime import date


def due(last: date | None, *, today: date, every_days: int) -> bool:
    """Whether the check is due today; `last`: the day of the newest report, `None` without one."""
    return last is None or (today - last).days >= every_days
