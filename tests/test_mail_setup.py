"""Setup of the mail assistant: `mail_setup.cmd`, `.ps1` and `.sh`.

Every run gets a target in `tmp_path` and the switch that leaves Thunderbird's entry alone: no
test may reach the registry, `~/.mozilla` or `~/vbkb-mail`. That a target alone already prevents
the entry is therefore checked in the text only.
"""

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ASSETS = Path(__file__).resolve().parents[1] / "skills" / "vbkb-mail" / "assets"
# As the add-on has them; the setup must register exactly these.
NAME = re.search(
    r'const HELPER = "(.+)";', (ASSETS / "thunderbird" / "common.js").read_text("utf-8")
)[1]
ADD_ON = json.loads((ASSETS / "thunderbird" / "manifest.json").read_text("utf-8"))[
    "browser_specific_settings"
]["gecko"]["id"]
WINDOWS = sys.platform == "win32"
STARTER = "start.cmd" if WINDOWS else "start.sh"
SYSTEM = Path(os.environ.get("SystemRoot", "")) / "System32"
POWERSHELL = SYSTEM / "WindowsPowerShell" / "v1.0" / "powershell.exe"

only_windows = pytest.mark.skipif(not WINDOWS, reason="Windows setup")


def _shell() -> str | None:
    if not WINDOWS:
        return "/bin/sh"
    # The `bash` in System32 is WSL; the shell that comes with Git understands Windows paths.
    git = shutil.which("git")
    if not git:
        return None
    return next((str(p) for d in Path(git).parents if (p := d / "usr/bin/sh.exe").exists()), None)


SHELL = _shell()


@pytest.fixture(params=["ps1", "sh"])
def setup(request, tmp_path):
    return _setup(request.param, tmp_path)


@pytest.fixture
def native_setup(tmp_path):
    return _setup("ps1" if WINDOWS else "sh", tmp_path)


def _setup(kind, tmp_path):
    if kind == "ps1" and not WINDOWS:
        pytest.skip("needs Windows")
    if kind == "sh" and not SHELL:
        pytest.skip("no shell")
    # A copy: that way the test sees whether the setup leaves anything in the skill folder.
    assets = tmp_path / "Skills Größe & 100%" / "assets"
    shutil.copytree(ASSETS, assets, ignore=shutil.ignore_patterns("__pycache__"))
    add_on = assets / "thunderbird"
    if not add_on.exists():
        (add_on / "_locales" / "en").mkdir(parents=True)
        (add_on / "manifest.json").write_text("{}")
        (add_on / "_locales" / "en" / "messages.json").write_text("{}")
    # Git's shell leaves a path with brackets untranslated for the Windows Python.
    user = "Jürgen & Söhne" if WINDOWS and kind == "sh" else "Jürgen & Söhne [1]"
    return Setup(kind, assets, tmp_path / user / "vbkb-mail")


class Setup:
    def __init__(self, kind, assets, target):
        self.kind = kind
        self.assets = assets
        self.target = target
        self.program = target / "program"

    def __call__(
        self, *options, python=sys.executable, language="en_US.UTF-8", status=0, path=None
    ):
        script = self.assets / f"mail_setup.{self.kind}"
        if self.kind == "ps1":
            command = [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script]
            command += ["-Target", self.target, "-NoRegister"]
            command += ["-Python", python] if python else []
            command += options
        else:
            command = [SHELL, script.as_posix(), "--target", _posix(self.target)]
            command += ["--no-register"]
            command += ["--python", _posix(python)] if python else []
            command += [f"-{o.lower()}" if o.startswith("-") else o for o in options]
        environment = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
        environment["LC_ALL"] = language
        if path is not None:
            environment = {k: v for k, v in environment.items() if k.upper() != "PATH"}
            environment["PATH"] = str(path)
        if WINDOWS and self.kind == "sh":
            environment["PATH"] = f"{Path(SHELL).parent}{os.pathsep}{environment['PATH']}"
        done = subprocess.run(
            command, capture_output=True, stdin=subprocess.DEVNULL, env=environment, timeout=120
        )
        output = (done.stdout + done.stderr).decode("utf-8", "replace")
        assert done.returncode == status, output
        return output


