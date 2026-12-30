"""Tests for `base.files`: three-valued reading, atomic writing, creating, long paths."""

import codecs
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from tests.environment import access, places
from tests.environment.fake_clock import FakeClock
from vbkb.base import clock, files

only_windows_drive = pytest.mark.skipif(sys.platform != "win32", reason="Laufwerksbuchstabe")
only_windows_lock = pytest.mark.skipif(
    sys.platform != "win32", reason="unter Linux sperrt ein geöffnetes Programm keine Datei"
)
only_windows_long_paths = pytest.mark.skipif(
    sys.platform != "win32", reason="lange Pfade (\\\\?\\) und mbcs gibt es nur unter Windows"
)


def _clock(monkeypatch) -> FakeClock:
    fake_clock = FakeClock(clock.now())
    fake_clock.insert(monkeypatch, clock)
    return fake_clock


def _remainders(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".tmp"))


# --- three-valued reading: value / missing / unreadable ----------------------------------------


def test_missing_is_none(tmp_path):
    """A file that does not exist reads as "missing", not as a fault."""
    assert files.read_bytes(tmp_path / "key.json") is None
    assert files.read_text(tmp_path / "key.json") is None
    assert files.read_human_text(tmp_path / "notes.md") is None
    assert files.read_json(tmp_path / "key.json") is None
    assert files.read_json(tmp_path / "subfolder" / "missing" / "key.json") is None


def test_value_is_read(tmp_path):
    (tmp_path / "a.json").write_bytes('{"type": "Bürogebäude"}'.encode())
    (tmp_path / "a.txt").write_bytes("Zeile ä\n".encode())
    assert files.read_json(tmp_path / "a.json") == {"type": "Bürogebäude"}
    assert files.read_text(tmp_path / "a.txt") == "Zeile ä\n"
    assert files.read_bytes(tmp_path / "a.txt") == "Zeile ä\n".encode()


def test_broken_is_unreadable_never_empty(tmp_path):
    """A broken key is a fault, never "missing" — otherwise the folder would get a new ID."""
    broken = tmp_path / "key.json"
    for content in (b'{"dossier_id": "05f2', b"", b"null", b"\xff\xfe\x00{"):
        broken.write_bytes(content)
        with pytest.raises(files.Unreadable):
            files.read_json(broken)
    assert issubclass(files.Unreadable, OSError)


def test_text_in_wrong_charset_is_unreadable(tmp_path):
    file = tmp_path / "part.md"
    file.write_bytes("Größe".encode("cp1252"))
    with pytest.raises(files.Unreadable):
        files.read_text(file)


def test_bom_before_json_and_text_does_not_disturb(tmp_path):
    """Snippet with BOM is read, not as broken."""
    file = tmp_path / "header.json"
    file.write_bytes(codecs.BOM_UTF8 + b'{"title": "Halle"}')
    assert files.read_json(file) == {"title": "Halle"}
    text = tmp_path / "part.md"
    text.write_bytes(codecs.BOM_UTF8 + b"Inhalt")
    assert files.read_text(text) == "Inhalt"


def test_locked_is_unreadable_never_missing(tmp_path):
    """Missing, broken and locked are three results; locked is never read as "missing"."""
    file = tmp_path / "key.json"
    file.write_text('{"dossier_id": "05f2c1f1a899"}', encoding="utf-8")
    with access.locked(file):
        for read in (
            files.read_bytes,
            files.read_text,
            files.read_json,
            files.read_human_text,
        ):
            with pytest.raises(PermissionError):
                read(file)
    assert files.read_json(file) == {"dossier_id": "05f2c1f1a899"}


@only_windows_lock
def test_file_just_being_replaced_is_readable(tmp_path):
    """While another thread puts the file in its place, Windows refuses a plain `open`; reading
    gets the content all the same."""
    file = tmp_path / "key.json"
    file.write_bytes(b"content\r\n\x1a")
    with access.being_renamed(file):
        with pytest.raises(PermissionError):
            open(file, "rb")
        assert files.read_bytes(file) == b"content\r\n\x1a"


@only_windows_lock
def test_file_gone_after_the_refusal_is_missing(tmp_path, monkeypatch):
    """Refused at first and not there any more at the second opening: missing, not unreadable."""
    places.feed(monkeypatch, "builtins.open", error=PermissionError(13, "Permission denied"))
    assert files.read_bytes(tmp_path / "key.json") is None


