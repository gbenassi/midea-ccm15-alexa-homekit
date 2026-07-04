# Engenharia reversa — do gateway CCM15 à nuvem aircontrolbase

Este documento explica **como** o controle foi descoberto, pra você entender (e adaptar) caso o seu hardware seja um pouco diferente.

## O hardware

Uma central **Midea/Carrier VRF** com um gateway **CCM15** (também chamado **CCM21-i**; firmware do tipo `CARRIER_DZ(TCP&&UDP)`). Ele:

- fica na LAN, com uma interface web na porta **80** (só leitura de estado);
- faz upload do estado para uma nuvem via TCP (protocolo Modbus-sobre-TCP);
- é essa nuvem, **aircontrolbase.com**, que o app **M-Control** usa para ler **e controlar**.

## Parte 1 — o gateway local (só leitura)

A página web do CCM15 chama, via POST `application/x-www-form-urlencoded`:

```
POST http://<ip-do-ccm>/get_mbdata_all.jsn
_web_cmd=get_mbdata_all&_ajax=1
```

Resposta: uma lista `[{addr, Data}]` onde `Data` são **7 bytes em hex** por unidade interna. O decodificador (extraído do JavaScript embutido na própria página) é:

| Byte | Campo |
|---|---|
| 3, bit 0 | power (1 = ligado) |
| 3, bits 2-4 | modo |
| 3, bits 5-7 | ventilação |
| 4, `(byte>>3)&31` | **temperatura setada** (°C) |
| 6, com sinal (`b<128 ? b : b-256`) | **temperatura ambiente** (°C) |
| 2 | código de erro |

**Porém:** o CCM15 local **não expõe endpoint de escrita** (não dá pra ligar/desligar por ele) e a porta Modbus TCP 502 costuma ficar fechada. Ou seja: leitura sim, controle não. O controle sai pela **nuvem**.

## Parte 2 — a nuvem aircontrolbase.com

Base da API REST: `http://www.aircontrolbase.com/api/` — **stateless** (sem token/cookie), tudo por `userId`, corpo `application/x-www-form-urlencoded`. Respostas no formato `{ msg, result, code }` (`code:"200"` = ok). Erros voltam com o nome do campo faltante em chinês — o que ajuda a descobrir os parâmetros um por um.

### Login

```
POST api/user/login
account=<email>&password=<SENHA EM TEXTO PURO>&brandIcon=1
→ result.id = seu userId
```

> A senha vai em **texto puro** (apesar do app ter código de md5 para outros fluxos). O `brandIcon=1` é obrigatório (é um sistema white-label — Carrier/Trane/Midea).

### Listar zonas

```
POST api/userGroup/getGroups
userId=<id>
→ lista de grupos; pegue result[0].id

POST api/userGroup/getDetails
groupId=<gid>&userId=<id>
→ result.areas[0].data[] = suas zonas
```

Cada zona traz: `id`, `name`, `power` (y/n), `mode` (cool/heat/fan/dry/auto), `setTemp` (int), `factTemp` (float), `wind`, `swing`, `lock` e campos de trava.

### Controlar

```
POST api/device/control
userId=<id>
type=control
operation=<JSON só com o campo alterado, ex.: {"power":"y"}>
control=<JSON com o ESTADO COMPLETO da zona, com o campo alterado>
```

O `control` (chamado `CmdBean` no app) é o **objeto inteiro da zona** — você lê o estado atual (getDetails), muda **um** campo e reenvia tudo:

```json
{
  "id": 100000001, "power": "y", "mode": "cool", "setTemp": "22",
  "factTemp": "25.0", "wind": "auto", "swing": "n",
  "lock": "", "unlock": "mode,cool,heat,wind,remote",
  "coolLockValue": "", "modeLockValue": "", "heatLockValue": "", "windLockValue": ""
}
```

Detalhe: ao **ligar** uma zona que estava desligada, troque `wind:"off"` por um valor válido (ex.: `"auto"`) — é o que o app faz.

O estado propaga com atraso de **~15s** (o gateway faz polling do barramento Modbus).

## Como isso foi extraído

O app **M-Control** (`https://www.aircontrolbase.com/download/M-Control1024.apk`, pacote `com.xpg.media_central_air`, plataforma XPG/Gizwits) é um APK Android nativo. Passos:

```bash
# baixar o APK e decompilar
brew install jadx
jadx -d saida M-Control1024.apk

# os endpoints aparecem como strings no classes.dex / código:
#   user/login, userGroup/getGroups, userGroup/getDetails, device/control
# a classe NetUtils mostra os parâmetros exatos (userId, operation, control, type)
# as classes CmdBean e OperationLog dão a estrutura dos JSONs
```

A partir daí, cada endpoint foi confirmado ao vivo com `curl`, usando o retorno de erro (campo faltante) como guia até montar a requisição completa.

## Este projeto

O [`server.js`](../server.js) implementa exatamente esse fluxo: login → getGroups → getDetails (com cache atualizado a cada 20s) → device/control. Ele traduz tudo para uma API local simples que o `alexa_bridge.py` e o `homekit-server.js` consomem.
