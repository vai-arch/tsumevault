// TK: aviso sonoro «tenuki» en los problemas de joseki. Genera los problemas a
// partir de los ficheros maestros reales del repo (joseki/*.sgf) con
// tools/generate_joseki_problems.py --no-publish, los lee con el parser REAL del
// cliente (wgo) y comprueba que las señales que usa el motor detectan los tres
// casos: A) el rival pasa (move.pass), B) el problema empieza tras un tenuki
// (startsAfterTenuki del comentario inicial), C) el problema acaba en «→ Ahora
// tenuki» (endsInTenuki del comentario RIGHT final).
//
//     node tests/test_tenuki.js
const fs = require('fs'), path = require('path'), vm = require('vm'), os = require('os'), cp = require('child_process');
const ROOT = path.join(__dirname, '..');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

// 1. Problemas generados de los ficheros reales
const OUT = fs.mkdtempSync(path.join(os.tmpdir(), 'tk-'));
const py = process.platform === 'win32' ? 'python' : 'python3';
cp.execFileSync(py, [path.join(ROOT, 'tools', 'generate_joseki_problems.py'), path.join(ROOT, 'joseki'), OUT, '--no-publish'], { stdio: 'pipe' });
const files = [];
(function walk(d) { for (const f of fs.readdirSync(d)) { const p = path.join(d, f); if (fs.statSync(p).isDirectory()) walk(p); else if (f.endsWith('.sgf')) files.push(p); } })(OUT);
check('se generan problemas de los ficheros de josekis del repo', files.length > 50, String(files.length));

// 2. Parser real y funciones reales de la página
const ctx = { console };
ctx.window = ctx; ctx.self = ctx;
ctx.document = { createElement: () => ({ getContext: () => ({}), style: {} }), getElementsByTagName: () => [{ src: 'wgo/wgo.min.js' }], querySelector: () => null };
ctx.navigator = { userAgent: 'node' };
vm.createContext(ctx);
for (const f of ['wgo.min.js', 'sgfparser.js', 'kifu.js']) vm.runInContext(fs.readFileSync(path.join(ROOT, 'wgo', f), 'utf8'), ctx, { filename: f });
const html = require('./page_source.js').pageSource();
function grab(sig) {
  const i = html.indexOf(sig); if (i < 0) throw new Error('no encontrado: ' + sig);
  let d = 0, j = html.indexOf('{', i);
  for (let k = j; k < html.length; k++) { if (html[k] === '{') d++; else if (html[k] === '}') { d--; if (d === 0) return html.slice(i, k + 1); } }
  throw new Error('sin cerrar: ' + sig);
}
vm.runInContext(['function parseSgfTree(', 'function startsAfterTenuki(', 'function endsInTenuki(', 'function tenukiSfx(', 'function getPlayerToMove('].map(grab).join('\n') +
  '\nthis.__f = { parseSgfTree, startsAfterTenuki, endsInTenuki, tenukiSfx, getPlayerToMove };', ctx);
const F = ctx.__f;

