"""Answer lines: the AI answers in plain text lines, the program builds the data from them.

One field table (`Field`) describes the lines of an answer. From it come both the answer section
of the job (`section`) and the reader (`read`), so the two cannot drift apart. The caller passes
the table; this module knows no field by name.

An answer consists of blocks. A block begins with the head `=== <number>` of its entry and has
one line `<field>: <part> | <part>` per fact; the line `=== end` closes the answer. What cannot be
read drops out line by line and takes nothing else with it. It is only counted, because the
lines contain content of the documents.

Instead of numbers the heads can also be names (`Head`, `block_section`, `read_blocks`), also
repeated ones: `=== <name>`. There the dropped lines also come back as text; they never belong in
the log. `rules.page_lines` makes such heads from fields of the page shape.

One block can hold free text instead of facts, with paragraphs and blank lines (`text_section`,
`read_text`): it is taken out before the rest goes to `read_blocks`. `read_beside` does the same
with a block of facts whose faults must not cost the others anything.

Pure: the text of the answer is passed in.
"""

import dataclasses
import difflib
import enum
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import Any

from vbkb import domain

SEPARATOR = "|"
TERM_SEPARATOR = ";"

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)

MARK = "==="
_FENCE = "```"
# What looks like a head closes the open block, also with Markdown in front or as the heading of the
# entry in the job (`### Entry 2`): otherwise the facts would end up in the entry before.
_HEAD_LIKE = re.compile(r"[#*>`\s-]*(?:==|entry\s*[0-9])", re.I)
# The number is limited: `int` refuses extremely long ones.
_HEAD = re.compile(
    r"[#*>`\s-]*(?:={2,}\s*(?:entry\s*)?|entry\s*)(?:([0-9]{1,9})|(end))[\s=*`:]*", re.I
)
# Both only at the beginning of the line: a value keeps its ` - ` and its asterisks.
_BULLET = re.compile(r"^[-*]\s+")
_BOLD = re.compile(r"^\*\*(.+?)\*\*")
# The same for named heads. Only a line with `==` or `#` in front opens a block. A whole line in
# bold looks like a head too, but only closes.
_MARKED = re.compile(r"[#*>`\s-]*==")
_HEADING = re.compile(r"[*>`\s-]*#")
_BOLD_LINE = re.compile(r"[>\s-]*\*\*[^*:]+:?\*\*\W*$")
_NUMBERED_NAME = re.compile(r"(.*\S)\s+[0-9]+")
_FILE_SUFFIX = ".json"
# Lines without content in named blocks: rules and code fences.
_SEPARATING = re.compile(
    r"[-*_–—](?:\s*[-*_–—]){2,}|`{3,}\s*(?:text|txt|plaintext|markdown|md|json)?"
)
_AROUND_NAME = "#*>`=:- \t"
_SIMILAR_NAME = 0.85  # one or two mistyped letters in a name of eight
# The marks of an unknown head in free text; `==word==` is a highlight and stays.
_MARKS_BEFORE = re.compile(r"^([#*>`\s-]*)(?:={3,}|==(?=\s|$))\s*")
_MARKS_AFTER = re.compile(r"\s*={2,}\s*$")
_BYTE_ORDER_MARK = "\ufeff"


class Shape(enum.Enum):
    """What a line becomes in the data."""

    TEXT = "text"  # the whole text after the colon, not split; once per entry
    WORDS = "words"  # a list of texts; once per entry
    OBJECT = "object"  # an object of the parts; once per entry
    LIST = "list"  # one object of the parts per line, all collected in a list
    LINES = "lines"  # the whole text after the colon per line, all collected in a list


@_fixed
class Part:
    """One part of a line: its key in the data and what the job shows for it (without `hint` the
    key with spaces)."""

    key: str
    hint: str = ""


