"""Tests of `config.write`: write values and learned terms into the config, validated first.

Flow of `vbkb set`: check first, read strictly, already equal?, backup, log; learned terms
only under `supplement`; setting values, calibration, adding terms, duplicates. The cases run
against the config itself and the keys of an addon.
"""

import json
import re
from datetime import datetime

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.base import clock
from vbkb.config import load, settings, write

NOW = datetime(2026, 3, 4, 5, 6, 7)
TIME = "2026-03-04T05:06:07"


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)


def _config(tmp_path, content, name="config.json"):
    file = tmp_path / name
    if isinstance(content, str):
        file.write_text(content, encoding="utf-8")
    else:
        file.write_text(json.dumps(content, ensure_ascii=False, indent=4), encoding="utf-8")
    return file


def _json(file):
    return json.loads(file.read_text(encoding="utf-8"))


def _bak(file):
    return file.with_name(file.name + ".bak")


def _log(file):
    log = file.parent / write.CHANGE_LOG
    if not log.exists():
        return []
    return log.read_text(encoding="utf-8").splitlines()


def _value(file, name, addons=()):
    return load.load(file, addons=addons).values[name]


# --- set_values: write -----------------------------------------------------------------------


def test_set_values_writes_only_the_named_keys(tmp_path):
    _config(tmp_path, {"read": {"core_documents": ["Vertrag"]}}, "config.company.json")
    file = _config(
        tmp_path,
        {
            "_comment": "von Hand",
            "base": "config.company.json",
            "times": {"quiet_window_end": 4, "_why": "Nachtlauf"},
            "zieten": {"typo": 1},
        },
    )
    beforehand = file.read_bytes()

    written = write.set_values(
        file,
        {"times.quiet_window_end": 6, "storage.blocklist": [{"type": "A", "rel_path": "x/y"}]},
        "Nachtlauf länger",
    )

    assert written == {
        "times.quiet_window_end": 6,
        "storage.blocklist": [{"type": "A", "rel_path": "x/y"}],
    }
    assert _json(file) == {
        "_comment": "von Hand",
        "base": "config.company.json",
        "times": {"quiet_window_end": 6, "_why": "Nachtlauf"},
        "zieten": {"typo": 1},
        "storage": {"blocklist": [{"type": "A", "rel_path": "x/y"}]},
    }
    assert _bak(file).read_bytes() == beforehand
    assert _log(file) == [
        f"{TIME}\tconfig.json:times.quiet_window_end\t6\tNachtlauf länger",
        f'{TIME}\tconfig.json:storage.blocklist\t[{{"type": "A", "rel_path": "x/y"}}]'
        "\tNachtlauf länger",
    ]
    assert _value(file, "read.core_documents") == ["Vertrag"]


def test_set_values_reads_the_new_state_afterwards(tmp_path):
    locations = test_locations.fresh_locations(tmp_path / "locations", example=False)
    start = settings.start(locations.config)
    assert settings.for_round(start).value("ai.deadline_s") == 7200

    write.set_values(
        locations.config, {"ai.deadline_s": 600, "features.archives.enabled": False}, "Probe"
    )

    round_ = settings.for_round(start)
    assert round_.value("ai.deadline_s") == 600
    assert round_.value("features.archives.enabled") is False


def test_set_values_creates_missing_file(tmp_path):
    file = tmp_path / "config.json"

    write.set_values(file, {"features.archives.enabled": False}, "Ausschalten")

    assert _json(file) == {"features": {"archives": {"enabled": False}}}
    assert not _bak(file).exists()
    assert _log(file) == [f"{TIME}\tconfig.json:features.archives.enabled\tfalse\tAusschalten"]


def test_set_values_never_creates_the_folder(tmp_path):
    file = tmp_path / "missing" / "config.json"

    with pytest.raises(domain.RunImpossible) as error:
        write.set_values(file, {"features.archives.enabled": True}, "Einschalten")

    assert str(file) in str(error.value)
    assert not file.parent.exists()


def test_set_values_writes_addon_keys_only_with_the_addon(tmp_path):
    file = _config(tmp_path, {})
    key = connector_example.ANSWER_KEY
    addons = connector_example.SETTINGS

    with pytest.raises(KeyError):
        write.set_values(file, {key: "different"}, "Probe")
    write.set_values(file, {key: "different"}, "Probe", addons=addons)

    assert _json(file) == {"ai_example": {"answer": "different"}}
    assert _value(file, key, addons) == "different"
    assert _log(file) == [f'{TIME}\tconfig.json:ai_example.answer\t"different"\tProbe']


def test_set_values_writes_umlauts_spelled_out_and_indented(tmp_path):
    file = _config(tmp_path, {})

    write.set_values(file, {"company.name": "Müller & Söhne"}, "Name")

    assert file.read_text(encoding="utf-8") == (
        '{\n  "company": {\n    "name": "Müller & Söhne"\n  }\n}\n'
    )


def test_set_values_writes_path_as_given(tmp_path, monkeypatch):
    monkeypatch.setenv("VBKB_PROBE_ORT", "C:/irgendwo")
    file = _config(tmp_path, {})

    write.set_values(file, {"machine.soffice": "%VBKB_PROBE_ORT%/soffice.exe"}, "Probe")

    assert _json(file) == {"machine": {"soffice": "%VBKB_PROBE_ORT%/soffice.exe"}}


