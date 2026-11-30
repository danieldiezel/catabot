"""Telegram: Meldungen senden, Knöpfe auswerten (ohne Dauer-Bot, per getUpdates)."""
import html
from datetime import datetime

import requests

import config

API = "https://api.telegram.org/bot{token}/{methode}"


def _rufe(methode, **daten):
    if not config.TELEGRAM_TOKEN:
        print(f"[telegram aus] {methode}: {daten.get('text', '')[:200]}")
        return None
    r = requests.post(API.format(token=config.TELEGRAM_TOKEN, methode=methode),
                      json=daten, timeout=30)
    r.raise_for_status()
    return r.json()


def sende(text, knoepfe=None):
    stunde = datetime.now().hour
    daten = {"chat_id": config.TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML",
             "disable_web_page_preview": False,
             # nachts lautlos (23 bis 7 Uhr)
             "disable_notification": stunde >= 23 or stunde < 7}
    if knoepfe:
        daten["reply_markup"] = {"inline_keyboard": knoepfe}
    return _rufe("sendMessage", **daten)


def los_knoepfe(lid, url):
    return [[{"text": "🔗 Öffnen", "url": url}],
            [{"text": "⭐ Merken", "callback_data": f"mer:{lid}"},
             {"text": "🙈 Ignorieren", "callback_data": f"ign:{lid}"}]]


def e(text):
    return html.escape(str(text or ""))


def knoepfe_verarbeiten(db):
    """Holt neue Klicks seit dem letzten Lauf und setzt den Status der Lose."""
    if not config.TELEGRAM_TOKEN:
        return
    offset = int(db.meta("tg_offset", "0"))
    antwort = _rufe("getUpdates", offset=offset, timeout=0,
                    allowed_updates=["callback_query"])
    for upd in (antwort or {}).get("result", []):
        offset = max(offset, upd["update_id"] + 1)
        cb = upd.get("callback_query")
        if not cb or str(cb.get("message", {}).get("chat", {}).get("id")) != str(config.TELEGRAM_CHAT_ID):
            continue
        art, _, lid = (cb.get("data") or "").partition(":")
        if not lid.isdigit():
            continue
        if art == "ign":
            db.setze(int(lid), status="ignoriert")
            hinweis = "Ignoriert, keine weiteren Meldungen"
        elif art == "mer":
            db.setze(int(lid), status="gemerkt")
            hinweis = "Gemerkt, Erinnerung 30 Min vor Ende"
        else:
            continue
        _rufe("answerCallbackQuery", callback_query_id=cb["id"], text=hinweis)
    db.meta_setzen("tg_offset", offset)
