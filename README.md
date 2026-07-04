# Midea/Carrier VRF → Alexa + HomeKit

> 🇬🇧 **English version:** [README.en.md](README.en.md)

Controle uma **central de ar condicionado Midea/Carrier VRF** (com gateway **CCM15 / CCM21-i**) pela **Amazon Alexa** e pelo **Apple HomeKit**, usando a nuvem oficial **aircontrolbase.com** (o backend do app **M-Control**).

- **Alexa** → cada zona vira um interruptor: _"Alexa, ligar o ar do quarto"_.
- **HomeKit** → cada zona vira um termostato completo (temperatura + modo) no app Casa / Siri.
- Não precisa de skill da Alexa, conta de desenvolvedor, nem Lambda. Não precisa de hub extra.

> Feito para um gateway CCM15 que reporta para `aircontrolbase.com`. Se o seu ar usa o app **M-Control** (login em https://www.aircontrolbase.com), provavelmente funciona.

> 🤖 **Não quer fazer na mão?** Tem um prompt pronto em **[PROMPT.md](PROMPT.md)** — copie e cole num assistente de IA (Claude Code, Cursor, etc.) com este repositório aberto, e ele te guia na instalação, adaptando ao seu hardware.

---

## Índice

1. [Como funciona](#como-funciona)
2. [Pré-requisitos](#pré-requisitos)
3. [Instalação](#instalação)
4. [Passo a passo — Alexa (WeMo local)](#passo-a-passo--alexa)
   - [Alexa Smart Home Skill na AWS (termostato completo)](docs/alexa-skill-aws.md)
5. [Passo a passo — HomeKit](#passo-a-passo--homekit)
6. [Rodar sozinho no boot (auto-start)](#rodar-sozinho-no-boot-auto-start)
7. [Opcional — expor para fora (ngrok)](#opcional--expor-para-fora-ngrok)
8. [Solução de problemas](#solução-de-problemas)
9. [Como a API foi descoberta](#como-a-api-foi-descoberta-engenharia-reversa)

---

## Como funciona

```
                    ┌──────────────────────────── seu Mac/servidor na LAN ────────────────────────────┐
                    │                                                                                  │
  Amazon Echo  ─────┼─► alexa_bridge.py  ─┐                                                            │
  (voz/app)   SSDP  │   (emula tomadas    │                                                            │
                    │    Belkin WeMo)     ├─► server.js ──HTTPS──► aircontrolbase.com ──► central VRF   │
  Apple Home  ──────┼─► Homebridge ──►    │   (:3000, REST +                (nuvem M-Control)   (CCM15) │
  (app/Siri)  HAP   │   homekit-server.js─┘    login/estado/controle)                                  │
                    │   (:3001, termostatos)                                                           │
                    └──────────────────────────────────────────────────────────────────────────────────┘
```

- **`server.js`** — o "middleware". Faz login na nuvem, lê o estado das zonas e envia comandos. Expõe uma API REST local simples (`/api/status`, `/api/control/:id`, `/api/health`).
- **`alexa_bridge.py`** — emula uma tomada inteligente **Belkin WeMo** por zona. A Alexa descobre WeMo sozinha na rede local (sem skill). Só liga/desliga.
- **`homekit-server.js`** — adaptador REST para o plugin **homebridge-web-thermostat**, que expõe cada zona como termostato no HomeKit (temperatura + modo).
- **`cli.js`** — controle pelo terminal (útil pra testar).

A nuvem `aircontrolbase.com` é **stateless** (sem token/cookie): tudo por `userId`, com corpo `application/x-www-form-urlencoded`. Detalhes em [docs/engenharia-reversa.md](docs/engenharia-reversa.md).

---

## Pré-requisitos

- Um **Mac** (ou Linux/RaspberryPi — os scripts de auto-start aqui são para macOS) **na mesma rede Wi-Fi** que o(s) Echo(s).
- **Node.js** (18+). Para o HomeKit, o Homebridge exige **Node 22 ou 24**.
- **Python 3** (já vem no macOS; o bridge usa só a biblioteca padrão).
- Uma conta no **app M-Control** / `aircontrolbase.com` com suas zonas já configuradas.

---

## Instalação

```bash
git clone https://github.com/gbenassi/midea-vrf-alexa-homekit.git
cd midea-vrf-alexa-homekit
npm install

cp .env.example .env
# edite o .env com seu e-mail e senha do M-Control
```

Suba o middleware e confira que ele loga e lista suas zonas:

```bash
npm start
# em outro terminal:
curl -s http://localhost:3000/api/status | python3 -m json.tool
node cli.js status
```

Se aparecerem suas zonas com `power`, `mode`, `setTemp`, `factTemp` — está funcionando.

---

## Passo a passo — Alexa

> **Existem dois caminhos para a Alexa:**
> - **WeMo local** (esta seção) — simples, sem nada na Amazon; a Alexa acha os aparelhos na rede. Só **liga/desliga**.
> - **Smart Home Skill na AWS** — termostato completo (on/off + temperatura + modo), funciona de qualquer lugar. Requer AWS Lambda + skill. Guia completo em **[docs/alexa-skill-aws.md](docs/alexa-skill-aws.md)**.
>
> Os dois podem coexistir. Comece pelo WeMo (abaixo) se quiser o mais rápido.

A mágica do WeMo: o `alexa_bridge.py` finge ser várias **tomadas Belkin WeMo**. A Alexa tem suporte nativo a WeMo, então ela descobre os aparelhos **sozinha na rede local** — sem skill, sem conta de desenvolvedor, sem nuvem.

### 1. Rode o bridge

Com o `server.js` já rodando:

```bash
npm run bridge
# você verá "[WeMo] 'Sala' porta 11901", etc., e o SSDP escutando na 1900
```

Ele cria uma "tomada" por zona (portas 11901+) e anuncia via SSDP (porta 1900).

### 2. Deixe o Echo e o Mac na mesma rede

Requisito do WeMo: descoberta é por **multicast SSDP** na LAN. Então:

- Echo e Mac na **mesma rede/sub-rede** (nada de rede "de convidados" separada).
- No roteador, **não** ative _AP/Client Isolation_ (isolamento entre dispositivos).
- Redes _mesh_ com bandas separadas (2.4 e 5 GHz com SSIDs diferentes) às vezes atrapalham o multicast — se não achar, ponha os dois na mesma banda.
- Libere no firewall do Mac as portas **1900/UDP** e **11901–11914/TCP** (System Settings → Network → Firewall → deixe o `node`/`python` aceitar conexões, ou desligue o firewall no teste).

### 3. Descubra os dispositivos

No app **Alexa**: **Dispositivos** → **+** → **Adicionar dispositivo** → role até **"Outro"** (ou **"Plugue"/Wemo**) → **Descobrir dispositivos**.
Ou simplesmente diga: **"Alexa, descobrir dispositivos"**.

Após ~45s, cada zona aparece como um **plugue/interruptor**. Renomeie como quiser, agrupe por cômodo, crie rotinas.

### 4. Use

- _"Alexa, ligar o ar da Sala"_
- _"Alexa, desligar o ar do Quarto"_

**Limitações do lado Alexa (por design do WeMo):** só **liga/desliga**. Temperatura e modo ficam no HomeKit (abaixo) ou no `cli.js`. Ao ligar, o middleware coloca a ventilação em `auto` automaticamente.

> **Dica:** o estado que a Alexa mostra pode demorar ~15s pra refletir, porque o gateway CCM15 varre o barramento da central periodicamente. O comando em si é imediato.

---

## Passo a passo — HomeKit

Aqui cada zona vira um **termostato** de verdade no app Casa (liga/desliga + temperatura + modo cool/heat/auto).

### 1. Instale o Node 22 e o Homebridge

O Homebridge 2.x exige Node 22/24. No macOS com Homebrew:

```bash
brew install node@22
export PATH="/opt/homebrew/opt/node@22/bin:$PATH"
npm install -g homebridge homebridge-web-thermostat
```

### 2. Rode o adaptador REST

```bash
npm run homekit    # sobe o homekit-server.js na porta 3001
```

### 3. Gere a config do Homebridge

Com `server.js` e `homekit-server.js` rodando:

```bash
bash deploy/gerar-config-homekit.sh
# cria ~/.homebridge/config.json com um termostato por zona e imprime o PIN
```

(Um exemplo do formato está em [examples/homebridge.config.example.json](examples/homebridge.config.example.json). Troque o `pin` e o `username` se quiser.)

### 4. Suba o Homebridge e pareie

```bash
homebridge -U ~/.homebridge
# no boot ele imprime o "Setup Payload" e o PIN
```

No iPhone: app **Casa** → **+** → **Adicionar Acessório** → **"Mais opções…"** → selecione **"Midea VRF"** → digite o **PIN** (padrão `031-45-154`, ou o que você definiu).

Pronto — os termostatos entram no HomeKit e na Siri: _"E aí Siri, coloca o ar do quarto em 22 graus"_.

---

## Rodar sozinho no boot (auto-start)

No macOS, use os **LaunchAgents** (iniciam no login e reerguem se caírem):

```bash
bash deploy/install-autostart.sh
# instala: server + bridge + homekit + homebridge
launchctl list | grep midea      # confirme que todos têm PID
```

Para remover: `bash deploy/install-autostart.sh uninstall`.

> **Importante (macOS):** não rode isso de dentro de uma pasta do **OneDrive/iCloud Drive** (`~/Library/CloudStorage/...`). Serviços do `launchd` não têm permissão de ler de lá (erro `Operation not permitted`). Rode de um caminho local, ex.: `~/midea-vrf-alexa-homekit`.

---

## Opcional — expor para fora (ngrok)

Se você quer consumir o `/api/health` de fora da LAN (ex.: um painel externo), use um túnel. Com uma conta ngrok e um **domínio estático** (o plano free dá 1):

```bash
ngrok config add-authtoken SEU_AUTHTOKEN
export NGROK_DOMAIN=seu-dominio.ngrok-free.app
INCLUDE_NGROK=1 bash deploy/install-autostart.sh
```

O `/api/health` responde `{ healthy, checks, metrics, echoDevices }`.

---

## Solução de problemas

| Sintoma | Causa provável / solução |
|---|---|
| `login falhou` no server.js | e-mail/senha errados no `.env`. É o mesmo login do app M-Control. |
| Alexa não acha os dispositivos | Echo e Mac em redes diferentes; AP isolation ligado; firewall bloqueando 1900/UDP e 11901+/TCP. |
| Zona aparece "Não respondendo" no HomeKit | `homekit-server.js` ou `server.js` fora do ar; confira `curl localhost:3001/homekit/<id>/status`. |
| Homebridge não inicia | Node errado — ele precisa do **Node 22/24**, não do 26. Use `node@22`. |
| Estado demora a atualizar | Normal: o gateway CCM15 faz polling do barramento (~15s). |
| `launchd` com erro `Operation not permitted` | O código está numa pasta do OneDrive/iCloud. Mova para um caminho local. |

Logs (com auto-start): `~/Library/Logs/midea-*.log`.

---

## Como a API foi descoberta (engenharia reversa)

Todo o caminho — desde o gateway CCM15 local, passando pela decodificação do estado em hex, até o mapeamento completo da API da nuvem `aircontrolbase.com` extraída do APK do M-Control — está documentado em **[docs/engenharia-reversa.md](docs/engenharia-reversa.md)**.

---

## Aviso

Projeto pessoal, sem vínculo com Midea, Carrier ou os donos do `aircontrolbase.com`. Usa a mesma API que o app oficial usa, com as **suas** credenciais. Use por sua conta e risco.
