// AR3b: funciones puras de js/archive.js (la página del archivo de partidas).
//     node tests/test_archive_page.js
const fs = require('fs'), path = require('path'), vm = require('vm');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const ctx = { console, JSON, Math, Number, String, Object, Array, Set, AR_NO_INIT: true };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'js', 'archive.js'), 'utf8'), ctx, { filename: 'archive.js' });
const R = (code) => vm.runInContext(code, ctx);
const S = (o) => R(`Object.assign(arEmptyState(), ${JSON.stringify(o)})`);

check('buscar un torneo por cualquiera de sus nombres', R(`arMatchTournament({ name: 'World Go Immortal', slug: 'x', names: ['Shinhan Bank Cup', '棋仙'] }, 'shinhan')`) && R(`arMatchTournament({ name: 'W', slug: 'x', names: ['棋仙'] }, '棋仙')`));

// ── estado guardado ──
check('estado roto o de otra versión → vacío', eq(R('arSanitizeState("x")'), R('arEmptyState()')) && eq(R('arSanitizeState(null)'), R('arEmptyState()')));
const dirty = R(`arSanitizeState({ t: 'meijin', e: 3, s: 7, ph: 'Preliminary B', p1: { id: 5, name: 'Iyama Yuta' }, p2: { id: 'x' }, color: 'rojo', y1: '20x', y2: '2026', sgf: 'si', extra: 1 })`);
check('estado: se queda solo lo válido', eq(dirty, { t: 'meijin', e: 3, s: 7, ph: 'Preliminary B', p1: { id: 5, name: 'Iyama Yuta' }, color: 'any', p2: null, y1: '', y2: '2026', sgf: false, tab: 'archive', fol: false, res: true, br: true, fv: null }), JSON.stringify(dirty));
check('estado: sin jugador 1 no hay jugador 2 ni color', eq(R(`arSanitizeState({ p2: { id: 2, name: 'B' }, color: 'b' })`), R('arEmptyState()')));
check('estado: fase sin sección se descarta', R(`arSanitizeState({ e: 3, ph: '' }).ph`) === null);

// ── query ──
check('query: sin nada, todo el archivo paginado', R(`arQuery(arEmptyState(), 0)`) === '/archive/games?offset=0&limit=200');
check('query: torneo', R(`arQuery(${JSON.stringify(S({ t: 'meijin' }))}, 0)`) === '/archive/games?tournament=meijin&offset=0&limit=200');
check('query: la edición manda sobre el torneo', R(`arQuery(${JSON.stringify(S({ t: 'meijin', e: 3 }))}, 0)`) === '/archive/games?edition=3&offset=0&limit=200');
check('query: sección + tabla principal (phase vacío)', R(`arQuery(${JSON.stringify(S({ t: 'meijin', e: 3, s: 7, ph: '' }))}, 0)`) === '/archive/games?section=7&phase=&offset=0&limit=200');
check('query: fase con espacio codificada', R(`arQuery(${JSON.stringify(S({ t: 'meijin', e: 3, s: 7, ph: 'Preliminary B' }))}, 200)`) === '/archive/games?section=7&phase=Preliminary%20B&offset=200&limit=200');
check('query: jugador con color', R(`arQuery(${JSON.stringify(S({ p1: { id: 5, name: 'A' }, color: 'b' }))}, 0)`) === '/archive/games?player=5&color=b&offset=0&limit=200');
check('query: enfrentamientos (el color no se manda)', R(`arQuery(${JSON.stringify(S({ p1: { id: 5, name: 'A' }, p2: { id: 9, name: 'B' }, color: 'b' }))}, 0)`) === '/archive/games?player=5&player2=9&offset=0&limit=200');
check('query: años y solo con SGF; año incompleto se ignora', R(`arQuery(${JSON.stringify(S({ y1: '2020', y2: '20', sgf: true }))}, 0)`) === '/archive/games?year_from=2020&has_sgf=1&offset=0&limit=200');
check('query: slug de torneo codificado', R(`arQuery(${JSON.stringify(S({ t: 'a&b' }))}, 0)`).startsWith('/archive/games?tournament=a%26b&'));
check('hay filtros: no con solo selección del árbol; sí con jugador, años o SGF',
  !R(`arHasFilters(${JSON.stringify(S({ t: 'meijin', e: 3 }))})`) && R(`arHasFilters(${JSON.stringify(S({ y2: '2001' }))})`) && R(`arHasFilters(${JSON.stringify(S({ sgf: true }))})`) && !R(`arHasFilters(${JSON.stringify(S({ y1: '19' }))})`));

