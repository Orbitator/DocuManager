# Testanleitung auf dem Mac · Etappe 1

Dauer etwa 15 Minuten. Die Schritte arbeiten zuerst mit einer Kopie, die echte Datenbank bleibt bis Schritt 5
unberührt.

## 0. Als Programm installieren (ab Version 0.8)

1. ZIP herunterladen und entpacken. Falls Sie mit Ihren bisherigen Daten weiterarbeiten: den Ordner
   `Korrespondenz_Lokal/Daten` aus dem vorigen Download in den neuen Ordner `Korrespondenz_Lokal` kopieren.
2. Im neuen Ordner `Korrespondenz_Lokal` **DocuManager_Installieren.command** doppelklicken.
3. Erwartet: „Fertig.“, der Finder zeigt **DocuManager** unter Programme, auf die Frage „Jetzt starten?“ öffnet
   sich die Anwendung im Browser. Ab jetzt über Launchpad oder Spotlight starten; beenden über **Beenden** unten links.
4. Updates: neue ZIP entpacken, Installationsprogramm erneut doppelklicken. Ihre Daten liegen in `~/DocuManager/Daten`.

## 1. Stand holen

Neuen Ordner anlegen, zum Beispiel `~/Projekte`, dann im Terminal:

```bash
cd ~/Projekte
```

```bash
git clone https://github.com/Orbitator/DocuManager.git
```

```bash
cd DocuManager
```

Solange Etappe 1 noch nicht in `main` übernommen ist, den Arbeitszweig auschecken:

```bash
git checkout claude/sleepy-brown-fydjld
```

## 2. Selbsttest

```bash
python3 -B Korrespondenz_Lokal/app.py --self-test
```

Erwartet: `Selbsttest erfolgreich.`

## 3. Bilderkennung mit Apple Vision

```bash
ocr_test_dir=$(mktemp -d "${TMPDIR:-/tmp}/korrespondenz-ocr.XXXXXX")
```

```bash
swiftc -O -target arm64-apple-macos14.0 -module-cache-path "$ocr_test_dir/cache" Korrespondenz_Lokal/ocr.swift -o "$ocr_test_dir/ocr"
```

```bash
python3 -B Korrespondenz_Lokal/app.py --self-test --test-image Testdaten/OCR_Stellungnahme.png --ocr-binary "$ocr_test_dir/ocr"
```

Erwartet: `Selbsttest erfolgreich einschließlich echter Bilderkennung.`
Falls der Pixelpuffer-Fehler erneut auftritt, bitte die komplette Ausgabe kopieren.

## 4. Anwendung mit leerem Datenbestand

```bash
cd Korrespondenz_Lokal
```

```bash
python3 -B app.py --open
```

Im Browser:

1. **Vorgänge** öffnen, „+ Neuer Vorgang“ anlegen.
2. `Testdaten/PDF_Stellungnahme.pdf` und `Testdaten/OCR_Stellungnahme.png` gemeinsam importieren.
   Erwartet: Beide Karten erscheinen sofort mit „⏳ Wartet auf Texterkennung“. Wenige Sekunden später zeigen
   sie den Titel „Stellungnahme zum Frontschaden“ und die Titelquelle mit Seite 1.
3. Während die Erkennung läuft, einen zweiten Vorgang anlegen. Die Anwendung muss sofort reagieren.
4. Bei einem Dokument „Titel bearbeiten“, dann „Text erneut erkennen“. Der eigene Titel muss bleiben.
5. „Dokument scannen“, falls ein Scanner angeschlossen ist.
6. Im Terminal mit Ctrl+C beenden. Das Protokoll liegt in `Daten/Logs/korrespondenz.log`.

## 5. Bestehende Datenbank übernehmen

Erst wenn Schritt 2 bis 4 funktionieren. Die bisherige Anwendung vorher beenden.

1. Im bisherigen Projektordner den Ordner `Korrespondenz_Lokal/Daten` komplett kopieren, zum Beispiel auf den
   Schreibtisch. Das ist die Sicherung.
2. Den Inhalt von `Daten` (Datenbank, `Uploads`, `Chat_Originale`) in `DocuManager/Korrespondenz_Lokal/Daten/`
   kopieren. Den Ordner `Laufzeit` nicht mitkopieren, die Helfer werden neu gebaut.
