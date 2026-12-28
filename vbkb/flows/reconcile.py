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
4. Server: every volume listed once, with collection folders down to their cases, and the files
   directly in these folders counted; locked folders are in the list, they are not entered. If a
   volume or a collection folder is not readable, its type is "not checked" and gets no hit.
5. Memory: per type all dossiers with key, state and, from the manifest, series and archives; plus
   the units from the manifests and the twice-failed cases from the ledger. An
   access error at a dossier hits only that dossier (line in the header); an unreadable
   dossier folder makes its type "not checked", an unreadable ledger the list of
   failed cases.
6. The reconcile rules compute the hits; "since" and "new" come from the home page file of the
   previous night (if it is missing or broken, everything is new). One warning in the
   log per hit. The account of the file store is one line in the report header.
7. Write report and home page file, then keep only the newest `reconcile.report_keep`
   reports.

Only the report and the home page file are written; otherwise the reconciliation changes nothing in
memory, work folder and manifests.
"""

import contextlib
import dataclasses
import enum
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, log, processes
from vbkb.config import locations, module_directory, settings
from vbkb.render import reconcile_report, wording
from vbkb.rules import account_rule, name_rule, reconcile_rule, tally_rule
from vbkb.storage import dossier_key, dossier_parts, file_store, ledger, manifest, web_folder
from vbkb.tasks import alert, archives, case_read, dossier_assignment, overall_check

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
        self.listed: dict[locations.Volume, _List] = {}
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
        manifests = self.manifests()
        stock = self.stock(folder, manifests)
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
            account=self.account(manifests),
            account_limit=any(
                rule["without_number"] == "as_case" and not rule["only_text"]
                for rule in self.rules_of_sources
                if rule["type"] not in self.not_check
            ),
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
        their units carry there ("<volume> – <path>"). The loose files of an open volume are a
        folder too, but not in the number."""
        for source in self.location.sources:
            for volume in source.volumes:
                if volume not in self.listed:
                    self.listed[volume] = self.lists(volume)
        folder: list[reconcile_rule.ServerFolder] = []
        tally = 0
        for source in self.location.sources:
            rule = name_rule.source_from(self.rules_of_sources, source.type)
            if rule is None:
                continue
            own = [vol for vol in source.volumes if vol.type == source.type]
            for volume in source.volumes:
                items = self.listed[volume]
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
                preamble = f"{name_rule.volume_label(volume)} – " if own_name else ""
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
                if items.itself is not None and volume.type == source.type:
                    folder.append(
                        reconcile_rule.ServerFolder(
                            type=source.type,
                            rel_path=items.itself.rel_path,
                            path=items.itself.folder.path,
                            time=items.itself.folder.time,
                            identifier=items.itself.folder.identifier,
                        )
                    )
        return folder, tally

    def lists(self, volume: locations.Volume) -> "_List":
        """The folders of a volume: the first level, under collection folders of the own type down
        to their cases, and the number of files directly in each folder entered. Locked and excluded
        ones are in it (marked), they are not entered."""
        rule = name_rule.source_from(self.rules_of_sources, volume.type)
        checker = name_rule.checker(volume.type, volume.path, self.rules_of_sources, self.blocklist)
        items = _List()
        try:
            top = file_store.subfolder(volume.path)
            here = file_store.folder(volume.path)
            loose = len(case_read.loose_files(volume.path, round_=self.round))
        except domain.Environment as error:
            items.reason = log.error_text(error)
            _log.warning("[Reconcile] %s — %s not checked.", items.reason, volume.type)
            return items
        locked = checker is not None and checker(here)
        if rule is not None and rule["only_text"]:
            if loose:
                name = dossier_assignment.loose_name(volume)
                items.itself = _Entry(folder=here, rel_path=name, locked=locked)
        elif not locked:
            items.loose.append(
                reconcile_rule.LooseFiles(type=volume.type, rel_path="", count=loose)
            )
        for folder in top:
            locked = checker is not None and checker(folder)
            items.folder.append(_Entry(folder=folder, rel_path=folder.name, locked=locked))
            collect = None
            if rule is not None and not rule["only_text"]:
                collect = name_rule.collection_folder(folder.name, rule)
            if collect is not None and not locked:
                items.beneath(
                    volume.type, folder, folder.name, collect.depth, checker, round_=self.round
                )
        return items

    # --- Account --------------------------------------------------------------------------------

    def account(
        self, manifests: Mapping[str, manifest.StockEntry] | None
    ) -> account_rule.Account | None:
        """The account of all checked types, after everything else: only then is known which are
        not checked. The numbers of files come from the manifests; without them there is none."""
        if manifests is None:
            return None
        # Not by the full path: a manifest keeps the old one if only the volume has moved.
        cards: dict[tuple[str, str], list[int]] = defaultdict(list)
        for card in manifests.values():
            cards[(card.header.type, card.header.folder_name)].append(card.file_count)
        tally: Counter[str] = Counter()
        for volume, items in self.listed.items():
            for kind, name, pot in self.pots(volume, items):
                if kind in self.not_check:
                    continue
                own = cards[(kind, name)] if name is not None else []
                if pot is account_rule.Pot.LEFT_OVER:
                    tally["unknown_folders"] += 1
                elif own:
                    free = self.location.dossier_folder(kind) is None
                    # Each manifest once, also if two volumes have a folder of this name.
                    tally["free_files" if free else "case_files"] += own.pop()
                    tally["free_folders" if free else "cases"] += 1
                elif pot is account_rule.Pot.OUTSIDE:
                    tally["outside_folders"] += 1
                else:
                    tally["not_read_yet"] += 1
            if volume.type in self.not_check:
                continue
            rule = name_rule.source_from(self.rules_of_sources, volume.type)
            for entry in items.loose:
                pot = account_rule.loose(name_rule.parts(entry.rel_path), rule)
                if pot is account_rule.Pot.LEFT_OVER:
                    tally["loose_files"] += entry.count
        names = (field.name for field in dataclasses.fields(account_rule.Account))
        return account_rule.Account(**{name: tally[name] for name in names})

    def pots(
        self, volume: locations.Volume, items: "_List"
    ) -> Iterator[tuple[str, str | None, account_rule.Pot]]:
        """The folders of a volume that count: type and name in the manifests (no name for a locked
        one, whatever is still in memory) and pot. A collection folder and its intermediate levels
        never count, also if nothing below is read by itself: its cases do, one by one."""
        rule = name_rule.source_from(self.rules_of_sources, volume.type)
        # The source that reads the free folders of this volume, its own or that of `general`.
        units = next(
            (s for s in self.location.sources if s.dossier_folder is None and volume in s.volumes),
            None,
        )
        for entry in items.folder:
            members = name_rule.parts(entry.rel_path)
            verdict, _ = name_rule.place(members, rule)
            if verdict is None and not entry.locked:
                continue
            pot = account_rule.folder(
                members, rule, locked=entry.locked, free_folders_read=units is not None
            )
            assert pot is not None
            if entry.locked:
                yield volume.type, None, pot
            elif verdict is name_rule.Verdict.FREE_FOLDER and units is not None:
                unit_rule = name_rule.source_from(self.rules_of_sources, units.type)
                name = name_rule.unit(unit_rule, units, volume, entry.rel_path).name
                yield units.type, name, pot
            else:
                yield volume.type, entry.rel_path, pot
        if items.itself is not None:  # last: a real folder of the same name wins, as in reading in
            pot = account_rule.folder(
                (items.itself.rel_path,), rule, locked=items.itself.locked, free_folders_read=True
            )
            assert pot is not None
            yield volume.type, None if items.itself.locked else items.itself.rel_path, pot

    # --- Memory ---------------------------------------------------------------------------------

    def stock(
        self,
        folder: list[reconcile_rule.ServerFolder],
        manifests: Mapping[str, manifest.StockEntry] | None,
    ) -> reconcile_rule.Stock:
        return reconcile_rule.Stock(
            sources=self.rules_of_sources,
            blocklist=self.blocklist,
            folder=folder,
            dossiers=list(self.dossiers()),
            units=self.units(manifests),
            failures=self.failures(manifests),
            not_check=frozenset(self.not_check),
            loose=[entry for items in self.listed.values() for entry in items.loose],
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
    collection folders (type, path, reason) that could not be listed; `itself` is the volume if it
    is an open one with loose files, under the name of their free folder; `loose` are the files
    directly in the other volumes and in every collection folder entered."""

    folder: list[_Entry] = dataclasses.field(default_factory=list)
    itself: _Entry | None = None
    loose: list[reconcile_rule.LooseFiles] = dataclasses.field(default_factory=list)
    unreadable: list[tuple[str, str, str]] = dataclasses.field(default_factory=list)
    reason: str | None = None

    def beneath(
        self,
        kind: str,
        folder: file_store.Folder,
        rel_path: str,
        depth: int,
        checker: name_rule.Checker | None,
        *,
        round_: settings.Settings,
    ) -> None:
        if depth <= 0:
            return
        try:
            under = file_store.subfolder(folder.path)
            loose = len(case_read.loose_files(folder.path, round_=round_))
        except domain.Environment as error:
            reason = log.error_text(error)
            _log.warning(
                "[Reconcile] Collection folder unreadable: %s %s (%s)", kind, rel_path, reason
            )
            self.unreadable.append((kind, rel_path, reason))
            return
        self.loose.append(reconcile_rule.LooseFiles(type=kind, rel_path=rel_path, count=loose))
        for child in under:
            locked = checker is not None and checker(child)
            child_rel_path = f"{rel_path}/{child.name}"
            self.folder.append(_Entry(folder=child, rel_path=child_rel_path, locked=locked))
            if not locked:
                self.beneath(kind, child, child_rel_path, depth - 1, checker, round_=round_)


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