// ── árbol ──
const tree = {
  tournaments: [
    { slug: 'samsung-cup', name: 'Samsung Cup', local: '삼성화재배', country: 'international', games: 2407, sgf: 0, editions: [] },
    { slug: 'lanke-cup', name: 'Lanke Cup', local: null, country: 'other', games: 2, sgf: 0, editions: [] },
    { slug: 'meijin', name: 'Meijin', local: '名人戦', country: 'japan', games: 6, sgf: 1, editions: [
      { id: 3, slug: '52', label: '52nd', games: 6, sgf: 1, sections: [
        { id: 6, event: '52nd Meijin Title Match', phases: null, games: 1, sgf: 0 },
        { id: 7, event: '52nd Meijin', phases: [['Preliminary B', 2], ['Preliminary C', 1]], games: 5, sgf: 1 }] }] },
    { slug: 'kbs-cup', name: 'KBS Cup', local: 'KBS바둑왕전', country: 'korea', games: 1651, sgf: 0, editions: [] },
    { slug: 'honinbo', name: 'Honinbo', local: '本因坊戦', country: 'japan', games: 6190, sgf: 0, editions: [] },
    { slug: 'raro', name: 'Raro', country: 'marte', games: 1, sgf: 0, editions: [] }],
};
ctx.TREE = tree;
const groups = R('arGroupByCountry(TREE.tournaments)').map(([c, l, ts]) => [c, l, ts.map(t => t.slug)]);
check('por país en orden fijo (Japón, Corea, internacionales, otros) y país desconocido al final',
  eq(groups, [['japan', 'Japan', ['meijin', 'honinbo']], ['korea', 'Korea', ['kbs-cup']], ['international', 'International', ['samsung-cup']], ['other', 'Other', ['lanke-cup']], ['marte', 'marte', ['raro']]]), JSON.stringify(groups));
check('filtro de torneos por nombre, nombre local o slug, sin mayúsculas',
  R(`arMatchTournament(TREE.tournaments[2], 'mei')`) && R(`arMatchTournament(TREE.tournaments[2], '名人')`) && R(`arMatchTournament(TREE.tournaments[0], 'SAMSUNG')`) && !R(`arMatchTournament(TREE.tournaments[0], 'meijin')`) && R(`arMatchTournament(TREE.tournaments[0], '  ')`));
check('nombre corto de sección', R(`arSectionShort('52nd Meijin Title Match', { label: '52nd' }, { name: 'Meijin' })`) === 'Title Match' && R(`arSectionShort('52nd Meijin', { label: '52nd' }, { name: 'Meijin' })`) === '');
const ph = R('arPhaseRows(TREE.tournaments[2].editions[0].sections[1])');
check('fases: principal primero (5 − 3 = 2) y luego las de t', eq(ph, [{ ph: '', label: 'Main', n: 2 }, { ph: 'Preliminary B', label: 'Preliminary B', n: 2 }, { ph: 'Preliminary C', label: 'Preliminary C', n: 1 }]), JSON.stringify(ph));
check('fases: sección sin t no tiene filas; principal vacía no sale',
  eq(R('arPhaseRows(TREE.tournaments[2].editions[0].sections[0])'), []) && eq(R(`arPhaseRows({ games: 2, phases: [['Final', 2]] })`).map(r => r.ph), ['Final']));
check('abreviatura de fase', R(`arAbbrevPhase('Preliminary B')`) === 'Prel. B' && R(`arAbbrevPhase('')`) === '' && R(`arAbbrevPhase('Final')`) === 'Final');
check('miga: torneo › edición › fase con su recuento', eq(R(`arCrumb(TREE, ${JSON.stringify(S({ t: 'meijin', e: 3, s: 7, ph: 'Preliminary B' }))})`), { parts: ['Meijin', '52nd', 'Preliminary B'], total: 2 }));
check('miga: sección con nombre corto (Title Match) y la principal como Main',
  eq(R(`arCrumb(TREE, ${JSON.stringify(S({ t: 'meijin', e: 3, s: 6 }))})`), { parts: ['Meijin', '52nd', 'Title Match'], total: 1 }) &&
  eq(R(`arCrumb(TREE, ${JSON.stringify(S({ t: 'meijin', e: 3, s: 7, ph: '' }))})`), { parts: ['Meijin', '52nd', 'Main'], total: 2 }));
check('miga: sin selección, vacía; selección que ya no existe, vacía', eq(R(`arCrumb(TREE, arEmptyState())`), { parts: [], total: null }) && eq(R(`arCrumb(TREE, ${JSON.stringify(S({ t: 'nada' }))})`), { parts: [], total: null }));

