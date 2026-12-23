"""Tests of the docs in the memory: `docs.store` and the command `vbkb docs`.

The folder `doku\\` of the code folder is the only source; it is stored whole in the fixed
folder in the root of the memory, whose name comes from the wordings. A second call replaces
it completely, nothing outside the folder is touched.
"""

import json
import re
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import cli, domain
from vbkb.base import log
from vbkb.tasks import docs

CODE_FOLDER = Path(__file__).resolve().parent.parent
LOG_LINE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} [A-Z]+ ")


def _source(folder: Path, files: dict[str, str]) -> Path:
    for rel_path, text in files.items():
        file = folder / rel_path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode("utf-8"))
    return folder


def _stock(folder: Path) -> dict[str, bytes | None]:
    """Every entry under the folder: a file with content, a folder as `None`."""
    return {
        entry.relative_to(folder).as_posix(): (entry.read_bytes() if entry.is_file() else None)
        for entry in sorted(folder.rglob("*"))
    }


@pytest.fixture
def memory(tmp_path) -> Path:
    folder = tmp_path / "Gedaechtnis"
    folder.mkdir()
    return folder


# --- Place and name ---------------------------------------------------------------------------


def test_source_is_the_docs_folder_of_the_code_folder():
    assert docs.SOURCE == CODE_FOLDER / "docs"


def test_name_of_the_folder_is_fixed_english():
    assert docs.FOLDER == "Knowledge-Base-Docs"


def test_folder_is_created_in_the_root_of_the_memory(tmp_path, memory):
    source = _source(tmp_path / "docs", {"LIESMICH.md": "Doku folgt.\n", "part/a.md": "ä\n"})

    target = docs.store(memory, source)

    assert target == memory / "Knowledge-Base-Docs"
    assert _stock(target) == {
        "LIESMICH.md": b"Doku folgt.\n",
        "part": None,
        "part/a.md": "ä\n".encode(),
    }
    # The source stays as it was.
    assert _stock(source) == _stock(target)


def test_name_comes_from_the_constant(tmp_path, memory, monkeypatch):
    monkeypatch.setattr(docs, "FOLDER", "Andere Doku")
    source = _source(tmp_path / "docs", {"LIESMICH.md": "x\n"})

    target = docs.store(memory, source)

    assert target == memory / "Andere Doku"
    assert sorted(p.name for p in memory.iterdir()) == ["Andere Doku"]


# --- Replace completely, never mix ------------------------------------------------------------


def test_second_call_replaces_the_folder_completely(tmp_path, memory):
    first = _source(tmp_path / "first", {"a.md": "alt\n", "part/b.md": "alt\n", "c.md": "alt\n"})
    secondary = _source(tmp_path / "secondary", {"c.md": "neu\n", "new/d.md": "neu\n"})
    target = docs.store(memory, first)
    # What someone put in the docs folder is not part of the source and goes with it.
    (target / "eigene Notiz.md").write_bytes(b"von Hand\n")

    assert docs.store(memory, secondary) == target

    assert _stock(target) == {"c.md": b"neu\n", "new": None, "new/d.md": b"neu\n"}


def test_a_call_with_the_same_source_gives_the_same_folder(tmp_path, memory):
    source = _source(tmp_path / "docs", {"LIESMICH.md": "x\n"})
    docs.store(memory, source)
    beforehand = _stock(memory)

    docs.store(memory, source)

    assert _stock(memory) == beforehand


# --- Nothing outside the folder ---------------------------------------------------------------


def test_nothing_outside_the_folder_is_touched(tmp_path, memory):
    _source(
        memory,
        {
            "Projekte/1001 Halle/_Project.md": "Akte\n",
            "Knowledge-Base-Docs-alt/x.md": "fremd\n",
            "Knowledge-Base-Docs.md": "fremd\n",
            "Web/index.html": "<html></html>\n",
        },
    )
    outside = tmp_path / "neben dem Gedaechtnis.md"
    outside.write_text("neben\n", encoding="utf-8")
    source = _source(tmp_path / "docs", {"LIESMICH.md": "x\n"})
    beforehand = _stock(memory)
    times = {p: p.stat().st_mtime_ns for p in memory.rglob("*")}

    docs.store(memory, source)
    docs.store(memory, source)

    afterwards = _stock(memory)
    folder = "Knowledge-Base-Docs"
    inside = {
        rel_path
        for rel_path in afterwards
        if rel_path == folder or rel_path.startswith(folder + "/")
    }
    assert {
        rel_path: value for rel_path, value in afterwards.items() if rel_path not in inside
    } == beforehand
    assert {p: p.stat().st_mtime_ns for p in memory.rglob("*") if p in times} == times
    assert outside.read_text(encoding="utf-8") == "neben\n"
    # No intermediate folders remain.
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "Gedaechtnis",
        "docs",
        "neben dem Gedaechtnis.md",
    ]


# --- Impossible -------------------------------------------------------------------------------


def test_without_source_impossible_and_nothing_changed(tmp_path, memory):
    source = _source(tmp_path / "docs", {"LIESMICH.md": "x\n"})
    docs.store(memory, source)
    beforehand = _stock(memory)

    with pytest.raises(domain.RunImpossible, match="fehlt im Programm"):
        docs.store(memory, tmp_path / "gibt es nicht")

    assert _stock(memory) == beforehand


def test_without_memory_impossible_and_nothing_created(tmp_path):
    source = _source(tmp_path / "docs", {"LIESMICH.md": "x\n"})
    memory = tmp_path / "Gedaechtnis"

    with pytest.raises(domain.RunImpossible, match="Gedächtnis ist nicht erreichbar"):
        docs.store(memory, source)

    assert not memory.exists()


