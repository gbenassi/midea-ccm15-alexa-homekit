/**
 * homekit-server.js — adaptador REST pra o plugin homebridge-web-thermostat.
 *
 * Cada zona da central vira um termostato no app Casa (Apple), com temperatura
 * e modo (off/cool/heat/auto). O Homebridge (plugin "Thermostat") chama estas
 * rotas; aqui a gente traduz pro server.js (:3000) → nuvem.
 *
 * Contrato do plugin v1.4.x (GET, ?value=):
 *   GET /homekit/<id>/status                          → estado
 *   GET /homekit/<id>/targetHeatingCoolingState?value=N  (0=off 1=heat 2=cool 3=auto)
 *   GET /homekit/<id>/targetTemperature?value=F
 */

require('dotenv').config({ quiet: true });
const express = require('express');
const axios   = require('axios');

const API_BASE = 'http://localhost:3000';
const PORT     = 3001;
const app      = express();
app.use(express.json());
app.use(express.urlencoded({ extended: true }));

// HomeKit TargetHeatingCoolingState: 0=Off 1=Heat 2=Cool 3=Auto
function modeToHK(mode, power) {
  if (power !== 'y') return 0;                 // 'n' ou vazio = desligado
  return { cool: 2, heat: 1, auto: 3, fan: 3, dry: 2 }[mode] || 2;
}
function hkToBody(hk) {
  hk = parseInt(hk);
  if (hk === 0) return { power: 'n' };
  return { power: 'y', mode: { 1: 'heat', 2: 'cool', 3: 'auto' }[hk] || 'cool' };
}
const clampTemp = v => Math.max(16, Math.min(30, Math.round(parseFloat(v))));

async function getState(id) {
  try {
    const r = await axios.get(`${API_BASE}/api/status`, { timeout: 5000 });
    return r.data.deviceState?.[String(id)] || {};
  } catch { return {}; }
}
async function control(id, body) {
  try {
    const r = await axios.post(`${API_BASE}/api/control/${id}`, body,
      { headers: { 'Content-Type': 'application/json' }, timeout: 8000 });
    console.log(`[HomeKit] ${id} ←`, JSON.stringify(body));
    return r.data;
  } catch (e) { console.error('[HomeKit] erro', e.message); return { ok: false }; }
}

app.use((req, res, next) => { console.log(`[HomeKit] ${req.method} ${req.originalUrl}`); next(); });

// /status — o plugin lê tudo por aqui
app.get('/homekit/:id/status', async (req, res) => {
  const d = await getState(req.params.id);
  const hk = modeToHK(d.mode, d.power);
  res.json({
    targetHeatingCoolingState:  hk,
    currentHeatingCoolingState: hk,
    targetTemperature:  Number(d.setTemp)  || 22,
    currentTemperature: Number(d.factTemp) || 24,
  });
});

// Set modo — v1.4.x usa GET ?value=; aceito /:value e POST por robustez
async function setMode(req, res) {
  const v = req.query.value ?? req.params.value ?? req.body?.value;
  await control(req.params.id, hkToBody(v));
  res.json({ success: true, targetHeatingCoolingState: parseInt(v) });
}
app.get('/homekit/:id/targetHeatingCoolingState', (req, res) =>
  req.query.value !== undefined ? setMode(req, res)
    : getState(req.params.id).then(d => res.json(modeToHK(d.mode, d.power))));
app.get('/homekit/:id/targetHeatingCoolingState/:value', setMode);
app.post('/homekit/:id/targetHeatingCoolingState/:value', setMode);
app.post('/homekit/:id/targetHeatingCoolingState', setMode);

// Set temperatura
async function setTemp(req, res) {
  const v = req.query.value ?? req.params.value ?? req.body?.value;
  const temp = clampTemp(v);
  await control(req.params.id, { setTemp: temp });
  res.json({ success: true, targetTemperature: temp });
}
app.get('/homekit/:id/targetTemperature', (req, res) =>
  req.query.value !== undefined ? setTemp(req, res)
    : getState(req.params.id).then(d => res.json(Number(d.setTemp) || 22)));
app.get('/homekit/:id/targetTemperature/:value', setTemp);
app.post('/homekit/:id/targetTemperature/:value', setTemp);
app.post('/homekit/:id/targetTemperature', setTemp);

// leituras individuais (compat)
app.get('/homekit/:id/currentTemperature', async (req, res) => {
  const d = await getState(req.params.id); res.json(Number(d.factTemp) || 24);
});
app.get('/homekit/:id/currentHeatingCoolingState', async (req, res) => {
  const d = await getState(req.params.id); res.json(modeToHK(d.mode, d.power));
});

app.listen(PORT, () => console.log(`[HomeKit Server] http://localhost:${PORT}`));
