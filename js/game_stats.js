// TsumeVault — estadísticas de mis partidas (docs/WORKPLAN_PARTIDAS.md, sección 10): el bloque «Rendimiento»
// de las páginas de Play (IA, Fox…). Medias de las últimas 10 partidas frente a las 10 anteriores, o la
// evolución en una gráfica. Los números que dependen del análisis los calcula el servidor (tabla
// game_metrics) a partir del análisis del PC. Se carga tras review_mistakes.js.

const GS_KEY = 'play_stats_rend';   // { view: 'avg'|'chart', metric, filter, closed }
const GS_N = 10;                    // partidas de cada media
const GS_MIN_MOVES = 50;            // las más cortas no cuentan
const GS_MIN_PHASE = 10;            // jugadas mías para que una fase cuente en una partida
const GS_MIN_CLEAR = 5;             // partidas en cada lado para decir si un cambio es claro
// better: 1 = mejor cuanto más alto, -1 = cuanto más bajo, 0 = ni una cosa ni la otra (sin color).
const GS_METRICS = [
  { id: 'acc', label: 'Accuracy', better: 1, dec: 1, tip: 'Nota general de 0 a 100, con la fórmula de KaTrain: pesan más las jugadas difíciles' },
  { id: 'l0', label: 'Pérdida en apertura', better: -1, dec: 2, tip: 'Puntos perdidos por jugada, hasta la 50' },
  { id: 'l1', label: 'Pérdida en medio juego', better: -1, dec: 2, tip: 'Puntos perdidos por jugada, de la 51 a la 144' },
  { id: 'l2', label: 'Pérdida en el final', better: -1, dec: 2, tip: 'Puntos perdidos por jugada, desde la 145' },
  { id: 'bl', label: 'Errores graves por 100', better: -1, dec: 1, tip: 'De cada 100 jugadas mías, cuántas pierden 12 puntos o más' },
  { id: 's', label: 'Segundos por jugada', better: 0, dec: 1, tip: '' },
];
const GS_FILTERS = [['all', 'Todas'], ['even', 'Igualadas'], ['hc', 'Handicap']];

function gsPrefs() {
  let p = {}; try { p = JSON.parse(lsGet(GS_KEY)) || {}; } catch (e) { }
  return { view: p.view === 'chart' ? 'chart' : 'avg', metric: GS_METRICS.some(m => m.id === p.metric) ? p.metric : 'acc', filter: GS_FILTERS.some(f => f[0] === p.filter) ? p.filter : 'all', closed: !!p.closed };
}
function gsSetPrefs(x) { lsSet(GS_KEY, JSON.stringify(Object.assign(gsPrefs(), x))); }

