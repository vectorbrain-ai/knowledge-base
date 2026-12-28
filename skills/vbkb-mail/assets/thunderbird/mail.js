"use strict";

const $ = id => document.getElementById(id);
const stage = $("stage");
const drafts = $("drafts");
const instruction = $("instruction");
const mailId = Number(new URLSearchParams(location.search).get("mail"));
let attachmentCount = 0;
let saved, helper;
// The cases this window has newly noted for the sender.
const noted = new Set();
// The case the user has just called wrong; the next confirmation takes it out if it is in `noted`.
let wrong = "";
// The folder named in the text field. It holds until something new begins, whatever the project.
let namedFolder = "";

// ---- Helper

// Through the connection of this window: closing the window ends a running AI.
async function ask(command, fields = {}) {
  if (!helper?.open) {
    helper = connectHelper();
  }
  return helper.ask(command, { folder: saved.folder, ...fields });
}

// Through the background page, which goes on when this window is closed.
async function inBackground(task, fields) {
  const reply = await browser.runtime.sendMessage({ task, ...fields });
  if (!reply?.ok) {
    throw new Error(reply?.error ?? t("helper_missing"));
  }
  return reply.ok;
}

// `files`: `[{ file, name, to }]`. The window ID tells whether this window still shows the result.
async function copy(one, files) {
  const { id: windowId } = await browser.windows.getCurrent();
  const where = { folder: saved.folder, case: one.id };
  return inBackground("put_files", { mail: mailId, windowId, where, files });
}

async function save(purpose) {
  const { id: windowId } = await browser.windows.getCurrent();
  saved = await inBackground("mail_save", { mail: mailId, windowId, purpose });
}

async function saveOnce() {
  if (!saved) {
    show(line(t("mail_reading"), "busy"));
    await save("window");
  }
}

// ---- What the window shows

function line(text, className = "") {
  const element = document.createElement("p");
  element.className = className;
  element.textContent = text;
  return element;
}

function small(text) {
  const element = document.createElement("small");
  element.textContent = text;
  return element;
}

function button(text, action, className = "") {
  const element = document.createElement("button");
  element.className = className;
  element.textContent = text;
  element.addEventListener("click", () => run(action));
  element.disabled = running;
  return element;
}

function row(...buttons) {
  const element = document.createElement("div");
  element.className = "row";
  element.append(...buttons);
  return element;
}

function show(...elements) {
  stage.replaceChildren(...elements);
}

// While the AI is running. Copying cannot be cancelled.
function showCancellable(text) {
  const cancel = document.createElement("button");
  cancel.textContent = t("cancel");
  // Not through `run`, which is busy now.
  cancel.addEventListener("click", () => window.close());
  show(line(text, "busy"), row(cancel));
}

function setStart(enabled) {
  for (const id of ["file_mail", "file_attachments", "instruction", "go", "hand_over"]) {
    $(id).disabled = !enabled;
  }
  $("file_attachments").disabled ||= !attachmentCount;
}

// The buttons below the start; "cancel" comes later and stays usable.
function setButtons(enabled) {
  for (const area of [drafts, stage]) {
    for (const element of area.querySelectorAll("button")) {
      element.disabled = !enabled;
    }
  }
}

let ready = false;
let running = false;

// One thing at a time: a double click must not start anything twice.
async function run(action) {
  if (running) {
    return;
  }
  running = true;
  const focused = document.activeElement;
  setStart(false);
  setButtons(false);
  try {
    await action();
  } catch (error) {
    console.error(error);
    show(line(error.message, "error"));
  } finally {
    running = false;
    setStart(ready);
    setButtons(true);
    if (drafts.contains(focused) || stage.contains(focused)) {
      // Disabling the button may have taken it away.
      focused.focus({ preventScroll: true });
    } else if (document.activeElement === document.body) {
      // What had the focus is gone; the next Tab goes to what is shown now.
      stage.focus({ preventScroll: true });
    }
  }
}

