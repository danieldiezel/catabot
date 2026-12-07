"""Schätzt den Wiederverkaufswert eines Loses.

tief = was ein Händler/Ankäufer realistisch zahlt (Grundlage fürs Max-Gebot ohne Verlust)
hoch = was privat (eBay, Kleinanzeigen) realistisch drin ist

Grobe Faustregeln, keine Gutachten. Stand der Diamant-Tabelle: Dezember 2026, kalibriert an
Händler-Ankaufspreisen (Laborsteine drücken die Preise natürlicher Steine in niedrigen Qualitäten).
"""
import re

import bewertung
import metalle

# --- Diamanten -----------------------------------------------------------
# Händlerwert in €/ct für einen runden Stein G / VS2 / Excellent / GIA, je Größe
DIAMANT_BASIS = [(0.30, 500), (0.50, 900), (0.70, 1200), (0.90, 1400), (1.00, 2600),
                 (1.50, 3500), (2.00, 5000), (3.00, 7500)]
FARBE = {"D": 1.35, "E": 1.25, "F": 1.15, "G": 1.0, "H": 0.9, "I": 0.8, "J": 0.7, "K": 0.58,
         "L": 0.48, "M": 0.4, "N": 0.33}
REINHEIT = {"FL": 1.5, "IF": 1.5, "VVS1": 1.35, "VVS2": 1.25, "VS1": 1.1, "VS2": 1.0,
            "SI1": 0.85, "SI2": 0.7, "SI3": 0.55, "I1": 0.3, "I2": 0.2, "I3": 0.08}
SCHLIFF = {"excellent": 1.0, "ideal": 1.0, "very good": 0.95, "good": 0.85, "fair": 0.7,
           "poor": 0.55}
LABOR = [("gia", 1.0, "GIA"), ("gemological institute of america", 1.0, "GIA"),
         ("hrd", 0.95, "HRD"), ("igi", 0.85, "IGI"), ("international gemological", 0.85, "IGI")]
LABOR_SONST = 0.7          # CGL, GCI, GWLab, ALGT ...
OHNE_LABOR = 0.6
MELEE_EUR_CT = (40, 150)   # kleine Besatzsteine (< 0,1 ct je Stein), natürlich
LABOR_DIAMANT_EUR_CT = (0, 30)

# Edelmetall: Anteil vom Schmelzwert (tief = Ankauf, hoch = privat)
BULLION_FAKTOR = {"gold": [(1, 0.75, 1.0), (10, 0.90, 1.0), (1e9, 0.96, 1.02)],
                  "silber": [(1e9, 0.80, 0.95)], "platin": [(1e9, 0.85, 0.97)]}
SCHMUCK_METALL = (0.85, 1.0)
SCHMUCK_PRIVAT = 1.5       # Schmuck verkauft sich privat über dem Materialwert
GRAMM_PRO_CT = 0.2


def _zahl(s):
    if s is None:
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", str(s))
    return float(m.group(0).replace(",", ".")) if m else None


def _schnitt(tabelle, wert):
    """'G, H' -> Mittel der Faktoren; unbekannt -> None."""
    if not wert:
        return None
    teile = [t.strip().upper() for t in re.split(r"[,/]| bis |-", str(wert)) if t.strip()]
    faktoren = [tabelle[t] for t in teile if t in tabelle]
    return sum(faktoren) / len(faktoren) if faktoren else None


def _labor(text):
    t = (text or "").lower()
    if not t or "kein" in t:
        return OHNE_LABOR, "ohne Laborbericht"
    for wort, faktor, name in LABOR:
        if wort in t:
            return faktor, name
    return LABOR_SONST, "kleines Labor"


def _basis(ct):
    wert = DIAMANT_BASIS[0][1]
    for grenze, eur_ct in DIAMANT_BASIS:
        if ct >= grenze:
            wert = eur_ct
    return wert