def test_set_values_reason_in_one_line(tmp_path):
    file = _config(tmp_path, {})

    write.set_values(file, {"ai.deadline_s": 60}, "erste\tZeile\nzweite Zeile")

    assert _log(file) == [f"{TIME}\tconfig.json:ai.deadline_s\t60\terste Zeile zweite Zeile"]


def test_set_values_appends_to_the_log(tmp_path):
    file = _config(tmp_path, {})

    write.set_values(file, {"ai.deadline_s": 60}, "one")
    write.set_values(file, {"ai.deadline_s": 61}, "two")

    assert _log(file) == [
        f"{TIME}\tconfig.json:ai.deadline_s\t60\tone",
        f"{TIME}\tconfig.json:ai.deadline_s\t61\ttwo",
    ]
    assert _json(_bak(file)) == {"ai": {"deadline_s": 60}}


def test_set_values_main_writes_backup_and_reason(tmp_path):
    file = _config(tmp_path, {"times": {"quiet_window_start": 21}, "company": {"name": "A"}})
    beforehand = file.read_bytes()

    assert write.set_values(file, {"times.quiet_window_end": 5}, "Nachtlauf länger") == {
        "times.quiet_window_end": 5
    }

    assert _json(file) == {
        "times": {"quiet_window_start": 21, "quiet_window_end": 5},
        "company": {"name": "A"},
    }
    assert _bak(file).read_bytes() == beforehand
    assert _log(file) == [f"{TIME}\tconfig.json:times.quiet_window_end\t5\tNachtlauf länger"]
    assert _value(file, "times.quiet_window_end") == 5


def test_set_values_overrides_base_value_in_the_machine_file(tmp_path):
    base = _config(tmp_path, {"ai": {"deadline_s": 900}}, "config.company.json")
    base_beforehand = base.read_bytes()
    file = _config(tmp_path, {"base": "config.company.json"})

    write.set_values(file, {"ai.deadline_s": 300}, "kürzer")

    assert base.read_bytes() == base_beforehand
    assert not _bak(base).exists()
    assert _json(file) == {"base": "config.company.json", "ai": {"deadline_s": 300}}
    assert _value(file, "ai.deadline_s") == 300


def test_set_values_dry_run_writes_nothing(tmp_path):
    file = _config(tmp_path, {"ai": {"deadline_s": 900}})
    beforehand = file.read_bytes()

    written = write.set_values(file, {"ai.deadline_s": 300}, "Probe", test=True)

    assert written == {"ai.deadline_s": 300}
    assert file.read_bytes() == beforehand
    assert not _bak(file).exists()
    assert _log(file) == []


# --- set_values: write nothing ---------------------------------------------------------------


def _nothing_written(tmp_path, file, beforehand):
    assert file.read_bytes() == beforehand
    assert not _bak(file).exists()
    assert _log(file) == []
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")) == []


def test_set_values_wrong_type_writes_nothing(tmp_path):
    file = _config(tmp_path, {"ai": {"deadline_s": 900}})
    beforehand = file.read_bytes()

    with pytest.raises(ValueError) as error:
        write.set_values(
            file,
            {
                "ai.deadline_s": 60,
                "times.quiet_window_end": "fünf",
                "features.archives.enabled": "yes",
            },
            "Probe",
        )

    text = str(error.value)
    assert "times.quiet_window_end: wrong type" in text
    assert "features.archives.enabled: wrong type" in text
    assert "ai.deadline_s" not in text
    _nothing_written(tmp_path, file, beforehand)


def test_set_values_main_wrong_type_writes_nothing(tmp_path):
    file = _config(tmp_path, {"times": {"quiet_window_end": 4}})
    beforehand = file.read_bytes()

    with pytest.raises(ValueError, match="times.quiet_window_end"):
        write.set_values(file, {"times.quiet_window_end": "06:00"}, "Probe")

    _nothing_written(tmp_path, file, beforehand)


@pytest.mark.parametrize(
    ("key", "value", "part"),
    [
        ("times.quiet_window_end", 24, "24 is not possible (allowed: from 0 to 23)"),
        ("times.rest_days", [7], "7 is not possible"),
        ("times.holiday", ["2026-02-30"], "is not a day"),
        (
            "storage.sources",
            [{"type": "A", "without_number": "always"}],
            "“always” is not allowed",
        ),
        ("features.sidecar.identifier_pattern", "(", "invalid regular expression"),
    ],
)
def test_set_values_checks_limits_choice_and_pattern(tmp_path, key, value, part):
    file = _config(tmp_path, {})
    beforehand = file.read_bytes()

    with pytest.raises(ValueError, match=re.escape(f"{key}")) as error:
        write.set_values(file, {key: value}, "Probe")

    assert part in str(error.value)

    _nothing_written(tmp_path, file, beforehand)


def test_set_values_entry_with_wrong_field_writes_nothing(tmp_path):
    file = _config(tmp_path, {})
    beforehand = file.read_bytes()

    with pytest.raises(ValueError) as error:
        write.set_values(
            file, {"storage.blocklist": [{"type": "A", "rel_path": "x", "identifier": 42}]}, "Probe"
        )

    assert "storage.blocklist[0].identifier: wrong type" in str(error.value)
    _nothing_written(tmp_path, file, beforehand)


