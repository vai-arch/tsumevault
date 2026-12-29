// VA1–VA5: funciones puras de js/videos.js.  node tests/test_videos_page.js   (el recorrido en Chrome: test_videos_browser.py)
const fs = require('fs'), path = require('path'), vm = require('vm');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra !== undefined ? '  ' + JSON.stringify(extra) : '')); if (!cond) FAILS++; }
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const ROOT = path.join(__dirname, '..'), ctx = { console, VD_NO_INIT: true }; ctx.globalThis = ctx; vm.createContext(ctx);
for (const f of ['page_ui.js', 'videos.js']) vm.runInContext(fs.readFileSync(path.join(ROOT, 'js', f), 'utf8'), ctx, { filename: f });
const R = (c) => vm.runInContext(c, ctx), S = (o) => `Object.assign(vdEmptyState(), ${JSON.stringify(o)})`, P = (o, ...a) => R(`vdListPath(${S(o)}${a.map(x => ',' + x).join('')})`);

check('estado roto o de otra versión: vacío', eq(R('vdSanitizeState("x")'), R('vdEmptyState()')) && eq(R('vdSanitizeState({ tab: "z", seen: 5, ch: 3, tags: "1", sort: "x", cv: { c: 1 } })'), R('vdEmptyState()')));
check('estado: se queda lo válido y no recuerda la búsqueda', eq(R('vdSanitizeState({ tab: "ch", seen: "1", ch: "UC1", tags: [1, "2", 3], q: "hola", cq: "x", cv: { c: "UC1", p: "PL1" }, show: "extra" })'),
  R('Object.assign(vdEmptyState(), { tab: "ch", seen: "1", ch: "UC1", tags: [1, 3], cv: { c: "UC1", p: "PL1" }, show: "extra" })')));
