"use strict";

// The editor of the dossier: on the left the structure as a tree, on the right the chosen place.
//
// It keeps no values of its own. It reads through `valueOf` and writes through `changeFromView`
// of `app.js`, so its changes are unsaved ones like those of every other page.
// Of its own it only remembers what is chosen and unfolded, the last step (for undo), the
// snippet being put together in the guide and the text for trying out patterns.
//
// It is the only view of its page: every setting of the page stands in the tree, one that no
// branch names in the last branch. Search, links and refused values lead here through `show`.
//
// Where new parts belong:
//   branches     the first level of the tree, one function per branch
//   `body` of a node   what stands on the right for it
//   flawsOf      frequent mistakes, shown at the place itself; all rules are checked by saving
//   partsOf      the parts of the dossier a node stands for; what its change means for finished
//                dossiers the server says per part (`askEffects`), nothing of it is decided here
//
// A node of the tree has an `id`; one that stands for an entry of a setting also a `path`: the key
// of the setting, then numbers and names. Its id is that path joined by "/".

const editor = (() => {
  const PAGE = "dossier.page";
  const HEADER = "dossier.header_fields";
  const LISTS = "dossier.value_lists";
  const PARTIES = "features.parties.fields";
  const PARTIES_ON = "features.parties.enabled";
  const COLUMNS = "dossier.list_columns";
  const KIND_FIELD = "dossier.field_type";
  const MISC = "dossier.misc";
  const REFILL = "dossier.refill";
  const HEADER_PART = "header"; // the header and the page itself, as the server names them
  const WHOLE_PAGE = "";
  const POSTAL_CODE = "features.parties.postal_code_pattern";
  const MONTHS = "features.facts.months";
  const DATE_FORMS = "features.facts.date_patterns";
  const KEYWORDS = "features.facts.keywords";
  const FILTER = "dossier.findings_filter";

  const TYPE_TEXTS = {
    text: "admin.ui.editor.type.text",
    texts: "admin.ui.editor.type.texts",
    date: "admin.ui.editor.type.date",
    period: "admin.ui.editor.type.period",
    value: "admin.ui.editor.type.value",
    values: "admin.ui.editor.type.values",
    case: "admin.ui.editor.type.case",
    entries: "admin.ui.editor.type.entries",
  };
  const SOURCE_TEXTS = {
    ai: "admin.ui.editor.source.ai",
    facts: "admin.ui.editor.source.facts",
    script: "admin.ui.editor.source.script",
    fixed: "admin.ui.editor.source.fixed",
  };
  const SOURCE_NOTES = {
    ai: "admin.ui.editor.source.ai.note",
    facts: "admin.ui.editor.source.facts.note",
    script: "admin.ui.editor.source.script.note",
    fixed: "admin.ui.editor.source.fixed.note",
  };
  const BLOCK_TEXTS = {
    edit: "admin.ui.editor.block.edit",
    inventory: "admin.ui.editor.block.inventory",
    further: "admin.ui.editor.block.further",
  };
  const ADD_TEXTS = {
    section: "admin.ui.editor.add.section",
    snippet: "admin.ui.editor.add.snippet",
    field: "admin.ui.editor.add.field",
    subfield: "admin.ui.editor.add.subfield",
    list: "admin.ui.editor.add.list",
    pattern: "admin.ui.editor.add.pattern",
  };
  const LEGEND = {
    section: ["admin.ui.editor.legend.section", "admin.ui.editor.legend.section.text"],
    snippet: ["admin.ui.editor.legend.snippet", "admin.ui.editor.legend.snippet.text"],
    field: ["admin.ui.editor.legend.field", "admin.ui.editor.legend.field.text"],
    pattern: ["admin.ui.editor.legend.pattern", "admin.ui.editor.legend.pattern.text"],
    program: ["admin.ui.editor.legend.program", "admin.ui.editor.legend.program.text"],
  };
  // What can be found for certain, because only fixed terms or forms stand there.
  const FIRM = ["value", "values", "date", "period", "case"];
  const LISTED = ["value", "values"];
  const FIELDS = ["field", "subfield"];
  const MOVABLE = ["section", "snippet", ...FIELDS];
  // From so many fields on, a snippet is better divided.
  const MANY_FIELDS = 5;
  const NAME_MAX = 40;
  const SAMPLE_MAX = 5000;
  // Names Windows does not allow for a file, whatever its ending.
  const DEVICE = /^(?:con|prn|aux|nul|com\d|lpt\d)$/;
  const NEW_DATE_FORM = String.raw`(?<!\d)(?P<day>\d{1,2})\.(?P<month>\d{1,2})\.(?P<year>\d{4})(?!\d)`;

  let selected = "";
  let opened = null; // ids of the unfolded nodes
  const fineOpened = new Set(); // ids of the nodes whose fine settings are unfolded
  let panel = "node"; // what stands on the right: "node", "guide", "templates"
  let guide = null;
  let template = "";
  let last = null; // the last step: {before, after, typing, selected, opened}
  let said = "";
  let sample = null;
  let dragged = "";
  let writing = false;
  let nodes = [];
  let refusals = new Map(); // id of a node -> what the server refused there
  let place = null; // the elements drawn right now
  let shownRight = ""; // what the right side shows: id of the node, "guide" or "templates"
  let live = []; // refreshed after every change while the right side stays as it is
  // What the server says about the unsaved changes; `found` is nothing if it could not say it.
  const NO_EFFECTS = { parts: [] };
  const effects = { asked: "", found: NO_EFFECTS, timer: 0, show: null };

  // --- Reading ------------------------------------------------------------------------------

  const word = (texts, name) => (Object.hasOwn(texts, name) ? t(texts[name]) : name);
  const rules = () => state.dossier_editor.rules;
  const patterns = () => state.dossier_editor.patterns;
  const templates = () => state.dossier_editor.templates;
  const within = (value, path) => path.reduce((found, part) => found?.[part], value);
  const at = (path) => within(valueOf(path[0]), path.slice(1));
  const withSnippets = (section) => rules().with_snippets.includes(section.source);
  const isListed = (field) => LISTED.includes(field.type);
  const label = (key) => state.settings[key].label;
  const listNamed = (name) => valueOf(LISTS).find((list) => list.name === name);

  // Every field in these fields, also those within a table.
  const allFields = (fields) => fields.flatMap((field) => [field, ...allFields(field.subfields || [])]);
  const snippetsOf = (page) => page.filter(withSnippets).flatMap((section) => section.snippet);
  // Every field of the dossier, as far as it counts.
  const everyField = () =>
    allFields([
      ...snippetsOf(valueOf(PAGE)).flatMap((snippet) => snippet.fields),
      ...valueOf(HEADER),
      ...valueOf(PARTIES),
    ]);
  const usesOf = (name) => everyField().filter((field) => isListed(field) && field.value_list === name);

  const titleOfField = (field) => field.caption.trim() || field.name || t("admin.ui.editor.unnamed");
  const titleOfSnippet = (snippet) => {
    const text = snippet.part.replaceAll("_", " ").trim();
    return text ? text[0].toUpperCase() + text.slice(1) : t("admin.ui.editor.unnamed");
  };

  // The names a header field may not have: those of the others, wherever they come from.
  // `value` reads the settings; `valueBefore` gives the names from before the typing.
  function headerNames(without = null, value = valueOf) {
    const own = value(HEADER);
    const marked = snippetsOf(value(PAGE)).flatMap((s) => s.fields.filter((field) => field.header));
    return [...own, ...marked].filter((field) => field !== without).map((field) => field.name);
  }

  // The snippet or field as it is saved, found by its names; nothing if it is new.
  const sameName = (one, other) => one.toLowerCase() === other.toLowerCase();
  const savedSnippet = (part) =>
    snippetsOf(state.values[PAGE]).find((snippet) => sameName(snippet.part, part));
  // `path` leads to the list the fields stand in.
  function savedFields(path) {
    if (path.at(-1) === "subfields") return savedField(path.slice(0, -1))?.subfields;
    return path[0] === PAGE ? savedSnippet(at(path.slice(0, 4)).part)?.fields : state.values[path[0]];
  }
  const savedField = (path) =>
    savedFields(listOf(path))?.find((field) => field.name === at(path).name);

  // --- Names --------------------------------------------------------------------------------

  function slug(text, instead) {
    let name = text.toLowerCase();
    if (state.language === "de") {
      name = name.replaceAll("ä", "ae").replaceAll("ö", "oe").replaceAll("ü", "ue");
    }
    name = name.replaceAll("ß", "ss").normalize("NFD").replace(/\p{M}/gu, "");
    name = name.replace(/[^a-z0-9]+/g, "_").slice(0, NAME_MAX).replace(/^_+|_+$/g, "");
    return name || instead;
  }

  function unique(name, isTaken) {
    if (!isTaken(name)) return name;
    let n = 2;
    while (isTaken(`${name}_${n}`)) n += 1;
    return `${name}_${n}`;
  }

  // File names: whether big or small makes no difference.
  function partTaken(name, without = null) {
    const small = name.toLowerCase();
    if (rules().reserved.includes(small) || DEVICE.test(small)) return true;
    return snippetsOf(valueOf(PAGE)).some((s) => s !== without && s.part.toLowerCase() === small);
  }
  // The extra field of every snippet would be missing if one had its name.
  const fieldTaken = (fields, without = null) => (name) =>
    name === valueOf(MISC) || fields.some((field) => field !== without && field.name === name);
  const listTaken = (lists) => (name) => lists.some((list) => list.name === name);

  const partFrom = (text) => unique(slug(text, "part"), (name) => partTaken(name));
  const nameFrom = (text, fields, without = null) =>
    unique(slug(text, "field"), fieldTaken(fields, without));

  // An empty entry with everything that belongs to it, in the order of the program: only so a
  // change taken back is none any more.
  function blank(...names) {
    const shape = names.slice(1).reduce((found, name) => fieldsOf(found)[name], state.settings[names[0]]);
    return Object.fromEntries(
      Object.entries(fieldsOf(shape)).map(([name, field]) => [name, copy(field.default)]),
    );
  }
  // Fields made here since the page was read. Their technical name goes along with the caption;
  // that of a field read from the config never does, wherever it is moved. Field -> the name it got
  // here: once somebody gives it another one, that one stays.
  const made = new WeakMap();
  function newField(values) {
    const field = { ...blank(HEADER), ...values };
    made.set(field, field.name);
    return field;
  }

  // The same entry with other values; one made here stays one.
  function changed(entry_, values) {
    const result = { ...entry_, ...values };
    if (made.has(entry_)) made.set(result, made.get(entry_));
    return result;
  }

  // --- Changing -----------------------------------------------------------------------------

  function replaced(value, path, next) {
    if (!path.length) return next;
    const result = Array.isArray(value) ? [...value] : changed(value);
    result[path[0]] = replaced(value[path[0]], path.slice(1), next);
    return result;
  }

  // Every object in a value with its id.
  function eachObject(value, id, found) {
    if (value === null || typeof value !== "object") return;
    if (!Array.isArray(value)) found(value, id);
    for (const [name, inner] of Object.entries(value)) eachObject(inner, `${id}/${name}`, found);
  }

  // One step: `work` gets `read(path)` and `set(path, value)`; all settings it touches change
  // together and are taken back together.
  //   text     what is said about it
  //   select   id chosen afterwards; without it the choice moves along with its entry
  //   typing   id of the input: typing on belongs to the same step
  //   keep     the right side stays as it is, because somebody is working in it
  //   focus    id of the element that gets the focus
  //   byDefault  the values are the defaults again: saving takes them out of the config
  function step(work, options = {}) {
    const { text = "", select = null, typing = null, keep = false, focus = null, byDefault = false } = options;
    const next = new Map();
    const whole = (key) => (next.has(key) ? next.get(key) : valueOf(key));
    work({
      read: (path) => within(whole(path[0]), path.slice(1)),
      set: (path, value) => next.set(path[0], replaced(whole(path[0]), path.slice(1), value)),
    });
    const reset = new Set(byDefault ? next.keys() : []); // the orders that go along are none of them
    if (next.has(PAGE) || next.has(HEADER)) next.set(REFILL, ordersAfter(whole));
    const keys = [...next.keys()].filter((key) => !same(next.get(key), valueOf(key)));
    const joined = goesOn(typing);
    const inHeader = headerNames(null, valueBefore(typing));
    if (!joined && keys.length) {
      last = { before: new Map(), typing, selected, opened: new Set(opened), orders: state.values[REFILL] };
    }
    const oldIds = new Map();
    for (const key of keys) {
      if (!last.before.has(key)) {
        // Without an open change the default counts as such: undone after saving, it is to leave the
        // config again instead of being written there.
        const isDefault = sameValue(key, valueOf(key), state.settings[key].default);
        last.before.set(key, { value: valueOf(key), byDefault: drafts.get(key)?.reset ?? isDefault });
      }
      eachObject(valueOf(key), key, (object, id) => oldIds.set(object, id));
    }
    write(keys.map((key) => [key, next.get(key), reset.has(key)]));
    if (keys.length) {
      last.after = new Map([...last.before.keys()].map((key) => [key, valueOf(key)]));
      last.names = [COLUMNS, HEADER, PAGE].map((key) => [key, valueOf(key)]);
      follow(keys, oldIds);
    }
    if (select !== null) choose(select);
    said = [text, emptyColumns(inHeader)].filter(Boolean).join(" ");
    refresh(keep);
    if (focus) focusOn(focus);
  }

  function write(changes) {
    writing = true;
    try {
      for (const [key, value, byDefault] of changes) changeFromView(key, value, byDefault);
    } finally {
      writing = false;
    }
  }

  // What was moved stays unfolded and chosen: untouched entries are still the same objects.
  function follow(keys, oldIds) {
    const inside = (id) => keys.some((key) => id.startsWith(`${key}/`));
    const now = new Set([...opened].filter((id) => !inside(id)));
    let chosen = selected;
    for (const key of keys) {
      eachObject(valueOf(key), key, (object, id) => {
        const old = oldIds.get(object) ?? id;
        if (opened.has(old)) now.add(id);
        if (old === selected) chosen = id;
      });
    }
    opened = now;
    if (shownRight === selected) shownRight = chosen;
    selected = chosen;
  }

  // Whether the last step can be taken back: only while nothing else has changed its settings.
  // An order to fill anew that is saved already can not.
  const isLast = () =>
    last !== null &&
    (!last.after.has(REFILL) || same(last.orders, state.values[REFILL])) &&
    [...last.after].every(([key, value]) => same(valueOf(key), value));

  // Whether typing in this input goes on with the last step. Not if somebody has changed the
  // columns or the header fields elsewhere since: then the columns belong to the names of now.
  const goesOn = (typing) =>
    typing !== null &&
    last?.typing === typing &&
    isLast() &&
    last.names.every(([key, value]) => same(valueOf(key), value));

  // Reads the settings as they were before the typing in this input began.
  function valueBefore(typing) {
    const before = goesOn(typing) ? last.before : new Map();
    return (key) => (before.has(key) ? before.get(key).value : valueOf(key));
  }

  function undo() {
    if (!isLast()) return;
    const taken = last;
    last = null;
    forgetRejectionsOf([...taken.before.keys()]);
    write([...taken.before].map(([key, { value, byDefault }]) => [key, value, byDefault]));
    opened = taken.opened;
    selected = taken.selected;
    panel = "node";
    said = t("admin.ui.editor.said.undone");
    refresh();
    focusRow();
  }

  // After all open changes were discarded there is nothing left to say about the last one.
  function forgetStep() {
    last = null;
    said = "";
  }

  function choose(id) {
    selected = id;
    panel = "node";
    const parts = id.split("/");
    for (let n = 1; n <= parts.length; n += 1) opened.add(parts.slice(0, n).join("/"));
    for (const node of pathTo(id, branches())) opened.add(node.id);
  }

  // --- The tree -----------------------------------------------------------------------------

  // The nodes from the first level down to the one with this id; empty if there is none.
  function pathTo(id, among = nodes) {
    for (const node of among) {
      if (node.id === id) return [node];
      const below = pathTo(id, node.kids);
      if (below.length) return [node, ...below];
    }
    return [];
  }
  const everyNode = (among = nodes) => among.flatMap((node) => [node, ...everyNode(node.kids)]);

  // `keys`: settings that stand on the right as they are; `accepts`: what can be put into it.
  const make = (node) => ({ kids: [], keys: [], tag: "", notes: [], path: null, accepts: null, ...node });
  const entry = (kind, path, node) => make({ id: path.join("/"), kind, path, ...node });

  // The setting whose entries a node holds as a whole, or nothing.
  const listKey = (node) => (node.accepts?.path.length === 1 ? node.accepts.path[0] : null);

  function branches() {
    const all = [
      explanation(),
      headBranch(),
      pageBranch(),
      settingsGroup("misc", MISC),
      partiesBranch(),
      readingBranch(),
      patternsBranch(),
      listsBranch(),
      settingsGroup("predecessor", "features.quote_search.enabled"),
      settingsGroup("start-page", "times.active_days"),
      settingsGroup("technical", KIND_FIELD),
    ];
    return [...all, ...restBranch(all)];
  }

  const explanation = () =>
    make({
      id: "about",
      kind: "group",
      title: t("admin.ui.editor.about.title"),
      notes: [t("admin.ui.editor.about.text"), t("admin.ui.editor.about.advice")],
    });

  // Named and explained like the section of the page in which this setting stands.
  function branch(id, key, more) {
    const { section } = places.get(key);
    return make({ id, kind: "group", title: section.title, notes: [section.text], ...more });
  }

  // All settings of the section of this one.
  const settingsGroup = (id, key) =>
    branch(id, key, { keys: places.get(key).section.fields.map((field) => field.key) });

  const single = (id, key, notes = []) => make({ id, kind: "group", title: label(key), notes, keys: [key] });

  // Switched off, everything about the parties stays there to be seen and prepared; each place
  // says so, because the search leads to any of them directly.
  const partiesOff = () => (valueOf(PARTIES_ON) ? "" : t("admin.ui.editor.parties.off"));

  function headBranch() {
    const fields = make({
      id: "header",
      kind: "snippet",
      title: label(HEADER),
      tag: "header.json",
      notes: [t("admin.ui.editor.header.note", { columns: label(COLUMNS) })],
      kids: valueOf(HEADER).map((_, n) => fieldNode([HEADER, n])),
      accepts: { kind: "field", path: [HEADER] },
    });
    return branch("head", HEADER, {
      kids: [
        fields,
        single("required", "dossier.required_facts"),
        single("columns", COLUMNS),
        single("tags", "dossier.tags"),
      ],
    });
  }

  function pageBranch() {
    return branch("page", PAGE, {
      kids: valueOf(PAGE).map((_, n) => sectionNode([PAGE, n])),
      accepts: { kind: "section", path: [PAGE] },
    });
  }

  function sectionNode(path) {
    const section = at(path);
    const filled = withSnippets(section);
    // Only somebody who writes the config by hand gets there; such snippets are not used.
    const unused = filled ? 0 : section.snippet.length;
    const ofUnused =
      unused === 1 ? t("admin.ui.editor.unused.one") : t("admin.ui.editor.unused.many", { n: unused });
    return entry("section", path, {
      title: section.title.trim() || t("admin.ui.editor.unnamed"),
      tag: word(SOURCE_TEXTS, section.source) || t("admin.ui.editor.source.none"),
      program: section.source === "script" || section.source === "fixed",
      notes: [
        Object.hasOwn(SOURCE_NOTES, section.source) ? t(SOURCE_NOTES[section.source]) : "",
        unused ? ofUnused : "",
      ],
      kids: filled ? section.snippet.map((_, n) => snippetNode([...path, "snippet", n])) : [],
      accepts: filled ? { kind: "snippet", path: [...path, "snippet"] } : null,
      body: () => sectionBody(path),
    });
  }

  function snippetNode(path) {
    const snippet = at(path);
    return entry("snippet", path, {
      title: titleOfSnippet(snippet),
      tag: `${snippet.part}.json`,
      kids: snippet.fields.map((_, n) => fieldNode([...path, "fields", n])),
      accepts: { kind: "field", path: [...path, "fields"] },
      body: () => snippetBody(path),
    });
  }

  function fieldNode(path, kind = "field") {
    const field = at(path);
    const isTable = field.type === "entries" && kind === "field";
    return entry(kind, path, {
      title: titleOfField(field),
      tag: word(TYPE_TEXTS, field.type) || t("admin.ui.editor.type.none"),
      notes: path[0] === PARTIES ? [partiesOff()] : [],
      kids: isTable
        ? field.subfields.map((_, n) => fieldNode([...path, "subfields", n], "subfield"))
        : [],
      accepts: isTable ? { kind: "subfield", path: [...path, "subfields"] } : null,
      body: () => fieldBody(path, kind),
    });
  }

  function partiesBranch() {
    const off = partiesOff();
    const search = make({
      id: "parties-search",
      kind: "group",
      title: t("admin.ui.editor.parties.search"),
      notes: [t("admin.ui.editor.parties.search.note"), off],
      kids: [single("context", "features.parties.context_char", [off])],
      body: () => seeAlso(t("admin.ui.editor.see.searched"), "postal-code", "address"),
    });
    const fields = make({
      id: "parties-fields",
      kind: "snippet",
      title: label(PARTIES),
      tag: "parties_list.json",
      notes: [state.settings[PARTIES].explanation, off],
      kids: valueOf(PARTIES).map((_, n) => fieldNode([PARTIES, n])),
      accepts: { kind: "field", path: [PARTIES] },
    });
    return branch("parties", PARTIES_ON, {
      tag: off ? t("admin.ui.value.off") : t("admin.ui.value.on"),
      notes: [places.get(PARTIES_ON).section.text, off],
      keys: [PARTIES_ON, "features.parties.template", "features.parties.case_genitive"],
      kids: [search, fields],
    });
  }

  function readingBranch() {
    return make({
      id: "reading",
      kind: "group",
      title: t("admin.ui.editor.reading.title"),
      notes: [t("admin.ui.editor.reading.note")],
      kids: [
        settingsGroup("terms", "features.facts.appointment_types"),
        settingsGroup("hints", "features.facts.hints"),
        settingsGroup("recognition", "features.facts.total_from"),
      ],
      body: () => seeAlso(t("admin.ui.editor.see.found"), "dates"),
    });
  }

  // All search patterns stand in one place; each leads to where it works.
  function patternsBranch() {
    const forParties = () => {
      const isOn = valueOf(PARTIES_ON);
      const lead = isOn ? t("admin.ui.editor.see.used") : t("admin.ui.editor.see.used_when_on");
      return seeAlso(lead, "parties");
    };
    const dates = make({
      id: "dates",
      kind: "pattern",
      title: t("admin.ui.editor.pattern.dates"),
      tag: t("admin.ui.editor.pattern.for_dates"),
      notes: [t("admin.ui.editor.pattern.dates.note")],
      keys: [MONTHS],
      kids: dateTitles().map((title, n) =>
        entry("pattern", [DATE_FORMS, n], {
          title,
          notes: [state.settings[DATE_FORMS].explanation],
          body: () => dateFormBody([DATE_FORMS, n]),
        }),
      ),
      accepts: { kind: "pattern", path: [DATE_FORMS] },
      body: () => seeAlso(t("admin.ui.editor.see.used"), "reading"),
    });
    const postalCode = make({
      id: "postal-code",
      kind: "pattern",
      title: t("admin.ui.editor.pattern.postal_code"),
      tag: t("admin.ui.editor.pattern.for_parties"),
      notes: [t("admin.ui.editor.pattern.postal_code.why"), t("admin.ui.editor.pattern.postal_code.note")],
      keys: [POSTAL_CODE],
      body: () => [...postalCodeBody(), forParties()],
    });
    const address = make({
      id: "address",
      kind: "pattern",
      title: t("admin.ui.editor.pattern.address"),
      tag: t("admin.ui.editor.pattern.for_parties"),
      notes: [t("admin.ui.editor.pattern.fixed")],
      body: () => [
        wholePattern(() => patterns().address),
        tester(() => patterns().address),
        forParties(),
      ],
    });
    return branch("patterns", DATE_FORMS, { kids: [dates, postalCode, address] });
  }

  // The settings of this page that no other branch shows, such as those of an add-on: none can be
  // missing unnoticed.
  function restBranch(others) {
    const shownThere = new Set(everyNode(others).flatMap((node) => [...node.keys, listKey(node)]));
    const isLeft = ([key, { page, section }]) =>
      page === places.get(PAGE).page &&
      isInEditor(page, section) &&
      isChosen(section) &&
      key in state.settings &&
      !shownThere.has(key);
    const keys = [...places].filter(isLeft).map(([key]) => key);
    return keys.length ? [make({ id: "rest", kind: "group", title: t("admin.ui.editor.rest"), keys })] : [];
  }

  function listsBranch() {
    return branch("lists", LISTS, {
      kids: valueOf(LISTS).map((list, n) =>
        entry("list", [LISTS, n], {
          title: list.name || t("admin.ui.editor.unnamed"),
          tag: t("admin.ui.editor.lists.terms", { n: list.values.length }),
          body: () => listBody([LISTS, n]),
        }),
      ),
      accepts: { kind: "list", path: [LISTS] },
    });
  }

  // --- Mistakes and effects -----------------------------------------------------------------

  // The frequent mistakes of a node; the rest is found by the check before saving.
  function flawsOf(node) {
    const flaws = [];
    const flaw = (wrong, key, values) => wrong && flaws.push(t(key, values));
    if (node.id === "page") {
      const links = valueOf(PAGE).filter((section) => section.links).length;
      flaw(!valueOf(PAGE).length, "admin.ui.editor.flaw.no_section");
      flaw(links === 0, "admin.ui.editor.flaw.no_links");
      flaw(links > 1, "admin.ui.editor.flaw.many_links");
    }
    if (node.id === "columns") {
      const possible = [...new Set([...headerNames(), ...programNames()])].filter(Boolean);
      const names = valueOf(COLUMNS).map((column) => column.field);
      const empty = names.filter((name) => name.trim() && !possible.includes(name));
      const values = { names: empty.join(", "), possible: possible.join(", ") };
      flaw(empty.length, "admin.ui.editor.flaw.columns", values);
    }
    // The fields of the parties are checked only while their list is on.
    const isOfParties = node.id === "parties-fields" || node.path?.[0] === PARTIES;
    if (isOfParties && !valueOf(PARTIES_ON)) return flaws;
    if (node.id === "parties-fields") flaw(!node.kids.length, "admin.ui.editor.flaw.no_fields");
    if (!node.path) return flaws;
    const value = at(node.path);
    if (node.kind === "section") sectionFlaws(value, flaw);
    if (node.kind === "snippet") {
      const reason = partProblem(value.part, value);
      if (reason) flaws.push(reason);
      flaw(!value.instruction.trim(), "admin.ui.editor.flaw.no_instruction");
      flaw(!value.fields.length, "admin.ui.editor.flaw.no_fields");
    }
    if (FIELDS.includes(node.kind)) fieldFlaws(value, node, flaw);
    if (node.kind === "list") {
      const { name } = value;
      const isTwice = valueOf(LISTS).filter((list) => list.name === name).length > 1;
      flaw(!name, "admin.ui.editor.flaw.no_name");
      flaw(name && isTwice, "admin.ui.editor.flaw.name_twice", { name });
      flaw(!value.values.length && usesOf(name).length, "admin.ui.editor.flaw.no_terms");
    }
    return flaws;
  }

  function sectionFlaws(section, flaw) {
    flaw(!section.title.trim(), "admin.ui.editor.flaw.no_title");
    flaw(!rules().sources.includes(section.source), "admin.ui.editor.flaw.no_source");
    flaw(withSnippets(section) && !section.snippet.length, "admin.ui.editor.flaw.no_snippet");
    flaw(section.source === "fixed" && !section.text.trim(), "admin.ui.editor.flaw.no_text");
    if (section.source !== "script") return;
    const alike = valueOf(PAGE).filter((s) => s.source === "script" && s.script === section.script);
    const isKnown = rules().blocks.includes(section.script);
    flaw(!isKnown, "admin.ui.editor.flaw.no_block");
    flaw(isKnown && alike.length > 1, "admin.ui.editor.flaw.block_twice");
  }

  function fieldFlaws(field, node, flaw) {
    const { name } = field;
    const alike = at(node.path.slice(0, -1)).filter((other) => other.name === name);
    const inHeader = node.path[0] === HEADER && node.kind === "field";
    const allowed = inHeader ? rules().header_types : rules().types;
    const list = listNamed(field.value_list);
    flaw(!name, "admin.ui.editor.flaw.no_name");
    flaw(name && alike.length > 1, "admin.ui.editor.flaw.name_twice", { name });
    flaw(!allowed.includes(field.type), "admin.ui.editor.flaw.no_type");
    flaw(field.type === "entries" && !field.subfields.length, "admin.ui.editor.flaw.no_subfields");
    flaw(isListed(field) && !list, "admin.ui.editor.flaw.no_list");
    flaw(isListed(field) && list?.values.length === 0, "admin.ui.editor.flaw.no_terms");
    if (!inHeader && !(field.header && node.kind === "field" && node.path[0] === PAGE)) return;
    const isTwice = alike.length < 2 && name && headerNames(field).includes(name);
    flaw(isTwice, "admin.ui.editor.flaw.header_twice", { name });
    flaw(programNames().includes(name), "admin.ui.editor.flaw.program_name", { name });
  }

  // The node for a place such as "dossier.page/0/title": the entry itself or the closest one around
  // it, otherwise the one that shows the setting.
  function nodeAt(where) {
    const all = everyNode();
    const parts = where.split("/");
    for (let n = parts.length; n > 0; n -= 1) {
      const id = parts.slice(0, n).join("/");
      const found = all.find((node) => node.id === id);
      if (found) return found;
    }
    const [key] = parts;
    return all.find((node) => node.keys.includes(key)) || all.find((node) => listKey(node) === key);
  }

  const placeIn = (id) => id.slice(inputId("").length);

  function refusedNow() {
    const found = new Map();
    for (const [id, messages] of rejections) {
      const node = nodeAt(placeIn(id));
      if (node) found.set(node.id, [...(found.get(node.id) || []), ...messages]);
    }
    return found;
  }

  const refusalsOf = (node) => refusals.get(node.id) || [];
  const isFlawed = (node) => flawsOf(node).length > 0 || refusalsOf(node).length > 0;

  // Asks the server what the unsaved changes mean for finished dossiers. Until it has answered, its
  // last answer stays, so that nothing jumps while somebody is typing.
  function askEffects() {
    const changes = dossierChanges();
    const asked = JSON.stringify([state.stamp, changes]);
    if (asked === effects.asked) return;
    clearTimeout(effects.timer);
    effects.asked = asked;
    if (!Object.keys(changes).length) {
      effects.found = NO_EFFECTS;
      return;
    }
    effects.timer = setTimeout(async () => {
      if (ended) return;
      const found = await askConsequences(changes);
      if (effects.asked !== asked) return;
      if (!found) effects.asked = ""; // the next change asks again
      effects.found = found;
      whenSettled(() => effects.show?.());
    }, PLAN_MS);
  }

  // The parts of the dossier a node stands for, as the server names them; of a field or value list
  // only if it is changed itself.
  function partsOf(node) {
    if (node.id === "page") return [WHOLE_PAGE];
    if (node.id === "header") return [HEADER_PART];
    if (!node.path) return [];
    const value = at(node.path);
    if (node.kind === "section") return withSnippets(value) ? value.snippet.map(({ part }) => part) : [];
    if (node.kind === "snippet") return [value.part];
    if (node.kind === "list") return changedUsers(node).flatMap(partsOf);
    if (!FIELDS.includes(node.kind) || node.path[0] === PARTIES || !isChanged(node.path)) return [];
    return [node.path[0] === HEADER ? HEADER_PART : at(node.path.slice(0, 4)).part];
  }

  // The fields that use a changed value list.
  function changedUsers(node) {
    const { name } = at(node.path);
    if (!isListChanged(name)) return [];
    return everyNode().filter((other) => {
      const field = FIELDS.includes(other.kind) ? at(other.path) : null;
      return field && isListed(field) && field.value_list === name;
    });
  }

  const savedList = (name) => state.values[LISTS].find((list) => list.name === name);
  const isListChanged = (name) => !same(savedList(name)?.values, listNamed(name)?.values);
  const isChanged = (path) =>
    !same(savedField(path), at(path)) || [...listsIn([at(path)])].some(isListChanged);

  // What the change of a node means for finished dossiers, and what the AI does not know there.
  function effectsOf(node) {
    const texts = [];
    if (node.kind === "section" && isNewToFacts(at(node.path))) texts.push(factsNotice());
    if (node.kind === "snippet" && node.path && isNewToFacts(at(node.path.slice(0, 2)), [at(node.path)])) {
      texts.push(factsNotice());
    }
    if ((node.kind === "list" ? changedUsers(node) : [node]).some(isPartyChanged)) {
      texts.push(t("admin.ui.editor.effect.parties"));
    }
    const parts = new Set(partsOf(node));
    if (parts.size && !effects.found) texts.push(t("admin.ui.dossiers.unknown"));
    const found = (effects.found?.parts || []).filter(({ part }) => parts.has(part));
    const groups = new Map();
    for (const { title, lines } of found.flatMap((one) => one.groups)) {
      groups.set(title, [...(groups.get(title) || []), ...lines]);
    }
    const said = {
      groups: [...groups].map(([title, lines]) => ({ title, lines })),
      notes: [...new Set(found.flatMap(({ notes }) => notes))],
    };
    return [
      ...texts.map((text) => h("p", { class: "reason" }, text)),
      ...(found.length ? [h("div", { class: "reason consequences" }, consequenceLines(said))] : []),
    ];
  }

  // The AI searches for the parties of a case only while their list is on.
  function isPartyChanged(node) {
    if (!FIELDS.includes(node.kind) || node.path[0] !== PARTIES || !valueOf(PARTIES_ON)) return false;
    const saved = savedField(node.path);
    return !saved || !sameContent(saved, at(node.path));
  }

  // The AI writes all snippets from the facts in one go: if one is missing, all are written anew.
  const newSnippetNotice = (source) =>
    source === "facts" ? t("admin.ui.editor.effect.new_snippet_facts") : t("admin.ui.editor.effect.new_snippet");

  // What the AI does not know in a section with the origin "facts".
  const factsNotice = () => t("admin.ui.editor.source.facts.limit", { source: t(SOURCE_TEXTS.ai) });

  // Whether one of these snippets is written from the facts only since the last saving; without
  // snippets the section itself counts.
  function isNewToFacts(section, snippets = section.snippet) {
    if (section.source !== "facts") return false;
    const saved = state.values[PAGE].filter((other) => other.source === "facts");
    if (!snippets.length) return !saved.some((other) => other.title === section.title);
    const parts = snippetsOf(saved).map((snippet) => snippet.part);
    return snippets.some((snippet) => !parts.includes(snippet.part));
  }

  const lostTerms = (before = [], now = []) => before.some((term) => !now.includes(term));

  // Whether what a finished dossier holds in this field still fits for certain.
  function sameContent(saved, field) {
    if (saved.type !== field.type) return false;
    if (!isListed(field)) return true;
    const before = state.values[LISTS].find((list) => list.name === saved.value_list)?.values;
    return !lostTerms(before, listNamed(field.value_list)?.values);
  }

  // --- Filling anew ---------------------------------------------------------------------------
  //
  // An order is an entry in `dossier.refill`. Until it is saved it can be taken back; saved it stays,
  // because the scan computer remembers by it that it is done.

  const isOpenOrder = (order) =>
    !state.values[REFILL].some(({ part, mark }) => part === order.part && mark === order.mark);
  const ordersFor = (orders, part) => orders.filter((order) => sameName(order.part, part));

  // The orders with these ones instead of those for this part, in the same place.
  function ordersWith(orders, part, others) {
    const rest = orders.filter((order) => !sameName(order.part, part));
    const n = orders.findIndex((order) => sameName(order.part, part));
    return rest.toSpliced(n < 0 ? rest.length : n, 0, ...others);
  }
  const ordersWithout = (orders, part) => ordersWith(orders, part, ordersFor(state.values[REFILL], part));

  // The orders after a step: one not saved yet goes with its part. A snippet with another file name
  // is a new one, which the AI fills without an order; only another case leaves it the same.
  function ordersAfter(whole) {
    const names = (value) => [
      ...snippetsOf(value(PAGE)).map(({ part }) => part),
      ...(value(HEADER).length ? [HEADER_PART] : []),
    ];
    const [before, now] = [names(valueOf), names(whole)];
    return whole(REFILL).filter(isOpenOrder).reduce((orders, order) => {
      if (now.includes(order.part) || !before.includes(order.part)) return orders;
      const part = now.find((name) => sameName(name, order.part));
      return part === undefined
        ? ordersWithout(orders, order.part)
        : ordersWith(orders, order.part, [{ ...order, part }]);
    }, whole(REFILL));
  }

  // Date and time on the clock on the wall, written as by the server.
  function markOfNow() {
    const now = new Date();
    return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
  }

  // When an order was given; somebody may have written any text there by hand.
  const orderTime = ({ mark }) =>
    /^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(mark)
      ? wallTime(mark, { day: "numeric", month: "numeric", year: "numeric" })
      : mark;

  // The part that can be filled anew here: what the AI writes and what is saved already.
  function refillable(node) {
    if (node.id === "header") return valueOf(HEADER).length && state.values[HEADER].length ? HEADER_PART : null;
    if (node.kind !== "snippet" || !node.path) return null;
    const { part } = at(node.path);
    return savedSnippet(part) ? part : null;
  }

  function drawRefill(node) {
    const part = refillable(node);
    if (part === null) return null;
    const order = ordersFor(valueOf(REFILL), part)[0];
    const change = (key, next) => () =>
      step(({ read, set }) => set([REFILL], next(read([REFILL]))), { text: t(key, { name: node.title }) });
    if (order && isOpenOrder(order)) {
      const back = change("admin.ui.editor.said.refill_back", (orders) => ordersWithout(orders, part));
      return h(
        "div",
        { class: "inset refill" },
        h("p", {}, t("admin.ui.editor.refill.open")),
        button(t("admin.ui.editor.refill.back"), back, { id: "editor-refill" }),
      );
    }
    const enter = change("admin.ui.editor.said.refill", (orders) =>
      ordersWith(orders, part, [{ ...blank(REFILL), part, mark: markOfNow() }]),
    );
    const isFacts = node.path !== null && at(node.path.slice(0, 2)).source === "facts";
    const notes = [
      t("admin.ui.editor.refill.note"),
      isFacts ? t("admin.ui.editor.refill.facts", { source: t(SOURCE_TEXTS.facts) }) : "",
    ];
    return h(
      "div",
      { class: "inset refill" },
      button(t("admin.ui.editor.refill.button"), enter, { id: "editor-refill" }),
      h("p", { class: "hint" }, notes.filter(Boolean).join(" ")),
      order ? h("p", { class: "hint" }, t("admin.ui.editor.refill.ordered", { time: orderTime(order) })) : null,
    );
  }

  // --- Moving, adding, removing -------------------------------------------------------------

  const listOf = (path) => path.slice(0, -1);
  const isMovable = (node) => MOVABLE.includes(node?.kind) && node.path !== null;

  // Why an entry cannot go into another list, or nothing.
  function moveProblem(node, target) {
    if (!FIELDS.includes(node.kind)) return "";
    const field = at(node.path);
    const name = titleOfField(field);
    if (at(target).some((other) => other.name === field.name)) {
      return t("admin.ui.editor.move.name_there", { name });
    }
    if (node.kind === "subfield" || target[0] !== HEADER) return "";
    if (!rules().header_types.includes(field.type)) return t("admin.ui.editor.move.not_in_header", { name });
    if (programNames().includes(field.name)) {
      return t("admin.ui.editor.flaw.program_name", { name: field.name });
    }
    return headerNames(field).includes(field.name) ? t("admin.ui.editor.move.name_there", { name }) : "";
  }

  // `index`: the place in the target as it is now, with the entry still in its old place.
  function move(node, target, index) {
    const { path, title: name } = node;
    const from = path.at(-1);
    const stays = same(listOf(path), target);
    const problem = stays ? "" : moveProblem(node, target);
    if (problem) {
      say(problem);
      return;
    }
    const to = stays && index > from ? index - 1 : index;
    if (stays && to === from) return;
    const isField = FIELDS.includes(node.kind);
    const said = () => {
      if (stays || !isField) return t("admin.ui.editor.said.moved", { name });
      if (path[0] === PARTIES) return t("admin.ui.editor.said.moved_kept", { name });
      // The AI writes no list of the parties anew because of a new field.
      if (target[0] === PARTIES) return t("admin.ui.editor.said.moved", { name });
      // Back in its place, or never saved at all: for finished dossiers it has not moved.
      const isBack = savedFields(target)?.some((field) => field.name === at(path).name);
      if (isBack || !savedField(path)) return t("admin.ui.editor.said.moved", { name });
      return t("admin.ui.editor.said.moved_field", { name });
    };
    const text = said();
    step(
      ({ read, set }) => {
        const item = read(path);
        set(listOf(path), read(listOf(path)).filter((_, n) => n !== from));
        // The mark for the header belongs to a snippet only.
        const moved = isField && target[0] !== PAGE ? changed(item, { header: false }) : item;
        set(target, read(target).toSpliced(to, 0, moved));
      },
      { text, select: [...target, to].join("/") },
    );
  }

  function remove(node, parent) {
    const { path, title: name } = node;
    const isField = FIELDS.includes(node.kind);
    const said = () => {
      // Only the AI writes the page of the parties; existing parties keep their values in the file.
      if (isField && path[0] === PARTIES) return t("admin.ui.editor.said.removed_party", { name });
      // Nobody writes the file of a removed snippet again.
      if (node.kind === "snippet") return t("admin.ui.editor.said.removed_kept", { name });
      if (isField && savedField(path)) return t("admin.ui.editor.said.removed_field", { name });
      return t("admin.ui.editor.said.removed", { name });
    };
    const text = said();
    refused = null; // what was refused here goes along
    step(
      ({ read, set }) => set(listOf(path), read(listOf(path)).filter((_, n) => n !== path.at(-1))),
      { text, select: parent.id },
    );
    focusRow();
  }

  function add(node) {
    const { kind, path } = node.accepts;
    if (kind === "snippet") {
      openGuide(node.id);
      return;
    }
    const items = at(path);
    const title = t("admin.ui.editor.new_entry");
    const links = !valueOf(PAGE).some((section) => section.links);
    const fresh = {
      section: () => ({ ...blank(PAGE), title, source: "ai", links }),
      field: () => newField({ caption: title, type: "text", name: freshName(path, title) }),
      subfield: () => newField({ caption: title, type: "text", name: nameFrom(title, items) }),
      list: () => ({ ...blank(LISTS), name: unique(slug(title, "list"), listTaken(items)) }),
      pattern: () => NEW_DATE_FORM,
    }[kind]();
    const id = [...path, items.length].join("/");
    const first = `editor-${id}-first`;
    step(({ set }) => set(path, [...items, fresh]), {
      text: t("admin.ui.editor.said.added"),
      select: id,
      focus: first,
    });
    document.getElementById(first)?.select?.();
    showRight();
  }

  // A name for a field in this list; header fields share their names with the marked ones, and
  // neither may have one of the program.
  function freshName(path, caption, without = null) {
    const ofProgram = programNames().map((name) => ({ name }));
    if (path[0] !== HEADER || path.length > 1) {
      return nameFrom(caption, without?.header ? [...at(path), ...ofProgram] : at(path), without);
    }
    return nameFrom(caption, [...headerNames(without).map((name) => ({ name })), ...ofProgram]);
  }

  // --- Controls -----------------------------------------------------------------------------

  // Name, control and hint, one below the other.
  function row(id, name, control, hint = null, key = null) {
    return h(
      "div",
      { class: "part" },
      h("label", { for: id }, name),
      control,
      hint ? h("div", { class: "hint" }, hint) : null,
      key && advanced ? h("code", {}, key) : null,
    );
  }

  // A text that is taken over while it is typed.
  function textRow(id, name, value, { set, rows = 0, hint = null, code = false }) {
    const attributes = { id, class: code ? "code" : null, spellcheck: code ? "false" : null };
    const input = rows ? h("textarea", { ...attributes, rows }) : h("input", { ...attributes, type: "text" });
    input.value = value;
    input.addEventListener("input", () => set(input.value));
    return row(id, name, input, hint);
  }

  function entryText(path, field, name, options = {}) {
    const id = options.id || `editor-${path.join("/")}-${field}`;
    const set = (value) => step((tx) => tx.set([...path, field], value), { typing: id, keep: true });
    return textRow(id, name, at(path)[field], { ...options, set });
  }

  // A name others rely on: taken over only when it is finished, and only if it is possible.
  function nameRow(id, name, value, { problem, set, hint }) {
    const rejected = h("div", { class: "rejected", role: "alert", hidden: true });
    const input = h("input", { id, type: "text", class: "code", spellcheck: "false", autocomplete: "off" });
    input.value = value();
    unfinished.set(input, () => input.value !== value());
    const enter = () => {
      const typed = input.value.trim();
      const reason = typed === value() ? "" : problem(typed);
      if (!reason) {
        rejected.hidden = true;
        forgetRejection(id);
        if (typed === value()) input.value = typed;
        else set(typed);
        return;
      }
      input.value = value();
      const kept = t("admin.ui.field.kept", { value: value() || t("admin.ui.value.empty") });
      showRejection(rejected, id, name, `${reason} ${kept}`);
    };
    input.addEventListener("change", () => whenSettled(enter));
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") whenSettled(enter);
    });
    live.push(() => {
      if (document.activeElement !== input) input.value = value();
    });
    return row(id, name, h("div", {}, input, rejected), hint);
  }

  function selectRow(id, name, options, value, set, hint = null) {
    const isKnown = options.some(([other]) => other === value);
    const all = isKnown ? options : [[value, value || t("admin.ui.value.empty")], ...options];
    const select = h("select", { id }, all.map(([other, text]) => h("option", { value: other }, text)));
    select.value = value;
    select.addEventListener("change", () => set(select.value));
    return row(id, name, select, hint);
  }

  function switchRow(id, name, value, set, hint = null) {
    const input = h("input", { id, type: "checkbox", role: "switch", class: "switch" });
    input.checked = value;
    input.addEventListener("change", () => set(input.checked, input));
    return row(id, name, input, hint);
  }

  // A setting as it is, with the control of its type. It has the id of a field on another page, so
  // that messages of the server reach it and its entries.
  function settingRow(key) {
    const shape = state.settings[key];
    const id = inputId(key);
    const rejected = rejectedLine(id);
    const { page, section, field } = places.get(key);
    const spot = {
      id,
      key,
      shape,
      label: shape.label,
      hint: shape.explanation,
      value: valueOf(key),
      suggestions: field.suggestions || [],
      long: field.long,
      set: (value, typing = null) => {
        rejected.hidden = true;
        forgetRejection(id);
        // This switch decides what stands around it.
        step(({ set }) => set([key], value), { typing, keep: key !== PARTIES_ON });
      },
      reject: (text) => showRejection(rejected, id, shape.label, text),
    };
    const control = field.read_only
      ? h("span", { id, class: "code" }, shown(key, spot.value))
      : controlFor(spot);
    const unit = shape.unit ? h("span", { class: "unit" }, shape.unit) : null;
    const line = shape.type === "object" ? control : h("div", { class: "control" }, control, unit);
    const hint = h("span", { id: `hint-${id}` }, explained(shape.explanation, shape));
    const back = field.read_only ? null : defaultLine(key);
    const element = row(id, shape.label, h("div", {}, line, rejected, back), hint, key);
    element.inert = isLocked(page, section);
    element.classList.toggle("locked", element.inert);
    return element;
  }

  // Says that a setting differs from its default and leads back to it; hidden while it does not.
  function defaultLine(key, name = "") {
    const shape = state.settings[key];
    const toDefault = () => {
      forgetRejectionsOf([key]);
      step(({ set }) => set([key], copy(shape.default)), {
        text: t("admin.ui.editor.said.reset", { name: shape.label }),
        focus: inputId(key),
        byDefault: true,
      });
    };
    const back = link(t("admin.ui.field.reset"), toDefault, {
      "aria-label": t("admin.ui.field.reset_of", { name: shape.label }),
      title: shorten(t("admin.ui.field.default", { value: shown(key, shape.default) }), 160),
    });
    const badge = h("span", { class: "badge" }, t("admin.ui.field.differs"));
    const line = h("div", { class: "differs" }, name ? `${name}: ` : null, badge, " ", back);
    const update = () => {
      line.hidden = sameValue(key, valueOf(key), shape.default);
    };
    live.push(update);
    update();
    return line;
  }

  // What is seldom needed, as marked on the page; if that is all there is, nothing is folded away.
  function fineOf(node) {
    const isFine = (key) => places.get(key).field.advanced || places.get(key).section.advanced;
    const fine = node.keys.filter(isFine);
    return fine.length < node.keys.length ? fine : [];
  }

  function drawFine(node, fine) {
    if (!fine.length) return null;
    const summary = h("summary", {}, t("admin.ui.editor.fine", { n: fine.length }));
    const element = h("details", { class: "fine" }, summary, fine.map(settingRow));
    element.open = fineOpened.has(node.id) || refusalsOf(node).some(({ key }) => fine.includes(key));
    element.addEventListener("toggle", () => {
      if (!element.isConnected) return;
      if (element.open) fineOpened.add(node.id);
      else fineOpened.delete(node.id);
    });
    return element;
  }

  const termsOf = (text) => [...new Set(text.split("\n").map((term) => term.trim()).filter(Boolean))];

  // --- The right side per kind --------------------------------------------------------------

  function sectionBody(path) {
    const section = at(path);
    const id = `editor-${path.join("/")}`;
    const set = (field) => (value) => step((tx) => tx.set([...path, field], value));
    const choices = (texts, names) => names.map((name) => [name, word(texts, name)]);
    // With snippets in it, only an origin that has some: otherwise they would be gone unnoticed.
    const sources = choices(SOURCE_TEXTS, section.snippet.length ? rules().with_snippets : rules().sources);
    const parts = [
      entryText(path, "title", t("admin.ui.editor.section.title"), { id: `${id}-first` }),
      selectRow(`${id}-source`, t("admin.ui.editor.section.source"), sources, section.source, set("source")),
    ];
    if (section.source === "script") {
      const blocks = choices(BLOCK_TEXTS, rules().blocks);
      parts.push(
        selectRow(`${id}-script`, t("admin.ui.editor.section.block"), blocks, section.script, set("script")),
      );
    }
    if (section.source === "fixed") {
      parts.push(entryText(path, "text", t("admin.ui.editor.source.fixed"), { rows: 5 }));
    }
    // Exactly one section has the links.
    const links = (on) =>
      step(({ read, set: put }) => {
        const page = read([PAGE]).map((other, n) => {
          if (n === path[1]) return { ...other, links: on };
          return on && other.links ? { ...other, links: false } : other;
        });
        put([PAGE], page);
      });
    const hint = t("admin.ui.editor.section.links.hint");
    parts.push(switchRow(`${id}-links`, t("admin.ui.editor.section.links"), section.links, links, hint));
    return parts;
  }

  function partProblem(name, snippet) {
    if (!name) return t("admin.ui.editor.flaw.no_name");
    if (!/^[A-Za-z0-9_-]+$/.test(name)) return t("admin.ui.editor.flaw.part_letters");
    return partTaken(name, snippet) ? t("admin.ui.editor.flaw.part_taken", { name }) : "";
  }

  function snippetBody(path) {
    const id = `editor-${path.join("/")}`;
    const parts = [
      nameRow(`${id}-part`, t("admin.ui.editor.snippet.part"), () => at(path).part, {
        problem: (name) => partProblem(name, at(path)),
        set: (name) => step((tx) => tx.set([...path, "part"], name)),
        hint: t("admin.ui.editor.snippet.part.hint"),
      }),
      entryText(path, "instruction", t("admin.ui.editor.instruction"), {
        rows: 4,
        hint: t("admin.ui.editor.snippet.instruction.hint"),
      }),
    ];
    // Snippets from the facts are always written anew when the facts change.
    if (at(path.slice(0, 2)).source === "ai") {
      const set = (on) => step((tx) => tx.set([...path, "update"], on));
      const hint = t("admin.ui.editor.snippet.update.hint");
      parts.push(switchRow(`${id}-update`, t("admin.ui.editor.snippet.update"), at(path).update, set, hint));
    }
    return parts;
  }

  function setType(path, type) {
    step(({ read, set }) => {
      const field = changed(read(path), { type });
      if (type !== "entries") field.subfields = [];
      else if (!field.subfields.length) {
        const caption = t("admin.ui.editor.new_entry");
        field.subfields = [newField({ caption, type: "text", name: nameFrom(caption, []) })];
      }
      if (!rules().header_types.includes(type)) field.header = false;
      set(path, field);
    });
  }

  function fieldBody(path, kind) {
    const id = `editor-${path.join("/")}`;
    const field = at(path);
    const inHeader = path[0] === HEADER && kind === "field";
    const types = (inHeader ? rules().header_types : rules().types)
      .filter((type) => kind === "field" || type !== "entries")
      .map((type) => [type, word(TYPE_TEXTS, type)]);
    const typing = `${id}-first`;
    const caption = (value) =>
      step(
        ({ read, set }) => {
          const now = read(path);
          const follows = made.has(now) && made.get(now) === now.name;
          const name = follows ? freshName(listOf(path), value, now) : now.name;
          const next = changed(now, { caption: value, name });
          if (follows) made.set(next, name);
          set(path, next);
          if (inHeader || now.header) renameColumns(set, path, name, typing);
        },
        { typing, keep: true },
      );
    const parts = [
      textRow(typing, t("admin.ui.editor.field.caption"), field.caption, { set: caption }),
      selectRow(
        `${id}-type`,
        t("admin.ui.editor.field.type"),
        types,
        field.type,
        (type) => setType(path, type),
        findable(field.type),
      ),
    ];
    if (isListed(field)) parts.push(...listChoice(path, id));
    parts.push(
      entryText(path, "instruction", t("admin.ui.editor.instruction"), {
        rows: 3,
        hint: t("admin.ui.editor.field.instruction.hint"),
      }),
    );
    if (path[0] === PAGE && kind === "field" && rules().header_types.includes(field.type)) {
      const rejected = h("div", { class: "rejected", role: "alert", hidden: true });
      const set = (on, input) => {
        const { name } = at(path);
        if (!on || !programNames().includes(name)) {
          step((tx) => tx.set([...path, "header"], on));
          return;
        }
        input.checked = false;
        rejected.textContent = t("admin.ui.editor.flaw.program_name", { name });
        rejected.hidden = false;
      };
      const hint = t("admin.ui.editor.field.header.hint", { columns: label(COLUMNS) });
      parts.push(switchRow(`${id}-header`, t("admin.ui.editor.field.header"), field.header, set, hint), rejected);
      live.push(() => {
        rejected.hidden = true;
      });
    }
    const problem = (name) => {
      if (!name) return t("admin.ui.editor.flaw.no_name");
      const now = at(path);
      const beside = at(listOf(path)).filter((other) => other !== now).map((other) => other.name);
      const isHeader = inHeader || (now.header && kind === "field" && path[0] === PAGE);
      if (isHeader && programNames().includes(name)) return t("admin.ui.editor.flaw.program_name", { name });
      const others = isHeader ? [...beside, ...headerNames(now)] : beside;
      return others.includes(name) ? t("admin.ui.editor.flaw.name_twice", { name }) : "";
    };
    parts.push(
      nameRow(`${id}-name`, t("admin.ui.editor.field.name"), () => at(path).name, {
        problem,
        set: (name) => renameField(path, name, inHeader || field.header),
        hint: t("admin.ui.editor.field.name.hint"),
      }),
    );
    return parts;
  }

  const findable = (type) => {
    if (type === "entries") return t("admin.ui.editor.find.table");
    return FIRM.includes(type) ? t("admin.ui.editor.find.firm") : t("admin.ui.editor.find.free");
  };

  // The header fields the program fills itself, whatever the structure says.
  const programNames = () => [...rules().program_fields, valueOf(KIND_FIELD)];

  function renameField(path, name, isHeader) {
    step(({ set }) => {
      set([...path, "name"], name);
      if (isHeader) renameColumns(set, path, name);
    });
  }

  // A column of the lists shows a header field by its name and goes along with it, but only if it
  // showed this very field before. While somebody types a caption, that means before the typing
  // began: a name on the way there may belong to another field.
  function renameColumns(set, path, name, typing = null) {
    const value = valueBefore(typing);
    const field = within(value(path[0]), path.slice(1));
    const others = [...programNames(), ...headerNames(field, value)];
    if (others.includes(field.name)) return;
    set([COLUMNS], value(COLUMNS).map((c) => (c.field === field.name ? { ...c, field: name } : c)));
  }

  // Says which columns of the lists show nothing any more; `before`: the header fields until now.
  function emptyColumns(before) {
    const now = [...programNames(), ...headerNames()];
    const names = valueOf(COLUMNS)
      .filter(({ field }) => before.includes(field) && !now.includes(field))
      .map((column) => column.title || column.field);
    return names.length ? t("admin.ui.editor.said.columns", { names: names.join(", ") }) : "";
  }

  // Which list a field uses, and its terms right there.
  function listChoice(path, id) {
    const field = at(path);
    const fresh = "\n"; // cannot be the name of a list
    const options = valueOf(LISTS).map((list) => [list.name, list.name]);
    const choice = (name) => {
      if (name !== fresh) {
        step((tx) => tx.set([...path, "value_list"], name));
        return;
      }
      const lists = valueOf(LISTS);
      const list = { ...blank(LISTS), name: unique(slug(titleOfField(at(path)), "list"), listTaken(lists)) };
      step(
        ({ set }) => {
          set([LISTS], [...lists, list]);
          set([...path, "value_list"], list.name);
        },
        { focus: `${id}-terms` },
      );
    };
    const all = [...options, [fresh, t("admin.ui.editor.field.new_list")]];
    const parts = [selectRow(`${id}-list`, t("admin.ui.editor.field.list"), all, field.value_list, choice)];
    const n = valueOf(LISTS).findIndex((list) => list.name === field.value_list);
    if (n >= 0) parts.push(termsRow([LISTS, n], `${id}-terms`));
    return parts;
  }

  function termsRow(path, id) {
    const { name, values } = at(path);
    const uses = usesOf(name).length;
    const set = (text) =>
      step((tx) => tx.set([...path, "values"], termsOf(text)), { typing: id, keep: true });
    const hint = uses > 1 ? t("admin.ui.editor.lists.shared", { n: uses }) : t("admin.ui.editor.lists.per_line");
    const rows = Math.min(12, Math.max(4, values.length + 1));
    return textRow(id, t("admin.ui.editor.lists.allowed"), values.join("\n"), { set, rows, hint });
  }

  function listBody(path) {
    const id = `editor-${path.join("/")}`;
    const uses = [...new Set(usesOf(at(path).name).map(titleOfField))];
    const rename = (name) =>
      step(({ read, set }) => {
        const names = new Map([[read(path).name, name]]);
        set([...path, "name"], name);
        set([PAGE], read([PAGE]).map((section) => withLists(section, names)));
        for (const key of [HEADER, PARTIES]) set([key], fieldsWithLists(read([key]), names));
      });
    return [
      nameRow(`${id}-first`, t("admin.ui.editor.lists.name"), () => at(path).name, {
        problem: (name) => {
          if (!name) return t("admin.ui.editor.flaw.no_name");
          return listNamed(name) ? t("admin.ui.editor.flaw.name_twice", { name }) : "";
        },
        set: rename,
        hint: uses.length
          ? t("admin.ui.editor.lists.used", { names: uses.join(", ") })
          : t("admin.ui.editor.lists.unused"),
      }),
      termsRow(path, `${id}-terms`),
    ];
  }

  // The same fields with other names of their lists: `names` old name -> new one.
  const fieldsWithLists = (fields, names) =>
    fields.map((field) => {
      const { value_list: old } = field;
      const value_list = isListed(field) ? (names.get(old) ?? old) : old;
      return changed(field, { value_list, subfields: fieldsWithLists(field.subfields, names) });
    });
  const withLists = (section, names) => ({
    ...section,
    snippet: section.snippet.map((s) => ({ ...s, fields: fieldsWithLists(s.fields, names) })),
  });

  // --- How a snippet lies in the dossier ----------------------------------------------------

  // `lists`: where the terms stand; the guide has some nobody has taken over yet.
  function exampleOf(field, lists) {
    const term = lists.find((list) => list.name === field.value_list)?.values[0] || "\u2026";
    const examples = {
      texts: ["\u2026"],
      date: "2025-05-03",
      period: { from: "2025-05", until: "2025-06" },
      value: term,
      values: [term],
    };
    if (field.type === "entries") return [exampleOfAll(field.subfields, lists)];
    return Object.hasOwn(examples, field.type) ? examples[field.type] : "\u2026";
  }
  const exampleOfAll = (fields, lists) =>
    Object.fromEntries(fields.map((field) => [field.name, exampleOf(field, lists)]));

  // `isWhole`: a snippet of the page; it gets the extra field in addition.
  function storedParts(fields, isWhole, lists = valueOf(LISTS)) {
    const misc = valueOf(MISC);
    const file = exampleOfAll(fields, lists);
    if (isWhole && misc && !(misc in file)) file[misc] = ["\u2026"];
    const flat = allFields(fields).filter((field) => field.type !== "entries");
    const names = (firm) => {
      const found = flat.filter((field) => FIRM.includes(field.type) === firm).map(titleOfField);
      return found.join(", ") || t("admin.ui.editor.find.nothing");
    };
    const isLarge = isWhole && fields.length >= MANY_FIELDS;
    return [
      h("h4", {}, t("admin.ui.editor.stored.title")),
      h("pre", { class: "out code" }, JSON.stringify(file, null, 2)),
      h("h4", {}, t("admin.ui.editor.find.title")),
      h("p", { class: "hint" }, t("admin.ui.editor.find.certain", { names: names(true) })),
      h("p", { class: "hint" }, t("admin.ui.editor.find.wording", { names: names(false) })),
      isLarge ? h("p", { class: "reason" }, t("admin.ui.editor.find.many", { n: fields.length })) : null,
    ].filter(Boolean);
  }

  // --- Search patterns ----------------------------------------------------------------------

  // The patterns are regular expressions of Python. Returns the same for JavaScript (flag `u`), or
  // nothing if it is not certain that both mean the same: then nothing is tried out.
  function translated(pattern) {
    const letters = "\\p{L}\\p{N}_";
    const space = "\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
    const edge = `(?<=[${letters}])(?![${letters}])|(?<![${letters}])(?=[${letters}])`;
    const noEdge = `(?<=[${letters}])(?=[${letters}])|(?<![${letters}])(?![${letters}])`;
    const outside = {
      d: "\\p{Nd}",
      D: "\\P{Nd}",
      w: `[${letters}]`,
      W: `[^${letters}]`,
      s: `[${space}]`,
      S: `[^${space}]`,
      b: `(?:${edge})`,
      B: `(?:${noEdge})`,
      A: "(?<![\\s\\S])",
      Z: "(?![\\s\\S])",
    };
    const inside = { d: "\\p{Nd}", D: "\\P{Nd}", w: letters, s: space, b: "\\x08" };
    let result = "";
    let inSet = false;
    let n = 0;
    while (n < pattern.length) {
      const rest = pattern.slice(n);
      const [char] = rest;
      if (char === "\\") {
        const next = rest[1];
        const code = /^\\(?:x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4})/.exec(rest);
        const known = inSet ? inside : outside;
        if (next === undefined) return null;
        if (code) result += code[0];
        else if (Object.hasOwn(known, next)) result += known[next];
        else if ("nrtfv".includes(next)) result += `\\${next}`;
        else if (/[A-Za-z0-9]/.test(next)) return null; // references back, rare signs
        else if (/[\^$\\.*+?()[\]{}|/]/.test(next) || (inSet && next === "-")) result += `\\${next}`;
        else result += next;
        n += code ? code[0].length : 2;
      } else if (inSet) {
        if (char === "]") inSet = false;
        result += char === "[" ? "\\[" : char;
        n += 1;
      } else if (char === "[") {
        const start = /^\[\^?/.exec(rest)[0];
        result += start;
        n += start.length;
        inSet = true;
        if (pattern[n] === "]") {
          result += "\\]"; // first in a set it is an ordinary sign
          n += 1;
        }
      } else if (rest.startsWith("(?")) {
        const start = /^\(\?(?::|=|!|<=|<!|P<[A-Za-z_]\w*>)/.exec(rest);
        if (!start) return null;
        result += start[0].replace("(?P<", "(?<");
        n += start[0].length;
      } else {
        const count = /^\{(\d*)(,?)(\d*)\}/.exec(rest);
        const isCount = count !== null && (count[1] !== "" || count[2] !== "");
        const length = isCount ? count[0].length : 1;
        // A count followed by "+" gives nothing back; that is unknown here.
        if ((isCount || /[*+?]/.test(char)) && rest[length] === "+") return null;
        if (isCount) result += `{${count[1] || 0}${count[2]}${count[3]}}`;
        else if (char === ".") result += "[^\\n]";
        else if (char === "$") result += "(?=\\n?(?![\\s\\S]))";
        else if (/[{}\]]/.test(char)) result += `\\${char}`;
        else result += char;
        n += length;
      }
    }
    return result;
  }

  // The same as an expression of JavaScript, or nothing.
  function expressionOf(pattern, ignoreCase) {
    const source = translated(pattern);
    if (source === null) return null;
    try {
      return new RegExp(source, ignoreCase ? "giu" : "gu");
    } catch {
      return null; // also what Python would refuse; saving says so
    }
  }

  // What the server said about hits of date forms: `dayKey` -> the day it reads or null.
  const readDays = new Map();
  let countedYears = [];
  const dateParts = ({ groups = {} }) =>
    Object.fromEntries(["day", "month", "month_name", "year"].map((name) => [name, groups[name] ?? ""]));
  const dayKey = (hit, months = valueOf(MONTHS)) => JSON.stringify([dateParts(hit), months]);

  // Asks the server which dates it reads in these hits; false if there is no answer.
  async function readDates(hits) {
    const months = valueOf(MONTHS);
    const answer = await ask("/api/read-dates", { hits: hits.map(dateParts), months });
    if (!answer.ok) return false;
    hits.forEach((hit, n) => readDays.set(dayKey(hit, months), answer.dates[n]));
    countedYears = answer.years;
    return true;
  }

  // One line per hit of a date form: the day the program reads, or that it drops the hit.
  function dateLines(hits) {
    const inWords = (day) =>
      new Date(`${day}T00:00:00Z`).toLocaleDateString(languageTag(), { dateStyle: "long", timeZone: "UTC" });
    const lines = hits.map((hit) => {
      const day = readDays.get(dayKey(hit));
      return day
        ? t("admin.ui.editor.pattern.read", { text: hit[0], date: inWords(day) })
        : t("admin.ui.editor.pattern.dropped", { text: hit[0] });
    });
    const [first, last] = countedYears;
    const isAnyDropped = hits.some((hit) => !readDays.get(dayKey(hit)));
    return [
      h("ul", {}, [...new Set(lines)].map((line) => h("li", {}, line))),
      isAnyDropped ? h("div", { class: "hint" }, t("admin.ui.editor.pattern.years", { first, last })) : "",
    ];
  }

  // Tries a pattern out on a text. A date form is searched for without regard to case, and of its
  // hits only those count in which the program reads a date.
  function tester(pattern, isDate = false) {
    if (sample === null) sample = t("admin.ui.editor.pattern.sample");
    const id = "editor-sample";
    const input = h("textarea", { id, class: "code", rows: 6, maxlength: SAMPLE_MAX, spellcheck: "false" });
    const out = h("div", { class: "out", "aria-live": "polite" });
    input.value = sample;
    // `answered`: null before the server was asked, then whether it answered.
    const search = (answered = null) => {
      const source = pattern();
      const expression = source ? expressionOf(source, isDate) : null;
      if (!expression) {
        out.replaceChildren(
          source ? t("admin.ui.editor.pattern.untranslatable") : t("admin.ui.editor.pattern.empty"),
        );
        return;
      }
      const hits = [...sample.matchAll(expression)].filter((hit) => hit[0]);
      const unknown = isDate ? hits.filter((hit) => !readDays.has(dayKey(hit))) : [];
      if (unknown.length && answered === null) readDates(unknown).then(search);
      const isDropped = (hit) => isDate && readDays.get(dayKey(hit)) === null;
      const parts = [];
      let end = 0;
      for (const hit of hits) {
        const mark = h("mark", { class: isDropped(hit) ? "dropped" : null }, hit[0]);
        parts.push(sample.slice(end, hit.index), mark);
        end = hit.index + hit[0].length;
      }
      parts.push(sample.slice(end));
      const hint = (text) => parts.push(h("div", { class: "hint" }, text));
      if (!unknown.length) {
        hint(t("admin.ui.editor.pattern.hits", { n: hits.filter((hit) => !isDropped(hit)).length }));
        if (isDate && hits.length) parts.push(...dateLines(hits));
      } else if (answered === false) hint(t("admin.ui.editor.pattern.unread"));
      out.replaceChildren(...parts);
    };
    input.addEventListener("input", () => {
      sample = input.value;
      search();
    });
    live.push(() => search());
    search();
    return h("div", {}, row(id, t("admin.ui.editor.pattern.try"), input), out);
  }

  function wholePattern(pattern) {
    const out = h("div", { class: "out code" });
    const show = () => {
      out.textContent = pattern();
    };
    live.push(show);
    show();
    return h("div", { class: "part" }, h("div", { class: "lead" }, t("admin.ui.editor.pattern.whole")), out);
  }

  function postalCodeBody() {
    const whole = () => {
      const own = valueOf(POSTAL_CODE);
      const { postal_code: around, postal_code_mark: mark } = patterns();
      return own.trim() ? around.replace(mark, () => own) : "";
    };
    return [wholePattern(whole), tester(whole)];
  }

  // The mark in a date form becomes the names of the months and their abbreviations.
  function withMonths(form) {
    const { month_mark: mark, month_abbreviation: length } = patterns();
    const months = valueOf(MONTHS).map((name) => name.trim()).filter(Boolean);
    const names = [...new Set(months.flatMap((name) => [name, [...name].slice(0, length).join("")]))]
      .sort((a, b) => b.length - a.length)
      .map((name) => name.replace(/[^\p{L}\p{N}_]/gu, "\\$&"));
    return form.replaceAll(mark, () => `(?:${names.join("|") || "(?!)"})`);
  }

  // A date form is named by an example that it finds, otherwise by its number. The examples come
  // from the language; each names only one form.
  function dateTitles() {
    const left = new Set(t("admin.ui.editor.pattern.date.examples").split("\n"));
    return valueOf(DATE_FORMS).map((form, n) => {
      const expression = expressionOf(withMonths(form), true);
      const finds = (text) => {
        const hits = expression ? [...text.matchAll(expression)] : [];
        // There is no thirteenth month: so a form with the month first is not named "13/05/2025".
        return hits.some((hit) => hit[0] === text && !(Number(hit.groups?.month) > 12));
      };
      const found = [...left].find(finds);
      if (!found) return t("admin.ui.editor.pattern.date", { n: n + 1 });
      left.delete(found);
      return t("admin.ui.editor.pattern.date.like", { text: found });
    });
  }

  function dateFormBody(path) {
    const id = `editor-${path.join("/")}-first`;
    // A line break or blank at the end would be part of the pattern, and nobody sees it.
    const set = (value) => step((tx) => tx.set(path, value.trim()), { typing: id, keep: true });
    return [
      textRow(id, t("admin.ui.editor.legend.pattern"), at(path), { set, rows: 4, code: true }),
      tester(() => withMonths(at(path)), true),
    ];
  }

  // --- The guide for a new snippet ----------------------------------------------------------

  const emptyField = (type) => ({ caption: "", type, list: "", terms: "", ask: "" });

  // What was typed stays until the snippet is made or the guide is cancelled; with `section` it only
  // goes into another one.
  function openGuide(section = null) {
    guide ??= { question: "", topic: "", ask: "", section: "", fields: [emptyField("values")] };
    if (section !== null) guide.section = section;
    guide.page = valueOf(PAGE);
    panel = "guide";
    refresh();
    showRight();
    focusOn("editor-guide-question");
  }

  // The structure may change while the guide is put aside: its section is the same one afterwards,
  // wherever it stands, and a list that is gone is chosen no longer.
  function keepGuide() {
    const { page: before, section } = guide;
    const page = valueOf(PAGE);
    guide.page = page;
    for (const field of guide.fields) if (!listNamed(field.list)) field.list = "";
    if (section === "" || page === before) return;
    const old = numbered(section.split("/").at(-1));
    const chosen = before[old];
    const isEdited = page.length === before.length && page.every((s, n) => n === old || s === before[n]);
    const isSame = (s) => s.title === chosen.title && !before.includes(s);
    let n = page.indexOf(chosen);
    if (n < 0) n = isEdited ? old : page.findIndex(isSame);
    guide.section = n < 0 ? "" : `${PAGE}/${n}`;
  }

  // The snippet and all lists with the new ones it brings along.
  function fromGuide() {
    const lists = [...valueOf(LISTS)];
    const fields = [];
    for (const { caption, type, list, terms, ask: instruction } of guide.fields) {
      const name = nameFrom(caption, fields);
      const field = newField({ name, caption: caption.trim(), type, instruction: instruction.trim() });
      if (LISTED.includes(type)) {
        field.value_list = list || unique(slug(caption, "list"), listTaken(lists));
        if (!list) lists.push({ ...blank(LISTS), name: field.value_list, values: termsOf(terms) });
      }
      fields.push(field);
    }
    const names = { part: partFrom(guide.topic), instruction: guide.ask.trim(), fields };
    return { snippet: { ...blank(PAGE, "snippet"), ...names }, lists };
  }

  function guideProblems() {
    const captions = guide.fields.map(({ caption }) => caption.trim());
    const withoutTerms = ({ type, list, terms }) => LISTED.includes(type) && !list && !termsOf(terms).length;
    const problems = [];
    const problem = (wrong, key) => wrong && problems.push(t(key));
    problem(!guide.topic.trim(), "admin.ui.editor.guide.no_topic");
    problem(!guide.ask.trim(), "admin.ui.editor.guide.no_ask");
    problem(!captions.every(Boolean), "admin.ui.editor.guide.no_caption");
    problem(new Set(captions.filter(Boolean)).size < captions.filter(Boolean).length, "admin.ui.editor.guide.same_caption");
    problem(guide.fields.some(withoutTerms), "admin.ui.editor.guide.no_terms");
    return problems;
  }

  const numbered = (part) => (/^\d+$/.test(part) ? Number(part) : part);

  function finishGuide(errors) {
    const problems = guideProblems();
    if (problems.length) {
      errors.replaceChildren(...problems.map((text) => h("div", {}, text)));
      return;
    }
    const { snippet, lists } = fromGuide();
    const page = valueOf(PAGE);
    const isThere = guide.section !== "" && pathTo(guide.section).length > 0;
    const n = isThere ? numbered(guide.section.split("/").at(-1)) : page.length;
    const links = !page.some((section) => section.links);
    const home = isThere ? page[n] : { ...blank(PAGE), title: guide.topic.trim(), source: "ai", links };
    const sections = [...page];
    sections[n] = { ...home, snippet: [...home.snippet, snippet] };
    guide = null;
    step(
      ({ set }) => {
        set([PAGE], sections);
        set([LISTS], lists);
      },
      {
        text: t("admin.ui.editor.said.snippet", { name: titleOfSnippet(snippet) }),
        select: [PAGE, n, "snippet", home.snippet.length].join("/"),
      },
    );
    focusRow();
  }

  // Whether something typed in the guide is not made into a snippet yet, also while it is put aside.
  const isGuideFilled = () =>
    guide !== null &&
    [guide, ...guide.fields].some((part) =>
      ["question", "topic", "ask", "caption", "terms"].some((name) => part[name]?.trim()),
    );

  function forgetGuide() {
    guide = null;
  }

  function closeGuide() {
    guide = null;
    panel = "node";
    refresh();
    focusRow();
  }

  // One field in the guide. `text` makes an input, `again` draws the guide anew.
  function guideField(field, n, text, again) {
    const isOfList = LISTED.includes(field.type);
    const types = rules().types.filter((type) => type !== "entries").map((type) => [type, word(TYPE_TEXTS, type)]);
    const lists = valueOf(LISTS).map(({ name }) => [name, name]);
    const all = [["", t("admin.ui.editor.field.new_list")], ...lists];
    const set = (name) => (value) => {
      field[name] = value;
      again();
    };
    const takeOut = () => {
      guide.fields.splice(n, 1);
      again(`editor-guide-caption-${Math.max(0, n - 1)}`);
    };
    return h(
      "div",
      { class: "inset" },
      text(`caption-${n}`, t("admin.ui.editor.guide.field", { n: n + 1 }), field, "caption"),
      selectRow(
        `editor-guide-type-${n}`,
        t("admin.ui.editor.field.type"),
        types,
        field.type,
        set("type"),
        findable(field.type),
      ),
      isOfList
        ? selectRow(`editor-guide-list-${n}`, t("admin.ui.editor.field.list"), all, field.list, set("list"))
        : null,
      isOfList && !field.list
        ? text(`terms-${n}`, t("admin.ui.editor.lists.allowed"), field, "terms", {
            rows: 5,
            hint: t("admin.ui.editor.lists.per_line"),
          })
        : null,
      text(`ask-${n}`, t("admin.ui.editor.guide.rule"), field, "ask", {
        rows: 2,
        hint: t("admin.ui.editor.guide.rule.hint"),
      }),
      guide.fields.length > 1 ? button(t("admin.ui.editor.guide.remove", { n: n + 1 }), takeOut) : null,
    );
  }

  function drawGuide() {
    const errors = h("div", { class: "rejected", role: "alert" });
    const preview = h("div");
    const show = () => {
      const { snippet, lists } = fromGuide();
      const name = h("p", { class: "code" }, `${snippet.part}.json`);
      preview.replaceChildren(name, ...storedParts(snippet.fields, true, lists));
    };
    const text = (id, name, object, field, options = {}) => {
      const set = (value) => {
        object[field] = value;
        errors.replaceChildren();
        show();
      };
      return textRow(`editor-guide-${id}`, name, object[field], { ...options, set });
    };
    const again = (focus = null) => {
      refresh();
      if (focus) focusOn(focus);
    };
    const more = () => {
      guide.fields.push(emptyField("text"));
      again(`editor-guide-caption-${guide.fields.length - 1}`);
    };
    const sections = pathTo("page")
      .at(-1)
      .kids.filter((node) => node.accepts)
      .map((node) => [node.id, node.title]);
    const section = sections.some(([id]) => id === guide.section) ? guide.section : "";
    const notice = h("p", { class: "reason", role: "status" });
    const effect = h("p", { class: "reason" });
    const intoSection = (id) => {
      guide.section = id;
      const source = id === "" ? "ai" : at(pathTo(id).at(-1).path).source;
      const isFacts = source === "facts";
      notice.textContent = isFacts ? factsNotice() : "";
      notice.hidden = !isFacts;
      effect.textContent = newSnippetNotice(source);
    };
    intoSection(section);
    const offer = [t("admin.ui.editor.guide.template"), " ", link(t("admin.ui.editor.templates"), openTemplates)];
    show();
    return [
      h("h3", {}, t("admin.ui.editor.guide.title")),
      templates().length ? h("p", { class: "hint" }, offer) : null,
      text("question", t("admin.ui.editor.guide.question"), guide, "question", {
        rows: 2,
        hint: t("admin.ui.editor.guide.question.hint"),
      }),
      text("topic", t("admin.ui.editor.guide.topic"), guide, "topic", {
        hint: t("admin.ui.editor.guide.topic.hint"),
      }),
      text("ask", t("admin.ui.editor.guide.ask"), guide, "ask", {
        rows: 3,
        hint: t("admin.ui.editor.guide.ask.hint"),
      }),
      h("div", { class: "lead" }, t("admin.ui.editor.guide.fields")),
      guide.fields.map((field, n) => guideField(field, n, text, again)),
      button(t("admin.ui.editor.add.field"), more, { id: "editor-guide-more" }),
      selectRow(
        "editor-guide-section",
        t("admin.ui.editor.guide.place"),
        [["", t("admin.ui.editor.guide.new_section")], ...sections],
        section,
        intoSection,
      ),
      notice,
      preview,
      effect,
      errors,
      h(
        "div",
        { class: "control tools" },
        button(t("admin.ui.editor.guide.create"), () => finishGuide(errors), {
          id: "editor-guide-create",
          class: "button main",
        }),
        button(t("admin.ui.editor.guide.cancel"), closeGuide),
      ),
    ];
  }

  // --- Templates ----------------------------------------------------------------------------

  function openTemplates() {
    panel = "templates";
    refresh();
    showRight();
    focusOn("editor-template");
  }

  // Brings lists into others: an equal one is there already, another one of the same name gets a
  // new name. Returns all lists and the new names, old name -> new one.
  function joinLists(lists, brought) {
    const all = [...lists];
    const names = new Map();
    for (const list of brought) {
      const there = all.find((other) => other.name === list.name);
      if (there && same(there.values, list.values)) continue;
      const name = unique(list.name, listTaken([...all, ...brought.filter((other) => other !== list)]));
      if (name !== list.name) names.set(list.name, name);
      all.push({ ...copy(list), name });
    }
    return { all, names };
  }

  const listsIn = (fields) => new Set(allFields(fields).filter(isListed).map((field) => field.value_list));

  function takeSnippet(chosen, section, snippet) {
    const used = listsIn(snippet.fields);
    const brought = chosen.settings[LISTS].filter((list) => used.has(list.name));
    const { all, names } = joinLists(valueOf(LISTS), brought);
    const inHeader = headerNames();
    const fields = fieldsWithLists(copy(snippet.fields), names).map((field) =>
      field.header && inHeader.includes(field.name) ? { ...field, header: false } : field,
    );
    const part = unique(snippet.part, (name) => partTaken(name));
    const fresh = { ...copy(snippet), part, fields };
    const page = valueOf(PAGE);
    const found = page.findIndex((other) => withSnippets(other) && other.title === section.title);
    const n = found < 0 ? page.length : found;
    const links = !page.some((other) => other.links);
    const home = found < 0 ? { ...copy(section), snippet: [], links } : page[n];
    const sections = [...page];
    sections[n] = { ...home, snippet: [...home.snippet, fresh] };
    const renamed = [...(part === snippet.part ? [] : [part]), ...names.values()];
    const name = titleOfSnippet(fresh);
    step(
      ({ set }) => {
        set([PAGE], sections);
        set([LISTS], all);
      },
      {
        text: renamed.length
          ? t("admin.ui.editor.said.snippet_renamed", { name, names: renamed.join(", ") })
          : t("admin.ui.editor.said.snippet", { name }),
        select: [PAGE, n, "snippet", home.snippet.length].join("/"),
      },
    );
    focusRow();
  }

  // The own words, then those brought that are not among them; the case does not count.
  function joinWords(own, brought) {
    const all = [...own];
    for (const word of brought) if (!all.some((known) => sameName(known, word))) all.push(word);
    return all;
  }

  // The parties list stays as it is, so its lists stay too.
  function takeWhole(chosen) {
    const used = listsIn(valueOf(PARTIES));
    const kept = valueOf(LISTS).filter((list) => used.has(list.name));
    const { all, names } = joinLists(kept, chosen.settings[LISTS]);
    step(
      ({ set }) => {
        set([PAGE], copy(chosen.settings[PAGE]).map((section) => withLists(section, names)));
        set([HEADER], fieldsWithLists(copy(chosen.settings[HEADER]), names));
        set([LISTS], all);
        set([KEYWORDS], joinWords(valueOf(KEYWORDS), chosen.settings[KEYWORDS] || []));
        if (!valueOf(FILTER).trim()) set([FILTER], chosen.settings[FILTER] || "");
      },
      { text: t("admin.ui.editor.said.template", { name: chosen.title }), select: "page" },
    );
    focusRow();
  }

  function askWhole(chosen) {
    const { [PAGE]: page, [HEADER]: header } = chosen.settings;
    const marked = snippetsOf(page).flatMap((s) => s.fields.filter((field) => field.header));
    const names = [...programNames(), ...[...header, ...marked].map((field) => field.name)];
    const before = headerNames();
    const columns = valueOf(COLUMNS).filter(({ field }) => before.includes(field) && !names.includes(field));
    const lost = columns.map((column) => column.title || column.field).join(", ");
    const take = () => {
      dialog.close();
      takeWhole(chosen);
    };
    drawDialog(
      t("admin.ui.editor.template.ask", { name: chosen.title }),
      [
        h("p", {}, t("admin.ui.editor.template.replaces")),
        h("div", { class: "reason" }, t("admin.ui.editor.template.dossiers")),
        lost ? h("div", { class: "reason" }, t("admin.ui.editor.template.columns", { names: lost })) : null,
        h("p", {}, t("admin.ui.editor.template.unsaved")),
      ],
      [
        closeButton(),
        button(t("admin.ui.editor.template.whole"), take, { id: "editor-take", class: "button main" }),
      ],
    );
  }

  function drawTemplates() {
    const chosen = templates().find(({ name }) => name === template) || templates()[0];
    const { settings } = chosen;
    const fieldLine = (field) => {
      const list = isListed(field) ? settings[LISTS].find(({ name }) => name === field.value_list) : null;
      return h(
        "li",
        {},
        h("b", {}, titleOfField(field)),
        ` (${word(TYPE_TEXTS, field.type)}) `,
        field.instruction,
        list ? h("div", { class: "hint" }, list.values.join(", ")) : null,
        field.subfields.length ? h("ul", {}, field.subfields.map(fieldLine)) : null,
      );
    };
    const snippetPart = (section, snippet) => {
      const name = titleOfSnippet(snippet);
      const take = () => takeSnippet(chosen, section, snippet);
      return h(
        "details",
        { class: "entry" },
        h("summary", {}, h("b", {}, name), " ", h("span", { class: "code" }, `${snippet.part}.json`)),
        h(
          "div",
          { class: "inset" },
          h("p", {}, snippet.instruction),
          h("ul", {}, snippet.fields.map(fieldLine)),
          button(t("admin.ui.editor.template.snippet", { name }), take),
        ),
      );
    };
    const sections = settings[PAGE].map((section) => [
      h("h4", {}, section.title, " ", h("span", { class: "tag" }, word(SOURCE_TEXTS, section.source))),
      withSnippets(section) ? section.snippet.map((snippet) => snippetPart(section, snippet)) : null,
    ]);
    const chooseTemplate = (name) => {
      template = name;
      refresh();
    };
    const offered = templates().map(({ name, title }) => [name, title]);
    return [
      h("h3", {}, t("admin.ui.editor.templates")),
      selectRow("editor-template", t("admin.ui.editor.template.choice"), offered, chosen.name, chooseTemplate),
      h("p", {}, chosen.text),
      chosen.notes.map((note) => h("p", { class: "reason" }, note)),
      button(t("admin.ui.editor.template.whole"), () => askWhole(chosen), {
        id: "editor-whole",
        class: "button main",
      }),
      settings[KEYWORDS] ? [h("h4", {}, label(KEYWORDS)), h("p", {}, settings[KEYWORDS].join(", "))] : null,
      settings[FILTER] ? [h("h4", {}, label(FILTER)), h("p", {}, settings[FILTER])] : null,
      settings[HEADER].length ? [h("h4", {}, label(HEADER)), h("ul", {}, settings[HEADER].map(fieldLine))] : null,
      sections,
    ];
  }

  // --- The structure as text ----------------------------------------------------------------

  function plain(value) {
    if (typeof value === "boolean") return value ? t("admin.ui.value.on") : t("admin.ui.value.off");
    if (Array.isArray(value)) return value.map(plain).filter(Boolean).join(" | ");
    if (value !== null && typeof value === "object") {
      return Object.values(value).map(plain).filter(Boolean).join(", ");
    }
    return value == null ? "" : String(value);
  }

  function linesOf(node) {
    const lines = node.keys.map((key) => [`${label(key)} (${key})`, plain(valueOf(key))]);
    if (!node.path) return lines;
    const value = at(node.path);
    if (typeof value !== "object") return [[node.path[0], plain(value)]];
    const names = node.path.filter((part) => typeof part === "string" && part !== "subfields");
    const shape = names.slice(1).reduce((found, name) => fieldsOf(found)[name], state.settings[names[0]]);
    for (const [name, field] of Object.entries(fieldsOf(shape))) {
      if (field.type === "object" || value[name] === false) continue;
      lines.push([`${field.label} (${name})`, plain(value[name])]);
    }
    return lines;
  }

  function asText() {
    const lines = [`# ${t("admin.ui.editor.text.title")}`, "", t("admin.ui.editor.about.text"), ""];
    const put = (node, depth) => {
      const pad = "  ".repeat(depth);
      lines.push(`${pad}- ${node.title}${node.tag ? ` [${node.tag}]` : ""}`);
      for (const [name, text] of linesOf(node)) {
        if (text) lines.push(`${pad}    ${name}: ${text.replaceAll("\n", `\n${pad}      `)}`);
      }
      for (const kid of node.kids) put(kid, depth + 1);
    };
    for (const node of nodes.filter(({ id }) => id !== "about")) put(node, 0);
    return lines.join("\n");
  }

  async function copyText() {
    try {
      await navigator.clipboard.writeText(asText());
      say(t("admin.ui.editor.said.copied"));
    } catch {
      say(t("admin.ui.editor.said.not_copied"));
    }
  }

  // --- Drawing ------------------------------------------------------------------------------

  const rowName = (id) => `editor-row-${id}`;
  const focusRow = () => document.getElementById(rowName(selected))?.focus({ preventScroll: true });

  // In a narrow window the right side stands below the tree.
  function showRight() {
    const { top } = place.right.getBoundingClientRect();
    if (top < 0 || top > innerHeight - 120) place.right.scrollIntoView({ block: "start" });
  }

  // Unfolds the way to a node and chooses it.
  function visit(id) {
    choose(id);
    refresh();
    document.getElementById(rowName(id))?.scrollIntoView({ block: "center" });
    showRight();
  }

  // Leads to a setting, or to an entry or field in it; `id` is that of a field on another page.
  function show(id) {
    const where = placeIn(id);
    const node = nodeAt(where);
    if (!node) return;
    if (fineOf(node).includes(where.split("/")[0])) fineOpened.add(node.id);
    visit(node.id);
    // Some fields of an entry have another name here; its heading always comes first.
    const field = where.startsWith(`${node.id}/`) ? where.slice(node.id.length + 1).split("/")[0] : "";
    const named = { value_list: "list", values: "terms" }[field] || field;
    const target = [id, `editor-${node.id}-${named}`, `editor-${node.id}-first`]
      .map((other) => document.getElementById(other))
      .find(Boolean);
    if (!target) {
      focusRow();
      return;
    }
    const part = target.closest(".part") || target;
    part.scrollIntoView({ block: "nearest" });
    part.classList.add("flash");
    focusOn(target.id);
  }

  // A line with links to other nodes.
  function seeAlso(lead, ...ids) {
    const links = ids.map((id) =>
      link(pathTo(id).at(-1).title, () => {
        visit(id);
        focusRow();
      }),
    );
    return h("p", { class: "note" }, lead, " ", links.flatMap((one, n) => (n ? [", ", one] : [one])));
  }

  function pick(id) {
    selected = id;
    panel = "node";
    opened.add(id);
    refresh();
    focusRow();
    showRight();
  }

  function fold(id, on = !opened.has(id)) {
    if (on) opened.add(id);
    else opened.delete(id);
    drawTree();
  }

  // Where a dragged entry would go: beside an entry of its kind or into what takes it.
  function dropPlace(node, event) {
    const moving = pathTo(dragged).at(-1);
    if (!isMovable(moving) || moving.id === node.id) return null;
    if (node.kind === moving.kind && node.path) {
      const box = event.currentTarget.getBoundingClientRect();
      const isAfter = event.clientY >= box.top + box.height / 2;
      const index = node.path.at(-1) + (isAfter ? 1 : 0);
      return { moving, target: listOf(node.path), index, mark: isAfter ? "after" : "before" };
    }
    if (node.accepts?.kind !== moving.kind) return null;
    return { moving, target: node.accepts.path, index: at(node.accepts.path).length, mark: "into" };
  }

  // What the mouse does with a row of the tree.
  function dragging(node) {
    const mark = (event, name) => {
      const { classList } = event.currentTarget;
      for (const other of ["before", "after", "into"]) classList.toggle(other, other === name);
    };
    return {
      dragstart: (event) => {
        dragged = node.id;
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", node.title);
      },
      dragend: () => {
        dragged = "";
      },
      dragover: (event) => {
        const found = dropPlace(node, event);
        mark(event, found?.mark);
        if (found) event.preventDefault();
      },
      dragleave: (event) => mark(event, null),
      drop: (event) => {
        event.preventDefault();
        const found = dropPlace(node, event);
        mark(event, null);
        dragged = "";
        if (found) move(found.moving, found.target, found.index);
      },
    };
  }

  function drawNode(node, level) {
    const hasKids = node.kids.length > 0;
    const isUnfolded = hasKids && opened.has(node.id);
    const isChosen = panel === "node" && node.id === selected;
    const isFlawedBelow = hasKids && !isUnfolded && everyNode(node.kids).some(isFlawed);
    const classes = ["node", `is-${node.kind}`, isChosen && "chosen", node.program && "is-program"];
    const foldClick = (event) => {
      if (!hasKids) return;
      event.stopPropagation();
      fold(node.id);
    };
    const arrow = isUnfolded ? "\u25be" : "\u25b8";
    const element = h(
      "div",
      {
        class: classes.filter(Boolean).join(" "),
        id: rowName(node.id),
        role: "treeitem",
        tabindex: node.id === selected ? "0" : "-1",
        "aria-level": level,
        "aria-selected": String(isChosen),
        "aria-expanded": hasKids ? String(isUnfolded) : null,
        draggable: isMovable(node) ? "true" : null,
        on: {
          click: () => pick(node.id),
          keydown: (event) => pressed(event, node, isUnfolded),
          ...dragging(node),
        },
      },
      h("span", { class: "fold", "aria-hidden": "true", on: { click: foldClick } }, hasKids ? arrow : ""),
      node.kind === "snippet" ? h("span", { class: "file", "aria-hidden": "true" }) : null,
      h("span", { class: "title" }, node.title),
      node.tag ? h("span", { class: "tag" }, node.tag) : null,
      isFlawed(node) || isFlawedBelow
        ? h("span", { class: "flaw" }, "!", h("span", { class: "unseen" }, t("admin.ui.editor.flawed")))
        : null,
    );
    const kids = isUnfolded
      ? h("div", { class: "kids", role: "group" }, node.kids.map((kid) => drawNode(kid, level + 1)))
      : null;
    if (node.kind !== "snippet") return [element, kids];
    return [h("div", { class: "box", role: "none" }, element, kids)];
  }

  function pressed(event, node, isUnfolded) {
    const rows = [...place.tree.querySelectorAll("[role=treeitem]")];
    const n = rows.indexOf(event.currentTarget);
    const parent = pathTo(node.id).at(-2);
    const keys = {
      Enter: () => pick(node.id),
      " ": () => pick(node.id),
      ArrowDown: () => rows[n + 1]?.focus(),
      ArrowUp: () => rows[n - 1]?.focus(),
      Home: () => rows[0].focus(),
      End: () => rows.at(-1).focus(),
      ArrowRight: () => {
        if (!node.kids.length) return;
        if (isUnfolded) rows[n + 1].focus();
        else fold(node.id, true);
      },
      ArrowLeft: () => {
        if (isUnfolded) fold(node.id, false);
        else if (parent) document.getElementById(rowName(parent.id))?.focus();
      },
    };
    if (!Object.hasOwn(keys, event.key) || event.ctrlKey || event.altKey || event.metaKey) return;
    event.preventDefault();
    keys[event.key]();
  }

  function drawTree() {
    const { activeElement: active } = document;
    const id = place.tree.contains(active) ? active.id : null;
    place.tree.replaceChildren(...nodes.flatMap((node) => drawNode(node, 1)).filter(Boolean));
    if (id) document.getElementById(id)?.focus({ preventScroll: true });
    if (!place.tree.querySelector("[tabindex='0']")) {
      place.tree.querySelector("[role=treeitem]").tabIndex = 0;
    }
  }

  function drawStatus() {
    place.said.textContent = said;
    place.undo.hidden = !isLast();
    place.due.hidden = [PAGE, HEADER].every((key) => same(valueOf(key), state.values[key]));
  }

  function say(text) {
    said = text;
    drawStatus();
  }

  function drawPlace() {
    const way = pathTo(selected);
    const node = way.at(-1);
    const above = way.slice(0, -1).map((other) => other.title).join(PART);
    const heading = h("h3");
    const notices = h("div");
    const show = () => {
      const now = pathTo(selected).at(-1);
      heading.textContent = now.title;
      notices.replaceChildren(
        ...flawsOf(now).map((text) => h("p", { class: "rejected" }, text)),
        // At a setting that stands here as it is, the message stands in its row.
        ...refusalsOf(now)
          .filter(({ key }) => !now.keys.includes(key))
          .map((message) => h("p", { class: "rejected" }, reasonParts(message))),
        ...effectsOf(now),
      );
    };
    show();
    effects.show = () => notices.isConnected && show();
    live.push(show);
    const fine = fineOf(node);
    const whole = listKey(node);
    const parts = [
      h("div", { class: "hint" }, above),
      heading,
      notices,
      node.notes.filter(Boolean).map((text) => h("p", { class: "note" }, explained(text))),
      node.keys.filter((key) => !fine.includes(key)).map(settingRow),
      node.body?.() || null,
      drawFine(node, fine),
      drawTools(node, way.at(-2)),
      drawRefill(node),
      whole ? defaultLine(whole, label(whole)) : null,
    ];
    if (node.kind === "snippet") {
      const stored = h("div");
      const fill = () => stored.replaceChildren(...storedParts(at(node.accepts.path), node.path !== null));
      fill();
      live.push(fill);
      parts.push(stored);
    }
    return parts;
  }

  // Everything dragging can do, for the keyboard as well.
  function drawTools(node, parent) {
    const tools = [];
    const now = () => pathTo(node.id).at(-1); // its title may have changed since
    if (node.accepts) {
      tools.push(button(t(ADD_TEXTS[node.accepts.kind]), () => add(node), { id: "editor-add" }));
    }
    if (!node.path) return tools.length ? h("div", { class: "control tools" }, tools) : null;
    const list = listOf(node.path);
    const n = node.path.at(-1);
    if (isMovable(node)) {
      const isEnd = n === at(list).length - 1;
      tools.push(
        button(t("admin.ui.entry.up"), () => move(now(), list, n - 1), { id: "editor-up", disabled: n === 0 }),
        button(t("admin.ui.entry.down"), () => move(now(), list, n + 2), { id: "editor-down", disabled: isEnd }),
      );
    }
    if (node.kind !== "list" || !usesOf(at(node.path).name).length) {
      const removing = button("", () => remove(now(), parent), { id: "editor-remove" });
      const name = () => {
        removing.textContent = t("admin.ui.editor.remove", { name: now().title });
      };
      name();
      live.push(name);
      tools.push(removing);
    }
    return [h("div", { class: "control tools" }, tools), isMovable(node) ? drawTarget(node, list, now) : null];
  }

  // The choice of another place for an entry.
  function drawTarget(node, list, now) {
    const others = everyNode().filter(
      (other) => other.accepts?.kind === node.kind && !same(other.accepts.path, list),
    );
    if (!others.length) return null;
    const where = (other) => pathTo(other.id).slice(1).map((one) => one.title).join(PART) || other.title;
    const options = others.map((other) => h("option", { value: other.id }, where(other)));
    const select = h("select", { id: "editor-target" }, options);
    const go = () => {
      const { path } = others.find((other) => other.id === select.value).accepts;
      move(now(), path, at(path).length);
    };
    return h(
      "div",
      { class: "control tools" },
      h("label", { for: "editor-target" }, t("admin.ui.editor.move.to")),
      select,
      button(t("admin.ui.editor.move.button"), go, { id: "editor-move" }),
    );
  }

  function drawRight() {
    const hadFocus = place.right.contains(document.activeElement);
    const back = focusNow();
    const drawPanel = { node: drawPlace, guide: drawGuide, templates: drawTemplates }[panel];
    live = [];
    place.right.replaceChildren(...drawPanel().flat(Infinity).filter(Boolean));
    const shown = panel === "node" ? selected : panel;
    // Another entry begins at its top; the same one drawn anew stays where it was.
    if (shown !== shownRight) place.right.scrollTop = 0;
    shownRight = shown;
    keepRejection();
    if (!hadFocus) return;
    back();
    // What had the focus is gone or cannot be pressed any more.
    if (!place.right.contains(document.activeElement)) focusRow();
  }

  // After every change; with `keep` the right side is only refreshed, not drawn anew.
  function refresh(keep = false) {
    nodes = branches();
    refusals = refusedNow();
    // The chosen entry is gone, such as after discarding all changes: then the one around it.
    selected = nodeAt(selected)?.id ?? "page";
    askEffects();
    if (panel === "templates" && !templates().length) panel = "node";
    if (guide) keepGuide();
    drawTree();
    drawStatus();
    if (keep) for (const renew of live) renew();
    else drawRight();
  }

  function drawLegend() {
    const items = Object.entries(LEGEND).map(([kind, [name, text]]) => {
      const file = kind === "snippet" ? h("span", { class: "file" }) : null;
      return h("li", {}, h("span", { class: `sign is-${kind}` }, file, t(name)), " ", t(text));
    });
    return h("ul", { class: "editor-legend" }, items);
  }

  function foldAll(on) {
    opened = new Set(on ? everyNode().map((node) => node.id) : []);
    if (!on) selected = pathTo(selected)[0].id;
    refresh();
  }

  function draw() {
    if (opened === null) {
      opened = new Set(["page", ...valueOf(PAGE).map((_, n) => `${PAGE}/${n}`)]);
      selected = "page";
    }
    place = {
      tree: h("div", { role: "tree", "aria-label": t("admin.ui.editor.text.title") }),
      right: h("div", { class: "side", role: "group", "aria-label": t("admin.ui.editor.right") }),
      said: h("span", { role: "status" }),
      undo: button(t("admin.ui.editor.undo"), undo, { id: "editor-undo" }),
      due: h("p", { class: "hint" }, t("admin.ui.editor.due")),
    };
    const tools = [
      button(t("admin.ui.editor.add.snippet"), () => openGuide(), { id: "editor-new", class: "button main" }),
      templates().length
        ? button(t("admin.ui.editor.templates"), openTemplates, { id: "editor-templates" })
        : null,
      button(t("admin.ui.editor.unfold"), () => foldAll(true), { id: "editor-unfold" }),
      button(t("admin.ui.editor.fold"), () => foldAll(false), { id: "editor-fold" }),
      button(t("admin.ui.editor.copy"), copyText, { id: "editor-copy" }),
    ];
    const element = h(
      "div",
      { class: "editor" },
      h("p", { class: "hint" }, t("admin.ui.editor.intro")),
      drawLegend(),
      h("div", { class: "control tools" }, tools),
      h("div", { class: "control tools" }, place.said, place.undo),
      place.due,
      h("div", { class: "halves" }, h("div", { class: "left" }, place.tree), place.right),
    );
    refresh();
    watchers.add(() => {
      if (!writing) refresh();
    });
    return element;
  }

  return { draw, show, isGuideFilled, forgetGuide, forgetStep };
})();
