"""Catabot-Dashboard: Lose sammeln, nach Ende sortiert, mit Countdown, Bild, Gebot und Wert.

Start:  venv/bin/python web.py   (Dienst catabot-web, Port aus CATABOT_PORT, Standard 5130)

Catawiki blockt Abrufe vom Pi. Deshalb kopierst du den Seitentext selbst
(Losseite öffnen -> Alles auswählen -> Kopieren) und fügst ihn hier ein.
Bild: Screenshot oder Foto hochladen.
"""
import json
import time
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import Flask, Response, abort, jsonify, render_template, request, send_from_directory

import bewertung
import config
import metalle
import seite
import wert
from catawiki import los_ids, los_url
from db import DB

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024
BILDER = Path(config.BILDER_PFAD)
BILDER.mkdir(parents=True, exist_ok=True)
ENDUNGEN = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}


def schutz(f):
    @wraps(f)
    def innen(*a, **kw):
        if config.WEB_USER:
            auth = request.authorization
            if not auth or auth.username != config.WEB_USER or auth.password != config.WEB_PASS:
                return Response("Login nötig", 401, {"WWW-Authenticate": 'Basic realm="Catabot"'})
        return f(*a, **kw)
    return innen


def spot_funktion(db):
    """Spotpreis mit Rückfall auf den letzten gespeicherten Wert, falls das Internet hakt."""
    def spot(metall):
        try:
            return metalle.spot_eur_pro_g(metall, db)
        except Exception:
            alt = db.spot_lesen(metall)
            if alt:
                return alt[0]
            raise
    return spot


def als_dict(z, db):
    los = dict(z)
    los["details"] = json.loads(los["details"]) if los.get("details") else {}
    manuell = (los["wert_tief"], los["wert_hoch"]) if los.get("wert_tief") is not None else None
    try:
        b = wert.bewerte(los, spot=spot_funktion(db), manuell=manuell)
    except Exception as ex:
        b = {"wert": None, "gesamt": bewertung.gesamtpreis(los.get("gebot") or 0, los.get("versand"),
                                                          los.get("land")),
             "max_gebot": None, "ampel": "grau", "fehler": f"Bewertung fehlgeschlagen: {ex}",
             "ausserhalb_eu": bewertung.ausserhalb_eu(los.get("land"))}
    los["bewertung"] = b
    if (los.get("bild") or "").startswith("https://"):
        los["bild_url"] = los["bild"]          # eBay-Bild direkt verlinkt
    else:
        los["bild_url"] = f"bild/{los['bild']}?v={int(Path(BILDER / los['bild']).stat().st_mtime)}" \
            if los.get("bild") and (BILDER / los["bild"]).exists() else None
    los["versand_geschaetzt"] = los.get("versand") is None
    return los


def _bild_speichern(lid, datei):
    if not datei or not datei.filename:
        return None
    endung = ENDUNGEN.get(datei.mimetype)
    if not endung:
        abort(400, "Bitte ein Bild (JPG, PNG, WEBP) hochladen")
    for alt in BILDER.glob(f"{lid}.*"):
        alt.unlink()
    name = f"{lid}.{endung}"
    datei.save(BILDER / name)
    return name


@app.get("/")
@schutz
def index():
    return render_template("dashboard.html", port=config.WEB_PORT)


@app.get("/api/lose")
@schutz
def api_lose():
    db = DB()
    lose = [als_dict(z, db) for z in db.dashboard()]
    jetzt = datetime.now(timezone.utc).isoformat()
    laufend = sorted((l for l in lose if not l["ende"] or l["ende"] > jetzt),
                     key=lambda l: l["ende"] or "9999")
    beendet = sorted((l for l in lose if l["ende"] and l["ende"] <= jetzt),
                     key=lambda l: l["ende"], reverse=True)
    return jsonify(laufend=laufend, beendet=beendet, server_zeit=jetzt)


