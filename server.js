/**
 * server.js — Midea Middleware (reconstruído)
 *
 * Ponte REST entre a nuvem aircontrolbase.com (app M-Control / central Midea-Carrier
 * VRF, gateway CCM21-i) e os clientes locais:
 *   - alexa_bridge.py   (emulação WeMo → Alexa)
 *   - homekit-server.js
 *   - cli.js
 *   - widget "Status Casa" do solar-dashboard (via /api/health)
 *
 * A nuvem é stateless (sem token/cookie): tudo por userId, form-urlencoded.
 * Ver a engenharia reversa completa da API na memória do projeto.
 *
 * Rotas:
 *   GET  /api/status          → estado das 14 zonas (cache)
 *   POST /api/control/:id     → { power, setTemp, mode, wind, swing }
 *   GET  /api/health          → saúde (consumido pelo solar-dashboard)
 *
 * .env: ACB_ACCOUNT, ACB_PASSWORD  (obrigatórios); PORT (opcional, default 3000)
 */

require('dotenv').config({ quiet: true });
const express = require('express');
const axios   = require('axios');

const PORT     = process.env.PORT || 3000;
const ACCOUNT  = process.env.ACB_ACCOUNT;
const PASSWORD = process.env.ACB_PASSWORD;
const API_BASE = 'http://www.aircontrolbase.com/api/';
const REFRESH_MS = 20 * 1000;   // re-lê o estado da nuvem a cada 20s

if (!ACCOUNT || !PASSWORD) {
  console.error('[FATAL] Defina ACB_ACCOUNT e ACB_PASSWORD no .env');
  process.exit(1);
}

// ─── Cliente da nuvem aircontrolbase ─────────────────────────────────────────

async function apiPost(path, fields) {
  const body = new URLSearchParams(fields).toString();
  const r = await axios.post(API_BASE + path, body, {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    timeout: 20000,
    validateStatus: () => true,
  });
  return r.data;
}

let session = { userId: null, groupId: null };

async function login() {
  const d = await apiPost('user/login', {
    account: ACCOUNT, password: PASSWORD, brandIcon: 1,
  });
  if (d?.code !== '200' || !d?.result?.id) {
    throw new Error(`login falhou: ${d?.msg || JSON.stringify(d)}`);
  }
  session.userId = d.result.id;
  const g = await apiPost('userGroup/getGroups', { userId: session.userId });
  if (g?.code !== '200' || !g?.result?.length) {
    throw new Error(`getGroups falhou: ${g?.msg || JSON.stringify(g)}`);
  }
  session.groupId = g.result[0].id;
  console.log(`[cloud] logado — userId=${session.userId} groupId=${session.groupId}`);
  return session;
}

async function ensureSession() {
  if (!session.userId || !session.groupId) await login();
  return session;
}

// Lê as 14 zonas. Achata result.areas[].data[] numa lista única.
async function fetchDevices() {
  await ensureSession();
  let d = await apiPost('userGroup/getDetails', {
    groupId: session.groupId, userId: session.userId,
  });
  if (d?.code !== '200') {                       // sessão pode ter caído → relogar 1x
    await login();
    d = await apiPost('userGroup/getDetails', {
      groupId: session.groupId, userId: session.userId,
    });
  }
  const areas = d?.result?.areas || [];
  return areas.flatMap(a => a.data || []);
}

// Envia um comando de controle para UMA zona.
// `device` é o estado atual completo (do cache); `changes` traz só o que muda.
async function controlDevice(device, changes) {
  await ensureSession();

  const cmd = {
    id:             device.id,
    lock:           device.lock || '',
    mode:           changes.mode     ?? device.mode,
    power:          changes.power    ?? device.power,
    factTemp:       String(device.factTemp),
    setTemp:        String(changes.setTemp ?? device.setTemp),
    swing:          changes.swing    ?? device.swing ?? 'n',
    wind:           changes.wind     ?? device.wind,
    unlock:         device.unlock || '',
    coolLockValue:  device.coolLockValue || '',
    modeLockValue:  device.modeLockValue || '',
    heatLockValue:  device.heatLockValue || '',
    windLockValue:  device.windLockValue || '',
  };

  // Ao ligar uma zona que estava desligada, o app troca wind "off" por um válido.
  if (cmd.power === 'y' && (cmd.wind === 'off' || !cmd.wind)) cmd.wind = 'auto';

  const operation = {};
  for (const k of ['power', 'mode', 'setTemp', 'wind', 'swing']) {
    if (changes[k] !== undefined) operation[k] = String(cmd[k]);
  }
  if (Object.keys(operation).length === 0) operation.power = cmd.power;

  const d = await apiPost('device/control', {
    userId:    session.userId,
    type:      'control',
    operation: JSON.stringify(operation),
    control:   JSON.stringify(cmd),
  });
  return d?.code === '200';
}

