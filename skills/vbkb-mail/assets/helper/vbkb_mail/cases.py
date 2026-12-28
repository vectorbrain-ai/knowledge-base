"""The cases of the company: read from the memory, with their real folders on the file store."""

import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .formats import MailError, has_surrogate
from .settings import Settings
from .workstation import read_setup

_PAGE = "_Project.md"
_PAGE_CHARS = 3000
_DIRECTORY = "_Folder_Directory.txt"
# Folders of the memory that never hold cases.
_NO_CASES = {"Knowledge-Base-Docs", "Skills", "Web"}
_DEPTH = 3
_MAX_FOLDERS = 300
# `3715-2`, `3715.50` and `2026-014` are one number each, not two.
_NUMBER = re.compile(r"\d+(?:[-.,]\d+)*")


@dataclass(frozen=True)
class Case:
    id: str  # `Projects/3715_Riverside`: its folder in the memory
    number: str
    name: str
    type: str
    folder: Path  # the original folder on the file store; only `find` checks that it is there

    @property
    def shown(self) -> dict:
        return {"id": self.id, "number": self.number, "name": self.name}


@dataclass(frozen=True)
class Company:
    memory: Path
    sources: dict[str, Path]  # type -> path on this computer
    ids: list[str]  # listed once per command: the memory lies on a network drive


