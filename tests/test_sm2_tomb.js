#!/usr/bin/env node
/* SB1: valida el codigo REAL (extraido via extract_sm2_tomb.py) que aplica en el
 * cliente los tombstones de sm2_state, contra un sql.js real, y el orden del
 * bloque Sync SM-2 de doSync (tombstones despues del pull y antes del push).
 * Uso: python3 extract_sm2_tomb.py && node test_sm2_tomb.js */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('node:vm');
const initSqlJs = require('sql.js');
const BUNDLE = fs.readFileSync(path.join(__dirname, 'sm2_tomb_bundle.js'), 'utf8');
const SYNC = fs.readFileSync(path.join(__dirname, 'sm2_tomb_sync.txt'), 'utf8');
const fails = [];
function check(name, cond, extra = '') { console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : `  ${extra}`)); if (!cond) fails.push(name); }
(async () => {
  const SQL = await initSqlJs();
  const ctx = { console, db: null };
  vm.createContext(ctx);
  vm.runInContext(BUNDLE, ctx, { filename: 'sm2_tomb_bundle.js' });
  ctx.db = new SQL.Database();
  ctx.createSchema();
  const ins = (src, pid, upd) => ctx.dbExec(
    'INSERT INTO sm2_state (source,problem_id,due_date,interval,easiness,repetitions,updated_at) VALUES (?,?,?,?,?,?,?)',
    [src, pid, '2026-12-20', 6, 2.5, 1, upd]);
  const has = (src, pid) => !!ctx.dbQueryOne('SELECT 1 AS x FROM sm2_state WHERE source=? AND problem_id=?', [src, pid]);

  ins('gp', '101', '2026-12-01T10:00:00Z');   // anterior al tombstone -> se borra
  ins('gp', '102', '2026-12-06T18:00:00Z');   // igual al tombstone -> se borra (<=)
  ins('gp', '103', '2026-12-07T09:00:00Z');   // posterior -> se conserva
  ins('gp', '104', '2026-12-01T10:00:00Z');   // sin tombstone -> intacto
  ins('mf', 'abc', '2026-12-01T10:00:00Z');   // id de texto
  check('anti-vacuo: 5 filas sembradas', ctx.dbQueryOne('SELECT COUNT(*) AS c FROM sm2_state', []).c === 5);

  const maxAt = ctx.applySm2Tombstones([
    { source: 'gp', problem_id: 101, deleted_at: '2026-12-06T18:00:00Z' },   // entero, como podria llegar
    { source: 'gp', problem_id: '102', deleted_at: '2026-12-06T18:00:00Z' },
    { source: 'gp', problem_id: '103', deleted_at: '2026-12-06T18:00:00Z' },
    { source: 'mf', problem_id: 'abc', deleted_at: '2026-12-06T19:00:00Z' },
    { source: 'gp', problem_id: '999', deleted_at: '2026-12-05T00:00:00Z' },  // sin fila local: no-op
  ]);
  check('tombstone posterior borra la fila (problem_id entero)', !has('gp', '101'));
  check('tombstone con la misma fecha borra la fila', !has('gp', '102'));
  check('fila MAS NUEVA que el tombstone se conserva (LWW)', has('gp', '103'));
  check('fila sin tombstone intacta', has('gp', '104'));
  check('ids de texto', !has('mf', 'abc'));
  check('devuelve el mayor deleted_at (para el cursor)', maxAt === '2026-12-06T19:00:00Z', maxAt);
  check('lista vacia -> null, sin errores', ctx.applySm2Tombstones([]) === null);
  check('respuesta sin sm2_deleted (servidor antiguo) -> null, sin errores', ctx.applySm2Tombstones(undefined) === null);
  check('otra fuente con el mismo id no se toca',
    (ins('other', '101', '2026-12-01T10:00:00Z'), ctx.applySm2Tombstones([{ source: 'gp', problem_id: '101', deleted_at: '2026-12-06T18:00:00Z' }]), has('other', '101')));

  // Orden en doSync: pull -> tombstones -> push; el cursor avanza con deleted_at.
  const [syncBlk, pullBlk] = SYNC.split('//@@PULL@@');
  const iPull = syncBlk.indexOf('/sync/sm2/pull');
  const iTomb = syncBlk.indexOf('applySm2Tombstones(');
  const iPush = syncBlk.indexOf('/sync/sm2/push');
  check('anti-vacuo: bloque Sync SM-2 encontrado', iPull > 0 && iPush > 0);
  check('doSync aplica tombstones despues del pull y antes del push', iPull < iTomb && iTomb < iPush, `${iPull} ${iTomb} ${iPush}`);
  check('doSync avanza el cursor con deleted_at', /tombAt\s*>\s*sm2Cursor\)\s*sm2Cursor\s*=\s*tombAt/.test(syncBlk));
  check('pullSm2State (tras borrar un run) aplica tombstones', pullBlk.includes('applySm2Tombstones(deleted)') && pullBlk.includes('sm2_deleted: deleted'));

  console.log(fails.length ? `\n${fails.length} FALLOS` : '\nRESULTADO: TODO OK');
  process.exit(fails.length ? 1 : 0);
})();
