# Service, tick and add-on daemons

## Purpose

`vbkb service` is the long-lived process of the scan computer. It holds one lock, keeps the
machine awake, and runs **round after round** until the process ends: start check, alert, add-on
daemons, requests, reading (sweep or poll, plus full text), encryption suspicion, heartbeat. Beside
the rounds a thread renews the notice board ("notices tick"). The service never schedules itself:
an external task scheduler starts it repeatedly; the lock makes every start after the first a
no-op, which doubles as "restart after crash".

The work done inside a round (ingest, deep scan, requests, alert, notices) is documented elsewhere;
this file covers the process frame, the tick, the heartbeat files and the add-on daemons.

## Entry points

| What | Where |
|---|---|
| CLI command `vbkb service [--config PATH]` | `vbkb/cli/__init__.py` → `service_launch`; registered as `"service"` in the command table |
| Service start | `vbkb/flows/service.py` → `launch(config, *, daemons=(), load=None, rounds=None)` |
| One round | `vbkb/flows/service.py` → `run_round(start, tick_)` → `_Round.expire()` → `_Round.steps()` |
| Tick (heartbeat + daemons) | `vbkb/flows/tick.py` → class `Tick` (`checkmark`, `heartbeat`, `daemons`) |
| Daemon process helper | `vbkb/flows/daemon_run.py` → `execute(tasks)`, `config()` |
| Outage detection | `vbkb/flows/daemon_run.py` → `outage(daemon, log_file, *, now, limit)` |
| Heartbeat content | `vbkb/tasks/heartbeat.py` → `pulse_write`, `pulse_content`, `state_write`, `ai_condition` |
| `_pulse.json` writer | `vbkb/storage/pulse.py` → `write(inbox, content)` |
| `_state.js` writer | `vbkb/storage/web_folder.py` → `state_write(web, content)` |
| Locks | `vbkb/base/locks.py` → `take`, `release`, `holder`, `occupied` |
| Keep awake, detached start | `vbkb/base/processes.py` → `awake_held`, `detached`, `start_command`, `code_folder` |
| Starter scripts | `vbkb.cmd` (Windows), `vbkb.sh` (Linux): both run `python -P -X utf8 -m vbkb.cli <command>` with `PYTHONPATH` = code folder (Windows also `.venv\Lib\site-packages`); the Python is the venv's base Python (Windows, `home` in the venv config file pyvenv.cfg) or `.venv/bin/python` (Linux), else one that `uv python find --no-project` returns; none found → exit 3. Return value passes through. |
| External scheduler setup | `vbkb_setup.ps1` (Windows task scheduler), `vbkb_setup.sh` (systemd user units) |

`service_launch` calls `_start_part()` first (`log.from_environment()` redirects output to the file
in `VBKB_LOG_FILE` if the starter set one, e.g. `_service_start.log`; then `log.setup()`), resolves
the config (`_config`: `--config` or `locations.config_default()`), then
`service.launch(config, load=ai_connector)`. `ai_connector(name)` is `module_directory.connector(name)`.
Exit code: `1` only for `Outcome.IMPOSSIBLE`; `0` for `FINISH` and `OCCUPIED` (already running is
harmless).

Processes involved:

- **service process** (`vbkb service` = `python -m vbkb.cli service` via the starter script), main thread = round loop.
- **thread `"notify tick"`** (`NOTIFY_TICK`) inside the service, daemon thread.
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
    D -->|Lock| E["processes.awake_held()"]
    E --> F["_NotifyTick.launch (feature notices)"]
    F --> G["tick.Tick(daemons, load)"]
    G --> H["run_round"]
    H --> I{"result.pause?"}
    I -->|yes| J["clock.sleep(times.tick_s)"]
    I -->|"no (full text hit BUDGET)"| H
    J --> H
    H -.->|"rounds limit reached / Ctrl+C / crash"| K["notify_tick.stop, locks.release"]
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
4. Under `processes.awake_held()`: log `"Service started (config ...)"`, `_NotifyTick.launch(first)`,
   build `tick.Tick(daemons=(*daemons, *directory.daemons), load=load)`, `_Loop(...).running(rounds)`.
