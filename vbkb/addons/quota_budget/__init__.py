"""The quota calculator `budget` (`ai.quota = budget`): whether an AI session may start, from
what the sessions cost against a daily and a monthly budget in US dollars.

The module directory loads it as `CALCULATOR` and puts it together with the chosen connector:

- `may_launch`: the rules of the budget (`budget.decide`) on the stored state, the budgets and
  the legacy window of the round.
- `record`: after every session the cost of the answer (`AiAnswer.cost`) goes to the state
  file, and after a successful one whether it reported a cost above 0.
- `check`: a fault while legacy is halted because the last successful session reported no cost.
- `display`: today and this month, spent of budget, and whether legacy runs (`budget.display`).
- `levels`: today and this month as numbers, with the share at which legacy stops.
- `refusal`: why no session at all starts now, if a budget is used up.
- `commands`: `vbkb ai-quota` (`command`).

Its texts are in the catalog `wording.CATALOG` per language, handed over at the extension point;
also the name and the sentence of the choice in the admin interface and the texts of its page
(`ADMIN_PAGE`).
"""

from datetime import datetime

from vbkb import domain
from vbkb.addons.quota_budget import budget, command, defaults, wording
from vbkb.base import clock
from vbkb.config import module_directory
from vbkb.rules import time_rule


def may_launch(
    settings, category: domain.AiCategory, size: int, task_type: str | None
) -> domain.AiRelease:
    """Yes, or no with time and reason — after the rules of the budget."""
    return budget.decide(
        category,
        budget.read(settings.start.work_dir),
        clock.now(),
        budget.budget(settings),
        budget.rest(settings),
        own_window=budget.own_window(settings),
    )


def record(settings, job: domain.AiJob, answer: domain.AiAnswer, begin: datetime) -> None:
    """Adds the cost of the session to the running day and month, and notes after a successful one
    whether it reported any."""
    budget.record(
        settings.start.work_dir,
        answer.cost,
        clock.now(),
        budget.rest(settings).start,
        succeeded=answer.error_type is None,
    )


def check(settings) -> tuple[domain.CheckFinding, ...]:
    """The halt of legacy as a fault, until a successful session reports a cost again or both
    budgets are without limit."""
    if not budget.halted(budget.read(settings.start.work_dir), budget.budget(settings)):
        return ()
    text = wording.text("quota_budget.check.silent")
    return (domain.CheckFinding(text=text, severity=domain.Severity.FAULT),)


def display(settings) -> str:
    """The calculator part for the AI page, heartbeat and quota report."""
    return budget.display(
        budget.read(settings.start.work_dir),
        clock.now(),
        budget.budget(settings),
        budget.rest(settings),
        own_window=budget.own_window(settings),
    )


def levels(settings) -> tuple[domain.QuotaLevel, ...]:
    """Today and this month, spent of budget; one without limit (-1) has no level, one of 0 is full
    without a time, since nothing is to be spent."""
    state = budget.read(settings.start.work_dir)
    now = clock.now()
    limits = budget.budget(settings)
    start = budget.rest(settings).start
    periods = (
        (
            "quota_budget.display.today",
            budget.spent_day(state, now, start),
            limits.day_usd,
            limits.legacy_share_day,
            time_rule.next_day(now, start),
        ),
        (
            "quota_budget.display.month",
            budget.spent_month(state, now),
            limits.month_usd,
            limits.legacy_month_limit,
            budget.next_month(now),
        ),
    )
    return tuple(
        domain.QuotaLevel(
            label=wording.text(key, spent=budget.dollars(spent), budget=budget.dollars(amount)),
            percent=round(spent / amount * budget.FULL, 2) if amount else budget.FULL,
            legacy_mark=mark,
            until=until if amount else None,
        )
        for key, spent, amount, mark, until in periods
        if amount != defaults.UNLIMITED
    )


def refusal(settings) -> str:
    """The reason that holds even a request: a budget used up or set to 0. Whether the provider
    declines is not known here."""
    return may_launch(settings, domain.AiCategory.REQUEST, 0, None).reason or ""


ADMIN_PAGE = domain.AdminPage(
    name=defaults.ADDON,
    into="quota",
    order=30,
    sections=(
        domain.AdminSection(
            name="budget",
            fields=(
                domain.AdminField(key=defaults.DAY_USD),
                domain.AdminField(key=defaults.MONTH_USD),
                domain.AdminField(key=defaults.LEGACY_SHARE_DAY),
                domain.AdminField(key=defaults.LEGACY_MONTH_LIMIT),
            ),
            condition=("ai.quota", defaults.NAME),
        ),
    ),
)

CALCULATOR = domain.QuotaCalculator(
    name=defaults.NAME,
    may_launch=may_launch,
    record=record,
    display=display,
    levels=levels,
    refusal=refusal,
    check=check,
    settings=defaults.SETTINGS,
    wording=wording.CATALOG,
    admin_page=ADMIN_PAGE,
    commands=(
        module_directory.AddonCommand(
            name=command.COMMAND,
            addon=defaults.ADDON,
            function=command.run,
            help=command.HELP,
            wording=wording.CATALOG,
        ),
    ),
)