// For the buttons at the top: something new begins.
function begin(action) {
  return run(() => {
    drafts.replaceChildren();
    namedFolder = "";
    wrong = "";
    return action();
  });
}

function askText(question, action) {
  const form = document.createElement("form");
  const label = document.createElement("label");
  label.textContent = question;
  const input = document.createElement("input");
  label.append(input);
  const go = document.createElement("button");
  go.textContent = t("continue");
  form.append(label, go);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const text = input.value.trim();
    if (text) {
      run(() => action(text));
    }
  });
  setTimeout(() => input.focus());
  return form;
}

// From the ID, which is unique: an offer and a project may have the same number and name.
function caseName({ id }) {
  const [type, folder] = id.split("/");
  return `${folder.replaceAll("_", " ")} (${type})`;
}

// ---- Filing

function whyText({ by, reason }) {
  return { sender: t("why_sender"), number: t("why_number") }[by] ?? reason;
}

function notRememberedText(reason) {
  return {
    own_mail: t("not_remembered_own_mail"),
    forwarded: t("not_remembered_forwarded"),
    other_reply_address: t("not_remembered_other_reply_address"),
    shared_number: t("not_remembered_shared_number"),
    unreadable: t("not_remembered_unreadable"),
  }[reason];
}

// `helped`: the user has already described the case once; after that they choose from the list.
// `inDoubt`: the user may have meant another case than the known one, so ask.
async function fileAway(what, hint = "", helped = false, inDoubt = false) {
  await saveOnce();
  showCancellable(t("case_searching"));
  let found;
  try {
    found = await ask("case_find", { hint, language: t("language") });
  } catch (error) {
    const canChoose = ["mail_unreadable", "folder_missing"].includes(error.code);
    if (!canChoose && !error.code?.startsWith("ai_")) {
      throw error;
    }
    return chooseFromAll(what, line(error.message, "error"));
  }
  const [first] = found.cases;
  if (found.state === "sure") {
    if (hint) {
      // The user has just said it; asking again would only be a nuisance.
      return confirmed(what, first, hint);
    }
    if (found.known && !inDoubt) {
      return putAway(what, first, whyText(found), hint, false);
    }
    return show(
      line(t("case_right", { case: caseName(first) }), "title"),
      small(whyText(found)),
      row(button(t("yes_file"), () => confirmed(what, first, hint), "big"), otherCase(what, helped))
    );
  }
  if (found.state === "choose") {
    return show(
      line(t("which_of_these"), "title"),
      ...found.cases.map(one => button(caseName(one), () => confirmed(what, one, hint), "choice")),
      row(otherCase(what, helped)),
      small(found.reason)
    );
  }
  return describeCase(what, helped, t("case_unclear"), small(found.reason));
}

function otherCase(what, helped) {
  return button(t("other_case"), () => describeCase(what, helped, t("which_case")));
}

function describeCase(what, helped, question, ...more) {
  if (helped) {
    return chooseFromAll(what);
  }
  show(askText(question, text => fileAway(what, text, true)), ...more);
}

async function chooseFromAll(what, ...before) {
  const ids = await ask("case_list");
  if (!ids.length) {
    return show(line(t("error_no_cases"), "error"));
  }
  const label = document.createElement("label");
  label.textContent = t("choose_case");
  const select = document.createElement("select");
  select.append(...ids.map(id => new Option(caseName({ id }), id)));
  label.append(select);
  const file = () => confirmed(what, { id: select.value }, "");
  show(...before, label, small(t("not_listed")), row(button(t("file"), file, "big")));
}

function confirmed(what, one, hint) {
  return putAway(what, one, null, hint, true);
}

// Notes the case for the sender and returns what the result says about it.
async function remember(one) {
  try {
    const { remembered, new: isNew, reason, several } = await ask("case_remember", {
      case: one.id,
      instead_of: noted.has(wrong) ? wrong : "",
    });
    wrong = "";
    if (isNew) {
      noted.add(one.id);
    }
    const note = several ? t("remembered_several") : t("remembered");
    return remembered ? note : notRememberedText(reason);
  } catch (error) {
    // Only here: files may already be in the case, so the result must be shown.
    console.error(error);
    return t("not_remembered", { reason: error.message });
  }
}

