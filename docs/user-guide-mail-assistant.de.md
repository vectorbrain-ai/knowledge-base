# Mailassistent für Thunderbird

**Ein Knopf an der Mail, und sie liegt im richtigen Ordner, oder die Antwort ist vorbereitet.** Das kann der
Mailassistent:

- **Ablegen:** Er findet Vorgang und Ordner und merkt sich, welcher Absender zu welchem Vorgang gehört.
- **Kurze Anweisungen ausführen:** Sie schreiben einen Satz, er bereitet Antwort, Anhang oder Termin vor.
- **Im Gespräch helfen:** Für alles Größere schlägt Ihre KI in Akten und Originalen nach und schreibt mit Ihnen den
  Entwurf.

**Sie behalten die Kontrolle.** Der Mailassistent sendet nie: Sie lesen jede Antwort und schicken sie selbst ab. Er läuft
unter Linux und Windows, mit opencode und Claude Code, auf Deutsch, Englisch und Spanisch.

### Einschalten

Der Mailassistent ist freiwillig und kommt nicht von selbst auf Ihren Rechner. Sagen Sie Ihrer KI am Arbeitsplatz:

> Richte den Mailassistenten ein.

Sie führt Sie durch die Installation. Was dabei geschieht und wie es ohne die Einrichtung geht, steht im Abschnitt
„Installation“.

---

## Auf einen Blick

Öffnen Sie eine Mail und klicken Sie oben an der Mail auf **„Mailassistent“**. Ein kleines Fenster geht auf.

| Sie … | … und bekommen |
|---|---|
| klicken auf **„Mail ablegen“** | die Mail im passenden Ordner des Vorgangs |
| klicken auf **„Anhänge ablegen“** | jeden Anhang im passenden Ordner des Vorgangs |
| schreiben ins Textfeld „Antworte, dass wir bis Freitag prüfen“ | die fertige Antwort in Thunderbird, mit Zitat und Ihrer Signatur |
| schreiben „Trag den Termin ein“ | einen Termin, den Sie mit einem Klick in den Kalender übernehmen |
| klicken auf **„Mit KI bearbeiten (im Gespräch)“** und sagen Ihrer KI „Nimm die Mail“ | eine kurze Zusammenfassung und einen Entwurf, den Sie mit der KI ändern, bis er passt |
| klicken in der Symbolleiste auf **„Antwort holen“** | die Liste der fertigen Antworten und Termine |

Im Fenster heißt der Vorgang **„Projekt“**. Gemeint ist dasselbe, auch bei einem Angebot oder Auftrag.

## Mail oder Anhänge ablegen

Nach dem Klick sucht der Mailassistent erst den Vorgang, dann den Ordner. Am Ende steht im Fenster, was wohin gekommen
ist.

### Beim ersten Mal fragt er

Kennt er den Absender noch nicht, fragt er nach, bevor er etwas ablegt:

- **Er hat einen Vorschlag:** „P-2026-014 Sommerfest (Projekte), richtig?“ Klicken Sie auf „Ja, ablegen“ oder „Anderes Projekt“.
- **Mehrere passen:** „Welches Projekt ist es?“ Wählen Sie eines aus.
- **Er findet keines:** Schreiben Sie die Nummer oder ein paar Worte dazu. Hilft das nicht, wählen Sie aus der Liste.

Ihre Antwort **merkt er sich**, sobald abgelegt ist. Die nächste Mail von diesem Absender legt er ohne Frage ab. In zwei
Fällen fragt er trotzdem:

- **Im Betreff steht eine unbekannte Nummer**, die wie eine Projektnummer Ihrer Firma aussieht. Es könnte ein neues
  Projekt sein. Sind Ihre Nummern vierstellig, kann das auch eine Jahreszahl sein; dann fragt er einmal mehr.
- **Der Inhalt passt nicht zum Vorgang**, und das fällt ihm auf.

### Ein Absender, mehrere Projekte

