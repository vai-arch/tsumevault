#!/usr/bin/env node
/* RC1: el ▶ de Review lleva cuántos capítulos quedan por trabajar en la fuente
 * (▶ N). Valida el código REAL (extraído vía extract_review_run.py) contra un
 * sql.js real: la lista de candidatos, su desglose y los cuatro estados del botón.
 * Uso: python3 extract_review_run.py && node test_review_run_count.js */
'use strict';
const fs = require('fs');
const vm = require('node:vm');
const initSqlJs = require('sql.js');
const BUNDLE = fs.readFileSync(require('path').join(__dirname, 'review_run_bundle.js'), 'utf8');
let FAILS = 0, N = 0, FINISHED = false;
process.on('exit', () => { if (!FINISHED) { console.log('FAIL el test no llegó al final'); process.exitCode = 1; } });
function check(name, cond, extra = '') { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : `  ${extra}`)); if (!cond) FAILS++; }

(async () => {
  const SQL = await initSqlJs();
  const ctx = { console, db: null };
  vm.createContext(ctx);
  vm.runInContext(BUNDLE, ctx, { filename: 'review_run_bundle.js' });
  ctx.db = new SQL.Database();
  ctx.createSchema();
  const run = (c) => vm.runInContext(c, ctx);
  check('funciones extraídas', typeof ctx.localRunCandidates === 'function' && typeof ctx.rvRunButton === 'function');
  check('ya no existe localNextRunCandidate (sin uso)', typeof ctx.localNextRunCandidate === 'undefined');

  let runSeq = 0;
  function addRun(source, chapter_id, ok, total, { pending = 0 } = {}) {
    const id = ++runSeq;
    run(`dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,closed_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
      [${id}, '${source}', 1, ${chapter_id}, 'chapter', 'closed', ${total + pending}, ${total}, '2026-01-01T09:00:00Z', '2026-01-01T10:00:00Z'])`);
    for (let i = 0; i < total + pending; i++) {
      const res = i < ok ? "'correct'" : i < total ? "'wrong'" : 'null';
      run(`dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (?,?,?,?,${res})", [${id}, '${source}', 'x${id}_${i}', ${i}])`);
    }
  }
  function addChapter(id, source, name, diff_avg, { mostrar = 1, hidden = 0 } = {}) {
    run(`dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name,diff_avg) VALUES (?,?,?,?,?,?,?)", [${id}, '${source}', 1, ${id}, ${mostrar}, '${name}', ${diff_avg}])`);
    run(`dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES (?,?,?,?,1,'a',?)", ['${source}', 'p${id}', 1, ${id}, ${hidden}])`);
  }
  run(`dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('go_problems',1,'Col','c'),('many_faces',1,'MF','m')", [])`);

  // go_problems: dos niveles; mezcla de todos los casos
  addChapter(1, 'go_problems', 'sin intentar 15k', 1500);
  addChapter(2, 'go_problems', 'flojo 15k', 1520);            addRun('go_problems', 2, 5, 10);
  addChapter(3, 'go_problems', 'verde 15k', 1510);            addRun('go_problems', 3, 19, 20);
  addChapter(4, 'go_problems', 'oculto mostrar=0', 1400, { mostrar: 0 });
  addChapter(5, 'go_problems', 'todo oculto', 1400, { hidden: 1 });
  addChapter(6, 'go_problems', 'abandonado 10k', 1000);       addRun('go_problems', 6, 3, 3, { pending: 7 });
  addChapter(7, 'go_problems', 'sin intentar 10k', 1020);
  addChapter(8, 'go_problems', 'justo en el umbral', 1000);   addRun('go_problems', 8, 9, 10);   // 90% = verde
  // many_faces: todo verde
  addChapter(20, 'many_faces', 'mf verde', 1000);             addRun('many_faces', 20, 10, 10);

  const L = ctx.localRunCandidates('go_problems');
  const names = L.map(c => c.chapter_name);
  check('cuenta solo los «Needs work»: mostrar=1, con visibles y por debajo del umbral', L.length === 4, names.join(' | '));
  check('no cuenta mostrar=0, ni todo oculto, ni verdes (incl. justo en el umbral)', !names.some(n => /oculto|verde|umbral/.test(n)));
  check('un Run abandonado cuenta como flojo', names.includes('abandonado 10k'));
  check('orden: menor nivel primero y, en el nivel, sin intentar antes que flojos',
    JSON.stringify(names) === JSON.stringify(['sin intentar 10k', 'abandonado 10k', 'sin intentar 15k', 'flojo 15k']), names.join(' | '));
  check('fuente sin nada pendiente: lista vacía', ctx.localRunCandidates('many_faces').length === 0);
  check('fuente sin capítulos: lista vacía', ctx.localRunCandidates('wqhub').length === 0);

  // Botón: cuatro estados
  let b = ctx.rvRunButton(L, false);
  check('con candidatos: «▶ 4» activo', b && b.text === '▶ 4' && b.active === true, JSON.stringify(b));
  check('lanza el primero de la lista (el mismo de antes)', b && b.cand === L[0] && b.cand.chapter_name === 'sin intentar 10k');
  check('tooltip: cuenta con desglose y el siguiente',
    b && b.title === `4 capítulos por trabajar (2 sin intentar · 2 flojos)\nSiguiente: ${ctx.runCandidateTitle(L[0])}`, b && JSON.stringify(b.title));
  b = ctx.rvRunButton(L, true);
  check('Run de hoy hecho y quedan: «▶ 4» inactivo con la cuenta en el tooltip',
    b && b.text === '▶ 4' && b.active === false && b.cand === null && b.title === 'Run de hoy hecho · 4 capítulos por trabajar (2 sin intentar · 2 flojos)', JSON.stringify(b));
  b = ctx.rvRunButton([], true);
  check('Run de hoy hecho y no queda ninguno: «▶» inactivo, como antes', b && b.text === '▶' && b.active === false && b.title === 'Run de hoy hecho');
  check('sin candidatos ni Run hoy: sin botón', ctx.rvRunButton([], false) === null);
  b = ctx.rvRunButton([L[0]], false);
  check('singular: «1 capítulo … (1 sin intentar · 0 flojos)»', b.text === '▶ 1' && b.title.startsWith('1 capítulo por trabajar (1 sin intentar · 0 flojos)'), b.title);
  b = ctx.rvRunButton([L[1]], false);
  check('singular de flojos: «(0 sin intentar · 1 flojo)»', b.title.startsWith('1 capítulo por trabajar (0 sin intentar · 1 flojo)'), b.title);

  FINISHED = true;
  console.log(FAILS ? `RESULTADO REVIEW RUN COUNT: ${FAILS} FALLOS (${N} checks)` : `RESULTADO REVIEW RUN COUNT: TODO OK (${N} checks)`);
  process.exit(FAILS ? 1 : 0);
})();
