# Mail assistant for Thunderbird

**One button at the mail, and it is in the right folder, or the reply is prepared.** This is what the mail
assistant can do:

- **File:** It finds the case and the folder, and remembers which sender belongs to which case.
- **Carry out short instructions:** You write one sentence, and it prepares a reply, an attachment or an
  appointment.
- **Help in a conversation:** For anything bigger, your AI looks things up in dossiers and originals and
  writes the draft with you.

**You stay in control.** The mail assistant never sends anything: you read every reply and send it yourself.
It runs on Linux and Windows, with opencode and Claude Code, in German, English and Spanish.

### Switching it on

The mail assistant is optional and does not come to your computer by itself. Tell your AI at your
workstation:

> Set up the mail assistant.

It guides you through the installation. What happens during it, and how to do it without the setup, is in the
section “Installation”.

---

## At a glance

Open a mail and click **“Mail assistant”** at the top of the mail. A small window opens.

| You … | … and get |
|---|---|
| click **“File mail”** | the mail in the right folder of the case |
| click **“File attachments”** | every attachment in the right folder of the case |
| write “Reply that we will check it by Friday” in the text field | the finished reply in Thunderbird, with the quote and your signature |
| write “Enter the appointment” | an appointment that you add to your calendar with one click |
| click **“Edit with AI (in a conversation)”** and tell your AI “Take the mail” | a short summary and a draft that you change with the AI until it is right |
| click **“Get answer”** in the toolbar | the list of finished replies and appointments |

In the window, the case is called **“project”**. It means the same thing, even for a quote or an order.

## Filing a mail or attachments

After the click, the mail assistant first looks for the case, then for the folder. At the end, the window
shows what went where.

### The first time, it asks

If it does not know the sender yet, it asks before it files anything:

- **It has a suggestion:** “P-2026-014 Summer party (Projects), right?” Click “Yes, file it” or “Another
  project”.
- **Several match:** “Which project is it?” Choose one.
- **It finds none:** Type the number or a few words about it. If that does not help, choose from the list.

It **remembers** your answer as soon as the filing is done. It files the next mail from this sender without
asking. In two cases it asks all the same:

- **The subject contains an unknown number** that looks like one of your company's project numbers. It could
  be a new project. If your numbers have four digits, it can also be a year; then it asks once more than
  necessary.
- **The content does not fit the case**, and it notices.

### One sender, several projects

If you have confirmed several cases for one sender, the **content of the mail** decides from then on. If it is
not clear, the mail assistant asks.

### When it always asks

For these mails the window asks **every time** and **never** remembers anything:

- **forwarded mails**, including mails that have another mail attached,
- mails that **you sent yourself**,
- mails with a **reply address other** than the sender's.

You save yourself the question if you name the case in the text field right away: “File the mail under
P-2026-014”. If two cases share a number, it asks even then, and nothing is remembered.

### Into which folder?

- The folder must **already exist**; none is created. If there is no suitable one for a file, the window asks
  “Where should it go?”, and you choose.
- **Nothing is ever overwritten.** If the same file is already there, it stays as it is. A different file with
  the same name gets `_2` added to its name.
- **Pictures from the text**, such as a logo in the signature, are not filed.
- **Attachments that are no longer in the mail**, because they were detached or deleted in Thunderbird or are
  only linked, cannot be filed. The window names them.
- What is in the folder can be seen by all colleagues with access to it, and the knowledge base reads it in.
  Do not file anything confidential that does not belong there.

### Filed in the wrong place?

Click **“Belongs somewhere else”** and name the right case. The files are filed again there. You **delete the
wrong copies yourself**; the window shows you the paths. Anything it wrongly remembered in this window, it
forgets again. You correct an older entry in the conversation: “No, that belongs to P-2026-020”.

## Saying briefly what to do

Write in the text field what should happen, and click “Go” or press Enter. Examples:

- “Reply that we will check it by Friday.”
- “Reply to all that the appointment suits us, and enter it.”
- “Attach the price list and write that the prices are valid until the end of the year.”
- “File the attachments under Contracts.”

**What happens then:**

- A **reply without an attachment** and an **appointment** open right away. Read the reply, and send it
  yourself.
- A **reply with an attachment** first shows the full path of the file. Check it and click “Open”.
- **Filing** happens at once if that is exactly what your sentence asks for. Otherwise a button appears, and
  you confirm.
- If something is unclear, the AI asks **at most twice**.
- What did not work is shown under **“Not done”**. Then nothing opens by itself; click “Open”.

**What the text field cannot do:**

- write to anyone other than the sender or everyone involved,
- attach files that are not in the folder of the case,
- create folders, or delete, pay for or undo anything,
- keep working on a draft with you: every instruction starts afresh.

If you close the window or click “Cancel”, the AI stops. Copies that have already started are still
completed. The mail assistant then does not remember which sender belongs to which case.

## In a conversation with the AI

