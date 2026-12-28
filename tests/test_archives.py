"""Tests for `vbkb.tasks.archives`: recognize archives, look inside, fetch single members."""

import gzip
import io
import os
import stat
import sys
import tarfile
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.base import checksum, files, processes, variables
from vbkb.config import registry, settings
from vbkb.storage import text_cache
from vbkb.tasks import archives

TIME = (2030, 3, 4, 10, 20, 30)


def _values(tmp_path: Path, *, enabled: bool = True, **machine) -> settings.Settings:
    number = 0
    while (tmp_path / f"locations{number}").exists():
        number += 1
    config = {"features": {"archives": {"enabled": enabled}}}
    if machine:
        config["machine"] = machine
    test = test_locations.fresh_locations(
        tmp_path / f"locations{number}", config=config, example=False
    )
    return settings.for_round(settings.start(test.config))


def _zip(path: Path, members: dict[str, bytes], *, folder: tuple[str, ...] = ()) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in folder:
            zf.writestr(zipfile.ZipInfo(name, TIME), b"")
        for name, content in members.items():
            zf.writestr(zipfile.ZipInfo(name, TIME), content)
    return path


def _raw_name(path: Path, placeholder: str, raw: bytes) -> None:
    """Replaces an ASCII name of the same length by raw bytes, without the UTF-8 flag."""
    data = path.read_bytes()
    old = placeholder.encode("ascii")
    assert len(old) == len(raw) and data.count(old) == 2
    path.write_bytes(data.replace(old, raw))


def _encryption(path: Path, name: str) -> None:
    """Sets the flag "encrypted" on a member (locally and in the directory)."""
    data = bytearray(path.read_bytes())
    raw = name.encode("ascii")
    for header, offset, name_place in ((b"PK\x03\x04", 6, 30), (b"PK\x01\x02", 8, 46)):
        place = data.find(header)
        while place >= 0:
            if data[place + name_place : place + name_place + len(raw)] == raw:
                data[place + offset] |= 0x01
            place = data.find(header, place + 1)
    path.write_bytes(bytes(data))


def _tar(path: Path, members: dict[str, bytes], mode: str = "w") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(path, mode) as tf:
        for name, content in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            info.mtime = datetime(*TIME).timestamp()
            tf.addfile(info, io.BytesIO(content))
    return path


def _tar_program() -> str | None:
    """The real `tar` of this system (its default: `tar.exe` under Windows, `bsdtar` else)."""
    return processes.program_find(processes.DEFAULT_TAR)


def _seven_z(tmp_path: Path, members: dict[str, bytes]) -> Path:
    """A 7z archive via `tar`; skipped without `tar` or without a 7z writer."""
    program = _tar_program()
    if program is None:
        pytest.skip("tar fehlt")
    source = tmp_path / "source_7z"
    for name, content in members.items():
        file = source / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
    target = tmp_path / "server" / "paket.7z"
    target.parent.mkdir(parents=True, exist_ok=True)
    result = processes.run_with_deadline(
        [program, "--format", "7zip", "-cf", str(target), "-C", str(source), *members],
        deadline_s=60,
    )
    if result.return_value != 0:
        pytest.skip("tar schreibt hier kein 7z")
    return target


def _empty(values: settings.Settings) -> bool:
    root = archives.working_root(values)
    return not root.exists() or not any(root.iterdir())


def _rel_paths(entry: text_cache.Entry) -> list[str]:
    return [member.path for member in entry.content]


# --- Extensions ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extension", ["zip", "rar", "7z", "tar", "tgz", "gz", "ZIP", ".zip", ".7Z"]
)
def test_archive_extensions(extension):
    assert archives.is_archive(extension)


@pytest.mark.parametrize("extension", ["pdf", "msg", "", "zipx", ".pdf"])
def test_not_archive_extensions(extension):
    assert not archives.is_archive(extension)


# --- ZIP ----------------------------------------------------------------------------------