// ── filas ──
const g = { id: 'ab'.repeat(16), date: '2026-09-17', black: 'Hane Naoki', white: 'Kōno Rin', result: 'B+R', result_text: 'Black wins by resignation', event_name: '52nd Meijin', phase: 'Preliminary B', tournament_name: 'Meijin', edition: '52nd', has_sgf: false };
ctx.G = g;
const inEd = R(`arRowParts(G, { global: false, phaseChosen: false })`);
check('fila en una edición: fecha, negras – blancas, resultado y fase abreviada', inEd.date === '2026-09-17' && inEd.black === 'Hane Naoki' && inEd.white === 'Kōno Rin' && inEd.win === 'b' && inEd.result === 'B+R' && inEd.extra === 'Prel. B', JSON.stringify(inEd));
check('fila con la fase ya elegida: no la repite', R(`arRowParts(G, { global: false, phaseChosen: true }).extra`) === '');
check('fila en búsqueda global: añade torneo y edición', R(`arRowParts(G, { global: true, phaseChosen: false }).extra`) === 'Meijin 52nd · Prel. B');
check('tooltip: evento, fase, resultado largo, id y aviso si no está descargada', ['52nd Meijin', 'Phase: Preliminary B', 'Black wins by resignation', g.id, 'Not downloaded yet'].every(x => inEd.title.includes(x)));
check('fila con datos que faltan', eq(R(`(({ date, black, white, win, result }) => [date, black, white, win, result])(arRowParts({}, { global: true, phaseChosen: false }))`), ['—', '?', '?', null, '']));
check('recuento: "12 of 85" con filtro; "85 games" sin filtro o sin total', R('arCountText(12, 85, true)') === '12 of 85' && R('arCountText(85, 85, false)') === '85 games' && R('arCountText(1, null, true)') === '1 game');

// ficha del torneo
ctx.TREE.tournaments[2].years = '1976-2026';
ctx.TREE.tournaments[2].history = ['The Meijin is one of the big three.', '  ', 7, 'Second paragraph.'];
ctx.TREE.tournaments[2].editions[0].from = '2025-09-01'; ctx.TREE.tournaments[2].editions[0].to = '2026-10-20';
const card = R(`arTournamentCard(TREE, ${JSON.stringify(S({ t: 'meijin' }))})`);
check('ficha: nombre, nombre local, años, partidas con SGF y ediciones', eq(card, { title: 'Meijin', local: '名人戦',
  facts: ['1976-2026', '6 games · 1 with SGF', '1 edition'], edition: null, history: ['The Meijin is one of the big three.', 'Second paragraph.'], info: [] }), JSON.stringify(card));
check('ficha: con edición elegida añade su línea con fechas', R(`arTournamentCard(TREE, ${JSON.stringify(S({ t: 'meijin', e: 3, s: 7 }))}).edition`) === '52nd: 6 games · 1 with SGF · 2025-09-01 – 2026-10-20');
const bare = R(`arTournamentCard(TREE, ${JSON.stringify(S({ t: 'samsung-cup' }))})`);
check('ficha: sin historia ni años; miles con separador', eq(bare.facts, ['2,407 games · 0 with SGF', '0 editions']) && eq(bare.history, []) && bare.local === '삼성화재배', JSON.stringify(bare));
check('ficha: sin torneo (o que ya no existe) no hay ficha', R('arTournamentCard(TREE, arEmptyState())') === null && R(`arTournamentCard(TREE, ${JSON.stringify(S({ t: 'nada' }))})`) === null);
const CI = `{ tournaments: [{ slug: 'x', name: 'X', games: 1, sgf: 0, info: [['Time', '1 h'], ['Prizes', '10']], editions: [{ id: 5, label: '1st', games: 1, sgf: 0, info: [['Prizes', '20'], ['Venue', 'Seoul']] }] }] }`;
check('ficha: datos del torneo; con edición elegida, los suyos pisan los generales', eq(R(`arTournamentCard(${CI}, ${JSON.stringify(S({ t: 'x' }))}).info`), [['Time', '1 h'], ['Prizes', '10']])
  && eq(R(`arTournamentCard(${CI}, ${JSON.stringify(S({ t: 'x', e: 5 }))}).info`), [['Time', '1 h'], ['Prizes', '20'], ['Venue', 'Seoul']]));
check('ficha: nombre local igual al nombre no se repite', R(`arTournamentCard({ tournaments: [{ slug: 'x', name: 'X', local: 'X', games: 1, sgf: 0, editions: [] }] }, ${JSON.stringify(S({ t: 'x' }))}).local`) === '');

