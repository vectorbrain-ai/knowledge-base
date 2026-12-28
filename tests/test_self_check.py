"""Self-check of the config: contradictions, missing required values and nonsense as check messages.

Each case writes a config, loads it like every process and checks it; a valid
config without contradiction reports nothing.
"""

import json
from pathlib import Path

import pytest

from vbkb import domain
from vbkb.config import load, self_check
from vbkb.render import wording
from vbkb.tasks import reader

PATTERN = r"^(?P<number>\d+)[ _-]+(?P<name>.+)$"


def _good(tmp_path: Path) -> dict:
    """A valid config without a message: three locations, one source with volume, keyword,
    core document word."""
    return {
        "company": {"tag": "example"},
        "machine": {
            "memory": str(tmp_path / "memory"),
            "work_dir": str(tmp_path / "tasks"),
            "log_folder": str(tmp_path / "log"),
            "volumes": [{"type": "Auftrag", "path": str(tmp_path / "server")}],
        },
        "storage": {"sources": [{"type": "Auftrag", "number_pattern": PATTERN}]},
        "read": {"core_documents": ["order"]},
    }


def _check(tmp_path: Path, raw: dict, *, extensions=reader.EXTENSION_FULL) -> list[str]:
    file = tmp_path / "config.json"
    file.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    findings = self_check.check(load.load(file), depth_extensions=extensions)
    assert all(isinstance(b, domain.CheckFinding) for b in findings)
    return [b.text for b in findings]


def _contains(texts: list[str], *parts: str) -> list[str]:
    return [t for t in texts if all(part in t for part in parts)]


def test_valid_config_reports_nothing(tmp_path):
    assert _check(tmp_path, _good(tmp_path)) == []


def test_check_messages_are_warnings_and_change_nothing(tmp_path):
    raw = _good(tmp_path)
    raw["machine"]["memory"] = ""
    file = tmp_path / "config.json"
    text = json.dumps(raw)
    file.write_text(text, encoding="utf-8")
    findings = self_check.check(load.load(file), depth_extensions=reader.EXTENSION_FULL)
    assert findings
    assert {b.severity for b in findings} == {domain.Severity.WARNING}
    assert file.read_text(encoding="utf-8") == text
    assert sorted(p.name for p in tmp_path.iterdir()) == ["config.json"]


def test_unknown_keys_from_loading_are_check_messages(tmp_path):
    raw = _good(tmp_path)
    raw["machine"]["gedaechnis"] = "x"
    texts = _check(tmp_path, raw)
    assert texts == ["unknown key: machine.gedaechnis (has no effect)"]


# --- Required values -------------------------------------------------------------------------


def test_empty_config_names_the_locations_as_required(tmp_path):
    texts = _check(tmp_path, {})
    for name in ("machine.memory", "machine.work_dir", "machine.log_folder"):
        assert f"Pflichtwert fehlt: {name}" in texts


def test_required_values_of_sources_and_features(tmp_path):
    """Volume only for kind B, source A without volume, number and collection-folder patterns
    missing, quote search on without From/To, AI on with empty keyword."""
    raw = _good(tmp_path)
    raw["company"]["tag"] = ""
    raw["machine"]["volumes"] = [{"type": "B", "path": str(tmp_path / "b")}]
    raw["storage"]["sources"] = [
        {"type": "A", "collection_folder": [{"depth": 1}]},
        {"type": "B", "number_pattern": PATTERN},
    ]
    raw["features"] = {"quote_search": {"enabled": True}}
    texts = _check(tmp_path, raw)
    assert texts == [
        "Pflichtwert fehlt: storage.sources[0].number_pattern",
        "Pflichtwert fehlt: storage.sources[0].collection_folder[0].pattern",
        "Pflichtwert fehlt: machine.volumes (A)",
        "Pflichtwert fehlt: features.quote_search.from",
        "Pflichtwert fehlt: features.quote_search.to",
        "ai.skill_initial_fill contains {tag}, but company.tag is empty — the "
        "name becomes „-initial-fill“",
        "ai.skill_refresh contains {tag}, but company.tag is empty — the name becomes „-refresh“",
    ]


