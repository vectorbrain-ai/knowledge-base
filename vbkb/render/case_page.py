"""Case page `_Project.md`: always as a whole from state, header, snippets and text blocks, by
the page shape of the round.

Pure: the parts come as values, as the store has read them (`None` = missing or broken). An
invalid page shape builds no page (`ValueError`); the caller checks `shape.valid` beforehand.

The rendering of the fields (`field_render`) is the same for every page that shows the fields
of the config.
"""

import datetime
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from vbkb.config import page_shape
from vbkb.render import wording
from vbkb.rules import findings as findings_rule

# Boxes of the key facts: field of the state, type of the box, key of the header line (`{count}` =
# count), key of the line per entry (`None`: list).
_BOX = (
    ("facts_missing", "[!warning]", "case_page.box.missing", "case_page.box.missing_entry"),
    ("facts_from_notes", "[!info]", "case_page.box.from_notes", None),
    ("facts_not_adopt", "[!note]-", "case_page.box.not_adopt", None),
)
_ONLY_REF = re.compile(r"^\s*(?:- )?\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]\s*$")
_WHITESPACE = re.compile(r"\s+")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_MONTH = re.compile(r"\d{4}-\d{2}")
# What starts markup in Obsidian or the web page; "_" inside a word and a single "&" do not.
_MARKUP = re.compile(
    r"[\\`*\[\]<>#$|]|([%=~])(?=\1)|(?<![^\W_])_|_(?![^\W_])|&(?=#?\w+;)",
)


def skeleton() -> str:
    """The placeholder of a page without content (comment, invisible in reading mode)."""
    return f"%% {wording.text('case_page.skeleton')} %%"


def _still_not_captured() -> str:
    return f"*{wording.text('case_page.still_not_captured')}*"


def _literal(text: str) -> str:
    """Foreign text on one line of Markdown, without effect as markup (character references)."""
    return _MARKUP.sub(lambda hit: f"&#{ord(hit[0])};", _WHITESPACE.sub(" ", text))


def page(
    *,
    shape: page_shape.PageShape,
    state: Mapping[str, Any],
    header: Any,
    parts: Mapping[str, Any],
    texts: Mapping[str, str | None],
    refs: Sequence[str],
    field_type: str,
    findings: findings_rule.View,
    filed_under: str = "",
) -> str:
    """The text of `_Project.md`.

    `parts`: snippets by part name; `texts`: text blocks `inventory`, `edit`, `further`
    (`None` = no file); `refs`: sheets of the dossier that exist, in their order (without
    extension); the `refs` of the state are added. `field_type`: name of the first header field.
    The contradictions come already sorted into shown and only counted (`View`).
    `filed_under`: the folders above the case, as text; empty: no line.
    """
    if not shape.valid:
        raise ValueError("page shape invalid, no page: " + "; ".join(shape.error))
    snippet = _valid_snippet(shape, parts)
    status = f"> [!info] {wording.text('case_page.status')}: **{state['type']}**"
    if filed_under:
        status += f"\n>\n> {wording.text('case_page.filed_under')}: {_literal(filed_under)}"
    blocks = [
        _header(shape, state, header, snippet, field_type),
        _heading(state),
        wording.text("web.index_ref"),  # the web page of the dossier looks for it
        status,
    ]
    if not any(page_shape.has_content(value) for value in snippet.values()):
        blocks.append(skeleton())
    else:
        blocks += _box(state, findings)
        targets = _ref_target(refs, state.get("refs") or ())
        for section in shape.sections:
            block = _section(section, snippet, texts, targets)
            if block is not None:
                blocks.append(block)
    return "\n\n".join(blocks) + "\n"


# --- Header ---------------------------------------------------------------------------------


def _header(
    shape: page_shape.PageShape,
    state: Mapping[str, Any],
    header: Any,
    snippet: Mapping[str, dict[str, Any]],
    field_type: str,
) -> str:
    lines = [
        f"{field_type}: {state['type']}",
        f"num: {_json_or_null(state.get('num'))}",
        f"name: {_json_or_null(state.get('name'))}",
    ]
    allocate = {field_type, *page_shape.PROGRAM_FIELDS}
    values = (
        {}
        if shape.header_missing(header)
        else page_shape.only_known(header, shape.header_fields)[0]
    )
    for field in shape.header_fields:
        if field.name in allocate:
            continue
        allocate.add(field.name)
        lines.append(f"{field.name}: {_json(_single_line(values.get(field.name), field) or '')}")
    for source in page_shape.WITH_SNIPPETS:
        for part in shape.snippet(source):
            for field in part.fields:
                value = _single_line(snippet.get(part.part, {}).get(field.name), field)
                if field.header and field.name not in allocate and value:
                    allocate.add(field.name)
                    lines.append(f"{field.name}: {_json(value)}")
    folder_path = state.get("folder_path")
    lines.append(
        "folder_path: "
        + ("null" if folder_path is None else "'" + folder_path.replace("'", "''") + "'")
    )
    lines.append(f"incorporated_until: {state.get('incorporated_until') or 'null'}")
    if state.get("change_until"):
        lines.append(f"change_incorporated_until: {state['change_until'].replace('T', ' ')}")
    if state.get("still_not_incorporated"):
        lines.append(f"still_not_incorporated: {state['still_not_incorporated']}")
    lines.append(f"count_documents: {state['count_documents']}")
    if state.get("excluded"):
        lines.append(f"excluded: {state['excluded']}")
    lines.append("tags: [" + ", ".join(state.get("tags") or ()) + "]")
    return "---\n" + "\n".join(lines) + "\n---"


