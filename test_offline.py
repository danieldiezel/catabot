"""Offline-Tests ohne Netz: python test_offline.py"""
import os
import tempfile
import time
from datetime import datetime, timedelta, timezone

os.environ["TELEGRAM_TOKEN"] = ""
os.environ["TELEGRAM_CHAT_ID"] = "42"
os.environ["IMAP_HOST"] = "test.invalid"

import bewertung  # noqa: E402
import bot  # noqa: E402
import catawiki  # noqa: E402
import eingabe  # noqa: E402
import mail  # noqa: E402
import main  # noqa: E402
import metalle  # noqa: E402
import telegram  # noqa: E402
from db import DB  # noqa: E402

UNZE = metalle.UNZE_G
fehler = 0


def pruefe(name, ist, soll):
    global fehler
    ok = ist == soll if not isinstance(soll, float) else (ist is not None and abs(ist - soll) < 0.01)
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
pruefe("ohne Feinheit kein Treffer", fg("Goldene Uhr 40 g"), None)

# --- Zahlen ---
pruefe("1.500 = 1500", catawiki.geld("1.500"), 1500.0)
pruefe("1.234,50 €", catawiki.geld("1.234,50 €"), 1234.5)
pruefe("2,5", catawiki.geld("2,5"), 2.5)
pruefe("eur()", catawiki.eur(3365.4), "3.365 €")
pruefe("Los-ID aus Tracking-Link", catawiki.los_ids(
    "https://click.example.com/?u=https%3A%2F%2Fwww.catawiki.com%2Fde%2Fl%2F101234567-1-oz"),
    [101234567])

# --- Bewertung + Max-Gebot ---
spot = {"gold": 2400 / UNZE, "silber": 30 / UNZE, "platin": 900 / UNZE}.get
k = {"titel": "1 oz Krugerrand 2022", "gebot": 1500, "versand": None, "land": "NL"}
r = bewertung.bewerte(k, "metall", spot=spot)
pruefe("Krugerrand Gesamt", r["gesamt"], 1653.0)          # 1500*1,09+3+15
pruefe("Krugerrand Schnäppchen", r["schnaeppchen"], True)
pruefe("Max-Gebot", r["max_gebot"], float(round((2400 - 3 - 15) / 1.09)))
m = {"titel": "FC Bayern Trikot signiert Müller, Beckett COA", "gebot": 120,
     "schaetzung_tief": 400, "schaetzung_hoch": 600}
r = bewertung.bewerte(m, "memo")
pruefe("Trikot Schnäppchen", r["schnaeppchen"], True)
pruefe("Trikot Max-Gebot", r["max_gebot"], float(round((240 - 18) / 1.09)))
pruefe("Nicht-EU Aufschlag", bewertung.gesamtpreis(100, 10, "US"), round(122 * 1.19 + 12, 2))
pruefe("Max-Gebot Nicht-EU", bewertung.max_gebot(1202, 10, "US"), float(round((1000 - 13) / 1.09)))

# --- Telegram-Eingabe ---
e1 = eingabe.lies("Sieh dir dieses Objekt auf Catawiki an: 1 oz Krugerrand 2023 "
                  "https://www.catawiki.com/de/l/101234567-1-oz-krugerrand-2023")
pruefe("Share: Titel", e1["titel"], "1 oz Krugerrand 2023")
pruefe("Share: ID", e1["id"], 101234567)
e2 = eingabe.lies("Müller Trikot signiert Schätzung 400-600 Gebot 120 Versand 12")
pruefe("Text: Titel", e2["titel"], "Müller Trikot signiert")
pruefe("Text: Schätzung", (e2["schaetzung_tief"], e2["schaetzung_hoch"]), (400.0, 600.0))
pruefe("Text: Gebot", e2["gebot"], 120.0)
pruefe("Text: Versand", e2["versand"], 12.0)
e3 = eingabe.lies("10 x 1 oz Silber Maple Leaf 280 €")
pruefe("Euro-Betrag als Gebot", e3["gebot"], 280.0)
pruefe("Nur Zahl", eingabe.lies("2.950")["nur_zahl"], 2950.0)
pruefe("Nur Link -> Titel aus Slug", eingabe.lies(
    "https://www.catawiki.com/de/l/101234999-20-franken-vreneli-gold")["titel"], "20 franken vreneli gold")
