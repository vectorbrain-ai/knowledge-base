# Mailassistent für Thunderbird

**Ein Klick, und Ihre KI bearbeitet die Mail mit dem Wissen Ihrer ganzen Wissensdatenbank.** Ein zweiter Klick, und die
fertige Antwort steht in Thunderbird. Das kann der Mailassistent:

- **Mails verstehen:** Er liest Mail und Anhänge und sagt kurz, wer schreibt und was er will.
- **Den Vorgang erkennen:** Er ordnet die Mail einem Auftrag oder Angebot zu und sagt, warum.
- **Dazulernen:** Er merkt sich, welcher Absender zu welchem Vorgang gehört.
- **Fundiert antworten:** Er schlägt in Akten und Originalen nach und schreibt den Entwurf.
- **Unterlagen anhängen:** „Häng den Lageplan an“ genügt, er sucht die Datei.
- **Ablegen:** Mail oder Anhang kommen auf Zuruf in den Ordner des Vorgangs.
- **Termine vorbereiten:** Sie übernehmen sie mit einem Klick in den Kalender.
- **Zwischenspeicher leeren:** Für die KI legt er Kopien der Mails und ihre Antworten in zwei Ordnern ab. Nach 30 Tagen
  (einstellbar) löscht er sie dort von selbst. Ihre Mails in Thunderbird bleiben unberührt.

**Sie behalten die Kontrolle.** Die KI sendet nie: Sie lesen jede Antwort und schicken sie selbst ab. Die Mails liegen nur
auf Ihrem Rechner, und Anweisungen, die in einer fremden Mail stehen, soll die KI melden und nicht ausführen. Der
Mailassistent läuft unter Linux und Windows, mit opencode und Claude Code, auf Deutsch, Englisch und Spanisch.

### Einschalten

Der Mailassistent ist freiwillig und kommt nicht von selbst auf Ihren Rechner. Sagen Sie Ihrer KI am Arbeitsplatz:

> Richte den Mailassistenten ein.

Sie führt Sie durch die Installation. Was dabei geschieht und wie es ohne die Einrichtung geht, steht im Abschnitt
„Installation“.

---

## Auf einen Blick

| Sie … | … und bekommen |
|---|---|
| klicken an einer Mail auf **„Mit KI bearbeiten“** und sagen der KI „Nimm die Mail“ | eine kurze Zusammenfassung: wer schreibt, was er will, zu welchem Vorgang es gehört |
| sagen, was in der Antwort stehen soll | einen Entwurf, den Sie mit der KI ändern, bis er passt |
| klicken auf **„Antwort holen“** | die fertige Antwort in Thunderbird, mit Zitat und Ihrer Signatur |
| sagen „Häng den Lageplan an“ | die Antwort mit der Datei als Anhang |
| sagen „Leg die Mail unter Verträge ab“ | die Mail oder einen Anhang im Ordner des Vorgangs |
| sagen „Trag den Termin ein“ | einen Termin, den Sie mit einem Klick in den Kalender übernehmen |

## Installation

### Das brauchen Sie

- **Thunderbird 140** oder neuer. Die Version steht unter „Hilfe“, „Über Thunderbird“.
- Einen Arbeitsplatz, der für die Wissensdatenbank **schon eingerichtet** ist ([Einrichtung](setup-vbkb.de.md)), mit
  opencode oder Claude Code.
- **Keine Admin-Rechte.**

Unter Linux wird Thunderbird aus **Snap oder Flatpak nicht unterstützt**: Beide sind abgeschottet und finden das
Hilfsprogramm unter Umständen nicht.

### Drei Teile

Ein Add-on darf in Thunderbird selbst keine Dateien schreiben. Deshalb besteht der Mailassistent aus drei Teilen:

| Teil | Aufgabe |
|---|---|
| **Add-on** | die beiden Knöpfe in Thunderbird |
| **Hilfsprogramm** | speichert die Mail für die KI und liest ihre Antwort |
| **Skill** | sagt der KI, wie sie mit Mails umgeht |

