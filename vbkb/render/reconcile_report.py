"""Reconcile report: the report `Reconcile_<date>.md` and the start page file
`_reconcile.js` of
the night reconcile, plus "since" and "new" from the file of the
previous night.

The start page file is the only state of the reconcile: `previous` reads from it the
messages
of the previous night, `carry_forward` gives every hit of today its old "since" back. A
message
is equal if it has the same identifier, type and subject; if a subject has several
hits of one identifier, the extra tells them apart. If the file is unusable, there is no
previous night, and everything is new.

Pure: texts in, texts out; file names and times are passed in. The wordings are in
`wording`, "Fix" per check under the name from the catalog of the reconcile rules.
"""

import dataclasses
import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

from vbkb import domain
from vbkb.render import wording
from vbkb.rules import account_rule, reconcile_rule

# Variable of the start page file; the start page reads under the same name.
VARIABLE = "VBKB_RECONCILE"
# Key under `header.not_check` for the unreadable ledger.
LEDGER = "Logbuch"

_PREFIX = f"window.{VARIABLE} = "
_RANK = {domain.Weight.IMPORTANT: 0, domain.Weight.HINT: 1}
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_HEADER_FIELDS = (
    "begin",
    "end",
    "duration",
    "folder",
    "dossiers",
    "dossier_all",
    "not_check",
    "unreadable",
    "error",
    "everything",
)
_FINDING_TEXTS = ("identifier", "sentence", "type", "topic", "extra")
_SINGLE_REPLACE_CHAR = re.compile("[\ud800-\udfff]")


@dataclass(frozen=True, kw_only=True)
class Header:
    """The header of a night: start and end (without zone), duration of the two parts in
    seconds,
    number of folders and dossiers (read and all), whether it ran in full; unchecked types
    (`LEDGER` for the ledger) with reason, unreadable collection folders (type, path),
    error lines. `account` (none if it could not be computed) and its limit for types without
    numbers stand only in the report: a new field in the start page file would make that of the
    previous night unusable."""

    begin: datetime
    end: datetime
    duration_server: float
    duration_dossiers: float
    folder: int
    dossiers: int
    dossier_all: int
    everything: bool = True
    account: account_rule.Account | None = None
    account_limit: bool = False
    not_check: Mapping[str, str] = field(default_factory=dict)
    unreadable: Sequence[tuple[str, str]] = ()
    error: Sequence[str] = ()


@dataclass(frozen=True)
class Entry:
    """A hit of this night with carried-forward "since" and whether it is new."""

    finding: domain.Finding
    sentence: str
    new: bool


def fix(identifier: str) -> str:
    """The fixed "Fix" hint of the check with this identifier."""
    return wording.text(f"reconcile.fix.{reconcile_rule.CATALOG[identifier].name}")


# --- Previous night -------------------------------------------------------------------


def previous(data: bytes | None) -> tuple[domain.Finding, ...] | None:
    """The messages from the start page file of the previous night; `None` if it is missing or
    unusable (not UTF-8, not the line `window.<NAME> = {JSON};`, a field missing or
    of the wrong type, start with a time zone)."""
    if data is None:
        return None
    try:
        text = data.decode("utf-8-sig").rstrip()
    except UnicodeDecodeError:
        return None
    if not (text.startswith(_PREFIX) and text.endswith(";")):
        return None
    try:
        values = json.loads(text[len(_PREFIX) : -1])
    except ValueError:
        return None
    if not isinstance(values, dict) or not isinstance(values.get("header"), dict):
        return None
    header = values["header"]
    if any(name not in header for name in _HEADER_FIELDS) or "report" not in values:
        return None
    if _time(header["begin"]) is None or not isinstance(values.get("findings"), list):
        return None
    findings = [_finding(entry) for entry in values["findings"]]
    if any(finding is None for finding in findings):
        return None
    return tuple(findings)


def _time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        time = datetime.fromisoformat(value)
    except ValueError:
        return None
    return time if time.tzinfo is None else None


