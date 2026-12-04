"""Text der Telegram-Antwort für ein bewertetes Los."""
import bewertung
import config
from catawiki import eur
from telegram import e

SYMBOL = {"gold": "🥇", "silber": "🥈", "platin": "⚪"}


def text(los: dict, ergebnis: dict, quelle: str = "") -> str:
    symbol = SYMBOL.get(ergebnis.get("metall"), "⚽")
    z = [f"{symbol} <b>{e(los.get('titel'))}</b>", e(ergebnis["zeile"])]
    gebot = los.get("gebot") or 0
    if gebot:
        ok = "✅" if ergebnis["schnaeppchen"] else "❌"
        richtung = "unter" if ergebnis["ersparnis_prozent"] >= 0 else "über"
        z.append(f"Bei Gebot {eur(gebot)}: Gesamt <b>{eur(ergebnis['gesamt'])}</b> {ok} "
                 f"{abs(ergebnis['ersparnis_prozent']):.0f} % {richtung} Vergleichswert")
    z.append(f"💰 <b>Max-Gebot: {eur(ergebnis['max_gebot'])}</b> "
             f"(dann Gesamt ≈ Grenze, inkl. {config.GEBUEHR_PROZENT:g} % + "
             f"{config.GEBUEHR_FIX:g} € + Versand)")
    if los.get("versand") is None:
        z.append(f"Versand geschätzt mit {config.VERSAND_STANDARD:g} €")
    if bewertung.ausserhalb_eu(los.get("land")):
        z.append(f"🌍 Verkäufer außerhalb der EU ({e(los.get('land'))})")
    if quelle:
        z.append(f"<i>{e(quelle)}</i>")
    return "\n".join(z)


ART = {"edelmetall": "🥇", "schmuck": "💍", "diamant": "💎", "sammler": "⚽", "manuell": "✍️"}


def wert_text(los: dict, b: dict, kopf: str = "", quelle: str = "") -> str:
    """Meldung mit Wiederverkaufswert (wert.py) für Mail-Treffer und Erinnerungen."""
    w = b["wert"]
    z = []
    if kopf:
        z.append(f"<b>{e(kopf)}</b>")
    z.append(f"{ART.get(w.get('art'), '🔎')} <b>{e(los.get('titel'))}</b>")
    gebot = los.get("gebot")
    if gebot is not None:
        z.append(f"Gebot {eur(gebot)} → Gesamt <b>{eur(b['gesamt'])}</b>")
    z.append(f"Wert: <b>{eur(w['tief'])}</b> Händler · {eur(w['hoch'])} privat"
             + (" (grob)" if w.get("grob") else ""))
    z.append(f"💰 <b>Max-Gebot: {eur(b['max_gebot'])}</b> (ohne Verlust wiederverkaufbar)")
    for zeile in w.get("zeilen", [])[:3]:
        z.append(f"<i>{e(zeile)}</i>")
    if los.get("versand") is None:
        z.append(f"⚠️ Versand/Land unbekannt, gerechnet mit {config.VERSAND_STANDARD:g} € aus der EU. "
                 "Vor dem Bieten prüfen (Israel/Indien/USA: +50-110 € und 19 % Einfuhr)")
    elif bewertung.ausserhalb_eu(los.get("land")):
        z.append(f"🌍 außerhalb der EU ({e(los.get('land'))}), Einfuhr eingerechnet")
    if quelle:
        z.append(f"<i>{e(quelle)}</i>")
    return "\n".join(z)
