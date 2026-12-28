"""Series: which files of a case are mass data, which the AI leaves out; a sample decides.

Recognition is by file pattern, never by subject area, in two steps:

1. `proposal` groups the files by folder and name pattern (date and number folders
   count toward the folder above, a year folder is an ordinary folder) and names, for each group
   that is large enough, the sample. Groups without a text reader are at once a series without
   text. Switched off (`read.series_enabled`), it finds none.
2. The caller reads the files, at least the sample (`Candidate.sample`).
3. `decide` compares the texts of the sample and sorts every file in exactly once:
   series member, single, mail, without text, archive or outlier.

Always single are mails, archives, files under a folder from `read.always_ingest` and
files with a word from `read.never_series_file_word` in the name.

Pure: which extensions have a text reader and which are archives is told by the caller (reader
and archives own that), the other values come from the config.
"""

import dataclasses
import itertools
import re
from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import date, datetime
from typing import Any, Protocol

from vbkb.base import rel_path_text

VERSION = 2  # Raise it when the rule decides differently: every case is then read again once

# Remarks as keys of the wording: the rule stays without text; who writes, writes the text.
REMARK_WITHOUT_TEXT = "series.remark.without_text"
REMARK_PARTIAL = "series.remark.partial"
REMARK_OUTLIER = "series.remark.outlier"

WINDOW = 3  # Words per word group when comparing the sample
EXAMPLE = 3  # Names that a series names as an example
PREAMBLE_LETTERS = 2  # such short words before a number belong to the number ("KW 12", "K-12")
LARGEST_REMAINDER = 1  # Date and number folders: at most this many pieces without a digit ...
LARGEST_LETTERS = 3  # ... with at most this many letters

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)

_DELIMITER = "-_.+() "
_PIECES = re.compile(r"[-_.+() ]+|[^-_.+() ]+")
_SEPARATOR = re.compile(r"[-_.+() ]+")
_REL_PATH_SEPARATOR = re.compile(r"[\\/]+")
_OUTLINE = re.compile(r"\d+\.\s")  # "10. Protokolle", "1. AR"
_WORD = re.compile(r"[^\W\d_]+")
_FIGURES = re.compile(r"\d+")


class FileImage(Protocol):
    """What the rule needs from a file: path in the case (with `/`) and date."""

    @property
    def rel_path(self) -> str: ...

    @property
    def date(self) -> datetime: ...


@_fixed
class File:
    """A file of the case, as the rule needs it."""

    rel_path: str
    date: datetime


@_fixed
class SeriesRule:
    """The values of the series recognition for a round. Words and extensions lowercase,
    extensions without a dot."""

    enabled: bool
    threshold: int
    threshold_hint: int
    sample: int
    similar: float
    outlier_share: float
    always_ingest: tuple[str, ...]
    series_folder: tuple[str, ...]
    never_series_file_word: tuple[str, ...]
    series_file_word: tuple[str, ...]
    mail_extensions: frozenset[str]
    text_extensions: frozenset[str]
    archive_extensions: frozenset[str]

    @classmethod
    def disabled(
        cls,
        value: Callable[[str], Any],
        *,
        text_extensions: Collection[str],
        archive_extensions: Collection[str],
    ) -> "SeriesRule":
        """From the config (`value` like `Settings.value`); learned terms are already in
        their lists there."""
        return cls(
            enabled=value("read.series_enabled"),
            threshold=value("read.threshold_series"),
            threshold_hint=value("read.threshold_series_folder"),
            sample=value("read.series_sample"),
            similar=value("read.series_similar"),
            outlier_share=value("read.series_outlier_share"),
            always_ingest=_words(value("read.always_ingest")),
            series_folder=_words(value("read.series_folder")),
            never_series_file_word=_words(value("read.never_series_file_word")),
            series_file_word=_words(value("read.series_file_word")),
            mail_extensions=_extensions(value("read.mail_extensions")),
            text_extensions=_extensions(text_extensions),
            archive_extensions=_extensions(archive_extensions),
        )

    def with_text(self, extension: str) -> bool:
        """Whether there is a text reader for the extension."""
        return _extension_pure(extension) in self.text_extensions


@_fixed
class Period:
    from_: date
    until: date


@_fixed
class Candidate:
    """A group that is large enough and whose sample must be read.

    `term` is the hint (series folder term or series file word) that lowered the threshold
    and decides with a dissimilar sample; empty without a hint.
    """

    rel_path: str
    pattern: str
    extension: str
    members: tuple[str, ...]
    sample: tuple[str, ...]
    example: tuple[str, ...]
    period: Period
    term: str | None


