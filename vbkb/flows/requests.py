"""Inbox requests up to the result: find, "once more", read, report (`serve`, for both kinds).

Every request is called "once more" for its case. The folder is searched on the volumes as in the
run by hand (`run.find`). No folder: "gibt es nicht"; several: "mehrere Ordner" with all names
— both acknowledged, nothing read. Otherwise the case is read under the ingest lock
(`run.read_again`; computer of the request, its file name).

**Deep scan request** ("read this case now"): "läuft", read, "fertig" with the number of
documents, finally acknowledge.

**Dossier request**: "once more" only once per request, read; then "wartet" — the request stays
pending for the AI. It is served with a successful
read line whose `id` is higher than that of its `once_more` line; then the next round does not
read again and reports nothing anew. Its `once_more` line is only one that stands after the
acknowledgment of an earlier request with the same file name (`previous_receipt`); so a second
request for the same dossier reads anew. A folder without a case has no dossier: error,
acknowledged. What the AI makes of the request (pull due things forward, "ist aufbereitet") is
its business.

If ingest is occupied (run by hand), this and all further requests of the type stay pending,
without a message and without "once more" (reason `occupied`). If the reading fails (error,
environment or silently without result), "nicht möglich" with the technical detail stands there,
and the request is acknowledged. The result always stands before the acknowledgment in the notice
board. Afterwards the web pages of the ingested dossiers (byproduct). No AI process is started.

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
from collections.abc import Sequence
from datetime import datetime

from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, settings
from vbkb.flows import run
from vbkb.render import wording
from vbkb.rules import document_rule
from vbkb.storage import inbox, ledger
from vbkb.tasks import case_read, dossier_assignment, feedback, task_list, web_output

RUN_TYPES = {
    domain.RequestType.DEEP_SCAN: task_list.RUN_TYPE_DEEP_SCAN,
    domain.RequestType.HUB: run.RUN_TYPE_CASE,
}
OCCUPIED = "occupied"
# `who` of the `once_more` line if a broken request names no computer.
WITHOUT_COMPUTER = "unknown"

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Outcome(enum.StrEnum):
    """What happened to a request; all except `wait` and `ingest` are acknowledged."""

    FINISHED = "finished"  # deep scan request read
    WAIT = "wait"  # dossier request ingested, pending for the AI
    INGEST = "ingest"  # dossier request already ingested earlier, still pending
    NOT_FIND = "not_find"
    AMBIGUOUS = "ambiguous"
    ERROR = "error"


_LOCATED = frozenset({Outcome.WAIT, Outcome.INGEST})


@_fixed
class Served:
    """A served request. `hit`: the folder names for "ambiguous"; `reason`: the technical detail
    for "error"; `documents`: documents of the case for "finished"."""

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
    """What a pass over the requests of a type did. `reason`: why it did not serve to the end
    (`occupied`) — the other requests stay pending. `run`: the run identifier, empty without
    reading."""

    reason: str | None = None
    served: tuple[Served, ...] = ()
    run: str | None = None


def serve(round_: settings.Settings, kind: domain.RequestType) -> Result:
    """Serves the pending requests of `kind` in order of arrival. Reading happens in a run of its
    own (`RUN_TYPES`) that begins only if something is really read."""
    book = ledger.open_ledger(round_.start.log_folder)
    tasks = _Tasks(round_, book, kind)
    try:
        result = tasks.all()
    except (Exception, domain.RunImpossible) as error:
        tasks.run_finish(log.error_text(error))
        raise
    tasks.run_finish(None)
    return result


# --- AI part of the dossier request -------------------------------------------------------------


def dossier_running(round_: settings.Settings, request: domain.Request) -> None:
    """The AI begins with the sequence of the request: "läuft seit …"."""
    _ai_notify(round_, request, feedback.State.RUNNING)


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
    """The entry in the notice board; the validity of a waiting entry ("läuft") is renewed by the
    tick of the service."""
    now = clock.now()
    target = feedback.target(round_, now=now)
    feedback.notify(target, request, state, now=now, **more)


# --- The work on a request ----------------------------------------------------------------------


class _Occupied(Exception):
    """Ingest is occupied: this and the other requests stay pending."""


class _Tasks:
    def __init__(
        self,
        round_: settings.Settings,
        book: ledger.Ledger,
        kind: domain.RequestType,
    ) -> None:
        self.round = round_
        self.book = book
        self.kind = kind
        self.run_identifier: str | None = None
        self.location = locations.compose(round_)
        self.was_read: list[str] = []

    def all(self) -> Result:
        """Serves the pending requests. The machine is kept awake while they are served (with the
        web pages afterwards), not while looking for them: without a request it is not held."""
        served: list[Served] = []
        reason = None
        pending = inbox.requests(self.location.inbox, self.kind)
        with contextlib.ExitStack() as awake:
            if pending:
                awake.enter_context(processes.awake_held())
            for request in pending:
                try:
                    served.append(self.single(request))
                except _Occupied:
                    reason = OCCUPIED
                    _log.warning("Ingest is busy — requests wait until the next round.")
                    break
            self.afterwards()
        return Result(reason=reason, served=tuple(served), run=self.run_identifier)

    def single(self, request: domain.Request) -> Served:
        """One request up to its result; a dossier request then waits for the AI."""
        for_ai = self.kind is domain.RequestType.HUB
        folder = self.unique(request)
        if isinstance(folder, Served):
            return folder
        source = self.location.source(folder.type)
        if for_ai and (source is None or source.dossier_folder is None):
            reason = wording.text("request.none_dossier", folder=folder.folder_name)
            return self.result(request, Outcome.ERROR, reason=reason)
        assignment = self.assign(request, folder)
        if isinstance(assignment, Served):
            return assignment
        dossier_id = str(assignment.dossier_id)
        if for_ai and self.already_ingest(dossier_id, request):
            return Served(request=request, outcome=Outcome.INGEST, dossier_id=dossier_id)
        again = self.read(
            request,
            assignment,
            once_more=not for_ai or self.remark(dossier_id, request) is None,
        )
        if isinstance(again, Exception):
            _log.error("Request %s: not read (%s)", request.file, again, exc_info=again)
            reason = log.error_text(again)
            return self.result(request, Outcome.ERROR, dossier_id=dossier_id, reason=reason)
        case = again.manifest
        if case is None:
            reason = wording.text("request.not_ingest", folder=folder.folder_name)
            return self.result(request, Outcome.ERROR, dossier_id=dossier_id, reason=reason)
        self.was_read.append(dossier_id)
        if not for_ai:
            count = document_rule.count_documents(case.files)
            return self.result(request, Outcome.FINISHED, dossier_id=dossier_id, documents=count)
        self.notify(request, feedback.State.WAIT)
        _log.info("Dossier request %s: ingested, waiting for the AI.", request.file)
        return Served(request=request, outcome=Outcome.WAIT, dossier_id=dossier_id)

    def read(
        self,
        request: domain.Request,
        assignment: dossier_assignment.Assignment,
        *,
        once_more: bool,
    ) -> case_read.Result | Exception:
        """Reads the case under the ingest lock. Occupied: `_Occupied`, without writing anything."""
        lock = locks.take(run.lock_file(self.round.start.work_dir))
        if lock is None:
            raise _Occupied
        try:
            identifier = self.current_run_identifier()
            if self.kind is domain.RequestType.DEEP_SCAN:
                self.notify(request, feedback.State.RUNNING)
            return run.read_again(
                assignment,
                round_=self.round,
                book=self.book,
                run=identifier,
                who=request.computer or WITHOUT_COMPUTER,
                request=request.file,
                once_more=once_more,
            )
        finally:
            locks.release(lock)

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
        hit = run.find(self.round, self.location, request.case)
        if not hit:
            return self.result(request, Outcome.NOT_FIND)
        if len(hit) > 1:
            names = tuple(k.folder.folder_name for k in hit)
            return self.result(request, Outcome.AMBIGUOUS, hit=names)
        return hit[0].folder

    def assign(
        self, request: domain.Request, folder: dossier_assignment.Folder
    ) -> dossier_assignment.Assignment | Served:
        (assignment,) = dossier_assignment.assign([folder], round_=self.round, book=self.book)
        if assignment.dossier_id is None or assignment.dossier is None:
            reason = wording.text("run.not_assigned", reason=assignment.reason)
            return self.result(request, Outcome.ERROR, reason=reason)
        return assignment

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
        target = feedback.target(self.round, now=now)
        feedback.notify(target, request, state, now=now, **more)

    # --- Run ---

    def current_run_identifier(self) -> str:
        """The run identifier; the run begins only when something is really read."""
        if self.run_identifier is None:
            self.run_identifier = run.run_identifier(RUN_TYPES[self.kind])
            self.event(domain.Event.RUN_BEGIN, None)
        return self.run_identifier

    def run_finish(self, text: str | None) -> None:
        if self.run_identifier is not None:
            self.event(domain.Event.RUN_FINISH, text)

    def event(self, event: domain.Event, text: str | None) -> None:
        ledger.event_enter(
            self.book,
            process=domain.Process.SERVICE,
            event=event,
            run=self.run_identifier,
            run_type=RUN_TYPES[self.kind],
            text=text,
        )

    def afterwards(self) -> None:
        """The web pages of the ingested dossiers and the overview."""
        if self.was_read:
            what = wording.text("heartbeat.web_output")
            with log.by_product(what, __name__, log_as=run.WEB_OUTPUT), web_output.LOCK:
                web_output.maintain(self.round, book=self.book, process=self.was_read)
