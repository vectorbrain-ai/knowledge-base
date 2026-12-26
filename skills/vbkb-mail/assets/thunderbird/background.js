"use strict";

function notify(title, message) {
  return browser.notifications.create({
    type: "basic",
    iconUrl: browser.runtime.getURL("icon.svg"),
    title,
    message,
  });
}

// Mail ID -> promise of the ID of its window: a second click brings it to the front.
const windows = new Map();

// Asks the windows themselves: Thunderbird unloads this page when it is idle, and the map is lost.
async function openWindowOf(mailId) {
  try {
    return await browser.runtime.sendMessage({ isOpen: mailId });
  } catch {
    // No window is open at all.
  }
}

async function showWindow(mailId, before) {
  try {
    const open = (await before) ?? (await openWindowOf(mailId));
    await browser.windows.update(open, { focused: true });
    return open;
  } catch {
    // Not open, or closed again.
  }
  const url = `mail.html?mail=${mailId}`;
  return (await browser.windows.create({ type: "popup", url, width: 500, height: 540 })).id;
}

browser.messageDisplayAction.onClicked.addListener(async tab => {
  try {
    const { messages } = await browser.messageDisplay.getDisplayedMessages(tab.id);
    if (messages.length !== 1) {
      throw new Error(t("select_one_mail"));
    }
    const [{ id }] = messages;
    // Noted before the window is there: a double click must not open two.
    const shown = showWindow(id, windows.get(id));
    windows.set(id, shown);
    await shown;
  } catch (error) {
    console.error(error);
    await notify(t("app_name"), error.message);
  }
});

// A connection, unlike a single message, keeps Thunderbird from unloading this page meanwhile.
async function askConnected(command, fields) {
  const helper = connectHelper();
  try {
    return await helper.ask(command, fields);
  } finally {
    helper.close();
  }
}

// The window shows what failed; if it was closed meanwhile, the user would take it for done.
async function notifyIfClosed({ mail, windowId }, message) {
  if ((await openWindowOf(mail)) !== windowId) {
    await notify(t("app_name"), message);
  }
}

async function saveMail({ purpose, ...from }) {
  try {
    return await askConnected("mail_save", await readMail(from.mail, purpose));
  } catch (error) {
    if (purpose === "conversation") {
      await notifyIfClosed(from, t("not_handed_over", { reason: error.message }));
    }
    throw error;
  }
}

async function putFiles({ where, files, ...from }) {
  const report = async failed => {
    if (failed.length) {
      await notifyIfClosed(from, failed.map(values => t("not_filed", values)).join("\n"));
    }
  };
  let results;
  try {
    results = await askConnected("put_files", {
      ...where,
      files: files.map(({ file, to }) => ({ file, to })),
    });
  } catch (error) {
    await report(files.map(({ name }) => ({ name, reason: error.message })));
    throw error;
  }
  const failed = results.filter(({ state }) => state === "failed");
  if (failed.length) {
    console.error(JSON.stringify(failed));
  }
  await report(failed.map(({ name, error }) => ({ name, reason: errorText(error) })));
  return results;
}

// What has to reach its end even if the window is closed.
const tasks = {
  mail_save: saveMail,
  put_files: putFiles,
};

browser.runtime.onMessage.addListener(({ task, ...fields }) =>
  tasks[task]?.(fields).then(
    ok => ({ ok }),
    error => {
      console.error(error);
      return { error: error.message };
    }
  )
);

browser.action.onClicked.addListener(() =>
  browser.windows.create({ type: "popup", url: "answers.html", width: 620, height: 420 })
);

browser.runtime.onInstalled.addListener(async () => {
  try {
    if ((await askHelper("settings_read")).configured) {
      return;
    }
  } catch {
    // The settings page shows the reason.
  }
  await browser.runtime.openOptionsPage();
});
