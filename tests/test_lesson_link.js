// Collections ↔ lecciones: glifo de studied (○ ◐ ●) y enlace del capítulo a lessons.html
// filtrado por su curso (awesome_lessons) o por su grupo de Guo Juan (guo_juan, LP2);
// lessons.html lee ?type=&col=&name= sin sobrescribir los filtros guardados y su botón Show
// (LP1/LP2) agrupa los trozos de guo_juan. Ejecuta el código real de ambas páginas.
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
const sgfRe = tv.match(/const LL_SGF_RE = (.*);/)[1];
vm.runInContext('var llCourses = null, llGroups = null, llStudied = null;\nconst LL_SGF_RE = ' + sgfRe + ';\n' +
  ['llBuildCourses', 'llBuildGroups', 'llLessonIds', 'llInfo', 'llGroupInfo', 'llGlyph', 'llUrl', 'llPaint'].map(n => fnSource(tv, n)).join('\n') +
  '\nthis.setState = (c, s, g) => { llCourses = c; llStudied = s; llGroups = g || null; };', ctx);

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

check('renderChapterList marca awesome_lessons y guo_juan y llama a llPaint',
  /const LL_SOURCES = new Set\(\[LL_SOURCE, LL_LESSON_SOURCE\]\);/.test(tv) && /const LL_LESSON_SOURCE = 'guo_juan';/.test(tv) &&
  /isLL = LL_SOURCES\.has\(col\.source\)/.test(tv) && /if \(LL_SOURCES\.has\(col\.source\)\) \{ llPaint\(chapDiv\); llLoad\(false\)\.then\(\(\) => llPaint\(chapDiv\)\)/.test(tv));

// ---------- guo_juan (LP2): grupo de Guo Juan por lessonId ----------
const GROWS = [
  { lessonId: 1410, typeName: 'Basic course', collectionName: 'Most basic', lessonName: 'Capturing stones 1st step', lessonSuffix: 'Lesson 01' },
  { lessonId: 1411, typeName: 'Basic course', collectionName: 'Most basic', lessonName: 'Capturing stones 1st step', lessonSuffix: 'Lesson 02' },
  { lessonId: 2034, typeName: 'Basic course', collectionName: 'Most basic', lessonName: 'Capturing stones 1st step', lessonSuffix: 'Lesson 03' },
  { lessonId: 1870, typeName: 'Basic course', collectionName: 'Most basic', lessonName: 'Opening 2nd step ', lessonSuffix: 'Sides second' },
  { lessonId: 1869, typeName: 'Basic course', collectionName: 'Most basic', lessonName: 'Opening 2nd step', lessonSuffix: 'Corners first' },
  { lessonId: 900000, typeName: 'Awesome Baduk', collectionName: 'Punishment', lessonName: 'Clip 01', problemCollection: 'Lessons 3 - Group C', problemChapter: 'Punishment' },
  null,
];
const groups = ctx.llBuildGroups(GROWS);
check('grupos: indexa por lessonId y omite clips de awesome', groups.size === 5 && !groups.has(900000), String(groups.size));
check('grupos: lecciones del mismo grupo comparten objeto', groups.get(1410) === groups.get(2034) && groups.get(1410).ids.length === 3);
check('grupos: nombres que solo difieren en un espacio final son grupos distintos', groups.get(1870) !== groups.get(1869));
const lids = ctx.llLessonIds(['guo_juan/problems_std/1415/1415_03.sgf', 'guo_juan/problems_std/1410/6C-01.sgf', 'guo_juan/problems_std/1415/1415-04.sgf', 'raro.sgf', null]);
check('lessonIds desde la carpeta del SGF, sin repetir, en orden', JSON.stringify(lids) === '[1415,1410]', JSON.stringify(lids));
ctx.setState(null, new Set([1410]), groups);
const gi = ctx.llGroupInfo([1411]);
check('info de grupo: recuento del grupo entero', gi && gi.total === 3 && gi.done === 1 && gi.name === 'Capturing stones 1st step' && gi.unit === 'lessons', JSON.stringify(gi));
check('info de grupo: la primera lección conocida decide', JSON.stringify(ctx.llGroupInfo([99999, 2034])) === JSON.stringify(gi));
check('info de grupo: lecciones desconocidas -> null', ctx.llGroupInfo([99999]) === null && ctx.llGroupInfo([]) === null);
const gurl = ctx.llUrl(gi);
check('URL de grupo con name', gurl === 'lessons?type=Basic%20course&col=Most%20basic&name=Capturing%20stones%201st%20step', gurl);
function fakeGuo(lessons) {
  const it = fakeItem(undefined);
  it.dataset = { llLessons: lessons };
  return it;
}
const gitems = [fakeGuo('1410,1411'), fakeGuo('2034'), fakeGuo(''), fakeGuo('99999')];
ctx.setState(null, new Set([1410, 1411]), groups);
ctx.llPaint({ querySelectorAll: () => gitems });
check('paint guo: trozos del mismo grupo, mismo glifo y tooltip',
  gitems[0].g.textContent === '◐' && gitems[1].g.textContent === '◐' && gitems[1].g.title === '2/3 lessons studied', JSON.stringify(gitems[1].g));
check('paint guo: enlace al grupo en otra pestaña', gitems[1].a.href === gurl && gitems[1].a.target === '_blank');
check('paint guo: capítulo sin lecciones conocidas queda limpio', gitems[2].g.textContent === '' && gitems[2].a.href === undefined && gitems[3].a.href === undefined);
ctx.setState(null, new Set([1410, 1411, 2034]), groups);
ctx.llPaint({ querySelectorAll: () => gitems });
check('paint guo: grupo completo ●', gitems[0].g.textContent === '●' && gitems[0].g.title === '3/3 lessons studied');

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
const ufn = lctx.urlFilters('?type=Basic%20course&col=Most%20basic&name=Opening%202nd%20step%20');
check('URL: name decodificado (con su espacio final)', ufn && ufn.name === 'Opening 2nd step ' && ufn.col === 'Most basic', JSON.stringify(ufn));

// ---------- lessons.html: Show LP1/LP2 ----------
const sctx = { Map, Set, Number, Object };
vm.createContext(sctx);
vm.runInContext('var chapterShow = null, lessonChapters = null, chapterMostrar = new Map(), showGroups = new Map();\n' +
  ['groupKey', 'showKey', 'buildShowGroups', 'showState', 'showGlyph', 'showClass'].map(n => fnSource(ls, n)).join('\n') +
  '\nthis.set = (cs, lc, cm) => { chapterShow = cs; lessonChapters = lc; chapterMostrar = cm; showGroups = buildShowGroups(this.rows); };', sctx);
sctx.rows = GROWS.filter(Boolean);
sctx.set(new Map([['Lessons 3 - Group C\u0000Punishment', 1]]),
  new Map([[1410, [601]], [1411, [601]], [2034, [602]], [1869, [603]]]),
  new Map([[601, 1], [602, 0], [603, 1]]));
const R = id => sctx.rows.find(r => r.lessonId === id);
check('show: clip de awesome sigue por nombre (LP1)', sctx.showState(R(900000)) === 1);
check('show: grupo con trozos mezclados -> 0.5 y ◐', sctx.showState(R(1410)) === 0.5 && sctx.showGlyph(0.5) === '◐' && sctx.showClass(0.5) === 'half');
check('show: todas las filas del grupo comparten estado', sctx.showState(R(2034)) === 0.5 && sctx.showKey(R(1410)) === sctx.showKey(R(2034)));
check('show: grupo entero visible -> 1', sctx.showState(R(1869)) === 1);
check('show: lección sin capítulos -> sin botón', sctx.showState(R(1870)) === null && sctx.showKey(R(1870)) === null);
sctx.set(null, new Map([[1410, [601]], [1411, [601]], [2034, [602]]]), new Map([[601, 0], [602, 0]]));
check('show: grupo entero oculto -> 0', sctx.showState(R(1411)) === 0 && sctx.showGlyph(0) === '○');
check('show: sin LP1 cargado, awesome sin botón', sctx.showState(R(900000)) === null);
const grp = [...sctx.showGroups.values()].find(g => g.name === 'Capturing stones 1st step');
check('show: el grupo reúne lecciones y trozos sin repetir', grp && grp.ids.length === 3 && JSON.stringify(grp.chapters) === '[601,602]', JSON.stringify(grp));
sctx.set(null, null, new Map());
check('show: sin LP2 cargado, Guo Juan sin botón', sctx.showState(R(1410)) === null);
check('toggleShow manda lesson_ids del grupo a LP2', /lesson_ids:g\.ids, mostrar:nuevo/.test(ls) && /trozos/.test(ls));

console.log(`\n${N - FAILS}/${N} OK`);
process.exit(FAILS ? 1 : 0);
