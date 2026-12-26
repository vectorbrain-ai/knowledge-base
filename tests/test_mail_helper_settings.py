import json
import os
import subprocess
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import settings
from vbkb_mail.formats import MailError


def _error(home, mails, answers, keep_days=30):
    with pytest.raises(MailError) as caught:
        settings.save(home, str(mails), str(answers), keep_days)
    return caught.value.code


def test_proposal(tmp_path):
    assert settings.proposal(tmp_path) == settings.Settings(
        tmp_path / "mails", tmp_path / "answers", 30
    )


def test_load_without_file(tmp_path):
    assert settings.load(tmp_path) is None


def test_save_creates_folders_and_load_returns_the_same(tmp_path):
    home = tmp_path / "home"
    mails, answers = tmp_path / "Büro & 50%" / "mails", tmp_path / "answers"
    saved = settings.save(home, str(mails), str(answers), 0)
    assert saved == settings.Settings(mails, answers, 0)
    assert settings.load(home) == saved
    assert mails.is_dir() and answers.is_dir()
    assert [path.name for path in home.iterdir()] == ["settings.json"]
    assert json.loads((home / "settings.json").read_text("utf-8")) == {
        "mails": str(mails),
        "answers": str(answers),
        "keep_days": 0,
        "setup": "",
        "ai": "",
        "ai_program": "",
        "ai_model": "",
    }


def _save(tmp_path, **values):
    folders = str(tmp_path / "mails"), str(tmp_path / "answers")
    return settings.save(tmp_path / "home", *folders, 30, **values)


@pytest.mark.parametrize("form", ["{}", "  {}\n", '"{}"', "'{}'", ' " {} " '])
def test_ai_and_setup_are_saved(tmp_path, form):
    drive = tmp_path / "Büro & 50%"
    drive.mkdir()
    setup, program = drive / "setup.json", drive / "claude.exe"
    setup.write_text("{}")
    program.write_text("")
    saved = _save(
        tmp_path,
        setup=form.format(setup),
        ai="claude",
        ai_program=form.format(program),
        ai_model=" opus ",
    )
    assert (saved.setup, saved.ai_program) == (str(setup), str(program))
    assert (saved.ai, saved.ai_model) == ("claude", "opus")
    assert settings.load(tmp_path / "home") == saved
    # A network drive that is off does not make the settings unreadable.
    drive.rename(tmp_path / "off")
    assert settings.load(tmp_path / "home") == saved


@pytest.mark.parametrize("field", ["setup", "ai_program"])
def test_bad_files_leave_the_old_settings(tmp_path, field):
    before = _save(tmp_path, ai="opencode")
    missing = str(tmp_path / "missing")
    for value, code, values in (
        ("file", "path_not_absolute", {"folder": "file"}),
        (f'"{missing}"', "file_missing", {"path": missing}),
        (str(tmp_path), "file_missing", {"path": str(tmp_path)}),
        (missing + "\0", "file_missing", {"path": missing + "\0"}),
    ):
        with pytest.raises(MailError) as caught:
            _save(tmp_path, **{field: value})
        assert (caught.value.code, caught.value.values) == (code, values)
    assert settings.load(tmp_path / "home") == before


@pytest.mark.parametrize("ai", ["gemini", "Claude", None, 5])
def test_unknown_ai(tmp_path, ai):
    with pytest.raises(MailError) as caught:
        _save(tmp_path, ai=ai)
    assert (caught.value.code, caught.value.values) == ("bad_value", {"field": "ai"})
    assert not list(tmp_path.iterdir())


def test_load_file_from_before_the_ai_fields(tmp_path):
    old = {"mails": str(tmp_path / "mails"), "answers": str(tmp_path / "answers"), "keep_days": 30}
    (tmp_path / "settings.json").write_text(json.dumps(old), "utf-8")
    assert settings.load(tmp_path) == settings.proposal(tmp_path)


def test_load_accepts_bom(tmp_path):
    settings.save(tmp_path, str(tmp_path / "mails"), str(tmp_path / "answers"), 30)
    path = tmp_path / "settings.json"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    assert settings.load(tmp_path) == settings.proposal(tmp_path)


@pytest.mark.parametrize(
    ("mails", "answers", "code"),
    [
        ("mails", "{tmp}/answers", "path_not_absolute"),
        ("{tmp}/mails", "", "path_not_absolute"),
        ("{tmp}/mails", "{tmp}/x/../mails", "same_folder"),
        ("{tmp}/mails", "{tmp}/mails/answers", "nested_folder"),
        ("{tmp}/answers/deep/mails", "{tmp}/answers", "nested_folder"),
        ("{tmp}/file/mails", "{tmp}/answers", "folder_not_creatable"),
        ("{tmp}/mails", "{tmp}/file", "folder_not_creatable"),
        ("{tmp}/ma\0ils", "{tmp}/answers", "folder_not_creatable"),
    ],
)
def test_bad_folders_leave_the_old_file(tmp_path, mails, answers, code):
    settings.save(tmp_path, str(tmp_path / "old_mails"), str(tmp_path / "old_answers"), 7)
    before = (tmp_path / "settings.json").read_bytes()
    (tmp_path / "file").write_text("x")
    assert _error(tmp_path, mails.format(tmp=tmp_path), answers.format(tmp=tmp_path)) == code
    assert (tmp_path / "settings.json").read_bytes() == before


