"""Reports of the structure test: the short one for the screen, and the full one as values for the
JSON that the AI of the administrator reads.

The short report bundles: the same three times in one folder is one entry, and the same in many
folders is a habit, one entry too. The full report names everything on its own, with full paths.

Pure: names of folders and files go only into the result, never into the log.
"""

import contextlib
import dataclasses
import enum
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import PurePath

from vbkb.base import rel_path_text
from vbkb.render import wording
from vbkb.rules import name_rule, structure_pattern

_BUNDLE_FROM = 3  # so many of the same in one folder become one entry
_MANY_PLACES = 2 * structure_pattern.USUAL_FROM  # so many entries of the same become one
_ENTRIES = 15  # per section
_EXAMPLES = 3
_USUAL_SHOWN = 6

_COLLECTION_KINDS = (
    structure_pattern.Kind.UNKNOWN_COLLECTION_FOLDER,
    structure_pattern.Kind.COLLECTION_FOLDER_AS_CASE,
)

_SECTIONS = (
    ("structure.report.section.missing", (structure_pattern.Weight.MISSING,)),
    ("structure.report.section.wrong", (structure_pattern.Weight.WRONG,)),
    (
        "structure.report.section.look",
        (structure_pattern.Weight.SUSPICION, structure_pattern.Weight.HINT),
    ),
)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Verdict(enum.StrEnum):
    """What the test says about the filing; the first one that applies. Suspicion does not count."""

    NOT_CHECKABLE = "not_checkable"
    OPEN = "open"
    EXPLAINED = "explained"


@_fixed
class Checked:
    """What a structure test noticed. The messages are those of `structure_pattern.account` and
    `suspicious` together, in any order; `patterns` comes from `learn`. `unreadable`: full path and
    reason of everything that could not be checked, linked folders too."""

    account: structure_pattern.Account
    findings: Sequence[structure_pattern.Finding]
    patterns: Mapping[str, structure_pattern.Pattern]
    sources: Sequence[name_rule.Source]
    volumes: Sequence[structure_pattern.Listed]
    unreadable: Sequence[tuple[PurePath, str]] = ()

    @property
    def with_cases(self) -> list[name_rule.Source]:
        """The sources that read cases, not only free folders."""
        return [source for source in self.sources if not source["only_text"]]


# --- Both reports -------------------------------------------------------------------------------


def _verdict(checked: Checked) -> Verdict:
    if checked.unreadable:
        return Verdict.NOT_CHECKABLE
    if any(
        finding.weight in (structure_pattern.Weight.MISSING, structure_pattern.Weight.WRONG)
        for finding in checked.findings
    ):
        return Verdict.OPEN
    return Verdict.EXPLAINED


def _verdict_text(checked: Checked) -> str:
    verdict = _verdict(checked)
    if verdict is Verdict.EXPLAINED and not checked.with_cases:  # no overview to confirm
        return wording.text("structure.report.verdict.explained_without_cases")
    return wording.text(f"structure.report.verdict.{verdict}")


def _all_files(account: structure_pattern.Account) -> int:
    read = account.case_files + account.free_files
    return read + account.outside_files + account.loose_files + account.unknown_files


def _message(finding: structure_pattern.Finding) -> str:
    """The key of the sentence and the suggestion: the kind, but some kinds have two of each."""
    suspicious = finding.part is structure_pattern.Part.SUSPICIOUS
    # `name_rule.collection_folder` only ever sees the first level: further down an entry of its own
    # does nothing, only the `depth` of the entry above can be wrong.
    if finding.kind in _COLLECTION_KINDS and len(name_rule.parts(finding.rel_path)) > 1:
        return f"{finding.kind}_deeper"
    if finding.kind is structure_pattern.Kind.SUBFOLDER_BESIDE and suspicious:
        return "subfolder_beside_as_case"
    if finding.kind is structure_pattern.Kind.CASE_AS_FREE_FOLDER and finding.others:
        return "copy_as_free_folder"
    return finding.kind.value


def _path(finding: structure_pattern.Finding) -> PurePath:
    return finding.volume / finding.rel_path


def _usual(pattern: structure_pattern.Pattern) -> list[str]:
    """The usual subfolders, with words for the placeholders of years and numbers."""
    year = wording.text("structure.report.placeholder.year")
    number = wording.text("structure.report.placeholder.number")
    return [name.replace("YEAR", year).replace("#", number) for name in pattern.usual.names]


# --- Short report -------------------------------------------------------------------------------


@_fixed
class _Entry:
    """One entry of a section. `place` is `None` for "in many places"."""

    message: str
    weight: structure_pattern.Weight
    place: PurePath | None
    findings: tuple[structure_pattern.Finding, ...]

    @property
    def files(self) -> int:
        return sum(finding.files for finding in self.findings)