// `why`: why this case; null if the user has just chosen it, then it is noted for the sender.
// `sure`: the user named or confirmed the case.
async function putAway(what, one, why, hint, sure) {
  const progress = t("filing_under", { case: caseName(one) });
  showCancellable(progress);
  const chosen = await ask("folders_choose", {
    case: one.id,
    what,
    hint: [hint, namedFolder].filter(Boolean).join(", "),
    confirmed: sure,
  });
  if (chosen.state === "doubt") {
    return show(
      line(t("case_doubtful", { case: caseName(one) }), "title"),
      row(
        button(t("yes_file_there"), () => putAway(what, one, why, hint, true), "big"),
        otherCase(what, false)
      )
    );
  }
  const files = chosen.files.filter(({ state }) => state === "place");
  // From here on nothing can be cancelled.
  show(line(progress, "busy"));
  if (files.length) {
    for (const result of await copy(one, files)) {
      chosen.files[chosen.files.findIndex(({ file }) => file === result.file)] = result;
    }
  }
  // Only now: after "cancel" nothing may be noted.
  showFiled(what, chosen, why ?? (await remember(one)));
}

function showFiled(what, { case: one, files, folders, ai_error: aiError }, why) {
  // For "belongs elsewhere": the copies the user has to delete.
  const paths = [];
  const lines = files.map(entry => {
    switch (entry.state) {
      case "picture":
        return small(t("picture_skipped", entry));
      case "not_saved":
        return line(t("attachment_not_read", entry), "error");
      case "no_place":
        return choosePlace(entry, one, folders, paths);
      default:
        return showCopied(entry, paths);
    }
  });
  const values = { case: caseName(one) };
  const filed = files.some(({ state }) => state === "filed" || state === "same");
  show(
    line(filed ? t("filed_under", values) : t("case_title", values), "title"),
    ...(aiError ? [small(errorText(aiError))] : []),
    ...lines,
    small(why),
    button(t("wrong_case"), () => describeWrong(what, one, paths), "link")
  );
}

function showCopied(result, paths) {
  const { state, name, to: folder } = result;
  if (state === "failed") {
    return line(t("not_filed", { name, reason: errorText(result.error) }), "error");
  }
  if (state === "same") {
    const text = folder === "." ? t("already_in_case", { name }) : t("already_in", { name, folder });
    return line(text, "good");
  }
  paths.push(result.path);
  return line(folder === "." ? t("filed_in_case", { name }) : t("filed_in", { name, folder }), "good");
}

function choosePlace({ file, name }, one, folders, paths) {
  const element = document.createElement("div");
  element.className = "choose";
  const label = document.createElement("label");
  label.textContent = t("which_folder", { name });
  const select = document.createElement("select");
  select.append(
    ...folders.map(folder => new Option(folder === "." ? t("case_folder") : folder, folder))
  );
  label.append(select);
  const put = async () => {
    // The button is gone before the second half of a double click.
    element.replaceChildren(line(t("filing_file", { name }), "busy"));
    try {
      const [result] = await copy(one, [{ file, name, to: select.value }]);
      element.replaceChildren(showCopied(result, paths));
    } catch (error) {
      // Only here: the other files stay in view.
      console.error(error);
      element.replaceChildren(line(t("not_filed", { name, reason: error.message }), "error"));
    }
  };
  element.append(label, row(button(t("file"), put)));
  return element;
}

function describeWrong(what, one, paths) {
  wrong = one.id;
  describeCase(
    what,
    false,
    t("which_case"),
    ...(paths.length ? [small(t("delete_wrong_copies")), ...paths.map(small)] : [])
  );
}

// ---- Text field

