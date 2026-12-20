"""Facts list: from the stored facts of all documents and notes of a case the list,
its text for the AI and its fingerprint; plus required facts ("missing") and value
lists.

Pure: sources (documents with checksum and stored facts, notes with header) and the
settings are passed in; the order of the sources changes nothing.

Rules:

- A note takes precedence over every document; among notes the newest applies (without
time <
  day < time of day), among documents the one with the newest document date.
- Only a note revokes. A revoke removes the matching fact from all documents and from
  older notes, never from newer ones; it appears as "Revoked" in the text.
- If an older document deviates from the applying value, it appears as "move" (the
applying one
  carries the remark of a change) or as "DEVIATES". Amounts of the same type all
appear, without
  remark: several versions of a quote or supplements are no contradiction.
- A document without a date names its path so that the version stays recognizable.
- Equal companies (legal form, umlaut, typo) are one line with the number of sources.
The
  own company is not in the list.
- The fingerprint computes with normalized values; it changes only if a fact,
  its kind of source (note or document) or a revoke changes.
"""

from __future__ import annotations

import dataclasses
import difflib
import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)

KEY_LENGTH = 20
SUBSTRING_MINIMUM = 4

GROUPS = ("appointment", "party", "location", "number", "amount", "criterion", "performance")

# Keys of the stored facts; the name of the location field is format.
_LOCATION = "site"


@_fixed
class Rules:
    """The settings `features.facts.*`, as far as the computation needs them. Own roles, legal
    forms and the types without fingerprint depend on the language: they come from the loaded
    config; empty here = none."""

    single_role: tuple[str, ...] = ()
    own_roles: tuple[str, ...] = ()
    legal_forms: tuple[str, ...] = ()
    similar: float = 0.85
    without_fingerprint: tuple[str, ...] = ()
    appointment_types: tuple[str, ...] | None = None
    roles: tuple[str, ...] | None = None
    document_type: tuple[str, ...] | None = None
    amount_type: tuple[str, ...] | None = None


@_fixed
class NoteHeader:
    """Who wrote a note when; `time` and `date` can be missing (day note, without date)."""

    author: str | None = None
    time: datetime | None = None
    date: date | None = None


@_fixed
class Source:
    """A document or, with `note`, a note entry together with its stored facts."""

    checksum: str
    rel_path: str
    facts: Mapping[str, Any]
    note: NoteHeader | None = None


@_fixed
class Revoke:
    group: str
    type: str
    value: str
    author: str | None
    time: datetime | None
    date: date | None


@_fixed
class Entry:
    """A fact of the list: `group`, `content` (fields as stored), `remark` (empty,
    `move` or `abweichend`), `source` (text) and `note` (comes from a note)."""

    group: str
    content: Mapping[str, Any]
    remark: str
    source: str
    note: bool
    count: int = 1
    reference: str = ""
    tally: bool = True


@_fixed
class FactsList:
    entries: tuple[Entry, ...]
    revokes: tuple[Revoke, ...]
    contradictions: tuple[str, ...]
    fingerprint: str
    text: str
    terms: frozenset[str]

    def missing(self, required: Iterable[str]) -> tuple[str, ...]:
        """The required facts that do not occur, in the order of the request."""
        seen: set[str] = set()
        missing = []
        for term in required:
            key = normal(term)
            if key in seen:
                continue
            seen.add(key)
            if key not in self.terms:
                missing.append(term)
        return tuple(missing)


# --- Normalize ---------------------------------------------------------------------------------


def normal(text: Any) -> str:
    """Lowercase, umlauts resolved, only letters and digits: the form for every comparison."""
    word = str(text or "").casefold()
    for umlaut, replace in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        word = word.replace(umlaut, replace)
    word = unicodedata.normalize("NFKD", word)
    return "".join(char for char in word if char.isalnum() and char.isascii())


