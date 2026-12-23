"""The line `_Parts\\errors.md`: documents of a dossier the AI has given up.

Written by the program, never by the AI, and only while the documents step is given up; whether it
is, only the task list says. `align` brings the file in line with that, `clear` removes it as soon
as someone asks anew. Whoever changes the file rebuilds the page and the web page of the dossier;
if nothing changes, nothing is written.
"""

from pathlib import Path

from vbkb.base import log
from vbkb.config import settings
from vbkb.render import side_sheets
from vbkb.storage import dossier_parts, ledger
from vbkb.tasks import dossier_publish, task_list

_log = log.logger(__name__)


def align(
    round_: settings.Settings,
    book: ledger.Ledger,
    item: task_list.Item | task_list.DossierRef,
    *,
    switch: task_list.Switch,
    run: str | None = None,
) -> bool:
    """Writes the line if the documents step of the dossier is given up, otherwise removes it;
    `True` if something changed. If it cannot be said: `terms.Environment`, the file stays."""
    given_up = task_list.documents_given_up(round_, book, item.dossier_id, switch=switch, run=run)
    text = None
    if given_up is not None:
        text = side_sheets.errors(
            count=given_up.count, at=given_up.time.date(), reason=given_up.type
        )
    changed = _store(round_, item.dossier, item.dossier_id, text)
    if changed and given_up is not None:
        _log.warning("[AI] %s: documents failed twice — given up.", item.name)
    return changed


def clear(round_: settings.Settings, dossier: Path, *, dossier_id: str) -> bool:
    """Removes the line because someone asks anew; `True` if there was one."""
    return _store(round_, dossier, dossier_id, None)


def _store(round_: settings.Settings, dossier: Path, dossier_id: str, text: str | None) -> bool:
    if dossier_parts.read(dossier).errors == text and (
        text is not None or not dossier_parts.errors_there(dossier)
    ):
        return False
    lists = [round_.value("features.sidecar.file_name")] if round_.enabled("sidecar") else []
    values = dossier_publish.values(round_, lists=lists)
    dossier_publish.change(
        dossier,
        lambda _: dossier_parts.Change(texts={dossier_parts.ERRORS: text}),
        dossier_id=dossier_id,
        values=values,
    )
    dossier_publish.web_page(dossier, dossier_id=dossier_id, values=values)
    return True
