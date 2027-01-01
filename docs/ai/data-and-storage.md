# Data model and storage

Scope: the layer model of `vbkb`, the shared domain types and error classes (`vbkb/domain/__init__.py`), the ledger (`vbkb/storage/ledger.py`), the file store (`vbkb/storage/file_store.py`), the other storage modules in outline, the base layer (`vbkb/base/`: files, locks, logs, clock, checksum, long paths, catalog, OS switches) and the pure rules that decide what a case, a dossier, a document and a series are (`vbkb/rules/`).

Flows that use all this are described elsewhere: [ingest.md](ingest.md), [ai-round.md](ai-round.md), [requests.md](requests.md), [reconcile.md](reconcile.md), [service.md](service.md).

## 1. Layer model

Each package docstring states its layer. A layer may only import from lower layers (stated as "Uses layers …").

| Layer | Package | Role | Uses |
|---|---|---|---|
| 1 | `vbkb/base` | Technique without domain knowledge: files, locks, time, checksum, processes, text log | nothing from `vbkb` |
| 2 | `vbkb/domain` | Shared data types and the three error classes, no behavior | 1 (`base.catalog` only) |
| 3 | `vbkb/config` | Only place for defaults; at start only the three locations, everything else once per round | 1–2 |
| 4 | `vbkb/storage` | The only layer with file names; one module per file family / external connection | 1–3 |
| 5 | `vbkb/rules` | Pure functions, no I/O, deliver judgments | 1–3 |
| 6 | `vbkb/render` | Data → text, exactly one producer per page/sheet | 1–3, 5 |
| 7 | `vbkb/tasks` | Process one unit, always inside an attempt; know neither tick nor round order | 1–6 |
| 8 | `vbkb/flows` | Order, long locks, tick, budget; **only place that catches `RunImpossible`** | 1–7 |
| 9 | `vbkb/cli` | Entry `vbkb <command>` | 1–8 |
| 10 | `vbkb/addons` | Above the core; the core never imports from here | core |

```mermaid
flowchart TD
    CLI["9 cli"] --> FLOWS["8 flows"]
    FLOWS --> TASKS["7 tasks"]
    TASKS --> RENDER["6 render"]
    TASKS --> RULES["5 rules"]
    TASKS --> STORAGE["4 storage"]
    RENDER --> RULES
    RULES --> CONFIG["3 config"]
    STORAGE --> CONFIG
    CONFIG --> DOMAIN["2 domain"]
    DOMAIN --> BASE["1 base"]
    ADDONS["10 addons"] -.->|"extension point only"| FLOWS
```

Consequences for changes: a new file name belongs in a `storage` module; a new judgment (is X due, is Y a case) belongs in `rules` as a pure function taking values; OS-specific code belongs only in `base/files.py`, `base/long_rel_path.py`, `base/locks.py`, `base/processes.py`.

## 2. Error classes (`vbkb/domain/__init__.py`)

| Class | Base | Meaning | Counts as attempt? |
|---|---|---|---|
| `RunImpossible` | `BaseException` | The run cannot continue (file store, memory, disk, network, setup). Deliberately not `Exception`, so no `except Exception` per unit/by-product swallows it. Only `vbkb/flows/*` catch it (plus `_attempt` in `vbkb/cli/__init__.py` for commands without own flow). | — (run ends) |
| `Environment` | `Exception` | The unit failed because of the machine (locked, missing, network gone, program missing). | Never; unit comes up again |
| `UnitError` | `Exception` | The unit itself fails (broken file, unusable answer). | Yes; given up after `LIMIT = 2` (`vbkb/rules/tally_rule.py`) |
| `Timeout` | `UnitError` | Deadline exceeded. Counts like a unit error, never "not reachable" (would otherwise block forever). | Yes |

Storage-specific subclasses: `ledger.NotReadable(Environment)`, `file_store.NotWritable(Environment)`, `files.Unreadable(OSError)`, `dossier_key.Unreadable(files.Unreadable)`, `locks.Occupied(OSError)`. `file_store.TargetPresent` and `file_store.Forbidden` are plain `Exception` (caller errors).

Mapping to attempt results (`domain.Result`): `ok`, `error`, `timeout`, `environment`; empty = open or aborted.

## 3. Domain types (`vbkb/domain/__init__.py`)

All types are `dataclass(frozen=True, kw_only=True)` without slots (with slots, Python 3.12 raises `TypeError` instead of `AttributeError` on foreign attribute writes). Enumerations are `StrEnum`, so values go unchanged into the ledger and files.

Enumerations:

| Enum | Values |
|---|---|
| `Result` | `ok`, `error`, `timeout`, `environment` |
| `AttemptType` | `read`, `case`, `ai` |
| `AiStep` | `initial_fill`, `update`, `refill`, `key_facts`, `documents`, `findings`, `parties`, `calibration` |
| `Process` | `service`, `ai`, `reconcile`, `hand` |
| `Event` | `run_begin`, `run_finish`, `fault_detect`, `fault_change`, `fault_past`, `dossier_refill` (a refill order is through, see [ai-round.md](ai-round.md#refill-orders-vbkbtasksdossier_refillpy)) |
| `FaultTrigger` | `precheck`, `logout`, `halted`, `ai_from`, `quota`, `connector`, `round`, `encryption`, `mail`, `daemon` |
| `MailType` | `new`, `reminder`, `all_clear` |
| `Severity` | `hint`, `warning`, `fault` |
| `RequestType` | `deep_scan`, `hub` |
| `Weight` | `important`, `hint` |
| `AiCategory` | `request`, `maintenance`, `legacy` |
| `AiErrorType` | `environment` (does not count), `job` (counts), `quota` (does not count, round waits); `environment` and `quota` count when the same unit ends at them again after an answered hello and no other AI session ran beside it |

Data types, grouped:

- Case and files: `Case(type, number, folder_name, folder_path)` — a file store folder read as a whole; `number` is `None` for a folder without number; `folder_name` is the path below the root of its type. `ManifestEntry` — one file or content of a container in the manifest (rel_path, name, extension, date, size, checksum, kind, plus optional phase_hint, text_source, with_text, truncated, warning, remark, series, archive, subject, sender, date_mail, attachments). `Attachment(name, checksum)` — mail attachment as the mail names it; with `features.archives.enabled` its content is read as a file of its own (`read_pipeline.is_container`).
- Attempt units: `AttemptFile(rel_path, checksum)` for `read`; `AttemptCase(folder_name, state)` for `case`; `AttemptAi(step, inputs)` for `ai`; `AttemptAddon(values)` for add-on types.
- Ledger lines: `Attempt(id, type, dossier_id, run, beginning, unit, end, result, reason)`, `OnceMore(id, dossier_id, time, who, request)`, `SystemEvent(id, time, process, event, trigger, run, run_type, text)`, `Fault(trigger, since, text)` (computed, not stored), `Finding(identifier, weight, type, topic, extra, since)` (`NL-xx` messages of the night reconcile, see [reconcile.md](reconcile.md)).
- Requests: `Request(file, type, case, computer, time, workplace, previous_receipt)`; see [requests.md](requests.md).
- Extension point: `AddonType`, `AddonTable`, `AddonLine`, `AddonSettings` (also `also_allowed`, `by_system`, `language_defaults`, `hidden`, `private`), `Daemon`; see [config-and-addons.md](config-and-addons.md). `AdminPage`, `AdminSection`, `AdminField` — layout of a page of the admin interface; see [admin-interface.md](admin-interface.md).
- AI contract: `AiConnector` (`launch`, optional `check`; optional `admin_page`; its `may_launch`/`display`/`levels`/`refusal`/`agents` are filled only by the module directory from the quota calculator), `QuotaCalculator` (`may_launch(settings, category, size, task_type)`, `record`, `display`, optional `levels`, `refusal`, `check`, `commands`, `admin_page`, `agents`; chosen via `ai.quota`), `QuotaLevel` (a level as a number for the admin interface: `label`, `percent`, `legacy_mark`, `until`), `AiRelease`, `AiJob` (`task_type`, `text`, `dossier_id`, `category`, `size_kb`), `AiAnswer` (besides `text` or `error_type`/`reason`: `limits`, `model`, `sent_kb`, `cost`, `calculated_cost`), `AiLimit` (limit as reported by the connector: `name`, `used`, `reset`, `rejected`, `length`), `CheckFinding`; see [ai-round.md](ai-round.md) (`agents`: [Several agents side by side](ai-round.md#several-agents-side-by-side)) and [ai-connector-claude.md](ai-connector-claude.md).

## 4. Where data lives

Three locations come from the config at start (`config/settings.py`, `LOCATIONS = ("machine.memory", "machine.work_dir", "machine.log_folder")`); see [config-and-addons.md](config-and-addons.md). The file store (volumes per `storage.sources` type) is read-only except for mobile upload. The memory may lie on a volume, next to the documents; reading in leaves it out (`storage/own_folders.py`). A volume must not be the memory or lie in it: both setup scripts refuse that and `vbkb check` warns (`check.volume_in_memory`). The log folder never lies on a volume; work and log folder stay on the scan computer.

| Location | Contents | Owner module(s) |
|---|---|---|
| file store (volumes) | the company's case folders, read-only | `storage/file_store.py` |
| `<log_folder>/ledger.sqlite` | ledger (SQLite) | `storage/ledger.py` |
| `<log_folder>/_service.log`, `_ai.log`, `_<daemon>.log` | text logs | `base/log.py`, names in `flows/service.py`, `flows/ai_round.py`, `flows/tick.py` |
| `<work_dir>/manifests/<dossier ID>.jsonl` | case manifest | `storage/manifest.py` |
| `<work_dir>/texts/<checksum>.json` | text cache: one entry per content with the whole text that was read, never an error; an entry that does not match the format counts as missing | `storage/text_cache.py` |
| `<work_dir>/structure/Structure_<YYYY-MM-DD>[_<n>].json` (or the path the call names) | full report of the structure test, with names of folders and files; never overwritten ([reconcile.md](reconcile.md#structure-test)) | `storage/structure_folder.py` |
| `<log_folder>/permissions/Permissions_<YYYY-MM-DD>[_<n>].md` | full report of the permissions check, with names of folders and accounts, in the log folder of the first config named; never overwritten ([reconcile.md](reconcile.md#permissions-check)) | `storage/permissions_folder.py` |
| `<work_dir>/running/ai/<n>.lock` | running AI sessions | `storage/ai_ledger.py` |
| `<work_dir>/running/session/<dossier ID>/` | AI working copy with `core_texts/<number>.txt` | `storage/working_copy.py` |
| `<work_dir>/running/notices.lock` | short lock of the notice folder | `storage/notice_folder.py` |
| `<memory>/<dossier folder>/<dossier>/_Parts/` | `key.json`, `state.json`, one `<name>.json` per part of the page (among them `header.json`, `parties_list.json`), `findings.json` (the list of contradictions and unclear places, `rules/findings.py`), text blocks (`inventory.md`, `edit.md`, `errors.md`), `.lock` | `storage/dossier_key.py`, `storage/dossier_parts.py` |
| `<memory>/.../<dossier>/_Project.md`, `_Project.html`, `_Document_Index.md`, `_Parties.md` | generated sheets | `storage/dossier_sheets.py` (content: [rendering.md](rendering.md)) |
| `<memory>/.../<dossier>/<sub>/Analysis_<file>.md` | full-text sheets of every case read ([ingest.md](ingest.md#full-text-sheets)) | `storage/analyses.py` |
| `<memory>/.../<dossier>/_Notes.md`, `_Parts/further.md`, `_Folder.md` | human-written; read only, templates created exclusively; a correction line is `- YYYY-MM-DD HH:MM <login>: <text>`, the time also with a dot as in 14.05 (Finnish Windows), read as a colon. A text beginning with `[<id>]`, `[<id>-]` or `[<id>?]` (6 hex, at least one letter) is about the finding with this id: it applies, it is none, or it is open again (`rules/findings.py`, see [ai-round.md](ai-round.md)) | `storage/human_task.py` |
| inbox (`machine.exchange` or `<memory>/<INBOX>`) | requests `<case>.json`, `hub/<case>.json`; findings of the workstations `findings/<dossier ID>_<6 hex>.json`; `_done/` beside each of them; `_pulse.json`. A request or findings file is moved to `_done/` once dealt with; the findings files of an excluded dossier are deleted | `storage/inbox.py`, `storage/pulse.py` |
| notice folder `<inbox>/_notices/<MACHINE>_<USER>/anf-<type>-<case>.json` (`notice_folder.default(inbox)`; type = `deep_scan`/`hub`) | notices per workstation; add-ons write only `<prefix>-<rest>.json` there (`addon_*` functions), foreign files are never touched | `storage/notice_folder.py` |
| web folder (`dossier.web_folder`, default `Web`) | `index.html`, lists, `General.html`, `Activity.html`, `AI-Quota.html`, `_state.js` (variable `VBKB_STATE`), `_reconcile.js`, `Reconcile/Reconcile_<YYYY-MM-DD>.md` | `storage/web_folder.py` |
| memory top | `_Dossier_Structure.json`, `_Customization.md` (content: `tasks/web_output.customization`), `_Folder_Directory.txt` | `storage/web_folder.py` |
| `<memory>/Knowledge-Base-Docs/` | copy of `docs/`, add-on module docs under `addons/<package>/`, written by `vbkb docs` | `tasks/docs.py` |

Outside the table: `config/backup.py` keeps the backups of the settings in a folder `…_backups` beside the config folder ([admin-interface.md](admin-interface.md)); `storage/mail_dispatch.py` sends SMTP mail (encryption `ssl` or `starttls`, always a verified certificate; password only via `config/secret_store`; failure = `NotSend`; also `answer_send` for replies, `login_check`); `storage/ai_cache.py` owns the ledger tables `keyword`/`fact`.

Dossier ID: 12 lowercase hex chars (`dossier_key.DOSSIER_ID`, `new_dossier_id()`), assigned once, never changed. A broken key is `Unreadable`, never "missing" (else the folder would get a new ID).

### Moving the scan machine

The three locations are named in the config file (`machine.memory`, `machine.work_dir`, `machine.log_folder`); the secrets file lies where `machine.secrets_file` says. **The log folder has to move along**: the ledger in it is the only place for what the AI read from each document. Nothing in the program moves a location or notices that one is new.

| Location | On a move | If it is lost |
|---|---|---|
| memory | stays or moves along | the dossiers are gone, with the notes people wrote |
| log folder | **move along** | see below |
| work folder | worth moving along | created anew by the start check if only it is missing. Every case is read again (`manifest_missing`), and every text is taken from the files again (the text cache is gone). The dossiers are found by their keys, and what the AI read stays valid, because it lies in the ledger by checksum. The state of the quota calculator starts anew, the reports of the structure test are gone. Open refill orders wait for the first manifest ([ai-round.md](ai-round.md#refill-orders-vbkbtasksdossier_refillpy)) |

- **Order.** Stop every process on the old machine first and do not start it again: the process locks lie in the local work folder (`running/`), so two machines do not see each other's. Then copy, enter the paths in the config on the new machine and run the setup there.
- **No message for an empty ledger.** If the log folder is missing, the start check reports it and no round runs. But the setup creates a missing log folder (`New-LogFolder`, `create_log_folder`), and in an existing folder `open_ledger` creates a missing `ledger.sqlite`. Whoever takes only config and memory along therefore goes on with an empty ledger.

What an empty ledger means, with the dossiers still there:

- Keywords and facts (`keyword`, `fact`) are gone: the AI reads all documents of the prepared dossiers again, running cases as `maintenance`, resting ones as `legacy`. This costs quota. Key facts follow where the facts come out differently.
- No successful initial fill or update is known any more (`task_list._Ledger.text_session_since`): every dated correction in `_Notes.md` counts as open and makes the update due.
- Every entry still in `dossier.refill` that can be carried out counts as open again: its part is noted and written again in all finished dossiers.
- Failure counts, "once more" lines and open faults are forgotten: given-up files and steps get new attempts, a fault that persists is detected as new. The next quiet window begins with a sweep.
- Lines of add-on tables are gone. Free folders keep their dossier ID only through their manifest; without work folder and ledger they get a new one.

### Moving the file store

What the program holds about the place of a case: in the key and the manifest its type, its folder path below the volume root and the full path, in the key also the folder identifier of the server.

- **File and folder times.** A case is due again (`folder_change`) if its folder path below the root, its folder time, its set of files or the date or size of a file differ. A copy that does not keep the times makes every case due; what the AI read stays valid by checksum.
- **Folder identifiers.** A new server gives out new ones. A dossier is still found by type and folder path, and its key takes the new identifier in the next sweep, also if the case is unchanged (`dossier_assignment.identifier_catch_up`), or when the case is read. But if a folder's time differs from the manifest (or two manifests carry the same time) and its new identifier is one that the key of another dossier remembers, it gets a new, empty dossier; the notes stay in the old one (`key_rule.assign`, `tasks/dossier_assignment._other_folder`).
- **Blocklist.** An entry with an identifier no longer hits its folder by it, only by its `rel_path`; if the new server gives the same identifier to another folder of the type, that one is locked. Enter the new identifiers.
- **Free folders** are named after the volume (`name_rule.volume_label`: its configured name, else its folder name) on every volume but the first own one of their source; the entry of the loose files carries the label on the first one too. Another label gives them new names.

## 5. Ledger (`vbkb/storage/ledger.py`)

The only module with SQL. File `ledger.sqlite` in the log folder. Opened via `open_ledger(log_folder, *, addons=(), tables=())`; one connection per file per process (cache `_open`, key = normcased path), shared by threads under an `RLock`; `sqlite3.connect(timeout=WAIT_S=30.0, isolation_level=None, check_same_thread=False)`, `PRAGMA synchronous = FULL`. Writes run in `BEGIN IMMEDIATE … COMMIT`. Between processes SQLite orders writing.

Whoever only looks takes `open_read_only(log_folder, *, tables=(), incomplete=False, wait_s=None)` (the overview of the admin interface): a connection of its own with `mode=ro`, outside the cache, closed by the caller. It creates nothing; a missing or empty file and missing core tables are `NotReadable` (`incomplete=True` lets the last two pass, for whoever reads only `tables`). A registered add-on table that does not exist yet has no lines. All its queries together wait at most `READ_WAIT_S` = 2 s for locks.

### Log-and-actual principle

- Append-only. Every line in every table takes its `id` from the single table `sequence` (`_new_id`). "After" means higher `id`, not the clock (callers pass `to=<id>` to read only newer lines). Exception: where AI sessions overlap, the `id` (given at the beginning) says nothing about the end, so circuit breaker 2 and the test for a session running beside an attempt go by the times (`circuit_breakers._sequence`, `ai_session._beside`).
- The only update: `attempt_finish` sets `end`, `result`, `reason` exactly once (`WHERE end IS NULL`); returns `False` if already set.
- An attempt is written **before** the work (`attempt_begin`), so a crash leaves an open attempt; `rules/tally_rule.py` reads that as unsuccessful (unless a fault was detected after it).
- Actual state is always recomputed from the log by pure rules: failure counts (`rules/tally_rule.py`, no stored counter), open faults (`rules/fault_state.py` from `fault_event()`), last sweep (`rules/time_rule.last_sweep`), last run per type (`last_runs`). For `keyword`/`fact` the last line per checksum counts.

### Tables

| Table | Columns | Written by |
|---|---|---|
| `sequence` | `id` | every insert |
| `attempt` | `id, type, dossier_id, run, beginning, end, result, reason` | `attempt_begin`, `attempt_finish` |
| `attempt_file` | `attempt_id, rel_path, checksum` | unit of `read` |
| `attempt_case` | `attempt_id, folder_name, state` | unit of `case` |
| `attempt_ai` | `attempt_id, step, inputs` | unit of `ai` |
| `once_more` | `id, dossier_id, time, who, request` | `once_more_enter` (who = machine name or `by hand`) |
| `system` | `id, time, process, event, trigger, run, run_type, text` | `event_enter` |
| `keyword` | `id, checksum, keywords, without, model, date` | `keyword_enter` (owner `storage/ai_cache.py`) |
| `fact` | `id, checksum, facts, job, full, total_look_up, model, date` | `fact_enter` (owner `storage/ai_cache.py`); `full` is always yes and never read |
| `mail` | `id, time, trigger, mail_type, result, error` | `mail_enter` (alert dispatches) |
| `addon_<type>` | `attempt_id, <field> …` (TEXT NOT NULL) | add-on attempt types |
| `addon_<name>` | `id, <column> …` (TEXT, nullable) | add-on tables without attempt |

Indexes: `attempt_dossier`, `attempt_file_checksum`, `once_more_dossier`, `keyword_checksum`, `fact_checksum`. Booleans are stored as `"yes"`/`"no"`; mail result as `"send"`/`"failed"`. Times as `clock.time_fact` text `%Y-%m-%dT%H:%M:%S` (local, no zone, seconds).

Validation in `event_enter`: run events (`run_begin`, `run_finish`) need `run` and no trigger; `dossier_refill` needs `text` (the order as JSON `[part, mark]`) and no trigger; fault events need a trigger. `mail_enter`: sent ⇒ no error; failed ⇒ non-empty error. `attempt_begin`: unit class must match the type; `dossier_id` required, except for an add-on type with `with_dossier=False`, where it must be `None`; `run` required. Add-on writing without attempt: `addon_line_enter` (table of `domain.AddonTable`), read by `addon_lines`/`last_addon_line`. `close(book)` drops the cached connection.

### Structure check and add-ons

On every open, `_structure_establish` compares each existing table's `PRAGMA table_info` against the expected structure (built once in an in-memory DB, `_expected_value_structure`, cached) and creates missing tables and indexes. Mismatch, non-database file, or unopenable file → `NotReadable` (an `Environment`); nothing is changed. Add-on registrations are validated before opening (`_addon_type_check`, `_addon_table_check`: names `[a-z][a-z0-9_]*`, type name not a core type name, at least one field, no field `attempt_id` (table: no column `id`), no duplicates, a type and a table never share a name); a re-registration with a different description is `ValueError`, and a failed check restores the previous registrations (`_login_and_check`). Lines of unregistered (switched-off) add-ons stay in the file and are skipped on read.

Read functions: `attempts(dossier_id=, types=, to=, checksums=)` (`tasks/attempt.tallies` asks for the `read` attempts by checksum, over all dossiers), `once_more_lines`, `keyword_lines`, `fact_lines`, `mails`, `events`, `fault_event`, `last_runs`, `last_reading(count)` (for suspicion of encryption, see [faults-and-alerts.md](faults-and-alerts.md)), `addon_lines`, `last_addon_line`.

```mermaid
sequenceDiagram
    participant T as "task (layer 7)"
    participant L as "ledger.py"
    participant DB as "ledger.sqlite"
    participant R as "rules/tally_rule.py"
    T->>L: attempt_begin(kind, dossier_id, run, unit)
    L->>DB: "INSERT sequence, INSERT attempt (end NULL), INSERT attempt_<unit>"
    Note over T: work on the unit
    alt success or unit error
        T->>L: attempt_finish(id, ok / error / timeout, reason)
    else machine problem
        T->>L: attempt_finish(id, environment, reason)
    else crash
        Note over DB: attempt stays open
    end
    T->>L: attempts(dossier_id or checksums) + once_more_lines + fault_event
    L-->>R: lines
    R-->>T: "unsuccessful count, give up at LIMIT = 2"
```

## 6. File store (`vbkb/storage/file_store.py`)

The only module that touches the company's file store. Read-only except `store` and `remove`, which exist only for mobile upload ([questions-on-the-road.md](questions-on-the-road.md)).

- `subfolder(path)` → `Folder(name, path, time, identifier)` sorted (casefold, then exact). `identifier` = `st_ino` as text, `None` if 0; used by the key rule to follow renamed/moved folders.
- `folder(path)` → one `Folder`, without asking the folder above; `loose_files(path, ignore=)` → only the files directly in it.
- `file_list(case, *, ignore=(), excluded=None)` → `FileList(folder_time, folder, files)`. Skips Office lock files (`OFFICE_LOCK_FILE = "~$"` prefix), names in `ignore` (case and Unicode form irrelevant; fed from `read.ignore_file_names`, default `thumbs.db`), symlinks (never followed), and subfolders for which the `excluded` checker (`name_rule.Checker`) says yes. `folder_time` is read before the listing.
- `names(path, *, ignore=(), excluded=None)` → an iterator of `NamesOf(rel_path, folder, files, excluded, reason)`, names only, one listing per folder. An excluded folder is named but not entered; an unreadable one comes with `reason` and the walk goes on (only `path` itself raises `Environment`); a junction comes with `reason = JUNCTION` and is not entered.
- `file_under(volume, path)`, `folder_under(volume, path)`: containment check after `realpath`; `None`/`False` for missing, outside, or a name the FS rejects (`EINVAL`, except Windows network errors 59, 64, 121 which are `Environment`).
- `folders_to(volumes, path)` → `Above(volume, path, identifier, denied)`: the folders between a file and the deepest of the volumes that contains it, for the checker of reading in; for the path as written, with its folder resolved and fully resolved, in this order, so that whoever stops at a hit of the first two has not touched the file. A volume is recognized by path or by identity in the file system. A missing or refused folder is no error (`denied` = refused); an unreachable volume is `Environment`.
- `ignored(path, ignore)`: whether `file_list` with the same `ignore` would skip this file name (also after resolving links). Both are for sending originals ([questions-on-the-road.md](questions-on-the-road.md#sending-originals)).
- `open_file`, `content_read`, `checksum_read`.
- `store(source, target, *, root)`: write `<name>.part` exclusively, compare SHA-256 with source, rename. Never overwrites (`TargetPresent`), never outside root (`Forbidden`), failure → `NotWritable` without leftovers.
- `remove(path, to, *, root)`: copy out exclusively, compare checksum, unlink original.

Rule: unreachable/unreadable raises `domain.Environment` — never a shorter or empty list, so nothing disappears silently. Times are local, truncated to the second (`_time`, also handles pre-1970 on Windows). The callers decide what is a case; this module knows no naming rule.

`storage/own_folders.py` gives the locks of a volume: `blocklist(round_, type, root)` = `storage.blocklist` plus the program's own folders on this volume, `own(…)` only the latter. Whoever asks `name_rule.checker` takes the locks from here. Per volume, not per round: the checker compares by type only, so one list for all volumes would also lock a folder of the same name on another volume. Under Linux `access_rights.path_by_mount` finds an own folder that is reached over another mount than the volume.

## 7. Base layer (`vbkb/base/`)

| Module | Responsibility |
|---|---|
| `files.py` | Three-valued reading: value / `None` (missing, only if the nearest existing ancestor is a folder) / `OSError` (`Unreadable`). `read_bytes`, `read_text` (UTF-8, BOM allowed), `read_human_text` (UTF-8, UTF-16 BOM, else cp1252; normalizes line endings), `read_json` (broken JSON or bare `null` = unreadable). Windows refuses a plain `open` while another thread or process is putting the file in its place (`os.replace`); on `PermissionError` `read_bytes` opens once more, sharing deletion, without waiting – a really locked file still fails at once. Atomic writing `write_bytes`/`write_text`/`write_json` via `<name>.<pid>.tmp` + `fsync` + replace, retried `REPLACE_ATTEMPTS = 10` × `REPLACE_PAUSE_S = 0.2` on `PermissionError`. JSON: 2-space indent, `ensure_ascii=False`, trailing newline. `create` (exclusive), `folder_create` (whole folder or nothing). Never creates parent folders. |
| `locks.py` | OS file locks. Long: `take`, `release`, `held`, `occupied`, `holder` (no waiting). Short: `short(path, deadline_s=SHORT_DEADLINE_S=10.0)`, re-entrant per thread, then `Occupied`. Content `<pid> <time>` is diagnosis only; a leftover file means nothing. |
| `log.py` | Text logs and rotation (section 8); `by_product` context manager. |
| `clock.py` | `now()` (local, no zone), `monotonic()` (= `perf_counter`, because Windows `monotonic` ticks in 15.6 ms), `sleep`, `sleep_until` (pause to a wall-clock deadline in short steps, so a sleep of the machine does not stretch it), `time_fact`/`time_fact_read` (format `%Y-%m-%dT%H:%M:%S`, strict). All callers go through the module so tests can set the clock. |
| `checksum.py` | SHA-256, 64 lowercase hex; `from_bytes`, `from_stream`, `from_file`. Content identity everywhere (text cache, AI cache, attempts, duplicates). |
| `long_rel_path.py` | Windows long-path prefix `\\?\` / `\\?\UNC\`; `long()`, `long_if_necessary()` (only from `LIMIT = 240` chars). Separate small module so `storage/file_store.py` can use it without importing `base/files.py`. |
| `rel_path_text.py` | Pure text rules for paths and names, same on every OS: recognition of Windows/POSIX paths in foreign text (`volume`, `network_path`, `absolute`, `beneath`, `with_slash`); names every OS can carry (`file_name`, `own_name`, `NAME_MAX_BYTES = 230`, `FORBIDDEN_IN_FILE_NAMES`); comparison regardless of case and Unicode form (`normal`, `comparable`, `comparable_words`); `ARCHIVE_SEPARATOR = " › "` between a container and its content. |
| `text_form.py` | Forms of a text for comparing: `normal` (lowercase, umlauts resolved, only letters and digits), `words` (the same, words kept apart), `amount_normal` (amount as a number with two decimals). Stored fingerprints depend on the exact results: a change makes the AI work on every dossier again. |
| `variables.py` | `%NAME%` expansion in config texts (`$NAME` never). |
| `processes.py` | Foreign programs with deadline over the whole process tree, detached start, keep-awake (`awake_held`), whether waking is set up (`wake_set_up`) and whether the machine is also held in the pauses of continuous operation (`held_in_continuous_operation`); see [service.md](service.md). |
| `access_rights.py` | Who may open a folder, read only: `rights` (Windows access list, `getcifsacl` on a share under Linux, else the mode), `may_write`, `obstacle` (why there is no answer), `closed_above`, `covered`; also the path of a folder below another one over different mounts (`path_by_mount`, Linux); see [reconcile.md](reconcile.md#permissions-check). |
| `catalog.py` | Display-text catalogs: one language file `<code>.py` with `TEXTS` per language in a package; installation languages = core language files in `vbkb.render.wording` (`CORE`: `de`, `en`, `en_gb`, `es`; code = `xx` or `xx_yy`); `use(language)` is the only state, default `en`; `Catalog` (`of_package`, `text`, `keys`, `has`) per part (core, each add-on, connector, calculator); missing key = `KeyError`, no fallback. |

### OS-specific parts behind `WINDOWS`

`WINDOWS = os.name == "nt"` is defined in `base/files.py`, `base/long_rel_path.py`, `base/processes.py`, `base/access_rights.py` (plus `_WINDOWS` in `base/locks.py`). Nothing outside `base` branches on the OS.

| Where | Windows | Other (Linux) |
|---|---|---|
| `long_rel_path.long` / `files.long` | prefix `\\?\` (long paths without the registry setting) | path unchanged |
| `files.program_suitable` | ≤ `PROGRAM_REL_PATH_MAX = 259` chars and encodable as `mbcs` | always true |
| `files._replace(permission_keep=True)` | `ReplaceFileW` via `ctypes` (keeps ACL) | copy mode bits (`_mode_take_over`), then `os.replace` |
| `files.create` | `os.rename` (fails if target exists) | `os.link` |
| `locks` byte lock | `msvcrt.locking` of one byte at `LOCK_PLACE = 2**30`; probe by reading that byte | `fcntl.flock`; probe by lock+unlock on a fresh handle |
| `processes` | job object (`KILL_ON_JOB_CLOSE`), `CREATE_NEW_PROCESS_GROUP`, `CREATE_NO_WINDOW`, `SetThreadExecutionState` for awake; `wake_set_up` always true | own session, signals; trees still running when the process ends are killed at exit (not after SIGTERM or SIGKILL); idle lock by `systemd-inhibit` for awake; `wake_set_up` = any `vbkb-wake*.timer` in `~/.config/systemd/user` |
| `access_rights` | access lists via `ctypes`, identities are SIDs, names looked up | share: `getcifsacl`, only SIDs; local: mode, owner and group, an extended list is not evaluated |
| `processes.DEFAULTS_BY_SYSTEM` | `tar` = `%SYSTEMROOT%\System32\tar.exe`, `soffice` = `""` | `bsdtar`, `soffice` |
| `file_store._name_invalid` | `winerror` 59, 64, 121 under `EINVAL` = network = `Environment` | — |

A hold of `awake_held` that cannot be taken or released is a warning on both systems, and the work goes on.

Text is always explicitly UTF-8 (`backslashreplace` for lone surrogates from Windows paths). File-name case is never assumed equal except where documented (normcase for lock keys and containment; `casefold` or `rel_path_text.comparable` in rules and in the ignore list of the file store).

## 8. Logs and rotation (`vbkb/base/log.py`)

- Line format: `FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"` → `YYYY-MM-DD HH:MM:SS,mmm <LEVEL> <origin>: <text>`. Levels `INFO`, `WARNING`, `ERROR`. Log lines are fixed English (`by_product(..., log_as=…)` when `what` is a translated display text). A line that only helps at the command line because it names a command carries `extra={log.COMMAND_LINE: True}`; the admin interface leaves it out.
- `setup(target=None, *, max_bytes=0, archive=None)`: only the `vbkb` logger gets the handler `_Lines`; without target to current stdout. A `_Quiet` null handler on root keeps foreign libraries off stderr.
- `LogFile`: opens the file only while appending (so it can be swapped). From `max_bytes` (0 = never) the file is renamed and gzip-packed into the archive folder as `<stem>_<YYYY-MM-DD_HHMMSS>[_2…]<suffix>.gz`; nothing is ever deleted. A failed swap writes one `WARNING` line "Log file swap failed (…); it keeps being written" and continues.
- `redirect(path)` / `from_environment()`: if `VBKB_LOG_FILE` is set (detached processes), `print` and stderr go into that file; the starter rotates it.
- `by_product(what, origin)`: a failing by-product (page, overview, heartbeat) logs `"<what> skipped (<reason>)"` as warning, is remembered (`failure_by_products()`, at most `BY_PRODUCT_AT_MOST = 200`) and the case continues. `BaseException` (incl. `RunImpossible`) passes through.

Settings: `machine.log_folder`, `machine.log_max_mb` (default 20, multiplied by `MB`), `machine.log_archive` (empty = the log folder). Log files: `_service.log` (`flows/service.py`), `_ai.log` (`flows/ai_round.py`), `_<daemon name>.log` (`flows/tick.py`; daemon logs get the line `Start` from the tick and `End` from `flows/daemon_run.py` (`END`)).

## 9. Rules that decide what a case, dossier, document and series is

All in `vbkb/rules/`, pure (values in, verdict out). Sources are the entries of `storage.sources` (fields `type`, `dossier_folder`, `page`, `icon`, `number_pattern`, `name_underscores`, `key_prefix`, `order`, `without_number` ∈ `omit`/`as_case`/`general`, `only_text`, `exclude`, `collection_folder[]` with `pattern`, `depth`, `only_known`, `starting_at_year`). Locks are `storage.blocklist` entries (`type`, `rel_path`, `identifier`).

```mermaid
flowchart TD
    A["folder on a volume (file_store.subfolder)"] --> B{"name_rule.Checker: blocklist or exclude hit?"}
    B -- yes --> X["skipped with everything below"]
    B -- no --> C{"name_rule.collection_folder matches?"}
    C -- yes --> D["descend depth levels; from_itself false before starting_at_year or with only_known"]
    D --> E
    C -- no --> E{"name_rule.classify"}
    E -- "only_text source" --> F["FREE_FOLDER (name_rule.unit)"]
    E -- "number_pattern hits" --> G["CASE: name_rule.split gives type, number, name"]
    E -- "no number" --> H{"without_number"}
    H -- as_case --> G
    H -- general --> F
    H -- omit --> W["WITHOUT_NUMBER: silent, named only by night reconcile"]
    G --> K["key_rule.distribute: KNOWN / REL_PATH / IDENTIFIER / NEW / OVERLOOKED"]
    K --> N["key_rule.dossier_name: bracket rule"]
    N --> Q["change.due: manifest missing, folder change, rating deviates, without result"]
    Q --> S["series_rule.proposal, read the files, series_rule.decide"]
    S --> T["document_rule: phase, core documents, own work, log, image, tally"]
```

### `name_rule.py` — what a folder is

- `split(folder_name, sources, kind=None)` → `Name(type, number, name)`, number and name in composed Unicode form (NFC). With a known type its `number_pattern` applies (type stays even without hit); otherwise the first source by `order` whose pattern hits; else type `unknown`. The pattern must have a named group `number`; optional group `name`, else the remainder after the match. `number = key_prefix + group("number")`. `name_underscores`: `___` → ` – `, `_` → space, whitespace collapsed. Example with the demo: the demo project folder `P-2026-014 <title>` splits into number `P-2026-014` and the title as display name if the pattern captures `P-\d{4}-\d{3}` as `number`.
- `classify` → `Verdict.CASE` / `FREE_FOLDER` / `WITHOUT_NUMBER`. `place(members, source)` → `(verdict or None, from_itself)`: what a listed folder at this depth is (collection folders and intermediate levels are nothing) and whether reading in reads it by itself.
- `Checker` (`checker(kind, root, sources, blocklist)`): exclusions per segment, case and Unicode form irrelevant, `*` = one folder name, `**` = any depth; locks hit by path prefix or by folder identifier (survives rename/move, not a copy). Passed to `file_store.file_list(excluded=…)`.
- Free folders: `unit` names one (`<path>` on the first own volume, else `<volume> – <path>`), `volume_label` names the volume, `same_label` finds volumes whose labels collide.
- `sort` (type rank, highest number first, numberless last), `find` (exact number, folder name or last segment; several hits possible), `without_duplicates` (casefold).

### `key_rule.py` — which dossier a folder belongs to

Order per folder in `assign`: `KNOWN` (manifest names this path and dossier lies under remembered name) → `REL_PATH` (key with same type and folder name, case exact; among several the one with the folder's identifier, else the one read last; never if the folder's identifier belongs to another dossier) → `IDENTIFIER` (no key on the path; exactly one key with same folder identifier **and** equal non-empty number recomputed via `name_rule.split`) → `NEW`. Where it stays ambiguous ⇒ `NEW`, never guess or merge. `distribute` enforces one folder per dossier: the known folder (else the first) keeps it, others are `OVERLOOKED` (next run); swap exception: if exactly one folder carries the remembered identifier and another identifier sits on the old path, the dossier follows the identifier and the old-path folder gets `NEW`. A new folder on the name of a renamed one gets `NEW` too (`_renamed_to`: exactly one other folder of the run or of `seen` on the same volume carries the remembered identifier).

Dossier name (bracket rule, `names`/`dossier_name`/`fits`): candidates `<name>`, `<name> (<parent folder or drive/share>)` (Windows-forbidden chars removed), `<name> (<dossier ID>)`, all in NFC; first one not occupied by another dossier (casefold). The name is a marker; dossiers are found by ID.

### `change.py` — is a case due

`due(...)` → `Reason`: `manifest_missing`, `folder_change` (path, folder time, file set, date or size differ; contents of packed files do not count), `rating_deviates` (imprint from `rating(value)`: `read.core_documents`, `features.archives.enabled`, all `read.*` list settings, checksum of the page shape, plus an overall checksum that also counts `read.series_enabled`, the version of the series rule and `read.ocr_pages`; the page shape is `dossier.page` together with `dossier.header_fields`, without header fields `dossier.page` alone), `without_result` (only in sweep: `only_in_sweep`). `compare` (new / gone / replaced by checksum), `duplicates` (same checksum at several places, attachments as `<mail> › <name>`).

### `series_rule.py` — mass data the AI leaves out

All files with a reader are read whole, also members of a series; a sample decides what is a series. `read.series_enabled` off: no series at all. Two steps around I/O: `proposal(files, SeriesRule)` groups files by `collection_folder(folder)` (date/number folders count to the folder above, year folders are ordinary ones) and `pattern(name)` (digits → `#`, ≤2-letter prefix joins the number, casefold). Groups ≥ `read.threshold_series` (8), or ≥ `read.threshold_series_folder` (3) with a hint from `read.series_folder`/`read.series_file_word`, become `Candidate`s with a sample of `read.series_sample` (3); without a text reader they are a series without text at once. The caller reads the files, then `decide(proposal, texts)` with the beginnings of the sample: 0 texts with words → series `REMARK_WITHOUT_TEXT`; 1 → `REMARK_PARTIAL`; else `similar` (Jaccard of 3-word groups, min over pairs) ≥ `read.series_similar` (0.6) → series; below but with hint → series `via_term`; else `Reject` (single files). Outliers per `read.series_outlier_share`. Always single: mails (`read.mail_extensions`), archives, files under `read.always_ingest`, names with a `read.never_series_file_word`. `Result` sorts each file exactly once into series / single / mails / without_text / archives / outlier. `SeriesRule.disabled(value, text_extensions=, archive_extensions=)` builds the rule from settings.

### `document_rule.py` — what a file is

Comparisons ignore case and Unicode form. `phase` (first `read.phases` entry whose word occurs anywhere in the path), `documents` (what the AI works with: counted, with text, no series member, one per checksum), `core_documents` (those whose file name or direct folder holds a term from `read.core_documents`; rank order, newest first), `own_tasks` (`read.own_tasks_folder`, `read.own_tasks_files`, `read.own_tasks_extensions`), `is_log` (`read.protocol_folder` word parts in any folder), `is_image` (`read.image_folder` exact segment), `tally`/`count_documents` (loose files plus one copy per content of a packed file, `rel_path_text.ARCHIVE_SEPARATOR = " › "`).

### `time_rule.py` — when

`Rest(start, end, rest_days, holiday)` from `times.quiet_window_start` (22), `times.quiet_window_end` (6), `times.rest_days` ([5, 6]), `times.holiday` (`quiet_rest`). `in_quiet_window` (whole day on rest days/holidays; start > end wraps midnight; equal = no window), `is_active(newest_file, now, times.active_days=7)`, `sweep_due` (in quiet window and last complete sweep ≥ `SWEEP_INTERVAL = 20 h` ago), `last_sweep` (last `run_finish` with `run_type == "sweep"` and empty text).

- Cutoff date: `before_cutoff(newest_file, cutoff_from(...))` with `ai.legacy_prepare_from` (empty = none). A resting case never prepared whose newest file is older gets its full text but no dossier on its own.
- Window for archived cases: `legacy_from` builds a second `Rest` from `times.legacy_window_start`/`_end` (0/0) and `times.legacy_rest_days` ([5, 6]); start equal to end = the quiet window itself. It says when archived (resting) cases may be prepared ([ai-round.md](ai-round.md)).
- Energy saving mode: all seven weekdays in `times.rest_days` (`energy_saving`). The wake plan (`wake_from`, `wake_times`, `next_wake`) uses `times.wake_every_h`, `wake_free_day_every_h`, `wake_night_every_h`, `wake_window_start`/`_end`; `stay_awake` decides whether the machine is held (flow: [service.md](service.md)). After a change of a key in `WAKE_KEYS` the setup has to run again (`vbkb set` and the admin interface say so; `vbkb wake-times` prints the plan).

Other pure rules in `vbkb/rules/` (not about case identity): `tally_rule.py` (unsuccessful counts, `LIMIT = 2`), `fault_state.py` (open faults from `system` events), `facts_list.py` (facts of a dossier merged from documents and notes, with revokes), `findings.py` (contradictions and unclear places: recognizing an entry again, the note lines that settle or reopen it, its state; see [ai-round.md](ai-round.md)), `reconcile_rule.py` (`NL-xx` catalog and checks, see [reconcile.md](reconcile.md)), `account_rule.py` (into which pot every folder and loose file falls: case, free folder, left out on purpose, left over), `structure_pattern.py` (what the structure test finds in the names of a filing, see [reconcile.md](reconcile.md#structure-test)), `area_overlap.py` (whether a volume reads a folder of another area, and memory against original, see [reconcile.md](reconcile.md#permissions-check)), `due.py` (whether a regular check is due), `answer_lines.py` (the AI answers in plain lines: one field table gives both the answer section of the job and the reader, see [ai-round.md](ai-round.md)), `page_lines.py` (the same for the fields of the page shape: head of a block, and today's content as lines), `date_rule.py` (which days and months a text names and which of them count, with the forms and month names of the config), `shape_change.py` (`judge`: what a change of `dossier.page`, `dossier.header_fields` or the value lists means for each part of the finished dossiers), `refill_order.py` (`of_change`: which orders in `dossier.refill` such a change needs; `entered`, `without`: the list with or without orders for parts; used by `vbkb set` and the admin interface, see [config-and-addons.md](config-and-addons.md)), `word_places.py` (`find`: which places around `features.facts.keywords` of a long text go into an excerpt; rare words first).

## 10. Failure behavior summary

| Situation | Result |
|---|---|
| ledger file corrupt / foreign structure | `ledger.NotReadable` (Environment); start check reports; nothing written |
| log folder missing | start check reports; never created at a start |
| ledger file missing in an existing log folder | created empty by the next `open_ledger`, without a message (consequences: [Moving the scan machine](#moving-the-scan-machine)) |
| file store unreachable | `domain.Environment` from `file_store`; flows may escalate to `RunImpossible` |
| JSON part broken | `files.Unreadable` — never treated as missing (manifest and text-cache entries that do not match the format exactly count as missing and are re-read) |
| short lock not obtained in 10 s | `locks.Occupied` + warning line with holder |
| atomic write fails | target unchanged, `.tmp` removed |
| log rotation fails | one warning line, logging continues |
| by-product fails | warning, case continues |

## 11. Where to change what

| Change | File |
|---|---|
| new shared type / enum value | `vbkb/domain/__init__.py` (enum values go into ledger text; adding is safe, renaming breaks old lines) |
| new ledger table or column | `_TABLES` / `_INDEX` in `vbkb/storage/ledger.py` (existing files with old structure become `NotReadable`; a missing index is created on opening) |
| add-on storage | register `domain.AddonType` / `domain.AddonTable` at the extension point, not in `_TABLES` |
| file-store access | `vbkb/storage/file_store.py` only |
| atomic write, encoding, long paths | `vbkb/base/files.py`, `vbkb/base/long_rel_path.py` |
| lock behavior | `vbkb/base/locks.py` |
| log format, rotation | `vbkb/base/log.py`; log file names in the flows |
| case/free folder/without number | `vbkb/rules/name_rule.py` |
| dossier assignment, dossier name | `vbkb/rules/key_rule.py` |
| due/re-read logic | `vbkb/rules/change.py` |
| series detection | `vbkb/rules/series_rule.py` (raise `VERSION` when it decides differently: every case is read again once) |
| identity and state of contradictions | `vbkb/rules/findings.py` |
| core documents, phases, own work | `vbkb/rules/document_rule.py` |
| quiet window, window for archived cases, wake plan, sweep interval | `vbkb/rules/time_rule.py` |
| form of the AI answer lines | `vbkb/rules/answer_lines.py`, for fields of the page shape `vbkb/rules/page_lines.py` |
| recognizing dates in a text | `vbkb/rules/date_rule.py` |
| comparing texts and amounts | `vbkb/base/text_form.py` (changes the stored fingerprints) |
| consequences of a changed page shape, refill orders it needs | `vbkb/rules/shape_change.py`, `vbkb/rules/refill_order.py` |
| retry limit | `LIMIT` in `vbkb/rules/tally_rule.py` |
| new file family | new module in `vbkb/storage/` (the only layer with file names) |

## Related docs

- [overview.md](overview.md) — overall flow
- [ingest.md](ingest.md) — how the rules above are applied per run
- [ai-round.md](ai-round.md) — `attempt_ai`, AI cache, working copy
- [faults-and-alerts.md](faults-and-alerts.md) — `system` fault events, `mail` table
- [reconcile.md](reconcile.md) — `Finding`, `NL-xx`
- [config-and-addons.md](config-and-addons.md) — settings registry, extension point
- [admin-interface.md](admin-interface.md) — read-only ledger in the overview, backups of the settings
- [rendering.md](rendering.md) — sheet contents
- [service.md](service.md) — tick, daemons, processes
