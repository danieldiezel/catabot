"""Edelmetall erkennen, Feingewicht berechnen, Spotpreise holen."""
import re
import time

import requests

UNZE_G = 31.1035

AUSSCHLUSS = [
    "vergoldet", "versilbert", "plated", "plaqué", "plaque", "doublé",
    "gold filled", "gold-filled", "goldfilled", "gold tone", "goldfarben",
    "silberfarben", "replik", "replica", "kopie", "copy", "nachprägung ohne",
    "hartvergoldet", "vermeil", "gp ", "rgp", "colorized", "koloriert",
]

METALL_WOERTER = {
    "gold": ["gold", " oro ", "goud", "krugerrand", "vreneli", "sovereign"],
    "silber": ["silber", "silver", "argent", "zilver", "plata", "sterling"],
    "platin": ["platin", "platinum", "platine"],
}

KARAT = {"24": 999, "22": 916, "18": 750, "14": 585, "10": 417, "9": 375, "8": 333}

# Feingewicht in Gramm je Stück
BULLION = [
    (r"krugerrand", "gold", UNZE_G),
    (r"maple\s*leaf", None, UNZE_G),
    (r"philharmoniker", None, UNZE_G),
    (r"britannia", None, UNZE_G),
    (r"(american\s*)?eagle", None, UNZE_G),
    (r"k(ä|ae|a)nguru|kangaroo", None, UNZE_G),
    (r"vreneli|20\s*(franken|francs|fr\b)|napoleon|marianne", "gold", 5.806),
    (r"10\s*(franken|francs|fr\b).*(vreneli|gold)", "gold", 2.903),
    (r"20\s*mark", "gold", 7.168),        # nur Kaiserreich, siehe KAISERREICH
    (r"10\s*mark.*gold", "gold", 3.584),
    (r"sovereign", "gold", 7.322),
    (r"4\s*dukaten", "gold", 13.76),
    (r"dukat", "gold", 3.44),
]

KEINE_MUENZE = (r"barren|bar\b|banknote|geldschein|schein\b|folie|note\b|replik|nachprägung|"
                r"medaille|token|1/1000|1/500")
KAISERREICH = (r"\b(18[7-9]\d|190\d|191[0-5])\b|kaiserreich|kaiser|wilhelm|friedrich|ludwig|otto|"
               r"preu(ß|ss)en|bayern|sachsen|württemberg|baden|hamburg|bremen|lübeck|hessen|j\.\s*\d+")

BRUECHE = {"1/2": 0.5, "1/4": 0.25, "1/10": 0.1, "1/20": 0.05, "1/25": 0.04, "1/5": 0.2}


def _zahl(s: str) -> float:
    s = s.strip()
    if s in BRUECHE:
        return BRUECHE[s]
    if re.fullmatch(r"1/\d+", s):
        return 1 / int(s[2:])
    return float(s.replace(",", "."))


SILBER_STARK = r"feinsilber|silbermünze|silbermuenze|silberbarren|silver coin|fine silver|silver bar|\b(925|800|835)er? silber|sterling"
GOLD_STARK = r"feingold|goldmünze|goldmuenze|goldbarren|gold bar|gold coin|\b(333|375|585|750|916|986|999[,.]?9?)er?\s*gold|\b(8|9|14|18|22|24)\s*(k|kt|ct|karat)\s*gold"


def normalisiere(text: str) -> str:
    """'0, 1 g' / 'o, 1 g' -> '0,1 g' (Komma mit Leerzeichen, Buchstabe o statt Null)."""
    return re.sub(r"(?<![\w,.])[0oO]\s*([,.])\s*(\d)", r"0\1\2", text or "")


def erkenne_metall(text: str):
    t = f" {normalisiere(text).lower()} "
    # "Silbermünze ... Golden Eagle": eindeutige Silber-Angabe schlägt das Wort "gold"
    if re.search(SILBER_STARK, t) and not re.search(GOLD_STARK, t):
        return "silber"
    t = re.sub(r"gold(en|ene|ener|enes|ig|farben|farbig|ton|tone|-?look|optik)\b", " ", t)
    t = re.sub(r"vergoldet|goldrand|goldschnitt", " ", t)
    for metall, woerter in METALL_WOERTER.items():
        if any(w in t for w in woerter):
            return metall
    return None


def ist_ausgeschlossen(text: str) -> bool:
    t = f" {text.lower()} "
    return any(w in t for w in AUSSCHLUSS)


def feinheit(text: str):
    t = text.lower()
    m = re.search(r"\b(999[.,]9|999|995|990|986|958|925|916|900|835|800|750|585|417|375|333)\b", t)
    if m:
        wert = float(m.group(1).replace(",", "."))
        return wert / 1000 if wert < 1000 else wert / 10000
    m = re.search(r"\b(24|22|18|14|10|9|8)\s*(k|kt|karat|carat|ct)\b", t)
    if m:
        return KARAT[m.group(1)] / 1000
    if "sterling" in t:
        return 0.925
    if "feingold" in t or "fine gold" in t or "feinsilber" in t:
        return 0.999
    return None


