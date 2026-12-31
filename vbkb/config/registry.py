"""Registry of the config: every setting with default and type of value.

The only place for defaults; only those of foreign programs that differ per system
(`machine.tar`, `machine.soffice`) come from the foundation (`processes.DEFAULTS_BY_SYSTEM`),
and `for_system` gives the entries of another system. The defaults are neutral: no location,
no source, no feature on, no company words. Keys are dotted as in the config
(`machine.memory`); the entries of an object list stand under their part in `PARTS`.
Everything here is immutable (lists as tuples, objects as a read-only mapping). The
explanations are not here but in the core catalog (`render.wording`) under `config.<key>`,
the fields of a part under `config.part.<part>.<field>`.

Here is what reading in a case needs (including the archives) and what service and
feedback read (times, suspicion, features); further features come with their parts. Numbers
with limits: a value outside is nonsensical, the check fails.

Add-ons and the chosen AI connector bring their keys as `domain.AddonSettings`;
`entries` accepts them only if they are passed in. `ENTRIES` remains the core alone. The
object list of an add-on brings its fields itself; `fields` gives the fields of every
object list, whether from `PARTS` or from the add-on.

A default that depends on the language (month names, roles, the misc field, postal codes …)
is not here: the entry names the package of its language files (`language_defaults`), and
`default_value` takes it from `DEFAULTS` of the file of the configured language — the core from
`render/wording/<code>.py`, an add-on from its `texts/<code>.py`. There is no fallback to
another language.
"""

import dataclasses
import enum
import re
import types
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from vbkb import domain
from vbkb.base import catalog, processes


class Type(enum.StrEnum):
    """Type of a value, as the config reference names it."""

    TEXT = "text"
    PATH = "path"  # Text; `%NAME%` is resolved to the environment variable
    FIGURE = "figure"  # whole number, no yes/no
    DECIMAL = "decimal"  # also accepts whole numbers
    SWITCH = "switch"  # only true/false
    ITEMS = "list"  # list of texts
    PATTERN = "pattern"  # regular expression, must compile; empty = none
    SELECTION = "selection"  # only the allowed words
    OBJECT = "object"  # list of objects with the fields of a part
    FIGURE_LIST = "figure_list"  # list of whole numbers
    DAY = "day"  # Text; one day as YYYY-MM-DD, empty = none
    DATA_LIST = "data_list"  # list of days as YYYY-MM-DD
    DATE_PATTERNS = "date_patterns"  # list of regular expressions for a date, see `MONTH_NAME`


# In a date form (`Type.DATE_PATTERNS`) the place of the month names; groups `day`, `year` and
# either `month` (number) or `month_name`.
MONTH_NAME = "{month_name}"


@dataclass(frozen=True)
class Entry:
    """A setting: type, default; for a selection the words, for object lists the part with
    its fields, for numbers and number lists the allowed limits (inclusive; outside, the value
    is nonsensical, except the single values in `also_allowed`). The object list of an
    add-on has no part in `PARTS`, it carries its fields itself (`own_fields`); both are read
    via `fields`. `private`: the value never goes onto the page of the customization in memory
    (blocklists, lists of who may ask, login names, addresses, the secrets file); it names the
    setting as set, without the value — on a field of an object list only that field."""

    type: Type
    default: Any
    selection: tuple[str, ...] = ()
    part: str | None = None
    smallest: float | None = None
    largest: float | None = None
    also_allowed: tuple[float, ...] = ()
    own_fields: Mapping[str, "Entry"] | None = None
    # Package of the language files whose `DEFAULTS` holds the default; then `default` is None.
    language_defaults: str = ""
    private: bool = False