3. Anwendung starten. Beim ersten Start legt sie zusätzlich automatisch eine Sicherung in `Daten/Sicherungen/` an
   und aktualisiert das Schema auf die aktuelle Version.
4. Prüfen: Vorgänge, Chat-Notizen und Archivliste sind vollständig.

## 6. Neue Oberfläche (Etappe 3)

1. Unter **Einstellungen** bei „Eigene Angaben“ Ihren Namen und Ihre Anschrift eintragen und speichern.
2. Unter **Dokument importieren** zwei echte Schreiben auswählen. Sie erscheinen als Kacheln im **Posteingang**.
3. Eine Kachel anklicken. Rechts daneben stehen Titel, Datum und Absender. Prüfen, ob der Absender stimmt.
4. Einen Vorgang wählen oder „+ Neuer Vorgang …“ und **Zuordnen**. Die Akte öffnet sich mit dem Eingang
   in der Chronik und dem Original rechts.
5. **Archiv** öffnen und zwischen den Gruppierungen wechseln.

## 7. Apple Mail

1. In Mail zwei E-Mails mit der Markierung „Nachverfolgung“ (gelb) versehen, eine davon mit PDF-Anlage.
2. In der Anwendung im **Posteingang** auf **„Aus Mail holen“** klicken.
3. Beim ersten Mal fragt macOS, ob Terminal bzw. Python „Mail“ steuern darf: **OK**.
   Falls die Frage nicht kommt oder abgelehnt wurde: Systemeinstellungen → Datenschutz & Sicherheit → Automation.
4. Erwartet: Die E-Mails erscheinen als Kacheln mit Betreff als Titel, Absender und Datum. Die PDF-Anlage
   erscheint als eigene Kachel. Ein zweiter Klick auf „Aus Mail holen“ holt nichts doppelt.
5. Unter **Einstellungen → Apple Mail** steht „Letzter Abruf: Datum, Uhrzeit (n neu)“.

## 8. Briefe, Fundstellen, Abschluss, Sicherung

1. Eine Akte öffnen, in der Chronik **Brief** klicken. Vorlage „Stellungnahme“ wählen. Rechts erscheint die
   Vorschau mit Ihrem Absender und der Anrede. **Entwurf anlegen**. Erwartet: Status „Schreiben verfassen“,
   der Brief erscheint als Entwurf. **Drucken oder PDF** öffnet ihn druckfertig.
2. Einen Eingang wählen, in der Vorschau auf **Text & Fundstellen** umschalten. Ein Datum mit der Maus markieren,
   im kleinen Menü **Als Frist**. Erwartet: Frist mit Fundstelle (Zitat, Seite).
3. Status des Vorgangs auf **Erledigt** setzen. Erwartet: Hinweis auf offene Frist und Entwurf.
   **Abbrechen** lässt den Status unverändert. Nach **Trotzdem abschließen** springt die Anwendung ins **Archiv**;
   der Vorgang steht nicht mehr unter **Vorgänge**, seine Dokumente stehen im Archiv.
4. **Exportieren** in der Akte: Es wird eine ZIP mit Chronik.pdf heruntergeladen.
5. **Einstellungen → Datensicherung → Sicherung erstellen**, danach **Prüfen**. Erwartet: „In Ordnung …“.

## 9. Fristen, Archiv ohne Vorgang, Vorgang ändern

1. Ein Schreiben mit Frist importieren (z. B. „… bis zum 16.12.2026“). In den Details im Posteingang steht unter
   **Fristen** die erkannte Frist mit Datum und Zitat. **Frist von Hand** ergänzt eine weitere. Zuordnen.
   Erwartet: Beide Fristen stehen in der Akte und unter **Fristen**.
2. Ein zweites Dokument mit **Ohne Vorgang ins Archiv** ablegen. Erwartet: Es steht im **Archiv** unter „Ohne Vorgang“.
3. In der Akte bei einem Dokument **Vorgang ändern** und einen anderen Vorgang wählen. Erwartet: Das Dokument
   steht danach im gewählten Vorgang.