pruefe("Baumwolle ist kein Land", eingabe.lies("Trikot aus Baumwolle Gebot 50")["land"], None)

# --- Mail-Parser ---
html = """<html><body><table>
<tr><td><a href="https://t.catawiki.com/r?u=https%3A%2F%2Fwww.catawiki.com%2Fde%2Fl%2F101111111">
<img alt="1 oz Krugerrand 2021" src="x.jpg"></a></td>
<td><a href="https://www.catawiki.com/de/l/101111111">1 oz Krugerrand 2021</a><br>
Aktuelles Gebot € 1.500</td></tr>
<tr><td><a href="https://www.catawiki.com/de/l/102222222">Thomas Müller signiertes Trikot FC Bayern</a>
<br>Schätzung € 400 - € 600<br>Aktuelles Gebot € 90 <a href="https://www.catawiki.com/de/l/102222222">Bieten</a></td></tr>
</table></body></html>"""
lose = {l["id"]: l for l in mail.lose_aus_html(html)}
pruefe("Mail: 2 Lose", sorted(lose), [101111111, 102222222])
pruefe("Mail: Titel", lose[101111111]["titel"], "1 oz Krugerrand 2021")
pruefe("Mail: Gebot", lose[101111111]["gebot"], 1500.0)
pruefe("Mail: Schätzung", lose[102222222]["schaetzung_tief"], 400.0)
pruefe("Mail: Gebot Trikot", lose[102222222]["gebot"], 90.0)

with tempfile.TemporaryDirectory() as tmp:
    db = DB(os.path.join(tmp, "t.db"))
    db.spot_schreiben("gold", 2400 / UNZE, datetime.now().timestamp())
    gesendet = []
    telegram.sende = lambda text, knoepfe=None, **kw: gesendet.append(text)

    # Mail-Durchlauf
    mail.neue_mails = lambda db, tage=None: iter([("<m1>", "Neue Lose für dich", html)])
    main.mail_auswerten(db)
    pruefe("Mail: 2 Meldungen", len(gesendet), 2)
    pruefe("Mail gemerkt", db.mail_bekannt("<m1>"), True)
    gesendet.clear()
    mail.neue_mails = lambda db, tage=None: iter([("<m2>", "Nochmal", html)])
    main.mail_auswerten(db)
    pruefe("Mail: keine Doppelmeldung", len(gesendet), 0)

    # Telegram-Bot
    def schreibe(text):
        bot.nachricht(db, {"chat": {"id": 42}, "message_id": 1, "text": text})
    gesendet.clear()
    schreibe("1 oz Krugerrand 2023 Gebot 2900")
    pruefe("Bot: Antwort", len(gesendet), 1)
    pruefe("Bot: Max-Gebot im Text", "Max-Gebot" in gesendet[0], True)
    pruefe("Bot: zu teuer markiert", "❌" in gesendet[0], True)
    schreibe("1800")
    pruefe("Bot: neues Gebot -> Schnäppchen", "✅" in gesendet[1], True)
    schreibe("Müller Trikot signiert Gebot 50")
    pruefe("Bot: fragt nach Schätzung", "Schätzung" in gesendet[2], True)
    pruefe("Bot: erklärt fehlenden Materialwert", "kein Gold" in gesendet[2], True)
    schreibe("Schätzung 300-500")
    pruefe("Bot: Schätzung nachgeliefert", "Max-Gebot" in gesendet[3], True)
    bot.nachricht(db, {"chat": {"id": 99}, "message_id": 1, "text": "1 oz Krugerrand"})
    pruefe("Bot: fremder Chat ignoriert", len(gesendet), 4)

