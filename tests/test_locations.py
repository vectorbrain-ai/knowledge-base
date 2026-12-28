"""Tests of `locations`: the derived locations of a round, immutable."""

import dataclasses
import re
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.config import locations, settings


def _locations(tmp_path, config=None):
    test = test_locations.fresh_locations(tmp_path, config=config, example=False)
    round_ = settings.for_round(settings.start(test.config))
    return test, locations.compose(round_)


def _three_sources(tmp_path):
    """Quote, project (folder without number -> general), general with two volumes."""
    return {
        "machine": {
            "volumes": [
                {"type": "Angebot", "path": str(tmp_path / "A")},
                {"type": "Projekt", "path": str(tmp_path / "P")},
                {"type": "Allgemein", "path": str(tmp_path / "V")},
                {"type": "Allgemein", "path": str(tmp_path / "T"), "name": "Technik"},
            ]
        },
        "storage": {
            "sources": [
                {"type": "Angebot", "dossier_folder": "Angebote"},
                {"type": "Projekt", "without_number": "general"},
                {"type": "Allgemein", "only_text": True, "key_prefix": "AL-"},
            ]
        },
    }


def test_the_three_locations_and_the_config(tmp_path):
    test, result = _locations(tmp_path)
    assert result.config == test.config
    assert result.memory == test.memory
    assert result.work_dir == test.work_dir
    assert result.log_folder == test.log_folder


def test_work_data_location_via_config(tmp_path):
    """The work dir of the config is the location of the work data, without a fixed subfolder."""
    own = tmp_path / "own_work_dir"
    _, result = _locations(tmp_path, {"machine": {"work_dir": str(own)}})
    assert result.work_dir == own


def test_inbox_default_and_override(tmp_path):
    """Default `<memory>\\_Requests` (not in the work dir), an own value wins."""
    test, result = _locations(tmp_path)
    assert result.inbox == test.memory / "_Requests"
    own = tmp_path / "exchange"
    _, result = _locations(tmp_path / "two", {"machine": {"exchange": str(own)}})
    assert result.inbox == own


def test_compose_run_from_the_config(tmp_path):
    """Sources in the order of the file, per type its volumes and its dossier folder."""
    test, result = _locations(tmp_path)
    assert [q.type for q in result.sources] == ["Projekt", "Angebot"]
    project = result.source("Projekt")
    assert project.volumes == (
        locations.Volume(type="Projekt", path=test.volume("Projekt"), name=""),
    )
    assert project.dossier_folder == test.memory / "Projekt"


def test_compose_run_every_branch_of_the_derivation(tmp_path):
    """Second volume of the `only_text` type, free folders from the projects volume
    (`without_number: general`), dossier folder per type, none for free folders."""
    test, result = _locations(tmp_path, _three_sources(tmp_path))
    assert [q.type for q in result.sources] == ["Angebot", "Projekt", "Allgemein"]
    quote, project, general = result.sources
    assert quote.dossier_folder == test.memory / "Angebote"
    assert project.dossier_folder == test.memory / "Projekt"
    assert general.dossier_folder is None
    assert quote.volumes == (locations.Volume(type="Angebot", path=tmp_path / "A", name=""),)
    assert project.volumes == (locations.Volume(type="Projekt", path=tmp_path / "P", name=""),)
    assert general.volumes == (
        locations.Volume(type="Allgemein", path=tmp_path / "V", name=""),
        locations.Volume(type="Allgemein", path=tmp_path / "T", name="Technik"),
        locations.Volume(type="Projekt", path=tmp_path / "P", name=""),
    )


def test_general_without_own_volume_gets_free_folders_from_the_projects_volume(tmp_path):
    values = _three_sources(tmp_path)
    values["machine"]["volumes"] = values["machine"]["volumes"][:2]
    _, result = _locations(tmp_path, values)
    assert result.source("Allgemein").volumes == (
        locations.Volume(type="Projekt", path=tmp_path / "P", name=""),
    )


def test_without_number_general_without_free_folder_source_adds_nothing(tmp_path):
    values = _three_sources(tmp_path)
    values["storage"]["sources"] = values["storage"]["sources"][:2]
    _, result = _locations(tmp_path, values)
    assert [q.type for q in result.sources] == ["Angebot", "Projekt"]
    assert len(result.source("Projekt").volumes) == 1


def test_volume_under_which_a_path_lies(tmp_path):
    """The volume of a path, also one on the volume of another type; for nested ones the deepest;
    outside all volumes none."""
    values = _three_sources(tmp_path)
    values["machine"]["volumes"].append({"type": "Angebot", "path": str(tmp_path / "P" / "A")})
    _, result = _locations(tmp_path, values)
    assert result.volume(tmp_path / "P" / "Verwaltung").type == "Projekt"
    assert result.volume(tmp_path / "P").path == tmp_path / "P"
    assert result.volume(tmp_path / "P" / "A" / "4711").path == tmp_path / "P" / "A"
    assert result.volume(tmp_path / "T" / "Geräte").name == "Technik"
    assert result.volume(tmp_path / "X") is None


