# Catawiki-Schnäppchen-Bot

Sucht auf Catawiki nach Edelmetallen und Sport-Memorabilia und meldet per Telegram,
wenn ein Los kurz vor Ende voraussichtlich günstig zu haben ist.

## Wie er entscheidet
- **Edelmetalle:** Feingewicht aus dem Titel (oz, g, kg, 999/925/585, 18 kt, bekannte Münzen
  wie Krugerrand, Vreneli, 20 Mark) × Spotpreis (gold-api.com, in € umgerechnet).
  Meldung, wenn Gesamtpreis ≤ Schmelzwert × SCHWELLE_GOLD/SILBER.
  Vergoldet, versilbert, plated, Replik usw. werden ausgeschlossen.
- **Memorabilia:** Meldung, wenn Gesamtpreis ≤ untere Catawiki-Schätzung × SCHWELLE_MEMO (0,6).
  Zertifikat (Beckett, PSA, JSA, Icons, COA, Fotobeweis) wird angezeigt, optional Pflicht.
- **Gesamtpreis** = Gebot × 1,09 + 3 € + Versand (Standard 15 €, falls unbekannt),
  bei Verkäufern außerhalb der EU + 19 % Einfuhr (nicht bei Gold).
- Meldungen nur im Fenster 3 h und nochmal 30 min vor Ende. Nachts (23 bis 7 Uhr) lautlos.
- Knöpfe: Öffnen, Merken (Erinnerung 30 min vor Ende, auch ohne Schnäppchen), Ignorieren.

## Einrichten auf dem Pi
```bash
cd ~ && git clone https://github.com/danieldiezel/catabot.git && cd catabot
./einrichten.sh
nano .env            # TELEGRAM_TOKEN (eigener Bot über @BotFather) und TELEGRAM_CHAT_ID
venv/bin/python main.py diagnose krugerrand
```

## Befehle
| Befehl | Zweck |
|---|---|
| `main.py suche` | Neue Lose auf die Beobachtungsliste (Timer: stündlich 6 bis 23 Uhr) |
| `main.py pruefen` | Lose kurz vor Ende neu laden und melden (Timer: alle 10 min) |
| `main.py diagnose <Begriff, Los-ID oder URL>` | Zeigt, was der Bot aus der Seite liest |
| `main.py titel "1 oz Krugerrand 2023"` | Testet die Metall-Erkennung mit Schmelzwert |
| `main.py spot` | Spotpreise in €/g |
| `main.py liste` | Was in den nächsten 24 h endet |
| `python test_offline.py` | Tests ohne Netz |

## Wichtig
Catawiki hat keine offizielle API. Der Bot liest die öffentlichen Seiten (`__NEXT_DATA__`)
und die interne Bieten-Schnittstelle, mit Pausen zwischen den Abrufen. Ändert Catawiki den
Seitenaufbau oder blockt den Pi (403/429), kommt eine Telegram-Warnung bzw. telegram-alarm.
Dann `diagnose` laufen lassen und die Feldnamen in `catawiki.py` (los_normalisieren) anpassen.