def stueckzahl(text: str) -> int:
    t = text.lower()
    for muster in (r"\b(\d{1,3})\s*[x×]\s", r"\s[x×]\s*(\d{1,3})\b",
                   r"\b(\d{1,3})\s*(stück|stk|pcs|pieces|münzen|coins|barren)\b"):
        m = re.search(muster, t)
        if m:
            n = int(m.group(1))
            if 1 <= n <= 500:
                return n
    return 1


PRAEGESTAETTEN = (r"hafner|heraeus|umicore|valcambi|pamp|argor|degussa|metalor|rand refinery|"
                  r"perth mint|royal mint|münze österreich|muenze oesterreich|geiger|pro aurum|"
                  r"philoro|kinebar|european mint|germania mint|asahi|credit suisse|ubs")


def feingewicht(text: str):
    """Liefert (metall, feingewicht_g, erklaerung) oder None."""
    if ist_ausgeschlossen(text):
        return None
    text = normalisiere(text)
    metall = erkenne_metall(text)
    t = text.lower()
    anzahl = stueckzahl(text)

    # Unzen (bei Bullion ist die Unzenangabe das Feingewicht)
    m = re.search(r"(\d+(?:[.,]\d+)?|1/\d+)\s*(oz|ozt|unze|unzen|ounce|ounces|onza|once)\b", t)
    if m and metall:
        fg = _zahl(m.group(1)) * UNZE_G
        return metall, fg * anzahl, f"{anzahl}× {m.group(1)} oz fein"

    # Gramm / Kilo mit Feinheit
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(kg|kilo)\b", t)
    gramm = _zahl(m.group(1)) * 1000 if m else None
    if gramm is None:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(g|gr|gramm|gram|grams|grammes)\b", t)
        gramm = _zahl(m.group(1)) if m else None
    f = feinheit(text)
    if gramm and metall:
        if f is None:
            if "nugget" in t:
                f = 0.90  # Naturnugget: meist 80-95 % Gold
            elif ("barren" in t or "bar " in t or "bullion" in t or re.search(PRAEGESTAETTEN, t)
                  or re.match(r"\s*\d+(?:[.,]\d+)?\s*(?:g|gramm|gram)\s*-\s*(?:gold|silber|silver|platin)", t)):
                # Catawiki-Barrenformat "2 Gramm - Gold - C. Hafner" oder bekannte Scheideanstalt
                f = 0.999
            else:
                return None
        return metall, gramm * f * anzahl, f"{anzahl}× {gramm:g} g × {f:.3f}"

    # Bekannte Münzen ohne Gewichtsangabe
    # Münzname ohne Gewicht: nur echte Münzen, keine Goldfolien-Banknoten, Barren oder Repliken
    if re.search(KEINE_MUENZE, t):
        return None
    for muster, mtl, fg in BULLION:
        if re.search(muster, t):
            if "mark" in muster and not re.search(KAISERREICH, t):
                continue  # "10 Mark Deutsche Länder 1948" ist keine Kaiserreich-Goldmünze
            mtl = mtl or metall
            if mtl:
                return mtl, fg * anzahl, f"{anzahl}× Bullion-Tabelle ({fg:g} g fein)"
    return None


# --- Spotpreise ---------------------------------------------------------
SYMBOL = {"gold": "XAU", "silber": "XAG", "platin": "XPT"}
_cache = {}


def _usd_eur() -> float:
    for url in ("https://api.frankfurter.app/latest?from=USD&to=EUR",
                "https://api.frankfurter.dev/v1/latest?base=USD&symbols=EUR"):
        try:
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            return float(r.json()["rates"]["EUR"])
        except Exception:
            continue
    raise RuntimeError("Wechselkurs USD/EUR nicht abrufbar")


def spot_eur_pro_g(metall: str, db=None) -> float:
    """Spotpreis in €/g, 1 h im Speicher bzw. in der DB gecacht."""
    jetzt = time.time()
    if metall in _cache and jetzt - _cache[metall][1] < 3600:
        return _cache[metall][0]
    if db is not None:
        gespeichert = db.spot_lesen(metall)
        if gespeichert and jetzt - gespeichert[1] < 3600:
            _cache[metall] = gespeichert
            return gespeichert[0]
    r = requests.get(f"https://api.gold-api.com/price/{SYMBOL[metall]}", timeout=15)
    r.raise_for_status()
    usd_oz = float(r.json()["price"])
    wert = usd_oz * _usd_eur() / UNZE_G
    _cache[metall] = (wert, jetzt)
    if db is not None:
        db.spot_schreiben(metall, wert, jetzt)
    return wert
