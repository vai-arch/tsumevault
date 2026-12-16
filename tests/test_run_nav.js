// NR1: ningún problema se salta ni se repite en Focus, Run, Review y triviales.
// Ejecuta el motor de navegación real de tsumevault.html con cargas de SGF con retardo controlado.
//
//     node tests/test_run_nav.js
'use strict';
const vm = require('vm');
const initSqlJs = require('sql.js');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }
const J = x => JSON.stringify(x);
const src = [...pageSource().matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0].replace(/\r\n/g, '\n');
function fnSource(name) {
  const a = src.search(new RegExp('(async )?function ' + name + '\\('));
  if (a < 0) throw new Error('no encontrada: ' + name);
  let i = src.indexOf(') {', a) + 2, depth = 0;
  for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
  return src.slice(a, i + 1);
}
const line = re => { const m = src.match(re); if (!m) throw new Error('no encontrada: ' + re); return m[0]; };
const tick = async () => { for (let i = 0; i < 12; i++) await Promise.resolve(); };

function harness() {
  const el = () => ({ style: {}, classList: { add() { }, remove() { } }, textContent: '', className: '' });
  const c = {
    console: { log() { }, warn() { } }, Math, Date, Promise, parseInt, Error, Set, Map, confirm: () => true, String,
    document: { querySelector: el, getElementById: el }, window: {}, timers: [], loads: [], shown: [], broken: new Set(), ended: 0, completed: 0,
    renderFreeList() { }, updateSessionUI() { }, scheduleSaveDB() { }, refreshFocusViews() { }, renderFreeNavLabel() { }, snapshotDailyStats() { }, refreshReviewMaturity() { },
    renderGlobalPending() { }, updateRunProgress() { }, loadRuns() { }, alert() { }, tryAutoSync: () => Promise.resolve(), saveDB: () => Promise.resolve(),
    localUpdateRunStatus() { }, dbExec() { }, dbQueryOne: () => ({ status: 'open', type: 'chapter' }),
    localFocusSessionComplete() { c.completed++; }, localFocusSessionStats: () => ({ ok: 0, total: 0, pct: 0 }),
    localGetProblem: (source, problem_id) => ({ source, problem_id, sgf_path: problem_id }), sgfUrl: p => p, parseSgfTree: () => ({}),
    showSessionEnd() { c.ended++; }, endRun() { c.ended++; },
  };
  c.setTimeout = f => { c.timers.push(f); };
  c.fetch = id => new Promise((ok, ko) => c.loads.push({ id, go: () => c.broken.has(id) ? ok({ ok: false }) : ok({ ok: true, text: () => Promise.resolve('') }) }));
  c.renderProblem = p => { c.shown.push(p.problem_id); vm.runInContext('waitingForNext = false', c); };
  vm.createContext(c);
  vm.runInContext(`let allProblems = [], runItems = [], runIdx = -1, runMode = false, freeMode = false, focusSession = null, activeRunId = null, currentSource = 's',
    waitingForNext = false, currentProblem = null, retryQueue = [], retryQueued = new Set(), retryPhase = false, NEXT_DELAY_MS = 1, isPaused, pausedAt, totalPaused, problemStartTime, sessionOk = 0, sessionNo = 0;
    ${line(/let loadSeq = 0, loadingSince = 0;/)} let tapToAdvance = false; ${line(/const LOAD_LOCK_MS = \d+;/)} ${line(/const focusKey = .*;/)}
    let items = []; function localGetRunItems() { return items; }
    ${['focusSessionActive', 'focusDropUnloadable', 'focusOnAttempt', 'focusCheckComplete', 'advanceProblem', 'userNext', 'autoAdvance', 'nextProblem', 'prevProblem', 'jumpToProblem', 'hideCurrentProblem', 'loadAndRender', 'resumeRun'].map(fnSource).join('\n')}`, c);
  c.run = s => vm.runInContext(s, c);
  c.load = async () => { for (const l of c.loads.splice(0)) l.go(); await tick(); };            // terminan todas las cargas en vuelo
  c.answer = () => c.run('waitingForNext = true; if (focusSessionActive()) focusOnAttempt(currentProblem);');
  c.ids = n => Array.from({ length: n }, (_, i) => 'p' + i);
  c.list = n => c.run(`allProblems = ${J(c.ids(n).map(problem_id => ({ source: 's', problem_id })))}; runIdx = -1;`);
  c.focus = n => { c.list(n); c.run(`freeMode = true; focusSession = { uuid: 'u', name: 'F', pending: new Set(allProblems.map(focusKey)), total: ${n}, completed: false, result: null, failed: [] }; nextProblem();`); };
  return c;
}
const uniq = a => new Set(a).size === a.length;