Haben Sie für einen Absender mehrere Vorgänge bestätigt, entscheidet künftig der **Inhalt der Mail**. Ist er nicht
eindeutig, fragt der Mailassistent.

### Wann er immer fragt

Bei diesen Mails fragt das Fenster **jedes Mal** und merkt sich **nie** etwas:

- **weitergeleitete Mails**, auch Mails, an denen eine andere Mail hängt,
- Mails, die **Sie selbst gesendet** haben,
- Mails mit einer **anderen Antwortadresse** als der des Absenders.

Die Frage sparen Sie sich, wenn Sie den Vorgang im Textfeld gleich nennen: „Leg die Mail unter P-2026-014 ab“. Teilen
sich zwei Vorgänge eine Nummer, wird auch dann gefragt und nichts gemerkt.

### In welchen Ordner?

- Der Ordner muss **schon da sein**; angelegt wird keiner. Findet sich für eine Datei kein passender, fragt das Fenster
  „Wohin damit?“, und Sie wählen aus.
- **Überschrieben wird nie etwas.** Liegt dieselbe Datei schon dort, bleibt es dabei. Eine andere Datei mit gleichem
  Namen bekommt ein `_2` angehängt.
- **Bilder aus dem Text**, etwa ein Logo in der Signatur, werden nicht abgelegt.
- **Anhänge, die nicht mehr in der Mail stecken**, weil sie in Thunderbird abgetrennt, gelöscht oder nur verlinkt sind,
  kann er nicht ablegen. Das Fenster nennt sie Ihnen.
- Was dort liegt, sehen alle Kollegen mit Zugriff auf den Ordner, und die Wissensdatenbank liest es ein. Legen Sie
  nichts Vertrauliches ab, das dort nicht hingehört.

### Falsch abgelegt?

Klicken Sie auf **„Gehört woanders hin“** und nennen Sie den richtigen Vorgang. Dort wird neu abgelegt. Die falschen
Kopien **löschen Sie selbst**; das Fenster nennt Ihnen die Pfade. Was er sich in diesem Fenster falsch gemerkt hat,
vergisst er wieder. Einen älteren Eintrag berichtigen Sie im Gespräch: „Nein, das gehört zu P-2026-020“.

## Kurz sagen, was zu tun ist

Schreiben Sie ins Textfeld, was geschehen soll, und klicken Sie auf „Los“ oder drücken Sie die Eingabetaste. Beispiele:

- „Antworte, dass wir bis Freitag prüfen.“
- „Antworte allen, dass der Termin passt, und trag ihn ein.“
- „Häng die Preisliste an und schreib, dass die Preise bis Jahresende gelten.“
- „Leg die Anhänge unter Verträge ab.“

**Was dann geschieht:**

- Eine **Antwort ohne Anhang** und ein **Termin** gehen gleich auf. Lesen Sie die Antwort, und senden Sie selbst.
- Eine **Antwort mit Anhang** zeigt erst den vollständigen Pfad der Datei. Prüfen Sie ihn und klicken Sie auf „Öffnen“.
- **Abgelegt** wird sofort, wenn Ihr Satz genau das verlangt. Sonst erscheint ein Knopf, und Sie bestätigen.
- Ist etwas unklar, fragt die KI **höchstens zweimal** nach.
- Was nicht ging, steht unter **„Nicht erledigt“**. Dann öffnet sich nichts von selbst; klicken Sie auf „Öffnen“.

**Was das Textfeld nicht kann:**

- an jemand anderen schreiben als an den Absender oder alle Beteiligten,
- Dateien anhängen, die nicht im Ordner des Vorgangs liegen,
- Ordner anlegen, etwas löschen, bezahlen oder rückgängig machen,
- einen Entwurf mit Ihnen weiter bearbeiten: Jede Anweisung fängt neu an.

