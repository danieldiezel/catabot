# Catabot: Catawiki-Schnäppchen-Rechner

Bewertet Catawiki-Lose (Edelmetalle und Sport-Memorabilia) und meldet per Telegram,
ob sich ein Gebot lohnt, inklusive **Max-Gebot**.

Catawiki blockt automatische Abrufe der Website. Der Bot ruft Catawiki deshalb **nicht** selbst ab,
sondern nutzt nur, was ohnehin bei dir ankommt:

1. **Telegram-Bot** (`bot.py`, Dienst `catabot-telegram`): Link aus der Catawiki-App teilen oder
   Titel schicken, z. B. `1 oz Krugerrand 2023 Gebot 2900`. Antwort mit Schmelzwert bzw.
   Schätzung, Gesamtpreis und Max-Gebot. Eine einzelne Zahl = neues Gebot für das letzte Los.
2. **Mail-Auswertung** (`main.py mail`, Timer alle 15 min): liest per IMAP die Mails, die Catawiki
   dir schickt (gespeicherte Suchen, Empfehlungen, Favoriten), erkennt die Lose und meldet Treffer.
   Die Mails werden nur gelesen, nicht verändert.

## Automatische Suche + Erinnerung vor Ende

Catawiki blockt Abrufe vom Pi, deshalb sucht Catawiki selbst für dich:
1. Auf Catawiki **Suchen speichern** und dafür **E-Mail-Benachrichtigungen** einschalten, z. B.
   „Diamant IGI“, „Diamant GIA“, „Goldbarren“, „Gold Gramm“, „585 Gold Ring“.
2. `main.py mail` (Timer alle 15 min) liest diese Mails, bewertet jedes Los mit `wert.py`
   (Diamanten, Goldschmuck, Barren, Sammlerstücke) und meldet per Telegram alles, dessen
   Gebot unter dem **Max-Gebot** liegt. Treffer landen automatisch im Dashboard.
3. `main.py erinnern` (Timer alle 5 min) schickt für jedes Dashboard-Los mit bekanntem Ende
   **einmal ca. 60 min vor Schluss** eine Telegram-Nachricht mit Wert und Max-Gebot
   (`ERINNERUNG_MIN` in `.env`). Ende bekannt = aus dem eingefügten Seitentext oder aus der Mail.

Grenzen: Gebot, Versand und Land stehen nicht in jeder Mail. Ohne Versand rechnet der Bot mit
15 € aus der EU und warnt, das vor dem Bieten zu prüfen. Am besten gleich das Max-Gebot setzen,
dann muss man zum Ende nicht online sein.

## Dashboard (`web.py`, Dienst `catabot-web`, Port 5130)

Alle Lose, die dich interessieren, auf einer Seite: nach Ende sortiert, mit Countdown, Bild,
aktuellem Gebot, Gesamtpreis, **Wiederverkaufswert** (Händler / privat), Max-Gebot und Ampel.

So fügst du ein Los hinzu:
1. Losseite in Catawiki öffnen (Browser oder App) → **Alles auswählen → Kopieren**
2. Im Dashboard **+ LOS** → Text einfügen → optional Screenshot/Foto als Bild → Speichern
3. Neues Gebot: in der Karte eintragen oder **TEXT NEU** (Seite neu kopieren)

Gebot und Ende kommen aus dem eingefügten Text, nicht live, weil Catawiki Abrufe vom Pi blockt.
Aus dem Text liest `seite.py` Los-Nr., Titel, Gebot, Ende, Mindestpreis, Höchstbieter, Versand,
Land und die Details (Gewicht, Feingehalt, Karat, Farbe, Reinheit, Labor …).

**Wert** (`wert.py`, Faustregeln):
- Barren/Münzen/Nuggets: Feingewicht × Spot, Händler zahlen unter 1 g nur ca. 75 %
- Goldschmuck: (Gewicht − Steine) × Feingehalt × Spot × 0,85, Besatzdiamanten 40–150 €/ct,
  privat × 1,5
- Lose Diamanten: Tabelle nach Größe × Farbe × Reinheit × Schliff × Form × Labor (GIA > HRD > IGI >
  kleine Labore), Laborsteine praktisch 0
- Sonst: 40–70 % der unteren Catawiki-Schätzung (als „grob“ markiert)
- Passt nicht? In der Karte **WERT** antippen und von Hand eintragen.

