#!/usr/bin/env node
/* FP7–FP10 (docs/WORKPLAN_PARTIDAS.md): js/my_games.js — ficha común, fila del histórico, sync de my_games,
 * cuenta de Fox y bajada. Ejecuta el código REAL (board_core, ai_pure y my_games) con sql.js y un DOM mínimo.
 *     node tests/test_my_games.js      (sql.js en tests/node_modules) */
'use strict';
process.env.TZ = 'Europe/Paris';
const fs = require('fs'), path = require('path'), vm = require('vm');
const initSqlJs = require('sql.js');
const ROOT = path.join(__dirname, '..');
const rd = f => fs.readFileSync(path.join(ROOT, f), 'utf8').replace(/\r\n/g, '\n');
const html = rd('tsumevault.html');
const fails = [];
function check(name, cond, extra = '') { console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : '  ' + String(extra).slice(0, 500))); if (!cond) fails.push(name); }
const J = JSON.stringify;
function grab(sig) { const a = html.indexOf('    ' + sig); if (a < 0) throw new Error('no encontrado: ' + sig); return html.slice(a, html.indexOf('\n    }\n', a) + 6); }

class El {
  constructor(tag) { this.tag = tag; this.style = {}; this.dataset = {}; this.children = []; this.className = ''; this.title = ''; this._t = ''; this.on = {}; this.scrollTop = 0; }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener(k, f) { this.on[k] = f; }
  set textContent(v) { this._t = String(v); this.children = []; }
  get textContent() { return this._t + this.children.map(c => c.textContent).join(''); }
  all() { return [this, ...this.children.flatMap(c => c.all())]; }
  focus() { } blur() { } click() { } remove() { }
}

