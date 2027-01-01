"""Shape of the project page: `dossier.page`, header fields and value lists, and values against
their fields.

`shape(round)` reads the shape from the settings of a round and checks it against the check
rules of the project page. If it violates one, the messages are in `error`; then no page is
reassembled. Every snippet gets the field "Misc" (`dossier.misc`, type `texts`) at the end,
unless it already has a field of that name.

The other functions check values of a snippet or of the header against their fields. They read
no file; what is missing or broken arrives as `None`. Empty is always allowed: missing,
`""`, `[]`, `{}`, `null`.

Locations in messages: `dossier.page entry <i>` per section (counted from 0) with title; a
snippet in a section with several snippets is called `<i>.<j>`.
"""

import collections
import copy
import datetime
import re
import types
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vbkb.config import settings

FIELD_TYPE = ("text", "texts", "date", "period", "value", "values", "case", "entries")
HEADER_TYPE = ("text", "value", "date")
SOURCES = ("ai", "facts", "script", "fixed")
BLOCKS = ("inventory", "further", "edit")
# Fields of the header that the program sets; the company cannot overwrite them.
PROGRAM_FIELDS = (
    "num",
    "name",
    "folder_path",
    "incorporated_until",
    "change_incorporated_until",
    "still_not_incorporated",
    "count_documents",
    "excluded",
    "tags",
    "base",
)
# The last two are heads of the AI answer in lines (`rules.answer_lines`).
RESERVED = (
    "state",
    "header",
    "inventory",
    "further",
    "edit",
    "key",
    "parties_list",
    "end",
    "findings",
)
WITH_SNIPPETS = ("ai", "facts")
LIST_TYPE = ("texts", "values", "entries")

PAGE = "dossier.page"
HEADER = "dossier.header_fields"
VALUE_LISTS = "dossier.value_lists"
PARTIES = "features.parties.fields"

_PART_NAME = re.compile(r"[A-Za-z0-9_-]+")
_DATE = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")
_DATE_SHAPE = "YYYY, YYYY-MM or YYYY-MM-DD"
_PERIOD = ("from", "until")


@dataclass(frozen=True)
class Field:
    """A field of a snippet, of the header or of the parties."""

    name: str
    type: str
    value_list: str
    instruction: str
    caption: str
    header: bool
    subfields: tuple["Field", ...]


@dataclass(frozen=True)
class Snippet:
    """A part of the dossier (`_Parts\\<part>.json`) with the title of its section."""

    part: str
    instruction: str
    update: bool
    fields: tuple[Field, ...]
    section: str


@dataclass(frozen=True)
class Section:
    """A section of the project page in the order of the list."""

    title: str
    source: str
    script: str
    text: str
    links: bool
    snippet: tuple[Snippet, ...]


@dataclass(frozen=True)
class PageShape:
    """The shape of the project page of a round; with messages it is faulty."""

    sections: tuple[Section, ...]
    header_fields: tuple[Field, ...]
    value_lists: Mapping[str, tuple[str, ...]]
    error: tuple[str, ...]

    @property
    def valid(self) -> bool:
        return not self.error

    def snippet(self, source: str) -> tuple[Snippet, ...]:
        """The snippets of the sections of a source (`ai` or `facts`) in page order."""
        return tuple(s for a in self.sections if a.source == source for s in a.snippet)

    def updatable(self) -> tuple[str, ...]:
        """AI parts that updates rewrite; the others only the initial fill."""
        return tuple(s.part for s in self.snippet("ai") if s.update)

    def missing(self, source: str, parts: Mapping[str, Any]) -> tuple[str, ...]:
        """Parts of a source that are missing: not in `parts`, `None` or invalid (`missing`)."""
        return tuple(
            s.part
            for s in self.snippet(source)
            if missing(parts.get(s.part), s.fields, self.value_lists)
        )

    def header_missing(self, header: Any) -> bool:
        """Whether the header is missing: no file (`None`), not an object or an invalid value."""
        return missing(header, self.header_fields, self.value_lists)