def _heading(state: Mapping[str, Any]) -> str:
    num, name = state.get("num"), state.get("name")
    return "# " + " — ".join(part for part in (num, name) if part)


def _json(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _json_or_null(text: str | None) -> str:
    return "null" if text is None else _json(text)


# --- Boxes ----------------------------------------------------------------------------------


def _box(state: Mapping[str, Any], findings: findings_rule.View) -> list[str]:
    blocks: list[str] = []
    if state.get("excluded"):
        title = wording.text("case_page.excluded", date=date(state["excluded"]))
        blocks.append(f"> [!warning] {title}\n> {wording.text('case_page.excluded_text')}")
    blocks += [remark.strip("\n") for remark in state.get("remarks") or () if remark.strip()]
    blocks += _finding_box(findings)
    for name, kind, head_key, line_key in _BOX:
        entries = [
            _WHITESPACE.sub(" ", e).strip() for e in state.get(name) or () if e and e.strip()
        ]
        if entries:
            lines = [f"> {kind} {wording.text(head_key, count=len(entries))}"]
            if line_key is None:
                lines += [f"> - {entry}" for entry in entries]
            else:
                lines += [f"> {wording.text(line_key, entry=entry)}" for entry in entries]
            blocks.append("\n".join(lines))
    return blocks


def _finding_box(findings: findings_rule.View) -> list[str]:
    """The box of the open contradictions, as a list with it or empty. One paragraph per entry: the
    web page runs the lines of a paragraph together, the title included."""
    paragraphs = [_finding(item) for item in findings.shown]
    if findings.further:
        key = "further_one" if findings.further == 1 else "further_more"
        paragraphs.append(wording.text(f"case_page.box.findings_{key}", count=findings.further))
    if not findings.shown:
        return [f"> [!info] {paragraph}" for paragraph in paragraphs]
    title = wording.text("case_page.box.findings", count=len(findings.shown))
    return ["\n>\n> ".join([f"> [!warning] {title}", *paragraphs])]


def _finding(item: findings_rule.Finding) -> str:
    parts = [_place(place) for place in item.places]
    if item.kind == findings_rule.UNCLEAR and item.what.strip():
        parts.append(_literal(item.what.strip()))
    if item.touched:
        document = _literal(_file_name(item.touched.rel_path))
        parts.append(wording.text("case_page.box.findings_see_also", document=document))
    subject = _literal(item.subject.strip())
    return (f"**{subject}:** " if subject else "") + " – ".join(parts)


def _file_name(rel_path: str) -> str:
    return rel_path.rpartition("/")[2]


def _place(place: findings_rule.Place) -> str:
    source = [_file_name(place.rel_path), date(place.date)]
    named = ", ".join(_literal(text) for text in source if text)
    return f"{_literal(place.value.strip())} ({named})"


# --- Sections -------------------------------------------------------------------------------


def _valid_snippet(
    shape: page_shape.PageShape, parts: Mapping[str, Any]
) -> dict[str, dict[str, Any]]:
    """Per part of the page: the snippet without foreign fields; a missing or invalid part
    does not occur."""
    valid: dict[str, dict[str, Any]] = {}
    for source in page_shape.WITH_SNIPPETS:
        for part in shape.snippet(source):
            value = parts.get(part.part)
            if not page_shape.missing(value, part.fields, shape.value_lists):
                valid[part.part] = page_shape.only_known(value, part.fields)[0]
    return valid


def _section(
    section: page_shape.Section,
    snippet: Mapping[str, dict[str, Any]],
    texts: Mapping[str, str | None],
    targets: Sequence[str],
) -> str | None:
    refs = targets if section.links else ()
    if section.source in page_shape.WITH_SNIPPETS:
        parts = [field_render(snippet.get(s.part, {}), s.fields) for s in section.snippet]
        content = "\n\n".join(part for part in parts if part)
        content = _without_refs(content, refs) or _still_not_captured()
    elif section.source == "script":
        content = (texts.get(section.script) or "").strip("\n")
        if not content.strip():
            if not refs:
                return None
            content = ""
    else:
        content = section.text.strip("\n")
    blocks = [f"## {section.title}", content] if content else [f"## {section.title}"]
    if refs:
        blocks.append("\n".join(f"- [[{target}]]" for target in refs))
    return "\n\n".join(blocks)


def _ref_target(existing_one: Sequence[str], from_state: Sequence[str]) -> list[str]:
    targets: list[str] = []
    for target in (*existing_one, *from_state):
        target = target.strip()
        if target.startswith("[[") and target.endswith("]]"):
            target = target[2:-2]
        if target and target not in targets:
            targets.append(target)
    return targets


def _without_refs(content: str, targets: Sequence[str]) -> str:
    """The content without lines that consist only of a link to one of the targets (the targets
    stand below anyway)."""
    if not targets:
        return content
    lines = []
    for line in content.split("\n"):
        hit = _ONLY_REF.match(line)
        if hit is None or hit[1].strip() not in targets:
            lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")


# --- Rendering of the fields ----------------------------------------------------------------


def field_render(values: Mapping[str, Any], fields: Sequence[page_shape.Field]) -> str:
    """The fields of an object in the order of the config; empty fields are missing.

    Text, value, date, period and case: with a label `- **B:** value`, otherwise as a paragraph;
    values comma-separated; texts and entries as a list, with a label below it indented;
    an entry as a line `value · B: value`.
    """
    blocks: list[tuple[bool, str]] = []  # (is list, text)
    for field in fields:
        value = values.get(field.name)
        if field.type in ("texts", "entries"):
            points = _points(value, field)
            if not points:
                continue
            if field.caption:
                lines = [f"- **{field.caption}:**", *(f"  - {p}" for p in points)]
            else:
                lines = [f"- {p}" for p in points]
            blocks.append((True, "\n".join(lines)))
        else:
            text = _single_line(value, field)
            if not text:
                continue
            if field.caption:
                blocks.append((True, f"- **{field.caption}:** {text}"))
            else:
                blocks.append((False, text))
    result = ""
    beforehand_list = False
    for items, text in blocks:
        if result:
            result += "\n" if items and beforehand_list else "\n\n"
        result += text
        beforehand_list = items
    return result


def _points(value: Any, field: page_shape.Field) -> list[str]:
    if not isinstance(value, list):
        return []
    if field.type == "texts":
        return [text.strip() for text in value if isinstance(text, str) and text.strip()]
    points = []
    for entry in value:
        if not isinstance(entry, Mapping):
            continue
        parts = []
        for under in field.subfields:
            text = _single_line(entry.get(under.name), under)
            if text:
                parts.append(f"{under.caption}: {text}" if under.caption else text)
        if parts:
            points.append(" · ".join(parts))
    return points


def _single_line(value: Any, field: page_shape.Field) -> str | None:
    """A field value as one line; `None` if it is empty."""
    if value is None:
        return None
    if field.type == "date":
        return date(value) if isinstance(value, str) and value.strip() else None
    if field.type == "period":
        return period(value) if isinstance(value, Mapping) else None
    if isinstance(value, list):
        parts = [str(t).strip() for t in value if isinstance(t, str) and t.strip()]
        return ", ".join(parts) or None
    if isinstance(value, str):
        return value.strip() or None
    return None


def date(value: str) -> str:
    """`YYYY-MM-DD` and `YYYY-MM` in the date form of the set language (`time.date`,
    `time.month`), e.g. `DD.MM.YYYY` and `MM.YYYY`; a year and anything else stay as they are."""
    value = value.strip()
    try:
        if _MONTH.fullmatch(value):
            return wording.text("time.month", time=datetime.date.fromisoformat(value + "-01"))
        if _DAY.fullmatch(value):
            return wording.text("time.date", time=datetime.date.fromisoformat(value))
    except ValueError:
        pass
    return value


def period(value: Mapping[str, Any]) -> str | None:
    """`from – to`, `from from`, `to to`; without both limits `None`."""
    from_ = (
        date(value["from"])
        if isinstance(value.get("from"), str) and value["from"].strip()
        else None
    )
    until = (
        date(value["until"])
        if isinstance(value.get("until"), str) and value["until"].strip()
        else None
    )
    if from_ and until:
        return f"{from_} – {until}"
    if from_:
        return wording.text("case_page.period_from", date=from_)
    if until:
        return wording.text("case_page.period_until", date=until)
    return None