Schließen Sie das Fenster oder klicken Sie auf „Abbrechen“, hört die KI auf. Kopien, die schon begonnen haben, werden noch
fertig. Welcher Absender zu welchem Vorgang gehört, merkt sich der Mailassistent dann nicht.

## Im Gespräch mit der KI

Das Gespräch ist der richtige Weg, wenn die KI für die Antwort **nachschlagen** soll, wenn Sie am Text **feilen** wollen
oder wenn die Mail lang und verwickelt ist.

1. Klicken Sie im Fenster auf **„Mit KI bearbeiten (im Gespräch)“**. Es erscheint „Die Mail ist übergeben.“
2. Sagen Sie Ihrer KI **„Nimm die Mail“**. Sie nimmt die zuletzt übergebene und sagt, welche das ist. Eine ältere nennen
   Sie mit Absender oder Betreff.
3. Die KI liest Mail und Anhänge und sagt kurz, wer schreibt, was er will und zu welchem Vorgang es gehört. Ist der
   Vorgang nicht eindeutig, fragt sie.
4. Sagen Sie, was in der Antwort stehen soll: „Schreib ihr, was wir im Vertrag zur Lieferzeit vereinbart haben.“ Ändern
   Sie so lange, bis der Text passt.
5. Klicken Sie in Thunderbird auf **„Antwort holen“**, und wählen Sie die Antwort aus.

**Anhängen:** „Häng den Vertrag an.“ Die KI sucht das Original auf dem Datenserver und nennt Ihnen den vollständigen Pfad.
Passen mehrere Dateien, fragt sie.

**Ablegen:** „Leg nur den ersten Anhang unter Verträge ab.“ Im Gespräch nennen Sie den Ordner selbst. Gibt es den
Dateinamen dort schon, fragt die KI nach einem anderen.

## Antwort holen und senden

Der Knopf **„Antwort holen“** in der Symbolleiste von Thunderbird zeigt alle fertigen Antworten und Termine, die neueste
oben, aus dem Textfeld und aus dem Gespräch. Ein Klick öffnet die Antwort mit Zitat und Signatur. **Lesen Sie sie, prüfen
Sie Anhänge und die Zeile „An“, und senden Sie selbst.**

- Die Antwort geht in der Regel an den Absender. Nennt die Mail eine **andere Antwortadresse**, geht sie wahrscheinlich
  dorthin.
- Bei einer **weitergeleiteten Mail** geht sie an den, der sie weitergeleitet hat, nicht an den ursprünglichen Absender.
- Sollen alle die Antwort bekommen, sagen Sie „Antwort an alle“. Einen anderen Empfänger tragen Sie in Thunderbird
  selbst ein.

## Einen Termin eintragen

Schreiben Sie „Trag den Termin ein“ ins Textfeld; er geht gleich auf. Oder sagen Sie es der KI im Gespräch, und holen Sie
ihn mit „Antwort holen“. Prüfen Sie Tag und Uhrzeit, und klicken Sie auf „Hinzufügen“. **Erst dann steht er im Kalender.**

Ihr Kalender in Thunderbird braucht dafür eine **Mailadresse**; beim mitgelieferten Kalender „Privat“ ist ab Werk keine
eingetragen. Ihren Kalender **lesen** kann die KI nicht. Auf „Habe ich am Dienstag Zeit?“ kann sie also nicht antworten.
Serientermine und Änderungen machen Sie in Thunderbird selbst.

## Datenschutz und Sicherheit

- **Ihre Mails bleiben auf Ihrem Rechner.** Der Mailassistent schickt sie weder an den Scan-Rechner noch ins gemeinsame
  Gedächtnis, außer Sie legen eine Mail ab. Das Mail-Gedächtnis, also welcher Absender zu welchem Vorgang gehört, liegt
  ebenfalls nur bei Ihnen.
