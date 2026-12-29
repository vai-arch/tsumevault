// C3: ⚙ con todas las secciones plegables, hermanas (misma sangría), cerradas por
// defecto y recordadas una a una; indicadores en los títulos de Sync, Etiquetas y
// Cache offline. Comprueba el HTML y el código REAL con un DOM mínimo simulado.
//
//     node tests/test_cfg_folds.js
const vm = require('vm');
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

// ── 1. Estructura del HTML ──────────────────────────────────────────────────
const bodyA = html.indexOf('<div id="cfg-modal-body">'), bodyB = html.indexOf('<!-- STATS MODAL -->');
const body = html.slice(bodyA, bodyB);
check('anti-vacío: encontrado el cuerpo del modal', bodyA > 0 && bodyB > bodyA && body.length > 1000);

// Recorre las etiquetas div/details y anota a qué profundidad abre cada <details>.
const SECTIONS = [['cfg-board', 'Tablero y piedras'], ['cfg-sync', 'Sync'], ['cfg-srv', 'Servidor'],
  ['cfg-params', 'Parámetros'], ['cfg-tags', 'Etiquetas (tags)'], ['cfg-cache', 'Cache offline']];
const found = [];   // { id, depth, start, end, openTag }
{
  const re = /<(\/?)(div|details)\b[^>]*>/g; let m, depth = 0; const stack = [];
  while ((m = re.exec(body))) {
    if (!m[1]) {
      depth++;
      const id = (m[0].match(/\bid="([^"]+)"/) || [])[1];
      stack.push({ tag: m[2], id, depth, start: m.index, openTag: m[0] });
    } else {
      const top = stack.pop();
      if (top && top.tag === 'details') found.push({ ...top, end: re.lastIndex });
      depth--;
    }
  }
}
found.sort((a, b) => a.start - b.start);
check('hay exactamente seis secciones plegables, en el orden pedido', JSON.stringify(found.map(f => f.id)) === JSON.stringify(SECTIONS.map(s => s[0])), found.map(f => f.id).join(','));
check('todas al mismo nivel (ninguna dentro de otra: misma sangría)', found.length === 6 && found.every(f => f.depth === found[0].depth) && found[0].depth === 2, found.map(f => f.id + ':' + f.depth).join(','));
check('todas son cfg-section cfg-fold y cerradas por defecto', found.every(f => /class="cfg-section cfg-fold"/.test(f.openTag) && !/\bopen\b/.test(f.openTag)));
const secText = id => { const f = found.find(x => x.id === id); return f ? body.slice(f.start, f.end) : ''; };
for (const [id, title] of SECTIONS) {
  const t = secText(id).match(/<summary class="cfg-section-title"><span class="fold-arrow">▸<\/span>([^<\n]*)/);
  check(`título de ${id}: «${title}» con flecha`, !!t && t[1].trim() === title, t && t[1]);
}
check('no queda ninguna sección con cabecera fija (cfg-section-title en un div)', !/<div class="cfg-section-title">/.test(body));

// Cada control sigue en su sección
const CONTENT = {
  'cfg-board': ['bs-target', 'bs-reset', 'board-colors', 'board-nav-prev', 'stones-nav', 'stones-theme-sel', 'bs-jitter'],
  'cfg-sync': ['cfg-sync-status', 'cfg-sync-pending', 'cfg-sync-presets', 'cfg-sync-url', 'cfg-sync-btn', 'cfg-sync-token', 'cfg-pill-ok', 'cfg-pill-total'],
  'cfg-srv': ['cfg-srv-dot', 'cfg-srv-refresh', 'cfg-srv-status'],
  'cfg-params': ['cfg-sound-enabled', 'cfg-sfx-volume', 'cfg-spoken-count', 'cfg-tap-confirm', 'cfg-second-chance', 'cfg-next-delay',
    'cfg-music-enabled', 'cfg-music-volume', 'cfg-music-playlist', 'cfg-pct-green', 'cfg-load-threshold', 'cfg-focus-stuck'],
  'cfg-tags': ['cfg-tag-new', 'cfg-tag-add', 'cfg-tag-list'],
  'cfg-cache': ['cfg-cache-status', 'cfg-cache-btn', 'cfg-cache-src-list', 'cfg-cache-force-btn', 'cfg-cache-progress'],
};
for (const [sec, ids] of Object.entries(CONTENT)) {
  const t = secText(sec), miss = ids.filter(i => !t.includes(`id="${i}"`));
  check(`${sec} contiene sus controles`, !miss.length, 'faltan: ' + miss.join(','));
}
const allIds = [...body.matchAll(/\bid="([^"]+)"/g)].map(m => m[1]).filter(i => i !== 'cfg-modal-body' && !SECTIONS.some(s => s[0] === i));
const orphan = allIds.filter(i => !found.some(f => body.slice(f.start, f.end).includes(`id="${i}"`)));
check('ningún control fuera de una sección', !orphan.length && allIds.length > 40, orphan.join(',') + ' n=' + allIds.length);