// ── cuadro ──
const BG = (id, b, w, win, date) => ({ id, date, black_id: b, black: 'P' + b, white_id: w, white: 'P' + w, winner_id: win, result: win === b ? 'B+R' : 'W+R', has_sgf: true });
const PH = [{ id: 'r8', name: 'QF', slots: 4, games: 4, wins: 1 }, { id: 'r4', name: 'SF', slots: 2, games: 2, wins: 1 }, { id: 'final', name: 'Final', slots: 1, games: 1, wins: 2 }];
const BB = (qf, sf, f) => [['QF', qf], ['SF', sf], ['Final', f]].map(([section, gs]) => ({ section, rounds: [['', gs]] }));
const QF = [BG('a', 1, 2, 1, '2026-01-01'), BG('b', 3, 4, 4, '2026-01-01'), BG('c', 5, 6, 6, '2026-01-02'), BG('d', 7, 8, 7, '2026-01-02')];
const br = (qf, sf, f) => R(`arBracket(${JSON.stringify(PH)}, ${JSON.stringify(BB(qf, sf, f))})`);
const ids = (rs) => rs.map(r => r.slots.map(t => t && t.games.map(g => g.id).join('')));
const full = br(QF, [BG('e', 7, 1, 7, '2026-01-03'), BG('f', 6, 4, 4, '2026-01-03')], [BG('g', 4, 7, 4, '2026-02-01'), BG('i', 4, 7, 7, '2026-02-03'), BG('h', 7, 4, 7, '2026-02-02')]);
check('cuadro: cada ronda ordenada por la siguiente, aunque se sortee; la final junta sus partidas por fecha', eq(ids(full), [['c', 'b', 'd', 'a'], ['f', 'e'], ['ghi']]), JSON.stringify(ids(full)));
check('cuadro: final al mejor de tres: marcador y ganador', full[2].slots[0].na === 1 && full[2].slots[0].nb === 2 && full[2].slots[0].winner === 7);
const half = br(QF, [BG('e', 7, 1, 7, '2026-01-03')], []);
check('cuadro a medias: huecos donde falta, y el resto detrás', eq(ids(half), [['d', 'a', 'b', 'c'], ['e', null], [null]]), JSON.stringify(ids(half)));
const gap = br([QF[0], QF[2]], [BG('e', 7, 1, 7, '2026-01-03')], []);
check('cuadro: si falta la partida de uno de los dos, la del otro se queda en su sitio', eq(ids(gap)[0], ['c', 'a', null, null]) && R(`arBracketFrom(${JSON.stringify(gap)}, 1, 0, { id: 7 })`) === null, JSON.stringify(ids(gap)));
check('cuadro: una final 1–0 no tiene ganador todavía', br(QF, [], [BG('g', 4, 7, 4, '2026-02-01')])[2].slots[0].winner === null);
check('cuadro: más partidas de las que caben → no hay cuadro (se queda la lista)', br(QF, [BG('e', 1, 4, 1, 'x'), BG('f', 6, 7, 6, 'x'), BG('z', 2, 3, 2, 'x')], []) === null);
ctx.FB = full;
check('cuadro: de dónde viene y contra quién va', R(`arBracketFrom(FB, 1, 0, FB[1].slots[0].a).games[0].id`) === 'c' && R(`arBracketNext(FB, 0, 2).name`) === 'P1' && R(`arBracketNext(FB, 2, 0)`) === null);
check('cuadro sin resultados: no desvela quién pasó', R(`arBracketName(FB, 0, 0, FB[0].slots[0].a, false)`) === 'P5' && R(`arBracketName(FB, 1, 0, FB[1].slots[0].a, false)`) === 'P5 / P6'
  && R(`arBracketName(FB, 2, 0, FB[2].slots[0].a, false)`) === 'Hidden' && R(`arBracketName(FB, 2, 0, FB[2].slots[0].a, true)`) === 'P4');
ctx.HB = half;
check('cuadro: fechas de la ronda, jugadas o anunciadas', R(`arBracketWhen(HB, 0, [])`) === R(`arShortDate('2026-01-01') + ' – ' + arShortDate('2026-01-02')`)
  && R(`arBracketWhen(HB, 2, [{ date: '2026-02-01', until: null, name: 'Copa semifinals' }, { date: '2026-02-05', until: null, name: 'Copa final' }])`) === R(`arShortDate('2026-02-05')`));

