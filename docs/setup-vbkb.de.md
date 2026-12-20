# vbkb einrichten

[English](setup-vbkb.md) · **Deutsch** · [Español](setup-vbkb.es.md)

vbkb besteht aus einem **Scan-Rechner** und beliebig vielen **Arbeitsplätzen**. Der Scan-Rechner
liest die Dokumente der Firma und schreibt das Gedächtnis; an den Arbeitsplätzen arbeiten die
Mitarbeiter mit ihrem KI-Agenten darin. Eingerichtet wird zuerst der Scan-Rechner, dann jeder
Arbeitsplatz. Beide Male geht Ihr KI-Agent die Einstellungen im Gespräch mit Ihnen durch; diese
Anleitung bringt Sie bis zu diesem Gespräch und sagt, was Sie dort erwartet.

Was vbkb ist: [README](../README.de.md). Wie man damit arbeitet: [Benutzerhandbuch](user-guide.de.md).

---

## Voraussetzungen

| | Linux | Windows |
|---|---|---|
| System | Ubuntu LTS (geprüft); andere Distributionen sollten laufen, Rückmeldungen willkommen | Windows 10/11 oder Windows Server |
| Python | 3.14, installiert von `uv` | 3.14, installiert von `uv` |
| Texterkennung | `tesseract-ocr` + Sprachpaket | Tesseract 5 + Sprachdaten |
| PDF-Text | `poppler-utils` | `pdftotext` (Poppler) |
| Archive | `libarchive-tools` (`bsdtar`) | `tar.exe` (Teil von Windows) |
| Alte Word-Dateien | `libreoffice-writer-nogui` (optional) | LibreOffice (optional, Pfad in `machine.soffice`) |
| Dateiserver | jeder eingehängte Ordner: lokale Platte, SMB-Freigabe (`cifs-utils`), NFS, … | jeder Ordner, den der Scan-Rechner als Pfad erreicht: lokale Platte, Netzlaufwerk, UNC-Pfad, sogar ein Cloud-Laufwerk wie Google Drive |
| KI-Agent | opencode mit einem Modell — oder Claude Code mit einem Claude-Abo | dasselbe |

macOS wird nicht unterstützt. Die KI-Runde braucht einen KI-Agenten: vorgegeben ist opencode mit
einem Modell Ihrer Wahl, oder Claude Code, wenn Sie ein Claude-Abo haben. Ohne liest vbkb trotzdem,
indiziert und baut die Seiten — nur die von der KI geschriebenen Teile der Akte bleiben leer.

Der Scan-Rechner braucht **Leserecht** auf dem Dateiserver und **Schreibrecht** im Gedächtnis. Das
Gedächtnis ist ein neuer, leerer Ordner Ihrer Wahl, etwa `C:\vbkb\memory` oder ein Ordner auf einer
Freigabe, die die Arbeitsplätze erreichen; vbkb füllt ihn. Legen Sie Gedächtnis und Log-Ordner nie
unter einen Ordner des Dateiservers — sonst liest der Scan-Rechner sich selbst ein. Arbeits- und
Log-Ordner gehören auf den Scan-Rechner selbst, nicht ins Netz.

# Teil 1 – Der Scan-Rechner

## Programme installieren

### Linux

Einmal mit sudo. `kb` steht hier und in allen Pfaden für den Benutzer, unter dem vbkb läuft:

```sh
sudo apt install tesseract-ocr tesseract-ocr-eng poppler-utils libarchive-tools \
    libreoffice-writer-nogui cifs-utils
sudo loginctl enable-linger kb
```