def test_zip_directory_with_fingerprints(tmp_path):
    values = _values(tmp_path)
    path = _zip(
        tmp_path / "server" / "paket.zip",
        {"a.txt": b"Hallo", "Unter/b.pdf": b"%PDF-1.4 bla"},
        folder=("Unter/", "Leer/"),
    )
    entry = archives.content(path, values=values)
    assert entry.kind == "archive"
    assert entry.text == ""
    assert entry.warning is None
    assert entry.text_source
    assert entry.content == (
        text_cache.ArchiveContent(
            path="a.txt",
            size=5,
            date=datetime(*TIME),
            checksum=checksum.from_bytes(b"Hallo"),
        ),
        text_cache.ArchiveContent(
            path="Unter/b.pdf",
            size=12,
            date=datetime(*TIME),
            checksum=checksum.from_bytes(b"%PDF-1.4 bla"),
        ),
    )


def test_zip_is_never_unpacked_next_to_the_source(tmp_path):
    values = _values(tmp_path)
    path = _zip(tmp_path / "server" / "paket.zip", {"a.txt": b"A", "Unter/b.txt": b"B"})
    beforehand = sorted(p.name for p in path.parent.rglob("*"))
    archives.content(path, values=values)
    with archives.workplace(values) as folder:
        archives.fetch(path, ["Unter/b.txt"], folder, values=values)
    assert sorted(p.name for p in path.parent.rglob("*")) == beforehand
    assert _empty(values)


def test_zip_names_in_cp1252_become_readable(tmp_path):
    """Member name with umlaut in CP1252, without the UTF-8 flag."""
    values = _values(tmp_path)
    path = _zip(tmp_path / "server" / "paket.zip", {"Plan Xbungsinsel.pdf": b"%PDF"})
    _raw_name(path, "Plan Xbungsinsel.pdf", "Plan Übungsinsel.pdf".encode("cp1252"))
    assert _rel_paths(archives.content(path, values=values)) == ["Plan Übungsinsel.pdf"]


def test_zip_names_in_cp850_become_readable(tmp_path):
    """Member name in CP850 (Explorer ZIP)."""
    values = _values(tmp_path)
    path = _zip(tmp_path / "server" / "paket.zip", {"LRA MXnchen.pdf": b"%PDF"})
    _raw_name(path, "LRA MXnchen.pdf", "LRA München.pdf".encode("cp850"))
    assert _rel_paths(archives.content(path, values=values)) == ["LRA München.pdf"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Plan.pdf".encode("ascii"), "Plan.pdf"),
        ("Grüße.pdf".encode(), "Grüße.pdf"),
        ("Grüße.pdf".encode("cp850"), "Grüße.pdf"),
        ("Grüße.pdf".encode("cp1252"), "Grüße.pdf"),
        ("Bäche ÖL.txt".encode("cp1252"), "Bäche ÖL.txt"),
        ("Maß.txt".encode("cp850"), "Maß.txt"),
        ("Ordner/Übersicht.xlsx".encode("cp850"), "Ordner/Übersicht.xlsx"),
    ],
)
def test_decode_names(raw, expected):
    assert archives.name(raw) == expected


def test_utf8_flag_applies(tmp_path):
    values = _values(tmp_path)
    path = _zip(tmp_path / "server" / "paket.zip", {"Grüße.txt": b"x"})
    assert _rel_paths(archives.content(path, values=values)) == ["Grüße.txt"]


def test_encrypted_zip_file_is_left_out_with_warning(tmp_path):
    values = _values(tmp_path)
    path = _zip(tmp_path / "server" / "paket.zip", {"offen.txt": b"A", "geheim.txt": b"B"})
    _encryption(path, "geheim.txt")
    entry = archives.content(path, values=values)
    assert _rel_paths(entry) == ["offen.txt"]
    assert entry.warning == "1 Datei(en) verschlüsselt, nicht gelesen"


def test_broken_archive_only_with_warning(tmp_path):
    values = _values(tmp_path)
    path = tmp_path / "server" / "kaputt.zip"
    path.parent.mkdir()
    path.write_bytes(b"PK\x03\x04 das ist kein Archiv")
    entry = archives.content(path, values=values)
    assert entry.kind == "archive"
    assert entry.content == ()
    assert entry.warning.startswith("Gepackte Datei nicht lesbar (")


# --- TAR ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "mode"), [("a.tar", "w"), ("a.tgz", "w:gz"), ("a.tar.gz", "w:gz")]
)
def test_tar_and_tgz(tmp_path, name, mode):
    values = _values(tmp_path)
    path = _tar(tmp_path / "server" / name, {"x/eins.txt": b"one", "zwei.txt": b"two"}, mode)
    entry = archives.content(path, values=values)
    assert entry.warning is None
    assert {(m.path, m.checksum, m.size) for m in entry.content} == {
        ("x/eins.txt", checksum.from_bytes(b"one"), 3),
        ("zwei.txt", checksum.from_bytes(b"two"), 3),
    }
    assert all(m.date == datetime(*TIME) for m in entry.content)


