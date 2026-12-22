// TsumeVault — mis partidas (docs/WORKPLAN_PARTIDAS.md, FP7–FP10): la ficha común de una partida, la fila
// del histórico que comparten todas las páginas de estadísticas de Play (IA, Fox…), la sincronización de
// my_games y la página de Fox. Se carga tras game_viewer.js y antes del script principal, del que usa
// en ejecución la BD, el sync y el visor.

// ── Páginas de estadísticas: una por origen de partidas ──
const PS_SOURCES = [{ id: 'ai', label: 'IA' }, { id: 'fox', label: 'Fox' }];
const PS_SRC_KEY = 'play_stats_src';
function psSource() { const s = lsGet(PS_SRC_KEY); return PS_SOURCES.some(x => x.id === s) ? s : 'ai'; }

// Piezas de interfaz que comparten las páginas.
function psEl(tag, css, text) { const e = document.createElement(tag); if (css) e.style.cssText = css; if (text != null) e.textContent = text; return e; }
function psTitle(t) { return psEl('div', 'font-family:var(--mono);font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--dim);margin:16px 0 8px;', t); }

// ── Ficha común: lo que el histórico necesita de una partida, venga de donde venga ──
// {id, at, dot, opp, hc, result, tone ('win'|'loss'|''), time (tcHistoryText|null), info (datos del desplegable), status
//  ('poll' = se pregunta al servidor | 'none' = no se analiza), noan (motivo), sgf, persp, name, file, delText}
// Las funciones mgCard* son puras: levelLabel llega de fuera porque depende de los motores publicados.
function mgDateText(at) {
  const d = new Date(at), p = (n) => String(n).padStart(2, '0');
  return { day: `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`, time: `${p(d.getHours())}:${p(d.getMinutes())}` };
}
function mgCardAi(g, levelLabel) {
  const hum = aiIsHumanLevel(g.ai_level), lv = levelLabel(g.ai_level), day = mgDateText(g.played_at).day;   // contra humano: resultado por color, sin ●/○ ni verde/rojo
  const signed = (v) => (v > 0 ? '+' : '') + v;
  return {
    id: g.uuid, at: g.played_at, dot: hum ? '' : g.my_color === 'B' ? '●' : '○', opp: lv, hc: signed(g.handicap),
    result: hum ? aiResultString(g.end_type, g.score, 'B') : signed(g.score), tone: hum ? '' : g.score > 0 ? 'win' : 'loss',
    time: tcHistoryText(tcSgfSummary(g.sgf, g.my_color)), status: 'poll', noan: '', sgf: g.sgf,
    info: [`${gsSgfMoves(g.sgf)} jugadas`, hum ? '' : g.end_type === 'resign_me' ? 'abandono' : g.end_type === 'resign_ai' ? 'abandona la IA' : ''].filter(Boolean),
    persp: hum ? null : g.my_color,   // contra humano: sin perspectiva (errores de los dos)
    name: hum ? `${day} · Humano · H${g.handicap} · ${aiResultString(g.end_type, g.score, 'B')}`
      : `${day} · IA ${lv} · H${signed(g.handicap)} · ${signed(g.score)}`,
    file: `tsumevault_${String(g.played_at).slice(0, 10)}_${lv}.sgf`,
    delText: `¿Borrar la partida del ${day} contra ${lv}? Deja de contar en las estadísticas.`,
  };
}
function mgDuration(s) {
  if (!(s > 0)) return '';
  const m = Math.floor(s / 60), h = Math.floor(m / 60);
  return h ? `${h} h ${m % 60} min` : m ? `${m} min ${s % 60} s` : `${s} s`;
}
// SGF de Fox para el visor y la descarga: los puntos, en puntos y no en zi (38.75 → 77.5), y los rangos
// como en el resto de la app (18级 → 18k, 3段 → 3d). En la BD queda como lo da Fox.
function mgFoxSgf(g) {
  let s = String(g.sgf || '').replace(/([BW]R\[\d+)级\]/g, '$1k]').replace(/([BW]R\[\d+)段\]/g, '$1d]');
  if (g.score != null) s = s.replace(/RE\[([BW])\+[\d.]+\]/, (_, c) => `RE[${c}+${Math.abs(g.score)}]`);
  return s;
}
function mgCardServer(g) {
  const src = (PS_SOURCES.find(s => s.id === g.source) || { label: g.source }).label, day = mgDateText(g.played_at).day;
  const res = g.won == null ? 'sin ganador' : g.score != null ? (g.score > 0 ? '+' : '') + g.score : g.won ? 'ganada' : 'perdida';
  const hc = g.handicap ? 'H' + g.handicap : '', who = [g.opp_name, g.opp_rank].filter(Boolean).join(' ');
  const noan = g.analyze ? '' : 'No se analiza: reglas, komi, handicap o tamaño que no se reconocen';
  return {
    id: g.id, at: g.played_at, dot: g.my_color === 'B' ? '●' : '○', opp: g.opp_rank || '?', hc, result: res,
    tone: g.won == null ? '' : g.won ? 'win' : 'loss',
    time: null,
    info: [who, `tú ${g.my_rank || '?'}`, `${g.moves} jugadas`, mgDuration(g.duration_s),
      g.end_type === 'resign' ? 'abandono' : g.end_type === 'time' ? 'por tiempo' : g.end_type === 'score' ? 'por puntos' : '',
      g.komi != null && `komi ${g.komi}`, g.rules === 'chinese' ? 'chinas' : g.rules === 'japanese' ? 'japonesas' : '', g.size !== 19 && `${g.size}×${g.size}`, !g.ranked && 'amistosa'].filter(Boolean),
    status: noan ? 'none' : 'poll', noan, sgf: g.source === 'fox' ? mgFoxSgf(g) : g.sgf, persp: g.my_color,
    name: [day, src, who, hc, res].filter(Boolean).join(' · '),
    file: `${g.source}_${day}_${String(g.opp_name || 'rival').replace(/[\\/:*?"<>|\s]+/g, '_')}.sgf`,
    delText: `¿Borrar la partida del ${day} contra ${g.opp_name || 'el rival'}? Deja de contar en las estadísticas y no se vuelve a bajar.`,
  };
}