def _finding(entry: object) -> domain.Finding | None:
    if not isinstance(entry, dict):
        return None
    if any(not isinstance(entry.get(name), str) for name in _FINDING_TEXTS):
        return None
    if entry.get("weight") not in tuple(domain.Weight) or not isinstance(entry.get("new"), bool):
        return None
    since = entry.get("since")
    if not isinstance(since, str) or not _DAY.fullmatch(since):
        return None
    try:
        day = date.fromisoformat(since)
    except ValueError:
        return None
    return domain.Finding(
        identifier=entry["identifier"],
        weight=domain.Weight(entry["weight"]),
        type=entry["type"],
        topic=entry["topic"],
        extra=entry["extra"],
        since=day,
    )


# --- "since" and "new" ----------------------------------------------------------------


def _equal(finding: domain.Finding) -> tuple[str, str, str]:
    return (finding.identifier, finding.type, finding.topic)


def carry_forward(
    hit: Iterable[reconcile_rule.Hit],
    previous: Sequence[domain.Finding] | None,
) -> tuple[Entry, ...]:
    """The hits of this night with "since" and "new", important before hints, within them by
    identifier, most recent "since" first.

    A hit keeps the "since" of the previous night if the same message was there (same
    identifier, type, subject and extra) or — with a changed extra — the subject has
    exactly one
    message of this identifier in both nights. Otherwise it is new with its own
    "since" (today). Without a previous night everything is new.
    """
    hit = list(hit)
    exact: dict[tuple[str, str, str, str], date] = {}
    per_topic: dict[tuple[str, str, str], list[date]] = {}
    for old in previous or ():
        exact.setdefault((*_equal(old), old.extra), old.since)
        per_topic.setdefault(_equal(old), []).append(old.since)
    today_per_topic = Counter(_equal(t.finding) for t in hit)
    entries = []
    for t in hit:
        finding = t.finding
        since = exact.get((*_equal(finding), finding.extra))
        old_ones = per_topic.get(_equal(finding), [])
        if since is None and len(old_ones) == 1 and today_per_topic[_equal(finding)] == 1:
            since = old_ones[0]
        if since is None:
            entries.append(Entry(finding=finding, sentence=t.sentence, new=True))
        else:
            finding = dataclasses.replace(finding, since=since)
            entries.append(Entry(finding=finding, sentence=t.sentence, new=False))
    entries.sort(
        key=lambda e: (_RANK[e.finding.weight], e.finding.identifier, -e.finding.since.toordinal())
    )
    return tuple(entries)


# --- Report ---------------------------------------------------------------------------


def _field(value: str) -> str:
    """A field of the data line: `|` escaped, line breaks as spaces."""
    return _single_line(value).replace("|", "\\|")


def _single_line(value: str) -> str:
    return value.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")


def _seconds(value: float) -> str:
    return f"{value:.1f}".replace(".", wording.text("number.decimal_mark"))


def _not_check(kind: str) -> str:
    return wording.text("reconcile.report.ledger") if kind == LEDGER else kind


def _header_lines(header: Header) -> list[str]:
    text = wording.text
    if header.everything:
        dossiers = text("reconcile.report.dossiers", count=header.dossiers)
    else:
        dossiers = text(
            "reconcile.report.dossier_selection", count=header.dossiers, all=header.dossier_all
        )
    lines = [
        text("reconcile.report.begin", time=header.begin.isoformat(timespec="seconds")),
        text("reconcile.report.end", time=header.end.isoformat(timespec="seconds")),
        text("reconcile.report.duration_server", seconds=_seconds(header.duration_server)),
        text("reconcile.report.duration_dossiers", seconds=_seconds(header.duration_dossiers)),
        text("reconcile.report.folder", count=header.folder),
        dossiers,
    ]
    if header.account is not None:
        account = header.account
        lines.append(
            text(
                "reconcile.report.account",
                case_files=account.case_files,
                cases=account.cases,
                free_files=account.free_files,
                free_folders=account.free_folders,
                outside=account.outside_folders,
                loose=account.loose_files,
                unknown=account.unknown_folders,
                not_read=account.not_read_yet,
            )
        )
        if header.account_limit:
            lines.append(text("reconcile.report.account_limit"))
    if header.not_check:
        lines += [
            text(
                "reconcile.report.not_check",
                what=text("reconcile.report.not_check_type", type=_not_check(kind), reason=reason),
            )
            for kind, reason in header.not_check.items()
        ]
    else:
        lines.append(text("reconcile.report.not_check", what=text("reconcile.report.nothing")))
    lines += [
        text("reconcile.report.unreadable", type=kind, rel_path=rel_path)
        for kind, rel_path in header.unreadable
    ]
    lines += list(header.error)
    return [f"- {_single_line(line)}" for line in lines]


