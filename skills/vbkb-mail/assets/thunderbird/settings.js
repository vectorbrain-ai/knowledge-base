"use strict";

const $ = id => document.getElementById(id);
const TEXT_FIELDS = {
  mails: $("mails"),
  answers: $("answers_folder"),
  setup: $("setup"),
  ai: $("ai"),
  ai_program: $("ai_program"),
  ai_model: $("ai_model"),
};

function show(settings) {
  for (const [name, input] of Object.entries(TEXT_FIELDS)) {
    input.value = settings[name];
  }
  $("keep_days").value = settings.keep_days;
  if (!settings.ai_program || !settings.ai_model) {
    $("advanced").open = true;
  }
}

function report(text, className) {
  $("no_setup").textContent = "";
  $("status").className = className;
  $("status").textContent = text;
}

askHelper("settings_read").then(show, error => report(error.message, "error"));

// The old values belong to the other program. Empty ones are looked for when saving.
$("ai").addEventListener("change", () => {
  $("ai_program").value = "";
  $("ai_model").value = "";
});

$("settings").addEventListener("submit", async event => {
  event.preventDefault();
  report("", "");
  const fields = { keep_days: $("keep_days").valueAsNumber };
  for (const [name, input] of Object.entries(TEXT_FIELDS)) {
    fields[name] = input.value;
  }
  try {
    show(await askHelper("settings_write", fields));
    report(t("settings_saved"), "good");
    if (!$("setup").value) {
      $("no_setup").textContent = t("settings_no_setup");
    }
  } catch (error) {
    report(error.message, "error");
  }
});