@_fixed
class Field:
    """One kind of line. `target` is the key in the data (without it `name`); `parts` applies to
    `OBJECT` and `LIST`, `hint` to the others. With `free` the last part takes surplus
    parts including the separator. With `always` the job asks for the line even if it is empty
    (only `section`). With `once` the job does not offer to repeat a `LIST` or `LINES`; what
    comes repeated in a row is collected all the same. If it returns after another field in a block
    that may repeat, a head is missing in between (`Blocks.mixed`)."""

    name: str
    target: str = ""
    shape: Shape = Shape.TEXT
    parts: tuple[Part, ...] = ()
    hint: str = ""
    free: bool = False
    always: bool = False
    once: bool = False


@_fixed
class Head:
    """One kind of named block. A name with `repeat` may come any number of times, also never; of
    any other the first block counts. Without `repeat` and `optional` the job demands the head
    even if nothing follows below it. `convert` turns the data that was read into the final data
    and says how many lines and terms dropped out."""

    name: str
    fields: tuple[Field, ...]
    repeat: bool = False
    optional: bool = False
    convert: Callable[[Mapping[str, Any]], tuple[dict[str, Any], int]] | None = None


@_fixed
class Answer:
    """What was read. `entries` holds the data per number; a number that is missing there was
    omitted. An entry without lines is an empty mapping. `cut_off` is the number of the last block
    if the closing line is missing (`end` is false): what was readable is in `entries`, but there
    may have been more. `unreadable` counts lines."""

    entries: Mapping[int, Mapping[str, Any]]
    cut_off: frozenset[int]
    unreadable: int
    end: bool


@_fixed
class Block:
    """A named block that was read; empty `data`: the head was there, but no content.

    `named` holds the names of the fields that had a line in it, also without a value or with an
    unreadable one. `damaged`: a line or term in it dropped out, or an unusable head closed it,
    which may have been a line of it."""

    name: str
    data: Mapping[str, Any]
    named: frozenset[str]
    damaged: bool


@_fixed
class Blocks:
    """What was read from named blocks: `blocks` in the order of the answer, empty ones included.

    `missing` names the demanded heads without a block in `blocks`, `lost` those blocks (also
    repeatable ones) without content whose lines dropped out, also those behind an unusable head
    that may belong to it; a lost demanded block is in both. `mixed` names those of the lost ones
    that may repeat and in which a field with `once` returned after another one: they hold the
    facts of several blocks whose heads are missing, and it cannot be told what belongs together.
    `cut_off` is the name of the last block if the closing line is missing (`end` is false):
    what was readable of it is in `blocks`, but it is incomplete. `dropped` holds the unreadable
    lines as text (content of documents: never log it), `unreadable` counts them together with
    the lines and terms whose value was invalid. `misplaced`: lines stood under an unusable head
    (unknown name, or repeated without `repeat`) or such a head carried a fact itself, or a line
    with a known field stood outside of every block, also after the closing line, or in a block
    without this field (its head was forgotten). A mere sentence there is none."""

    blocks: tuple[Block, ...]
    missing: tuple[str, ...]
    lost: tuple[str, ...]
    mixed: tuple[str, ...]
    cut_off: str
    dropped: tuple[str, ...]
    unreadable: int
    misplaced: bool
    end: bool

    def of(self, name: str) -> tuple[Mapping[str, Any], ...]:
        """The data of all blocks of this name."""
        return tuple(block.data for block in self.blocks if block.name == name)


@_fixed
class FreeText:
    """What was read of an answer with a block of free text. `rest` holds all other lines for
    `read_blocks`, also the head of the text: it shows that the block before it was not cut off.
    `formatted`: there was at least one known head or the closing line."""

    text: str
    rest: str
    formatted: bool


# --- The answer section of the job -------------------------------------------------------------


