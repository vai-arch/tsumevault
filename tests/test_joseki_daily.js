#!/usr/bin/env node
/* JD: josekis del día, sin navegador: qué rama toca, lo acumulado, los cambios de número al día y la práctica por los dos
 * lados con los josekis reales del repo (joseki/*.json).
 *   python3 tests/extract_joseki.py && node tests/test_joseki_daily.js */
'use strict';
const fs = require('fs'), path = require('path'), vm = require('node:vm');
const R = f => path.join(__dirname, '..', f), fails = [];
const check = (name, cond, extra = '') => { console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : '  ' + JSON.stringify(extra))); if (!cond) fails.push(name); };
const ctx = { console }; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, 'joseki_bundle.js'), 'utf8'), ctx);
vm.runInContext(fs.readFileSync(R('js/joseki_daily.js'), 'utf8'), ctx);
const J = JSON.stringify;

// ── ramas reales ──
const man = JSON.parse(fs.readFileSync(R('joseki/manifest.json'), 'utf8'));
const branches = [];
for (const f of man.files) { const d = JSON.parse(fs.readFileSync(R('joseki/' + f.json), 'utf8')); for (const stack of ctx.jsCleanLeaves(d.root, [])) branches.push({ id: ctx.jdBranchId(stack), stack }); }
check('hay ramas reales y sus identificadores no se repiten', branches.length > 20 && new Set(branches.map(b => b.id)).size === branches.length, branches.length);
check('el identificador cabe en el servidor y no depende de los comentarios', branches.every(b => b.id.length < 2000) && ctx.jdBranchId(branches[0].stack.map(n => ({ ...n, comment: 'x', name: 'y' }))) === branches[0].id);
check('el contexto forma parte del identificador, sin importar el orden de sus piedras', ctx.jdBranchId([{ m: 'pd', c: 'B' }, { ctx: { B: ['jd', 'cd'] } }]) === ctx.jdBranchId([{ m: 'pd', c: 'B' }, { ctx: { B: ['cd', 'jd'] } }])
  && ctx.jdBranchId([{ m: 'pd', c: 'B' }, { ctx: { W: ['jd', 'cd'] } }]) !== ctx.jdBranchId([{ m: 'pd', c: 'B' }, { ctx: { B: ['cd', 'jd'] } }]));

// ── los dos lados, en las 8 orientaciones ──
let bad = [], flips = 0;
for (const b of branches) for (let t = 0; t < 8; t++) {
  const tp = ctx.jsOppSym(t), tm = ctx.jsMirrorSym(tp, b.stack), pts = ctx.jsBranchPoints(b.stack);
  const q = (m, s) => { const p = ctx.jsXy(ctx.jsXform(m, s)); return (p.x > 9 ? 1 : 0) + (p.y > 9 ? 2 : 0); };
  if (q(pts[0], tp) !== q(pts[0], tm) || q(pts[0], tp) !== 3 - q(pts[0], t)) bad.push('esquina ' + b.id);
  if (ctx.jsMirrorSym(tm, b.stack) !== tp) bad.push('dos reflejos ' + b.id);
  if (ctx.jsOverlaps(b.stack, t, tm)) bad.push('choca ' + b.id);
  // un contexto a un solo lado se coloca solo y ya marca por cuál va: ahí no se elige
  const i = b.stack.findIndex((n, k) => !n.ctx && n.m !== 'pass' && ctx.jsXform(n.m, tm) !== ctx.jsXform(n.m, tp));
  if (b.stack.slice(0, i).some(n => n.ctx)) { if (ctx.jsSymmetricUntil(b.stack, i)) bad.push('contexto ' + b.id); continue; }
  if (i >= 0) { flips++; if (!ctx.jsSymmetricUntil(b.stack, i) || ctx.jsSymmetricUntil(b.stack, i + 1)) bad.push('simetría ' + b.id); }
}
check('reflejar deja la práctica en la misma esquina, la opuesta a la foto, sin chocar', !bad.length, bad.slice(0, 5));
check('(no vacío) todas las ramas sin contexto tienen una jugada donde elegir lado', flips === branches.filter(b => !b.stack.some(n => n.ctx)).length * 8 && flips > 200, flips);

