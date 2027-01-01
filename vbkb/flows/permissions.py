"""Permissions check: reports whether the areas of this scan computer keep apart what must stay
apart, and who may open what. It changes nothing and is no part of reading in.

**Flow** (`running`, started by hand; `when_due`: started every day by a task, then it ends at once
if no area has `permissions.check_enabled` on or the newest report in the log folders of all areas
is younger than the smallest interval of those that have it on):

1. Read every config; the language is that of the first one. If one is not readable the check is
   impossible: half a comparison misleads.
2. The place of the report: `permissions` in the log folder of the first config. If the folder is
   missing, or lies in a memory or is read into one, the report goes to the screen only.
3. The three questions (`tasks.permissions_check`).
4. The full report as a file, the short one on the screen.

Names of folders and accounts never go to the log. With `when_due` the output is one line with the
counts of the report and its place, because the output of a task ends in a log. A volume or a memory
out of reach or a report that cannot be stored then ends the check with "impossible": otherwise it
would rest for the whole interval.
"""

import contextlib
import dataclasses
import enum
import os
from collections.abc import Sequence
from pathlib import Path

from vbkb import domain
from vbkb.base import catalog, clock, files, log, processes
from vbkb.config import load, module_directory
from vbkb.render import permissions_text, wording
from vbkb.rules import due
from vbkb.storage import permissions_folder
from vbkb.tasks import permissions_check

_log = log.logger(__name__)


class Outcome(enum.StrEnum):
    """How a permissions check ended."""

    FINISHED = "finished"  # whatever it found
    NOT_DUE = "not_due"  # only with `when_due`: switched off, or its turn is still to come
    IMPOSSIBLE = "impossible"


@dataclasses.dataclass(frozen=True, kw_only=True)
class Result:
    """How the check ended. `notice` is for the screen and names folders and accounts: it must not
    go to the log. With `when_due` it is one line without them."""

    outcome: Outcome
    notice: str
    report: permissions_text.Report | None = None


def running(
    configs: Sequence[Path],
    *,
    when_due: bool = False,
    ai_load: module_directory.Load | None = None,
) -> Result:
    """A full check of the areas of these configs. `when_due`: only if it is switched on and due;
    the computer then stays awake until it has ended."""
    if not when_due:
        return _running(configs, ai_load, when_due=False)
    try:
        return _running(configs, ai_load, when_due=True)
    except Exception as error:  # its text and the traceback can hold names
        _log.error("[Permissions] failed: %s", type(error).__name__)
        return _impossible(wording.text("permissions.notice.failed_by_interval"))


def _impossible(notice: str) -> Result:
    return Result(outcome=Outcome.IMPOSSIBLE, notice=notice)


# Same frame as `flows.structure_check._running`; why they are kept apart stands there.
def _running(
    configs: Sequence[Path], ai_load: module_directory.Load | None, *, when_due: bool
) -> Result:
    configs = _each_once(configs)
    values = []
    for number, config in enumerate(configs):
        try:
            values.append(load.load(config).values)
        except domain.RunImpossible as error:
            return _config_unreadable(config, error, when_due=when_due)
        if number == 0:
            catalog.use(values[0]["language"])
    if when_due:
        on = [one for one in values if one["permissions.check_enabled"]]
        if not on:
            notice = wording.text("permissions.notice.off")
            return Result(outcome=Outcome.NOT_DUE, notice=notice)
        every_days = min(one["permissions.check_every_days"] for one in on)
        if rest := _not_due([Path(one["machine.log_folder"]) for one in values], every_days):
            return Result(outcome=Outcome.NOT_DUE, notice=rest)
    areas = []
    for config in configs:
        try:
            areas.append(permissions_check.area(config, ai_load))
        except domain.RunImpossible as error:
            return _config_unreadable(config, error, when_due=when_due)
    log_folder = areas[0].location.log_folder
    no_place, notes = _no_place(areas, log_folder)
    if when_due and no_place is not None:
        return _impossible(no_place)
    with processes.awake_held() if when_due else contextlib.nullcontext():
        if when_due and (away := _out_of_reach(areas)):
            return _impossible(away)
        report = dataclasses.replace(permissions_check.check(areas), notes=notes)
        # Gone in between: the report would be full of gaps, and the interval would begin.
        if when_due and (away := _out_of_reach(areas)):
            return _impossible(away)
    if no_place is None:
        written, stored = _store(report, log_folder)
    else:
        written, stored = False, no_place
    if not when_due:
        notice = f"{permissions_text.text(report, full=False)}\n\n{stored}"
        return Result(outcome=Outcome.FINISHED, notice=notice, report=report)
    if not written:
        return _impossible(stored)
    open_ = wording.text("permissions.report.not_checkable", count=report.not_checkable)
    notice = f"{permissions_text.counts(report)} {open_} {stored}"
    return Result(outcome=Outcome.FINISHED, notice=notice, report=report)


