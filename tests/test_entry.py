"""Entry point `vbkb`: command list, unknown command, route through the starter.

The starter is `vbkb.cmd` under Windows and `vbkb.sh` under Linux (there also called through a
link, as the command `vbkb`).

Cases: the list, an unknown command, the return value through the starter, the folder hides
nothing, a path with spaces.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from vbkb import cli
from vbkb.addons import mail, mobile_upload, telegram
from vbkb.base import catalog
from vbkb.config import module_directory
from vbkb.render import wording

CODE_FOLDER = Path(__file__).resolve().parent.parent
HEADER = "Aufruf: vbkb <befehl> [arguments]\n\nBefehle:"
GERMAN = {"Befehl", "Anpassung", "Pakete"}
UMLAUTS = set("äöüÄÖÜß")


def _english(key: str, **values: object) -> str:
    """A text of the core catalog in English — as `vbkb.cmd` shows it without a readable config
    (default `en`); afterwards the previous language applies again."""
    before = catalog.language()
    catalog.use("en")
    try:
        return wording.text(key, **values)
    finally:
        catalog.use(before)


HEADER_EN = _english("cli.list.header")

WINDOWS = sys.platform == "win32"
only_linux = pytest.mark.skipif(
    WINDOWS,
    reason="vbkb.sh und Links darauf gibt es nur unter Linux; unter Windows startet vbkb.cmd",
)


def starter(code: Path = CODE_FOLDER) -> list[str]:
    """The call of the starter in the code folder `code` for this system, with absolute path:
    `vbkb.cmd` through cmd.exe under Windows, `vbkb.sh` directly under Linux."""
    code = code.resolve()
    if WINDOWS:
        return ["cmd", "/c", str(code / "vbkb.cmd")]
    return [str(code / "vbkb.sh")]


def starter_environment() -> dict[str, str]:
    """The environment of the test without a foreign search path.

    If the tests run via `uv run` (variable `UV`) and `uv` itself is not on `PATH`, its folder is
    put in front, as for a user who can call `uv sync`: without `.venv` in the code folder (the
    test bench may keep its venv elsewhere) `vbkb.sh` asks `uv` for a Python."""
    environment = {
        k: v for k, v in os.environ.items() if k.upper() not in ("PYTHONPATH", "VIRTUAL_ENV")
    }
    uv = os.environ.get("UV")
    if not WINDOWS and uv and shutil.which("uv") is None:
        environment["PATH"] = os.pathsep.join(
            p for p in (str(Path(uv).parent), environment.get("PATH", "")) if p
        )
    return environment


def _vbkb_cmd(
    call: list[str], *arguments: str, folder: Path, environment: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    """The starter `call` (see `starter`) as a real process, in the folder `folder`, without a
    foreign search path."""
    return subprocess.run(
        [*call, *arguments],
        cwd=folder,
        env=starter_environment() if environment is None else environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
    )


# --- in the process -----------------------------------------------------------------------


@pytest.mark.parametrize("arguments", [[], ["--help"], ["--help"], ["-h"]])
def test_no_command_and_help_bring_the_command_list(arguments, capsys):
    assert cli.main(arguments) == 0
    output = capsys.readouterr()
    assert output.out.startswith(HEADER)
    assert "Unbekannter Befehl" not in output.out + output.err


def test_unknown_command_returns_2_with_message(capsys):
    assert cli.main(["quatsch"]) == 2
    assert "Unbekannter Befehl: quatsch" in capsys.readouterr().err


def test_command_gets_prefix_and_arguments_as_own_list(monkeypatch, capsys):
    preserved = []

    def target(arguments: list[str]) -> int:
        preserved.append(arguments)
        return 5

    test = cli.Command(target=target, preamble=("--preamble",), help="cli.run.help")
    monkeypatch.setitem(cli.COMMANDS, "test", test)
    argv_beforehand = list(sys.argv)

    assert cli.main(["test", "--case", "1370"]) == 5
    assert preserved == [["--preamble", "--case", "1370"]]
    assert sys.argv == argv_beforehand

    assert cli.main([]) == 0
    items = capsys.readouterr().out
    assert "test" in items and wording.text("cli.run.help") in items


def test_command_list_en():
    """The command list comes in the set language — English without a single German word."""
    catalog.use("en")
    items = cli.command_list(())
    assert not any(word in items for word in GERMAN), items
    assert not UMLAUTS & set(items), items
    assert items.startswith(wording.text("cli.list.header"))


@pytest.mark.parametrize("language", catalog.languages())
def test_command_list_addon_command_in_language(language, tmp_path):
    """The short text of an add-on command (add-on with catalog) comes in the set language."""
    directory = module_directory.directory(
        ["questions", "mail", "telegram", "mobile_upload"], "", "", tmp_path / "work_dir"
    )
    assert directory.findings == ()
    catalog.use(language)
    items = cli.command_list(directory.commands)
    texts = mail.WORDING.per_language[language]
    # The column of names follows the longest name; hence only the short text.
    assert texts["mail.cli.mail_check.help"] in items
    assert texts["mail.cli.mail_read_pointer.help"] in items
    for package, names in (
        (telegram, ("telegram_check", "telegram_read_pointer", "telegram_look_up", "release")),
        (mobile_upload, ("storage_take_back",)),
    ):
        texts = package.WORDING.per_language[language]
        for name in names:
            assert texts[f"{package.ADDON}.cli.{name}.help"] in items
    if language == "en":
        assert not any(word in items for word in GERMAN), items
        assert not UMLAUTS & set(items), items


# --- through the starter (vbkb.cmd, vbkb.sh) --------------------------------------------------


def test_vbkb_cmd_without_command_shows_list_and_ends_with_0(tmp_path):
    result = _vbkb_cmd(starter(), folder=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(HEADER_EN)


def test_vbkb_cmd_passes_the_return_value_through(tmp_path):
    result = _vbkb_cmd(starter(), "quatsch", folder=tmp_path)
    assert result.returncode == 2
    assert _english("cli.unknown_command", name="quatsch") in result.stdout + result.stderr


def test_vbkb_cmd_folder_hides_nothing(tmp_path):
    trap = "raise SystemExit(7)\n"
    (tmp_path / "vbkb" / "cli").mkdir(parents=True)
    (tmp_path / "vbkb" / "__init__.py").write_text(trap, encoding="utf-8")
    (tmp_path / "vbkb" / "cli" / "__init__.py").write_text(trap, encoding="utf-8")
    (tmp_path / "vbkb" / "cli" / "__main__.py").write_text(trap, encoding="utf-8")
    (tmp_path / "argparse.py").write_text(trap, encoding="utf-8")

    result = _vbkb_cmd(starter(), folder=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(HEADER_EN)


def test_vbkb_cmd_code_folder_with_spaces(tmp_path):
    copy = tmp_path / "Code Ordner mit Leerzeichen"
    copy.mkdir()
    shutil.copytree(
        CODE_FOLDER / "vbkb", copy / "vbkb", ignore=shutil.ignore_patterns("__pycache__")
    )
    for name in ("vbkb.cmd", "vbkb.sh", "pyproject.toml"):
        shutil.copy2(CODE_FOLDER / name, copy / name)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    result = _vbkb_cmd(starter(copy), "quatsch", folder=elsewhere)
    assert result.returncode == 2, result.stderr
    assert _english("cli.unknown_command", name="quatsch") in result.stderr


@pytest.mark.skipif(not WINDOWS, reason="vbkb.cmd only under Windows")
def test_vbkb_cmd_base_python_in_a_folder_with_umlaut(tmp_path):
    """`home` in `.venv\\pyvenv.cfg` (UTF-8) names a folder with an umlaut, as under a
    user profile "Jürgen"; the starter still finds the base Python."""
    copy = tmp_path / "code"
    copy.mkdir()
    shutil.copytree(
        CODE_FOLDER / "vbkb", copy / "vbkb", ignore=shutil.ignore_patterns("__pycache__")
    )
    shutil.copy2(CODE_FOLDER / "vbkb.cmd", copy / "vbkb.cmd")
    base = tmp_path / "Jürgen"
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(base), sys.base_prefix],
        check=True,
        capture_output=True,
    )
    try:
        (copy / ".venv").mkdir()
        (copy / ".venv" / "pyvenv.cfg").write_text(
            f"home = {base}\nversion = 3.12\n", encoding="utf-8"
        )
        environment = starter_environment()
        environment["PATH"] = os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"
        result = _vbkb_cmd(starter(copy), "quatsch", folder=tmp_path, environment=environment)
    finally:
        os.rmdir(base)  # removes only the junction, never the base Python
    assert result.returncode == 2, result.stderr
    assert _english("cli.unknown_command", name="quatsch") in result.stderr


@only_linux
def test_starter_via_link_finds_the_code_folder(tmp_path):
    """The command `vbkb` is a link to `vbkb.sh` in another folder; the starter takes the code
    folder from the target of the link, not from the folder of the link."""
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()
    link = bin_folder / "vbkb"
    link.symlink_to(CODE_FOLDER / "vbkb.sh")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    listed = _vbkb_cmd([str(link)], folder=elsewhere)
    assert listed.returncode == 0, listed.stderr
    assert listed.stdout.startswith(HEADER_EN)

    unknown = _vbkb_cmd([str(link)], "quatsch", folder=elsewhere)
    assert unknown.returncode == 2, unknown.stderr
    assert _english("cli.unknown_command", name="quatsch") in unknown.stderr


@only_linux
def test_starter_without_python_returns_3(tmp_path):
    """Neither `.venv` in the code folder nor `uv` on the search path: a message on stderr,
    return value 3, nothing started."""
    copy = tmp_path / "code"
    copy.mkdir()
    shutil.copy2(CODE_FOLDER / "vbkb.sh", copy / "vbkb.sh")
    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in ("readlink", "dirname"):
        found = shutil.which(tool)
        assert found, tool
        (tools / tool).symlink_to(found)
    environment = {**starter_environment(), "PATH": str(tools)}

    result = _vbkb_cmd(starter(copy), "quatsch", folder=tmp_path, environment=environment)
    assert result.returncode == 3
    assert result.stderr == 'vbkb: no Python found. Run "uv sync" first.\n'
    assert result.stdout == ""


def test_every_layer_has_its_folder():
    layers = (
        "base",
        "domain",
        "config",
        "storage",
        "rules",
        "render",
        "tasks",
        "flows",
        "cli",
        "addons",
    )
    for layer in layers:
        assert (CODE_FOLDER / "vbkb" / layer / "__init__.py").is_file(), layer
