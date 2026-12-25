"""The opencode connector: the AI through the program `opencode` with any model — a paid
provider, a local one or a free one.

The core loads it through `ai.connector` as `CONNECTOR`; the module directory composes it with
the quota calculator of `ai.quota`, which decides whether a session may start, records it and
fills the display. The connector itself knows two calls and its setup questions:

- `launch`: starts `opencode` (`call`) and translates the answer into text or error type.
  Besides, the answer reports what the session taught: the model of the task type, the size sent
  in KB (`text_quantity_kb`) and the cost in dollars (sum over the steps; empty if opencode
  reported none). It reports no limits. The dossier of the session stands in the job
  (`AiJob.dossier_id`). It keeps no state of its own.
- `check`: notices for the overall check — program or model missing, a free model, and what can
  lift the write boundary of the sessions from outside (`check`).
- `questions`: the model, asked by `vbkb ai-agent` after the choice (`questions`).

It recommends the quota calculator `budget` (`quota`), which counts in dollars; `vbkb ai-agent`
sets it when this connector is chosen. Its display texts (label in that choice, check notices,
questions) are in the catalog `wording.CATALOG`
per language, which it hands over at the extension point (`wording=`). There are also the name and
the sentence of the choice in the admin interface and the texts of its page (`ADMIN_PAGE`).
"""

import dataclasses

from vbkb import domain
from vbkb.addons.ai_opencode import call, check, defaults, questions, wording
from vbkb.base import log
from vbkb.storage import working_copy

KB = 1024
_log = log.logger(__name__)


def launch(settings, job: domain.AiJob) -> domain.AiAnswer:
    """Starts a session; the answer carries the model, the size sent and the cost."""
    answer = call.launch(settings, job, dossier_id=job.dossier_id)
    try:
        sent_kb = text_quantity_kb(settings, job, job.dossier_id)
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
_CHOSEN = ("ai.connector", defaults.NAME)
ADMIN_PAGE = domain.AdminPage(
    name=defaults.ADDON,
    into="ai",
    order=20,
    sections=(
        domain.AdminSection(
            name="model",
            fields=(
                domain.AdminField(key=defaults.MODEL),
                domain.AdminField(key=defaults.PROGRAM, advanced=True),
            ),
            condition=_CHOSEN,
        ),
        domain.AdminSection(
            name="tasks",
            fields=tuple(domain.AdminField(key=defaults.model_key(task)) for task in _TASKS),
            rows=_TASKS,
            columns=("model",),
            condition=_CHOSEN,
        ),
    ),
)

CONNECTOR = domain.AiConnector(
    name=defaults.NAME,
    launch=launch,
    settings=defaults.SETTINGS,
    check=check.check,
    wording=wording.CATALOG,
    quota="budget",
    questions=questions.questions,
    admin_page=ADMIN_PAGE,
)
