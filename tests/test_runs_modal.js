// RN1/RN2: modal Runs (🗂) rehecho. Valida el código REAL contra un sql.js real:
// filtros (fuente, tipo, abiertos, flojos) solos y combinados, paginación de 30 en 30
// sin repetir ni saltar, resumen de todo lo filtrado, filtros guardados, Repetir,
// reanudar de otra fuente, detalle y abrir en Free.
//
//     node tests/test_runs_modal.js
const vm = require('vm');
const initSqlJs = require('sql.js');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0, FINISHED = false;
process.on('exit', () => { if (!FINISHED) { console.log('FAIL el test no llegó al final'); process.exitCode = 1; } });
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

const html = pageSource();
const src = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];
function fnSource(name) {
  const a = src.indexOf('function ' + name + '(');
  if (a < 0) return null;
  let i = src.indexOf(') {', a) + 2, depth = 0;
  for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
  const pre = src.slice(a - 6, a) === 'async ' ? 6 : 0;
  return src.slice(a - pre, i + 1);
}
function constSource(name) {   // const NAME = ...; (puede ocupar varias líneas con `...`)
  const a = src.indexOf('const ' + name + ' =');
  if (a < 0) return null;
  let i = a, inTpl = false;
  for (; i < src.length; i++) { if (src[i] === '`') inTpl = !inTpl; else if (src[i] === ';' && !inTpl) break; }
  return src.slice(a, i + 1);
}

// ── DOM mínimo ──
class El {
  constructor(tag = 'div') { this.tag = tag; this.children = []; this.style = {}; this.dataset = {}; this.listeners = {}; this.className = ''; this._html = ''; this.textContent = ''; this.title = ''; this.value = ''; this.checked = false; this.scrollTop = 0; this.parent = null; }
  set innerHTML(v) { this._html = v; this.children = []; this.scrollTop = 0; }   // como el navegador: vaciar resetea el scroll
  get innerHTML() { return this._html; }
  appendChild(c) { c.parent = this; this.children.push(c); return c; }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(x => x !== this); }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  click() { for (const f of this.listeners.click || []) f({ stopPropagation() { } }); }
  querySelector(sel) { const cls = sel.replace(/^\./, ''); return this.children.find(c => c.className.split(' ').includes(cls)) || null; }
}
const IDS = ['runs-overlay', 'runs-view-list', 'runs-view-detail', 'runs-list', 'runs-summary', 'runs-f-source', 'runs-f-type', 'runs-f-open', 'runs-f-weak',
  'runs-detail-head', 'runs-detail-list', 'run-progress', 'st-total', 'st-total-wrap', 'cfg-pill-total'];

