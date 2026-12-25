"""Tests for `vbkb ai-quota` of the quota calculator `quota_brake` (`quota_brake.command`).

Input, console and output are passed in; the config lies in `tmp_path`. No `claude` session,
no network, never the real memory.
"""

import dataclasses

import pytest

from tests.environment import locations as test_locations
from vbkb import cli, domain
from vbkb.addons import quota_brake
from vbkb.addons.quota_brake import command, defaults, wording
from vbkb.base import catalog
from vbkb.config import load, module_directory
from vbkb.render import wording as core_wording

LANGUAGES = ("de", "en", "en_gb", "es")
QUESTIONS = 5
WIDTH = 80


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
        config={"language": "en", "ai": {"connector": "claude", "quota": "brake"}},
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


def _values(config) -> dict:
    directory = module_directory.directory(
        [], "claude", "brake", config.parent, ai_load=module_directory.connector
    )
    return load.load(config, addons=directory.settings).values


def _starts_with_the_warning(console: Console) -> None:
    warning = core_wording.quota_warning()
    assert console.events[: len(warning)] == [("say", line) for line in warning]


def test_the_calculator_brings_the_command():
    (ai_quota,) = quota_brake.CALCULATOR.commands
    assert ai_quota.name == "ai-quota" and ai_quota.help == "quota_brake.cli.ai_quota.help"
    assert ai_quota.function is command.run and ai_quota.wording is wording.CATALOG
    assert ai_quota.addon == "quota_brake"


def test_warning_comes_before_every_question(config):
    console = Console()
    assert _run(config, console) == 0
    _starts_with_the_warning(console)
    first_question = next(i for i, (kind, _) in enumerate(console.events) if kind == "ask")
    assert first_question >= len(core_wording.quota_warning())
    assert len(console.asked) == QUESTIONS


@pytest.mark.parametrize("language", LANGUAGES)
def test_warning_lines_are_at_most_80_columns(config, language):
    catalog.use(language)
    console = Console()
    assert _run(config, console, "--show") == 0
    warning = core_wording.quota_warning()
    assert all(len(line) <= WIDTH for line in warning)
    assert warning[0] == "" and warning[1] == "#" * WIDTH
    _starts_with_the_warning(console)


_INITIAL_FILL = {
    "de": "erstbefüllung",
    "en": "initial fill",
    "en_gb": "initial fill",
    "es": "carga inicial",
}
_LEGACY = {
    "de": "archiv",
    "en": "archived cases",
    "en_gb": "archived cases",
    "es": "casos archivados",
}
_NEW_ALWAYS = {
    "de": ("neues läuft immer", "neue arbeit läuft immer"),
    "en": ("new work always runs",),
    "en_gb": ("new work always runs",),
    "es": ("lo nuevo siempre", "trabajo nuevo siempre"),
}
_LEGACY_KEYS = (
    "quota_brake.command.ask_share_5h",
    "quota_brake.command.ask_share_day",
    "quota_brake.command.ask_week_limit",
    "quota_brake.command.numbers",
    "quota_brake.command.legacy_window",
    "quota_brake.outside_window",
    "quota_brake.outside_window_own",
    "quota_brake.check.silent",
    "quota_brake.week_limit",
    "quota_brake.share_5h",
    "quota_brake.share_day",
    "quota_brake.display.thresholds",
    "quota_brake.display.day_share",
    "quota_brake.display.legacy_runs",
    "quota_brake.display.legacy_stops",
    "quota_brake.display.legacy_stops_until",
)
# The explanations stand on the admin page, which calls them archives ("Archive", "archived cases").
_ARCHIVE_KEYS = (
    "config.quota_brake.legacy_share_5h",
    "config.quota_brake.legacy_share_day",
    "config.quota_brake.legacy_week_limit",
)


