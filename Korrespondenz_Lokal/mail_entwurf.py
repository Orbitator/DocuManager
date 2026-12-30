"""Brief als E-Mail-Entwurf in Apple Mail öffnen (Betreff, Brieftext, Anlagen). Gesendet wird in Mail selbst.

Die Werte gehen als Argumente an das AppleScript (nicht in den Skripttext eingesetzt), damit Anführungszeichen oder
Sonderzeichen im Brief nichts am Skript verändern können.
"""
import re
import shutil
import subprocess
from pathlib import Path

from export import sicherer_name

SKRIPT = """on run argv
  set betreff to item 1 of argv
  set inhalt to item 2 of argv
  set empfaenger to item 3 of argv
  tell application "Mail"
    set nachricht to make new outgoing message with properties {subject:betreff, content:inhalt & return & return, visible:true}
    tell nachricht
      if empfaenger is not "" then make new to recipient at end of to recipients with properties {address:empfaenger}
      repeat with i from 4 to count of argv
        make new attachment with properties {file name:(POSIX file (item i of argv))} at after the last paragraph
      end repeat
    end tell
    activate
  end tell
end run
"""

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def mailtext(brieftext, absender_zeilen=()):
    """Brieftext für die E-Mail: **fett** als Klartext, unter dem Namen die Anschrift des Absenders."""
    text = re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"\1", brieftext or "", flags=re.S).strip()
    rest = [z for z in absender_zeilen[1:] if z.strip()]
    return text + ("\n" + "\n".join(rest) if rest else "")


class MailEntwurf:
    def __init__(self, store, runner=None):
        self.store = store
        self.runner = runner or self._osascript

    def oeffnen(self, betreff, text, an="", dokument_ids=(), absender_zeilen=(), pdf=None, pdf_name="Brief"):
        an = (an or "").strip()
        if an and not EMAIL.match(an):
            raise ValueError("Bitte eine gültige E-Mail-Adresse angeben.")
        if not (text or "").strip():
            raise ValueError("Der Brieftext ist leer.")
        ordner = self.store.data / "Laufzeit" / "Mail"
        if ordner.exists():
            shutil.rmtree(ordner, ignore_errors=True)
        ordner.mkdir(parents=True, exist_ok=True)
        anlagen = []
        if pdf:  # der Brief selbst als PDF (im Browser erzeugt), als erster Anhang
            import base64
            inhalt = base64.b64decode(pdf, validate=True)
            if not inhalt.startswith(b"%PDF") or len(inhalt) > 20_000_000:
                raise ValueError("Das Brief-PDF ist ungültig.")
            ziel = ordner / (sicherer_name(pdf_name or "Brief")[:80] + ".pdf")
            ziel.write_bytes(inhalt)
            anlagen.append(str(ziel))
        for dok in dokument_ids or ():
            row = self.store.document(int(dok))
            quelle = self.store.uploads / row["dateipfad"]
            if quelle.is_file():
                ziel = ordner / (sicherer_name(row["titel"])[:100] + Path(row["dateipfad"]).suffix)
                shutil.copyfile(quelle, ziel)
                anlagen.append(str(ziel))
        self.runner([str(betreff or "").strip(), mailtext(text, list(absender_zeilen)), an, *anlagen])
        return {"ok": True, "anlagen": len(anlagen)}

    def _osascript(self, argumente):
        if not Path("/usr/bin/osascript").exists():
            raise ValueError("E-Mail-Entwürfe in Apple Mail gibt es nur auf dem Mac.")
        run = subprocess.run(["/usr/bin/osascript", "-", *argumente], input=SKRIPT.encode("utf-8"),
                             capture_output=True, timeout=60)
        if run.returncode != 0:
            fehler = run.stderr.decode("utf-8", "replace")
            if "-1743" in fehler or "not allowed" in fehler.lower() or "nicht erlaubt" in fehler.lower():
                raise ValueError("DocuManager darf Mail nicht steuern: Systemeinstellungen → Datenschutz & Sicherheit → "
                                 "Automation → DocuManager/Terminal → „Mail“ einschalten.")
            raise ValueError(f"Mail-Entwurf konnte nicht erstellt werden: {fehler.strip()[:200]}")


def test_mail_entwurf(store):
    aufrufe = []
    me = MailEntwurf(store, runner=aufrufe.append)
    v = store.create_case("Mailtest", store.groups()[0], "")
    d, _ = store.import_document(v, "Beleg.pdf", b"%PDF-1.4\nBeleg")
    r = me.oeffnen("Widerspruch \"Rechnung\"", "Sehr geehrte Damen und Herren,\n\n**ich widerspreche**.\n\nMit freundlichen Grüßen\n\nA. Muster",
                   "info@beispiel.de", [d], ["A. Muster", "Lindenweg 4", "50733 Köln"])
    argv = aufrufe[-1]
    assert r["anlagen"] == 1 and argv[0] == 'Widerspruch "Rechnung"' and argv[2] == "info@beispiel.de"
    assert "ich widerspreche." in argv[1] and "**" not in argv[1] and argv[1].endswith("A. Muster\nLindenweg 4\n50733 Köln")
    assert argv[3].endswith(".pdf") and Path(argv[3]).read_bytes().startswith(b"%PDF")
    import base64
    me.oeffnen("Brief", "Text", "", [d], [], base64.b64encode(b"%PDF-1.7\nBrief").decode(), "Widerspruch Kfz")
    assert aufrufe[-1][3].endswith("Widerspruch Kfz.pdf") and len(aufrufe[-1]) == 5
    try:
        me.oeffnen("x", "y", "keine-adresse")
        raise AssertionError("ungültige Adresse muss abgelehnt werden")
    except ValueError:
        pass
