// Scheduled ahead (Review): fila All en Pending today, escala de colores absoluta común
// (umbral de carga diaria, ×7 en Weekly) y errores de hoy/mañana como número.
// Ejecuta el código real de tsumevault.html contra un sql.js real y un DOM mínimo.
//
//     node tests/test_futureload.js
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
  constructor(tag) { this.tagName = tag; this.children = []; this.style = {}; this.dataset = {}; this.textContent = ''; this.title = ''; this.listeners = {}; this.id = ''; }
  set innerHTML(v) { this.children = []; this._html = v; }
  get innerHTML() { return this._html || ''; }
  appendChild(c) { this.children.push(c); c.parent = this; return c; }
  remove() { this.parent.children = this.parent.children.filter(x => x !== this); }
  setAttribute(k, v) { (this.attrs = this.attrs || {})[k] = String(v); }
  addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); }
  click() { (this.listeners.click || []).forEach(f => f()); }
}
// style.cssText se descompone para poder leer background/color.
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
  'rv-col', 'rv-count', 'rv-maturity', 'rv-mat-label', 'rv-mat-coverage', 'rv-mat-historic']) { byId[id] = document.createElement('div'); byId[id].id = id; }

(async () => {
  const SQL = await initSqlJs();
  const store = {};
  const ctx = { console, document, db: new SQL.Database(), changeSourceCalls: [], localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); } } };
  ctx.ctRow = () => false;   // la fila de conteo (js/counting.js) tiene sus pruebas en test_counting.py
  ctx.jdRow = () => false; ctx.jdShowCfg = () => { };   // josekis del día: test_joseki_daily.*
  ctx.rvFocusRow = () => false;   // la de Focus, en test_focus_review.py
  vm.createContext(ctx);
  const names = ['dbExec', 'dbQuery', 'dbQueryOne', 'createSchema', 'localDateStr', 'localCountReviewPending',
    'localGetFutureLoadWeekly', 'localGetFutureLoadDaily', 'localGetTodayTomorrowFails', 'futureLoadColor',
    'renderFutureLoad', 'renderGlobalPending', 'bylevelLoad', 'bylevelPick', 'localGetSourceLevels',
    'localGetMaturity', 'localGetMaturityAllSources', 'renderMaturity', 'refreshReviewMaturity',   // TVREQ-77
    'sourceGroupRank', 'sortSourcesByGroup', 'isRunFromReviewSource',
    'diffLabel', 'runItemCounts', 'localGetLastRunStatsAll', 'localRunCandidates', 'rvRunButton', 'localSourceRunDoneToday', 'runCandidateTitle', 'launchChapterRun', 'launchSourceReview'];   // Run desde Review: orden de filas (fuentes 'a'/'b' sin grupo → sin ▶)
  vm.runInContext(names.map(n => (src.includes('async function ' + n + '(') ? 'async ' : '') + fnSource(n)).join('\n\n'), ctx);
  vm.runInContext(src.match(/const SOURCE_GROUPS = \[[\s\S]*?\n\s*\];/)[0], ctx);
  vm.runInContext(src.match(/const CH_HAS_VISIBLE = [^\n]*/)[0], ctx);
  // Globales de la página (en la página son let; aquí var para poder cambiarlas desde el test).
  vm.runInContext(`var PCT_GREEN = 90, LOAD_THRESHOLD = 100, rvFutureLoadAll = false, rvFutureLoadMode = 'daily', currentSource = 'a', rvTrivial = false;
    async function changeSource(src, opts) { changeSourceCalls.push(src); await null; currentSource = src; }
    var BYLEVEL_KEY = 'bylevel_selections';
    var LL_SOURCES = new Set(['awesome_lessons', 'guo_juan']); function localLessonCandidates() { return []; } function llSourceStudiedToday() { return false; } function rvLessonButton() { return null; }   // 📖: tests/test_review_lesson.js
    var sourceReviewStarting = false, reviewCalls = []; async function startReview() { reviewCalls.push(currentSource + '|' + document.getElementById('rv-col').value); await null; }
    var startRunCalls = []; function startRun(o) { startRunCalls.push(o); }`, ctx);
  const run = c => vm.runInContext(c, ctx);
  ctx.createSchema();
  const d = n => `date('now','localtime','${n >= 0 ? '+' : ''}${n} days')`;
  // Fuentes a y b; las dos tienen un p1 (mismo problem_id).
  run(`
    dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('a',1,'A','a'),('b',2,'B','b')", []);
    dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (1,'a',1,1,1,'A1'),(2,'a',1,2,0,'A2 oculto'),(3,'b',2,1,1,'B1')", []);
    dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES " +
      "('a','p1',1,1,1,'x',0),('a','p2',1,1,2,'x',0),('a','p3',1,1,3,'x',0),('a','p4',1,1,4,'x',0),('a','p5',1,1,5,'x',1),('a','p6',1,2,1,'x',0)," +
      "('b','p1',2,3,1,'x',0),('b','p7',2,3,2,'x',0)", []);
  `);
  const sm2 = (s, p, n) => run(`dbExec("INSERT INTO sm2_state (source,problem_id,due_date,updated_at) VALUES ('${s}','${p}',${d(n)},'2026-01-01')", [])`);
  sm2('a', 'p1', -2); sm2('a', 'p2', 0); sm2('a', 'p3', 1); sm2('a', 'p4', 3); sm2('a', 'p5', 0); sm2('a', 'p6', 0);
  sm2('b', 'p1', 0); sm2('b', 'p7', 10);
  const att = (s, p, r, t) => run(`dbExec("INSERT INTO attempts (source,problem_id,run_id,result,created_at) VALUES ('${s}','${p}',1,'${r}','${t}')", [])`);
  att('a', 'p1', 'wrong', '2026-11-01T10:00:00Z');                                             // a.p1: último fallo
  att('b', 'p1', 'correct', '2026-11-02T10:00:00Z');                                           // b.p1: más reciente y correcto
  att('a', 'p2', 'wrong', '2026-10-01T10:00:00Z'); att('a', 'p2', 'correct', '2026-10-05T10:00:00Z'); // a.p2: último correcto
  att('a', 'p3', 'wrong', '2026-11-01T10:00:00Z');
  att('a', 'p5', 'wrong', '2026-11-01T10:00:00Z'); att('a', 'p6', 'wrong', '2026-11-01T10:00:00Z');   // excluidos

  // ── datos ──
  const daily = s => ctx.localGetFutureLoadDaily(s).map(x => x.n);
  const nz = arr => arr.map((n, i) => n ? i + ':' + n : null).filter(Boolean).join(' ');
  check('Daily a: backlog en hoy, oculto y capítulo no visible fuera', nz(daily('a')) === '0:2 1:1 3:1', nz(daily('a')));
  check('Daily b', nz(daily('b')) === '0:1 10:1', nz(daily('b')));
  check('Daily All (null) = suma a + b', nz(daily(null)) === '0:3 1:1 3:1 10:1', nz(daily(null)));
  const weekly = s => ctx.localGetFutureLoadWeekly(s).map(x => x.n);
  check('Weekly a', J(weekly('a')) === J([4]), J(weekly('a')));
  check('Weekly b', J(weekly('b')) === J([1, 1]), J(weekly('b')));
  check('Weekly All = suma a + b', J(weekly(null)) === J([5, 1]), J(weekly(null)));
  check('Fallos a: hoy 1 (p1; p2 acabó en acierto), mañana 1', J(ctx.localGetTodayTomorrowFails('a')) === J({ today: 1, tomorrow: 1 }), J(ctx.localGetTodayTomorrowFails('a')));
  check('Fallos b: hoy 0, mañana sin problemas → null', J(ctx.localGetTodayTomorrowFails('b')) === J({ today: 0, tomorrow: null }), J(ctx.localGetTodayTomorrowFails('b')));
  check('Fallos All: a.p1 sigue contando aunque b.p1 (mismo id) acertó después', J(ctx.localGetTodayTomorrowFails(null)) === J({ today: 1, tomorrow: 1 }), J(ctx.localGetTodayTomorrowFails(null)));
  check('Fallos son números enteros, no %', Number.isInteger(ctx.localGetTodayTomorrowFails(null).today));

  // ── escala de colores ──
  const C = ctx.futureLoadColor;
  check('Color: 0 → nada; <mitad → dorado apagado; ≥mitad → dorado; =umbral → dorado; >umbral → rojo',
    J([C(0, 100), C(49, 100), C(50, 100), C(100, 100), C(101, 100)]) === J([null, 'var(--gold-dim)', 'var(--gold)', 'var(--gold)', 'var(--accent)']));

  // ── render Daily ──
  const content = byId['rv-fl-content'];
  const cells = () => content.children[0].children;
  run(`LOAD_THRESHOLD = 2; rvFutureLoadMode = 'daily'`); ctx.renderFutureLoad();
  check('Daily a con umbral 2: hoy (2) dorado, mañana (1) dorado (≥ mitad)', cells()[0].style.background === 'var(--gold)' && cells()[1].style.background === 'var(--gold)', cells()[0].style.background);
  check('Daily a: hoy muestra "2" y "1✗"; tooltip con número', cells()[0].children.map(c => c.textContent).join('|') === '2|1✗' && /1 failed last time/.test(cells()[0].title), cells()[0].children.map(c => c.textContent).join('|'));
  check('Daily: día sin problemas en panel, sin línea de fallos en +2', cells()[2].style.background === 'var(--panel)' && cells()[2].children.length === 0);
  run(`LOAD_THRESHOLD = 1`); ctx.renderFutureLoad();
  check('Daily a con umbral 1: hoy (2) rojo', cells()[0].style.background === 'var(--accent)');
  run(`currentSource = 'b'; LOAD_THRESHOLD = 1`); ctx.renderFutureLoad();
  check('Daily b: hoy muestra "0✗" (cero fallos se ve) y mismo umbral que a: 1 → dorado', cells()[0].children[1].textContent === '0✗' && cells()[0].style.background === 'var(--gold)');
  run(`currentSource = 'a'`);

  // ── render Weekly: umbral ×7 ──
  run(`rvFutureLoadMode = 'weekly'; LOAD_THRESHOLD = 1`); ctx.renderFutureLoad();
  const bar = row => row.children[1].children[0];
  check('Weekly a con umbral 1 (×7=7): 4 → dorado (≥3.5)', bar(content.children[0]).style.background === 'var(--gold)', bar(content.children[0]).style.background);
  run(`LOAD_THRESHOLD = 2`); ctx.renderFutureLoad();
  check('Weekly a con umbral 2 (×7=14): 4 → dorado apagado', bar(content.children[0]).style.background === 'var(--gold-dim)');

  // ── fila All ──
  run(`rvFutureLoadMode = 'daily'; LOAD_THRESHOLD = 100`);
  ctx.renderGlobalPending(); ctx.renderFutureLoad();
  const rows = () => byId['rv-global-pending'].children;
  check('Pending today: All primera fila con el total (3)', rows()[0].children[0].textContent === 'All' && rows()[0].children[1].textContent === '3 pending', rows()[0].children[1].textContent);
  check('Sin All activo: resaltada la fuente actual, no All', rows()[0].children[0].style.color === 'var(--dim)' && rows()[1].children[0].style.color === 'var(--gold)');
  check('Etiqueta sin All', byId['rv-fl-label'].textContent === 'Scheduled ahead');
  rows()[0].children[0].click();
  check('Tocar All: rvFutureLoadAll, All resaltada y fuente apagada', run('rvFutureLoadAll') === true && rows()[0].children[0].style.color === 'var(--gold)' && rows()[1].children[0].style.color === 'var(--dim)');
  check('Tocar All: Scheduled ahead suma todas (hoy 3, 1✗) y etiqueta · All', cells()[0].children.map(c => c.textContent).join('|') === '3|1✗' && byId['rv-fl-label'].textContent === 'Scheduled ahead · All');
  check('Tocar All no cambia la fuente actual', run('currentSource') === 'a' && ctx.changeSourceCalls.length === 0);
  rows()[1].children[0].click();
  check('Tocar la fuente actual con All activo vuelve a la vista por fuente', run('rvFutureLoadAll') === false && String(cells()[0].children[0].textContent) === '2' && ctx.changeSourceCalls.length === 0);
  rows()[0].children[0].click(); rows()[2].children[0].click();
  check('Tocar otra fuente cambia de fuente (changeSource)', J(ctx.changeSourceCalls) === J(['b']));

  // ── TVREQ-77: madurez (Coverage / Mastery) por fuente y en «All» ──
  // a: 4 visibles (p5 oculto, p6 en capítulo no visible), 3 vistos, 0 dominados (p2: 1 de 2 < 80 %)
  // b: 2 visibles, 1 visto (p1 correcto) → 1 dominado. All: 6 visibles, 4 vistos, 1 dominado.
  const mat = () => [byId['rv-mat-coverage'].textContent, byId['rv-mat-historic'].textContent].join(' | ');
  byId['rv-col'].value = '';
  run(`rvFutureLoadAll = false; currentSource = 'a'`); ctx.refreshReviewMaturity();
  check('(77) fuente a: Coverage 75% · 3, Mastery 0% · 0', mat() === '75% · 3 | 0% · 0', mat());
  check('(77) etiqueta sin All', byId['rv-mat-label'].textContent === 'Source maturity');
  check('(77) tooltips con el total de visibles', byId['rv-mat-coverage'].title === '3 of 4 visible problems seen' && byId['rv-mat-historic'].title === '0 of 4 visible problems mastered', byId['rv-mat-coverage'].title);
  run(`currentSource = 'b'`); ctx.refreshReviewMaturity();
  check('(77) Mastery sobre VISIBLES: b = 1 de 2 → 50% (sobre vistos sería 100%)', mat() === '50% · 1 | 50% · 1', mat());
  run(`currentSource = 'a'`);
  ctx.renderGlobalPending(); byId['rv-global-pending'].children[0].children[0].click();
  check('(77) tocar All: madurez suma todas las fuentes, ponderada (67% · 4 | 17% · 1; la media de % daría 63% / 25%)', mat() === '67% · 4 | 17% · 1', mat());
  check('(77) etiqueta · All', byId['rv-mat-label'].textContent === 'Source maturity · All');
  check('(77) All: tooltip con el total de todas las fuentes', byId['rv-mat-coverage'].title === '4 of 6 visible problems seen');
  byId['rv-col'].value = '1'; ctx.refreshReviewMaturity();
  check('(77) All ignora el filtro Collection', mat() === '67% · 4 | 17% · 1', mat());
  byId['rv-col'].value = '99'; ctx.refreshReviewMaturity();
  check('(77) anti-vacío: All con una colección inexistente sigue mostrando todo', mat() === '67% · 4 | 17% · 1' && byId['rv-maturity'].style.display === '', mat());
  run(`rvFutureLoadAll = false`); ctx.refreshReviewMaturity();
  check('(77) anti-vacío: por fuente esa colección sí filtra (sin problemas → bloque oculto)', byId['rv-maturity'].style.display === 'none');
  byId['rv-col'].value = '';
  ctx.renderGlobalPending(); byId['rv-global-pending'].children[0].children[0].click(); byId['rv-global-pending'].children[1].children[0].click();
  check('(77) volver a la fuente actual: madurez otra vez de la fuente', mat() === '75% · 3 | 0% · 0' && byId['rv-mat-label'].textContent === 'Source maturity', mat());

  // ── Run desde Review: ▶ en la fila de una fuente pura ──
  run(`
    dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('tsumego_hero',5,'Col TH','t'),('guo_juan',6,'Col GJ','g')", []);
    dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name,diff_avg) VALUES (10,'tsumego_hero',5,1,1,'TH1',400),(11,'guo_juan',6,1,1,'GJ1',400)", []);
    dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES ('tsumego_hero','t1',5,10,1,'x',0),('guo_juan','g1',6,11,1,'x',0)", []);
  `);
  sm2('tsumego_hero', 't1', 5); sm2('guo_juan', 'g1', 5);
  run(`rvFutureLoadAll = false; changeSourceCalls.length = 0`);
  ctx.renderGlobalPending();
  const rowNames = () => [...rows()].map(r => r.children[0].textContent);
  check('Run desde Review: filas All, puras, lecciones y sin grupo', J(rowNames()) === J(['All', 'tsumego_hero', 'guo_juan', 'a', 'b']), J(rowNames()));
  const thRow = rows()[1], btn = thRow.children[2];
  check('Run desde Review: la fuente pura con candidato lleva ▶ con tooltip y conserva el contador',
    btn && btn.textContent === '▶ 1' && btn.title === '1 capítulo por trabajar (1 sin intentar · 0 flojos)\nSiguiente: Col TH · TH1 · 17k · sin intentar' &&   // RC1: ▶ N
    thRow.children[3].textContent === '✓ done', btn && btn.title);
  check('Run desde Review: una fuente de lecciones no lleva ▶', rows()[2].children[2].textContent === '✓ done' && rows()[2].children.length === 3);
  ((btn && btn.listeners.click) || []).forEach(f => f({ stopPropagation() { } }));
  await new Promise(r => setTimeout(r, 0));
  check('Run desde Review: ▶ cambia de fuente y lanza el Run del capítulo',
    J(ctx.changeSourceCalls) === J(['tsumego_hero']) && run('startRunCalls.length') === 1 && run('startRunCalls[0].chapter_id') === 10 && run('startRunCalls[0].type') === 'chapter', J(ctx.changeSourceCalls));
  run(`dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,closed_at) VALUES (900,'tsumego_hero',5,10,'chapter','closed',1,1,'2026-01-01T00:00:00Z',?)", [new Date().toISOString()])`);
  run(`dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (900,'tsumego_hero','t1',0,'wrong')", [])`);
  ctx.renderGlobalPending();
  const doneBtn = rows()[1].children[2];
  check('Run desde Review: tras un Run completado hoy (aunque flojo) el ▶ queda atenuado e inactivo, con tooltip',
    !!doneBtn && doneBtn.textContent === '▶ 1' && doneBtn.title === 'Run de hoy hecho · 1 capítulo por trabajar (0 sin intentar · 1 flojo)' && doneBtn.style.opacity === '.4' && !(doneBtn.listeners.click || []).length && doneBtn.attrs['aria-disabled'] === 'true'
    && rows()[1].children[3].textContent === '✓ done', doneBtn && doneBtn.title);
  run(`startRunCalls.length = 0`); ((doneBtn && doneBtn.listeners.click) || []).forEach(f => f({ stopPropagation() { } }));
  check('Run desde Review: pulsar el ▶ atenuado no lanza nada', run('startRunCalls.length') === 0);

  // ── «N pending»: columnas alineadas y lanza el review de esa fuente ──
  const cells3 = () => [...rows()].map(r => r.children[r.children.length - 1]);
  check('Columnas: todos los contadores en la 4.ª, el ▶ en la 3.ª y el nivel en la 2.ª', cells3().length === 5 && cells3().every(c => c.style['grid-column'] === '4') && rows()[1].children[2].style['grid-column'] === '3' && rows()[1].children[1].style['grid-column'] === '2');
  const tap = async (c, times = 1) => { for (let i = 0; i < times; i++) (c.listeners.click || []).forEach(f => f({ stopPropagation() { } })); await new Promise(r => setTimeout(r, 5)); };
  run(`currentSource = 'a'; rvFutureLoadAll = false; changeSourceCalls.length = 0`); byId['rv-col'].value = '1';
  ctx.renderGlobalPending();
  check('(no vacío) b tiene pendientes y tsumego_hero no', /pending/.test(cells3()[4].textContent) && cells3()[1].textContent === '✓ done');
  await tap(cells3()[4], 2);
  check('Tocar «N pending» de otra fuente: la selecciona y empieza UN review de ella, sin filtro de colección', J(ctx.changeSourceCalls) === J(['b']) && J(run('reviewCalls')) === J(['b|']), J(run('reviewCalls')));
  run(`reviewCalls.length = 0; changeSourceCalls.length = 0; currentSource = 'a'; rvFutureLoadAll = true`); byId['rv-col'].value = '1'; ctx.renderGlobalPending();
  await tap(cells3()[3]);
  check('Tocar «N pending» de la fuente actual: review completo sin cambiar de fuente', J(run('reviewCalls')) === J(['a|']) && !ctx.changeSourceCalls.length && run('rvFutureLoadAll') === false);
  run(`reviewCalls.length = 0`); await tap(cells3()[1]); await tap(cells3()[0]);
  check('«✓ done» y el total de All no lanzan nada', run('reviewCalls.length') === 0);

  // ── nivel «Up to level» de By Level en la fila de cada fuente ──
  run(`dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name,diff_avg) VALUES (12,'tsumego_hero',5,2,0,'TH2',900),(13,'tsumego_hero',5,3,0,'TH3',1250)", [])`);
  const lvlOf = saved => {
    if (saved === undefined) delete store.bylevel_selections; else store.bylevel_selections = JSON.stringify({ tsumego_hero: saved });
    ctx.renderGlobalPending(); return rows()[1].children[1].textContent;
  };
  check('Nivel: sin elegir, el más difícil de la fuente', lvlOf(undefined) === run('diffLabel(1250)'), lvlOf(undefined));
  check('Nivel: el elegido en By Level', lvlOf(900) === '12k' && rows()[1].children[1].title === 'Up to level (By Level)', lvlOf(900));
  check('Nivel: el guardado ya no existe pero sí su escalón', lvlOf(1280) === run('diffLabel(1250)') && lvlOf(1210) === run('diffLabel(1250)'));
  check('Nivel: el guardado ya no existe → el inmediatamente más fácil, no el primero', lvlOf(1100) === '12k', lvlOf(1100));
  check('Nivel: guardado por debajo de todos → el más fácil', lvlOf(100) === '17k', lvlOf(100));
  check('Nivel: fuente sin dificultades → celda vacía y sin tooltip', rows()[3].children[0].textContent === 'a' && rows()[3].children[1].textContent === '' && !rows()[3].children[1].title);
  check('Nivel: la fila All no lleva', rows()[0].children.length === 2);

  // ── cableado en la página ──
  check('By Level usa el mismo cálculo y, al cambiar el nivel, repinta Review', /bylevelPick\(levels, selections\[source\]\)/.test(fnSource('renderByLevel')) && /renderGlobalPending\(\)/.test(fnSource('renderByLevel')));
  check('changeSource resetea rvFutureLoadAll (también desde el desplegable)', /rvFutureLoadAll = false/.test(fnSource('changeSource')));
  check('rvFutureLoadAll declarada antes de renderGlobalPending (sin zona muerta)', src.indexOf('let rvFutureLoadAll') > 0 && src.indexOf('let rvFutureLoadAll') < src.indexOf('function renderGlobalPending('));
  check('Run desde Review: endRun repinta Pending today (el ▶ desaparece sin cambiar de pestaña)', /renderGlobalPending\(\)/.test(fnSource('endRun')));
  check('Ya no queda el % de fallos', !/localGetTodayTomorrowFailRate|pctVal|todayPct/.test(src));
  check('⚙ tiene el umbral de carga y se guarda en localStorage', /id="cfg-load-threshold"/.test(html) && /localStorage\.setItem\(LOAD_THRESHOLD_KEY/.test(src));

  console.log(FAILS ? `RESULTADO FUTURELOAD: ${FAILS} FAIL de ${N}` : `${N}/${N} PASS\nRESULTADO FUTURELOAD: TODO OK`);
  process.exit(FAILS ? 1 : 0);
})();