// Indicadores en el summary
const summ = id => (secText(id).match(/<summary[\s\S]*?<\/summary>/) || [''])[0];
check('Sync lleva su indicador en el título', summ('cfg-sync').includes('id="cfg-sync-ind"'));
check('Etiquetas lleva su indicador en el título', summ('cfg-tags').includes('id="cfg-tags-ind"'));
check('Cache offline lleva su punto en el título', summ('cfg-cache').includes('id="cfg-cache-dot"'));
check('Servidor conserva punto y ↻ en el título', summ('cfg-srv').includes('id="cfg-srv-dot"') && summ('cfg-srv').includes('id="cfg-srv-refresh"'));
check('Tablero y Parámetros sin indicador', !/fold-ind/.test(summ('cfg-board')) && !/fold-ind/.test(summ('cfg-params')));

// ── 2. Código real ─────────────────────────────────────────────────────────
const keysLine = (src.match(/const CFG_FOLD_KEYS = \{[\s\S]*?\};/) || [null])[0];
check('tabla de claves encontrada', !!keysLine);
check('Servidor y Tablero conservan sus claves de antes', /'cfg-srv': 'srv_status_open'/.test(keysLine) && /'cfg-board': 'cfg_board_open'/.test(keysLine));
check('ya no quedan las constantes sueltas', !/SRV_STATUS_OPEN_KEY|BOARD_CFG_OPEN_KEY/.test(src));
const openCfg = fnSource('openConfig');
check('openConfig engancha los plegables y verifica la caché', !!openCfg && /^\s*initFolds\(CFG_FOLD_KEYS\);/m.test(openCfg) && /^\s*cfgVerifyCache\(\);/m.test(openCfg));

function el(id) {
  const ls = [];
  return { id, dataset: {}, style: {}, title: '', textContent: '', open: false, _ls: ls,
    addEventListener(t, f) { ls.push([t, f]); }, fire(t) { for (const [tt, f] of ls) if (tt === t) f(); },
    appendChild() {}, set innerHTML(v) {} };
}
function ctxWith(els, extra) {
  const store = new Map(extra.store || []);
  const ctx = Object.assign({
    document: { getElementById: id => els[id] || null, createElement: () => el() },
    lsGet: k => store.has(k) ? store.get(k) : null, lsSet: (k, v) => store.set(k, v), Object, String,
  }, extra);
  ctx.store = store;
  vm.createContext(ctx);
  return ctx;
}

