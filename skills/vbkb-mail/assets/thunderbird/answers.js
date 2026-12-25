"use strict";

const status = document.getElementById("status");
const list = document.getElementById("answers");
let opening = false;

async function findMail(headerMessageId) {
  // The same mail can be in several folders; the copy in an inbox tells who received it.
  // The first page of a search is enough: it is empty only if nothing was found at all.
  for (const { id } of await browser.folders.query({ specialUse: ["inbox"] })) {
    const { messages } = await browser.messages.query({ headerMessageId, folderId: id });
    if (messages.length) {
      return messages[0];
    }
  }
  return (await browser.messages.query({ headerMessageId })).messages[0];
}

// The own address the mail was sent to, otherwise the account's default identity.
async function findIdentity(mail) {
  const accounts = await browser.accounts.list(false);
  const account = accounts.find(({ id }) => id === mail.folder?.accountId);
  const recipients = [...mail.recipients, ...mail.ccList, ...mail.bccList];
  const parsed = await Promise.all(
    recipients.map(text => browser.messengerUtilities.parseMailboxString(text))
  );
  const addresses = new Set(parsed.flat().map(({ email }) => email?.toLowerCase()));
  const received = ({ email }) => addresses.has(email.toLowerCase());
  return (
    account?.identities.find(received) ??
    accounts.flatMap(({ identities }) => identities).find(received) ??
    account?.identities[0]
  );
}

async function fetchAttachments(file, count) {
  const files = [];
  if (!count) {
    return files;
  }
  // One connection for all parts: starting the helper for each one takes much longer.
  const port = browser.runtime.connectNative(HELPER);
  let waiting;
  port.onMessage.addListener(reply => waiting.resolve(reply));
  port.onDisconnect.addListener(() => waiting.reject(new Error(t("helper_missing"))));
  const read = async (index, offset) => {
    waiting = Promise.withResolvers();
    port.postMessage({ command: "attachment_read", file, index, offset });
    return unpack(await waiting.promise);
  };

  try {
    for (let index = 0; index < count; index++) {
      const parts = [];
      let received = 0;
      let size, part, bytes;
      do {
        part = await read(index, received);
        size ??= part.size;
        bytes = Uint8Array.fromBase64(part.content);
        parts.push(bytes);
        received += bytes.length;
      } while (bytes.length && received < part.size);
      if (received !== size || part.size !== size) {
        throw new Error(t("attachment_incomplete", { name: part.name }));
      }
      files.push(new File(parts, part.name));
    }
  } finally {
    port.disconnect();
  }
  return files;
}

// Text nodes only: nothing in the answer can act as HTML.
function toParagraphs(doc, text) {
  return text.split(/\n{2,}/).map(block => {
    const paragraph = doc.createElement("p");
    block.split("\n").forEach((line, index) => {
      if (index) {
        paragraph.append(doc.createElement("br"));
      }
      paragraph.append(line);
    });
    return paragraph;
  });
}

// Setting a body replaces everything, so quote and signature are read and written back.
async function insertText(tabId, answerText) {
  const text = answerText.replace(/\r\n?/g, "\n").trim();
  const { isPlainText, plainTextBody, body } = await browser.compose.getComposeDetails(tabId);
  if (isPlainText) {
    await browser.compose.setComposeDetails(tabId, {
      plainTextBody: `${text}\n\n${plainTextBody}`,
    });
    return;
  }
  const doc = new DOMParser().parseFromString(body, "text/html");
  doc.body.prepend(...toParagraphs(doc, text), doc.createElement("br"));
  await browser.compose.setComposeDetails(tabId, { body: doc.documentElement.outerHTML });
}

async function openReply(file, answer) {
  const attachments = await fetchAttachments(file, answer.attachments.length);
  const mail = await findMail(answer.message_id);
  if (!mail) {
    throw new Error(t("mail_not_found"));
  }
  const identityId = (await findIdentity(mail))?.id;
  const { id } = await browser.compose.beginReply(
    mail.id,
    answer.reply_all ? "replyToAll" : "replyToSender",
    identityId ? { identityId } : {}
  );
  // Before the text: if one fails, no finished-looking reply without it is left open.
  for (const attachment of attachments) {
    await browser.compose.addAttachment(id, { file: attachment });
  }
  await insertText(id, answer.text);
}

async function openAppointment(file) {
  const { content } = await askHelper("appointment_read", { file });
  const message = new File([Uint8Array.fromBase64(content)], "appointment.eml", {
    type: "message/rfc822",
  });
  await browser.messageDisplay.open({ file: message, location: "window" });
}

async function openAnswer(file) {
  const answer = await askHelper("answer_read", { file });
  await (answer.kind === "appointment" ? openAppointment(file) : openReply(file, answer));
}

function startText(start) {
  const allDay = !start.includes("T");
  // Without a time, `Date` would take the day as UTC.
  return new Date(allDay ? `${start}T00:00` : start).toLocaleString(t("language"), {
    dateStyle: "full",
    ...(allDay ? {} : { timeStyle: "short" }),
  });
}

function describe(entry) {
  if (entry.error) {
    return [entry.file];
  }
  if (entry.kind === "appointment") {
    return [t("appointment", entry), startText(entry.start)];
  }
  const title = [entry.to && t("reply_to", entry), entry.subject].filter(Boolean).join(": ");
  const lines = [title || entry.file];
  if (entry.attachments.length) {
    lines.push(t("attachments", { names: entry.attachments.join(", ") }));
  }
  return lines;
}

function buildEntry(entry) {
  const [title, ...details] = describe(entry);
  const time = new Date(entry.time).toLocaleString(t("language"), {
    dateStyle: "short",
    timeStyle: "short",
  });
  const button = document.createElement("button");
  button.append(title);
  for (const line of [...details, `${time} · ${entry.file}`]) {
    const small = document.createElement("small");
    small.append(line);
    button.append(small);
  }
  const reason = document.createElement("small");
  reason.className = "error";
  button.append(reason);

  if (entry.error) {
    button.disabled = true;
    reason.textContent = errorText(entry.error);
  }
  button.addEventListener("click", async () => {
    // A double click must not open two windows.
    if (opening) {
      return;
    }
    opening = true;
    status.textContent = t("answer_opening");
    reason.textContent = "";
    try {
      await openAnswer(entry.file);
      window.close();
    } catch (error) {
      console.error(error);
      reason.textContent = error.message;
      status.textContent = t("answer_not_opened");
      opening = false;
    }
  });

  const item = document.createElement("li");
  item.append(button);
  return item;
}

askHelper("answers_list").then(
  entries => {
    list.append(...entries.map(buildEntry));
    status.textContent = entries.length ? t("answers_ready") : t("answers_none");
  },
  error => {
    status.textContent = error.message;
  }
);
