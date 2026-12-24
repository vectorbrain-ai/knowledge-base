"""Feedback: the entries in the notice board for requests — waiting, running, result.

Only with the building block `notices` (off means off: without `Target` neither an entry nor a
folder is created). It is written into every workstation that waits for the same case, plus the
workstation of the request. Entries have the schema of the notice window (`art`, `titel`,
`text`, `absender`, `zeit`, `gueltig_bis`, see `KIND` and following). Waiting entries (kind
`meldung`) carry a validity of three ticks (in energy saving mode after the next planned wake time,
the computer sleeps until then) and arise only in the service; results (kind `hinweis`) carry none
and always arise. A dossier request also waits for the AI: for the quota
(optionally until a time of day), because the AI is currently not reachable (kind `meldung`), or
because it is logged out or switched off (kind `stoerung`); these too carry a validity. The tick
renews the validity, fills in missing entries, replaces entries of switched-off building blocks,
removes orphaned waiting entries and clears away old results.

The result is there before the request is acknowledged: this module never acknowledges, the
caller does that afterwards. Nothing is stored except the entries themselves.
"""

import dataclasses
import enum
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, processes
from vbkb.config import locations, settings
from vbkb.render import side_sheets, wording
from vbkb.rules import time_rule
from vbkb.storage import inbox, notice_folder

# The schema of an entry is the one the notice window reads (mod `meldungen`, `format.ts`): its
# field names and kinds are an interface and stay German, independent of the language setting.
KIND = "art"
TITLE = "titel"
TEXT = "text"
SENDER = "absender"
TIME = "zeit"
VALID_UNTIL = "gueltig_bis"
NOTICE = "meldung"
HINT = "hinweis"
FAULT = "stoerung"
_FIXED = dataclasses.dataclass(frozen=True, kw_only=True)


class State(enum.StrEnum):
    """How far a request has got."""

    WAIT = "wait"
    RUNNING = "running"
    FINISHED = "finished"
    EMPTY = "empty"
    NOT_FIND = "not_find"
    ERROR = "error"
    DISABLED = "disabled"
    SEVERAL = "several"
    # Only for a dossier request: what it waits for at the AI (fault sheet 5.2).
    QUOTA = "quota"
    NOT_REACHABLE = "not_reachable"
    LOGOUT = "logout"
    AI_FROM = "ai_from"


_AI_WAIT = frozenset({State.QUOTA, State.NOT_REACHABLE, State.LOGOUT, State.AI_FROM})
_WAIT = frozenset({State.WAIT, State.RUNNING}) | _AI_WAIT
_AS_FAULT = frozenset({State.LOGOUT, State.AI_FROM})
# The line "Nicht möglich: … — <cause>." of an abandoned dossier; the workstation
# recognizes it by its start, here the wording "zweimal nicht geschafft — <cause>" is made of it.
_CAUSE_SEPARATOR = " — "


@_FIXED
class Target:
    """Where and how it is written. `wait`: whether waiting entries may arise (only in the
    service). `valid`: validity of a waiting entry, from the moment for which the target was
    formed; in energy saving mode it depends on that moment, so do not keep a target."""

    folder: Path
    lock: Path
    sender: str
    valid: timedelta
    wait: bool


@_FIXED
class Tick:
    """What a tick has done, in numbers."""

    backfill: int = 0
    renew: int = 0
    disabled: int = 0
    remove: int = 0


# --- Target -----------------------------------------------------------------------------------


def target(
    round_: settings.Settings, *, service: bool, now: datetime | None = None
) -> Target | None:
    """The target after the config, for entries written at `now` (default: `clock.now()`); without
    the building block `notices` none. A waiting entry is valid for three ticks, plus the time to
    the next planned wake time (`time_rule.until_wake`)."""
    if not round_.enabled("notices"):
        return None
    moment = clock.now() if now is None else now
    asleep = time_rule.until_wake(moment, round_.value, wake_set_up=processes.wake_set_up())
    inbox_location = locations.compose(round_).inbox
    choose = round_.value("features.notices.folder")
    folder = Path(inbox_location) / choose if choose else notice_folder.default(inbox_location)
    return Target(
        folder=folder,
        lock=notice_folder.lock_file(round_.start.work_dir),
        sender=round_.value("features.notices.sender") or wording.text("feedback.sender"),
        valid=timedelta(seconds=3 * round_.value("times.tick_s")) + asleep,
        wait=service,
    )