def diamant_einzel(ct, farbe, reinheit, schliff=None, form=None, labor=None, fluo=None):
    """Händlerwert eines natürlichen Steins in €, plus Erklärung. None, wenn Angaben fehlen."""
    f = _schnitt(FARBE, farbe)
    r = _schnitt(REINHEIT, reinheit)
    if not ct or f is None or r is None:
        return None
    s = SCHLIFF.get((schliff or "").strip().lower(), 0.9)
    rund = (form or "rund").strip().lower() in ("rund", "round", "brillant")
    l, labor_name = _labor(labor)
    fl = 0.9 if fluo and re.search(r"medium|strong|stark|mittel", fluo, re.I) else 1.0
    wert = ct * _basis(ct) * f * r * s * (1.0 if rund else 0.75) * l * fl
    info = (f"{ct:g} ct {farbe}/{reinheit}" + (f", Schliff {schliff}" if schliff else "")
            + ("" if rund else f", {form}") + f", {labor_name}"
            + (", Fluoreszenz" if fl < 1 else ""))
    return wert, info


# --- Lesen aus Titel ---------------------------------------------------
def _aus_titel(titel):
    """'1 pcs Diamant (Natürlich) - 1.01 ct - Rund - K - I2 - IGI'"""
    t = titel or ""
    d = {}
    m = re.search(r"(\d+)\s*pcs", t)
    if m:
        d["anzahl_diamanten"] = m.group(1)
    # "14ct Gold" (britisch) = 14 Karat Gold, keine 14 ct Steine
    gold_ct = re.search(r"\b(9|10|14|18|22|24)\s*ct\.?\s*(?:yellow\s+|white\s+|rose\s+|gelb|weiß|weiss|rot|ros[eé])?\s*gold", t, re.I)
    if gold_ct:
        d["feingehalt"] = gold_ct.group(1) + " kt"
        t = t[:gold_ct.start()] + t[gold_ct.end():]
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*ct", t)
    if m and re.search(r"diamant|diamond|brillant|ct\.?\s*tw|ctw|karat", t, re.I):
        d["ct_gesamt"] = m.group(1)
    teile = [x.strip() for x in t.split(" - ")]
    for x in teile:
        x2 = re.sub(r"\s*\(farblos\)", "", x)
        if re.fullmatch(r"[D-N](?:\s*,\s*[D-N])*", x2):
            d.setdefault("farbe", x2)
        if re.fullmatch(r"(?:FL|IF|VVS[12]|VS[12]|SI[123]|I[123])(?:\s*,\s*(?:FL|IF|VVS[12]|VS[12]|SI[123]|I[123]))*", x):
            d.setdefault("reinheit", x)
    m = re.search(r"\b(\d{1,2})\s*(?:kt|k|karat)\b", t, re.I)
    if m:
        d["feingehalt"] = m.group(1) + " kt"
    return d


def _feinheit(s):
    if not s:
        return None
    return metalle.feinheit(str(s).replace(".999", "999").replace(",", "."))


def _metall(text):
    return metalle.erkenne_metall(text or "")


def _spot(metall, spot, db):
    return spot(metall) if spot else metalle.spot_eur_pro_g(metall, db)


def _stueckwert_bullion(metall, gramm):
    for grenze, tief, hoch in BULLION_FAKTOR[metall]:
        if gramm < grenze:
            return tief, hoch
    return BULLION_FAKTOR[metall][-1][1:]