def test_required_values_of_source_kind_volumes_phases_and_columns(tmp_path):
    raw = _good(tmp_path)
    raw["machine"]["volumes"].append({"path": str(tmp_path / "x")})
    raw["machine"]["volumes"].append({"type": "Auftrag", "name": "Zwei"})
    raw["storage"]["sources"].append({"number_pattern": PATTERN})
    raw["read"] = {"phases": [{"words": ["draft"]}]}
    raw["dossier"] = {"list_columns": [{"title": "Stand"}]}
    texts = _check(tmp_path, raw)
    for name in (
        "machine.volumes[1].type",
        "machine.volumes[2].path",
        "storage.sources[1].type",
        "read.phases[0].abbreviation",
        "dossier.list_columns[0].field",
    ):
        assert f"Pflichtwert fehlt: {name}" in texts


def test_required_volume_of_the_text_only_source(tmp_path):
    """Without a volume of kind General it is missing; if a source with
    `without_number: general` supplies the folders, it is not required."""
    raw = _good(tmp_path)
    raw["storage"]["sources"].append({"type": "Allgemein", "only_text": True, "key_prefix": "AL-"})
    assert _check(tmp_path, raw) == ["Pflichtwert fehlt: machine.volumes (Allgemein)"]
    raw["storage"]["sources"][0]["without_number"] = "general"
    assert _check(tmp_path, raw) == []


# --- Sources and patterns --------------------------------------------------------------------


def test_check_requires_the_group_number_and_year(tmp_path):
    """Exactly two messages; valid patterns alongside report nothing."""
    raw = _good(tmp_path)
    raw["machine"]["volumes"].append({"type": "Sammlung", "path": str(tmp_path / "s")})
    raw["storage"]["sources"][0]["number_pattern"] = r"^(\d+) (?P<name>.+)$"
    raw["storage"]["sources"].append(
        {
            "type": "Sammlung",
            "number_pattern": PATTERN,
            "collection_folder": [
                {"pattern": r"^Archiv (\d{4})$", "starting_at_year": 2020},
                {"pattern": r"^Ablage (?P<year>\d{4})$", "starting_at_year": 2020},
                {"pattern": r"^Alt$"},
            ],
        }
    )
    texts = _check(tmp_path, raw)
    assert texts == [
        "storage.sources[0].number_pattern: group (?P<number>…) missing — the source Auftrag "
        "captures no case",
        "storage.sources[1].collection_folder[0]: starting_at_year is set, but the "
        "group (?P<year>…) is missing — starting_at_year has no effect",
    ]


def test_pattern_without_number_group_is_criticized(tmp_path):
    """Such a pattern never matches."""
    raw = _good(tmp_path)
    raw["storage"]["sources"][0]["number_pattern"] = r"^\d+ .+$"
    assert len(_contains(_check(tmp_path, raw), "group (?P<number>…) missing")) == 1


def test_check_reports_duplicate_kind_dossier_folder_and_page(tmp_path):
    """Empty values count as the value the code substitutes; upper/lower case is irrelevant."""
    raw = _good(tmp_path)
    raw["machine"]["volumes"] = [
        {"type": kind, "path": str(tmp_path / kind)}
        for kind in ("Auftrag", "Bestellung", "Anfrage", "Rest")
    ]
    raw["storage"]["sources"] = [
        {"type": "Auftrag", "dossier_folder": "Vorgaenge", "number_pattern": PATTERN},
        {"type": "Bestellung", "dossier_folder": "vorgaenge", "number_pattern": PATTERN},
        {"type": "Anfrage", "page": "Vorgaenge.html", "number_pattern": PATTERN},
        {"type": "Auftrag", "dossier_folder": "Rest", "number_pattern": PATTERN},
    ]
    texts = _check(tmp_path, raw)
    assert texts == [
        "storage.sources: type „Auftrag“ duplicated (sources 0 and 3)",
        "storage.sources: dossier folder „Vorgaenge“ duplicated (sources 0 and 1) — both put "
        "their dossiers in the same folder",
        "storage.sources: page „Vorgaenge.html“ duplicated (sources 0, 1 and 2) — one list "
        "overwrites the other",
    ]


