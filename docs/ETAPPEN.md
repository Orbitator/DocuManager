# Fahrplan

Grundlage sind das Konzept vom 23.11.2026, die Übergabe aus der ChatGPT-Entwicklung und der
Klickprototyp aus der Claude-Sitzung (Vorlage für Oberfläche und Abläufe).

## Etappe 1 · Fundament (dieser Stand)

Keine neuen Fachfunktionen, nur Betriebssicherheit.

| Änderung | Warum |
|---|---|
| Server bedient Anfragen parallel (`ThreadingHTTPServer`) | Ein langer Import blockierte bisher die ganze Anwendung. |
| Texterkennung als Warteschlange im Hintergrund | Der Upload antwortet sofort. Der Titel folgt, sobald die Erkennung fertig ist. |
| Wiederanlauf | Nach einem Neustart setzt die Warteschlange unterbrochene Aufträge fort. |
| „Text erneut erkennen“ je Dokument | Fehlgeschlagene oder alte Erkennungen lassen sich wiederholen. Ein manuell gesetzter Titel bleibt erhalten. |
| Protokoll in `Daten/Logs/` | Fehler von Texterkennung, Scanner und Helferbau sind auf jedem Mac nachvollziehbar. Die Ursache eines OCR-Fehlers steht zusätzlich am Dokument. |
| Schemaversion (`PRAGMA user_version`) mit geordneten Migrationen | Eine frische Installation erhält alle Tabellen, auch `archivdatei`. |
| Automatische Sicherung vor jeder Schemaänderung | Der bestehende Bestand wird vor dem Update nach `Daten/Sicherungen/` kopiert. |
| Helfer mit fester Mindestversion macOS 14 | Früher gebaute Helfer trugen die Mindestversion des Entwicklungsrechners. Sie werden beim nächsten Start automatisch neu gebaut. |
| Erweiterter Selbsttest | Prüft Update eines Altbestands samt Sicherung, Warteschlange, Wiederanlauf, Fehlerübernahme, Protokoll und Parallelbetrieb. |

**Geprüft auf dem Mac (23.11.2026):** Selbsttest erfolgreich, Bilderkennung mit Apple Vision erfolgreich
(Testbild `Testdaten/OCR_Stellungnahme.png`). Der Pixelpuffer-Fehler aus der Übergabe trat nur in der
eingeschränkten Entwicklungsumgebung auf.

## Etappe 2 · Datenmodell aus dem Prototyp (umgesetzt, Schemaversion 3)

Neues Modul `Korrespondenz_Lokal/akte.py`, Schnittstellen in [API.md](API.md). Die Oberfläche folgt in Etappe 3;
bis dahin sind die neuen Daten über die Schnittstellen und den Selbsttest prüfbar.

Bestehendes Verhalten bleibt: Vorgabestatus „Schreiben verfassen“, bisherige Schnittstellen, Dubletten im
selben Vorgang. Neu ist, dass dieselbe Datei in einem zweiten Vorgang verknüpft statt erneut angelegt wird.
Der Bestand wird beim ersten Start übernommen (Dokumentzuordnungen, Bereiche, Suchindex), vorher entsteht
automatisch eine Sicherung.

Der Selbsttest prüft die Kriterien aus dem Konzept:

| Kriterium | Prüfung |
|---|---|
| 1. Schadennummer aus einem Scan führt zur Akte und zum Original | Suche nach „KFZ-2026-1842“, „KFZ 2026 1842“ und „kfz2026“ findet Vorgang, Dokument und Seite |
| 2. Gutachten in zwei Teilvorgängen, kein zweites Exemplar | ein Dokument, ein Eintrag in beiden Teilvorgängen, erneuter Import in einen anderen Vorgang verknüpft |
| 3. Eingang, Entwurf, versendete Fassung und Nachweis chronologisch | Reihenfolge der Chronik, Entwurf verweist auf die versendete Fassung, Nachweis auf den Versand |
| 4. Zwei Teilvorgänge mit eigener Zuständigkeit, Status und Fristen | getrennte Werte und getrennte offene Fristen |
| 5. Empfänger in zwei Vorgängen, alte Anschrift bleibt nach Änderung sichtbar | Versand speichert die Anschrift, Kennzeichen „Anschrift geändert“, Versand an abgelaufene Anschrift wird abgelehnt |

Bestandteile:

- Teilvorgänge mit eigenem Status, Zuständigkeit und nächstem Schritt
- Chronik-Einträge: Eingang, Ausgang, Entwurf, Versandnachweis, Telefonat, Notiz, Entscheidung, Chat-Notiz,
  fehlendes Original; Ereignisdatum und Erfassungsdatum getrennt
- Fristen, Wiedervorlagen und Aufgaben mit Fundstelle (Dokument, Seite, Zitat), Zuständigkeit und Verlauf
- Kontakte mit Abteilungen, Kontaktwegen und Anschriften mit Gültigkeitszeitraum
- Versand mit gespeicherter Anschrift und Nachweis
- Referenzen (Aktenzeichen, Schadennummer) je Vorgang, Bereiche und Schlagwörter als Tabellen
- Datei einmal gespeichert, Dokument mit mehreren Vorgängen verknüpfbar
- Papierkorb über Löschzeitpunkt statt sofortigem Löschen
- Volltextsuche mit SQLite FTS5 über Dokumentseiten, Notizen und Chat-Notizen
- Status ergänzt um „Offen“, „Wartet auf Antwort“ und „Erledigt“

## Etappe 3 · Eine Oberfläche (umgesetzt, Schemaversion 7)

Neue Oberfläche unter http://127.0.0.1:8765 (`oberflaeche.html`, `oberflaeche.js`, `oberflaeche.css`).
Die bisherige Oberfläche bleibt unter `/alt` erreichbar (Chat-Import, Rechtsberatung).

Umgesetzt: Übersicht, Posteingang (Kacheln, Details neben dem Dokument, Vorschläge für Titel, Datum,
Absender und Vorgang, Zuordnen oder neuer Vorgang), Vorgänge (Filter, sortierbare Spalten), Vorgangsakte
(Teilvorgänge, Chronik mit Typfilter, Vorschau des Originals, Einträge, Antwort-Entwurf, Versand, Fristen,
Beteiligte, Referenzen, Schlagwörter), Fristen, Archiv (gruppiert nach Vorgang, Bereich, Absender oder Jahr,
filterbar, sortierbar), Adressbuch (Anschriftenverlauf, Dublettenhinweis), Papierkorb, Einstellungen
(Bereiche, eigene Angaben für die Absendererkennung), Volltextsuche, Import per Datei, Ziehen und Scan.

