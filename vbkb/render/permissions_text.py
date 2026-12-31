"""The report of the permissions check as text: short for the screen, full for the file.

The first line names the number of violations and of the places where the rights change. Each
result says what was found, never that something is protected: the check only sees what it looks at,
and the last lines say so. Folders below the volumes come together by name and reason, those that
could not be checked by the reason alone; the short report shows a few examples, the full one every
path. As long as there is no memory, the folders with other rights than the one above are an
overview with a heading of its own.
"""

import enum
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from vbkb.render import wording

EXAMPLES = 3


class Verdict(enum.StrEnum):
    """The result for a folder and a question."""

    VIOLATION = "violation"
    NOTHING = "nothing"
    NOT_CHECKABLE = "not_checkable"
    NOT_READ = "not_read"  # below a volume: the scan user cannot open it, so it is not read in
    CHANGED = "changed"  # below a volume without a memory: other rights than the folder above


class Question(enum.IntEnum):
    ACCESS = 1  # Does the scan user get there?
    PLACE = 2  # Is every folder read into the right memory?
    OPEN = 3  # Is the memory open only to those who may open the original?


@dataclass(frozen=True)
class Entry:
    """A result. `area`: the number of the config; `label`: what the folder is, in the configured
    language; `below`: a folder below a volume, reported together with others; `target`: where it
    leads if it is a link."""

    area: int
    question: Question
    label: str
    path: Path | None
    verdict: Verdict
    reason: str = ""
    below: bool = False
    target: str = ""


@dataclass(frozen=True)
class Timing:
    """How long the folders of a volume took."""

    path: Path
    folders: int
    seconds: float


@dataclass(frozen=True)
class Report:
    """Everything the check found. `areas`: config and memory of each area; `notes`: sentences about
    the report itself."""

    areas: tuple[tuple[Path, Path], ...]
    entries: tuple[Entry, ...]
    timings: tuple[Timing, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def violations(self) -> int:
        return sum(entry.verdict is Verdict.VIOLATION for entry in self.entries)

    @property
    def changes(self) -> int:
        return sum(entry.verdict is Verdict.CHANGED for entry in self.entries)

    @property
    def not_checkable(self) -> int:
        return sum(entry.verdict is Verdict.NOT_CHECKABLE for entry in self.entries)


def counts(report: Report) -> str:
    """The first line: with the places where the rights change, so that "no violations" does not
    stand alone before there is a memory to compare with."""
    violations = wording.text("permissions.report.violations", count=report.violations)
    if not report.changes:
        return violations
    return f"{violations} {wording.text('permissions.report.changes', count=report.changes)}"


def text(report: Report, *, full: bool) -> str:
    """The report; `full`: with every path instead of a few examples."""
    lines = [
        counts(report),
        wording.text("permissions.report.not_checkable", count=report.not_checkable),
        *report.notes,
    ]
    for number, (config, memory) in enumerate(report.areas):
        lines += ["", "## " + wording.text("permissions.report.area", config=config, memory=memory)]
        for question in Question:
            own = [e for e in report.entries if e.area == number and e.question is question]
            if own:
                lines += ["", "### " + wording.text(f"permissions.question.{question.value}"), ""]
                lines += [_line(entry) for entry in own if not entry.below]
                below = [entry for entry in own if entry.below]
                changed = [entry for entry in below if entry.verdict is Verdict.CHANGED]
                lines += _below([e for e in below if e.verdict is not Verdict.CHANGED], full=full)
                if changed:
                    lines += ["", "#### " + wording.text("permissions.report.changes_heading"), ""]
                    lines += [wording.text("permissions.report.changes_hint"), ""]
                    lines += _below(changed, full=full)
    if any(e.verdict is Verdict.VIOLATION and e.below for e in report.entries):
        lines += ["", wording.text("permissions.report.ways_out")]
    lines += ["", *(_timing(timing) for timing in report.timings)]
    lines += ["", wording.text("permissions.report.limits")]
    return "\n".join(lines)


def _line(entry: Entry) -> str:
    place = entry.label if entry.path is None else f"{entry.label} {entry.path}"
    reason = f" — {entry.reason}" if entry.reason else ""
    return f"- {_verdict(entry.verdict)}: {place}{reason}"


def _verdict(verdict: Verdict) -> str:
    return wording.text(f"permissions.verdict.{verdict.value}")


def _below(entries: Iterable[Entry], *, full: bool) -> Iterator[str]:
    groups: dict[tuple[Verdict, str, str], list[Entry]] = {}
    for entry in entries:
        if entry.path is not None:
            by_reason = entry.verdict is Verdict.NOT_CHECKABLE
            name = "" if by_reason else entry.path.name.casefold()
            groups.setdefault((entry.verdict, name, entry.reason), []).append(entry)
    order = list(Verdict)
    for (verdict, _, reason), found in sorted(
        groups.items(), key=lambda group: (order.index(group[0][0]), -len(group[1]))
    ):
        names = {entry.path.name.casefold(): entry.path.name for entry in found if entry.path}
        key = "folders" if len(found) > 1 else "one_folder"
        if len(names) > 1:
            key = "several"
        values = {} if key == "several" else {"name": next(iter(names.values()))}
        if len(found) > 1:
            values["count"] = len(found)
        count = wording.text(f"permissions.report.{key}", **values)
        yield f"- {_verdict(verdict)}: {count} — {reason}"
        for entry in found if full else found[:EXAMPLES]:
            yield f"    - {entry.path}" + (f" -> {entry.target}" if entry.target else "")


def _timing(timing: Timing) -> str:
    return wording.text(
        "permissions.report.timing",
        path=timing.path,
        folders=timing.folders,
        seconds=f"{timing.seconds:.1f}",
        each=f"{timing.seconds * 1000 / max(timing.folders, 1):.1f}",
    )