// entradas directas y campeón que espera
const PT = [{ id: 'r8', name: 'QF', slots: 4, games: 2, wins: 1 }, { id: 'r4', name: 'SF', slots: 2, games: 2, wins: 1 }, { id: 'final', name: 'Final', slots: 1, games: 1, wins: 1 }, { id: 'titulo', name: 'T', slots: 1, games: 1, wins: 3 }];
const bt = (qf, sf, f, t, closed) => R(`arBracket(${JSON.stringify(PT)}, ${JSON.stringify([...BB(qf, sf, f), { section: 'T', rounds: [['', t]] }])}, ${!!closed})`);
const SF2 = [BG('e', 1, 10, 1, '2026-01-03'), BG('f', 11, 6, 6, '2026-01-03')], T2 = [BG('t1', 99, 6, 6, '2026-03-01'), BG('t2', 6, 99, 6, '2026-03-02')];
ctx.TB = bt([QF[0], QF[2]], SF2, [BG('g', 1, 6, 6, '2026-02-01')], T2, true);
check('cuadro con entradas directas: hueco en la ronda anterior, y el aspirante llega recto al título', eq(ids(ctx.TB), [['a', null, null, 'c'], ['e', 'f'], ['g'], ['t1t2']]), JSON.stringify(ids(ctx.TB)));
const dir = (k, j, w) => R(`arBracketDirect(TB, ${k}, ${j}, TB[${k}].slots[${j}].${w})`);
check('cuadro: quién entra directo', eq([dir(1, 0, 'a'), dir(1, 0, 'b'), dir(1, 1, 'a'), dir(2, 0, 'a'), dir(3, 0, 'a'), dir(3, 0, 'b')], ['', 'seeded', 'seeded', '', 'titleholder', '']));
check('cuadro sin resultados: los directos sí se nombran', R(`arBracketName(TB, 1, 0, TB[1].slots[0].b, false)`) === 'P10' && R(`arBracketName(TB, 3, 0, TB[3].slots[0].b, false)`) === 'Hidden');
check('cuadro: siguiente rival hacia el título, y jugadores de cada ronda', R(`arBracketNext(TB, 2, 0).name`) === 'P99' && eq(R(`TB.map(arBracketSize)`), [6, 4, 2, 2]));
check('cuadro: edición terminada, gana quien más tenga; en juego, aún no', ctx.TB[3].slots[0].winner === 6 && bt([QF[0]], [], [], T2, false).pop().slots[0].winner === null && bt([], [], [], T2, true) === null);
check('cuadro: serie incompleta en una edición terminada: ganó el de la última', bt([QF[0]], SF2, [], [BG('x1', 6, 1, 6, '2026-03-01'), BG('x2', 6, 1, 6, '2026-03-02'), BG('x3', 1, 6, 1, '2026-03-09')], true).pop().slots[0].winner === 1);
const inc = [BG('x1', 6, 1, 6, '2026-03-01'), BG('x2', 6, 1, 1, '2026-03-02')];
const conCamp = (id) => R(`arBracket(${JSON.stringify(PT)}, ${JSON.stringify([...BB([QF[0]], SF2, []), { section: 'T', rounds: [['', inc]] }])}, true, ${id})`).pop().slots[0].winner;
check('cuadro: título a medias: manda el campeón que se sabe por otro lado; si no es ninguno de los dos, el de la última', conCamp(6) === 6 && conCamp(77) === 1 && conCamp('undefined') === 1);
check('cuadro: sin decisión del aspirante, del título a las semifinales', eq(ids(bt([], [BG('e', 1, 10, 1, '2026-01-03'), BG('f', 11, 6, 6, '2026-01-03')], [], [BG('t', 6, 1, 6, '2026-03-01')], true)), [['f', 'e'], ['t']]));
check('cuadro: una edición que empezó con menos jugadores, sin la primera columna', eq(ids(bt([], SF2, [BG('g', 1, 6, 6, '2026-02-01')], T2, true)), [['e', 'f'], ['g'], ['t1t2']]));
check('cuadro en juego: lo que falta por jugar de cada ronda', eq(bt([QF[0]], [], [], []).map(r => r.pending), [1, 2, 1, 1]) && eq(ctx.TB.map(r => r.pending), [0, 0, 0, 0]));
ctx.PB = bt([QF[0]], [], [], []);
check('cuadro: fechas anunciadas del aspirante y del título', R(`arBracketWhen(PB, 3, [{ date: '2026-02-05', name: 'X title match 1' }, { date: '2026-02-07', name: 'X title match 2' }])`) === R(`arShortDate('2026-02-05') + ' – ' + arShortDate('2026-02-07')`)
  && R(`arBracketWhen(PB, 2, [{ date: '2026-02-05', name: 'X challenger decision match' }])`) === R(`arShortDate('2026-02-05')`));

// ── SGF con nombres en coreano o chino ──
const KO = '(;GM[1]SZ[19]PB[스웨]PW[신민준]BR[9단]WR[九段]EV[2026 신한은행배 32강]GN[2026 신한은행배]RE[W+0.5];B[pd]C[PB\\[스웨\\]])';
check('SGF: nombres, rangos y evento legibles; jugadas, resultado y comentarios igual', R(`arReadableSgf(${JSON.stringify(KO)}, { black: 'Shi Yue', white: 'Shin Minjun' }, 'World Go Immortal 2 · Round of 32')`)
  === '(;GM[1]SZ[19]PB[Shi Yue]PW[Shin Minjun]BR[9p]WR[9p]EV[World Go Immortal 2 · Round of 32]GN[]RE[W+0.5];B[pd]C[PB\\[스웨\\]])',
  R(`arReadableSgf(${JSON.stringify(KO)}, { black: 'Shi Yue', white: 'Shin Minjun' }, 'World Go Immortal 2 · Round of 32')`));