// ── Cálculos (puros) ──
// m = números del servidor ({n, acc, loss, cnt, bl}) o null; secs = segundos por jugada o null.
function gsEntry(id, at, hc, moves, m, secs) {
  const ph = (k) => m && m.cnt[k] >= GS_MIN_PHASE ? m.loss[k] : null;
  return { id, at, even: Math.abs(hc || 0) <= 1, moves, pc: !!m, acc: m ? m.acc : null, l0: ph(0), l1: ph(1), l2: ph(2), bl: m ? 100 * m.bl / m.n : null, s: secs > 0 ? secs : null };   // handicap 1 = sin piedras
}
const gsSgfMoves = (sgf) => (String(sgf || '').match(/;[BW]\[/g) || []).length;
// Contra otra persona en el mismo tablero no hay un color mío: no cuentan.
function gsFromAi(games, metrics) {
  return games.filter(g => !aiIsHumanLevel(g.ai_level)).map(g => {
    const t = tcSgfSummary(g.sgf, g.my_color).avgMs;
    return gsEntry(g.uuid, g.played_at, g.handicap, gsSgfMoves(g.sgf), metrics[g.uuid] || null, t == null ? null : t / 1000);
  });
}
// Fox solo da la duración total: entre todas las jugadas, las de los dos.
function gsFromServer(games, metrics) {
  return games.map(g => gsEntry(g.id, g.played_at, g.handicap, g.moves, metrics[g.id] || null, g.duration_s && g.moves ? g.duration_s / g.moves : null));
}
// Las que cuentan, de la más antigua a la más reciente.
function gsPick(entries, filter) {
  return entries.filter(e => e.moves >= GS_MIN_MOVES && (filter === 'all' || e.even === (filter === 'even'))).sort((a, b) => a.at < b.at ? -1 : a.at > b.at ? 1 : 0);
}
const gsMean = (v) => v.reduce((a, b) => a + b, 0) / v.length;
// Últimas GS_N con ese dato frente a las GS_N anteriores. clear: el cambio supera dos veces el error típico de
// la diferencia, es decir, es mayor de lo que suelen moverse dos medias de mis partidas por casualidad.
function gsCompare(list, id) {
  const v = list.map(e => e[id]).filter(x => x != null), a = v.slice(-GS_N), b = v.slice(0, -GS_N).slice(-GS_N);
  const out = { n: a.length, avg: a.length ? gsMean(a) : null, n0: b.length, avg0: b.length ? gsMean(b) : null, diff: null, clear: false };
  if (!a.length || !b.length) return out;
  out.diff = out.avg - out.avg0;
  if (a.length < GS_MIN_CLEAR || b.length < GS_MIN_CLEAR) return out;
  const sq = (x) => { const m = gsMean(x); return x.reduce((s, y) => s + (y - m) ** 2, 0) / (x.length - 1) / x.length; };
  out.clear = Math.abs(out.diff) > 2 * Math.sqrt(sq(a) + sq(b));
  return out;
}
// Puntos de la gráfica: {e, v, avg}; avg = media de las últimas GS_N hasta ahí (desde la quinta).
function gsSeries(list, id) {
  const p = list.filter(e => e[id] != null).map(e => ({ e, v: e[id], avg: null }));
  p.forEach((x, i) => { if (i + 1 >= GS_MIN_CLEAR) x.avg = gsMean(p.slice(Math.max(0, i + 1 - GS_N), i + 1).map(y => y.v)); });
  return p;
}
function gsFmt(v, dec) { return v == null ? '–' : v.toFixed(dec); }
// Divisiones redondas del eje: [mínimo, …, máximo] que abarcan los valores.
function gsTicks(lo, hi) {
  if (!(hi > lo)) { lo -= 1; hi += 1; }
  const raw = (hi - lo) / 4, mag = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map(k => k * mag).find(s => s >= raw);
  const out = []; for (let k = Math.floor(lo / step + 1e-9); k * step < hi + step - 1e-9; k++) out.push(Math.round(k * step * 1e6) / 1e6);
  return out;
}

// ── BD y sincronización (tabla game_metrics, creada en la página). Solo bajan. ──
function localMetrics() {
  const out = {};
  for (const r of dbQuery('SELECT id, data FROM game_metrics', [])) { try { out[r.id] = JSON.parse(r.data); } catch (e) { } }
  return out;
}
async function syncGameMetrics(cursorUpdates) {
  const have = (dbQueryOne('SELECT COUNT(*) AS c FROM game_metrics', [])?.c || 0) > 0;
  const last = have ? (getSyncMeta('last_game_metrics_sync') || '1970-01-01T00:00:00Z') : '1970-01-01T00:00:00Z';
  const r = await syncFetch(`/sync/game_metrics/pull?since=${encodeURIComponent(last)}`, { signal: AbortSignal.timeout(15000) });
  if (!r.ok) return;   // servidor antiguo
  let cursor = last;
  for (const g of ((await r.json()).game_metrics || [])) {
    if (g.server_at > cursor) cursor = g.server_at;
    dbExec('INSERT OR REPLACE INTO game_metrics (id, data) VALUES (?,?)', [g.id, g.data]);
  }
  if (cursor > last) cursorUpdates['last_game_metrics_sync'] = cursor;
}
// Con la ventana abierta, los números de las partidas que el PC va analizando llegan solos: al abrirla, al
// cambiar de página y cada minuto, sin esperar a una sincronización completa. Solo repinta si hay algo nuevo.
const GS_POLL_MS = 60000;
let gsTimer = null, gsBusy = false;
async function gsRefresh() {
  if (gsTimer) { clearTimeout(gsTimer); gsTimer = null; }
  if (!playStatsOpen() || !db) return;
  gsTimer = setTimeout(gsRefresh, GS_POLL_MS);
  if (gsBusy || syncInProgress || document.visibilityState === 'hidden') return;   // la sincronización ya los trae
  gsBusy = true;
  try {
    const cu = {}; await syncGameMetrics(cu);
    if (!cu.last_game_metrics_sync) return;
    setSyncMeta('last_game_metrics_sync', cu.last_game_metrics_sync); scheduleSaveDB();
    if (playStatsOpen()) { renderPlayStats(); aiStatsFetchStatus(); }   // y los ✓✓ del histórico
  } catch (e) { } finally { gsBusy = false; }   // sin conexión: se ve lo guardado
}

// ── Pintura ──
// entries: gsFromAi / gsFromServer; cards: fichas del histórico (para abrir una partida); shared: los segundos son de los dos.
function gsRender(body, entries, cards, shared) {
  const box = psEl('details', 'margin-top:16px;'); box.id = 'gs-box'; box.open = !gsPrefs().closed;
  box.appendChild(psEl('summary', 'cursor:pointer;font-family:var(--mono);font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--dim);user-select:none;', 'Rendimiento'));
  box.addEventListener('toggle', () => { if (gsPrefs().closed === box.open) gsSetPrefs({ closed: !box.open }); if (box.open) paint(); });   // al abrirlo ya tiene ancho: la gráfica se ajusta
  const inner = psEl('div', 'margin-top:8px;font-family:var(--mono);font-size:11px;color:var(--text);'); box.appendChild(inner);
  let sel = null;   // partida tocada en la gráfica
  const set = (x) => { gsSetPrefs(x); sel = null; paint(); };
  const paint = () => {
    const p = gsPrefs(), list = gsPick(entries, p.filter);
    inner.textContent = '';
    const bar = psEl('div', 'display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:8px;');
    for (const [id, label] of GS_FILTERS) { const b = psEl('button', null, label); b.className = 'ctrl-btn' + (p.filter === id ? ' active' : ''); b.addEventListener('click', () => set({ filter: id })); bar.appendChild(b); }
    bar.appendChild(psEl('span', 'flex:1;'));
    const v = psEl('button', null, p.view === 'avg' ? 'Gráfica' : 'Medias'); v.className = 'ctrl-btn'; v.id = 'gs-view'; v.title = p.view === 'avg' ? 'Ver la evolución en una gráfica' : 'Ver las medias';
    v.addEventListener('click', () => set({ view: p.view === 'avg' ? 'chart' : 'avg' })); bar.appendChild(v);
    inner.appendChild(bar);
    if (p.view === 'avg') gsPaintAvg(inner, list, shared, (id) => set({ view: 'chart', metric: id }));
    else gsPaintChart(inner, list, shared, p.metric, sel, (id) => set({ metric: id }), (e) => { sel = e.id; paint(); }, (id) => { const c = cards.find(x => x.id === id); if (c) mgReview(c); });
    const pc = list.filter(e => e.pc).length, short = entries.filter(e => e.moves < GS_MIN_MOVES).length;
    inner.appendChild(psEl('div', 'margin-top:6px;font-size:10px;line-height:1.5;color:var(--dim2);',
      `${list.length} ${list.length === 1 ? 'partida' : 'partidas'}, ${pc} con el análisis del PC (✓✓)` + (short ? ` · sin contar ${short} de menos de ${GS_MIN_MOVES} jugadas` : '')));
  };
  paint();
  body.appendChild(box);
  if (box.open && gsPrefs().view === 'chart') paint();   // ya en la página: con su ancho real
}
const gsTip = (m, shared) => m.id === 's' ? (shared ? 'Duración de la partida entre todas las jugadas, las mías y las del rival: Fox no da más detalle' : 'Lo que pensé de media en cada jugada mía') : m.tip;
const gsLabel = (m, shared) => m.label + (m.id === 's' && shared ? ' (los dos)' : '');
function gsPaintAvg(box, list, shared, onRow) {
  const rows = GS_METRICS.map(m => [m, gsCompare(list, m.id)]);
  const tb = psEl('table', 'border-collapse:collapse;width:100%;font-size:11px;'), num = 'padding:5px 0 5px 8px;text-align:right;white-space:nowrap;';
  const hr = psEl('tr'); for (const [k, t] of ['', `Últimas ${GS_N}`, 'Antes', 'Cambio'].entries()) hr.appendChild(psEl('th', (k ? num : '') + 'font-weight:normal;font-size:10px;color:var(--dim2);', t));
  tb.appendChild(hr);
  for (const [m, c] of rows) {
    const tr = psEl('tr', 'cursor:pointer;border-top:1px solid var(--border);'); tr.dataset.gsRow = m.id; tr.title = gsTip(m, shared) + '\nToca para ver su evolución';
    tr.addEventListener('click', () => onRow(m.id));
    tr.appendChild(psEl('td', 'padding:5px 0;color:var(--dim);', gsLabel(m, shared)));
    tr.appendChild(psEl('td', num, gsFmt(c.avg, m.dec)));
    tr.appendChild(psEl('td', num + 'color:var(--dim);', gsFmt(c.avg0, m.dec)));
    const zero = c.diff != null && +c.diff.toFixed(m.dec) === 0, good = c.clear && m.better && !zero ? Math.sign(c.diff) === m.better : null;
    const d = psEl('td', num + `color:${good == null ? 'var(--dim2)' : good ? 'var(--ok-bright)' : 'var(--accent)'};`, c.diff == null ? '–' : zero ? '=' : (c.diff > 0 ? '+' : '−') + Math.abs(c.diff).toFixed(m.dec));
    d.title = c.diff == null ? 'Todavía no hay partidas anteriores con las que comparar' : good == null ? 'Dentro de lo que suelen variar tus partidas' : good ? 'Mejora clara' : 'Empeora claramente';
    if (c.diff != null && !m.better) d.title = '';
    tr.appendChild(d); tb.appendChild(tr);
  }
  box.appendChild(tb);
  const a = rows[0][1];
  if (a.n0 < GS_N) box.appendChild(psEl('div', 'margin-top:6px;font-size:10px;line-height:1.5;color:var(--gold);', !a.n ? 'Aún no hay partidas analizadas en el PC' : `Todavía pocas partidas analizadas: ${a.n} frente a ${a.n0}`));
}
function gsPaintChart(box, list, shared, metric, sel, onMetric, onPoint, onOpen) {
  const m = GS_METRICS.find(x => x.id === metric), pts = gsSeries(list, metric);
  const s = psEl('select', 'margin-bottom:6px;width:auto;max-width:100%;'); s.className = 'fsel'; s.id = 'gs-metric'; s.title = gsTip(m, shared);
  for (const x of GS_METRICS) { const o = psEl('option', null, gsLabel(x, shared)); o.value = x.id; s.appendChild(o); }
  s.value = metric; s.addEventListener('change', () => onMetric(s.value)); box.appendChild(s);
  if (!pts.length) { box.appendChild(psEl('div', 'padding:20px 0;color:var(--dim2);', 'Aún no hay partidas con este dato')); return; }
  const ns = 'http://www.w3.org/2000/svg', mk = (t, a, txt) => { const e = document.createElementNS(ns, t); for (const k in a) e.setAttribute(k, a[k]); if (txt != null) e.textContent = txt; return e; };
  // El eje queda fijo a la izquierda; lo demás se desplaza si no cabe.
  const frame = psEl('div', 'display:flex;border:1px solid var(--border);background:var(--panel);'), wrap = psEl('div', 'flex:1;min-width:0;overflow-x:auto;-webkit-overflow-scrolling:touch;'); wrap.id = 'gs-chart';
  const AX = 34, L = 8, R = 10, T = 10, H = 190, B = 18, STEP = 14, W = Math.max((box.clientWidth || 320) - 2 - AX, L + R + (pts.length - 1) * STEP);
  const all = pts.flatMap(p => p.avg == null ? [p.v] : [p.v, p.avg]), tk = gsTicks(Math.min(...all), Math.max(...all)), lo = tk[0], hi = tk[tk.length - 1];
  const X = (i) => pts.length === 1 ? W / 2 : L + (W - L - R) * i / (pts.length - 1), Y = (v) => T + (H - T - B) * (hi - v) / (hi - lo);
  const svg = mk('svg', { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `${gsLabel(m, shared)}: ${pts.length} partidas`, style: 'display:block;cursor:pointer;' }), font = { fill: 'var(--dim2)', 'font-size': 10, 'font-family': 'monospace' };
  const axis = mk('svg', { width: AX, height: H, style: 'display:block;flex:none;' });
  for (const t of tk) { svg.appendChild(mk('line', { x1: 0, x2: W, y1: Y(t), y2: Y(t), stroke: 'var(--border)', 'stroke-width': 1 })); axis.appendChild(mk('text', Object.assign({ x: AX - 5, y: Y(t) + 3, 'text-anchor': 'end' }, font), String(t))); }
  const day = (i) => { const d = mgDateText(pts[i].e.at).day; return d.slice(8) + '/' + d.slice(5, 7); };
  svg.appendChild(mk('text', Object.assign({ x: L - 5, y: H - 5 }, font), day(0)));
  if (pts.length > 2) svg.appendChild(mk('text', Object.assign({ x: W - 4, y: H - 5, 'text-anchor': 'end' }, font), day(pts.length - 1)));
  const k = pts.findIndex(p => p.e.id === sel);
  if (k >= 0) svg.appendChild(mk('line', { x1: X(k), x2: X(k), y1: T, y2: H - B, stroke: 'var(--dim2)', 'stroke-width': 1, 'stroke-dasharray': '3,3' }));
  pts.forEach((p, i) => svg.appendChild(mk('circle', { cx: X(i).toFixed(1), cy: Y(p.v).toFixed(1), r: i === k ? 4.5 : 2.8, fill: i === k ? 'var(--text)' : 'var(--dim2)' })));
  const avg = pts.map((p, i) => p.avg == null ? null : `${X(i).toFixed(1)},${Y(p.avg).toFixed(1)}`).filter(Boolean);
  if (avg.length > 1) svg.appendChild(mk('polyline', { points: avg.join(' '), fill: 'none', stroke: 'var(--gold)', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
  svg.addEventListener('click', (ev) => {   // la partida más cercana en horizontal: no hace falta atinar en el punto
    const x = ev.clientX - svg.getBoundingClientRect().left; let best = 0;
    pts.forEach((_, i) => { if (Math.abs(X(i) - x) < Math.abs(X(best) - x)) best = i; });
    const sc = wrap.scrollLeft; onPoint(pts[best].e); const w2 = document.getElementById('gs-chart'); if (w2) w2.scrollLeft = sc;
  });
  wrap.appendChild(svg); frame.appendChild(axis); frame.appendChild(wrap); box.appendChild(frame); wrap.scrollLeft = W;   // al final: lo más reciente
  const info = psEl('div', 'display:flex;align-items:center;gap:8px;min-height:26px;margin-top:6px;font-size:10px;color:var(--dim);'); info.id = 'gs-info';
  if (k >= 0) {
    info.appendChild(psEl('span', 'flex:1;', `${mgDateText(pts[k].e.at).day}: ${gsFmt(pts[k].v, m.dec)}` + (pts[k].avg == null ? '' : ` · media ${gsFmt(pts[k].avg, m.dec)}`)));
    const b = psEl('button', null, '👁'); b.className = 'chap-btn'; b.title = 'Ver esta partida'; b.addEventListener('click', () => onOpen(pts[k].e.id)); info.appendChild(b);
  } else info.appendChild(psEl('span', '', `● una partida · línea: media de ${GS_N}` + (m.better ? ` · mejor cuanto más ${m.better > 0 ? 'alto' : 'bajo'}` : '')));
  box.appendChild(info);
}
