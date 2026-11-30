"""Hilfsfunktionen rund um Catawiki-Texte (kein Abruf der Website).

Catawiki blockt automatische Abrufe. Der Bot liest deshalb nur, was Catawiki dir
selbst schickt (Mails) oder was du ihm schickst (Telegram).
"""
import re
from urllib.parse import unquote

LOS_ID = re.compile(r"catawiki\.[a-z.]+/(?:[a-z]{2}/)?l/(\d{6,})")


def geld(wert):
    """Liest 1500, "1.500", "1.234,50 €", "€ 99", {"EUR": 12}."""
    if wert is None:
        return None
    if isinstance(wert, (int, float)):
        return float(wert)
    if isinstance(wert, dict):
        for k in ("EUR", "eur", "amount", "value"):
            if k in wert:
                return geld(wert[k])
        return None
    z = re.sub(r"[^\d,.]", "", str(wert))
    if not z:
        return None
    if "," in z and "." in z:
        z = z.replace(".", "").replace(",", ".") if z.rfind(",") > z.rfind(".") else z.replace(",", "")
    elif "." in z and re.fullmatch(r"\d{1,3}(\.\d{3})+", z):
        z = z.replace(".", "")          # 1.500 = tausendfünfhundert
    elif "," in z and re.fullmatch(r"\d{1,3}(,\d{3})+", z):
        z = z.replace(",", "")          # 1,500 (englisch)
    else:
        z = z.replace(",", ".")
    try:
        return float(z)
    except ValueError:
        return None


def los_ids(text: str) -> list:
    """Alle Los-IDs aus Text oder (auch mehrfach URL-kodierten) Links."""
    t = text
    for _ in range(3):
        t = unquote(t)
    gesehen = []
    for m in LOS_ID.finditer(t):
        if m.group(1) not in gesehen:
            gesehen.append(m.group(1))
    return [int(x) for x in gesehen]


def los_url(lid) -> str:
    return f"https://www.catawiki.com/de/l/{lid}"


def eur(betrag) -> str:
    """Deutsche Schreibweise: 3.365 €"""
    return f"{betrag:,.0f} €".replace(",", ".")
