"""Mac-Helfer für den NAS-Betrieb: erledigt am Mac, was nur macOS kann, und liefert die Ergebnisse an das NAS.

- Texterkennung (Apple Vision/PDFKit über den OCR-Helfer) für Dokumente, die auf dem NAS warten
- Vorschaubilder (sips/Quick Look) für Dokumente ohne Bild
- Aufträge aus der Oberfläche: Scannen, E-Mails aus Apple Mail holen, E-Mail-Entwurf in Mail, Scan-Ordner öffnen
- Überwachter Scan-Ordner „~/DocuManager Scans“: neue Dateien gehen in den Posteingang des NAS

Zugangsdaten stehen in Daten/nas.json ({"url": "http://<NAS>:8765", "passwort": "…"}), angelegt unter Einstellungen →
NAS. Gestartet vom Programm DocuManager; läuft, bis der Mac abgemeldet wird (eine Instanz, gesichert über eine Sperrdatei).
"""
import base64
import fcntl
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATEN = ROOT / "Daten"
sys.path.insert(0, str(ROOT))
import app  # noqa: E402  (Helfer bauen, Scan-Ordner, Mindestversion)
from export import sicherer_name  # noqa: E402
from mail_entwurf import SKRIPT as MAIL_SKRIPT, mailtext  # noqa: E402
from mail_import import JXA, MAX_JE_ABRUF  # noqa: E402

log = logging.getLogger("mac-helfer")
OCR_ZEIT = 150


class Nas:
    def __init__(self, url, passwort):
        self.url = url.rstrip("/")
        self.passwort = passwort
        self.oeffner = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def rufe(self, pfad, daten=None, roh=None, art="application/json", kopf=None, zeit=120):
        if daten is not None:
            roh = json.dumps(daten).encode("utf-8")
        req = urllib.request.Request(self.url + pfad, data=roh, method="POST" if roh is not None else "GET",
                                     headers={"X-Passwort": self.passwort, "X-Korrespondenz": "lokal", "Content-Type": art, **(kopf or {})})
        with self.oeffner.open(req, timeout=zeit) as res:
            inhalt = res.read()
        return json.loads(inhalt) if res.headers.get("Content-Type", "").startswith("application/json") else inhalt


# --- Texterkennung und Vorschaubilder ---------------------------------------------------------------------------
def texterkennung(nas, ocr):
    for dok in nas.rufe("/api/helfer/ocr").get("dokumente", []):
        with tempfile.TemporaryDirectory() as tmp:
            datei = Path(tmp) / ("original" + dok["endung"])
            datei.write_bytes(nas.rufe(f"/api/documents/{dok['id']}/original?fassung=original", zeit=300))
            ansicht = Path(tmp) / "ansicht"
            ergebnis = {"pages": [], "status": "Texterkennung fehlgeschlagen", "error": None}
            try:
                lauf = subprocess.run([str(ocr), "pdf" if dok["endung"] == ".pdf" else "image", str(datei), str(ansicht)],
                                      check=True, capture_output=True, timeout=OCR_ZEIT)
                antwort = json.loads(lauf.stdout)
                seiten, probleme = antwort["pages"], "; ".join(map(str, antwort.get("issues") or []))[:2000] or None
                ergebnis.update(pages=seiten, error=probleme, status=(
                    "Kein Text erkannt" if not seiten else "Text teilweise erkannt" if probleme else
                    "OCR abgeschlossen" if any(p["method"] == "ocr" for p in seiten) else "PDF-Text übernommen"))
                if ansicht.is_file() and ansicht.stat().st_size and any(p.get("rotation") for p in seiten):
                    ergebnis["ansicht"] = base64.b64encode(ansicht.read_bytes()).decode()
            except subprocess.CalledProcessError as fehler:
                detail = fehler.stderr.decode("utf-8", "replace").strip()[-2000:]
                ergebnis.update(error=detail, status="Texterkennung übersprungen: mehr als 40 Seiten" if "tooManyPages" in detail
                                else "Texterkennung fehlgeschlagen")
            except subprocess.TimeoutExpired:
                ergebnis["error"] = f"Zeitüberschreitung nach {OCR_ZEIT} Sekunden."
            except (OSError, ValueError, KeyError) as fehler:
                ergebnis["error"] = f"{type(fehler).__name__}: {fehler}"
            nas.rufe(f"/api/helfer/ocr/{dok['id']}", ergebnis, zeit=300)
            log.info("Texterkennung Dokument %s: %s", dok["id"], ergebnis["status"])