def test_unreadable_notes_raise_oserror(tmp_path):
    """An unreadable human file is a fault (environment), never "empty"."""
    notes = tmp_path / "notes.md"
    notes.write_text("# Notizen\n", encoding="utf-8")
    with access.locked(notes), pytest.raises(OSError):
        files.read_human_text(notes)


def test_folder_instead_of_file_is_unreadable(tmp_path):
    (tmp_path / "state.json").mkdir()
    with pytest.raises(OSError):
        files.read_json(tmp_path / "state.json")


def test_missing_only_if_the_place_above_is_a_folder(tmp_path):
    """If a file instead of a folder stands above the path, "missing" cannot be checked."""
    (tmp_path / "volume").write_text("keine Ordner", encoding="utf-8")
    rel_path = tmp_path / "volume" / "Akte" / "key.json"
    with pytest.raises(OSError):
        files.read_json(rel_path)
    with pytest.raises(OSError):
        files.read_bytes(rel_path)


@only_windows_drive
def test_volume_gone_is_not_missing():
    free = next((f"{b}:\\" for b in "QRSTUVWXYZ" if not os.path.exists(f"{b}:\\")), None)
    if free is None:
        pytest.skip("kein freier Laufwerksbuchstabe")
    with pytest.raises(OSError):
        files.read_json(Path(free) / "Projekte" / "key.json")


def test_human_text_utf8_with_and_without_bom_ansi_utf16(tmp_path):
    """Notes in UTF-8 with or without BOM, ANSI (cp1252) and UTF-16 are read correctly."""
    text = "Änderungen an der Akte\nGröße: 12 m²\n"
    editions = {
        "utf8.md": text.encode("utf-8"),
        "utf8_bom.md": codecs.BOM_UTF8 + text.encode("utf-8"),
        "ansi.md": text.encode("cp1252"),
        "utf16_le.md": codecs.BOM_UTF16_LE + text.encode("utf-16-le"),
        "utf16_be.md": codecs.BOM_UTF16_BE + text.encode("utf-16-be"),
        "crlf.md": text.replace("\n", "\r\n").encode("cp1252"),
    }
    for name, data in editions.items():
        (tmp_path / name).write_bytes(data)
        assert files.read_human_text(tmp_path / name) == text, name


def test_human_text_not_decipherable_is_unreadable(tmp_path):
    file = tmp_path / "notes.md"
    file.write_bytes(codecs.BOM_UTF16_LE + b"\x00\xd8")
    with pytest.raises(files.Unreadable):
        files.read_human_text(file)


# --- writing atomically ------------------------------------------------------------------------


def test_write_text_bytes_json(tmp_path):
    files.write_bytes(tmp_path / "a.bin", b"\x00\x01")
    files.write_text(tmp_path / "a.md", "Zeile 1\nZeile 2\n")
    files.write_json(tmp_path / "a.json", {"location": "Torfeldaue", "größe": [1, 2]})
    assert (tmp_path / "a.bin").read_bytes() == b"\x00\x01"
    assert (tmp_path / "a.md").read_bytes() == b"Zeile 1\nZeile 2\n"
    assert (tmp_path / "a.json").read_bytes() == (
        '{\n  "location": "Torfeldaue",\n  "größe": [\n    1,\n    2\n  ]\n}\n'.encode()
    )
    assert _remainders(tmp_path) == []


def test_write_replaces_existing_file(tmp_path):
    target = tmp_path / "state.json"
    files.write_json(target, {"state": 1})
    files.write_json(target, {"state": 2})
    assert files.read_json(target) == {"state": 2}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


def test_characters_without_utf8_go_out_as_escape(tmp_path):
    """Single surrogate characters from Windows paths go out as `\\udc80`, never as a crash."""
    name = "Bericht\udc80.pdf"
    files.write_json(tmp_path / "a.json", {"rel_path": name})
    assert b'"Bericht\\udc80.pdf"' in (tmp_path / "a.json").read_bytes()
    assert files.read_json(tmp_path / "a.json") == {"rel_path": name}
    files.write_text(tmp_path / "a.md", name)
    assert (tmp_path / "a.md").read_bytes() == b"Bericht\\udc80.pdf"


def test_write_does_not_create_a_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        files.write_text(tmp_path / "manifests" / "a.jsonl", "x")
    assert list(tmp_path.iterdir()) == []


