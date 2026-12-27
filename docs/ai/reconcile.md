# Night reconciliation and overall check

## Purpose

Three related checks, all of which only report:

| Check | What it answers | Code |
|---|---|---|
| Night reconciliation (`vbkb reconcile`) | Do the folders on the file-store volumes and the dossiers in the memory still match? Plus everything `vbkb check` reports. Writes a Markdown report and the start-page file `_reconcile.js`. | `vbkb/flows/reconcile.py`, `vbkb/rules/reconcile_rule.py`, `vbkb/render/reconcile_report.py` |
| Overall check (`vbkb check`) | Is this machine's config consistent and is everything it names present and working (programs, OCR languages, locations, exclusions, add-ons, AI connector)? | `vbkb/tasks/overall_check.py`, `vbkb/config/self_check.py` |
| Start check | Are memory, work folder, log folder, ledger (and optionally the volumes) reachable/writable before a round reads anything? | `vbkb/tasks/start_check.py` |

The start check is also used by every round (service, ingest by hand, AI round); see [service.md](service.md), [ingest.md](ingest.md), [ai-round.md](ai-round.md).

## Entry points

| Entry | Function | Exit codes |
|---|---|---|
| `vbkb reconcile [--config FILE]` | `vbkb/cli/__init__.py::reconcile_launch` → `vbkb/flows/reconcile.py::running(config, load=ai_connector)` | 0 = `Outcome.FINISHED` (report written, even if parts were "not checked"); 1 = `IMPOSSIBLE` or `FAILED`; 2 = argument error |
| `vbkb check [FILE]` | `vbkb/cli/__init__.py::config_check` → `_check` → `vbkb/tasks/overall_check.py::check(config, ai_load=ai_connector)` (wrapped in `_attempt`, which turns `RunImpossible` into output via `run.impossible_text`). `vbkb set` runs the same `_check` after writing a value. | 0 = no findings (prints `cli.check.ok`); 1 = findings (one line each `<severity>: <text>`, then `cli.check.count`) or config impossible; 2 = argument error |
| Start check | `vbkb/tasks/start_check.py::check(location, volumes=True)` → tuple of lines; `require(...)` raises `start_check.Failed` (a `domain.RunImpossible`) | — |

Callers of the start check: `overall_check._locations` (lines become `Severity.FAULT`), `flows/run.py` (`require`), `flows/service.py` (`check`, result in `Round.start_check`), `flows/ai_round.py` (`check(..., volumes=False)`), `cli/__init__.py` (`require`).

### Process

`vbkb reconcile` is a separate OS process started by the OS scheduler, once a day:

- Windows (`vbkb_setup.ps1`): scheduled task `vbkb-reconcile`, daily at `-ReconcileAt` (default `04:30`), `MultipleInstances IgnoreNew`, no time limit, runs `vbkb.cmd reconcile`. Start log `_reconcile.log` in the log directory (passed as env `VBKB_LOG_FILE`). Unlike service and AI process it does **not** wait for the memory (`Wait-ForMemory` is skipped for `Reconcile`).
- Linux (`vbkb_setup.sh`): `vbkb-reconcile.service` + `vbkb-reconcile.timer`, `OnCalendar=*-*-* <RECONCILE_AT>` (default `04:30`), `Persistent=true`; log `_reconcile.log`.

The reconciliation takes **no lock**; the scheduler's "no second instance" is the only guard (module docstring of `flows/reconcile.py`). Once the settings are loaded it keeps the computer awake until it ends (`processes.awake_held`); if that fails, it logs a warning and runs without. An update run of the setup keeps the time of the present task unless a time is given.

## Main flow: night reconciliation

