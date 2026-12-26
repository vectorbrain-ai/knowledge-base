"""The command line: reading, filing and mail memory for the AI, `check` for the setup."""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import VERSION, filing, mail_store, senders, settings
from .formats import MailError
from .protocol import failure, saved_settings


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise MailError("bad_arguments", reason=message)


def main(arguments: list[str], home: Path) -> int:
    """Prints the result, or the error as JSON on stderr and returns 1."""
    try:
        command, *options = arguments
        if command not in _COMMANDS:
            raise MailError("unknown_command", command=command)
        output = _COMMANDS[command](home, _Parser(prog=command, allow_abbrev=False), options)
    except Exception as error:
        print(json.dumps(failure(error), ensure_ascii=False), file=sys.stderr)
        return 1
    print(output)
    return 0


def _check(home: Path, parser: _Parser, options: list[str]) -> str:
    parser.parse_args(options)
    try:
        state = "missing" if settings.load(home) is None else "saved"
    except MailError:
        state = "unreadable"
    return json.dumps({"version": VERSION, "settings": state})


def _read(home: Path, parser: _Parser, options: list[str]) -> str:
    parser.add_argument("--file", type=Path, required=True)
    return mail_store.read_text(parser.parse_args(options).file)


def _file(home: Path, parser: _Parser, options: list[str]) -> str:
    parser.add_argument("--mail", type=Path, required=True)
    parser.add_argument("--attachment", type=int, help="number, counted from 1")
    parser.add_argument("--to", type=Path, required=True)
    parser.add_argument("--name")
    values = parser.parse_args(options)
    return str(
        filing.file_mail(
            saved_settings(home), values.mail, values.attachment, values.to, values.name
        )
    )


def _sender_find(home: Path, parser: _Parser, options: list[str]) -> str:
    parser.add_argument("--address", required=True)
    values = parser.parse_args(options)
    return _listed(senders.find(home, values.address))


def _sender_assign(home: Path, parser: _Parser, options: list[str]) -> str:
    _add_case(parser)
    parser.add_argument("--name", default="")
    values = parser.parse_args(options)
    entries = senders.assign(
        home, values.address, values.type, values.case, values.name, date.today()
    )
    return _listed(entries)


def _sender_remove(home: Path, parser: _Parser, options: list[str]) -> str:
    _add_case(parser)
    values = parser.parse_args(options)
    return _listed(senders.remove(home, values.address, values.type, values.case))


def _add_case(parser: _Parser) -> None:
    for name in ("--address", "--type", "--case"):
        parser.add_argument(name, required=True)


def _listed(entries: list[dict]) -> str:
    return json.dumps(entries, ensure_ascii=False, indent=2)


_COMMANDS = {
    "check": _check,
    "read": _read,
    "file": _file,
    "sender-find": _sender_find,
    "sender-assign": _sender_assign,
    "sender-remove": _sender_remove,
}
