"""Night reconciliation: every night in full and read-only, keep server folders against dossiers,
plus everything `vbkb check` reports, and write the report.

**Flow** (`running`, a process of its own, started by the task scheduler; no lock — the task
scheduler prevents two at once; it keeps the computer awake while it works, in energy saving
mode nothing else does):

1. Read the config with the keys of the chosen AI connector (module directory); if it is
   missing, the reconciliation is impossible.
2. Overall check (`vbkb check`): every message becomes a line in the report header, once, in
   the wording of the check.
3. Alert as in a round of the service: the check of the connector and due mails.
   The hits of the reconciliation itself never go by mail.
4. Server: every volume listed once, with collection folders down to their cases; locked
   folders are in the list, they are not entered. If a volume or a collection folder is
   not readable, its type is "not checked" and gets no hit.
5. Memory: per type all dossiers with key, state and, from the manifest, series and archives; plus
   the units from the manifests and the twice-failed cases from the ledger. An
   access error at a dossier hits only that dossier (line in the header); an unreadable
   dossier folder makes its type "not checked", an unreadable ledger the list of
   failed cases.
6. The reconcile rules compute the hits; "since" and "new" come from the home page file of the
   previous night (if it is missing or broken, everything is new). One warning in the
   log per hit.
7. Write report and home page file, then keep only the newest `reconcile.report_keep`
   reports.

Only the report and the home page file are written; otherwise the reconciliation changes nothing in
memory, work folder and manifests.
"""

import contextlib
import dataclasses
import enum
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, log, processes
from vbkb.config import locations, module_directory, settings
from vbkb.render import reconcile_report, wording
from vbkb.rules import name_rule, reconcile_rule, tally_rule
from vbkb.storage import dossier_key, dossier_parts, file_store, ledger, manifest, web_folder
from vbkb.tasks import alert, archives, overall_check

Load = Callable[[str], domain.AiConnector | None]

# Identifiers tied to a part of the dossier: if reading it fails, only this check is missing.
IDENTIFIER_KEY = ("NL-09",)
IDENTIFIER_STATE = ("NL-04", "NL-05")
IDENTIFIER_MANIFEST = ("NL-13", "NL-18", "NL-19")

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Outcome(enum.StrEnum):
    """How a reconciliation ended."""

    FINISHED = "finished"  # report and home page file written
    IMPOSSIBLE = "impossible"  # config or locations are missing
    FAILED = "failed"  # program error, or the report could not be written


@_fixed
class Result:
    """How the reconciliation ended, with a sentence for the output; for `FINISHED` the location
    of the report and the number of hits (of them new)."""

    outcome: Outcome
    notice: str
    report: Path | None = None
    hit: int = 0
    new: int = 0


def running(config: Path, *, load: Load) -> Result:
    """A full reconciliation with the config at this location; `load` loads the connector for the
    name from `ai.connector`."""
    try:
        start = settings.start(config)
        round_, directory = module_directory.read(start, ai_load=load)
        location = locations.compose(round_)
    except domain.RunImpossible as error:
        notice = str(error) or type(error).__name__
        _log.error("[Reconcile] does not start: %s", notice)
        return Result(outcome=Outcome.IMPOSSIBLE, notice=notice)
    awake = contextlib.ExitStack()
    try:
        awake.enter_context(processes.awake_held())
    except OSError as error:
        _log.warning(
            "[Reconcile] keeping the machine awake failed (%s); runs without.",
            log.error_text(error),
        )
    try:
        return _Night(round_, location, directory.connector, load).running()
    except domain.RunImpossible as error:
        notice = str(error) or type(error).__name__
        _log.error("[Reconcile] impossible: %s", notice)
        return Result(outcome=Outcome.IMPOSSIBLE, notice=notice)
    except Exception as error:
        notice = wording.text("reconcile.notice.failed", reason=_error_type(error))
        _log.error("[Reconcile] failed: %s", _error_type(error), exc_info=error)
        return Result(outcome=Outcome.FAILED, notice=notice)
    finally:
        try:
            awake.close()
        except OSError as error:
            _log.warning("[Reconcile] releasing the awake hold failed (%s).", log.error_text(error))


def _error_type(error: BaseException) -> str:
    return f"{type(error).__name__}: {log.error_text(error)}"


# --- One night ----------------------------------------------------------------------------------