Absendererkennung: Absenderzeile über der Anschrift, Behörde oder Gericht im Kopf, Organisation im
Briefkopf, Grußformel. Eigene Angaben werden nie vorgeschlagen. Unbekannte Absender werden beim
Zuordnen als Kontakt mit Anschrift angelegt.

Apple Mail (Schemaversion 5, `mail_import.py`): „Aus Mail holen“ übernimmt alle E-Mails mit der eingestellten
Markierung (Vorgabe Grau, beim Anwender „Erfasster Beleg“) über die macOS-Automatisierung in den Posteingang:
die E-Mail als Dokument mit Kopf und Text, PDF- und Bildanlagen als eigene Dokumente. Absender, Datum und
Betreff kommen aus dem Mailkopf. Beim Zuordnen wandern die Anlagen mit. Die Message-ID verhindert Doppelungen,
die Markierung in Mail bleibt unverändert. Beim ersten Abruf fragt macOS nach der Erlaubnis, Mail zu steuern.

Teil 2 (umgesetzt, Schemaversion 7):

- Briefe: Vorlagen (Stellungnahme, Fristverlängerung, Erinnerung, Eingangsbestätigung, frei) mit
  persönlicher Anrede, Empfänger aus der aktuellen Anschrift, Live-Vorschau nach DIN 5008, Drucken oder PDF.
  Ein neuer Entwurf setzt den Status auf „Schreiben verfassen“.
- Text und Fundstellen: In der Vorschau zwischen Original und erkanntem Text wechseln. Markierten Text oder
  vorgeschlagene Fundstellen als Frist (mit Dokument, Seite, Zitat), Aktenzeichen, Dokumentdatum oder Notiz übernehmen.
- Chat-Notizen als eigener Menüpunkt; importierte ChatGPT-Unterhaltungen lassen sich in Vorgänge übernehmen.
- Abschlussprüfung bei „Erledigt“: offene Fristen, nicht versendete Entwürfe, fehlende Originale, ungeprüfte Chats.
- Archiv: Dokumente werden erst archiviert, wenn ihr Vorgang oder alle ihre Teilvorgänge auf „Erledigt“ stehen.
  Ein erledigter Vorgang verschwindet aus „Vorgänge“, der Übersicht, allen Auswahllisten und den Vorschlägen
  im Posteingang; nach dem Abschluss springt die Anwendung ins Archiv. Chronik, Briefe und Fristen werden dabei
  nicht vernichtet: Über ein archiviertes Dokument lässt sich die Akte weiterhin öffnen und bei Bedarf
  wieder aufnehmen (Status ändern).
- Scannen: Der Scan-Dialog sucht auch Netzwerkscanner (Bonjour/AirScan) und bietet „Digitale Bilder“ als Ausweg.
  Zusätzlich überwacht die Anwendung den Ordner `~/DocuManager Scans`: Was die Scanner-Software dort
  ablegt, kommt nach wenigen Sekunden in den Posteingang und wird nach „Übernommen“ verschoben.
- Fristen: Beim Zuordnen schlägt der Posteingang erkannte Fristen vor („bis zum 16.12.2026“, „spätestens am …“,
  „zahlbar bis …“, „innerhalb von 14 Tagen“ / „binnen eines Monats“ ab Dokumentdatum) mit Titel aus dem Satz
  (Stellungnahme, Zahlung, Widerspruch, Unterlagen, Rückmeldung) und Zitat. Fristen lassen sich dort auch von Hand
  ergänzen. Erkannte Fristen werden als verbindliche Frist mit Fundstelle eingetragen, von Hand gesetzte als
  Wiedervorlage. In der Akte zeigt „Text & Fundstellen“ die erkannten Fristen mit „Als Frist übernehmen“;
  „Frist“ im Kopf der Akte und „Neue Frist“ in der Fristenansicht legen Fristen von Hand an (`fristen_erkennen`).
- Ohne Vorgang ins Archiv: Ein Dokument aus dem Posteingang kann direkt archiviert werden (interner, stets
  erledigter Vorgang „Ohne Vorgang“, `system='ablage'`, in keiner Vorgangsliste).
- Vorgang ändern: Ein Dokument samt Chronik-Eintrag (und Mail-Anlagen) lässt sich in jeden bestehenden Vorgang
  verschieben, auch in einen erledigten oder zurück ins Archiv ohne Vorgang (`dokument_verschieben`).
- Vorschau: Bilder werden vollständig ins Fenster eingepasst, PDFs als ganze Seite geöffnet.
- Bedienung (0.8): „Heute“-Knopf an jedem Datumsfeld; je Dokumentzeile (Chronik, Dokumente, Archiv) zwei kleine
  Knöpfe „verschieben“ und „löschen“ (`dokument_entfernen`: bei mehreren Vorgängen nur die Verknüpfung lösen, sonst
  Papierkorb); „Vorgang ändern“ bietet „+ Neuer Vorgang …“; kompakte Werkzeugzeile der Vorschau mit Details per
  Info-Knopf; „Dokument importieren“ nur in Posteingang und Archiv. Im Archiv wird direkt abgelegt; nach der
  Texterkennung werden Titel, Datum und Absender ergänzt (`ablage_nachtragen`). „Bisherige Ansicht“ entfällt im Menü
  (ChatGPT-Export-Import über Chat-Notizen).
- Fehlerbehebung 0.8.2 (Schemaversion 9): „Zuordnen“ scheiterte mit „Speichern fehlgeschlagen“, wenn dieselbe Datei
  schon einmal im Vorgang lag und im Papierkorb war. Ursache war die alte Regel UNIQUE(vorgang_id, sha256) in
  `dokument`; `migrate_9` baut die Tabelle ohne sie neu (Zugehörigkeit regelt `dokument_vorgang`). Der Scan-Ordner
  liegt jetzt unter `~/DocuManager Scans` (nicht in „Dokumente“, das macOS für Programme gesondert schützt).
  Fehlermeldungen beim Speichern nennen die Ursache.
- 0.16.1 (Schemaversion 14): Direkt in einem Vorgang abgelegte Dokumente („+ Dokument“, Ziehen auf die Akte) bekommen
  sofort einen Chronik-Eintrag „Eingang“ (`direkt_eintrag`, Kennzeichen `quelle = DIREKT_ABGELEGT`); nach der
  Texterkennung werden Titel, Datum und bekannter Absender nachgetragen (`direkt_nachtragen`), solange der Eintrag nicht
  von Hand bearbeitet wurde. `migrate_14` legt die fehlenden Einträge für bereits abgelegte Dokumente an.