def test_gz_without_tar_is_not_a_readable_archive(tmp_path):
    values = _values(tmp_path)
    path = tmp_path / "server" / "notiz.txt.gz"
    path.parent.mkdir()
    path.write_bytes(gzip.compress(b"nur Text, kein tar"))
    entry = archives.content(path, values=values)
    assert entry.content == ()
    assert entry.warning.startswith("Gepackte Datei nicht lesbar (")


# --- tar (libarchive: tar.exe, bsdtar) ----------------------------------------------------------


def test_default_tar_per_system(tmp_path):
    """Without a value `machine.tar` is the libarchive `tar` of the system — the one built
    into Windows, otherwise `bsdtar` from the search path; `machine.soffice` alike."""
    tar = registry.ENTRIES["machine.tar"].default
    soffice = registry.ENTRIES["machine.soffice"].default
    if sys.platform == "win32":
        assert tar == "%SYSTEMROOT%\\System32\\tar.exe"
        assert soffice == ""
    else:
        assert tar == "bsdtar"
        assert soffice == "soffice"
    assert (tar, soffice) == (processes.DEFAULT_TAR, processes.DEFAULT_SOFFICE)
    values = _values(tmp_path)
    assert values.value("machine.tar") == variables.expand(tar)
    assert values.value("machine.soffice") == soffice


def test_7z_via_tar_exe(tmp_path):
    values = _values(tmp_path)
    path = _seven_z(tmp_path, {"eins.txt": b"one", "Unter/zwei.txt": b"two"})
    entry = archives.content(path, values=values)
    assert entry.warning is None
    assert {(m.path, m.checksum) for m in entry.content} == {
        ("eins.txt", checksum.from_bytes(b"one")),
        ("Unter/zwei.txt", checksum.from_bytes(b"two")),
    }
    assert _empty(values)


def test_missing_tar_exe_is_an_environment_error(tmp_path):
    values = _values(tmp_path, tar=str(tmp_path / "gives_it_not" / "tar.exe"))
    path = tmp_path / "server" / "paket.7z"
    path.parent.mkdir()
    path.write_bytes(b"7z irgendwas")
    with pytest.raises(domain.Environment, match="tar missing"):
        archives.content(path, values=values)
    with pytest.raises(domain.Environment, match="tar missing"):
        with archives.workplace(values) as folder:
            archives.fetch(path, ["a.txt"], folder, values=values)
    assert _empty(values)


def test_tar_deadline_goes_up(tmp_path, monkeypatch):
    program = tmp_path / "bin" / "tar.exe"
    program.parent.mkdir()
    program.write_bytes(b"")
    values = _values(tmp_path, tar=str(program))
    path = tmp_path / "server" / "paket.rar"
    path.parent.mkdir()
    path.write_bytes(b"Rar!")
    calls = []

    def stuck(command, *, deadline_s, **_):
        calls.append((list(command), deadline_s))
        raise processes.Timeout(command, deadline_s)

    monkeypatch.setattr(processes, "run_with_deadline", stuck)
    with pytest.raises(domain.Timeout):
        archives.content(path, values=values)
    assert calls[0][1] == values.value("features.archives.deadline_s")
    assert _empty(values)


def test_tar_as_program_name_is_found_via_path(tmp_path, monkeypatch):
    """A name without a folder is looked up in the search path: `tar` finds `tar.exe` under
    Windows, the default `bsdtar` a program of that name under Linux."""
    search_path = tmp_path / "search_path"
    search_path.mkdir()
    file_name, name = ("tar.exe", "tar") if sys.platform == "win32" else ("bsdtar", "bsdtar")
    dummy = search_path / file_name
    dummy.write_bytes(b"")
    dummy.chmod(0o755)
    monkeypatch.setenv("PATH", str(search_path))
    values = _values(tmp_path, tar=name)
    path = tmp_path / "server" / "paket.7z"
    path.parent.mkdir()
    path.write_bytes(b"7z")
    calls = []

    def fails(command, **_):
        calls.append(list(command))
        return processes.Result(return_value=1, output=b"", error_output=b"broken")

    monkeypatch.setattr(processes, "run_with_deadline", fails)
    entry = archives.content(path, values=values)
    assert Path(calls[0][0]).resolve() == dummy.resolve()
    assert entry.content == ()
    assert entry.warning == "Gepackte Datei nicht lesbar (broken)"


