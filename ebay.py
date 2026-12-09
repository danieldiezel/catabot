"""eBay-Schnäppchensuche über die offizielle Browse API (developer.ebay.com).

Ablauf pro Lauf (Timer alle 10 min):
  1. Für jeden Suchbegriff Auktionen holen, die in EBAY_FENSTER_MIN Minuten enden
     (nach Deutschland lieferbar, unter EBAY_MAX_PREIS).
  2. Fehlt im Titel das Gewicht, einmal die Artikeldetails (Artikelmerkmale) holen.
  3. Wiederverkaufswert mit wert.py schätzen (Gold nach Gewicht und Feingehalt, Diamanten nach 4C).
  4. Liegt das Gebot deutlich unter dem Max-Gebot: einmal Telegram-Meldung, Los aufs Dashboard.

Kein Bieten über die API: Bieten machst du selbst mit dem gemeldeten Max-Gebot.
"""
import base64
import json
import re
import time
from datetime import datetime, timedelta, timezone

import requests

import config
import meldung
import metalle
import telegram
import wert
from catawiki import eur as _eur


def eur(x):
    return "?" if x is None else _eur(x)

TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SUCHE_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
ARTIKEL_URL = "https://api.ebay.com/buy/browse/v1/item/{}"
SCOPE = "https://api.ebay.com/oauth/api_scope"

# eBay-Artikelmerkmale (deutsch/englisch) -> Felder, die wert.py versteht
MERKMALE = {
    "gesamtgewicht": ["gesamtgewicht", "gewicht", "artikelgewicht", "metallgewicht",
                      "edelmetallgewicht", "total weight", "item weight", "metal weight"],
    "feingehalt": ["feingehalt", "metallreinheit", "reinheit des metalls", "goldgehalt",
                   "metal purity", "fineness"],
    "metall": ["metall", "material", "metal", "edelmetall"],
    "ct_gesamt": ["gesamtkaratgewicht (tcw)", "gesamt-karatgewicht", "gesamtkaratgewicht",
                  "karatgewicht", "total carat weight (tcw)", "total carat weight"],
    "farbe": ["diamant-farbgrad", "diamantfarbe", "diamond color grade", "farbgrad"],
    "reinheit": ["diamant-reinheitsgrad", "diamant reinheitsgrad", "diamond clarity grade"],
    "labor": ["zertifikat", "zertifizierung", "certification", "zertifizierungsstelle"],
    "diamanttyp": ["stein-herstellungsprozess", "edelstein-herstellungsprozess",
                   "stone creation", "steinschöpfung"],
    "hauptstein": ["hauptstein", "main stone", "steinart"],
    "form": ["form", "edelstein-form", "steinform", "shape"],
}
REINHEIT_CODE = re.compile(r"\b(FL|IF|VVS1|VVS2|VS1|VS2|SI1|SI2|SI3|I1|I2|I3)\b")
# Typische Fallen auf eBay: Modeschmuck, beschichtet, Imitate, Laborsteine
FALLE = re.compile(r"modeschmuck|edelstahl|messing|bijou|fashion|goldfarb|gold-?tone|goldoptik|"
                   r"gold-?look|vergold|beschicht|\bpvd\b|ip-?gold|filled|plattiert|ummantelt|"
                   r"moissanit|zirkon|\bcz\b|simulant|\bcvd\b|\bhpht\b|lab.?grown|laborgez|labor-?gez|im labor|"
                   r"synthet|imitat|replik|nachbildung|attrappe|defekt.*gold|schokolade|banknote|geldschein|"
                   r"goldfolie|folie|1/1000|1/500", re.I)
GEWICHT_TITEL = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:g|gr|gramm|gram)\b", re.I)


class EbayFehler(RuntimeError):
    pass


