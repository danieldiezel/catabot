"""Catawiki-Schnäppchen-Bot.

Befehle:
  python main.py suche            neue Lose zu allen Suchbegriffen auf die Beobachtungsliste
  python main.py pruefen          Lose kurz vor Ende neu laden, bewerten, per Telegram melden
  python main.py diagnose <q|url> zeigt, was der Bot aus einer Such- oder Losseite liest
  python main.py titel "<text>"   testet die Edelmetall-Erkennung an einem Titel
  python main.py spot             aktuelle Spotpreise in €/g
  python main.py liste            Beobachtungsliste (endet in 24 h)
"""
import json
import sys
from datetime import datetime, timezone

import bewertung
import catawiki
import config
import metalle
import telegram
from db import DB


def _rest(ende_iso):
    minuten = (datetime.fromisoformat(ende_iso) - datetime.now(timezone.utc)).total_seconds() / 60
    if minuten >= 60:
        return f"{int(minuten // 60)} h {int(minuten % 60)} min"
    return f"{int(minuten)} min"


def suche(db):
    neu = gesamt = 0
    fehler = []
    for kategorie, begriffe in (("metall", config.SUCHE_METALLE), ("memo", config.SUCHE_MEMO)):
        for begriff in begriffe:
            for seite in range(1, config.MAX_SEITEN + 1):
                try:
                    lose = catawiki.suche(begriff, seite)
                except Exception as ex:
                    fehler.append(f"{begriff} S.{seite}: {ex}")
                    break
                if not lose:
                    break
                for los in lose:
                    if not db.los(los["id"]):
                        neu += 1
                    db.los_speichern(los, kategorie, begriff)
                gesamt += len(lose)
    # Lose ohne Endzeit aus der Suche: Endzeit über die Losseite nachladen
    ohne_ende = db.con.execute(
        "SELECT id FROM lose WHERE ende IS NULL AND status!='ignoriert' LIMIT ?",
        (config.MAX_DETAIL_ABRUFE,)).fetchall()
    for z in ohne_ende:
        try:
            los = catawiki.los_details(z["id"])
            if los:
                db.los_speichern(los)
            else:
                db.setze(z["id"], status="ignoriert")
        except Exception as ex:
            fehler.append(f"Los {z['id']}: {ex}")
    db.aufraeumen()
    print(f"Suche fertig: {gesamt} Lose gelesen, {neu} neu, {len(ohne_ende)} Endzeiten nachgeladen.")
    if fehler:
        print("Fehler:\n  " + "\n  ".join(fehler))
        if gesamt == 0:
            telegram.sende("⚠️ Catawiki-Bot: Suche lieferte keine Lose.\n"
                           + telegram.e("\n".join(fehler[:5])))
            sys.exit(1)


def _aktualisieren(db, zeilen):
    """Neue Gebote holen: erst Batch-API, sonst Losseite."""
    ids = [z["id"] for z in zeilen]
    kategorie = {z["id"]: z["kategorie"] for z in zeilen}
    frisch = catawiki.gebote_batch(ids)
    for lid in ids[:config.MAX_DETAIL_ABRUFE]:
        los = frisch.get(lid)
        alt = db.los(lid)
        fehlt_schaetzung = (kategorie[lid] == "memo" and (los or {}).get("schaetzung_tief") is None
                            and (alt is None or alt["schaetzung_tief"] is None))
        if not los or los.get("ende") is None or fehlt_schaetzung:
            try:
                los = catawiki.los_details(lid) or los
            except Exception as ex:
                print(f"Los {lid}: {ex}")
        if los:
            db.los_speichern(los)