# --- Seitentext + Wiederverkaufswert (Dashboard) ---
import seite  # noqa: E402
import wert  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

SEITE = """Schmuck und EdelsteineDiamantenAuktion: Weiße DiamantenNr. 108973932
16/40
Ohne mindestpreis - 1 pcs Diamant (Natürlich) - 1.01 ct - Rund - K - I2 - International Gemological Institute (IGI)

Heute 15:23

Aktuelles Gebot
€ 71
Ohne mindestpreis
18 Gebote
22 Interessierte
Bieter 7225
50 € aus: Israel, Lieferung in 7-16 Tagen
Endet in 38m 19s
Verkauft von
ROYAL JEWELRY

Folgen
Israel
Details
Karatgewicht gesamt
1,01
Cut grade
Fair
Reinheitsgrad Diamant
I2
Diamant-Farbgrad
K
Zertifizierung
International Gemological Institute (IGI)
Diamanttyp
Natürlich
Form
Rund
Andere Objekte von ROYAL JEWELRY
Ring Mindestpreis erreicht Aktuelles Gebot € 9999
"""
jetzt = datetime(2026, 12, 1, 14, 45, 0, tzinfo=ZoneInfo("Europe/Berlin"))
s1 = seite.lies(SEITE, jetzt)
pruefe("Seite: Nr", s1["id"], 108973932)
pruefe("Seite: Titel ohne Präfix", s1["titel"][:22], "1 pcs Diamant (Natürli")
pruefe("Seite: Gebot", s1["gebot"], 71.0)
pruefe("Seite: Versand", s1["versand"], 50.0)
pruefe("Seite: Land", s1["land"], "Israel")
pruefe("Seite: ohne Mindestpreis", s1["mindestpreis"], "ohne")
pruefe("Seite: Ende 15:23", s1["ende"].strftime("%H:%M"), "15:23")
pruefe("Seite: andere Lose ignoriert", s1["gebot"] != 9999, True)
pruefe("Seite: Details Reinheit", s1["details"]["reinheit"], "I2")
pruefe("Seite: kein Höchstbieter", s1["hoechstbieter"], False)
w1 = wert.bewerte(s1, spot=lambda m: 108.0)
pruefe("Wert: Diamant geschätzt", w1["wert"]["art"], "diamant")
pruefe("Wert: Nicht-EU erkannt", w1["ausserhalb_eu"], True)
pruefe("Wert: Max-Gebot <= Händlerwert", w1["max_gebot"] < w1["wert"]["tief"], True)

ring = {"titel": "Ring - 14 kt Weißgold - 0.33ct. tw. Diamant (Natürlich)", "gebot": 10,
        "versand": 40, "land": "Belgien",
        "details": {"gesamtgewicht": "2,16 g", "feingehalt": "14 kt", "metall": "Weißgold",
                    "ct_gesamt": "0,33", "anzahl_diamanten": "19", "hauptstein": "Diamant"}}
w2 = wert.bewerte(ring, spot=lambda m: 108.0)
pruefe("Wert: Schmuck", w2["wert"]["art"], "schmuck")
pruefe("Wert: Ring Händlerwert 100-150", 100 <= w2["wert"]["tief"] <= 150, True)
pruefe("Wert: Ring lohnt bei 10 €", w2["ampel"], "gruen")
lab = {"titel": "Anhänger - 14 kt Gelbgold - 1.50ct. tw. Diamant (Laborgezüchtet (Lab Grown))",
       "details": {"gesamtgewicht": "0,81 g", "feingehalt": "14 kt", "metall": "Gelbgold",
                   "ct_gesamt": "1,50", "diamanttyp": "Laborgezüchtet (Lab Grown)"}}
pruefe("Wert: Laborstein kaum Wert", wert.schaetze(lab, spot=lambda m: 108.0)["tief"] < 40, True)
cgl = {"titel": "2 pcs Diamant (Natürlich) - 1.66 ct - Rund - G, H - I2 - CGL (Certified "
                "Gemological Laboratory of Europe)", "details": {"diamanttyp": "Natürlich"}}