@_fixed
class Series:
    """A recognized series: the fields of the manifest (`series`) plus `members` and `term`.

    `term` is set only if it decided (`via_term`); `without_text` means: the extension
    has no text reader, there is then no sample. `remark` is a key of the wording
    (`REMARK_…`), the manifest gets its text.
    """

    rel_path: str
    count: int
    period: Period
    pattern: str
    extension: str
    example: tuple[str, ...]
    sample: tuple[str, ...]
    similar: float | None
    without_text: bool
    remark: str | None
    via_term: bool
    term: str | None
    members: tuple[str, ...]


@_fixed
class Reject:
    """A group whose sample was too dissimilar; its files are read singly."""

    rel_path: str
    pattern: str
    similar: float
    count: int


@_fixed
class Proposal:
    """Result of the first step."""

    files: tuple[FileImage, ...]
    rules: SeriesRule
    candidates: tuple[Candidate, ...]
    without_text: tuple[Series, ...]

    @property
    def too_read(self) -> tuple[str, ...]:
        """The paths of the samples, each once."""
        return tuple(dict.fromkeys(rel_path for k in self.candidates for rel_path in k.sample))


@_fixed
class Result:
    """Every file exactly once: as a member of a series or in exactly one of the lists (paths in
    the order of the input)."""

    series_list: tuple[Series, ...]
    reject: tuple[Reject, ...]
    single: tuple[str, ...]  # with text reader, no mail
    mails: tuple[str, ...]
    without_text: tuple[str, ...]  # without text reader, no archive
    archives: tuple[str, ...]
    outlier: tuple[str, ...]  # get `REMARK_OUTLIER`


# --- Building blocks ------------------------------------------------------------------------


def pattern(name: str) -> str:
    """Name pattern of a file: lowercase (`casefold`, "ß" becomes "ss" as in the recording), every
    piece with a digit becomes `#`, a word of at most two letters before a number belongs to
    it, separators merged and dropped at the end; the extension is part of it."""
    stem, extension = _split(name)
    pieces = _PIECES.findall(stem.casefold())
    parts: list[str] = []
    i = 0
    while i < len(pieces):
        piece = pieces[i]
        if piece[0] in _DELIMITER:
            parts.append(piece[0])
        elif _with_digit(piece):
            parts.append("#")
        elif piece.isalpha() and len(piece) <= PREAMBLE_LETTERS and _figure_following(pieces, i):
            parts.append("#")
            i += 2 if _with_digit(pieces[i + 1]) else 3
            continue
        else:
            parts.append(piece)
        i += 1
    shape = "".join(parts).rstrip(_DELIMITER)
    return f"{shape}.{extension}" if extension else shape


def collection_folder(folder: str) -> str:
    """The folder that a folder counts toward for series: the path up to before the first date or
    number folder (which counts, with everything below it, toward the folder above). A year folder
    is an ordinary folder."""
    members = [member for member in _REL_PATH_SEPARATOR.split(folder) if member]
    for place, member in enumerate(members):
        if _almost_only_digits(member) and not _year(member):
            return "/".join(members[:place])
    return "/".join(members)


def similar(texts: Iterable[str | None]) -> float | None:
    """Similarity of the texts as the share of common word groups (three words, digits do not
    count); the most dissimilar pair is decisive. Fewer than two texts with words: nothing."""
    quantities = [quantity for quantity in map(_word_group, texts) if quantity]
    if len(quantities) < 2:
        return None
    return min(len(a & b) / len(a | b) for a, b in itertools.combinations(quantities, 2))


# --- First step -----------------------------------------------------------------------------


def proposal(files: Iterable[FileImage], rules: SeriesRule) -> Proposal:
    """Form groups and name what must be read of them."""
    files = tuple(files)
    if not rules.enabled:
        return Proposal(files=files, rules=rules, candidates=(), without_text=())
    groups: dict[tuple[str, str], list[FileImage]] = {}
    for file in files:
        if _always_single(file.rel_path, rules):
            continue
        folder, name = _folder_and_name(file.rel_path)
        groups.setdefault((collection_folder(folder), pattern(name)), []).append(file)
    candidates: list[Candidate] = []
    without_text: list[Series] = []
    for (folder, shape), members in groups.items():
        term = _hint(folder, shape, rules)
        threshold = rules.threshold if term is None else rules.threshold_hint
        if len(members) < threshold:
            continue
        candidate = _candidate(folder, shape, members, term, rules)
        if rules.with_text(candidate.extension):
            candidates.append(candidate)
        else:
            without_text.append(_series(candidate, sample=(), without_text=True))
    return Proposal(
        files=files, rules=rules, candidates=tuple(candidates), without_text=tuple(without_text)
    )


