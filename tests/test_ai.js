#!/usr/bin/env node
/* test_ai.js — IA3: funciones puras de la partida contra la IA (ai_bundle.js,
 * extraído de tsumevault.html con extract_ai.py). Uso:
 *     python tests/extract_ai.py && node tests/test_ai.js
 */
'use strict';
const fs = require('fs');
const vm = require('node:vm');
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(require('path').join(__dirname, 'ai_bundle.js'), 'utf8'), ctx);
const fails = [];
function check(name, cond, extra = '') { console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : '  ' + extra)); if (!cond) fails.push(name); }
const J = JSON.stringify;
const f = (code) => vm.runInContext(code, ctx);

// Coordenadas GTP <-> WGo (x izquierda->derecha, y arriba->abajo)
check('coords: esquinas y la columna sin I', f("aiToGtp(0,0)") === 'A19' && f("aiToGtp(18,18)") === 'T1' && f("aiToGtp(8,9)") === 'J10' && f("aiToGtp(3,15)") === 'D4');
let roundtrip = true;
for (let x = 0; x < 19; x++) for (let y = 0; y < 19; y++) { const p = f(`aiFromGtp(aiToGtp(${x},${y}))`); if (!p || p.x !== x || p.y !== y) roundtrip = false; }
check('coords: ida y vuelta en las 361 intersecciones', roundtrip);
check('coords: inválidos -> null (I, fuera, pase, ceros a la izquierda)',
  ['I5', 'U3', 'A0', 'A20', 'pass', '', 'D04', 'd4'].every(v => f(`aiFromGtp(${J(v)})`) === null));
check('coords SGF: D4 = dp, Q16 = pd, pase vacío', f("aiSgfCoord('D4')") === 'dp' && f("aiSgfCoord('Q16')") === 'pd' && f("aiSgfCoord('pass')") === '');

// Handicap
let hcOk = true;
for (let n = 2; n <= 9; n++) { const s = f(`aiHandicapStones(${n})`); if (s.length !== n || new Set(s).size !== n || s.some(v => !f(`aiFromGtp(${J(v)})`))) hcOk = false; }
check('handicap: de 2 a 9 piedras, distintas y válidas', hcOk);
check('handicap: 0 y 1 sin piedras', f('aiHandicapStones(0)').length === 0 && f('aiHandicapStones(1)').length === 0);
check('handicap: devuelve copia (no comparte la tabla)', (() => { const a = f('aiHandicapStones(2)'); a.push('X'); return f('aiHandicapStones(2)').length === 2; })());

// Niveles
check('niveles: etiquetas', f("aiLevelName('katago:rank_15k')") === '15k' && f("aiLevelName('katago:rank_3d')") === '3d' && f("aiLevelName('katago:max')") === 'Máximo');
// Motores extra (ai_engines.json): etiqueta del servidor; sin ella, 'motor nivel'
check('motores extra: etiqueta publicada por el servidor', f("aiLevelName('gnugo:10', { 'gnugo:10': 'GNU Go 10' })") === 'GNU Go 10');
check('motores extra: sin etiqueta guardada -> "gnugo 10"; las de KataGo no cambian con etiquetas ajenas',
  f("aiLevelName('gnugo:10')") === 'gnugo 10' && f("aiLevelName('gnugo:10', {})") === 'gnugo 10' && f("aiLevelName('fuego:sims_3000', null)") === 'fuego sims_3000'
  && f("aiLevelName('katago:rank_15k', { 'gnugo:10': 'GNU Go 10' })") === '15k' && f("aiLevelName('toString', {})") === 'toString');
check('motores extra: fuerza publicada por el servidor', f("aiLevelStrength('gnugo:10', { 'gnugo:10': '~7k' })") === '~7k');
check('motores extra: sin fuerza -> null (mapa sin la clave, vacío, null, valor vacío o propiedad heredada)',
  f("aiLevelStrength('fuego:sims_1000', { 'gnugo:10': '~7k' })") === null && f("aiLevelStrength('gnugo:10', {})") === null
  && f("aiLevelStrength('gnugo:10', null)") === null && f("aiLevelStrength('gnugo:10', { 'gnugo:10': '' })") === null
  && f("aiLevelStrength('toString', {})") === null);
check('motores extra: texto de la fuerza', f("aiStrengthText('~7k')") === '≈ 7k' && f("aiStrengthText('~ 5k')") === '≈ 5k'
  && f("aiStrengthText('3k')") === '≈ 3k' && f("aiStrengthText(null)") === '' && f("aiStrengthText('')") === '');
check('motores extra: qué niveles lo son', f("aiIsExtraLevel('gnugo:10')") && f("aiIsExtraLevel('fuego:sims_3000')")
  && !f("aiIsExtraLevel('katago:rank_15k')") && !f("aiIsExtraLevel('katago:max')") && !f("aiIsExtraLevel('rank_15k')")
  && !f("aiIsExtraLevel('')") && !f("aiIsExtraLevel(null)") && !f("aiIsExtraLevel('GnuGo:10')"));
const lv = f('aiDefaultLevels()');
check('niveles: lista por defecto = la del servidor (20k..1k, 1d..9d, max)', lv.length === 30 && lv[0] === 'katago:rank_20k' && lv[19] === 'katago:rank_1k' && lv[20] === 'katago:rank_1d' && lv[29] === 'katago:max');

// Partida nueva
let g = f("aiNewGame({ level: 'katago:rank_12k', handicap: 0, holder: 'me', myColor: 'W', rules: 'japanese' })");
check('igualada japonesa: mi color elegido, komi 6.5, handicap 0', g.my_color === 'W' && g.komi === 6.5 && g.handicap === 0 && g.hc_stones.length === 0, J(g));
g = f("aiNewGame({ level: 'x', handicap: 0, myColor: 'B', rules: 'chinese' })");
check('igualada china: komi 7.5', g.komi === 7.5 && g.rules === 'chinese', J(g));
g = f("aiNewGame({ level: 'x', handicap: 3, holder: 'me', myColor: 'W', rules: 'japanese' })");
check('recibo 3: negras, +3, komi 0.5, 3 piedras (mi color elegido se ignora)', g.my_color === 'B' && g.handicap === 3 && g.komi === 0.5 && g.hc_stones.length === 3, J(g));
g = f("aiNewGame({ level: 'x', handicap: 6, holder: 'ai', myColor: 'B', rules: 'japanese' })");
check('doy 6: blancas, -6', g.my_color === 'W' && g.handicap === -6 && g.hc_stones.length === 6, J(g));
g = f("aiNewGame({ level: 'x', handicap: 1, holder: 'me', rules: 'japanese' })");
check('handicap 1: negras sin piedras y komi 0.5', g.my_color === 'B' && g.handicap === 1 && g.hc_stones.length === 0 && g.komi === 0.5, J(g));

// Turnos y pases
check('turno: sin handicap empiezan negras', f("aiToPlay({ moves: [], hc_stones: [] })") === 'B');
check('turno: handicap 1 empiezan negras', f("aiToPlay(aiNewGame({ level:'x', handicap:1, holder:'ai', rules:'japanese' }))") === 'B');
check('turno: handicap >=2 empiezan blancas', f("aiToPlay({ moves: [], hc_stones: ['D4','Q16'] })") === 'W');
check('turno: alterna tras cada jugada (pases incluidos)', f("aiToPlay({ moves: [['W','pass']], hc_stones: ['D4','Q16'] })") === 'B' && f("aiToPlay({ moves: [['B','D4'],['W','pass']], hc_stones: [] })") === 'B');
check('dos pases seguidos terminan; uno solo o separados, no',
  f("aiTwoPasses({ moves: [['B','D4'],['W','pass'],['B','pass']] })") === true
  && f("aiTwoPasses({ moves: [['B','pass']] })") === false
  && f("aiTwoPasses({ moves: [['B','pass'],['W','D4'],['B','pass']] })") === false);