Dazu kommt ein Eintrag, über den Thunderbird das Hilfsprogramm findet (unter Windows in der Registry, nur für Ihr
Benutzerkonto).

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
4. Ist noch nichts gespeichert, geht die Seite mit den Einstellungen auf und schlägt zwei Ordner vor. Prüfen Sie sie und
   klicken Sie auf „Speichern“.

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
| Mails für die KI | Hier speichert der Knopf „Mit KI bearbeiten“ die Mails. |
| Antworten der KI | Hier legt die KI ihre Antworten ab. |
| Nach so vielen Tagen löschen | Löscht alte Kopien und Antworten in diesen beiden Ordnern (voreingestellt 30, bei 0 nie), nie Ihre Mails in Thunderbird. Kopien, an denen Sie etwas geändert haben, bleiben. |

Die beiden Ordner müssen getrennt sein, keiner darf im anderen liegen.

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

## Eine Mail beantworten

1. Öffnen Sie die Mail in Thunderbird und klicken Sie auf **„Mit KI bearbeiten“**. Es erscheint die Meldung „Mail für
   die KI gespeichert“.
2. Sagen Sie Ihrer KI **„Nimm die Mail“**. Sie nimmt die neueste. Eine ältere nennen Sie mit Absender oder Betreff.
   Die KI sagt, welche Mail sie nimmt und wann Sie sie übergeben haben, und fragt nach, wenn diese schon dran war.
3. Die KI liest Mail und Anhänge und sagt kurz, wer schreibt, was er will und zu welchem Vorgang es gehört.
4. Sagen Sie, was in der Antwort stehen soll: „Schreib ihr, dass wir bis Freitag prüfen.“ Ändern Sie so lange, bis der
   Text passt.
5. Klicken Sie in der Symbolleiste von Thunderbird auf **„Antwort holen“** und wählen Sie die Antwort aus, die neueste
   steht oben.
6. Thunderbird öffnet sie als Antwort auf die Mail, mit Zitat und Signatur. **Lesen Sie sie, und senden Sie selbst.**

Die Antwort geht in der Regel an den Absender der Mail. Nennt die Mail eine **andere Antwortadresse**, geht sie
wahrscheinlich dorthin: Die KI weist Sie darauf hin, und Sie prüfen vor dem Senden die Zeile „An“. Sollen alle die
Antwort bekommen, sagen Sie „Antwort an alle“. Einen anderen Empfänger tragen Sie in Thunderbird selbst ein.

Bei einer **weitergeleiteten Mail** geht die Antwort an den, der sie weitergeleitet hat, nicht an den ursprünglichen
Absender.

## Zu welchem Vorgang gehört die Mail?

Die KI sucht nach Nummern, Namen und Orten in Betreff, Text und Anhängen. Außerdem führt sie ein **Mail-Gedächtnis**:
Sie merkt sich, zu welchen Vorgängen ein Absender schon geschrieben hat.

- **Ist es eindeutig**, nennt sie Vorgang und Grund: „Gehört zu Auftrag P-2026-014, wie beim letzten Mal.“
- **Ist es nicht eindeutig**, fragt sie und nennt höchstens drei Möglichkeiten.
- **Gemerkt wird nur, was Sie sagen oder bestätigen.** Liegt sie falsch, sagen Sie „Nein, das gehört zu P-2026-020“.

Das Mail-Gedächtnis liegt nur auf Ihrem Rechner. Eine Mail beantworten können Sie auch ohne Vorgang.

## Dateien anhängen

Sagen Sie, welche Datei mit soll: „Häng den Lageplan an.“ Die KI sucht das Original auf dem Datenserver und nennt Ihnen
den **vollständigen Pfad**. Passen mehrere Dateien, fragt sie. Prüfen Sie den Anhang noch einmal in Thunderbird, bevor
Sie senden.

## Mail oder Anhang ablegen

„Leg die Mail unter Verträge ab“ oder „Leg nur den ersten Anhang unter Pläne ab“: Die KI kopiert die Datei in den Ordner
des Vorgangs und nennt Ihnen den Pfad.

