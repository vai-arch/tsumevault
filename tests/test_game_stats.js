#!/usr/bin/env node
/* ES2–ES4 (docs/WORKPLAN_PARTIDAS.md, sección 10): js/game_stats.js — el bloque «Rendimiento».
 *     node tests/test_game_stats.js      (sql.js en tests/node_modules) */
'use strict';
process.env.TZ = 'Europe/Paris';
const fs = require('fs'), path = require('path'), vm = require('vm');
const initSqlJs = require('sql.js');
const ROOT = path.join(__dirname, '..'), rd = f => fs.readFileSync(path.join(ROOT, f), 'utf8').replace(/\r\n/g, '\n');
const html = rd('tsumevault.html'), J = JSON.stringify, fails = [];
function check(name, cond, extra = '') { console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : '  ' + String(extra).slice(0, 500))); if (!cond) fails.push(name); }
function grab(sig) { const a = html.indexOf('    ' + sig); return html.slice(a, html.indexOf('\n    }\n', a) + 6); }
class El {
  constructor(t) { this.tag = t; this.style = {}; this.dataset = {}; this.children = []; this._t = ''; this.on = {}; this.at = {}; this.clientWidth = 350; this.scrollLeft = 0; }
  appendChild(c) { this.children.push(c); return c; } addEventListener(k, f) { this.on[k] = f; } setAttribute(k, v) { this.at[k] = v; } getBoundingClientRect() { return { left: 0 }; }
  set textContent(v) { this._t = String(v); this.children = []; } get textContent() { return this._t + this.children.map(c => c.textContent).join(''); }
  all(f) { return (f(this) ? [this] : []).concat(...this.children.map(c => c.all(f))); }
}
(async () => {
  const SQL = await initSqlJs(), store = {}, calls = [], net = {}, opened = []; let root = new El('div');
  const ctx = { console, setTimeout, clearTimeout, Promise, JSON, Math, Date, Map, Set, URL, encodeURIComponent, AbortSignal: { timeout: () => undefined },
    localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: k => { delete store[k]; } }, navigator: { userAgent: 'node' },
    matchMedia: () => ({ matches: false, addEventListener() { } }), Audio: function () { }, Image: function () { }, innerWidth: 400,
    document: { createElement: t => new El(t), createElementNS: (_, t) => new El(t), getElementById: id => root.all(e => e.id === id)[0] || null, getElementsByTagName: () => [{ src: 'wgo/wgo.min.js' }], querySelectorAll: () => [], querySelector: () => null, addEventListener() { }, body: new El('body') },
    fetch: async (url) => { const u = String(url).replace(/^https?:\/\/[^/]+/, ''); calls.push(u); const r = net[u.split('?')[0]]; return r === undefined ? { ok: false, status: 404, json: async () => ({}) } : { ok: true, status: 200, json: async () => r }; } };
  ctx.window = ctx; ctx.self = ctx; vm.createContext(ctx);
  const run = c => vm.runInContext(c, ctx);
  for (const f of ['wgo/wgo.min.js', 'js/board_core.js', 'js/ai_pure.js', 'js/my_games.js', 'js/review_mistakes.js', 'js/game_stats.js']) vm.runInContext(rd(f), ctx, { filename: f });
  run('var db = null;'); for (const s of ['function dbExec(', 'function dbQuery(', 'function dbQueryOne(', 'function createSchema(', 'function getSyncMeta(', 'function setSyncMeta(']) run(grab(s));
  ctx.__op = opened; run('mgReview = (c) => __op.push(c.id);');
  ctx.db = new SQL.Database(); run('createSchema()');
  const ddl = [...html.matchAll(/CREATE TABLE IF NOT EXISTS game_metrics \([^;']*\)/g)].map(m => m[0]);
  check('la tabla se crea igual en una instalación nueva y en una existente', ddl.length === 2 && ddl[0] === ddl[1]);
  check('el service worker guarda js/game_stats.js', rd('sw.js').includes("'/tsumevault/js/game_stats.js'"));

  // ── de la partida a los números ──
  const M = (o) => Object.assign({ n: 60, acc: 50, all: 1.8, loss: [1, 2, 3], cnt: [25, 25, 10], bl: 3, rep: 12 }, o), sg = (n, tt) => '(;SZ[19]' + Array.from({ length: n }, (_, i) => `;${'BW'[i % 2]}[aa]${tt && i % 2 === 0 ? `TT[${tt}]` : ''}`).join('') + ')';
  ctx.__ai = [{ uuid: 'a', played_at: '2026-12-01', ai_level: 'katago:rank_8k', my_color: 'B', handicap: 0, sgf: sg(120, 6) }, { uuid: 'h', played_at: '2026-12-02', ai_level: 'human:local', my_color: 'B', handicap: 0, sgf: sg(120) },
    { uuid: 'b', played_at: '2026-12-03', ai_level: 'gnugo:10', my_color: 'W', handicap: -3, sgf: sg(120) }];
  ctx.__m = { a: M(), h: M() };
  let r = run('gsFromAi(__ai, __m)');
  check('IA: números, segundos míos y sin las de otra persona', J(r[0]) === J({ id: 'a', at: '2026-12-01', kind: 'even', moves: 120, pc: true, acc: 50, la: 1.8, l0: 1, l1: 2, l2: 3, bl: 5, bn: 3, rp: 4, s: 6 }) && r.length === 2, J(r));
  check('sin análisis del PC ni tiempos: vacío, no cero; handicap dado', J(r[1]) === J({ id: 'b', at: '2026-12-03', kind: 'give', moves: 120, pc: false, acc: null, la: null, l0: null, l1: null, l2: null, bl: null, bn: null, rp: null, s: null }), J(r[1]));
  ctx.__fx = [{ id: 'fox:1', played_at: 'x', my_color: 'W', handicap: 1, moves: 200, duration_s: 1500 }, { id: 'fox:2', played_at: 'x', my_color: 'W', handicap: 2, moves: 200, duration_s: null }, { id: 'fox:3', played_at: 'x', my_color: 'B', handicap: 2, moves: 200 }, { id: 'fox:4', played_at: 'x', my_color: 'W', handicap: 0, moves: 200 }]; ctx.__m2 = { 'fox:1': M({ cnt: [25, 47, 9] }) };
  r = run('gsFromServer(__fx, __m2)');
  check('Fox: handicap 1 es igualada; con 2, doy con blancas y recibo con negras; segundos entre todas las jugadas', r.map(e => e.kind).join() === 'even,give,get,even' && r[0].s === 7.5 && r[1].s === null, J(r));
  check('una fase con menos de 10 jugadas mías no cuenta', r[0].l1 === 2 && r[0].l2 === null);
  const E = (i, o) => Object.assign({ id: 'p' + i, at: '2026-11-' + String(i).padStart(2, '0'), kind: ['give', 'get', 'even'][i % 3], moves: 200, pc: true, acc: 50, la: 1, l0: 1, l1: 1, l2: 1, bl: 4, rp: 2, s: 5 }, o);
  ctx.__e = [E(3), E(1), E(2), E(4, { moves: 49 }), E(5, { moves: 50 })];
  // ── una sola partida (desplegable del histórico) ──
  ctx.__g = Array.from({ length: 12 }, (_, i) => E(i + 1, { la: i < 2 ? 100 : 2, bn: i < 2 ? 90 : i % 2, kind: i % 2 ? 'get' : 'even' }));
  run(`gsSetPrefs({ filter: 'give' })`);
  let av = run('gsAverages(__g)');
  check('medias: las últimas 10, con todos los handicaps aunque Rendimiento esté filtrado', av.la === 2 && av.bn === 0.5 && run('gsPrefs().filter') === 'give', J(av));
  run(`gsSetPrefs({ filter: 'all' })`);
  ctx.__one = E(1, { acc: 71.26, la: 3.4, l2: null, bn: 4, rp: null, s: 12.34 });
  r = run('gsGameRows(__one, gsAverages(__g), false)');
  check('filas: errores graves en número, y sin las métricas que la partida no tiene', J(r.map(x => [x.label, x.value, x.avg])) === J([['Accuracy', '71.3', '50.0'], ['Pérdida por jugada', '3.40', '2.00'],
    ['Pérdida en apertura', '1.00', '1.00'], ['Pérdida en medio juego', '1.00', '1.00'], ['Errores graves', '4', '0.5'], ['Segundos por jugada', '12.3', '5.0']]), J(r));
  check('filas: el tooltip de errores graves no habla de «por 100»', !/100/.test(r[4].tip) && /12 puntos/.test(r[4].tip), r[4].tip);
  check('filas: en Fox los segundos son de los dos; sin medias, un guion', run('gsGameRows(__one, gsAverages([]), true)').pop().label === 'Segundos (los dos)' && run('gsGameRows(__one, gsAverages([]), true)')[0].avg === '–');
  const ids = (f) => run(`gsPick(__e, '${f}')`).map(e => e.id).join();
  check('de antigua a reciente, sin las de menos de 50 jugadas, y filtros', ids('all') === 'p1,p2,p3,p5' && ids('even') === 'p2,p5' && ids('get') === 'p1' && ids('give') === 'p3', [ids('all'), ids('even'), ids('get'), ids('give')]);

  // ── medias ──
  const cmp = (v) => { ctx.__l = v.map((x, i) => E(i + 1, { acc: x })); return run("gsCompare(__l, 'acc')"); }, seq = (n, f) => Array.from({ length: n }, (_, i) => f(i));
  r = cmp([99, 99, ...seq(10, i => 40 + i % 2), ...seq(10, i => 50 + i % 2)]);
  check('últimas 10 frente a las 10 anteriores; las más viejas, fuera', r.n === 10 && r.n0 === 10 && r.avg === 50.5 && r.avg0 === 40.5 && r.diff === 10 && r.clear, J(r));
  r = cmp([...seq(10, i => i % 2 ? 30 : 70), ...seq(10, i => i % 2 ? 35 : 75)]); check('mucha variación y poco cambio: no es claro', r.diff === 5 && !r.clear, J(r));
  r = cmp([...seq(10, i => 99), ...seq(10, i => null), ...seq(10, i => i < 4 ? null : 60)]); check('las tandas son de partidas: la que no tiene el dato no trae otra más vieja', r.n === 6 && r.n0 === 0 && r.diff === null && r.avg0 === null);
  r = cmp([10, 10, 10, 10, ...seq(10, () => 90)]); check('con 4 anteriores hay diferencia, pero no se da por clara', r.n0 === 4 && r.diff === 80 && !r.clear);
  r = cmp([...seq(5, () => 10), ...seq(10, () => 90)]); check('con 5 ya se puede', r.n0 === 5 && r.clear);
  r = cmp([...seq(10, () => 50), ...seq(10, () => 50)]); check('iguales: cambio 0 y no claro', r.diff === 0 && !r.clear);
  ctx.__l = [...seq(15, i => E(i + 1, { s: 5 })), ...seq(6, i => E(i + 16, { pc: false, acc: null, s: 50 }))]; r = run("gsCompare(__l, 's')"); check('los segundos, de las mismas partidas que lo demás', r.avg === 5 && r.n === 10 && r.n0 === 5, J(r));
  ctx.__l = ctx.__l.map(e => Object.assign({}, e, { pc: false })); check('sin ninguna analizada, los segundos de todas', run("gsCompare(__l, 's').n0") === 10);
  const dt = (...a) => { ctx.__w = a.map(at => ({ at })); return run('gsDates(__w)'); };
  check('fechas: mismo mes, dos meses, un día, dos años y nada', dt('2026-12-03T12:00:00Z', '2026-12-17T12:00:00Z') === '3–17 dic' && dt('2026-11-28', '2026-12-08') === '28 nov – 8 dic' && dt('2026-12-17') === '17 dic' && dt('2026-12-28', '2027-01-03') === '28 dic 26 – 3 ene 27' && dt() === '');
  check('sin partidas', J(run("gsCompare([], 'acc')")) === J({ n: 0, avg: null, n0: 0, avg0: null, diff: null, clear: false }));
  ctx.__l = seq(12, i => E(i + 1, { acc: i === 2 ? null : i * 10 })); r = run("gsSeries(__l, 'acc')");
  check('gráfica: salta las que no tienen el dato; media desde la quinta y de 10 como mucho', r.length === 11 && r[3].avg === null && r[4].avg === (0 + 10 + 30 + 40 + 50) / 5 && r[10].avg === (10 + 30 + 40 + 50 + 60 + 70 + 80 + 90 + 100 + 110) / 10, J(r.map(x => x.avg)));
  const tk = (a, b) => J(run(`gsTicks(${a}, ${b})`));
  check('eje con números redondos que abarcan los datos', tk(37, 62) === '[30,40,50,60,70]' && tk(0.4, 2.3) === '[0,0.5,1,1.5,2,2.5]' && tk(5, 5) === '[4,4.5,5,5.5,6]' && tk(0, 4) === '[0,1,2,3,4]', [tk(37, 62), tk(0.4, 2.3), tk(5, 5), tk(0, 4)]);

  // ── nivel parecido (docs/REFERENCIA_NIVELES.md) ──
  const md = rd('docs/REFERENCIA_NIVELES.md').split('## Media\n')[0].split('\n').filter(l => /^\| (\d+[kd]|Pro|Top pro) /.test(l)).map(l => l.split('|').slice(2, 6).map(x => +x.trim().replace(',', '.')));
  const ref = run('GS_REF'), K = ['la', 'l0', 'l1', 'l2'];
  check('la tabla del código es la del documento, y siempre baja', md.length === 26 && run('GS_RANKS.length') === 26 && K.every((k, j) => ref[k].length === 26 && ref[k].every((v, i) => Math.abs(v - md[i][j]) < 0.0051 && (!i || v <= ref[k][i - 1]))));
  const pos = (id, x) => run(`gsRankPos('${id}', ${x})`), nm = (id, x) => run(`gsRankName(gsRankPos('${id}', ${x}))`);
  check('posición: exacta, entre dos, tramo plano por su centro y fuera', pos('l0', 2.37) === 0 && Math.abs(pos('l0', 2.275) - 0.5) < 1e-9 && pos('la', 3.62) === 3.5 && pos('la', 9) === -1 && pos('la', 0.1) === 26);
  check('nombres', nm('l0', 1.85) === '12k' && nm('l2', 4.63) === '14k' && nm('la', 0.8) === '9d' && nm('la', 0.57) === 'pro' && nm('la', 9) === 'menos de 15k' && nm('la', 0.1) === 'élite', [nm('l0', 1.85), nm('l2', 4.63), nm('la', 0.8)]);
  const lv = (v, o) => { ctx.__l = v.map((x, i) => E(i + 1, Object.assign({ l0: x }, o))); return run("gsLevel(__l, 'l0')"); };
  check('mediana, no media: una partida desastrosa no hunde el nivel', lv([1.85, 1.85, 1.85, 1.85, 1.85, 1.85, 9]).name === '12k');
  r = lv([1.5, 1.7, 1.85, 2.0, 2.2]); check('con su margen a cada lado', r.name === '12k' && r.lo === '13k' && r.hi === '9k' && r.n === 5, J(r));
  check('menos de 5: no se dice', lv([1.85, 1.85, 1.85, 1.85]).name === null); check('las de menos de 100 jugadas no valen', lv(seq(8, () => 1.85), { moves: 99 }).n === 0);
  check('números de antes del cambio de cortes: no se comparan', lv(seq(8, () => 1.85), { la: null }).n === 0);
  r = lv([...seq(5, () => 2.37), ...seq(10, () => 1.21)]); check('solo las 10 últimas', r.n === 10 && r.name === '1k', J(r));

  // ── pintura ──
  const list = seq(24, i => E(i + 1, { acc: i < 14 ? 40 + i % 3 : 55 + i % 3, l0: i < 14 ? 1 + i % 2 / 10 : 2 + i % 2 / 10, l1: i % 5, s: i < 14 ? 5 + i % 2 / 10 : 9 + i % 2 / 10, kind: 'even' })); ctx.__list = list; ctx.__cards = list.map(e => ({ id: e.id }));
  const paint = (shared = false, l = '__list') => { root = new El('div'); ctx.__root = root; run(`gsRender(__root, ${l}, __cards, ${shared})`); return root; };
  const row = (id) => root.all(e => e.dataset.gsRow === id)[0], cell = (id, k) => row(id).children[k];
  paint();
  const head = () => root.all(e => e.tag === 'tr')[0];
  check('cabecera: las fechas en el tooltip', head().children.map(t => t.title || '').join('|') === '|15–24 nov|5–14 nov|', head().children.map(t => t.title));
  head().on.click(); check('y al tocarla, a la vista', head().textContent === 'Últimas 1015–24 novAntes5–14 novCambio', head().textContent); head().on.click();
  check('medias: cabecera sin fechas, ocho filas y cuántas partidas', root.textContent.includes('RendimientoTodasIgualadasReciboDoyGráficaÚltimas 10AntesCambio') && root.all(e => e.dataset.gsRow).length === 8 && root.textContent.endsWith('24 partidas, 24 con el análisis del PC (✓✓)'), root.textContent);
  check('Accuracy que sube: verde', cell('acc', 3).textContent.startsWith('+15') && cell('acc', 3).style.cssText.includes('--ok-bright') && cell('acc', 3).title === 'Mejora clara', cell('acc', 3).textContent);
  check('perder más puntos: rojo', cell('l0', 3).textContent === '+1.00' && cell('l0', 3).style.cssText.includes('--accent'));
  check('cambio pequeño: gris', cell('l1', 3).style.cssText.includes('--dim2') && cell('l1', 3).title.startsWith('Dentro de lo que'));
  check('sin cambio: =', cell('l2', 3).textContent === '=');
  check('los segundos nunca llevan color', cell('s', 3).textContent === '+4.1' && cell('s', 3).style.cssText.includes('--dim2'), cell('s', 3).textContent);
  check('en Fox se avisa de que los segundos son de los dos', paint(true) && cell('s', 0).textContent === 'Segundos (los dos)' && row('s').title.includes('del rival'));
  const LV = (id) => root.all(e => e.dataset.gsLevel === id)[0].children.map(c => c.textContent).join('|');
  paint(false); check('contra la IA no sale el nivel', !root.all(e => e.id === 'gs-levels').length);
  ctx.__lvl = seq(10, i => E(i + 1, { la: 3.4 + i / 20, l0: 1.85, l1: null, l2: i < 3 ? 4 : null })); paint(true, '__lvl');
  check('nivel por fase, con margen o lo que falta', LV('la').startsWith('Toda la partida|12k|entre 1') && LV('l0') === 'Apertura|12k|10 partidas' && LV('l1') === 'Medio juego|–|faltan partidas (0 de 5)' && LV('l2') === 'Final|–|faltan partidas (3 de 5)', [LV('la'), LV('l0'), LV('l1'), LV('l2')].join(' // '));
  paint(true);
  row('l1').on.click();
  const pref = () => JSON.parse(store.play_stats_rend);
  check('tocar una fila abre su gráfica y se recuerda', pref().view === 'chart' && pref().metric === 'l1' && root.all(e => e.tag === 'circle').length === 24 && root.all(e => e.tag === 'polyline')[0].at.points.split(' ').length === 20);
  const svg = () => root.all(e => e.tag === 'svg' && e.on.click)[0], info = () => root.all(e => e.id === 'gs-info')[0];
  const c5 = +root.all(e => e.tag === 'circle')[5].at.cx; svg().on.click({ clientX: c5 + 3 });
  check('tocar cerca de un punto dice qué partida es', info().textContent.startsWith('2026-11-06: 0.00 · media'), info().textContent);
  info().all(e => e.tag === 'button')[0].on.click(); check('y la abre', J(opened) === '["p6"]');
  const sel = root.all(e => e.id === 'gs-metric')[0]; sel.value = 'bl'; sel.on.change(); check('cambiar de métrica', pref().metric === 'bl' && info().textContent.includes('mejor cuanto más bajo'));
  root.all(e => e.id === 'gs-view')[0].on.click(); check('el botón vuelve a las medias', pref().view === 'avg' && root.all(e => e.dataset.gsRow).length === 8);
  root.all(e => e.tag === 'button' && e.textContent === 'Recibo')[0].on.click(); check('filtro sin partidas: lo dice y no falla', pref().filter === 'get' && root.textContent.includes('Aún no hay partidas analizadas en el PC') && root.textContent.includes('0 partidas'));
  root.all(e => e.id === 'gs-view')[0].on.click(); check('gráfica sin datos', root.textContent.includes('Aún no hay partidas con este dato'));
  store.play_stats_rend = J({ view: 'chart', metric: 'acc' }); ctx.__one = [E(1)]; paint(false, '__one'); check('una sola partida: un punto, sin línea', root.all(e => e.tag === 'circle').length === 1 && root.all(e => e.tag === 'polyline').length === 0 && !/NaN/.test(J(root.all(e => e.tag === 'circle')[0].at)));
  store.play_stats_rend = J({ filter: 'hc' }); check('el filtro antiguo de handicap pasa a todas', run('gsPrefs().filter') === 'all');
  ctx.__rd = seq(20, i => E(i + 1, { s: i < 10 ? 6.46 : 5.84 })); paint(false, '__rd'); check('la resta cuadra con lo que se ve: 5.8 − 6.5 = −0.7', cell('s', 1).textContent === '5.8' && cell('s', 2).textContent === '6.5' && cell('s', 3).textContent === '−0.7', cell('s', 3).textContent);
  store.play_stats_rend = '{rota'; ctx.__few = [...seq(13, i => E(i + 1)), E(20, { moves: 12 })]; paint(false, '__few'); check('ajustes ilegibles: los de fábrica; pocas partidas y cortas, dicho', root.textContent.includes('Todavía pocas partidas analizadas: 10 frente a 3') && root.textContent.endsWith('sin contar 1 de menos de 50 jugadas'), root.textContent);
  const box = root.all(e => e.id === 'gs-box')[0]; box.open = false; box.on.toggle(); paint(); check('plegado: se recuerda', root.all(e => e.id === 'gs-box')[0].open === false);

  // ── sincronización ──
  ctx.__cu = {}; await run('syncGameMetrics(__cu)'); check('servidor antiguo: nada', J(ctx.__cu) === '{}' && calls.length === 1);
  net['/sync/game_metrics/pull'] = { game_metrics: [{ id: 'a', data: J(M()), server_at: '2026-12-17T10:00:00Z' }, { id: 'b', data: 'x', server_at: '2026-12-17T11:00:00Z' }] };
  await run('syncGameMetrics(__cu)'); check('baja, avanza el cursor y una fila ilegible no estorba', ctx.__cu.last_game_metrics_sync === '2026-12-17T11:00:00Z' && J(run('localMetrics()')) === J({ a: M() }));
  run("setSyncMeta('last_game_metrics_sync', '2026-12-17T11:00:00Z')"); net['/sync/game_metrics/pull'] = { game_metrics: [{ id: 'a', data: J(M({ acc: 61 })), server_at: '2026-12-18T10:00:00Z' }] };
  await run('syncGameMetrics(__cu)'); check('la siguiente pide solo lo nuevo, y lo recalculado sustituye', calls[2].endsWith('since=' + encodeURIComponent('2026-12-17T11:00:00Z')) && run('localMetrics()').a.acc === 61, calls[2]);
  run("dbExec('DELETE FROM game_metrics')"); await run('syncGameMetrics({})'); check('con la tabla vacía se pide todo', calls[3].endsWith(encodeURIComponent('1970-01-01T00:00:00Z')));

  // ── con la ventana abierta ──
  run(`var __open = true, syncInProgress = false, saves = 0, paints = 0, marks = 0; playStatsOpen = () => __open; scheduleSaveDB = () => { saves++; }; renderPlayStats = () => { paints++; }; aiStatsFetchStatus = () => { marks++; };
    dbExec('DELETE FROM game_metrics'); dbExec("INSERT INTO game_metrics (id, data) VALUES ('z', '{}')"); setSyncMeta('last_game_metrics_sync', '2026-12-18T10:00:00Z')`);
  const st = () => J(run('[paints, marks, saves, !!gsTimer]')); ctx.document.visibilityState = 'visible';
  net['/sync/game_metrics/pull'] = { game_metrics: [{ id: 'n', data: J(M()), server_at: '2026-12-18T11:00:00Z' }] };
  await run('gsRefresh()'); check('una partida nueva: se guarda, se repinta con su ✓✓ y se sigue mirando', st() === '[1,1,1,true]' && run('localMetrics().n.acc') === 50 && run("getSyncMeta('last_game_metrics_sync')") === '2026-12-18T11:00:00Z', st());
  await run('gsRefresh()'); check('sin novedades no se repinta', st() === '[1,1,1,true]', st());
  const nc = calls.length; run('syncInProgress = true'); await run('gsRefresh()'); run('syncInProgress = false'); ctx.document.visibilityState = 'hidden'; await run('gsRefresh()'); ctx.document.visibilityState = 'visible';
  check('durante una sincronización o en segundo plano no pregunta', calls.length === nc);
  delete net['/sync/game_metrics/pull']; await run('gsRefresh()'); check('servidor antiguo: nada', st() === '[1,1,1,true]');
  run('__open = false'); await run('gsRefresh()'); check('ventana cerrada: se para', st() === '[1,1,1,false]', st());
  console.log(`\n${fails.length ? 'FALLOS: ' + fails.join('; ') : 'RESULTADO STATS: TODO OK'}`); process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
