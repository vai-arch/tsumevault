// Lección desde Review (📖 N en awesome_lessons y guo_juan): candidatas, orden, siguiente clip, límite
// diario y botón. Ejecuta el código REAL de tsumevault.html contra un sql.js real.
//     node tests/test_review_lesson.js
'use strict';
const vm = require('vm');
const initSqlJs = require('sql.js');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }
const src = [...pageSource().matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];
function fnSource(name) {
  const a = src.indexOf('function ' + name + '('); if (a < 0) throw new Error('no existe ' + name);
  let i = src.indexOf(') {', a) + 2, depth = 0;
  for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
  return src.slice(a, i + 1);
}
const line = (re) => src.match(re)[0].trim().replace(/^const /, 'var ');
(async () => {
  const SQL = await initSqlJs();
  const opened = [];
  const ctx = { console, db: new SQL.Database(), window: { open: (...a) => opened.push(a) } };
  vm.createContext(ctx);
  vm.runInContext([line(/const CH_HAS_VISIBLE = .*/), line(/const LL_SOURCE = .*/), line(/const LL_LESSON_SOURCE = .*/), line(/const LL_SGF_RE = .*/),
    'var llCourses = null, llGroups = null, llStudied = null, llRecent = {}, llTypes = null, llOrder = null;',
    ...['dbExec', 'dbQuery', 'dbQueryOne', 'createSchema', 'localDateStr', 'diffLabel', 'llBuildCourses', 'llBuildGroups', 'llBuildOrder', 'llLessonIds',
      'localLessonCandidates', 'llSourceStudiedToday', 'rvLessonButton', 'launchLesson'].map(fnSource)].join('\n'), ctx);
  ctx.createSchema();
  const run = (c) => vm.runInContext(c, ctx);
  let pid = 0;
  const chap = (id, source, set, name, diff, path, { mostrar = 1, hidden = 0 } = {}) => {
    ctx.dbExec('INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name,diff_avg) VALUES (?,?,?,?,?,?,?)', [id, source, set, id, mostrar, name, diff]);
    ctx.dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES (?,?,?,?,1,?,?)", [source, 'p' + (++pid), set, id, path || 'x', hidden]);
  };
  ctx.dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('awesome_lessons',1,'D','d'),('guo_juan',2,'G','g')", []);
  const A = (id, course, clip) => ({ lessonId: id, typeName: 'Awesome Baduk', collectionName: course + '?', lessonName: clip, problemCollection: 'D', problemChapter: course });
  const GJ = (id, name, suf) => ({ lessonId: id, typeName: 'Guo Juan', collectionName: 'Curso', lessonName: name, lessonSuffix: suf });
  const rows = [A(12, 'facil nueva', 'Clip 10'), A(11, 'facil nueva', 'Clip 2'), A(21, 'facil empezada', 'Clip 01'), A(22, 'facil empezada', 'Clip 02'), A(31, 'dificil empezada', 'Clip 01'),
    A(32, 'dificil empezada', 'Clip 02'), A(41, 'terminada', 'Clip 01'), A(51, 'no visible', 'Clip 01'), A(61, 'todo oculto', 'Clip 01'), A(71, 'sin nivel', 'Clip 01'), A(72, 'sin nivel', 'Clip 02'),
    GJ(101, 'Ojos', 'b'), GJ(102, 'Ojos', 'a'), GJ(103, 'Escaleras', 'a'), null];
  ctx.ROWS = rows;
  chap(1, 'awesome_lessons', 1, 'facil nueva', 400); chap(2, 'awesome_lessons', 1, 'facil empezada', 420); chap(3, 'awesome_lessons', 1, 'dificil empezada', 900);
  chap(4, 'awesome_lessons', 1, 'terminada', 100); chap(5, 'awesome_lessons', 1, 'no visible', 100, null, { mostrar: 0 }); chap(6, 'awesome_lessons', 1, 'todo oculto', 100, null, { hidden: 1 });
  chap(7, 'awesome_lessons', 1, 'sin nivel', null); chap(8, 'awesome_lessons', 1, 'sin leccion', 100);
  chap(20, 'guo_juan', 2, 'Ojos (1/2)', 700, 'guo_juan/problems_std/101/a.sgf'); chap(21, 'guo_juan', 2, 'Ojos (2/2)', 500, 'guo_juan/problems_std/102/a.sgf');
  chap(22, 'guo_juan', 2, 'Escaleras', 600, 'guo_juan/problems_std/103/a.sgf');
  check('sin catálogo ni progreso (sin conexión): nada que proponer ni botón', ctx.localLessonCandidates('awesome_lessons').length === 0 && ctx.rvLessonButton([], run("llSourceStudiedToday('awesome_lessons')")) === null);
  run('llCourses = llBuildCourses(ROWS); llGroups = llBuildGroups(ROWS); llOrder = llBuildOrder(ROWS); llTypes = new Map(ROWS.filter(Boolean).map(r => [r.lessonId, r.typeName])); llStudied = new Set([21, 31, 41, 71]);');
  const L = ctx.localLessonCandidates('awesome_lessons'), names = L.map(c => c.course);
  check('orden: menor nivel; en el nivel, empezadas antes; sin nivel al final', names.join('|') === 'facil empezada?|facil nueva?|dificil empezada?|sin nivel?', names.join('|'));
  check('fuera: terminadas, capítulo no visible, todo oculto y capítulo sin lección', L.length === 4);
  check('abre el primer clip sin Done', L[0].next === 22 && L[0].done === 1 && L[0].total === 2);
  check('clips en orden natural (Clip 2 antes que Clip 10)', L[1].next === 11, String(L[1].next));
  const G = ctx.localLessonCandidates('guo_juan');
  check('guo_juan: los trozos son una sola lección, con el nivel más bajo', G.length === 2 && G[0].name === 'Ojos' && G[0].diff_avg === 500 && G[0].total === 2, JSON.stringify(G));
  check('guo_juan: a igual nombre, orden del catálogo', G[0].next === 101);
  const b = ctx.rvLessonButton(L, false);
  check('botón activo: cuenta, desglose y siguiente', b.text === '📖 4' && b.cand === L[0] && b.title === `4 lecciones por estudiar (3 empezadas · 1 sin empezar)\nSiguiente: facil empezada? · ${ctx.diffLabel(420)} · 1/2`, b.title);
  const off = ctx.rvLessonButton(L, true);
  check('botón tras estudiar hoy: inactivo, con la cuenta', off.text === '📖 4' && off.cand === null && off.title.startsWith('Lección de hoy hecha · 4 lecciones'));
  check('terminada la última hoy: 📖 inactivo', ctx.rvLessonButton([], true).text === '📖');
  ctx.launchLesson(L[0]);
  check('lanza el player en ese clip, en otra pestaña', opened.length === 1 && opened[0][0] === 'player?id=22' && opened[0][1] === '_blank');
  const today = (s) => run(`llSourceStudiedToday('${s}')`), at = (h) => new Date(Date.now() - h * 3600e3).toISOString();
  ctx.R = { 21: at(0) }; run('llRecent = R');
  check('Done hoy en awesome_lessons apaga solo esa fuente', today('awesome_lessons') === true && today('guo_juan') === false);
  ctx.R = { 101: at(0) }; run('llRecent = R');
  check('Done hoy en guo_juan apaga solo esa fuente', today('awesome_lessons') === false && today('guo_juan') === true);
  ctx.R = { 21: at(24), 101: at(24), 9999: at(0) }; run('llRecent = R');
  check('Done de ayer o de un clip desconocido no apaga nada', !today('awesome_lessons') && !today('guo_juan'));
  run('llRecent = {}');
  check('servidor sin studied_recent: no se apaga', !today('awesome_lessons'));
  console.log(`\n${N - FAILS}/${N} PASS`);
  process.exit(FAILS ? 1 : 0);
})();
