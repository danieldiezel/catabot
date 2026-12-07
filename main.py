"""Catawiki-Schnäppchen-Bot.

Befehle:
  python main.py mail              Catawiki-Mails auswerten und Treffer per Telegram melden (Timer)
  python main.py erinnern          Telegram-Erinnerung ~1 h vor Ende für Dashboard-Lose (Timer)
  python main.py ebay              eBay-Auktionen kurz vor Ende prüfen, Schnäppchen melden (Timer)
  python main.py ebay-diagnose [Suchbegriff]  zeigt, was die eBay-Suche findet und wie es bewertet wird
  python main.py mail-diagnose [T] zeigt, welche Lose der Bot in den Mails der letzten T Tage findet
  python main.py titel "<text>"    Edelmetall-Erkennung + Schmelzwert + Max-Gebot für einen Titel
  python main.py spot              aktuelle Spotpreise in €/g
  python main.py gemerkt           gemerkte Lose
  python bot.py                    Telegram-Bot (läuft als Dienst catabot-telegram)
"""
import json
import sys
from datetime import datetime, timedelta, timezone

import bewertung
import config
import ebay
import mail
import meldung
import metalle
import telegram
import wert
from catawiki import eur
from db import DB


def schwelle(ergebnis):
    return {"gold": config.SCHWELLE_GOLD, "silber": config.SCHWELLE_SILBER,
            "platin": config.SCHWELLE_PLATIN}.get(ergebnis.get("metall"), config.SCHWELLE_MEMO)


def spot_fn(db):
    def spot(metall):
        try:
            return metalle.spot_eur_pro_g(metall, db)
        except Exception:
            alt = db.spot_lesen(metall)
            if alt:
                return alt[0]
            raise
    return spot


def _bewerte_los(db, los):
    """Wiederverkaufswert (wert.py). None, wenn nicht schätzbar."""
    z = db.los(los["id"]) if los.get("id") else None
    manuell = (z["wert_tief"], z["wert_hoch"]) if z is not None and z["wert_tief"] is not None else None
    b = wert.bewerte(los, spot=spot_fn(db), manuell=manuell)
    return b if b.get("wert") and b.get("max_gebot") is not None else None


def mail_auswerten(db):
    """Catawiki-Mails (gespeicherte Suchen) lesen. Ein Los wird gemeldet, wenn das Gebot unter dem
    Max-Gebot liegt (Gesamtpreis <= Händlerwert). Treffer landen auch im Dashboard; ist das Ende
    bekannt, kommt ~1 h vorher eine Erinnerung (main.py erinnern)."""
    if not config.IMAP_HOST:
        print("IMAP_HOST nicht gesetzt, Mail-Auswertung pausiert.")
        return
    mails = gefunden = gemeldet = 0
    for mid, betreff, html in mail.neue_mails(db):
        mails += 1
        lose = mail.lose_aus_html(html)
        gefunden += len(lose)
        for los in lose:
            alt = db.los(los["id"])
            if alt and (alt["status"] == "ignoriert" or alt["stufe"] >= 1):
                continue
            kat = bewertung.kategorie_fuer(los["titel"])
            db.los_speichern(los, kat, f"mail: {betreff[:60]}")
            if not los["gebot"]:
                continue  # ohne Gebot keine Aussage möglich
            try:
                b = _bewerte_los(db, los)
            except Exception as ex:
                print(f"Bewertung {los['id']}: {ex}")
                continue
            if not b or los["gebot"] > b["max_gebot"]:
                continue
            telegram.sende(meldung.wert_text(los, b, "🔔 Schnäppchen-Kandidat",
                                             f"aus Mail „{betreff[:60]}“, Gebot kann inzwischen höher sein"),
                           telegram.los_knoepfe(los["id"], los["url"]))
            db.setze(los["id"], stufe=1, gemeldet_gebot=los["gebot"])
            if config.MAIL_AUF_DASHBOARD:
                db.setze(los["id"], auf_dashboard=1, quelle="mail")
            gemeldet += 1
        db.mail_merken(mid, betreff, len(lose))
    print(f"Mails: {mails} neu, {gefunden} Lose erkannt, {gemeldet} gemeldet.")


