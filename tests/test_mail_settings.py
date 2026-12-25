"""Add-on `mail` at the extension point: `BRAUCHT`, add-on type, table, keys, check,
service, commands.

The keys stand in the config itself under `mail.*` (no module file, no `an`, no `base`), what
is missing is reported by `check` for `vbkb check` and by the watcher before fetching. The finished
call is named by `vbkb check` as long as the read pointer is missing.
"""

import json
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment.mail_world import CODE, SECRETS, MailWorld
from vbkb import domain
from vbkb.addons import mail, questions
from vbkb.addons.mail import channel
from vbkb.addons.questions import state
from vbkb.config import module_directory, settings
from vbkb.storage import ledger
from vbkb.tasks import overall_check


@pytest.fixture
def world(tmp_path, monkeypatch):
    world = MailWorld.create(tmp_path, monkeypatch)
    yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


def _texts(world: MailWorld) -> list[str]:
    return [b.text for b in mail.check(world.round(), world.secrets_file)]


def _read_pointer_create(world: MailWorld) -> None:
    book = ledger.open_ledger(
        world.locations.log_folder, addons=mail.ADDON_TYPES, tables=mail.TABLES
    )
    try:
        state.read_pointer_set(book, mail.TABLES[0], "0:555:")
    finally:
        ledger.close(book)


# --- What the add-on brings ---------------------------------------------------------------------


def test_add_on_brings_under_the_fixed_names(tmp_path):
    assert mail.NEED == (questions.ADDON,)
    assert mail.ADDON_TYPES == (state.message_type("mail"),)
    assert mail.ADDON_TYPES[0].name == "mail_message" and not mail.ADDON_TYPES[0].with_dossier
    assert mail.TABLES == (state.read_pointer_table("mail"),)
    assert mail.TABLES[0].name == "mail_read_pointer"
    assert set(mail.COMMANDS) == {"mail-check", "mail-read-pointer"}
    (daemon,) = mail.daemons(tmp_path)
    assert (daemon.name, daemon.addon, daemon.module) == (
        "channel_mail",
        "mail",
        "vbkb.addons.mail.daemon",
    )
    assert daemon.lock == tmp_path / "running" / "channel_mail.lock"
    assert not (tmp_path / "running").exists()


def test_keys_and_defaults():
    """Without `an`: list required (empty), server required (empty), ports 993 and
    465, folder INBOX, deadlines 30 s, sender empty."""
    defaults = {e.key: e.default for e in mail.SETTINGS}
    assert defaults == {
        "mail.whitelist": [],
        "mail.imap.host": "",
        "mail.imap.user": "",
        "mail.imap.port": 993,
        "mail.imap.folder": "INBOX",
        "mail.imap.deadline_s": 30,
        "mail.smtp.host": "",
        "mail.smtp.user": "",
        "mail.smtp.port": 465,
        "mail.smtp.sender": "",
        "mail.smtp.deadline_s": 30,
        "mail.attachment_mb": 20,
        "mail.forwarding_prefix": ["WG:", "Fwd:", "FW:", "Wtr:", "TR:"],
    }
    (items,) = [e for e in mail.SETTINGS if e.key == "mail.whitelist"]
    assert items.type == "object"
    assert [f.key for f in items.fields] == ["identifier", "name"]
    assert all(mail.WORDING.has(f"config.{e.key}") for e in mail.SETTINGS)


def test_directory_accepts_the_add_on_with_questions(world):
    _, directory = module_directory.read(settings.start(world.locations.config))
    assert [p.name for p in directory.addons] == ["questions", "mail"]
    assert directory.findings == ()
    assert [d.name for d in directory.daemons] == ["channel_mail"]
    assert {b.name for b in directory.commands} == {"mail-check", "mail-read-pointer"}


def test_without_questions_mail_drops_out(world):
    """`mail` without `questions` in `features.addons` does not run - check message,
    no services."""
    world.a_places({"features": {"addons": ["mail"]}})
    _, directory = module_directory.read(settings.start(world.locations.config))
    assert directory.addons == () and directory.daemons == ()
    (finding,) = directory.findings
    assert "Add-on mail needs the add-on questions" in finding.text


# --- Check --------------------------------------------------------------------------------------


def test_completely_set_up_without_issue(world):
    _read_pointer_create(world)
    assert _texts(world) == []