5. `finally`: `notify_tick.stop()` (joins at most `NOTIFY_TICK_END_S` = 30 s), `locks.release(lock)`.
   Wake state is released by the context manager. Result `FINISH`, notice `service.finished`.

`rounds` (int) only for trials/tests; without it the loop never returns. Note: daemons are fixed
at start (`directory.daemons`); switching an add-on on/off needs a service restart. Same for the
notices tick: started only if `notices` was enabled at start.

### Loop (`_Loop.running`)

- Calls `run_round(start, tick)` forever; collects `Round` results only when `rounds` is given.
- Pause = `times.tick_s` read via `module_directory.for_round(start)`; if the config is unreadable
  the last good value is used (`_Loop.last`).
- No pause when the full text ended with reason `deep_scan_trace.BUDGET` (work still open).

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
    R5 --> R6["checkmark = tick.checkmark(round)"]
    R6 --> R7["requests: deep_scan_trace.request_serve, requests.dossier_serve"]
    R7 --> R8{"time_rule.sweep_due?"}
    R8 -->|yes| R9["run.traverse(run_type=sweep)"]
    R8 -->|no| R10["deep_scan_trace.full_text, then run.traverse(run_type=poll)"]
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
7. `checkmark = tick.checkmark(round_)` — the `meanwhile` callback handed to long runs.
8. `requests`: `deep_scan_trace.request_serve(..., service=True, meanwhile=checkmark)` and
   `requests.dossier_serve(...)`, each guarded separately.
9. `read`: last sweep from ledger events `RUN_FINISH` (`time_rule.last_sweep`);
   if `time_rule.sweep_due(now, deep_scan_trace.rest(round_), last)` → sweep only; else
   `full_text_read` (guarded) then poll. `run.traverse(round_, run_type, process=SERVICE,
   meanwhile=checkmark)`. `FINISHED` closes fault `ROUND`; `FAILED`/`IMPOSSIBLE` opens it with
   `_iteration_text` (last traceback line or the run notice). If ingest is occupied (manual
   `vbkb run`), the run returns without failing and no fault is raised.
10. `faults.suspicion_check(book, last=suspicion.last, share_percent=suspicion.share_percent)`.
11. `expire`: any `Exception`/`RunImpossible` escaping `steps` → fault `ROUND`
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

Details of steps 8–10: [requests.md](requests.md), [ingest.md](ingest.md),
[deep-scan.md](deep-scan.md), [faults-and-alerts.md](faults-and-alerts.md).

## The tick (`vbkb/flows/tick.py`)

A `Tick` lives for the whole process. It has two `_Counter`s (monotonic clock): `_heartbeat` and
`_daemons`, each due when `times.tick_s` has passed since its last firing (or never fired). The
interval is re-read from the round settings on each call. `_lock` guards the counters,
`_write` serializes heartbeat writing.

`checkmark(round_)` returns `meanwhile()` = `heartbeat(round_)` + `daemons(round_)`. Long runs
(sweep, poll, deep scan, full text, requests) call it per case, so heartbeat and daemons keep
their rhythm during hours-long runs.

Both parts require `locations.compose(round_).memory.is_dir()`; if memory is missing, the counter is
**not** advanced, so the tick stays due and fires at the next call.