const LA = '(;PB[Iyama [x\\] Yuta]PW[]BR[9d]EV[51st Kisei \\\\ t];B[pd])';
check('SGF: lo que está en letras latinas, vacío o sin dato nuestro no se toca', R(`arReadableSgf(${JSON.stringify(LA)}, { black: 'Otro', white: 'Otro' }, 'x')`) === LA
  && R(`arReadableSgf('(;PB[스웨])', {}, '')`) === '(;PB[스웨])', R(`arReadableSgf(${JSON.stringify(LA)}, { black: 'Otro', white: 'Otro' }, 'x')`));

const AS = (sgf, b, w) => R(`arReadableSgf(${JSON.stringify(sgf)}, { black: ${JSON.stringify(b)}, white: ${JSON.stringify(w)} }, '')`);
check('SGF: el mismo nombre en letras latinas, escrito como en el archivo', AS('(;PB[Park Soyul]PW[Kim Eun-chi])', 'Park Soyul', 'Kim Eunji') === '(;PB[Park Soyul]PW[Kim Eunji])'
  && AS('(;PB[Pyeon Sang-il]PW[Sin Min-chun])', 'Byun Sangil', 'Shin Minjun') === '(;PB[Byun Sangil]PW[Shin Minjun])' && AS('(;PB[Pak Chi-hyeon]PW[An Seong-chun])', 'Park Jihyun', 'An Sungjun') === '(;PB[Park Jihyun]PW[An Sungjun])');
check('SGF: si es de otra partida o tiene los colores al revés, se ven sus nombres', ['(;PB[Byun Sangil]PW[Shin Minjun])', '(;PB[Kim Seungjin]PW[Kang Yootaek])'].every(x => AS(x, 'Kang Yootaek', 'Kim Seungjin') === x));
check('SGF: tiempo en coreano, chino o japonés', eq(['30분+매수30초', '각 2시간 60초 5회', '각자 1시간, 40초 3회', '2小时,1分钟5次', '3時間', '1h + 30s', '이상한 것'].map(x => R(`arTimeText(${JSON.stringify(x)})`)),
  ['30 min + 30 s per move', '2 h 60 s × 5', '1 h + 40 s × 3', '2 h + 1 min × 5', '3 h', '1h + 30s', '이상한 것']), JSON.stringify(['30분+매수30초', '각 2시간 60초 5회', '각자 1시간, 40초 3회', '2小时,1分钟5次', '3時間'].map(x => R(`arTimeText(${JSON.stringify(x)})`))));

// ── seguimiento ──
check('estado: pestaña, solo seguidos y vista abierta se guardan', eq(R(`(() => { const s = arSanitizeState({ tab: 'follow', fol: true, fv: { k: 'edition', id: 7 } }); return [s.tab, s.fol, s.fv]; })()`), ['follow', true, { k: 'edition', id: 7 }]));
check('estado: vista rota → null; pestaña desconocida → archive', R(`arSanitizeState({ tab: 'x', fv: { k: 'edition', id: 'a' } }).fv`) === null && R(`arSanitizeState({ tab: 'x' }).tab`) === 'archive'
      && eq(R(`arSanitizeView({ k: 'champions', t: 'meijin', x: 1 })`), { k: 'champions', t: 'meijin' }) && eq(R(`arSanitizeView({ k: 'audit' })`), { k: 'audit' }));
check('campeón: terminado', R(`arChampText({ id: 1, name: 'Ichiriki', score: '4–1', source: 'titulo', open: false })`) === 'Ichiriki · 4–1 title match');
check('campeón: en juego con líder', R(`arChampText({ open: true, leader: { name: 'Shibano' }, score: '2–1' })`) === 'Leader: Shibano 2–1');
check('campeón: relevo terminado, el país; liga por equipos sin campeón, la de GtE', R(`arChampText({ id: 'Korea', name: 'Korea', score: '1 left', source: 'relevo', open: false }, true, 'Team Korea')`) === 'Korea · 1 left'
  && R(`arChampText(null, true, 'Team Wonik')`) === 'Team league · Team Wonik');
