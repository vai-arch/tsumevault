#!/usr/bin/env node
/* RP4–RP6 (docs/WORKPLAN_PARTIDAS.md, sección 8): js/review_mistakes.js — repaso de los 3 errores.
 * Código REAL con sql.js, el WGo real para la posición y un tablero que solo apunta lo que se pinta.
 *     node tests/test_review_mistakes.js      (sql.js en tests/node_modules) */
'use strict';
process.env.TZ = 'Europe/Paris';
const fs = require('fs'), path = require('path'), vm = require('vm');
const initSqlJs = require('sql.js');
const ROOT = path.join(__dirname, '..'), rd = f => fs.readFileSync(path.join(ROOT, f), 'utf8').replace(/\r\n/g, '\n');
const html = rd('tsumevault.html'), J = JSON.stringify, fails = [];
function check(name, cond, extra = '') { console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : '  ' + String(extra).slice(0, 400))); if (!cond) fails.push(name); }
function grab(sig) { const a = html.indexOf('    ' + sig); return html.slice(a, html.indexOf('\n    }\n', a) + 6); }
class El {
  constructor() { this.style = {}; this.dataset = {}; this.children = []; this._t = ''; this.on = {}; this.classList = { s: new Set(), toggle: (c, v) => v ? this.classList.s.add(c) : this.classList.s.delete(c), contains: c => this.classList.s.has(c) }; }
  appendChild(c) { this.children.push(c); return c; } addEventListener(k, f) { this.on[k] = f; }
  set textContent(v) { this._t = String(v); this.children = []; } get textContent() { return this._t + this.children.map(c => c.textContent).join(''); }
}
(async () => {
  const SQL = await initSqlJs(), els = {}, store = {}, calls = [], net = {}, alerts = [];
  const ctx = { console, setTimeout, clearTimeout, Promise, JSON, Math, Date, Map, Set, URL, encodeURIComponent, AbortSignal: { timeout: () => undefined },
    localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: k => { delete store[k]; } }, navigator: { userAgent: 'node' },
    matchMedia: () => ({ matches: false, addEventListener() { } }), Audio: function () { }, Image: function () { }, alert: m => alerts.push(m), confirm: () => true, innerWidth: 400,
    document: { createElement: () => new El(), createElementNS: () => new El(), getElementById: id => els[id] = els[id] || new El(), getElementsByTagName: () => [{ src: 'wgo/wgo.min.js' }], querySelectorAll: () => [], querySelector: () => null, addEventListener() { }, body: new El() },
    fetch: async (url, o = {}) => {
      const u = String(url).replace(/^https?:\/\/[^/]+/, '').split('?')[0], body = o.body ? JSON.parse(o.body) : null; calls.push({ u, body });
      const r = typeof net[u] === 'function' ? await net[u](body) : net[u];
      if (r instanceof Error) throw r;
      return r === undefined ? { ok: false, status: 404, json: async () => ({ error: 'not found' }) } : { ok: !r.__st, status: r.__st || 200, json: async () => r };
    } };
  ctx.window = ctx; ctx.self = ctx; vm.createContext(ctx);
  const run = c => vm.runInContext(c, ctx);
  for (const f of ['wgo/wgo.min.js', 'wgo/sgfparser.js', 'wgo/kifu.js', 'js/board_core.js', 'js/ai_pure.js', 'js/game_viewer.js', 'js/my_games.js', 'js/review_mistakes.js', 'js/game_stats.js']) vm.runInContext(rd(f), ctx, { filename: f });
  run('var db = null, syncInProgress = false, tapConfirm = false, aiAnSt = { timer: null, map: {} }, sounds = [], objs = [], syncs = 0, tab = "";');
  for (const s of ['function dbExec(', 'function dbQuery(', 'function dbQueryOne(', 'function createSchema(', 'function getSyncMeta(', 'function setSyncMeta(', 'function focusStamp(']) run(grab(s));
  run(`function playSound(n) { sounds.push(n); } playStoneSound = () => sounds.push('piedra'); function scheduleSaveDB() {} async function tryAutoSync() { syncs++; return true; }
    function switchTab(t) { tab = t; gmActive = t === 'games'; if (gmActive) rvResume(); } function switchToPanel() {} switchToBoard = () => {}; capsShow = () => {}; function capsHide() {}
    clearBoard = () => { objs = []; }; wgoBoard = { addObject: o => objs.push(o), removeObject() {} }; boardSize = 19; gmWakeSync = async () => {};
    openPlayStats = (b) => { document.getElementById('ai-stats-overlay').style.display = 'flex'; psMark = b && b.id; }; function renderAiStats() {} var paints = 0; renderPlayStats = () => { paints++; };`);
  ctx.db = new SQL.Database(); run('createSchema()');
  const ddl = [...html.matchAll(/CREATE TABLE IF NOT EXISTS game_reviews \([^;']*\)/g)].map(m => m[0]);
  check('la tabla se crea igual en una instalación nueva y en una existente', ddl.length === 2 && ddl[0] === ddl[1]);
  check('el service worker guarda js/review_mistakes.js', rd('sw.js').includes("'/tsumevault/js/review_mistakes.js'"));

  // ── textos ──
  const R = (r) => J({ result: J(r), reviewed_at: '2026-12-17T12:00:00Z' });
  check('botón: sin repasar, 2/3, sin errores', run('rvBtnText(undefined)') === '🎓' && run(`rvBtnText(${R([{ ok: true }, { ok: false }, { ok: true }])})`) === '🎓 2/3' && run(`rvBtnText(${R([])})`) === '🎓 –');
  check('tooltip con fecha y aciertos', run(`rvBtnTitle(${R([{ ok: true }, { ok: false }])})`) === 'Repasada el 2026-12-17: acertaste 1 de 2. Toca para repetir');
  check('resultado ilegible: como sin repasar', run('rvBtnText({ result: "x" })') === '🎓');

  // ── repaso completo: negras, errores en las jugadas 3 y 5 ──
  const cand = (mv, pv) => [{ move: mv, scoreLead: 5, visits: 60, pv }];
  const LIST = [{ n: 3, color: 'B', played: 'Q4', loss: 12.3, candidates: cand('D17', ['D17', 'C17', 'D17', 'C18', 'E17', 'pass', 'R3', 'S3', 'T3']) }, { n: 5, color: 'B', played: 'K10', loss: 7, candidates: cand('K4', ['K4']) }];
  ctx.__card = { id: 'fox:1', sgf: '(;SZ[19]KM[7.5];B[pd];W[dp];B[pp];W[dd];B[jj])', persp: 'B', noan: '', name: 'partida' };
  net['/ai/review'] = { state: 'ready', ok_loss: 2, mistakes: LIST };
  run('openPlayStats()'); await run('rvStart(__card)');
  const bar = () => els['rv-text'].textContent, ans = () => els['rv-answer'].textContent, O = () => run('objs');
  const stones = () => O().filter(o => o.c === 1 || o.c === -1).filter(o => !o.type).length, at = (v) => { const p = run(`aiFromGtp('${v}')`); return O().filter(o => o.x === p.x && o.y === p.y); };
  const tap = async (v) => { const p = run(`aiFromGtp('${v}')`); run(`window._boardClickHandler(${p.x}, ${p.y})`); await new Promise(r => setTimeout(r, 5)); };
  check('se abre justo antes de mi error, sin contar nada', bar() === '1/2 · ● te toca' && stones() === 2 && at('Q4').length === 0 && at('D17').length === 0 && ans() === '', bar() + stones());
  check('se marca la última del rival', at('D4').length === 2, J(at('D4')));
  check('los controles del visor, fuera; sin consultas que den pistas', els['gm-controls'].classList.contains('rv') && !calls.some(c => /graph|analy/.test(c.u)), J(calls));
  check('sin navegación táctil del visor', run('gmBoardNavOn()') === false);
  net['/ai/review_move'] = (b) => ({ C3: { loss: 4.24, ok: false }, R4: { loss: 9, ok: false }, K4: { loss: 1.2, ok: true }, K5: { loss: 1.2, ok: true }, T1: { __st: 400, error: 'illegal played move: T1' } }[b.move]);
  await tap('Q16'); check('tocar una piedra no hace nada', !calls.some(c => c.u === '/ai/review_move'));
  await tap('C3');
  check('primer fallo: dice cuánto pierde y da otro intento', bar() === '1/2 · −4.2 · otro intento' && at('C3').some(o => o.type === 'MA') && J(calls[calls.length - 1].body) === J({ id: 'fox:1', n: 3, move: 'C3' }), bar());
  check('tras el primer fallo no se ve la respuesta', at('D17').length === 0 && at('Q4').length === 0 && ans() === '');
  const n1 = calls.length; await tap('C3'); check('repetir el mismo punto no gasta intento', calls.length === n1);
  await tap('T1'); check('jugada ilegal: avisa y no gasta intento', bar() === '1/2 · jugada ilegal' && run('rvSt.tries') === 1, bar());
  net['/ai/review_move'] = new TypeError('x'); await tap('R4'); check('sin conexión: avisa y no gasta intento', /sin conexión/.test(bar()) && run('rvSt.tries') === 1, bar());
  net['/ai/review_move'] = (b) => ({ R4: { loss: 9, ok: false }, K5: { loss: 1.2, ok: true } }[b.move]);
  run('sounds = []'); await tap('R4');
  check('segundo fallo: respuesta a la vista', bar() === '1/2 · ✕' && ans() === 'En la partida: ✕ Q4 · −12.3Probaste: C3 −4.2 · R4 −9La mejor: D17' && J(run('sounds')) === J(['piedra', 'wrong']), bar() + ans());
  check('secuencia numerada: sin pases ni repetidos y hasta 7', J(O().filter(o => /^\d+$/.test(o.text || '')).map(o => o.text)) === J(['1', '2', '4', '5', '7']), J(O().filter(o => o.text)));
  check('mi jugada de la partida, con ✕', at('Q4').some(o => o.type === 'MA'));
  const n2 = calls.length; await tap('K5'); check('con la respuesta a la vista, los toques no hacen nada', calls.length === n2);
  run('rvNext()');
  check('siguiente error: posición nueva y contadores a cero', bar() === '2/2 · ● te toca' && stones() === 4 && run('rvSt.tries') === 0 && els['rv-next'].style.display === 'none', bar() + stones());
  run('tapConfirm = true'); const n3 = calls.length; await tap('K5');
  check('doble toque: el primero solo enseña la piedra', calls.length === n3 && at('K5').some(o => o.type === 'outline'));
  await tap('K5');
  check('acierto a la primera con otra buena', bar() === '2/2 · ✓ a la primera' && ans() === 'En la partida: ✕ K10 · −7Tu acierto: K5 · −1.2La mejor: K4' && els['rv-next'].textContent === '✔', bar() + ans());
  run('tapConfirm = false'); const before = run('syncs'); run('rvNext()');
  const saved = run("dbQuery('SELECT * FROM game_reviews', [])");
  check('terminar: guarda, sincroniza y vuelve al listado', saved.length === 1 && saved[0].id === 'fox:1' && saved[0].synced === 0 && saved[0].result === J([{ n: 3, ok: false, tries: 2 }, { n: 5, ok: true, tries: 1 }]) && run('syncs') > before && run('tab') === 'play' && run('psMark') === 'fox:1', J(saved));
  check('el visor recupera sus controles', !els['gm-controls'].classList.contains('rv') && run('rvSt') === null && run('gmCurrentGame.uuid') === 'fox:1');

  // ── a medias, respuesta pedida, carreras ──
  run('openPlayStats()'); await run('rvStart(__card)'); run('rvReveal(false)');
  check('ver respuesta: cuenta como fallo, sin intentos', J(run('rvSt.res')) === J([{ n: 3, ok: false, tries: 0 }]) && ans().startsWith('En la partida'));
  run('switchTab("review"); switchTab("games")'); check('ir a otra pestaña y volver conserva el repaso', bar() === '1/2 · ✕' && run('rvActive()'));
  run('mgBackToList()'); check('salir a medias no guarda', run("dbQueryOne('SELECT result FROM game_reviews', []).result") === saved[0].result && run('rvSt') === null);
  run('openPlayStats()'); await run('rvStart(__card)'); let go; net['/ai/review_move'] = () => new Promise(r => { go = r; });
  await tap('C3'); check('mientras responde: la piedra puesta y aviso', /mirando/.test(bar()) && at('C3').some(o => o.c === 1 && !o.type)); await tap('R4');
  check('y no admite otra jugada', calls.filter(c => c.u === '/ai/review_move').slice(-1)[0].body.move === 'C3');
  run('rvReveal(false); rvNext()'); go({ loss: 0, ok: true }); await new Promise(r => setTimeout(r, 5));
  check('una respuesta que llega tarde no cuenta en el error siguiente', bar() === '2/2 · ● te toca' && run('rvSt.res.length') === 1, bar());
  run('mgBackToList()');

  // ── sin errores, pendiente, sin servidor ──
  net['/ai/review'] = { state: 'pending' }; run('openPlayStats()'); alerts.length = 0; await run('rvStart(__card)'); check('pendiente: avisa y no abre', /analizando/.test(alerts[0]) && run('rvSt') === null && run('tab') === 'play');
  net['/ai/review'] = { state: 'ready', mistakes: [] }; await run('rvStart(__card)'); check('sin errores: queda repasada', run("dbQueryOne('SELECT result FROM game_reviews', []).result") === '[]' && /Sin errores/.test(alerts[1]));
  delete net['/ai/review']; const bt = new El(); ctx.__b = bt; await run('rvStart(__card, __b)'); check('servidor antiguo: avisa y el botón vuelve', /No se pudo abrir/.test(alerts[2]) && bt.disabled === false);

  // ── fila: cuándo se ve 🎓 ──
  const row = (c, rev) => { ctx.__c = Object.assign({ id: 'x', at: '2026-12-17T12:00:00Z', dot: '', opp: '', hc: '', result: '', tone: '', time: null, info: [], status: 'poll', noan: '', persp: 'B' }, c); ctx.__r = rev; return run('mgHistoryRow(__c, () => {}, __r, { e: null, avg: {} })').children[0].children.find(e => e.dataset.rvId); };
  check('🎓: oculto hasta que esté analizada; visible si ya se repasó', row({}).style.display === 'none' && row({}, { result: '[]', reviewed_at: '2026-12-17T12:00:00Z' }).style.display !== 'none');
  check('🎓: no en partidas contra otra persona ni en las que no se analizan', !row({ persp: null }) && !row({ noan: 'x', status: 'none' }));
  const b1 = row({}); ctx.document.querySelectorAll = () => [b1]; run("aiAnSt.map = { x: { state: 'done' } }; mgPaintReviewBtns()"); const v1 = b1.style.display; run("aiAnSt.map = { x: { state: 'running' } }; mgPaintReviewBtns()");
  check('🎓 aparece con el ✓', v1 === '' && b1.style.display === 'none');

  // ── sync ──
  run("dbExec('DELETE FROM game_reviews')"); ctx.__cu = {};
  const S = (o) => Object.assign({ id: 'a', reviewed_at: '2026-12-17T10:00:00Z', result: '[]', updated_at: '2026-12-17T10:00:00Z', server_at: '2026-12-17T10:00:05Z' }, o);
  run("localReviewSave('mio', [{ n: 1, ok: true, tries: 1 }])");
  net['/sync/game_reviews/pull'] = { game_reviews: [S()] }; net['/sync/game_reviews/push'] = { ok: true }; calls.length = 0; await run('syncGameReviews(__cu)');
  const ps = calls.find(c => c.u.endsWith('push'));
  check('sync: baja lo de otros, sube lo mío y avanza el cursor', run("dbQueryOne('SELECT COUNT(*) AS c FROM game_reviews WHERE synced=1', []).c") === 2 && ps.body.game_reviews.length === 1 && ps.body.game_reviews[0].id === 'mio' && ctx.__cu.last_game_reviews_sync === '2026-12-17T10:00:05Z', J(ps));
  net['/sync/game_reviews/pull'] = { game_reviews: [S({ id: 'mio', updated_at: '2020-01-01T00:00:00Z' })] }; await run('syncGameReviews({})');
  check('sync: uno más viejo no pisa el mío', run("dbQueryOne('SELECT result FROM game_reviews WHERE id=?', ['mio']).result") !== '[]');
  run("localReviewSave('mio', [])"); net['/sync/game_reviews/push'] = { __st: 500 }; ctx.__cu = {}; net['/sync/game_reviews/pull'] = { game_reviews: [S({ id: 'b', server_at: '2027-01-01T00:00:00Z' })] }; await run('syncGameReviews(__cu)');
  check('sync: push fallido, sigue pendiente y el cursor no avanza', run("dbQueryOne('SELECT synced FROM game_reviews WHERE id=?', ['mio']).synced") === 0 && J(ctx.__cu) === '{}');
  // se repasa otra vez justo mientras se sube: lo nuevo sigue pendiente
  net['/sync/game_reviews/pull'] = { game_reviews: [] }; net['/sync/game_reviews/push'] = () => { run("localReviewSave('mio', [{ n: 9, ok: true, tries: 1 }])"); return { ok: true }; }; await run('syncGameReviews({})');
  check('sync: lo repasado durante la subida no se da por subido', run("dbQueryOne('SELECT synced FROM game_reviews WHERE id=?', ['mio']).synced") === 0);
  delete net['/sync/game_reviews/pull']; calls.length = 0; let sErr = null; try { await run('syncGameReviews({})'); } catch (e) { sErr = e; }
  check('sync: servidor antiguo, ni error ni intento de subida', sErr === null && calls.length === 1, sErr || J(calls));
  net['/ai/review'] = () => { els['ai-stats-overlay'].style.display = 'none'; return { state: 'ready', ok_loss: 2, mistakes: LIST }; }; run('openPlayStats(); tab = "play"'); await run('rvStart(__card)');
  check('si se cerró la ventana mientras respondía, no se abre solo', run('rvSt') === null && run('tab') === 'play');
  console.log(`\n${fails.length ? 'FALLOS: ' + fails.length : 'RESULTADO REPASO: TODO OK'}`); process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
