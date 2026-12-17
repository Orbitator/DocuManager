"""Analyse und Textvorschläge mit Claude (Anthropic) für Dokumente und Vorgänge.

Aufruf der Claude-Schnittstelle per HTTP mit der Standardbibliothek (das Projekt nutzt keine Fremdpakete).
Der Zugangsschlüssel liegt in Daten/claude_schluessel (nur für den Benutzer lesbar) und bewusst nicht in der
Datenbank, damit er nicht in Datensicherungen landet. Übertragen wird nur, was der Anwender anfragt: der Text des
gewählten Dokuments und eine knappe Übersicht des Vorgangs.
"""
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

from akte import EINSCHAETZUNG

API = "https://api.anthropic.com/v1/messages"
MODELL = "claude-opus-5-5"  # gründlichste Stufe
# Stufen: Modell, Preise in $ je Million Token (Eingabe, Ausgabe, Cache lesen, Cache schreiben 5 Min.)
STUFEN = {
    "sparsam": {"modell": "claude-haiku-5-5", "name": "Sparsam", "preise": (0.10, 0.50, 0.01, 0.125, 0.20)},
    "ausgewogen": {"modell": "claude-sonnet-5-5", "name": "Ausgewogen", "preise": (2.0, 10.0, 0.10, 2.50, 4.0)},
    "gruendlich": {"modell": MODELL, "name": "Gründlich", "preise": (4.0, 20.0, 0.20, 5.0, 8.0)},
}
STANDARD_STUFE = "gruendlich"
# Denktiefe je Aufgabe: einfache Aufgaben knapp, Bewertung gründlich (Denken kostet Ausgabe-Token)
# Einheitlich „medium“: ein Wechsel der Denktiefe zwischen Anfragen kann den Zwischenspeicher ungültig machen.
AUFWAND = {"zusammenfassen": "medium", "fristen": "medium", "frage": "medium", "pruefen": "medium", "bewerten": "medium",
           "antwort": "medium", "schreiben": "medium", "ueberarbeiten": "medium"}
API_VERSION = "2026-10-21"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
DIAGNOSE_BETA = "cache-diagnosis-2026-04-07"  # meldet, warum der Zwischenspeicher nicht getroffen wurde  # bei Ablehnung durch Sicherheitsfilter automatisch Ersatzmodell
MAX_KONTEXT = 600_000  # Zeichen Aktentext je Anfrage (rund 150 000 Token); darüber wird gekürzt
KURZFASSUNG = 3000  # so viel bleibt von einem älteren fremden Dokument, wenn gekürzt werden muss

SYSTEM = """Du unterstützt eine Privatperson bzw. einen Kleinunternehmer in Deutschland bei der Bearbeitung von
Korrespondenz (Behörden, Gerichte, Versicherungen, Vermieter, Firmen). Antworte auf Deutsch, sachlich und knapp.
Einschätzungen von dritter Seite (Anwalt, Beratungsstelle, Behörde, andere KI) sind in der Chronik als
„EINSCHÄTZUNG VON DRITTER SEITE“ gekennzeichnet: Beziehe sie ausdrücklich ein, prüfe sie am Sachverhalt und begründe,
wo du abweichst. Grundlage ist die mitgelieferte, vollständige Akte des Vorgangs in zeitlicher Reihenfolge – eingegangene Schreiben,
meine eigenen versendeten Schreiben und Entwürfe, Notizen und Telefonate. Lies sie ganz, bevor du antwortest, und
beziehe den bisherigen Verlauf immer ein. Eigene Schreiben sind verbindlich: Was ich dort erklärt, zugesagt oder
bestritten habe, gilt fort, außer ich sage etwas anderes. Nenne Fundstellen (Eintrag, Datum) und kennzeichne Annahmen.
Fristen immer mit Datum nennen. Bei rechtlichen Fragen: Einschätzung geben, aber auf Grenzen hinweisen, wo eine
Fachberatung sinnvoll ist. Briefe schreibst du nach DIN 5008, höflich und bestimmt, ohne Floskeln."""

AUFGABEN = {
    "zusammenfassen": "Fasse das Schreiben zusammen: Wer schreibt, worum geht es, was wird verlangt, bis wann? "
                      "Danach in einer Liste die wichtigsten Punkte und Beträge.",
    "pruefen": "Prüfe das Schreiben kritisch: Ist die Forderung bzw. das Anliegen nachvollziehbar und berechtigt? "
               "Gibt es Widersprüche zu den übrigen Unterlagen des Vorgangs, fehlende Angaben oder Fehler? "
               "Welche Möglichkeiten habe ich, und was empfiehlst du?",
    "fristen": "Welche Fristen, Termine und Handlungspflichten ergeben sich aus dem Schreiben? Liste sie mit Datum, "
               "Fundstelle und was jeweils zu tun ist.",
    "antwort": "Entwirf ein Antwortschreiben auf das gewählte Schreiben. Berücksichtige den gesamten bisherigen "
               "Schriftverkehr der Akte: Beziehe dich auf frühere Schreiben mit Datum, bleibe bei dem, was ich bereits "
               "geschrieben habe (keine Widersprüche, keine Wiederholung bereits beantworteter Punkte), und greife "
               "offene Punkte aus früheren Schreiben auf. Nenne in den Hinweisen, auf welche früheren Schreiben du dich stützt.",
}

AUFGABEN["schreiben"] = ("Entwirf ein neues Schreiben in diesem Vorgang an den unten genannten Empfänger, passend zum "
                         "Stand der Akte. Berücksichtige den gesamten bisherigen Schriftverkehr, beziehe dich auf frühere "
                         "Schreiben mit Datum und bleibe bei dem, was ich bereits geschrieben habe.")
AUFGABEN["ueberarbeiten"] = ("Überarbeite meinen Briefentwurf: sprachlich klar, höflich und bestimmt, sachlich richtig im "
                             "Abgleich mit der Akte (Daten, Beträge, Aktenzeichen, frühere Schreiben). Behalte meine Aussagen "
                             "und Absicht bei, ergänze Fehlendes und fülle Platzhalter, wo die Akte die Angabe enthält. In den "
                             "Hinweisen nenne kurz, was du geändert hast.")
BRIEF_AUFGABEN = ("antwort", "schreiben", "ueberarbeiten")
AUFGABEN["bewerten"] = (
    "Analysiere das gewählte Schreiben und bewerte es rechtlich vor dem Hintergrund der ganzen Akte, bevor ich antworte. "
    "Prüfe nach deutschem Recht (Normen nennen, wo einschlägig, z. B. BGB, ZPO, VwVfG, AO, VVG): Ist die Forderung bzw. "
    "das Anliegen dem Grunde und der Höhe nach berechtigt? Stimmen Daten, Beträge und Aktenzeichen mit der Akte überein? "
    "Fristen (mit Datum und Folge bei Versäumnis), Form- und Zustellungsfragen, Verjährung, Beweislage, Widersprüche zu "
    "früheren Schreiben. Schlage dann 2 bis 4 sinnvolle Handlungsoptionen vor (z. B. zahlen, widersprechen, Nachweise "
    "anfordern, Ratenzahlung oder Fristverlängerung erbitten, Fachanwalt einschalten) mit Vor- und Nachteilen und "
    "markiere genau eine als empfohlen. Nenne, welche Angaben oder Unterlagen fehlen. Bleibe sachlich und ehrlich, auch "
    "wenn die Gegenseite im Recht ist; die Einschätzung ersetzt keine anwaltliche Beratung.")
_TEXT = {"type": "string"}
BEWERTUNG_SCHEMA = {
    "type": "object",
    "properties": {
        "zusammenfassung": {"type": "string", "description": "Worum es geht, in 2 bis 4 Sätzen"},
        "rechtliche_bewertung": {"type": "string", "description": "Rechtliche Einschätzung mit Begründung und Normen; Absätze durch Leerzeilen"},
        "fristen": {"type": "array", "items": {"type": "object", "properties": {"datum": _TEXT, "was": _TEXT},
                                               "required": ["datum", "was"], "additionalProperties": False}},
        "risiken": {"type": "string", "description": "Was droht, wenn nichts oder das Falsche getan wird"},
        "fehlende_angaben": {"type": "string", "description": "Welche Angaben oder Unterlagen fehlen; leer, wenn nichts fehlt"},
        "optionen": {"type": "array", "items": {"type": "object", "properties": {
            "titel": _TEXT, "beschreibung": _TEXT, "vorteile": _TEXT, "nachteile": _TEXT, "empfohlen": {"type": "boolean"}},
            "required": ["titel", "beschreibung", "vorteile", "nachteile", "empfohlen"], "additionalProperties": False}},
    },
    "required": ["zusammenfassung", "rechtliche_bewertung", "fristen", "risiken", "fehlende_angaben", "optionen"],
    "additionalProperties": False,
}


def bewertung_als_text(b):
    """Lesbare Fassung einer Bewertung (für den Gesprächsverlauf, die Notiz und den Antwortentwurf)."""
    teile = [f"ZUSAMMENFASSUNG\n{b.get('zusammenfassung', '')}", f"RECHTLICHE BEWERTUNG\n{b.get('rechtliche_bewertung', '')}"]
    if b.get("fristen"):
        teile.append("FRISTEN\n" + "\n".join(f"– {f.get('datum', '')}: {f.get('was', '')}" for f in b["fristen"]))
    if b.get("risiken"):
        teile.append(f"RISIKEN\n{b['risiken']}")
    if b.get("fehlende_angaben"):
        teile.append(f"FEHLENDE ANGABEN\n{b['fehlende_angaben']}")
    for i, o in enumerate(b.get("optionen") or [], 1):
        teile.append(f"OPTION {i}{' (empfohlen)' if o.get('empfohlen') else ''}: {o.get('titel', '')}\n{o.get('beschreibung', '')}"
                     f"\nVorteile: {o.get('vorteile', '')}\nNachteile: {o.get('nachteile', '')}")
    return brieftext_saeubern("\n\n".join(teile))

BRIEF_SCHEMA = {
    "type": "object",
    "properties": {
        "betreff": {"type": "string", "description": "Betreffzeile ohne das Wort „Betreff“"},
        "brieftext": {"type": "string", "description": "Druckfertiger Brieftext nach DIN 5008: beginnt mit der Anrede, "
                      "endet mit Grußformel und meinem Namen aus MEINE ANGABEN. Ohne Absender, Anschrift, Datum und "
                      "Betreff (die setzt der Briefbogen). Absätze durch eine Leerzeile getrennt, sonst kein Markdown "
                      "(keine Rauten, keine Listen-Sternchen); Aufzählungen mit „–“. Wichtiges sparsam mit **…** "
                      "hervorheben – das wird fett gedruckt. Platzhalter in eckigen Klammern nur für wirklich "
                      "unbekannte Angaben."},
        "hinweise": {"type": "string", "description": "Kurze Hinweise an den Absender (was zu prüfen/ergänzen ist)"},
    },
    "required": ["betreff", "brieftext", "hinweise"],
    "additionalProperties": False,
}


