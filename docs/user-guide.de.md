# So arbeiten Sie mit vbkb

Für alle, die am Arbeitsplatz mit der Wissensdatenbank arbeiten. Wie man sie einrichtet, steht in
der Einrichtungsanleitung (`setup-vbkb.de.md`).

Die Anleitung spricht von Ihrer **Firma** und den **Kollegen**. Nutzen Sie vbkb allein, etwa zu
Hause, gilt alles genauso: Die Ablage ist dann Ihr eigener Ordner.

**Der wichtigste Rat vorweg: Fragen Sie Ihre KI.** Überfliegen Sie diese Anleitung und lassen Sie
sich alles Weitere erklären, etwa mit „Wie geht das noch?“ oder „Warum fehlt Vorgang 1234?“. Die
Beschreibung des ganzen Systems liegt im Gedächtnis (Ordner `Knowledge-Base-Docs`). Ihre KI
kann darin nachschlagen.

---

<!-- ZEICHNUNG gedaechtnisse.de -->

## Auf einen Blick

Ihre Ablage auf dem Server bleibt, wie sie ist. Der **Scan-Rechner** liest sie laufend mit und
schreibt, was er gelesen hat, ins **Gedächtnis**: einen gemeinsamen Ordner, den alle lesen können.
Der Scan-Rechner kann ein eigener Rechner sein oder Ihr Server selbst. Es kann auch alles auf
einem Rechner laufen, etwa auf Ihrem eigenen: Ablage, Scan-Rechner und Gedächtnis. Das legen Sie
bei der Einrichtung fest. Für die Arbeit damit macht das keinen Unterschied.

Sie arbeiten mit der KI an Ihrem Arbeitsplatz: Sie fragen, die KI sucht im Gedächtnis und findet,
was Sie suchen. Einlesen oder pflegen müssen Sie nichts.

Daneben gibt es an Ihrem Arbeitsplatz zwei Gedächtnisse, die nicht zu vbkb gehören: das **interne
KI-Gedächtnis**, in dem Ihre KI ihre Anweisungen, ihre Erinnerungen und die installierten Skills
ablegt, und Ihr **persönliches Gedächtnis**, etwa ein eigener Notizordner. Beide liegen nur auf
Ihrem Rechner; der Scan-Rechner sieht sie nicht.

---

## Ihre Ordner

Der Scan-Rechner kennt zwei Arten von Ordnern. Welche Ordner welche Art sind, wird bei der
Einrichtung festgelegt.

### Freie Ordner

So sind die meisten Ablagen gebaut: ein Ordner **Rechnungen**, einer **Verträge**, einer
**Versicherungen**, einer **Steuer** — nach Thema sortiert, ohne Nummer. Für jeden freien Ordner
legt der Scan-Rechner im Gedächtnis an:

- eine **Liste aller Dokumente**, nach Unterordnern,
- eine **Seite für den Browser** mit allen Dateien zum Anklicken,
- den **vollen Text** jedes Dokuments; er wird nachts nach und nach eingelesen.

So findet Ihre KI ein Dokument auch über ein Wort, das nur im Text steht: „Welche Rechnung der
Stadtwerke war die höchste?“ oder „Wo steht die Kündigungsfrist meines Mietvertrags?“

Bei der Einrichtung bekommt jede Datenquelle einen Satz, wofür sie da ist, und Ihre KI erfährt,
wo jede auf Ihrem Rechner liegt. **Was darin welcher Unterordner ist, sagen Sie Ihrer KI einmal
selbst**, etwa: „Im Ordner Rechnungen liegen alle Eingangsrechnungen, je Jahr ein Unterordner.“
Lassen Sie sie sich das merken. Das Programm weiß es nicht; Ihre KI sucht dann gezielt im
richtigen Ordner.

Eine Akte, eine Übersicht, Notizen oder Stichwörter gibt es für freie Ordner nicht.

### Vorgänge

