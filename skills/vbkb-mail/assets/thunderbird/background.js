"use strict";

async function toBase64(file) {
  return new Uint8Array(await file.arrayBuffer()).toBase64();
}

async function readAttachments(mail) {
  const attachments = [];
  for (const { name, contentType, partName } of await browser.messages.listAttachments(mail.id)) {
    const attachment = { name, type: contentType };
    try {
      const file = await browser.messages.getAttachmentFile(mail.id, partName);
      attachment.content = await toBase64(file);
    } catch (error) {
      // The attachment is still part of `mail.eml`.
      console.error(error);
      attachment.error = error.message;
    }
    attachments.push(attachment);
  }
  return attachments;
}

async function saveMail(mail) {
  const id = mail.headerMessageId ?? "";
  return askHelper("mail_save", {
    header: {
      // `md5:` is Thunderbird's stand-in for a missing ID; the helper rejects a mail without one.
      message_id: id.startsWith("md5:") ? "" : id,
      subject: mail.subject ?? "",
      from: mail.author ?? "",
      to: mail.recipients,
      cc: mail.ccList,
      date: mail.date?.toJSON() ?? "",
    },
    eml: await toBase64(await browser.messages.getRaw(mail.id, { data_format: "File" })),
    attachments: await readAttachments(mail),
  });
}

function notify(title, message) {
  return browser.notifications.create({
    type: "basic",
    iconUrl: browser.runtime.getURL("icon.svg"),
    title,
    message,
  });
}

// IDs of the mails being saved: a double click must not save one twice.
const saving = new Set();

browser.messageDisplayAction.onClicked.addListener(async tab => {
  try {
    const { messages } = await browser.messageDisplay.getDisplayedMessages(tab.id);
    if (messages.length !== 1) {
      throw new Error(t("select_one_mail"));
    }
    const [mail] = messages;
    if (saving.has(mail.id)) {
      return;
    }
    saving.add(mail.id);
    // A small mail is saved before the second click comes, so its ID stays a little longer.
    const { folder, failed } = await saveMail(mail).finally(() =>
      setTimeout(() => saving.delete(mail.id), 500)
    );
    const lines = [folder];
    if (failed.length) {
      lines.push(t("attachments_failed", { names: failed.join(", ") }));
    }
    await notify(t("mail_saved"), lines.join("\n"));
  } catch (error) {
    console.error(error);
    await notify(t("mail_not_saved"), error.message);
  }
});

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
