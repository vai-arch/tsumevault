#!/usr/bin/env node
/* J3: batería del modo aprender de josekis.
 *   python3 tests/extract_joseki.py && node tests/test_joseki.js
 * Parte 1: funciones PURAS extraídas del cliente real (joseki_bundle.js) contra
 *          el JSON real de "4-4 Joseki" compilado por import_joseki.py
 *          (test_joseki_fixture.json, versión con las dos correcciones) y, para
 *          J3.2, tu 4-4 real con el contexto N17 y letras (test_joseki_fixture_ctx.json).
 * Parte 2: las dos ramas nuevas de sw.js (manifiesto network-first y JSON
 *          direccionados por hash) con fetch/caches simulados.
 * Parte 3: humo de UI del módulo J3 real con DOM y WGo simulados.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const T = (f) => path.join(__dirname, f);          // tests/: bundles y fixtures
const R = (f) => path.join(__dirname, '..', f);    // raíz del repo: sw.js
const vm = require('node:vm');

const fails = [];
let n = 0;
function check(name, cond, extra = '') {
  n++;
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : `  ${extra}`));
  if (!cond) fails.push(name);
}

// ── Parte 1: funciones puras ──
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(T('joseki_bundle.js'), 'utf8'), ctx);
const { jsXform, jsXformInv, jsMarkInfo, jsOptions, jsIsEndpoint, jsSignal, jsNamePath, jsGhostsVisible, jsNumbers,
  jsIsCleanNode, jsIsCleanLeaf, jsOppSym, jsOverlaps, jsPrCheck, jsMoveNumberAt, jsPrNextMode,
  jsCleanLeaves, jsSente, jsTenukis, jsCaptured, jsHintText } = ctx;
const J = JSON.parse(fs.readFileSync(T('test_joseki_fixture.json'), 'utf8'));
const JC = JSON.parse(fs.readFileSync(T('test_joseki_fixture_ctx.json'), 'utf8'));   // J3.2

// navegación por coordenadas: walk(['pd','nc',...]) -> nodo (los pases implícitos
// se recorren con 'pass', y los contextos con su token 'ctx-…')
function walk(path, root = J.root) {
  let node = root;
  for (const m of path) {
    node = node.ch.find(k => k.m === m);
    if (!node) throw new Error('ruta inexistente: ' + path.join('.'));
  }
  return node;
}
const opts = (node, w = true) => jsOptions(node, w).map(o => `${o.c}${o.m}${o.sym}${o.via ? '*' : ''}`).sort();

// Simetrías (J-40)
const all = [];
for (let x = 0; x < 19; x++) for (let y = 0; y < 19; y++) all.push(String.fromCharCode(97 + x) + String.fromCharCode(97 + y));
let invOk = true, inRange = true;
for (let t = 0; t < 8; t++) for (const m of all) {
  const r = jsXform(m, t);
  if (jsXformInv(r, t) !== m) invOk = false;
  if (!/^[a-s]{2}$/.test(r)) inRange = false;
}
check('simetrías: la inversa deshace la transformación en los 361 puntos × 8', invOk);
check('simetrías: el resultado siempre cae dentro del 19x19', inRange);
check('simetrías: t=0 es la identidad', all.every(m => jsXform(m, 0) === m));
const imgs = new Set([...Array(8).keys()].map(t => jsXform('pd', t)));
check('simetrías: Q16 (sobre la antidiagonal) da exactamente los 4 puntos 4-4', imgs.size === 4
  && ['dd', 'dp', 'pd', 'pp'].every(m => imgs.has(m)), [...imgs].join(','));
const imgs2 = new Set([...Array(8).keys()].map(t => jsXform('nc', t)));
check('simetrías: un punto fuera de ambas diagonales (O17, la aproximación keima) tiene 8 imágenes distintas', imgs2.size === 8, [...imgs2].join(','));
check('simetrías: el pase no cambia', [...Array(8).keys()].every(t => jsXform('pass', t) === 'pass' && jsXformInv('pass', t) === 'pass'));

// Símbolos (J-31)
check('símbolo: buena ●', jsMarkInfo({}).sym === '●' && jsMarkInfo({}).kind === 'good');
check('símbolo: tesuji ★', jsMarkInfo({ te: true }).sym === '★');
check('símbolo: dudosa ▲', jsMarkInfo({ q: 'doubtful' }).sym === '▲');
check('símbolo: mala ✕', jsMarkInfo({ q: 'bad' }).sym === '✕');
check('símbolo: ¿y si? ? (prioridad sobre la calidad)', jsMarkInfo({ it: true, q: 'bad' }).sym === '?');
check('símbolo: un pase implícito no se marca como ¿y si?', jsMarkInfo({ it: true, implicit: true }).kind === 'good');

// JN: números de jugada (puras)
{
  const B = m => ({ m, c: 'B' }), W = m => ({ m, c: 'W' });
  const fmt = l => l.map(o => `${o.m}=${o.n}`).sort().join(',');
  const yes = () => true;
  check('JN: tres jugadas en el tablero → 1, 2, 3 en su punto', fmt(jsNumbers([B('pd'), W('nc'), B('qf')], yes)) === 'nc=2,pd=1,qf=3', fmt(jsNumbers([B('pd'), W('nc'), B('qf')], yes)));
  check('JN: un pase cuenta como jugada pero no lleva número', fmt(jsNumbers([B('pd'), W('pass'), B('qf')], yes)) === 'pd=1,qf=3');
  check('JN: un contexto no cuenta', fmt(jsNumbers([B('pd'), { ctx: { B: ['mc'] } }, W('nc')], yes)) === 'nc=2,pd=1');
  check('JN: una piedra que ya no está (capturada) no lleva número', fmt(jsNumbers([B('pd'), W('nc'), B('qf')], m => m !== 'nc')) === 'pd=1,qf=3');
  check('JN: onBoard recibe el color de la jugada', fmt(jsNumbers([B('pd'), W('nc')], (m, c) => c === 'W')) === 'nc=2');
  check('JN: si se juega dos veces en el punto vale la última', fmt(jsNumbers([B('pd'), W('qc'), B('qd'), W('qc')], yes)) === 'pd=1,qc=4,qd=3');
  check('JN: rama vacía → sin números', jsNumbers([], yes).length === 0);
}

// JP: práctica en la esquina opuesta (puras)
{
  const B = m => ({ m, c: 'B' }), W = m => ({ m, c: 'W' });
  const path = (root, ms) => { const out = []; let n = root; for (const m of ms) { n = n.ch.find(k => (m === 'ctx' ? k.ctx : k.m === m)); out.push(n); } return out; };
  check('JP: nodo limpio: normal, tesuji, pase sin marca y contexto', jsIsCleanNode({}) && jsIsCleanNode({ te: true }) && jsIsCleanNode({ m: 'pass' }) && jsIsCleanNode({ ctx: {} }));
  check('JP: nodo no limpio: malo, dudoso, ¿y si? y pase implícito', !jsIsCleanNode({ q: 'bad' }) && !jsIsCleanNode({ q: 'doubtful' }) && !jsIsCleanNode({ it: true }) && !jsIsCleanNode({ it: true, implicit: true }));
  const kcLine = path(J.root, ['pd', 'nc', 'qf', 'pb', 'qc', 'kc']);
  check('JP: final de una rama limpia (… K17) → se puede practicar', jsIsCleanLeaf(kcLine));
  check('JP: a mitad de rama → no', !jsIsCleanLeaf(kcLine.slice(0, 2)));
  check('JP: sin rama (raíz) → no', !jsIsCleanLeaf([]));
  check('JP: final de rama con una jugada mala → no', !jsIsCleanLeaf(path(J.root, ['pd', 'nc', 'qf', 'pb', 'qc', 'kc', 'qb', 'oc'])));
  check('JP: final de rama ¿y si…? → no', !jsIsCleanLeaf(path(J.root, ['pd', 'nc', 'qf', 'pb', 'qc', 'kc', 'pass', 'qh', 'qb'])));
  const dLine = path(JC.root, ['pd', 'nc', 'oc', 'nd', 'pf', 'jd', 'ld', 'lc', 'kc', 'kd', 'mc', 'lb', 'mb', 'md', 'le', 'nb']);
  check('JP: final de rama con una jugada dudosa → no (decidido 1-dic)', jsIsEndpoint(dLine[dLine.length - 1]) && !jsIsCleanLeaf(dLine));
  const ctxLine = path(JC.root, ['pd', 'qc', 'ctx', 'pc', 'qd', 'qe', 're', 'rf', 'qf', 'pe', 'rg', 'rd', 'sf', 'rc']);
  check('JP: una rama con contexto sí es limpia', jsIsCleanLeaf(ctxLine));
  check('JP: un contexto suelto al final no es una rama practicable', !jsIsCleanLeaf(ctxLine.slice(0, 3)));
  let oppOk = true;
  for (let t = 0; t < 8; t++) for (const m of ['pd', 'nc', 'aa', 'sb', 'jj', 'cq']) {
    const a = jsXform(m, t), b = jsXform(m, jsOppSym(t));
    if (b.charCodeAt(0) - 97 !== 18 - (a.charCodeAt(0) - 97) || b.charCodeAt(1) - 97 !== 18 - (a.charCodeAt(1) - 97)) oppOk = false;
  }
  check('JP: la esquina de práctica es la diagonalmente opuesta (giro de 180°) en las 8 orientaciones', oppOk);
  check('JP: una rama normal no choca consigo misma girada', !jsOverlaps(kcLine, 0) && !jsOverlaps(ctxLine, 5));
  check('JP: una piedra en tengen choca (cae en el mismo punto)', jsOverlaps([B('pd'), W('jj')], 0));
  check('JP: dos piedras junto al centro chocan en diagonal', jsOverlaps([B('jk'), W('kj')], 0));
  check('JP: a dos puntos del centro no chocan', !jsOverlaps([B('kk')], 0) && !jsOverlaps([B('kj')], 0));
  check('JP: las piedras de contexto también cuentan para el choque', jsOverlaps([B('pd'), { ctx: { B: ['jj'] } }], 0));
  check('JP: comprobar → ok la que toca', jsPrCheck(kcLine, 0, 'pd') === 'ok' && jsPrCheck(kcLine, 5, 'kc') === 'ok');
  check('JP: comprobar → later si está más adelante', jsPrCheck(kcLine, 0, 'qc') === 'later' && jsPrCheck(kcLine, 1, 'kc') === 'later');
  check('JP: comprobar → wrong si no está, o si ya pasó', jsPrCheck(kcLine, 0, 'aa') === 'wrong' && jsPrCheck(kcLine, 2, 'pd') === 'wrong');
  check('JP: tenuki: ok solo si toca un pase, si no wrong', jsPrCheck([B('pd'), W('pass')], 1, 'pass') === 'ok' && jsPrCheck([B('pd'), W('pass')], 0, 'pass') === 'wrong');
  check('JP: número de jugada en la rama (el contexto no cuenta)', jsMoveNumberAt(ctxLine, 1) === 2 && jsMoveNumberAt(ctxLine, 2) === 0 && jsMoveNumberAt(ctxLine, 3) === 3);
  check('JP: selector de color ● → ○ → ●○ → ●', jsPrNextMode('B') === 'W' && jsPrNextMode('W') === 'BW' && jsPrNextMode('BW') === 'B');
}

// JF: foto final (puras)
{
  const B = m => ({ m, c: 'B' }), W = m => ({ m, c: 'W' });
  const key = st => st.map(n => n.ctx ? 'ctx' : n.m).join('.');
  const all = jsCleanLeaves(J.root, []);
  check('JF: desde la raíz, las 2 ramas limpias del 4-4 de muestra en orden del árbol', all.length === 2 && key(all[0]) === 'pd.nc.qf.pb.qc.kc' && key(all[1]) === 'pd.nc.pf.pb.qc.kc.qj', all.map(key).join(' | '));
  const nc = walk(['pd', 'nc']);
  const fromNc = jsCleanLeaves(nc, [walk(['pd']), nc]);
  check('JF: desde un punto del árbol, solo las que cuelgan de ahí (con el prefijo incluido)', fromNc.length === 2 && key(fromNc[1]) === 'pd.nc.pf.pb.qc.kc.qj');
  const qfStack = ['pd', 'nc', 'qf'].map((m, i, a) => walk(a.slice(0, i + 1)));
  check('JF: desde la rama de Q14, solo su rama limpia', jsCleanLeaves(qfStack[2], qfStack).map(key).join() === 'pd.nc.qf.pb.qc.kc');
  const kcStack = ['pd', 'nc', 'qf', 'pb', 'qc', 'kc'].map((m, i, a) => walk(a.slice(0, i + 1)));
  check('JF: en el final de una rama limpia, ella misma', jsCleanLeaves(kcStack[5], kcStack).length === 1);
  const itStack = kcStack.concat([walk(['pd', 'nc', 'qf', 'pb', 'qc', 'kc', 'qb'])]);
  check('JF: dentro de una rama ¿y si…? ninguna', jsCleanLeaves(itStack[6], itStack).length === 0);
  const allC = jsCleanLeaves(JC.root, []);
  check('JF: tu 4-4 real tiene 15 ramas limpias (sin dudosas, malas ni ¿y si…?), la última con contexto', allC.length === 15 && allC[14].some(n => n.ctx) && allC.every(st => st.every(n => !n.it && !n.q)), String(allC.length));
  check('JF: sente = el contrario de la última jugada', jsSente(kcStack) === 'B' && jsSente([B('pd')]) === 'W');
  check('JF: sente: un pase cuenta como jugada, un contexto no', jsSente([B('pd'), W('pass')]) === 'B' && jsSente([B('pd'), { ctx: { W: ['qc'] } }]) === 'W' && jsSente([]) === 'B');
  check('JF: tenukis de la rama por color', jsTenukis([B('pd'), W('pass'), B('qc'), W('nc'), B('pass')]).join() === 'W,B' && jsTenukis(kcStack).length === 0);
  const cap = jsCaptured([B('pd'), W('qc'), B('qd'), W('rd')], (m) => m !== 'qc');
  check('JF: capturadas = las que ya no están, con su color', cap.length === 1 && cap[0].m === 'qc' && cap[0].c === 'W');
  check('JF: sin capturas, ninguna', jsCaptured([B('pd'), W('qc')], () => true).length === 0);
}

// JA: ajustes (puras)
{
  const B = m => ({ m, c: 'B' }), W = m => ({ m, c: 'W' });
  check('JA: rama con un tenuki → limpia', jsIsCleanLeaf([B('pd'), W('pass'), B('qc')]));
  check('JA: rama con dos tenukis (aunque sean de distinto color) → no limpia', !jsIsCleanLeaf([B('pd'), W('pass'), B('qc'), W('nc'), B('pass'), W('qd')]));
  check('JA: franja: si cabe, todo', jsHintText('F', ['A', 'B'], ['End of line'], 56).text === 'A · B · End of line');
  const long = ['Primera variante larga', 'Segunda variante larga', 'Tercera variante larga', 'Cuarta'];
  const r = jsHintText('F', long, ['Practice ●○', 'esa va más tarde'], 40);
  check('JA: franja: nombres largos se recortan por el principio con «…» y los avisos siguen', r.text === '… · Tercera variante larga · Cuarta · Practice ●○ · esa va más tarde', r.text);
  check('JA: franja: el tooltip lleva la ruta completa', r.full === long.join(' · ') + ' · Practice ●○ · esa va más tarde');
  check('JA: franja: un único nombre larguísimo no se quita', jsHintText('F', ['x'.repeat(80)], [], 56).text === 'x'.repeat(80));
  check('JA: franja: sin nombres ni estado, el fichero', jsHintText('F', [], [], 56).text === 'F' && jsHintText('F', [], ['End of line'], 56).text === 'End of line');
}

// Opciones sobre el fichero real
check('raíz: una opción, B pd buena', JSON.stringify(opts(J.root)) === JSON.stringify(['Bpd●']), opts(J.root).join(','));
const nc = walk(['pd', 'nc']);
check('tras nc: bifurcación B qf / B pf, ambas buenas y con nombre',
  JSON.stringify(opts(nc)) === JSON.stringify(['Bpf●', 'Bqf●'])
  && jsOptions(nc, true).every(o => o.node.name), opts(nc).join(','));
const kc = walk(['pd', 'nc', 'qf', 'pb', 'qc', 'kc']);
check('tras kc (Low Enclosure): el pase implícito se aplana — W qb y W qh (vía implícito) + B qb, todos ¿y si?',
  JSON.stringify(opts(kc)) === JSON.stringify(['Bqb?', 'Wqb?*', 'Wqh?*']), opts(kc).join(','));
check('tras kc: ninguna opción es el propio pase implícito (anti-vacío del aplanado)',
  kc.ch.some(k => k.implicit) && !jsOptions(kc, true).some(o => o.node.implicit));
check('tras kc con ¿y si? ocultos: sin opciones', jsOptions(kc, false).length === 0);
check('kc es final de línea (solo cuelgan ramas ¿y si?)', jsIsEndpoint(kc) === true);
check('el pase implícito nunca es final de línea', jsIsEndpoint(kc.ch.find(k => k.implicit)) === false);
check('nc no es final de línea', jsIsEndpoint(nc) === false);
const kc2 = walk(['pd', 'nc', 'pf', 'pb', 'qc', 'kc']);
check('High 1 point tras kc: B qj buena y pase de B malo (chip)',
  JSON.stringify(opts(kc2)) === JSON.stringify(['Bpass✕', 'Bqj●']) && jsOptions(kc2, true).find(o => o.m === 'pass').pass === true, opts(kc2).join(','));
const qbB = walk(['pd', 'nc', 'qf', 'pb', 'qc', 'kc', 'qb']);
check('B qb (¿y si?) → W oc mala y W pase tesuji', JSON.stringify(opts(qbB)) === JSON.stringify(['Woc✕', 'Wpass★']), opts(qbB).join(','));
const oc = walk(['pd', 'nc', 'qf', 'pb', 'qc', 'kc', 'qb', 'oc']);
check('marcas: W oc trae TR en pb', JSON.stringify(oc.marks) === JSON.stringify({ TR: ['pb'] }), JSON.stringify(oc.marks));

// Señales (J-34)
const s1 = jsSignal(oc);
check('señal: jugada mala que además cierra la línea → bad y end', s1.bad === true && s1.end === true, JSON.stringify(s1));
const qj = walk(['pd', 'nc', 'pf', 'pb', 'qc', 'kc', 'qj']);
check('señal: final de línea bueno → end sin bad', jsSignal(qj).bad === false && jsSignal(qj).end === true);
check('señal: jugada intermedia buena → ni bad ni end', JSON.stringify(jsSignal(nc)) === JSON.stringify({ bad: false, end: false }));

// Ruta de nombres
const stack = [walk(['pd']), walk(['pd', 'nc']), walk(['pd', 'nc', 'qf'])];
check('ruta de nombres: solo los nodos con nombre', jsNamePath(stack).join(' · ') === 'Low Enclosure', jsNamePath(stack).join(' · '));
check('ruta de nombres: vacía en la raíz', jsNamePath([]).length === 0);

// J3.1: fantasmas visibles
check('J3.1 fantasmas: con "all ghosts" siempre, aunque haya una sola opción', jsGhostsVisible([1], true) === true);
check('J3.1 fantasmas: sin "all ghosts" y una sola opción → ocultos', jsGhostsVisible([1], false) === false);
check('J3.1 fantasmas: sin "all ghosts" y 2+ opciones (pases incluidos) → visibles', jsGhostsVisible(jsOptions(walk(['pd', 'nc', 'pf', 'pb', 'qc', 'kc']), true), false) === true);
check('J3.1 fantasmas: el filtro what-if cuenta (kc sin what-if → 0 opciones → ocultos)', jsGhostsVisible(jsOptions(kc, false), false) === false);

// Cobertura: cada línea del árbol (raíz → final de línea) se puede recorrer en el
// modo aprender SOLO eligiendo opciones de jsOptions (el pase implícito lo pone el
// sistema; los contextos se eligen con su chip).
function treeLines(root) {
  const out = [];
  (function dfs(node, path) {
    for (const k of node.ch) {
      const p = path.concat(k.m);
      if (jsIsEndpoint(k)) out.push(p);
      dfs(k, p);
    }
  })(root, []);
  return out;
}
function reachable(root, path) {
  let node = root, i = 0;
  while (i < path.length) {
    const child = node.ch.find(k => k.m === path[i]);
    const os = jsOptions(node, true);
    let o;
    if (child && child.implicit) { o = os.find(o => o.via === child && o.m === path[i + 1]); i += 2; }
    else { o = child && os.find(o => o.node === child); i += 1; }
    if (!o) return false;
    node = o.node;
  }
  return jsIsEndpoint(node);
}
const L1 = treeLines(J.root);
check('las 9 líneas del 4-4 de pruebas se recorren eligiendo opciones y acaban en final de línea',
  L1.length === 9 && L1.every(p => reachable(J.root, p)), `${L1.filter(p => reachable(J.root, p)).length}/${L1.length}`);
const L2 = treeLines(JC.root);
check('J3.2: las 49 líneas de tu 4-4 real (con el contexto N17) también, incluidas las que pasan por el contexto',
  L2.length === 49 && L2.every(p => reachable(JC.root, p)) && L2.filter(p => p.includes('ctx-Bmc')).length > 0,
  `${L2.filter(p => reachable(JC.root, p)).length}/${L2.length}`);

// J3.2: contexto
check('J3.2 símbolo: contexto ◆ (prioridad sobre todo lo demás)', jsMarkInfo({ ctx: { B: [], W: [] }, it: true }).sym === '◆'
  && jsMarkInfo({ ctx: { B: [], W: [] } }).kind === 'context');
const qcC = walk(['pd', 'qc'], JC.root);
const oQc = jsOptions(qcC, true);
check('J3.2 opciones: tras la invasión 3-3, el contexto es una opción ctx (no pase, con su nodo y nombre)',
  oQc.length === 1 && oQc[0].ctx === true && oQc[0].pass === false && oQc[0].node.name === 'SAN-SAN with O-Keima Extension', JSON.stringify(oQc.map(o => [o.m, o.ctx])));
check('J3.2 opciones: las jugadas normales llevan ctx=false', jsOptions(walk(['pd'], JC.root), true).every(o => o.ctx === false));
check('J3.2 opciones: un contexto no se oculta con "what-if" desmarcado', jsOptions(qcC, false).length === 1);
check('J3.2 fantasmas: un contexto no cuenta como alternativa (contexto + 1 jugada → ocultos)',
  jsGhostsVisible([{ ctx: true }, { ctx: false }], false) === false && jsGhostsVisible([{ ctx: true }, { ctx: false }, { ctx: false }], false) === true);
const ctxN = walk(['pd', 'qc', 'ctx-Bmc'], JC.root);
check('J3.2: el contexto no es final de línea y su señal no es ni mala ni final', jsIsEndpoint(ctxN) === false
  && JSON.stringify(jsSignal(ctxN)) === JSON.stringify({ bad: false, end: false }));
check('J3.2 ruta de nombres: el nombre del contexto aparece', /SAN-SAN with O-Keima Extension/.test(jsNamePath([walk(['pd'], JC.root), qcC, ctxN]).join(' · ')));

// ── Parte 2: sw.js ──
(async () => {
  function makeSw(network) {
    const store = new Map();           // url completa -> Response clonable
    const keyOf = r => typeof r === 'string' ? new URL(r, 'https://h/').href : r.url;
    const cache = {
      match: async r => { const v = store.get(keyOf(r)); return v ? v.clone() : undefined; },
      put: async (r, resp) => { store.set(keyOf(r), resp); },
      keys: async () => [...store.keys()].map(u => ({ url: u })),
      delete: async r => store.delete(keyOf(r)),
      add: async () => {},
    };
    const listeners = {};
    const calls = [];
    const ctx2 = {
      URL, Response, Promise, console,
      caches: { open: async () => cache, keys: async () => [], delete: async () => true, match: async () => undefined },
      fetch: async (req) => { const u = typeof req === 'string' ? req : req.url; calls.push(u); return network(u); },
      self: { addEventListener: (t, f) => { listeners[t] = f; }, skipWaiting: () => {}, clients: { claim: () => {} } },
    };
    vm.createContext(ctx2);
    vm.runInContext(fs.readFileSync(R('sw.js'), 'utf8'), ctx2);
    const go = async (url) => {
      let p = null;
      listeners.fetch({ request: { url }, respondWith: x => { p = x; } });
      if (!p) return null;   // el SW no intercepta
      try { const r = await p; return { status: r.status, text: await r.text() }; } catch (e) { return { error: e.message }; }
    };
    return { go, store, calls, setNetwork: f => { network = f; } };
  }
  const BASE = 'https://h/tsumevault/joseki/';
  let online = true, version = 'v1';
  const net = u => {
    if (!online) throw new Error('offline');
    if (u.endsWith('manifest.json')) return new Response(`{"v":"${version}"}`, { status: 200 });
    return new Response(`json:${u.split('?')[1]}`, { status: 200 });
  };
  const sw = makeSw(net);

  let r = await sw.go(BASE + 'manifest.json');
  check('SW manifiesto online: devuelve la red', r && r.text === '{"v":"v1"}', JSON.stringify(r));
  version = 'v2';
  r = await sw.go(BASE + 'manifest.json');
  check('SW manifiesto: network-first (ve la versión nueva, no la cacheada)', r && r.text === '{"v":"v2"}', JSON.stringify(r));
  online = false;
  r = await sw.go(BASE + 'manifest.json');
  check('SW manifiesto offline: sirve la última copia guardada', r && r.text === '{"v":"v2"}', JSON.stringify(r));
  const sw2 = makeSw(() => { throw new Error('offline'); });
  r = await sw2.go(BASE + 'manifest.json');
  check('SW manifiesto offline sin copia: 503 (el cliente muestra el aviso)', r && r.status === 503, JSON.stringify(r));

  online = true;
  const f1 = BASE + '4-4%20Joseki.json?h=aaa';
  r = await sw.go(f1);
  const callsAfterFirst = sw.calls.length;
  check('SW json: primera petición va a la red', r && r.text === 'json:h=aaa', JSON.stringify(r));
  r = await sw.go(f1);
  check('SW json: misma URL (mismo hash) sale de caché sin red', r && r.text === 'json:h=aaa' && sw.calls.length === callsAfterFirst, `calls=${sw.calls.length - callsAfterFirst}`);
  online = false;
  r = await sw.go(f1);
  check('SW json: offline con la versión cacheada funciona', r && r.text === 'json:h=aaa', JSON.stringify(r));
  online = true;
  const f2 = BASE + '4-4%20Joseki.json?h=bbb';
  r = await sw.go(f2);
  check('SW json: hash nuevo → se descarga la versión nueva', r && r.text === 'json:h=bbb', JSON.stringify(r));
  const keysJ = [...sw.store.keys()].filter(k => k.includes('Joseki.json'));
  check('SW json: la versión antigua de la misma ruta se poda (no se acumula)', keysJ.length === 1 && keysJ[0].endsWith('h=bbb'), keysJ.join(','));
  const other = BASE + 'otro.json?h=ccc';
  await sw.go(other);
  check('SW json: la poda no toca otros ficheros', [...sw.store.keys()].some(k => k.endsWith('Joseki.json?h=bbb')) && [...sw.store.keys()].some(k => k.endsWith('otro.json?h=ccc')));
  const before = sw.calls.length;
  const sgf = await sw.go('https://h/tsumevault/my_collections/a/b/c.sgf');
  check('SW: las ramas nuevas no capturan otras rutas (un .sgf sigue su rama)', sgf && sw.calls.length === before + 1 && sw.calls[sw.calls.length - 1].endsWith('.sgf'));

  // ── Parte 3: humo de UI — el módulo J3 real con DOM y WGo simulados ──
  {
    const els = {};
    function mkEl(id) {
      const el = {
        id, children: [], style: {}, className: '', disabled: false, checked: true, _text: '', listeners: {},
        classList: { _s: new Set(), add(...c) { c.forEach(x => this._s.add(x)); }, remove(...c) { c.forEach(x => this._s.delete(x)); }, contains(c) { return this._s.has(c); } },
        appendChild(c) { this.children.push(c); return c; },
        contains(t) { return t === this || this.children.includes(t); },
        offsetWidth: 150, offsetHeight: 70,
        addEventListener(t, f) { this.listeners[t] = f; },
        attrs: {}, setAttribute(k, v) { this.attrs[k] = String(v); },
        get textContent() { return this._text + this.children.map(c => c.textContent || '').join(''); },
        set textContent(v) { this._text = String(v); this.children = []; },
        set innerHTML(v) { this._text = ''; this.children = []; },
        get innerHTML() { return ''; },
      };
      return el;
    }
    const docListeners = {};
    const doc = {
      body: mkEl('body'),
      addEventListener: (t, f) => { docListeners[t] = f; },
      getElementById: id => (els[id] = els[id] || mkEl(id)),
      createElement: () => mkEl(null),
      createTextNode: t => ({ textContent: t }),
    };
    class Pos { constructor() { this.m = new Map(); } get(x, y) { return this.m.get(x + ',' + y) || 0; } }
    class Game { constructor() { this.p = new Pos(); } play(x, y, c) { this.p.m.set(x + ',' + y, c); } setStone(x, y, c) { this.p.m.set(x + ',' + y, c); } getPosition() { return this.p; } }
    const sounds = [], alerts = [];
    const TENUKI_SFX = vm.runInNewContext('(' + (require('./page_source.js').pageSource().match(/function tenukiSfx\(c\) \{[^\n]*\}/) || ['null'])[0] + ')');
    const board = { objs: [], addObject(o) { this.objs.push(o); },
      element: { getBoundingClientRect: () => ({ left: 100, top: 50 }) }, left: 20, top: 20, fieldWidth: 20, fieldHeight: 20, pixelRatio: 1 };
    const lsStore = new Map();
    const fixtureText = fs.readFileSync(T('test_joseki_fixture.json'), 'utf8');
    const fixtureCtxText = fs.readFileSync(T('test_joseki_fixture_ctx.json'), 'utf8');   // J3.2
    let uiOnline = true;
    const timers = new Map(); let timerSeq = 0;
    const flush = () => { while (timers.size) { const [id, t] = [...timers][0]; timers.delete(id); t.f(); } };
    const ui = {
      console, Object, JSON, String, Set, Map, encodeURIComponent,
      document: doc, window: { innerWidth: 500, innerHeight: 500 }, Math,
      localStorage: { getItem: k => (lsStore.has(k) ? lsStore.get(k) : null), setItem: (k, v) => lsStore.set(k, String(v)) },
      WGo: { Game, B: 1, W: -1, Board: { drawHandlers: { LB: 'LBh', TR: 'TRh', SQ: 'SQh', CR: 'CRh', MA: 'MAh' } } },
      SGF_BASE: '/tsumevault/', wgoBoard: board, boardSize: 19,
      clearBoard: () => { board.objs = []; }, initBoard: () => {}, switchToBoard: () => {},
      playSound: s => sounds.push(s), alert: m => alerts.push(m),
      tenukiSfx: TENUKI_SFX,   // TVREQ-78: función real de la página
      setTimeout: (f, ms) => { const id = ++timerSeq; timers.set(id, { f, ms }); return id; }, clearTimeout: id => { timers.delete(id); },
      // Variedad de sonidos: piedra/captura van por playStoneSound (js/board_core.js); se anotan como antes.
      playStoneSound: c => sounds.push(c ? 'capture' : 'stone'), capturedAny: r => Array.isArray(r) && r.length > 0,
      fetch: async (u) => {
        if (!uiOnline) throw new Error('offline');
        if (u.endsWith('manifest.json')) return { ok: true, json: async () => ({ format: 1, files: [{ file: '4-4 Joseki', json: '4-4 Joseki.json', hash: 'abc', lines: 9 }] }) };
        if (u.includes('/joseki/4-4%20Joseki.json?h=abc')) return { ok: true, json: async () => JSON.parse(fixtureText) };
        if (u.includes('/joseki/4-4%20Real.json?h=ctx')) return { ok: true, json: async () => JSON.parse(fixtureCtxText) };
        return { ok: false, status: 404 };
      },
    };
    vm.createContext(ui);
    vm.runInContext(fs.readFileSync(T('joseki_ui_bundle.js'), 'utf8') + '\n;this.__api = { jsLoadManifest, jsOpenFile, jsBack, jsRestart, jsRotate, jsInitControls, jsRender, get stack() { return jsStack; }, get sym() { return jsSym; }, setActive(v) { jsActive = v; }, setWhatif(v) { jsShowWhatif = v; }, get showAll() { return jsShowAll; }, get whatif() { return jsShowWhatif; }, jsHideBars, jsShowBar, jsRedraw, jsPrStart, get mode() { return jsMode; }, get pr() { return jsPr; }, get prMode() { return jsPrMode; } };', ui);
    const A = ui.__api;
    const hint = () => els['board-hint'].textContent;
    const ghosts = () => board.objs.filter(o => o.type === 'outline');
    const labels = () => board.objs.filter(o => o.type === 'LBh');
    const click = (m) => ui.window._boardClickHandler(m.charCodeAt(0) - 97, m.charCodeAt(1) - 97);
    const play = (...ms) => ms.forEach(click);
    A.setActive(true);
    A.jsInitControls();

    // Sin red y sin manifiesto previo: aviso claro, sin excepción
    uiOnline = false;
    await A.jsLoadManifest();
    check('UI: offline sin manifiesto → aviso en la lista', /No joseki files available/.test(els['js-list'].textContent), els['js-list'].textContent);
    uiOnline = true;
    await A.jsLoadManifest();
    check('UI: la lista muestra el fichero y su nº de líneas', els['js-list'].children.length === 1 && /4-4 Joseki/.test(els['js-list'].textContent) && /9 lines/.test(els['js-list'].textContent), els['js-list'].textContent);
    await A.jsOpenFile({ file: '4-4 Joseki', json: '4-4 Joseki.json', hash: 'abc', lines: 9 });
    check('UI: abrir fichero sin errores', alerts.length === 0, alerts.join('|'));
    check('UI: raíz → un fantasma en Q16 con ●', ghosts().length === 1 && ghosts()[0].x === 15 && ghosts()[0].y === 3 && labels()[0].text === '●');
    check('UI: cabecera con el nombre del fichero', /4-4 Joseki/.test(hint()), hint());
    click('aa');
    check('UI: clic fuera de un fantasma no hace nada', A.stack.length === 0);
    play('pd', 'nc');
    check('UI: dos clics → dos jugadas, piedra B y W en el tablero', A.stack.length === 2 && board.objs.filter(o => o.c === 1 && !o.type).length === 1 && board.objs.filter(o => o.c === -1 && !o.type).length === 1);
    check('UI: tras nc, dos fantasmas negros (bifurcación)', ghosts().length === 2 && ghosts().every(g => g.c === 1));
    check('UI: sonido de piedra al jugar', sounds.filter(s => s === 'stone').length === 2, sounds.join(','));
    play('qf', 'pb', 'qc', 'kc');
    check('UI: final de línea → borde verde + sonido right + texto', els['board-wrap'].classList.contains('board-ok') && sounds[sounds.length - 1] === 'right' && /End of line/.test(hint()), hint());
    check('UI: la jugada que cierra la línea suena a piedra y luego right (como en problemas)', sounds.slice(-2).join(',') === 'stone,right' && sounds.filter(s => s === 'stone').length === 6, sounds.join(','));
    check('UI: ruta de nombres en la cabecera', /Low Enclosure/.test(hint()), hint());
    check('UI: en kc, fantasmas ¿y si? en R18 (W y B comparten punto → uno) y R12', ghosts().length === 2 && labels().every(l => l.text === '?'));
    click('qb');
    const pop = els['js-pop'];
    check('J3.1 UI: punto con dos opciones → menú flotante con 2 botones, sin jugar aún',
      A.stack.length === 6 && pop.style.display === 'flex' && pop.children.length === 2, `${pop.style.display} ${pop.children.length}`);
    // R18 = (16,1): x = 100 + 20 + 16*20 = 440 → 440+10+150 > 500-4 → se recoloca a la izquierda
    check('J3.1 UI: el menú se ancla a la intersección y se recoloca en el borde', pop.style.left === (440 - 150 - 10) + 'px' && pop.style.top === (50 + 20 + 20 + 10) + 'px',
      `${pop.style.left} ${pop.style.top}`);
    docListeners.pointerdown({ target: pop.children[0] });
    check('J3.1 UI: pulsar dentro del menú no lo cierra', pop.style.display === 'flex');
    docListeners.pointerdown({ target: {} });
    check('J3.1 UI: pulsar fuera lo cierra', pop.style.display === 'none');
    click('qb');
    docListeners.keydown({ code: 'Escape' });
    check('J3.1 UI: Escape lo cierra', pop.style.display === 'none' && A.stack.length === 6);
    click('qb');
    const chipW = pop.children.find(c => /\(W\)/.test(c.textContent));
    const sTk = sounds.length;
    chipW.listeners.click();
    check('TK UI: el tenuki implícito de B suena «Negras, tenuki» además de la piedra', sounds.slice(sTk).join(',') === 'tenuki_b,stone', sounds.slice(sTk).join(','));
    const sTk2 = sounds.length; A.jsBack(); click('qb'); pop.children.find(c => /\(B\)/.test(c.textContent)).listeners.click();
    check('TK UI: una jugada normal no suena «tenuki»', !sounds.slice(sTk2).some(s => /^tenuki/.test(s)), sounds.slice(sTk2).join(','));
    A.jsBack(); click('qb'); pop.children.find(c => /\(W\)/.test(c.textContent)).listeners.click();
    check('J3.1 UI: elegir en el menú lo cierra (al repintar)', pop.style.display === 'none');
    check('UI: elegir la rama de W aplica el pase implícito + la piedra y avisa del tenuki', A.stack.length === 8 && A.stack[6].implicit && /tenuki by B/.test(hint()), hint());
    A.jsBack();
    check('UI: Back salta también el pase implícito (vuelve a kc)', A.stack.length === 6 && A.stack[5].m === 'kc');
    A.setWhatif(false); A.jsRender(null);
    check('UI: ocultar ¿y si? → sin fantasmas en kc', ghosts().length === 0);
    A.setWhatif(true);
    A.jsRestart();
    play('pd', 'nc', 'pf', 'pb', 'qc', 'kc');
    const passChip = els['js-choices'].children.find(c => /Pass/.test(c.textContent));
    check('UI: el pase malo aparece como chip ✕', !!passChip && /✕/.test(passChip.textContent), passChip && passChip.textContent);
    const nBeforePass = sounds.length;
    passChip.listeners.click();
    check('UI: elegir una jugada mala → borde rojo + sonido wrong', els['board-wrap'].classList.contains('board-bad') && sounds[sounds.length - 1] === 'wrong');
    check('UI: un pase malo solo suena wrong (no hay piedra)', sounds.slice(nBeforePass).join(',') === 'wrong', sounds.slice(nBeforePass).join(','));
    check('UI: un pase no pone piedra ni marca de último movimiento', !board.objs.some(o => o.type === 'CR'));
    A.jsRestart();
    play('pd', 'nc', 'qf', 'pb', 'qc', 'kc', 'qb');
    els['js-pop'].children.find(c => /\(B\)/.test(c.textContent)).listeners.click();   // R18 compartido: elegir la de B
    const nBeforeOc = sounds.length;
    click('oc');
    check('UI: una piedra mala (W oc, BM) suena a piedra y luego wrong', els['board-wrap'].classList.contains('board-bad') && sounds.slice(nBeforeOc).join(',') === 'stone,wrong', sounds.slice(nBeforeOc).join(','));
    check('UI: las marcas TR del nodo se dibujan (W oc → TR en pb)', board.objs.some(o => o.type === 'TRh' && o.x === 15 && o.y === 1));
    const before = board.objs.filter(o => !o.type).length;
    A.jsRotate();
    const tr = board.objs.find(o => o.type === 'TRh');
    check('UI: rotar conserva las piedras y transforma las marcas', A.sym === 1 && board.objs.filter(o => !o.type).length === before && tr.x === 18 - 15 && tr.y === 1, JSON.stringify(tr));
    A.jsRotate(); A.jsRotate();
    const cnt = A.stack.length;
    A.jsBack();
    check('UI: Back funciona con el tablero rotado', A.stack.length === cnt - 1);
    // (los pasos anteriores dejaron el tablero rotado: se completa el ciclo de 8)
    while (A.sym !== 0) A.jsRotate();
    check('UI: tras completar el ciclo de rotaciones vuelve a la orientación del fichero', A.sym === 0);
    // J3.1: "all ghosts" desmarcado
    check('J3.1 UI: por defecto (sin preferencias) los dos checks marcados', A.showAll === true && A.whatif === true && els['js-allghosts'].checked === true);
    els['js-allghosts'].checked = false; els['js-allghosts'].listeners.change({ target: els['js-allghosts'] });
    check('J3.1 UI: desmarcar "all ghosts" se recuerda en localStorage', lsStore.get('joseki_show_all') === '0');
    A.jsRestart();
    check('J3.1 UI: una sola continuación → sin fantasmas ni símbolos', ghosts().length === 0 && labels().length === 0);
    const neutral = els['js-choices'].children[0];
    check('J3.1 UI: botón Pass neutro, sin símbolo', els['js-choices'].children.length === 1 && neutral.textContent === 'Pass', neutral && neutral.textContent);
    neutral.listeners.click();
    check('J3.1 UI: el Pass neutro no hace nada si pasar no es una opción', A.stack.length === 0);
    click('pd');
    check('J3.1 UI: con fantasmas ocultos se avanza pulsando el punto correcto', A.stack.length === 1);
    click('aa');
    check('J3.1 UI: un punto incorrecto no hace nada', A.stack.length === 1);
    click('nc');
    check('J3.1 UI: en una bifurcación (2 opciones) los fantasmas vuelven a verse', ghosts().length === 2);
    play('qf', 'pb', 'qc', 'kc', 'qb');
    els['js-pop'].children.find(c => /\(B\)/.test(c.textContent)).listeners.click();
    els['js-choices'].children.find(c => /Pass/.test(c.textContent)).listeners.click();   // B qb → W pass (2 opciones: chip visible)
    play('ob', 'oc', 'pc', 'nb', 'pa');
    const n2 = A.stack.length;
    check('J3.1 UI: tras B Q19 la única continuación es un pase → sin fantasmas, Pass neutro', ghosts().length === 0 && els['js-choices'].children[0].textContent === 'Pass');
    els['js-choices'].children[0].listeners.click();
    check('J3.1 UI: el Pass neutro juega el pase único y llega al final de línea', A.stack.length === n2 + 1 && A.stack[n2].m === 'pass' && /End of line/.test(hint()), hint());
    // Preferencias: un contexto nuevo lee lo guardado
    lsStore.set('joseki_show_whatif', '0');
    A.jsInitControls();
    check('J3.1 UI: al iniciar se aplican las preferencias guardadas a estado y checks',
      A.showAll === false && A.whatif === false && els['js-allghosts'].checked === false && els['js-whatif'].checked === false);
    A.setActive(false);
    const len = A.stack.length;
    ui.window._boardClickHandler(0, 0);
    check('UI: fuera de la pestaña los clics no actúan', A.stack.length === len);

    // ── J3.2: contexto y letras, con tu 4-4 real (contexto N17 = mc) ──
    A.setActive(true); A.setWhatif(true);
    els['js-allghosts'].checked = true; els['js-allghosts'].listeners.change({ target: els['js-allghosts'] });
    alerts.length = 0;
    await A.jsOpenFile({ file: '4-4 Real', json: '4-4 Real.json', hash: 'ctx', lines: 49 });
    check('J3.2 UI: abrir el fichero con contexto y letras sin errores', alerts.length === 0 && A.stack.length === 0 && A.sym === 0, alerts.join('|'));
    const at = (x, y) => board.objs.filter(o => o.x === x && o.y === y);
    const MC = [12, 2];   // N17
    play('pd', 'qc');
    check('J3.2 UI: la jugada con letra la dibuja (A en N17, aún sin piedra) — antes rompía el render',
      at(...MC).some(o => o.type === 'LBh' && o.text === 'A') && !at(...MC).some(o => !o.type), JSON.stringify(at(...MC)));
    check('J3.2 UI: con solo un contexto como continuación, ningún fantasma', ghosts().length === 0);
    const ctxChip = els['js-choices'].children.find(c => /Context/.test(c.textContent));
    check('J3.2 UI: chip «◆ Context · <nombre>»', !!ctxChip && /◆/.test(ctxChip.textContent) && /Context · SAN-SAN with O-Keima Extension/.test(ctxChip.textContent),
      els['js-choices'].children.map(c => c.textContent).join(' | '));
    const nStone = sounds.filter(x => x === 'stone').length;
    ctxChip.listeners.click();
    check('J3.2 UI: elegir el contexto lo apila y pone la piedra negra en N17', A.stack.length === 3 && A.stack[2].ctx && at(...MC).some(o => !o.type && o.c === 1));
    check('J3.2 UI: la piedra de contexto lleva cuadrado', at(...MC).some(o => o.type === 'SQh'), JSON.stringify(at(...MC)));
    check('J3.2 UI: sin marca de última jugada (no hay jugada) ni sonido de piedra',
      !board.objs.some(o => o.type === 'CR') && sounds.filter(x => x === 'stone').length === nStone);
    check('J3.2 UI: el nombre del contexto en la cabecera', /SAN-SAN with O-Keima Extension/.test(hint()), hint());
    check('J3.2 UI: el turno no cambia — siguen dos fantasmas NEGROS (Q16-bloqueo y Q17)', ghosts().length === 2 && ghosts().every(g => g.c === 1));
    click('qd');
    check('J3.2 UI: con letra en el punto, la letra manda y no hay cuadrado', at(...MC).some(o => o.type === 'LBh' && o.text === 'A')
      && !at(...MC).some(o => o.type === 'SQh') && at(...MC).some(o => !o.type && o.c === 1), JSON.stringify(at(...MC)));
    check('J3.2 UI: tras el contexto vuelve la marca de última jugada (R16)', board.objs.some(o => o.type === 'CR' && o.x === 16 && o.y === 3));
    A.jsRotate();
    const R = [18 - 12, 2];   // jsXform('mc', 1)
    check('J3.2 UI: rotar mueve la piedra de contexto y su letra', at(...R).some(o => !o.type && o.c === 1) && at(...R).some(o => o.type === 'LBh' && o.text === 'A')
      && !at(...MC).length, JSON.stringify({ r: at(...R), mc: at(...MC) }));
    A.jsBack();
    check('J3.2 UI: Back al contexto → vuelve el cuadrado (rotado)', A.stack.length === 3 && at(...R).some(o => o.type === 'SQh'));
    A.jsBack();
    check('J3.2 UI: Back otra vez → el contexto se va con su piedra', A.stack.length === 2 && !at(...R).some(o => !o.type), JSON.stringify(at(...R)));
    while (A.sym !== 0) A.jsRotate();
    els['js-allghosts'].checked = false; els['js-allghosts'].listeners.change({ target: els['js-allghosts'] });
    A.jsRender(null);
    const tx = els['js-choices'].children.map(c => c.textContent);
    check('J3.2 UI: con "all ghosts" desmarcado el chip de contexto sigue visible (junto al Pass neutro)',
      tx.length === 2 && tx[0] === 'Pass' && /Context · SAN-SAN/.test(tx[1]), tx.join(' | '));
    A.setWhatif(false); A.jsRender(null);
    check('J3.2 UI: y también con "what-if" desmarcado', els['js-choices'].children.some(c => /Context/.test(c.textContent)));
    A.setWhatif(true);
    click('mc');
    check('J3.2 UI: pulsar el tablero nunca elige el contexto', A.stack.length === 2);

    // ── JN: números de jugada en el visor ──
    const nums = () => board.objs.filter(o => o._num);
    const nb = els['js-btn-nums'];
    A.jsRender(null);
    check('JN UI: por defecto sin números y con la marca de último movimiento', !nb.classList.contains('active') && nums().length === 0 && board.objs.some(o => o.type === 'CR'));
    nb.listeners.click();
    const q1 = nums().find(o => o.x === 15 && o.y === 3), q2 = nums().find(o => o.x === 16 && o.y === 2);
    check('JN UI: al pulsar 🔢 aparecen 1 en Q16 (texto blanco) y 2 en R17 (texto negro)', nums().length === 2 && q1 && q1.text === "1" && q1.c === "white" && q2 && q2.text === "2" && q2.c === "black", JSON.stringify(nums()));
    check('JN UI: con números no se dibuja la marca de último movimiento', !board.objs.some(o => o.type === 'CR'));
    check('JN UI: el botón queda activo y se recuerda', nb.classList.contains('active') && nb.attrs['aria-pressed'] === 'true' && lsStore.get('joseki_show_nums') === '1');
    A.jsRotate();
    const r1 = nums().find(o => o.text === '1');
    check('JN UI: los números giran con el tablero', r1 && r1.x === 18 - 15 && r1.y === 3, JSON.stringify(r1));
    while (A.sym !== 0) A.jsRotate();
    els['js-choices'].children.find(c => /Context/.test(c.textContent)).listeners.click();
    check('JN UI: el contexto no recibe número (siguen 1 y 2)', nums().map(o => o.text).sort().join(',') === '1,2', nums().map(o => o.text).join(','));
    click('qd');
    check('JN UI: la jugada tras el contexto es la 3', nums().some(o => o.text === '3' && o.x === 16 && o.y === 3), JSON.stringify(nums()));
    nb.listeners.click();
    check('JN UI: al volver a pulsar se quitan y vuelve la marca', nums().length === 0 && board.objs.some(o => o.type === 'CR') && lsStore.get('joseki_show_nums') === '0' && !nb.classList.contains('active'));
    lsStore.set('joseki_show_nums', '1');
    A.jsInitControls(); A.jsRender(null);
    check('JN UI: al iniciar se aplica la preferencia guardada', nums().length === 3 && nb.classList.contains('active'));
    nb.listeners.click();

    // ── JP: práctica en la esquina opuesta ──
    {
      const pb = els['js-btn-practice'];
      const stoneAt = (x, y) => board.objs.find(o => o.x === x && o.y === y && !o.type);
      const opp = m => [18 - (m.charCodeAt(0) - 97), 18 - (m.charCodeAt(1) - 97)];   // con sym 0
      const tapOpp = m => ui.window._boardClickHandler(...opp(m));
      await A.jsOpenFile({ file: '4-4 Joseki', json: '4-4 Joseki.json', hash: 'abc', lines: 9 });
      check('JP UI: en la raíz el botón 🎯 está apagado y el tooltip dice por qué', pb.classList.contains('off') && /final de una rama limpia/.test(pb.title), pb.title);
      play('pd', 'nc');
      pb.listeners.click();
      check('JP UI: pulsarlo apagado no entra en la práctica y explica el motivo', A.mode === 'view' && /final de una rama limpia/.test(hint()), hint());
      play('qf', 'pb', 'qc', 'kc');
      check('JP UI: al final de una rama limpia el botón se enciende', !pb.classList.contains('off') && /Practicar esta rama/.test(pb.title), pb.title);
      play('qb'); els['js-pop'].children.find(c => /\(B\)/.test(c.textContent)).listeners.click();
      check('JP UI: en una rama ¿y si…? se vuelve a apagar', pb.classList.contains('off'));
      A.jsBack();
      lsStore.delete('joseki_pr_mode'); A.jsInitControls();
      const nSounds = sounds.length;
      pb.listeners.click();
      check('JP UI: entrar → modo práctica, barra de práctica en lugar de la del visor', A.mode === 'practice' && els['js-pr-controls'].style.display === 'flex' && els['js-controls'].style.display === 'none');
      check('JA UI: entrando desde el visor no hay ◀ ▶ de ramas', els['js-pr-prev'].style.display === 'none' && els['js-pr-count'].style.display === 'none' && els['js-pr-next'].style.display === 'none');
      check('JP UI: por defecto juegas los dos colores (●○)', A.prMode === 'BW' && els['js-pr-mode'].textContent === '●○');
      check('JP UI: la referencia completa en su esquina y la opuesta vacía', ['pd', 'nc', 'qf', 'pb', 'qc', 'kc'].every(m => stoneAt(m.charCodeAt(0) - 97, m.charCodeAt(1) - 97)) && !stoneAt(...opp('pd')));
      check('JP UI: al entrar no suena nada y la cabecera dice Practice', sounds.length === nSounds && /Practice ●○/.test(hint()), hint());
      tapOpp('pd');
      check('JP UI: jugada correcta → piedra negra en la esquina opuesta + sonido de piedra', stoneAt(...opp('pd'))?.c === 1 && sounds[sounds.length - 1] === 'stone' && A.pr.idx === 1);
      check('JP UI: marca de última jugada en la práctica', board.objs.some(o => o.type === 'CR' && o.x === opp('pd')[0] && o.y === opp('pd')[1]));
      const s1 = sounds.length;
      tapOpp('qc');
      check('JP UI: piedra de la rama que va más tarde → aviso suave, sin piedra ni sonido', /va más tarde/.test(hint()) && !stoneAt(...opp('qc')) && sounds.length === s1 && !els['board-wrap'].classList.contains('board-bad') && A.pr.idx === 1, hint());
      ui.window._boardClickHandler(10, 10);
      check('JP UI: piedra que no está en la rama → error: borde rojo, sonido wrong, aspa, sin piedra', els['board-wrap'].classList.contains('board-bad') && sounds[sounds.length - 1] === 'wrong'
        && board.objs.some(o => o.type === 'MA' && o.x === 10 && o.y === 10) && !stoneAt(10, 10) && A.pr.idx === 1);
      const s4 = sounds.length;
      ui.window._boardClickHandler(15, 3);
      check('JP UI: tocar una piedra de la referencia no hace nada', A.pr.idx === 1 && sounds.length === s4 && !board.objs.some(o => o.type === 'MA' && o.x === 15 && o.y === 3));
      els['js-pr-pass'].listeners.click();
      check('JP UI: tenuki cuando no toca → error', /no es tenuki/.test(hint()) && els['board-wrap'].classList.contains('board-bad') && A.pr.idx === 1, hint());
      tapOpp('nc');
      check('JP UI: reintentar bien quita el error y sigue', !els['board-wrap'].classList.contains('board-bad') && !board.objs.some(o => o.type === 'MA') && stoneAt(...opp('nc'))?.c === -1 && A.pr.idx === 2);
      // pista progresiva
      els['js-pr-hint'].listeners.click();
      let hn = board.objs.filter(o => o._num);
      check('JP UI: pista → solo el número de la siguiente jugada (3) en la referencia', hn.length === 1 && hn[0].text === '3' && hn[0].x === 16 && hn[0].y === 5, JSON.stringify(hn));
      els['js-pr-hint'].listeners.click();
      hn = board.objs.filter(o => o._num);
      check('JP UI: otra pulsación añade la siguiente (3 y 4)', hn.map(o => o.text).sort().join(',') === '3,4', hn.map(o => o.text).join(','));
      tapOpp('qf');
      hn = board.objs.filter(o => o._num);
      check('JP UI: al jugarla su número desaparece y queda el 4', hn.map(o => o.text).join(',') === '4', hn.map(o => o.text).join(','));
      tapOpp('pb'); tapOpp('qc');
      const s2 = sounds.length;
      tapOpp('kc');
      check('JP UI: completar → borde verde, piedra y luego right, cabecera Completed', els['board-wrap'].classList.contains('board-ok') && sounds.slice(s2).join(',') === 'stone,right' && /Completed/.test(hint()) && A.pr.done, sounds.slice(s2).join(','));
      check('JP UI: completada, la esquina se queda (12 piedras) y los botones de pista/tenuki se apagan', board.objs.filter(o => !o.type).length === 12 && els['js-pr-hint'].disabled && els['js-pr-pass'].disabled);
      const s3 = sounds.length;
      ui.window._boardClickHandler(10, 10);
      check('JP UI: completada, los toques no hacen nada', sounds.length === s3);
      A.jsRedraw();
      check('JP UI: repintar (volver a la pestaña) no repite el sonido de acierto', sounds.length === s3 && els['board-wrap'].classList.contains('board-ok'));
      els['js-pr-repeat'].listeners.click();
      check('JP UI: repetir vacía la esquina y empieza', !A.pr.done && A.pr.idx === 0 && board.objs.filter(o => !o.type).length === 6 && !els['board-wrap'].classList.contains('board-ok'));
      // un color: la app juega el otro
      els['js-pr-mode'].listeners.click();
      check('JP UI: el selector pasa a ● y se recuerda', A.prMode === 'B' && els['js-pr-mode'].textContent === '●' && lsStore.get('joseki_pr_mode') === 'B');
      els['js-pr-hint'].listeners.click(); els['js-pr-hint'].listeners.click();
      check('JP UI: con ● dos pistas numeran tus dos negras (1 y 3), no la blanca de la app', board.objs.filter(o => o._num).map(o => o.text).sort().join(',') === '1,3', board.objs.filter(o => o._num).map(o => o.text).join(','));
      tapOpp('pd');
      check('JP UI: con ● tras tu jugada la app está pensando (400 ms) y no acepta toques', A.pr.busy && timers.size === 1 && [...timers.values()][0].ms === 400);
      tapOpp('nc');
      check('JP UI: durante la espera tocar no juega', A.pr.idx === 1);
      flush();
      check('JP UI: la app juega la blanca en la esquina opuesta con sonido', stoneAt(...opp('nc'))?.c === -1 && A.pr.idx === 2 && !A.pr.busy && sounds[sounds.length - 1] === 'stone');
      tapOpp('qf');
      A.jsHideBars();
      check('JP UI: salir de la pestaña cancela la respuesta pendiente', timers.size === 0 && !A.pr.busy && els['js-pr-controls'].style.display === 'none');
      A.jsShowBar(); A.jsRedraw();
      check('JP UI: al volver se reanuda (la app vuelve a responder)', els['js-pr-controls'].style.display === 'flex' && timers.size === 1);
      flush();
      check('JP UI: …y responde', stoneAt(...opp('pb'))?.c === -1 && A.pr.idx === 4);
      els['js-pr-mode'].listeners.click();
      check('JP UI: con ○ cambiar de color reinicia y la app empieza con la negra', A.prMode === 'W' && A.pr.idx === 0 && A.pr.busy);
      flush();
      check('JP UI: …la negra aparece y ahora te toca', stoneAt(...opp('pd'))?.c === 1 && !A.pr.busy && A.pr.idx === 1);
      els['js-pr-hint'].listeners.click();
      check('JP UI: con ○ la pista numera tu blanca (2)', board.objs.filter(o => o._num).map(o => o.text).join(',') === '2');
      els['js-pr-mode'].listeners.click();   // vuelve a ●○
      els['js-pr-exit'].listeners.click();
      check('JP UI: salir → visor con la misma rama desplegada y su barra', A.mode === 'view' && A.pr === null && A.stack.length === 6 && els['js-controls'].style.display === 'flex' && els['js-pr-controls'].style.display === 'none'
        && board.objs.filter(o => !o.type).length === 6 && board.objs.some(o => o.type === 'CR'));
      // contexto: se coloca solo
      await A.jsOpenFile({ file: '4-4 Real', json: '4-4 Real.json', hash: 'ctx', lines: 49 });
      play('pd', 'qc');
      els['js-choices'].children.find(c => /Context/.test(c.textContent)).listeners.click();
      play('pc', 'qd', 'qe', 're', 'rf', 'qf', 'pe', 'rg', 'rd', 'sf', 'rc');
      pb.listeners.click();
      tapOpp('pd'); tapOpp('qc');
      check('JP UI: el contexto se coloca solo en la esquina de práctica cuando toca', A.pr.idx === 3 && stoneAt(...opp('mc'))?.c === 1);
      els['js-pr-hint'].listeners.click();
      check('JP UI: tras el contexto la pista numera la jugada 3', board.objs.filter(o => o._num).map(o => o.text).join(',') === '3');
      // TK: la app hace tenuki en la práctica
      els['js-pr-mode'].listeners.click();   // ●○ → ●
      const tkLine = [{ m: 'pd', c: 'B' }, { m: 'pass', c: 'W' }, { m: 'qc', c: 'B' }];
      A.jsPrStart(tkLine, 'view');
      tapOpp('pd'); const sTk = sounds.length; flush();
      check('TK UI: en la práctica, cuando la app (W) pasa suena «Blancas, tenuki» (sin sonido de piedra)', sounds.slice(sTk).join(',') === 'tenuki_w' && A.pr.idx === 2 && /tenuki ○/.test(hint()), sounds.slice(sTk).join(',') + ' | ' + hint());
      els['js-pr-mode'].listeners.click(); els['js-pr-mode'].listeners.click();   // → ○ → ●○
      await A.jsOpenFile({ file: '4-4 Joseki', json: '4-4 Joseki.json', hash: 'abc', lines: 9 });
      check('JP UI: abrir otro fichero sale de la práctica', A.mode === 'view' && A.pr === null && els['js-controls'].style.display === 'flex');
    }

    // ── JF: foto final ──
    {
      const fb = els['js-btn-photo'];
      const stoneAt = (x, y) => board.objs.find(o => o.x === x && o.y === y && !o.type);
      const stones = () => board.objs.filter(o => !o.type).length;
      check('JF UI: en la raíz hay 2 ramas limpias: botón 🖼 encendido y lo dice el tooltip', !fb.classList.contains('off') && /las 2 ramas limpias/.test(fb.title), fb.title);
      fb.listeners.click();
      check('JF UI: entrar → modo foto con su barra, 1/2', A.mode === 'photo' && els['js-ph-controls'].style.display === 'flex' && els['js-controls'].style.display === 'none' && els['js-ph-count'].textContent === '1/2');
      check('JF UI: se ve la foto final de la primera rama (6 piedras) y la cabecera lo dice', stones() === 6 && stoneAt(10, 2) && /Final position/.test(hint()) && /Low Enclosure/.test(hint()), hint());
      check('JF UI: sente de negras (última jugada blanca) con tooltip explicado', els['js-ph-sente'].textContent === '⚑●' && /Sente: negras/.test(els['js-ph-sente'].title) && /última jugada de la rama fue de blancas/.test(els['js-ph-sente'].title) && /iniciativa/.test(els['js-ph-sente'].title), els['js-ph-sente'].title);
      check('JF UI: sin tenukis, sin icono (botón oculto)', els['js-ph-tenuki'].textContent === '' && els['js-ph-tenuki'].style.display === 'none');
      // JA: franja de estado
      check('JA UI: la franja usa el estilo de josekis (crece hasta 3 líneas), sin nombre de fichero y con la ruta completa en el tooltip',
        els['board-hint'].className === 'js-hint' && !/4-4 Joseki/.test(hint()) && els['board-hint'].title === 'Low Enclosure · Final position', els['board-hint'].className + ' | ' + hint() + ' | ' + els['board-hint'].title);
      // JA: números en la foto
      const phn = els['js-ph-nums'];
      phn.listeners.click();
      check('JA UI: 🔢 en la foto numera las piedras de la rama (1..6)', board.objs.filter(o => o._num).map(o => o.text).sort().join(',') === '1,2,3,4,5,6' && phn.classList.contains('active'), board.objs.filter(o => o._num).map(o => o.text).join(','));
      check('JA UI: comparte la preferencia con el visor', lsStore.get('joseki_show_nums') === '1');
      phn.listeners.click();
      check('JA UI: al quitarlo desaparecen', !board.objs.some(o => o._num) && lsStore.get('joseki_show_nums') === '0');
      check('JF UI: ◀ apagado en la primera, ▶ encendido', els['js-ph-prev'].disabled && !els['js-ph-next'].disabled);
      els['js-ph-next'].listeners.click();
      check('JF UI: ▶ → 2/2, la otra rama (7 piedras) y ▶ se apaga', els['js-ph-count'].textContent === '2/2' && stones() === 7 && stoneAt(16, 9) && els['js-ph-next'].disabled && !els['js-ph-prev'].disabled);
      check('JF UI: sente de blancas al acabar con negras', els['js-ph-sente'].textContent === '⚑○');
      els['js-ph-next'].listeners.click();
      check('JF UI: en la última no vuelve a empezar', els['js-ph-count'].textContent === '2/2');
      const len = A.stack.length;
      ui.window._boardClickHandler(10, 10); ui.window._boardClickHandler(15, 3);   // Q16 = la jugada del visor en la raíz
      check('JF UI: tocar la foto no hace nada (ni juega en el visor de debajo)', stones() === 7 && A.mode === 'photo' && A.stack.length === len);
      // capturadas
      const cb = els['js-ph-caps'];
      check('JF UI: capturadas desactivado por defecto', !cb.classList.contains('active') && !board.objs.some(o => o._cap));
      cb.listeners.click();
      check('JF UI: el botón 👻 se activa y se recuerda', cb.classList.contains('active') && cb.attrs['aria-pressed'] === 'true' && lsStore.get('joseki_ph_caps') === '1');
      cb.listeners.click();
      // practicar desde la foto y volver
      els['js-ph-practice'].listeners.click();
      check('JF UI: 🎯 desde la foto entra en la misma práctica, con esa rama', A.mode === 'practice' && A.pr.from === 'photo' && A.pr.stack.length === 7 && els['js-pr-controls'].style.display === 'flex' && els['js-ph-controls'].style.display === 'none');
      check('JA UI: viniendo de la foto, la práctica muestra ◀ 2/2 ▶ (▶ apagado en la última)', els['js-pr-count'].style.display === '' && els['js-pr-count'].textContent === '2/2' && els['js-pr-next'].disabled && !els['js-pr-prev'].disabled);
      els['js-pr-prev'].listeners.click();
      check('JA UI: ◀ en la práctica pasa a practicar la rama anterior desde cero, sin salir a la foto', A.mode === 'practice' && A.pr.from === 'photo' && A.pr.stack.length === 6 && A.pr.idx === 0 && els['js-pr-count'].textContent === '1/2' && els['js-pr-prev'].disabled);
      els['js-pr-next'].listeners.click();
      check('JA UI: ▶ vuelve a la otra', A.pr.stack.length === 7 && els['js-pr-count'].textContent === '2/2');
      els['js-pr-exit'].listeners.click();
      check('JF UI: salir de la práctica vuelve a la foto, en la misma rama', A.mode === 'photo' && els['js-ph-count'].textContent === '2/2' && els['js-ph-controls'].style.display === 'flex' && stones() === 7);
      A.jsHideBars();
      check('JA UI: al salir de la pestaña la franja vuelve a su estilo normal', els['board-hint'].className === '' && els['board-hint'].title === '');
      A.jsShowBar(); A.jsRedraw();
      check('JF UI: salir y volver a la pestaña mantiene la foto', A.mode === 'photo' && els['js-ph-controls'].style.display === 'flex' && els['js-ph-count'].textContent === '2/2' && stones() === 7 && /Final position/.test(hint()));
      els['js-ph-exit'].listeners.click();
      check('JF UI: salir de la foto → visor con esa rama desplegada', A.mode === 'view' && A.stack.length === 7 && A.stack[6].m === 'qj' && els['js-controls'].style.display === 'flex' && els['js-ph-controls'].style.display === 'none'
        && board.objs.some(o => o.type === 'CR' && o.x === 16 && o.y === 9) && /End of line/.test(hint()), hint());
      // en una rama ¿y si…? no hay fotos
      A.jsRestart();
      play('pd', 'nc', 'qf', 'pb', 'qc', 'kc', 'qb'); els['js-pop'].children.find(c => /\(B\)/.test(c.textContent)).listeners.click();
      check('JF UI: en una rama ¿y si…? el botón 🖼 se apaga con el motivo', fb.classList.contains('off') && /ninguna rama limpia/.test(fb.title), fb.title);
      fb.listeners.click();
      check('JF UI: pulsarlo apagado avisa y no entra', A.mode === 'view' && /ninguna rama limpia/.test(hint()), hint());
      // fichero con contexto: 15 fotos, la del contexto incluye su piedra
      await A.jsOpenFile({ file: '4-4 Real', json: '4-4 Real.json', hash: 'ctx', lines: 49 });
      fb.listeners.click();
      check('JF UI: tu 4-4 real → 15 ramas limpias', els['js-ph-count'].textContent === '1/15');
      for (let i = 0; i < 14; i++) els['js-ph-next'].listeners.click();
      check('JF UI: la foto de la rama con contexto incluye la piedra de contexto', els['js-ph-count'].textContent === '15/15' && stoneAt(12, 2)?.c === 1);
      await A.jsOpenFile({ file: '4-4 Joseki', json: '4-4 Joseki.json', hash: 'abc', lines: 9 });
      check('JF UI: abrir otro fichero sale de la foto', A.mode === 'view' && els['js-ph-controls'].style.display === 'none' && els['js-controls'].style.display === 'flex');
    }
  }

  console.log(`\nRESULTADO JOSEKI: ${fails.length ? `${fails.length} FALLOS: ${fails.join(' | ')}` : 'TODO OK'} (${n} checks)`);
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error('ERROR FATAL', e); process.exit(2); });
