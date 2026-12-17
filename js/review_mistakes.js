// TsumeVault — repaso de los 3 errores más caros de una partida (docs/WORKPLAN_PARTIDAS.md, sección 8).
// Se juega sobre el visor de partidas (game_viewer.js): gmCurrentGame.rv = true oculta sus controles
// (darían la respuesta) y onRender pinta encima las marcas del repaso. El servidor elige los errores
// (/ai/review) y dice cuánto pierde cada jugada (/ai/review_move). Se carga tras my_games.js.
const RV_TRIES = 2;        // intentos por error antes de enseñar la respuesta
const RV_PV_MAX = 7;       // jugadas de la mejor secuencia que se pintan
// {card, list, i, tries, shown, ok, misses: [{v, loss}], mine (mi acierto), busy, msg, res}; null = sin repaso
let rvSt = null;

// ── Puras ──
function rvScore(result) {   // '[{n,ok,tries}]' → {ok, total} o null
  try { const r = JSON.parse(result); return Array.isArray(r) ? { ok: r.filter(x => x.ok).length, total: r.length } : null; } catch (e) { return null; }
}
function rvBtnText(rev) {
  const s = rev && rvScore(rev.result);
  return !s ? '🎓' : s.total ? `🎓 ${s.ok}/${s.total}` : '🎓 –';
}
function rvBtnTitle(rev) {
  const s = rev && rvScore(rev.result);
  if (!s) return 'Repasar tus 3 errores más caros';
  return (s.total ? `Repasada el ${mgDateText(rev.reviewed_at).day}: acertaste ${s.ok} de ${s.total}` : 'Repasada: sin errores de 6 puntos o más') + '. Toca para repetir';
}
const rvNum = (v) => String(Math.round(v * 10) / 10);
// Texto de la barra: {text, color}
function rvBarText(st) {
  const m = st.list[st.i], head = `${st.i + 1}/${st.list.length} · `, dot = m.color === 'B' ? '●' : '○';
  if (st.busy) return { text: head + '⏳ mirando…', color: 'var(--dim)' };
  if (st.msg) return { text: head + st.msg, color: 'var(--gold)' };
  if (st.shown) return st.ok ? { text: head + (st.tries > 1 ? '✓ a la segunda' : '✓ a la primera'), color: 'var(--ok-bright)' } : { text: head + '✕', color: 'var(--accent)' };
  if (st.misses.length) return { text: `${head}−${rvNum(st.misses[st.misses.length - 1].loss)} · otro intento`, color: 'var(--accent)' };
  return { text: `${head}${dot} te toca`, color: 'var(--text)' };
}
// Explicación tras enseñar la respuesta: lo jugado en la partida, lo intentado ahora y la mejor.
function rvAnswerLines(st) {
  const m = st.list[st.i], name = (v) => v === 'pass' ? 'pasar' : v, best = m.candidates[0].move;
  const out = [{ k: 'En la partida', v: `✕ ${name(m.played)} · −${rvNum(m.loss)}`, color: 'var(--accent)' }];
  const tried = st.misses.filter(x => x.v !== m.played).map(x => `${x.v} −${rvNum(x.loss)}`);
  if (tried.length) out.push({ k: 'Probaste', v: tried.join(' · '), color: 'var(--dim)' });
  if (st.mine && st.mine.v !== best) out.push({ k: 'Tu acierto', v: `${st.mine.v} · −${rvNum(st.mine.loss)}`, color: 'var(--ok-bright)' });
  out.push({ k: 'La mejor', v: name(best), color: 'var(--ok-bright)' });
  return out;
}

