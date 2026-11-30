// Collections ↔ lecciones: glifo de clips studied (○ ◐ ●) y enlace del capítulo de
// awesome_lessons a lessons.html filtrado por su curso; lessons.html lee ?type=&col= sin
// sobrescribir los filtros guardados. Ejecuta el código real de ambas páginas.
//
//     node tests/test_lesson_link.js
const vm = require('vm');
const fs = require('fs'), path = require('path');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

function mainScript(html) { return [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0]; }
function fnSource(text, name) {
  let a = text.indexOf('function ' + name + '(');
  if (a < 0) throw new Error('no existe ' + name);
  if (text.slice(a - 6, a) === 'async ') a -= 6;
  let i = text.indexOf(') {', a) + 2, depth = 0;
  for (; i < text.length; i++) { if (text[i] === '{') depth++; else if (text[i] === '}' && --depth === 0) break; }
  return text.slice(a, i + 1);
}
const tv = mainScript(pageSource());
const ls = mainScript(fs.readFileSync(path.join(__dirname, '..', 'lessons.html'), 'utf8'));

// ---------- tsumevault.html ----------
const ctx = { Map, Set, Number, encodeURIComponent };
vm.createContext(ctx);
vm.runInContext('var llCourses = null, llStudied = null;\n' +
  ['llBuildCourses', 'llInfo', 'llGlyph', 'llUrl', 'llPaint'].map(n => fnSource(tv, n)).join('\n') +
  '\nthis.setState = (c, s) => { llCourses = c; llStudied = s; };', ctx);

// Curso cuyo nombre de capítulo está saneado (sin "?" ni "..") respecto al del curso
const ROWS = [
  { lessonId: 1, typeName: 'Awesome Baduk', collectionName: 'Is This Invasion? - Attach..', problemCollection: 'Lessons 5 - Group A', problemChapter: 'Is This Invasion - Attach' },
  { lessonId: 2, typeName: 'Awesome Baduk', collectionName: 'Is This Invasion? - Attach..', problemCollection: 'Lessons 5 - Group A', problemChapter: 'Is This Invasion - Attach' },
  { lessonId: 3, typeName: 'Awesome Baduk', collectionName: 'Hane VS Nobi', problemCollection: 'Lessons 2 - Group D', problemChapter: 'Hane VS Nobi' },
  { lessonId: 4, typeName: 'Guo Juan', collectionName: 'Otra', lessonName: 'sin capítulo' },
  null,
];
const courses = ctx.llBuildCourses(ROWS);
check('emparejado por problemChapter (2 cursos, ignora clips sin capítulo)', courses.size === 2, String(courses.size));

ctx.setState(courses, null);
check('sin studied cargado: sin info', ctx.llInfo('Lessons 2 - Group D', 'Hane VS Nobi') === null);
ctx.setState(courses, new Set([1]));
const inv = ctx.llInfo('Lessons 5 - Group A', 'Is This Invasion - Attach');
check('info: curso real y recuento', inv && inv.course === 'Is This Invasion? - Attach..' && inv.total === 2 && inv.done === 1, JSON.stringify(inv));
check('capítulo de otra colección con mismo nombre: sin info', ctx.llInfo('Lessons 3 - Group C', 'Hane VS Nobi') === null);
check('glifo ninguno ○', ctx.llGlyph(ctx.llInfo('Lessons 2 - Group D', 'Hane VS Nobi')) === '○');
check('glifo alguno ◐', ctx.llGlyph(inv) === '◐');
ctx.setState(courses, new Set([1, 2]));
check('glifo todos ●', ctx.llGlyph(ctx.llInfo('Lessons 5 - Group A', 'Is This Invasion - Attach')) === '●');
check('glifo sin info vacío', ctx.llGlyph(null) === '');
const url = ctx.llUrl(inv);
check('URL con tipo y curso codificados', url === 'lessons?type=Awesome%20Baduk&col=Is%20This%20Invasion%3F%20-%20Attach..', url);

// llPaint sobre filas mínimas
function fakeItem(col, chap) {
  const g = { textContent: '', title: '' };
  const a = { attrs: {}, title: '', set href(v) { this.attrs.href = v; }, get href() { return this.attrs.href; }, removeAttribute(k) { delete this.attrs[k]; } };
  return { dataset: col === undefined ? {} : { llCol: col, llChap: chap }, g, a,
    querySelector: s => s === '.ll-glyph' ? g : s === '.ll-title' ? a : null };
}
const items = [fakeItem('Lessons 2 - Group D', 'Hane VS Nobi'), fakeItem('Lessons 9', 'Nada'), fakeItem(undefined)];
ctx.setState(courses, new Set([3]));
ctx.llPaint({ querySelectorAll: () => items });
check('paint: glifo y tooltip', items[0].g.textContent === '●' && items[0].g.title === '1/1 clips studied', JSON.stringify(items[0].g));
check('paint: enlace en otra pestaña', items[0].a.href === 'lessons?type=Awesome%20Baduk&col=Hane%20VS%20Nobi' && items[0].a.target === '_blank');
check('paint: capítulo sin curso queda sin enlace ni glifo', items[1].g.textContent === '' && items[1].a.href === undefined);
check('paint: capítulos de otras fuentes no se tocan', items[2].g.textContent === '');
ctx.setState(null, null);   // sin conexión: se quita lo pintado
ctx.llPaint({ querySelectorAll: () => items });
check('paint sin datos: sin glifo ni enlace', items[0].g.textContent === '' && items[0].a.href === undefined);

check('renderChapterList marca solo awesome_lessons y llama a llPaint', /isLL = col\.source === LL_SOURCE/.test(tv) && /llLoad\(false\)\.then\(\(\) => llPaint\(chapDiv\)\)/.test(tv));

// ---------- lessons.html ----------
const lctx = { URLSearchParams, saved: null, localStorage: { setItem: (k, v) => { lctx.saved = v; } },
  document: { getElementById: () => ({ value: 'X' }) }, JSON };
vm.createContext(lctx);
vm.runInContext(fnSource(ls, 'urlFilters') + '\n' + "const LS_FILTERS_KEY='k';\nvar URL_FILTERS = null;\n" + fnSource(ls, 'saveFilters') +
  '\nthis.setUF = v => { URL_FILTERS = v; };', lctx);
const uf = lctx.urlFilters('?type=Awesome%20Baduk&col=Is%20This%20Invasion%3F%20-%20Attach..');
check('URL: tipo y curso decodificados, resto vacío', uf && uf.type === 'Awesome Baduk' && uf.col === 'Is This Invasion? - Attach..' && uf.studied === '' && uf.name === '' && uf.diff === '', JSON.stringify(uf));
check('URL sin col: modo normal', lctx.urlFilters('') === null && lctx.urlFilters('?type=x') === null);
lctx.saveFilters();
check('modo normal: guarda filtros (test no vacío)', lctx.saved !== null);
lctx.saved = null; lctx.setUF(uf); lctx.saveFilters();
check('modo enlace: no sobrescribe filtros guardados', lctx.saved === null);
check('loadData usa los filtros de la URL', /const saved = URL_FILTERS \|\| loadSavedFilters\(\);/.test(ls));

console.log(`\n${N - FAILS}/${N} OK`);
process.exit(FAILS ? 1 : 0);
