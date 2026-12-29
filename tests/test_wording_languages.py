"""Die Sprachdateien: jede Sprache hat dieselben Schlüssel mit denselben Platzhaltern, jeder
Schlüssel im Code steht im Katalog, und die Zeiten stehen je Sprache richtig.

Die Kataloge der Pakete kommen über die Einhängestelle (das Verzeichnis aller Pakete), nicht über
einen Import; ein Paket ohne Katalog (noch nicht umgestellt) fehlt darin."""

import ast
import importlib
import os
import re
import string
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment import private_addons
from vbkb import addons, cli, domain
from vbkb.addons.ai_claude import wording as ai_claude_wording
from vbkb.addons.mail import wording as mail_wording
from vbkb.addons.mobile_upload import wording as mobile_upload_wording
from vbkb.addons.questions import wording as questions_wording
from vbkb.addons.telegram import wording as telegram_wording
from vbkb.base import catalog
from vbkb.config import load, module_directory, registry, settings
from vbkb.render import document_index, side_sheets, wording
from vbkb.tasks import reader

CODE = Path(__file__).resolve().parent.parent / "vbkb"
# Own add-on folder, then the extra folders (`VBKB_ADDON_PATHS`): their add-ons count too.
FOLDERS = private_addons.addon_folders()
# Pakete außerhalb des offenen Pakets mit eigenen deutschen Texten bleiben unberührt.
EXCLUDED = tuple(folder / name for folder in FOLDERS for name in private_addons.NOT_ENGLISH)
CORE = "core"


def _addon_catalogs() -> tuple[dict[str, catalog.Catalog], list[str]]:
    """Paketname → Katalog, wie die Einhängestelle sie mitbringt: alle Pakete eingeschaltet, jeder
    KI-Anschluss über seinen Namen geladen. Dazu die Ladefehler: ein Paket, das nicht lädt, und ein
    Anschluss, der nicht lädt oder keinen Katalog mitbringt, fallen nicht still heraus."""
    prefix = (module_directory.CONNECTOR_PREFIX, module_directory.QUOTA_PREFIX)
    names = sorted(
        p.name
        for folder in FOLDERS
        for p in folder.iterdir()
        if (p / "__init__.py").is_file() and p not in EXCLUDED
    )
    addons = [n for n in names if not n.startswith(prefix)]
    extra = [str(folder) for folder in FOLDERS[1:]] or None
    directory = module_directory.directory(
        addons, "", "", CODE.parent / "work_dir_unused", addon_paths=extra
    )
    errors = [finding.text for finding in directory.findings]
    found = {a.name: a.wording for a in directory.addons if a.wording is not None}
    for name in names:
        if name.startswith(prefix):
            part, reason = module_directory.alone(name)
            if part is None:
                errors.append(f"{name}: does not load ({reason})")
            elif part.wording is None:
                errors.append(f"{name}: brings no catalog")
            else:
                found[name] = part.wording
    return found, errors


ADDON_CATALOGS, LOAD_ERRORS = _addon_catalogs()
CATALOGS = {CORE: wording.CORE, **ADDON_CATALOGS}

FRIDAY_0745 = datetime(2026, 7, 3, 7, 45)
FRIDAY_0900 = datetime(2026, 7, 3, 9, 0)
THURSDAY = datetime(2026, 7, 2, 12, 0)


@pytest.fixture
def addon_path(monkeypatch):
    """The search path of `vbkb.addons` as when the catalogs were loaded: an earlier test that
    read a config without `features.addon_paths` has set it back to the own folder."""
    monkeypatch.setattr(addons, "__path__", [str(folder) for folder in FOLDERS])
    importlib.invalidate_caches()


@pytest.fixture
def english():
    wording.use("en")
    yield
    wording.use("de")


def _fields(template: str) -> frozenset[str]:
    """Die Namen der Platzhalter; `{time.day}` und `{time:%H:%M}` zählen als `time`."""
    names = set()
    for _, name, _, _ in string.Formatter().parse(template):
        if name is not None:
            names.add(name.split(".")[0].split("[")[0])
    return frozenset(names)