4. Die Vorschau eines gescannten Bildes zeigt die ganze Seite, ohne zu scrollen.

## 10. Scanner

1. **Dokument importieren → Scannen …**. Erwartet: Nach einigen Sekunden steht Ihr Scanner in der Liste oben,
   auch wenn er nur im WLAN hängt.
2. Falls nicht: Unten links **„Digitale Bilder“ öffnen**, dort links den Scanner wählen und bei „Scannen nach“ den
   Ordner **DocuManager Scans** (in Ihrem Benutzerordner) einstellen. Scannen. Erwartet: Nach wenigen Sekunden erscheint der Scan
   im Posteingang. Den Ordner öffnet auch **Dokument importieren → Scan-Ordner öffnen**.
3. Im Scan-Dialog **Scan** drücken. Erwartet: keine Meldung „not writable“; nach „Scans übernehmen“ erscheint der
   Scan im Posteingang.
4. **„Digitale Bilder“ öffnen**: Das Scanfenster schließt sich, „Digitale Bilder“ kann den Scanner benutzen, DocuManager
   zeigt die Anleitung zum Ordner „DocuManager Scans“.
5. Bei Problemen den Inhalt von `~/DocuManager/Daten/Logs/scanner.log` schicken.

## 10a. Scannen ohne Dialog (ab 0.16)

1. Einmal **Dokument importieren → Scannen mit Einstellungen …**, Ihren Scanner wählen (wird gemerkt) und scannen.
   Erwartet: Der Scan wird nach wenigen Sekunden ohne „Scans übernehmen“ in den Posteingang übernommen.
2. Mehrere Blätter in den Einzug legen, **Dokument importieren → Scannen**. Erwartet: kleines Fenster „Scanne mit …“,
   danach ein PDF mit allen Seiten im Posteingang, ohne weitere Fragen.
3. Falls stattdessen der Dialog erscheint: Der Grund steht unten im Dialog. Bitte mitteilen, mit dem Inhalt von
   `~/DocuManager/Daten/Logs/scanner.log`.

## 11. Automatische Drehung

1. Einen Brief verkehrt herum (auf dem Kopf) scannen oder ein solches PDF importieren. Bereits vorhandene
   Scans werden nach dem ersten Start dieses Stands einmal automatisch neu geprüft (einige Minuten).
2. Warten, bis die Texterkennung fertig ist, dann das Dokument in der Akte oder im Posteingang öffnen.
3. Erwartet: Schon die Kachel im Posteingang zeigt das Dokument aufrecht. In der Akte steht daneben „automatisch gedreht“. „Original ungedreht“ zeigt die
   unveränderte Datei. Der erkannte Text (Text & Fundstellen) ist lesbar.
4. Falls die Texterkennung gar nicht mehr läuft: die letzten Zeilen aus `Daten/Logs/korrespondenz.log` schicken
   (der Helfer wird bei diesem Stand neu gebaut).

## 12. ChatGPT-Lesezeichen

1. **Einstellungen → ChatGPT-Lesezeichen**: Lesezeichenleiste einblenden (Safari: Darstellung → Favoritenleiste
   einblenden; Chrome: ⇧⌘B) und den Knopf **„→ DocuManager“** hineinziehen.
2. In Safari oder Chrome bei ChatGPT anmelden und einen Chat öffnen, in dem Sie eine Datei hochgeladen haben.
3. Das Lesezeichen anklicken. Erwartet: Unten rechts erscheint ein blauer Hinweis, ein DocuManager-Fenster öffnet sich
   mit Chat-Titel und Dateiliste.
4. Vorgang wählen, Dateien anhaken, **Übernehmen**. Erwartet: Die Dateien stehen als Dokumente im Vorgang.
5. Falls stattdessen eine Datei `….documanager.json` in Downloads landet: in das DocuManager-Fenster ziehen.
6. Bitte melden, was der blaue Hinweis anzeigt, falls etwas nicht klappt.

## 13. Claude-Analyse und Brief (ab 0.17)

1. Unter **console.anthropic.com** anmelden, Guthaben aufladen (z. B. 5 $), unter **API Keys** einen Schlüssel erzeugen
   und kopieren.