def brieftext_saeubern(text):
    """Entfernt Markdown-Reste und überzählige Leerzeilen, damit der Text druckfertig im Briefbogen steht."""
    import re
    text = text.replace("\r\n", "\n").replace("__", "")  # **fett** bleibt: der Briefbogen druckt es fett
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^[ \t]*[*•][ \t]+", "– ", text, flags=re.M)
    text = re.sub(r"[ \t]+$", "", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


PRUEF_SCHEMA = {
    "type": "object",
    "properties": {"pruefungen": {"type": "array", "items": {"type": "object", "properties": {
        "vorschrift": {"type": "string", "description": "z. B. „§ 362 BGB“"},
        "ergebnis": {"type": "string", "enum": ["passt", "teilweise", "passt nicht", "unklar"]},
        "begruendung": {"type": "string", "description": "Ein bis zwei Sätze: was die Vorschrift regelt und ob die Aussage davon gedeckt ist"}},
        "required": ["vorschrift", "ergebnis", "begruendung"], "additionalProperties": False}}},
    "required": ["pruefungen"], "additionalProperties": False,
}


_BETRAG = re.compile(r"(?:€|EUR)\s?\d{1,3}(?:\.\d{3})*(?:,\d{2})?|\d{1,3}(?:\.\d{3})*(?:,\d{2}|,-)\s?(?:€|(?:EUR|Euro)\b)")
_DATUM = re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?:19|20)\d{2}\b")
_NUMMERN = re.compile(
    r"\b\d{1,3}\s?[A-Z]{1,3}\s?\d{1,6}/\d{2,4}\b"                              # Aktenzeichen 50 C 184/26
    r"|\b(?:HRB|HRA|VR|GnR|PR)\s?\d{2,7}\b"                                     # Registernummern
    r"|\bDE\d{2}(?:\s?\d{4}){4}\s?\d{2}\b"                                      # IBAN
    r"|\b(?:Rechnungs|Kunden|Vertrags|Versicherungsschein|Steuer|Mitglieds|Auftrags|Schaden|Bestell)"
    r"(?:-?[Nn]ummer|-?[Nn]r\.?)\s*:?\s*[A-Z0-9][A-Z0-9\-/.]{3,}")
_FRIST = re.compile(r"(?:bis zum|bis spätestens|spätestens bis|binnen|innerhalb von)\s"
                    r"(?:\d{1,2}\.\d{1,2}\.\d{2,4}|(?:\d{1,2}\.\s?[A-Za-zä]+\s\d{4})|[^.\n]{3,50})", re.I)



# --- Gemini (Google AI Studio) als zweite direkte KI ---------------------------------------------------------
GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_STANDARD = "gemini-flash-latest"  # wandert mit dem jeweils aktuellen Flash-Modell mit; in den Einstellungen änderbar
# Ausweichmodelle, falls das gewählte nicht (mehr) verfügbar oder gerade überlastet ist
GEMINI_ERSATZ = ("gemini-flash-latest", "gemini-3-flash-preview", "gemini-flash-lite-latest")


class GeminiFehler(ValueError):
    def __init__(self, text, code=None, warten=None):
        super().__init__(text)
        self.code = code
        self.warten = warten  # Sekunden bis zum erneuten Versuch (bei 429 von Google genannt)


