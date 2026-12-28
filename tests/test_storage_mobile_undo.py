"""Add-on `mobile_upload`, take-back and fixed names: `vbkb storage-take-back <identifier>
--since <time>` locks the identifier and moves its uploads since that point in time into
quarantine — unchanged ones out, changed ones only listed (for a stolen phone).

The uploads come from the intake with the test connector (world from
`test_storage_mobile_intake`); the quarantine lies under `<log folder>\\mobile_upload\\`.
"""

import json
import logging
from pathlib import Path

import pytest

from tests import test_storage_mobile_intake as accept_test
from tests.environment import locations as test_locations
from tests.test_storage_mobile_intake import BOSS, PDF, SECONDARY, TARGET, World
from vbkb import domain
from vbkb.addons import mobile_upload, questions
from vbkb.addons.mobile_upload import cli, key
from vbkb.config import module_directory, settings
from vbkb.storage import ledger

fake_clock = accept_test.fake_clock
world = accept_test.world


@pytest.fixture(autouse=True)
def _log(caplog):
    caplog.set_level(logging.INFO, logger=cli.__name__)


def _store(world: World, identifier: str, name: str, target: str = TARGET) -> str:
    world.ai(target)
    with world.book() as book:
        job = accept_test.attachment_job(world, book, identifier, world.attachment(name))
        return mobile_upload.accept(job)


def _take_back(world: World, *arguments: str) -> int:
    return cli.take_back([*arguments, "--config", str(world.locations.config)])


def _lines(caplog, part: str = "") -> list[str]:
    return [
        r.getMessage() for r in caplog.records if r.name == cli.__name__ and part in r.getMessage()
    ]


def _quarantine(world: World) -> Path:
    return world.locations.log_folder / key.ADDON / key.QUARANTINE


# --- Take-back --------------------------------------------------------------------------------


def test_take_back_with_unchanged_and_changed_file(world, fake_clock, caplog):
    """The identifier is locked; its uploads since that point in time with an unchanged checksum go
    into quarantine, changed ones stay and are only listed. Older uploads and those of other
    identifiers stay untouched."""
    folder = world.folder()
    _store(world, BOSS, "frueher.pdf")
    fake_clock.further(hours=2)
    _store(world, BOSS, "unveraendert.pdf")
    _store(world, BOSS, "geaendert.pdf")
    _store(world, SECONDARY, "fremd.pdf")
    (folder / "geaendert.pdf").write_bytes(b"am Arbeitsplatz bearbeitet")
    fake_clock.further(hours=1)

    assert _take_back(world, BOSS, "--since", "2026-12-12T09:00") == 0

    assert world.locations.config_read()["mobile_upload"]["locked"] == [BOSS]
    target_folder = _quarantine(world) / "2026-12-12_110000"
    assert [p.name for p in target_folder.iterdir()] == ["unveraendert.pdf"]
    assert (target_folder / "unveraendert.pdf").read_bytes() == PDF
    assert sorted(p.name for p in folder.iterdir()) == ["fremd.pdf", "frueher.pdf", "geaendert.pdf"]
    assert (folder / "geaendert.pdf").read_bytes() == b"am Arbeitsplatz bearbeitet"
    (out,) = _lines(caplog, "QUARANTÄNE")
    assert str(folder / "unveraendert.pdf") in out and str(target_folder) in out
    (change,) = _lines(caplog, "GEÄNDERT")
    assert str(folder / "geaendert.pdf") in change
    (total,) = _lines(caplog, "Rücknahme")
    assert "1 in die Quarantäne" in total and "1 geändert" in total


def test_after_the_lock_the_upload_accepts_nothing_more(world, fake_clock):
    world.folder()
    assert _take_back(world, BOSS, "--since", "2026-12-12") == 0
    answer = _store(world, BOSS, "neu.pdf")
    assert "gesperrt" in answer and world.files() == []


def test_already_locked_no_second_entry_and_gone_is_gone(world, fake_clock, caplog):
    """A second run does not lock twice; what is already in quarantine is missing from the file
    store and is only named."""
    world.folder()
    _store(world, BOSS, "a.pdf")
    fake_clock.further(minutes=5)
    assert _take_back(world, BOSS, "--since", "2026-12-12T07:00:00") == 0
    fake_clock.further(minutes=5)
    caplog.clear()
    assert _take_back(world, BOSS, "--since", "2026-12-12T07:00:00") == 0
    assert world.locations.config_read()["mobile_upload"]["locked"] == [BOSS]
    assert _lines(caplog, "schon gesperrt")
    (missing,) = _lines(caplog, "FEHLT")
    assert "a.pdf" in missing
    assert len(list(_quarantine(world).iterdir())) == 1


