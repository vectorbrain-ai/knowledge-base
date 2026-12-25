import json
import os
import subprocess
import sys
from datetime import date

import pytest

from tests import mail_helper_path

# isort: split
from vbkb_mail import cli, settings

ANNA = ["--address", "Anna <anna@example.com>"]
CASE = ["--type", "Projects", "--case", "3715"]


@pytest.fixture
def run(tmp_path, capsys):
    def call(*arguments):
        status = cli.main([str(argument) for argument in arguments], tmp_path)
        out, err = capsys.readouterr()
        # Exactly one of the two is used.
        assert (status, bool(out), bool(err)) in [(0, True, False), (1, False, True)]
        if status == 0:
            return out.removesuffix("\n")
        failure = json.loads(err)
        assert failure["version"] == "1"
        return failure["error"]["code"], failure["error"]["values"]

    return call


@pytest.fixture
def mail(tmp_path):
    settings.save(tmp_path, str(tmp_path / "mails"), str(tmp_path / "answers"), 30)
    folder = tmp_path / "mails" / "2026-12-25_100000_Offer"
    (folder / "attachments").mkdir(parents=True)
    (folder / "mail.eml").write_bytes(b"mail")
    (folder / "attachments" / "Größe.pdf").write_bytes(b"plan")
    entry = {"name": "Größe.pdf", "type": "application/pdf", "file": "Größe.pdf"}
    (folder / "mail.json").write_text(json.dumps({"kind": "mail", "attachments": [entry]}))
    return folder


def test_check(tmp_path, run):
    assert json.loads(run("check")) == {"version": "1", "settings": "missing"}
    assert not list(tmp_path.iterdir())
    settings.save(tmp_path, str(tmp_path / "mails"), str(tmp_path / "answers"), 30)
    assert json.loads(run("check")) == {"version": "1", "settings": "saved"}
    (tmp_path / "settings.json").write_text("{")
    assert json.loads(run("check")) == {"version": "1", "settings": "unreadable"}


@pytest.mark.parametrize("command", ["nonsense", "settings_read", "settings_write", "mail_save"])
def test_unknown_command(run, command):
    assert run(command) == ("unknown_command", {"command": command})


@pytest.mark.parametrize(
    "arguments",
    [
        ["file"],
        ["file", "--mail", "x", "--to", "y", "--attachment", "two"],
        ["sender_find"],
        ["sender_find", "--addr", "anna@example.com"],
        ["sender_assign", *ANNA, "--type", "Projects"],
        ["check", "more"],
    ],
)
def test_bad_arguments(run, arguments):
    code, values = run(*arguments)
    assert code == "bad_arguments" and values["reason"]


def test_file(tmp_path, run, mail):
    target = tmp_path / "Verträge"
    target.mkdir()
    assert run("file", "--mail", mail, "--to", target) == str(target / f"{mail.name}.eml")
    one = ["file", "--mail", mail, "--attachment", 1, "--to", target]
    assert run(*one) == str(target / "Größe.pdf")
    assert run(*one, "--name", "Plan.pdf") == str(target / "Plan.pdf")
    assert (target / "Plan.pdf").read_bytes() == b"plan"
    assert run(*one) == ("target_exists", {"path": str(target / "Größe.pdf")})


def test_file_without_settings(tmp_path, run):
    assert run("file", "--mail", tmp_path, "--to", tmp_path) == ("not_configured", {})


def test_senders(run, tmp_path):
    entry = {"type": "Projects", "case": "3715", "name": "Größe"}
    entry["confirmed"] = date.today().isoformat()
    assert run("sender_find", *ANNA) == "[]"
    out = run("sender_assign", *ANNA, *CASE, "--name", "Größe")
    assert "Größe" in out
    assert json.loads(out) == [entry]
    assert json.loads(run("sender_assign", *ANNA, *CASE)) == [entry]
    assert json.loads(run("sender_find", *ANNA)) == [entry]
    assert run("sender_remove", *ANNA, *CASE) == "[]"
    assert run("sender_find", "--address", "Anna") == ("bad_address", {})


def test_a_failed_write_is_reported(run, tmp_path, monkeypatch):
    def fail(source, target):
        raise PermissionError(13, "Permission denied", str(source), None, str(target))

    monkeypatch.setattr(os, "replace", fail)
    assert run("sender_assign", *ANNA, *CASE) == (
        "write_failed",
        {"path": str(tmp_path / "senders.json"), "reason": "Permission denied"},
    )


def test_an_unexpected_error(run, monkeypatch):
    def fail(*_):
        raise RuntimeError("surprise")

    monkeypatch.setattr(cli.senders, "find", fail)
    assert run("sender_find", *ANNA) == ("internal", {"reason": "RuntimeError: surprise"})


@pytest.mark.parametrize("options", [["-X", "utf8"], []])
def test_as_a_process(tmp_path, mail, options):
    place = tmp_path / "Öl & 100% x"
    place.mkdir()

    def call(*arguments):
        return subprocess.run(
            [sys.executable, "-I", "-B", *options, str(mail_helper_path.HELPER), *arguments],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            cwd=place,
            env=os.environ | {"VBKB_MAIL_HOME": str(tmp_path)},
            timeout=60,
        )

    arguments = ["file", "--mail", str(mail), "--attachment", "1", "--to", str(place)]
    done = call(*arguments)
    assert (done.returncode, done.stderr) == (0, b"")
    assert done.stdout.decode("utf-8").rstrip("\r\n") == str(place / "Größe.pdf")
    done = call(*arguments)
    assert (done.returncode, done.stdout) == (1, b"")
    values = json.loads(done.stderr.decode("utf-8"))["error"]["values"]
    assert values == {"path": str(place / "Größe.pdf")}