# --- Hauptfunktion -------------------------------------------------------
def schaetze(los: dict, spot=None, db=None):
    """Gibt {'tief','hoch','art','zeilen'} oder None zurück."""
    titel = los.get("titel") or ""
    d = dict(_aus_titel(titel))
    d.update({k: v for k, v in (los.get("details") or {}).items() if v})
    t = f"{titel} {los.get('beschreibung') or ''}".lower()
    zeilen = []
    labor_gezuechtet = bool(re.search(r"laborgez|lab.?grown|lab.?created|synthet",
                                      f"{d.get('diamanttyp', '')} {titel}", re.I))

    if metalle.ist_ausgeschlossen(titel):
        zeilen.append("Vergoldet/versilbert/Replik: kein Materialwert")
        return _memo(los, zeilen) or {"tief": 0, "hoch": 0, "art": "deko", "zeilen": zeilen}

    # 1) Schmuck: Metall + Gesamtgewicht in g + Feingehalt
    gewicht = d.get("gesamtgewicht") or ""
    metall = _metall(d.get("metall") or "") or (_metall(titel) if re.search(r"\d\s*kt|\d{3}\b", titel) else None)
    schmuck = metall and re.search(r"\d\s*g\b", gewicht) and _feinheit(d.get("feingehalt") or titel)
    if schmuck and not re.search(r"\boz\b|ounce|unze", f"{gewicht} {titel}", re.I):
        fein = _feinheit(d.get("feingehalt") or titel)
        ct_alle = _zahl(d.get("ct_gesamt")) or ((_zahl(d.get("ct_haupt")) or 0) + (_zahl(d.get("ct_neben")) or 0))
        if ct_alle and ct_alle * GRAMM_PRO_CT >= _zahl(gewicht):
            zeilen.append("Steingewicht passt nicht zum Gesamtgewicht, Steine nicht berücksichtigt")
            ct_alle = 0
            d = {k: v for k, v in d.items() if k not in ("ct_gesamt", "ct_haupt", "ct_neben")}
        netto = max(0.0, _zahl(gewicht) - (ct_alle or 0) * GRAMM_PRO_CT)
        if netto <= 0:
            return None
        g_fein = netto * fein
        wert = g_fein * _spot(metall, spot, db)
        tief, hoch = wert * SCHMUCK_METALL[0], wert * SCHMUCK_METALL[1]
        zeilen.append(f"{metall.capitalize()}: {netto:.2f} g × {fein:.3f} = {g_fein:.2f} g fein "
                      f"≈ {wert:.0f} €")
        st_tief, st_hoch, st_info = _steine_im_schmuck(d, labor_gezuechtet)
        if st_info:
            zeilen.append(st_info)
        return {"tief": round(tief + st_tief), "hoch": round((hoch + st_hoch) * SCHMUCK_PRIVAT),
                "art": "schmuck", "zeilen": zeilen, "metall": metall}

    # 2) Barren / Münzen / Nuggets
    fg = metalle.feingewicht(titel)
    if not fg and d.get("metall"):
        fg = metalle.feingewicht(f"{d.get('gesamtgewicht') or d.get('gewicht') or ''} "
                                 f"{d.get('feingehalt') or ''} {d['metall']}")
    if not fg and (d.get("hauptstein") or "").lower() == "gold" and d.get("gewicht"):
        fg = metalle.feingewicht(f"gold nugget {d['gewicht']}")
    if fg:
        metall, gramm, erkl = fg
        wert = gramm * _spot(metall, spot, db)
        ft, fh = _stueckwert_bullion(metall, gramm)
        zeilen.append(f"{metall.capitalize()} {gramm:.3f} g fein ({erkl}) ≈ {wert:.0f} € Materialwert")
        if gramm < 1:
            zeilen.append("Unter 1 g: Händler zahlen deutlich unter Materialwert")
        return {"tief": round(wert * ft), "hoch": round(wert * fh), "art": "edelmetall",
                "zeilen": zeilen, "metall": metall, "anlagegold": metall == "gold"}

    # 3) Lose Diamanten
    if re.search(r"diamant|diamond|brillant", f"{titel} {d.get('hauptstein', '')}", re.I) and d.get("ct_gesamt"):
        ct = _zahl(d["ct_gesamt"])
        n = int(_zahl(d.get("anzahl_diamanten")) or 1)
        if labor_gezuechtet:
            zeilen.append(f"Laborgezüchtet, {ct:g} ct: kaum Wiederverkaufswert")
            return {"tief": round(ct * LABOR_DIAMANT_EUR_CT[0]), "hoch": round(ct * LABOR_DIAMANT_EUR_CT[1]),
                    "art": "diamant", "zeilen": zeilen}
        if ct / n < 0.1:
            zeilen.append(f"{n} kleine Steine (je ≈ {ct / n:.3f} ct): schwer verkäuflich")
            return {"tief": round(ct * MELEE_EUR_CT[0]), "hoch": round(ct * MELEE_EUR_CT[1]),
                    "art": "diamant", "zeilen": zeilen}
        if "farbig" in (d.get("diamanttyp") or "").lower() or "fancy" in titel.lower():
            zeilen.append("Farbdiamant: keine Faustformel, Wert bitte von Hand eintragen")
            return _memo(los, zeilen)
        e = diamant_einzel(ct / n, d.get("farbe"), d.get("reinheit"), d.get("schliffguete"),
                           d.get("form"), d.get("labor"), d.get("fluoreszenz"))
        if not e:
            zeilen.append("Farbe/Reinheit fehlen, Diamant nicht schätzbar")
            return _memo(los, zeilen)
        wert, info = e
        wert *= n
        zeilen.append(("Paar/Los: " if n > 1 else "") + info + (f" × {n}" if n > 1 else ""))
        return {"tief": round(wert * 0.85), "hoch": round(wert * 1.6), "art": "diamant",
                "zeilen": zeilen}

    # 4) Sammlerstücke: nur Catawiki-Schätzung
    return _memo(los, zeilen)


