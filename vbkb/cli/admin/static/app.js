"use strict";

// The admin interface in the browser. It draws what `/api/state` describes (pages, sections,
// settings, values, texts), collects changes and sends them together to `/api/save`.
//
// Where new parts belong:
//   CONTROLS   per type of a setting one function that draws its control
//   WIDGETS    per `widget` of a section one function that draws its own view
//   startPage  the content of the overview, one function per part of `/api/overview`
//
// Every value gets into the page as text (`textContent`, attributes), never as HTML: names come
// from outside. Everything people read comes from `state.texts`, keys `admin.ui.*`, which are
// written out in full here so that a test can compare them with the catalog.

// The start key stands in the address of the page; the API takes it only as a header.
const KEY = new URLSearchParams(location.search).get("k") || "";
// How often at most the page tells the server that somebody is working on it.
const CONTACT_MS = 60000;

const START = "start";
const REST_DAYS = "times.rest_days";
// The free days of the archive hours: only they count as free for the waking (`time_rule.wake_from`).
const FREE_DAYS = "times.legacy_rest_days";
const ADDONS = "features.addons";
// Where the passwords are kept (`secret_store.KEY`); without it none can be set.
const SECRETS_FILE = "machine.secrets_file";
// The weekdays as in the settings, 0 is Monday.
const WEEK = [0, 1, 2, 3, 4, 5, 6];
// The settings whose choice decides which sections are there at all; the others are only locked.
const CHOICES = ["ai.connector", "ai.quota"];
// Settings whose words are names of modules, and the kind of these in `state.modules`.
const CHOICE_KINDS = {
  "ai.connector": "connector",
  "ai.quota": "calculator",
  "features.addons": "addon",
};
// Between the parts of a place, on the page as in the messages of the server.
const PART = " \u203a ";
// Those whose change needs the setup to run again (`time_rule.WAKE_KEYS`).
const WAKE_KEYS = new Set([
  "times.rest_days",
  "times.quiet_window_start",
  "times.quiet_window_end",
  "times.legacy_window_start",
  "times.legacy_window_end",
  "times.legacy_rest_days",
  "times.wake_every_h",
  "times.wake_free_day_every_h",
  "times.wake_night_every_h",
  "times.wake_window_start",
  "times.wake_window_end",
]);
// Pages of the core that one switch turns off as a whole: page and its setting.
const SWITCHED_PAGES = {
  faults: "features.alert.enabled",
  notices: "features.notices.enabled",
};

const DAY_TEXTS = [
  "admin.ui.day.monday",
  "admin.ui.day.tuesday",
  "admin.ui.day.wednesday",
  "admin.ui.day.thursday",
  "admin.ui.day.friday",
  "admin.ui.day.saturday",
  "admin.ui.day.sunday",
];
// Readable names of fixed words; a word without one is shown as it is.
const OPTION_TEXTS = {
  de: "admin.ui.option.de",
  en: "admin.ui.option.en",
  en_gb: "admin.ui.option.en_gb",
  es: "admin.ui.option.es",
  ssl: "admin.ui.option.ssl",
  starttls: "admin.ui.option.starttls",
  low: "admin.ui.option.low",
  medium: "admin.ui.option.medium",
  high: "admin.ui.option.high",
  omit: "admin.ui.option.omit",
  as_case: "admin.ui.option.as_case",
  general: "admin.ui.option.general",
};
// One sentence per reason and per code of a message from the server.
const MESSAGE_TEXTS = {
  changed_meanwhile: "admin.ui.error.changed_meanwhile",
  no_reason: "admin.ui.error.no_reason",
  invalid: "admin.ui.error.invalid",
  invalid_value: "admin.ui.error.invalid_value",
  read_only: "admin.ui.error.read_only",
  unknown_setting: "admin.ui.error.unknown_setting",
  set_and_removed: "admin.ui.error.set_and_removed",
  shape_invalid: "admin.ui.error.shape_invalid",
  parties_invalid: "admin.ui.error.parties_invalid",
  module_unusable: "admin.ui.error.module_unusable",
  config_unusable: "admin.ui.error.config_unusable",
  aborted: "admin.ui.error.aborted",
  bad_request: "admin.ui.error.bad_request",
  not_json: "admin.ui.error.bad_request",
  not_found: "admin.ui.error.bad_request",
  too_large: "admin.ui.error.too_large",
  no_access: "admin.ui.error.no_access",
  unknown_secret: "admin.ui.error.unknown_secret",
  no_secrets_file: "admin.ui.secret.no_file",
  secret_refused: "admin.ui.error.secret_refused",
  not_running: "admin.ui.error.not_running",
  action_running: "admin.ui.error.action_running",
  unknown_action: "admin.ui.error.unknown_action",
  bad_arguments: "admin.ui.error.bad_arguments",
  no_output: "admin.ui.error.no_output",
  unknown_backup: "admin.ui.error.unknown_backup",
  backup_unusable: "admin.ui.error.backup_unusable",
  backup_failed: "admin.ui.error.backup_failed",
  restore_failed: "admin.ui.error.restore_failed",
};

// Overview: one sentence per code of a part that has nothing to show, per reason why no waking is
// planned, per condition of the AI, per kind of run.
const OVERVIEW_PROBLEMS = {
  config_unusable: "admin.ui.overview.problem.config_unusable",
  memory_missing: "admin.ui.overview.problem.memory_missing",
  pulse_missing: "admin.ui.overview.problem.pulse_missing",
  pulse_unreadable: "admin.ui.overview.problem.pulse_unreadable",
  ledger_missing: "admin.ui.overview.problem.ledger_missing",
  ledger_unreadable: "admin.ui.overview.problem.ledger_unreadable",
  ai_not_loaded: "admin.ui.overview.problem.ai_not_loaded",
  failed: "admin.ui.overview.problem.failed",
};
const WITHOUT_WAKING = {
  continuous: "admin.ui.overview.waking.continuous",
  not_set_up: "admin.ui.overview.waking.not_set_up",
  no_wake_time: "admin.ui.overview.waking.no_wake_time",
};
const AI_CONDITIONS = {
  disabled: "admin.ui.overview.ai.disabled",
  logout: "admin.ui.overview.ai.logout",
  halted: "admin.ui.overview.ai.halted",
  running_not: "admin.ui.overview.ai.running_not",
  ok: "admin.ui.overview.ai.ok",
};
const RUN_TYPES = {
  case: "admin.ui.overview.run.case",
  poll: "admin.ui.overview.run.poll",
  sweep: "admin.ui.overview.run.sweep",
  deep_scan: "admin.ui.overview.run.deep_scan",
};
// The settings the plan of the week is calculated from (`logic.PLAN_KEYS`).
const PLAN_KEYS = new Set([
  ...WAKE_KEYS,
  "times.holiday",
  "ai.legacy_prepare",
]);

// The settings whose change means something for the finished dossiers (`refill_order.KEYS`).
const DOSSIER_KEYS = new Set([
  "dossier.page",
  "dossier.header_fields",
  "dossier.value_lists",
  "dossier.refill",
]);

// --- What the page knows --------------------------------------------------------------------

let state = null; // the last answer of `/api/state`
let drafts = new Map(); // changed settings: key -> {value, reset}
let places = new Map(); // where a setting stands: key -> {page, section, field}
let advanced = false;
let query = "";
let current = START;
let ended = false;
let lastContact = 0;

// What is drawn right now: per setting how to refresh or redraw its place.
const drawn = new Map();
// Called after every change until the page is drawn anew; for views that depend on settings.
const watchers = new Set();
const frame = {};

const copy = (value) => JSON.parse(JSON.stringify(value));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// Days and add-ons in another order are no change.
const sameValue = (key, a, b) =>
  isDays(key) || key === ADDONS
    ? same([...(a || [])].sort(), [...(b || [])].sort())
    : same(a, b);

// The value as it stands on the page: changed or saved.
function valueOf(key) {
  return drafts.has(key) ? drafts.get(key).value : state.values[key];
}

const isOpen = (key) => drafts.has(key);
// Energy saving mode: every day is a rest day (`time_rule.energy_saving`). Asked only here.
const isEnergySaving = (restDays) => WEEK.every((day) => (restDays || []).includes(day));
const energySaving = () => isEnergySaving(valueOf(REST_DAYS));
const addonOn = (name) => (valueOf(ADDONS) || []).includes(name);

function change(key, value) {
  hideNotice("refused");
  rejections.delete(inputId(key));
  if (sameValue(key, value, state.values[key])) drafts.delete(key);
  else drafts.set(key, { value, reset: false });
  afterChange(key);
}

// Back to the default: saving takes the entry out of the config instead of writing the default.
const reset = (key) => changeFromView(key, copy(state.settings[key].default), true);

// For everything that writes a setting from outside its own field: the field shows the new value at
// once. `byDefault`: the value is the default again.
function changeFromView(key, value, byDefault = false) {
  hideNotice("refused");
  const id = inputId(key);
  for (const other of [...rejections.keys()]) {
    if (other === id || other.startsWith(`${id}/`)) rejections.delete(other);
  }
  if (sameValue(key, value, state.values[key])) drafts.delete(key);
  else drafts.set(key, { value, reset: byDefault });
  drawn.get(key)?.redraw();
  afterChange(key);
}

function afterChange(key) {
  drawn.get(key)?.refresh();
  if (decidesWhatShows(key)) redraw();
  else for (const watcher of [...watchers]) watcher(key);
  refreshNavigation();
  refreshFoot();
}

function decidesWhatShows(key) {
  if ([REST_DAYS, ADDONS, ...CHOICES, ...Object.values(SWITCHED_PAGES)].includes(key)) return true;
  return allSections().some(({ section }) => section.condition?.key === key);
}

function allSections() {
  return state.pages.flatMap((page) => page.sections.map((section) => ({ page, section })));
}

// --- Texts and elements ---------------------------------------------------------------------

function t(key, values = {}) {
  const text = state?.texts?.[key] || "";
  return text.replace(/\{(\w+)\}/g, (whole, name) => (name in values ? String(values[name]) : whole));
}

const languageTag = () => (state.language || "en").replace("_", "-");

// A number as it is written in the language of the interface.
function numberText(value) {
  const point = (1.5).toLocaleString(languageTag()).charAt(1);
  return String(value).replace(".", point);
}

// An element with attributes and children; `on` takes the event handlers.
function h(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "on") {
      for (const [event, handler] of Object.entries(value)) element.addEventListener(event, handler);
    } else if (value === true) element.setAttribute(name, "");
    else if (value !== false && value != null) element.setAttribute(name, value);
  }
  element.append(...children.flat(Infinity).filter((child) => child != null && child !== ""));
  return element;
}

function button(text, click, attributes = {}) {
  return h("button", { type: "button", class: "button", ...attributes, on: { click } }, text);
}

const link = (text, click, attributes = {}) => button(text, click, { class: "link", ...attributes });

const optionText = (word) => (Object.hasOwn(OPTION_TEXTS, word) ? t(OPTION_TEXTS[word]) : "") || word;

// What a word in backticks is called: a setting, or a word of the choice that `shape` offers.
const readable = (word, shape) =>
  state.settings[word]?.label || (shape?.selection?.includes(word) ? optionText(word) : "");

