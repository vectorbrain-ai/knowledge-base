<h1 align="center">vbkb — VectorBrain Knowledge Base</h1>

<p align="center">
  <b>Ihr Dateiserver, lesbar für Menschen und KI — ohne eine einzige Datei zu verschieben.</b><br>
  Fragen Sie ihn von überall, per Mail oder Telegram.
</p>

<p align="center">
  <a href="COPYING.LESSER"><img alt="Lizenz: LGPL-3.0" src="https://img.shields.io/badge/license-LGPL--3.0-blue"></a>
  <img alt="Stand: offene Beta 0.9.2.0" src="https://img.shields.io/badge/status-open%20beta%200.9.2.0-orange">
  <a href="https://github.com/vectorbrain-ai/knowledge-base/actions/workflows/tests.yml"><img alt="Tests unter Windows und Ubuntu" src="https://github.com/vectorbrain-ai/knowledge-base/actions/workflows/tests.yml/badge.svg"></a>
</p>

<p align="center">
  <a href="https://www.vectorbrain.de"><b>Website</b></a> ·
  <a href="#dokumentation"><b>Dokumentation</b></a> ·
  <a href="https://github.com/vectorbrain-ai/knowledge-base/discussions"><b>Discussions</b></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>Deutsch</b> · <a href="README.es.md">Español</a></p>

*Übersetzt aus der englischen [README.md](README.md); maßgeblich ist die englische Fassung.*

<p align="center">
  <img src=".github/assets/admin-overview.png" width="900"
       alt="Die Verwaltung im Browser: Der Scan-Rechner läuft ohne Störung, nächstes Wecken, Verbrauch des KI-Kontingents und Arbeit der KI">
</p>

vbkb ist ein Dienst, den Sie auf einem beliebigen Rechner installieren — Ihrem eigenen PC, einem
kleinen Heimserver oder dem Dateiserver einer Firma. Dieser Rechner, der *Scan-Rechner*, liest
Ihre Ordner dort, wo sie liegen, führt je Vorgang eine Akte und schreibt alles als Markdown in
einen eigenen Ordner, das *Gedächtnis*. Ihre KI liest das Gedächtnis, auf demselben Rechner oder an
jedem Arbeitsplatz im Netz. Ihre Dateien bleiben unberührt.

**Zur Einordnung:** vbkb geht in die Richtung SharePoint mit Copilot, nicht in die Richtung
Paperless-ngx. Die KI beantwortet Fragen aus den Unterlagen Ihrer Firma, nur offen und auf Ihrem
eigenen Server.

