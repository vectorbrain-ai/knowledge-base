"""Tests of the files the browser gets (`cli/admin/static`), read as text: nothing that turns text
into HTML, no address outside, every text of the interface in every language, and the lists
that `app.js` repeats from the program.

How the page behaves is checked in a browser, not here.
"""

import ast
import importlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from vbkb.base import catalog
from vbkb.cli import admin
from vbkb.cli.admin import logic, overview, pages
from vbkb.config import backup, page_shape, registry, secret_store
from vbkb.flows import run
from vbkb.render import web_pages, wording
from vbkb.rules import refill_order, time_rule
from vbkb.tasks import task_list

FOLDER = Path(admin.__file__).parent / "static"
SCRIPTS = ("app.js", "editor.js")
UI_KEY = re.compile(r"admin\.ui\.\w[\w.]*")
# A key put together from parts: it could not be compared here
COMPOSED = re.compile(r"""admin\.ui\.[\w.]*(?:\$\{|["'`]\s*\+)""")


def _file(name):
    return (FOLDER / name).read_text(encoding="utf-8")


def _scripts():
    return "\n".join(_file(name) for name in SCRIPTS)


def _block(name):
    """What stands between the brackets of a constant in `app.js`."""
    pattern = rf"^const {name} = (?:new Set\()?[\[{{](.*?)^[\]}}]"
    found = re.search(pattern, _file("app.js"), re.M | re.S)
    assert found, name
    return found[1]


# What fetches from outside, runs a text as script or sets a handler or a style by its name.
FOREIGN = re.compile(
    r"""https?://|["'`(=]\s*//\w|\burl\(|@import|javascript:"""
    r"""|setAttribute\(\s*["'`](?:on|style)|\.on[a-z]+\s*=[^=]"""
    # The same as an attribute of `h(...)`; `on: {...}` and words such as `once` are none.
    r"""|[{,]\s*["'`]?(?:on(?!(?:ce|e|ly)\b)[a-z]+|style)["'`]?\s*[,:}]"""
)
# `element["inner" + "HTML"]` would get past the search for the words.
COMPOSED_NAME = re.compile(r"""\[\s*["'`][^\]\n]*["'`]\s*\+|\+\s*["'`]\w*["'`]\s*\]""")


@pytest.mark.parametrize(
    "line",
    [
        'fetch("//x.y/z")',
        '<link href="//x.y/z.css">',
        '@import "a.css";',
        "background: url(//x.y/z.png)",
        'e.setAttribute("onclick", text)',
        'e.setAttribute("style", text)',
        "e.onclick = text",
        'h("p", { onclick: text })',
        'h("p", { class: "a", "style": text })',
        'h("p", {\n  onclick,\n})',
        '<a href="javascript:x()">',
    ],
)
def test_search_finds_what_comes_from_outside(line):
    assert FOREIGN.search(line)


@pytest.mark.parametrize("line", ['h("p", { on: { click } })', 'h("p", { once: 1, styles: 2 })'])
def test_search_leaves_other_attributes(line):
    assert not FOREIGN.search(line)


def test_search_finds_a_composed_name():
    assert COMPOSED_NAME.search('e["inner" + "HTML"] = text')
    assert not COMPOSED_NAME.search('texts[key] = ["a", "b"]')


def _ui_texts(language):
    texts = wording.CORE.per_language[language]
    return {key: text for key, text in texts.items() if key.startswith(logic.UI_TEXTS)}


def test_every_file_is_checked_here():
    assert {path.name for path in FOLDER.iterdir()} == {*SCRIPTS, "app.css", "index.html"}


def test_static_uses_no_html_strings():
    script, page = _scripts(), _file("index.html")
    for word in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval"):
        assert word not in script, word
    for word in ("new Function", "DOMParser", "createContextualFragment", "srcdoc", "setHTML"):
        assert word not in script, word
    assert not re.search(r"\son\w+\s*=", page)
    assert not re.search(r"\sstyle\s*=|<style", page)
    assert re.findall(r"<script[^>]*>(.*?)</script>", page, re.S) == ["", ""]
    for name in (*SCRIPTS, "app.css", "index.html"):
        assert not FOREIGN.search(_file(name)), (name, FOREIGN.search(_file(name)))
    assert not COMPOSED_NAME.search(script), COMPOSED_NAME.search(script)