def short(checked: Checked) -> str:
    """The report for the screen, without a line break at the end."""
    entries = _entries(structure_pattern.one_per_folder(checked.findings))
    blocks = [
        [wording.text("structure.report.note")],
        [_verdict_text(checked), *_not_checked(checked.unreadable)],
        _account(checked.account),
        _filing(checked),
        *(
            _section(wording.text(title), [entry for entry in entries if entry.weight in weights])
            for title, weights in _SECTIONS
        ),
        [wording.text("structure.report.limit")],
    ]
    return "\n\n".join("\n".join(map(_printable, block)) for block in blocks if block)


def _printable(line: str) -> str:
    """The line without the characters that break it or turn it around: names may contain them."""
    return "".join(
        "?" if unicodedata.category(char) in ("Cc", "Cf", "Cs", "Zl", "Zp") else char
        for char in rel_path_text.normal(line)
    )


def _number(value: int) -> str:
    return f"{value:,}".replace(",", wording.text("number.thousands_mark"))


def _files(count: int) -> str:
    key = "structure.report.one_file" if count == 1 else "structure.report.files"
    return wording.text(key, count=_number(count))


def _cases(count: int) -> str:
    key = "structure.report.one_case" if count == 1 else "structure.report.cases"
    return wording.text(key, count=_number(count))


def _more(count: int) -> list[str]:
    return [f"  {wording.text('structure.report.more', count=_number(count))}"] if count else []


def _not_checked(unreadable: Sequence[tuple[PurePath, str]]) -> list[str]:
    lines = [f"  {path}: {reason}" for path, reason in unreadable[:_ENTRIES]]
    return lines + _more(len(unreadable) - len(lines))


def _account(account: structure_pattern.Account) -> list[str]:
    text = wording.text
    free_folders = _number(account.free_folders)
    pots = [
        (account.case_files, text("structure.report.in_cases", cases=_cases(account.cases))),
        (account.free_files, text("structure.report.in_free_folders", count=free_folders)),
        (account.outside_files, text("structure.report.outside")),
    ]
    missing = account.loose_files + account.unknown_files
    lines = [
        text("structure.report.account", files=_files(_all_files(account))),
        *(f"  {_number(count):>10}  {what}" for count, what in pots if count),
        f"  {_number(missing):>10}  {text('structure.report.missing')}",
    ]
    if account.outside_folders:
        count = _number(account.outside_folders)
        lines.append(f"  {text('structure.report.outside_folders', count=count)}")
    return lines


def _filing(checked: Checked) -> list[str]:
    text = wording.text
    lines = []
    for source in checked.with_cases:
        pattern = checked.patterns[source["type"]]
        if not source["number_pattern"]:
            recognized = text("structure.report.without_numbers")
        elif source["without_number"] == "as_case":
            recognized = text("structure.report.also_without_number")
        else:
            recognized = text("structure.report.by_number")
        lines.append(f"  {source['type']}: {_cases(pattern.cases)}, {recognized}")
        if not pattern.cases:
            continue
        examples = ", ".join(
            text("structure.report.example", name=s.example, count=_number(s.cases))
            for s in pattern.spellings[:_EXAMPLES]
        )
        lines.append(f"    {text('structure.report.named_like', examples=examples)}")
        if pattern.common_structure:
            names = ", ".join(_usual(pattern)[:_USUAL_SHOWN])
            lines.append(f"    {text('structure.report.usual', names=names)}")
        else:
            lines.append(f"    {text('structure.report.no_common_structure')}")
    return [text("structure.report.section.filing"), *lines] if lines else []


def _entries(findings: Iterable[structure_pattern.Finding]) -> list[_Entry]:
    """The messages bundled, the heaviest first, then the entry with the most files."""
    groups: dict[tuple[str, PurePath], list[structure_pattern.Finding]] = defaultdict(list)
    for finding in findings:
        groups[_message(finding), _path(finding).parent].append(finding)
    alike: dict[tuple[str, structure_pattern.Weight], list[_Entry]] = defaultdict(list)
    for (message, parent), group in groups.items():
        bundles = [(_path(finding), (finding,)) for finding in group]
        if len(group) >= _BUNDLE_FROM:
            bundles = [(parent, tuple(group))]
        for place, found in bundles:
            weight = min((finding.weight for finding in found), key=_rank)
            entry = _Entry(message=message, weight=weight, place=place, findings=found)
            alike[message, weight].append(entry)
    entries: list[_Entry] = []
    for (message, weight), same in alike.items():
        if len(same) >= _MANY_PLACES:
            found = tuple(finding for entry in same for finding in entry.findings)
            same = [_Entry(message=message, weight=weight, place=None, findings=found)]
        entries += same
    return sorted(entries, key=lambda e: (_rank(e.weight), -e.files))


def _rank(weight: structure_pattern.Weight) -> int:
    return list(structure_pattern.Weight).index(weight)


