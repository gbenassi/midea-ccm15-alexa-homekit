# Alexa "de verdade" — Smart Home Skill na AWS Lambda

Este é o **segundo** caminho para a Alexa (mais poderoso que a ponte WeMo local):
uma **Alexa Smart Home Skill** hospedada em **AWS Lambda**. Cada zona vira um
**termostato** completo na Alexa (liga/desliga **+ temperatura + modo**), e funciona
**de qualquer lugar** — não depende de um Echo na mesma rede.

## WeMo local vs Smart Home Skill (AWS)

| | Ponte WeMo (`alexa_bridge.py`) | Smart Home Skill (AWS Lambda) |
|---|---|---|
| O que a Alexa vê | interruptor (liga/desliga) | termostato (on/off + temp + modo) |
| Precisa de Echo na LAN | sim (descoberta local) | não |
| Precisa de nuvem/AWS | não | sim (Lambda) |
| Acesso externo | via Echo em casa | direto (Lambda → seu servidor) |
| Configuração | zero na Amazon | skill + Lambda + account linking |

Os dois podem coexistir. A skill é melhor; a WeMo é o plano B simples.

## Como funciona

```
Alexa (nuvem) ──► AWS Lambda (midea-alexa-skill) ──HTTPS──► ngrok ──► server.js (:3000) ──► nuvem Midea ──► ACs
                  (traduz diretivas Alexa Smart Home            (túnel p/ sua casa)
                   em chamadas /api/status e /api/control)
```

- O Lambda ([../aws/lambda_function.py](../aws/lambda_function.py)) implementa as diretivas **Alexa Smart Home**: `Discovery`, `PowerController` (TurnOn/TurnOff), `ThermostatController` (SetTargetTemperature, AdjustTargetTemperature, SetThermostatMode), `ReportState` e `AcceptGrant`.
- Ele fala com o `server.js` da sua casa pela URL pública (**ngrok** — domínio estático). Por isso o túnel ngrok precisa estar **no ar** para a skill funcionar.
- O Lambda **não guarda senha** — quem tem as credenciais Midea é o `server.js`. O Lambda só conhece a URL do ngrok (em `MIDEA_API_URL`).

## Recriar do zero

### 1. Crie a Smart Home Skill

1. https://developer.amazon.com/alexa/console/ask → **Create Skill**.
2. Modelo: **Smart Home**. Idioma: o seu (ex.: Português-BR / English-US).
3. Anote o **Skill ID** (`amzn1.ask.skill.XXXX...`).

### 2. Crie a função Lambda

> **Região obrigatória:** Smart Home Skill em português/inglês-NA exige o Lambda em **us-east-1 (N. Virginia)**. (EU/Índia → eu-west-1; Extremo Oriente → ap-northeast-1.)

1. https://console.aws.amazon.com/lambda → **Create function** → **Author from scratch**.
2. Runtime **Python 3.12**, handler `lambda_function.lambda_handler`, timeout **15s**.
3. Cole o conteúdo de [../aws/lambda_function.py](../aws/lambda_function.py).
4. Em **Configuration → Environment variables**, adicione `MIDEA_API_URL` = a sua URL pública (o domínio estático do ngrok, ex.: `https://SEU-DOMINIO.ngrok-free.app`).
5. **Add trigger** → **Alexa Smart Home** → cole o **Skill ID** do passo 1 como _Application ID_. Salve.
6. Copie o **ARN** da função (canto superior direito), ex.: `arn:aws:lambda:us-east-1:CONTA:function:midea-alexa-skill`.

### 3. Aponte a skill para o Lambda

De volta ao console da skill (passo 1) → seção **Smart Home** → **Default endpoint** = cole o **ARN** do Lambda → salve.

### 4. Account linking (obrigatório)

Toda Smart Home Skill exige _account linking_ (OAuth2). O Lambda deste projeto **não valida o token** (só repassa), então qualquer provedor OAuth que devolva um token serve. O mais fácil é **Login with Amazon (LWA)**:

1. https://developer.amazon.com/loginwithamazon/console/site/lwa/overview.html → crie um _Security Profile_.
2. No profile: **Web Settings** → anote **Client ID** e **Client Secret**; em _Allowed Return URLs_, cole as 3 URLs de redirect que a página de _Account Linking_ da skill mostra.
3. No console da skill → **Account Linking** (valores exatos deste projeto — ver [../aws/skill.example.json](../aws/skill.example.json)):
   - Authorization Grant Type: **Auth Code Grant**
   - Authorization URI: `https://www.amazon.com/ap/oa`
   - Access Token URI: `https://api.amazon.com/auth/o2/token`
   - Client ID / Secret: os do LWA (o **secret** só aparece ao criar o Security Profile — guarde bem)
   - Scope: `profile`
   - Client Authentication Scheme: **HTTP Basic**

### 5. Ative e descubra

No app **Alexa**: **Mais → Skills e Jogos → Suas Skills → Dev** → sua skill → **Ativar/Enable** → faça o _account linking_ (login Amazon) → **Descobrir dispositivos**. As zonas entram como termostatos.

## Recuperar/inspecionar uma skill existente (ASK CLI)

Se a skill já existe (como no caso original), dá pra puxar o manifesto e o account linking:

```bash
npm install -g ask-cli
ask configure          # login no navegador (conta de desenvolvedor Amazon)
ask smapi list-skills-for-vendor
ask smapi get-skill-manifest --skill-id amzn1.ask.skill.XXXX
ask smapi get-account-linking-info --skill-id amzn1.ask.skill.XXXX --stage development
```

E o código/estado do Lambda pela AWS CLI:

```bash
aws lambda get-function --function-name midea-alexa-skill --query Code.Location --output text
aws lambda get-policy --function-name midea-alexa-skill   # mostra o Skill ID no gatilho
```

## Dependência importante

A skill chama a sua casa pela URL do **ngrok**. Se o túnel cair (ou a URL mudar), a Alexa começa a responder _"o dispositivo não está respondendo"_. Use um **domínio estático** do ngrok e mantenha o túnel no auto-start (`INCLUDE_NGROK=1`, ver [o README](../README.md#opcional--expor-para-fora-ngrok)).