Ein **Vorgang** ist alles, was Sie mit einer **Nummer** führen: Auftrag, Angebot, Projekt, Kunde.
Je Vorgang gibt es einen Ordner in der Ablage. Hier tut der Scan-Rechner mehr: Er legt eine
**Akte** an. Sie sagt, worum es geht, wer beteiligt ist, welche Termine und Beträge es gibt, und
sie wird von selbst aktuell gehalten. Dazu kommen Notizen für alle und die Möglichkeit, Angaben zu
berichtigen. Die nächsten Abschnitte beschreiben das.

Viele haben beides: freie Ordner für das Allgemeine und ein paar Vorgänge für Kunden oder Projekte.

## Was Sie zu Ihrer KI sagen

| Ich will … | Ich sage zum Beispiel … | Was passiert |
|---|---|---|
| in einem freien Ordner suchen | „Welche Rechnungen der Stadtwerke habe ich 2026 bekommen?“ | Die KI sucht im Ordner Rechnungen, auch im vollen Text |
| etwas in irgendeinem Dokument finden | „Wo steht die Kündigungsfrist meines Mietvertrags?“ | Die KI sucht quer durch alle Ordner |
| an einem Vorgang arbeiten | „Öffne Vorgang 1234“ · „Der Vorgang in der Gartenstraße“ | Die KI liest die Akte und sagt Ihnen den Stand |
| ein Dokument finden | „Wo ist das Gutachten zu 1234?“ | Die KI nennt Ordner und Dateinamen |
| über alle Vorgänge fragen | „Welche Vorgänge hatten wir mit Firma X?“ | Die KI sucht quer durch alle Akten |
| den vollen Text eines Vorgangs | „Fordere einen Tiefenscan für 1234 an“ · später „Ist er fertig?“ | Der Scan-Rechner liest den Vorgang vollständig ein; die KI sieht auf Ihre Frage nach |
| etwas fürs Team festhalten | „Notier zu 1234: …“ | Eintrag mit Datum und Ihrem Namen, alle Kollegen sehen ihn |
| eine Angabe in der Akte berichtigen | „Bei 1234 steht Auftraggeber X, richtig ist Y“ | Die Übersicht übernimmt es beim nächsten Lauf |
| eine Mail im Gespräch beantworten | „Nimm die Mail“ | Mit dem Mailassistenten für Thunderbird, siehe unten: Die KI liest die Mail, nennt den Vorgang und schreibt mit Ihnen die Antwort |
| wissen, wie etwas geht | „Wie geht das noch?“ · „Warum fehlt Vorgang 1234?“ | Die KI schlägt in der Beschreibung des Systems nach |

Statt „Vorgang“ können Sie das Wort nehmen, das Ihre Firma benutzt, etwa „Angebot 1234“ oder
„Auftrag 1234“. Ganze Sätze gehen genauso.

---

## Skills

Woher weiß Ihre KI, wie die Wissensdatenbank aufgebaut ist? Aus **Skills**: kurzen Anleitungen,
die ihr sagen, wo im Gedächtnis was liegt und was sie dort lesen oder schreiben darf. Aufrufen
müssen Sie sie nicht. Sie sagen, was Sie wollen, wie in der Tabelle oben, und die KI nimmt den
passenden Skill von selbst. Mitgeliefert werden die Skills für opencode und Claude Code.

| Skill | Wofür | Ändert er etwas? |
|---|---|---|
| `vbkb-navigation` | Vorgänge, Dokumente und Ordner finden, die Akte lesen | Nein, er liest nur. |
| `vbkb-case-notes` | Notizen fürs Team, Berichtigungen der Akte | Er schreibt nur in die `_Notes.md` des Vorgangs. |
| `vbkb-deep-scan` | einen Tiefenscan anfordern; auf Ihre Frage nachsehen, ob er fertig ist | Erst nach Ihrem Ja legt er eine Anforderung in den Briefkasten. Liegt schon eine, sagt er Ihnen, dass sie noch wartet. |
| `vbkb-docs` | Fragen zur Wissensdatenbank beantworten; sagen, ob der Scan-Rechner läuft oder eine Störung hat | Nein, er liest nur. |
| `vbkb-mail` | Mails aus Thunderbird bearbeiten; nur da, wenn Sie den Mailassistenten eingerichtet haben | Er schreibt Antworten und Termine in einen Ordner auf Ihrem Rechner. Auf Ihr Wort legt er eine Mail oder einen Anhang im Ordner des Vorgangs ab. Senden kann er nichts. |
| `vbkb-setup` | einen Rechner einrichten, die Einrichtung prüfen oder ändern | Ja: die Einstellungen von vbkb auf diesem Rechner und Einträge in den Einstellungen Ihres KI-Agenten; am Scan-Rechner auch die Skills im Gedächtnis. |

