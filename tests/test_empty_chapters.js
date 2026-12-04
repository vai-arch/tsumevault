// TVREQ-76: un capítulo con todos sus problemas ocultos no aparece en Collections ni en la
// lista de capítulos de Free, y una colección sin ningún problema visible tampoco aparece.
// Ejecuta las consultas REALES de tsumevault.html contra un sql.js real.
//
//     node tests/test_empty_chapters.js
'use strict';
const vm = require('vm');
const initSqlJs = require('sql.js');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

const html = pageSource();
const src = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];
function fnSource(name) {
  let a = src.indexOf('function ' + name + '(');
  if (a < 0) return null;
  let i = src.indexOf(') {', a) + 2, depth = 0;
  for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
  return src.slice(a, i + 1);
}
const FN = ['dbExec', 'dbQuery', 'dbQueryOne', 'createSchema', 'localGetCollections', 'localGetChapters'];
for (const f of FN) check(`función ${f} encontrada`, !!fnSource(f));
const CONSTS = (src.match(/^\s*const CH_HAS_VISIBLE = .*$/m) || [''])[0].replace(/^\s*const /, 'var ');
check('constante CH_HAS_VISIBLE encontrada', CONSTS.includes('EXISTS'));

(async () => {
  const SQL = await initSqlJs();
  const ctx = { console, db: new SQL.Database() };
  vm.createContext(ctx);
  vm.runInContext(CONSTS + '\n' + FN.map(fnSource).join('\n'), ctx);
  ctx.createSchema();
  const run = (c) => vm.runInContext(c, ctx);
  run(`
    dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('th',1,'Con vacío','a'),('th',2,'Toda oculta','b'),('th',3,'Normal','c'),('gj',1,'Otra source','d')", []);
    dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (1,'th',1,1,1,'Lleno'),(2,'th',1,2,1,'Vacío'),(3,'th',1,3,1,'Medio'),(4,'th',2,1,1,'Oculto'),(5,'th',3,1,1,'Uno'),(6,'gj',1,1,1,'Gj')", []);
    dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES " +
      "('th','a1',1,1,1,'x',0),('th','a2',1,1,2,'x',0)," +   // capítulo 1: todo visible
      "('th','b1',1,2,1,'x',1),('th','b2',1,2,2,'x',1)," +   // capítulo 2: todo oculto
      "('th','c1',1,3,1,'x',0),('th','c2',1,3,2,'x',1)," +   // capítulo 3: uno de dos oculto
      "('th','d1',2,4,1,'x',1)," +                           // colección 2: todo oculto
      "('th','e1',3,5,1,'x',0),('gj','g1',1,6,1,'x',0)", []);
  `);

  // anti-vacío: el capítulo 2 y la colección 2 existen y tienen problemas, solo que todos ocultos
  check('anti-vacío: el capítulo 2 tiene problemas y todos ocultos', ctx.dbQueryOne('SELECT COUNT(*) AS n, SUM(hidden) AS h FROM problems WHERE chapter_id=2', []).h === 2);
  check('anti-vacío: la colección 2 tiene problemas y todos ocultos', ctx.dbQueryOne("SELECT COUNT(*) AS n, SUM(hidden) AS h FROM problems WHERE source='th' AND set_id=2", []).h === 1);

  const cols = ctx.localGetCollections('th');
  check('Collections: la colección con todo oculto no aparece', !cols.some(c => c.set_id === 2), JSON.stringify(cols.map(c => c.set_id)));
  check('Collections: las demás colecciones de la source sí aparecen', cols.map(c => c.set_id).join() === '1,3', JSON.stringify(cols.map(c => c.set_id)));
  check('Collections: el recuento de problemas es el de los visibles', cols.find(c => c.set_id === 1).visible_problems === 3);
  check('Collections: otra source no se mezcla', ctx.localGetCollections('gj').map(c => c.set_id).join() === '1');

  const ch = ctx.localGetChapters('th', 1);
  check('capítulos: el capítulo con todo oculto no aparece', !ch.some(c => c.id === 2), JSON.stringify(ch.map(c => c.id)));
  check('capítulos: el lleno y el medio oculto sí aparecen', ch.map(c => c.id).sort().join() === '1,3', JSON.stringify(ch.map(c => c.id)));
  check('capítulos: recuento de visibles (2 y 1)', ch.find(c => c.id === 1).visible_problems === 2 && ch.find(c => c.id === 3).visible_problems === 1);
  check('capítulos: colección toda oculta → lista vacía', ctx.localGetChapters('th', 2).length === 0);

  const has = ctx.dbQuery(`SELECT id FROM chapters WHERE ${ctx.CH_HAS_VISIBLE} ORDER BY id`, []).map(r => r.id).join();
  check('CH_HAS_VISIBLE: solo capítulos con algún problema visible', has === '1,3,5,6', has);

  // al desocultar un problema el capítulo vuelve (la regla no es permanente)
  ctx.dbExec("UPDATE problems SET hidden=0 WHERE problem_id='b1'", []);
  check('al tener otra vez un problema visible el capítulo vuelve', ctx.localGetChapters('th', 1).some(c => c.id === 2));

  console.log(`\n${N - FAILS}/${N} PASS`);
  process.exit(FAILS ? 1 : 0);
})();
