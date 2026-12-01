"""Liest den kopierten Text einer Catawiki-Losseite (im Browser/App: Alles auswählen -> Kopieren).

Catawiki blockt automatische Abrufe vom Pi. Deshalb kommt alles aus dem Text, den du selbst
kopierst: Titel, Los-Nr., aktuelles Gebot, Ende, Schätzung, Versand, Land und die Details
(Gewicht, Feingehalt, Karat, Farbe, Reinheit ...).
"""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from catawiki import geld, los_ids, los_url

BERLIN = ZoneInfo("Europe/Berlin")

# Felder aus dem Details-Block: Schlüssel steht in einer Zeile, Wert in der nächsten
DETAIL_FELDER = {
    "gesamtgewicht": ["Gesamtgewicht"],
    "feingehalt": ["Feingehalt des Materials", "Feinheit"],
    "metall": ["Metall", "Edelmetall"],
    "ct_gesamt": ["Karatgewicht gesamt", "Total carat weight of all stones"],
    "ct_haupt": ["Gewicht Hauptstein (in Karat)"],
    "ct_neben": ["Gesamtgewicht der umgebenden Steine"],
    "anzahl_diamanten": ["Anzahl der Diamanten"],
    "anzahl_steine": ["Anzahl der Edelsteine", "Stückzahl"],
    "farbe": ["Diamant-Farbgrad"],
    "reinheit": ["Reinheitsgrad Diamant"],
    "schliffguete": ["Cut grade"],
    "labor": ["Zertifizierung"],
    "diamanttyp": ["Diamanttyp"],
    "fluoreszenz": ["Fluorescence"],
    "form": ["Form"],
    "hauptstein": ["Hauptstein", "Hauptmineral"],
    "nebensteine": ["Umliegende Steine"],
    "gewicht": ["Gewicht"],
    "fancy_intensitaet": ["Intensität der Fancy-Farbe"],
    "zustand": ["Zustand"],
}

UNWICHTIG = re.compile(r"^(#\d|\d+$|Alle Fotos|Heute|Morgen|Zurück|Suchen nach|Verkaufen$|Hilfe$|"
                       r"de$|Daniel$|Cyber Monday|Black Friday)", re.I)


def _zeilen(text):
    return [z.strip() for z in text.replace("\r", "").split("\n")]


def _naechste(zeilen, i):
    for z in zeilen[i + 1:i + 6]:
        if z:
            return z
    return None


def _details(zeilen):
    """Erstes Vorkommen jedes Schlüssels nach der Überschrift 'Details' (sonst irgendwo)."""
    try:
        start = max(i for i, z in enumerate(zeilen) if z == "Details")
    except ValueError:
        start = 0
    gefunden = {}
    for feld, schluessel in DETAIL_FELDER.items():
        for bereich in (zeilen[start:], zeilen):
            for i, z in enumerate(bereich):
                if z in schluessel:
                    gefunden[feld] = _naechste(bereich, i)
                    break
            if feld in gefunden:
                break
    return gefunden


def _titel(zeilen, text):
    # Zeile nach "16/40" (Position in der Auktion)
    for i, z in enumerate(zeilen):
        if re.fullmatch(r"\d{1,4}/\d{1,4}", z):
            t = _naechste(zeilen, i)
            if t and not t.isdigit():
                return t
    # Bildunterschrift "Titel #1.0"
    m = re.search(r"^(.{8,}?)\s+#\d+\.\d+\s*$", text, re.M)
    if m:
        return m.group(1).strip()
    # Zeile vor der KI-Zusammenfassung
    for i, z in enumerate(zeilen):
        if z.startswith("KI-gestützte Zusammenfassung") and i:
            for v in reversed(zeilen[max(0, i - 3):i]):
                if v:
                    return v[:140]
    for z in zeilen:
        if len(z) > 15 and not UNWICHTIG.match(z):
            return z[:140]
    return None


def _dauer(text):
    """'Endet in 6h 05m 57s' / '6d 57m 55s' -> timedelta."""
    m = re.search(r"Endet in\s+((?:\d+\s*[dhms]\s*)+)", text)
    if not m:
        return None
    teile = dict((e, int(z)) for z, e in re.findall(r"(\d+)\s*([dhms])", m.group(1)))
    return timedelta(days=teile.get("d", 0), hours=teile.get("h", 0),
                     minutes=teile.get("m", 0), seconds=teile.get("s", 0))


def _ende(text, jetzt):
    """Absolute Angabe ('Heute 15:23') hat Vorrang, weil der Text auch später eingefügt werden
    kann. 'Endet in ...' liefert die Sekunden, wenn es zur absoluten Zeit passt."""
    relativ = None
    d = _dauer(text)
    if d is not None:
        relativ = jetzt + d
    else:
        m = re.search(r"(\d{2})\s*Tage?\s*(\d{2})\s*Stunden?\s*(\d{2})\s*Minuten", text)
        if m:
            relativ = jetzt + timedelta(days=int(m.group(1)), hours=int(m.group(2)),
                                        minutes=int(m.group(3)))
    m = re.search(r"\b(Heute|Morgen)\s+(\d{1,2}):(\d{2})", text)
    if m:
        lokal = jetzt.astimezone(BERLIN)
        tag = lokal.date() + timedelta(days=1 if m.group(1) == "Morgen" else 0)
        absolut = datetime(tag.year, tag.month, tag.day, int(m.group(2)), int(m.group(3)),
                           tzinfo=BERLIN)
        if relativ and abs((relativ - absolut).total_seconds()) <= 90:
            return relativ
        return absolut
    return relativ


