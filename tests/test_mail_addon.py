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
    errors = {
        # `protocol.failure` sets these two without a `MailError`.
        "write_failed": {"path", "reason"},
        "internal": {"reason"},
        # What `instruction_run` could not do.
        "time_unclear": {"title"},
        "file_not_found": {"name"},
        "attach_without_reply": {"names"},
    }
    for file in HELPER.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "MailError":
                values = {str(keyword.arg) for keyword in node.keywords}
                code = ast.literal_eval(node.args[0])
                errors[code] = errors.get(code, values) & values
    return errors


def used_keys() -> set[str]:
    keys = set(re.findall(r'\bt\("(\w+)"', sources(".js")))
    keys |= set(re.findall(r'data-i18n(?:-placeholder)?="(\w+)"', sources(".html")))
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
    assert texts["edit_with_ai"] == "Mit KI bearbeiten (im Gespräch)"
    assert texts["file_mail"] == "Mail ablegen"
    assert texts["file_attachments"] == "Anhänge ablegen"
    assert texts["fetch_answer"] == "Antwort holen"
    assert texts["mails_folder"] == "Mails für die KI"
    assert texts["answers_folder"] == "Antworten der KI"
    assert texts["helper_missing"] == (
        "Das Hilfsprogramm fehlt oder ist veraltet. Bitte die Einrichtung noch einmal starten."
    )
    for language in LANGUAGES:
        assert not re.search("claude|opencode", "".join(messages(language).values()).lower())


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_way_to_other_folders_names_the_button(language):
    texts = messages(language)
    assert texts["edit_with_ai"] in texts["error_no_cases"]
    assert texts["edit_with_ai"] in texts["not_listed"]


def test_text_never_becomes_html():
    assert not re.search(r"innerHTML|insertAdjacentHTML|document\.write", sources(".js"))


def test_every_file_named_exists():
    names = set(re.findall(r'(?:src|href)="([^"]+)"', sources(".html")))
    names |= set(re.findall(r'"([\w-]+\.(?:html|js|css|svg))"', sources(".json", ".js")))
    assert names
    assert [name for name in names if not (ADDON / name).is_file()] == []


def scripts(*names: str) -> str:
    return "\n".join((ADDON / name).read_text("utf-8") for name in names)