### Woher die Skills kommen

Die Skills liegen im Gedächtnis im Ordner `Skills`. Installieren oder aktualisieren müssen Sie
nichts: Sind dort neue Fassungen veröffentlicht, bekommt sie jeder Arbeitsplatz von selbst.

- **opencode** liest die Skills direkt im Gedächtnis. Ändern Sie sie dort nicht: Es sind dieselben
  Dateien für alle.
- **Claude Code** bekommt eine Kopie. Jedes Mal, wenn Sie eine neue Sitzung beginnen, gleicht Ihr
  Rechner sie ab.
- **Skills Ihrer Firma:** Legt Ihre Firma eigene Skills in den Ordner `Skills` im Gedächtnis,
  bekommt jeder Arbeitsplatz sie genauso.
- **Gleicher Name:** Haben Sie selbst einen Skill mit dem Namen eines mitgelieferten, gilt bei
  opencode der mitgelieferte. Bei Claude Code bleibt Ihrer, und der mitgelieferte wird nicht
  installiert.
- **Ausnahme Mailassistent:** Sein Skill `vbkb-mail` kommt nicht von selbst. Installiert und
  erneuert wird er nur, wenn Sie Ihrer KI sagen: „Richte den Mailassistenten ein“.

Nur bei Claude Code gilt außerdem:

- **Eigene Fassung:** Ändern Sie einen Skill an Ihrem Rechner, oder lässt Ihre KI ihn ändern,
  bleibt Ihre Fassung, wie sie ist. Der Abgleich überschreibt sie nicht. Gibt es eine neuere
  mitgelieferte Fassung, sagt Ihre KI es Ihnen einmal.
- **Zurück zum Standard:** Löschen Sie den Ordner des Skills (in den Papierkorb). Bei der
  nächsten Sitzung kommt die mitgelieferte Fassung wieder. Wo der Ordner liegt, sagt Ihnen Ihre
  KI.
- **Nichts geht verloren:** Ersetzte und nicht mehr mitgelieferte Skills wandern in eine
  Sicherung, gelöscht wird nichts.

---

## Was in der Akte steht

Ganz oben stehen die **Grundangaben** des Vorgangs auf einen Blick: worum es geht, Beteiligte,
Termine, Beträge. Die KI liest dafür jedes Dokument. Danach prüft ein Programm, ob jede Firma,
jeder Termin und jeder Betrag tatsächlich in einem Dokument steht. Ein Datum erfinden kann die KI
dabei nicht.

Was nicht sicher ist, steht sichtbar in eigenen Kästen:

| Kasten | heißt |
|---|---|
| **Fehlt** | Diese Angabe steht in keinem Dokument. |
| **Unsicher** | Die Dokumente sagen Verschiedenes, oder die Angabe ist nicht eindeutig. |
| **Aus den Notizen übernommen** | Ein Kollege hat die Angabe berichtigt oder nachgetragen. |
| **Nicht übernommen** | Gelesen, aber bei der Prüfung nicht bestätigt. |

Darunter folgen die Liste aller Dokumente, die Beteiligten und die Notizen des Teams. Ist ein
Dokument im Volltext gelesen, stehen in seiner Zeile der Liste **Stichwörter**. So findet Ihre
KI auch ein Dokument, dessen Name nichts über den Inhalt verrät.

Zwei Zeilen auf der Projektseite sagen, dass noch etwas fehlt:

- **„Noch nicht aufbereitet …“:** Die KI hat diese Akte noch nicht gefüllt. Das kommt von selbst.
- **„Nicht ausgewertet: …“:** Die KI ist an den Dokumenten oder Notizen dieser Akte zweimal
  gescheitert und versucht es nicht weiter. Stichwörter und Angaben daraus fehlen. Fordern Sie
  einmal einen neuen Tiefenscan an. Kommt die Zeile danach wieder, muss am Scan-Rechner jemand
  nachsehen.

Und zum Umgang mit der Akte:

- **Mehrere Treffer:** Passt eine Nummer oder ein Name zu mehreren Vorgängen, soll die KI die
  Liste zeigen und fragen, statt selbst zu wählen.
- **Das Original ist maßgeblich.** Die Akte ist zum Finden und Einordnen da. Beträge stehen dort
  zur Orientierung, mit Verweis auf das Dokument.

---

## Wie aktuell die Akte ist

Was schon länger in der Ablage liegt, ist erfasst. Kommt etwas Neues dazu, zieht die
Wissensdatenbank in drei Stufen nach:

| Stufe | Was bekannt ist | Wann es da ist |
|---|---|---|
| **Verzeichnis** | jedes Dokument mit Name, Ordner und Datum | meist wenige Minuten, nachdem es abgelegt ist, sonst am nächsten Morgen |
| **Übersicht** | die Grundangaben, siehe oben | bei einem neuen Vorgang meist am nächsten Morgen; kommt ein wichtiges Dokument dazu, etwa ein Vertrag oder ein Auftrag, wird sie genauso über Nacht ergänzt |
| **Volltext** | jedes Dokument Wort für Wort, dazu Stichwörter | nachts nach und nach für alle Vorgänge, die zuletzt geänderten zuerst; auf Anforderung sofort |

Die Übersicht und den Volltext macht der Scan-Rechner nachts und am Wochenende. Ist viel zu tun,
etwa in der ersten Zeit nach der Einrichtung, oder ist die KI ausgelastet, dauert es länger;
zuletzt geänderte Vorgänge kommen zuerst.

Der Scan-Rechner kann auch so eingestellt sein, dass er zwischendurch **schläft** und zu festen Zeiten
aufwacht (Energiesparmodus). Dann arbeitet er alles ab, sobald er wach ist, auch am Tag. Solange er
schläft, passiert nichts: Neue Dokumente und Anforderungen warten bis zum nächsten Aufwachen.

### Tiefenscan anfordern

Für einen schnellen Überblick reichen Verzeichnis und Übersicht. Wollen Sie Inhalte nachschlagen
oder aus dem Vorgang Dokumente erzeugen, sollte die KI **jedes Dokument im Volltext** kennen.
Dann fordern Sie einen Tiefenscan an. Die Anforderung hat Vorrang vor allem, was der Scan-Rechner
sonst tut. Hat Ihre Firma alte Jahrgänge vom Einlesen ausgenommen, lassen sich auch diese Vorgänge
so anfordern.

Die KI stellt die Anforderung, indem sie eine kleine Datei in den Briefkasten im Gedächtnis
legt. Wie das geht, steht in der Beschreibung des Systems.

**Ob er fertig ist, fragen Sie Ihre KI**, etwa „Ist der Tiefenscan für 1234 fertig?“. Von selbst
meldet sich niemand; die KI sieht nach, sobald Sie fragen. Sie antwortet zum Beispiel:

- **Wartet noch:** Der Scan-Rechner ist noch nicht dran oder liest gerade. Meist beginnt er
  innerhalb weniger Minuten. Schläft der Scan-Rechner gerade, beginnt er erst nach dem nächsten
  Aufwachen.
- **Fertig:** Jedes Dokument des Vorgangs ist im Volltext gelesen. Die Stichwörter schreibt die KI
  kurz danach.