- 0.17.0: **Claude-Analyse** (`claude_ki.py`). Schaltfläche „Claude“ in der Dokumentvorschau und im Chronik-Kopf öffnet
  einen Dialog mit Zusammenfassen, Fristen & Pflichten, Prüfen & Einschätzen, Antwort entwerfen und freien Fragen
  (Folgefragen behalten den Verlauf). Grundlage: Text des gewählten Dokuments, gekürzte Texte der übrigen Dokumente,
  Chronik, Beteiligte, Referenzen, offene Fristen und Eigene Angaben. Der Antwortentwurf kommt als strukturierte
  Antwort (Betreff, Brieftext, Hinweise) und lässt sich mit „Als Brief übernehmen“ in den Briefdialog übernehmen;
  jede Antwort kann als Notiz in die Chronik. Der Briefdialog bietet „Nach dem Speichern drucken“ (Druckdialog öffnet
  sich selbst, `?drucken=1`) und „Als versendet in der Chronik erfassen“ (Versandart, Datum → Eintrag „Versendet“,
  Status „Schreiben abgeschickt“). Zugangsschlüssel unter Einstellungen → Claude, gespeichert in
  `Daten/claude_schluessel` (nur für den Benutzer lesbar, nicht in der Datensicherung). Netzaufrufe nur auf Anfrage.
- 0.17.1: Claude bekommt bei jeder Anfrage die **ganze Akte** in zeitlicher Reihenfolge: jeder Chronik-Eintrag mit
  Volltext des Dokuments, eigene versendete Briefe (mit Versandart, Datum, Empfänger) und Entwürfe im Wortlaut, Notizen,
  Telefonate, Chat-Notizen, Teilvorgänge; dazu Dokumente ohne Eintrag. Eigene Schreiben gelten als verbindlich, der
  Antwortentwurf muss sich auf den bisherigen Schriftverkehr beziehen. Erst über 600 000 Zeichen wird gekürzt, und nur
  ältere fremde Dokumente (auf 3 000 Zeichen); das gewählte Schreiben und eigene Schreiben bleiben vollständig. Unter
  jeder Antwort steht, was berücksichtigt wurde, und ob etwas gekürzt war oder ohne erkannten Text fehlte.
- 0.17.2: Druckfertiger Brief nach DIN 5008 Form B (`BRIEF_MASSE` in export.py): Absender oben rechts, Rücksendezeile
  bei 49 mm, Empfängeranschrift ab 55 mm (im Sichtfenster DIN lang/C5/C4, 45–90 mm), Informationsblock rechts,
  Betreff bei 100 mm, Falzmarken bei 105/210 mm und Lochmarke bei 148,5 mm, Raum für die Unterschrift; Folgeseiten mit
  oberem Rand. Claude liefert den Brieftext ohne Markdown, von der Anrede bis zum Namen; Reste werden entfernt.
- 0.17.3: Claude direkt im Briefdialog: „Antwort entwerfen“ (bzw. „Schreiben entwerfen“ ohne Bezugsschreiben) und
  „Text überarbeiten“, jeweils mit optionaler Vorgabe; Grundlage ist die ganze Akte, der Empfänger aus dem Dialog und
  beim Überarbeiten der eigene Entwurf. Aufgaben `schreiben` und `ueberarbeiten` mit strukturierter Antwort.
- 0.18.0: Zweistufiger Ablauf im Briefdialog. **1 · Analysieren & bewerten** (Aufgabe `bewerten`, `BEWERTUNG_SCHEMA`):
  Zusammenfassung, rechtliche Bewertung mit Normen, Fristen, Risiken, fehlende Angaben und 2–4 Handlungsoptionen mit
  Vor- und Nachteilen, eine davon empfohlen; als Notiz in die Chronik übernehmbar. **2 · Antwort entwerfen** ist erst
  danach frei und setzt die gewählte Option (oder eine eigene Linie aus der Vorgabe) auf Grundlage dieser Bewertung um.
  Briefdialog neu aufgeteilt: fast bildschirmfüllend, links kompakte Felder (Vorlage/Datum, Zeichen/Betreff in einer
  Zeile), rechts große Vorschau in echter A4-Aufteilung (Anschrift bei 55 mm, Betreff bei 100 mm, Falzmarken,
  Seitenende), vergrößer- und verkleinerbar.
- 0.18.1: Kosten gesenkt. Zwischenspeicher-Merker am Ende der Akte statt am Ende der Anfrage: Folgeanfragen zum selben
  Vorgang binnen 5 Minuten lesen die Akte zu einem Zwanzigstel des Preises (vorher wurde bei jeder Anfrage nur neu
  geschrieben). Denktiefe je Aufgabe (`AUFWAND`): Zusammenfassen und Fristen niedrig, alles andere mittel. Einstellung
  „Qualität und Kosten“ (Gründlich = Standard, Ausgewogen, Sparsam; `STUFEN`). Unter jeder Antwort stehen die Kosten der
  Anfrage und ob die Akte aus dem Zwischenspeicher kam.
- 0.19.0: **Gesetzestexte** (`gesetze.py`). Zitierte Vorschriften aus Bundesgesetzen (BGB, ZPO, GG, VwVfG, AO, VVG,
  SGB I–XII u. a., Liste `GESETZE`) werden in Bewertungen und Antworten anklickbar; ein Seitenfenster zeigt den
  amtlichen Wortlaut von gesetze-im-internet.de, der zitierte Absatz ist hervorgehoben. Abgerufene Vorschriften liegen
  in `Daten/Gesetze/` und werden nach 30 Tagen erneuert; ohne Netz gilt der gespeicherte Stand. **Zitate prüfen**
  schickt nur den Text und den Wortlaut der zitierten Vorschriften (nicht die Akte) an Claude und meldet je Vorschrift
  passt / teilweise / passt nicht / unklar mit Begründung (ca. 1 Cent). Rechtsprechung und Landesrecht sind nicht enthalten.