// ── Histórico compartido. onDelete(id) borra y repinta la página. ──
// Una línea por partida; al tocarla se despliega lo demás (mgDetail). det: {e, avg, shared}, sus números de
// Rendimiento (gsEntry, si los tiene) y mis medias (gsAverages).
const mgOpen = new Set();   // desplegadas: la lista se repinta sola al llegar análisis y al volver del visor
function mgHistoryRow(c, onDelete, rev, det) {   // rev: su repaso (game_reviews), si lo hay
  const day = mgDateText(c.at).day, e = det.e;
  const box = psEl('details', 'border-bottom:1px solid var(--border);font-family:var(--mono);font-size:10px;color:var(--dim);');
  if (c.id === psMark) { box.style.background = 'rgba(212,168,74,.16)'; box.dataset.mark = '1'; }   // la que se acaba de revisar
  const row = psEl('summary', 'display:flex;align-items:center;gap:4px;padding:3px 0;cursor:pointer;user-select:none;white-space:nowrap;list-style:none;');
  box.appendChild(row);
  const cell = (css, text) => row.appendChild(psEl('span', 'flex-shrink:0;' + css, text));
  const arrow = cell('width:8px;color:var(--dim2);', '▸');
  cell('', `${day.slice(8)}-${day.slice(5, 7)}`);
  cell('width:10px;', c.dot);
  const opp = psEl('span', 'flex:0 0 clamp(50px,14vw,110px);overflow:hidden;text-overflow:ellipsis;color:var(--text);', c.opp); opp.title = c.opp; row.appendChild(opp);
  cell('width:18px;text-align:right;', c.hc);
  cell(`min-width:46px;text-align:right;color:${{ win: 'var(--ok-bright)', loss: 'var(--accent)' }[c.tone] || 'var(--text)'};`, c.result);
  cell('min-width:26px;text-align:right;', e && e.acc != null ? gsFmt(e.acc, 1) : '').title = 'Accuracy';
  const an = cell('margin-left:auto;min-width:14px;text-align:center;color:var(--ok-bright);');   // PA6: ✓ / ⏳
  if (c.status === 'poll') an.dataset.anUuid = c.id; else { an.textContent = '–'; an.title = c.noan; an.style.color = 'var(--dim2)'; }
  const btn = (to, text, title, fn) => { const b = psEl('button', null, text); b.className = 'chap-btn'; b.title = title; b.addEventListener('click', fn); to.appendChild(b); return b; };
  if (c.persp && !c.noan) {   // RP6: repaso; oculto hasta saber que está analizada (mgPaintReviewBtns), salvo si ya se repasó
    const b = btn(row, rvBtnText(rev), rvBtnTitle(rev), () => rvStart(c, b));
    b.dataset.rvId = c.id;
    b.style.padding = '2px 4px';
    if (rev) { b.dataset.rvDone = '1'; b.style.color = 'var(--ok-bright)'; } else b.style.display = 'none';
  }
  btn(row, '👁', 'Revisar la partida en el visor de Games', () => mgReview(c));
  let body = null;   // se pinta al desplegar
  const sync = () => {
    arrow.textContent = box.open ? '▾' : '▸';
    if (box.open) mgOpen.add(c.id); else mgOpen.delete(c.id);
    if (!box.open || body) return;
    body = mgDetail(c, det);
    const bar = psEl('div', 'display:flex;gap:6px;margin-top:6px;'); body.appendChild(bar);
    btn(bar, '⬇', 'Descargar el SGF', () => mgDownload(c));
    btn(bar, '🗑', 'Borrar del histórico', () => { if (confirm(c.delText)) onDelete(c.id); });
    box.appendChild(body);
  };
  box.addEventListener('toggle', sync);
  if (mgOpen.has(c.id)) { box.open = true; sync(); }
  return box;
}
// Desplegable: los números de la partida junto a mis medias, y debajo los datos que no caben en la línea.
function mgDetail(c, { e, avg, shared }) {
  const d = psEl('div', 'padding:2px 0 8px 14px;line-height:1.6;white-space:normal;');
  const rows = e ? gsGameRows(e, avg, shared) : [];
  if (rows.length) {
    const tb = psEl('table', 'border-collapse:collapse;width:100%;max-width:340px;font-size:10px;'), num = 'padding:1px 0 1px 8px;text-align:right;white-space:nowrap;';
    const tr = (cells, tip) => { const r = psEl('tr'); cells.forEach(([css, text]) => r.appendChild(psEl('td', css, text))); if (tip) r.title = tip; tb.appendChild(r); };
    tr([['', ''], [num, ''], [num + 'color:var(--dim2);', 'Media']], `Media de tus últimas ${GS_N} partidas`);
    for (const r of rows) tr([['padding:1px 0;', r.label], [num + 'color:var(--text);', r.value], [num + 'color:var(--dim2);', r.avg]], r.tip);
    d.appendChild(tb);
  }
  const line = (text, css) => { if (text) d.appendChild(psEl('div', css || '', text)); };
  if (c.noan) line(c.noan, 'color:var(--gold);'); else if (e && !e.pc) line('Pendiente del análisis del PC', 'color:var(--gold);');
  const when = mgDateText(c.at);
  line([`${when.day} ${when.time}`, ...c.info].join(' · '), 'margin-top:4px;');
  if (c.time) line(e ? c.time.more.join(' · ') : c.time.long);
  return d;
}
// entries: los de gsRender; shared: los segundos son de los dos.
function mgRenderHistory(body, cards, onDelete, entries, shared) {
  body.appendChild(psTitle(`Histórico (${cards.length})`));
  if (!cards.length) body.appendChild(psEl('div', 'font-family:var(--mono);font-size:10px;color:var(--dim2);', 'Todavía no hay partidas.'));
  const revs = localReviews(), byId = new Map(entries.map(e => [e.id, e])), avg = gsAverages(entries);
  for (const c of cards) body.appendChild(mgHistoryRow(c, onDelete, revs[c.id], { e: byId.get(c.id) || null, avg, shared }));
}
function mgPaintReviewBtns() {
  document.querySelectorAll('#ai-stats-body [data-rv-id]').forEach(b => {
    const s = aiAnSt.map[b.dataset.rvId];
    b.style.display = b.dataset.rvDone || (s && s.state === 'done') ? '' : 'none';
  });
}
function mgDownload(c) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([c.sgf], { type: 'application/x-go-sgf' }));
  a.download = c.file;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
