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

## Bewertung
- **Edelmetalle:** Feingewicht aus dem Titel (oz, g, kg, 999/925/585, Karat, Krugerrand, Vreneli,
  20 Mark …) × Spotpreis (gold-api.com, in €). Treffer, wenn Gesamtpreis ≤ Schmelzwert × SCHWELLE.
  Vergoldet, versilbert, plated, Replik usw. werden ausgeschlossen.
- **Memorabilia:** Treffer, wenn Gesamtpreis ≤ untere Catawiki-Schätzung × 0,6.
- **Gesamtpreis** = Gebot × 1,09 + 3 € + Versand (15 €, wenn unbekannt), außerhalb der EU + 19 %
  (nicht bei Gold). **Max-Gebot** = höchstes Gebot, bei dem der Gesamtpreis die Grenze nicht überschreitet.

## Einrichten auf dem Pi
```bash
cd ~ && git clone https://github.com/danieldiezel/catabot.git && cd catabot
./einrichten.sh
nano .env                      # TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, IMAP_*
sudo systemctl restart catabot-telegram
venv/bin/python main.py mail-diagnose 7
```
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
