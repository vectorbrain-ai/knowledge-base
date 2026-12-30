# Fragen per Mail

Das Allgemeine steht in der [allgemeinen Anleitung](user-guide.de.md), Abschnitt „Fragen von unterwegs“: Sie schicken
**einzelne Nachrichten**, nennen jedes Mal den **ganzen Zusammenhang**, vor allem den Vorgang, und was unterwegs
geht und was nicht. Hier steht, wie das per Mail im Einzelnen funktioniert.

### Einschalten

Das Zusatzmodul **„Mail“** ist mit vbkb schon installiert; Sie müssen es nur einschalten.
**Fragen Sie dafür Ihre KI**, etwa „schalte Fragen per Mail ein“: Sie führt Sie durch und legt mit
Ihnen die **Fragen-Adresse**, den **Geheimcode** und die Absender fest, die fragen dürfen. Genauso
für die **Ablage von unterwegs**: „schalte die Ablage von unterwegs ein“. Alles im Einzelnen steht
in der englischen Anleitung [setup-mail.md](setup-mail.md) im Ordner `docs`.

### Verwaltungsseite

Absender, Geheimcode und Passwörter verwalten Sie auf der **Verwaltungsseite** im Browser: Start mit
`vbkb_admin.sh` (Linux) oder Doppelklick auf `vbkb_admin.cmd` (Windows). Sie ist nur am Scan-Rechner
erreichbar und schließt sich nach 30 Minuten ohne Nutzung (voreingestellt). Alles für die Mail steht
dort unter „Unterwegs“ auf der Seite **„Mail“**; dort schalten Sie das Modul auch ein und aus. Wer fragen
darf, tragen Sie unter „Berechtigte“ ein und drücken dann „Prüfen und speichern“. Geheimcode und
Passwörter speichern Sie einzeln mit „Setzen“. „Verbindung prüfen“ zeigt, ob die Anmeldung am Postfach
gelingt.

---

## Auf einen Blick

Per Mail erreichen Sie das Gedächtnis von überall, mit jedem Mailprogramm, auch vom Handy. Das geht:

| Sie schicken … | … und bekommen |
|---|---|
| eine **Frage**: „Wer ist bei Auftrag P-2026-014 die Ansprechpartnerin?“ | die Antwort per Mail, aus Akten, Projektseiten und Notizen |
| die Bitte um eine **Datei**: „Schick mir den Lieferschein von Auftrag P-2026-014.“ | die Datei als Anhang; passen mehrere, eine Liste zum Auswählen |
| eine Datei als **Anhang** mit „Leg das als Vertrag unter Auftrag P-2026-014 ab.“ | die Datei im passenden Ordner auf dem Datenserver; der Scan-Rechner liest sie danach ein wie jede andere |
| eine Mail **weitergeleitet** | ihre Anhänge abgelegt — mit „Als Anlage weiterleiten“ auch die Mail selbst |

Ablegen und Weiterleiten gehen nur, wenn zusätzlich das Zusatzmodul **„Ablage von unterwegs“**
eingeschaltet ist; auch dafür fragen Sie Ihre KI. Dabei wird nie ein Ordner angelegt und nie etwas überschrieben.

Antworten bekommt nur, wer auf der Liste der Absender steht und den **Geheimcode** in die Mail
schreibt. Alle anderen bekommen nichts, auch keine Fehlermeldung. Geht ein Handy verloren, sperren
Sie den Zugang und nehmen Ablagen zurück (letzter Abschnitt).

## Eine Frage stellen

1. Schreiben Sie eine **neue Mail** an die Fragen-Adresse, nicht „Antworten“ auf eine ältere Mail.
2. Schicken Sie sie von einer **eingetragenen Adresse**. Groß- und Kleinschreibung der Adresse spielt keine Rolle.
3. Schreiben Sie den **Geheimcode in den Text** der Mail, nicht in den Betreff. Er muss **genau so** dastehen, auch
   in Groß- und Kleinschreibung. Das Handy macht gern den ersten Buchstaben groß, dann zählt er nicht.
