"""Structure pattern: what the structure test finds in the names of a filing before anything is
read in.

`Tree` holds the folders and file names of one volume. `account` puts every file into exactly one
pot, by the account rule, and names what would be missing or be read twice. What a left-over folder
probably is, it tells from the subfolders that the cases of the same type have in common.
`learn` says what the cases of a company look like, `suspicious` which of them do not fit in.

Pure: the names come from the caller; nothing is read, nothing is remembered.
"""

import dataclasses
import enum
import functools
import math
import re
import string
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence, Set
from pathlib import PurePath

from vbkb.base import rel_path_text
from vbkb.config import locations
from vbkb.rules import account_rule, name_rule

Members = tuple[str, ...]

USUAL_FROM = 5  # so many cases must have a subfolder before it belongs to the system of the company
STRONG_SHARE = 0.6  # so many cases must have a usual subfolder before a comparison says something
# Subfolders that lie anywhere and say nothing about the system of the company.
INCIDENTAL = frozenset(
    {
        *("alt", "old", "antiguo", "kopie", "copy", "copia", "backup", "sicherung"),
        *("neuer ordner", "new folder", "nueva carpeta", "erledigt", "archiv"),
    }
)
_NOT_COUNTED = frozenset(map(rel_path_text.comparable, name_rule.NOT_COUNTED))
_DEPTH = 5  # so many levels of a case are compared
# Many clients can have a case of the same name; naming all of them in each message would grow with
# the square of the company.
_MOST_OTHERS = 3
_AFTER_FIRST = re.compile(r"(?<![^\W\d_])([^\W\d_])([^\W\d_]{2,})")  # of words from three letters
_YEAR = "YEAR"  # upper case: no folder name looks like this after `comparable`

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Part(enum.StrEnum):
    """How reliable a message is: calculated, or only noticed by comparing the cases."""

    ACCOUNT = "account"
    SUSPICIOUS = "suspicious"


class Weight(enum.StrEnum):
    """What a message means, the heaviest first."""

    MISSING = "missing"
    WRONG = "wrong"
    SUSPICION = "suspicion"
    HINT = "hint"


class Kind(enum.StrEnum):
    """What was found. Of equal weight in the same folder the first one here counts."""

    # A volume called like one read before it (`others`); `files`: what stays unread because of it.
    SAME_NAME = "same_name"
    LOOSE_FILES = "loose_files"
    SUBFOLDER_BESIDE = "subfolder_beside"  # a usual subfolder, but next to the cases
    UNKNOWN_COLLECTION_FOLDER = "unknown_collection_folder"
    CASE_WITHOUT_NUMBER = "case_without_number"
    UNKNOWN_FOLDER = "unknown_folder"
    READ_TWICE = "read_twice"
    NOT_GIVEN = "not_given"  # lies next to a volume, nobody named it
    # Noticed by comparing the cases; `SUBFOLDER_BESIDE` too, if it is read in as a case, and
    # `UNKNOWN_COLLECTION_FOLDER`, if it is read in as a free folder.
    IN_ITSELF = "in_itself"  # named like the case it lies in; `others`: this case
    CASE_IN_CASE = "case_in_case"  # `others`: the case it lies in
    COPY_IN_CASE = "copy_in_case"  # named like a case; `others`: the one it lies in, then originals
    COLLECTION_FOLDER_AS_CASE = "collection_folder_as_case"  # `others`: the cases in it
    SUBFOLDER_AS_CASE = "subfolder_as_case"  # `others`: the subfolders read in as cases
    CASE_AS_FREE_FOLDER = "case_as_free_folder"  # `others`: a few cases with the same name, if any
    EXISTS_TWICE = "exists_twice"  # `others`: a few other cases with this name, the nearest first
    LEVEL_TOO_HIGH = "level_too_high"  # named like the folders further down
    LEVEL_TOO_LOW = "level_too_low"  # named like the folders further up
    NO_CASE = "no_case"  # an office or template folder read in as a case
    LOOKS_DIFFERENT = "looks_different"  # from the other cases


@_fixed
class Finding:
    """What was noticed; its place is `volume / rel_path`. `volume` is the root of the volume, for
    `NOT_GIVEN` the folder above it. `rel_path` is written with `/` and empty for the root itself.
    `others`: full paths of the other places that belong to it."""

    part: Part
    kind: Kind
    rel_path: str
    volume: PurePath
    weight: Weight
    files: int
    others: tuple[PurePath, ...] = ()


# --- Tree ---------------------------------------------------------------------------------------


@_fixed
class TreeFolder:
    """A folder: its path from the root in segments (`()` is the root), the names of the files
    directly in it. An excluded one was not entered; `reason`: why it was not readable."""

    members: Members
    files: tuple[str, ...] = ()
    excluded: bool = False
    reason: str | None = None


class Tree:
    """The folders of a volume, in any order. The root and folders above a given one need not be
    given themselves."""

    def __init__(self, folders: Iterable[TreeFolder]) -> None:
        self._folders: dict[Members, TreeFolder] = {(): TreeFolder(members=())}
        self._children: dict[Members, list[Members]] = {(): []}
        for folder in folders:
            self._enter(folder.members)
            self._folders[folder.members] = folder
        for children in self._children.values():
            children.sort()

    def _enter(self, members: Members) -> None:
        while members not in self._folders:
            self._folders[members] = TreeFolder(members=members)
            self._children.setdefault(members, [])
            self._children.setdefault(members[:-1], []).append(members)
            members = members[:-1]

    def folder(self, members: Members) -> TreeFolder:
        return self._folders[members]

    def children(self, members: Members) -> Sequence[Members]:
        """The folders directly in a folder, by name."""
        return self._children[members]

    def under(self, members: Members) -> Iterator[TreeFolder]:
        """A folder and all below it, each one before its subfolders."""
        open_ = [members]
        while open_:
            current = open_.pop()
            yield self._folders[current]
            open_.extend(reversed(self._children[current]))

    def file_count(self, members: Members) -> int:
        """The number of files in a folder and below it."""
        return sum(len(folder.files) for folder in self.under(members))

    def find(self, members: Members) -> Members | None:
        """The folder as it is written here; case and Unicode form irrelevant."""
        found: Members = ()
        for member in members:
            wanted = rel_path_text.comparable(member)
            hits = (c for c in self._children[found] if rel_path_text.comparable(c[-1]) == wanted)
            hit = next(hits, None)
            if hit is None:
                return None
            found = hit
        return found