def _words(text: Any) -> str:
    word = str(text or "").casefold()
    for umlaut, replace in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        word = word.replace(umlaut, replace)
    word = unicodedata.normalize("NFKD", word)
    word = "".join(char if char.isalnum() and char.isascii() else " " for char in word)
    return " ".join(word.split())


def company_key(name: Any, legal_forms: Iterable[str]) -> str:
    """The name without legal form, umlauts and characters, cut to `KEY_LENGTH`. The legal
    forms come from the config (language file); the code has none of its own."""
    words = _words(name)
    forms = sorted({_words(shape) for shape in legal_forms if _words(shape)}, key=len)
    for shape in reversed(forms):
        words = re.sub(rf"(?:^| ){re.escape(shape)}(?= |$)", " ", words)
    return "".join(words.split())[:KEY_LENGTH]


def equal_company(first: Any, secondary: Any, similar: float, legal_forms: Iterable[str]) -> bool:
    """Equal are equal keys, one key within the other (from four characters) and
    keys that match from `similar` on. An empty name is never equal."""
    forms = tuple(legal_forms)
    a, b = company_key(first, forms), company_key(secondary, forms)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    if len(short) >= SUBSTRING_MINIMUM and short in long:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= similar


def amount_normal(value: Any) -> str:
    """The amount as a number with two decimals, without currency, `net` and thousands dots; if
    no number can be recognized, the normalized spelling."""
    text = str(value or "").casefold()
    for word in ("eur", "euro", "€", "netto", "brutto", "zzgl", "mwst", "ust"):
        text = text.replace(word, " ")
    text = "".join(text.split())
    if re.fullmatch(r"\d[\d.,]*", text):
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
            text = text.replace(".", "")
        try:
            return f"{Decimal(text):.2f}"
        except InvalidOperation:
            pass
    return normal(value)


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _date_text(value: Any) -> str:
    """A whole day as YYYY-MM-DD, otherwise unchanged."""
    text = str(value or "")
    day = _date(value) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else None
    return f"{day:%Y-%m-%d}" if day else text


def _match_date_text(value: Any) -> str:
    """Like `_date_text`, but in the spelling in which a human writes the day into the dossier
    (DD.MM.YYYY, month MM.YYYY): only for locating them again in texts."""
    text = str(value or "")
    if month := re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])", text):
        return f"{month[2]}.{month[1]}"
    day = _date(value) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else None
    return f"{day:%d.%m.%Y}" if day else text


# --- Rank order of the sources -----------------------------------------------------------------


def _moment(header: NoteHeader) -> datetime:
    if header.time is not None:
        return header.time
    if header.date is not None:
        return datetime.combine(header.date, datetime.min.time())
    return datetime.min


def _rank(source: Source) -> tuple[Any, ...]:
    """Ascending: documents by document date, then notes (without time, day, time of day)."""
    if source.note is not None:
        header = source.note
        level = 2 if header.time is not None else 1 if header.date is not None else 0
        return (1, _moment(header), level, header.author or "", source.rel_path, source.checksum)
    day = _date(source.facts.get("document_date")) or date.min
    return (0, datetime.combine(day, datetime.min.time()), 0, "", source.rel_path, source.checksum)


def note_text(header: NoteHeader) -> str:
    """How a note is named as a source: with day and time of day, day only or without time."""
    if header.time is not None:
        when = f"{header.time:%Y-%m-%d %H:%M}"
    elif header.date is not None:
        when = f"{header.date:%Y-%m-%d}"
    else:
        when = ""
    who = header.author or ""
    if who and when:
        return f"Note by {who}, {when}"
    if when:
        return f"Note dated {when}"
    return f"Note by {who}" if who else "Note without date"


def _source_text(source: Source) -> str:
    if source.note is not None:
        return note_text(source.note)
    day = _date(source.facts.get("document_date"))
    return f"Document dated {day:%Y-%m-%d}" if day else f"Document without date: {source.rel_path}"


# --- Collect inputs ----------------------------------------------------------------------------