- 0.19.1 (Schemaversion 15): Jede Antwort von Claude (Analysen, Bewertungen, Entwürfe, Fragen, Zitatprüfungen) wird in
  der Tabelle `ki_ergebnis` gespeichert (`migrate_15`) und ist damit Teil der Datenbank, der Datensicherung und bleibt bei
  Updates erhalten. Der Claude-Dialog zeigt den gespeicherten Verlauf mit Datum, Folgefragen knüpfen daran an; der
  Briefdialog lädt die letzte Bewertung und bietet frühere Entwürfe zur Übernahme an. Briefschrift 10,5 pt (Druck und
  Vorschau).
- 0.20.0: Zwischenspeicher neu aufgebaut. Bisher stand alles Wechselnde (Status, Fristen, gewähltes Schreiben, jede neue
  Notiz) im zwischengespeicherten Teil – jede Anfrage schrieb ihn neu, gelesen wurde nie. Jetzt drei Teile: UNTERLAGEN
  (Volltexte, nach Eingang sortiert, plus Faktenregister; Merker 1 Stunde), CHRONIK (Einträge im Wortlaut, Dokumente
  über D<Nr> verwiesen; Merker 5 Minuten) und STAND (in der Frage, hinter dem Speicher). Denktiefe einheitlich mittel.
  Zwischenspeicher-Diagnose (Beta) nennt die Ursache, wenn er verfehlt wird; Token und Kosten je Antwort sichtbar und im
  Protokoll. **Faktenregister**: Beträge, Daten, Aktenzeichen/Nummern/IBAN und Fristen je Dokument, lokal und kostenlos
  aus den Texten gezogen. Briefansicht passt sich der Fensterbreite an (Druck unverändert). Rücklöschtaste navigiert nicht
  mehr zurück; im Posteingang löscht sie (wie Entf) das gewählte Dokument, mit Rückgängig.
- 0.20.1: Mehrseitige Briefe wurden ab Seite 2 oben abgeschnitten (`@page :first` wird nicht überall beachtet). Jetzt hat
  jede Druckseite 15 mm oberen und 18 mm unteren Rand; die Angaben der ersten Seite werden im Druck um 15 mm versetzt
  (`--oben`), sodass die Anschrift weiterhin bei 55 mm steht (im PDF gemessen: 55,1 mm).
- 0.21.0: **Eigene Statuswerte** unter Einstellungen → Status: anlegen, umbenennen (samt aller Vorgänge), entfernen
  (nur unbenutzte), sortieren; die Reihenfolge gilt für Auswahl, Sortierung und Gruppierung. Fest (`STATUS_FEST`):
  Offen, Schreiben verfassen, Schreiben abgeschickt, Erledigt. Ablage in `einstellung.statusliste`.
  **Vorgangsliste** sortiert standardmäßig nach letzter Aktivität (neuester Chronik-Eintrag, sonst Anlage), neueste oben.
  **Einschätzung einbeziehen** im Briefdialog: Text einer Einschätzung von dritter Seite (Anwalt, Beratungsstelle, andere
  KI) einfügen oder ein Dokument des Vorgangs wählen; gespeichert als Chronik-Eintrag mit Typ `Einschätzung (extern)`
  und für Claude als „EINSCHÄTZUNG VON DRITTER SEITE“ gekennzeichnet, mit der Anweisung, sie zu prüfen und Abweichungen
  zu begründen.
- 0.21.1: Status mit „!“ im Namen (z. B. „Dringend klären!“) gelten als dringend: eigene dritte Spalte „Dringend“ und
  Kennzahl in der Übersicht, rote Hervorhebung in der Vorgangsliste. Reihenfolge nach Statusliste, dann letzter Aktivität.
- 0.22.0 (Schemaversion 16): **Erinnerung an Antworten.** Im Briefdialog und unter „Versand erfassen“: „Erinnerung an die
  Antwort setzen“ mit „Antwort erwartet bis“ (aus dem Brieftext erkannt: „bis zum TT.MM.JJJJ“, „innerhalb von 10 Tagen /
  zwei Wochen“, sonst 14 Tage) und „In der Übersicht erinnern ab“ (Vorschlag: 2 Tage vorher). Gespeichert als Wiedervorlage
  mit `erinnern_am` und Bezug auf den Brief (`eintrag_id`, `migrate_16`). Übersicht: Kennzahl „Erinnerungen“, Panel
  „Fristen und Erinnerungen“ zeigt auch weiter entfernte Antworttage ab dem Erinnerungsdatum. Fristzeile: 🔔, Hinweis
  „Neuer Eingang am … – Antwort da?“ und nach Ablauf ohne Eingang „nachfassen?“. Fristdialog mit „Erinnern ab“.
- 0.23.0: **Wahl der KI** (Einstellungen → KI für Analyse und Texte; `einstellung.ki_anbieter`). „ChatGPT“ arbeitet ohne
  Schnittstelle (`chatgpt_paket.py`): je Vorgang ein ZIP mit „00 Auftrag – zuerst lesen.md“ (Rolle, Stand, Aufgabe,
  Vorgabe, ggf. bisherige Bewertung, Pflichtformat für Briefe mit === BETREFF / BRIEFTEXT / HINWEISE / ENDE ===),
  „Akte.md“ (dieselbe Aufbereitung wie für Claude: Stand, Volltexte D…, Faktenregister, Chronik) und den Originalen
  (Dokumente/D<Nr> …). Rückweg: Antwort einfügen; Briefe werden erkannt und in den Briefdialog übernommen, sonst als
  Analyse gespeichert (`ki_ergebnis`, Stufe „ChatGPT“), optional als Notiz. Briefdialog im ChatGPT-Modus: ZIP, Auftrag
  kopieren, ChatGPT öffnen, Antwort einfügen. Der Knopf im Vorgang heißt je nach Wahl „Claude“ oder „ChatGPT“.
- 0.23.1: Im Brieftext wird **Text** fett gedruckt (Druckansicht und Vorschau, `fett()`); die Sternchen bleiben beim
  Übernehmen aus Claude/ChatGPT erhalten, beide werden angewiesen, Hervorhebungen sparsam so zu setzen.