def _out_of_reach(areas: Sequence[permissions_check.Area]) -> str | None:
    """The sentence that a volume or a memory is out of reach, without its name; else `None`."""
    if permissions_check.volume_out_of_reach(areas):
        return wording.text("permissions.notice.volume_out_of_reach")
    if permissions_check.memory_out_of_reach(areas):
        return wording.text("permissions.notice.memory_out_of_reach")
    return None


def _each_once(configs: Sequence[Path]) -> list[Path]:
    """The same config named twice would overlap with itself everywhere."""
    names: dict[str, Path] = {}
    for config in configs:
        names.setdefault(os.path.normcase(os.path.realpath(config)), config)
    return list(names.values())


def _config_unreadable(config: Path, error: domain.RunImpossible, *, when_due: bool) -> Result:
    """Which config stops the check; by the interval without the reason, which can quote names."""
    if when_due:
        return _impossible(wording.text("permissions.notice.config_by_interval", config=config))
    reason = str(error) or type(error).__name__
    return _impossible(wording.text("permissions.notice.config", config=config, reason=reason))


def _not_due(log_folders: Sequence[Path], every_days: int) -> str | None:
    """The sentence why it is not the turn of the check yet; `None` if it is due."""
    today = clock.now().date()
    days = [permissions_folder.newest(folder, today) for folder in log_folders]
    last = max((day for day in days if day is not None), default=None)
    if last is None or due.due(last, today=today, every_days=every_days):
        return None
    return wording.text("permissions.notice.not_due", last=last.isoformat(), days=every_days)


# --- The full report ----------------------------------------------------------------------------


def _no_place(
    areas: Sequence[permissions_check.Area], log_folder: Path
) -> tuple[str | None, tuple[str, ...]]:
    """Why the report cannot be stored, `None` if it can, and what it has to say about its place.
    Tried before the check, which can take long."""
    if not os.path.isdir(files.long(log_folder)):
        return wording.text("permissions.notice.no_log_folder", folder=log_folder), ()
    in_a_memory = permissions_check.in_a_memory(areas, log_folder)
    if in_a_memory:
        return wording.text("permissions.notice.log_folder_in_memory", folder=log_folder), ()
    try:
        permissions_folder.prepare(log_folder)
    except OSError as error:
        return _not_written(log_folder, error), ()
    if in_a_memory is None:
        return None, (wording.text("permissions.report.place_unknown", folder=log_folder),)
    return None, ()


def _store(report: permissions_text.Report, log_folder: Path) -> tuple[bool, str]:
    """Writes the full report; whether that worked, and the sentence that says where it is, or why
    there is none."""
    try:
        file = permissions_folder.write(log_folder, permissions_text.text(report, full=True) + "\n")
    except OSError as error:
        return False, _not_written(log_folder, error)
    return True, wording.text("permissions.notice.report_written", file=file)


def _not_written(log_folder: Path, error: OSError) -> str:
    place = log_folder / permissions_folder.FOLDER
    reason = log.error_text(error)
    return wording.text("permissions.notice.report_not_written", place=place, reason=reason)