def section(fields: Sequence[Field], *, count: int) -> list[str]:
    """The lines of the section `## Answer` for `count` entries, with a blank line at the end."""
    rules = [
        "Answer in plain text lines, no JSON, no Markdown, no text before or after. Start every "
        f"entry with a line `{MARK} <entry number>`, then one line per fact. Leave out lines "
        "for facts that are not there."
    ]
    always = [f"`{field.name}:`" for field in fields if field.always]
    if always:
        noun = "line" if len(always) == 1 else "lines"
        pronoun = "it stays" if len(always) == 1 else "they stay"
        rules.append(f"Always write the {noun} {_enumerate(always)}, even if {pronoun} empty.")
    if any(field.parts for field in fields):
        rules.append(f"An empty part stays empty, but keep the `{SEPARATOR}`.")
    rules.append(f"Never write `{SEPARATOR}` inside a value.")

    repeat = [f"`{field.name}`" for field in fields if field.shape is Shape.LIST]
    closing = [f"Repeat {_enumerate(repeat)} for every further one."] if repeat else []
    bare = f"its `{MARK}` line" + (f" and {_enumerate(always)}" if always else "")
    which = f"all {count} entries, 1 to {count}, in order" if count > 1 else "the one entry"
    closing.append(
        f"Answer {which}; an entry without facts gets only {bare}. After entry {count} write the "
        f"line `{MARK} end`."
    )
    return [
        "## Answer",
        "",
        " ".join(rules),
        "",
        f"{MARK} 1",
        *(f"{field.name}: {_pattern(field)}" for field in fields),
        *([f"{MARK} 2", "..."] if count > 1 else [f"{MARK} end"]),
        "",
        " ".join(closing),
        "",
    ]


def block_section(heads: Sequence[Head], *, which: str = "") -> list[str]:
    """The lines of the section `## Answer` for named blocks, with a blank line at the end.
    `which` replaces the sentences on which blocks to write."""
    fields = [field for head in heads for field in head.fields]
    patterns = [_pattern(field) for field in fields]
    rules = [
        "Answer in plain text lines, no JSON, no Markdown, no text before or after. Start every "
        f"block with its line `{MARK} <name>` exactly as below, then one line per fact, each "
        "beginning with the name of its field and a colon; a value never continues on a line "
        "without it. Leave out lines for facts that are not there."
    ]
    if any(field.parts for field in fields):
        rules.append(
            f"A place between two `{SEPARATOR}` without a value stays empty, but keep the "
            f"`{SEPARATOR}`. Never write `{SEPARATOR}` inside a value."
        )
    if any(TERM_SEPARATOR in pattern for pattern in patterns):
        rules.append(f"Separate several terms with `{TERM_SEPARATOR}`.")

    closing = [which] if which else _which_blocks(heads)
    repeat = dict.fromkeys(
        f"`{one_line(field.name)}`"
        for field in fields
        if field.shape in (Shape.LIST, Shape.LINES) and not field.once
    )
    if repeat:
        noun = "line" if len(repeat) == 1 else "lines"
        closing.append(f"Repeat the {noun} {_enumerate(list(repeat))} for every further one.")
    closing.append(f"After the last block write the line `{MARK} end`.")

    example = []
    for head in heads:
        example.append(f"{MARK} {head.name}")
        example += [f"{one_line(field.name)}: {_pattern(field)}" for field in head.fields]
    return [
        "## Answer",
        "",
        " ".join(rules),
        "",
        *example,
        f"{MARK} end",
        "",
        " ".join(closing),
        "",
    ]


def text_section(name: str, heads: Sequence[Head] = (), *, hint: str, rules: str = "") -> list[str]:
    """The lines of the section `## Answer` for a block `name` with free text behind the blocks
    `heads`, with a blank line at the end. `rules` are further sentences of the caller."""
    example = []
    for head in heads:
        example.append(f"{MARK} {head.name}")
        example += [f"{one_line(field.name)}: {_pattern(field)}" for field in head.fields]
    sentences = [
        "Answer in plain text, no JSON, no text before or after the form below. Write the lines "
        f"with `{MARK}` exactly as below. The text below `{MARK} {name}` is free and may have "
        "several paragraphs.",
        rules,
        f"After the text write the line `{MARK} end`.",
    ]
    return [
        "## Answer",
        "",
        " ".join(sentence for sentence in sentences if sentence),
        "",
        *example,
        f"{MARK} {name}",
        f"<{hint}>",
        f"{MARK} end",
        "",
    ]