def test_temp_file_in_the_same_folder_then_replace(tmp_path, monkeypatch):
    """The reader never sees half a file: temp file next to it, then moved into its place."""
    target = tmp_path / "_state.js"
    target.write_text("old", encoding="utf-8")
    replace = places.with_write(monkeypatch, "os.replace")
    files.write_text(target, "new")
    [call] = replace.calls
    source, result = (Path(files.for_program(a)) for a in call.args)
    assert result == target
    assert source.parent == target.parent
    assert source.name == f"_state.js.{os.getpid()}.tmp"
    assert target.read_text(encoding="utf-8") == "new"
    assert _remainders(tmp_path) == []


def test_fsync_before_replacing(tmp_path, monkeypatch):
    """Before replacing, the content is on the disk: after a power failure old or entirely new."""
    order: list[str] = []
    for name in ("os.fsync", "os.replace"):
        places.feed(
            monkeypatch,
            name,
            error=None,
            action=lambda name=name: order.append(name),
            permanent=True,
        )
    files.write_text(tmp_path / "a.md", "x")
    files.write_bytes(tmp_path / "a.bin", b"x")
    files.write_json(tmp_path / "a.json", {})
    assert order == ["os.fsync", "os.replace"] * 3


def test_abort_while_replacing_leaves_the_old_file_whole(tmp_path, monkeypatch):
    """If writing breaks off while replacing, the old analysis stays whole, no `.tmp` left."""
    analysis = tmp_path / "Analyse_Bauvertrag.pdf.md"
    analysis.write_text("# alte Analyse\n", encoding="utf-8")
    places.feed(monkeypatch, "os.replace")
    with pytest.raises(places.ProcessDies):
        files.write_text(analysis, "# neue Analyse\n" * 1000)
    monkeypatch.undo()
    assert analysis.read_text(encoding="utf-8") == "# alte Analyse\n"
    assert _remainders(tmp_path) == []


def test_failed_write_midway_keeps_the_old_file(tmp_path, monkeypatch):
    """Never half a JSON that the next reader would take for "no file"."""
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text('{"line": "kopf"}\n', encoding="utf-8")
    places.feed(monkeypatch, "os.fsync", error=places.disk_full())
    with pytest.raises(OSError):
        files.write_json(manifest, {"line": "new", "content": ["x"] * 1000})
    monkeypatch.undo()
    assert manifest.read_text(encoding="utf-8") == '{"line": "kopf"}\n'
    assert _remainders(tmp_path) == []


def test_failed_replace_keeps_target_and_no_temp_file(tmp_path, monkeypatch):
    _clock(monkeypatch)
    target = tmp_path / "a.json"
    target.write_text("{}", encoding="utf-8")
    places.feed(monkeypatch, "os.replace", error=OSError(28, "full"), permanent=True)
    with pytest.raises(OSError):
        files.write_json(target, {"new": True})
    monkeypatch.undo()
    assert target.read_text(encoding="utf-8") == "{}"
    assert _remainders(tmp_path) == []


@only_windows_lock
def test_held_target_reports_fault_without_temp_file(tmp_path, monkeypatch):
    """If `_stand.js` is held by another program, the fault is reported, and no temp file
    stays in the web folder."""
    fake_clock = _clock(monkeypatch)
    web = tmp_path / "Web"
    web.mkdir()
    state = web / "_state.js"
    state.write_text("old", encoding="utf-8")
    with access.locked(state), pytest.raises(PermissionError):
        files.write_text(state, "new")
    assert state.read_text(encoding="utf-8") == "old"
    assert sorted(p.name for p in web.iterdir()) == ["_state.js"]
    assert len(fake_clock.pauses) == files.REPLACE_ATTEMPTS - 1


@only_windows_lock
def test_replace_retries_when_a_reader_holds_the_file(tmp_path, monkeypatch):
    """Windows refuses the replacement while a reader holds the file open; the writer
    tries again (here after two failed attempts) instead of failing."""
    target = tmp_path / "texts.json"
    target.write_text("old", encoding="utf-8")
    reader = open(target, "rb")
    pauses: list[float] = []

    def sleep(seconds: float) -> None:
        pauses.append(seconds)
        if len(pauses) == 2:
            reader.close()

    monkeypatch.setattr(clock, "sleep", sleep)
    try:
        files.write_text(target, "new")
    finally:
        reader.close()
    assert len(pauses) == 2
    assert target.read_text(encoding="utf-8") == "new"
    assert _remainders(tmp_path) == []


