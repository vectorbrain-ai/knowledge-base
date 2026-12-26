"use strict";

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
  const helper = connectHelper();
  try {
    for (let index = 0; index < count; index++) {
      const parts = [];
      let received = 0;
      let size, part, bytes;
      do {
        part = await helper.ask("attachment_read", { file, index, offset: received });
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
    helper.close();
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