def _land(text, zeilen):
    m = re.search(r"€\s*aus:\s*([^,\n]+)", text) or re.search(r"\baus:\s*([^,\n]+),\s*Lieferung", text)
    if m:
        return m.group(1).split("(")[0].strip()
    m = re.search(r"Versandland:\s*([A-Z]{2})", text)
    if m:
        return m.group(1)
    for i, z in enumerate(zeilen):
        if z == "Verkauft von":
            for j in range(i + 1, min(i + 8, len(zeilen))):
                if zeilen[j] == "Folgen":
                    land = _naechste(zeilen, j)
                    return land.split("(")[0].strip() if land else None
    if "Versand aus der EU" in text:
        return "EU"
    return None


def _versand(text):
    if re.search(r"Kostenloser Versand", text):
        return 0.0
    m = re.search(r"Versand nach Deutschland:\s*€\s*([\d.,]+)", text)
    if m:
        return geld(m.group(1))
    m = re.search(r"([\d.,]+)\s*€\s*aus:", text)
    if m:
        return geld(m.group(1))
    return None


def ist_seitentext(text: str) -> bool:
    return bool(re.search(r"Aktuelles Gebot|Startpreis|Endgebot|Vom Verkäufer bereitgestellte "
                          r"Beschreibung|Käuferschutzgebühr", text))


def _hauptteil(text):
    """Nur das eigene Los: alles ab 'Andere Objekte von' / 'Ähnliche Objekte' gehört zu anderen Losen."""
    ende = len(text)
    for marke in ("\nAndere Objekte von", "\nÄhnliche Objekte", "\nFür Sie aus der Kategorie"):
        i = text.find(marke)
        if i != -1:
            ende = min(ende, i)
    return text[:ende]


def lies(text: str, jetzt=None) -> dict:
    jetzt = jetzt or datetime.now(BERLIN)
    text = _hauptteil(text)
    zeilen = _zeilen(text)
    los = {"id": None, "url": None, "titel": _titel(zeilen, text), "gebot": None,
           "schaetzung_tief": None, "schaetzung_hoch": None, "versand": _versand(text),
           "land": _land(text, zeilen), "ende": _ende(text, jetzt), "mindestpreis": None,
           "hoechstbieter": None, "verkaeufer": None, "anzahl_gebote": None,
           "beschreibung": None}

    m = re.search(r"Nr\.\s*(\d{6,})", text)
    if m:
        los["id"] = int(m.group(1))
    else:
        ids = los_ids(text)
        los["id"] = ids[0] if ids else None
    if los["id"]:
        los["url"] = los_url(los["id"])

    m = re.search(r"(?:Aktuelles Gebot|Startpreis|Endgebot)\s*€\s*([\d.,]+)", text)
    if m:
        los["gebot"] = geld(m.group(1))

    m = re.search(r"(?:Einzelhandelsschätzung|Schätzung)\s*€\s*([\d.,]+)\s*[-–]\s*€\s*([\d.,]+)", text)
    if m:
        los["schaetzung_tief"], los["schaetzung_hoch"] = geld(m.group(1)), geld(m.group(2))

    if re.search(r"Ohne mindestpreis", text, re.I):
        los["mindestpreis"] = "ohne"
    elif "Mindestpreis nicht erreicht" in text:
        los["mindestpreis"] = "nicht erreicht"
    elif "Mindestpreis erreicht" in text:
        los["mindestpreis"] = "erreicht"

    # Gebotsliste: steht "Sie" ganz oben, bist du Höchstbieter
    m = re.search(r"(\d+)\s*Gebote?\s*\n", text)
    if m:
        los["anzahl_gebote"] = int(m.group(1))
    m = re.search(r"\d+\s*Interessierte\s*\n\s*(\S+)", text)
    if m:
        los["hoechstbieter"] = m.group(1) == "Sie"
    if "Gebot zu niedrig" in text and los["hoechstbieter"] is None:
        los["hoechstbieter"] = True

    for i, z in enumerate(zeilen):
        if z == "Verkauft von":
            los["verkaeufer"] = _naechste(zeilen, i)
            break

    m = re.search(r"\n([^\n]{30,600})\n\s*KI-gestützte Zusammenfassung", text)
    if m:
        los["beschreibung"] = m.group(1).strip()

    if los["titel"]:
        if re.match(r"ohne mindestpreis\s*[-–]\s*", los["titel"], re.I):
            los["mindestpreis"] = los["mindestpreis"] or "ohne"
        los["titel"] = re.sub(r"^ohne mindestpreis\s*[-–]\s*", "", los["titel"], flags=re.I)
    los["details"] = _details(zeilen)
    return los