# --- API ------------------------------------------------------------------
def token(db):
    """Application Token (Client Credentials), in der DB gecacht (~2 h gültig)."""
    alt = db.meta("ebay_token")
    bis = float(db.meta("ebay_token_bis", 0) or 0)
    if alt and time.time() < bis - 300:
        return alt
    if not (config.EBAY_CLIENT_ID and config.EBAY_CLIENT_SECRET):
        raise EbayFehler("EBAY_CLIENT_ID / EBAY_CLIENT_SECRET fehlen in .env")
    basic = base64.b64encode(f"{config.EBAY_CLIENT_ID}:{config.EBAY_CLIENT_SECRET}".encode()).decode()
    r = requests.post(TOKEN_URL, timeout=20,
                      headers={"Authorization": f"Basic {basic}",
                               "Content-Type": "application/x-www-form-urlencoded"},
                      data={"grant_type": "client_credentials", "scope": SCOPE})
    if r.status_code != 200:
        raise EbayFehler(f"Token abgelehnt ({r.status_code}): {r.text[:200]}")
    j = r.json()
    db.meta_setzen("ebay_token", j["access_token"])
    db.meta_setzen("ebay_token_bis", time.time() + int(j.get("expires_in", 7200)))
    return j["access_token"]


def _kopf(db):
    k = {"Authorization": f"Bearer {token(db)}", "X-EBAY-C-MARKETPLACE-ID": config.EBAY_MARKTPLATZ,
         "Accept-Language": "de-DE"}
    if config.EBAY_PLZ:
        k["X-EBAY-C-ENDUSERCTX"] = f"contextualLocation=country%3DDE%2Czip%3D{config.EBAY_PLZ}"
    return k


def _zaehle(db):
    """API-Aufrufe pro Tag mitzählen (Limit der Browse API: 5000/Tag)."""
    tag = datetime.now().strftime("%Y-%m-%d")
    if db.meta("ebay_tag") != tag:
        db.meta_setzen("ebay_tag", tag)
        db.meta_setzen("ebay_aufrufe", 0)
    db.meta_setzen("ebay_aufrufe", int(db.meta("ebay_aufrufe", 0)) + 1)


def suche(db, begriff, bis: datetime, limit=200):
    filt = ["buyingOptions:{AUCTION}",
            f"itemEndDate:[..{bis.strftime('%Y-%m-%dT%H:%M:%SZ')}]",
            "deliveryCountry:DE",
            f"price:[..{config.EBAY_MAX_PREIS:.0f}]", "priceCurrency:EUR"]
    r = requests.get(SUCHE_URL, headers=_kopf(db), timeout=30,
                     params={"q": begriff, "filter": ",".join(filt), "sort": "endingSoonest",
                             "limit": limit})
    _zaehle(db)
    if r.status_code != 200:
        raise EbayFehler(f"Suche '{begriff}' ({r.status_code}): {r.text[:200]}")
    return r.json().get("itemSummaries", [])


def artikel(db, item_id):
    r = requests.get(ARTIKEL_URL.format(item_id), headers=_kopf(db), timeout=30)
    _zaehle(db)
    if r.status_code != 200:
        raise EbayFehler(f"Artikel {item_id} ({r.status_code}): {r.text[:200]}")
    return r.json()


# --- Umwandeln --------------------------------------------------------------
def _betrag(x):
    try:
        return float(x["value"]) if x and x.get("currency", "EUR") == "EUR" else None
    except (TypeError, ValueError, KeyError):
        return None


def legacy_id(item_id: str) -> int:
    """'v1|327476040365|0' -> 327476040365 (passt in die lose-Tabelle neben Catawiki-IDs)."""
    m = re.search(r"\|(\d+)\|", item_id or "") or re.search(r"(\d{9,})", item_id or "")
    return int(m.group(1))


def versand(teil):
    kosten = [_betrag(o.get("shippingCost")) for o in teil.get("shippingOptions") or []
              if o.get("shippingCostType") != "CALCULATED"]
    kosten = [k for k in kosten if k is not None]
    return min(kosten) if kosten else None