```mermaid
flowchart TD
    A["vbkb reconcile (cli.reconcile_launch)"] --> B["settings.start + module_directory.read + locations.compose"]
    B -- "RunImpossible" --> X1["Outcome.IMPOSSIBLE, exit 1"]
    B --> C["_Night.overall_check: overall_check.check(config)"]
    C --> D["_Night.alert: alert.run_round(process=RECONCILE)"]
    D --> E["_Night.server: list every volume once (folders, collection folders to case depth)"]
    E --> F["_Night.stock: manifests, dossiers, units, failures from ledger"]
    F --> G["reconcile_rule.check(stock, today) -> hits NL-xx"]
    G --> H["reconcile_report.previous(_reconcile.js of last night)"]
    H --> I["reconcile_report.carry_forward: since / new"]
    I --> J["web_folder.reconcile_write: Reconcile/Reconcile_YYYY-MM-DD.md, then _reconcile.js"]
    J --> K["web_folder.reconcile_keep(reconcile.report_keep)"]
    K --> L["Outcome.FINISHED, exit 0"]
    C -. "exception" .-> C2["one FAULT line in header, continue"]
    D -. "exception" .-> D2["logged, continue"]
    J -. "exception" .-> X2["Outcome.FAILED, exit 1"]
```

Steps (`vbkb/flows/reconcile.py`):

1. `running`: `settings.start(config)`, `module_directory.read(start, ai_load=load)` (config plus keys of chosen AI connector and enabled add-ons), `locations.compose(round_)`. `domain.RunImpossible` → `Result(outcome=IMPOSSIBLE)`, logged `"[Reconcile] does not start: …"`.
2. `_Night.running` records `begin` (no microseconds, local, no zone).
3. `_Night.overall_check`: calls `overall_check.check(self.round.start.config, ai_load=self.load)`. Each `CheckFinding` becomes a header line `reconcile.report.check` (de: `"{text} (vbkb check)"`) in `self.error`, and one log warning. If the check itself raises (including `RunImpossible`), one line `reconcile.report.overall_check` (de: `"Prüfung nicht möglich ({reason})"`) is added; the night continues.
4. `_Night.alert`: `alert.run_round(round_, connector=..., process=domain.Process.RECONCILE)` — connector check plus due fault mails, exactly as in a service round (see [faults-and-alerts.md](faults-and-alerts.md)). Errors are logged `"[Reconcile] Alert skipped: …"` and ignored. **Reconcile hits are never mailed.**
5. `_Night.server` (timed → `duration_server`):
   - Every `locations.Volume` is listed once via `_Night.lists` even if several sources share it.
   - `lists`: first level via `file_store.subfolder(volume.path)`; each folder marked `locked` if the name-rule checker (`name_rule.checker` over `storage.sources` exclusions and `storage.blocklist`) matches. For non-`only_text` sources, folders matching `name_rule.collection_folder` are descended `collect.depth` levels by `_List.beneath`. Locked folders are listed but not entered.
   - Unreadable volume → `_List.reason`; the source type goes to `not_check` (no hits for that type). Unreadable collection folder → entry in `unreadable` (header line `reconcile.report.unreadable`) and the type also goes to `not_check`.
   - Volumes of other types seen by the `only_text` source (folders without a case): locked folders are dropped, `rel_path` is prefixed `"<volume name> – "`. A second own volume of an `only_text` source is also prefixed.
   - `tally` (header "folders") counts only folders on volumes of the source's own type.
6. `_Night.stock` (timed → `duration_dossiers`), builds `reconcile_rule.Stock`:
   - `manifests`: `manifest.stock(work_dir)`; `OSError` → every source without `dossier_folder` goes to `not_check` (`reconcile.report.manifests`).
   - `dossiers`: per distinct `source.dossier_folder` (skipped if type already in `not_check`), `dossier_key.dossiers_of_type`. `OSError` → type in `not_check` (`reconcile.report.dossier_folder`).
   - `dossier`: key state from `dossier_key`; `NOT_OPENED` → header line for `IDENTIFIER_KEY` (`NL-09`), no hit. Present key → `dossier_parts.state_read` (fields `num`, `folder_path`, `excluded`, `folder_delete`); failure → line for `IDENTIFIER_STATE` (`NL-04`, `NL-05`) and the dossier counts as `NOT_OPENED`. Then `from_manifest`: series (`Row`) and packed files (`Archive`; `readable=False` if in `without_result` or its warning starts with one of `archives.not_readable_prefix()`: the current words of the language and the former ones, because a stored warning keeps its words until the file is read again); failure → line for `IDENTIFIER_MANIFEST` (`NL-13`, `NL-18`, `NL-19`). Header line key: `reconcile.report.failed`.
   - `units`: manifest entries whose `header.dossier is None` (free folders, i.e. units of the `only_text` source).
   - `failures`: `ledger.open_ledger(log_folder)`, `ledger.attempts(types=[AttemptType.CASE])`, `ledger.once_more_lines`, then `tally_rule.failures` → twice-failed cases. `domain.Environment` → `not_check["Logbuch"]` (`reconcile_report.LEDGER`), `failures=None`.