`enable-linger` lässt die Dienste laufen, ohne dass jemand angemeldet ist, auch nach einem
Neustart. Nennen Sie den Benutzer des Dienstes, nicht Ihr Admin-Konto. Alles Weitere läuft **ohne
Root**: Der Scan-Rechner liest fremde Dokumente, darum bekommt sein Benutzer kein sudo. Dann, als
dieser Benutzer:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh     # oder: wget -qO- … | sh
git clone https://github.com/vectorbrain-ai/knowledge-base.git ~/vbkb/code
cd ~/vbkb/code
uv sync --frozen
```

Liegen die Daten auf einer Windows-Freigabe, hängen Sie sie ein, wie im Anhang beschrieben
(„Windows-Freigabe unter Linux einhängen“).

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

`tesseract` und `pdftotext` müssen danach im `PATH` liegen; sonst tragen Sie ihre vollen Pfade ein
(`machine.tesseract`, `machine.pdftotext`).

## KI-Agent installieren

Der KI-Agent ist das Programm, das die Dokumente eines Vorgangs liest und die Akte schreibt; vbkb
startet ihn. Zwei sind eingebaut:

| KI-Agent | Modell | Kostenkontrolle |
|---|---|---|
| **opencode** (Vorgabe) | beliebig: Ihr API-Schlüssel, ein lokales oder ein kostenloses Modell | ein Budget in Dollar je Tag und Monat |
| **Claude Code — mit Claude-Abo** | Claude, über Ihr Abo | die Bremse auf den Fenstern Ihres Abos |

### opencode

**Linux:**

```sh
curl -fsSL https://opencode.ai/v2/install | bash
```

Fehlt `curl`: `sudo apt install curl`. Danach ein neues Terminal öffnen, damit `opencode` im `PATH`
ist.

**Windows:** Sie brauchen die Terminal-Fassung, nicht die Desktop-App; die Download-Seite von
opencode.ai bietet für Windows nur die Desktop-App an. Öffnen Sie opencode.ai/docs, Abschnitt
„CLI“, und klicken Sie in der Zeile „Windows“ auf **x64** (`opencode-windows-x64.zip`; „ARM64“ für
ARM-Prozessoren, „x64 (baseline)“ für alte Prozessoren ohne AVX2). Entpacken Sie sie in einen
eigenen Ordner (etwa `C:\vbkb\opencode`) und nehmen Sie den Ordner in den `PATH` auf (Startmenü:
„Umgebungsvariablen für dieses Konto bearbeiten“ → `Path` → Bearbeiten → Neu). Öffnen Sie danach
ein neues Terminal.

**Anmelden** — bei einem lokalen oder kostenlosen Modell nicht nötig:

```sh
opencode auth login
```

opencode fragt nach dem Anbieter und dem API-Schlüssel und behält sie für diesen Benutzer. Das
Modell wählen Sie bei der Einrichtung. Findet `vbkb check` opencode auf dem Scan-Rechner nicht,
tragen Sie den vollen Pfad des Programms in `ai_opencode.program` ein.

> **Kostenlose Modelle schicken Ihre Dokumente an einen fremden Server.** opencode bietet einige
> Modelle kostenlos an (ihre Namen enden auf `-free`). Sie brauchen keinen Schlüssel, laufen aber
> beim Anbieter, der das Erhaltene speichern und nutzen darf. Nehmen Sie sie nur für Probe- und
> Testdaten, nie für echte Dateien.

**Kosten.** Das Budget hält die KI an, wenn die Dollar des Tages oder des Monats verbraucht sind —
2 und 20 Dollar, wenn Sie bei der Einrichtung nichts anderes einstellen. Es zählt, was opencode
nach jedem Lauf meldet; ein Lauf kann es also überschreiten, und ein bezahltes Modell, dessen Preis
opencode nicht kennt, zählt als 0. **Setzen Sie bei einem bezahlten API-Schlüssel zusätzlich ein
Guthaben im Voraus oder ein Monatslimit bei Ihrem Anbieter.** Einzelheiten:
[KI-Budget](tinkerers-guide.md#ai-budget).

### Claude Code mit Claude-Abo

Installieren Sie Claude Code und melden Sie sich auf dem Scan-Rechner mit Ihrem Abo an. Bei der
Einrichtung wählen Sie dann „Claude Code — mit Claude-Abo“; die Bremse hält die schwere Arbeit in
den Fenstern Ihres Abos ([KI-Kontingent](tinkerers-guide.md#ai-quota-the-brake)).

## Einrichten lassen

Starten Sie Ihren KI-Agenten und sagen Sie ihm, wo der Einrichtungsskill liegt:

> **„Führe den Skill im Ordner `~/vbkb/code/skills/vbkb-setup` aus.“**
> (Windows: `C:\vbkb\code\skills\vbkb-setup`)

Kopieren müssen Sie nichts: Der KI-Agent liest den Skill dort und legt ihn am Ende der Einrichtung
selbst in sein Skill-Verzeichnis. Er geht mit Ihnen durch:

- die **Datenquellen** — beliebig viele Laufwerke und Ordner — und welche Ordner darin nie gelesen
  werden dürfen (Personalakten, Lohn, Privates);
- das **Gedächtnis**, den Arbeits- und den Log-Ordner;
- die **Funktionen** und die Zusatzmodule, die Sie wollen;
- den **KI-Agenten**, das Modell und das Budget. Dafür bittet er Sie, zwei Befehle selbst im
  Terminal auszuführen (`vbkb ai-agent`, `vbkb ai-quota`), weil sie dort ihre eigenen Fragen
  stellen.

Dann schreibt er die Einstellungen, macht den ersten Lauf und legt die Skills für die Arbeitsplätze
und eine Vorlage für deren Einrichtung ins Gedächtnis (Ordner `Skills`). Fragen Sie ihn
zwischendurch ruhig, was eine Einstellung bedeutet oder was er Ihnen empfiehlt.

**Netzwerkfreigaben bekommen einen Laufwerksbuchstaben (Windows).** Claude Code fragt vor jedem
Lesen eines Pfads `\\server\freigabe` nach, und die KI-Sitzungen des Scan-Rechners können eine
solche Frage nicht beantworten. Darum gibt die Einrichtung jedem Ort, mit dem der KI-Agent arbeitet,
einen Laufwerksbuchstaben: einen, der schon dorthin zeigt, sonst verbindet sie die Freigabe (nur mit
Ihrem Ja) und legt eine Verknüpfung `vbkb - connect X` in den Autostart-Ordner, die das Laufwerk bei
jeder Anmeldung neu verbindet. Ist der Buchstabe schon mit einer anderen Freigabe belegt, hält die
Einrichtung an.

## Dauerbetrieb

Zum Schluss bittet Sie der KI-Agent, den Dauerbetrieb im Code-Ordner selbst zu starten. Die Fragen
nach KI-Agent und Budget kommen dabei noch einmal; Enter behält jeden Wert.

### Linux

```sh
./vbkb_setup.sh --setup
```

Das schreibt und startet die systemd-Benutzerdienste (Dienst und KI-Prozess alle 15 Minuten,
Abgleich jede Nacht um 04:30) und legt den Befehl `vbkb` in `~/.local/bin` an. Es endet mit einem
Fehler, solange Linger aus ist. Stand: `systemctl --user list-timers 'vbkb-*'`; wieder herausnehmen
mit `--remove`.

### Windows

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

Das richtet in der Aufgabenplanung den Dienst, den KI-Prozess und den nächtlichen Abgleich ein. Die
Aufgaben laufen nur, solange der Benutzer angemeldet ist, der sie eingerichtet hat (kein
gespeichertes Kennwort, keine Adminrechte). Lassen Sie ihn am Scan-Rechner angemeldet — Bildschirm
sperren, nicht abmelden — und melden Sie ihn nach jedem Neustart wieder an; bis dahin läuft nichts.

# Teil 2 – Jeder Arbeitsplatz

## Was Sie brauchen

- Den **KI-Agenten**, installiert wie beim Scan-Rechner („KI-Agent installieren“). Am Arbeitsplatz
  gibt es kein `vbkb`: Bei opencode wählen Sie das Modell dort in opencode selbst (`/models`).
- **Zugriff auf das Gedächtnis** und auf jede Datenquelle. Die Laufwerksbuchstaben dürfen andere
  sein als auf dem Scan-Rechner; Netzwerkfreigaben bekommen auch hier einen Laufwerksbuchstaben.
- Einen **eingerichteten Scan-Rechner**: Er hat den Einrichtungsskill für die Arbeitsplätze ins
  Gedächtnis gelegt.

## Einrichten lassen

Den Einrichtungsskill hat der Scan-Rechner ins Gedächtnis gelegt. Starten Sie Ihren KI-Agenten und
sagen Sie, mit dem Pfad des Gedächtnisses auf diesem Rechner:

> **„Führe den Skill im Ordner `<Gedächtnis>/Skills/vbkb-setup` aus und richte diesen Arbeitsplatz ein.“**

Er fragt, wo Gedächtnis und jede Datenquelle auf diesem Rechner liegen und ob Sie
schon ein eigenes Gedächtnis haben, und legt die Ordner `Input`, `Output`, `Scripts` und `Temp` an.

Danach kommen die Skills von selbst aus dem Gedächtnis: opencode liest sie bei jedem Start direkt
dort, Claude Code holt sie bei jedem Start über den Abgleich — auch den Einrichtungsskill selbst.

## Scan-Rechner und Arbeitsplatz auf einem Rechner

Das geht: Richten Sie zuerst den Scan-Rechner ein, dann auf demselben Rechner den Arbeitsplatz.
Soll der Rechner nachts schlafen, lesen Sie in Teil 3 „Dauerbetrieb, Energiesparmodus“.

# Teil 3 – Im Betrieb

## Eine Datenquelle dazunehmen

Sagen Sie es dem KI-Agenten auf dem Scan-Rechner, etwa „nimm den Angebotsordner auch auf“. Er trägt
die Quelle ein und veröffentlicht die Skills neu. Sagen Sie danach an jedem Arbeitsplatz noch einmal
„richte diesen Arbeitsplatz ein“ — er fragt dann nur nach dem Pfad der neuen Quelle.

## Ordner ausschließen

Personalakten, Lohn und andere private Ordner sollten nie gelesen werden. Sagen Sie dem KI-Agenten
auf dem Scan-Rechner, welche Ordner draußen bleiben, etwa „lies den Ordner Personal nie“. Die Regeln
dahinter stehen im Anhang („Ordner ausschließen: die Regeln“).

## Dauerbetrieb, Energiesparmodus

vbkb startet im **Dauerbetrieb**. Anfangs liest es Ihren ganzen Bestand ein, und die KI füllt jede
Akte zum ersten Mal. Diese schwere Arbeit legt vbkb ins Ruhefenster: nachts von 22 bis 4 Uhr, samstags und sonntags
ganztags. Lassen Sie den Rechner in dieser Zeit durchlaufen.

Ist der Bestand aufgearbeitet, schafft vbkb den täglichen Zuwachs nebenher. Dann können Sie in den
**Energiesparmodus** umstellen: Jeder Tag zählt als Ruhetag, vbkb arbeitet alles sofort ab, und der
Rechner darf nachts schlafen. Ob das erste Einlesen fertig ist, zeigt

```sh
vbkb ai-run --quota-report
```

in der Zeile „Altbestand“: Dort steht „nichts offen“. Umstellen:

```sh
vbkb set times.rest_days '[0,1,2,3,4,5,6]' --reason "Energiesparmodus"
```

Unter Windows `.\vbkb.cmd` statt `vbkb`, mit denselben einfachen Anführungszeichen. Zurück in den
Dauerbetrieb mit `'[5,6]'`. Die Bremse ist dann nur noch das Budget. Mit einem Claude-Abo bedenken
Sie: Scan-Rechner und Sie selbst teilen sich die Fenster des Abos, die Arbeit des Scan-Rechners
fällt dann in Ihre Arbeitszeit. Bei einem sehr großen Bestand mit sehr viel täglichem Zuwachs
bleiben Sie beim Dauerbetrieb.

**Linux:** vbkb hält den Rechner nicht wach; es gilt die Energieeinstellung Ihres Systems. Schläft
der Rechner, ruht vbkb und macht nach dem Aufwachen weiter; den nächtlichen Abgleich holt es nach.
Liegt eine Datenquelle auf einer Netzfreigabe, braucht die Verbindung nach dem Aufwachen ein bis
zwei Minuten; die erste Runde meldet dann eine Störung der Startprüfung, die sich mit der nächsten
Runde erledigt. Störmeldungen per Mail kommen dafür erst, wenn die Störung eine Stunde anhält.

**Windows — bekannte Lücke:** Solange Dienst und KI-Prozess laufen, hält vbkb den Rechner wach; der
Energiesparmodus nach Leerlauf greift nicht. Legen Sie den Rechner von Hand schlafen (Startmenü →
Ein/Aus → Energie sparen); nach dem Aufwachen macht vbkb weiter und holt den nächtlichen Abgleich
nach. Behoben wird das in einer der nächsten Fassungen.

## KI-Agent wechseln

Nur mit `vbkb ai-agent`. Der Befehl stellt die passende Kostenkontrolle gleich mit um;
`vbkb set ai.connector …` ändert nur den KI-Agenten und lässt die falsche Kostenkontrolle stehen.

## Aktualisieren

Im Code-Ordner des Scan-Rechners:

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

Haben Sie Zusätze installiert — etwa die Spracherkennung mit `--extra telegram` —, nennen Sie sie
wieder: `uv sync --frozen --extra telegram`. Sonst entfernt `uv sync --frozen` sie.

Die Einrichtung ersetzt die Dienste bzw. geplanten Aufgaben und erneuert die Doku im Gedächtnis.
Was schon läuft, startet sie **nicht** neu; es läuft mit dem alten Code weiter, bis Sie es neu
starten:

**Linux:** `systemctl --user restart vbkb-service.service vbkb-ai.service` (der Abgleich startet
jede Nacht neu).

**Windows** (PowerShell, als der Benutzer, der die Aufgaben eingerichtet hat):

```powershell
Stop-ScheduledTask -TaskName 'vbkb-service'
Stop-ScheduledTask -TaskName 'vbkb-ai'
Start-ScheduledTask -TaskName 'vbkb-service'
Start-ScheduledTask -TaskName 'vbkb-ai'
```

Prüfen Sie zwischen den Stop- und den Start-Zeilen im Task-Manager, dass kein `python.exe` von vbkb
mehr läuft, und beenden Sie es dort, falls doch.

**Aktualisieren von 0.8.0:** Bis 0.8.0 hießen die Aufgaben `Wissensdatenbank Dauerbetrieb`,
`Wissensdatenbank KI` und `Wissensdatenbank Abgleich`. Die Einrichtung nimmt sie heraus und
richtet an ihrer Stelle `vbkb-service`, `vbkb-ai` und `vbkb-reconcile` ein. Was die alten Aufgaben
gestartet haben, läuft weiter: Lassen Sie die beiden Stop-Zeilen weg, beenden Sie das
`python.exe` von vbkb im Task-Manager und führen Sie dann die beiden Start-Zeilen aus.

**Skills erneuern.** Sagen Sie dem KI-Agenten auf dem Scan-Rechner **„veröffentliche die Skills“**
(oder „publish the skills“). Der Einrichtungsskill vergleicht sich zuerst mit dem Code, erneuert
sich bei Bedarf selbst und legt dann alle Skills ins Gedächtnis. Die Arbeitsplätze holen die neuen
Skills bei ihrem nächsten Start.

Python und alle Bibliotheken sind festgenagelt (`.python-version`, `uv.lock`); sie ändern sich nur
mit einer neuen Version.

## Befehle für den Alltag

| Befehl | Was er tut |
|---|---|
| `vbkb check` | Prüft Anpassung, Zusatzmodule, KI-Anschluss, Programme und Orte; ändert nichts |
| `vbkb run --case <nr>` / `--sweep` / `--poll` | Von Hand einlesen: einen Vorgang, alle, oder nur neue und geänderte |
| `vbkb ai-run --once` / `--quota-report` | Eine KI-Runde / das Budget oder Kontingent anzeigen |
| `vbkb ai-agent` | Den KI-Agenten wählen und bei opencode das Modell (`--show`: nur zeigen) |
| `vbkb ai-quota` | Die Warnung zeigen und das Budget einstellen — bei Claude Code die Bremse (`--show`: nur Werte zeigen) |
| `vbkb value <schlüssel>` | Einen Wert der Anpassung anzeigen |
| `vbkb set <schlüssel> <wert> --reason "…"` | Einen Wert der Anpassung ändern, dann prüfen; Listen und Objekte als JSON in einer Datei: `--value-file <datei>` statt `<wert>` |
| `vbkb test-mail` | Die Probe-Störmeldung an alle Empfänger schicken |
| `vbkb docs` | Die Doku ins Gedächtnis legen (macht die Einrichtung) |

Unter Linux legt die Einrichtung einen Link `vbkb` in `~/.local/bin` an; unter Windows ist `vbkb`
die Datei `vbkb.cmd` im Code-Ordner (`.\vbkb.cmd check`). `vbkb` ohne Befehl listet alle Befehle, auch die
der Zusatzmodule. Was eine Einstellung bedeutet und was sich sonst einstellen lässt: Fragen Sie
Ihren KI-Agenten — mit dem Skill `vbkb-setup` hat er die ganze Dokumentation und jede Einstellung.

# Anhang – Für Techniker

## Von Hand einrichten, mit den Vorführdaten

Wer jede Einstellung lieber selbst schreibt oder vbkb erst ausprobieren will, richtet einen Rechner
von Hand ein, in etwa 15 Minuten. Die Vorführdaten liegen in `demo/`: ein erfundener
Großküchen-Ausrüster baut eine Hotelküche um — ein Projektordner mit 45 Dateien (Mails, Angebote,
gescannte Bestellungen, Zeichnungen, Lieferscheine, Einsatzberichte, Rechnungen, Fotos). Ein paar
Widersprüche sind absichtlich eingebaut (Postleitzahl, Hausnummer, Auftragswert, eine falsche
Projektnummer, ein falsch geschriebener Name); die Akte sollte sie finden. Alle Firmen, Personen,
Nummern und Adressen sind erfunden.

> **Neue Daten kosten Geld.** Die Erstbefüllung jedes neuen Vorgangs läuft wie der Altbestand über
> das Budget (Zeitfenster und Grenzen), aber zuerst. Mitarbeiterfragen und Aktualisierungen laufen
> immer, bis zum vollen Budget. Für die Vorführdaten genügt ein kostenloses Modell.

**1. Programme und KI-Agent installieren** wie in Teil 1.

**2. Anpassung schreiben.** Hinein kommt nur, was von der Vorgabe abweicht. Der
Konfigurationsordner `_Config` liegt neben dem Code-Ordner.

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

Windows, `C:\vbkb\_Config\pipeline\config.json`: dasselbe mit Windows-Pfaden, in JSON mit doppeltem
Backslash (`"C:\\vbkb\\memory"`, `"C:\\vbkb\\work"`, `"C:\\vbkb\\logs"`,
`"C:\\vbkb\\code\\demo\\projects"`).

Jede Einstellung mit Vorgabe und Erklärung steht in `vbkb/config/config_reference_linux.json`
(Windows: `config_reference.json`).

Die Befehle unten laufen im Code-Ordner. Solange die Einrichtung den Befehl `vbkb` noch nicht
angelegt hat, heißt er unter Linux `./vbkb.sh`, unter Windows `.\vbkb.cmd`.

**3. KI-Agent wählen und Budget einstellen:**

```sh
vbkb ai-agent
vbkb ai-quota
```

`ai-agent` fragt, welcher KI-Agent die Akten füllt — Enter behält opencode — und dann nach dem
Modell. `ai-quota` zeigt eine Warnung und fragt das Budget je Tag und Monat in Dollar (Enter behält
2 und 20) und die Stunden, in denen die schwere Arbeit läuft. Das Modell von Hand:
`vbkb set ai_opencode.model anbieter/modell --reason "…"`; einer einzelnen Aufgabenart ein eigenes
Modell geben: [Modellwahl](tinkerers-guide.md#test-the-model-choice-on-your-own-cases).

**4. Prüfen und einmal laufen lassen:**

```sh
vbkb check
vbkb run --sweep
vbkb ai-run --once
```

`check` ändert nichts und nennt jedes Problem. Nach dem Durchlauf liegen im Gedächtnis Startseite,
Projektseite und Dokumentindex; nach der KI-Runde die Akte.

**5. Dauerbetrieb** wie in Teil 1. Ohne `-Setup` bzw. `--setup` zeigt das Skript nur, was es tun
würde.

## Ordner ausschließen: die Regeln

Je Quelle in der Anpassung:

```json
"sources": [
  { "type": "Project", "number_pattern": "…",
    "exclude": ["Admin/Payroll", "*/Private", "**/Personnel", "Archive/**/Old"] }
]
```

Die Pfade gehen von der Wurzel des Laufwerks aus; `*` steht für genau einen Ordnernamen, `**` für
beliebig viele Ebenen; Groß- und Kleinschreibung ist egal; alles unter einem ausgeschlossenen Ordner
ist mit ausgeschlossen. `vbkb check` meldet einen Eintrag, der auf keinen Ordner trifft. Für einzelne
Ordner gibt es außerdem `storage.blocklist`; ein Ordner darin bleibt auch nach dem Umbenennen
gesperrt.

## Windows-Freigabe unter Linux einhängen

Hängen Sie die Freigabe nur lesend ein, mit einem eigenen Benutzer:

```sh
sudo mkdir -p /mnt/projects
sudo install -m 600 /dev/null /etc/vbkb-smb.cred      # username=…, password=…, domain=…
```

Zeile in `/etc/fstab` (`x-systemd.automount` hängt die Freigabe beim ersten Zugriff ein und wieder,
wenn sie verloren ging):

```
//fileserver/projects  /mnt/projects  cifs  credentials=/etc/vbkb-smb.cred,ro,vers=3.1.1,sec=ntlmssp,uid=kb,gid=kb,iocharset=utf8,nofail,_netdev,x-systemd.automount  0  0
```

Danach `sudo systemctl daemon-reload` und `sudo systemctl restart remote-fs.target` (oder ein
Neustart); dann ist der Pfad der Datenquelle `/mnt/projects`.

- **Anmeldung:** ein Domänenbenutzer nur mit Leserecht, per NTLMv2 (`sec=ntlmssp`). SMB-Signierung,
  Vorgabe seit Windows 11 24H2 / Server 2025, kann der Linux-Client.
- **NTLM gesperrt:** Windows Server 2025 kann NTLM für SMB sperren. Dann braucht der Scan-Rechner
  Kerberos (`sec=krb5`) und einen Eintrag im Active Directory — das richten Sie mit dem ein, der
  Ihre Domäne betreut.
- `iocharset=utf8` hält Umlaute und andere Sonderzeichen in Dateinamen heil.