// Score con signo y regla del abandono
check('score: negras ganan con W-3.5 -> +3.5 para mí con negras', f("aiMyScore('passes', -3.5, 'B')") === 3.5 && f("aiMyScore('passes', -3.5, 'W')") === -3.5);
check('score: estimación redondeada a 1 decimal', f("aiMyScore('passes', 2.37, 'W')") === 2.4);
check('abandono mío con estimación a favor -> derrota mínima -0.5', f("aiMyScore('resign_me', -8, 'B')") === -0.5 && f("aiMyScore('resign_me', 0, 'B')") === -0.5);
check('abandono mío con estimación en contra -> se respeta', f("aiMyScore('resign_me', 20, 'B')") === -20);
check('abandono de la IA con estimación en contra -> victoria mínima +0.5', f("aiMyScore('resign_ai', 5, 'B')") === 0.5);
check('sin -0 (empate exacto)', Object.is(f("aiMyScore('passes', 0, 'B')"), 0));

// Resultado y SGF
check('RE: abandonos y puntos', f("aiResultString('resign_me', -0.5, 'B')") === 'W+R' && f("aiResultString('resign_ai', 3, 'W')") === 'W+R'
  && f("aiResultString('passes', 12.5, 'W')") === 'W+12.5' && f("aiResultString('passes', -3.5, 'W')") === 'B+3.5' && f("aiResultString('passes', 0, 'B')") === '0');
g = f(`(() => { const g = aiNewGame({ level: 'katago:rank_15k', handicap: 2, holder: 'me', rules: 'chinese' }); g.moves = [['W','Q4'],['B','pass'],['W','C3']]; return g; })()`);
ctx.__g = g;
const sgf = f("aiBuildSgf(__g, { endType: 'passes', score: 12.5, date: '2026-11-13', myName: 'Jugador', aiName: 'KataGo 15k' })");
check('SGF: cabecera, handicap, reglas, jugadores y resultado',
  sgf.startsWith('(;GM[1]FF[4]CA[UTF-8]') && sgf.includes('SZ[19]KM[0.5]RU[Chinese]HA[2]AB[dp][pd]') && sgf.includes('PB[Jugador]PW[KataGo 15k]RE[B+12.5]'), sgf);
check('SGF: jugadas en orden, pase como []', sgf.endsWith(';W[pp];B[];W[cq])'), sgf);
check('SGF: escapa ] y \\ en textos', f("aiBuildSgf(__g, { endType: 'resign_me', score: -0.5, date: 'd', myName: 'a]b\\\\c', aiName: 'x' })").includes('PB[a\\]b\\\\c]'));

// Atrás
const U = (my, moves) => { ctx.__u = { my_color: my, moves }; return f('aiUndoLength(__u)'); };
check('atrás: quita mi última jugada y la respuesta de la IA', U('B', [['B','D4'],['W','Q16'],['B','C3'],['W','pass']]) === 2);
check('atrás: si la IA no respondió (error), quita solo la mía', U('B', [['B','D4'],['W','Q16'],['B','C3']]) === 2);
check('atrás: con la IA empezando (yo blancas) conserva su primera jugada', U('W', [['B','Q16'],['W','D4'],['B','Q4']]) === 1);
check('atrás: sin jugadas propias -> null (botón deshabilitado)', U('W', [['B','Q16']]) === null && U('B', []) === null);

// ── IA4: estadísticas ──
check('rango: 20k=0, 1k=19, 1d=20, 9d=28; max y otros motores fuera',
  f("aiRankIdx('katago:rank_20k')") === 0 && f("aiRankIdx('katago:rank_1k')") === 19 && f("aiRankIdx('katago:rank_1d')") === 20
  && f("aiRankIdx('katago:rank_9d')") === 28 && f("aiRankIdx('katago:max')") === null && f("aiRankIdx('gnugo:10')") === null && f("aiRankIdx('katago:rank_21k')") === null);
let rt = true; for (let i = 0; i <= 28; i++) if (f(`aiRankIdx(aiRankLevel(${i}))`) !== i) rt = false;
check('rango: ida y vuelta índice <-> nivel', rt);
const G = (lvl, h, score, extra = {}) => Object.assign({ ai_level: `katago:rank_${lvl}`, handicap: h, score, played_at: '2026-11-01T10:00:00Z', deleted: 0 }, extra);
ctx.__games = [G('15k', -6, 75), G('15k', -6, -20), G('9k', 5, 36), G('9k', 3, -10), G('3k', 9, 94), G('12k', 0, 65),
  G('14k', -2, 50, { deleted: 1 }), Object.assign(G('15k', 0, 500), { ai_level: 'katago:max' })];
const cells = f('aiGrid(__games)');
check('rejilla: media por casilla (15k dando 6: +75 y -20 -> 27.5, 2 partidas)', cells['5|-6'].n === 2 && cells['5|-6'].avg === 27.5, J(cells));
check('rejilla: ignora borradas y Máximo', !('6|-2' in cells) && Object.keys(cells).length === 5, J(Object.keys(cells)));
ctx.__cells = cells;
// Filas ocultas de la rejilla: ganadas dando 9, o a más de 3 rangos del más fuerte en verde y sin partidas
const RI = (lv) => f(`aiRankIdx('katago:rank_${lv}')`);
ctx.__hg = [G('15k', -9, 5), G('12k', -9, -3), G('10k', 2, 8), G('6k', 9, -20), G('3k', 9, 4, { deleted: 1 }),
  Object.assign(G('15k', -9, 30), { ai_level: 'gnugo:10' }), Object.assign(G('15k', 9, 30), { ai_level: 'pachi:sims_20000' })];
ctx.__hc = f('aiGrid(__hg)');
const hid = (t, keep) => f(`aiHiddenRows(__hc, ${t}, ${keep ? 'new Set(' + J(keep) + ')' : 'null'})`);
{
  const exp = [RI('15k')];
  for (let i = RI('10k') + 4; i <= 28; i++) if (i !== RI('6k') && i !== RI('1d')) exp.push(i);
  exp.push('gnugo:10');
  check('filas ocultas: ganada dando 9 (15k), lejanas sin partidas (más de 3 sobre 10k) salvo la jugada (6k) y la dorada (1d), y el motor ganado dando 9',
    J(hid(RI('8k'), [RI('1d')])) === J(exp), J(hid(RI('8k'), [RI('1d')])));
}
check('filas ocultas: dando 9 en rojo no oculta (12k); justo 3 por encima (7k) se ve; borradas y motores extra no cuentan',
  !hid(0).includes(RI('12k')) && !hid(0).includes(RI('7k')) && hid(0).includes(RI('6k') + 1) && hid(0).includes(RI('3k')));
check('filas ocultas: el nivel objetivo nunca, aunque se gane dando 9',
  !hid(RI('15k')).includes(RI('15k')) && !hid(RI('15k'), [RI('15k')]).includes(RI('15k')) && hid(0).includes(RI('15k')));
// TVREQ-43: una dorada ganada dando 9 ya tiene su handicap superado: se oculta; por distancia, las doradas siguen sin ocultarse
check('filas ocultas: dorada ganada dando 9 se oculta (TVREQ-43)', hid(RI('20k'), [RI('15k')]).includes(RI('15k')) && !hid(RI('20k'), [RI('15k')]).includes(RI('20k')));
check('filas ocultas: dorada lejana sin partidas no se oculta por distancia',
  hid(0).includes(RI('1d')) && !hid(0, [RI('1d')]).includes(RI('1d')));
check('filas ocultas: motores extra solo si se ganan dando 9 (gnugo sí; pachi ganado recibiendo 9 no)',
  hid(0).includes('gnugo:10') && !hid(0).includes('pachi:sims_20000'));
ctx.__hcx = f("aiGrid([{ ai_level: 'fuego:x', handicap: -9, score: -5, deleted: 0 }, { ai_level: 'gnugo:10', handicap: -9, score: 7, deleted: 1 }])");
check('filas ocultas: motor dando 9 en rojo o con la partida borrada no se oculta; guarda: las casillas existen',
  J(f('aiHiddenRows(__hcx, 0, null)')) === J([]) && f("'fuego:x|-9' in __hcx") === true);
