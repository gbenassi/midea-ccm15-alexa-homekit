/**
 * cli.js — Controle rápido via terminal, sem precisar da Alexa.
 *
 * Uso:
 *   node cli.js status
 *   node cli.js ligar   <deviceId>
 *   node cli.js desligar <deviceId>
 *   node cli.js temp    <deviceId> <temperatura>
 *   node cli.js modo    <deviceId> <cool|heat|fan|dry|auto>
 *   node cli.js tudo    ligar|desligar
 *
 * Pré-requisito: servidor rodando (node server.js)
 */

const http = require('http');

const BASE = `http://127.0.0.1:${process.env.PORT || 3000}`;
const args = process.argv.slice(2);
const cmd  = args[0];

const MODOS = { auto: 0, cool: 1, dry: 2, fan: 3, heat: 4 };
const MODO_NOME = { 0: 'Auto', 1: 'Cool', 2: 'Dry', 3: 'Fan', 4: 'Heat' };
const POWER_NOME = { 0: '🔴 Desligado', 1: '🟢 Ligado' };

function request(method, path, body) {
  return new Promise((resolve, reject) => {
    const data = body ? JSON.stringify(body) : null;
    const opts = {
      hostname: '127.0.0.1',
      port: process.env.PORT || 3000,
      path,
      method,
      headers: {
        'Content-Type': 'application/json',
        ...(data ? { 'Content-Length': Buffer.byteLength(data) } : {})
      }
    };
    const req = http.request(opts, res => {
      let buf = '';
      res.on('data', c => buf += c);
      res.on('end', () => {
        try { resolve(JSON.parse(buf)); }
        catch { resolve(buf); }
      });
    });
    req.on('error', reject);
    if (data) req.write(data);
    req.end();
  });
}

async function main() {
  switch (cmd) {

    case 'status': {
      const r = await request('GET', '/api/status');
      if (!r.ok) { console.error('Erro:', r.error); break; }
      console.log(`\n🌡️  Status do Midea Middleware\n${'─'.repeat(50)}`);
      console.log(`  Autenticado  : ${r.authenticated ? '✅ Sim' : '❌ Não'}`);
      console.log(`  Unidades     : ${r.devicesTracked}\n`);
      Object.entries(r.deviceState).forEach(([id, s]) => {
        console.log(`  📌 ${s.name || id}`);
        console.log(`     ID      : ${id}`);
        console.log(`     Power   : ${POWER_NOME[s.power] || s.power}`);
        console.log(`     Modo    : ${MODO_NOME[s.mode] || s.mode}`);
        console.log(`     Set     : ${s.setTemp}°C  |  Ambiente: ${s.factTemp}°C`);
        console.log('');
      });
      break;
    }

    case 'ligar': {
      const id = args[1];
      if (!id) { console.error('Uso: node cli.js ligar <deviceId>'); break; }
      const r = await request('POST', `/api/control/${id}`, { power: 1 });
      console.log(r.ok ? `✅ Ligado (${id})` : `❌ Erro: ${r.error}`);
      break;
    }

    case 'desligar': {
      const id = args[1];
      if (!id) { console.error('Uso: node cli.js desligar <deviceId>'); break; }
      const r = await request('POST', `/api/control/${id}`, { power: 0 });
      console.log(r.ok ? `✅ Desligado (${id})` : `❌ Erro: ${r.error}`);
      break;
    }

    case 'temp': {
      const [, id, temp] = args;
      if (!id || !temp) { console.error('Uso: node cli.js temp <deviceId> <temp>'); break; }
      const r = await request('POST', `/api/control/${id}`, { setTemp: Number(temp) });
      console.log(r.ok ? `✅ Temperatura definida para ${temp}°C` : `❌ Erro: ${r.error}`);
      break;
    }

    case 'modo': {
      const [, id, modoStr] = args;
      if (!id || !modoStr) { console.error('Uso: node cli.js modo <deviceId> <cool|heat|fan|dry|auto>'); break; }
      const modo = MODOS[modoStr.toLowerCase()];
      if (modo === undefined) { console.error(`Modo inválido. Use: ${Object.keys(MODOS).join(', ')}`); break; }
      const r = await request('POST', `/api/control/${id}`, { mode: modo });
      console.log(r.ok ? `✅ Modo ${MODO_NOME[modo]} ativado` : `❌ Erro: ${r.error}`);
      break;
    }

    case 'tudo': {
      const acao = args[1];
      if (!['ligar', 'desligar'].includes(acao)) {
        console.error('Uso: node cli.js tudo ligar|desligar'); break;
      }
      const power = acao === 'ligar' ? 1 : 0;
      const status = await request('GET', '/api/status');
      if (!status.ok) { console.error('Erro ao obter status:', status.error); break; }
      const ids = Object.keys(status.deviceState);
      console.log(`\n${acao === 'ligar' ? '🟢' : '🔴'} ${acao.toUpperCase()} todas as ${ids.length} unidades...\n`);
      for (const id of ids) {
        const name = status.deviceState[id]?.name || id;
        const r = await request('POST', `/api/control/${id}`, { power });
        console.log(`  ${r.ok ? '✅' : '❌'} ${name}`);
      }
      break;
    }

    default:
      console.log(`
Midea VRF CLI — Controle via terminal
${'─'.repeat(40)}
  node cli.js status
  node cli.js ligar    <deviceId>
  node cli.js desligar <deviceId>
  node cli.js temp     <deviceId> <16-30>
  node cli.js modo     <deviceId> cool|heat|fan|dry|auto
  node cli.js tudo     ligar|desligar

  (Pré-requisito: node server.js rodando)
`);
  }
}

main().catch(err => {
  console.error('Erro:', err.message);
  process.exit(1);
});
