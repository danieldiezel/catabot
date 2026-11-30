"""Einstellungen aus .env (ohne Zusatzpaket)."""
import os
from pathlib import Path

BASIS = Path(__file__).resolve().parent


def _lade_env(pfad: Path) -> None:
    if not pfad.exists():
        return
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        k, v = zeile.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_lade_env(BASIS / ".env")


def _f(name, standard):
    try:
        return float(os.environ.get(name, standard))
    except ValueError:
        return float(standard)


def _liste(name, standard):
    roh = os.environ.get(name, standard)
    return [x.strip() for x in roh.split(",") if x.strip()]


TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

DB_PFAD = os.environ.get("DB_PFAD", str(BASIS / "catawiki.db"))

# Abruf
SUCH_URL = os.environ.get("SUCH_URL", "https://www.catawiki.com/de/s?q={q}&page={seite}")
LOS_URL = os.environ.get("LOS_URL", "https://www.catawiki.com/de/l/{id}")
BIETEN_API = os.environ.get(
    "BIETEN_API", "https://www.catawiki.com/buyer/api/v3/bidding/lots?ids={ids}"
)
MAX_SEITEN = int(_f("MAX_SEITEN", 2))
PAUSE_SEKUNDEN = _f("PAUSE_SEKUNDEN", 4)
MAX_DETAIL_ABRUFE = int(_f("MAX_DETAIL_ABRUFE", 40))

# Suchbegriffe
SUCHE_METALLE = _liste(
    "SUCHE_METALLE",
    "Krugerrand,Maple Leaf Gold,Philharmoniker Gold,Goldbarren,Goldmünze,"
    "Silberbarren,Silbermünze 1 oz,Vreneli,20 Mark Gold,Sovereign",
)
SUCHE_MEMO = _liste(
    "SUCHE_MEMO",
    "FC Bayern signiert,Bayern matchworn,Thomas Müller signiert,Kimmich signiert,"
    "Neuer signiert,Beckenbauer signiert,Lahm signiert,Schweinsteiger signiert,"
    "Robben signiert,Ribery signiert,Bayern Triple",
)

# Kosten
GEBUEHR_PROZENT = _f("GEBUEHR_PROZENT", 9)
GEBUEHR_FIX = _f("GEBUEHR_FIX", 3)
VERSAND_STANDARD = _f("VERSAND_STANDARD", 15)
EINFUHR_PROZENT = _f("EINFUHR_PROZENT", 19)  # nicht-EU, nicht für Anlagegold

# Schwellen
SCHWELLE_GOLD = _f("SCHWELLE_GOLD", 1.00)      # Gesamtpreis <= Schmelzwert * Faktor
SCHWELLE_SILBER = _f("SCHWELLE_SILBER", 1.00)
SCHWELLE_PLATIN = _f("SCHWELLE_PLATIN", 1.00)
SCHWELLE_MEMO = _f("SCHWELLE_MEMO", 0.60)      # Gesamtpreis <= untere Schätzung * Faktor
MEMO_NUR_MIT_ZERTIFIKAT = os.environ.get("MEMO_NUR_MIT_ZERTIFIKAT", "0") == "1"
MIN_VERKAEUFER_SCORE = _f("MIN_VERKAEUFER_SCORE", 0)

# Zeitfenster (Minuten vor Auktionsende)
FENSTER_1 = int(_f("FENSTER_1_MIN", 180))
FENSTER_2 = int(_f("FENSTER_2_MIN", 30))