def test_text_only_needs_no_number_pattern(tmp_path):
    raw = _good(tmp_path)
    raw["machine"]["volumes"] = [{"type": "Allgemein", "path": str(tmp_path / "fl")}]
    raw["storage"]["sources"] = [{"type": "Allgemein", "only_text": True, "key_prefix": "AL-"}]
    assert _check(tmp_path, raw) == []


def test_check_at_most_one_text_only_source(tmp_path):
    raw = _good(tmp_path)
    raw["machine"]["volumes"] += [
        {"type": "Allgemein", "path": str(tmp_path / "fl")},
        {"type": "Technik", "path": str(tmp_path / "te")},
    ]
    raw["storage"]["sources"] = [
        {"type": "Allgemein", "only_text": True, "key_prefix": "AL-"},
        {"type": "Auftrag", "number_pattern": PATTERN},
        {"type": "Technik", "only_text": True, "key_prefix": "TE-"},
    ]
    assert _check(tmp_path, raw) == [
        "storage.sources: only_text on several sources (sources 0 and 2) — folders without a case "
        "have exactly one collection place"
    ]


def test_check_text_only_without_key_prefix(tmp_path):
    raw = _good(tmp_path)
    raw["machine"]["volumes"].append({"type": "Allgemein", "path": str(tmp_path / "fl")})
    raw["storage"]["sources"].append({"type": "Allgemein", "only_text": True})
    assert _check(tmp_path, raw) == [
        "storage.sources[1]: only_text without key_prefix — the key of a unit "
        "could equal that of a case without a number"
    ]


def test_check_without_number_general_needs_the_text_only_source(tmp_path):
    raw = _good(tmp_path)
    raw["storage"]["sources"][0]["without_number"] = "general"
    assert _check(tmp_path, raw) == [
        "storage.sources[0].without_number: general, but no source has only_text — the folders "
        "without a number would have no place"
    ]


def test_no_number_pattern_needed_without_numbers(tmp_path):
    raw = _good(tmp_path)
    raw["storage"]["sources"] = [{"type": "Auftrag", "without_number": "as_case"}]
    assert _check(tmp_path, raw) == []

    raw["machine"]["volumes"].append({"type": "Sammlung", "path": str(tmp_path / "s")})
    raw["storage"]["sources"].append({"type": "Sammlung", "without_number": "omit"})
    assert _check(tmp_path, raw) == ["Pflichtwert fehlt: storage.sources[1].number_pattern"]


def test_number_pattern_needed_when_folders_without_number_go_to_general(tmp_path):
    raw = _good(tmp_path)
    raw["machine"]["volumes"].append({"type": "Allgemein", "path": str(tmp_path / "a")})
    raw["storage"]["sources"] = [
        {"type": "Auftrag", "without_number": "general"},
        {"type": "Allgemein", "only_text": True, "key_prefix": "AL-"},
    ]
    assert _check(tmp_path, raw) == ["Pflichtwert fehlt: storage.sources[0].number_pattern"]


# --- Core documents --------------------------------------------------------------------------

NO_CORE = "read.core_documents is empty — new documents do not lead to an update of the dossiers"


def _no_core(tmp_path: Path) -> dict:
    raw = _good(tmp_path)
    raw.pop("read")
    return raw


def test_empty_core_documents_are_reported(tmp_path):
    """AI on, a source with dossiers, AI sections on the project page (the default)."""
    assert _check(tmp_path, _no_core(tmp_path)) == [NO_CORE]


