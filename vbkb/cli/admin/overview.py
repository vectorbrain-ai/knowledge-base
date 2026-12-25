"""The data of the overview page of the admin interface: is the service running, what is wrong, how
full is the quota, what does the AI do, when does the computer wake, what was changed last.

`read` only collects what the program already determines and writes nothing: a missing ledger is
reported, never created, and an existing one is opened read-only, waits only briefly for a lock and
is closed again at the end (`ledger.open_read_only`). The result holds only values JSON knows,
times as in the files (`clock.time_fact`). Nothing here is a text of the interface: where something
is missing stands a code, and the page has the sentence for it.

Every part stands on its own. `problem` is `None` or `{"code", "detail"}`, the detail in the words
of the error; with a problem the part has no other entries. The codes:

- `config_unusable`: the config is missing or broken (then only the changes are left).
- `memory_missing`: the folder of the memory cannot be reached.
- `pulse_missing`, `pulse_unreadable`: the service has not written a sign of life yet, or it is
  not one.
- `ledger_missing`, `ledger_unreadable`: no ledger yet, or it is locked, broken, empty or
  incomplete.
- `ai_not_loaded`: a connector is chosen, but it or its calculator does not run (`vbkb check`
  says why).
- `failed`: anything else.

**Sign of life** (`alive`): the time in `_state.js` in the web folder. The service writes it with
every tick, and nobody else does. It is silent when that is longer ago than the `alarm_min` written
with it (`heartbeat.alarm_min` at that moment, so with the planned sleep) — the same comparison as
on the start page, so that both never contradict each other. Computed anew from now, the time slept
so far would be missing.
"""

import contextlib
import dataclasses
import threading
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

from vbkb import domain
from vbkb.base import clock, log, processes
from vbkb.config import locations, module_directory, settings, write
from vbkb.flows import ai_round
from vbkb.render import wording
from vbkb.rules import fault_state, time_rule
from vbkb.storage import ledger, web_folder
from vbkb.tasks import heartbeat, web_output

CHANGES_AT_MOST = 8

_T = TypeVar("_T")
_log = log.logger(__name__)


