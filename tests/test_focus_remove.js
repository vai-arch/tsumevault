#!/usr/bin/env node
/* FC20: sacar capítulos desde la pestaña Focus. Cada fila de un Focus activo lleva
 * «✕» (con confirmación), en cualquier estado, también si ya no existe o si tiene
 * todos sus problemas ocultos (que se marca con ⚠); en un Focus archivado no hay ✕.
 * Fila con el código REAL de la página; datos con el código REAL de Focus (sql.js).
 * Uso: python3 extract_focus.py && node test_focus_remove.js */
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
  // Datos reales: un capítulo con todo oculto y uno que ya no existe
  const SQL = await initSqlJs();
  const ctx = { console, db: null, crypto: { getRandomValues: (a) => nodeCrypto.randomFillSync(a) } };
  vm.createContext(ctx);
  vm.runInContext(BUNDLE, ctx, { filename: 'focus_bundle.js' });
  ctx.db = new SQL.Database();
  ctx.createSchema();
  // Los Runs de prueba se escriben a mano: como en la app, un problema contestado en un Run entra en el SM-2 (si no, FC22 lo ve «nuevo»)
  for (const ev of ['INSERT', 'UPDATE']) ctx.db.run(`CREATE TRIGGER t_sm2_${ev} AFTER ${ev} ON run_items WHEN NEW.result IS NOT NULL BEGIN
    INSERT OR IGNORE INTO sm2_state (source,problem_id,due_date,updated_at) VALUES (NEW.source, NEW.problem_id, '2099-01-01', '2026-01-01'); END`);
  vm.runInContext(`
    dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('th',1,'Col','a')", []);
    dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (1,'th',1,1,0,'Uno'),(2,'th',1,2,0,'Oculto'),(3,'th',1,3,0,'Borrado')", []);
    dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path,hidden) VALUES ('th','a',1,1,1,'x',0),('th','b',1,2,1,'x',1),('th','c',1,2,2,'x',1)", []);
  `, ctx);
  const F = ctx.localFocusCreate('Esquinas').uuid;
  for (const ch of [1, 2, 3]) ctx.localFocusAddChapter(F, ch);
  vm.runInContext(`dbExec("DELETE FROM chapters WHERE id=3", [])`, ctx);
  const chs = ctx.localFocusChapters(F), byId = id => chs.find(c => c.chapter_id === id);
  check('anti-vacío: capítulo con todo oculto → problems=0 y no missing', byId(2).problems === 0 && !byId(2).missing && byId(1).problems === 1);
  check('anti-vacío: capítulo borrado → missing', byId(3).missing === true);

  // Fila (código real de la página)
  const html = pageSource();
  const src = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];
  const fnSource = name => {
    const a = src.indexOf('function ' + name + '('); if (a < 0) return null;
    let i = src.indexOf(') {', a) + 2, depth = 0;
    for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
    return src.slice(a, i + 1);
  };
  const code = ['renderFocusChapterRow', 'focusRemoveChapterAsk'].map(fnSource);
  check('código encontrado', code.every(Boolean));
  class El { constructor(t) { this.children = []; this.style = {}; this.title = ''; this.textContent = t || ''; this.listeners = []; }
    appendChild(c) { this.children.push(c); return c; } click() { this.listeners.forEach(f => f()); } }
  const el = (css, text) => new El(text);
  const btn = (label, title, fn) => { const b = new El(label); b.title = title; b.listeners.push(fn); return b; };
  const pctChip = () => new El('—');
  const calls = [];
  let answer = true;
  const pctx = {
    confirm: q => { calls.push(['confirm', q]); return answer; }, alert: () => { },
    localFocusRemoveChapter: (u, id) => { calls.push(['remove', u, id]); return { ok: true }; },
    focusAlertErr: r => !!(r && r.error), focusAfterChange: () => calls.push(['after']),
    focusStar: () => new El('★'), focusIsStuck: () => false, focusDaysSince: () => 3, localDateStr: () => '2026-12-08',
    FOCUS_LEVEL_TIPS: ['0', '1', '2', '3'], FOCUS_STUCK_COLOR: 'red',
    focusPromote: () => { }, focusLaunchRun: () => { }, localFocusSetPromoted: () => ({ ok: true }),
  };
  vm.createContext(pctx);
  vm.runInContext(code.join('\n'), pctx);
  const f = { uuid: F, name: 'Esquinas', archived: 0 };
  const row = (c, fo = f) => pctx.renderFocusChapterRow(fo, c, null, null, el, btn, pctChip);
  const x = r => r.children.find(b => b.textContent === '✕');
  const labels = r => r.children.map(b => b.textContent);

  const work = byId(1), ready = { ...work, state: 'ready', promoted: 1 }, prom = { ...work, state: 'promoted', promoted: 1 };
  check('En trabajo: Promocionar y ✕', !!x(row(work)) && labels(row(work)).includes('⬆ Promocionar'), JSON.stringify(labels(row(work))));
  check('Listo para Run: ▶ Run, En trabajo y ✕', ['▶ Run', '⬇ En trabajo', '✕'].every(l => labels(row(ready)).includes(l)));
  check('Promocionado: En trabajo y ✕', ['⬇ En trabajo', '✕'].every(l => labels(row(prom)).includes(l)) && !labels(row(prom)).includes('▶ Run'));
  check('el ✕ va al final de la fila', labels(row(work)).at(-1) === '✕' && labels(row(ready)).at(-1) === '✕');
  check('✕ con tooltip «Sacar del Focus»', x(row(work)).title === 'Sacar del Focus');
  const hid = row(byId(2));
  check('todo oculto: ⚠ Sin problemas visibles en el nombre', hid.children.some(c => c.textContent.startsWith('⚠ Sin problemas visibles · Col · Oculto') && /ocultos/.test(c.title)), JSON.stringify(hid.children.map(c => c.textContent)));
  check('todo oculto: tiene ✕', !!x(hid));
  const miss = row(byId(3));
  check('no existe: solo ✕ (ni Promocionar ni el antiguo «✕ Sacar»)', JSON.stringify(labels(miss).filter(l => /[✕⬆⬇▶]/.test(l))) === '["✕"]', JSON.stringify(labels(miss)));
  check('Focus archivado: sin ✕', !x(row(work, { ...f, archived: 1 })) && !x(row(byId(2), { ...f, archived: 1 })));
  check('capítulo normal: sin aviso ⚠', !row(work).children.some(c => String(c.textContent).startsWith('⚠')));

  // Confirmación
  calls.length = 0; answer = false;
  x(hid).click();
  check('cancelar: no saca nada', calls.length === 1 && calls[0][0] === 'confirm' && calls[0][1] === '¿Sacar «Col · Oculto» del Focus «Esquinas»?', JSON.stringify(calls));
  calls.length = 0; answer = true;
  x(hid).click();
  check('confirmar: saca ese capítulo de ese Focus y refresca', JSON.stringify(calls.slice(1)) === JSON.stringify([['remove', F, 2], ['after']]), JSON.stringify(calls));
  calls.length = 0;
  x(miss).click();
  check('el que no existe se nombra por su id', /el capítulo 3 \(no encontrado\)/.test(calls[0][1]) && calls[1][2] === 3);

  // Y de verdad sale del Focus (código real de Focus)
  check('localFocusRemoveChapter lo saca de verdad', !!ctx.localFocusRemoveChapter(F, 2).ok && !ctx.localFocusChapters(F).some(c => c.chapter_id === 2));

  FINISHED = true;
  console.log(FAILS ? `RESULTADO FOCUS REMOVE: ${FAILS} FALLOS (${N} checks)` : `RESULTADO FOCUS REMOVE: TODO OK (${N} checks)`);
  process.exit(FAILS ? 1 : 0);
})();
