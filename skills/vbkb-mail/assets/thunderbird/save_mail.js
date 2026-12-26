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