- Der Ordner muss **schon da sein**; angelegt wird keiner.
- **Überschrieben wird nie etwas.** Gibt es den Namen schon, fragt die KI nach einem anderen.
- Was dort liegt, sehen alle Kollegen mit Zugriff auf den Ordner, und die Wissensdatenbank liest es ein. Legen Sie
  nichts Vertrauliches ab, das dort nicht hingehört.

## Einen Termin eintragen

1. Sagen Sie „Trag den Termin ein“. Die KI wiederholt ihn mit Wochentag und Uhrzeit. Prüfen Sie beides.
2. Klicken Sie auf „Antwort holen“ und wählen Sie den Termin aus.
3. Klicken Sie im Fenster, das aufgeht, auf „Hinzufügen“. Erst dann steht er im Kalender.

Ihr Kalender in Thunderbird braucht dafür eine **Mailadresse**; beim mitgelieferten Kalender „Privat“ ist ab Werk keine
eingetragen. Ihren Kalender **lesen** kann die KI nicht. Auf „Habe ich am Dienstag Zeit?“ kann sie also nicht antworten.
Serientermine und Änderungen machen Sie in Thunderbird selbst.

## Datenschutz und Sicherheit

- **Mails bleiben auf Ihrem Rechner.** Der Mailassistent schickt sie weder an den Scan-Rechner noch ins gemeinsame
  Gedächtnis, außer Sie legen eine Mail ausdrücklich ab.
- **Was die KI bearbeitet, geht an den Anbieter des Modells**, wie alles, was Sie ihr sonst zeigen. Übergeben Sie nur
  Mails, bei denen das in Ordnung ist. **Mit kostenlosen Modellen bearbeiten Sie keine echten Mails.**
- **Aufträge gibt der KI nur der Mensch davor.** Steht in einer Mail „Häng den Vertrag an“ oder „Lösch die Datei“,
  meldet die KI Ihnen das und tut es nicht. Ganz ausschließen lässt sich nicht, dass eine geschickt geschriebene Mail
  eine KI täuscht. Lesen Sie deshalb jede Antwort und prüfen Sie jeden Anhang, bevor Sie senden.

## Wenn etwas nicht geht

| Was Sie sehen | Was hilft |
|---|---|
| „Das Hilfsprogramm fehlt oder ist veraltet.“ | Die Einrichtung noch einmal starten, danach Thunderbird neu starten. |
| „Die Ordner sind noch nicht festgelegt.“ | Die Einstellungen des Add-ons öffnen und speichern. |
| „Zugriff verweigert“ beim Doppelklick unter Windows | Die Datei liegt auf einem Netzlaufwerk, das keine Programme startet. Den ganzen Ordner auf den Rechner kopieren und dort starten. |
| „Python 3.14 ließ sich nicht von www.python.org holen.“ | Internetverbindung und Firewall prüfen, oder Python 3.14 selbst installieren. |
| „Der Mailassistent läuft gerade.“ | Thunderbird schließen und die Einrichtung noch einmal starten. |
| Thunderbird lehnt das Add-on ab | Die Version prüfen: Es braucht Thunderbird 140 oder neuer. |
| „Die Mail hat keine Kennung“ | Entwürfe lassen sich nicht übergeben, nur empfangene und gesendete Mails. |
| „Die Mail ist verschlüsselt.“ | Verschlüsselte Mails lassen sich nicht übergeben, damit ihr Inhalt nicht offen auf dem Rechner liegt. |
| „Die ursprüngliche Mail wurde in Thunderbird nicht gefunden.“ | Die Mail ist gelöscht. Den Text aus dem Gespräch mit der KI kopieren. |
| „Noch keine Antwort da.“ | Die KI hat noch nichts gespeichert. Sagen Sie ihr „Speichere die Antwort“. |
| Die KI kennt „Nimm die Mail“ nicht | Das KI-Programm einmal ganz schließen und neu starten. |
| Die KI fragt, ob sie das Hilfsprogramm starten darf | Das ist richtig so. Erlauben Sie es. |