2. **Einstellungen → Claude (KI-Analyse)**: Schlüssel einfügen, **Speichern**. Erwartet: „Eingerichtet · Schlüssel endet
   auf …“.
3. Einen Vorgang mit einem Schreiben öffnen, den Eingang anklicken, in der Vorschau auf **Claude** klicken,
   **Zusammenfassen**. Erwartet: Nach einigen Sekunden steht die Zusammenfassung im Dialog.
4. Eine eigene Frage stellen (z. B. „Muss ich zahlen?“). Erwartet: Die Antwort bezieht sich auf die vorige.
5. **Antwort entwerfen** → **Als Brief übernehmen**. Erwartet: Briefdialog mit Betreff und Text von Claude, darüber
   Claudes Hinweise. Empfänger prüfen.
6. **Nach dem Speichern drucken** und **Als versendet in der Chronik erfassen** anhaken, **Entwurf anlegen**. Erwartet:
   Ein Fenster mit dem Brief öffnet sich samt Druckdialog; in der Chronik stehen Entwurf und „Versendet · Post“, der
   Status ist „Schreiben abgeschickt“.

## 14. Brief im Fensterumschlag (ab 0.17.2)

1. Einen Brief öffnen → **Drucken oder PDF**. Im Druckdialog: Maßstab **100 %**, „Kopf- und Fußzeilen drucken“ aus.
2. Ausdrucken, zweimal an den kleinen Strichen links falten (Falzmarken) und in einen Fensterumschlag DIN lang stecken.
   Erwartet: Die kleine Absenderzeile und die vollständige Empfängeranschrift sind im Fenster zu sehen.
3. Bei längeren Briefen: Seite 2 beginnt mit einem Rand oben.

## 15. Gesetzestexte (ab 0.19)

1. Im Briefdialog **1 · Analysieren & bewerten**. In der Bewertung sind Paragrafen wie „§ 362 Abs. 1 BGB“ unterstrichen.
2. Einen anklicken. Erwartet: Rechts öffnet sich ein Fenster mit dem Gesetzestext, der zitierte Absatz ist gelb markiert.
   Erscheint „nicht abrufbar“, bitte den genauen Paragrafen melden.
3. **Zitate prüfen**. Erwartet: Je Vorschrift ein grünes ✓, oranges ! oder rotes ✗ mit kurzer Begründung.

## 16. ChatGPT über Export (ab 0.23)

1. **Einstellungen → KI für Analyse und Texte → ChatGPT** wählen.
2. Vorgang öffnen, Schreiben anklicken, **ChatGPT** → Aufgabe „Analysieren und rechtlich bewerten“ → **ZIP herunterladen**.
3. In ChatGPT (Browser oder App) neuen Chat öffnen, ZIP hineinziehen, **Auftrag kopieren** und einfügen.
4. Antwort von ChatGPT kopieren, im DocuManager-Fenster einfügen, **Übernehmen**. Erwartet: „Analyse gespeichert“.
5. In ChatGPT um den Brief bitten. Die Antwort einfügen. Erwartet: Der Briefdialog öffnet sich mit Betreff und Text.
6. Bitte melden, falls ChatGPT das ZIP nicht öffnen kann (dann Akte.md und die PDFs einzeln hochladen).

## 17. Brief per E-Mail (ab 0.27)

1. Brief verfassen, unter „Versand“ **E-Mail** wählen. Adresse prüfen, „Brief als PDF anhängen“ angehakt lassen.
2. **Entwurf anlegen**. Beim ersten Mal fragt macOS, ob DocuManager „Mail“ steuern darf: **OK**.
3. Erwartet: In Mail öffnet sich ein Entwurf mit Betreff, Brieftext und dem Brief als PDF (plus ausgewählte Anlagen).
4. In Mail prüfen und senden.

## 18. Eigenes Programmfenster (ab 0.28)

1. Update installieren. Im Installationsfenster erwartet: „Eigenes Programmfenster eingerichtet (ohne Browser)“.
   Steht dort ein Hinweis, bitte `~/DocuManager/Daten/Logs/fenster_bau.log` schicken.
