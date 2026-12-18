// TsumeVault — estadísticas de mis partidas (docs/WORKPLAN_PARTIDAS.md, sección 10): el bloque «Rendimiento»
// de las páginas de Play (IA, Fox…). Medias de las últimas 10 partidas frente a las 10 anteriores, o la
// evolución en una gráfica. Los números que dependen del análisis los calcula el servidor (tabla
// game_metrics) a partir del análisis del PC. Se carga tras review_mistakes.js.

const GS_KEY = 'play_stats_rend';   // { view: 'avg'|'chart', metric, filter, closed }
const GS_N = 10;                    // partidas de cada media
const GS_MIN_MOVES = 50;            // las más cortas no cuentan
const GS_MIN_PHASE = 10;            // jugadas mías para que una fase cuente en una partida
// Nivel parecido: mediana de los puntos perdidos por jugada en las partidas de cada rango de Fox, de 15k a 9d,
// profesional y profesional de élite. Fuente, método y tablas completas en docs/REFERENCIA_NIVELES.md.
const GS_RANKS = [...Array.from({ length: 15 }, (_, i) => `${15 - i}k`), ...Array.from({ length: 9 }, (_, i) => `${i + 1}d`), 'pro', 'élite'];
const GS_REF = {
  la: [4.25, 3.96, 3.85, 3.62, 3.62, 3.435, 3.27, 3.18, 3.17, 3.11, 2.97, 2.97, 2.84, 2.79, 2.75, 2.53, 2.36, 2.12, 1.99, 1.76, 1.58, 1.45, 1.09, 0.8, 0.575, 0.47],
  l0: [2.37, 2.18, 2, 1.85, 1.83, 1.75, 1.69, 1.61, 1.53, 1.5, 1.41, 1.355, 1.33, 1.27, 1.21, 1.09, 1.02, 0.92, 0.83, 0.74, 0.64, 0.56, 0.41, 0.29, 0.25, 0.2],
  l1: [4.92, 4.62, 4.56, 4.14, 4.14, 3.99, 3.73, 3.65, 3.545, 3.48, 3.37, 3.37, 3.19, 3.17, 3.055, 2.9, 2.62, 2.44, 2.18, 1.92, 1.74, 1.63, 1.28, 0.96, 0.76, 0.61],
  l2: [4.75, 4.63, 4.39, 4.39, 4.03, 4.03, 4.03, 3.79, 3.75, 3.74, 3.68, 3.635, 3.415, 3.415, 3.415, 3.13, 2.98, 2.705, 2.565, 2.21, 2.03, 2.03, 1.48, 0.95, 0.48, 0.43],
};
const GS_REF_MOVES = 100;           // la referencia solo usa partidas así de largas o más
const GS_MIN_CLEAR = 5;             // partidas en cada lado para decir si un cambio es claro
// better: 1 = mejor cuanto más alto, -1 = cuanto más bajo, 0 = ni una cosa ni la otra (sin color).
const GS_METRICS = [
  { id: 'acc', label: 'Accuracy', better: 1, dec: 1, tip: 'Nota general de 0 a 100, con la fórmula de KaTrain: pesan más las jugadas difíciles' },
  { id: 'la', label: 'Pérdida por jugada', better: -1, dec: 2, tip: 'Puntos perdidos por jugada en toda la partida' },
  { id: 'l0', label: 'Pérdida en apertura', better: -1, dec: 2, tip: 'Puntos perdidos por jugada, hasta la 60' },
  { id: 'l1', label: 'Pérdida en medio juego', better: -1, dec: 2, tip: 'Puntos perdidos por jugada, de la 61 a la 150' },
  { id: 'l2', label: 'Pérdida en el final', better: -1, dec: 2, tip: 'Puntos perdidos por jugada, desde la 151' },
  { id: 'bl', label: 'Errores graves por 100', better: -1, dec: 1, tip: 'Despistes de 12 puntos o más por cada 100 jugadas mías. No ver el mismo punto varias jugadas seguidas cuenta una vez' },
  { id: 'rp', label: 'Veces sin verlo', better: -1, dec: 1, tip: 'En cuántas jugadas mías seguidas, de media, tengo delante el mismo error grave sin verlo. 1 = no se repite' },
  { id: 's', label: 'Segundos por jugada', better: 0, dec: 1, tip: '' },
];
const GS_FILTERS = [['all', 'Todas'], ['even', 'Igualadas'], ['get', 'Recibo'], ['give', 'Doy']];

