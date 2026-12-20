"""The quota calculator `budget` (`ai.quota = budget`): whether an AI session may start, from
what the sessions cost against a daily and a monthly budget in US dollars.

The module directory loads it as `CALCULATOR` and puts it together with the chosen connector:

- `may_launch`: the rules of the budget (`budget.decide`) on the stored state, the budgets and
  the time window of the round.
- `record`: after every session the cost of the answer (`AiAnswer.cost`) goes to the state
  file; unknown cost → nothing.
- `display`: today and this month, spent of budget, and whether legacy runs (`budget.display`).
- `commands`: `vbkb ai-quota` (`command`).

Its texts are in the catalog `wording.CATALOG` per language, handed over at the extension point.
"""

from datetime import datetime

from vbkb import domain
from vbkb.addons.quota_budget import budget, command, defaults, wording
from vbkb.base import clock
from vbkb.config import module_directory


def may_launch(settings, category: domain.AiCategory, size: int) -> domain.AiRelease:
    """Yes, or no with time and reason — after the rules of the budget."""
    return budget.decide(
        category,
        budget.read(settings.start.work_dir),
        clock.now(),
        budget.budget(settings),
        budget.rest(settings),
    )


def record(settings, job: domain.AiJob, answer: domain.AiAnswer, begin: datetime) -> None:
    """Adds the cost of the session to the running day and month."""
    budget.record(
        settings.start.work_dir,
        answer.cost,
        clock.now(),
        settings.value("times.quiet_window_start"),
    )


def display(settings) -> str:
    """The calculator part for the AI page, heartbeat and quota report."""
    return budget.display(
        budget.read(settings.start.work_dir),
        clock.now(),
        budget.budget(settings),
        budget.rest(settings),
    )


CALCULATOR = domain.QuotaCalculator(
    name=defaults.NAME,
    may_launch=may_launch,
    record=record,
    display=display,
    settings=defaults.SETTINGS,
    wording=wording.CATALOG,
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