// Revisar una partida en el visor de la pestaña Games (sin tocar sus colecciones).
// back: adónde vuelve el botón ☰◀ (página, altura de la lista y partida).
let psMark = null;   // partida marcada en el histórico al volver del visor
function mgReview(c) { return mgOpenViewer(c); }
function mgOpenViewer(c, extra) {   // extra: lo que añade el repaso de errores
  rvLeave();
  const back = { src: psSource(), scroll: document.getElementById('ai-stats-body').scrollTop, id: c.id };
  closePlayStats();
  switchTab('games');
  // AN2: gráfica desde mi punto de vista; PA6: uuid = estado del análisis; FP10: noan = sin análisis
  return gmOpenGame(Object.assign({ id: null, sgf: c.sgf, persp: c.persp, uuid: c.noan || extra ? null : c.id, noan: c.noan, name: c.name, back }, extra));
}
function mgBackToList() {
  const b = gmCurrentGame && gmCurrentGame.back; if (!b) return;
  rvLeave();
  lsSet(PS_SRC_KEY, b.src);
  switchTab('play'); switchToPanel();   // al cerrar la ventana se queda en Play
  openPlayStats(b);
}
// Escape en el PC: solo con la partida a la vista y sin ninguna ventana encima.
function mgCanGoBack() {
  if (!gmActive || !gmCurrentGame || !gmCurrentGame.back || document.getElementById('cfg-overlay').classList.contains('open')) return false;
  return !['stats-overlay', 'runs-overlay', 'bt-overlay', 'ai-stats-overlay', 'focus-pop'].some(id => { const o = document.getElementById(id); return o && o.style.display && o.style.display !== 'none'; });
}