def _posix(path) -> str:
    text = Path(path).as_posix()
    return f"/{text[0].lower()}{text[2:]}" if text[1:2] == ":" else text


def _files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*.*")}


def _check(setup) -> dict:
    python = (setup.program / "python.txt").read_text(encoding="utf-8").strip()
    assert Path(python).is_absolute()
    command = [python, "-I", "-X", "utf8", setup.program / "helper", "check"]
    environment = {**os.environ, "VBKB_MAIL_HOME": str(setup.target)}
    done = subprocess.run(command, capture_output=True, env=environment, check=True)
    return json.loads(done.stdout)


def _ask(target: Path) -> dict:
    """Starts the helper as Thunderbird does (`subprocess_win.worker.js`) and asks for settings."""
    manifest = target / "program" / f"{NAME}.json"
    path = json.loads(manifest.read_text(encoding="utf-8"))["path"]
    arguments = [path, str(manifest), ADD_ON]
    if WINDOWS:
        arguments[0] = f"{manifest.parent}\\{path}"
        quoted = [f'"{a}"' if re.search(r"\s", a) else a for a in arguments]
        command = 'cmd.exe /s/c "' + " ".join(quoted) + '"'
        options = {
            "executable": os.environ["COMSPEC"],
            "creationflags": subprocess.CREATE_NO_WINDOW,
        }
    else:
        command, options = arguments, {}
    request = json.dumps({"command": "settings_read"}).encode()
    done = subprocess.run(
        command,
        input=struct.pack("=I", len(request)) + request,
        capture_output=True,
        cwd=os.path.dirname(arguments[0]),
        env={**os.environ, "VBKB_MAIL_HOME": str(target)},
        timeout=60,
        **options,
    )
    (size,) = struct.unpack("=I", done.stdout[:4])
    assert len(done.stdout) == 4 + size, done.stderr
    return json.loads(done.stdout[4:])


def test_sets_up(setup):
    before = _files(setup.assets)
    output = setup()
    assert output.startswith("Done." if setup.kind == "sh" else ("Done.", "Fertig.", "Listo."))
    assert "vbkb-mail.xpi" in output
    assert _files(setup.assets) == before

    starter = "start.cmd" if setup.kind == "ps1" else "start.sh"
    names = {"helper", "python.txt", starter, f"{NAME}.json"}
    assert {p.name for p in setup.program.iterdir()} == names
    assert {p.name for p in setup.target.iterdir()} == {"program", "vbkb-mail.xpi"}
    assert _files(setup.program / "helper") == _files(setup.assets / "helper")
    assert _check(setup) == {"version": "2", "settings": "missing"}

    manifest = json.loads((setup.program / f"{NAME}.json").read_text(encoding="utf-8"))
    assert manifest["name"] == NAME
    assert manifest["type"] == "stdio"
    assert manifest["allowed_extensions"] == [ADD_ON]

    with zipfile.ZipFile(setup.target / "vbkb-mail.xpi") as add_on:
        packed = {name: add_on.read(name) for name in add_on.namelist()}
    assert "manifest.json" in packed
    assert packed == _files(setup.assets / "thunderbird")


# Without a space Thunderbird passes the path unquoted, and `&` would split the command.
@pytest.mark.parametrize("folder", ["Jürgen & Söhne", "A&B", "50%,(x)^y"])
def test_thunderbird_starts_the_helper(native_setup, tmp_path, folder):
    native_setup.target = tmp_path / folder / "vbkb-mail"
    native_setup()
    assert _ask(native_setup.target)["version"] == "2"