def test_own_volumes_without_those_of_other_types(tmp_path):
    _, result = _locations(tmp_path, _three_sources(tmp_path))
    general = result.source("Allgemein")
    assert [vol.path for vol in general.own_volumes] == [tmp_path / "V", tmp_path / "T"]


def test_source_that_reads_the_free_folders_of_a_volume(tmp_path):
    """The `only_text` source for its own volumes and those of `general`; none for the others."""
    _, result = _locations(tmp_path, _three_sources(tmp_path))
    quote, project, general = result.sources
    for volume in general.own_volumes + project.volumes:
        assert result.free_folder_source(volume) == general
    assert result.free_folder_source(quote.volumes[0]) is None


def test_source_without_volume_and_volume_without_source(tmp_path):
    values = {
        "machine": {"volumes": [{"type": "Fremd", "path": str(tmp_path / "F")}]},
        "storage": {"sources": [{"type": "Auftrag"}]},
    }
    _, result = _locations(tmp_path, values)
    assert [(q.type, q.volumes) for q in result.sources] == [("Auftrag", ())]


@pytest.mark.parametrize(
    ("values", "name"),
    [
        ({"machine": {"volumes": [{"type": "Projekt", "path": ""}]}}, "volumes[0].path"),
        (
            {"machine": {"volumes": [{"type": "Projekt", "path": "Projekte"}]}},
            "volumes[0].path",
        ),
        ({"machine": {"exchange": "exchange"}}, "machine.exchange"),
    ],
)
def test_empty_or_incomplete_path_does_not_allow_a_run(tmp_path, values, name):
    """An empty path would mean "current folder"; reading would then silently be something else."""
    with pytest.raises(domain.RunImpossible, match=re.escape(name)):
        _locations(tmp_path, values)


def test_dossier_folder(tmp_path):
    """Dossier folder per type; free folders, unknown type and type without source yield nothing."""
    test, result = _locations(tmp_path, _three_sources(tmp_path))
    assert result.dossier_folder("Angebot") == test.memory / "Angebote"
    assert result.dossier_folder("Allgemein") is None
    assert result.dossier_folder("Unbekannt") is None
    assert result.source("Unbekannt") is None


def test_run_carries_only_derived_values(tmp_path):
    """Only locations, no copies of simple values (pattern, prefix, switch ...)."""
    fields = {f.name for f in dataclasses.fields(locations.Locations)}
    assert fields == {"config", "memory", "work_dir", "log_folder", "inbox",
                      "sources"}  # fmt: skip
    assert {f.name for f in dataclasses.fields(locations.Source)} == {
        "type",
        "dossier_folder",
        "volumes",
    }
    assert {f.name for f in dataclasses.fields(locations.Volume)} == {"type", "path", "name"}


def test_run_is_immutable(tmp_path):
    _, result = _locations(tmp_path, _three_sources(tmp_path))
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.memory = tmp_path
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.sources[0].type = "x"
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.sources[0].volumes[0].path = tmp_path
    assert isinstance(result.sources, tuple)
    assert isinstance(result.sources[0].volumes, tuple)


def test_run_is_immutable_also_from_list_and_dictionary(tmp_path):
    """Built from or replaced by lists, it is taken over and frozen, not shared."""
    volumes = [locations.Volume(type="X", path=tmp_path, name="")]
    source = locations.Source(type="X", dossier_folder=None, volumes=volumes)
    volumes.append(locations.Volume(type="Y", path=tmp_path, name=""))
    assert source.volumes == (locations.Volume(type="X", path=tmp_path, name=""),)
    _, result = _locations(tmp_path)
    items = [source]
    new = dataclasses.replace(result, sources=items)
    items.clear()
    assert new.sources == (source,)


def test_default_location_of_the_config_is_in_the_configuration_folder(tmp_path):
    """`<Config>\\pipeline\\config.json` next to the code; the old location does not count."""
    code = tmp_path / "pipeline"
    location = locations.config_default(code)
    assert location == tmp_path / "_Config" / "pipeline" / "config.json"
    assert location != code.parent / "config.json"
    real = locations.config_default()
    code_folder = Path(__file__).resolve().parent.parent
    assert real == code_folder.parent / "_Config" / "pipeline" / "config.json"


def test_each_test_reads_its_own_config(tmp_path):
    """The location comes as an argument; all locations of the sample lie in the test folder."""
    test, result = _locations(tmp_path)
    for location in (result.config, result.memory, result.work_dir,
                result.log_folder, result.inbox):  # fmt: skip
        assert location.is_relative_to(tmp_path), location
    assert result.config != locations.config_default()