@pytest.mark.parametrize("present", [True, False])
def test_set_values_unknown_key(tmp_path, present):
    file = _config(tmp_path, {"ai": {"deadline_s": 900}})
    if not present:
        file.unlink()

    with pytest.raises(KeyError) as error:
        write.set_values(
            file, {"times.gives_not": 1, "ai.deadline_s": 60, "base": "x.json"}, "Probe"
        )

    assert "times.gives_not" in str(error.value)
    assert "base" in str(error.value)
    assert "ai.deadline_s" not in str(error.value)
    assert file.exists() is present
    assert not _bak(file).exists()
    assert _log(file) == []


def test_set_values_main_unknown_key(tmp_path):
    file = _config(tmp_path, {})

    with pytest.raises(KeyError, match="times.gives_not"):
        write.set_values(file, {"times.gives_not": 1}, "Probe")


def test_set_values_without_values_is_an_error(tmp_path):
    file = _config(tmp_path, {})

    with pytest.raises(ValueError, match="no value"):
        write.set_values(file, {}, "Probe")


@pytest.mark.parametrize("reason", ["", "   ", "\t\n"])
def test_set_values_without_reason_writes_nothing(tmp_path, reason):
    file = _config(tmp_path, {})
    beforehand = file.read_bytes()

    with pytest.raises(ValueError, match="Reason"):
        write.set_values(file, {"ai.deadline_s": 60}, reason)

    _nothing_written(tmp_path, file, beforehand)


@pytest.mark.parametrize(
    "content", ['{"ai": {"deadline_s": 60', "", "[1, 2]", "null", '{"times": {"rest_days": "Sa"}}']
)
def test_set_values_broken_file_stays(tmp_path, content):
    file = _config(tmp_path, content)
    beforehand = file.read_bytes()

    with pytest.raises(domain.RunImpossible) as error:
        write.set_values(file, {"ai.deadline_s": 60}, "Probe")

    assert str(file) in str(error.value)
    _nothing_written(tmp_path, file, beforehand)


def test_set_values_broken_file_names_json(tmp_path):
    file = _config(tmp_path, '{"ai": ')

    with pytest.raises(domain.RunImpossible, match="not JSON"):
        write.set_values(file, {"ai.deadline_s": 60}, "Probe")


def test_set_values_main_broken_file_stays(tmp_path):
    file = tmp_path / "config.json"
    file.write_bytes('{"company": {"name": "Müller"}}'.encode("cp1252"))
    beforehand = file.read_bytes()

    with pytest.raises(domain.RunImpossible):
        write.set_values(file, {"ai.deadline_s": 60}, "Probe")

    _nothing_written(tmp_path, file, beforehand)


def test_set_values_missing_base_aborts(tmp_path):
    file = _config(tmp_path, {"base": "config.company.json", "ai": {"deadline_s": 900}})
    beforehand = file.read_bytes()

    with pytest.raises(domain.RunImpossible, match="base config"):
        write.set_values(file, {"ai.deadline_s": 7200}, "Probe")

    _nothing_written(tmp_path, file, beforehand)


@pytest.mark.parametrize(
    ("config", "values"),
    [
        ({}, {"ai.deadline_s": 7200}),
        ({"ai": {"deadline_s": 900}}, {"ai.deadline_s": 900}),
        ({}, {"suspicion.share_percent": 2}),
        ({}, {"machine.volumes": []}),
        (
            {"storage": {"blocklist": [{"type": "A", "rel_path": "x"}]}},
            {"storage.blocklist": [{"type": "A", "rel_path": "x", "identifier": ""}]},
        ),
        ({}, {"ai.deadline_s": 7200, "times.rest_days": [5, 6], "company.name": ""}),
    ],
)
def test_set_values_same_value_is_not_written(tmp_path, config, values):
    file = _config(tmp_path, config)
    beforehand = file.read_bytes()

    assert write.set_values(file, values, "Probe") == {}

    _nothing_written(tmp_path, file, beforehand)


def test_set_values_same_value_from_the_base_is_not_written(tmp_path):
    _config(tmp_path, {"ai": {"deadline_s": 900}}, "config.company.json")
    file = _config(tmp_path, {"base": "config.company.json"})
    beforehand = file.read_bytes()

    assert write.set_values(file, {"ai.deadline_s": 900}, "Probe") == {}

    _nothing_written(tmp_path, file, beforehand)


def test_set_values_main_same_value_is_not_written(tmp_path):
    file = _config(tmp_path, {"times": {"quiet_window_end": 5}})
    beforehand = file.read_bytes()

    assert write.set_values(file, {"times.quiet_window_end": 5}, "Probe") == {}

    _nothing_written(tmp_path, file, beforehand)


def test_set_values_missing_file_with_default_creates_nothing(tmp_path):
    file = tmp_path / "config.json"

    assert write.set_values(file, {"ai.deadline_s": 7200}, "Probe") == {}

    assert not file.exists()
    assert _log(file) == []


def test_set_values_writes_only_what_changes(tmp_path):
    file = _config(tmp_path, {"ai": {"deadline_s": 900}})

    written = write.set_values(file, {"ai.deadline_s": 900, "company.name": "B"}, "Probe")

    assert written == {"company.name": "B"}
    assert _log(file) == [f'{TIME}\tconfig.json:company.name\t"B"\tProbe']


