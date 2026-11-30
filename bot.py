"""Telegram-Bot (läuft dauerhaft): Catawiki-Link oder Titel schicken, Bewertung zurück.

Beispiele:
  [geteilter Catawiki-Link aus der App]
  1 oz Krugerrand 2023 Gebot 2900
  FC Bayern Trikot signiert Müller, Schätzung 400-600, Gebot 120
  2950            (neues Gebot für das zuletzt geschickte Los)
Befehle: /spot, /gemerkt, /hilfe
"""
import json
import time
import traceback

import bewertung
import config
import eingabe
import meldung
import metalle
import telegram
from catawiki import eur
from db import DB

HILFE = (
    "Schick mir einen Catawiki-Link (Teilen in der App) oder einen Titel, gern mit Gebot.\n\n"
    "<b>Beispiele</b>\n"
    "• 1 oz Krugerrand 2023 Gebot 2900\n"
    "• 10 x 1 oz Silber Maple Leaf 280 €\n"
    "• Müller Trikot signiert Schätzung 400-600 Gebot 120\n"
    "• Nur eine Zahl = neues Gebot für das letzte Los\n\n"
    "Zusätze: <i>Versand 12</i>, <i>Land USA</i>\n"
    "Befehle: /spot /gemerkt /hilfe"
)


def _letztes(db):
    roh = db.meta("letztes")
    return json.loads(roh) if roh else None


def _bewerte_und_antworte(db, los, chat, msg_id):
    kat = bewertung.kategorie_fuer(los.get("titel") or "")
    ergebnis = bewertung.bewerte(los, kat, db)
    db.meta_setzen("letztes", json.dumps(los))
    if ergebnis is None:
        if kat == "memo":
            t = (los.get("titel") or "").lower()
            if any(w in t for w in ("diamant", "diamond", "brillant", "saphir", "rubin",
                                    "smaragd", "edelstein", "gemstone", "ct ")):
                art = ("Edelsteine haben keinen Tagespreis wie Gold, ihr Wert hängt von "
                       "Farbe, Reinheit, Schliff und Labor ab.")
            else:
                art = "Das ist kein Gold, Silber oder Platin, also gibt es keinen Materialwert."
            telegram.sende(f"{art} Ich vergleiche deshalb mit der Catawiki-Schätzung (steht "
                           "auf der Losseite). Schick sie mir, z. B. "
                           "<i>Schätzung 400-600 Gebot 150</i>.",
                           chat_id=chat, antwort_auf=msg_id)
        else:
            telegram.sende("Konnte das nicht bewerten.", chat_id=chat, antwort_auf=msg_id)
        return
    if los.get("id"):
        db.los_speichern(los, kat, "telegram")
    knoepfe = telegram.los_knoepfe(los["id"], los.get("url")) if los.get("id") else None
    telegram.sende(meldung.text(los, ergebnis), knoepfe, chat_id=chat, antwort_auf=msg_id)


def nachricht(db, msg):
    chat = msg["chat"]["id"]
    if str(chat) != str(config.TELEGRAM_CHAT_ID):
        return  # nur Daniels Chat
    text = (msg.get("text") or msg.get("caption") or "").strip()
    if not text:
        return
    befehl = text.split()[0].lower().split("@")[0]
    if befehl in ("/start", "/hilfe", "/help"):
        telegram.sende(HILFE, chat_id=chat)
        return
    if befehl == "/spot":
        zeilen = [f"{m}: {metalle.spot_eur_pro_g(m, db):.2f} €/g · "
                  f"{eur(metalle.spot_eur_pro_g(m, db) * metalle.UNZE_G)}/oz"
                  for m in ("gold", "silber", "platin")]
        telegram.sende("\n".join(zeilen), chat_id=chat)
        return
    if befehl == "/gemerkt":
        zeilen = db.con.execute(
            "SELECT * FROM lose WHERE status='gemerkt' ORDER BY zuletzt DESC LIMIT 15").fetchall()
        telegram.sende("\n".join(f"⭐ <a href=\"{z['url']}\">{telegram.e(z['titel'])}</a>"
                                 for z in zeilen) or "Noch nichts gemerkt.", chat_id=chat)
        return

    gelesen = eingabe.lies(text)
    letztes = _letztes(db)
    if gelesen["nur_zahl"] is not None:
        if not letztes:
            telegram.sende("Schick mir zuerst ein Los (Link oder Titel).", chat_id=chat)
            return
        letztes["gebot"] = gelesen["nur_zahl"]
        _bewerte_und_antworte(db, letztes, chat, msg["message_id"])
        return
    los = {k: v for k, v in gelesen.items() if k != "nur_zahl"}
    # Nur Schätzung/Versand nachgeliefert -> an das letzte Los hängen
    if not los["titel"] and not los["id"] and letztes:
        for k, v in los.items():
            if v is not None:
                letztes[k] = v
        los = letztes
    if not los.get("titel"):
        telegram.sende("Ich brauche einen Titel. Teil den Link aus der Catawiki-App "
                       "oder schreib den Titel dazu.", chat_id=chat)
        return
    _bewerte_und_antworte(db, los, chat, msg["message_id"])


def knopf(db, cb):
    if str(cb.get("message", {}).get("chat", {}).get("id")) != str(config.TELEGRAM_CHAT_ID):
        return
    art, _, lid = (cb.get("data") or "").partition(":")
    hinweis = ""
    if lid.isdigit() and art in ("mer", "ign"):
        status = "gemerkt" if art == "mer" else "ignoriert"
        db.setze(int(lid), status=status)
        hinweis = "Gemerkt (/gemerkt)" if art == "mer" else "Ignoriert, wird nicht mehr gemeldet"
    telegram.rufe("answerCallbackQuery", callback_query_id=cb["id"], text=hinweis)


def main():
    if not config.TELEGRAM_TOKEN or not config.TELEGRAM_CHAT_ID:
        print("TELEGRAM_TOKEN/TELEGRAM_CHAT_ID fehlen in .env, Bot beendet sich.")
        return
    db = DB()
    offset = int(db.meta("tg_offset", "0"))
    print("Bot läuft.")
    while True:
        try:
            antwort = telegram.rufe("getUpdates", http_timeout=70, offset=offset, timeout=50,
                                    allowed_updates=["message", "callback_query"])
            for upd in (antwort or {}).get("result", []):
                offset = upd["update_id"] + 1
                db.meta_setzen("tg_offset", offset)
                try:
                    if "message" in upd:
                        nachricht(db, upd["message"])
                    elif "callback_query" in upd:
                        knopf(db, upd["callback_query"])
                except Exception:
                    traceback.print_exc()
                    telegram.sende("⚠️ Da ist etwas schiefgelaufen, siehe Log auf dem Pi.")
        except Exception:
            traceback.print_exc()
            time.sleep(15)


if __name__ == "__main__":
    main()
