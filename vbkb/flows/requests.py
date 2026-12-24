"""Inbox requests up to the result: find, "once more", ingest, deep read, report.

Every request is called "once more" for its case. The folder is searched on the volumes as in the
run by hand (number, folder name or dossier ID; locked and excluded folders do not exist,
`starting_at_year` and `only_known` do not apply); the dossier ID of a folder without a case is
known only to its manifest. No folder: "gibt es nicht"; several: "mehrere Ordner" with all names
— both acknowledged, nothing read.

**Deep scan request** (only with feature `deep_scan`; otherwise it stays pending, reason
`disabled`): under the ingest lock "once more" (computer of the request, its file name) and
re-ingest the case; then "läuft", read the case completely deep, "fertig" with the number of
documents, finally acknowledge. The lock of the deep scan trace is held by the caller
(`deep_scan_trace`), as is the run identifier.

**Dossier request**: under the ingest lock "once more" (once per request) and ingest the
case; then "wartet" — the request stays pending for the AI. It is served with a successful
read line whose `id` is higher than that of its `once_more` line; then the next round does not
read again and reports nothing anew. Its `once_more` line is only one that stands after the
acknowledgment of an earlier request with the same file name (`previous_receipt`); so a second
request for the same dossier reads anew. A folder without a case has no dossier: error,
acknowledged. What the AI makes of the request (pull due things forward, "ist aufbereitet") is
its business.

If ingest is occupied (run by hand), this and all further requests of the type stay pending,
without a message and without "once more" (reason `occupied`). If the ingest fails (error,
environment or silently without result) or the deep scan does, "nicht möglich" with the technical
detail stands there, and the request is acknowledged. The result always stands before the
acknowledgment in the notice board. Afterwards the web pages of the ingested dossiers (byproduct).
No full text is attached here and no AI process is started.

**AI part of the dossier request** (for the AI round): "läuft" while its sequence is being
worked on (`dossier_running`), back to "wartet" if the round stops before its end, or what it
waits for at the AI — quota, not reachable, logged out, switched off (`dossier_wait`), and the
end — "ist aufbereitet", "ist noch leer" or "nicht möglich" — with the acknowledgment after it
(`dossier_finish`). The AI round writes no `once_more` line; the one per request is written by
the service when ingesting.
"""

import contextlib
import dataclasses
import enum
from collections.abc import Callable, Sequence
from datetime import datetime

from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, settings
from vbkb.flows import run
from vbkb.render import wording
from vbkb.storage import inbox, ledger, manifest
from vbkb.tasks import case_read, deep_scan, dossier_assignment, feedback, web_output

DISABLED = "disabled"
OCCUPIED = "occupied"
# `who` of the `once_more` line if a broken request names no computer.
WITHOUT_COMPUTER = "unknown"

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Outcome(enum.StrEnum):
    """What happened to a request; all except `wait` and `ingest` are acknowledged."""

    FINISHED = "finished"  # deep scan read
    WAIT = "wait"  # dossier request ingested, pending for the AI
    INGEST = "ingest"  # dossier request already ingested earlier, still pending
    NOT_FIND = "not_find"
    AMBIGUOUS = "ambiguous"
    ERROR = "error"


_LOCATED = frozenset({Outcome.WAIT, Outcome.INGEST})


@_fixed
class Served:
    """A served request. `hit`: the folder names for "ambiguous"; `reason`: the technical detail
    for "error"; `documents`: documents done by the deep scan."""

    request: domain.Request
    outcome: Outcome
    dossier_id: str | None = None
    hit: tuple[str, ...] = ()
    reason: str | None = None
    documents: int = 0

    @property
    def acknowledged(self) -> bool:
        return self.outcome not in _LOCATED


@_fixed
class Result:
    """What a pass over the requests of a type did. `reason`: why it did not serve (`disabled`) or
    not to the end (`occupied`) — the other requests stay pending. `run`: the run identifier,
    empty without reading."""

    reason: str | None = None
    served: tuple[Served, ...] = ()
    run: str | None = None


def find(round_: settings.Settings, search: str) -> tuple[dossier_assignment.Folder, ...]:
    """The folders for number, folder name or dossier ID, by folder name; none: empty.

    The volumes count, not the manifests: a vanished folder is gone, a never-read one is there.
    A dossier ID that no key names may be that of a folder without a case; its path is in its
    manifest."""
    location = locations.compose(round_)
    hit = run.find(round_, location, search)
    if not hit:
        entry = manifest.stock(round_.start.work_dir).get(search.strip())
        if entry is not None:
            hit = tuple(
                k
                for k in run.find(round_, location, entry.header.folder_name)
                if k.folder.type == entry.header.type
            )
    return tuple(k.folder for k in hit)