**Max-Gebot** = höchstes Gebot, bei dem der Gesamtpreis den Händlerwert nicht übersteigt
(also ohne Verlust wieder verkaufbar). Ampel: grün = lohnt, gelb = nur zum Behalten, rot = zu teuer.

## Bewertung
- **Edelmetalle:** Feingewicht aus dem Titel (oz, g, kg, 999/925/585, Karat, Krugerrand, Vreneli,
  20 Mark …) × Spotpreis (gold-api.com, in €). Treffer, wenn Gesamtpreis ≤ Schmelzwert × SCHWELLE.
  Vergoldet, versilbert, plated, Replik usw. werden ausgeschlossen.
- **Memorabilia:** Treffer, wenn Gesamtpreis ≤ untere Catawiki-Schätzung × 0,6.
- **Gesamtpreis** = Gebot × 1,09 + 3 € + Versand (15 €, wenn unbekannt), außerhalb der EU + 19 %
  Einfuhrumsatzsteuer + 12 € Auslagepauschale (nicht bei Anlagegold). **Max-Gebot** = höchstes Gebot, bei dem der Gesamtpreis die Grenze nicht überschreitet.

## Einrichten auf dem Pi
```bash
cd ~ && git clone https://github.com/danieldiezel/catabot.git && cd catabot
./einrichten.sh
nano .env                      # TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, IMAP_*
sudo systemctl restart catabot-telegram
venv/bin/python main.py mail-diagnose 7
```
Dashboard danach unter `http://<pi-ip>:5130`. In `~/IPreader/pi-ports.conf` eintragen:
`5130  catabot-web  CATABOT_PORT  Catabot-Dashboard`, dann `sudo pi-ports apply --restart`.
Im PI Dashboard (`apps.json`): `{"id": "catabot_web", "name": "Catabot Dashboard",
"service": "catabot-web.service", "repo_path": "/home/daniel/catabot", "url": "http://{host}:5130"}`.
Mit Passwort: `WEB_USER` und `WEB_PASS` in `.env`.
Auf Catawiki: Suchen speichern und Benachrichtigungen per Mail einschalten.

## Befehle
| Befehl | Zweck |
|---|---|
| Telegram `/hilfe`, `/spot`, `/gemerkt` | Hilfe, Spotpreise, gemerkte Lose |
| `main.py mail` | Mails auswerten (Timer) |
| `main.py mail-diagnose 7` | zeigt, welche Lose in den Mails der letzten 7 Tage erkannt werden |
| `main.py titel "1 oz Krugerrand"` | Schmelzwert + Max-Gebot für einen Titel |
| `main.py spot` | Spotpreise |
| `python test_offline.py` | Tests ohne Netz |

## eBay-Schnäppchen (automatisch)

Anders als Catawiki erlaubt eBay die Suche über die offizielle Browse API. Der Timer
`catabot-ebay` läuft alle 10 Minuten, holt Auktionen, die in den nächsten 75 Minuten enden,
schätzt den Wiederverkaufswert (Gold nach Gewicht und Feingehalt, Diamanten nach Farbe,
Reinheit, Karat und Labor) und meldet per Telegram, wenn das Gebot mindestens 15 € unter dem
Max-Gebot liegt. Treffer landen auch im Dashboard. Bieten musst du selbst.

Einrichten:
1. developer.ebay.com > Application Keys > **Production**-Keyset anlegen.
2. Bei „Marketplace Account Deletion“ die Ausnahme wählen („I do not persist eBay user data“),
   der Bot speichert keine Nutzerdaten.
3. In `.env`: `EBAY_CLIENT_ID` (App ID), `EBAY_CLIENT_SECRET` (Cert ID), `EBAY_PLZ`.
4. `./einrichten.sh`, danach testen: `venv/bin/python main.py ebay-diagnose 585 gold gramm`

Gemeldet wird nie: vergoldet, Modeschmuck, Edelstahl, Moissanit, Zirkonia, Laborsteine,
Artikel ohne Gewicht oder ohne Diamant-Angaben. eBay.de verlangt von Käufern keine Gebühr,
gerechnet wird mit Gebot + Versand (außerhalb der EU zusätzlich 19 % Einfuhr + Pauschale).