// An explanation: a word in backticks appears with its readable name, one without as code.
function explained(text, shape) {
  return text.split(/`([^`]+)`/).map((part, n) => {
    if (n % 2 === 0) return part;
    const name = readable(part, shape);
    return name ? t("admin.ui.quoted", { name }) : h("code", {}, part);
  });
}

const plainText = (text, shape) =>
  text.replace(/`([^`]+)`/g, (whole, part) => {
    const name = readable(part, shape);
    return name ? t("admin.ui.quoted", { name }) : part;
  });

// A line of an action: a setting in it, or a field in an entry of a list such as `a.list[1].name`,
// appears with its section and its readable name.
function reported(line) {
  return line.replace(/\b(\w+(?:\.\w+)+)(?:\[(\d+)\]\.(\w+))?/g, (whole, key, number, field) => {
    const shape = state.settings[key];
    if (!shape) return whole;
    const place = places.get(key);
    const entry = number ? [String(Number(number) + 1), shape.fields[field]?.label || field] : [];
    const name = [place?.section.title, shape.label, ...entry].filter(Boolean).join(PART);
    return t("admin.ui.quoted", { name });
  });
}

// A value in words, for the comparison before saving, the search and the default.
function shown(key, value, shape = state.settings[key]) {
  const kind = Object.hasOwn(CHOICE_KINDS, key) ? CHOICE_KINDS[key] : null;
  if (kind === "connector" && value === "") return t("admin.ui.connector.none");
  if (value === true) return t("admin.ui.value.on");
  if (value === false) return t("admin.ui.value.off");
  if (value == null || value === "" || (Array.isArray(value) && !value.length)) {
    return t("admin.ui.value.empty");
  }
  if (Array.isArray(value)) {
    if (isDays(key)) return value.map((day) => t(DAY_TEXTS[day])).join(", ");
    if (kind) return value.map((name) => moduleOf(kind, name)?.title || name).join(", ");
    if (typeof value[0] !== "object") return value.join(", ");
    return value.length === 1
      ? t("admin.ui.value.entry")
      : t("admin.ui.value.entries", { n: value.length });
  }
  const words = [...(shape?.selection || []), ...(places.get(key)?.field.suggestions || [])];
  if (kind) return moduleOf(kind, value)?.title || value;
  if (typeof value === "number") return numberText(value);
  return words.includes(value) ? optionText(value) : String(value);
}

const shorten = (text, most) => (text.length > most ? `${text.slice(0, most)}\u2026` : text);

// --- Server ---------------------------------------------------------------------------------

// The answer of the server. Did it refuse or not answer at all, `failed` is set; without an
// answer also `gone`.
async function ask(path, body) {
  const request = { headers: { "X-Vbkb-Key": KEY } };
  if (body !== undefined) {
    request.method = "POST";
    request.headers["Content-Type"] = "application/json";
    request.body = JSON.stringify(body);
  }
  let response, answer;
  if (path !== "/api/overview") lastContact = Date.now();
  try {
    response = await fetch(path, request);
    answer = await response.json();
  } catch {
    showGone(true);
    return { ok: false, failed: true, gone: true, messages: [] };
  }
  showGone(false);
  return response.ok ? answer : { ...answer, ok: false, failed: true };
}

// Typing alone does not reach the server, and without requests it ends after a while.
function reportUse() {
  if (ended || !state || Date.now() - lastContact < CONTACT_MS) return;
  ask("/api/plan", { changes: {} });
}

// The orders to fill anew after reading them again: what stands there now, with what was entered or
// taken out here (`before`: as read the last time). An order given elsewhere meanwhile stays.
function keptOrders(before, own, now) {
  if (same(before, now)) return own;
  const isIn = (orders, { part, mark }) => orders.some((order) => order.part === part && order.mark === mark);
  const entered = own.filter((order) => !isIn(before, order));
  const parts = new Set(entered.map(({ part }) => part.toLowerCase()));
  const isGone = (order) => parts.has(order.part.toLowerCase()) || (isIn(before, order) && !isIn(own, order));
  return [...now.filter((order) => !isGone(order)), ...entered];
}

// Reads everything anew. Changes not saved yet stay; those whose setting is gone are returned
// with their names, and what already stands so in the config is no change any more.
async function load() {
  const answer = await ask("/api/state");
  if (answer.failed) {
    if (!state) drawFailure(answer);
    else if (!answer.gone) showNotice("failed", messageText(answer.messages[0]));
    return { ok: false, lost: [] };
  }
  const before = state;
  state = answer;
  document.documentElement.lang = languageTag();
  if (state.problem) {
    // The old settings keep the changes readable, should the config be corrected.
    state = {
      ...answer,
      texts: answer.texts || before?.texts || {},
      settings: before?.settings || {},
      values: before?.values || {},
    };
    places = new Map();
    drawFrame();
    return { ok: false, lost: [] };
  }
  const lost = [];
  for (const [key, draft] of [...drafts]) {
    if (!(key in state.settings)) {
      lost.push(before.settings[key]?.label || key);
      drafts.delete(key);
      continue;
    }
    if (draft.reset) draft.value = copy(state.settings[key].default);
    else if (key === "dossier.refill") draft.value = keptOrders(before.values[key], draft.value, state.values[key]);
    if (sameValue(key, draft.value, state.values[key])) drafts.delete(key);
  }
  places = new Map(
    allSections().flatMap(({ page, section }) =>
      section.fields.map((field) => [field.key, { page, section, field }]),
    ),
  );
  hideNotice("failed");
  const back = focusNow();
  drawFrame();
  back();
  return { ok: true, lost };
}

function messageText(message) {
  if (!message) return "";
  const sentence = Object.hasOwn(MESSAGE_TEXTS, message.code) ? t(MESSAGE_TEXTS[message.code]) : "";
  return sentence || [message.code, message.detail].filter(Boolean).join(": ");
}

// A click into the page first leaves the field that was being edited. Were its entry taken over at
// once, the page could move under the pointer and the click would miss. So with the button held
// down it waits for the click, but runs before it takes effect.
let pointerDown = false;
let waiting = [];
// The entry that was not taken over since the last click: {id of the field, element, text}.
let refused = null;
// Inputs that take over their entry only when they are left -> whether one still waits in them.
const unfinished = new WeakMap();

const somethingUnfinished = () =>
  [...document.querySelectorAll("main input")].some((input) => unfinished.get(input)?.());

function whenSettled(work) {
  if (pointerDown) waiting.push(work);
  else work();
}

function settle() {
  pointerDown = false;
  const work = waiting;
  waiting = [];
  refused = null;
  for (const step of work) step();
}

// --- Controls: one function per type --------------------------------------------------------
//
// Each gets a `spot` and returns an element. It does not know where the value is stored, so it
// also serves for a field within an object list:
//   id        for the element that takes the focus, so that the label and the focus find it
//   key       the setting (or place), only to tell special cases
//   label, hint   readable name and explanation
//   shape     type, limits, selection as in `state.settings`
//   value     the current value; `suggestions` words offered for free text
//   compact   true in a table
//   long      true if a text needs several lines
//   set(value, typing)    takes over a new value; the control has already updated itself; `typing`
//             is the id of the text field somebody is typing in, none for a finished entry
//   reject(text)  shows why an entry was not taken over; the old value stays

const CONTROLS = {
  text: textControl,
  path: textControl,
  pattern: textControl,
  figure: numberControl,
  decimal: numberControl,
  switch: switchControl,
  selection: selectionControl,
  list: listControl,
  date_patterns: listControl,
  day: dayControl,
  data_list: listControl,
  object: objectControl,
  figure_list: (spot) => (isDays(spot.key) ? daysControl(spot) : listControl(spot)),
};

const isDays = (key) => /rest_days$/.test(key);

function controlFor(spot) {
  if (spot.shape.selection.length) return selectionControl(spot);
  const draw = Object.hasOwn(CONTROLS, spot.shape.type) ? CONTROLS[spot.shape.type] : null;
  return draw ? draw(spot) : h("span", { id: spot.id, class: "code fixed" }, shown(spot.key, spot.value));
}

// The attributes every input has; in a table the label is not visible next to it.
function named(spot, attributes = {}) {
  return {
    id: spot.id,
    "aria-label": spot.compact ? spot.label : null,
    "aria-describedby": spot.compact ? null : `hint-${spot.id}`,
    title: spot.compact ? plainText(spot.hint, spot.shape) : null,
    ...attributes,
  };
}

function textControl(spot) {
  if (spot.suggestions?.length) return suggestionControl(spot);
  const standard = String(spot.shape.default ?? "");
  const lines = `${standard}${spot.value ?? ""}`.includes("\n");
  const long = spot.long || lines || /\.texts\./.test(spot.key) || standard.length > 100;
  const input = long
    ? h("textarea", named(spot))
    : h("input", named(spot, { type: "text", class: spot.compact ? null : "long", spellcheck: "false" }));
  // In the tables an empty text means: like the setting above the table.
  if (spot.compact && spot.shape.type === "text") input.placeholder = t("admin.ui.field.as_above");
  input.value = spot.value ?? "";
  input.addEventListener("input", () => spot.set(input.value, spot.id));
  return input;
}

// Free text with suggestions: a selection whose last entry opens a text field.
function suggestionControl(spot) {
  const select = h("select", named(spot));
  const words = spot.suggestions.includes(spot.value)
    ? spot.suggestions
    : [spot.value ?? "", ...spot.suggestions];
  for (const word of words) {
    select.append(h("option", { value: word }, word === "" ? t("admin.ui.value.empty") : optionText(word)));
  }
  const other = h("option", {}, t("admin.ui.field.other_value"));
  select.append(other);
  select.value = spot.value ?? "";
  const place = h("span", {}, select);
  let taken = spot.value;
  select.addEventListener("change", () => {
    if (select.selectedOptions[0] !== other) {
      taken = select.value;
      return spot.set(taken);
    }
    // The text field begins with what counts now, not with what counted when this was drawn.
    const input = textControl({ ...spot, value: taken, suggestions: [] });
    place.replaceChildren(input);
    input.select();
    input.focus();
  });
  return place;
}

// A text field, not one for numbers: what the browser makes of a comma there depends on its own
// language, and turning the mouse wheel over it changes the value.
function numberControl(spot) {
  const decimal = spot.shape.type === "decimal";
  const input = h(
    "input",
    named(spot, {
      type: "text",
      class: "number",
      inputmode: decimal ? "decimal" : "numeric",
      autocomplete: "off",
    }),
  );
  let taken = spot.value;
  const show = () => (input.value = taken == null ? "" : numberText(taken));
  show();
  unfinished.set(input, () => input.value !== (taken == null ? "" : numberText(taken)));
  const enter = () => {
    const value = readNumber(input.value, decimal);
    const problem = typeof value === "string" ? value : numberProblem(spot.shape, value);
    if (problem) {
      show();
      const kept = taken == null ? t("admin.ui.value.empty") : numberText(taken);
      return spot.reject(`${problem} ${t("admin.ui.field.kept", { value: kept })}`);
    }
    taken = value;
    show();
    spot.set(value);
  };
  input.addEventListener("change", () => whenSettled(enter));
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && unfinished.get(input)()) whenSettled(enter);
  });
  return input;
}

// The number somebody typed, with comma or point, or a sentence why it is none. What can be read
// in two ways is not guessed: 1.000 may be one or one thousand.
function readNumber(typed, decimal) {
  const text = typed.trim().replace(/^\u2212/, "-");
  if (!/^[+-]?(\d+([.,]\d*)?|[.,]\d+)$/.test(text)) return t("admin.ui.field.no_number");
  if (!/[.,]/.test(text)) return Number(text);
  if (!decimal) return t("admin.ui.field.no_whole_number");
  if (/^[+-]?[1-9]\d{0,2}[.,]\d{3}$/.test(text)) {
    return t("admin.ui.field.two_readings", { value: text });
  }
  return Number(text.replace(",", "."));
}

function numberProblem(shape, value) {
  if (!Number.isFinite(value)) return t("admin.ui.field.no_number");
  if (shape.type !== "decimal" && !Number.isSafeInteger(value)) return t("admin.ui.field.no_whole_number");
  if (shape.also_allowed.includes(value)) return "";
  const { smallest, largest } = shape;
  const fits = (smallest == null || value >= smallest) && (largest == null || value <= largest);
  return fits ? "" : limitsText(shape);
}

function limitsText({ smallest, largest, also_allowed: also }) {
  const sentences = [];
  const limits = { smallest: numberText(smallest), largest: numberText(largest) };
  if (smallest != null && largest != null) sentences.push(t("admin.ui.field.between", limits));
  else if (smallest != null) sentences.push(t("admin.ui.field.at_least", limits));
  else if (largest != null) sentences.push(t("admin.ui.field.at_most", limits));
  if (also?.length) {
    sentences.push(t("admin.ui.field.also", { values: also.map(numberText).join(", ") }));
  }
  return sentences.join(" ");
}

function switchControl(spot) {
  const input = h("input", named(spot, { type: "checkbox", role: "switch", class: "switch" }));
  input.checked = spot.value === true;
  input.addEventListener("change", () => spot.set(input.checked));
  return input;
}

function selectionControl(spot) {
  const words = spot.shape.selection.includes(spot.value)
    ? spot.shape.selection
    : [spot.value ?? "", ...spot.shape.selection];
  const select = h(
    "select",
    named(spot),
    words.map((word) => h("option", { value: word }, optionText(String(word)))),
  );
  select.value = spot.value ?? "";
  select.addEventListener("change", () => {
    spot.set(spot.shape.selection.find((word) => String(word) === select.value) ?? select.value);
  });
  return select;
}

function daysControl(spot) {
  let days = [...spot.value];
  const box = h("div", {
    class: "days",
    id: spot.id,
    role: "group",
    "aria-label": spot.label,
    "aria-describedby": spot.compact ? null : `hint-${spot.id}`,
  });
  DAY_TEXTS.forEach((text, day) => {
    const press = (event) => {
      days = days.includes(day) ? days.filter((other) => other !== day) : [...days, day].sort();
      event.currentTarget.setAttribute("aria-pressed", days.includes(day));
      spot.set(days);
    };
    const attributes = { class: null, id: `${spot.id}-${day}`, "aria-pressed": String(days.includes(day)) };
    box.append(button(t(text), press, attributes));
  });
  return box;
}

// One day, or none: emptied, the field gives an empty text.
function dayControl(spot) {
  const input = h("input", named(spot, { type: "date", max: "9999-12-31" }));
  let taken = spot.value ?? "";
  input.value = taken;
  // Half a date reads as empty, and while the year is being typed the browser already reports days
  // such as 0002-12-24.
  const halfTyped = () => input.validity.badInput || (input.value !== "" && input.value < "1000");
  const enter = () => {
    if (halfTyped() || input.value === taken) return;
    taken = input.value;
    spot.set(taken, spot.id);
  };
  // Emptied part by part, the browser reports a change only for the first part; the rest is taken
  // over here.
  const leave = () => {
    if (!halfTyped()) return enter();
    input.value = taken;
    spot.reject(t("admin.ui.field.kept", { value: taken || t("admin.ui.value.empty") }));
  };
  unfinished.set(input, () => halfTyped() || input.value !== taken);
  input.addEventListener("change", () => whenSettled(enter));
  input.addEventListener("blur", () => whenSettled(leave));
  return input;
}

// Words, days or numbers as small boxes, with an input for the next one.
function listControl(spot) {
  const kind = spot.shape.type;
  const add = t("admin.ui.field.add_to", { name: spot.label });
  const input = h("input", {
    ...named(spot, { "aria-label": add }),
    type: kind === "data_list" ? "date" : "text",
    placeholder: kind === "data_list" ? null : t("admin.ui.field.add"),
    spellcheck: "false",
  });
  const box = h("div", { class: "chips" }, input);
  const chips = [];
  const items = () => chips.map((chip) => chip.item);

  // Adds and removes single boxes, never draws all anew: leaving the input takes over what was
  // typed, and the click that caused it must still find its button.
  const append = (item) => {
    const chip = { item };
    const remove = button("\u00d7", () => take(chip), {
      class: null,
      "aria-label": t("admin.ui.field.remove", { name: item }),
    });
    chip.element = h("span", { class: "chip" }, String(item), remove);
    chips.push(chip);
    input.before(chip.element);
  };
  const take = (chip) => {
    const n = chips.indexOf(chip);
    chips.splice(n, 1);
    chip.element.remove();
    const next = chips[Math.min(n, chips.length - 1)];
    (next?.element.querySelector("button") || input).focus({ preventScroll: true });
    spot.set(items());
  };
  const enter = () => {
    const text = input.value.trim();
    // While the year is being typed, the browser already reports days such as 0002-12-24.
    if (!text || (kind === "data_list" && text < "1000")) return;
    const item = kind === "figure_list" ? readNumber(text, false) : text;
    if (kind === "figure_list" && !Number.isSafeInteger(item)) {
      return spot.reject(t("admin.ui.field.no_whole_number"));
    }
    input.value = "";
    if (items().includes(item)) return;
    append(item);
    spot.set(items());
  };
  unfinished.set(input, () => input.value.trim() !== "");
  input.addEventListener("change", () => whenSettled(enter));
  (spot.value || []).forEach(append);
  return box;
}

// --- Object lists ---------------------------------------------------------------------------
//
// An entry has an id made of the id of its list and its number, a field one of the id of its entry
// and its name: `field-storage.sources/0/collection_folder/1/depth`. So the entries stay unfolded
// and messages stay in place when the page is drawn anew.

const opened = new Set(); // ids of the entries that are unfolded
const rejections = new Map(); // id of a field or entry -> messages of the server about it

// What names an entry while it is folded, the first that is filled in; and what stands beside it.
const HEADINGS = [
  "title", "name", "type", "caption", "field", "abbreviation", "part", "pattern",
];
const BESIDE = [
  "path", "rel_path", "identifier", "values", "words", "facts", "dossier_folder", "instruction",
];

// The fields of an object list, also at the repetition of a part that contains itself.
function fieldsOf(shape) {
  if (!shape.repeats) return shape.fields;
  const key = Object.keys(state.settings).find(
    (name) => shape.repeats === name || shape.repeats.startsWith(`${name}.`),
  );
  const names = shape.repeats.slice(key.length).split(".").filter(Boolean);
  return names.reduce((found, name) => found.fields[name], state.settings[key]).fields;
}

function firstFilled(item, names) {
  for (const name of names) {
    const value = item[name];
    const text = Array.isArray(value)
      ? value.filter((one) => typeof one !== "object").join(", ")
      : value;
    if (typeof text === "string" && text.trim()) return text;
  }
  return "";
}

const headingOf = (item) =>
  firstFilled(item, HEADINGS) || firstFilled(item, BESIDE) || t("admin.ui.entry.new");

// The entries of a list get new numbers: `order` names for each its old one.
function renumber(listId, order) {
  const moved = (id) => {
    if (!id.startsWith(`${listId}/`)) return id;
    const [n, ...rest] = id.slice(listId.length + 1).split("/");
    const now = order.indexOf(Number(n));
    return now < 0 ? null : [listId, now, ...rest].join("/");
  };
  const ids = [...opened].map(moved).filter(Boolean);
  opened.clear();
  for (const id of ids) opened.add(id);
  const messages = [...rejections].map(([id, about]) => [moved(id), about]);
  rejections.clear();
  for (const [id, about] of messages) if (id) rejections.set(id, about);
}

// Unfolds every entry around a field, or an entry and those around it.
function unfold(id) {
  const parts = id.split("/");
  for (let n = 2; n <= parts.length; n += 2) opened.add(parts.slice(0, n).join("/"));
}

