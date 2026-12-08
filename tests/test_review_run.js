#!/usr/bin/env node
/* Run desde Review: valida el codigo REAL (extraido via extract_review_run.py)
 * de los grupos de fuentes, el siguiente capitulo "Needs work" por fuente y el
 * limite de un Run completado al dia, contra un sql.js real.
 * Uso: python3 extract_review_run.py && node test_review_run.js */
'use strict';
const fs = require('fs');
const vm = require('node:vm');
const initSqlJs = require('sql.js');
const BUNDLE = fs.readFileSync(require('path').join(__dirname, 'review_run_bundle.js'), 'utf8');
const fails = [];
function check(name, cond, extra = '') { console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : `  ${extra}`)); if (!cond) fails.push(name); }
(async () => {
  const SQL = await initSqlJs();
  const ctx = { console, db: null };
  vm.createContext(ctx);
  vm.runInContext(BUNDLE, ctx, { filename: 'review_run_bundle.js' });
  ctx.db = new SQL.Database();
  ctx.createSchema();
  const run = (c) => vm.runInContext(c, ctx);
  const J = (x) => JSON.stringify(x);
  const cand = (s) => ctx.localRunCandidates(s)[0] || null;   // RC1: el ▶ lanza el primero de la lista
  let runSeq = 0;
  // Run cerrado de un capitulo con `ok` aciertos de `total`; `pending` items sin contestar.
  function addRun(source, chapter_id, ok, total, { pending = 0, type = 'chapter', closed_at = '2026-01-01T10:00:00Z', status = 'closed', set_id = 1 } = {}) {
    const id = ++runSeq;
    run(`dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,closed_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
      [${id}, '${source}', ${set_id}, ${chapter_id == null ? 'null' : chapter_id}, '${type}', '${status}', ${total + pending}, ${total}, '2026-01-01T09:00:00Z', ${closed_at ? `'${closed_at}'` : 'null'}])`);
    for (let i = 0; i < total + pending; i++) {
      const res = i < ok ? "'correct'" : i < total ? "'wrong'" : 'null';
      run(`dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (?,?,?,?,${res})", [${id}, '${source}', 'x${id}_${i}', ${i}])`);
    }
    return id;
  }
  function addChapter(id, source, set_id, name, diff_avg, { mostrar = 1, hidden = 0 } = {}) {
    run(`dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name,diff_avg) VALUES (?,?,?,?,?,?,?)", [${id}, '${source}', ${set_id}, ${id}, ${mostrar}, '${name}', ${diff_avg == null ? 'null' : diff_avg}])`);
    run(`dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES (?,?,?,?,1,'a',?)", ['${source}', 'p${id}', ${set_id}, ${id}, ${hidden}])`);
  }

  // ── grupos de fuentes ──
  const sorted = ctx.sortSourcesByGroup(['joseki', 'zz_nueva', 'guo_juan', 'wqhub', 'my_collections', '101_weiqi', 'awesome_lessons', 'go_problems']);
  check('orden de filas: puras, lecciones, especiales y sin grupo al final',
    J(sorted) === J(['101_weiqi', 'go_problems', 'wqhub', 'awesome_lessons', 'guo_juan', 'joseki', 'my_collections', 'zz_nueva']), J(sorted));
  check('▶ solo en las seis fuentes puras',
    ['101_weiqi', 'awesome_baduk', 'go_problems', 'many_faces', 'tsumego_hero', 'wqhub'].every(s => ctx.isRunFromReviewSource(s))
    && !['awesome_lessons', 'guo_juan', 'my_collections', 'joseki', 'zz_nueva'].some(s => ctx.isRunFromReviewSource(s)));

  // ── candidato ──
  run(`dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('gp',1,'Col A','a'),('gp',2,'Col B','b'),('th',1,'Col T','t')", [])`);
  check('fuente sin capitulos → sin candidato', cand('gp') === null);
  // 18k = 300, 17k = 400 (escala interna: diffLabel)
  addChapter(1, 'gp', 1, 'A1 18k sin intentar', 310);
  addChapter(2, 'gp', 1, 'A2 18k flojo', 290);
  addChapter(3, 'gp', 1, 'A3 18k verde', 300);
  addChapter(4, 'gp', 2, 'B1 17k sin intentar', 380);
  addChapter(5, 'gp', 2, 'B2 oculto mostrar=0', 100, { mostrar: 0 });
  addChapter(6, 'gp', 2, 'B3 todo oculto', 100, { hidden: 1 });
  addChapter(7, 'gp', 2, 'B4 sin dificultad', null);
  addRun('gp', 2, 5, 10, { set_id: 1 });    // 50% flojo
  addRun('gp', 3, 10, 10, { set_id: 1 });   // 100% verde
  check('diffLabel coherente con la escala del test', ctx.diffLabel(300) === '18k' && ctx.diffLabel(400) === '17k' && ctx.diffLabel(380) === '17k');
  let c = cand('gp');
  check('menor nivel y, dentro del nivel, sin intentar antes que flojo (aunque el flojo tenga diff_avg menor)', c && c.chapter_id === 1, J(c));
  check('el candidato trae los datos del tooltip', c && c.collection_name === 'Col A' && c.chapter_name === 'A1 18k sin intentar' && c.pct === null && c.source === 'gp');
  check('tooltip: coleccion · capitulo · nivel · sin intentar', ctx.runCandidateTitle(c) === 'Col A · A1 18k sin intentar · 18k · sin intentar', ctx.runCandidateTitle(c));
  addRun('gp', 1, 9, 10, { set_id: 1 });    // 90% → verde (>= PCT_GREEN)
  c = cand('gp');
  check('tras aprobar el sin intentar, sale el flojo del mismo nivel antes que el nivel siguiente', c && c.chapter_id === 2 && c.pct === 50, J(c));
  check('tooltip con % del ultimo Run', ctx.runCandidateTitle(c) === 'Col A · A2 18k flojo · 18k · 50%');
  addRun('gp', 2, 10, 10, { set_id: 1 });   // ultimo Run del capitulo 2 ya verde: manda el ultimo
  c = cand('gp');
  check('cuenta el ULTIMO Run: el flojo aprobado sale; pasa al siguiente nivel', c && c.chapter_id === 4, J(c));
  check('nunca propone mostrar=0 ni capitulos sin problemas visibles', ![5, 6].includes(c && c.chapter_id));
  addRun('gp', 4, 2, 2, { set_id: 2, pending: 8 });   // abandonado: 2/10 → flojo (como Collections)
  c = cand('gp');
  check('un Run a medias cuenta como flojo y se vuelve a proponer', c && c.chapter_id === 4 && c.pct === 20, J(c));
  addRun('gp', 4, 10, 10, { set_id: 2 });
  c = cand('gp');
  check('capitulos sin dificultad conocida van al final', c && c.chapter_id === 7, J(c));
  addRun('gp', 7, 10, 10, { set_id: 2 });
  check('todo verde → sin candidato (no aparece ▶)', cand('gp') === null);
  run('PCT_GREEN = 101');
  check('respeta el umbral PCT_GREEN vigente', cand('gp') !== null);
  run('PCT_GREEN = 90');
  addRun('gp', null, 0, 10, { set_id: 1 });   // Run de coleccion entera: no cuenta por capitulo (como Collections)
  check('un Run de coleccion no cambia los capitulos', cand('gp') === null);
  addChapter(8, 'th', 1, 'Otra fuente', 100);
  check('el candidato es por fuente', cand('gp') === null && cand('th')?.chapter_id === 8);

  // ── limite diario ──
  const today = '2026-12-05';
  const iso = (d, h) => new Date(`${d}T${h}`).toISOString().replace(/\.\d+Z$/, 'Z');   // hora LOCAL → ISO UTC (como closed_at)
  check('sin Runs hoy → no hecho', !ctx.localSourceRunDoneToday('th', today));
  addRun('th', null, 3, 3, { type: 'review', closed_at: iso(today, '10:00:00') });
  check('un Run de Review completado hoy NO cuenta', !ctx.localSourceRunDoneToday('th', today));
  addRun('th', 8, 2, 2, { pending: 3, closed_at: iso(today, '11:00:00') });
  check('un Run cerrado a medias hoy NO cuenta', !ctx.localSourceRunDoneToday('th', today));
  addRun('th', 8, 1, 4, { closed_at: iso('2026-12-04', '23:30:00') });
  check('un Run completado ayer (hora local) NO cuenta', !ctx.localSourceRunDoneToday('th', today));
  addRun('th', 8, 1, 4, { status: 'open', closed_at: null });
  check('un Run abierto NO cuenta', !ctx.localSourceRunDoneToday('th', today));
  addRun('gp', 8, 4, 4, { closed_at: iso(today, '09:00:00') });
  check('un Run completado hoy de OTRA fuente no cuenta', !ctx.localSourceRunDoneToday('th', today));
  addRun('th', 8, 1, 4, { closed_at: iso(today, '00:30:00') });
  check('un Run completado hoy (aunque sea flojo, recien pasada medianoche local) SI cuenta', ctx.localSourceRunDoneToday('th', today));
  check('y no cuenta para el dia siguiente', !ctx.localSourceRunDoneToday('th', '2026-12-06'));
  const done2 = (() => { const id = addRun('wq', null, 5, 5, { closed_at: iso(today, '20:00:00'), set_id: 3 }); return ctx.localSourceRunDoneToday('wq', today); })();
  check('un Run de coleccion completado hoy SI cuenta', done2);

  console.log(fails.length ? `\n${fails.length} FALLO(S)` : '\nTODO OK');
  process.exit(fails.length ? 1 : 0);
})();