def test_tar_as_program_name_without_hit_is_an_environment_error(tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    values = _values(tmp_path, tar="tar")
    path = tmp_path / "server" / "paket.7z"
    path.parent.mkdir()
    path.write_bytes(b"7z")
    with pytest.raises(domain.Environment, match="tar missing"):
        archives.content(path, values=values)


# --- Fetching -----------------------------------------------------------------------------------


def test_fetch_writes_only_the_wanted_ones(tmp_path):
    values = _values(tmp_path)
    path = _zip(
        tmp_path / "server" / "paket.zip",
        {"a.txt": b"A", "Unter/b.pdf": b"B", "c.docx": b"C"},
    )
    with archives.workplace(values) as folder:
        fetched = archives.fetch(path, ["Unter/b.pdf", "fehlt.txt"], folder, values=values)
        assert set(fetched) == {"Unter/b.pdf"}
        assert fetched["Unter/b.pdf"].suffix == ".pdf"
        assert fetched["Unter/b.pdf"].read_bytes() == b"B"
        assert sorted(p.name for p in folder.rglob("*") if p.is_file()) == ["b.pdf"]
    assert _empty(values)


@pytest.mark.parametrize("build", [_zip, _tar])
def test_member_with_an_impossible_name_does_not_cost_the_archive(tmp_path, build):
    values = _values(tmp_path)
    members = {"a?.txt": b"A", "ä" * 300 + ".txt": b"L", "b.txt": b"B"}
    path = build(tmp_path / "server" / f"p.{build.__name__.strip('_')}", members)
    with archives.workplace(values) as folder:
        fetched = archives.fetch(path, list(members), folder, values=values)
        assert {name: file.read_bytes() for name, file in fetched.items()} == members
        assert fetched["a?.txt"].name == "a_.txt"


def test_fetch_from_tar(tmp_path):
    values = _values(tmp_path)
    path = _tar(tmp_path / "server" / "a.tgz", {"x/eins.txt": b"one", "zwei.txt": b"2"}, "w:gz")
    with archives.workplace(values) as folder:
        fetched = archives.fetch(path, ["x/eins.txt"], folder, values=values)
        assert fetched["x/eins.txt"].read_bytes() == b"one"
        assert set(fetched) == {"x/eins.txt"}


@pytest.mark.parametrize(
    ("kind", "rel_path", "name"),
    [
        ("tar", "..\\..\\boese.txt", "boese.txt"),
        ("tar", "C:\\gibt_es_nicht_4711\\boese.txt", "boese.txt"),
        ("zip", "D:anders.pdf", "anders.pdf"),
        ("zip", "../../weg.txt", "weg.txt"),
        ("tar", "..", archives.REPLACE_NAME),
        ("tar", "x\\.", archives.REPLACE_NAME),
    ],
)
def test_fetch_puts_crafted_names_in_its_own_folder(tmp_path, kind, rel_path, name):
    """Only the last name part after `/`, `\\` and `:` is stored;
    empty, `.` or `..` becomes a fixed substitute name. The member is read normally."""
    values = _values(tmp_path)
    build = _zip if kind == "zip" else _tar
    path = build(
        tmp_path / "server" / f"addon.{'zip' if kind == 'zip' else 'tar'}", {rel_path: b"X"}
    )
    with archives.workplace(values) as folder:
        fetched = archives.fetch(path, [rel_path], folder, values=values)
        file = fetched[rel_path]
        assert file.name == name
        assert file.parent.parent == folder
        assert file.read_bytes() == b"X"
    assert not (tmp_path / "boese.txt").exists()
    assert not (tmp_path / "server" / "boese.txt").exists()


def test_fetch_with_umlaut_in_the_name(tmp_path):
    values = _values(tmp_path)
    path = _zip(tmp_path / "server" / "paket.zip", {"LRA MXnchen.pdf": b"%PDF"})
    _raw_name(path, "LRA MXnchen.pdf", "LRA München.pdf".encode("cp850"))
    with archives.workplace(values) as folder:
        fetched = archives.fetch(path, ["LRA München.pdf"], folder, values=values)
        assert fetched["LRA München.pdf"].name == "LRA München.pdf"


def test_fetch_via_tar_exe(tmp_path):
    values = _values(tmp_path)
    path = _seven_z(tmp_path, {"eins.txt": b"one", "Unter/zwei.txt": b"two"})
    with archives.workplace(values) as folder:
        fetched = archives.fetch(path, ["Unter/zwei.txt"], folder, values=values)
        assert set(fetched) == {"Unter/zwei.txt"}
        assert fetched["Unter/zwei.txt"].read_bytes() == b"two"
    assert _empty(values)


# --- `tar` way: only real files, short command line, short archive path --------------------


def _fake_tar(tmp_path: Path, monkeypatch, unpack) -> tuple[settings.Settings, list[dict]]:
    """`tar` is intercepted: `unpack(folder)` fills the folder after `-C`. Each call notes the
    command line and the bytes of the archive path at that moment."""
    program = tmp_path / "bin" / "tar.exe"
    program.parent.mkdir()
    program.write_bytes(b"")
    values = _values(tmp_path, tar=str(program))
    calls: list[dict] = []

    def run(command, **_):
        command = list(command)
        calls.append({"command": command, "archive": Path(command[2]).read_bytes()})
        unpack(Path(command[command.index("-C") + 1]))
        return processes.Result(return_value=0, output=b"", error_output=b"")

    monkeypatch.setattr(processes, "run_with_deadline", run)
    return values, calls


def _symlink_or_skip(tmp_path: Path) -> None:
    probe = tmp_path / "probe_link"
    try:
        os.symlink(tmp_path / "probe_target", probe)
    except (OSError, NotImplementedError):
        pytest.skip("no right to create symlinks here")


def _with_link(kind: str, secret: Path):
    """Unpacked content: `real.txt` plus `link.txt`, a symlink or hardlink to `secret`."""

    def unpack(folder: Path) -> None:
        (folder / "real.txt").write_bytes(b"real")
        if kind == "symlink":
            os.symlink(secret, folder / "link.txt")
        else:
            os.link(secret, folder / "link.txt")

    return unpack


def _secret(tmp_path: Path) -> Path:
    secret = tmp_path / "machine" / "secret.toml"
    secret.parent.mkdir()
    secret.write_bytes(b"password = 1")
    return secret


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_program_content_leaves_out_links_with_hint(tmp_path, monkeypatch, kind):
    """A hardlink is left out with a hint; a symlink is no part of the filing at all
    (`file_store.file_list` never lists it) and is left out silently, as in a folder."""
    if kind == "symlink":
        _symlink_or_skip(tmp_path)
    secret = _secret(tmp_path)
    values, _ = _fake_tar(tmp_path, monkeypatch, _with_link(kind, secret))
    path = tmp_path / "server" / "paket.rar"
    path.parent.mkdir()
    path.write_bytes(b"Rar!")
    entry = archives.content(path, values=values)
    assert _rel_paths(entry) == ["real.txt"]
    hint = "1 Verknüpfung(en) in der gepackten Datei, nicht gelesen" if kind == "hardlink" else None
    assert (entry.warning or None) == hint
    assert checksum.from_bytes(b"password = 1") not in {m.checksum for m in entry.content}
    assert _empty(values)


def test_program_content_asks_lstat_not_the_link_target(tmp_path, monkeypatch):
    """Without the right to create symlinks: `lstat` reports `link.txt` as a link — it is left
    out, although behind it lies a readable plain file (what `stat` would follow to)."""
    secret = _secret(tmp_path)

    def unpack(folder: Path) -> None:
        (folder / "real.txt").write_bytes(b"real")
        (folder / "link.txt").write_bytes(secret.read_bytes())

    real_lstat = os.lstat

    def lstat(path, *arguments, **keywords):
        status = real_lstat(path, *arguments, **keywords)
        if str(path).endswith("link.txt"):
            fields = list(status)
            fields[0] = stat.S_IFLNK | 0o777
            return os.stat_result(fields)
        return status

    values, _ = _fake_tar(tmp_path, monkeypatch, unpack)
    monkeypatch.setattr(os, "lstat", lstat)
    path = tmp_path / "server" / "paket.rar"
    path.parent.mkdir()
    path.write_bytes(b"Rar!")
    entry = archives.content(path, values=values)
    assert _rel_paths(entry) == ["real.txt"]
    assert entry.warning == "1 Verknüpfung(en) in der gepackten Datei, nicht gelesen"


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_program_fetch_leaves_out_links(tmp_path, monkeypatch, kind):
    if kind == "symlink":
        _symlink_or_skip(tmp_path)
    secret = _secret(tmp_path)
    values, _ = _fake_tar(tmp_path, monkeypatch, _with_link(kind, secret))
    path = tmp_path / "server" / "paket.7z"
    path.parent.mkdir()
    path.write_bytes(b"7z")
    with archives.workplace(values) as folder:
        fetched = archives.fetch(path, ["real.txt", "link.txt"], folder, values=values)
        assert set(fetched) == {"real.txt"}
        assert fetched["real.txt"].read_bytes() == b"real"


def test_program_fetch_names_no_members_on_the_command_line(tmp_path, monkeypatch):
    def unpack(folder: Path) -> None:
        for number in range(3):
            (folder / f"m{number}.pdf").write_bytes(b"%PDF")

    values, calls = _fake_tar(tmp_path, monkeypatch, unpack)
    path = tmp_path / "server" / "paket.rar"
    path.parent.mkdir()
    path.write_bytes(b"Rar!")
    desired = ["m0.pdf", "m2.pdf"]
    with archives.workplace(values) as folder:
        fetched = archives.fetch(path, desired, folder, values=values)
        assert set(fetched) == set(desired)
        (call,) = calls
        assert call["command"][1:] == ["-xf", str(path), "-C", str(folder / "tar")]
        assert not any(member in argument for member in desired for argument in call["command"])


def test_unsuitable_archive_path_goes_to_tar_as_short_copy(tmp_path, monkeypatch):
    def unpack(folder: Path) -> None:
        (folder / "a.txt").write_bytes(b"A")

    values, calls = _fake_tar(tmp_path, monkeypatch, unpack)
    path = tmp_path / "server" / "Łódź" / "Plan Łódź.rar"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"Rar! Inhalt")
    monkeypatch.setattr(files, "program_suitable", lambda p: "Łódź" not in str(p))
    entry = archives.content(path, values=values)
    assert _rel_paths(entry) == ["a.txt"]
    with archives.workplace(values) as folder:
        fetched = archives.fetch(path, ["a.txt"], folder, values=values)
        assert set(fetched) == {"a.txt"}
        fetch_archive = Path(calls[1]["command"][2])
        assert fetch_archive.parent == folder
    content_archive = Path(calls[0]["command"][2])
    assert content_archive.parent.parent == archives.working_root(values)
    for call, archive in ((calls[0], content_archive), (calls[1], fetch_archive)):
        assert archive.name == "source.rar"
        assert call["archive"] == b"Rar! Inhalt"
        assert all("Łódź" not in argument for argument in call["command"])
    assert _empty(values)


def test_workplace_is_gone_afterwards_even_on_error(tmp_path):
    values = _values(tmp_path)
    with pytest.raises(RuntimeError):
        with archives.workplace(values) as folder:
            (folder / "rest.txt").write_bytes(b"x")
            raise RuntimeError("middle_inside")
    assert _empty(values)
    assert archives.working_root(values) == Path(values.start.work_dir) / "running" / "archives"


# --- Feature ------------------------------------------------------------------------------------


def test_feature_off_raises_on_every_access(tmp_path):
    """Defense in depth: If the feature is off, the module opens no archive."""
    values = _values(tmp_path, enabled=False)
    path = _zip(tmp_path / "server" / "paket.zip", {"a.txt": b"A"})
    with pytest.raises(archives.FeatureDisabled, match="Feature archives off"):
        archives.content(path, values=values)
    with pytest.raises(archives.FeatureDisabled, match="Feature archives off"):
        archives.fetch(path, ["a.txt"], tmp_path, values=values)


def test_without_source_it_is_an_oserror(tmp_path):
    """A missing archive file is not a broken archive: the error goes out."""
    values = _values(tmp_path)
    with pytest.raises(OSError):
        archives.content(tmp_path / "fehlt.zip", values=values)