pruefe("Wert: 'Laboratory' ist kein Laborstein", wert.schaetze(cgl)["zeilen"][0].startswith("Paar"), True)
pruefe("1/500 oz", fg("2 x 1/500 oz (.999) Gold"), ("gold", round(2 * UNZE / 500, 3)))
pruefe("Nugget 0,13 g", fg("Gold Nugget- 0.13 g"), ("gold", 0.117))

with tempfile.TemporaryDirectory() as tmp:
    os.environ["BILDER_PFAD"] = tmp
    config_db = os.path.join(tmp, "w.db")
    import config  # noqa: E402
    config.DB_PFAD = config_db
    import web  # noqa: E402
    c = web.app.test_client()
    r = c.post("/api/lose", data={"text": SEITE})
    pruefe("Web: speichern", r.status_code, 200)
    r = c.post("/api/lose/108973932", json={"gebot": "120"})
    pruefe("Web: neues Gebot", r.json["gebot"], 120.0)
    pruefe("Web: Liste", len(c.get("/api/lose").json["laufend"]) + len(c.get("/api/lose").json["beendet"]), 1)
    c.delete("/api/lose/108973932")
    pruefe("Web: entfernt", len(c.get("/api/lose").json["laufend"]), 0)

# --- Mail: Ende + Erinnerung ---
import main as hauptprogramm  # noqa: E402
j0 = datetime(2026, 12, 4, 8, 0, tzinfo=ZoneInfo("Europe/Berlin"))
pruefe("Mail-Ende: 'Endet in 2 Std 30 Min'", mail.ende_aus_text("Endet in 2 Std 30 Min", j0).strftime("%H:%M"), "10:30")
pruefe("Mail-Ende: 'endet heute 15:11'", mail.ende_aus_text("Los endet heute 15:11", j0).strftime("%H:%M"), "15:11")
pruefe("Mail-Ende: 'Endet am 7. Dez. 19:22'", mail.ende_aus_text("Endet am 7. Dez. 19:22", j0).strftime("%d.%m %H:%M"), "07.12 19:22")
pruefe("Mail-Ende: nichts", mail.ende_aus_text("Jetzt bieten", j0), None)

with tempfile.TemporaryDirectory() as tmp:
    db2 = DB(os.path.join(tmp, "e.db"))
    db2.spot_schreiben("gold", 108.0, time.time() + 9999)
    jetzt_utc = datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc)
    for lid, minuten in ((111, 45), (222, 180)):
        db2.los_speichern({"id": lid, "titel": "2 Gramm - Gold - C. Hafner", "gebot": 150,
                           "ende": jetzt_utc + timedelta(minutes=minuten), "auf_dashboard": 1,
                           "versand": 15, "land": "Deutschland"})
    gesendet.clear()
    hauptprogramm.erinnern(db2, jetzt_utc)
    pruefe("Erinnerung: nur das Los < 60 min", len(gesendet), 1)
    pruefe("Erinnerung: Text mit Max-Gebot", "Max-Gebot" in gesendet[0], True)
    hauptprogramm.erinnern(db2, jetzt_utc)
    pruefe("Erinnerung: nur einmal", len(gesendet), 1)


# --- eBay (nachgebaute API-Antworten, kein Netz) ---
import ebay  # noqa: E402


def teil(iid, titel, gebot, versand=4.99, land="DE", minuten=40, bids=3):
    return {"itemId": f"v1|{iid}|0", "title": titel, "currentBidPrice": {"value": str(gebot), "currency": "EUR"},
            "bidCount": bids, "itemWebUrl": f"https://www.ebay.de/itm/{iid}",
            "itemEndDate": (datetime(2026, 12, 7, 18, 0, tzinfo=timezone.utc) + timedelta(minutes=minuten))
            .strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "itemLocation": {"country": land},
            "shippingOptions": [{"shippingCostType": "FIXED", "shippingCost": {"value": str(versand), "currency": "EUR"}}],
            "image": {"imageUrl": "https://i.ebayimg.com/x.jpg"}}


