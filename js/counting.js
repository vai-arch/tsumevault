// TsumeVault — entrenar el conteo (docs/WORKPLAN_CONTEO.md). Tableros finales de partidas terminadas, divididos en
// zonas por el servidor (server/counting.py): se cuenta la diferencia de cabeza y la app corrige zona a zona.
// Fila propia en los pendientes de Review; el ejercicio va en su ventana, con su tablero. No usa el SM-2.
// L1–L5: contar un tablero terminado. L6 y L7: valorar a mitad de partida quién va ganando (cinco respuestas).
// Se carga tras board_core.js, board_style.js y my_games.js (psEl); usa dbQuery, lsGet, playSound… de la página.
const CT_PER_DAY = 3;                 // al día; lo que no se hace se acumula
const CT_LEVELS = 7;
const CT_STAGE = { 6: 150, 7: 100 };   // niveles de valorar: desde qué jugada
const CT_STAR_LAST = 10, CT_STAR_OK = 8;   // ★: 8 aciertos en las últimas 10 del nivel
const CT_PICK = { 1: 3, 2: 5 };       // niveles con zonas elegidas: cuántas
const CT_ZONE_MIN = 4, CT_ZONE_MAX = 30;   // tamaño de las zonas elegidas
const CT_ZONE_L3 = 3;                 // en L3 se marcan las de 3 puntos o más; los huecos de 1 o 2 empiezan a contar en L4
const CT_MARGINS_KEY = 'count_margins', CT_CUR_KEY = 'count_cur', CT_MARGINS_DEF = [0, 0, 2, 2, 2, 2, 2];
const CT_CUTS_KEY = 'count_cuts', CT_CUTS_DEF = [5, 15];   // igualada / por poco / claro
const CT_BANDS = [['−−', 'pierdo claro', 'arriesgar: invadir, complicar'], ['−', 'pierdo por poco', 'apretar, sin locuras'], ['=', 'igualada', 'buscar la jugada más grande'], ['+', 'gano por poco', 'jugar sólido'], ['++', 'gano claro', 'simplificar, no meterse en líos']];
const CT_TITLES = ['', '3 zonas marcadas', '5 zonas marcadas', 'Todas las zonas de 3 puntos o más, marcadas', 'Todas las zonas, sin marcar', 'Resultado final: zonas, prisioneros y komi', 'Valorar: ¿cómo vas? Jugada 150 en adelante', 'Valorar: ¿cómo vas? Jugada 100 en adelante'];

