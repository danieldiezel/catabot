#!/usr/bin/env bash
# Einrichten auf dem Pi (wiederholbar): ./einrichten.sh
set -euo pipefail
APP="$(cd "$(dirname "$0")" && pwd)"
NUTZER="$(id -un)"
cd "$APP"

echo "== Python-Umgebung"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q --upgrade pip
venv/bin/pip install -q -r requirements.txt

echo "== .env"
if [ ! -f .env ]; then
  cp .env.example .env
  echo "   .env angelegt. Bitte TELEGRAM_TOKEN und TELEGRAM_CHAT_ID eintragen (eigener Bot über @BotFather)."
fi

echo "== systemd"
for f in systemd/*.service systemd/*.timer; do
  ziel="/etc/systemd/system/$(basename "$f")"
  sed -e "s#__APP__#$APP#g" -e "s#__USER__#$NUTZER#g" "$f" | sudo tee "$ziel" >/dev/null
done
sudo sed -i '/^OnFailure=/d' /etc/systemd/system/catawiki-*.service
sudo systemctl daemon-reload
if [ -x "$HOME/telegram-alarm/einrichten.sh" ]; then
  echo "   telegram-alarm anbinden"
  sudo "$HOME/telegram-alarm/einrichten.sh" catawiki-suche catawiki-pruefen || echo "   telegram-alarm: bitte von Hand pruefen"
else
  echo "   ~/telegram-alarm nicht gefunden, kein Fehleralarm"
fi
sudo systemctl enable --now catawiki-suche.timer catawiki-pruefen.timer

echo "== Test"
venv/bin/python main.py spot || echo "   Spotpreis-Abruf fehlgeschlagen (Internet?)"
echo
echo "Fertig. Als Nächstes:"
echo "  venv/bin/python main.py diagnose krugerrand   # liest der Bot Catawiki richtig?"
echo "  venv/bin/python main.py suche                 # erste Suche von Hand"
echo "  venv/bin/python main.py liste                 # was endet in den nächsten 24 h"