def _section(title: str, entries: Sequence[_Entry]) -> list[str]:
    if not entries:
        return []
    shown = [line for entry in entries[:_ENTRIES] for line in _entry_lines(entry)]
    return [title, *shown, *_more(sum(len(entry.findings) for entry in entries[_ENTRIES:]))]


def _entry_lines(entry: _Entry) -> Iterator[str]:
    text = wording.text
    place = text("structure.report.many_places") if entry.place is None else str(entry.place)
    counted = entry.message != structure_pattern.Kind.NOT_GIVEN
    yield f"  {place}  ({_files(entry.files)})" if counted else f"  {place}"
    if len(entry.findings) > 1:
        paths = [_path(finding) for finding in entry.findings]
        names = [str(path) if entry.place is None else path.name or str(path) for path in paths]
        folders = text(
            "structure.report.folders", count=_number(len(names)), names=_examples(names)
        )
        yield f"      {folders}"
    else:
        yield from _others(entry.findings[0])
    yield f"      {text(f'structure.sentence.{entry.message}')}"
    yield f"      → {text(f'structure.suggestion.{entry.message}')}"


def _examples(names: Sequence[str]) -> str:
    return ", ".join(names[:_EXAMPLES]) + (" …" if len(names) > _EXAMPLES else "")


def _others(finding: structure_pattern.Finding) -> Iterator[str]:
    """The other places of a message, without what it lies in: its own path tells that."""
    own = _path(finding)
    others = [other for other in finding.others if not own.is_relative_to(other)]
    inside = [str(other.relative_to(own)) for other in others if other.is_relative_to(own)]
    elsewhere = [str(other) for other in others if not other.is_relative_to(own)]
    if inside:
        yield f"      {wording.text('structure.report.inside', names=_examples(inside))}"
    if elsewhere:
        yield f"      {wording.text('structure.report.also', names=_examples(elsewhere))}"


# --- Full report --------------------------------------------------------------------------------


def full(checked: Checked) -> dict[str, object]:
    """Everything on its own, only values that JSON knows. Names stand as on the disk, also with
    control characters and single surrogates."""
    account = dataclasses.asdict(checked.account)
    account.pop("not_read_yet")  # always 0 here, it would only mislead
    findings = structure_pattern.one_per_folder(checked.findings)
    return {
        "note": wording.text("structure.report.note"),
        "verdict": _verdict(checked).value,
        "verdict_text": _verdict_text(checked),
        "account": {"files": _all_files(checked.account), **account},
        "sources": [_source(checked, source) for source in checked.sources],
        "not_checked": [
            {"path": str(path), "reason": reason} for path, reason in checked.unreadable
        ],
        "findings": [
            _finding(checked, number, finding) for number, finding in enumerate(findings, 1)
        ],
        "limit": wording.text("structure.report.limit"),
    }


def _source(checked: Checked, source: name_rule.Source) -> dict[str, object]:
    kind = source["type"]
    values: dict[str, object] = {
        "setting": dict(source),
        "volumes": [str(v.volume.path) for v in checked.volumes if v.volume.type == kind],
    }
    if source["only_text"]:
        return values
    pattern = checked.patterns[kind]
    return {
        **values,
        "cases": pattern.cases,
        "spellings": [{"example": s.example, "cases": s.cases} for s in pattern.spellings],
        "common_structure": pattern.common_structure,
        "usual_subfolders": _usual(pattern),
    }


def _finding(
    checked: Checked, number: int, finding: structure_pattern.Finding
) -> dict[str, object]:
    message = _message(finding)
    values: dict[str, object] = {
        "number": number,
        "weight": finding.weight.value,
        "part": finding.part.value,
        "kind": finding.kind.value,
        "path": str(_path(finding)),
        "files": None
        if finding.kind is structure_pattern.Kind.NOT_GIVEN
        else finding.files,  # not counted
        "sentence": wording.text(f"structure.sentence.{message}"),
        "suggestion": wording.text(f"structure.suggestion.{message}"),
        # Apart: the case around a copy must not pass for its original.
        "lies_in": [str(other) for other in finding.others if other in _path(finding).parents],
        "some_others": [
            str(other) for other in finding.others if other not in _path(finding).parents
        ],
    }
    if finding.kind is structure_pattern.Kind.LOOSE_FILES:
        values["file_names"] = _file_names(checked.volumes, finding)
    return values


def _file_names(
    volumes: Sequence[structure_pattern.Listed], finding: structure_pattern.Finding
) -> list[str]:
    members = name_rule.parts(finding.rel_path)
    names: set[str] = set()
    for listed in volumes:
        if listed.volume.path == finding.volume:
            # The same root can be given twice, with a folder excluded in only one of them.
            with contextlib.suppress(KeyError):
                names.update(listed.tree.folder(members).files)
    return sorted(names)