ctx.__hc0 = f("aiGrid([{ ai_level: 'katago:rank_15k', handicap: 0, score: -10, deleted: 0 }])");
check('filas ocultas: sin ninguna casilla en verde no se oculta nada por distancia', J(f('aiHiddenRows(__hc0, 0, null)')) === J([]));
// Motores extra: su propia fila ('motor:nivel|h'), sin tocar las de KataGo ni la diagonal para superar niveles
const GX = (lvl, h, score, extra = {}) => Object.assign(G('15k', h, score, extra), { ai_level: lvl });
ctx.__gx = ctx.__games.concat([GX('gnugo:10', 0, 12), GX('gnugo:10', 0, -4), GX('gnugo:10', -3, 20), GX('gnugo:10', 2, 9, { deleted: 1 }), GX('fuego:x', 9, -30)]);
const cellsX = f('aiGrid(__gx)');
check('rejilla extra: media por casilla del motor (igualada +12 y -4 -> 4), borradas fuera',
  cellsX['gnugo:10|0']?.n === 2 && cellsX['gnugo:10|0']?.avg === 4 && cellsX['gnugo:10|-3']?.avg === 20 && !('gnugo:10|2' in cellsX)
  && cellsX['fuego:x|9']?.avg === -30 && Object.keys(cellsX).length === 5 + 3, J(Object.keys(cellsX)));
ctx.__cellsX = cellsX;
check('rejilla extra: sin fuerzas publicadas no cambia la diagonal para superar niveles',
  J(f('aiHandicapStatus(__cellsX, 8)')) === J(f('aiHandicapStatus(__cells, 8)')));
check('rejilla extra: casilla implícita en la fila del motor (ganó dando 3 -> dando 1 superada; recibiendo 9 no)',
  f("aiCellImplied(__cellsX, 'gnugo:10', -1)") === true && f("aiCellImplied(__cellsX, 'fuego:x', 9)") === false);
check('filas extra: primero las del servidor en su orden, luego las que solo están en partidas (ordenadas); sin KataGo ni borradas',
  J(f("aiExtraLevels(__gx, ['katago:rank_15k', 'katago:max', 'pachi:x', 'gnugo:10'])")) === J(['pachi:x', 'gnugo:10', 'fuego:x'])
  && J(f("aiExtraLevels(__gx, null)")) === J(['fuego:x', 'gnugo:10'])
  && J(f("aiExtraLevels([{ ai_level: 'zz:1', deleted: 1 }], [])")) === J([])
  && J(f("aiExtraLevels(null, ['gnugo:10', 'gnugo:10'])")) === J(['gnugo:10']));
const st = f('aiHandicapStatus(__cells, 8)');   // objetivo 12k
const row = (lvl) => st.find(r => r.i === f(`aiRankIdx('katago:rank_${lvl}')`));
check('handicap requerido: 9k recibe 3, 15k da 3, 3k recibe 9 (objetivo 12k)', row('9k').hReq === 3 && row('15k').hReq === -3 && row('3k').hReq === 9);
check('diagonal: 15k superado (ganó dando 6 ≥ 3 requeridas)', row('15k').done === true);
check('diagonal: 9k NO superado (solo verde recibiendo 5 > 3; recibiendo 3 en rojo)', row('9k').done === false);
check('diagonal: 3k superado recibiendo 9', row('3k').done === true);
check('diagonal: sin el propio nivel objetivo y solo |h| ≤ 9', !st.some(r => r.i === 8) && st.every(r => Math.abs(r.hReq) <= 9) && st.length === 8 + 9, `n=${st.length}`);
check('casilla implícita: 15k dando 3 sin jugar se da por superada; 9k recibiendo 6 también; 9k recibiendo 4 no',
  f("aiCellImplied(__cells, 5, -3)") === true && f("aiCellImplied(__cells, 11, 6)") === true && f("aiCellImplied(__cells, 11, 4)") === false);
// Motores extra en la escalera, según su fuerza (objetivo 12k salvo que se diga otra cosa)
ctx.__S = { 'gnugo:10': '~7k', 'fuego:x': '~5k', 'pachi:y': '3k' };
const hs2 = (cells, t, s) => { ctx.__c2 = cells; ctx.__s2 = s; return f(`aiHandicapStatus(__c2, ${t}, __s2)`); };
const ext = (l) => l.filter(r => typeof r.i === 'string');
const grid2 = (games) => { ctx.__g2 = games; return f('aiGrid(__g2)'); };
let E = hs2(cellsX, 10, ctx.__S);   // objetivo 10k
check('motores en la escalera: con objetivo 10k piden +3, +5 y +7', J(ext(E).map(r => [r.i, r.hReq])) === J([['gnugo:10', 3], ['fuego:x', 5], ['pachi:y', 7]]), J(ext(E)));
check('motores en la escalera: superado si hay verde en su casilla o en una más difícil (GNU Go dando 3); Fuego en rojo y Pachi sin jugar, no',
  J(ext(E).map(r => r.done)) === J([true, false, false]));
check('motores en la escalera: los rivales de KataGo salen idénticos', J(E.filter(r => typeof r.i === 'number')) === J(hs2(cellsX, 10, null)));
check('motores en la escalera: por orden de fuerza y, a igual fuerza, primero KataGo', E.findIndex(r => r.i === 'gnugo:10') === E.findIndex(r => r.i === 13) + 1 && E.findIndex(r => r.i === 'fuego:x') === E.findIndex(r => r.i === 15) + 1);
check('motores en la escalera: un verde recibiendo más de lo que toca no basta', ext(hs2(grid2([GX('gnugo:10', 4, 50)]), 10, ctx.__S))[0].done === false
  && ext(hs2(grid2([GX('gnugo:10', 3, 1)]), 10, ctx.__S))[0].done === true);
E = hs2(grid2([GX('gnugo:10', 0, 2)]), 13, ctx.__S);   // objetivo 7k
check('motor de tu mismo nivel: pide la igualada en verde; el KataGo de ese nivel sigue fuera',
  J(ext(E)[0]) === J({ i: 'gnugo:10', hReq: 0, done: true }) && !E.some(r => r.i === 13)
  && ext(hs2(grid2([GX('gnugo:10', 0, -2)]), 13, ctx.__S))[0].done === false);
check('motor más débil que el objetivo: hay que ganarle dando handicap (objetivo 3k, GNU Go -4)', ext(hs2({}, 17, ctx.__S))[0].hReq === -4);
check('motor a más de 9 rangos: no se pide; a 9 justos, sí', J(ext(hs2({}, 3, ctx.__S))) === J([]) && J(ext(hs2({}, 4, ctx.__S)).map(r => r.hReq)) === J([9]));
check('motor sin fuerza, con fuerza ilegible o retirado (solo en partidas): no se pide',
  [4, 10].every(t => J(ext(hs2(cellsX, t, { 'gnugo:10': '', 'fuego:x': 'fuerte' }))) === J([])) && J(ext(hs2(cellsX, 10, { 'pachi:y': '~3k' })).map(r => r.i)) === J(['pachi:y']));
