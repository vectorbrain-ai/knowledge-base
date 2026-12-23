"""Tests for `vbkb ai-quota` of the quota calculator `quota_budget` (`quota_budget.command`).

Input, console and output are passed in; the config lies in `tmp_path`. No AI session, no
network, never the real memory.
"""

import pytest

from tests.environment import locations as test_locations
from vbkb.addons import quota_budget
from vbkb.addons.quota_budget import command, defaults, wording
from vbkb.base import catalog
from vbkb.config import load, module_directory, write
from vbkb.render import wording as core_wording

LANGUAGES = ("de", "en", "en_gb", "es")
QUESTIONS = 4


class Console:
    """Answers in order (an empty answer is Enter) and everything that was said and asked."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.events: list[tuple[str, str]] = []

    def ask(self, prompt: str) -> str:
        self.events.append(("ask", prompt))
        return self.answers.pop(0) if self.answers else ""

    def say(self, text: str = "") -> None:
        self.events.append(("say", text))

    @property
    def asked(self) -> list[str]:
        return [text for kind, text in self.events if kind == "ask"]

    @property
    def said(self) -> str:
        return "\n".join(text for kind, text in self.events if kind == "say")


@pytest.fixture
def config(tmp_path):
    catalog.use("en")
    locations = test_locations.fresh_locations(
        tmp_path,
        config={"language": "en", "ai": {"connector": "claude", "quota": "budget"}},
        example=False,
    )
    return locations.config


def _run(config, console: Console, *arguments: str, tty: bool = True) -> int:
    return command.run(
        ["--config", str(config), *arguments],
        ask=console.ask,
        console=lambda: tty,
        say=console.say,
    )


def _addons(config):
    return module_directory.directory(
        [], "claude", "budget", config.parent, ai_load=module_directory.connector
    ).settings


def _values(config) -> dict:
    return load.load(config, addons=_addons(config)).values


def _starts_with_the_warning(console: Console) -> None:
    warning = core_wording.quota_warning()
    assert console.events[: len(warning)] == [("say", line) for line in warning]


def test_the_calculator_brings_the_command():
    (ai_quota,) = quota_budget.CALCULATOR.commands
    assert ai_quota.name == "ai-quota" and ai_quota.help == "quota_budget.cli.ai_quota.help"
    assert ai_quota.function is command.run and ai_quota.wording is wording.CATALOG
    assert ai_quota.addon == "quota_budget"


def test_warning_comes_before_the_questions_day_month_start_end(config):
    console = Console()
    assert _run(config, console) == 0
    _starts_with_the_warning(console)
    assert len(console.asked) == QUESTIONS
    for prompt, key in zip(
        console.asked,
        ("ask_day", "ask_month", "ask_start", "ask_end"),
        strict=True,
    ):
        assert prompt.startswith(wording.text(f"quota_budget.command.{key}"))
    assert wording.text("quota_budget.command.heavy_work") in console.said


def test_enter_keeps_every_value_and_writes_nothing(config):
    before = config.read_bytes()
    console = Console()
    assert _run(config, console) == 0
    assert config.read_bytes() == before
    assert "[2.00]" in console.asked[0] and "[20.00]" in console.asked[1]
    end = _values(config)["times.quiet_window_end"]
    assert "[22]" in console.asked[2] and f"[{end}]" in console.asked[3]
    assert wording.text("quota_budget.command.unchanged") in console.said
    assert "vbkb set quota_budget.day_usd -1" in console.said


def test_only_changed_values_are_written(config):
    console = Console("3,5", "", "", "7")
    assert _run(config, console) == 0
    values = _values(config)
    assert values[defaults.DAY_USD] == 3.5
    assert values[defaults.MONTH_USD] == 20.0
    assert values["times.quiet_window_start"] == 22
    assert values["times.quiet_window_end"] == 7
    said = console.said
    assert "quota_budget.day_usd = 3.50" in said and "times.quiet_window_end = 7" in said
    written = next(line for line in said.splitlines() if line.startswith("Saved:"))
    assert "month_usd" not in written and "quiet_window_start" not in written


def test_zero_spends_nothing(config):
    console = Console("0", "0")
    assert _run(config, console) == 0
    values = _values(config)
    assert values[defaults.DAY_USD] == 0 and values[defaults.MONTH_USD] == 0
    shown = Console()
    assert _run(config, shown, "--show") == 0
    assert shown.said.count("$0.00") == 2
    assert f": {wording.text('quota_budget.no_limit')}" not in shown.said


def test_minus_one_means_unlimited(config):
    console = Console("-1", "-1,0")
    assert _run(config, console) == 0
    values = _values(config)
    assert values[defaults.DAY_USD] == -1 and values[defaults.MONTH_USD] == -1
    assert "quota_budget.day_usd = -1, quota_budget.month_usd = -1" in console.said
    again = Console()
    assert _run(config, again) == 0
    assert again.asked[0].endswith("[-1]: ") and again.asked[1].endswith("[-1]: ")
    assert wording.text("quota_budget.command.unchanged") in again.said
    shown = Console()
    assert _run(config, shown, "--show") == 0
    assert shown.said.count(f": {wording.text('quota_budget.no_limit')}") == 2


@pytest.mark.parametrize("wrong", ["abc", "-0.5", "-2", "1e400x", "inf", "nan"])
def test_wrong_amount_asks_the_same_question_again(config, wrong):
    console = Console(wrong, "4")
    assert _run(config, console) == 0
    assert console.asked[0] == console.asked[1]
    assert wording.text("quota_budget.command.invalid_at_least", smallest=0) in console.said
    assert _values(config)[defaults.DAY_USD] == 4.0


def test_wrong_hour_asks_again(config):
    console = Console("", "", "24", "21")
    assert _run(config, console) == 0
    assert console.asked[2] == console.asked[3]
    assert wording.text("quota_budget.command.invalid", smallest=0, largest=23) in console.said
    assert _values(config)["times.quiet_window_start"] == 21


@pytest.mark.parametrize(("arguments", "tty"), [(("--show",), True), ((), False)])
def test_show_and_without_console_ask_nothing_and_write_nothing(config, arguments, tty):
    before = config.read_bytes()
    console = Console("7")
    assert _run(config, console, *arguments, tty=tty) == 0
    assert console.asked == []
    assert config.read_bytes() == before
    _starts_with_the_warning(console)
    assert "$2.00" in console.said and "$20.00" in console.said
    end = _values(config)["times.quiet_window_end"]
    assert wording.text("quota_budget.command.window", start=22, end=end) in console.said
    assert "vbkb set quota_budget.day_usd -1" in console.said


def test_a_legacy_window_of_its_own_is_shown_but_not_asked(config):
    without = Console()
    assert _run(config, without, "--show") == 0
    line = wording.text("quota_budget.command.legacy_window", start=9, end=17)
    assert line not in without.said
    write.set_values(
        config,
        {"times.legacy_window_start": 9, "times.legacy_window_end": 17},
        "test",
        addons=_addons(config),
    )
    shown = Console()
    assert _run(config, shown, "--show") == 0
    assert line in shown.said
    asked = Console()
    assert _run(config, asked) == 0
    assert len(asked.asked) == QUESTIONS


def test_config_with_the_brake_writes_nothing_and_returns_1(tmp_path):
    catalog.use("en")
    config = test_locations.fresh_locations(
        tmp_path,
        config={"language": "en", "ai": {"connector": "claude", "quota": "brake"}},
        example=False,
    ).config
    before = config.read_bytes()
    console = Console("7")
    assert _run(config, console) == 1
    assert console.asked == []
    assert config.read_bytes() == before
    assert wording.text("quota_budget.command.not_chosen") in console.said


def test_unreadable_config_returns_1(tmp_path):
    console = Console()
    assert _run(tmp_path / "missing.json", console) == 1
    assert console.asked == []


def test_argument_error_returns_2(config):
    assert _run(config, Console(), "--gives-not") == 2


@pytest.mark.parametrize("language", LANGUAGES)
def test_help_comes_from_the_language_file(language, capsys):
    catalog.use(language)
    assert command.run(["--help"]) == 0
    out = "".join(capsys.readouterr().out.split())  # argparse wraps the lines
    texts = wording.CATALOG.per_language[language]
    for key in ("help", "show", "config"):
        assert "".join(texts[f"quota_budget.cli.ai_quota.{key}"].split()) in out
    catalog.use("en")


@pytest.mark.parametrize("language", LANGUAGES)
def test_questions_and_hint_name_both_special_values(language):
    catalog.use(language)
    for key in ("ask_day", "ask_month", "invalid_at_least"):
        text = wording.text(f"quota_budget.command.{key}", smallest=0)
        assert "-1 = " in text and "0 = " in text.replace("-1 = ", "")
        assert f"0 = {wording.text('quota_budget.no_limit')}" not in text.replace("-1 = ", "")
    catalog.use("en")


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_reason_points_to_the_check(language):
    catalog.use(language)
    assert "vbkb check" in wording.text("quota_budget.command.not_chosen")
    catalog.use("en")