def target_from_heartbeat(block: Any, *, inbox_location: Path, work_dir: Path) -> Target | None:
    """The target after the block `notices` of the heartbeat, for a process other than the
    service. If the block is missing, is `{enabled: false}` or is unusable, there is no target."""
    if not isinstance(block, Mapping) or block.get("enabled") is not True:
        return None
    sender = block.get("sender")
    valid_min = block.get("valid_min")
    folder = block.get("folder")
    if not isinstance(sender, str) or not sender:
        return None
    if isinstance(valid_min, bool) or not isinstance(valid_min, int | float):
        return None
    if valid_min <= 0 or (folder is not None and not isinstance(folder, str)):
        return None
    return Target(
        folder=Path(inbox_location) / folder if folder else notice_folder.default(inbox_location),
        lock=notice_folder.lock_file(work_dir),
        sender=sender,
        valid=timedelta(minutes=valid_min),
        wait=True,
    )


# --- Notify -----------------------------------------------------------------------------------


def notify(
    target: Target | None,
    request: domain.Request,
    state: State,
    *,
    now: datetime,
    count: int = 0,
    folder: Sequence[str] = (),
    reason: str = "",
    since: datetime | None = None,
    until: datetime | None = None,
    account: str = "",
) -> int:
    """Writes the entry for the state of the request into every workstation that waits for this
    case, and into that of the request; result: number of entries written.

    `count`: documents at "fertig" of a deep scan (0 = was already complete). `folder`: the
    names at "mehrere". `reason`: the technical reason at "Fehler"; for a dossier the line
    "Nicht möglich: …" of the abandoned dossier. `since`: start at "läuft" (otherwise `now`).
    `until`: until when the quota is missing (empty: without time of day). `account`: where the
    confirmation of a new registration goes (empty: no sentence for it). Without a target, and for
    waiting states without service, nothing is written. The waiting reasons of the AI exist only
    for a dossier.
    """
    if state in _AI_WAIT and request.type is domain.RequestType.DEEP_SCAN:
        raise ValueError(f"'{state}' only exists for a dossier request")
    if target is None or (state in _WAIT and not target.wait):
        return 0
    words = _Words(
        count=count,
        folder=tuple(folder),
        reason=reason,
        since=since or now,
        until=until,
        account=account,
    )
    content = _content(target, request, state, now, words)
    identifiers = _identifiers(target, request)
    return sum(
        _write(target, identifier, request.type, request.case, content)
        for identifier in identifiers
    )


def _identifiers(target: Target, request: domain.Request) -> list[str]:
    """The workstation of the request and every one with a waiting entry for the same case."""
    identifiers = [request.workplace] if request.workplace else []
    for entry in notice_folder.own(target.folder):
        if (
            entry.type is request.type
            and entry.case == request.case
            and _is_wait(entry)
            and entry.identifier not in identifiers
        ):
            identifiers.append(entry.identifier)
    return identifiers


def _is_wait(entry: notice_folder.Entry) -> bool:
    return entry.content is not None and VALID_UNTIL in entry.content


def _write(
    target: Target, identifier: str, kind: domain.RequestType, case: str, content: dict[str, Any]
) -> int:
    try:
        written = notice_folder.write(target.folder, target.lock, identifier, kind, case, content)
    except ValueError:
        return 0  # a case that cannot be a file name has no entry
    return int(written)


@_FIXED
class _Words:
    """What goes into the title and text of an entry (see `notify`)."""

    count: int = 0
    folder: tuple[str, ...] = ()
    reason: str = ""
    since: datetime | None = None
    until: datetime | None = None
    account: str = ""