const day = (d) => `2026-11-${String(d).padStart(2, '0')}T10:00:00Z`;
const series = (lvl, scores) => scores.map((s, k) => G(lvl, 0, s, { played_at: day(k + 1) }));
ctx.__R = f('AI_CLOSE_RULES');
const lad = (games) => { ctx.__lg = games; return f('aiLadder(__lg, __R)'); };
let L = lad(series('15k', [120, 150, 101]));
check('escalera: 3/3 con media > 100 cierra en la regla 1 a las 3', L[0].closed && L[0].closed.rule === 0 && L[0].closed.at === 3 && L[0].winrate === 100, J(L));
L = lad(series('13k', [60, 120, 54, 82, 91]));
check('escalera: 5/5 con media > 15 (pero ≤ 100 a las 3) cierra en la regla 2 a las 5', L[0].closed && L[0].closed.rule === 1 && L[0].closed.at === 5, J(L));
L = lad(series('12k', [10, 20, -5, 30, -40, 5, 5, 5, 5, 5, 5]));
check('escalera: entre 6 y 11 partidas no cierra aunque vaya bien', L[0].closed === null && L[0].n === 11, J(L));
L = lad(series('12k', [10, 20, -5, 30, -40, 5, 5, 5, 5, 5, -5, -3, 4, 2, 2, 2]));
check('escalera: desde 12 cierra en cuanto llega a ≥75 % y media > 0,5 (falla 12-15, cierra a las 16)', L[0].closed && L[0].closed.rule === 2 && L[0].closed.at === 16, J(L));
L = lad(series('12k', [120, 150, 101, -50, -50, -50]));
check('escalera: un nivel cerrado no se reabre aunque bajen las cifras', L[0].closed && L[0].closed.at === 3 && L[0].winrate === 50, J(L));
L = lad([...series('10k', [5, 5]), G('10k', 2, 30), G('10k', 0, 9, { deleted: 1 })]);
check('escalera: solo igualadas no borradas', L[0].n === 2, J(L));
L = lad(series('11k', [30, 30, 30, 30]).reverse());
check('escalera: orden cronológico por played_at, no por orden de llegada', L[0].n === 4 && L[0].closed === null, J(L));

// ── AN2: análisis en el visor ──
ctx.__st = [{ x: 3, y: 15, c: 1 }, { x: 15, y: 3, c: 1 }];
ctx.__mv = [{ c: -1, x: 15, y: 15 }, { c: 1 }, { c: -1, x: 2, y: 16 }];
let P = f("anPosition(19, __st, __mv, '(;GM[1]SZ[19]KM[0.5]RU[Japanese]HA[2])')");
check('posición: handicap 2 y jugadas en GTP, pase incluido, komi y reglas del SGF', P.ok && J(P.body.handicap_stones) === '["D4","Q16"]'
  && J(P.body.moves) === '[["W","Q4"],["B","pass"],["W","C3"]]' && P.body.komi === 0.5 && P.body.rules === 'japanese', J(P));
P = f("anPosition(19, [], [], '(;KM[7.5]RU[Chinese])')");
check('posición: reglas chinas reconocidas', P.ok && P.body.rules === 'chinese' && P.body.komi === 7.5, J(P));
P = f("anPosition(19, [], [], '(;GM[1])')");
check('posición: sin KM -> 6.5 en igualada', P.ok && P.body.komi === 6.5, J(P));
P = f("anPosition(19, __st, [], '(;GM[1])')");
check('posición: sin KM y con handicap -> 0.5', P.ok && P.body.komi === 0.5, J(P));
check('posición: no soportadas (13×13, piedras blancas, una sola piedra)',
  !f("anPosition(13, [], [], '')").ok && !f("anPosition(19, [{x:3,y:3,c:-1}], [], '')").ok && !f("anPosition(19, [{x:3,y:3,c:1}], [], '')").ok);
ctx.__wl = [0, 0.5, -7, 3.5, 4];   // ventaja de blancas antes de cada jugada (y tras la última)
ctx.__mm = [['B','D4'], ['W','Q16'], ['B','Q4'], ['W','C3']];
const M = f('anMistakes(__wl, __mm, 5)');
check('errores: el de blancas (pierde 7.5) y el de negras (pierde 10.5), no los pequeños',
  M.length === 2 && M[0].i === 2 && M[0].color === 'W' && M[0].loss === 7.5 && M[1].i === 3 && M[1].color === 'B' && M[1].loss === 10.5, J(M));
ctx.__wl2 = [0, -12];
check('errores: una jugada de negras que empeora a negras', f("anMistakes([0, 8], [['B','D4']], 5)")[0].loss === 8 && f("anMistakes(__wl2, [['B','D4']], 5)").length === 0);

ctx.__cl = [0, 0.5, -7, 3.5]; ctx.__cm = [['B','D4'], ['W','Q16'], ['B','Q4']];
check('texto gráfica: jugada de blancas que pierde 7.5, ventaja desde negras',
  f("anGraphCaption(__cl, __cm, 'B', 2)") === 'Jugada 2 · blancas: −7.5 (error) · Ventaja negras: +7', f("anGraphCaption(__cl, __cm, 'B', 2)"));
check('texto gráfica: error grave de negras visto desde blancas (tú)',
  f("anGraphCaption(__cl, __cm, 'W', 3, true)") === 'Jugada 3 · negras: −10.5 (error grave) · Tu ventaja: +3.5', f("anGraphCaption(__cl, __cm, 'W', 3, true)"));
check('partida ajena con blancas delante: se nombra a blancas, en positivo',
  f("anGraphCaption([0, 12.5], [['B','D4']], 'B', 1)") === 'Jugada 1 · negras: −12.5 (error grave) · Ventaja blancas: +12.5'
  && f("anEstText(12.5, 'B', false)") === 'Estimación: ventaja blancas +12.5'
  && f("anAnalysisText({ to_play: 'B', candidates: [{ move: 'Q16', scoreLead: -12.5 }] }, null, 'B', false)").endsWith('Ventaja blancas con la mejor: +12.5'));
check('mi partida con negras: «Tu ventaja» con signo también bajo la gráfica',
  f("anGraphCaption([0, 12.5], [['B','D4']], 'B', 1, true)").endsWith('Tu ventaja: −12.5'));
check('texto gráfica: ganancia, inicio y fuera de la línea principal',
  f("anGraphCaption([0, -2], [['B','D4']], 'B', 1)") === 'Jugada 1 · negras: +2 · Ventaja negras: +2'
  && f("anGraphCaption(__cl, __cm, 'B', 0)") === 'Inicio · Ventaja negras: ±0' && f("anGraphCaption(__cl, __cm, 'B', null)") === 'Fuera de la línea principal');

// ── Ficha de la partida ──
const P1 = f(`anSgfRootProps('(;GM[1]FF[4]SZ[19]PB[Lee Sedol]BR[9p]PW[AlphaGo]KM[7.5]RE[W+R]DT[2016-03-09]EV[Google DeepMind Challenge]RO[1]C[comentario con \\\\] escapado]AB[dd][pp];B[qd];W[dc])')`);
check('ficha: propiedades del nodo raíz, sin las de las jugadas', P1.PB === 'Lee Sedol' && P1.BR === '9p' && P1.KM === '7.5' && P1.RE === 'W+R' && P1.B === undefined && P1.W === undefined, J(P1));
check('ficha: ] escapado dentro de un valor y valores múltiples', P1.C === 'comentario con ] escapado' && P1.AB === 'dd, pp', J(P1));
ctx.__p1 = P1;
const R1 = f('anGameInfoRows(__p1, 211)');
check('ficha: filas legibles en orden, solo con lo que hay', J(R1) === J([['Negras','Lee Sedol · 9p'],['Blancas','AlphaGo'],['Resultado','Blancas por abandono'],['Komi','7.5'],['Jugadas','211'],['Fecha','2016-03-09'],['Evento','Google DeepMind Challenge · 1']]), J(R1));
const RE = (re) => { ctx.__re = { RE: re }; return f('anGameInfoRows(__re, null)')[0][1]; };
check('ficha: resultados', RE('B+3.5') === 'Negras por 3.5' && RE('W+T') === 'Blancas por tiempo' && RE('0') === 'Empate' && RE('Void') === 'Void');
check('ficha: tiempo en segundos, legible; si ya es texto, tal cual', J(['7200', '5400', '1800', '30', '3661', '30 min'].map(x => f(`anTimeText(${J(x)})`))) === J(['2 h', '1 h 30 min', '30 min', '30 s', '3661 s', '30 min']));
check('ficha: SGF vacío o sin raíz', J(f("anSgfRootProps('')")) === '{}' && J(f("anGameInfoRows({}, null)")) === '[]');

