"""Abruf von Catawiki-Seiten und tolerante Auswertung.

Catawiki hat keine offizielle API. Die Seiten sind Next.js; die Daten stecken
im Skript __NEXT_DATA__. Weil sich die Struktur ändern kann, suchen wir Lose
rekursiv anhand typischer Felder statt über feste Pfade.
"""
import json
import re
import time
from datetime import datetime, timezone

import requests

import config

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
}

_sitzung = requests.Session()
_sitzung.headers.update(HEADERS)
_letzter_abruf = 0.0


def _hole(url: str) -> requests.Response:
    global _letzter_abruf
    warten = config.PAUSE_SEKUNDEN - (time.time() - _letzter_abruf)
    if warten > 0:
        time.sleep(warten)
    r = _sitzung.get(url, timeout=30)
    _letzter_abruf = time.time()
    if r.status_code in (403, 429):
        raise RuntimeError(f"Catawiki blockt ({r.status_code}) bei {url}")
    r.raise_for_status()
    return r


def next_data(html: str):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    return json.loads(m.group(1))


# --- tolerantes Auslesen ---------------------------------------------------
def _schluessel(d: dict, *namen):
    """Wert zum ersten passenden Schlüssel (Groß/Klein und _ egal)."""
    norm = {k.lower().replace("_", ""): k for k in d}
    for n in namen:
        k = norm.get(n.lower().replace("_", ""))
        if k is not None and d[k] not in (None, ""):
            return d[k]
    return None


def geld(wert):
    """Liest 123, "123", {"EUR": 123}, {"amount": 123}, {"value": 12300, "cents"...}."""
    if wert is None:
        return None
    if isinstance(wert, (int, float)):
        return float(wert)
    if isinstance(wert, str):
        z = re.sub(r"[^\d,.]", "", wert)
        if not z:
            return None
        if "," in z and "." in z:
            z = z.replace(".", "").replace(",", ".")
        else:
            z = z.replace(",", ".")
        try:
            return float(z)
        except ValueError:
            return None
    if isinstance(wert, dict):
        for k in ("EUR", "eur"):
            if k in wert:
                return geld(wert[k])
        cents = _schluessel(wert, "cents", "amountInCents", "valueInCents")
        if cents is not None:
            return geld(cents) / 100
        return geld(_schluessel(wert, "amount", "value", "price"))
    return None