@_fixed
class _Raw:
    """A fact before selection; `rank` comes from its source."""

    group: str
    content: dict[str, Any]
    rank: tuple[Any, ...]
    source: str
    note: bool
    reference: str
    tally: bool
    checksum: str


def _list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, (list, tuple)):
        return []
    return [dict(element) for element in value if isinstance(element, Mapping)]


def _raw(source: Source, rules: Rules) -> list[_Raw]:
    facts = source.facts
    rank, text, note = _rank(source), _source_text(source), source.note is not None
    reference = str(facts.get("reference") or "")
    kind = str(facts.get("document_type") or "")
    # A note has no document type and always counts; a document without a type, or with a type
    # without fingerprint, does not.
    tally = note or (bool(normal(kind)) and not _without_fingerprint(kind, rules))
    result: list[_Raw] = []

    def new(group: str, content: dict[str, Any]) -> None:
        result.append(
            _Raw(
                group=group,
                content=content,
                rank=rank,
                source=text,
                note=note,
                reference=reference,
                tally=tally,
                checksum=source.checksum,
            )
        )

    for appointment in _list(facts.get("appointments")):
        if str(appointment.get("type") or "").strip():
            new("appointment", appointment)
    for party in _list(facts.get("parties")):
        if str(party.get("name") or "").strip():
            new("party", party)
    location = facts.get(_LOCATION)
    if isinstance(location, Mapping) and any(str(location.get(f) or "").strip() for f in location):
        new("location", dict(location))
    for number in _list(facts.get("numbers")):
        if str(number.get("value") or "").strip():
            new("number", number)
    for amount in _list(facts.get("amounts")):
        if str(amount.get("value") or "").strip():
            new("amount", amount)
    for criterion in _list(facts.get("criteria")):
        if str(criterion.get("value") or "").strip():
            new("criterion", criterion)
    performance = str(facts.get("performance") or "").strip()
    if performance:
        new("performance", {"performance": performance})
    return result


def _revokes(sources: Sequence[Source]) -> list[tuple[tuple[Any, ...], Revoke]]:
    find = []
    for source in sources:
        if source.note is None:
            continue
        for entry in _list(source.facts.get("revokes")):
            group = str(entry.get("group") or "")
            if group not in GROUPS:
                continue
            find.append(
                (
                    _rank(source),
                    Revoke(
                        group=group,
                        type=str(entry.get("type") or ""),
                        value=str(entry.get("value") or ""),
                        author=source.note.author,
                        time=source.note.time,
                        date=source.note.date,
                    ),
                )
            )
    return find


def _match(raw: _Raw, revoke: Revoke, rules: Rules) -> bool:
    content, kind, value = raw.content, normal(revoke.type), revoke.value
    if revoke.group != raw.group:
        return False
    if raw.group == "appointment":
        match = not kind or normal(content.get("type")) == kind
        data = {normal(content.get("from")), normal(content.get("until"))} - {""}
        return match and (not normal(value) or normal(value) in data)
    if raw.group == "party":
        role = not kind or normal(content.get("role")) == kind
        return role and (
            not normal(value)
            or equal_company(content.get("name"), value, rules.similar, rules.legal_forms)
        )
    if raw.group == "location":
        parts = {normal(content.get(f)) for f in ("street", "postal_code", "location")} - {""}
        return not normal(value) or normal(value) in parts
    if raw.group in ("number", "criterion"):
        match = not kind or normal(content.get("type")) == kind
        return match and (not normal(value) or normal(content.get("value")) == normal(value))
    if raw.group == "amount":
        match = not kind or normal(content.get("type")) == kind
        equal = amount_normal(content.get("value")) == amount_normal(value)
        return match and (not normal(value) or equal)
    return not normal(value) or normal(content.get("performance")) == normal(value)


def _allowed(allowed: tuple[str, ...] | None, term: Any) -> bool:
    return allowed is None or normal(term) in {normal(e) for e in allowed}