// The entries of a list, each folded; within an entry every field has its own control, a list
// within the list again this one. An entry nobody touches is sent back as it came.
function objectControl(spot) {
  const fields = fieldsOf(spot.shape);
  let items = spot.value || [];
  const box = h("div", { id: spot.id, role: "group", "aria-label": spot.label });
  const idOf = (n) => `${spot.id}/${n}`;

  const draw = () => box.replaceChildren(...items.map((_, n) => drawEntry(n)), add);
  // `order`: per new place the old number of the entry.
  const rearrange = (next, order) => {
    renumber(spot.id, order);
    items = next;
    draw();
    spot.set(items);
    keepRejection();
  };
  const addEntry = () => {
    const standard = Object.entries(fields).map(([name, shape]) => [name, copy(shape.default)]);
    const n = items.length;
    opened.add(idOf(n));
    rearrange([...items, Object.fromEntries(standard)], [...items.keys(), n]);
    focusOn(`${idOf(n)}/${standard[0][0]}`);
  };
  const add = button(t("admin.ui.entry.add"), addEntry, {
    "aria-label": t("admin.ui.entry.add_to", { name: spot.label }),
  });
  const remove = (n) => {
    const order = [...items.keys()].filter((other) => other !== n);
    if (refused?.id.startsWith(`${idOf(n)}/`)) refused = null;
    rearrange(order.map((other) => items[other]), order);
    focusOn(items.length ? idOf(Math.min(n, items.length - 1)) : spot.id);
  };
  const move = (n, to) => {
    const order = [...items.keys()];
    [order[n], order[to]] = [to, n];
    rearrange(order.map((other) => items[other]), order);
    let next = to < n ? "up" : "down";
    if (to === 0) next = "down";
    if (to === items.length - 1) next = "up";
    focusOn(`${idOf(to)}-${next}`);
  };

  const drawEntry = (n) => {
    const id = idOf(n);
    const title = h("b");
    const beside = h("span", { class: "code" });
    const rejected = rejectedLine(id);
    const body = h("div", { class: "fields" });
    const name = () => {
      const heading = headingOf(items[n]);
      const text = firstFilled(items[n], BESIDE);
      title.textContent = shorten(heading, 80);
      beside.textContent = text === heading ? "" : shorten(text, 80);
    };
    const set = (field, value, typing) => {
      rejections.delete(id);
      rejected.hidden = true;
      items = items.map((item, other) => (other === n ? { ...item, [field]: value } : item));
      name();
      spot.set(items, typing);
    };
    const tool = (text, click, end, disabled = false) =>
      link(text, click, { id: `${id}-${end}`, disabled });
    // The fields only when somebody looks: some lists have hundreds of them.
    const fill = () => {
      if (body.childElementCount) return;
      for (const [field, shape] of Object.entries(fields)) {
        const value = items[n][field] ?? copy(shape.default);
        const place = { id: `${id}/${field}`, key: `${spot.key}.${field}`, shape, value };
        body.append(...drawEntryField(place, (next, typing) => set(field, next, typing)));
      }
      const tools = [
        tool(t("admin.ui.entry.up"), () => move(n, n - 1), "up", n === 0),
        tool(t("admin.ui.entry.down"), () => move(n, n + 1), "down", n === items.length - 1),
        tool(t("admin.ui.entry.remove"), () => remove(n), "remove"),
      ];
      body.append(h("div", { class: "control tools whole" }, tools));
    };
    const summary = h("summary", {}, title, " ", beside);
    const element = h("details", { class: "entry", id }, summary, rejected, body);
    element.addEventListener("toggle", () => {
      if (!element.isConnected) return;
      if (element.open) {
        opened.add(id);
        fill();
      } else opened.delete(id);
    });
    name();
    if (opened.has(id)) {
      fill();
      element.open = true;
    }
    return element;
  };
  draw();
  return box;
}

// One field of an entry: name and control; a list within the list takes the whole width.
function drawEntryField({ id, key, shape, value }, set) {
  const rejected = rejectedLine(id);
  const whole = shape.type === "object" ? "whole" : null;
  const control = controlFor({
    id,
    key,
    shape,
    value,
    label: shape.label,
    hint: shape.explanation,
    long: shape.type === "text" && String(value).length > 60,
    set: (next, typing) => {
      forgetRejection(id);
      rejections.delete(id);
      rejected.hidden = true;
      set(next, typing);
    },
    reject: (text) => showRejection(rejected, id, shape.label, text),
  });
  const unit = shape.unit ? h("span", { class: "unit" }, shape.unit) : null;
  return [
    h("label", { for: id, class: whole }, shape.label),
    h(
      "div",
      { class: whole },
      whole ? control : h("div", { class: "control" }, control, unit),
      rejected,
      h("div", { class: "hint", id: `hint-${id}` }, explained(shape.explanation, shape)),
    ),
  ];
}

// What changed in an object list, for the comparison: lines for before and for after.
function entryChanges(shape, before, after, at = "") {
  const fields = fieldsOf(shape);
  const short = (item) => shorten(headingOf(item), 60);
  // Two entries of the same name are told apart by what stands beside it.
  const twice = new Set(
    [before, after].flatMap((items) =>
      items.map(short).filter((one, n, names) => names.indexOf(one) !== n),
    ),
  );
  const name = (item) => {
    const beside = twice.has(short(item)) ? firstFilled(item, BESIDE) : "";
    return at + short(item) + (beside && beside !== headingOf(item) ? ` (${beside})` : "");
  };
  const lines = { before: [], after: [] };
  // Which entry each one was: the same, else one with the same name, else the one left over.
  const left = new Set(before.keys());
  const was = after.map(() => null);
  const pair = (fits) =>
    after.forEach((item, n) => {
      const found = was[n] === null ? [...left].find((old) => fits(before[old], item)) : undefined;
      if (found === undefined) return;
      was[n] = found;
      left.delete(found);
    });
  pair(same);
  pair((old, item) => name(old) === name(item));
  pair((old, item) => headingOf(old) === headingOf(item));
  if (before.length === after.length) pair(() => true);

  const kept = was.filter((old) => old !== null);
  if (kept.some((old, n) => n && old < kept[n - 1])) {
    const order = (items) => t("admin.ui.entry.order", { names: items.map(name).join(", ") });
    lines.before.push(order(before));
    lines.after.push(order(after));
  }
  after.forEach((item, n) => {
    if (was[n] === null) {
      lines.after.push(t("admin.ui.entry.added", { name: name(item) }));
      for (const [field, inner] of Object.entries(fields)) {
        const value = item[field] ?? inner.default;
        if (value == null || value === "" || (Array.isArray(value) && !value.length)) continue;
        lines.after.push(`${name(item)}${PART}${inner.label}: ${shown(field, value, inner)}`);
      }
      return;
    }
    const old = before[was[n]];
    for (const [field, inner] of Object.entries(fields)) {
      const [from, to] = [old[field] ?? inner.default, item[field] ?? inner.default];
      if (same(from, to)) continue;
      if (inner.type === "object") {
        const deeper = entryChanges(inner, from, to, name(item) + PART);
        lines.before.push(...deeper.before);
        lines.after.push(...deeper.after);
        continue;
      }
      lines.before.push(`${name(old)}${PART}${inner.label}: ${shown(field, from, inner)}`);
      lines.after.push(`${name(item)}${PART}${inner.label}: ${shown(field, to, inner)}`);
    }
  });
  for (const n of left) lines.after.push(t("admin.ui.entry.removed", { name: name(before[n]) }));
  return lines;
}

// Where a message belongs: the server names the place in readable words, "Sources, 2, Symbol" with
// `PART` in between. Returns the id of the field or entry as far as it is known, and its shape.
function placeOf(message) {
  let shape = state.settings[message.key];
  let id = inputId(message.key);
  if (!shape || !message.label.startsWith(shape.label + PART)) return { id, shape };
  let inEntry = false;
  for (const part of message.label.slice(shape.label.length + PART.length).split(PART)) {
    if (shape.type !== "object") break;
    if (inEntry) {
      const found = Object.entries(fieldsOf(shape)).find(([, field]) => field.label === part);
      if (!found) break;
      id += `/${found[0]}`;
      shape = found[1];
    } else id += `/${Number(part) - 1}`;
    inEntry = !inEntry;
  }
  return { id, shape: inEntry ? null : shape };
}

// Remembers what the server refused, so that it stands at the field or entry it names.
function noteRejections(messages) {
  rejections.clear();
  for (const message of messages) {
    if (!places.has(message.key)) continue;
    const { id } = placeOf(message);
    rejections.set(id, [...(rejections.get(id) || []), message]);
    unfold(id);
  }
}

function rejectedLine(id) {
  const messages = rejections.get(id) || [];
  const lines = messages.map((message) => h("div", {}, reasonParts(message)));
  return h("div", { class: "rejected", role: "alert", hidden: !lines.length }, lines);
}

// An entry of the user that is not taken over; `refused` tells a click that caused it.
function showRejection(element, id, label, text) {
  element.textContent = text;
  element.hidden = false;
  const setting = state.settings[id.slice(inputId("").length).split("/")[0]]?.label || label;
  const name = setting === label ? label : `${setting}${PART}${label}`;
  refused = { id, element, text: `${name}: ${text}` };
}

// The field took over a value after all.
function forgetRejection(id) {
  if (refused?.id === id) refused = null;
}

// The click that caused a rejection changes these settings itself: which value stays is wrong then.
function forgetRejectionsOf(keys) {
  if (refused?.id.split(/[-/]/).some((name) => keys.includes(name))) refused = null;
}

// The click that caused a rejection drew its place anew: the message moves up to the notices.
function keepRejection() {
  if (refused && !refused.element.isConnected) showNotice("refused", refused.text);
}

// --- Views of their own ---------------------------------------------------------------------

// Views of their own, per `widget` of a section:
//   name: { covers: ["times.holiday"], draw(section, page) { return element or null; } }
// The view stands above the fields of the section, with `below` under them; those in `covers` it
// draws itself; `title` replaces the heading and the introduction of the section. For a widget that
// is not here, the fields appear like all others. A view that
// depends on settings puts a function into `watchers`; it is called with the key after every
// change.
const WIDGETS = {
  mode: { draw: drawMode },
  week_plan: { draw: () => planView() },
  waking: { draw: drawWaking },
  connector: { covers: ["ai.connector"], draw: drawConnectors },
  quota: { covers: ["ai.quota"], draw: drawCalculators },
  modules: { covers: [ADDONS], draw: drawModules },
  actions: { below: true, draw: drawActions },
  senders: { below: true, draw: drawSenders },
  backups: { draw: drawBackups },
  // In `editor.js`; it also shows the other sections of its page, see `isInEditor`.
  dossier_editor: {
    covers: ["dossier.page"],
    title: () => t("admin.ui.editor.text.title"),
    draw: () => editor.draw(),
  },
};

// Whether the tree of the editor shows this section. Only one with a view or passwords of its own,
// as an add-on may bring it, stands below the tree like on every other page.
const isInEditor = (page, section) =>
  section.widget === "dossier_editor" ||
  (page.sections.some((other) => other.widget === "dossier_editor") &&
    !section.widget &&
    !section.secrets.length);

// One card per option, exactly one is chosen. `extra` are further lines of a card.
function drawCards(id, label, options, chosen, choose) {
  const card = ({ word, title, text, extra = [] }) => {
    const own = `${id}-${word || "none"}`;
    const radio = h("input", { type: "radio", name: id, id: own, value: word });
    radio.checked = word === chosen;
    radio.addEventListener("change", () => choose(word));
    const lines = [text, ...extra].filter(Boolean).map((line) => h("span", {}, line));
    return h("label", {}, radio, h("b", {}, title), lines);
  };
  const cards = options.map(card);
  return h("div", { class: "cards", id, role: "radiogroup", "aria-label": label }, cards);
}

// In energy saving mode every day is a rest day; the row with the rest days is hidden then.
function drawMode(section) {
  const options = [
    {
      word: "continuous",
      title: t("admin.ui.mode.continuous.title"),
      text: t("admin.ui.mode.continuous.text"),
    },
    {
      word: "saving",
      title: t("admin.ui.mode.saving.title"),
      text: t("admin.ui.mode.saving.text"),
    },
  ];
  const chosen = energySaving() ? "saving" : "continuous";
  const choose = (word) => change(REST_DAYS, word === "saving" ? [...WEEK] : [5, 6]);
  return drawCards("mode", section.title, options, chosen, choose);
}

// --- Modules: connectors, calculators, add-ons ----------------------------------------------

const modulesOf = (kind) => state.modules.filter((module) => module.kind === kind);
const moduleOf = (kind, name) => modulesOf(kind).find((module) => module.name === name);

// "A, B or C" in the language of the interface.
const oneOf = (names) =>
  new Intl.ListFormat(languageTag(), { type: "disjunction" }).format(names);

// Why a module cannot be used at all (it has no page then), or does not run although it is on.
function troubleParts(module, on) {
  if (!module.reason || (module.page && !on)) return null;
  const text = module.page ? t("admin.ui.module.stopped") : t("admin.ui.module.unusable");
  return [text, " ", h("span", { class: "code" }, module.reason)];
}

function drawChoice(key, options) {
  const choose = (word) => change(key, word);
  const cards = drawCards(inputId(key), state.settings[key].label, options, valueOf(key), choose);
  return h("div", { id: rowId(key) }, cards, rejectedLine(inputId(key)));
}

function moduleCard(module, key, extra = []) {
  const trouble = troubleParts(module, valueOf(key) === module.name);
  const text = module.intro ? explained(module.intro) : null;
  return { word: module.name, title: module.title, text, extra: [...extra, trouble] };
}

function drawConnectors() {
  const cards = modulesOf("connector").map((module) => moduleCard(module, "ai.connector"));
  const text = t("admin.ui.connector.none_text");
  cards.push({ word: "", title: t("admin.ui.connector.none"), text });
  const view = drawChoice("ai.connector", cards);
  view.append(...suggestCalculator());
  return view;
}

// Another connector was chosen that the calculator does not suit: offered, never changed unasked.
function suggestCalculator() {
  if (!isOpen("ai.connector") || isOpen("ai.quota")) return [];
  const connector = moduleOf("connector", valueOf("ai.connector"));
  const suited = connector?.quota ? moduleOf("calculator", connector.quota) : null;
  if (!suited || suited.reason || suited.name === valueOf("ai.quota")) return [];
  const names = {
    connector: connector.title,
    name: suited.title,
    current: shown("ai.quota", valueOf("ai.quota")),
  };
  const take = () => {
    change("ai.quota", suited.name);
    focusOn(inputId("ai.connector"));
  };
  return [
    h(
      "div",
      { class: "reason result", role: "status" },
      h("p", {}, t("admin.ui.connector.suggest", names)),
      button(t("admin.ui.connector.take", { name: suited.title }), take),
    ),
  ];
}

function drawCalculators() {
  const connector = moduleOf("connector", valueOf("ai.connector"));
  const cards = modulesOf("calculator").map((module) => {
    const suits = connector?.quota === module.name;
    const note = suits ? [t("admin.ui.connector.suits", { name: connector.title })] : [];
    return moduleCard(module, "ai.quota", note);
  });
  return drawChoice("ai.quota", cards);
}

// The add-ons that need this one. It has no switch of its own then.
const usersOf = (name) => modulesOf("addon").filter((module) => module.need.includes(name));

// Switches an add-on; what it needs comes along, and goes again with the last one that needs it.
// One that nobody who is on needs was switched on for itself and stays.
function switchModule(name, on) {
  const cameAlong = (other) => usersOf(other).some((user) => addonOn(user.name));
  const names = valueOf(ADDONS).filter((other) => other !== name && !cameAlong(other));
  if (on) names.push(name);
  const needed = new Set();
  const collect = (other) => {
    for (const need of moduleOf("addon", other)?.need || []) {
      if (needed.has(need)) continue;
      needed.add(need);
      collect(need);
    }
  };
  names.forEach(collect);
  change(ADDONS, [...new Set([...needed, ...names])]);
}

function moduleSwitch(module, id) {
  const label = t("admin.ui.module.switch", { name: module.title });
  const attributes = { type: "checkbox", role: "switch", class: "switch", id, "aria-label": label };
  const input = h("input", attributes);
  input.checked = addonOn(module.name);
  input.addEventListener("change", () => switchModule(module.name, input.checked));
  return input;
}

const sharedText = (users) =>
  t("admin.ui.module.shared", { names: oneOf(users.map((module) => module.title)) });

function drawModules() {
  const rows = modulesOf("addon").map((module) => {
    const users = usersOf(module.name);
    const text = users.length ? sharedText(users) : explained(module.intro);
    const control = users.length ? null : moduleSwitch(module, `module-${module.name}`);
    const trouble = troubleParts(module, addonOn(module.name));
    return h(
      "div",
      { class: "row" },
      h("div", { class: "name" }, module.title),
      h(
        "div",
        {},
        h("div", { class: "control module" }, control, h("span", {}, text)),
        trouble ? h("div", { class: "rejected" }, trouble) : null,
      ),
    );
  });
  return h("div", { class: "rows", id: rowId(ADDONS) }, rejectedLine(inputId(ADDONS)), rows);
}

// Above the sections of a page, below its introduction: the switch of the add-on it belongs to.
function pageHead(page) {
  const module = page.addon?.kind === "addon" ? moduleOf("addon", page.addon.name) : null;
  if (!module) return null;
  const { title: name } = module;
  const on = addonOn(module.name);
  const users = usersOf(module.name);
  const trouble = troubleParts(module, on);
  return h(
    "section",
    { "aria-label": name },
    h(
      "div",
      { class: "control" },
      users.length ? null : moduleSwitch(module, "module"),
      h("b", {}, on ? t("admin.ui.module.on", { name }) : t("admin.ui.module.off", { name })),
    ),
    users.length ? h("p", { class: "sub result" }, sharedText(users)) : null,
    trouble ? h("div", { class: "reason result" }, trouble) : null,
  );
}

