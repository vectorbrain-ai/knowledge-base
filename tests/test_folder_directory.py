"""Tests for `tasks.folder_directory`: all folders of the case volumes for the search at the
workstation, directly at the top of the memory.
"""

import shutil
from pathlib import Path

import pytest

from tests.environment import access
from tests.environment import locations as test_locations
from vbkb.config import settings
from vbkb.storage import web_folder
from vbkb.tasks import folder_directory

PATTERN = r"^(?P<number>\d{3,5})[ _](?P<name>.+)$"


def _source(kind: str, **more) -> dict:
    return {"type": kind, "number_pattern": PATTERN, "name_underscores": False, **more}


@pytest.fixture
def location(tmp_path: Path) -> test_locations.Locations:
    config = {
        "storage": {
            "sources": [
                _source(
                    "Projekt",
                    collection_folder=[
                        {"pattern": r"^Archiv (?P<year>\d{4})", "starting_at_year": 2020}
                    ],
                    exclude=["Privat"],
                ),
                _source("Angebot"),
            ]
        },
        "features": {"folder_directory": {"enabled": True, "depth": 3}},
    }
    location = test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)
    root = location.volume("Projekt")
    for kind in location.types:  # the listing is checked in full
        (location.volume(kind) / "_volume_marker").rmdir()
    for rel_path in (
        "101 Halle/Plaene",
        "Ablage/Kunde X/202 Siedlung/Unter",
        "Ablage/Kunde X/Mappe/Tiefer",
        "Privat/Geheim",
        "Archiv 2019/150 Alt",
    ):
        (root / rel_path).mkdir(parents=True)
    (root / "101 Halle" / "Plaene" / "Plan.txt").write_text("Plan\n", encoding="utf-8")
    return location


def _round(location: test_locations.Locations) -> settings.Settings:
    return settings.for_round(settings.start(location.config))


def _directory(location: test_locations.Locations) -> Path:
    return location.memory / web_folder.FOLDER_DIRECTORY


def _lines(location: test_locations.Locations) -> list[str]:
    text = _directory(location).read_text(encoding="utf-8")
    return [z for z in text.split("\n") if z and not z.startswith("#")]


def test_only_folders_up_to_the_case(location):
    """Cases end the walk, unrecognised folders stand down to the depth, collection folders
    with all years; locked and excluded ones are missing with everything below."""
    assert folder_directory.maintain(_round(location)) is folder_directory.Outcome.WRITTEN

    assert _lines(location) == [
        "Projekt\t101 Halle",
        "Projekt\tAblage",
        "Projekt\tAblage/Kunde X",
        "Projekt\tAblage/Kunde X/202 Siedlung",
        "Projekt\tAblage/Kunde X/Mappe",
        "Projekt\tArchiv 2019",
        "Projekt\tArchiv 2019/150 Alt",
    ]


def test_head_names_the_volumes(location):
    folder_directory.maintain(_round(location))

    lines = _directory(location).read_text(encoding="utf-8").split("\n")
    assert lines[0].startswith("# Folder directory: type")
    assert f"# Projekt\t{location.volume('Projekt')}" in lines
    assert f"# Angebot\t{location.volume('Angebot')}" in lines


def test_no_files_in_the_directory(location):
    folder_directory.maintain(_round(location))

    assert "Plan.txt" not in _directory(location).read_text(encoding="utf-8")


def test_locked_folder_is_missing_with_everything_below(location):
    location.config_change(
        {
            "storage": {
                "blocklist": [{"type": "Projekt", "rel_path": "Ablage/Kunde X", "identifier": ""}]
            }
        }
    )

    folder_directory.maintain(_round(location))

    assert _lines(location) == [
        "Projekt\t101 Halle",
        "Projekt\tAblage",
        "Projekt\tArchiv 2019",
        "Projekt\tArchiv 2019/150 Alt",
    ]


def test_depth_comes_from_the_config(location):
    location.config_change({"features": {"folder_directory": {"depth": 1}}})

    folder_directory.maintain(_round(location))

    assert "Projekt\tAblage" in _lines(location)
    assert "Projekt\tAblage/Kunde X" not in _lines(location)


def test_unchanged_is_not_rewritten(location):
    folder_directory.maintain(_round(location))

    assert folder_directory.maintain(_round(location)) is folder_directory.Outcome.UNCHANGED


def test_feature_off_gives_no_file(location):
    location.config_change({"features": {"folder_directory": {"enabled": False}}})

    assert folder_directory.maintain(_round(location)) is folder_directory.Outcome.DISABLED

    assert not _directory(location).exists()


def test_feature_switched_off_removes_the_old_file(location):
    folder_directory.maintain(_round(location))
    assert _directory(location).is_file()
    location.config_change({"features": {"folder_directory": {"enabled": False}}})

    assert folder_directory.maintain(_round(location)) is folder_directory.Outcome.REMOVE

    assert not _directory(location).exists()


def test_volume_not_reachable_leaves_the_old_directory(location):
    folder_directory.maintain(_round(location))
    beforehand = _directory(location).read_bytes()

    with access.rel_path(location.volume("Angebot")):
        assert folder_directory.maintain(_round(location)) is folder_directory.Outcome.UNREACHABLE

    assert _directory(location).read_bytes() == beforehand


def test_folder_with_number_counts_as_recognised_at_any_depth(location):
    """Depth 5: below "Ablage/Kunde X/202 Siedlung" nothing is left, below "Mappe" there is."""
    location.config_change({"features": {"folder_directory": {"depth": 5}}})

    folder_directory.maintain(_round(location))

    assert "Projekt\tAblage/Kunde X/Mappe/Tiefer" in _lines(location)
    assert "Projekt\tAblage/Kunde X/202 Siedlung/Unter" not in _lines(location)


def test_without_memory_it_is_a_fault(location):
    shutil.rmtree(location.memory)

    with pytest.raises(FileNotFoundError):
        folder_directory.maintain(_round(location))