def _content(
    target: Target,
    request: domain.Request,
    state: State,
    now: datetime,
    words: _Words,
) -> dict[str, Any]:
    wait = state in _WAIT
    title, text = _word_according_to(request, state, words, now)
    kind = FAULT if state in _AS_FAULT else NOTICE if wait else HINT
    content: dict[str, Any] = {
        KIND: kind,
        TITLE: title,
        TEXT: text,
        SENDER: target.sender,
        TIME: _with_zone(now),
    }
    if wait:
        content[VALID_UNTIL] = _valid_until(target, now)
    return content


def _word_according_to(
    request: domain.Request, state: State, words: _Words, now: datetime
) -> tuple[str, str]:
    """Title and text; the words are in `wording`."""
    number = request.case
    deep_scan = request.type is domain.RequestType.DEEP_SCAN
    prefix = "deep_scan" if deep_scan else "dossier"
    count, folder, reason = words.count, words.folder, words.reason
    time = f"{words.since or now:%H:%M}"
    if state in _AI_WAIT:
        return _ai_wait(number, state, words, now)
    if state is State.WAIT:
        if deep_scan:
            return (
                wording.text("deep_scan.title_requested", number=number),
                wording.text("deep_scan.text_requested"),
            )
        return (
            wording.text("dossier.title_wait", number=number),
            wording.text("dossier.text_wait"),
        )
    if state is State.RUNNING:
        return (
            wording.text(f"{prefix}.title_running", number=number, time=time),
            wording.text(f"{prefix}.text_running"),
        )
    if state is State.FINISHED:
        title = wording.text(f"{prefix}.title_finished", number=number)
        if not deep_scan:
            return title, wording.text("dossier.text_finished")
        if count > 0:
            return title, wording.text("deep_scan.finished_count", count=count)
        return title, wording.text("deep_scan.finished_already_complete")
    if state is State.EMPTY:
        if deep_scan:
            raise ValueError("'empty' only exists for a dossier request")
        return wording.text("dossier.title_empty", number=number), wording.text(
            "dossier.text_empty"
        )
    if state is State.SEVERAL:
        return (
            wording.text("request.title_several_folder"),
            wording.text("request.several_folder", number=number, folder=", ".join(folder)),
        )
    title = wording.text(f"{prefix}.title_not_possible", number=number)
    if state is State.NOT_FIND:
        return title, wording.text("request.gives_it_not", number=number)
    if state is State.ERROR and not deep_scan:
        return title, _dossier_not_possible(reason)
    if state is State.ERROR:
        return title, wording.text("request.error", technology=wording.shortened(reason))
    return title, wording.text(f"{prefix}.disabled")


def _ai_wait(number: str, state: State, words: _Words, now: datetime) -> tuple[str, str]:
    """Title and text while a dossier request waits for the AI."""
    if state is State.QUOTA:
        if words.until is None:
            title = wording.text("dossier.title_quota", number=number)
        else:
            time = wording.time_of_day(words.until, now)
            title = wording.text("dossier.title_quota_until", number=number, time=time)
        return title, wording.text("dossier.quota")
    if state is State.NOT_REACHABLE:
        return (
            wording.text("dossier.title_ai_not_reachable", number=number),
            wording.text("dossier.ai_not_reachable"),
        )
    if state is State.LOGOUT:
        text = wording.text("dossier.logout")
        if words.account:
            text += " " + wording.text("dossier.logout_confirmation", account=words.account)
        return wording.text("dossier.title_logout", number=number), text
    return (
        wording.text("dossier.title_ai_disabled", number=number),
        wording.text("dossier.ai_disabled"),
    )


def _dossier_not_possible(reason: str) -> str:
    """The line "Nicht möglich" of a dossier: from the line of the abandoned dossier the cause
    ("die KI hat zu lange gebraucht"), after it the line itself as it stands in the dossier;
    without a reason a sentence without a gap; otherwise the technical reason (such as a
    reading in that failed)."""
    reason = reason.strip()
    if not reason:
        return wording.text("dossier.not_possible_without_reason")
    if reason.startswith(side_sheets.not_possible()) and _CAUSE_SEPARATOR in reason:
        cause = reason.rpartition(_CAUSE_SEPARATOR)[2].strip().rstrip(".").strip()
        if cause:
            sentence = wording.text("dossier.twice_failed", cause=wording.shortened(cause))
            line = wording.text("dossier.line_of_dossier", line=wording.shortened(reason))
            return f"{sentence} {line}"
    return wording.text("request.error", technology=wording.shortened(reason))


