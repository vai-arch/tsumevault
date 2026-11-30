// Collections recuerda la fuente al reabrir la app: changeSource() la guarda y
// restoreSavedSource() la restaura al arrancar solo si sigue en el desplegable.
// Ejecuta el código real de tsumevault.html con stubs mínimos.
//
//     node tests/test_source_persist.js
const vm = require('vm');
const fs = require('fs'), path = require('path');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

const html = pageSource();
const src = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];
const core = fs.readFileSync(path.join(__dirname, '..', 'js', 'board_core.js'), 'utf8');
function fnSource(text, name) {
  let a = text.indexOf('function ' + name + '(');
  if (a < 0) return null;
  if (text.slice(a - 6, a) === 'async ') a -= 6;
  let i = text.indexOf(') {', a) + 2, depth = 0;
  for (; i < text.length; i++) { if (text[i] === '{') depth++; else if (text[i] === '}' && --depth === 0) break; }
  return text.slice(a, i + 1);
}
const keyLine = (src.match(/const CF_SOURCE_KEY = '[^']+';/) || [''])[0];
check('existe CF_SOURCE_KEY', !!keyLine);

function makeCtx(stored, options) {
  const store = new Map(stored === undefined ? [] : [['cf_source', stored]]);
  const sel = { value: options[0], options: options.map(v => ({ value: v })) };
  const calls = [];
  const ctx = {
    localStorage: { getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)) },
    document: { getElementById: id => id === 'source-sel' ? sel : { style: {} } },
    switchTab: () => calls.push('tab'), loadCollections: async () => calls.push('load'), showSessionEnd: () => {},
    Array,
  };
  vm.createContext(ctx);
  vm.runInContext(fnSource(core, 'lsGet') + '\n' + fnSource(core, 'lsSet') + '\n' + keyLine + '\n' +
    "var currentSource = 'tsumego_hero', activeRunId, runMode, freeMode, runItems, allProblems, chaptersCache, rvFutureLoadAll;\n" +
    fnSource(src, 'restoreSavedSource') + '\n' + fnSource(src, 'changeSource') + '\n' +
    'this.getCur = () => currentSource;', ctx);
  return { ctx, store, sel, calls };
}
const OPTS = ['tsumego_hero', 'go_problems', 'awesome_lessons'];

// 1) Sin nada guardado: arranca en la de por defecto
{ const t = makeCtx(undefined, OPTS); t.ctx.restoreSavedSource();
  check('sin guardar: fuente por defecto', t.ctx.getCur() === 'tsumego_hero'); }
// 2) Guardada y existente: se restaura en variable y desplegable
{ const t = makeCtx('awesome_lessons', OPTS); t.ctx.restoreSavedSource();
  check('guardada: currentSource restaurada', t.ctx.getCur() === 'awesome_lessons', t.ctx.getCur());
  check('guardada: desplegable restaurado', t.sel.value === 'awesome_lessons'); }
// 3) Guardada pero ya no existe: se ignora
{ const t = makeCtx('fuente_borrada', OPTS); t.ctx.restoreSavedSource();
  check('inexistente: se ignora', t.ctx.getCur() === 'tsumego_hero' && t.sel.value === 'tsumego_hero'); }
// 4) changeSource guarda la fuente (y el test realmente llama a loadCollections)
(async () => {
  const t = makeCtx(undefined, OPTS);
  const ret = t.ctx.changeSource('go_problems');
  check('changeSource es async', ret && typeof ret.then === 'function');
  await ret;
  check('changeSource guarda la fuente', t.store.get('cf_source') === 'go_problems', String(t.store.get('cf_source')));
  check('changeSource recarga colecciones (test no vacío)', t.calls.includes('load'));
  // 5) Ciclo completo: lo guardado por changeSource se restaura en una "nueva sesión"
  const t2 = makeCtx(t.store.get('cf_source'), OPTS); t2.ctx.restoreSavedSource();
  check('ciclo guardar → reabrir', t2.ctx.getCur() === 'go_problems');
  console.log(`\n${N - FAILS}/${N} OK`);
  process.exit(FAILS ? 1 : 0);
})();