def _which_blocks(heads: Sequence[Head]) -> list[str]:
    """The sentences on which blocks to write."""
    sentences = []
    demanded = [f"`{MARK} {h.name}`" for h in heads if not h.repeat and not h.optional]
    if demanded:
        noun, them = ("line", "it") if len(demanded) == 1 else ("lines", "them")
        sentences.append(
            f"Always write the {noun} {_enumerate(demanded)}, even if nothing follows below {them}."
        )
    sentences += [
        f"Write one block `{MARK} {head.name}` for each one; if there is none, leave it out."
        for head in heads
        if head.repeat
    ]
    optional = [f"`{MARK} {h.name}`" for h in heads if h.optional and not h.repeat]
    if optional:
        sentences.append(f"Leave out {_enumerate(optional)} if there is nothing for it.")
    return sentences


def _pattern(field: Field) -> str:
    if field.parts:
        hints = [part.hint or part.key.replace("_", " ") for part in field.parts]
    else:
        hints = [field.hint or field.name.replace("_", " ")]
        if field.shape is Shape.WORDS:
            hints *= 2
    return f" {SEPARATOR} ".join(f"<{hint}>" for hint in hints)


def _enumerate(items: Sequence[str]) -> str:
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)


# --- Reading the answer ------------------------------------------------------------------------


def read(text: str | None, fields: Sequence[Field], *, count: int) -> Answer:
    """The data of an answer to `count` entries; `domain.UnitError` if it has neither a valid head
    nor the closing line. The closing line alone is an answer: every entry was omitted.

    Every line that looks like a head closes the open block. If it is not a head with a number
    from 1 to `count` that is still new, the lines up to the next valid head are unreadable. A
    block with lines of which none was readable counts as omitted. If the answer breaks off, its
    very last line is unreadable: half an amount still looks like an amount."""
    names = _Names((field.name, field) for field in fields)
    walk = _walk(text or "", lambda line, _: _numbered(line, count), lambda _: names)
    if not walk.blocks and not walk.end:
        raise domain.UnitError(f"no usable answer: no line `{MARK} <entry number>`")
    entries = {block.key: block.data for block in walk.blocks if block.data or not block.lines}
    cut_off = frozenset() if walk.end else frozenset({walk.blocks[-1].key})
    return Answer(entries=entries, cut_off=cut_off, unreadable=len(walk.dropped), end=walk.end)


def read_blocks(text: str | None, heads: Sequence[Head]) -> Blocks:
    """The named blocks of an answer; `domain.UnitError` if it has neither a known head nor the
    closing line. The closing line alone is an answer without blocks.

    The rules are those of `read`. Besides, a Markdown heading counts like `===`, and a line that
    begins like a head without such a mark (`_Heads`) closes the open block, but opens none. A
    line with a field of the open block is never a head unless it has `==` in front.

    A block without content is empty only if nothing dropped out that could belong to it: neither
    its own lines or terms, nor lines behind an unusable head that follows it or mentions its
    name, nor a line with one of its fields that stands under no known name at all. Otherwise it
    is lost, like a mixed one. What is incomplete (`missing`, `mixed`, `end`) the caller
    decides."""
    by_key = {head.name: head for head in heads}
    known = _Heads(heads)
    fields = {head.name: _Names((field.name, field) for field in head.fields) for head in heads}
    walk = _walk(
        "\n".join(_block_lines(text)),
        lambda line, current: known.key(line, fields.get(current)),
        fields.__getitem__,
        repeat={head.name for head in heads if head.repeat},
        owners=lambda line: {key for key, names in fields.items() if names.split(line) is not None},
    )
    if not walk.blocks and not walk.end:
        raise domain.UnitError(f"no usable answer: no known line `{MARK} <name>`")
    blocks: list[Block] = []
    lost: list[str] = []
    mixed: list[str] = []
    unreadable = len(walk.dropped)
    for was_read in walk.blocks:
        convert = by_key[was_read.key].convert
        data, invalid = convert(was_read.data) if convert else (was_read.data, 0)
        unreadable += invalid
        # Only where a block may repeat: a named one without its head shows in `missing` anyway
        if by_key[was_read.key].repeat and _is_mixed(was_read.order):
            mixed.append(was_read.key)
            lost.append(was_read.key)
            continue
        doubtful = was_read.dropped + invalid or was_read.key in walk.doubtful
        if doubtful and not any(data.values()):
            lost.append(was_read.key)
        else:
            blocks.append(
                Block(
                    name=was_read.key,
                    data=data,
                    named=frozenset(field.name for field in was_read.order),
                    damaged=was_read.torn or was_read.dropped + invalid > 0,
                )
            )
    there = {block.name for block in blocks}
    return Blocks(
        blocks=tuple(blocks),
        missing=tuple(
            h.name for h in heads if not h.repeat and not h.optional and h.name not in there
        ),
        lost=tuple(lost),
        mixed=tuple(mixed),
        cut_off="" if walk.end else walk.blocks[-1].key,
        dropped=tuple(walk.dropped),
        unreadable=unreadable,
        misplaced=walk.misplaced,
        end=walk.end,
    )