// ── Puras ──
// Las 8 simetrías del tablero: la misma partida puede salir girada.
function ctSym(p, k) {
  let x = p % 19, y = Math.floor(p / 19);
  if (k & 4) [x, y] = [y, x];
  if (k & 1) x = 18 - x;
  if (k & 2) y = 18 - y;
  return x + 19 * y;
}
// Recorrido: como las agujas del reloj, empezando arriba a la izquierda.
function ctOrder(zones) {
  const key = (z) => {
    const n = z.p.length, x = z.p.reduce((a, p) => a + p % 19, 0) / n - 9, y = z.p.reduce((a, p) => a + Math.floor(p / 19), 0) / n - 9;
    return (Math.atan2(y, x) + Math.PI * 2.75 + 1e-9) % (Math.PI * 2);
  };
  return zones.map(z => [key(z), z]).sort((a, b) => a[0] - b[0]).map(e => e[1]);
}
const ctUsable = (d) => d.zones.map((z, i) => i).filter(i => d.zones[i].v >= CT_ZONE_MIN && d.zones[i].v <= CT_ZONE_MAX);
function ctFits(d, level) {   // ¿sirve este tablero para el nivel?
  const n = CT_PICK[level];
  if (n) { const u = ctUsable(d); return u.length >= n && new Set(u.map(i => d.zones[i].c)).size === 2; }
  return d.zones.filter(z => z.v >= CT_ZONE_L3).length >= 4 && (level < 5 || !!d.exact);
}
function ctSelect(d, level, rnd) {   // zonas del ejercicio (índices), en L1 y L2 siempre de los dos colores; null = todas
  const n = CT_PICK[level];
  if (!n) return level === 3 ? d.zones.map((z, i) => i).filter(i => d.zones[i].v >= CT_ZONE_L3) : null;
  const u = ctUsable(d);
  for (let i = u.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [u[i], u[j]] = [u[j], u[i]]; }
  const sel = u.slice(0, n), c = d.zones[sel[0]].c;
  if (sel.every(i => d.zones[i].c === c)) sel[n - 1] = u.find(i => d.zones[i].c !== c);
  return sel;
}
// Lo que vale el ejercicio: {zones (giradas y en orden), steps: [{t, d, sum}], truth}. + = negras.
function ctExercise(d, level, sym, sel) {
  const turn = (a) => a.map(p => ctSym(p, sym));
  const zones = ctOrder((sel || d.zones.map((_, i) => i)).map(i => d.zones[i]).map(z => ({ c: z.c, v: z.v, p: turn(z.p), d: turn(z.d) })));
  const steps = []; let sum = 0;
  const add = (t, v) => { sum += v; steps.push({ t, d: v, sum }); };
  zones.forEach((z, i) => add(String(i + 1), z.c * z.v));
  if (level === 5) { add('pris.', d.caps[0] - d.caps[1]); add('komi', -d.komi); }
  const board = new Array(361).fill('.');
  for (let p = 0; p < 361; p++) board[ctSym(p, sym)] = d.board[p];
  return { zones, steps, truth: sum, board };
}
// Punto vacío de la zona más cercano a su centro: ahí va el número.
function ctLabelAt(z, board) {
  const free = z.p.filter(p => board[p] === '.'), use = free.length ? free : z.p;
  const mx = use.reduce((a, p) => a + p % 19, 0) / use.length, my = use.reduce((a, p) => a + Math.floor(p / 19), 0) / use.length;
  const far = (p) => Math.hypot(p % 19 - mx, Math.floor(p / 19) - my);
  return use.reduce((a, q) => far(a) <= far(q) ? a : q);
}
// log = filas en orden. Las respuestas a un tablero marcado como malo no cuentan.
function ctTries(log) {
  const bad = new Set(log.filter(r => r.kind === 'bad').map(r => (r.data || {}).try));
  return log.filter(r => r.kind === 'try' && !bad.has(r.uuid));
}
function ctLevel(log) { const l = log.filter(r => r.kind === 'level'); return l.length ? l[l.length - 1].level : 1; }
const ctDayNum = (day) => Math.round(Date.parse(day + 'T00:00:00Z') / 864e5);
function ctPending(log, today) {
  const first = log.find(r => r.kind === 'try'), n = ctTries(log).filter(r => !r.data.extra).length;   // los de más no adelantan los de mañana
  return first ? Math.max(0, (ctDayNum(today) - ctDayNum(first.day) + 1) * CT_PER_DAY - n) : CT_PER_DAY;
}
function ctStar(log) {   // la app sugiere subir; decide él
  const level = ctLevel(log), t = ctTries(log).filter(r => r.level === level).slice(-CT_STAR_LAST);
  return level < CT_LEVELS && t.length === CT_STAR_LAST && t.filter(r => r.data.ok).length >= CT_STAR_OK;
}
// Siguiente tablero: sin usar (los míos antes que los del archivo) y, si no quedan, el que lleve más tiempo sin salir.
// Desde L3, entre los que tienen menos zonas: primero los más limpios.
function ctPick(positions, log, level, rnd) {
  const bad = new Set(log.filter(r => r.kind === 'bad').map(r => r.position_id)), last = {};
  log.forEach((r, i) => { if (r.kind === 'try') last[r.position_id] = i; });
  const ok = positions.filter(p => !bad.has(p.id) && ctFits(p.data, level));
  if (!ok.length) return null;
  const fresh = ok.filter(p => !(p.id in last)), mine = fresh.filter(p => p.source !== 'archive'), all = mine.length ? mine : fresh;
  const pool = level < 3 ? all : [...all].sort((a, b) => a.data.zones.length - b.data.zones.length).slice(0, Math.max(3, Math.ceil(all.length / 3)));
  const p = pool.length ? pool[Math.floor(rnd() * pool.length)] : ok.reduce((a, b) => last[a.id] <= last[b.id] ? a : b);
  return { id: p.id, level, sym: Math.floor(rnd() * 8), sel: ctSelect(p.data, level, rnd) };
}
// ── Puras: valorar ──
function ctParseCuts(s) {
  const [a, b] = String(s || '').split(',').map(Number);
  return a > 0 && b > a && b <= 99 ? [a, b] : CT_CUTS_DEF.slice();
}
function ctBand(lead, cuts) {   // −2 (pierdo claro) … 2 (gano claro)
  const v = Math.abs(lead), b = v < cuts[0] ? 0 : v <= cuts[1] ? 1 : 2;
  return b && lead < 0 ? -b : b;
}
// Acierto: el escalón justo, o el de al lado si la ventaja está a 'margin' puntos o menos del corte.
function ctBandOk(ans, lead, cuts, margin) { return ans === ctBand(lead, cuts) || ans === ctBand(lead - margin, cuts) || ans === ctBand(lead + margin, cuts); }
const ctLead = (d, side) => side === 'B' ? d.lead : -d.lead;
// Se elige antes el escalón que la posición: si no, casi todas saldrían igualadas. En las del archivo, el lado es libre.
function ctPickJudge(positions, log, level, cuts, rnd) {
  const bad = new Set(log.filter(r => r.kind === 'bad').map(r => r.position_id)), last = {};
  log.forEach((r, i) => { if (r.kind === 'try') last[r.position_id] = i; });
  const ok = positions.filter(p => p.stage === CT_STAGE[level] && !bad.has(p.id));
  if (!ok.length) return null;
  const fresh = ok.filter(p => !(p.id in last)), pool = fresh.length ? fresh : [ok.reduce((a, b) => last[a.id] <= last[b.id] ? a : b)];
  const opts = pool.flatMap(p => (p.data.side ? [p.data.side] : ['B', 'W']).map(side => ({ p, side, band: ctBand(ctLead(p.data, side), cuts) })));
  const any = (a) => a[Math.floor(rnd() * a.length)], band = any([...new Set(opts.map(o => o.band))]);
  const inBand = opts.filter(o => o.band === band), mine = inBand.filter(o => o.p.source !== 'archive'), o = any(mine.length ? mine : inBand);
  return { id: o.p.id, level, sym: Math.floor(rnd() * 8), side: o.side };
}
function ctJudgeEx(d, sym, side) {
  const board = new Array(361).fill('.'), own = new Array(361).fill(0);
  for (let p = 0; p < 361; p++) { const q = ctSym(p, sym); board[q] = d.board[p]; own[q] = (d.own.charCodeAt(p) - 106) / 9; }
  return { board, own, last: d.last == null ? null : ctSym(d.last, sym), lead: ctLead(d, side) };
}
function ctParseMargins(s) {
  const v = String(s || '').split(',').map(Number);
  return CT_MARGINS_DEF.map((d, i) => String(s || '').split(',')[i] && v[i] >= 0 && v[i] <= 99 ? v[i] : d);
}
const ctNum = (v) => String(Math.round(Math.abs(v) * 10) / 10);
const ctSigned = (v) => (v < 0 ? '−' : '') + ctNum(v);
const ctWho = (v) => v === 0 ? '0' : `${v > 0 ? '●' : '○'} +${ctNum(v)}`;
function ctStats(log, level) {
  const t = ctTries(log).filter(r => r.level === level), l = t.slice(-20);
  if (!t.length) return null;
  const avg = (f) => l.reduce((a, r) => a + f(r.data), 0) / l.length;
  return { n: t.length, last: l.length, ok: l.filter(r => r.data.ok).length, dev: avg(d => Math.abs(d.ans - d.truth)), secs: avg(d => d.ms) / 1000, devs: t.slice(-30).map(r => ({ v: Math.abs(r.data.ans - r.data.truth), ok: r.data.ok, day: r.day })) };
}

