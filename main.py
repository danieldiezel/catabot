"""Catawiki-Schnäppchen-Bot.

Befehle:
  python main.py mail              Catawiki-Mails auswerten und Treffer per Telegram melden (Timer)
  python main.py mail-diagnose [T] zeigt, welche Lose der Bot in den Mails der letzten T Tage findet
  python main.py titel "<text>"    Edelmetall-Erkennung + Schmelzwert + Max-Gebot für einen Titel
  python main.py spot              aktuelle Spotpreise in €/g
  python main.py gemerkt           gemerkte Lose
  python bot.py                    Telegram-Bot (läuft als Dienst catabot-telegram)
"""
import sys

import bewertung
import config
import mail
import meldung
import metalle
import telegram
from catawiki import eur
from db import DB


def schwelle(ergebnis):
    return {"gold": config.SCHWELLE_GOLD, "silber": config.SCHWELLE_SILBER,
            "platin": config.SCHWELLE_PLATIN}.get(ergebnis.get("metall"), config.SCHWELLE_MEMO)


def mail_auswerten(db):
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
                ergebnis = bewertung.bewerte(los, kat, db)
            except Exception as ex:
                print(f"Bewertung {los['id']}: {ex}")
                continue
            if not ergebnis:
                continue
            grenze = ergebnis["vergleich"] * schwelle(ergebnis) * config.MAIL_TOLERANZ
            if ergebnis["gesamt"] > grenze:
                continue
            telegram.sende(meldung.text(los, ergebnis, f"Stand der Mail „{betreff[:60]}“, "
                                        "Gebot kann inzwischen höher sein"),
                           telegram.los_knoepfe(los["id"], los["url"]))
            db.setze(los["id"], stufe=1, gemeldet_gebot=los["gebot"])
            gemeldet += 1
        db.mail_merken(mid, betreff, len(lose))
    print(f"Mails: {mails} neu, {gefunden} Lose erkannt, {gemeldet} gemeldet.")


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
