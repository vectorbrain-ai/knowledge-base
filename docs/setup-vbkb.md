# Setting up vbkb

**English** · [Deutsch](setup-vbkb.de.md) · [Español](setup-vbkb.es.md)

vbkb consists of one **scan machine** and any number of **workstations**. The scan machine reads
the company's documents and writes the memory; at the workstations, people work in it with their
AI agent. You set up the scan machine first, then every workstation. Both times your AI agent goes
through the settings with you in a conversation; this guide takes you up to that conversation and
tells you what to expect there.

What vbkb is: [README](../README.md). How to work with it: [user guide](user-guide.en.md).

---

## Requirements

| | Linux | Windows |
|---|---|---|
| System | Ubuntu LTS (tested); other distributions should work, feedback welcome | Windows 10/11 or Windows Server |
| Python | 3.14, installed by `uv` | 3.14, installed by `uv` |
| OCR | `tesseract-ocr` + language package | Tesseract 5 + language data |
| PDF text | `poppler-utils` | `pdftotext` (Poppler) |
| Archives | `libarchive-tools` (`bsdtar`) | `tar.exe` (part of Windows) |
| Old Word files | `libreoffice-writer-nogui` (optional) | LibreOffice (optional, path in `machine.soffice`) |
| File server | any mounted folder: local disk, SMB share (`cifs-utils`), NFS, … | any folder the scan machine reaches as a path: local disk, network drive, UNC path, even a cloud drive such as Google Drive |
| AI agent | opencode with a model — or Claude Code with a Claude subscription | the same |

macOS is not supported. The AI round needs an AI agent: by default opencode with a model of your
choice, or Claude Code if you have a Claude subscription. Without one, vbkb still reads, indexes
and builds the pages — only the AI-written parts of the dossier stay empty.

The scan machine needs **read access** to the file server and **write access** to the memory. The
memory is a new, empty folder of your choice, say `C:\vbkb\memory` or a folder on a share the
workstations reach; vbkb fills it. Never put the memory or the log folder below a folder of the
file server — the scan machine would read itself in. Work and log folder belong on the scan
machine itself, not on the network.

# Part 1 – The scan machine

## Installing the programs

### Linux

Once, with sudo. `kb` stands here and in all paths for the user vbkb runs as:

```sh
sudo apt install tesseract-ocr tesseract-ocr-eng poppler-utils libarchive-tools \
    libreoffice-writer-nogui cifs-utils
sudo loginctl enable-linger kb
```

