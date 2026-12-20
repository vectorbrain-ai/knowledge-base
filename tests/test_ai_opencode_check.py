"""Tests for `addons.ai_opencode.check`: the check notices of the opencode connector.

Each line of the check once present and once absent, with invented places in `tmp_path`: the
home folder, the folder of the central configuration (Windows `ProgramData`, Linux
`/etc/opencode`) and the registry value (replaced by a function). Never the real `opencode`,
never the real registry or the real home folder.
"""

import contextlib
import json
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons import ai_opencode
from vbkb.addons.ai_opencode import call, check, defaults, wording
from vbkb.base import catalog, processes
from vbkb.config import settings

SEVERITY = domain.Severity
MODEL = "provider-x/model-a"


@pytest.fixture(autouse=True)
def _english():
    catalog.use("en")


def _round(tmp_path: Path, values: dict | None = None):
    program = tmp_path / "bin" / "opencode"
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_text("", encoding="utf-8")
    own = {"program": str(program), "model": MODEL, **(values or {})}
    world = tmp_path / f"world{len(list(tmp_path.glob('world*')))}"  # fresh on every call
    locations = test_locations.fresh_locations(world, config={"ai_opencode": own}, example=False)
    return settings.for_round(
        settings.start(locations.config), addons=ai_opencode.CONNECTOR.settings
    )


def _findings(
    tmp_path: Path,
    values: dict | None = None,
    *,
    environ: dict | None = None,
    registry: str | None = None,
    system: str = "windows",
) -> tuple[domain.CheckFinding, ...]:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return check.notices(
        _round(tmp_path, values),
        environ={"ProgramData": str(tmp_path / "program_data"), **(environ or {})},
        home=home,
        registry=lambda: registry,
        system=system,
        linux_folder=tmp_path / "etc" / "opencode",
    )


def _write(file: Path, content) -> Path:
    file.parent.mkdir(parents=True, exist_ok=True)
    text = content if isinstance(content, str) else json.dumps(content)
    file.write_text(text, encoding="utf-8")
    return file


# --- Interface -------------------------------------------------------------------------------


def test_connector_has_the_check():
    assert ai_opencode.CONNECTOR.check is check.check


def test_check_uses_the_real_places(monkeypatch, tmp_path):
    """`check` passes the environment, the home folder, the registry reader and the system."""
    seen = {}

    def noted(state, **places):
        seen.update(places)
        return ()

    monkeypatch.setattr(check, "notices", noted)
    assert check.check(object()) == ()
    assert seen["registry"] is check.registry_config
    assert seen["home"] == Path.home()
    assert seen["linux_folder"] == check.LINUX_MANAGED
    assert seen["system"] in ("windows", "linux")


def test_all_in_order_is_quiet(tmp_path):
    assert _findings(tmp_path) == ()


# --- Program and model -----------------------------------------------------------------------


def test_program_missing_is_a_fault(tmp_path):
    missing = tmp_path / "nowhere" / "opencode"
    (found,) = _findings(tmp_path, {"program": str(missing)})
    assert found.severity is SEVERITY.FAULT
    assert str(missing) in found.text and defaults.PROGRAM in found.text


def test_no_model_at_all_is_a_fault(tmp_path):
    (found,) = _findings(tmp_path, {"model": ""})
    assert found.severity is SEVERITY.FAULT
    assert found.text == wording.text("ai_opencode.check.no_model_all", setting=defaults.MODEL)
    assert f"vbkb set {defaults.MODEL}" in found.text


def test_no_model_for_one_task_type_is_a_fault(tmp_path):
    """Only some task types have their own model and the one for all is empty."""
    values = {
        "model": "",
        **{kind: {"model": MODEL} for kind in defaults.OWN_SETTING if kind != defaults.INQUIRY},
    }
    (found,) = _findings(tmp_path, values)
    assert found.severity is SEVERITY.FAULT
    assert defaults.INQUIRY in found.text and defaults.UPDATE not in found.text
    assert f"vbkb set {defaults.MODEL}" in found.text


def test_model_per_task_type_alone_is_enough(tmp_path):
    values = {"model": "", **{kind: {"model": MODEL} for kind in defaults.OWN_SETTING}}
    assert _findings(tmp_path, values) == ()


@pytest.mark.parametrize(
    "model", ["opencode/some-model-free", "provider-x/Model-FREE", "provider-y/model-free:2"]
)
def test_free_model_is_a_warning(tmp_path, model):
    (found,) = _findings(tmp_path, {"model": model})
    assert found.severity is SEVERITY.WARNING
    assert model in found.text
    assert wording.text("ai_opencode.free_hint") in found.text