def _block_lines(text: str | None) -> list[str]:
    """The lines of an answer in named blocks, without blank and separating ones."""
    lines = (line.strip() for line in (text or "").strip().lstrip(_BYTE_ORDER_MARK).split("\n"))
    return [
        line.strip("`") if line.startswith(_FENCE) else line
        for line in lines
        if line and not _SEPARATING.fullmatch(line)
    ]


def read_beside(text: str | None, heads: Sequence[Head], beside: Head) -> tuple[Blocks, Blocks]:
    """The blocks `heads` of an answer, and apart from them the block `beside`, which the job asks
    for as the last one. Whatever is wrong in `beside` shows only in the second result.

    Its head also counts mistyped, and any line that looks like a head without a known name counts
    as it if a line of `beside` follows. Without any head, a line that can only belong to `beside`
    opens it; the open block goes on if one of its fields follows directly.

    In the first result the head of `beside` closes the block before it: if the answer broke off
    in `beside`, that block is whole, and `cut_off` is the name of `beside`. Any other line there
    with a field of the others is `misplaced` as usual: the head of its block was forgotten."""
    place = Head(name=beside.name, fields=(), repeat=True)
    known = _Heads([*heads, place])
    fields = {head.name: _Names((f.name, f) for f in head.fields) for head in [*heads, beside]}
    own = fields[beside.name]

    def of_others(line: str) -> bool:
        return any(n.split(line) is not None for n in fields.values() if n is not own)

    def only_own(line: str) -> bool:
        return SEPARATOR in line and own.split(line) is not None and not of_others(line)

    def begins(line: str, following: str, key: _Unusable) -> bool:
        if key.mentions - {beside.name} or of_others(line.strip(_AROUND_NAME)):
            return False
        if only_own(following):
            return True
        marked = _MARKED.match(line) or _HEADING.match(line)
        return bool(marked and (key.mentions or _is_nearest(line, beside.name, fields)))

    lines = _block_lines(text)
    head = f"{MARK} {beside.name}"
    rest: list[str] = []
    apart: list[str] = []
    current: str | _Mark | None = None
    interrupted: str | _Mark | None = None  # by lines of `beside` without a head
    for line, following in zip(lines, [*lines[1:], ""], strict=True):
        key = known.key(line, fields.get(current))
        inside = current == beside.name
        bare = line.strip(_AROUND_NAME)
        if key == beside.name or (isinstance(key, _Unusable) and begins(line, following, key)):
            current, interrupted = beside.name, None
            rest.append(head)
            apart = apart or [head]
            if content := bare.partition(":")[2].strip(_AROUND_NAME):
                apart.append(content)
        elif not inside and key is None and current is not _Mark.END and only_own(line):
            current, interrupted = beside.name, current
            rest.append(head)
            apart = apart or [head]
            apart.append(line)
        elif inside and key is None and (own.split(line) or not of_others(line)):
            apart.append(line)
            if not only_own(line):
                interrupted = None  # the line may have been one of that block
        elif key is None and interrupted and fields[interrupted].split(line):
            rest[-1] = line  # in place of the head of `beside`
            current, interrupted = interrupted, None
        elif (
            inside
            and isinstance(key, _Unusable)
            and not (key.mentions or _MARKED.match(line) or of_others(bare))
        ):
            apart.append(bare)  # a heading within the block
            interrupted = None
        else:
            rest.append(line)
            interrupted = None
            if key is not None:
                current = None if isinstance(key, _Unusable) else key
    if current != beside.name:
        apart.append(f"{MARK} end")
    blocks = read_blocks("\n".join(rest), [*heads, place])
    others = dataclasses.replace(
        blocks,
        blocks=tuple(block for block in blocks.blocks if block.name != beside.name),
        lost=tuple(name for name in blocks.lost if name != beside.name),
    )
    return others, read_blocks("\n".join(apart), [beside])