`enable-linger` lets the services run without anyone logged in, also after a reboot. Name the
user of the service, not your admin account. Everything else runs **without root**: the scan
machine reads documents from strangers, so its user gets no sudo. Then, as this user:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh     # or: wget -qO- … | sh
git clone https://github.com/vectorbrain-ai/knowledge-base.git ~/vbkb/code
cd ~/vbkb/code
uv sync --frozen
```

If the data are on a Windows share, mount it as described in the appendix ("Mounting a Windows
share under Linux").

### Windows

In PowerShell:

```powershell
winget install astral-sh.uv
winget install UB-Mannheim.TesseractOCR
winget install oschwartz10612.Poppler
git clone https://github.com/vectorbrain-ai/knowledge-base.git C:\vbkb\code
cd C:\vbkb\code
uv sync --frozen
```

`tesseract` and `pdftotext` must then be on `PATH`; otherwise enter their full paths
(`machine.tesseract`, `machine.pdftotext`).

## Installing the AI agent

The AI agent is the program that reads the documents of a case and writes the dossier; vbkb
starts it. Two are built in:

| AI agent | Model | Cost control |
|---|---|---|
| **opencode** (default) | any: your API key, a local or a free model | a budget in dollars per day and month |
| **Claude Code — with a Claude subscription** | Claude, through your subscription | the brake on the windows of your subscription |

### opencode

**Linux:**

```sh
curl -fsSL https://opencode.ai/v2/install | bash
```

If `curl` is missing: `sudo apt install curl`. Then open a new terminal so `opencode` is on
`PATH`.

**Windows:** you need the terminal version, not the desktop app; the download page of opencode.ai
offers only the desktop app for Windows. Open opencode.ai/docs, section "CLI", and click **x64**
in the line "Windows" (`opencode-windows-x64.zip`; "ARM64" for ARM processors, "x64 (baseline)"
for old processors without AVX2). Unpack it into a folder of its own (say `C:\vbkb\opencode`) and
add that folder to `PATH` (Start menu: "Edit environment variables for your account" → `Path` →
Edit → New). Then open a new terminal.

**Sign in** — not needed for a local or a free model:

```sh
opencode auth login
```

opencode asks for the provider and the API key and keeps them for this user. You choose the model
during the setup. If `vbkb check` does not find opencode on the scan machine, enter the full path
of the program in `ai_opencode.program`.

> **Free models send your documents to a foreign server.** opencode offers some models for free
> (their names end in `-free`). They need no key, but they run at the provider, who may keep and
> use what it receives. Use them for demo and test data only, never for real files.

**Costs.** The budget stops the AI when the day's or the month's dollars are used up — 2 and 20
dollars unless you set others during the setup. It counts what opencode reports after each run,
so one run can go past it, and a paid model whose price opencode does not know counts as 0.
**With a paid API key, also set a prepaid credit or a monthly limit with your provider.**
Details: [AI budget](tinkerers-guide.md#ai-budget).

### Claude Code with a Claude subscription

Install Claude Code and sign in with your subscription on the scan machine. During the setup,
choose "Claude Code — with a Claude subscription"; the brake keeps the heavy work inside the
windows of your subscription ([AI quota](tinkerers-guide.md#ai-quota-the-brake)).

## Setup with your AI agent

Start your AI agent and tell it where the setup skill is:

> **"Run the skill in the folder `~/vbkb/code/skills/vbkb-setup`."**
> (Windows: `C:\vbkb\code\skills\vbkb-setup`)

You copy nothing: the AI agent reads the skill there and puts it into its own skill folder at the
end of the setup. It goes through with you:

- the **data sources** — as many drives and folders as you like — and which folders in them must
  never be read (personnel files, payroll, private matters);
- the **memory**, the work folder and the log folder;
- the **features** and the add-ons you want;
- the **AI agent**, the model and the budget. For this it asks you to run two commands yourself in
  the terminal (`vbkb ai-agent`, `vbkb ai-quota`), because they ask their own questions there.

Then it writes the settings, makes the first run and puts the skills for the workstations and a
template for their setup into the memory (folder `Skills`). Feel free to ask it along the way
what a setting means or what it recommends.

**Network shares get a drive letter (Windows).** Claude Code asks before every read of a path
`\\server\share`, and the AI sessions of the scan machine cannot answer such a question. So the
setup gives every place the AI agent works with a drive letter: one that already points there,
otherwise it connects the share (only with your yes) and puts a shortcut `vbkb - connect X` into
the startup folder, which reconnects the drive at every sign-in. If the letter is already taken
by another share, the setup stops.

## Continuous operation

At the end the AI agent asks you to start continuous operation yourself, in the code folder. The
questions about the AI agent and the budget come once more; Enter keeps every value.

### Linux

```sh
./vbkb_setup.sh --setup
```

This writes and starts the systemd user units (service and AI process every 15 minutes, reconcile
every night at 04:30) and links the command `vbkb` into `~/.local/bin`. It ends with an error as
long as linger is off. Status: `systemctl --user list-timers 'vbkb-*'`; take it out again with
`--remove`.

### Windows

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

This sets up the service, the AI process and the nightly reconcile in the Task Scheduler. The
tasks run only while the user who set them up is signed in (no stored password, no admin
rights). Keep that user signed in on the scan machine — lock the screen, do not sign out — and
sign in again after every restart; until then nothing runs.

# Part 2 – Every workstation

## What you need

- The **AI agent**, installed as on the scan machine ("Installing the AI agent"). There is no
  `vbkb` on a workstation: with opencode, choose the model in opencode itself (`/models`).
- **Access to the memory** and to every data source. The drive letters may differ from those on
  the scan machine; network shares get a drive letter here too.
- A **scan machine that is set up**: it has put the setup skill for the workstations into the
  memory.

## Setup with your AI agent

The scan machine has put the setup skill into the memory. Start your AI agent and say, with the
path of the memory on this computer:

> **"Run the skill in the folder `<memory>/Skills/vbkb-setup` and set up this workstation."**

It asks where the memory and every data source are on this computer and whether you already
have a memory of your own, and creates the folders `Input`, `Output`, `Scripts` and `Temp`.

From then on the skills come from the memory by themselves: opencode reads them straight from
there at every start, Claude Code gets them through the sync at every start — the setup skill
itself included.

## Scan machine and workstation on one computer

That works: set up the scan machine first, then the workstation on the same computer.
If the computer is to sleep at night, read Part 3, "Continuous operation, energy saving mode".

# Part 3 – In operation

## Adding a data source

Tell the AI agent on the scan machine, for example "take in the offers folder too". It enters the
source and publishes the skills again. Then say "set up this workstation" once more on every
workstation — it asks only for the path of the new source.

## Excluding folders

Personnel files, payroll and other private folders should never be read. Tell the AI agent on the
scan machine which folders stay out, for example "never read the folder Personnel". The rules
behind it are in the appendix ("Excluding folders: the rules").

## Continuous operation, energy saving mode

vbkb starts in **continuous operation**. At first it reads in your whole stock, and the AI fills
every dossier for the first time. vbkb puts this heavy work into the quiet window: at night from
22:00 to 04:00, and all day on Saturday and Sunday. Leave the computer running during that time.

Once the stock is done, vbkb handles the daily growth on the side. Then you can switch to
**energy saving mode**: every day counts as a rest day, vbkb works everything off at once, and
the computer may sleep at night. Whether the first read-in is finished is shown by

```sh
vbkb ai-run --quota-report
```

in the line "Legacy stock": it says "nothing open". To switch:

```sh
vbkb set times.rest_days '[0,1,2,3,4,5,6]' --reason "energy saving mode"
```

On Windows, `.\vbkb.cmd` instead of `vbkb`, with the same single quotes. Back to continuous
operation with `'[5,6]'`. The only brake left is then the budget. With a Claude subscription,
bear in mind: the scan machine and you share the windows of the subscription, and the scan
machine's work then falls into your working hours. With a very large stock and a great deal of
daily growth, stay with continuous operation.

**Linux:** vbkb does not keep the computer awake; the power settings of your system apply. When
the computer sleeps, vbkb rests and carries on after waking; it catches up the nightly reconcile.
If a data source is on a network share, the connection needs one or two minutes after waking;
the first round then reports a fault of the start check, which clears with the next round. Fault
mails for it come only if the fault lasts an hour.

**Windows — known gap:** as long as the service and the AI process run, vbkb keeps the computer
awake; the automatic sleep after idle does not work. Put the computer to sleep by hand (Start →
Power → Sleep); after waking, vbkb carries on and catches up the nightly reconcile. This will be
fixed in one of the next versions.

## Changing the AI agent

Only with `vbkb ai-agent`. The command switches the matching cost control along with it;
`vbkb set ai.connector …` changes only the AI agent and leaves the wrong cost control in place.

## Updating

In the code folder of the scan machine:

**Linux:**

```sh
git pull
uv sync --frozen
./vbkb_setup.sh --setup
```

**Windows:**

```powershell
git pull
uv sync --frozen
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

