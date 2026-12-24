"""Neutral test connector `example` on top of the core: stands for every AI connector.

It always says yes, or says no as specified (optionally until a time), answers from a given
value or with a given error type, supplies a fixed display and, when checked, reports nothing,
a warning or a fault as specified. It remembers every launch in its own table in the ledger
(like a connector its consumption); its answer is a key in the config. The core does not know
it by name: it is passed in, or a test mounts it as `vbkb.addons.ai_example`.
"""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from vbkb import domain
from vbkb.storage import ledger

NAME = "example"
ADDON = "ai_example"
MODULE = f"vbkb.addons.{ADDON}"
DISPLAY = "Beispiel-Anschluss: bereit"
REASON_NO = "Beispiel-Anschluss sagt nein"
ANSWER_KEY = f"{ADDON}.answer"
ANSWER_DEFAULT = "Antwort des Beispiel-Anschlusses"
NOTICE_TEXT = {
    domain.Severity.HINT: "Beispiel-Anschluss: nur ein Hinweis",
    domain.Severity.WARNING: "Beispiel-Anschluss: läuft bald nicht mehr",
    domain.Severity.FAULT: "Beispiel-Anschluss: läuft nicht",
}

CALLS = domain.AddonTable(
    name=f"{ADDON}_call", addon=ADDON, columns=("task_type", "size_kb", "result")
)
SETTINGS = (
    domain.AddonSettings(
        key=ANSWER_KEY,
        type="text",
        default=ANSWER_DEFAULT,
        explanation="Antworttext des Beispiel-Anschlusses auf jeden Auftrag.",
    ),
    domain.AddonSettings(
        key=f"{ADDON}.attempts",
        type="figure",
        default=1,
        explanation="Zahl ohne Bedeutung, an der Grenzen geprüft werden.",
        smallest=1,
        largest=9,
    ),
)


def connector(
    *,
    no: bool = False,
    until: datetime | None = None,
    reason: str = REASON_NO,
    answer: str | None = None,
    error_type: domain.AiErrorType | None = None,
    notice: domain.Severity | None = None,
) -> domain.AiConnector:
    """The connector as specified: `no` (optionally `until`) for a refusal; `answer` instead of
    the value from the config; `error_type` makes every launch fail with that type;
    `notice`: `check` reports exactly one check notice of this severity, otherwise none."""

    def may_launch(
        settings, category: domain.AiCategory, size: int, task_type: str | None
    ) -> domain.AiRelease:
        if no:
            return domain.AiRelease(allowed=False, until=until, reason=reason)
        return domain.AiRelease(allowed=True)

    def launch(settings, job: domain.AiJob) -> domain.AiAnswer:
        if error_type is not None:
            result = domain.AiAnswer(error_type=error_type, reason=f"preset: {error_type}")
        else:
            text = answer if answer is not None else settings.value(ANSWER_KEY)
            result = domain.AiAnswer(text=text)
        book = ledger.open_ledger(settings.start.log_folder, tables=[CALLS])
        ledger.addon_line_enter(
            book,
            CALLS,
            {
                "task_type": job.task_type,
                "size_kb": str(len(job.text.encode("utf-8")) // 1024),
                "result": str(error_type or "ok"),
            },
        )
        return result

    def display(settings) -> str:
        return DISPLAY

    def check(settings) -> list[domain.CheckFinding]:
        if notice is None:
            return []
        return [domain.CheckFinding(text=NOTICE_TEXT[notice], severity=notice)]

    return domain.AiConnector(
        name=NAME,
        may_launch=may_launch,
        launch=launch,
        display=display,
        check=check,
        tables=(CALLS,),
        settings=SETTINGS,
    )


CONNECTOR = connector()


_ITSELF = object()


@contextmanager
def mounted(module: object = _ITSELF) -> Iterator[None]:
    """Mounts this module (or another one; `None` blocks the name for Python) for the duration
    as `vbkb.addons.ai_example`, as if it were a bundled connector under `vbkb\\addons\\`."""
    present = MODULE in sys.modules
    beforehand = sys.modules.get(MODULE)
    sys.modules[MODULE] = sys.modules[__name__] if module is _ITSELF else module
    try:
        yield
    finally:
        if present:
            sys.modules[MODULE] = beforehand
        else:
            del sys.modules[MODULE]
