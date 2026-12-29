"""The opencode connector: the AI through the program `opencode` with any model — a paid
provider, a local one or a free one.

The core loads it through `ai.connector` as `CONNECTOR`; the module directory composes it with
the quota calculator of `ai.quota`, which decides whether a session may start, records it and
fills the display. The connector itself knows two calls and its setup questions:

- `launch`: starts `opencode` (`call`) and translates the answer into text or error type.
  Besides, the answer reports what the session taught: the model of the task type, the size of
  the job in KB and the cost in dollars (sum over the steps; empty if opencode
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


def launch(settings, job: domain.AiJob) -> domain.AiAnswer:
    """Starts a session; the answer carries the model, the size sent and the cost."""
    answer = call.launch(settings, job, dossier_id=job.dossier_id)
    return dataclasses.replace(answer, sent_kb=job.size_kb)


# The rows of the table on the page, in the order shown
_TASKS = (
    defaults.INITIAL_FILL,
    defaults.UPDATE,
    defaults.KEY_FACTS,
    defaults.PARTIES,
    defaults.FINDINGS,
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
