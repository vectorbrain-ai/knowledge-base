"""Tests for the core command `vbkb ai-agent`: which AI agent fills the dossiers.

Stand-in connectors are mounted as `vbkb.addons.ai_<name>` and listed from a folder in
`tmp_path`; input, console and output are passed in. No AI program is started, no network,
never the real memory.
"""

import sys
import types
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from tests.environment import locations as test_locations
from vbkb import addons, cli, domain
from vbkb.base import catalog
from vbkb.config import load, module_directory, write
from vbkb.render import wording

LANGUAGES = ("de", "en", "en_gb", "es")
ALPHA_LABEL = "Alpha agent – any model"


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


class Questions:
    """The own setup questions of a stand-in connector: remembers every call."""

    def __init__(self, result: int = 0) -> None:
        self.calls: list[tuple[object, object]] = []
        self.result = result

    def __call__(self, config, console) -> int:
        self.calls.append((config, console))
        return self.result


def _launch(settings, job):
    raise AssertionError("ai-agent never starts a session")


def _module(connector: domain.AiConnector) -> types.ModuleType:
    module = types.ModuleType(f"vbkb.addons.ai_{connector.name}")
    module.CONNECTOR = connector
    return module


class Broken(types.ModuleType):
    """A connector module whose every attribute raises, as a broken package would."""

    def __getattr__(self, name):
        raise RuntimeError("broken on purpose")


@contextmanager
def _mounted(folder, modules: dict[str, types.ModuleType | None]) -> Iterator[None]:
    """Creates `ai_<name>` folders in `folder` and mounts the modules under their names; a name
    with `None` gets a folder but no module (Python finds none)."""
    before = {}
    for name, module in modules.items():
        (folder / f"ai_{name}").mkdir(parents=True)
        key = f"vbkb.addons.ai_{name}"
        before[key] = sys.modules.get(key)
        if module is not None:
            sys.modules[key] = module
    try:
        yield
    finally:
        for key, module in before.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module


@pytest.fixture
def stand_ins(tmp_path, monkeypatch):
    """Four connector folders: `alpha` (label, no quota, questions), `beta` (no label, quota
    `brake`, questions), `broken` (module raises), `missing` (folder without module)."""
    catalog.use("en")
    folder = tmp_path / "addons"
    monkeypatch.setattr(module_directory, "CONNECTOR_FOLDER", folder)
    # With extra add-on folders still in the search path, leaving them would look at every loaded
    # module, `broken` too.
    monkeypatch.setattr(addons, "__path__", [str(module_directory.OWN_FOLDER)])
    alpha_questions, beta_questions = Questions(), Questions()
    alpha = domain.AiConnector(
        name="alpha",
        launch=_launch,
        questions=alpha_questions,
        wording=catalog.Catalog(
            **{code: {"ai_alpha.agent_label": ALPHA_LABEL} for code in LANGUAGES}
        ),
    )
    beta = domain.AiConnector(name="beta", launch=_launch, quota="brake", questions=beta_questions)
    modules = {
        "alpha": _module(alpha),
        "beta": _module(beta),
        "broken": Broken("vbkb.addons.ai_broken"),
        "missing": None,
    }
    with _mounted(folder, modules):
        yield types.SimpleNamespace(alpha=alpha_questions, beta=beta_questions)


def _config(tmp_path, connector: str, quota: str):
    locations = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"language": "en", "ai": {"connector": connector, "quota": quota}},
        example=False,
    )
    return locations.config


def _run(config, console: Console, *arguments: str, tty: bool = True) -> int:
    return cli.ai_agent(
        ["--config", str(config), *arguments],
        ask=console.ask,
        console=lambda: tty,
        say=console.say,
    )


def _values(config) -> dict:
    return load.load(config).values


def _changes(config) -> list[str]:
    log = config.with_name(write.CHANGE_LOG)
    return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []


# --- The list ---------------------------------------------------------------------------------


def test_the_list_names_every_connector_folder(stand_ins):
    offers = {offer.name: offer for offer in module_directory.connectors()}
    assert sorted(offers) == ["alpha", "beta", "broken", "missing"]
    assert offers["alpha"].connector is not None and offers["alpha"].reason is None
    assert offers["beta"].connector.quota == "brake"
    for name in ("broken", "missing"):
        assert offers[name].connector is None and offers[name].reason


def test_list_of_the_shipped_connectors_holds_claude_with_brake():
    """The real folder: `claude` is choosable and recommends the brake, without own questions."""
    catalog.use("en")
    offers = {offer.name: offer for offer in module_directory.connectors()}
    claude = offers["claude"]
    assert claude.reason is None
    assert claude.connector.quota == "brake"
    assert claude.connector.questions is None


@pytest.mark.parametrize(
    ("language", "label"),
    [
        ("de", "Claude Code – mit Claude-Abo"),
        ("en", "Claude Code – with a Claude subscription"),
        ("en_gb", "Claude Code – with a Claude subscription"),
        ("es", "Claude Code – con suscripción de Claude"),
    ],
)
def test_claude_label_per_language(language, label):
    catalog.use(language)
    try:
        offers = {offer.name: offer for offer in module_directory.connectors()}
        assert cli.agent_label(offers["claude"]) == label
    finally:
        catalog.use("en")


