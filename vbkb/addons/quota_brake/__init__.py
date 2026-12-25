"""The quota calculator `brake` (`ai.quota = brake`): whether an AI session may start, from three
thresholds and the limits the connector reported after each session.

The module directory loads it as `CALCULATOR` and puts it together with the chosen connector:

- `may_launch`: the rules of the brake (`brake.decide`) on the stored state, the thresholds and
  the legacy window of the round; running sessions from the running-session ledger.
- `record`: after every session the limits of the answer (`AiAnswer.limits`) go to the state
  file, the growth of a legacy session counted from the last state before its `begin`; the
  category of the session stands in the job (`AiJob.category`).
- `check`: a fault while legacy is halted because the last successful session reported no limit
  with a level.
- `display`: the limits, the thresholds, the daily share and whether legacy runs (`brake.display`).
- `levels`: every measured limit as a number, with the threshold at which legacy stops.
- `refusal`: the sentence of the display while the provider rejects a limit (`brake.refusal`).
- `commands`: `vbkb ai-quota` (`command`).

Its texts are in the catalog `wording.CATALOG` per language, handed over at the extension point;
also the name and the sentence of the choice in the admin interface and the texts of its page
(`ADMIN_PAGE`).
"""

from datetime import datetime

from vbkb import domain
from vbkb.addons.quota_brake import brake, command, defaults, wording
from vbkb.base import clock
from vbkb.config import module_directory
from vbkb.storage import ai_ledger


def may_launch(
    settings, category: domain.AiCategory, size: int, task_type: str | None
) -> domain.AiRelease:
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
    brake.record(
        work_dir,
        answer.limits,
        job.category,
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


def levels(settings) -> tuple[domain.QuotaLevel, ...]:
    """Every measured limit, shortest first: an expired one is empty, a rejected one without a
    reported level full. The mark is the share of the shortest limit or the limit of the longest
    (a single limit: the lower of both)."""
    state = brake.read(settings.start.work_dir)
    now = clock.now()
    thresholds = brake.thresholds(settings)
    result = []
    for name in sorted(state.limits, key=lambda n: (state.limits[n].length, n)):
        limit = state.limits[name]
        if limit.used is None and not limit.rejected:
            continue
        marks = []
        if name == brake.shortest(state):
            marks.append(thresholds.share_5h)
        if name == brake.longest(state):
            marks.append(thresholds.week_limit)
        expired = brake.expired(limit, now)
        used = brake.FULL if limit.used is None else limit.used
        result.append(
            domain.QuotaLevel(
                label=wording.text("quota_brake.limit", name=name),
                percent=0.0 if expired else used,
                legacy_mark=min(marks, default=None),
                until=None if expired else brake.limit_end(limit),
            )
        )
    return tuple(result)


def refusal(settings) -> str:
    """Until when the provider declines every session, or empty."""
    return brake.refusal(brake.read(settings.start.work_dir), clock.now())


ADMIN_PAGE = domain.AdminPage(
    name=defaults.ADDON,
    into="quota",
    order=20,
    sections=(
        domain.AdminSection(
            name="limits",
            fields=(
                domain.AdminField(key=defaults.LEGACY_SHARE_5H),
                domain.AdminField(key=defaults.LEGACY_SHARE_DAY),
                domain.AdminField(key=defaults.LEGACY_WEEK_LIMIT),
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