@_fixed
class Listed:
    """A volume with its names. `neighbours`: names of the folders next to its root; given volumes
    among them do no harm. A volume that is not readable belongs here too, with the reason at the
    root of its tree: otherwise it would count as not given."""

    volume: locations.Volume
    tree: Tree
    neighbours: tuple[str, ...] = ()


def loose_files(names: Iterable[str]) -> tuple[str, ...]:
    """The names without the files of the operating system. Reading in takes those along in a case
    or free folder; everywhere else they do not count."""
    return tuple(name for name in names if rel_path_text.comparable(name) not in _NOT_COUNTED)


# --- Compare names ------------------------------------------------------------------------------


def simplified(name: str) -> str:
    """A folder name without its place in the order ("03 ", "a. ", "12_") and with all numbers
    alike: templates are often renumbered."""
    text = re.sub(r"\s*\(\d+\)$", "", rel_path_text.comparable(name)).strip(" !_~")
    text = re.sub(r"^(\d{1,3}|[a-z])[.)_\-]?[\s_\-.]+(?=[^\W\d])", "", text)
    text = re.sub(r"(?<!\d)(19|20)\d\d(?!\d)", _YEAR, text)
    text = re.sub(r"\d+", "#", text)
    return re.sub(r"[\s_\-]+", " ", text).strip()


def _tells_something(name: str) -> bool:
    """Whether a simplified name can be a usual subfolder: a word, not only a year."""
    return (
        re.search(r"[^\W\d_]{3}", name) is not None
        and name not in (_YEAR, f"{_YEAR} #")
        and name not in INCIDENTAL
    )


def _spelling(name: str) -> str:
    """How a name is written: "Meyer, Anna Maria" becomes "w, w", "Meyer_1980-06-15" "w_J-#-#"
    (`J` is a year)."""
    text = re.sub(r"(?<!\d)(19|20)\d\d(?!\d)", "\0", rel_path_text.normal(name).strip())
    text = re.sub(r"[^\W\d_]+", "w", re.sub(r"\d+", "#", text)).replace("\0", "J")
    return re.sub(r"w(?:[ &.']+w)+", "w", text)


def _has_marks(spelling: str) -> bool:
    """Whether a spelling is more than plain words, which any folder can have as its name."""
    return re.search(r"[^w ]", spelling) is not None


class Words:
    """The word lists of the config. An entry hits as a whole word, with `*` at the end also as
    the beginning of one; an entry without a word hits nothing."""

    def __init__(self, *, office: Iterable[str], template: Iterable[str]) -> None:
        # What joins a word to a longer one differs: "Obj_12_Office" is a real case.
        self.office = _finder(office, r"\w")
        self.template = _finder(template, r"[^\W_]")


def _finder(entries: Iterable[str], joining: str) -> Callable[[str], bool]:
    """Whether a name contains one of the words; next to a `joining` character it is only a part
    of a longer word."""
    found = []
    for entry in entries:
        text = rel_path_text.comparable(entry).strip()
        stem = text.removesuffix("*")
        words = [re.escape(word) for word in re.split(r"[\s_\-]+", stem) if word]
        if words:
            end = "" if stem != text else f"(?!{joining})"
            found.append(r"[\s_\-]+".join(words) + end)
    if not found:
        return lambda name: False
    expression = re.compile(f"(?<!{joining})(?:{'|'.join(found)})")
    return lambda name: expression.search(rel_path_text.comparable(name)) is not None


# --- Learn --------------------------------------------------------------------------------------


@_fixed
class _Placed:
    """A folder that the name rule decides on. `place` is equal for the same folder in another
    volume."""

    listed: Listed
    members: Members
    place: Members
    verdict: name_rule.Verdict

    @property
    def tree(self) -> Tree:
        return self.listed.tree

    @property
    def path(self) -> PurePath:
        return self.listed.volume.path.joinpath(*self.members)

    @property
    def readable(self) -> bool:
        return self.tree.folder(self.members).reason is None


@_fixed
class _Case(_Placed):
    """A folder that the name rule takes for a case, also one read only on request."""

    number: str | None

    @property
    def name(self) -> str:
        return self.members[-1]


@_fixed
class Usual:
    """The usual subfolders of the cases of a type, simplified, the most frequent first, and the
    share of the cases that have at least one."""

    names: tuple[str, ...] = ()
    share: float = 0.0

    def count(self, tree: Tree, members: Members) -> int:
        """How many usual subfolders lie directly in a folder."""
        return len({simplified(child[-1]) for child in tree.children(members)} & self.known)

    @functools.cached_property
    def known(self) -> frozenset[str]:
        """`names`, to look one up."""
        return frozenset(self.names)


@_fixed
class Spelling:
    """A way to write the names of cases, how many are written like this, and one of them."""

    form: str
    cases: int
    example: str


@_fixed
class Pattern:
    """How the company files the cases of a type."""

    cases: int
    usual: Usual
    spellings: tuple[Spelling, ...]  # the most frequent first
    places: frozenset[Members]  # simplified paths that many cases have
    # What a case is recognized by elsewhere: spellings of its own, names, the range of the numbers.
    own_forms: frozenset[str]
    names: frozenset[str]
    numbers: tuple[int, int] | None

    @property
    def common_structure(self) -> bool:
        """Whether missing subfolders say something."""
        return self.usual.share >= STRONG_SHARE


def learn(volumes: Sequence[Listed], sources: Sequence[name_rule.Source]) -> dict[str, Pattern]:
    """The pattern per type; a source of free folders has none. A type without cases has an empty
    one."""
    cases = _cases(volumes, sources)
    return {
        source["type"]: _pattern(cases[source["type"]], source)
        for source in sources
        if source["type"] in cases
    }


def _cases(
    volumes: Sequence[Listed], sources: Sequence[name_rule.Source]
) -> dict[str, list[_Case]]:
    """The cases per type."""
    text_only = {source["type"] for source in sources if source["only_text"]}
    return {
        type_: _only_cases(folders)
        for type_, folders in _placed(volumes, sources).items()
        if type_ not in text_only
    }


def _only_cases(folders: Iterable[_Placed]) -> list[_Case]:
    return [folder for folder in folders if isinstance(folder, _Case)]