// --- Passwords and keys ---------------------------------------------------------------------

// Typed but not set yet, by name, so that it survives drawing the page anew.
const typedSecrets = new Map();

const secretOf = (name) => state.secrets?.find((secret) => secret.name === name);

// The sentence about passwords that are typed but not set, empty without any.
function waitingSecrets() {
  const names = [...typedSecrets.keys()].map((name) => secretOf(name)?.purpose || name);
  return names.length ? t("admin.ui.secret.waiting", { names: names.join(", ") }) : "";
}

// Why no password can be set as long as no file for them is saved, with the way to that setting.
function noFileParts(id) {
  const typed = drafts.has(SECRETS_FILE) && valueOf(SECRETS_FILE).trim();
  const text = typed ? t("admin.ui.secret.file_unsaved") : t(MESSAGE_TEXTS.no_secrets_file);
  const page = places.get(SECRETS_FILE)?.page.title;
  if (!page) return [text];
  const name = state.settings[SECRETS_FILE].label;
  const way = t("admin.ui.secret.to_file", { name, page });
  return [text, " ", link(way, () => jump(SECRETS_FILE), { id })];
}

// The row of a password or key named in `section.secrets`: whether it is set, never its value.
function secretRow(name) {
  const secret = secretOf(name);
  if (!secret) return null;
  const { purpose } = secret;
  const id = `secret-${name}`;
  const status = h("span", { role: "status" });
  const rejected = h("div", { class: "rejected", role: "alert", hidden: true });
  const noFile = state.secrets_file
    ? null
    : h("div", { class: "reason", id: `file-${id}` }, noFileParts(`to-file-${id}`));
  const input = h("input", {
    type: "password",
    id,
    autocomplete: "new-password",
    placeholder: t("admin.ui.secret.placeholder"),
    "aria-label": t("admin.ui.secret.label", { name: purpose }),
    "aria-describedby": noFile ? `file-${id} hint-${id}` : `hint-${id}`,
  });
  input.value = typedSecrets.get(name) || "";
  const refresh = () => {
    const isSet = secretOf(name)?.is_set;
    status.className = isSet ? "good" : "bad";
    if (isSet == null) status.textContent = t("admin.ui.secret.unknown");
    else status.textContent = isSet ? t("admin.ui.secret.set") : t("admin.ui.secret.missing");
    send.disabled = !input.value || Boolean(noFile);
  };
  const submit = async () => {
    const { value } = input;
    if (!value || noFile) return;
    input.value = "";
    typedSecrets.delete(name);
    rejected.hidden = true;
    refresh();
    input.focus();
    const answer = await ask("/api/secret", { name, value });
    if (answer.ok && secretOf(name)) secretOf(name).is_set = true;
    if (answer.messages?.some(({ code }) => code === "no_secrets_file")) {
      // The entry is gone from the config meanwhile: read anew, the sentence is at every field then.
      await loadAfterAction([]);
      if (state.problem || !state.secrets_file) return;
    }
    if (!answer.ok) {
      const parts = answer.gone
        ? [t("admin.ui.secret.no_answer")]
        : answer.messages.flatMap((message) => reasonParts(message));
      rejected.replaceChildren(...parts);
      rejected.hidden = false;
      // The page was drawn anew meanwhile, or another one is shown.
      if (!rejected.isConnected) showNotice("failed", `${purpose}: ${rejected.textContent}`);
    }
    if (status.isConnected) refresh();
    else redraw();
  };
  const send = button(t("admin.ui.secret.send"), submit, {
    "aria-label": t("admin.ui.secret.send_of", { name: purpose }),
  });
  input.addEventListener("input", () => {
    if (input.value) typedSecrets.set(name, input.value);
    else typedSecrets.delete(name);
    refresh();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") submit();
  });
  refresh();
  return h(
    "div",
    { class: "row" },
    h("div", { class: "name" }, h("label", { for: id }, purpose)),
    h(
      "div",
      {},
      noFile,
      h("div", { class: "control" }, status, input, send),
      rejected,
      h("div", { class: "hint", id: `hint-${id}` }, t("admin.ui.secret.hint")),
      advanced ? h("code", {}, name) : null,
    ),
  );
}

// --- Actions of an add-on -------------------------------------------------------------------

// The last action: {page, kind, args, running, answer}. The server does one after the other, so
// while one runs, all buttons wait. It is kept here because the page may be drawn anew meanwhile.
let job = null;
const jobViews = new Set(); // what shows the action, until the page is drawn anew

function showJob() {
  for (const show of jobViews) show();
}

// Runs an action of the page; if the server asks back, the question stands in the page.
async function runAction(page, kind, args = [], confirmed = false) {
  if (job?.running) return null;
  const { id } = document.activeElement || {};
  const mine = { page: page.name, kind, args, running: true, answer: null };
  job = mine;
  showJob();
  mine.answer = await ask("/api/action", {
    addon: page.addon.name,
    action: page.actions[kind],
    arguments: args,
    confirmed,
  });
  mine.running = false;
  showJob();
  // The button was locked and has lost the focus.
  if (document.activeElement === document.body) focusOn(id || `action-${kind}`);
  return mine.answer;
}

// A button that waits while any action runs.
function actionButton(text, click, attributes = {}) {
  const element = button(text, click, attributes);
  const show = () => (element.disabled = Boolean(job?.running));
  jobViews.add(show);
  show();
  return element;
}

// What came out of the last action, if it is one of `kinds` on this page.
function jobResult(page, kinds) {
  const place = h("div", { role: "status" });
  const show = () => {
    const here = job && job.page === page.name && kinds.includes(job.kind);
    place.replaceChildren(...(here ? [resultOf(page, job)] : []));
  };
  jobViews.add(show);
  show();
  return place;
}

function resultOf(page, { kind, args, running, answer }) {
  if (running) return h("p", { class: "sub result" }, t("admin.ui.action.running"));
  if (answer.confirm) {
    const yes = () => runAction(page, kind, args, true);
    const cancel = () => {
      job = null;
      showJob();
      focusOn(`action-${kind}`);
    };
    const buttons = [
      button(t("admin.ui.action.yes"), yes, { class: "button main" }),
      button(t("admin.ui.action.cancel"), cancel),
    ];
    const question = h("p", {}, answer.confirm);
    return h("div", { class: "reason result" }, question, h("div", { class: "control" }, buttons));
  }
  if (answer.gone) return h("div", { class: "reason result" }, t("admin.ui.action.no_answer"));
  const lines = (answer.lines || []).map((line) => h("div", {}, reported(line)));
  const messages = (answer.messages || []).map((message) => h("div", {}, reasonParts(message)));
  return h("div", { class: answer.ok ? "done" : "reason result" }, lines, messages);
}

function drawActions(section, page) {
  const { check, "read-pointer": readPointer } = page.actions || {};
  const run = (kind, args) => () => runAction(page, kind, args);
  const buttons = [];
  if (check) {
    const text = t("admin.ui.action.check");
    buttons.push(actionButton(text, run("check"), { id: "action-check" }));
  }
  if (readPointer) {
    const id = "action-read-pointer";
    const again = { id: `${id}-new`, class: "link" };
    buttons.push(
      actionButton(t("admin.ui.action.read_pointer"), run("read-pointer"), { id }),
      actionButton(t("admin.ui.action.read_pointer_new"), run("read-pointer", ["--new"]), again),
    );
  }
  if (!buttons.length) return null;
  const unsaved = h("p", { class: "sub result" }, t("admin.ui.action.unsaved"));
  const refresh = () => (unsaved.hidden = !drafts.size);
  watchers.add(refresh);
  refresh();
  const result = jobResult(page, ["check", "read-pointer"]);
  return h("div", {}, h("div", { class: "control" }, buttons), unsaved, result);
}

// Names typed for unknown senders, by page and identifier, until the sender is released.
const typedNames = new Map();
const nameKey = (page, identifier) => `${page.name}/${identifier}`;

// Those whose sender still waits.
const waitingNames = () =>
  (state?.pages || []).flatMap((page) =>
    (page.senders || [])
      .map(({ identifier }) => typedNames.get(nameKey(page, identifier)))
      .filter(Boolean),
  );

// Who asked without being allowed to: look them up and release them. The names come from outside.
function drawSenders(section, page) {
  if (!page.senders) return null;
  const actions = page.actions || {};
  const lists = section.fields
    .map(({ key }) => key)
    .filter((key) => state.settings[key]?.type === "object");
  const run = async (kind, args) => {
    const answer = await runAction(page, kind, args);
    if (!answer?.ok) return;
    if (kind === "release") typedNames.delete(nameKey(page, args[0]));
    await loadAfterAction(lists);
  };
  const row = ({ identifier, name, last }) => {
    const label = t("admin.ui.senders.name_of", { identifier });
    const id = `sender-${identifier}`;
    const hint = `${id}-missing`;
    const input = h("input", { type: "text", id, "aria-label": label, "aria-describedby": hint });
    const missing = h(
      "div",
      { class: "rejected", id: hint, role: "alert", hidden: true },
      t("admin.ui.senders.no_name"),
    );
    const own = nameKey(page, identifier);
    input.value = typedNames.get(own) ?? (name || "");
    input.addEventListener("input", () => {
      if (input.value === (name || "")) typedNames.delete(own);
      else typedNames.set(own, input.value);
      missing.hidden = true;
    });
    const release = () => {
      const chosen = input.value.trim();
      if (chosen) return run("release", [identifier, chosen]);
      missing.hidden = false;
      input.focus();
    };
    const attributes = {
      id: `action-release-${identifier}`,
      "aria-label": t("admin.ui.senders.release_of", { identifier }),
    };
    const free = actions.release
      ? actionButton(t("admin.ui.senders.release"), release, attributes)
      : null;
    const cells = [identifier, [input, missing], timeText(last), free];
    return h("tr", {}, cells.map((cell) => h("td", {}, cell)));
  };
  const heads = [
    t("admin.ui.senders.identifier"),
    t("admin.ui.senders.name"),
    t("admin.ui.senders.last"),
    "",
  ].map((text) => h("th", { scope: "col" }, text));
  const table = () =>
    h(
      "div",
      { class: "scroll" },
      h("table", {}, h("thead", {}, h("tr", {}, heads)), h("tbody", {}, page.senders.map(row))),
    );
  const none = () => h("p", { class: "sub" }, t("admin.ui.senders.none"));
  const lookUp = () =>
    actionButton(t("admin.ui.senders.look_up", { name: page.title }), () => run("look-up", []), {
      id: "action-look-up",
    });
  return h(
    "div",
    { class: "row wide" },
    h("div", { class: "name" }, t("admin.ui.senders.title")),
    h(
      "div",
      {},
      page.senders.length ? table() : none(),
      actions["look-up"] ? h("div", { class: "result" }, lookUp()) : null,
      jobResult(page, ["look-up", "release"]),
    ),
  );
}

function timeText(text) {
  const time = new Date(text || NaN);
  if (Number.isNaN(time.getTime())) return text || "";
  return time.toLocaleString(languageTag(), { dateStyle: "medium", timeStyle: "short" });
}

// An action changed the config or who waits: reads anew, the own changes stay. Is one of `lists`
// being edited, what the action added to it joins the changes; saving would take it out again. An
// entry with the same identifier, written there by hand, stays the only one.
async function loadAfterAction(lists) {
  const back = focusNow();
  document.activeElement?.blur(); // takes over an entry that is still being typed
  const before = state.values;
  const edited = lists.filter(isOpen).map((key) => [key, drafts.get(key).value]);
  if (!(await load()).ok) return;
  for (const [key, value] of edited) {
    const known = [...before[key], ...value];
    const named = (item) => String(item.identifier ?? "").trim();
    const isKnown = (item) =>
      known.some((other) => same(other, item) || (named(item) && named(other) === named(item)));
    const added = state.values[key].filter((item) => !isKnown(item));
    if (added.length) change(key, [...value, ...added]);
  }
  if (edited.length) drawMain();
  back();
}

// --- Backups of the settings ----------------------------------------------------------------

// The last list from the server, the view it stands in, and the comment typed for the next one.
const backups = { answer: null, view: null, turn: 0, comment: "", creating: false };
// Comments typed for existing backups but not saved yet, by name of the backup.
const typedComments = new Map();
// As in `backup.COMMENT_MAX`.
const COMMENT_MAX = 500;

const waitingComments = () => Boolean(backups.comment.trim() || typedComments.size);
// With seconds: two backups of the same minute must be told apart.
const backupTime = ({ time }) =>
  wallTime(time, {
    weekday: "short",
    day: "numeric",
    month: "numeric",
    year: "numeric",
    second: "2-digit",
  });

function drawBackups() {
  backups.view = h("div", {}, backupsContent());
  askBackups();
  return backups.view;
}

async function askBackups() {
  const turn = ++backups.turn;
  const answer = await ask("/api/backups");
  // Without an answer the list stays; that there is none already stands above the page.
  if (turn !== backups.turn || answer.gone) return;
  backups.answer = answer;
  if (answer.ok) {
    const names = new Set(answer.backups.map(({ name }) => name));
    for (const name of [...typedComments.keys()]) if (!names.has(name)) typedComments.delete(name);
  }
  showBackups();
}

function showBackups() {
  whenSettled(() => {
    if (!backups.view?.isConnected) return;
    const back = focusNow();
    backups.view.replaceChildren(...backupsContent());
    back();
  });
}

function backupsContent() {
  const { answer } = backups;
  let list;
  if (!answer) list = [h("p", { class: "sub" }, t("admin.ui.backup.reading"))];
  else if (!answer.ok) list = [h("div", { class: "reason", role: "alert" }, saidReasons(answer))];
  else {
    list = [
      answer.backups.length
        ? backupTable(answer.backups)
        : h("p", { class: "sub" }, t("admin.ui.backup.none")),
      h("p", { class: "sub" }, explained(t("admin.ui.backup.folder", { folder: answer.folder }))),
      answer.base
        ? h("p", { class: "sub" }, explained(t("admin.ui.backup.base", { file: answer.base })))
        : null,
    ];
  }
  return [newBackup(), ...list].filter(Boolean);
}

// Every message in words, one after the other.
const saidReasons = (answer) =>
  answer.messages.map((message, n) => [n ? " " : null, ...reasonParts(message)]);

function newBackup() {
  const id = "backup-comment";
  const input = h("input", {
    type: "text",
    id,
    class: "long",
    maxlength: COMMENT_MAX,
    autocomplete: "off",
    "aria-describedby": `hint-${id}`,
  });
  input.value = backups.comment;
  input.addEventListener("input", () => (backups.comment = input.value));
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") createBackup();
  });
  const create = button(t("admin.ui.backup.create"), createBackup, {
    id: "backup-create",
    class: "button main",
    disabled: backups.creating,
  });
  return h(
    "div",
    { class: "new-backup" },
    drafts.size ? h("div", { class: "reason" }, t("admin.ui.backup.unsaved")) : null,
    h("label", { for: id }, t("admin.ui.backup.comment")),
    h("div", { class: "control" }, input, create),
    h("div", { class: "sub", id: `hint-${id}` }, t("admin.ui.backup.example")),
  );
}

async function createBackup() {
  if (backups.creating) return;
  backups.creating = true;
  document.getElementById("backup-comment")?.focus(); // the button is locked now
  showBackups();
  const { comment } = backups;
  const answer = await ask("/api/backup", { comment });
  backups.creating = false;
  if (answer.ok) {
    if (backups.comment === comment) backups.comment = "";
    showNotice("backup", t("admin.ui.backup.created"), { good: true });
  } else tellFailure(answer);
  showBackups();
  await askBackups();
}

// Without an answer the notice about that is already there.
function tellFailure(answer) {
  if (!answer.gone) showNotice("backup", h("span", {}, saidReasons(answer)));
}

