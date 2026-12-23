"""Playback of the AI recording: replacement for `claude` that assigns each job the matching
recorded answer — by dossier and task type, not by order.

The recording (one folder per call with `auftrag.txt`, `stdout.txt`, `aufruf.json`, and for a
dossier session `dateien/`) comes from the old program: other jobs, partly other answer shapes.
Playback therefore recognizes type and dossier from the new job and maps the old answer onto
the fields the new job names:

- **Documents** (`# Read documents`): per `### Entry <n>` the recorded facts of that document as
  lines under `=== <n>`, only the lines the job names (old date marks `K<n>` become the date that
  stood behind the mark in the old excerpt). The job names no checksum: the document is found by
  its `Path:`, in the recording by `Pfad:`. The recording has no keywords: if the job asks for
  some, an empty line comes back. A document without a recording is missing in the answer.
- **Read amounts** (`# Read amounts`): per entry the recorded re-reading of the amounts
  (`Du liest Beträge nach`), also as lines and found by the path; if the old job of the amounts
  has none, the one from the recorded documents applies.
- **Key facts** (`# Key facts for “<folder>”`): the old answer `{<part>: …, "unsicher"}`
  as lines, a block `=== <part>` per part with only the fields of the job, then
  `=== uncertain` with a line `point: …` per point; empty values have no line.
- **Dossier session** (`# Initial fill|Update|Refill of the dossier for case <no.>`): the
  recorded parts `_Parts\\<part>.json` as lines, a block `=== <part>` per part (also `header`)
  with only the fields of the job; a part without a recording is missing in the answer.
- **Parties** (`# Parties for case <no.>`): the old list `neu` as lines, a block `=== party` per
  entry with only the fields of the job (the old field `rollen` becomes `role`, unless the job
  names `rollen` itself), then the contradictions under `=== contradictions`, if any.

Mapping fields means: foreign fields drop, terms only from the allowed list, dates only as ISO
dates (year, year-month or full date); empty values stay as they were. If no call matches,
playback answers with an AI error.

Control in the playback folder: `playback.json` (`recorded`, `mode` `normal` or `limit`,
`reset` in seconds since 1970). In mode `limit` it reports the 5-hour window as full
(rejected, with reset) like `claude`, without an answer. Every call leaves a transcript under
`calls\\` (type, key, sources, missing paths, dropped fields, arguments).

Call (from the stand-in `bin/claude`, see `stand_in`): `python -I -X utf8 playback.py <folder>
<arguments …>`, the
job on standard input. Standard library only.
"""

import itertools
import json
import os
import re
import sys
from pathlib import Path

try:
    from tests.environment import stand_in
except ImportError:  # as a process (`python -I playback.py`) the package `tests` is not there
    stand_in = None  # only `setup` needs it, and that runs in the test, not in the process

CONTROL = "playback.json"
INDEX = "index.json"
NORMAL = "normal"
LIMIT = "limit"
LIMIT_TEXT = "You've hit your 5-hour limit"
NONE_ANSWER = "Wiedergabe: kein Aufruf der Aufzeichnung passt zu diesem Auftrag"

_NEW_ENTRY = re.compile(r"^### Entry (\d+)\nPath: (.*)$", re.M)
_ANSWER_LINE = re.compile(r"^(\w+): <", re.M)  # the lines the job names in its answer section
_OLD_ENTRY = re.compile(r"^### ([0-9a-f]{64})\s*$", re.M)
_OLD_PATH = re.compile(r"^Pfad: (.*)$", re.M)
_MARK = re.compile(r"\[(K\d+)\]\s*(\d{1,2}\.\d{1,2}\.\d{2,4}|\d{4}-\d{2}-\d{2})")
_ONLY_MARK = re.compile(r"K\d+")
_DATE = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?")
_SECTION = re.compile(r"^### `(\w+)` — .*$", re.M)  # dossier session and key facts: the part
_FIELD = re.compile(r"^(?P<indent> *)- (?P<name>\w+) \((?P<remainder>.*)$")
_TYPES = (
    ("text)", "text"),
    ("list of texts)", "texts"),
    ("date (", "date"),
    ("period with", "period"),
    ("one term", "value"),
    ("list of terms", "values"),
    ("number of another case", "case"),
    ("list of entries", "entries"),
)
_ALLOWED = " — allowed terms: "
_NONE = " — no terms allowed"
# old party field names → new ones (config field; only if the job does not name it)
_RENAME = {"rollen": "role"}

