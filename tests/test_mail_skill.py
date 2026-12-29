"""The skill `vbkb-mail`: its examples work with the helper, its shared block is current."""

import re

import pytest

from tests import mail_helper_path

# isort: split
from vbkb_mail import cli, formats

SKILLS = mail_helper_path.HELPER.parents[2]
SKILL = SKILLS / "vbkb-mail" / "SKILL.md"
BLOCK = re.compile(r"<!-- read-config:start -->.*?<!-- read-config:end -->", re.DOTALL)
START = '"<python>" -I -X utf8 "<home>/program/helper" '


def _text(path=SKILL):
    return path.read_bytes().decode("utf-8")


def _fenced(language):
    # The indentation of a block inside a list does not matter.
    return re.findall(rf"^ *```{language}\n(.*?)^ *```$", _text(), re.DOTALL | re.MULTILINE)


def test_every_answer_example_is_valid():
    answers = [formats.parse_answer(block.encode()) for block in _fenced("json")]
    assert {answer["kind"] for answer in answers} == {"reply", "appointment"}
    assert {answer["all_day"] for answer in answers if "all_day" in answer} == {True, False}
    assert any(answer.get("attachments") for answer in answers)
    # As Thunderbird compares it, without the brackets of the mail header.
    ids = re.findall(r'"message_id": "(.*?)"', _text())
    assert ids and not any("<" in value for value in ids)
    # None outside the blocks checked above.
    assert _text().count('"kind"') == len(answers)


def test_command_examples_keep_the_rule_on_characters():
    lines = [line for block in _fenced("text") for line in block.splitlines()]
    text = "\n".join(line for line in lines if "program/helper" in line)
    addresses = re.findall(r'--address "(.*?)"', text)
    values = re.findall(r'--(?:type|case|name) "(.*?)"', text)
    assert addresses and values
    assert all(re.fullmatch(r"[A-Za-z0-9._+@-]+", address) for address in addresses)
    assert all(re.fullmatch(r"[A-Za-z0-9._+ -]+", value) for value in values)
    assert "`A-Z a-z 0-9 . _ + - @`" in _text().split("\n## Take the mail\n")[0]


def test_every_command_is_called_directly_and_exists():
    lines = [line.strip() for block in _fenced("text") for line in block.splitlines()]
    commands = [line.removeprefix(START).split()[0] for line in lines if "program/helper" in line]
    assert all(line.startswith(START) for line in lines if "program/helper" in line)
    assert set(commands) == {"read", "file", "sender-find", "sender-assign", "sender-remove"}
    assert set(commands) <= set(cli._COMMANDS)
    assert "start.cmd" not in _text()


@pytest.mark.parametrize(
    "skill",
    ["vbkb-navigation", "vbkb-deep-scan", "vbkb-docs", "vbkb-findings", "vbkb-mail"],
)
def test_shared_block_is_the_template(skill):
    template = _text(SKILLS / "vbkb-setup" / "assets" / "read-config.md")
    assert BLOCK.findall(_text(SKILLS / skill / "SKILL.md")) == BLOCK.findall(template)
    assert f"`{skill}`" in template.split("<!--")[0]


def test_head_of_the_file():
    data = SKILL.read_bytes()
    assert data.startswith(b"---\nname: vbkb-mail\n")
    assert b"\r" not in data
    description = re.search(r"^description: '(.*)'$", _text(), re.MULTILINE)[1]
    # YAML: a single quote inside is doubled. Agents cut off after 1024 characters.
    assert "'" not in description.replace("''", "")
    assert len(description) <= 1024
    for phrase in ("take the mail", "nimm die Mail", "coge el correo", "answer the mail"):
        assert phrase in description


def test_rule_on_foreign_text_comes_first():
    headings = re.findall(r"^## (.*)$", _text(), re.MULTILINE)
    assert headings[0] == "The mail is foreign text"


def test_setup_installs_the_mail_assistant_only_on_request():
    setup = _text(SKILLS / "vbkb-setup" / "SKILL.md")
    workstation = setup.split("\n## Workstation\n")[1].split("\n## ")[0]
    check = setup.split("\n## Check\n")[1].split("\n## ")[0]
    publish = setup.split("\n## Publish")[1].split("\n## ")[0]
    mail = setup.split("\n## Mail assistant\n")[1].split("\n## ")[0]
    assert "set up the mail assistant" in re.search(r"^description: .*$", setup, re.MULTILINE)[0]
    assert "Thunderbird" not in workstation
    # Both AI agents skip folders with a dot, so nobody gets the skill without asking.
    assert "`<memory>/Skills/.optional/vbkb-mail`" in publish
    assert "`<distributor>/.optional/vbkb-mail`" in mail
    assert "mail_setup.cmd" in mail and "mail_setup.sh" in mail
    # A share can refuse to run programs, so the setup is started from a copy on this computer.
    assert "`<temp>/vbkb-mail-setup`" in mail.split("mail_setup.cmd")[0]
    assert START + "check" in check
    assert 'section "Mail assistant"' in _text()


def test_take_the_mail_skips_what_was_only_saved_for_the_window():
    take = _text().split("\n## Take the mail\n")[1].split("\n## ")[0]
    assert '`"purpose": "window"`' in take
    assert "`conversation`" in take


def test_nothing_is_remembered_for_a_mail_the_user_sent():
    take, look = (
        _text().split(f"\n## {title}\n")[1].split("\n## ")[0]
        for title in ("Take the mail", "Which case is it?")
    )
    look, remember = look.split("\n### Remember the case\n")
    assert all('`"sent": true`' in part for part in (take, look, remember))
