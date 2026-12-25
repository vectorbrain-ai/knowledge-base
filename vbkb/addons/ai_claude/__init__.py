"""The Claude connector: the AI through the program `claude` and the subscription of the scan
computer.

The core loads it through `ai.connector` as `CONNECTOR`; the module directory composes it with
the quota calculator of `ai.quota`, which decides whether a session may start, records it and
fills the display. The connector itself knows only two calls:

- `launch`: starts `claude` (`call`) and translates the answer into text or error type. Besides,
  the answer reports what the session taught: the windows of the subscription as limits
  (`5h` with 5 hours, `week` with 7 days; state, reset and rejection as `claude` reported them),
  the model of the task type, the size sent in KB (`text_quantity_kb`) and the amount in dollars
  that `claude` calculated (`AiAnswer.calculated_cost`; also of a failed session, empty if none
  was reported). The subscription covers the session, so `AiAnswer.cost` stays empty. The
  dossier of the session stands in the job (`AiJob.dossier_id`). It keeps no state of its own.
- `check`: notices for the overall check — program or login missing, login about to expire or
  expired (`check`).

It recommends the quota calculator `brake` (`quota`); `vbkb ai-agent` sets it when this
connector is chosen. Its display texts (label in that choice, check notices) are in the
catalog `wording.CATALOG` per language, which it hands over at the extension point
(`wording=`). There are also the name and the sentence of the choice in the admin interface and
the texts of its page (`ADMIN_PAGE`).
"""

import dataclasses
from datetime import timedelta

from vbkb import domain
from vbkb.addons.ai_claude import call, check, defaults, output, wording
from vbkb.base import log
from vbkb.storage import working_copy

KB = 1024
_log = log.logger(__name__)
# Window of the subscription → its length (in the order the limits are reported)
LENGTH = {output.FIVE_HOURS: timedelta(hours=5), output.WEEK: timedelta(days=7)}


def launch(settings, job: domain.AiJob) -> domain.AiAnswer:
    """Starts a session; the answer carries the limits, the model, the size sent and the
    calculated cost."""
    run = call.launch(settings, job, dossier_id=job.dossier_id)
    try:
        sent_kb = text_quantity_kb(settings, job, job.dossier_id)
    except OSError as error:
        # The session is done: its answer counts more than the measured size.
        _log.warning("Size of the job not measured: %s", error)
        sent_kb = None
    return dataclasses.replace(
        run.answer,
        limits=limits(run.window),
        model=run.model_choice.model,
        sent_kb=sent_kb,
        calculated_cost=run.cost,
    )


def limits(window: dict[str, output.Window]) -> tuple[domain.AiLimit, ...]:
    """The reported windows as limits: state unchanged (a rejected window already comes as full
    from `output`), reset and rejection as reported, length per window."""
    return tuple(
        domain.AiLimit(
            name=name,
            used=window[name].state,
            reset=window[name].reset,
            rejected=window[name].reject,
            length=length,
        )
        for name, length in LENGTH.items()
        if name in window
    )


def text_quantity_kb(settings, job: domain.AiJob, dossier_id: str | None) -> int:
    """The job in KB (UTF-8, a started KB counts in full); for a dossier session together with the
    excerpt of the core documents in its working copy."""
    size = len(job.text.encode("utf-8"))
    if call.with_tool(job.task_type) and dossier_id is not None:
        folder = working_copy.folder(settings.start.work_dir, dossier_id)
        extract = folder / working_copy.CORE_DOCUMENTS
        if extract.is_file():
            size += extract.stat().st_size
    return -(-size // KB)


# The rows of the table on the page, in the order shown
_TASKS = (
    defaults.INITIAL_FILL,
    defaults.UPDATE,
    defaults.KEY_FACTS,
    defaults.PARTIES,
    defaults.DOCUMENTS,
    defaults.CALIBRATION,
    defaults.CHECK,
    defaults.INQUIRY,
)
# The usual levels, suggested on the page; the setting takes any text
_EFFORTS = ("low", "medium", "high")
_CHOSEN = ("ai.connector", defaults.NAME)
ADMIN_PAGE = domain.AdminPage(
    name=defaults.ADDON,
    into="ai",
    order=10,
    sections=(
        domain.AdminSection(
            name="models",
            fields=tuple(
                field
                for task in _TASKS
                for field in (
                    domain.AdminField(key=defaults.model_key(task)),
                    domain.AdminField(key=defaults.effort_key(task), suggestions=_EFFORTS),
                )
            ),
            rows=_TASKS,
            columns=("model", "effort"),
            condition=_CHOSEN,
        ),
        domain.AdminSection(
            name="login",
            fields=(
                domain.AdminField(key=defaults.LOGIN_ACCOUNT),
                domain.AdminField(key=defaults.TOKEN_CREATE),
                domain.AdminField(key=defaults.TOKEN_VALID_DAYS),
                domain.AdminField(key=defaults.TOKEN_EARLY_WARNING_DAYS),
                domain.AdminField(key=defaults.PROGRAM, advanced=True),
                domain.AdminField(key=check.FOLDER, advanced=True),
            ),
            condition=_CHOSEN,
        ),
    ),
)

CONNECTOR = domain.AiConnector(
    name=defaults.NAME,
    launch=launch,
    check=check.check,
    settings=(*defaults.SETTINGS, *check.SETTINGS),
    wording=wording.CATALOG,
    quota="brake",
    admin_page=ADMIN_PAGE,
)