// ── Texto del análisis (modelo 1) ──
ctx.__d = { to_play: 'B', candidates: [{ move: 'S6', scoreLead: 14.9 }, { move: 'F2', scoreLead: 13.4 }], played: { move: 'P1', scoreLead: 0.6, loss: 14.3 } };
check('análisis: habla de la jugada vista, alternativas como diferencia y ventaja desde negras',
  f("anAnalysisText(__d, 83, 'B', false)") === 'Jugada 83 (negras): P1 · −14.3 respecto a la mejor\nMejor: ★ S6 · 2 F2 (−1.5)\nVentaja negras con la mejor: +14.9', f("anAnalysisText(__d, 83, 'B', false)"));
check('análisis: en mi partida con blancas, la ventaja es la mía (de signo contrario)',
  f("anAnalysisText(__d, 83, 'W', true)").endsWith('Tu ventaja con la mejor: −14.9'), f("anAnalysisText(__d, 83, 'W', true)"));
ctx.__d2 = { to_play: 'W', candidates: [{ move: 'Q4', scoreLead: -2 }], played: { move: 'Q4', scoreLead: -2, loss: 0 } };
check('análisis: buena jugada y una sola candidata', f("anAnalysisText(__d2, 84, 'B', false)") === 'Jugada 84 (blancas): Q4 · buena jugada\nMejor: ★ Q4\nVentaja negras con la mejor: +2', f("anAnalysisText(__d2, 84, 'B', false)"));
ctx.__d3 = { to_play: 'B', candidates: [{ move: 'Q16', scoreLead: 6.5 }], played: null };
check('análisis: inicio sin jugadas', f("anAnalysisText(__d3, null, 'B', false)").startsWith('Inicio · juegan negras\nMejor: ★ Q16'));

// ── AN3: gráfica a medio calcular ──
ctx.__wn = [0, 0.5, -7, null, null]; ctx.__mn = [['B','D4'], ['W','Q16'], ['B','Q4'], ['W','C3']];
check('gráfica parcial: errores solo donde hay los dos valores', J(f('anMistakes(__wn, __mn, 5)')) === J([{ i: 2, color: 'W', loss: 7.5 }]), J(f('anMistakes(__wn, __mn, 5)')));
check('gráfica parcial: texto de una jugada aún sin calcular', f("anGraphCaption(__wn, __mn, 'B', 3)") === 'Jugada 3 · calculando…' && f("anGraphCaption(__wn, __mn, 'B', 2)").startsWith('Jugada 2 · blancas: −7.5'));

// ── ST1: estado del servidor ──
const ST = { ok: true, time: '2026-11-15T12:00:00Z', uptime_s: 93784, schema_version: 7, disk: { total: 40e9, free: 18e9 }, mem: { total: 3.9e9, available: 2.5e9 },
  load: [0.4, 0.3, 0.2], cpus: 2, cache: { rows: 12345, bytes: 4300000 },
  ai: { available: true, engine_running: false, move_ms_avg: 1400, worker: { enabled: true, queue: 2, current: { label: '2026-11-14 · rank_20k', done: 120, total: 251 }, done_today: 5, last_error: null } } };
ctx.__st1 = ST;
let SS = f("srvStatusSummary(__st1, 120)");
check('estado: todo bien -> verde, con las cuatro líneas', SS.level === 'ok' && SS.warn.length === 0 && SS.lines.length === 4
  && SS.lines[0][1] === 'responde en 120 ms · BD v7 · en marcha 1 d 2 h' && SS.lines[1][1] === 'disponible · dormido · jugada media 1.4 s'
  && SS.lines[2][1] === 'activado · en cola 2 · analizando 2026-11-14 · rank_20k (120/251) · hoy 5', J(SS));
check('estado: sin respuesta -> rojo', f("srvStatusSummary(null, 0)").level === 'bad');
ctx.__st2 = JSON.parse(J(ST)); ctx.__st2.disk.free = 2e9; ctx.__st2.ai.worker.last_error = { msg: 'x: fallo', at: '2026-11-15T11:00:00Z' };
SS = f("srvStatusSummary(__st2, 90)");
check('estado: poco disco y error reciente -> ámbar con avisos', SS.level === 'warn' && SS.warn.includes('Poco disco libre') && SS.warn.includes('Error reciente en el análisis automático'), J(SS.warn));
ctx.__st3 = JSON.parse(J(ST)); ctx.__st3.ai = { available: false, engine_reason: 'ai_engines.py no cargado' };
SS = f("srvStatusSummary(__st3, 90)");
check('estado: KataGo no disponible -> ámbar (el sync sigue funcionando)', SS.level === 'warn' && SS.lines[1][1].startsWith('no disponible') && SS.lines.length === 3, J(SS));
// ── BK1: copias de seguridad en el estado del servidor ──
ctx.__bk1 = JSON.parse(J(ST)); ctx.__bk1.backups = { last: '2026-11-15T03:07:10Z', count: 12 };
SS = f("srvStatusSummary(__bk1, 90)");
check('BK1: copia de hoy -> sin aviso y línea Backups', SS.level === 'ok' && SS.lines.length === 5
  && J(SS.lines[4]) === J(['Backups', 'último 2026-11-15 03:07 UTC · 12 copias']), J(SS));
ctx.__bk2 = JSON.parse(J(ST)); ctx.__bk2.backups = { last: '2026-11-12T03:07:10Z', count: 12 };
SS = f("srvStatusSummary(__bk2, 90)");
check('BK1: última copia de hace más de 2 días -> ámbar con aviso', SS.level === 'warn' && SS.warn.includes('La última copia de seguridad tiene más de 2 días'), J(SS.warn));
ctx.__bk3 = JSON.parse(J(ST)); ctx.__bk3.backups = { last: null, count: 0 };
SS = f("srvStatusSummary(__bk3, 90)");
check('BK1: sin copias -> ámbar, aviso y línea "ninguno"', SS.level === 'warn' && SS.warn.includes('No hay copias de seguridad')
  && J(SS.lines[4]) === J(['Backups', 'ninguno']), J(SS));
