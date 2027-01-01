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
dollars unless you set others during the setup. `-1` means unlimited, `0` means: spend nothing, the
AI stands still. It counts what opencode reports after each run, so one run can go past it, and a
paid model whose price opencode does not know counts as 0. **With a paid API key, also set a prepaid
credit or a monthly limit with your provider.** If the last AI session reports no cost, the archived
cases (cases without new files in the last seven days) pause, and `vbkb check` reports a fault. So if
your model costs nothing, set both limits to `-1`. Details:
[AI budget](tinkerers-guide.md#ai-budget).

### Claude Code with a Claude subscription

Install Claude Code and sign in with your subscription on the scan machine. During the setup, choose
"Claude Code – with a Claude subscription". The brake holds back the archived cases so that they use
only a part of your subscription; requests and active cases may use it up completely
([AI quota](tinkerers-guide.md#ai-quota-the-brake)).

## Setup with your AI agent

Start your AI agent and tell it where the setup skill is:

> **"Run the skill in the folder `~/vbkb/code/skills/vbkb-setup`."**
> (Windows: `C:\vbkb\code\skills\vbkb-setup`)

You copy nothing: the AI agent reads the skill there and puts it into its own skill folder at the
end of the setup.

**Want to look first?** At the start it asks whether you want to begin with your own folders or with an
example company. There are three invented British companies to choose from: a building contractor, a
supplier of catering equipment and an accountancy practice, each with documents and finished dossiers.
It costs nothing and only needs the internet for the download. You ask questions there and try out
settings; your own files are not touched. Then say: "I want to start with my own data." The AI agent
takes over what you like and asks for the rest anew. When you no longer need the example, delete its
folder.

With your own folders it goes through with you:

- whether you want **dossiers or only the search** (see
  [With or without dossiers](#with-or-without-dossiers));
- the **memory**, the work folder and the log folder;
- the **data sources** — as many drives and folders as you like. Before that it asks whether it may
  see the names of your folders and files. If you say no, you describe your filing to it and run the
  commands that show names yourself;
- which **folders must never be read** (personnel files, payroll, private matters);
- the **structure test**: does your filing fit these settings? (see
  [The structure test](#the-structure-test));
- the **features** and the add-ons you want;
- the **AI agent**, the model and the budget. For this it asks you to run two commands yourself in
  the terminal (`vbkb ai-agent`, `vbkb ai-quota`), because they ask their own questions there;
- what the **dossier** contains, and whether there is a **cutoff date**: cases whose newest file is
  older do not get a dossier on their own (see [Phase 2: Old cases](#phase-2-old-cases)). What counts
  is the date the file was changed, not the year in the folder name. Check beforehand that these dates
  are right: copying to another server may have set them anew.

It writes the settings itself. Then it makes the first run with you:

- **One case as a test:** it lists all folders and reads one case in. You look at the result
  together. In scans, the text recognition reads at most 30 pages per file. If that is not enough,
  raise the limit (`read.ocr_pages`, in the administration "Pages per scan" on the page "Reading";
  `0` = no limit). You can also do this later: only the files that were cut off are then read again.
- **Starting continuous operation:** you do this yourself in the terminal right afterwards (next
  section). vbkb then reads everything else in by itself, the newest first. With a large file server
  this takes several days, with a very large one even longer; you do not have to wait for it. You can
  already search what has been read, have single cases moved to the front and go on testing. Set up the
  workstations of the staff when you are satisfied.
- **Skills for the workstations:** it puts them into the memory (folder `Skills`), with a template for
  the setup of the workstations. With AI it does this while vbkb is still reading, otherwise at the end.
- **Amount of AI work** (only with AI): the AI stays off until you say yes, and requested dossiers wait
  until then too. Do not run `vbkb ai-agent` before that, it switches the AI on. Come back when
  `vbkb ai-run --quota-report`, run twice about an hour apart, shows the same number under "Running, not
  yet prepared" and the number of open "Archived cases" has risen in between, or, with a cutoff date,
  the number at "full text only". It is also time if neither changes for half a day and the start page
  shows no fault. Then tell the AI agent "continue with the setup": it tells you how many active cases
  the AI prepares first and how much text that is. You say whether to start with that many, with fewer
  at first or not at all.
- **A test dossier:** together you pick a small case that the AI prepares right away. This shows you
  whether it works before the large rest has its turn.
- **Does the computer sleep?** If it always runs, everything stays as it is. If it sleeps at times,
  the AI agent sets up energy saving mode with you and asks whether vbkb may wake the computer
  (Part 3, [Continuous operation, energy saving mode](#continuous-operation-energy-saving-mode)).

Feel free to ask it along the way what a setting means or what it recommends.

**Network shares get a drive letter (Windows).** Claude Code asks before every read of a path
`\\server\share`, and the AI sessions of the scan machine cannot answer such a question. So the
setup gives every place the AI agent works with a drive letter: one that already points there,
otherwise it connects the share (only with your yes) and puts a shortcut `vbkb - connect X` into
the startup folder, which reconnects the drive at every sign-in. If the letter is already taken
by another share, the setup stops.

### With or without dossiers

Dossiers pay off if you have really many cases and your folders are neatly sorted. Otherwise take only
the search: every folder of the first level is then a **free folder**. Its text can be searched, but it
gets no dossier. For this the scan machine needs no AI and no budget. You can also use both side by
side, one per drive.

If you are unsure, start with the search. You can add dossiers later; just tell the AI agent on the scan
machine which drive you want dossiers for. vbkb then reads this drive in again.

**Old folders without a number:** if vbkb recognizes your cases by the number in the folder name, by
default it does **not** read folders without a number; only the nightly reconcile reports them. If you want
to be able to search them, tell the AI agent during the setup. It sets "Folders without a number" to
`general` and creates a data source for free folders ("Text only, no dossier"). Both are needed together.

### The structure test

The structure test shows, **before** anything is read in, what would be missing or read wrongly: loose
files next to the cases, for example, or an archive folder that would count as one single case. It reads
only the names of folders and files and changes nothing in your filing.

During the setup, the AI agent runs it with you. Later, for example when you rearrange your filing, tell it
on the scan machine: "Run the structure test". By hand, the command is `vbkb structure`. Go through the
messages together: some are solved by a setting, folders filed in the wrong place you move yourself. A
suspicion can also be wrong. Repeat the test until it says "Everything is explained" or you know that the
rest is meant to be that way.

> **The structure test does not recognize confidential folders.** You have to name what must never be read yourself, and before anything is read in for the first time.

If you like, the test repeats itself: in the administration on the page "Data sources" under "Structure
check". It lists all names every time; choose a long interval for a large file server.

### The permissions check

Everyone who may open the memory can read everything in it. The permissions check shows where somebody may
open the memory but not the folder the content comes from: a subfolder, for example, that only accounting
may read. The command is `vbkb permissions`. It changes nothing and writes its report into the log folder.
Before you run it, create the empty folder for the memory with its permissions, otherwise there is nothing
to compare.

- **Violation:** settle it before anything is read in. If it is a subfolder with narrower permissions, you
  have four options: block the folder; take the read permission there away from the scan user; share the
  memory only with those who may read everything; or move the content into a main folder of its own and set
  up a [protected area](#setting-up-a-protected-area) for it.
- **Not checkable:** the reason stands beside it. Check the place yourself on the file server or NAS.
- **Nothing found:** a good sign, but no proof. The check does not see who is a member of a group or which
  permissions single files have.

The AI agent answers questions about the report. The check runs regularly if you switch it on in the
administration on the page "Computer and folders". You do not get a message then; look into the report.
If a drive or a memory is out of reach at that moment, there is no report; the check tries again the next
day.

## Continuous operation

During the first run the AI agent asks you to start continuous operation yourself, in the code
folder. The script only shows the AI agent and the budget and asks nothing; as long as the AI is waiting
for your yes, it shows no AI agent as set. After that you can change both at any time with
`vbkb ai-agent` and `vbkb ai-quota`.

### Linux

```sh
./vbkb_setup.sh --setup
```

This writes and starts the systemd user services and links the command `vbkb` into `~/.local/bin`.
The service and the AI process run all the time; every 15 minutes systemd starts them again if they
are no longer running. The reconcile runs every night at 04:30. The script ends with an error as long
as linger is off. Status: `systemctl --user list-timers 'vbkb-*'`; take it out again with `--remove`.

On Linux vbkb keeps the computer awake only while it works, and for a short time after. For
continuous operation, switch off the automatic sleep of the system. If the computer is to sleep in
between, leave it on and switch to energy saving mode (Part 3,
[Continuous operation, energy saving mode](#continuous-operation-energy-saving-mode)).

### Windows

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

This sets up the service, the AI process and the nightly reconcile in the Task Scheduler. It can take
up to 15 minutes until the service and the AI process run. In continuous operation vbkb keeps the
computer awake all the time. The tasks run only while the user who set them up is signed in (no
stored password, no admin rights). Keep that user signed in on the scan machine — lock the screen, do
not sign out — and sign in again after every restart; until then nothing runs.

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

**With Claude Code we recommend auto mode.** Claude Code then checks most steps itself instead of asking
before each one, and usually enters notes and contradictions without interrupting you. For normal office
work this is the right choice; if you have to approve every step yourself, stay with being asked. You get
fewer questions, but there is no guarantee. The setup does not switch it on, you do:

- **Desktop app:** with the mode selector below the input field.
- **Terminal:** with Shift+Tab.

If it is not offered, the administrator of your Claude account may have switched it off.

## Mail assistant for Thunderbird, if you want it

With the mail assistant, the AI works on mails from Thunderbird. A button at the mail opens a small window:
there you file the mail or its attachments in the right case with one click, or write a short instruction
in the text field, such as "Reply that we will check it by Friday". For anything bigger, you hand the mail
over to your AI agent and work on it with the agent in a conversation. You always send the mail yourself.

The setup of the workstation does not install it and does not ask about it. Once the workstation is ready,
tell your AI agent:

> **"Set up the mail assistant."**

It guides you through: you start a small setup program yourself, install an add-on in Thunderbird and check
its settings. No admin rights are needed.

- **Python 3.14** is needed by the helper program that connects Thunderbird with the AI. If it is missing,
  the setup gets it: on Linux with `uv` from astral.sh for your user account, on Windows from
  www.python.org (about 12 MB), only into the folder `vbkb-mail\program` in your user folder. If a firewall
  blocks these addresses, allow them or install Python 3.14 yourself beforehand.
- **By hand:** if you want to do every step yourself, tell the AI agent so, or follow the instructions in
  `manual-setup.md` in the folder `skills/vbkb-mail/assets` of the program.
- **After an update of vbkb** the mail assistant does not renew itself. Say the sentence once more, and then
  install the new add-on.

Using it, privacy, renewing and removing:
[Mail assistant for Thunderbird](user-guide-mail-assistant.en.md).

## Scan machine and workstation on one computer

That works: set up the scan machine first, then the workstation on the same computer.
If the computer is to sleep at night, read Part 3, "Continuous operation, energy saving mode".

# Part 3 – In operation

## Introducing vbkb in three phases

Every case goes through two steps: first the scan machine **reads** its documents, then the **AI** writes
the dossier from what was read. The computer has usually finished reading after several days; for the
dossiers of a large stock the AI needs months. So you can search the full text of a case long before it
has a dossier.

| Phase | What happens | How long |
|---|---|---|
| **1. Reading** | The scan machine reads the whole stock, the newest first. The AI already prepares the active cases. | several days with a large file server, even longer with a very large one |
| **2. Old cases** | Everything has been read, and the staff work with it. Bit by bit, the AI writes the dossiers of the dormant cases. | weeks to many months, depending on the amount and the AI quota |
| **3. Everyday work** | The old cases are done. Only what changes from day to day is added. | permanently |

If you have only free folders and no cases, there is no phase 2: everyday work begins after the reading.

**Dossier and full text** have different jobs. The dossier gives you the overview of a case, and the AI
answers questions across all cases from the dossiers. The full text is there for working on a case you
already know; the AI searches the texts of all cases only if you agree. If someone needs the dossier of a
dormant case sooner, they tell their AI: "Make a dossier for 1234".

### Phase 1: Reading

Let the computer work day and night. Reading goes on around the clock anyway. The AI, however, waits for the
night and the weekend by default. As long as nobody works with the memory yet, it does not have to: switch to
energy saving mode ([Switching to energy saving mode](#switching-to-energy-saving-mode)), and the AI works
during the day too. As long as there is something to do, the computer stays awake. For this phase, that
applies to a very large stock as well; whether you keep it that way afterwards, you decide in phase 2.

The phase is **finished** when the report of the nightly reconcile says "not ingested yet 0 folders" in the
line "File store". If the same small number stays there for several nights, these folders cannot be read.
Ask the AI agent on the scan machine: "Has everything been read in, and what is holding up the rest?"

### Phase 2: Old cases

Now the staff work with the memory, and alongside them the AI works through the dormant cases. The program
calls them "archived cases". How fast this goes depends on the AI quota.

**Our recommendation for companies with Claude: a subscription of its own just for the scan machine.** Then
the staff and the scan machine take nothing away from each other, and it may use up almost all of its quota.

**If both share one subscription,** give the archived cases hours of their own when nobody is working, and
small shares:

| What | In the administration | Setting |
|---|---|---|
| Hours for archived cases | page "Operating times" | `times.legacy_window_start`, `times.legacy_window_end` |
| Days on which they run around the clock; only has an effect together with hours of their own | page "Operating times" | `times.legacy_rest_days` |
| Limits with a Claude subscription | page "Brake" | `quota_brake.legacy_share_5h`, `quota_brake.legacy_share_day`, `quota_brake.legacy_week_limit` |
| Limits with a budget in dollars | page "Cost limit" | `quota_budget.legacy_share_day`, `quota_budget.legacy_month_limit` |

There is no perfect setting in advance. An example: the archived cases start at 19:00, someone works until
22:00 for once, and at 21:00 their 5-hour window is used up. `vbkb ai-run --quota-report` shows whether it
was the scan machine. In that case, let the archived cases start later or lower their share of the 5-hour
window.

**Not every old case needs a dossier.** With a cutoff date (`ai.legacy_prepare_from`), the AI does not
prepare dormant cases on its own if their newest file is older. Their full text can still be searched, but
they are missing from the search across all cases. They still get a dossier if a file is changed on or after
the cutoff date, or if someone requests one.

The phase is **finished** when `vbkb ai-run --quota-report` shows "nothing open" in the line "Archived
cases". Until then, the line says how many are still open and roughly when they will be done.

### Phase 3: Everyday work

The scan machine now reads only what is new or has changed, and the AI keeps the dossiers up to date. It
usually no longer needs a subscription of its own for this. If it shares one with the staff again, set the
limits for archived cases back to small shares. Energy saving mode can stay on: the computer sleeps when
there is nothing to do.

## The administration in the browser

The administration page shows you whether the scan machine is running, and there you change almost all
settings yourself, each with a short explanation. You do not have to use the page: your AI agent can
set the same things for you.

**Opening:** on the scan machine, start `vbkb_admin.sh` in the code folder (Linux) or double-click
`vbkb_admin.cmd` (Windows). The page can be reached only on this computer. It closes with "Close the
administration" or after 30 minutes without use (the default); the scan machine keeps working. If it
has no screen, the appendix helps ("Administration without a screen on the scan machine").

**Changing and saving:** change what you need and press "Review and save". You see every old and new
value, enter a reason and press "Save". The change applies from the next round of the scan machine.
Passwords are saved one by one with "Set"; they are never shown. Settings that are rarely needed
appear when you switch on "Advanced".

**Structure of the dossier:** on the page "Dossier" you decide what the dossiers contain and what the AI
looks for. On the left you see the structure as a tree, on the right you edit the place you have selected. A
"snippet" is a part of the dossier on one topic, which the AI writes following an instruction of its own.

- **Starting with a template:** under "Templates" you take over a whole structure or single snippets. A
  whole structure replaces your sections, header fields and value lists; the list of parties stays. It
  also brings keywords, which are added to yours, and a text for "Which contradictions are shown". The page
  takes that text over only if your field is empty.
- **Adding something of your own:** "New snippet" takes you in five steps from the question the dossier
  should answer to the place on the project page.
- **Checking search patterns:** for date, postal code and mail address, "Try it on a text" shows you at once
  what the pattern finds.

"Undo" takes back the last step; until you save, nothing applies yet. Before saving, read under "What this
means for finished dossiers" what the AI writes anew and what stays. A new field, for example, makes it write
that part anew in all finished dossiers; this uses AI quota.

If you change only the instruction to the AI, finished dossiers stay as they are. If they are to follow the
new instruction too, press "Fill anew in all finished dossiers" at that part and save. This uses AI quota as
well, a lot of it if you have many dossiers.

Until the AI has written a dossier anew, the text so far stays there. Only if it no longer fits the changed
structure does it say "not captured yet" in that place.

**What matters to your company:** this is the name of an area on the page "Dossier", in the tree under "How
the AI reads documents". Here you tell the AI what is important in your documents:

| Field | What you enter | What a change sets off |
|---|---|---|
| "Keywords" | single words that make up a case, such as "deadline" or "termination". The AI is given the places in long documents where they appear | The AI reads long core documents again and adds to the key facts. Finished texts in the dossiers stay until you fill the part anew |
| "Which contradictions are shown" | in your own sentences, which contradictions between documents count and which do not, such as "amounts only from a difference of 100 euros". Empty means: all are shown | The AI sorts the open contradictions anew, without reading documents. Until then, all open ones are shown |
| "Hints for reading the documents" | peculiarities of your company, such as what an abbreviation means | **The AI reads all documents again. This uses a lot of AI quota** |
| "Hints for writing the dossier" | how the AI should phrase things and what it should watch for | applies to dossiers written after that |

With a large case, not all core documents fit into one AI session. The AI then needs several, and until it is
done the project page says "Papers from … not yet incorporated".

**Backups:** on the page "Backups", "Create backup" keeps the current state of the settings, and
"Restore" brings it back; before that you see what will change. Passwords, dossiers and documents are
not included. Saving does not create a backup by itself, restoring does so beforehand.

Only the settings come back, not the content of the dossiers. If this brings back a field that you had
removed, it may stay empty in finished dossiers; the page does not point this out. In that case, press "Fill
anew in all finished dossiers" at that part.

**Waking and sleeping:** whether the computer may sleep is chosen on the page "Operating times" under
"Operating mode", the wake times on the page "Waking and sleeping". Both show what the week then looks
like. If the page asks for the setup after saving, run the setup again; otherwise the old plan keeps
waking the computer. How to do that is described under
[Switching to energy saving mode](#switching-to-energy-saving-mode).

## Adding a data source

Tell the AI agent on the scan machine, for example "take in the offers folder too". It enters the
source and publishes the skills again. Then say "set up this workstation" once more on every
workstation — it asks only for the path of the new source.

Here too, the AI agent first runs the [structure test](#the-structure-test). Before that, tell it which
folders must never be read.

## Excluding folders

Personnel files, payroll and other private folders should never be read. Tell the AI agent on the
scan machine which folders stay out, for example "never read the folder Personnel". Files from these
folders are not sent by mail or Telegram either.

**The block applies to the scan machine, not to the AI at the workstation.** That AI can open every file
that the signed-in employee may open on the server. So always protect confidential folders with the access
rights on the server as well.

Exclude such folders before the scan machine reads them. A block only affects future reading, even if you
enter it in the administration under "Excluded folders": what the AI has already written into a dossier
stays. If you block a whole case only later, its dossier, the notes and the parties stay in the memory.

**Caution:** a block does not apply to a folder below it that you have entered as a data source of
its own. That folder needs its own block. The rules behind it are in the appendix ("Excluding folders:
the rules").

## Setting up a protected area

If a department is to have a memory that the others do not see, accounting for example, you set up an area of
its own for it. It runs on the same scan machine, but has its own config, its own memory and its own
processes. The structure of the dossier can be different too. Up to about four areas are easy to manage.

**Condition:** every area needs a main folder of its own. vbkb cannot turn a folder with restricted access
inside a shared drive into an area, and it does not carry over permissions for single files or notes.

> **Whoever is an administrator on the scan machine or signs in as the scan user sees all areas.**

The easiest way is to tell the AI agent on the scan machine "set up a protected area". You always set the
permissions yourself.

For all commands here, sign in as the **scan user**, for the setup too, and open the code folder. Otherwise
the permissions check applies to the wrong account, and the tasks run under it. On Windows, in PowerShell, it
is `.\vbkb.cmd` instead of `vbkb` everywhere.

### 1. Cleaning up the memory that everyone uses

Only needed if there already is a memory for all. It must not read the protected folder, and what it has
already read from it has to go. **Neither blocking nor moving deletes the dossiers, and the permissions check
does not see them.** So move the documents only after this step.

1. **Block:** in the config of this memory, enter under "Blocked folders" the folder in which the documents
   lie today. If the new main folder will lie in a drive that is read there, block it as well, before you
   create it. If you have already moved the documents, block the old place too. If the folder is itself a
   drive there, the paragraph below this list applies.
2. **Wait for a full pass:** it runs at night; `vbkb run --sweep` starts it at once, with
   `--config <path of the config.json>` if the config of this memory is not in the usual place (see step 3).
   It is done only at "Sweep finished". It deletes the texts of the documents and the folders that can only be
   searched.
3. **Delete dossiers:** the dossier of every blocked case stays, with everything the AI has written, and the
   notes. You find them by searching the memory for `excluded:` (head of `_Project.md`). Save notes you still
   need in a protected place and delete the whole folder of the dossier.
   **If only a subfolder of a case was protected,** its dossier carries no mark and can still hold content from
   it. Delete it too; the next full pass creates it anew without the subfolder. Also delete its files in
   `_Requests/findings` and `_Requests/findings/_done`, they hold values from the documents. Their names begin
   with the identifier of the dossier (`dossier_id` in `_Parts/key.json`; look it up before deleting).
4. **Look:** search the whole folder of the memory, file names **and file contents**, for the name of one of
   these cases and for a word without umlauts or accents that appears only in a document of this area. File
   contents on Linux: `grep -rIl "<word>" <memory>`, on Windows in PowerShell:

   ```powershell
   Get-ChildItem -LiteralPath "\\?\<memory>" -Recurse -File -Force | Select-String -SimpleMatch "<word>" -List | ForEach-Object Path
   ```

   The `\\?\` is part of it, otherwise files with long paths can be missing. If the memory is on a share, write
   `\\?\UNC\server\share\…` here instead of `\\server\share\…`.

   The word must not appear anywhere any more. The name can still appear: for up to 30 days in
   `Web/Activity.html`, also in `Web/Reconcile`, under `_Requests` and as a reference in another dossier. If the
   name itself is confidential, remove it there too.

**The inbox lies outside the memory** (setting "Inbox", `machine.exchange`): then this folder takes the place of
`_Requests`. In points 3 and 4, delete and search there too.

**The folder is itself a drive there:** do not take it out right away, otherwise the full pass cleans up nothing.
If its data source has **only this one drive**, enter `**` for it under "Excluded folders". If it has several,
`**` would empty the others too: then block every top folder of this drive one by one (folders of the same name
on the other drives of the source are blocked with them). Go on with points 2 and 3. Only after that take the
drive out. If you blocked the folders one by one, finally delete its folder "… (loose files)" in the memory too.

Think of the recycle bin, previous versions and backups of the server as well: whoever gets at them still finds
the old dossiers. Texts and names also remain on the scan machine: in the work folder, in the log folder, in the
folder for "Old logs" if one is entered, and in the session records of the AI agent (with Claude Code
`~/.claude/projects`). Make sure that only the scan user can open these folders; the
[permissions check](#the-permissions-check) checks that. With opencode, check the records yourself: the
permissions check does not know where they are.

### 2. Folders and permissions

Create a main folder on the file server, in it one folder for the documents and beside it one for the memory:

```
Accounting/
  Documents/      is read in
  Memory/         vbkb writes here
```

The memory must not lie **in** the folder that is read in; the setup refuses that.

- **Main folder:** access only for the group of the department and the scan user. The scan user is the same for
  all areas; it needs read permission for the documents and write permission in the memory.
- **Whoever may see several areas**, the management for example, gets read permission for each of these memories
  and the documents that go with them.
- **Work folder, log folder, folder of the config and password file:** separate ones for each area, on the disk
  of the scan machine, for the scan user only. The work folder holds the texts of all documents. The permissions
  check does not look at config and password file. Linux: `chmod 700 <folder>`; Windows: switch off inheritance
  and take the other users out. If you have entered a folder of its own for "Old logs", the same applies to it
  as to the log folder.
- **Inbox**, if you have moved it out of the memory: a folder of its own for each area, which only those may open
  who may also open the memory. It holds values from the documents. The permissions check compares the two.
- **Scan machine on Linux:** the memory needs a mount of its own with write permission. So that other users of
  the computer cannot read along, add `file_mode=0600,dir_mode=0700` to both mounts
  ([appendix](#mounting-a-windows-share-under-linux)).

Set the permissions first and then move the documents. Afterwards look at a subfolder: folders that were moved
can keep their old, more open permissions.

### 3. Config

Every area has its own `config.json` in a folder of its own, for example `_Config/accounting/config.json`.
Create this folder first. The first command then creates the file, the second opens the administration for it:

```sh
vbkb set machine.memory "<path of the new memory>" --reason "new area" --config <path of the config.json>
vbkb admin --config <path of the config.json>
```

Do not copy the config of another area: its allowlist, password file and mailbox would come along. Every command
by hand needs `--config`, otherwise it applies to the config in the usual place
(`_Config/pipeline/config.json` next to the code folder).

Enter work folder, log folder and data sources of the area, a file of its own for the passwords
(`machine.secrets_file`) and, if it is not to be English, the language.

**AI:** the documents go to the AI provider you choose in this config. Every area has its own budget count;
together they can therefore use more than is entered in one area. The sign-in to the AI applies to the whole
scan user, so to all areas.

#### Shared settings

What is to be the same in all areas you do not have to keep up several times. It stands once in a shared file,
`_Config/shared.json`, and every `config.json` points to it with this line:

```json
"base": "../shared.json"
```

A value in the `config.json` of an area takes precedence over the shared one. Lists are replaced as a whole, not
added to.

| | Settings |
|---|---|
| **Shared** | continuous operation or energy saving mode, quiet window, rest days and holidays, wake times; paths of the programs; language, company name, mail server for fault mails; limits for reading, regular checks |
| **Your decision** | structure of the dossier (only as a whole), rules for reading in, AI provider and model, AI budget (it applies per area) |
| **Always separate** | memory, work and log folder, inbox, password file, data sources, blocked folders, add-ons, mail and Telegram with their allowlists, recipients of the fault mails, page title, learned terms |

Let the AI agent on the scan machine do this: it creates the file and moves the values. After that, "change this
for all areas", "only in accounting" or "compare the configs" is enough.

By hand you change a shared value with `vbkb set … --config <path of the shared.json>`. For this file it
is normal that the check then reports memory, work folder and log folder as missing. Bear in mind:

- **The administration** (`vbkb admin`) always saves into the config of the area. A value changed there no longer
  follows the shared one.
- **Structure of the dossier:** if the `config.json` of an area has a `dossier.refill` of its own, its finished
  dossiers are not filled anew after a shared change. Move this entry along with the structure.
- **Energy saving mode, quiet window and wake times:** after a change, run the setup again for every area.
- **Backup:** the backups of the administration do not contain the shared file. Copy it before a change.

### 4. Checking before anything is read in

```sh
vbkb permissions --config <path of the first> --config <path of the second>
vbkb check <path of the config.json>
vbkb structure --config <path of the config.json>
```

Always name **all** areas to the [permissions check](#the-permissions-check): it also compares whether one area
reads folders of another. Settle every violation now, and where it says "not checkable", look for yourself first.
The check stops nothing, and what has been read in once stays in the memory.

### 5. Setup

**Linux:**

```sh
./vbkb_setup.sh --setup --area Accounting --config <path of the config.json>
```

**Windows:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup -Area Accounting -Config <path of the config.json>
```

After that the reading begins. The name may contain letters without umlauts or accents, digits, `_` and `-`. It
stands at the end of the services and tasks (`vbkb-service-Accounting`). The first area needs no name. Give name
and config again in every later setup, otherwise it applies to the area without a name. If the config already
belongs to another area, the script sets nothing up and names that area.

### 6. Final test

Only this test shows that the area is sealed:

- An employee who does not belong to it signs in at their computer. They must not be able to open the documents or
  the memory.
- In the memory for all, search for a case from this area, and ask the AI agent there about it. Neither of them
  should find any content. Otherwise step 1 is not finished.
- With mail or Telegram: someone who is not on the allowlist asks and gets no information.

### Mail and Telegram

Both are off in a new area. On the road the permissions of the file server do not apply; there the allowlist
alone decides. So every area needs **a bot, a mailbox, a password file and an allowlist of its own**
(`telegram.whitelist`, `mail.whitelist`). If someone changes department, take them out there too.

If employees can file documents from the road, switch off "Store in blocked folders" in the memory for all
(`mobile_upload.blocked_folders`). Otherwise this is also possible in an area that is blocked there.

### In operation

- **Updating** applies to all areas at once. If one area cannot be set up, for example because its config is not
  readable, all of them stay on the old version.
- **Removing an area:** Linux `./vbkb_setup.sh --remove --area Accounting`, Windows the script with
  `-Remove -Area Accounting`. Its programs are stopped; config, memory, work and log folder stay.
  At the end the script names the switches with which you set it up again.
- **Blocked or deleted later:** then too the dossier stays in the memory. If the content has to go, proceed as in
  step 1.
- **Confidential names:** a folder that the scan user may not open can still appear with its name in the folder
  directory. If the name itself is confidential, block the folder.
- **Several memories at one workstation:** the skills and the mail assistant work with one memory so far.

## Continuous operation, energy saving mode

vbkb has two operating modes. You can switch at any time; the easiest way is to tell the AI agent on
the scan machine "switch to energy saving mode" or "switch to continuous operation".

| | Continuous operation (default) | Energy saving mode |
|---|---|---|
| The computer | runs all the time | may sleep, vbkb wakes it at set times |
| Reading new and changed documents | at any time; in cases and free folders that have been dormant for more than seven days, some of it only in the daily full pass | as soon as the computer is awake, some of it in dormant folders only in the daily full pass |
| Heavy work: filling and updating dossiers, daily full pass | in the quiet window: at night from 22:00 to 06:00, all day on Saturday and Sunday | at once, as soon as the computer is awake |
| Requests and questions from the road | at any time | as soon as the computer is awake |

In energy saving mode the only brakes left on the AI are the budget or the subscription and, if you
have set any, hours of their own for archived cases. With a Claude subscription, bear in mind: the
scan machine and you share the windows of the subscription, and its work then falls into your working
hours. Once the staff work with the memory, continuous operation is the better choice for a very large
stock with a great deal of daily growth. How much is still open is shown by
`vbkb ai-run --quota-report`:

| Line | What it counts |
|---|---|
| "Running, not yet prepared" | cases with changes in the last seven days that the AI has never filled, and how much text that is; they come first |
| "To be refilled" | dossiers in which parts are still missing after the first filling or are to be written anew |
| "Archived cases" | cases without a change in the last seven days: filled, open and roughly when they will be done; "nothing open" means: all have been filled once. With a cutoff date, it also says how many have "full text only" |

### Switching to energy saving mode

Energy saving mode is a single setting: all seven days of the week count as a rest day. Run the
commands in the code folder, on Windows in PowerShell and with `.\vbkb.cmd` instead of `vbkb`; the
single quotes stay:

```sh
vbkb set times.rest_days '[0,1,2,3,4,5,6]' --reason "energy saving mode"
vbkb wake-times
```

`vbkb wake-times` shows the wake times for each day of the week or says why there are none. **Then run
the setup again**, because only the setup passes the wake times on to the operating system. The same
applies after every later change of the wake times; otherwise the old plan keeps waking the computer.
If you gave the setup a config location of your own or a time of your own for the reconcile, name both
again (Linux `--config`, `--reconcile-at`; Windows `-Config`, `-ReconcileAt`).

**Linux:**

```sh
./vbkb_setup.sh --setup
```

**Windows:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

**Switch on the automatic sleep in the system** if it is off, for example because you switched it off
for continuous operation. vbkb never puts the computer to sleep, your system does: set it there to
sleep after a time without use. Without this setting it stays on.

- **Linux:** in the power settings of the desktop or, without a desktop, with `IdleAction` in
  `logind.conf`.
- **Windows:** in the power options.

### Wake times

Three intervals in hours determine how often vbkb wakes the computer. `0` means: never wake then.

| Setting | Default | When |
|---|---|---|
| `times.wake_every_h` | 2 | on working days, from `times.wake_window_start` (8:00) until before `times.wake_window_end` (20:00) |
| `times.wake_free_day_every_h` | 2 | on the free days `times.legacy_rest_days` (Saturday and Sunday), in the same hours |
| `times.wake_night_every_h` | 6 | every night in the quiet window, from 22:00; if the archived cases have hours of their own (`times.legacy_window_start`, `times.legacy_window_end`), then in those |

Change an interval with, for example, `vbkb set times.wake_every_h 4 --reason "wake times"`. If vbkb
is not to wake the computer at all, set all three to `0`. Then run the setup again.

With the defaults vbkb wakes the computer every day at 4:00, 8:00, 10:00, 12:00, 14:00, 16:00, 18:00
and 22:00. The wake plan does not know holidays. While the computer sleeps, requests and questions by
mail or Telegram wait; if you use questions from the road, have it woken now and then.

The operating system does the waking:

- **Linux:** `vbkb-wake.timer` and `vbkb-wake.service` in `~/.config/systemd/user/`. If the setup
  reports "This computer cannot be woken by vbkb", the right to wake or a suitable clock is missing.
  Everything else runs; vbkb carries on as soon as the computer is awake.
- **Windows:** the task `vbkb-wake` in the Task Scheduler. The setup checks whether Windows may wake
  the computer ("Check of the wake timers") and changes nothing about it. If it reports "off" or
  "important wake timers only", change it yourself: Control Panel → Power Options → Change plan
  settings → Change advanced power settings → Sleep → Allow wake timers → **Enable**, on a laptop for
  both mains and battery. If it cannot read the setting ("not readable"), look in the same place. If it
  reports "Modern Standby (S0)", waking is not certain; the start page shows whether it worked.

### Staying awake and falling asleep

In energy saving mode vbkb keeps the computer awake while it works, on Linux as on Windows, and for
another 15 minutes after answering a question (`times.afterglow_min`), so that a follow-up question
does not have to wait until the next waking. When it falls asleep after that is up to the power
settings of your system.

After waking, vbkb carries on and catches up the nightly reconcile. If a data source is on a network
share, the connection needs one or two minutes after waking; the first round then reports a fault of
the start check, which clears with the next round. Fault alerts by mail come for it only if the fault
lasts an hour.

### Back to continuous operation

Enter only your rest days (0 = Monday to 6 = Sunday), here Saturday and Sunday:

```sh
vbkb set times.rest_days '[5,6]' --reason "continuous operation"
```

Then run the setup again as above; it takes the waking out. On Linux, switch off the automatic sleep of
the system. On Windows, vbkb keeps the computer awake all the time again.

## Changing the AI agent

Best with `vbkb ai-agent`. The command switches the matching cost control along with it;
`vbkb set ai.connector …` changes only the AI agent and leaves the wrong cost control in place. In the
administration, use the page "AI connector": if it suggests another calculation, switch that too.

## Updating

Tell the AI agent on the scan machine "update vbkb": it first shows you in a dry run what would change,
and waits for your yes. Or start it yourself in the code folder, first as a dry run, then for real:

**Linux:**

```sh
./vbkb_setup.sh --update --dry-run
./vbkb_setup.sh --update
```

**Windows:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Update -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Update
```

The script fetches the latest published version. It stops vbkb, waits until nothing of it is running
any more (ten minutes at most; if something still runs then, it breaks off and leaves the code as it
is), swaps the code and the libraries, sets up the services or tasks again, renews the docs in the
memory and starts vbkb again. On Linux, systemd ends whatever still runs 90 seconds after the stop.
Installed extras, such as speech recognition, stay; what was switched off stays switched off, except for
the tasks of the structure test and the permissions check: for them the setting decides. This takes a
few minutes. Do not interrupt it.

**The way back:** before the first step the script checks everything; if something is not right, for
example because files in the code folder were changed, it changes nothing. If a step fails after that,
or if you press Ctrl+C, it restores the old state by itself and names the reason. If that fails too, it
shows the steps to do by hand. If the update is cut off completely, for example by a restart, vbkb
stands still until you run the setup again (`--setup` or `-Setup`), with several areas for each one, with
`--area` or `-Area`; before that, run `uv sync --frozen`
in the code folder, with `--extra` for every extra. If you have a config location of your own or a time
of your own for the reconcile, name both again in the setup (Linux `--config`, `--reconcile-at`;
Windows `-Config`, `-ReconcileAt`).

**Renewing the skills.** Then tell the AI agent on the scan machine **"publish the skills"**. The
setup skill first compares itself with the code, renews itself if needed and then puts all skills
into the memory. The workstations get the new skills at their next start.

Python and all libraries are pinned (`.python-version`, `uv.lock`); they change only with a new
version.

### By hand, if the script does not know `--update`

If the setup script of your version does not know `--update` or `-Update`, update once by hand, in the
code folder:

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

Finally, renew the skills as above.

## Moving the scan machine

**The log folder must move too.** Only there is recorded what the AI has read from each document. If it is
missing on the new computer, the setup creates an empty one without warning you, and the AI reads the
documents of all finished dossiers once more. This uses AI quota.

1. **Stop the old computer first**, and do not start vbkb there again; two scan machines do not notice each
   other. Take out continuous operation in the code folder (Linux `./vbkb_setup.sh --remove`, Windows the
   script from Part 1 with `-Remove` instead of `-Setup`), with several areas for each one. This also stops
   the running programs. If the script on Windows names something that is still running, end it in Task
   Manager.
2. **Copy to the new computer**, before you set anything up there: the log folder, the config folder
   `_Config` and the file with the passwords. Take the work folder along too, otherwise the scan machine
   reads all cases in again. Copy the memory only if it is on the old computer.
3. **Set up the new computer** as in Part 1. Tell the AI agent right away that the scan machine has moved
   and where the copied folders are. These paths must be in the config before you start continuous
   operation.

If the memory is in a different place afterwards, say "set up this workstation" once more on every
workstation and give the new path.

## Moving the file server

If your documents move to another server, plan the move by hand. **Keep the old server until everything
works with the new one.**

1. **Bring the block list up to date** (page "Data sources", "Blocked folders"). Folders that were renamed or
   moved since they were blocked, or that are entered only with their identifier, are not recognized by the
   scan machine in the new place, and it would read them.
2. **Copy with the modification times of the folders**, while nobody is working in the folders: on Linux with
   `rsync -a`, on Windows with `robocopy <old> <new> /E /DCOPY:DAT`, not with `xcopy`. Set up the access
   rights on the new server yourself.
3. **Change the path**: page "Data sources", "Volumes on this computer". The names and the arrangement of the
   folders below it stay the same.
4. **Wait one night before anyone works in the folders again.** During this night the scan machine memorizes
   the folders in the new place.

If you do not copy the times or go back to work too early, single cases may get a new, empty dossier. Your
notes are then still in the old one.

If the path has changed at the workstations too, say "set up this workstation" there once more.

## Everyday commands

| Command | What it does |
|---|---|
| `vbkb admin` | Open the administration in the browser |
| `vbkb check` | Checks config, add-ons, AI connector, programs and places; changes nothing |
| `vbkb structure` | The structure test: shows, before the first reading in or after you rearrange your filing, what would be missing or read wrongly. Reads only names; the full report is in the work folder (`--report <file>`: in another place) |
| `vbkb permissions` | The permissions check: shows who may open the memory but not the original. With several areas, name each one with `--config <file>`; the report is in the log folder of the first |
| `vbkb run --case <no>` / `--sweep` / `--poll` | Ingest by hand: one case, all, or only the new and changed |
| `vbkb ai-run --once` / `--quota-report` | One AI round / show the budget or quota |
| `vbkb ai-agent` | Choose the AI agent and, for opencode, the model (`--show`: only show) |
| `vbkb ai-quota` | Show the warning and set the budget — with Claude Code the brake (`--show`: only show the values) |
| `vbkb wake-times` | Show the wake times of energy saving mode for each day of the week |
| `vbkb value <key>` | Show one value of the config |
| `vbkb set <key> <value> --reason "…"` | Change one value of the config, then check; short lists of numbers in single quotes, other lists and objects as JSON in a file: `--value-file <file>` instead of `<value>` |
| `vbkb set <key> <value> --preview` | Only show what the change means for finished dossiers, for example with a new structure of the dossier; writes nothing, no reason needed |
| `vbkb test-mail` | Send the test fault mail to all recipients |
| `vbkb docs` | Put the docs into the memory (done by the setup) |

On Linux the setup links `vbkb` into `~/.local/bin`; on Windows `vbkb` is the file `vbkb.cmd` in
the code folder (`.\vbkb.cmd check`). `vbkb` without a command lists all commands, including
those of the add-ons. With several areas, add `--config <file>` (with `vbkb check` only `<file>`).
What a setting means and what else can be set: ask your AI agent — with the
skill `vbkb-setup` it has the complete documentation and every setting.

# Appendix – For technicians

## Setting up by hand, with the demo data

If you would rather write every setting yourself or want to try vbkb first, set up a computer by
hand, in about 15 minutes. The demo data are in `demo/`: an invented catering equipment supplier
refits a hotel kitchen — one project folder with 45 files (mails, quotations, scanned orders,
drawings, delivery notes, site reports, invoices, photos). A few contradictions are built in on
purpose (postcode, house number, order value, a wrong project number, a misspelt name); the
dossier should find them. All companies, people, numbers and addresses are invented.

> **New data costs money.** The AI fills cases with changes in the last seven days in the quiet window until the budget or the subscription is used up. Only archived cases, those without changes for longer, have tighter limits of their own. A free model is enough for the demo data.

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
keeps 2 and 20; with a free model, enter `-1` both times) and the hours when the heavy work runs. The
model by hand: `vbkb set ai_opencode.model provider/model --reason "…"`; to give a single task type
its own model: [model choice](tinkerers-guide.md#test-the-model-choice-on-your-own-cases).

**4. Check and run once:**

```sh
vbkb check
vbkb run --sweep
vbkb ai-run --once
```

`check` changes nothing and names every problem. After the run the memory holds the start page,
the project page and the document index; after the AI round, the dossier.

Without a request the AI fills dossiers only in the quiet window, that is at night from 22:00 to 06:00
and at the weekend. If you want to try it on a working day in the daytime, make all days rest days
before `vbkb ai-run --once` and set it back with `'[5,6]'` afterwards:

```sh
vbkb set times.rest_days '[0,1,2,3,4,5,6]' --reason "trial"
```

**5. Continuous operation** as in Part 1. Without `--setup` or `-Setup` the script only shows what
it would do.

## Administration without a screen on the scan machine

If the scan machine has no screen or no browser, open the administration over SSH on your own
computer. Sign in from there with port forwarding:

```sh
ssh -L 8765:127.0.0.1:8765 <user>@<scan-machine>
```

In this session, start the administration, on Windows in the code folder and with `.\vbkb.cmd` instead
of `vbkb`:

```sh
vbkb admin --no-browser --port 8765
```

The command shows an address. Open it in full in the browser of your own computer; it contains a key
that is valid only until you close the administration.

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
`storage.blocklist`; a folder in it stays blocked even after it is renamed. In the administration both
are on the page "Data sources" ("Excluded folders" and "Blocked folders").

Both apply to reading in and to sending originals. Anyone who asks for a blocked file gets the same
answer as if it did not exist. If a folder below a block is entered as a source of its own, the block
does not apply there; enter it once more for that source.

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
- **Memory on the server:** a line of its own just for this folder, without `ro` and with a mount point of
  its own. There the user needs write permission.
- **Permissions check:** it needs the program `getcifsacl` (package `cifs-utils`).
