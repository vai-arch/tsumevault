// Review · triviales (check junto a Pending today): criterio de trivial, ventana de
// semanas, recuentos por fuente y carga de la sesión (50 como máximo).
// Ejecuta el código real de tsumevault.html contra un sql.js real y un DOM mínimo.
//
//     node tests/test_review_trivial.js
'use strict';
const vm = require('vm');
const initSqlJs = require('sql.js');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }
const J = x => JSON.stringify(x);

const html = pageSource();
const src = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];
function fnSource(name) {
  const a = src.indexOf('function ' + name + '(');
  if (a < 0) throw new Error('no encontrada: ' + name);
  let i = src.indexOf(') {', a) + 2, depth = 0;
  for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
  return src.slice(a, i + 1);
}

// ---------- DOM mínimo ----------
class El {
  constructor(tag) { this.tagName = tag; this.children = []; this.dataset = {}; this.textContent = ''; this.title = ''; this.listeners = {}; this.id = ''; }
  set innerHTML(v) { this.children = []; this._html = v; }
  get innerHTML() { return this._html || ''; }
  appendChild(c) { this.children.push(c); c.parent = this; return c; }
  remove() { this.parent.children = this.parent.children.filter(x => x !== this); }
  setAttribute(k, v) { (this.attrs = this.attrs || {})[k] = String(v); }
  addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); }
}
function mkStyle() {
  const st = {};
  Object.defineProperty(st, 'cssText', { set(v) { for (const d of v.split(';')) { const k = d.indexOf(':'); if (k > 0) st[d.slice(0, k).trim()] = d.slice(k + 1).trim(); } } });
  return st;
}
const byId = {};
const document = {
  createElement: t => { const e = new El(t); e.style = mkStyle(); return e; },
  getElementById: id => byId[id] || null,
};
for (const id of ['rv-futureload', 'rv-fl-content', 'rv-fl-weekly', 'rv-fl-daily', 'rv-fl-label', 'rv-global-pending',
  'rv-col', 'rv-count', 'rv-maturity', 'rv-mat-label', 'rv-mat-coverage', 'rv-mat-historic', 'rv-trivial', 'rv-pending-label']) { byId[id] = document.createElement('div'); byId[id].id = id; }

const rowsText = el => el.children.map(r => r.children.map(c => c.textContent || (c.children || []).map(x => x.textContent).join(' ')).join(' | '));

