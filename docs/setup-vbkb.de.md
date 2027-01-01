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
2 und 20 Dollar, wenn Sie bei der Einrichtung nichts anderes einstellen. `-1` heißt unbegrenzt, `0`
heißt: nichts ausgeben, die KI steht. Es zählt, was opencode nach jedem Lauf meldet; ein Lauf kann
es also überschreiten, und ein bezahltes Modell, dessen Preis opencode nicht kennt, zählt als 0.
**Setzen Sie bei einem bezahlten API-Schlüssel zusätzlich ein Guthaben im Voraus oder ein
Monatslimit bei Ihrem Anbieter.** Meldet die letzte KI-Sitzung keine Kosten, ruhen die Archive
(Vorgänge ohne neue Dateien in den letzten sieben Tagen), und `vbkb check` meldet eine Störung.
Kostet Ihr Modell nichts, stellen Sie darum beide Grenzen auf `-1`. Einzelheiten:
[KI-Budget](tinkerers-guide.md#ai-budget).

### Claude Code mit Claude-Abo

Installieren Sie Claude Code und melden Sie sich auf dem Scan-Rechner mit Ihrem Abo an. Bei der
Einrichtung wählen Sie dann „Claude Code – mit Claude-Abo“. Die Bremse hält die Archive zurück,
damit sie nur einen Teil Ihres Abos verbrauchen; Anforderungen und laufende Vorgänge dürfen es ganz
aufbrauchen ([KI-Kontingent](tinkerers-guide.md#ai-quota-the-brake)).

## Einrichten lassen

Starten Sie Ihren KI-Agenten und sagen Sie ihm, wo der Einrichtungsskill liegt:

> **„Führe den Skill im Ordner `~/vbkb/code/skills/vbkb-setup` aus.“**
> (Windows: `C:\vbkb\code\skills\vbkb-setup`)

Kopieren müssen Sie nichts: Der KI-Agent liest den Skill dort und legt ihn am Ende der Einrichtung
selbst in sein Skill-Verzeichnis.

**Erst ansehen?** Am Anfang fragt er, ob Sie mit eigenen Ordnern oder mit einer Beispielfirma beginnen
möchten. Zur Wahl stehen drei erfundene deutsche Betriebe: ein Hochbauunternehmen, eine Kältetechnik-Firma
und eine Steuerkanzlei, jeweils mit Unterlagen und fertigen Akten. Das kostet nichts und braucht nur
Internet zum Laden. Sie stellen dort Fragen und probieren Einstellungen aus; Ihre eigenen
Dateien bleiben unberührt. Danach sagen Sie: „Ich möchte mit meinen eigenen Daten anfangen.“ Der
KI-Agent übernimmt dann, was Ihnen gefällt, und fragt den Rest neu. Brauchen Sie das Beispiel nicht
mehr, löschen Sie seinen Ordner.

Mit Ihren eigenen Ordnern geht er mit Ihnen durch:

- ob Sie **Akten oder nur die Suche** wollen (siehe [Mit oder ohne Akten](#mit-oder-ohne-akten));
- das **Gedächtnis**, den Arbeits- und den Log-Ordner;
- die **Datenquellen** — beliebig viele Laufwerke und Ordner. Vorher fragt er, ob er die Namen Ihrer
  Ordner und Dateien sehen darf. Sagen Sie Nein, beschreiben Sie ihm Ihre Ablage und führen Befehle, die
  Namen zeigen, selbst aus;
- welche **Ordner nie gelesen** werden dürfen (Personalakten, Lohn, Privates);
- den **Strukturtest**: Passt Ihre Ablage zu diesen Einstellungen? (siehe
  [Der Strukturtest](#der-strukturtest));
- die **Funktionen** und die Zusatzmodule, die Sie wollen;
- den **KI-Agenten**, das Modell und das Budget. Dafür bittet er Sie, zwei Befehle selbst im
  Terminal auszuführen (`vbkb ai-agent`, `vbkb ai-quota`), weil sie dort ihre eigenen Fragen
  stellen;
- was in der **Akte** steht, und ob es einen **Stichtag** gibt: Vorgänge, deren neueste Datei älter ist,
  bekommen von selbst keine Akte (siehe [Phase 2: Altbestand](#phase-2-altbestand)). Es zählt das
  Änderungsdatum der Datei, nicht das Jahr im Ordnernamen. Sehen Sie vorher nach, ob diese Daten stimmen:
  Beim Kopieren auf einen anderen Server können sie neu gesetzt worden sein.

Die Einstellungen schreibt er dabei selbst. Danach macht er mit Ihnen den ersten Lauf:

- **Ein Vorgang als Test:** Er listet alle Ordner auf und liest einen Vorgang ein. Das Ergebnis sehen
  Sie sich zusammen an. Bei Scans liest die Texterkennung höchstens 30 Seiten je Datei. Reicht das
  nicht, erhöhen Sie die Grenze (`read.ocr_pages`, in der Verwaltung „Seiten je Scan“ auf der Seite
  „Einlesen“; `0` = ohne Grenze). Das geht auch später: Neu gelesen werden dann nur die Dateien, die
  abgeschnitten waren.
- **Dauerbetrieb starten:** Das machen Sie gleich danach selbst im Terminal (nächster Abschnitt).
  vbkb liest dann alles Übrige von selbst ein, das Neueste zuerst. Bei einem großen Dateiserver dauert
  das mehrere Tage, bei einem sehr großen auch länger; warten müssen Sie darauf nicht. Sie können schon durchsuchen, was gelesen ist, einzelne
  Vorgänge vorziehen lassen und weiter testen. Die Arbeitsplätze der Mitarbeiter richten Sie ein,
  wenn Sie zufrieden sind.
- **Skills für die Arbeitsplätze:** Er legt sie mit einer Vorlage für deren Einrichtung ins Gedächtnis
  (Ordner `Skills`). Mit KI macht er das schon, während vbkb liest, sonst zum Schluss.
- **Umfang der KI-Arbeit** (nur mit KI): Bis zu Ihrem Ja bleibt die KI aus, auch angeforderte Akten
  warten so lange. Starten Sie bis dahin `vbkb ai-agent` nicht, das schaltet sie ein. Kommen Sie
  wieder, sobald `vbkb ai-run --quota-report` im Abstand von etwa einer Stunde zweimal dieselbe Zahl
  unter „Laufend, noch nicht aufbereitet“ zeigt und die Zahl der offenen „Archive“ dazwischen
  gestiegen ist, mit einem Stichtag auch die Zahl bei „nur Volltext“. Auch wenn sich einen halben Tag lang beides nicht ändert und die Startseite keine
  Störung zeigt, ist es so weit. Sagen Sie dem KI-Agenten dann „mach mit der Einrichtung weiter“: Er
  nennt Ihnen, wie viele laufende Vorgänge die KI zuerst aufbereitet und wie viel Text das ist. Sie
  sagen, ob es mit so vielen losgehen soll, erst mit weniger oder gar nicht.
- **Eine Testakte:** Sie suchen zusammen einen kleinen Vorgang aus, den die KI sofort aufbereitet.
  So sehen Sie, ob sie arbeitet, bevor der große Rest dran ist.
- **Schläft der Rechner?** Läuft er immer durch, bleibt alles, wie es ist. Schläft er zeitweise,
  richtet der KI-Agent mit Ihnen den Energiesparmodus ein und fragt, ob vbkb den Rechner wecken darf
  (Teil 3, [Dauerbetrieb, Energiesparmodus](#dauerbetrieb-energiesparmodus)).

Fragen Sie ihn zwischendurch ruhig, was eine Einstellung bedeutet oder was er Ihnen empfiehlt.

**Netzwerkfreigaben bekommen einen Laufwerksbuchstaben (Windows).** Claude Code fragt vor jedem
Lesen eines Pfads `\\server\freigabe` nach, und die KI-Sitzungen des Scan-Rechners können eine
solche Frage nicht beantworten. Darum gibt die Einrichtung jedem Ort, mit dem der KI-Agent arbeitet,
einen Laufwerksbuchstaben: einen, der schon dorthin zeigt, sonst verbindet sie die Freigabe (nur mit
Ihrem Ja) und legt eine Verknüpfung `vbkb - connect X` in den Autostart-Ordner, die das Laufwerk bei
jeder Anmeldung neu verbindet. Ist der Buchstabe schon mit einer anderen Freigabe belegt, hält die
Einrichtung an.

### Mit oder ohne Akten

Akten lohnen sich, wenn Sie wirklich viele Vorgänge haben und Ihre Ordner sauber sortiert sind. Sonst
nehmen Sie nur die Suche: Dann ist jeder Ordner der ersten Ebene ein **freier Ordner**. Sein Text ist
durchsuchbar, eine Akte bekommt er nicht. Dafür braucht der Scan-Rechner keine KI und kein Budget. Beides
geht auch nebeneinander, je Laufwerk eines.

Sind Sie unsicher, fangen Sie mit der Suche an. Akten können Sie später dazunehmen; sagen Sie dem
KI-Agenten auf dem Scan-Rechner dann, für welches Laufwerk Sie Akten wollen. vbkb liest dieses Laufwerk
dafür neu ein.

**Alte Ordner ohne Nummer:** Erkennt vbkb Ihre Vorgänge an der Nummer im Ordnernamen, liest es Ordner ohne
Nummer in der Vorgabe **nicht**; nur der nächtliche Abgleich meldet sie. Sollen sie durchsuchbar sein, sagen
Sie das dem KI-Agenten bei der Einrichtung. Er stellt „Ordner ohne Nummer“ auf `general` und legt eine
Datenquelle für freie Ordner an („Nur Text, keine Akte“). Beides zusammen ist nötig.

### Der Strukturtest

Der Strukturtest zeigt, **bevor** etwas eingelesen wird, was fehlen oder falsch gelesen würde: etwa lose
Dateien neben den Vorgängen oder ein Archivordner, der als ein einziger Vorgang gälte. Er liest nur die Namen
von Ordnern und Dateien und ändert an Ihrer Ablage nichts.

Bei der Einrichtung macht ihn der KI-Agent mit Ihnen. Später, etwa wenn Sie Ihre Ablage umbauen, sagen Sie
ihm auf dem Scan-Rechner: „Mach den Strukturtest“. Von Hand heißt der Befehl `vbkb structure`. Gehen Sie die
Meldungen gemeinsam durch: Manches löst eine Einstellung, falsch abgelegte Ordner verschieben Sie selbst.
Ein Verdacht kann auch falsch sein. Wiederholen Sie den Test, bis „Alles erklärt“ dasteht oder Sie wissen,
dass der Rest so gewollt ist.

> **Der Strukturtest erkennt keine vertraulichen Ordner.** Was nie gelesen werden darf, müssen Sie selbst nennen, und zwar vor dem ersten Einlesen.

Auf Wunsch wiederholt sich der Test von selbst: in der Verwaltung auf der Seite „Datenquellen“ unter
„Strukturtest“. Er listet jedes Mal alle Namen; wählen Sie bei großen Ablagen einen großen Abstand.

### Die Rechteprüfung

Jeder, der das Gedächtnis öffnen darf, kann alles lesen, was darin steht. Die Rechteprüfung zeigt, wo
jemand das Gedächtnis öffnen darf, aber nicht den Ordner, aus dem der Inhalt stammt: etwa einen
Unterordner, den nur die Buchhaltung lesen darf. Der Befehl heißt `vbkb permissions`. Er ändert nichts und
schreibt seinen Bericht in den Log-Ordner. Legen Sie vorher den leeren Ordner für das Gedächtnis mit seinen
Rechten an, sonst fehlt der Vergleich.

- **Verstoß:** Beheben Sie ihn, bevor eingelesen wird. Ist es ein Unterordner mit engeren Rechten, haben Sie
  vier Möglichkeiten: den Ordner sperren; dem Scan-Benutzer dort das Leserecht nehmen; das Gedächtnis nur
  für die freigeben, die alles lesen dürfen; oder den Inhalt in ein eigenes Hauptverzeichnis legen und dafür
  einen [geschützten Bereich](#geschützten-bereich-einrichten) einrichten.
- **Nicht prüfbar:** Der Grund steht dabei. Prüfen Sie die Stelle am Dateiserver oder NAS selbst.
- **Nichts gefunden:** ein gutes Zeichen, aber kein Beweis. Wer Mitglied einer Gruppe ist und welche Rechte
  einzelne Dateien haben, sieht die Prüfung nicht.

Fragen zum Bericht beantwortet der KI-Agent. Regelmäßig läuft die Prüfung, wenn Sie sie in der Verwaltung auf
der Seite „Rechner und Ordner“ einschalten. Eine Meldung bekommen Sie dann nicht; sehen Sie in den Bericht.
Ist dabei ein Laufwerk oder ein Gedächtnis nicht erreichbar, entsteht kein Bericht; am nächsten Tag versucht
es die Prüfung wieder.

## Dauerbetrieb

Beim ersten Lauf bittet Sie der KI-Agent, den Dauerbetrieb im Code-Ordner selbst zu starten. Das
Skript zeigt KI-Agent und Budget nur an und fragt nichts; solange die KI auf Ihr Ja wartet, zeigt es
keinen eingestellten KI-Agenten. Danach können Sie beides jederzeit mit `vbkb ai-agent` und
`vbkb ai-quota` ändern.

### Linux

```sh
./vbkb_setup.sh --setup
```

Das schreibt und startet die systemd-Benutzerdienste und legt den Befehl `vbkb` in `~/.local/bin`
an. Dienst und KI-Prozess laufen durch; alle 15 Minuten startet systemd sie neu, falls sie nicht mehr
laufen. Der Abgleich läuft jede Nacht um 04:30. Das Skript endet mit einem Fehler, solange Linger aus
ist. Stand: `systemctl --user list-timers 'vbkb-*'`; wieder herausnehmen mit `--remove`.

vbkb hält den Rechner unter Linux nur wach, solange es arbeitet, und kurz danach. Schalten Sie für den
Dauerbetrieb das automatische Schlafen des Systems aus. Soll der Rechner zwischendurch schlafen, lassen
Sie es an und stellen auf den Energiesparmodus um (Teil 3,
[Dauerbetrieb, Energiesparmodus](#dauerbetrieb-energiesparmodus)).

### Windows

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

Das richtet in der Aufgabenplanung den Dienst, den KI-Prozess und den nächtlichen Abgleich ein. Bis
Dienst und KI-Prozess laufen, kann es bis zu 15 Minuten dauern. Im Dauerbetrieb hält vbkb den Rechner
durchgehend wach. Die Aufgaben laufen nur, solange der Benutzer angemeldet ist, der sie eingerichtet
hat (kein gespeichertes Kennwort, keine Adminrechte). Lassen Sie ihn am Scan-Rechner angemeldet — Bildschirm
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

**Mit Claude Code empfehlen wir den Automatikmodus.** Claude Code prüft die meisten Schritte dann selbst,
statt vor jedem zu fragen, und trägt Notizen und Widersprüche meist ohne Unterbrechung ein. Für die normale
Büroarbeit ist das richtig; wer jeden Schritt selbst freigeben muss, bleibt beim Nachfragen. Es gibt dann
weniger Rückfragen, eine Garantie ist es nicht. Die Einrichtung schaltet ihn nicht ein, das machen Sie:

- **Desktop-App:** mit der Modus-Auswahl unter dem Eingabefeld.
- **Terminal:** mit Umschalt+Tab.

Wird er nicht angeboten, kann ihn die Verwaltung Ihres Claude-Kontos abgeschaltet haben.

## Mailassistent für Thunderbird, auf Wunsch

Mit dem Mailassistenten bearbeitet die KI Mails aus Thunderbird. Ein Knopf an der Mail öffnet ein kleines
Fenster: Dort legen Sie die Mail oder ihre Anhänge per Klick beim passenden Vorgang ab oder schreiben eine
kurze Anweisung ins Textfeld, etwa „Antworte, dass wir bis Freitag prüfen“. Für Größeres geben Sie die Mail
an Ihren KI-Agenten weiter und bearbeiten sie mit ihm im Gespräch. Gesendet wird immer von Hand.

Die Einrichtung des Arbeitsplatzes installiert ihn nicht und fragt nicht danach. Ist der Arbeitsplatz
fertig, sagen Sie Ihrem KI-Agenten:

> **„Richte den Mailassistenten ein.“**

Er führt Sie durch: Sie starten selbst ein kleines Einrichtungsprogramm, installieren ein Add-on in
Thunderbird und prüfen dessen Einstellungen. Admin-Rechte braucht es nicht.

- **Python 3.14** braucht das Hilfsprogramm, das Thunderbird mit der KI verbindet. Fehlt es, holt
  die Einrichtung es: unter Linux mit `uv` von astral.sh für Ihr Benutzerkonto, unter Windows von
  www.python.org (rund 12 MB), nur in den Ordner `vbkb-mail\program` in Ihrem Benutzerordner. Sperrt
  eine Firewall diese Adressen, geben Sie sie frei oder installieren Sie Python 3.14 vorher selbst.
- **Von Hand:** Wer jeden Schritt selbst machen will, sagt das dem KI-Agenten oder folgt der
  Anleitung `manual-setup.md` (englisch) im Ordner `skills/vbkb-mail/assets` des Programms.
- **Nach einem Update von vbkb** erneuert sich der Mailassistent nicht von selbst. Sagen Sie den Satz
  noch einmal, und installieren Sie danach das neue Add-on.

Bedienung, Datenschutz, Erneuern und Entfernen:
[Mailassistent für Thunderbird](user-guide-mail-assistant.de.md).

## Scan-Rechner und Arbeitsplatz auf einem Rechner

Das geht: Richten Sie zuerst den Scan-Rechner ein, dann auf demselben Rechner den Arbeitsplatz.
Soll der Rechner nachts schlafen, lesen Sie in Teil 3 „Dauerbetrieb, Energiesparmodus“.

# Teil 3 – Im Betrieb

## Die Einführung in drei Phasen

Jeder Vorgang geht durch zwei Schritte: Zuerst **liest** der Scan-Rechner seine Dokumente, danach schreibt
die **KI** aus dem Gelesenen die Akte. Mit dem Lesen ist der Rechner meist nach mehreren Tagen durch, die KI braucht für
die Akten eines großen Bestands Monate. Ein Vorgang lässt sich also schon im vollen Text durchsuchen, lange
bevor er eine Akte hat.

| Phase | Was geschieht | Wie lange |
|---|---|---|
| **1. Lesen** | Der Scan-Rechner liest den ganzen Bestand, das Neueste zuerst. Die KI bereitet schon die laufenden Vorgänge auf. | bei einem großen Dateiserver mehrere Tage, bei einem sehr großen auch länger |
| **2. Altbestand** | Alles ist gelesen, die Mitarbeiter arbeiten damit. Die KI schreibt nach und nach die Akten der ruhenden Vorgänge. | je nach Menge und KI-Kontingent Wochen bis viele Monate |
| **3. Alltag** | Der Altbestand ist fertig. Es kommt nur noch dazu, was sich täglich ändert. | auf Dauer |

Haben Sie nur freie Ordner und keine Vorgänge, entfällt Phase 2: Nach dem Lesen beginnt der Alltag.

**Akte und voller Text** haben verschiedene Aufgaben. Die Akte gibt den Überblick über einen Vorgang, und
Fragen über alle Vorgänge beantwortet die KI aus den Akten. Der volle Text ist für die Arbeit an einem
Vorgang da, den Sie schon kennen; in den Texten aller Vorgänge sucht die KI nur, wenn Sie zustimmen. Braucht
jemand die Akte eines ruhenden Vorgangs früher, sagt er seiner KI: „Erzeuge eine Akte für 1234“.

### Phase 1: Lesen

Lassen Sie den Rechner Tag und Nacht arbeiten. Gelesen wird ohnehin rund um die Uhr. Die KI wartet dagegen
in der Vorgabe auf die Nacht und das Wochenende. Solange noch niemand mit dem Gedächtnis arbeitet, muss sie
das nicht: Stellen Sie auf den Energiesparmodus um
([Auf Energiesparmodus umstellen](#auf-energiesparmodus-umstellen)), dann arbeitet auch sie am Tag. Solange
etwas zu tun ist, bleibt der Rechner wach. Das gilt für diese Phase auch bei einem sehr großen Bestand; ob
es danach dabei bleibt, entscheiden Sie mit Phase 2.

**Fertig** ist die Phase, wenn im Bericht des nächtlichen Abgleichs in der Zeile „Bestand“ steht: „noch
nicht eingelesen 0 Ordner“. Bleibt dort mehrere Nächte dieselbe kleine Zahl, lassen sich diese Ordner nicht
lesen. Fragen Sie den KI-Agenten auf dem Scan-Rechner: „Ist alles eingelesen, und woran hängt der Rest?“

### Phase 2: Altbestand

Jetzt arbeiten die Mitarbeiter mit dem Gedächtnis, und die KI arbeitet daneben die ruhenden Vorgänge ab. Im
Programm heißen sie „Archive“. Wie schnell das geht, bestimmt das KI-Kontingent.

**Unsere Empfehlung für Firmen mit Claude: ein eigenes Abo nur für den Scan-Rechner.** Dann nehmen sich
Mitarbeiter und Scan-Rechner nichts weg, und er darf sein Kontingent fast ganz ausnutzen.

**Teilen sich beide ein Abo,** geben Sie den Archiven eine eigene Zeit, in der niemand arbeitet, und kleine
Anteile:

| Was | In der Verwaltung | Einstellung |
|---|---|---|
| Zeit für Archive | Seite „Betriebszeiten“ | `times.legacy_window_start`, `times.legacy_window_end` |
| Tage, an denen sie rund um die Uhr laufen; wirkt nur zusammen mit einer eigenen Zeit | Seite „Betriebszeiten“ | `times.legacy_rest_days` |
| Grenzen bei einem Claude-Abo | Seite „Bremse“ | `quota_brake.legacy_share_5h`, `quota_brake.legacy_share_day`, `quota_brake.legacy_week_limit` |
| Grenzen bei einem Budget in Dollar | Seite „Kostengrenze“ | `quota_budget.legacy_share_day`, `quota_budget.legacy_month_limit` |

Perfekt lässt sich das nicht voreinstellen. Ein Beispiel: Die Archive beginnen um 19 Uhr, ein Mitarbeiter
arbeitet ausnahmsweise bis 22 Uhr, und um 21 Uhr ist sein 5-Stunden-Fenster verbraucht. Ob es der
Scan-Rechner war, zeigt `vbkb ai-run --quota-report`. Lassen Sie die Archive dann später beginnen, oder
senken Sie ihren Anteil am 5-Stunden-Fenster.

**Nicht jeder alte Vorgang braucht eine Akte.** Mit einem Stichtag (`ai.legacy_prepare_from`) bereitet die KI
ruhende Vorgänge, deren neueste Datei älter ist, nicht von selbst auf. Ihr voller Text bleibt durchsuchbar,
in der Suche über alle Vorgänge fehlen sie. Eine Datei, die am Stichtag oder später geändert wurde, oder eine Anforderung bringt ihnen doch
eine Akte.

**Fertig** ist die Phase, wenn `vbkb ai-run --quota-report` in der Zeile „Archive“ „nichts offen“ zeigt.
Unterwegs nennt die Zeile, wie viele noch offen sind und wann sie in etwa fertig sind.

### Phase 3: Alltag

Der Scan-Rechner liest nur noch, was neu ist oder sich geändert hat, und die KI führt die Akten nach. Ein
eigenes Abo braucht er dafür meist nicht mehr. Teilt er sich wieder eines mit den Mitarbeitern, stellen Sie
die Grenzen für Archive zurück auf kleine Anteile. Der Energiesparmodus kann bleiben: Der Rechner schläft,
wenn nichts zu tun ist.

## Die Verwaltung im Browser

Auf der Verwaltungsseite sehen Sie, ob der Scan-Rechner läuft, und ändern fast alle Einstellungen selbst,
jede mit einer kurzen Erklärung. Sie müssen die Seite nicht benutzen: Ihr KI-Agent kann dasselbe für
Sie einstellen.

**Öffnen:** Starten Sie am Scan-Rechner im Code-Ordner `vbkb_admin.sh` (Linux) oder doppelklicken Sie
auf `vbkb_admin.cmd` (Windows). Die Seite ist nur an diesem Rechner erreichbar. Sie schließt sich mit
„Verwaltung beenden“ oder nach 30 Minuten ohne Nutzung (voreingestellt); der Scan-Rechner arbeitet
weiter. Hat er keinen Bildschirm, hilft der Anhang („Verwaltung ohne Bildschirm am Scan-Rechner“).

**Ändern und speichern:** Ändern Sie, was Sie brauchen, und drücken Sie „Prüfen und speichern“. Sie
sehen jeden alten und neuen Wert, tragen einen Grund ein und drücken „Speichern“. Die Änderung gilt ab
der nächsten Runde des Scan-Rechners. Passwörter speichern Sie einzeln mit „Setzen“; angezeigt werden
sie nie. Seltene Einstellungen erscheinen, wenn Sie „Erweitert“ einschalten.

**Aufbau der Akte:** Auf der Seite „Akte“ legen Sie fest, was in den Akten steht und wonach die KI sucht.
Links sehen Sie den Aufbau als Baum, rechts bearbeiten Sie die gewählte Stelle. Ein „Schnipsel“ ist ein Teil
der Akte zu einem Thema, den die KI mit einer eigenen Anweisung schreibt.

- **Mit einer Vorlage anfangen:** Unter „Vorlagen“ übernehmen Sie einen ganzen Aufbau oder einzelne
  Schnipsel. Ein ganzer Aufbau ersetzt Ihre Abschnitte, Kopffelder und Wertelisten; die
  Beteiligtenliste bleibt. Er bringt auch Schlüsselwörter mit, sie kommen zu Ihren hinzu, und einen Text für
  „Welche Widersprüche angezeigt werden“. Den übernimmt die Seite nur, wenn Ihr Feld leer ist.
- **Etwas Eigenes ergänzen:** „Neuer Schnipsel“ führt Sie in fünf Schritten von der Frage, die die Akte
  beantworten soll, bis zum Platz auf der Projektseite.
- **Suchmuster prüfen:** Bei Datum, Postleitzahl und E-Mail-Adresse sehen Sie unter „An einem Text
  ausprobieren“ sofort, was das Muster findet.

Mit „Rückgängig“ nehmen Sie den letzten Schritt zurück; bis zum Speichern gilt noch nichts. Vor dem Speichern
lesen Sie unter „Was das für fertige Akten bedeutet“, was die KI neu schreibt und was bleibt. Ein neues Feld
zum Beispiel lässt sie den Teil in allen fertigen Akten neu schreiben; das kostet KI-Kontingent.

Ändern Sie nur die Anweisung an die KI, bleiben fertige Akten, wie sie sind. Sollen auch sie der neuen
Anweisung folgen, drücken Sie bei diesem Teil „In allen fertigen Akten neu befüllen“ und speichern. Auch das
kostet KI-Kontingent, bei vielen Akten viel.

Bis die KI eine Akte neu geschrieben hat, bleibt dort der bisherige Text stehen. Nur wenn er nicht mehr zum
geänderten Aufbau passt, steht an der Stelle „noch nicht erfasst“.

**Was Ihrer Firma wichtig ist:** So heißt ein Bereich auf der Seite „Akte“, im Baum unter „Wie die KI
Dokumente liest“. Hier sagen Sie der KI, worauf es in Ihren Unterlagen ankommt:

| Feld | Was Sie eintragen | Was eine Änderung auslöst |
|---|---|---|
| „Schlüsselwörter“ | einzelne Wörter, die einen Vorgang ausmachen, etwa „Frist“ oder „Kündigung“. Die KI bekommt die Stellen in langen Dokumenten vorgelegt, an denen sie stehen | Die KI liest lange Kerndokumente neu und ergänzt die Eckdaten. Fertige Texte in den Akten bleiben, bis Sie den Teil neu befüllen |
| „Welche Widersprüche angezeigt werden“ | in eigenen Sätzen, welche Widersprüche zwischen Dokumenten zählen und welche nicht, etwa „Beträge erst ab 100 Euro Unterschied“. Leer heißt: alle werden angezeigt | Die KI ordnet die offenen Widersprüche neu ein, ohne Dokumente zu lesen. Bis dahin sind alle offenen zu sehen |
| „Hinweise beim Lesen der Dokumente“ | Eigenheiten Ihrer Firma, etwa was eine Abkürzung bedeutet | **Die KI liest alle Dokumente neu. Das kostet viel KI-Kontingent** |
| „Hinweise beim Schreiben der Akte“ | wie die KI formulieren und worauf sie achten soll | gilt für Akten, die danach geschrieben werden |

Bei einem großen Vorgang passen nicht alle Kerndokumente in eine KI-Sitzung. Dann braucht die KI mehrere, und
auf der Projektseite steht so lange „Unterlagen vom … noch nicht eingearbeitet“.

**Sicherungen:** Auf der Seite „Sicherungen“ halten Sie mit „Sicherung anlegen“ den Stand der
Einstellungen fest und holen ihn mit „Zurückspielen“ wieder; vorher sehen Sie, was sich ändert.
Passwörter, Akten und Dokumente sind nicht dabei. Beim Speichern entsteht keine Sicherung von selbst,
vor dem Zurückspielen schon.

Zurück kommen nur die Einstellungen, nicht der Inhalt der Akten. Taucht dadurch ein Feld wieder auf, das Sie
entfernt hatten, kann es in fertigen Akten leer bleiben; die Seite weist nicht darauf hin. Drücken Sie dann
bei diesem Teil „In allen fertigen Akten neu befüllen“.

**Wecken und Schlafen:** Ob der Rechner schlafen darf, wählen Sie auf der Seite „Betriebszeiten“ unter
„Betriebsart“, die Weckzeiten auf der Seite „Wecken und Schlafen“. Beide zeigen, wie die Woche dann
aussieht. Verlangt die Seite nach dem Speichern die Einrichtung, starten Sie sie erneut; sonst weckt
noch der alte Plan. Wie das geht, steht unter
[Auf Energiesparmodus umstellen](#auf-energiesparmodus-umstellen).

## Eine Datenquelle dazunehmen

Sagen Sie es dem KI-Agenten auf dem Scan-Rechner, etwa „nimm den Angebotsordner auch auf“. Er trägt
die Quelle ein und veröffentlicht die Skills neu. Sagen Sie danach an jedem Arbeitsplatz noch einmal
„richte diesen Arbeitsplatz ein“ — er fragt dann nur nach dem Pfad der neuen Quelle.

Auch hier macht der KI-Agent zuerst den [Strukturtest](#der-strukturtest). Nennen Sie ihm vorher die Ordner,
die nie gelesen werden dürfen.

## Ordner ausschließen

Personalakten, Lohn und andere private Ordner sollten nie gelesen werden. Sagen Sie dem KI-Agenten
auf dem Scan-Rechner, welche Ordner draußen bleiben, etwa „lies den Ordner Personal nie“. Dateien aus
diesen Ordnern werden auch nicht per Mail oder Telegram verschickt.

**Die Sperre gilt für den Scan-Rechner, nicht für die KI am Arbeitsplatz.** Diese kann jede Datei öffnen, die
der angemeldete Mitarbeiter auf dem Server öffnen darf. Schützen Sie vertrauliche Ordner darum immer auch mit
den Zugriffsrechten auf dem Server.

Schließen Sie solche Ordner aus, bevor der Scan-Rechner sie liest. Eine Sperre wirkt nur für künftiges
Lesen, auch wenn Sie sie in der Verwaltung unter „Ausgenommene Ordner“ eintragen: Was die KI schon in eine
Akte geschrieben hat, bleibt stehen. Sperren Sie einen ganzen Vorgang erst später, bleiben seine Akte, die
Notizen und die Beteiligten im Gedächtnis.

**Achtung:** Eine Sperre gilt nicht für einen Ordner darunter, den Sie als eigene Datenquelle
eingetragen haben. Er braucht eine eigene Sperre. Die Regeln dahinter stehen im Anhang („Ordner
ausschließen: die Regeln“).

## Geschützten Bereich einrichten

Soll eine Abteilung ein Gedächtnis haben, das die anderen nicht sehen, etwa die Buchhaltung, richten Sie
dafür einen eigenen Bereich ein. Er läuft auf demselben Scan-Rechner, hat aber eine eigene Anpassung, ein
eigenes Gedächtnis und eigene Prozesse. Auch der Aufbau der Akte kann ein anderer sein. Bis etwa vier Bereiche
sind gut zu handhaben.

**Bedingung:** Jeder Bereich braucht ein eigenes Hauptverzeichnis. Ein Ordner mit engeren Rechten innerhalb
eines gemeinsamen Laufwerks kann kein Bereich werden, und Rechte je Datei oder Notiz übernimmt vbkb nicht.

> **Wer auf dem Scan-Rechner Administrator ist oder sich als Scan-Benutzer anmeldet, sieht alle Bereiche.**

Am einfachsten sagen Sie dem KI-Agenten auf dem Scan-Rechner „richte einen geschützten Bereich ein“. Die
Rechte setzen Sie immer selbst.

Melden Sie sich für alle Befehle hier als **Scan-Benutzer** an, auch für die Einrichtung, und öffnen Sie den
Code-Ordner. Sonst gilt die Rechteprüfung für das falsche Konto, und die Aufgaben laufen darunter. Unter Windows
heißt es in PowerShell überall `.\vbkb.cmd` statt `vbkb`.

### 1. Das Gedächtnis für alle bereinigen

Nur nötig, wenn es schon ein Gedächtnis für alle gibt. Es darf den geschützten Ordner nicht lesen, und was es
daraus schon gelesen hat, muss weg. **Weder Sperren noch Verschieben löscht die Akten, und die Rechteprüfung
sieht sie nicht.** Verschieben Sie die Dokumente darum erst nach diesem Schritt.

1. **Sperren:** Tragen Sie in der Anpassung dieses Gedächtnisses unter „Gesperrte Ordner“ den Ordner ein, in dem
   die Dokumente heute liegen. Liegt das neue Hauptverzeichnis in einem Laufwerk, das dort gelesen wird,
   sperren Sie es ebenso, bevor Sie es anlegen. Haben Sie die Dokumente schon verschoben, sperren Sie auch den
   alten Ort. Ist der Ordner dort selbst ein Laufwerk, gilt der Absatz unter dieser Liste.
2. **Einen Durchlauf abwarten:** Er läuft nachts, sofort geht es mit `vbkb run --sweep`, dazu `--config <ort der config.json>`,
   wenn die Anpassung dieses Gedächtnisses nicht am üblichen Ort liegt (siehe Schritt 3). Fertig ist er erst bei
   „Sweep fertig“. Er löscht die Texte der Dokumente und die Ordner, die nur durchsuchbar sind.
3. **Akten löschen:** Die Akte jedes gesperrten Vorgangs bleibt liegen, mit allem, was die KI geschrieben hat,
   und den Notizen. Sie finden sie, wenn Sie im Gedächtnis nach `excluded:` suchen (Kopf der `_Project.md`).
   Sichern Sie Notizen, die Sie noch brauchen, an einem geschützten Ort und löschen Sie den ganzen Ordner der
   Akte.
   **War nur ein Unterordner eines Vorgangs geschützt,** trägt dessen Akte keinen Vermerk und kann trotzdem
   Inhalt daraus enthalten. Löschen Sie auch sie; der nächste Durchlauf legt sie ohne den Unterordner neu an.
   Löschen Sie dazu ihre Dateien in `_Requests/findings` und `_Requests/findings/_done`, sie enthalten Werte aus
   den Dokumenten. Ihr Name beginnt mit der Kennung der Akte (`dossier_id` in `_Parts/key.json`; vor dem Löschen
   nachsehen).
4. **Nachsehen:** Suchen Sie im ganzen Ordner des Gedächtnisses, in Dateinamen **und Dateiinhalten**, nach dem
   Namen eines dieser Vorgänge und nach einem Wort ohne Umlaute, das nur in einem Dokument des Bereichs vorkommt.
   Dateiinhalte unter Linux: `grep -rIl "<wort>" <gedächtnis>`, unter Windows in PowerShell:

   ```powershell
   Get-ChildItem -LiteralPath "\\?\<gedächtnis>" -Recurse -File -Force | Select-String -SimpleMatch "<wort>" -List | ForEach-Object Path
   ```

   Das `\\?\` gehört dazu, sonst können Dateien mit langen Pfaden fehlen. Liegt das Gedächtnis auf einer Freigabe,
   schreiben Sie statt `\\server\freigabe\…` hier `\\?\UNC\server\freigabe\…`.

   Das Wort darf nirgends mehr stehen. Der Name kann noch vorkommen: bis 30 Tage in `Web/Activity.html`,
   dazu in `Web/Reconcile`, unter `_Requests` und als Verweis in einer anderen Akte. Ist schon der Name
   vertraulich, entfernen Sie ihn auch dort.

**Der Briefkasten liegt außerhalb des Gedächtnisses** (Einstellung „Briefkasten“, `machine.exchange`): Dann steht
dieser Ordner an der Stelle von `_Requests`. Löschen und suchen Sie bei Punkt 3 und 4 auch dort.

**Der Ordner ist dort selbst ein Laufwerk:** Nehmen Sie es nicht gleich heraus, sonst räumt der Durchlauf nichts
auf. Hat seine Datenquelle **nur dieses eine Laufwerk**, tragen Sie bei ihr unter „Ausgenommene Ordner“ `**` ein.
Hat sie mehrere, würde `**` auch die anderen leeren: Sperren Sie dann jeden obersten Ordner dieses Laufwerks
einzeln (gleichnamige Ordner auf den anderen Laufwerken der Quelle sind mit gesperrt). Weiter mit Punkt 2 und 3.
Erst danach nehmen Sie das Laufwerk heraus. Haben Sie einzeln gesperrt, löschen Sie zuletzt noch seinen Ordner
„… (lose Dateien)“ im Gedächtnis.

Denken Sie auch an Papierkorb, Vorgängerversionen und Sicherungen des Servers: Wer dort herankommt, findet die
alten Akten noch. Auch auf dem Scan-Rechner bleiben Texte und Namen zurück: im Arbeitsordner, im Log-Ordner, im
Ordner für „Alte Protokolle“, falls eingetragen, und in den Sitzungsprotokollen des KI-Agenten (bei Claude Code
`~/.claude/projects`). Diese Ordner darf nur der Scan-Benutzer öffnen können; das prüft die
[Rechteprüfung](#die-rechteprüfung). Bei opencode sehen Sie die Protokolle selbst nach, ihren Ort kennt sie nicht.

### 2. Ordner und Rechte

Legen Sie auf dem Dateiserver ein Hauptverzeichnis an, darin einen Ordner für die Dokumente und daneben einen
für das Gedächtnis:

```
Buchhaltung/
  Dokumente/      wird eingelesen
  Gedächtnis/     hier schreibt vbkb
```

Das Gedächtnis darf nicht **in** dem Ordner liegen, der eingelesen wird; das lehnt die Einrichtung ab.

- **Hauptverzeichnis:** Zugriff nur für die Gruppe der Abteilung und den Scan-Benutzer. Der Scan-Benutzer ist
  für alle Bereiche derselbe; er braucht Leserecht auf die Dokumente und Schreibrecht im Gedächtnis.
- **Wer mehrere Bereiche sehen darf**, etwa die Geschäftsführung, bekommt Leserecht auf jedes dieser
  Gedächtnisse und die Dokumente dazu.
- **Arbeitsordner, Log-Ordner, Ordner der Anpassung und Passwortdatei:** je Bereich eigene, auf der Festplatte
  des Scan-Rechners, nur für den Scan-Benutzer. Im Arbeitsordner liegen die Texte aller Dokumente. Anpassung und
  Passwortdatei sieht die Rechteprüfung nicht an. Linux: `chmod 700 <ordner>`; Windows: Vererbung
  abschalten und die übrigen Benutzer herausnehmen. Haben Sie für „Alte Protokolle“ einen eigenen Ordner
  eingetragen, gilt für ihn dasselbe wie für den Log-Ordner.
- **Briefkasten**, falls Sie ihn aus dem Gedächtnis heraus verlegt haben: je Bereich ein eigener Ordner, den nur
  öffnen darf, wer auch das Gedächtnis öffnen darf. Darin stehen Werte aus den Dokumenten. Die Rechteprüfung
  vergleicht beide.
- **Scan-Rechner unter Linux:** Das Gedächtnis braucht eine eigene Einbindung mit Schreibrecht. Damit andere
  Benutzer des Rechners nicht mitlesen, ergänzen Sie bei beiden Einbindungen `file_mode=0600,dir_mode=0700`
  ([Anhang](#windows-freigabe-unter-linux-einhängen)).

Setzen Sie erst die Rechte, und verschieben Sie dann die Dokumente. Sehen Sie danach an einem Unterordner nach:
Verschobene Ordner können ihre alten, offeneren Rechte behalten.

### 3. Anpassung

Jeder Bereich hat eine eigene `config.json` in einem eigenen Ordner, zum Beispiel
`_Config/buchhaltung/config.json`. Legen Sie zuerst diesen Ordner an. Der erste Befehl erzeugt dann die Datei,
der zweite öffnet die Verwaltung dazu:

```sh
vbkb set language de --reason "neuer Bereich" --config <ort der config.json>
vbkb admin --config <ort der config.json>
```

Kopieren Sie nicht die Anpassung eines anderen Bereichs: Dessen Freigabeliste, Passwortdatei und Postfach kämen
mit. Jeder Befehl von Hand braucht `--config`, sonst gilt er für die Anpassung am üblichen Ort
(`_Config/pipeline/config.json` neben dem Code-Ordner).

Tragen Sie Gedächtnis, Arbeitsordner, Log-Ordner und Datenquellen des Bereichs ein, dazu eine eigene Datei für
die Passwörter (`machine.secrets_file`).

**KI:** Die Dokumente gehen an den KI-Anbieter, den Sie in dieser Anpassung wählen. Jeder Bereich rechnet sein
Budget für sich; zusammen können sie also mehr verbrauchen, als in einem Bereich steht. Die Anmeldung
bei der KI gilt für den ganzen Scan-Benutzer, also für alle Bereiche.

#### Gemeinsame Einstellungen

Was in allen Bereichen gleich sein soll, müssen Sie nicht mehrfach pflegen. Es steht einmal in einer
gemeinsamen Datei, `_Config/shared.json`, und jede `config.json` verweist mit dieser Zeile darauf:

```json
"base": "../shared.json"
```

Ein Wert, der in der `config.json` eines Bereichs steht, geht dem gemeinsamen vor. Listen werden dabei ganz
ersetzt, nicht ergänzt.

| | Einstellungen |
|---|---|
| **Gemeinsam** | Dauerbetrieb oder Energiesparmodus, Nachtfenster, Ruhe- und Feiertage, Weckzeiten; Pfade der Programme; Sprache, Firmenname, Mailserver für Störmeldungen; Grenzwerte beim Lesen, regelmäßige Prüfungen |
| **Ihre Entscheidung** | Aufbau der Akte (nur als Ganzes), Regeln für das Einlesen, KI-Anbieter und Modell, KI-Budget (es gilt je Bereich) |
| **Immer getrennt** | Gedächtnis, Arbeits- und Log-Ordner, Briefkasten, Passwortdatei, Datenquellen, gesperrte Ordner, Zusatzmodule, Mail und Telegram mit ihren Freigabelisten, Empfänger der Störmeldungen, Seitentitel, angelernte Begriffe |

Lassen Sie das den KI-Agenten auf dem Scan-Rechner machen: Er legt die Datei an und verschiebt die Werte. Danach
genügt „ändere das für alle Bereiche“, „nur in der Buchhaltung“ oder „vergleiche die Anpassungen“.

Von Hand ändern Sie einen gemeinsamen Wert mit `vbkb set … --config <ort der shared.json>`. Dass die Prüfung danach
Gedächtnis, Arbeits- und Log-Ordner vermisst, ist bei dieser Datei richtig. Beachten Sie:

- **Die Verwaltung** (`vbkb admin`) speichert immer in die Anpassung des Bereichs. Ein dort geänderter Wert folgt
  dem gemeinsamen nicht mehr.
- **Aufbau der Akte:** Steht in der `config.json` eines Bereichs ein eigenes `dossier.refill`, werden seine fertigen
  Akten nach einer gemeinsamen Änderung nicht neu befüllt. Verschieben Sie diesen Eintrag mit dem Aufbau.
- **Energiesparmodus, Nachtfenster und Weckzeiten:** Starten Sie nach einer Änderung die Einrichtung für jeden Bereich erneut.
- **Sicherung:** Die Sicherungen der Verwaltung enthalten die gemeinsame Datei nicht. Kopieren Sie sie vor einer
  Änderung.

### 4. Prüfen, bevor eingelesen wird

```sh
vbkb permissions --config <ort des ersten> --config <ort des zweiten>
vbkb check <ort der config.json>
vbkb structure --config <ort der config.json>
```

Nennen Sie der [Rechteprüfung](#die-rechteprüfung) immer **alle** Bereiche: Sie vergleicht auch, ob ein Bereich
Ordner eines anderen mitliest. Beheben Sie jeden Verstoß jetzt, und sehen Sie bei „nicht prüfbar“ erst selbst
nach. Die Prüfung hält nichts an, und was einmal eingelesen ist, bleibt im Gedächtnis.

### 5. Einrichten

**Linux:**

```sh
./vbkb_setup.sh --setup --area Buchhaltung --config <ort der config.json>
```

**Windows:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup -Area Buchhaltung -Config <ort der config.json>
```

Danach beginnt das Einlesen. Der Name darf Buchstaben ohne Umlaute, Ziffern, `_` und `-` enthalten. Er steht
am Ende der Dienste und Aufgaben (`vbkb-service-Buchhaltung`). Der erste Bereich braucht keinen Namen. Nennen
Sie Namen und Anpassung bei jeder späteren Einrichtung wieder, sonst gilt sie dem Bereich ohne Namen.
Gehört die Anpassung schon einem anderen Bereich, richtet das Skript nichts ein und nennt ihn.

### 6. Schlusstest

Erst dieser Test zeigt, dass der Bereich dicht ist:

- Ein Mitarbeiter, der nicht dazugehört, meldet sich an seinem Rechner an. Er darf weder die Dokumente noch das
  Gedächtnis öffnen können.
- Suchen Sie im Gedächtnis für alle nach einem Vorgang aus diesem Bereich, und fragen Sie den KI-Agenten dort
  danach. Beide dürfen keinen Inhalt finden. Sonst ist Schritt 1 nicht fertig.
- Mit Mail oder Telegram: Jemand, der nicht auf der Freigabeliste steht, fragt und bekommt keine Auskunft.

### Mail und Telegram

Beides ist in einem neuen Bereich aus. Unterwegs gelten die Rechte des Dateiservers nicht; dort entscheidet
allein die Freigabeliste. Darum braucht jeder Bereich einen **eigenen Bot, ein eigenes Postfach, eine eigene
Datei mit den Passwörtern und eine eigene Freigabeliste** (`telegram.whitelist`, `mail.whitelist`). Wechselt
jemand die Abteilung, nehmen Sie ihn auch dort heraus.

Können Mitarbeiter von unterwegs Dateien ablegen, schalten Sie im Gedächtnis für alle „Ablage in gesperrte
Ordner“ aus (`mobile_upload.blocked_folders`). Sonst ist das auch in einem dort gesperrten Bereich möglich.

### Im Betrieb

- **Aktualisieren** gilt für alle Bereiche zugleich. Lässt sich ein Bereich nicht einrichten, etwa weil seine
  Anpassung nicht lesbar ist, bleibt es für alle beim alten Stand.
- **Einen Bereich entfernen:** Linux `./vbkb_setup.sh --remove --area Buchhaltung`, Windows das Skript mit
  `-Remove -Area Buchhaltung`. Seine Programme werden angehalten; Anpassung, Gedächtnis, Arbeits- und
  Log-Ordner bleiben liegen. Am Schluss nennt das Skript die Angaben, mit denen Sie ihn wieder einrichten.
- **Später gesperrt oder gelöscht:** Auch dann bleibt die Akte im Gedächtnis. Muss der Inhalt weg, gehen Sie vor
  wie in Schritt 1.
- **Vertrauliche Namen:** Ein Ordner, den der Scan-Benutzer nicht öffnen darf, kann trotzdem mit seinem Namen im
  Ordnerverzeichnis stehen. Ist schon der Name vertraulich, sperren Sie den Ordner.
- **Mehrere Gedächtnisse an einem Arbeitsplatz:** Die Skills und der Mailassistent arbeiten bisher mit einem
  Gedächtnis.

## Dauerbetrieb, Energiesparmodus

vbkb kennt zwei Betriebsarten. Sie können jederzeit umstellen; am einfachsten sagen Sie dem
KI-Agenten auf dem Scan-Rechner „stell auf Energiesparmodus um“ oder „stell auf Dauerbetrieb um“.

| | Dauerbetrieb (Vorgabe) | Energiesparmodus |
|---|---|---|
| Der Rechner | läuft durch | darf schlafen, vbkb weckt ihn zu festen Zeiten |
| Neue und geänderte Dokumente lesen | jederzeit; in Vorgängen und freien Ordnern, die länger als sieben Tage ruhen, manches erst beim täglichen ganzen Durchlauf | sobald der Rechner wach ist, manches in ruhenden Ordnern erst beim täglichen ganzen Durchlauf |
| Schwere Arbeit: Akten füllen und nachführen, täglicher ganzer Durchlauf | im Ruhefenster: nachts von 22 bis 6 Uhr, samstags und sonntags ganztags | sofort, sobald der Rechner wach ist |
| Anforderungen und Fragen von unterwegs | jederzeit | sobald der Rechner wach ist |

Gebremst wird die KI im Energiesparmodus nur noch vom Budget oder vom Abo und, falls Sie welche
eingestellt haben, von eigenen Stunden für Archive. Mit einem Claude-Abo bedenken Sie: Der
Scan-Rechner und Sie selbst teilen sich die Fenster des Abos, und seine Arbeit fällt dann in Ihre
Arbeitszeit. Sobald die Mitarbeiter mit dem Gedächtnis arbeiten, ist bei einem sehr großen Bestand mit
sehr viel täglichem Zuwachs der Dauerbetrieb die bessere Wahl. Wie viel noch offen ist, zeigt `vbkb ai-run --quota-report`:

| Zeile | Was sie zählt |
|---|---|
| „Laufend, noch nicht aufbereitet“ | Vorgänge mit Änderungen in den letzten sieben Tagen, die die KI noch nie gefüllt hat, und wie viel Text das ist; sie kommen zuerst |
| „Nachzufüllen“ | Akten, in denen nach dem ersten Füllen noch Teile fehlen oder neu zu schreiben sind |
| „Archive“ | ruhende Vorgänge, also ohne Änderung in den letzten sieben Tagen: befüllt, offen und wann sie in etwa fertig sind; „nichts offen“ heißt: alle sind einmal gefüllt. Mit einem Stichtag steht dort auch, wie viele „nur Volltext“ haben |

### Auf Energiesparmodus umstellen

Der Energiesparmodus ist eine einzige Einstellung: Alle sieben Wochentage zählen als Ruhetag. Führen
Sie die Befehle im Code-Ordner aus, unter Windows in PowerShell und mit `.\vbkb.cmd` statt `vbkb`; die
einfachen Anführungszeichen bleiben:

```sh
vbkb set times.rest_days '[0,1,2,3,4,5,6]' --reason "Energiesparmodus"
vbkb wake-times
```

`vbkb wake-times` zeigt die Weckzeiten je Wochentag oder sagt, warum es keine gibt. **Starten Sie danach
die Einrichtung erneut**, denn erst sie gibt die Weckzeiten an das Betriebssystem weiter. Das gilt
genauso nach jeder späteren Änderung der Weckzeiten; sonst weckt der alte Plan. Haben Sie bei der
Einrichtung einen eigenen Ort der Anpassung oder eine eigene Zeit für den Abgleich angegeben, nennen Sie
beides wieder (Linux `--config`, `--reconcile-at`; Windows `-Config`, `-ReconcileAt`).

**Linux:**

```sh
./vbkb_setup.sh --setup
```

**Windows:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup
```

**Schalten Sie das automatische Schlafen im System ein**, falls es aus ist, etwa weil Sie es für den
Dauerbetrieb ausgeschaltet haben. vbkb legt den Rechner nie schlafen, das macht Ihr System: Stellen Sie
dort ein, dass er nach einer Zeit ohne Benutzung schläft. Ohne diese Einstellung bleibt er an.

- **Linux:** in den Energieeinstellungen des Desktops oder, ohne Desktop, mit `IdleAction` in
  `logind.conf`.
- **Windows:** in den Energieoptionen.

### Weckzeiten

Drei Abstände in Stunden bestimmen, wie oft vbkb den Rechner weckt. `0` heißt: dann nie wecken.

| Einstellung | Vorgabe | Wann |
|---|---|---|
| `times.wake_every_h` | 2 | an Arbeitstagen, ab `times.wake_window_start` (8 Uhr) bis vor `times.wake_window_end` (20 Uhr) |
| `times.wake_free_day_every_h` | 2 | an den freien Tagen `times.legacy_rest_days` (Samstag und Sonntag), in denselben Stunden |
| `times.wake_night_every_h` | 6 | jede Nacht im Ruhefenster, ab 22 Uhr; haben die Archive eigene Stunden (`times.legacy_window_start`, `times.legacy_window_end`), dann in diesen |

Einen Abstand ändern Sie zum Beispiel mit `vbkb set times.wake_every_h 4 --reason "Weckzeiten"`. Soll
vbkb den Rechner gar nicht wecken, setzen Sie alle drei auf `0`. Starten Sie danach die Einrichtung
erneut.

Mit den Vorgaben weckt vbkb jeden Tag um 4, 8, 10, 12, 14, 16, 18 und 22 Uhr. Feiertage kennt der
Weckplan nicht. Solange der Rechner schläft, bleiben Anforderungen und Fragen per Mail oder Telegram
liegen; wer Fragen von unterwegs nutzt, sollte ihn ab und zu wecken lassen.

Das Wecken übernimmt das Betriebssystem:

- **Linux:** `vbkb-wake.timer` und `vbkb-wake.service` in `~/.config/systemd/user/`. Meldet die
  Einrichtung „This computer cannot be woken by vbkb“, fehlt das Recht zum Wecken oder eine passende
  Uhr. Alles andere läuft; vbkb macht weiter, sobald der Rechner wach ist.
- **Windows:** die Aufgabe `vbkb-wake` in der Aufgabenplanung. Die Einrichtung prüft, ob Windows den
  Rechner wecken darf („Check of the wake timers“), und ändert daran nichts. Meldet sie „off“ oder
  „important wake timers only“, stellen Sie es selbst um: Systemsteuerung → Energieoptionen →
  Energiesparplaneinstellungen ändern → Erweiterte Energieeinstellungen ändern → Energie sparen →
  Zeitgeber zur Aktivierung zulassen → **Aktivieren**, bei einem Notebook für Netz- und Akkubetrieb.
  Kann sie die Einstellung nicht lesen („not readable“), sehen Sie an derselben Stelle nach. Meldet sie
  „Modern Standby (S0)“, ist das Wecken nicht sicher; ob es geklappt hat, zeigt die Startseite.

### Wach bleiben und einschlafen

Im Energiesparmodus hält vbkb den Rechner unter Linux wie unter Windows wach, solange es arbeitet, und
nach einer beantworteten Frage noch 15 Minuten (`times.afterglow_min`), damit eine Rückfrage nicht bis
zum nächsten Wecken wartet. Wann er danach einschläft, entscheidet die Energieeinstellung Ihres Systems.

Nach dem Aufwachen macht vbkb weiter und holt den nächtlichen Abgleich nach. Liegt eine Datenquelle auf
einer Netzfreigabe, braucht die Verbindung nach dem Aufwachen ein bis zwei Minuten; die erste Runde
meldet dann eine Störung der Startprüfung, die sich mit der nächsten Runde erledigt. Störmeldungen per
Mail kommen dafür erst, wenn die Störung eine Stunde anhält.

### Zurück in den Dauerbetrieb

Tragen Sie nur Ihre Ruhetage ein (0 = Montag bis 6 = Sonntag), hier Samstag und Sonntag:

```sh
vbkb set times.rest_days '[5,6]' --reason "Dauerbetrieb"
```

Starten Sie danach die Einrichtung erneut wie oben; sie nimmt das Wecken heraus. Unter Linux schalten Sie
das automatische Schlafen des Systems aus. Unter Windows hält vbkb den Rechner wieder durchgehend wach.

## KI-Agent wechseln

Am besten mit `vbkb ai-agent`. Der Befehl stellt die passende Kostenkontrolle gleich mit um;
`vbkb set ai.connector …` ändert nur den KI-Agenten und lässt die falsche Kostenkontrolle stehen. In
der Verwaltung geht es auf der Seite „KI-Anschluss“: Schlägt sie eine andere Rechenweise vor, stellen
Sie auch die um.

## Aktualisieren

Sagen Sie dem KI-Agenten auf dem Scan-Rechner „aktualisiere vbkb“: Er zeigt Ihnen zuerst in einem
Probelauf, was sich ändern würde, und wartet auf Ihr Ja. Oder starten Sie es selbst im Code-Ordner, erst
als Probelauf, dann richtig:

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

Das Skript holt die neueste veröffentlichte Fassung. Es hält vbkb an, wartet, bis nichts davon mehr läuft
(höchstens zehn Minuten; läuft dann noch etwas, bricht es ab und lässt den Code, wie er ist), tauscht
Code und Bibliotheken, richtet Dienste bzw. Aufgaben neu ein, erneuert die Doku im Gedächtnis und
startet vbkb wieder. Unter Linux beendet systemd, was 90 Sekunden nach dem Anhalten noch läuft.
Installierte Zusätze, etwa die Spracherkennung, bleiben; was abgeschaltet war, bleibt abgeschaltet,
außer den Aufgaben der Struktur- und der Rechteprüfung: Bei ihnen entscheidet die Einstellung. Das
dauert einige Minuten. Brechen Sie es nicht ab.

**Rückweg:** Vor dem ersten Schritt prüft das Skript alles; passt etwas nicht, etwa weil Dateien im
Code-Ordner geändert wurden, ändert es nichts. Scheitert danach ein Schritt oder drücken Sie Strg+C,
stellt es den alten Stand von selbst wieder her und nennt den Grund. Gelingt auch das nicht, zeigt es die
Schritte für die Hand. Wird das Update ganz abgewürgt, etwa durch einen Neustart, steht vbkb, bis Sie
die Einrichtung erneut starten (`--setup` bzw. `-Setup`), bei mehreren Bereichen für jeden, mit
`--area` bzw. `-Area`; führen Sie davor im Code-Ordner
`uv sync --frozen` aus, mit `--extra` für jeden Zusatz. Haben Sie einen eigenen Ort der Anpassung oder
eine eigene Zeit für den Abgleich, nennen Sie beides bei der Einrichtung wieder (Linux `--config`,
`--reconcile-at`; Windows `-Config`, `-ReconcileAt`).

**Skills erneuern.** Sagen Sie danach dem KI-Agenten auf dem Scan-Rechner **„veröffentliche die Skills“**
(oder „publish the skills“). Der Einrichtungsskill vergleicht sich zuerst mit dem Code, erneuert
sich bei Bedarf selbst und legt dann alle Skills ins Gedächtnis. Die Arbeitsplätze holen die neuen
Skills bei ihrem nächsten Start.

Python und alle Bibliotheken sind festgenagelt (`.python-version`, `uv.lock`); sie ändern sich nur
mit einer neuen Version.

### Von Hand, wenn das Skript `--update` nicht kennt

Kennt das Einrichtungsskript Ihrer Fassung `--update` bzw. `-Update` nicht, aktualisieren Sie einmal von
Hand, im Code-Ordner:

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

Zum Schluss erneuern Sie die Skills wie oben.

## Den Scan-Rechner umziehen

**Der Log-Ordner muss mit.** Nur dort steht, was die KI aus jedem Dokument gelesen hat. Fehlt er auf dem
neuen Rechner, legt die Einrichtung einen leeren an, ohne Sie zu warnen, und die KI liest die Dokumente aller
fertigen Akten noch einmal. Das kostet KI-Kontingent.

1. **Halten Sie zuerst den alten Rechner an**, und starten Sie vbkb dort nicht wieder; zwei Scan-Rechner
   bemerken einander nicht. Nehmen Sie den Dauerbetrieb im Code-Ordner heraus (Linux
   `./vbkb_setup.sh --remove`, Windows das Skript aus Teil 1 mit `-Remove` statt `-Setup`), bei mehreren
   Bereichen für jeden. Das hält auch die laufenden Programme an. Nennt das Skript unter Windows etwas, das
   noch läuft, beenden Sie es im Task-Manager.
2. **Kopieren Sie auf den neuen Rechner**, bevor Sie dort etwas einrichten: den Log-Ordner, den
   Konfigurationsordner `_Config` und die Datei mit den Passwörtern. Nehmen Sie auch den Arbeitsordner mit,
   sonst liest der Scan-Rechner alle Vorgänge neu ein. Das Gedächtnis kopieren Sie nur, wenn es auf dem
   alten Rechner liegt.
3. **Richten Sie den neuen Rechner ein** wie in Teil 1. Sagen Sie dem KI-Agenten gleich, dass der
   Scan-Rechner umgezogen ist und wo die kopierten Ordner liegen. Diese Pfade müssen in der Anpassung
   stehen, bevor Sie den Dauerbetrieb starten.

Liegt das Gedächtnis danach an einem anderen Ort, sagen Sie an jedem Arbeitsplatz noch einmal „richte
diesen Arbeitsplatz ein“ und nennen den neuen Pfad.

## Den Datenserver umziehen

Ziehen Ihre Dokumente auf einen anderen Server, planen Sie den Umzug von Hand. **Lassen Sie den alten Server
stehen, bis mit dem neuen alles funktioniert.**

1. **Bringen Sie die Sperrliste auf den heutigen Stand** (Seite „Datenquellen“, „Gesperrte Ordner“). Ordner,
   die seit dem Sperren umbenannt oder verschoben wurden oder nur mit ihrer Kennung eingetragen sind, erkennt
   der Scan-Rechner am neuen Ort nicht wieder und würde sie lesen.
2. **Kopieren Sie mit den Änderungszeiten der Ordner**, während niemand in den Ordnern arbeitet: unter Linux
   mit `rsync -a`, unter Windows mit `robocopy <alt> <neu> /E /DCOPY:DAT`, nicht mit `xcopy`. Die
   Zugriffsrechte richten Sie auf dem neuen Server selbst ein.
3. **Stellen Sie den Pfad um**: Seite „Datenquellen“, „Laufwerke auf diesem Rechner“. Die Namen und die
   Aufteilung der Ordner darunter bleiben gleich.
4. **Warten Sie eine Nacht ab, bevor wieder jemand in den Ordnern arbeitet.** In dieser Nacht merkt sich der
   Scan-Rechner die Ordner am neuen Ort.

Wer die Zeiten nicht mitkopiert oder zu früh weiterarbeitet, riskiert, dass einzelne Vorgänge eine neue,
leere Akte bekommen. Ihre Notizen stehen dann noch in der alten.

Hat sich auch an den Arbeitsplätzen der Pfad geändert, sagen Sie dort noch einmal „richte diesen Arbeitsplatz
ein“.

## Befehle für den Alltag

| Befehl | Was er tut |
|---|---|
| `vbkb admin` | Die Verwaltung im Browser öffnen |
| `vbkb check` | Prüft Anpassung, Zusatzmodule, KI-Anschluss, Programme und Orte; ändert nichts |
| `vbkb structure` | Der Strukturtest: zeigt vor dem ersten Einlesen oder nach einem Umbau der Ablage, was fehlen oder falsch gelesen würde. Liest nur Namen; der vollständige Bericht liegt im Arbeitsordner (`--report <datei>`: an einem anderen Ort) |
| `vbkb permissions` | Die Rechteprüfung: zeigt, wer das Gedächtnis öffnen darf, aber nicht das Original. Bei mehreren Bereichen jeden mit `--config <datei>` nennen; der Bericht liegt im Log-Ordner des ersten |
| `vbkb run --case <nr>` / `--sweep` / `--poll` | Von Hand einlesen: einen Vorgang, alle, oder nur neue und geänderte |
| `vbkb ai-run --once` / `--quota-report` | Eine KI-Runde / das Budget oder Kontingent anzeigen |
| `vbkb ai-agent` | Den KI-Agenten wählen und bei opencode das Modell (`--show`: nur zeigen) |
| `vbkb ai-quota` | Die Warnung zeigen und das Budget einstellen — bei Claude Code die Bremse (`--show`: nur Werte zeigen) |
| `vbkb wake-times` | Die Weckzeiten des Energiesparmodus je Wochentag anzeigen |
| `vbkb value <schlüssel>` | Einen Wert der Anpassung anzeigen |
| `vbkb set <schlüssel> <wert> --reason "…"` | Einen Wert der Anpassung ändern, dann prüfen; kurze Zahlenlisten in einfachen Anführungszeichen, andere Listen und Objekte als JSON in einer Datei: `--value-file <datei>` statt `<wert>` |
| `vbkb set <schlüssel> <wert> --preview` | Nur zeigen, was die Änderung für fertige Akten bedeutet, etwa bei einem neuen Aufbau der Akte; schreibt nichts, ein Grund ist nicht nötig |
| `vbkb test-mail` | Die Probe-Störmeldung an alle Empfänger schicken |
| `vbkb docs` | Die Doku ins Gedächtnis legen (macht die Einrichtung) |

Unter Linux legt die Einrichtung einen Link `vbkb` in `~/.local/bin` an; unter Windows ist `vbkb`
die Datei `vbkb.cmd` im Code-Ordner (`.\vbkb.cmd check`). `vbkb` ohne Befehl listet alle Befehle, auch die
der Zusatzmodule. Bei mehreren Bereichen hängen Sie `--config <datei>` an (bei `vbkb check` nur `<datei>`).
Was eine Einstellung bedeutet und was sich sonst einstellen lässt: Fragen Sie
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

> **Neue Daten kosten Geld.** Vorgänge mit Änderungen in den letzten sieben Tagen füllt die KI im Ruhefenster, bis Budget oder Abo aufgebraucht sind. Nur ruhende Vorgänge, die Archive, haben eigene, engere Grenzen. Für die Vorführdaten genügt ein kostenloses Modell.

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
2 und 20; bei einem kostenlosen Modell tragen Sie beide Male `-1` ein) und die Stunden, in denen die
schwere Arbeit läuft. Das Modell von Hand:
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

Ohne Anforderung füllt die KI Akten nur im Ruhefenster, also nachts von 22 bis 6 Uhr und am Wochenende.
Wollen Sie werktags bei Tag probieren, machen Sie vor `vbkb ai-run --once` alle Tage zu Ruhetagen und
stellen Sie danach mit `'[5,6]'` zurück:

```sh
vbkb set times.rest_days '[0,1,2,3,4,5,6]' --reason "Probe"
```

**5. Dauerbetrieb** wie in Teil 1. Ohne `-Setup` bzw. `--setup` zeigt das Skript nur, was es tun
würde.

## Verwaltung ohne Bildschirm am Scan-Rechner

Hat der Scan-Rechner keinen Bildschirm oder keinen Browser, öffnen Sie die Verwaltung über SSH an Ihrem
eigenen Rechner. Melden Sie sich von dort mit einer Weiterleitung an:

```sh
ssh -L 8765:127.0.0.1:8765 <benutzer>@<scan-rechner>
```

Starten Sie in dieser Sitzung die Verwaltung, unter Windows im Code-Ordner und mit `.\vbkb.cmd` statt
`vbkb`:

```sh
vbkb admin --no-browser --port 8765
```

Der Befehl zeigt eine Adresse. Öffnen Sie sie vollständig im Browser Ihres eigenen Rechners; sie enthält
einen Schlüssel, der nur bis zum Beenden gilt.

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
gesperrt. In der Verwaltung steht beides auf der Seite „Datenquellen“ („Ausgenommene Ordner“ und
„Gesperrte Ordner“).

Beides gilt für das Einlesen und für das Verschicken von Originalen. Wer nach einer gesperrten Datei
fragt, bekommt dieselbe Antwort, als gäbe es sie nicht. Ist ein Ordner unterhalb einer Sperre als eigene
Quelle eingetragen, gilt die Sperre dort nicht; tragen Sie sie bei dieser Quelle noch einmal ein.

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
- **Gedächtnis auf dem Server:** eine eigene Zeile nur für diesen Ordner, ohne `ro` und mit einem eigenen
  Einhängepunkt. Dort braucht der Benutzer Schreibrecht.
- **Rechteprüfung:** Sie braucht das Programm `getcifsacl` (Paket `cifs-utils`).