- 0.24.0: **Absender wählbar** im Briefdialog (eigener Name oder ein Name aus „Zulässige Empfänger“, z. B.
  Familienmitglieder; Anschrift aus Eigene Angaben). Vorgewählt wird der Empfänger des Bezugsschreibens; Kopf,
  Rücksendezeile und Unterschrift wechseln mit, gespeichert in `brief.absender`; Claude/ChatGPT erfahren, in wessen Namen
  geschrieben wird. **Einfügen mit Fettdruck**: Aus ChatGPT, Word oder Mail kopierter formatierter Text wird beim
  Einfügen in Textfelder in **…** umgesetzt (Überschriften fett, Listen mit „–“). ChatGPT-Modus: statt eines Einfügefelds
  ein Knopf „2 · Aus ChatGPT einfügen“, der die Zwischenablage direkt in den Brieftext übernimmt. **Vorschau mit echten
  Seiten**: Text in Originalgröße gesetzt und zeilengenau verteilt (Seite 1 ab 100 mm, Folgeseiten ab 15 mm, unten
  18 mm), verkleinert angezeigt; Druck ohne Witwen-/Waisenregel, damit der Umbruch übereinstimmt (im PDF geprüft).
- 0.24.1: Apple Mail: Vorgabe-Markierung jetzt Gelb („Nachverfolgung“) statt Grau („Erfasster Beleg“); eine gespeicherte
  Einstellung Grau wird einmalig auf Gelb umgestellt (`mail_markierung_gelb`), danach gilt die Wahl in den Einstellungen.
- 0.24.2: Schriftgrad des Brieftexts je Brief einstellbar (A− / A+ über der Vorschau, 8–12 pt in 0,5-pt-Schritten,
  Vorgabe 10,5 pt), gespeichert in `brief.schrift`; gilt für Brieftext, Betreff und Anschrift in Vorschau und Druck.
- 0.25.0: Vorgang **Archivieren** (Knopf im Vorgang; setzt „Erledigt“ mit der bisherigen Abschlussprüfung) und Archiv mit
  Umschalter „Dokumente | Vorgänge“: archivierte Vorgänge mit Öffnen und **Zurück in Vorgänge** (neuer Status wählbar).
- 0.26.0: **Gemini (Google)** als dritte Wahl unter „KI für Analyse und Texte“, direkt wie Claude: Analysieren & bewerten,
  Antwort entwerfen, Überarbeiten, Fragen, Zitatprüfung. Dieselbe Anfrage wird ins Gemini-Format umgesetzt (`zu_gemini`,
  `von_gemini`; Schema ohne additionalProperties) und die Antwort zurück; Kosten im kostenlosen Kontingent 0.
  Schlüssel in `Daten/gemini_schluessel` (0600, nicht in der Sicherung), Modell wählbar (Liste über die Schnittstelle),
  Vorgabe gemini-2.5-flash. Datenschutzhinweis zum kostenlosen Kontingent in den Einstellungen.
- 0.26.1: Gemini-Schlüssel im neueren Format „AQ.…“ werden angenommen. Vorgabemodell `gemini-flash-latest`; ist das
  gewählte Modell nicht verfügbar (404, z. B. gemini-2.5-flash für neue Konten) oder überlastet (503), weicht DocuManager
  der Reihe nach auf `GEMINI_ERSATZ` aus und vermerkt das im Protokoll. Mit echtem Schlüssel geprüft: Brief- und
  Bewertungsschema liefern gültiges JSON.
- 0.27.0: **Versandweg Post | E-Mail** im Briefdialog. Bei E-Mail öffnet DocuManager beim Speichern in Apple Mail einen
  Entwurf (`mail_entwurf.py`, AppleScript mit Werten als Argumente): Betreff, Brieftext (ohne **, darunter die Anschrift
  des Absenders), Empfänger aus der Anschrift bzw. dem Adressbuch, optional der **Brief als PDF** (im Browser mit
  pdf-lib im DIN-5008-Layout erzeugt: gleiche Maße, Fettdruck, Seitenumbruch wie der Druck) und die ausgewählten Anlagen.
  „Als versendet erfassen“ verbucht dann Versandart E-Mail mit der Adresse. Gespeichert: `brief.versandweg`, `brief.email`.
- 0.28.0: **Eigenes Programmfenster** (`fenster.m`, WebKit) statt Browser-Tab. Der Installer baut es mit clang nach
  `DocuManager.app/Contents/MacOS/DocuManagerFenster`; der Starter startet den Dienst und wechselt per `exec` in das
  Fenster (Name und Symbol von DocuManager im Dock, eigene Menüs). Nachgebildet: Drucken (window.print → macOS-Druckdialog,
  auch in Brief-Fenstern), Downloads nach „Downloads“ mit Anzeige im Finder, Dateiauswahl, alert/confirm/prompt, externe
  Links im Standardbrowser, mailto in Mail, Zoom, keine Zurück-Wischgeste. Beenden (⌘Q, Fenster schließen oder „Beenden“)
  stoppt auch den Dienst. Lässt sich das Fenster nicht bauen, bleibt der Browser als Rückfall
  (Protokoll `Daten/Logs/fenster_bau.log`).
- 0.29.0: **Gemini-Kontingent (429)**: Wartezeit aus `RetryInfo.retryDelay` bzw. `Retry-After`. Kurz (≤ 20 s, Minutengrenze):
  abwarten und einmal wiederholen. Lang (Tagesgrenze): Modell bis dahin sperren (`einstellung.gemini_gesperrt`, übersteht
  Neustarts) und auf das nächste Modell aus `GEMINI_ERSATZ` ausweichen; das Kontingent gilt je Modell. Meldung nennt die
  Uhrzeit, ab der Gemini wieder verfügbar ist. **Grok (xAI) als Rückfall**: Ist Gemini für alle Modelle erschöpft, geht
  dieselbe Anfrage an `api.x.ai/v1/chat/completions` (`zu_grok`/`von_grok`, Strukturausgabe über `response_format`
  json_schema, strict). Schlüssel in `Daten/grok_schluessel` (0600), Modell wählbar (Vorgabe grok-4), Rückfall abschaltbar.
  Kosten für Grok werden nicht geschätzt (Abrechnung im xAI-Konto).
- 0.29.1: Kontingent-Hinweis nennt Uhrzeit **und** Restzeit („Gemini wieder ab morgen 09:00 Uhr · in 17 Std. 4 Min.“),
  unauffällig unten in der Seitenleiste, minütlich aktualisiert, statt großer Meldung (bei erneutem Versuch blinkt er kurz).
  Fehlt Googles Wartezeit, wird sie bestimmt: Tagesgrenze (QuotaFailure „…PerDay…“ oder ohne Angabe) → bis Mitternacht
  pazifischer Zeit (Zurücksetzen der Tageskontingente), Minutengrenze → 60 s. Server gibt bei 429 `kontingent_bis` mit.
