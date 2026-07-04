#!/bin/bash
# gerar-config-homekit.sh — cria ~/.homebridge/config.json com um termostato
# por zona, lendo as zonas do middleware (server.js precisa estar rodando).
#
# Uso:  bash deploy/gerar-config-homekit.sh
#
# Troque PIN e USERNAME abaixo se quiser (o PIN é o código de pareamento no app Casa).

set -e
PIN="${HOMEKIT_PIN:-031-45-154}"
USERNAME="${HOMEKIT_USERNAME:-0E:AC:DE:A1:B2:C3}"
PORT="${HOMEKIT_PORT:-51826}"
CONFIG="$HOME/.homebridge/config.json"

mkdir -p "$HOME/.homebridge"

python3 - "$CONFIG" "$PIN" "$USERNAME" "$PORT" <<'PY'
import json, sys, urllib.request
config_path, pin, username, port = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])

data = json.load(urllib.request.urlopen("http://localhost:3000/api/status", timeout=8))
devs = data.get("deviceState") or {}
if not devs:
    raise SystemExit("Nenhuma zona em /api/status — o server.js está rodando e logado?")

accessories = []
for did, s in sorted(devs.items(), key=lambda kv: int(kv[0])):
    accessories.append({
        "accessory": "Thermostat",
        "name": (s.get("name") or str(did)).strip(),
        "apiroute": f"http://localhost:3001/homekit/{did}",
        "temperatureDisplayUnits": 0,
        "maxTemp": 30, "minTemp": 16, "minStep": 1,
        "pollInterval": 60, "timeout": 5000,
        "model": "Midea VRF", "manufacturer": "Carrier / Midea",
        "serial": str(did),
    })

config = {
    "bridge": {"name": "Midea VRF", "username": username, "port": port, "pin": pin},
    "accessories": accessories,
    "platforms": [],
}
json.dump(config, open(config_path, "w"), ensure_ascii=False, indent=2)
print(f"OK: {len(accessories)} termostatos -> {config_path}")
print(f"PIN de pareamento: {pin}")
PY