// ── BD y sincronización (tabla game_reviews, creada en la página; LWW como ai_games) ──
const REVIEW_COLS = ['id', 'reviewed_at', 'result', 'updated_at'];
function localReviews() {
  const out = {};
  for (const r of dbQuery('SELECT id, reviewed_at, result FROM game_reviews', [])) out[r.id] = r;
  return out;
}
function localReviewSave(id, result) {
  const prev = dbQueryOne('SELECT updated_at FROM game_reviews WHERE id=?', [id]), now = focusStamp(prev && prev.updated_at);
  dbExec('INSERT OR REPLACE INTO game_reviews (id, reviewed_at, result, updated_at, synced) VALUES (?,?,?,?,0)', [id, now, JSON.stringify(result), now]);
}
async function syncGameReviews(cursorUpdates) {
  const have = (dbQueryOne('SELECT COUNT(*) AS c FROM game_reviews WHERE synced=1', [])?.c || 0) > 0;
  const last = have ? (getSyncMeta('last_game_reviews_sync') || '1970-01-01T00:00:00Z') : '1970-01-01T00:00:00Z';
  const r = await syncFetch(`/sync/game_reviews/pull?since=${encodeURIComponent(last)}`, { signal: AbortSignal.timeout(15000) });
  if (!r.ok) return;   // servidor antiguo
  let cursor = last;
  for (const g of ((await r.json()).game_reviews || [])) {
    if (g.server_at > cursor) cursor = g.server_at;
    const ex = dbQueryOne('SELECT updated_at FROM game_reviews WHERE id=?', [g.id]);
    if (!ex || g.updated_at > ex.updated_at) dbExec('INSERT OR REPLACE INTO game_reviews (id, reviewed_at, result, updated_at, synced) VALUES (?,?,?,?,1)', REVIEW_COLS.map(c => g[c]));
  }
  const pend = dbQuery(`SELECT ${REVIEW_COLS.join(', ')} FROM game_reviews WHERE synced=0`, []);
  if (pend.length) {
    const p = await syncFetch('/sync/game_reviews/push', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ game_reviews: pend }), signal: AbortSignal.timeout(15000) });
    if (!p.ok) return;
    for (const g of pend) dbExec('UPDATE game_reviews SET synced=1 WHERE id=? AND updated_at=?', [g.id, g.updated_at]);
  }
  if (cursor > last) cursorUpdates['last_game_reviews_sync'] = cursor;
}

// ── Repaso ──
async function rvStart(card, btn) {
  if (btn) { if (btn.disabled) return; btn.disabled = true; }
  let d;
  try { d = await aiPost('/ai/review', { id: card.id }, 20000); }
  catch (e) { alert('No se pudo abrir el repaso: ' + foxErrText(e)); return; }
  finally { if (btn) btn.disabled = false; }
  if (!playStatsOpen()) return;   // se cerró la ventana mientras respondía
  if (d.state !== 'ready') { alert('Esta partida todavía se está analizando.'); return; }
  if (!d.mistakes.length) {
    rvSave(card.id, []);
    renderPlayStats();
    alert('Sin errores de 6 puntos o más en esta partida. 👏');
    return;
  }
  await mgOpenViewer(card, { rv: true, onRender: rvPaint });
  rvSt = { card, list: d.mistakes, i: 0, res: [] };   // después de abrir: mgOpenViewer cierra el repaso anterior
  rvReset();
  rvGoto();
}
function rvReset() { Object.assign(rvSt, { tries: 0, shown: false, ok: false, misses: [], mine: null, busy: false, msg: '', pend: null }); }
function rvActive() { return !!(rvSt && gmActive && gmCurrentGame && gmCurrentGame.rv); }
function rvGoto() { anGoToMove(rvSt.list[rvSt.i].n - 1); }   // la posición justo antes de mi jugada
function rvSave(id, result) { localReviewSave(id, result); scheduleSaveDB(); tryAutoSync(true).catch(() => { }); }