def _permission(file: Path) -> list[str]:
    output = subprocess.run(
        ["icacls", str(file)], check=True, capture_output=True, text=True, encoding="oem"
    ).stdout
    lines = []
    for line in output.replace(str(file), "", 1).splitlines():
        if not line.strip():
            break
        lines.append(line.strip())
    return lines


def test_replace_keeps_restricted_rights(tmp_path):
    """Replacing the secrets file keeps the permission list restricted by hand, not the
    inherited rights of the folder (under Linux: the mode bits of the old file)."""
    secret = tmp_path / "secrets.json"
    secret.write_text("{}", encoding="utf-8")
    if sys.platform != "win32":
        os.chmod(secret, 0o600)
        files.write_json(secret, {"token": "new"}, permission_keep=True)
        assert files.read_json(secret) == {"token": "new"}
        assert stat.S_IMODE(os.stat(secret).st_mode) == 0o600
        assert _remainders(tmp_path) == []
        return
    subprocess.run(
        ["icacls", str(secret), "/inheritance:r", "/grant:r", "*S-1-1-0:(F)"],
        check=True,
        capture_output=True,
    )
    beforehand = _permission(secret)
    assert not any("(I)" in line for line in beforehand)

    files.write_json(secret, {"token": "new"}, permission_keep=True)
    assert files.read_json(secret) == {"token": "new"}
    assert _permission(secret) == beforehand
    assert _remainders(tmp_path) == []

    files.write_json(secret, {"token": "without"})
    assert _permission(secret) != beforehand


def test_keep_rights_without_existing_file(tmp_path):
    files.write_text(tmp_path / "new.json", "{}", permission_keep=True)
    assert (tmp_path / "new.json").read_text(encoding="utf-8") == "{}"


def test_old_temp_leftover_of_the_same_process_is_overwritten(tmp_path):
    target = tmp_path / "a.json"
    remainder = tmp_path / f"a.json.{os.getpid()}.tmp"
    remainder.write_bytes(b"half")
    files.write_json(target, [1])
    assert files.read_json(target) == [1]
    assert _remainders(tmp_path) == []


# --- create exclusively ------------------------------------------------------------------------


def test_create_if_not_there(tmp_path):
    notes = tmp_path / "notes.md"
    assert files.create(notes, "# Notizen\n") is True
    assert notes.read_bytes() == b"# Notizen\n"
    assert _remainders(tmp_path) == []


def test_create_never_overwrites(tmp_path):
    notes = tmp_path / "notes.md"
    notes.write_text("Arbeit eines Menschen", encoding="utf-8")
    assert files.create(notes, b"Vorlage") is False
    assert notes.read_text(encoding="utf-8") == "Arbeit eines Menschen"
    assert _remainders(tmp_path) == []


def test_create_does_not_overwrite_even_a_locked_file(tmp_path):
    notes = tmp_path / "notes.md"
    notes.write_text("Arbeit eines Menschen", encoding="utf-8")
    with access.locked(notes):
        assert files.create(notes, "Vorlage") is False
    assert notes.read_text(encoding="utf-8") == "Arbeit eines Menschen"
    assert _remainders(tmp_path) == []


def test_create_with_abort_leaves_nothing(tmp_path, monkeypatch):
    places.feed(monkeypatch, "os.fsync")
    with pytest.raises(places.ProcessDies):
        files.create(tmp_path / "notes.md", "Vorlage")
    monkeypatch.undo()
    assert list(tmp_path.iterdir()) == []


# --- folder atomically -------------------------------------------------------------------------


def test_folder_arises_whole(tmp_path):
    target = tmp_path / "sendung-1"
    files.folder_create(
        target,
        {
            "question.json": json.dumps({"a": 1}),
            "attachment/image.bin": b"\x00",
            "attachment/depth/x.md": "ä",
        },
    )
    assert (target / "question.json").read_text(encoding="utf-8") == '{"a": 1}'
    assert (target / "attachment" / "image.bin").read_bytes() == b"\x00"
    assert (target / "attachment" / "depth" / "x.md").read_bytes() == "ä".encode()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["sendung-1"]