7. `reconcile_rule.check(stock, today=..., word_according_to=wording.text)` → sorted `Hit`s.
8. `_Night.write`: `web_folder.web_create(memory / dossier.web_folder)`; read previous `_reconcile.js` (`OSError` → everything new); `carry_forward`; one log warning per hit `"[Reconcile] <NL-xx> <type> <topic>"`; `web_folder.reconcile_write` (report first, then `_reconcile.js`, both atomic); `web_folder.reconcile_keep(web, reconcile.report_keep)` (`OSError` only logged). Result notice `reconcile.notice.finished` (de: `"Abgleich fertig: {hits} Treffer, davon {new} neu — {location}"`).

Any other exception in the night → `Outcome.FAILED`, notice `reconcile.notice.failed` (de: `"Abgleich gescheitert: {reason}"`).

### Read-only scope

Memory dossiers, work folder and manifests are never changed. Writes: `Reconcile/Reconcile_<date>.md`, `_reconcile.js`, deleting old reports, possibly creating the web folder. Side effects through reused code: `alert.run_round` writes mail/fault lines to the ledger and may send mail; the start check inside the overall check creates a missing work folder, opens (possibly creates) the ledger and writes/removes a probe file.

## Reconcile rules (`vbkb/rules/reconcile_rule.py`)

Pure function: everything passed in, including wording. Types in `stock.not_check` produce **no hits at all** ("never hits from an outage"). A failed-case check without a known type runs only if no type is in `not_check` (`all_check`).

Matching dossier → server folder (`_Check.slot_of_dossier`): folder at the dossier's `rel_path` (exact case) if it is a case; else the single case folder of the same type with the same `identifier` **and** equal number. Whether a listed folder is a case: `_verdict` via `name_rule.collection_folder` / `name_rule.classify` (first-level non-collection folder, or exactly `depth` below a collection folder; every folder of an `only_text` source is `FREE_FOLDER`). `from_itself` is false under collection folders with `starting_at_year`/`only_known` rules that ingest does not read by itself.

`CATALOG` (identifier → weight, sentence name; sentences `reconcile.sentence.<name>`, extras `reconcile.extra.*`, fix texts `reconcile.fix.<name>`). `NL-10`, `NL-14`, `NL-15`, `NL-16` are never assigned.

| Id | Weight | Name | Fires when | Method |
|---|---|---|---|---|
| NL-01 | important | `folder_without_dossier` | free case folder (not locked, no dossier) — skipped if a key-less dossier's name fits it, or if ingest does not read it by itself and no rename hint exists | `without_dossier` |
| NL-02 | important | `two_dossiers` | several dossiers on one folder path; or a loose dossier with the same number as an occupied folder; or several loose dossiers with the same dossier ID | `two_dossiers` |
| NL-03 | important | `dossier_without_folder` | non-excluded dossier with no folder; extra names a case-insensitive equal or same-number free folder (`large_small` / `renamed_to`) | `without_folder` |
| NL-04 | important | `remark_trotz_folder` | dossier with `excluded`/`folder_delete` date but the folder exists, unlocked | `with_folder` |
| NL-05 | important | `deviates` | number (key or state), folder path (key or state) or dossier name differ from the server folder | `with_folder`, `deviations` |
| NL-06 | important | `locked_with_content` | non-excluded dossier, or a unit with content, under a blocklisted/excluded path (also via identifier) | `locked_with_content`, `units` |
| NL-07 | important | `without_number` | folder whose verdict is `WITHOUT_NUMBER` | `server` |
| NL-08 | important | `number_multiple` | several unlocked case folders of one type with the same number | `server` |
| NL-09 | important | `key_unreadable` | dossier key `MISSING` or `UNREADABLE` (not `NOT_OPENED`) | `without_key` |
| NL-11 | hint | `error_notice_without_folder` | twice-failed case in the ledger whose folder no longer exists | `failures` |
| NL-12 | important | `folder_time_impossible` | folder time before 1970-01-01 (`IMPOSSIBLE_BEFORE`) | `server` |
| NL-13 | hint | `row_without_text` | document series counted only (`without_text`) | `from_manifest` |
| NL-17 | hint | `two_bereiche` | same case/free-folder path present in several types | `server` |
| NL-18 | important | `archive_duplicate` | packed file with duplicate entry paths | `from_manifest` |
| NL-19 | important | `archive_unreadable` | packed file not readable at ingest | `from_manifest` |
| NL-20 | important | `free_folder_without_folder` | unit in memory without a shared server folder at its path (first missing prefix reported) | `units` |