def _placed(
    volumes: Sequence[Listed], sources: Sequence[name_rule.Source]
) -> dict[str, list[_Placed]]:
    """Per type the folders that the name rule decides on, each one once: of volumes in one another
    the innermost counts that can read the folder. The order of the volumes changes nothing."""
    found: dict[str, dict[Members, _Placed]] = {source["type"]: {} for source in sources}
    pairs = zip(volumes, _places(volumes), strict=True)
    for listed, root in sorted(pairs, key=lambda pair: (-len(pair[1]), str(pair[0].volume.path))):
        source = name_rule.source_from(sources, listed.volume.type)
        if source is None:
            continue
        of_type = found[source["type"]]
        open_: list[Members] = [()]
        while open_:
            members = open_.pop()
            verdict, _ = name_rule.place(members, source)
            if listed.tree.folder(members).excluded:
                continue
            if verdict is None:
                open_.extend(reversed(listed.tree.children(members)))
                continue
            folder = _Placed(listed=listed, members=members, place=root + members, verdict=verdict)
            if verdict is name_rule.Verdict.CASE:
                folder = _Case(**vars(folder), number=_number(members[-1], source))
            other = of_type.get(folder.place)
            if other is None or (folder.readable and not other.readable):
                of_type[folder.place] = folder
    return {type_: list(folders.values()) for type_, folders in found.items()}


def _number(name: str, source: name_rule.Source) -> str | None:
    return name_rule.split(name, [source], source["type"]).number


def _value(number: str | None) -> int | None:
    digits = re.sub(r"\D", "", number or "")
    return int(digits) if digits else None


def _limit(cases: int) -> int:
    """So many cases must have something before it is usual; in a small company half of them."""
    return USUAL_FROM if cases >= 2 * USUAL_FROM else max(2, math.ceil(cases / 2))


def _inside_years(cases: Sequence[_Case], source: name_rule.Source) -> dict[Members, list[Members]]:
    """The cases, by `place`, that are probably collection folders of a year, with the folders in
    them: without a number pattern a folder "2016" directly on the volume counts as a case."""
    if source["number_pattern"]:
        return {}
    found = {}
    for case in cases:
        if len(case.members) == 1 and _spelling(case.name) == "J":
            inside = [
                child
                for child in case.tree.children(case.members)
                if not case.tree.folder(child).excluded
            ]
            if len(inside) >= 2:
                found[case.place] = inside
    if not found:
        return {}
    # A year that many cases have inside, with half of its folders, is a misplaced subfolder.
    having: Counter[str] = Counter()
    below: dict[str, set[str]] = defaultdict(set)
    for case in cases:
        for child in case.tree.children(case.members):
            name = rel_path_text.comparable(child[-1])
            having[name] += 1
            below[name].update(simplified(c[-1]) for c in case.tree.children(child))
    limit = _limit(len(cases))
    years = {}
    for place, inside in found.items():
        name = rel_path_text.comparable(place[-1])
        alike = sum(simplified(child[-1]) in below[name] for child in inside)
        if having[name] < limit or alike * 2 < len(inside):
            years[place] = inside
    return years


def _usual(cases: Sequence[_Case]) -> Usual:
    cases = [case for case in cases if case.readable]  # the others are not without subfolders
    tally: Counter[str] = Counter()
    for case in cases:
        tally.update({simplified(child[-1]) for child in case.tree.children(case.members)})
    limit = _limit(len(cases))
    # "Steuer 2022" is a case, even if it also lies in a few others.
    named = Counter(simplified(case.name) for case in cases)
    names = [
        name
        for name, count in tally.items()
        if count >= max(limit, named[name]) and _tells_something(name)
    ]
    if not names:
        return Usual()
    usual = Usual(names=tuple(sorted(names, key=lambda name: (-tally[name], name))))
    having = sum(1 for case in cases if usual.count(case.tree, case.members))
    return dataclasses.replace(usual, share=having / len(cases))


def _pattern(cases: Sequence[_Case], source: name_rule.Source) -> Pattern:
    places: Counter[Members] = Counter()
    names_of: dict[str, list[str]] = defaultdict(list)
    for case in cases:
        places.update(set(_ways(case)))
        names_of[_spelling(case.name)].append(case.name)
    spellings = [Spelling(form=f, cases=len(n), example=min(n)) for f, n in names_of.items()]
    spellings.sort(key=lambda spelling: (-spelling.cases, spelling.form))
    often = max(USUAL_FROM, 0.05 * len(cases))
    marked = [spelling for spelling in spellings if _has_marks(spelling.form)]
    values = [value for case in cases if (value := _value(case.number)) is not None]
    limit = _limit(sum(1 for case in cases if case.readable))
    years = _inside_years(cases, source)  # what lies in them are cases, no subfolders
    return Pattern(
        cases=len(cases),
        usual=_usual([case for case in cases if case.place not in years]),
        spellings=tuple(spellings),
        places=frozenset(w for w, count in places.items() if count >= limit),
        own_forms=frozenset(s.form for s in marked if s.cases >= often) - _ANYWHERE,
        names=frozenset(rel_path_text.comparable(n) for s in marked for n in names_of[s.form]),
        numbers=(min(values), max(values)) if values else None,
    )


# Numbers and dates: spellings that folders inside a case have too.
_ANYWHERE = frozenset({"#", "J", "w #", "w J", "#-#-#", "#.#.#", "J-#", "J-#-#"})


def _ways(case: _Case) -> Iterator[Members]:
    """The simplified paths of the folders in a case."""
    open_: list[tuple[Members, Members]] = [(case.members, ())]
    while open_:
        members, way = open_.pop()
        for child in case.tree.children(members):
            below = (*way, simplified(child[-1]))
            yield below
            if len(below) < _DEPTH:
                open_.append((child, below))


# --- Suspicious ---------------------------------------------------------------------------------


class _Mark(enum.Enum):
    """What the name of a folder says about it being a case."""

    NAME = enum.auto()  # named exactly like a case
    SPELLING = enum.auto()  # written like the cases