**Ein Rechner genügt.** Das Netz ist eine Möglichkeit, keine Voraussetzung — siehe
[Zwei Arten der Einrichtung](#zwei-arten-der-einrichtung).

> [!NOTE]
> **Offene Beta, Version 0.9.2.0.** Geprüft unter Windows 11 und Ubuntu LTS mit opencode und Claude Code.
> Einstellungen und Formate im Gedächtnis können sich vor 1.0 noch ändern — lesen Sie vor jedem
> Update die Versionshinweise. Einen Fehler gefunden?
> [Melden Sie ihn](https://github.com/vectorbrain-ai/knowledge-base/issues/new/choose). Fragen und
> Ideen gehören in die [Discussions](https://github.com/vectorbrain-ai/knowledge-base/discussions).

## Für wen es gedacht ist

vbkb ist für Betriebe mit einem **großen Bestand** gebaut: die Arbeit von Jahren in Ordnern, als
Dokumente, die noch kein Text sind — PDFs, Scans, Word, Excel, Mails. Ob eine Person damit
arbeitet oder ein ganzes Büro, spielt keine Rolle; es zählt die Größe des Bestands.

- **Am besten: ein Bestand je Projekt oder Mandant** — Ingenieur- und Planungsbüros, Handwerk,
  Bau, Projekt- und Dienstleistungsbetriebe, Kanzleien und Beratungen. Sie bekommen den Volltext
  jedes Dokuments und dazu eine Akte je Projekt oder Angelegenheit.
- **Passt auch: ein Bestand, auf eigene Art sortiert** — Angebote in einem Ordner, Rechnungen in
  einem anderen, Schriftverkehr in einem dritten. Alles wird gelesen und ist durchsuchbar, nur
  ohne Akten.

Es lohnt sich nicht, wenn Ihre Dateien schon einfacher Text sind oder Sie an einem einzigen langen
Projekt arbeiten: Das kann Ihre KI direkt lesen.

## Ist das nicht dasselbe wie Paperless-ngx?

Nein, es ist für eine andere Aufgabe gebaut. **Paperless-ngx** ist ein Archiv: Sie geben Rechnungen,
Belege und Post hinein, und sie werden dort verschlagwortet und verwaltet. Dafür ist es sehr gut.

**vbkb** verwaltet keine Belege. Es liest die Ordner, in denen eine Firma seit Jahren arbeitet, mit
Verträgen, Plänen, Angeboten und Schriftverkehr, und lässt sie dort, wo sie sind. Zu jedem Vorgang
entsteht eine Akte, und Ihre KI beantwortet daraus die Fragen des Alltags. Das Sekretariat fragt:
Wer ist der Auftraggeber, wer der Ansprechpartner, und wie ist die Telefonnummer? Der Ingenieur
fragt: Wo widersprechen sich Gutachten und Leistungsverzeichnis? Der Chef fragt: Was haben wir
damals vereinbart?

Beides läuft gut nebeneinander: Paperless für die Belege, vbkb für die Projekte.

## Und Microsoft 365 Copilot?

Damit ist vbkb eher vergleichbar: Auch dort beantwortet eine KI Fragen aus den Unterlagen der Firma.
Copilot ist für Daten gemacht, die in der Microsoft-Cloud liegen. **vbkb** erschließt den gewachsenen
Dateiserver dort, wo er steht, ohne Umzug, und legt zu jedem Vorgang von selbst eine Akte an, auf
Wunsch nur für Vorgänge ab einem Stichtag. Für diese Aufgabe kann es Copilot ersetzen. Für
Besprechungen und das Arbeiten in Word tut es das nicht, bei Mails hilft es bisher nur in
Thunderbird, und Rechte je Person kennt es noch nicht.

- **Frei und offen.** Der Quelltext liegt offen, das Programm kostet nichts, auch nicht je
  Mitarbeiter. Bezahlt wird nur die KI, die Sie wählen.
- **Ihre Akten bleiben auf Ihrem Server**, als einfache Textdateien, die auch ohne vbkb lesbar sind.
- **Welche KI damit arbeitet, entscheiden Sie.** An deren Anbieter geht nur, was die KI für ihre
  Arbeit lesen muss. Mit einem lokalen Modell bleibt alles im Haus.

## Was es anders macht

Arbeiten Sie in Ihren Ordnern weiter wie bisher. vbkb führt daneben eine Spiegelung als
Wissensdatenbank — immer aktuell, als Dienst — und Sie greifen mit Ihrer KI, per Mail und per
Telegram darauf zu.

- **Für Sie ändert sich nichts.** Arbeiten Sie in Ihren Ordnern genau wie bisher weiter — gleiche
  Ablage, gleiche Gewohnheiten, keine Übernahme. Öffnen Sie Ihre KI daneben und arbeiten Sie
  sofort mit Ihren Dokumenten.
- **Einmal gelesen, bereit für jede Frage.** Jedes Dokument, auch Scans, wird einmal gelesen und
  als einfacher Text abgelegt, und erst dann wieder gelesen, wenn es sich ändert. Wo Ihre Ordner nach
  Vorgängen geschnitten sind, schreibt die KI danach eine Akte nach der anderen; der Text eines
  Vorgangs ist schon durchsuchbar, lange bevor seine Akte fertig ist. Wie lange das dauert, steht in
  [Die Einführung in drei Phasen](docs/setup-vbkb.de.md#die-einführung-in-drei-phasen). Ihre KI sucht
  in fertigem Text, statt bei jeder Frage wieder PDFs zu öffnen — schneller, günstiger, und sie
  findet, was in einem Scan verborgen bleibt.
- **Alles in einem Paket.** Lesen an Ort und Stelle, eine Akte je Vorgang und Zugriff von
  unterwegs per Mail und Telegram — Originale zurückgeschickt, Dokumente in den richtigen Ordner
  abgelegt — in einem Dienst auf einem Rechner.
- **Ihr Dateisystem ist die Schnittstelle.** Ausgelegt auf lokale Daten, ohne Anbindungen, die
  gepflegt werden müssen. Ein Cloud-Speicher funktioniert, sobald Sie ihn als Ordner einhängen.
  Das ganze System läuft unabhängig von äußeren Diensten — außer Sie nutzen einen KI-Dienst; mit
  einem lokalen Modell bleibt alles im Haus. Mail und Telegram sind freiwillig und verbinden sich
  direkt von Ihrem Rechner aus — mit jedem Mail-Anbieter, ohne Dienst dazwischen, ohne offenen
  Port.

## Was es tut

<p align="center">
  <img src=".github/assets/memories.png" width="900"
       alt="Die Gedächtnisse: Arbeitsplätze lesen das gemeinsame Gedächtnis, der Scan-Rechner liest die Dateien auf dem Server und schreibt das Gedächtnis">
</p>

- **Liest an Ort und Stelle.** Ihre Ordner bleiben, wo und wie sie sind. Kein zweiter Datenbestand,
  keine Übernahme, kein Hochladen — Ihre Ordner bleiben maßgeblich.
- **Läuft überall.** Ein PC, ein Heimserver oder der Dateiserver der Firma, Windows oder Linux.
  Derselbe Dienst für eine Person oder ein ganzes Büro.
- **Ein Test vor dem ersten Einlesen.** Der Strukturtest sieht sich nur die Namen Ihrer Ordner und
  Dateien an und sagt Ihnen, was fehlen oder falsch gelesen würde. Auf Wunsch wiederholt er sich
  regelmäßig.
- **Geschützte Bereiche.** Eine Abteilung wie die Buchhaltung kann ein eigenes Gedächtnis haben, das
  die anderen nicht sehen. Getrennt werden sie durch die Zugriffsrechte Ihres Servers, und die
  Rechteprüfung zeigt, wo jemand ein Gedächtnis öffnen könnte, aber nicht die Originale. Sie meldet,
  sie garantiert nichts. Siehe
  [Geschützten Bereich einrichten](docs/setup-vbkb.de.md#geschützten-bereich-einrichten).
- **Eine Akte je Vorgang.** Eckdaten, Beteiligte, Termine, Beträge, offene Punkte und ein
  Dokumentindex.
- **Zeigt Widersprüche.** Fällt der KI auf, dass Dokumente sich widersprechen, zeigt die
  Vorgangsseite beide Werte und woher sie stammen. Sie sagen Ihrer KI, was gilt, und die Sache ist
  geklärt. In der Verwaltung legen Sie in eigenen Sätzen fest, welche Widersprüche angezeigt werden.
- **Liest fast alles.** PDFs samt Scans (Texterkennung, bis zu 30 gescannte Seiten je Datei, wenn Sie
  die Grenze nicht erhöhen), Word, Excel, alte Office-Dateien, Mails und Archive.
- **Schlichte Dateien, jede KI.** Das Gedächtnis ist Markdown und schlichtes HTML: Startseite,
  Vorgangsseiten, Volltextsuche. Jede KI am Arbeitsplatz kann es lesen, und Sie auch.
- **Bearbeiten Sie Ihre Mails damit.** Freiwillig, für Thunderbird: Ein Klick legt eine Mail oder ihre
  Anhänge im passenden Ordner des Vorgangs ab. Ein Satz wie „Antworte, dass Freitag passt, und trag
  den Termin ein“ bereitet beides vor. Für alles Größere übergeben Sie die Mail Ihrer KI und
  schreiben die Antwort gemeinsam. Sie lesen jede Antwort und schicken sie selbst ab.
- **Fragen von unterwegs.** Zuschaltbare Zusatzmodule: Fragen per Mail oder Telegram, Originale
  zuschicken lassen, ein Dokument mit einem Satz in den richtigen Ordner ablegen.
- **Läuft von selbst, in Ihren Grenzen.** Ein Dienst, der alle paar Minuten nach Änderungen
  sieht, nächtlicher Abgleich, Lebenszeichen und Störmeldung per Mail. Die KI-Runde läuft über den
  KI-Agenten opencode mit dem Modell Ihrer Wahl — eigener API-Schlüssel, lokales oder kostenloses
  Modell — und bleibt in einem Budget je Tag und Monat, das Sie einstellen.
- **Einstellungen im Browser.** `vbkb admin` öffnet die Verwaltung auf dem Scan-Rechner: was er
  gerade tut, jede Einstellung mit einer Erklärung, Passwörter und Schlüssel und Sicherungen der
  Einstellungen, die Sie zurückholen können.
- **Akten, zugeschnitten auf Ihren Betrieb.** Ein Editor in der Verwaltung zeigt als Baum, was in
  einer Akte steht. Beginnen Sie mit einer Vorlage, etwa Kanzlei oder Bauunternehmen auf Deutsch oder
  Ausstatter auf Englisch und Spanisch, und ändern Sie sie. Vor dem Speichern sagt er Ihnen, was das
  für Akten bedeutet, die schon fertig sind.

<p align="center">
  <img src=".github/assets/admin-waking.png" width="900"
       alt="Die Seite Wecken und Schlafen: ein Wochenplan mit dem Ruhefenster, der Archivzeit und jeder Weckzeit">
</p>

<p align="center">
  <img src=".github/assets/questions-from-the-road.png" width="900"
       alt="Fragen von unterwegs: Das Telefon schreibt an das Postfach oder den Telegram-Bot, der Scan-Rechner holt ab, antwortet aus dem Gedächtnis und legt Dokumente ab">
</p>

## Wofür es gebaut ist

**Eine Einheit, ein Sachverhalt.** vbkb setzt einen Dateiserver voraus, dessen Ordner je Projekt,
Auftrag oder Angelegenheit geschnitten sind: Jeder Vorgangsordner gehört zu genau einer Sache,
also hat jede Angabe je Vorgang einen geltenden Wert. Das passt zu Ingenieur- und Planungsbüros,
Handwerk, Projektgeschäft — und zu Kanzleien, deren Akten je Angelegenheit einen Unterordner haben
(die Angelegenheit ist der Vorgang, der Mandant ein Beteiligter).

Es passt **nicht** zu einem Ordner, in dem mehrere laufende Sachen durcheinander liegen, etwa ein
Mandantenordner mit vier Verfahren. Das Programm läuft, aber die Akte wird falsch: ältere gültige
Werte werden verdrängt, und es tauchen Widersprüche auf, die keine sind.

Auch Ordner ohne Vorgangsnummer können gelesen werden (Ordnerseiten, Dokumentindex, Volltext), nur
ohne Akte; das legen Sie bei der Einrichtung fest. Wofür welcher dieser Ordner da
ist, erklären Sie Ihrer KI selbst.

## Zwei Arten der Einrichtung

- **Mit Server:** Die Dateien liegen auf dem Dateiserver, vbkb läuft auf einem eigenen
  Scan-Rechner oder auf dem Dateiserver selbst, und jeder Arbeitsplatz liest das Gedächtnis über
  das Netz.
- **Auf einem Rechner:** Alles auf dem Rechner, an dem Sie arbeiten — die Dateien auf einer
  eigenen Datenplatte, vbkb als Dienst daneben, das Gedächtnis in einem eigenen Ordner, und Ihre
  KI liest es gleich dort. Mit den Zusatzmodulen für Mail oder Telegram erreichen Sie Ihre Daten
  trotzdem von unterwegs.
  [Von Hand einrichten, mit den Vorführdaten](docs/setup-vbkb.de.md#von-hand-einrichten-mit-den-vorführdaten)
  läuft genau so.

Die Regeln sind für beide gleich. Auf einem Rechner gilt: Unter Windows läuft der Dienst nur,
solange Sie angemeldet sind, und Fragen von unterwegs werden nur beantwortet, solange der Rechner
wach ist. Im [Energiesparmodus](docs/setup-vbkb.de.md#dauerbetrieb-energiesparmodus) darf der Rechner
zwischendurch schlafen; vbkb weckt ihn zu festen Zeiten, und eine wartende Frage wird dann
beantwortet.

## Erste Schritte

Ubuntu LTS oder Windows 10/11, `uv`, Tesseract und Poppler; der KI-Agent opencode für die
KI-Runde — oder Claude Code, wenn Sie ein Claude-Abo haben. Alles Schritt für Schritt steht in der
**[Einrichtungsanleitung](docs/setup-vbkb.de.md)**:

- **[Einrichten lassen](docs/setup-vbkb.de.md#einrichten-lassen)** — Ihr KI-Agent geht die
  Einrichtung mit Ihnen durch, auf dem Scan-Rechner und an jedem Arbeitsplatz. Wollen Sie erst
  schauen, lädt er eine erfundene Beispielfirma mit fertigen Akten: Fragen stellen, Einstellungen ausprobieren.
- **[Von Hand einrichten](docs/setup-vbkb.de.md#von-hand-einrichten-mit-den-vorführdaten)** — etwa
  15 Minuten auf einem Rechner, mit erfundenen Vorführdaten.
- **[Dauerbetrieb und Energiesparmodus](docs/setup-vbkb.de.md#dauerbetrieb-energiesparmodus)**,
  **[Aktualisieren](docs/setup-vbkb.de.md#aktualisieren)**,
  **[Befehle für den Alltag](docs/setup-vbkb.de.md#befehle-für-den-alltag)** und
  **[Ordner ausschließen](docs/setup-vbkb.de.md#ordner-ausschließen)**.

## Bekannte Grenzen

- **KI:** Die KI-Runde läuft mit opencode (Vorgabe) oder, mit Claude-Abo, mit Claude Code. Andere
  KI-Agenten können das Gedächtnis lesen; um die Akten zu füllen, brauchen sie einen eigenen
  Anschluss.
- **Kosten:** Das Budget zählt, was opencode nach jedem Lauf meldet; ein einzelner Lauf kann es
  also überschreiten. Ein Modell, das keine Kosten meldet, bremst es nicht, und vbkb setzt dann die
  Arbeit an ruhenden Vorgängen aus, außer beide Grenzen sind abgeschaltet (`-1`). Mit einem
  bezahlten API-Schlüssel stellen Sie zusätzlich beim Anbieter ein Prepaid-Guthaben oder ein
  Monatslimit ein. Kostenlose Modelle schicken Ihre Dokumente an einen fremden Server — nehmen Sie
  sie nur für Probedaten.
- **Systeme:** geprüft unter Ubuntu LTS und Windows 10/11; macOS wird nicht unterstützt.
- **Windows-Dienst:** läuft nur, solange der Benutzer angemeldet ist, der ihn eingerichtet hat.
- **Wecken:** Ob vbkb einen schlafenden Rechner im Energiesparmodus wecken kann, hängt von der
  Hardware und den Energieeinstellungen des Systems ab.
- **Mailassistent:** Thunderbird ab Version 140, nicht aus Snap oder Flatpak. Outlook wird nicht
  unterstützt.
- **Ordneraufbau:** ein Vorgangsordner je Sache (siehe [Wofür es gebaut ist](#wofür-es-gebaut-ist)).
- **Sicherheit:** Der Scan-Rechner liest Dokumente von Fremden, und KI lässt sich von dem, was sie
  liest, in die Irre führen. Betreiben Sie ihn ohne Adminrechte, wie es die
  [Einrichtungsanleitung](docs/setup-vbkb.de.md) beschreibt — und sagen Sie uns, was Sie finden
  ([SECURITY.md](.github/SECURITY.md)).

## Dokumentation

Außer der Einrichtungsanleitung und der Anleitung für Mitarbeiter ist die Doku englisch.

- **[Einrichtungsanleitung](docs/setup-vbkb.de.md)** — Voraussetzungen, Einrichtung mit Ihrem
  KI-Agenten oder von Hand, Dauerbetrieb und Energiesparmodus, Befehle für den Alltag,
  Aktualisieren.
- **[Tinkerer's guide](docs/tinkerers-guide.md)** — alles über die Vorgaben hinaus: zuschaltbare
  Funktionen, Fragen per Mail und Telegram, Originale verschicken, Ablage von unterwegs, die
  Seiten auf einem eigenen Webserver.
- **[Configuration](docs/configuration.md)** — jede Einstellung mit Vorgabe und Erklärung, Kern
  und Zusatzmodule, aus dem Programm erzeugt.
- **[Admin interface](docs/ai/admin-interface.md)** — `vbkb admin`: Übersicht, Einstellungen,
  Passwörter und Sicherungen im Browser; technisch, für eine KI geschrieben.
- **[Adding a language](docs/new-language.md)** — eine neue Sprache ist ein Satz Dateien, kein Code.
- **[Memory interface](docs/memory-interface.md)** — Orte und Formate im Gedächtnis, für eigene
  Überwachung oder Werkzeuge.
- **[Anleitung für Mitarbeiter](docs/user-guide.de.md)** — für den Arbeitsplatz: Vorgangsseiten,
  Notizen, Widersprüche, Anfragen, die KI fragen; Fragen von unterwegs per [Mail](docs/user-guide-mail.de.md)
  und [Telegram](docs/user-guide-telegram.de.md); der
  [Mailassistent für Thunderbird](docs/user-guide-mail-assistant.de.md).
- **Im Gedächtnis** — die Einrichtung legt die Doku dort ab, damit die KI an jedem Arbeitsplatz
  Fragen zu vbkb beantworten kann.

## Gebaut mit Claude Code

Claude (Anthropic) ist Mitautor des Codes. Siehe [AI-DISCLOSURE.md](AI-DISCLOSURE.md) (englisch).

## Lizenz

GNU Lesser General Public License, Version 3 (LGPL-3.0-only) — Open Source. Sie dürfen vbkb frei
nutzen, ändern und einrichten, für sich oder für andere, auch gegen Geld. Wer ein geändertes vbkb
weitergibt, muss seine Änderungen an vbkb unter derselben Lizenz offenlegen. Zusatzmodule, die vbkb
nur über seine Schnittstellen nutzen, dürfen eine eigene Lizenz tragen. Vollständige Texte in
[COPYING.LESSER](COPYING.LESSER) und [COPYING](COPYING) — die LGPL baut auf der GPL auf.

Copyright 2026 Solar Software Teneriffa S.L. ([VectorBrain](https://www.vectorbrain.de)). Der Name VectorBrain ist von der Lizenz
nicht erfasst.

Beiträge sind willkommen — besonders andere Betriebssysteme, andere KIs und weitere Sprachen.
Beiträge werden unter einer Beitragsvereinbarung (CLA) angenommen.