def test_folder_never_overwrites(tmp_path):
    target = tmp_path / "sendung-1"
    target.mkdir()
    (target / "old.json").write_text("old", encoding="utf-8")
    with pytest.raises(FileExistsError):
        files.folder_create(target, {"new.json": "new"})
    assert sorted(p.name for p in target.iterdir()) == ["old.json"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["sendung-1"]


def test_folder_whole_or_not_at_all(tmp_path, monkeypatch):
    places.feed(monkeypatch, "os.fsync", error=places.disk_full(), on=2)
    with pytest.raises(OSError):
        files.folder_create(tmp_path / "sendung-1", {"a.json": "1", "b/c.json": "2"})
    monkeypatch.undo()
    assert list(tmp_path.iterdir()) == []


def test_folder_abort_while_renaming_leaves_nothing(tmp_path, monkeypatch):
    places.feed(monkeypatch, "os.rename")
    with pytest.raises(places.ProcessDies):
        files.folder_create(tmp_path / "sendung-1", {"a.json": "1"})
    monkeypatch.undo()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "rel_path",
    [
        "../outside.json",
        "/abs.json",
        pytest.param("C:/abs.json", marks=only_windows_drive),
        "",
    ],
)
def test_folder_takes_only_paths_below(tmp_path, rel_path):
    with pytest.raises(ValueError):
        files.folder_create(tmp_path / "sendung-1", {rel_path: "x"})
    assert list(tmp_path.iterdir()) == []


# --- long paths --------------------------------------------------------------------------------


@only_windows_long_paths
def test_long_sets_the_prefix_once():
    assert files.long(r"C:\Daten\Akte\a.pdf") == r"\\?\C:\Daten\Akte\a.pdf"
    assert files.long(Path(r"C:\Daten\Akte")) == r"\\?\C:\Daten\Akte"
    assert files.long(r"\\?\C:\Daten\Akte") == r"\\?\C:\Daten\Akte"
    assert files.long("C:/Daten/./Akte/../Akte/a.pdf") == r"\\?\C:\Daten\Akte\a.pdf"


@only_windows_long_paths
def test_long_relative_becomes_absolute(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert files.long("a.pdf") == "\\\\?\\" + str(tmp_path / "a.pdf")


@only_windows_long_paths
def test_long_unc_path():
    assert files.long(r"\\server\share\Projekte\a.pdf") == r"\\?\UNC\server\share\Projekte\a.pdf"


@only_windows_long_paths
def test_long_unc_idempotent():
    assert files.long(r"\\?\UNC\server\share\a.pdf") == r"\\?\UNC\server\share\a.pdf"


def test_long_on_other_systems_unchanged(monkeypatch):
    monkeypatch.setattr(files, "WINDOWS", False)
    assert files.long("/srv/daten/a.pdf") == "/srv/daten/a.pdf"
    assert files.long("relativ/a.pdf") == "relativ/a.pdf"


def test_for_program_removes_the_prefix_again():
    """Foreign programs (pdftotext) get the path without prefix, else every PDF counts as a scan."""
    assert files.for_program(r"\\?\C:\Daten\a.pdf") == r"C:\Daten\a.pdf"
    assert files.for_program(r"\\?\UNC\server\share\a.pdf") == r"\\server\share\a.pdf"
    assert files.for_program(r"C:\Daten\a.pdf") == r"C:\Daten\a.pdf"
    assert files.for_program(Path("rel") / "a.pdf") == str(Path("rel") / "a.pdf")


@only_windows_long_paths
def test_program_suitable_short_and_in_the_charset():
    """Foreign programs without long paths open at most 259 characters in the ANSI charset."""
    assert files.program_suitable(r"C:\Daten\Akte\Prüfbericht Ä.pdf") is True
    assert files.program_suitable("\\\\?\\C:\\Daten\\" + "x" * 246 + ".pdf") is True  # 259
    assert files.program_suitable("C:\\Daten\\" + "x" * 247 + ".pdf") is False  # 260
    assert files.program_suitable(r"C:\Daten\Akte\Gdańsk.pdf") is False


def test_program_suitable_on_other_systems_always(monkeypatch):
    monkeypatch.setattr(files, "WINDOWS", False)
    assert files.program_suitable("/srv/" + "x" * 400 + "/Gdańsk.pdf") is True


@only_windows_long_paths
def test_long_path_read_and_write(tmp_path):
    folder = tmp_path
    while len(str(folder)) < 300:
        folder = folder / ("Unterordner_mit_langem_Namen_" + "x" * 20)
    os.makedirs(files.long(folder))
    file = folder / "key.json"
    assert files.read_json(file) is None
    files.write_json(file, {"dossier_id": "05f2c1f1a899"})
    assert files.read_json(file) == {"dossier_id": "05f2c1f1a899"}
    assert files.create(folder / "notes.md", "x") is True
    files.folder_create(folder / "transmission", {"a.json": "1"})
    assert files.read_text(folder / "transmission" / "a.json") == "1"