If you installed extras — such as speech recognition with `--extra telegram` — name them again:
`uv sync --frozen --extra telegram`. Otherwise `uv sync --frozen` removes them.

The setup replaces the services or scheduled tasks and renews the docs in the memory. It does
**not** restart what is already running; that keeps running with the old code until you restart
it:

**Linux:** `systemctl --user restart vbkb-service.service vbkb-ai.service` (the reconcile starts
afresh every night).

**Windows** (PowerShell, as the user who set up the tasks):

```powershell
Stop-ScheduledTask -TaskName 'vbkb-service'
Stop-ScheduledTask -TaskName 'vbkb-ai'
Start-ScheduledTask -TaskName 'vbkb-service'
Start-ScheduledTask -TaskName 'vbkb-ai'
```

Between the stop and the start lines, check in Task Manager that no `python.exe` of vbkb is still
running, and end it there if one is.

**Updating from 0.8.0:** up to 0.8.0 the tasks were called `Wissensdatenbank Dauerbetrieb`,
`Wissensdatenbank KI` and `Wissensdatenbank Abgleich`. The setup takes them out and sets up
`vbkb-service`, `vbkb-ai` and `vbkb-reconcile` in their place. What the old tasks started keeps
running: skip the two stop lines, end the `python.exe` of vbkb in Task Manager and then run the
two start lines.

