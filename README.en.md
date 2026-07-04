# Midea/Carrier VRF → Alexa + HomeKit

> 🇧🇷 O guia completo e detalhado está em português no **[README.md](README.md)**. This is a condensed English version.

Control a **Midea/Carrier VRF central air conditioner** (with a **CCM15 / CCM21-i** gateway) through **Amazon Alexa** and **Apple HomeKit**, using the official **aircontrolbase.com** cloud (the backend of the **M-Control** app).

- **Alexa** → each zone becomes a switch: *"Alexa, turn on the bedroom AC"*.
- **HomeKit** → each zone becomes a full thermostat (temperature + mode) in the Home app / Siri.
- No Alexa skill or developer account needed for the basic (WeMo) path. No extra hub.

> Built for a CCM15 gateway that reports to `aircontrolbase.com`. If your AC uses the **M-Control** app (login at https://www.aircontrolbase.com), it will likely work.

> 🤖 **Prefer not to do it by hand?** There's a ready-made prompt in **[PROMPT.md](PROMPT.md)** — paste it into an AI assistant (Claude Code, Cursor, etc.) with this repo open and it will walk you through the setup, adapting to your hardware.

## How it works

```
Amazon Echo ──► alexa_bridge.py (emulates Belkin WeMo plugs) ─┐
                                                              ├─► server.js ──HTTPS──► aircontrolbase.com ──► VRF central (CCM15)
Apple Home  ──► Homebridge ──► homekit-server.js (thermostats)─┘   (:3000, REST middleware)
```

- **`server.js`** — the middleware. Logs into the cloud, reads zone state, sends commands. Exposes a simple local REST API (`/api/status`, `/api/control/:id`, `/api/health`).
- **`alexa_bridge.py`** — emulates one Belkin **WeMo** smart plug per zone. Alexa discovers WeMo locally (no skill). On/off only.
- **`homekit-server.js`** — REST adapter for the **homebridge-web-thermostat** plugin, exposing each zone as a HomeKit thermostat (temperature + mode).
- **`cli.js`** — terminal control (handy for testing).

The `aircontrolbase.com` cloud is **stateless** (no token/cookie): everything keyed by `userId`, `application/x-www-form-urlencoded` bodies. Full write-up: [docs/engenharia-reversa.md](docs/engenharia-reversa.md) (Portuguese).

## Prerequisites

- A **Mac** (or Linux/Raspberry Pi — the auto-start scripts here target macOS) on the **same Wi-Fi** as your Echo(s).
- **Node.js** 18+. For HomeKit, Homebridge needs **Node 22 or 24**.
- **Python 3** (bridge uses only the standard library).
- An **M-Control** / `aircontrolbase.com` account with your zones configured.

## Quick start

```bash
git clone <this-repo>.git && cd <repo>
npm install
cp .env.example .env      # fill in your M-Control email + password
npm start                 # starts the middleware on :3000
node cli.js status        # should list your zones
```

## The three integrations

| Integration | What it gives | Guide |
|---|---|---|
| **Alexa (WeMo, local)** | on/off switches, zero Amazon config | [README.md → Alexa](README.md#passo-a-passo--alexa) |
| **Alexa (Smart Home Skill, AWS)** | full thermostat, works remotely | [docs/alexa-skill-aws.md](docs/alexa-skill-aws.md) |
| **HomeKit** | full thermostat (temp + mode) via Homebridge | [README.md → HomeKit](README.md#passo-a-passo--homekit) |

- **WeMo Alexa:** run `alexa_bridge.py`, make sure Echo + host share the LAN (no AP isolation; allow SSDP 1900/UDP and 11901+/TCP), then say *"Alexa, discover devices"*.
- **HomeKit:** `brew install node@22`, `npm i -g homebridge homebridge-web-thermostat`, run `homekit-server.js`, generate `~/.homebridge/config.json` with `deploy/gerar-config-homekit.sh`, then pair in the Home app with the printed PIN.
- **AWS skill:** the Lambda ([aws/lambda_function.py](aws/lambda_function.py)) implements Alexa Smart Home directives and calls your `server.js` through a public URL (ngrok static domain). Recreation steps in [docs/alexa-skill-aws.md](docs/alexa-skill-aws.md).

## Auto-start (macOS)

```bash
bash deploy/install-autostart.sh     # server + bridge + homekit + homebridge as LaunchAgents
```

> Don't run from an OneDrive/iCloud Drive folder — macOS `launchd` can't read those (`Operation not permitted`). Use a local path.

## Notes

Personal project, not affiliated with Midea, Carrier, or the owners of `aircontrolbase.com`. It uses the same API the official app uses, with **your** credentials. Use at your own risk. MIT licensed.
