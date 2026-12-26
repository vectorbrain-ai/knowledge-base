"use strict";

async function toBase64(file) {
  return new Uint8Array(await file.arrayBuffer()).toBase64();
}

// Thunderbird marks with these what it can only hand out a placeholder for: detached, deleted or
// replaced by a link.
const PLACEHOLDER_HEADERS = [
  "x-mozilla-altered", "x-mozilla-external-attachment-url", "x-mozilla-cloud-part",
];

async function readAttachments(mail) {
  const attachments = [];
  const listed = await browser.messages.listAttachments(mail.id);
  for (const { name, contentType, partName, headers } of listed) {
    const attachment = { name, type: contentType };
    try {
      if (PLACEHOLDER_HEADERS.some(header => header in headers)) {
        throw new Error("only a placeholder is left in the mail");
      }
      const file = await browser.messages.getAttachmentFile(mail.id, partName);
      attachment.content = await toBase64(file);
    } catch (error) {
      // No file is written for it; `mail.json` names it with the error.
      console.error(error);
      attachment.error = error.message;
    }
    attachments.push(attachment);
  }
  return attachments;
}

// Whether the user sent the mail: from any address set up in Thunderbird, whatever the account.
async function isSent(mail) {
  const accounts = await browser.accounts.list(false);
  const own = accounts.flatMap(({ identities }) => identities.map(({ email }) => email));
  const from = await browser.messengerUtilities.parseMailboxString(mail.author ?? "");
  const lower = addresses => addresses.filter(Boolean).map(email => email.toLowerCase());
  const authors = lower(from.map(({ email }) => email));
  return lower(own).some(email => authors.includes(email));
}

// `purpose`: "conversation" for "take the mail", "window" for the buttons and the text field.
async function readMail(mailId, purpose) {
  // Its attachments would lie decrypted on disk.
  await refuseEncrypted(mailId);
  const mail = await browser.messages.get(mailId);
  const id = mail.headerMessageId ?? "";
  return {
    purpose,
    sent: await isSent(mail),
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
  };
}