def _steine_im_schmuck(d, labor_gezuechtet):
    ct_haupt = _zahl(d.get("ct_haupt"))
    ct_neben = _zahl(d.get("ct_neben"))
    ct_ges = _zahl(d.get("ct_gesamt"))
    haupt = (d.get("hauptstein") or "").lower()
    n = int(_zahl(d.get("anzahl_diamanten")) or 0)
    if labor_gezuechtet:
        return 0, (ct_ges or 0) * LABOR_DIAMANT_EUR_CT[1], "Laborgezüchtete Steine: praktisch kein Wiederverkaufswert"
    tief = hoch = 0.0
    teile = []
    # Hauptstein ein einzelner Diamant ab 0,2 ct?
    if "diamant" in haupt and ct_haupt and ct_haupt >= 0.2 and (n <= 1 or ct_neben):
        e = diamant_einzel(ct_haupt, d.get("farbe"), d.get("reinheit"), d.get("schliffguete"),
                           d.get("form"), d.get("labor"), d.get("fluoreszenz"))
        if e:
            tief += e[0] * 0.85
            hoch += e[0] * 1.3
            teile.append(f"Hauptstein {e[1]}")
            ct_ges = ct_neben
    elif haupt and "diamant" not in haupt:
        teile.append(f"{d.get('hauptstein')}: kaum Wiederverkaufswert")
        ct_ges = ct_neben if ct_neben is not None else ((ct_ges or 0) - (ct_haupt or 0))
    if ct_ges:
        tief += ct_ges * MELEE_EUR_CT[0]
        hoch += ct_ges * MELEE_EUR_CT[1]
        teile.append(f"Besatz {ct_ges:g} ct ≈ {ct_ges * MELEE_EUR_CT[0]:.0f}-{ct_ges * MELEE_EUR_CT[1]:.0f} €")
    return tief, hoch, " · ".join(teile)


def _memo(los, zeilen):
    tief = los.get("schaetzung_tief")
    if not tief:
        return None
    zeilen.append(f"Grob nach Catawiki-Schätzung ({tief:.0f} €): Händler zahlen etwa 40-70 %")
    return {"tief": round(tief * 0.4), "hoch": round(tief * 0.7), "art": "sammler", "zeilen": zeilen,
            "grob": True}


def bewerte(los: dict, spot=None, db=None, manuell=None):
    """Wert + Gesamtpreis + Max-Gebot + Ampel. manuell = (tief, hoch) überschreibt die Schätzung."""
    w = schaetze(los, spot, db) if not manuell else {
        "tief": manuell[0], "hoch": manuell[1], "art": "manuell", "zeilen": ["Wert von Hand eingetragen"]}
    gebot = los.get("gebot") or 0
    anlagegold = bool(w and w.get("anlagegold"))
    plattform = "ebay" if los.get("quelle") == "ebay" else "catawiki"
    gesamt = bewertung.gesamtpreis(gebot, los.get("versand"), los.get("land"), anlagegold, plattform)
    ergebnis = {"wert": w, "gesamt": gesamt,
                "ausserhalb_eu": bewertung.ausserhalb_eu(los.get("land"))}
    if not w:
        ergebnis.update(max_gebot=None, ampel="grau")
        return ergebnis
    ergebnis["max_gebot"] = bewertung.max_gebot(w["tief"], los.get("versand"), los.get("land"),
                                                anlagegold, plattform)
    if gesamt <= w["tief"]:
        ergebnis["ampel"] = "gruen"
    elif gesamt <= w["hoch"]:
        ergebnis["ampel"] = "gelb"
    else:
        ergebnis["ampel"] = "rot"
    return ergebnis
