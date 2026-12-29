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
- den **vollen Text** jedes Dokuments.

So findet Ihre KI ein Dokument auch über ein Wort, das nur im Text steht: „Welche Rechnung der
Stadtwerke war die höchste?“ oder „Wo steht die Kündigungsfrist meines Mietvertrags?“

Bei der Einrichtung bekommt jede Datenquelle einen Satz, wofür sie da ist, und Ihre KI erfährt,
wo jede auf Ihrem Rechner liegt. **Was darin welcher Unterordner ist, sagen Sie Ihrer KI einmal
selbst**, etwa: „Im Ordner Rechnungen liegen alle Eingangsrechnungen, je Jahr ein Unterordner.“
Lassen Sie sie sich das merken. Das Programm weiß es nicht; Ihre KI sucht dann gezielt im
richtigen Ordner.

Liegt etwas in mehreren Fassungen da, sucht Ihre KI in allen freien Ordnern und nennt die gültige.

Eine Akte, eine Übersicht, Notizen, Stichwörter oder eine Liste der Widersprüche gibt es für freie
Ordner nicht.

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
| an einem Vorgang arbeiten | „Öffne Vorgang 1234“ · „Der Vorgang in der Gartenstraße“ | Die KI liest die Akte, sagt Ihnen den Stand und nennt neue Unterlagen, die noch nicht eingelesen oder noch nicht in der Akte sind |
| ein Dokument finden | „Wo ist das Gutachten zu 1234?“ | Die KI nennt Ordner und Dateinamen |
| über alle Vorgänge fragen | „Welche Vorgänge hatten wir mit Firma X?“ | Die KI sucht quer durch alle Akten. Vorgänge ohne Akte findet sie so nicht |
| eine Akte für einen Vorgang, der noch keine hat | „Erzeuge eine Akte für 1234“ · später „Ist sie fertig?“ | Der Vorgang kommt vor allen anderen dran |
| neue Unterlagen gleich in der Akte haben | „Bring 1234 auf Stand“ · später „Ist er fertig?“ | Das Neue wird vor allen anderen gelesen und in die Akte eingearbeitet |
| einen Vorgang sofort oder noch einmal einlesen lassen | „Fordere einen Tiefenscan für 1234 an“ · später „Ist er fertig?“ | Der Scan-Rechner liest ihn vor allen anderen; die KI sieht auf Ihre Frage nach |
| Widersprüche finden | „Suche in 1234 alle Widersprüche“ | Die KI geht den vollen Text des Vorgangs durch und nennt, was nicht zusammenpasst |
| einen Widerspruch klären | „Es gilt der 14. März“ · „Das ist kein Widerspruch“ | Ihre Entscheidung steht in den Notizen, der Widerspruch gilt als geklärt |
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
| `vbkb-navigation` | Vorgänge, Dokumente und Ordner finden, die Akte lesen, neue Unterlagen nennen | Nein, er liest nur. |
| `vbkb-case-notes` | Notizen fürs Team, Berichtigungen der Akte, geklärte Widersprüche | Er schreibt nur in die `_Notes.md` des Vorgangs. |
| `vbkb-findings` | Widersprüche zwischen den Dokumenten eines Vorgangs nennen, suchen, filtern und mit Ihnen klären | Er ergänzt die Liste der Widersprüche des Vorgangs. Ihre Entscheidungen kommen in die `_Notes.md`. |
| `vbkb-deep-scan` | eine Akte oder einen Tiefenscan anfordern, eine Akte auf Stand bringen lassen; auf Ihre Frage nachsehen, ob es fertig ist | Erst nach Ihrem Ja legt er eine Anforderung in den Briefkasten. Liegt schon eine, sagt er Ihnen, dass sie noch wartet. |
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
| **Offene Widersprüche** (mit Anzahl) | Zwei Dokumente sagen Verschiedenes, oder eine Stelle lässt sich zweifach lesen. Da stehen die Werte mit ihren Dokumenten. „siehe auch …“ nennt ein weiteres Dokument dazu. |
| **Fehlt** | Diese Angabe steht in keinem Dokument. |
| **Aus den Notizen übernommen** | Ein Kollege hat die Angabe berichtigt oder nachgetragen. |
| **Nicht übernommen** | Gelesen, aber bei der Prüfung nicht bestätigt. |

