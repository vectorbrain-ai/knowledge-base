"use strict";

const status = document.getElementById("status");
const list = document.getElementById("answers");
let opening = false;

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
    status.className = "error";
    status.textContent = error.message;
  }
);
