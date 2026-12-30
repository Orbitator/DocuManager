# DocuManager auf dem NAS (UGREEN DXP2800)

Die Daten liegen danach auf dem NAS. Mac und iPad greifen im Heimnetz darauf zu.
Der Mac übernimmt weiterhin Texterkennung, Scannen, das Holen aus Apple Mail und E-Mail-Entwürfe,
solange er eingeschaltet ist und DocuManager dort läuft.

NAS im Heimnetz: `192.168.178.178`, Adresse von DocuManager danach: **http://192.168.178.178:8765**

## 1. Daten auf dem Mac sichern

1. DocuManager auf dem Mac öffnen → **Einstellungen** → **Datensicherung** → **Sicherung erstellen**.
2. Die ZIP-Datei an einem Ort ablegen, den Sie wiederfinden (z. B. Schreibtisch).

## 2. Programm auf das NAS kopieren

1. Im Finder: **Gehe zu → Mit Server verbinden …** (⌘K) → `smb://192.168.178.178/UserFolder` → mit dem NAS-Konto anmelden.
2. Dort einen Ordner **DocuManager** anlegen.
3. Den Inhalt des Ordners `~/DocuManager` vom Mac hineinkopieren, **aber ohne den Ordner „Daten“**.
   (Die Daten kommen in Schritt 5 über die Sicherung, nicht als Ordnerkopie: eine offene Datenbank
   lässt sich nicht sicher kopieren.)
4. Im Ordner DocuManager auf dem NAS mit TextEdit (Format → In reinen Text umwandeln) eine Datei
   **nas_passwort.env** mit genau einer Zeile anlegen:
   ```
   DOCUMANAGER_PASSWORT=IhrEigenesPasswort
   ```
   Dieses Passwort fragen iPad und Mac später ab. Ohne diese Datei startet DocuManager auf dem NAS nicht.

## 3. Container in UGOS starten

1. UGOS im Browser öffnen → App **Docker** → **Projekt** → **Erstellen**.
2. Projektname: `documanager`. Speicherpfad: `UserFolder/DocuManager` (dort liegt die `docker-compose.yml`).
3. UGOS übernimmt den Inhalt der vorhandenen `docker-compose.yml`. **Bereitstellen / Jetzt starten**.
4. Nach etwa einer Minute im Browser des Mac `http://192.168.178.178:8765` öffnen.
   Erwartet: die Anmeldeseite von DocuManager.

Alternativ per SSH (`ssh admin_nas@192.168.178.178`):
```
cd /volume4/UserFolder/DocuManager && sudo docker compose up -d
```

## 4. Daten auf das NAS übertragen

1. Auf `http://192.168.178.178:8765` mit dem Passwort anmelden.
2. **Einstellungen** → **Datensicherung** → **Sicherung wiederherstellen …** → die ZIP aus Schritt 1 wählen.
3. Prüfen: Vorgänge, Dokumente und Fristen sind vollständig da.

## 5. Mac mit dem NAS verbinden

1. DocuManager auf dem Mac öffnen (noch die lokale Fassung) → **Einstellungen** → **Daten auf dem NAS**.
2. Adresse `http://192.168.178.178:8765` und das Passwort eintragen → **Verbindung prüfen und speichern**.
3. DocuManager beenden (⌘Q) und neu starten. Das Fenster zeigt jetzt die Daten vom NAS.
   Im Hintergrund läuft der Mac-Helfer (Protokoll: `~/DocuManager/Daten/Logs/mac_helfer.log`).

Die lokalen Daten auf dem Mac bleiben unverändert liegen, werden aber nicht mehr benutzt.
Zurück zum Mac-Betrieb: auf dem NAS-Fenster ist der Punkt nicht sichtbar. Dazu die Datei
`~/DocuManager/Daten/nas.json` löschen und DocuManager neu starten.

## 6. iPad einrichten

1. Safari → `http://192.168.178.178:8765` → anmelden (die Anmeldung gilt 30 Tage).
2. Teilen-Symbol → **Zum Home-Bildschirm**. DocuManager öffnet sich dann wie eine App ohne Safari-Leisten.

Auf dem iPad gehen: Vorgänge und Dokumente ansehen und bearbeiten, Fristen, Briefe verfassen, KI-Analyse
und Entwürfe (laufen über das NAS), Dokumente hochladen. Scannen, Apple-Mail-Abruf und Mail-Entwürfe werden
an den Mac weitergereicht. Hochgeladene Dokumente bekommen ihren Text, sobald der Mac läuft.

## Grenzen

- Nur im Heimnetz und ohne Verschlüsselung (HTTP). Nicht ins Internet freigeben.
- Ohne eingeschalteten Mac keine Texterkennung, kein Scan, kein Mail-Abruf. Alles andere geht.
- Updates: neue Programmdateien in den NAS-Ordner kopieren (ohne „Daten“, `nas_passwort.env` behalten),
  dann in UGOS das Projekt **neu starten**.
