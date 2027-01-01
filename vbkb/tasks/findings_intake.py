"""Enters the contradictions the workstations put into the inbox into the lists of their dossiers.

No AI and no attempt in the ledger: nothing is read in and nothing costs quota. Per file the
dossier is looked up by its ID, checksum and date of the documents come from the manifest (one not
read in yet counts with its path alone), and the rule recognizes what is already there.
Then the web page is built, and only then the file goes to `_done`: after an abort the repetition
enters the same again without a second entry.

A file that can never be entered (unusable, dossier unknown or excluded) goes to `_done` with a line
in the log that names the file, never its content. One that fails now (dossier locked, memory gone)
stays for the next round. An unusable entry costs only itself.

A judgement counts only with today's filter text; without it the entry is judged anew.
"""

import dataclasses
from collections.abc import Mapping
from pathlib import Path

from vbkb import domain
from vbkb.base import clock, log, rel_path_text
from vbkb.config import locations, settings
from vbkb.render import wording
from vbkb.rules import findings
from vbkb.storage import dossier_key, dossier_parts, inbox, manifest
from vbkb.tasks import dossier_publish

_log = log.logger(__name__)


def run(round_: settings.Settings) -> int:
    """Enters what lies in the inbox; result: the number of files entered. If the inbox or the
    keys of the dossiers cannot be read, that is an `OSError` and all files stay."""
    location = locations.compose(round_)
    files = inbox.findings(location.inbox)
    if not files:
        return 0
    directory = dossier_key.read_all(location)
    entered = 0
    unreachable: set[Path] = set()  # waiting for a lock once per round is enough
    for file in files:
        discovery = directory.dossiers.get(file.dossier_id) if file.dossier_id else None
        if discovery is None and file.dossier_id and directory.unreadable:
            _log.warning("Findings %s stay: its dossier may have an unreadable key.", file.file)
            continue
        if discovery is not None and discovery.dossier in unreachable:
            continue
        what = wording.text("heartbeat.findings")
        with log.by_product(what, __name__, log_as=f"findings {file.file}"):
            try:
                if discovery is None:
                    reason = "dossier unknown" if file.dossier_id else "unusable"
                    _log.warning("Findings %s not entered: %s.", file.file, reason)
                elif _enter(round_, discovery, file):
                    entered += 1
                inbox.findings_done(location.inbox, file)
            except OSError as error:
                if discovery is not None:
                    unreachable.add(discovery.dossier)
                _log.warning(
                    "Findings %s stay until the next round (%s)", file.file, log.error_text(error)
                )
    return entered


def _enter(
    round_: settings.Settings, discovery: dossier_key.Discovery, file: inbox.FindingFile
) -> bool:
    """Whether something of the file was entered."""
    dossier, dossier_id = discovery.dossier, discovery.key.dossier_id
    if (dossier_parts.state_read(dossier) or {}).get("excluded"):
        _log.warning("Findings %s not entered: dossier excluded.", file.file)
        return False
    new = _usable(round_, dossier_id, file)
    total = len(file.findings)
    if len(new) < total:
        _log.warning("Findings %s: %d of %d unusable.", file.file, total - len(new), total)
    if not new:
        return False
    name = dossier_parts.FINDINGS

    def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change:
        items = findings.insert(findings.load(parts.parts[name]), new)
        return dossier_parts.Change(parts={name: findings.dump(items)})

    values = dossier_publish.values(round_)
    dossier_publish.change(dossier, calculate, dossier_id=dossier_id, values=values)
    dossier_publish.web_page(dossier, dossier_id=dossier_id, values=values)
    return True


def _usable(
    round_: settings.Settings, dossier_id: str, file: inbox.FindingFile
) -> list[findings.Finding]:
    """The entries of the file, with only those fields a workstation may set."""
    case = manifest.read(round_.start.work_dir, dossier_id)
    documents = {entry.rel_path: entry for entry in case.files} if case else {}
    today = findings.filter_checksum(round_.value("dossier.findings_filter"))
    found_on = (file.time or clock.now()).date().isoformat()
    result = []
    for item in findings.load({"findings": file.findings}):
        # What the manifest knows is a file of the case: under Linux `1:50 Plan.pdf` is one,
        # though `beneath` takes `1:` for a drive.
        if not all(
            _rel_path(place, documents) in documents or rel_path_text.beneath(place.rel_path)
            for place in item.places
        ):
            continue
        result.append(
            dataclasses.replace(
                item,
                also=(),
                places=tuple(_place(place, documents) for place in item.places),
                found_by=file.computer or "",
                found_on=found_on,
                resolved=None,
                touched=None,
                filter=item.filter if findings.judged_by(item, today) else None,
            )
        )
    return result


def _place(place: findings.Place, documents: Mapping[str, domain.ManifestEntry]) -> findings.Place:
    """The place with what the manifest says about its document."""
    rel_path = _rel_path(place, documents)
    return dossier_publish.finding_place(rel_path, documents.get(rel_path), place.value)


def _rel_path(place: findings.Place, documents: Mapping[str, domain.ManifestEntry]) -> str:
    """The path as reported if the manifest knows it so, otherwise written with `/`."""
    if place.rel_path in documents:
        return place.rel_path
    return rel_path_text.with_slash(place.rel_path)
