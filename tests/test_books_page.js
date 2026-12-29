// BB9–BB10: funciones puras de js/books.js.  node tests/test_books_page.js   (el recorrido en Chrome: test_books_browser.py)
const fs = require('fs'), path = require('path'), vm = require('vm');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra !== undefined ? '  ' + JSON.stringify(extra) : '')); if (!cond) FAILS++; }
const J = JSON.stringify, eq = (a, b) => J(a) === J(b);
const ROOT = path.join(__dirname, '..'), ctx = { console, BK_NO_INIT: true }; ctx.globalThis = ctx; vm.createContext(ctx);
for (const f of ['page_ui.js', 'books.js']) vm.runInContext(fs.readFileSync(path.join(ROOT, 'js', f), 'utf8'), ctx, { filename: f });
const R = (c) => vm.runInContext(c, ctx);

check('estado roto: vacío; válido: se queda, sin la búsqueda', eq(R('bkSanitizeState("x")'), R('bkEmptyState()')) && eq(R('bkSanitizeState({ sort: "z", read: 1, level: 3, two: 7, width: 1 })'), R('bkEmptyState()'))
  && eq(R('bkSanitizeState({ sort: "title", read: "0", level: "L", tag: "T", q: "x", two: 2, width: true })'), R('Object.assign(bkEmptyState(), { sort: "title", read: "0", level: "L", tag: "T", two: 2, width: true })')));
check('niveles', eq(R('["2-Elementary Books", "1-Second Books", "0-First", "5-History and Culture", null].map(bkLevel)'), ['Elementary', 'Second', 'First', 'History and Culture', 'No level']));
check('estrellas', eq(R('[0, 3, 4.5, 5].map(bkStars)'), ['', '★★★', '★★★★½', '★★★★★']));
const B = (id, o) => ({ id, title: id, sort: id, authors: ['Ana'], asort: 'Ana', series: null, si: null, tags: [], rating: 0, level: null, lang: 'eng', added: '2026-12-01', read: false, page: null, pages: null, page_at: null, v: 'v1', page_v: null, ...o });
ctx.L = [B('Zen', { level: '2-Elementary Books', rating: 3 }), B('Álbum', { level: '2-Elementary Books', rating: 5, tags: ['Joseki'] }), B('Kage', { level: '0-First', authors: ['Toshiro'], page: 5, pages: 50, page_at: '2026-12-02T00:00:00Z' }),
  B('Vol 10', { series: 'S', si: 10 }), B('Vol 2', { series: 'S', si: 2 }), B('Go', { level: '4-Advanced Books', page: 9, pages: 90, page_at: '2026-12-09T00:00:00Z' }), B('Leído', { level: '0-First', read: true, page: 30, pages: 30 }), B('Empezado', { level: '0-First', page: 1, pages: 9 })];
const Q = (o) => R(`bkSections(L, Object.assign(bkEmptyState(), ${J(o)}))`).map(r => r.sec !== undefined ? '#' + r.sec : r.b.id);
check('por niveles: a medias arriba (lo último leído primero); lo leído y lo que solo se abrió, abajo', eq(Q({}), ['#Continue', 'Go', 'Kage', '#First', 'Empezado', 'Leído', '#Elementary', 'Álbum', 'Zen', '#No level', 'Vol 2', 'Vol 10']), Q({}));
check('por título, sin separar por nivel y con números en orden', eq(Q({ sort: 'title' }), ['#Continue', 'Go', 'Kage', '#The rest', 'Álbum', 'Empezado', 'Leído', 'Vol 2', 'Vol 10', 'Zen']), Q({ sort: 'title' }));
check('una serie, en su orden', eq(Q({ series: 'S', sort: 'rating' }), ['Vol 2', 'Vol 10']), Q({ series: 'S' }));
check('filtros', eq(Q({ read: '1' }), ['#First', 'Leído']) && !Q({ read: '0' }).includes('Leído') && eq(Q({ tag: 'Joseki' }), ['#Elementary', 'Álbum']) && eq(Q({ lang: 'spa' }), []));
check('búsqueda: sin acentos, por palabras y también por autor', eq(Q({ q: 'album' }), ['#Elementary', 'Álbum']) && eq(Q({ q: ' toshiro  KAGE ' }), ['#Continue', 'Kage']) && eq(Q({ q: 'kage zen' }), []));
check('cuántos hay de cada', eq(R('bkCount(L, b => b.level)'), [['0-First', 3], ['2-Elementary Books', 2], ['4-Advanced Books', 1]]) && eq(R('bkCount(L, b => b.tags)'), [['Joseki', 1]]));
const S = (two, n) => { const out = []; for (let p = 1, q; ; p = q) { out.push(R(`bkSpread(${p}, ${n}, ${two})`).join('-')); q = R(`bkTurn(${p}, ${n}, ${two}, 1)`); if (R(`bkSpread(${p}, ${n}, ${two})`).includes(q)) return out.join(' '); } };
check('páginas a la vez: 1, portada sola y de dos en dos', S(0, 4) === '1 2 3 4' && S(1, 6) === '1 2-3 4-5 6' && S(1, 5) === '1 2-3 4-5' && S(2, 5) === '1-2 3-4 5' && S(2, 1) === '1' && S(1, 1) === '1', [S(1, 6), S(2, 5)]);
check('hacia atrás, por los mismos sitios', eq(R('[[4, 0], [4, 1], [2, 1], [1, 1], [5, 2], [3, 2]].map(([p, t]) => bkTurn(p, 6, t, -1))'), [3, 2, 1, 1, 3, 1]));
check('escala: la hoja entera o al ancho', R('bkFit([{ w: 100, h: 200 }], 300, 400, false)') === 2 && R('bkFit([{ w: 100, h: 200 }], 300, 400, true)') === 3 && R('bkFit([{ w: 100, h: 200 }, { w: 100, h: 150 }], 300, 400, false)') === 1.5);
check('móvil tumbado: siempre al ancho', R('bkWide(800, 360, false)') && !R('bkWide(360, 800, false)') && !R('bkWide(1400, 900, false)') && R('bkWide(1400, 900, true)'));
check('una página ampliada no se come la memoria', R('bkRatio(400, 600, 3)') === 3 && Math.abs(R('bkRatio(4000, 6000, 3)') ** 2 * 24e6 - 12e6) < 1);
check('aviso si el PDF ya no es el mismo', eq(R(`[${J(B('a', { page: 5, page_v: 'v0' }))}, ${J(B('a', { page: 5, page_v: 'v1' }))}, ${J(B('a', { page_v: 'v0' }))}].map(bkChanged)`), [true, false, false]));
// service worker y PDF.js
const sw = fs.readFileSync(path.join(ROOT, 'sw.js'), 'utf8');
check('service worker: página en caché, API excluida y portadas conservadas', ['books.html', 'js/books.js', 'js/page_ui.js'].every(f => sw.includes(`'/tsumevault/${f}'`)) && sw.includes("startsWith('/books/')") && /KEEP_CACHES = \[[^\]]*tsumevault-books-data/.test(sw));
check('PDF.js completo en el repositorio', ['pdf.min.mjs', 'pdf.worker.min.mjs', 'wasm/openjpeg.wasm', 'wasm/jbig2.wasm', 'cmaps/UniGB-UTF16-H.bcmap', 'standard_fonts/LiberationSans-Bold.ttf', 'LICENSE'].every(f => fs.existsSync(path.join(ROOT, 'js/pdfjs', f))));
console.log(`\nRESULTADO LIBROS (página): ${N - FAILS}/${N} PASS`);
process.exit(FAILS ? 1 : 0);
