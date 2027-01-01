# vbkb — overview (entry point of the Claude doc)

Reader: an AI that answers questions about vbkb or changes its code. Start here, then follow the
index table to the flow doc that owns the topic. Every flow doc describes the code as it is now.

## Purpose

vbkb runs on a **scan computer** — a machine of its own or the file server itself. It reads a **file server** (of a company, or a private one) (read-only, through
`vbkb/storage/file_store.py`) and writes a **memory**: a shared folder (`machine.memory`) with one
**dossier** per case (Markdown parts, case page `_Project.md`, web page `_Project.html`, document
index, full-text sheets) plus web pages and the heartbeat. Humans and any workstation AI read the
memory; the scan computer knows no workstation AI. Workstations talk back only by dropping files
(requests, findings) into the **inbox** (`machine.exchange`, else `<memory>/_Requests`, `config/locations.py` `INBOX`).
AI work on dossiers runs through one replaceable **connector** together with one **quota
calculator**. Shipped: `opencode` (`vbkb/addons/ai_opencode`, any model; default
`ai.connector`) with the budget (`vbkb/addons/quota_budget`, cost in dollars; default `ai.quota`
`budget`), and Claude Code (`vbkb/addons/ai_claude`, `ai.connector = "claude"`) with the brake
(`vbkb/addons/quota_brake`, `ai.quota = "brake"`), chosen with `vbkb ai-agent`. Without a
connector (`"ai": {"connector": ""}`), or with a calculator that is empty or does not load, the AI
is off and everything except the AI-written dossier parts still runs. The AI writes no files and no
JSON: it answers in plain text lines, and the program builds the data from them
(`vbkb/rules/answer_lines.py`).

Package `vbkb/` (Python 3.14, pinned in `.python-version` and `uv.lock`), entry `vbkb <command>` (`vbkb.cmd` / `vbkb.sh` → `python -m vbkb.cli`).
Example data: `demo/projects/` — one invented project, case number `P-2026-014`.

## How a case gets through

