// V1: aviso de versión nueva. El SW instala sin caché HTTP; la página compara su
// versión con la del SW activo y, si difieren, enciende el puntito del ⚙ y el botón
// «⟳ Actualizar», que guarda y recarga. La búsqueda de versión nueva al volver a la
// app o abrir ⚙ va limitada a una vez cada 5 min y solo con conexión.
//
//     node tests/test_sw_update.js
const fs = require('fs'), path = require('path'), vm = require('vm');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0, FINISHED = false;
process.on('exit', () => { if (!FINISHED) { console.log('FAIL el test no llegó al final'); process.exitCode = 1; } });
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

const ROOT = path.join(__dirname, '..');
const html = pageSource();
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const src = scripts.join('\n');
function fnSource(name) {
  const a = src.indexOf('function ' + name + '(');
  if (a < 0) return null;
  let i = src.indexOf(') {', a) + 2, depth = 0;
  for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
  const pre = src.slice(a - 6, a) === 'async ' ? 6 : 0;
  return src.slice(a - pre, i + 1);
}
const swSrc = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');

(async () => {
  // ── 1. sw.js: instalación sin caché HTTP ──────────────────────────────────
  {
    const added = [], listeners = {};
    class Req { constructor(url, init) { this.url = url; this.init = init || {}; } }
    const cache = { add: async r => { added.push(r); } };
    const ctx = {
      URL, Promise, console, Request: Req,
      caches: { open: async () => cache, keys: async () => [], delete: async () => true },
      self: { addEventListener: (t, f) => { listeners[t] = f; }, skipWaiting: () => {}, clients: { claim: () => {} } },
    };
    vm.createContext(ctx); vm.runInContext(swSrc, ctx);
    const assets = vm.runInContext('STATIC_ASSETS', ctx);
    let wait = null; listeners.install({ waitUntil: p => { wait = p; } }); await wait;
    check('anti-vacío: la instalación añade todos los ficheros de la app', added.length === assets.length && assets.length > 10, `${added.length}/${assets.length}`);
    check('todos se piden con cache: reload (directo al servidor)', added.every(r => r instanceof Req && r.init.cache === 'reload'), JSON.stringify(added[0]));
    check('y son exactamente los de STATIC_ASSETS', added.map(r => r.url).join() === assets.join());
  }

  // ── 2. Página: comparación de versiones y aviso ───────────────────────────
  const PAGE_V = (src.match(/const SW_VERSION = '([^']*)'/) || [])[1];
  check('la página declara SW_VERSION', !!PAGE_V);
  check('en el repo, la versión de la página y la del SW coinciden (las pone iguales el bump)', PAGE_V === (swSrc.match(/const CACHE_VERSION = '([^']*)'/) || [])[1]);
  const FNS = ['swCheckUpdate', 'swShowUpdateReady', 'swApplyUpdate', 'swIsNewer', 'updateSwVersionLabel'];
  const code = FNS.map(fnSource);
  check('funciones encontradas', code.every(Boolean), FNS.filter((f, i) => !code[i]).join(','));
  const consts = [/const SW_UPDATE_MIN_MS = [^;]*;/, /let swReg = null, swLastUpdateCheck = 0;/].map(r => (src.match(r) || [null])[0]);
  check('constantes encontradas (5 min)', consts.every(Boolean) && consts[0] === 'const SW_UPDATE_MIN_MS = 5 * 60 * 1000;');

  function el() { return { style: { display: 'none' }, title: 'Settings', textContent: '', disabled: false }; }
  function makeCtx({ swVersion = PAGE_V, online = true, flushThrows = false } = {}) {
    const els = { 'update-dot': el(), 'cfg-update-btn': el(), 'cfg-btn': el(), 'cfg-sw-version': el() };
    const log = [];
    class MessageChannel {
      constructor() {
        const self = this;
        this.port1 = { onmessage: null };
        this.port2 = { reply: v => self.port1.onmessage && self.port1.onmessage({ data: { type: 'CACHE_VERSION', version: v } }) };
      }
    }
    const active = { postMessage: (msg, ports) => { if (msg.type === 'GET_CACHE_VERSION' && swVersion !== null) setTimeout(() => ports[0].reply(swVersion), 1); } };
    const ctx = {
      Promise, Date, setTimeout, console, MessageChannel,
      SW_VERSION: PAGE_V,
      navigator: { onLine: online, serviceWorker: { ready: Promise.resolve({ active }) } },
      document: { getElementById: id => els[id] || null },
      flushSaveDB: async () => { log.push('flush'); if (flushThrows) throw new Error('x'); },
      location: { reload: () => log.push('reload') },
    };
    vm.createContext(ctx);
    vm.runInContext(consts.join('\n') + '\n' + code.join('\n') + '\n;this.__setReg = r => { swReg = r; };', ctx);
    return { ctx, els, log };
  }

  // a) swIsNewer
  {
    const { ctx } = makeCtx();
    check('misma versión → no es nueva', ctx.swIsNewer(PAGE_V) === false);
    check('otra versión → nueva', ctx.swIsNewer('tsumevault-29991231-2359') === true);
    check('sin respuesta del SW («?» o vacío) → no avisa', ctx.swIsNewer('?') === false && ctx.swIsNewer(undefined) === false && ctx.swIsNewer('') === false);
  }
  // b) al arrancar / al cambiar de SW
  {
    let t = makeCtx({ swVersion: PAGE_V });
    await t.ctx.updateSwVersionLabel();
    check('SW con la misma versión: sin aviso', t.els['update-dot'].style.display === 'none' && t.els['cfg-update-btn'].style.display === 'none' && t.els['cfg-btn'].title === 'Settings');
    check('la etiqueta de versión sigue mostrando la del SW', t.els['cfg-sw-version'].textContent === PAGE_V);
    t = makeCtx({ swVersion: 'tsumevault-29991231-2359' });
    await t.ctx.updateSwVersionLabel();
    check('SW con otra versión: puntito verde en ⚙', t.els['update-dot'].style.display === 'block');
    check('y botón «⟳ Actualizar» visible en ⚙', t.els['cfg-update-btn'].style.display === '');
    check('el tooltip del ⚙ lo dice', t.els['cfg-btn'].title === 'Settings · Nueva versión disponible');
  }
  // c) búsqueda limitada
  {
    const { ctx } = makeCtx();
    check('sin registro aún: no busca', ctx.swCheckUpdate(1e9) === false);
    let calls = 0; ctx.__setReg({ update: async () => { calls++; } });
    const T = 1e12;
    check('primera vez: busca', ctx.swCheckUpdate(T) === true && calls === 1);
    check('a los 4 min: no vuelve a buscar', ctx.swCheckUpdate(T + 4 * 60e3) === false && calls === 1);
    check('a los 5 min: busca otra vez', ctx.swCheckUpdate(T + 5 * 60e3) === true && calls === 2);
    const off = makeCtx({ online: false }); let c2 = 0; off.ctx.__setReg({ update: async () => { c2++; } });
    check('sin conexión: no busca', off.ctx.swCheckUpdate(T) === false && c2 === 0);
    const bad = makeCtx(); bad.ctx.__setReg({ update: () => Promise.reject(new Error('net')) });
    check('un fallo de red al buscar no rompe nada', bad.ctx.swCheckUpdate(T) === true);
  }
  // d) Actualizar: guarda y luego recarga
  {
    let t = makeCtx();
    await t.ctx.swApplyUpdate();
    check('guarda la base antes de recargar', t.log.join() === 'flush,reload', t.log.join());
    check('el botón se desactiva mientras tanto', t.els['cfg-update-btn'].disabled === true);
    t = makeCtx({ flushThrows: true });
    await t.ctx.swApplyUpdate();
    check('si el guardado falla, recarga igualmente', t.log.join() === 'flush,reload', t.log.join());
  }

  // ── 3. HTML y enganches ───────────────────────────────────────────────────
  const cfgBtn = (html.match(/<button id="cfg-btn"[\s\S]*?<\/button>/) || [''])[0];
  check('el puntito está en el ⚙, arriba a la izquierda y oculto', /<span id="update-dot" title="Nueva versión disponible" style="display:none;position:absolute;top:1px;left:1px;/.test(cfgBtn));
  const header = (html.match(/<div id="cfg-modal-header">[\s\S]*?<\/div>/) || [''])[0];
  check('«⟳ Actualizar» en la cabecera de ⚙, oculto y con swApplyUpdate', /<button id="cfg-update-btn" onclick="swApplyUpdate\(\)"[^>]*style="display:none;[^"]*">⟳ Actualizar<\/button>/.test(header));
  const openCfg = fnSource('openConfig');
  check('al abrir ⚙ se busca versión nueva', !!openCfg && /^\s*swCheckUpdate\(\);/m.test(openCfg));
  check('al volver a la app se busca versión nueva', /addEventListener\('visibilitychange', \(\) => \{ if \(document\.visibilityState === 'visible'\) swCheckUpdate\(\); \}\)/.test(src));
  check('al cambiar de SW se vuelve a comparar la versión', /addEventListener\('controllerchange', \(\) => updateSwVersionLabel\(\)\)/.test(src));
  check('se guarda el registro para poder buscar', /register\('\/tsumevault\/sw\.js\?' \+ SW_VERSION\)\.then\(reg => \{\s*swReg = reg;\s*updateSwVersionLabel\(\);/.test(src));

  FINISHED = true;
  console.log(FAILS ? `RESULTADO SW UPDATE: ${FAILS} FALLOS (${N} checks)` : `RESULTADO SW UPDATE: TODO OK (${N} checks)`);
  process.exit(FAILS ? 1 : 0);
})();
