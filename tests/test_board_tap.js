// TVREQ-40: un toque en el margen de las coordenadas (WGo lo convierte en -1) no debe contar como jugada
// en los problemas. Prueba onBoard (js/board_core.js) y el manejador de toques de los problemas, extraído de
// tsumevault.html y ejecutado con dobles.  Uso: node tests/test_board_tap.js
const fs = require('fs'), path = require('path'), vm = require('vm');
const ROOT = path.join(__dirname, '..');
let N = 0, FAILS = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

// 1. onBoard, cargando board_core.js tal cual
const el = () => ({ style: {}, dataset: {}, classList: { add() { }, remove() { } }, addEventListener() { }, appendChild(c) { return c; }, setAttribute() { } });
const ctx = { console, Math, Number, navigator: { userAgent: 'node' }, localStorage: { getItem: () => null, setItem() { }, removeItem() { } },
  Image: function () { }, Audio: function () { this.play = () => Promise.resolve(); }, matchMedia: () => ({ matches: false, addEventListener() { } }) };
ctx.window = ctx; ctx.self = ctx;
ctx.document = { createElement: el, createElementNS: el, getElementById: el, getElementsByTagName: () => [{ src: 'wgo/wgo.min.js' }],
  querySelector: () => null, querySelectorAll: () => [], body: el(), documentElement: el(), addEventListener() { } };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ROOT, 'wgo/wgo.min.js'), 'utf8'), ctx);
vm.runInContext(fs.readFileSync(path.join(ROOT, 'js/board_core.js'), 'utf8'), ctx);
const run = c => vm.runInContext(c, ctx);
check('board_core.js define onBoard', run('typeof onBoard') === 'function');
for (const n of [9, 13, 19]) {
  run(`wgoBoard = { size: ${n} }`);
  const inside = [[0, 0], [n - 1, 0], [0, n - 1], [n - 1, n - 1], [Math.floor(n / 2), 0], [0, Math.floor(n / 2)]];
  const outside = [[-1, 0], [0, -1], [-1, -1], [n, 0], [0, n], [n, n], [-2, 3], [3, -2], [n - 1, -1]];
  check(`${n}x${n}: esquinas y bordes dentro`, inside.every(([x, y]) => run(`onBoard(${x}, ${y})`) === true));
  check(`${n}x${n}: -1, -2 y size fuera`, outside.every(([x, y]) => run(`onBoard(${x}, ${y})`) === false));
}
run('wgoBoard = null');
check('sin tablero: 19 por defecto', run('onBoard(18, 18)') === true && run('onBoard(19, 0)') === false);
check('no enteros fuera', run('onBoard(1.5, 2)') === false && run('onBoard(undefined, 2)') === false && run('onBoard(NaN, 0)') === false);

// 2. manejador de toques de los problemas
const html = fs.readFileSync(path.join(ROOT, 'tsumevault.html'), 'utf8');
const START = 'window._boardClickHandler = function(x, y) {';
const i0 = html.indexOf(START);
check('guarda: el manejador está en tsumevault.html una sola vez', i0 > 0 && html.indexOf(START, i0 + 1) === -1);
let depth = 0, i1 = -1;
for (let i = i0 + START.length - 1; i < html.length; i++) {
  if (html[i] === '{') depth++;
  else if (html[i] === '}' && --depth === 0) { i1 = i + 1; break; }
}
const handlerSrc = html.slice(i0, i1) + ';';