Dedup: `notify` ignores repeats of `(identifier, type, topic, extra)`. Sort: important before hint, then identifier.

## Report and start-page file (`vbkb/render/reconcile_report.py`, `vbkb/storage/web_folder.py`)

Location: `<memory>/<dossier.web_folder>/` (default web folder `Web`).

| File | Content |
|---|---|
| `Reconcile/Reconcile_<YYYY-MM-DD>.md` | `report(header, entries)`: title `reconcile.report.title`, header bullet lines (begin, end, durations in s with locale decimal mark, folder count, dossier count, `nicht geprüft: …` or `—`, unreadable collection folders, error lines), then `## Wichtig` / `## Hinweise` (only with hits), one `### NL-xx · <n>` section each with `Beheben: <fix>` and a fenced `text` block (sentence line + data line `id | type | topic | extra | seit <date>`, `|` escaped), then `## Zusammenfassung`. German shown; actual text follows the configured language. A second run the same day replaces the report. |
| `_reconcile.js` | One line `window.VBKB_RECONCILE = {JSON};` with `header` (`begin`, `end`, `duration.server/dossiers`, `folder`, `dossiers`, `dossier_all`, `not_check`, `unreadable`, `error`, `everything`), `report` (relative link from `web_folder.reconcile_ref`), `findings` (`identifier`, `weight`, `sentence`, `type`, `topic`, `extra`, `since`, `new`). U+2028/2029 and lone surrogates escaped. |

`_reconcile.js` is the **only state** of the reconciliation. `previous` parses it (UTF-8, exact prefix and trailing `;`, all header fields, zone-less `begin`, valid findings) or returns `None` → everything new. `carry_forward`: a hit keeps the old `since` when identifier+type+topic+extra match, or when the extra changed but the topic had exactly one hit of that identifier in both nights; else `new=True`, `since=today`. Order: weight, identifier, most recent `since` first.

The start page (`vbkb/render/web_pages.py::start_page(night_run=NightRun(...))`, wired in `vbkb/tasks/web_output.py`) loads `_reconcile.js` and shows a "Night run" part under faults (filter buttons All / Operation / Night run; select important / hints / all and a "new since" date; a red outage line if `header.begin` is more than a day old); hits older than `reconcile.old_starting_at_days` are folded as old. The report link is shown only if it matches `Reconcile/Reconcile_YYYY-MM-DD.md`. See [rendering.md](rendering.md).

## Overall check (`vbkb/tasks/overall_check.py::check`)

```mermaid
flowchart TD
    A["load.load(config) + module_directory.directory (connector, quota calculator, add-ons)"] --> B["load.load(config, addons=...) -> round"]
    B --> C1["1 self_check.check (WARNING)"]
    C1 --> C2["2 _alert: required values + password in secrets file (WARNING)"]
    C2 --> C3["3 _programs, _languages (WARNING)"]
    C3 --> C4["4 _locations: incomplete paths (WARNING) else start_check (FAULT) + _excludes (WARNING)"]
    C4 --> C5["5 directory.findings: add-ons / connector not loadable"]
    C5 --> C6["6 _ai: connector.check(round) via _foreign (composed: connector + quota calculator)"]
    C6 --> C7["7 _addons: addon.check(round, secrets file) via _foreign"]
```