(async () => {
  const SQL = await initSqlJs();
  const els = Object.fromEntries(IDS.map(id => [id, new El()]));
  const store = new Map(), calls = [];
  const ctx = {
    console: { log: console.log, warn: (...a) => calls.push(['warn', a.join(' ')]) }, Math, JSON, String, Array, Set, Map, Promise,
    document: { getElementById: id => els[id] || null, createElement: t => new El(t) },
    lsGet: k => store.has(k) ? store.get(k) : null, lsSet: (k, v) => store.set(k, v),
    esc: s => String(s ?? '').replace(/[&<>"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch])),
    confirm: () => true,
    db: new SQL.Database(),
    // espías de lo que no se prueba aquí
    launchChapterRun: c => calls.push(['launchChapterRun', c]),
    startRun: o => calls.push(['startRun', o]),
    changeSource: async (s, o) => { calls.push(['changeSource', s, o]); ctx.currentSource = s; },
    pullSm2State: async () => calls.push(['pull']),
    resumeRun: id => calls.push(['resumeRun', id]),
    deleteRun: async id => { calls.push(['deleteRun', id]); ctx.db.run('DELETE FROM runs WHERE id=?', [id]); },
    localUpdateRunStatus: (id, s) => ctx.db.run('UPDATE runs SET status=? WHERE id=?', [s, id]),
    saveDB: async () => { }, closeMobilePanel: () => calls.push(['closeMobilePanel']),
    updateSessionUI: () => { }, renderFreeList: () => calls.push(['renderFreeList']), nextProblem: () => calls.push(['nextProblem', ctx.runIdx]),
  };
  vm.createContext(ctx);
  vm.runInContext(`var currentSource = 'go_problems', activeRunId = null, runMode = false, freeMode = false, runItems = [], allProblems = [], runIdx = -1,
    sessionOk = 0, sessionNo = 0, focusSession = null, retryQueue = [], retryQueued = new Set(), retryPhase = false, PCT_GREEN = 90;`, ctx);
  const FNS = ['dbExec', 'dbQuery', 'dbQueryOne', 'createSchema', 'sourceGroupRank', 'sortSourcesByGroup', 'diffLabel', 'pctColor', 'fmtDuration',
    'localRunsWhere', 'localRunsPage', 'localRunsSummary', 'localRunsSources', 'localRunDetail', 'localRunFreeProblems',
    'runsFiltersLoad', 'runsFiltersSave', 'openRuns', 'closeRuns', 'runsInitFilters', 'fmtTotalTime', 'loadRuns', 'runsAppend',
    'runsRepeatable', 'runsMetaHtml', 'runsRow', 'runsRepeatBtn', 'runsRepeat', 'runsResume', 'runsShowView', 'runsOpenDetail', 'runsOpenInFree'];
  const code = FNS.map(fnSource);
  check('funciones encontradas', code.every(Boolean), FNS.filter((f, i) => !code[i]).join(','));
  const CONSTS = ['SOURCE_GROUPS', 'RUNS_PAGE', 'RUNS_FROM', 'RUNS_DURATION', 'PROBLEM_STATS_COLS', 'PROBLEM_STATS_JOIN', 'RUNS_FILTERS_KEY', 'RUNS_FILTERS_DEFAULT', 'PCT_YELLOW'];
  const consts = CONSTS.map(constSource);
  check('constantes encontradas', consts.every(Boolean), CONSTS.filter((f, i) => !consts[i]).join(','));
  vm.runInContext(consts.filter(Boolean).map(s => s.replace(/^const /, 'var ')).join('\n') + '\n'
    + 'var runsFilters = null, runsLoaded = 0, runsTotal = 0, runsListScroll = 0;\n' + code.join('\n\n'), ctx);
  if (typeof ctx.PCT_YELLOW === 'undefined') vm.runInContext('var PCT_YELLOW = 60;', ctx);
  ctx.createSchema();
  const run = c => vm.runInContext(c, ctx);
  const ex = (sql, p = []) => ctx.db.run(sql, p);

  // ── Datos ──
  ex("INSERT INTO collections (source,set_id,name,folder) VALUES ('go_problems',1,'GP','g'),('many_faces',1,'MF','m')");
  ex("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name,diff_avg) VALUES (1,'go_problems',1,1,1,'Cap1',1500),(2,'many_faces',1,1,1,'MFCap',1000)");
  for (let i = 0; i < 5; i++) ex("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES ('go_problems',?,1,1,?,'a',?)", ['p' + i, i, i === 3 ? 1 : 0]);
  ex("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES ('many_faces','m0',1,2,0,'a',0)");
  let id = 0;
  // ok/total: aciertos sobre todos los items; pending = items sin contestar
  function addRun({ source = 'go_problems', type = 'chapter', chapter_id = 1, set_id = 1, status = 'closed', ok = 10, total = 10, pending = 0, day = 1, mins = 10 }) {
    id++;
    const started = `2026-01-${String(day).padStart(2, '0')}T10:${String(id % 60).padStart(2, '0')}:00Z`;
    const closed = status === 'closed' ? new Date(Date.parse(started) + mins * 60000).toISOString() : null;
    ex(`INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,closed_at) VALUES (?,?,?,?,?,?,?,?,?,?)`,
      [id, source, type === 'review' ? null : set_id, type === 'chapter' ? chapter_id : null, type, status, total + pending, total, started, closed]);
    for (let i = 0; i < total + pending; i++)
      ex(`INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (?,?,?,?,?)`, [id, source, 'x' + id + '_' + i, i, i < ok ? 'correct' : i < total ? 'wrong' : null]);
    return id;
  }
  // 40 runs de capítulo go_problems verdes (días 1..28 → orden por fecha)
  for (let i = 0; i < 40; i++) addRun({ day: 1 + (i % 28) });
  const weak1 = addRun({ ok: 5, total: 10, day: 28 });                       // 50% → flojo
  const edge = addRun({ ok: 9, total: 10, day: 28 });                        // 90% → no flojo (umbral)
  const aband = addRun({ ok: 3, total: 3, pending: 7, day: 28 });            // abandonado → flojo
  const openR = addRun({ status: 'open', ok: 2, total: 2, pending: 8, day: 28 });
  const colR = addRun({ type: 'collection', ok: 4, total: 10, day: 27 });    // colección, flojo
  const rev1 = addRun({ type: 'review', ok: 8, total: 10, day: 28 });
  const rev2 = addRun({ type: 'review', ok: 10, total: 10, day: 27, source: 'many_faces' });
  const mf = addRun({ source: 'many_faces', chapter_id: 2, ok: 1, total: 4, day: 26 });
  // run cuyo detalle se mira: items reales de go_problems (p3 oculto)
  const det = ++id;
  ex(`INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,closed_at) VALUES (?,?,?,?,?,?,?,?,?,?)`, [det, 'go_problems', 1, 1, 'chapter', 'closed', 5, 4, '2026-01-02T08:00:00Z', '2026-01-02T08:30:00Z']);
  ['correct', 'wrong', 'correct', 'wrong', null].forEach((r, i) => ex(`INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (?,?,?,?,?)`, [det, 'go_problems', 'p' + i, i, r]));

  const page = (f, l, o) => ctx.localRunsPage(Object.assign({ source: '', type: 'all', open: false, weak: false }, f), l, o);
  const sum = f => ctx.localRunsSummary(Object.assign({ source: '', type: 'all', open: false, weak: false }, f));
  const TOTAL = id;

  // ── 1. Filtros ──
  check('anti-vacío: sin filtros salen todos', sum({}).runs === TOTAL, sum({}).runs + ' vs ' + TOTAL);
  check('fuente: solo esa fuente', sum({ source: 'many_faces' }).runs === 2 && page({ source: 'many_faces' }, 99, 0).every(r => r.source === 'many_faces'));
  check('tipo Runs: sin repasos', sum({ type: 'runs' }).runs === TOTAL - 2 && page({ type: 'runs' }, 99, 0).every(r => r.type !== 'review'));
  check('tipo Repaso: solo repasos', JSON.stringify(page({ type: 'review' }, 99, 0).map(r => r.id).sort()) === JSON.stringify([rev1, rev2].sort()));
  check('Abiertos: solo abiertos', JSON.stringify(page({ open: true }, 99, 0).map(r => r.id)) === JSON.stringify([openR]));
  const weakIds = page({ weak: true }, 99, 0).map(r => r.id).sort((a, b) => a - b);
  check('Flojos: <umbral y abandonados (no el del 90%, ni abiertos, ni repasos)', JSON.stringify(weakIds) === JSON.stringify([weak1, aband, colR, mf, det].sort((a, b) => a - b)), JSON.stringify(weakIds));
  check('combinados: Flojos + Runs + go_problems', JSON.stringify(page({ weak: true, type: 'runs', source: 'go_problems' }, 99, 0).map(r => r.id).sort((a, b) => a - b)) === JSON.stringify([weak1, aband, colR, det].sort((a, b) => a - b)));
  check('combinados sin resultados: Repaso + Flojos', sum({ type: 'review', weak: true }).runs === 0 && page({ type: 'review', weak: true }, 99, 0).length === 0);
  check('el umbral es el de ⚙ (PCT_GREEN)', (run('PCT_GREEN = 95'), page({ weak: true }, 99, 0).some(r => r.id === edge)) && (run('PCT_GREEN = 90'), true));

  // ── 2. Paginación y orden ──
  const all = page({}, 999, 0).map(r => r.id);
  const p1 = page({}, 30, 0).map(r => r.id), p2 = page({}, 30, 30).map(r => r.id), p3 = page({}, 30, 60).map(r => r.id);
  check('anti-vacío: hay más de una página', TOTAL > 30 && TOTAL <= 60, TOTAL);
  check('páginas de 30 (la última con el resto, y nada después)', p1.length === 30 && p2.length === TOTAL - 30 && p3.length === 0, `${p1.length}/${p2.length}/${p3.length}`);
  check('sin repetir ni saltar ninguno', JSON.stringify([...p1, ...p2, ...p3]) === JSON.stringify(all) && new Set(all).size === TOTAL);
  const rows = page({}, 999, 0);
  check('orden: más reciente primero', rows.every((r, i) => i === 0 || rows[i - 1].started_at >= r.started_at));

  // ── 3. Filas y resumen ──
  const rWeak = page({}, 999, 0).find(r => r.id === weak1);
  check('fila: etiqueta colección · capítulo, nivel y duración', rWeak.label === 'GP · Cap1' && rWeak.diff_avg === 1500 && rWeak.duration_ms === 600000, JSON.stringify(rWeak));
  const rRev = page({}, 999, 0).find(r => r.id === rev1);
  check('fila de repaso: etiqueta «Repaso»', rRev.label === 'Repaso');
  check('fila abierta: sin duración', page({}, 999, 0).find(r => r.id === openR).duration_ms === null);
  const s = sum({ source: 'many_faces' });
  check('resumen: nº de runs, % sobre lo contestado y tiempo de los cerrados', s.runs === 2 && s.pct === Math.round(11 / 14 * 100) && s.ms === 20 * 60000, JSON.stringify(s));
  check('resumen sin contestados: sin %', sum({ open: true, source: 'many_faces' }).pct === null);
  check('fuentes del selector: con runs y por grupos', JSON.stringify(ctx.localRunsSources()) === JSON.stringify(['go_problems', 'many_faces']));

  // ── 4. Filtros guardados ──
  check('por defecto: todas las fuentes, tipo Runs, sin abiertos ni flojos', JSON.stringify(ctx.runsFiltersLoad()) === JSON.stringify({ source: '', type: 'runs', open: false, weak: false }));
  store.set('runs_filters', '{"source":"many_faces","type":"review","open":true,"weak":true}');
  check('se restauran los guardados', JSON.stringify(ctx.runsFiltersLoad()) === JSON.stringify({ source: 'many_faces', type: 'review', open: true, weak: true }));
  store.set('runs_filters', '{"type":"xx","open":"si"}');
  check('valores corruptos → por defecto', JSON.stringify(ctx.runsFiltersLoad()) === JSON.stringify({ source: '', type: 'runs', open: false, weak: false }));
  store.set('runs_filters', 'no-json');
  check('JSON roto → por defecto', ctx.runsFiltersLoad().type === 'runs');
  store.delete('runs_filters');

  // ── 5. Modal: abrir, cambiar filtros, Ver más ──
  ctx.openRuns();
  const list = els['runs-list'];
  const runItems = () => list.children.filter(c => c.className.startsWith('run-item'));
  const more = () => list.querySelector('.runs-more');
  check('al abrir: 30 filas y «Ver más»', runItems().length === 30 && !!more() && more().textContent === `Ver más (${TOTAL - 2 - 30})`, runItems().length + ' ' + (more() && more().textContent));
  check('resumen arriba con lo filtrado (tipo Runs por defecto)', els['runs-summary'].textContent.startsWith(`${TOTAL - 2} runs · `), els['runs-summary'].textContent);
  check('selector de fuente: Todas + fuentes', els['runs-f-source'].innerHTML.startsWith('<option value="">Todas</option>') && els['runs-f-source'].innerHTML.includes('many_faces'));
  more().click();
  check('Ver más añade el resto, en el mismo orden que la consulta', runItems().length === TOTAL - 2 && runItems().map(r => r._html).join() === page({ type: 'runs' }, 999, 0).map(r => r.id).map(rid => ctx.runsRow(page({ type: 'runs' }, 999, 0).find(x => x.id === rid))._html).join());
  check('al cargar todo, desaparece «Ver más»', (more() && more().click(), !more() && runItems().length === TOTAL - 2), runItems().length);
  els['runs-f-type'].value = 'review';
  els['runs-f-type'].listeners.change[0]({ target: els['runs-f-type'] });
  check('cambiar filtro recarga desde arriba', runItems().length === 2 && !more());
  check('y se guarda', JSON.parse(store.get('runs_filters')).type === 'review');
  ctx.openRuns();
  check('abrir otra vez no duplica listeners', els['runs-f-type'].listeners.change.length === 1);
  check('con «Todas», cada fila muestra su fuente', runItems().some(r => r._html.includes('many_faces')));
  els['runs-f-source'].value = 'go_problems'; els['runs-f-source'].listeners.change[0]({ target: els['runs-f-source'] });
  check('con una fuente elegida, no repite la fuente en las filas', runItems().length === 1 && !runItems()[0]._html.includes('>go_problems<'));
  els['runs-f-type'].value = 'runs'; els['runs-f-type'].listeners.change[0]({ target: els['runs-f-type'] });
  els['runs-f-source'].value = ''; els['runs-f-source'].listeners.change[0]({ target: els['runs-f-source'] });
  ctx.closeRuns();
  const realSummary = ctx.localRunsSummary, realPage = ctx.localRunsPage; let queried = 0;
  ctx.localRunsSummary = (...a) => { queried++; return realSummary(...a); };
  ctx.localRunsPage = (...a) => { queried++; return realPage(...a); };
  ctx.loadRuns();
  check('con el modal cerrado, loadRuns no consulta nada', queried === 0);
  ctx.openRuns();
  check('anti-vacío: con el modal abierto sí consulta', queried === 2, queried);
  ctx.localRunsSummary = realSummary; ctx.localRunsPage = realPage; ctx.closeRuns();

  // ── 6. Acciones ──
  ctx.openRuns();
  const btnText = (row, t) => row.children.find(c => c.className === 'run-actions')?.children.find(b => b.textContent === t);
  // localiza la fila por id: el run concreto se marca con el índice de la página
  const loaded = () => page({ type: 'runs' }, 999, 0);
  while (more()) more().click();
  const rowById = rid => runItems()[loaded().findIndex(r => r.id === rid)];
  calls.length = 0;
  btnText(rowById(weak1), '↻ Repetir').click(); await new Promise(r => setTimeout(r, 0));
  const lc = calls.find(c => c[0] === 'launchChapterRun');
  check('Repetir un run de capítulo lanza ese capítulo', !!lc && lc[1].chapter_id === 1 && lc[1].source === 'go_problems' && lc[1].chapter_name === 'Cap1' && els['runs-overlay'].style.display === 'none', JSON.stringify(lc));
  ctx.openRuns(); while (more()) more().click(); calls.length = 0;
  btnText(rowById(colR), '↻ Repetir').click(); await new Promise(r => setTimeout(r, 0));
  const sr = calls.find(c => c[0] === 'startRun');
  check('Repetir un run de colección lanza la colección', !!sr && sr[1].type === 'collection' && sr[1].set_id === 1 && sr[1].colName === 'GP', JSON.stringify(sr));
  ctx.openRuns(); while (more()) more().click();
  check('los repasos no tienen Repetir', ctx.runsRepeatable(page({}, 999, 0).find(r => r.id === rev1)) === false
    && ctx.runsRepeatable({ type: 'review', chapter_id: null, set_id: 1, collection_name: 'GP' }) === false);
  check('un capítulo borrado no ofrece Repetir', ctx.runsRepeatable({ type: 'chapter', chapter_id: 99, chapter_name: null }) === false);
  // reanudar un abierto de otra fuente
  run(`currentSource = 'many_faces'`); calls.length = 0;
  rowById(openR).click(); await new Promise(r => setTimeout(r, 0));
  check('tocar un abierto de otra fuente cambia de fuente y lo reanuda', JSON.stringify(calls.filter(c => c[0] !== 'pull').map(c => c[0])) === '["changeSource","resumeRun"]' && calls.find(c => c[0] === 'resumeRun')[1] === openR, JSON.stringify(calls));
  // cerrar desde la lista mantiene lo cargado y la posición
  ctx.openRuns(); while (more()) more().click();
  const loadedCount = runItems().length; list.scrollTop = 777;
  btnText(rowById(openR), '✕ Close').click(); await new Promise(r => setTimeout(r, 0));
  check('✕ Close: cierra el run y conserva lo cargado y el scroll', ctx.dbQueryOne('SELECT status FROM runs WHERE id=?', [openR]).status === 'closed' && runItems().length === loadedCount && list.scrollTop === 777, `${runItems().length}/${loadedCount} scroll=${list.scrollTop}`);

  // ── 7. Detalle ──
  list.scrollTop = 321;
  rowById(det).click();
  list.scrollTop = 0;   // como el navegador al ocultar la lista (display:none)
  check('tocar un cerrado abre su detalle dentro del modal', els['runs-view-detail'].style.display === 'flex' && els['runs-view-list'].style.display === 'none');
  const drows = els['runs-detail-list'].children;
  check('el detalle lista los problemas en orden con su resultado', drows.length === 5 && drows[0]._html.includes('✓') && drows[1]._html.includes('✗') && drows[4]._html.includes('—') && drows[2]._html.includes('p2'), drows.map(r => r._html.slice(0, 60)).join(' | '));
  check('un problema oculto no se puede abrir en Free', drows[3].children.some(c => c.textContent === 'oculto') && !drows[3].children.some(c => c.textContent === 'Free ↗'));
  check('cabecera con ← Volver y Repetir', els['runs-detail-head'].children[0].textContent === '← Volver' && !!els['runs-detail-head'].children.find(c => c.className === 'run-actions'));
  els['runs-detail-head'].children[0].click();
  check('← Volver: vuelve a la lista en la misma posición', els['runs-view-list'].style.display === 'flex' && els['runs-view-detail'].style.display === 'none' && list.scrollTop === 321 && runItems().length === loadedCount);
  rowById(det).click(); calls.length = 0; run(`currentSource = 'many_faces'`);
  drows[2].children.find(c => c.textContent === 'Free ↗').click(); await new Promise(r => setTimeout(r, 0));
  check('Free ↗: Free con los problemas visibles del run, empezando en ese', ctx.freeMode === true && ctx.runMode === false
    && JSON.stringify(vm.runInContext('allProblems', ctx).map(p => p.problem_id)) === '["p0","p1","p2","p4"]' && calls.find(c => c[0] === 'nextProblem')[1] === 1, JSON.stringify(calls));
  check('Free ↗ cambia de fuente si hace falta y cierra el modal', calls.some(c => c[0] === 'changeSource' && c[1] === 'go_problems') && els['runs-overlay'].style.display === 'none');
  check('las filas para Free traen las estadísticas de siempre', 'total_attempts' in vm.runInContext('allProblems[0]', ctx) && 'pct_correct' in vm.runInContext('allProblems[0]', ctx));

  FINISHED = true;
  console.log(FAILS ? `RESULTADO RUNS MODAL: ${FAILS} FALLOS (${N} checks)` : `RESULTADO RUNS MODAL: TODO OK (${N} checks)`);
  process.exit(FAILS ? 1 : 0);
})();