# --- Second step ----------------------------------------------------------------------------


def decide(proposal: Proposal, texts: Mapping[str, str | None]) -> Result:
    """Decides with the read texts of the sample (`None` or empty = without text)."""
    missing = [rel_path for rel_path in proposal.too_read if rel_path not in texts]
    if missing:
        raise ValueError(f"Sample texts missing: {', '.join(missing)}")
    rules = proposal.rules
    series_list = list(proposal.without_text)
    reject: list[Reject] = []
    for candidate in proposal.candidates:
        sample = [texts[rel_path] for rel_path in candidate.sample]
        with_word = sum(1 for text in sample if _word_group(text))
        if with_word == 0:
            series_list.append(_series(candidate, remark=REMARK_WITHOUT_TEXT))
        elif with_word == 1:
            series_list.append(_series(candidate, remark=REMARK_PARTIAL))
        else:
            value = similar(sample)
            assert value is not None
            if value >= rules.similar:
                series_list.append(_series(candidate, similar=value))
            elif candidate.term is not None:
                series_list.append(_series(candidate, similar=value, term=candidate.term))
            else:
                reject.append(
                    Reject(
                        rel_path=candidate.rel_path,
                        pattern=candidate.pattern,
                        similar=value,
                        count=len(candidate.members),
                    )
                )
    order = {file.rel_path: place for place, file in enumerate(proposal.files)}
    series_list.sort(key=lambda series: order[series.members[0]])
    return _classify(proposal.files, rules, tuple(series_list), tuple(reject))


def _classify(
    files: tuple[FileImage, ...],
    rules: SeriesRule,
    series_list: tuple[Series, ...],
    reject: tuple[Reject, ...],
) -> Result:
    in_series = {member for series in series_list for member in series.members}
    outlier = _outlier(files, rules, series_list, in_series)
    lists: dict[str, list[str]] = {
        "single": [],
        "mails": [],
        "without_text": [],
        "archives": [],
        "outlier": [],
    }
    for file in files:
        if file.rel_path in in_series:
            continue
        if file.rel_path in outlier:
            items = "outlier"
        else:
            items = _type(file.rel_path, rules)
        lists[items].append(file.rel_path)
    return Result(
        series_list=series_list,
        reject=reject,
        **{name: tuple(rel_paths) for name, rel_paths in lists.items()},
    )


def _outlier(
    files: tuple[FileImage, ...],
    rules: SeriesRule,
    series_list: tuple[Series, ...],
    in_series: set[str],
) -> set[str]:
    """Files outside series in folders that consist of series with text by more than the share;
    folders from "always ingest" do not count."""
    with_text = {
        member
        for series in series_list
        if not series.without_text and series.remark != REMARK_WITHOUT_TEXT
        for member in series.members
    }
    per_folder: dict[str, list[str]] = {}
    for file in files:
        folder, _ = _folder_and_name(file.rel_path)
        if not _under_always_ingest(folder, rules):
            per_folder.setdefault(collection_folder(folder), []).append(file.rel_path)
    outlier: set[str] = set()
    for rel_paths in per_folder.values():
        share = sum(1 for rel_path in rel_paths if rel_path in with_text) / len(rel_paths)
        if share > rules.outlier_share:
            outlier.update(rel_path for rel_path in rel_paths if rel_path not in in_series)
    return outlier


# --- Helpers --------------------------------------------------------------------------------


def _candidate(
    folder: str, shape: str, members: list[FileImage], term: str | None, rules: SeriesRule
) -> Candidate:
    sort = sorted(members, key=lambda d: (_folder_and_name(d.rel_path)[1].casefold(), d.rel_path))
    rel_paths = tuple(file.rel_path for file in sort)
    days = [file.date.date() for file in sort]
    return Candidate(
        rel_path=folder,
        pattern=shape,
        extension=_split(_folder_and_name(rel_paths[0])[1])[1],
        members=rel_paths,
        sample=_selection(rel_paths, rules.sample),
        example=tuple(_folder_and_name(rel_path)[1] for rel_path in _selection(rel_paths, EXAMPLE)),
        period=Period(from_=min(days), until=max(days)),
        term=term,
    )