function backupTable(entries) {
  const row = (entry) => {
    const { name } = entry;
    const time = backupTime(entry);
    const id = `backup-${name}`;
    const input = h("input", {
      type: "text",
      id,
      class: "long",
      maxlength: COMMENT_MAX,
      autocomplete: "off",
      "aria-label": t("admin.ui.backup.comment_of", { time }),
    });
    input.value = typedComments.get(name) ?? entry.comment;
    const submit = () => {
      if (typedComments.has(name)) saveComment(name);
    };
    const save = button(t("admin.ui.backup.comment_save"), submit, {
      id: `${id}-save`,
      "aria-label": t("admin.ui.backup.comment_save_of", { time }),
      disabled: !typedComments.has(name),
    });
    input.addEventListener("input", () => {
      if (input.value === entry.comment) typedComments.delete(name);
      else typedComments.set(name, input.value);
      save.disabled = !typedComments.has(name);
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") submit();
    });
    const restore = button(t("admin.ui.backup.restore"), () => openRestore(entry), {
      id: `${id}-restore`,
      "aria-label": t("admin.ui.backup.restore_of", { time }),
    });
    const cells = [time, h("div", { class: "control" }, input, save), restore];
    return h("tr", {}, cells.map((cell) => h("td", {}, cell)));
  };
  const heads = [t("admin.ui.backup.when"), t("admin.ui.backup.note"), ""];
  return h(
    "div",
    { class: "scroll" },
    h(
      "table",
      {},
      h("thead", {}, h("tr", {}, heads.map((text) => h("th", { scope: "col" }, text)))),
      h("tbody", {}, entries.map(row)),
    ),
  );
}

async function saveComment(name) {
  const comment = typedComments.get(name);
  document.getElementById(`backup-${name}`)?.focus(); // the button is locked afterwards
  const answer = await ask("/api/backup-comment", { name, comment });
  if (answer.ok) {
    if (typedComments.get(name) === comment) typedComments.delete(name);
    showNotice("backup", t("admin.ui.backup.comment_saved"), { good: true });
  } else tellFailure(answer);
  await askBackups();
}

// Now against afterwards, then the restoring itself. `notes` say what stood in its way before.
async function openRestore(entry, notes = []) {
  const title = t("admin.ui.backup.restore_of", { time: backupTime(entry) });
  if (drafts.size) {
    const drop = () => {
      dialog.close();
      discard();
      openRestore(entry);
    };
    return drawDialog(
      title,
      [...notes, h("p", {}, t("admin.ui.backup.first"))],
      [
        closeButton(),
        button(t("admin.ui.foot.discard"), drop),
        button(t("admin.ui.foot.review"), () => openReview(), { class: "button main" }),
      ],
    );
  }
  const answer = await ask("/api/backup-compare", { name: entry.name });
  if (answer.gone) return dialog.close();
  if (!answer.ok) {
    const reasons = refusedParts(answer.messages, t("admin.ui.backup.unusable"));
    drawDialog(title, [...notes, reasons], [closeButton()]);
    return askBackups();
  }
  if (!answer.files.length) {
    return drawDialog(title, [...notes, h("p", {}, t("admin.ui.backup.same"))], [closeButton()]);
  }
  // Something may have been changed while the answer was on its way.
  if (drafts.size) return openRestore(entry, notes);
  const reason = (...parts) => h("div", { class: "reason" }, ...parts);
  const rows = answer.changes.map(({ key, before, after }) => [key, before, after]);
  const send = button(t("admin.ui.backup.restore"), () => restore(entry, answer.stamp), {
    class: "button main",
  });
  drawDialog(
    title,
    [
      ...notes,
      entry.comment ? h("p", {}, entry.comment) : null,
      rows.length
        ? h("div", { class: "scroll" }, comparison(rows))
        : h("p", {}, t("admin.ui.backup.no_value")),
      h("p", {}, t("admin.ui.backup.files", { names: answer.files.join(", ") })),
      h("p", {}, t("admin.ui.backup.before")),
      h("p", {}, t("admin.ui.review.effect")),
      answer.not_running.length
        ? reason(
            t("admin.ui.backup.not_running"),
            h("ul", {}, answer.not_running.map((text) => h("li", {}, h("span", { class: "code" }, text)))),
          )
        : null,
      answer.setup_again ? reason(t("admin.ui.review.setup")) : null,
      answer.restart ? reason(t("admin.ui.backup.restart")) : null,
    ],
    [closeButton(), send],
  );
}

// `stamp` is that of the comparison: only what was shown there is restored.
async function restore(entry, stamp) {
  if (busy) return;
  if (drafts.size) return openRestore(entry);
  setBusy(true);
  const answer = await ask("/api/restore", { stamp, name: entry.name });
  setBusy(false);
  const time = backupTime(entry);
  if (answer.reason === "changed_meanwhile") {
    await load();
    if (state.problem) return dialog.close();
    const note = h("div", { class: "reason", role: "alert" }, t("admin.ui.backup.meanwhile"));
    return openRestore(entry, [note]);
  }
  if (!answer.ok) {
    const reasons = answer.gone
      ? h("div", { class: "reason", role: "alert" }, t("admin.ui.backup.gone"))
      : refusedParts(answer.messages, t("admin.ui.backup.refused"), {
          unsure: t("admin.ui.backup.unsure"),
        });
    drawDialog(t("admin.ui.backup.restore_of", { time }), [reasons], [closeButton()]);
    return askBackups();
  }
  rejections.clear();
  dialog.close();
  await load();
  if (!document.activeElement?.id) frame.main.focus({ preventScroll: true });
  showNotice("backup", t("admin.ui.backup.done", { time }), { good: true });
  if (answer.setup_again) showNotice("setup", t("admin.ui.saved_setup"));
  if (answer.restart) showNotice("restart", t("admin.ui.backup.restart"));
}

// --- Views that renew themselves ------------------------------------------------------------
//
// The overview and the plan of the week change while somebody reads them or stands in them with the
// keyboard. So they are not replaced: what is there takes over only what differs, and focus,
// selected text, unfolded parts and scroll positions stay. An element whose click does something of
// its own needs an `id`: only the same `id` is the same element.

function takeOver(old, fresh) {
  const nodes = [...fresh.childNodes]; // a node that is taken over whole leaves `fresh`
  nodes.forEach((node, n) => {
    const there = old.childNodes[n];
    if (!there) old.append(node);
    else if (there.nodeName !== node.nodeName || there.id !== node.id) there.replaceWith(node);
    else if (node.nodeType === Node.TEXT_NODE) {
      if (there.data !== node.data) there.data = node.data;
    } else {
      for (const { name } of [...there.attributes]) {
        if (name !== "style" && !node.hasAttribute(name)) there.removeAttribute(name);
      }
      for (const { name, value } of node.attributes) {
        if (name !== "style" && there.getAttribute(name) !== value) there.setAttribute(name, value);
      }
      if (there.style.cssText !== node.style.cssText) there.style.cssText = node.style.cssText;
      takeOver(there, node);
    }
  });
  while (old.childNodes.length > nodes.length) old.lastChild.remove();
}

function renew(view, ...content) {
  const focused = view.contains(document.activeElement) ? document.activeElement : null;
  takeOver(view, h("div", {}, content));
  if (focused?.id && !focused.isConnected) {
    document.getElementById(focused.id)?.focus({ preventScroll: true });
  }
}

const technical = (detail) => (detail ? [" ", h("span", { class: "code" }, detail)] : null);

// A time from the server is the clock on the wall of the scan computer. It is shown as it is
// written, also in the hour that summer time skips.
function wallTime(text, options = { weekday: "short", day: "numeric", month: "numeric" }) {
  const time = new Date(`${text}Z`);
  if (Number.isNaN(time.getTime())) return text || "";
  const clock = { hour: "2-digit", minute: "2-digit", timeZone: "UTC" };
  return time.toLocaleString(languageTag(), { ...options, ...clock });
}

// A link to a page; no handler, the address changes the page.
function pageLink(name, text, id) {
  return state.pages.some((page) => page.name === name) ? h("a", { href: `#${name}`, id }, text) : text;
}

// --- Plan of the week -----------------------------------------------------------------------
//
// The server calculates it (`/api/plan`) with the changes not saved yet; here it is only drawn. Of
// several answers only the one to the last entry counts. Can the server not calculate it, the last
// plan stays, marked as outdated (`trouble`).

const PLAN_MS = 200;
const PLAN_TRIES = 3;
const plan = { answer: null, trouble: null, saved: false, turn: 0, timer: 0, view: null, text: false, tries: 0 };

// `saved`: only what is saved, for the overview; otherwise the plan follows the changes.
function planView(saved = false) {
  if (plan.saved !== saved) Object.assign(plan, { answer: null, trouble: null, saved });
  plan.view = h("div", { class: "plan-view" });
  plan.tries = PLAN_TRIES;
  renew(plan.view, planContent());
  askPlan(plan.answer ? PLAN_MS : 0);
  if (!saved) watchers.add((key) => PLAN_KEYS.has(key) && askPlan(PLAN_MS));
  return plan.view;
}

function askPlan(delay) {
  clearTimeout(plan.timer);
  const turn = ++plan.turn;
  plan.timer = setTimeout(async () => {
    if (!plan.view.isConnected || ended) return;
    const own = plan.saved ? [] : [...drafts].filter(([key]) => PLAN_KEYS.has(key));
    const changes = Object.fromEntries(own.map(([key, { value }]) => [key, value]));
    const answer = await ask("/api/plan", { changes });
    if (turn !== plan.turn || ended) return;
    if (answer.failed) plan.trouble = { failed: true, detail: answer.messages.map(messageText).join(" ") };
    else if (answer.problem) plan.trouble = { failed: false, detail: answer.problem };
    else Object.assign(plan, { answer, trouble: null });
    whenSettled(showPlan);
  }, delay);
}

function showPlan() {
  if (plan.view?.isConnected && !ended) renew(plan.view, planContent());
}

// Hours of a day in words: "0–6, 20–24", or single ones as they are.
function hoursText(hours, single = false) {
  if (!hours.length) return t("admin.ui.plan.none");
  if (single) return hours.map((hour) => `${hour}:00`).join(", ");
  if (hours.length === 24) return t("admin.ui.plan.all_day");
  const ranges = [];
  for (const hour of hours) {
    if (ranges.at(-1)?.[1] === hour) ranges.at(-1)[1] = hour + 1;
    else ranges.push([hour, hour + 1]);
  }
  return ranges.map(([from, to]) => `${from}\u2013${to}`).join(", ");
}

function planContent() {
  const { answer, trouble } = plan;
  const wrong = trouble
    ? h(
        "div",
        { class: "reason" },
        trouble.failed ? t("admin.ui.plan.failed") : t("admin.ui.plan.refused"),
        answer ? [" ", t("admin.ui.plan.outdated")] : null,
        technical(trouble.detail),
      )
    : null;
  if (!answer) return h("div", { role: "status" }, wrong || t("admin.ui.plan.loading"));
  const saving = answer.energy_saving;
  // In energy saving mode every day is a rest day as a whole; there only the hours say something.
  const quiet = saving ? answer.week.map(() => answer.quiet.hours) : answer.quiet.week;
  const archive = answer.archive.enabled ? answer.archive.week : answer.week.map(() => []);
  const wake = saving ? answer.week : answer.week.map(() => []);
  const rows = quiet.map((hours, day) => ({ day, quiet: hours, archive: archive[day], wake: wake[day] }));
  const notes = [
    saving ? t("admin.ui.plan.saving") : null,
    answer.archive.enabled
      ? null
      : t("admin.ui.plan.archive_off", { name: state.settings["ai.legacy_prepare"].label }),
    (plan.saved ? state.values["times.holiday"] : valueOf("times.holiday"))?.length
      ? t("admin.ui.plan.holiday")
      : null,
  ].filter(Boolean);
  return [
    h("div", { role: "status" }, wrong, h("p", { class: "summary" }, wakeSummary(answer))),
    h("div", { class: trouble ? "plan outdated" : "plan" }, planGrid(rows), planLegend(saving), planTable(rows, saving)),
    notes.length ? h("p", { class: "sub note" }, notes.join(" ")) : null,
  ];
}

function wakeSummary({ energy_saving: saving, week, next, set_up: setUp }) {
  if (!saving) return t("admin.ui.plan.continuous");
  const n = week.reduce((sum, hours) => sum + hours.length, 0);
  if (!n) return t("admin.ui.plan.never");
  // The overview goes by the same answer as its line about the next waking.
  const nothingWakes = plan.saved ? overview.data?.next_wake?.without === "not_set_up" : !setUp;
  if (nothingWakes) return t("admin.ui.plan.not_set_up");
  const times = n === 1 ? t("admin.ui.plan.once") : t("admin.ui.plan.times", { n });
  // The overview names the next waking itself, and always anew; a time gone by is not the next.
  if (plan.saved || !next || new Date(next) < new Date()) return times;
  return `${times} ${t("admin.ui.plan.next", { time: wallTime(next) })}`;
}

// The picture; the same stands below in words, so programs that read aloud skip its cells.
function planGrid(rows) {
  const now = new Date();
  const today = (now.getDay() + 6) % 7;
  const hours = [...Array(24).keys()];
  const cell = (row, hour) => {
    const marks = [
      ["night", row.quiet, t("admin.ui.plan.quiet")],
      ["archive", row.archive, t("admin.ui.plan.archive")],
      ["wake", row.wake, t("admin.ui.plan.wake")],
    ].filter(([, open]) => open.includes(hour));
    const classes = ["slot", ...marks.map(([name]) => name)];
    if (row.day === today && hour === now.getHours()) classes.push("now");
    const title = [`${t(DAY_TEXTS[row.day])} ${hour}:00`, ...marks.map(([, , name]) => name)].join(", ");
    return h("span", { class: classes.join(" "), title });
  };
  return h(
    "div",
    { class: "week", role: "img", "aria-label": t("admin.ui.plan.picture") },
    h("span", {}),
    hours.map((hour) => h("span", { class: "hour" }, hour % 3 ? null : String(hour))),
    rows.map((row) => [h("span", {}, t(DAY_TEXTS[row.day])), hours.map((hour) => cell(row, hour))]),
  );
}

function planLegend(saving) {
  const entry = (name, text) => h("span", {}, h("i", { class: `sample ${name}` }), text);
  return h(
    "div",
    { class: "legend", "aria-hidden": "true" },
    entry("night", t("admin.ui.plan.quiet")),
    entry("archive", t("admin.ui.plan.archive")),
    saving ? entry("wake", t("admin.ui.plan.wake")) : null,
    entry("now", t("admin.ui.plan.now")),
  );
}

function planTable(rows, saving) {
  const head = [t("admin.ui.plan.day"), t("admin.ui.plan.quiet"), t("admin.ui.plan.archive")];
  if (saving) head.push(t("admin.ui.plan.wake"));
  const line = (row) =>
    h(
      "tr",
      {},
      h("th", { scope: "row" }, t(DAY_TEXTS[row.day])),
      h("td", {}, hoursText(row.quiet)),
      h("td", {}, hoursText(row.archive)),
      saving ? h("td", {}, hoursText(row.wake, true)) : null,
    );
  const toggle = ({ target }) => {
    if (target.isConnected) plan.text = target.open;
  };
  return h(
    "details",
    { open: plan.text, on: { toggle } },
    h("summary", { id: "plan-text" }, t("admin.ui.plan.as_text")),
    h(
      "div",
      { class: "scroll" },
      h(
        "table",
        {},
        h("thead", {}, h("tr", {}, head.map((name) => h("th", { scope: "col" }, name)))),
        h("tbody", {}, rows.map(line)),
      ),
    ),
  );
}

// The plan on the page about waking, and where its free days are set: those are on another page. In
// continuous operation it says that nothing wakes there.
function drawWaking() {
  const freeDays = h(
    "p",
    { class: "sub note" },
    t("admin.ui.waking.free_days"),
    " ",
    link(t("admin.ui.waking.free_days_change"), () => jump(FREE_DAYS)),
  );
  if (energySaving()) return h("div", {}, planView(), freeDays);
  const toMode = () => {
    const { page } = places.get(REST_DAYS);
    const section = page.sections.find((other) => other.widget === "mode");
    goTo(page.name);
    const target = section && document.getElementById(sectionId(page, section));
    target?.scrollIntoView({ block: "center" });
    target?.classList.add("flash");
    focusOn("mode");
  };
  return h(
    "div",
    {},
    h("div", { class: "reason" }, t("admin.ui.waking.continuous"), " ", link(t("admin.ui.waking.change"), toMode)),
    planView(),
    freeDays,
  );
}