// ── Ventana de estadísticas ──
function playStatsOpen() { const o = document.getElementById('ai-stats-overlay'); return !!o && o.style.display === 'flex'; }
function openPlayStats(back) {   // back: al volver del visor (mgReview)
  psMark = back && back.id ? back.id : null;
  document.getElementById('ai-stats-overlay').style.display = 'flex';
  foxMoveUid().catch(() => { });
  playStatsEnter();
  if (psMark) document.getElementById('ai-stats-body').scrollTop = back.scroll;
}
function closePlayStats() { const o = document.getElementById('ai-stats-overlay'); if (o) o.style.display = 'none'; if (aiAnSt.timer) { clearTimeout(aiAnSt.timer); aiAnSt.timer = null; } if (gsTimer) { clearTimeout(gsTimer); gsTimer = null; } }
function playStatsEnter() {   // al abrir la ventana o cambiar de página
  const src = psSource();
  if (src === 'fox') foxEnter();
  renderPlayStats();
  document.getElementById('ai-stats-body').scrollTop = 0;
  aiStatsFetchStatus();
  gsRefresh();   // números de las partidas recién analizadas
  if (src === 'ai' && (!aiStatusInfo || !Object.keys(aiStrengths).length)) aiRefreshStatus();   // sin fuerzas guardadas: pedirlas (repinta al llegar)
}
function renderPlayStats() {
  const tabs = document.getElementById('play-stats-src'), cur = psSource(); if (!tabs) return;
  tabs.textContent = '';
  for (const s of PS_SOURCES) {
    const b = psEl('button', null, s.label); b.className = 'ctrl-btn' + (s.id === cur ? ' active' : '');
    b.addEventListener('click', () => { if (s.id === psSource()) return; lsSet(PS_SRC_KEY, s.id); playStatsEnter(); });
    tabs.appendChild(b);
  }
  if (cur === 'fox') renderFoxStats(); else renderAiStats();
}

// ── my_games en la BD local (FP7) ──
const MY_GAME_COLS = ['id', 'source', 'account', 'played_at', 'duration_s', 'my_color', 'my_rank', 'opp_name', 'opp_rank', 'handicap', 'komi', 'rules',
  'won', 'score', 'end_type', 'moves', 'size', 'ranked', 'analyze', 'sgf', 'deleted', 'updated_at'];
