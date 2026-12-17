#!/usr/bin/env node
/* SV1: un dispositivo nuevo (o tras «Descartar») acaba de bajar la base del servidor: no debe salir el aviso
 * «Datos sin subir antiguos». Código REAL de la página con sql.js.
 *     node tests/test_stale_new_device.js      (sql.js en tests/node_modules) */
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm'), initSqlJs = require('sql.js');
const html = fs.readFileSync(path.join(__dirname, '..', 'tsumevault.html'), 'utf8').replace(/\r\n/g, '\n'), fails = [];
function check(n, c, x = '') { console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  ' + x)); if (!c) fails.push(n); }
function grab(sig) { const a = html.indexOf('    ' + sig); if (a < 0) throw new Error('no está: ' + sig); return html.slice(a, html.indexOf('\n    }\n', a) + 6); }
(async () => {
  const SQL = await initSqlJs();
  const snap = { collections: [], chapters: [], game_collections: [], games: [], problems: [], sm2_state: [{ source: 't', problem_id: '1', due_date: '2026-12-20', interval: 3, easiness: 2.5, repetitions: 2, updated_at: '2026-12-01T10:00:00Z' }] };
  const ctx = { console: { log() { }, warn() { } }, Date, JSON, Math, AbortSignal: { timeout: () => undefined }, initSqlJs: async () => SQL, localStorage: { getItem: () => null, setItem() { }, removeItem() { } },
    syncFetch: async () => ({ ok: true, json: async () => snap }), fetch: async () => { throw new Error('no debe usarse'); }, idbGet: async () => null };
  vm.createContext(ctx); const run = c => vm.runInContext(c, ctx);
  run("var db = null, SQL, DB_KEY = 'k', lightMode = false, saves = 0, STALE_SYNC_DAYS = 7, staleAck = false; async function saveDB() { saves++; }");
  for (const s of ['function dbExec(', 'function dbQuery(', 'function dbQueryOne(', 'function createSchema(', 'function importSnapshot(', 'function getSyncMeta(', 'function setSyncMeta(', 'function lastSyncOk(', 'function isStaleDevice(', 'function countAllPending(', 'async function initDB(']) run(grab(s));
  await run('initDB()');
  check('anti-vacío: la base bajada trae estados SM-2, que cuentan como pendientes', run('countAllPending().total') === 1 && run('saves') === 1);
  check('recién bajada del servidor: no es rancia', run('isStaleDevice()') === false);
  check('a los 8 días sin sincronizar, sí', run('isStaleDevice(Date.now() + 8 * 86400000)') === true);
  check('no adelanta el cursor de SM-2: el primer sync lo recorre todo', run("getSyncMeta('last_sm2_sync')") == null);
  console.log(`\n${fails.length ? 'FALLOS: ' + fails.join('; ') : 'RESULTADO: TODO OK'}`); process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