// a) initFolds
{
  const els = Object.fromEntries(SECTIONS.map(([id]) => [id, el(id)]));
  const ctx = ctxWith(els, { store: [['srv_status_open', '1'], ['cfg_tags_open', '0']] });
  vm.runInContext(keysLine + '\n' + fnSource('initFolds'), ctx);
  vm.runInContext('initFolds(CFG_FOLD_KEYS)', ctx);
  check('aplica el estado guardado (Servidor abierto, el resto cerrado)', els['cfg-srv'].open === true && SECTIONS.filter(s => s[0] !== 'cfg-srv').every(([id]) => els[id].open === false));
  els['cfg-params'].open = true; els['cfg-params'].fire('toggle');
  els['cfg-srv'].open = false; els['cfg-srv'].fire('toggle');
  check('al plegar/desplegar guarda su propia clave', ctx.store.get('cfg_params_open') === '1' && ctx.store.get('srv_status_open') === '0' && !ctx.store.has('cfg_sync_open'));
  vm.runInContext('initFolds(CFG_FOLD_KEYS)', ctx);
  check('volver a abrir ⚙ no engancha dos veces', SECTIONS.every(([id]) => els[id]._ls.length === 1), SECTIONS.map(([id]) => els[id]._ls.length).join(','));
  check('al volver a abrir ⚙ no pisa el estado actual', els['cfg-params'].open === true);
  const els2 = Object.fromEntries(SECTIONS.map(([id]) => [id, el(id)]));
  const ctx2 = ctxWith(els2, { store: [...ctx.store] });
  vm.runInContext(keysLine + '\n' + fnSource('initFolds'), ctx2);
  vm.runInContext('initFolds(CFG_FOLD_KEYS)', ctx2);
  check('recargando la app, cada sección vuelve como se dejó', els2['cfg-params'].open === true && els2['cfg-srv'].open === false && els2['cfg-sync'].open === false);
}
// b) indicador de Sync
{
  const run = p => {
    const els = { 'cfg-sync-ind': el(), 'cfg-sync-pending': el(), 'pending-badge': el() };
    const ctx = ctxWith(els, { countPendingSync: () => p });
    vm.runInContext(fnSource('updatePendingBadge'), ctx); ctx.updatePendingBadge();
    return els;
  };
  let e = run({ total: 5, attempts: 4, runs: 1 });
  check('Sync con pendientes: «⏳ 5» en dorado y detalle en el tooltip', e['cfg-sync-ind'].textContent === '⏳ 5' && e['cfg-sync-ind'].style.color === 'var(--gold)' && e['cfg-sync-ind'].title === '⏳ 4 attempts · 1 runs sin sincronizar', JSON.stringify(e['cfg-sync-ind']));
  check('el texto de dentro no cambia', e['cfg-sync-pending'].textContent === '⏳ 4 attempts · 1 runs sin sincronizar');
  e = run({ total: 0, attempts: 0, runs: 0 });
  check('Sync al día: «✓» en verde', e['cfg-sync-ind'].textContent === '✓' && e['cfg-sync-ind'].style.color === 'var(--ok-bright)' && e['cfg-sync-ind'].title === '✓ Todo sincronizado');
}
// c) indicador de Etiquetas
{
  const run = tags => {
    const els = { 'cfg-tag-list': el(), 'cfg-tags-ind': el() };
    const ctx = ctxWith(els, { db: {}, localGetTags: () => tags, localTagInUse: () => 0, localTagHiddenUses: () => [], cfgDeleteTag: () => {} });
    vm.runInContext(fnSource('renderCfgTags'), ctx); ctx.renderCfgTags();
    return els['cfg-tags-ind'];
  };
  let i = run(['ko', 'seki', 'tesuji']);
  check('Etiquetas: «3» y tooltip «3 etiquetas»', i.textContent === '3' && i.title === '3 etiquetas', JSON.stringify(i));
  i = run(['ko']);
  check('Etiquetas: singular «1 etiqueta»', i.textContent === '1' && i.title === '1 etiqueta');
  i = run([]);
  check('Etiquetas sin ninguna: título limpio', i.textContent === '' && i.title === '0 etiquetas');
}
// d) punto de Cache offline
(async () => {
  const fns = ['sgfVisibleItems', 'sgfMissing', 'sgfBySource', 'sgfUrl', 'cfgVerifyCache'].map(fnSource);
  check('funciones de caché encontradas', fns.every(Boolean));
  const consts = [/const SGF_DATA_CACHE = '[^']*';/, /const SGF_BASE = '[^']*';/].map(r => (src.match(r) || [''])[0]).join('\n');
  const run = async cachedPaths => {
    const els = { 'cfg-cache-status': el(), 'cfg-cache-dot': el() };
    const rows = [{ sgf_path: 'a/1.sgf', source: 'a' }, { sgf_path: 'a/2.sgf', source: 'a' }];
    const have = cachedPaths.map(p => ({ url: 'https://h/tsumevault/' + p }));
    const ctx = ctxWith(els, { db: {}, URL, location: { href: 'https://h/tsumevault/tsumevault.html' },
      dbQuery: () => rows, caches: { open: async () => ({ keys: async () => have }) } });
    ctx.window = ctx;
    vm.runInContext(consts + '\n' + fns.join('\n'), ctx);
    await ctx.cfgVerifyCache();
    return els;
  };
  let e = await run(['a/1.sgf']);
  check('Cache incompleta: punto dorado con el texto de Verificar en el tooltip', e['cfg-cache-dot'].style.color === 'var(--gold)' && e['cfg-cache-dot'].title === '1 / 2 SGFs cacheados — faltan: a 1', JSON.stringify(e['cfg-cache-dot']));
  e = await run(['a/1.sgf', 'a/2.sgf']);
  check('Cache completa: punto verde', e['cfg-cache-dot'].style.color === 'var(--green, #4caf50)' && e['cfg-cache-dot'].title === '2 / 2 SGFs cacheados');
  check('el texto de dentro sigue igual', e['cfg-cache-status'].textContent === '2 / 2 SGFs cacheados');

  FINISHED = true;
  console.log(FAILS ? `RESULTADO CFG FOLDS: ${FAILS} FALLOS (${N} checks)` : `RESULTADO CFG FOLDS: TODO OK (${N} checks)`);
  process.exit(FAILS ? 1 : 0);
})();