@app.post("/api/lose")
@schutz
def api_neu():
    """Formular: text (Seitentext), link (optional), bild (optional), id (beim Aktualisieren)."""
    text = request.form.get("text", "")
    link = request.form.get("link", "").strip()
    gelesen = seite.lies(text) if text.strip() else {"details": {}}
    lid = gelesen.get("id")
    if not lid and link:
        ids = los_ids(link)
        lid = ids[0] if ids else None
    if not lid and request.form.get("id"):
        lid = int(request.form["id"])
    if not lid:
        lid = -int(time.time())  # ohne Los-Nr.: eigene Nummer, Link fehlt dann
    if not (text.strip() or request.files.get("bild")):
        abort(400, "Bitte den Seitentext einfügen")

    db = DB()
    los = {k: v for k, v in gelesen.items() if k != "details"}
    los["id"] = lid
    if los.get("ende"):
        los["ende"] = los["ende"].astimezone(timezone.utc)  # einheitlich UTC, sortierbar
    if lid > 0:
        los["url"] = los.get("url") or los_url(lid)
    if gelesen.get("details"):
        los["details"] = json.dumps(gelesen["details"], ensure_ascii=False)
    if los.get("hoechstbieter") is not None:
        los["hoechstbieter"] = int(los["hoechstbieter"])
    los["auf_dashboard"] = 1
    alt = db.los(lid)
    if not los.get("titel") and not alt:
        los["titel"] = f"Los {lid}" if lid > 0 else "Ohne Titel"
    db.los_speichern(los, kategorie="dashboard", suchbegriff="dashboard")
    if text.strip():
        db.setze(lid, text_zeit=datetime.now(timezone.utc).isoformat())
    name = _bild_speichern(lid, request.files.get("bild"))
    if name:
        db.setze(lid, bild=name)
    return jsonify(als_dict(db.los(lid), db))


@app.post("/api/lose/<int:lid>")
@schutz
def api_aendern(lid):
    db = DB()
    if not db.los(lid):
        abort(404)
    daten = request.get_json(force=True) or {}
    erlaubt = {"gebot", "versand", "land", "wert_tief", "wert_hoch", "notiz", "titel"}
    setz = {}
    for k, v in daten.items():
        if k not in erlaubt:
            continue
        if k in ("gebot", "versand", "wert_tief", "wert_hoch"):
            v = None if v in ("", None) else float(str(v).replace(",", "."))
        setz[k] = v
    if "wert_tief" in setz and setz.get("wert_hoch") is None and setz["wert_tief"] is not None:
        setz["wert_hoch"] = setz["wert_tief"]
    if setz:
        db.setze(lid, **setz)
    return jsonify(als_dict(db.los(lid), db))


@app.post("/api/lose/<int:lid>/bild")
@schutz
def api_bild(lid):
    db = DB()
    if not db.los(lid):
        abort(404)
    name = _bild_speichern(lid, request.files.get("bild"))
    if not name:
        abort(400, "Kein Bild")
    db.setze(lid, bild=name)
    return jsonify(als_dict(db.los(lid), db))


@app.delete("/api/lose/<int:lid>")
@schutz
def api_entfernen(lid):
    DB().setze(lid, auf_dashboard=0)
    return jsonify(ok=True)


@app.post("/api/beendete-entfernen")
@schutz
def api_beendete_entfernen():
    db = DB()
    jetzt = datetime.now(timezone.utc).isoformat()
    for z in db.dashboard():
        if z["ende"] and z["ende"] <= jetzt:
            db.setze(z["id"], auf_dashboard=0)
    return jsonify(ok=True)


@app.get("/bild/<path:name>")
@schutz
def bild(name):
    return send_from_directory(BILDER, name, max_age=86400)


@app.errorhandler(400)
def fehler_400(ex):
    return jsonify(fehler=str(ex.description)), 400


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=config.WEB_PORT, threaded=True)