check('ruta: biblioteca', P({}) === '/videos/library?seen=0&offset=0&limit=60', P({}));
check('ruta: biblioteca con todo', P({ seen: 'all', ch: 'UC1', pl: 'PL&1', tags: [3, 4], q: ' ko & seki ' }, 60) === '/videos/library?seen=all&channel=UC1&playlist=PL%261&tags=3%2C4&q=ko%20%26%20seki&offset=60&limit=60', P({ seen: 'all', ch: 'UC1', pl: 'PL&1', tags: [3, 4], q: ' ko & seki ' }, 60));
check('ruta: canales sin lista de vídeos', P({ tab: 'ch' }) === null && P({ tab: 'ch', cv: { c: 'UC1' } }) === null);
check('ruta: catálogo', P({ tab: 'ch', cv: { c: 'UC1', set: 'none' }, cq: 'a' }, 0, 200) === '/videos/catalog?channel=UC1&set=none&q=a&offset=0&limit=200' && P({ tab: 'ch', cv: { c: 'UC1', p: 'PL1' } }) === '/videos/catalog?playlist=PL1&offset=0&limit=60');
check('ruta: copias (el códec solo en las hechas) y novedades', P({ tab: 'cp', show: 'errors', codec: 'h264' }) === '/videos/copies?sort=mbmin&show=errors&offset=0&limit=60' && P({ tab: 'new' }) === '/videos/news?offset=0&limit=60');
check('duraciones', eq(R('[0, 59, 60, 1398, 3600, 13913, null].map(vdDur)'), ['0:00', '0:59', '1:00', '23:18', '1:00:00', '3:51:53', '0:00']));
check('tamaños', eq(R('[92274688, 1073741824, 268435456000].map(vdSize)'), ['88 MB', '1.0 GB', '250 GB']));
check('empieza un poco antes de donde se dejó; lo visto, desde el principio', eq(R('[{ half: true, pos: 300.7 }, { half: true, pos: 2 }, { half: false, pos: 9 }, { half: true, pos: 300, seen_at: "x" }].map(vdStart)'), [297, 0, 0, 0]));
check('barra de avance', eq(R('[{ half: true, pos: 300, dur: 1200 }, { half: false, pos: 300, dur: 1200 }, { half: true, pos: 5, dur: 0 }].map(vdPct)'), [25, 0, 0]));
check('enlace a YouTube con el segundo', R('vdYtUrl("abc", 0.4)') === 'https://www.youtube.com/watch?v=abc' && R('vdYtUrl("abc", 61.9)') === 'https://www.youtube.com/watch?v=abc&t=61s');
const V = (o) => JSON.stringify({ id: 'a', channel: 'Alfa', pub: '2026-12-01T00:00:00Z', kind: 'video', state: 'ok', embed: 1, ...o }), M = (o, t) => R(`vdMeta(${V(o)}, '${t}')`).map(x => x[0]);
check('marcas de una fila', eq(M({ kind: 'live', members: 1, other: true, state: 'gone', lib: 1, cp: 'ok' }, 'ch'), ['gone', 'live', 'members', 'other channel', '⬇', 'Alfa', '2026-12-01']) && eq(M({}, 'lib'), ['Alfa', '2026-12-01']), M({}, 'lib'));
check('sin copia: se ve en la fila (no si es de miembros, si no se sabe aún o si no es tuyo)', eq([{ lib: 1, copy: 0 }, { lib: 1, copy: 1 }, { lib: 1, copy: null }, { copy: 0 }, { lib: 1, copy: 0, members: 1 }, { lib: 1, copy: 0, cp: 'ok' }].map(o => M(o, 'lib').includes('no copy')), [true, false, false, false, false, false]));
check('el botón de la copia dice cómo está', eq([{ copy: 1 }, { copy: 0 }, { copy: 1, cp: 'retry' }, { copy: 1, cp: 'impossible' }, { copy: 0, cp: 'ok' }].map(o => R(`vdCopyState(${JSON.stringify(o)})`)[0]), ['⬇ Will be copied', '⬇ No copy', '⬇ Will be copied', '⬇ Copy failed', '⬇ Copied']));
const CI = (o) => ({ copy_info: { status: 'ok', mb_per_min: 10, size: 314572800, vcodec: 'h264', height: 720, ...o } });
check('copias: MB/min, tamaño y códec; se señala lo que conviene convertir', eq(R(`vdMeta(${V(CI())}, 'cp')`).map(x => [x[0], x[1]]), [['10.0 MB/min', 'r'], ['300 MB', ''], ['h264 720p', '']]) && R(`vdMeta(${V(CI({ vcodec: 'av1' }))}, 'cp')`)[0][1] === 'k' && R(`vdMeta(${V(CI({ mb_per_min: 3 }))}, 'cp')`)[0][1] === 'k');
check('copias que no han salido: qué pasó', M(CI({ status: 'impossible', error: 'Age' }), 'cp').join() === 'no copy possible,Age' && M(CI({ status: 'retry', next_try: '2026-12-24T01:00:00Z', error: 'x' }), 'cp')[0] === 'retry 2026-12-24');
const Q = (vs, o) => R(`vdSections(${JSON.stringify(vs)}, ${S(o)})`).map(r => r.sec !== undefined ? '#' + r.sec : r.v.id);
const vs = [{ id: 'a', half: true }, { id: 'b', half: false }, { id: 'c', half: false }];
const NX = (vs, id) => { const r = R(`vdNext(${JSON.stringify(vs)}, ${JSON.stringify(vs.find(v => v.id === id))})`); return r && r.id; };
const cu = [{ id: 'c5', ord: 5 }, { id: 'c1', ord: 1 }, { id: 'c2', ord: 2 }, { id: 'c6', ord: 6 }], su = [{ id: 'x' }, { id: 'y' }];
check('Next: con playlist, el del curso aunque esté en Continue; si no, el de debajo', eq([NX(cu, 'c5'), NX(cu, 'c1'), NX(cu, 'c2'), NX(cu, 'c6')], ['c6', 'c2', 'c5', null]) && eq([NX(su, 'x'), NX(su, 'y')], ['y', null]));
check('separadores solo si hay algo a medias', eq(Q(vs, {}), ['#Continue', 'a', '#To watch', 'b', 'c']) && eq(Q(vs.slice(1), {}), ['b', 'c']) && eq(Q(vs, { pl: 'P' }), ['#Continue', 'a', '#To watch', 'b', 'c']) && eq(Q(vs, { seen: 'all' }), ['#Continue', 'a', '#The rest', 'b', 'c']), Q(vs, {}));
check('por qué no se puede ver, y dónde está la copia', R(`vdNope(${V({ state: 'gone', cp: 'ok', cp_file: 'Alfa/x.mkv' })}, 0)`).includes('no longer') && R(`vdNope(${V({ state: 'gone', cp: 'ok', cp_file: 'Alfa/x.mkv' })}, 0)`).includes('Alfa/x.mkv') && R(`vdNope(${V()}, 150)`).includes('does not allow') && R(`vdNope(${V({ members: 1 })}, 2)`).includes('members'));
// service worker: la página se guarda y los datos no se tocan
const sw = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
check('service worker: página en caché, API excluida y su copia sin conexión conservada', sw.includes("'/tsumevault/videos.html'") && sw.includes("'/tsumevault/js/videos.js'") && sw.includes("startsWith('/videos/')") && /KEEP_CACHES = \[[^\]]*tsumevault-videos-data/.test(sw) && !'/tsumevault/videos.html'.startsWith('/videos/'));
console.log(`\nRESULTADO VIDEOS (página): ${N - FAILS}/${N} PASS`);
process.exit(FAILS ? 1 : 0);