def vorschaubilder(nas):
    for dok in nas.rufe("/api/helfer/vorschau").get("dokumente", [])[:20]:
        with tempfile.TemporaryDirectory() as tmp:
            datei = Path(tmp) / ("original" + dok["endung"])
            datei.write_bytes(nas.rufe(f"/api/documents/{dok['id']}/original?fassung=original", zeit=300))
            ziel = Path(tmp) / "vorschau.jpg"
            try:
                if dok["endung"] == ".docx":
                    subprocess.run(["/usr/bin/qlmanage", "-t", "-s", "520", "-o", tmp, str(datei)], capture_output=True, timeout=60)
                    bild = next(Path(tmp).glob("*.png"), None)
                    if not bild:
                        continue
                    datei = bild
                befehl = ["/usr/bin/sips", "-s", "format", "jpeg", "-s", "formatOptions", "70", "-Z", "520"]
                if dok["drehung"]:
                    befehl += ["-r", str(dok["drehung"])]
                subprocess.run(befehl + [str(datei), "--out", str(ziel)], capture_output=True, timeout=60, check=True)
                nas.rufe(f"/api/helfer/vorschau/{dok['id']}/{dok['drehung']}", roh=ziel.read_bytes(), art="image/jpeg")
            except (subprocess.SubprocessError, OSError) as fehler:
                log.warning("Vorschaubild %s: %s", dok["id"], fehler)


# --- Aufträge aus der Oberfläche ---------------------------------------------------------------------------------
def mail_holen(nas):
    info = nas.rufe("/api/helfer/mail-bekannt")
    with tempfile.TemporaryDirectory() as tmp:
        bekannt, skript = Path(tmp) / "bekannt.json", Path(tmp) / "mail.js"
        bekannt.write_text(json.dumps(sorted(info["bekannt"])), encoding="utf-8")
        skript.write_text(JXA, encoding="utf-8")
        for _ in range(10):  # bis alle markierten E-Mails übernommen sind (je Abruf höchstens MAX_JE_ABRUF)
            lauf = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", str(skript), str(bekannt), str(info["markierung"]),
                                   str(MAX_JE_ABRUF)], capture_output=True, timeout=300)
            if lauf.returncode != 0:
                log.warning("Apple Mail: %s", lauf.stderr.decode("utf-8", "replace")[-500:])
                return
            ergebnis = json.loads(lauf.stdout)
            antwort = nas.rufe("/api/helfer/mail", ergebnis, zeit=600)
            log.info("E-Mails übernommen: %s neu", antwort.get("neu"))
            if not ergebnis.get("more"):
                return
            bekannt.write_text(json.dumps(sorted(set(info["bekannt"]) | {m["id"] for m in ergebnis.get("messages", [])})),
                               encoding="utf-8")


def mail_entwurf(nas, daten):
    ordner = DATEN / "Laufzeit" / "Mail"
    shutil.rmtree(ordner, ignore_errors=True)
    ordner.mkdir(parents=True, exist_ok=True)
    anlagen = []
    if daten.get("pdf"):
        ziel = ordner / (sicherer_name(daten.get("pdf_name") or "Brief")[:80] + ".pdf")
        ziel.write_bytes(base64.b64decode(daten["pdf"]))
        anlagen.append(str(ziel))
    for dok in daten.get("dokument_ids") or []:
        inhalt = nas.rufe(f"/api/documents/{int(dok)}/original?fassung=original", zeit=300)
        ziel = ordner / f"Anlage {len(anlagen) + 1}.pdf"
        if not inhalt.startswith(b"%PDF"):
            ziel = ziel.with_suffix(".jpg" if inhalt.startswith(b"\xff\xd8") else ".png" if inhalt.startswith(b"\x89PNG") else ".dat")
        ziel.write_bytes(inhalt)
        anlagen.append(str(ziel))
    text = mailtext(daten.get("text") or "", (daten.get("absender") or "").splitlines())
    subprocess.run(["/usr/bin/osascript", "-", str(daten.get("betreff") or ""), text, str(daten.get("an") or ""), *anlagen],
                   input=MAIL_SKRIPT.encode("utf-8"), capture_output=True, timeout=60)