- 0.16: Scannen ohne Dialog. „Scannen“ scannt sofort mit dem zuletzt benutzten Scanner (`Daten/scanner.json`):
  Einzug wenn vorhanden, sonst Glas; beidseitig, wenn möglich; 300 dpi Farbe. Die Seiten werden mit PDFKit zu einem
  komprimierten PDF zusammengefügt (leere Rückseiten fallen weg) und landen im Posteingang bzw. Archiv. Nur ein kleines
  Fortschrittsfenster; bei Problemen öffnet sich der Dialog. „Scannen mit Einstellungen …“ öffnet den Dialog, der jetzt
  ebenfalls automatisch übernimmt. Lässt sich der neue Helfer nicht bauen, wird `scanner_alt.m` verwendet.
- 0.15.3: Scannen repariert. Der Scan-Dialog schrieb in einen versteckten Programmordner mit Rechten 0700; der
  Scan-Dienst von macOS meldete „The selected folder is not writable“. Zwischenablage jetzt `~/Pictures/DocuManager
  Scans/Scan-…` (0755), danach Übernahme und Aufräumen wie bisher. „Digitale Bilder öffnen“ gibt den Scanner frei und
  schließt das Scanfenster (sonst „wird von einem anderen Programm verwendet“); DocuManager zeigt die Anleitung.
- 0.15.2: Posteingang-Kacheln zeigen das Dokumentdatum (aus dem Text, sonst Erstellungsdatum der Datei; Quelle als
  Hinweis beim Darüberfahren). Nur ohne beides erscheint „importiert …“.
- 0.15.1: Posteingang-Details mit Auswahl **Empfänger** in der Zeile von Dokumentdatum und Absender (zulässige
  Empfänger, erkannter Empfänger, „+ Neuer Empfänger …“ ergänzt die Liste). Beim Zuordnen wird die Wahl gespeichert;
  eine Änderung gegenüber der Erkennung gilt als von Hand gesetzt.
- 0.15: Dokumente kombinieren. Dritter Knopf auf den Posteingang-Kacheln startet die Auswahl; Dokumente in der
  gewünschten Reihenfolge anklicken (nummeriert), „Zu einem PDF kombinieren“. Das PDF entsteht im Browser mit
  pdf-lib (lokal unter `pdflib/`, MIT): PDF-Seiten werden übernommen, Bilder auf A4 eingepasst, Drehungen
  berücksichtigt. Das neue Dokument läuft durch die Texterkennung, die Teile kommen in den Papierkorb; „Rückgängig“
  in der Meldung stellt sie wieder her. Nur PDFs und Bilder lassen sich kombinieren.
- 0.14.1: Posteingang-Kacheln mit zwei kleinen Knöpfen im Vorschaubild: Lupe (bildschirmfüllende Seitenansicht) und
  Papierkorb (ohne Rückfrage, Meldung mit „Rückgängig“). Die Kachel ist dafür kein `<button>` mehr, sondern ein
  per Maus und Tastatur bedienbares Element mit `role="button"`.
- 0.14: ChatGPT-Lesezeichen „→ DocuManager“ (`chatgpt_lesezeichen.js`, eingerichtet unter Einstellungen). Es läuft in
  der angemeldeten ChatGPT-Seite (Safari oder Chrome, nicht in der ChatGPT-App), liest den geöffneten Chat und dessen
  hochgeladene Dateien über die Schnittstelle der Seite und übergibt alles per postMessage an das DocuManager-Fenster
  `#chatempfang`. Dort Vorgang (oder Posteingang) wählen, Dateien anhaken, optional Chatverlauf als Chat-Notiz.
  Bilder in WebP/GIF/HEIC werden als PNG übernommen. Ist die direkte Übergabe nicht möglich, speichert das Lesezeichen
  `…documanager.json` in Downloads; die Datei lässt sich in DocuManager ziehen oder über Chat-Notizen einlesen.
  Hinweis: Die ChatGPT-Schnittstelle ist nicht öffentlich dokumentiert und kann sich ändern.
- 0.13: Filter in Vorgänge, Archiv, Chronik und Fristen wahlweise als Schaltflächen untereinander oder als
  Ausklappmenüs in einer Zeile (`filterBlock()`); umgeschaltet über das kleine Symbol am Ende der Filter, gespeichert
  in der Datenbank (`einstellung` „oberflaeche“, GET/POST `/api/oberflaeche`) und damit dauerhaft.
- 0.12.1: Fehler behoben – im Archiv (ebenso Fristen-Filter, Posteingang-Details, Adressbuch-Suche) zeichneten
  Filterklicks nur den Ansichtsinhalt neu und verloren dabei Suche und Import aus der Kopfzeile; jeder weitere Klick
  brach danach ab. Alle Teil-Neuzeichnungen laufen jetzt über `zeichne()`, das die Kopfzeilenwerkzeuge erhält.
- 0.12 (Schemaversion 13): Priorität je Vorgang (keine, hoch, sehr hoch; `vorgang.prioritaet`), nur in der
  Vorgangsliste als Spalte, sortier- und gruppierbar, gesetzt im Dialog „Vorgang bearbeiten“. Vorgangsliste
  gruppierbar nach Bereich, Status, Priorität und Empfänger (Empfänger der Dokumente des Vorgangs). Suche als Symbol
  in der Kopfzeile jeder Ansicht neben deren Knöpfen; ein Klick öffnet das Eingabefeld. Die eigene Kopfleiste
  entfällt.
- 0.11 (Schemaversion 12): Archiv mit vollem Import-Menü (Datei, Scan, Apple Mail landen direkt im Archiv;
  Scan-Ordner weiter über den Posteingang). Ankreuzfeld „nur erledigte Vorgänge“ entfernt. „Einem Vorgang
  zuordnen …“ im Archiv-Dialog holt Dokumente in laufende Vorgänge zurück. Empfänger je Dokument
  (`empfaenger_erkennen`: zulässige Empfänger aus den Einstellungen, sonst Anschriftenfeld über „PLZ Ort“, bei
  E-Mails „An:“; von Hand änderbar, `dokument.empfaenger_quelle='manuell'` bleibt erhalten); Gruppieren nach
  Empfänger. Dialoge mit eigener Hintergrundfarbe (`--dialog`), größere Zeilenknöpfe im Archiv.