2. DocuManager starten. Erwartet: ein eigenes Fenster „DocuManager“ ohne Adressleiste und Tabs, im Dock mit
   DocuManager-Symbol.
3. Prüfen: ⌘C/⌘V in Feldern, Dokument importieren (Dateiauswahl), Brief **Drucken oder PDF** (macOS-Druckdialog),
   Vorgang **Exportieren** (ZIP landet in „Downloads“), ein Paragrafen-Link öffnet sich im Browser.
4. ⌘Q oder Fenster schließen: DocuManager beendet sich vollständig.
5. (ab 0.30.3) Brief **Drucken oder PDF**: Im Druckdialog steht als Papierformat **A4** (Details einblenden),
   der Drucker meldet kein falsches Format. Ebenso „Als PDF sichern“: Die PDF hat 210 × 297 mm
   (Vorschau → Werkzeuge → Informationen).
6. (ab 0.30.5) Der Druckdialog erscheint **auf Deutsch** und zeigt Papierformat „A4“ und eine Vorschau.
11. (ab 0.33.0) Im Begradigen-Dialog Kontrast „Schrift optimiert“ wählen: grauer Scan wird weiß mit dunkler Schrift.
    „Automatisch beschneiden“ legt einen Rahmen um den Text; ein Rahmen lässt sich auch mit der Maus aufziehen.
    Speichern – Anzeige und Druck zeigen den Ausschnitt.
10. (ab 0.32.0) Einen schief gescannten Brief öffnen (Knopf „Original“ bzw. „Groß öffnen“), **Begradigen** wählen:
    Die Neigung ist vorgeschlagen, die Zeilen liegen parallel zu den Hilfslinien. Speichern – die Anzeige ist
    gerade. **Drucken** öffnet den macOS-Druckdialog mit A4; der Drucker meldet kein falsches Papierformat.
9. (ab 0.31.0) Brief drucken: Kurz nach dem Klick erscheint der Druckdialog mit **A4**; der Drucker meldet kein
   falsches Papierformat (gleiches Ergebnis wie beim Druck einer PDF aus der Vorschau-App). Ein versendeter Brief
   hat den Knopf **Duplizieren**: Es öffnet sich ein neuer Entwurf mit demselben Text und Empfänger.
8. (ab 0.30.8) In der Akte auf die Briefvorschau klicken, dann ⌫ drücken: Die Ansicht bleibt stehen. In einem
   Textfeld löscht ⌫ wie gewohnt.
7. (ab 0.30.4) Einen einseitigen Brief, der die Seite fast füllt, drucken: Es kommt **eine** Seite, keine leere zweite. Versand erfassen: Die Anschrift aus dem Brief ist vorgewählt, **Versand speichern** genügt.

## 19. Daten auf dem NAS (ab 0.30)

Einrichtung nach `docs/NAS_EINRICHTEN.md`. Danach prüfen:

1. Mac: Einstellungen → „Daten auf dem NAS“ → falsches Passwort → erwartet „Das NAS lehnt das Passwort ab.“
   Richtiges Passwort → „Verbunden …“.
2. DocuManager neu starten. Erwartet: Fenster zeigt die Daten vom NAS (Einstellungen ohne Punkt „Daten auf dem NAS“).
   `~/DocuManager/Daten/Logs/mac_helfer.log` enthält „Verbunden mit http://…“ ohne Fehler.
3. iPad: ein Foto/PDF hochladen. Erwartet: Nach wenigen Sekunden (Mac läuft) erscheinen Titel und Text.
4. iPad: Scannen auslösen. Erwartet: Hinweis, der Mac scannt; das Dokument erscheint danach im Posteingang.
5. iPad: E-Mails holen. Erwartet: Hinweis, der Mac holt; markierte Mails erscheinen danach.
6. Mac-Fenster schließen (⌘Q). Erwartet: DocuManager auf dem NAS läuft weiter (iPad lädt weiterhin).

## Rückmeldung

Bitte mitteilen:

- Ausgabe von Schritt 2 und 3
- Ob Schritt 4 wie beschrieben funktioniert hat, sonst was stattdessen passiert ist
- Bei Fehlern die letzten 50 Zeilen aus `Daten/Logs/korrespondenz.log`