// --- Overview -------------------------------------------------------------------------------
//
// Read anew every `OVERVIEW_MS` while it is shown in a visible window, and at once on coming back;
// never twice at the same time. This is no use of the page: the server still ends after its idle
// time (only `/api/overview` does not count there; the plan is asked again only when it does not fit,
// and at most `PLAN_TRIES` times).
// Every part of the answer has its own `problem`; the others are shown all the same.

const OVERVIEW_MS = 30000;
const overview = {
  data: null,
  at: null,
  trouble: null,
  asking: false,
  timer: 0,
  tiles: null,
  changes: null,
  quotaText: false, // whether the text of the calculator is open
};

function startPage() {
  overview.tiles = h("div", {});
  overview.changes = h("div", {});
  const week = allSections().find(({ section }) => section.widget === "week_plan")?.section;
  const parts = h(
    "div",
    {},
    overview.tiles,
    week ? tile("week", week.title, explained(week.text), drafts.size ? h("p", {}, t("admin.ui.overview.saved")) : null, planView(true)) : null,
    overview.changes,
  );
  showOverview();
  clearTimeout(overview.timer);
  overview.timer = setTimeout(followOverview);
  return parts;
}

const overviewOpen = () => Boolean(overview.tiles?.isConnected) && !document.hidden && !ended;

async function followOverview() {
  clearTimeout(overview.timer);
  if (overview.asking || !overviewOpen()) return;
  overview.asking = true;
  const answer = await ask("/api/overview");
  overview.asking = false;
  if (ended) return;
  // Without an answer the last overview stays; it is asked again later.
  if (answer.failed) overview.trouble = answer.messages.map((message) => message.detail || message.code).join("; ") || "-";
  else Object.assign(overview, { data: answer, at: new Date(), trouble: null });
  whenSettled(() => {
    if (overview.tiles?.isConnected) showOverview();
    showPlan(); // only the mark for now moves on, nothing is asked
  });
  if (!answer.failed) repeatPlan();
  clearTimeout(overview.timer);
  if (overviewOpen()) overview.timer = setTimeout(followOverview, OVERVIEW_MS);
}

// The plan is asked anew if it failed, or if the operating mode has changed since outside the page.
function repeatPlan() {
  if (!plan.saved || !plan.view?.isConnected || !plan.tries) return;
  const other = plan.answer && plan.answer.energy_saving !== savingNow(overview.data);
  if (!plan.trouble && !other) return;
  plan.tries -= 1;
  askPlan(0);
}

// The operating mode as the server read it just now; without that as it was read with the page.
function savingNow(data) {
  const { part } = partOf(data, "next_wake");
  return part ? part.without !== "continuous" : isEnergySaving(state.values[REST_DAYS]);
}

// If the last answer failed, what stands there is pale, without green, and has a date.
function showOverview() {
  const { data, at, trouble } = overview;
  const day = trouble ? { weekday: "short", day: "numeric", month: "numeric" } : {};
  const clock = { hour: "2-digit", minute: "2-digit", second: "2-digit" };
  const time = at?.toLocaleString(languageTag(), { ...day, ...clock });
  const stale = Boolean(data && trouble);
  overview.changes.classList.toggle("outdated", stale);
  const reason = trouble === "-" ? "" : trouble;
  renew(
    overview.tiles,
    data ? h("p", { class: "sub as-of" }, t("admin.ui.overview.as_of", { time }), trouble ? null : [" ", t("admin.ui.overview.renews")]) : null,
    trouble
      ? h("div", { class: "reason" }, data ? t("admin.ui.overview.not_renewed") : t("admin.ui.overview.none"), technical(reason))
      : null,
    h(
      "div",
      { class: stale ? "tiles outdated" : "tiles" },
      data || trouble ? null : h("section", {}, t("admin.ui.overview.loading")),
      data ? [conditionTile(data, stale), faultsTile(data), quotaTile(data), aiTile(data)] : null,
      modulesTile(),
    ),
  );
  renew(overview.changes, data ? changesTile(data) : null);
}

function tile(name, title, text, ...content) {
  const id = `overview-${name}`;
  return h(
    "section",
    { id, "aria-labelledby": `${id}-title` },
    h("h2", { id: `${id}-title` }, title),
    text ? h("p", { class: "text" }, text) : null,
    content,
  );
}

// A part of the overview, or why there is nothing to show; a code unknown here gets a general
// sentence and stands with the reason.
function partOf(data, name) {
  const part = data[name] || { problem: { code: name, detail: "" } };
  if (!part.problem) return { part, trouble: null };
  const { code, detail } = part.problem;
  const known = Object.hasOwn(OVERVIEW_PROBLEMS, code);
  const sentence = known ? t(OVERVIEW_PROBLEMS[code]) : t("admin.ui.overview.problem.other");
  const reason = known ? detail : [code, detail].filter(Boolean).join(": ");
  return { part: null, trouble: h("div", { class: "reason" }, sentence, technical(reason)) };
}

const factLine = (name, value) => h("li", {}, h("span", {}, name), h("span", { class: "value" }, value));
const factList = (...lines) => h("ul", { class: "list" }, lines);

// Whether the AI does what it should; switched off on purpose is no fault, a breaker has a `since`.
const aiInOrder = ({ condition, since }) => condition === "ok" || (condition === "disabled" && !since);

// What keeps the computer from running without a fault: a sentence, or nothing. That the AI process
// does not run is normal for some minutes after a start, so alone it gets a sentence of its own.
function flaws(data) {
  const { part: faults } = partOf(data, "faults");
  const { part: ai } = partOf(data, "ai");
  const calm = faults && !faults.entries.length && !faults.failed.length;
  const quota = !partOf(data, "quota").trouble;
  if (calm && quota && ai?.condition === "running_not") return t("admin.ui.overview.alive.ai_not");
  const names = [
    calm ? null : t("admin.ui.overview.faults.title"),
    quota ? null : t("admin.ui.overview.quota.title"),
    ai && aiInOrder(ai) ? null : t("admin.ui.overview.ai.title"),
  ].filter(Boolean);
  return names.length ? t("admin.ui.overview.alive.see", { names: names.join(", ") }) : "";
}

function conditionTile(data, stale) {
  const alive = partOf(data, "alive");
  const waking = partOf(data, "next_wake");
  let headline = alive.trouble;
  if (alive.part?.alive) {
    const flaw = flaws(data);
    const fine = !flaw && !stale;
    const text = fine ? t("admin.ui.overview.alive.fine") : t("admin.ui.overview.alive.yes");
    headline = [
      h("div", { class: fine ? "big good" : "big" }, stale ? t("admin.ui.overview.alive.was") : text),
      flaw ? h("p", {}, flaw) : null,
    ];
  } else if (alive.part) {
    const { time, alarm_min: minutes } = alive.part;
    headline = [
      h("div", { class: "big bad" }, t("admin.ui.overview.alive.no", { time: wallTime(time) })),
      h("p", {}, t("admin.ui.overview.alive.no_text", { minutes: numberText(Math.round(minutes)) })),
    ];
  }
  // What is saved, not what is being changed: the page says what the scan computer does.
  const mode = savingNow(data) ? t("admin.ui.mode.saving.title") : t("admin.ui.mode.continuous.title");
  let next = waking.trouble;
  if (waking.part?.time) next = pageLink("waking", wallTime(waking.part.time), "overview-to-waking");
  else if (waking.part) {
    const { without } = waking.part;
    next = Object.hasOwn(WITHOUT_WAKING, without)
      ? t(WITHOUT_WAKING[without])
      : [t("admin.ui.overview.waking.other"), technical(without)];
  }
  return tile(
    "condition",
    t("admin.ui.overview.condition.title"),
    t("admin.ui.overview.condition.text"),
    headline,
    factList(
      alive.part?.alive
        ? factLine(t("admin.ui.overview.alive.last"), wallTime(alive.part.time))
        : null,
      factLine(t("admin.ui.overview.mode"), pageLink("times", mode, "overview-to-times")),
      factLine(t("admin.ui.overview.waking.next"), next),
    ),
  );
}

// Without a sign of life nobody knows what came after it: then no run counts as running, and that no
// fault is noted does not say that there is none.
function faultsTile(data) {
  const { part: alive } = partOf(data, "alive");
  const silent = !alive?.alive;
  const { part, trouble } = partOf(data, "faults");
  let content = trouble;
  if (part) {
    const { entries, failed, running } = part;
    const lines = [
      ...entries.map((entry) => entry.line),
      ...failed.map(({ folder, since, reason }) => [
        t("admin.ui.overview.faults.failed", { folder, time: wallTime(since) }),
        technical(reason),
      ]),
    ];
    const kind = running?.run_type;
    const what = Object.hasOwn(RUN_TYPES, kind) ? t(RUN_TYPES[kind]) : kind;
    const since = running && { what, time: wallTime(running.since) };
    const run = since && (silent ? t("admin.ui.overview.faults.begun", since) : t("admin.ui.overview.faults.running", since));
    const old = alive ? t("admin.ui.overview.faults.last_sign") : t("admin.ui.overview.faults.no_sign");
    content = [
      lines.length
        ? h("ul", { class: "list" }, lines.map((line) => h("li", {}, h("span", { class: "value" }, line))))
        : null,
      silent ? h("p", {}, old) : null,
      lines.length || silent ? null : h("p", {}, t("admin.ui.overview.faults.none")),
      run ? h("p", {}, run) : null,
    ];
  }
  return tile("faults", t("admin.ui.overview.faults.title"), t("admin.ui.overview.faults.text"), content);
}

// The text of the calculator is folded below the bars if the calculator itself says whether the
// provider declines (`refusal`, empty if not); otherwise only the text can say so and stays open.
function quotaTile(data) {
  const { part, trouble } = partOf(data, "quota");
  let content = trouble;
  if (part && !part.calculator) content = h("p", {}, t("admin.ui.overview.quota.off"));
  else if (part) {
    const text = part.text.trim() ? h("div", { class: "display" }, displayLines(part.text)) : null;
    const folded = text && part.levels.length > 0 && part.refusal != null;
    const toggle = ({ target }) => {
      if (target.isConnected) overview.quotaText = target.open;
    };
    content = [
      part.levels.map(drawLevel),
      part.levels.some((level) => level.legacy_mark != null)
        ? h("p", { class: "sub note" }, t("admin.ui.overview.quota.mark"))
        : null,
      folded && part.refusal ? h("div", { class: "reason" }, part.refusal) : null,
      folded
        ? h(
            "details",
            { open: overview.quotaText, on: { toggle } },
            h("summary", { id: "quota-text" }, t("admin.ui.overview.quota.as_text")),
            text,
          )
        : text,
      part.levels.length || part.text.trim() ? null : h("p", {}, t("admin.ui.overview.quota.empty")),
    ];
  }
  return tile(
    "quota",
    t("admin.ui.overview.quota.title"),
    t("admin.ui.overview.quota.text"),
    content,
    pageLink("quota", t("admin.ui.overview.quota.change"), "overview-to-quota"),
  );
}

// A level of the quota: the bar ends at 100, the number does not.
function drawLevel({ label, percent, legacy_mark: mark, until }) {
  const inside = (value) => `${Math.min(100, Math.max(0, value))}%`;
  const rounded = (value) => numberText(Math.round(value * 10) / 10);
  const filled = h("b", {});
  filled.style.width = inside(percent);
  const line = mark == null ? null : h("u", {});
  if (line) line.style.left = inside(mark);
  const notes = [
    mark == null ? "" : t("admin.ui.overview.quota.limit", { percent: rounded(mark) }),
    until ? t("admin.ui.overview.quota.until", { time: wallTime(until) }) : "",
  ].filter(Boolean);
  return h(
    "div",
    { class: "level" },
    h("div", { class: "head" }, h("span", {}, label), h("b", {}, t("admin.ui.overview.quota.used", { percent: rounded(percent) }))),
    h("div", { class: "gauge", "aria-hidden": "true" }, filled, line),
    notes.length ? h("div", { class: "sub" }, notes.join(" ")) : null,
  );
}

// The text of a calculator: lines with "- " in front are points, all others paragraphs.
function displayLines(text) {
  const parts = [];
  for (const line of text.split("\n").filter((other) => other.trim())) {
    if (!line.startsWith("- ")) parts.push(h("p", {}, line));
    else {
      if (parts.at(-1)?.nodeName !== "UL") parts.push(h("ul", {}));
      parts.at(-1).append(h("li", {}, line.slice(2)));
    }
  }
  return parts;
}

function aiTile(data) {
  const { part, trouble } = partOf(data, "ai");
  let content = trouble;
  if (part) {
    const { condition, connector, since, reason } = part;
    const known = Object.hasOwn(AI_CONDITIONS, condition);
    const word = known ? t(AI_CONDITIONS[condition]) : t("admin.ui.overview.ai.other");
    const time = since ? wallTime(since) : "";
    // Not running alone is no alarm: right after a start that is normal.
    const bad = known && condition !== "running_not" && !aiInOrder(part);
    content = [
      h(
        "p",
        { class: condition === "ok" ? "good" : bad ? "bad" : null },
        !connector && !since ? t("admin.ui.overview.ai.none") : word,
        time ? [" ", t("admin.ui.overview.ai.since", { time })] : null,
        technical(known ? reason : [condition, reason].filter(Boolean).join(": ")),
      ),
      connector || since ? aiWork(part) : null,
    ];
  }
  return tile(
    "ai",
    t("admin.ui.overview.ai.title"),
    t("admin.ui.overview.ai.text"),
    content,
    pageLink("ai", t("admin.ui.overview.ai.change"), "overview-to-ai"),
  );
}

function aiWork({ run_end: sessions, requests, maintenance, parties, initial_fill: archives, legacy }) {
  const waits = (wait) => {
    if (!wait) return null;
    const until = wait.until ? t("admin.ui.overview.ai.waits_until", { time: wallTime(wait.until) }) : t("admin.ui.overview.ai.waits");
    return h("span", { class: "sub" }, until, wait.reason ? ` ${wait.reason}` : null);
  };
  const running = sessions.map(({ dossier, since }) =>
    h(
      "span",
      { class: "sub" },
      dossier || t("admin.ui.overview.ai.no_dossier"),
      since ? ` ${t("admin.ui.overview.ai.since", { time: wallTime(since) })}` : null,
    ),
  );
  const waiting = requests.map(({ dossier, wait }) => h("span", { class: "sub" }, dossier, waits(wait)));
  const rest = legacy ? t("admin.ui.overview.ai.archives_of", { filled: legacy.filled, open: legacy.open }) : t("admin.ui.overview.ai.archives_off");
  // Only with a cutoff date.
  const onlyText = legacy?.only_text != null ? t("admin.ui.overview.ai.archives_only_text", { n: legacy.only_text }) : null;
  return factList(
    factLine(t("admin.ui.overview.ai.sessions"), [String(sessions.length), running]),
    factLine(t("admin.ui.overview.ai.requests"), [String(requests.length), waiting]),
    maintenance ? factLine(t("admin.ui.overview.ai.maintenance"), waits(maintenance)) : null,
    parties ? factLine(t("admin.ui.overview.ai.parties"), String(parties)) : null,
    factLine(t("admin.ui.overview.ai.archives"), [
      rest,
      onlyText ? h("span", { class: "sub" }, onlyText) : null,
      legacy?.forecast ? h("span", { class: "sub" }, legacy.forecast) : null,
      waits(archives),
    ]),
  );
}

function modulesTile() {
  const saved = state.values[ADDONS] || [];
  const lines = modulesOf("addon").map((module) => {
    const on = saved.includes(module.name);
    const trouble = troubleParts(module, on);
    return factLine(
      module.page ? pageLink(module.page, module.title, `overview-to-module-${module.name}`) : module.title,
      [
        h("span", { class: on && !trouble ? "good" : null }, on ? t("admin.ui.overview.modules.on") : t("admin.ui.overview.modules.off")),
        trouble ? h("span", { class: "sub" }, trouble) : null,
      ],
    );
  });
  return tile("modules", t("admin.ui.overview.modules.title"), t("admin.ui.overview.modules.text"), factList(lines));
}