- **Hat nicht geklappt:** Die KI sagt Ihnen, warum, soweit der Scan-Rechner es mitteilt, etwa
  weil es die Nummer nicht gibt. Prüfen Sie die Nummer und fordern Sie neu an. Hilft das nicht,
  sehen Sie am Scan-Rechner nach; der KI-Agent dort hilft Ihnen dabei.

---

## Notizen für alle — und Berichtigungen

Zu jedem Vorgang gibt es in der Akte eine Datei `_Notes.md` für das Team. Was dort steht, sehen
alle Kollegen. Der Scan-Rechner liest sie nur und schreibt nie hinein.

### Notizen

Telefonate, Absprachen, lose Termine: alles, was man nicht vergessen will und was die Kollegen
wissen sollten. Zum Beispiel: „Notier zu 1234: Ansprechpartnerin beim Kunden ist ab sofort
Frau Y.“ Die KI schreibt es unter dem Datum des Tages in die Notizen.

**Die Frage dahinter: Brauchen Kollegen das für diesen Vorgang?** Wenn nicht, gehört es nicht in
die Notizen.

### Eine Angabe berichtigen

Steht in der Übersicht etwas Falsches oder fehlt etwas, sagen Sie es einfach: „Bei 1234 steht
Auftraggeber X, richtig ist Y.“ Die Berichtigung kommt in die Notizen, in einen eigenen Abschnitt
mit Datum, Uhrzeit und Ihrem Namen. Nach dem nächsten Lauf der KI, meist am nächsten Morgen, steht
sie in der Übersicht, im Kasten „Aus den Notizen übernommen“, mit Ihrem Namen als Quelle. Kein späterer Lauf überschreibt sie. Nehmen
Sie eine Berichtigung zurück, kommt auch die alte Angabe nicht wieder.

### Von Hand, ohne KI

Sie können `_Notes.md` auch selbst in jedem Texteditor öffnen. So sieht die Datei aus:

```markdown
## 2026-12-17
Kunde hat angerufen, die Lieferung soll in den März.

## Änderungen an der Akte
- 2026-12-17 09:40 mmeier: Ansprechpartner beim Kunden ist jetzt A. Schmidt
<!-- Ende der Änderungen -->
```

- **Notiz:** eine Überschrift mit dem Datum (`## JJJJ-MM-TT`), darunter der Text.
- **Berichtigung:** im Abschnitt `## Änderungen an der Akte` eine Zeile
  `- JJJJ-MM-TT HH:MM <Name>: <Text>`.
- Die Überschriften müssen genau so geschrieben sein. Sonst wird die Berichtigung nicht erkannt.
- Nach der Übernahme heißt die Überschrift `## Änderungen an der Akte — übernommen`.

Die Wörter hängen von der eingestellten Sprache ab. Auf Englisch heißt der Abschnitt
`## Changes to the dossier`.

---

## Ohne KI: im Browser nachsehen

Die Wissensdatenbank hat auch Seiten zum Öffnen im Browser. Sie liegen im Gedächtnis im
Ordner `Web`. Die Startseite ist `index.html`.

Von dort kommen Sie durch alle Ordner des Gedächtnisses:

- **Vorgangslisten:** alle Vorgänge als Liste mit Suchfeld, filterbar und nach jeder Spalte
  sortierbar.
- **Freie Ordner:** Die Seite „Allgemein“ führt alle freien Ordner auf, mit dem Stand des
  Volltexts.
- **Öffnen:** Jeder Vorgang und jeder freie Ordner hat eine eigene Seite, bei Vorgängen mit den
  Stichwörtern je Dokument. Von dort führt ein Klick zum Original auf dem Server.
- **Startseite:** Sie zeigt auch, ob der Scan-Rechner läuft und ob es eine Störung gibt. Schläft er
  planmäßig, zählt das nicht als Ausfall.

---

## Gut zu wissen

- **Die Akte folgt dem Ordner.** Benennt jemand einen Ordner um oder verschiebt ihn, geht die Akte
  mit.
- **Nicht alles ist Text.** Pläne und Bilder stehen mit Namen im Verzeichnis. Was darauf zu sehen
  ist, wird nicht gelesen.