# --- Recording old (German) → new (English) -------------------------------------------------
# Here a read recording is brought into the form of the new code (only `_RENAME` besides this).
# Only what the core defines is translated (answer shape, fields of the facts, header of the
# dossier); names from the company's config (parts, fields of the page shape and of the parties,
# location field) stay as they are. Derived from `_logs\golden_master\aufzeichnung\ki`. An entry
# is `new` or `(new, mapping of the subfields)`; `*` applies to every unnamed field with an object.
_AMOUNT = {"art": "type", "wert": "value", "netto": "net"}
_FACTS = {
    "dokumentart": "document_type",
    "dokumentdatum": "document_date",
    "bezug": "reference",
    "termine": (
        "appointments",
        {"art": "type", "von": "from", "bis": "until", "aenderung": "change", "was": "what"},
    ),
    "beteiligte": ("parties", {"rolle": "role", "anschrift": "postal_address"}),
    "nummern": ("numbers", {"art": "type", "wert": "value"}),
    "betraege": ("amounts", _AMOUNT),
    "leistung": "performance",
    # location field, name from the config
    "*": {"strasse": "street", "plz": "postal_code", "ort": "location"},
}
_OLD_NAMES = {
    "documents": {"angaben": ("facts", _FACTS)},  # per checksum
    "amounts": _AMOUNT,  # per amount
    "key_facts": {"unsicher": "uncertain"},
    "parties": {"neu": "parties", "widersprueche": "contradictions"},
}
_RECORDED_FILES = "dateien"  # folder of the dossier session in the call
_OLD_PARTS = {"kopf": "header"}  # file names of the recorded parts