class _Night:
    """Collects what the rules need and what stands in the report header."""

    def __init__(
        self,
        round_: settings.Settings,
        location: locations.Locations,
        connector: domain.AiConnector | None,
        load: Load,
    ) -> None:
        self.round = round_
        self.location = location
        self.connector = connector
        self.load = load
        self.rules_of_sources: Sequence[Any] = round_.value("storage.sources")
        self.blocklist: Sequence[Any] = round_.value("storage.blocklist")
        self.not_check: dict[str, str] = {}
        self.unreadable: list[tuple[str, str]] = []
        self.error: list[str] = []

    def running(self) -> Result:
        begin = clock.now().replace(microsecond=0)
        today = begin.date()
        _log.info("[Reconcile] starts (config %s).", self.round.start.config)
        self.overall_check()
        self.alert()
        started = clock.monotonic()
        folder, tally = self.server()
        duration_server = clock.monotonic() - started
        started = clock.monotonic()
        stock = self.stock(folder)
        hit = reconcile_rule.check(stock, today=today, word_according_to=wording.text)
        duration_dossiers = clock.monotonic() - started
        header = reconcile_report.Header(
            begin=begin,
            end=clock.now().replace(microsecond=0),
            duration_server=round(duration_server, 1),
            duration_dossiers=round(duration_dossiers, 1),
            folder=tally,
            dossiers=len(stock.dossiers),
            dossier_all=len(stock.dossiers),
            not_check=dict(self.not_check),
            unreadable=tuple(self.unreadable),
            error=tuple(self.error),
        )
        return self.write(header, hit, today)

    # --- Overall check and alert ------------------------------------------------------------------

    def overall_check(self) -> None:
        """Every message of `vbkb check` as a line in the header; if the check itself fails, one
        line for that, and the reconciliation goes on."""
        try:
            notices = overall_check.check(self.round.start.config, ai_load=self.load)
        except (Exception, domain.RunImpossible) as error:
            _log.error("[Reconcile] Overall check failed: %s", _error_type(error))
            notices = (
                domain.CheckFinding(
                    text=wording.text("reconcile.report.overall_check", reason=_error_type(error)),
                    severity=domain.Severity.FAULT,
                ),
            )
        for notice in notices:
            _log.warning("[Reconcile] vbkb check finding (%s).", notice.severity.value)
            self.error.append(wording.text("reconcile.report.check", text=notice.text))

    def alert(self) -> None:
        """The alert as in every round of the service; an error costs only it."""
        try:
            alert.run_round(self.round, connector=self.connector, process=domain.Process.RECONCILE)
        except (Exception, domain.RunImpossible) as error:
            _log.error("[Reconcile] Alert skipped: %s", _error_type(error))

    # --- Server ---------------------------------------------------------------------------------

    def server(self) -> tuple[list[reconcile_rule.ServerFolder], int]:
        """All listed folders per type and their number. Every volume is listed once; the
        source of the folders without a case sees the volumes of the other types under the name
        their units carry there ("<volume> – <path>")."""
        lists: dict[locations.Volume, _List] = {}
        for source in self.location.sources:
            for volume in source.volumes:
                if volume not in lists:
                    lists[volume] = self.lists(volume)
        folder: list[reconcile_rule.ServerFolder] = []
        tally = 0
        for source in self.location.sources:
            rule = name_rule.source_from(self.rules_of_sources, source.type)
            if rule is None:
                continue
            own = [vol for vol in source.volumes if vol.type == source.type]
            for volume in source.volumes:
                items = lists[volume]
                if items.reason is not None:
                    self.not_check.setdefault(source.type, items.reason)
                    continue
                for kind, rel_path, reason in items.unreadable:
                    if volume.type == source.type:
                        self.unreadable.append((kind, rel_path))
                    self.not_check.setdefault(source.type, reason)
                if volume.type == source.type:
                    tally += len(items.folder)
                    entries = items.folder
                    own_name = rule["only_text"] and volume != own[0]
                else:
                    # Locked folders of another type cover no unit.
                    entries = [e for e in items.folder if not e.locked]
                    own_name = True
                preamble = f"{volume.name or volume.path.name} – " if own_name else ""
                folder += [
                    reconcile_rule.ServerFolder(
                        type=source.type,
                        rel_path=preamble + e.rel_path,
                        path=e.folder.path,
                        time=e.folder.time,
                        identifier=e.folder.identifier,
                    )
                    for e in entries
                ]
        return folder, tally

    def lists(self, volume: locations.Volume) -> "_List":
        """The folders of a volume: the first level, under collection folders of the own type down
        to their cases. Locked and excluded ones are in it (marked), they are not entered."""
        rule = name_rule.source_from(self.rules_of_sources, volume.type)
        checker = name_rule.checker(volume.type, volume.path, self.rules_of_sources, self.blocklist)
        items = _List()
        try:
            top = file_store.subfolder(volume.path)
        except domain.Environment as error:
            items.reason = log.error_text(error)
            _log.warning("[Reconcile] %s — %s not checked.", items.reason, volume.type)
            return items
        for folder in top:
            locked = checker is not None and checker(folder)
            items.folder.append(_Entry(folder=folder, rel_path=folder.name, locked=locked))
            collect = None
            if rule is not None and not rule["only_text"]:
                collect = name_rule.collection_folder(folder.name, rule)
            if collect is not None and not locked:
                items.beneath(volume.type, folder, folder.name, collect.depth, checker)
        return items

    # --- Memory ---------------------------------------------------------------------------------

    def stock(self, folder: list[reconcile_rule.ServerFolder]) -> reconcile_rule.Stock:
        manifests = self.manifests()
        return reconcile_rule.Stock(
            sources=self.rules_of_sources,
            blocklist=self.blocklist,
            folder=folder,
            dossiers=list(self.dossiers()),
            units=self.units(manifests),
            failures=self.failures(manifests),
            not_check=frozenset(self.not_check),
        )

    def manifests(self) -> Mapping[str, manifest.StockEntry] | None:
        """The stock of the manifests; not readable: no units, their type is not checked."""
        try:
            return manifest.stock(self.location.work_dir)
        except OSError as error:
            detail = log.error_text(error)
            reason = wording.text("reconcile.report.manifests", reason=detail)
            _log.warning("[Reconcile] Manifests not readable: %s", detail)
            for source in self.location.sources:
                if source.dossier_folder is None:
                    self.not_check.setdefault(source.type, reason)
            return None

    def dossiers(self) -> Iterator[reconcile_rule.Dossier]:
        seen: set[Path] = set()
        for source in self.location.sources:
            folder = source.dossier_folder
            if folder is None or source.type in self.not_check or folder in seen:
                continue
            seen.add(folder)
            try:
                find = dossier_key.dossiers_of_type(folder, source.type)
            except OSError as error:
                detail = log.error_text(error)
                reason = wording.text(
                    "reconcile.report.dossier_folder", folder=str(folder), reason=detail
                )
                _log.warning(
                    "[Reconcile] Dossier folder unreadable: %s — %s not checked.",
                    detail,
                    source.type,
                )
                self.not_check[source.type] = reason
                continue
            for dossier in find:
                yield self.dossier(dossier)

    def dossier(self, folder: dossier_key.DossierFolder) -> reconcile_rule.Dossier:
        """A dossier for the rules. What cannot be read at it right now costs only the
        checks that depend on it and appears as a line in the header."""
        if folder.state is not dossier_key.KeyState.PRESENT:
            if folder.state is dossier_key.KeyState.NOT_OPENED:
                self.failed(IDENTIFIER_KEY, folder, folder.reason or "")
            return reconcile_rule.Dossier(
                type=folder.type,
                name=folder.dossier_name,
                key=reconcile_rule.KeyState(folder.state.value),
                reason=folder.reason,
            )
        key = folder.key
        assert key is not None
        try:
            state = dossier_parts.state_read(folder.dossier) or {}
        except Exception as error:
            self.failed(IDENTIFIER_STATE, folder, _error_type(error))
            return reconcile_rule.Dossier(
                type=folder.type,
                name=folder.dossier_name,
                key=reconcile_rule.KeyState.NOT_OPENED,
            )
        rows, archives_ = self.from_manifest(folder, key.dossier_id)
        return reconcile_rule.Dossier(
            type=folder.type,
            name=folder.dossier_name,
            dossier_id=key.dossier_id,
            number=key.number,
            rel_path=key.folder_name,
            path=str(key.path) if key.path is not None else None,
            identifier=key.folder_identifier,
            state_number=_text(state.get("num")),
            state_path=_text(state.get("folder_path")),
            excluded=_day(state.get("excluded")),
            folder_delete=_day(state.get("folder_delete")),
            rows=rows,
            archives=archives_,
        )

    def from_manifest(
        self, folder: dossier_key.DossierFolder, dossier_id: str
    ) -> tuple[tuple[reconcile_rule.Row, ...], tuple[reconcile_rule.Archive, ...]]:
        """Series and archives from the manifest of the dossier; without a manifest none."""
        try:
            case = manifest.read(self.location.work_dir, dossier_id)
        except Exception as error:
            self.failed(IDENTIFIER_MANIFEST, folder, _error_type(error))
            return (), ()
        if case is None:
            return (), ()
        rows = tuple(
            reconcile_rule.Row(
                folder=series.rel_path, pattern=series.pattern, without_text=series.without_text
            )
            for series in case.series_list
        )
        without_result = {file.rel_path for file in case.without_result}
        not_readable = archives.not_readable_prefix()
        archives_ = tuple(
            reconcile_rule.Archive(
                name=file.rel_path,
                entries=tuple(d.rel_path for d in case.files if d.archive == file.rel_path),
                readable=file.rel_path not in without_result
                and not (file.warning or "").startswith(not_readable),
            )
            for file in case.files
            if file.kind == archives.KIND
        )
        return rows, archives_

    def failed(
        self, identifiers: Sequence[str], folder: dossier_key.DossierFolder, reason: str
    ) -> None:
        line = wording.text(
            "reconcile.report.failed",
            identifiers=", ".join(identifiers),
            type=folder.type,
            name=folder.dossier_name,
            reason=reason,
        )
        _log.warning(
            "[Reconcile] Check %s failed at %s %s: %s",
            ", ".join(identifiers),
            folder.type,
            folder.dossier_name,
            reason,
        )
        self.error.append(line)

    def units(
        self, manifests: Mapping[str, manifest.StockEntry] | None
    ) -> list[reconcile_rule.FreeFolder]:
        """The units whose contents are in memory: each with manifest (ingest and
        clean-up create manifest and folder in memory together and remove them together)."""
        if manifests is None:
            return []
        return [
            reconcile_rule.FreeFolder(type=e.header.type, rel_path=e.header.folder_name)
            for e in manifests.values()
            if e.header.dossier is None
        ]

    def failures(
        self, manifests: Mapping[str, manifest.StockEntry] | None
    ) -> list[reconcile_rule.Failed] | None:
        """The twice-failed cases of the ingest; `None` if the ledger is not
        readable (then the list of failed cases is not checked)."""
        try:
            book = ledger.open_ledger(self.round.start.log_folder)
            attempts = ledger.attempts(book, types=[domain.AttemptType.CASE])
            once_more = ledger.once_more_lines(book)
        except domain.Environment as error:
            reason = log.error_text(error)
            _log.warning("[Reconcile] %s — failed cases not checked.", reason)
            self.not_check[reconcile_report.LEDGER] = reason
            return None
        types = {dossier_id: e.header.type for dossier_id, e in (manifests or {}).items()}
        return [
            reconcile_rule.Failed(
                folder_name=scenario.folder_name, type=types.get(scenario.dossier_id)
            )
            for scenario in tally_rule.failures(attempts=attempts, once_more=once_more)
        ]

    # --- Report ---------------------------------------------------------------------------------

    def write(
        self, header: reconcile_report.Header, hit: Sequence[reconcile_rule.Hit], today: date
    ) -> Result:
        web = self.location.memory / self.round.value("dossier.web_folder")
        web_folder.web_create(web)
        try:
            previous = reconcile_report.previous(web_folder.reconcile_read(web))
        except OSError as error:
            _log.warning(
                "[Reconcile] Last night's file not readable (%s) — everything counts as new.",
                log.error_text(error),
            )
            previous = None
        entries = reconcile_report.carry_forward(hit, previous)
        for entry in entries:
            finding = entry.finding
            _log.warning(
                "[Reconcile] %s %s %s",
                finding.identifier,
                finding.type,
                finding.topic,
            )
        location = web_folder.reconcile_write(
            web,
            today,
            reconcile_report.report(header, entries),
            reconcile_report.start_page_file(header, entries, web_folder.reconcile_ref(today)),
        )
        try:
            web_folder.reconcile_keep(web, self.round.value("reconcile.report_keep"))
        except OSError as error:
            _log.warning("[Reconcile] old reports not deleted: %s", log.error_text(error))
        new = sum(e.new for e in entries)
        notice = wording.text(
            "reconcile.notice.finished", hits=len(entries), new=new, location=location
        )
        _log.info("[Reconcile] finished: %d hits, %d new, report %s.", len(entries), new, location)
        return Result(
            outcome=Outcome.FINISHED, notice=notice, report=location, hit=len(entries), new=new
        )