```mermaid
sequenceDiagram
    participant L as Round loop (main thread)
    participant R as run.traverse / deep scan
    participant T as Tick
    participant D as Daemon process
    L->>T: daemons(round) (step 4)
    T->>T: _outage_notify (fault DAEMON open/close)
    T->>D: processes.detached(python -m module, env)
    L->>R: traverse(meanwhile=checkmark)
    loop per case
        R->>T: meanwhile()
        T->>T: heartbeat if due
        T->>D: daemons if due and lock free
    end
    L->>T: heartbeat(immediately=True)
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
   `web_output.overview_write(..., with_lists=False, ai=ai)` to restore page and home card.
3. `_state.js` in the web folder — `heartbeat.state_write(round_, now, by_products=log.failure_by_products())`,
   then `log.forget_by_products()` (only reached if the state write succeeded).

The service is the **only writer** of both files; no lock, atomic whole-file replace, recomputed
from ledger + config + time each time (no remembered state).

`_pulse.json` (`vbkb/tasks/heartbeat.py` → `pulse_content`) keys: `base_scan`, `deep_scan`
(last error-free run per trace, missing if none: `time`, `process` = case count; base scan = run types
`case`/`sweep`/`poll`, deep scan = `deep_scan`), `window` (`start`, `end` as `"HH:00"`,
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

`alarm_min = ceil(ALARM_TICKS * times.tick_s / 60)`, `ALARM_TICKS = 6`: a consumer (start page,
workstation skills) treats a heartbeat older than six ticks as "service down". This is the only
outage detection for the **service itself**; no process watches it.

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
     `VBKB_DAEMON_LOCK` (if a lock).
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
daemon's own code do not count. Rotated-away content is not consulted.

| Lock | Condition | Result |
|---|---|---|
| held | holder time (`"<pid> <time>"` in lock file) older than `times.daemon_stuck_min` | `Type.STUCK`, `since` |
| held | last two marks `[Start, Start]` (previous run never ended) | `Type.CRASHED` |
| held | otherwise | `None` (running normally) |
| free | last mark `Start` | `Type.CRASHED` |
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
  returns if memory is missing, else `feedback.tick(feedback.target(round_, service=True),
  inbox_location=location.inbox, now=clock.now(), active={RequestType.DEEP_SCAN: enabled("deep_scan")},
  retain=timedelta(days=features.notices.retain_days))`. Errors → warning `"Notice tick skipped: ..."`.
- Independent of the round, so notices stay fresh during a long deep scan.
- Details of the notice board: [faults-and-alerts.md](faults-and-alerts.md).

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

Keep-awake (`processes.awake_held`): Windows `SetThreadExecutionState(ES_CONTINUOUS |
ES_SYSTEM_REQUIRED)`, nested-counted; on exit `ES_CONTINUOUS`. Outside Windows it does nothing
(the Linux setup deliberately uses no `systemd-inhibit`).

## Settings that steer it

| Key | Default | Effect |
|---|---|---|
| `times.tick_s` | 300 | pause between rounds; heartbeat and daemon interval; notices tick interval; `alarm_min` |
| `times.daemon_stuck_min` | 60 | lock held longer → daemon `STUCK` |
| `times.incident_days` | 7 | how long fixed incidents stay in `_state.js` |
| `times.quiet_window_start` / `_end`, `times.rest_days` | — | sweep/full-text window; echoed in `_pulse.json` `window` |
| `machine.log_max_mb` | 20 | rotation size of `_service.log` and daemon logs |
| `machine.log_archive` | `""` (= log folder) | where rotated logs go |
| `suspicion.last`, `suspicion.share_percent` | 1000, 2.0 | encryption suspicion check per round |
| `features.notices.retain_days` | 7 | notices tick retention |
| feature `notices`, feature `deep_scan` | — | notices thread on/off (at start); deep-scan requests |
| `ai.connector`, `ai.quota` | — | connector (with the quota calculator) for alert, `ai_condition`, AI quota page |
| `dossier.web_folder` | — | location of `_state.js` and pages |
| `language` | — | wording language per round |

Defaults: `vbkb/config/registry.py`. See [config-and-addons.md](config-and-addons.md).

## Role of the external task scheduler

The Python code knows no scheduler. Setup puts it in place:

- **Windows** (`vbkb_setup.ps1`, `Register-VbkbTask`): task `"vbkb-service"`,
  triggers at logon of the user **and** every `$TickMinutes` (= 15) minutes; settings
  `-MultipleInstances IgnoreNew`, no execution time limit, runs on battery. Action:
  `powershell.exe ... vbkb_setup.ps1 -Run Service [-Config ...]`, which writes
  `"Start by the task: ..."` to `_service_start.log`, waits up to `-WaitSeconds` for
  `machine.memory`, sets `VBKB_LOG_FILE` and calls `vbkb.cmd service`.
- **Linux** (`vbkb_setup.sh`): user units `vbkb-service.service` (`Type=simple`) +
  `vbkb-service.timer` (`OnBootSec=1min`, `OnUnitActiveSec=15min`); the timer starts no second
  instance while it runs. The unit calls `vbkb_setup.sh --run service [--config ...]`, which logs
  `"Start by the unit: ..."` to `_service_start.log`, waits up to `--wait-seconds` (default 600)
  for `machine.memory`, sets `VBKB_LOG_FILE` and calls `vbkb.sh service`. No `systemd-inhibit`;
  without linger the units run only while the user is logged in (setup ends with an error then).
- Both setups handle the same three kinds: service, AI (`ai-run`), nightly reconcile (default
  04:30, not waiting for the memory). If the log folder is missing or the config unreadable, the
  start log goes to a default folder (`<home>/vbkb-logs`); the log folder itself is never created
  at a start, only by the setup.

Effect: if the service crashed, the next scheduler trigger (≤ 15 min) starts it again; if it runs,
the extra start either is suppressed by the scheduler or ends at once with `OCCUPIED` (exit 0).
The same pattern is used for `vbkb ai-run` ([ai-round.md](ai-round.md)); nightly `reconcile` is a
separate daily task ([reconcile.md](reconcile.md)).

## Failure behavior

| Failure | Behavior |
|---|---|
| Config/locations missing at start | `IMPOSSIBLE`, exit 1, nothing locked |
| Lock held | `OCCUPIED`, exit 0 |
| Config broken in a round | fault `PRECHECK`, no heartbeat this round, pause with last `tick_s` |
| Start check findings | fault `PRECHECK`, daemons + alert + heartbeat still run, no reading |
| Requests / full text / alert error | only that step skipped, log line |
| Sweep/poll failed or program error in round | fault `ROUND` (`"<ErrorType>: <text>"`); closed by next successful sweep/poll |
| `RunImpossible` in a round | caught as fault, service never ends on a round |
| Ledger unreadable | `_pulse.json` unchanged; `_state.js` names it; `_fault` falls back to the log only |
| Memory unreachable | no inbox creation, heartbeat/daemons stay due |
| Heartbeat file write fails | warning; listed as by-product incident in next `_state.js` |
| Daemon start error | only that daemon; tick error → only that tick |
| Daemon crash / hang | fault `DAEMON` via next due tick |
| Ctrl+C / process crash | propagates; `finally` stops notices thread and releases lock (OS releases lock on hard crash) |

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/flows/service.py` | start, lock, loop, pause rule, round step order, fault `PRECHECK`/`ROUND`, notices thread |
| `vbkb/flows/tick.py` | tick counters, heartbeat orchestration and AI part, daemon launch, fault `DAEMON` |
| `vbkb/flows/daemon_run.py` | daemon-side helper (`execute`), Start/End marks, outage rules, env variable names |
| `vbkb/tasks/heartbeat.py` | content of `_pulse.json` / `_state.js`, `alarm_min`, `ai_condition` |
| `vbkb/storage/pulse.py`, `vbkb/storage/web_folder.py` | file format/writing of `_pulse.json` / `_state.js` |
| `vbkb/base/locks.py` | lock primitive |
| `vbkb/base/processes.py` | detached start, start command (`uv`), keep-awake |
| `vbkb/domain/__init__.py` (`Daemon`) | daemon contract for add-ons |
| `vbkb/config/module_directory.py` | which add-on daemons exist |
| `vbkb/cli/__init__.py` (`service_launch`) | CLI wrapper, exit codes |
| `vbkb/render/wording/*.py` | texts `service.*`, `daemon.*`, `heartbeat.*` |
| `vbkb_setup.ps1`, `vbkb_setup.sh` | scheduler triggers, restart cadence, memory wait |

## Related docs

- [overview.md](overview.md) — overall flow
- [ingest.md](ingest.md) — sweep, poll, `run.traverse`
- [deep-scan.md](deep-scan.md) — deep-scan requests and full text
- [requests.md](requests.md) — inbox/dossier requests
- [ai-round.md](ai-round.md) — the separate AI process, its lock
- [faults-and-alerts.md](faults-and-alerts.md) — faults, alert, notices
- [data-and-storage.md](data-and-storage.md) — ledger, heartbeat formats
- [config-and-addons.md](config-and-addons.md) — settings, extension point
- [questions-on-the-road.md](questions-on-the-road.md) — mail/Telegram daemons
- [reconcile.md](reconcile.md) — nightly reconcile task