check('campeón: serie empatada sin campeón', R(`arChampText({ open: false, score: '2–2', source: 'titulo' })`) === 'No champion yet (2–2)');
check('campeón: por equipos', R(`arChampText(null, true, 'Team Wonik')`) === 'Team league · Team Wonik' && R(`arChampText(null, false)`) === '');
const fr = R(`arFollowRow({ name: 'Tengen', team: false, current: { label: '53rd', sgf: 3, games: 40, open: true, last: '2026-12-08' },
  also: { label: '52nd', score: '2–2', leader: null }, champion: { name: 'Ichiriki', edition: '51st' } })`);
check('panel: fila con la en curso, la del título en juego y el campeón vigente', fr.sub === '53rd · 3/40 SGF · 52nd: title 2–2' && fr.champ === '🏆 Ichiriki (51st)' && fr.live === true, JSON.stringify(fr));
check('panel: liga por equipos', R(`arFollowRow({ name: 'KBL', team: true, team_champion: 'Team Wonik', current: null }).champ`) === 'Team league · Team Wonik');
const G = (b, w, win) => ({ black_id: b, black: 'P' + b, white_id: w, white: 'P' + w, winner_id: win });
const ct = R(`arCrossTable(${JSON.stringify([G(1, 2, 1), G(3, 1, 1), G(2, 3, 2), G(2, 3, null)])})`);
check('liga: orden por victorias', eq(ct.players.map(p => [p.id, p.w, p.l]), [[1, 2, 0], [2, 1, 1], [3, 0, 2]]), JSON.stringify(ct.players));
check('liga: celdas desde cada lado (y sin resultado)', ct.cells['1,2'][0].mark === 'win' && ct.cells['2,1'][0].mark === 'loss' && ct.cells['2,3'].map(c => c.mark).join() === 'win,none');
check('serie: marcador', eq(R(`arSeries(${JSON.stringify([G(1, 2, 1), G(2, 1, 1), G(1, 2, 2)])})`).map(x => [x.id, x.n]), [[1, 2], [2, 1]]));
check('nombre corto', R(`arShortName('Shibano Toramaru', 10)`) === 'Shibano T…' && R(`arShortName('Iyama', 10)`) === 'Iyama');

// ── agenda ──
check('fecha corta', R(`arShortDate('2027-01-13')`) === 'Jan 13' && R(`arShortDate('')`) === '');
const J = JSON.stringify;
const nr = R(`arNowRows([
  { name: 'Meijin', team: false, current: { id: 3, label: '53rd', open: true, sgf: 1, games: 9, last: '2026-12-10', phase: { text: 'Preliminary', rank: 4 } },
    also: { id: 2, label: '52nd', sgf: 4, games: 4, score: '2–1', leader: { name: 'Shibano' }, phase: { text: 'Title match', rank: 0 } },
    next: { date: '2026-12-20', name: 'Meijin title match 4', edition_id: 2 } },
  { name: 'LG Cup', team: false, current: { id: 7, label: '31st', open: true, sgf: 2, games: 3, last: '2026-11-20', phase: { text: 'Semifinals', rank: 1 } } },
  { name: 'KBL', team: true, current: { id: 9, label: '2026', open: true, sgf: 50, games: 60, last: '2026-12-14', phase: { text: 'League', rank: 2 }, score: '' },
    next: { date: '2026-12-17', name: 'Baduk League round 12' } },
  { name: 'Kisei', team: false, current: { id: 11, label: '50th', open: false, sgf: 9, games: 9, last: '2026-03-01' } }
], false)`);
check('Now: solo lo que está en juego, título primero, luego semis, liga, previa', nr.map(x => x.name + ' ' + x.edition).join(' | ') === 'Meijin 52nd | LG Cup 31st | KBL 2026 | Meijin 53rd', J(nr));
check('Now: el título con marcador y líder, y su próxima partida', nr[0].state === 'Title match · 2–1 Shibano' && nr[0].next === 'Dec 20 · Meijin title match 4', J(nr[0]));
check('Now: la próxima de otra edición no se le pone a la previa', nr[3].next === '' && nr[2].next === 'Dec 17 · Baduk League round 12', J(nr));
check('Now: liga por equipos sin marcador', nr[2].state === 'League', nr[2].state);
const nh = R(`arNowRows([{ name: 'Meijin', team: false, current: null, also: { id: 2, label: '52nd', sgf: 4, games: 4, score: '2–1', leader: { name: 'Shibano' }, phase: { text: 'Title match', rank: 0 } } }], true)`);
check('Now: con resultados ocultos, sin marcador ni líder', nh[0].state === 'Title match', nh[0].state);
check('Now: etiqueta de edición', R(`[arEdLabel('52nd'), arEdLabel('31'), arEdLabel('2026-2027'), arEdLabel(12), arEdLabel('2'), arEdLabel(null)].join('|')`) === '52nd|31st|2026-2027|12th|2nd|', R(`[arEdLabel('31'), arEdLabel(12)].join('|')`));
check('New: vista guardable', R(`JSON.stringify(arSanitizeView({ k: 'new' }))`) === '{"k":"new"}');
const nd = R(`arNewDays([{ id: 'a', sgf_since: '2026-12-16T05:40:00' }, { id: 'b', sgf_since: '2026-12-16T05:39:00' }, { id: 'c', sgf_since: '2026-12-15T21:10:00' }])`);
check('New: agrupadas por el día en que llegó el SGF', nd.map(x => x.day + ':' + x.games.map(g => g.id).join('')).join(' ') === '2026-12-16:ab 2026-12-15:c', J(nd));
check('Now: vista guardable', R(`JSON.stringify(arSanitizeView({ k: 'now' }))`) === '{"k":"now"}');
const ad = R(`arAgendaDays([{date:'2026-12-14',name:'a'},{date:'2026-12-15',name:'b'},{date:'2026-12-15',name:'c'},{date:'2027-01-13',name:'d'}], '2026-12-15')`);
check('agenda: por días, pasado/hoy/futuro', eq(ad.map(x => [x.date, x.when, x.events.length]), [['2026-12-14', 'past', 1], ['2026-12-15', 'today', 2], ['2027-01-13', 'future', 1]]));
check('panel: próxima partida', R(`arFollowRow({ name: 'Kisei', current: null, next: { date: '2027-01-13', until: '2027-01-14', name: 'Kisei title match 1' } }).next`) === '▸ Jan 13–Jan 14 · Kisei title match 1'
      && R(`arFollowRow({ name: 'X', current: null }).next`) === '');
