"""The quota calculator `brake` (`ai.quota = brake`): whether an AI session may start, from three
thresholds and the limits the connector reported after each session.

The module directory loads it as `CALCULATOR` and puts it together with the chosen connector:

- `may_launch`: the rules of the brake (`brake.decide`) on the stored state, the thresholds and
  the legacy window of the round; running sessions from the running-session ledger.
- `record`: after every session the limits of the answer (`AiAnswer.limits`) go to the state
  file, the growth of a legacy session counted from the last state before its `begin`; the
  category of the session is that of the running session of this process (if it is not
  unambiguous, none).
- `check`: a fault while legacy is halted because the last successful session reported no limit
  with a level.
- `display`: the limits, the thresholds, the daily share and whether legacy runs (`brake.display`).
- `commands`: `vbkb ai-quota` (`command`).

Its texts are in the catalog `wording.CATALOG` per language, handed over at the extension point.
"""

import os
from datetime import datetime

from vbkb import domain
from vbkb.addons.quota_brake import brake, command, defaults, wording
from vbkb.base import clock
from vbkb.config import module_directory
from vbkb.storage import ai_ledger


def may_launch(settings, category: domain.AiCategory, size: int) -> domain.AiRelease:
    """Yes, or no with time and reason — after the rules of the brake."""
    work_dir = settings.start.work_dir
    return brake.decide(
        category,
        brake.read(work_dir),
        clock.now(),
        brake.thresholds(settings),
        brake.rest(settings),
        len(ai_ledger.run_end(work_dir)),
        own_window=brake.own_window(settings),
    )


def record(settings, job: domain.AiJob, answer: domain.AiAnswer, begin: datetime) -> None:
    """Notes the limits reported by the session in the state file, and after a successful one
    whether it reported any level."""
    work_dir = settings.start.work_dir
    own = [s for s in ai_ledger.run_end(work_dir) if s.process == os.getpid()]
    category = own[0].category if len(own) == 1 else None
    brake.record(
        work_dir,
        answer.limits,
        category,
        clock.now(),
        brake.rest(settings).start,
        begin,
        succeeded=answer.error_type is None,
    )


def check(settings) -> tuple[domain.CheckFinding, ...]:
    """The halt of legacy as a fault, until a successful session reports a level again."""
    if not brake.read(settings.start.work_dir).silent:
        return ()
    text = wording.text("quota_brake.check.silent")
    return (domain.CheckFinding(text=text, severity=domain.Severity.FAULT),)


def display(settings) -> str:
    """The calculator part for the AI page, heartbeat and quota report."""
    work_dir = settings.start.work_dir
    return brake.display(
        brake.read(work_dir),
        clock.now(),
        brake.thresholds(settings),
        brake.rest(settings),
        len(ai_ledger.run_end(work_dir)),
        own_window=brake.own_window(settings),
    )


CALCULATOR = domain.QuotaCalculator(
    name=defaults.NAME,
    may_launch=may_launch,
    record=record,
    display=display,
    check=check,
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