def _fence(lines: Sequence[str]) -> str:
    """Three backticks, or one more than the longest run in the content."""
    longest = max((len(f) for z in lines for f in re.findall(r"`+", z)), default=0)
    return "`" * max(3, longest + 1)


def _section(identifier: str, entries: Sequence[Entry]) -> list[str]:
    lines: list[str] = []
    for number, entry in enumerate(entries):
        finding = entry.finding
        if number:
            lines.append("")
        since = wording.text("reconcile.report.since", date=finding.since.isoformat())
        fields = (finding.identifier, finding.type, finding.topic, finding.extra, since)
        lines.append(f"{finding.identifier} {_single_line(entry.sentence)}")
        lines.append(" | ".join(_field(f) for f in fields))
    fence = _fence(lines)
    return [
        f"### {identifier} · {len(entries)}",
        "",
        wording.text("reconcile.report.fix", text=fix(identifier)),
        "",
        f"{fence}text",
        *lines,
        fence,
        "",
    ]


def report(header: Header, entries: Sequence[Entry]) -> str:
    """The report as Markdown: header, "Important" and "Hints" (only with hits), one section
    per
    identifier with "Fix" and the hits as a sentence and data line in the text block,
    finally
    the summary. `entries` in the order of `carry_forward`."""
    text = wording.text
    lines = [
        f"# {text('reconcile.report.title', date=header.begin.date().isoformat())}",
        "",
        *_header_lines(header),
        "",
    ]
    row: list[str] = []
    for weight, key in (
        (domain.Weight.IMPORTANT, "reconcile.report.important"),
        (domain.Weight.HINT, "reconcile.report.hints"),
    ):
        per_identifier: dict[str, list[Entry]] = {}
        for entry in entries:
            if entry.finding.weight is weight:
                per_identifier.setdefault(entry.finding.identifier, []).append(entry)
        if not per_identifier:
            continue
        lines += [f"## {text(key)}", ""]
        for identifier, part in per_identifier.items():
            lines += _section(identifier, part)
            row.append(identifier)
    lines += [f"## {text('reconcile.report.summary')}", ""]
    if not entries:
        lines.append(f"- {text('reconcile.report.none_findings')}")
    for identifier in row:
        part = [e for e in entries if e.finding.identifier == identifier]
        new = sum(e.new for e in part)
        lines.append(
            f"- {text('reconcile.report.count', identifier=identifier, count=len(part), new=new)}"
        )
    return "\n".join(lines) + "\n"


# --- Start page file ------------------------------------------------------------------


def start_page_file(header: Header, entries: Sequence[Entry], report: str) -> str:
    """The start page file: one line `window.<NAME> = {JSON};` with header, the link
    `report` (relative to the web folder) and the hits in the order of the entries."""
    values = {
        "header": {
            "begin": header.begin.isoformat(timespec="seconds"),
            "end": header.end.isoformat(timespec="seconds"),
            "duration": {"server": header.duration_server, "dossiers": header.duration_dossiers},
            "folder": header.folder,
            "dossiers": header.dossiers,
            "dossier_all": header.dossier_all,
            "not_check": dict(header.not_check),
            "unreadable": [[kind, rel_path] for kind, rel_path in header.unreadable],
            "error": list(header.error),
            "everything": header.everything,
        },
        "report": report,
        "findings": [
            {
                "identifier": e.finding.identifier,
                "weight": e.finding.weight.value,
                "sentence": e.sentence,
                "type": e.finding.type,
                "topic": e.finding.topic,
                "extra": e.finding.extra,
                "since": e.finding.since.isoformat(),
                "new": e.new,
            }
            for e in entries
        ],
    }
    raw = json.dumps(values, ensure_ascii=False)
    raw = raw.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    raw = _SINGLE_REPLACE_CHAR.sub(lambda t: f"\\u{ord(t[0]):04x}", raw)
    return f"{_PREFIX}{raw};\n"