def test_free_model_of_one_task_type_is_named_once(tmp_path):
    free = "opencode/model-b-free"
    values = {"update": {"model": free}, "calibration": {"model": free}}
    (found,) = _findings(tmp_path, values)
    assert found.severity is SEVERITY.WARNING
    assert found.text.count(free) == 1 and MODEL not in found.text


def test_paid_model_with_free_inside_a_word_is_quiet(tmp_path):
    assert _findings(tmp_path, {"model": "provider-x/freeform-model"}) == ()


# --- Central configuration -------------------------------------------------------------------


@pytest.mark.parametrize("name", ["opencode.json", "opencode.jsonc"])
@pytest.mark.parametrize("key", ["permission", "permissions", "agents", "agent"])
def test_central_file_with_rules_is_a_fault(tmp_path, name, key):
    file = _write(tmp_path / "program_data" / "opencode" / name, {key: {"*": "allow"}})
    (found,) = _findings(tmp_path)
    assert found.severity is SEVERITY.FAULT
    assert str(file) in found.text


def test_central_file_without_rules_is_a_warning(tmp_path):
    file = _write(
        tmp_path / "program_data" / "opencode" / "opencode.jsonc",
        '// central\n{"provider": {"x": {}},}\n',
    )
    (found,) = _findings(tmp_path)
    assert found.severity is SEVERITY.WARNING
    assert found.text == wording.text("ai_opencode.check.managed", place=file)


def test_central_file_unreadable_is_a_warning(tmp_path):
    file = _write(tmp_path / "program_data" / "opencode" / "opencode.json", "{not json")
    (found,) = _findings(tmp_path)
    assert found.severity is SEVERITY.WARNING
    assert str(file) in found.text


def test_central_folder_without_file_is_quiet_on_windows(tmp_path):
    (tmp_path / "program_data" / "opencode").mkdir(parents=True)
    assert _findings(tmp_path) == ()


def test_without_program_data_nothing_is_looked_for(tmp_path):
    _write(tmp_path / "program_data" / "opencode" / "opencode.json", {"agents": {}})
    found = check.notices(
        _round(tmp_path),
        environ={},
        home=tmp_path / "home",
        registry=lambda: None,
        system="windows",
        linux_folder=tmp_path / "etc" / "opencode",
    )
    assert found == ()


def test_registry_with_rules_is_a_fault(tmp_path):
    (found,) = _findings(tmp_path, registry=json.dumps({"permission": {"edit": "allow"}}))
    assert found.severity is SEVERITY.FAULT
    assert check.REGISTRY_PLACE in found.text


def test_registry_without_rules_is_a_warning(tmp_path):
    (found,) = _findings(tmp_path, registry='{"autoupdate": false}')
    assert found.severity is SEVERITY.WARNING
    assert found.text == wording.text("ai_opencode.check.managed", place=check.REGISTRY_PLACE)


def test_registry_unreadable_value_is_a_warning(tmp_path):
    (found,) = _findings(tmp_path, registry="not json")
    assert found.severity is SEVERITY.WARNING
    assert check.REGISTRY_PLACE in found.text


class FakeRegistry:
    """Stands in for `winreg`: one value under one key, or nothing (`OSError`)."""

    HKEY_LOCAL_MACHINE = "HKLM"

    def __init__(self, value: str | None) -> None:
        self.value = value
        self.opened: list[tuple[str, str]] = []

    def OpenKey(self, root, key):  # named as in `winreg`
        self.opened.append((root, key))
        if self.value is None:
            raise FileNotFoundError(key)
        return contextlib.nullcontext(key)

    def QueryValueEx(self, key, name):  # named as in `winreg`
        assert name == check.REGISTRY_VALUE
        return self.value, 1


def test_registry_reader(monkeypatch):
    """The registry is read in the foundation (`base.processes`), never in the connector."""
    assert not hasattr(check, "_winreg")
    fake = FakeRegistry('{"agents": {}}')
    monkeypatch.setattr(processes, "_winreg", fake)
    assert check.registry_config() == '{"agents": {}}'
    assert fake.opened == [("HKLM", check.REGISTRY_KEY)]
    monkeypatch.setattr(processes, "_winreg", FakeRegistry(None))
    assert check.registry_config() is None
    monkeypatch.setattr(processes, "_winreg", None)
    assert check.registry_config() is None