def test_show_lists_labels_reasons_and_the_current_agent(tmp_path, stand_ins):
    config = _config(tmp_path, "alpha", "brake")
    before = config.read_bytes()
    console = Console()
    assert _run(config, console, "--show") == 0
    assert console.asked == []
    said = console.said
    assert ALPHA_LABEL in said
    assert "beta" in said  # no label: the name
    for number, name in ((3, "broken"), (4, "missing")):
        head = wording.text(
            "cli.ai_agent.unavailable", number=number, name=name, reason="\0"
        ).split("\0")[0]
        assert head in said
    assert wording.text("cli.ai_agent.entry", number=1, name="alpha", label=ALPHA_LABEL) in said
    assert "broken on purpose" in said
    assert wording.text("cli.ai_agent.current", name="alpha") in said
    assert config.read_bytes() == before
    assert stand_ins.alpha.calls == [] and stand_ins.beta.calls == []


def test_without_console_like_show(tmp_path, stand_ins):
    config = _config(tmp_path, "alpha", "brake")
    console = Console("beta")
    assert _run(config, console, tty=False) == 0
    assert console.asked == []
    assert _values(config)["ai.connector"] == "alpha"
    assert stand_ins.alpha.calls == []


# --- Asking -----------------------------------------------------------------------------------


def test_suggestion_is_the_set_agent_and_enter_keeps_it(tmp_path, stand_ins):
    config = _config(tmp_path, "alpha", "brake")
    before = config.read_bytes()
    console = Console("")
    assert _run(config, console) == 0
    (prompt,) = console.asked
    assert prompt == f"{wording.text('cli.ai_agent.ask')} [alpha]: "
    assert config.read_bytes() == before
    assert wording.text("cli.ai_agent.unchanged") in console.said
    # The questions of the chosen connector come even without a change.
    assert len(stand_ins.alpha.calls) == 1
    assert stand_ins.alpha.calls[0][0] == config


def test_switch_sets_the_recommended_quota(tmp_path, stand_ins):
    config = _config(tmp_path, "alpha", "")
    console = Console("beta")
    assert _run(config, console) == 0
    values = _values(config)
    assert values["ai.connector"] == "beta"
    assert values["ai.quota"] == "brake"
    changes = _changes(config)
    assert changes and all("vbkb ai-agent" in line for line in changes)
    assert len(stand_ins.beta.calls) == 1 and stand_ins.alpha.calls == []
    config_path, console_handed = stand_ins.beta.calls[0]
    assert config_path == config
    assert console_handed.ask == console.ask and console_handed.say == console.say


def test_switch_to_an_agent_without_quota_leaves_the_quota(tmp_path, stand_ins):
    config = _config(tmp_path, "beta", "brake")
    console = Console("alpha")
    assert _run(config, console) == 0
    values = _values(config)
    assert values["ai.connector"] == "alpha"
    assert values["ai.quota"] == "brake"
    assert len(stand_ins.alpha.calls) == 1


def test_number_of_the_list_chooses(tmp_path, stand_ins):
    config = _config(tmp_path, "alpha", "")
    offers = [offer.name for offer in module_directory.connectors()]
    console = Console(str(offers.index("beta") + 1))
    assert _run(config, console) == 0
    assert _values(config)["ai.connector"] == "beta"


@pytest.mark.parametrize("wrong", ["gamma", "broken", "missing", "99"])
def test_invalid_or_unavailable_asks_again(tmp_path, stand_ins, wrong):
    config = _config(tmp_path, "alpha", "brake")
    console = Console(wrong, "beta")
    assert _run(config, console) == 0
    assert len(console.asked) == 2
    assert wording.text("cli.ai_agent.invalid", names="alpha, beta") in console.said
    assert _values(config)["ai.connector"] == "beta"


def test_end_of_input_keeps_the_set_agent(tmp_path, stand_ins):
    config = _config(tmp_path, "alpha", "brake")

    def ask(prompt: str) -> str:
        raise EOFError

    said: list[str] = []
    assert (
        cli.ai_agent(["--config", str(config)], ask=ask, console=lambda: True, say=said.append) == 0
    )
    assert _values(config)["ai.connector"] == "alpha"


def test_result_of_the_questions_is_passed_on(tmp_path, stand_ins):
    config = _config(tmp_path, "alpha", "brake")
    stand_ins.alpha.result = 1
    assert _run(config, Console("")) == 1


def test_switch_to_claude_sets_the_brake(tmp_path):
    """With the shipped folder: a config without an agent, switch to `claude` sets the brake."""
    catalog.use("en")
    config = _config(tmp_path, "", "")
    console = Console("claude")
    assert _run(config, console) == 0
    values = _values(config)
    assert values["ai.connector"] == "claude" and values["ai.quota"] == "brake"


# --- Nothing written, wrong call --------------------------------------------------------------


def test_config_not_readable_writes_nothing(tmp_path, stand_ins):
    config = tmp_path / "nowhere" / "config.json"
    console = Console("beta")
    assert _run(config, console) == 1
    assert console.asked == []
    assert not config.exists()


def test_writing_fails_nothing_written(tmp_path, stand_ins, monkeypatch):
    config = _config(tmp_path, "alpha", "")

    def refuse(*args, **kwargs):
        raise domain.RunImpossible("disk full")

    monkeypatch.setattr(write, "set_values", refuse)
    console = Console("beta")
    assert _run(config, console) == 1
    assert wording.text("cli.ai_agent.nothing_written", reason="disk full") in console.said
    assert stand_ins.beta.calls == []


def test_wrong_call(tmp_path, stand_ins):
    assert cli.ai_agent(["--unknown"]) == 2


def test_in_the_command_table():
    command = cli.COMMANDS["ai-agent"]
    assert command.target is cli.ai_agent
    assert command.help == "cli.ai_agent.help"
    assert "ai-agent" in module_directory.CORE_COMMAND