def _fixed(value: Any) -> Any:
    """Lists become tuples, objects read-only mappings, also nested."""
    if isinstance(value, Mapping):
        return types.MappingProxyType({k: _fixed(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_fixed(v) for v in value)
    return value


def _e(kind: Type, default: Any, **further: Any) -> Entry:
    return Entry(type=kind, default=_fixed(default), **further)


def _text(default: str) -> Entry:
    return _e(Type.TEXT, default)


def _path(default: str) -> Entry:
    return _e(Type.PATH, default)


def _figure(default: int, **limits: float) -> Entry:
    return _e(Type.FIGURE, default, **limits)


def _comma(default: float, **limits: float) -> Entry:
    return _e(Type.DECIMAL, default, **limits)


def _figures(default: list[int], **limits: float) -> Entry:
    return _e(Type.FIGURE_LIST, default, **limits)


def _day() -> Entry:
    return _e(Type.DAY, "")


def _data() -> Entry:
    return _e(Type.DATA_LIST, [])


def _switch(default: bool) -> Entry:
    return _e(Type.SWITCH, default)


def _list(default: list[str]) -> Entry:
    return _e(Type.ITEMS, default)


def _pattern() -> Entry:
    return _e(Type.PATTERN, "")


def _objects(part: str, default: list[dict[str, Any]]) -> Entry:
    return _e(Type.OBJECT, default, part=part)


def _by_language(kind: Type, **further: Any) -> Entry:
    """A setting whose default comes from `DEFAULTS` of the core language file."""
    return Entry(type=kind, default=None, language_defaults=catalog.CORE, **further)


def default_value(name: str, entry: Entry, language: str) -> Any:
    """The default of a setting in `language`: fixed, or from `DEFAULTS` of the language file
    of its package (`language_defaults`). `LookupError` if the language file or its key is
    missing — never the value of another language."""
    if not entry.language_defaults:
        return entry.default
    file = catalog.language_files(entry.language_defaults).get(language)
    defaults = getattr(file, "DEFAULTS", {}) if file is not None else {}
    if name not in defaults:
        raise LookupError(
            f"{name}: no default in the language file {language} "
            f"({entry.language_defaults}, DEFAULTS)"
        )
    return _fixed(defaults[name])


# --- Parts of the object lists ----------------------------------------------------------------

_PARTS: dict[str, dict[str, Entry]] = {
    "volume": {
        "type": _text(""),
        "path": _path(""),
        "name": _text(""),
    },
    "source": {
        "type": _text(""),
        "dossier_folder": _text(""),
        "page": _text(""),
        "icon": _text(""),
        "number_pattern": _pattern(),
        "name_underscores": _switch(False),
        "key_prefix": _text(""),
        "order": _figure(0),
        "without_number": _e(Type.SELECTION, "omit", selection=("omit", "as_case", "general")),
        "only_text": _switch(False),
        "exclude": _e(Type.ITEMS, [], private=True),
        "collection_folder": _objects("collection_folder", []),
    },
    "collection_folder": {
        "pattern": _pattern(),
        "depth": _figure(1),
        "only_known": _switch(False),
        "starting_at_year": _figure(0),
    },
    "lock": {
        "type": _text(""),
        "rel_path": _text(""),
        "identifier": _text(""),
    },
    "phase": {
        "abbreviation": _text(""),
        "words": _list([]),
    },
    "section": {
        "title": _text(""),
        "source": _text(""),
        "snippet": _objects("snippet", []),
        "script": _text(""),
        "text": _text(""),
        "links": _switch(False),
    },
    "snippet": {
        "part": _text(""),
        "instruction": _text(""),
        "update": _switch(True),
        "fields": _objects("field", []),
    },
    "field": {
        "name": _text(""),
        "type": _text(""),
        "value_list": _text(""),
        "instruction": _text(""),
        "caption": _text(""),
        "header": _switch(False),
        "subfields": _objects("field", []),
    },
    "value_list": {
        "name": _text(""),
        "values": _list([]),
    },
    "required_facts": {
        "type": _text(""),
        "facts": _list([]),
    },
    "list_column": {
        "field": _text(""),
        "title": _text(""),
        "filter": _switch(False),
    },
    "refill": {
        "part": _text(""),
        "mark": _text(""),
    },
}

# --- Settings ---------------------------------------------------------------------------------

_READ_LIST: dict[str, list[str]] = {
    "always_ingest": [],
    "series_folder": [],
    "never_series_file_word": [],
    "series_file_word": [],
    "core_documents": [],
    "protocol_folder": [],
    "image_folder": [],
    "own_tasks_extensions": [],
    "mail_extensions": ["msg", "eml"],
    "ignore_file_names": ["thumbs.db"],
}

_ENTRIES: dict[str, Entry] = {
    "language": _e(Type.SELECTION, "en", selection=catalog.languages()),
    # 1 Company
    "company.name": _text(""),
    "company.page_title": _text(""),  # empty = text of the language (catalog, same key)
    "company.tag": _text(""),
    # 2 Machine
    "machine.memory": _path(""),
    "machine.volumes": _objects("volume", []),
    "machine.work_dir": _path(""),
    "machine.exchange": _path(""),
    "machine.log_folder": _path(""),
    "machine.log_max_mb": _figure(20),
    "machine.log_archive": _path(""),
    "machine.secrets_file": _e(Type.PATH, "", private=True),
    "machine.tesseract": _path("tesseract"),
    "machine.tessdata": _path(""),
    "machine.pdftotext": _path("pdftotext"),
    "machine.soffice": _path(processes.DEFAULT_SOFFICE),
    "machine.tar": _path(processes.DEFAULT_TAR),
    "machine.worker": _figure(0),
    "machine.admin_idle_min": _figure(30, smallest=1),
    # 3 Storage
    "storage.sources": _objects("source", []),
    "storage.blocklist": _e(Type.OBJECT, [], part="lock", private=True),
    # Only for the structure check, never for reading in. A word counts as a whole word, with `*`
    # at its end also as the beginning of one.
    "structure.office_words": _by_language(Type.ITEMS),
    "structure.template_words": _by_language(Type.ITEMS),
    # Whether and how often it runs by itself; by hand it always runs
    "structure.check_enabled": _switch(False),
    "structure.check_every_days": _figure(30, smallest=1),
    # 5 Times and tick
    "times.quiet_window_start": _figure(22, smallest=0, largest=23),
    "times.quiet_window_end": _figure(6, smallest=0, largest=23),
    "times.rest_days": _figures([5, 6], smallest=0, largest=6),
    "times.holiday": _data(),
    "times.legacy_window_start": _figure(0, smallest=0, largest=23),
    "times.legacy_window_end": _figure(0, smallest=0, largest=23),
    "times.legacy_rest_days": _figures([5, 6], smallest=0, largest=6),
    "times.tick_s": _figure(300, smallest=1),
    "times.daemon_stuck_min": _figure(60, smallest=1),
    "times.daemon_s": _figure(60, smallest=1),
    "times.wake_every_h": _figure(2, smallest=0, largest=24),
    "times.wake_free_day_every_h": _figure(2, smallest=0, largest=24),
    "times.wake_night_every_h": _figure(6, smallest=0, largest=24),
    "times.wake_window_start": _figure(8, smallest=0, largest=23),
    "times.wake_window_end": _figure(20, smallest=0, largest=23),
    "times.afterglow_min": _figure(15, smallest=0),
    "times.active_days": _figure(7, smallest=1),
    "times.overview_days": _figure(30, smallest=1),
    "times.incident_days": _figure(7, smallest=0),
    # 6 Night reconciliation (full every night)
    "reconcile.report_keep": _figure(14, smallest=1),
    "reconcile.old_starting_at_days": _figure(30, smallest=0),
    # Check of the permissions: whether and how often it runs by itself; by hand it always runs
    "permissions.check_enabled": _switch(False),
    "permissions.check_every_days": _figure(1, smallest=1),
    # Suspicion of encryption
    "suspicion.last": _figure(1000, smallest=1),
    "suspicion.share_percent": _comma(2.0, smallest=0, largest=100),
    # 7 AI: only what holds for every AI; everything specific to a provider its connector brings
    "ai.connector": _text("opencode"),
    "ai.quota": _text("budget"),
    "ai.legacy_prepare": _switch(True),
    "ai.legacy_prepare_from": _day(),
    "ai.deadline_s": _figure(7200, smallest=1),
    "ai.core_document_max_kb": _figure(150, smallest=1),
    "ai.skill_initial_fill": _by_language(Type.TEXT),
    "ai.skill_refresh": _by_language(Type.TEXT),
    "ai.new_check_min": _figure(30, smallest=1),
    **{f"ai.calibration.example.{name}": _list([]) for name in _READ_LIST},
    # 4 Reading: term lists (learned terms below under `supplement`)
    **{f"read.{name}": _list(v) for name, v in _READ_LIST.items()},
    "read.own_tasks_folder": _text(""),
    "read.own_tasks_files": _text(""),
    "read.phases": _objects("phase", []),
    # 4 Reading: series, numbers and limits
    "read.series_enabled": _switch(True),
    "read.threshold_series": _figure(8),
    "read.threshold_series_folder": _figure(3),
    "read.series_sample": _figure(3),
    "read.series_similar": _comma(0.6),
    "read.series_outlier_share": _comma(0.5),
    "read.ocr_language": _text("eng"),
    "read.ocr_pages": _figure(30, smallest=0),
    "read.deadline_page_s": _figure(60),
    "read.ocr_max_edge_inch": _comma(17),
    "read.scan_threshold_char": _figure(20),
    "read.text_max_char": _figure(10_000_000),
    "read.xlsx_max_lines": _figure(5000),
    "read.plain_text_max_bytes": _figure(20_000_000),
    "read.deadline_text_s": _figure(600),
    "read.deadline_soffice_s": _figure(180),
    "read.index_group_starting_at": _figure(5),
    "read.index_group_names": _figure(5),
    # 8 Dossier and project page
    # Sections `facts` are filled from the facts read in the documents (reading the documents and
    # the key facts run only for them); sections `ai` by the dossier session.
    "dossier.page": _by_language(Type.OBJECT, part="section"),
    "dossier.header_fields": _objects("field", []),
    "dossier.value_lists": _by_language(Type.OBJECT, part="value_list"),
    "dossier.required_facts": _objects("required_facts", []),
    "dossier.misc": _text("misc"),
    "dossier.misc_caption": _by_language(Type.TEXT),
    "dossier.tags": _list(["case"]),
    "dossier.list_columns": _objects("list_column", []),
    "dossier.web_folder": _text("Web"),
    "dossier.field_type": _text("type"),
    "dossier.refill": _objects("refill", []),
    # Decides only which contradictions are shown, so it is not in the imprint of the rating
    # (`rules.change`): a change makes no case due.
    "dossier.findings_filter": _text(""),
    # 9 Features, as far as reading them in needs
    "features.archives.enabled": _switch(True),
    "features.archives.depth": _figure(3),
    "features.archives.deadline_s": _figure(1800),
    "features.sidecar.enabled": _switch(False),
    "features.sidecar.file_name": _text("_Logs_and_Images.md"),
    "features.sidecar.title": _text(
        ""
    ),  # empty = text of the language (catalog, key side_sheets.sidecar.title)
    "features.sidecar.name_logs": _text(""),  # empty = text of the language (catalog, like title)
    "features.sidecar.name_images": _text(""),  # empty = text of the language (catalog, like title)
    "features.sidecar.group_folder": _text(""),
    "features.sidecar.identifier_pattern": _pattern(),
    "features.sidecar.name_identifier": _text(""),  # empty = text of language (catalog, like title)
    "features.folder_directory.enabled": _switch(True),  # fallback of the workstation navigation
    "features.folder_directory.depth": _figure(4, smallest=1),
    "features.parties.enabled": _switch(False),
    "features.parties.context_char": _figure(400, smallest=0),
    "features.parties.postal_code_pattern": _by_language(Type.PATTERN),
    "features.parties.template": _text(""),
    "features.parties.case_genitive": _text("case"),
    "features.parties.fields": _by_language(Type.OBJECT, part="field"),
    # Key facts — fine values, as far as the calculation of the facts list needs them
    # (`facts_list.Rules`); empty term lists = no restriction.
    "features.facts.appointment_types": _list([]),
    "features.facts.roles": _list([]),
    "features.facts.document_type": _list([]),
    "features.facts.amount_type": _list([]),
    "features.facts.single_role": _list([]),
    "features.facts.own_roles": _by_language(Type.ITEMS),
    "features.facts.legal_forms": _by_language(Type.ITEMS),
    "features.facts.similar": _comma(0.85, smallest=0, largest=1),
    "features.facts.without_fingerprint": _by_language(Type.ITEMS),
    # Values of the job to the AI when reading the facts; defaults = those of the features
    # `document_ai` and `key_facts`.
    "features.facts.case": _text("case of a company"),
    "features.facts.reference": _text(""),
    "features.facts.hints": _list([]),
    "features.facts.hint_dossier": _list([]),
    "features.facts.keywords": _by_language(Type.ITEMS),
    # The largest room leaves an excerpt smaller than a bundle (`document_ai.Values`).
    "features.facts.core_passages_char": _figure(10_000, smallest=0, largest=50_000),
    "features.facts.core_passage_before_char": _figure(200, smallest=0, largest=1000),
    "features.facts.core_passage_after_char": _figure(600, smallest=0, largest=5000),
    "features.facts.passages_char": _figure(3000, smallest=0, largest=50_000),
    "features.facts.total_from": _by_language(Type.ITEMS),
    "features.facts.months": _by_language(Type.ITEMS),
    "features.facts.date_patterns": _by_language(Type.DATE_PATTERNS),
    "features.quote_search.enabled": _switch(False),
    "features.quote_search.from": _text(""),
    "features.quote_search.to": _text(""),
    "features.quote_search.coverage": _comma(0.8, smallest=0, largest=1),
    "features.quote_search.min_rarely": _figure(5, smallest=0),
    "features.quote_search.rarely_limit": _figure(5, smallest=0),
    "features.notices.enabled": _switch(False),
    "features.notices.folder": _path(""),
    # empty = text of the language (catalog, feedback.sender)
    "features.notices.sender": _e(Type.TEXT, "", private=True),
    "features.notices.retain_days": _figure(7, smallest=0),
    # Alert: mail faults of the scan machine to recipients
    "features.alert.enabled": _switch(False),
    "features.alert.recipient": _e(Type.ITEMS, [], private=True),
    "features.alert.halted_starting_at_h": _figure(72, smallest=0),
    "features.alert.ai_from": _switch(True),
    "features.alert.quota": _switch(True),
    "features.alert.precheck_starting_at_min": _figure(60, smallest=0),
    "features.alert.retry_h": _figure(24, smallest=0),
    "features.alert.all_clear": _switch(True),
    "features.alert.smtp.host": _text(""),
    "features.alert.smtp.port": _figure(465, smallest=1, largest=65535),
    "features.alert.smtp.encryption": _e(Type.SELECTION, "ssl", selection=("ssl", "starttls")),
    "features.alert.smtp.user": _e(Type.TEXT, "", private=True),
    "features.alert.smtp.sender": _e(Type.TEXT, "", private=True),
    "features.alert.smtp.deadline_s": _figure(30, smallest=1),
    # Add-ons above the core: which are switched on (they bring their keys themselves)
    "features.addons": _list([]),
    # Further folders searched for add-on packages besides the shipped ones (absolute paths)
    "features.addon_paths": _list([]),
    # 10 Learned terms: per term list under `read` one supplement
    **{f"supplement.read.{name}": _list([]) for name in _READ_LIST},
}

ENTRIES: Mapping[str, Entry] = types.MappingProxyType(_ENTRIES)
PARTS: Mapping[str, Mapping[str, Entry]] = types.MappingProxyType(
    {part: types.MappingProxyType(fields) for part, fields in _PARTS.items()}
)

# Settings whose default depends on the system: key → program in `processes.DEFAULTS_BY_SYSTEM`.
_BY_SYSTEM = {"machine.tar": "tar", "machine.soffice": "soffice"}


def for_system(system: str) -> Mapping[str, Entry]:
    """The entries of the core with the defaults of `system` (a key of
    `processes.DEFAULTS_BY_SYSTEM`, otherwise `KeyError`); for the own system they equal
    `ENTRIES`. Only the config reference of the other system needs this."""
    defaults = processes.DEFAULTS_BY_SYSTEM[system]
    changed = {
        name: dataclasses.replace(_ENTRIES[name], default=defaults[program])
        for name, program in _BY_SYSTEM.items()
    }
    return types.MappingProxyType({**_ENTRIES, **changed})


# --- Keys of an add-on (extension point) ------------------------------------------------------

_ADDON_KEY = re.compile(r"[a-z][a-z0-9_]*(\.[a-z0-9_]+)+\Z")
_FIELD_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
_CORE_SECTION = frozenset(name.split(".")[0] for name in _ENTRIES)


def fields(entry: Entry) -> Mapping[str, Entry]:
    """The fields of an entry of an object list: those of its part in `PARTS` or, for the object
    list of an add-on, the ones it brought."""
    if entry.own_fields is not None:
        return entry.own_fields
    return PARTS[entry.part]


def entries(addons: Iterable[domain.AddonSettings] = ()) -> Mapping[str, Entry]:
    """The entries of the core and the keys that switched-on add-ons and the chosen AI connector
    bring — only the ones passed in; ones not passed in do not exist.

    An add-on key is dotted, lies in a section of its own (never in one of the core), occurs
    only once and is never also a section; its type is one of the registry. An object list names
    at least one field; each has a name without a dot, occurs once and has a type of the registry
    except the object list. Only an object list has fields. Otherwise `ValueError` (an error of
    the add-on, not of the config). `explained` checks the explanations when an add-on is
    accepted, because only there is its catalog known.
    """
    new: dict[str, Entry] = {}
    for setting in addons:
        name = setting.key
        if not _ADDON_KEY.match(name) or name.split(".")[0] in _CORE_SECTION:
            raise ValueError(f"Add-on setting {name!r}: not a dotted key in a section of its own")
        if name in new or any(
            other.startswith(name + ".") or name.startswith(other + ".") for other in new
        ):
            raise ValueError(f"Add-on setting {name!r}: duplicate or also a section")
        new[name] = _addon_entry(name, setting)
    if not new:
        return ENTRIES
    return types.MappingProxyType({**_ENTRIES, **new})


def _addon_entry(name: str, setting: domain.AddonSettings) -> Entry:
    """The entry for an add-on setting, with the fields of an object list."""
    if setting.type not in {kind.value for kind in Type}:
        raise ValueError(f"Add-on setting {name!r}: type {setting.type!r} is not allowed")
    own_fields = None
    if setting.type == Type.OBJECT:
        own_fields = _addon_field(name, setting.fields)
    elif setting.fields:
        raise ValueError(f"Add-on setting {name!r}: only an object list has fields")
    if setting.language_defaults:
        if setting.default is not None:
            raise ValueError(f"Add-on setting {name!r}: default from the language file and fixed")
        return Entry(
            type=Type(setting.type),
            default=None,
            selection=tuple(setting.selection),
            smallest=setting.smallest,
            largest=setting.largest,
            also_allowed=tuple(setting.also_allowed),
            own_fields=own_fields,
            language_defaults=setting.language_defaults,
            private=setting.private,
        )
    return _e(
        Type(setting.type),
        setting.default,
        selection=tuple(setting.selection),
        smallest=setting.smallest,
        largest=setting.largest,
        also_allowed=tuple(setting.also_allowed),
        own_fields=own_fields,
        private=setting.private,
    )


def _addon_field(name: str, fields_: Iterable[domain.AddonSettings]) -> Mapping[str, Entry]:
    """The fields of the object list of an add-on, checked like the fields of a part of the core."""
    was_read: dict[str, Entry] = {}
    for field in fields_:
        location = f"Add-on setting {name!r}, field {field.key!r}"
        if not _FIELD_NAME.match(field.key) or field.key in was_read:
            raise ValueError(f"{location}: not a field name (lower case, no dot) or duplicate")
        if field.type not in {kind.value for kind in Type} or field.type == Type.OBJECT:
            raise ValueError(f"{location}: type {field.type!r} is not allowed")
        if field.fields:
            raise ValueError(f"{location}: only an object list has fields")
        was_read[field.key] = _e(
            Type(field.type),
            field.default,
            selection=tuple(field.selection),
            smallest=field.smallest,
            largest=field.largest,
            also_allowed=tuple(field.also_allowed),
            private=field.private,
        )
    if not was_read:
        raise ValueError(f"Add-on setting {name!r}: object list without fields")
    return types.MappingProxyType(was_read)


def explained(settings: Iterable[domain.AddonSettings], texts: catalog.Catalog | None) -> None:
    """Checks when accepting an add-on or AI connector that each of its settings has an
    explanation: if it brings a catalog (`texts`), it is there as `config.<key>`, that of a field
    of an object list as `config.<key>.<field>`. Without a catalog it brings it itself
    (`explanation`, non-empty). Otherwise `ValueError` (an error of the add-on)."""
    for setting in settings:
        _explained(f"Add-on setting {setting.key!r}", setting, setting.key, texts)
        for field in setting.fields:
            location = f"Add-on setting {setting.key!r}, field {field.key!r}"
            _explained(location, field, f"{setting.key}.{field.key}", texts)


def _explained(
    location: str, setting: domain.AddonSettings, key: str, texts: catalog.Catalog | None
) -> None:
    if texts is not None:
        if not texts.has(f"config.{key}"):
            raise ValueError(f"{location}: no explanation (config.{key} missing from the catalog)")
    elif not setting.explanation.strip():
        raise ValueError(f"{location}: no explanation")