# --- vbkb docs --------------------------------------------------------------------------------


@pytest.fixture
def location(tmp_path, monkeypatch) -> test_locations.Locations:
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    return test_locations.fresh_locations(tmp_path / "locations", example=False)


def _output(capsys) -> list[str]:
    lines = capsys.readouterr().out.splitlines()
    return [line for line in lines if not LOG_LINE.match(line)]


def test_command_is_in_the_table():
    assert "docs" in cli.COMMANDS


def test_command_stores_the_docs_in_the_memory_of_the_config(
    tmp_path, location, capsys, monkeypatch
):
    source = _source(tmp_path / "docs", {"LIESMICH.md": "Doku folgt.\n"})
    monkeypatch.setattr(docs, "SOURCE", source)

    assert cli.main(["docs", "--config", str(location.config)]) == 0

    target = location.memory / "Knowledge-Base-Docs"
    assert _stock(target) == {"LIESMICH.md": b"Doku folgt.\n"}
    assert _output(capsys) == [f"Doku abgelegt: {target}"]


def test_command_without_source_returns_1(tmp_path, location, capsys, monkeypatch):
    monkeypatch.setattr(docs, "SOURCE", tmp_path / "gibt es nicht")

    assert cli.main(["docs", "--config", str(location.config)]) == 1

    assert not (location.memory / "Knowledge-Base-Docs").exists()
    output = _output(capsys)
    assert len(output) == 1 and "fehlt im Programm" in output[0]


def test_command_without_config_returns_1(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)

    assert cli.main(["docs", "--config", str(tmp_path / "missing.json")]) == 1
    assert _output(capsys)


# --- Docs of the hung-in modules ---------------------------------------------------------------


def _package(folder: Path, name: str, files: dict[str, str] | None) -> Path:
    """A package `name` in `folder`; `files` are put under its `docs` (None: no docs folder)."""
    package = folder / name
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text("raise RuntimeError('never loaded')\n", encoding="utf-8")
    if files is not None:
        _source(package / "docs", files)
    return package


def test_module_docs_land_under_addons_name(tmp_path, memory):
    source = _source(tmp_path / "docs", {"core.md": "kern\n"})
    mounts = tmp_path / "mounts"
    _package(mounts, "alpha", {"a.md": "a\n", "sub/b.md": "b\n"})

    target = docs.store(memory, source, (mounts,))

    assert _stock(target) == {
        "core.md": b"kern\n",
        "addons": None,
        "addons/alpha": None,
        "addons/alpha/a.md": b"a\n",
        "addons/alpha/sub": None,
        "addons/alpha/sub/b.md": b"b\n",
    }


def test_module_without_docs_leaves_nothing(tmp_path, memory):
    source = _source(tmp_path / "docs", {"core.md": "kern\n"})
    mounts = tmp_path / "mounts"
    _package(mounts, "alpha", None)
    (mounts / "plain" / "docs").mkdir(parents=True)  # no __init__.py: not a package

    target = docs.store(memory, source, (mounts,))

    assert _stock(target) == {"core.md": b"kern\n"}


def test_missing_mount_folder_is_skipped(tmp_path, memory):
    source = _source(tmp_path / "docs", {"core.md": "kern\n"})

    target = docs.store(memory, source, (tmp_path / "gibt es nicht",))

    assert _stock(target) == {"core.md": b"kern\n"}


def test_same_package_name_first_folder_wins(tmp_path, memory):
    source = _source(tmp_path / "docs", {"core.md": "kern\n"})
    _package(tmp_path / "one", "alpha", {"a.md": "eins\n"})
    _package(tmp_path / "two", "alpha", {"a.md": "zwei\n", "x.md": "x\n"})

    target = docs.store(memory, source, (tmp_path / "one", tmp_path / "two"))

    assert _stock(target / "addons") == {"alpha": None, "alpha/a.md": b"eins\n"}


def test_failing_module_copy_keeps_the_old_state(tmp_path, memory, monkeypatch):
    first = _source(tmp_path / "first", {"old.md": "alt\n"})
    target = docs.store(memory, first)
    beforehand = _stock(memory)
    mounts = tmp_path / "mounts"
    _package(mounts, "alpha", {"a.md": "a\n"})
    real = docs.shutil.copytree

    def failing(src, dst, *args, **kwargs):
        if "alpha" in str(src):
            raise OSError("boom")
        return real(src, dst, *args, **kwargs)

    monkeypatch.setattr(docs.shutil, "copytree", failing)
    source = _source(tmp_path / "docs", {"core.md": "kern\n"})

    with pytest.raises(OSError):
        docs.store(memory, source, (mounts,))

    assert _stock(memory) == beforehand
    assert target.is_dir()


def test_command_passes_the_addon_paths(tmp_path, location, monkeypatch):
    source = _source(tmp_path / "docs", {"core.md": "kern\n"})
    monkeypatch.setattr(docs, "SOURCE", source)
    mounts = tmp_path / "mounts"
    _package(mounts, "alpha", {"a.md": "a\n"})
    config = json.loads(location.config.read_text(encoding="utf-8"))
    config.setdefault("features", {})["addon_paths"] = [str(mounts), str(tmp_path / "none")]
    location.config.write_text(json.dumps(config), encoding="utf-8")

    assert cli.main(["docs", "--config", str(location.config)]) == 0

    target = location.memory / "Knowledge-Base-Docs"
    assert (target / "addons" / "alpha" / "a.md").read_bytes() == b"a\n"