# --- Reading and checking the shape -----------------------------------------------------------


def shape(round_: settings.Settings) -> PageShape:
    """Reads and checks the shape of the project page from the settings of the round."""
    page = round_.value(PAGE)
    header = round_.value(HEADER)
    value_lists = {name: tuple(values) for name, values in round_.value_lists().items()}
    error = [
        *_page_check(page, value_lists),
        *_field_check(header, HEADER, value_lists, in_header=True),
        *_header_name_check(page, header),
        *_value_list_check(round_.value(VALUE_LISTS)),
    ]
    misc = _misc(round_.value("dossier.misc"), round_.value("dossier.misc_caption"))
    return PageShape(
        sections=tuple(_section(raw, misc) for raw in page),
        header_fields=tuple(read_field(raw) for raw in header),
        value_lists=types.MappingProxyType(value_lists),
        error=tuple(error),
    )


def of_values(values: Mapping[str, Any]) -> PageShape:
    """`shape` from the values of all settings, without a round."""
    start = settings.Start(config=Path(), memory=Path(), work_dir=Path(), log_folder=Path())
    return shape(settings.Settings(start=start, _values=values))


def party_field_check(
    fields: Sequence[Mapping[str, Any]], value_lists: Mapping[str, Sequence[str]]
) -> tuple[str, ...]:
    """Checks the fields of the parties list like the fields of a snippet."""
    if not fields:
        return (f"{PARTIES}: the list is empty — the parties would have no fields",)
    return tuple(_field_check(fields, PARTIES, value_lists))


def _location(position: str, title: str) -> str:
    return f"{PAGE} entry {position}" + (f" („{title}“)" if title.strip() else "")