function harness(state) {
  const log = [];
  const S = Object.assign({ explore: null, branchPending: null, waitingForNext: false, answered: false, choiceLock: false, tapConfirm: false,
    pendingTap: null, currentProblem: {}, tapToAdvance: false, freeMode: false, playerC: 1 }, state);
  const c = { window: {}, S, log, console };
  vm.createContext(c);
  vm.runInContext(`
    const SIZE = 9;
    var wgoBoard = { obj_arr: Array.from({ length: SIZE }, () => Array.from({ length: SIZE }, () => [])), addObject(o) { log.push('addObject'); } };
    function onBoard(x, y) { return Number.isInteger(x) && Number.isInteger(y) && x >= 0 && y >= 0 && x < SIZE && y < SIZE; }
    function clearGhost() { }
    function clearPending() { log.push('clearPending'); S.pendingTap = null; }
    function exploreClick(x, y) { log.push('exploreClick ' + x + ',' + y); }
    function onBoardClickExecute(x, y) { log.push('execute ' + x + ',' + y); }
    function advanceProblem() { log.push('next'); }
    ` +
    // las variables del cierre de la página se leen y escriben sobre S
    ['explore', 'branchPending', 'waitingForNext', 'answered', 'choiceLock', 'tapConfirm', 'pendingTap', 'currentProblem', 'tapToAdvance', 'freeMode', 'playerC']
      .map(v => `Object.defineProperty(globalThis, '${v}', { get: () => S.${v}, set: v => { S.${v} = v; } });`).join('\n') +
    handlerSrc, c);
  // un toque con x = -1 revienta en obj_arr[-1][y] (igual que en el navegador): se apunta como 'throw'
  return { tap: (x, y) => { try { c.window._boardClickHandler(x, y); } catch (e) { log.push('throw'); } }, log, S };
}

let h = harness({});
h.tap(3, 4);
check('guarda: un toque dentro se juega (el manejador extraído funciona)', h.log.join('|') === 'execute 3,4', h.log.join('|'));
for (const [x, y] of [[-1, 4], [4, -1], [-1, -1], [-2, 0]]) {
  h = harness({}); h.tap(x, y);
  check(`margen (${x},${y}): no se evalúa como jugada (ni WRONG ni sonido)`, h.log.length === 0, h.log.join('|'));
}
h = harness({ tapConfirm: true }); h.tap(-1, 2);
check('doble toque: el margen no pone fantasma pendiente', h.log.length === 0 && h.S.pendingTap === null, h.log.join('|'));
h = harness({ tapConfirm: true, pendingTap: { x: 2, y: 2 } }); h.tap(-1, 2);
check('doble toque: el margen conserva el pendiente que había', h.log.length === 0 && h.S.pendingTap && h.S.pendingTap.x === 2, h.log.join('|'));
h = harness({ tapConfirm: true, pendingTap: { x: 2, y: 2 } }); h.tap(2, 2);
check('guarda: el doble toque dentro sí confirma', h.log.join('|') === 'clearPending|execute 2,2', h.log.join('|'));
h = harness({ waitingForNext: true, freeMode: true, answered: true }); h.tap(-1, 3);
check('problema resuelto: tocar el margen sigue pasando al siguiente', h.log.join('|') === 'next', h.log.join('|'));
let fired = 0;
h = harness({ branchPending: () => { fired++; }, answered: true }); h.tap(4, -1);
check('variante pendiente: tocar el margen la sigue lanzando', fired === 1 && h.S.branchPending === null);
h = harness({ explore: { turn: 1 } }); h.tap(-1, 5);
check('Explorar: el margen no juega nada', h.log.length === 0, h.log.join('|'));
h = harness({ explore: { turn: 1 } }); h.tap(5, -1);
check('Explorar: el margen de arriba tampoco juega', h.log.length === 0, h.log.join('|'));
h = harness({ explore: { turn: 1 }, tapConfirm: true, pendingTap: { x: 1, y: 1 } }); h.tap(9, 1);
check('Explorar con doble toque: el margen no toca el pendiente', h.log.length === 0 && h.S.pendingTap.x === 1, h.log.join('|'));
h = harness({ explore: { turn: 1 } }); h.tap(5, 5);
check('guarda: Explorar dentro sí juega', h.log.join('|') === 'exploreClick 5,5', h.log.join('|'));

console.log(`\n${N - FAILS}/${N} PASS`);
console.log(FAILS ? 'RESULTADO TOQUE FUERA: FALLOS' : 'RESULTADO TOQUE FUERA: TODO OK');
process.exit(FAILS ? 1 : 0);
