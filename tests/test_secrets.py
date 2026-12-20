"""Tests of `config.secret_store`: read, set and report missing secrets in the secrets file.

Secrets are kept separate from the config. Cases: secret, secret without file, encoding,
setting a secret. No text of this module ever names a value.
"""

import codecs
import logging
import os
import stat
import subprocess
import sys

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.base import files
from vbkb.config import secret_store, settings

VALUE = "Sehr-Geheim-42"


def _file(tmp_path, content: str | bytes, name: str = "secret.env"):
    file = tmp_path / "outside" / name
    file.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        file.write_bytes(content.encode("utf-8"))
    else:
        file.write_bytes(content)
    return file


def _remainders(folder):
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".tmp"))


def _impossible(call, *arguments) -> str:
    with pytest.raises(domain.RunImpossible) as error:
        call(*arguments)
    return str(error.value)


# --- Location from the config ----------------------------------------------------------------


def _round(tmp_path, secrets_file: str):
    locations = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"machine": {"secrets_file": secrets_file}},
        example=False,
    )
    return settings.for_round(settings.start(locations.config))


def test_location_from_the_config(tmp_path):
    file = tmp_path / "outside" / "secret.env"
    assert secret_store.location(_round(tmp_path, str(file))) == file


def test_location_without_entry_is_none(tmp_path):
    assert secret_store.location(_round(tmp_path, "")) is None


def test_location_with_incomplete_path_is_a_setup_gap(tmp_path):
    text = _impossible(secret_store.location, _round(tmp_path, "secret.env"))
    assert "machine.secrets_file" in text
    assert "not a full path" in text


# --- read (test_anpassung: secret, secret without file) ---------------------------------------


def test_secret_read_line_by_line(tmp_path):
    """Comments, `=` in the value, quotes around the value, spaces at the edge, blank lines;
    a missing secret is "nicht da"."""
    file = _file(
        tmp_path,
        "# Zugang zum Mailkonto\n"
        "\n"
        "SMTP_PASS=abc=def==\n"
        "  IMAP_PASS  =   mit Leerzeichen innen   \n"
        'GEHEIMCODE="in Anführungszeichen"\n'
        "TOKEN_B='simply'\n"
        "   # eingerückter Kommentar=kein Wert\n"
        "ZEILE_OHNE_GLEICH\n",
    )
    assert secret_store.value(file, "SMTP_PASS") == "abc=def=="
    assert secret_store.value(file, "IMAP_PASS") == "mit Leerzeichen innen"
    assert secret_store.value(file, "GEHEIMCODE") == "in Anführungszeichen"
    assert secret_store.value(file, "TOKEN_B") == "simply"
    assert secret_store.value(file, "FEHLT") is None
    assert secret_store.value(file, "ZEILE_OHNE_GLEICH") is None
    assert secret_store.value(file, "# eingerückter Kommentar") is None


def test_crlf_and_bom_do_not_interfere(tmp_path):
    file = _file(tmp_path, codecs.BOM_UTF8 + b"ERSTES=one\r\nZWEITES=two\r\n")
    assert secret_store.value(file, "ERSTES") == "one"
    assert secret_store.value(file, "ZWEITES") == "two"


def test_with_a_duplicate_name_the_first_line_counts(tmp_path):
    file = _file(tmp_path, "NAME=only_then\nNAME=then\n")
    assert secret_store.value(file, "NAME") == "only_then"


def test_empty_value_is_not_there(tmp_path):
    file = _file(tmp_path, 'LEER=\nLEER_ZITIERT=""\n')
    assert secret_store.value(file, "LEER") is None
    assert secret_store.value(file, "LEER_ZITIERT") is None


def test_secret_without_file(tmp_path):
    """If no secrets file is set or present, every secret is "nicht da"."""
    assert secret_store.value(None, "SMTP_PASS") is None
    assert secret_store.value(tmp_path / "gives_it_not.env", "SMTP_PASS") is None
    assert not secret_store.is_set(None, "SMTP_PASS")
    assert not secret_store.is_set(tmp_path / "gives_it_not.env", "SMTP_PASS")


@pytest.mark.parametrize(
    "data",
    [
        "SMTP_PASS=Größe\n".encode("cp1252"),
        codecs.BOM_UTF16_LE + "SMTP_PASS=Wert7xq\n".encode("utf-16-le"),
    ],
    ids=["ansi", "utf16"],
)
def test_secrets_file_not_in_utf8_is_reported_clearly(tmp_path, data):
    """Aborts with a clear error that names the path and "save as UTF-8", never a value — a setup
    gap, not a crash with traceback."""
    file = _file(tmp_path, data)
    text = _impossible(secret_store.value, file, "SMTP_PASS")
    assert str(file) in text
    assert "save it as UTF-8" in text
    assert "Wert7xq" not in text
    assert "Größe" not in text
    assert _impossible(secret_store.is_set, file, "SMTP_PASS") == text