@pytest.mark.parametrize("turn", [1, -1], ids=["to the variable", "to the fixed path"])
def test_set_values_other_spelling_of_the_same_path_is_a_change(tmp_path, monkeypatch, turn):
    monkeypatch.setenv("VBKB_PROBE_ORT", "D:/nas")
    old, new = ["D:/nas/a", "%VBKB_PROBE_ORT%/a"][::turn]
    file = _config(tmp_path, {"machine": {"exchange": old, "volumes": [{"path": old}]}})
    values = {"machine.exchange": new, "machine.volumes": [{"path": new}]}

    assert write.set_values(file, values, "Probe") == values

    assert _json(file) == {"machine": {"exchange": new, "volumes": [{"path": new}]}}
    assert write.set_values(file, values, "Probe") == {}


def test_set_values_removed_path_comes_as_written_in_the_base(tmp_path, monkeypatch):
    monkeypatch.setenv("VBKB_PROBE_ORT", "D:/nas")
    written = "%VBKB_PROBE_ORT%/a"
    base = {"machine": {"exchange": written}}
    (tmp_path / "base.json").write_text(json.dumps(base), encoding="utf-8")
    file = _config(tmp_path, {"base": "base.json", "machine": {"exchange": "D:/own"}})

    answer = write.set_values(file, {}, "Probe", remove=["machine.exchange"])

    assert answer == {"machine.exchange": written}


def test_set_values_asks_just_before_writing(tmp_path):
    file = _config(tmp_path, {"ai": {"deadline_s": 900}})
    beforehand = file.read_bytes()
    asked = []

    def set_(value, agreed):
        def before_writing(raw):
            asked.append(raw)
            return agreed

        values = {"ai.deadline_s": value}
        return write.set_values(file, values, "Probe", before_writing=before_writing)

    assert set_(800, False) == {}
    _nothing_written(tmp_path, file, beforehand)
    assert set_(900, True) == {}
    assert asked == [{"ai": {"deadline_s": 800}}]
    assert set_(800, True) == {"ai.deadline_s": 800}
    assert _json(file) == {"ai": {"deadline_s": 800}}


def test_set_values_compares_with_the_own_list(tmp_path):
    """A supplemented term taken over into the own list is a change; the own list is none."""
    config = {
        "read": {"core_documents": ["A"]},
        "supplement": {"read": {"core_documents": ["B"]}},
    }
    file = _config(tmp_path, config)
    beforehand = file.read_bytes()

    assert write.set_values(file, {"read.core_documents": ["A"]}, "Probe") == {}
    _nothing_written(tmp_path, file, beforehand)

    new = {"read.core_documents": ["A", "B"]}
    assert write.set_values(file, new, "Probe") == new
    assert _json(file) == {**config, "read": {"core_documents": ["A", "B"]}}


# --- set_values: remove ----------------------------------------------------------------------


def test_remove_brings_back_the_default(tmp_path):
    file = _config(tmp_path, {"_why": "x", "ai": {"deadline_s": 900}, "company": {"name": "A"}})
    beforehand = file.read_bytes()

    assert write.set_values(file, {}, "zurück", remove=["ai.deadline_s"]) == {"ai.deadline_s": 7200}

    assert _json(file) == {"_why": "x", "ai": {}, "company": {"name": "A"}}
    assert _value(file, "ai.deadline_s") == 7200
    assert _bak(file).read_bytes() == beforehand
    assert _log(file) == [f"{TIME}\tconfig.json:ai.deadline_s\t7200\tzurück"]


def test_remove_brings_back_the_value_of_the_base(tmp_path):
    base = _config(tmp_path, {"ai": {"deadline_s": 900}}, "config.company.json")
    base_beforehand = base.read_bytes()
    file = _config(tmp_path, {"base": "config.company.json", "ai": {"deadline_s": 300}})

    assert write.set_values(file, {}, "zurück", remove=["ai.deadline_s"]) == {"ai.deadline_s": 900}

    assert _json(file) == {"base": "config.company.json", "ai": {}}
    assert base.read_bytes() == base_beforehand
    assert _value(file, "ai.deadline_s") == 900
    assert _log(file) == [f"{TIME}\tconfig.json:ai.deadline_s\t900\tzurück"]


def test_remove_reports_the_own_list_without_supplement(tmp_path):
    config = {
        "read": {"mail_extensions": ["x"]},
        "supplement": {"read": {"mail_extensions": ["mbox"]}},
    }
    file = _config(tmp_path, config)

    assert write.set_values(file, {}, "zurück", remove=["read.mail_extensions"]) == {
        "read.mail_extensions": ["msg", "eml"]
    }
    assert _value(file, "read.mail_extensions") == ["msg", "eml", "mbox"]


def test_remove_reports_the_default_of_the_language_set_with_it(tmp_path):
    key = "features.facts.months"
    file = _config(tmp_path, {"language": "en", "features": {"facts": {"months": ["x"]}}})

    written = write.set_values(file, {"language": "de"}, "Probe", remove=[key])

    assert written["language"] == "de"
    assert written[key][0] == "Januar"
    assert written[key] == _value(file, key)