def los_aus(teil, details=None):
    """Item-Summary (+ optional Artikeldetails) -> los-dict wie bei Catawiki."""
    gebot = _betrag(teil.get("currentBidPrice")) or _betrag(teil.get("price")) or 0.0
    los = {
        "id": legacy_id(teil["itemId"]),
        "titel": metalle.normalisiere(teil.get("title", "")),
        "url": teil.get("itemWebUrl"),
        "gebot": gebot,
        "versand": versand(teil),
        "land": (teil.get("itemLocation") or {}).get("country"),
        "ende": teil.get("itemEndDate"),
        "bild": (teil.get("image") or {}).get("imageUrl"),
        "quelle": "ebay",
        "details": dict(details or {}),
        "gebote": teil.get("bidCount"),
    }
    if los["ende"]:
        los["ende"] = datetime.fromisoformat(los["ende"].replace("Z", "+00:00")).isoformat()
    # Gewicht aus dem Titel ("585 Gold Kette 3,2 g")
    if "gesamtgewicht" not in los["details"]:
        m = GEWICHT_TITEL.search(los["titel"])
        if m and not re.search(r"\boz\b|unze|ounce", los["titel"], re.I):
            los["details"]["gesamtgewicht"] = f"{m.group(1)} g"
    if "feingehalt" not in los["details"]:
        m = re.search(r"\b(999|986|916|900|750|585|417|375|333)\b|\b(24|22|18|14|10|9|8)\s*(?:k|kt|ct|karat)\b",
                      los["titel"], re.I)
        if m:
            los["details"]["feingehalt"] = m.group(1) or f"{m.group(2)} kt"
    if "metall" not in los["details"]:
        t = los["titel"]
        if metalle.erkenne_metall(t) == "silber":
            los["details"]["metall"] = "Silber"   # "Goldkette 925er Silber" ist Silber
        elif re.search(r"gold", t, re.I):
            los["details"]["metall"] = "Gold"
    return los


def merkmale(art: dict) -> dict:
    """localizedAspects des Artikels -> details für wert.py."""
    roh = {(a.get("name") or "").strip().lower(): (a.get("value") or "").strip()
           for a in art.get("localizedAspects") or []}
    d = {}
    for feld, namen in MERKMALE.items():
        for n in namen:
            if roh.get(n):
                d[feld] = roh[n]
                break
    if d.get("reinheit"):
        m = REINHEIT_CODE.search(d["reinheit"].upper())
        d["reinheit"] = m.group(1) if m else None
    if d.get("ct_gesamt") and (not re.search(r"\d", d["ct_gesamt"])
                               or re.search(r"darunter|und mehr|bis|\d\s*[-–]\s*\d", d["ct_gesamt"])):
        d.pop("ct_gesamt")   # "0,24 ctw und darunter" ist eine Spanne, Titel ist genauer
    if d.get("farbe"):
        buchst = re.findall(r"\b([D-N])\b", d["farbe"].upper())
        d["farbe"] = ", ".join(dict.fromkeys(buchst)) or None
    if d.get("gesamtgewicht") and not re.search(r"\d\s*(g|gr|gramm)\b", d["gesamtgewicht"], re.I):
        d.pop("gesamtgewicht")   # "1 kg Paket" o. Ä. nicht übernehmen
    if d.get("labor") and not re.search(r"gia|igi|hrd|gemological|dgemg|dsef|gübelin|ssef", d["labor"], re.I):
        d["labor"] = "kein"   # Eigenzertifikate ("Super-Diamant") zählen wie ohne Bericht
    return {k: v for k, v in d.items() if v}


def braucht_details(los) -> bool:
    d = los["details"]
    t = los["titel"].lower()
    if "diamant" in t or "brillant" in t or "diamond" in t:
        return not (d.get("farbe") and d.get("reinheit") and d.get("ct_gesamt"))
    return not d.get("gesamtgewicht")


# --- Lauf -------------------------------------------------------------------
def kandidat(los, spot):
    """Bewertung + ob gemeldet werden soll."""
    if FALLE.search(los["titel"]) or FALLE.search(str(los["details"].get("diamanttyp") or "")):
        return {"wert": None, "max_gebot": None}, False
    b = wert.bewerte(los, spot=spot)
    w = b.get("wert")
    if not w or b.get("max_gebot") is None or w.get("art") not in ("edelmetall", "schmuck", "diamant"):
        return b, False
    if w.get("grob") or w["tief"] <= 0:
        return b, False
    if w["tief"] > config.EBAY_MAX_FAKTOR * max(b["gesamt"], 1):
        return b, False   # Wert > 6× Preis: fast immer ein Lesefehler (Silber als Gold, 0,1 g als 1 g)
    if w.get("art") == "schmuck" and not re.search(r"diamant|diamond|brillant", los["titel"], re.I) \
            and any("Besatz" in z for z in w.get("zeilen", [])):
        return b, False   # Steinwert ohne Steine im Titel: Lesefehler, lieber nicht melden
    return b, los["gebot"] + config.EBAY_MIN_ABSTAND <= b["max_gebot"]


