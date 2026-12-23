# Tinkerer's guide

Everything you can switch on beyond the defaults, and a few things you can build yourself. All of
it goes into the config (`_Config/pipeline/config.json`); every key with its default and an
explanation is in [configuration.md](configuration.md), as JSON in
`vbkb/config/config_reference.json` (Linux: `config_reference_linux.json`), the keys of an add-on
in `vbkb/addons/<add-on>/config_reference.json`.

After every change: `vbkb check`. It changes nothing and names what is wrong. A single value can
also be set from the command line, with a reason that goes into the log:

```sh
vbkb set features.parties.enabled true --reason "try the parties list"
```

None of this is supported by VectorBrain. You are on your own machine, at your own risk — and
reports of what breaks are welcome.

## Which machine

The scan machine can be the file server itself, any spare computer standing around, a virtual
server — or the computer you work on, with the files on a local data disk and everything on one
machine (setting up by hand with the demo data runs like this; for a computer that sleeps at
night see [Continuous operation, energy saving mode](setup-vbkb.md#continuous-operation-energy-saving-mode)). Either way it needs read access to the files, and its work and log folders must not lie
below a folder of the file server.

It does not need to be big. In our tests so far the computing power was never the bottleneck; it
was always the AI credit. How much a scan machine gets done in a day depends on how much AI your
budget or your subscription allows, however fast the machine is — with a local model, on the
computer that runs it.
For scale, from a real installation: an ordinary office PC (Core i5, 32 GB RAM) read in the file
server of a whole company in about a day. Since then the daily work takes about 20 minutes, the
longest night run so far 65 minutes.

## Features of the core that are off by default

| Key | What it does |
|---|---|
| `features.parties.enabled` | Collects the parties of a case (client, suppliers, consultants) for the dossier |
| `features.quote_search.enabled` | For a case of type `to` (e.g. a project), finds its quotation of type `from` and links it |
| `features.notices.enabled` | Feedback on requests on the notice board of the workstations; no window ships, the AI at the workstation reads it when asked |
| `features.alert.enabled` | Fault report by mail: AI logged out, service stuck, ransomware suspicion |
| `features.sidecar.enabled` | Per case, a list of the protocol and image files, without content |

On by default and worth knowing: `features.archives` (looks into ZIP, RAR, 7z and TAR archives
and mail attachments, up to `depth` levels), `features.deep_scan` (full text of a case on
request, for the extensions in `extensions`), `features.full_text` (full text in advance at
night, active cases first), `features.folder_directory` (a directory of all folders at night, as
a fallback for searching).

The fault report needs an SMTP account (`features.alert.smtp.*`, recipients in
`features.alert.recipient`) and the password as `STOERMELDUNG_SMTP_PASS` in the secrets file.
`vbkb test-mail` sends a test to all recipients, even while the report is off.

## Secrets

Passwords and keys never go into the config. They live in a secrets file whose path is
`machine.secrets_file` — outside the config folder, never in the memory, never in the
repository. One line per secret, UTF-8:

```
# vbkb secrets
IMAP_PASS=…
SMTP_PASS=…
TELEGRAM_TOKEN=…
```

`vbkb check` reports a missing secret by name, never with its value.

## Add-ons

Add-ons are switched on in `features.addons`; whatever is not listed is not even loaded. Their
settings sit in a section of their own (`mail`, `telegram` …) and take effect only when the add-on
is on.

| Add-on | What it does | Needs |
|---|---|---|
| `questions` | Answers questions from the road with the AI; common part of the channels | a channel |
| `mail` | Questions and answers by mail (IMAP in, SMTP out) | `questions` |
| `telegram` | Questions and answers by Telegram, also voice messages | `questions` |
| `mobile_upload` | Files sent by mail or Telegram go straight into the file store | `questions`, a channel, write access |

The service starts each channel itself on its tick (at most once per `times.tick_s`); there is
nothing extra to start. The scan machine has to be awake to answer — on a laptop, that is your
business.

Step by step: [setup-mail.md](setup-mail.md) and [setup-telegram.md](setup-telegram.md). For the
people who ask: [user-guide-mail.de.md](user-guide-mail.de.md) and
[user-guide-telegram.de.md](user-guide-telegram.de.md).

### Questions by mail

```json
"features": { "addons": ["questions", "mail"] },
"mail": {
  "whitelist": [{ "identifier": "me@example.com", "name": "Me" }],
  "imap": { "host": "imap.example.com", "user": "kb@example.com" },
  "smtp": { "host": "smtp.example.com", "user": "kb@example.com" }
}
```

Secrets: `IMAP_PASS`, `SMTP_PASS` and `GEHEIMCODE` — a code word that must appear in the text of
every question; a mail from a whitelisted address without it is ignored. Use a mailbox of its
own: the add-on reads exactly one folder (`mail.imap.folder`, default `INBOX`).

Before the first start: `vbkb mail-check`, then `vbkb mail-read-pointer` sets where reading
begins, so old mail is not answered.

### Questions by Telegram

```sh
uv sync --frozen --extra telegram     # speech recognition for voice messages
```

```json
"features": { "addons": ["questions", "telegram"] },
"telegram": { "whitelist": [{ "identifier": "123456789", "name": "Me" }] }
```

Secret: `TELEGRAM_TOKEN` of a bot you created with BotFather. Find the identifier of a new person
with `vbkb telegram-look-up` and release it with `vbkb release`. Speech recognition runs locally
(faster-whisper); set its language in `telegram.language.language` and the longest voice message
in `telegram.language.max_duration_s`.

### Administration page

Everything above also works in the browser: `vbkb admin` (on Windows a double-click on
`vbkb_admin.cmd`) opens a page for the switched-on channels — senders on the list, passwords and
keys (only set, never shown), check the connection, create the read pointer, look up and release
new Telegram users. It is reachable only on the scan computer itself and is not a service: it
ends with its button or after `questions.admin_idle_min` minutes without use. On a server without
a browser, forward a port: `ssh -L 8765:127.0.0.1:8765 <user>@<host>`, then
`vbkb admin --no-browser --port 8765` there and open the shown address on your own computer.

### Sending originals

With a channel on, the AI can send the original file instead of just quoting it ("send me the
delivery note of P-2026-014"). On by default with `questions`:

| Key | Default | |
|---|---|---|
| `questions.send.enabled` | `true` | off = text answers only |
| `questions.send.per_day` | 20 | files per sender, channel and day |
| `questions.send.selection_min` | 30 | minutes in which "2" picks file 2 from a list of hits |
| `mail.attachment_mb` / `telegram.attachment_mb` | 20 / 50 | larger files are not sent |

Sending only needs read access: whatever the scan machine can read, a whitelisted person can
receive. Choose the whitelist with that in mind.

### Filing from the road

`mobile_upload` puts files that arrive by mail or Telegram into the file store ("file this as a
contract under P-2026-014"). It is the only part of vbkb that writes into the file store, so the
account of the scan machine needs **write access** there; without it, the answer says so and
nothing is stored. The core itself never writes into the file store. The AI picks the folder from
`_Folder_Directory.txt` in the memory, which is written only with
`features.folder_directory.enabled` on (default on).

| Key | Default | |
|---|---|---|
| `mobile_upload.file_type` | pdf, docx, xlsx, jpg, … | accepted extensions; macros and executables never, ZIP is never unpacked |
| `mobile_upload.max_mb` | 50 | largest file |
| `mobile_upload.per_day` | 50 | uploads per sender, channel and day |
| `mobile_upload.locked` | `[]` | identifiers that may no longer upload (lost phone) |

A phone gone missing: `vbkb storage-take-back <identifier> --since <time>` locks the identifier
and takes back what it stored since then.

## File types

What is read and how is under `read.*` and `features.deep_scan.extensions`. The ones you are most
likely to touch:

- `read.mail_extensions` — files read as mails, with their header lines (`msg`, `eml`)
- `read.ignore_file_names` — never read (`thumbs.db`)
- `read.ocr_language` — Tesseract language(s), e.g. `eng`, `deu`, `eng+deu`; install the matching
  language data
- `read.ocr_pages` — how many pages of a scan are recognised (default 2)
- `features.deep_scan.extensions` — extensions whose full text is read in the deep scan

## Excluding folders

See the setup guide, [Excluding folders](setup-vbkb.md#excluding-folders): `exclude` per source with `*` and `**`, and
`storage.blocklist` for single folders that stay locked even after renaming.

## The web pages on your own web server

The start page, case pages and document index in the memory (folder `dossier.web_folder`,
default `Web`) are plain HTML without a server. In the local network they open from the share,
and links to originals are `file:///` addresses.

If you put a web server in front of the web folder, the pages notice that they are served over
`http(s)` and point every link to an original to the same server, under `/daten/` followed by
the path below the root of the file store:

| Original on the scan machine | Link over the web server |
|---|---|
| `P:\projects\P-2026-014 …\offer.pdf` | `/daten/projects/P-2026-014 …/offer.pdf` |
| `\\fileserver\share\projects\…` | `/daten/projects/…` |
| `/mnt/projects/P-2026-014 …/offer.pdf` | `/daten/mnt/projects/P-2026-014 …/offer.pdf` |

So the web server needs two things: the memory folder as its root (the pages link to the
case folders next to the web folder with `../`, so the web folder is reached as `/Web/`), and
the file store under `/daten/`. A sketch for Apache:

```apache
DocumentRoot "/home/kb/vbkb/memory"
Alias "/daten/mnt/projects" "/mnt/projects"
<Location "/">
    AuthType Basic
    AuthName "Knowledge base"
    AuthUserFile "/etc/apache2/vbkb.htpasswd"
    Require valid-user
</Location>
```

Map only the file store, never `/` of the machine. Password protection only over HTTPS. Office
files open as downloads; editing them in place would need WebDAV. Making the server reachable
from outside (router, dynamic DNS) is up to you — think twice before you put your files on
the internet.

## AI budget

With opencode, the default AI agent, every AI run costs what your provider charges for the model.
The budget keeps that within a sum you choose and keeps the heavy work from eating the money that
people's questions need. (With Claude Code and a Claude subscription the brake does this job
instead: next section.)

> **New data costs money.** The initial fill of every new case goes through the budget just like
> the old stock (time window and both limits), but it comes first. Staff questions and updates
> always run, up to the full budget. You can change the numbers any day (`vbkb ai-quota`, or
> `vbkb set … --reason …`, see below).

**Two kinds of work** — the same as with the brake: **always runs** is everything someone is
waiting for or that keeps the memory current (requests, updates, the nightly maintenance, the
refill); **braked** (category `legacy`) is the initial fill of new cases and the preparation of
the old stock.

**The numbers** (config keys `quota_budget.*`):

| Key | Default | Meaning |
|---|---|---|
| `quota_budget.day_usd` | 2 | Dollars per day for all AI work; 0 = no limit |
| `quota_budget.month_usd` | 20 | Dollars per calendar month for all AI work; 0 = no limit |
| `quota_budget.legacy_share_day` | 50 | Legacy starts only while less than this share (in percent) of the day's budget is used |
| `quota_budget.legacy_month_limit` | 80 | From this share (in percent) of the month's budget on, legacy stops |

A day is 24 hours from the start of the time window (`times.quiet_window_start`), not from
midnight; a month is the calendar month.

**Example** with 2 dollars a day: at night the old stock runs until 1 dollar is used, questions
and running cases go on until 2 dollars; then the AI waits until the next day starts at the
beginning of the time window. When the month reaches 20 dollars, everything waits until the
first of the next month.

**Time window.** Legacy runs only inside `times.quiet_window_start` to `times.quiet_window_end`,
and on rest days and holidays all day — the same window as with the brake
([below](#ai-quota-the-brake)).

**How it counts.** After each run opencode reports what the run cost, and the budget adds it to
the day and the month. So a single run can go past the limit; the next one then waits. A **local
model** costs nothing and reports 0 — the budget stays at 0 % and the old stock runs through the
whole time window, limited only by the computer. A **paid model whose price opencode does not
know** also reports 0 and runs like a local one.

**The limit at your provider.** For that reason: with a paid API key, also set a prepaid credit or
a monthly limit with your provider. When it is used up, the provider refuses, and the AI stops as
with a full budget and tries again later; nothing counts as a failed attempt.

**Paid, and "compute at night as much as you like".** Set `quota_budget.day_usd` and
`quota_budget.month_usd` to 0. The time window still limits the old stock, and only the limit at
your provider protects your money.

**Where to see the state.** The AI page in the memory (`AI-Quota.html`), the heartbeat and
`vbkb ai-run --quota-report` show today's and the month's dollars against the budget and whether
legacy runs or why it waits. `vbkb ai-quota --show` prints the values in force and changes
nothing. The sums are kept in `quota_budget.json` in the work folder (`machine.work_dir`); if it
cannot be read, vbkb warns and the counting starts afresh.

**Set it up.** `vbkb ai-quota` shows a warning, then asks for the budget per day and per month and
the hours of the time window, with the value in force as default (Enter keeps it). The setup
script calls it right after `vbkb ai-agent`. Changes take effect from the next AI round:

```sh
vbkb set quota_budget.day_usd 5 --reason "more for the old stock this week"
```

## AI quota (the brake)

With Claude Code and a Claude subscription, the AI runs on your subscription, and a subscription has limits: a short window of 5 hours and
a long one of a week. Each shows how much of it is used, in percent, and when it starts afresh.
The brake keeps the heavy work from eating the quota that people need.

> **New data costs quota.** The initial fill of every new case goes through the brake just like
> the old stock (time window and all three limits), but it comes first. Staff questions and
> updates always run. You can adjust the three numbers any day (`vbkb ai-quota`, or
> `vbkb set … --reason …`, see below).

**Two kinds of work.**

- **Always runs** is everything someone is waiting for or that keeps the memory current: requests
  (staff questions, dossier requests, fresh deep scans), updates and the rest of the nightly
  maintenance, and the refill.
- **Braked** (category `legacy`) is the initial fill of new cases and the preparation of resting
  cases, the old stock. Initial fills of active cases always come in; the old stock only with
  `ai.legacy_prepare` on. The brake holds both back by the three numbers below and by the time
  window; at night the initial fills run first, newest case first, then the old stock. Wherever
  this guide says "legacy" below, it means both.

**The three numbers** (config keys `quota_brake.*`, all in percent):

| Key | Default | Meaning |
|---|---|---|
| `quota_brake.legacy_share_5h` | 50 | Legacy starts only while the 5-hour window is below this level |
| `quota_brake.legacy_share_day` | 2 | How much of the week legacy may use per 24 hours |
| `quota_brake.legacy_week_limit` | 80 | From this level of the week window on, legacy stops completely |

The brake compares the level the AI reported
after its last session with the number.

- **`legacy_share_5h`** (50). Example: the 5-hour window stands at 62 % — legacy waits until the
  window starts afresh; at 30 % it starts. Lower it (say 20) if people also use the subscription
  by hand and should always find room; raise it if the machine has the subscription to itself.
- **`legacy_share_day`** (2, decimals allowed). A day is 24 hours from the start of the time
  window, not from midnight. With the window 22:00 to 04:00 and a share of 2 %: at 23:30 legacy
  has used 1.5 % of the week, so at 01:00 only 0.5 % is left — it is still the same day. From
  22:00 the next evening it has 2 % again. Over a week that is at most 7 × 2 = 14 % of the
  week window. Raise it to prepare the old stock faster, lower it to go slower.
- **`legacy_week_limit`** (80). Example: the week window stands at 80 % — legacy stops until the
  week resets, whatever the other two numbers say. The remaining 20 % stay for the work that always
  runs and for you. Raise it near the end of the week if quota would expire unused (see below).

**Time window.** Legacy runs only inside `times.quiet_window_start` to `times.quiet_window_end`
(full hours 0–23; default 22 to 4, may pass midnight), and on `times.rest_days` and
`times.holiday` all day. The window means "when the heavy work runs" — you can put it in the
daytime if that is when the subscription is free. Outside it legacy waits for the next start of
the window. The work that always runs ignores the window.

**Full or rejected window.** When a window reaches 100 %, or the provider refuses, **everything**
stops until that window resets — the work that always runs too. Otherwise the provider could
switch to paid extra credit instead of refusing. The AI page names the reason and the time.

**First start without a known state.** Until the first session has reported, the brake does not
know the levels. Legacy then starts only if no other AI session is running; otherwise it waits.
The rest runs as always. After the first session the state is known. The state is kept in
`quota_brake.json` in the work folder (`machine.work_dir`); if the file is missing or unreadable
it counts as "unknown" and is written anew.

**Where to see the state.** The AI page in the memory (`AI-Quota.html`) and the heartbeat show
both windows with their reset, the three numbers, the day's share used and whether legacy runs
or why it waits. The same text comes from `vbkb ai-run --quota-report`. `vbkb ai-quota --show`
prints the warning and the values in force, and changes nothing. Only the AI page has one more
line: while an initial fill is due and legacy waits, it says "Initial fill waiting: <reason>".
Due is what the AI round would plan: the initial fills of active cases, those of resting cases
only with `ai.legacy_prepare`; never a case without documents or a given-up initial fill. With
no initial fill due the line is missing.

**Set it up.** `vbkb ai-quota` shows a warning, then asks for the three numbers and the hours of
the time window, with the value in force as default (Enter keeps it). It writes only what you
changed, and tells you how to change it later. The setup script calls it right after
`vbkb ai-agent`.

**Change it while running.** Every change takes effect from the next AI round, no restart.
Example: your budget is reset tonight, so unused quota would be lost.

```sh
vbkb set quota_brake.legacy_week_limit 100 --reason "budget resets tonight"
# the next morning:
vbkb set quota_brake.legacy_week_limit 80 --reason "budget reset, back to normal"
```

**Which calculator.** The setting `ai.quota` chooses the quota calculator: the default `budget`
(previous section) or `brake`, described here. `vbkb ai-agent` sets the one that belongs to the AI
agent you choose — so switch the agent with `vbkb ai-agent`, not with `vbkb set ai.connector`,
which leaves the calculator as it was. If the chosen calculator cannot be loaded, the AI stays off and `vbkb check`
says why.

## Test the model choice on your own cases

**With opencode** there is no default model: `ai_opencode.model` serves every task type, and
`ai_opencode.<task type>.model` gives one task type its own. Compare models by hand on the
method below — the tool `tools.model_choice` replays with Claude Code only.

**With Claude Code**, every AI task type has its own model and effort
(`ai_claude.<task type>.model` and `.effort`).
The defaults are our recommendation, measured on three test cases: for each task type the
cheapest setting that still gave a correct result. Your cases may be simpler or harder, and every
new model generation shifts the choice. Test it on your own cases — the way we measured it.

**Who does the work:** a session of your AI agent at the workstation on its strongest model (with
Claude Code: Opus, `high` or `medium`), working step by step with you, not a script in the background. It runs the commands below, reads every answer itself,
checks it against the documents and tells you what it found. You decide what goes into the
config.

**Cost:** every replay is a real AI session and counts against your budget or quota. One small case with
all three models on `low` costs about the price of three ordinary runs of that case; a large case
(1,500 documents) about 15 USD as API equivalent, mostly for reading the documents with Opus.

### The steps

1. **Pick three cases**, at random or on purpose: one small, one typical, one of your hardest.
2. **Set up a test run per case**, in the code folder. It works on a copy; your memory and your
   files are only read.

   ```sh
   python -m tools.model_choice setup <your config.json> <folder of the case> <new test folder>
   ```

   Then run the case once with your current settings, as printed: `vbkb run --case <number>`
   and `vbkb ai-run --once` with `--config <test folder>/config.json`, until a round ends with
   0 items. Every AI call of this base run is recorded (`python -m tools.model_choice calls`).
   Keywords per document are only asked for a case with a deep scan; to judge them too, run
   the deep scan of the case in the test folder before the AI rounds.
3. **Replay per task type**, every model starting on `low`. The three models are independent,
   so run them side by side (one terminal each):

   ```sh
   python -m tools.model_choice replay <test folder> key_facts sonnet low
   ```

4. **Judge every cell** (`python -m tools.model_choice answer <test folder> key_facts sonnet-low-1`).
   Correct means: every fact the documents hold is there and in the right place, nothing is
   invented, contradictions between documents are named rather than smoothed over (a misspelt
   name stays misspelt in the facts of that document), the own company is never listed as a
   party. Judge each task type only by what its job contains: the parties job sees addresses and
   mail headers, not the whole case. Write down each error with its kind (amount missing, role
   wrong, contradiction smoothed over, ...).
5. **Step up only where it is wrong:** a model that is correct stops; a wrong one goes one effort
   higher (`medium`, `high`, `xhigh`; Haiku also `max`). Stop a cell that takes many times longer
   than a correct one of another model — that is no setting for daily work.
6. **Choose by consumption, not by model size:** among the correct results, the one with the
   lowest cost (`python -m tools.model_choice table <test folder>`), with the duration weighed in.
   A large model on `low` can be cheaper than a small one on `xhigh`, and a lower effort is not
   always cheaper than a higher one — compare with the base run, your current setting.

Only the first effort of a model is measured cold; a higher effort of the same model reads the
job from the prompt cache and comes out cheaper than in daily work. Before you choose between two
close candidates, replay the cheaper one once more on its own (`--repetition 2`) after a pause of
more than an hour.

Put the result into the config, `vbkb check`, done. Our measurement: `documents` Haiku/low,
`parties` Sonnet/medium, `key_facts` Sonnet/medium, `initial_fill` Sonnet/low.