def zeitpunkt(wert):
    """ISO-String oder Unix-Zeit (s/ms) -> aware datetime (UTC)."""
    if wert is None:
        return None
    if isinstance(wert, (int, float)):
        s = wert / 1000 if wert > 1e11 else wert
        return datetime.fromtimestamp(s, tz=timezone.utc)
    if isinstance(wert, str):
        try:
            dt = datetime.fromisoformat(wert.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _ist_los(d: dict) -> bool:
    lid = _schluessel(d, "id", "lotId")
    titel = _schluessel(d, "title", "lotTitle", "name")
    if not isinstance(titel, str) or not lid:
        return False
    try:
        if int(lid) < 1_000_000:
            return False
    except (TypeError, ValueError):
        return False
    hinweise = ("bid", "estimate", "close", "end", "auction", "url", "thumb", "image")
    return any(any(h in k.lower() for h in hinweise) for k in d)


def _schaetzung(d: dict):
    tief = hoch = None
    for k, v in d.items():
        kl = k.lower()
        if "estimat" not in kl:
            continue
        if isinstance(v, dict):
            tief = tief or geld(_schluessel(v, "min", "low", "from", "minimum"))
            hoch = hoch or geld(_schluessel(v, "max", "high", "to", "maximum"))
        elif any(x in kl for x in ("min", "low", "from")):
            tief = tief or geld(v)
        elif any(x in kl for x in ("max", "high", "to")):
            hoch = hoch or geld(v)
    return tief, hoch


def los_normalisieren(d: dict) -> dict:
    lid = int(_schluessel(d, "id", "lotId"))
    gebot = geld(_schluessel(d, "currentBidAmount", "currentBid", "highestBid",
                             "highestBidAmount", "bidAmount", "latestBidAmount",
                             "currentBidPrice"))
    if gebot is None:
        gebot = geld(_schluessel(d, "startingBid", "startBid", "openingBid")) or 0.0
    tief, hoch = _schaetzung(d)
    ende = zeitpunkt(_schluessel(d, "biddingEndTime", "biddingEndsAt", "closeAt",
                                 "closesAt", "closingTime", "endDate", "endTime",
                                 "auctionEndTime", "endsAt"))
    reserve = _schluessel(d, "reservePriceMet", "reserveMet", "isReservePriceMet")
    hat_reserve = _schluessel(d, "hasReservePrice", "reservePrice")
    verkaeufer = _schluessel(d, "seller", "shop") or {}
    land = score = None
    if isinstance(verkaeufer, dict):
        land = _schluessel(verkaeufer, "country", "countryCode", "countryName")
        if isinstance(land, dict):
            land = _schluessel(land, "code", "isoCode", "name")
        score = _schluessel(verkaeufer, "score", "rating", "feedbackScore")
    land = land or _schluessel(d, "sellerCountry", "countryCode")
    score = score if score is not None else _schluessel(d, "sellerScore")
    versand = geld(_schluessel(d, "shippingCost", "shippingPrice", "shippingAmount"))
    url = _schluessel(d, "url", "lotUrl")
    if not isinstance(url, str) or not url.startswith("http"):
        url = config.LOS_URL.format(id=lid)
    beschreibung = _schluessel(d, "description", "subtitle", "lotDescription") or ""
    return {
        "id": lid,
        "titel": _schluessel(d, "title", "lotTitle", "name"),
        "beschreibung": beschreibung if isinstance(beschreibung, str) else "",
        "url": url,
        "gebot": gebot,
        "schaetzung_tief": tief,
        "schaetzung_hoch": hoch,
        "ende": ende,
        "reserve_erreicht": None if reserve is None else bool(reserve),
        "hat_reserve": None if hat_reserve is None else bool(hat_reserve),
        "land": land if isinstance(land, str) else None,
        "score": float(score) if isinstance(score, (int, float)) else None,
        "versand": versand,
    }


def finde_lose(obj, gefunden=None) -> dict:
    """Sucht rekursiv alle Los-Objekte; bei Dubletten gewinnt das mit mehr Feldern."""
    if gefunden is None:
        gefunden = {}
    if isinstance(obj, dict):
        if _ist_los(obj):
            try:
                los = los_normalisieren(obj)
                alt = gefunden.get(los["id"])
                felder = sum(v is not None for v in los.values())
                if not alt or felder > sum(v is not None for v in alt.values()):
                    gefunden[los["id"]] = los
            except (TypeError, ValueError):
                pass
        for v in obj.values():
            finde_lose(v, gefunden)
    elif isinstance(obj, list):
        for v in obj:
            finde_lose(v, gefunden)
    return gefunden


# --- öffentliche Funktionen ------------------------------------------------
def suche(begriff: str, seite: int = 1) -> list:
    url = config.SUCH_URL.format(q=requests.utils.quote(begriff), seite=seite)
    daten = next_data(_hole(url).text)
    if not daten:
        raise RuntimeError(f"Kein __NEXT_DATA__ auf {url} (Seitenaufbau geändert?)")
    return list(finde_lose(daten).values())


def los_details(lid: int):
    daten = next_data(_hole(config.LOS_URL.format(id=lid)).text)
    if not daten:
        return None
    lose = finde_lose(daten)
    return lose.get(lid)


def gebote_batch(ids: list) -> dict:
    """Aktuelle Gebote über die interne Bieten-API; leer, falls nicht verfügbar."""
    if not ids:
        return {}
    try:
        r = _hole(config.BIETEN_API.format(ids=",".join(map(str, ids))))
        return finde_lose(r.json())
    except Exception:
        return {}