// La tabla se crea en la página (createSchema y migrateSyncColumns). synced: 0 = borrado local pendiente de
// push; las partidas las crea siempre el servidor.
const MY_GAME_SQL_COLS = MY_GAME_COLS.map(c => `"${c}"`).join(',');
function localMyGames(source, account) {
  return dbQuery(`SELECT ${MY_GAME_SQL_COLS} FROM my_games WHERE deleted=0 AND source=? AND account=? ORDER BY played_at DESC`, [source, account]);
}
function localMyGameDelete(id) {
  const r = dbQueryOne('SELECT updated_at FROM my_games WHERE id=?', [id]);
  if (r) dbExec('UPDATE my_games SET deleted=1, updated_at=?, synced=0 WHERE id=?', [focusStamp(r.updated_at), id]);
}
// Mismo esquema que ai_games (cursor server_at, LWW por updated_at), pero del móvil solo suben borrados.
// Servidor antiguo (404) -> no-op. cursorUpdates: cursores que doSync escribe al final con los datos.
async function syncMyGames(cursorUpdates) {
  const have = (dbQueryOne('SELECT COUNT(*) AS c FROM my_games', [])?.c || 0) > 0;
  const last = have ? (getSyncMeta('last_my_games_sync') || '1970-01-01T00:00:00Z') : '1970-01-01T00:00:00Z';
  const r = await syncFetch(`/sync/my_games/pull?since=${encodeURIComponent(last)}`, { signal: AbortSignal.timeout(15000) });
  if (!r.ok) return;
  let cursor = last;
  for (const g of ((await r.json()).my_games || [])) {
    if (g.server_at > cursor) cursor = g.server_at;
    const ex = dbQueryOne('SELECT updated_at FROM my_games WHERE id=?', [g.id]);
    if (!ex || g.updated_at > ex.updated_at) {
      dbExec(`INSERT OR REPLACE INTO my_games (${MY_GAME_SQL_COLS},synced) VALUES (${MY_GAME_COLS.map(() => '?').join(',')},1)`, MY_GAME_COLS.map(c => g[c] ?? null));
    }
  }
  const pend = dbQuery('SELECT id, deleted, updated_at FROM my_games WHERE synced=0', []);
  if (pend.length) {
    const p = await syncFetch('/sync/my_games/push', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ my_games: pend }), signal: AbortSignal.timeout(15000) });
    if (!p.ok) return;   // sin confirmar, el cursor no avanza
    for (const g of pend) dbExec('UPDATE my_games SET synced=1 WHERE id=? AND updated_at=?', [g.id, g.updated_at]);
  }
  if (cursor > last) cursorUpdates['last_my_games_sync'] = cursor;
}
// Sync en segundo plano esperando, si hace falta, a que acabe otro que ya estuviera en marcha.
async function mgSync() {
  for (let i = 0; i < 15 && syncInProgress; i++) await new Promise(r => setTimeout(r, 700));
  return tryAutoSync(true).catch(() => false);
}

