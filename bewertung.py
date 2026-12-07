"""Entscheidet, ob ein Los ein Schnäppchen ist."""
import config
import metalle
from catawiki import eur

EU = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
      "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "EU"}
EU_NAMEN = {"deutschland", "germany", "österreich", "austria", "niederlande", "netherlands",
            "belgien", "belgium", "frankreich", "france", "italien", "italy", "spanien",
            "spain", "portugal", "polen", "poland", "irland", "ireland", "luxemburg",
            "luxembourg", "dänemark", "denmark", "schweden", "sweden", "finnland", "finland",
            "griechenland", "greece", "tschechien", "czechia", "czech republic", "slowakei",
            "slovakia", "slowenien", "slovenia", "kroatien", "croatia", "ungarn", "hungary",
            "rumänien", "romania", "bulgarien", "bulgaria", "estland", "estonia", "lettland",
            "latvia", "litauen", "lithuania", "malta", "zypern", "cyprus"}

ZERTIFIKAT = ["beckett", "psa", "jsa", "icons", "coa", "echtheitszertifikat",
              "certificate of authenticity", "fotobeweis", "photo proof", "matchworn",
              "match worn", "match-worn", "vereinsauktion"]


def ausserhalb_eu(land) -> bool:
    if not land:
        return False
    l = land.strip()
    return not (l.upper() in EU or l.lower() in EU_NAMEN)


def _gebuehr(plattform):
    """(Prozent, fix, Standardversand). eBay.de: keine Käufergebühr."""
    if plattform == "ebay":
        return 0.0, 0.0, config.EBAY_VERSAND_STANDARD
    return config.GEBUEHR_PROZENT, config.GEBUEHR_FIX, config.VERSAND_STANDARD


def gesamtpreis(gebot: float, versand, land=None, anlagegold=False, plattform="catawiki") -> float:
    prozent, fix, standard = _gebuehr(plattform)
    v = versand if versand is not None else standard
    summe = gebot * (1 + prozent / 100) + fix + v
    if ausserhalb_eu(land) and not anlagegold:
        summe = summe * (1 + config.EINFUHR_PROZENT / 100) + config.EINFUHR_FIX
    return round(summe, 2)


def max_gebot(grenze: float, versand, land=None, anlagegold=False, plattform="catawiki") -> float:
    """Höchstes Gebot, bei dem der Gesamtpreis noch <= grenze bleibt."""
    prozent, fix, standard = _gebuehr(plattform)
    v = versand if versand is not None else standard
    if ausserhalb_eu(land) and not anlagegold:
        grenze = (grenze - config.EINFUHR_FIX) / (1 + config.EINFUHR_PROZENT / 100)
    return max(0.0, round((grenze - fix - v) / (1 + prozent / 100), 0))


def kategorie_fuer(titel: str, text: str = "") -> str:
    return "metall" if (metalle.feingewicht(titel) or metalle.feingewicht(text)) else "memo"


def bewerte(los, kategorie: str, db=None, spot=None):
    """Gibt dict mit 'schnaeppchen' (bool) und Kennzahlen zurück, oder None."""
    los = dict(los)
    text = f"{los.get('titel') or ''} {los.get('beschreibung') or ''}"
    gebot = los.get("gebot") or 0.0

    if kategorie == "metall":
        fg = metalle.feingewicht(los.get("titel") or "") or metalle.feingewicht(text)
        if not fg:
            return None
        metall, gramm, erkl = fg
        preis_g = spot(metall) if spot else metalle.spot_eur_pro_g(metall, db)
        wert = round(gramm * preis_g, 2)
        anlagegold = metall == "gold"  # Anlagegold: keine Einfuhrumsatzsteuer
        gesamt = gesamtpreis(gebot, los.get("versand"), los.get("land"), anlagegold)
        faktor = {"gold": config.SCHWELLE_GOLD, "silber": config.SCHWELLE_SILBER,
                  "platin": config.SCHWELLE_PLATIN}[metall]
        return {
            "max_gebot": max_gebot(wert * faktor, los.get("versand"), los.get("land"), anlagegold),
            "schnaeppchen": gebot > 0 and gesamt <= wert * faktor,
            "gesamt": gesamt, "vergleich": wert,
            "ersparnis_prozent": round((1 - gesamt / wert) * 100, 1) if wert else 0,
            "zeile": f"Schmelzwert {eur(wert)} ({metall}, {gramm:.2f} g fein: {erkl})",
            "metall": metall,
        }

    if kategorie == "memo":
        tief = los.get("schaetzung_tief")
        if not tief:
            return None
        t = text.lower()
        zert = any(w in t for w in ZERTIFIKAT)
        if config.MEMO_NUR_MIT_ZERTIFIKAT and not zert:
            return None
        score = los.get("score")
        if score is not None and score < config.MIN_VERKAEUFER_SCORE:
            return None
        gesamt = gesamtpreis(gebot, los.get("versand"), los.get("land"))
        return {
            "max_gebot": max_gebot(tief * config.SCHWELLE_MEMO, los.get("versand"), los.get("land")),
            "schnaeppchen": gebot > 0 and gesamt <= tief * config.SCHWELLE_MEMO,
            "gesamt": gesamt, "vergleich": tief,
            "ersparnis_prozent": round((1 - gesamt / tief) * 100, 1),
            "zeile": (f"Schätzung {eur(tief)} bis {eur(los.get('schaetzung_hoch') or tief)}"
                      + (" · Zertifikat/Nachweis erwähnt ✅" if zert else " · kein Nachweis erwähnt")),
            "zertifikat": zert,
        }
    return None