def _is_nearest(line: str, name: str, names: Iterable[str]) -> bool:
    """Whether the head means `name`, mistyped, rather than another one of `names`."""
    bare = _plain(line.strip(_AROUND_NAME).partition(":")[0])
    plain = [_plain(other) for other in names]
    return difflib.get_close_matches(bare, plain, n=1, cutoff=_SIMILAR_NAME) == [_plain(name)]


def read_text(text: str | None, name: str, heads: Sequence[Head] = ()) -> FreeText:
    """The free text of the block `name`, without whitespace around it, and the rest of the answer.

    The text goes from its head to the next line with `==` in front that is a head from `heads` or
    the closing line; if both are missing, to the end. Every other line in it stays as it is, a
    line with a field too; an unknown head only loses its marks. Without any known head everything
    is text. A Markdown heading (`## <name>`) is no head here, neither in the text nor in `rest`."""
    known = _Heads([*heads, Head(name=name, fields=())])
    inside: list[str] = []
    rest: list[str] = []
    everything: list[str] = []
    in_text = formatted = False
    for line in (text or "").strip().lstrip(_BYTE_ORDER_MARK).split("\n"):
        key = known.key(line.strip(), None)
        is_head = key is not None and not isinstance(key, _Unusable)
        if is_head and _MARKED.match(line):
            formatted = True
            in_text = key == name
            rest.append(line)
            continue
        plain = _without_marks(line)
        everything.append(plain)
        if in_text:
            inside.append(plain)
        else:
            # Without its marks a heading opens no block in `read_blocks`
            rest.append(line.strip(_AROUND_NAME) if is_head else line)
    if not formatted:
        return FreeText(text="\n".join(everything).strip(), rest="", formatted=False)
    return FreeText(text="\n".join(inside).strip(), rest="\n".join(rest), formatted=True)


def _without_marks(line: str) -> str:
    bare, hits = _MARKS_BEFORE.subn(r"\1", line)
    return _MARKS_AFTER.sub("", bare) if hits else line


def _is_mixed(order: Iterable[Field]) -> bool:
    """Whether a field with `once` returns after another field."""
    seen: set[str] = set()
    last = ""
    for field in order:
        if field.once and field.name in seen and field.name != last:
            return True
        seen.add(field.name)
        last = field.name
    return False


class _Mark(enum.Enum):
    END = enum.auto()


@_fixed
class _Unusable:
    """A line that looks like a head, but opens no block; `mentions` are the keys it may mean,
    none if it has no known name."""

    mentions: frozenset[Any] = frozenset()


@dataclasses.dataclass
class _WasRead:
    """A block with its head (`key`), the number of its lines and of the unreadable ones, and the
    known fields in the `order` of the lines. `torn`: an unusable head closed it, which may have
    been one of its lines."""

    key: Any
    data: dict[str, Any] = dataclasses.field(default_factory=dict)
    lines: int = 0
    dropped: int = 0
    order: list[Field] = dataclasses.field(default_factory=list)
    torn: bool = False


@dataclasses.dataclass
class _Walk:
    """`doubtful` are the keys to which lines outside of a block may belong, `misplaced` as in
    `Blocks` (both only `read_blocks`)."""

    blocks: list[_WasRead] = dataclasses.field(default_factory=list)
    dropped: list[str] = dataclasses.field(default_factory=list)
    doubtful: set[Any] = dataclasses.field(default_factory=set)
    misplaced: bool = False
    end: bool = False