def bis_mitternacht_pazifik(jetzt=None):
    """Sekunden bis Mitternacht pazifischer Zeit – dann setzt Google die Tageskontingente zurück (in Deutschland 9 Uhr,
    während der Zeitumstellungswochen 8 Uhr)."""
    from datetime import datetime, timedelta, timezone
    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo("America/Los_Angeles")
    except Exception:  # ohne Zeitzonendaten: pazifische Standardzeit
        zone = timezone(timedelta(hours=-8))
    jetzt = jetzt or datetime.now(timezone.utc)
    lokal = jetzt.astimezone(zone)
    morgen = (lokal + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(60.0, (morgen - lokal).total_seconds())


def gemini_wartezeit(fehler_json, kopf=None):
    """Wartezeit in Sekunden aus einer 429-Antwort.
    1. RetryInfo.retryDelay (z. B. "72943s") bzw. Kopfzeile Retry-After, wenn Google sie nennt.
    2. Sonst aus QuotaFailure: Tagesgrenze („…PerDay…“) → bis Mitternacht pazifischer Zeit; Minutengrenze → 60 s.
    3. Ohne jede Angabe: als Tagesgrenze behandeln (Minutengrenzen nennen ihre Wartezeit in der Regel)."""
    details = (fehler_json.get("error") or {}).get("details") or []
    for d in details:
        wert = str(d.get("retryDelay") or "")
        if re.fullmatch(r"\d+(\.\d+)?s", wert):
            return float(wert[:-1])
    try:
        if kopf:
            return float(kopf)
    except ValueError:
        pass
    kennungen = " ".join(str(v.get("quotaId", "")) + " " + str(v.get("quotaMetric", ""))
                         for d in details for v in d.get("violations") or [])
    if re.search(r"per ?minute", kennungen, re.I):
        return 60.0
    return bis_mitternacht_pazifik()


def dauer(sekunden):
    """„3 Min.“, „1 Std. 5 Min.“, „19 Std. 52 Min.“ (aufgerundet auf volle Minuten)."""
    minuten = max(1, int(-(-sekunden // 60)))
    std, mi = divmod(minuten, 60)
    return f"{std} Std. {mi} Min." if std and mi else f"{std} Std." if std else f"{mi} Min."


def uhrzeit_ab(sekunden):
    """„um 09:14 Uhr (in 19 Std. 52 Min.)“, bei anderem Tag „morgen um …“ bzw. „am TT.MM. um …“."""
    ziel = time.localtime(time.time() + sekunden)
    heute = time.localtime()
    tag = "" if ziel.tm_yday == heute.tm_yday else "morgen " if (ziel.tm_yday - heute.tm_yday) % 366 == 1 else time.strftime("am %d.%m. ", ziel)
    return f"{tag}um {ziel.tm_hour:02d}:{ziel.tm_min:02d} Uhr (in {dauer(sekunden)})"
GEMINI_STOP = {"STOP": "end_turn", "MAX_TOKENS": "max_tokens", "SAFETY": "refusal", "RECITATION": "refusal",
               "BLOCKLIST": "refusal", "PROHIBITED_CONTENT": "refusal", "SPII": "refusal"}


def _schema_gemini(schema):
    """JSON-Schema auf die von Gemini verstandene Teilmenge bringen (ohne additionalProperties)."""
    if isinstance(schema, dict):
        return {k: _schema_gemini(v) for k, v in schema.items() if k != "additionalProperties"}
    if isinstance(schema, list):
        return [_schema_gemini(v) for v in schema]
    return schema


def zu_gemini(anfrage):
    """Dieselbe Anfrage, die Claude bekommt, im Format der Gemini-Schnittstelle."""
    system = anfrage.get("system") or ""
    if isinstance(system, list):
        system = "\n\n".join(b.get("text", "") for b in system)
    inhalt = [{"role": "model" if n["role"] == "assistant" else "user", "parts": [{"text": n["content"]}]}
              for n in anfrage["messages"]]
    konfig = {"maxOutputTokens": anfrage.get("max_tokens", 16000)}
    form = (anfrage.get("output_config") or {}).get("format")
    if form and form.get("type") == "json_schema":
        konfig.update(responseMimeType="application/json", responseSchema=_schema_gemini(form["schema"]))
    return {"systemInstruction": {"parts": [{"text": system}]}, "contents": inhalt, "generationConfig": konfig}


def von_gemini(antwort):
    """Gemini-Antwort in die Form, mit der der übrige Code arbeitet (wie bei Claude)."""
    if (antwort.get("promptFeedback") or {}).get("blockReason"):
        return {"stop_reason": "refusal", "content": [], "usage": {}}
    kandidat = (antwort.get("candidates") or [{}])[0]
    teile = (kandidat.get("content") or {}).get("parts") or []
    text = "".join(t.get("text", "") for t in teile if not t.get("thought"))
    u = antwort.get("usageMetadata") or {}
    gelesen = u.get("cachedContentTokenCount", 0)
    return {"stop_reason": GEMINI_STOP.get(kandidat.get("finishReason"), "end_turn"),
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": max(0, u.get("promptTokenCount", 0) - gelesen), "cache_read_input_tokens": gelesen,
                      "output_tokens": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)}}



# --- Grok (xAI) als Rückfall, wenn das Gemini-Kontingent für alle Modelle erschöpft ist -----------------------
GROK_API = "https://api.x.ai/v1"
GROK_STANDARD = "grok-4"  # in den Einstellungen änderbar (Liste über die Schnittstelle abrufbar)
GROK_STOP = {"stop": "end_turn", "length": "max_tokens", "content_filter": "refusal"}


def zu_grok(anfrage, modell):
    """Dieselbe Anfrage im Format der xAI-Schnittstelle (OpenAI-kompatibel: chat/completions)."""
    system = anfrage.get("system") or ""
    if isinstance(system, list):
        system = "\n\n".join(b.get("text", "") for b in system)
    nachrichten = ([{"role": "system", "content": system}] if system else []) + \
        [{"role": n["role"], "content": n["content"]} for n in anfrage["messages"]]
    daten = {"model": modell, "messages": nachrichten, "max_tokens": anfrage.get("max_tokens", 16000)}
    form = (anfrage.get("output_config") or {}).get("format")
    if form and form.get("type") == "json_schema":
        daten["response_format"] = {"type": "json_schema", "json_schema": {"name": "antwort", "schema": form["schema"], "strict": True}}
    return daten


def von_grok(antwort):
    wahl = (antwort.get("choices") or [{}])[0]
    nachricht = wahl.get("message") or {}
    if nachricht.get("refusal"):
        return {"stop_reason": "refusal", "content": [], "usage": {}}
    u = antwort.get("usage") or {}
    gelesen = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
    return {"stop_reason": GROK_STOP.get(wahl.get("finish_reason"), "end_turn"),
            "content": [{"type": "text", "text": nachricht.get("content") or ""}],
            "usage": {"input_tokens": max(0, (u.get("prompt_tokens") or 0) - gelesen), "cache_read_input_tokens": gelesen,
                      "output_tokens": u.get("completion_tokens") or 0}}

def kosten(nutzung, stufe):
    """Kosten einer Anfrage in $ aus der Token-Abrechnung (Schreiben in den Zwischenspeicher je nach Dauer)."""
    if stufe.get("preise") is None:  # Preise unbekannt (Grok): Abrechnung im Konto des Anbieters
        return None
    ein, aus, lesen, schreiben5, schreiben60 = stufe["preise"]
    erstellt = nutzung.get("cache_creation") or {}
    stunde = erstellt.get("ephemeral_1h_input_tokens", 0)
    minuten = erstellt.get("ephemeral_5m_input_tokens", nutzung.get("cache_creation_input_tokens", 0) - stunde)
    return round((nutzung.get("input_tokens", 0) * ein + nutzung.get("output_tokens", 0) * aus
                  + nutzung.get("cache_read_input_tokens", 0) * lesen + minuten * schreiben5 + stunde * schreiben60) / 1e6, 4)


def faktenregister(dokumente):
    """Zahlen, Daten, Aktenzeichen und Fristen je Dokument – einmal lokal aus dem Text gezogen (ohne Kosten), damit
    Claude Beträge und Daten über alle Unterlagen hinweg abgleicht und nichts davon übersieht."""
    zeilen = []
    for nr, titel, text in dokumente:
        einmal = lambda treffer: list(dict.fromkeys(re.sub(r"\s+", " ", t).strip(" :") for t in treffer))
        teile = []
        for name, muster, n in (("Beträge", _BETRAG, 25), ("Daten", _DATUM, 25), ("Nummern", _NUMMERN, 15), ("Fristen", _FRIST, 8)):
            werte = einmal(muster.findall(text))[:n]
            if werte:
                teile.append(f"{name}: " + "; ".join(werte))
        if teile:
            zeilen.append(f"- {nr} „{titel}“ – " + " | ".join(teile))
    if not zeilen:
        return ""
    return ("FAKTENREGISTER (automatisch aus den Texten gezogen; bei Abweichungen gilt der Volltext):\n"
            + "\n".join(zeilen))


class ClaudeKI:
    def __init__(self, store, akte, senden=None):
        self.store = store
        self.akte = akte
        self.senden = senden or self._http  # im Selbsttest ersetzt
        self.gemini_senden = self._gemini_senden
        self.grok_senden = self._grok_senden
        self._letzte = {}  # letzte Antwort-ID je Vorgang, für die Zwischenspeicher-Diagnose

    # --- Zugangsschlüssel ----------------------------------------------------------------
    @property
    def _datei(self):
        return self.store.data / "claude_schluessel"

    def schluessel(self):
        try:
            return self._datei.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def schluessel_setzen(self, wert):
        wert = (wert or "").strip()
        if not wert:
            self._datei.unlink(missing_ok=True)
            return self.status()
        if not wert.startswith("sk-ant-") or len(wert) > 300 or any(c.isspace() for c in wert):
            raise ValueError("Das sieht nicht wie ein Claude-Zugangsschlüssel aus (beginnt mit „sk-ant-“).")
        self._datei.write_text(wert, encoding="utf-8")
        os.chmod(self._datei, 0o600)
        return self.status()

    def stufe(self):
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT wert FROM einstellung WHERE schluessel='claude_stufe'").fetchone()
        return row[0] if row and row[0] in STUFEN else STANDARD_STUFE

    def stufe_setzen(self, stufe):
        if stufe not in STUFEN:
            raise ValueError("Unbekannte Stufe.")
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO einstellung(schluessel,wert) VALUES('claude_stufe',?)", (stufe,))
        return self.status()

    def status(self):
        s = self.schluessel()
        return {"eingerichtet": bool(s), "endung": s[-4:] if s else None, "stufe": self.stufe(),
                "stufen": {k: v["name"] for k, v in STUFEN.items()}, "anbieter": self.anbieter(),
                "gemini": {"eingerichtet": bool(self.gemini_schluessel()), "endung": (self.gemini_schluessel() or "")[-4:] or None,
                           "modell": self.gemini_modell(), "wieder_ab": self.gemini_wieder_ab()},
                "grok": {"eingerichtet": bool(self.grok_schluessel()), "endung": (self.grok_schluessel() or "")[-4:] or None,
                         "modell": self.grok_modell(), "rueckfall": self.grok_rueckfall()},
                "bereit": bool(self.gemini_schluessel() if self.anbieter() == "gemini" else s)}

    # --- Grok: Schlüssel, Modell, Rückfall bei erschöpftem Gemini-Kontingent ---------------------------------
    @property
    def _grok_datei(self):
        return self.store.data / "grok_schluessel"

    def grok_schluessel(self):
        try:
            return self._grok_datei.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def _einstellung(self, schluessel, vorgabe=None):
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT wert FROM einstellung WHERE schluessel=?", (schluessel,)).fetchone()
        return row[0] if row and row[0] not in (None, "") else vorgabe

    def grok_modell(self):
        return self._einstellung("grok_modell", GROK_STANDARD)

    def grok_rueckfall(self):
        return self._einstellung("grok_rueckfall", "1") == "1"

    def grok_setzen(self, schluessel=None, modell=None, rueckfall=None):
        if schluessel is not None:
            schluessel = schluessel.strip()
            if not schluessel:
                self._grok_datei.unlink(missing_ok=True)
            elif not re.fullmatch(r"[A-Za-z0-9._\-]{20,300}", schluessel):
                raise ValueError("Das sieht nicht wie ein Grok-Schlüssel aus (console.x.ai → API Keys, beginnt meist mit „xai-“).")
            else:
                self._grok_datei.write_text(schluessel, encoding="utf-8")
                os.chmod(self._grok_datei, 0o600)
        with closing(self.store.connect()) as db, db:
            if modell is not None:
                modell = modell.strip()
                if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{2,60}", modell):
                    raise ValueError("Ungültiger Modellname.")
                db.execute("INSERT OR REPLACE INTO einstellung(schluessel,wert) VALUES('grok_modell',?)", (modell,))
            if rueckfall is not None:
                db.execute("INSERT OR REPLACE INTO einstellung(schluessel,wert) VALUES('grok_rueckfall',?)", ("1" if rueckfall else "0",))
        return self.status()

    def grok_modelle(self):
        schluessel = self.grok_schluessel()
        if not schluessel:
            raise ValueError("Bitte zuerst den Grok-Schlüssel speichern.")
        daten = self._grok_http("GET", f"{GROK_API}/models", None, schluessel)
        return sorted(m.get("id", "") for m in daten.get("data", []) if "grok" in m.get("id", ""))

    def _grok_http(self, methode, url, daten, schluessel):
        req = urllib.request.Request(url, data=json.dumps(daten).encode("utf-8") if daten is not None else None, method=methode,
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {schluessel}"})
        try:
            with urllib.request.urlopen(req, timeout=600) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as fehler:
            try:
                inhalt = json.loads(fehler.read().decode("utf-8"))
                meldung = inhalt.get("error") if isinstance(inhalt.get("error"), str) else (inhalt.get("error") or {}).get("message", "")
            except (ValueError, OSError, AttributeError):
                meldung = ""
            grund = {400: f"Grok lehnt die Anfrage ab: {str(meldung)[:250]}", 401: "Der Grok-Schlüssel ist ungültig.",
                     403: "Der Grok-Schlüssel hat keine Berechtigung (Guthaben bzw. Freischaltung bei xAI prüfen).",
                     404: f"Dieses Grok-Modell gibt es nicht. Bitte unter Einstellungen → Grok ein Modell wählen. ({str(meldung)[:120]})",
                     429: "Grok: Anfragegrenze oder Guthaben erreicht – bitte später erneut versuchen."}.get(fehler.code)
            raise ValueError(grund or f"Grok meldet einen Fehler ({fehler.code}): {str(meldung)[:300]}") from None
        except (urllib.error.URLError, TimeoutError) as fehler:
            raise ValueError(f"Grok ist nicht erreichbar (Internetverbindung?): {getattr(fehler, 'reason', fehler)}") from None

    def _grok_senden(self, anfrage, schluessel):
        return self._grok_http("POST", f"{GROK_API}/chat/completions", anfrage, schluessel)

    # --- Gemini: Schlüssel (Datei wie bei Claude, nicht in der Sicherung) und Modell ------------------------
    @property
    def _gemini_datei(self):
        return self.store.data / "gemini_schluessel"

    def gemini_schluessel(self):
        try:
            return self._gemini_datei.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def gemini_modell(self):
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT wert FROM einstellung WHERE schluessel='gemini_modell'").fetchone()
        return row[0] if row and row[0] else GEMINI_STANDARD

    def gemini_setzen(self, schluessel=None, modell=None):
        if schluessel is not None:
            schluessel = schluessel.strip()
            if not schluessel:
                self._gemini_datei.unlink(missing_ok=True)
            elif not re.fullmatch(r"[A-Za-z0-9._\-]{20,200}", schluessel):  # Formate „AIza…“ und neuere „AQ.…“
                raise ValueError("Das sieht nicht wie ein Gemini-Schlüssel aus (aus Google AI Studio kopieren, ohne Leerzeichen).")
            else:
                self._gemini_datei.write_text(schluessel, encoding="utf-8")
                os.chmod(self._gemini_datei, 0o600)
        if modell is not None:
            modell = modell.strip().removeprefix("models/")
            if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{2,60}", modell):
                raise ValueError("Ungültiger Modellname.")
            with closing(self.store.connect()) as db, db:
                db.execute("INSERT OR REPLACE INTO einstellung(schluessel,wert) VALUES('gemini_modell',?)", (modell,))
        return self.status()

    def gemini_modelle(self):
        """Modelle, die mit dem Schlüssel Texte erzeugen können (zur Auswahl in den Einstellungen)."""
        schluessel = self.gemini_schluessel()
        if not schluessel:
            raise ValueError("Bitte zuerst den Gemini-Schlüssel speichern.")
        daten = self._gemini_http("GET", f"{GEMINI_API}/models?pageSize=200", None, schluessel)
        return sorted(m["name"].removeprefix("models/") for m in daten.get("models", [])
                      if "generateContent" in m.get("supportedGenerationMethods", []) and "gemini" in m.get("name", ""))

    def _aktiv(self):
        """Schlüssel und Stufe der gewählten direkten KI (Claude oder Gemini)."""
        if self.anbieter() == "gemini":
            schluessel = self.gemini_schluessel()
            if not schluessel:
                raise ValueError("Gemini ist noch nicht eingerichtet: Schlüssel unter Einstellungen → Gemini eintragen.")
            return schluessel, {"modell": self.gemini_modell(), "name": "Gemini", "preise": (0, 0, 0, 0, 0)}
        schluessel = self.schluessel()
        if not schluessel:
            raise ValueError("Claude ist noch nicht eingerichtet: Zugangsschlüssel unter Einstellungen → Claude eintragen.")
        return schluessel, STUFEN[self.stufe()]

    def _schicken(self, anfrage, schluessel, stufe):
        if stufe["name"] != "Gemini":
            return self.senden(anfrage, schluessel)
        try:
            antwort = self.gemini_senden(stufe["modell"], zu_gemini(anfrage), schluessel)
        except GeminiFehler as fehler:
            grok = self.grok_schluessel()
            if fehler.code != 429 or not grok or not self.grok_rueckfall():
                raise
            # Gemini-Kontingent für alle Modelle erschöpft: dieselbe Anfrage an Grok
            logging.getLogger("korrespondenz").info("Gemini-Kontingent erschöpft, weiche auf Grok aus")
            stufe.update(name="Grok (Ausweich für Gemini)", modell=self.grok_modell(), preise=None)
            return von_grok(self.grok_senden(zu_grok(anfrage, stufe["modell"]), grok))
        ergebnis = von_gemini(antwort)
        if antwort.get("_modell") and antwort["_modell"] != stufe["modell"]:
            stufe["name"] = "Gemini"  # Name bleibt; das tatsächlich genutzte Modell steht im Protokoll
            logging.getLogger("korrespondenz").info("Gemini: %s nicht verfügbar, genutzt: %s", stufe["modell"], antwort["_modell"])
        return ergebnis

    def _gemini_http(self, methode, url, daten, schluessel):
        req = urllib.request.Request(url, data=json.dumps(daten).encode("utf-8") if daten is not None else None, method=methode,
                                     headers={"Content-Type": "application/json", "x-goog-api-key": schluessel})
        try:
            with urllib.request.urlopen(req, timeout=600) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as fehler:
            try:
                inhalt = json.loads(fehler.read().decode("utf-8"))
            except (ValueError, OSError):
                inhalt = {}
            meldung = (inhalt.get("error") or {}).get("message", "") if isinstance(inhalt, dict) else ""
            if fehler.code == 429:
                warten = gemini_wartezeit(inhalt if isinstance(inhalt, dict) else {}, fehler.headers.get("Retry-After") if fehler.headers else None)
                raise GeminiFehler("Das kostenlose Gemini-Kontingent ist erreicht"
                                   + (f" – wieder verfügbar {uhrzeit_ab(warten)}." if warten else "."), 429, warten) from None
            if fehler.code == 400 and "API key not valid" in meldung:
                raise GeminiFehler("Der Gemini-Schlüssel ist ungültig. Bitte in Google AI Studio prüfen und neu eintragen.", 400) from None
            grund = {400: f"Gemini lehnt die Anfrage ab: {meldung[:250]}", 403: "Der Gemini-Schlüssel ist ungültig oder nicht freigeschaltet.",
                     404: f"Dieses Gemini-Modell ist nicht verfügbar. Google meldet: {meldung[:200]}",
                     503: "Gemini ist gerade überlastet – bitte gleich erneut versuchen."}.get(fehler.code)
            raise GeminiFehler(grund or f"Gemini meldet einen Fehler ({fehler.code}): {meldung[:300]}", fehler.code) from None
        except (urllib.error.URLError, TimeoutError) as fehler:
            raise ValueError(f"Gemini ist nicht erreichbar (Internetverbindung?): {getattr(fehler, 'reason', fehler)}") from None

    def _gemini_senden(self, modell, anfrage, schluessel):
        """Gewähltes Modell, sonst der Reihe nach die Ausweichmodelle:
        - 404 (nicht verfügbar) oder 503 (überlastet): sofort das nächste Modell.
        - 429 (Kontingent): Das Kontingent gilt je Modell. Kurze Wartezeit (Minutengrenze, ≤ 20 s): abwarten und einmal
          wiederholen. Lange Wartezeit (Tagesgrenze): Modell bis dahin sperren und das nächste nehmen.
        Gesperrte Modelle werden übersprungen, bis ihre Wartezeit abgelaufen ist (auch über Neustarts hinweg)."""
        gesperrt = self._gemini_sperren()
        jetzt = time.time()
        reihe = [m for m in [modell] + [x for x in GEMINI_ERSATZ if x != modell] if gesperrt.get(m, 0) <= jetzt]
        letzter = None
        for m in reihe:
            for versuch in range(2):
                try:
                    antwort = self._gemini_http("POST", f"{GEMINI_API}/models/{m}:generateContent", anfrage, schluessel)
                    antwort["_modell"] = m
                    return antwort
                except GeminiFehler as fehler:
                    letzter = fehler
                    if fehler.code == 429 and fehler.warten and fehler.warten <= 20 and versuch == 0:
                        self._schlafen(fehler.warten + 0.5)
                        continue
                    if fehler.code == 429:
                        self._gemini_sperren(m, time.time() + (fehler.warten or 60))
                        logging.getLogger("korrespondenz").info("Gemini: Kontingent für %s erreicht, gesperrt bis %s", m,
                                                                uhrzeit_ab(fehler.warten or 60))
                        break
                    if fehler.code in (404, 503):
                        break
                    raise
        gesperrt = self._gemini_sperren()
        if letzter and letzter.code != 429:
            raise letzter
        frueheste = (min(gesperrt.values()) - time.time()) if gesperrt else 60
        raise GeminiFehler(f"Das kostenlose Gemini-Kontingent ist für alle Modelle erreicht – wieder verfügbar "
                           f"{uhrzeit_ab(frueheste)}.", 429, frueheste)

    def gemini_wieder_ab(self):
        """Unixzeit, ab der wieder ein Gemini-Modell nutzbar ist – nur wenn gerade alle gesperrt sind, sonst None."""
        gesperrt = self._gemini_sperren()
        reihe = [self.gemini_modell()] + [x for x in GEMINI_ERSATZ if x != self.gemini_modell()]
        if not reihe or any(m not in gesperrt for m in reihe):
            return None
        return min(gesperrt[m] for m in reihe)

    def _schlafen(self, sekunden):
        time.sleep(sekunden)

    def _gemini_sperren(self, modell=None, bis=None):
        """Gesperrte Modelle {name: bis (Unixzeit)} lesen bzw. eins eintragen; Abgelaufenes fällt heraus."""
        with closing(self.store.connect()) as db, db:
            row = db.execute("SELECT wert FROM einstellung WHERE schluessel='gemini_gesperrt'").fetchone()
            try:
                liste = json.loads(row[0]) if row else {}
            except ValueError:
                liste = {}
            jetzt = time.time()
            liste = {k: v for k, v in liste.items() if isinstance(v, (int, float)) and v > jetzt}
            if modell:
                liste[modell] = bis
                db.execute("INSERT OR REPLACE INTO einstellung(schluessel,wert) VALUES('gemini_gesperrt',?)", (json.dumps(liste),))
        return liste

    # --- Wahl der KI: Claude direkt oder ChatGPT über Export/Einfügen ------------------------
    def anbieter(self):
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT wert FROM einstellung WHERE schluessel='ki_anbieter'").fetchone()
        return row[0] if row and row[0] in ("claude", "chatgpt", "gemini") else "claude"

    def anbieter_setzen(self, anbieter):
        if anbieter not in ("claude", "chatgpt", "gemini"):
            raise ValueError("Unbekannter Anbieter.")
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO einstellung(schluessel,wert) VALUES('ki_anbieter',?)", (anbieter,))
        return self.status()

    def uebernehmen(self, vorgang_id, dokument_id, aufgabe, text, frage=""):
        """Antwort aus ChatGPT übernehmen: Brief erkennen, sonst als Analyse speichern (Verlauf wie bei Claude)."""
        from chatgpt_paket import auswerten
        text = str(text or "").strip()
        if not text:
            raise ValueError("Bitte die Antwort aus ChatGPT einfügen.")
        self.akte.akte(vorgang_id)  # prüft, dass es den Vorgang gibt
        brief = auswerten(text)
        aufgabe = "antwort" if brief else (aufgabe if aufgabe in ("bewerten", "frage", "zusammenfassen", "pruefen") else "bewerten")
        ergebnis = {"text": text[:100000], "aufgabe": aufgabe, "kontext": {"stufe": "ChatGPT"}}
        if brief:
            ergebnis.update(brief)
        ergebnis["id"] = self._speichern(vorgang_id, dokument_id, "chatgpt", aufgabe,
                                         frage or ("Brief aus ChatGPT" if brief else "Analyse aus ChatGPT"), ergebnis, "ChatGPT")
        return ergebnis

    # --- Kontext aus dem Vorgang --------------------------------------------------------
    def kontext(self, vorgang_id, dokument_id=None):
        """Die ganze Akte, aufgeteilt für den Zwischenspeicher:
        - UNTERLAGEN: Volltext jedes Dokuments (D<Nr>, nach Eingang sortiert) und ein Faktenregister. Ändert sich nur,
          wenn ein Dokument hinzukommt – wird eine Stunde zwischengespeichert.
        - CHRONIK: alle Einträge in zeitlicher Reihenfolge mit eigenen Briefen, Entwürfen, Notizen und Telefonaten im
          Wortlaut; Dokumente werden über ihre Nummer verwiesen. Ändert sich mit jedem neuen Eintrag.
        - STAND: Status, Fristen, Beteiligte und das gewählte Schreiben – wechselt häufig und steht deshalb in der Frage.
        Gekürzt wird nur oberhalb der Obergrenze, zuerst ältere fremde Dokumente; das gewählte Dokument bleibt ganz."""
        a = self.akte.akte(vorgang_id)
        zeilen = [f"VORGANG: {a['titel']} (Bereich: {', '.join(a.get('bereiche') or [a['bereich']])}; Status: {a['status']})"]
        if a.get("teilvorgaenge"):
            zeilen.append("TEILVORGÄNGE: " + "; ".join(f"{t['name']} ({t['status']})" for t in a["teilvorgaenge"]))
        if a["beteiligte"]:
            zeilen.append("BETEILIGTE: " + "; ".join(b["name"] for b in a["beteiligte"]))
        if a["referenzen"]:
            zeilen.append("REFERENZEN: " + "; ".join(f"{r['bezeichnung']} {r['wert']}" for r in a["referenzen"]))
        offen = [f for f in a["fristen"] if not f["erledigt_am"]]
        if offen:
            zeilen.append("OFFENE FRISTEN: " + "; ".join(f"{f['faellig_am']} {f['titel']}" for f in offen))
        eigene = self.akte.eigene_angaben()
        if eigene:
            zeilen.append("MEINE ANGABEN (Absender): " + eigene.replace("\n", ", "))

        dokumente = sorted(a["dokumente"], key=lambda d: d["id"])
        dok_text = {d["id"]: "\n".join(s["text"] for s in self.store.pages(d["id"])).strip() for d in dokumente}
        fokus = next((d for d in dokumente if d["id"] == dokument_id), None)
        if fokus:
            zeilen.append(f"GEWÄHLTES SCHREIBEN: D{fokus['id']} „{fokus['titel']}“")
        stand = "\n".join(zeilen)

        # Unterlagen mit Obergrenze: ältere fremde Dokumente zuerst kürzen (nie das gewählte)
        texte = {i: t for i, t in dok_text.items() if t}
        gekuerzt, ueber = [], sum(len(t) for t in texte.values()) - MAX_KONTEXT
        eigen_dok = {e["dokument_id"] for e in a["eintraege"] if e["art"] in ("ausgang", "entwurf") and e.get("dokument_id")}
        for d in dokumente:
            if ueber <= 0:
                break
            t = texte.get(d["id"])
            if t and d["id"] != dokument_id and d["id"] not in eigen_dok and len(t) > KURZFASSUNG:
                ueber -= len(t) - KURZFASSUNG
                texte[d["id"]] = t[:KURZFASSUNG] + "\n[… Rest dieses Dokuments aus Platzgründen weggelassen]"
                gekuerzt.append(d["titel"])
        teile = []
        for d in dokumente:
            if d["id"] in texte:
                datum = d.get("dokument_datum") or d.get("datum") or ""
                teile.append(f"<dokument nr=\"D{d['id']}\" titel=\"{d['titel']}\" datum=\"{datum}\" datei=\"{d['dateiname']}\">\n"
                             f"{texte[d['id']]}\n</dokument>")
        register = faktenregister([(f"D{d['id']}", d["titel"], dok_text[d["id"]]) for d in dokumente if dok_text.get(d["id"])])
        unterlagen = "\n\n".join(teile) + ("\n\n" + register if register else "")

        namen = {k["kontakt_id"]: k["name"] for k in a["beteiligte"]}
        chronik, eigene_schreiben = [], 0
        for e in sorted(a["eintraege"], key=lambda x: (x["ereignis_datum"], x["id"])):
            if e["art"] == "entwurf" and e.get("versendet_als"):
                continue  # steht als „Versendet“ in der Chronik
            art = {"eingang": "EINGANG", "ausgang": "MEIN SCHREIBEN (versendet)", "entwurf": "MEIN ENTWURF (nicht versendet)",
                   "telefonat": "TELEFONAT", "notiz": "NOTIZ", "entscheidung": "ENTSCHEIDUNG", "chat": "CHAT-NOTIZ",
                   "nachweis": "NACHWEIS", "fehlt": "ORIGINAL FEHLT"}.get(e["art"], e["art"].upper())
            if e.get("typ") == EINSCHAETZUNG:
                art = "EINSCHÄTZUNG VON DRITTER SEITE"
            eigene_schreiben += e["art"] in ("ausgang", "entwurf")
            kopf = f"{e['ereignis_datum']} · {art}{' · ' + e['typ'] if e.get('typ') and e['typ'] != EINSCHAETZUNG else ''} · {e['titel']}"
            if e.get("kontakt_id"):
                kopf += f" · {e.get('richtung') or ''} {namen.get(e['kontakt_id']) or self._kontakt(e['kontakt_id'])}".rstrip()
            v = e.get("versand")
            if v:
                kopf += f" · Versand per {v['art']} am {v['datum']} an {v['empfaenger'].replace(chr(10), ', ')}"
            if e.get("dokument_id") and e["dokument_id"] in texte:
                kopf += f" · Volltext: D{e['dokument_id']}"
            text = (e.get("text") or "").strip()
            b = e.get("brief") or {}
            if b and text:
                text = f"Betreff: {b.get('betreff') or e['titel']}\n{text}"
            chronik.append(f"<eintrag>\n{kopf}" + (f"\n{text}" if text else "") + "\n</eintrag>")
        info = {"eintraege": len(chronik), "dokumente": len(texte), "eigene_schreiben": eigene_schreiben,
                "ohne_text": sum(1 for d in dokumente if not dok_text.get(d["id"])), "gekuerzt": gekuerzt,
                "fakten": register.count("\n- "), "zeichen": len(unterlagen) + sum(len(c) for c in chronik)}
        return a, stand, unterlagen, "\n\n".join(chronik), info

    def _kontakt(self, kontakt_id):
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT name FROM kontakt WHERE id=?", (kontakt_id,)).fetchone()
        return row[0] if row else ""

    # --- Anfrage ------------------------------------------------------------------------
    def fragen(self, vorgang_id, dokument_id, verlauf, aufgabe="frage", anweisung="", entwurf="", empfaenger="",
               bewertung="", option="", gespraech=None, frage=""):
        """verlauf: Liste von {rolle: "user"|"assistant", text}. Die letzte Nachricht ist die neue Frage
        (bei aufgabe != "frage" wird sie aus AUFGABEN ergänzt)."""
        schluessel, stufe = self._aktiv()
        if aufgabe not in ("frage", *AUFGABEN):
            raise ValueError("Unbekannte Aufgabe.")
        if not isinstance(verlauf, list) or len(verlauf) > 40:
            raise ValueError("Verlauf: ungültige Angabe.")
        a, stand, unterlagen, chronik, info = self.kontext(vorgang_id, dokument_id)
        nachrichten = []
        for n in verlauf:
            if not isinstance(n, dict) or n.get("rolle") not in ("user", "assistant") or not str(n.get("text", "")).strip():
                raise ValueError("Verlauf: ungültige Nachricht.")
            nachrichten.append({"role": n["rolle"], "content": str(n["text"])[:20000]})
        if aufgabe != "frage":
            auftrag = AUFGABEN[aufgabe]
            if aufgabe == "ueberarbeiten":
                if not str(entwurf).strip():
                    raise ValueError("Zum Überarbeiten zuerst einen Brieftext eingeben.")
                auftrag += f"\n\n<mein_entwurf>\n{str(entwurf)[:20000]}\n</mein_entwurf>"
            if aufgabe in BRIEF_AUFGABEN and str(bewertung).strip():
                auftrag += f"\n\nZugrunde liegende Bewertung (zuvor mit mir erarbeitet):\n<bewertung>\n{str(bewertung)[:30000]}\n</bewertung>"
            if aufgabe in BRIEF_AUFGABEN and str(option).strip():
                auftrag += (f"\n\nGewählte Vorgehensweise – das Schreiben muss genau diese Linie umsetzen:\n{str(option)[:4000]}")
            if str(empfaenger).strip():
                auftrag += f"\n\nEmpfänger des Briefs:\n{str(empfaenger)[:500]}"
            if str(anweisung).strip():
                auftrag += f"\n\nMeine Vorgaben dazu: {str(anweisung)[:2000]}"
            nachrichten.append({"role": "user", "content": auftrag})
        if not nachrichten or nachrichten[-1]["role"] != "user":
            raise ValueError("Bitte eine Frage stellen.")
        # Der wechselnde Stand (Status, Fristen, gewähltes Schreiben) steht in der Frage, hinter dem Zwischenspeicher
        nachrichten[-1] = {"role": "user", "content": f"<stand>\n{stand}\n</stand>\n\n{nachrichten[-1]['content']}"}
        anfrage = {
            "model": stufe["modell"],
            "max_tokens": 16000,
            # Zwischenspeicher (Prompt-Caching), zwei Merker: die Unterlagen (ändern sich selten) eine Stunde, die
            # Chronik (neue Notizen, Entwürfe) fünf Minuten. Bewertung, Entwürfe und Folgefragen zum selben Vorgang
            # lesen die Akte dann zu einem Zwanzigstel des Preises, auch wenn dazwischen etwas gespeichert wurde.
            "system": [{"type": "text", "text": SYSTEM},
                       {"type": "text", "text": "UNTERLAGEN (Volltexte aller Dokumente des Vorgangs):\n" + (unterlagen or "(keine)"),
                        "cache_control": {"type": "ephemeral", "ttl": "1h"}},
                       {"type": "text", "text": "CHRONIK (vollständig, älteste zuerst):\n" + (chronik or "(leer)"),
                        "cache_control": {"type": "ephemeral"}}],
            "messages": nachrichten,
            "output_config": {"effort": AUFWAND.get(aufgabe, "medium")},
        }
        if stufe["modell"].startswith("claude") and stufe["modell"] != "claude-haiku-5-5":  # Haiku: kein Ersatzmodell
            anfrage["fallbacks"] = "default"
        if aufgabe in BRIEF_AUFGABEN:
            anfrage["output_config"]["format"] = {"type": "json_schema", "schema": BRIEF_SCHEMA}
        elif aufgabe == "bewerten":
            anfrage["output_config"]["format"] = {"type": "json_schema", "schema": BEWERTUNG_SCHEMA}
        vorige = self._letzte.get(vorgang_id)
        if vorige and stufe["name"] != "Gemini":  # Zwischenspeicher-Diagnose: nennt, falls die Akte nicht aus dem Speicher kam, die Ursache
            anfrage["diagnostics"] = {"previous_message_id": vorige}
        antwort = self._schicken(anfrage, schluessel, stufe)
        if antwort.get("id"):
            self._letzte[vorgang_id] = antwort["id"]
        if antwort.get("stop_reason") == "refusal":
            raise ValueError(f"{stufe['name'] if stufe['name'] == 'Gemini' else 'Claude'} hat diese Anfrage abgelehnt. Bitte anders formulieren.")
        text = "".join(b.get("text", "") for b in antwort.get("content", []) if b.get("type") == "text").strip()
        if antwort.get("stop_reason") == "max_tokens":
            text += "\n\n[Antwort wurde wegen der Länge abgeschnitten.]"
        nutzung = antwort.get("usage", {})
        info = dict(info, kosten_usd=kosten(nutzung, stufe), stufe=stufe["name"],
                    aus_speicher=nutzung.get("cache_read_input_tokens", 0),
                    token={"eingabe": nutzung.get("input_tokens", 0), "gelesen": nutzung.get("cache_read_input_tokens", 0),
                           "geschrieben": nutzung.get("cache_creation_input_tokens", 0), "ausgabe": nutzung.get("output_tokens", 0)})
        if stufe["name"].startswith("Grok"):
            info["gemini_wieder_ab"] = self.gemini_wieder_ab()  # Hinweis in der Oberfläche, wann Gemini wieder geht
        if antwort.get("diagnostics"):
            info["diagnose"] = json.dumps(antwort["diagnostics"], ensure_ascii=False)[:500]
        logging.getLogger("korrespondenz").info("Claude %s: %s Token, Kosten %.4f $%s", aufgabe, info["token"],
                                                info["kosten_usd"], (" Diagnose: " + info["diagnose"]) if "diagnose" in info else "")
        ergebnis = {"text": text, "aufgabe": aufgabe, "nutzung": nutzung, "kontext": info}
        if aufgabe in BRIEF_AUFGABEN:
            try:
                brief = json.loads(text)
                brief["brieftext"] = brieftext_saeubern(brief["brieftext"])
                brief["betreff"] = brief["betreff"].replace("*", "").removeprefix("Betreff:").strip()
                ergebnis.update(betreff=brief["betreff"], brieftext=brief["brieftext"], hinweise=brief.get("hinweise", ""),
                                text=f"Betreff: {brief['betreff']}\n\n{brief['brieftext']}"
                                     + (f"\n\nHinweise: {brief['hinweise']}" if brief.get("hinweise") else ""))
            except (json.JSONDecodeError, KeyError, TypeError):
                pass  # dann als freier Text anzeigen
        elif aufgabe == "bewerten":
            try:
                b = json.loads(text)
                if not isinstance(b.get("optionen"), list):
                    raise TypeError
                ergebnis.update(bewertung=b, text=bewertung_als_text(b))
            except (json.JSONDecodeError, TypeError, AttributeError):
                pass
        ergebnis["id"] = self._speichern(vorgang_id, dokument_id, gespraech, aufgabe,
                                         frage or (verlauf[-1]["text"] if aufgabe == "frage" and verlauf else ""), ergebnis, stufe["name"])
        return ergebnis

    # --- Ablage: jede Antwort bleibt erhalten (Datenbank, damit auch in Sicherung und nach Updates) ----------------
    def _speichern(self, vorgang_id, dokument_id, gespraech, aufgabe, frage, ergebnis, stufe):
        daten = {k: ergebnis[k] for k in ("betreff", "brieftext", "hinweise", "bewertung") if k in ergebnis}
        with closing(self.store.connect()) as db, db:
            return db.execute("""INSERT INTO ki_ergebnis(vorgang_id,dokument_id,gespraech,aufgabe,frage,antwort,daten,kontext,
                stufe,kosten_usd) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (vorgang_id, dokument_id, (str(gespraech)[:64] if gespraech else None), aufgabe, str(frage)[:4000],
                 ergebnis["text"], json.dumps(daten, ensure_ascii=False) if daten else None,
                 json.dumps(ergebnis.get("kontext") or {}, ensure_ascii=False), stufe,
                 (ergebnis.get("kontext") or {}).get("kosten_usd"))).lastrowid

    def verlauf(self, vorgang_id, dokument_id=None, aufgabe=None):
        sql, werte = "SELECT * FROM ki_ergebnis WHERE vorgang_id=?", [vorgang_id]
        if dokument_id:
            sql += " AND dokument_id=?"
            werte.append(int(dokument_id))
        if aufgabe:
            sql += " AND aufgabe=?"
            werte.append(str(aufgabe))
        with closing(self.store.connect()) as db:
            zeilen = [dict(r) for r in db.execute(sql + " ORDER BY erstellt_am DESC, id DESC LIMIT 200", werte)]
        for z in zeilen:
            for feld in ("daten", "kontext", "zitate"):
                z[feld] = json.loads(z[feld]) if z[feld] else None
        return zeilen

    def ergebnis_loeschen(self, ergebnis_id):
        with closing(self.store.connect()) as db, db:
            db.execute("DELETE FROM ki_ergebnis WHERE id=?", (ergebnis_id,))
        return {"ok": True}

    def zitate_pruefen(self, text, gesetze, ergebnis_id=None):
        """Gegenprüfung: Stimmen die zitierten Vorschriften mit ihrem amtlichen Wortlaut überein? Geschickt wird nur
        der geprüfte Text und der Wortlaut der zitierten Vorschriften, nicht die Akte – daher günstig."""
        schluessel, stufe = self._aktiv()
        normen = gesetze.fuer_text(text)
        if not normen:
            raise ValueError("Im Text sind keine Vorschriften aus Bundesgesetzen zitiert.")
        belegt = [n for n in normen if n.get("absaetze")]
        if not belegt:
            return {"vorschriften": normen, "pruefungen": [], "kontext": {}}
        wortlaut = "\n\n".join(f"<vorschrift name=\"{n['norm']} {n['gesetz']}\" titel=\"{n.get('titel', '')}\">\n"
                                + "\n".join(n["absaetze"]) + "\n</vorschrift>" for n in belegt)
        anfrage = {
            "model": stufe["modell"], "max_tokens": 8000,
            "system": "Du prüfst juristische Texte auf korrekte Gesetzeszitate. Antworte auf Deutsch, knapp und genau.",
            "messages": [{"role": "user", "content":
                          "Prüfe für jede unten im amtlichen Wortlaut mitgelieferte Vorschrift, ob die Aussagen im Text, "
                          "die sich auf sie stützen, vom Wortlaut gedeckt sind (richtiger Paragraf, richtiger Absatz, "
                          "passender Regelungsinhalt). „passt nicht“ heißt: falsche Vorschrift zitiert oder Aussage "
                          "widerspricht dem Wortlaut; nenne dann, welche Vorschrift gemeint sein dürfte.\n\n"
                          f"<text>\n{str(text)[:30000]}\n</text>\n\n{wortlaut}"}],
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": PRUEF_SCHEMA}},
        }
        if stufe["modell"].startswith("claude") and stufe["modell"] != "claude-haiku-5-5":
            anfrage["fallbacks"] = "default"
        antwort = self._schicken(anfrage, schluessel, stufe)
        if antwort.get("stop_reason") == "refusal":
            raise ValueError("Claude hat die Prüfung abgelehnt.")
        roh = "".join(b.get("text", "") for b in antwort.get("content", []) if b.get("type") == "text")
        try:
            pruefungen = json.loads(roh)["pruefungen"]
        except (json.JSONDecodeError, KeyError, TypeError):
            raise ValueError("Die Prüfung konnte nicht ausgewertet werden. Bitte erneut versuchen.") from None
        ergebnis = {"vorschriften": normen, "pruefungen": pruefungen, "kosten_usd": kosten(antwort.get("usage", {}), stufe)}
        if ergebnis_id:
            with closing(self.store.connect()) as db, db:
                db.execute("UPDATE ki_ergebnis SET zitate=? WHERE id=?", (json.dumps(ergebnis, ensure_ascii=False), int(ergebnis_id)))
        return ergebnis

    def _http(self, anfrage, schluessel):
        betas = ([FALLBACK_BETA] if "fallbacks" in anfrage else []) + ([DIAGNOSE_BETA] if "diagnostics" in anfrage else [])
        daten = json.dumps(anfrage).encode("utf-8")
        req = urllib.request.Request(API, data=daten, method="POST", headers={
            "Content-Type": "application/json", "x-api-key": schluessel, "anthropic-version": API_VERSION,
            **({"anthropic-beta": ",".join(betas)} if betas else {})})
        try:
            with urllib.request.urlopen(req, timeout=600) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as fehler:
            try:
                meldung = json.loads(fehler.read().decode("utf-8")).get("error", {}).get("message", "")
            except (ValueError, OSError):
                meldung = ""
            if fehler.code == 400 and "diagnostics" in anfrage:  # Diagnose nicht verfügbar: ohne sie erneut
                return self._http({k: v for k, v in anfrage.items() if k != "diagnostics"}, schluessel)
            grund = {401: "Der Zugangsschlüssel ist ungültig.", 403: "Der Zugangsschlüssel hat keine Berechtigung.",
                     429: "Zu viele Anfragen oder Guthaben aufgebraucht – bitte später erneut versuchen.",
                     529: "Claude ist gerade überlastet – bitte gleich erneut versuchen."}.get(fehler.code)
            raise ValueError(grund or f"Claude meldet einen Fehler ({fehler.code}): {meldung[:300]}") from None
        except (urllib.error.URLError, TimeoutError) as fehler:
            raise ValueError(f"Claude ist nicht erreichbar (Internetverbindung?): {getattr(fehler, 'reason', fehler)}") from None


def test_claude(store):
    """Anfrageaufbau, Briefentwurf als strukturierte Antwort, Ablehnung, Schlüsselablage – ohne Netz."""
    from akte import Akte
    store = type(store)(store.data / "Claudetest", None)
    akte = Akte(store, today=lambda: "2026-11-24")
    v = store.create_case("Amtsgericht Forderung TÜV", "Versicherungen", "")
    d, _ = store.import_document(v, "Forderung.pdf", b"%PDF-1.4\nForderung")
    with closing(store.connect()) as db, db:
        db.execute("INSERT INTO dokumentseite(dokument_id,nummer,methode,text) VALUES(?,?,?,?)",
                   (d, 1, "pdf", "Amtsgericht Rostock\nZahlen Sie 180,98 € bis zum 15.12.2026."))
    gesendet = []

    def falsch(anfrage, schluessel):
        gesendet.append((anfrage, schluessel))
        frage = anfrage["messages"][-1]["content"].split("</stand>\n\n", 1)[-1]
        if frage.startswith("Entwirf"):
            return {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(
                {"betreff": "Ihre Forderung", "brieftext": "Sehr geehrte Damen und Herren,\n\nich widerspreche.", "hinweise": "Aktenzeichen ergänzen"})}]}
        if frage.startswith("Analysiere"):
            return {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps({
                "zusammenfassung": "Mahnung über 180,98 €.", "rechtliche_bewertung": "Forderung zweifelhaft (§ 286 BGB).",
                "fristen": [{"datum": "15.12.2026", "was": "Zahlung"}], "risiken": "Mahnbescheid", "fehlende_angaben": "",
                "optionen": [{"titel": "Zahlen", "beschreibung": "b", "vorteile": "v", "nachteile": "n", "empfohlen": False},
                             {"titel": "Widersprechen", "beschreibung": "b", "vorteile": "v", "nachteile": "n", "empfohlen": True}]})}]}
        if "verboten" in frage:
            return {"stop_reason": "refusal", "content": []}
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Zahlung 180,98 € bis 15.12.2026."}],
                "usage": {"input_tokens": 10, "output_tokens": 5}}

    ki = ClaudeKI(store, akte, senden=falsch)
    try:
        ki.fragen(v, d, [{"rolle": "user", "text": "Was steht drin?"}])
        raise AssertionError("Ohne Schlüssel darf nichts gesendet werden")
    except ValueError:
        assert not gesendet
    try:
        ki.schluessel_setzen("falsch")
        raise AssertionError("Unplausibler Schlüssel muss abgelehnt werden")
    except ValueError:
        pass
    assert ki.schluessel_setzen("sk-ant-test-1234")["endung"] == "1234"
    assert (store.data / "claude_schluessel").stat().st_mode & 0o077 == 0
    r = ki.fragen(v, d, [], "zusammenfassen")
    anfrage, schluessel = gesendet[-1]
    assert schluessel == "sk-ant-test-1234" and anfrage["model"] == MODELL and anfrage["fallbacks"] == "default"
    assert anfrage["system"][1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"} and "cache_control" not in anfrage
    assert anfrage["system"][2]["cache_control"] == {"type": "ephemeral"}
    assert anfrage["output_config"]["effort"] == "medium" and r["kontext"]["kosten_usd"] == round((10 * 4 + 5 * 20) / 1e6, 4)
    assert kosten({"input_tokens": 1000, "cache_read_input_tokens": 50000, "cache_creation_input_tokens": 3000,
                   "cache_creation": {"ephemeral_1h_input_tokens": 2000, "ephemeral_5m_input_tokens": 1000},
                   "output_tokens": 2000}, STUFEN["gruendlich"]) == round((1000 * 4 + 50000 * 0.2 + 2000 * 8 + 1000 * 5 + 2000 * 20) / 1e6, 4)
    assert ki.stufe_setzen("sparsam")["stufe"] == "sparsam"
    ki.fragen(v, d, [], "zusammenfassen")
    assert gesendet[-1][0]["model"] == "claude-haiku-5-5" and "fallbacks" not in gesendet[-1][0]
    ki.stufe_setzen("ausgewogen")
    ki.fragen(v, d, [], "zusammenfassen")
    assert gesendet[-1][0]["model"] == "claude-sonnet-5-5"
    ki.stufe_setzen("gruendlich")
    assert "180,98" in anfrage["system"][1]["text"] and f"GEWÄHLTES SCHREIBEN: D{d}" in anfrage["messages"][-1]["content"]
    assert "Amtsgericht Forderung TÜV" in anfrage["messages"][-1]["content"] and r["text"].startswith("Zahlung")
    assert "FAKTENREGISTER" in anfrage["system"][1]["text"] and "180,98 €" in anfrage["system"][1]["text"].split("FAKTENREGISTER")[1]
    assert "15.12.2026" in anfrage["system"][1]["text"].split("FAKTENREGISTER")[1]
    r = ki.fragen(v, d, [], "ueberarbeiten", anweisung="kürzer", entwurf="Sehr geehrte Damen und Herren, nein.",
                  empfaenger="Amtsgericht Rostock")
    letzte = gesendet[-1][0]["messages"][-1]["content"]
    assert "<mein_entwurf>" in letzte and "kürzer" in letzte and "Amtsgericht Rostock" in letzte
    assert gesendet[-1][0]["output_config"]["format"]["type"] == "json_schema"
    r = ki.fragen(v, d, [], "bewerten", gespraech="g1")
    gespeichert = ki.verlauf(v, d, "bewerten")[0]
    assert gespeichert["id"] == r["id"] and gespeichert["daten"]["bewertung"]["optionen"][1]["titel"] == "Widersprechen"
    assert gespeichert["gespraech"] == "g1" and gespeichert["antwort"].startswith("ZUSAMMENFASSUNG")
    assert gesendet[-1][0]["output_config"]["format"]["schema"] is BEWERTUNG_SCHEMA
    assert r["bewertung"]["optionen"][1]["empfohlen"] and "OPTION 2 (empfohlen): Widersprechen" in r["text"]
    r = ki.fragen(v, d, [], "antwort", bewertung=r["text"], option="Widersprechen: Termin fand nie statt")
    letzte = gesendet[-1][0]["messages"][-1]["content"]
    assert "<bewertung>" in letzte and "genau diese Linie" in letzte and "Termin fand nie statt" in letzte
    r = ki.fragen(v, d, [], "antwort")
    assert gesendet[-1][0]["output_config"]["format"]["type"] == "json_schema"
    assert r["betreff"] == "Ihre Forderung" and r["brieftext"].startswith("Sehr geehrte")
    assert brieftext_saeubern("**Sehr geehrte**\n\n\n\n* Punkt\n## Titel") == "**Sehr geehrte**\n\n– Punkt\nTitel"
    try:
        ki.fragen(v, d, [{"rolle": "user", "text": "verboten"}])
        raise AssertionError("Ablehnung muss gemeldet werden")
    except ValueError as fehler:
        assert "abgelehnt" in str(fehler)

    # Kontext: eigene Schreiben, Notizen und alle Dokumente gehen vollständig und in zeitlicher Reihenfolge mit
    alt, _ = store.import_document(v, "Mahnung.pdf", b"%PDF-1.4\nMahnung alt")
    with closing(store.connect()) as db, db:
        db.execute("INSERT INTO dokumentseite(dokument_id,nummer,methode,text) VALUES(?,?,?,?)",
                   (alt, 1, "pdf", "Erste Mahnung über 180,98 €. " + "Langer Vertragstext. " * 400 + "SCHLUSSKLAUSEL-ALT"))
    akte.eintrag_anlegen(v, {"art": "eingang", "titel": "Erste Mahnung", "datum": "2026-10-01", "dokument_id": alt})
    entw = akte.eintrag_anlegen(v, {"art": "entwurf", "titel": "Widerspruch", "datum": "2026-10-10",
                                    "text": "Ich bestreite die Forderung, da der TÜV-Termin nie stattfand. " + "Begründung. " * 300 + "ENDE-MEINES-BRIEFS",
                                    "brief": {"betreff": "Widerspruch gegen Mahnung", "empfaenger": "Inkasso GmbH"}})
    akte.versand_erfassen(entw, {"art": "Einschreiben", "datum": "2026-10-11", "empfaenger": "Inkasso GmbH\nHauptstr. 1"})
    akte.eintrag_anlegen(v, {"art": "telefonat", "titel": "Anruf Inkasso", "datum": "2026-10-20",
                             "text": "Ratenzahlung abgelehnt, Sachbearbeiterin Frau Kurz."})
    r = ki.fragen(v, d, [], "zusammenfassen")
    unterlagen_vorher = gesendet[-1][0]["system"][1]["text"]
    akte_text = gesendet[-1][0]["system"][1]["text"] + gesendet[-1][0]["system"][2]["text"]
    chronik_text = gesendet[-1][0]["system"][2]["text"]
    for muss in ("ENDE-MEINES-BRIEFS", "Versand per Einschreiben am 2026-10-11", "Ratenzahlung abgelehnt",
                 "SCHLUSSKLAUSEL-ALT", "Widerspruch gegen Mahnung", "MEIN SCHREIBEN (versendet)"):
        assert muss in akte_text, muss
    assert akte_text.count("ENDE-MEINES-BRIEFS") == 1, "versendeter Entwurf darf nicht doppelt erscheinen"
    assert chronik_text.index("Erste Mahnung") < chronik_text.index("Widerspruch gegen Mahnung") < chronik_text.index("Ratenzahlung")
    # Zwischenspeicher: eine neue Notiz und ein anderes gewähltes Dokument lassen die Unterlagen unverändert
    akte.eintrag_anlegen(v, {"art": "notiz", "titel": "Neue Notiz", "datum": "2026-11-24", "text": "NOTIZ-NEU"})
    ki.fragen(v, alt, [], "zusammenfassen")
    assert gesendet[-1][0]["system"][1]["text"] == unterlagen_vorher and "NOTIZ-NEU" in gesendet[-1][0]["system"][2]["text"]
    assert gesendet[-1][0]["system"][0] == {"type": "text", "text": SYSTEM}
    assert r["kontext"]["eigene_schreiben"] == 1 and not r["kontext"]["gekuerzt"]
    # Obergrenze: gekürzt wird nur das ältere fremde Dokument, nie das eigene Schreiben oder das gewählte Schreiben
    global MAX_KONTEXT
    alt_grenze, MAX_KONTEXT = MAX_KONTEXT, 6000
    try:
        r = ki.fragen(v, d, [], "zusammenfassen")
    finally:
        MAX_KONTEXT = alt_grenze
    akte_text = gesendet[-1][0]["system"][1]["text"] + gesendet[-1][0]["system"][2]["text"]
    assert "SCHLUSSKLAUSEL-ALT" not in akte_text.split("FAKTENREGISTER")[0] and "ENDE-MEINES-BRIEFS" in akte_text and "180,98 € bis zum 15.12" in akte_text
    assert len(r["kontext"]["gekuerzt"]) == 1 and r["kontext"]["fakten"] >= 2
    # Einschätzung von dritter Seite: als solche gekennzeichnet in der Chronik
    akte.eintrag_anlegen(v, {"art": "notiz", "typ": EINSCHAETZUNG, "titel": "Einschätzung: RA Müller", "datum": "2026-11-20",
                             "text": "Forderung verjährt, Einrede erheben."})
    ki.fragen(v, d, [], "zusammenfassen")
    assert "EINSCHÄTZUNG VON DRITTER SEITE · Einschätzung: RA Müller" in gesendet[-1][0]["system"][2]["text"]
    assert "Forderung verjährt" in gesendet[-1][0]["system"][2]["text"]
    # Statusliste: eigene Werte, Reihenfolge, feste Werte bleiben, verwendete nicht entfernbar, Umbenennen
    liste = akte.statusliste()
    assert liste[0] == "Offen" and "Erledigt" in liste
    neu = ["Erledigt", "Offen", "Klage eingereicht", "Schreiben verfassen", "Schreiben abgeschickt"]
    assert akte.statusliste_setzen(neu)["statuses"] == neu and akte.statusliste() == neu
    akte.vorgang_aendern(v, {"status": "Klage eingereicht"})
    for falsch_liste in (["Offen", "Schreiben verfassen", "Schreiben abgeschickt"], ["Erledigt", "Offen", "Schreiben verfassen", "Schreiben abgeschickt"]):
        try:
            akte.statusliste_setzen(falsch_liste)
            raise AssertionError("fester oder verwendeter Status darf nicht verschwinden")
        except ValueError:
            pass
    akte.statusliste_setzen(["Offen", "Verhandlung", "Schreiben verfassen", "Schreiben abgeschickt", "Erledigt"],
                            {"Klage eingereicht": "Verhandlung"})
    assert akte.akte(v)["status"] == "Verhandlung"
    # ChatGPT über Export: Paket, Auftrag, Übernahme der Antwort
    from chatgpt_paket import test_chatgpt
    test_chatgpt(ki, v, d)
    assert ki.anbieter() == "claude" and ki.anbieter_setzen("chatgpt")["anbieter"] == "chatgpt"
    r = ki.uebernehmen(v, d, "antwort", "=== BETREFF ===\nWiderspruch\n=== BRIEFTEXT ===\nSehr geehrte Damen und Herren,\n\nnein.\n=== ENDE ===")
    assert r["betreff"] == "Widerspruch" and ki.verlauf(v, d)[0]["daten"]["brieftext"].endswith("nein.")
    r = ki.uebernehmen(v, d, "bewerten", "Die Forderung ist unbegründet, weil …")
    assert r["aufgabe"] == "bewerten" and ki.verlauf(v, d, "bewerten")[0]["stufe"] == "ChatGPT"
    ki.anbieter_setzen("claude")
    # Gemini: gleiche Anfrage, umgesetzt ins Gemini-Format; Antwort zurück in die gemeinsame Form
    try:
        ki.gemini_setzen("falsch mit Leerzeichen")
        raise AssertionError("unplausibler Gemini-Schlüssel")
    except ValueError:
        pass
    assert ki.gemini_setzen("AQ.Ab8Test_neues-Format.1234")["gemini"]["endung"] == "1234"  # neueres Schlüsselformat
    ki.gemini_setzen("AIzaTest1234567890abcdef", "gemini-test-1")
    ki.anbieter_setzen("gemini")
    assert ki.status()["bereit"] and ki.status()["gemini"]["modell"] == "gemini-test-1"
    an_gemini = []

    def gemini_falsch(modell, anfrage, schluessel):
        an_gemini.append((modell, anfrage, schluessel))
        frage = anfrage["contents"][-1]["parts"][0]["text"].split("</stand>\n\n", 1)[-1]
        text = json.dumps({"betreff": "Widerspruch", "brieftext": "Sehr geehrte Damen und Herren,\n\n**nein**.", "hinweise": ""}) \
            if frage.startswith("Entwirf") else "Zusammenfassung von Gemini."
        return {"candidates": [{"content": {"parts": [{"text": "…", "thought": True}, {"text": text}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 1000, "cachedContentTokenCount": 800, "candidatesTokenCount": 50, "thoughtsTokenCount": 20}}
    ki.gemini_senden = gemini_falsch
    vorher = len(gesendet)
    r = ki.fragen(v, d, [], "zusammenfassen")
    modell, g_anfrage, g_schluessel = an_gemini[-1]
    assert len(gesendet) == vorher, "bei Gemini darf nichts an Claude gehen"
    assert modell == "gemini-test-1" and g_schluessel == "AIzaTest1234567890abcdef" and r["text"] == "Zusammenfassung von Gemini."
    assert "UNTERLAGEN" in g_anfrage["systemInstruction"]["parts"][0]["text"] and g_anfrage["contents"][-1]["role"] == "user"
    assert r["kontext"]["stufe"] == "Gemini" and r["kontext"]["kosten_usd"] == 0 and r["kontext"]["token"]["gelesen"] == 800
    r = ki.fragen(v, d, [], "antwort")
    schema = an_gemini[-1][1]["generationConfig"]["responseSchema"]
    assert "additionalProperties" not in json.dumps(schema) and r["brieftext"].endswith("**nein**.")
    ki.gemini_senden = lambda m, a, s: {"candidates": [{"finishReason": "SAFETY"}]}
    try:
        ki.fragen(v, d, [], "zusammenfassen")
        raise AssertionError("Gemini-Sperre muss gemeldet werden")
    except ValueError as fehler:
        assert "Gemini" in str(fehler)
    # Ausweichen: gewähltes Modell nicht verfügbar (404) → nächstes Modell
    versuche = []

    def http_falsch(methode, url, daten, schluessel):
        versuche.append(url.rsplit("/", 1)[-1])
        if "gemini-alt" in url:
            raise GeminiFehler("nicht verfügbar", 404)
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}]}
    ki._gemini_http = http_falsch
    assert ki._gemini_senden("gemini-alt", {}, "k")["_modell"] == GEMINI_ERSATZ[0] and len(versuche) == 2
    # Kontingent (429): Tagesgrenze → Modell sperren und ausweichen; Minutengrenze → kurz warten und wiederholen
    assert gemini_wartezeit({"error": {"details": [{"@type": "x.RetryInfo", "retryDelay": "72943s"}]}}) == 72943
    from datetime import datetime, timezone
    assert bis_mitternacht_pazifik(datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)) == 17 * 3600  # 16 Uhr MEZ → 9 Uhr MEZ
    assert gemini_wartezeit({"error": {"details": [{"violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]}]}}) == 60
    assert gemini_wartezeit({"error": {"details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}) > 60
    assert gemini_wartezeit({"error": {"message": "Quota exceeded"}}) > 60  # ohne Angabe: Tagesgrenze
    assert dauer(72943) == "20 Std. 16 Min." and dauer(59) == "1 Min." and dauer(3600) == "1 Std." and dauer(400) == "7 Min."
    assert re.search(r"um \d\d:\d\d Uhr \(in 20 Std\. 16 Min\.\)$", uhrzeit_ab(72943))
    versuche.clear()
    minute = {"n": 0}
    geschlafen = []
    ki._schlafen = geschlafen.append

    def http_kontingent(methode, url, daten, schluessel):
        modell = url.rsplit("/", 1)[-1].split(":")[0]
        versuche.append(modell)
        if modell == "gemini-tag":
            raise GeminiFehler("Kontingent", 429, 72943)
        if modell == GEMINI_ERSATZ[0] and minute["n"] == 0:
            minute["n"] += 1
            raise GeminiFehler("Kontingent", 429, 5)
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}]}
    ki._gemini_http = http_kontingent
    assert ki._gemini_senden("gemini-tag", {}, "k")["_modell"] == GEMINI_ERSATZ[0]
    assert versuche == ["gemini-tag", GEMINI_ERSATZ[0], GEMINI_ERSATZ[0]] and geschlafen == [5.5]
    assert ki._gemini_sperren()["gemini-tag"] > time.time() + 70000
    versuche.clear()
    ki._gemini_senden("gemini-tag", {}, "k")
    assert versuche == [GEMINI_ERSATZ[0]], "gesperrtes Modell wird übersprungen"
    with closing(store.connect()) as db, db:
        db.execute("DELETE FROM einstellung WHERE schluessel='gemini_gesperrt'")
    # Grok als Rückfall, wenn Gemini für alle Modelle 429 meldet
    ki.gemini_senden = lambda m, a, s: (_ for _ in ()).throw(GeminiFehler("erschöpft", 429, 70000))
    try:
        ki.fragen(v, d, [], "zusammenfassen")
        raise AssertionError("ohne Grok-Schlüssel muss der Kontingentfehler ankommen")
    except ValueError as fehler:
        assert "Kontingent" in str(fehler) or "erschöpft" in str(fehler)
    ki.grok_setzen("xai-Test1234567890abcdefgh", "grok-test")
    an_grok = []

    def grok_falsch(anfrage, schluessel):
        an_grok.append((anfrage, schluessel))
        inhalt = json.dumps({"betreff": "B", "brieftext": "Sehr geehrte …", "hinweise": ""}) if "response_format" in anfrage else "Grok sagt hallo."
        return {"choices": [{"message": {"content": inhalt}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 40, "prompt_tokens_details": {"cached_tokens": 600}}}
    ki.grok_senden = grok_falsch
    r = ki.fragen(v, d, [], "zusammenfassen")
    g_anfrage, g_schluessel = an_grok[-1]
    assert r["text"] == "Grok sagt hallo." and g_schluessel == "xai-Test1234567890abcdefgh" and g_anfrage["model"] == "grok-test"
    assert g_anfrage["messages"][0]["role"] == "system" and "UNTERLAGEN" in g_anfrage["messages"][0]["content"]
    assert r["kontext"]["stufe"].startswith("Grok") and r["kontext"]["kosten_usd"] is None and r["kontext"]["token"]["gelesen"] == 600
    r = ki.fragen(v, d, [], "antwort")
    assert an_grok[-1][0]["response_format"]["json_schema"]["strict"] and r["betreff"] == "B"
    ki.grok_setzen(rueckfall=False)
    try:
        ki.fragen(v, d, [], "zusammenfassen")
        raise AssertionError("abgeschalteter Rückfall")
    except ValueError:
        pass
    ki.grok_setzen("", rueckfall=True)
    ki.anbieter_setzen("claude")
    ki.gemini_setzen("")
    # Erinnerung: Wiedervorlage zum Brief mit Erinnerungsdatum, Hinweis auf späteren Eingang
    brief = akte.eintrag_anlegen(v, {"art": "entwurf", "titel": "Aufforderung", "datum": "2026-11-24", "text": "Antwort binnen 10 Tagen."})
    try:
        akte.frist_anlegen(v, {"art": "wiedervorlage", "titel": "Antwort", "faellig_am": "2026-12-04", "erinnern_am": "2026-12-05"})
        raise AssertionError("Erinnerung nach Fälligkeit darf nicht gehen")
    except ValueError:
        pass
    fid = akte.frist_anlegen(v, {"art": "wiedervorlage", "titel": "Antwort erwartet", "faellig_am": "2026-12-04",
                                 "erinnern_am": "2026-12-02", "eintrag_id": brief})
    time.sleep(1.1)
    akte.eintrag_anlegen(v, {"art": "eingang", "titel": "Antwort Gegenseite", "datum": "2026-11-30"})
    f = next(x for x in akte.fristen_alle() if x["id"] == fid)
    assert f["erinnern_am"] == "2026-12-02" and f["eintrag_id"] == brief and f["neuer_eingang"] == "2026-11-30"
    akte.frist_aendern(fid, {"erinnern_am": "2026-12-01"})
    assert next(x for x in akte.fristen_alle() if x["id"] == fid)["erinnern_am"] == "2026-12-01"
    # Zitate prüfen: nur Text und Wortlaut gehen hinaus, nicht die Akte
    from gesetze import Gesetze
    seite = ('<span class="jnenbez">&#167; 362</span><span class="jnentitel">Erl&ouml;schen durch Leistung</span>'
             '<div class="jurAbsatz">(1) Das Schuldverhältnis erlischt durch Leistung.</div>').encode("iso-8859-1")
    g = Gesetze(store.data / "Gesetze", lambda url: (seite, "text/html; charset=iso-8859-1"))
    vorher = len(gesendet)
    ki.senden = lambda anfrage, s: (gesendet.append((anfrage, s)) or {"stop_reason": "end_turn", "usage": {"input_tokens": 100, "output_tokens": 50},
        "content": [{"type": "text", "text": json.dumps({"pruefungen": [{"vorschrift": "§ 362 BGB", "ergebnis": "passt", "begruendung": "Erfüllung."}]})}]})
    r = ki.zitate_pruefen("Die Forderung ist nach § 362 Abs. 1 BGB erloschen.", g, gespeichert["id"])
    assert next(g for g in ki.verlauf(v, d, "bewerten") if g["id"] == gespeichert["id"])["zitate"]["pruefungen"][0]["ergebnis"] == "passt"
    anfrage = gesendet[-1][0]
    assert len(gesendet) == vorher + 1 and "Schuldverhältnis erlischt" in anfrage["messages"][0]["content"]
    assert "AKTE" not in json.dumps(anfrage) and r["pruefungen"][0]["ergebnis"] == "passt" and r["kosten_usd"] > 0
    try:
        ki.zitate_pruefen("Ohne Paragrafen.", g)
        raise AssertionError("ohne Zitat darf nichts gesendet werden")
    except ValueError:
        assert len(gesendet) == vorher + 1
    ki.schluessel_setzen("")
    assert not ki.status()["eingerichtet"]