// ── Página de Fox (FP9) ──
// El usuario vive en el servidor (lo usa la bajada diaria). Aquí queda copia de la última respuesta para
// enseñar las partidas sin conexión. 'fox_uid' es la clave antigua, de cuando se guardaba solo en el móvil.
const FOX_ACC_KEY = 'fox_account', FOX_OLD_UID_KEY = 'fox_uid';
const foxSt = { data: null, err: '', inflight: false, imp: null, msg: '', timer: null };
function foxAccount() { try { const a = JSON.parse(lsGet(FOX_ACC_KEY) || '{}'); return a && typeof a === 'object' ? a : {}; } catch (e) { return {}; } }
function foxRepaint() { if (playStatsOpen() && psSource() === 'fox') renderPlayStats(); }
async function foxGet(path) {
  const r = await syncFetch(path, { signal: AbortSignal.timeout(20000) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(r.status === 404 ? 'el servidor es de una versión anterior' : d.error || `error ${r.status}`);
  return d;
}
const foxErrText = (e) => e && (e.name === 'TypeError' || e.name === 'TimeoutError' || e.name === 'AbortError') ? 'sin conexión con el servidor' : (e && e.message) || 'error';
function foxKeep(acc) {
  lsSet(FOX_ACC_KEY, JSON.stringify({ account: acc.account || '', last_ok_at: acc.last_ok_at || null, last_error: acc.last_error || null }));
  return acc;
}
// UID guardado en este dispositivo → al servidor, una sola vez (si allí ya hay uno, manda ese).
async function foxMoveUid() {
  const old = (lsGet(FOX_OLD_UID_KEY) || '').trim();
  if (!old) return;
  let acc = await foxGet('/fox/account');
  if (!acc.account && /^\d{1,12}$/.test(old)) acc = await aiPost('/fox/account', { account: old }, 10000);
  foxKeep(acc);
  localStorage.removeItem(FOX_OLD_UID_KEY);
}
async function foxEnter() {
  foxSt.msg = '';
  const before = foxAccount();
  try {
    await foxMoveUid();
    const acc = foxKeep(await foxGet('/fox/account'));
    foxSt.err = '';
    if (acc.import && acc.import.running) foxPoll();
    foxRepaint();
    foxRefreshRank();
    if (acc.account && (acc.last_ok_at !== before.last_ok_at || !localMyGames('fox', acc.account).length)) { await mgSync(); foxRepaint(); aiStatsFetchStatus(); }
  } catch (e) { foxSt.err = foxErrText(e); foxRepaint(); }
}
// FX1: rango, secuencia y lo que falta (/fox/status, con caché de 10 min en el servidor).
async function foxRefreshRank() {
  const uid = foxAccount().account;
  if (!uid || foxSt.inflight) return;
  foxSt.inflight = true; foxRepaint();
  try { const d = await foxGet('/fox/status?uid=' + encodeURIComponent(uid)); foxSt.data = d; foxSt.err = d.stale ? (d.error || 'Fox no responde') : ''; }
  catch (e) { foxSt.err = foxErrText(e); }
  finally { foxSt.inflight = false; foxRepaint(); }
}
async function foxSetAccount(uid) {
  try {
    foxKeep(await aiPost('/fox/account', { account: uid }, 10000));
    foxSt.data = null; foxSt.err = ''; foxSt.msg = '';
    foxRepaint();
    if (uid) { foxRefreshRank(); foxImport(); }
  } catch (e) { foxSt.msg = '⚠ No se pudo guardar: ' + foxErrText(e); foxRepaint(); }
}
async function foxImport() {
  if (foxSt.imp) return;
  foxSt.imp = { running: true, done: 0, total: 0 }; foxSt.msg = ''; foxRepaint();
  try { await aiPost('/fox/import', {}, 10000); foxPoll(); }
  catch (e) { foxSt.imp = null; foxSt.msg = '⚠ ' + foxErrText(e); foxRepaint(); }
}
// Sigue la bajada hasta el final, aunque la empezara otro dispositivo o la pasada diaria.
function foxPoll() {
  if (foxSt.timer) return;
  let fails = 0;
  const step = async () => {
    foxSt.timer = null;
    try {
      const s = await foxGet('/fox/import'); fails = 0;
      foxSt.imp = s.running ? s : null;
      if (!s.running) {
        foxSt.msg = foxImportText(s); foxRepaint();
        foxKeep(await foxGet('/fox/account'));
        await mgSync(); foxRepaint(); aiStatsFetchStatus();
        return;
      }
      foxRepaint();
    } catch (e) { if (++fails >= 5) { foxSt.imp = null; foxSt.msg = '⚠ ' + foxErrText(e); foxRepaint(); return; } }
    foxSt.timer = setTimeout(step, 1500);
  };
  foxSt.timer = setTimeout(step, 300);
}
function foxImportText(s) {
  const n = s.new === 1 ? '1 partida nueva' : s.new ? `${s.new} partidas nuevas` : 'Sin partidas nuevas';
  return (s.error ? `⚠ ${s.error} · ` : '') + n + (s.skipped ? ` · ${s.skipped} que no se pudieron leer` : '');
}
// Mi rango y mis resultados en él (foxSummary), o null si aún no se han consultado.
function foxCurrent() {
  const d = foxSt.data;
  return d && String(d.uid) === foxAccount().account ? foxSummary(d) : null;
}
function foxRankLine() {
  const uid = foxAccount().account;
  const fl = psEl('div', 'font-family:var(--mono);font-size:11px;color:var(--text);display:flex;flex-wrap:wrap;gap:8px;align-items:center;cursor:default;flex:1;');
  const fd = foxSt.data, fs = foxCurrent();
  if (!uid) { fl.appendChild(psEl('span', 'color:var(--dim);', 'Pon tu UID de Fox para bajar tus partidas')); return fl; }
  if (!fs) {
    fl.appendChild(psEl('span', 'color:var(--dim);', foxSt.inflight ? 'Fox: consultando…' : 'Fox: sin datos'));
    if (foxSt.err) fl.title = foxSt.err;
    return fl;
  }
  fl.appendChild(psEl('span', 'color:var(--gold);', `Fox ${fs.rank}`));
  const dots = psEl('span', 'letter-spacing:1px;');
  fs.cells.forEach(c => dots.appendChild(psEl('span', `color:${c === 'w' ? 'var(--ok-bright)' : c === 'l' ? '#d45030' : 'var(--dim2)'};`, c === 'p' ? '○' : '●')));
  if (fs.cells.length) fl.appendChild(dots);
  if (fs.up) fl.appendChild(psEl('span', 'color:var(--ok-bright);', '↑' + fs.up));
  if (fs.down) fl.appendChild(psEl('span', 'color:var(--dim);', '↓' + fs.down));
  const tip = fs.tip.slice();
  if (fd.fetched_at) tip.push('Consultado: ' + new Date(fd.fetched_at).toLocaleString());
  if (foxSt.err) { tip.push(`⚠ ${foxSt.err} (datos anteriores)`); fl.appendChild(psEl('span', 'color:var(--gold);', '⚠')); }
  fl.title = tip.join('\n');
  return fl;
}
function renderFoxStats() {
  const body = document.getElementById('ai-stats-body'); if (!body || !db) return;
  const acc = foxAccount(), scroll = body.scrollTop;
  const typing = document.activeElement && document.activeElement.id === 'fox-uid' ? document.activeElement.value : null;   // no perder lo que se está escribiendo
  body.textContent = '';
  const top = psEl('div', 'display:flex;flex-wrap:wrap;gap:8px;align-items:center;');
  top.appendChild(foxRankLine());
  if (acc.account) {
    const im = foxSt.imp, bt = psEl('button', null, im ? (im.total ? `⏳ ${im.done}/${im.total}` : '⏳') : '⟳'); bt.className = 'ctrl-btn'; bt.id = 'fox-import';
    bt.disabled = !!im;
    bt.title = ['Bajar ahora las partidas nuevas (también se bajan solas una vez al día)',
      acc.last_ok_at && 'Última bajada: ' + new Date(acc.last_ok_at).toLocaleString(), acc.last_error && `⚠ ${acc.last_error}`].filter(Boolean).join('\n');
    if (acc.last_error && !im) bt.style.color = 'var(--gold)';
    bt.addEventListener('click', foxImport);
    top.appendChild(bt);
  }
  const uIn = psEl('input', 'width:90px;font-family:var(--mono);font-size:10px;background:var(--bg);color:var(--text);border:1px solid var(--border2);padding:3px 4px;border-radius:2px;');
  uIn.id = 'fox-uid'; uIn.type = 'text'; uIn.inputMode = 'numeric'; uIn.placeholder = 'UID'; uIn.value = typing != null ? typing : acc.account || '';
  uIn.title = 'Tu número de usuario de Fox (sale en tu perfil). Se guarda en el servidor.';
  uIn.addEventListener('change', () => {
    const v = uIn.value.trim();
    if (v && !/^\d{1,12}$/.test(v)) { alert('UID de Fox no válido: solo números.'); uIn.value = foxAccount().account || ''; return; }
    if (v !== (foxAccount().account || '')) { uIn.blur(); foxSetAccount(v); }
  });
  top.appendChild(uIn);
  body.appendChild(top);
  if (foxSt.msg) { const m = psEl('div', `font-family:var(--mono);font-size:10px;margin-top:6px;color:${foxSt.msg.startsWith('⚠') ? 'var(--gold)' : 'var(--dim)'};`, foxSt.msg); m.id = 'fox-msg'; body.appendChild(m); }
  const games = acc.account ? localMyGames('fox', acc.account) : [];
  const cards = games.map(mgCardServer);
  const entries = gsFromServer(games, localMetrics());
  if (cards.length) gsRender(body, entries, cards, true, (foxCurrent() || {}).rank);   // ES3
  mgRenderHistory(body, cards, (id) => { localMyGameDelete(id); scheduleSaveDB(); tryAutoSync(true).catch(() => { }); renderPlayStats(); }, entries, true);
  if (typing != null) uIn.focus();
  body.scrollTop = scroll;
  aiStatsPaintStatus();
}