def text(los, b, jetzt):
    rest = ""
    if los.get("ende"):
        minuten = int((datetime.fromisoformat(los["ende"]) - jetzt).total_seconds() // 60)
        rest = f" · endet in {minuten} min"
    t = meldung.wert_text(los, b, f"🛒 eBay-Schnäppchen{rest}",
                          f"{los.get('gebote') or 0} Gebote bisher · Gebot steigt meist kurz vor Schluss")
    if los.get("versand") is None:
        t = t.replace("Vor dem Bieten prüfen (Israel/Indien/USA: +50-110 € und 19 % Einfuhr)",
                      "Versand auf eBay prüfen")
        t = t.replace(f"gerechnet mit {config.VERSAND_STANDARD:g} €", f"gerechnet mit {config.EBAY_VERSAND_STANDARD:g} €")
    return t


def lauf(db, spot, jetzt=None, suche_fn=None, artikel_fn=None, senden=True):
    """Ein Suchlauf. suche_fn/artikel_fn sind für Tests austauschbar."""
    jetzt = jetzt or datetime.now(timezone.utc)
    suche_fn = suche_fn or (lambda q, bis: suche(db, q, bis))
    artikel_fn = artikel_fn or (lambda iid: artikel(db, iid))
    bis = jetzt + timedelta(minutes=config.EBAY_FENSTER_MIN)
    gesehen, details_abrufe, gemeldet, fehler = set(), 0, [], []
    for begriff in config.EBAY_SUCHEN:
        try:
            treffer = suche_fn(begriff, bis)
        except Exception as ex:
            fehler.append(str(ex))
            continue
        for teil in treffer:
            try:
                lid = legacy_id(teil["itemId"])
            except (AttributeError, KeyError):
                continue
            if lid in gesehen:
                continue
            gesehen.add(lid)
            alt = db.los(lid)
            if alt is not None and (alt["status"] == "ignoriert" or (alt["stufe"] or 0) >= 1):
                continue
            details = None
            if alt is not None and alt["details"]:
                details = json.loads(alt["details"])
            los = los_aus(teil, details)
            if alt is None and braucht_details(los) and details_abrufe < config.EBAY_DETAILS_PRO_LAUF:
                try:
                    los["details"].update(merkmale(artikel_fn(teil["itemId"])))
                    los = los_aus(teil, los["details"])
                    details_abrufe += 1
                except Exception as ex:
                    fehler.append(str(ex))
            _speichern(db, los, begriff)
            try:
                b, melden = kandidat(los, spot)
            except Exception as ex:
                fehler.append(f"Bewertung {lid}: {ex}")
                continue
            if not melden:
                continue
            if senden:
                telegram.sende(text(los, b, jetzt), telegram.los_knoepfe(lid, los["url"]))
            db.setze(lid, stufe=1, gemeldet_gebot=los["gebot"], auf_dashboard=1, erinnert=1)
            gemeldet.append((los, b))
    return {"gesehen": len(gesehen), "details": details_abrufe, "gemeldet": gemeldet, "fehler": fehler}


def _speichern(db, los, begriff):
    daten = dict(los)
    daten["details"] = json.dumps(los["details"], ensure_ascii=False) if los["details"] else None
    db.los_speichern(daten, "ebay", f"ebay: {begriff}")


def diagnose(db, spot, begriff=None, n=10):
    """Zeigt für einen Suchbegriff, was der Bot sieht und wie er es bewertet (ohne Meldung)."""
    bis = datetime.now(timezone.utc) + timedelta(minutes=config.EBAY_FENSTER_MIN)
    for q in ([begriff] if begriff else config.EBAY_SUCHEN[:2]):
        treffer = suche(db, q, bis, limit=n)
        print(f"\n== '{q}': {len(treffer)} Auktionen enden in {config.EBAY_FENSTER_MIN} min")
        for teil in treffer[:n]:
            los = los_aus(teil)
            if braucht_details(los):
                los["details"].update(merkmale(artikel(db, teil["itemId"])))
                los = los_aus(teil, los["details"])
            b, melden = kandidat(los, spot)
            w = b.get("wert")
            print(f"  {'🔔' if melden else '  '} {eur(los['gebot'])} + Versand {eur(los['versand'])} · "
                  f"{(w or {}).get('art', '-')} · Händlerwert {eur((w or {}).get('tief'))} · "
                  f"Max {eur(b.get('max_gebot'))} · {los['titel'][:60]}")
    print(f"\nAPI-Aufrufe heute: {db.meta('ebay_aufrufe', 0)}")