@pytest.mark.parametrize("catalog_", CATALOGS.values(), ids=CATALOGS.keys())
def test_same_keys_in_every_language(catalog_):
    """Every language file of a part has the same keys; the languages are those the part brings
    (a package may have more or fewer than the core), at least one."""
    first, *rest = sorted(catalog_.per_language)
    for language in rest:
        assert catalog_.keys(language) == catalog_.keys(first), language


@pytest.mark.parametrize("catalog_", CATALOGS.values(), ids=CATALOGS.keys())
def test_same_placeholders(catalog_):
    first, *rest = sorted(catalog_.per_language)
    for language in rest:
        for key, template in catalog_.per_language[first].items():
            other = catalog_.per_language[language][key]
            assert _fields(template) == _fields(other), (language, key)


# Texts that are the same in Spanish and in English: names, units and words of both languages.
SAME_IN_SPANISH = {
    "Claude Code",
    "General",
    "KB",
    "MB",
    "OK — {config}",
    "Roles",
    "STARTTLS",
    "Series",
    "Series: {count}",
    "Telegram",
    "Telegram: {reason}",
    "Windows: {windows}<br>Linux: {linux}",
    "bytes",
    "opencode",
    "{kb} KB",
}


@pytest.mark.parametrize("catalog_", CATALOGS.values(), ids=CATALOGS.keys())
def test_no_placeholder_translation(catalog_):
    """No Spanish text is still the English one. Texts of placeholders and signs only are the same
    in every language."""
    if not {"en", "es"} <= catalog_.per_language.keys():
        return
    english_texts = catalog_.per_language["en"]
    same = {
        key: text
        for key, text in catalog_.per_language["es"].items()
        if text == english_texts[key]
        and text not in SAME_IN_SPANISH
        and re.search(r"[^\W\d_]", re.sub(r"\{+[^{}]*\}+", "", text))
    }
    assert same == {}


@pytest.mark.parametrize(
    ("language", "old"),
    [
        ("de", r"altbest[aä]nd"),
        ("en", r"\blegacy\b"),
        ("en_gb", r"\blegacy\b"),
        ("es", r"fondo existente|casos en reposo"),
    ],
)
@pytest.mark.parametrize("catalog_", CATALOGS.values(), ids=CATALOGS.keys())
def test_dormant_cases_are_called_archives(catalog_, language, old):
    """One word everywhere, the one of the admin interface: "Archive", "archived cases". The names
    of settings (`ai.legacy_prepare`) stay."""
    texts = catalog_.per_language.get(language, {})
    assert [key for key, text in texts.items() if re.search(old, text, re.IGNORECASE)] == []


def _owner(module: str | None) -> str | None:
    """Wessen Katalog ein Modul der Wortlaute ist: `vbkb.render.wording` der Kern,
    `vbkb.addons.<paket>.wording` das Paket."""
    if module == "vbkb.render.wording":
        return CORE
    parts = (module or "").split(".")
    if len(parts) == 4 and parts[:2] == ["vbkb", "addons"] and parts[3] == "wording":
        return parts[2]
    return None


def _module_parts(path: Path) -> tuple[str, ...]:
    """The dotted parts of the module of `path`; an add-on of an extra folder is `vbkb.addons.*`."""
    if path.is_relative_to(CODE.parent):
        return path.relative_to(CODE.parent).with_suffix("").parts
    folder = next(folder for folder in FOLDERS[1:] if path.is_relative_to(folder))
    return ("vbkb", "addons", *path.relative_to(folder).with_suffix("").parts)


def _code_files() -> list[tuple[Path, Path]]:
    """Every code file with the folder it is named from: the own code, then the add-ons of the
    extra folders."""
    extra = [(folder, p) for folder in FOLDERS[1:] for p in folder.rglob("*.py")]
    return sorted([*((CODE, p) for p in CODE.rglob("*.py")), *extra])


def _catalog_names(path: Path, tree: ast.Module) -> tuple[dict[str, str], dict[str, str]]:
    """Welche Namen hier ein Modul der Wortlaute meinen (`wording.text`) und welche bloß dessen
    `text` — je mit dem Eigner des Katalogs. Im Modul der Wortlaute selbst ist `text` das eigene."""
    modules: dict[str, str] = {}
    bare: dict[str, str] = {}
    module = ".".join(_module_parts(path))
    own = _owner(module.removesuffix(".__init__"))
    if own is not None:
        bare["text"] = own
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        for alias in node.names:
            owner = _owner(f"{node.module}.{alias.name}")
            if owner is not None:
                modules[alias.asname or alias.name] = owner
            owner = _owner(node.module)
            if owner is not None and alias.name == "text":
                bare[alias.asname or alias.name] = owner
    return modules, bare