def test_empty_core_documents_without_ai(tmp_path):
    raw = _no_core(tmp_path)
    raw["ai"] = {"connector": ""}
    assert _check(tmp_path, raw) == []


def test_empty_core_documents_without_a_source_with_dossiers(tmp_path):
    raw = _no_core(tmp_path)
    raw["machine"]["volumes"] = [{"type": "Allgemein", "path": str(tmp_path / "fl")}]
    raw["storage"]["sources"] = [{"type": "Allgemein", "only_text": True, "key_prefix": "AL-"}]
    assert _check(tmp_path, raw) == []


def test_empty_core_documents_without_ai_sections(tmp_path):
    raw = _no_core(tmp_path)
    raw["dossier"] = {"page": [{"title": "Stand", "source": "fixed", "text": "x"}]}
    assert not _contains(_check(tmp_path, raw), "read.core_documents")


# --- Volumes ---------------------------------------------------------------------------------


def _with_general(tmp_path: Path) -> dict:
    raw = _good(tmp_path)
    raw["storage"]["sources"].append({"type": "Allgemein", "only_text": True, "key_prefix": "AL-"})
    return raw


def test_check_several_volumes_only_for_the_text_only_kind(tmp_path):
    raw = _with_general(tmp_path)
    raw["machine"]["volumes"] = [
        {"type": "Auftrag", "path": str(tmp_path / "p1")},
        {"type": "Auftrag", "path": str(tmp_path / "p2"), "name": "Zwei"},
        {"type": "Allgemein", "path": str(tmp_path / "a1")},
        {"type": "Allgemein", "path": str(tmp_path / "a2"), "name": "Werkstatt"},
    ]
    assert _check(tmp_path, raw) == [
        "machine.volumes: several drives of type Auftrag (entries 0 and 1) — several "
        "are only allowed for the source with only_text"
    ]


def test_check_second_volume_needs_a_name(tmp_path):
    raw = _with_general(tmp_path)
    raw["machine"]["volumes"] += [
        {"type": "Allgemein", "path": str(tmp_path / "a1")},
        {"type": "Allgemein", "path": str(tmp_path / "a2")},
        {"type": "Allgemein", "path": str(tmp_path / "a3"), "name": "Werkstatt"},
    ]
    assert _check(tmp_path, raw) == [
        "machine.volumes[2]: name missing — required from the second drive of type Allgemein "
        "(the units are named „<name> – <folder>“)"
    ]


# --- Features --------------------------------------------------------------------------------


def test_check_reports_deep_scan_extensions_without_reader(tmp_path):
    """Docx has a reader, msg and pptx do not; the default reports nothing."""
    raw = _good(tmp_path)
    raw["features"] = {"deep_scan": {"extensions": ["pdf", ".MSG", "pptx", "docx"]}}
    assert _check(tmp_path, raw) == [
        "features.deep_scan.extensions: no reader for msg, pptx — these files are "
        "skipped in the deep scan"
    ]


@pytest.mark.parametrize(
    ("full_text", "deep_scan", "count"),
    [(True, False, 1), (True, True, 0), (False, True, 0), (False, False, 0)],
)
def test_check_reports_full_text_without_deep_scan(tmp_path, full_text, deep_scan, count):
    """Warm-up and full text of the free folders are one switch."""
    raw = _good(tmp_path)
    raw["features"] = {"full_text": {"enabled": full_text}, "deep_scan": {"enabled": deep_scan}}
    texts = _check(tmp_path, raw)
    assert len(texts) == count
    if count:
        assert texts == [
            "features.full_text.enabled is on, but features.deep_scan.enabled is off — the "
            "full text never runs"
        ]