**Renewing the skills.** Tell the AI agent on the scan machine **"publish the skills"**. The
setup skill first compares itself with the code, renews itself if needed and then puts all skills
into the memory. The workstations get the new skills at their next start.

Python and all libraries are pinned (`.python-version`, `uv.lock`); they change only with a new
version.

## Everyday commands

| Command | What it does |
|---|---|
| `vbkb check` | Checks config, add-ons, AI connector, programs and places; changes nothing |
| `vbkb run --case <no>` / `--sweep` / `--poll` | Ingest by hand: one case, all, or only the new and changed |
| `vbkb ai-run --once` / `--quota-report` | One AI round / show the budget or quota |
| `vbkb ai-agent` | Choose the AI agent and, for opencode, the model (`--show`: only show) |
| `vbkb ai-quota` | Show the warning and set the budget — with Claude Code the brake (`--show`: only show the values) |
| `vbkb value <key>` | Show one value of the config |
| `vbkb set <key> <value> --reason "…"` | Change one value of the config, then check; lists and objects as JSON in a file: `--value-file <file>` instead of `<value>` |
| `vbkb test-mail` | Send the test fault mail to all recipients |
| `vbkb docs` | Put the docs into the memory (done by the setup) |

On Linux the setup links `vbkb` into `~/.local/bin`; on Windows `vbkb` is the file `vbkb.cmd` in
the code folder (`.\vbkb.cmd check`). `vbkb` without a command lists all commands, including
those of the add-ons. What a setting means and what else can be set: ask your AI agent — with the
skill `vbkb-setup` it has the complete documentation and every setting.

# Appendix – For technicians

## Setting up by hand, with the demo data

If you would rather write every setting yourself or want to try vbkb first, set up a computer by
hand, in about 15 minutes. The demo data are in `demo/`: an invented catering equipment supplier
refits a hotel kitchen — one project folder with 45 files (mails, quotations, scanned orders,
drawings, delivery notes, site reports, invoices, photos). A few contradictions are built in on
purpose (postcode, house number, order value, a wrong project number, a misspelt name); the
dossier should find them. All companies, people, numbers and addresses are invented.

> **New data costs money.** The initial fill of every new case goes through the budget like the
> old stock (time window and limits), but it comes first. Staff questions and updates always run,
> up to the full budget. A free model is enough for the demo data.

**1. Install the programs and the AI agent** as in Part 1.

**2. Write the config.** Only what differs from the default goes in. The config folder `_Config`
lies next to the code folder.

Linux, `~/vbkb/_Config/pipeline/config.json`:

