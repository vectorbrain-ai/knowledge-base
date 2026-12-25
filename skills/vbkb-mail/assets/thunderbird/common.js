"use strict";

const HELPER = "de.vectorbrain.vbkb_mail";
// The same as VERSION in the helper: after an update only one of the two may be new.
const VERSION = "1";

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
    throw new Error(errorText(reply.error));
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

for (const element of document.querySelectorAll("[data-i18n]")) {
  element.textContent = t(element.dataset.i18n);
}
