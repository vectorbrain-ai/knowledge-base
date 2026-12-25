"""The mail memory: which cases a sender's mails belong to."""

import json
import re
from datetime import date
from pathlib import Path

from .formats import MailError, has_surrogate
from .settings import write_json

_FILE = "senders.json"
_KEYS = ("type", "case", "name", "confirmed")
# `Anna <anna@example.com>` or the bare address. In the name `<` counts only inside quotes, so a
# list of addresses does not match.
_ADDRESS = re.compile(
    r"""((?:"(?:[^"\\]|\\.)*+"|[^<>])*+)<([^\s<>@]+@[^\s<>@]+)>|([^\s<>@,;]+@[^\s<>@,;]+)""",
    re.DOTALL,
)
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*+"', re.DOTALL)
# `ben@example.com, Anna <anna@example.com>`
_ADDRESS_BEFORE = re.compile(r"@[^\s<>@,;]+\s*[,;]")


def find(home: Path, address: str) -> list[dict]:
    """The cases of this sender, newest first."""
    address = _bare(address)
    return _newest_first(_load(home).get(address, []))


def assign(
    home: Path, address: str, case_type: str, case: str, name: str, today: date
) -> list[dict]:
    """Remembers the case or renews its date. An empty `name` keeps the known one."""
    address = _bare(address)
    _check(type=case_type, case=case, name=name)
    senders = _load(home)
    entry = {"type": case_type, "case": case, "name": name, "confirmed": today.isoformat()}
    others = []
    for known in senders.get(address, []):
        if _is_case(known, case_type, case):
            entry["name"] = name or known["name"]
        else:
            others.append(known)
    senders[address] = _newest_first([entry, *others])
    home.mkdir(parents=True, exist_ok=True)
    write_json(home / _FILE, senders)
    return senders[address]


def remove(home: Path, address: str, case_type: str, case: str) -> list[dict]:
    address = _bare(address)
    _check(type=case_type, case=case)
    senders = _load(home)
    known = senders.pop(address, [])
    left = _newest_first([entry for entry in known if not _is_case(entry, case_type, case)])
    if len(left) < len(known):
        if left:
            senders[address] = left
        write_json(home / _FILE, senders)
    return left


def _bare(address: str) -> str:
    match = _ADDRESS.fullmatch(address.strip())
    if (
        not match
        or has_surrogate(address)
        or _ADDRESS_BEFORE.search(_QUOTED.sub("", match[1] or ""))
    ):
        raise MailError("bad_address")
    return (match[2] or match[3]).lower()


def _check(**values: str) -> None:
    for field, value in values.items():
        if has_surrogate(value) or (field != "name" and not value.strip()):
            raise MailError("bad_value", field=field)


def _is_case(entry: dict, case_type: str, case: str) -> bool:
    return entry["type"] == case_type and entry["case"] == case


def _newest_first(entries: list[dict]) -> list[dict]:
    return sorted(entries, key=lambda entry: entry["confirmed"], reverse=True)


def _load(home: Path) -> dict[str, list[dict]]:
    try:
        # `utf-8-sig`: an editor may have saved the file with a BOM.
        senders = json.loads((home / _FILE).read_bytes().decode("utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        raise MailError("senders_unreadable") from None
    if not _is_valid(senders):
        raise MailError("senders_unreadable")
    return senders


def _is_valid(senders: object) -> bool:
    return isinstance(senders, dict) and all(
        isinstance(entries, list)
        and all(
            isinstance(entry, dict) and all(isinstance(entry.get(key), str) for key in _KEYS)
            for entry in entries
        )
        for entries in senders.values()
    )