def test_keyword_missing_only_when_needed(tmp_path):
    """Empty keyword with a placeholder in a needed value reports; written-out values or
    switched-off features do not."""
    raw = _good(tmp_path)
    raw["company"]["tag"] = ""
    raw["ai"] = {"connector": ""}
    raw["features"] = {"parties": {"enabled": False, "template": "{tag}-liste.md"}}
    assert _check(tmp_path, raw) == []

    raw["features"]["parties"]["enabled"] = True
    assert _check(tmp_path, raw) == [
        "features.parties.template contains {tag}, but company.tag is empty — "
        "the name becomes „-liste.md“"
    ]

    raw["features"]["parties"]["template"] = "list.md"
    raw["ai"] = {"skill_initial_fill": "only_then", "skill_refresh": "on"}
    assert _check(tmp_path, raw) == []


@pytest.mark.parametrize(
    ("tag", "valid"),
    [("Beispiel", False), ("beispiel firma", False), ("beispiel-firma", True), ("b2", True)],
)
def test_keyword_must_be_a_valid_prefix(tmp_path, tag, valid):
    raw = _good(tmp_path)
    raw["company"]["tag"] = tag
    texts = _check(tmp_path, raw)
    if valid:
        assert texts == []
    else:
        assert texts == [
            f"company.tag: „{tag}“ is not a valid skill prefix (only "
            "lowercase letters, digits and hyphens)"
        ]


def test_parties_on_without_template(tmp_path):
    """Without a template, every parties session fails."""
    raw = _good(tmp_path)
    raw["features"] = {"parties": {"enabled": True}}
    assert _check(tmp_path, raw) == ["Pflichtwert fehlt: features.parties.template"]


def test_parties_fields_with_unknown_value_list(tmp_path):
    """The fields of the parties are checked when the feature is on."""
    raw = _good(tmp_path)
    raw["features"] = {
        "parties": {
            "enabled": True,
            "template": "list.md",
            "fields": [{"name": "role", "type": "values", "value_list": "gives_not"}],
        }
    }
    texts = _check(tmp_path, raw)
    assert len(texts) == 1
    assert "features.parties.fields" in texts[0]
    assert "„gives_not“" in texts[0]
    raw["features"]["parties"]["enabled"] = False
    assert _check(tmp_path, raw) == []


# --- Case page -------------------------------------------------------------------------------


def _page(fields: list[dict], header: list[dict] | None = None) -> dict:
    dossier = {
        "page": [
            {
                "title": "Eckdaten",
                "source": "ai",
                "links": True,
                "snippet": [{"part": "key_figures", "instruction": "Eckdaten.", "fields": fields}],
            }
        ],
        "value_lists": [{"name": "levels", "values": ["up", "depth"]}],
    }
    if header is not None:
        dossier["header_fields"] = header
    return dossier


def test_old_section_with_part_reports_unknown(tmp_path):
    """Part and instruction on the section instead of in snippets."""
    raw = _good(tmp_path)
    raw["dossier"] = {
        "page": [
            {"title": "Eckdaten", "source": "ai", "links": True, "part": "e", "instruction": "x"}
        ]
    }
    texts = _check(tmp_path, raw)
    assert "unknown key: dossier.page[0].part (has no effect)" in texts
    assert _contains(texts, "source ai without snippet")


