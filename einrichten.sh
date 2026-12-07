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
  echo "   .env angelegt. Bitte TELEGRAM_TOKEN, TELEGRAM_CHAT_ID und IMAP_* eintragen."
fi

echo "== alte Website-Abruf-Timer entfernen (Catawiki blockt automatische Abrufe)"
for alt in catawiki-suche catawiki-pruefen; do
  sudo systemctl disable --now "$alt.timer" 2>/dev/null || true
  sudo rm -f "/etc/systemd/system/$alt.timer" "/etc/systemd/system/$alt.service"
  sudo rm -rf "/etc/systemd/system/$alt.service.d"
done

echo "== systemd"
for f in systemd/*.service systemd/*.timer; do
  ziel="/etc/systemd/system/$(basename "$f")"
  sed -e "s#__APP__#$APP#g" -e "s#__USER__#$NUTZER#g" "$f" | sudo tee "$ziel" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable --now catabot-mail.timer
sudo systemctl enable --now catabot-erinnern.timer
sudo systemctl enable --now catabot-ebay.timer
sudo systemctl enable catabot-telegram.service
sudo systemctl enable catabot-web.service
sudo systemctl restart catabot-web.service || echo "   Dashboard startet nicht: journalctl -u catabot-web -n 30"
sudo systemctl reset-failed catabot-telegram.service 2>/dev/null || true
if grep -q '^TELEGRAM_TOKEN=.\+' .env && grep -q '^TELEGRAM_CHAT_ID=.\+' .env; then
  sudo systemctl restart catabot-telegram.service || echo "   Bot startet nicht: journalctl -u catabot-telegram -n 30"
else
  echo "   Telegram-Token/Chat-ID fehlen in .env, Bot bleibt aus (danach: sudo systemctl restart catabot-telegram)"
fi

if [ -x "$HOME/telegram-alarm/einrichten.sh" ]; then
  echo "   telegram-alarm anbinden"
  sudo "$HOME/telegram-alarm/einrichten.sh" catabot-mail catabot-erinnern catabot-ebay catabot-telegram catabot-web \
    || echo "   telegram-alarm: bitte von Hand prüfen"
fi

echo "== Test"
venv/bin/python main.py spot || echo "   Spotpreis-Abruf fehlgeschlagen (Internet?)"
echo
PORT="$(grep -E '^CATABOT_PORT=' .env | cut -d= -f2)"; PORT="${PORT:-5130}"
echo "Fertig. Dashboard: http://$(hostname -I | awk '{print $1}'):$PORT"
echo "Als Nächstes:"
echo "  nano .env && sudo systemctl restart catabot-telegram   # Token, Chat-ID, IMAP"
echo "  venv/bin/python main.py mail-diagnose 7                # erkennt er die Catawiki-Mails?"
echo "  venv/bin/python main.py ebay-diagnose 585 gold gramm    # eBay-Zugang testen"
echo "  Dem Bot in Telegram /hilfe schicken"