@pytest.mark.parametrize("language", LANGUAGES)
def test_brake_texts_name_legacy_and_not_the_initial_fill(language):
    """Only resting cases run as `legacy`: every text on its limits names them, none the initial
    fill (that of an active case runs unbraked), and none says that new work always runs."""
    texts = wording.CATALOG.per_language[language]
    missing = [key for key in _LEGACY_KEYS if _LEGACY[language] not in texts[key].lower()]
    assert missing == []
    assert [key for key in _ARCHIVE_KEYS if "archiv" not in texts[key].lower()] == []
    assert [key for key, text in texts.items() if _INITIAL_FILL[language] in text.lower()] == []
    stale = [
        key for key, text in texts.items() for old in _NEW_ALWAYS[language] if old in text.lower()
    ]
    assert stale == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_numbers_sentence_follows_the_warning_at_most_80_columns(config, language):
    """The sentence on the three numbers is the brake's own text, right after the core warning."""
    catalog.use(language)
    console = Console()
    assert _run(config, console, "--show") == 0
    warning = core_wording.quota_warning()
    said = [line for kind, line in console.events if kind == "say"]
    own = wording.CATALOG.per_language[language]["quota_brake.command.numbers"]
    assert said[: len(warning)] == warning
    words = len(own.split())
    sentence = []
    for line in said[len(warning) :]:
        if len(" ".join(sentence).split()) >= words:
            break
        sentence.append(line)
    assert " ".join(sentence) == own
    assert all(len(line) <= WIDTH for line in sentence)
    assert own not in " ".join(warning)


def test_enter_keeps_every_value_and_writes_nothing(config):
    before = config.read_bytes()
    console = Console()
    assert _run(config, console) == 0
    assert config.read_bytes() == before
    assert "50" in console.asked[0] and "80" in console.asked[2]
    assert "vbkb set quota_brake.legacy_week_limit 100" in console.said


def test_changed_values_stand_in_the_config_afterwards(config):
    console = Console("70", "2,5", "90", "", "7")
    assert _run(config, console) == 0
    values = _values(config)
    assert values[defaults.LEGACY_SHARE_5H] == 70
    assert values[defaults.LEGACY_SHARE_DAY] == 2.5
    assert values[defaults.LEGACY_WEEK_LIMIT] == 90
    assert values["times.quiet_window_start"] == 22
    assert values["times.quiet_window_end"] == 7
    assert "quota_brake.legacy_share_5h = 70" in console.said
    assert "vbkb set quota_brake.legacy_week_limit 100" in console.said


@pytest.mark.parametrize("wrong", ["abc", "150", "-1", "4.5"])
def test_wrong_input_asks_the_same_question_again(config, wrong):
    console = Console(wrong, "60")
    assert _run(config, console) == 0
    assert console.asked[0] == console.asked[1]
    assert wording.text("quota_brake.command.invalid", smallest=0, largest=100) in console.said
    assert _values(config)[defaults.LEGACY_SHARE_5H] == 60


def test_wrong_hour_asks_again(config):
    console = Console("", "", "", "24", "21")
    assert _run(config, console) == 0
    assert console.asked[3] == console.asked[4]
    assert _values(config)["times.quiet_window_start"] == 21


@pytest.mark.parametrize(("arguments", "tty"), [(("--show",), True), ((), False)])
def test_show_and_without_console_ask_nothing_and_write_nothing(config, arguments, tty):
    before = config.read_bytes()
    console = Console("70")
    assert _run(config, console, *arguments, tty=tty) == 0
    assert console.asked == []
    assert config.read_bytes() == before
    _starts_with_the_warning(console)
    assert "50" in console.said and "80" in console.said


def test_show_names_the_legacy_window_only_if_set(tmp_path):
    catalog.use("en")
    for hours, shown in (({}, False), ({"legacy_window_start": 20, "legacy_window_end": 7}, True)):
        config = test_locations.fresh_locations(
            tmp_path / str(shown),
            config={
                "language": "en",
                "ai": {"connector": "claude", "quota": "brake"},
                "times": {"quiet_window_start": 22, "quiet_window_end": 6, **hours},
            },
            example=False,
        ).config
        console = Console()
        assert _run(config, console, "--show") == 0
        line = "- " + wording.text("quota_brake.command.legacy_window", start=20, end=7)
        assert (line in console.said) is shown
        assert wording.text("quota_brake.command.window", start=22, end=6) in console.said