def test_registry_is_only_asked_under_windows(tmp_path):
    found = _findings(tmp_path, registry='{"agents": {}}', system="linux")
    assert found == ()


def test_central_folder_under_linux(tmp_path):
    folder = tmp_path / "etc" / "opencode"
    folder.mkdir(parents=True)
    (found,) = _findings(tmp_path, system="linux")
    assert found.severity is SEVERITY.WARNING and str(folder) in found.text
    _write(folder / "opencode.json", {"permissions": {"*": "allow"}})
    (found,) = _findings(tmp_path, system="linux")
    assert found.severity is SEVERITY.FAULT


def test_linux_ignores_program_data(tmp_path):
    _write(tmp_path / "program_data" / "opencode" / "opencode.json", {"agents": {}})
    assert _findings(tmp_path, system="linux") == ()


# --- Environment, file of the user, skills in the home folder ---------------------------------


@pytest.mark.parametrize("name", ["OPENCODE_CONFIG_CONTENT", "OPENCODE_CONFIG_DIR"])
def test_overriding_variable_is_a_warning(tmp_path, name):
    (found,) = _findings(tmp_path, environ={name: "x"})
    assert found.severity is SEVERITY.WARNING
    assert name in found.text


def test_both_variables_in_one_warning(tmp_path):
    environ = {"OPENCODE_CONFIG_CONTENT": "{}", "OPENCODE_CONFIG_DIR": "x"}
    (found,) = _findings(tmp_path, environ=environ)
    assert "OPENCODE_CONFIG_CONTENT" in found.text and "OPENCODE_CONFIG_DIR" in found.text


def test_empty_variable_is_quiet(tmp_path):
    assert _findings(tmp_path, environ={"OPENCODE_CONFIG_CONTENT": ""}) == ()


def test_user_file_unreadable_is_a_warning(tmp_path):
    file = _write(tmp_path / "home" / ".config" / "opencode" / "opencode.json", "{broken")
    (found,) = _findings(tmp_path)
    assert found.severity is SEVERITY.WARNING
    _, reason = call.user_providers({}, tmp_path / "home")
    assert str(file) in reason
    assert found.text == wording.text("ai_opencode.check.user_file_unreadable", reason=reason)


def test_user_file_readable_is_quiet(tmp_path):
    _write(tmp_path / "home" / ".config" / "opencode" / "opencode.json", {"provider": {}})
    assert _findings(tmp_path) == ()


def test_user_file_follows_xdg_config_home(tmp_path):
    _write(tmp_path / "xdg" / "opencode" / "opencode.jsonc", "{broken")
    (found,) = _findings(tmp_path, environ={"XDG_CONFIG_HOME": str(tmp_path / "xdg")})
    assert found.severity is SEVERITY.WARNING


def test_skills_in_agents_folder_is_a_warning(tmp_path):
    folder = tmp_path / "home" / ".agents" / "skills"
    folder.mkdir(parents=True)
    (found,) = _findings(tmp_path)
    assert found.severity is SEVERITY.WARNING
    assert found.text == wording.text("ai_opencode.check.agents_skills", folder=folder)


def test_agents_folder_without_skills_is_quiet(tmp_path):
    (tmp_path / "home" / ".agents").mkdir(parents=True)
    assert _findings(tmp_path) == ()


def test_order_of_the_lines(tmp_path):
    _write(tmp_path / "program_data" / "opencode" / "opencode.json", {"agents": {}})
    _write(tmp_path / "home" / ".config" / "opencode" / "opencode.json", "{broken")
    (tmp_path / "home" / ".agents" / "skills").mkdir(parents=True)
    found = _findings(
        tmp_path,
        {"program": str(tmp_path / "nowhere"), "model": "opencode/model-free"},
        environ={"OPENCODE_CONFIG_DIR": "x"},
    )
    # Program missing, free model, central rules, variable, file of the user, skills.
    assert "opencode/model-free" in found[1].text and "OPENCODE_CONFIG_DIR" in found[3].text
    assert [f.severity for f in found] == [
        SEVERITY.FAULT,
        SEVERITY.WARNING,
        SEVERITY.FAULT,
        SEVERITY.WARNING,
        SEVERITY.WARNING,
        SEVERITY.WARNING,
    ]


# --- Texts -----------------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["de", "en", "en_gb", "es"])
def test_texts_per_language(tmp_path, language):
    catalog.use(language)
    (found,) = _findings(tmp_path, {"model": "opencode/model-free"})
    assert wording.text("ai_opencode.free_hint") in found.text