@pytest.mark.parametrize("language", catalog.languages())
def test_every_ui_text_exists(language):
    named = set(UI_KEY.findall(_scripts()))
    assert named
    assert not COMPOSED.search(_scripts())
    assert set(_ui_texts(language)) == named


@pytest.mark.parametrize("language", catalog.languages())
def test_every_ui_text_arrives(language):
    """A placeholder that the page fills stands in double brackets in the catalog; with single ones
    the text would arrive empty."""
    before = catalog.language()
    catalog.use(language)
    try:
        arrived = {key: logic._CORE.get(key) for key in _ui_texts(language)}
    finally:
        catalog.use(before)
    assert arrived
    assert not {key for key, text in arrived.items() if not text.strip()}
    english = _ui_texts("en")
    for key in arrived:
        places = re.findall(r"{{(\w+)}}", _ui_texts(language)[key])
        assert sorted(places) == sorted(re.findall(r"{{(\w+)}}", english[key])), key


def test_wake_keys_are_those_of_the_time_rule():
    assert set(re.findall(r'"(times\.\w+)"', _block("WAKE_KEYS"))) == time_rule.WAKE_KEYS


def test_energy_saving_is_decided_as_in_the_time_rule():
    """The page has to switch at once, so it decides itself: at one place, over the same days."""
    script = _file("app.js")
    week = set(ast.literal_eval(re.search(r"^const WEEK = (.*);", script, re.M)[1]))

    def saving(days):
        rest = time_rule.Rest(start=0, end=0, rest_days=frozenset(days), holiday=frozenset())
        return time_rule.energy_saving(rest)

    assert saving(week) and not any(saving(week - {day}) for day in week)
    rule = "= (restDays) => WEEK.every((day) => (restDays || []).includes(day));"
    assert script.count(f"const isEnergySaving {rule}") == 1
    assert not re.search(r"length\s*[!=<>]=*\s*[67]\b", script)
    assert len(re.findall(r"\bWEEK\.", script)) == 1


def test_missing_secrets_file_is_said_in_the_language_of_the_page():
    """The page knows the code of the server and leads to the setting."""
    script = _file("app.js")
    assert "no_secrets_file" in _block("MESSAGE_TEXTS")
    key = re.search(r'^const SECRETS_FILE = "([\w.]+)";', script, re.M)
    assert key and key[1] == secret_store.KEY
    assert key[1] in {f.key for page in pages.PAGES for s in page.sections for f in s.fields}


def test_every_type_has_a_control():
    controls = set(re.findall(r"^  (\w+)[:,]", _block("CONTROLS"), re.M))
    assert controls >= {kind.value for kind in registry.Type}


