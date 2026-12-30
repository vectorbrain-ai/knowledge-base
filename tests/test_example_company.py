"""Example companies: `example_company.py` of the setup skill lists, fetches and unpacks them.

No test reaches the net: `--from` names a folder with the attachments of a release.
"""

import datetime
import hashlib
import http.client
import importlib.util
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "vbkb-setup" / "assets" / "example_company.py"
SKILL = SCRIPT.parents[1] / "SKILL.md"
NEW_FILES = ROOT / "skills" / "vbkb-navigation" / "assets" / "new_files.py"
GUIDE = SCRIPT.with_name("example-company.md")
NAME = "vbkb-example-de-kaelte.zip"
FOLDER = "Kunden/Hölscher/2026-014 Kälte"
CASE = f"files/{FOLDER}/"
LONG_AGO = "2024-07-02T10:00:00.250000"
LATER = "2024-07-03T11:30:01"

PAGE = (
    '<a href="file:///@@VBKB_URL@@/files/Kunden/H%C3%B6lscher/x.txt">x</a>'
    '<button data-path="@@VBKB_SLASH@@/files/Kunden/Hölscher/x.txt">'
    '{"file:///@@VBKB_URL@@/files/x.txt": "@@VBKB_BELOW@@/files/x.txt"}'
)
KEY = r'{"folder_path": "@@VBKB_JSON@@\\files\\Kunden\\Hölscher", "other": "a\\b"}'
CASE_PAGE = "folder_path: '@@VBKB_NATIVE@@\\files\\Kunden\\Hölscher'\nA line with a\\b\n"


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("example_company", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _package(folder: Path, extra: dict[str, bytes | None] | None = None) -> None:
    """Packs a company and lists it in the directory; `None` in `extra` leaves a file out."""
    content = {
        f"{CASE}x.txt": b"@@VBKB_SLASH@@ stays in a document",
        "memory/page.html": PAGE.encode(),
        "memory/key.json": KEY.encode(),
        "memory/_Project.md": CASE_PAGE.encode(),
        "config.json": b'{"machine": {"memory": "@@VBKB_JSON@@\\\\memory"}}',
        "times.json": json.dumps({CASE: LATER, f"{CASE}x.txt": LONG_AGO}).encode(),
        **(extra or {}),
    }
    folder.mkdir(exist_ok=True)
    file = folder / NAME
    with zipfile.ZipFile(file, "w") as z:
        for name, raw in content.items():
            if raw is not None:
                z.writestr(name, raw)
    companies = [_company("de", sha256=hashlib.sha256(file.read_bytes()).hexdigest())]
    (folder / "vbkb-examples.json").write_text(json.dumps({"companies": companies}), "utf-8")


def _company(language: str, file: str = NAME, sha256: str = "") -> dict:
    return {"file": file, "language": language, "title": file, "sha256": sha256, "size": 1}


@pytest.fixture
def release(tmp_path):
    """A folder with the attachments of a release: one package and the directory."""
    folder = tmp_path / "release"
    _package(folder)
    return folder


def _run(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def _get(release: Path, target: Path) -> subprocess.CompletedProcess:
    return _run("get", NAME, target, "--code", ROOT, "--from", release)


def test_unpacked_with_the_paths_of_this_computer(release, tmp_path):
    target = tmp_path / "Prüf Ort ñ" / "Kälte"
    result = _get(release, target)
    assert result.returncode == 0, result.stderr
    page = (target / "memory" / "page.html").read_text("utf-8")
    file = target / "files" / "Kunden" / "Hölscher" / "x.txt"
    assert file.as_uri() in page
    assert f'data-path="{file.as_posix()}"' in page
    assert json.loads((target / "memory" / "key.json").read_text("utf-8")) == {
        "folder_path": str(file.parent),
        "other": "a\\b",
    }
    case_page = (target / "memory" / "_Project.md").read_text("utf-8")
    assert case_page == f"folder_path: '{file.parent}'\nA line with a\\b\n"
    config = json.loads((target / "config.json").read_text("utf-8"))
    assert config["machine"]["memory"] == str(target / "memory")
    assert not [p for p in (target / "memory").iterdir() if "@@VBKB" in p.read_text("utf-8")]


def test_the_documents_stay_as_they_are(release, tmp_path):
    assert _get(release, tmp_path / "t").returncode == 0
    file = tmp_path / "t" / CASE / "x.txt"
    assert file.read_bytes() == b"@@VBKB_SLASH@@ stays in a document"


def test_path_below_the_drive(script):
    marked = '"@@VBKB_BELOW@@/files/x"'
    assert script.insert(marked, r"C:\a b\ö", windows=True) == '"a%20b/%C3%B6/files/x"'
    assert script.insert(marked, "/home/a b", windows=False) == '"home/a%20b/files/x"'


def test_linux_turns_the_backslashes_of_the_path_only(script):
    assert script.insert(CASE_PAGE, "/srv/ö x", windows=False) == (
        "folder_path: '/srv/ö x/files/Kunden/Hölscher'\nA line with a\\b\n"
    )
    assert json.loads(script.insert(KEY, "/srv/ö x", windows=False)) == {
        "folder_path": "/srv/ö x/files/Kunden/Hölscher",
        "other": "a\\b",
    }
    assert 'href="file:///srv/%C3%B6/files/' in script.insert(PAGE, "/srv/ö", windows=False)


def test_times_of_files_and_folders_in_local_time(release, tmp_path):
    """The program compares both with what it remembers; else it would read every case again."""
    assert _get(release, tmp_path / "t").returncode == 0

    def changed(path: Path) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(path.stat().st_mtime)

    case = tmp_path / "t" / CASE
    assert changed(case) == datetime.datetime.fromisoformat(LATER)
    assert changed(case / "x.txt") == datetime.datetime.fromisoformat(LONG_AGO)


@pytest.mark.parametrize("state", ["As of", "Stand", "Estado a"])
def test_nothing_is_new_right_after_unpacking(release, tmp_path, state):
    """A file that the index does not name (member of a series, excluded) counts by the time it
    was created here, and that is always after the time in the package."""
    case = "memory/Kunden/2026-014 Kälte/"
    head = f"# Index\n\n{state}: "
    rest = "\n4 files\n\n## Fotos\n- Serie: x#.txt — 3 files\n"
    times = {CASE: LATER, f"{CASE}x.txt": LONG_AGO, f"{case}_Document_Index.md": LONG_AGO}
    extra = {
        f"{case}_Document_Index.md": f"{head}{LATER}{rest}".encode(),
        "times.json": json.dumps({**times, case: LATER}).encode(),
    }
    _package(release, extra)
    assert _get(release, tmp_path / "t").returncode == 0
    index = tmp_path / "t" / case / "_Document_Index.md"
    folder = tmp_path / "t" / CASE

    def new_files() -> list[str]:
        call = [sys.executable, "-B", "-X", "utf8", str(NEW_FILES), str(index), str(folder)]
        result = subprocess.run(
            call, capture_output=True, text=True, encoding="utf-8", timeout=60, check=True
        )
        return result.stdout.splitlines()

    last_read, *found = new_files()
    assert found == ["nothing new"]
    as_of = last_read.removeprefix("last read: ")
    assert index.read_bytes().decode() == f"{head}{as_of}{rest}"
    for path, time in ((index, LONG_AGO), (index.parent, LATER)):
        changed = datetime.datetime.fromtimestamp(path.stat().st_mtime)
        assert changed == datetime.datetime.fromisoformat(time)

    added = folder / "later.txt"
    added.write_text("x")
    after = datetime.datetime.fromisoformat(as_of).timestamp() + 1
    os.utime(added, (after, after))
    assert any(line.startswith("new ") and "later.txt" in line for line in new_files())


def test_the_navigation_skill_comes_from_the_code_folder(release, tmp_path):
    assert _get(release, tmp_path / "t").returncode == 0
    here = tmp_path / "t" / ".claude" / "skills" / "vbkb-navigation" / "SKILL.md"
    assert here.read_bytes() == (ROOT / "skills" / "vbkb-navigation" / "SKILL.md").read_bytes()


def test_an_existing_folder_is_not_touched(release, tmp_path):
    target = tmp_path / "t"
    target.mkdir()
    (target / "mine.txt").write_text("mine")
    result = _get(release, target)
    assert result.returncode == 1
    assert "already exists" in result.stderr
    assert [p.name for p in target.iterdir()] == ["mine.txt"]


def _nothing_left(result, tmp_path, message):
    assert result.returncode == 1
    assert message in result.stderr
    assert "Traceback" not in result.stderr
    assert not (tmp_path / "t").exists()
    assert not (tmp_path / "t.part").exists()


def test_a_damaged_package_is_refused(release, tmp_path):
    with (release / NAME).open("ab") as f:
        f.write(b"x")
    _nothing_left(_get(release, tmp_path / "t"), tmp_path, "checksum")


def test_a_path_out_of_the_target_is_refused(release, tmp_path):
    _package(release, {"../out.txt": b"x"})
    _nothing_left(_get(release, tmp_path / "t"), tmp_path, "outside")
    assert not (tmp_path / "out.txt").exists()


def test_a_break_in_the_middle_is_cleaned_up(release, tmp_path):
    _package(release, {"times.json": None})
    _nothing_left(_get(release, tmp_path / "t"), tmp_path, "times.json")


def test_no_net_or_no_attachment_is_one_sentence(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    _nothing_left(_get(empty, tmp_path / "t"), tmp_path, "cannot be loaded")
    assert _run("list", "de", "--code", ROOT, "--from", empty).returncode == 1


def test_a_company_that_is_not_in_the_directory(release, tmp_path):
    result = _run("get", "other.zip", tmp_path / "t", "--code", ROOT, "--from", release)
    _nothing_left(result, tmp_path, "other.zip")


@pytest.mark.parametrize(
    ("language", "files"),
    [("de", ["d"]), ("en", ["e", "g"]), ("en_gb", ["e", "g"]), ("es", ["s"]), ("fr", ["e", "g"])],
)
def test_only_the_companies_of_the_language(script, language, files):
    companies = [
        _company("de", "d"),
        _company("en", "e"),
        _company("en_gb", "g"),
        _company("es", "s"),
    ]
    assert [c["file"] for c in script.of_language(companies, language)] == files


def test_list_prints_the_directory(release):
    result = _run("list", "de", "--code", ROOT, "--from", release)
    assert [c["file"] for c in json.loads(result.stdout)] == [NAME]


def test_the_release_is_the_one_of_the_installed_version(script, tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "vbkb"\nversion = "1.2.3.4"\n')
    address = script.release(tmp_path)  # without the operator's name: no test may hold it
    assert address.startswith("https://github.com/")
    assert address.endswith("/knowledge-base/releases/download/v1.2.3.4")


def test_the_skill_leads_to_the_guide_before_the_folders_are_asked():
    """In step 0 for whoever does not know what a dossier looks like, in step 1 for everyone."""
    text = SKILL.read_text("utf-8")
    scan = text.index("## Scan machine")
    first = text.index("1. **Language and company:**", scan)
    memory = text.index("2. **Memory:**", first)
    assert "assets/example-company.md" in text[scan:first]
    assert "assets/example-company.md" in text[first:memory]


def test_the_guide_names_the_script_and_the_config_switch():
    text = GUIDE.read_text("utf-8")
    assert "example_company.py" in text
    assert "<script> list" in text
    assert "<script> get" in text
    assert "--config" in text


def test_the_description_is_not_cut_off():
    description = next(
        line for line in SKILL.read_text("utf-8").splitlines() if line.startswith("description: ")
    )
    assert "example company" in description
    assert len(description.removeprefix("description: '")) <= 1025  # with the closing quote


def test_an_apostrophe_in_the_path(script):
    """In the header of a page the path stands in single quotes; there YAML wants it doubled."""
    page = "folder_path: '@@VBKB_NATIVE@@\\files'\nIn @@VBKB_NATIVE@@\\files\n"
    assert script.insert(page, r"C:\O'Neil", windows=True) == (
        "folder_path: 'C:\\O''Neil\\files'\nIn C:\\O'Neil\\files\n"
    )
    assert script.insert(page, "/srv/O'Neil", windows=False) == (
        "folder_path: '/srv/O''Neil/files'\nIn /srv/O'Neil/files\n"
    )


def test_a_broken_attempt_is_named_as_such(release, tmp_path):
    (tmp_path / "t.part").mkdir()
    result = _get(release, tmp_path / "t")
    assert result.returncode == 1
    assert "broken attempt" in result.stderr
    assert not (tmp_path / "t").exists()
    assert (tmp_path / "t.part").exists()


def test_a_download_that_breaks_off_is_one_sentence(script, monkeypatch):
    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            raise http.client.IncompleteRead(b"x")

    monkeypatch.setattr(script.urllib.request, "urlopen", lambda *_, **__: Answer())
    with pytest.raises(script.Refused, match="cannot be loaded"):
        script.load("https://example.org", "x.zip")


def test_the_rules_of_the_example_name_the_code_folder(release, tmp_path):
    _package(release, {"CLAUDE.md": b"skill: @@VBKB_CODE@@"})
    assert _get(release, tmp_path / "t").returncode == 0
    assert (tmp_path / "t" / "CLAUDE.md").read_text("utf-8") == f"skill: {ROOT}"