pruefe("Goldfolie-Banknote keine 10-Mark-Münze",
       fg("Goldbarren 10 Mark Deutsche Länder 1948 , Tschad 3000 Francs CFA  999er Gold"), None)
pruefe("10 Mark Kaiserreich weiter erkannt", fg("10 Mark Gold Preußen Wilhelm II 1905 A"), ("gold", 3.584))
_, mfolie = ebay.kandidat(ebay.los_aus(teil(9, "Goldbarren 10 Mark Deutsche Länder 1948 999er Gold", 19.99)), lambda m: 110.0)
pruefe("eBay: Goldfolie nie melden", mfolie, False)
lp = ebay.los_aus(teil(20, "Pandora 14ct Gold Ring Of Flowers Spacer Charm Retired Marked ALE 585 1.5g", 112, 28, "GB"))
bp, mp = ebay.kandidat(lp, lambda m: 110.0)
pruefe("eBay: '14ct Gold' = 14 Karat, nicht 14 ct Steine", "ct_gesamt" in wert._aus_titel(lp["titel"]), False)
pruefe("eBay: Pandora 1,5 g Händlerwert ~80 €", 70 <= bp["wert"]["tief"] <= 95, True)
pruefe("eBay: Pandora bei 112 € nicht gemeldet", mp, False)
pruefe("Diamantring ct weiter erkannt", wert._aus_titel("Ring 585 Gold 0,50 ct Brillant")["ct_gesamt"], "0,50")
pruefe("'0, 1 g' = 0,1 g", fg("1 x 0, 1 g  Gold Barren - 999,9 MYAURUM"), ("gold", 0.1))
pruefe("'o, 1 g' = 0,1 g", fg("1 x o, 1 g Gold Barren - 999,9 MYAURUM"), ("gold", 0.1))
pruefe("Silbermünze mit 'Golden' bleibt Silber", metalle.erkenne_metall("American Eagle Silbermünze 1 oz Feinsilber 999 Golden Eagle"), "silber")
pruefe("Goldmünze bleibt Gold", metalle.erkenne_metall("Krügerrand Goldmünze 1 oz Feingold"), "gold")
lg = ebay.los_aus(teil(30, "1 x o, 1 g Gold Barren - 999,9 MYAURUM", 21, 2.7))
_, mg = ebay.kandidat(lg, lambda m: 110.0)
pruefe("eBay: 0,1-g-Barren für 21 € nicht gemeldet", mg, False)
_, ms = ebay.kandidat(ebay.los_aus(teil(31, "American Eagle Silbermünze 1 oz Feinsilber, 999 Golden", 30, 5)),
                      lambda m: {"gold": 110.0, "silber": 1.3}[m])
