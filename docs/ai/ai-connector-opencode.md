# AI connector: opencode

Package `vbkb/addons/ai_opencode/`. The default connector (`ai.connector = "opencode"`). It
reaches the AI by running the program `opencode` with any model opencode knows: a paid provider
with an API key, a local model (e.g. Ollama) or a free one. It reports no limits; instead every
answer carries the cost of the session in dollars (`AiAnswer.cost`). Whether a session may start
is decided by a separate module, the quota calculator; this connector recommends `budget`
(`ai.quota = "budget"`, package `vbkb/addons/quota_budget/`, see
[quota-budget.md](quota-budget.md)).

The core never imports this package directly. It talks to it only through `domain.AiConnector`;
the module directory puts it together with the calculator (see
[ai-connector-claude.md](ai-connector-claude.md#the-connector-contract-domainaiconnector-vbkbdomain__init__py)
for the contract and `compose`). Nothing outside this package knows `opencode`, its command line,
its event format or its error types.

## Purpose and boundary

| Concern | Owner |
|---|---|
| Whether AI is on, which connector, which quota calculator | core: settings `ai.connector` (default `"opencode"`) and `ai.quota` (default `"budget"`), `vbkb/config/module_directory.py` `connector()`, `calculator()` |
| Choosing the connector, its setup questions | core: `vbkb ai-agent` (`vbkb/cli/__init__.py` `ai_agent`, list from `module_directory.connectors()`); connector: `questions.py` |
| Gate: ask, register running session, launch, deregister | core: `vbkb/tasks/ai_call.py` `call()` |
| Reading the output while the program runs, ending the process tree | core: `vbkb/base/processes.py` `run_observed` (the connector only gives the observer) |
| Starting `opencode`, run configuration per profile, parsing the events, mapping to error types, cost | connector: `call.py`, `output.py`, `__init__.py` |
| Program/model/free-model check, what can lift the write boundary from outside | connector: `check.py` |
| Whether a session may start, state of the budget, display text, command `vbkb ai-quota` | quota calculator `budget`: `vbkb/addons/quota_budget/`, see [quota-budget.md](quota-budget.md) |

## Entry points

- Loading: `module_directory.connector("opencode")` imports `vbkb.addons.ai_opencode` and reads
  `CONNECTOR`; `module_directory.connectors()` loads it on its own for the list of `vbkb ai-agent`.
- `CONNECTOR` is built at the bottom of `vbkb/addons/ai_opencode/__init__.py`:

```python
CONNECTOR = domain.AiConnector(
    name=defaults.NAME,  # "opencode"
    launch=launch,
    settings=defaults.SETTINGS,
    check=check.check,
    wording=wording.CATALOG,
    quota="budget",
    questions=questions.questions,
    admin_page=ADMIN_PAGE,
)
```

- `quota="budget"`: `vbkb ai-agent` writes `ai.quota = "budget"` when this connector is chosen
  instead of another.
- Label in the choice of `vbkb ai-agent`: `ai_opencode.agent_label` from its catalog
  ("opencode – any model: API key, local or free").
- `ADMIN_PAGE` puts its settings on the page `ai` of the admin interface (model for all tasks, model
  per task), shown only while it is chosen; name and sentence of the choice there are
  `admin.page.ai_opencode.title` and `.intro`. The page does not ask the setup questions of
  `vbkb ai-agent` ([admin-interface.md](admin-interface.md)).

The core call sites are the same as for every connector (table in
[ai-connector-claude.md](ai-connector-claude.md#entry-points)): `launch` only from
`vbkb/tasks/ai_call.py` `call()`, `check` from the overall check and the connector fault trigger;
`may_launch`, `display`, `levels`, `refusal` and `agents` come from the calculator. The connector holds no state in
memory and none on disk except the run folder during a session.

## Task types and profiles

Defined in `vbkb/addons/ai_opencode/defaults.py`, the same names as in the Claude connector
(see [ai-connector-claude.md](ai-connector-claude.md#task-types) for who sends which).
`SETTING_FROM` maps `refill` and `hello` to `initial_fill`; every other type has its own
setting (`OWN_SETTING`). An unknown task type is `ValueError` (`defaults.model`, `call.agent`).

| Task type | Profile (own agent) | Work dir |
|---|---|---|
| `initial_fill`, `update`, `refill` (`WITH_TOOL`) | dossier, `vbkb-file` | working copy of the dossier (`working_copy.folder`; without dossier `ValueError`) |
| `inquiry` (`ONLY_READ`) | read-only, `vbkb-inquiry` | `settings.start.memory` |
| `key_facts`, `documents`, `parties`, `calibration`, `hello`, `check` | no tools, `vbkb-plain` | `<work_dir>\running\ai\` |

Model: `defaults.model(settings, task_type)` = `ai_opencode.<type>.model` of the type whose
setting applies, else `ai_opencode.model`; written as opencode names it (`provider/model`). Every
default is empty: a model is never guessed, and without one no session of that type starts.

## Main flow: `launch`

```mermaid
flowchart TD
    A["ai_call.call(): may_launch said yes"] --> B["ai_ledger.login(): lock running/ai/N.lock"]
    B --> C["ai_opencode.launch(settings, job): dossier from job.dossier_id"]
    C --> D["call.launch(): model, work dir"]
    D --> E{"model entered?"}
    E -- no --> E1["environment, no_model (nothing started)"]
    E -- yes --> F{"program_find(ai_opencode.program)?"}
    F -- no --> F1["environment, program_missing"]
    F -- yes --> G["run folder running/ai/opencode-XXXX: opencode.json + empty config/"]
    G --> H["processes.run_observed(job on stdin, ai.deadline_s, observer=output.observe)"]
    H -- OSError --> H1["environment, start_failed"]
    H -- "ended / stopped / timed out" --> I["output.read(stdout): text, cut_off, cost, work, retry, error"]
    I --> J["classify(): answer or error type"]
    G -.-> R["run folder removed in finally"]
    J --> K["sent_kb added, return AiAnswer(model, cost, sent_kb)"]
    E1 --> K
    F1 --> K
    H1 --> K
    K --> L["compose: record of the calculator; ai_ledger.logout() in finally"]
```

Steps (`vbkb/addons/ai_opencode/__init__.py` `launch`):

1. The dossier ID comes from the job (`AiJob.dossier_id`, filled in by the gate; `None` for work
   without a dossier).
2. `call.launch(settings, job, dossier_id=job.dossier_id)` returns the `AiAnswer` (see below),
   always with `model` (the chosen one, `None` if none is entered) and `cost` if opencode reported
   one.
3. `sent_kb` = `text_quantity_kb()`: job bytes (UTF-8), plus the size of `core_documents.md` in
   the working copy for dossier sessions; ceil to KB. `OSError` while measuring → warning,
   `sent_kb=None`.
4. No `limits`: opencode reports none. The calculator counts with `cost`.

### Starting `opencode` (`vbkb/addons/ai_opencode/call.py`)

- `work_dir()` per profile (table above); computed first, so a dossier session without dossier
  is `ValueError` even without a model.
- No model → `environment` with reason `ai_opencode.reason.no_model`, nothing started.
- `processes.program_find(settings.value("ai_opencode.program"))`: a bare name is searched in
  PATH, a path (with `%VAR%` expanded) must exist as a file. Not found → `environment`,
  `program_missing`.
- `user_providers()`: from the user's global files (`$XDG_CONFIG_HOME/opencode`, else
  `~/.config/opencode`; `opencode.json`, then `opencode.jsonc`, JSONC comments and trailing
  commas removed by `without_comments`) only the keys `provider` and `providers` are taken,
  unchanged; the later file adds and wins per provider. Unreadable → warning in the log and no
  provider at all; missing → nothing.
- Run folder: `tempfile.mkdtemp(prefix="opencode-", dir=<work_dir>\running\ai\)`, in it the run
  configuration `opencode.json` and an empty folder `config\`. Removed in `finally`
  (`shutil.rmtree`, what stays is only a warning). Creating it fails → `environment`,
  `start_failed`.
- `processes.run_observed(command, deadline_s=ai.deadline_s, observer=output.observe,
  input_=job.text, work_dir=…, environment=…)`. The job goes through stdin (UTF-8), never the
  command line. `run_observed` hands every stdout line to the observer; a text from it ends the
  whole process tree at once. The deadline covers the whole tree and is reported as
  `timed_out`, not raised. `OSError` (also a vanished program) → `environment`, `start_failed`.

Command line (`command()`):
`opencode run --standalone --format json --model <model> --agent <vbkb-file|vbkb-inquiry|vbkb-plain>`.
`--standalone` gives every run its own server that ends with it; otherwise a background server
would keep the configuration of its first start.

Environment of the child (`environment()`), everything else inherited:

| Variable | Value | Why |
|---|---|---|
| `OPENCODE_CONFIG` | `<run folder>\opencode.json` | the run configuration |
| `XDG_CONFIG_HOME` | `<run folder>\config` (empty) | keeps the user's global configuration away (see below) |
| `OPENCODE_DISABLE_CLAUDE_CODE` | `1` | no `~/.claude/CLAUDE.md`, no `.claude` skills |
| `OPENCODE_DISABLE_PROJECT_CONFIG` | `1` | no project configuration from the work dir |
| `OPENCODE_DISABLE_AUTOUPDATE` | `1` | no update during a session |
| `OPENCODE_CONFIG_CONTENT`, `OPENCODE_CLI_CONFIG_CONTENT`, `OPENCODE_CONFIG_DIR` | `""` (`REMOVED`) | would outvote the run configuration; `base.processes` can only change a variable, not remove it, and opencode treats empty as not set |

Home folder and data folder (`HOME`/`USERPROFILE`, `XDG_DATA_HOME`) stay untouched: the login
data of opencode lie there.

Why an own, empty `XDG_CONFIG_HOME`: opencode mixes the rules of the global file into every run,
and rules the global file sets **per agent** come after ours and win (the last matching rule
wins). The global folder also brings `AGENTS.md`, `skills`, `instructions`, plugins and MCP servers
into every session (on the scan machine the setup writes a vbkb block into the admin's global
`AGENTS.md`; if the machine is a workstation too, also a field `skills` into the admin's global
`opencode.json`; neither may reach a dossier session). No switch of
opencode keeps them away, only moving the configuration folder. The providers are copied over so
a local or paid provider keeps working.

### Run configuration per profile (`run_config`, `rules`)

The file holds the copied providers, on top only "deny everything", and exactly one own agent of
the profile, mode `primary`. The real rules stand in that agent because only agent rules come
after every global entry. Rules are appended and the **last** matching one wins; paths are
absolute, `*` at the end also covers everything below. Never `ask` (the run would hang), never
`skills` or `instructions`.

```json
{
  "$schema": "https://opencode.ai/config.json",
  "provider": {"…": "copied from the user's global file"},
  "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
  "agents": {"vbkb-file": {"description": "vbkb file job", "mode": "primary", "permissions": ["…"]}}
}
```

| Profile | Agent rules, in order |
|---|---|
| dossier (`vbkb-file`) | `* * deny`; `read`, `glob`, `grep` `*` allow; `external_directory *` deny; `external_directory <memory>` and `<memory>\*` allow |
| read-only (`vbkb-inquiry`) | `* * deny`; `read`, `glob`, `grep` `*` allow; `external_directory *` deny |
| no tools (`vbkb-plain`) | `* * deny` |

Effect: a dossier session only reads, in its working copy (the work dir) and in the memory, and
reaches nothing else; its answer is the text of the session, it writes no file. `inquiry` only
reads in the memory; the rest gets no tool at all. `* deny` also blocks editing, shell, web
fetch/search, `skill`, sub-agents and questions to the user. Tools that are refused are not
offered to the model.

## Parsing the output (`vbkb/addons/ai_opencode/output.py`)

stdout is one JSON object per line with a string field `type`; other lines and broken objects are
skipped, nonsensical values become `None`, never an exception. Per step: `step_start`, `text` and
`tool_use` parts, `step_finish` with `part.reason` (`tool-calls` while tools run, `stop` at the
end) and `part.cost` in dollars. Provider problems come as `retry` (opencode would try again,
possibly after many minutes) and `error` (the run ends), each with `error.type`
(`provider.rate-limit`, `provider.transport`, `provider.no-route`, `provider.free-limit` …),
`error.message` and optional `error.status`.

`read(text)` → `Output(text, cut_off, cost, work, retry, error, events)`:

- `text`: the joined `text` parts of the last step if it ended with `stop`; `None` otherwise, also
  if the answer is cut off.
- `cut_off`: the `reason` word of a step that cut the answer off (e.g. a length limit): the last
  step ended with it, or an earlier step with text did and the AI went on by itself, so the last
  step holds only the rest. `tool-calls`, `error` and `unknown` never count; `None` otherwise.
- `cost`: sum of `step_finish.part.cost` over all steps; `None` if no step reported one.
- `work`: a `text`, `tool_use`, `step_finish` or `reasoning` event was seen.
- `retry`: the `error` of the first deciding `retry` (`retry_decision` not `None`).
- `error`: the `error` object of the first `error` event.

While the program runs, `observe(line)` returns a stop reason for the first deciding `retry`
(`retry_decision`): `provider.rate-limit` or status 402 → `quota`; `provider.transport` →
`environment`; any other `retry` → go on. Waiting for opencode's next attempt would only use up
the deadline.

## Mapping to error types (`call.classify`)

From the events, never from the exit code. `notice` = status and message of the error as it came
(`output.notice`), else its type. Checked in this order:

```mermaid
flowchart TD
    A{"deciding retry?"} -- "rate limit / 402" --> Q1["quota / limit"]
    A -- transport --> E1["environment / unreachable"]
    A -- no --> B{"error event?"}
    B -- "free-limit, 429 or 402" --> Q2["quota / limit"]
    B -- "401 / 403" --> E2["environment / login"]
    B -- no-route --> E3["environment / no_route"]
    B -- transport --> E4["environment / unreachable"]
    B -- "other, AI has worked" --> J1["job / error"]
    B -- "other, no work yet" --> E5["environment / error"]
    B -- no --> C{"timed out?"}
    C -- yes --> J2["job / deadline"]
    C -- no --> D{"text?"}
    D -- yes --> OK["AiAnswer(text, model, cost)"]
    D -- no --> F{"cut_off?"}
    F -- yes --> J3["job / cut_off"]
    F -- no --> E6["environment / no_answer (exit code, stderr)"]
```

A used-up free model sends no `retry` but at once an `error` `provider.free-limit` with status 429;
it is `quota` like a rate limit. Every answer, also an error, carries `model` and `cost` (what the
steps reported up to then). Reasons come from `wording` keys `ai_opencode.reason.*` in the
configured language (`no_model`, `program_missing`, `start_failed`, `limit`, `unreachable`,
`no_route`, `login`, `error`, `deadline`, `cut_off`, `no_answer`, `no_answer_notice`), cut to
`REASON_LENGTH = 300`; the program's message in it stays as it came.

## Check (`vbkb/addons/ai_opencode/check.py`)

`check(settings)` reads only, never starts `opencode`. `notices(settings, environ=, home=,
registry=, system=, linux_folder=)` takes the places as parameters, so tests pass invented ones.
Order and severity:

| Finding | Severity | Condition |
|---|---|---|
| program missing | fault | `processes.program_find(ai_opencode.program)` is `None` |
| no model | fault | a task type of `OWN_SETTING` has neither its own model nor `ai_opencode.model` (one text if all miss, else the list of types) |
| free model | warning | a used model contains `-free` (case-insensitive); text with `ai_opencode.free_hint` |
| central configuration | fault if it sets `permission`, `permissions`, `agent` or `agents`, else warning (also if unreadable) | Windows: `%ProgramData%\opencode\opencode.json(c)` and registry `HKLM\SOFTWARE\Policies\opencode`, value `Config` (read as JSON(C) content, `registry_config`, which reads through `base.processes.machine_registry` — the registry is touched only in the foundation); Linux: any file there, or the folder `/etc/opencode/` alone. opencode loads it after the run configuration, so it overrides it |
| overriding variables | warning | `OPENCODE_CONFIG_CONTENT` or `OPENCODE_CONFIG_DIR` set in this environment (the session clears them; other uses of opencode on the machine still see them) |
| user file unreadable | warning | `call.user_providers` gives a reason: its providers are not taken over |
| skills in `~/.agents/skills/` | warning | the folder exists: opencode loads it in every session; no switch and no own configuration folder keeps it away |

Limits of the boundary: a central (managed) configuration and `~/.agents/skills/` cannot be
shielded by the connector; `check` reports them. The merged rules at the real program
(`opencode debug agents`) are not checked (version 2).

## Setup questions (`questions`, `vbkb/addons/ai_opencode/questions.py`)

`questions(config_path, console) -> int`, called by `vbkb ai-agent` after the choice (also when
the choice did not change). `console` is a `domain.Console(ask, say)`.

1. Reads the config like `vbkb set` does: first `ai.connector`; another connector → "nothing
   written" (`ai_opencode.questions.not_chosen`), 1. Then the config with the keys of the
   connector, the calculator and the switched-on add-ons (`module_directory.directory`); the
   connector's keys come along even if no calculator fits.
2. The hint on free models (`ai_opencode.free_hint`), wrapped to lines of at most 80 columns:
   models with `-free` and free providers send the data to a third-party server, only for test
   data.
3. One question: the model for all task types (`ai_opencode.model`), the set value as default.
   Enter or end of input keeps it, also an empty one; an input that is not `provider/model`
   without spaces gets `ai_opencode.questions.invalid` and the same question again.
4. Only a change is written (`config.write.set_values`, reason `vbkb ai-agent`), then a line on
   changing it later (`vbkb set ai_opencode.model …`, per type `ai_opencode.<type>.model`).

Return: 0 done, 1 nothing written (config not readable, other connector, writing failed).

## Settings that steer it

Connector keys live under `ai_opencode.*` and are registered only when this connector is chosen
(generated references: `vbkb/addons/ai_opencode/config_reference.json`, Linux variant
`config_reference_linux.json`; do not edit by hand).

| Key | Default | Effect |
|---|---|---|
| `ai_opencode.model` | `""` | model for all task types (`provider/model`) |
| `ai_opencode.<type>.model` | `""` | overrides it for one type of `OWN_SETTING` (`initial_fill`, `update`, `key_facts`, `parties`, `calibration`, `documents`, `check`, `inquiry`) |
| `ai_opencode.program` | Windows `opencode`, Linux `%HOME%/.opencode/bin/opencode` | program path; under Linux the official installer puts it there, a path a service does not search |

Core keys used: `ai.connector`, `ai.deadline_s` (7200). Paths from `settings.start`: `memory`,
`work_dir`. See [config-and-addons.md](config-and-addons.md); the budget settings are in
[quota-budget.md](quota-budget.md).

## Locks and files touched

- Writes and removes per session `<work_dir>\running\ai\opencode-XXXX\` (`opencode.json`,
  `config\`); opencode may write into the latter during the run.
- Runs non-tool sessions in `<work_dir>\running\ai\`, dossier sessions in the dossier's working
  copy (reads `core_documents.md` size), `inquiry` in the memory.
- Reads the user's global `opencode.json(c)` (providers only) and, in `check`, the central
  configuration and the folder `~/.agents/skills/` (existence only).
- The calculator writes `<work_dir>\quota_budget.json` ([quota-budget.md](quota-budget.md)).

## Failure behavior

- No model, program missing, run folder or start fails → `environment`; nothing ran, `cost` empty.
- Rate limit, payment required or used-up free model → `quota`, the run is ended at the first
  such `retry` instead of waiting for opencode's own retry.
- Provider unreachable → `environment`, ended at the first such `retry`.
- Deadline or cut-off answer → `job` (counts as an attempt).
- Run folder not removable → warning; the next session takes a new one.
- The calculator raising in `record` → warning in the log; the answer still goes back unchanged.
- Unknown task type, dossier session without dossier → `ValueError` (programming error).

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/addons/ai_opencode/__init__.py` | `launch`, `CONNECTOR`, `ADMIN_PAGE`, text quantity |
| `vbkb/addons/ai_opencode/call.py` | command line, run configuration and rules per profile, environment, providers of the user, work dir, classification |
| `vbkb/addons/ai_opencode/output.py` | event parsing, answer text, cost, the observer's stop decision |
| `vbkb/addons/ai_opencode/check.py` | overall-check findings, central configuration, `~/.agents/skills` |
| `vbkb/addons/ai_opencode/questions.py` | setup questions of `vbkb ai-agent` |
| `vbkb/addons/ai_opencode/defaults.py` | task types, model keys, program per system |
| `vbkb/addons/ai_opencode/wording.py`, `texts/*.py` | texts per language (`en`, `en_gb`, `de`, `es`), `agent_label`, `free_hint` |
| `vbkb/base/processes.py` | `run_observed` (reading stdout while running, ending the tree) |
| `vbkb/cli/__init__.py` | `ai_agent` (choice of the connector) |
| `vbkb/config/module_directory.py` | `connectors()`, `connector()`, `compose()` |

## Related docs

- [ai-connector-claude.md](ai-connector-claude.md): the connector contract, the Claude connector and its quota brake
- [quota-budget.md](quota-budget.md): the quota calculator `budget` this connector recommends
- [ai-round.md](ai-round.md): the AI round that calls the gate, priorities, quota report
- [config-and-addons.md](config-and-addons.md): extension point, `ai.connector`, `ai.quota`, `vbkb ai-agent`
- [admin-interface.md](admin-interface.md): choosing connector and model in the browser
- [faults-and-alerts.md](faults-and-alerts.md): connector fault trigger
- [data-and-storage.md](data-and-storage.md): `running\ai` locks