// ── BD y sincronización (tablas count_positions y count_log, creadas en la página) ──
const CT_LOG_COLS = ['uuid', 'at', 'day', 'kind', 'position_id', 'level', 'data'];
function ctLog() { return dbQuery(`SELECT ${CT_LOG_COLS.join(', ')} FROM count_log ORDER BY at, rowid`, []).map(r => ({ ...r, data: r.data ? JSON.parse(r.data) : null })); }
function ctJudges() { return dbQuery('SELECT id, stage, source, data FROM count_judge', []).map(r => ({ ...r, data: JSON.parse(r.data) })); }
function ctPositions() { return dbQuery('SELECT id, source, data FROM count_positions', []).map(r => ({ ...r, data: JSON.parse(r.data) })); }
function ctAdd(kind, level, position_id, data) {
  const uuid = makeUUID();
  dbExec(`INSERT INTO count_log (${CT_LOG_COLS.join(', ')}, synced) VALUES (?,?,?,?,?,?,?,0)`,
    [uuid, new Date().toISOString(), localDateStr(), kind, position_id, level, data ? JSON.stringify(data) : null]);
  scheduleSaveDB(); tryAutoSync(true).catch(() => { });
  return uuid;
}
async function syncCounting(cursorUpdates) {
  const T0 = '1970-01-01T00:00:00Z', has = (sql) => (dbQueryOne(sql, [])?.c || 0) > 0;
  const since = has('SELECT COUNT(*) AS c FROM count_positions') ? (getSyncMeta('last_count_pos_sync') || T0) : T0;
  const logSince = has('SELECT COUNT(*) AS c FROM count_log WHERE synced=1') ? (getSyncMeta('last_count_log_sync') || T0) : T0;
  const jSince = has('SELECT COUNT(*) AS c FROM count_judge') ? (getSyncMeta('last_count_judge_sync') || T0) : T0;
  const r = await syncFetch(`/sync/counting/pull?since=${encodeURIComponent(since)}&judge_since=${encodeURIComponent(jSince)}&log_since=${encodeURIComponent(logSince)}`, { signal: AbortSignal.timeout(20000) });
  if (!r.ok) return;   // servidor antiguo
  const d = await r.json();
  let c1 = since, c2 = logSince, c3 = jSince;
  for (const p of d.positions || []) { if (p.server_at > c1) c1 = p.server_at; dbExec('INSERT OR REPLACE INTO count_positions (id, source, data) VALUES (?,?,?)', [p.id, p.source, p.data]); }
  for (const p of d.judge || []) { if (p.server_at > c3) c3 = p.server_at; dbExec('INSERT OR REPLACE INTO count_judge (id, stage, source, data) VALUES (?,?,?,?)', [p.id, p.stage, p.source, p.data]); }
  for (const l of d.log || []) { if (l.server_at > c2) c2 = l.server_at; dbExec(`INSERT OR IGNORE INTO count_log (${CT_LOG_COLS.join(', ')}, synced) VALUES (?,?,?,?,?,?,?,1)`, CT_LOG_COLS.map(c => l[c])); }   // solo se añade
  const pend = dbQuery(`SELECT ${CT_LOG_COLS.join(', ')} FROM count_log WHERE synced=0`, []);
  if (pend.length) {
    const p = await syncFetch('/sync/counting/push', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ log: pend }), signal: AbortSignal.timeout(15000) });
    if (p.ok) for (const l of pend) dbExec('UPDATE count_log SET synced=1 WHERE uuid=?', [l.uuid]);
  }
  if (c1 > since) cursorUpdates['last_count_pos_sync'] = c1;
  if (c3 > jSince) cursorUpdates['last_count_judge_sync'] = c3;
  if (c2 > logSince) cursorUpdates['last_count_log_sync'] = c2;
}

