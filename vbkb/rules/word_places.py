"""Places of the company's keywords in a text: the one search rule for all excerpts.

Hits are found as documents write a word: any case, as part of a word, with a soft hyphen or
divided at the end of a line, across a line break between two words, and with decomposed accents.
The text itself stays untouched, so the positions are those of the text.

Rare words come first and every word gets one place before any gets a second one: a word that
stands on every page does not push out one that stands in the text once.

A cut does not go through a number, an amount or a date in digits: half of one looks like a whole
value. A minus before or after it belongs to it. Its ends are looked for only 40 characters to each
side of the cut, and a date with the name of its month is not protected.

Pure: text and values in, positions out.
"""

import dataclasses
import re
import unicodedata
from collections.abc import Iterable

from vbkb.base import checksum

# A word may go on after a soft hyphen or, divided by a hyphen, on the next line.
_LINE_END = r"[^\S\n\f]*[\n\f]\s*"
_DIVISION = rf"(?:\u00ad(?:{_LINE_END})?|-{_LINE_END})?"

# Digits joined by a punctuation mark, a blank or both, never across a line.
_BLANK = r"[ \u00a0\u2007\u2009\u202f]"
_JOIN = rf"(?:{_BLANK}?[.,:/\-'\u2019]{_BLANK}?|{_BLANK})"
_JOIN_CHAR = 3  # the longest join
# A minus, also as Word writes it: hyphen, minus sign or en dash, with a blank or without. Between
# two numbers, with a blank on each side, it belongs to the second.
_MINUS = r"[-\u2212\u2013]"
_SIGN_CHAR = 2  # the longest sign with its blank
_NUMBER = re.compile(
    rf"(?:(?<![\w.,/]){_MINUS}{_BLANK}?)?\d+(?:{_JOIN}\d+)*"
    rf"(?:{_MINUS}(?!\w)|{_BLANK}{_MINUS}(?!\w|{_BLANK}\d))?"
)
_NUMBER_CHAR = 40  # how far from a cut the ends of a number are looked for


@dataclasses.dataclass(frozen=True)
class Place:
    """A stretch of the text to cut out, with its surroundings. `word` is the word of the list; if
    places were joined, the one chosen first."""

    word: str
    from_: int
    until: int


@dataclasses.dataclass(frozen=True, kw_only=True)
class Room:
    """The values of `find` for a kind of document: characters before and after a hit, and what the
    places of a document have together."""

    before: int
    after: int
    at_most: int


def find(
    text: str,
    words: Iterable[str],
    room: Room,
    *,
    from_: int,
    until: int,
    separator: int,
) -> tuple[Place, ...]:
    """The places of the words between `from_` and `until`, in the order of the text and without
    overlap; their lengths plus `separator` each are together at most `room.at_most`.

    A hit across a limit of the range counts and stays whole; only its surroundings end there.
    Surroundings that would end within a number take it in whole (`number_at`)."""
    hits = {
        word: found for word in words if word.strip() and (found := _hits(text, word, from_, until))
    }
    # The last two keys only make the result independent of the order of the list.
    order = sorted(hits, key=lambda word: (len(hits[word]), hits[word][0][0], -len(word), word))
    chosen: list[Place] = []
    left = room.at_most
    for turn in range(max((len(found) for found in hits.values()), default=0)):
        for word in order:
            if turn >= len(hits[word]):
                continue
            start, end = hits[word][turn]
            if any(place.from_ <= start and end <= place.until for place in chosen):
                continue
            before, _ = number_at(text, max(from_, start - room.before))
            _, after = number_at(text, min(until, end + room.after))
            wanted = Place(word, min(start, max(from_, before)), max(end, min(until, after)))
            chosen, left = _add(text, chosen, wanted, end, left, separator)
        if left <= 0:
            break
    return tuple(sorted(chosen, key=lambda place: place.from_))


def number_at(text: str, cut: int) -> tuple[int, int]:
    """Beginning and end of the number that a cut at `cut` would go through, otherwise twice `cut`.
    An end more than `_NUMBER_CHAR` characters away does not count: on that side it is `cut`."""
    # A number that goes on outside this range begins or ends in it too far away to count.
    reach = _NUMBER_CHAR + _JOIN_CHAR + _SIGN_CHAR + 1
    for hit in _NUMBER.finditer(text, max(0, cut - reach), max(0, cut + reach)):
        beginning, end = hit.span()
        if beginning < cut < end:
            return (
                beginning if cut - beginning <= _NUMBER_CHAR else cut,
                end if end - cut <= _NUMBER_CHAR else cut,
            )
    return cut, cut


def edition(words: Iterable[str], room: Room) -> str:
    """The edition of a list with its values: 12 characters of checksum. Order, case, repeated and
    empty words do not count: `find` gives the same places for them."""
    alike = {" ".join(unicodedata.normalize("NFC", word).split()).lower() for word in words}
    values = f"{room.before} {room.after} {room.at_most}"
    lines = "\n".join([values, *sorted(alike - {""})])
    return checksum.from_bytes(lines.encode("utf-8"))[:12]


def _hits(text: str, word: str, from_: int, until: int) -> list[tuple[int, int]]:
    return [
        hit.span()
        for hit in _pattern(word).finditer(text)
        if hit.end() > from_ and hit.start() < until
    ]


def _pattern(word: str) -> re.Pattern[str]:
    parts = unicodedata.normalize("NFC", word).split()
    return re.compile(r"\s+".join(_DIVISION.join(map(_character, part)) for part in parts), re.I)


def _character(character: str) -> str:
    if character == "-":  # a word with a hyphen of its own is divided there without a second one
        return rf"-(?:{_LINE_END})?"
    decomposed = unicodedata.normalize("NFD", character)
    if decomposed == character:
        return re.escape(character)
    return f"(?:{re.escape(character)}|{re.escape(decomposed)})"


def _add(
    text: str, chosen: list[Place], wanted: Place, needed: int, room: int, separator: int
) -> tuple[list[Place], int]:
    """The chosen places with `wanted`, and the room left. Places it touches are joined with it.
    Where the room ends it is cut, before a number and not within it; if there is no room up to
    `needed`, it is left out."""
    near = sorted(
        (place for place in chosen if place.from_ <= wanted.until and place.until >= wanted.from_),
        key=lambda place: place.from_,
    )
    start = end = min(place.from_ for place in (wanted, *near))
    left = room - separator
    joined = []
    for place in near:
        cost = place.from_ - end - separator  # joining saves a separator
        if cost > left:
            break
        joined.append(place)
        end, left = place.until, left - cost
    more = min(max(wanted.until - end, 0), left)
    if end + more < needed:
        return chosen, room
    left -= more  # what a number leaves free below counts as used: the room has ended there
    if end + more < wanted.until:
        beginning, _ = number_at(text, end + more)
        more = max(beginning, needed, end) - end
    # `chosen` is in the order of choice: the joined place takes over the word of the first.
    rank = min(map(chosen.index, joined), default=len(chosen))
    word = chosen[rank].word if joined else wanted.word
    others = [place for place in chosen[rank:] if place not in joined]
    return [*chosen[:rank], Place(word, start, end + more), *others], left
