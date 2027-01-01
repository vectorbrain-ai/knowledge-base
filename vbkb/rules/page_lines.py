"""Fields of the page shape in the answer lines (`rules.answer_lines`).

`page_head` makes the head of a named block from fields of the page shape; its blocks come back as
objects in the form that `page_shape.value_check` expects. `page_lines` is the way back: such an
object as lines, for a job that shows the content of today; `page_form` sends it through both.

Pure: fields, value lists and data are passed in.
"""

import functools
import re
from collections.abc import Mapping, Sequence
from typing import Any

from vbkb.base import text_form
from vbkb.config import page_shape
from vbkb.rules import answer_lines

_TERM_SEPARATORS = f"{answer_lines.TERM_SEPARATOR},"

# --- Fields of the page shape ------------------------------------------------------------------

# What the job shows for the value of a field; in an entry (`_places`) it shows only names.
_HINT = {
    "date": "YYYY-MM-DD, YYYY-MM or YYYY",
    "value": "term",
    "values": f"term{answer_lines.TERM_SEPARATOR} term",
}
_PERIOD = ("from", "until")


def page_head(
    name: str,
    fields: Sequence[page_shape.Field],
    value_lists: Mapping[str, Sequence[str]],
    *,
    repeat: bool = False,
    optional: bool = False,
    show_terms: bool = False,
) -> answer_lines.Head:
    """The head for an object with these fields of the page shape (a part, a party). With
    `show_terms` the job repeats the allowed terms of a `values` field in its line. Its blocks
    have only fields with content and pass `page_shape.value_check`:

    - `text`: repeated lines are joined with a line break. `texts`: one text per line.
    - In a block that may repeat, all but `texts` and `entries` may only be repeated in a row
      (`answer_lines.Blocks.mixed`).
    - `date`, `period`, `value`, `case`: the first valid line counts, the others drop out.
    - `values`: terms separated with `;`, unless the whole is a term. A comma separates them too,
      because the job lists the allowed terms with it; free texts are never split there. A term
      that is not in the list drops out alone; the list gives the spelling.
    - `entries`: one line per entry, the subfields in their order (a period takes two places,
      `texts` are separated with `;`). An invalid date drops the whole entry. If the last
      subfield is a text, it takes surplus places."""
    return answer_lines.Head(
        name=name,
        fields=tuple(
            _page_field(field, value_lists.get(field.value_list, ()) if show_terms else ())
            for field in fields
        ),
        repeat=repeat,
        optional=optional,
        convert=functools.partial(_page_object, tuple(fields), value_lists),
    )


def _page_field(field: page_shape.Field, terms: Sequence[str] = ()) -> answer_lines.Field:
    """The line of a field; `terms` are the allowed terms it shows for `values`."""
    if field.type == "period":
        parts = tuple(answer_lines.Part(key=key) for key in _PERIOD)
        return answer_lines.Field(
            name=field.name, shape=answer_lines.Shape.LIST, parts=parts, once=True
        )
    if field.type == "entries":
        parts = tuple(
            answer_lines.Part(key=key, hint=hint)
            for number, sub in enumerate(field.subfields)
            for key, hint in _places(number, sub)
        )
        return answer_lines.Field(
            name=field.name, shape=answer_lines.Shape.LIST, parts=parts, free=_is_free(field)
        )
    hint = _HINT.get(field.type, "text")
    if terms and field.type == "values":
        hint = "one or more of: " + f"{answer_lines.TERM_SEPARATOR} ".join(
            map(answer_lines.one_line, terms)
        )
    return answer_lines.Field(
        name=field.name, shape=answer_lines.Shape.LINES, hint=hint, once=field.type != "texts"
    )


def _is_free(entries: page_shape.Field) -> bool:
    """Whether the last subfield takes surplus places."""
    return bool(entries.subfields) and entries.subfields[-1].type in ("text", "texts")


def _places(number: int, sub: page_shape.Field) -> list[tuple[str, str]]:
    """Key and hint of the places of a subfield in the line. The key is made from its number:
    names could collide."""
    name = answer_lines.one_line(sub.name).replace(answer_lines.SEPARATOR, "/")
    if sub.type == "period":
        return [(f"{number}.{key}", f"{name} {key}") for key in _PERIOD]
    if sub.type in ("texts", "values"):
        name = f"{name}{answer_lines.TERM_SEPARATOR} {name}"
    return [(str(number), name)]