def allowed(value_lists: Mapping[str, Iterable[str]], items: str, value: Any) -> bool:
    """Whether `value` is in the value list `items` (normalized comparison); an unknown list
    allows nothing."""
    if items not in value_lists:
        return False
    return normal(value) in {normal(w) for w in value_lists[items]}


def _permitted(raw: _Raw, rules: Rules) -> bool:
    if raw.group == "appointment":
        return _allowed(rules.appointment_types, raw.content.get("type"))
    if raw.group == "party":
        return _allowed(rules.roles, raw.content.get("role"))
    if raw.group == "amount":
        return _allowed(rules.amount_type, raw.content.get("type"))
    return True


def _without_fingerprint(kind: Any, rules: Rules) -> bool:
    return normal(kind) in {normal(e) for e in rules.without_fingerprint}


# --- The list ----------------------------------------------------------------------------------


def compose(sources: Iterable[Source], rules: Rules | None = None) -> FactsList:
    """Computes entry list, contradictions, text and fingerprint."""
    rules = rules or Rules()
    per_total: dict[str, Source] = {}
    for source in sorted(sources, key=_rank):
        per_total.setdefault(source.checksum, source)
    sort = sorted(per_total.values(), key=_rank)

    revokes = _revokes(sort)
    raw: list[_Raw] = []
    for source in sort:
        raw += [r for r in _raw(source, rules) if _permitted(r, rules)]
    raw = [
        r
        for r in raw
        if not any(rank_w > r.rank and _match(r, revoke, rules) for rank_w, revoke in revokes)
    ]
    own = {normal(role) for role in rules.own_roles}
    raw = [r for r in raw if not (r.group == "party" and normal(r.content.get("role")) in own)]

    entries: list[Entry] = []
    contradictions: list[str] = []
    entries += _appointments([r for r in raw if r.group == "appointment"], rules)
    parties, contradiction = _parties([r for r in raw if r.group == "party"], rules)
    entries += parties
    contradictions += contradiction
    entries += _single([r for r in raw if r.group == "location"], lambda r: "")
    entries += _single([r for r in raw if r.group == "number"], _to_type)
    entries += _single([r for r in raw if r.group == "amount"], _to_type, all_=True)
    entries += _single([r for r in raw if r.group == "criterion"], _to_type, all_=True)
    entries += _single([r for r in raw if r.group == "performance"], lambda r: "", all_=True)

    visible_revokes = _dedupe([w for _, w in revokes])
    items = FactsList(
        entries=tuple(entries),
        revokes=visible_revokes,
        contradictions=tuple(contradictions),
        fingerprint=_fingerprint(entries, visible_revokes, rules),
        text=_text(entries, visible_revokes, contradictions),
        terms=_terms(entries),
    )
    return items


def _to_type(raw: _Raw) -> str:
    return normal(raw.content.get("type"))


def _dedupe(revokes: Sequence[Revoke]) -> tuple[Revoke, ...]:
    seen: set[Revoke] = set()
    result = []
    for revoke in revokes:
        if revoke not in seen:
            seen.add(revoke)
            result.append(revoke)
    return tuple(result)


def _appointments(raw: list[_Raw], rules: Rules) -> list[Entry]:
    """Per type the newest appointment applies; older deviating ones appear as move or
    DEVIATES.
    Types without fingerprint (e.g. "Misc") are no contradictions: every appointment
    appears."""
    groups: dict[str, list[_Raw]] = {}
    for entry in raw:
        kind = normal(entry.content.get("type"))
        if _without_fingerprint(kind, rules):
            kind = (
                f"{kind}|{normal(entry.content.get('from'))}|{normal(entry.content.get('until'))}"
            )
        groups.setdefault(kind, []).append(entry)
    result: list[tuple[tuple[Any, ...], Entry]] = []
    for members in groups.values():
        members.sort(key=lambda r: r.rank)
        applicable = members[-1]
        values = (normal(applicable.content.get("from")), normal(applicable.content.get("until")))
        seen = {values}
        result.append((applicable.rank, _entry(applicable, "")))
        move = _yes(applicable.content.get("change"))
        has_note = applicable.note
        for old in reversed(members[:-1]):
            key = (normal(old.content.get("from")), normal(old.content.get("until")))
            if key in seen or has_note:
                continue
            seen.add(key)
            result.append((old.rank, _entry(old, "move" if move else "abweichend")))
    return [entry for _, entry in sorted(result, key=lambda pair: pair[0])]


