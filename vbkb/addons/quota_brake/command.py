"""The command `vbkb ai-quota` of the quota calculator `brake`: the three numbers of the brake and
the time window of the heavy work, asked on the console.

Flow:
1. First the warning of the core (`render.wording.quota_warning`): framed, on lines of their
   own, at most 80 columns; right after it the own sentence on what the three numbers do
   (`quota_brake.command.numbers`, also at most 80 columns).
2. One question per value with the currently valid one as default (Enter keeps it): share of
   the 5-hour window, daily share, weekly limit, then when the heavy work should run — start and
   end (full hour, `times.quiet_window_start/end`). A wrong input gets a hint and the same
   question again.
3. Only what changed is written through `config.write.set_values` (reason "vbkb ai-quota"),
   then one line on how to change it later and that it takes effect from the next round.

`--show`, or no console on stdin: warning and valid values only, no question, nothing written.
The legacy window (`times.legacy_window_start/end`) is shown if it has hours of its own; it is not
asked.
Which config: `--config FILE`, otherwise the usual location — the same rule as `vbkb set`; it is
checked together with the keys of the connector, the calculator (`ai.connector`, `ai.quota`)
and the switched-on add-ons, as there. If that config does not use this calculator, its numbers
cannot be set there: nothing written.

Return value 0 done, 1 nothing written (config not readable, not using the brake, or writing
failed), 2 argument error. Input, console check and output are parameters, so tests pass their
own.
"""

import argparse
import dataclasses
import sys
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.quota_brake import defaults, wording
from vbkb.config import load, locations, module_directory, write
from vbkb.render import wording as core_wording

COMMAND = "ai-quota"
HELP = f"{defaults.ADDON}.cli.ai_quota.help"
PREFIX_CLI = f"{defaults.ADDON}.cli.ai_quota."  # help of the options
REASON = "vbkb ai-quota"
QUIET_START = "times.quiet_window_start"
QUIET_END = "times.quiet_window_end"
LEGACY_START = "times.legacy_window_start"
LEGACY_END = "times.legacy_window_end"
PREFIX = f"{defaults.ADDON}.command."
WIDTH = 80  # the lines of the sentence on the numbers, as wide as the core warning


@dataclasses.dataclass(frozen=True)
class Question:
    """One value asked: its key, the key of the question text, whole number or decimal, range."""

    key: str
    text: str
    decimal: bool
    smallest: int
    largest: int


QUESTIONS = (
    Question(defaults.LEGACY_SHARE_5H, PREFIX + "ask_share_5h", False, 0, 100),
    Question(defaults.LEGACY_SHARE_DAY, PREFIX + "ask_share_day", True, 0, 100),
    Question(defaults.LEGACY_WEEK_LIMIT, PREFIX + "ask_week_limit", False, 0, 100),
    Question(QUIET_START, PREFIX + "ask_start", False, 0, 23),
    Question(QUIET_END, PREFIX + "ask_end", False, 0, 23),
)
# Before this question comes the heading "When should the heavy work run?".
HEAVY_WORK_FROM = QUIET_START