Unter den offenen Widersprüchen kann stehen, wie viele **weitere Befunde** festgehalten sind: geklärte,
durch ein späteres Dokument erledigte und solche, die Ihre Firma nicht anzeigen lässt. Ihre KI zeigt sie,
wenn Sie danach fragen. Wie Sie einen Widerspruch klären, steht unter
[Widersprüche klären](#widersprüche-klären).

Darunter folgen die Liste aller Dokumente, die Beteiligten und die Notizen des Teams. Hat die KI ein
Dokument ausgewertet, stehen in seiner Zeile der Liste **Stichwörter**. So findet Ihre KI auch ein
Dokument, dessen Name nichts über den Inhalt verrät.

Welche Abschnitte und Angaben die Projektseite hat, legt Ihre Firma in der Verwaltung am Scan-Rechner
fest, auf der Seite „Akte“.

Zwei Zeilen auf der Projektseite sagen, dass noch etwas fehlt:

- **„Noch nicht aufbereitet …“:** Die KI hat diese Akte noch nicht gefüllt. Bei laufenden Vorgängen kommt
  das von selbst, bei alten oft erst spät oder nur auf Anforderung, siehe
  [Wie aktuell die Akte ist](#wie-aktuell-die-akte-ist).
- **„Nicht ausgewertet: …“:** Die KI ist an den Dokumenten oder Notizen dieser Akte zweimal
  gescheitert und versucht es nicht weiter. Stichwörter und Angaben daraus fehlen. Fordern Sie
  einmal einen Tiefenscan an. Kommt die Zeile danach wieder, sehen Sie am Scan-Rechner nach; der
  KI-Agent dort hilft Ihnen dabei.

Und zum Umgang mit der Akte:

- **Mehrere Treffer:** Passt eine Nummer oder ein Name zu mehreren Vorgängen, soll die KI die
  Liste zeigen und fragen, statt selbst zu wählen.
- **Das Original ist maßgeblich.** Die Akte ist zum Finden und Einordnen da. Beträge stehen dort
  zur Orientierung, mit Verweis auf das Dokument.

---

## Wie aktuell die Akte ist

Kommt etwas Neues dazu, zieht die Wissensdatenbank in zwei Schritten nach: Zuerst **liest** der
Scan-Rechner die Dokumente, danach schreibt die **KI** daraus die Akte.

| Schritt | Was dann bekannt ist | Wann es da ist |
|---|---|---|
| **Lesen** | jedes Dokument mit Name, Ordner und Datum und sein voller Text | meist kurz nachdem es abgelegt ist, bei vielen oder gescannten Dokumenten später; in Vorgängen und Ordnern, an denen länger als eine Woche nichts geändert wurde, manchmal erst am nächsten Morgen |
| **Akte** | die Grundangaben, siehe oben, und Stichwörter zu den Dokumenten | meist am nächsten Morgen; kommt ein wichtiges Dokument dazu, etwa ein Vertrag oder ein Auftrag, wird die Akte genauso über Nacht ergänzt |

Die Akten schreibt die KI nachts und am Wochenende. Ist viel zu tun oder ist die KI ausgelastet,
dauert es länger; zuletzt geänderte Vorgänge kommen zuerst.

**In der ersten Zeit nach der Einrichtung** ist der Abstand groß: Gelesen ist alles nach mehreren
Tagen, bei einem sehr großen Bestand auch später. Die Akten der alten Vorgänge kommen erst nach und nach, bei einem großen Bestand über Monate.
Das merken Sie so:

- **An einem bestimmten Vorgang arbeiten** geht schon ohne Akte. Ihre KI sucht dann im vollen Text.
- **Über alle Vorgänge fragen**, etwa „Welche Vorgänge hatten wir mit Firma X?“, findet nur
  Vorgänge, die schon eine Akte haben.
- **Sie brauchen eine Akte früher?** Sagen Sie „Erzeuge eine Akte für 1234“, dann kommt der Vorgang
  vor allen anderen dran.

Ihre Firma kann einen Stichtag festlegen. Ältere Vorgänge bekommen dann von selbst keine Akte, nur
ihr voller Text ist da. Wird dort nach dem Stichtag eine Datei geändert oder fordern Sie die Akte an,
entsteht auch dort eine. Es zählt das Änderungsdatum der Datei, nicht der Tag, an dem sie abgelegt wurde.

Der Scan-Rechner kann auch so eingestellt sein, dass er zwischendurch **schläft** und zu festen Zeiten
aufwacht (Energiesparmodus). Dann arbeitet er alles ab, sobald er wach ist, auch am Tag. Solange er
schläft, passiert nichts: Neue Dokumente und Anforderungen warten bis zum nächsten Aufwachen.

### Neue Unterlagen beim Öffnen

Ein Kollege hat heute Vormittag Unterlagen in den Ordner des Vorgangs gelegt, und Sie öffnen ihn am
Mittag? Ihre KI vergleicht beim Öffnen den Ordner mit dem Gedächtnis und sagt Ihnen, was fehlt:

| Die KI sagt zum Beispiel | heißt |
|---|---|
| „3 neue Dateien sind noch nicht im Gedächtnis: …“ | Der Scan-Rechner hat sie noch nicht gelesen. Geänderte Dateien nennt die KI genauso. |
| „Unterlagen vom 29.12. sind noch nicht in der Akte.“ | Gelesen sind sie, die Übersicht kennt sie noch nicht. Das sagt die KI nur bei den wichtigen Dokumenten, aus denen die Akte entsteht, etwa Vertrag oder Auftrag. |
| nichts davon | Sie hat nichts Neues gefunden. |

**Sie können sofort damit arbeiten.** Gehören die neuen Unterlagen zu Ihrer Frage, liest die KI sie selbst
und sagt dazu, dass die Übersicht sie noch nicht enthält.

Am Ende fragt sie: **„Soll ich das Projekt jetzt auf Stand bringen lassen?“** Sagen Sie Ja, wenn die Akte
nicht bis zum nächsten Morgen warten kann. Sagen Sie Nein, kommt das Neue trotzdem von selbst hinein.

- **Liegt eine Datei schon länger als zwei Tage da** und fehlt immer noch, hat Ihre Firma sie vielleicht vom
  Einlesen ausgenommen. Die KI sagt das dann dazu.
- **Bei sehr großen Ordnern** oder langsamem Netz hört der Vergleich nach etwa 20 Sekunden auf. Die KI
  sagt Ihnen, dass sie nicht alles ansehen konnte.
- **Claude Code** fragt vielleicht, ob es dafür ein Skript ausführen darf. Das ist in Ordnung: Es liest nur
  Namen und Zeiten der Dateien und ändert nichts.

### Eine Akte anfordern

Öffnen Sie einen Vorgang, der noch keine Akte hat, sagt Ihre KI das und beantwortet Ihre Frage aus dem
vollen Text. Danach fragt sie: **„Soll ich eine Akte für das Projekt erzeugen?“** Sagen Sie Ja, wenn Sie
den Überblick brauchen oder der Vorgang in der Suche über alle Vorgänge auftauchen soll. Sie können auch
selbst darum bitten: „Erzeuge eine Akte für 1234“.

Der Scan-Rechner liest dann, was noch fehlt, und die KI schreibt die Akte, beides vor allen anderen
Vorgängen und auch am Tag. Jede Akte verbraucht KI-Leistung; fordern Sie nur an, was Sie brauchen.

### Tiefenscan anfordern

**Tiefenscan** heißt: diesen Vorgang jetzt lesen, vor allen anderen. Nötig ist das selten, denn der
Scan-Rechner liest jeden neuen oder geänderten Vorgang von selbst ganz ein. Er hilft, wenn

- ein Vorgang oder ein freier Ordner noch nicht gelesen ist und Sie nicht warten wollen,
- eine Datei nicht oder nicht ganz gelesen wurde: Sie wird dann noch einmal versucht,
- Ihre Firma alte Jahrgänge vom Einlesen ausgenommen hat und Sie einen Vorgang daraus brauchen.

Eine Akte entsteht dabei nicht, und eine vorhandene wird dabei nicht ergänzt. Fehlt sie, fordern Sie die Akte an; gelesen wird dann auch.

### Nachfragen, ob es fertig ist

**Fragen Sie Ihre KI**, etwa „Ist die Akte für 1234 fertig?“ oder „Ist der Tiefenscan fertig?“. Von selbst
meldet sich niemand; die KI sieht nach, sobald Sie fragen. Sie antwortet zum Beispiel:

- **Wartet noch:** Der Vorgang ist noch nicht dran oder wird gerade bearbeitet. Mit dem Lesen beginnt der
  Scan-Rechner, sobald er mit dem Vorgang fertig ist, den er gerade liest. Schläft er, beginnt er erst nach
  dem nächsten Aufwachen. Eine Akte kann außerdem warten, bis wieder KI-Leistung frei ist.
- **Fertig:** Beim Tiefenscan ist jedes Dokument gelesen, das der Scan-Rechner lesen kann; bei der Akte
  steht auch die Übersicht.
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
sie in der Übersicht, im Kasten „Aus den Notizen übernommen“, mit Ihrem Namen als Quelle. Kein späterer
Lauf überschreibt sie. Nehmen Sie eine Berichtigung zurück, kommt auch die alte Angabe nicht wieder.

### Widersprüche klären

Im Vertrag steht der 14. März, in der Bestätigung der 21.: Solche Widersprüche sammelt die
Wissensdatenbank für jeden Vorgang in **einer Liste für alle**. Die offenen stehen auf der Projektseite.

- **Bei der Arbeit:** Ihre KI nennt nach der Antwort die offenen Widersprüche, die zum Thema gehören, mit
  beiden Werten und beiden Dokumenten. Was nicht zum Thema gehört, erwähnt sie nicht; es bleibt in der Liste.
- **Alle suchen:** Sagen Sie „Suche in 1234 alle Widersprüche“. Die KI geht den ganzen Vorgang durch und nennt
  alles, was offen ist. Ist es zu viel, sagen Sie „Filtere das nach unserer Regel“.
- **Klären:** Sagen Sie, was gilt („Es gilt der 21. März“) oder dass es keiner ist („Das ist dieselbe Firma,
  nur anders geschrieben“). Die KI schreibt es mit Datum und Ihrem Namen in die Notizen. Danach gilt der
  Widerspruch für alle als geklärt. Auf der Projektseite sehen Sie das nach dem nächsten Lauf.
- **Wieder öffnen:** „Mach den Widerspruch zum Liefertermin wieder auf.“

Neue Widersprüche trägt die KI von selbst in die Liste ein. **Claude Code** fragt Sie dabei um Erlaubnis,
meist zweimal: ob es eine Datei schreiben und ob es ein Skript ausführen darf. Beides ist in Ordnung. Wählen
Sie beim Skript „immer erlauben“, dann fragt es danach in diesem Ordner in der Regel nicht wieder. Nach der
Datei fragt es in jedem neuen Gespräch einmal. Im **Automatikmodus**, den wir für die normale Büroarbeit
empfehlen, trägt es Notizen und Widersprüche meist ohne Rückfrage ein: Sie schalten ihn in der Desktop-App
mit der Modus-Auswahl unter dem Eingabefeld ein, im Terminal mit Umschalt+Tab.

Ein **neueres Dokument** erledigt einen Widerspruch von selbst, aber nur, wenn daraus klar hervorgeht, was
gilt. Sonst bleibt er offen, und das Dokument steht mit „siehe auch …“ dabei.

**Was angezeigt wird,** regeln zwei Filter. Verloren geht dabei nichts, die Liste bleibt vollständig:

- **Der Filter Ihrer Firma** gilt für die Projektseite und damit für alle. Eingestellt wird er in der
  Verwaltung am Scan-Rechner unter „Welche Widersprüche angezeigt werden“. Ihre KI hilft, den Text dafür zu
  schreiben, und zeigt an einem Vorgang, was er bewirkt.
- **Ihr eigener Filter** gilt nur für Sie. Sagen Sie Ihrer KI „Widersprüche zu Lieferscheinen will ich nie
  sehen“. Sie merkt es sich in Ihrem persönlichen Gedächtnis. Die Projektseite ändert sich dadurch nicht.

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

Die Wörter hängen von der eingestellten Sprache ab. Auf Englisch heißt der Abschnitt
`## Changes to the dossier`.

---

## Ohne KI: im Browser nachsehen

Die Wissensdatenbank hat auch Seiten zum Öffnen im Browser. Sie liegen im Gedächtnis im
Ordner `Web`. Die Startseite ist `index.html`.

Von dort kommen Sie durch alle Ordner des Gedächtnisses:

- **Vorgangslisten:** alle Vorgänge als Liste mit Suchfeld, filterbar und nach jeder Spalte
  sortierbar.
- **Freie Ordner:** Die Seite „Allgemein“ führt die gelesenen freien Ordner auf, mit der Zahl der Dokumente
  und dem Zeitpunkt, zu dem der Ordner zuletzt gelesen wurde („Stand“). Darunter steht, welche Dateien
  sich nicht lesen ließen und warum.
- **Öffnen:** Jeder Vorgang und jeder freie Ordner hat eine eigene Seite, bei Vorgängen mit den
  Stichwörtern je Dokument. Von dort führt ein Klick zum Original auf dem Server.
- **Startseite:** Sie zeigt auch, ob der Scan-Rechner läuft und ob es eine Störung gibt. Schläft er
  planmäßig, zählt das nicht als Ausfall.

---

## Gut zu wissen

- **Die Akte folgt dem Ordner.** Benennt jemand einen Ordner um oder verschiebt ihn, geht die Akte
  mit.
- **Aus einem Angebot wird ein Auftrag.** Ist die Suche danach eingeschaltet, erkennt der Scan-Rechner an
  gleichen Dateien, welches Angebot zu einem Auftrag gehört, und verweist in beiden Akten aufeinander. Passen
  mehrere Angebote, steht im Auftrag nur ein Hinweis. Gesucht wird einmal am Tag und nur, wenn alle Laufwerke
  erreichbar waren und sich alle Vorgänge lesen ließen, sonst am nächsten Tag.
- **Nicht alles ist Text.** Pläne und Bilder stehen mit Namen im Verzeichnis. Was darauf zu sehen
  ist, wird nicht gelesen.
- **Massendaten**, also viele gleichartige Dateien wie Tagesberichte, Stundenzettel oder
  Vordrucke, stehen als eine Zeile mit Anzahl und Zeitraum.
- **Dateien in ZIP- und anderen Archiven** werden mit erfasst. Auspacken muss sie niemand.
- **Was nicht in die Wissensdatenbank soll**, kann Ihre Firma ausnehmen. Der Scan-Rechner liest solche Ordner
  nicht. Ihre KI am Arbeitsplatz kann sie auf dem Server trotzdem öffnen, wenn Sie selbst dort Zugriff haben:
  Dafür zählen die Rechte auf dem Server.
- **Alte Jahrgänge** kann Ihre Firma vom Einlesen ausnehmen. Auf Anforderung geht es trotzdem.
- **Die Ablage bleibt unberührt.** Der Scan-Rechner liest nur und ändert nichts auf dem Server.

---

## Wenn etwas nicht klappt

Fragen Sie zuerst Ihre KI, was los ist: „Warum fehlt Vorgang 1234?“ oder „Was heißt dieser
Eintrag?“. Sie schlägt in der Beschreibung des Systems nach und kann selbst nachsehen, was gerade
läuft. Meistens ist die Antwort einfach:

- Der Vorgang ist noch nicht eingelesen.
- Ein Ordner ist bewusst ausgenommen.
- Der Vorgang ist gelesen, hat aber noch keine Akte.
- Eine Anforderung wartet noch.
- Der Scan-Rechner schläft gerade.

Hilft das nicht, sehen Sie am Scan-Rechner nach; der KI-Agent dort hilft Ihnen dabei.

### Im gelesenen Text fehlen Seiten

Ein PDF lässt sich von Hand öffnen, aber Ihre KI sagt, dass Seiten davon nicht gelesen sind. Der Grund steht
im gelesenen Text des Dokuments:

- **„Seiten nicht gelesen, weil die Zeit nicht reichte“:** Das ist der häufigste Fall. Eine gescannte Seite zu
  erkennen hat länger gedauert als erlaubt (voreingestellt eine Minute), etwa weil der Scan-Rechner
  ausgelastet war. Fordern Sie einen Tiefenscan für den Vorgang an, dann werden genau diese Dateien noch
  einmal gelesen. Kommt es öfter vor, stellen Sie am Scan-Rechner das „Zeitlimit je gescannter Seite“ höher
  und fordern danach noch einmal an.
- **„Wegen Fehlern nicht gelesene Seiten“:** Fordern Sie auch hier einen Tiefenscan an. Bleibt es dabei,
  öffnen Sie die Datei von Hand und speichern Sie sie neu.
- **„Nur die ersten … von … gescannten Seiten gelesen“:** Je Datei wird nur eine bestimmte Zahl gescannter Seiten
  gelesen (voreingestellt 30). Ein Tiefenscan ändert daran nichts. Stellen Sie am Scan-Rechner „Seiten je
  Scan“ höher; danach werden nur die abgeschnittenen Dateien neu gelesen.

Bis dahin schlagen Sie die fehlenden Seiten im Original nach, oder bitten Sie Ihre KI darum.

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

Für beide gilt: Unterwegs schicken Sie **einzelne Nachrichten**. Ein Gespräch wie am Arbeitsplatz gibt
es nicht: Jede Nachricht steht für sich. **Nennen Sie deshalb jedes Mal den ganzen Zusammenhang**, vor allem den Vorgang:

- „Wie ist die Telefonnummer der Ansprechpartnerin beim Auftraggeber von Auftrag P-2026-014?“
- „Bring mich auf den neuesten Stand zu Auftrag P-2026-014.“
- „Wer ist bei Auftrag P-2026-014 die Ansprechpartnerin?“ — nicht nur „Und wer ist dort die
  Ansprechpartnerin?“

- **Nur lesen und kurze Aufträge.** Unterwegs liest die KI nur: Notizen schreiben, Dokumente
  erzeugen oder länger an etwas arbeiten geht unterwegs nicht.
- **Eng fragen.** Ist eine Frage zu weit („alle Vorgänge mit …“), kommt ein Hinweis, sie enger zu
  stellen.
- **Vorgänge ohne Akte:** Zu ihnen kann die Antwort dünn ausfallen. Lassen Sie am Arbeitsplatz eine Akte
  erzeugen, wenn Sie unterwegs danach fragen wollen.
- **Schläft der Scan-Rechner,** kommt die Antwort erst nach seinem nächsten Aufwachen.
- **Nichts Privates.** Ihre Nachricht bleibt im Postfach bzw. Chat der Firma und geht an den
  KI-Dienst.

<!-- ZEICHNUNG unterwegs.de -->

---

## Begriffe

| Begriff | Bedeutung |
|---|---|
| **Ablage** | Ihre Ordner auf dem Server, so wie Sie sie kennen. Die Wissensdatenbank liest sie nur und ändert nichts daran. |
| **Akte** | Der Ordner zu einem Vorgang im Gedächtnis: Übersicht, Liste aller Dokumente, Beteiligte, Notizen. Sie entsteht von selbst, bei Vorgängen vor dem Stichtag erst, wenn dort später eine Datei geändert wird oder jemand sie anfordert, und folgt dem Ordner auf dem Server. |
| **Anforderung** | Ein Auftrag an den Scan-Rechner, etwa eine Akte oder ein Tiefenscan. |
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
| **Stichwörter** | Einige Wörter je Dokument, die sagen, worum es darin geht. Die KI schreibt sie, nachdem das Dokument gelesen ist. Nur bei Vorgängen, nicht bei freien Ordnern. |
| **Stichtag** | Ein Datum, das Ihre Firma festlegen kann. Ruhende Vorgänge, deren neueste Datei älter ist, bekommen nicht von selbst eine Akte. Ihr voller Text ist trotzdem da. |
| **Tiefenscan** | Einen Vorgang oder freien Ordner jetzt lesen, vor allen anderen. Läuft nur auf Anforderung. |
| **Übersicht** | Die Grundangaben eines Vorgangs auf der Projektseite. Auch: die Seiten im Browser. |
| **Verzeichnis** | Die Liste aller Dokumente mit Name, Ordner und Datum. |
| **Volltext** | Der gelesene Text jedes Dokuments, Wort für Wort. |
| **Vorgang** | Alles, was Sie mit einer Nummer führen: Auftrag, Angebot, Projekt, Kunde. Je Vorgang gibt es einen Ordner in der Ablage und eine Akte. |
| **Widerspruch** | Zwei Dokumente eines Vorgangs nennen für dieselbe Sache verschiedene Werte, oder eine Stelle lässt sich zweifach lesen. Er bleibt offen, bis jemand sagt, was gilt, oder ein späteres Dokument es klärt. |