Findings are `domain.CheckFinding(text, severity)` in this fixed order:

1. `self_check.check(loaded, depth_extensions=reader.EXTENSION_FULL)` (`vbkb/config/self_check.py`), all `WARNING`: load warnings (unknown keys); required `machine.*` locations; `machine.work_dir`/`machine.log_folder` on a network path; per `storage.sources[i]`: `type`, `number_pattern` with group `(?P<number>…)`, `collection_folder[j].pattern`, `starting_at_year` needs `(?P<year>…)`; duplicate type / dossier folder / page; at most one `only_text` source, which needs `key_prefix`; `without_number: general` needs an `only_text` source; `machine.volumes` entries, missing volume per type, several volumes only for `only_text` and from the second one with `name`; `read.phases[i].abbreviation`, `dossier.list_columns[i].field`; `dossier.refill[i]`: `part` empty, or an entry without effect (a part that `dossier.page` does not have, `header` without `dossier.header_fields`); `features.deep_scan.extensions` without reader; `features.full_text.enabled` without deep scan; `features.quote_search.from/to`; `features.parties.template` and party fields (`page_shape.party_field_check`); `company.tag` format, and — only if `company.tag` is empty — a `{tag}` placeholder in `ai.skill_initial_fill`/`ai.skill_refresh` (if `ai.connector` is set) or `features.parties.template` (if parties on); project-page shape errors (`page_shape.shape`).
2. `_alert` (only if alert enabled): `ALERT_REQUIRED` values, absolute secrets-file path (`secret_store.KEY`), password presence via `secret_store.missing` (never the value).
3. `_programs`: each configured program in `PROGRAMS` (`machine.tesseract`, `machine.pdftotext`, `machine.soffice`, `machine.tar`) found via `processes.program_find`. `_languages`: runs tesseract `--list-langs` (with `--tessdata-dir` from `machine.tessdata`, deadline `read.deadline_text_s`) and compares `read.ocr_language` (`+`-separated).
4. `_locations`: non-absolute paths (`check.path_incomplete`) for `settings.LOCATIONS`, `machine.exchange`, `machine.volumes[i].path`. Only if all present and absolute: `start_check.check(location)` lines as `FAULT`, then `_excludes`: each `exclude` entry of a source that matches no folder on any reachable volume of its type (`*` one name, `**` any depth, case-insensitive; unreadable volume → unknown, silent).
5. `directory.findings`: add-ons, connector and quota calculator (`ai.quota`, keys `check.quota_missing|unloadable|unfit`) that failed to load (module directory, see [config-and-addons.md](config-and-addons.md)).
6. `_ai`: `connector.check(round_)`; the connector is the composed one (`module_directory.compose`), so its `check` returns the messages of connector and quota calculator; severities as delivered.
7. `_addons`: each enabled add-on's `check(round_, secrets_file)`; disabled add-ons are not checked.

`_foreign` guards 6 and 7: an exception or a non-`CheckFinding` item yields one `FAULT` `check.connector_not_possible` / `check.addon_not_possible` (de: `"KI-Anschluss {name}: Prüfung nicht möglich ({reason})"`, `"Paket {name}: Prüfung nicht möglich ({reason})"`); other checks continue. Unreadable config → `RunImpossible` raised (CLI prints it, exit 1). Severity rule: "does not look as intended" = `WARNING`, "does not run now" = `FAULT`.

## Start check (`vbkb/tasks/start_check.py::check`)

Order and rules:

1. Memory (`start_check.memory`, de `Gedächtnis`): is a directory, then write probe.
2. Work folder (`Arbeitsordner`): created with `os.mkdir` if missing (parent is not created), then write probe.
3. Log folder (`Log-Ordner`): must exist, never created.
4. Ledger: `ledger.open_ledger(log_folder)`; `ledger.NotReadable` → line `"<Log-Ordner>: Logbuch nicht lesbar — <error>"`.
5. If `volumes=True`: each volume path once (normcase/abspath), named after the first type (`Laufwerk {type}`); not listable or empty (`leer`) → not reachable.