@pytest.mark.parametrize(
    ("fields", "header", "part"),
    [
        ([{"name": "a", "type": "figure"}], None, "unknown type „figure“"),
        ([{"name": "a", "type": "value"}], None, "without a known value list (none given)"),
        (
            [{"name": "a", "type": "values", "value_list": "x"}],
            None,
            "without a known value list („x“)",
        ),
        ([{"name": "a", "type": "text"}, {"name": "a", "type": "text"}], None, "duplicated"),
        (
            [{"name": "a", "type": "text", "subfields": [{"name": "b", "type": "text"}]}],
            None,
            "subfields only with entries",
        ),
        ([{"name": "a", "type": "entries"}], None, "entries without subfields"),
        ([{"name": "a", "type": "texts", "header": True}], None, "header only with"),
        (
            [
                {
                    "name": "a",
                    "type": "entries",
                    "subfields": [{"name": "b", "type": "text", "header": True}],
                }
            ],
            None,
            "header only at the top level",
        ),
        (
            [
                {
                    "name": "a",
                    "type": "entries",
                    "subfields": [{"name": "b", "type": "text"}, {"name": "b", "type": "text"}],
                }
            ],
            None,
            "„a.b“ duplicated",
        ),
        (
            [{"name": "a", "type": "text"}],
            [{"name": "k", "type": "texts"}],
            "the header only allows",
        ),
    ],
)
def test_field_errors(tmp_path, fields, header, part):
    """Exactly one message per error, naming the wrong value and the section."""
    raw = _good(tmp_path)
    raw["dossier"] = _page(fields, header)
    texts = _check(tmp_path, raw)
    assert len(texts) == 1, texts
    assert part in texts[0]
    assert "dossier.page entry 0 („Eckdaten“)" in texts[0] or "dossier.header_fields" in texts[0]


def test_error_free_fields_report_nothing(tmp_path):
    raw = _good(tmp_path)
    raw["dossier"] = _page(
        [
            {"name": "level", "type": "value", "value_list": "levels", "header": True},
            {"name": "list", "type": "entries", "subfields": [{"name": "b", "type": "text"}]},
        ],
        [{"name": "k", "type": "date"}],
    )
    assert _check(tmp_path, raw) == []


# --- Locations on this machine ---------------------------------------------------------------


@pytest.mark.parametrize("key", ["work_dir", "log_folder"])
@pytest.mark.parametrize("path", ["\\\\rechner\\freigabe\\vbkb", "//rechner/freigabe/vbkb"])
def test_work_and_log_dir_not_on_a_network_path(tmp_path, key, path):
    raw = _good(tmp_path)
    raw["machine"][key] = path
    assert _check(tmp_path, raw) == [
        f"machine.{key}: network path ({path}) — must be on this machine"
    ]


def test_memory_may_be_on_a_network_path(tmp_path):
    raw = _good(tmp_path)
    raw["machine"]["memory"] = "\\\\rechner\\freigabe\\gedaechtnis"
    assert _check(tmp_path, raw) == []


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", "Required value missing: machine.memory"),
        ("es", "Falta un valor obligatorio: machine.memory"),
    ],
)
def test_required_value_in_the_set_language(tmp_path, language, expected):
    """The required value in the language of `vbkb check`, like its own lines."""
    wording.use(language)
    assert expected in _check(tmp_path, {})


# --- Refill orders ---------------------------------------------------------------------------


@pytest.mark.parametrize("header_fields", [False, True])
def test_refill_order_for_a_part_that_does_not_exist(tmp_path, header_fields):
    raw = _good(tmp_path)
    before = _check(tmp_path, raw)
    raw["dossier"] = {
        "page": [
            {
                "title": "Eckdaten",
                "source": "ai",
                "links": True,
                "snippet": [
                    {
                        "part": "key_figures",
                        "instruction": "Ort.",
                        "fields": [{"name": "location", "type": "text"}],
                    }
                ],
            }
        ],
        "refill": [
            {"part": "key_figures", "mark": "1"},
            {"part": "header", "mark": "1"},
            {"part": "gone", "mark": "1"},
            {"mark": "1"},
        ],
    }
    without_fields = ["dossier.refill[1]: dossier.header_fields is empty — the entry has no effect"]
    if header_fields:
        field = {"name": "contact", "type": "text", "instruction": "Wer?"}
        raw["dossier"]["header_fields"] = [field]
        without_fields = []
    assert [t for t in _check(tmp_path, raw) if t not in before] == [
        *without_fields,
        "dossier.refill[2]: dossier.page has no part „gone“ — the entry has no effect",
        "Pflichtwert fehlt: dossier.refill[3].part",
    ]
