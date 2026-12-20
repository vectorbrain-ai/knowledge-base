"""The opencode connector: the AI through the program `opencode` with any model — a paid
provider, a local one or a free one.

The core loads it through `ai.connector` as `CONNECTOR`; the module directory composes it with
the quota calculator of `ai.quota`, which decides whether a session may start, records it and
fills the display. The connector itself knows two calls and its setup questions:

- `launch`: starts `opencode` (`call`) and translates the answer into text or error type.
  Besides, the answer reports what the session taught: the model of the task type, the size sent
  in KB (`text_quantity_kb`) and the cost in dollars (sum over the steps; empty if opencode
  reported none). It reports no limits. Dossier of the session it takes from the running
  session of this process, which the core entered before the start (if it is not unambiguous,
  it stays empty). It keeps no state of its own.
- `check`: notices for the overall check — program or model missing, a free model, and what can
  lift the write boundary of the sessions from outside (`check`).
- `questions`: the model, asked by `vbkb ai-agent` after the choice (`questions`).

It recommends the quota calculator `budget` (`quota`), which counts in dollars; `vbkb ai-agent`
sets it when this connector is chosen. Its display texts (label in that choice, check notices,
questions) are in the catalog `wording.CATALOG`
per language, which it hands over at the extension point (`wording=`).
"""

import dataclasses
import os

from vbkb import domain
from vbkb.addons.ai_opencode import call, check, defaults, questions, wording
from vbkb.base import log
from vbkb.storage import ai_ledger, working_copy

KB = 1024
_log = log.logger(__name__)


def launch(settings, job: domain.AiJob) -> domain.AiAnswer:
    """Starts a session; the answer carries the model, the size sent and the cost."""
    run_end = ai_ledger.run_end(settings.start.work_dir)
    own = [session for session in run_end if session.process == os.getpid()]
    dossier_id = own[0].dossier_id if len(own) == 1 else None
    answer = call.launch(settings, job, dossier_id=dossier_id)
    try:
        sent_kb = text_quantity_kb(settings, job, dossier_id)
    except OSError as error:
        # The session is done: its answer counts more than the measured size.
        _log.warning("Size of the job not measured: %s", error)
        sent_kb = None
    return dataclasses.replace(answer, sent_kb=sent_kb)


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
    settings=defaults.SETTINGS,
    check=check.check,
    wording=wording.CATALOG,
    quota="budget",
    questions=questions.questions,
)
