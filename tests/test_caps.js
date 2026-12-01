// Piedras capturadas por cada bando (casilla junto a #board-hint): capsShow / capsHide de
// js/board_core.js con el WGo real; Play las toma de aiPosition (handicap con setStone, no cuenta).
//
//     node tests/test_caps.js
const fs = require('fs'), path = require('path'), vm = require('vm');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

const ROOT = path.join(__dirname, '..');
const core = fs.readFileSync(path.join(ROOT, 'js', 'board_core.js'), 'utf8');
const html = fs.readFileSync(path.join(ROOT, 'tsumevault.html'), 'utf8');
const pure = fs.readFileSync(path.join(ROOT, 'js', 'ai_pure.js'), 'utf8');
function fnSource(text, name) {
  const a = text.indexOf('function ' + name + '(');
  if (a < 0) throw new Error('no existe ' + name);
  let i = text.indexOf('{', a), depth = 0;
  for (; i < text.length; i++) { if (text[i] === '{') depth++; else if (text[i] === '}' && --depth === 0) break; }
  return text.slice(a, i + 1);
}

// DOM mínimo: la casilla ya creada (la creación se comprueba en el navegador)
const num = () => ({ textContent: '' });
const nums = [num(), num()];
const caps = { id: 'caps', style: { display: 'none' }, querySelectorAll: sel => (sel === '.caps-n' ? nums : []) };
const ctx = { window: {}, navigator: { userAgent: 'node' }, console };
ctx.window = ctx;
ctx.document = { getElementById: id => (id === 'caps' ? caps : null), getElementsByTagName: () => [{ src: 'wgo/wgo.min.js' }], createElement: () => ({ style: {} }) };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ROOT, 'wgo', 'wgo.min.js'), 'utf8'), ctx);
vm.runInContext(['capsEl', 'capsShow', 'capsHide'].map(n => fnSource(core, n)).join('\n') + '\n' +
  pure.match(/^const AI_COLS = .*$/m)[0] + '\n' + fnSource(pure, 'aiFromGtp') + '\n' + fnSource(html, 'aiPosition'), ctx);
const shown = () => [nums[0].textContent, nums[1].textContent].join(',');

// Visor: negras capturan 1 en la esquina, luego blancas capturan 2
const g = new ctx.WGo.Game(9);
for (const [x, y, c] of [[1, 0, 1], [0, 0, -1], [0, 1, 1]]) g.play(x, y, c);
ctx.capsShow(g);
check('negras capturan 1: casilla visible con 1,0', caps.style.display === 'flex' && shown() === '1,0', shown());
check('anti-vacío: la captura ocurrió de verdad', g.getStone(0, 0) === 0);
for (const [x, y, c] of [[8, 7, -1], [7, 8, 1], [8, 8, 1], [6, 8, -1], [7, 7, -1]]) g.play(x, y, c);   // blancas rodean dos negras (7,8)-(8,8)
ctx.capsShow(g);
check('blancas capturan 2: 1,2', shown() === '1,2', shown());
ctx.capsHide();
check('capsHide oculta la casilla', caps.style.display === 'none');

// Play: aiPosition con handicap (setStone) y una captura de blancas en GTP
const game = { hc_stones: ['D4', 'Q16'], moves: [['W', 'A1'], ['B', 'B1'], ['W', 'Q4'], ['B', 'A2']] };
const pg = ctx.aiPosition(game);
ctx.capsShow(pg);
check('Play: el handicap no cuenta y la captura de negras sí (1,0)', shown() === '1,0', shown());
check('anti-vacío: las piedras de handicap están en el tablero', pg.getStone(3, 15) === ctx.WGo.B);

console.log(`\n${N - FAILS}/${N} PASS`);
process.exit(FAILS ? 1 : 0);