# --- Deep scan requests -------------------------------------------------------------------------


def deep_scan_serve(
    round_: settings.Settings,
    *,
    book: ledger.Ledger,
    run: str,
    service: bool,
    meanwhile: Callable[[], object] | None = None,
) -> Result:
    """Serves the pending deep scan requests in order of arrival, in the run `run` of the deep scan
    trace. `service`: whether waiting entries ("läuft") may arise; `meanwhile` runs before every
    ingest and every deep scan."""
    if not round_.enabled("deep_scan"):
        return Result(reason=DISABLED)
    tasks = _Tasks(round_, book, service, meanwhile, run)
    return tasks.all(domain.RequestType.DEEP_SCAN, tasks.deep_scan)


# --- Dossier requests ---------------------------------------------------------------------------


def dossier_serve(
    round_: settings.Settings,
    *,
    service: bool,
    meanwhile: Callable[[], object] | None = None,
) -> Result:
    """Serves the pending dossier requests in order of arrival: ingest, "wartet". Reading happens in
    a run of type `case` that begins only if something is really read."""
    book = ledger.open_ledger(round_.start.log_folder)
    process = domain.Process.SERVICE if service else domain.Process.HAND
    tasks = _Tasks(round_, book, service, meanwhile, None, process)
    try:
        result = tasks.all(domain.RequestType.HUB, tasks.dossier)
    except (Exception, domain.RunImpossible) as error:
        tasks.run_finish(log.error_text(error))
        raise
    tasks.run_finish(None)
    return result


# --- AI part of the dossier request -------------------------------------------------------------


def dossier_running(round_: settings.Settings, request: domain.Request, *, since: datetime) -> None:
    """While the AI works on the sequence of the request: "läuft seit …"."""
    _ai_notify(round_, request, feedback.State.RUNNING, since=since)


def dossier_wait(
    round_: settings.Settings,
    request: domain.Request,
    state: feedback.State = feedback.State.WAIT,
    *,
    until: datetime | None = None,
) -> None:
    """The request is pending and waits: simply "wartet" (the round stopped before the end of the
    sequence) or what it waits for at the AI — `QUOTA` (optionally `until` a time),
    `NOT_REACHABLE`, `LOGOUT`, `AI_FROM`."""
    if state not in _AI_WAIT:
        raise ValueError(f"not a waiting state of a dossier request: {state!r}")
    _ai_notify(round_, request, state, until=until)


def dossier_finish(
    round_: settings.Settings,
    request: domain.Request,
    state: feedback.State,
    *,
    reason: str = "",
) -> None:
    """The end of the request (`FINISHED`, `EMPTY` or `ERROR` for "nicht möglich") in the notice
    board, then the acknowledgment — the result always stands before the acknowledgment."""
    if state not in _AI_ENDS:
        raise ValueError(f"not an end state of a dossier request: {state!r}")
    _ai_notify(round_, request, state, reason=reason)
    inbox.acknowledge(locations.compose(round_).inbox, request)
    _log.info("Dossier request %s: %s%s", request.file, state, f" — {reason}" if reason else "")


_AI_ENDS = frozenset({feedback.State.FINISHED, feedback.State.EMPTY, feedback.State.ERROR})
_AI_WAIT = frozenset(
    {
        feedback.State.WAIT,
        feedback.State.QUOTA,
        feedback.State.NOT_REACHABLE,
        feedback.State.LOGOUT,
        feedback.State.AI_FROM,
    }
)


def _ai_notify(
    round_: settings.Settings,
    request: domain.Request,
    state: feedback.State,
    **more: object,
) -> None:
    """The entry in the notice board. The AI round runs like the service as a process of its own,
    round after round, so it may write waiting entries ("läuft"); the validity is renewed by
    the tick of the service."""
    now = clock.now()
    target = feedback.target(round_, service=True, now=now)
    feedback.notify(target, request, state, now=now, **more)


# --- The work on a request ----------------------------------------------------------------------


class _Occupied(Exception):
    """Ingest is occupied: this and the other requests stay pending."""


