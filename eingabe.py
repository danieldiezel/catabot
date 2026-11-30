"""Liest eine Telegram-Nachricht: geteilter Catawiki-Link, Titel, Gebot, Schätzung."""
import re
from urllib.parse import unquote

from catawiki import geld, los_ids

URL = re.compile(r"https?://\S+")
BETRAG = r"€?\s*(\d[\d.,]*)\s*(?:€|eur|euro)?"
GEBOT = re.compile(r"(?:gebot|bid|aktuell|steht bei|bei)\s*:?\s*" + BETRAG, re.I)
SCHAETZUNG = re.compile(r"sch[äa]tz\w*\s*:?\s*" + BETRAG + r"\s*(?:-|–|bis|to)\s*" + BETRAG, re.I)
VERSAND = re.compile(r"(?:versand|porto|shipping)\s*:?\s*" + BETRAG, re.I)
LAND = re.compile(r"(?:land|verkäufer aus|verkaeufer aus)\s*:?\s*([A-Za-zÄÖÜäöü]{2,20})\b", re.I)
EURO_BETRAG = re.compile(r"(\d[\d.,]*)\s*(?:€|eur\b|euro\b)|€\s*(\d[\d.,]*)", re.I)
NUR_ZAHL = re.compile(r"^\s*€?\s*(\d[\d.,]*)\s*(?:€|eur|euro)?\s*$", re.I)
FLOSKELN = [r"sieh dir (dieses|das) (objekt|los) (auf catawiki )?an:?", r"schau dir .*? an:?",
            r"check out this (object|lot)( on catawiki)?:?", r"auf catawiki", r"on catawiki",
            r"entdeckt auf catawiki:?"]


def slug_titel(url: str):
    m = re.search(r"/l/\d{6,}-([a-z0-9-]+)", unquote(url).lower())
    if not m:
        return None
    return " ".join(w for w in m.group(1).split("-") if w)


def lies(text: str) -> dict:
    ergebnis = {"titel": None, "gebot": None, "schaetzung_tief": None, "schaetzung_hoch": None,
                "versand": None, "land": None, "id": None, "url": None, "nur_zahl": None}
    m = NUR_ZAHL.match(text)
    if m:
        ergebnis["nur_zahl"] = geld(m.group(1))
        return ergebnis

    rest = text
    urls = URL.findall(text)
    for u in urls:
        rest = rest.replace(u, " ")
    ids = los_ids(" ".join(urls))
    if ids:
        ergebnis["id"] = ids[0]
        ergebnis["url"] = next(u for u in urls if str(ids[0]) in unquote(u))

    m = SCHAETZUNG.search(rest)
    if m:
        ergebnis["schaetzung_tief"], ergebnis["schaetzung_hoch"] = geld(m.group(1)), geld(m.group(2))
        rest = rest.replace(m.group(0), " ")
    m = VERSAND.search(rest)
    if m:
        ergebnis["versand"] = geld(m.group(1))
        rest = rest.replace(m.group(0), " ")
    m = GEBOT.search(rest)
    if m:
        ergebnis["gebot"] = geld(m.group(1))
        rest = rest.replace(m.group(0), " ")
    if ergebnis["gebot"] is None:
        m = EURO_BETRAG.search(rest)
        if m:
            ergebnis["gebot"] = geld(m.group(1) or m.group(2))
            rest = rest.replace(m.group(0), " ")
    m = LAND.search(rest)
    if m:
        ergebnis["land"] = m.group(1)
        rest = rest.replace(m.group(0), " ")

    for f in FLOSKELN:
        rest = re.sub(f, " ", rest, flags=re.I)
    titel = re.sub(r"\s+", " ", rest).strip(" :-–,\n")
    if not titel and ergebnis["url"]:
        titel = slug_titel(ergebnis["url"])
    ergebnis["titel"] = titel or None
    return ergebnis
