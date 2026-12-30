# Fragen von unterwegs per Telegram

Was für alle Wege von unterwegs gilt — einzelne Nachrichten, immer den Vorgang nennen, was unterwegs geht und was nicht — steht im Abschnitt „Fragen von unterwegs“ der [allgemeinen Anleitung](user-guide.de.md). Hier steht, was bei Telegram dazukommt — vor allem: Sie können Ihre Frage **sprechen**. Eine Sprachnachricht genügt; der Scan-Rechner wandelt sie selbst in Text um.

### Einschalten

Das Zusatzmodul **„Telegram“** ist mit vbkb schon installiert; Sie müssen es nur einschalten. **Fragen Sie dafür Ihre KI**, etwa „schalte Fragen per Telegram ein“: Sie führt Sie durch, vom Anlegen des Bots bis zur Freischaltung, und richtet dabei die **Spracherkennung** für Sprachnachrichten ein. Genauso für die **Ablage von unterwegs**: „schalte die Ablage von unterwegs ein“. Alles im Einzelnen steht in der englischen Anleitung [setup-telegram.md](setup-telegram.md) im Ordner `docs`.

### Verwaltungsseite

Freigeschaltete Konten, neue Freischaltungen und den Schlüssel des Bots verwalten Sie auf der **Verwaltungsseite** im Browser: Start mit `vbkb_admin.sh` (Linux) oder Doppelklick auf `vbkb_admin.cmd` (Windows). Sie ist nur am Scan-Rechner erreichbar und schließt sich nach 30 Minuten ohne Nutzung (voreingestellt). Alles für Telegram steht dort unter „Unterwegs“ auf der Seite **„Telegram“**; dort schalten Sie das Modul auch ein und aus. Änderungen speichern Sie mit „Prüfen und speichern“, den Schlüssel des Bots einzeln mit „Setzen“. „Verbindung prüfen“ zeigt, ob der Bot antwortet.

---

## Auf einen Blick

Per Telegram erreichen Sie das Gedächtnis von überall, vom Handy aus, über Ihren Bot — auch **mit der Stimme**, ohne zu tippen. Das geht:

| Sie schicken … | … und bekommen |
|---|---|
| eine **Sprachnachricht** mit Ihrer Frage | „Verstanden: …“ mit dem erkannten Text, dann die Antwort |
| eine **Frage** als Text: „Wer ist bei Auftrag P-2026-014 die Ansprechpartnerin?“ | die Antwort im selben Chat, aus Akten, Projektseiten und Notizen |
| die Bitte um eine **Datei**: „Schick mir den Lieferschein von Auftrag P-2026-014.“ | die Datei im Chat; passen mehrere, eine Liste zum Auswählen |
| ein **Dokument oder Foto** mit der Bildunterschrift „Leg das als Vertrag unter Auftrag P-2026-014 ab.“ | die Datei im passenden Ordner auf dem Datenserver; der Scan-Rechner liest sie danach ein wie jede andere |

Ablegen geht nur, wenn zusätzlich das Zusatzmodul **„Ablage von unterwegs“** eingeschaltet ist;
auch dafür fragen Sie Ihre KI. Dabei wird nie ein Ordner angelegt und nie etwas überschrieben.

Antworten bekommt nur, wen Sie **freigeschaltet** haben, einmal und im Einzelchat mit dem Bot. Alle
anderen bekommen nichts, auch keine Fehlermeldung. Geht ein Handy verloren, sperren Sie den Zugang
und nehmen Ablagen zurück (letzter Abschnitt).

## Einmal freischalten lassen

Der Bot antwortet nur Telegram-Konten, die Sie **freigeschaltet** haben, auch Ihrem eigenen. Das geht so:

1. Öffnen Sie vom Handy aus den **Telegram-Bot** und schicken Sie ihm eine **Textnachricht**, etwa das „Start“, das Telegram beim ersten Öffnen anbietet. Ein Bild oder eine Sprachnachricht reicht dafür nicht: Nur Textnachrichten von Unbekannten werden bemerkt.
2. Öffnen Sie die **Verwaltungsseite**, Seite „Telegram“, und drücken Sie „Bei Telegram nachsehen“. Das Konto erscheint unter „Unbekannte Absender“, mit dem **Namen bei Telegram** (der @Benutzername, wenn es einen gibt, sonst Vor- und Nachname) und der **Telegram-Kennung** (einer Zahl).
3. Drücken Sie in der Zeile „Freischalten“. Den Namen können Sie vorher ändern. Ein fehlender @Benutzername ist kein Hindernis; dann erkennen Sie den Eintrag am Namen, wie er bei Telegram steht.
4. Bis dahin **antwortet der Bot nicht** — auch nicht mit einer Fehlermeldung. Das ist Absicht.

Für jede weitere Person, die den Bot nutzen soll, gehen Sie genauso vor. Die Freischaltung gilt für den **Einzelchat** mit dem Bot. Ändert sich ein Telegram-Zugang (neues Konto), muss es neu freigeschaltet werden.

---

## Fragen als Text

Schreiben Sie dem Bot wie in jedem anderen Chat, und zwar eine **vollständige Frage mit Vorgang**:

- „Wie ist die Telefonnummer der Ansprechpartnerin beim Auftraggeber von Auftrag P-2026-014?“
- „Bring mich auf den neuesten Stand zu Auftrag P-2026-014.“

Jede Nachricht steht für sich; der Bot erinnert sich nicht an die vorige.

### Wann kommt die Antwort?

**Nicht sofort.** Das System schaut nur in bestimmten Abständen nach neuen Nachrichten (voreingestellt etwa jede Minute), und die KI braucht dann noch Zeit. Rechnen Sie mit einigen Minuten. Schicken Sie die Frage nicht noch einmal: Sie wird beantwortet, sobald sie dran ist.