def test_missing_required_values_are_all_named(tmp_path):
    """Only switched on, nothing else -> all missing required values by name: IMAP host and
    user, SMTP host and user, list; plus the secrets and the read pointer."""
    locations = test_locations.fresh_locations(
        tmp_path / "empty",
        config={"ai": {"connector": ""}, "features": {"addons": ["questions", "mail"]}},
        example=False,
    )
    round_ = module_directory.for_round(settings.start(locations.config))
    findings = mail.check(round_, None)
    texts = [b.text for b in findings]
    for key in (
        "mail.imap.host",
        "mail.imap.user",
        "mail.smtp.host",
        "mail.smtp.user",
        "mail.whitelist",
    ):
        assert f"fehlt: {key}" in texts
    for name in ("IMAP_PASS", "SMTP_PASS", "GEHEIMCODE"):
        assert any(t.startswith(f"Geheimnis {name} fehlt") for t in texts)
    assert any("vbkb mail-read-pointer" in t for t in texts)
    assert {b.severity for b in findings} == {domain.Severity.FAULT}
    assert not (locations.log_folder / ledger.FILE_NAME).exists()


def test_entry_without_identifier_is_named_with_its_position(world):
    """Entry without identifier (name only) at position 1 -> "mail.whitelist[1].identifier"."""
    _read_pointer_create(world)
    world.a_places(
        {
            "mail": {
                "whitelist": [{"identifier": "chef@beispiel.test", "name": "Chef"}, {"name": "X"}]
            }
        }
    )
    assert _texts(world) == ["fehlt: mail.whitelist[1].identifier"]


def test_list_of_bare_addresses_does_not_run(world):
    """List of texts instead of objects - there is only the one format; the config is not
    readable and names the position (the channel does not silently serve nobody)."""
    world.a_places({"mail": {"whitelist": ["chef@beispiel.test"]}})
    with pytest.raises(domain.RunImpossible, match=r"mail\.whitelist\[0\]"):
        world.round()


def test_missing_secrets_never_name_a_value(world):
    """Only name and location of each missing secret, never a value of an existing one."""
    _read_pointer_create(world)
    world.secrets({"IMAP_PASS": SECRETS["IMAP_PASS"]})
    texts = _texts(world)
    assert [t.split()[1] for t in texts] == ["SMTP_PASS", "GEHEIMCODE"]
    assert all(SECRETS["IMAP_PASS"] not in t and CODE not in t for t in texts)
    assert all(str(world.secrets_file) in t for t in texts)


def test_secrets_file_not_in_utf8_is_a_message(world):
    _read_pointer_create(world)
    world.secrets_file.write_bytes("GEHEIMCODE=Ä\n".encode("utf-16"))
    (text,) = _texts(world)
    assert "UTF-8" in text


def test_missing_read_pointer_names_the_command(world):
    """As long as the read pointer is missing, `vbkb check` names the call."""
    ledger.close(ledger.open_ledger(world.locations.log_folder))
    (text,) = _texts(world)
    assert "Lesezeiger fehlt" in text and "vbkb mail-read-pointer" in text


def test_check_in_english(world):
    """The messages of the check stand in the catalog of the add-on, in the configured language."""
    ledger.close(ledger.open_ledger(world.locations.log_folder))
    world.secrets({k: v for k, v in SECRETS.items() if k != "GEHEIMCODE"})
    world.locations.config_change({"language": "en"})
    secret, pointer = _texts(world)
    assert "(secret code that must appear in the text of every question by mail)" in secret
    assert secret.startswith("Secret GEHEIMCODE is missing (")
    assert "administration" in secret and "“Set”" in secret
    assert secret.endswith(f"add the line `GEHEIMCODE=…` to the file {world.secrets_file}.")
    assert pointer.startswith("Mail channel: read pointer missing — create it with: ")
    assert "vbkb mail-read-pointer" in pointer


def test_check_creates_no_ledger(world):
    _texts(world)
    assert not (world.locations.log_folder / ledger.FILE_NAME).exists()


def test_overall_check_calls_the_check_of_the_add_on(world):
    """Via `vbkb check` (overall check): the missing secret code stands as a message of the
    add-on, the read pointer does not (it is created)."""
    _read_pointer_create(world)
    world.secrets({k: v for k, v in SECRETS.items() if k != "GEHEIMCODE"})
    texts = [b.text for b in overall_check.check(world.locations.config, programs={})]
    assert [t for t in texts if "GEHEIMCODE" in t or "Lesezeiger" in t] == [
        t for t in texts if t.startswith("Geheimnis GEHEIMCODE fehlt")
    ]
    assert any(t.startswith("Geheimnis GEHEIMCODE fehlt") for t in texts)


def test_secrets_are_not_keys_of_the_config():
    """Passwords and secret code stand only in the secrets file."""
    names = json.dumps([e.key.lower() for e in mail.SETTINGS])
    assert set(channel.SECRETS) == {"IMAP_PASS", "SMTP_PASS", "GEHEIMCODE"}
    for word in ("pass", "secret", "code"):
        assert word not in names


def test_add_on_knows_no_connector():
    """No add-on knows `claude`, model names or tokens."""
    for file in Path(mail.__file__).parent.glob("*.py"):
        text = file.read_text(encoding="utf-8").lower()
        for word in ("claude", "sonnet", "opus", "token", "anthropic"):
            assert word not in text, (file.name, word)