class _Tasks:
    def __init__(
        self,
        round_: settings.Settings,
        book: ledger.Ledger,
        service: bool,
        meanwhile: Callable[[], object] | None,
        identifier: str | None,
        process: domain.Process | None = None,
    ) -> None:
        self.round = round_
        self.book = book
        self.meanwhile = meanwhile
        self.run_identifier = identifier
        self.process = process  # only if the run begins here
        self.own_run = False
        self.location = locations.compose(round_)
        self.service = service
        self.was_read: list[str] = []

    def all(
        self,
        kind: domain.RequestType,
        single: Callable[[domain.Request], Served],
    ) -> Result:
        """Serves the pending requests of `kind` with `single`. The machine is kept awake while
        they are served (with the web pages afterwards), not while looking for them: without a
        request it is not held."""
        served: list[Served] = []
        reason = None
        pending = inbox.requests(self.location.inbox, kind)
        with contextlib.ExitStack() as awake:
            if pending:
                awake.enter_context(processes.awake_held())
            for request in pending:
                try:
                    served.append(single(request))
                except _Occupied:
                    reason = OCCUPIED
                    _log.warning("Ingest is busy — requests wait until the next round.")
                    break
            self.afterwards()
        return Result(reason=reason, served=tuple(served), run=self.run_identifier)

    # --- Deep scan ---

    def deep_scan(self, request: domain.Request) -> Served:
        folder = self.unique(request)
        if isinstance(folder, Served):
            return folder
        assignment = self.assign(request, folder)
        if isinstance(assignment, Served):
            return assignment
        dossier_id = str(assignment.dossier_id)
        failed = self.ingest(request, assignment, once_more=True)
        if failed is not None:
            return self.result(request, Outcome.ERROR, dossier_id=dossier_id, reason=failed)
        begin = clock.now()
        self.notify(request, feedback.State.RUNNING, since=begin)
        self.checkmark()
        try:
            depth = deep_scan.scan(
                assignment, round_=self.round, book=self.book, run=str(self.run_identifier)
            )
        except Exception as error:
            _log.error("Deep scan %s: %s", request.case, error, exc_info=error)
            reason = log.error_text(error)
            return self.result(request, Outcome.ERROR, dossier_id=dossier_id, reason=reason)
        if not depth.scanned:
            reason = depth.reason or wording.text("run.twice_failed")
            return self.result(request, Outcome.ERROR, dossier_id=dossier_id, reason=reason)
        return self.result(
            request, Outcome.FINISHED, dossier_id=dossier_id, documents=depth.documents
        )

    # --- Dossier ---

    def dossier(self, request: domain.Request) -> Served:
        folder = self.unique(request)
        if isinstance(folder, Served):
            return folder
        source = self.location.source(folder.type)
        if source is None or source.dossier_folder is None:
            reason = wording.text("request.none_dossier", folder=folder.folder_name)
            return self.result(request, Outcome.ERROR, reason=reason)
        assignment = self.assign(request, folder)
        if isinstance(assignment, Served):
            return assignment
        dossier_id = str(assignment.dossier_id)
        if self.already_ingest(dossier_id, request):
            return Served(request=request, outcome=Outcome.INGEST, dossier_id=dossier_id)
        failed = self.ingest(request, assignment, once_more=False)
        if failed is not None:
            return self.result(request, Outcome.ERROR, dossier_id=dossier_id, reason=failed)
        self.notify(request, feedback.State.WAIT)
        _log.info("Dossier request %s: ingested, waiting for the AI.", request.file)
        return Served(request=request, outcome=Outcome.WAIT, dossier_id=dossier_id)

    def already_ingest(self, dossier_id: str, request: domain.Request) -> bool:
        """After the `once_more` line of this request there is a successful read line."""
        line = self.remark(dossier_id, request)
        if line is None:
            return False
        afterwards = ledger.attempts(
            self.book, dossier_id=dossier_id, types=[domain.AttemptType.CASE], to=line.id
        )
        return any(v.result is domain.Result.OK for v in afterwards)

    def remark(self, dossier_id: str, request: domain.Request) -> domain.OnceMore | None:
        """The last `once_more` line that this request wrote for the dossier: same file name and
        after the acknowledgment of an earlier request with this name."""
        lines = ledger.once_more_lines(self.book, dossier_id=dossier_id)
        acknowledged = request.previous_receipt
        own = [
            z
            for z in lines
            if z.request == request.file and (acknowledged is None or z.time > acknowledged)
        ]
        return own[-1] if own else None

    # --- shared steps ---

    def unique(self, request: domain.Request) -> dossier_assignment.Folder | Served:
        """Exactly one folder, otherwise the acknowledged request ("gibt es nicht", "mehrere")."""
        hit = find(self.round, request.case)
        if not hit:
            return self.result(request, Outcome.NOT_FIND)
        if len(hit) > 1:
            names = tuple(o.folder_name for o in hit)
            return self.result(request, Outcome.AMBIGUOUS, hit=names)
        return hit[0]

    def assign(
        self, request: domain.Request, folder: dossier_assignment.Folder
    ) -> dossier_assignment.Assignment | Served:
        (assignment,) = dossier_assignment.assign([folder], round_=self.round, book=self.book)
        if assignment.dossier_id is None or assignment.dossier is None:
            reason = wording.text("run.not_assigned", reason=assignment.reason)
            return self.result(request, Outcome.ERROR, reason=reason)
        return assignment

    def ingest(
        self,
        request: domain.Request,
        assignment: dossier_assignment.Assignment,
        *,
        once_more: bool,
    ) -> str | None:
        """Ingests the case under the ingest lock, after "once more" (for the deep scan always, for
        the dossier once per request). Result: the technical detail if it failed. Occupied:
        `_Occupied`, without writing anything."""
        dossier_id = str(assignment.dossier_id)
        lock = locks.take(run.lock_file(self.round.start.work_dir))
        if lock is None:
            raise _Occupied
        try:
            with processes.awake_held():
                identifier = self.current_run_identifier()
                if once_more or self.remark(dossier_id, request) is None:
                    ledger.once_more_enter(
                        self.book,
                        dossier_id=dossier_id,
                        who=request.computer or WITHOUT_COMPUTER,
                        request=request.file,
                    )
                    run.errors_clear(self.round, assignment)
                self.checkmark()
                try:
                    items = case_read.list_files(assignment.folder, round_=self.round)
                    was_read = case_read.read(
                        assignment, items, round_=self.round, book=self.book, run=identifier
                    )
                except Exception as error:
                    _log.error(
                        "Request %s: not ingested (%s)",
                        request.file,
                        error,
                        exc_info=error,
                    )
                    return log.error_text(error)
        finally:
            locks.release(lock)
        if not was_read.was_read:
            name = assignment.folder.folder_name
            return wording.text("request.not_ingest", folder=name)
        self.was_read.append(dossier_id)
        return None

    def result(
        self,
        request: domain.Request,
        outcome: Outcome,
        *,
        dossier_id: str | None = None,
        hit: Sequence[str] = (),
        reason: str | None = None,
        documents: int = 0,
    ) -> Served:
        """Reports the result and then acknowledges."""
        state = {
            Outcome.FINISHED: feedback.State.FINISHED,
            Outcome.NOT_FIND: feedback.State.NOT_FIND,
            Outcome.AMBIGUOUS: feedback.State.SEVERAL,
            Outcome.ERROR: feedback.State.ERROR,
        }[outcome]
        self.notify(request, state, count=documents, folder=hit, reason=reason or "")
        inbox.acknowledge(self.location.inbox, request)
        _log.info(
            "Request %s (%s): %s%s",
            request.file,
            request.type,
            outcome,
            f" — {reason}" if reason else "",
        )
        return Served(
            request=request,
            outcome=outcome,
            dossier_id=dossier_id,
            hit=tuple(hit),
            reason=reason,
            documents=documents,
        )

    def notify(self, request: domain.Request, state: feedback.State, **more: object) -> None:
        # Formed anew per entry: in energy saving mode the validity depends on the time of writing
        now = clock.now()
        target = feedback.target(self.round, service=self.service, now=now)
        feedback.notify(target, request, state, now=now, **more)

    def checkmark(self) -> None:
        if self.meanwhile is not None:
            self.meanwhile()

    # --- Run ---

    def current_run_identifier(self) -> str:
        """The run identifier; begins its own run only when something is really read."""
        if self.run_identifier is None:
            self.run_identifier = run.run_identifier(run.RUN_TYPE_CASE)
            self.own_run = True
            self.event(domain.Event.RUN_BEGIN, None)
        return self.run_identifier

    def run_finish(self, text: str | None) -> None:
        if self.own_run:
            self.event(domain.Event.RUN_FINISH, text)

    def event(self, event: domain.Event, text: str | None) -> None:
        ledger.event_enter(
            self.book,
            process=self.process or domain.Process.HAND,
            event=event,
            run=self.run_identifier,
            run_type=run.RUN_TYPE_CASE,
            text=text,
        )

    def afterwards(self) -> None:
        """The web pages of the ingested dossiers and the overview."""
        if self.was_read:
            what = wording.text("heartbeat.web_output")
            with log.by_product(what, __name__, log_as=run.WEB_OUTPUT):
                web_output.maintain(self.round, book=self.book, process=self.was_read)