(async () => {
  const SQL = await initSqlJs();
  const store = {}, els = {}, calls = [];
  let net = {};
  const ctx = {
    console, setTimeout, clearTimeout, Promise, JSON, Math, Date, Map, Set, URL, encodeURIComponent, AbortSignal: { timeout: () => undefined },
    localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
    navigator: { userAgent: 'node' }, matchMedia: () => ({ matches: false, addEventListener() { } }), Audio: function () { }, Image: function () { },
    document: { createElement: t => new El(t), getElementById: id => els[id] || null, querySelectorAll: () => [], querySelector: () => null, activeElement: null, addEventListener() { }, body: new El('body') },
    confirm: () => true, alert() { }, innerWidth: 400,
    fetch: async (url, o = {}) => {
      const u = String(url).replace(/^https?:\/\/[^/]+/, ''), key = (o.method || 'GET') + ' ' + u.split('?')[0], body = o.body ? JSON.parse(o.body) : null;
      calls.push({ key, u, body });
      const h = net[key];
      if (!h) return { ok: false, status: 404, json: async () => ({ error: 'not found' }) };
      const r = typeof h === 'function' ? await h(body, u) : h;
      if (r instanceof Error) throw r;
      return { ok: !r.__st, status: r.__st || 200, json: async () => r };
    },
  };
  ctx.window = ctx; ctx.self = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  const run = c => vm.runInContext(c, ctx);
  run('var WGo = { B: 1, W: -1, Board: { drawHandlers: {} } };');
  for (const f of ['js/board_core.js', 'js/ai_pure.js', 'js/my_games.js', 'js/review_mistakes.js', 'js/game_stats.js']) vm.runInContext(rd(f), ctx, { filename: f });
  run('var db = null, SQLDB = null, syncInProgress = false, aiAnSt = { timer: null, map: {} }, aiStatusInfo = {}, aiStrengths = { a: 1 };');
  for (const s of ['function dbExec(', 'function dbQuery(', 'function dbQueryOne(', 'function createSchema(', 'function getSyncMeta(', 'function setSyncMeta(', 'function focusStamp(']) run(grab(s));
  run(`var syncs = 0, saves = 0, opened = null, deleted = [];
    function scheduleSaveDB() { saves++; } async function tryAutoSync() { syncs++; return true; } function aiStatsFetchStatus() {} function aiStatsPaintStatus() {}
    function aiRefreshStatus() {} function renderAiStats() { document.getElementById('ai-stats-body').textContent = 'PAGINA IA'; } function switchTab(t) { opened = [t]; } function gmOpenGame(g) { opened.push(g); gmCurrentGame = g; } function switchToPanel() { opened.push('panel'); } var gmCurrentGame = null, gmActive = false;`);
  for (const id of ['ai-stats-overlay', 'ai-stats-body', 'play-stats-src', 'cfg-overlay']) els[id] = new El('div');
  els['cfg-overlay'].classList = { contains: () => false };
  ctx.db = new SQL.Database(); run('createSchema()');

  // ── tabla ──
  const ddls = [...html.matchAll(/CREATE TABLE IF NOT EXISTS my_games \([^;']*\)/g)].map(m => m[0]);
  check('la tabla se crea igual en una instalación nueva y en una existente', ddls.length === 2 && ddls[0] === ddls[1], ddls.length);
  const cols = run("dbQuery('PRAGMA table_info(my_games)', [])").map(r => r.name);
  check('columnas = las que se sincronizan + synced', J(cols) === J([...run('MY_GAME_COLS'), 'synced']), J(cols));
  check('el service worker guarda js/my_games.js', rd('sw.js').includes("'/tsumevault/js/my_games.js'"));

  // ── fichas ──
  const FX = { id: 'fox:1', source: 'fox', account: '77', played_at: '2026-12-07T23:30:00Z', duration_s: 247, my_color: 'B', my_rank: '16k', opp_name: '迷失的兔子', opp_rank: '18k', handicap: 0, komi: 7.5,
    rules: 'chinese', won: 1, score: null, end_type: 'resign', moves: 99, size: 19, ranked: 1, analyze: 1, sgf: '(;SZ[19])', deleted: 0, updated_at: '2026-12-08T04:30:00Z', server_at: '2026-12-08T04:30:00Z' };
  const card = (o) => run(`mgCardServer(${J(Object.assign({}, FX, o))})`);
  let c = card({});
  check('Fox: ganada por abandono, negras, igualada sin H', c.result === 'ganada' && c.tone === 'win' && c.info.includes('abandono') && c.dot === '●' && c.hc === '' && c.persp === 'B', J(c));
  check('Fox: fecha en hora local (pasa al día 8)', c.name.startsWith('2026-12-08 · Fox · 迷失的兔子 18k') && c.file.startsWith('fox_2026-12-08_'), c.name);
  check('Fox: datos del desplegable', c.info.join(' · ') === '迷失的兔子 18k · tú 16k · 99 jugadas · 4 min 7 s · abandono · komi 7.5 · chinas', c.info);
  c = card({ won: 0, score: -77.5, end_type: 'score', my_color: 'W', handicap: 1 });
  check('Fox: perdida por puntos con handicap 1', c.result === '-77.5' && c.tone === 'loss' && c.info.includes('por puntos') && c.hc === 'H1' && c.dot === '○', J(c));
  check('Fox: ganada por puntos lleva +', card({ score: 3.5, end_type: 'score' }).result === '+3.5');
  c = card({ won: null, end_type: 'other', komi: null, rules: 'other', size: 13, ranked: 0, duration_s: null, analyze: 0 });
  check('Fox: rara — sin ganador, sin análisis y con su motivo', c.result === 'sin ganador' && c.tone === '' && c.status === 'none' && /No se analiza/.test(c.noan) && c.info.join(' · ').endsWith('13×13 · amistosa'), J(c));
  check('Fox: nombre de fichero sin caracteres prohibidos', !/[\\/:*?"<>|\s]/.test(card({ opp_name: 'a/b:c* d' }).file), card({ opp_name: 'a/b:c* d' }).file);
  const AI = { uuid: 'u1', played_at: '2026-12-10T18:00:00Z', my_color: 'W', ai_level: 'katago:rank_9k', handicap: -3, end_type: 'resign_me', score: -33, sgf: '(;SZ[19])' };
  const ai = (o) => run(`mgCardAi(${J(Object.assign({}, AI, o))}, l => aiLevelName(l, {}))`);
  c = ai({});
  check('IA: misma ficha que antes', c.name === '2026-12-10 · IA 9k · H-3 · -33' && c.file === 'tsumevault_2026-12-10_9k.sgf' && c.hc === '-3' && J(c.info) === J(['0 jugadas', 'abandono']) && c.tone === 'loss' && c.persp === 'W', J(c));
  c = ai({ ai_level: 'human:local', my_color: 'B', handicap: 0, end_type: 'resign_ai', score: 3 });
  check('IA: contra humano, sin color ni perspectiva', c.dot === '' && c.tone === '' && c.persp === null && J(c.info) === J(['0 jugadas']) && c.name === '2026-12-10 · Humano · H0 · B+R', J(c));
  const real = JSON.parse(rd('tests/fox_sgf_fixtures.json')).games.find(g => g.name === 'puntos').sgf;
  c = card({ sgf: real, score: -77.5, won: 0, end_type: 'score' });
  check('SGF de Fox para el visor: 77.5 puntos y 18k, y nada más cambia', c.sgf.includes('RE[B+77.5]') && c.sgf.includes('BR[18k]WR[18k]')
    && c.sgf.replace('RE[B+77.5]', 'RE[B+38.75]').replace('BR[18k]WR[18k]', 'BR[18级]WR[18级]') === real, c.sgf.slice(0, 220));
  check('SGF de Fox: un abandono no se toca, y los dan salen con d', card({ sgf: '(;BR[3段]RE[B+R];B[pd])' }).sgf === '(;BR[3d]RE[B+R];B[pd])');
  check('duraciones', J([0, null, 59, 60, 3700].map(s => run(`mgDuration(${s})`))) === J(['', '', '59 s', '1 min 0 s', '1 h 1 min']));

  // ── fila ──
  const M = { n: 60, acc: 71.3, all: 3.4, loss: [1, 2, 3], cnt: [25, 25, 10], bl: 4, rep: 12 };
  const mk = (cd, entry) => { ctx.__c = cd; ctx.__en = entry; return run('mgHistoryRow(__c, (id) => deleted.push(id), null, { e: __en, avg: gsAverages(__en ? [__en] : []), shared: true })'); };
  const entry = (o, m) => { ctx.__gg = Object.assign({}, FX, o); ctx.__mm = m ? { 'fox:1': m } : {}; return run('gsFromServer([__gg], __mm)[0]'); };
  const row = (o, m = M) => mk(card(o), entry(o, m)), toggle = (e, v) => { e.open = v; e.on.toggle(); };
  let r = row({}); const find = (e, t) => e.all().find(x => x.tag === 'button' && x.textContent === t);
  check('fila: lleva el identificador para el ✓ y 👁, y el resto solo al desplegar', r.all().some(e => e.dataset.anUuid === 'fox:1') && find(r, '👁') && !find(r, '⬇') && !find(r, '🗑') && r.children.length === 1);
  check('línea: fecha corta, color, rival, resultado y accuracy con su tooltip', r.textContent.startsWith('▸08-12●18kganada71.3') && r.all().some(e => e.textContent === '71.3' && e.title === 'Accuracy'), r.textContent);
  toggle(r, true);
  check('desplegada: flecha, botones, números y datos', r.textContent.startsWith('▾') && find(r, '⬇') && find(r, '🗑') && /Pérdida por jugada3.403.40/.test(r.textContent) && /Errores graves44.0/.test(r.textContent) && r.textContent.includes('2026-12-08 00:30 · 迷失的兔子 18k · tú 16k · 99 jugadas') && !/Pendiente/.test(r.textContent), r.textContent);
  toggle(r, false); toggle(r, true);
  check('volver a desplegar no duplica el contenido', r.children.length === 2);
  check('al repintar la lista sigue desplegada', row({}).open === true && !!find(row({}), '🗑'));
  toggle(r, false);
  check('y plegada, sigue plegada', !row({}).open);
  let w = row({}, null); toggle(w, true);
  check('sin el análisis del PC: lo dice, sin accuracy y con los segundos', /Pendiente del análisis del PC/.test(w.textContent) && !/Accuracy|Pérdida/.test(w.textContent) && /Segundos \(los dos\)/.test(w.textContent), w.textContent); toggle(w, false);
  w = row({ analyze: 0 }, null); toggle(w, true);
  check('la que no se analiza dice por qué, no «pendiente»', /No se analiza/.test(w.textContent) && !/Pendiente/.test(w.textContent), w.textContent); toggle(w, false);
  const clk = '(;SZ[19]OT[3x30 byo-yomi]TM[600];B[aa]TT[10]TS[1];W[bb];B[cc]TT[20]OB[3]BL[30])';
  ctx.__ag = Object.assign({}, AI, { my_color: 'B', sgf: clk });
  w = mk(ai({ my_color: 'B', sgf: clk }), run('gsFromAi([__ag], {})[0]')); toggle(w, true);
  check('IA: reloj, byoyomi y esperas saltadas en el desplegable, sin repetir la media', /3 jugadas · abandonoreloj 10 min \+ 3 × 30 s · entraste en byoyomi en la jugada 3 · te saltaste la espera 1 vez/.test(w.textContent) && !/Media pensada/.test(w.textContent), w.textContent); toggle(w, false);
  w = mk(ai({ ai_level: 'human:local', my_color: 'B', sgf: clk }), null); toggle(w, true);
  check('contra otra persona: sin números ni «pendiente», con la media de tiempo en texto', !/Pendiente|Accuracy|Pérdida/.test(w.textContent) && /Media pensada por jugada/.test(w.textContent), w.textContent); toggle(w, false);
  toggle(r, true);
  check('fila: la que no se analiza no pregunta y sale –', !row({ analyze: 0 }).all().some(e => e.dataset.anUuid) && row({ analyze: 0 }).textContent.includes('–'));
  find(r, '👁').on.click();
  check('👁: visor con mi color, estado y nombre', run('opened[0]') === 'games' && run('opened[1].persp') === 'B' && run('opened[1].uuid') === 'fox:1' && run('opened[1].noan') === '');
  find(row({ analyze: 0 }), '👁').on.click();
  check('👁 de una no analizable: sin estado y con el motivo', run('opened[1].uuid') === null && /No se analiza/.test(run('opened[1].noan')));
  find(r, '🗑').on.click(); ctx.confirm = () => false; find(r, '🗑').on.click(); ctx.confirm = () => true;
  check('🗑: pide confirmación', J(run('deleted')) === J(['fox:1']));

  // ── sync ──
  const pull = async (rows) => { net['GET /sync/my_games/pull'] = { my_games: rows }; ctx.__cu = {}; calls.length = 0; await run('syncMyGames(__cu)'); return ctx.__cu; };
  let cu = await pull([FX, Object.assign({}, FX, { id: 'fox:2', played_at: '2026-12-09T10:00:00Z', server_at: '2026-12-09T11:00:00Z' }), Object.assign({}, FX, { id: 'fox:3', account: '99' })]);
  check('sync: guarda y avanza el cursor con server_at', run("dbQueryOne('SELECT COUNT(*) AS c FROM my_games', []).c") === 3 && cu.last_my_games_sync === '2026-12-09T11:00:00Z' && calls.length === 1, J(cu));
  check('lista: solo las de la cuenta, la más reciente primero', J(run("localMyGames('fox', '77')").map(x => x.id)) === J(['fox:2', 'fox:1']));
  check('la fila guardada conserva nulos y números', run("localMyGames('fox', '77')")[1].score === null && run("localMyGames('fox', '77')")[1].komi === 7.5);
  run("setSyncMeta('last_my_games_sync', '2026-12-09T11:00:00Z')");
  run("localMyGameDelete('fox:1')");
  net['POST /sync/my_games/push'] = { __st: 500 };
  cu = await pull([Object.assign({}, FX, { server_at: '2026-12-10T00:00:00Z' })]);
  check('borrado local: lo del servidor, más viejo, no lo pisa', run("localMyGames('fox', '77')").length === 1);
  check('push fallido: sigue pendiente y el cursor no avanza', run("dbQueryOne('SELECT synced FROM my_games WHERE id=?', ['fox:1']).synced") === 0 && !cu.last_my_games_sync, J(cu));
  check('el cursor guardado se usa en la petición', calls[0].u.includes(encodeURIComponent('2026-12-09T11:00:00Z')), calls[0].u);
  net['POST /sync/my_games/push'] = { ok: true };
  await pull([]);
  const pushed = calls.find(x => x.key.startsWith('POST')).body.my_games;
  check('push: solo id, deleted y updated_at, y queda confirmado', pushed.length === 1 && J(Object.keys(pushed[0])) === J(['id', 'deleted', 'updated_at']) && pushed[0].deleted === 1 && run("dbQueryOne('SELECT COUNT(*) AS c FROM my_games WHERE synced=0', []).c") === 0, J(pushed));
  await pull([Object.assign({}, FX, { id: 'fox:2', deleted: 1, updated_at: '2027-01-01T00:00:00Z' })]);
  check('un borrado hecho en otro dispositivo llega aquí', run("localMyGames('fox', '77')").length === 0);
  run("dbExec('DELETE FROM my_games')"); await pull([]);
  check('tabla vacía: se ignora el cursor y se pide todo', calls[0].u.includes('1970'), calls[0].u);
  delete net['GET /sync/my_games/pull']; ctx.__cu = {}; await run('syncMyGames(__cu)');
  check('servidor antiguo (404): no hace nada', J(ctx.__cu) === '{}');

  // ── cuenta de Fox ──
  store.fox_uid = '533114086'; calls.length = 0;
  net['GET /fox/account'] = { account: '', import: {} }; net['POST /fox/account'] = (b) => ({ account: b.account, import: {} });
  await run('foxMoveUid()');
  check('el UID del móvil sube al servidor y se borra de aquí', calls.some(x => x.key === 'POST /fox/account' && x.body.account === '533114086') && !('fox_uid' in store) && run('foxAccount().account') === '533114086', J(calls));
  store.fox_uid = '1'; net['GET /fox/account'] = { account: '533114086', import: {} }; calls.length = 0; await run('foxMoveUid()');
  check('si el servidor ya tiene UID, manda ese', !calls.some(x => x.key.startsWith('POST')) && !('fox_uid' in store) && run('foxAccount().account') === '533114086');
  store.fox_uid = '5'; net['GET /fox/account'] = new TypeError('x'); let threw = false; try { await run('foxMoveUid()'); } catch (e) { threw = true; }
  check('sin conexión, el UID no se pierde', threw && store.fox_uid === '5'); delete store.fox_uid;

  // ── página y bajada ──
  net['GET /fox/account'] = { account: '533114086', last_ok_at: null, import: {} };
  store.play_stats_src = 'raro'; check('página desconocida → IA', run('psSource()') === 'ai'); delete store.play_stats_src;
  run('openPlayStats()');
  check('se abre en IA la primera vez', els['ai-stats-body'].textContent === 'PAGINA IA' && els['play-stats-src'].textContent === 'IAFox');
  els['play-stats-src'].children[1].on.click();
  check('al pulsar Fox se cambia y se recuerda', store.play_stats_src === 'fox' && /Histórico \(0\)/.test(els['ai-stats-body'].textContent), els['ai-stats-body'].textContent);
  let polls = 0;
  net['POST /fox/import'] = { started: true };
  net['GET /fox/import'] = () => (++polls < 2 ? { running: true, done: 1, total: 3 } : { running: false, done: 3, total: 3, new: 2, skipped: 1, error: null });
  run('syncs = 0'); const p1 = run('foxImport()'); run('foxImport()'); await p1;
  check('dos toques seguidos lanzan una sola bajada', calls.filter(x => x.key === 'POST /fox/import').length === 1);
  for (let i = 0; i < 60 && run('foxSt.imp'); i++) await new Promise(z => setTimeout(z, 100));
  await new Promise(z => setTimeout(z, 50));
  check('al acabar: mensaje y sincronización', /2 partidas nuevas · 1 que no se pudieron leer/.test(els['ai-stats-body'].textContent) && run('syncs') >= 1, els['ai-stats-body'].textContent);
  check('textos de la bajada', run("foxImportText({ new: 0 })") === 'Sin partidas nuevas' && run("foxImportText({ new: 1, error: 'Fox no responde' })") === '⚠ Fox no responde · 1 partida nueva');
  net['POST /fox/import'] = new TypeError('x'); await run('foxImport()');
  check('sin conexión: aviso y el botón vuelve', run('foxSt.imp') === null && /sin conexión/.test(run('foxSt.msg')));
  run('closePlayStats()'); check('cerrar', !run('playStatsOpen()'));

  // ── volver del visor al listado ──
  net['GET /sync/my_games/pull'] = { my_games: [] };
  await pull([Object.assign({}, FX, { account: '533114086' }), Object.assign({}, FX, { id: 'fox:2', account: '533114086' })]);
  run('openPlayStats()'); els['ai-stats-body'].scrollTop = 321;
  const marks = () => els['ai-stats-body'].all().filter(e => e.dataset.mark), rowOf = () => els['ai-stats-body'].all().filter(e => e.dataset.anUuid === 'fox:2').length;
  check('anti-vacuo: dos partidas y ninguna marcada', rowOf() === 1 && marks().length === 0);
  run('gmActive = true'); check('Escape no vuelve con la ventana abierta', run('mgCanGoBack()') === false);
  const eyes = els['ai-stats-body'].all().filter(e => e.tag === 'button' && e.textContent === '👁'); eyes[1].on.click();
  check('👁 guarda adónde volver', J(run('gmCurrentGame.back')) === J({ src: 'fox', scroll: 321, id: run('gmCurrentGame.uuid') }) && !run('playStatsOpen()'), J(run('gmCurrentGame.back')));
  check('Escape vuelve con la partida a la vista', run('mgCanGoBack()') === true);
  run('gmActive = false'); check('Escape no vuelve desde otra pestaña', run('mgCanGoBack()') === false);
  store.play_stats_src = 'ai'; els['ai-stats-body'].scrollTop = 0; run('mgBackToList()');
  check('☰◀: misma página, misma altura y solo esa marcada', store.play_stats_src === 'fox' && run('playStatsOpen()') && els['ai-stats-body'].scrollTop === 321 && marks().length === 1 && J(run('opened')) === J(['play', 'panel']), `${els['ai-stats-body'].scrollTop} ${marks().length}`);
  run('closePlayStats(); openPlayStats()'); check('al abrir de nuevo, sin marca y arriba', marks().length === 0 && els['ai-stats-body'].scrollTop === 0);
  run('closePlayStats(); gmCurrentGame = { name: "x" }; mgBackToList()'); check('partida de una colección: no hay vuelta', !run('playStatsOpen()') && run('gmActive = true, mgCanGoBack()') === false);

  // ── mi rango llega a Rendimiento ──
  const uid = run('foxAccount().account'), third = () => { run('openPlayStats()'); const t = els['ai-stats-body'].all().filter(e => e.tag === 'tr')[0]; return t ? t.children.map(e => e.textContent)[4] : 'sin tabla'; };
  ctx.__u = uid; run("foxSt.data = { uid: __u, rank: '14k', seq: '-+', window: 12 }"); check('Rendimiento lleva la columna de mi rango de Fox', !!uid && third() === '14k', third());
  run("foxSt.data = { uid: '1', rank: '9k' }"); check('el rango de otro usuario no vale', third() === undefined, third());
  run('foxSt.data = null'); check('sin rango no hay columna', third() === undefined, third());

  console.log(`\n${fails.length ? 'FALLOS: ' + fails.length : 'RESULTADO MY_GAMES: TODO OK'}`);
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