(async () => {
  // ── Focus ──
  let h = harness(); h.focus(8); await h.load();
  for (let i = 0; i < 8; i++) { h.answer(); if (i < 7) { h.run('advanceProblem(); advanceProblem(); advanceProblem();'); await h.load(); } }
  check('Focus: con toques de más se muestran todos, una vez cada uno, y se completa', h.shown.length === 8 && uniq(h.shown) && h.completed === 1, J(h.shown));
  h.run('advanceProblem()');
  check('Focus completado: Next termina la sesión', h.ended === 1 && h.loads.length === 0);

  h = harness(); h.focus(6); await h.load();
  for (let i = 0; i < 6; i++) { if (i !== 1 && i !== 4) h.answer(); h.run('userNext()'); await h.load(); }     // p1 y p4 se saltan con Next
  h.answer(); h.run('userNext()'); await h.load();
  check('Focus: tras la vuelta solo salen los saltados, no los ya hechos', J(h.shown) === J(['p0', 'p1', 'p2', 'p3', 'p4', 'p5', 'p1', 'p4']), J(h.shown));
  h.answer(); check('Focus: al contestar el último saltado se completa', h.completed === 1);
  h.run('userNext()'); await h.load();
  check('Focus: completado a mitad de lista, Next termina en vez de repasar los hechos', h.ended === 1 && h.shown.length === 8, J(h.shown));

  h = harness(); h.focus(4); await h.load(); h.answer(); h.run('userNext()'); await h.load(); h.run('prevProblem()'); await h.load(); h.run('userNext()'); await h.load();
  check('Focus: Prev sigue dejando volver a uno hecho y Next vuelve al pendiente', J(h.shown) === J(['p0', 'p1', 'p0', 'p1']), J(h.shown));
  h = harness(); h.focus(3); await h.load(); h.answer(); h.run('userNext()'); await h.load(); h.answer(); h.run('userNext()'); await h.load(); h.run('userNext()'); await h.load();
  check('Focus: Next sin contestar el único pendiente lo deja en pantalla', J(h.shown.slice(2)) === J(['p2', 'p2']) && h.completed === 0, J(h.shown));

  h = harness(); h.broken.add('p2'); h.focus(5); await h.load();
  for (let i = 0; i < 4; i++) { h.answer(); if (i < 3) { h.run('advanceProblem()'); await h.load(); await h.load(); } }
  check('Focus: un SGF que no carga sale de la sesión y los demás se muestran una vez', J(h.shown) === J(['p0', 'p1', 'p3', 'p4']) && h.completed === 1, J(h.shown));

  h = harness(); h.focus(4); await h.load(); h.run('jumpToProblem(2)'); await h.load(); h.answer(); h.run('jumpToProblem(1)'); await h.load(); h.run('hideCurrentProblem()'); await h.load();
  check('Focus: al ocultar uno se pasa al siguiente pendiente, no al ya hecho', h.shown[h.shown.length - 1] === 'p3', J(h.shown));

  // ── Next con variante pendiente ──
  h = harness(); h.focus(3); await h.load(); h.run('var went = 0; window._studyBranchGo = () => { if (went) return false; went = 1; return true; };'); h.run('userNext()'); await h.load();
  check('Next con una variante pendiente la muestra y no cambia de problema', h.run('went') === 1 && h.shown.length === 1);
  h.run('went = 0; window._studyExploring = () => true; userNext()'); await h.load();
  check('Explorar: Next de la barra sigue pasando al siguiente', h.run('went') === 0 && h.shown.length === 2);
  for (const id of ['free-next-btn', 'btn-next']) check(`#${id} usa userNext`, new RegExp(`'${id}'\\)\\.addEventListener\\('click', [^\\n]*userNext`).test(src));
  check('nada que dispare el usuario llama a nextProblem directamente', !/waitingForNext\) nextProblem|preventDefault\(\); nextProblem|tapToAdvance = false; nextProblem\(\); } return/.test(src));

  // ── Run y Review ──
  h = harness(); h.run(`items = ${J(h.ids(6).map((problem_id, i) => ({ source: 's', problem_id, result: [0, 2, 3].includes(i) ? 'correct' : null })))}; resumeRun(1);`); await h.load();
  for (let i = 0; i < 3; i++) { h.run('runItems[runIdx].result = "correct"'); h.answer(); h.run('autoAdvance()'); h.timers.splice(0).forEach(f => f()); await h.load(); }
  check('Run reanudado: solo los pendientes, sin repetir los contestados', J(h.shown) === J(['p1', 'p4', 'p5']) && h.ended === 1, J(h.shown));

  h = harness(); h.list(5); h.run('nextProblem()'); await h.load();
  for (let i = 0; i < 4; i++) { h.answer(); h.run('autoAdvance(); advanceProblem();'); h.timers.splice(0).forEach(f => f()); await h.load(); }
  check('Review: Next a la vez que el avance automático no se salta ninguno', J(h.shown) === J(h.ids(5)), J(h.shown));
  h.answer(); h.run('autoAdvance()'); const t = h.timers.splice(0); h.run('runIdx = 0; nextProblem();'); await h.load(); h.run('waitingForNext = true'); const n0 = h.shown.length; t.forEach(f => f()); await h.load();
  check('el temporizador de un problema anterior no avanza el actual', h.shown.length === n0);

  // ── cargas ──
  h = harness(); h.list(4); h.run('freeMode = true; nextProblem(); jumpToProblem(2);');
  const [a, b] = h.loads.splice(0); b.go(); await tick(); a.go(); await tick();
  check('una carga vieja que llega tarde no pisa al problema actual', J(h.shown) === J(['p2']), J(h.shown));
  h = harness(); h.list(4); h.run('nextProblem(); advanceProblem();');
  check('guarda: con una carga en vuelo no se avanza', h.loads.length === 1);
  h.run('loadingSince -= LOAD_LOCK_MS; advanceProblem();'); await h.load();
  check('carga atascada: pasado el margen se puede seguir', J(h.shown) === J(['p1']), J(h.shown));

  // ── triviales ──
  const SQL = await initSqlJs();
  const c = { console, db: new SQL.Database(), TRIV_MIN: 3, TRIV_SECS: 5, TRIV_WEEKS: 4 }; vm.createContext(c);
  vm.runInContext(['dbExec', 'dbQuery', 'dbQueryOne', 'createSchema', 'localDateStr', 'trivialHorizonStr', 'localTrivialIds'].map(fnSource).join('\n') + '\ncreateSchema();', c);
  const now = new Date(), due = new Date(now); due.setDate(due.getDate() + 10);
  const ex = (s, p) => c.dbExec(s, p), old = '2026-01-01T10:00:00Z', iso = now.toISOString().replace(/\.\d+Z$/, 'Z');
  ex("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar) VALUES (1,'s',1,1,1)");
  for (const p of ['viejo', 'hoyrun', 'hoyfree']) {
    ex("INSERT INTO problems (source,problem_id,set_id,chapter_id,sgf_path) VALUES ('s',?,1,1,'x')", [p]);
    ex("INSERT INTO sm2_state (source,problem_id,due_date,interval,easiness,repetitions,updated_at) VALUES ('s',?,?,6,2.5,1,?)", [p, c.localDateStr(due), old]);
    for (let i = 0; i < 4; i++) ex("INSERT INTO attempts (source,problem_id,run_id,result,time_ms,created_at,uuid) VALUES ('s',?,?,'correct',2000,?,?)", [p, i === 3 && p === 'hoyfree' ? null : 1, i === 3 && p !== 'viejo' ? iso : old, p + i]);
  }
  check('triviales: uno resuelto hoy en Run/Review no vuelve a salir el mismo día', J([...c.localTrivialIds('s')].sort()) === J(['hoyfree', 'viejo']), J([...c.localTrivialIds('s')]));

  console.log(`\n${N - FAILS}/${N} PASS`); process.exit(FAILS ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
