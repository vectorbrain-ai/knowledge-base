"""Filter of the contradictions: the AI judges by the filter text of the company
(setting of the dossier) which open entries of the list are shown.

One session without tools via `ai_session`; its job holds only the filter text and the entries to
judge (`to_judge`). The judgements go into the list as it lies on disk, then the page and the web
page are built. An unusable answer changes nothing; the entries then stay visible, a judgement by
an earlier text hides none. Failing leaves no line "Nicht möglich" in the dossier and triggers no
circuit breaker 2.
"""

from collections.abc import Callable, Sequence

from vbkb import domain
from vbkb.base import log
from vbkb.config import settings
from vbkb.render import ai_jobs
from vbkb.rules import answer_lines, findings
from vbkb.storage import dossier_parts, human_task, ledger
from vbkb.tasks import ai_session, dossier_publish, task_list

TASK_TYPE = str(domain.AiStep.FINDINGS)

_log = log.logger(__name__)


def execute(
    round_: settings.Settings,
    book: ledger.Ledger,
    connector: domain.AiConnector | None,
    item: task_list.Item,
    *,
    run: str,
    names: Callable[[str], str],
) -> ai_session.Session | None:
    """The filter for the item; `None` if nothing is left to judge. Any other step is
    `ValueError`. Program errors pass on; the dossier then stands as before."""
    if item.end is not None or item.step is not domain.AiStep.FINDINGS:
        raise ValueError(f"not a filter step: {item.step!r}")
    text = round_.value("dossier.findings_filter")
    checksum = findings.filter_checksum(text)
    listed = _list(dossier_parts.read(item.dossier, [dossier_parts.FINDINGS]))
    notes = human_task.note_read(item.dossier, dossier_publish.notes_blocks())
    asked = findings.to_judge(listed, findings.marks(notes, listed), checksum)
    if not asked:
        return None

    def job() -> domain.AiJob:
        return domain.AiJob(task_type=TASK_TYPE, text=ai_jobs.findings_filter(asked, text=text))

    def evaluate(answer: str) -> None:
        judgements = answer_check(answer, asked, checksum, what=item.name)

        def calculate(today: dossier_parts.Parts) -> dossier_parts.Change:
            judged = findings.judge(_list(today), judgements)
            return dossier_parts.Change(parts={dossier_parts.FINDINGS: findings.dump(judged)})

        page = dossier_publish.values(round_)
        dossier_publish.change(item.dossier, calculate, dossier_id=item.dossier_id, values=page)
        dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=page)

    session = ai_session.execute(
        round_,
        book,
        connector,
        dossier_id=item.dossier_id,
        step=domain.AiStep.FINDINGS,
        inputs=item.inputs,
        category=item.category,
        run=run,
        job=job,
        evaluate=evaluate,
        names=names,
    )
    if session.result is not domain.Result.OK:
        _log.warning("[AI] %s: filter %s (%s).", item.name, session.result, session.reason)
    return session


def _list(parts: dossier_parts.Parts) -> tuple[findings.Finding, ...]:
    return findings.load(parts.parts[dossier_parts.FINDINGS])


def answer_check(
    answer: str, asked: Sequence[findings.Finding], checksum: str, *, what: str
) -> dict[str, findings.Judgement]:
    """The judgement per id; `what` names the answer in the log. An entry without a readable line is
    shown: without a judgement the step would be due again in every round. No closing line or
    nothing readable at all is `UnitError`."""
    was_read = answer_lines.read(answer, ai_jobs.FILTER_FIELDS, count=len(asked))
    if not was_read.end:
        raise domain.UnitError("no closing line: the answer broke off")
    said = {}
    for number, data in was_read.entries.items():
        line = data.get("show", {})
        word = line.get("show", "").strip("`*. ").casefold()
        # Stricter than `rules.facts_list.yes` on purpose: a no hides a contradiction.
        if word in ("yes", "no"):
            said[number] = findings.Judgement(
                show=word == "yes", reason=line["reason"], checksum=checksum
            )
    if not said:
        raise domain.UnitError("no readable judgement")
    if len(said) < len(asked):
        _log.warning(
            "[AI] %s: %d finding(s) without judgement — shown.", what, len(asked) - len(said)
        )
    shown = findings.Judgement(show=True, reason="", checksum=checksum)
    return {item.id: said.get(number, shown) for number, item in enumerate(asked, start=1)}
