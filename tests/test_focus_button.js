#!/usr/bin/env node
/* FC19: botón de Focus de cada capítulo en Collections — solo icono, según el estado:
 * sin Focus 🎯 · En trabajo ★ de su nivel · Listo para Run ▶ dorado · Promocionado 🎯
 * (borde dorado) · Focus archivado 🎯 (borde discontinuo); el nombre va en el tooltip.
 * Estado y nivel con el código REAL de Focus contra sql.js (focus_bundle.js); el botón
 * con el código REAL de la página y un DOM mínimo.
 * Uso: python3 extract_focus.py && node test_focus_button.js */
'use strict';
const fs = require('fs');
const vm = require('node:vm');
const nodeCrypto = require('crypto');
const initSqlJs = require('sql.js');
const { pageSource } = require('./page_source.js');
const BUNDLE = fs.readFileSync(require('path').join(__dirname, 'focus_bundle.js'), 'utf8');
let FAILS = 0, N = 0, FINISHED = false;
process.on('exit', () => { if (!FINISHED) { console.log('FAIL el test no llegó al final'); process.exitCode = 1; } });
function check(name, cond, extra = '') { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : `  ${extra}`)); if (!cond) FAILS++; }

(async () => {
  // ── 1. Estado y nivel (sql.js) ──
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
  check('localFocusChapterBadges extraída', typeof ctx.localFocusChapterBadges === 'function');
  run(`
    dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('th',1,'Col','a')", []);
    dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (1,'th',1,1,0,'Uno'),(2,'th',1,2,0,'Dos'),(3,'th',1,3,0,'Tres'),(4,'th',1,4,0,'Cuatro'),(5,'th',1,5,0,'Cinco'),(6,'th',1,6,0,'Seis')", []);
    dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('th','a',1,1,1,'x'),('th','b',1,2,1,'x'),('th','c',1,3,1,'x'),('th','d',1,4,1,'x'),('th','e',1,5,1,'x'),('th','f',1,6,1,'x')", []);
  `);
  const F = ctx.localFocusCreate('Esquinas').uuid, A = ctx.localFocusCreate('Viejo').uuid;
  for (const ch of [1, 2, 3, 4]) ctx.localFocusAddChapter(F, ch);
  ctx.localFocusAddChapter(A, 5);
  // 1 y 4: En trabajo (1 con una sesión buena hoy → nivel 1; 4 falla → 0)
  run(`dbExec("UPDATE focus_chapters SET updated_at='2020-01-01T00:00:00Z' WHERE focus_uuid=?", ['${F}'])`);
  const now = new Date().toISOString().replace(/\.\d+Z$/, 'Z');
  run(`dbExec("INSERT INTO focus_sessions (uuid,focus_uuid,started_at,ended_at,completed,updated_at,synced) VALUES ('s1',?,?,?,1,?,0)", ['${F}','${now}','${now}','${now}'])`);
  run(`localInsertAttempt('th','a',null,'correct',100,'s1'); localInsertAttempt('th','d',null,'wrong',100,'s1')`);
  // 2: Listo para Run (promocionado sin Run); 3: Promocionado (con Run de capítulo completo)
  ctx.localFocusSetPromoted(F, 2, true);
  run(`dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,closed_at) VALUES (1,'th',1,3,'chapter','closed',1,1,'2026-01-01T00:00:00Z','2026-01-01T00:10:00Z')", []);
       dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (1,'th','c',0,'correct')", [])`);
  ctx.localFocusSetPromoted(F, 3, true);
  // 5: promocionado con Run en un Focus que luego se archiva
  run(`dbExec("INSERT INTO runs (id,source,set_id,chapter_id,type,status,total,done,started_at,closed_at) VALUES (2,'th',1,5,'chapter','closed',1,1,'2026-01-01T00:00:00Z','2026-01-01T00:10:00Z')", []);
       dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (2,'th','e',0,'correct')", [])`);
  ctx.localFocusSetPromoted(A, 5, true);
  check('anti-vacío: el Focus viejo se archiva', !!ctx.localFocusArchive(A).ok);

  const B = ctx.localFocusChapterBadges(90);
  const st = id => B.get(id) && `${B.get(id).state}/${B.get(id).level}`;
  check('En trabajo con sesión buena hoy → work, nivel 1', st(1) === 'work/1', st(1));
  check('En trabajo con sesión mala → work, nivel 0', st(4) === 'work/0', st(4));
  check('promocionado sin Run → ready, sin nivel', st(2) === 'ready/null', st(2));
  check('promocionado con Run → promoted, sin nivel', st(3) === 'promoted/null', st(3));
  check('Focus archivado → marcado archivado, sin estado calculado', B.get(5)?.archived === 1 && B.get(5).state === undefined, JSON.stringify(B.get(5)));
  check('capítulo sin Focus → no aparece', !B.has(6));
  check('lleva el nombre del Focus (para el tooltip)', B.get(1).name === 'Esquinas');
  const ref = ctx.localFocusLevelInfo(F, ctx.localFocusChapters(F), 90);
  check('el nivel es el mismo que el de la pestaña Focus', [...ref].every(([cid, i]) => B.get(cid).level === i.level) && ref.size === 2, JSON.stringify([...ref]));
  check('el umbral cuenta: con 101 la sesión buena tampoco sube', ctx.localFocusChapterBadges(101).get(1).level === 0);

  // ── 2. Botón (código real de la página, DOM mínimo) ──
  const html = pageSource();
  const src = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];
  const fnSource = name => {
    const a = src.indexOf('function ' + name + '('); if (a < 0) return null;
    let i = src.indexOf(') {', a) + 2, depth = 0;
    for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
    return src.slice(a, i + 1);
  };
  const constLine = re => (src.match(re) || [null])[0];
  const code = ['paintFocusBtn', 'focusStar'].map(fnSource);
  const consts = [/const FOCUS_LEVEL_COLORS = \[[^\]]*\];/, /const FOCUS_LEVEL_TIPS = \[[^\]]*\];/, /let focusStarSeq = 0;/].map(constLine);
  check('código del botón encontrado', code.every(Boolean) && consts.every(Boolean));
  class El {
    constructor() { this.children = []; this.style = {}; this.title = ''; this._t = ''; this.innerHTML = ''; this.cls = new Set(); const self = this; this.classList = { toggle: (c, on) => on ? self.cls.add(c) : self.cls.delete(c), contains: c => self.cls.has(c) }; }
    set textContent(v) { this._t = v; this.children = []; } get textContent() { return this._t; }
    appendChild(c) { this.children.push(c); return c; }
  }
  const pctx = { document: { createElement: () => new El() } };
  vm.createContext(pctx);
  vm.runInContext(consts.join('\n') + '\n' + code.join('\n'), pctx);
  const paint = m => { const b = new El(); b.textContent = '🎯 viejo'; pctx.paintFocusBtn(b, m); return b; };
  let b = paint(null);
  check('sin Focus: 🎯 y «Añadir a un Focus»', b.textContent === '🎯' && b.title === 'Añadir a un Focus' && !b.classList.contains('chap-focus-in'));
  b = paint(B.get(1));
  const star = b.children[0];
  check('En trabajo: solo la estrella, sin texto', b.textContent === '' && b.children.length === 1 && /<svg/.test(star.innerHTML));
  check('la estrella lleva el nivel 1 (color y relleno de la pestaña Focus)', star.innerHTML.includes('fill:#85B7EB') && /<rect x="0" y="13"/.test(star.innerHTML), star.innerHTML.slice(0, 200));
  check('tooltip: Focus y nivel', b.title === 'En el Focus «Esquinas» · Nivel 1 de 3 (pulsa para sacarlo)', b.title);
  b = paint(B.get(4));
  check('nivel 0: estrella gris vacía', b.children[0].innerHTML.includes('fill:#888780') && /<rect x="0" y="24"/.test(b.children[0].innerHTML) && b.title.includes('Nivel 0 de 3'));
  b = paint({ name: 'X', archived: 0, state: 'work', level: 3 });
  check('nivel 3: estrella dorada llena', b.children[0].innerHTML.includes('fill:var(--gold)') && /<rect x="0" y="0"/.test(b.children[0].innerHTML) && b.title.includes('listo para promocionar'));
  b = paint(B.get(2));
  check('Listo para Run: ▶ con el dorado del botón en Focus', b.textContent === '▶' && b.classList.contains('chap-focus-in') && b.title === 'Listo para Run en el Focus «Esquinas» (pulsa para sacarlo)', b.title);
  b = paint(B.get(3));
  check('Promocionado: 🎯 con borde dorado', b.textContent === '🎯' && b.classList.contains('chap-focus-in') && b.title === 'Promocionado en el Focus «Esquinas» (pulsa para sacarlo)', b.title);
  b = paint(B.get(5));
  check('Focus archivado: 🎯 discontinuo', b.textContent === '🎯' && b.classList.contains('chap-focus-arch') && !b.classList.contains('chap-focus-in') && b.title === 'En el Focus archivado «Viejo»', b.title);
  check('en ningún estado sale el nombre del Focus en el botón', [null, ...B.values()].every(m => !paint(m).textContent.includes('Esquinas') && !paint(m).textContent.includes('Viejo')));
  check('Collections usa los estados (no el mapa sin estado)', (src.match(/localFocusChapterBadges\(PCT_GREEN\)/g) || []).length === 2 && !/localFocusChapterMap\(\);\s*\/\/ FC4/.test(src));

  FINISHED = true;
  console.log(FAILS ? `RESULTADO FOCUS BUTTON: ${FAILS} FALLOS (${N} checks)` : `RESULTADO FOCUS BUTTON: TODO OK (${N} checks)`);
  process.exit(FAILS ? 1 : 0);
})();
