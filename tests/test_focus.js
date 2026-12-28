#!/usr/bin/env node
/* FC2: valida el código REAL (extraído vía extract_focus.py) de la API local de
 * Focus contra un sql.js real: Focus, capítulos, estados calculados, archivado,
 * sesiones, % por primer intento y "pendiente hoy".
 * Uso: python3 extract_focus.py && node test_focus.js */
'use strict';
const fs = require('fs');
const vm = require('node:vm');
const nodeCrypto = require('crypto');
const initSqlJs = require('sql.js');
const BUNDLE = fs.readFileSync(require('path').join(__dirname, 'focus_bundle.js'), 'utf8');
const fails = [];
function check(name, cond, extra = '') { console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : `  ${extra}`)); if (!cond) fails.push(name); }
(async () => {
  const SQL = await initSqlJs();
  const ctx = { console, db: null, crypto: { getRandomValues: (a) => nodeCrypto.randomFillSync(a) } };
  vm.createContext(ctx);
  vm.runInContext(BUNDLE, ctx, { filename: 'focus_bundle.js' });
  ctx.db = new SQL.Database();
  ctx.createSchema();
  // Los Runs de prueba se escriben a mano: como en la app, un problema contestado en un Run entra en el SM-2 (si no, FC22 lo ve «nuevo»)
  for (const ev of ['INSERT', 'UPDATE']) ctx.db.run(`CREATE TRIGGER t_sm2_${ev} AFTER ${ev} ON run_items WHEN NEW.result IS NOT NULL BEGIN
    INSERT OR IGNORE INTO sm2_state (source,problem_id,due_date,updated_at) VALUES (NEW.source, NEW.problem_id, '2099-01-01', '2026-01-01'); END`);
  const run = (c) => vm.runInContext(c, ctx);
  const q1 = (sql, p = []) => ctx.dbQueryOne(sql, p);
  const J = (x) => JSON.stringify(x);
  run(`
    dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('th',1,'Col A','a'),('gj',2,'Col B','b')", []);
    dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (1,'th',1,1,0,'Uno'),(2,'th',1,2,0,'Dos'),(3,'th',1,3,0,'Tres'),(4,'th',1,4,0,'Cuatro'),(5,'gj',2,1,0,'Cinco')", []);
    dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('th','p1',1,1,1,'a'),('th','p2',1,1,2,'b'),('th','p3',1,2,1,'c'),('th','p4',1,3,1,'d'),('th','p5',1,1,3,'e'),('gj','g1',2,5,1,'f')", []);
    dbExec("UPDATE problems SET hidden=1 WHERE problem_id='p5'", []);
  `);

  // ── nombre / crear / renombrar ──
  check('focusNorm recorta y colapsa espacios', ctx.focusNorm('  Corner   patterns ') === 'Corner patterns');
  check('focusNorm rechaza vacío y >60', ctx.focusNorm('   ') === null && ctx.focusNorm('x'.repeat(61)) === null && ctx.focusNorm('x'.repeat(60)) !== null);
  const cF = ctx.localFocusCreate(' Corner  patterns ');
  check('crear Focus: ok, nombre normalizado, synced=0', cF.ok && q1('SELECT name, synced, archived, deleted FROM focus WHERE uuid=?', [cF.uuid])?.name === 'Corner patterns'
    && q1('SELECT synced FROM focus WHERE uuid=?', [cF.uuid]).synced === 0);
  const F = cF.uuid;
  check('crear con nombre repetido (sin distinguir mayúsculas) → duplicate', ctx.localFocusCreate('corner PATTERNS').error === 'duplicate');
  check('crear con nombre inválido → invalid', ctx.localFocusCreate('  ').error === 'invalid');
  const G = ctx.localFocusCreate('Lateral').uuid;
  const H = ctx.localFocusCreate('Vacío').uuid;
  check('localFocusList ordena por nombre', J(ctx.localFocusList(false).map(f => f.name)) === J(['Corner patterns', 'Lateral', 'Vacío']));
  check('renombrar a un nombre ya usado → duplicate', ctx.localFocusRename(G, 'CORNER patterns').error === 'duplicate');
  run(`dbExec("UPDATE focus SET synced=1 WHERE uuid=?", ['${G}'])`);
  const gBefore = q1('SELECT updated_at FROM focus WHERE uuid=?', [G]).updated_at;
  check('renombrar: ok, synced=0 y updated_at estrictamente mayor', ctx.localFocusRename(G, 'Lateral patterns').ok
    && (() => { const r = q1('SELECT name, synced, updated_at FROM focus WHERE uuid=?', [G]); return r.name === 'Lateral patterns' && r.synced === 0 && r.updated_at > gBefore; })());
  run(`dbExec("UPDATE focus SET synced=1 WHERE uuid=?", ['${G}'])`);
  check('renombrar al mismo nombre no toca la fila (sigue synced=1)', ctx.localFocusRename(G, ' Lateral  patterns').ok && q1('SELECT synced FROM focus WHERE uuid=?', [G]).synced === 1);

  // ── capítulos ──
  check('añadir capítulo inexistente → no_chapter', ctx.localFocusAddChapter(F, 99).error === 'no_chapter');
  check('añadir capítulo: ok (en trabajo, synced=0)', ctx.localFocusAddChapter(F, 1).ok
    && J(q1('SELECT promoted, active, synced FROM focus_chapters WHERE focus_uuid=? AND chapter_id=1', [F])) === J({ promoted: 0, active: 1, synced: 0 }));
  ctx.localFocusAddChapter(F, 2);
  ctx.localFocusAddChapter(F, 5);   // otra source: válido
  check('un capítulo solo puede estar en un Focus (mismo u otro) → in_focus',
    ctx.localFocusAddChapter(F, 1).error === 'in_focus' && ctx.localFocusAddChapter(G, 1).error === 'in_focus');
  check('localFocusOfChapter devuelve el Focus del capítulo (y null si está libre)',
    ctx.localFocusOfChapter(1)?.uuid === F && ctx.localFocusOfChapter(3) === null);
  check('localFocusChapterMap cubre todos los capítulos en Focus', (() => { const m = ctx.localFocusChapterMap(); return m.size === 3 && m.get(5).name === 'Corner patterns'; })());
  check('sacar capítulo: ok y queda libre (active=0, no se borra la fila)', ctx.localFocusRemoveChapter(F, 5).ok
    && ctx.localFocusOfChapter(5) === null && q1('SELECT active FROM focus_chapters WHERE focus_uuid=? AND chapter_id=5', [F]).active === 0);
  check('sacar un capítulo que no es miembro → not_member', ctx.localFocusRemoveChapter(F, 5).error === 'not_member');
  check('un capítulo sacado puede entrar en otro Focus', ctx.localFocusAddChapter(G, 5).ok && ctx.localFocusOfChapter(5)?.uuid === G);
  const chF = ctx.localFocusChapters(F);
  check('localFocusChapters: estado work, nombres, cross-source y problemas visibles (oculto excluido)',
    J(chF.map(c => [c.chapter_id, c.state, c.chapter_name, c.collection_name, c.problems, c.missing])) === J([[2, 'work', 'Dos', 'Col A', 1, false], [1, 'work', 'Uno', 'Col A', 2, false]]),
    J(chF));

  // ── promoción (estados calculados) ──
  const pr = ctx.localFocusSetPromoted(F, 2, true);
  check('promocionar sin Run completo → ready', pr.ok && pr.state === 'ready');
  check('promocionar activa show y lo deja pendiente de sync', J(q1('SELECT mostrar, mostrar_synced FROM chapters WHERE id=2')) === J({ mostrar: 1, mostrar_synced: 0 }));
  run(`
    dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,uuid) VALUES (10,'th',1,NULL,'collection','closed',1,1,'2026-11-01T10:00:00Z','r-col')", []);
    dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (10,'th','p3',1,'correct')", []);
    dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,uuid) VALUES (11,'th',1,2,'chapter','closed',2,1,'2026-11-01T10:00:00Z','r-half')", []);
    dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (11,'th','p3',1,'correct'),(11,'th','p9',2,NULL)", []);
  `);
  check('un Run de colección o un Run de capítulo a medias NO lo promocionan (sigue ready)',
    ctx.localFocusChapters(F).find(c => c.chapter_id === 2).state === 'ready');
  const ac = ctx.localFocusArchiveCheck(F);
  check('archivar con capítulos ready → bloqueado (y nada cambia)', ctx.localFocusArchive(F).error === 'ready'
    && ac.ready.length === 1 && q1('SELECT archived FROM focus WHERE uuid=?', [F]).archived === 0);
  run(`
    dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,uuid) VALUES (12,'th',1,2,'chapter','closed',1,1,'2026-11-02T10:00:00Z','r-full')", []);
    dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (12,'th','p3',1,'wrong')", []);
  `);
  check('con un Run de capítulo completo (aunque con fallos) → promoted', ctx.localFocusChapters(F).find(c => c.chapter_id === 2).state === 'promoted');
  run(`dbExec("DELETE FROM run_items WHERE run_id=12", []); dbExec("DELETE FROM runs WHERE id=12", [])`);
  check('si se borra ese Run vuelve sola a ready', ctx.localFocusChapters(F).find(c => c.chapter_id === 2).state === 'ready');
  const dm = ctx.localFocusSetPromoted(F, 2, false);
  check('devolver a En trabajo: work, y show NO se toca', dm.ok && dm.state === 'work' && q1('SELECT mostrar FROM chapters WHERE id=2').mostrar === 1);
  run(`
    dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,uuid) VALUES (13,'th',1,1,'chapter','closed',2,2,'2026-11-02T10:00:00Z','r-ch1')", []);
    dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (13,'th','p1',1,'correct'),(13,'th','p2',2,'correct')", []);
  `);
  check('promocionar un capítulo que YA tiene Run completo → promoted directo', ctx.localFocusSetPromoted(F, 1, true).state === 'promoted');
  ctx.localFocusSetPromoted(F, 1, false);

  // ── sesiones y % (primer intento) ──
  run(`dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('th','p6',1,2,2,'g')", [])`);
  const sp = ctx.localFocusSessionProblems(F, 90).map(p => p.problem_id).sort();
  check('problemas de sesión = visibles de los capítulos En trabajo', J(sp) === J(['p1', 'p2', 'p3', 'p6']), J(sp));
  const S1 = ctx.localFocusSessionStart(F);
  check('iniciar sesión crea la fila (no completada, synced=0)', J(q1('SELECT completed, ended_at, synced FROM focus_sessions WHERE uuid=?', [S1])) === J({ completed: 0, ended_at: null, synced: 0 }));
  run(`
    localInsertAttempt('th', 'p1', null, 'wrong', 100, '${S1}');
    localInsertAttempt('th', 'p1', null, 'correct', 100, '${S1}');
    localInsertAttempt('th', 'p2', null, 'correct', 100, '${S1}');
    localInsertAttempt('th', 'p3', null, 'correct', 100, '${S1}');
    localInsertAttempt('th', 'p6', null, 'wrong', 100, '${S1}');
    localInsertAttempt('th', 'p3', null, 'wrong', 100);
  `);
  const st1 = ctx.localFocusSessionStats(S1);
  check('% de sesión: cuenta el PRIMER intento de cada problema e ignora intentos fuera de la sesión',
    J(st1) === J({ total: 4, ok: 2, pct: 50 }), J(st1));
  check('una sesión no completada no cuenta para el progreso', ctx.localFocusProgress(F).last === null);
  check('completar sesión: true; repetir: false', ctx.localFocusSessionComplete(S1) === true && ctx.localFocusSessionComplete(S1) === false
    && q1('SELECT completed FROM focus_sessions WHERE uuid=?', [S1]).completed === 1);
  run(`dbExec("UPDATE focus_sessions SET ended_at='2026-11-01T10:00:00Z' WHERE uuid=?", ['${S1}'])`);   // S1 en el pasado: orden determinista
  ctx.localFocusSetPromoted(F, 2, true);          // ch2 sale de las próximas sesiones
  ctx.localFocusAddChapter(F, 3);                 // ch3 entra después de S1
  const S2 = ctx.localFocusSessionStart(F);
  run(`
    localInsertAttempt('th', 'p1', null, 'correct', 100, '${S2}');
    localInsertAttempt('th', 'p2', null, 'correct', 100, '${S2}');
    localInsertAttempt('th', 'p4', null, 'wrong', 100, '${S2}');
  `);
  ctx.localFocusSessionComplete(S2);
  const prog = ctx.localFocusProgress(F);
  check('progreso: % del Focus = última sesión completada', J(prog.last) === J({ ok: 2, total: 3, pct: 67 }), J(prog.last));
  check('progreso por capítulo = última sesión completada que lo incluyó',
    J(prog.byChapter) === J({ 1: { ok: 2, total: 2, pct: 100 }, 2: { ok: 1, total: 2, pct: 50 }, 3: { ok: 0, total: 1, pct: 0 } }), J(prog.byChapter));
  ctx.localFocusSetPromoted(F, 3, true); ctx.localFocusSetPromoted(F, 3, false);
  check('capítulo sin sesiones completadas → sin entrada en byChapter', ctx.localFocusAddChapter(F, 4).ok && !(4 in ctx.localFocusProgress(F).byChapter));

  // ── pendiente hoy ──
  const t1 = ctx.localFocusTodayStatus(90);
  const byName = (n) => t1.find(x => x.name === n);
  check('Focus con sesión completada hoy → no pendiente', byName('Corner patterns').doneToday === true && byName('Corner patterns').pending === false);
  check('Focus con capítulos en trabajo y sin sesión hoy → pendiente', byName('Lateral patterns').pending === true && byName('Lateral patterns').work === 1);
  check('FC14: "pendiente hoy" incluye el nº de problemas de la sesión (visibles de los En trabajo)',
    byName('Lateral patterns').problems === ctx.localFocusSessionProblems(G, 90).length && byName('Lateral patterns').problems === 1
    && byName('Vacío').problems === 0, J(t1));
  check('Focus sin capítulos en trabajo → no pendiente', byName('Vacío').work === 0 && byName('Vacío').pending === false);
  run(`dbExec("UPDATE focus_sessions SET ended_at=? WHERE uuid=?", [new Date(Date.now() - 36 * 3600 * 1000).toISOString().replace(/\\.\\d+Z$/, 'Z'), '${S2}'])`);
  check('sesión completada ayer → vuelve a estar pendiente hoy', ctx.localFocusTodayStatus(90).find(x => x.name === 'Corner patterns').pending === true);

  // ── capítulo desaparecido (reimportación) ──
  run(`dbExec("INSERT INTO focus_chapters (focus_uuid,chapter_id,promoted,active,updated_at,synced) VALUES (?,777,0,1,'2026-11-01T00:00:00Z',1)", ['${G}'])`);
  const gm = ctx.localFocusChapters(G).find(c => c.chapter_id === 777);
  check('capítulo que ya no existe → missing=true (se avisa, no falla)', gm && gm.missing === true && gm.state === 'work');
  check('un capítulo desaparecido no entra en la sesión ni cuenta como trabajo pendiente',
    ctx.localFocusSessionProblems(G, 90).every(p => p.chapter_id === 5) && ctx.localFocusTodayStatus(90).find(x => x.name === 'Lateral patterns').work === 1);

  // ── archivar / reabrir ──
  ctx.localFocusSetPromoted(F, 3, true);
  run(`
    dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,uuid) VALUES (14,'th',1,2,'chapter','closed',2,2,'2026-11-02T11:00:00Z','r-ch2'),(15,'th',1,3,'chapter','closed',1,1,'2026-11-02T11:00:00Z','r-ch3')", []);
    dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (14,'th','p3',1,'correct'),(14,'th','p6',2,'correct'),(15,'th','p4',1,'correct')", []);
  `);
  const arch = ctx.localFocusArchive(F);
  check('archivar: libera los En trabajo (1 y 4) y conserva los Promocionados (2 y 3)', arch.ok
    && J(arch.freed.map(c => c.chapter_id).sort()) === J([1, 4])
    && ctx.localFocusOfChapter(1) === null && ctx.localFocusOfChapter(2)?.uuid === F && ctx.localFocusOfChapter(2)?.archived === 1, J(arch));
  check('archivado: fuera de la lista diaria, dentro con includeArchived', !ctx.localFocusList(false).some(f => f.uuid === F) && ctx.localFocusList(true).some(f => f.uuid === F));
  check('archivado: fuera de "pendiente hoy"', !ctx.localFocusTodayStatus(90).some(x => x.uuid === F));
  check('un Promocionado de un Focus archivado no puede entrar en otro', ctx.localFocusAddChapter(G, 2).error === 'in_focus');
  check('un En trabajo liberado sí puede entrar en otro', ctx.localFocusAddChapter(G, 1).ok);
  check('en un Focus archivado no se puede añadir, sacar ni promocionar',
    ctx.localFocusAddChapter(F, 3).error === 'not_active' && ctx.localFocusRemoveChapter(F, 2).error === 'not_active' && ctx.localFocusSetPromoted(F, 2, false).error === 'not_active');
  check('no se inicia sesión en un Focus archivado', ctx.localFocusSessionStart(F) === null);
  check('reabrir: vuelve a la lista con sus Promocionados', ctx.localFocusReopen(F).ok && ctx.localFocusList(false).some(f => f.uuid === F)
    && J(ctx.localFocusChapters(F).map(c => [c.chapter_id, c.state])) === J([[2, 'promoted'], [3, 'promoted']]));
  check('reabrir uno no archivado → not_archived', ctx.localFocusReopen(F).error === 'not_archived');

  // ── borrar ──
  check('borrar un Focus con sesiones → has_sessions', ctx.localFocusDelete(F).error === 'has_sessions');
  ctx.localFocusAddChapter(H, 4);
  check('borrar un Focus sin sesiones: ok, sale de la lista y libera sus capítulos', ctx.localFocusDelete(H).ok
    && !ctx.localFocusList(true).some(f => f.uuid === H) && ctx.localFocusOfChapter(4) === null
    && q1('SELECT deleted, synced FROM focus WHERE uuid=?', [H]).deleted === 1);
  check('el nombre de un Focus borrado se puede reutilizar', ctx.localFocusCreate('Vacío').ok);
  check('no se escriben filas sin updated_at (todas las escrituras dejan synced=0 con fecha)',
    q1('SELECT COUNT(*) c FROM focus_chapters WHERE updated_at IS NULL OR updated_at=\'\'').c === 0);

  // ── FC16: nivel 0..3 por capítulo (estrella que se llena) ──
  {
    run(`
      dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('th',9,'Col S','s')", []);
      dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (6,'th',9,1,0,'Seis'),(7,'th',9,2,0,'Siete'),(8,'th',9,3,0,'Ocho')", []);
      dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('th','a1',9,6,1,'x'),('th','a2',9,6,2,'x'),('th','b1',9,7,1,'x'),('th','b2',9,7,2,'x'),('th','c1',9,8,1,'x')", []);
    `);
    const K = ctx.localFocusCreate('Niveles').uuid;
    ctx.localFocusAddChapter(K, 6); ctx.localFocusAddChapter(K, 7);
    run(`dbExec("UPDATE focus_chapters SET updated_at='2026-10-01T00:00:00Z' WHERE focus_uuid=?", ['${K}'])`);
    let n = 0;
    const sess = (day, res, hour = 10, completed = 1) => {   // res: {problem_id: 'correct'|'wrong'}
      const u = 'lv-' + (++n), t = `2026-10-${String(day).padStart(2, '0')}T${String(hour).padStart(2, '0')}:00:00Z`;
      run(`dbExec("INSERT INTO focus_sessions (uuid,focus_uuid,started_at,ended_at,completed,updated_at,synced) VALUES (?,?,?,?,?,?,0)", ['${u}','${K}','${t}',${completed ? `'${t}'` : 'null'},${completed},'${t}'])`);
      for (const [pid, r] of Object.entries(res)) run(`localInsertAttempt('th', '${pid}', null, '${r}', 100, '${u}')`);
      return u;
    };
    const ok = { a1: 'correct', a2: 'correct', b1: 'correct', b2: 'correct' };
    const lv = (day, thr = 90) => J(Object.fromEntries([...ctx.localFocusLevels(K, ctx.localFocusChapters(K), thr, `2026-10-${String(day).padStart(2, '0')}`)].sort((x, y) => x[0] - y[0])));
    check('FC16: sin sesiones → nivel 0', lv(2) === J({ 6: 0, 7: 0 }), lv(2));
    sess(2, ok);
    check('FC16: una sesión buena hoy sube a 1 (hoy ya cuenta para subir)', lv(2) === J({ 6: 1, 7: 1 }), lv(2));
    check('FC16: hoy sin sesión todavía no resta', lv(3) === J({ 6: 1, 7: 1 }), lv(3));
    check('FC16: un día pasado sin sesión del Focus resta 1', lv(4) === J({ 6: 0, 7: 0 }), lv(4));
    check('FC16 (no vacío): las sesiones tienen intentos de los dos capítulos', ctx.localFocusProgress(K).byChapter[6]?.total === 2 && ctx.localFocusProgress(K).byChapter[7]?.total === 2);
    sess(3, ok); sess(4, ok);
    check('FC16: días seguidos buenos suben 1 por día', lv(3) === J({ 6: 2, 7: 2 }) && lv(4) === J({ 6: 3, 7: 3 }), lv(3) + lv(4));
    sess(4, { a1: 'wrong', a2: 'wrong', b1: 'wrong', b2: 'wrong' }, 18);
    check('FC16: con dos sesiones el mismo día manda la primera (la mala de la tarde no baja)', lv(4) === J({ 6: 3, 7: 3 }), lv(4));
    sess(5, { a1: 'wrong', a2: 'correct', b1: 'correct', b2: 'correct' });
    check('FC16: sesión mala (50%) deja el capítulo a 0; tope 3 en el bueno', lv(5) === J({ 6: 0, 7: 3 }), lv(5));
    sess(6, ok, 9); sess(6, ok, 12);
    check('FC16: dos sesiones buenas el mismo día suben solo 1', lv(6) === J({ 6: 1, 7: 3 }), lv(6));
    sess(7, { a1: 'correct', a2: 'correct', b1: 'correct', b2: 'wrong' });
    check('FC16: sube uno y baja a 0 el otro en la misma sesión', lv(7) === J({ 6: 2, 7: 0 }), lv(7));
    check('FC16: justo en el umbral cuenta (≥): con umbral 50 los 50% suben', lv(7, 50) === J({ 6: 3, 7: 3 }), lv(7, 50));
    sess(9, ok, 10, 0);
    check('FC16: el día 8 sin sesión resta; hoy (9) no', lv(9) === J({ 6: 1, 7: 0 }), lv(9));
    check('FC16: una sesión incompleta no cuenta ni evita la bajada (8 y 9 → −2)', lv(10) === J({ 6: 0, 7: 0 }), lv(10));
    sess(11, { a1: 'wrong', a2: 'correct', b1: 'correct', b2: 'correct' }, 8); sess(11, ok, 20);
    check('FC16: primera del día mala y segunda buena → manda la primera', lv(11) === J({ 6: 0, 7: 1 }), lv(11));
    ctx.localFocusSetPromoted(K, 6, true);
    check('FC16: un capítulo listo para Run no tiene nivel', lv(11) === J({ 7: 1 }) && ctx.localFocusChapters(K).find(c => c.chapter_id === 6).state === 'ready', lv(11));
    ctx.localFocusSetPromoted(K, 6, false);
    {
      const lvNow = ctx.localFocusLevels(K, ctx.localFocusChapters(K), 90);
      check('FC16: devuelto a En trabajo empieza de 0 (sus sesiones anteriores no cuentan)', lvNow.get(6) === 0, J([...lvNow]));
    }
    {
      const L = ctx.localFocusCreate('Tarde').uuid;
      run(`dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (9,'th',9,4,0,'Nueve')", []); dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('th','d1',9,9,1,'x')", [])`);
      ctx.localFocusAddChapter(L, 8); ctx.localFocusAddChapter(L, 9);
      run(`dbExec("UPDATE focus_chapters SET updated_at='2026-10-20T12:00:00Z' WHERE focus_uuid=? AND chapter_id=8", ['${L}'])`);
      run(`dbExec("UPDATE focus_chapters SET updated_at='2026-10-01T00:00:00Z' WHERE focus_uuid=? AND chapter_id=9", ['${L}'])`);   // otro capítulo más antiguo: la consulta no filtra por fecha
      const s3 = (u, t, pid, r) => { run(`dbExec("INSERT INTO focus_sessions (uuid,focus_uuid,started_at,ended_at,completed,updated_at,synced) VALUES (?,?,?,?,1,?,0)", ['${u}','${L}','${t}','${t}','${t}'])`); if (pid) run(`localInsertAttempt('th', '${pid}', null, '${r}', 100, '${u}')`); };
      s3('t-1', '2026-10-20T09:00:00Z', 'c1', 'wrong');  // mañana, ANTES de que (re)entrara el capítulo: no cuenta
      s3('t-2', '2026-10-20T18:00:00Z', 'c1', 'correct'); // la de la tarde ya lo incluye
      const g = (d) => ctx.localFocusLevels(L, ctx.localFocusChapters(L), 90, d).get(8);
      check('FC16: (re)entrado a mitad de día → cuenta la primera sesión de ese día posterior a su entrada', g('2026-10-20') === 1, String(g('2026-10-20')));
      s3('t-4', '2026-10-21T09:00:00Z', 'c1', 'correct');
      s3('t-3', '2026-10-22T09:00:00Z');                 // sesión completa del Focus el 22 sin intentos del capítulo
      check('FC16: un día con sesión del Focus no resta aunque el capítulo no saliera en ella', g('2026-10-21') === 2 && g('2026-10-23') === 2 && g('2026-10-24') === 1,
        `${g('2026-10-21')} ${g('2026-10-23')} ${g('2026-10-24')}`);
    }
    check('FC16: un Focus sin capítulos En trabajo → mapa vacío', ctx.localFocusLevels(G, [], 90).size === 0);
    {
      const chK = ctx.localFocusChapters(K), info = ctx.localFocusLevelInfo(K, chK, 90, '2026-10-11'), lv11 = ctx.localFocusLevels(K, chK, 90, '2026-10-11');
      check('FC18: localFocusLevels = el nivel de localFocusLevelInfo (mismo recorrido)',
        info.size === lv11.size && info.size > 0 && [...lv11].every(([cid, l]) => info.get(cid).level === l), J([...info]));
    }
  }

  // ── FC18: atasco (sesiones sin llegar a ⭐) y días En trabajo ──
  {
    run(`
      dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('th',10,'Col T','t')", []);
      dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (10,'th',10,1,0,'Diez')", []);
      dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('th','e1',10,10,1,'x')", []);
    `);
    const M = ctx.localFocusCreate('Atascos').uuid;
    ctx.localFocusAddChapter(M, 10);
    run(`dbExec("UPDATE focus_chapters SET updated_at='2026-11-01T00:00:00Z' WHERE focus_uuid=? AND chapter_id=10", ['${M}'])`);
    let k = 0;
    const ses = (day, r, hour = 10) => {
      const u = 'st-' + (++k), t = `2026-11-${String(day).padStart(2, '0')}T${String(hour).padStart(2, '0')}:00:00Z`;
      run(`dbExec("INSERT INTO focus_sessions (uuid,focus_uuid,started_at,ended_at,completed,updated_at,synced) VALUES (?,?,?,?,1,?,0)", ['${u}','${M}','${t}','${t}','${t}'])`);
      run(`localInsertAttempt('th', 'e1', null, '${r}', 100, '${u}')`);
    };
    const inf = (day) => { const i = ctx.localFocusLevelInfo(M, ctx.localFocusChapters(M), 90, `2026-11-${String(day).padStart(2, '0')}`).get(10); return i ? `${i.level}/${i.stuck}` : 'none'; };
    check('FC18: sin sesiones → nivel 0, 0 sesiones sin ⭐', inf(1) === '0/0', inf(1));
    ses(2, 'wrong'); ses(3, 'wrong'); ses(4, 'wrong');
    check('FC18: cada día con sesión (mala) suma 1', inf(4) === '0/3', inf(4));
    check('FC18: un día sin sesión no suma (baja el nivel, no el contador)', inf(6) === '0/3', inf(6));
    ses(6, 'correct'); ses(7, 'correct');
    check('FC18: días buenos sin llegar a ⭐ también suman', inf(7) === '2/5', inf(7));
    ses(8, 'correct');
    check('FC18: llegar a ⭐ (nivel 3) pone la cuenta a 0', inf(8) === '3/0', inf(8));
    ses(9, 'correct');
    check('FC18: seguir en ⭐ no suma', inf(9) === '3/0', inf(9));
    ses(10, 'wrong', 8); ses(10, 'correct', 20);
    check('FC18: caer de ⭐ empieza a contar; solo la primera sesión del día cuenta', inf(10) === '0/1', inf(10));
    ses(11, 'wrong'); ses(11, 'wrong', 21); ses(12, 'wrong');
    check('FC18: varias sesiones el mismo día cuentan 1', inf(12) === '0/3', inf(12));
    // focusIsStuck usa el umbral global FOCUS_STUCK (⚙, por defecto 10)
    run('var FOCUS_STUCK = 3');
    const stuckNow = ctx.focusIsStuck(ctx.localFocusLevelInfo(M, ctx.localFocusChapters(M), 90, '2026-11-12').get(10));
    run('FOCUS_STUCK = 4');
    const notYet = ctx.focusIsStuck(ctx.localFocusLevelInfo(M, ctx.localFocusChapters(M), 90, '2026-11-12').get(10));
    check('FC18: atascado cuando la cuenta llega al umbral (≥), no antes', stuckNow === true && notYet === false, `${stuckNow} ${notYet}`);
    run('FOCUS_STUCK = 1');
    check('FC18: con nivel 3 nunca está atascado; sin info tampoco',
      ctx.focusIsStuck({ level: 3, stuck: 50 }) === false && ctx.focusIsStuck(undefined) === false && ctx.focusIsStuck({ level: 2, stuck: 1 }) === true);
    run('FOCUS_STUCK = 10');
    // devolver a En trabajo reinicia (since nuevo)
    ctx.localFocusSetPromoted(M, 10, true); ctx.localFocusSetPromoted(M, 10, false);
    {
      const i = ctx.localFocusLevelInfo(M, ctx.localFocusChapters(M), 90).get(10);
      check('FC18: devuelto a En trabajo la cuenta empieza de 0', i && i.stuck === 0 && i.level === 0, J(i));
    }
    check('FC18: días En trabajo (naturales, locales)', ctx.focusDaysSince('2026-11-01T10:00:00Z', '2026-11-24') === 23
      && ctx.focusDaysSince('2026-11-01T10:00:00Z', '2026-11-01') === 0 && ctx.focusDaysSince(null) === null,
      `${ctx.focusDaysSince('2026-11-01T10:00:00Z', '2026-11-24')}`);
    check('FC18: cruzando el cambio de hora (oct → nov) sigue contando días enteros',
      ctx.focusDaysSince('2026-10-20T10:00:00Z', '2026-11-03') === 14, `${ctx.focusDaysSince('2026-10-20T10:00:00Z', '2026-11-03')}`);
  }

  // ── FC21: los capítulos con ⭐ esperan su Run fuera de las sesiones; orden de los pendientes ──
  {
    const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); d.setHours(12, 0, 0, 0); return d.toISOString().replace(/\.\d+Z$/, 'Z'); };
    let k = 0, ch = 100;
    const mk = (name, nCh) => {
      const u = ctx.localFocusCreate(name).uuid, ids = [];
      for (let i = 0; i < nCh; i++) {
        const id = ++ch; ids.push(id);
        run(`dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (${id},'th',10,${id},0,'C${id}')", []); dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('th','z${id}',10,${id},1,'x'),('th','y${id}',10,${id},2,'x')", [])`);
        ctx.localFocusAddChapter(u, id);
      }
      run(`dbExec("UPDATE focus_chapters SET updated_at=? WHERE focus_uuid=?", ['${day(-20)}','${u}'])`);
      return { u, ids };
    };
    const ses = (f, n, res) => {   // res: {capítulo: 'correct'|'wrong'}
      const u = 'fr-' + (++k), t = day(n);
      run(`dbExec("INSERT INTO focus_sessions (uuid,focus_uuid,started_at,ended_at,completed,updated_at,synced) VALUES (?,?,?,?,1,?,0)", ['${u}','${f.u}','${t}','${t}','${t}'])`);
      for (const [id, r] of Object.entries(res)) for (const l of ['z', 'y']) run(`localInsertAttempt('th', '${l}${id}', null, '${r}', 100, '${u}')`);
    };
    const S = mk('R z estrella', 2), [s1, s2] = S.ids;
    for (const n of [-6, -5, -4]) ses(S, n, { [s1]: 'correct', [s2]: n === -5 ? 'wrong' : 'correct' });
    const split = () => ctx.localFocusSplit(S.u, 90), ids = (l) => J(l.map(c => c.chapter_id));
    check('FC21: la ⭐ no se pierde en los días sin sesión; los demás niveles sí bajan', split().levels.get(s1).level === 3 && split().levels.get(s2).level === 0, J([...split().levels]));
    check('FC21: el capítulo con ⭐ espera su Run y no entra en la sesión', ids(split().todo) === J([s2]) && ids(split().run) === J([s1])
      && ctx.localFocusSessionProblems(S.u, 90).length === 2 && ctx.localFocusSessionProblems(S.u, 90).every(p => p.chapter_id === s2));
    const st = (u) => ctx.localFocusTodayStatus(90).find(x => x.uuid === u);
    check('FC21: sus problemas no suman en los pendientes', st(S.u).problems === 2 && st(S.u).work === 1 && st(S.u).pending === true, J(st(S.u)));
    ses(S, -3, { [s1]: 'wrong', [s2]: 'correct' });
    check('FC21: una sesión mala sí quita la ⭐', split().levels.get(s1).level === 0 && split().run.length === 0, J([...split().levels]));
    const T = mk('R solo estrella', 1), t1 = T.ids[0];
    for (const n of [-4, -3, -2]) ses(T, n, { [t1]: 'correct' });
    check('FC21: un Focus con solo capítulos ⭐ no está pendiente', st(T.u).pending === false && st(T.u).work === 0 && st(T.u).run.length === 1 && st(T.u).doneToday === false, J(st(T.u)));
    ctx.localFocusSetPromoted(S.u, s2, true);
    const mine = (l) => l.filter(c => c.focus_uuid === S.u || c.focus_uuid === T.u);
    check('FC21: cola de Run: primero los ya promocionados sin Run, luego los ⭐', J(mine(ctx.focusRunQueue(ctx.localFocusTodayStatus(90))).map(c => [c.chapter_id, c.state, c.focus_name])) === J([[s2, 'ready', 'R z estrella'], [t1, 'work', 'R solo estrella']]));
    ctx.localFocusSetPromoted(T.u, t1, true);
    run(`dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,uuid) VALUES (90,'th',10,${t1},'chapter','closed',2,2,'${day(0)}','r-t1')", []); dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (90,'th','z${t1}',1,'wrong'),(90,'th','y${t1}',2,'correct')", [])`);
    check('FC21: con su Run hecho sale de la cola', !ctx.focusRunQueue(ctx.localFocusTodayStatus(90)).some(c => c.chapter_id === t1));
    // orden
    const a = mk('O a', 3), b = mk('O b', 3), c = mk('O c', 2), d = mk('O d', 2), e = mk('O e', 1), f = mk('O f', 1);
    const good = (x, n) => Object.fromEntries(x.ids.slice(0, n).map(i => [i, 'correct']));
    ses(a, -1, good(a, 3));                               // a: tres en ⅓
    ses(b, -2, good(b, 1)); ses(b, -1, good(b, 1));       // b: uno en ⅔
    ses(c, -2, good(c, 2)); ses(c, -1, good(c, 2));       // c: dos en ⅔
    ses(d, -2, good(d, 1)); ses(d, -1, good(d, 2));       // d: uno en ⅔ y uno en ⅓
    ses(e, -5, good(e, 1));                               // e: a 0, última sesión hace 5 días; f: ninguna sesión
    const order = () => ctx.focusPendingOrder(ctx.localFocusTodayStatus(90)).filter(x => x.name.startsWith('O ')).map(x => x.name.slice(2)).join('');
    check('FC21: orden: más ⅔, luego más ⅓, luego más tiempo sin sesión', order() === 'cdbafe', order());
    ses(c, 0, good(c, 2));
    check('FC21: al completar la sesión de hoy sale de la lista', order() === 'dbafe', order());
    ses(d, 0, {});
    check('FC21: near = capítulos a un paso de ⭐', ctx.focusPendingOrder(ctx.localFocusTodayStatus(90)).find(x => x.name === 'O b').near === 1 && order() === 'bafe', order());
  }

  // ── FC22: problemas nuevos en capítulos ya dominados ──
  {
    ctx.PCT_GREEN = 90;
    const day = (n, h = 12) => { const d = new Date(); d.setDate(d.getDate() + n); d.setHours(h, 0, 0, 0); return d.toISOString().replace(/\.\d+Z$/, 'Z'); };
    run(`dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('jk',20,'Joseki','j')", [])`);
    const prob = (id, ch) => run(`dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('jk','${id}',20,${ch},1,'x')", [])`);
    const chap = (ch, n) => { run(`dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (${ch},'jk',20,${ch},0,'J${ch}')", [])`); for (let i = 1; i <= n; i++) prob(`${ch}-${i}`, ch); };
    let rk = 0;
    const doRun = (ch, type, ids, when, results = {}) => {   // Run contestado (null = sin contestar)
      const u = 'fr22-' + (++rk);
      run(`dbExec("INSERT INTO runs (source,set_id,chapter_id,type,status,total,done,started_at,closed_at,uuid) VALUES ('jk',20,${ch},'${type}','closed',${ids.length},${ids.length},'${when}','${when}','${u}')", [])`);
      const id = q1('SELECT id FROM runs WHERE uuid=?', [u]).id;
      ids.forEach((p, i) => { const r = p in results ? results[p] : 'correct'; run(`dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (${id},'jk','${p}',${i},${r ? `'${r}'` : 'NULL'})", [])`);
        if (r) run(`dbExec("INSERT OR REPLACE INTO sm2_state (source,problem_id,due_date,updated_at) VALUES ('jk','${p}','2099-01-01','${when}')", [])`); });
      return id;
    };
    const pids = (l) => J(l.map(p => p.problem_id).sort());
    let sk = 0;
    const ses = (f, n, res) => { const u = 's22-' + (++sk), t = day(n);
      run(`dbExec("INSERT INTO focus_sessions (uuid,focus_uuid,started_at,ended_at,completed,updated_at,synced) VALUES (?,?,?,?,1,?,0)", ['${u}','${f}','${t}','${t}','${t}'])`);
      for (const [p, r] of Object.entries(res)) run(`localInsertAttempt('jk','${p}',null,'${r}',100,'${u}')`); };
    chap(200, 4); chap(201, 2);
    const U = ctx.localFocusCreate('Con nuevos').uuid;
    ctx.localFocusAddChapter(U, 200); ctx.localFocusAddChapter(U, 201);
    const ch = (id) => ctx.localFocusChapters(U).find(c => c.chapter_id === id), lv = (id) => ctx.localFocusLevelInfo(U, ctx.localFocusChapters(U), 90).get(id)?.level;
    check('FC22: sin Run completo no hay «nuevos»: todo el capítulo está por hacer', ctx.localChapterFresh(200).length === 0 && ch(200).fresh === 0 && ch(200).load === 4);
    run(`dbExec("UPDATE focus_chapters SET updated_at='${day(-40)}' WHERE focus_uuid=?", ['${U}'])`);
    for (const n of [-33, -32, -31]) ses(U, n, { '200-1': 'correct', '200-2': 'correct', '200-3': 'correct', '200-4': 'correct', '201-1': 'wrong', '201-2': 'wrong' });
    ctx.localFocusSetPromoted(U, 200, true); run(`dbExec("UPDATE focus_chapters SET updated_at='${day(-30)}' WHERE chapter_id=200", [])`);
    doRun(200, 'chapter', ['200-1', '200-2', '200-3', '200-4'], day(-29));
    check('FC22: promocionado con su Run y sin nuevos → promoted, como siempre', ch(200).state === 'promoted' && ctx.localFreshCounts().size === 0);
    prob('200-5', 200); prob('200-6', 200);
    check('FC22: al añadir problemas vuelve solo a En trabajo, con 2 nuevos', ch(200).state === 'work' && ch(200).fresh === 2 && ch(200).load === 2 && ch(200).problems === 6, J(ch(200)));
    check('FC22: la sesión lleva solo los nuevos (y entero el otro capítulo)', pids(ctx.localFocusSessionProblems(U, 90)) === J(['200-5', '200-6', '201-1', '201-2']), pids(ctx.localFocusSessionProblems(U, 90)));
    check('FC22: los pendientes suman los nuevos, no el capítulo', ctx.localFocusTodayStatus(90).find(s => s.uuid === U).problems === 4);
    check('FC22: Collections cuenta lo mismo', ctx.localFreshCounts().get(200) === 2 && ctx.localFreshCounts().size === 1);
    check('FC22: un oculto no cuenta', (() => { run(`dbExec("UPDATE problems SET hidden=1 WHERE problem_id='200-6'", [])`); const n = ch(200).fresh; run(`dbExec("UPDATE problems SET hidden=0 WHERE problem_id='200-6'", [])`); return n === 1; })());
    check('FC22: la ⭐ de antes no vale: el nivel empieza en 0', lv(200) === 0);
    const N5 = { '200-5': 'correct', '200-6': 'correct' };
    ses(U, -3, N5); ses(U, -2, N5); check('FC22: sube con los nuevos (dos buenos y ayer sin sesión)', lv(200) === 1, String(lv(200)));
    ses(U, -1, N5); check('FC22: tres días buenos → ⭐ y a la cola de Run con sus 2', lv(200) === 3 && ctx.focusRunQueue(ctx.localFocusTodayStatus(90)).find(c => c.chapter_id === 200)?.load === 2);
    // Run solo de los nuevos (código real), a medias y luego completo
    const r1 = ctx.localInsertRun('jk', 'new', { chapter_id: 200 });
    check('FC22: el Run corto lleva solo los nuevos', r1.total === 2 && J(ctx.dbQuery('SELECT problem_id FROM run_items WHERE run_id=? ORDER BY 1', [r1.run_id]).map(x => x.problem_id)) === J(['200-5', '200-6']));
    run(`dbExec("UPDATE run_items SET result='wrong' WHERE run_id=${r1.run_id} AND problem_id='200-5'", []); dbExec("UPDATE runs SET status='closed', closed_at='${day(0)}' WHERE id=${r1.run_id}", [])`);
    check('FC22: dejado a medias, el que falta sigue siendo nuevo y conserva la ⭐', ch(200).fresh === 1 && ch(200).state === 'work' && lv(200) === 3, J([ch(200), lv(200)]));
    check('FC22: un Run corto con fallos no cambia el % del capítulo', ctx.localGetLastRunStats('jk', 20).by_chapter[200].pct === 100 && ctx.localGetLastRunStats('jk', 20).by_chapter[200].total === 4);
    const r2 = ctx.localInsertRun('jk', 'new', { chapter_id: 200 });
    run(`dbExec("UPDATE run_items SET result='correct' WHERE run_id=${r2.run_id}", []); dbExec("UPDATE runs SET status='closed', closed_at='${day(0)}' WHERE id=${r2.run_id}", [])`);
    check('FC22: al completarlo, promocionado otra vez', r2.total === 1 && ch(200).state === 'promoted' && ch(200).fresh === 0 && ctx.localInsertRun('jk', 'new', { chapter_id: 200 }) === null);
    prob('200-7', 200);
    check('FC22: segunda vuelta: la ⭐ de los nuevos anteriores tampoco vale', ch(200).state === 'work' && lv(200) === 0, String(lv(200)));
    // ⭐ sin Run y le añaden problemas
    run(`dbExec("UPDATE focus_chapters SET updated_at='${day(-10)}' WHERE chapter_id=201", [])`);
    const O = { '201-1': 'correct', '201-2': 'correct' }; for (const n of [-9, -8, -7]) ses(U, n, O);
    check('FC22: (previo) el otro capítulo tiene ⭐ y espera su Run', lv(201) === 3);
    prob('201-3', 201);
    check('FC22: ⭐ con un problema sin practicar → ⅔, y vuelve a la sesión entero', lv(201) === 2 && pids(ctx.localFocusSessionProblems(U, 90).filter(p => p.chapter_id === 201)) === J(['201-1', '201-2', '201-3']), String(lv(201)));
    ses(U, 0, { ...O, '201-3': 'correct' }); check('FC22: una sesión buena con todos la recupera', lv(201) === 3, String(lv(201)));
    // sin Focus / Focus archivado
    chap(202, 3); doRun(202, 'chapter', ['202-1', '202-2', '202-3'], day(-5)); prob('202-4', 202);
    ctx.localFocusAddChapter(U, 202); check('FC22: dominado sin Focus: con 🎯 entra solo con los nuevos', ch(202).fresh === 1 && ch(202).load === 1 && ch(202).state === 'work', J(ch(202)));
    chap(203, 3); doRun(203, 'chapter', ['203-1', '203-2', '203-3'], day(-5), { '203-1': 'wrong', '203-2': 'wrong' }); prob('203-4', 203);
    ctx.localFocusAddChapter(U, 203); check('FC22: con el último Run flojo entra entero', ch(203).fresh === 0 && ch(203).load === 4, J(ch(203)));
    chap(204, 2); const V = ctx.localFocusCreate('Archivo').uuid; ctx.localFocusAddChapter(V, 204); ctx.localFocusSetPromoted(V, 204, true); doRun(204, 'chapter', ['204-1', '204-2'], day(-5)); ctx.localFocusArchive(V);
    check('FC22: promocionado en un Focus archivado y sin nuevos: no entra en otro', ctx.localFocusAddChapter(U, 204).error === 'in_focus');
    prob('204-3', 204); check('FC22: con nuevos sí, y deja el archivado', ctx.localFocusAddChapter(U, 204).ok && ctx.localFocusOfChapter(204).uuid === U && ch(204).fresh === 1 && ctx.localFocusReopen(V).ok && ctx.localFocusChapters(V).length === 0);
    check('FC22: devolver a mano un capítulo dominado lo trabaja entero', (() => { ctx.localFocusSetPromoted(U, 204, false); return ch(204).fresh === 0 && ch(204).load === 3; })());
    run(`dbExec("INSERT INTO runs (source,set_id,chapter_id,type,status,total,done,started_at,closed_at,uuid) VALUES ('jk',20,200,'chapter','closed',1,1,'${day(0)}','${day(0)}','x')", [])`);
  }

  console.log('\n' + (fails.length === 0 ? 'TODO OK' : `FALLOS: ${fails.length}`));
  process.exit(fails.length === 0 ? 0 : 1);
})();