check('BK1: servidor anterior (sin campo backups) -> sin línea ni aviso', f("srvStatusSummary(__st1, 120)").lines.length === 4);
// ── FP6: versión del código del servidor y bajada diaria de Fox ──
const FP = (o) => { ctx.__fp = Object.assign(JSON.parse(J(ST)), o); return f("srvStatusSummary(__fp, 120)"); };
check('versión del servidor junto a la de la BD', FP({ server_version: '2026-11-15 11:26 (abc1234)' }).lines[0][1] === 'responde en 120 ms · servidor 2026-11-15 11:26 (abc1234) · BD v7 · en marcha 1 d 2 h');
check('Fox: bajada de hoy -> línea sin aviso', (r => r.level === 'ok' && J(r.lines[4]) === J(['Fox', 'última bajada 2026-11-15 04:30 UTC · 19 partidas']))(FP({ fox: { last_ok_at: '2026-11-15T04:30:12Z', last_error: null, games: 19 } })));
check('PC2: partidas mejoradas en el PC', J(FP({ pc: { done: 3, total: 40, last_at: '2026-11-15T20:40:12Z' } }).lines[4]) === J(['Análisis del PC', '3 de 40 partidas · última 2026-11-15 20:40 UTC']) && FP({ pc: { done: 0, total: 40, last_at: null } }).lines[4][1] === '0 de 40 partidas' && FP({ pc: null }).lines.length === FP({}).lines.length);
check('Fox: más de 2 días sin bajar -> aviso', FP({ fox: { last_ok_at: '2026-11-12T04:30:12Z', last_error: 'x', games: 19 } }).warn.join() === 'Las partidas de Fox no se bajan desde hace más de 2 días');
check('Fox: falló la última -> aviso con el motivo', FP({ fox: { last_ok_at: '2026-11-15T04:30:12Z', last_error: 'Fox no responde', games: 19 } }).warn.join() === 'Falló la última bajada de Fox (Fox no responde)');
check('Fox: recién puesto el UID -> sin aviso', (r => r.level === 'ok' && r.lines[4][1] === 'sin bajadas todavía · 0 partidas')(FP({ fox: { last_ok_at: null, last_error: null, games: 0 } })));
const VD = (o) => FP({ fox: null, videos: { key: true, channels: 2, ok_at: '2026-11-15T05:06:00Z', errors: [], library: 40, copies: 3, copies_bytes: 2147483648, pending: 5, copy_at: null, ...o } });
check('Vídeos: al día -> línea sin aviso', (r => r.level === 'ok' && J(r.lines[4]) === J(['Vídeos', 'última revisión 2026-11-15 05:06 UTC · 40 en la biblioteca · 3 copias (2.0 GB) · 5 por copiar']))(VD({})), J(VD({}).lines));
check('Vídeos: canal con error, sin clave y sin revisar -> aviso', VD({ errors: ['Alfa: x'] }).warn.join() === 'Vídeos: Alfa: x' && VD({ key: false }).warn.join().includes('clave') && VD({ ok_at: '2026-11-12T05:06:00Z' }).warn.join().includes('más de 2 días'));
check('Vídeos: sin canales o servidor anterior -> sin línea', VD({ channels: 0 }).lines.length === 4 && FP({ fox: null, videos: null }).lines.length === 4);
const LB = (o) => FP({ fox: null, libros: { version: 4, at: '2026-11-15T15:20:00Z', host: 'PORTATIL', books: 106, bytes: 1181116006, error: null, ...o } });
check('Libros: línea con la versión y desde dónde se subió, sin aviso', (r => r.level === 'ok' && J(r.lines[4]) === J(['Libros', '106 libros (1.1 GB) · versión 4, subida 2026-11-15 15:20 UTC desde PORTATIL']))(LB({})), J(LB({}).lines));
check('Libros: catálogo que no se puede leer -> aviso, también con la lista de tareas', LB({ error: 'x' }).warn.join().includes('Calibre') && FP({ fox: null, libros: { version: 4, at: '2026-11-15T15:20:00Z', host: 'P', books: 1, bytes: 1, error: 'x' }, tareas: [] }).warn.join().includes('Calibre') && FP({ fox: null, libros: null }).lines.length === 4);
check('Fox: sin usuario -> sin línea', FP({ fox: null }).lines.length === 4);
// ── Archivo en el servidor: pasada diaria y sincronización del PC ──
const AR = (o) => { const x = JSON.parse(J(ST)); x.archivo = o; return x; };
ctx.__ar1 = AR({ pasada: { fin: '2026-11-15T06:39:00+01:00', ok: true, fallos: [], gte: { bajadas_hoy: 12, pendientes: 7 } }, pc: { at: '2026-11-14T21:10:00+0100', kifubara_hoy: 100 } });
SS = f("srvStatusSummary(__ar1, 90)");
const arl = SS.lines.find(l => l[0] === 'Archivo');
check('Archivo: todo bien -> sin aviso y línea con pasada, GtE y PC', SS.level === 'ok' && arl && arl[1] === 'última pasada 2026-11-15 06:39 · GtE: 12 bajadas hoy, 7 pendientes · PC: hace 15 h (kifubara 100)', J(SS));
ctx.__ar1b = AR({ pasada: { fin: '2026-11-15T06:39:00+01:00', ok: true, fallos: [], gte: { bajadas_hoy: 12, pendientes: 7 }, playgo: { bajadas_hoy: 0, pendientes: 386, permitido: false } }, pc: { at: '2026-11-14T21:10:00+0100', kifubara_hoy: 100 } });
SS = f("srvStatusSummary(__ar1b, 90)");
check('Archivo: PlayGo sin permiso -> pendientes y «sin permiso aún»', SS.lines.find(l => l[0] === 'Archivo')[1].includes('PlayGo: 386 pendientes (sin permiso aún)'), J(SS.lines));
ctx.__ar1c = AR({ pasada: { fin: '2026-11-15T06:39:00+01:00', ok: true, fallos: [], gte: {}, playgo: { bajadas_hoy: 100, pendientes: 286, permitido: true } }, pc: null });
SS = f("srvStatusSummary(__ar1c, 90)");
check('Archivo: PlayGo con permiso -> bajadas hoy y pendientes', SS.lines.find(l => l[0] === 'Archivo')[1].includes('PlayGo: 100 bajadas hoy, 286 pendientes'), J(SS.lines));
ctx.__ar2 = AR({ pasada: { fin: '2026-11-15T06:39:00+01:00', ok: false, fallos: ['gte_leer'], gte: {} }, pc: { at: '2026-11-15T08:00:00+0100' } });
SS = f("srvStatusSummary(__ar2, 90)");
check('Archivo: pasada con fallo -> ámbar diciendo el paso', SS.level === 'warn' && SS.warn.includes('Falló la pasada diaria del archivo (gte_leer)'), J(SS.warn));
ctx.__ar3 = AR({ pasada: { fin: '2026-11-12T06:39:00+01:00', ok: true, fallos: [], gte: {} }, pc: null });
SS = f("srvStatusSummary(__ar3, 90)");
check('Archivo: pasada vieja y PC sin sincronizar nunca -> dos avisos', SS.warn.includes('La pasada diaria del archivo no se ejecuta desde hace más de 2 días')
  && SS.warn.includes('El PC no sincroniza el archivo desde hace más de 7 días (kifubara y copia local)'), J(SS.warn));
ctx.__ar4 = AR({ pasada: null, pc: null });
SS = f("srvStatusSummary(__ar4, 90)");
check('Archivo: aún sin pasada -> aviso y línea', SS.warn.includes('El archivo no ha hecho todavía su pasada diaria') && SS.lines.some(l => J(l) === J(['Archivo', 'sin pasada diaria todavía'])), J(SS));
check('Archivo: servidor sin archivo (campo null) -> sin línea ni aviso', f("srvStatusSummary(__st1, 120)").lines.every(l => l[0] !== 'Archivo'));

// ── TC: control de las tareas automáticas ──
const TK = (rows, o = {}) => FP({ time: '2026-11-15T12:00:00Z', fox: { last_ok_at: '2026-11-10T04:30:12Z', last_error: null, games: 19 }, backups: { last: '2026-11-15T03:07:10Z', count: 12 }, tareas: rows, ...o });
const T1 = { id: 'fox', name: 'Partidas de Fox', where: 'server', pc: null, at: '2026-11-15T04:30:00Z', state: 'ok', alert: false, summary: '2 nuevas', detail: '', running: false };
const T2 = { id: 'videos', name: 'Copia de vídeos', where: 'pc', pc: 'PC de casa', at: '2026-11-14T12:00:00Z', state: 'bad', alert: true, summary: 'YouTube pide parar un rato', detail: '3 vídeos', running: false };
check('TC: todo bien -> verde, sin avisos de las comprobaciones antiguas, y Fox y Backups pasan al detalle', (r => r.level === 'ok' && r.warn.length === 0 && r.lines.length === 4 && r.tasks[0].icon === '🟢' && r.tasks[0].detail.includes('19 partidas'))(TK([T1])), J(TK([T1])));
check('TC: una que falla -> aviso con su nombre, ordenador y motivo', (r => r.level === 'warn' && r.warn.join() === 'Copia de vídeos: YouTube pide parar un rato' && r.tasks[1].icon === '🔴' && /^PC de casa · ayer \d\d:\d\d · YouTube/.test(r.tasks[1].text) && r.tasks[1].pc && r.tasks[1].detail === '3 vídeos')(TK([T1, T2])), J(TK([T1, T2])));
check('TC: en marcha y nunca', (r => r.tasks[0].text === 'PC de casa · en marcha' && r.tasks[1].icon === '⚪' && r.tasks[1].text === 'todavía no se ha ejecutado' && r.level === 'ok')(TK([{ ...T2, running: true, state: 'ok', alert: false, summary: '' }, { ...T2, pc: null, at: null, state: 'never', alert: false, summary: 'todavía no se ha ejecutado' }])));
check('TC: los avisos generales siguen (disco)', TK([T1], { disk: { total: 40e9, free: 2e9 } }).warn.join() === 'Poco disco libre');
check('TC: servidor anterior (sin tareas) -> como antes', !FP({}).tasks && TK(null).warn.some(w => w.includes('Fox')));

