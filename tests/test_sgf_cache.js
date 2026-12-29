// C1/C2: caché offline de SGF y bloque plegable «Tablero y piedras» en ⚙.
//  1. La descarga (código REAL de tsumevault.html) con caché, fetch y DOM simulados:
//     solo baja lo que falta, respeta el límite en paralelo por modo, un fetch colgado
//     acaba fallido por tiempo, nunca hay dos descargas a la vez y el botón acelera la
//     automática. «Verificar» cuenta la caché real. «Redescargar» borra y vuelve a bajar.
//  2. sw.js: los SGF de la app van a la caché permanente y activate no la borra.
//  3. HTML: el bloque de tablero y piedras es un <details> cerrado que se recuerda.
//
//     node tests/test_sgf_cache.js
const fs = require('fs'), path = require('path'), vm = require('vm');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0;
// Si una promesa se queda colgada, node sale sin llegar al resultado: eso es un fallo.
let FINISHED = false;
process.on('exit', () => { if (!FINISHED) { console.log('FAIL el test no llegó al final (¿promesa colgada?)'); process.exitCode = 1; } });
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

const ROOT = path.join(__dirname, '..');
const html = pageSource();
const src = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];
function fnSource(name) {
  const a = src.indexOf('function ' + name + '(');
  if (a < 0) return null;
  let i = src.indexOf(') {', a) + 2, depth = 0;
  for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
  const pre = src.slice(a - 6, a) === 'async ' ? 6 : 0;   // conserva «async»
  return src.slice(a - pre, i + 1);
}
function lineOf(re) { const m = src.match(re); return m ? m[0] : null; }