def _renamed(value, names: dict):
    if isinstance(value, list):
        return [_renamed(v, names) for v in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for old, content in value.items():
        new = names.get(old, old)
        if isinstance(new, tuple):
            new, under = new
            content = _renamed(content, under)
        elif old not in names and "*" in names and isinstance(content, dict):
            content = _renamed(content, names["*"])
        result[new] = content
    return result


def from_recording(kind: str, value):
    """A recorded answer (or its entry or part name for `part`) in the form of the new code."""
    if kind == "part":
        return _OLD_PARTS.get(value, value)
    return _renamed(value, _OLD_NAMES[kind])


# --- Setup (in the test or in the acceptance script) -----------------------------------------


def setup(folder: Path, recorded: Path, *, python: str | None = None) -> Path:
    """Creates the stand-in `folder/bin/claude` (`claude.cmd` under Windows) and the control;
    returns the `bin` folder."""
    folder = Path(folder)
    (folder / "calls").mkdir(parents=True, exist_ok=True)
    stand_in.write(folder / "bin", "claude", Path(__file__).resolve(), str(folder), python=python)
    control_write(folder, {"recorded": str(recorded), "mode": NORMAL})
    return folder / "bin"


def control_write(folder: Path, values: dict) -> None:
    file = Path(folder) / CONTROL
    old = json.loads(file.read_text("utf-8")) if file.exists() else {}
    old.update(values)
    file.write_text(json.dumps(old, ensure_ascii=False, indent=2), "utf-8")


def transcripts(folder: Path) -> list[dict]:
    return [
        json.loads(d.read_text("utf-8")) for d in sorted((Path(folder) / "calls").glob("*.json"))
    ]


# --- Index of the recording -------------------------------------------------------------------


def _result_text(stdout: str) -> str | None:
    for line in reversed(stdout.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            text = event.get("result")
            return text if isinstance(text, str) else None
    return None


def _json_from(text: str | None):
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0]
    beginning, end = raw.find("{"), raw.rfind("}")
    if beginning < 0 or end < beginning:
        return None
    try:
        return json.loads(raw[beginning : end + 1])
    except ValueError:
        return None


def _iso(date: str) -> str | None:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return date
    day, month, year = date.split(".")
    if len(year) == 2:
        year = f"20{year}"
    if len(year) != 4:
        return None
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _mark_resolve(value, marks: dict[str, str]):
    if isinstance(value, str) and _ONLY_MARK.fullmatch(value.strip()):
        return marks.get(value.strip())
    if isinstance(value, list):
        return [_mark_resolve(w, marks) for w in value]
    if isinstance(value, dict):
        return {k: _mark_resolve(v, marks) for k, v in value.items()}
    return value


def _old_ones_entries(job: str) -> dict[str, str]:
    """Per checksum the text of its entry in the old job."""
    places = list(_OLD_ENTRY.finditer(job))
    return {
        hit.group(1): job[hit.end() : (places[i + 1].start() if i + 1 < len(places) else len(job))]
        for i, hit in enumerate(places)
    }


def _old_path(text: str) -> str | None:
    """The path in an entry of the old job."""
    hit = _OLD_PATH.search(text)
    return hit.group(1).strip() if hit else None


def index_build(recorded: Path) -> dict:
    """Orders the calls of the recording by type and key; later ones take precedence."""
    index: dict = {
        "facts": {},
        "amounts": {},
        "key_facts": {},
        "dossier": {},
        "parties": {},
    }
    for folder in sorted(Path(recorded).iterdir()):
        if not (folder / "auftrag.txt").is_file():
            continue
        job = (folder / "auftrag.txt").read_text("utf-8", errors="replace")
        stdout = (folder / "stdout.txt").read_text("utf-8", errors="replace")
        answer = _json_from(_result_text(stdout))
        name = folder.name
        beginning = job.lstrip()[:200]
        if beginning.startswith("Unten stehen Einträge aus der Akte") and isinstance(answer, dict):
            for total, text in _old_ones_entries(job).items():
                entry = from_recording("documents", answer.get(total))
                if isinstance(entry, dict) and isinstance(entry.get("facts"), dict):
                    marks = {m.group(1): _iso(m.group(2)) for m in _MARK.finditer(text)}
                    index["facts"][total] = {
                        "facts": _mark_resolve(entry["facts"], marks),
                        "source": name,
                        "rel_path": _old_path(text),
                        "text": text,
                    }
        elif beginning.startswith("Du liest Beträge nach") and isinstance(answer, dict):
            texts = _old_ones_entries(job)
            for total, items in answer.items():
                if isinstance(items, list):
                    text = texts.get(total, "")
                    index["amounts"][total] = {
                        "amounts": from_recording("amounts", items),
                        "source": name,
                        "rel_path": _old_path(text),
                        "text": text,
                    }
        elif beginning.startswith("Du schreibst die Grundangaben"):
            hit = re.search(r"Ordner „(.+?)“", beginning)
            if hit:
                index["key_facts"][hit.group(1)] = name
        elif beginning.startswith("Wende Stufe 2"):
            hit = re.search(r"Nummernkern (\S+)", beginning)
            if hit:
                index["dossier"][hit.group(1)] = name
        elif beginning.startswith("Du stellst die Beteiligten"):
            hit = re.search(r"Nummernkern (\S+)", beginning)
            if hit:
                index["parties"][hit.group(1)] = name
    for total, entry in index["amounts"].items():
        if entry["rel_path"] is None and total in index["facts"]:
            entry.update({key: index["facts"][total][key] for key in ("rel_path", "text")})
    return index


def index_load(folder: Path, recorded: Path) -> dict:
    file = Path(folder) / INDEX
    if file.exists():
        return json.loads(file.read_text("utf-8"))
    index = index_build(recorded)
    between = file.with_name(f"{INDEX}.{os.getpid()}")
    between.write_text(json.dumps(index, ensure_ascii=False), "utf-8")
    os.replace(between, file)
    return index


# --- Fields of the new job ----------------------------------------------------------------------


def field_read(lines: list[str]) -> list[dict]:
    """The fields from the lines of a field description (indented subfields)."""
    root: list[dict] = []
    stack: list[tuple[int, list[dict]]] = [(-1, root)]
    for line in lines:
        hit = _FIELD.match(line)
        if hit is None:
            continue
        remainder = hit.group("remainder")
        kind = next((a for beginning, a in _TYPES if remainder.startswith(beginning)), "text")
        allowed = None
        if _ALLOWED in remainder:
            allowed = [b.strip() for b in remainder.split(_ALLOWED, 1)[1].split(", ")]
        elif remainder.endswith(_NONE):
            allowed = []
        field = {"name": hit.group("name"), "type": kind, "allowed": allowed, "under": []}
        indent = len(hit.group("indent"))
        while stack[-1][0] >= indent:
            stack.pop()
        stack[-1][1].append(field)
        stack.append((indent, field["under"]))
    return root


def _field_lines(text: str, beginning: int) -> list[str]:
    """The field lines from `beginning` on: after "Felder:" or the heading until the blank line."""
    lines = text[beginning:].splitlines()
    result: list[str] = []
    begin = False
    for line in lines[1:]:
        if _FIELD.match(line):
            begin = True
            result.append(line)
        elif begin and not line.strip():
            break
        elif begin:
            result.append(line)
    return result


def sections(job: str) -> dict[str, list[dict]]:
    """Per part (`### `<part>` — …`) its fields."""
    return {
        hit.group(1): field_read(_field_lines(job, hit.start())) for hit in _SECTION.finditer(job)
    }


_REL_PATH = object()  # value drops


def map_fields(value, fields: list[dict], rel_path: str, dropped: list[str]):
    """Only the fields of the job, terms from the list, dates as ISO dates (year, year-month or full
    date); empty values (`null`, `""`, `[]`, `{}`) stay as they were."""
    if not isinstance(value, dict):
        dropped.append(f"{rel_path or '.'}: kein Objekt")
        return {}
    to_name = {f["name"]: f for f in fields}
    result = {}
    for name, content in value.items():
        field = to_name.get(name)
        if field is None:
            dropped.append(f"{rel_path}{name}")
            continue
        new = _a_field(content, field, f"{rel_path}{name}", dropped)
        if new is not _REL_PATH:
            result[name] = new
    return result


def _term(content, allowed):
    if not isinstance(content, str) or not content.strip():
        return None
    if allowed is None:
        return content.strip()
    for term in allowed:
        if term.casefold() == content.strip().casefold():
            return term
    return None


def _date(content):
    if isinstance(content, str) and _DATE.fullmatch(content.strip()):
        return content.strip()
    return None


def _a_field(content, field: dict, rel_path: str, dropped: list[str]):
    kind = field["type"]
    if content is None or content in ("", [], {}):
        return content
    if kind in ("text", "case"):
        if isinstance(content, (int, float)) and not isinstance(content, bool):
            return str(content)
        return content if isinstance(content, str) else _rel_path(rel_path, dropped)
    if kind == "texts":
        items = content if isinstance(content, list) else [content]
        texts = [t for t in items if isinstance(t, str)]
        if len(texts) < len(items):
            dropped.append(f"{rel_path}: {len(items) - len(texts)} kein Text")
        return texts if texts or not items else _REL_PATH
    if kind == "date":
        return _date(content) or _rel_path(f"{rel_path}={content!r}", dropped)
    if kind == "period":
        if not isinstance(content, dict):
            return _rel_path(rel_path, dropped)
        room = {k: d for k in ("from", "until") if (d := _date(content.get(k))) is not None}
        if len(room) < len([k for k in content if content[k] not in (None, "")]):
            dropped.append(f"{rel_path}: Teil des Zeitraums")
        return room or _REL_PATH
    if kind == "value":
        return _term(content, field["allowed"]) or _rel_path(f"{rel_path}={content!r}", dropped)
    if kind == "values":
        items = content if isinstance(content, list) else [content]
        terms = [b for b in (_term(x, field["allowed"]) for x in items) if b is not None]
        if len(terms) < len(items):
            dropped.append(f"{rel_path}: {len(items) - len(terms)} Begriff(e) nicht erlaubt")
        return terms or _REL_PATH
    if kind == "entries":
        items = content if isinstance(content, list) else [content]
        entries = []
        for number, entry in enumerate(items):
            new = map_fields(entry, field["under"], f"{rel_path}[{number}].", dropped)
            if new or entry == {}:
                entries.append(new)
        return entries or _REL_PATH
    return content


def _rel_path(rel_path: str, dropped: list[str]):
    dropped.append(rel_path)
    return _REL_PATH


# --- Documents: answer in lines ---------------------------------------------------------------

_LISTS = {
    "appointments": ("appointment", ("type", "from", "until", "change", "what")),
    "parties": ("party", ("role", "name", "postal_address")),
    "numbers": ("number", ("type", "value")),
    "amounts": ("amount", ("type", "value", "net")),
    "criteria": ("criterion", ("type", "value")),
    "revokes": ("revokes", ("group", "type", "value")),
}
_PLACE = ("street", "postal_code", "location")


def _part(value) -> str:
    """A value as part of a line: folded, without the separator."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return " ".join(str(value).replace("|", "/").split())


def in_lines(entries: dict[int, dict]) -> str:
    """The answer in lines: per number the keywords (`keywords`) and facts in the form of the
    data. A number that is not there is omitted."""
    lines = []
    for number, data in entries.items():
        lines.append(f"=== {number}")
        for key, value in data.items():
            if key == "keywords":
                lines.append(f"keywords: {' | '.join(map(_part, value))}".rstrip())
            elif key in _LISTS:
                name, parts = _LISTS[key]
                for item in value or []:
                    lines.append(f"{name}: " + " | ".join(_part(item.get(p)) for p in parts))
            elif isinstance(value, dict):
                lines.append(f"{key}: " + " | ".join(_part(value.get(p)) for p in _PLACE))
            elif value not in (None, ""):
                lines.append(f"{key}: {_part(value)}")
    return "\n".join([*lines, "=== end"])


def _only_asked(facts: dict, job: str, dropped: list[str]) -> dict:
    """The facts whose line the answer section of the job names."""
    names = set(_ANSWER_LINE.findall(job.split("\n## Answer\n", 1)[-1].split("\n## Entries", 1)[0]))
    result = {}
    for key, value in facts.items():
        if (_LISTS[key][0] if key in _LISTS else key) in names:
            result[key] = value
        else:
            dropped.append(key)
    return result


# --- Key facts, dossier session and parties: answer in named blocks ---------------------------


def in_blocks(
    parts: dict[str, dict], fields: dict[str, list[dict]], uncertain: list[str] | None = None
) -> str:
    """The answer in lines: per part (with its `fields` from `sections`) a block, then the
    uncertain points (`None`: without their block)."""
    lines = []
    for part, content in parts.items():
        lines.append(f"=== {part}")
        for field in fields[part]:
            lines += _field_as_lines(field, content.get(field["name"]))
    if uncertain is not None:
        lines += ["=== uncertain", *(f"point: {' '.join(point.split())}" for point in uncertain)]
    return "\n".join([*lines, "=== end"])


def party_field_lines(job: str) -> list[str]:
    """The lines of the fields per party in the job."""
    start = job.find("## Fields per party")
    return _field_lines(job, start) if start >= 0 else []


def in_party_blocks(parties: list[dict], fields: list[dict], contradictions: list[str]) -> str:
    """The answer in lines: a block per party, then the contradictions, if any."""
    lines = []
    for party in parties:
        lines.append("=== party")
        for field in fields:
            lines += _field_as_lines(field, party.get(field["name"]))
    if contradictions:
        lines.append("=== contradictions")
        lines += [f"point: {' '.join(sentence.split())}" for sentence in contradictions]
    return "\n".join([*lines, "=== end"])


def _field_as_lines(field: dict, value) -> list[str]:
    if value in (None, "", [], {}):
        return []
    kind = field["type"]
    if kind == "text":
        texts = value.splitlines()
    elif kind == "texts":
        texts = [" ".join(text.split()) for text in value]
    elif kind == "entries":
        texts = [
            " | ".join(p for sub in field["under"] for p in _places(sub, entry.get(sub["name"])))
            for entry in value
        ]
    else:
        texts = [" | ".join(_places(field, value))]
    return [f"{field['name']}: {text}" for text in texts if text.strip(" |")]


def _places(field: dict, value) -> list[str]:
    """A value as the places of a line: a period takes two, a list is separated with `;`."""
    if field["type"] == "period":
        return [_part((value or {}).get(key)) for key in ("from", "until")]
    if field["type"] in ("texts", "values"):
        return ["; ".join(map(_part, value or []))]
    return [_part(value)]


def new_entries(job: str) -> list[tuple[int, str, str]]:
    """Number, path and text of the entries of a documents job or a job of the amounts."""
    places = list(_NEW_ENTRY.finditer(job))
    ends = [hit.start() for hit in places[1:]] + [len(job)]
    return [
        (int(hit[1]), hit[2].strip(), job[hit.end() : end])
        for hit, end in zip(places, ends, strict=True)
    ]


def _recorded(entries: dict, rel_path: str, text: str) -> dict | None:
    """The entry of a document in a part of the index. If several cases have the same path, the
    one whose text shares the most words."""
    candidates = [f for f in entries.values() if f["rel_path"] == rel_path]
    words = set(re.findall(r"\w+", text))
    return max(
        candidates,
        key=lambda f: len(words & set(re.findall(r"\w+", f["text"]))),
        default=None,
    )


# --- Answer per type ----------------------------------------------------------------------


def _folder_answer(recorded: Path, name: str) -> dict | None:
    return _json_from(_result_text((recorded / name / "stdout.txt").read_text("utf-8")))


def answers(job: str, index: dict, recorded: Path) -> dict:
    """The answer to a job: `text` (or empty), `sources`, `type`, `key`, `missing`, `dropped`."""
    header = job.lstrip().splitlines()[0] if job.strip() else ""
    dropped: list[str] = []
    result = {"type": "?", "key": None, "sources": [], "missing": [], "text": None}

    if header.startswith("# Read documents"):
        result["type"] = "documents"
        keywords = "\n## Keywords\n" in job
        facts = "\n## Facts\n" in job
        answer = {}
        for number, rel_path, text in new_entries(job):
            entry = {"keywords": []} if keywords else {}
            if facts:
                find = _recorded(index["facts"], rel_path, text)
                if find is None:
                    result["missing"].append(rel_path)
                    continue
                result["sources"].append(find["source"])
                entry.update(_only_asked(find["facts"], job, dropped))
            answer[number] = entry
        result["text"] = in_lines(answer)

    elif header.startswith("# Read amounts"):
        result["type"] = "amounts"
        answer = {}
        for number, rel_path, text in new_entries(job):
            look_up = _recorded(index["amounts"], rel_path, text)
            if look_up is None:
                result["missing"].append(rel_path)
                continue
            result["sources"].append(look_up["source"])
            answer[number] = {"amounts": look_up["amounts"]}
        result["text"] = in_lines(answer)

    elif header.startswith("# Key facts for “"):
        result["type"] = "key_facts"
        folder_name = header[len("# Key facts for “") :].rstrip("” ")
        result["key"] = folder_name
        source = index["key_facts"].get(folder_name)
        old = from_recording("key_facts", _folder_answer(recorded, source) if source else None)
        if isinstance(old, dict):
            result["sources"].append(source)
            parts = {
                part: map_fields(old.get(part, {}), fields, f"{part}.", dropped)
                for part, fields in sections(job).items()
            }
            uncertain = [p for p in old.get("uncertain", []) if isinstance(p, str)]
            result["text"] = in_blocks(parts, sections(job), uncertain)

    elif hit := re.match(
        r"# (Initial fill|Update|Refill) of the dossier for case (\S+)",
        header,
    ):
        result["type"] = hit.group(1).lower().replace(" ", "_")
        number = hit.group(2)
        result["key"] = number
        source = index["dossier"].get(number)
        if source:
            result["sources"].append(source)
            parts_old = {
                from_recording("part", d.stem): d
                for d in (recorded / source / _RECORDED_FILES).rglob("*.json")
            }
            parts = {}
            for part, fields in sections(job).items():
                if part not in parts_old:
                    result["missing"].append(part)
                    continue
                old = json.loads(parts_old[part].read_text("utf-8-sig"))
                parts[part] = map_fields(old, fields, f"{part}.", dropped)
            result["text"] = in_blocks(parts, sections(job))

    elif hit := re.match(r"# Parties for case (\S+)", header):
        result["type"] = "parties"
        number = hit.group(1)
        result["key"] = number
        source = index["parties"].get(number)
        old = from_recording("parties", _folder_answer(recorded, source) if source else None)
        if isinstance(old, dict):
            result["sources"].append(source)
            fields = field_read(party_field_lines(job))
            items = []
            names = {f["name"] for f in fields}
            # renamed only if the job does not name the old field itself
            rename = {old_: new_ for old_, new_ in _RENAME.items() if old_ not in names}
            for number_, entry in enumerate(old.get("parties", [])):
                if isinstance(entry, dict):
                    entry = {rename.get(k, k): v for k, v in entry.items()}
                new = map_fields(entry, fields, f"parties[{number_}].", dropped)
                if new:
                    items.append(new)
            contradictions = [w for w in old.get("contradictions", []) if isinstance(w, str)]
            result["text"] = in_party_blocks(items, fields, contradictions)

    result["dropped"] = dropped
    return result


# --- Output like `claude -p --output-format stream-json` -------------------------------------


def _event(**values) -> str:
    return json.dumps(values, ensure_ascii=False)


def output(text: str | None, recorded: Path, sources: list[str]) -> tuple[str, int]:
    """The output: window events of the last source, then the result line."""
    lines = []
    result = {"type": "result", "subtype": "success", "num_turns": 1}
    if sources:
        stdout = (recorded / sources[-1] / "stdout.txt").read_text("utf-8")
        for line in stdout.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            if event.get("type") == "rate_limit_event":
                lines.append(line)
            elif event.get("type") == "result":
                result.update({k: event[k] for k in ("usage", "total_cost_usd") if k in event})
    if text is None:
        result.update(is_error=True, result=NONE_ANSWER)
        return "\n".join([*lines, _event(**result)]) + "\n", 1
    result.update(is_error=False, result=text)
    return "\n".join([*lines, _event(**result)]) + "\n", 0


def limit_output(reset: int) -> tuple[str, int]:
    window = {"utilization": 1.0, "resetsAt": reset, "status": "rejected"}
    lines = [
        _event(
            type="rate_limit_event",
            rate_limit_info={
                "status": "rejected",
                "resetsAt": reset,
                "rateLimitType": "five_hour",
                "unifiedWindows": {"five_hour": window},
            },
        ),
        _event(
            type="result",
            subtype="success",
            is_error=True,
            num_turns=1,
            result=f"{LIMIT_TEXT} · resets later",
        ),
    ]
    return "\n".join(lines) + "\n", 1


# --- Process ----------------------------------------------------------------------------------


def _transcript(folder: Path, content: dict, job: str) -> None:
    for number in itertools.count(1):
        file = folder / "calls" / f"{number:05d}.json"
        try:
            with open(file, "x", encoding="utf-8") as disabled:
                json.dump(content, disabled, ensure_ascii=False, indent=2)
        except FileExistsError:
            continue
        file.with_suffix(".job.txt").write_text(job, "utf-8")
        return


def main(argv: list[str]) -> int:
    folder = Path(argv[0])
    arguments = argv[1:]
    raw = b"" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.buffer.read()
    job = raw.decode("utf-8", errors="replace")
    control = json.loads((folder / CONTROL).read_text("utf-8"))
    recorded = Path(control["recorded"])
    if control.get("mode") == LIMIT:
        text, return_value = limit_output(int(control["reset"]))
        content = {"mode": LIMIT, "type": None}
    else:
        index = index_load(folder, recorded)
        content = answers(job, index, recorded)
        text, return_value = output(content["text"], recorded, content["sources"])
        content = {k: v for k, v in content.items() if k != "text"}
        content["mode"] = NORMAL
        content["sources"] = sorted(set(content["sources"]))
    content.update(
        arguments=arguments,
        work_dir=os.getcwd(),
        return_value=return_value,
        job_char=len(job),
    )
    _transcript(folder, content, job)
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.flush()
    return return_value


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