// ── cuántas tocan ──
let k = 0;
const T = (day, branch, ok = true, extra) => ({ uuid: 'u' + (++k), day, kind: 'try', branch, data: extra ? { ok, extra: true } : { ok } }), P = (day, n) => ({ day, kind: 'perday', branch: null, data: { n } });
const pend = ctx.jdPending;
check('sin haber empezado: 3', pend([], '2026-12-28') === 3);
check('hechas 2 de 3', pend([T('2026-12-28', 'a'), T('2026-12-28', 'b')], '2026-12-28') === 1);
check('lo que no se hace se acumula (también cruzando el año)', pend([T('2026-12-30', 'a')], '2027-01-02') === 11, pend([T('2026-12-30', 'a')], '2027-01-02'));
const full = ['a', 'b', 'c'].map(b => T('2026-12-28', b));
check('las de más no adelantan las de mañana', pend(full, '2026-12-28') === 0 && pend([...full, T('2026-12-28', 'd', true, true)], '2026-12-29') === 3);
check('subir a 5 cuenta desde ese día, sin deuda de los anteriores', pend([...full, P('2026-12-29', 5)], '2026-12-29') === 5 && pend([...full, P('2026-12-29', 5)], '2026-12-30') === 10);
check('dos cambios el mismo día: vale el último', ctx.jdPerDay([P('2026-12-29', 5), P('2026-12-29', 2)], '2026-12-29') === 2 && ctx.jdPerDay([P('2026-12-29', 5)], '2026-12-28') === 3);
check('cambiarlo antes de empezar', pend([P('2026-12-28', 4)], '2026-12-28') === 4);

// ── cuál toca ──
const pick = (log, day, bs = branches) => ctx.jdPick(bs, log, day).id, few = ['a', 'b', 'c', 'd', 'e'].map(id => ({ id }));
{
  const log = [], seen = []; let day = 0;
  while (seen.length < branches.length) { const d = '2027-01-' + String(1 + day).padStart(2, '0'); for (let i = 0; i < 3 && seen.length < branches.length; i++) { const id = pick(log, d); seen.push(id); log.push(T(d, id)); } day++; }
  check('sin fallos, salen todas una vez antes de repetir', new Set(seen).size === branches.length);
  check('y después, en el mismo orden (la que más lleva sin salir)', pick(log, '2027-02-20') === seen[0]);
  check('las que no han salido van mezcladas, no en el orden del fichero', J(seen) !== J(branches.map(b => b.id)));
}
check('con el mismo registro sale la misma (al salir a medias, espera)', pick([], '2026-12-28') === pick([], '2026-12-28'));
{
  const log = few.map(b => T('2027-01-01', b.id, !['b', 'd'].includes(b.id))); // b y d falladas; 5 anotadas
  const days = [['2027-01-02'], ['2027-01-02'], ['2027-01-02'], ['2027-01-02']].map(([d]) => { const id = pick(log, d, few); log.push(T(d, id, id !== 'b')); return id; });
  check('se alternan por turno y fallada, la fallada más antigua antes', J(days) === J(['a', 'b', 'c', 'd']), days);
  check('la fallada hoy no se repite hoy; mañana sí', pick(log, '2027-01-02', few) === 'e' && (() => { const l = [...log, T('2027-01-02', 'e')]; return pick(l, '2027-01-03', few) === 'b'; })(), pick(log, '2027-01-02', few));
}
{
  const log = few.map(b => T('2027-01-01', b.id, false)), got = [];   // todo se falla siempre
  for (let i = 0; i < 10; i++) { const d = '2027-01-' + String(2 + Math.floor(i / 3)).padStart(2, '0'), id = pick(log, d, few); got.push(id); log.push(T(d, id, false)); }
  check('aunque se falle siempre, siguen saliendo todas', new Set(got).size === 5, got);
}
{
  const bs = few.concat({ id: 'nueva' }), log = few.map(b => T('2027-01-01', b.id));
  check('una rama nueva sale la primera de las de turno', pick(log, '2027-01-02', bs) === 'nueva');
  check('una rama que ya no existe no estorba', pick([T('2027-01-01', 'borrada', false), T('2027-01-01', 'a')], '2027-01-02', few) !== 'borrada');
  check('si ya han salido todas hoy, sigue habiendo', !!pick(few.map(b => T('2027-01-02', b.id)), '2027-01-02', few) && ctx.jdPick([], [], '2027-01-02') === null);
}
console.log('\n' + (fails.length ? 'FALLOS: ' + fails.length : 'TODO OK')); process.exit(fails.length ? 1 : 0);
