# Service, tick and add-on daemons

## Purpose

`vbkb service` is the long-lived process of the scan computer. It holds one lock and runs **round
after round** until the process ends: start check, add-on daemons, alert, requests, findings of the
workstations, reading (sweep or poll), encryption suspicion, heartbeat. Reading has no time window:
every round reads, day and night. Beside the rounds one thread renews the notice board ("notices
tick"), and while a round serves and reads, another keeps the heartbeat and the daemons going
("tick"). Whether it keeps the machine awake depends on the mode of operation
and the system ([Staying awake and waking](#staying-awake-and-waking)). The service never schedules
itself: an external task scheduler starts it repeatedly; the lock makes every start after the first
a no-op, which doubles as "restart after crash".

The work done inside a round (ingest, requests, alert, notices) is documented elsewhere;
this file covers the process frame, the tick, the heartbeat files, the add-on daemons, staying
awake and waking, the task scheduler and the update by script.

## Entry points

| What | Where |
|---|---|
| CLI command `vbkb service [--config PATH]` | `vbkb/cli/__init__.py` → `service_launch`; registered as `"service"` in the command table |
| Service start | `vbkb/flows/service.py` → `launch(config, *, daemons=(), load=None, rounds=None)` |
| One round | `vbkb/flows/service.py` → `run_round(start, tick_)` → `_Round.expire()` → `_Round.steps()` |
| Tick (heartbeat + daemons) | `vbkb/flows/tick.py` → class `Tick` (`running`, `heartbeat`, `daemons`) |
| Daemon process helper | `vbkb/flows/daemon_run.py` → `execute(tasks)`, `config()` |
| Outage detection | `vbkb/flows/daemon_run.py` → `outage(daemon, log_file, *, now, limit)` |
| Heartbeat content | `vbkb/tasks/heartbeat.py` → `pulse_write`, `pulse_content`, `state_write`, `ai_condition` |
| `_pulse.json` writer | `vbkb/storage/pulse.py` → `write(inbox, content)` |
| `_state.js` writer | `vbkb/storage/web_folder.py` → `state_write(web, content)` |
| Locks | `vbkb/base/locks.py` → `take`, `release`, `holder`, `occupied` |
| Awake rule, wake plan | `vbkb/rules/time_rule.py` → `energy_saving`, `stay_awake`, `wake_from`, `wake_times`, `next_wake` |
| Awake hold and pause of the long-lived loops | `vbkb/flows/awake.py` → class `Awake` (`decide`, `wake_passed`, `pause`), used by the service and the AI process; `vbkb/base/clock.py` → `sleep_until` |
| Wake plan for the setup | `vbkb wake-times [--config PATH]`: `vbkb/cli/__init__.py` → `wake_times_display` |
| Keep awake, detached start | `vbkb/base/processes.py` → `awake_held`, `wake_set_up`, `held_in_continuous_operation`, `detached`, `start_command`, `code_folder` |
| Starter scripts | `vbkb.cmd` (Windows), `vbkb.sh` (Linux): both run `python -P -X utf8 -m vbkb.cli <command>` with `PYTHONPATH` = code folder (Windows also `.venv\Lib\site-packages`); the Python is the venv's base Python (Windows, `home` in the venv config file pyvenv.cfg) or `.venv/bin/python` (Linux), else one that `uv python find --no-project` returns; none found → exit 3. Return value passes through. |
| External scheduler setup, update | `vbkb_setup.ps1` (Windows task scheduler), `vbkb_setup.sh` (systemd user units) |

`service_launch` calls `_start_part()` first (`log.from_environment()` redirects output to the file
in `VBKB_LOG_FILE` if the starter set one, e.g. `_service_start.log`; then `log.setup()`), resolves
the config (`_config`: `--config` or `locations.config_default()`), then
`service.launch(config, load=ai_connector)`. `ai_connector(name)` is `module_directory.connector(name)`.
Exit code: `1` only for `Outcome.IMPOSSIBLE`; `0` for `FINISH` and `OCCUPIED` (already running is
harmless).

Processes involved:

- **service process** (`vbkb service` = `python -m vbkb.cli service` via the starter script), main thread = round loop.
- **thread `"notify tick"`** (`NOTIFY_TICK`) inside the service, daemon thread.
- **thread `"tick"`** (`tick.THREAD`), only while a round serves requests and reads ([The tick](#the-tick-vbkbflowstickpy)).
- **add-on daemon processes**, one per `domain.Daemon`, started detached by the tick
  (`python -m <module>`); in the open package: `channel_mail` (`vbkb/addons/mail/daemon`) and
  `channel_telegram` (`vbkb/addons/telegram/daemon`).
- **external scheduler** (Windows task scheduler / systemd timer), starts the service.

## Main flow

```mermaid
flowchart TD
    A["vbkb service (cli.service_launch)"] --> B["settings.start + module_directory.read"]
    B -->|RunImpossible| X1["Outcome.IMPOSSIBLE, exit 1"]
    B --> C["log.setup: _service.log"]
    C --> D["locks.take(work_dir/running/service.lock)"]
    D -->|OSError| X1
    D -->|None: held| X2["Outcome.OCCUPIED, exit 0"]
    D -->|Lock| F["_NotifyTick.launch (feature notices)"]
    F --> G["tick.Tick(daemons, load)"]
    G --> E["Awake.decide (hold the machine awake or not)"]
    E --> H["run_round"]
    H --> I{"result.pause?"}
    I -->|yes| J["Awake.pause: times.tick_s in steps, each with tick.daemons + Awake.decide"]
    I -->|"no (reading ended early)"| E
    J -->|"tick over, or machine woke"| E
    H -.->|"rounds limit reached / Ctrl+C / crash"| K["awake hold released, notify_tick.stop, locks.release"]
    K --> L["Outcome.FINISH"]
```

### Start (`launch`)

1. `settings.start(config)` and `module_directory.read(start)` → first settings + module directory
   (add-ons, their daemons, connector keys). `domain.RunImpossible` → `Result(outcome=IMPOSSIBLE)`,
   log `"Service does not start: ..."`.
2. `_log_setup`: log file `<log_folder>/_service.log` (`LOG`), max size `machine.log_max_mb` MB,
   archive `machine.log_archive` (empty = log folder).
3. `locks.take(lock_file(work_dir))` = `<work_dir>/running/service.lock` (`run.RUNNING`,
   `SERVICE_LOCK`), without waiting.
   - `OSError` → IMPOSSIBLE, notice from wording key `service.lock_failed`.
   - `None` → OCCUPIED, notice `service.occupied` with `locks.holder(file)` (`"<pid> <time>"`, `unknown` if none);
     English text: `"[Service] already running ({holder}) — this start ends."` Log level warning.
4. Log `"Service started (config ...)"`, `_NotifyTick.launch(first)`, build
   `tick.Tick(daemons=(*daemons, *directory.daemons), load=load)` and `_Afterglow(directory.addon_types)`,
   `_Loop(...).running(rounds)`.
5. `finally`: `notify_tick.stop()` (joins at most `NOTIFY_TICK_END_S` = 30 s), `locks.release(lock)`.
   The awake hold is released by the context manager `awake.Awake` in the loop. Result `FINISH`,
   notice `service.finished`.

`rounds` (int) only for trials/tests; without it the loop never returns. Note: daemons are fixed
at start (`directory.daemons`); switching an add-on on/off needs a service restart. Same for the
thread of the notices tick: started only if `notices` was enabled at start. Switched on later, the
entries are renewed only at the end of each round.

### Loop (`_Loop.running`)

- Calls `awake.decide(...)` and `run_round(start, tick)` forever; collects `Round` results only when
  `rounds` is given.
- Pause = `times.tick_s` after the end of the round (`Awake.pause`), by the wall clock in steps of
  `times.daemon_s`, at most `clock.PAUSE_STEP_MAX_S` (60 s). Every step starts the due add-on
  daemons (`tick.daemons`) and decides the awake hold anew. If the machine slept meanwhile, the
  pause ends at once ([Pause and noticing a wake-up](#pause-and-noticing-a-wake-up)).
- The config is read anew before every round and at every step (`_Loop.read` via
  `module_directory.for_round(start)`); if it is unreadable the last good one is used (`_Loop.last`).
  So switching the mode of operation works without a restart of the service.
- No pause when the reading ended early (`run.Outcome.INTERRUPTED`, step 10 below): the next round
  follows at once.

### Round (`run_round` → `_Round`)

```mermaid
flowchart TD
    R0["module_directory.for_round + wording.use(language) + locations.compose"] -->|RunImpossible| R0F["fault PRECHECK, return Round(start_check=lines)"]
    R0 --> R1["start_check.check(location)"]
    R1 --> R2["inbox_create (only if memory is a dir)"]
    R2 --> R3["tick.daemons(round)"]
    R3 --> R4{"start check lines?"}
    R4 -->|yes| R4F["fault PRECHECK + alert, end steps"]
    R4 -->|no| R5["faults.close PRECHECK, alert"]
    R5 --> R6["with tick.running(round): until reading has ended"]
    R6 --> R7["requests.serve: deep scan requests, then dossier requests"]
    R7 --> R7F["findings_intake.run"]
    R7F --> R8{"time_rule.sweep_due?"}
    R8 -->|yes| R9["run.traverse(run_type=sweep)"]
    R8 -->|no| R10["run.traverse(run_type=poll)"]
    R9 --> R11["faults ROUND close/notify"]
    R10 --> R11
    R11 --> R12["faults.suspicion_check"]
    R12 --> R13["tick.heartbeat(round, immediately=True)"]
    R4F --> R13
```

Numbered (`_Round.steps`, then `expire`):

1. Config per round: `module_directory.for_round(start)`, `wording.use(setting.value("language"))`,
   `locations.compose(setting)`. Failure → fault `FaultTrigger.PRECHECK` with line
   `"<wording service.config>: <reason>"`; no heartbeat in this case (returns before `_Round`).
2. `start_check.check(location)` → error lines (empty = passed).
3. `inbox_create`: `location.inbox.mkdir(exist_ok=True)` only if `location.memory.is_dir()` (never
   creates memory itself); gives the heartbeat a place.
4. `self.tick.daemons(round_)` — runs **even after a failed start check**.
5. If start check failed: `_fault(PRECHECK, lines)`, `alert()`, stop the steps.
6. Else: `faults.close(... PRECHECK)`, `alert()` (with connector via
   `ai_round.settings_read(start, tick.load)` if `load` is set; `alert.run_round(setting, connector=...)`).
7. `with tick.running(round_)` around steps 8 to 10: heartbeat and daemons go on in a thread of
   their own. First `inbox.pending` notes what already lies in the inbox (requests of both kinds and
   files with findings, each with its time of change).
8. `requests`: `requests.serve(...)` for the deep scan requests, then for the dossier
   requests, each guarded separately.
9. `findings`: `findings_intake.run(...)` enters the findings of the workstations into the
   dossiers, without AI ([requests.md](requests.md#findings-of-the-workstations)); an error costs
   only this step.
10. `read`: last sweep from ledger events `RUN_FINISH` (`time_rule.last_sweep`);
   if `time_rule.sweep_due(now, time_rule.quiet_rest(round_.value), last)` → sweep; else poll.
   `run.traverse(round_, run_type=…, process=SERVICE, stop=_Round.stop)`. The run asks `stop` before
   every listing and every case, so it ends early but never inside a case (`INTERRUPTED`, no effect
   on faults); what was read still gets its by-products. `stop` says yes if
    - a request lies in the inbox that did not at step 7 (what stays pending does not end it again),
    - `storage.sources` or `storage.blocklist` in the config, with its base, now differ from those of
      the round (`reading_changed`; a config that is not usable does not end it), or
    - the next sweep is due: in a poll counted from the last complete sweep, in a sweep from its
      own start.

    New files with findings do not end it: `stop` enters them (step 9) and the reading goes on.
    `FINISHED` closes fault `ROUND`; `FAILED`/`IMPOSSIBLE` opens it with
   `_iteration_text` (last traceback line or the run notice). If ingest is occupied (manual
   `vbkb run`), the run returns without failing and no fault is raised.
11. `faults.suspicion_check(book, process=SERVICE, last=suspicion.last, share_percent=suspicion.share_percent)`.
12. `expire`: any `Exception`/`RunImpossible` escaping `steps` → fault `ROUND`
    (`"<ErrorType>: <text>"`). Then **always** `tick.heartbeat(round_, immediately=True)`.

Start check (`vbkb/tasks/start_check.py`, `check(location, *, volumes=True)` → tuple of error lines,
empty = passed; writes neither ledger nor log, the caller decides): in order
1. memory: a reachable folder and writable;
2. work folder: created if only it is missing (not the location above), then writable;
3. log folder: reachable, **never created**;
4. ledger readable (`ledger.open_ledger`, only if the log folder is there), line under the log-folder place;
5. with `volumes=True` every volume path of the file store once (`file_store.subfolder`), type named in the line.

Line form `<place>: <not reachable|not writable> (<path>) — <system text>` from catalog keys
`start_check.*`. Write probe = file `_vbkb_write_test_<pid>_<random>` exclusively created, written,
removed; any failure = not writable. Other callers: the manual run (`run.py`) and `cli` use
`start_check.require` (raises `start_check.Failed`, a `RunImpossible`, `lines` kept); `ai_round`
uses `check(..., volumes=False)` (never reads originals); `overall_check` reuses `check`.

Details of steps 8–11: [requests.md](requests.md), [ingest.md](ingest.md),
[faults-and-alerts.md](faults-and-alerts.md).

## The tick (`vbkb/flows/tick.py`)

A `Tick` lives for the whole process. It has two `_Counter`s (monotonic clock): `_heartbeat`, due
when `times.tick_s` has passed since its last firing, and `_daemons`, due by its own interval
`times.daemon_s` (both also if they never fired). The interval is re-read from the round settings
on each call. `_lock` guards the counters, `_write` serializes heartbeat writing.

`running(round_)` is a context manager: as long as its block runs (requests, findings and reading), the thread
`"tick"` calls `heartbeat(round_)` and `daemons(round_)`, waking at the shorter of the two intervals.
So both keep their rhythm also during a single long case. An error costs only this tick (log line
`"Tick skipped (…)"`); the end of the block waits for the thread. In the pause between rounds only the daemons are asked, once
per step.

Both parts require `locations.compose(round_).memory.is_dir()`; if memory is missing, the counter is
**not** advanced, so the tick stays due and fires at the next call.

```mermaid
sequenceDiagram
    participant L as Round loop (main thread)
    participant R as requests.serve / findings_intake / run.traverse
    participant T as Tick (thread "tick" while reading)
    participant D as Daemon process
    L->>T: daemons(round) (step 4)
    T->>T: _outage_notify (fault DAEMON open/close)
    T->>D: processes.detached(python -m module, env)
    L->>T: running(round): start the thread
    L->>R: serve, findings, traverse(stop=…)
    loop until both have ended
        T->>T: heartbeat if due
        T->>D: daemons if due and lock free
    end
    L->>T: heartbeat(immediately=True)
    loop per step of the pause
        L->>T: daemons(round)
        T->>D: daemons if due and lock free
    end
    D->>D: daemon_run.execute: take lock, work, write End, release
```

### Heartbeat (`Tick.heartbeat` → `_heartbeat_write`)

Order, each a "by-product" (`log.by_product`: failure = warning + entry in the failed by-product
list, never aborts):

1. `_pulse.json` in the inbox — `heartbeat.pulse_write(round_[, ai=...])`.
   With `load`: `_ai_part` loads the connector named by `ai.connector` via
   `ai_round.settings_read(start, load)` and builds `heartbeat.Ai(connector, lock=ai_round.lock_file(work_dir))`.
   Connector keys not fitting the config → `ValueError`, only this by-product fails.
2. Only with an AI part: the AI quota page `AI-Quota.html` (`web_output.AI_PAGE` in `<memory>/<dossier.web_folder>`):
   `web_output.ai_page_write` if the file exists (writes only on content change), otherwise
   `web_output.overview_write(..., with_lists=False, ai=ai)` to restore page and home card. While a
   run is writing its web output (`web_output.LOCK` held), the page waits for the next tick.
3. `_state.js` in the web folder — `heartbeat.state_write(round_, now, by_products=log.failure_by_products())`,
   then `log.forget_by_products(by_products)` (only reached if the state write succeeded).

The service is the **only writer** of both files; no lock, atomic whole-file replace, recomputed
from ledger + config + time each time (no remembered state).

The overview of the admin interface reads `_state.js` (`web_folder.state_read`) to say whether the
service is alive, by the same comparison as the start page ([admin-interface.md](admin-interface.md)).

`_pulse.json` (`vbkb/tasks/heartbeat.py` → `pulse_content`) keys: `base_scan`
(last reading run that ended without error or interruption, missing if none: `time`, `process` = case count, 0 if nothing was due; run types
`case`/`sweep`/`poll`/`deep_scan`), `window` (`start`, `end` as `"HH:00"`,
`rest_days` as weekday names), `alarm_min`, `notices` (`{"enabled": false}` or `enabled`, `sender`,
`valid_min`, `folder` relative to the inbox or `null`), `faults` (open faults except
`FaultTrigger.MAIL`, keyed by trigger: `since`, `text`), `failed` (abandoned cases, newest first:
`folder`, `since`, `reason`), optional `running` (`run_type`, `since`: newest started run without a
finish), optional `ai_condition` (only with `load`). Ledger unreadable (`ledger.NotReadable`) → file
left unchanged (a missing one stays missing), `pulse_write` returns `False`.

`ai_condition` (`heartbeat.ai_condition`): `condition` = first that applies of `disabled` (no
connector, or fault `ai_from`), `logout`, `halted`, `running_not` (AI process lock free), else `ok`;
`since` + `reason` only for a fault condition; `running` (registered AI sessions: `dossier`,
`category`, `step`, `since`); `wait` per category (`request`, `maintenance`, `legacy`) the
connector declines for a 1 KB job (`until`, `reason`), only if any; `connector` = `{name, display}`
(display unread) or `null`.

`_state.js` (`window.VBKB_STATE = {JSON};`, `<`, `>`, `&` escaped): `time`, `time_text`, `alarm_min`, `incident`
(list of `{text, fix}`: failed by-products first, then open faults (including `mail`) and abandoned
cases newest first, then fixed faults/cases newest first within `times.incident_days`), optional
`running`. Ledger unreadable → still written, with the "ledger unreadable" incident first, then the
by-products, and no `running`. Memory missing → `FileNotFoundError` (nothing created).

`alarm_min` (`heartbeat.alarm_min(round_, now)`): a consumer (start page, workstation skills) treats
a heartbeat older than this as "service down". This is the only outage detection for the **service
itself**; no process watches it.

- Normally `ceil(ALARM_TICKS * times.tick_s / 60)`, `ALARM_TICKS = 6`.
- In energy saving mode, if waking is set up (`processes.wake_set_up`) and the wake plan has a time:
  the time from now to the next wake time (`time_rule.next_wake`) plus the six ticks, rounded up, so
  that a sleeping computer does not turn the start page red. It is computed at every write of the
  two files.

Full field semantics: [data-and-storage.md](data-and-storage.md); AI block:
[ai-round.md](ai-round.md), [ai-connector-claude.md](ai-connector-claude.md).

### Add-on daemons (`Tick.daemons`)

Daemons are `domain.Daemon(name, addon, module, extra_addon=(), lock=None)` supplied by each
switched-on add-on's `daemons(work_dir)` through the module directory (`directory.daemons`), plus
explicit ones passed to `launch`. No registry state. No daemons → nothing happens.

When the daemon counter is due and memory is present:

1. `_outage_notify(round_, daemons)` (see below).
2. For each daemon `_launch`:
   - `_check`: `name` must match `[a-z0-9_]+`, `module` a dotted identifier, else `ValueError`.
   - Skip if `daemon.lock` is held (`locks.occupied`) — one run at a time.
   - `_start_enter`: append `daemon_run.line("Start")` to `<log_folder>/_<name>.log`, rotating it
     first (`machine.log_max_mb`, `machine.log_archive`).
   - `processes.start_command(module, extra_addon=...)`: `uv run --quiet --no-dev --project <code>
     [--extra <addon>] python -X utf8 -m <module>` if env `UV` is set, else
     `<sys.executable> -X utf8 -m <module>`.
   - Environment: `VBKB_LOG_FILE` (daemon log), `VBKB_DAEMON_CONFIG` (config path),
     `VBKB_ADDON_PATHS` (the valid folders of `features.addon_paths`, so that a module from there
     loads in the fresh process), `VBKB_DAEMON_LOCK` (if a lock).
   - `processes.detached(command, work_dir=processes.code_folder(), environment=...)`: no window,
     stdin/stdout/stderr to DEVNULL, new process group (Windows) / new session; returns pid.
   - Log `"Daemon <name> (add-on <addon>) started, process <pid>"`.
   - Any error costs only this daemon; an error in the kick-off as a whole costs this tick.

Inside the daemon process the add-on's module calls `daemon_run.execute(tasks)`:
takes the lock from `VBKB_DAEMON_LOCK` (if it is held: writes `"already running (<holder>)"`,
returns 0), runs `tasks()`, on exception writes `"Work aborted (<Type>: <text>)"` + traceback at
level `ERROR` and returns 1; `finally` writes the end mark (`End`, also in the "already running"
case) and releases the lock. Without `VBKB_LOG_FILE` the lines go to the process log.
`daemon_run.config()` returns the config path from `VBKB_DAEMON_CONFIG` (`None` if not started by
the tick). The daemon does one pass and exits; the next due tick starts it again. Channel logic:
[questions-on-the-road.md](questions-on-the-road.md).

### Outage detection ("like systemd", `daemon_run.outage`)

Only for daemons with a `lock`. Marks are lines in the current `_<name>.log` matching
`YYYY-MM-DD HH:MM:SS,mmm INFO vbkb.flows.daemon_run: (Start|End)` (`_MARK`); lines written by the
daemon's own code do not count. Rotated-away content is not consulted. "Open Starts" are the
`Start` marks after the last `End` (`_open_starts`); they are *overdue* once the oldest of them is
older than `CRASH_GRACE` (300 s), because the tick writes `Start` before the process has started
and taken the lock.

| Lock | Condition | Result |
|---|---|---|
| held | holder time (`"<pid> <time>"` in lock file) older than `times.daemon_stuck_min` | `Type.STUCK`, `since` |
| held | at least two open Starts, overdue (previous run never ended) | `Type.CRASHED` |
| held | otherwise | `None` (running normally) |
| free | open Start, overdue | `Type.CRASHED` |
| free | otherwise | `None` |

The OS releases the lock when the process dies, so a crash shows as "free lock + Start without
End". `_outage_notify` collects one line per dropped-out daemon (wording `daemon.stuck` /
`daemon.crashed`, English: `"Add-on {addon}: daemon {daemon} stuck since {time}"`,
`"Add-on {addon}: daemon {daemon} crashed"`; fault title key `fault.daemon`; daemons whose name
fails the `[a-z0-9_]+` check are skipped) and opens/updates one fault
`process=Process.SERVICE, trigger=FaultTrigger.DAEMON`; no lines → `faults.close`. Add-ons never
write faults of process `system` themselves. There is no restart logic: the daemon is relaunched by
the normal tick anyway (crash) or not while its lock is held (stuck). Errors in this check are
logged (`"Daemon outage not checked (...)"`) and the daemons start anyway.

## Notices tick (`_NotifyTick`)

- `launch(first)`: only if `first.enabled("notices")`; runs `once()` synchronously, then thread
  `"notify tick"` loops `while not halt.wait(interval): once()`.
- `once()`: re-reads config (`module_directory.for_round`), updates interval from `times.tick_s`,
  returns if memory is missing, else `feedback.tick(feedback.target(round_, now=now),
  inbox_location=location.inbox, now=now,
  retain=timedelta(days=features.notices.retain_days))`. Errors → warning `"Notice tick skipped: ..."`.
- The thread is independent of the round, so notices stay fresh while a long case is being read.
- `after_round(round_)`: the loop also calls `once()` after every round, before an awake hold ends. After
  waking, the machine may fall asleep again before the thread gets its turn; the entries are then valid
  until after the next planned wake time. A lock lets only one tick run at a time.
- Details of the notice board: [faults-and-alerts.md](faults-and-alerts.md).

## Staying awake and waking

vbkb only ever holds the machine awake; it never sends it to sleep. When an unheld machine sleeps
is up to the idle setting of the operating system.

### Two modes of operation

- **Energy saving mode**: all seven weekdays are in `times.rest_days` (`time_rule.energy_saving`).
  The quiet window is then open around the clock: no work waits for the night except archived cases
  with hours of their own (`times.legacy_window_*`), the sweep is due 20 h after the last one
  (`SWEEP_INTERVAL`), the machine may sleep in between, and the wake plan applies.
- **Continuous operation**: anything else. There is no wake plan.

### Who holds the machine awake

`processes.awake_held()` is the hold: nested-counted per process, only the outermost block takes and
releases it.

- **Windows**: `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`, on exit
  `ES_CONTINUOUS`.
- **Linux**: a lock process `systemd-inhibit --what=idle --mode=block … cat` (`IDLE_LOCK_COMMAND`).
  It ends with the vbkb process, however that ends.

On both systems a hold that cannot be taken is a warning in the log (one until it works again) and
the work goes on without; one that cannot be released is a warning too.

Two layers use it. First, the long-lived loops of the service and the AI process decide with
`awake.Awake.decide` before every round and at every step of the pause (rule:
`time_rule.stay_awake`):

| Situation | Held by the loop |
|---|---|
| Windows, continuous operation (`processes.held_in_continuous_operation`) | throughout, without a gap |
| energy saving mode, and Linux in either mode | the first round after the start or after waking, with those that follow it without a pause; in the service also as long as the afterglow runs; in the AI process the pause and the next round after a round that got work done |

**Afterglow** (`service._Afterglow`): `times.afterglow_min` minutes from the end of the latest
finished add-on attempt in the ledger (for instance an answered message), so that a follow-up
question finds the machine awake. Looking for messages without finding any is no attempt and does
not prolong it.

Second, the places that work hold the machine themselves, only once there is something to do:

| Work | Held from – to | Code |
|---|---|---|
| sweep | the whole run | `flows/run.py` `_Cycle.work` |
| poll | from due cases found to the end of the byproducts | same |
| read by hand (`vbkb run --case`) | the whole run | `flows/run.py` |
| deep-scan and dossier requests | while pending requests are served | `flows/requests.py` |
| AI round | from the first item really worked on | `flows/ai_round.py` |
| messages of a channel | once messages have come in | `addons/questions/watcher.py` `cycle` |
| night reconcile | the whole run | `flows/reconcile.py` `running` |

### Pause and noticing a wake-up

`Awake.pause` waits with `clock.sleep_until` against the wall clock. A step is `times.daemon_s`, at
most 60 s: Windows puts a machine woken by a timer back to sleep after about two minutes without
user input, so the waking has to be noticed before that. Two signs count as "woke"; both end the
pause, the next round follows at once and is held:

- the gap between two steps is longer than twice the step and than `clock.SLEPT_MIN_S` (120 s);
- a planned wake time remembered in the process has passed (`Awake.wake_passed`; only in energy
  saving mode with waking set up). It is also checked before every round, because the machine may
  have slept in a part of a round that was not held.

### Wake plan

`time_rule.wake_times` is the only calculation of the wake times: full hours per weekday, from three
distances in hours (`0` = never wake in this range; each range counts from its start, as long as
before its end):

| Range | Distance | Hours |
|---|---|---|
| working days | `times.wake_every_h` (2) | `times.wake_window_start` (8) to `times.wake_window_end` (20); equal = around the clock |
| free days = `times.legacy_rest_days` (Saturday, Sunday) | `times.wake_free_day_every_h` (2) | the same window |
| night, every day | `times.wake_night_every_h` (6) | `times.legacy_window_start` to `_end`; if these are equal, `times.quiet_window_start` to `_end` (22 to 6); if those are equal too, no waking at night |

With the defaults every day has 04, 08, 10, 12, 14, 16, 18 and 22 o'clock. A window over midnight
belongs to the day it starts on. Holidays are not known to the plan.

`vbkb wake-times` prints it, one line per weekday with wake times (`Mon 04:00 08:00 …`, weekdays
always English because the setup scripts read them). Without a plan (continuous operation, all
distances 0) standard output stays empty, the reason goes to the error output and the exit code is
0; 1 = config missing or unreadable, 2 = wrong call.

### The waker

The setup turns the plan into `vbkb-wake`. It keeps the times of the last setup: after a change of a
setting in `time_rule.WAKE_KEYS` (`times.rest_days`, `times.wake_*`, `times.legacy_*`,
`times.quiet_window_*`) **run the setup again**; `vbkb set` and the admin interface say so. Without a plan the setup takes
`vbkb-wake` out; if the plan cannot be read, a present one stays.

- **Linux**: `vbkb-wake.timer` and `vbkb-wake.service` in `~/.config/systemd/user/`, beside the other
  units. The timer has one `OnCalendar` line per time of day with its weekdays, and
  `WakeSystem=true`; a missed time is not made up. The service unit is short on purpose
  (`Type=oneshot`, `systemctl --user start --no-block vbkb-service.service`), because a timer is
  armed again only once its unit has ended. If systemd refuses the timer (usually the right
  `CAP_WAKE_ALARM` or a suitable clock is missing), the setup says so, renames both files to
  `*.refused` and carries on.
- **Windows**: the scheduled task `vbkb-wake` with one weekly trigger per time of day and
  `WakeToRun`. It starts the same as `vbkb-service`, with `MultipleInstances Parallel` so that no
  wake trigger is dropped; the lock keeps a second service out. The setup then reads the power
  options (`Test-WakeTimer`, `powercfg`, read only) and says whether Windows may wake the computer;
  it changes none of them.

`processes.wake_set_up()` tells the program whether to count on waking: on Windows always, on Linux
if any `vbkb-wake*.timer` lies in `~/.config/systemd/user` (`WAKE_TIMERS`), of whichever area. The waker starts the service only; a running
service or AI process notices the waking by itself (see above).

## Locks, files and ledger tables touched

| Item | Path | Who |
|---|---|---|
| Service lock | `<work_dir>/running/service.lock` | `service.launch` (`locks.take`, held for life) |
| Daemon locks | `<work_dir>/running/channel_mail.lock`, `.../channel_telegram.lock` | daemon process via `daemon_run.execute`; tick only probes (`locks.occupied`) |
| AI process lock | `ai_round.lock_file(work_dir)` | only probed by heartbeat (`ai_condition`) |
| Service log | `<log_folder>/_service.log` | service |
| Starter log | `<log_folder>/_service_start.log` | setup starter script, via `VBKB_LOG_FILE` |
| Daemon logs | `<log_folder>/_<name>.log` | "Start" by tick, rest + end mark by daemon |
| Heartbeat | `<inbox>/_pulse.json` | tick, only writer |
| State | `<memory>/<dossier.web_folder>/_state.js` | tick, only writer |
| AI quota page | `<memory>/<dossier.web_folder>/<web_output.AI_PAGE>` | tick, only with `load` |
| Ledger (system log) | `ledger.open_ledger(log_folder)` | faults `PRECHECK`, `ROUND`, `DAEMON` (process `SERVICE`); reads `RUN_BEGIN`/`RUN_FINISH` events, attempts |

Lock mechanics (`vbkb/base/locks.py`): OS file locks (Windows: one byte at offset `LOCK_PLACE` =
2^30 via `msvcrt.locking`; else `flock`), released by the OS on process death; `take` creates a
missing folder of the lock file. Lock file content
`"<pid> <time>"` is diagnostic only; a leftover file means nothing. `take` never waits and returns
`None` also if this same process already holds it.

## Settings that steer it

| Key | Default | Effect |
|---|---|---|
| `times.tick_s` | 300 | pause between rounds; heartbeat interval; notices tick interval; `alarm_min` |
| `times.daemon_s` | 60 | interval between two starts of the add-on daemons; step of the pause (at most 60 s) |
| `times.daemon_stuck_min` | 60 | lock held longer → daemon `STUCK` |
| `times.incident_days` | 7 | how long fixed incidents stay in `_state.js` |
| `times.quiet_window_start` / `_end`, `times.rest_days` | 22 / 6, `[5, 6]` | sweep window; echoed in `_pulse.json` `window`; all seven rest days = energy saving mode |
| `times.afterglow_min` | 15 | how long the service holds the machine after the last add-on attempt; no effect under Windows in continuous operation |
| `times.wake_*`, `times.legacy_*` | see [Wake plan](#wake-plan) | wake times in energy saving mode |
| `machine.log_max_mb` | 20 | rotation size of `_service.log` and daemon logs |
| `machine.log_archive` | `""` (= log folder) | where rotated logs go |
| `suspicion.last`, `suspicion.share_percent` | 1000, 2.0 | encryption suspicion check per round |
| `features.notices.retain_days` | 7 | notices tick retention |
| feature `notices` | — | notices thread on/off (at start) |
| `ai.connector`, `ai.quota` | — | connector (with the quota calculator) for alert, `ai_condition`, AI quota page |
| `dossier.web_folder` | — | location of `_state.js` and pages |
| `language` | — | wording language per round |

Defaults: `vbkb/config/registry.py`. See [config-and-addons.md](config-and-addons.md).

## Role of the external task scheduler

The Python code knows no scheduler. Setup puts it in place:

- **Windows** (`vbkb_setup.ps1`, `Register-VbkbTask`): task `"vbkb-service"`,
  triggers at logon of the user **and** every `$TickMinutes` (= 15) minutes; settings
  `-MultipleInstances IgnoreNew`, no execution time limit, runs on battery. Action:
  `conhost.exe --headless powershell.exe ... vbkb_setup.ps1 -Run Service [-Config ...]` (no
  window), which writes `"Start by the task: ..."` to `_service_start.log`, waits up to
  `-WaitSeconds` (default 600) for `machine.memory`, sets `VBKB_LOG_FILE` and calls
  `vbkb.cmd service`.
- **Linux** (`vbkb_setup.sh`): user units `vbkb-service.service` (`Type=simple`) +
  `vbkb-service.timer` (`OnBootSec=1min`, `OnUnitActiveSec=15min`); the timer starts no second
  instance while it runs. The unit calls `vbkb_setup.sh --run service [--config ...]`, which logs
  `"Start by the unit: ..."` to `_service_start.log`, waits up to `--wait-seconds` (default 600)
  for `machine.memory`, sets `VBKB_LOG_FILE` and calls `vbkb.sh service`. The unit itself has no
  `systemd-inhibit` (the program holds the idle lock while it works); without linger the units run
  only while the user is logged in (setup ends with an error then).
- Both setups handle the same kinds: service, AI (`ai-run`), nightly reconcile (default
  04:30, not waiting for the memory; a missed time is made up, it wakes nothing by itself), the
  regular structure test (05:45) and permissions check (05:30), which end at once unless switched
  on and due ([reconcile.md](reconcile.md#regular-checks)), plus
  `vbkb-wake` in energy saving mode ([The waker](#the-waker)). If the log folder is missing or the
  config unreadable, the start log goes to a default folder (`<home>/vbkb-logs`); the log folder
  itself is never created at a start, only by the setup.

Effect: if the service crashed, the next scheduler trigger (≤ 15 min) starts it again; if it runs,
the extra start either is suppressed by the scheduler or ends at once with `OCCUPIED` (exit 0).
The same pattern is used for `vbkb ai-run` ([ai-round.md](ai-round.md)); nightly `reconcile` is a
separate daily task ([reconcile.md](reconcile.md)).

### Areas

Several memories on one scan computer that must not know of each other: one code folder, one scan
user, and per area a config, memory, work folder, log folder and processes of its own. The Python
code knows no areas; each process gets its config by `--config`. Only the setup scripts and the
permissions check see several.

- **Set up**: `./vbkb_setup.sh --setup --area NAME --config FILE`, Windows `vbkb_setup.ps1 -Setup
  -Area NAME -Config FILE`. Tasks/units are then called `vbkb-service-NAME`, `vbkb-ai-NAME`,
  `vbkb-reconcile-NAME`, `vbkb-structure-NAME`, `vbkb-wake-NAME`. Name: `A-Z a-z 0-9 _ -`, at most
  61 characters, the first a letter or digit; names that differ only in upper and lower case count as
  the same. Without the switch it is the area without a name (`vbkb-service` …).
- **`vbkb-permissions` exists once** per code folder and never carries a name: at every start it
  collects the configs of all areas from the tasks/units, the area without a name first, then
  alphabetically.
- **Another config** under a name that is already set up is refused; first `--remove` with that
  area, then the setup. Forgetting `--area` means the area without a name: with none
  there it is set up in addition, unless another area already uses this config; with one there
  another config is refused, and without `--config` only that first area is set up again.
- **The config of another area** is refused too, also when it is only the usual place because
  `--config` is missing: two areas on one config would block each other. Only areas with a service
  task/unit of this code folder count. To rename an area, first remove it, then set it up under the
  new name. Windows compares the path as written, Linux resolves links. An update does not check
  this.
- **Refused locations**: a log folder below a volume, even below a locked folder of it; a volume that
  is the memory or lies in it; work and log folder on the network. The memory may lie on a volume.
- **Remove**: `--remove --area NAME` / `-Remove -Area NAME` stops the programs of this area and takes
  out its tasks/units; config, memory, work and log folder stay. The permissions task, and under
  Linux the command `vbkb` in `~/.local/bin`, go with the last area. Windows waits up to
  `-WaitSeconds` and names what still runs. With several areas a call that also names `--config` is
  refused before anything stops if that is not the config of the area meant, or if this area is not
  set up; the message lists the areas with their configs. At the end it prints the switches that set
  the area up again, with its name and, if its tasks/units name one, its config.
- **By hand** every command needs the config of the area (`--config FILE`, `vbkb check FILE`);
  without it the one in the usual place is used.
- **Shared by all areas**: the scan user with its login to the AI, the network drives and the
  computer. A quota calculator counts only the sessions of its own area.
- **Shared settings**: what is the same everywhere can stand once in `_Config/shared.json`, which the
  config of each area names with `"base": "../shared.json"`; its own values win
  ([config-and-addons.md](config-and-addons.md#how-loadload-validates)). `vbkb set` and `vbkb admin`
  write only the file they are called with, so a value for all areas is set with `--config` and the
  shared file. Which settings belong there: skill `vbkb-setup`, "Settings shared by several areas".
  The shared file lies in another folder than the configs, so no backup of the admin interface holds
  it.

## Update by script

`vbkb_setup.ps1 -Update [-Commit SHA] [-Extra NAME ...] [-DryRun]` (`Invoke-Update`) and
`vbkb_setup.sh --update [--commit SHA] [--extra NAME ...] [--dry-run]` (`do_update`) bring the code
folder to another state and restart what runs. The code folder has to be a git clone of its own.

1. **Checks**, before anything is touched: `git` and `uv` on the PATH, no changes in the clone,
   `git fetch --tags`, target found, tasks/units belong to this code folder, locations fine (an
   unreadable config stops nothing), on Linux linger on. If one fails, nothing has changed (exit 1).
2. **Target**: the newest release tag (no pre-releases) or exactly the named commit.
   Already there or newer without a named commit: nothing happens. Already on the *named* commit:
   the code stays and only the setup is renewed between stop and start (for changed add-ons;
   with `-Extra` / `--extra` also `uv sync`).
   Extras: the installed ones, unless named; config path and time of the reconcile come from the
   present tasks/units.
3. **Stop** the tasks/units and wait until nothing of this installation runs any more, at most
   `-WaitSeconds` / `--wait-seconds` (600). Windows sends a Ctrl+C and kills no process; on Linux
   systemd kills what has not ended 90 s after the stop (its default).
4. `git checkout --detach <target>`, `uv sync --frozen [--extra …]`.
5. **Setup with the new script** in a process of its own (`VBKB_SETUP_HOLD`: it leaves the starting
   to the update); it also renews the docs in the memory and `vbkb-wake`.
6. **Start** as before: what was switched off stays off, except the regular checks (`vbkb-structure`,
   `vbkb-permissions`): they are always switched on, their settings decide.

**Several areas** are updated together: everything is stopped once, then step 5 runs per area with
its own config and time. If it fails for one, for example because its config is unreadable, all go
back to the old state. `--area` is refused, and with several areas also `--config` and
`--reconcile-at`.

**Way back**: if a step fails or Ctrl+C comes, before step 4 only the tasks/units start again;
after that the old state returns by itself (code, extras, task definitions or unit files, start),
exit 1 with the reason. Docs the new setup has already put into the memory stay; `vbkb docs` brings
back the old ones. If the way back fails too, the script prints the steps by hand. If the update
itself is killed, the tasks/timers stay off until the setup runs again; a later update points that
out. `-DryRun` / `--dry-run` only fetches and shows target, extras and steps.

## Failure behavior

| Failure | Behavior |
|---|---|
| Config/locations missing at start | `IMPOSSIBLE`, exit 1, nothing locked |
| Lock held | `OCCUPIED`, exit 0 |
| Config broken in a round | fault `PRECHECK`, no heartbeat this round, pause with last `tick_s` |
| Start check findings | fault `PRECHECK`, daemons + alert + heartbeat still run, no reading |
| Requests / findings / alert error | only that step skipped, log line |
| Sweep/poll failed or program error in round | fault `ROUND` (`"<ErrorType>: <text>"`); closed by next successful sweep/poll |
| `RunImpossible` in a round | caught as fault, service never ends on a round |
| Ledger unreadable | `_pulse.json` unchanged; `_state.js` names it; `_fault` falls back to the log only |
| Memory unreachable | no inbox creation, heartbeat/daemons stay due |
| Heartbeat file write fails | warning; listed as by-product incident in next `_state.js` |
| Daemon start error | only that daemon; tick error → only that tick |
| Daemon crash / hang | fault `DAEMON` via next due tick |
| Awake hold not taken or released by the loop | warning, the process goes on; next try at the next change from "not held" to "held" |
| Ledger unreadable for the afterglow | warning once per pause, the last known end counts |
| Ctrl+C / process crash | propagates; awake hold released, `finally` stops notices thread and releases lock (OS releases lock and awake hold on hard crash) |

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/flows/service.py` | start, lock, loop, when to pause, afterglow, round step order, fault `PRECHECK`/`ROUND`, notices thread |
| `vbkb/tasks/findings_intake.py`, `vbkb/storage/inbox.py` | findings step; what counts as lying in the inbox (`pending`) |
| `vbkb/flows/awake.py` (`Awake`) | awake hold and pause of the service and the AI process, noticing a wake-up |
| `vbkb/rules/time_rule.py` | energy saving mode, awake rule, wake plan |
| `vbkb/base/clock.py` | pause by the wall clock, limits for "slept" and for a step |
| `vbkb/flows/tick.py` | tick counters, heartbeat orchestration and AI part, daemon launch, fault `DAEMON` |
| `vbkb/flows/daemon_run.py` | daemon-side helper (`execute`), Start/End marks, outage rules, env variable names |
| `vbkb/tasks/heartbeat.py` | content of `_pulse.json` / `_state.js`, `alarm_min`, `ai_condition` |
| `vbkb/storage/pulse.py`, `vbkb/storage/web_folder.py` | file format/writing of `_pulse.json` / `_state.js` |
| `vbkb/base/locks.py` | lock primitive |
| `vbkb/base/processes.py` | detached start, start command (`uv`), keep-awake per system, whether waking is set up |
| `vbkb/domain/__init__.py` (`Daemon`) | daemon contract for add-ons |
| `vbkb/config/module_directory.py` | which add-on daemons exist |
| `vbkb/cli/__init__.py` (`service_launch`, `wake_times_display`) | CLI wrapper, exit codes; output of `vbkb wake-times` |
| `vbkb/render/wording/*.py` | texts `service.*`, `daemon.*`, `heartbeat.*` |
| `vbkb_setup.ps1`, `vbkb_setup.sh` | scheduler triggers, restart cadence, memory wait, `vbkb-wake`, update and way back |

## Related docs

- [overview.md](overview.md) — overall flow
- [ingest.md](ingest.md) — sweep, poll, `run.traverse`
- [requests.md](requests.md) — deep scan and dossier requests, findings of the workstations
- [ai-round.md](ai-round.md) — the separate AI process, its lock
- [faults-and-alerts.md](faults-and-alerts.md) — faults, alert, notices
- [data-and-storage.md](data-and-storage.md) — ledger, heartbeat formats
- [config-and-addons.md](config-and-addons.md) — settings, extension point
- [admin-interface.md](admin-interface.md) — `vbkb admin`: sign of life, wake plan, settings (not part of the service)
- [questions-on-the-road.md](questions-on-the-road.md) — mail/Telegram daemons
- [reconcile.md](reconcile.md) — nightly reconcile task