def erinnern(db, jetzt=None):
    """Dashboard-Lose, die in <= ERINNERUNG_MIN Minuten enden: einmal per Telegram erinnern."""
    jetzt = jetzt or datetime.now(timezone.utc)
    grenze = jetzt + timedelta(minutes=config.ERINNERUNG_MIN)
    n = 0
    for z in db.dashboard():
        if not z["ende"] or z["erinnert"]:
            continue
        ende = datetime.fromisoformat(z["ende"])
        if not (jetzt < ende <= grenze):
            continue
        los = dict(z)
        los["details"] = json.loads(los["details"]) if los.get("details") else {}
        rest = int((ende - jetzt).total_seconds() // 60)
        try:
            b = _bewerte_los(db, los)
        except Exception as ex:
            print(f"Bewertung {los['id']}: {ex}")
            b = None
        if b:
            ok = "✅ liegt unter deinem Max-Gebot" if (los.get("gebot") or 0) <= b["max_gebot"] \
                else "❌ schon über dem Max-Gebot"
            txt = meldung.wert_text(los, b, f"⏰ Endet in {rest} min · {ok}",
                                    "Gebot = letzter bekannter Stand, live auf Catawiki prüfen")
        else:
            txt = (f"<b>⏰ Endet in {rest} min</b>\n{telegram.e(los.get('titel'))}\n"
                   f"Gebot (letzter Stand): {eur(los.get('gebot'))}\nKein Wert geschätzt.")
        telegram.sende(txt, telegram.los_knoepfe(los["id"], los.get("url")))
        db.setze(los["id"], erinnert=1)
        n += 1
    print(f"Erinnerungen: {n}")


def mail_diagnose(tage):
    class OhneMerken(DB):
        def mail_bekannt(self, mid):
            return False
    db = OhneMerken()
    n = 0
    for mid, betreff, html in mail.neue_mails(db, tage):
        n += 1
        lose = mail.lose_aus_html(html)
        print(f"\n== {betreff}  ({len(lose)} Lose, HTML {len(html)} Zeichen)")
        for los in lose[:8]:
            kat = bewertung.kategorie_fuer(los["titel"])
            print(f"  {los['id']} [{kat}] Gebot {los['gebot']} · Schätzung "
                  f"{los['schaetzung_tief']}-{los['schaetzung_hoch']} · {los['titel'][:70]}")
        if not lose and html:
            print("  Keine Lose erkannt. Anfang der Mail:")
            print("  " + html[:800].replace("\n", " "))
    print(f"\n{n} Catawiki-Mails in den letzten {tage} Tagen.")


def main():
    befehl = sys.argv[1] if len(sys.argv) > 1 else "mail"
    db = DB()
    if befehl == "mail":
        mail_auswerten(db)
    elif befehl == "erinnern":
        erinnern(db)
    elif befehl == "ebay":
        if not config.EBAY_CLIENT_ID:
            print("EBAY_CLIENT_ID nicht gesetzt, eBay-Suche pausiert.")
            return
        r = ebay.lauf(db, spot_fn(db))
        print(f"eBay: {r['gesehen']} Auktionen geprüft, {r['details']} Detailabrufe, "
              f"{len(r['gemeldet'])} gemeldet, API-Aufrufe heute {db.meta('ebay_aufrufe', 0)}.")
        for f in r["fehler"][:5]:
            print("  Fehler:", f)
        if r["fehler"] and not r["gesehen"]:
            raise SystemExit(1)
    elif befehl == "ebay-diagnose":
        ebay.diagnose(db, spot_fn(db), " ".join(sys.argv[2:]) or None)
    elif befehl == "mail-diagnose":
        mail_diagnose(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
    elif befehl == "titel":
        text = " ".join(sys.argv[2:])
        fg = metalle.feingewicht(text)
        print(fg or "Nicht erkannt (oder ausgeschlossen).")
        if fg:
            r = bewertung.bewerte({"titel": text, "gebot": 0}, "metall", db)
            print(f"{r['zeile']}\nMax-Gebot: {eur(r['max_gebot'])}")
    elif befehl == "spot":
        for m in ("gold", "silber", "platin"):
            p = metalle.spot_eur_pro_g(m, db)
            print(f"{m}: {p:.2f} €/g · {eur(p * metalle.UNZE_G)}/oz")
    elif befehl == "gemerkt":
        for z in db.con.execute("SELECT * FROM lose WHERE status='gemerkt'"):
            print(f"{z['id']} {z['titel'][:70]} {z['url']}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