pruefe("eBay: Silberunze nicht als Gold gemeldet", ms, False)
pruefe("eBay: legacy id", ebay.legacy_id("v1|327476040365|0"), 327476040365)
l1 = ebay.los_aus(teil(1, "Goldkette 585 Gelbgold 6,2 g 50 cm Erbskette", 150))
pruefe("eBay: Gewicht aus Titel", l1["details"].get("gesamtgewicht"), "6,2 g")
pruefe("eBay: Feingehalt aus Titel", l1["details"].get("feingehalt"), "585")
pruefe("eBay: Silberkette nicht als Gold", ebay.los_aus(teil(2, "Goldkette 925er Silber 20 g", 10))["details"]["metall"], "Silber")
pruefe("eBay: Versand", l1["versand"], 4.99)
b1, melden1 = ebay.kandidat(l1, lambda m: 110.0)
pruefe("eBay: keine Käufergebühr", b1["gesamt"], 154.99)
pruefe("eBay: 6,2 g 585 für 150 € wird gemeldet", melden1, True)
_, m2 = ebay.kandidat(ebay.los_aus(teil(3, "Goldkette 585 vergoldet 6,2 g", 20)), lambda m: 110.0)
pruefe("eBay: vergoldet nie melden", m2, False)
_, m3 = ebay.kandidat(ebay.los_aus(teil(4, "Moissanit Ring 585 Gold 3 g", 20)), lambda m: 110.0)
pruefe("eBay: Moissanit nie melden", m3, False)
_, m4 = ebay.kandidat(ebay.los_aus(teil(5, "Goldring 585 3 g", 190)), lambda m: 110.0)
pruefe("eBay: zu teuer nicht melden", m4, False)
mk = ebay.merkmale({"localizedAspects": [
    {"name": "Diamant-Reinheitsgrad", "value": "Sehr, sehr leicht enthalten (VVS1)"},
    {"name": "Diamant-Farbgrad", "value": "F"},
    {"name": "Gesamtkaratgewicht (TCW)", "value": "0,24 ctw und darunter"},
    {"name": "Zertifikat", "value": "Super-Diamant"},
    {"name": "Gewicht", "value": "1 kg"}]})
pruefe("eBay: Reinheit aus Merkmal", mk.get("reinheit"), "VVS1")
pruefe("eBay: ct-Spanne verworfen", "ct_gesamt" in mk, False)
pruefe("eBay: Eigenzertifikat = ohne Labor", mk.get("labor"), "kein")
pruefe("eBay: 1 kg kein Schmuckgewicht", "gesamtgewicht" in mk, False)
pruefe("eBay: Farbspanne", ebay.merkmale({"localizedAspects": [{"name": "Diamant-Farbgrad", "value": "Fast farblos (G-J)"}]})["farbe"], "G, J")

with tempfile.TemporaryDirectory() as tmp:
    db3 = DB(os.path.join(tmp, "eb.db"))
    import config as cfg  # noqa: E402
    cfg.EBAY_SUCHEN = ["585 gold", "goldring"]
    abrufe = []
    treffer = [teil(10, "Goldkette 585 6,2 g", 150), teil(11, "Goldring 585 Brillant", 30),
               teil(12, "Goldring 333", 500)]
    def artikel_fake(iid):
        abrufe.append(iid)
        return {"localizedAspects": [{"name": "Gesamtgewicht", "value": "2,5 g"},
                                     {"name": "Feingehalt", "value": "585"}]}
    gesendet.clear()
    r = ebay.lauf(db3, lambda m: 110.0, datetime(2026, 12, 7, 18, 0, tzinfo=timezone.utc),
                  suche_fn=lambda q, bis: treffer, artikel_fn=artikel_fake)
    pruefe("eBay-Lauf: doppelte Treffer nur einmal", r["gesehen"], 3)
    pruefe("eBay-Lauf: Details nur ohne Gewicht", len(abrufe), 2)
    pruefe("eBay-Lauf: 2 Meldungen (Kette + Ring 2,5 g für 30 €)", len(r["gemeldet"]), 2)
    pruefe("eBay-Lauf: Telegram gesendet", len(gesendet), 2)
    pruefe("eBay-Lauf: Text", "eBay-Schnäppchen" in gesendet[0] and "Max-Gebot" in gesendet[0], True)
    pruefe("eBay-Lauf: auf Dashboard", db3.los(10)["auf_dashboard"], 1)
    r2 = ebay.lauf(db3, lambda m: 110.0, datetime(2026, 12, 7, 18, 5, tzinfo=timezone.utc),
                   suche_fn=lambda q, bis: treffer, artikel_fn=artikel_fake)
    pruefe("eBay-Lauf: nicht doppelt melden", len(r2["gemeldet"]), 0)
    pruefe("eBay-Lauf: Details gemerkt", len(abrufe), 2)

print("\nAlles OK" if not fehler else f"\n{fehler} Fehler")
raise SystemExit(1 if fehler else 0)