def test_similar_names_are_not_nested(tmp_path):
    settings.save(tmp_path, str(tmp_path / "mails"), str(tmp_path / "mails_answers"), 30)


@pytest.mark.skipif(os.name != "nt", reason="case matters elsewhere")
def test_case_does_not_matter_on_windows(tmp_path):
    assert _error(tmp_path, tmp_path / "Büro", tmp_path / "BÜRO") == "same_folder"
    assert _error(tmp_path, tmp_path / "Büro", tmp_path / "BÜRO" / "a") == "nested_folder"


@pytest.mark.skipif(os.name != "nt", reason="these are different names elsewhere")
@pytest.mark.parametrize("ending", [".", " ", "..", ". "])
def test_windows_ignores_dots_and_spaces_at_the_end(tmp_path, ending):
    mails = tmp_path / "mails"
    # First while the folder is missing, then with it: Windows looks up only what exists.
    for _ in range(2):
        assert _error(tmp_path, mails, f"{mails}{ending}") == "same_folder"
        assert _error(tmp_path, f"{mails}{ending}", mails / "answers") == "nested_folder"
        assert _error(tmp_path, mails, tmp_path / "mails." / "answers") == "nested_folder"
        mails.mkdir(exist_ok=True)


def test_links_are_followed(tmp_path):
    (tmp_path / "mails").mkdir()
    link = tmp_path / "link"
    if os.name == "nt":
        command = ["cmd", "/c", "mklink", "/J", str(link), str(tmp_path / "mails")]
        subprocess.run(command, check=True, capture_output=True)
    else:
        link.symlink_to(tmp_path / "mails", target_is_directory=True)
    assert _error(tmp_path, tmp_path / "mails", link) == "same_folder"
    assert _error(tmp_path, tmp_path / "mails", link / "answers") == "nested_folder"


@pytest.mark.parametrize("keep_days", [-1, 1.5, "30", True, None])
def test_bad_keep_days(tmp_path, keep_days):
    code = _error(tmp_path, tmp_path / "mails", tmp_path / "answers", keep_days)
    assert code == "bad_keep_days"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "change",
    [
        {"mails": None},
        {"mails": "relative"},
        {"answers": 5},
        {"keep_days": -1},
        {"keep_days": "30"},
        {"setup": None},
        {"setup": "relative"},
        {"ai": ["claude"]},
        {"ai": "gemini"},
        {"ai_program": 5},
        {"ai_model": {}},
    ],
)
def test_load_rejects_bad_values(tmp_path, change):
    good = {"mails": str(tmp_path / "m"), "answers": str(tmp_path / "a"), "keep_days": 30}
    (tmp_path / "settings.json").write_text(json.dumps(good | change), "utf-8")
    with pytest.raises(MailError) as caught:
        settings.load(tmp_path)
    assert caught.value.code == "settings_unreadable"


@pytest.mark.parametrize("data", [b"", b"{", b"[]", b"{}", b"\xff\xfe"])
def test_load_unreadable_then_saved_again(tmp_path, data):
    (tmp_path / "settings.json").write_bytes(data)
    with pytest.raises(MailError) as caught:
        settings.load(tmp_path)
    assert caught.value.code == "settings_unreadable"
    settings.save(tmp_path, str(tmp_path / "mails"), str(tmp_path / "answers"), 30)
    assert settings.load(tmp_path) == settings.proposal(tmp_path)


def test_write_json_failure_keeps_the_old_file(tmp_path, monkeypatch):
    path = tmp_path / "senders.json"
    settings.write_json(path, {"a": 1})

    def fail(source, target):
        assert Path(source).parent == tmp_path
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail)
        with pytest.raises(PermissionError):
            settings.write_json(path, {"a": 2})
    assert json.loads(path.read_text("utf-8")) == {"a": 1}
    settings.write_json(path, {"a": 3})
    assert json.loads(path.read_text("utf-8")) == {"a": 3}
    assert list(tmp_path.iterdir()) == [path]


def test_write_json_keeps_half_an_emoji(tmp_path):
    path = tmp_path / "x.json"
    settings.write_json(path, "Grüße \ud83d")
    assert "Grüße" in path.read_text("utf-8")
    assert json.loads(path.read_text("utf-8")) == "Grüße \ud83d"