def test_same_name_twice_in_the_quarantine(world, fake_clock):
    """Two uploads with the same name from different folders: the second goes into a subfolder named
    after the number of its attempt, nothing overwritten."""
    world.folder()
    world.folder("1002/Verträge")
    _store(world, BOSS, "plan.pdf")
    _store(world, BOSS, "plan.pdf", "1002/Verträge")
    fake_clock.further(minutes=1)
    assert _take_back(world, BOSS, "--since", "2026-12-12") == 0
    target = _quarantine(world) / "2026-12-12_080100"
    find = sorted(p.relative_to(target).as_posix() for p in target.rglob("plan.pdf"))
    (secondary,) = [a for a in world.storage() if "1002" in a.target]
    assert find == [f"{secondary.id}/plan.pdf", "plan.pdf"]
    assert world.files() == []


# --- Command ----------------------------------------------------------------------------------


def test_unreadable_since_is_an_argument_error(world):
    assert _take_back(world, BOSS, "--since", "yesterday") == 2
    assert _take_back(world, BOSS) == 2
    assert "locked" not in world.locations.config_read().get("mobile_upload", {})


def test_help(world):
    assert cli.take_back(["--help"]) == 0


def test_addon_off_ends_with_message(world, caplog):
    world.a_places({"features": {"addons": [questions.ADDON]}})
    assert _take_back(world, BOSS, "--since", "2026-12-12") == 1
    assert _lines(caplog, "features.addons")
    assert "mobile_upload" not in world.locations.config_read()


def test_message_in_the_language_of_the_config(world, caplog):
    """What the command reports in the terminal comes from the add-on catalog, in the language
    of the config."""
    world.a_places({"language": "en", "features": {"addons": [questions.ADDON]}})
    assert _take_back(world, BOSS, "--since", "2026-12-12") == 1
    english = mobile_upload.WORDING.per_language["en"]["mobile_upload.cli.not_enabled"]
    assert _lines(caplog) == [english.format(setting="features.addons")]


def test_empty_identifier_is_not_locked(world, caplog):
    assert _take_back(world, "  ", "--since", "2026-12-12") == 1
    assert "mobile_upload" not in world.locations.config_read()


# --- Fixed names at the extension point -------------------------------------------------------


def test_fixed_names():
    assert mobile_upload.NEED == (questions.ADDON,)
    assert mobile_upload.ADDON_TYPES == (
        domain.AddonType(
            name="mobile_upload_storage",
            addon="mobile_upload",
            fields=("identifier", "channel", "source", "target", "checksum"),
        ),
    )
    assert mobile_upload.ADDON == key.ADDON
    assert mobile_upload.ATTACHMENTS is mobile_upload.accept
    assert set(mobile_upload.COMMANDS) == {"storage-take-back"}
    assert mobile_upload.COMMANDS["storage-take-back"][0] is cli.take_back
    assert not hasattr(mobile_upload, "daemons")
    assert not hasattr(mobile_upload, "TABLES")


def test_settings_and_defaults():
    """The defaults of the open add-on; what companies set more cautiously is in the customer
    add-on."""
    defaults = {e.key: (e.type, e.default) for e in mobile_upload.SETTINGS}
    assert defaults == {
        "mobile_upload.file_type": (
            "list",
            [
                "pdf",
                "doc",
                "docx",
                "xls",
                "xlsx",
                "ppt",
                "pptx",
                "jpg",
                "jpeg",
                "png",
                "gif",
                "tif",
                "tiff",
                "bmp",
                "webp",
                "heic",
                "dwg",
                "dxf",
                "zip",
                "eml",
                "msg",
            ],
        ),
        "mobile_upload.max_mb": ("figure", 50),
        "mobile_upload.per_day": ("figure", 50),
        "mobile_upload.blocked_folders": ("switch", True),
        "mobile_upload.locked": ("list", []),
    }


def test_without_questions_the_addon_drops_out(tmp_path):
    reason = {"ai": {"connector": ""}, "features": {"addons": [mobile_upload.ADDON]}}
    locations = test_locations.fresh_locations(tmp_path / "world", config=reason, example=False)
    _, directory = module_directory.read(settings.start(locations.config))
    assert directory.attachments is None
    assert mobile_upload.ADDON not in {addon.name for addon in directory.addons}
    (finding,) = [b for b in directory.findings if mobile_upload.ADDON in b.text]
    assert "needs" in finding.text and questions.ADDON in finding.text
    ledger.close(ledger.open_ledger(locations.log_folder))


def test_core_does_not_name_the_addon():
    """No module outside `vbkb\\addons\\` names the mobile upload."""
    vbkb_folder = Path(mobile_upload.__file__).resolve().parents[2]
    hit = [
        str(file.relative_to(vbkb_folder))
        for file in vbkb_folder.rglob("*.py")
        if "addons" not in file.relative_to(vbkb_folder).parts
        and "mobile_upload" in file.read_text(encoding="utf-8")
    ]
    assert hit == []


def test_config_with_the_keys_is_readable(world):
    world.a_places(
        {
            "mobile_upload": {
                "file_type": ["pdf"],
                "max_mb": 5,
                "per_day": 3,
                "locked": ["4711", "chef@beispiel.test"],
            }
        }
    )
    round_ = world.round()
    assert round_.value(key.LOCKED) == ["4711", "chef@beispiel.test"]
    assert json.loads(world.locations.config.read_text(encoding="utf-8"))["mobile_upload"]