1. **Structure test**, by hand before the first reading in: `vbkb structure` tells from names alone
   what would be missed or read wrongly ([reconcile.md](reconcile.md#structure-test)).
2. **Reading**, by the service, without AI and bound to no time window: each file is read once,
   whole, and again only when it has changed or an earlier result calls for it. Within a run the
   cases whose folder changed come first, in each group the most recently changed first; requests
   come before the run. The result is the document index, the case page and one full-text sheet per
   readable document ([ingest.md](ingest.md#full-text-sheets)).
3. **Writing the dossier**, by the AI process, only for cases already read: the AI parts come later
   (running cases in the quiet window, resting ones also in the archive hours, requested ones at
   any time). A case is therefore searchable in its full text long before its dossier is written.

**Cutoff date** (`ai.legacy_prepare_from`, empty = none): for a resting, never prepared case whose
newest file is older the AI writes nothing by itself; the case keeps its full text. A newer file or
a dossier request lifts that; a new note only has the documents and key facts evaluated
([ai-round.md](ai-round.md)). `ai.legacy_prepare` off does the same for all resting, never prepared
cases. **Without any AI-written dossiers** (AI off) reading, full texts, document index and search at
the workstation still work.

**Contradictions.** Findings between or within documents are kept in `_Parts/findings.json`: from
AI sessions ([ai-round.md](ai-round.md)) and from workstations
([requests.md](requests.md#findings-of-the-workstations)). The case page shows the open ones;
people settle or reopen them by a line in `_Notes.md` that names the id. `dossier.findings_filter`
(own sentences, empty = show all) lets the AI judge which are shown.

## Processes

| Process | Start | Lock (`<work_dir>/running/…`) | Log (`<log_folder>/…`) | Does | Doc |
|---|---|---|---|---|---|
| service | `vbkb service` → `vbkb/flows/service.py` `launch` | `service.lock` | `_service.log` | round loop every `times.tick_s`: start check, add-on daemons, alert, requests, entering the findings of workstations (`tasks/findings_intake.py`, no AI), sweep or poll, suspicion check, heartbeat; thread `"tick"` keeps heartbeat and daemons going while it reads, thread `"notify tick"` renews notices | [service.md](service.md) |
| AI process | `vbkb ai-run` → `vbkb/flows/ai_round.py` `launch` | `ai.lock`, per session `ai/<n>.lock` | `_ai.log` | round loop: carry out open refill orders (`tasks/dossier_refill.py`), rebuild task list, run AI sessions on dossiers via the connector, one at a time, or several dossiers side by side if the quota calculator brings `agents` (`flows/ai_agents.py`) | [ai-round.md](ai-round.md) |
| night reconcile | `vbkb reconcile` → `vbkb/flows/reconcile.py` `running` | none | scheduler start log `_reconcile.log` | overall check, one alert round, volumes vs dossiers (rules NL-01..NL-21), report | [reconcile.md](reconcile.md) |
| hand run | `vbkb run --case NO` / `--sweep` / `--poll` → `vbkb/flows/run.py` | `ingest.lock` (shared with service ingest and requests) | console | one ingest run | [ingest.md](ingest.md) |
| structure test | `vbkb structure [--report FILE]` by hand, `--when-due` daily by the scheduler → `vbkb/flows/structure_check.py` `running` | none | console; scheduler start log `_structure.log` | lists the names on the volumes, writes only its report | [reconcile.md](reconcile.md#structure-test) |
| permissions check | `vbkb permissions [--config FILE …]` by hand, `--when-due` daily by the scheduler → `vbkb/flows/permissions.py` `running` | none | console; scheduler start log `_permissions.log` | compares who may open memory and originals, over all areas; writes only its report | [reconcile.md](reconcile.md#permissions-check) |
| add-on daemons | started detached by the service (`vbkb/flows/tick.py` `Tick.daemons`, in the round and during the pause, every `times.daemon_s`) as `python -m <module>` | `<daemon name>.lock` (`channel_mail.lock`, `channel_telegram.lock`) | `_<daemon name>.log` | watch a channel, answer questions via the connector | [service.md](service.md), [questions-on-the-road.md](questions-on-the-road.md) |
| one-shot CLI | `vbkb check`, `set`, `value`, `wake-times`, `config-reference`, `test-mail`, `calibration`, `docs`, `ai-agent`, add-on and quota-calculator commands (e.g. `mail-check`, `ai-quota`) | none / add-on lock | console | config, checks, single tasks | [config-and-addons.md](config-and-addons.md) |
| admin interface | `vbkb admin` (`vbkb_admin.cmd` / `vbkb_admin.sh`) → `vbkb/cli/admin/server.py` `run` | none | console | web server only for this computer: overview, settings with an editor for the structure of the dossier, passwords, backups; ends with the button, Ctrl+C or after `machine.admin_idle_min` without use | [admin-interface.md](admin-interface.md) |
| task scheduler (outside the program) | `vbkb_setup.ps1` (Windows tasks `vbkb-service`, `vbkb-ai` at logon then every 15 min; `vbkb-reconcile` daily, `-ReconcileAt` default 04:30, `vbkb-permissions` daily 05:30, `vbkb-structure` daily 05:45, `vbkb-wake` only with a wake plan; `-Setup`/`-Remove` also take out tasks under their former names, `$OldTaskNames`) / `vbkb_setup.sh` (systemd user timers `vbkb-service.timer`, `vbkb-ai.timer`, `vbkb-reconcile.timer`, `vbkb-permissions.timer`, `vbkb-structure.timer`, with a wake plan `vbkb-wake.timer`; `--reconcile-at`); a further area has its own set with `-<Area>` at the end of the names, except `vbkb-permissions` | — | scheduler start logs (`_service_start.log`, `_ai_start.log`, `_reconcile.log`, `_structure.log`, `_permissions.log`) | restarts service and AI process; `vbkb-wake` wakes the computer and starts the service; a second start ends at once with OCCUPIED (exit 0); the setup scripts also link the command `vbkb` (Linux) and put the docs into the memory (`vbkb docs`) | [service.md](service.md) |

No process schedules itself or restarts another. Crash recovery = the next scheduler start.
The service never starts the AI process; they share only the memory, the work dir and the ledger.

**Areas.** One code folder can serve several memories that must not know of each other, for
example one for a department. Each area is an instance of its own with its own config, memory, work
folder, log folder, tasks and processes; the program itself knows only its one config. Set up with
`-Area NAME` / `--area NAME` ([service.md](service.md#areas)).

**Continuous operation and energy saving mode.** With all seven days in `times.rest_days` the
installation is in energy saving mode (default `[5, 6]`: continuous operation). Continuous
operation under Windows holds the computer awake throughout. In energy saving mode, and on Linux
always, the program holds it awake only while it works and for short stretches after a start, a
wake-up or work (`time_rule.stay_awake`, `awake.Awake`, `base/processes.py` `awake_held`).
In energy saving mode the setup creates `vbkb-wake` from the plan that `vbkb wake-times` prints
(`times.wake_*`); run the setup again after changing it. Details: [service.md](service.md).

**Update by script.** `vbkb_setup.ps1 -Update` / `vbkb_setup.sh --update` bring a git clone to
the newest release tag (or `-Commit` / `--commit`): stop the tasks or units, `git checkout`,
`uv sync --frozen`, setup with the new script, start again, for all areas at once; if a step fails
for one of them, the old state comes back for all.

### Overall flow

```mermaid
flowchart TD
    SCHED["task scheduler (vbkb_setup.ps1 / vbkb_setup.sh)"] -->|"every 15 min"| SVC["service (flows/service.py)"]
    SCHED -->|"every 15 min"| AIP["AI process (flows/ai_round.py)"]
    SCHED -->|"daily 04:30"| REC["reconcile (flows/reconcile.py)"]
    SCHED -->|"daily, if switched on and due"| CHK["structure test, permissions check (flows/structure_check.py, flows/permissions.py)"]
    SCHED -->|"vbkb-wake, energy saving mode"| SVC
    HAND["vbkb run (hand)"] --> ING
    FS[("file server volumes (storage/file_store.py, read-only)")]
    MEM[("memory: dossiers, web folder, inbox")]
    WD[("work dir: manifests, text cache, running/*.lock")]
    LED[("ledger.sqlite in log folder")]
    WS["workstation (outside)"]
    AI["AI connector (addons/ai_opencode or ai_claude)"]
    SVC --> ING["ingest: sweep / poll / case (flows/run.py)"]
    SVC --> REQ["requests (flows/requests.py)"]
    SVC --> FIN["findings intake (tasks/findings_intake.py)"]
    SVC --> TICK["tick: heartbeat, daemons (flows/tick.py)"]
    SVC --> ALR["alert (tasks/alert.py)"]
    TICK -->|"detached start"| DAE["add-on daemons (mail, telegram)"]
    ING -->|read| FS
    ING -->|"manifest, text cache"| WD
    ING -->|"dossier parts, pages, Analysis_*.md"| MEM
    WS -->|"request and findings JSON"| MEM
    MEM -->|"inbox"| REQ
    MEM -->|"inbox"| FIN
    FIN -->|"findings.json, pages"| MEM
    REQ --> ING
    TICK -->|"_pulse.json, _state.js"| MEM
    AIP -->|"task list from inbox, manifests, dossiers, ledger"| WD
    AIP -->|"tasks/ai_call.py"| AI
    AIP -->|"dossier parts via publish gate"| MEM
    DAE -->|"tasks/ai_call.py"| AI
    DAE -->|"originals, mobile upload"| FS
    REC -->|read| FS
    REC -->|"Reconcile report, _reconcile.js"| MEM
    SVC & AIP & REC & ING & DAE -->|"attempts, events"| LED
    ALR -->|"mail (storage/mail_dispatch.py)"| OUT["admin mail"]
```

### One case end to end (demo `P-2026-014`)

```mermaid
sequenceDiagram
    participant W as workstation
    participant S as service
    participant F as file server
    participant M as memory
    participant L as ledger
    participant A as AI process
    participant C as connector
    S->>F: poll/sweep: find folder "P-2026-014 ..." (name_rule, key_rule)
    S->>L: run_begin, attempt case/read
    S->>M: Analysis_*.md, _Parts, _Document_Index.md, _Project.md
    S->>L: attempt_finish, run_finish
    W->>M: inbox hub/P-2026-014.json (dossier request)
    S->>L: once_more
    S->>F: re-ingest under ingest.lock
    S->>M: notice "wartet"
    A->>M: task_list sees ready request
    A->>L: attempt ai (initial_fill/update)
    A->>C: may_launch, launch(job)
    C-->>A: AiAnswer (text lines)
    A->>M: dossier parts + _Project.md, notice, acknowledge to _done
    S->>M: _state.js, _pulse.json (heartbeat)
```

## Layer model

Each package docstring names its layer; imports only go downwards. Details:
[data-and-storage.md](data-and-storage.md#1-layer-model).

| Layer | Package | Rule |
|---|---|---|
| 1 | `vbkb/base` | technique without domain knowledge (files, locks, clock, checksum, processes, log, catalog); the only place with OS-specific code (`WINDOWS` switch in `base/files.py`, `base/long_rel_path.py`, `base/locks.py`, `base/processes.py`, `base/access_rights.py`) |
| 2 | `vbkb/domain` | frozen data types, `StrEnum` value lists, the error classes; no behavior |
| 3 | `vbkb/config` | only place for defaults; three locations at start, everything else once per round |
| 4 | `vbkb/storage` | only layer that knows file names; one module per file family / external connection |
| 5 | `vbkb/rules` | pure functions, no I/O |
| 6 | `vbkb/render` | data → text, one producer per page/sheet |
| 7 | `vbkb/tasks` | process one unit, always inside `tasks/attempt.py`; no tick, no round order |
| 8 | `vbkb/flows` | order, long locks, tick, budget; catches `RunImpossible` (as do the CLI, the admin interface and the add-ons) |
| 9 | `vbkb/cli` | command table `COMMANDS`, output, exit code |
| 10 | `vbkb/addons` | above the core; the core never imports from here, only loads by name via `config/module_directory.py`. Shipped: `ai_opencode`, `ai_claude`, `quota_budget`, `quota_brake`, `mail`, `telegram`, `questions`, `mobile_upload` |

## Glossary (terms as used in code)

| Term | Meaning | Code |
|---|---|---|
| file store / data server | the company's file server; the only source of external data. Read-only except `store`/`remove` for mobile upload | `storage/file_store.py` |
| volume | one root folder on the file store for a source type: entry of `machine.volumes` (`type`, `path`, `name`) | `config/locations.py` `Volume` |
| source | a kind of folder (projects, quotes, …): entry of `storage.sources` (`type`, `number_pattern`, `dossier_folder`, `without_number`, `only_text`, `exclude`, `collection_folder`, …) | `config/locations.py` `Source`, `rules/name_rule.py` |
| collection folder | folder that groups cases (e.g. per year) and is descended `depth` levels instead of being a case | `name_rule.collection_folder` |
| case | a folder on the file store read as a whole (`domain.Case(type, number, folder_name, folder_path)`) | `rules/name_rule.py` `Verdict.CASE` |
| free folder | folder without case number, read as text only (document index, full text), no dossier | `Verdict.FREE_FOLDER`, `name_rule.unit` |
| without number | numberless folder of a source with `without_number = "omit"`; silent, only the night reconcile names it | `Verdict.WITHOUT_NUMBER` |
| dossier | the memory folder of one case; identity = dossier ID (12 hex chars) in `_Parts/key.json`, name is only a marker (bracket rule) | `storage/dossier_key.py`, `rules/key_rule.py` |
| memory | the shared output folder (`machine.memory`); the interface to the workstations | `config/settings.py` `LOCATIONS` |
| work dir / log folder | `machine.work_dir` (manifests, text cache, locks, working copies) / `machine.log_folder` (logs, ledger) | `config/settings.py` |
| manifest | per dossier `<work_dir>/manifests/<dossier ID>.jsonl`, one `ManifestEntry` per file, written last and atomically | `storage/manifest.py` |
| text cache | whole text per content checksum | `storage/text_cache.py` |
| ledger | append-only SQLite `ledger.sqlite`: attempts, `once_more`, `system` events, AI cache, mail, add-on tables | `storage/ledger.py` |
| attempt / unit | one try at one unit (a file content, a case, an AI step, an add-on unit); written before the work, finished once | `tasks/attempt.py`, `domain.Attempt` |
| tally | count of unsuccessful attempts, recomputed from the ledger; `LIMIT = 2` then given up; reset by `once_more` | `rules/tally_rule.py` |
| once more | a person or request gives every unit of a dossier two new attempts | `ledger.once_more_enter`, `domain.OnceMore` |
| refill order | entry `part` + `mark` of `dossier.refill`: the part is noted once in the state of all finished dossiers and the AI writes it anew, until then the old content stays; done = system event `dossier_refill`; a new mark is a new order with new attempts. `vbkb set` and the admin interface enter the orders a change needs | `rules/shape_change.py` (judgment), `rules/refill_order.py` (orders), `cli/settings_change.py` (writing), `tasks/dossier_refill.py` (carrying out) |
| dossier template | ready-made page, header fields and value lists of one language, offered by the dossier editor; may also bring keywords (`features.facts.keywords`, added to those of the company) and a filter text (`dossier.findings_filter`, taken over only if the company has none) | `config/dossier_templates.py`, `config/templates/<language>/` |
| sweep / poll | ingest of all due cases (quiet window, ≥ 20 h apart) / only new, changed and active cases (other rounds) | `flows/run.py`, `rules/time_rule.py` |
| full text | every case is read whole; each document gets its sheet `Analysis_<file>.md` | `tasks/case_read.py`, `storage/analyses.py` |
| deep scan | reading one case now on request, before all others; otherwise the same as any other reading | `flows/requests.py` |
| quiet window | night/rest-day window from `times.quiet_window_start`, `times.quiet_window_end`, `times.rest_days`, `times.holiday` | `rules/time_rule.py` |
| active / archived case | active: newest file at most `times.active_days` (7) old; every other case is an archived one. The AI prepares archived cases (category `legacy`, `ai.legacy_prepare`) after new and active ones; none on its own for cases from before the cutoff date (`ai.legacy_prepare_from`, `time_rule.before_cutoff`). "Archived" is not a packed file (ZIP and the like, `features.archives.*`) | `time_rule.is_active`, `tasks/task_list.py` |
| archive hours | hours for archived cases: `times.legacy_window_start`, `…_end`, `times.legacy_rest_days`; with start equal to end, the quiet window | `time_rule.legacy_from` |
| energy saving mode / wake plan | all seven days rest days / the full hours per weekday at which the computer is woken | `time_rule.energy_saving`, `time_rule.wake_times` |
| request | JSON in the inbox: deep scan `<case>.json`, dossier request `hub/<case>.json`; findings of a workstation `findings/<dossier ID>_<6 hex>.json`; acknowledged by moving to `_done` | `storage/inbox.py`, `domain.RequestType` |
| notice | feedback file per workstation `anf-<type>-<case>.json` | `storage/notice_folder.py`, `tasks/feedback.py` |
| session | one AI job = one attempt of type `ai`; category `request` > `maintenance` > `legacy` | `tasks/ai_session.py`, `domain.AiCategory` |
| agent | one thread of the AI process when sessions run side by side: works through the items of one dossier in one category; never two on one dossier | `flows/ai_round.py` `_SideBySide`, `_Agent`, `flows/ai_agents.py` `Pool` |
| working copy | folder `<work_dir>/running/session/<dossier ID>/` of a dossier session, filled with whole texts of core documents; the AI only reads | `storage/working_copy.py`, `tasks/dossier_session.py` |
| answer lines | the plain-text form of AI answers (blocks `=== <head>` with `<field>: <value>` lines, closed by `=== end`); job section and reader come from one field table | `rules/answer_lines.py` |
| finding | a contradiction or unclear place with its evidence, in `_Parts/findings.json`; open or settled is computed from the list and the note lines | `rules/findings.py`, `tasks/findings_intake.py`, `tasks/findings_filter.py` |
| structure test | check of the folder structure from names alone, before the first reading in and, if switched on, at an interval | `flows/structure_check.py`, `rules/structure_pattern.py` |
| area | one instance of vbkb on the scan computer: a config with its memory, work and log folder and its own tasks/units; several share one code folder. The first usually has no name | `-Area` / `--area` of the setup scripts, `tasks/permissions_check.py` `Area` |
| permissions check | compares who may open the memory with who may open the originals, and whether areas keep apart; "nothing found" is no proof | `flows/permissions.py`, `tasks/permissions_check.py` |
| error line | `_Parts/errors.md`, written by the program while the documents step of a dossier is given up | `tasks/document_errors.py` |
| publish gate | the only path that writes dossier parts and rebuilds `_Project.md`, under `_Parts/.lock`, with rollback | `tasks/dossier_publish.py` `change` |
| extension point / module directory | per round: add-ons from `features.addons`, the connector from `ai.connector` and the quota calculator from `ai.quota`, read via fixed module names (`NEED`, `ADDON_TYPES`, `TABLES`, `SETTINGS`, `WORDING`, `SECRETS`, `check`, `daemons`, `COMMANDS`, `ATTACHMENTS`, `ADMIN_PAGE`); names starting `ai_`/`quota_` belong only to connectors/calculators | `config/module_directory.py` |
| connector | `domain.AiConnector` with `launch`, `check` (and the settings/tables/wording it brings); loaded as `vbkb.addons.ai_<name>.CONNECTOR`. `may_launch`, `display`, `agents`, `levels` and `refusal` come from the calculator: `module_directory.compose` puts both together and `launch` then calls the calculator's `record` | [ai-connector-claude.md](ai-connector-claude.md), [ai-connector-opencode.md](ai-connector-opencode.md) |
| quota calculator | `domain.QuotaCalculator` with `may_launch`, `record`, `display`, `check`, optional `agents` (how many sessions may run side by side; without it one), `levels` and `refusal` (for the admin interface), own `commands`; loaded as `vbkb.addons.quota_<name>.CALCULATOR`, chosen by `ai.quota` (shipped: `quota_budget`, `quota_brake`); knows no provider, only what the connector reports (`AiLimit`s, `cost`) | `config/module_directory.py`, `vbkb/addons/quota_budget`, `vbkb/addons/quota_brake` |
| admin page | description of a page of the admin interface: which setting stands where, for core and add-ons | `domain.AdminPage`, `config/admin_shape.py`, `cli/admin/pages.py` |
| backup | copy of the config and its base beside the config folder, with a comment; not the `.bak` file of each change | `config/backup.py` |
| fault / trigger | open/closed state per `domain.FaultTrigger`, only as `fault_detect`/`fault_change`/`fault_past` events | `tasks/faults.py`, `rules/fault_state.py` |
| alert | mails `new`/`reminder`/`all_clear` computed from the ledger | `tasks/alert.py` |
| heartbeat | `_pulse.json` (inbox) and `_state.js` (web folder), written only by the service tick | `tasks/heartbeat.py` |
| by-product | side work whose failure is logged and listed, never aborts (`log.by_product`) | `base/log.py` |
| wording / catalog | every human-readable text comes from the language file (`language`), keys like `service.occupied` | `base/catalog.py`, `render/wording/<code>.py` |
| daemon | long-running add-on process declared by `daemons(work_dir)`, started by the tick | `domain.Daemon`, `flows/daemon_run.py` |

## Global conventions

- **`RunImpossible` is caught only in `vbkb/flows/*`** (and in `_attempt` in `vbkb/cli/__init__.py`
  for commands without own flow). It derives from `BaseException` so no `except Exception` below
  swallows it. Flows report and end the run.
- **Error classes decide counting.** `Environment` (machine, network, missing program) never counts
  as an attempt; `UnitError` and `Timeout` count; AI errors map to `environment` / `job` / `quota`
  (`domain.AiErrorType`).
- **Locks without waiting.** Long locks (`base/locks.py` `take`, `held`) never wait: a busy lock
  means OCCUPIED, skip or exit 0. Only short locks (`locks.short`, e.g. `_Parts/.lock`,
  `notices.lock`) wait up to `SHORT_DEADLINE_S = 10 s`, then raise `Occupied`. OS file locks; a
  leftover lock file means nothing.
- **Log and actual.** The ledger is append-only; ids from one `sequence`; only `attempt_finish`
  updates, once. Every actual state (tallies, open faults, last sweep, last runs) is recomputed by
  pure rules from the log. No stored counters. Generated files are recomputed whole and written
  atomically, skipped when bytes are equal.
- **No self-healing.** A run that is impossible aborts and reports (fault, alert mail). An
  unreadable file is noted (placeholder / `Without` entry) and skipped; after `LIMIT = 2`
  unsuccessful runs it is given up until `once_more`. Nothing repairs itself silently; a broken
  dossier key is `Unreadable`, never "missing".
- **OS only in `base`.** Elsewhere `pathlib`, explicit UTF-8, no drive letters, no case-insensitive
  name assumptions.
- **AI only via the connector.** Only `tasks/ai_call.py` calls `connector.launch`; nothing in the
  core knows `claude`, its CLI, output format or quota windows. Jobs are plain text, answers plain
  lines (`rules/answer_lines.py`); the AI writes no files.
- **External data only via the data server.** Only `storage/file_store.py` touches the file store.
  It raises `domain.Environment` for anything unreachable, never returns a shorter list.
- **File names only in `storage`.** A new file → a `storage` module; a new judgment → a pure
  function in `rules`.
- **Config once per round.** `settings.start` fixes `machine.memory`, `machine.work_dir`,
  `machine.log_folder` at process start; everything else is read and validated each round
  (`config/load.py`). Daemons and the notices thread are fixed at service start.
- **Texts via the language file.** Identifiers, settings and log lines are English; user-visible
  text comes from the wording catalog. Some stored literals are German in code (e.g. notice states
  `"wartet"`, `"running"`, text sources `"ohne-leser"`); renaming them is a format change.
- **Add-ons are optional.** The core never imports `vbkb/addons`; an add-on that does not fit is
  dropped with a FAULT finding (`module_directory`).

## Where to look (question / task → doc)

| Question or task | Doc |
|---|---|
| What runs every 15 min, round order, heartbeat files, daemon start/outage, keeping awake and waking | [service.md](service.md) |
| How folders become cases and dossiers, what a run reads, OCR, archives, mails, manifest | [ingest.md](ingest.md) |
| Why a case was (not) read, `vbkb run`, `ingest.lock`, clean-up, folder directory | [ingest.md](ingest.md) |
| What the AI does to a dossier, task list, precedence, circuit breakers, AI jobs, AI cache | [ai-round.md](ai-round.md) |
| Connector contract, Claude CLI call, tool profiles, reporting the limits, adding a connector; quota brake (`ai.quota`, `quota_brake.*`) | [ai-connector-claude.md](ai-connector-claude.md) |
| opencode call, run configuration and write boundary, events, cost, `vbkb ai-agent` questions (`ai_opencode.*`) | [ai-connector-opencode.md](ai-connector-opencode.md) |
| Budget in dollars per day and month (`quota_budget.*`), its `vbkb ai-quota` | [quota-budget.md](quota-budget.md) |
| Full-text sheets `Analysis_<file>.md`, why pages are missing in them | [ingest.md](ingest.md#full-text-sheets) |
| Structure test before the first reading in (`vbkb structure`), its regular run | [reconcile.md](reconcile.md#structure-test) |
| Permissions check and its report (`vbkb permissions`, `Permissions_<date>.md`): violation, "not checkable", subfolders with narrower permissions | [reconcile.md](reconcile.md#permissions-check) |
| Areas: several memories on one scan computer, protected departments, settings they share (`_Config/shared.json`) | [service.md](service.md#areas) |
| Contradictions: how they arise, are settled and filtered | [ai-round.md](ai-round.md), [requests.md](requests.md#findings-of-the-workstations), [rendering.md](rendering.md) |
| Inbox file format, deep scan vs dossier request, `_done`, notice states | [requests.md](requests.md) |
| Night report, NL-xx rules, `vbkb check`, start check | [reconcile.md](reconcile.md) |
| Config path, registry, `vbkb set`/`value`, secrets, add-on interface, CLI command table | [config-and-addons.md](config-and-addons.md) |
| `vbkb admin`: start, protection, pages, saving, overview, backups, a page for an add-on | [admin-interface.md](admin-interface.md) |
| Changing the structure of the dossier: dossier editor, templates, preview (`vbkb set --preview`), refill orders | [admin-interface.md](admin-interface.md), [config-and-addons.md](config-and-addons.md#writing-the-config), [ai-round.md](ai-round.md) |
| `_Project.md`, `_Project.html`, document index, side sheets, web pages, wording catalog | [rendering.md](rendering.md) |
| Fault triggers, alert mails, notices folder, attempts and tally | [faults-and-alerts.md](faults-and-alerts.md) |
| Ledger tables, domain types, error classes, file locations, locks, logs, pure rules | [data-and-storage.md](data-and-storage.md) |
| Questions by mail/Telegram, sending originals, mobile upload, take-back | [questions-on-the-road.md](questions-on-the-road.md) |
| Skills (opencode and Claude Code): setup of scan machine and workstation, skills distributor, skill sync, `vbkb-setup`, `vbkb-navigation`, `vbkb-case-notes`, `vbkb-deep-scan`, `vbkb-findings`, `vbkb-docs`, `vbkb-mail` | [skills.md](skills.md) |
| Mail assistant for Thunderbird (optional, `vbkb-mail`): parts, places, setup, formats, commands, error codes | [skills.md](skills.md#12-mail-assistant-vbkb-mail) |
| Add a setting / add-on / connector / command | [config-and-addons.md](config-and-addons.md#where-to-change-what) |
| Add a new file kind or page | [data-and-storage.md](data-and-storage.md), [rendering.md](rendering.md) |

## Known open points (from the flow docs)

- `vbkb/flows/daemon_run.py` writes end mark `End`; its docstring and the one of `flows/tick.py`
  say `"Ende"`.
- If the config is unreadable in a service round, no heartbeat is written that round
  (`run_round` returns before `_Round.expire`).
- `run.py` docstrings call the hand sweep plain `vbkb run`; the CLI requires one of
  `--case`/`--sweep`/`--poll`.
- Some hard-coded texts bypass the wording catalog: `web_output.HINT`, `overall_check._programs`,
  `_excludes`, `self_check` messages.
- `module_directory.CORE_COMMAND` duplicates the keys of `cli.COMMANDS` by hand.
- The dossier job names a company skill (`ai.skill_initial_fill`, `ai.skill_refresh`), but the
  dossier session loads no skills of the user profile and none is shipped ([skills.md](skills.md), 13).
- Timeouts of the Claude connector are always classified `job` (`ai_claude/call.py` `launch`
  passes `None` to `error_type_near_deadline`).