Line format: `"<What>: <nicht erreichbar|lässt sich nicht beschreiben> (<path>) — <system text>"`. Write probe: file `_vbkb_write_test_<pid>_<hex>` created with `O_EXCL`, content `TEST_CONTENT`, removed at once. The check itself writes nothing to log or ledger; the caller decides what a failure means. `Failed.lines` carries the lines; its message is `"Start check failed: …"`.

## Settings that steer it

| Key | Default | Effect |
|---|---|---|
| `reconcile.report_keep` | 14 (min 1) | number of `Reconcile_*.md` kept |
| `reconcile.old_starting_at_days` | 30 (min 0) | start page folds hits older than this |
| `dossier.web_folder` | `Web` | folder under memory for report and `_reconcile.js` |
| `storage.sources` | — | types, number patterns, collection folders, `only_text`, `exclude`, `dossier_folder` |
| `storage.blocklist` | — | locked folders (listed, not entered, NL-06) |
| `machine.volumes` | — | volumes listed by the reconciliation and the start check |
| `machine.memory`, `machine.work_dir`, `machine.log_folder` | — | locations for start check, manifests, ledger |
| alert keys, `ai.connector`, `ai.quota` (default `budget`), add-on enable list | — | used by step 3/4 of the night and items 2, 5–7 of the overall check (`check(config, *, ai_load, quota_load, programs)`; the night passes only `ai_load`) |

Setup-only: `-ReconcileAt` / `--reconcile-at` (time of day).

## Failure behavior (summary)

| Failure | Effect |
|---|---|
| Config/locations missing | `IMPOSSIBLE`, nothing written, exit 1 |
| Overall check raises | one header line, night continues |
| Alert raises | log only |
| Volume / collection folder / dossier folder / manifests unreadable | type in `not_check` (header line "nicht geprüft"), no hits for it |
| Ledger unreadable | `not_check["Logbuch"]`, NL-11 skipped |
| Single dossier part unreadable | header line `reconcile.report.failed` naming the affected NL ids; that check missing for that dossier only |
| Previous `_reconcile.js` unreadable/broken | all hits `new` |
| Web folder missing at write or other exception | `FAILED`, exit 1 |
| Deleting old reports fails | log only |

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/flows/reconcile.py` | orchestration, listing volumes, collecting dossiers/manifests/ledger, header lines, outcome |
| `vbkb/rules/reconcile_rule.py` | `CATALOG`, matching and all NL-xx conditions |
| `vbkb/render/reconcile_report.py` | report Markdown, `_reconcile.js` format, `previous`, `carry_forward` |
| `vbkb/storage/web_folder.py` | file names/paths, `reconcile_write`, `reconcile_keep` |
| `vbkb/render/wording/{de,en,en_gb,es}.py` | `reconcile.*`, `check.*`, `start_check.*`, `cli.check.*` texts |
| `vbkb/tasks/overall_check.py` | order and content of `vbkb check` |
| `vbkb/config/self_check.py` | config-consistency warnings |
| `vbkb/tasks/start_check.py` | location checks and write probe |
| `vbkb/cli/__init__.py` | `reconcile_launch`, `config_check`, `_check`, exit codes |
| `vbkb/config/registry.py` | `reconcile.*` defaults |
| `vbkb_setup.ps1`, `vbkb_setup.sh` | scheduling of the night run |

New check: add identifier to `_CATALOG`, emit via `_Check.notify`, add `reconcile.sentence.<name>` and `reconcile.fix.<name>` in every wording file.

## Related docs

- [overview.md](overview.md) — overall flow
- [service.md](service.md) — rounds that also use the start check and alert
- [faults-and-alerts.md](faults-and-alerts.md) — `alert.run_round`, faults in the ledger
- [config-and-addons.md](config-and-addons.md) — config loading, module directory, add-on `check`
- [data-and-storage.md](data-and-storage.md) — dossier key, state, manifests, ledger
- [rendering.md](rendering.md) — start page "Night run" part
- [ingest.md](ingest.md) — name rule, collection folders, failed cases
- [ai-connector-claude.md](ai-connector-claude.md) — connector `check`