@_fixed
class _Compared:
    """The cases of a type and what they are compared with. `folders`: the cases and what is left
    over."""

    source: name_rule.Source
    pattern: Pattern
    cases: Sequence[_Case]
    folders: Sequence[_Placed]
    words: Words

    @property
    def without_number(self) -> bool:
        """Whether every folder counts as a case, with or without a number."""
        return self.source["without_number"] == "as_case"

    @functools.cached_property
    def named(self) -> Mapping[str, Sequence[PurePath]]:
        """The cases per name, as `comparable` writes it."""
        named: dict[str, list[PurePath]] = defaultdict(list)
        for case in self.cases:
            named[rel_path_text.comparable(case.name)].append(case.path)
        return dict(named)

    @functools.cached_property
    def _beside(self) -> Mapping[tuple[PurePath, str], PurePath]:
        """The cases per folder they lie in and name."""
        return {(path.parent, name): path for name, paths in self.named.items() for path in paths}

    def originals(self, inside: "_Inside") -> tuple[PurePath, ...]:
        """What a copy in a case was made of: the case beside the surrounding one, otherwise a few
        with its name."""
        name = rel_path_text.comparable(inside.members[-1])
        beside = self._beside.get((inside.case.path.parent, name))
        if beside:
            return (beside,)
        # Cut first: going through all of them for every copy takes minutes in a large company.
        return tuple(p for p in self.named.get(name, ())[:_MOST_OTHERS] if p != inside.path)

    def marks(self, tree: Tree, members: Members) -> tuple[int, _Mark | None]:
        """What makes a folder look like a case: the number of usual subfolders, and its name."""
        pattern, name = self.pattern, members[-1]
        usual = pattern.usual.count(tree, members)
        written = _spelling(name) in pattern.own_forms
        if rel_path_text.comparable(name) in pattern.names and (usual or written):
            return usual, _Mark.NAME
        if written and (self.without_number or self._own_number(name)):
            return usual, _Mark.SPELLING
        return usual, None

    def _own_number(self, name: str) -> bool:
        value, numbers = _value(_number(name, self.source)), self.pattern.numbers
        return value is not None and numbers is not None and numbers[0] <= value <= numbers[1]

    def collects(self, name: str) -> bool:
        """Whether a rule of the company names this folder of the first level as a collection
        folder. A pattern that also hits a made-up name of the same form, like `.*`, names none."""
        for entry in self.source["collection_folder"]:
            rule = {**self.source, "collection_folder": [entry]}
            hit = name_rule.collection_folder(name, rule)
            if hit is not None:
                others = _made_up(name)  # none for a name without a word, like "2019"
                named = others and not any(name_rule.collection_folder(o, rule) for o in others)
                return hit.depth > 0 and bool(named)
        return False

    def usual_in(self, case: _Case) -> int:
        return self.pattern.usual.count(case.tree, case.members)


def _made_up(name: str) -> set[str]:
    """Names of the same form: other words, but with the same first letters, so that a pattern for
    a part of the alphabet hits them too."""
    text = rel_path_text.comparable(name)
    others = {
        _AFTER_FIRST.sub(lambda m, c=letter: m[1] + c * len(m[2]), text)
        for letter in string.ascii_lowercase
    }
    return others - {text}  # "Zoo" would come out as itself


def suspicious(
    volumes: Sequence[Listed],
    sources: Sequence[name_rule.Source],
    patterns: Mapping[str, Pattern],
    words: Words,
) -> list[Finding]:
    """What is read in, but does not look like the other cases; one message per folder, the heaviest
    first. `patterns` comes from `learn` with the same volumes and sources."""
    free_folders_read = any(source["only_text"] for source in sources)
    placed = _placed(volumes, sources)
    compared: list[_Compared] = []
    free: list[_Placed] = []
    for source in sources:
        folders = placed[source["type"]]
        if free_folders_read:
            free += [f for f in folders if f.verdict is name_rule.Verdict.FREE_FOLDER]
            folders = [f for f in folders if f.verdict is not name_rule.Verdict.FREE_FOLDER]
        if not source["only_text"]:
            pattern, cases = patterns[source["type"]], _only_cases(folders)
            compared.append(
                _Compared(source=source, pattern=pattern, cases=cases, folders=folders, words=words)
            )
    findings = [finding for c in compared for check in _CHECKS for finding in check(c)]
    return one_per_folder([*findings, *_in_free_folders(compared, free)])


def one_per_folder(findings: Iterable[Finding]) -> list[Finding]:
    """The heaviest message of each folder, in a fixed order: the heaviest first, then the one with
    the most files. Subfolders read in as cases count before loose files: who leaves the files there
    on purpose would never learn of the subfolders."""
    weights, kinds = list(Weight), list(Kind)

    def rank(finding: Finding) -> tuple[int, int, int, list[str], int]:
        weight, kind = weights.index(finding.weight), kinds.index(finding.kind)
        others = [str(path) for path in finding.others]
        return weight, kind, -len(others), others, len(finding.rel_path)

    heaviest: dict[PurePath, Finding] = {}
    for finding in sorted(findings, key=rank):
        place = finding.volume / finding.rel_path
        kept = heaviest.setdefault(place, finding)
        if kept.kind is Kind.LOOSE_FILES and finding.kind is Kind.SUBFOLDER_AS_CASE:
            heaviest[place] = finding
    return [
        finding
        for path, finding in sorted(
            heaviest.items(),
            key=lambda item: (weights.index(item[1].weight), -item[1].files, str(item[0])),
        )
    ]


@_fixed
class _Inside:
    """A folder in a case that does not belong there. If it looks like a case itself: `strong` by
    its subfolders, otherwise only by its name."""

    case: _Case
    members: Members
    kind: Kind
    usual: int = 0
    mark: _Mark | None = None
    strong: bool = False
    originals: tuple[PurePath, ...] = ()  # of a copy

    @property
    def path(self) -> PurePath:
        return self.case.listed.volume.path.joinpath(*self.members)

    @property
    def finding(self) -> Finding:
        sure = self.strong and (self.usual >= 3 or self.mark is not None)
        weight = Weight.WRONG if sure else Weight.SUSPICION
        others = (self.case.path, *self.originals)[:_MOST_OTHERS]
        return _noticed(self.case.listed, self.members, self.kind, weight, others=others)


