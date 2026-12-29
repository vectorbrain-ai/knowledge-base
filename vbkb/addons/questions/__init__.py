"""Answering questions from the road — the part common to the channels, as an add-on on
top of the core.

It is switched on only through `features.addons`; off means not loaded. On its own it does
nothing: the channel add-ons (`mail`, `telegram`) name it in their `NEED` and run their
watcher. At the extension point it therefore brings only:

- `SETTINGS`: all keys under `questions.` — job for the AI, answer time,
  deadline of a stuck message, the fixed answer texts `texts.*`, the citation pattern and the
  sending of originals (`send.*`);
- `TABLES`: `questions_dispatch`, one row per sent file (channel, identifier, path,
  checksum, time) — log of the dispatch and count for the daily upper limit;
- `WORDING`: the catalog of the display texts (`wording.CATALOG`, keys `questions.…`);
- `check`: what `vbkb check` reports — a citation pattern that cannot be translated, and a job
  that still names a form of the answer (the program appends that itself).
  It has no secrets; those of the channels are checked by the channel add-ons;
- `ADMIN_PAGE`: its page in the admin interface, with what counts for all channels.

No add-on type, no service. Loading and `check` have no side effects: the
module directory loads the add-on several times per round. Texts are in `wording`.
"""

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.questions import wording

ADDON = "questions"

JOB = "questions.job"
ANSWER_TIME = "questions.answer_time_s"
DEADLINE_AI = "questions.deadline_ai_min"
DEADLINE = "questions.deadline_blockade_min"
DEADLINE_DRIVE = "questions.deadline_drive_min"
TIMEOUT = "questions.texts.timeout"
NOT_ANSWERABLE = "questions.texts.not_answerable"
# Fixed text (no setting) when the file store is not reachable past its deadline.
DRIVE_UNAVAILABLE = "questions.texts.drive_unavailable"
# Fixed texts (no setting) when the files of a message were not filed: drive or AI.
DRIVE_NOT_FILED = "questions.texts.drive_not_filed"
AI_NOT_FILED = "questions.texts.ai_not_filed"
TOO_LONG = "questions.texts.too_long"
NOTHING_UNDERSTOOD = "questions.texts.nothing_understood"
NOT_RETRIEVABLE = "questions.texts.not_retrievable"
UNDERSTOOD = "questions.texts.understood"
FORWARDING_NOT_STORE = "questions.texts.forwarding_not_store"
CITATION_PATTERN = "questions.citation_pattern"
SEND = "questions.send.enabled"
SEND_PER_DAY = "questions.send.per_day"
SELECTION_MIN = "questions.send.selection_min"

DISPATCH = domain.AddonTable(
    name=f"{ADDON}_dispatch",
    addon=ADDON,
    columns=("channel", "identifier", "path", "checksum", "time"),
)
TABLES = (DISPATCH,)
WORDING = wording.CATALOG


def _setting(key: str, kind: str, default: Any, **further: Any):
    return domain.AddonSettings(key=key, type=kind, default=default, **further)


SETTINGS = (
    _setting(JOB, "text", wording.JOB),
    _setting(ANSWER_TIME, "figure", 180, smallest=1),
    _setting(DEADLINE_AI, "figure", 5, smallest=1),
    _setting(DEADLINE_DRIVE, "figure", 5, smallest=1),
    _setting(DEADLINE, "figure", 60, smallest=1),
    # Empty = the text of the configured language (`setting_text`).
    _setting(TIMEOUT, "text", ""),
    _setting(NOT_ANSWERABLE, "text", ""),
    _setting(TOO_LONG, "text", ""),
    _setting(NOTHING_UNDERSTOOD, "text", ""),
    _setting(NOT_RETRIEVABLE, "text", ""),
    _setting(UNDERSTOOD, "text", ""),
    _setting(FORWARDING_NOT_STORE, "text", ""),
    # Default from `DEFAULTS` of the language file (`texts/<code>.py`).
    _setting(CITATION_PATTERN, "list", None, language_defaults=f"{__name__}.texts"),
    _setting(SEND, "switch", True),
    _setting(SEND_PER_DAY, "figure", 20, smallest=0),
    _setting(SELECTION_MIN, "figure", 30, smallest=1),
)


def _field(key: str, *, advanced: bool = False) -> domain.AdminField:
    return domain.AdminField(key=key, advanced=advanced)


ADMIN_PAGE = domain.AdminPage(
    name=ADDON,
    group="on_the_road",
    order=10,
    sections=(
        domain.AdminSection(
            name="answers",
            fields=(_field(ANSWER_TIME), _field(SEND), _field(SEND_PER_DAY), _field(SELECTION_MIN)),
        ),
        domain.AdminSection(
            name="unreachable",
            fields=(_field(DEADLINE_AI), _field(DEADLINE_DRIVE), _field(DEADLINE)),
        ),
        domain.AdminSection(
            name="texts",
            fields=(
                _field(TIMEOUT),
                _field(NOT_ANSWERABLE),
                _field(TOO_LONG),
                _field(NOTHING_UNDERSTOOD),
                _field(NOT_RETRIEVABLE),
                _field(UNDERSTOOD),
                _field(FORWARDING_NOT_STORE),
            ),
        ),
        domain.AdminSection(
            name="technical",
            fields=(_field(JOB, advanced=True), _field(CITATION_PATTERN, advanced=True)),
            advanced=True,
        ),
    ),
)


# --- Texts with empty default -----------------------------------------------------------------


def setting_text(round_: Any, key: str) -> str:
    """The value of a text setting (`questions.texts.*`); empty = the text of the configured
    language under the same key, verbatim — placeholders are filled by whoever uses it."""
    return round_.value(key) or wording.template(key)


# --- Check ------------------------------------------------------------------------------------

# What only a job from before still names: the form of the answer was part of the setting then.
_OLD_FORM = re.compile(r'json|"files"', re.I)


def invalid_pattern(pattern: Iterable[str]) -> list[tuple[int, str, str]]:
    """The expressions of the citation pattern that cannot be translated: each a position,
    expression and reason. The same rule for `check` and the watcher."""
    invalid = []
    for place, expression in enumerate(pattern):
        try:
            re.compile(expression)
        except re.error as reason:
            invalid.append((place, expression, str(reason)))
    return invalid


def check(round_: Any, secrets_file: Path | None) -> list[domain.CheckFinding]:
    """The messages of `questions` for `vbkb check`: one fault per invalid expression of the
    citation pattern, a warning if `questions.job` still names a form of the answer. Only reads; it
    does not need `secrets_file` (no secrets of its own)."""
    findings = [
        domain.CheckFinding(
            text=wording.text(
                "questions.pattern_invalid",
                setting=CITATION_PATTERN,
                place=place,
                expression=expression,
                reason=reason,
            ),
            severity=domain.Severity.FAULT,
        )
        for place, expression, reason in invalid_pattern(round_.value(CITATION_PATTERN))
    ]
    if _OLD_FORM.search(round_.value(JOB)):
        findings.append(
            domain.CheckFinding(
                text=wording.text("questions.job_with_form", setting=JOB),
                severity=domain.Severity.WARNING,
            )
        )
    return findings