def run_node(*parts: str) -> object:
    """Runs the parts one after the other; the last one sets `result`."""
    if not shutil.which("node"):
        pytest.skip("needs Node.js")
    *before, code = parts
    end = "console.log(JSON.stringify(result)); process.exit(0); })();"
    source = "\n".join([*before, "(async () => {", code, end])
    done = subprocess.run(["node", "-"], input=source.encode(), capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode()
    return json.loads(done.stdout)


def run_script(name: str, code: str) -> object:
    """Runs a script of the add-on outside Thunderbird; `code` fakes `browser`."""
    version = f"const HELPER_VERSION = {json.dumps(VERSION)};"
    needed = ["common.js", *(["open_answer.js"] if name == "answers.js" else []), name]
    return run_node(version, FAKES, scripts(*needed), code)


FAKES = """
const event = () => ({ addListener() {} });
const element = { append() {} };
globalThis.document = { querySelectorAll: () => [], getElementById: () => element };
globalThis.browser = {
  i18n: { getMessage: key => key },
  runtime: {
    getURL: path => path,
    onInstalled: event(),
    onMessage: event(),
    sendNativeMessage: async () => ({ version: HELPER_VERSION, ok: [] }),
  },
  action: { onClicked: event() },
  messageDisplayAction: { onClicked: event() },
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


def test_the_code_of_an_error_is_logged():
    # The person sees the sentence; the code is what can be searched for.
    code = """
    const logged = [];
    console.error = text => logged.push(text);
    let shown;
    const error = { code: "wrong_type", values: { field: "text" } };
    try {
      unpack({ version: HELPER_VERSION, error });
    } catch (error) {
      shown = [error.message, error.code];
    }
    const result = [logged.map(text => JSON.parse(text)), shown];
    """
    logged = {"code": "wrong_type", "values": {"field": "text"}}
    assert run_script("background.js", code) == [[logged], ["error_wrong_type", "wrong_type"]]


# ---- The window together with the background page


def run_window(code: str) -> object:
    """Runs the background page and the windows it opens, each with its own page and `browser`.

    `code` sets the replies of the helper in `helper` and clicks. Texts are the English ones.
    """
    page = (ADDON / "mail.html").read_text("utf-8")
    known = {
        "HELPER_VERSION": VERSION,
        "TEXTS": messages("en"),
        "IDS": re.findall(r'\bid="(\w+)"', page),
    }
    return run_node(
        *(f"const {name} = {json.dumps(value)};" for name, value in known.items()),
        WORLD,
        "function startBackground() {",
        'stopBackground(); const browser = browserOf("background"), document = new Page([]);',
        scripts(*manifest()["background"]["scripts"]),
        "}",
        "function startWindow(id, url) {",
        "const document = new Page(IDS), location = new URL(url, 'http://add-on/');",
        'const browser = browserOf("window", id), window = { close: () => closeWindow(id) };',
        "windows.set(id, document);",
        scripts(*re.findall(r'<script src="([^"]+)"', page)),
        "openAnswer = async file => { answers.push(file); await onAnswer(file); };",
        "}",
        code,
    )


WORLD = """
class Element {
  constructor(tag, page) {
    Object.assign(this, { tag, page, children: [], listeners: {}, dataset: {}, className: "" });
    Object.assign(this, { disabled: false, value: "" });
  }
  set textContent(text) { this.children = text ? [text] : []; }
  get textContent() { return this.children.map(one => one.textContent ?? one).join(""); }
  append(...nodes) {
    this.children.push(...nodes);
    if (this.tag === "select") this.value ||= this.children[0]?.value ?? "";
  }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener(name, listener) { this.listeners[name] = listener; }
  fire(name, event = {}) { return this.listeners[name]?.({ preventDefault() {}, ...event }); }
  click() { if (!this.disabled) this.fire("click"); }
  requestSubmit() { this.fire("submit"); }
  querySelectorAll(tag) { return all(this).filter(one => one.tag === tag); }
  contains(other) { return all(this).includes(other); }
  focus() { this.page.activeElement = this; }
}
class Option extends Element {
  constructor(text, value) { super("option"); Object.assign(this, { text, value }); }
}
class Page {
  constructor(ids) {
    this.ids = new Map(ids.map(id => [id, new Element("", this)]));
    this.body = this.activeElement = new Element("body", this);
  }
  getElementById(id) { return this.ids.get(id) ?? null; }
  createElement(tag) { return new Element(tag, this); }
  querySelectorAll() { return []; }
}

const pause = (time = 40) => new Promise(resolve => setTimeout(resolve, time));
Uint8Array.prototype.toBase64 = () => "";
console.error = () => {};

// What the helper was asked, by whom, and what was opened or shown.
const log = [], answers = [], notes = [];
let onAnswer = async () => {};
const commands = () => log.map(({ from, command }) => `${from}: ${command}`);
const asked = name => log.filter(({ command }) => command === name).map(({ fields }) => fields);
const riverside = { id: "Projects/3715_Riverside", number: "3715", name: "Riverside" };
const harbour = { id: "Projects/3820_Harbour", number: "3820", name: "Harbour" };
const problem = (code, values = {}) => Promise.reject({ code, values });
// As a reply: the helper ended without one.
const LOST = Symbol("lost");
const place = (file, name, to) => ({ file, name, state: "place", to });
const helper = {
  mail_save: () => ({ folder: "m1", failed: [] }),
  case_find: () => ({ state: "sure", cases: [riverside], by: "ai", reason: "why", known: false }),
  case_list: () => [riverside.id, harbour.id],
  case_remember: () => ({ remembered: true, new: true, reason: "", several: false }),
  folders_choose: ({ case: id }) => ({
    state: "done",
    case: [riverside, harbour].find(one => one.id === id),
    folders: [".", "Letters", "Plans"],
    files: [place(0, "mail.eml", "Letters")],
    ai_error: null,
  }),
  put_files: ({ files }) =>
    files.map(({ file, to }) => ({ file, name: `${file}.x`, to, state: "filed", path: `P/${to}` })),
};
async function reply(from, { command, ...fields }) {
  log.push({ from, command, fields });
  try {
    return { version: HELPER_VERSION, ok: await helper[command](fields) };
  } catch (error) {
    if (error instanceof Error) throw error;
    return { version: HELPER_VERSION, error };
  }
}

// One mail per tab, with the number of the tab.
const mails = { attachments: 2, encryption: {}, read: [], author: "anna@example.com" };
// Headers of an attachment, by its index.
mails.headers = {};
const accounts = [{ id: "a1", identities: [{ email: "ben@example.com" }] }];
const focused = [], clicked = {};
let windows = new Map(), listeners = new Map(), background = false, lastWindow = 100;
const without = (map, id) => new Map([...map].filter(([one]) => one !== id));
function stopBackground() { background = false; listeners = without(listeners, "background"); }
function closeWindow(id) { windows = without(windows, id); listeners = without(listeners, id); }

function browserOf(name, id = name) {
  if (name === "background") background = true;
  // Closing a window ends its connection.
  const closed = () => name === "window" && !windows.has(id);
  return {
    i18n: { getMessage: key => TEXTS[key] ?? "" },
    runtime: {
      getURL: path => path,
      onInstalled: { addListener() {} },
      onMessage: { addListener: listener => listeners.set(id, listener) },
      async sendMessage(message) {
        // Thunderbird starts the background page again when there is something for it.
        if (!background) startBackground();
        const others = [...listeners].filter(([one]) => one !== id);
        if (!others.length) throw new Error("Receiving end does not exist.");
        return others.map(([, listener]) => listener(structuredClone(message)))
          .find(answer => answer !== undefined);
      },
      sendNativeMessage: (_, message) => reply(name, message),
      connectNative() {
        let answer, gone, open = true;
        return {
          onMessage: { addListener: listener => (answer = listener) },
          onDisconnect: { addListener: listener => (gone = listener) },
          async postMessage(message) {
            if (!open) throw new Error("disconnected port");
            if (closed()) return;
            const one = await reply(name, structuredClone(message));
            if (one.ok === LOST) {
              open = false;
              gone();
            }
            if (open && !closed()) answer(one);
          },
          disconnect: () => (open = false),
        };
      },
    },
    action: { onClicked: { addListener() {} } },
    messageDisplayAction: { onClicked: { addListener: listener => (clicked.tab = listener) } },
    messageDisplay: {
      getDisplayedMessages: async tab => ({ messages: tab ? [{ id: tab }] : [] }),
    },
    messages: {
      get: async id => ({ id, headerMessageId: `${id}`, subject: "S", author: mails.author }),
      getFull: async id => (await mails.wait, { decryptionStatus: mails.encryption[id] ?? "none" }),
      getRaw: async id => (mails.read.push(["raw", id]), new Blob(["x"])),
      getAttachmentFile: async id => (mails.read.push(["attachment", id]), new Blob(["x"])),
      listAttachments: async () =>
        Array.from({ length: mails.attachments }, (_, n) =>
          ({ name: `${n}`, contentType: "a/b", partName: `${n}`,
             headers: mails.headers[n] ?? {} })),
    },
    accounts: { list: async () => accounts },
    messengerUtilities: {
      parseMailboxString: async text => [{ email: text.replace(/.*<|>.*/g, "") }],
    },
    notifications: { create: async ({ title, message }) => notes.push([title, message]) },
    windows: {
      async create({ url }) {
        await pause(5);
        startWindow(++lastWindow, url);
        return { id: lastWindow };
      },
      async update(id) {
        if (!windows.has(id)) throw new Error("no such window");
        focused.push(id);
      },
      getCurrent: async () => ({ id }),
    },
  };
}

// What a page shows: a line each, buttons in brackets, inputs in angle brackets.
function lines(element) {
  if (typeof element === "string") return [element];
  if (element.tag === "button") return [`[${element.textContent}]`];
  if (element.tag === "select") return [`<${element.children.map(({ text }) => text).join("|")}>`];
  if (element.tag === "input") return ["<>"];
  const kind = { good: "+ ", error: "! ", busy: "~ " }[element.className] ?? "";
  return element.children.flatMap(lines).map(line => kind + line);
}
const all = element => [element, ...(element.children ?? []).flatMap(all)];

// Not a fixed time: a busy computer takes longer.
async function until(done, what) {
  for (const end = Date.now() + 20000; !done(); await pause(5)) {
    if (Date.now() > end) throw new Error(`waited in vain: ${what}`);
  }
}

async function openWindow(mail = 1) {
  if (!background) startBackground();
  const before = lastWindow;
  clicked.tab({ id: mail });
  await until(() => lastWindow > before, "no new window");
  const page = windows.get(lastWindow);
  const $ = id => page.getElementById(id);
  // Its start is over, successful or not, or stands still because the test holds the mail back.
  const busy = () => $("stage").children.some(({ className }) => className === "busy");
  const failed = () => $("stage").children.some(({ className }) => className === "error");
  await until(() => !$("file_mail").disabled || failed() || (mails.wait && busy()), "no start");
  const inside = () => [...all($("drafts")), ...all($("stage"))];
  return {
    $,
    shown: () => lines($("stage")),
    drafts: () => lines($("drafts")),
    buttons: () => inside().filter(one => one.tag === "button"),
    button: text => inside().find(one => one.tag === "button" && one.textContent === text),
    async click(text) { this.button(text).click(); await pause(); },
    async start(id) { $(id).click(); await pause(); },
    async answer(text) {
      inside().find(one => one.tag === "input").value = text;
      inside().find(one => one.tag === "form").fire("submit");
      await pause();
    },
    async say(text) { $("instruction").value = text; $("form").fire("submit"); await pause(); },
    choose(value) { inside().find(one => one.tag === "select").value = value; },
  };
}
"""


def test_first_mail_of_a_sender_is_filed_after_one_confirmation():
    code = """
    const window = await openWindow();
    await window.start("file_mail");
    const question = window.shown();
    const before = commands();
    await window.click("Yes, file it");
    const result = { question, before, filed: window.shown(), commands: commands().slice(2),
      saved: asked("mail_save")[0].purpose, find: asked("case_find"),
      remember: asked("case_remember"), choose: asked("folders_choose"), put: asked("put_files") };
    """
    case = {"folder": "m1", "case": "Projects/3715_Riverside"}
    assert run_window(code) == {
        "question": [
            "3715 Riverside (Projects), right?",
            "why",
            "[Yes, file it]",
            "[Another project]",
        ],
        # The AI through the window's own connection: closing the window ends it. Saving and copying
        # through the background page, which goes on.
        "before": ["background: mail_save", "window: case_find"],
        "commands": ["window: folders_choose", "background: put_files", "window: case_remember"],
        "filed": [
            "Filed under 3715 Riverside (Projects)",
            "+ 0.x in Letters",
            "remembered: the next mail from this sender goes there by itself.",
            "[Belongs somewhere else]",
        ],
        "saved": "window",
        "find": [{"folder": "m1", "hint": "", "language": "en"}],
        "remember": [{**case, "instead_of": ""}],
        "choose": [{**case, "what": "mail", "hint": "", "confirmed": True}],
        "put": [{**case, "files": [{"file": 0, "to": "Letters"}]}],
    }


def test_known_sender_is_filed_at_once():
    code = """
    helper.case_find = () =>
      ({ state: "sure", cases: [riverside], by: "sender", reason: "", known: true });
    const window = await openWindow();
    await window.start("file_attachments");
    const result = [window.$("file_attachments").textContent, window.shown(), commands(),
      asked("folders_choose")[0].what, asked("folders_choose")[0].confirmed];
    """
    label, shown, commands, what, confirmed = run_window(code)
    assert label == "File attachments (2)"
    assert shown[0] == "Filed under 3715 Riverside (Projects)"
    assert "as with earlier mails from this sender" in shown
    assert "window: case_remember" not in commands
    assert (what, confirmed) == ("attachments", False)


def test_doubt_about_a_known_sender_asks_before_anything_is_copied():
    code = """
    helper.case_find = () =>
      ({ state: "sure", cases: [riverside], by: "sender", reason: "", known: true });
    const choose = helper.folders_choose;
    helper.folders_choose = fields =>
      fields.confirmed ? choose(fields) : { state: "doubt", case: riverside };
    const window = await openWindow();
    await window.start("file_mail");
    const asks = window.shown(), copied = asked("put_files").length;
    await window.click("Yes, file it there");
    const result = [asks, copied, window.shown()[0], asked("put_files").length];
    """
    assert run_window(code) == [
        [
            "This does not quite fit 3715 Riverside (Projects). File it there anyway?",
            "[Yes, file it there]",
            "[Another project]",
        ],
        0,
        "Filed under 3715 Riverside (Projects)",
        1,
    ]


def test_choice_and_another_project():
    code = """
    helper.case_find = ({ hint }) => hint
      ? { state: "sure", cases: [harbour], by: "user", reason: "", known: true }
      : { state: "choose", cases: [riverside, harbour], reason: "Both have a railing." };
    const window = await openWindow();
    await window.start("file_mail");
    const choice = window.shown();
    await window.click("Another project");
    const question = window.shown();
    await window.answer(" 3820 ");
    const typed = [window.shown()[0], asked("case_find")[1].hint];
    await window.start("file_mail");
    await window.click("3715 Riverside (Projects)");
    const result = { choice, question, typed, clicked: window.shown()[0] };
    """
    assert run_window(code) == {
        "choice": [
            "Which project is it?",
            "[3715 Riverside (Projects)]",
            "[3820 Harbour (Projects)]",
            "[Another project]",
            "Both have a railing.",
        ],
        "question": ["Which project does the mail belong to?", "<>", "[Continue]"],
        # Whoever types the case is not asked again.
        "typed": ["Filed under 3820 Harbour (Projects)", "3820"],
        "clicked": "Filed under 3715 Riverside (Projects)",
    }


def test_projects_of_the_same_name_can_be_told_apart():
    code = """
    const offer = { ...riverside, id: "Offers/3715_Riverside" };
    const twins = [offer, riverside];
    helper.case_find = () => ({ state: "choose", cases: twins, reason: "" });
    helper.case_list = () => twins.map(({ id }) => id);
    helper.folders_choose = ({ case: id, confirmed }) => ({
      state: confirmed ? "done" : "doubt", case: twins.find(one => one.id === id),
      folders: ["."], files: [place(0, "mail.eml", ".")], ai_error: null });
    const put = helper.put_files;
    let window, progress;
    helper.put_files = fields => (progress = window.shown(), put(fields));
    window = await openWindow();
    await window.start("file_mail");
    const choice = window.shown().slice(1, 3);
    await window.click("3715 Riverside (Offers)");
    const chosen = [asked("folders_choose")[0].case, progress, window.shown()[0]];
    helper.case_find = () =>
      ({ state: "sure", cases: [riverside], by: "ai", reason: "", known: false });
    await window.start("file_mail");
    const question = window.shown()[0];
    helper.case_find = () =>
      ({ state: "sure", cases: [offer], by: "sender", reason: "", known: true });
    await window.start("file_mail");
    const doubt = window.shown()[0];
    helper.case_find = () => problem("ai_missing", { program: "X" });
    await window.start("file_mail");
    const list = window.shown()[2];
    window.choose(riverside.id);
    await window.click("File");
    const result = { choice, chosen, question, doubt, list, listed: window.shown()[0] };
    """
    assert run_window(code) == {
        "choice": ["[3715 Riverside (Offers)]", "[3715 Riverside (Projects)]"],
        "chosen": [
            "Offers/3715_Riverside",
            ["~ Filing under 3715 Riverside (Offers) …"],
            "Filed under 3715 Riverside (Offers)",
        ],
        "question": "3715 Riverside (Projects), right?",
        "doubt": "This does not quite fit 3715 Riverside (Offers). File it there anyway?",
        "list": "<3715 Riverside (Offers)|3715 Riverside (Projects)>",
        "listed": "Filed under 3715 Riverside (Projects)",
    }


def test_unknown_twice_leads_to_the_list():
    code = """
    helper.case_find = () => ({ state: "unknown", cases: [], reason: "No project is named." });
    const window = await openWindow();
    await window.start("file_mail");
    const first = window.shown();
    await window.answer("the one with the railing");
    const result = [first, window.shown()];
    """
    assert run_window(code) == [
        [
            "I cannot place this one. Which project does the mail belong to?",
            "<>",
            "[Continue]",
            "No project is named.",
        ],
        [
            "Please choose the project:",
            "<3715 Riverside (Projects)|3820 Harbour (Projects)>",
            messages("en")["not_listed"],
            "[File]",
        ],
    ]


def test_without_ai_the_user_chooses_from_the_list():
    code = """
    helper.case_find = () => problem("ai_missing", { program: "X" });
    const window = await openWindow();
    await window.start("file_mail");
    const list = window.shown();
    window.choose(harbour.id);
    await window.click("File");
    const filed = window.shown()[0];
    helper.case_find = () => problem("no_setup");
    await window.start("file_mail");
    const noSetup = window.shown();
    helper.case_find = () => problem("mail_unreadable", { folder: "m1" });
    await window.start("file_mail");
    const result = [list, filed, asked("case_remember")[0].case, noSetup, window.shown()];
    """
    listed, filed, case, no_setup, unreadable = run_window(code)
    assert listed[0].startswith("! X was not found on this computer.")
    assert listed[1:] == [
        "Please choose the project:",
        "<3715 Riverside (Projects)|3820 Harbour (Projects)>",
        messages("en")["not_listed"],
        "[File]",
    ]
    assert (filed, case) == ("Filed under 3820 Harbour (Projects)", "Projects/3820_Harbour")
    assert no_setup == [f"! {messages('en')['error_no_setup']}"]
    # The AI is not the only reason: the user can still say where the mail belongs.
    reason = messages("en")["error_mail_unreadable"].replace("{folder}", "m1")
    assert unreadable == [f"! {reason}", *listed[1:]]


def test_without_any_project_only_the_way_to_other_folders_is_shown():
    code = """
    helper.case_find = () => problem("no_cases");
    const window = await openWindow();
    await window.start("file_mail");
    const first = window.shown();
    // The last project went while the AI was searching.
    helper.case_find = () => problem("ai_failed", { reason: "x" });
    helper.case_list = () => [];
    await window.start("file_mail");
    const result = [first, window.shown(), asked("case_list").length];
    """
    text = f"! {messages('en')['error_no_cases']}"
    assert run_window(code) == [[text], [text], 1]


def test_a_project_out_of_reach_leads_to_the_list():
    code = """
    const gone = folder => () => problem("folder_missing", { folder });
    helper.case_find = gone("P/3715");
    const window = await openWindow();
    await window.start("file_mail");
    const list = window.shown();
    window.choose(harbour.id);
    await window.click("File");
    const filed = window.shown()[0];
    // The whole memory is out of reach: only the reason.
    helper.case_find = helper.case_list = gone("M");
    await window.start("file_mail");
    const result = [list, filed, window.shown()];
    """
    reason = messages("en")["error_folder_missing"]
    assert run_window(code) == [
        [
            f"! {reason.replace('{folder}', 'P/3715')}",
            "Please choose the project:",
            "<3715 Riverside (Projects)|3820 Harbour (Projects)>",
            messages("en")["not_listed"],
            "[File]",
        ],
        "Filed under 3820 Harbour (Projects)",
        [f"! {reason.replace('{folder}', 'M')}"],
    ]


@pytest.mark.parametrize("added", [True, False])
def test_belongs_elsewhere_takes_out_only_what_this_window_noted(added):
    code = """
    helper.case_remember = () => ({ remembered: true, new: %s });
    const window = await openWindow();
    await window.start("file_mail");
    await window.click("Yes, file it");
    await window.click("Belongs somewhere else");
    const question = window.shown();
    helper.case_find = () =>
      ({ state: "sure", cases: [harbour], by: "user", reason: "", known: true });
    await window.answer("3820");
    const result = [question, window.shown()[0],
      asked("case_remember").map(one => [one.case, one.instead_of])];
    """
    riverside, harbour = "Projects/3715_Riverside", "Projects/3820_Harbour"
    assert run_window(code % json.dumps(added)) == [
        [
            "Which project does the mail belong to?",
            "<>",
            "[Continue]",
            "It will be filed there again. Please delete the wrong copies yourself:",
            "P/Letters",
        ],
        "Filed under 3820 Harbour (Projects)",
        [[riverside, ""], [harbour, riverside if added else ""]],
    ]


def test_confirming_the_same_case_again_does_not_forget_that_it_is_new():
    code = """
    let known = false;
    helper.case_remember = () => ({ remembered: true, new: !known && (known = true) });
    const window = await openWindow();
    for (const id of ["file_mail", "file_attachments"]) {
      await window.start(id);
      await window.click("Yes, file it");
    }
    await window.click("Belongs somewhere else");
    helper.case_find = () =>
      ({ state: "sure", cases: [harbour], by: "user", reason: "", known: true });
    await window.answer("3820");
    const result = asked("case_remember").map(one => one.instead_of);
    """
    riverside = "Projects/3715_Riverside"
    assert run_window(code) == ["", "", riverside]


def test_two_confirmed_projects_both_stay_and_only_the_last_one_can_be_taken_out():
    code = """
    const named = one => () =>
      ({ state: "sure", cases: [one], by: "user", reason: "", known: true });
    const window = await openWindow();
    await window.start("file_mail");
    await window.click("Yes, file it");
    // Asked for, but then something new begins.
    await window.click("Belongs somewhere else");
    helper.case_find = () =>
      ({ state: "sure", cases: [harbour], by: "ai", reason: "", known: false });
    await window.start("file_attachments");
    await window.click("Yes, file it");
    await window.click("Belongs somewhere else");
    helper.case_find = named(riverside);
    helper.case_remember = () => ({ remembered: true, new: false, reason: "" });
    await window.answer("3715");
    const result = asked("case_remember").map(one => [one.case, one.instead_of]);
    """
    riverside, harbour = "Projects/3715_Riverside", "Projects/3820_Harbour"
    assert run_window(code) == [[riverside, ""], [harbour, ""], [riverside, harbour]]


def test_belongs_elsewhere_leaves_the_other_project_of_this_window():
    code = """
    const window = await openWindow();
    await window.start("file_mail");
    await window.click("Yes, file it");
    helper.case_find = () =>
      ({ state: "sure", cases: [harbour], by: "sender", reason: "", known: true });
    await window.start("file_attachments");
    // Harbour was known before, so nothing is taken out, Riverside neither.
    await window.click("Belongs somewhere else");
    helper.case_find = () => ({ state: "choose", cases: [riverside], reason: "" });
    await window.answer("the other one");
    await window.click("3715 Riverside (Projects)");
    const result = asked("case_remember").map(one => one.instead_of);
    """
    assert run_window(code) == ["", ""]


def test_every_result_has_its_line_and_the_ai_error_is_a_small_one():
    code = """
    helper.folders_choose = () => ({ state: "done", case: riverside, folders: [".", "Plans"],
      ai_error: { code: "ai_timeout", values: {} }, files: [
        place(0, "mail.eml", "."), place(1, "a.pdf", "Plans"), place(2, "b.pdf", "Plans"),
        { file: 3, name: "c.pdf", state: "no_place" },
        { file: 4, name: "logo.png", state: "picture" },
        { file: 5, name: "d.pdf", state: "not_saved" }] });
    helper.put_files = () => [
      { file: 0, name: "mail.eml", to: ".", state: "filed", path: "P/mail.eml" },
      { file: 1, name: "a.pdf", to: "Plans", state: "same", path: "P/Plans/a.pdf" },
      { file: 2, name: "b.pdf", to: "Plans", state: "failed",
        error: { code: "write_failed", values: { reason: "full", path: "P" } } }];
    const window = await openWindow();
    await window.start("file_mail");
    await window.click("Yes, file it");
    const result = window.shown();
    """
    assert run_window(code) == [
        "Filed under 3715 Riverside (Projects)",
        "The AI took too long and was stopped.",
        "+ mail.eml in the project folder",
        "+ a.pdf was already in Plans",
        "! b.pdf not filed: Writing failed (full): P",
        "c.pdf: Where should it go?",
        "<Project folder|Plans>",
        "[File]",
        "logo.png: picture from the text, not filed",
        "! d.pdf: not filed, missing from the mail or could not be read",
        "remembered: the next mail from this sender goes there by itself.",
        "[Belongs somewhere else]",
    ]


def test_double_click_on_a_folder_chosen_by_hand_copies_once():
    code = """
    helper.folders_choose = () => ({ state: "done", case: riverside, folders: [".", "Plans"],
      ai_error: null, files: [{ file: 1, name: "a.pdf", state: "no_place" },
                              { file: 2, name: "b.pdf", state: "no_place" }] });
    const put = helper.put_files;
    helper.put_files = async fields => (await pause(20), put(fields));
    const window = await openWindow();
    await window.start("file_attachments");
    await window.click("Yes, file it");
    window.choose("Plans");
    const button = window.button("File");
    button.click();
    button.click();
    const during = window.shown();
    await pause(100);
    const once = asked("put_files").map(({ files }) => files);
    helper.put_files = () => problem("folder_missing", { folder: "P" });
    await window.click("File");
    const after = window.shown();
    await window.click("Belongs somewhere else");
    const result = { during, once, after, paths: window.shown().slice(3) };
    """
    result = run_window(code)
    assert "~ Filing a.pdf …" in result["during"]
    assert "[Cancel]" not in result["during"]
    assert result["once"] == [[{"file": 1, "to": "Plans"}]]
    # A failure stays with its file; the others remain in view.
    assert "+ 1.x in Plans" in result["after"]
    assert "! b.pdf not filed: The folder “P” cannot be reached." in result["after"]
    assert result["paths"][-1] == "P/Plans"


def test_cancel_is_offered_only_while_the_ai_runs():
    code = """
    const seen = [];
    let window;
    const steps = ["mail_save", "case_find", "folders_choose", "put_files", "case_remember"];
    for (const command of steps) {
      const real = helper[command];
      helper[command] = async fields => {
        await pause(20);
        seen.push([command, window.shown().includes("[Cancel]")]);
        return real(fields);
      };
    }
    window = await openWindow();
    await window.start("file_mail");
    await until(() => window.button("Yes, file it"), "no question");
    await window.click("Yes, file it");
    await until(() => window.button("Belongs somewhere else"), "no result");
    const result = seen;
    """
    assert run_window(code) == [
        ["mail_save", False],
        ["case_find", True],
        ["folders_choose", True],
        ["put_files", False],
        ["case_remember", False],
    ]


def test_after_cancel_nothing_is_remembered():
    code = """
    const choose = helper.folders_choose;
    helper.folders_choose = async fields => (await pause(50), choose(fields));
    const window = await openWindow();
    await window.start("file_mail");
    window.button("Yes, file it").click();
    await pause(20);
    window.button("Cancel").click();
    await pause(100);
    const result = [windows.has(lastWindow), commands().slice(2)];
    """
    assert run_window(code) == [False, ["window: folders_choose"]]


def test_a_failure_to_remember_does_not_hide_what_was_filed():
    code = """
    helper.case_remember = () => problem("folder_missing", { folder: "M" });
    const window = await openWindow();
    await window.start("file_mail");
    await window.click("Yes, file it");
    const result = window.shown();
    """
    assert run_window(code) == [
        "Filed under 3715 Riverside (Projects)",
        "+ 0.x in Letters",
        "not remembered: The folder “M” cannot be reached.",
        "[Belongs somewhere else]",
    ]


def test_a_project_is_remembered_before_a_folder_is_chosen_by_hand():
    code = """
    helper.folders_choose = () => ({ state: "done", case: riverside, folders: [".", "Plans"],
      ai_error: null, files: [{ file: 0, name: "mail.eml", state: "no_place" }] });
    const remember = helper.case_remember;
    let window, during;
    helper.case_remember = fields => (during = window.shown(), remember(fields));
    window = await openWindow();
    await window.start("file_mail");
    await window.click("Yes, file it");
    const result = [during, commands().slice(2), window.shown().at(-2)];
    """
    assert run_window(code) == [
        # Too late for "Cancel".
        ["~ Filing under 3715 Riverside (Projects) …"],
        ["window: folders_choose", "window: case_remember"],
        messages("en")["remembered"],
    ]


def test_copying_goes_on_when_the_window_is_closed():
    code = """
    let finished = false;
    const put = helper.put_files;
    helper.put_files = async fields => { await pause(50); finished = true; return put(fields); };
    const window = await openWindow();
    await window.start("file_mail");
    window.button("Yes, file it").click();
    await pause(20);
    closeWindow(lastWindow);
    await pause(100);
    const result = [commands().at(-1), finished, background];
    """
    assert run_window(code) == ["background: put_files", True, True]


def test_instruction_with_a_question():
    code = """
    helper.instruction_run = ({ dialog }) => dialog.length < 2
      ? { state: "question", question: `When? ${dialog.length}` }
      : { state: "done", drafts: [{ kind: "reply", file: "a.json", to: "Anna", attachments: [] }],
          not_done: [], file: "none", file_now: false };
    const window = await openWindow();
    await window.say("make an appointment");
    const question = window.shown();
    await window.answer("Monday");
    await window.answer("at noon");
    const result = { question, asked: asked("instruction_run"), drafts: window.drafts(),
      stage: window.shown(), answers, text: window.$("instruction").value };
    """
    result = run_window(code)
    dialog = [
        {"question": "When? 0", "answer": "Monday"},
        {"question": "When? 1", "answer": "at noon"},
    ]
    assert result["question"] == ["When? 0", "<>", "[Continue]"]
    assert result["asked"] == [
        {
            "folder": "m1",
            "instruction": "make an appointment",
            "dialog": dialog[:count],
            "may_ask": count < 2,
            "language": "en",
        }
        for count in range(3)
    ]
    assert result["drafts"] == ["+ Reply prepared to Anna", "[Open]"]
    assert result["stage"] == []
    assert result["answers"] == ["a.json"]
    assert result["text"] == ""


def test_with_an_attachment_or_an_open_point_the_user_looks_first():
    code = """
    const reply = { kind: "reply", file: "a.json", to: "Anna", attachments: [] };
    const meeting =
      { kind: "appointment", file: "b.json", title: "Site visit", start: "2026-12-28T10:00" };
    const done = { state: "done", not_done: [], file: "none", file_now: false };
    helper.instruction_run = () => done;
    const window = await openWindow();
    const say = async change => {
      Object.assign(done, { drafts: [], not_done: [] }, change);
      answers.length = 0;
      await window.say("x");
      return [window.drafts(), window.shown(), [...answers]];
    };
    const attached = await say({ drafts: [{ ...reply, attachments: ["P/a.pdf"] }, meeting] });
    const open = await say({ drafts: [reply], not_done: [
      { text: "Paying" }, { code: "file_not_found", values: { name: "b.pdf" } },
      { code: "time_unclear", values: { title: "Visit" } }] });
    const nothing = await say({});
    onAnswer = async () => { throw new Error("not found"); };
    const failed = await say({ drafts: [reply, meeting] });
    const result = { attached, open, nothing, failed };
    """
    result = run_window(code)
    drafts, stage, answers = result["attached"]
    assert drafts[:3] == ["+ Reply prepared to Anna", "Attachment: P/a.pdf", "[Open]"]
    assert drafts[3].startswith("+ Appointment prepared: Site visit, Monday, December 28, 2026")
    assert (stage, answers) == ([], ["b.json"])
    assert result["open"] == [
        [
            "+ Reply prepared to Anna",
            "[Open]",
            "! Not done: Paying",
            "! Not done: File to attach not found: b.pdf",
            "! Not done: Appointment “Visit”: the time is unclear.",
        ],
        [],
        [],
    ]
    assert result["nothing"] == [[], ["! Nothing came of that. Please put it differently."], []]
    drafts, stage, answers = result["failed"]
    assert drafts.count("! not found") == 2
    assert answers == ["a.json", "b.json"]


@pytest.mark.parametrize("now", [True, False])
def test_an_instruction_files_at_once_only_on_the_users_own_words(now):
    code = """
    helper.case_find = () =>
      ({ state: "sure", cases: [riverside], by: "sender", reason: "", known: true });
    helper.instruction_run = () => ({ state: "done", not_done: [], file: "both", file_now: %s,
      drafts: [{ kind: "reply", file: "a.json", to: "Anna", attachments: [] }] });
    const window = await openWindow();
    await window.say("x");
    const first = [window.shown()[0], asked("put_files").length];
    if (!asked("put_files").length) await window.click("File everything");
    const result = { first, then: window.shown()[0], what: asked("folders_choose")[0].what,
      copied: asked("put_files").length, drafts: window.drafts() };
    await window.start("file_mail");
    result.next = window.drafts();
    """
    assert run_window(code % json.dumps(now)) == {
        "first": ["Filed under 3715 Riverside (Projects)", 1] if now else ["[File everything]", 0],
        "then": "Filed under 3715 Riverside (Projects)",
        "what": "both",
        "copied": 1,
        # Still in view next to the result, until something new begins.
        "drafts": ["+ Reply prepared to Anna", "[Open]"],
        "next": [],
    }


NAMED = """
    const known = { state: "sure", cases: [riverside], by: "sender", reason: "", known: true };
    helper.case_find = ({ hint }) =>
      hint ? { state: "sure", cases: [harbour], by: "user", reason: "", known: true } : known;
    const done = { state: "done", not_done: [], file: "mail", file_now: true, drafts: [],
      file_case: "", file_folder: "", file_ask: false };
    helper.instruction_run = () => done;
    const window = await openWindow();
"""


@pytest.mark.parametrize("now", [True, False])
@pytest.mark.parametrize(
    ("case", "folder", "hint"),
    [("3820", "", "3820"), ("3820", "Plans", "3820, Plans"), ("", "Plans", "Plans")],
)
def test_the_target_named_in_the_text_field_counts(now, case, folder, hint):
    code = """
    Object.assign(done, %s);
    await window.say("x");
    if (!done.file_now) await window.click("File mail");
    const result = [window.shown()[0], asked("case_find").map(({ hint }) => hint),
      asked("folders_choose").map(({ case: id, hint, confirmed }) => [id, hint, confirmed]),
      asked("case_remember").map(({ case: id }) => id)];
    """
    target = {"file_now": now, "file_case": case, "file_folder": folder}
    shown, find, choose, remember = run_window(NAMED + code % json.dumps(target))
    one = "Projects/3820_Harbour" if case else "Projects/3715_Riverside"
    name = "3820 Harbour" if case else "3715 Riverside"
    assert shown == f"Filed under {name} (Projects)"
    assert find == [case]
    # Only a named project is a confirmation, a folder is none.
    assert choose == [[one, hint, bool(case)]]
    assert remember == ([one] if case else [])


@pytest.mark.parametrize("now", [True, False])
def test_in_doubt_a_known_sender_is_asked_about(now):
    code = """
    Object.assign(done, { file_ask: true, file_now: %s });
    await window.say("x");
    if (!done.file_now) await window.click("File mail");
    const question = window.shown(), before = asked("folders_choose").length;
    await window.click("Another project");
    await window.answer("3820");
    const filed = window.shown()[0];
    await window.start("file_mail");
    const result = [question, before, filed, window.shown()[0]];
    """
    assert run_window(NAMED + code % json.dumps(now)) == [
        [
            "3715 Riverside (Projects), right?",
            messages("en")["why_sender"],
            "[Yes, file it]",
            "[Another project]",
        ],
        0,
        "Filed under 3820 Harbour (Projects)",
        # The button at the top is not in doubt.
        "Filed under 3715 Riverside (Projects)",
    ]


def test_a_named_folder_outlasts_the_question_about_the_project():
    code = """
    done.file_folder = "Plans";
    known.known = false;
    await window.say("x");
    const question = window.shown()[0];
    await window.click("Yes, file it");
    await window.click("Belongs somewhere else");
    await window.answer("3820");
    await window.start("file_mail");
    await window.click("Yes, file it");
    const result = [question, asked("case_find").map(({ hint }) => hint),
      asked("folders_choose").map(({ hint }) => hint)];
    """
    assert run_window(NAMED + code) == [
        "3715 Riverside (Projects), right?",
        ["", "3820", ""],
        # The button at the top begins something new.
        ["Plans", "3820, Plans", ""],
    ]


def test_enter_starts_and_shift_enter_is_a_new_line():
    code = """
    helper.instruction_run = () => ({ state: "question", question: "?" });
    const window = await openWindow();
    const field = window.$("instruction");
    field.value = "x";
    const counts = [];
    for (const event of [{ shiftKey: true }, { isComposing: true }, {}]) {
      field.fire("keydown", { key: "Enter", ...event });
      await pause();
      counts.push(asked("instruction_run").length);
    }
    const result = counts;
    """
    assert run_window(code) == [0, 0, 1]


def test_handing_over_always_saves_afresh():
    code = """
    helper.mail_save = () => ({ folder: "m1", failed: ["a.pdf"] });
    const window = await openWindow();
    await window.start("file_mail");
    await window.start("file_mail");
    await window.start("hand_over");
    await window.start("hand_over");
    const result = [asked("mail_save").map(({ purpose }) => purpose), window.shown()];
    """
    assert run_window(code) == [
        ["window", "conversation", "conversation"],
        [
            "+ The mail has been handed over.",
            "Now tell your AI: “Take the mail.”",
            "Not saved, missing from the mail or could not be read: a.pdf",
        ],
    ]


def test_an_attachment_missing_from_the_mail_is_not_saved_as_a_file():
    # Detached, deleted or replaced by a link: Thunderbird hands out a placeholder instead.
    code = """
    mails.attachments = 4;
    mails.headers = {
      0: { "x-mozilla-altered": ["AttachmentDetached"] },
      1: { "x-mozilla-external-attachment-url": ["file:///tmp/a"] },
      2: { "x-mozilla-cloud-part": ["cloudFile; url=https://example.com/a"] },
      3: { "content-type": ["a/b"] },
    };
    const window = await openWindow();
    await window.start("hand_over");
    const result = [asked("mail_save")[0].attachments.map(one => [one.name, "content" in one,
      "error" in one]), mails.read.filter(([what]) => what === "attachment").map(([, id]) => id)];
    """
    saved = [["0", False, True], ["1", False, True], ["2", False, True], ["3", True, False]]
    assert run_window(code) == [saved, [1]]


def test_second_click_while_a_mail_is_saved_is_ignored():
    code = """
    let finish;
    helper.mail_save = () => new Promise(resolve => (finish = resolve));
    const window = await openWindow();
    // Not through the disabled button: what counts is that nothing runs twice.
    window.$("file_mail").fire("click");
    window.$("file_mail").fire("click");
    window.$("hand_over").fire("click");
    await pause();
    const during = [asked("mail_save").length, window.$("file_mail").disabled];
    finish({ folder: "m1", failed: [] });
    await pause();
    window.$("file_mail").fire("click");
    await pause();
    const result = [during, asked("mail_save").length, asked("case_find").length];
    """
    assert run_window(code) == [[1, True], 1, 2]


def test_one_window_per_mail_also_after_the_background_page_was_unloaded():
    code = """
    startBackground();
    await Promise.all([clicked.tab({ id: 1 }), clicked.tab({ id: 1 })]);
    const double = [[...windows.keys()], [...focused]];
    stopBackground();
    startBackground();
    await clicked.tab({ id: 1 });
    const restarted = [[...windows.keys()], [...focused]];
    await clicked.tab({ id: 2 });
    const other = [...windows.keys()];
    closeWindow(101);
    await clicked.tab({ id: 1 });
    const closed = [...windows.keys()];
    await clicked.tab({ id: 0 });
    const result = { double, restarted, other, closed, notes };
    """
    assert run_window(code) == {
        "double": [[101], [101]],
        "restarted": [[101], [101, 101]],
        "other": [101, 102],
        "closed": [102, 103],
        "notes": [["Mail assistant", "Please select exactly one mail."]],
    }


def test_a_window_goes_on_with_a_restarted_background_page():
    code = """
    const window = await openWindow();
    await window.start("file_mail");
    stopBackground();
    await window.click("Yes, file it");
    const result = [window.shown()[0], commands().at(-2)];
    """
    assert run_window(code) == ["Filed under 3715 Riverside (Projects)", "background: put_files"]


def test_an_encrypted_mail_is_refused_before_anything_is_read():
    code = """
    Object.assign(mails.encryption, { 1: "success", 2: "fail" });
    const refused = [];
    for (const mail of [1, 2]) {
      const window = await openWindow(mail);
      for (const id of ["file_mail", "file_attachments", "hand_over"]) await window.start(id);
      const blocked = ["file_mail", "file_attachments", "instruction", "go", "hand_over"]
        .every(id => window.$(id).disabled);
      refused.push([window.shown(), blocked]);
      // The background page checks for itself.
      const save = { task: "mail_save", mail, purpose: "window" };
      refused.push((await listeners.get("background")(save)).error);
    }
    const nothing = [mails.read.length, log.length];
    const window = await openWindow(3);
    await window.start("file_mail");
    const result = { refused, nothing, sent: asked("mail_save").length };
    """
    text = messages("en")["mail_encrypted"]
    assert run_window(code) == {
        "refused": [[[f"! {text}"], True], text] * 2,
        "nothing": [0, 0],
        "sent": 1,
    }


@pytest.mark.parametrize(
    ("author", "sent"),
    [
        ("Anna <anna@example.com>", False),
        ("Ben <Ben@Example.com>", True),
        # Any identity of any account.
        ("Office <office@example.com>", True),
        # A missing address is not the user's own.
        ("", False),
    ],
)
def test_a_mail_from_an_own_address_is_reported_as_sent(author, sent):
    code = """
    mails.author = %s;
    accounts.push({ id: "a2", identities: [] }, { id: "a3", identities: [
      { email: "" }, { email: "ben.smith@example.com" }, { email: "OFFICE@example.com" }] });
    const window = await openWindow();
    await window.start("file_mail");
    await window.start("hand_over");
    const result = asked("mail_save").map(({ sent }) => sent);
    """
    assert run_window(code % json.dumps(author)) == [sent, sent]


def test_encryption_is_checked_without_options():
    # With `decrypt: false` a signed mail looks like an encrypted one.
    assert re.findall(r"getFull\((.*?)\)", sources(".js")) == ["mailId"]


@pytest.mark.parametrize(
    "reason",
    ["own_mail", "forwarded", "other_reply_address", "shared_number", "unreadable"],
)
def test_why_a_case_was_not_remembered(reason):
    code = """
    helper.case_remember = () => ({ remembered: false, new: false, reason: %s });
    const window = await openWindow();
    await window.start("file_mail");
    await window.click("Yes, file it");
    const result = window.shown().at(-2);
    """
    assert run_window(code % json.dumps(reason)) == messages("en")[f"not_remembered_{reason}"]


def test_sender_of_several_projects_is_not_promised_an_automatic_filing():
    code = """
    helper.case_remember = () => ({ remembered: true, new: true, reason: "", several: true });
    const window = await openWindow();
    await window.start("file_mail");
    await window.click("Yes, file it");
    const result = window.shown().at(-2);
    """
    assert run_window(code) == messages("en")["remembered_several"]


@pytest.mark.parametrize(
    "language, texts",
    [
        (
            "de",
            {
                "remembered_several": "gemerkt: Dieser Absender gehört zu mehreren Projekten, "
                "darum entscheidet künftig der Inhalt der Mail. Ist er nicht eindeutig, wird "
                "gefragt.",
                "not_remembered_own_mail": "nicht gemerkt, weil die Mail von Ihnen selbst stammt.",
                "not_remembered_forwarded": "nicht gemerkt, weil die Mail weitergeleitet ist.",
                "not_remembered_other_reply_address": "nicht gemerkt, weil die Antwort an eine "
                "andere Adresse geht.",
            },
        ),
        (
            "en",
            {
                "remembered_several": "remembered: this sender belongs to several projects, so "
                "from now on the content of the mail decides. If it is not clear, you are asked.",
                "not_remembered_own_mail": "not remembered, because the mail is from you.",
                "not_remembered_forwarded": "not remembered, because the mail was forwarded.",
                "not_remembered_other_reply_address": "not remembered, because the reply goes to "
                "another address.",
            },
        ),
        (
            "es",
            {
                "remembered_several": "recordado: este remitente pertenece a varios proyectos, "
                "por eso a partir de ahora decide el contenido del correo. Si no está claro, se "
                "pregunta.",
                "not_remembered_own_mail": "no recordado, porque el correo lo enviaste tú.",
                "not_remembered_forwarded": "no recordado, porque el correo es reenviado.",
                "not_remembered_other_reply_address": "no recordado, porque la respuesta va a "
                "otra dirección.",
            },
        ),
    ],
)
def test_what_is_said_about_the_mail_memory(language, texts):
    said = messages(language)
    assert {key: said.get(key) for key in texts} == texts
    assert "not_remembered_not_own" not in said


def test_buttons_cannot_be_clicked_while_something_runs():
    code = """
    helper.instruction_run = () => ({ state: "done", not_done: [], file: "mail", file_now: true,
      drafts: [{ kind: "reply", file: "a.json", to: "Anna", attachments: ["P/a.pdf"] }] });
    helper.folders_choose = () => ({ state: "done", case: riverside, folders: ["Plans"],
      ai_error: null, files: [{ file: 1, name: "a.pdf", state: "no_place" },
                              { file: 2, name: "b.pdf", state: "no_place" }] });
    const find = helper.case_find, put = helper.put_files;
    helper.case_find = async fields => (await pause(60), find(fields));
    helper.put_files = async fields => (await pause(60), put(fields));
    const window = await openWindow();
    const off = () => window.buttons().filter(one => one.disabled).map(one => one.textContent);
    await window.say("x");
    const searching = off();
    await pause(60);
    const asking = off();
    await window.click("Yes, file it");
    const choosing = off();
    window.button("File").click();
    await pause(20);
    const copying = off();
    await pause(100);
    const result = { searching, asking, choosing, copying, after: off() };
    """
    assert run_window(code) == {
        # "Cancel" stays usable.
        "searching": ["Open"],
        "asking": [],
        "choosing": [],
        "copying": ["Open", "File", "Belongs somewhere else"],
        "after": [],
    }


def test_opening_a_mail_shows_that_it_is_being_read():
    code = """
    let finish;
    mails.wait = new Promise(resolve => (finish = resolve));
    const window = await openWindow();
    const during = window.shown();
    finish();
    await pause();
    const result = [during, window.shown(), window.$("file_mail").disabled];
    """
    assert run_window(code) == [["~ Reading the mail …"], [], False]


def test_a_lost_helper_is_reported_and_started_again():
    code = """
    const real = { ...helper };
    helper.case_find = () => LOST;
    const window = await openWindow();
    await window.start("file_mail");
    const lost = window.shown();
    helper.case_find = real.case_find;
    await window.start("file_mail");
    const again = window.shown()[0];
    helper.put_files = () => LOST;
    await window.click("Yes, file it");
    const result = [lost, again, window.shown()];
    """
    missing = [f"! {messages('en')['helper_missing']}"]
    assert run_window(code) == [missing, "3715 Riverside (Projects), right?", missing]


@pytest.mark.parametrize("then", ["open", "closed", "opened again"])
def test_a_failed_copy_is_notified_only_if_its_window_is_closed(then):
    code = """
    const files = [place(1, "a.pdf", "Plans"), place(2, "b.pdf", "Plans")];
    helper.folders_choose = () =>
      ({ state: "done", case: riverside, folders: ["Plans"], ai_error: null, files: [...files] });
    const results = [
      () => [{ file: 1, name: "a.pdf", to: "Plans", state: "filed", path: "P" },
        { file: 2, name: "b.pdf", to: "Plans", state: "failed",
          error: { code: "folder_missing", values: { folder: "P" } } }],
      () => problem("case_unknown", { case: "C" }),
      () => files.map(({ file, name, to }) => ({ file, name, to, state: "filed", path: "P" })),
    ];
    for (const [index, put] of results.entries()) {
      helper.put_files = async () => (await pause(60), put());
      const window = await openWindow(index + 1);
      await window.start("file_mail");
      window.button("Yes, file it").click();
      await pause(20);
      if (%s !== "open") closeWindow(lastWindow);
      if (%s === "opened again") clicked.tab({ id: index + 1 });
      await pause(120);
    }
    const [first] = asked("put_files");
    const result = [notes, Object.keys(first.files[0]), Object.keys(first)];
    """
    notes, file_fields, fields = run_window(code.replace("%s", json.dumps(then)))
    reasons = ["The folder “P” cannot be reached.", messages("en")["error_case_unknown"]]
    unknown = reasons[1].replace("{case}", "C")
    expected = [
        ["Mail assistant", f"b.pdf not filed: {reasons[0]}"],
        ["Mail assistant", f"a.pdf not filed: {unknown}\nb.pdf not filed: {unknown}"],
    ]
    assert notes == ([] if then == "open" else expected)
    # The helper gets what the table of commands names, nothing else.
    assert (file_fields, sorted(fields)) == (["file", "to"], ["case", "files", "folder"])


@pytest.mark.parametrize("then", ["open", "closed", "opened again"])
def test_a_failed_handover_is_notified_only_if_its_window_is_closed(then):
    code = """
    helper.mail_save = async () => (await pause(60), problem("too_large"));
    const window = await openWindow();
    for (const id of ["hand_over", "file_mail"]) {
      const again = id === "file_mail" ? await openWindow(2) : window;
      again.$(id).click();
      await pause(20);
      if (%s !== "open") closeWindow(lastWindow);
      if (%s === "opened again") clicked.tab({ id: 1 });
      await pause(120);
    }
    const result = [asked("mail_save").map(({ purpose }) => purpose), notes, window.shown()];
    """
    purposes, notes, shown = run_window(code.replace("%s", json.dumps(then)))
    assert purposes == ["conversation", "window"]
    reason = messages("en")["error_too_large"]
    # Saving for the window itself is only the beginning of something it can no longer do.
    expected = [["Mail assistant", f"The mail has not been handed over: {reason}"]]
    assert notes == ([] if then == "open" else expected)
    assert shown == [f"! {reason}"]


def test_settings_page():
    page = (ADDON / "settings.html").read_text("utf-8")
    known = {
        "HELPER_VERSION": VERSION,
        "TEXTS": messages("en"),
        "IDS": re.findall(r'\bid="(\w+)"', page),
    }
    code = """
    const found = { mails: "M", answers: "A", keep_days: 30, setup: "S", ai: "claude",
      ai_program: "C", ai_model: "sonnet" };
    helper.settings_read = () => ({ ...found });
    helper.settings_write = fields => ({ ...found, ...fields, ai_program: "O", ai_model: "" });
    const document = new Page(IDS);
    startSettings(document, browserOf("settings"));
    const $ = id => document.getElementById(id);
    await pause();
    const values = () =>
      ["mails", "answers_folder", "setup", "ai", "ai_program", "ai_model", "keep_days"]
        .map(id => $(id).value);
    const read = [values(), !!$("advanced").open];
    $("ai").value = "opencode";
    $("ai").fire("change");
    const changed = values().slice(3, 6);
    $("keep_days").valueAsNumber = 7;
    $("settings").fire("submit");
    await pause();
    const written = [asked("settings_write"), values(), $("advanced").open,
      $("status").textContent, $("status").className];
    helper.settings_write = () => problem("file_missing", { path: "S" });
    $("settings").fire("submit");
    await pause();
    const failed = [lines($("status")), $("no_setup").textContent];
    helper.settings_write = fields => ({ ...found, ...fields, setup: "" });
    $("settings").fire("submit");
    await pause();
    const without = [$("status").textContent, $("no_setup").textContent];
    const result = { read, changed, written, failed, without };
    """
    result = run_node(
        *(f"const {name} = {json.dumps(value)};" for name, value in known.items()),
        WORLD,
        "function startSettings(document, browser) {",
        scripts("common.js", "settings.js"),
        "}",
        code,
    )
    fields = {"mails": "M", "answers": "A", "keep_days": 7, "setup": "S"}
    assert result == {
        "read": [["M", "A", "S", "claude", "C", "sonnet", 30], False],
        "changed": ["opencode", "", ""],
        "written": [
            [{**fields, "ai": "opencode", "ai_program": "", "ai_model": ""}],
            ["M", "A", "S", "opencode", "O", "", 7],
            # Something was not found.
            True,
            "Saved, both folders exist.",
            "good",
        ],
        "failed": [["! The file “S” does not exist. Please check the path."], ""],
        "without": ["Saved, both folders exist.", messages("en")["settings_no_setup"]],
    }