// ── PA2: partida desde una casilla de la rejilla ──
ctx.__pg = [G('9k', 0, 5, { my_color: 'B', played_at: day(1) }), G('9k', 0, -3, { my_color: 'W', played_at: day(3) }),
  G('9k', 0, 9, { my_color: 'B', played_at: day(5), deleted: 1 }), G('9k', 2, 4, { my_color: 'B', played_at: day(6) }),
  G('12k', 0, 4, { my_color: 'W', played_at: day(7) })];
const cp = (i, h) => f(`aiCellGameParams(__pg, aiRankLevel(${i}), ${h})`);
const i9 = f("aiRankIdx('katago:rank_9k')"), i12 = f("aiRankIdx('katago:rank_12k')"), i5 = f("aiRankIdx('katago:rank_5k')");
check('PA2 igualada: color contrario a la última igualada no borrada contra ese nivel (W -> B)', J(cp(i9, 0)) === J({ level: 'katago:rank_9k', hc: 0, holder: 'me', color: 'B' }), J(cp(i9, 0)));
check('PA2 igualada: no mira otros niveles ni partidas con handicap (12k jugó W -> B; 5k sin partidas -> B)', cp(i12, 0).color === 'B' && cp(i5, 0).color === 'B');
ctx.__pg2 = [G('9k', 0, 5, { my_color: 'B', played_at: day(8) })];
check('PA2 igualada: última con negras -> blancas', f(`aiCellGameParams(__pg2, aiRankLevel(${i9}), 0)`).color === 'W');
check('PA2 handicap: recibo 3 (me), doy 6 (ai), ±1', J(cp(i9, 3)) === J({ level: 'katago:rank_9k', hc: 3, holder: 'me', color: 'B' })
  && cp(i9, -6).holder === 'ai' && cp(i9, -6).hc === 6 && cp(i9, 1).holder === 'me' && cp(i9, -1).holder === 'ai' && cp(i9, -1).hc === 1);
check('PA2 los parámetros dan la partida esperada con aiNewGame (doy 4 -> blancas, -4)', (() => {
  const p = cp(i9, -4); ctx.__p = p;
  const g = f("aiNewGame({ level: __p.level, handicap: __p.hc, holder: __p.holder, myColor: __p.color, rules: 'japanese' })");
  return g.my_color === 'W' && g.handicap === -4 && g.level === 'katago:rank_9k';
})());
check('PA2 sin lista de partidas: negras', f(`aiCellGameParams(null, aiRankLevel(${i9}), 0)`).color === 'B');
ctx.__pgx = ctx.__pg.concat([GX('gnugo:10', 0, 3, { my_color: 'B', played_at: day(9) })]);
check('PA2 motor extra: igualada alterna color contra ese motor; handicap igual que en KataGo',
  J(f("aiCellGameParams(__pgx, 'gnugo:10', 0)")) === J({ level: 'gnugo:10', hc: 0, holder: 'me', color: 'W' })
  && J(f("aiCellGameParams(__pgx, 'gnugo:10', -5)")) === J({ level: 'gnugo:10', hc: 5, holder: 'ai', color: 'B' })
  && f(`aiCellGameParams(__pgx, aiRankLevel(${i9}), 0)`).color === 'B');

// ── PA3: tiempo mínimo de reflexión ──
check('PA3 falta tiempo: 10 s con 3,2 s pensados -> 6800 ms', f('aiThinkLeft(10, 3200)') === 6800);
check('PA3 ya pensado o 0 = sin mínimo -> 0', f('aiThinkLeft(10, 10000)') === 0 && f('aiThinkLeft(10, 15000)') === 0 && f('aiThinkLeft(0, 0)') === 0);
check('saltos de la espera: quedan, gastados (0, nunca negativo) y sin límite', f('aiSkipsLeft(10, 3)') === 7 && f('aiSkipsLeft(2, 2)') === 0 && f('aiSkipsLeft(2, 5)') === 0
  && f('aiSkipsLeft(0, 0)') === 0 && f('aiSkipsLeft(null, 50)') === null && f('aiSkipsLeft(undefined, 1)') === null && f('aiSkipsLeft(3, undefined)') === 3);
check('ajuste del límite: 10 de fábrica, vacío = sin límite, 0 = ninguno', f('aiMaxSkipsOf(null)') === 10 && f("aiMaxSkipsOf('')") === null && f("aiMaxSkipsOf('0')") === 0 && f("aiMaxSkipsOf('4')") === 4);
check('PA3 valores raros no bloquean de más', f('aiThinkLeft(null, 0)') === 0 && f('aiThinkLeft(-5, 0)') === 0 && f('aiThinkLeft(10, undefined)') === 10000);
check('espera saltada con doble toque (jugada obvia) -> 0; sin salto, igual que antes',
  f('aiThinkLeft(10, 3200, true)') === 0 && f('aiThinkLeft(10, 3200, false)') === 6800 && f('aiThinkLeft(10, 3200, undefined)') === 6800);

// ── PA4: texto de la estimación del visor ──
check('PA4 estimación desde negras (score_white −7 -> +7)', f("anEstText(-7, 'B', false)") === 'Estimación: ventaja negras +7');
check('PA4 estimación en mi partida con blancas', f("anEstText(-2.36, 'W', true)") === 'Estimación: tu ventaja −2.4' && f("anEstText(0, 'B', false)").endsWith('±0'));

// ── PA5: tiempos pensados por jugada ──
const T = f("anMoveTimes('(;GM[1]SZ[19]HA[2]AB[dp][pd];W[pp];B[dd]TT[12.5]BL[40];W[];B[]TT[3];W[cc];B[qq]TT[75])')");
check('PA5 tiempos: índice por jugada, pases incluidos, null sin TT', J(T) === J([null, null, 12.5, null, 3, null, 75]), J(T));
check('PA5 tiempos: SGF sin tiempos o vacío', J(f("anMoveTimes('(;GM[1];B[aa];W[bb])')")) === J([null, null, null]) && J(f("anMoveTimes('')")) === J([null]));
check('PA5 texto de tiempo', f('anThinkTxt(3)') === '3 s' && f('anThinkTxt(4.25)') === '4.3 s' && f('anThinkTxt(12.5)') === '13 s' && f('anThinkTxt(95)') === '1:35' && f('anThinkTxt(null)') === '');
check('PA5 análisis con "pensaste"', f("anAnalysisText(__d, 83, 'B', false, 4)").split('\n')[0] === 'Jugada 83 (negras): P1 · −14.3 respecto a la mejor · pensaste 4 s');
check('PA5 análisis sin tiempo: igual que antes', f("anAnalysisText(__d, 83, 'B', false, null)") === f("anAnalysisText(__d, 83, 'B', false)"));

// ── PA6: texto del estado del análisis ──
const S6 = (s) => { ctx.__s6 = s; return f('anStatusText(__s6)'); };
check('PA6 hecha -> ✓', S6({ state: 'done' }).icon === '✓' && S6({ state: 'done' }).text === '✓');
check('PC2 mejorada en el PC -> ✓✓', S6({ state: 'done', pc: true }).icon === '✓✓' && S6({ state: 'running', pc: true, phase: 'errores' }).icon === '⏳');
check('PA6 en cola -> ⏳', S6({ state: 'queued' }).icon === '⏳' && S6({ state: 'queued' }).text === '⏳ en cola');
check('PA6 calculándose: fase y progreso', S6({ state: 'running', phase: 'errores', done: 12, total: 30 }).text === '⏳ errores 12/30'
  && S6({ state: 'running', phase: 'grafica', done: 120, total: 251 }).text === '⏳ gráfica 120/251' && S6({ state: 'running', phase: 'errores', done: 12, total: 30 }).icon === '⏳');
check('PA6 sin análisis, desconocido o sin respuesta -> nada', S6({ state: 'none' }).icon === '' && S6(null).text === '' && S6(undefined).icon === '' && S6({ state: 'x' }).text === '');