// ── 1. Cliente ──────────────────────────────────────────────────────────────
const FNS = ['sgfVisibleItems', 'sgfMissing', 'sgfBySource', 'sgfFetchOne', 'sgfPrecache', 'sgfDlRender', 'sgfDlFinish', 'cfgVerifyCache', 'cfgForcePrecache', 'sgfUrl'];
const code = FNS.map(fnSource);
check('funciones encontradas', code.every(Boolean), FNS.filter((f, i) => !code[i]).join(','));
const consts = [/const SGF_DATA_CACHE = '[^']*';/, /const SGF_DL_CONC = \{[^}]*\};/, /const SGF_DL_TIMEOUT_MS = \d+;/, /let sgfDl = null;/, /const SGF_BASE = '[^']*';/].map(lineOf);
check('constantes encontradas', consts.every(Boolean));
check('la caché de la página es la misma que DATA_CACHE de sw.js', consts[0] === "const SGF_DATA_CACHE = 'tsumevault-data';"
  && fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8').includes("const DATA_CACHE = 'tsumevault-data';"));
check('límites por modo: automática 4, botón 12', consts[1] === 'const SGF_DL_CONC = { auto: 4, manual: 12 };');
const TIMEOUT_SRC = consts[2];
const clientCode = consts.map(l => l === TIMEOUT_SRC ? 'const SGF_DL_TIMEOUT_MS = 60;' : l).join('\n') + '\n' + code.join('\n')
  + '\n;this.__get = () => sgfDl;';

const sleep = ms => new Promise(r => setTimeout(r, ms));
function el() { return { style: {}, disabled: false, textContent: '' }; }
function makeEnv({ rows, cached = [], net = () => 'ok', delay = 5 }) {
  const stores = new Map();
  const cacheOf = name => {
    if (!stores.has(name)) stores.set(name, new Map());
    const st = stores.get(name), key = r => typeof r === 'string' ? new URL(r, 'https://h/').href : r.url;
    return {
      keys: async () => [...st.keys()].map(url => ({ url })),
      put: async (r, resp) => { st.set(key(r), resp); },
      delete: async r => st.delete(key(r)),
      match: async r => st.get(key(r)),
    };
  };
  const data = cacheOf('tsumevault-data');
  for (const u of cached) stores.get('tsumevault-data').set(u, 'old');
  const env = { fetched: [], inflight: 0, maxInflight: 0, inflightLog: [], aborted: 0, stores };
  const els = { 'cfg-cache-btn': el(), 'cfg-cache-force-btn': el(), 'cfg-cache-progress': el(), 'cfg-cache-status': el() };
  els['cfg-cache-progress'].style.display = 'none';
  const ctx = {
    console: { warn: () => {}, log: console.log },
    URL, Promise, AbortController, setTimeout, clearTimeout, Object, Map, Set, String,
    location: { href: 'https://h/tsumevault/tsumevault.html' },
    db: {},
    dbQuery: (sql, args) => {
      if (/ch\.mostrar=1/.test(sql)) return rows.filter(r => r.visible !== false);
      if (/p\.source IN/.test(sql)) return rows.filter(r => args.includes(r.source));
      throw new Error('sql inesperado ' + sql);
    },
    caches: { open: async name => cacheOf(name) },
    fetch: (url, opts) => {
      env.fetched.push(url); env.inflight++; env.maxInflight = Math.max(env.maxInflight, env.inflight);
      env.inflightLog.push(env.inflight);
      const how = net(url);
      return new Promise((resolve, reject) => {
        const done = f => { env.inflight--; f(); };
        if (how === 'hang') {
          opts.signal.addEventListener('abort', () => { env.aborted++; done(() => reject(new Error('aborted'))); });
          return;
        }
        setTimeout(() => done(() => resolve(how === '404' ? { ok: false, status: 404 } : { ok: true, status: 200, body: 'sgf:' + url })), delay);
      });
    },
    document: {
      getElementById: id => els[id] || null,
      querySelectorAll: () => (env.checked || []).map(v => ({ value: v })),
    },
    confirm: () => true, alert: () => { env.alerted = true; },
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(clientCode, ctx);
  env.ctx = ctx; env.els = els; env.data = stores.get('tsumevault-data');
  return env;
}
const U = p => 'https://h/tsumevault/' + p;
const mkRows = (n, source = 'src') => Array.from({ length: n }, (_, i) => ({ sgf_path: `${source}/p${i}.sgf`, source }));

(async () => {
  // a) solo lo que falta; las filas repetidas cuentan una vez
  {
    const rows = [...mkRows(5), { sgf_path: 'src/p0.sgf', source: 'src' }];
    const env = makeEnv({ rows, cached: [U('src/p0.sgf'), U('src/p1.sgf')] });
    const st = await env.ctx.sgfPrecache('manual');
    check('solo descarga los que faltan (3 de 5)', env.fetched.length === 3 && !env.fetched.includes(U('src/p0.sgf')), env.fetched.join(','));
    check('el total es de SGF distintos (fila repetida contada una vez)', st.total === 3 && env.data.size === 5, `total=${st.total} size=${env.data.size}`);
    check('al terminar, el botón vuelve a estar activo', !env.els['cfg-cache-btn'].disabled && env.els['cfg-cache-btn'].textContent === 'Descargar pendientes');
    check('al terminar, mensaje de completado', env.els['cfg-cache-progress'].textContent === 'Completado: 3 descargados', env.els['cfg-cache-progress'].textContent);
    await sleep(5);
    check('al terminar se verifica la caché real (5 / 5)', env.els['cfg-cache-status'].textContent === '5 / 5 SGFs cacheados', env.els['cfg-cache-status'].textContent);
    check('anti-vacío: la descarga pasó por el fetch simulado', env.inflightLog.length === 3);
  }
  // b) límites en paralelo por modo
  {
    const env = makeEnv({ rows: mkRows(40), delay: 10 });
    await env.ctx.sgfPrecache('auto');
    check('automática: nunca más de 4 a la vez y llega a 4', env.maxInflight === 4, 'max=' + env.maxInflight);
    const env2 = makeEnv({ rows: mkRows(40), delay: 10 });
    await env2.ctx.sgfPrecache('manual');
    check('botón: nunca más de 12 a la vez y llega a 12', env2.maxInflight === 12, 'max=' + env2.maxInflight);
    check('ambas descargan todo', env.data.size === 40 && env2.data.size === 40);
  }
  // c) fetch colgado → fallido por tiempo; 404 → fallido; la descarga termina igual
  {
    const env = makeEnv({ rows: mkRows(6), net: u => u.endsWith('p2.sgf') ? 'hang' : u.endsWith('p4.sgf') ? '404' : 'ok' });
    const t0 = Date.now();
    const st = await env.ctx.sgfPrecache('manual');
    check('un fetch colgado se aborta por tiempo', env.aborted === 1 && Date.now() - t0 < 1000, `aborted=${env.aborted} ms=${Date.now() - t0}`);
    check('colgado y 404 cuentan como fallidos y no se guardan', st.failed === 2 && env.data.size === 4 && !env.data.has(U('src/p2.sgf')) && !env.data.has(U('src/p4.sgf')), `failed=${st.failed} size=${env.data.size}`);
    check('el mensaje final avisa de los fallidos', /Completado: 4 descargados · 2 fallidos/.test(env.els['cfg-cache-progress'].textContent), env.els['cfg-cache-progress'].textContent);
    check('no queda ninguna petición en vuelo', env.inflight === 0);
    // la próxima descarga reintenta solo los fallidos
    const env2 = makeEnv({ rows: mkRows(6), cached: [...env.data.keys()] });
    await env2.ctx.sgfPrecache('manual');
    check('la siguiente descarga reintenta solo los fallidos', env2.fetched.length === 2, env2.fetched.join(','));
  }
  // d) una sola descarga a la vez; el botón acelera la automática
  {
    const env = makeEnv({ rows: mkRows(60), delay: 10 });
    const p1 = env.ctx.sgfPrecache('auto');
    await sleep(25);
    check('durante la automática el botón sigue activo (para acelerarla)', !env.els['cfg-cache-btn'].disabled);
    check('durante cualquier descarga, Redescargar está desactivado', env.els['cfg-cache-force-btn'].disabled);
    const before = env.inflightLog.length;
    const p2 = env.ctx.sgfPrecache('manual');
    check('el botón no lanza otra descarga: devuelve la misma', p1 === p2);
    check('tras pulsar el botón queda en modo botón y desactivado', env.ctx.__get().mode === 'manual' && env.els['cfg-cache-btn'].disabled && env.els['cfg-cache-btn'].textContent === 'Descargando...');
    await p1;
    check('cada SGF se descarga una sola vez', env.fetched.length === 60 && new Set(env.fetched).size === 60, `fetches=${env.fetched.length}`);
    const after = env.inflightLog.slice(before);
    check('tras acelerar, pasa de 4 a la vez', Math.max(...after) > 4 && Math.max(...env.inflightLog.slice(0, before)) <= 4, `antes=${Math.max(...env.inflightLog.slice(0, before))} después=${Math.max(...after)}`);
    check('al acabar no queda descarga en curso', env.ctx.__get() === null);
  }
  // e) automática sin nada pendiente: no muestra nada
  {
    const rows = mkRows(3);
    const env = makeEnv({ rows, cached: rows.map(r => U(r.sgf_path)) });
    await env.ctx.sgfPrecache('auto');
    check('automática sin pendientes: no toca la pantalla ni la red', env.els['cfg-cache-progress'].style.display === 'none' && env.fetched.length === 0);
    const env2 = makeEnv({ rows, cached: rows.map(r => U(r.sgf_path)) });
    await env2.ctx.sgfPrecache('manual');
    check('botón sin pendientes: «Nada pendiente»', env2.els['cfg-cache-progress'].textContent === 'Nada pendiente', env2.els['cfg-cache-progress'].textContent);
  }
  // f) Verificar cuenta la caché real, con desglose
  {
    const rows = [...mkRows(4, 'aa'), ...mkRows(3, 'bb'), { sgf_path: 'cc/x.sgf', source: 'cc', visible: false }];
    const env = makeEnv({ rows, cached: [U('aa/p0.sgf'), U('aa/p1.sgf'), U('bb/p0.sgf')] });
    await env.ctx.cfgVerifyCache();
    const s = env.els['cfg-cache-status'];
    check('Verificar: 3 / 7 con lo que falta por source (ocultos fuera)', s.textContent === '3 / 7 SGFs cacheados — faltan: aa 2, bb 2', s.textContent);
    check('Verificar incompleto en dorado', s.style.color === 'var(--gold)');
    await env.ctx.sgfPrecache('manual'); await sleep(5);
    check('Verificar completo en verde', s.textContent === '7 / 7 SGFs cacheados' && s.style.color === 'var(--green, #4caf50)', s.textContent);
  }
  // g) Redescargar seleccionadas: borra esas sources (visibles u ocultas) y vuelve a bajar
  {
    const rows = [...mkRows(3, 'my'), { sgf_path: 'my/h.sgf', source: 'my', visible: false }, ...mkRows(2, 'other')];
    const all = rows.map(r => U(r.sgf_path));
    const env = makeEnv({ rows, cached: all });
    env.checked = ['my'];
    await env.ctx.cfgForcePrecache();
    await env.ctx.__get()?.promise;
    check('redescarga solo los visibles de la source marcada', env.fetched.length === 3 && env.fetched.every(u => u.includes('/my/')), env.fetched.join(','));
    check('el oculto de esa source se borra de la caché', !env.data.has(U('my/h.sgf')));
    check('las otras sources no se tocan', env.data.get(U('other/p0.sgf')) === 'old' && env.data.get(U('other/p1.sgf')) === 'old');
    check('los redescargados son copias nuevas', env.data.get(U('my/p0.sgf')) !== 'old');
    const env2 = makeEnv({ rows, cached: all }); env2.checked = [];
    await env2.ctx.cfgForcePrecache();
    check('sin source marcada: avisa y no hace nada', env2.alerted && env2.fetched.length === 0 && env2.data.size === all.length);
  }

  // ── 2. sw.js ────────────────────────────────────────────────────────────
  {
    const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
    const ver = swSrc.match(/const CACHE_VERSION = '([^']*)'/)[1];
    const listeners = {}, opened = [], deleted = [];
    const names = [ver, 'tsumevault-20250101-0000', 'tsumevault-data', 'tsumevault-archive-data', 'otra-app'];
    const fakeCache = { match: async () => undefined, put: async () => {}, add: async () => {}, keys: async () => [], delete: async () => true };
    const ctx = {
      URL, Response, Promise, console,
      caches: { open: async n => { opened.push(n); return fakeCache; }, keys: async () => names, delete: async n => { deleted.push(n); return true; }, match: async () => undefined },
      fetch: async () => new Response('x', { status: 200 }),
      self: { addEventListener: (t, f) => { listeners[t] = f; }, skipWaiting: () => {}, clients: { claim: () => {} } },
    };
    vm.createContext(ctx); vm.runInContext(swSrc, ctx);
    let wait = null;
    listeners.activate({ waitUntil: p => { wait = p; } });
    await wait;
    check('activate borra la versión antigua de la app', deleted.includes('tsumevault-20250101-0000'));
    check('activate conserva la actual, datos, archivo y cachés ajenas', deleted.length === 1, deleted.join(','));
    const go = async url => { opened.length = 0; let p = null; listeners.fetch({ request: { url }, respondWith: x => { p = x; } }); await p; return opened[0]; };
    check('SGF de problemas → caché permanente', await go('https://h/tsumevault/go_problems/a.sgf') === 'tsumevault-data');
    check('SGF de lecciones del player → caché de la versión', await go('https://tsumevault.duckdns.org/player/lessons/x/y.sgf') === ver);
    // LS1: lecciones del player — red primero (aunque haya copia), la copia solo sin conexión
    {
      const LURL = 'https://tsumevault.duckdns.org/player/lessons/x/y.sgf';
      const store = new Map([[LURL, new Response('viejo', { status: 200 })]]);
      let net = 'nuevo', fetchOpts = null, fetched = 0;
      fakeCache.match = async r => { const v = store.get(r.url || r); return v ? v.clone() : undefined; };
      fakeCache.put = async (r, resp) => { store.set(r.url || r, resp); };
      ctx.fetch = async (r, o) => { fetched++; fetchOpts = o; if (net === null) throw new TypeError('offline'); return new Response(net, { status: 200 }); };
      const body = async url => { let p = null; listeners.fetch({ request: { url }, respondWith: x => { p = x; } }); return (await p).text(); };
      check('lección con copia guardada y con red: sirve la del servidor', await body(LURL) === 'nuevo' && fetched === 1, String(fetched));
      check('lección: pide al servidor sin caché HTTP (no-store)', !!fetchOpts && fetchOpts.cache === 'no-store');
      check('lección: guarda la copia nueva para usarla sin conexión', store.has(LURL) && await store.get(LURL).clone().text() === 'nuevo');
      net = null;
      check('lección sin conexión: sirve la copia guardada', await body(LURL) === 'nuevo');
      store.clear();
      let st = null; { let p = null; listeners.fetch({ request: { url: LURL }, respondWith: x => { p = x; } }); st = (await p).status; }
      check('lección sin conexión y sin copia: 503', st === 503, String(st));
      // anti-vacuo: los SGF de problemas siguen siendo caché primero (no van a la red si hay copia)
      const PURL = 'https://h/tsumevault/go_problems/a.sgf';
      store.set(PURL, new Response('cacheado', { status: 200 })); net = 'red'; fetched = 0;
      check('problemas: con copia no van a la red (cache-first intacto)', await body(PURL) === 'cacheado' && fetched === 0, String(fetched));
      ctx.fetch = async () => new Response('x', { status: 200 });
      fakeCache.match = async () => undefined; fakeCache.put = async () => {};
    }
    check('josekis compilados → caché permanente', await go('https://h/tsumevault/joseki/4-4.json?h=1') === 'tsumevault-data');
    check('WASM de sql.js → caché permanente', await go('https://cdnjs.cloudflare.com/ajax/libs/sql.js/1.10.2/sql-wasm.wasm') === 'tsumevault-data');
    let posted = false;
    listeners.message({ data: { type: 'PRECACHE_SGFS', urls: ['https://h/tsumevault/a.sgf'] }, source: { postMessage: () => { posted = true; } } });
    await sleep(5);
    check('el SW ya no descarga por mensaje (PRECACHE_SGFS ignorado)', !posted && !swSrc.includes('PRECACHE'));
  }

  // ── 3. HTML ─────────────────────────────────────────────────────────────
  check('«Descargar pendientes» lanza la descarga en modo botón', /id="cfg-cache-btn" onclick="sgfPrecache\('manual'\)"/.test(html));
  check('al arrancar se lanza la automática (no en local)', /location\.hostname !== '127\.0\.0\.1'\) sgfPrecache\('auto'\);/.test(src));
  check('el contador antiguo de localStorage solo se borra', !/sgf_cached_count'\)/.test(src.replace("localStorage.removeItem('sgf_cached_count')", '')) && src.includes("localStorage.removeItem('sgf_cached_count')"));
  check('sin restos del precache por mensajes', !/precacheSgfs|cfgStartPrecache|PRECACHE_/.test(html));
  const board = html.match(/<details class="cfg-section cfg-fold" id="cfg-board"[^>]*>[\s\S]*?<\/details>/);
  check('Tablero y piedras es un <details> plegable', !!board);
  check('cerrado por defecto (sin open)', !!board && !/\bopen\b/.test(board[0].split('\n')[0]));
  check('título «Tablero y piedras» con flecha', !!board && /<summary class="cfg-section-title"><span class="fold-arrow">▸<\/span>Tablero y piedras<\/summary>/.test(board[0]));
  check('dentro va todo: Apply to, Board, Stones, tema y Offset', !!board && ['id="bs-target"', 'id="board-colors"', 'id="stones-nav"', 'id="stones-theme-sel"', 'id="bs-jitter"'].every(s => board[0].includes(s)));
  check('se recuerda abierto/cerrado (C3: tabla común, misma clave de siempre)', /'cfg-board': 'cfg_board_open'/.test(src) && /initFolds\(CFG_FOLD_KEYS\);/.test(src));
  check('Servidor usa la misma clase de plegable', /<details class="cfg-section cfg-fold" id="cfg-srv"/.test(html) && /\.cfg-fold\[open\] \.fold-arrow \{ transform:rotate\(90deg\); \}/.test(html) && !/srv-arrow|#cfg-srv/.test(html));

  FINISHED = true;
  console.log(FAILS ? `RESULTADO SGF CACHE: ${FAILS} FALLOS (${N} checks)` : `RESULTADO SGF CACHE: TODO OK (${N} checks)`);
  process.exit(FAILS ? 1 : 0);
})();