@pytest.mark.parametrize(
    ("typed", "incomplete", "left_incomplete", "taken"),
    [
        ("2025-01-01", False, False, ["2025-01-01"]),
        ("", False, False, [""]),  # emptied: no cutoff date any more
        # Emptied part by part: the browser reports only the first part, the rest still stands.
        ("", True, False, [""]),
        ("", True, True, []),  # half a date reads as empty, but is none
        ("0002-12-24", False, False, []),  # the year is still being typed
        ("2024-06-30", False, False, []),  # unchanged
    ],
)
def test_field_for_a_day_can_be_emptied(typed, incomplete, left_incomplete, taken):
    if not shutil.which("node"):
        pytest.skip("needs Node.js")
    code = f"""
const heard = {{}};
const input = {{ validity: {{ badInput: false }} }};
input.addEventListener = (name, act) => (heard[name] = act);
const h = () => input;
const named = () => ({{}});
const whenSettled = (work) => work();
const unfinished = new WeakMap();
const t = (key) => key;
{_plain_function("dayControl")}
const sets = [];
const set = (value) => sets.push(value);
dayControl({{ id: "x", value: "2024-06-30", set, reject: () => {{}} }});
input.value = {json.dumps(typed)};
input.validity.badInput = {json.dumps(incomplete)};
heard.change();
input.validity.badInput = {json.dumps(left_incomplete)};
heard.blur();
console.log(JSON.stringify([sets, input.value]));
"""
    done = subprocess.run(["node", "-"], input=code.encode(), capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode()
    assert json.loads(done.stdout) == [taken, taken[0] if taken else "2024-06-30"]


def test_overview_names_the_cases_with_full_text_only():
    assert "legacy.only_text" in _plain_function("aiWork")


def test_every_widget_has_a_view():
    drawn = set(re.findall(r"^  (\w+):", _block("WIDGETS"), re.M))
    used = {section.widget for page in pages.PAGES for section in page.sections} - {""}
    assert {"week_plan", "waking"} <= used
    assert drawn >= used | {"actions", "senders"}


def test_plan_is_asked_anew_for_every_setting_it_reads():
    named = set(re.findall(r'"([\w.]+)"', _block("PLAN_KEYS")))
    assert "...WAKE_KEYS" in _block("PLAN_KEYS")
    assert named | time_rule.WAKE_KEYS == logic.PLAN_KEYS


def test_consequences_are_asked_for_every_setting_that_has_some():
    assert set(re.findall(r'"([\w.]+)"', _block("DOSSIER_KEYS"))) == refill_order.KEYS


def test_consequences_come_from_the_server_only():
    """The comparison and the editor show its sentences."""
    assert "askConsequences(" in _plain_function("drawConsequences")
    assert "drawConsequences()," in _plain_function("openReview")
    assert "askConsequences(" in _file("editor.js")


def _orders(text):
    return [{"part": order[:-1], "mark": order[-1]} for order in text.split()]


@pytest.mark.parametrize(
    ("before", "own", "now", "kept"),
    [
        ("a1", "a1 b2", "a1", "a1 b2"),
        ("a1", "a1 b2", "a1 c3", "a1 c3 b2"),
        ("a1", "a2", "a1 c3", "c3 a2"),
        ("a1", "a1 b2", "a1 B3", "a1 b2"),  # one order per part, the case does not count
        ("a1 b1", "b1", "a1 b1 c3", "b1 c3"),  # taken out by hand
        ("a1 b1", "b1", "a2 b1", "a2 b1"),  # but not the one given since
    ],
)
def test_order_given_elsewhere_meanwhile_stays(before, own, now, kept):
    """`keptOrders`: reading anew puts only the own orders on the list as it stands now."""
    if not shutil.which("node"):
        pytest.skip("needs Node.js")
    script = _file("app.js")
    same = re.search(r"^const same = .*$", script, re.M)[0]
    function = re.search(r"^function keptOrders\(.*?^}", script, re.M | re.S)[0]
    given = ", ".join(json.dumps(_orders(text)) for text in (before, own, now))
    code = f"{same}\n{function}\nconsole.log(JSON.stringify(keptOrders({given})));"
    done = subprocess.run(["node", "-"], input=code.encode(), capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode()
    assert json.loads(done.stdout) == _orders(kept)
    assert "draft.value = keptOrders(before.values[key], draft.value, state.values[key]);" in script


def test_back_to_the_default_resets_only_what_was_asked_for():
    """The orders that go along in the same step stay in the config."""
    script = _file("editor.js")
    (body,) = re.findall(r"^  function step\(.*?^  }", script, re.M | re.S)
    assert body.index("byDefault ? next.keys()") < body.index("next.set(REFILL, ")
    assert "reset.has(key)])" in body


@pytest.mark.parametrize(
    ("own", "brought", "joined"),
    [
        (["One", "Two"], ["Three"], ["One", "Two", "Three"]),
        (["One", "Two"], ["two", "ÜBER", "über"], ["One", "Two", "ÜBER"]),
        ([], ["One"], ["One"]),
        (["One", "one"], [], ["One", "one"]),  # the own words stay as they are
    ],
)
def test_template_adds_its_keywords_to_the_own_ones(own, brought, joined):
    if not shutil.which("node"):
        pytest.skip("needs Node.js")
    script = _file("editor.js")
    same_name = re.search(r"^  const sameName = .*;$", script, re.M)[0]
    function = re.search(r"^  function joinWords\(.*?^  }", script, re.M | re.S)[0]
    given = f"{json.dumps(own)}, {json.dumps(brought)}"
    code = f"{same_name}\n{function}\nconsole.log(JSON.stringify(joinWords({given})));"
    done = subprocess.run(["node", "-"], input=code.encode(), capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode()
    assert json.loads(done.stdout) == joined
    (body,) = re.findall(r"^  function takeWhole\(.*?^  }", script, re.M | re.S)
    assert "set([KEYWORDS], joinWords(valueOf(KEYWORDS), chosen.settings[KEYWORDS] || []));" in body


@pytest.mark.parametrize(
    ("own", "brought", "taken"),
    [
        ("", "New.", "New."),
        (" \n", "New.", "New."),
        ("Own.", "New.", "Own."),
        ("Own.", None, "Own."),
    ],
)
def test_template_fills_only_an_empty_filter_text(own, brought, taken):
    if not shutil.which("node"):
        pytest.skip("needs Node.js")
    script = _file("editor.js")
    names = "PAGE HEADER LISTS KEYWORDS FILTER PARTIES".split()
    constants = "\n".join(re.search(rf"^  const {n} = .*;$", script, re.M)[0] for n in names)
    function = re.search(r"^  function takeWhole\(.*?^  }", script, re.M | re.S)[0]
    code = f"""
{constants}
const values = {{ [FILTER]: {json.dumps(own)} }};
const chosen = {{ title: "T", settings: {{ [PAGE]: [], [HEADER]: [], [LISTS]: [] }} }};
const brought = {json.dumps(brought)};
if (brought !== null) chosen.settings[FILTER] = brought;
const valueOf = (key) => values[key] ?? [];
const listsIn = () => new Set();
const joinLists = () => ({{ all: [], names: new Map() }});
const joinWords = (words) => words;
const copy = (value) => value;
const fieldsWithLists = (fields) => fields;
const t = () => "";
const focusRow = () => {{}};
const step = (change) => change({{ set: ([key], value) => (values[key] = value) }});
{function}
takeWhole(chosen);
console.log(JSON.stringify(values[FILTER]));"""
    done = subprocess.run(["node", "-"], input=code.encode(), capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode()
    assert json.loads(done.stdout) == taken


def test_question_before_a_template_names_the_filter_text():
    """The sentence names the field by its label; the preview shows the text itself."""
    (body,) = re.findall(r"^  function drawTemplates\(.*?^  }", _file("editor.js"), re.M | re.S)
    assert "settings[FILTER]" in body
    for language, texts in wording.CORE.per_language.items():
        label = texts["admin.label.dossier.findings_filter"]
        assert label in texts["admin.ui.editor.template.replaces"], language


def test_a_field_marked_as_long_gets_a_long_text_field():
    """In the rows of the pages and in those of the editor."""
    (row,) = re.findall(r"^function fieldParts\(.*?^}", _file("app.js"), re.M | re.S)
    (own,) = re.findall(r"^  function settingRow\(.*?^  }", _file("editor.js"), re.M | re.S)
    assert "long: field.long," in row and "long: field.long," in own


def test_moving_into_the_parties_promises_no_filling():
    (body,) = re.findall(r"^  function move\(.*?^  }", _file("editor.js"), re.M | re.S)
    assert body.index("if (target[0] === PARTIES) return") < body.index("said.moved_field")


def _overview_codes():
    """The codes `overview.py` can answer with, collected from its code: for `problem.code` and for
    `next_wake.without`."""
    problems, without = set(), set()
    for node in ast.walk(ast.parse(Path(overview.__file__).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_Missing":
            problems.add(node.args[0].value)
        if isinstance(node, ast.keyword) and node.arg == "impossible":
            problems.add(node.value.value)
        if isinstance(node, ast.FunctionDef) and node.name == "_attempt":
            problems |= {default.value for default in node.args.kw_defaults}
        if isinstance(node, ast.FunctionDef) and node.name == "_code":
            returned = [part.value for part in ast.walk(node) if isinstance(part, ast.Return)]
            problems |= {value.value for value in returned if isinstance(value, ast.Constant)}
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value == "without" and value.value:
                    without.add(value.value)
    return problems, without


def test_every_code_of_the_overview_has_a_text():
    problems, without = _overview_codes()
    # The codes also stand in the description of the module: the search missed none
    assert problems == set(re.findall(r"`([a-z]+_[a-z_]+|failed)`[,:]", overview.__doc__))
    assert len(without) == 3
    for name, codes in (
        ("OVERVIEW_PROBLEMS", problems),
        ("WITHOUT_WAKING", without),
        ("AI_CONDITIONS", {condition.value for condition in web_pages.AiCondition}),
        (
            "RUN_TYPES",
            {
                run.RUN_TYPE_CASE,
                run.RUN_TYPE_POLL,
                time_rule.RUN_TYPE_SWEEP,
                task_list.RUN_TYPE_DEEP_SCAN,
            },
        ),
    ):
        assert codes == set(re.findall(r'^  (\w+): "admin\.ui\.', _block(name), re.M)), name


def test_script_names_no_module():
    """What a module is called and which others it needs comes from `state.modules`."""
    folder = Path(admin.__file__).parents[2] / "addons"
    names = {part.name for part in folder.iterdir() if (part / "__init__.py").exists()}
    assert names
    for name in names | {name.partition("_")[2] for name in names} - {""}:
        assert not re.search(rf"\b{name}\b", _scripts(), re.I), name


def test_editor_has_a_text_for_each_word_of_the_page_shape():
    """A new type, source or block would otherwise stand there with its technical name."""
    script = _file("editor.js")
    for name, words in {
        "TYPE_TEXTS": page_shape.FIELD_TYPE,
        "SOURCE_TEXTS": page_shape.SOURCES,
        "SOURCE_NOTES": page_shape.SOURCES,
        "BLOCK_TEXTS": page_shape.BLOCKS,
    }.items():
        (block,) = re.findall(rf"^  const {name} = {{(.*?)^  }}", script, re.M | re.S)
        assert set(re.findall(r'^    (\w+): "', block, re.M)) == set(words), name


def test_editor_announces_the_reading_for_all_that_makes_the_cases_due():
    """`rules.change.rating` counts the sections and the header fields."""
    (body,) = re.findall(r"^  function drawStatus\(\) {(.*?)^  }", _file("editor.js"), re.M | re.S)
    assert "place.due.hidden = [PAGE, HEADER].every(" in body


def test_editor_names_only_settings_that_have_a_page():
    named = set(re.findall(r'"((?:dossier|features)\.[\w.]+)"', _file("editor.js")))
    placed = {
        field.key for page in pages.PAGES for section in page.sections for field in section.fields
    }
    assert named and named <= placed


def test_tree_replaces_the_single_settings():
    """Only the tree draws the page of the dossier; search, links and refused values lead into it,
    and what no branch names stands in the last one."""
    script = _file("editor.js")
    assert "return { draw, show, " in script and "...restBranch(all)" in script
    assert "!isInEditor(page, section)" in _plain_function("drawPage")
    body = _plain_function("jump")
    assert body.index("isInEditor(place.page") < body.index("setAdvanced(true)")
    assert "editor.show(id)" in body


def test_editor_leads_only_to_nodes_that_exist():
    script = _file("editor.js")
    ids = set(re.findall(r'\bid: "([\w-]+)"', script))
    ids |= set(re.findall(r'(?:branch|settingsGroup|single)\("([\w-]+)"', script))
    named = {
        name
        for call in re.findall(r"seeAlso\((.*?)\);?,?$", script, re.M)
        for name in re.findall(r'"([\w-]+)"', call)
    }
    assert {"parties", "reading", "dates", "postal-code"} <= named <= ids


@pytest.mark.parametrize("language", ["de", "en", "en_gb", "es"])
def test_overview_for_staff_has_one_name_on_its_page(language):
    texts = importlib.import_module(f"vbkb.render.wording.{language}").TEXTS
    name = texts["admin.section.dossier.start_page.title"].lower()
    for key in (
        "admin.section.dossier.start_page.text",
        "config.times.overview_days",
        "config.times.incident_days",
    ):
        assert name in texts[key].lower(), key


def test_every_entry_of_a_list_has_a_heading():
    """The closed entry of an object list is named by one of these fields."""
    headings = set(re.findall(r'"(\w+)"', _block("HEADINGS")))

    def parts(entry, above=()):
        if entry.type is not registry.Type.OBJECT or entry.part in above:
            return
        yield registry.fields(entry)
        for field in registry.fields(entry).values():
            yield from parts(field, (*above, entry.part))

    found = [fields for entry in registry.entries(()).values() for fields in parts(entry)]
    assert found
    for fields in found:
        assert headings & set(fields), sorted(fields)


def test_choices_are_settings():
    named = set(re.findall(r'^  "([\w.]+)":', _block("CHOICE_KINDS"), re.M))
    assert named == {"ai.connector", "ai.quota", "features.addons"} <= set(registry.entries(()))


def test_page_says_so_when_no_answer_comes():
    """Without the first answer there are no texts: one sentence stands in the page itself, where
    drawing the frame replaces it."""
    inside = re.search(r'<div id="app">(.*?)</div>', _file("index.html"), re.S)
    assert inside
    assert re.search(r"<p[^>]*>[^<]*\w[^<]*</p>", inside[1])


def test_comment_of_a_backup_ends_where_the_program_ends_it():
    assert f"\nconst COMMENT_MAX = {backup.COMMENT_MAX};\n" in _file("app.js")


def _function(name):
    (body,) = re.findall(rf"^async function {name}\(.*?^}}$", _file("app.js"), re.M | re.S)
    return body


def test_nothing_is_restored_beside_unsaved_changes():
    """They can also arise while the comparison is on its way."""
    before, after = _function("openRestore").split('ask("/api/backup-compare"')
    assert "if (drafts.size)" in before
    assert "if (drafts.size) return openRestore(entry" in after.split("const send")[0]
    before, _ = _function("restore").split('ask("/api/restore"')
    assert "if (drafts.size) return openRestore(entry" in before


def test_time_of_a_backup_has_seconds():
    (options,) = re.findall(r"^const backupTime = .*?;$", _file("app.js"), re.M | re.S)
    assert 'second: "2-digit"' in options


def _plain_function(name):
    (body,) = re.findall(rf"^function {name}\(.*?^}}$", _file("app.js"), re.M | re.S)
    return body


def test_text_of_the_calculator_is_folded_only_beside_bars_and_a_known_refusal():
    """Without bars, or if the calculator does not say whether the provider declines, the text
    stays open; what was opened stays open when the overview is drawn anew."""
    body = _plain_function("quotaTile")
    assert "part.levels.length > 0 && part.refusal != null" in body
    assert body.index("folded && part.refusal") < body.index('"details"')
    assert "open: overview.quotaText" in body and "overview.quotaText = target.open" in body


def test_section_says_once_that_the_setup_has_to_run_again():
    script = _file("app.js")
    assert script.count("admin.ui.section.setup_again") == 1
    assert "visible.some((field) => WAKE_KEYS.has(field.key))" in _plain_function("drawSection")


def test_page_about_waking_leads_to_the_free_days_that_count():
    """Those of the archive hours: neither the rest days nor the holidays decide the interval."""
    body = _plain_function("drawWaking")
    assert "admin.ui.waking.free_days" in body and "jump(FREE_DAYS)" in body
    (key,) = re.findall(r'^const FREE_DAYS = "([\w.]+)";', _file("app.js"), re.M)
    values = {name: entry.default for name, entry in registry.entries(()).items()}
    values |= {"times.rest_days": [0, 1, 2, 3, 4, 5, 6], "times.holiday": ["2026-12-25"]}
    assert time_rule.wake_from({**values, key: [2]}.get).free_days == {2}


def test_words_of_the_file_appear_with_their_readable_names():
    """In an explanation the settings and the words of a choice in backticks, in the lines of an
    action every setting, with its section: "Server" alone would be the incoming or outgoing one."""
    script = _file("app.js")
    assert "shape?.selection?.includes(word)" in script and "optionText(word)" in script
    assert "explained(shape.explanation)" not in script
    assert 'h("div", {}, reported(line))' in script
    assert "place?.section.title" in _plain_function("reported")
    for texts in wording.CORE.per_language.values():
        words = set(re.findall("`(.+?)`", texts["config.part.source.without_number"]))
        assert words == set(registry.PARTS["source"]["without_number"].selection)


def test_pages_named_in_the_script_exist():
    known = {page.name for page in pages.PAGES}
    assert set(re.findall(r"^  (\w+):", _block("SWITCHED_PAGES"), re.M)) <= known