function changesTile(data) {
  const { part, trouble } = partOf(data, "changes");
  let content = trouble;
  if (part && !part.entries.length) content = h("p", {}, t("admin.ui.overview.changes.none"));
  else if (part) {
    const seen = new Map();
    const line = ({ time, key, value, reason }) => {
      const mark = `overview-change-${time}-${key}`;
      const n = (seen.get(mark) || 0) + 1;
      seen.set(mark, n);
      const label = state.settings[key]?.label || key;
      const name = places.has(key) ? link(label, () => jump(key), { id: `${mark}-${n}` }) : label;
      return h(
        "tr",
        {},
        h("td", {}, wallTime(time)),
        h("td", {}, name, places.has(key) ? h("span", { class: "sub" }, whereText(key)) : null),
        h("td", {}, shorten(loggedValue(key, value), 200)),
        h("td", {}, reason),
      );
    };
    const head = [
      t("admin.ui.overview.changes.when"),
      t("admin.ui.review.setting"),
      t("admin.ui.review.after"),
      t("admin.ui.overview.changes.reason"),
    ];
    content = h(
      "div",
      { class: "scroll" },
      h(
        "table",
        { class: "log" },
        h("thead", {}, h("tr", {}, head.map((name) => h("th", { scope: "col" }, name)))),
        h("tbody", {}, part.entries.map(line)),
      ),
    );
  }
  return tile("changes", t("admin.ui.overview.changes.title"), t("admin.ui.overview.changes.text"), content);
}

// The log holds JSON for a set value and the bare word for a learned one.
function loggedValue(key, text) {
  const shape = state.settings[key];
  let value = text;
  try {
    value = JSON.parse(text);
  } catch {
    return text;
  }
  return shape && Array.isArray(shape.default) === Array.isArray(value) ? shown(key, value) : text;
}

// --- Sections: rows and tables --------------------------------------------------------------

// Page and section of a setting: names such as "Starts at" exist several times.
function whereText(key) {
  const place = places.get(key);
  if (!place) return "";
  return [place.page.title, place.section.title].filter(Boolean).join(PART);
}

const inputId = (key) => `field-${key}`;
const rowId = (key) => `row-${key}`;
const sectionId = (page, section) => `section-${page.name}-${section.name}`;

// What a field shows and does, in a row as in a table.
function fieldParts(field, compact) {
  const { key } = field;
  const shape = state.settings[key];
  const rejected = rejectedLine(inputId(key));
  const spot = {
    id: inputId(key),
    key,
    shape,
    compact,
    label: shape.label,
    hint: shape.explanation,
    value: valueOf(key),
    suggestions: field.suggestions || [],
    long: field.long,
    set: (value) => {
      forgetRejection(inputId(key));
      rejected.hidden = true;
      change(key, value);
    },
    reject: (text) => showRejection(rejected, inputId(key), shape.label, text),
  };
  const control = field.read_only
    ? h("span", { id: spot.id, class: "code fixed" }, shown(key, spot.value))
    : controlFor(spot);
  const badge = h("span", { class: "badge", hidden: true }, t("admin.ui.field.differs"));
  const back = link(t("admin.ui.field.reset"), () => {
    reset(key);
    focusOn(spot.id);
  });
  back.setAttribute("aria-label", t("admin.ui.field.reset_of", { name: shape.label }));
  back.title = shorten(t("admin.ui.field.default", { value: shown(key, shape.default) }), 160);
  const refresh = () => {
    const standard = field.read_only || sameValue(key, valueOf(key), shape.default);
    badge.hidden = standard;
    back.hidden = standard;
  };
  refresh();
  return { shape, control, rejected, badge, back, refresh };
}

function drawRow(field) {
  const { key } = field;
  const wide = state.settings[key].type === "object";
  const row = h("div", { class: wide ? "row wide" : "row", id: rowId(key) });
  let parts;
  const refresh = () => {
    row.classList.toggle("open", isOpen(key));
    parts.refresh();
  };
  const redrawRow = () => {
    parts = fieldParts(field, false);
    const { shape, control, rejected, badge, back } = parts;
    const line = [shape.unit && h("span", { class: "unit" }, shape.unit), badge, back];
    row.replaceChildren(
      h("div", { class: "name" }, h("label", { for: inputId(key) }, shape.label)),
      h(
        "div",
        {},
        h("div", { class: "control" }, wide ? null : control, ...line),
        wide ? control : null,
        rejected,
        h("div", { class: "hint", id: `hint-${inputId(key)}` }, explained(shape.explanation, shape)),
        advanced ? h("code", {}, key) : null,
      ),
    );
    refresh();
  };
  redrawRow();
  drawn.set(key, { refresh, redraw: redrawRow });
  return row;
}

function drawCell(field) {
  const { key } = field;
  const cell = h("td", { id: rowId(key) });
  let parts;
  const refresh = () => {
    cell.classList.toggle("open", isOpen(key));
    parts.refresh();
  };
  const redrawCell = () => {
    parts = fieldParts(field, true);
    cell.replaceChildren(parts.control, parts.rejected, h("div", {}, parts.back));
    refresh();
  };
  redrawCell();
  drawn.set(key, { refresh, redraw: redrawCell });
  return cell;
}

// The fields of a table stand row by row. A column of which nothing is to be seen is left out.
function drawTable(section, visible) {
  const width = section.columns.length;
  const at = (row, column) => section.fields[row * width + column];
  const columns = section.columns
    .map((column, n) => ({ ...column, n }))
    .filter(({ n }) => section.rows.some((_, row) => visible.includes(at(row, n))));
  const head = h("tr", {}, h("th", { scope: "col" }), ...columns.map((c) => h("th", { scope: "col" }, c.title)));
  const body = section.rows.map((row, n) => {
    const cells = columns.map((column) => {
      const field = at(n, column.n);
      return visible.includes(field) ? drawCell(field) : h("td");
    });
    const first = at(n, 0);
    const title = first ? plainText(state.settings[first.key].explanation, state.settings[first.key]) : null;
    return h("tr", {}, h("th", { scope: "row", title }, row.title), ...cells);
  });
  return h("div", { class: "scroll" }, h("table", {}, h("thead", {}, head), h("tbody", {}, ...body)));
}

function holds(condition) {
  if (!condition) return true;
  const value = valueOf(condition.key);
  return Array.isArray(value) ? value.includes(condition.value) : value === condition.value;
}

// Whether the section belongs to what is chosen; the others are not shown at all.
const isChosen = (section) => !CHOICES.includes(section.condition?.key) || holds(section.condition);

function isLocked(page, section) {
  if (!holds(section.condition)) return true;
  if (section.addon?.kind === "addon" && !addonOn(section.addon.name)) return true;
  return page.name === "waking" && !energySaving() && !section.widget;
}

// Is every day a rest day, energy saving mode applies: one click on a day would end it unnoticed.
const isHidden = (field) => field.key === REST_DAYS && energySaving();

// Returns the section, or nothing if it has nothing to show, and how many fields wait for the
// advanced view.
function drawSection(page, section) {
  if (!isChosen(section)) return { element: null, waiting: 0 };
  const known = section.fields.filter((field) => field.key in state.settings && !isHidden(field));
  const visible = known.filter((field) => advanced || !(field.advanced || section.advanced));
  const waiting = known.length - visible.length;
  if (section.advanced && !advanced) return { element: null, waiting };

  const widget = Object.hasOwn(WIDGETS, section.widget) ? WIDGETS[section.widget] : null;
  const plain = visible.filter((field) => !widget?.covers?.includes(field.key));
  const content = [];
  const view = widget?.draw(section, page);
  if (view && !widget.below) content.push(view);
  if (section.columns.length && plain.length) content.push(drawTable(section, plain));
  const rows = section.columns.length ? [] : plain.map(drawRow);
  rows.push(...section.secrets.map(secretRow).filter(Boolean));
  if (view && widget.below) rows.push(view);
  if (rows.length) content.push(h("div", { class: "rows" }, rows));
  if (!content.length) return { element: null, waiting };
  // Once for the section instead of below every field.
  if (visible.some((field) => WAKE_KEYS.has(field.key))) {
    content.push(h("p", { class: "sub note" }, t("admin.ui.section.setup_again")));
  }

  const locked = isLocked(page, section);
  let reason = null;
  if (!holds(section.condition) && section.condition.value === true) {
    const name = state.settings[section.condition.key]?.label || section.condition.key;
    reason = h("div", { class: "reason" }, t("admin.ui.section.needs", { name }));
  }
  if (locked) for (const part of content) part.inert = true;
  const id = sectionId(page, section);
  const element = h(
    "section",
    { id, class: locked ? "locked" : null, "aria-labelledby": `title-${id}` },
    h("h2", { id: `title-${id}` }, widget?.title?.() || section.title),
    section.text && !widget?.title ? h("p", { class: "text" }, explained(section.text)) : null,
    reason,
    content,
  );
  return { element, waiting };
}

// --- Pages ----------------------------------------------------------------------------------

function drawPage(page) {
  const parts = page.sections
    .filter((section) => section.widget || !isInEditor(page, section))
    .map((section) => drawSection(page, section));
  const waiting = parts.reduce((sum, part) => sum + part.waiting, 0);
  const more =
    waiting === 1 ? t("admin.ui.advanced.one") : t("admin.ui.advanced.many", { n: waiting });
  return [
    h("h1", {}, page.title),
    page.intro ? h("p", { class: "intro" }, explained(page.intro)) : null,
    pageHead(page),
    ...parts.map((part) => part.element),
    waiting ? link(more, showAdvanced) : null,
  ];
}

function drawStart() {
  return [
    h("h1", {}, t("admin.ui.start.title")),
    h("p", { class: "sub" }, t("admin.ui.start.intro")),
    startPage(),
  ];
}

function drawProblem() {
  return [
    h("h1", {}, t("admin.ui.problem.title")),
    h("p", { class: "intro" }, t("admin.ui.problem.text")),
    h("div", { class: "reason" }, state.problem),
    drafts.size ? h("p", {}, t("admin.ui.problem.kept", { n: drafts.size })) : null,
    button(t("admin.ui.reload"), () => load()),
  ];
}

function drawResults() {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const hits = [];
  for (const [key, { page, section }] of places) {
    const shape = state.settings[key];
    if (!shape || !isChosen(section)) continue;
    const name = shape.label.toLowerCase();
    const all = [name, page.title, section.title, key, plainText(shape.explanation, shape)].join(" ").toLowerCase();
    if (words.every((word) => all.includes(word))) {
      hits.push({ key, label: shape.label, inName: words.every((word) => name.includes(word)) });
    }
  }
  hits.sort((a, b) => b.inName - a.inName);
  const title = hits.length === 1 ? "admin.ui.search.one" : "admin.ui.search.many";
  const heading = t(title, { n: hits.length, query });
  frame.found.textContent = heading;
  const items = hits.map(({ key, label }) =>
    h(
      "li",
      {},
      h("span", {}, link(label, () => jump(key)), h("span", { class: "sub" }, whereText(key))),
      h("span", { class: "value" }, shorten(shown(key, valueOf(key)), 60)),
    ),
  );
  return [
    h("h1", {}, heading),
    h("p", { class: "sub" }, hits.length ? t("admin.ui.search.hint") : t("admin.ui.search.nothing")),
    hits.length ? h("section", {}, h("ul", { class: "list" }, items)) : null,
  ];
}

function drawMain() {
  drawn.clear();
  watchers.clear();
  jobViews.clear();
  if (!query) frame.found.textContent = "";
  const page = state.problem ? null : state.pages.find((other) => other.name === current);
  let content;
  if (state.problem) content = drawProblem();
  else if (query) content = drawResults();
  else content = page ? drawPage(page) : drawStart();
  frame.main.replaceChildren(...content.filter(Boolean));
  const name = page?.title || t("admin.ui.start.title");
  document.title = state.problem ? t("admin.ui.title") : `${name} \u2013 ${t("admin.ui.title")}`;
  keepRejection();
}

// Draws the page anew because a setting changed what it shows; focus and scroll position stay.
function redraw() {
  const back = focusNow();
  drawMain();
  back();
}

// Remembers where the focus is; what it returns puts it back there after drawing.
function focusNow() {
  const { id, selectionStart: from, selectionEnd: to } = document.activeElement || {};
  return () => {
    if (!id) return;
    // With the seventh rest day their row disappears; the operating mode decides about them now.
    const hidden = id.startsWith(`${inputId(REST_DAYS)}-`) && !document.getElementById(id);
    focusOn(hidden ? "mode" : id);
    const { activeElement: element } = document;
    if (from != null && element?.id === id) element.setSelectionRange?.(from, to);
  };
}

// Puts the focus on the element, or on the first one within it that can take it.
function focusOn(id) {
  const element = document.getElementById(id);
  if (!element || element === document.activeElement) return;
  const selector = "input, select, textarea, button, summary";
  const target = element.matches(`${selector}, a[href], [role=treeitem]`)
    ? element
    : element.querySelector("[type=radio]:checked") || element.querySelector(selector);
  target?.focus({ preventScroll: true });
}

function setAdvanced(on) {
  advanced = on;
  frame.advanced.checked = on;
  drawMain();
}

// From the link at the end of a page: the focus goes to the first setting that was not there.
function showAdvanced() {
  const before = new Set(drawn.keys());
  setAdvanced(true);
  const first = [...drawn.keys()].find((key) => !before.has(key));
  if (first) focusOn(inputId(first));
}

function clearSearch() {
  query = "";
  frame.search.value = "";
}

function readAddress() {
  const name = location.hash.slice(1); // compared with plain names only, so not decoded
  current = state.pages?.some((page) => page.name === name) ? name : START;
}

function goTo(name) {
  if (location.hash.slice(1) !== name) history.pushState(null, "", `#${name}`);
  clearSearch();
  current = name;
  drawMain();
  refreshNavigation();
}

// Shows a setting on its page, with the advanced view if it needs that; `id` names a field or an
// entry in its object list. On the page of the dossier the tree leads there.
function jump(key, id = inputId(key)) {
  const place = places.get(key);
  if (!place) return;
  if (isInEditor(place.page, place.section)) {
    unfold(id);
    goTo(place.page.name);
    editor.show(id);
    return;
  }
  if ((place.field.advanced || place.section.advanced) && !advanced) setAdvanced(true);
  unfold(id);
  goTo(place.page.name);
  let section = place.section;
  // Hidden in energy saving mode; the operating mode decides about it.
  if (isHidden(place.field)) section = place.page.sections.find((s) => s.widget === "mode") || section;
  const target =
    (id === inputId(key) ? null : document.getElementById(id)) ||
    document.getElementById(rowId(key)) ||
    document.getElementById(sectionId(place.page, section)) ||
    frame.main;
  target.scrollIntoView({ block: "center" });
  target.classList.add("flash");
  focusOn(id);
}

// --- Frame: navigation, search, notices, foot -----------------------------------------------

function drawFrame() {
  readAddress();
  const app = document.getElementById("app");
  frame.links = new Map();
  frame.main = h("main", { tabindex: "-1" });
  frame.search = h("input", {
    type: "search",
    id: "search",
    placeholder: t("admin.ui.search.placeholder"),
    "aria-label": t("admin.ui.search.label"),
    on: {
      input: () => {
        query = frame.search.value.trim();
        drawMain();
      },
    },
  });
  frame.search.value = query;
  frame.advanced = h("input", {
    type: "checkbox",
    role: "switch",
    class: "switch",
    id: "advanced",
    on: { change: () => setAdvanced(frame.advanced.checked) },
  });
  frame.advanced.checked = advanced;
  frame.count = h("span", { role: "status" });
  frame.foot = h(
    "div",
    { class: "foot", hidden: true },
    frame.count,
    button(t("admin.ui.foot.discard"), discard),
    button(t("admin.ui.foot.review"), review, { class: "button main" }),
  );
  frame.found = h("div", { role: "status", class: "unseen" });
  // The notices outlive drawing the frame anew: they speak of what happened before.
  frame.notices ??= h("div", { role: "status" });
  const bar = h(
    "div",
    { class: "bar" },
    frame.search,
    h("label", {}, frame.advanced, t("admin.ui.advanced.switch")),
  );
  const toContent = () => {
    frame.main.focus();
    frame.main.scrollIntoView();
  };
  app.replaceChildren(
    button(t("admin.ui.skip"), toContent, { class: "button skip" }),
    frame.found,
    h(
      "div",
      { class: "layout" },
      h(
        "aside",
        {},
        h("div", { class: "brand" }, t("admin.ui.brand"), h("small", {}, t("admin.ui.title"))),
        state.problem ? null : drawNavigation(),
        button(t("admin.ui.stop.button"), stop, { class: "stop" }),
      ),
      h("div", {}, h("div", { class: "top" }, frame.notices, state.problem ? null : bar), frame.main),
    ),
    frame.foot,
  );
  drawMain();
  refreshNavigation();
  refreshFoot();
}

