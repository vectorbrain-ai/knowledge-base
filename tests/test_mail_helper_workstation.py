import json
import os
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import workstation
from vbkb_mail.settings import Settings

ASSETS = Path(__file__).resolve().parents[1] / "skills" / "vbkb-setup" / "assets"
SUFFIX = ".exe" if os.name == "nt" else ""


@pytest.fixture(autouse=True)
def user(tmp_path, monkeypatch):
    """An empty home folder and an empty `PATH`."""
    home = tmp_path / "user"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    # Windows also searches the current folder.
    monkeypatch.chdir(home)
    return home


def _write(path, text="", encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding)
    path.chmod(0o755)
    return path


def _block(folder, name="workstation"):
    text = (ASSETS / f"rules-{name}.md").read_text("utf-8")
    return text.replace("{{CONFIG_FOLDER}}", str(folder))


def _config(folder):
    return str(_write(folder / "setup.json", "{}"))


# --- setup.json ---


@pytest.mark.parametrize("quotes", ["{}", "`{}`", '"{}"', "'{}'", "  `{}`  "])
def test_setup_from_claude_rules(tmp_path, user, quotes):
    folder = tmp_path / "Büro & Co" / "config"
    setup = _config(folder)
    text = "# My rules\n\nBe brief.\n\n" + _block(quotes.format(folder))
    _write(user / ".claude" / "CLAUDE.md", text, "utf-8-sig")
    assert workstation.find_setup() == setup


def test_setup_from_opencode_rules(tmp_path, user):
    setup = _config(tmp_path / "config")
    _write(user / ".claude" / "CLAUDE.md", "# My rules\n")
    _write(user / ".config" / "opencode" / "AGENTS.md", _block(tmp_path / "config"))
    assert workstation.find_setup() == setup


def test_setup_from_opencode_rules_in_another_config_home(tmp_path, monkeypatch):
    setup = _config(tmp_path / "config")
    _write(tmp_path / "xdg" / "opencode" / "AGENTS.md", _block(tmp_path / "config"))
    assert workstation.find_setup() == ""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert workstation.find_setup() == setup


def test_claude_rules_come_first(tmp_path, user):
    setup = _config(tmp_path / "one")
    _config(tmp_path / "two")
    _write(user / ".claude" / "CLAUDE.md", _block(tmp_path / "one"))
    _write(user / ".config" / "opencode" / "AGENTS.md", _block(tmp_path / "two"))
    assert workstation.find_setup() == setup
    # A block whose folder is gone does not hide the other one.
    (tmp_path / "one").rename(tmp_path / "gone")
    assert workstation.find_setup() == str(tmp_path / "two" / "setup.json")


@pytest.mark.parametrize("order", [1, -1])
def test_with_two_blocks_the_workstation_counts(tmp_path, user, order):
    _config(tmp_path / "scan")
    setup = _config(tmp_path / "mine")
    blocks = [_block(tmp_path / "scan", "scan-machine"), _block(tmp_path / "mine")]
    _write(user / ".claude" / "CLAUDE.md", "\n".join(blocks[::order]))
    assert workstation.find_setup() == setup


def test_no_setup(tmp_path, user):
    assert workstation.find_setup() == ""
    rules = user / ".claude" / "CLAUDE.md"
    _config(tmp_path / "scan")
    _config(user / "relative")
    for text in (
        _block(tmp_path / "scan", "scan-machine"),
        _block("relative"),
        _block(""),
        _block("a\0b"),
        "# vbkb — workstation\n",
    ):
        _write(rules, text)
        assert workstation.find_setup() == ""
    rules.write_bytes(b"\xff\xfe\x00")
    assert workstation.find_setup() == ""


# --- Program ---


@pytest.mark.parametrize(
    ("ai", "place"), [("claude", ".local/bin/claude"), ("opencode", ".opencode/bin/opencode")]
)
def test_program_in_path_then_at_the_usual_place(tmp_path, user, ai, place):
    assert workstation.find_program(ai) == ""
    usual = _write(user / (place + SUFFIX))
    assert Path(workstation.find_program(ai)) == usual
    in_path = _write(tmp_path / "bin" / (ai + SUFFIX))
    assert os.path.normcase(workstation.find_program(ai)) == os.path.normcase(in_path)


def test_program_from_a_relative_path_entry_is_a_full_path(user, monkeypatch):
    program = _write(user / "tools" / ("claude" + SUFFIX))
    monkeypatch.setenv("PATH", "tools")
    found = workstation.find_program("claude")
    assert os.path.isabs(found)
    assert os.path.samefile(found, program)


@pytest.mark.parametrize(("windows", "name"), [(True, "claude.exe"), (False, "claude")])
def test_usual_place_on_both_systems(user, monkeypatch, windows, name):
    monkeypatch.setattr(workstation, "_WINDOWS", windows)
    folder = user / ".local" / "bin"
    _write(folder / name)
    assert Path(workstation.find_program("claude")) == folder / name


# --- opencode's configuration and the model ---


def test_opencode_config_is_merged(user):
    folder = user / ".config" / "opencode"
    assert workstation.opencode_config() == {}
    _write(
        folder / "opencode.json",
        json.dumps({"model": "a/one", "provider": {"a": {"x": 1}, "b": {"x": 1}}}),
    )
    _write(
        folder / "opencode.jsonc",
        """{
          // the later file wins
          "model": "b/two", /* "model": "c/three", */
          "provider": {"b": {"url": "http://localhost:1/v1, }", "q": "a \\" // b",},},
        }""",
        "utf-8-sig",
    )
    assert workstation.opencode_config() == {
        "model": "b/two",
        "provider": {"a": {"x": 1}, "b": {"url": "http://localhost:1/v1, }", "q": 'a " // b'}},
    }
    assert workstation.find_model("opencode") == "b/two"


