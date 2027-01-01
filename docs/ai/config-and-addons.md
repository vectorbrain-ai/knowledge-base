# Configuration, settings and the extension point

## Purpose

Everything a process knows about "this installation" comes from one JSON config file, checked
strictly against a registry of settings. Add-ons and the AI connector extend that registry (and
the ledger, the tick, the CLI and the check) through a fixed set of module-level names, loaded
anew every round. This file is where to go to **add a setting, an add-on, an AI connector, a
language-dependent default or a CLI command**.

Package layout involved:

| Path | Responsibility |
|---|---|
| `vbkb/config/registry.py` | every core setting: type, default, limits, selection; object-list parts (`PARTS`); add-on key validation (`entries`, `explained`) |
| `vbkb/config/load.py` | strict loading: file + one `base` level, type check, defaults, language defaults, `supplement.read.*` merge; `evaluate` does the same with content not written yet |
| `vbkb/config/settings.py` | `Start` (config path + three locations, fixed per process) and `Settings` (values of one round) |
| `vbkb/config/locations.py` | default config path; `Locations` derived per round (inbox, volumes, sources, dossier folders) |
| `vbkb/config/module_directory.py` | extension point: sets the search path of `vbkb.addons` (`features.addon_paths`), loads add-ons (`features.addons`), AI connector (`ai.connector`) and quota calculator (`ai.quota`), validates, builds `Directory`; lists all connectors for `vbkb ai-agent` (`connectors`) and everything in the add-on folders for the admin interface (`offers`) |
| `vbkb/config/secret_store.py` | secrets file (`machine.secrets_file`): read, check, set; never prints a value |
| `vbkb/config/write.py` | the only writer of the config: `set_values`, `term_add`, `restore` (`.bak` file, change log); `changes` reads the change log |
| `vbkb/config/backup.py` | backups of the config with a comment ([admin-interface.md](admin-interface.md#backups)) |
| `vbkb/config/admin_shape.py` | check of the page descriptions for the admin interface, simple page for an add-on without one |
| `vbkb/config/config_reference.py` | generates `config_reference.json` (core, per system) and per add-on, and the overview page `docs/configuration.md` (`overview`, `OVERVIEW`) from the same slips; builds the page of the customization (`customization`) |
| `vbkb/config/self_check.py` | contextual config checks (warnings) for `vbkb check` |
| `vbkb/config/page_shape.py` | shape of the project page from `dossier.*` (see [rendering.md](rendering.md)) |
| `vbkb/config/dossier_templates.py`, `templates/<language>/<name>.json` | templates for the structure of a dossier (see "Dossier templates") |
| `vbkb/cli/settings_change.py` | `set_values` of `vbkb set` and the admin interface: `write.set_values` plus the refill orders the change needs |
| `vbkb/base/catalog.py` | language files, `Catalog`, the one process-wide language state |
| `vbkb/render/wording/<code>.py` | core language files: `NAME`, `TEXTS`, `DEFAULTS` |
| `vbkb/cli/__init__.py` | command table `COMMANDS`, dispatch to add-on commands |
| `vbkb/cli/admin/` | the admin interface `vbkb admin` ([admin-interface.md](admin-interface.md)) |
| `vbkb/tasks/docs.py` | `vbkb docs`: copy `docs/` and the docs of hung-in modules into the memory |
| `vbkb/tasks/overall_check.py` | `vbkb check`: config + programs + locations + connector + add-on checks |

Layering: `config` (layer below render) never imports `vbkb.render`; it reads the core catalog by
package name (`catalog.CORE = "vbkb.render.wording"`) or gets it passed in. The core never imports
`vbkb.addons` except through `module_directory._module` (`importlib.import_module(f"vbkb.addons.{short}")`).

## Entry points

| Entry | Code | Process |
|---|---|---|
| `vbkb <command>` | `vbkb.cmd` / `vbkb.sh` → `python -m vbkb.cli` → `vbkb/cli/__init__.py` `main` | short-lived CLI process |
| start of a long-running process | `settings.start(config)` | `service`, `ai-run`, `reconcile`, `run` |
| each round | `module_directory.read(start)` / `module_directory.for_round(start)` | same processes, every round |
| overall check | `overall_check.check(config, ai_load=...)` | `vbkb check`, `vbkb set`, `vbkb reconcile` |

## The three locations and the config path

- **Config path**: `--config FILE` (or positional `FILE` for `vbkb check`), else
  `locations.config_default()` = `<parent of code folder>\_Config\pipeline\config.json`
  (`CONFIGURATION = "_Config"`). The code folder is the repo root (`Path(__file__).parents[2]` of
  `locations.py`), so the config sits next to the code, never in it. Every further area
  ([service.md](service.md#areas)) has a config of its own, always named by `--config`;
  `vbkb permissions` takes several.
- **Three locations** (`settings.LOCATIONS`): `machine.memory`, `machine.work_dir`,
  `machine.log_folder`. Read once by `settings.start` and frozen in `Start` until the process
  restarts. `for_round` overwrites these keys in every round with the start values, so a changed
  config never moves them mid-process. Empty or non-absolute → `domain.RunImpossible` (the
  message for `machine.work_dir` adds "Run data never sits next to the code.").
- **Derived per round** (`locations.compose(settings)`): `inbox` = `machine.exchange` if set,
  else `<memory>\_Requests` (`INBOX`); `volumes` from `machine.volumes` (each `path` must be
  absolute); one `Source` per `storage.sources` entry: `dossier_folder = <memory>\<dossier_folder or type>`,
  or `None` with `only_text: true` (free folders; they also get the volumes of sources with
  `without_number: "general"`). `Locations.volume(path)` returns the deepest matching volume.
  Details of sources/volumes in [ingest.md](ingest.md) and [data-and-storage.md](data-and-storage.md).

## Main flow: loading a round

```mermaid
flowchart TD
    A["process start: settings.start(config)"] --> B["load.load(config) core keys only"]
    B --> C["catalog.use(language)"]
    C --> D["fix memory, work_dir, log_folder in Start"]
    D --> R["each round: module_directory.read(start)"]
    R --> E["load.load(config) silently: features.addons, ai.connector, ai.quota"]
    E --> F["catalog.use(language)"]
    F --> G["directory(): connector(ai.connector), then calculator(ai.quota)"]
    G --> H{"connector and calculator load and fit?"}
    H -- no --> H2["AI off + FAULT finding"]
    H -- yes --> I["load each add-on vbkb.addons.NAME"]
    H2 --> I
    I --> J{"NEED met, names free, keys valid, language file present?"}
    J -- no --> K["drop add-on, FAULT finding, restart reconciliation without it"]
    K --> I
    J -- yes --> L["Directory(connector, calculator, addons, findings)"]
    L --> M["settings.for_round(start, addons=directory.settings) (connector and calculator keys first)"]
    M --> N["load.load with core + add-on + connector keys"]
    N --> O["Settings: frozen values for this round"]
    O --> P["flows pass directory.tables / addon_types to ledger.open, daemons to tick"]
```

Steps:

1. `settings.start(config)`: `load.load(file)` (core keys only), `catalog.use(values["language"])`,
   validates the three locations, returns `Start`.
2. Per round `module_directory.read(start, ai_load=..., quota_load=...)`: pre-reads the config without add-on keys
   (unknown add-on keys are only warnings there; the warnings are discarded), sets the language,
   builds the `Directory` (below), then `settings.for_round(start, addons=directory.settings)`
   loads again with the add-on/connector keys; its warnings go to the log as
   `"Config %s: %s"`.
3. `Settings.value(key)` returns a deep copy; an unknown key is `KeyError("not in the config register: …")`
   (programming error, not a config error). Helpers: `enabled(feature)` → `features.<feature>.enabled`,
   `value_lists()`, `sources()` (sorted by
   `order`), `source(kind)`, `worker()` (≤0 = all cores).
4. There is no registration state in the process: the directory is rebuilt every round, so
   switching an add-on on/off takes effect at the next round. How the service and AI process
   loop over rounds: [service.md](service.md), [ai-round.md](ai-round.md).

## How `load.load` validates

`load.load(file, addons=())`:

- Missing file → `RunImpossible("The config is missing: …")`; unreadable / not a JSON object /
  not UTF-8 / locked → `"The config is not readable: …"`.
- `"base": "<file>"`: loaded first; a name or relative path counts from the folder of the config
  (`%NAME%` expanded). Exactly one level: `base` inside the base is dropped with a warning.
  Mixing: objects key by key, lists and scalars replace entirely. Several areas share settings
  this way: `_Config/shared.json`, named as `"base": "../shared.json"`
  ([service.md](service.md#areas)).
- Walk keys recursively (`_section`). Keys starting with `_` are comments. A registry key → typed
  check (`_value`). A prefix of registry keys → must be an object (section). Anything else →
  warning `"unknown key: <name> (has no effect)"`.
- Types (`registry.Type`): `text`, `path` (`%NAME%` expanded via `base.variables.expand`),
  `figure` (int, not bool), `decimal` (int or float → float), `switch` (bool only), `list` (texts),
  `pattern` (must compile; empty = none), `selection` (one of `entry.selection`), `object` (list of
  objects, fields per part; missing fields take field defaults; unknown fields warn),
  `figure_list`, `day` (one date as `YYYY-MM-DD`, empty = none), `data_list` (list of such dates),
  `date_patterns` (regexes; `{month_name}`
  placeholder; must have groups `day`, `year` and exactly one of `month`/`month_name`; the start of
  a period without a year is read by the regex of its end, see `features.facts.range_words`, a `list`).
  Limits `smallest`/`largest` are inclusive; the single values in `also_allowed` are valid
  outside them (`load._limits`).
- Missing keys take their default (`registry.default_value`). Language-dependent defaults come
  from `DEFAULTS` of the configured language's file; missing there → error (no fallback language).
- Any error → one `RunImpossible("Invalid values in config <origin>: <e1>; <e2> — correct them and verify with `vbkb check`.")`
  listing every bad key. No silent defaults for wrong values, no last-known-good state.
- Finally `_supplement`: for every `supplement.read.<list>` the terms are appended to
  `read.<list>`, case-insensitive dedupe.
- `supplement=False` leaves the lists without the learned terms, `expand=False` the paths with their
  `%NAME%`: for whoever shows or writes values (`write`, admin interface).

Contextual checks (required values, contradicting sources/volumes, pattern groups, features
lacking prerequisites, `company.tag`, page shape, `dossier.refill` entries without a part,
empty `read.core_documents` while the AI is to update dossiers, work/log folder on a network
path) are not in
`load` but in `self_check.check(loaded)`, all `Severity.WARNING`, shown by
`vbkb check`. Its `page(values)` and `party_fields(values)` also serve the admin interface when it
saves. See [reconcile.md](reconcile.md) for the overall check in the nightly run.

## The settings registry

`registry._ENTRIES` (exposed read-only as `registry.ENTRIES`) is the **only place for defaults**.
Defaults are neutral: no location, no source, no feature on, no company words. Entries are
immutable (`_fixed`: lists → tuples, dicts → `MappingProxyType`).

Sections of the core (prefixes): `language`, `company.*`, `machine.*`, `storage.*`,
`structure.*`, `permissions.*`, `times.*`, `reconcile.*`, `suspicion.*`, `ai.*` (only provider-neutral keys:
`ai.connector`, `ai.quota`, `ai.legacy_prepare`, `ai.legacy_prepare_from`, `ai.deadline_s`, `ai.core_document_max_kb`, `ai.skill_initial_fill`,
`ai.skill_refresh`, `ai.new_check_min`, `ai.calibration.example.<list>`), `read.*`, `dossier.*`,
`features.<feature>.*` (archives, sidecar, folder_directory, parties, facts,
quote_search, notices, alert, addons), `supplement.read.<list>`.

Helpers: `_text`, `_path`, `_figure(default, smallest=, largest=)`, `_comma` (decimal), `_figures`,
`_day`, `_data`, `_switch`, `_list`, `_pattern`, `_objects(part, default)`, `_by_language(kind, ...)`,
`_e(...)` for anything else. `Entry.private=True` keeps a value off the page of the
customization (blocklist, recipients, login names, secrets file; see "Page of the
customization").
Object-list parts live in `registry._PARTS` (`volume`, `source`, `collection_folder`, `lock`,
`phase`, `section`, `snippet`, `field`, `value_list`, `required_facts`, `list_column`, `refill`).

System-dependent defaults: `machine.tar`, `machine.soffice` from
`base.processes.DEFAULTS_BY_SYSTEM`; `registry.for_system(system)` yields the entries for another
system (only for the config reference).

Language-dependent defaults: `_by_language(...)` → `Entry(default=None, language_defaults=catalog.CORE)`;
value in `DEFAULTS[<key>]` of `vbkb/render/wording/<code>.py`. Current such keys:
`structure.office_words`, `structure.template_words`, `ai.skill_initial_fill`, `ai.skill_refresh`, `dossier.page`, `dossier.value_lists`,
`dossier.misc_caption`, `features.parties.postal_code_pattern`, `features.parties.fields`,
`features.facts.own_roles`, `features.facts.legal_forms`, `features.facts.without_fingerprint`,
`features.facts.keywords`, `features.facts.total_from`, `features.facts.months`,
`features.facts.date_patterns`, `features.facts.range_words`.

Some keys and where their effect is (all keys with limits and defaults: `docs/configuration.md`):

| Key | Effect |
|---|---|
| `ai.legacy_prepare_from` (type `day`) | resting cases never prepared whose newest file is older get no dossier on their own ([ai-round.md](ai-round.md)) |
| `dossier.findings_filter` | the company's own sentences on which contradictions are shown, empty = all; a change has no case read again, but the AI judges the open contradictions anew ([ai-round.md](ai-round.md#filter-of-the-contradictions-vbkbtasksfindings_filterpy)) |
| `read.ocr_pages` (0 = all), `read.deadline_page_s`, `read.text_max_char` | limits of text recognition and of the length of a text ([ingest.md](ingest.md)) |
| `features.facts.core_passages_char`, `core_passage_before_char`, `core_passage_after_char`, `passages_char` | room for the excerpts around the keywords when the AI reads long documents and, for core documents, writes the dossier ([ai-round.md](ai-round.md)) |
| `structure.office_words`, `structure.template_words` | only for `vbkb structure`, which reports folders with such words; they exclude nothing. An entry counts as a whole word, with `*` at the end also as the beginning of one, ignoring case (`rules/structure_pattern.Words`) |
| `structure.check_enabled`, `structure.check_every_days`, `permissions.check_enabled`, `permissions.check_every_days` | whether and how often the two checks repeat themselves ([reconcile.md](reconcile.md#regular-checks)) |

Explanations are **not** in the registry: core key `config.<key>`, core part field
`config.part.<part>.<field>`, both in `TEXTS` of every core language file. Repeated sentences stand
there as placeholders (`{setup_again}`, `{setup_again_mode}`, `{weekdays}`; `config_reference.HINTS`,
texts `config_reference.hint.<name>`): read an explanation with `config_reference.explanation`.

## Writing the config

`write.set_values(file, values, reason, addons=..., remove=..., test=False, follow_up=..., before_writing=...)`,
`write.term_add(file, {"read.<list>": [terms]}, reason, ...)` and
`write.restore(file, content, values, reason, ...)`:

- Reason required (empty → `ValueError("Reason missing — nothing written")`); unknown key →
  `KeyError`; bad value → `ValueError`; broken file / missing base → `RunImpossible`. All or nothing.
- A missing config file is created (its folder never). Values that already apply (including via
  base) are not written. Paths are compared as written: `%NAME%` instead of the same fixed path is a
  change.
- `remove` takes keys out of the file, so the base or the default applies again. `before_writing`
  gets the whole new content immediately before writing and can refuse it (admin interface).
- `follow_up(before, after, raw)` returns further values that the change brings along: it gets the
  effective values before and after and the new file content, runs only if something changes (also
  with `test=True`), and its values are checked and written in the same write.
- `vbkb set` and the admin interface call `cli.settings_change.set_values` instead. Its
  `follow_up` acts on changes to `rules.refill_order.KEYS` (`dossier.page`,
  `dossier.header_fields`, `dossier.value_lists`, `dossier.refill`): `refill_order.of_change`
  judges the consequences for finished dossiers, the entries in `dossier.refill` of removed parts
  are taken out (not while the new shape is invalid) and the orders needed are entered with the
  time as `mark`. It returns a `Change(new, consequences, refill)`; `as_data` turns the
  consequences into JSON with the sentences of `render/refill_text.py`
  ([rendering.md](rendering.md#refill-sentences-renderrefill_textpy)). A config edited by hand
  gets no orders. How orders are carried out: `tasks/dossier_refill.py`
  ([ai-round.md](ai-round.md)).
- Writes only the named file, never its base: backup `<file>.bak` (state before), then atomic
  JSON write (keeps `base`, comments, unknown keys), then one line per change appended to
  `config_changes.log` next to the file: `<time>\t<file name>:<key>\t<JSON value>\t<reason>`.
- `restore` puts back whole files from a backup, all or none, the config last. `changes(file,
  at_most)` returns the last lines of the change log, newest first.
- `term_add` writes learned terms under `supplement.read.<list>`, one log line per term (used by
  `vbkb calibration`).

## Dossier templates

`vbkb/config/dossier_templates.py` reads `vbkb/config/templates/<language>/<name>.json`, pure data;
a new file is a new template, without a change to the program. A template belongs to one language
and needs no counterpart in another. Fields: `title`, `text`, optional `notes` (sentences to read
before taking it over), `settings`, written as in the config: all of `dossier.page`,
`dossier.header_fields` and `dossier.value_lists` (`SETTINGS`), and if wanted
`features.facts.keywords` and `dossier.findings_filter` (`OPTIONAL`), nothing else. On taking a
template over, the editor adds its keywords to those of the company and takes its filter text
only where the company has none. `of_language(language)` returns the templates by file name; a
file that is unreadable, lacks a field or fails the registry's value check (warnings count) is
left out with a log warning. The editor of the dossier in the admin interface offers those of the set
language ([admin-interface.md](admin-interface.md)).

## Secrets

`vbkb/config/secret_store.py`. File location = `machine.secrets_file` (`KEY`); outside the
configuration folder, never backed up, never reported, never written by calibration.

- Format: `NAME=value` per line, UTF-8 with or without BOM, `#` comment, first occurrence wins,
  outer spaces and one pair of matching quotes stripped, empty value = no value. Names match
  `[A-Z][A-Z0-9_]*`.
- `location(settings)` → `Path | None` (relative path → `RunImpossible`). `value(file, name)`,
  `is_set`, `required(file, name, for_what)` (missing → `RunImpossible` naming name, file, purpose),
  `missing(file, {name: purpose})` → tuple of `Missing` or a single defect text (non-UTF-8), never
  aborts. `set_value(file, name, new)` replaces the first line or appends; keeps BOM, line endings,
  comments, permissions; no backup. `missing_error(missing)` builds the English error text.
- No message ever contains a value. Secret names in use: `SMTP_PASS`, `IMAP_PASS`, `GEHEIMCODE`
  (mail add-on), `TELEGRAM_TOKEN` (telegram add-on), `STOERMELDUNG_SMTP_PASS`
  (fault report, `vbkb/tasks/alert.py`).
- Set them by hand in the file or in the admin interface, which shows only whether one is set.
- Add-on `check(round, secrets_file)` gets the path as entered (`None` if not set); see
  `overall_check._addons`.

## The extension point (`module_directory`)

Selection in the config: `features.addons` (list of add-on names, order irrelevant, duplicates
collapsed), `ai.connector` (default `"opencode"`) and `ai.quota` (default `"budget"`). A company
with a Claude subscription sets `ai.connector = "claude"` and `ai.quota = "brake"` explicitly
(`vbkb ai-agent` writes both).

- Add-on name: `[a-z][a-z0-9_]*`, must **not** start with `ai_` (reserved for connectors) or
  `quota_` (reserved for quota calculators).
  Module `vbkb.addons.<name>`.
- Connector: `vbkb.addons.ai_<name>`, module attribute `CONNECTOR` of type `domain.AiConnector`.
  `module_directory.connector(name)`: empty `ai.connector` → AI off, info log only, no finding;
  invalid name / import error / no `CONNECTOR` → AI off, warning log, and `directory()` adds a
  `Severity.FAULT` finding `"AI connector <name> cannot be loaded — the AI is disabled (reason in the log)"`.
  A connector whose keys/tables do not fit → `"AI connector <name> does not fit (<reason>) — the AI is disabled"`.
  The CLI passes `cli.ai_connector` as `ai_load`; tests inject their own.
- Quota calculator: `vbkb.addons.quota_<name>`, module attribute `CALCULATOR` of type
  `domain.QuotaCalculator`, chosen by `ai.quota` (default `"budget"`). Loaded only with a connector;
  checked like an add-on (settings, tables, commands, texts). A calculator that cannot be loaded,
  is empty or does not fit → the AI is disabled with a finding of the same kind as for the
  connector (texts `check.quota_missing`, `check.quota_unloadable`, `check.quota_unfit` of the core
  catalog, read by `module_directory._core_text`; an add-on without a file for the set language:
  `check.no_language_file`). `Directory.calculator` holds it; its commands (`ai-quota`) come before those of the
  add-ons. The prefix `quota_` is reserved for calculators, like `ai_` for connectors.
- A calculator of one's own (`domain.QuotaCalculator`) brings
  `may_launch(settings, category, size, task_type)` (`task_type` = that of the job, `None` if the
  question is for no particular session), `record`, `display` and optionally `check`. Loading
  does not check signatures; a `may_launch` without the parameter `task_type` raises when called.
  In the calls of the AI round (`circuit_breakers.protected`) this opens the fault "quota
  calculator faulty" (see [faults-and-alerts.md](faults-and-alerts.md)): requests begin anyway,
  maintenance and archived cases (`legacy`) are refused. The other callers are not guarded: questions by mail or
  Telegram get no AI session, and `_pulse.json` and the AI page are not written. Optional `agents(settings)` → how many sessions may run side by side now; without
  it, as with both shipped calculators, one runs at a time (see [ai-round.md](ai-round.md)). Optional for
  the overview of the admin interface: `levels(settings)` → `domain.QuotaLevel`s for the bars,
  `refusal(settings)` → the sentence while the provider declines every session (own budget: while it is
  used up), empty if nothing is declined. Without them only the text of `display` stands there.

### Fixed names an add-on module may define (all optional)

| Name | Type | Meaning |
|---|---|---|
| `NEED` | tuple of add-on names | dependencies; each must be in `features.addons` and running |
| `ADDON_TYPES` | tuple of `domain.AddonType(name, addon, fields, with_dossier=False)` | attempt type → ledger table `addon_<name>` |
| `TABLES` | tuple of `domain.AddonTable(name, addon, columns)` | plain table `addon_<name>` (id + text columns) |
| `SETTINGS` | tuple of `domain.AddonSettings` | config keys, validated by `registry.entries` |
| `WORDING` | `catalog.Catalog` | display texts, keys start with `<addon>.`; explanations `config.<key>` |
| `check(round, secrets_file)` | function → `Sequence[domain.CheckFinding]` | add-on part of `vbkb check` |
| `daemons(work_dir)` | function → tuple of `domain.Daemon(name, addon, module, extra_addon=(), lock=None)` | processes the tick starts (log `_<name>.log`); see [service.md](service.md) |
| `COMMANDS` | `{command_name: (function, help)}` | `vbkb <command_name>`; `function(list[str]) -> int`; `help` is a catalog key if `WORDING` exists |
| `ATTACHMENTS` | function | accepts incoming attachments; at most one add-on may define it |
| `SECRETS` | `{secret_name: catalog_key}` | its secrets (name `[A-Z][A-Z0-9_]*` as in the secrets file, purpose as text key in `WORDING` for every language; without `WORDING` no secrets are possible); set in the admin interface |
| `ADMIN_PAGE` | `domain.AdminPage` | layout of its settings in the admin interface; without it, or with a wrong one, a simple page ([admin-interface.md](admin-interface.md#a-page-of-an-add-on)) |

Every `ADDON_TYPES`/`TABLES` entry must carry `addon=<own name>`. Loading, `daemons` and `check`
must be side-effect free (the directory loads add-ons several times per round). Foreign code runs
inside `_attempt`: any `Exception` turns into a reason string, `BaseException` passes.

### Validation and drop-out (`directory`, `_addon`, `_outage`, `_contradiction`)

An add-on drops out (only that one; reason logged as `"%s — not started"` and added as
`Severity.FAULT` finding) when:

- name invalid or `ai_…`; module not importable; a fixed name has the wrong type
  (`"<FIELD> is not a list"`, `"daemons could not be determined (...)"`, `"WORDING is not a catalog"` …);
- a `NEED` add-on is not switched on (`"Add-on <a> needs the add-on <b>, which is not switched on"`)
  or itself dropped out (`"…, which is not running"`);
- its `WORDING` has no language file for the configured language;
- its settings are rejected by `registry.entries` or lack explanations (`registry.explained`);
- an `ADDON_TYPES`/`TABLES` name is already taken in the ledger (by connector or earlier add-on);
- a command name is a core command (`CORE_COMMAND`) or belongs to the chosen calculator or an accepted add-on;
- a second add-on defines `ATTACHMENTS`.

After any drop-out the whole acceptance loop restarts without it, so dependents of a dropped
add-on drop too. Order in `features.addons` therefore does not matter.

Add-on key rules (`registry.entries`): dotted (`[a-z][a-z0-9_]*(\.[a-z0-9_]+)+`), first segment
not a core section, unique, never both key and section prefix; type one of `registry.Type`.
`type="object"` needs `fields` (each `AddonSettings`, name `[a-z][a-z0-9_]*`, not object, no
nested fields); only object lists have fields. `language_defaults="<package>"` (e.g.
`vbkb.addons.questions.texts`) means `default=None` and the value comes from `DEFAULTS` of that
package's language file. `by_system={"windows": ..., "linux": ...}` only affects the config
reference. An add-on with a catalog must have `config.<key>` (and `config.<key>.<field>`) in it;
an add-on without a catalog must fill `AddonSettings.explanation`. `AddonSettings.hidden=True`
keeps a setting fully valid (check, `vbkb set`, `vbkb value`) but out of the config reference
and the page of the customization. `also_allowed` names single values valid outside
`smallest`/`largest` (e.g. -1 = no limit). `private=True` (setting or object-list field) keeps the
value off the page of the customization: set it for blocklists, lists of who may ask, login
names and addresses.

`Directory` properties consumed by flows: `connector` (already composed with the calculator,
see below), `calculator`, `addons`, `findings`, `addon_types`, `tables` (connector, calculator,
then add-ons), `settings` (same order), `daemons`, `commands` (calculator first), `attachments`.

`module_directory.offers(work_dir)` is independent of this: it loads every package in the add-on
folders on its own, switched on or not, and returns an `Offer` with what it brings or the `reason`
why not. Only the admin interface uses it; only there `ADMIN_PAGE` is checked.

### Further add-on folders (`features.addon_paths`)

Add-on packages from another repository hang in without being copied into `vbkb/addons`.

- **Setting:** `features.addon_paths` (list of absolute folders, default `[]`) is read before
  loading, like `features.addons`, `ai.connector` and `ai.quota`. Each folder holds add-on
  packages as `vbkb/addons` does (`<name>/__init__.py`).
- **Search path:** `module_directory.directory(..., addon_paths=...)` calls `addon_folders`
  and `_search`: the `__path__` of the package `vbkb.addons` becomes the own folder
  (`OWN_FOLDER`) followed by the valid folders, in config order, each once. A module keeps its
  name `vbkb.addons.<name>` wherever it lies. A folder dropped from the setting leaves the search
  path in the next reading; modules loaded from it are removed from `sys.modules`.
  `extra_folders()` returns the further folders currently on the path.
- **Invalid entries** (check message, severity fault; the entry is not used, the rest works):
  relative path (`check.addon_path_relative`), no such folder (`check.addon_path_missing`).
  Duplicates and the own folder are dropped without a message.
- **Same package name in two folders:** for every name in `features.addons`, `ai.connector`
  (`ai_<name>`) and `ai.quota` (`quota_<name>`), `_twins` counts the folders on the search path
  holding it before any import. Exactly that package is not loaded; `check.addon_twice` names
  all places. A connector or calculator in two folders turns the AI off like one that does not
  load.
- **Daemons:** a daemon runs in a fresh process (`python -m vbkb.addons.<name>`), which imports
  its module before it reads any config. So `flows.tick._launch` passes the valid folders in the
  environment variable `VBKB_ADDON_PATHS` (`module_directory.PATHS_VARIABLE`, folders separated
  by `os.pathsep`, empty when none); `vbkb/addons/__init__.py` (`search_path`) extends
  `__path__` from it at import. Each later reading of the config sets the same folders again.
- **Connector choice:** `connectors()` lists `ai_<name>` folders in `vbkb/addons` and in every
  further folder; a name in two folders is listed with the twin message and cannot be chosen.
- **Config reference:** `vbkb config-reference` writes the reference of an add-on into the
  folder the add-on lies in (`config_reference._homes`). The command reads no config: further
  folders reach it only through `VBKB_ADDON_PATHS` set in the calling shell.
- **Docs of a module:** a package puts its docs into `<name>/docs/`; `vbkb docs` stores them in
  the memory under `Knowledge-Base-Docs/addons/<name>/` (see "`vbkb docs`").
- **Tests of another repository:** run the core suite with `VBKB_ADDON_PATHS` (its add-on
  folder) and `VBKB_EXTRA_ADDON_RULES` (a Python file with additional rules for the core's
  import and naming checks, read by the test environment).

### Shipped add-ons (open package)

| Add-on | NEED | Brings |
|---|---|---|
| `questions` | – | `SETTINGS` `questions.*`, `TABLES` `questions_dispatch`, `WORDING`, `check` |
| `mail` | `questions` | `ADDON_TYPES` `mail_message`, `TABLES` `mail_read_pointer`, `SETTINGS` `mail.*`, daemon `channel_mail` (lock `<work_dir>\running\channel_mail.lock`), `COMMANDS` `mail-check`, `mail-read-pointer`, `check`, `SECRETS` |
| `telegram` | `questions` | `ADDON_TYPES` `telegram_message`, `TABLES` `telegram_read_pointer`, `SETTINGS` `telegram.*`, daemon `channel_telegram`, `COMMANDS` `telegram-check`, `telegram-read-pointer`, `telegram-look-up`, `release`, `check`, `SECRETS` |
| `mobile_upload` | `questions` | `ADDON_TYPES` `mobile_upload_storage`, `SETTINGS` `mobile_upload.*`, `ATTACHMENTS`, `COMMANDS` `storage-take-back` |
| connector `ai_opencode` | – | `CONNECTOR` (name `opencode`, `quota` `budget`, `questions`), settings `ai_opencode.*`, wording |
| connector `ai_claude` | – | `CONNECTOR` (name `claude`, `quota` `brake`), settings `ai_claude.*`, wording |
| calculator `quota_budget` | – | `CALCULATOR` (name `budget`), settings `quota_budget.*`, wording, command `ai-quota` |
| calculator `quota_brake` | – | `CALCULATOR` (name `brake`), settings `quota_brake.*`, wording, command `ai-quota` |

All of them bring an `ADMIN_PAGE`; connectors and calculators theirs as `admin_page`, as sections of
the core pages `ai` and `quota`.

Connectors and calculators are not switched on in `features.addons`; they bring their parts in
the fields of `CONNECTOR`/`CALCULATOR`. Only one calculator is loaded, so `ai-quota` is always the
command of the chosen one.

Behavior of these: [questions-on-the-road.md](questions-on-the-road.md),
[ai-connector-opencode.md](ai-connector-opencode.md), [ai-connector-claude.md](ai-connector-claude.md),
[quota-budget.md](quota-budget.md).

Example config fragment (demo installation with a Claude subscription, project `P-2026-014`;
without the `ai` part it would run on `opencode`/`budget`):

```json
{
  "language": "en",
  "company": {"name": "Demo Company", "tag": "demo"},
  "ai": {"connector": "claude", "quota": "brake"},
  "features": {"addons": ["questions", "mail"]},
  "mail": {"whitelist": [{"identifier": "office@example.com", "name": "Office"}]}
}
```

```mermaid
sequenceDiagram
    participant P as "process (service / ai-run / CLI)"
    participant MD as "module_directory"
    participant A as "vbkb.addons.NAME"
    participant R as "registry / load"
    participant L as "ledger / tick / overall_check"
    P->>MD: "read(start)"
    MD->>R: "load.load(config) (core keys)"
    MD->>A: "import, read fixed names"
    A-->>MD: "NEED, SETTINGS, TABLES, WORDING, daemons(work_dir) ..."
    MD->>R: "entries(settings) + explained(settings, wording)"
    MD-->>P: "Directory (findings for drop-outs)"
    P->>R: "settings.for_round(start, addons=directory.settings)"
    P->>L: "ledger.open(tables, addon_types), tick(daemons), check(round, secrets_file)"
```

## AI connector selection (`ai.connector`)

- `ai.connector` is a plain `text` key, default `"opencode"`; empty = AI off without finding.
  `ai.quota` likewise, default `"budget"`. Shipped: `opencode` with `budget`, `claude` with
  `brake`. A company with a Claude subscription sets `"ai": {"connector": "claude", "quota":
  "brake"}` explicitly.
- Choosing: `vbkb ai-agent` lists every folder `ai_<name>` under `vbkb/addons` and the further
  add-on folders (`module_directory.connectors()`: each connector loaded and checked alone, only for this
  question; one that does not load or fit stays in the list with its reason and cannot be
  chosen; `ConnectorOffer(name, connector, reason)`). On a change it writes `ai.connector` and,
  if the chosen connector recommends one (`AiConnector.quota`), `ai.quota`; then it runs the
  connector's own `questions`. Label per connector: `<add-on>.agent_label` from its catalog.
- Connector keys (`CONNECTOR.settings`) and tables (`CONNECTOR.tables`) exist only when it is
  chosen; they are validated before any add-on (`_contradiction` against an empty `Directory`).
- The core calls only `may_launch(settings, category, size, task_type)`, `launch(settings, job)`,
  `display(settings)`, `check(settings)` and, if present, `agents(settings)`, `levels(settings)` and
  `refusal(settings)`
  (`domain.AiConnector`); `module_directory.compose` builds the connector the core gets:
  `may_launch`, `display`, `agents`, `levels` and `refusal` from the quota calculator (`ai.quota`), `launch` =
  connector `launch` followed by the calculator's `record` (a failing `record` only logs a
  warning), `check` = both checks. So a connector delivers `AiAnswer.limits` and/or
  `AiAnswer.cost` instead, and may report `AiAnswer.calculated_cost` too. To add a provider: create
  `vbkb/addons/ai_<name>/__init__.py` with `CONNECTOR = domain.AiConnector(name="<name>", ...)`,
  its keys under `ai_<name>.*`, a `texts/<code>.py` catalog per core language, and a
  `config_reference.json` generated by `vbkb config-reference`.
- `vbkb calibration` requires a connector (`cli.calibration.ai_off` otherwise). AI round
  behavior: [ai-round.md](ai-round.md).

## Language file / wording mechanism

`vbkb/base/catalog.py`:

- A language is a file `<code>.py` (`[a-z]{2}(_[a-z]{2})?`, e.g. `en`, `de`, `es`, `en_gb`) in a
  package, with `TEXTS: dict[str, str]`. Core files (`vbkb/render/wording/`) additionally have
  `NAME` (English name of the language for AI jobs, `catalog.language_name()`) and `DEFAULTS`.
- Installed languages = codes of the core files, determined once (`catalog.recognize`); they are
  the `selection` of the `language` setting. A new core file is a new language (see
  `docs/new-language.md`).
- One process-wide state: `catalog.use(language)` (set by `settings.start`, each
  `module_directory.read`, and CLI `_config`/`_use_language`). Initial `en`.
- `Catalog.of_package(pkg)`; `text(key, **values)` formats in the current language; missing key =
  `KeyError`, no fallback. `has(key)`, `keys(language)`.
- Core catalog: `vbkb.render.wording.CORE` (`wording.text`). Add-on catalogs:
  `Catalog.of_package("vbkb.addons.<x>.texts")`, exposed as `WORDING`, keys prefixed `<addon>.`
  plus `config.<key>` explanations and `<addon>.cli.<command>.help`.
- Code identifiers and log lines are English; user-facing texts go through the catalog. Some
  error texts (`secret_store`, `load`, `module_directory` findings) are English in code by design.

## Config reference

`config_reference.core(texts, system=...)` renders every core key with default plus a comment key
`_<name>` holding type, limits/selection and explanation; part fields under `_parts`. It is itself
a valid config. Shipped files, which must be byte-identical to freshly generated ones:
`vbkb/config/config_reference.json` (Windows), `vbkb/config/config_reference_linux.json`, and per
add-on `vbkb/addons/<name>/config_reference.json` (+ `config_reference_linux.json` only where a
default differs, e.g. `ai_claude`). Add-on references are generated for every add-on package on
the search path of `vbkb.addons` (also connectors and calculators), independent of the local
config, and written into the folder the add-on lies in (further folders only via
`VBKB_ADDON_PATHS`, see "Further add-on folders"); plain
add-ons load together, each connector/calculator alone (`module_directory.alone`). Settings with
`hidden=True` are left out. A reference of an add-on that does not load is missing and reported. With a target folder: `config_reference.json`
plus `config_reference.<addon>.json`, own system only.

### Page of the customization (`_Customization.md`)

`config_reference.customization(value, texts, running=...)` renders, in the configured language,
how this installation is set: the running connector, quota calculator and add-ons by package
name, then every setting whose value differs from its default (both compared as the loader
normalizes them), with value and explanation. A private setting is named without its value, a
private field of an object list is hidden in every entry, hidden add-on settings stay out. No
date, so the page changes only with the customization.

`tasks.web_output.customization_write` writes it to `<memory>\_Customization.md`
(`storage.web_folder.CUSTOMIZATION`) only if the text changed: with the web output
(`web_output.maintain`) and after a run without work (`web_output.settings_write`, called by
`flows/run.py`); a failure is a by-product and does not stop the run.

## CLI command table

Core table `COMMANDS` in `vbkb/cli/__init__.py`; names mirrored in
`module_directory.CORE_COMMAND`. Help keys `cli.<command>.help` in the core catalog; argparse help
text of the core commands is English in code. The command `ai-quota` takes description and option help
from the catalog of the chosen calculator (`quota_<name>.cli.ai_quota.*`). Every command accepts `--config FILE` except `check` (positional) and
`config-reference`. Return values: 0 ok, 1 failed/impossible/findings, 2 argument error.

| Command | Function | Does | Return |
|---|---|---|---|
| `run --case NO \| --sweep [--all] [--one] \| --poll [--one]` | `run_from_hand` | ingest by hand ([ingest.md](ingest.md)) | 0 read/finished, 1 not read/occupied/impossible |
| `service` | `service_launch` | service loop ([service.md](service.md)) | 0 ran or already running, 1 impossible |
| `ai-run [--once \| --quota-report \| --ai-reenable]` | `ai_run` | AI process ([ai-round.md](ai-round.md)) | 0 / 1 |
| `reconcile` | `reconcile_launch` | nightly reconcile + check ([reconcile.md](reconcile.md)) | 0 report written, 1 |
| `permissions [--when-due] [--config FILE …]` | `permissions_launch` → `flows.permissions.running` | permissions check over the areas of these configs, `--config` once per area ([reconcile.md](reconcile.md#permissions-check)); `--when-due` only if switched on and due, then one line | 0 ran, whatever it found, or not due, 1 impossible, 2 call |
| `structure [--report FILE \| --when-due]` | `structure_launch` → `flows.structure_check.running` | structure test before the first reading in: lists only the names on the volumes of `machine.volumes` (memory, work and log folder may be missing; without a work folder `--report` is required), prints a short report and writes the full one (JSON) to `<work_dir>\structure\` or to the new file `FILE` (not in the memory or on a volume); names of folders never go to the log | 0 test ran, whatever it found, 1 impossible, 2 call |
| `check [FILE]` | `config_check` → `_check` | `overall_check.check`; prints `cli.check.ok` or one line per finding + `cli.check.count` | 0 clean, 1 findings/impossible |
| `set KEY (VALUE \| --value-file FILE) (--reason "…" \| --preview)` | `value_set` → `_set` | VALUE parsed as JSON else text; `--value-file` instead of VALUE (exactly one of the two): the UTF-8 file (BOM allowed, trailing line breaks dropped) is read the same way, so lists and objects pass no shell; unreadable → `cli.set.value_file_unreadable`, return 2; `settings_change.set_values` with keys of switched-on add-ons (none if file missing); prints `cli.set.done`/`cli.set.unchanged`, after a change to a key of `time_rule.WAKE_KEYS` also `cli.set.setup_again` (run the setup again), after a change to `refill_order.KEYS` the consequences (`_consequences`: groups, `cli.set.orders`, `cli.set.refill_how` with the `dossier.refill` value that fills anew what stays, notes); then `_check`. `--preview`: nothing written, no reason needed, `cli.set.preview` (or `unchanged`), the same consequences (`cli.set.refill_later` instead of the value), errors of an invalid new page shape, no `_check` | 2 nothing written (also `--reason` missing without `--preview`); preview 0; else as `check` |
| `value KEY` | `value_display` | prints exactly one line on stdout (text raw, else JSON); all logging redirected to stderr (start scripts read it) | 0, 1 config unreadable, 2 unknown key |
| `wake-times` | `wake_times_display` | the wake plan for the setup (`time_rule.wake_times`), one line per weekday with wake times (`Mon 04:00 08:00`, weekdays always English); in continuous operation or without any wake time stdout stays empty and the reason goes to stderr (see [service.md](service.md)) | 0 (also without a plan), 1 config unreadable, 2 call |
| `config-reference [TARGET]` | `config_reference_create` | regenerate core (all systems) + every add-on reference + `configuration.md` | 0, 1 not writable or add-on not loadable |
| `test-mail` | `test_mail_send` | `alert.test_mail(round)` even if alert off ([faults-and-alerts.md](faults-and-alerts.md)) | 0 sent, 1 |
| `calibration --case NO [--dry]` | `calibration_launch` | AI proposes terms; valid ones → `write.term_add` under `supplement.read.<list>` | 0, 1 |
| `ai-agent [--show] [--config FILE]` | `ai_agent` | lists the connectors (`module_directory.connectors`), asks "Which AI agent fills the dossiers?" (Enter keeps `ai.connector`; name or number), on a change writes `ai.connector` and the recommended `ai.quota` (reason `vbkb ai-agent`), then the connector's `questions`; `--show` or no console: list and set agent only. The setup scripts call it with `--show`, before `ai-quota --show` | 0 done (or the return of `questions`), 1 nothing written, 2 call |
| `ai-quota [--show] [--config FILE]` | `command.run` of the chosen calculator (`quota_budget`, `quota_brake`) | warning, then asks and sets the calculator's numbers and the time window (`--show` or no console: only shows); see [quota-budget.md](quota-budget.md), [ai-connector-claude.md](ai-connector-claude.md) | 0 done, 1 nothing written, 2 call |
| `admin [--no-browser] [--port N] [--config FILE]` | `admin_launch` | the admin interface in the browser until it is closed ([admin-interface.md](admin-interface.md)); starts with an unusable config too and shows the reason | 0 closed, 1 no config, 2 call or port not usable |
| `docs` | `docs_store` | `tasks.docs.store(memory, mount_folders=…)` with the valid folders of `features.addon_paths` | 0, 1 |

`vbkb` / `vbkb -h`: `command_list` prints core commands, then a heading (`cli.list.addons`) with
commands of switched-on add-ons (config at the default location; unreadable → core only). An
unknown name is looked up in `Directory.commands` of the config named by `--config`/`--config=`
(`_config_from`) or the default; the add-on function receives the remaining args unchanged.
Not found → `cli.unknown_command` (+ `cli.addon_commands_unknown` if the config was unreadable), 2.

`_attempt` in the CLI is the only place that catches `RunImpossible` for non-flow commands. If
the config is missing at the default location, `rel_path_back` prints the way back
(`cli.config_missing.folder_there` / `cli.config_missing.folder_missing`).

### `vbkb docs` (`vbkb/tasks/docs.py`)

Copies `<repo>/docs` (`SOURCE`) whole to `<memory>\Knowledge-Base-Docs` (`FOLDER`): copytree to
`<FOLDER>.<pid>.new`, rename existing to `<FOLDER>.<pid>.old`, rename new into place, delete old;
on rename failure the old state is restored. Missing source → `docs.missing`, missing memory →
`docs.memory_missing` (both `RunImpossible`). Only on command (setup, package update), never at
start.

The docs of hung-in modules go along: every package (folder with `__init__.py`) in the further
add-on folders that has a subfolder `docs` is copied to `addons/<name>/` (`ADDONS`) inside the
new copy, before the rename, so the exchange happens wholly or not at all
(`module_directory.addon_docs`). This does not depend on `features.addons`, no module is loaded,
and with the same name in two folders the first of `features.addon_paths` wins.

## Files touched

| File | Written by |
|---|---|
| `<config>` (`config.json`) | `write._write` (atomic) |
| `<config>.bak` | `write._keep`, before each change |
| `_Config_backups/…` beside the config folder | `backup.create`, `backup.comment_write` (admin interface) |
| `config_changes.log` (next to config) | `write._log`, appended |
| secrets file (`machine.secrets_file`) | `secret_store.set_value` only |
| `config_reference*.json`, `docs/configuration.md` | `vbkb config-reference` |
| `<memory>\Knowledge-Base-Docs\` | `vbkb docs` |
| `<memory>\_Customization.md` | `tasks.web_output.customization_write` |
| `<work_dir>\structure\Structure_<date>.json` or `--report FILE` | `storage.structure_folder`, on `vbkb structure` |
| `<log_folder>\permissions\Permissions_<date>.md` | `storage.permissions_folder`, on `vbkb permissions` |

## Failure behavior

- Config missing/broken/invalid value → `RunImpossible`; the start or round is impossible, the
  flow reports it (`run.impossible_text`). No partial config.
- Unknown keys → warnings only (log per round, `vbkb check`).
- Add-on broken → that add-on (and its dependents) off for this round, FAULT finding in `vbkb check`;
  core and other add-ons run.
- Connector broken → AI off, FAULT finding; rest runs.
- Add-on/connector `check` raising or returning non-findings → `check.addon_not_possible` /
  `check.connector_not_possible` fault; other checks continue.
- Add-on bugs in key definitions surface as `ValueError` inside `registry.entries` and are
  converted to drop-outs by the directory, never as config errors.

## Where to change what

| Task | Do this |
|---|---|
| Add a core setting | entry in `registry._ENTRIES` (helper with limits); `config.<key>` in `TEXTS` of **every** file in `vbkb/render/wording/`; its place in `cli/admin/pages.py` and `admin.label.<key>` in the same files; if contextual validation needed, `self_check.py`; run `vbkb config-reference` (shipped references must match) |
| Language-dependent default | `_by_language(Type.X)` in registry + `DEFAULTS["<key>"]` in every core language file |
| New object-list part | `registry._PARTS["<part>"]`, `_objects("<part>", [])`, explanations `config.part.<part>.<field>`, names `admin.label.<key>.<field>` |
| New dossier template | file `vbkb/config/templates/<language>/<name>.json` (see "Dossier templates") |
| New add-on | `vbkb/addons/<name>/__init__.py` with the fixed names; `texts/<code>.py` per core language (`TEXTS`, optional `DEFAULTS`); `wording.py` with `CATALOG = catalog.Catalog.of_package(...)`; keys under `<name>.*`; page in the admin interface: [admin-interface.md](admin-interface.md#a-page-of-an-add-on); run `vbkb config-reference`; switch on via `vbkb set features.addons '["<name>"]' --reason "…"` |
| New add-on CLI command | `COMMANDS = {"<cmd>": (function, "<addon>.cli.<cmd_underscored>.help")}` + key in every language file of the add-on |
| New core CLI command | function in `vbkb/cli/__init__.py`, entry in `COMMANDS`, name in `module_directory.CORE_COMMAND`, `cli.<cmd>.help` in every core language file |
| New AI provider | `vbkb/addons/ai_<name>/` with `CONNECTOR` (contract in [ai-connector-claude.md](ai-connector-claude.md), example [ai-connector-opencode.md](ai-connector-opencode.md)); select via `vbkb ai-agent` or `ai.connector` |
| New secret | read via `secret_store.value/required`, report via `secret_store.missing` in the owner's `check`; an add-on names it in `SECRETS`, the core in `secrets` of a section in `cli/admin/pages.py` |
| Config path / locations | `locations.config_default`, `settings.LOCATIONS`, `locations.compose` |

## Related docs

- [overview.md](overview.md) — overall flow
- [admin-interface.md](admin-interface.md) — `vbkb admin`
- [service.md](service.md) — rounds, tick, add-on daemons
- [ingest.md](ingest.md), [requests.md](requests.md)
- [ai-round.md](ai-round.md), [ai-connector-opencode.md](ai-connector-opencode.md),
  [ai-connector-claude.md](ai-connector-claude.md), [quota-budget.md](quota-budget.md)
- [reconcile.md](reconcile.md) — overall check in the nightly run
- [rendering.md](rendering.md) — `page_shape`, `dossier.*` settings
- [faults-and-alerts.md](faults-and-alerts.md) — `features.alert.*`, test mail
- [data-and-storage.md](data-and-storage.md) — ledger tables `addon_<name>`
- [questions-on-the-road.md](questions-on-the-road.md) — `questions`, `mail`, `telegram`, `mobile_upload`
