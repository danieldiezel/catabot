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


TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

DB_PFAD = os.environ.get("DB_PFAD", str(BASIS / "catawiki.db"))

# Mail (IMAP). IONOS: imap.ionos.de, web.de: imap.web.de, GMX: imap.gmx.net, Gmail: imap.gmail.com
IMAP_HOST = os.environ.get("IMAP_HOST", "")
IMAP_PORT = int(_f("IMAP_PORT", 993))
IMAP_USER = os.environ.get("IMAP_USER", "")
IMAP_PASS = os.environ.get("IMAP_PASS", "")
IMAP_ORDNER = os.environ.get("IMAP_ORDNER", "INBOX")
MAIL_TAGE = int(_f("MAIL_TAGE", 3))

# Kosten (Catawiki-Käuferschutz 9 % + 3 €)
GEBUEHR_PROZENT = _f("GEBUEHR_PROZENT", 9)
GEBUEHR_FIX = _f("GEBUEHR_FIX", 3)
VERSAND_STANDARD = _f("VERSAND_STANDARD", 15)
EINFUHR_PROZENT = _f("EINFUHR_PROZENT", 19)  # nicht-EU, nicht für Anlagegold
EINFUHR_FIX = _f("EINFUHR_FIX", 12)          # Auslagepauschale DHL/FedEx bei Einfuhr

# Dashboard
WEB_PORT = int(_f("CATABOT_PORT", 5130))
WEB_USER = os.environ.get("WEB_USER", "")    # leer = ohne Passwort (nur im Heimnetz/Tailscale)
WEB_PASS = os.environ.get("WEB_PASS", "")
BILDER_PFAD = os.environ.get("BILDER_PFAD", str(BASIS / "bilder"))

# Erinnerung vor Auktionsende (Dashboard-Lose und Mail-Treffer mit bekanntem Ende)
ERINNERUNG_MIN = int(_f("ERINNERUNG_MIN", 60))
MAIL_AUF_DASHBOARD = os.environ.get("MAIL_AUF_DASHBOARD", "1") == "1"

# Schwellen
SCHWELLE_GOLD = _f("SCHWELLE_GOLD", 1.00)      # Gesamtpreis <= Schmelzwert * Faktor
SCHWELLE_SILBER = _f("SCHWELLE_SILBER", 1.00)
SCHWELLE_PLATIN = _f("SCHWELLE_PLATIN", 1.00)
SCHWELLE_MEMO = _f("SCHWELLE_MEMO", 0.60)      # Gesamtpreis <= untere Schätzung * Faktor
MEMO_NUR_MIT_ZERTIFIKAT = os.environ.get("MEMO_NUR_MIT_ZERTIFIKAT", "0") == "1"
MIN_VERKAEUFER_SCORE = _f("MIN_VERKAEUFER_SCORE", 0)

# Mail-Treffer auch melden, wenn knapp drüber (z. B. 1.10 = bis 10 % über Schwelle),
# weil das Gebot in der Mail oft noch niedrig ist und die Auktion noch läuft
MAIL_TOLERANZ = _f("MAIL_TOLERANZ", 1.00)

# eBay (offizielle Browse API, developer.ebay.com). Production-Keyset: App ID + Cert ID
EBAY_CLIENT_ID = os.environ.get("EBAY_CLIENT_ID", "")
EBAY_CLIENT_SECRET = os.environ.get("EBAY_CLIENT_SECRET", "")
EBAY_MARKTPLATZ = os.environ.get("EBAY_MARKTPLATZ", "EBAY_DE")
EBAY_PLZ = os.environ.get("EBAY_PLZ", "")                # deine PLZ, damit eBay den Versand nach Hause rechnet
EBAY_SUCHEN = [s.strip() for s in os.environ.get(
    "EBAY_SUCHEN",
    "gold 585;gold 750;gold 333;goldkette;goldring;goldarmband;altgold;"
    "goldbarren;goldmünze;diamant gia;brillant igi").split(";") if s.strip()]
EBAY_FENSTER_MIN = int(_f("EBAY_FENSTER_MIN", 75))       # Auktionen, die in so vielen Minuten enden
EBAY_MAX_PREIS = _f("EBAY_MAX_PREIS", 3000)              # teurere Auktionen ignorieren
EBAY_VERSAND_STANDARD = _f("EBAY_VERSAND_STANDARD", 7)   # wenn eBay keinen Versandpreis nennt
EBAY_DETAILS_PRO_LAUF = int(_f("EBAY_DETAILS_PRO_LAUF", 25))  # Detailabrufe (Gewicht) pro Lauf
EBAY_MIN_ABSTAND = _f("EBAY_MIN_ABSTAND", 15)            # Max-Gebot muss so viel € über dem Gebot liegen
EBAY_MAX_FAKTOR = _f("EBAY_MAX_FAKTOR", 6)          # Händlerwert > Faktor × Gesamtpreis = Lesefehler, nicht melden
