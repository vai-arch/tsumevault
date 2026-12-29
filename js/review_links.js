// TsumeVault — filas «video» y «play» al final de los pendientes de Review: accesos a mano, no deberes (ni cuentan ni se
// acumulan). Se ponen en gris cuando hoy ya se ha visto un vídeo o terminado una partida contra la IA, y siguen funcionando.
// Lo usa tsumevault.html. Vídeos: /videos/library del servidor (server/videos_api.py); partidas: aiPendingGames (js/ai_pure.js).

// ══ Funciones puras (tests/test_review_links.js) ══
// first: primera página de la biblioteca sin ver (lo que está a medias va delante); seen: el último visto (o ninguno)
function rlVideoState(first, seen, today) {
  const last = seen.videos[0];
  return {
    half: first.videos.find(v => v.half && v.state !== 'gone') || null, total: first.total,
    doneToday: !!(last && last.seen_at && localDateStr(new Date(last.seen_at)) === today),
  };
}
function rlPlayedToday(games, today) {
  return games.some(g => !g.deleted && !aiIsHumanLevel(g.ai_level) && localDateStr(new Date(g.played_at)) === today);
}
function rlRandom(list) { return list[Math.floor(Math.random() * list.length)]; }

// ══ Filas ══
let rlVideo = null, rlVideoBusy = false;   // null: aún no se sabe, o sin conexión: no hay fila
function rlRow(box, id, name, level, btnText, gray, title, onclick) {   // rejilla de renderGlobalPending: nombre · nivel · ▶ · pendientes
  const n = psEl('span', 'grid-column:1;color:var(--dim);', name); n.title = title;
  box.appendChild(n);
  if (level) { const l = psEl('span', 'grid-column:2;text-align:right;color:var(--dim);', level); l.title = 'Nivel objetivo (estadísticas de Play)'; box.appendChild(l); }
  const b = psEl('button', `grid-column:3;background:transparent;border:1px solid var(--border2);color:${gray ? 'var(--dim2)' : 'var(--gold)'};cursor:pointer;font-size:10px;line-height:1;padding:2px 6px;border-radius:2px;${gray ? 'opacity:.4;' : ''}`, btnText);
  b.id = id; b.title = title; b.onclick = onclick;
  box.appendChild(b);
}
function rlRows(box) {   // la llama renderGlobalPending; false = ninguna fila
  const v = rlVideoRow(box), p = rlPlayRow(box);
  return v || p;
}
function rlVideoRow(box) {
  const s = rlVideo;
  if (!s || !s.total) return false;
  const what = s.half ? `Seguir: ${s.half.title}` : `Un vídeo al azar de los ${s.total} que no has visto`;
  rlRow(box, 'rl-video', 'video', '', '▶', s.doneToday, (s.doneToday ? 'Hoy ya has visto uno\n' : '') + what, rlVideoGo);
  return true;
}
const rlLibrary = async (q) => {
  const r = await syncFetch('/videos/library?' + q, { signal: AbortSignal.timeout(8000) });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
};
async function rlVideoFetch() {
  const [first, seen] = await Promise.all([rlLibrary('seen=0&limit=20'), rlLibrary('seen=1&limit=1')]);
  return rlVideoState(first, seen, localDateStr());
}
async function rlRefresh() {
  try { rlVideo = await rlVideoFetch(); } catch (e) { rlVideo = null; }
  renderGlobalPending();
}
async function rlVideoPick() {   // el que está a medias o, si no hay, uno al azar sin ver
  const s = await rlVideoFetch();
  if (s.half) return s.half;
  for (let i = 0; s.total && i < 5; i++) {   // los que ya no están en YouTube no valen: se prueba con otro
    const v = (await rlLibrary('seen=0&limit=1&offset=' + Math.floor(Math.random() * s.total))).videos[0];
    if (v && v.state !== 'gone') return v;
  }
  return null;
}
async function rlVideoGo() {
  if (rlVideoBusy) return;
  rlVideoBusy = true;
  try {
    const v = await rlVideoPick();
    if (!v) { alert('No hay vídeos por ver en la biblioteca.'); return; }
    window.location.href = 'videos.html#v=' + encodeURIComponent(v.id);
  } catch (e) { alert('Los vídeos necesitan conexión con el servidor.'); } finally { rlVideoBusy = false; }
}
function rlPlayPending() {
  const cfg = aiStatsCfg(), t = aiRankIdx(cfg.target), games = localAiGames();
  return { games, target: cfg.target, pending: aiPendingGames(aiGrid(games), aiLadder(games, cfg.rules), t, aiStrengths) };
}
function rlPlayRow(box) {
  const { games, target, pending } = rlPlayPending(), cur = aiLoad(), going = cur && cur.status !== 'done';
  if (!pending.length && !going) return false;
  const gray = !going && rlPlayedToday(games, localDateStr()), n = pending.length;
  const what = going ? 'Seguir la partida que tienes a medias' : `Una al azar de las ${n} partidas que faltan para superar ${aiLevelLabel(target)}`;
  rlRow(box, 'rl-play', 'play', aiLevelLabel(target), n ? `▶ ${n}` : '▶', gray, (gray ? 'Hoy ya has jugado una\n' : '') + what, rlPlayGo);
  return true;
}
function rlPlayGo() {
  const cur = aiLoad();
  if (cur && cur.status !== 'done') { switchTab('play'); if (aiGame) switchToBoard(); return; }
  const p = rlRandom(rlPlayPending().pending);
  if (p) aiStartFromCell(p.level, p.h);   // pide confirmación, como al tocar una casilla de la rejilla
}
