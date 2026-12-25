import ast
import json
import re
import shutil
import subprocess

import pytest

from tests.mail_helper_path import HELPER

# isort: split
from vbkb_mail import VERSION

ADDON = HELPER.parent / "thunderbird"
LANGUAGES = ("de", "en", "es")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def sources(*suffixes: str) -> str:
    files = sorted(file for file in ADDON.iterdir() if file.suffix in suffixes)
    return "\n".join(file.read_text("utf-8") for file in files)


def manifest() -> dict:
    return json.loads((ADDON / "manifest.json").read_text("utf-8"))


def messages(language: str) -> dict[str, str]:
    path = ADDON / "_locales" / language / "messages.json"
    entries = json.loads(path.read_text("utf-8"))
    return {key: entry["message"] for key, entry in entries.items()}


def helper_errors() -> dict[str, set[str]]:
    """Every error code of the helper with the values it always carries."""
    # `protocol.failure` sets these two without a `MailError`.
    errors = {"write_failed": {"path", "reason"}, "internal": {"reason"}}
    for file in HELPER.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "MailError":
                values = {str(keyword.arg) for keyword in node.keywords}
                code = ast.literal_eval(node.args[0])
                errors[code] = errors.get(code, values) & values
    return errors


def used_keys() -> set[str]:
    keys = set(re.findall(r'\bt\("(\w+)"', sources(".js")))
    keys |= set(re.findall(r'data-i18n="(\w+)"', sources(".html")))
    keys |= set(re.findall(r"__MSG_(\w+)__", sources(".json")))
    return keys


def test_permissions_are_exactly_the_needed_ones():
    assert sorted(manifest()["permissions"]) == [
        "accountsRead",
        "compose",
        "messagesRead",
        "nativeMessaging",
        "notifications",
    ]
    assert not {"experiment_apis", "host_permissions", "optional_permissions"} & manifest().keys()


def test_ids_are_those_the_setup_registers():
    add_on = manifest()["browser_specific_settings"]["gecko"]["id"]
    (helper,) = re.findall(r'const HELPER = "(.+)";', sources(".js"))
    for script in ("mail_setup.ps1", "mail_setup.sh"):
        text = (ADDON.parent / script).read_text("utf-8-sig")
        assert f'"{add_on}"' in text
        assert re.search(rf"= ?'?{re.escape(helper)}\b", text)


def test_expected_version_is_that_of_the_helper():
    assert re.findall(r'const VERSION = "(.*)";', sources(".js")) == [VERSION]


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_text_is_there_and_none_is_unused(language):
    errors = {f"error_{code}" for code in helper_errors()}
    assert messages(language).keys() == used_keys() | errors
    assert all(text.strip() for text in messages(language).values())


@pytest.mark.parametrize("language", LANGUAGES)
def test_placeholders_match(language):
    texts = messages(language)
    for key, text in messages("en").items():
        assert set(PLACEHOLDER.findall(texts[key])) == set(PLACEHOLDER.findall(text)), key
    for code, values in helper_errors().items():
        assert set(PLACEHOLDER.findall(texts[f"error_{code}"])) <= values, code
    # Thunderbird would replace it.
    assert "$" not in "".join(texts.values())


def test_fixed_names():
    texts = messages("de")
    assert texts["edit_with_ai"] == "Mit KI bearbeiten"
    assert texts["fetch_answer"] == "Antwort holen"
    assert texts["mails_folder"] == "Mails für die KI"
    assert texts["answers_folder"] == "Antworten der KI"
    assert texts["helper_missing"] == (
        "Das Hilfsprogramm fehlt oder ist veraltet. Bitte die Einrichtung noch einmal starten."
    )
    for language in LANGUAGES:
        assert "claude" not in "".join(messages(language).values()).lower()


def test_text_never_becomes_html():
    assert not re.search(r"innerHTML|insertAdjacentHTML|document\.write", sources(".js"))


