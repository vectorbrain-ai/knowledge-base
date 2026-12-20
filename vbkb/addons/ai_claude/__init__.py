"""The Claude connector: the AI through the program `claude` and the subscription of the scan
computer.

The core loads it through `ai.connector` as `CONNECTOR`; the module directory composes it with
the quota calculator of `ai.quota`, which decides whether a session may start, records it and
fills the display. The connector itself knows only two calls:

- `launch`: starts `claude` (`call`) and translates the answer into text or error type. Besides,
  the answer reports what the session taught: the windows of the subscription as limits
  (`5h` with 5 hours, `week` with 7 days; state, reset and rejection as `claude` reported them),
  the model of the task type and the size sent in KB (`text_quantity_kb`). Dossier of the
  session it takes from the running session of this process, which the core entered before the
  start (if it is not unambiguous, it stays empty). It keeps no state of its own.
- `check`: notices for the overall check — login missing, about to expire or expired,
  a permission rule in the Claude settings lifts the write protection of the dossier session
  (`check`).

It recommends the quota calculator `brake` (`quota`); `vbkb ai-agent` sets it when this
connector is chosen. Its display texts (label in that choice, check notices) are in the
catalog `wording.CATALOG` per language, which it hands over at the extension point
(`wording=`).
"""

import dataclasses
import os
from datetime import timedelta

from vbkb import domain
from vbkb.addons.ai_claude import call, check, defaults, output, wording
from vbkb.base import log
from vbkb.storage import ai_ledger, working_copy

KB = 1024
_log = log.logger(__name__)
# Window of the subscription → its length (in the order the limits are reported)
LENGTH = {output.FIVE_HOURS: timedelta(hours=5), output.WEEK: timedelta(days=7)}


def launch(settings, job: domain.AiJob) -> domain.AiAnswer:
    """Starts a session; the answer carries the limits, the model and the size sent."""
    run_end = ai_ledger.run_end(settings.start.work_dir)
    own = [session for session in run_end if session.process == os.getpid()]
    dossier_id = own[0].dossier_id if len(own) == 1 else None
    run = call.launch(settings, job, dossier_id=dossier_id)
    try:
        sent_kb = text_quantity_kb(settings, job, dossier_id)
    except OSError as error:
        # The session is done: its answer counts more than the measured size.
        _log.warning("Size of the job not measured: %s", error)
        sent_kb = None
    return dataclasses.replace(
        run.answer,
        limits=limits(run.window),
        model=run.model_choice.model,
        sent_kb=sent_kb,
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


CONNECTOR = domain.AiConnector(
    name=defaults.NAME,
    launch=launch,
    check=check.check,
    settings=(*defaults.SETTINGS, *check.SETTINGS),
    wording=wording.CATALOG,
    quota="brake",
)