// ── Fila en Review ──
let ctFold = false;   // evolución desplegada (solo de sesión)
function ctRow(box) {   // la llama renderGlobalPending con la rejilla nombre · nivel · ▶ · pendientes
  let log;
  try { if (!dbQueryOne('SELECT 1 AS x FROM count_positions LIMIT 1', [])) return; log = ctLog(); } catch (e) { return; }
  const n = ctPending(log, localDateStr()), level = ctLevel(log);
  box.appendChild(psEl('div', 'grid-column:1/-1;border-top:1px solid var(--border);margin:3px 0;'));
  const name = psEl('span', `color:${ctFold ? 'var(--gold)' : 'var(--dim)'};cursor:pointer;`, 'counting');
  name.id = 'ct-name'; name.title = 'Entrenar el conteo. Toca para ver la evolución y cambiar de nivel';
  name.onclick = () => { ctFold = !ctFold; renderGlobalPending(); };
  const lv = psEl('span', 'grid-column:2;text-align:right;color:var(--dim);', 'L' + level); lv.title = CT_TITLES[level];
  box.append(name, lv);
  if (ctStar(log)) {
    const s = psEl('button', 'grid-column:3;background:transparent;border:1px solid var(--gold-dim);color:var(--gold);cursor:pointer;font-size:11px;line-height:1;padding:2px 6px;border-radius:2px;', '★');
    s.id = 'ct-star'; s.title = `${CT_STAR_OK} aciertos en las últimas ${CT_STAR_LAST}. Toca para subir a L${level + 1}: ${CT_TITLES[level + 1]}`;
    s.onclick = () => { if (confirm(`¿Subir a L${level + 1}?\n${CT_TITLES[level + 1]}`)) ctSetLevel(level + 1); };
    box.appendChild(s);
  }
  const c = psEl('span', `grid-column:4;text-align:right;color:${n ? 'var(--gold)' : 'var(--ok-bright)'};cursor:pointer;`, n ? n + ' pending' : '✓ done');
  c.id = 'ct-count'; c.title = n ? 'Empezar' : 'Hacer más hoy: cuentan para la ★ y la evolución, y mañana vuelven a ser los de siempre'; c.onclick = ctStart;
  box.appendChild(c);
  if (ctFold) box.appendChild(ctFoldBox(log, level));
}
function ctSetLevel(level) { ctAdd('level', level, null, null); renderGlobalPending(); }
function ctFoldBox(log, level) {
  const box = psEl('div', 'grid-column:1/-1;padding:4px 0 2px;color:var(--dim);'); box.id = 'ct-fold';
  const bar = psEl('div', 'display:flex;gap:4px;margin-bottom:6px;');
  for (let l = 1; l <= CT_LEVELS; l++) {
    const b = psEl('button', 'flex:1;padding:4px 0;font-size:11px;', 'L' + l); b.className = 'ctrl-btn' + (l === level ? ' active' : ''); b.title = CT_TITLES[l];
    if (l !== level) b.onclick = () => ctSetLevel(l);
    bar.appendChild(b);
  }
  box.appendChild(bar);
  const s = ctStats(log, level);
  if (!s) { box.appendChild(psEl('div', 'color:var(--dim2);', CT_TITLES[level])); return box; }
  const line = psEl('div', 'display:flex;justify-content:space-between;', null);
  const put = (t, title) => { const e = psEl('span', null, t); e.title = title; line.appendChild(e); };
  put(`✓ ${s.ok}/${s.last}`, `Aciertos en las últimas ${s.last} de L${level} (${s.n} en total)`);
  put(`± ${ctNum(s.dev)}`, `${CT_STAGE[level] ? 'Escalones' : 'Puntos'} que te desvías, de media, en esas mismas`);
  put(`${Math.round(s.secs)} s`, 'Tiempo medio por tablero');
  box.appendChild(line);
  const max = Math.max(CT_STAGE[level] ? 2 : 5, ...s.devs.map(d => d.v)), g = psEl('div', 'display:flex;align-items:flex-end;gap:2px;height:34px;margin-top:6px;');
  g.title = `Desvío de cada tablero (últimos ${s.devs.length}); verde = acierto`;
  for (const d of s.devs) g.appendChild(psEl('div', `flex:0 1 10px;height:${Math.max(2, Math.round(34 * d.v / max))}px;background:${d.ok ? 'var(--ok)' : 'var(--accent)'};`));
  box.appendChild(g);
  return box;
}