function drawNavigation() {
  const entry = (name, title) => {
    const note = h("i");
    const element = h("a", { href: `#${name}` }, title, note);
    // Also from the results of the search back to the page that is already in the address.
    element.addEventListener("click", (event) => {
      if (event.ctrlKey || event.shiftKey || event.metaKey) return;
      event.preventDefault();
      goTo(name);
      scrollTo(0, 0);
    });
    frame.links.set(name, { element, note });
    return element;
  };
  const groups = state.groups.map((group) => [
    h("h2", {}, group.title),
    ...state.pages.filter((page) => page.group === group.name).map((page) => entry(page.name, page.title)),
  ]);
  return h("nav", { "aria-label": t("admin.ui.navigation") }, entry(START, t("admin.ui.start.title")), ...groups);
}

function isOff(page) {
  if (page.addon?.kind === "addon") return !addonOn(page.addon.name);
  if (page.name === "waking") return !energySaving();
  const key = Object.hasOwn(SWITCHED_PAGES, page.name) ? SWITCHED_PAGES[page.name] : null;
  return key !== null && valueOf(key) === false;
}

// Only changes the links that are there: a click that is just happening must not lose its link.
function refreshNavigation() {
  if (state.problem) return;
  const open = new Map();
  for (const key of drafts.keys()) {
    const name = places.get(key)?.page.name;
    open.set(name, (open.get(name) || 0) + 1);
  }
  for (const [name, { element, note }] of frame.links) {
    const page = state.pages.find((other) => other.name === name);
    const off = page ? isOff(page) : false;
    const count = open.get(name);
    element.classList.toggle("current", name === current);
    element.classList.toggle("off", off);
    if (name === current) element.setAttribute("aria-current", "page");
    else element.removeAttribute("aria-current");
    note.textContent = count ? t("admin.ui.nav.open", { n: count }) : off ? t("admin.ui.nav.off") : "";
  }
}

function refreshFoot() {
  const n = drafts.size;
  frame.foot.hidden = n === 0 || Boolean(state.problem);
  frame.count.textContent = n === 1 ? t("admin.ui.foot.one") : t("admin.ui.foot.many", { n });
}

function discard() {
  drafts.clear();
  rejections.clear();
  refused = null;
  hideNotice("refused");
  editor.forgetStep();
  drawMain();
  refreshNavigation();
  refreshFoot();
  frame.main.focus({ preventScroll: true });
}

// One notice per name, above the search; `close` offers to put it away.
function showNotice(name, text, { good = false, action = null } = {}) {
  if (!frame.notices) return;
  hideNotice(name);
  const close = link(t("admin.ui.close"), () => hideNotice(name));
  const notice = h("div", { class: good ? "notice good" : "notice" }, h("span", {}, text), action || close);
  notice.dataset.name = name;
  frame.notices.append(notice);
}

function hideNotice(name) {
  for (const notice of [...(frame.notices?.children || [])]) {
    if (notice.dataset.name === name) notice.remove();
  }
}

let gone = false;
function showGone(now) {
  if (now === gone || ended) return;
  gone = now;
  if (!now) return hideNotice("gone");
  const again = link(t("admin.ui.gone.retry"), () => ask("/api/plan", { changes: {} }));
  showNotice("gone", t("admin.ui.gone.text"), { action: again });
}

// The very first answer failed: there are no texts yet, only what the server said.
// Without any answer the sentence of `index.html` stays.
function drawFailure(answer) {
  if (!answer.messages.length) return;
  const text = answer.messages.map((message) => [message.code, message.detail].filter(Boolean).join(": "));
  document.getElementById("app").replaceChildren(h("main", {}, text.join("\n")));
}

// --- Dialog: compare and save ---------------------------------------------------------------

const dialog = document.getElementById("dialog");
let busy = false;

function drawDialog(title, content, buttons) {
  dialog.replaceChildren(
    h("h2", { id: "dialog-title" }, title),
    ...content.filter(Boolean),
    h("div", { class: "control buttons" }, buttons),
  );
  if (!dialog.open) dialog.showModal();
}

// While an answer is awaited, nothing in the dialog can be pressed.
function setBusy(now) {
  busy = now;
  for (const element of dialog.querySelectorAll("button")) element.disabled = now;
}

// From the foot of the page. Was an entry refused by the very click that opens this, the user
// has to see that first.
function review() {
  if (!refused) return openReview();
  document.getElementById(refused.id)?.scrollIntoView({ block: "center" });
  focusOn(refused.id);
}

const closeButton = () => button(t("admin.ui.review.back"), () => dialog.close());

// A setting before and after; of an object list only what changed in it.
function shownChange(key, before, after) {
  const shape = state.settings[key]; // none for an add-on that only a backup brings back
  if (shape?.type !== "object") return [shown(key, before), shown(key, after)];
  const lines = entryChanges(shape, before || [], after || []);
  return [lines.before.join("\n"), lines.after.join("\n")];
}

// The table of all changes, each as [key, before, after].
function comparison(changes) {
  const rows = changes.map(([key, old, now]) => {
    const [before, after] = shownChange(key, old, now);
    return h(
      "tr",
      {},
      h("td", {}, state.settings[key]?.label || key, h("small", {}, whereText(key))),
      h("td", {}, before),
      h("td", {}, h("b", {}, after)),
    );
  });
  const heads = [t("admin.ui.review.setting"), t("admin.ui.review.before"), t("admin.ui.review.after")];
  return h(
    "table",
    {},
    h("thead", {}, h("tr", {}, ...heads.map((text) => h("th", { scope: "col" }, text)))),
    h("tbody", {}, rows),
  );
}

// The unsaved changes that mean something for the finished dossiers. One that is reset stands there
// with the value that applies afterwards.
const dossierChanges = () =>
  Object.fromEntries(
    [...drafts].filter(([key]) => DOSSIER_KEYS.has(key)).map(([key, { value }]) => [key, value]),
  );

// What the server says about them (`settings_change.as_data`); nothing if it cannot say it now.
async function askConsequences(changes) {
  const { dossiers } = await ask("/api/plan", { changes });
  return dossiers || null;
}

// Its sentences: `groups` with a title and lines, `notes` on the whole.
const consequenceLines = ({ groups, notes }) => [
  groups.map(({ title, lines }) => [h("p", {}, title), h("ul", {}, lines.map((line) => h("li", {}, line)))]),
  notes.map((note) => h("p", {}, note)),
];

function drawConsequences() {
  const changes = dossierChanges();
  if (!Object.keys(changes).length) return null;
  const element = h("div", { class: "reason consequences", role: "status" }, t("admin.ui.dossiers.loading"));
  askConsequences(changes).then((found) => {
    const heading = h("h3", {}, t("admin.ui.dossiers.title"));
    const lines = found ? [heading, consequenceLines(found)] : [t("admin.ui.dossiers.unknown")];
    element.replaceChildren(...lines.flat(Infinity));
    // What stands below has moved down, also the input somebody is typing in.
    if (dialog.contains(document.activeElement)) document.activeElement.scrollIntoView({ block: "nearest" });
  });
  return element;
}

// Old against new, the consequences and the reason. `why` keeps what was already typed;
// `notes` are elements that say what stood in the way of saving.
function openReview({ why = "", notes = [] } = {}) {
  const table = comparison([...drafts].map(([key, draft]) => [key, state.values[key], draft.value]));
  const saved = isEnergySaving(state.values[REST_DAYS]);
  const setup = [...drafts.keys()].some((key) => WAKE_KEYS.has(key)) && (saved || energySaving());
  const missing = h("div", { class: "bad", id: "why-missing", role: "alert", hidden: true }, t("admin.ui.error.no_reason"));
  const input = h("input", {
    type: "text",
    class: "why",
    id: "why",
    autocomplete: "off",
    "aria-required": "true",
    "aria-describedby": "why-missing",
  });
  input.value = why;
  const send = button(t("admin.ui.review.save"), () => submit(), { class: "button main" });
  const submit = () => {
    if (busy) return;
    if (!input.value.trim()) {
      missing.hidden = false;
      input.focus();
      return;
    }
    save(input.value.trim());
  };
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") submit();
  });
  const typed = waitingSecrets();
  drawDialog(
    t("admin.ui.review.title"),
    [
      ...notes,
      typed ? h("div", { class: "reason" }, typed) : null,
      h("div", { class: "scroll" }, table),
      drawConsequences(),
      h("p", {}, t("admin.ui.review.effect")),
      setup ? h("div", { class: "reason" }, t("admin.ui.review.setup")) : null,
      h("label", { for: "why" }, t("admin.ui.review.why")),
      input,
      missing,
    ],
    [closeButton(), send],
  );
  input.focus();
}

async function save(why) {
  const sent = new Map(drafts);
  const changes = {};
  const remove = [];
  for (const [key, draft] of sent) {
    if (draft.reset) remove.push(key);
    else changes[key] = draft.value;
  }
  setBusy(true);
  const answer = await ask("/api/save", { stamp: state.stamp, changes, remove, reason: why });
  setBusy(false);
  if (!answer.ok) {
    noteRejections(answer.messages || []);
    drawMain();
    return openReview({ why, notes: [refusal(answer, why)] });
  }
  rejections.clear();
  // Only what was sent is saved; what changed since then stays a change.
  for (const [key, draft] of sent) {
    state.values[key] = draft.value;
    if (same(drafts.get(key)?.value, draft.value)) drafts.delete(key);
  }
  dialog.close();
  await load();
  // Whoever types on already keeps the cursor.
  if (!document.activeElement?.id) frame.main.focus({ preventScroll: true });
  showNotice("saved", t("admin.ui.saved"), { good: true });
  if (answer.setup_again) showNotice("setup", t("admin.ui.saved_setup"));
}

// Why nothing was saved, and what to do about it.
function refusal(answer, why) {
  if (answer.gone) return h("div", { class: "reason", role: "alert" }, t("admin.ui.gone.saving"));
  if (answer.reason === "changed_meanwhile") {
    const again = button(t("admin.ui.review.keep"), () => reloadAndKeep(why));
    return h("div", { class: "reason", role: "alert" }, h("p", {}, t("admin.ui.error.changed_meanwhile")), again);
  }
  return refusedParts(answer.messages, messageText({ code: answer.reason || "invalid" }), {
    unsure: t("admin.ui.review.unsure"),
    parts: messageParts,
  });
}

// The messages of a refusal under a title. If the server broke off somewhere on the way, nobody
// knows whether before or after writing: `unsure` says what to do then instead of the title, so of
// the message only the reason stands below it.
function refusedParts(messages, title, { unsure = title, parts = namedParts } = {}) {
  const isAborted = (message) => message.code === "aborted";
  const items = messages
    .filter((message) => !isAborted(message) || message.detail)
    .map((message) =>
      h("li", {}, isAborted(message) ? h("span", { class: "code" }, message.detail) : parts(message)),
    );
  const heading = messages.some(isAborted) ? unsure : title;
  return h("div", { class: "reason", role: "alert" }, heading, items.length ? h("ul", {}, items) : null);
}

// Without a link: what is wrong stands in the backup, not in the setting on the page.
function namedParts(message) {
  return message.label ? [`${message.label}: `, ...reasonParts(message)] : reasonParts(message);
}

function messageParts(message) {
  if (!message.label) return reasonParts(message);
  if (!places.has(message.key)) return [`${message.label}: `, ...reasonParts(message)];
  const show = () => {
    dialog.close();
    jump(message.key, placeOf(message).id);
  };
  return [link(message.label, show), ": ", ...reasonParts(message)];
}

// What a message says without its place: the sentence, the limits there, the technical reason.
function reasonParts(message) {
  if (message.code === "no_secrets_file") return noFileParts();
  const parts = [messageText(message)];
  const { shape } = placeOf(message);
  if (message.code === "invalid_value" && shape) parts.push(" ", limitsText(shape));
  // Here the reason of the server would only say the sentence once more, in English.
  const said = ["action_running", "not_running"].includes(message.code);
  if (message.detail && !said) parts.push(" ", h("span", { class: "code" }, message.detail));
  return parts;
}

// Takes over what changed in the config meanwhile; the own changes stay and are compared anew.
async function reloadAndKeep(why) {
  if (busy) return;
  setBusy(true);
  const { ok, lost } = await load();
  setBusy(false);
  if (state.problem) return dialog.close();
  const note = (text) => h("div", { class: "reason", role: "alert" }, text);
  if (!ok) return openReview({ why, notes: [note(t("admin.ui.review.not_reloaded"))] });
  const dropped = lost.length ? t("admin.ui.review.lost", { names: lost.join(", ") }) : "";
  if (drafts.size) return openReview({ why, notes: dropped ? [note(dropped)] : [] });
  dialog.close();
  showNotice("saved", dropped || t("admin.ui.review.nothing_left"));
}

// --- Ending the server ----------------------------------------------------------------------

function stop() {
  const n = drafts.size;
  const names = waitingNames().join(", ");
  const lost = [
    n === 0 ? "" : n === 1 ? t("admin.ui.foot.one") : t("admin.ui.foot.many", { n }),
    waitingSecrets(),
    names ? t("admin.ui.senders.waiting", { names }) : "",
    waitingComments() ? t("admin.ui.backup.waiting") : "",
    editor.isGuideFilled() ? t("admin.ui.editor.guide.waiting") : "",
  ].filter(Boolean);
  if (!lost.length) return endServer();
  drawDialog(
    t("admin.ui.stop.button"),
    lost.map((text) => h("p", {}, text)),
    [closeButton(), button(t("admin.ui.stop.anyway"), endServer, { class: "button main" })],
  );
}

async function endServer() {
  const answer = await ask("/api/stop", {});
  dialog.close();
  if (!answer.ok) {
    if (!answer.gone) showNotice("failed", messageText(answer.messages[0]));
    return;
  }
  ended = true;
  drafts.clear();
  typedSecrets.clear();
  typedNames.clear();
  typedComments.clear();
  backups.comment = "";
  editor.forgetGuide();
  document.getElementById("app").replaceChildren(
    h("main", {}, h("h1", {}, t("admin.ui.stop.done")), h("p", { class: "sub" }, t("admin.ui.stop.close"))),
  );
}

// --- Start ----------------------------------------------------------------------------------

addEventListener("hashchange", () => {
  if (!state || ended) return;
  readAddress();
  clearSearch();
  drawMain();
  refreshNavigation();
  scrollTo(0, 0);
});
addEventListener("beforeunload", (event) => {
  const typed = typedSecrets.size || waitingNames().length || waitingComments();
  if (drafts.size || typed || editor.isGuideFilled() || somethingUnfinished()) event.preventDefault();
});
document.addEventListener("visibilitychange", followOverview);
for (const event of ["input", "click", "keydown"]) document.addEventListener(event, reportUse);
document.addEventListener("pointerdown", () => (pointerDown = true), true);
document.addEventListener("click", settle, true);
// Without a click, for instance after dragging: right after letting go.
for (const event of ["pointerup", "pointercancel"]) {
  document.addEventListener(event, () => setTimeout(settle), true);
}
// While the answer to saving is awaited, the dialog stays.
dialog.addEventListener("cancel", (event) => {
  if (busy) event.preventDefault();
});
// The browser closes it nevertheless when Escape is pressed again and again.
dialog.addEventListener("close", () => {
  if (busy) dialog.showModal();
});

load();