class _Missing(Exception):
    """Why a part has nothing to show: the code for the page, the text is the detail."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail)
        self.code = code


@dataclasses.dataclass(frozen=True)
class _Round:
    settings: settings.Settings
    directory: module_directory.Directory


def read(config: Path, lock: threading.Lock | None = None) -> dict[str, Any]:
    """The parts `alive`, `faults`, `quota`, `ai`, `next_wake` and `changes` for the config at this
    place, each with `problem` (see above).

    `lock` is held only while the config and its add-ons are read, which sets language and search
    path of the process; never while waiting for the ledger or reading the dossiers."""
    now = clock.now()
    with lock or contextlib.nullcontext():
        round_, no_round = _attempt(lambda: _round(config), impossible="config_unusable")
    book, no_book = None, no_round
    if round_ is not None:
        book, no_book = _attempt(lambda: _book(round_.settings))
    try:
        return _parts(config, now, (round_, no_round), (book, no_book))
    finally:
        if book is not None:
            ledger.close(book)


def _parts(
    config: Path,
    now: datetime,
    round_or_not: tuple[_Round | None, dict[str, str] | None],
    book_or_not: tuple[ledger.Ledger | None, dict[str, str] | None],
) -> dict[str, Any]:
    """The parts from the round and the ledger, or for each of them the problem why not."""
    round_, no_round = round_or_not
    book, no_book = book_or_not

    def with_round(content: Callable[[_Round], dict[str, Any]]) -> dict[str, Any]:
        return _part(lambda: content(round_)) if round_ is not None else {"problem": no_round}

    def with_book(content: Callable[[_Round, ledger.Ledger], dict[str, Any]]) -> dict[str, Any]:
        return with_round(lambda r: content(r, book)) if book is not None else {"problem": no_book}

    return {
        "alive": with_round(lambda r: _alive(r.settings, now)),
        "faults": with_book(lambda r, b: _faults(r.settings, b)),
        "quota": with_round(_quota),
        "ai": with_book(lambda r, b: _ai(r, b, now)),
        "next_wake": with_round(lambda r: _next_wake(r.settings, now)),
        "changes": _part(lambda: _changes(config)),
    }


# --- Every part on its own ----------------------------------------------------------------------


def _part(content: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    found, problem = _attempt(content)
    return {"problem": problem, **(found or {})}


def _attempt(
    work: Callable[[], _T], *, impossible: str = "failed"
) -> tuple[_T | None, dict[str, str] | None]:
    """The result, or none and the problem; `impossible` is the code for `RunImpossible`."""
    try:
        return work(), None
    except (domain.RunImpossible, Exception) as error:
        code = impossible if isinstance(error, domain.RunImpossible) else _code(error)
        if code == "failed":
            _log.warning("Part of the overview not readable (%s)", log.error_text(error))
        detail = str(error) if isinstance(error, _Missing) else log.error_text(error)
        return None, {"code": code, "detail": detail}


def _code(error: BaseException) -> str:
    if isinstance(error, _Missing):
        return error.code
    if isinstance(error, ledger.NotReadable):
        return "ledger_unreadable"
    return "failed"


# --- What the parts need ------------------------------------------------------------------------


def _round(config: Path) -> _Round:
    round_, directory = module_directory.read(settings.start(config))
    return _Round(settings=round_, directory=directory)


def _book(round_: settings.Settings) -> ledger.Ledger:
    """The ledger, only for reading; that it is not there yet has a code of its own."""
    path = round_.start.log_folder / ledger.FILE_NAME
    if not path.is_file():
        raise _Missing("ledger_missing", str(path))
    return ledger.open_read_only(round_.start.log_folder)


def _check_loaded(round_: _Round) -> None:
    """Raises if a connector is chosen but does not run: that is not "AI switched off"."""
    if round_.directory.connector is None and round_.settings.value("ai.connector"):
        raise _Missing("ai_not_loaded")


def _memory(round_: settings.Settings) -> Path:
    memory = locations.compose(round_).memory
    if not memory.is_dir():
        raise _Missing("memory_missing", str(memory))
    return memory


# --- The parts ----------------------------------------------------------------------------------


def _alive(round_: settings.Settings, now: datetime) -> dict[str, Any]:
    """`alive`, the `time` of the last sign of life and after how many minutes (`alarm_min`) its
    absence counts."""
    web = _memory(round_) / round_.value("dossier.web_folder")
    time, alarm_min = _sign_of_life(web)
    silent_s = now.timestamp() - time.timestamp()
    return {
        "alive": silent_s <= alarm_min * 60,
        "time": clock.time_fact(time),
        "alarm_min": alarm_min,
    }


def _sign_of_life(web: Path) -> tuple[datetime, float]:
    """Time and alarm threshold from `_state.js`."""
    path = web / web_folder.STATE
    try:
        content = web_folder.state_read(web)
        if content is None:
            raise _Missing("pulse_missing", str(path))
        time, alarm_min = clock.time_fact_read(content["time"]), content["alarm_min"]
    except (ValueError, TypeError, KeyError) as error:
        raise _Missing("pulse_unreadable", str(path)) from error
    if isinstance(alarm_min, bool) or not isinstance(alarm_min, int | float):
        raise _Missing("pulse_unreadable", str(path))
    return time, alarm_min


def _faults(round_: settings.Settings, book: ledger.Ledger) -> dict[str, Any]:
    """The open faults (`entries`), newest first, with `line` as the sentence of the start page;
    the cases given up (`failed`) and what is `running` as in the heartbeat. The heartbeat for the
    workstations leaves out what concerns only the administrator (`heartbeat.NOT_IN_PULSE`);
    here it belongs."""
    pulse = heartbeat.pulse_content(book, round_)
    open_ones = fault_state.open_ones(ledger.fault_event(book))
    entries = [
        {
            "trigger": trigger.value,
            "since": clock.time_fact(fault.since),
            "text": fault.text or "",
            "line": wording.incident_open(trigger, fault.text or "", fault.since),
        }
        for trigger, fault in sorted(
            open_ones.items(), key=lambda entry: entry[1].since, reverse=True
        )
    ]
    return {"entries": entries, "failed": pulse["failed"], "running": pulse.get("running")}


def _quota(round_: _Round) -> dict[str, Any]:
    """The levels of the calculator, its `refusal` (the sentence while the provider declines, empty
    if it does not, `None` if the calculator does not say) and always its `text`: it also says
    what no bar shows. No `calculator`: the AI is off."""
    _check_loaded(round_)
    connector, calculator = round_.directory.connector, round_.directory.calculator
    if connector is None or calculator is None:
        return {"calculator": None, "levels": [], "refusal": None, "text": ""}
    levels = connector.levels(round_.settings) if connector.levels is not None else ()
    refusal = connector.refusal(round_.settings) if connector.refusal is not None else None
    return {
        "calculator": calculator.name,
        "levels": [_plain(dataclasses.asdict(level)) for level in levels],
        "refusal": refusal,
        "text": connector.display(round_.settings),
    }


def _ai(round_: _Round, book: ledger.Ledger, now: datetime) -> dict[str, Any]:
    """The fields of the page "AI quota" (`web_pages.AiPage`)."""
    _check_loaded(round_)
    _memory(round_.settings)
    ai = heartbeat.Ai(
        connector=round_.directory.connector,
        lock=ai_round.lock_file(round_.settings.start.work_dir),
    )
    page = web_output.ai_page_content(round_.settings, book, ai, now)
    return _plain(dataclasses.asdict(page))


def _next_wake(round_: settings.Settings, now: datetime) -> dict[str, Any]:
    """The `time` of the next planned waking, or none and why (`without`): `continuous`
    operation, `not_set_up` (nothing wakes this computer) or `no_wake_time` (empty plan)."""
    if not time_rule.energy_saving(time_rule.quiet_rest(round_.value)):
        return {"time": None, "without": "continuous"}
    if not processes.wake_set_up():
        return {"time": None, "without": "not_set_up"}
    following = time_rule.next_wake(now, time_rule.wake_from(round_.value))
    if following is None:
        return {"time": None, "without": "no_wake_time"}
    return {"time": clock.time_fact(following), "without": None}


def _changes(config: Path) -> dict[str, Any]:
    changes = write.changes(config, CHANGES_AT_MOST)
    return {"entries": [_plain(dataclasses.asdict(change)) for change in changes]}


def _plain(value: Any) -> Any:
    """Only what JSON knows: times as text, tuples as lists."""
    if isinstance(value, datetime):
        return clock.time_fact(value)
    if isinstance(value, Mapping):
        return {key: _plain(entry) for key, entry in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(entry) for entry in value]
    return value