def test_every_file_named_exists():
    names = set(re.findall(r'(?:src|href)="([^"]+)"', sources(".html")))
    names |= set(re.findall(r'"([\w-]+\.(?:html|js|svg))"', sources(".json", ".js")))
    assert names
    assert [name for name in names if not (ADDON / name).is_file()] == []


def run_script(name: str, code: str) -> object:
    """Runs a script of the add-on outside Thunderbird; `code` fakes `browser` and sets `result`."""
    if not shutil.which("node"):
        pytest.skip("needs Node.js")
    parts = [FAKES, (ADDON / "common.js").read_text("utf-8").replace('"use strict";', "", 1)]
    parts += [(ADDON / name).read_text("utf-8").replace('"use strict";', "", 1)]
    parts += ["(async () => {", code, "console.log(JSON.stringify(result)); })();"]
    done = subprocess.run(
        ["node", "-"], input="\n".join(parts).encode(), capture_output=True, timeout=60
    )
    assert done.returncode == 0, done.stderr.decode()
    return json.loads(done.stdout)


FAKES = """
const events = {};
const event = name => ({ addListener: listener => (events[name] = listener) });
const element = { append() {} };
globalThis.document = { querySelectorAll: () => [], getElementById: () => element };
globalThis.browser = {
  i18n: { getMessage: key => key },
  runtime: {
    getURL: path => path,
    onInstalled: event("installed"),
    sendNativeMessage: async () => ({ version: "1", ok: [] }),
  },
  action: { onClicked: event("list") },
  messageDisplayAction: { onClicked: event("save") },
  notifications: { create: async () => {} },
};
"""


@pytest.mark.parametrize(("inbox", "found"), [("in2", "copy in in2"), (None, "copy in archive")])
def test_copy_in_an_inbox_comes_first(inbox, found):
    # As in Thunderbird, a search in everything hands out its first page before it is finished.
    code = """
    const inbox = %s;
    browser.folders = { query: async ({ specialUse }) =>
      specialUse[0] === "inbox" ? [{ id: "in1" }, { id: "in2" }] : [] };
    browser.messages = { query: async ({ headerMessageId, folderId = "archive" }) => ({
      id: folderId === "archive" ? "more" : null,
      messages: headerMessageId === "1" && ["archive", inbox].includes(folderId)
        ? [{ id: `copy in ${folderId}` }] : [],
    }) };
    const result = [(await findMail("1"))?.id, (await findMail("2"))?.id ?? null];
    """
    assert run_script("answers.js", code % json.dumps(inbox)) == [found, None]


def test_second_click_while_a_mail_is_saved_is_ignored():
    code = """
    const saved = [];
    let finish = [];
    browser.messageDisplay = {
      getDisplayedMessages: async id => ({ messages: [{ id, headerMessageId: `${id}` }] }),
    };
    browser.messages = {
      getRaw: async () => new Blob(["x"]),
      listAttachments: async () => [],
    };
    Uint8Array.prototype.toBase64 = () => "";
    browser.runtime.sendNativeMessage = (_, { header }) => {
      saved.push(header.message_id);
      return new Promise((resolve, reject) => finish.push({ resolve, reject }));
    };
    const pause = (time = 50) => new Promise(resolve => setTimeout(resolve, time));
    const click = id => events.save({ id });
    console.error = () => {};
    const running = [click(1), click(1), click(2)];
    await pause();
    running.push(click(1));
    await pause();
    const during = [...saved];
    finish[0].reject(new Error("failed"));
    finish[1].resolve({ version: "1", ok: { folder: "x", failed: [] } });
    await Promise.all(running);
    // The second half of a double click, just after the mail was saved.
    click(1);
    click(2);
    await pause(700);
    const after = saved.length;
    click(1);
    click(2);
    await pause();
    const result = [during, after, saved.slice(after)];
    """
    assert run_script("background.js", code) == [["1", "2"], 2, ["1", "2"]]