def _in_cases(compared: _Compared) -> Iterator[Finding]:
    """Cases and copies of cases inside a case, and collection folders read in as one case."""
    by_name: dict[tuple[_Mark | None, int], list[_Inside]] = defaultdict(list)
    directly: dict[PurePath, list[_Inside]] = defaultdict(list)
    for case in compared.cases:
        strong = []
        for inside in _inside(compared, case):
            if inside.kind is Kind.IN_ITSELF:
                yield inside.finding
                continue
            level = len(inside.members) - len(case.members)
            if level == 1:
                directly[case.path].append(inside)
            if inside.strong:
                strong.append(inside)
            else:
                by_name[inside.mark, level].append(inside)
        many = len(strong) * 2 >= len(case.tree.children(case.members))
        if strong and many and not compared.usual_in(case):
            sure = len(strong) > 1 or strong[0].usual >= 3
            weight = Weight.WRONG if sure else Weight.SUSPICION
            others = tuple(inside.path for inside in strong)
            kind = Kind.COLLECTION_FOLDER_AS_CASE
            yield _noticed(case.listed, case.members, kind, weight, others=others)
        else:
            yield from (inside.finding for inside in strong)
    for (_, level), group in by_name.items():
        around = dict.fromkeys(inside.case.path for inside in group)
        if len(around) < USUAL_FROM:  # otherwise a habit
            yield from (inside.finding for inside in group)
        elif level == 1:  # but not that of folders per year, each full of cases
            for path in around:
                yield from _full_of_cases(compared, directly[path])


def _full_of_cases(compared: _Compared, found: Sequence[_Inside]) -> Iterator[Finding]:
    """A collection folder read in as one case, told only by the names of its folders. `found`:
    those that look like a case."""
    case = found[0].case
    many = len(found) >= 2 and len(found) * 2 >= len(case.tree.children(case.members))
    if many and not compared.usual_in(case):
        others = tuple(inside.path for inside in found)
        kind = Kind.COLLECTION_FOLDER_AS_CASE
        yield _noticed(case.listed, case.members, kind, Weight.SUSPICION, others=others)


def _inside(compared: _Compared, case: _Case) -> Iterator[_Inside]:
    """The outermost folders in a case that look like a case."""
    tree, pattern = case.tree, compared.pattern
    own_name = rel_path_text.comparable(case.name)
    open_ = [(child, (simplified(child[-1]),)) for child in reversed(tree.children(case.members))]
    while open_:
        members, way = open_.pop()
        name = members[-1]
        if tree.folder(members).excluded:
            continue
        if rel_path_text.comparable(name) == own_name:
            yield _Inside(case=case, members=members, kind=Kind.IN_ITSELF)
            continue
        usual, mark = compared.marks(tree, members)
        strong = usual >= 2 and way[-1] not in INCIDENTAL
        if (strong or mark) and (way not in pattern.places or mark is _Mark.NAME):
            number = _number(name, compared.source)
            if number is None or number != case.number:  # otherwise a part of the same case
                kind = Kind.COPY_IN_CASE if mark is _Mark.NAME else Kind.CASE_IN_CASE
                inside = _Inside(
                    case=case, members=members, kind=kind, usual=usual, mark=mark, strong=strong
                )
                if kind is Kind.COPY_IN_CASE:
                    inside = dataclasses.replace(inside, originals=compared.originals(inside))
                yield inside
                continue
        if len(way) < _DEPTH:
            below = reversed(tree.children(members))
            open_.extend((child, (*way, simplified(child[-1]))) for child in below)


def _no_case(compared: _Compared) -> Iterator[Finding]:
    """Cases that are probably none: subfolders, templates, office folders."""
    subfolders: dict[PurePath, list[_Case]] = defaultdict(list)
    main_folders: dict[PurePath, list[_Case]] = defaultdict(list)
    for case in compared.cases:
        if not case.number and simplified(case.name) in compared.pattern.usual.known:
            if len(case.members) == 1:
                yield _of_case(case, Kind.SUBFOLDER_BESIDE)
            else:
                subfolders[case.path.parent].append(case)
        elif case.number and compared.words.template(case.name):
            yield _of_case(case, Kind.NO_CASE)
        elif compared.without_number:
            main_folders[case.listed.volume.path / case.members[0]].append(case)
    for cases in subfolders.values():
        first, others = cases[0], tuple(case.path for case in cases)
        files = sum(case.tree.file_count(case.members) for case in cases)
        kind = Kind.SUBFOLDER_AS_CASE
        yield _noticed(
            first.listed, first.members[:-1], kind, Weight.WRONG, files=files, others=others
        )
    yield from _different(compared, list(main_folders.values()))


def _different(compared: _Compared, main_folders: Sequence[Sequence[_Case]]) -> Iterator[Finding]:
    """Without numbers everything counts as a case: folders directly on the volume that are none,
    and single cases that look different from the others. `main_folders`: the cases per folder."""
    pattern, words = compared.pattern, compared.words
    # An unreadable case is not one without subfolders.
    bare = [[c for c in cases if not compared.usual_in(c) and c.readable] for cases in main_folders]
    forms = Counter(_spelling(cases[0].members[0]) for cases in main_folders)
    uniform = len(main_folders) >= 5 and max(forms.values()) >= 0.5 * len(main_folders)
    few = sum(map(len, bare)) <= max(USUAL_FROM, 0.1 * pattern.cases)
    often = {s.form: s.cases for s in pattern.spellings if s.cases >= USUAL_FROM}
    # Another spelling says something only if nearly all cases are written in a few ways.
    telling = sum(often.values()) >= 0.7 * pattern.cases and (
        pattern.common_structure or any(_has_marks(s.form) for s in pattern.spellings[:1])
    )
    for cases, without in zip(main_folders, bare, strict=True):
        first = cases[0]
        main = first.members[:1]
        foreign = uniform and len(first.members) > 1 and forms[_spelling(main[0])] < 3
        suspected = words.office(main[0]) or (foreign and pattern.usual.share >= 0.3)
        if len(without) == len(cases) and suspected and not compared.collects(main[0]):
            files = sum(case.tree.file_count(case.members) for case in cases)
            yield _noticed(first.listed, main, Kind.NO_CASE, Weight.SUSPICION, files=files)
            continue
        for case in without:
            named = words.office(case.name) or words.template(case.name)
            other = telling and _spelling(case.name) not in often
            if named or other or (few and pattern.common_structure):
                yield _of_case(case, Kind.LOOKS_DIFFERENT)