def test_config_without_the_brake_writes_nothing_and_returns_1(tmp_path):
    """Without a connector the calculator is not loaded: its numbers cannot be set there."""
    catalog.use("en")
    config = test_locations.fresh_locations(
        tmp_path, config={"language": "en", "ai": {"connector": ""}}, example=False
    ).config
    before = config.read_bytes()
    console = Console("70")
    assert _run(config, console) == 1
    assert console.asked == []
    assert config.read_bytes() == before
    assert wording.text("quota_brake.command.nothing_written", reason="").rstrip() in console.said


def test_config_with_another_calculator_writes_nothing_and_returns_1(tmp_path, monkeypatch):
    """A connector is set but `ai.quota` names another calculator: nothing written, 1."""
    catalog.use("en")
    other = dataclasses.replace(quota_brake.CALCULATOR, name="other", settings=(), commands=())
    loaded = []

    def load(name):
        loaded.append(name)
        return other if name == "other" else module_directory.calculator(name)

    monkeypatch.setattr(module_directory, "calculator", load)
    config = test_locations.fresh_locations(
        tmp_path,
        config={"language": "en", "ai": {"connector": "claude", "quota": "other"}},
        example=False,
    ).config
    before = config.read_bytes()
    console = Console("70")
    assert _run(config, console) == 1
    assert "other" in loaded
    assert console.asked == []
    assert config.read_bytes() == before
    assert wording.text("quota_brake.command.not_chosen") in console.said


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_reason_names_both_ways_and_the_check(language):
    """The calculator is not chosen or cannot be loaded: the reason points to `vbkb check`."""
    catalog.use(language)
    text = wording.text("quota_brake.command.not_chosen")
    assert "vbkb check" in text and "ai.connector" not in text


def test_error_while_writing_returns_1(config, monkeypatch):
    def broken(*arguments, **named):
        raise domain.RunImpossible("disk full")

    monkeypatch.setattr(command.write, "set_values", broken)
    before = config.read_bytes()
    console = Console("70")
    assert _run(config, console) == 1
    assert config.read_bytes() == before
    assert "disk full" in console.said


def test_unreadable_config_returns_1(tmp_path):
    console = Console()
    assert _run(tmp_path / "missing.json", console) == 1
    assert console.asked == []


def test_argument_error_returns_2(config):
    assert _run(config, Console(), "--gives-not") == 2


def test_runs_through_the_entry_like_an_add_on_command(config, capsys):
    """The entry finds the command of the calculator like one of an add-on; under pytest stdin
    is no console, so it shows only."""
    assert cli.main(["ai-quota", "--config", str(config)]) == 0
    out = capsys.readouterr().out
    assert all(line in out for line in core_wording.quota_warning() if line)


@pytest.mark.parametrize("language", LANGUAGES)
def test_help_comes_from_the_language_file(language, capsys):
    """`vbkb ai-quota --help`: description and option help in the set language."""
    catalog.use(language)
    assert command.run(["--help"]) == 0
    out = "".join(capsys.readouterr().out.split())  # argparse wraps the lines
    texts = wording.CATALOG.per_language[language]
    for key in ("help", "show", "config"):
        assert "".join(texts[f"quota_brake.cli.ai_quota.{key}"].split()) in out
    catalog.use("en")


def test_texts_in_all_four_languages():
    keys = {
        lang: {k for k in wording.CATALOG.keys(lang) if k.startswith("quota_brake.")}
        for lang in LANGUAGES
    }
    assert "quota_brake.cli.ai_quota.help" in keys["en"]
    assert "quota_brake.command.heavy_work" in keys["en"]
    assert all(keys[lang] == keys["en"] for lang in LANGUAGES)
    for lang in LANGUAGES:
        catalog.use(lang)
        assert wording.text("quota_brake.command.heavy_work")
    catalog.use("en")
