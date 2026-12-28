"""Self-check of the config: contradictions, missing required values and nonsense as check messages.

`check` gets the loaded config (`load.load`; file, types and limits are thus already
checked) and reports what only shows in context: required values, sources and volumes that
contradict each other, patterns without the groups the code needs, features without what they
need, the company tag, the shape of the project page and work and log folders on a network
path. Plus the warnings of loading (unknown keys). It changes nothing and reads no file; every
message is a warning for `vbkb check`.
"""

import collections
import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import catalog, rel_path_text
from vbkb.config import load, page_shape, settings

LOCAL_LOCATIONS = ("machine.work_dir", "machine.log_folder")
SKILL = ("ai.skill_initial_fill", "ai.skill_refresh")
PLACEHOLDER = "{tag}"

_PREFIX = re.compile(r"[a-z0-9-]+")


def check(
    loaded: load.Loaded, *, depth_extensions: Collection[str]
) -> tuple[domain.CheckFinding, ...]:
    """The check messages about the config, in fixed order; empty = fine.

    `depth_extensions`: the extensions for which there is a reader of the deep scan (without dot,
    lowercase).
    """
    values = loaded.values
    texts = [
        *loaded.warnings,
        *_locations(values),
        *_sources(values),
        *_volumes(values),
        *_lists(values),
        *_features(values, depth_extensions),
        *_tag(values),
        *page(values),
    ]
    warning = domain.Severity.WARNING
    return tuple(domain.CheckFinding(text=text, severity=warning) for text in texts)


def _required(name: str) -> str:
    """In the set language, like the other lines of `vbkb check`: from the core catalog, read by
    its package name (`catalog.CORE`, as `registry` does), since the config does not import the
    render layer."""
    return catalog.Catalog.of_package(catalog.CORE).text("check.required_missing", name=name)


def _enumerate(numbers: Sequence[int]) -> str:
    parts = [str(n) for n in numbers]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


# --- Locations --------------------------------------------------------------------------------


def _locations(values: Mapping[str, Any]) -> Iterator[str]:
    for name in settings.LOCATIONS:
        if not values[name].strip():
            yield _required(name)
    for name in LOCAL_LOCATIONS:
        if rel_path_text.network_path(values[name]):
            yield f"{name}: network path ({values[name]}) — must be on this machine"


# --- Sources ----------------------------------------------------------------------------------


def _sources(values: Mapping[str, Any]) -> Iterator[str]:
    sources = values["storage.sources"]
    for i, source in enumerate(sources):
        location = f"storage.sources[{i}]"
        if not source["type"].strip():
            yield _required(f"{location}.type")
        pattern = source["number_pattern"]
        if not source["only_text"]:
            if not pattern:
                if source["without_number"] != "as_case":
                    yield _required(f"{location}.number_pattern")
            elif "number" not in re.compile(pattern).groupindex:
                yield (
                    f"{location}.number_pattern: group (?P<number>…) missing — the source "
                    f"{source['type']} captures no case"
                )
        for j, rule in enumerate(source["collection_folder"]):
            if not rule["pattern"]:
                yield _required(f"{location}.collection_folder[{j}].pattern")
            elif rule["starting_at_year"] and "year" not in re.compile(rule["pattern"]).groupindex:
                yield (
                    f"{location}.collection_folder[{j}]: starting_at_year is set, but the "
                    "group (?P<year>…) is missing — starting_at_year has no effect"
                )
    yield from _duplicates(sources)
    with_text = [i for i, source in enumerate(sources) if source["only_text"]]
    if len(with_text) > 1:
        yield (
            f"storage.sources: only_text on several sources (sources {_enumerate(with_text)}) — "
            "folders without a case have exactly one collection place"
        )
    for i in with_text:
        if not sources[i]["key_prefix"]:
            yield (
                f"storage.sources[{i}]: only_text without key_prefix — the key of a unit "
                "could equal that of a case without a number"
            )
    if not with_text:
        for i, source in enumerate(sources):
            if source["without_number"] == "general":
                yield (
                    f"storage.sources[{i}].without_number: general, but no source has "
                    "only_text — the folders without a number would have no place"
                )


def _duplicates(sources: Sequence[Mapping[str, Any]]) -> Iterator[str]:
    """Type, dossier folder and list page once per source; empty values count as what the code
    inserts (dossier folder = type, page = dossier folder plus ".html", like
    `web_pages.page_name`). Folders and pages are file names: case does not matter."""
    types = [q["type"] for q in sources]
    folder = [q["dossier_folder"] or q["type"] for q in sources]
    pages = [q["page"] or (f"{o}.html" if o else "") for q, o in zip(sources, folder, strict=True)]
    yield from _duplicate("type", types, large_small=True, sequence="")
    yield from _duplicate(
        "dossier folder", folder, sequence=" — both put their dossiers in the same folder"
    )
    yield from _duplicate("page", pages, sequence=" — one list overwrites the other")


def _duplicate(
    what: str, names: Sequence[str], *, sequence: str, large_small: bool = False
) -> Iterator[str]:
    """For each name that appears at several sources, one message with the first spelling."""
    occurrence_locations: dict[str, list[int]] = collections.defaultdict(list)
    first: dict[str, str] = {}
    for i, name in enumerate(names):
        if name.strip():
            key = name if large_small else name.casefold()
            occurrence_locations[key].append(i)
            first.setdefault(key, name)
    for key, numbers in occurrence_locations.items():
        if len(numbers) > 1:
            yield (
                f"storage.sources: {what} „{first[key]}“ duplicated "
                f"(sources {_enumerate(numbers)}){sequence}"
            )