def _walk(
    text: str,
    head: Callable[[str, Any], Any],
    names: Callable[[Any], "_Names"],
    *,
    repeat: Collection[Any] = (),
    owners: Callable[[str], Collection[Any]] = lambda _: (),
) -> _Walk:
    """Goes through the lines of an answer. `head` gets a line and the key of the open block and
    returns the key of the block it opens, `_Mark.END`, `_Unusable`, or `None` if it does not look
    like a head; `names` returns the fields of a block. Only a key from `repeat` opens more than
    one block. `owners` returns the keys that have the field of a line."""
    walk = _Walk()
    opened: set[Any] = set()
    current: _WasRead | None = None
    # To what the lines outside of a block may belong: the block before the unusable head and what
    # that head names. If nothing is named (`None`), only the field of the line tells: a remark
    # of the AI must not make every empty block doubtful.
    before: frozenset[Any] = frozenset()
    mentions: frozenset[Any] | None = None
    unusable = False
    stripped = (raw.strip() for raw in text.split("\n"))
    lines = [
        line
        for line in stripped
        if line and (_HEAD_LIKE.match(line) or not line.startswith(_FENCE))
    ]
    for position, line in enumerate(lines, start=1):
        key = head(line, current.key if current is not None else None)
        if key is not None:
            closed, current = current, None
            unusable = False
            if key is _Mark.END:
                walk.end = True
                before, mentions = frozenset(), None
            elif isinstance(key, _Unusable):
                walk.dropped.append(line)
                walk.doubtful |= before
                mentions = key.mentions or None
                unusable = True
                walk.misplaced |= _carries_fact(line)
            elif key in opened and key not in repeat:
                walk.dropped.append(line)
                walk.doubtful.add(key)
                before, mentions = frozenset({key}), frozenset()
                unusable = True
            else:
                current = _WasRead(key)
                walk.blocks.append(current)
                opened.add(key)
                walk.end = False
                before, mentions = frozenset({key}), frozenset()
            if unusable and closed is not None:
                closed.torn = True
            continue
        # A fact in the last line of all: the closing line is missing, the fact may be cut off
        broken_off = position == len(lines)
        if current is None:
            walk.dropped.append(line)
            of_field = set(owners(line))
            walk.misplaced |= unusable or bool(of_field)
            walk.doubtful |= before | (mentions if mentions is not None else of_field)
            continue
        current.lines += 1
        found = names(current.key).split(line)
        if found is not None:
            current.order.append(found[0])
        elif owners(line):
            walk.misplaced = True
        if broken_off or found is None or not _take(*found, current.data):
            walk.dropped.append(line)
            current.dropped += 1
    return walk


def _carries_fact(head: str) -> bool:
    """Whether an unusable head has a text after a colon, or places, on its own line."""
    bare = head.strip(_AROUND_NAME)
    return ":" in bare or SEPARATOR in bare


def _numbered(line: str, count: int) -> int | _Mark | _Unusable | None:
    if not _HEAD_LIKE.match(line):
        return None
    head = _HEAD.fullmatch(line)
    if head is not None and head[2]:
        return _Mark.END
    number = int(head[1]) if head is not None else 0
    return number if 1 <= number <= count else _Unusable()


class _Heads:
    """Recognizes named heads. With `==` or `#` in front, a line with the name of a head is this
    head, also as `<name>.json` and, if it repeats, as `<name> <number>`. A line only mentions a
    head and closes if after the name at most a number or a bracket begins; for a head that
    repeats also with text after a colon: otherwise two blocks would merge."""

    def __init__(self, heads: Sequence[Head]) -> None:
        self._names = _Names((head.name.strip(_AROUND_NAME), head.name) for head in heads)
        self._repeat = {head.name for head in heads if head.repeat}
        self._mention = {head.name: _mention(head) for head in heads}

    def key(self, line: str, fields: "_Names | None") -> str | _Mark | _Unusable | None:
        """The key for `_walk`; `fields` are those of the open block."""
        marked = _MARKED.match(line)
        if not marked and fields is not None and fields.split(line) is not None:
            return None
        bare = line.strip(_AROUND_NAME)
        if marked and bare.casefold() == "end":
            return _Mark.END
        if marked or _HEADING.match(line):
            name = self._find(bare)
            if name is not None:
                return name
        text = _unmarked(bare).removesuffix(_FILE_SUFFIX)
        mentions = frozenset(name for name, form in self._mention.items() if form.match(text))
        if mentions or marked or _HEADING.match(line) or _BOLD_LINE.match(line):
            return _Unusable(mentions=mentions)
        return None

    def _find(self, bare: str) -> str | None:
        name = self._names.find(bare)
        if name is None:
            name = self._names.find(bare.removesuffix(_FILE_SUFFIX))
        if name is None and (numbered := _NUMBERED_NAME.fullmatch(bare)):
            name = self._names.find(numbered[1])
            return name if name in self._repeat else None
        return name


