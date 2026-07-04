#!/bin/bash
# install-autostart.sh — instala os serviços como LaunchAgents do macOS, pra
# iniciarem sozinhos no login e reerguerem se caírem (KeepAlive).
#
# Uso:
#   bash deploy/install-autostart.sh            # server + bridge + homekit + homebridge
#   INCLUDE_NGROK=1 bash deploy/install-autostart.sh   # + túnel ngrok (widget externo)
#   bash deploy/install-autostart.sh uninstall  # remove tudo
#
# Os plists são GERADOS aqui com os caminhos desta máquina — nada hardcoded.

set -e
REPO="$(cd "$(dirname "$0")/.." && pwd)"
LA="$HOME/Library/LaunchAgents"
LOGS="$HOME/Library/Logs"
LABELS=(midea-server midea-bridge midea-homekit midea-homebridge midea-ngrok)

# binários (ajuste se seu Homebrew não estiver em /opt/homebrew)
NODE="$(command -v node || echo /opt/homebrew/bin/node)"
PY3="$(command -v python3 || echo /usr/bin/python3)"
NGROK="$(command -v ngrok || echo /opt/homebrew/bin/ngrok)"
# Homebridge exige Node 22/24; usamos node@22 se existir.
NODE22="/opt/homebrew/opt/node@22/bin/node"; [ -x "$NODE22" ] || NODE22="$NODE"
HB_JS="$(command -v homebridge >/dev/null 2>&1 && readlink -f "$(command -v homebridge)" || echo /opt/homebrew/lib/node_modules/homebridge/bin/homebridge.js)"
NGROK_DOMAIN="${NGROK_DOMAIN:-}"   # ex.: export NGROK_DOMAIN=seu-dominio.ngrok-free.app

stop_all() {
  pkill -f "$REPO/server.js" 2>/dev/null || true
  pkill -f "$REPO/alexa_bridge.py" 2>/dev/null || true
  pkill -f "$REPO/homekit-server.js" 2>/dev/null || true
  pkill -f "homebridge.js" 2>/dev/null || true
  pkill -f "bin/ngrok http" 2>/dev/null || true
}

if [ "$1" = "uninstall" ]; then
  for l in "${LABELS[@]}"; do
    launchctl unload "$LA/com.local.$l.plist" 2>/dev/null || true
    rm -f "$LA/com.local.$l.plist"
    echo "removido: $l"
  done
  stop_all
  echo "OK — auto-start desinstalado."
  exit 0
fi

mkdir -p "$LA" "$LOGS"

# write_plist LABEL "PROGRAM ARG ARG ..."  [PATH_ENV]
write_plist() {
  local label="$1"; shift
  local pathenv="$1"; shift
  local plist="$LA/com.local.$label.plist"
  {
    echo '<?xml version="1.0" encoding="UTF-8"?>'
    echo '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">'
    echo '<plist version="1.0"><dict>'
    echo "  <key>Label</key><string>com.local.$label</string>"
    echo '  <key>ProgramArguments</key><array>'
    for a in "$@"; do echo "    <string>$a</string>"; done
    echo '  </array>'
    echo "  <key>WorkingDirectory</key><string>$REPO</string>"
    [ -n "$pathenv" ] && echo "  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$pathenv</string></dict>"
    echo '  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/>'
    echo "  <key>StandardOutPath</key><string>$LOGS/$label.log</string>"
    echo "  <key>StandardErrorPath</key><string>$LOGS/$label.log</string>"
    echo '</dict></plist>'
  } > "$plist"
  launchctl unload "$plist" 2>/dev/null || true
  launchctl load "$plist"
  echo "carregado: $label"
}

stop_all; sleep 1

write_plist midea-server     "" "$NODE" "$REPO/server.js"
write_plist midea-bridge     "" "$PY3"  "$REPO/alexa_bridge.py"
write_plist midea-homekit    "" "$NODE" "$REPO/homekit-server.js"
write_plist midea-homebridge "/opt/homebrew/opt/node@22/bin:/opt/homebrew/bin:/usr/bin:/bin" "$NODE22" "$HB_JS" "-U" "$HOME/.homebridge"

if [ "${INCLUDE_NGROK:-0}" = "1" ]; then
  if [ -n "$NGROK_DOMAIN" ]; then
    write_plist midea-ngrok "" "$NGROK" "http" "--url=https://$NGROK_DOMAIN" "3000" "--log" "stdout"
  else
    write_plist midea-ngrok "" "$NGROK" "http" "3000" "--log" "stdout"
    echo "⚠  sem NGROK_DOMAIN: a URL será aleatória e muda a cada reinício."
  fi
fi

echo
echo "Status:"; launchctl list | grep -i "com.local.midea" || echo "(aguarde alguns segundos)"
echo "Logs em: $LOGS/midea-*.log"