// ─── Cache de estado (poll periódico) ────────────────────────────────────────

let deviceState = {};   // { [id]: device completo }
let lastError = null;

async function refresh() {
  try {
    const list = await fetchDevices();
    const next = {};
    for (const dev of list) next[dev.id] = dev;
    deviceState = next;
    lastError = null;
  } catch (err) {
    lastError = err.message;
    console.error('[refresh] erro:', err.message);
  }
}

// ─── Normalização de entrada (aceita formatos dos vários clientes) ───────────

const MODE_NUM = { 0: 'auto', 1: 'cool', 2: 'dry', 3: 'fan', 4: 'heat' };

function normPower(v) {
  if (v === undefined || v === null) return undefined;
  if (v === 1 || v === '1' || v === true || v === 'y' || v === 'on') return 'y';
  if (v === 0 || v === '0' || v === false || v === 'n' || v === 'off') return 'n';
  return undefined;
}
function normMode(v) {
  if (v === undefined || v === null) return undefined;
  if (typeof v === 'number' || /^\d+$/.test(v)) return MODE_NUM[Number(v)] || undefined;
  return String(v).toLowerCase();
}
function normTemp(v) {
  if (v === undefined || v === null) return undefined;
  const n = Math.round(Number(v));
  if (Number.isNaN(n)) return undefined;
  return Math.max(16, Math.min(30, n));
}

// ─── Servidor HTTP ───────────────────────────────────────────────────────────

const app = express();
app.use(express.json());
app.use(express.urlencoded({ extended: true }));

app.get('/api/status', (req, res) => {
  res.json({
    ok: true,
    authenticated: !!session.userId,
    devicesTracked: Object.keys(deviceState).length,
    deviceState,
    error: lastError,
  });
});

app.post('/api/control/:id', async (req, res) => {
  const id = String(req.params.id);
  const device = deviceState[id];
  if (!device) return res.status(404).json({ ok: false, error: `zona ${id} desconhecida` });

  const changes = {};
  const power = normPower(req.body.power);
  const mode  = normMode(req.body.mode);
  const temp  = normTemp(req.body.setTemp ?? req.body.temp);
  const wind  = req.body.wind;
  const swing = normPower(req.body.swing);   // y/n
  if (power !== undefined) changes.power = power;
  if (mode  !== undefined) changes.mode = mode;
  if (temp  !== undefined) changes.setTemp = temp;
  if (wind  !== undefined) changes.wind = String(wind);
  if (swing !== undefined) changes.swing = swing;

  if (Object.keys(changes).length === 0) {
    return res.status(400).json({ ok: false, error: 'nada pra mudar (use power/setTemp/mode/wind/swing)' });
  }

  try {
    const ok = await controlDevice(device, changes);
    if (ok) Object.assign(device, changes);   // atualização otimista do cache
    res.json({ ok, id, applied: changes });
  } catch (err) {
    res.status(502).json({ ok: false, error: err.message });
  }
});

app.get('/api/health', (req, res) => {
  const ids = Object.keys(deviceState);
  const online = ids.filter(id => deviceState[id].power === 'y').length;
  const healthy = !!session.userId && lastError === null;
  res.json({
    healthy,
    checks: { cloud: lastError ? 'error' : 'ok', session: session.userId ? 'ok' : 'down' },
    metrics: { devices: ids.length, online, lastError },
    echoDevices: ids.map(id => deviceState[id].name),
  });
});

app.get('/api/health/simple', (req, res) => res.json({ ok: true, time: new Date().toISOString() }));

// ─── Boot ─────────────────────────────────────────────────────────────────────

(async () => {
  console.log('='.repeat(50));
  console.log(' Midea Middleware — aircontrolbase.com');
  console.log('='.repeat(50));
  try { await login(); } catch (e) { console.error('[boot] login inicial falhou:', e.message); }
  await refresh();
  setInterval(refresh, REFRESH_MS);
  app.listen(PORT, () => console.log(`[http] ouvindo em http://127.0.0.1:${PORT}`));
})();