def _mention(head: Head) -> re.Pattern[str]:
    words = re.split(r"[\s_-]+", _unmarked(head.name).strip(_AROUND_NAME + "_"))
    name = r"[\s_-]+".join(re.escape(word) for word in words)
    colon = r"|\s*:" if head.repeat else ""
    return re.compile(rf"[\W\d_]*{name}(?:[\W_]*$|[\s_#*`.-]*[\d(]{colon})", re.I)


class _Names:
    """Finds what belongs to a name. The exact form counts first, then the one without case, `_`
    and `-`, unless several names share it. Names may contain colons; one at the end may be left
    out, unless another name is like that."""

    def __init__(self, items: Iterable[tuple[str, Any]]) -> None:
        self._exact: dict[str, Any] = {}
        self._plain: dict[str, Any] = {}
        self._colons = 0
        for name, item in items:
            name = one_line(_unmarked(name))
            self._exact[name] = item
            plain = _plain(name)
            self._plain[plain] = None if plain in self._plain else item
            self._colons = max(self._colons, name.count(":"))
        short: dict[str, Any] = {}
        for name, item in self._exact.items():
            plain = _plain(name.rstrip(": "))
            if name.endswith(":") and plain and plain not in self._plain:
                short[plain] = None if plain in short else item
        self._plain |= short

    def find(self, name: str) -> Any | None:
        exact = self._exact.get(one_line(name))
        return exact if exact is not None else self._plain.get(_plain(name))

    def split(self, line: str) -> tuple[Any, str] | None:
        """What the line belongs to, and its text after the colon; the longest name wins."""
        pieces = _unmarked(line).split(":")
        for n in range(min(self._colons + 1, len(pieces) - 1), 0, -1):
            item = self.find(":".join(pieces[:n]))
            if item is not None:
                return item, ":".join(pieces[n:]).strip()
        return None


def _unmarked(line: str) -> str:
    return _BOLD.sub(r"\1", _BULLET.sub("", line))


def one_line(name: str) -> str:
    return " ".join(name.split())


def _plain(name: str) -> str:
    """The name of a field for comparing: `Document type` is `document_type`."""
    return re.sub(r"[\s_-]+", "_", name.strip().casefold())


def _take(field: Field, value: str, data: dict[str, Any]) -> bool:
    """Adds the value of a line to the data of its entry; false if it is unreadable."""
    target = field.target or field.name
    if field.shape is Shape.LINES:
        data.setdefault(target, []).extend([value] if value else [])
        return True
    if field.shape is not Shape.LIST and target in data:
        return False
    if field.shape is Shape.TEXT:
        data[target] = value
        return True
    if field.shape is Shape.WORDS:
        data[target] = [word.strip() for word in value.split(SEPARATOR) if word.strip()]
        return True
    at_most = len(field.parts) - 1 if field.free else -1
    pieces = [piece.strip() for piece in value.split(SEPARATOR, at_most)]
    if len(pieces) > len(field.parts):
        return False
    pieces += [""] * (len(field.parts) - len(pieces))
    item = {part.key: piece for part, piece in zip(field.parts, pieces, strict=True)}
    if field.shape is Shape.LIST:
        data.setdefault(target, []).append(item)
    else:
        data[target] = item
    return True