def pruefen(db):
    telegram.knoepfe_verarbeiten(db)
    kandidaten = db.bald_endend(config.FENSTER_1)
    if not kandidaten:
        print("Keine Lose im Zeitfenster.")
        return
    _aktualisieren(db, kandidaten)
    gemeldet = 0
    for z in db.bald_endend(config.FENSTER_1):
        rest_min = (datetime.fromisoformat(z["ende"]) - datetime.now(timezone.utc)).total_seconds() / 60
        stufe_jetzt = 2 if rest_min <= config.FENSTER_2 else 1
        if z["stufe"] >= stufe_jetzt:
            continue
        try:
            ergebnis = bewertung.bewerte(z, z["kategorie"], db)
        except Exception as ex:
            print(f"Bewertung {z['id']}: {ex}")
            continue
        gemerkt = z["status"] == "gemerkt" and stufe_jetzt == 2
        if not ergebnis or (not ergebnis["schnaeppchen"] and not gemerkt):
            continue
        symbol = {"gold": "🥇", "silber": "🥈", "platin": "⚪"}.get(ergebnis.get("metall"), "⚽")
        zeilen = [
            f"{symbol} <b>{telegram.e(z['titel'])}</b>",
            f"Gebot {z['gebot']:,.0f} € · Gesamt ca. <b>{ergebnis['gesamt']:,.0f} €</b> "
            f"(inkl. {config.GEBUEHR_PROZENT:g} % + {config.GEBUEHR_FIX:g} € + Versand)",
            telegram.e(ergebnis["zeile"]),
            f"{'Ersparnis' if ergebnis['ersparnis_prozent'] >= 0 else 'Aufpreis'} "
            f"ca. {abs(ergebnis['ersparnis_prozent']):.0f} % · Ende in {_rest(z['ende'])}",
        ]
        if z["hat_reserve"] and not z["reserve_erreicht"]:
            zeilen.append("⚠️ Mindestpreis noch nicht erreicht")
        if bewertung.ausserhalb_eu(z["land"]):
            zeilen.append(f"🌍 Verkäufer außerhalb der EU ({telegram.e(z['land'])})")
        if gemerkt and not ergebnis["schnaeppchen"]:
            zeilen.insert(0, "⏰ Gemerktes Los endet bald (aktuell kein Schnäppchen mehr)")
        if z["versand"] is None:
            zeilen.append(f"Versand geschätzt ({config.VERSAND_STANDARD:g} €)")
        telegram.sende("\n".join(zeilen), telegram.los_knoepfe(z["id"], z["url"]))
        db.setze(z["id"], stufe=stufe_jetzt, gemeldet_gebot=z["gebot"])
        gemeldet += 1
    print(f"Prüfen fertig: {len(kandidaten)} im Fenster, {gemeldet} gemeldet.")


def diagnose(arg):
    if arg.startswith("http"):
        html = catawiki._hole(arg).text
    elif arg.isdigit():
        html = catawiki._hole(config.LOS_URL.format(id=arg)).text
    else:
        html = catawiki._hole(config.SUCH_URL.format(q=arg, seite=1)).text
    daten = catawiki.next_data(html)
    if not daten:
        print("Kein __NEXT_DATA__ gefunden. Anfang der Seite:")
        print(html[:1500])
        return
    lose = catawiki.finde_lose(daten)
    print(f"{len(lose)} Lose erkannt.")
    for los in list(lose.values())[:5]:
        print(json.dumps(los, default=str, ensure_ascii=False, indent=1))
    if not lose:
        print("Struktur (gekürzt):")
        print(json.dumps(daten, ensure_ascii=False)[:3000])
    # Rohobjekt des ersten Loses, damit Feldnamen angepasst werden können
    roh = []

    def sammeln(o):
        if isinstance(o, dict):
            if catawiki._ist_los(o):
                roh.append(o)
            for v in o.values():
                sammeln(v)
        elif isinstance(o, list):
            for v in o:
                sammeln(v)
    sammeln(daten)
    if roh:
        print("\nRohdaten des ersten Loses:")
        print(json.dumps(roh[0], ensure_ascii=False, indent=1)[:4000])


def main():
    befehl = sys.argv[1] if len(sys.argv) > 1 else "pruefen"
    db = DB()
    if befehl == "suche":
        suche(db)
    elif befehl == "pruefen":
        pruefen(db)
    elif befehl == "diagnose":
        diagnose(" ".join(sys.argv[2:]) or "krugerrand")
    elif befehl == "titel":
        text = " ".join(sys.argv[2:])
        fg = metalle.feingewicht(text)
        print(fg or "Nicht erkannt (oder ausgeschlossen).")
        if fg:
            wert = fg[1] * metalle.spot_eur_pro_g(fg[0], db)
            print(f"Schmelzwert jetzt: {wert:,.2f} €")
    elif befehl == "spot":
        for m in ("gold", "silber", "platin"):
            print(f"{m}: {metalle.spot_eur_pro_g(m, db):.2f} €/g")
    elif befehl == "liste":
        for z in db.bald_endend(24 * 60):
            print(f"{z['id']} [{z['kategorie']}/{z['status']}] {z['gebot']} € · "
                  f"Ende in {_rest(z['ende'])} · {z['titel'][:70]}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