async function instruct(text, dialog = []) {
  await saveOnce();
  showCancellable(t("ai_working"));
  const done = await ask("instruction_run", {
    instruction: text,
    dialog,
    may_ask: dialog.length < 2,
    language: t("language"),
  });
  if (done.state === "question") {
    const { question } = done;
    return show(askText(question, answer => instruct(text, [...dialog, { question, answer }])));
  }
  instruction.value = "";
  const missing = done.not_done.map(entry =>
    line(t("not_done", { text: entry.text ?? errorText(entry) }), "error")
  );
  const cards = done.drafts.map(showDraft);
  drafts.replaceChildren(...cards.map(({ element }) => element), ...missing);
  show();
  // With an attachment or an open point the user looks first and then clicks.
  if (!missing.length) {
    for (const [index, { attachments }] of done.drafts.entries()) {
      if (!attachments?.length) {
        await cards[index].open();
      }
    }
  }
  if (done.file === "attachments" && !attachmentCount) {
    return show(line(t("no_attachments"), "error"));
  }
  if (done.file !== "none") {
    namedFolder = done.file_folder;
    // As a hint only the project: with one, the case found counts as confirmed.
    const file = () => fileAway(done.file, done.file_case, false, done.file_ask);
    // Only the user's own words file at once; otherwise it might be the mail that asks for it.
    if (done.file_now) {
      return file();
    }
    const label = {
      mail: t("file_mail"),
      attachments: t("file_attachments"),
      both: t("file_both"),
    }[done.file];
    return show(row(button(label, file, "big")));
  }
  if (!cards.length && !missing.length) {
    show(line(t("nothing_done"), "error"));
  }
}

function showDraft(draft) {
  const element = document.createElement("div");
  const problem = line("", "error");
  const open = async () => {
    problem.textContent = "";
    try {
      await openAnswer(draft.file);
    } catch (error) {
      // Only here: the other drafts stay in view.
      console.error(error);
      problem.textContent = error.message;
    }
  };
  if (draft.kind === "appointment") {
    const time = startText(draft.start);
    element.append(line(t("appointment_ready", { title: draft.title, time }), "good"));
  } else {
    element.append(
      line(t("reply_ready", draft), "good"),
      ...draft.attachments.map(path => small(t("attachment", { path })))
    );
  }
  element.append(problem, row(button(t("open"), open)));
  return { element, open };
}

// ---- Start

$("file_mail").addEventListener("click", () => begin(() => fileAway("mail")));
$("file_attachments").addEventListener("click", () => begin(() => fileAway("attachments")));
$("form").addEventListener("submit", event => {
  event.preventDefault();
  const text = instruction.value.trim();
  if (text) {
    begin(() => instruct(text));
  }
});
instruction.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("form").requestSubmit();
  }
});
$("hand_over").addEventListener("click", () =>
  begin(async () => {
    show(line(t("mail_handing_over"), "busy"));
    // Always fresh: "take the mail" takes the newest one.
    await save("conversation");
    const { failed } = saved;
    show(
      line(t("mail_handed_over"), "good"),
      line(t("say_take_the_mail")),
      ...(failed.length ? [small(t("attachments_failed", { names: failed.join(", ") }))] : [])
    );
  })
);

// The background page may have been restarted and asks which window shows a mail.
browser.runtime.onMessage.addListener(({ isOpen }) =>
  isOpen === mailId ? browser.windows.getCurrent().then(({ id }) => id) : undefined
);

run(async () => {
  const mail = await browser.messages.get(mailId);
  $("subject").textContent = mail.subject;
  $("from").textContent = mail.author;
  // Thunderbird may have to fetch the mail from the server first.
  show(line(t("mail_reading"), "busy"));
  await refuseEncrypted(mailId);
  attachmentCount = (await browser.messages.listAttachments(mailId)).length;
  $("file_attachments").textContent = attachmentCount
    ? t("file_attachments_count", { count: attachmentCount })
    : t("no_attachments");
  show();
  ready = true;
});