def test_set_and_remove_is_one_write(tmp_path):
    file = _config(tmp_path, {"ai": {"deadline_s": 900}, "company": {"name": "A"}})
    beforehand = file.read_bytes()

    with pytest.raises(ValueError, match="company.name"):
        write.set_values(file, {"company.name": 5}, "Probe", remove=["ai.deadline_s"])
    _nothing_written(tmp_path, file, beforehand)

    written = write.set_values(file, {"company.name": "B"}, "Probe", remove=["ai.deadline_s"])

    assert written == {"company.name": "B", "ai.deadline_s": 7200}
    assert _json(file) == {"ai": {}, "company": {"name": "B"}}
    assert _bak(file).read_bytes() == beforehand
    assert _log(file) == [
        f'{TIME}\tconfig.json:company.name\t"B"\tProbe',
        f"{TIME}\tconfig.json:ai.deadline_s\t7200\tProbe",
    ]


def test_remove_of_an_absent_key_writes_nothing(tmp_path):
    _config(tmp_path, {"ai": {"deadline_s": 900}}, "config.company.json")
    file = _config(tmp_path, {"base": "config.company.json", "company": {}})
    beforehand = file.read_bytes()

    assert write.set_values(file, {}, "Probe", remove=["ai.deadline_s", "company.name"]) == {}

    _nothing_written(tmp_path, file, beforehand)


def test_remove_in_a_missing_file_creates_nothing(tmp_path):
    file = tmp_path / "config.json"

    assert write.set_values(file, {}, "Probe", remove=["ai.deadline_s"]) == {}

    assert not file.exists()


@pytest.mark.parametrize(
    ("values", "remove", "error"),
    [
        ({"ai.deadline_s": 60}, ["ai.deadline_s"], ValueError),
        ({}, "ai.deadline_s", ValueError),
        ({}, ["base"], KeyError),
        ({}, ["times.gives_not", "ai.deadline_s"], KeyError),
    ],
)
def test_remove_wrong_call_writes_nothing(tmp_path, values, remove, error):
    file = _config(tmp_path, {"ai": {"deadline_s": 900}})
    beforehand = file.read_bytes()

    with pytest.raises(error):
        write.set_values(file, values, "Probe", remove=remove)

    _nothing_written(tmp_path, file, beforehand)


def test_remove_that_uncovers_a_wrong_base_value_writes_nothing(tmp_path):
    _config(tmp_path, {"ai": {"deadline_s": "x"}}, "config.company.json")
    file = _config(tmp_path, {"base": "config.company.json", "ai": {"deadline_s": 300}})
    beforehand = file.read_bytes()

    with pytest.raises(domain.RunImpossible, match="ai.deadline_s"):
        write.set_values(file, {}, "Probe", remove=["ai.deadline_s"])

    _nothing_written(tmp_path, file, beforehand)


def test_remove_dry_run_writes_nothing(tmp_path):
    file = _config(tmp_path, {"ai": {"deadline_s": 900}})
    beforehand = file.read_bytes()

    assert write.set_values(file, {}, "Probe", remove=["ai.deadline_s"], test=True) == {
        "ai.deadline_s": 7200
    }

    _nothing_written(tmp_path, file, beforehand)


# --- set_values: dotted spellings ------------------------------------------------------------

MONTHS = "features.facts.months"
SPELLINGS = [
    pytest.param({MONTHS: ["x"]}, {}, id="dotted"),
    pytest.param({"features": {"facts.months": ["x"]}}, {"features": {}}, id="half-end"),
    pytest.param({"features.facts": {"months": ["x"]}}, {"features.facts": {}}, id="half-start"),
    pytest.param(
        {"features": {"facts": {"months": ["y"]}}, MONTHS: ["x"]},
        {"features": {"facts": {}}},
        id="nested-then-dotted",
    ),
    pytest.param(
        {MONTHS: ["x"], "features": {"facts": {"months": ["y"]}}},
        {"features": {"facts": {}}},
        id="dotted-then-nested",
    ),
    pytest.param(
        {
            "features": {"facts": {"months": ["y"]}, "facts.months": ["z"]},
            "features.facts": {"months": ["w"]},
            MONTHS: ["x"],
        },
        {"features": {"facts": {}}, "features.facts": {}},
        id="all",
    ),
]


@pytest.mark.parametrize(("config", "remainder"), SPELLINGS)
def test_remove_takes_out_every_spelling(tmp_path, config, remainder):
    file = _config(tmp_path, {"_why": "x", **config, "company.name": "A"})

    written = write.set_values(file, {}, "zurück", remove=[MONTHS])

    assert _json(file) == {"_why": "x", **remainder, "company.name": "A"}
    assert written[MONTHS][0] == "January"
    assert written == {MONTHS: _value(file, MONTHS)}


@pytest.mark.parametrize(("config", "remainder"), SPELLINGS)
def test_set_values_leaves_no_other_spelling(tmp_path, config, remainder):
    file = _config(tmp_path, {"_why": "x", **config, "company.name": "A"})

    assert write.set_values(file, {MONTHS: ["new"]}, "Probe") == {MONTHS: ["new"]}

    assert _value(file, MONTHS) == ["new"]
    features = {**remainder.get("features", {}), "facts": {"months": ["new"]}}
    assert _json(file) == {"_why": "x", **remainder, "features": features, "company.name": "A"}