# --- set (test_anpassung_schreiben: secret_set) -----------------------------------------------


def test_secret_is_set_only_for_a_non_empty_value(tmp_path):
    file = _file(tmp_path, f"DA={VALUE}\nLEER=\n")
    assert secret_store.is_set(file, "DA") is True
    assert secret_store.is_set(file, "LEER") is False
    assert secret_store.is_set(file, "FEHLT") is False


# --- Required (setup gap = RunImpossible) -----------------------------------------------------


def test_required_returns_the_value(tmp_path):
    file = _file(tmp_path, f"STOERMELDUNG_SMTP_PASS={VALUE}\n")
    assert secret_store.required(file, "STOERMELDUNG_SMTP_PASS", "die Störmeldung") == VALUE


def test_required_missing_reports_name_file_and_purpose_never_a_value(tmp_path):
    """If the password is missing, the message names the name of the secret, never a value
    (basis for the fault notice)."""
    file = _file(tmp_path, f"ANDERES={VALUE}\n")
    text = _impossible(secret_store.required, file, "STOERMELDUNG_SMTP_PASS", "die Störmeldung")
    assert "STOERMELDUNG_SMTP_PASS" in text
    assert str(file) in text
    assert "die Störmeldung" in text
    assert VALUE not in text


def test_required_without_secrets_file_names_the_setting():
    text = _impossible(secret_store.required, None, "STOERMELDUNG_SMTP_PASS", "die Störmeldung")
    assert "STOERMELDUNG_SMTP_PASS" in text
    assert "machine.secrets_file" in text


def test_required_missing_is_an_english_error_text(tmp_path):
    """The raised error is in English in the code, independent of the
    language; the message for the check (`missing`) is separate from it."""
    file = _file(tmp_path, f"ANDERES={VALUE}\n")
    text = _impossible(secret_store.required, file, "SMTP_PASS", "das Mailkonto")
    assert text == (
        f"Secret SMTP_PASS is missing from the secrets file {file} (das Mailkonto) — add the "
        "line `SMTP_PASS=…` there."
    )
    text = _impossible(secret_store.required, None, "SMTP_PASS", "das Mailkonto")
    assert text == (
        "Secret SMTP_PASS is missing (das Mailkonto): no secrets file is set in the config "
        "(machine.secrets_file)."
    )


def test_required_missing_also_when_the_file_is_missing(tmp_path):
    file = tmp_path / "gives_it_not.env"
    text = _impossible(secret_store.required, file, "SMTP_PASS", "das Mailkonto")
    assert "SMTP_PASS" in text
    assert str(file) in text


def test_missing_secret_is_not_caught_by_the_per_free_folder_handler(tmp_path):
    """Setup gap: an `except Exception` below it does not swallow it."""
    file = _file(tmp_path, "")
    with pytest.raises(domain.RunImpossible):
        try:
            secret_store.required(file, "SMTP_PASS", "das Mailkonto")
        except Exception:  # noqa: BLE001 — genau das darf es nicht aufhalten
            pytest.fail("LaufUnmoeglich wurde als Exception gefangen")


# --- missing: messages for the check, without abort ------------------------------------------


def test_missing_names_each_missing_one_once_without_value(tmp_path):
    """Data instead of text: for each missing secret name, purpose and place found, in the order of
    the names; the caller builds the display."""
    file = _file(tmp_path, f"IMAP_PASS={VALUE}\n")
    notices = secret_store.missing(
        file, {"IMAP_PASS": "Postfach", "SMTP_PASS": "Versand", "GEHEIMCODE": "Freigabe"}
    )
    assert notices == (
        secret_store.Missing(name="SMTP_PASS", for_what="Versand", file=file),
        secret_store.Missing(name="GEHEIMCODE", for_what="Freigabe", file=file),
    )


def test_missing_without_secrets_file_names_each_without_place():
    notices = secret_store.missing(None, {"SMTP_PASS": "Versand", "GEHEIMCODE": "Freigabe"})
    assert notices == (
        secret_store.Missing(name="SMTP_PASS", for_what="Versand", file=None),
        secret_store.Missing(name="GEHEIMCODE", for_what="Freigabe", file=None),
    )