def _wrong_level(compared: _Compared) -> Iterator[Finding]:
    """Folders written as is rare on their level, but usual on another one."""
    found: dict[Members, tuple[Listed, Members]] = {}
    for folder in compared.folders:
        root = folder.place[: -len(folder.members)]
        for level in range(1, len(folder.members) + 1):
            members = folder.members[:level]
            found.setdefault(root + members, (folder.listed, members))
    levels: dict[int, Counter[str]] = defaultdict(Counter)
    for _, members in found.values():
        levels[len(members)][_spelling(members[-1])] += 1
    usual = {
        level: {
            form
            for form, count in forms.items()
            if count >= max(3 if level == 1 else USUAL_FROM, 0.15 * forms.total())
        }
        for level, forms in levels.items()
    }
    with_cases = {
        case.listed.volume.path / case.members[0]
        for case in compared.cases
        if compared.usual_in(case) or not case.readable
    }
    for listed, members in found.values():
        level, form = len(members), _spelling(members[-1])
        if (
            level == 1
            and compared.without_number
            and compared.words.office(members[0])
            and listed.volume.path / members[0] not in with_cases
        ):
            continue  # an office folder beside the clients has not slipped; `_different` names it
        forms = levels[level]
        if form in usual[level] or forms[form] >= USUAL_FROM:
            continue
        if sum(forms[other] for other in usual[level]) < 0.7 * forms.total():
            continue
        fitting = [other for other, its_forms in usual.items() if form in its_forms]
        if fitting and not (level == 1 and compared.collects(members[0])):
            kind = Kind.LEVEL_TOO_HIGH if min(fitting) > level else Kind.LEVEL_TOO_LOW
            files = _files(compared, listed, members)
            yield _noticed(listed, members, kind, Weight.SUSPICION, files=files)


def _files(compared: _Compared, listed: Listed, members: Members) -> int:
    """The files in a folder and below it as the account counts them: those of the operating system
    only in a case."""
    cases = {case.members for case in compared.cases if case.listed is listed}
    return sum(
        len(folder.files)
        if any(folder.members[:level] in cases for level in range(1, len(folder.members) + 1))
        else len(loose_files(folder.files))
        for folder in listed.tree.under(members)
    )


# From the word for a copy on, to the end; at the beginning ("Copy of ...") nothing would be left.
_COPY = re.compile(r"(?<=.)[\s_\-]*\(?(?<![^\W\d_])(?:kopie|copy|copia)(?![^\W\d_]).*$")


def _twice(compared: _Compared) -> Iterator[Finding]:
    """The same case in two places, or a copy beside it."""
    same: dict[str, list[_Case]] = defaultdict(list)
    copies: set[Members] = set()
    for case in compared.cases:
        name = rel_path_text.comparable(case.name)
        original = _COPY.sub("", name).strip()
        same[original].append(case)
        if original != name.strip():
            copies.add(case.place)
    groups = [cases for cases in same.values() if len(cases) > 1]
    habit = len(groups) >= USUAL_FROM and len(groups) > 0.05 * len(same)
    for cases in groups:
        copied = [case for case in cases if case.place in copies]
        own_form = _spelling(cases[0].name) in compared.pattern.own_forms
        if not copied and (habit or not own_form):
            continue
        originals = [case.path for case in cases if case.place not in copies]
        beside = {path.parent: path for path in originals}
        first = [*originals, *(case.path for case in copied)][: _MOST_OTHERS + 1]
        for found in copied or cases[-1:]:
            own = found.path
            near = dict.fromkeys([beside.get(own.parent, first[0]), *first])
            others = tuple(path for path in near if path != own)[:_MOST_OTHERS]
            yield _noticed(
                found.listed, found.members, Kind.EXISTS_TWICE, Weight.SUSPICION, others=others
            )


def _years(compared: _Compared) -> Iterator[Finding]:
    """Collection folders of a year, each read in as one case."""
    years = _inside_years(compared.cases, compared.source)
    for case in compared.cases:
        if case.place in years:
            others = tuple(case.listed.volume.path.joinpath(*m) for m in years[case.place])
            kind = Kind.COLLECTION_FOLDER_AS_CASE
            yield _noticed(case.listed, case.members, kind, Weight.SUSPICION, others=others)


# Each check gets the cases of one type.
_CHECKS: tuple[Callable[[_Compared], Iterator[Finding]], ...] = (
    _in_cases,
    _no_case,
    _wrong_level,
    _twice,
    _years,
)


def _in_free_folders(all_: Sequence[_Compared], free: Iterable[_Placed]) -> Iterator[Finding]:
    """What in free folders looks like a case, and collection folders read in as a free folder."""
    # What another volume reads as a case is not only a free folder; `account` names it.
    read = {case.place for compared in all_ for case in compared.cases}
    sources = [compared.source for compared in all_]
    for folder in free:
        if folder.place in read:
            continue
        found = dict(_like_cases(all_, folder, read))
        source = name_rule.source_from(sources, folder.listed.volume.type)
        collected: set[Members] = set()
        if source and folder.members not in found:  # otherwise a case itself
            collected = _collected(folder, source, read)
        weights = [Weight.SUSPICION]
        for members, findings in found.items():
            if members[: len(folder.members) + 1] in collected:
                weights += [finding.weight for finding in findings]
            else:
                yield from findings
        if collected:
            weight = min(weights, key=list(Weight).index)
            kind = Kind.UNKNOWN_COLLECTION_FOLDER
            yield _noticed(folder.listed, folder.members, kind, weight)


def _collected(folder: _Placed, source: name_rule.Source, read: Set[Members]) -> set[Members]:
    """The cases directly in a free folder by the name rule of its volume, if it holds at least two
    and they are at least half of its folders."""
    tree, root = folder.tree, folder.place[: -len(folder.members)]
    children = tree.children(folder.members)
    cases = {
        child
        for child in children
        if name_rule.classify(child[-1], source) is name_rule.Verdict.CASE
        and not tree.folder(child).excluded
        and root + child not in read
    }
    return cases if len(cases) >= 2 and len(cases) * 2 >= len(children) else set()


def _like_cases(
    all_: Sequence[_Compared], folder: _Placed, read: Set[Members]
) -> Iterator[tuple[Members, list[Finding]]]:
    """The outermost folders in a free folder that look like a case of one of the types."""
    root = folder.place[: -len(folder.members)]
    open_ = [folder.members]
    while open_:
        members = open_.pop()
        if folder.tree.folder(members).excluded or root + members in read:
            continue
        findings = [
            finding
            for compared in all_
            if (finding := _as_free_folder(compared, folder.listed, members))
        ]
        if findings:
            yield members, findings
        else:
            open_.extend(folder.tree.children(members))


