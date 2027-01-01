<h1 align="center">vbkb — VectorBrain Knowledge Base</h1>

<p align="center">
  <b>Your file server, readable for people and AI — without moving a single file.</b><br>
  Ask it from anywhere, by mail or Telegram.
</p>

<p align="center">
  <a href="COPYING.LESSER"><img alt="License: LGPL-3.0" src="https://img.shields.io/badge/license-LGPL--3.0-blue"></a>
  <img alt="Status: open beta 0.9.2.0" src="https://img.shields.io/badge/status-open%20beta%200.9.2.0-orange">
  <a href="https://github.com/vectorbrain-ai/knowledge-base/actions/workflows/tests.yml"><img alt="Tests on Windows and Ubuntu" src="https://github.com/vectorbrain-ai/knowledge-base/actions/workflows/tests.yml/badge.svg"></a>
</p>

<p align="center">
  <a href="https://www.vectorbrain.de"><b>Website</b></a> ·
  <a href="#documentation"><b>Documentation</b></a> ·
  <a href="https://github.com/vectorbrain-ai/knowledge-base/discussions"><b>Discussions</b></a>
</p>

<p align="center"><b>English</b> · <a href="README.de.md">Deutsch</a> · <a href="README.es.md">Español</a></p>

<p align="center">
  <img src=".github/assets/admin-overview.png" width="900"
       alt="The administration in the browser: the scan machine runs without a fault, next waking, use of the AI quota and work of the AI">
</p>

vbkb is a service you install on any computer — your own PC, a small home server or the file
server of a company. That computer, the *scan machine*, reads your folders where they are, keeps
a dossier per case and writes everything as Markdown into a folder of its own, the *memory*. Your
AI reads the memory, on the same computer or at any workstation in the network. Your files stay
untouched.

**Where it belongs:** vbkb goes in the direction of SharePoint with Copilot, not in the direction of
Paperless-ngx. The AI answers questions from your company's documents, only openly and on your own
server.