def _yes(value: Any) -> bool:
    return normal(value) in ("yes", "ja", "true", "1", "j")


def _entry(raw: _Raw, remark: str, count: int = 1) -> Entry:
    return Entry(
        group=raw.group,
        content=raw.content,
        remark=remark,
        source=raw.source,
        note=raw.note,
        count=count,
        reference=normal(raw.reference),
        tally=raw.tally,
    )


def _single(raw: list[_Raw], key, *, all_: bool = False) -> list[Entry]:
    """Per key the newest value applies, a deviating older one appears as DEVIATES; with
    `all` every different value appears without remark (amounts: versions, supplements;
    conditions; performance).
    If the newest value is in a note, only it applies."""
    groups: dict[str, list[_Raw]] = {}
    for entry in raw:
        groups.setdefault(key(entry), []).append(entry)
    result: list[Entry] = []
    for members in groups.values():
        members.sort(key=lambda r: r.rank)
        applicable = members[-1]
        apply = _value(applicable)
        result.append(_entry(applicable, ""))
        if applicable.note:
            continue
        seen = {apply}
        for old in reversed(members[:-1]):
            if _value(old) not in seen:
                seen.add(_value(old))
                result.append(_entry(old, "" if all_ else "abweichend"))
    return result


def _value(raw: _Raw) -> str:
    if raw.group == "amount":
        return amount_normal(raw.content.get("value"))
    if raw.group == "location":
        return "|".join(normal(raw.content.get(f)) for f in ("street", "postal_code", "location"))
    if raw.group == "performance":
        return normal(raw.content.get("performance"))
    return normal(raw.content.get("value"))


def _parties(raw: list[_Raw], rules: Rules) -> tuple[list[Entry], list[str]]:
    """Equal companies of the same role are one line (name and address of the best source).
    A single role with several companies is a contradiction, unless a note decides."""
    single = {normal(role) for role in rules.single_role}
    roles: dict[str, list[list[_Raw]]] = {}
    for entry in sorted(raw, key=lambda r: r.rank, reverse=True):
        pile = roles.setdefault(normal(entry.content.get("role")), [])
        for group in pile:
            if equal_company(
                group[0].content.get("name"),
                entry.content.get("name"),
                rules.similar,
                rules.legal_forms,
            ):
                group.append(entry)
                break
        else:
            pile.append([entry])
    entries: list[Entry] = []
    contradictions: list[str] = []
    for role, pile in roles.items():
        lines = [_line_company(group) for group in pile]
        if role in single and len(lines) > 1:
            if lines[0].note:
                lines = lines[:1]
            else:
                names = " / ".join(_company_text(line) for line in lines)
                contradictions.append(f"Contradiction for {lines[0].content.get('role')}: {names}")
                continue
        entries += lines
    return entries, contradictions


def _line_company(group: list[_Raw]) -> Entry:
    best = group[0]
    postal_addresses = (str(r.content.get("postal_address") or "").strip() for r in group)
    postal_address = next((a for a in postal_addresses if a), "")
    content = dict(best.content)
    content["postal_address"] = postal_address
    count = len({r.checksum for r in group})
    return Entry(
        group="party",
        content=content,
        remark="",
        source=best.source,
        note=any(r.note for r in group),
        count=count,
        tally=any(r.tally for r in group),
    )