// 3. Casos
let nA = 0, nAfin = 0, nB = 0, nC = 0;
const bad = [];
for (const file of files) {
  const sgf = fs.readFileSync(file, 'utf8'), name = path.basename(file);
  const root = F.parseSgfTree(sgf);
  if (!root) { bad.push(name + ': no parsea'); continue; }
  // B — oráculo independiente: el generador solo pone CR en la raíz si la última
  // jugada puesta NO fue un pase.
  const lastWasPass = !/CR\[[a-s]{2}\]/.test(sgf.slice(0, sgf.indexOf(';', 2)));
  if (F.startsAfterTenuki(root.comment) !== lastWasPass) bad.push(name + ': B ' + F.startsAfterTenuki(root.comment) + ' / pase ' + lastWasPass);
  if (lastWasPass) nB++;
  // A y C recorriendo el árbol
  (function walk(n, depth) {
    for (const k of n.children || []) {
      if (k.move && k.move.pass) {
        nA++;
        // TVREQ-78: el pase lleva color y, en el caso A, es del rival (el contrario a PL)
        if (k.move.c !== -F.getPlayerToMove(root)) bad.push(name + ': color del pase ' + k.move.c + ' / jugador ' + F.getPlayerToMove(root));
        if (!F.startsAfterTenuki(k.comment)) bad.push(name + ': pase sin «Tenuki.» en el comentario');
        if (/^RIGHT/.test(k.comment || '')) nAfin++;
      }
      const fin = !(k.children && k.children.length) && /^RIGHT/.test(k.comment || '');
      if (F.endsInTenuki(k.comment)) { nC++; if (!fin) bad.push(name + ': «→ Ahora tenuki» fuera del RIGHT final'); }
      walk(k, depth + 1);
    }
  })(root, 0);
  if (F.endsInTenuki(root.comment)) bad.push(name + ': «→ Ahora tenuki» en el comentario inicial');
}
check('B: «empieza tras un tenuki» coincide con «la última jugada puesta fue un pase» en todos los problemas', !bad.some(b => / B /.test(b)), bad.filter(b => / B /.test(b)).join(' | '));
check('A: cada pase del rival se lee como move.pass y su comentario empieza por «Tenuki.»', !bad.some(b => /pase sin/.test(b)), bad.filter(b => /pase sin/.test(b)).join(' | '));
check('C: «→ Ahora tenuki» solo aparece en el RIGHT final', !bad.some(b => /Ahora tenuki/.test(b)), bad.filter(b => /Ahora tenuki/.test(b)).join(' | '));
// (B no se da en los ficheros de hoy —ningún tramo empieza justo tras un pase del rival—;
// el oráculo de arriba lo comprueba igual en todos los problemas y abajo hay casos sueltos)
check('A y C existen en los josekis reales (A ' + nA + ', de ellos ' + nAfin + ' cierran el problema; B ' + nB + ', C ' + nC + ')', nA > 0 && nAfin > 0 && nC > 0);
check('A: si el pase del rival cierra el problema, «tenuki» suena detrás del acierto', /if \(\/\^RIGHT\/i\.test\(\(oppNode\.comment \|\| ''\)\.trim\(\)\)\) setTimeout\(/.test(html));
check('ningún problema deja de parsear', !bad.some(b => /no parsea/.test(b)));
check('(78) A: cada pase del rival trae su color, el contrario al tuyo', !bad.some(b => /color del pase/.test(b)), bad.filter(b => /color del pase/.test(b)).slice(0, 3).join(' | '));

// 4. Funciones sueltas
check('B: una línea «Tenuki.» en mitad del comentario cuenta', F.startsAfterTenuki('4-4 · Juegas B\nTenuki. Blancas juegan fuera\n→ Ahora …'));
check('B: «(Tras tu tenuki)» o «¿Y si haces tenuki?» no cuentan (son tu tenuki anterior)', !F.startsAfterTenuki('4-4 · Juegas B\n(Tras tu tenuki)') && !F.startsAfterTenuki('4-4 · Juegas B\n¿Y si haces tenuki? X'));
check('B: sin comentario, no', !F.startsAfterTenuki(undefined) && !F.startsAfterTenuki(''));
check('C: «RIGHT\\n→ Ahora tenuki» sí; «RIGHT» a secas no', F.endsInTenuki('RIGHT\n→ Ahora tenuki. Juega fuera') && !F.endsInTenuki('RIGHT') && !F.endsInTenuki(undefined));

// 5. TVREQ-78: «Negras, tenuki» / «Blancas, tenuki» según quién lo hace
check('(78) tenukiSfx: negras (1 de WGo y \'B\' de josekis) → tenuki_b', F.tenukiSfx(1) === 'tenuki_b' && F.tenukiSfx('B') === 'tenuki_b');
check('(78) tenukiSfx: blancas (-1 y \'W\') → tenuki_w', F.tenukiSfx(-1) === 'tenuki_w' && F.tenukiSfx('W') === 'tenuki_w');
check('(78) A: el rival pasa → color de su pase', /const tk = tenukiSfx\(oppNode\.move\.c\);/.test(html) && (html.match(/playSound\(tk\)/g) || []).length === 2);
check('(78) B: empieza tras un tenuki → color del rival (-playerC)', /if \(tenukiStart\) playSound\(tenukiSfx\(-playerC\)\)/.test(html));
check('(78) C: «→ Ahora tenuki» → tu color (playerC)', /if \(endsInTenuki\(comment\)\)[^\n]*playSound\(tenukiSfx\(playerC\)\)/.test(html));
check('(78) visor y práctica: el color viaja en la señal', /sig\.tenuki = opt\.via \? opt\.via\.c : null/.test(html) && /tenuki: n\.m === 'pass' \? n\.c : null/.test(html)
  && /signal\.tenuki\) playSound\(tenukiSfx\(signal\.tenuki\)\)/.test(html) && /sig\.tenuki\) playSound\(tenukiSfx\(sig\.tenuki\)\)/.test(html));
check('(78) ya no queda ningún playSound(\'tenuki\') sin color', !/playSound\('tenuki'\)/.test(html));

// 6. Los sonidos existen, se cargan y se cachean; el antiguo ya no
const sw = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
for (const [k, f] of [['tenuki_b', 'tenuki_negras'], ['tenuki_w', 'tenuki_blancas']]) {
  const p = path.join(ROOT, 'audio', f + '.mp3');
  check(`(78) audio/${f}.mp3 está en el repo`, fs.existsSync(p) && fs.statSync(p).size > 1000);
  check(`(78) SFX.${k} carga ${f}.mp3`, new RegExp(`${k}: new Audio\\('audio/${f}\\.mp3'\\)`).test(html));
  check(`(78) el service worker cachea ${f}.mp3`, sw.includes(`'/tsumevault/audio/${f}.mp3'`));
}
check('(78) tenuki.mp3 ya no está ni se usa', !fs.existsSync(path.join(ROOT, 'audio', 'tenuki.mp3')) && !/audio\/tenuki\.mp3/.test(html) && !/audio\/tenuki\.mp3/.test(sw));

fs.rmSync(OUT, { recursive: true, force: true });
console.log(FAILS ? `RESULTADO TENUKI: ${FAILS} FALLOS (${N} checks)` : `RESULTADO TENUKI: TODO OK (${N} checks)`);
process.exit(FAILS ? 1 : 0);
