"""Tests for additional add-on folders (`features.addon_paths`): the search path of
`vbkb.addons`, invalid entries, a package name in two folders and the connector choice.

Every test writes small stand-in packages (`extra_demo`, `ai_demo`) below `tmp_path`.
"""

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import vbkb.addons
from tests.environment import locations as test_locations
from vbkb.base import processes
from vbkb.config import module_directory, settings
from vbkb.tasks import overall_check

OWN = Path(vbkb.addons.__file__).resolve().parent
CONNECTOR_SOURCE = (
    "from vbkb import domain\n"
    "\n"
    "CONNECTOR = domain.AiConnector(name='demo', launch=lambda settings, job: None)\n"
)


@pytest.fixture(autouse=True)
def search_path():
    """Restores the search path of `vbkb.addons` and the loaded stand-in modules after each
    test, so no other test notices the folders written here."""
    path = list(vbkb.addons.__path__)
    modules = {k: v for k, v in sys.modules.items() if k.startswith("vbkb.addons.")}
    yield
    vbkb.addons.__path__ = path
    for key in [k for k in sys.modules if k.startswith("vbkb.addons.")]:
        if key not in modules:
            del sys.modules[key]
    sys.modules.update(modules)
    importlib.invalidate_caches()


def _package(folder: Path, name: str, source: str = "COMMANDS = {}\n") -> Path:
    package = folder / name
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(source, encoding="utf-8")
    return package


def _read(tmp_path: Path, addons: list[str], paths: list[str]):
    """Reads a round with a fresh config below `tmp_path` (one root per call)."""
    root = tmp_path / f"root{len(list(tmp_path.glob('root*')))}"
    location = test_locations.fresh_locations(
        root,
        config={
            "language": "en",
            "features": {"addons": addons, "addon_paths": paths},
            "ai": {"connector": ""},
        },
    )
    return module_directory.read(settings.start(location.config))[1]


def _texts(directory) -> str:
    return "\n".join(finding.text for finding in directory.findings)


def _running(directory) -> set[str]:
    return {addon.name for addon in directory.addons}


def _search() -> list[Path]:
    return [Path(p).resolve() for p in vbkb.addons.__path__]


def test_extra_folder_loads_addon(tmp_path):
    extra = tmp_path / "extra"
    _package(extra, "extra_demo")
    directory = _read(tmp_path, ["extra_demo"], [str(extra)])
    assert _running(directory) == {"extra_demo"}
    assert directory.findings == ()
    assert _search() == [OWN, extra.resolve()]


def test_missing_folder_is_reported(tmp_path):
    extra = tmp_path / "extra"
    _package(extra, "extra_demo")
    missing = tmp_path / "missing"
    directory = _read(tmp_path, ["extra_demo"], [str(missing), str(extra)])
    assert str(missing) in _texts(directory)
    assert _running(directory) == {"extra_demo"}
    assert missing.resolve() not in _search()


def test_overall_check_reports_missing_folder(tmp_path):
    """`vbkb check` brings the message about the missing folder, the other add-ons still run."""
    extra = tmp_path / "extra"
    _package(extra, "extra_demo")
    missing = tmp_path / "missing"
    location = test_locations.fresh_locations(
        tmp_path / "root",
        config={
            "language": "en",
            "features": {"addons": ["extra_demo"], "addon_paths": [str(missing), str(extra)]},
            "ai": {"connector": ""},
        },
    )
    texts = [finding.text for finding in overall_check.check(location.config, programs={})]
    assert any(str(missing) in text for text in texts)
    assert not any("extra_demo" in text for text in texts)


def test_relative_path_is_reported(tmp_path):
    directory = _read(tmp_path, [], ["addons_extra"])
    assert "must be absolute" in _texts(directory)
    assert _search() == [OWN]


def test_same_name_in_two_folders_does_not_load(tmp_path):
    extra = tmp_path / "extra"
    twin = _package(extra, "mail")
    _package(extra, "extra_demo")
    directory = _read(tmp_path, ["mail", "extra_demo"], [str(extra)])
    text = _texts(directory)
    assert _running(directory) == {"extra_demo"}
    assert str(OWN / "mail") in text and str(twin) in text
    assert len(directory.findings) == 1


def test_search_path_has_each_folder_once(tmp_path):
    extra = tmp_path / "extra"
    _package(extra, "extra_demo")
    _read(tmp_path, ["extra_demo"], [str(extra)])
    _read(tmp_path, ["extra_demo"], [str(extra), str(extra)])
    assert _search().count(extra.resolve()) == 1
    directory = _read(tmp_path, ["extra_demo"], [])
    assert extra.resolve() not in _search()
    assert "extra_demo" not in _running(directory)


def test_connector_in_extra_folder_is_offered(tmp_path):
    extra = tmp_path / "extra"
    _package(extra, "ai_demo", CONNECTOR_SOURCE)
    _read(tmp_path, [], [str(extra)])
    offers = {offer.name: offer for offer in module_directory.connectors()}
    assert offers["demo"].connector is not None and offers["demo"].reason is None


# --- A daemon in a fresh process (`VBKB_ADDON_PATHS`) ----------------------------------------

PATH_PRINTER = "import json\nimport vbkb.addons\nprint(json.dumps(list(vbkb.addons.__path__)))\n"


def _start(environment: dict[str, str]) -> subprocess.CompletedProcess:
    """`python -m vbkb.addons.extra_demo` in a fresh process, in the code folder, like the tick
    starts a daemon."""
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "vbkb.addons.extra_demo"],
        cwd=processes.code_folder(),
        env=environment,
        capture_output=True,
        timeout=60,
    )


def test_daemon_from_extra_folder_starts_in_fresh_process(tmp_path):
    """With the variable the fresh process finds the module before any config is read; relative,
    missing and repeated entries are left out silently. Without it the module is not found."""
    extra = tmp_path / "extra"
    (_package(extra, "extra_demo") / "__main__.py").write_text(PATH_PRINTER, encoding="utf-8")
    entries = ["relative_folder", str(tmp_path / "missing"), str(extra), str(extra), str(OWN)]
    environment = {k: v for k, v in os.environ.items() if k != module_directory.PATHS_VARIABLE}

    started = _start({**environment, module_directory.PATHS_VARIABLE: os.pathsep.join(entries)})

    assert started.returncode == 0, started.stderr.decode("utf-8", "replace")
    path = [Path(entry).resolve() for entry in json.loads(started.stdout)]
    assert path == [OWN, extra.resolve()]
    without = _start(environment)
    assert without.returncode != 0
    assert "No module named vbkb.addons.extra_demo" in without.stderr.decode("utf-8", "replace")


def test_reading_keeps_module_hung_in_by_the_variable(tmp_path):
    """A daemon that reads its config after the start keeps its module: the same setting gives
    the same folders, nothing is forgotten."""
    extra = tmp_path / "extra"
    _package(extra, "extra_demo")
    vbkb.addons.__path__ = vbkb.addons.search_path(list(vbkb.addons.__path__), str(extra))
    module = importlib.import_module("vbkb.addons.extra_demo")

    directory = _read(tmp_path, ["extra_demo"], [str(extra)])

    assert sys.modules["vbkb.addons.extra_demo"] is module
    assert _running(directory) == {"extra_demo"}
    assert _search().count(extra.resolve()) == 1