# --- Lists of a volume ------------------------------------------------------------------------


@_fixed
class _Entry:
    folder: file_store.Folder
    rel_path: str
    locked: bool = False


@dataclasses.dataclass
class _List:
    """What a volume yielded: `reason` if it was itself not readable; `unreadable` are
    collection folders (type, path, reason) that could not be listed."""

    folder: list[_Entry] = dataclasses.field(default_factory=list)
    unreadable: list[tuple[str, str, str]] = dataclasses.field(default_factory=list)
    reason: str | None = None

    def beneath(
        self,
        kind: str,
        folder: file_store.Folder,
        rel_path: str,
        depth: int,
        checker: name_rule.Checker | None,
    ) -> None:
        if depth <= 0:
            return
        try:
            under = file_store.subfolder(folder.path)
        except domain.Environment as error:
            reason = log.error_text(error)
            _log.warning(
                "[Reconcile] Collection folder unreadable: %s %s (%s)", kind, rel_path, reason
            )
            self.unreadable.append((kind, rel_path, reason))
            return
        for child in under:
            locked = checker is not None and checker(child)
            child_rel_path = f"{rel_path}/{child.name}"
            self.folder.append(_Entry(folder=child, rel_path=child_rel_path, locked=locked))
            if not locked:
                self.beneath(kind, child, child_rel_path, depth - 1, checker)


# --- Values from the state --------------------------------------------------------------------


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _day(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