function gsPrefs() {
  let p = {}; try { p = JSON.parse(lsGet(GS_KEY)) || {}; } catch (e) { }
  return { view: p.view === 'chart' ? 'chart' : 'avg', metric: GS_METRICS.some(m => m.id === p.metric) ? p.metric : 'acc', filter: GS_FILTERS.some(f => f[0] === p.filter) ? p.filter : 'all', closed: !!p.closed };
}
function gsSetPrefs(x) { lsSet(GS_KEY, JSON.stringify(Object.assign(gsPrefs(), x))); }

// ── Cálculos (puros) ──
// hc: handicap con signo, + recibo y − doy. m = números del servidor ({n, acc, all, loss, cnt, bl, rep}) o null; secs = segundos por jugada o null.
function gsEntry(id, at, hc, moves, m, secs) {
  const ph = (k) => m && m.cnt[k] >= GS_MIN_PHASE ? m.loss[k] : null;
  return { id, at, kind: Math.abs(hc || 0) <= 1 ? 'even' : hc > 0 ? 'get' : 'give', moves, pc: !!m, acc: m ? m.acc : null, la: m && m.all != null ? m.all : null, l0: ph(0), l1: ph(1), l2: ph(2), bl: m ? 100 * m.bl / m.n : null, bn: m ? m.bl : null, rp: m && m.bl && m.rep ? m.rep / m.bl : null, s: secs > 0 ? secs : null };   // handicap 1 = sin piedras
}
const gsSgfMoves = (sgf) => (String(sgf || '').match(/;[BW]\[/g) || []).length;
// Contra otra persona en el mismo tablero no hay un color mío: no cuentan.
function gsFromAi(games, metrics) {
  return games.filter(g => !aiIsHumanLevel(g.ai_level)).map(g => {
    const t = tcSgfSummary(g.sgf, g.my_color).avgMs;
    return gsEntry(g.uuid, g.played_at, g.handicap, gsSgfMoves(g.sgf), metrics[g.uuid] || null, t == null ? null : t / 1000);
  });
}
// El handicap lo recibe siempre negras. Fox solo da la duración total: entre todas las jugadas, las de los dos.
function gsFromServer(games, metrics) {
  return games.map(g => gsEntry(g.id, g.played_at, g.my_color === 'B' ? g.handicap : -(g.handicap || 0), g.moves, metrics[g.id] || null, g.duration_s && g.moves ? g.duration_s / g.moves : null));
}
// Las que cuentan, de la más antigua a la más reciente.
function gsPick(entries, filter) {
  return entries.filter(e => e.moves >= GS_MIN_MOVES && (filter === 'all' || e.kind === filter)).sort((a, b) => a.at < b.at ? -1 : a.at > b.at ? 1 : 0);
}
const gsMean = (v) => v.reduce((a, b) => a + b, 0) / v.length;
// Las dos tandas que se comparan, las mismas para todas las métricas: las últimas GS_N partidas y las GS_N
// anteriores. Solo las analizadas en el PC; si no hay ninguna, todas (los segundos no necesitan el análisis).
function gsWindows(list) {
  const l = list.some(e => e.pc) ? list.filter(e => e.pc) : list;
  return [l.slice(-GS_N), l.slice(0, -GS_N).slice(-GS_N)];
}
// Fechas de una tanda: «3–17 dic», «28 nov – 8 dic», «17 dic»; con el año si cambia.
function gsDates(w) {
  if (!w.length) return '';
  const p = (e) => mgDateText(e.at).day.split('-'), M = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
  const a = p(w[0]), b = p(w[w.length - 1]), t = (d, y) => `${+d[2]} ${M[d[1] - 1]}${y ? ' ' + d[0].slice(2) : ''}`, y = a[0] !== b[0];
  return a.join() === b.join() ? t(b) : a[0] === b[0] && a[1] === b[1] ? `${+a[2]}–${t(b)}` : `${t(a, y)} – ${t(b, y)}`;
}
// Medias de una métrica en las dos tandas, sin las partidas que no tienen ese dato. clear: el cambio supera dos veces el error típico de
// la diferencia, es decir, es mayor de lo que suelen moverse dos medias de mis partidas por casualidad.
function gsCompare(list, id) {
  const [a, b] = gsWindows(list).map(w => w.map(e => e[id]).filter(x => x != null));
  const out = { n: a.length, avg: a.length ? gsMean(a) : null, n0: b.length, avg0: b.length ? gsMean(b) : null, diff: null, clear: false };
  if (!a.length || !b.length) return out;
  out.diff = out.avg - out.avg0;
  if (a.length < GS_MIN_CLEAR || b.length < GS_MIN_CLEAR) return out;
  const sq = (x) => { const m = gsMean(x); return x.reduce((s, y) => s + (y - m) ** 2, 0) / (x.length - 1) / x.length; };
  out.clear = Math.abs(out.diff) > 2 * Math.sqrt(sq(a) + sq(b));
  return out;
}
// ── Una sola partida (desplegable del histórico) ──
// Los errores graves, en número y no por cada 100 jugadas: en una partida se entiende mejor.
const GS_GAME_METRICS = GS_METRICS.map(m => m.id === 'bl' ? { id: 'bn', label: 'Errores graves', dec: 0, avgDec: 1, tip: m.tip.replace(' por cada 100 jugadas mías', '') } : m);
// Mis medias de las últimas GS_N, con todos los handicaps (sin el filtro de Rendimiento).
function gsAverages(entries) {
  const list = gsPick(entries, 'all'), out = {};
  for (const m of GS_GAME_METRICS) out[m.id] = gsCompare(list, m.id).avg;
  return out;
}
// Filas {label, value, avg, tip}, sin las métricas que esta partida no tiene.
function gsGameRows(e, avg, shared) {
  return GS_GAME_METRICS.filter(m => e[m.id] != null).map(m => ({ label: gsLabel(m, shared), value: gsFmt(e[m.id], m.dec), avg: gsFmt(avg[m.id], m.avgDec ?? m.dec), tip: gsTip(m, shared) }));
}
// Posición de una pérdida en GS_REF (0 = 15k), con decimales; en un tramo plano, su centro. Fuera de la tabla, -1 o GS_RANKS.length.
function gsRankPos(id, x) {
  const c = GS_REF[id], n = c.length;
  if (x > c[0]) return -1;
  if (x < c[n - 1]) return n;
  const a = c.findIndex(v => v <= x), b = c.findLastIndex(v => v >= x);   // a <= b solo si x está en la tabla
  return a <= b ? (a + b) / 2 : b + (c[b] - x) / (c[b] - c[a]);
}
function gsRankName(p) { return p < 0 ? 'menos de 15k' : p >= GS_RANKS.length ? 'élite' : GS_RANKS[Math.round(p)]; }
// A qué rango de Fox se parece lo que pierdo: mediana de mis últimas GS_N partidas largas frente a la de cada rango.
// lo/hi: el margen, un error típico de la mediana a cada lado. null con menos de GS_MIN_CLEAR partidas.
function gsLevel(list, id) {
  const v = list.filter(e => e.moves >= GS_REF_MOVES && e.la != null && e[id] != null).map(e => e[id]).slice(-GS_N), n = v.length;
  if (n < GS_MIN_CLEAR) return { n, name: null };
  const s = [...v].sort((a, b) => a - b), med = (s[(n - 1) >> 1] + s[n >> 1]) / 2, m = gsMean(v);
  const se = 1.2533 * Math.sqrt(v.reduce((t, y) => t + (y - m) ** 2, 0) / (n - 1) / n);
  return { n, name: gsRankName(gsRankPos(id, med)), lo: gsRankName(gsRankPos(id, med + se)), hi: gsRankName(gsRankPos(id, med - se)) };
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
    if (p.view === 'avg') { gsPaintAvg(inner, list, shared, (id) => set({ view: 'chart', metric: id })); if (shared) gsPaintLevels(inner, list); }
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
const gsLabel = (m, shared) => m.id === 's' && shared ? 'Segundos (los dos)' : m.label;
function gsPaintAvg(box, list, shared, onRow) {
  const rows = GS_METRICS.map(m => [m, gsCompare(list, m.id)]), [wa, wb] = gsWindows(list);
  const tb = psEl('table', 'border-collapse:collapse;width:100%;font-size:11px;'), num = 'padding:5px 0 5px 8px;text-align:right;white-space:nowrap;', dates = [];
  const hr = psEl('tr'); for (const [k, t] of ['', `Últimas ${GS_N}`, 'Antes', 'Cambio'].entries()) {
    const th = psEl('th', (k ? num : '') + 'font-weight:normal;font-size:10px;color:var(--dim2);vertical-align:top;', t); hr.appendChild(th);
    const when = k === 1 ? gsDates(wa) : k === 2 ? gsDates(wb) : ''; if (!when) continue;   // cada filtro compara partidas de fechas distintas
    const d = psEl('div', 'font-size:9px;'); th.title = when; th.appendChild(d); dates.push([d, when]);
  }
  hr.style.cursor = 'pointer'; hr.addEventListener('click', () => { for (const [d, when] of dates) d.textContent = d.textContent ? '' : when; });   // en el móvil no hay tooltip: salen al tocar la cabecera
  tb.appendChild(hr);
  for (const [m, c] of rows) {
    const tr = psEl('tr', 'cursor:pointer;border-top:1px solid var(--border);'); tr.dataset.gsRow = m.id; tr.title = gsTip(m, shared) + '\nToca para ver su evolución';
    tr.addEventListener('click', () => onRow(m.id));
    tr.appendChild(psEl('td', 'padding:5px 0;color:var(--dim);', gsLabel(m, shared)));
    tr.appendChild(psEl('td', num, gsFmt(c.avg, m.dec)));
    tr.appendChild(psEl('td', num + 'color:var(--dim);', gsFmt(c.avg0, m.dec)));
    const diff = c.diff == null ? null : +c.avg.toFixed(m.dec) - +c.avg0.toFixed(m.dec);   // entre lo que se ve: que la resta cuadre
    const zero = diff != null && +diff.toFixed(m.dec) === 0, good = c.clear && m.better && !zero ? Math.sign(c.diff) === m.better : null;
    const d = psEl('td', num + `color:${good == null ? 'var(--dim2)' : good ? 'var(--ok-bright)' : 'var(--accent)'};`, diff == null ? '–' : zero ? '=' : (diff > 0 ? '+' : '−') + Math.abs(diff).toFixed(m.dec));
    d.title = c.diff == null ? 'Todavía no hay partidas anteriores con las que comparar' : good == null ? 'Dentro de lo que suelen variar tus partidas' : good ? 'Mejora clara' : 'Empeora claramente';
    if (c.diff != null && !m.better) d.title = '';
    tr.appendChild(d); tb.appendChild(tr);
  }
  box.appendChild(tb);
  const n = list.some(e => e.pc) ? wa.length : 0;
  if (wb.length < GS_N || !n) box.appendChild(psEl('div', 'margin-top:6px;font-size:10px;line-height:1.5;color:var(--gold);', !n ? 'Aún no hay partidas analizadas en el PC' : `Todavía pocas partidas analizadas: ${n} frente a ${wb.length}`));
}
// Solo en los servidores: contra la IA, el nivel del rival lo elijo yo y la comparación no vale.
function gsPaintLevels(box, list) {
  const wrap = psEl('div', 'margin-top:14px;'); wrap.id = 'gs-levels';
  wrap.appendChild(psEl('div', 'font-size:10px;color:var(--dim2);margin-bottom:2px;', 'Pierdes los puntos de un…'));
  const tb = psEl('table', 'border-collapse:collapse;width:100%;font-size:11px;');
  for (const [id, label] of [['la', 'Toda la partida'], ['l0', 'Apertura'], ['l1', 'Medio juego'], ['l2', 'Final']]) {
    const r = gsLevel(list, id), tr = psEl('tr', 'border-top:1px solid var(--border);'); tr.dataset.gsLevel = id;
    tr.appendChild(psEl('td', 'padding:5px 0;color:var(--dim);', label));
    tr.appendChild(psEl('td', 'padding:5px 0 5px 8px;text-align:right;white-space:nowrap;', r.name || '–'));
    tr.appendChild(psEl('td', 'padding:5px 0 5px 8px;text-align:right;white-space:nowrap;font-size:10px;color:var(--dim2);',
      !r.name ? `faltan partidas (${r.n} de ${GS_MIN_CLEAR})` : r.lo === r.hi ? `${r.n} partidas` : `entre ${r.lo} y ${r.hi}`));
    tb.appendChild(tr);
  }
  wrap.appendChild(tb);
  wrap.appendChild(psEl('div', 'margin-top:4px;font-size:10px;line-height:1.5;color:var(--dim2);', `Frente a partidas de Fox de cada rango · tus últimas ${GS_N} de ${GS_REF_MOVES} jugadas o más`));
  box.appendChild(wrap);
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