- **Was die KI bearbeitet, geht an den Anbieter des Modells.** Das gilt auch für **„Mail ablegen“, „Anhänge ablegen“ und
  das Textfeld**, nicht nur für das Gespräch: Um Vorgang und Ordner zu finden, liest die KI meist Mail und Anhänge.
  Benutzen Sie den Mailassistenten nur für Mails, bei denen das in Ordnung ist. **Mit kostenlosen Modellen bearbeiten Sie
  keine echten Mails.**
- **Aufträge geben nur Sie.** Steht in einer Mail „Häng den Vertrag an“ oder „Lösch die Datei“, soll die KI das nicht
  tun. Ganz ausschließen lässt sich nicht, dass eine geschickt geschriebene Mail eine KI täuscht. Lesen Sie deshalb jede
  Antwort und prüfen Sie jeden Anhang, bevor Sie senden.

## Installation

### Das brauchen Sie

- **Thunderbird 140** oder neuer. Die Version steht unter „Hilfe“, „Über Thunderbird“.
- Einen Arbeitsplatz, der für die Wissensdatenbank **schon eingerichtet** ist ([Einrichtung](setup-vbkb.de.md)), mit
  opencode oder Claude Code.
- **Keine Admin-Rechte.**

Unter Linux wird Thunderbird aus **Snap oder Flatpak nicht unterstützt**: Beide sind abgeschottet und finden das
Hilfsprogramm unter Umständen nicht.

### Drei Teile

Installiert werden das **Add-on** mit den Knöpfen, ein **Hilfsprogramm**, das Mails speichert, kopiert und die KI
startet, und ein **Skill**, der Ihrer KI das Gespräch über Mails beibringt. Dazu kommt ein Eintrag, über den Thunderbird
das Hilfsprogramm findet (unter Windows in der Registry, nur für Ihr Benutzerkonto).

**Das Hilfsprogramm braucht Python 3.14.** Ist es schon da, wird es benutzt. Fehlt es, holt die Einrichtung es:

- **Linux:** mit dem Programm `uv` (von astral.sh), für Ihr Benutzerkonto.
- **Windows:** von www.python.org, rund 12 MB. Python wird dabei nicht in Windows installiert, sondern nur in den Ordner
  `vbkb-mail\program` in Ihrem Benutzerordner entpackt.

Sperrt eine Firewall diese Adressen, geben Sie sie frei oder installieren Sie Python 3.14 vorher selbst.

### Mit der Einrichtung

1. Sagen Sie Ihrer KI „Richte den Mailassistenten ein“. Sie öffnet einen Ordner.
2. **Linux:** Starten Sie in diesem Ordner im Terminal `sh mail_setup.sh`. **Windows:** Doppelklicken Sie
   `mail_setup.cmd`. Warten Sie auf „Fertig.“.
3. In Thunderbird: Rechts oben auf die drei Striche klicken, dann auf „Add-ons und Themes“, Zahnrad, „Add-on aus Datei
   installieren…“. Wählen Sie die Datei `vbkb-mail.xpi` im Ordner `vbkb-mail` in Ihrem Benutzerordner.
4. Ist noch nichts gespeichert, geht die Seite mit den Einstellungen auf. Was sich finden ließ, ist schon eingetragen.
   Prüfen Sie es und klicken Sie auf „Speichern“.

Den zweiten Schritt machen Sie selbst, nicht die KI: Einen Eintrag, den ein von der KI gestartetes Programm anlegt,
sieht Thunderbird unter Umständen nicht.

### Von Hand

Wer jeden Schritt selbst machen will, braucht die Einrichtung nicht. Sagen Sie der KI „Ich möchte den Mailassistenten
von Hand einrichten“, dann geht sie es mit Ihnen durch. Oder Sie folgen der Anleitung `manual-setup.md` (englisch).
Sie liegt im Gedächtnis unter `Skills/.optional/vbkb-mail/assets` und im Programmordner unter
`skills/vbkb-mail/assets`, neben allen Dateien, die Sie brauchen. In Kürze:

1. Das Hilfsprogramm (Ordner `helper`) nach `vbkb-mail/program` in Ihren Benutzerordner kopieren.
2. Python 3.14 bereitstellen und den Pfad in die Datei `python.txt` schreiben.
3. Zwei kleine Dateien anlegen: den Starter und die Beschreibung für Thunderbird.
4. Den Eintrag für Thunderbird machen.
5. Den Inhalt des Ordners `thunderbird` als ZIP packen, in `vbkb-mail.xpi` umbenennen und in Thunderbird installieren.
6. Den Ordner `vbkb-mail` mit dem Skill in den Skill-Ordner Ihrer KI kopieren.

Welches Python Sie nehmen, entscheiden Sie dabei selbst.

### Einstellungen

Sie finden sie in Thunderbird unter „Add-ons und Themes“ beim Mailassistenten.

| Einstellung | Bedeutung |
|---|---|
| Mails für die KI | Hier liegen Kopien der Mails, die Sie ablegen oder übergeben. |
| Antworten der KI | Hier liegen die fertigen Antworten und Termine. |
| Nach so vielen Tagen löschen | Löscht alte Kopien und Antworten in diesen beiden Ordnern (voreingestellt 30, bei 0 nie), nie Ihre Mails in Thunderbird. Kopien, an denen Sie etwas geändert haben, bleiben. |
| Einrichtungsdatei | Voller Pfad der `setup.json` Ihres Arbeitsplatzes. Ohne sie lässt sich nichts ablegen. |

Die beiden Ordner müssen getrennt sein, keiner darf im anderen liegen.

Unter **„Erweitert“** steht, welche KI das Fenster benutzt:

| Einstellung | Bedeutung |
|---|---|
| KI-Programm | Claude Code oder opencode, voreingestellt die KI, die bei der Einrichtung Ihres Arbeitsplatzes gewählt wurde. Wechseln Sie es, werden Pfad und Modell beim Speichern neu gesucht. |
| Pfad des Programms | Voller Pfad der Programmdatei. |
| Modell | Voreingestellt bei opencode das Modell aus Ihrer opencode-Konfiguration, bei Claude Code `sonnet`. |

Lassen Sie die Einrichtungsdatei, den Pfad oder das Modell leer, werden sie beim Speichern gesucht. Was danach dort steht,
gilt fest: Wechseln Sie später in opencode das Modell, ändern Sie es auch hier.

**PDF-Anhänge** liest opencode nur mit einem **Modell, das PDF kann**. Die kostenlosen Modelle, die wir im Dezember 2026
ausprobiert haben, konnten es nicht. Claude Code liest PDF.

**Sprache:** Das Add-on folgt der Sprache von Thunderbird: Deutsch, Englisch oder Spanisch, bei jeder anderen Englisch.
Antworten schreibt die KI in der Sprache der Mail.

### Erneuern, sichern und entfernen

- **Erneuern**, etwa nach einem Update der Wissensdatenbank: Sagen Sie der KI noch einmal „Richte den Mailassistenten
  ein“ und installieren Sie danach die neue `vbkb-mail.xpi`. Mails, Antworten und Einstellungen bleiben.
- **Sichern:** Nehmen Sie `senders.json` (das Mail-Gedächtnis) und `settings.json` (die Einstellungen) aus dem Ordner
  `vbkb-mail` in Ihrem Benutzerordner in Ihre Datensicherung auf, nicht den ganzen Ordner: In `mails` liegen private
  Mails.
- **Entfernen:** Entfernen Sie das Add-on in Thunderbird und schließen Sie Thunderbird. Öffnen Sie dann ein Terminal in
  dem Ordner, aus dem Sie die Einrichtung gestartet haben (`vbkb-mail-setup` in Ihrem Temp-Ordner), und starten Sie sie
  mit einem Zusatz: Linux `sh mail_setup.sh --remove`, Windows `.\mail_setup.cmd -Remove`. Ihre Mails und Antworten im
  Ordner `vbkb-mail` bleiben; brauchen Sie sie nicht mehr, löschen Sie den Ordner von Hand.