(async () => {
  const SQL = await initSqlJs();
  const store = {};
  const localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
  const ctx = { console, crypto: require('crypto').webcrypto, document, localStorage, db: new SQL.Database(), changeSourceCalls: [] };
  ctx.ctRow = () => false;   // la fila de conteo (js/counting.js) tiene sus pruebas en test_counting.py
  ctx.jdRow = () => false; ctx.jdShowCfg = () => { };   // josekis del día: test_joseki_daily.*
  ctx.rvFocusRow = () => false;   // la de Focus, en test_focus_review.py
  vm.createContext(ctx);
  const names = ['dbExec', 'dbQuery', 'dbQueryOne', 'createSchema', 'localDateStr',
    'trivialHorizonStr', 'localTrivialIds', 'trivSetting', 'trivialEnabled', 'syncTrivialCheck', 'trivialTitle', 'localGetReviewProblems', 'localCountReviewPending',
    'localGetFutureLoadWeekly', 'localGetFutureLoadDaily', 'localGetTodayTomorrowFails', 'futureLoadColor',
    'renderFutureLoad', 'renderGlobalPending', 'bylevelLoad', 'bylevelPick', 'localGetSourceLevels', 'localGetMaturity', 'localGetMaturityAllSources', 'renderMaturity',
    'sourceGroupRank', 'sortSourcesByGroup', 'isRunFromReviewSource',
    'diffLabel', 'runItemCounts', 'localGetLastRunStatsAll', 'localRunCandidates', 'rvRunButton', 'localSourceRunDoneToday', 'runCandidateTitle', 'launchChapterRun'];
  vm.runInContext(names.map(n => (src.includes('async function ' + n + '(') ? 'async ' : '') + fnSource(n)).join('\n\n'), ctx);
  vm.runInContext(src.match(/const SOURCE_GROUPS = \[[\s\S]*?\n\s*\];/)[0], ctx);
  vm.runInContext(src.match(/const CH_HAS_VISIBLE = [^\n]*/)[0], ctx);
  vm.runInContext(`var BYLEVEL_KEY = 'bylevel_selections', LL_SOURCES = new Set(), PCT_GREEN = 90, LOAD_THRESHOLD = 100, rvFutureLoadAll = false, rvFutureLoadMode = 'daily', currentSource = 'a';
    var TRIV_MIN = 3, TRIV_SECS = 5, TRIV_WEEKS = 4, rvTrivial = false;
    function changeSource(src, opts) { changeSourceCalls.push(src); }
    function startRun(o) { }`, ctx);
  const run = c => vm.runInContext(c, ctx);
  ctx.createSchema();
  const d = n => `date('now','localtime','${n >= 0 ? '+' : ''}${n} days')`;

  run(`
    dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('a',1,'A','a'),('a',2,'A2','a2'),('b',3,'B','b'),('c',4,'C','c')", []);
    dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (1,'a',1,1,1,'A1'),(2,'a',1,2,0,'A1 oculto'),(3,'a',2,1,1,'A2'),(4,'b',3,1,1,'B1'),(5,'c',4,1,1,'C1')", []);
  `);
  const prob = (s, p, set, ch, hidden = 0) => run(`dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES ('${s}','${p}',${set},${ch},1,'x',${hidden})", [])`);
  const sm2 = (s, p, n) => run(`dbExec("INSERT INTO sm2_state (source,problem_id,due_date,updated_at) VALUES ('${s}','${p}',${d(n)},'2026-01-01')", [])`);
  let k = 0;
  const att = (s, p, r, ms, runId = 1) => run(`dbExec("INSERT INTO attempts (source,problem_id,run_id,result,time_ms,created_at) VALUES ('${s}','${p}',${runId},'${r}',${ms == null ? 'NULL' : ms},'2026-11-01T10:00:${String(k++ % 60).padStart(2, '0')}Z')", [])`);
  const P = (s, p, { set = 1, ch = 1, hidden = 0, due, att: list = [] }) => { prob(s, p, set, ch, hidden); sm2(s, p, due); for (const [r, ms, runId] of list) att(s, p, r, ms, runId); };
  const ok3 = [['correct', 2000], ['correct', 3000], ['correct', 4000]];

  // Fuente a. Ventana por defecto: 4 semanas = 28 días.
  P('a', 't1', { due: 10, att: ok3 });                                                       // trivial
  P('a', 't2', { due: 0, att: [...ok3, ['wrong', 2000]] });                                  // un fallo
  P('a', 't3', { due: 0, att: [['correct', 2000], ['correct', 2000]] });                     // solo 2 intentos
  P('a', 't4', { due: 0, att: [['correct', 6000], ['correct', 7000], ['correct', 8000]] });  // lento (6-8 s)
  P('a', 't5', { due: 40, att: ok3 });                                                       // fuera de la ventana
  P('a', 't6', { due: 0, hidden: 1, att: ok3 });                                             // oculto
  P('a', 't7', { due: 0, ch: 2, att: ok3 });                                                 // capítulo no visible
  P('a', 't8', { due: 0, att: [['correct', null], ['correct', null], ['correct', null]] });  // sin tiempos
  P('a', 't9', { due: -3, att: [...ok3, ['correct', 1000]] });                               // atrasado, 4 intentos → trivial
  P('a', 't10', { due: 2, set: 2, ch: 3, att: [['correct', 1000], ['correct', 4000], ['correct', 90000]] }); // mediana 4 s → trivial (otra colección)
  P('a', 't11', { due: 0, att: [...ok3, ['wrong', 2000, 'NULL']] });                         // fallo en Free o Focus (run_id NULL): no cuenta → trivial
  P('a', 't13', { due: 0, att: [['correct', 2000], ['correct', 2000, 'NULL'], ['correct', 2000, 'NULL']] }); // 1 en Run + 2 en Free/Focus → no llega a 3
  P('a', 't14', { due: 0, att: [['correct', 6000], ['correct', 7000], ['correct', 8000], ...Array(5).fill(['correct', 1000, 'NULL'])] }); // lento en Runs, rápido en Free/Focus → no
  P('a', 't15', { due: 3, att: [...ok3, ...Array(5).fill(['correct', 60000, 'NULL'])] });    // rápido en Runs, lento en Free/Focus → trivial
  P('a', 't12', { due: 0, att: [['correct', 1000], ['correct', 4000], ['correct', 6000], ['correct', 9000]] }); // mediana 5 s exacta → no (< estricto)
  // Fuente b: un trivial con el mismo problem_id que en a.
  P('b', 't1', { set: 3, ch: 4, due: 1, att: ok3 });
  // Fuente c: 60 triviales para el límite de 50 por sesión.
  for (let i = 0; i < 60; i++) P('c', 'c' + String(i).padStart(2, '0'), { set: 4, ch: 5, due: i % 20, att: ok3 });

  const ids = (s, o = {}) => [...run(`localTrivialIds(${J(s)}, ${J(o)})`)].sort();

  // ---------- modo normal intacto ----------
  check('check apagado: el recuento es el de Review normal (vence hoy o antes, visible, no oculto)',
    run(`localCountReviewPending('a')`) === 9, String(run(`localCountReviewPending('a')`)));
  check('check apagado: la sesión carga solo lo vencido', run(`localGetReviewProblems('a')`).every(r => r.due_date <= run(`localDateStr()`)));

  // ---------- criterio ----------
  run(`rvTrivial = true`);
  check('triviales de a: t1, t10, t11, t15, t9 (y nada más)', J(ids('a')) === J(['t1', 't10', 't11', 't15', 't9']), J(ids('a')));
  for (const [p, why] of [['t2', 'un fallo'], ['t3', 'menos de 3 intentos'], ['t4', 'lento'], ['t5', 'fuera de la ventana'], ['t6', 'oculto'],
    ['t7', 'capítulo no visible'], ['t8', 'sin tiempos'], ['t12', 'mediana justo en 5 s'],
    ['t13', 'los aciertos en Free o Focus no suman'], ['t14', 'los tiempos de Free o Focus no lo hacen rápido']])
    check(`no trivial: ${p} (${why})`, !ids('a').includes(p));
  // Anti-vacío: los excluidos por criterio sí están en sm2_state dentro de la ventana.
  const inWin = run(`dbQuery("SELECT problem_id FROM sm2_state WHERE source='a' AND due_date <= ?", [trivialHorizonStr()])`).map(r => r.problem_id);
  check('anti-vacío: t2, t3, t4, t8, t12, t13 y t14 están en la ventana (los excluye el criterio)', ['t2', 't3', 't4', 't8', 't12', 't13', 't14'].every(p => inWin.includes(p)), J(inWin));
  check('anti-vacío: t5 existe en sm2_state pero fuera de la ventana', run(`dbQueryOne("SELECT due_date FROM sm2_state WHERE source='a' AND problem_id='t5'", [])`).due_date > run(`trivialHorizonStr()`));

  check('recuento con el check = nº de triviales', run(`localCountReviewPending('a')`) === 5);
  check('filtro de colección (set 2) → solo t10', J(ids('a', { set_id: 2 })) === J(['t10']) && run(`localCountReviewPending('a', { set_id: 2 })`) === 1);
  check('fuentes separadas: b tiene su propio t1', J(ids('b')) === J(['t1']));
  const sess = run(`localGetReviewProblems('a')`);
  check('sesión: los mismos 5, ordenados por vencimiento (atrasado primero)', J(sess.map(r => r.problem_id)) === J(['t9', 't11', 't10', 't15', 't1']), J(sess.map(r => r.problem_id)));
  check('sesión: filas con los mismos campos que Review (sgf_path, due_date, easiness…)', sess.every(r => 'sgf_path' in r && 'due_date' in r && 'easiness' in r && 'order_in_chapter' in r));
  check('sesión: como mucho 50, aunque haya 60 triviales', run(`localGetReviewProblems('c')`).length === 50 && run(`localCountReviewPending('c')`) === 60);

  // ---------- parámetros ----------
  run(`TRIV_MIN = 4`);
  check('≥4 aciertos → solo t9', J(ids('a')) === J(['t9']));
  run(`TRIV_MIN = 3; TRIV_SECS = 10`);
  check('<10 s → entran también t4, t12 y t14', J(ids('a')) === J(['t1', 't10', 't11', 't12', 't14', 't15', 't4', 't9']), J(ids('a')));
  run(`TRIV_SECS = 5; TRIV_WEEKS = 1`);
  check('ventana de 1 semana → t1 (vence en 10 días) sale', J(ids('a')) === J(['t10', 't11', 't15', 't9']), J(ids('a')));
  run(`TRIV_WEEKS = 6`);
  check('ventana de 6 semanas → t5 (vence en 40 días) entra', ids('a').includes('t5'));
  run(`TRIV_WEEKS = 4`);

  // ---------- Focus y Free no tocan el SM-2 (función real que guarda cada respuesta) ----------
  vm.runInContext(['makeUUID', 'localInsertAttempt', 'sm2NextBase', 'updateSm2'].map(fnSource).join('\n\n') + '\n' + src.match(/const SM2_AHEAD_SINCE = [^\n]*/)[0], ctx);
  const st = p => J(run(`dbQueryOne("SELECT due_date, interval, easiness, repetitions, updated_at FROM sm2_state WHERE source='a' AND problem_id='${p}'", []) || null`));
  const nAtt = p => run(`dbQueryOne("SELECT COUNT(*) AS c FROM attempts WHERE source='a' AND problem_id='${p}'", [])`).c;
  prob('a', 'nuevo', 1, 1);
  const antes1 = st('t1'), trivAntes = J(ids('a')), n1 = nAtt('t1');
  for (const p of ['t1', 'nuevo']) for (const r of ['correct', 'wrong', 'correct', 'correct'])
    for (const ses of ['null', "'sesion-focus'"]) run(`localInsertAttempt('a', '${p}', null, '${r}', 1500, ${ses})`);
  check('anti-vacío: los 8 intentos de Free y Focus se han guardado', nAtt('t1') === n1 + 8 && nAtt('nuevo') === 8);
  check('Free y Focus no cambian el SM-2 de un problema que ya está dentro', st('t1') === antes1 && antes1 !== 'null', st('t1'));
  check('Free y Focus no meten en el SM-2 un problema nuevo', st('nuevo') === 'null', st('nuevo'));
  check('Free y Focus no cambian la lista de triviales', J(ids('a')) === trivAntes, J(ids('a')));
  run(`localInsertAttempt('a', 'nuevo', 1, 'correct', 1500, null)`);
  const nv = JSON.parse(st('nuevo'));
  check('primer acierto en un Run tras fallar en Focus: entra como nuevo y nunca fallado (15 días de base)',
    nv && nv.repetitions === 1 && nv.easiness === 2.5 && nv.interval === 15, J(nv));

  // ---------- Pending today ----------
  run(`renderGlobalPending()`);
  const txt = rowsText(byId['rv-global-pending']).join('\n');
  check('Pending today con el check: All y cada fuente dicen "trivial"', /All \| 66 trivial/.test(txt) && /a \|  \| 5 trivial/.test(txt) && !/pending/.test(txt), txt);
  run(`rvTrivial = false; renderGlobalPending()`);
  const txt2 = rowsText(byId['rv-global-pending']).join('\n');
  check('sin el check vuelve a "pending"', /pending/.test(txt2) && !/trivial/.test(txt2), txt2);

  // ---------- ocultar con un parámetro a 0 ----------
  store.k0 = '0'; store.k7 = '7'; store.kx = 'abc';
  check('un 0 guardado se respeta (no cae al valor por defecto)', run(`trivSetting('k0', 3)`) === 0);
  check('sin nada guardado (o basura) → valor por defecto', run(`trivSetting('nada', 3)`) === 3 && run(`trivSetting('kx', 5)`) === 5 && run(`trivSetting('k7', 3)`) === 7);
  const cb = byId['rv-trivial'], lbl = byId['rv-pending-label'];
  run(`syncTrivialCheck()`);
  check('con los tres > 0 el check se ve', cb.style.display === '' && run(`trivialEnabled()`) === true);
  for (const v of ['TRIV_MIN', 'TRIV_SECS', 'TRIV_WEEKS']) {
    run(`rvTrivial = true; syncTrivialCheck()`);
    const antes = lbl.textContent;
    run(`${v} = 0; syncTrivialCheck()`);
    check(`${v} = 0 → check oculto, modo trivial apagado y Pending today normal`,
      antes === 'Trivial' && cb.style.display === 'none' && run(`rvTrivial`) === false && cb.checked === false && lbl.textContent === 'Pending today'
      && run(`localCountReviewPending('a')`) === 9, `${antes} ${cb.style.display} ${run('rvTrivial')} ${lbl.textContent}`);
    run(`TRIV_MIN = 3; TRIV_SECS = 5; TRIV_WEEKS = 4; syncTrivialCheck()`);
    check(`${v} vuelve a > 0 → el check reaparece desmarcado`, cb.style.display === '' && cb.checked === false);
  }
  check('los campos de ajustes admiten 0', ['cfg-triv-min', 'cfg-triv-secs', 'cfg-triv-weeks'].every(id => new RegExp(`id="${id}" type="number" min="0"`).test(html))
    && /if \(v >= 0 && v <= max\)/.test(src));

  // ---------- página ----------
  check('el check está junto a Pending today y los ajustes existen', /id="rv-pending-label">Pending today<\/span>\s*<input type="checkbox" id="rv-trivial"/.test(html)
    && ['cfg-triv-min', 'cfg-triv-secs', 'cfg-triv-weeks'].every(id => html.includes(`id="${id}"`)));
  check('el check no se guarda: arranca apagado', /let rvTrivial = false;/.test(src) && !/setItem\([^)]*rvTrivial/.test(src));

  console.log(`\n${N - FAILS}/${N} PASS`);
  process.exit(FAILS ? 1 : 0);
})();