- **Massendaten**, also viele gleichartige Dateien wie Tagesberichte, Stundenzettel oder
  Vordrucke, stehen als eine Zeile mit Anzahl und Zeitraum.
- **Dateien in ZIP- und anderen Archiven** werden mit erfasst. Auspacken muss sie niemand.
- **Was niemand sehen soll**, kann Ihre Firma ausnehmen. Solche Ordner kommen nicht in die
  Wissensdatenbank.
- **Alte Jahrgänge** kann Ihre Firma vom Einlesen ausnehmen. Auf Anforderung geht es trotzdem.
- **Die Ablage bleibt unberührt.** Der Scan-Rechner liest nur und ändert nichts auf dem Server.

---

## Wenn etwas nicht klappt

Fragen Sie zuerst Ihre KI, was los ist: „Warum fehlt Vorgang 1234?“ oder „Was heißt dieser
Eintrag?“. Sie schlägt in der Beschreibung des Systems nach und kann selbst nachsehen, was gerade
läuft. Meistens ist die Antwort einfach:

- Der Vorgang ist noch nicht eingelesen.
- Ein Ordner ist bewusst ausgenommen.
- Eine Anforderung wartet noch.
- Der Scan-Rechner schläft gerade.

Hilft das nicht, sehen Sie am Scan-Rechner nach; der KI-Agent dort hilft Ihnen dabei.

---

## Mails aus Thunderbird

Arbeiten Sie mit Thunderbird, hilft Ihnen der Mailassistent direkt an der Mail:

- **Ablegen:** Ein Klick, und die Mail oder ihre Anhänge liegen im passenden Ordner des Vorgangs.
- **Kurz sagen, was zu tun ist:** „Antworte, dass der Termin passt, und trag ihn ein.“ Antwort und
  Termin gehen fertig auf.
- **Im Gespräch:** Für alles Größere geben Sie die Mail Ihrer KI, und sie schreibt mit Ihnen die
  Antwort.

Sie lesen jede Antwort und senden selbst.

Der **Mailassistent** ist freiwillig. Sagen Sie Ihrer KI „Richte den Mailassistenten ein“, sie führt
Sie durch die Installation. Alles Weitere steht in seiner Anleitung:
[user-guide-mail-assistant.de.md](user-guide-mail-assistant.de.md)

---

## Fragen von unterwegs

Unterwegs können Sie dem Gedächtnis per **Mail** oder per **Telegram** Fragen stellen, sich
**Originale** schicken lassen und **Dateien ablegen**. Das geht nur, wenn das Zusatzmodul für den
Kanal eingeschaltet ist, für das Ablegen zusätzlich die „Ablage von unterwegs“. Wie Sie beides
einschalten und wie es im Einzelnen geht, steht in der Anleitung des Kanals:

- **Per Mail:** [user-guide-mail.de.md](user-guide-mail.de.md)
- **Per Telegram:** [user-guide-telegram.de.md](user-guide-telegram.de.md)

Für beide gilt: Unterwegs schicken Sie **einzelne Nachrichten**. Ein Gespräch wie am Arbeitsplatz gibt es nicht: Jede Nachricht steht für
sich. **Nennen Sie deshalb jedes Mal den ganzen Zusammenhang**, vor allem den Vorgang:

- „Wie ist die Telefonnummer der Ansprechpartnerin beim Auftraggeber von Auftrag P-2026-014?“
- „Bring mich auf den neuesten Stand zu Auftrag P-2026-014.“
- „Wer ist bei Auftrag P-2026-014 die Ansprechpartnerin?“ — nicht nur „Und wer ist dort die
  Ansprechpartnerin?“

- **Nur lesen und kurze Aufträge.** Unterwegs liest die KI nur: Notizen schreiben, Dokumente
  erzeugen oder länger an etwas arbeiten geht unterwegs nicht.
- **Eng fragen.** Ist eine Frage zu weit („alle Vorgänge mit …“), kommt ein Hinweis, sie enger zu
  stellen.