def run(
    arguments: list[str],
    *,
    ask: Callable[[str], str] = input,
    console: Callable[[], bool] | None = None,
    say: Callable[[str], Any] = print,
) -> int:
    """`vbkb ai-quota [--show] [--config FILE]` — see the module docstring."""
    reader = argparse.ArgumentParser(
        prog=f"vbkb {COMMAND}",
        description=wording.text(HELP),
    )
    reader.add_argument("--show", action="store_true", help=wording.text(PREFIX_CLI + "show"))
    reader.add_argument("--config", metavar="FILE", help=wording.text(PREFIX_CLI + "config"))
    try:
        values = reader.parse_args(arguments)
    except SystemExit as end:
        return end.code if isinstance(end.code, int) else 2
    config = (
        Path(values.config).absolute() if values.config is not None else locations.config_default()
    )
    try:
        current, addons = _current(config)
    except domain.RunImpossible as error:
        say(wording.text(PREFIX + "nothing_written", reason=str(error)))
        return 1
    if current is None:
        say(wording.text(PREFIX + "nothing_written", reason=wording.text(PREFIX + "not_chosen")))
        return 1
    for line in core_wording.quota_warning():
        say(line)
    for line in textwrap.wrap(
        wording.text(PREFIX + "numbers"), WIDTH, break_on_hyphens=False, break_long_words=False
    ):
        say(line)
    if values.show or not (console or _console)():
        for line in _shown(current):
            say(line)
        return 0
    answers = _questions(current, ask, say)
    changed = {key: value for key, value in answers.items() if value != current[key]}
    if changed:
        try:
            write.set_values(config, changed, REASON, addons=addons)
        except (KeyError, ValueError, domain.RunImpossible) as error:
            reason = error.args[0] if error.args else type(error).__name__
            say(wording.text(PREFIX + "nothing_written", reason=reason))
            return 1
        shown = ", ".join(f"{key} = {_number(value)}" for key, value in changed.items())
        say(wording.text(PREFIX + "written", values=shown))
    else:
        say(wording.text(PREFIX + "unchanged"))
    say(wording.text(PREFIX + "later", example=f"vbkb set {defaults.LEGACY_WEEK_LIMIT} 100"))
    return 0


def _console() -> bool:
    """Whether stdin is a console (`sys.stdin.isatty`, looked up at the call)."""
    return sys.stdin is not None and sys.stdin.isatty()


def _current(
    config: Path,
) -> tuple[dict[str, Any] | None, tuple[domain.AddonSettings, ...]]:
    """The valid values of the config and the keys of the connector, the calculator and the
    switched-on add-ons — read as `vbkb set` does (choice read first, then the config with
    their keys). No values if the config does not use this calculator."""
    upfront = load.load(config).values
    directory = module_directory.directory(
        upfront[module_directory.ENABLED],
        upfront["ai.connector"],
        upfront["ai.quota"],
        Path(upfront["machine.work_dir"]),
    )
    if directory.calculator is None or directory.calculator.name != defaults.NAME:
        return None, directory.settings
    return load.load(config, addons=directory.settings).values, directory.settings


def _shown(current: dict[str, Any]) -> list[str]:
    lines = [
        wording.text(PREFIX + "valid"),
        *(
            f"- {wording.text(q.text)}: {_number(current[q.key])}"
            for q in QUESTIONS
            if q.key not in (QUIET_START, QUIET_END)
        ),
    ]
    lines.append(
        "- " + wording.text(PREFIX + "window", start=current[QUIET_START], end=current[QUIET_END])
    )
    start, end = current[LEGACY_START], current[LEGACY_END]
    if start != end:
        lines.append("- " + wording.text(PREFIX + "legacy_window", start=start, end=end))
    return lines


def _questions(
    current: dict[str, Any], ask: Callable[[str], str], say: Callable[[str], Any]
) -> dict[str, Any]:
    answers = {}
    for question in QUESTIONS:
        if question.key == HEAVY_WORK_FROM:
            say("")
            say(wording.text(PREFIX + "heavy_work"))
        answers[question.key] = _answer(question, current[question.key], ask, say)
    return answers


def _answer(
    question: Question, valid: Any, ask: Callable[[str], str], say: Callable[[str], Any]
) -> Any:
    """The answer to one question; Enter (or the end of the input) keeps the valid value, a wrong
    input gets a hint and the same question again."""
    prompt = f"{wording.text(question.text)} [{_number(valid)}]: "
    while True:
        try:
            text = ask(prompt).strip()
        except EOFError:
            return valid
        if not text:
            return valid
        value = _parse(text, question.decimal)
        if value is not None and question.smallest <= value <= question.largest:
            return value
        say(wording.text(PREFIX + "invalid", smallest=question.smallest, largest=question.largest))


def _parse(text: str, decimal: bool) -> int | float | None:
    """A whole number, or with `decimal` also a decimal (point or comma); otherwise none."""
    try:
        return float(text.replace(",", ".")) if decimal else int(text)
    except ValueError:
        return None


def _number(value: Any) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value)