def test_error_text_of_a_missing_one_is_english(tmp_path):
    """`missing_error` is the error text (English in the code), as `required` raises it — for
    callers that need a technical reason (mail sending)."""
    file = tmp_path / "secrets.env"
    assert secret_store.missing_error(secret_store.Missing("SMTP_PASS", "das Mailkonto", file)) == (
        f"Secret SMTP_PASS is missing from the secrets file {file} (das Mailkonto) — add the "
        "line `SMTP_PASS=…` there."
    )
    assert secret_store.missing_error(secret_store.Missing("SMTP_PASS", "x", None)) == (
        "Secret SMTP_PASS is missing (x): no secrets file is set in the config "
        "(machine.secrets_file)."
    )


def test_missing_with_wrong_encoding_gives_one_message(tmp_path):
    """The encoding is reported exactly once, not per secret; no abort."""
    file = _file(tmp_path, "SMTP_PASS=Größe\n".encode("cp1252"))
    notices = secret_store.missing(file, {"SMTP_PASS": "Versand", "GEHEIMCODE": "Freigabe"})
    assert len(notices) == 1
    assert isinstance(notices[0], str)
    assert "save it as UTF-8" in notices[0]
    assert "Größe" not in notices[0]


def test_missing_with_unreadable_file_gives_one_message(tmp_path):
    """a secrets file that cannot be read (here: a folder in its place) is reported as text
    like the wrong encoding — no `RunImpossible`."""
    file = tmp_path / "outside" / "secret.env"
    file.mkdir(parents=True)
    notices = secret_store.missing(file, {"SMTP_PASS": "Versand", "GEHEIMCODE": "Freigabe"})
    assert len(notices) == 1
    assert isinstance(notices[0], str)
    assert "The secrets file is not readable" in notices[0]
    assert str(file) in notices[0]


def test_missing_without_names_is_empty():
    assert secret_store.missing(None, {}) == ()


# --- set (test_anpassung_schreiben) ----------------------------------------------------------


def test_set_replaces_only_that_one_line(tmp_path, caplog):
    """Comments, CRLF and other secrets stay; no copy, no temporary file;
    logs "geändert", never the value."""
    beforehand = "# Kopf\r\nIMAP_PASS=alt-imap\r\nSMTP_PASS=old\r\n# Fuss\r\nGEHEIMCODE=gc\r\n"
    file = _file(tmp_path, beforehand)
    with caplog.at_level(logging.INFO, logger="vbkb"):
        secret_store.set_value(file, "SMTP_PASS", VALUE)
    assert file.read_bytes() == beforehand.replace("SMTP_PASS=old", f"SMTP_PASS={VALUE}").encode()
    assert sorted(p.name for p in file.parent.iterdir()) == ["secret.env"]
    assert "Secret SMTP_PASS changed" in caplog.text
    assert VALUE not in caplog.text
    assert "old" not in caplog.text


def test_set_appends_and_creates_file_with_folder(tmp_path):
    file = tmp_path / "new" / "depth" / "secret.env"
    secret_store.set_value(file, "SMTP_PASS", VALUE)
    assert file.read_bytes() == f"SMTP_PASS={VALUE}\n".encode()
    secret_store.set_value(file, "IMAP_PASS", "two")
    assert file.read_bytes() == f"SMTP_PASS={VALUE}\nIMAP_PASS=two\n".encode()


def test_set_appends_with_missing_line_ending_and_bom(tmp_path):
    """The BOM stays at the front, the last line gets its line ending in the style of the file."""
    file = _file(tmp_path, codecs.BOM_UTF8 + b"ERSTES=one\r\nZWEITES=two")
    secret_store.set_value(file, "DRITTES", "three")
    expected = b"ERSTES=one\r\nZWEITES=two\r\nDRITTES=three\r\n"
    assert file.read_bytes() == codecs.BOM_UTF8 + expected
    assert secret_store.value(file, "ERSTES") == "one"
    assert secret_store.value(file, "DRITTES") == "three"


def test_set_in_empty_file(tmp_path):
    file = _file(tmp_path, "")
    secret_store.set_value(file, "NAME", "x")
    assert file.read_bytes() == b"NAME=x\n"


def test_set_replaces_the_first_of_two_lines(tmp_path):
    file = _file(tmp_path, "NAME=only_then\nNAME=then\n")
    secret_store.set_value(file, "NAME", "new")
    assert file.read_bytes() == b"NAME=new\nNAME=then\n"
    assert secret_store.value(file, "NAME") == "new"


