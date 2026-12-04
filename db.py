"""SQLite: Beobachtungsliste, Meldungen, Spot-Cache."""
import sqlite3
from datetime import datetime, timezone

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS lose (
    id INTEGER PRIMARY KEY,
    kategorie TEXT,
    suchbegriff TEXT,
    titel TEXT,
    beschreibung TEXT,
    url TEXT,
    gebot REAL,
    schaetzung_tief REAL,
    schaetzung_hoch REAL,
    ende TEXT,
    reserve_erreicht INTEGER,
    hat_reserve INTEGER,
    land TEXT,
    score REAL,
    versand REAL,
    status TEXT DEFAULT 'beobachten',   -- beobachten | ignoriert | gemerkt
    stufe INTEGER DEFAULT 0,            -- 0 nichts, 1 Meldung <=3 h, 2 Meldung <=30 min
    gemeldet_gebot REAL,
    zuerst TEXT,
    zuletzt TEXT
);
CREATE TABLE IF NOT EXISTS spot (metall TEXT PRIMARY KEY, eur_g REAL, zeit REAL);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS mails (mid TEXT PRIMARY KEY, betreff TEXT, lose INTEGER, zeit TEXT);
"""

FELDER = ("titel", "beschreibung", "url", "gebot", "schaetzung_tief", "schaetzung_hoch",
          "ende", "reserve_erreicht", "hat_reserve", "land", "score", "versand",
          "details", "mindestpreis", "hoechstbieter", "verkaeufer", "bild", "auf_dashboard",
          "quelle")

# Spalten, die nach der ersten Version dazukamen (werden bei alten DBs ergänzt)
NEUE_SPALTEN = {"details": "TEXT", "mindestpreis": "TEXT", "hoechstbieter": "INTEGER",
                "verkaeufer": "TEXT", "bild": "TEXT", "auf_dashboard": "INTEGER DEFAULT 0",
                "wert_tief": "REAL", "wert_hoch": "REAL", "notiz": "TEXT", "text_zeit": "TEXT",
                "erinnert": "INTEGER DEFAULT 0", "quelle": "TEXT"}


def _jetzt():
    return datetime.now(timezone.utc).isoformat()


class DB:
    def __init__(self, pfad=None):
        self.con = sqlite3.connect(pfad or config.DB_PFAD)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)
        vorhanden = {z["name"] for z in self.con.execute("PRAGMA table_info(lose)")}
        for spalte, typ in NEUE_SPALTEN.items():
            if spalte not in vorhanden:
                self.con.execute(f"ALTER TABLE lose ADD COLUMN {spalte} {typ}")
        self.con.commit()

    def los_speichern(self, los: dict, kategorie=None, suchbegriff=None):
        werte = {k: los.get(k) for k in FELDER}
        if werte["ende"] is not None and not isinstance(werte["ende"], str):
            e = werte["ende"]
            werte["ende"] = (e.astimezone(timezone.utc) if e.tzinfo else e).isoformat()
        alt = self.con.execute("SELECT id FROM lose WHERE id=?", (los["id"],)).fetchone()
        if alt:
            # nur vorhandene Werte überschreiben
            setz = {k: v for k, v in werte.items() if v is not None}
            setz["zuletzt"] = _jetzt()
            sql = ", ".join(f"{k}=?" for k in setz)
            self.con.execute(f"UPDATE lose SET {sql} WHERE id=?", (*setz.values(), los["id"]))
        else:
            werte.update(id=los["id"], kategorie=kategorie, suchbegriff=suchbegriff,
                         zuerst=_jetzt(), zuletzt=_jetzt())
            spalten = ", ".join(werte)
            self.con.execute(f"INSERT INTO lose ({spalten}) VALUES ({', '.join('?' * len(werte))})",
                             tuple(werte.values()))
        self.con.commit()

    def los(self, lid):
        return self.con.execute("SELECT * FROM lose WHERE id=?", (lid,)).fetchone()

    def bald_endend(self, minuten: int):
        """Nicht ignorierte Lose, die in den nächsten <minuten> enden."""
        zeilen = self.con.execute(
            "SELECT * FROM lose WHERE status!='ignoriert' AND ende IS NOT NULL").fetchall()
        jetzt = datetime.now(timezone.utc)
        ergebnis = []
        for z in zeilen:
            rest = (datetime.fromisoformat(z["ende"]) - jetzt).total_seconds() / 60
            if 0 < rest <= minuten:
                ergebnis.append(z)
        return sorted(ergebnis, key=lambda z: z["ende"])

    def setze(self, lid, **werte):
        sql = ", ".join(f"{k}=?" for k in werte)
        self.con.execute(f"UPDATE lose SET {sql} WHERE id=?", (*werte.values(), lid))
        self.con.commit()

    def dashboard(self):
        return self.con.execute("SELECT * FROM lose WHERE auf_dashboard=1").fetchall()

    def aufraeumen(self, tage=14):
        self.con.execute(
            "DELETE FROM lose WHERE ende IS NOT NULL AND ende < datetime('now', ?) "
            "AND COALESCE(auf_dashboard, 0)=0", (f"-{tage} days",))
        self.con.commit()

    def mail_bekannt(self, mid):
        return self.con.execute("SELECT 1 FROM mails WHERE mid=?", (mid,)).fetchone() is not None

    def mail_merken(self, mid, betreff, anzahl):
        self.con.execute("INSERT OR REPLACE INTO mails VALUES (?,?,?,?)",
                         (mid, betreff, anzahl, _jetzt()))
        self.con.commit()

    def spot_lesen(self, metall):
        z = self.con.execute("SELECT eur_g, zeit FROM spot WHERE metall=?", (metall,)).fetchone()
        return (z["eur_g"], z["zeit"]) if z else None

    def spot_schreiben(self, metall, eur_g, zeit):
        self.con.execute("INSERT OR REPLACE INTO spot VALUES (?,?,?)", (metall, eur_g, zeit))
        self.con.commit()

    def meta(self, k, standard=None):
        z = self.con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return z["v"] if z else standard

    def meta_setzen(self, k, v):
        self.con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, str(v)))
        self.con.commit()
