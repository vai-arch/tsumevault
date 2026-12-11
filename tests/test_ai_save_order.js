#!/usr/bin/env node
/* test_ai_save_order.js — al terminar una partida contra la IA, la fila de ai_games tiene que estar
 * escrita en IndexedDB ANTES de que localStorage la marque como terminada. Si no, cerrar la app justo
 * al terminar dejaba la partida "terminada" en localStorage pero fuera del histórico.
 * Ejecuta el aiScore e idbSet REALES de tsumevault.html con dependencias simuladas.
 *     node tests/test_ai_save_order.js
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('node:vm');
const html = fs.readFileSync(path.join(__dirname, '..', 'tsumevault.html'), 'utf8').replace(/\r\n/g, '\n');
const fails = [];
function check(name, cond, extra = '') { console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : '  ' + extra)); if (!cond) fails.push(name); }
function extract(startMark, endMark) {
  const a = html.indexOf(startMark), b = html.indexOf(endMark, a);
  if (a < 0 || b < 0) throw new Error('no encontrado: ' + startMark);
  return html.slice(a, b);
}
const AI_SCORE = extract('    async function aiScore() {', '\n    function aiRetry()');
const IDB_SET = extract('    async function idbSet(key, value) {', '\n\n    // ── DB ──');

(async () => {
  // ── aiScore: orden insertar → guardar en IndexedDB → marcar terminada en localStorage ──
  const log = [];
  let releaseFlush;
  const ctx = {
    console, aiBusy: false, aiBusyTok: null, aiError: '', aiEst: null, aiActive: false,
    saveDBPending: false, soundEnabled: false,
    aiGame: { uuid: 'u1', status: 'scoring', end_type: 'resign', my_color: 'B', level: 'katago:rank_10k', handicap: 0, rules: 'japanese', komi: 6.5, moves: [] },
    document: { getElementById: () => ({ style: { display: 'none' } }) },
    aiSetBusy() { const t = {}; ctx.aiBusyTok = t; ctx.aiBusy = true; return t; },
    aiClearBusy(t) { if (ctx.aiBusyTok === t) { ctx.aiBusyTok = null; ctx.aiBusy = false; } },
    aiRenderStatus() { }, aiPosBody: () => ({}), aiPost: async () => ({ score_white: 10, dead: [] }),
    aiMyScore: () => -10, aiNowIso: () => '2026-12-11T18:00:00Z', aiLevelLabel: () => '10k',
    aiIsHumanLevel: () => false, aiIsExtraLevel: () => false, aiBuildSgf: () => '(;)',
    localAiGameInsert: (r) => log.push('insert:' + r.uuid),
    flushSaveDB: () => { log.push('flush:' + ctx.saveDBPending); return new Promise(r => { releaseFlush = () => { log.push('flushed'); r(); }; }); },
    aiSave: () => log.push('aiSave:' + ctx.aiGame.status),
    scheduleSaveDB: () => log.push('schedule'),
    tryAutoSync: async () => { log.push('sync'); },
  };
  vm.createContext(ctx);
  vm.runInContext(AI_SCORE + '\nthis.aiScore = aiScore;', ctx);
  const p = ctx.aiScore();
  for (let i = 0; i < 20 && !releaseFlush; i++) await new Promise(r => setImmediate(r));
  check('anti-vacuo: aiScore llega a insertar y a guardar la base', log.includes('insert:u1') && !!releaseFlush, log.join(','));
  check('se pide el guardado con saveDBPending=true justo después de insertar', log.join(',') === 'insert:u1,flush:true', log.join(','));
  check('mientras se escribe IndexedDB, la partida sigue "contando" (cerrar ahora = se recuenta al volver)',
    ctx.aiGame.status === 'scoring' && !log.some(x => x.startsWith('aiSave')), `${ctx.aiGame.status} ${log.join(',')}`);
  if (releaseFlush) releaseFlush();
  await p;
  const iF = log.indexOf('flushed'), iS = log.indexOf('aiSave:done');
  check('localStorage pasa a terminada solo después de completarse la escritura', iF >= 0 && iS > iF, log.join(','));
  check('al final: terminada, no ocupada y con sync lanzado', ctx.aiGame.status === 'done' && !ctx.aiBusy && log.includes('sync'), log.join(','));

  // ── idbSet: resuelve al completarse la transacción, no en el onsuccess del put ──
  let tx = null;
  const ictx = {
    IDB_STORE: 's',
    idbOpen: async () => ({ transaction: () => { tx = { objectStore: () => ({ put: () => { const req = {}; tx.req = req; return req; } }) }; return tx; } }),
  };
  vm.createContext(ictx);
  vm.runInContext(IDB_SET + '\nthis.idbSet = idbSet;', ictx);
  let done = false;
  const ip = ictx.idbSet('k', 1).then(() => { done = true; });
  for (let i = 0; i < 10 && !tx; i++) await new Promise(r => setImmediate(r));
  check('anti-vacuo idbSet: abre transacción y hace put', !!tx && !!tx.req);
  if (tx.req.onsuccess) tx.req.onsuccess({ target: tx.req });
  await new Promise(r => setImmediate(r));
  check('idbSet no da por escrito al terminar el put (aún sin commit)', !done);
  check('idbSet escucha el final de la transacción', typeof tx.oncomplete === 'function');
  if (tx.oncomplete) tx.oncomplete();
  await Promise.race([ip, new Promise(r => setTimeout(r, 50))]);
  check('idbSet resuelve al completarse la transacción', done);

  console.log(fails.length ? `\n${fails.length} FALLOS` : '\nTODO OK');
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error('ERROR FATAL', e); process.exit(2); });