def _page_object(
    fields: Sequence[page_shape.Field],
    value_lists: Mapping[str, Sequence[str]],
    data: Mapping[str, Any],
) -> tuple[dict[str, Any], int]:
    """The object from the data of a block, and how many lines and terms dropped out."""
    result: dict[str, Any] = {}
    dropped = 0
    for field in fields:
        lines = data.get(field.name, [])
        if field.type == "text":
            value: Any = "\n".join(lines)
        elif field.type == "texts":
            value = list(lines)
        elif field.type == "entries":
            value = []
            for line in lines:
                entry, invalid = _page_entry(field.subfields, value_lists, line)
                dropped += invalid
                value += [entry] if entry else []
        else:
            value = None
            for line in lines:
                texts = list(line.values()) if field.type == "period" else [line]
                if not any(texts):
                    continue
                content, invalid = _content(field, value_lists, texts)
                dropped += invalid
                if field.type == "values":
                    value = list(dict.fromkeys([*(value or []), *content]))
                elif content and value:
                    dropped += 1
                else:
                    value = value or content
        if value:
            result[field.name] = value
    return result, dropped


def _page_entry(
    subfields: Sequence[page_shape.Field],
    value_lists: Mapping[str, Sequence[str]],
    line: Mapping[str, str],
) -> tuple[dict[str, Any], int]:
    """An entry from its line; empty with one dropped line if a date is invalid."""
    entry: dict[str, Any] = {}
    dropped = 0
    for number, sub in enumerate(subfields):
        texts = [line[key] for key, _ in _places(number, sub)]
        if not any(texts):
            continue
        content, invalid = _content(sub, value_lists, texts)
        if content is None:
            return {}, 1
        dropped += invalid
        if content:
            entry[sub.name] = content
    return entry, dropped


def _content(
    field: page_shape.Field, value_lists: Mapping[str, Sequence[str]], texts: Sequence[str]
) -> tuple[Any, int]:
    """The value of a field from its places, and how many lines or terms dropped out; `None` for
    an invalid date or period."""
    if field.type in ("value", "values"):
        several = field.type == "values"
        terms, dropped = _terms(texts[0], value_lists.get(field.value_list, ()), several=several)
        return (terms if several else "".join(terms)), dropped
    if field.type == "texts":
        return [
            text.strip() for text in texts[0].split(answer_lines.TERM_SEPARATOR) if text.strip()
        ], 0
    value: Any = texts[0]
    if field.type == "period":
        value = {key: text for key, text in zip(_PERIOD, texts, strict=True) if text}
    if page_shape.value_check({field.name: value}, (field,), value_lists):
        return None, 1
    return value, 0


def _terms(text: str, allowed: Sequence[str], *, several: bool) -> tuple[list[str], int]:
    """The terms of a text in the spelling of the list, and how many are not in it. What is not
    a term as a whole is split at `;`, and what is not one then, at the comma. Exact terms count
    before similar ones, also when only the pieces are exact."""
    found = _split_terms(text, allowed, _TERM_SEPARATORS if several else "")
    terms = [term for term in found if term is not None]
    return list(dict.fromkeys(terms)), len(found) - len(terms)


def _split_terms(text: str, allowed: Sequence[str], separators: str) -> list[str | None]:
    """The terms of a text, `None` for each that is not in the list."""
    exact = _exact_terms(text, allowed, separators)
    if exact is not None:
        return list(exact)
    similar = _similar_term(text, allowed)
    if similar is not None or not separators:
        return [similar]
    pieces = [piece for piece in text.split(separators[0]) if piece.strip()]
    return [term for piece in pieces for term in _split_terms(piece, allowed, separators[1:])]


def _exact_terms(text: str, allowed: Sequence[str], separators: str) -> list[str] | None:
    """The terms of a text if it consists only of terms in the spelling of the list."""
    if text.strip() in allowed:
        return [text.strip()]
    if not separators:
        return None
    terms: list[str] = []
    for piece in text.split(separators[0]):
        if piece.strip():
            exact = _exact_terms(piece, allowed, separators[1:])
            if exact is None:
                return None
            terms += exact
    return terms