- 0.10 (Schemaversion 11):
  - Dateitypen Word (.docx, Text direkt aus der Datei, Ansicht als HTML über macOS-textutil oder eigenen Umsetzer)
    und E-Mail (.eml, über den Mail-Import mit Anlagen); Dateityp-Symbole (PDF, BILD, MAIL, WORD) in Vorgangsliste,
    Chronik, Dokumenten-Reiter und Archiv.
  - Dokumentdatum: Steht im Text kein Datum, wird das Erstellungsdatum der Datei vorgeschlagen (PDF-Metadaten, EXIF,
    Word-Eigenschaften, sonst Änderungsdatum laut Browser; `dokument.datei_datum`).
  - Seitenansicht mit pdf.js (lokal unter `pdfjs/`, Apache-2.0): eine A4-Seite füllt die Fensterhöhe, ab zwei Seiten
    zwei nebeneinander.
  - Adressbuch: Kontakte umbenennen (`kontakt_aendern`). Posteingang: „+ Neuer Kontakt …“ beim Absender.
  - Chat-Notizen: ChatGPT-Export (.zip/.json) direkt importieren, Unterhaltungen auswählen.
  - Archiv: Filter in zwei Zeilen (Gruppieren + Bereich; Typ + Jahr + Suche). Einstellungen: Bereiche sortieren
    (`bereich.reihenfolge`), eigene Eintragsarten verwalten (`eintrag.typ`, Grundart „notiz“).
  - Chronik: Einträge bearbeiten mit Art, Beteiligtem und Dokument (zuweisen oder hochladen); ein fehlendes
    Original wird beim Zuweisen zum Eingang.
- 0.9 (Schemaversion 10): Mehrere Bereiche je Vorgang (`vorgang_bereich`, erster = Hauptbereich in `vorgang.bereich`)
  und je Dokument (`dokument_bereich`, leer = Bereiche des Vorgangs); weitere Kontakte je Dokument
  (`dokument_kontakt`); Beteiligte im Dialog „Vorgang bearbeiten“ setzen, auch direkt aus der Vorgangsliste.
  Archiv: Filter und Gruppierung nach Typ (Eingang, Versendet, Entwurf, Versandnachweis), Dokumente mit mehreren
  Bereichen erscheinen in jeder Bereichsgruppe. Vorschau: Drehen um je 90° (`dokument_drehen`, gespeichert in
  `dokument.drehung_manuell`, gilt auch für Betrachter und Vorschaubild; Original unverändert). Datumsfelder mit
  „Heute“ einheitlich in einer Zeile.
- 0.8.3: Archiv – Klick auf eine Zeile öffnet „Dokument bearbeiten“ (Titel, Dateiname, Dokumentdatum, Absender;
  `dokument_aendern`, Original bleibt unverändert), das Dateisymbol vor dem Namen öffnet das Dokument im Betrachter.
  Akte – „Referenz“ steht neben „Eintrag“ im Kopf der Chronik, der Filter „Fehlende Originale“ entfällt.
  Brief – Auswahl „Kontakt“ (Beteiligte zuerst, dann Adressbuch); die Anschrift wird aus dem Kontakt übernommen
  (Name, z. Hd. Ansprechpartner, aktuelle Anschrift), Anrede und Zeichen passen sich an.
- Fristen werden nur noch bei der Formulierung „bis zum <Datum>“ (auch „bis spätestens zum“) vorgeschlagen.
- Datensicherung: immer nur eine Sicherungsdatei; Wiederherstellen in den Einstellungen (Datei laden oder aus der
  Liste) bei laufender Anwendung über die SQLite-Sicherungsschnittstelle (`wiederherstellen_laufend`), die bisherige
  Datenbank bleibt als Kopie erhalten.
- Programm ohne Terminal: `DocuManager_Installieren.command` installiert nach `~/DocuManager` und erzeugt
  `DocuManager.app` (Startskript, Symbol aus `icon.svg`); „Beenden“ in der Seitenleiste (`POST /api/beenden`).
- Kacheln im Posteingang zeigen ein echtes Vorschaubild der ersten Seite, aufrecht gedreht (auf dem Mac mit `sips`,
  zwischengespeichert in `Daten/Vorschau/`).
- Aktenexport als ZIP mit Chronik.pdf, akte.json und ausgewählten Originalen.
- Datensicherung unter Einstellungen: erstellen, prüfen, herunterladen; Wiederherstellen im Terminal mit
  `python3 app.py --wiederherstellen <Datei.zip>`.
- Apple Mail: Zeitpunkt und Ergebnis des letzten Abrufs werden gespeichert und angezeigt. Neben der
  Message-ID verhindert ein Fingerabdruck der E-Mail, dass dieselbe E-Mail aus einem zweiten Postfach erneut
  übernommen wird. Ein reiner Zeitfilter wäre unsicher: Eine ältere E-Mail, die erst später markiert wird, ginge verloren.
- Automatische Drehung (Schemaversion 7, 8): Apple Vision liest auch Text, der auf dem Kopf steht. Die Lage
  ergibt sich deshalb aus der Leserichtung der Zeilen im Bild (vom ersten zum letzten Zeichen); bei unklarer
  Richtung werden die Lagen verglichen. Eine gedrehte Seite wird aufrecht erneut gelesen, damit Zeilenfolge und
  Titel stimmen. Unter `Daten/Ansicht/` entsteht eine aufrechte Ansichtsfassung (einseitige Bilder als JPEG, sonst
  PDF). Das Original bleibt unverändert und ist über „Original ungedreht“ erreichbar. Schemaversion 8 lässt
  vorhandene Scans einmalig im Hintergrund neu prüfen; scheitert das, bleibt der bisherige Text erhalten.
- 0.30.0: **Daten auf dem NAS** für Mac und iPad. Netzbetrieb über `DOCUMANAGER_ADRESSE`/`DOCUMANAGER_PASSWORT`
  (Anmeldeseite, Sitzungs-Cookie 30 Tage, ohne Passwort kein Start). Auf dem NAS (`docker-compose.yml`,
  `python:3.12-slim`) werden Texterkennung, Vorschaubilder, Scannen, Apple-Mail-Abruf und Mail-Entwürfe als
  Aufträge an den Mac-Helfer (`mac_helfer.py`) gereicht, der das NAS alle 2 s abfragt. Der Mac verbindet sich
  unter Einstellungen → „Daten auf dem NAS“ (`Daten/nas.json`, 0600); der Starter öffnet dann das Programmfenster
  mit der NAS-Adresse. Anleitung: `docs/NAS_EINRICHTEN.md`.
