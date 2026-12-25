"use strict";

const status = document.getElementById("status");
const [mails, answers, keepDays] = ["mails", "answers", "keep_days"].map(id =>
  document.getElementById(id)
);

function show(settings) {
  mails.value = settings.mails;
  answers.value = settings.answers;
  keepDays.value = settings.keep_days;
}

askHelper("settings_read").then(show, error => {
  status.textContent = error.message;
});

document.getElementById("form").addEventListener("submit", async event => {
  event.preventDefault();
  status.textContent = "";
  try {
    show(
      await askHelper("settings_write", {
        mails: mails.value,
        answers: answers.value,
        keep_days: keepDays.valueAsNumber,
      })
    );
    status.textContent = t("settings_saved");
  } catch (error) {
    status.textContent = error.message;
  }
});