4. Stellen Sie die **Frage vollständig**, mit Vorgangsnummer: „Wer ist bei Auftrag P-2026-014 die Ansprechpartnerin?“

Ein Beispiel für den Text:

> IHR-GEHEIMCODE
> Wer ist bei Auftrag P-2026-014 die Ansprechpartnerin?

Die Mail braucht einen **Text**. Eine Mail, die nur aus einem Anhang oder einem Bild besteht, hat keinen Text und
bleibt unbeantwortet.

## Was zurückkommt und wann

Die Antwort kommt **per Mail** an die Absenderadresse, mit dem Betreff „Re: …“ und Ihrem Betreff dahinter. Sie
kommt **nicht sofort**: Der Scan-Rechner schaut etwa jede Minute ins Postfach (voreingestellt), und die KI braucht
Zeit zum Nachsehen. Fragen Sie deshalb nicht noch einmal nach, nur weil nach einer Minute nichts da ist.

**Schläft der Scan-Rechner** (Energiesparmodus), holt er Ihre Mail erst nach dem nächsten Wecken ab; so lange dauert
auch die Antwort. Danach bleibt er noch eine Weile wach (voreingestellt 15 Minuten), damit Sie gleich nachfragen
können. Wann er geweckt wird, stellen Sie bei der [Einrichtung](setup-vbkb.de.md#weckzeiten) ein.

Geben Sie der KI eine Frage auf, die zu viel Zeit braucht, kommt statt der Antwort ein Hinweis (siehe unten).

## Feste Antworten

Manchmal antwortet das System mit einem festen Satz. Die Sätze lassen sich ändern; voreingestellt lauten sie so:

- **Frage zu komplex.** Die KI hat länger als die erlaubte Zeit gebraucht (voreingestellt 3 Minuten):
  „Ihre Frage konnte nicht beantwortet werden — sie hat länger als 3 Minuten gebraucht. Stellen Sie sie bitte
  enger, zum Beispiel auf einen einzelnen Vorgang begrenzt.“ Es gibt keinen zweiten Versuch; stellen Sie die Frage
  enger.
- **Nicht beantwortbar.** „Ihre Frage konnte nicht beantwortet werden.“ Das hat zwei Gründe:
  - **Nach einigen Minuten:** Die KI war so lange (voreingestellt 5 Minuten) nicht erreichbar, oder ihr Budget oder
    Kontingent ist aufgebraucht. Die Frage wird später nicht nachgeholt; stellen Sie sie dann noch einmal.
  - **Sofort:** Die KI ist an dieser Frage selbst gescheitert, etwa weil der Text zu lang ist. Einen zweiten Versuch
    gibt es nicht. Kürzen Sie die Mail, vor allem mitgeschickten Text. In einem Versuch mit Claude ging eine Mail mit
    rund 2 MB Text noch durch, eine mit 3 MB nicht.
- **Datenserver nicht erreichbar.** „Das Laufwerk ist gerade nicht verfügbar, bitte fragen Sie später noch einmal.“
- **Beim Ablegen** lauten die Sätze anders. Schicken Sie Ihre Mail mit den Dateien dann später noch einmal.
  - „Nichts abgelegt: Ein Laufwerk des Datenservers ist gerade nicht erreichbar. Bitte schicken Sie Ihre Nachricht
    mit den Dateien später noch einmal.“ Das Laufwerk fehlte einige Minuten lang (voreingestellt 5).
  - „Nichts abgelegt: Die KI konnte Ihre Nachricht nicht bearbeiten. Bitte schicken Sie sie mit den Dateien später
    noch einmal.“ Die KI war einige Minuten nicht erreichbar, oder sie ist an Ihrer Mail selbst gescheitert.

Hängt dagegen der **Versand** der Antwort (das Mail-System ist nicht erreichbar), versucht das System es
zunächst weiter und gibt nach einer Stunde (voreingestellt) **ohne Meldung** auf.

## Keine Antwort

Wer **nicht auf der Liste** steht oder den **Geheimcode** weglässt oder falsch schreibt, bekommt **nie eine
Antwort und auch keine Fehlermeldung**. Das ist Absicht: Eine Absenderadresse lässt sich fälschen, der Code nicht.
Die Mail wird einfach übergangen. Gehen Sie so vor:

1. Ist der Code im **Text** (nicht im Betreff) und **genau so** geschrieben?
2. Kam die Mail von einer **eingetragenen Adresse**? Jede weitere Adresse muss eigens auf der Liste stehen.
3. Hat die Mail einen **Text**, nicht nur einen Anhang?
4. Sehen Sie im **Spam-Ordner** nach.
5. Hilft das nicht, prüfen Sie die Einrichtung ([setup-mail.md](setup-mail.md)) oder fragen Sie Ihren KI-Agenten.

Auch wenn von der Frage nach dem Abschneiden nichts übrig bleibt (siehe nächster Abschnitt), kommt keine Antwort.

## Alte Mails und Zitate

Das System liest von der Mail nur den **oberen Teil**. Ab der **ersten Zeile**, die wie der Kopf einer zitierten
älteren Mail aussieht, gilt alles Weitere als Zitat und wird abgeschnitten. Als Zitatkopf erkannt werden
(voreingestellt, deutsch und englisch):

- eine Zeile wie „Am … schrieb …:“ oder „On … wrote:“,
- eine Zeile, die mit „-- Ursprüngliche …“ oder „-----Original Message“ anfängt,
- jede Zeile, die mit „>“ beginnt.

Was heißt das für Sie?

- **Schreiben Sie die Frage ganz oben**, über jedem Zitat. Was unter dem Zitatkopf steht, wird nicht gelesen.
- **Der Geheimcode** wird im **ganzen Text** gesucht, auch im zitierten Teil. Aus der Frage selbst entfernt wird er
  aber nur oben. Am sichersten steht er deshalb auch **oben**, bei der Frage.
- **Antworten auf eine ältere Mail** funktionieren also, wenn Frage und Code über dem Zitat stehen. Eine neue Mail
  ist trotzdem der sichere Weg.

## Originale schicken lassen

Fragen Sie nach der Datei selbst, kommt sie als **Anhang** zurück: „Schick mir den Lieferschein von Auftrag P-2026-014.“

- **Ein sicherer Treffer:** Die Datei hängt an. Im Text stehen Name, Datum und Ordner, etwa „Anbei: Lieferschein.pdf
  vom 03.11.2026 — …“. So merken Sie sofort, wenn eine Nummer falsch verstanden wurde.
- **Mehrere Treffer:** Es hängt nichts an. Sie bekommen eine **nummerierte Liste** („Mehrere Dateien passen, darum
  ist keine angehängt. …“, je Zeile Nummer, Name, Datum, Ordner). Antworten Sie **nur mit der Nummer**, etwa „2“.
  Dann kommt diese Datei, ohne dass die KI noch einmal fragt. Die Liste gilt **eine begrenzte Zeit** (voreingestellt
  30 Minuten; die Antwort nennt die Minuten). Der Geheimcode muss auch in der Antwort mit der Nummer stehen. Die
  Nummer muss **ganz am Anfang** Ihres Textes stehen, vor Signatur oder Zitat. Beginnt eine andere Frage in dieser
  Zeit mit einer kleinen Zahl, kann sie für eine Nummer der Liste gehalten werden; stellen Sie solche Fragen als
  ganzen Satz.
- **Kein Treffer:** „Keine passende Datei gefunden, nichts angehängt.“ Dahinter steht, wo gesucht wurde und warum
  ein Pfad nicht gilt (zum Beispiel „nicht vorhanden“). „Nicht vorhanden“ heißt es auch bei Dateien aus Ordnern,
  die Sie vom Einlesen ausgeschlossen haben: Sie werden nicht verschickt.
- **Nur ein Teil:** Kommen nicht alle verlangten Dateien, steht unter dem Anhang oder der Liste „Nicht verschickt
  werden kann:“, je Datei mit Pfad und Grund.
- **Grenzen, die Sie einstellen:** Dateien über der Größengrenze (voreingestellt 20 MB) werden nicht verschickt; die
  Antwort nennt Größe und Grenze. Je Tag und Absender geht nur eine bestimmte Zahl an Dateien hinaus (voreingestellt
  20): „Heute sind schon … Dateien an Sie gegangen; mehr als … je Tag werden nicht verschickt. Nichts angehängt.“
- Das Verschicken von Originalen lässt sich auch ganz ausschalten; dann kommt nur Text. Verlangt jemand eine Datei,
  steht unter der Antwort: „Dateien werden auf diesem Weg nicht verschickt.“

Geschickt wird **nur an die eingetragene Adresse**, die gefragt hat.

## Dateien ablegen

Nur, wenn das Zusatzmodul **„Ablage von unterwegs“** eingeschaltet ist. Ist es aus, werden Anhänge übergangen und
die Mail wird wie eine Frage behandelt.

**So geht es:** Schicken Sie die Datei als **Anhang** einer neuen Mail, mit dem Geheimcode im Text, und sagen Sie
dazu, wohin sie gehört: „Leg das als Vertrag unter Auftrag P-2026-014 ab.“

- Die Datei kommt in einen **vorhandenen Ordner** auf dem Datenserver. Ein neuer Ordner wird **nie angelegt**. Die
  KI sucht den Ordner nach Ihrem Text aus; ist das Ziel nicht sicher, wird nichts abgelegt.
- **Gibt es den Ordner mehrmals**, etwa auf zwei Laufwerken, schreiben Sie den Ort dazu, und zwar in den Text der
  Mail, nicht in den Betreff: den Namen des Laufwerks, einen übergeordneten Ordner, den nur einer der Orte hat, oder
  den vollen Pfad. Fehlt der Ort oder ist er nicht eindeutig, wird **nichts abgelegt**, auch nicht auf Verdacht. Die
  Antwort nennt die Orte; schicken Sie die Datei dann noch einmal, mit dem Ort im Text.
- Die Antwort hat **eine Zeile je Datei**: „Abgelegt: <voller Pfad>“ oder „Nicht abgelegt: <Name> — <Grund>“.
- **Nichts wird überschrieben.** Liegt dort schon eine Datei mit diesem Namen, wird nicht abgelegt.

**Mögliche Gründe für „Nicht abgelegt“** (die Sätze stehen so in der Antwort):

- „Office-Dokument mit Makros, wird nie angenommen“ und „ausführbare Datei, wird nie angenommen“: Das gilt immer,
  auch wenn die Dateiart sonst erlaubt wäre.
- „Dateiart „…“ ist nicht freigegeben“: Diese Dateiart ist nicht zugelassen. Voreingestellt erlaubt sind unter
  anderem PDF, Word, Excel, PowerPoint, Bilder, Pläne (dwg, dxf), ZIP und Mails (eml, msg).
- „Datei ohne Endung, Dateiart unbekannt“ und „kein lesbares Office-Dokument“: Die Datei lässt sich nicht einordnen
  oder ist beschädigt.
- „größer als … MB“: Die Datei ist zu groß (voreingestellt 50 MB).
- „Obergrenze von … Ablagen je Tag erreicht“: Für heute ist Schluss (voreingestellt 50 Ablagen am Tag); versuchen Sie
  es morgen.
- „die KI hat kein Ziel genannt“, „die KI hat in … s kein Ziel gefunden“, „Ziel „…“ gilt nicht: …“, „den Ordner „…“
  gibt es in keinem Laufwerk des Datenservers …; angelegt wird nie einer“: Das Ziel war unklar oder gibt es nicht.
  Nennen Sie in der Mail den Vorgang und die Art der Datei genauer.
- „den Ordner „…“ gibt es mehrmals (…); bitte die Datei noch einmal schicken und in der Nachricht den Ort
  dazuschreiben“: In der Klammer stehen die Orte. Nennen Sie einen davon im Text der Mail.
- „am Ziel liegt schon eine Datei dieses Namens (…); überschrieben wird nie“: Benennen Sie die Datei um.
- „keine Schreibrechte im Datenserver (…)“ und „Ziel nicht zulässig (…)“: Das ist ein Fehler in der Einrichtung;
  prüfen Sie die Rechte des Scan-Rechners auf dem Datenserver.
- „Diese Kennung ist für die Ablage gesperrt; nichts abgelegt.“: Diese Adresse ist für die Ablage gesperrt (siehe
  „Handy verloren“).

**Hinweis:** **ZIP-Dateien** werden abgelegt, aber nie entpackt. Es gibt keine Virenprüfung.

## Weiterleiten

Leiten Sie eine Mail weiter, damit ihre Anhänge oder sie selbst abgelegt werden, gibt es zwei Wege. Sie
unterscheiden sich darin, **was** abgelegt wird.

### Normal weiterleiten

Das System erkennt eine weitergeleitete Mail am **Betreff**: Er beginnt mit „WG:“, „Fwd:“, „FW:“, „Wtr:“ oder
„TR:“ (die Liste lässt sich ändern; Groß und klein egal). Hängt dabei keine Mail als Datei an, gilt:

- Abgelegt werden **höchstens die Anhänge** der weitergeleiteten Mail (jeder wie eine eigene Datei, mit den Regeln
  oben).
- Die **Mail selbst wird nicht abgelegt**. Die Antwort sagt es Ihnen in einer Zeile darunter, auch wenn kein Anhang
  abgelegt wurde: „Die weitergeleitete Mail selbst ist nicht abgelegt. Soll sie in die Akte, leiten Sie sie noch
  einmal mit „Als Anlage weiterleiten“ weiter.“

### Als Anlage weiterleiten

Soll die **Mail selbst** in den Ordner, leiten Sie sie mit **„Als Anlage weiterleiten“** weiter:

- Die Mail kommt als **Datei mit der Endung .eml** an. Trägt der Anhang keinen Namen, heißt die Datei wie der
  **Betreff** der Mail. Hat der Anhang einen anderen Namen ohne „.eml“, wird „.eml“ angehängt.
- Zusätzlich werden **ihre eigenen Anhänge** als einzelne Dateien daneben abgelegt, **eine Ebene tief**: Anhänge
  von Anhängen dieser Mail werden nicht eigens herausgezogen.
- „.eml“ und „.msg“ gehören zu den voreingestellten Dateiarten; sind sie gestrichen, wird die Mail abgelehnt
  („Dateiart … ist nicht freigegeben“).

### Wohin mit der Anweisung und dem Geheimcode?

Schreiben Sie **Anweisung und Geheimcode in Ihren eigenen Text oben**, **über** den weitergeleiteten Teil. Was unter
einer Zitatzeile („-----Original Message-----“, „Am … schrieb …:“, Zeilen mit „>“) steht, wird nicht gelesen.
Beispiel für den Text oben:

> IHR-GEHEIMCODE
> Leg das als Vertrag unter Auftrag P-2026-014 ab.

### Wie leite ich „als Anlage“ weiter?

Die meisten Mailprogramme bieten es im **Menü „Weiterleiten“** an (zum Beispiel als eigener Punkt neben dem
normalen Weiterleiten). Auf dem **Handy** gibt es diesen Punkt oft nicht. Ist er dort nicht zu finden, leiten Sie am
Rechner weiter, oder legen Sie nur die Anhänge ab und lassen die Mail weg.

### Weitergeleitete Mail ohne Anhang

Hat die weitergeleitete Mail **keinen Anhang**, gibt es nichts abzulegen. Das System behandelt sie wie eine
**Frage**: Ihr Text oben wird gelesen, die Antwort ist die einer normalen Frage.

## Handy verloren, Code bekannt geworden

Handeln Sie **sofort**. Wie es geht, steht in [setup-mail.md](setup-mail.md); Ihr KI-Agent führt Sie durch:

- den **Geheimcode ändern**, sodass der alte nicht mehr zählt,
- die Adresse für die **Ablage sperren** und zurücknehmen, was seit einem Zeitpunkt abgelegt wurde: Dateien, die
  noch **unverändert** sind, kommen in eine **Quarantäne**; was inzwischen bearbeitet wurde, bleibt liegen und wird
  Ihnen nur gemeldet, damit Sie es von Hand prüfen.