def _company_text(entry: Entry) -> str:
    return f"{entry.content.get('name')} ({entry.count} docs)"


# --- Text --------------------------------------------------------------------------------------


def _remark(entry: Entry) -> str:
    parts = []
    if entry.remark == "move":
        parts.append("move")
    elif entry.remark == "abweichend":
        parts.append("DEVIATES")
    parts.append(f"according to {entry.source}" if entry.note else entry.source)
    return f" ({', '.join(parts)})"


def _line(entry: Entry) -> str:
    content = entry.content
    if entry.group == "appointment":
        from_, until = str(content.get("from") or ""), str(content.get("until") or "")
        span = f"{from_} to {until}" if from_ and until and from_ != until else from_ or until
        what = f" — {content['what']}" if content.get("what") else ""
        return f"- {content.get('type')}: {span}{what}{_remark(entry)}"
    if entry.group == "party":
        postal_address = f", {content['postal_address']}" if content.get("postal_address") else ""
        tally = f" ({entry.count} docs)"
        note = f" [according to {entry.source}]" if entry.note else ""
        return f"- {content.get('role')}: {content.get('name')}{postal_address}{tally}{note}"
    if entry.group == "location":
        parts = [str(content.get(f) or "") for f in ("street", "postal_code", "location")]
        return f"- {' '.join(t for t in parts if t)}{_remark(entry)}"
    if entry.group in ("number", "criterion"):
        return f"- {content.get('type')}: {content.get('value')}{_remark(entry)}"
    if entry.group == "amount":
        net = " net" if _yes(content.get("net")) else ""
        return f"- {content.get('type')}: {content.get('value')}{net}{_remark(entry)}"
    return f"- {content.get('performance')}{_remark(entry)}"


_TITLE = {
    "appointment": "Appointments",
    "party": "Parties",
    "location": "Place of performance",
    "number": "Numbers",
    "amount": "Amounts",
    "criterion": "Conditions and durations",
    "performance": "Performance",
}


def revoke_text(revoke: Revoke) -> str:
    """A line "Revoked: <type> <value> — <who>, <time>"."""
    thing = " ".join(t for t in (revoke.type, _date_text(revoke.value)) if t)
    header = NoteHeader(author=revoke.author, time=revoke.time, date=revoke.date)
    when = (
        f"{revoke.time:%Y-%m-%d %H:%M}"
        if revoke.time
        else f"{revoke.date:%Y-%m-%d}"
        if revoke.date
        else ""
    )
    who = ", ".join(t for t in (header.author or "", when) if t)
    return f"Revoked: {thing} — {who}" if who else f"Revoked: {thing}"


def _text(
    entries: Sequence[Entry], revokes: Sequence[Revoke], contradictions: Sequence[str]
) -> str:
    lines: list[str] = []
    for group, title in _TITLE.items():
        choose = [e for e in entries if e.group == group]
        if choose:
            lines += [f"{title}:", *(_line(e) for e in choose), ""]
    if contradictions:
        lines += [*contradictions, ""]
    if revokes:
        lines += [revoke_text(w) for w in revokes] + [""]
    return "\n".join(lines).rstrip("\n")


def _terms(entries: Sequence[Entry]) -> frozenset[str]:
    terms: set[str] = set()
    for entry in entries:
        content = entry.content
        if entry.group in ("appointment", "number", "amount", "criterion"):
            terms.add(normal(content.get("type")))
        elif entry.group == "party":
            terms.add(normal(content.get("role")))
        elif entry.group == "location":
            terms.add(normal("Ort"))
        else:
            terms.add(normal("Leistung"))
    return frozenset(terms - {""})


# --- Fingerprint -------------------------------------------------------------------------------