@pytest.mark.parametrize("data", [b"", b"{", b"[]", b"\xff\xfe", b"[" * 200_000])
def test_opencode_config_unreadable(user, data):
    folder = user / ".config" / "opencode"
    _write(folder / "opencode.json", '{"model": "a/one"}')
    (folder / "opencode.jsonc").write_bytes(data)
    assert workstation.opencode_config() == {}
    assert workstation.find_model("opencode") == ""


@pytest.mark.parametrize("content", ["{}", '{"model": 5}', '{"model": null}'])
def test_no_model_is_not_guessed(user, content):
    _write(user / ".config" / "opencode" / "opencode.json", content)
    assert workstation.find_model("opencode") == ""


def test_claude_model():
    assert workstation.find_model("claude") == "sonnet"


# --- complete ---


def _settings(tmp_path, **values):
    return Settings(tmp_path / "mails", tmp_path / "answers", 30, **values)


def test_complete_with_nothing_here(tmp_path):
    expected = _settings(tmp_path, ai="claude", ai_model="sonnet")
    assert workstation.complete(_settings(tmp_path)) == expected


def test_complete_prefers_claude(tmp_path, user):
    setup = _config(tmp_path / "config")
    _write(user / ".claude" / "CLAUDE.md", _block(tmp_path / "config"))
    _write(user / ".config" / "opencode" / "opencode.json", '{"model": "a/one"}')
    opencode = _write(user / ".opencode" / "bin" / ("opencode" + SUFFIX))
    assert workstation.complete(_settings(tmp_path)) == _settings(
        tmp_path, setup=setup, ai="opencode", ai_program=str(opencode), ai_model="a/one"
    )
    claude = _write(user / ".local" / "bin" / ("claude" + SUFFIX))
    assert workstation.complete(_settings(tmp_path)) == _settings(
        tmp_path, setup=setup, ai="claude", ai_program=str(claude), ai_model="sonnet"
    )


def test_complete_keeps_what_is_set(tmp_path, user):
    _write(user / ".local" / "bin" / ("claude" + SUFFIX))
    full = _settings(tmp_path, setup="/s", ai="opencode", ai_program="/p", ai_model="m")
    assert workstation.complete(full) == full
    # Program and model belong to the chosen AI, not to the one that is installed.
    chosen = _settings(tmp_path, ai="opencode")
    assert workstation.complete(chosen) == chosen


# --- The AI of `setup.json` ---


def _both_programs(user):
    claude = _write(user / ".local" / "bin" / ("claude" + SUFFIX))
    opencode = _write(user / ".opencode" / "bin" / ("opencode" + SUFFIX))
    _write(user / ".config" / "opencode" / "opencode.json", '{"model": "a/one"}')
    return str(claude), str(opencode)


def _setup_with(tmp_path, content):
    return str(_write(tmp_path / "config" / "setup.json", content, "utf-8-sig"))


@pytest.mark.parametrize("found", [True, False])
@pytest.mark.parametrize("ai", ["claude", "opencode"])
def test_complete_takes_the_ai_of_the_setup(tmp_path, user, ai, found):
    claude, opencode = _both_programs(user)
    setup = _setup_with(tmp_path, json.dumps({"ai_agent": ai}))
    if found:
        _write(user / ".claude" / "CLAUDE.md", _block(tmp_path / "config"))
    done = workstation.complete(_settings(tmp_path, setup="" if found else setup))
    program, model = (claude, "sonnet") if ai == "claude" else (opencode, "a/one")
    assert done == _settings(tmp_path, setup=setup, ai=ai, ai_program=program, ai_model=model)


def test_the_saved_ai_comes_before_the_setup(tmp_path, user):
    claude, _ = _both_programs(user)
    setup = _setup_with(tmp_path, '{"ai_agent": "opencode"}')
    done = workstation.complete(_settings(tmp_path, setup=setup, ai="claude"))
    assert (done.ai, done.ai_program) == ("claude", claude)


@pytest.mark.parametrize(
    "content",
    [
        "{}",
        '{"ai_agent": ""}',
        '{"ai_agent": "other"}',
        '{"ai_agent": null}',
        '{"ai_agent": ["opencode"]}',
        '["opencode"]',
        "{",
        "[" * 200_000,
        None,
    ],
)
def test_without_a_usable_ai_in_the_setup_claude_comes_first(tmp_path, user, content):
    claude, _ = _both_programs(user)
    setup = str(tmp_path / "none.json") if content is None else _setup_with(tmp_path, content)
    done = workstation.complete(_settings(tmp_path, setup=setup))
    assert (done.ai, done.ai_program) == ("claude", claude)


def test_a_missing_program_of_the_setup_is_not_replaced(tmp_path, user):
    _write(user / ".local" / "bin" / ("claude" + SUFFIX))
    setup = _setup_with(tmp_path, '{"ai_agent": "opencode"}')
    done = workstation.complete(_settings(tmp_path, setup=setup))
    assert done == _settings(tmp_path, setup=setup, ai="opencode")


def test_no_model_of_the_setup_ai_is_no_reason_to_switch(tmp_path, user):
    _write(user / ".local" / "bin" / ("claude" + SUFFIX))
    opencode = _write(user / ".opencode" / "bin" / ("opencode" + SUFFIX))
    setup = _setup_with(tmp_path, '{"ai_agent": "opencode"}')
    done = workstation.complete(_settings(tmp_path, setup=setup))
    assert done == _settings(tmp_path, setup=setup, ai="opencode", ai_program=str(opencode))