def test_nested_file_is_written_character_for_character(tmp_path):
    """Order, comments and unknown keys stay; the set key keeps its place."""
    config = {
        "_why": "x",
        "features": {"facts": {"_note": "n", "months": ["y"], "legal_forms": ["f"]}},
        "zieten": {"typo": 1},
        "ai": {"deadline_s": 900, "_note": "n"},
        "company": {"name": "A"},
    }
    file = _config(tmp_path, config)

    write.set_values(file, {MONTHS: ["new"], "language": "en"}, "Probe", remove=["ai.deadline_s"])

    assert file.read_bytes().decode("utf-8") == (
        '{\n  "_why": "x",\n  "features": {\n    "facts": {\n      "_note": "n",\n'
        '      "months": [\n        "new"\n      ],\n      "legal_forms": [\n        "f"\n'
        '      ]\n    }\n  },\n  "zieten": {\n    "typo": 1\n  },\n  "ai": {\n'
        '    "_note": "n"\n  },\n  "company": {\n    "name": "A"\n  }\n}\n'
    )


# --- learned terms ---------------------------------------------------------------------------


def test_term_add_creates_file_and_logs(tmp_path):
    file = tmp_path / "config.json"

    new = write.term_add(file, {"read.core_documents": ["Gutachten"]}, "Kalibrierung 4711")

    assert new == {"read.core_documents": ["Gutachten"]}
    assert _json(file) == {"supplement": {"read": {"core_documents": ["Gutachten"]}}}
    assert _log(file) == [
        f"{TIME}\tconfig.json:supplement.read.core_documents\tGutachten\tKalibrierung 4711"
    ]
    assert _value(file, "read.core_documents") == ["Gutachten"]


def test_calibration_writes_one_line_per_term(tmp_path):
    """The line of the add: time, key, term (not the whole list), occasion."""
    file = _config(tmp_path, {"supplement": {"read": {"series_folder": ["Messung"]}}})

    write.term_add(
        file,
        {"read.series_folder": ["Fotos", "Daten"], "read.core_documents": ["Vertrag"]},
        "Kalibrierung 12",
    )

    assert _log(file) == [
        f"{TIME}\tconfig.json:supplement.read.series_folder\tFotos\tKalibrierung 12",
        f"{TIME}\tconfig.json:supplement.read.series_folder\tDaten\tKalibrierung 12",
        f"{TIME}\tconfig.json:supplement.read.core_documents\tVertrag\tKalibrierung 12",
    ]


def test_term_add_backs_up_the_old_state(tmp_path):
    file = _config(tmp_path, {"read": {"core_documents": ["Vertrag", "Plan"]}})
    beforehand = file.read_bytes()

    write.term_add(file, {"read.core_documents": ["Gutachten"]}, "Probe")

    assert _bak(file).read_bytes() == beforehand
    assert _json(file) == {
        "read": {"core_documents": ["Vertrag", "Plan"]},
        "supplement": {"read": {"core_documents": ["Gutachten"]}},
    }
    assert _value(file, "read.core_documents") == ["Vertrag", "Plan", "Gutachten"]


def test_term_add_appends_to_the_supplement(tmp_path):
    file = _config(tmp_path, {"supplement": {"read": {"core_documents": ["Gutachten"]}}})

    write.term_add(file, {"read.core_documents": ["Bericht"]}, "Probe")

    assert _json(file) == {"supplement": {"read": {"core_documents": ["Gutachten", "Bericht"]}}}


@pytest.mark.parametrize("term", ["vertrag", "VERTRAG", "gutachten", "Gutachten"])
def test_duplicate_is_ignored_without_writing(tmp_path, term):
    file = _config(
        tmp_path,
        {
            "read": {"core_documents": ["Vertrag"]},
            "supplement": {"read": {"core_documents": ["Gutachten"]}},
        },
    )
    beforehand = file.read_bytes()

    assert write.term_add(file, {"read.core_documents": [term]}, "P") == {}

    _nothing_written(tmp_path, file, beforehand)


def test_duplicate_in_the_input_counts_once(tmp_path):
    file = _config(tmp_path, {})

    new = write.term_add(file, {"read.core_documents": ["Bericht", "bericht", "Bericht"]}, "P")

    assert new == {"read.core_documents": ["Bericht"]}
    assert len(_log(file)) == 1


def test_duplicate_against_base_and_supplement(tmp_path):
    _config(
        tmp_path,
        {
            "read": {"core_documents": ["Vertrag"]},
            "supplement": {"read": {"core_documents": ["Gutachten"]}},
        },
        "config.company.json",
    )
    file = _config(tmp_path, {"base": "config.company.json"})
    beforehand = file.read_bytes()

    new = write.term_add(file, {"read.core_documents": ["VERTRAG", "gutachten"]}, "P")

    assert new == {}
    _nothing_written(tmp_path, file, beforehand)


@pytest.mark.parametrize(
    "key",
    [
        "read.gives_not",
        "read.threshold_series",
        "read.ocr_language",
        "read.phases",
        "dossier.header_fields",
        "dossier.tags",
        "supplement.read.core_documents",
        "core_documents",
    ],
)
def test_only_term_lists_under_read(tmp_path, key):
    file = tmp_path / "config.json"

    with pytest.raises(ValueError, match="not a term list"):
        write.term_add(file, {key: ["Begriff"]}, "P")

    assert not file.exists()
    assert _log(file) == []


@pytest.mark.parametrize("terms_", [[3], [""], ["  "], "Vertrag"])
def test_term_add_only_texts(tmp_path, terms_):
    file = tmp_path / "config.json"

    with pytest.raises(ValueError):
        write.term_add(file, {"read.core_documents": terms_}, "P")

    assert not file.exists()


