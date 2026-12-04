"""Catawiki-Mails (gespeicherte Suchen, Empfehlungen, Favoriten) per IMAP lesen.

Die Mails werden nur gelesen (BODY.PEEK), nicht als gelesen markiert oder verschoben.
"""
import email
import imaplib
import re
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from html.parser import HTMLParser

import config
import seite
from catawiki import geld, los_ids, los_url

SCHAETZUNG = re.compile(
    r"sch[äa]tz\w*|estimat\w*", re.I)
EURO = re.compile(r"€\s*(\d[\d.,]*)|(\d[\d.,]*)\s*€")


class _Leser(HTMLParser):
    """Wandelt HTML in Text um und setzt Marker [[LOS id]] an jeden Los-Link."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.teile = []
        self.titel = {}       # id -> Kandidaten für den Titel
        self._link = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            ids = los_ids(a.get("href") or "")
            self._link = ids[0] if ids else None
            if self._link:
                self.teile.append(f" [[LOS {self._link}]] ")
        elif tag == "img" and self._link and a.get("alt"):
            self.titel.setdefault(self._link, []).append(a["alt"].strip())
        elif tag in ("br", "p", "div", "tr", "td", "li"):
            self.teile.append("\n")

    def handle_endtag(self, tag):
        if tag == "a":
            self._link = None

    def handle_data(self, data):
        if self._link and data.strip():
            self.titel.setdefault(self._link, []).append(data.strip())
        self.teile.append(data)


def _beste_titel(kandidaten):
    unbrauchbar = re.compile(r"^(bieten|jetzt bieten|ansehen|mehr|bid now|view|details|"
                             r"zum objekt|zum los|los ansehen)$", re.I)
    gut = [k for k in kandidaten if len(k) > 6 and not unbrauchbar.match(k) and not EURO.fullmatch(k)]
    return max(gut, key=len) if gut else None


def lose_aus_html(html: str) -> list:
    leser = _Leser()
    leser.feed(html)
    text = "".join(leser.teile)
    stuecke = re.split(r"\[\[LOS (\d+)\]\]", text)
    # stuecke: [vorher, id1, text1, id2, text2, ...]
    segmente = {}
    for i in range(1, len(stuecke) - 1, 2):
        lid = int(stuecke[i])
        segmente[lid] = segmente.get(lid, "") + " " + stuecke[i + 1]
    lose = []
    for lid, seg in segmente.items():
        seg = re.sub(r"\s+", " ", seg)
        tief = hoch = gebot = None
        seg_ohne = seg
        m = SCHAETZUNG.search(seg)
        if m:
            ende = m.end()
            treffer = []
            for b in EURO.finditer(seg, m.end()):
                if b.start() - ende > 25 or len(treffer) == 2:
                    break
                treffer.append(geld(b.group(1) or b.group(2)))
                ende = b.end()
            if treffer:
                tief = treffer[0]
                hoch = treffer[1] if len(treffer) > 1 else None
            seg_ohne = seg[:m.start()] + " " + seg[ende:]
        m = EURO.search(seg_ohne)
        if m:
            gebot = geld(m.group(1) or m.group(2))
        titel = _beste_titel(leser.titel.get(lid, []))
        if not titel:
            continue
        lose.append({"id": lid, "titel": titel, "url": los_url(lid), "gebot": gebot,
                     "schaetzung_tief": tief, "schaetzung_hoch": hoch, "versand": None,
                     "land": None, "beschreibung": "", "ende": ende_aus_text(seg)})
    return lose


MONATE = {"jan": 1, "feb": 2, "mär": 3, "mar": 3, "apr": 4, "mai": 5, "may": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "okt": 10, "oct": 10, "nov": 11, "dez": 12, "dec": 12}


def ende_aus_text(text, jetzt=None):
    """Ende aus Mailtext, falls Catawiki es mitschickt (sonst None).
    Erkennt 'Endet in 2 Std 5 Min', 'endet heute/morgen 19:22', 'endet am 7. Dez. 19:22'."""
    jetzt = jetzt or datetime.now(seite.BERLIN)
    m = re.search(r"(?:endet|schließt|ends?|closes?)\s+in\s+((?:\d+\s*(?:tagen?|tage?|t|std\.?|stunden?|h|"
                  r"min\.?|minuten?|m|days?|hours?|minutes?)\s*)+)", text, re.I)
    if m:
        t = m.group(1).lower()
        teile = re.findall(r"(\d+)\s*([a-zä]+)", t)
        d = timedelta()
        for zahl, einheit in teile:
            z = int(zahl)
            if einheit.startswith(("tag", "day")) or einheit == "t":
                d += timedelta(days=z)
            elif einheit.startswith(("std", "stu", "hour")) or einheit == "h":
                d += timedelta(hours=z)
            elif einheit.startswith("m"):
                d += timedelta(minutes=z)
        if d:
            return jetzt + d
    m = re.search(r"(?:endet|schließt|ends?)\s*:?\s*(heute|morgen|today|tomorrow)?\s*(?:um\s*)?(\d{1,2}):(\d{2})",
                  text, re.I)
    if m and m.group(1):
        tag = jetzt.date() + timedelta(days=1 if m.group(1).lower() in ("morgen", "tomorrow") else 0)
        return datetime(tag.year, tag.month, tag.day, int(m.group(2)), int(m.group(3)), tzinfo=seite.BERLIN)
    m = re.search(r"(?:endet|schließt|ends?)\s*(?:am|on)?\s*(?:\w+\.?,?\s*)?(\d{1,2})\.?\s*([a-zä]{3})\w*\.?\s*"
                  r"(?:\d{4}\s*)?(?:um\s*|,\s*)?(\d{1,2}):(\d{2})", text, re.I)
    if m and m.group(2).lower() in MONATE:
        monat = MONATE[m.group(2).lower()]
        jahr = jetzt.year + (1 if monat < jetzt.month else 0)
        return datetime(jahr, monat, int(m.group(1)), int(m.group(3)), int(m.group(4)), tzinfo=seite.BERLIN)
    return None


def _html_teil(msg) -> str:
    for teil in msg.walk():
        if teil.get_content_type() == "text/html":
            roh = teil.get_payload(decode=True) or b""
            return roh.decode(teil.get_content_charset() or "utf-8", errors="replace")
    return ""


def neue_mails(db, tage=None):
    """Liefert (message_id, betreff, html) für noch nicht verarbeitete Catawiki-Mails."""
    if not config.IMAP_HOST:
        raise RuntimeError("IMAP_HOST fehlt in .env")
    seit = (datetime.now() - timedelta(days=tage or config.MAIL_TAGE)).strftime("%d-%b-%Y")
    imap = imaplib.IMAP4_SSL(config.IMAP_HOST, config.IMAP_PORT)
    try:
        imap.login(config.IMAP_USER, config.IMAP_PASS)
        imap.select(config.IMAP_ORDNER, readonly=True)
        _, daten = imap.search(None, f'(SINCE {seit} TEXT "catawiki")')
        for nr in (daten[0] or b"").split():
            _, roh = imap.fetch(nr, "(BODY.PEEK[])")
            msg = email.message_from_bytes(roh[0][1])
            mid = msg.get("Message-ID") or f"{config.IMAP_USER}:{nr.decode()}"
            if db.mail_bekannt(mid):
                continue
            betreff = str(make_header(decode_header(msg.get("Subject", ""))))
            yield mid, betreff, _html_teil(msg)
    finally:
        try:
            imap.logout()
        except Exception:
            pass