def _with_zone(moment: datetime) -> str:
    """ISO with zone; a time without zone counts as local time."""
    return moment.astimezone().isoformat(timespec="seconds")


def _valid_until(target: Target, now: datetime) -> str:
    """Added with zone, so that a change of summer time in between counts."""
    return _with_zone(now.astimezone() + target.valid)


def _local_time(text: object) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment.astimezone().replace(tzinfo=None) if moment.tzinfo else moment


# --- Tick -------------------------------------------------------------------------------------


def tick(
    target: Target | None,
    *,
    inbox_location: Path,
    now: datetime,
    active: Mapping[domain.RequestType, bool],
    retain: timedelta,
) -> Tick:
    """A tick of the service on the entries.

    `active`: whether the building block of the type is on (a missing type counts as on). Per
    request in the inbox: with the building block switched off the hint "nicht möglich —
    abgeschaltet", otherwise a missing entry of the workstation "wartet". Per waiting entry:
    without a request gone, otherwise the validity renewed (title and text stay). Results older
    than `retain` go away. Without a target (building block off) nothing happens.
    """
    if target is None:
        return Tick()
    backfill = disabled = 0
    jobs: dict[tuple[domain.RequestType, str], domain.Request] = {}
    for kind in domain.RequestType:
        for request in inbox.requests(inbox_location, kind):
            jobs.setdefault((kind, request.case), request)
            if not active.get(kind, True):
                disabled += _disabled(target, request, now)
            elif target.wait and request.workplace:
                backfill += _backfill(target, request, now)
    renew = remove = 0
    for entry in notice_folder.own(target.folder):
        if entry.content is None:
            continue
        if _is_wait(entry):
            if (entry.type, entry.case) not in jobs:
                remove += int(
                    notice_folder.delete(
                        target.folder, target.lock, entry.identifier, entry.type, entry.case
                    )
                )
            elif active.get(entry.type, True):
                renew += _renew(target, entry, now)
        else:
            remove += _old_ones_results(target, entry, now, retain)
    return Tick(backfill=backfill, renew=renew, disabled=disabled, remove=remove)


def _backfill(target: Target, request: domain.Request, now: datetime) -> int:
    """The entry "wartet" for the workstation if it has none for this case."""
    present = {(e.identifier, e.type, e.case) for e in notice_folder.own(target.folder)}
    if (request.workplace, request.type, request.case) in present:
        return 0
    content = _content(target, request, State.WAIT, now, _Words())
    return _write(target, str(request.workplace), request.type, request.case, content)


def _disabled(target: Target, request: domain.Request, now: datetime) -> int:
    """The hint "nicht möglich — abgeschaltet" for the workstation of the request and every waiting
    one; an entry already standing so stays as it is."""
    content = _content(target, request, State.DISABLED, now, _Words())
    existing = {
        e.identifier: e.content
        for e in notice_folder.own(target.folder)
        if e.type is request.type and e.case == request.case
    }
    written = 0
    for identifier in _identifiers(target, request):
        old = existing.get(identifier)
        if old is not None and all(
            old.get(field) == content[field] for field in (KIND, TITLE, TEXT)
        ):
            continue
        written += _write(target, identifier, request.type, request.case, content)
    return written


def _renew(target: Target, entry: notice_folder.Entry, now: datetime) -> int:
    content = dict(entry.content or {})
    content[VALID_UNTIL] = _valid_until(target, now)
    return _write(target, entry.identifier, entry.type, entry.case, content)


def _old_ones_results(
    target: Target, entry: notice_folder.Entry, now: datetime, retain: timedelta
) -> int:
    written = _local_time((entry.content or {}).get(TIME))
    if written is None or now - written <= retain:
        return 0
    return int(
        notice_folder.delete(target.folder, target.lock, entry.identifier, entry.type, entry.case)
    )