def _series(
    candidate: Candidate,
    *,
    sample: tuple[str, ...] | None = None,
    without_text: bool = False,
    remark: str | None = None,
    similar: float | None = None,
    term: str | None = None,
) -> Series:
    return Series(
        rel_path=candidate.rel_path,
        count=len(candidate.members),
        period=candidate.period,
        pattern=candidate.pattern,
        extension=candidate.extension,
        example=candidate.example,
        sample=candidate.sample if sample is None else sample,
        similar=similar,
        without_text=without_text,
        remark=remark,
        via_term=term is not None,
        term=term,
        members=candidate.members,
    )


def _selection(rel_paths: tuple[str, ...], count: int) -> tuple[str, ...]:
    """First, last and evenly distributed members in between; all if there are not more."""
    if count >= len(rel_paths):
        return rel_paths
    if count <= 1:
        return rel_paths[:count]
    last, divider = len(rel_paths) - 1, count - 1
    places = ((2 * i * last + divider) // (2 * divider) for i in range(count))
    return tuple(rel_paths[place] for place in dict.fromkeys(places))


def _type(rel_path: str, rules: SeriesRule) -> str:
    extension = _split(_folder_and_name(rel_path)[1])[1]
    if extension in rules.mail_extensions:
        return "mails"
    if extension in rules.archive_extensions:
        return "archives"
    return "single" if rules.with_text(extension) else "without_text"


def _always_single(rel_path: str, rules: SeriesRule) -> bool:
    folder, name = _folder_and_name(rel_path)
    extension = _split(name)[1]
    return (
        extension in rules.mail_extensions
        or extension in rules.archive_extensions
        or _under_always_ingest(folder, rules)
        or any(word in rel_path_text.comparable(name) for word in rules.never_series_file_word)
    )


def _under_always_ingest(folder: str, rules: SeriesRule) -> bool:
    folder = rel_path_text.comparable(folder)
    return any(word in folder for word in rules.always_ingest)


def _hint(folder: str, shape: str, rules: SeriesRule) -> str | None:
    """The first series folder term in the folder path, otherwise the first series file word in the
    name pattern."""
    folder, shape = rel_path_text.comparable(folder), rel_path_text.comparable(shape)
    for word in rules.series_folder:
        if word in folder:
            return word
    return next((word for word in rules.series_file_word if word in shape), None)


def _almost_only_digits(name: str) -> bool:
    """Date or number folder: with a digit, at most one remainder piece (piece without a digit) of
    at most three letters; letters in pieces with a digit do not count."""
    if _OUTLINE.match(name) or not _with_digit(name):
        return False
    remainder = [piece for piece in _SEPARATOR.split(name) if piece and not _with_digit(piece)]
    letters = sum(1 for piece in remainder for char in piece if char.isalpha())
    return len(remainder) <= LARGEST_REMAINDER and letters <= LARGEST_LETTERS


def _year(name: str) -> bool:
    """Year folder: its only number is a year from 1900 to 2099 ("FY 2024"), or a second one is the
    year after it ("2024-25", "2024-2025")."""
    year, *rest = _FIGURES.findall(name) or [""]
    if len(year) != 4 or not 1900 <= int(year) <= 2099:
        return False
    following = str(int(year) + 1)
    return rest in ([], [following], [following[2:]])


def _figure_following(pieces: list[str], place: int) -> bool:
    """Is there a piece with a digit after the piece (separated at most by separators)?"""
    following = pieces[place + 1 : place + 3]
    if following and following[0][0] in _DELIMITER:
        following = following[1:]
    return bool(following) and _with_digit(following[0])


def _word_group(text: str | None) -> set[tuple[str, ...]]:
    words = _WORD.findall(text.lower()) if text else []
    if len(words) < WINDOW:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + WINDOW]) for i in range(len(words) - WINDOW + 1)}


def _with_digit(text: str) -> bool:
    return any(char.isdigit() for char in text)


def _folder_and_name(rel_path: str) -> tuple[str, str]:
    folder, _, name = rel_path.replace("\\", "/").rpartition("/")
    return folder, name


def _split(name: str) -> tuple[str, str]:
    """Name without extension and extension (lowercase, without dot, empty without an extension)."""
    stem, point, extension = name.rpartition(".")
    if not point or not stem:
        return name, ""
    return stem, extension.lower()


def _extension_pure(extension: str) -> str:
    return extension.strip().lstrip(".").lower()


def _extensions(extensions: Iterable[str]) -> frozenset[str]:
    return frozenset(_extension_pure(extension) for extension in extensions if extension.strip())


def _words(words: Iterable[str]) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(rel_path_text.comparable(word.strip()) for word in words if word.strip())
    )
