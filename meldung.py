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