// Partida contra otro humano en el mismo tablero ('human:local')
check('humano: nombre, no es motor extra ni nivel de KataGo', f("aiLevelName(AI_HUMAN_LEVEL)") === 'Humano' && f("aiIsHumanLevel('human:local')")
  && !f("aiIsHumanLevel('katago:rank_15k')") && !f("aiIsExtraLevel(AI_HUMAN_LEVEL)") && f("aiRankIdx(AI_HUMAN_LEVEL)") === null);
check('humano: el nivel cabe en el formato que valida el servidor', /^[a-z0-9]+:[a-z0-9_]+$/.test(f('AI_HUMAN_LEVEL')));
ctx.__hum = [{ ai_level: 'human:local', handicap: 0, score: 5, deleted: 0, my_color: 'B', played_at: '2026-12-01', rules: 'japanese' },
  { ai_level: 'human:local', handicap: 3, score: -2, deleted: 0, my_color: 'B', played_at: '2026-12-02', rules: 'japanese' }];
check('humano: fuera de la rejilla, de las filas de motores y de la escalera',
  Object.keys(f('aiGrid(__hum)')).length === 0 && f('aiExtraLevels(__hum, [])').length === 0 && J(f("aiLadder(__hum, [])")) === J(f("aiLadder([], [])")),
  J(f('aiGrid(__hum)')));
check('anti-vacío: una partida de KataGo sí entra en la rejilla', Object.keys(f("aiGrid([{ ai_level: 'katago:rank_15k', handicap: 0, score: 5, deleted: 0 }])")).length > 0);
check('humano: resultado por color', f("aiHumanResultText('passes', 3.5)") === 'Negras ganan por 3,5' && f("aiHumanResultText('passes', -0.5)") === 'Blancas ganan por 0,5'
  && f("aiHumanResultText('passes', 0)") === 'Empate' && f("aiHumanResultText('resign_me', -0.5)") === 'Blancas ganan por abandono'
  && f("aiHumanResultText('resign_ai', 0.5)") === 'Negras ganan por abandono');
check('humano: RE del SGF desde negras (resign_me = abandonan negras)', f("aiResultString('resign_me', -0.5, 'B')") === 'W+R' && f("aiResultString('resign_ai', 0.5, 'B')") === 'B+R'
  && f("aiResultString('passes', -3.5, 'B')") === 'W+3.5');
check('humano: partida nueva con handicap la llevan negras', (() => { const g = f("aiNewGame({ level: AI_HUMAN_LEVEL, handicap: 3, holder: 'me', myColor: 'B', rules: 'japanese' })");
  return g.my_color === 'B' && g.handicap === 3 && g.hc_stones.length === 3 && f('aiToPlay')(g) === 'W'; })());

// Errores repetidos en el mismo punto (gráfica del analizador)
const RM = (ms, best) => [...ctx.anRepeatedMistakes(ms, best).entries()].map(([a, b]) => `${a}<${b}`).join(' ');
const ERR = (is) => is.map(i => ({ i, color: i % 2 ? 'B' : 'W', loss: 7 }));
check('repetidos: cadena del mismo color con el mismo punto sugerido', RM(ERR([5, 7, 9]), { 5: 'C3', 7: 'C3', 9: 'C3' }) === '7<5 9<7');
check('repetidos: si cambia el punto, el error vuelve a ser nuevo', RM(ERR([5, 7, 9]), { 5: 'C3', 7: 'D4', 9: 'D4' }) === '9<7');
check('repetidos: la jugada anterior del mismo color no fue error -> nuevo (aunque se analizara con 🔍)', RM(ERR([5, 9]), { 5: 'C3', 7: 'C3', 9: 'C3' }) === '');
check('repetidos: cada color por separado (el error del rival en medio no cuenta)', RM(ERR([5, 6, 7]), { 5: 'C3', 6: 'C3', 7: 'C3' }) === '7<5');
check('repetidos: sin sugerencia conocida -> nuevo; un pase no es un punto', RM(ERR([5, 7, 9]), { 5: 'C3', 9: 'C3' }) === ''
  && RM(ERR([5, 7]), { 5: 'pass', 7: 'pass' }) === '' && RM(ERR([5, 7]), null) === '');
check('anti-vacío: con sugerencias iguales sí marca', RM(ERR([1, 3]), { 1: 'Q16', 3: 'Q16' }) === '3<1');

// FX1: línea de Fox en las estadísticas (foxSummary sobre la respuesta de /fox/status)
const FX = (o) => f(`foxSummary(${J(o)})`);
const vid = { uid: '533114086', nick: 'vidikgo', rank: '14k', won: 16, lost: 3, games_at_rank: 0, window: 12, seq: '',
  rules: { up1: 7, up2: 10, down1: 8, down2: 10 }, need: { up1: 7, up2: 10, down1: 8, down2: 10 },
  next: { up1: '13k', up2: '12k', down1: '15k', down2: '16k' } };
let fx = FX(vid);
check('fox: sin partidas en el rango -> 12 huecos, ↑7 ↓8', fx.rank === '14k' && fx.cells.length === 12 && fx.cells.every(c => c === 'p') && fx.up === '7' && fx.down === '8', J(fx));
check('fox: tooltip con total, ventana y los cuatro cambios', fx.tip[0] === 'vidikgo · Fox 14k · 16-3 en total' && fx.tip.some(t => t.includes('13k: 7 victorias seguidas'))
  && fx.tip.some(t => t.startsWith('12k: 10 victorias seguidas (dentro de las 12')) && fx.tip.some(t => t.includes('15k: 8 derrotas')) && fx.tip.some(t => t.includes('16k: 10 derrotas')), J(fx.tip));
fx = FX(Object.assign({}, vid, { games_at_rank: 3, seq: '+-+', need: { up1: 5, up2: null, down1: 7, down2: 9 } }));
check('fox: secuencia en orden (w l w) y el resto huecos', fx.cells.slice(0, 4).join('') === 'wlwp' && fx.cells.length === 12, J(fx.cells));
check('fox: doble imposible -> "ya no es posible"', fx.tip.some(t => t.startsWith('12k: ya no es posible')), J(fx.tip));
fx = FX(Object.assign({}, vid, { games_at_rank: 7, seq: '+++++++', need: { up1: 0, up2: 3, down1: null, down2: null } }));
check('fox: subida ya conseguida -> ↑✓ y aviso de la espera de la doble', fx.up === '✓' && fx.down === '' && fx.tip.some(t => t === '13k: conseguida (Fox espera: aún puedes llegar a la doble)'), J(fx));
fx = FX(Object.assign({}, vid, { games_at_rank: 10, seq: '++++++++++', need: { up1: 0, up2: 0, down1: null, down2: null } }));
check('fox: doble conseguida -> sin aviso de espera', fx.tip.includes('13k: conseguida') && fx.tip.includes('12k: conseguida'), J(fx.tip));
fx = FX({ uid: '2518172', nick: 'P', rank: '9p', won: 1, lost: 2, games_at_rank: 20, window: null, rules: null, need: null, next: null, seq: '-+-+' });
check('fox: profesional -> sin huecos ni flechas, con sus últimas', fx.cells.join('') === 'lwlw' && fx.up === '' && fx.down === '' && fx.tip.some(t => t.includes('Últimas partidas de rango: 4')), J(fx));
fx = FX(Object.assign({}, vid, { rules: { up1: null, up2: null, down1: 13, down2: 17 }, need: { up1: null, up2: null, down1: 13, down2: 17 }, next: { up1: '1p', up2: null, down1: '8d', down2: '7d' } }));
check('fox: 9d sin subida -> sin flecha ni línea de subida', fx.up === '' && !fx.tip.some(t => t.startsWith('1p')) && fx.down === '13', J(fx));
check('fox: respuesta vacía o de error -> null', f('foxSummary(null)') === null && f(`foxSummary(${J({ error: 'x' })})`) === null);

console.log('\nRESULTADO AI:', fails.length ? `${fails.length} FALLOS: ${fails.join(' | ')}` : 'TODO OK');
process.exit(fails.length ? 1 : 0);