- **Schläft der Scan-Rechner,** kommt die Antwort erst nach seinem nächsten Aufwachen.
- **Nichts Privates.** Ihre Nachricht bleibt im Postfach bzw. Chat der Firma und geht an den
  KI-Dienst.

<!-- ZEICHNUNG unterwegs.de -->

---

## Begriffe

| Begriff | Bedeutung |
|---|---|
| **Ablage** | Ihre Ordner auf dem Server, so wie Sie sie kennen. Die Wissensdatenbank liest sie nur und ändert nichts daran. |
| **Akte** | Der Ordner zu einem Vorgang im Gedächtnis: Übersicht, Liste aller Dokumente, Beteiligte, Notizen. Sie entsteht von selbst und folgt dem Ordner auf dem Server. |
| **Anforderung** | Ein Auftrag an den Scan-Rechner, etwa ein Tiefenscan. |
| **Berichtigung** | Eine Angabe in der Akte, die Sie korrigieren oder nachtragen. Sie steht nach dem nächsten Lauf in der Übersicht, mit Ihrem Namen als Quelle. |
| **Beteiligte** | Firmen und Personen, die in den Dokumenten eines Vorgangs vorkommen, etwa Auftraggeber, Berater, Lieferanten. |
| **Freier Ordner** | Ein Ordner ohne Nummer, nach Thema sortiert, etwa Rechnungen oder Verträge. Er bekommt eine Dokumentliste, eine Seite für den Browser und den vollen Text, aber keine Akte. |
| **Gedächtnis** | Der gemeinsame Ordner mit allen Akten, Notizen und Seiten. Er gehört allen. |
| **Grundangaben** | Was oben in der Akte steht: worum es geht, Beteiligte, Termine, Beträge. |
| **Internes KI-Gedächtnis** | Was Ihre KI an Ihrem Arbeitsplatz selbst ablegt: Anweisungen, Erinnerungen, installierte Skills. Jede KI hat dafür ihren eigenen Ort auf Ihrem Rechner; Ihre KI kann Ihnen sagen, wo. Gehört nicht zu vbkb. |
| **KI-Leistung** | Die KI, die die Dokumente liest, steht nicht unbegrenzt zur Verfügung. Ist sie ausgelastet, wartet eine Anforderung und läuft danach von selbst weiter. |
| **Massendaten** | Viele gleichartige Dateien wie Tagesberichte, Stundenzettel oder Vordrucke. Sie stehen in der Akte als eine Zeile mit Anzahl und Zeitraum. |
| **Notiz** | Ein Eintrag zu einem Vorgang in `_Notes.md`, den alle Kollegen sehen. |
| **Scan-Rechner** | Der Rechner, der Ihre Ablage laufend mitliest und die Akten anlegt und pflegt — ein eigener Rechner oder Ihr Server selbst. Sie arbeiten nie direkt an ihm. |
| **Skill** | Eine kurze Anleitung für Ihre KI, wie sie mit der Wissensdatenbank umgeht. Kommt aus dem Gedächtnis und bleibt von selbst aktuell. |
| **Stichwörter** | Einige Wörter je Dokument, die sagen, worum es darin geht. Die KI schreibt sie, sobald das Dokument im Volltext gelesen ist. Nur bei Vorgängen, nicht bei freien Ordnern. |
| **Tiefenscan** | Ein Vorgang wird vollständig eingelesen, jedes Dokument Wort für Wort. Läuft auf Anforderung, mit Vorrang vor allem anderen. |
| **Übersicht** | Die Grundangaben eines Vorgangs, zweite der drei Stufen. Auch: die Seiten im Browser. |
| **Verzeichnis** | Jedes Dokument mit Name, Ordner und Datum, erste der drei Stufen. |
| **Volltext** | Jedes Dokument Wort für Wort, dritte der drei Stufen; bei Vorgängen dazu Stichwörter. |
| **Vorgang** | Alles, was Sie mit einer Nummer führen: Auftrag, Angebot, Projekt, Kunde. Je Vorgang gibt es einen Ordner in der Ablage und eine Akte. |
