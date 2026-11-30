"""Telegram-API (nur das Nötigste)."""
import html
from datetime import datetime

import requests

import config

API = "https://api.telegram.org/bot{token}/{methode}"


def rufe(methode, http_timeout=30, **daten):
    if not config.TELEGRAM_TOKEN:
        print(f"[telegram aus] {methode}: {str(daten.get('text', ''))[:300]}")
        return None
    r = requests.post(API.format(token=config.TELEGRAM_TOKEN, methode=methode),
                      json=daten, timeout=http_timeout)
    r.raise_for_status()
    return r.json()


def sende(text, knoepfe=None, chat_id=None, antwort_auf=None):
    stunde = datetime.now().hour
    daten = {"chat_id": chat_id or config.TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML",
             "disable_web_page_preview": True,
             "disable_notification": stunde >= 23 or stunde < 7}  # nachts lautlos
    if knoepfe:
        daten["reply_markup"] = {"inline_keyboard": knoepfe}
    if antwort_auf:
        daten["reply_parameters"] = {"message_id": antwort_auf}
    return rufe("sendMessage", **daten)


def los_knoepfe(lid, url):
    reihe = [{"text": "⭐ Merken", "callback_data": f"mer:{lid}"},
             {"text": "🙈 Ignorieren", "callback_data": f"ign:{lid}"}]
    return [[{"text": "🔗 Öffnen", "url": url}], reihe] if url else [reihe]


def e(text):
    return html.escape(str(text or ""))