def _literal_keys(path: Path) -> list[tuple[str, str]]:
    """Je Aufruf von `text` mit einem festen Schlüssel: Eigner des Katalogs und Schlüssel."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules, bare = _catalog_names(path, tree)
    keys = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        first = node.args[0]
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            continue  # f-Strings und Namen werden übersprungen
        func = node.func
        if isinstance(func, ast.Name) and func.id in bare:
            keys.append((bare[func.id], first.value))
        elif (
            isinstance(func, ast.Attribute)
            and func.attr == "text"
            and isinstance(func.value, ast.Name)
            and func.value.id in modules
        ):
            keys.append((modules[func.value.id], first.value))
    return keys


def test_text_keys_in_code_exist():
    """Jeder feste Schlüssel steht im Katalog, den der Aufruf meint: Kern oder eigenes Paket."""
    missing = []
    found: dict[str, int] = {}
    for root, path in _code_files():
        if any(path.is_relative_to(e) for e in EXCLUDED):
            continue
        for owner, key in _literal_keys(path):
            found[owner] = found.get(owner, 0) + 1
            if owner not in CATALOGS or not CATALOGS[owner].has(key):
                missing.append(f"{path.relative_to(root)}: {owner} {key}")
    assert found[CORE] > 50
    assert all(found.get(name) for name in ADDON_CATALOGS)
    assert missing == []


def test_every_addon_loads_and_brings_a_catalog():
    """Ladefehler machen den Test rot, statt dass ein Paket still fehlt."""
    assert LOAD_ERRORS == []
    expected = {"mail", "mobile_upload", "questions", "telegram", "ai_claude", "ai_opencode"}
    assert expected <= set(ADDON_CATALOGS)


def test_addon_catalogs_come_from_the_mount_point():
    """Umgestellte Pakete bringen ihren Katalog an der Einhängestelle mit."""
    assert ADDON_CATALOGS["telegram"] is telegram_wording.CATALOG
    assert ADDON_CATALOGS["ai_claude"] is ai_claude_wording.CATALOG
    assert "mail" in ADDON_CATALOGS
    assert ADDON_CATALOGS["mail"] is mail_wording.CATALOG
    # `test_question_settings` lädt `wording` neu (neues Katalogobjekt, dieselben Texte): darum
    # gleich nach Inhalt, nicht nach Identität.
    assert ADDON_CATALOGS["questions"].per_language == questions_wording.CATALOG.per_language
    assert ADDON_CATALOGS["mobile_upload"].per_language == (
        mobile_upload_wording.CATALOG.per_language
    )


@pytest.mark.parametrize("name", ADDON_CATALOGS)
def test_addon_keys_prefixed(name, addon_path):
    """Also the texts of its page in the admin interface: `admin.<kind>.<name>.`, and the names of
    its own secrets there: `admin.secret.<secret>`."""
    own = re.compile(rf"((config|admin\.\w+)\.)?{name}\.")
    secrets = getattr(importlib.import_module(f"vbkb.addons.{name}"), "SECRETS", {})
    of_secrets = {f"admin.secret.{secret.lower()}" for secret in secrets}
    for language in ADDON_CATALOGS[name].per_language:
        keys = set(ADDON_CATALOGS[name].keys(language)) - of_secrets
        stray = [k for k in keys if not own.match(k)]
        assert stray == [], name


def test_no_key_twice_after_merging():
    seen: dict[str, str] = {}
    twice = []
    for name, catalog_ in CATALOGS.items():
        for key in {k for lang in catalog_.per_language for k in catalog_.keys(lang)}:
            if key in seen:
                twice.append(f"{key}: {seen[key]}, {name}")
            seen[key] = name
    assert twice == []


def test_use_unknown_language_raises():
    with pytest.raises(ValueError):
        wording.use("fr")


def test_catalog_needs_language_codes():
    """A catalog has at least one language, each named by its code (two lowercase letters,
    optionally `_` and two more for a country variant); which ones is up to the part."""
    with pytest.raises(ValueError):
        catalog.Catalog()
    with pytest.raises(ValueError):
        catalog.Catalog(German={"a": "b"})
    with pytest.raises(ValueError):
        catalog.Catalog(en_g={"a": "b"})
    with pytest.raises(ValueError):
        catalog.Catalog(en_GB={"a": "b"})
    assert set(catalog.Catalog(de={"a": "b"}).per_language) == {"de"}
    assert set(catalog.Catalog(en_gb={"a": "b"}).per_language) == {"en_gb"}


def test_missing_key_is_key_error_without_fallback(english):
    probe = catalog.Catalog(de={"nur.de": "x"}, en={})
    with pytest.raises(KeyError):
        probe.text("nur.de")


def test_start_language_is_en():
    assert catalog.languages() == ("de", "en", "en_gb", "es")
    assert wording.languages is catalog.languages
    # conftest stellt `de` ein; die Vorgabe des Moduls prüft ein frischer Prozess
    result = subprocess.run(
        [sys.executable, "-c", "from vbkb.base import catalog; print(catalog.language())"],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "PYTHONPATH": str(CODE.parent)},
    )
    assert result.stdout.strip() == "en"


def test_time_en(english):
    assert wording.language() == "en"
    assert wording.time_text(FRIDAY_0745) == "Friday, 2026-07-03, 07:45"
    assert wording.period_text(FRIDAY_0745, FRIDAY_0900) == "Friday, 2026-07-03, 07:45 – 09:00"
    assert wording.time_of_day(FRIDAY_0745, now=THURSDAY) == "Fri 07:45"
    assert wording.time_of_day(FRIDAY_0745, now=FRIDAY_0900) == "07:45"
    assert wording.date_time(FRIDAY_0745) == "2026-07-03 07:45"
    assert wording.period_text(THURSDAY, FRIDAY_0900) == (
        "Thursday, 2026-07-02, 12:00 – Friday, 2026-07-03, 09:00"
    )


def test_time_de_unchanged():
    wording.use("de")
    assert wording.time_text(FRIDAY_0745) == "Freitag, 3.7., 07:45 Uhr"
    assert wording.period_text(FRIDAY_0745, FRIDAY_0900) == "Freitag, 3.7., 07:45 – 09:00 Uhr"
    assert wording.period_text(THURSDAY, FRIDAY_0900) == (
        "Donnerstag, 2.7., 12:00 – Freitag, 3.7., 09:00 Uhr"
    )
    assert wording.time_of_day(FRIDAY_0745, now=THURSDAY) == "Fr 07:45"
    assert wording.date_time(FRIDAY_0745) == "03.07.2026 07:45"


@pytest.mark.parametrize("language", catalog.languages())
def test_every_mail_renders_in_both_languages(language):
    wording.use(language)
    for trigger in domain.FaultTrigger:
        for mail_type in domain.MailType:
            assert wording.mail_text(
                trigger, "Volume: reason", FRIDAY_0745, mail_type=mail_type, end=FRIDAY_0900
            )
            assert wording.mail_subject("Firm", wording.mail_title(trigger, ""), mail_type)
    text = wording.test_mail_text(
        True,
        [
            (domain.FaultTrigger.PRECHECK, "min", 60),
            (domain.FaultTrigger.HALTED, "h", 72),
            (domain.FaultTrigger.QUOTA, "immediately", None),
            (domain.FaultTrigger.AI_FROM, "disabled", None),
        ],
    )
    assert text.count("\n- ") == 4


def test_language_setting():
    entry = registry.ENTRIES["language"]
    assert entry.selection == catalog.languages()
    assert entry.default == "en"


def test_language_without_config_is_en(tmp_path):
    """Ohne lesbare Anpassung bleibt die Sprache, und ein neuer Prozess beginnt auf `en`."""
    wording.use("de")
    cli._use_language(tmp_path / "missing.json")
    assert wording.language() == "de"
    script = (
        "import sys; from pathlib import Path; from vbkb import cli; "
        "from vbkb.render import wording;"
        "cli._use_language(Path(sys.argv[1])); print(wording.language())"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "missing.json")],
        capture_output=True,
        text=True,
        check=True,
        cwd=CODE.parent,
    )
    assert result.stdout.strip() == "en"


def test_command_start_sets_language(tmp_path):
    location = test_locations.fresh_locations(tmp_path / "locations", config={"language": "en"})
    cli._use_language(location.config)
    assert wording.language() == "en"
    location.config_change({"language": "de"})
    cli._use_language(location.config)
    assert wording.language() == "de"


def test_date_en(english):
    assert wording.date_text(FRIDAY_0745) == "2026-07-03"
    assert wording.text("web.night_run.date", d="03", m="07", y=2026) == "2026-07-03"


def test_date_de_unchanged():
    assert wording.date_text(FRIDAY_0745) == "03.07.2026"
    assert wording.text("web.night_run.date", d="03", m="07", y=2026) == "03.07.2026"


def test_every_language_has_a_name(addon_path):
    """`NAME` stands in every language file of the core (for the job to the AI), in no language
    file of a package."""
    names = {code: file.NAME for code, file in catalog.language_files(catalog.CORE).items()}
    assert names == {"de": "German", "en": "English", "en_gb": "English (UK)", "es": "Spanish"}
    try:
        for language, name in names.items():
            catalog.use(language)
            assert catalog.language_name() == name
    finally:
        catalog.use("de")
    for name in ADDON_CATALOGS:
        for code, file in catalog.language_files(f"vbkb.addons.{name}.texts").items():
            assert not hasattr(file, "NAME"), (name, code)


def _language_dependent() -> dict[str, registry.Entry]:
    """Every setting with a default from the language file: core and shipped add-ons."""
    settings_ = [
        s
        for name in ADDON_CATALOGS
        for s in getattr(importlib.import_module(f"vbkb.addons.{name}"), "SETTINGS", ())
    ]
    entries = registry.entries(settings_)
    return {name: e for name, e in entries.items() if e.language_defaults}


def test_every_language_file_has_every_language_dependent_default(addon_path):
    """Guard: a new language file is complete only with `DEFAULTS` for every marked setting of
    its part (core or add-on), each value valid like a value of the company; no other keys."""
    marked = _language_dependent()
    assert "features.facts.months" in marked
    assert "questions.citation_pattern" in marked
    for package in {e.language_defaults for e in marked.values()}:
        own = {name for name, e in marked.items() if e.language_defaults == package}
        for code, file in catalog.language_files(package).items():
            assert set(file.DEFAULTS) == own, (package, code)
            for name in own:
                check = load.value_check(name, marked[name], file.DEFAULTS[name])
                assert check.error == (), (package, code, name, check.error)


@pytest.mark.parametrize("code", sorted(catalog.language_files(catalog.CORE)))
def test_coupled_language_defaults_fit_together(code):
    """In one language: `without_fingerprint` is the misc caption, the own roles are roles of the
    value list, the year has twelve months."""
    defaults = catalog.language_files(catalog.CORE)[code].DEFAULTS
    assert defaults["features.facts.without_fingerprint"] == [defaults["dossier.misc_caption"]]
    roles = next(v for v in defaults["dossier.value_lists"] if v["name"] == "roles")["values"]
    assert set(defaults["features.facts.own_roles"]) <= set(roles)
    assert len(defaults["features.facts.months"]) == 12


@pytest.mark.parametrize("code", sorted(catalog.language_files(catalog.CORE)))
def test_value_lists_keep_the_list_name_roles(code):
    """The registry refers to the list `roles` by its fixed name; every language
    file must carry exactly one list of that name (only the values depend on the language)."""
    value_lists = catalog.language_files(catalog.CORE)[code].DEFAULTS["dossier.value_lists"]
    assert [v["name"] for v in value_lists].count("roles") == 1, code


# --- Languages as installed ---------------------------------------------------------------------


def _language_package(root: Path, name: str, files: dict[str, str]) -> str:
    """A package `name` under `root` (on the search path) with one module per entry."""
    package = root / name
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    for module, source in files.items():
        (package / f"{module}.py").write_text(source, encoding="utf-8")
    return name


def test_additional_language_file_is_found_without_code_change(tmp_path, monkeypatch):
    """A language file put into a package is a language of its catalog, also a country variant
    (`en_gb`); other modules (no code of two lowercase letters, optionally `_` and two more) are
    not."""
    monkeypatch.syspath_prepend(str(tmp_path))
    name = _language_package(
        tmp_path,
        "probe_language_files",
        {
            "de": 'TEXTS = {"probe.a": "A de"}',
            "en": 'TEXTS = {"probe.a": "A en"}',
            "en_gb": 'TEXTS = {"probe.a": "A en_gb"}',
            "xx": 'TEXTS = {"probe.a": "A xx"}',
            "helper": "TEXTS = {}",
            "x1": "TEXTS = {}",
            "en_gbr": "TEXTS = {}",
        },
    )
    found = catalog.Catalog.of_package(name)
    assert sorted(found.per_language) == ["de", "en", "en_gb", "xx"]
    assert found.per_language["en_gb"] == {"probe.a": "A en_gb"}
    assert found.per_language["xx"] == {"probe.a": "A xx"}


def test_package_without_language_file_is_an_error(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    name = _language_package(tmp_path, "probe_without_language", {"helper": "TEXTS = {}"})
    with pytest.raises(ValueError, match="probe_without_language"):
        catalog.Catalog.of_package(name)


@pytest.fixture
def core_recognized_again():
    """After the test the languages are those of the real core again."""
    yield
    catalog.recognize(catalog.CORE)


def test_languages_of_the_installation_are_the_core_files(
    tmp_path, monkeypatch, core_recognized_again
):
    """The languages are the language files of the core: a new one is usable once its file is
    there and the languages are recognized; `language_name` reads its `NAME`."""
    monkeypatch.syspath_prepend(str(tmp_path))
    name = _language_package(
        tmp_path,
        "probe_core_language",
        {"en": 'NAME = "English"\nTEXTS = {}', "xx": 'NAME = "Examplish"\nTEXTS = {}'},
    )
    assert catalog.recognize(name) == ("en", "xx")
    assert catalog.languages() == ("en", "xx")
    catalog.use("xx")
    assert catalog.language() == "xx"
    assert catalog.language_name() == "Examplish"
    with pytest.raises(ValueError, match="en, xx"):
        catalog.use("de")


def test_languages_are_recognized_once(tmp_path, monkeypatch, core_recognized_again):
    """The languages are fixed once recognized: a language file added later counts only after
    `recognize` — one source for the valid languages (registry selection and `use`)."""
    monkeypatch.syspath_prepend(str(tmp_path))
    name = _language_package(tmp_path, "probe_late_language", {"en": 'NAME = "English"'})
    catalog.recognize(name)
    (tmp_path / name / "xx.py").write_text('NAME = "Examplish"', encoding="utf-8")
    assert catalog.languages() == ("en",)
    with pytest.raises(ValueError, match="'xx'"):
        catalog.use("xx")
    assert catalog.recognize(name) == ("en", "xx")


def test_languages_and_use_without_disk_access(monkeypatch):
    """Pure rules set and read the language: after the first use no folder is read again."""
    catalog.languages()
    accessed: list[str] = []

    def recorded(name):
        original = getattr(os, name)

        def access(*args, **kwargs):
            accessed.append(name)
            return original(*args, **kwargs)

        return access

    with monkeypatch.context() as patch:
        for name in ("scandir", "listdir", "stat", "lstat"):
            patch.setattr(os, name, recorded(name))
        found = catalog.languages()
        catalog.use("en")
        catalog.use("de")
    assert accessed == []
    assert found == registry.ENTRIES["language"].selection
    assert catalog.language() == "de"


def test_language_without_file_is_a_load_error(tmp_path):
    """`language` names a language without a core language file: the config does not load, the
    message names the present ones."""
    location = test_locations.fresh_locations(tmp_path / "locations", config={"language": "xx"})
    with pytest.raises(domain.RunImpossible, match="allowed: de, en"):
        settings.start(location.config)


def test_addon_jobs_english():
    """Die Aufträge der Pakete sind englisch und nennen die Sprache der Antwort per Platzhalter,
    wo die KI Text schreibt (beim Ablegen nennt sie nur einen Ordner)."""
    texts = {
        "questions.JOB": questions_wording.JOB,
        "questions.QUESTION_ATTACHED": questions_wording.QUESTION_ATTACHED,
        "mobile_upload.JOB": mobile_upload_wording.JOB,
        "mobile_upload.WITHOUT_TEXT": mobile_upload_wording.WITHOUT_TEXT,
    }
    for name, text in texts.items():
        assert not re.search("[äöüÄÖÜß]", text), name
        for word in ("Antworte", "Beantworte", "Frage", "Mitarbeiter"):
            assert word not in text, (name, word)
    assert "{language}" in questions_wording.JOB
    assert "{language}" not in mobile_upload_wording.JOB
    for text in (questions_wording.JOB, mobile_upload_wording.JOB):
        assert "record" not in text
        assert "dossier" in text
    try:
        for language, name in (("de", "German"), ("en", "English")):
            catalog.use(language)
            assert questions_wording.language_sentence() == f"Answer in {name}."
    finally:
        catalog.use("de")


def test_ai_job_code_is_english():
    """The job texts of parties, documents and reader are without German date and page forms."""
    for module in ("document_ai", "parties_ai", "reader"):
        source = (CODE / "tasks" / f"{module}.py").read_text(encoding="utf-8")
        assert "%d.%m" not in source, module
        assert "Seite" not in source, module
    assert "===== Page " in (CODE / "tasks" / "reader.py").read_text(encoding="utf-8")
    assert reader.__name__.endswith("reader")


def test_keyword_automatic_is_one_english_constant():
    assert document_index.AUTOMATIC_TAG == "automatic"
    assert side_sheets.document_index is document_index
    for module in ("document_index", "side_sheets"):
        source = (CODE / "render" / f"{module}.py").read_text(encoding="utf-8")
        assert "automatisch" not in source, module


def test_placeholder_text_is_in_the_language_files():
    try:
        for language, word in (("de", "Platzhalter"), ("en", "Placeholder")):
            catalog.use(language)
            text = wording.text("human_task.placeholder")
            assert text.startswith("%%") and text.endswith("%%") and word in text
            assert "[[_Project]]" in text
    finally:
        catalog.use("de")


# Der Platzhalter in `_Folder.md` ist zugleich Erkennungszeichen: das Aufräumen entfernt einen
# Unterordner nur, wenn `_Folder.md` genau diesen Wortlaut trägt. Wer ihn ändert, lässt die
# vorhandenen Platzhalter liegen — darum ist er hier Zeichen für Zeichen festgehalten.
@pytest.mark.parametrize(
    ("language", "expected"),
    [
        (
            "de",
            "%%Platzhalter — Detailanalysen zu Dokumenten aus diesem Unterordner hier ablegen. "
            "Übersicht: [[_Project]].%%",
        ),
        (
            "en",
            "%%Placeholder — put detailed analyses of documents from this subfolder here. "
            "Overview: [[_Project]].%%",
        ),
    ],
)
def test_placeholder_wording_fixed(language, expected):
    assert wording.CORE.per_language[language]["human_task.placeholder"] == expected


# --- Warning of `vbkb ai-quota` (core, one source for every quota calculator) -----------------


@pytest.mark.parametrize("language", ["de", "en", "en_gb", "es"])
def test_quota_warning_fits_80_columns_framed_with_empty_lines(language):
    wording.use(language)
    try:
        lines = wording.quota_warning()
    finally:
        wording.use("de")
    assert all(len(line) <= 80 for line in lines), [line for line in lines if len(line) > 80]
    border = "#" * 80
    assert lines[0] == "" and lines[1] == border
    end = lines.index(border, 2)
    assert end > 2 and lines[end + 1] == ""
    framed = lines[2:end]
    assert all(line.startswith("## ") and line.endswith(" ##") for line in framed)
    assert (
        " ".join(line[3:-3].strip() for line in framed)
        == wording.CORE.per_language[language]["ai_quota.warning"]
    )
    assert len(lines) == end + 2  # nothing after the frame and the empty line: no numbers
    assert "ai_quota.numbers" not in wording.CORE.per_language[language]