- 0.30.1: **Versand erfassen** ohne erneute Adresseingabe: vorgewählt ist die Anschrift (bzw. E-Mail) aus dem Brief,
  sonst die Adressbuch-Anschrift; das Freitextfeld ist optional, ein leerer Empfänger ändert nur den Status.
  **Druck immer DIN A4**: Das Programmfenster setzt Papier `iso-a4` statt des System-Standardpapiers (oft US-Letter).
- 0.30.2: **Neuer Brief übernimmt den Empfänger aus dem vorigen Brief** des Vorgangs (Anschriftenblock, Kontakt,
  „Ihr Zeichen“, E-Mail-Adresse), mit Hinweis „aus dem Brief vom …“. Ausnahme: Eine Antwort auf ein Schreiben
  eines anderen Kontakts geht an dessen Anschrift.
- 0.30.3: **DIN A4 zuverlässig**: Das Programmfenster sucht beim gewählten Drucker dessen A4-Papier
  (`PMPrinterGetPaperList`, 210 × 297 mm) und setzt es als Seitenformat, auch als Standard des Programms; ein
  bloßer Papiername fiel bei manchen Treibern auf US-Letter/Legal zurück. Beim Zusammenfügen von Dokumenten
  werden Seiten in US-Letter/Legal u. Ä. auf A4 eingepasst. Druck aus dem Browser: `@page{size:A4}`.
- 0.30.4: **Keine leere Folgeseite** bei gut gefüllten einseitigen Briefen: Im Druck entfallen der untere
  Innenabstand des Blatts (20 mm) und der Abstand nach dem letzten Absatz; den unteren Rand setzt `@page`.
  Druck und Vorschau verteilen damit gleich (Seite 1: 100–279 mm).
- 0.30.5: **Druckdialog auf Deutsch**: Das Programmpaket ist deutsch lokalisiert (`CFBundleDevelopmentRegion de`,
  `de.lproj`). Ohne diese Angabe zeigte macOS den Druckdialog englisch und mit US-Voreinstellungen (Papier
  Letter). Der Dialog zeigt Papierformat, Ausrichtung und Vorschau; das Fenster wird zusätzlich gegen
  ApplicationServices gelinkt (Papierliste des Druckers).
- 0.30.6: **Druck aus der Briefvorschau** öffnet den Brief allein in einem eigenen Fenster (vorher druckte das
  Programmfenster die ganze Akte). **Eigene Briefe zählen als Dokumente**: Vorgangsliste „0 Dokumente · 2 Briefe“,
  Reiter „Dokumente“ mit den Briefen (Öffnen, Drucken oder PDF). Kästchen in Dialogen stehen wieder links neben
  dem Text; Anlagen und Versandoptionen im Briefdialog übersichtlich gruppiert. Titel ohne `**`-Fettmarken.
- 0.30.7: **Gedruckt = versendet**: „Nach dem Speichern drucken“ erfasst den Brief zugleich als per Post versendet.
  Ein versendeter Entwurf erscheint nicht mehr eigens in der Chronik; es bleibt der Eintrag „Versendet“ mit
  demselben Brief. Skript und Stil werden mit Versionskennung geladen (`?v=…`), damit das Programmfenster nach
  einem Update nicht die alte Darstellung zeigt.
- 0.30.8: **Rücklöschtaste (⌫) blättert nie zurück**, auch nicht in Briefvorschau, PDF-Ansicht oder Druckfenster:
  Das Programmfenster sperrt die Taste außerhalb von Eingabefeldern in jedem Rahmen, schaltet WebKits
  Zurück-Belegung ab und lässt keine Zurück-/Vor-Navigation zu.
- 0.31.0: **Brief duplizieren**: Ein versendeter Brief lässt sich als neuer Entwurf kopieren (Text, Empfänger,
  Kontakt, Bezug, Anlagen, Teilvorgänge; Briefdatum heute) und gleich bearbeiten (`POST /api/eintraege/{id}/duplizieren`).
  **Druck wie aus der Vorschau-App**: Das Programmfenster erzeugt zuerst eine A4-PDF und druckt diese über PDFKit
  mit den normalen Rändern des Druckers. Der direkte Druck der Webansicht (randlos, eigene Seitenmaße) meldete
  der Drucker als falsches Papierformat. Rückfall auf den direkten Druck, falls die PDF nicht entsteht.
- 0.32.0: **Dokumente begradigen und drucken** (PDF und Bilder). „Begradigen“ misst die Schräglage jeder Seite
  automatisch (Zeilenprofil) und zeigt eine Vorschau mit Hilfslinien; die Neigung lässt sich je Seite von Hand
  (±15°, 0,1°-Schritte) oder für alle Seiten setzen. Gespeichert wird eine begradigte Ansichtsfassung
  `Ansicht/<sha256>.begradigt.(pdf|jpg|png)` – das Original bleibt unverändert, „Original wiederherstellen“ verwirft
  sie. Ungeneigte PDF-Seiten werden unverändert übernommen. Anzeige, Kombinieren und Druck nutzen die begradigte
  Fassung (`?fassung=ansicht` bzw. `?fassung=original` umgehen sie). „Drucken“ bringt das Dokument auf DIN A4 und
  druckt es im Programmfenster über PDFKit (wie die Vorschau-App), im Browser über den Druckdialog.
- 0.33.0: **Optimierung im Begradigen-Dialog**: Kontrast „Schrift optimiert (Graustufen)“ oder „Schwarzweiß“
  (Papier wird weiß, Schrift dunkel; Grenzen aus dem Helligkeitshistogramm der Seite) und **Ränder beschneiden** –
  automatisch für alle Seiten (Inhaltsbereich mit schmalem Saum; dunkle Scannerkanten, die vom Bildrand ausgehen,
  zählen nicht als Inhalt) oder je Seite mit der Maus aufgezogen. „Für alle Seiten“ übernimmt Neigung und
  Beschnitt. Gespeichert wird weiter nur eine Ansichtsfassung; das Original bleibt unverändert.

Die Trennung zwischen „Vorgänge“ (echte Daten) und „Beispiele“ (Demo) entfällt. Die Ansichten aus dem
Prototyp arbeiten mit echten Daten: Übersicht, Posteingang, Vorgangsakte mit Chronik und Vorschau,
Fristen, Adressbuch, Chat-Notizen, Papierkorb, Einstellungen.

## Etappe 4 · Restfunktionen aus dem Konzept

- Datensicherung zeitgesteuert und auf externes Ziel (NAS, Datenträger)
- E-Mail-Import per .eml-Datei (zusätzlich zu Apple Mail)
- Kalender-Abo (iCal) für Fristen bei geschlossener Anwendung