def test_term_add_without_occasion_writes_nothing(tmp_path):
    file = tmp_path / "config.json"

    with pytest.raises(ValueError, match="Reason"):
        write.term_add(file, {"read.core_documents": ["Bericht"]}, " ")

    assert not file.exists()


def test_term_add_preserves_unknown_keys_comments_and_umlauts(tmp_path):
    file = _config(
        tmp_path,
        {
            "_comment": "Übersicht",
            "unknown": {"x": [1, 2]},
            "read": {"_hint": "nicht ändern", "series_folder": ["Messdaten"]},
        },
    )

    write.term_add(file, {"read.series_folder": ["Prüfberichte"]}, "Probe")

    text = file.read_text(encoding="utf-8")
    assert "Prüfberichte" in text and "\\u" not in text
    assert text.startswith('{\n  "_comment": "Übersicht",\n')
    assert _json(file) == {
        "_comment": "Übersicht",
        "unknown": {"x": [1, 2]},
        "read": {"_hint": "nicht ändern", "series_folder": ["Messdaten"]},
        "supplement": {"read": {"series_folder": ["Prüfberichte"]}},
    }


@pytest.mark.parametrize("content", ['{"read": ', "", '{"read": {"series_folder": "x"}}'])
def test_broken_file_is_not_overwritten_by_term_add(tmp_path, content):
    file = _config(tmp_path, content)
    beforehand = file.read_bytes()

    with pytest.raises(domain.RunImpossible):
        write.term_add(file, {"read.series_folder": ["Neu"]}, "Probe")

    _nothing_written(tmp_path, file, beforehand)


def test_term_add_dry_run_writes_nothing(tmp_path):
    file = _config(tmp_path, {})
    beforehand = file.read_bytes()

    new = write.term_add(file, {"read.core_documents": ["Bericht"]}, "P", test=True)

    assert new == {"read.core_documents": ["Bericht"]}
    _nothing_written(tmp_path, file, beforehand)


def test_base_and_machine_values(tmp_path):
    base = _config(
        tmp_path,
        {"ai": {"deadline_s": 900}, "read": {"core_documents": ["Vertrag"]}},
        "config.company.json",
    )
    file = _config(tmp_path, {"base": "config.company.json", "ai": {"deadline_s": 300}})

    assert _value(file, "ai.deadline_s") == 300
    assert _value(file, "read.core_documents") == ["Vertrag"]
    _config(
        tmp_path,
        {"ai": {"deadline_s": 900}, "read": {"core_documents": ["Vertrag", "Plan"]}},
        "config.company.json",
    )
    assert _value(file, "read.core_documents") == ["Vertrag", "Plan"]
    base_beforehand = base.read_bytes()

    write.term_add(file, {"read.core_documents": ["Gutachten"]}, "P")

    assert base.read_bytes() == base_beforehand
    assert _json(file) == {
        "base": "config.company.json",
        "ai": {"deadline_s": 300},
        "supplement": {"read": {"core_documents": ["Gutachten"]}},
    }
    assert _value(file, "read.core_documents") == ["Vertrag", "Plan", "Gutachten"]


def test_base_supplement_still_arrives_despite_learned_term(tmp_path):
    _config(tmp_path, {"read": {"core_documents": ["Vertrag"]}}, "config.company.json")
    file = _config(tmp_path, {"base": "config.company.json"})
    write.term_add(file, {"read.core_documents": ["Gutachten"]}, "P")

    _config(tmp_path, {"read": {"core_documents": ["Vertrag", "Bericht"]}}, "config.company.json")

    assert _value(file, "read.core_documents") == ["Vertrag", "Bericht", "Gutachten"]


def test_term_add_keeps_the_supplement_of_the_base(tmp_path):
    """Lists replace those of the base completely: the supplement of the base goes into the
    machine file too, otherwise it would be lost with the new term."""
    _config(
        tmp_path, {"supplement": {"read": {"core_documents": ["Vertrag"]}}}, "config.company.json"
    )
    file = _config(tmp_path, {"base": "config.company.json"})

    write.term_add(file, {"read.core_documents": ["Gutachten"]}, "P")

    assert _value(file, "read.core_documents") == ["Vertrag", "Gutachten"]


# --- changes: read the change log ----------------------------------------------------------------


def _log_bytes(tmp_path, data):
    (tmp_path / write.CHANGE_LOG).write_bytes(data)
    return tmp_path / "config.json"


def test_changes_newest_first_and_broken_lines_skipped(tmp_path):
    good = "2026-03-04T05:06:0{0}\tconfig.json:ai.deadline_s\t{0}\treason {0}\n"
    file = _log_bytes(
        tmp_path,
        good.format(1).encode()
        + b"half a line\n"
        + b"yesterday\tconfig.json:ai.deadline_s\t5\tx\n"
        + b"2026-03-04T05:06:07\tconfig.json:ai.deadline_s\t5\n"
        + b"2026-03-04T05:06:07\tconfig.json:\t5\tx\n"
        + b"2026-03-04T05:06:07\tconfig.json:ai.deadline_s\t\xff\tx\n"
        + b"\n"
        + good.format(2).encode()
        + b"2026-03-04T05:06:07\tconfig.js",
    )
    assert write.changes(file, 8) == (
        write.Change(datetime(2026, 3, 4, 5, 6, 2), "ai.deadline_s", "2", "reason 2"),
        write.Change(datetime(2026, 3, 4, 5, 6, 1), "ai.deadline_s", "1", "reason 1"),
    )
    assert [change.value for change in write.changes(file, 1)] == ["2"]
    assert write.changes(file, 0) == ()