// ── Ejercicio ──
// {cur, ex, num, half, col, shown, done, tryId, t0, ms, board}; null = cerrado
let ctSt = null;
function ctStart() {
  if (ctSt) return;
  ctBuild();
  ctSt = { done: 0, extra: ctPending(ctLog(), localDateStr()) === 0 };   // extra: ya están los de hoy; se sigue hasta salir
  window.addEventListener('keydown', ctKey, true);
  document.addEventListener('visibilitychange', ctClock);
  window.addEventListener('resize', ctDraw);
  ctLoad();
}
function ctClose() {
  if (!ctSt) return;
  ctSt = null;
  window.removeEventListener('keydown', ctKey, true);
  document.removeEventListener('visibilitychange', ctClock);
  window.removeEventListener('resize', ctDraw);
  document.getElementById('ct-overlay').remove();
  renderGlobalPending();
}
function ctClock() {   // el tiempo no corre con la app en segundo plano
  if (!ctSt || ctSt.shown) return;
  if (document.hidden) { ctSt.ms += Date.now() - ctSt.t0; ctSt.t0 = null; } else if (ctSt.t0 == null) ctSt.t0 = Date.now();
}
function ctBuild() {
  const o = psEl('div', 'position:fixed;inset:0;isolation:isolate;z-index:1300;background:var(--bg);display:flex;flex-direction:column;align-items:center;overflow:auto;padding:6px 8px 12px;');
  o.id = 'ct-overlay';
  o.innerHTML = `<div style="width:100%;max-width:620px;display:flex;align-items:center;gap:10px;font-family:var(--mono);font-size:12px;color:var(--dim);padding:2px 2px 6px;">
      <span id="ct-head"></span><span id="ct-info" style="margin:0 auto;color:var(--text);"></span><span id="ct-pos"></span>
      <button id="ct-close" title="Salir (el tablero te espera)" style="background:transparent;border:none;color:var(--dim);font-size:18px;cursor:pointer;line-height:1;padding:4px 6px;">✕</button></div>
    <div id="ct-board"></div>
    <div id="ct-res" style="font-family:var(--mono);text-align:center;min-height:44px;padding:8px 4px;width:100%;max-width:620px;"></div>
    <div id="ct-in" style="width:100%;max-width:420px;"></div>
    <div id="ct-out" style="width:100%;max-width:420px;display:none;grid-template-columns:1fr 3fr;gap:6px;"></div>`;
  document.body.appendChild(o);
  const btn = (id, t, title, fn, css) => { const b = psEl('button', 'height:42px;font-size:17px;padding:0;' + (css || ''), t); b.className = 'ctrl-btn'; b.id = id; b.title = title; b.onclick = fn; return b; };
  const pad = psEl('div', 'display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:6px;');
  for (const k of ['1', '2', '3', '4', '5', '⌫', '6', '7', '8', '9', '0', '✓']) pad.appendChild(btn('ct-k' + k, k, k === '✓' ? 'Comprobar' : k === '⌫' ? 'Borrar' : '', () => ctInput(k), k === '✓' ? 'color:var(--ok-bright);' : ''));
  const who = psEl('div', 'display:flex;gap:6px;margin-top:6px;');
  who.append(btn('ct-b', '●', 'Ganan negras', () => ctInput('b'), 'flex:1;'), btn('ct-h', '½', 'Medio punto', () => ctInput('h'), 'flex:1;'), btn('ct-w', '○', 'Ganan blancas', () => ctInput('w'), 'flex:1;'));
  const bands = psEl('div', 'display:none;gap:6px;'); bands.id = 'ct-bands';
  CT_BANDS.forEach((b, i) => bands.appendChild(btn('ct-j' + (i - 2), b[0], b[1][0].toUpperCase() + b[1].slice(1), () => ctJudge(i - 2), 'flex:1;height:52px;')));
  const num = psEl('div'); num.id = 'ct-num'; num.append(pad, who);
  document.getElementById('ct-in').append(num, bands);
  document.getElementById('ct-out').append(btn('ct-bad', '✕', 'Este tablero está mal contado: quitarlo (no cuenta)', ctBad, 'color:var(--dim);'), btn('ct-next', '→', '', ctNext));
  document.getElementById('ct-close').onclick = ctClose;
}
function ctLoad() {   // el tablero a medias, si lo hay; si no, uno nuevo
  const log = ctLog(), level = ctLevel(log), judge = !!CT_STAGE[level], pos = judge ? ctJudges() : ctPositions(), cuts = ctParseCuts(lsGet(CT_CUTS_KEY));
  let cur = null;
  try { cur = JSON.parse(lsGet(CT_CUR_KEY) || 'null'); } catch (e) { }
  if (!cur || cur.level !== level || !pos.some(p => p.id === cur.id)) cur = judge ? ctPickJudge(pos, log, level, cuts, Math.random) : ctPick(pos, log, level, Math.random);
  if (!cur) { ctClose(); alert(`No hay tableros para L${level} todavía. El servidor los va preparando.`); return; }
  lsSet(CT_CUR_KEY, JSON.stringify(cur));
  const d = pos.find(p => p.id === cur.id).data;
  Object.assign(ctSt, { cur, d, judge, cuts, map: true, ex: judge ? ctJudgeEx(d, cur.sym, cur.side) : ctExercise(d, level, cur.sym, cur.sel), num: '', half: false, col: 0, shown: false, tryId: null, ms: 0, t0: document.hidden ? null : Date.now(), left: ctPending(log, localDateStr()) });
  document.getElementById('ct-head').textContent = 'L' + level;
  document.getElementById('ct-head').title = CT_TITLES[level];
  document.getElementById('ct-pos').textContent = ctSt.extra ? `+${ctSt.done + 1}` : `${ctSt.done + 1}/${ctSt.done + Math.max(1, ctSt.left)}`;
  const info = document.getElementById('ct-info');
  info.textContent = level === 5 ? `●${d.caps[0]} ○${d.caps[1]} · komi ${d.komi}` : ''; info.title = level === 5 ? 'Prisioneros que ha hecho cada uno (las piedras muertas del tablero van aparte) y komi' : '';
  document.getElementById('ct-h').style.display = level === 5 ? '' : 'none';
  document.getElementById('ct-num').style.display = judge ? 'none' : ''; document.getElementById('ct-bands').style.display = judge ? 'flex' : 'none';
  ctDraw(); ctShow();
}
function ctDraw() {
  const st = ctSt, el = document.getElementById('ct-board'); el.innerHTML = '';
  const w = Math.max(240, Math.min(window.innerWidth - 16, window.innerHeight - 240, 620));
  const b = new WGo.Board(el, { size: 19, width: w, background: currentBoardBg, stoneHandler: buildStoneHandler(currentStoneSet) });
  el.style.width = w + 'px'; bsStyleBoard(b);
  const objs = []; st.ex.board.forEach((s, p) => { if (s !== '.') objs.push({ x: p % 19, y: Math.floor(p / 19), c: s === 'b' ? WGo.B : WGo.W }); });
  b.addObject(objs);
  st.board = b;
  if (st.judge) { ctDrawJudge(b); return; }
  const level = st.cur.level, marked = level < 4 || st.shown;
  if (marked) b.addCustomObject({
    grid: { draw: function (_a, bd) {
      for (const z of st.ex.zones) { this.fillStyle = z.c > 0 ? 'rgba(10,80,240,.62)' : 'rgba(215,40,45,.55)'; for (const p of z.p) this.fillRect(bd.getX(p % 19) - bd.fieldWidth / 2, bd.getY(Math.floor(p / 19)) - bd.fieldHeight / 2, bd.fieldWidth, bd.fieldHeight); }
    } }
  });
  // números y cruces: objetos normales (en addCustomObject la capa de piedras los tapa)
  const put = (p, draw) => b.addObject({ x: p % 19, y: Math.floor(p / 19), type: { stone: { draw: function (a, bd) { draw.call(this, bd.getX(a.x), bd.getY(a.y), bd.stoneRadius); } } } });
  if (marked) st.ex.zones.forEach((z, i) => {
    if (st.shown) for (const p of z.d) put(p, function (x, y, r) { const k = r * 0.45; this.strokeStyle = '#e0442a'; this.lineWidth = Math.max(1.5, r / 6); this.beginPath(); this.moveTo(x - k, y - k); this.lineTo(x + k, y + k); this.moveTo(x + k, y - k); this.lineTo(x - k, y + k); this.stroke(); });
    put(ctLabelAt(z, st.ex.board), function (x, y, r) {
      const t = String(st.shown ? z.v : i + 1);   // solo la cifra, con borde: dentro de un círculo parecía una piedra
      this.font = `700 ${Math.round(r * (t.length > 1 ? 1.35 : 1.6))}px sans-serif`; this.textAlign = 'center'; this.textBaseline = 'middle'; this.lineJoin = 'round';
      this.strokeStyle = z.c > 0 ? '#0b3f7d' : '#8a1c1c'; this.lineWidth = r * 0.4; this.strokeText(t, x, y + r * 0.08);
      this.fillStyle = '#fff'; this.fillText(t, x, y + r * 0.08);
    });
  });
}
// Valorar: la última jugada y, al corregir, el mapa de KataGo (de quién acaba siendo cada punto). Tocar el tablero lo quita y lo pone.
function ctDrawJudge(b) {
  const st = ctSt, ex = st.ex;
  if (ex.last != null && ex.board[ex.last] !== '.') b.addObject({ x: ex.last % 19, y: Math.floor(ex.last / 19), type: 'CR' });
  if (!st.shown) return;
  b.addEventListener('click', () => { if (ctSt === st) { st.map = !st.map; ctDraw(); } });
  if (!st.map) return;
  b.addCustomObject({ grid: { draw: function (_a, bd) {
    ex.own.forEach((v, p) => { if (Math.abs(v) < 0.2) return; this.fillStyle = v > 0 ? `rgba(10,80,240,${0.68 * Math.abs(v)})` : `rgba(215,40,45,${0.62 * Math.abs(v)})`; this.fillRect(bd.getX(p % 19) - bd.fieldWidth / 2, bd.getY(Math.floor(p / 19)) - bd.fieldHeight / 2, bd.fieldWidth, bd.fieldHeight); });
  } } });
  ex.board.forEach((s, p) => { if (s !== '.' && ex.own[p] * (s === 'b' ? 1 : -1) < -0.5) b.addObject({ x: p % 19, y: Math.floor(p / 19), type: 'MA', c: '#e0442a', lineWidth: 2 }); });
}
function ctJudge(ans) {
  const st = ctSt; if (!st || st.shown || !st.judge) return;
  ctFinish(ans, ctBand(st.ex.lead, st.cuts), ctBandOk(ans, st.ex.lead, st.cuts, ctMargin()), { side: st.cur.side, lead: st.ex.lead });
}
function ctShowJudge(res) {
  const st = ctSt, me = st.cur.side === 'B' ? '●' : '○';
  if (!st.shown) {
    const l = psEl('div', 'font-size:12px;color:var(--dim);margin-top:4px;', `mueve ${st.d.play === 'B' ? '●' : '○'} · komi ${st.d.komi} · pris. ●${st.d.caps[0]} ○${st.d.caps[1]}`); l.title = 'Quién mueve, komi y prisioneros que ha hecho cada uno';
    res.append(psEl('div', 'font-size:17px;color:var(--text);', 'eres ' + me), l); return;
  }
  const b = CT_BANDS[st.truth + 2], off = Math.abs(st.ans - st.truth), v = st.ex.lead;
  res.append(psEl('div', `font-size:17px;color:${st.ok ? 'var(--ok-bright)' : 'var(--accent)'};`, `${st.ok ? '✓' : '✗'} ${b[1]} · ${v < 0 ? '−' : '+'}${ctNum(v)}`),
    psEl('div', 'font-size:13px;color:var(--text);margin-top:4px;', b[2]));
  if (off) res.append(psEl('div', 'font-size:12px;color:var(--dim);margin-top:2px;', `dijiste: ${CT_BANDS[st.ans + 2][1]}${st.ok ? ' (en el límite)' : ''}`));
}
const ctMargin = () => ctParseMargins(lsGet(CT_MARGINS_KEY))[ctSt.cur.level - 1];
function ctAnswer() { return ctSt.num === '' && !ctSt.half ? null : (Number(ctSt.num || 0) + (ctSt.half ? 0.5 : 0)) * (ctSt.col || 1); }
function ctShow(msg) {
  const st = ctSt, res = document.getElementById('ct-res'); res.textContent = '';
  document.getElementById('ct-in').style.display = st.shown ? 'none' : '';
  document.getElementById('ct-out').style.display = st.shown ? 'grid' : 'none';
  for (const [id, on] of [['ct-b', st.col > 0], ['ct-w', st.col < 0], ['ct-h', st.half]]) document.getElementById(id).classList.toggle('active', !!on);
  if (st.judge) { ctShowJudge(res); ctNextBtn(); return; }
  if (!st.shown) { res.appendChild(psEl('div', `font-size:20px;color:${msg ? 'var(--gold)' : 'var(--text)'};`, msg || ((st.col ? (st.col > 0 ? '● +' : '○ +') : '') + (st.num || (st.half ? '0' : '')) + (st.half ? '.5' : '')) || '\u00a0')); return; }
  const off = Math.abs(st.ans - st.ex.truth);
  const line = psEl('div', `font-size:17px;color:${st.ok ? 'var(--ok-bright)' : 'var(--accent)'};`, `${st.ok ? '✓' : '✗'} ${ctWho(st.ex.truth)}${off ? ' · te has ido por ' + ctNum(off) : ''}`);
  const steps = psEl('div', 'font-size:12px;color:var(--dim);line-height:1.7;margin-top:2px;'); steps.id = 'ct-steps'; steps.title = 'Lo que vale cada zona y lo que debías llevar';
  st.ex.steps.forEach((s, i) => {
    const e = psEl('span', 'display:inline-block;margin:0 6px;', `${s.t.length > 2 ? s.t + ' ' : ''}${s.d < 0 ? '−' : '+'}${ctNum(s.d)} → `);
    e.appendChild(psEl('b', 'color:var(--text);font-weight:600;', ctSigned(s.sum))); steps.append(e);
  });
  res.append(line, steps); ctNextBtn();
}
function ctNextBtn() {
  const last = !ctSt.extra && ctSt.left <= 1, nx = document.getElementById('ct-next'); nx.textContent = last ? '✔' : '→'; nx.title = last ? 'Terminar' : 'Siguiente tablero';
}
function ctInput(k) {
  const st = ctSt; if (!st || st.shown || st.judge) return;
  if (k === '✓') { ctCheck(); return; }
  if (k === '⌫') { if (st.half) st.half = false; else st.num = st.num.slice(0, -1); }
  else if (k === 'b') st.col = 1; else if (k === 'w') st.col = -1;
  else if (k === 'h') st.half = !st.half && st.cur.level === 5;
  else if (st.num.length < 3) st.num = String(Number(st.num + k));
  ctShow();
}
function ctCheck() {
  const st = ctSt, ans = ctAnswer();
  if (ans == null) { ctShow('falta el número'); return; }
  if (!st.col && ans !== 0) { ctShow('● o ○'); return; }
  ctFinish(ans === 0 ? 0 : ans, st.ex.truth, Math.abs(ans - st.ex.truth) <= ctMargin() + 1e-9, { sel: st.cur.sel });
}
function ctFinish(ans, truth, ok, more) {   // guarda la respuesta y corrige
  const st = ctSt;
  if (st.t0 != null) st.ms += Date.now() - st.t0;
  Object.assign(st, { ans, truth, ok, shown: true, t0: null });
  st.tryId = ctAdd('try', st.cur.level, st.cur.id, { sym: st.cur.sym, ans, truth, ok, ms: st.ms, ...(st.extra ? { extra: true } : {}), ...more });
  lsSet(CT_CUR_KEY, '');
  playSound(st.ok ? 'right' : 'wrong');
  ctDraw(); ctShow();
}
function ctNext() {
  const st = ctSt; if (!st || !st.shown) return;
  if (!st.extra && st.left <= 1) { ctClose(); return; }
  st.done++; ctLoad();
}
function ctBad() {
  const st = ctSt; if (!st || !st.shown || !confirm(`${st.judge ? '¿Está mal valorada esta posición?' : '¿Está mal contado este tablero?'}\nSe quita y no cuenta como respuesta.`)) return;
  ctAdd('bad', st.cur.level, st.cur.id, { try: st.tryId });
  ctLoad();
}
function ctKey(e) {   // teclado del PC; nada llega a los atajos de la página
  if (!ctSt || e.ctrlKey || e.metaKey || e.altKey) return;
  e.stopImmediatePropagation();
  const k = e.key;
  if (k === 'Tab') return;
  e.preventDefault();
  if (k === 'Escape') ctClose();
  else if (k === 'Enter' || k === ' ') { if (ctSt.shown) ctNext(); else if (!ctSt.judge) ctCheck(); }
  else if (ctSt.judge) { if (/^[1-5]$/.test(k)) ctJudge(Number(k) - 3); }
  else if (/^\d$/.test(k)) ctInput(k);
  else if (k === 'Backspace') ctInput('⌫');
  else if (k === '+' || k === 'n' || k === 'b') ctInput('b');
  else if (k === '-' || k === 'w') ctInput('w');
  else if (k === '.' || k === ',') ctInput('h');
}