def _as_free_folder(compared: _Compared, listed: Listed, members: Members) -> Finding | None:
    usual, mark = compared.marks(listed.tree, members)
    if usual < 3 and not (mark and (usual or compared.source["number_pattern"])):
        return None
    others: tuple[PurePath, ...] = ()
    if mark is _Mark.NAME:
        same = compared.named.get(rel_path_text.comparable(members[-1]), ())
        others = tuple(same[:_MOST_OTHERS])
    weight = Weight.WRONG if mark and usual >= 2 else Weight.SUSPICION
    return _noticed(listed, members, Kind.CASE_AS_FREE_FOLDER, weight, others=others)


def _of_case(case: _Case, kind: Kind) -> Finding:
    return _noticed(case.listed, case.members, kind, Weight.SUSPICION)


def _noticed(
    listed: Listed,
    members: Members,
    kind: Kind,
    weight: Weight,
    *,
    files: int | None = None,
    others: tuple[PurePath, ...] = (),
) -> Finding:
    """A message of the comparison; without `files` everything in the folder counts."""
    return Finding(
        part=Part.SUSPICIOUS,
        kind=kind,
        rel_path="/".join(members),
        volume=listed.volume.path,
        weight=weight,
        files=listed.tree.file_count(members) if files is None else files,
        others=others,
    )


# --- Account ------------------------------------------------------------------------------------


@_fixed
class Account(account_rule.Account):
    """The account with all files counted: `case_files`, `free_files`, `outside_files`,
    `loose_files` and `unknown_files` together are the files listed, each one once.

    `not_read_yet` is always 0: whether something has been read in is not known here. Files in
    excluded folders are not known either, only the folders are counted."""

    outside_files: int
    unknown_files: int


@dataclasses.dataclass(kw_only=True, eq=False)
class _Claim:
    """What a volume does with folders: `top` is the case, free folder or left-over folder they lie
    in. `level`: only `top` itself, a level above the cases. `files` count here, each file at one
    claim; `shared`: another volume has the better claim to one of the folders. `skipped`: a free
    folder left over because one of another volume has its name."""

    listed: Listed
    top: Members
    pot: account_rule.Pot
    level: bool = False
    files: int = 0
    shared: bool = False
    skipped: bool = False

    @property
    def path(self) -> PurePath:
        return self.listed.volume.path.joinpath(*self.top)

    @property
    def rank(self) -> int:
        """The lowest wins: what one volume reads is not missing, and what one goes through on the
        way to its cases is not unknown."""
        return _RANK.index(self.pot) + (self.pot is account_rule.Pot.LEFT_OVER and not self.level)

    @property
    def left_over(self) -> bool:
        """Whether something is left over here: not if other volumes take all of it."""
        if self.pot is not account_rule.Pot.LEFT_OVER:
            return False
        return self.files > 0 or not (self.level or self.shared)

    def count(self, names: Sequence[str]) -> int:
        """How many of the files directly in a folder count here."""
        read_whole = self.pot in _READ and not self.level
        return len(names if read_whole else loose_files(names))


_READ = (account_rule.Pot.CASE, account_rule.Pot.FREE_FOLDER)
_RANK = (*_READ, account_rule.Pot.OUTSIDE, account_rule.Pot.LEFT_OVER)
_TALLY = {  # names in `Account`: the folders and their files
    account_rule.Pot.CASE: ("cases", "case_files"),
    account_rule.Pot.FREE_FOLDER: ("free_folders", "free_files"),
    account_rule.Pot.OUTSIDE: ("outside_folders", "outside_files"),
}


def account(
    volumes: Sequence[Listed], sources: Sequence[name_rule.Source]
) -> tuple[Account, list[Finding]]:
    """The account of all volumes and what in it needs a look. If volumes lie in one another, each
    file still counts once."""
    calculation = _Calculation(volumes, sources)
    findings = [
        *calculation.same_name(),
        *calculation.left_over(),
        *calculation.read_twice(),
        *_not_given(volumes),
    ]
    return calculation.account(), findings