**One computer is enough.** The network is an option, not a requirement — see
[Two ways to set it up](#two-ways-to-set-it-up).

> [!NOTE]
> **Open beta, version 0.9.2.0.** Tested on Windows 11 and Ubuntu LTS with opencode and Claude Code.
> Settings and memory formats may still change before 1.0 — read the release notes before you
> update.
> Found a bug? [Report it](https://github.com/vectorbrain-ai/knowledge-base/issues/new/choose).
> Questions and ideas go to [Discussions](https://github.com/vectorbrain-ai/knowledge-base/discussions).

## Who it is for

vbkb is built for businesses with a **large archive**: years of work in folders, as documents
that are not text yet — PDFs, scans, Word, Excel, mail. Whether one person or a whole office
works with it does not matter; the size of the archive does.

- **Best fit: an archive cut per project or client** — engineering and planning offices, trades,
  construction, project and service businesses, law firms and consultancies. You get the full
  text of every document and a dossier per project or matter on top.
- **Also fits: an archive sorted your own way** — offers in one folder, invoices in another,
  correspondence in a third. Everything is read and searchable, just without dossiers.

It is not worth it if your files are already plain text, or if you work on one long project:
your AI can read those directly.

## Isn't that the same as Paperless-ngx?

No, it is built for a different job. **Paperless-ngx** is an archive: you put invoices, receipts and
mail into it, and they are tagged and managed there. It is very good at that.

**vbkb** does not manage receipts. It reads the folders a company has been working in for years,
with contracts, plans, offers and correspondence, and leaves them where they are. Each case gets a
dossier, and your AI uses it to answer everyday questions. The front office asks: Who is the client,
who is the contact, and what is the phone number? The engineer asks: Where do the expert report and
the bill of quantities contradict each other? The boss asks: What did we agree back then?

The two run well side by side: Paperless for the receipts, vbkb for the projects.

## And Microsoft 365 Copilot?

That is the closer comparison: there, too, an AI answers questions from the company's documents.
Copilot is made for data that lies in the Microsoft cloud. **vbkb** opens up the file server that has
grown over the years right where it stands, without a move, and creates a dossier for each case by
itself, if you like only for cases from a cutoff date on. For this job it can replace Copilot. For
meetings and working in Word it cannot, with mail it so far helps only in Thunderbird, and it does
not know permissions per person yet.

- **Free and open.** The source code is open and the program costs nothing, not per employee either.
  You only pay for the AI you choose.
- **Your dossiers stay on your server**, as plain text files that can be read without vbkb too.
- **You decide which AI works with them.** Only what the AI has to read for its work goes to its
  provider. With a local model everything stays in-house.

## What makes it different

Keep working in your folders as before. vbkb keeps a mirror of them as a knowledge base — always
up to date, as a service — and you reach it with your AI, by mail and by Telegram.

- **Nothing changes for you.** Keep working in your folders exactly as before — same
  structure, same habits, no migration. Open your AI next to it and work with your documents
  right away.
- **Read once, ready for every question.** Every document, scans included, is read once and
  kept as plain text, and read again only when it changes. Where your folders are cut per case, the
  AI then writes the dossiers one after another; the text of a case is searchable long before its
  dossier is finished. How long that takes is in
  [Introducing vbkb in three phases](docs/setup-vbkb.md#introducing-vbkb-in-three-phases). Your AI
  searches finished text instead of opening PDFs again for each question — faster, cheaper, and it
  finds what a scan hides.
- **All in one package.** Reading in place, a dossier per case, and access from the road by
  mail and Telegram — originals sent back, documents filed into the right folder — in one
  service on one computer.
- **Your file system is the interface.** Built for local data, with no connectors to maintain.
  A cloud drive works as soon as you mount it as a folder. The whole system runs independently
  of outside services — unless you choose an AI service; with a local model, everything stays
  in-house. Mail and Telegram are optional and connect directly from your machine — any mail
  provider, no service in between, no open port.

## What it does

<p align="center">
  <img src=".github/assets/memories.png" width="900"
       alt="The memories: workstations read the shared memory, the scan machine reads the files on the server and writes the memory">
</p>

- **Reads in place.** Your folders stay where and as they are. No second data store, no
  migration, no upload — your folders remain the truth.
- **Runs anywhere.** One PC, a home server or the company's file server, Windows or Linux. The same
  service for one person or a whole office.
- **A test before the first reading.** The structure test looks only at the names of your folders and
  files and tells you what would be missed or read wrongly. If you like, it repeats itself regularly.
- **Protected areas.** A department such as accounting can have a memory of its own that the others do
  not see. The access rights of your server keep them apart, and the permissions check shows where
  someone could open a memory but not the originals. It reports, it does not guarantee. See
  [Setting up a protected area](docs/setup-vbkb.md#setting-up-a-protected-area).
- **One dossier per case.** Key facts, parties, dates, amounts, open points and a document index.
- **Points out contradictions.** Where the AI notices that documents disagree, the case page shows
  both values and where they come from. You tell your AI which one applies, and the matter is
  settled. In the administration you say in your own words which contradictions are shown.
- **Reads almost anything.** PDFs including scans (OCR, up to 30 scanned pages per file unless you
  raise the limit), Word, Excel, old Office files, mails and archives.
- **Plain files, any AI.** The memory is Markdown and plain HTML: start page, case pages,
  full-text search. Any AI at the workplace can read it, and so can you.
- **Work through your mail with it.** Optional, for Thunderbird: one click files a mail or its
  attachments in the right folder of the case. One sentence such as "answer that Friday is fine and
  enter the appointment" prepares both. For anything bigger you hand the mail to your AI and write
  the answer together. You read every answer and send it yourself.
- **Ask from the road.** Optional add-ons: ask by mail or Telegram, have originals sent to you,
  file a document into the right folder by one sentence.
- **Runs on its own, within your limits.** A service that looks for changes every few
  minutes, nightly reconcile, heartbeat and fault mail. The AI round runs on the AI agent opencode with the model you choose — your API
  key, a local model or a free one — and stays inside a daily and monthly budget you set.
- **Settings in the browser.** `vbkb admin` opens the administration on the scan machine: what it is
  doing right now, every setting with an explanation, passwords and keys, and backups of the
  settings that you can restore.
- **Dossiers cut to your business.** An editor in the administration shows what stands in a dossier
  as a tree. Start from a template, such as law office or construction company in German or equipment
  supplier in English and Spanish, and change it. Before you save, it says what that means for
  dossiers that are already finished.

<p align="center">
  <img src=".github/assets/admin-waking.png" width="900"
       alt="The page Waking and sleeping: a plan of the week with the quiet window, the hours for archived cases and every wake time">
</p>

<p align="center">
  <img src=".github/assets/questions-from-the-road.png" width="900"
       alt="Questions from the road: the phone writes to the mailbox or the Telegram bot, the scan machine fetches, answers from the memory and files documents">
</p>

## What it is built for

**One unit, one matter.** vbkb assumes a file server whose folders are cut per project, order or
matter: each case folder belongs to exactly one thing, so every fact has one current value per
case. That fits engineering and planning offices, trades, project businesses — and law firms
whose files have one subfolder per matter (the matter is the case, the client a party).

It does **not** fit a folder that mixes several running matters, such as one client folder with
four proceedings in it. The program runs, but the dossier comes out wrong: older valid values get
pushed aside, and contradictions appear that are none.

Folders without a case number can be read too (folder pages, document index, full text), just
without a dossier; you choose that during the setup. What each of those folders is for, you tell
your AI yourself.

## Two ways to set it up

- **With a server:** the files lie on the file server, vbkb runs on a scan machine of its own or
  on the file server itself, and every workplace reads the memory over the network.
- **On one computer:** everything on the machine you work on — the files on a local data disk,
  vbkb as a service beside them, the memory in a folder of its own, and your AI reading it right
  there. With the add-ons for mail or Telegram you still reach your data from on the road.
  [Setting up by hand with the demo data](docs/setup-vbkb.md#setting-up-by-hand-with-the-demo-data)
  runs exactly like this.

The rules are the same for both. On one computer, keep in mind: on Windows the service runs only
while you are signed in, and questions from the road are answered only while the computer is awake.
In the [energy saving mode](docs/setup-vbkb.md#continuous-operation-energy-saving-mode) the computer
may sleep in between; vbkb wakes it at set times, and a waiting question is answered then.

## Getting started

Ubuntu LTS or Windows 10/11, `uv`, Tesseract and Poppler; the AI agent opencode for the AI round —
or Claude Code, if you have a Claude subscription. Everything step by step is in the
**[setup guide](docs/setup-vbkb.md)**:

- **[Setup with your AI agent](docs/setup-vbkb.md#setup-with-your-ai-agent)** — your AI agent goes
  through the setup with you, on the scan machine and on every workstation. If you want to look first,
  it fetches an invented example company with finished dossiers: ask it questions, try out settings.
- **[Setting up by hand](docs/setup-vbkb.md#setting-up-by-hand-with-the-demo-data)** — about
  15 minutes on one computer, with invented demo data.
- **[Continuous operation and energy saving mode](docs/setup-vbkb.md#continuous-operation-energy-saving-mode)**,
  **[updating](docs/setup-vbkb.md#updating)**, **[everyday commands](docs/setup-vbkb.md#everyday-commands)**
  and **[excluding folders](docs/setup-vbkb.md#excluding-folders)**.

## Known limits

- **AI:** the AI round runs with opencode (the default) or, with a Claude subscription, with
  Claude Code. Other AI agents can read the memory; to fill the dossiers they need a connector of
  their own.
- **Costs:** the budget counts what opencode reports after each run, so one run can go past it. A
  model that reports no cost is not held back by it, and vbkb then pauses the work on archived cases
  unless both limits are switched off (`-1`). With a paid API key, also set a prepaid credit or a
  monthly limit with the provider. Free models send your documents to a foreign
  server — use them with test data only.
- **Systems:** tested on Ubuntu LTS and Windows 10/11; macOS is not supported.
- **Windows service:** runs only while the user who set it up is signed in.
- **Waking:** whether vbkb can wake a sleeping computer in energy saving mode depends on the
  hardware and the power settings of the system.
- **Mail assistant:** Thunderbird 140 or newer, not from Snap or Flatpak. Outlook is not supported.
- **Folder layout:** one case folder per matter (see [What it is built for](#what-it-is-built-for)).
- **Security:** the scan machine reads documents from strangers, and AI can be misled by what it
  reads. Run it without admin rights, as the [setup guide](docs/setup-vbkb.md) describes — and
  tell us what you find ([SECURITY.md](.github/SECURITY.md)).

## Documentation

- **[Setup guide](docs/setup-vbkb.md)** — requirements, setup with your AI agent or by hand,
  continuous operation and energy saving mode, everyday commands, updating.
- **[Tinkerer's guide](docs/tinkerers-guide.md)** — everything beyond the defaults: optional
  features, questions by mail and Telegram, sending originals, filing from the road, the web
  pages on your own web server.
- **[Configuration](docs/configuration.md)** — every setting with its default and explanation,
  core and add-ons, generated from the program.
- **[Admin interface](docs/ai/admin-interface.md)** — `vbkb admin`: overview, settings, passwords and
  backups in the browser; technical, written for an AI.
- **[Adding a language](docs/new-language.md)** — a new language is a set of files, no code.
- **[Memory interface](docs/memory-interface.md)** — places and formats in the memory, for your
  own monitoring or tools.
- **[User guide](docs/user-guide.en.md)** — for staff at the workplace: the case pages, notes,
  contradictions, requests, asking the AI; questions from the road by [mail](docs/user-guide-mail.en.md) and
  [Telegram](docs/user-guide-telegram.en.md); the
  [mail assistant for Thunderbird](docs/user-guide-mail-assistant.en.md).
- **In the memory** — the setup places the docs for the AI there, so the AI at every workplace
  can answer questions about vbkb.

## Built with Claude Code

Claude (Anthropic) is co-author of the code. See [AI-DISCLOSURE.md](AI-DISCLOSURE.md).

## License

GNU Lesser General Public License, version 3 (LGPL-3.0-only) — open source. You may use, change
and set up vbkb freely, for yourself or for others, also against payment. If you pass on a changed
vbkb, you must publish your changes to vbkb under the same license. Add-on modules that use vbkb
only through its interfaces may carry their own license. Full texts in
[COPYING.LESSER](COPYING.LESSER) and [COPYING](COPYING) — the LGPL builds on the GPL.

Copyright 2026 Solar Software Teneriffa S.L. ([VectorBrain](https://www.vectorbrain.de)). The license does not cover the name
VectorBrain.

Contributions welcome — especially other operating systems, other AIs and further languages.
Contributions are accepted under a contributor license agreement (CLA).