def test_changes_reads_what_set_values_and_term_add_wrote(tmp_path):
    file = _config(tmp_path, {})
    write.set_values(file, {"company.tag": "a\u2028b"}, "first")
    write.term_add(file, {"read.core_documents": ["Gutachten"]}, "second")
    assert write.changes(file, 8) == (
        write.Change(NOW, "supplement.read.core_documents", "Gutachten", "second"),
        write.Change(NOW, "company.tag", '"a\u2028b"', "first"),
    )


def test_changes_leaves_out_another_config_in_the_same_folder(tmp_path):
    file = _config(tmp_path, {})
    other = _config(tmp_path, {}, "config.company.json")
    write.set_values(other, {"ai.deadline_s": 900}, "other")
    assert write.changes(file, 8) == ()


def test_changes_without_a_log_is_empty(tmp_path):
    assert write.changes(tmp_path / "config.json", 8) == ()


# --- restore ---------------------------------------------------------------------------------


@pytest.fixture
def folder(tmp_path):
    """The folder with files as they stand today, these files, and those of a backup."""
    now = {"base.json": b"base now", "config.json": b"config now", "same.json": b"same"}
    for name, data in now.items():
        (tmp_path / name).write_bytes(data)
    content = {
        "config.json": b"config then",
        "base.json": b"base then",
        "same.json": b"same",
        "new.json": b"new",
    }
    return tmp_path, now, content


def _lying(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def test_restore_writes_the_config_last_and_logs(folder, monkeypatch):
    place, _, content = folder
    written = []
    real = write.files.write_bytes

    def noted(path, data, **further):
        written.append(path.name)
        real(path, data, **further)

    monkeypatch.setattr(write.files, "write_bytes", noted)
    (place / "own.json").write_bytes(b"stays")
    assert write.restore(place / "config.json", content, {"times.active_days": 5}, "Back")
    assert [name for name in written if name in content] == ["base.json", "new.json", "config.json"]
    lying = _lying(place)
    log = lying.pop(write.CHANGE_LOG).decode()
    assert lying == {
        **content,
        "own.json": b"stays",
        "base.json.bak": b"base now",
        "config.json.bak": b"config now",
    }
    assert log == f"{TIME}\tconfig.json:times.active_days\t5\tBack\n"


@pytest.mark.parametrize("fails", ["base.json", "new.json", "config.json", write.CHANGE_LOG])
def test_restore_that_fails_on_the_way_puts_back_what_was_there(folder, monkeypatch, fails):
    """What was not there before may stay: nothing is ever deleted, and nothing refers to it."""
    place, now, content = folder
    real = write.files.write_bytes

    def full(path, data, **further):
        if path.name == fails:
            raise OSError(28, "No space left on device")
        real(path, data, **further)

    monkeypatch.setattr(write.files, "write_bytes", full)
    with pytest.raises(OSError):
        write.restore(place / "config.json", content, {"times.active_days": 5}, "Back")
    lying = _lying(place)
    assert {name: lying[name] for name in now} == now
    assert write.CHANGE_LOG not in lying


def test_restore_without_a_difference_or_release_writes_nothing(folder):
    place, now, content = folder
    file = place / "config.json"
    assert not write.restore(file, now, {}, "Back")
    assert not write.restore(file, content, {}, "Back", before_writing=lambda: False)
    with pytest.raises(ValueError):
        write.restore(file, {"base.json": b""}, {}, "Back")
    with pytest.raises(ValueError):
        write.restore(file, content, {}, " ")
    assert _lying(place) == now


def test_follow_up_sets_further_values_in_the_same_write(tmp_path):
    """It sees the values before and afterwards; in test mode it is asked too, nothing written."""
    file = tmp_path / "config.json"
    file.write_text("{}", encoding="utf-8")
    seen = []

    def follow_up(before, after, raw):
        seen.append((before["times.tick_s"], after["times.tick_s"], raw["times"]["tick_s"]))
        return {"company.name": "Example"}

    now = _lying(file.parent)
    old = load.load(file).values["times.tick_s"]
    values = {"times.tick_s": old + 1}
    new = {**values, "company.name": "Example"}
    assert write.set_values(file, values, "Test", follow_up=follow_up, test=True) == new
    assert _lying(file.parent) == now
    assert write.set_values(file, values, "Test", follow_up=follow_up) == new
    assert load.load(file).values["company.name"] == "Example"
    assert seen == [(old, old + 1, old + 1)] * 2
    assert write.set_values(file, values, "Test", follow_up=follow_up) == {}
    assert len(seen) == 2


def test_wrong_value_of_the_follow_up_writes_nothing(tmp_path):
    file = tmp_path / "config.json"
    file.write_text("{}", encoding="utf-8")
    now = _lying(file.parent)
    with pytest.raises(ValueError):
        write.set_values(
            file, {"times.active_days": 41}, "Test", follow_up=lambda *_: {"times.tick_s": "x"}
        )
    assert _lying(file.parent) == now