def scannen(direkt):
    binary = app.build_scanner()
    if not binary:
        log.warning("Scan-Helfer nicht verfügbar.")
        return
    zwischen = app.SCAN_ZWISCHEN
    zwischen.mkdir(parents=True, exist_ok=True)
    ordner = Path(tempfile.mkdtemp(prefix="Scan-", dir=zwischen))
    ordner.chmod(0o755)
    # Fertige Scans legt der Scan-Helfer in den überwachten Ordner (SCAN_ORDNER); von dort gehen sie ans NAS.
    subprocess.Popen([str(binary), str(ordner), str(app.SCAN_ORDNER), str(DATEN / "scanner.json"),
                      "direkt" if direkt else "dialog"], stdin=subprocess.DEVNULL,
                     stdout=open(DATEN / "Logs" / "scanner.log", "ab"), stderr=subprocess.STDOUT)


def scan_ordner(nas, groessen):
    """Neue, fertig geschriebene Dateien aus ~/DocuManager Scans in den Posteingang des NAS."""
    ordner = app.SCAN_ORDNER
    ordner.mkdir(parents=True, exist_ok=True)
    for datei in sorted(ordner.iterdir()):
        if not datei.is_file() or datei.name.startswith(".") or datei.suffix.lower() not in app.TYPES:
            continue
        groesse = datei.stat().st_size
        if groessen.get(datei) != groesse:  # schreibt noch: beim nächsten Durchlauf erneut prüfen
            groessen[datei] = groesse
            continue
        ziel = ordner / "Übernommen"
        try:
            nas.rufe("/api/posteingang/dokumente", roh=datei.read_bytes(), art="application/octet-stream",
                     kopf={"X-Dateiname": urllib.request.quote(datei.name)}, zeit=600)
        except urllib.error.HTTPError as fehler:
            log.warning("Scan %s nicht übernommen: %s", datei.name, fehler)
            ziel = ordner / "Nicht übernommen"
        ziel.mkdir(exist_ok=True)
        datei.replace(ziel / (datei.name if not (ziel / datei.name).exists() else f"{datei.stem} {time.strftime('%H%M%S')}{datei.suffix}"))
        groessen.pop(datei, None)


def auftraege(nas):
    for a in nas.rufe("/api/helfer/auftraege").get("auftraege", []):
        art = a.get("art")
        log.info("Auftrag: %s", art)
        if art == "scan":
            scannen(a.get("direkt"))
        elif art == "mail":
            mail_holen(nas)
        elif art == "mailentwurf":
            mail_entwurf(nas, a.get("daten") or {})
        elif art == "scanordner":
            app.SCAN_ORDNER.mkdir(parents=True, exist_ok=True)
            subprocess.Popen(["/usr/bin/open", str(app.SCAN_ORDNER)])


def main():
    (DATEN / "Logs").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=DATEN / "Logs" / "mac_helfer.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    (DATEN / "Laufzeit").mkdir(parents=True, exist_ok=True)
    sperre = open(DATEN / "Laufzeit" / "mac_helfer.lock", "w")
    try:
        fcntl.flock(sperre, fcntl.LOCK_EX | fcntl.LOCK_NB)  # nur ein Helfer je Mac
    except OSError:
        return
    konfig = json.loads((DATEN / "nas.json").read_text(encoding="utf-8"))
    nas = Nas(konfig["url"], konfig.get("passwort") or "")
    ocr = app.build_ocr()
    log.info("Mac-Helfer gestartet für %s (Texterkennung %s)", nas.url, "bereit" if ocr else "nicht verfügbar")
    groessen, zaehler = {}, 0
    while True:
        try:
            auftraege(nas)
            scan_ordner(nas, groessen)
            if zaehler % 3 == 0 and ocr:
                texterkennung(nas, ocr)
            if zaehler % 20 == 0:
                vorschaubilder(nas)
        except (urllib.error.URLError, OSError, ValueError) as fehler:
            log.warning("NAS nicht erreichbar oder Fehler: %s", fehler)
            time.sleep(10)
        zaehler += 1
        time.sleep(2)


if __name__ == "__main__":
    main()