// Lo llama el visor al final de cada repintado: marcas, toques y barra.
function rvPaint() {
  if (!rvSt) return;
  window._boardClickHandler = rvTap;   // sin _gm: ni mitades, ni rueda, ni flechas
  const st = rvSt, m = st.list[st.i], pos = gmGame.getPosition(), mine = m.color === 'B' ? 1 : -1;
  const mark = (v, o) => { const p = aiFromGtp(v); if (p && pos.get(p.x, p.y) === 0) wgoBoard.addObject(Object.assign({ x: p.x, y: p.y }, o)); };
  const red = '#e0442a', X = { type: 'MA', c: red, lineWidth: 2 };
  if (!st.shown) {
    st.misses.forEach(x => mark(x.v, X));
    if (st.pend) mark(st.pend, { c: mine, type: 'outline' });
    if (st.busy && st.busy !== true) mark(st.busy, { c: mine });
  } else {
    const pv = m.candidates[0].pv.slice(0, RV_PV_MAX), seen = new Set();
    pv.forEach((v, k) => {
      if (v === 'pass' || seen.has(v)) return;   // un punto repetido (capturas, ko): vale su primera jugada
      seen.add(v);
      const c = k % 2 === 0 ? mine : -mine;
      mark(v, { c });
      mark(v, { type: WGo.Board.drawHandlers['LB'], text: String(k + 1), c: k === 0 ? (c === 1 ? '#7dff8a' : '#0a7a1c') : c === 1 ? '#fff' : '#000' });
    });
    if (!seen.has(m.played)) { mark(m.played, { c: mine, type: 'outline' }); mark(m.played, X); }
    if (st.mine && !seen.has(st.mine.v)) mark(st.mine.v, { type: 'CR', c: '#1a9a2c', lineWidth: 2 });
  }
  rvBar();
}
function rvBar() {
  const box = document.getElementById('rv-controls'); if (!box || !rvSt) return;
  const st = rvSt, t = rvBarText(st), last = st.i === st.list.length - 1;
  const s = document.getElementById('rv-text'); s.textContent = t.text; s.style.color = t.color;
  document.getElementById('rv-show').style.display = st.shown ? 'none' : '';
  const nx = document.getElementById('rv-next');
  nx.style.display = st.shown ? '' : 'none'; nx.textContent = last ? '✔' : '→'; nx.title = last ? 'Terminar y volver al listado' : 'Siguiente error';
  const a = document.getElementById('rv-answer'); a.textContent = ''; a.style.display = st.shown ? '' : 'none';
  if (st.shown) for (const l of rvAnswerLines(st)) { const d = psEl('div', null, l.k + ': '); d.appendChild(psEl('span', `color:${l.color};`, l.v)); a.appendChild(d); }
}
function rvTap(x, y) {
  if (!rvActive()) return;
  const st = rvSt, m = st.list[st.i], v = aiToGtp(x, y);
  if (st.shown || st.busy || st.misses.some(k => k.v === v) || gmGame.getPosition().get(x, y) !== 0) return;
  if (tapConfirm && st.pend !== v) { st.pend = v; st.msg = ''; gmRenderCurrentNode(); return; }   // mismo ajuste de doble toque que en los problemas
  rvTry(v, m);
}
async function rvTry(v, m) {
  const st = rvSt, i = st.i;
  st.pend = null; st.msg = ''; st.busy = v;
  playStoneSound(false); gmRenderCurrentNode();
  let d = null, err = '';
  try { d = await aiPost('/ai/review_move', { id: st.card.id, n: m.n, move: v }, 60000); }
  catch (e) { err = /illegal/.test(e.message) ? 'jugada ilegal' : '⚠ ' + foxErrText(e); }
  if (rvSt !== st || st.i !== i || st.shown) return;   // se salió, se pasó de error o se pidió la respuesta
  st.busy = false;
  if (err) st.msg = err;        // no gasta intento
  else {
    st.tries++;
    if (d.ok) { st.mine = { v, loss: d.loss }; rvReveal(true); return; }
    st.misses.push({ v, loss: d.loss });
    if (st.tries >= RV_TRIES) { rvReveal(false); return; }
    playSound('wrong');
  }
  if (rvActive()) gmRenderCurrentNode();
}
function rvReveal(ok) {
  const st = rvSt; if (!st || st.shown) return;
  Object.assign(st, { shown: true, ok, busy: false, msg: '', pend: null });
  st.res.push({ n: st.list[st.i].n, ok, tries: st.tries });
  playSound(ok ? 'right' : 'wrong');
  if (rvActive()) gmRenderCurrentNode();
}
function rvNext() {
  const st = rvSt; if (!st || !st.shown) return;
  if (st.i < st.list.length - 1) { st.i++; rvReset(); rvGoto(); return; }
  rvSave(st.card.id, st.res);
  mgBackToList();
}
// Fin del repaso (terminado o a medias): la partida queda abierta en Games como si se hubiera abierto con 👁.
function rvLeave() {
  if (!rvSt) return;
  const c = rvSt.card; rvSt = null;
  if (gmCurrentGame && gmCurrentGame.rv) { Object.assign(gmCurrentGame, { rv: false, onRender: null, uuid: c.id }); gmShowMode(); }
}
// Al volver a la pestaña Games con un repaso a medias: el tablero lo pudo usar otra pestaña.
function rvResume() {
  if (!rvSt || !gmCurrentGame || !gmCurrentGame.rv) return;
  if (!wgoBoard || boardSize !== 19) initBoard(19);
  gmRenderCurrentNode(); gmUpdateControls();
}