**Schläft der Scan-Rechner** (Energiesparmodus), holt er Ihre Nachricht erst nach dem nächsten Wecken ab; so lange dauert auch die Antwort. Telegram hebt Nachrichten für einen Bot höchstens 24 Stunden auf; schläft der Rechner länger oder ist er so lange aus, gehen ältere verloren. Nach dem Abholen bleibt er noch eine Weile wach (voreingestellt 15 Minuten), damit Sie gleich nachfragen können. Wann er geweckt wird, stellen Sie bei der [Einrichtung](setup-vbkb.de.md#weckzeiten) ein.

- **Lange Antworten** kommen in **mehreren Nachrichten**, die der Reihe nach eintreffen (Telegram erlaubt je Nachricht höchstens 4096 Zeichen).
- **Bearbeiten zählt nicht.** Haben Sie sich vertippt und die gesendete Nachricht nachträglich geändert, merkt der Bot das nicht. Schicken Sie die Frage neu.
- **Nur im Einzelchat**, nicht in einer Gruppe. Nachrichten in Gruppen werden überhört. Auch Sticker oder ein geschickter Standort sind keine Fragen.
- **Weitergeleitete Telegram-Nachricht:** Der Bot behandelt sie wie jede andere Nachricht, ohne Sonderregel. Eine weitergeleitete Datei zählt wie eine geschickte Datei (siehe „Dateien ablegen“).

---

## Sprachnachrichten

Sie können dem Bot auch **eine Sprachnachricht** schicken. Der Scan-Rechner wandelt sie selbst in Text um.

- Die Antwort beginnt mit **„Verstanden: …“** und dem erkannten Text. So sehen Sie, was angekommen ist.
- **Falsch verstanden?** Dann passt auch die Antwort nicht. Besonders **Nummern** (Auftrag, Vorgang) im Zweifel **tippen** statt sprechen.
- **Zu lang:** Es gibt eine einstellbare Höchstdauer (voreingestellt 40 Sekunden). Ist Ihre Sprachnachricht länger, wird sie nicht ausgewertet, und der Bot bittet, sich kürzer zu fassen — eine Frage je Nachricht.
- **Nichts verstanden:** Wurde in der Aufnahme nichts erkannt, bittet der Bot, es noch einmal zu sprechen, möglichst ohne Nebengeräusche.
- **Nicht abrufbar:** Lässt sich die Nachricht bei Telegram nicht abholen, bittet der Bot, sie noch einmal zu schicken.
- Gesprochen wird in **einer festen Sprache**, die Sie einstellen; eine automatische Spracherkennung gibt es nicht.

---

## Was Sie als Antwort bekommen können

Neben der eigentlichen Antwort gibt es feste Hinweise:

| Hinweis | Wann |
|---|---|
| Die Sprachnachricht war **zu lang** und wurde nicht ausgewertet | Länger als die eingestellte Höchstdauer |
| Aus der Sprachnachricht war **nichts zu verstehen** | Stille, Rauschen, nichts erkannt |
| Die Nachricht ließ sich **nicht abrufen** | Telegram gibt die Datei nicht heraus; neu schicken |
| Die Frage hat **zu lange gebraucht**; bitte enger stellen, etwa auf einen einzelnen Vorgang | Die KI hat die erlaubte Rechenzeit überschritten (voreingestellt drei Minuten). Es gibt keinen zweiten Versuch von selbst: Frage enger stellen und neu schicken |
| Die Frage **konnte nicht beantwortet werden**, nach einigen Minuten | Die KI war so lange (voreingestellt fünf Minuten) nicht erreichbar, oder ihr Budget oder Kontingent ist aufgebraucht. Die Frage wird nicht nachgeholt: später neu fragen. Ließ sich die Nachricht selbst nicht abholen oder erkennen, kommt der Hinweis erst nach einer Stunde |
| Die Frage **konnte nicht beantwortet werden**, sofort | Die KI ist an dieser Frage selbst gescheitert. Es gibt keinen zweiten Versuch: Frage kürzer oder anders stellen |
| Das **Laufwerk ist gerade nicht verfügbar**, bitte später noch einmal fragen | Der Datenserver war bei der Datei nicht erreichbar |
| „**Nichts abgelegt:** Ein Laufwerk des Datenservers ist gerade nicht erreichbar. Bitte schicken Sie Ihre Nachricht mit den Dateien später noch einmal.“ | Beim Ablegen: Das Laufwerk fehlte einige Minuten lang (voreingestellt fünf) |
| „**Nichts abgelegt:** Die KI konnte Ihre Nachricht nicht bearbeiten. Bitte schicken Sie sie mit den Dateien später noch einmal.“ | Beim Ablegen: Die KI war einige Minuten nicht erreichbar, oder sie ist an Ihrer Nachricht selbst gescheitert |

Die genauen Sätze lassen sich ändern.

---

## Originale schicken lassen

Fragen Sie nach der Datei selbst: „Schick mir den Lieferschein von Auftrag P-2026-014.“ Sie kommt als Anhang im selben Chat, nach dem Antworttext.

- **Ein sicherer Treffer:** Die Datei hängt an, dazu der Hinweis „Anbei: Name vom Datum“ mit Ordner.
- **Mehrere Treffer:** Es kommt eine **nummerierte Liste**, nichts hängt an. Antworten Sie nur mit der **Nummer**, etwa „2“, dann kommt diese Datei. Die Liste gilt eine begrenzte Zeit (voreingestellt **30 Minuten**, einstellbar). Danach fragen Sie neu.
- **Kein Treffer:** Die Antwort sagt, wo gesucht wurde. „Nicht vorhanden“ heißt es auch bei Dateien aus Ordnern, die Sie vom Einlesen ausgeschlossen haben: Sie werden nicht verschickt.
- **Nur ein Teil:** Kommen nicht alle verlangten Dateien, steht unter dem Anhang oder der Liste „Nicht verschickt werden kann:“, je Datei mit Pfad und Grund.
- **Verschicken ausgeschaltet:** Dann kommt nur Text. Verlangen Sie eine Datei, steht unter der Antwort: „Dateien werden auf diesem Weg nicht verschickt.“
- **Grenzen:** Dateien über der erlaubten Größe werden nicht verschickt (voreingestellt 50 MB, mehr nimmt Telegram von Bots ohnehin nicht), und je Tag gehen nur so viele Dateien an eine Kennung, wie eingestellt ist (voreingestellt 20). Ist die Grenze erreicht, sagt die Antwort das und hängt nichts an.

Geschickt wird nur an **Ihren freigeschalteten Chat**, nie an andere.

---

## Dateien ablegen

Nur, wenn das Zusatzmodul **„Ablage von unterwegs“** eingeschaltet ist. Ist es aus, wird ein Anhang überhört, und die Nachricht gilt als gewöhnliche Frage.

Schicken Sie die Datei **als Dokument oder als Foto**, und schreiben Sie **in die Bildunterschrift**, wohin sie gehört: „Leg das als Vertrag unter Auftrag P-2026-014 ab.“ Die Bildunterschrift ist der Text; ohne sie weiß die KI nicht, wohin.

- **Fotos** kommen in der größten Fassung an und heißen `photo_…jpg`. Als **Dokument** geschickt behalten Dateien ihren Namen.
- Die Datei kommt in einen **vorhandenen Ordner** auf dem Datenserver; ein neuer Ordner wird nie angelegt. Ist das Ziel unklar, wird nichts abgelegt.
- **Gibt es den Ordner mehrmals**, etwa auf zwei Laufwerken, schreiben Sie den Ort in die Bildunterschrift dazu: den Namen des Laufwerks, einen übergeordneten Ordner, den nur einer der Orte hat, oder den vollen Pfad. Fehlt der Ort oder ist er nicht eindeutig, wird **nichts abgelegt**, auch nicht auf Verdacht. Die Antwort nennt die Orte; schicken Sie die Datei dann noch einmal, mit dem Ort in der Bildunterschrift.
- Die Antwort nennt je Datei den **vollen Pfad**: **„Abgelegt: …“** — oder **„Nicht abgelegt: Name — Grund“**.
- **Nichts wird überschrieben.** Liegt dort schon eine Datei mit dem Namen, wird nicht abgelegt.

**Gründe für „Nicht abgelegt“**, in einfachen Worten:

| Grund in der Antwort | Heißt |
|---|---|
| Office-Dokument mit Makros | Wird nie angenommen |
| ausführbare Datei | Programme werden nie angenommen |
| Dateiart ist nicht freigegeben / Datei ohne Endung | Diese Dateiart ist nicht zugelassen |
| kein lesbares Office-Dokument | Die Datei sieht nur so aus, ist aber beschädigt oder etwas anderes |
| größer als … MB | Zu groß; die Grenze ist einstellbar (voreingestellt 50 MB) |
| Obergrenze von … Ablagen je Tag erreicht | Heute geht nichts mehr durch (voreingestellt 50 je Tag); morgen wieder |
| die KI hat kein Ziel genannt / kein Ziel gefunden | Das Ziel war unklar oder die Frage zu weit; Bildunterschrift genauer schreiben |
| Ziel gilt nicht / den Ordner gibt es nicht | Der genannte Ordner existiert nicht; angelegt wird keiner |
| den Ordner gibt es mehrmals | In der Antwort stehen die Orte; Datei noch einmal schicken und einen davon in die Bildunterschrift schreiben |
| am Ziel liegt schon eine Datei dieses Namens | Es wird nie überschrieben; Datei umbenennen und neu schicken |
| keine Schreibrechte im Datenserver | Fehler in der Einrichtung; Rechte des Scan-Rechners auf dem Datenserver prüfen |

**ZIP-Dateien** werden abgelegt, aber **nie entpackt**.

Ist Ihre Kennung für die Ablage gesperrt, sagt die Antwort das, und nichts wird abgelegt.

---

## Handy verloren?

Handeln Sie **sofort**. Wie es geht, steht in [setup-telegram.md](setup-telegram.md); Ihr KI-Agent führt Sie durch. Sperren Sie die Kennung für die Ablage von unterwegs und nehmen Sie zurück, was seit einem Zeitpunkt abgelegt wurde: Unveränderte Dateien kommen in einen Quarantäneordner, Dateien, die seitdem bearbeitet wurden, bleiben liegen und werden Ihnen nur gemeldet, damit Sie sie von Hand prüfen. Soll die Kennung den Bot gar nicht mehr nutzen, tragen Sie sie aus der Freigabeliste aus.
