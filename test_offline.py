"""Offline-Tests ohne Netz: python test_offline.py"""
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

os.environ["TELEGRAM_TOKEN"] = ""

import bewertung  # noqa: E402
import catawiki  # noqa: E402
import main  # noqa: E402
import metalle  # noqa: E402
import telegram  # noqa: E402
from db import DB  # noqa: E402

UNZE = metalle.UNZE_G
fehler = 0


def pruefe(name, ist, soll):
    global fehler
    ok = ist == soll if not isinstance(soll, float) else abs(ist - soll) < 0.01
    print(("OK  " if ok else "FEHLER ") + name + ("" if ok else f": ist {ist!r}, soll {soll!r}"))
    fehler += not ok


def fg(titel):
    r = metalle.feingewicht(titel)
    return None if r is None else (r[0], round(r[1], 3))


# --- Metall-Erkennung ---
pruefe("Krugerrand 1 oz", fg("Südafrika. 1 oz Krugerrand 2023"), ("gold", round(UNZE, 3)))
pruefe("1/10 oz Maple", fg("Kanada 1/10 oz Gold Maple Leaf 2020"), ("gold", round(UNZE / 10, 3)))
pruefe("Silber 1 kg", fg("Silberbarren 1 kg 999 Heraeus"), ("silber", 999.0))
pruefe("Goldbarren 10 g", fg("Goldbarren 10 g 999,9 Umicore"), ("gold", 9.999))
pruefe("Ring 585 3,2 g", fg("Ring Gelbgold 585 mit Diamant, 3,2 g"), ("gold", round(3.2 * 0.585, 3)))
pruefe("18 kt 5 g", fg("Kette 18 kt Gold, 5 g"), ("gold", 3.75))
pruefe("Vreneli Tabelle", fg("Schweiz 20 Franken Vreneli 1935"), ("gold", 5.806))
pruefe("10 x 1 oz Silber", fg("10 x 1 oz Silber Maple Leaf 2024"), ("silber", round(10 * UNZE, 3)))
pruefe("vergoldet raus", fg("Medaille Silber vergoldet 20 g 925"), None)
pruefe("Replik raus", fg("Krugerrand Replica 1 oz"), None)
pruefe("Double Eagle bleibt", fg("USA 20 Dollar Double Eagle Gold 1904 1 oz")[0], "gold")
pruefe("ohne Feinheit kein Treffer", fg("Goldene Uhr 40 g"), None)

# --- Geld/Zeit ---
pruefe("geld dict EUR", catawiki.geld({"EUR": 120}), 120.0)
pruefe("geld cents", catawiki.geld({"amountInCents": 12345}), 123.45)
pruefe("geld string", catawiki.geld("1.234,50 €"), 1234.5)
pruefe("zeit ms", catawiki.zeitpunkt(1_700_000_000_000).year, 2023)

# --- Los-Erkennung in __NEXT_DATA__-ähnlicher Struktur ---
ende = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
seite = {"props": {"pageProps": {"results": {"lots": [
    {"id": 101234567, "title": "1 oz Krugerrand 2022", "url": "https://www.catawiki.com/de/l/101234567",
     "currentBidAmount": {"EUR": 1500}, "biddingEndTime": ende,
     "seller": {"country": {"code": "NL"}, "score": 99.5}},
    {"id": 101234568, "title": "FC Bayern Trikot signiert Müller, mit Beckett COA",
     "currentBid": 120, "estimate": {"min": 400, "max": 600}, "closeAt": ende,
     "hasReservePrice": True, "reservePriceMet": False},
    {"id": 12, "title": "Kategorie, kein Los"},
]}}}}
html = f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(seite)}</script></html>'
lose = catawiki.finde_lose(catawiki.next_data(html))
pruefe("2 Lose erkannt", sorted(lose), [101234567, 101234568])
k = lose[101234567]
pruefe("Gebot", k["gebot"], 1500.0)
pruefe("Land", k["land"], "NL")
m = lose[101234568]
pruefe("Schätzung tief", m["schaetzung_tief"], 400.0)
pruefe("Reserve nicht erreicht", m["reserve_erreicht"], False)

# --- Bewertung ---
spot = {"gold": 2400 / UNZE, "silber": 30 / UNZE, "platin": 900 / UNZE}.get  # €/g fest
r = bewertung.bewerte(k, "metall", spot=spot)
# 1500*1,09+3+15 = 1653 < 2400
pruefe("Krugerrand Gesamt", r["gesamt"], 1653.0)
pruefe("Krugerrand Schnäppchen", r["schnaeppchen"], True)
teuer = dict(k, gebot=2300)
pruefe("Krugerrand zu teuer", bewertung.bewerte(teuer, "metall", spot=spot)["schnaeppchen"], False)
r = bewertung.bewerte(m, "memo")
pruefe("Trikot Gesamt", r["gesamt"], 148.8)  # 120*1,09+3+15
pruefe("Trikot Schnäppchen (<=240)", r["schnaeppchen"], True)
pruefe("Trikot Zertifikat", r["zertifikat"], True)
pruefe("Nicht-EU Aufschlag", bewertung.gesamtpreis(100, 10, "US"), round((109 + 3 + 10) * 1.19, 2))
pruefe("Gold ohne Einfuhr", bewertung.gesamtpreis(100, 10, "US", anlagegold=True), 122.0)

# --- Ablauf pruefen() mit DB, ohne Netz ---
with tempfile.TemporaryDirectory() as tmp:
    db = DB(os.path.join(tmp, "t.db"))
    db.los_speichern(k, "metall", "Krugerrand")
    db.los_speichern(m, "memo", "FC Bayern signiert")
    db.spot_schreiben("gold", 2400 / UNZE, datetime.now().timestamp())
    gesendet = []
    telegram.sende = lambda text, knoepfe=None: gesendet.append(text)
    catawiki.gebote_batch = lambda ids: {}
    catawiki.los_details = lambda lid: None
    main.pruefen(db)
    pruefe("2 Meldungen", len(gesendet), 2)
    pruefe("Reserve-Hinweis", any("Mindestpreis" in t for t in gesendet), True)
    gesendet.clear()
    main.pruefen(db)
    pruefe("keine Doppelmeldung", len(gesendet), 0)
    db.setze(101234567, ende=(datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat())
    main.pruefen(db)
    pruefe("zweite Stufe 30 min", len(gesendet), 1)

print("\nAlles OK" if not fehler else f"\n{fehler} Fehler")
raise SystemExit(1 if fehler else 0)