```json
{
  "language": "en_gb",
  "company": { "name": "Example Engineering Ltd", "tag": "ex" },
  "machine": {
    "memory": "/home/kb/vbkb/memory",
    "work_dir": "/home/kb/vbkb/work",
    "log_folder": "/home/kb/vbkb/logs",
    "volumes": [{ "type": "Project", "path": "/home/kb/vbkb/code/demo/projects" }]
  },
  "storage": {
    "sources": [
      { "type": "Project", "number_pattern": "^(?P<number>P-\\d{4}-\\d{3})\\s+(?P<name>.*)$" }
    ]
  }
}
```

Windows, `C:\vbkb\_Config\pipeline\config.json`: the same with Windows paths, in JSON with double
backslashes (`"C:\\vbkb\\memory"`, `"C:\\vbkb\\work"`, `"C:\\vbkb\\logs"`,
`"C:\\vbkb\\code\\demo\\projects"`).

Every setting with its default and an explanation is in
`vbkb/config/config_reference_linux.json` (Windows: `config_reference.json`).

The commands below run in the code folder. As long as the setup has not yet created the command
`vbkb`, it is `./vbkb.sh` on Linux and `.\vbkb.cmd` on Windows.

**3. Choose the AI agent and set the budget:**

```sh
vbkb ai-agent
vbkb ai-quota
```

`ai-agent` asks which AI agent fills the dossiers — Enter keeps opencode — and then for the
model. `ai-quota` shows a warning and asks for the budget per day and month in dollars (Enter
keeps 2 and 20) and the hours when the heavy work runs. The model by hand:
`vbkb set ai_opencode.model provider/model --reason "…"`; to give a single task type its own
model: [model choice](tinkerers-guide.md#test-the-model-choice-on-your-own-cases).

**4. Check and run once:**

```sh
vbkb check
vbkb run --sweep
vbkb ai-run --once
```

`check` changes nothing and names every problem. After the run the memory holds the start page,
the project page and the document index; after the AI round, the dossier.

**5. Continuous operation** as in Part 1. Without `--setup` or `-Setup` the script only shows what
it would do.

## Excluding folders: the rules

Per source in the config:

```json
"sources": [
  { "type": "Project", "number_pattern": "…",
    "exclude": ["Admin/Payroll", "*/Private", "**/Personnel", "Archive/**/Old"] }
]
```

Paths go from the root of the drive; `*` stands for exactly one folder name, `**` for any number
of levels; upper and lower case do not matter; everything below an excluded folder is excluded
too. `vbkb check` reports an entry that matches no folder. For single folders there is also
`storage.blocklist`; a folder in it stays locked even after it is renamed.

## Mounting a Windows share under Linux

Mount the share read-only, with a user of its own:

```sh
sudo mkdir -p /mnt/projects
sudo install -m 600 /dev/null /etc/vbkb-smb.cred      # username=…, password=…, domain=…
```

Line in `/etc/fstab` (`x-systemd.automount` mounts the share on first access and again after it
was lost):

```
//fileserver/projects  /mnt/projects  cifs  credentials=/etc/vbkb-smb.cred,ro,vers=3.1.1,sec=ntlmssp,uid=kb,gid=kb,iocharset=utf8,nofail,_netdev,x-systemd.automount  0  0
```

Then `sudo systemctl daemon-reload` and `sudo systemctl restart remote-fs.target` (or a reboot);
the path of the data source is then `/mnt/projects`.

- **Sign-in:** a domain user with read rights only, via NTLMv2 (`sec=ntlmssp`). SMB signing, the
  default since Windows 11 24H2 / Server 2025, works with the Linux client.
- **NTLM blocked:** Windows Server 2025 can block NTLM for SMB. Then the scan machine needs
  Kerberos (`sec=krb5`) and an entry in Active Directory — set that up with whoever runs your
  domain.
- `iocharset=utf8` keeps umlauts and other special characters in file names intact.
