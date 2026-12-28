"use strict";

const HELPER = "de.vectorbrain.vbkb_mail";
// The same as VERSION in the helper: after an update only one of the two may be new.
const VERSION = "3";

function t(key, values = {}) {
  return browser.i18n.getMessage(key).replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

function errorText({ code, values }) {
  return t(`error_${code}`, values);
}

function unpack(reply) {
  if (reply?.version !== VERSION) {
    throw new Error(t("helper_missing"));
  }
  if (reply.error) {
    console.error(JSON.stringify(reply.error));
    throw Object.assign(new Error(errorText(reply.error)), { code: reply.error.code });
  }
  return reply.ok;
}

async function askHelper(command, fields = {}) {
  let reply;
  try {
    reply = await browser.runtime.sendNativeMessage(HELPER, { command, ...fields });
  } catch (error) {
    console.error(error);
    throw new Error(t("helper_missing"));
  }
  return unpack(reply);
}

// One process of the helper for several commands, one after the other. Closing the connection, or
// the page that opened it, ends a running AI.
function connectHelper() {
  const port = browser.runtime.connectNative(HELPER);
  let waiting;
  const helper = {
    open: true,
    async ask(command, fields = {}) {
      waiting = Promise.withResolvers();
      port.postMessage({ command, ...fields });
      return unpack(await waiting.promise);
    },
    close() {
      helper.open = false;
      port.disconnect();
    },
  };
  port.onMessage.addListener(reply => waiting?.resolve(reply));
  port.onDisconnect.addListener(() => {
    helper.open = false;
    waiting?.reject(new Error(t("helper_missing")));
  });
  return helper;
}

// Thunderbird decrypts in memory only, and only then is it certain that a mail is encrypted:
// before that, a signed one looks the same.
async function refuseEncrypted(mailId) {
  const { decryptionStatus } = await browser.messages.getFull(mailId);
  if (decryptionStatus !== "none") {
    throw new Error(t("mail_encrypted"));
  }
}

for (const element of document.querySelectorAll("[data-i18n]")) {
  element.textContent = t(element.dataset.i18n);
}
for (const element of document.querySelectorAll("[data-i18n-placeholder]")) {
  element.placeholder = t(element.dataset.i18nPlaceholder);
}