def _enumerate(parts: Sequence[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _with_snippets(
    page: Sequence[Mapping[str, Any]],
) -> Iterator[tuple[str, str, Mapping[str, Any]]]:
    """Per snippet of the sections `ai` and `facts`: position, location and snippet."""
    for i, section in enumerate(page):
        if section["source"] not in WITH_SNIPPETS:
            continue
        several = len(section["snippet"]) > 1
        for j, snippet in enumerate(section["snippet"]):
            position = f"{i}.{j}" if several else str(i)
            yield position, _location(position, section["title"]), snippet


def _page_check(
    page: Sequence[Mapping[str, Any]], value_lists: Mapping[str, Sequence[str]]
) -> list[str]:
    if not page:
        return [f"{PAGE}: the list is empty — the project page would have no section"]
    error: list[str] = []
    blocks: dict[str, list[str]] = collections.defaultdict(list)
    links: list[str] = []
    for i, section in enumerate(page):
        location = _location(str(i), section["title"])
        source = section["source"]
        if not section["title"].strip():
            error.append(f"{location}: title missing")
        if source not in SOURCES:
            value = f": „{source}“" if source else ""
            error.append(f"{location}: source missing or invalid ({', '.join(SOURCES)}){value}")
        if section["links"]:
            links.append(str(i))
        if source in WITH_SNIPPETS and not section["snippet"]:
            error.append(f"{location}: source {source} without snippet")
        elif source == "script":
            block = section["script"]
            if block in BLOCKS:
                blocks[block].append(str(i))
            else:
                value = f": „{block}“" if block else ""
                error.append(
                    f"{location}: script without a valid block ({', '.join(BLOCKS)}){value}"
                )
        elif source == "fixed" and not section["text"].strip():
            error.append(f"{location}: source fixed without text")
    parts: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    for position, location, snippet in _with_snippets(page):
        error += _snippet_check(snippet, location, value_lists)
        if snippet["part"]:
            parts[snippet["part"].casefold()].append((snippet["part"], position))
    for occurrence_locations in parts.values():
        if len(occurrence_locations) > 1:
            positions = _enumerate([position for _, position in occurrence_locations])
            error.append(
                f"{PAGE}: part „{occurrence_locations[0][0]}“ duplicated (entries {positions})"
            )
    for block, positions in blocks.items():
        if len(positions) > 1:
            error.append(f"{PAGE}: block „{block}“ duplicated (entries {_enumerate(positions)})")
    if not links:
        error.append(f"{PAGE}: no entry with links: true — the dossier links would have no place")
    elif len(links) > 1:
        error.append(
            f"{PAGE}: links: true more than once (entries {_enumerate(links)}) — the links "
            "go under exactly one section"
        )
    return error


def _snippet_check(
    snippet: Mapping[str, Any], location: str, value_lists: Mapping[str, Sequence[str]]
) -> list[str]:
    error: list[str] = []
    part = snippet["part"]
    if not part:
        error.append(f"{location}: without part")
    elif not _PART_NAME.fullmatch(part):
        error.append(
            f"{location}: part „{part}“: only letters, digits, _ and - (the part is a file name)"
        )
    elif part.casefold() in RESERVED:
        error.append(f"{location}: part „{part}“ is reserved ({', '.join(RESERVED)})")
    if not snippet["instruction"].strip():
        error.append(f"{location}: without instruction")
    if not snippet["fields"]:
        error.append(f"{location}: without fields")
    else:
        error += _field_check(snippet["fields"], location, value_lists)
    return error


def _field_check(
    fields: Sequence[Mapping[str, Any]],
    location: str,
    value_lists: Mapping[str, Sequence[str]],
    *,
    in_header: bool = False,
    over: str = "",
) -> list[str]:
    """One level of fields; `over` is the name of the field whose subfields they are."""
    error: list[str] = []
    seen: set[str] = set()
    for k, field in enumerate(fields):
        name, kind = field["name"], field["type"]
        if name:
            label = f"field „{over}.{name}“" if over else f"field „{name}“"
            if name in seen:
                error.append(f"{location}: {label} duplicated")
            seen.add(name)
        else:
            label = f"field „{over}“, subfield {k}" if over else f"field {k}"
            error.append(f"{location}: {label} without a name")
        if in_header and kind not in HEADER_TYPE:
            error.append(f"{location}: {label}: the header only allows {', '.join(HEADER_TYPE)}")
        elif kind not in FIELD_TYPE:
            error.append(
                f"{location}: {label}: unknown type „{kind}“ (allowed: {', '.join(FIELD_TYPE)})"
            )
        if kind in ("value", "values") and field["value_list"] not in value_lists:
            items = f"„{field['value_list']}“" if field["value_list"] else "none given"
            error.append(f"{location}: {label}: without a known value list ({items})")
        if kind == "entries":
            if over:
                error.append(f"{location}: {label}: entries only at the top level (one level)")
            elif not in_header and not field["subfields"]:
                error.append(f"{location}: {label}: entries without subfields")
            elif not in_header:
                error += _field_check(
                    field["subfields"], location, value_lists, over=name or str(k)
                )
        elif field["subfields"]:
            error.append(f"{location}: {label}: subfields only with entries")
        if field["header"] and not in_header:
            if over:
                error.append(f"{location}: {label}: header only at the top level")
            elif kind in FIELD_TYPE and kind not in HEADER_TYPE:
                error.append(f"{location}: {label}: header only with {', '.join(HEADER_TYPE)}")
    return error


def _header_name_check(
    page: Sequence[Mapping[str, Any]], header: Sequence[Mapping[str, Any]]
) -> list[str]:
    """A name in the header comes from exactly one place (`dossier.header_fields` or a snippet)."""
    occurrence_locations: dict[str, list[str]] = collections.defaultdict(list)
    for name in dict.fromkeys(field["name"] for field in header if field["name"]):
        occurrence_locations[name].append(HEADER)
    for _, location, snippet in _with_snippets(page):
        names = (field["name"] for field in snippet["fields"] if field["header"] and field["name"])
        for name in dict.fromkeys(names):
            occurrence_locations[name].append(location)
    return [
        f"the header field „{name}“ occurs more than once ({_enumerate(locations)})"
        for name, locations in occurrence_locations.items()
        if len(locations) > 1
    ]


def _value_list_check(lists: Sequence[Mapping[str, Any]]) -> list[str]:
    count = collections.Counter(items["name"] for items in lists)
    return [
        f"{VALUE_LISTS}: the list „{name}“ occurs more than once"
        for name, like_often in count.items()
        if like_often > 1
    ]


def read_field(raw: Mapping[str, Any]) -> Field:
    """A field with its subfields from the raw values of the config (all of them are filled)."""
    return Field(
        name=raw["name"],
        type=raw["type"],
        value_list=raw["value_list"],
        instruction=raw["instruction"],
        caption=raw["caption"],
        header=raw["header"],
        subfields=tuple(read_field(under) for under in raw["subfields"]),
    )


def _misc(name: str, caption: str) -> Field | None:
    if not name:
        return None
    return Field(
        name=name,
        type="texts",
        value_list="",
        instruction="",
        caption=caption,
        header=False,
        subfields=(),
    )


def _section(raw: Mapping[str, Any], misc: Field | None) -> Section:
    snippet = []
    for s in raw["snippet"]:
        fields = tuple(read_field(f) for f in s["fields"])
        if misc is not None and all(f.name != misc.name for f in fields):
            fields += (misc,)
        snippet.append(
            Snippet(
                part=s["part"],
                instruction=s["instruction"],
                update=s["update"],
                fields=fields,
                section=raw["title"],
            )
        )
    return Section(
        title=raw["title"],
        source=raw["source"],
        script=raw["script"],
        text=raw["text"],
        links=raw["links"],
        snippet=tuple(snippet),
    )


# --- Values against fields --------------------------------------------------------------------


def value_check(
    value: Any, fields: Sequence[Field], value_lists: Mapping[str, Sequence[str]]
) -> tuple[str, ...]:
    """Messages about a snippet or header, each with the path of the field; empty = valid."""
    if not isinstance(value, Mapping):
        return (f"not an object (found: {_json_type(value)})",)
    return tuple(_object_check(value, fields, value_lists, ""))


def missing(value: Any, fields: Sequence[Field], value_lists: Mapping[str, Sequence[str]]) -> bool:
    """A snippet is missing if it is `None` (no file, broken), not an object or invalid;
    foreign fields alone do not make it missing, `{}` is not missing."""
    if not isinstance(value, Mapping):
        return True
    return bool(value_check(only_known(value, fields)[0], fields, value_lists))


def only_known(value: Any, fields: Sequence[Field]) -> tuple[Any, tuple[str, ...]]:
    """Copy without the fields the config does not know (also in entries), and their
    paths. The input stays unchanged; a non-object comes back as a copy."""
    if not isinstance(value, Mapping):
        return copy.deepcopy(value), ()
    rel_path: list[str] = []
    return _known(value, fields, "", rel_path), tuple(rel_path)


def has_content(value: Any) -> bool:
    """Whether any field has a value; empty things (also in lists and objects) do not count."""
    return isinstance(value, Mapping) and not _empty_whole(value)


def dropped_entries(old: Any, new: Any, fields: Sequence[Field]) -> tuple[tuple[Field, Any], ...]:
    """Entries of the list fields (`texts`, `values`, `entries`) that are no longer in `new`,
    as (field, entry) in the order of the fields."""
    if not isinstance(old, Mapping):
        return ()
    new = new if isinstance(new, Mapping) else {}
    result: list[tuple[Field, Any]] = []
    for field in fields:
        beforehand = old.get(field.name)
        if field.type not in LIST_TYPE or not isinstance(beforehand, list):
            continue
        afterwards = new.get(field.name)
        afterwards = afterwards if isinstance(afterwards, list) else []
        result += [(field, entry) for entry in beforehand if entry not in afterwards]
    return tuple(result)


def _object_check(
    value: Mapping[str, Any],
    fields: Sequence[Field],
    value_lists: Mapping[str, Sequence[str]],
    before: str,
) -> list[str]:
    to_name = {field.name: field for field in fields}
    error: list[str] = []
    for key, content in value.items():
        path = before + key
        field = to_name.get(key)
        if field is None:
            error.append(f"{path}: unknown field (the customization does not know it)")
        elif not _empty(content):
            error += _field_value_check(content, field, value_lists, path)
    return error


def _field_value_check(
    content: Any, field: Field, value_lists: Mapping[str, Sequence[str]], path: str
) -> list[str]:
    kind = field.type
    if kind in ("text", "case"):
        return [] if isinstance(content, str) else [_wrong(path, "text", content)]
    if kind == "texts":
        return [] if _texts(content) else [_wrong(path, "list of texts", content)]
    if kind == "date":
        return _date_check(content, path)
    if kind == "period":
        if not isinstance(content, Mapping):
            return [_wrong(path, "object with from and until", content)]
        error: list[str] = []
        for key, limit in content.items():
            if key not in _PERIOD:
                error.append(f"{path}.{key}: a period only has from and until")
            elif not _empty(limit):
                error += _date_check(limit, f"{path}.{key}")
        return error
    if kind in ("value", "values"):
        if kind == "value" and not isinstance(content, str):
            return [_wrong(path, "text", content)]
        if kind == "values" and not _texts(content):
            return [_wrong(path, "list of texts", content)]
        allowed = value_lists.get(field.value_list, ())
        mentioned = [content] if kind == "value" else content
        return [
            f"{path}: „{term}“ is not in the value list „{field.value_list}“"
            for term in mentioned
            if term not in allowed
        ]
    if kind == "entries":
        if not isinstance(content, list):
            return [_wrong(path, "list of objects", content)]
        error = []
        for number, entry in enumerate(content):
            location = f"{path}[{number}]"
            if isinstance(entry, Mapping):
                error += _object_check(entry, field.subfields, value_lists, location + ".")
            else:
                error.append(_wrong(location, "object", entry))
        return error
    return []


def _date_check(content: Any, path: str) -> list[str]:
    if not isinstance(content, str):
        return [_wrong(path, "date as text", content)]
    hit = _DATE.fullmatch(content)
    if hit is not None:
        year, month, day = hit.groups()
        try:
            datetime.date(int(year), int(month or 1), int(day or 1))
        except ValueError:
            pass
        else:
            return []
    return [f"{path}: „{content}“ is not a date ({_DATE_SHAPE})"]


def _texts(content: Any) -> bool:
    return isinstance(content, list) and all(isinstance(text, str) for text in content)


def _empty(content: Any) -> bool:
    return content is None or (isinstance(content, (str, list, Mapping)) and len(content) == 0)


def _empty_whole(content: Any) -> bool:
    if isinstance(content, Mapping):
        return all(_empty_whole(v) for v in content.values())
    if isinstance(content, list):
        return all(_empty_whole(v) for v in content)
    return content is None or content == ""


def _known(
    value: Mapping[str, Any], fields: Sequence[Field], before: str, rel_path: list[str]
) -> dict[str, Any]:
    to_name = {field.name: field for field in fields}
    result: dict[str, Any] = {}
    for key, content in value.items():
        field = to_name.get(key)
        if field is None:
            rel_path.append(before + key)
        elif field.type == "entries" and isinstance(content, list):
            result[key] = [
                _known(e, field.subfields, f"{before}{key}[{n}].", rel_path)
                if isinstance(e, Mapping)
                else copy.deepcopy(e)
                for n, e in enumerate(content)
            ]
        else:
            result[key] = copy.deepcopy(content)
    return result


def _wrong(path: str, expected: str, content: Any) -> str:
    return f"{path}: wrong type (expected {expected}, found: {_json_type(content)})"


def _json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true/false"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "list"
    if isinstance(value, Mapping):
        return "object"
    return type(value).__name__