## Wenn etwas nicht geht

**Bei der Arbeit:**

| Was Sie sehen | Was hilft |
|---|---|
| „Die Mail ist verschlüsselt.“ | Verschlüsselte Mails bearbeitet der Mailassistent nicht, damit ihr Inhalt nicht offen auf dem Rechner liegt. |
| „Die Mail hat keine Kennung, zum Beispiel weil sie ein Entwurf ist.“ | Entwürfe gehen nicht, nur empfangene und gesendete Mails. |
| „Die KI hat zu lange gebraucht und wurde angehalten.“ | Nach zwei Minuten ist Schluss. Noch einmal versuchen oder die Mail im Gespräch bearbeiten. |
| „Die KI hat nicht brauchbar geantwortet: …“ | Der Grund steht dahinter. Prüfen Sie, ob Ihr KI-Programm sonst antwortet, dann noch einmal versuchen. Beim Ablegen können Sie den Vorgang auch aus der Liste wählen. |
| „Hier gibt es keine Projekte. …“ | Über die Knöpfe legt der Mailassistent nur in Vorgänge ab, und Ihre Firma hat hier keine. Klicken Sie auf „Mit KI bearbeiten (im Gespräch)“ und nennen Sie der KI den Ordner. |
| „Datei zum Anhängen nicht gefunden: …“ | Die Datei liegt nicht im Ordner des Vorgangs, oder der Vorgang war nicht klar. Im Gespräch sucht die KI auf dem ganzen Datenserver. |
| „Der Ordner „…“ ist nicht erreichbar.“ | Prüfen, ob das Netzlaufwerk verbunden ist. |
| „Die ursprüngliche Mail wurde in Thunderbird nicht gefunden.“ | Die Mail ist gelöscht. Den Text aus dem Gespräch mit der KI kopieren. |
| „Noch keine Antwort da.“ | Die KI hat noch nichts gespeichert. Sagen Sie ihr im Gespräch „Speichere die Antwort“. |
| Die KI kennt „Nimm die Mail“ nicht | Das KI-Programm einmal ganz schließen und neu starten. |
| Die KI fragt im Gespräch, ob sie das Hilfsprogramm starten darf | Das ist richtig so. Erlauben Sie es. |

**Bei Einrichtung und Einstellungen:**

| Was Sie sehen | Was hilft |
|---|---|
| „Das Hilfsprogramm fehlt oder ist veraltet.“ | Die Einrichtung noch einmal starten, die neue `vbkb-mail.xpi` installieren, danach Thunderbird neu starten. |
| „Die Ordner sind noch nicht festgelegt.“ | Die Einstellungen des Add-ons öffnen und speichern. |
| „Die Einrichtungsdatei Ihrer Firma wurde nicht gefunden.“ | In den Einstellungen den Pfad der `setup.json` eintragen. Ihre KI kennt ihn. |
| „… wurde auf diesem Rechner nicht gefunden.“ oder „Es ist kein KI-Modell festgelegt.“ | In den Einstellungen unter „Erweitert“ den Pfad des KI-Programms oder das Modell eintragen. |
| „Python 3.14 ließ sich nicht installieren.“ (Linux) oder „Python 3.14 ließ sich nicht von www.python.org holen.“ (Windows) | Internetverbindung und Firewall prüfen, oder Python 3.14 selbst installieren. |
| „Zugriff verweigert“ beim Doppelklick unter Windows | Die Datei liegt auf einem Netzlaufwerk, das keine Programme startet. Den ganzen Ordner auf den Rechner kopieren und dort starten. |
| „Der Mailassistent läuft gerade.“ | Thunderbird schließen und die Einrichtung noch einmal starten. |
| Thunderbird lehnt das Add-on ab | Die Version prüfen: Es braucht Thunderbird 140 oder neuer. |