check('estado: la vista de agenda se guarda', eq(R(`arSanitizeView({ k: 'agenda' })`), { k: 'agenda' }));

// ── sin spoilers y ganador destacado ──
check('resultados: se ven por defecto y con estado antiguo; ocultos se recuerda', R('arEmptyState().res') === true && R('arSanitizeState({ t: "meijin" }).res') === true && R('arSanitizeState({ res: false }).res') === false);
check('lado ganador por el texto del resultado', eq(R(`['B+R', 'W+0.5', 'b+', 'Draw', 'Void', '', null].map(r => arWinSide({ result: r }))`), ['b', 'w', 'b', null, null, null, null]));
const RG = { id: 'x', date: '2026-01-02', black: 'A', white: 'B', result: 'W+R', result_text: 'White wins by resignation', has_sgf: 1 };
const shown = R(`arRowParts(${JSON.stringify(RG)}, {})`), hid = R(`arRowParts(${JSON.stringify(RG)}, { hide: true })`);
check('fila con resultado: ganador, texto y tooltip', shown.win === 'w' && shown.result === 'W+R' && shown.title.includes('White wins'));
check('fila sin spoilers: ni ganador, ni texto, ni tooltip', hid.win === null && hid.result === '' && !/wins|W\+R/.test(JSON.stringify(hid)) && hid.black === 'A' && hid.white === 'B', JSON.stringify(hid));
const fh = R(`arFollowRow({ name: 'Tengen', team: false, current: { label: '53rd', sgf: 3, games: 40, open: true, last: '2026-12-08', score: '2–1', leader: { name: 'Shibano' } },
  also: { label: '52nd', score: '2–2', leader: { name: 'Iyama' } }, champion: { name: 'Ichiriki', edition: '51st' } }, true)`);
check('panel sin spoilers: ni marcador, ni líder, ni campeón', fh.sub === '53rd · 3/40 SGF · 52nd: title match' && fh.champ === '', JSON.stringify(fh));
const ch = R(`arCrossTable(${JSON.stringify([G(3, 1, 3), G(2, 3, 3), G(1, 2, 2)])}, true)`);
check('liga sin spoilers: orden alfabético y sin marcas', eq(ch.players.map(p => p.id), [1, 2, 3]) && Object.values(ch.cells).flat().every(c => c.mark === 'none'));
check('(no vacío) con resultados esa liga la encabeza el 3', R(`arCrossTable(${JSON.stringify([G(3, 1, 3), G(2, 3, 3), G(1, 2, 2)])})`).players[0].id === 3);

const tt = (...ids) => R(`(rs => rs.map((r, i) => arBracketTabText(r, i, rs)))(${JSON.stringify(ids.map(id => ({ id, slots: [1, 2], name: id, games: 2, played: 2 })))})`).join();
check('pestañas del cuadro: con aspirante, sin aspirante y sin título aparte', tt('r4', 'final', 'titulo') === '4,Chall.,Title' && tt('r4', 'titulo') === '4,Final' && tt('r4', 'final') === '4,Final', tt('r4', 'titulo'));

console.log(`\n${N - FAILS}/${N} PASS`);
process.exit(FAILS ? 1 : 0);
