"""Latches of the questions from the road: who may ask and what remains of a message as question.

Pure rules, everything is passed in:

- **List of authorized persons** (latch b): per entry `identifier` and `name`, as the config
  keeps them under `<channel>.whitelist`. The normalized identifier is compared — without
  surrounding whitespace, case-insensitive. An empty identifier is never authorized, an empty
  list lets nobody through.
- **Secret code** (latch c, only where the channel demands it — mail yes, Telegram no): it
  must stand in the text exactly so, even in the middle of a word; the whole text including
  the quote is searched, the channel does not pass the subject. If none is set, nobody is
  authorized.
- **Cutting out the question:** from the first line that an expression of the citation
  pattern hits, the rest is quote (each expression applies to **one** line); then the code
  is removed and all whitespace becomes single spaces. Empty means: settled silently — the
  watcher decides that.

An invalid expression in the pattern fails here with `re.error`; the watcher checks the
pattern beforehand (`questions.invalid_pattern`). Whoever is not authorized gets no answer
and no message — the rule only says no.
"""

import re
from collections.abc import Iterable, Mapping
from email.utils import parseaddr
from typing import Any


def identifier(raw: str) -> str:
    """The identifier as compared and sent: without surrounding whitespace, lowercase."""
    return raw.strip().lower()


def sender(field: str) -> str:
    """The address from a sender field of a mail, without display name, normalized.

    "Kurt Chef <Chef@Beispiel.TEST>" → "chef@beispiel.test"; empty stays empty."""
    return identifier(parseaddr(field)[1])


def identifiers(items: Iterable[Mapping[str, Any]]) -> frozenset[str]:
    """The normalized identifiers of the list of authorized persons, without empty ones."""
    return frozenset(k for k in (identifier(e["identifier"]) for e in items) if k)


def on_list(raw: str, items: Iterable[Mapping[str, Any]]) -> bool:
    """Is the identifier (normalized, not empty) on the list?"""
    search = identifier(raw)
    return bool(search) and search in identifiers(items)


def authorized(
    raw: str,
    items: Iterable[Mapping[str, Any]],
    *,
    with_code: bool,
    text: str = "",
    secret_code: str = "",
) -> bool:
    """May this sender ask? They are on the list and — if the channel demands the code — the
    configured secret code stands in the text exactly so."""
    if not on_list(raw, items):
        return False
    if not with_code:
        return True
    return bool(secret_code) and secret_code in text


def question(text: str, citation_pattern: Iterable[str], secret_code: str = "") -> str:
    """The question from the text: quote cut off from the first hit, code removed, whitespace
    collapsed. Empty pattern: cut nothing."""
    expression = [re.compile(m) for m in citation_pattern]
    lines = []
    for line in text.splitlines():
        if any(a.search(line) for a in expression):
            break
        lines.append(line)
    remainder = "\n".join(lines)
    if secret_code:
        remainder = remainder.replace(secret_code, "")
    return " ".join(remainder.split())