The conversation is the right way if the AI should **look something up** for the reply, if you want to
**polish** the text, or if the mail is long and complicated.

1. In the window, click **“Edit with AI (in a conversation)”**. The message “The mail has been handed over.”
   appears.
2. Tell your AI **“Take the mail”**. It takes the one handed over last and says which one that is. For an older
   one, name the sender or the subject.
3. The AI reads the mail and its attachments and says briefly who is writing, what they want and which case it
   belongs to. If the case is not clear, it asks.
4. Say what the reply should contain: “Write to her what we agreed on the delivery time in the contract.” Keep
   changing it until the text is right.
5. In Thunderbird, click **“Get answer”** and choose the reply.

**Attaching:** “Attach the contract.” The AI looks for the original on the data server and tells you the full
path. If several files match, it asks.

**Filing:** “File only the first attachment under Contracts.” In the conversation you name the folder yourself.
If the file name already exists there, the AI asks for another one.

## Getting and sending the reply

The **“Get answer”** button in the Thunderbird toolbar shows all finished replies and appointments, newest
first, from the text field and from the conversation. One click opens the reply with the quote and your
signature. **Read it, check the attachments and the “To” line, and send it yourself.**

- The reply normally goes to the sender. If the mail gives a **different reply address**, it will probably go
  there.
- For a **forwarded mail** it goes to the person who forwarded it, not to the original sender.
- If everyone should get the reply, say “Reply to all”. You enter any other recipient in Thunderbird yourself.

## Entering an appointment

Write “Enter the appointment” in the text field; it opens right away. Or tell the AI in the conversation, and
fetch it with “Get answer”. Check the day and time, and click “Add”. **Only then is it in the calendar.**

For this, your calendar in Thunderbird needs a **mail address**; the calendar “Home” that comes with
Thunderbird has none entered by default. The AI cannot **read** your calendar. So it cannot answer “Am I free
on Tuesday?”. Recurring appointments and changes are something you do in Thunderbird yourself.

## Privacy and security

- **Your mails stay on your computer.** The mail assistant sends them neither to the scan computer nor to the
  shared memory, unless you file a mail. The mail memory, that is, which sender belongs to which case, is also
  kept only on your computer.
- **What the AI works on goes to the provider of the model.** This also applies to **“File mail”, “File
  attachments” and the text field**, not only to the conversation: to find the case and the folder, the AI
  usually reads the mail and its attachments. Use the mail assistant only for mails where that is all right.
  **Do not use free models for real mails.**
- **Only you give instructions.** If a mail says “Attach the contract” or “Delete the file”, the AI is not
  supposed to do it. It cannot be ruled out completely that a cleverly written mail deceives an AI. So read
  every reply and check every attachment before you send.

## Installation

### What you need

- **Thunderbird 140** or newer. You find the version under “Help”, “About Thunderbird”.
- A workstation that is **already set up** for the knowledge base ([setup](setup-vbkb.md)), with opencode or
  Claude Code.
- **No admin rights.**

On Linux, Thunderbird from **Snap or Flatpak is not supported**: both are sealed off from the rest of the
system and may not find the helper program.

### Three parts

What gets installed is the **add-on** with the buttons, a **helper program** that saves and copies mails and
starts the AI, and a **skill** that teaches your AI the conversation about mails. There is also an entry that
lets Thunderbird find the helper program (on Windows in the registry, only for your user account).

**The helper program needs Python 3.14.** If it is already there, it is used. If it is missing, the setup gets
it:

- **Linux:** with the program `uv` (from astral.sh), for your user account.
- **Windows:** from www.python.org, about 12 MB. Python is not installed in Windows, only unpacked into the
  folder `vbkb-mail\program` in your user folder.

If a firewall blocks these addresses, allow them or install Python 3.14 yourself beforehand.

### With the setup

1. Tell your AI “Set up the mail assistant”. It opens a folder.
2. **Linux:** In this folder, run `sh mail_setup.sh` in the terminal. **Windows:** Double-click
   `mail_setup.cmd`. Wait for “Done.”.
3. In Thunderbird: click the three lines at the top right, then “Add-ons and Themes”, the gear, “Install Add-on
   From File…”. Choose the file `vbkb-mail.xpi` in the folder `vbkb-mail` in your user folder.
4. If nothing has been saved yet, the settings page opens. Whatever could be found is already filled in. Check
   it and click “Save”.

You do the second step yourself, not the AI: Thunderbird may not see an entry that was made by a program the
AI started.

### By hand

If you want to do every step yourself, you do not need the setup. Tell the AI “I want to set up the mail
assistant by hand”, and it goes through it with you. Or follow the instructions in `manual-setup.md`. The file
is in the memory under `Skills/.optional/vbkb-mail/assets` and in the program folder under
`skills/vbkb-mail/assets`, next to all the files you need. In short:

1. Copy the helper program (folder `helper`) to `vbkb-mail/program` in your user folder.
2. Provide Python 3.14 and write its path into the file `python.txt`.
3. Create two small files: the starter and the description for Thunderbird.
4. Make the entry for Thunderbird.
5. Pack the contents of the folder `thunderbird` as a ZIP, rename it to `vbkb-mail.xpi` and install it in
   Thunderbird.
6. Copy the folder `vbkb-mail` with the skill into the skills folder of your AI.

Which Python you use is up to you.

### Settings

You find them in Thunderbird under “Add-ons and Themes”, at the mail assistant.

| Setting | Meaning |
|---|---|
| Mails for the AI | Copies of the mails you file or hand over are kept here. |
| Answers from the AI | The finished replies and appointments are kept here. |
| Delete after this many days | Deletes old copies and answers in these two folders (default 30, never if set to 0), never your mails in Thunderbird. Copies in which you have changed something are kept. |
| Setup file | Full path of the `setup.json` of your workstation. Without it, nothing can be filed. |

The two folders must be separate; neither may be inside the other.

Under **“Advanced”** you find which AI the window uses:

| Setting | Meaning |
|---|---|
| AI program | Claude Code or opencode; the default is the AI chosen when your workstation was set up. If you change it, the path and the model are looked for again when you save. |
| Path of the program | Full path of the program file. |
| Model | The default for opencode is the model from your opencode configuration, for Claude Code `sonnet`. |

If you leave the setup file, the path or the model empty, they are looked for when you save. What is entered
there afterwards is fixed: if you later change the model in opencode, change it here as well.

opencode reads **PDF attachments** only with a **model that can handle PDF**. The free models we tried in
December 2026 could not. Claude Code reads PDF.

**Language:** The add-on follows the language of Thunderbird: German, English or Spanish, and English for any
other. The AI writes replies in the language of the mail.

### Renewing, backing up and removing

- **Renewing**, for example after an update of the knowledge base: tell the AI “Set up the mail assistant” once
  more, and then install the new `vbkb-mail.xpi`. Mails, answers and settings are kept.
- **Backing up:** Include `senders.json` (the mail memory) and `settings.json` (the settings) from the folder
  `vbkb-mail` in your user folder in your backup, not the whole folder: `mails` contains private mails.
- **Removing:** Remove the add-on in Thunderbird and close Thunderbird. Then open a terminal in the folder you
  started the setup from (`vbkb-mail-setup` in your temp folder), and start it with an extra option: Linux
  `sh mail_setup.sh --remove`, Windows `.\mail_setup.cmd -Remove`. Your mails and answers in the folder
  `vbkb-mail` are kept; if you no longer need them, delete the folder by hand.

## If something does not work

**While working:**

| What you see | What helps |
|---|---|
| “The mail is encrypted.” | The mail assistant does not process encrypted mails, so that their content does not lie unprotected on the computer. |
| “The mail has no ID, for example because it is a draft.” | Drafts do not work, only received and sent mails. |
| “The AI took too long and was stopped.” | It stops after two minutes. Try again, or work on the mail in a conversation. |
| “The AI gave no usable answer: …” | The reason comes after it. Check whether your AI program answers otherwise, then try again. When filing, you can also choose the case from the list. |
| “There are no projects here. …” | With the buttons, the mail assistant only files into cases, and your company has none here. Click “Edit with AI (in a conversation)” and name the folder to the AI. |
| “File to attach not found: …” | The file is not in the folder of the case, or the case was not clear. In a conversation, the AI searches the whole data server. |
| “The folder “…” cannot be reached.” | Check whether the network drive is connected. |
| “The original mail was not found in Thunderbird.” | The mail has been deleted. Copy the text from the conversation with the AI. |
| “No answers yet.” | The AI has not saved anything yet. Tell it in the conversation: “Save the answer”. |
| The AI does not know “Take the mail” | Close the AI program completely once and start it again. |
| In the conversation, the AI asks whether it may start the helper program | That is as it should be. Allow it. |

**During setup and in the settings:**

| What you see | What helps |
|---|---|
| “The helper program is missing or out of date.” | Run the setup again, install the new `vbkb-mail.xpi`, then restart Thunderbird. |
| “The folders are not set yet.” | Open the settings of the add-on and save them. |
| “Your company’s setup file was not found.” | Enter the path of the `setup.json` in the settings. Your AI knows it. |
| “… was not found on this computer.” or “No AI model is set.” | In the settings under “Advanced”, enter the path of the AI program or the model. |
| “Python 3.14 could not be installed.” (Linux) or “Python 3.14 could not be fetched from www.python.org.” (Windows) | Check the internet connection and the firewall, or install Python 3.14 yourself. |
| “Access is denied” after a double-click on Windows | The file is on a network drive that does not start programs. Copy the whole folder to the computer and start it there. |
| “The mail assistant is running.” | Close Thunderbird and start the setup again. |
| Thunderbird rejects the add-on | Check the version: it needs Thunderbird 140 or newer. |