class _Calculation:
    def __init__(self, volumes: Sequence[Listed], sources: Sequence[name_rule.Source]) -> None:
        self.sources = sources
        self.free_folders_read = any(source["only_text"] for source in sources)
        self.outside_folders = 0
        self.claims: list[_Claim] = []
        # Per folder, by its place: who claims it, and the names of the files directly in it.
        self.claimed: dict[Members, list[_Claim]] = defaultdict(list)
        self.names: dict[Members, tuple[str, ...]] = {}
        for listed, place in zip(volumes, _places(volumes), strict=True):
            source = name_rule.source_from(sources, listed.volume.type)
            self.folder(listed, place, (), source)
        self.same_labels = name_rule.same_label((listed.volume for listed in volumes), sources)
        self.skip()
        self.usual = {type_: _usual(cases) for type_, cases in _cases(volumes, sources).items()}
        for place, claims in self.claimed.items():
            names = self.names[place]
            winner = min(claims, key=lambda claim: (claim.rank, -claim.count(names)))
            winner.files += winner.count(names)
            for claim in claims:
                claim.shared |= claim is not winner

    def folder(
        self, listed: Listed, place: Members, members: Members, source: name_rule.Source | None
    ) -> None:
        """Claims a folder with all below it, or goes on below."""
        folder = listed.tree.folder(members)
        if folder.excluded:
            self.outside_folders += 1
            return
        verdict, _ = name_rule.place(members, source)
        pot = None
        if members:
            pot = account_rule.folder(
                members, source, locked=False, free_folders_read=self.free_folders_read
            )
        # Below a collection folder that is not read by itself the cases count one by one.
        if pot is None or (pot is account_rule.Pot.OUTSIDE and verdict is None):
            loose = account_rule.loose(members, source)
            self.claim(_Claim(listed=listed, top=members, pot=loose, level=True), place, [folder])
            for child in listed.tree.children(members):
                self.folder(listed, place, child, source)
        else:
            below = listed.tree.under(members)
            self.claim(_Claim(listed=listed, top=members, pot=pot), place, below)

    def claim(self, claim: _Claim, place: Members, folders: Iterable[TreeFolder]) -> None:
        self.claims.append(claim)
        for folder in folders:
            if not folder.excluded:
                here = place + folder.members
                self.claimed[here].append(claim)
                # Not every volume need have been able to read it.
                self.names[here] = max(folder.files, self.names.get(here, ()), key=len)

    def skip(self) -> None:
        """Leaves over the free folders whose name an earlier volume has already given."""
        free: dict[locations.Volume, dict[Members, _Claim]] = defaultdict(dict)
        for claim in self.claims:
            if claim.pot is not account_rule.Pot.FREE_FOLDER:
                continue
            if claim.level and not loose_files(claim.listed.tree.folder(claim.top).files):
                continue
            # As in reading in, which tells two Unicode forms apart.
            free[claim.listed.volume][tuple(map(str.casefold, claim.top))] = claim
        for same in self.same_labels:
            for name, claim in free[same.volume].items():
                before = same.loose_files if claim.level else same.folders
                claim.skipped = any(name in free[volume] for volume in before)
        for claim in self.claims:
            if claim.skipped:
                claim.pot = account_rule.Pot.LEFT_OVER

    # --- Results --------------------------------------------------------------------------------

    def same_name(self) -> Iterator[Finding]:
        """One entry per volume, also if no folder is there twice yet: the first one would stay
        unread without a word."""
        for same in self.same_labels:
            skipped = (c for c in self.claims if c.skipped and c.listed.volume == same.volume)
            files = sum(claim.files for claim in skipped)
            yield Finding(
                part=Part.ACCOUNT,
                kind=Kind.SAME_NAME,
                rel_path="",
                volume=same.volume.path,
                weight=Weight.MISSING if files else Weight.HINT,
                files=files,
                others=tuple(volume.path for volume in same.others),
            )

    def account(self) -> Account:
        tally = Counter({"outside_folders": self.outside_folders})
        for claim in self.claims:
            if claim.pot is account_rule.Pot.LEFT_OVER:
                tally["loose_files" if claim.level else "unknown_files"] += claim.files
                tally["unknown_folders"] += claim.left_over and not claim.level
                continue
            folders, files = _TALLY[claim.pot]
            tally[files] += claim.files
            # Of the levels only an open volume with loose files counts, as a folder of its own.
            tally[folders] += not claim.level or (claim.pot in _READ and claim.files > 0)
        return Account(**{field.name: tally[field.name] for field in dataclasses.fields(Account)})

    def left_over(self) -> Iterator[Finding]:
        for claim in self.claims:
            if claim.left_over and not claim.skipped:
                kind = Kind.LOOSE_FILES if claim.level else self.kind(claim)
                weight = Weight.MISSING if claim.files else Weight.HINT
                yield _finding(claim, kind, weight, claim.files)

    def kind(self, claim: _Claim) -> Kind:
        """What a left-over folder probably is."""
        tree, type_ = claim.listed.tree, claim.listed.volume.type
        usual = self.usual.get(type_, Usual())
        if simplified(claim.top[-1]) in usual.known:
            return Kind.SUBFOLDER_BESIDE
        source = name_rule.source_from(self.sources, type_)

        def like_case(folder: Members) -> bool:
            if source and name_rule.classify(folder[-1], source) is name_rule.Verdict.CASE:
                return True
            return usual.count(tree, folder) >= 2

        children = tree.children(claim.top)
        cases = sum(1 for child in children if like_case(child))
        if cases and cases * 2 >= len(children):
            return Kind.UNKNOWN_COLLECTION_FOLDER
        own = usual.count(tree, claim.top)
        if own >= 2 or (own and usual.share >= STRONG_SHARE):
            return Kind.CASE_WITHOUT_NUMBER
        return Kind.UNKNOWN_FOLDER

    def read_twice(self) -> Iterator[Finding]:
        """One entry per outermost case or free folder, with what else is read in it."""
        files: Counter[_Claim] = Counter()
        others: dict[_Claim, dict[PurePath, None]] = defaultdict(dict)
        for place, claims in self.claimed.items():
            readers = [claim for claim in claims if claim.pot in _READ]
            if len(readers) < 2:
                continue
            # Twice is what a second one reads too: not every reader counts the same files.
            count = sorted(claim.count(self.names[place]) for claim in readers)[-2]
            if count:
                first, *rest = sorted(readers, key=lambda claim: len(claim.path.parts))
                files[first] += count
                others[first].update(dict.fromkeys(claim.path for claim in rest))
        for claim, count in files.items():
            yield _finding(claim, Kind.READ_TWICE, Weight.WRONG, count, tuple(others[claim]))


def _finding(
    claim: _Claim, kind: Kind, weight: Weight, files: int, others: tuple[PurePath, ...] = ()
) -> Finding:
    return Finding(
        part=Part.ACCOUNT,
        kind=kind,
        rel_path="/".join(claim.top),
        volume=claim.listed.volume.path,
        weight=weight,
        files=files,
        others=others,
    )


def _root(listed: Listed) -> Members:
    return tuple(rel_path_text.comparable(part) for part in listed.volume.path.parts)


def _places(volumes: Sequence[Listed]) -> list[Members]:
    """Per volume the place of its root, equal for the same folder. If another volume lists the
    root, the spelling there counts: the config may write it differently."""
    places: dict[int, Members] = {}
    done: list[tuple[Members, int]] = []
    for number in sorted(range(len(volumes)), key=lambda i: len(volumes[i].volume.path.parts)):
        root = _root(volumes[number])
        places[number] = root
        for outer, other in done:
            if root[: len(outer)] == outer:
                found = volumes[other].tree.find(root[len(outer) :])
                if found is not None:
                    places[number] = places[other] + found
                    break
        done.append((root, number))
    return [places[number] for number in range(len(volumes))]


def _not_given(volumes: Sequence[Listed]) -> Iterator[Finding]:
    """The folders next to the volumes that nobody named; only the name, nothing is counted."""
    roots = [_root(listed) for listed in volumes]
    seen: set[Members] = set()
    for listed, own in zip(volumes, roots, strict=True):
        for name in sorted(listed.neighbours):
            place = (*own[:-1], rel_path_text.comparable(name))
            given = any(place[: len(r)] == r or r[: len(place)] == place for r in roots)
            if given or place in seen:
                continue
            seen.add(place)
            yield Finding(
                part=Part.ACCOUNT,
                kind=Kind.NOT_GIVEN,
                rel_path=name,
                volume=listed.volume.path.parent,
                weight=Weight.HINT,
                files=0,
            )