def _similar_term(text: str, allowed: Sequence[str]) -> str | None:
    """The one term that differs only in case and special characters. Several terms or numbers
    never become another one: `A; B` is not `A/B`, `1-2` is not `12`."""
    text = text.strip(f"{_TERM_SEPARATORS} \t")
    normal = text_form.normal(text)
    # `C` and `C++` are the same there: what fits several terms is none of them
    fitting = {
        term
        for term in allowed
        if normal
        and text_form.normal(term) == normal
        and all(text.count(mark) <= term.count(mark) for mark in _TERM_SEPARATORS)
        and re.findall(r"\d+", text) == re.findall(r"\d+", term)
    }
    return fitting.pop() if len(fitting) == 1 else None


# --- Data of the page shape as lines -----------------------------------------------------------


def page_lines(
    fields: Sequence[page_shape.Field],
    value_lists: Mapping[str, Sequence[str]],
    data: Mapping[str, Any],
) -> list[str]:
    """The lines of a valid object with these fields, as `page_head` reads them; without content
    none. Unknown fields are left out.

    A `text` gets one line per line of the text, every other line break becomes a space. In a
    place of an entry that cannot carry it, `|` becomes `/`, and `;` in one of `texts` a comma."""
    return [
        f"{answer_lines.one_line(field.name)}: {value}"
        for field in fields
        for value in _line_values(field, value_lists, data.get(field.name))
        if value
    ]


def page_form(
    fields: Sequence[page_shape.Field],
    value_lists: Mapping[str, Sequence[str]],
    data: Mapping[str, Any],
) -> dict[str, Any]:
    """The object as it comes back from its own lines (`page_lines`): the form in which it can be
    compared with a block of an answer."""
    head = page_head("content", fields, value_lists)
    lines = [
        f"{answer_lines.MARK} {head.name}",
        *page_lines(fields, value_lists, data),
        f"{answer_lines.MARK} end",
    ]
    return dict(next(iter(answer_lines.read_blocks("\n".join(lines), (head,)).of(head.name)), {}))


def _line_values(
    field: page_shape.Field, value_lists: Mapping[str, Sequence[str]], content: Any
) -> list[str]:
    """The texts after the colon, one per line; empty ones do not count."""
    if not content:
        return []
    if field.type == "text":
        return [line.strip() for line in content.splitlines()]
    if field.type == "texts":
        return [_flat(text) for text in content]
    if field.type == "values":
        terms = list(dict.fromkeys(term for term in map(_flat, content) if term))
        together = f"{answer_lines.TERM_SEPARATOR} ".join(terms)
        # Terms with a separator of their own may only be recognized one by one
        read_back = _terms(together, value_lists.get(field.value_list, ()), several=True)
        return [together] if read_back == (terms, 0) else terms
    if field.type == "entries":
        return [_entry_line(field, entry) for entry in content]
    return [_in_places(_place_texts(field, content))]


def _entry_line(field: page_shape.Field, entry: Mapping[str, Any]) -> str:
    places = [text for sub in field.subfields for text in _place_texts(sub, entry.get(sub.name))]
    fixed = len(places) - 1 if _is_free(field) else len(places)
    return _in_places(
        [
            text.replace(answer_lines.SEPARATOR, "/") if n < fixed else text
            for n, text in enumerate(places)
        ]
    )


def _place_texts(field: page_shape.Field, content: Any) -> list[str]:
    """The text for every place of a field (`_places`)."""
    if field.type == "period":
        return [_flat((content or {}).get(key)) for key in _PERIOD]
    if field.type in ("texts", "values"):
        texts = [_flat(text) for text in content or ()]
        if field.type == "texts":
            texts = [text.replace(answer_lines.TERM_SEPARATOR, ",") for text in texts]
        return [f"{answer_lines.TERM_SEPARATOR} ".join(text for text in texts if text)]
    return [_flat(content)]


def _in_places(texts: Sequence[str]) -> str:
    """The places of a line with the separator between them; empty if all are."""
    if not any(texts):
        return ""
    pieces = [piece for text in texts for piece in (answer_lines.SEPARATOR, text)][1:]
    return " ".join(piece for piece in pieces if piece)


def _flat(text: str | None) -> str:
    """The text without line breaks."""
    return " ".join(line.strip() for line in (text or "").splitlines() if line.strip())