def test_second_run_renews_the_program_only(setup):
    setup()
    own = {
        "settings.json": "{}",
        "senders.json": "[]",
        "mails/2026-12-25_100000_Offer/mail.json": "{}",
        "answers/answer.json": "{}",
    }
    for name, text in own.items():
        path = setup.target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (setup.program / "helper" / "vbkb_mail" / "gone.py").write_text("")
    (setup.program / "helper" / "__main__.py").write_text("broken")
    (setup.target / "vbkb-mail.xpi").write_text("broken")
    setup()
    assert _files(setup.program / "helper") == _files(setup.assets / "helper")
    assert zipfile.is_zipfile(setup.target / "vbkb-mail.xpi")
    assert {name: (setup.target / name).read_text() for name in own} == own

    setup("-Remove")
    assert {name: text.decode() for name, text in _files(setup.target).items()} == own
    assert not setup.program.exists()
    setup("-Remove")


def test_renews_while_the_helper_runs(native_setup):
    native_setup()
    environment = {**os.environ, "VBKB_MAIL_HOME": str(native_setup.target)}
    # As in Thunderbird, the program folder is the current folder.
    running = subprocess.Popen(
        [sys.executable, "-I", native_setup.program / "helper"],
        cwd=native_setup.program,
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        native_setup()
        assert _files(native_setup.program / "helper").keys() >= {"__main__.py"}
        assert _check(native_setup)["version"] == "2"
        if WINDOWS:
            # Windows does not let go of the folder: all of it stays, nothing half removed.
            before = _files(native_setup.target)
            assert "Thunderbird" in native_setup("-Remove", status=1)
            assert _files(native_setup.target) == before
    finally:
        running.communicate(timeout=30)


@only_windows
def test_locked_helper_stays_whole(native_setup):
    native_setup()
    before = _files(native_setup.target)
    # Python opens files without the right to rename them.
    with open(native_setup.program / "helper" / "__main__.py"):
        assert "Thunderbird" in native_setup(status=1)
    assert _files(native_setup.target) == before
    native_setup()
    assert not (native_setup.program / "helper.new").exists()


def test_reason_if_it_fails(setup):
    setup()
    before = _files(setup.target)
    assert "Python 3.14" in setup(python=setup.assets / "missing.exe", status=1)
    (setup.assets / "helper" / "vbkb_mail" / "cli.py").write_text("raise SystemExit('broken')")
    assert "broken" in setup(status=1)
    (setup.assets / "thunderbird" / "manifest.json").rename(setup.assets / "elsewhere.json")
    assert "manifest.json" in setup(status=1)
    assert _files(setup.target) == before


def _python_package(file: Path) -> str:
    """Packs this Python like the package from python.org; returns its SHA-256."""
    base = Path(sys.base_prefix)
    unneeded = {"site-packages", "test", "idlelib", "tkinter", "ensurepip", "__pycache__"}
    with zipfile.ZipFile(file, "w") as package:
        for path in (base / "python.exe", *base.glob("*.dll")):
            package.write(path, path.name)
        package.writestr("python314._pth", "Lib\nDLLs\n.\n")
        for folder in ("Lib", "DLLs"):
            for path in (base / folder).rglob("*"):
                if path.is_file() and not unneeded & set(path.relative_to(base).parts):
                    package.write(path, path.relative_to(base))
    return hashlib.sha256(file.read_bytes()).hexdigest()


@only_windows
def test_gets_its_own_python(native_setup, tmp_path):
    package = tmp_path / "python.zip"
    checksum = _python_package(package)
    script = native_setup.assets / "mail_setup.ps1"
    text = script.read_text(encoding="utf-8-sig")
    text, count = re.subn(r"(?m)^\$PackageUrl = .*$", f"$PackageUrl = '{package.as_uri()}'", text)
    assert count == 1

    # No Python, `uv` or `winget` within reach, and a package that is not the expected one.
    script.write_text(text, encoding="utf-8-sig")
    assert "SHA-256" in native_setup(python=None, path=SYSTEM, status=1)
    assert not list(native_setup.program.iterdir())

    text, count = re.subn(r"(?m)^\$PackageHash = .*$", f"$PackageHash = '{checksum}'", text)
    assert count == 1
    script.write_text(text, encoding="utf-8-sig")
    # Whatever a broken-off run left does not get in the way.
    (native_setup.program / "python.new").mkdir()
    output = native_setup(python=None, path=SYSTEM)
    # The person learns what is downloaded, from where and to which place.
    assert "www.python.org" in output and str(native_setup.program / "python") in output
    own = native_setup.program / "python" / "python.exe"
    python = (native_setup.program / "python.txt").read_text(encoding="utf-8").strip()
    assert os.path.samefile(python, own)
    assert not (native_setup.program / "python.new").exists()
    assert _check(native_setup)["version"] == "2"
    assert _ask(native_setup.target)["version"] == "2"

    # Renewing needs no download, removing takes the Python along.
    package.rename(tmp_path / "elsewhere.zip")
    native_setup(python=None, path=SYSTEM)
    native_setup("-Remove", path=SYSTEM)
    assert not native_setup.program.exists()


def test_broken_off_swap_keeps_the_old_copy(setup):
    setup()
    before = _files(setup.target)
    (setup.program / "helper").rename(setup.program / "helper.old")
    (setup.assets / "helper" / "vbkb_mail" / "cli.py").write_text("raise SystemExit('broken')")
    assert "broken" in setup(status=1)
    assert _files(setup.target) == before


def test_surplus_argument_is_refused(setup, tmp_path):
    setup()
    before = _files(setup.target)
    status = 1 if setup.kind == "ps1" else 2
    # Without `-Python`: a loose value must not end up there either.
    for options in (["-Remove", str(tmp_path)], ["Remove"], ["-Remove", "-Unknown"]):
        setup(*options, python=None, status=status)
        assert _files(setup.target) == before


@pytest.mark.skipif(not SHELL, reason="no shell")
def test_shell_takes_no_switch_for_a_folder(tmp_path):
    setup = _setup("sh", tmp_path)
    setup()
    before = _files(setup.target)
    assert "--target needs a folder" in setup("-Target", "-Remove", status=2)
    assert _files(setup.target) == before


def test_foreign_folder_is_spared(setup):
    foreign = {"program/helper/__main__.py": b"theirs", "vbkb-mail.xpi": b"theirs"}
    for name, data in foreign.items():
        path = setup.target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    setup("-Remove", status=1)
    assert _files(setup.target) == foreign
    # Otherwise the folder would count as its own afterwards.
    setup(status=1)
    assert _files(setup.target) == foreign


@pytest.mark.parametrize("options", [[], ["-Remove"]])
def test_foreign_file_in_place_of_the_program_is_spared(setup, options):
    setup.target.mkdir(parents=True)
    setup.program.write_bytes(b"theirs")
    (setup.target / "vbkb-mail.xpi").write_bytes(b"theirs")
    output = setup(*options, status=1)
    assert re.search("does not belong|gehört nicht|no pertenece", output)
    assert setup.program.read_bytes() == b"theirs"
    assert (setup.target / "vbkb-mail.xpi").read_bytes() == b"theirs"


@pytest.mark.parametrize("left", ["", "helper.new", "helper.old/vbkb_mail"])
def test_remove_after_a_broken_off_first_run(setup, left):
    (setup.program / left).mkdir(parents=True)
    setup("-Remove")
    assert not setup.program.exists()


@only_windows
@pytest.mark.parametrize("left", ["python.new.zip", "python.new", "python/python314._pth"])
def test_remove_after_a_broken_off_download(native_setup, left):
    (native_setup.program / left).mkdir(parents=True)
    native_setup("-Remove")
    assert not native_setup.program.exists()


def _manual_blocks(language):
    text = (ASSETS / "manual-setup.md").read_text(encoding="utf-8")
    blocks = re.findall(rf"^   ```{language}\n(.*?)^   ```$", text, re.DOTALL | re.MULTILINE)
    return [re.sub(r"(?m)^   ", "", block) for block in blocks]


def test_setup_by_hand_gives_the_same(native_setup, tmp_path):
    native_setup()
    (starter,) = _manual_blocks("bat" if WINDOWS else "sh")
    (manifest,) = _manual_blocks("json")
    assert (native_setup.program / STARTER).read_text(encoding="utf-8") == starter
    made = json.loads((native_setup.program / f"{NAME}.json").read_text(encoding="utf-8"))
    by_hand = json.loads(manifest)
    if not WINDOWS:
        by_hand["path"] = made["path"]
    assert by_hand == made

    # Followed step by step, the helper answers as after the setup.
    program = tmp_path / "by hand & more" / "vbkb-mail" / "program"
    shutil.copytree(ASSETS / "helper", program / "helper")
    (program / "python.txt").write_text(f"{sys.executable}\n", encoding="utf-8")
    (program / STARTER).write_text(starter, encoding="utf-8")
    (program / STARTER).chmod(0o755)
    if not WINDOWS:
        by_hand["path"] = str(program / STARTER)
    (program / f"{NAME}.json").write_text(json.dumps(by_hand), encoding="utf-8")
    assert _ask(program.parent)["version"] == "2"


def test_setup_by_hand_names_the_same_entry():
    text = (ASSETS / "manual-setup.md").read_text(encoding="utf-8")
    windows = (ASSETS / "mail_setup.ps1").read_text(encoding="utf-8-sig")
    key = re.search(r'\$RegistryKey = "HKCU:(.*)\$Name"', windows)[1]
    assert f'reg add "HKCU{key}{NAME}" /ve' in text
    assert f"~/.mozilla/native-messaging-hosts/{NAME}.json" in text


@only_windows
def test_double_click_file(native_setup):
    script = native_setup.assets / "mail_setup.cmd"
    command = f'cmd.exe /d /s /c ""{script}" -Target "{native_setup.target}" -NoRegister'
    command += f' -Python "{sys.executable}""'
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _check(native_setup)["version"] == "2"

    command = f'cmd.exe /d /s /c ""{script}" -Target "{native_setup.target}" -NoRegister'
    command += ' -Remove loose"'
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    assert done.returncode == 1, done.stdout + done.stderr
    assert _check(native_setup)["version"] == "2"


@pytest.mark.skipif(not SHELL, reason="no shell")
@pytest.mark.parametrize(
    ("language", "start"), [("de_DE.UTF-8", "Fertig."), ("es_ES", "Listo."), ("fr_FR", "Done.")]
)
def test_language_of_the_shell(tmp_path, language, start):
    assert _setup("sh", tmp_path)(language=language).startswith(start)


@only_windows
def test_languages_of_windows_are_complete():
    text = (ASSETS / "mail_setup.ps1").read_text(encoding="utf-8-sig")
    tables = re.findall(r"^    (de|en|es) = @\{\n(.*?)^    \}", text, re.M | re.S)
    keys = {language: re.findall(r"^        (\w+) =", body, re.M) for language, body in tables}
    assert keys["de"] == keys["en"] == keys["es"] != []


def test_target_alone_is_never_registered():
    windows = (ASSETS / "mail_setup.ps1").read_text(encoding="utf-8-sig")
    assert "$Register = -not ($NoRegister -or $Target)\n" in windows
    lines = windows.splitlines()
    uses = [i for i, line in enumerate(lines) if "$RegistryKey" in line][1:]
    assert uses
    for i in uses:
        assert "if ($Register" in lines[i - 1] + lines[i]
    linux = (ASSETS / "mail_setup.sh").read_text(encoding="utf-8")
    assert "\n            register=\n" in linux.split("--target)")[1].split("--python)")[0]
    assert "\nregister=yes\n" in linux


def test_file_formats():
    assert (ASSETS / "mail_setup.ps1").read_bytes().startswith(b"\xef\xbb\xbf")
    assert b"\r" not in (ASSETS / "mail_setup.sh").read_bytes()
    command = (ASSETS / "mail_setup.cmd").read_bytes()
    assert command.isascii()
    assert command.count(b"\n") == command.count(b"\r\n") > 0


def test_shellcheck_finds_nothing():
    if not shutil.which("shellcheck"):
        pytest.skip("shellcheck is not installed (Ubuntu: apt install shellcheck)")
    check = subprocess.run(
        ["shellcheck", str(ASSETS / "mail_setup.sh")], capture_output=True, text=True
    )
    assert check.returncode == 0, check.stdout