def _fingerprint(entries: Sequence[Entry], revokes: Sequence[Revoke], rules: Rules) -> str:
    """64 characters over the normalized facts without "Misc", performance and own company.
    Documents of the types without fingerprint do not count, notes always."""
    parts: set[tuple[str, ...]] = set()
    for entry in entries:
        content = entry.content
        source = "note" if entry.note else "document"
        if entry.group == "performance" or not entry.tally:
            continue
        if entry.group == "party":
            parts.add(
                (
                    "party",
                    normal(content.get("role")),
                    company_key(content.get("name"), rules.legal_forms),
                    source,
                )
            )
            continue
        reference = entry.reference
        if entry.group == "appointment":
            if _without_fingerprint(content.get("type"), rules):
                continue
            parts.add(
                (
                    "appointment",
                    normal(content.get("type")),
                    normal(content.get("from")),
                    normal(content.get("until")),
                    normal(_yes(content.get("change"))),
                    normal(content.get("what")),
                    reference,
                    entry.remark,
                    source,
                )
            )
        elif entry.group == "location":
            parts.add(("location", _value_from(entry), reference, source))
        elif entry.group in ("number", "criterion"):
            parts.add(
                (entry.group, normal(content.get("type")), _value_from(entry), reference, source)
            )
        elif entry.group == "amount":
            parts.add(
                ("amount", normal(content.get("type")), _value_from(entry), reference, source)
            )
    for revoke in revokes:
        parts.add(("revoke", revoke.group, normal(revoke.type), normal(revoke.value)))
    text = json.dumps(sorted(parts), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _value_from(entry: Entry) -> str:
    content = entry.content
    if entry.group == "amount":
        return amount_normal(content.get("value"))
    if entry.group == "location":
        return "|".join(normal(content.get(f)) for f in ("street", "postal_code", "location"))
    return normal(content.get("value"))


# --- Check what the AI did not adopt -------------------------------------------------------------


@_fixed
class NotAdopt:
    company: tuple[str, ...] = ()
    appointments: tuple[tuple[str, str], ...] = ()  # (type, raw date) — the display formats
    amounts: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.company or self.appointments or self.amounts)


def not_adopt(items: FactsList, texts: Iterable[str], rules: Rules | None = None) -> NotAdopt:
    """What from the list occurs in none of the texts: companies (without legal form, umlaut
    irrelevant), appointments (ISO or DD.MM.YYYY) and amounts (currency, thousands dot
    irrelevant)."""
    rules = rules or Rules()
    texts = tuple(texts)
    everything = " ".join(texts)
    compact = normal(everything)
    without_shape = company_key(everything, rules.legal_forms)
    figures = {amount_normal(t) for t in re.findall(r"\d[\d.,]*\d|\d", everything)}
    company, appointments, amounts = [], [], []
    for entry in items.entries:
        content = entry.content
        if entry.group == "party":
            name = str(content.get("name") or "")
            key = company_key(name, rules.legal_forms)
            if key and key not in without_shape and normal(name) not in compact:
                company.append(name)
        elif entry.group == "appointment":
            for field in ("from", "until"):
                value = str(content.get(field) or "")
                if value and value not in everything and _match_date_text(value) not in everything:
                    appointments.append((str(content.get("type") or ""), value))
        elif entry.group == "amount":
            value = str(content.get("value") or "")
            if value and amount_normal(value) not in figures:
                amounts.append(f"{content.get('type')} {value}")
    return NotAdopt(
        company=tuple(dict.fromkeys(company)),
        appointments=tuple(dict.fromkeys(appointments)),
        amounts=tuple(dict.fromkeys(amounts)),
    )


# --- Required facts ----------------------------------------------------------------------------


def required_facts_of_type(
    required_facts: Iterable[Mapping[str, Any]], case_type: str
) -> tuple[str, ...]:
    """The terms that `dossier.required_facts` demands for the case type (order of the
    setting, without duplicates); a type without an entry demands nothing."""
    require: dict[str, str] = {}
    for entry in required_facts:
        if normal(entry.get("type")) != normal(case_type):
            continue
        for term in entry.get("facts") or ():
            require.setdefault(normal(term), str(term))
    return tuple(require.values())
