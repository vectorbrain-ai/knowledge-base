"""Tests for the setup questions of the opencode connector (`addons.ai_opencode.questions`), which
`vbkb ai-agent` asks after the choice.

Input and output come through a `domain.Console` of the test; the config lies in `tmp_path`.
Never the real `opencode`, no network, never the real memory.
"""

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons import ai_opencode
from vbkb.addons.ai_opencode import defaults, questions, wording
from vbkb.base import catalog
from vbkb.config import load, module_directory, write

LANGUAGES = ("de", "en", "en_gb", "es")
MODEL = "provider-x/model-a"


class Console:
    """Answers in order (an empty answer is Enter, none left is the end of the input) and
    everything that was said and asked."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.events: list[tuple[str, str]] = []

    def ask(self, prompt: str) -> str:
        self.events.append(("ask", prompt))
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)

    def say(self, text: str = "") -> None:
        self.events.append(("say", text))

    @property
    def console(self) -> domain.Console:
        return domain.Console(ask=self.ask, say=self.say)

    @property
    def asked(self) -> list[str]:
        return [text for kind, text in self.events if kind == "ask"]

    @property
    def said(self) -> str:
        return "\n".join(text for kind, text in self.events if kind == "say")


def _config(tmp_path, *, connector="opencode", quota="budget", model: str | None = None):
    catalog.use("en")
    config = {"language": "en", "ai": {"connector": connector, "quota": quota}}
    if model is not None:
        config["ai_opencode"] = {"model": model}
    return test_locations.fresh_locations(tmp_path, config=config, example=False).config


def _values(config) -> dict:
    directory = module_directory.directory([], "opencode", "budget", config.parent)
    return load.load(config, addons=directory.settings).values


def test_connector_brings_its_questions():
    assert ai_opencode.CONNECTOR.questions is questions.questions


def test_hint_comes_before_the_question(tmp_path):
    config = _config(tmp_path)
    console = Console("")
    assert questions.questions(config, console.console) == 0
    first_question = next(i for i, (kind, _) in enumerate(console.events) if kind == "ask")
    before = "\n".join(text for _, text in console.events[:first_question])
    hint = wording.text("ai_opencode.free_hint")
    assert " ".join(before.split()) == " ".join(hint.split())
    assert all(len(text) <= questions.WIDTH for _, text in console.events[:first_question])


def test_input_writes_the_model(tmp_path):
    config = _config(tmp_path)
    console = Console(MODEL)
    assert questions.questions(config, console.console) == 0
    assert _values(config)[defaults.MODEL] == MODEL
    assert len(console.asked) == 1
    assert wording.text("ai_opencode.questions.written", values=f"{defaults.MODEL} = {MODEL}") in (
        console.said
    )


def test_enter_keeps_the_set_model(tmp_path):
    config = _config(tmp_path, model=MODEL)
    before = config.read_bytes()
    console = Console("")
    assert questions.questions(config, console.console) == 0
    assert config.read_bytes() == before
    assert console.asked[0].endswith(f"[{MODEL}]: ")
    assert wording.text("ai_opencode.questions.unchanged") in console.said


def test_end_of_input_keeps_the_set_model(tmp_path):
    config = _config(tmp_path, model=MODEL)
    before = config.read_bytes()
    assert questions.questions(config, Console().console) == 0
    assert config.read_bytes() == before


def test_leaving_it_empty_is_allowed(tmp_path):
    config = _config(tmp_path)
    console = Console("")
    assert questions.questions(config, console.console) == 0
    assert _values(config)[defaults.MODEL] == ""
    assert console.asked[0].endswith("[]: ")
    assert wording.text("ai_opencode.questions.invalid") not in console.said


@pytest.mark.parametrize("wrong", ["model-a", "provider-x/", "/model-a", "provider x/model a"])
def test_wrong_input_asks_again(tmp_path, wrong):
    config = _config(tmp_path)
    console = Console(wrong, MODEL)
    assert questions.questions(config, console.console) == 0
    assert len(console.asked) == 2 and console.asked[0] == console.asked[1]
    assert wording.text("ai_opencode.questions.invalid") in console.said
    assert _values(config)[defaults.MODEL] == MODEL


def test_reason_of_the_change(tmp_path):
    config = _config(tmp_path)
    assert questions.questions(config, Console(MODEL).console) == 0
    log = config.with_name(write.CHANGE_LOG).read_text(encoding="utf-8")
    (line,) = [entry for entry in log.splitlines() if defaults.MODEL in entry]
    assert line.endswith("\tvbkb ai-agent")


def test_input_is_trimmed(tmp_path):
    config = _config(tmp_path)
    assert questions.questions(config, Console(f"  {MODEL}  ").console) == 0
    assert _values(config)[defaults.MODEL] == MODEL


def test_other_connector_writes_nothing(tmp_path):
    config = _config(tmp_path, connector="claude", quota="brake")
    before = config.read_bytes()
    console = Console(MODEL)
    assert questions.questions(config, console.console) == 1
    assert config.read_bytes() == before
    assert console.asked == []
    assert wording.text("ai_opencode.questions.not_chosen") in console.said


def test_unreadable_config_writes_nothing(tmp_path):
    config = tmp_path / "missing.json"
    console = Console(MODEL)
    assert questions.questions(config, console.console) == 1
    assert console.asked == []
    assert not config.exists()


def test_later_line_names_the_setting(tmp_path):
    config = _config(tmp_path)
    console = Console("")
    questions.questions(config, console.console)
    assert f"vbkb set {defaults.MODEL}" in console.events[-1][1]


@pytest.mark.parametrize("language", LANGUAGES)
def test_texts_in_every_language(tmp_path, language):
    config = _config(tmp_path)
    catalog.use(language)
    console = Console("x", MODEL)
    assert questions.questions(config, console.console) == 0
    for key in ("free_hint", "questions.ask", "questions.invalid"):
        assert wording.text(f"ai_opencode.{key}").split()[0] in console.said + console.asked[0]


@pytest.mark.parametrize(
    ("language", "label"),
    [
        ("de", "opencode – beliebiges Modell: API-Schlüssel, lokal oder gratis"),
        ("en", "opencode – any model: API key, local or free"),
        ("en_gb", "opencode – any model: API key, local or free"),
        ("es", "opencode – cualquier modelo: clave de API, local o gratis"),
    ],
)
def test_agent_label_per_language(language, label):
    catalog.use(language)
    assert wording.text("ai_opencode.agent_label") == label