@pytest.mark.parametrize(
    "value",
    [
        "mit Leerzeichen innen",
        '"in Anführungszeichen"',
        "'einfach'",
        '"nur vorn',
        "hinten'",
        "a=b==c",
        "#beginnt mit Raute",
        "mit # Raute",
        "Ärger über Öl und ß",
        'a"b',
    ],
)
def test_set_reads_back_exactly(tmp_path, value):
    file = _file(tmp_path, "# Kopf\n")
    secret_store.set_value(file, "NAME", value)
    assert secret_store.value(file, "NAME") == value
    secret_store.set_value(file, "NAME", value)
    assert secret_store.value(file, "NAME") == value


def test_set_trims_spaces_at_the_edge(tmp_path):
    file = _file(tmp_path, "")
    secret_store.set_value(file, "NAME", " \t innen bleibt \t ")
    assert secret_store.value(file, "NAME") == "innen bleibt"
    assert file.read_bytes() == b"NAME=innen bleibt\n"


def test_set_cleans_up_temporary_file_on_error(tmp_path, monkeypatch):
    """If the replacement fails, no temporary file (a second copy of all passwords) is left
    behind, and the file is unchanged."""
    beforehand = "SMTP_PASS=old\nIMAP_PASS=imap\n"
    file = _file(tmp_path, beforehand)

    def fails(source, target, *, permission_keep):
        raise PermissionError(13, "locked", str(target))

    monkeypatch.setattr(files, "_replace", fails)
    with pytest.raises(PermissionError):
        secret_store.set_value(file, "SMTP_PASS", VALUE)
    assert file.read_bytes() == beforehand.encode()
    assert _remainders(file.parent) == []


def _permission(file) -> list[str]:
    output = subprocess.run(
        ["icacls", str(file)], check=True, capture_output=True, text=True, encoding="oem"
    ).stdout
    lines = []
    for line in output.replace(str(file), "", 1).splitlines():
        if not line.strip():
            break
        lines.append(line.strip())
    return lines


def test_set_keeps_restricted_permissions(tmp_path):
    """The replacement keeps the permission list restricted by hand, not the inherited permissions
    of the folder (under Linux: the mode bits of the old file)."""
    file = _file(tmp_path, "SMTP_PASS=old\n")
    if sys.platform != "win32":
        os.chmod(file, 0o600)
        secret_store.set_value(file, "SMTP_PASS", VALUE)
        assert secret_store.value(file, "SMTP_PASS") == VALUE
        assert stat.S_IMODE(os.stat(file).st_mode) == 0o600
        assert _remainders(file.parent) == []
        return
    subprocess.run(
        ["icacls", str(file), "/inheritance:r", "/grant:r", "*S-1-1-0:(F)"],
        check=True,
        capture_output=True,
    )
    beforehand = _permission(file)
    assert not any("(I)" in line for line in beforehand)
    secret_store.set_value(file, "SMTP_PASS", VALUE)
    assert secret_store.value(file, "SMTP_PASS") == VALUE
    assert _permission(file) == beforehand
    assert _remainders(file.parent) == []


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("small_name", VALUE),
        ("MIT-STRICH", VALUE),
        ("1ZIFFER", VALUE),
        ("", VALUE),
        ("MIT LEER", VALUE),
        ("#NAME", VALUE),
        ("NAME", ""),
        ("NAME", "  \t "),
        ("NAME", f"{VALUE}\nZWEITE=line"),
        ("NAME", f"{VALUE}\rzwei"),
    ],
)
def test_set_refuses_without_naming_the_value(tmp_path, name, value):
    beforehand = "NAME=old\n"
    file = _file(tmp_path, beforehand)
    with pytest.raises(ValueError) as error:
        secret_store.set_value(file, name, value)
    if value.strip():
        assert VALUE not in str(error.value)
    assert "ZWEITE=line" not in str(error.value)
    assert "rzwei" not in str(error.value)
    assert file.read_bytes() == beforehand.encode()


def test_set_without_secrets_file_in_the_config():
    with pytest.raises(domain.RunImpossible, match="machine.secrets_file"):
        secret_store.set_value(None, "SMTP_PASS", VALUE)


def test_set_wrongly_encoded_file_stays(tmp_path):
    data = "SMTP_PASS=Größe\n".encode("cp1252")
    file = _file(tmp_path, data)
    text = _impossible(secret_store.set_value, file, "IMAP_PASS", VALUE)
    assert "save it as UTF-8" in text
    assert VALUE not in text
    assert "Größe" not in text
    assert file.read_bytes() == data
    assert _remainders(file.parent) == []