# --- Volumes ----------------------------------------------------------------------------------


def _volumes(values: Mapping[str, Any]) -> Iterator[str]:
    volumes = values["machine.volumes"]
    sources = values["storage.sources"]
    for i, volume in enumerate(volumes):
        for field in ("type", "path"):
            if not volume[field].strip():
                yield _required(f"machine.volumes[{i}].{field}")
    per_type: dict[str, list[int]] = collections.defaultdict(list)
    for i, volume in enumerate(volumes):
        if volume["type"].strip():
            per_type[volume["type"]].append(i)
    text_types = {q["type"] for q in sources if q["only_text"]}
    general_from_other = any(
        q["without_number"] == "general" and not q["only_text"] for q in sources
    )
    for source in sources:
        kind = source["type"]
        if not kind.strip() or kind in per_type:
            continue
        if source["only_text"] and general_from_other:
            continue
        yield _required(f"machine.volumes ({kind})")
    for kind, numbers in per_type.items():
        if len(numbers) < 2:
            continue
        if kind not in text_types:
            yield (
                f"machine.volumes: several drives of type {kind} (entries "
                f"{_enumerate(numbers)}) — several are only allowed for the source with only_text"
            )
            continue
        for i in numbers[1:]:
            if not volumes[i]["name"].strip():
                yield (
                    f"machine.volumes[{i}]: name missing — required from the second drive of "
                    f"type {kind} (the units are named „<name> – <folder>“)"
                )


# --- Further lists ----------------------------------------------------------------------------


def _lists(values: Mapping[str, Any]) -> Iterator[str]:
    for i, phase in enumerate(values["read.phases"]):
        if not phase["abbreviation"].strip():
            yield _required(f"read.phases[{i}].abbreviation")
    for i, column in enumerate(values["dossier.list_columns"]):
        if not column["field"].strip():
            yield _required(f"dossier.list_columns[{i}].field")
    parts = {
        snippet["part"]
        for section in values["dossier.page"]
        if section["source"] in page_shape.WITH_SNIPPETS
        for snippet in section["snippet"]
    }
    for i, order in enumerate(values["dossier.refill"]):
        if not order["part"].strip():
            yield _required(f"dossier.refill[{i}].part")
        elif order["part"] == "header":
            if not values["dossier.header_fields"]:
                yield (
                    f"dossier.refill[{i}]: dossier.header_fields is empty — the entry has no effect"
                )
        elif order["part"] not in parts:
            yield (
                f"dossier.refill[{i}]: dossier.page has no part „{order['part']}“ — the entry "
                "has no effect"
            )
    if (
        not values["read.core_documents"]
        and values["ai.connector"]
        and any(not source["only_text"] for source in values["storage.sources"])
        and any(section["source"] == "ai" for section in values["dossier.page"])
    ):
        yield (
            "read.core_documents is empty — new documents do not lead to an update of the dossiers"
        )


# --- Features ---------------------------------------------------------------------------------


def _features(values: Mapping[str, Any], depth_extensions: Collection[str]) -> Iterator[str]:
    without_reader = [
        extension
        for extension in dict.fromkeys(
            e.strip().lstrip(".").lower() for e in values["features.deep_scan.extensions"]
        )
        if extension and extension not in depth_extensions
    ]
    if without_reader:
        yield (
            f"features.deep_scan.extensions: no reader for {', '.join(without_reader)} — these "
            "files are skipped in the deep scan"
        )
    if values["features.full_text.enabled"] and not values["features.deep_scan.enabled"]:
        yield (
            "features.full_text.enabled is on, but features.deep_scan.enabled is off — the "
            "full text never runs"
        )
    if values["features.quote_search.enabled"]:
        for name in ("features.quote_search.from", "features.quote_search.to"):
            if not values[name].strip():
                yield _required(name)
    if values["features.parties.enabled"]:
        if not values["features.parties.template"].strip():
            yield _required("features.parties.template")
        yield from party_fields(values)


# --- Company tag ------------------------------------------------------------------------------


def _tag(values: Mapping[str, Any]) -> Iterator[str]:
    tag = values["company.tag"]
    if tag and not _PREFIX.fullmatch(tag):
        yield (
            f"company.tag: „{tag}“ is not a valid skill prefix (only "
            "lowercase letters, digits and hyphens)"
        )
    if tag:
        return
    need = [
        *(SKILL if values["ai.connector"] else ()),
        *(("features.parties.template",) if values["features.parties.enabled"] else ()),
    ]
    for name in need:
        if PLACEHOLDER in values[name]:
            yield (
                f"{name} contains {PLACEHOLDER}, but company.tag is empty — the name becomes "
                f"„{values[name].replace(PLACEHOLDER, '')}“"
            )


# --- Project page and parties list ------------------------------------------------------------


def party_fields(values: Mapping[str, Any]) -> tuple[str, ...]:
    """The check rules of the fields of the parties list."""
    value_lists = {items["name"]: items["values"] for items in values["dossier.value_lists"]}
    return page_shape.party_field_check(values["features.parties.fields"], value_lists)


def page(values: Mapping[str, Any]) -> tuple[str, ...]:
    """The check rules of the project page as in the run; the shape reads only values."""
    start = settings.Start(config=Path(), memory=Path(), work_dir=Path(), log_folder=Path())
    return page_shape.shape(settings.Settings(start=start, _values=values)).error