def company(settings: Settings) -> Company:
    if not settings.setup:
        raise MailError("no_setup")
    try:
        raw = read_setup(settings.setup)
        memory = _root(raw["memory"])
        sources = {}
        for item in raw["sources"]:
            # A type can only have further volumes if it has no cases.
            sources.setdefault(item["type"], _root(item["path"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise MailError("setup_unreadable", path=settings.setup) from None
    if not memory.is_absolute():
        raise MailError("setup_unreadable", path=settings.setup)
    if not memory.is_dir():
        raise MailError("folder_missing", folder=str(memory))
    ids = [
        f"{group}/{name}"
        for group in _folders(memory)
        if group[0] not in "_." and group not in _NO_CASES
        for name in _folders(memory / group)
    ]
    return Company(memory, sources, ids)


def with_cases(home: Company) -> list[str]:
    """The IDs of the groups that hold cases at all, for choosing from.

    One page is enough for a group: checking every folder takes too long on a network drive.
    `Company.ids` keeps the other groups, because `match` has to know them.
    """
    groups: dict[str, list[str]] = {}
    for case_id in home.ids:
        groups.setdefault(case_id.partition("/")[0], []).append(case_id)
    return [
        case_id
        for ids in groups.values()
        if any(_has_page(home, one) for one in ids)
        for case_id in ids
    ]


def find(home: Company, case_id: str) -> Case:
    """The case with its real folder; an error if either is not there."""
    if case_id not in home.ids:
        raise MailError("case_unknown", case=case_id)
    header = _header(home, case_id)
    case = _case(home, case_id, header, _scan_roots(home))
    if not case.type:
        raise MailError("folder_missing", folder=header.get("folder_path") or case_id)
    if not case.folder.is_dir():
        raise MailError("folder_missing", folder=str(case.folder))
    return case


def named_in(home: Company, text: str) -> list[Case]:
    """The cases whose number stands alone in `text`.

    Also those that `find` rejects: without them, a number that two cases share would look unique.
    """
    wanted = set(_NUMBER.findall(text))
    headers = {}
    # The number is a part of the folder name. Reading every page would take too long.
    for case_id in home.ids:
        name = case_id.partition("/")[2]
        numbers = _NUMBER.findall(name)
        whole = [number for number in numbers if number in wanted]
        # The folder of the case `3716` can be called `3716-2._Part`.
        if not whole and not any(wanted & _parts_of(number) for number in numbers):
            continue
        try:
            header = _header(home, case_id)
        except MailError:
            if not _has_page(home, case_id):
                continue
            header = {"num": (whole or numbers)[0], "name": name}
        if header.get("num"):
            headers[case_id] = header
    if not headers:
        return []

    # Longest first: in `3715-A`, the case `3715` is not meant if there is a case `3715-A`.
    in_use = {key: _called(key, header["num"]) for key, header in headers.items()}
    numbers = sorted(set().union(*in_use.values()), key=len, reverse=True)
    pattern = standing_alone("|".join(map(re.escape, numbers)))
    named = {number.casefold() for number in pattern.findall(text)}
    hits = {
        key: header
        for key, header in headers.items()
        if any(number.casefold() in named for number in in_use[key])
    }
    if not hits:
        return []
    roots = _scan_roots(home)
    return [_case(home, case_id, header, roots) for case_id, header in hits.items()]


def called(case: Case) -> set[str]:
    """The numbers people use for this case: its own and the one written in the folder name."""
    return _called(case.id, case.number) if case.number else set()


def standing_alone(expression: str) -> re.Pattern[str]:
    """Finds `expression` where it is not a part of a longer number or word."""
    return re.compile(
        rf"(?<![^\W_])(?<!\d[-.,])(?:{expression})(?![^\W_])(?![-.,]\d)", re.IGNORECASE
    )


def match(home: Company, text: str) -> Case | None:
    """The case an AI means: it writes the same folder in several ways. `None` if in doubt."""
    try:
        if text in home.ids:
            return find(home, text)
        parts = _parts(text)
        memory = _parts(str(home.memory))
        if parts[: len(memory)] == memory:
            parts = parts[len(memory) :]
        names = {id_: [_folded(name) for name in id_.split("/")] for id_ in home.ids}
        hits = [case_id for case_id, own in names.items() if own == parts[:2]]
        if not hits:
            if parts and parts[0] in {group for group, _ in names.values()}:
                return None
            # `3715_Riverside (2026)` is a second case with the folder name `3715_Riverside`, so
            # that name alone fits both.
            hits = [
                case_id
                for case_id, (_, name) in names.items()
                if name in parts or re.sub(r" \([^()]*\)$", "", name) in parts
            ]
            if len(hits) > 1:
                # Folders without a case can carry the name of a server or drive.
                hits = [id_ for id_ in hits if _has_page(home, id_)]
            if len(hits) == 1 and names[hits[0]][1] not in parts:
                return None
        return find(home, hits[0]) if len(hits) == 1 else None
    except MailError:
        return None


def page(home: Company, case: Case) -> str:
    """The beginning of the case page."""
    try:
        with open(home.memory / case.id / _PAGE, encoding="utf-8-sig") as file:
            return file.read(_PAGE_CHARS)
    except (OSError, ValueError):
        raise MailError("case_unknown", case=case.id) from None


def subfolders(case: Case) -> list[str]:
    """The real folders of the case, relative to it; `.` is the case folder itself."""
    found = []
    level = [""]
    for _ in range(_DEPTH):
        below = []
        for parent in level:
            if len(found) + len(below) >= _MAX_FOLDERS - 1:
                break
            names = _folders(case.folder / parent, links=False)
            below += [f"{parent}/{name}" if parent else name for name in names]
        found += below
        level = below
    return [".", *sorted(found[: _MAX_FOLDERS - 1], key=lambda path: path.split("/"))]


def inside(case: Case, relative: str) -> Path:
    """The real path of something in the case folder. Everything outside is an error."""
    try:
        # On Windows a colon is a drive (`C:plans`) or a hidden stream of a file.
        if relative.strip() and not (os.name == "nt" and ":" in relative):
            root = os.path.realpath(case.folder)
            path = Path(os.path.realpath(os.path.join(root, relative)))
            if not _is_absolute(relative) and path.is_relative_to(root):
                # Not `exists`: on Windows, the device `NUL` exists in every folder.
                if path.is_dir() or path.is_file():
                    return path
    except (OSError, ValueError):
        pass
    raise MailError("not_in_case", path=relative)


def _root(path: str) -> Path:
    """The path of a volume. `P:` alone would be the current folder of that drive."""
    return Path(path + "/") if path.endswith(":") else Path(path)


def _is_absolute(path: str) -> bool:
    return path.startswith("/") or (os.name == "nt" and path.startswith("\\"))


def _folders(parent: Path, links: bool = True) -> list[str]:
    """The names of the folders in `parent`, sorted; none if it cannot be read."""
    names = []
    try:
        with os.scandir(parent) as entries:
            for entry in entries:
                try:
                    is_folder = entry.is_dir(follow_symlinks=links)
                    if is_folder and (links or not entry.is_junction()):
                        names.append(entry.name)
                except OSError:
                    continue
    except OSError:
        pass
    # Linux allows names that are not UTF-8; they cannot be sent to the add-on.
    return sorted(name for name in names if not has_surrogate(name))


def _parts(path: str) -> list[str]:
    """The folder names of a path, for comparing only."""
    names = (_folded(name) for name in path.replace("\\", "/").split("/"))
    return [name for name in names if name not in ("", ".")]


def _parts_of(number: str) -> set[str]:
    """`3716-2` -> `3716`, `2` and `3716-2`."""
    digits = list(re.finditer(r"\d+", number))
    return {
        number[first.start() : last.end()]
        for index, first in enumerate(digits)
        for last in digits[index:]
    }


def _called(case_id: str, number: str) -> set[str]:
    folder = case_id.partition("/")[2]
    # The settings can put a prefix before the number: `AN-3715` for the folder `3715_Hall`.
    for start in re.finditer(r"\d+|[^\W\d_]+", number):
        written = number[start.start() :]
        if not re.search(r"\d", written):
            break
        if standing_alone(re.escape(written)).search(folder):
            return {number, written}
        # A part of a longer one: `3716` in `3716-2._Part`, `3715` in `26-3715`.
        longer = re.search(
            rf"(?<![^\W_])(?:\d+[-.,])*[^\W_]*?{re.escape(written)}[^\W_]*(?:[-.,]\d+[^\W_]*)*",
            folder,
            re.IGNORECASE,
        )
        if longer:
            return {number, written, longer[0]}
    return {number}


def _folded(name: str) -> str:
    return " ".join(unicodedata.normalize("NFC", name).casefold().replace("_", " ").split())


def _has_page(home: Company, case_id: str) -> bool:
    """Whether this is a case at all. A page without access counts too."""
    try:
        os.stat(home.memory / case_id / _PAGE)
    except FileNotFoundError:
        return False
    except OSError:
        pass
    return True


def _header(home: Company, case_id: str) -> dict[str, str]:
    """The fields between the `---` lines of the case page."""
    fields: dict[str, str] = {}
    try:
        with open(home.memory / case_id / _PAGE, encoding="utf-8-sig") as file:
            if file.readline().rstrip() == "---":
                for line in file:
                    if line.rstrip() == "---":
                        return fields
                    name, _, value = line.partition(":")
                    fields.setdefault(name.strip(), _value(value.strip()))
    except (OSError, ValueError):
        pass
    raise MailError("case_unknown", case=case_id)


def _value(text: str) -> str:
    if text.startswith('"'):
        try:
            return str(json.loads(text))
        except ValueError:
            return text.strip('"')
    if len(text) > 1 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    return "" if text == "null" else text


def _scan_roots(home: Company) -> list[tuple[str, list[str]]]:
    """Type and path on the scan machine of each volume that this computer has too."""
    roots = []
    try:
        with open(home.memory / _DIRECTORY, encoding="utf-8-sig") as file:
            for line in file:
                # The heads come first, then one line per folder of the file store.
                if not line.startswith("# "):
                    break
                kind, _, path = line[2:].rstrip("\n").partition("\t")
                if kind in home.sources and home.sources[kind].is_absolute():
                    roots.append((kind, _scan_parts(path)))
    except (OSError, ValueError):
        raise MailError("folder_missing", folder=str(home.memory / _DIRECTORY)) from None
    return roots


def _scan_parts(path: str) -> list[str]:
    # The scan machine may run Windows and this computer Linux.
    return path.replace("\\", "/").rstrip("/").split("/")


def _case(
    home: Company, case_id: str, header: dict[str, str], roots: list[tuple[str, list[str]]]
) -> Case:
    """Turns the path on the scan machine into the folder on this computer, without checking it.

    On no volume of this computer, the type is empty.
    """
    parts = _scan_parts(header.get("folder_path", ""))
    # Below a file: a folder that can never exist.
    kind, folder = "", home.memory / _DIRECTORY / case_id
    # A volume may lie in another one: the deepest counts.
    for own, root in sorted(roots, key=lambda item: len(item[1]), reverse=True):
        rest = parts[len(root) :]
        if rest and ".." not in rest and _same(parts[: len(root)], root):
            kind, folder = own, home.sources[own].joinpath(*rest)
            break
    number, name = header.get("num", ""), header.get("name", "")
    if not name and not number:
        name = case_id.partition("/")[2]
    return Case(case_id, number, name, kind, folder)


def _same(names: list[str], others: list[str]) -> bool:
    return [name.casefold() for name in names] == [name.casefold() for name in others]
