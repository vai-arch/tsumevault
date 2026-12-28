// TsumeVault — josekis del día (docs/WORKPLAN_JOSEKI_DIARIO.md). Fila «joseki 🖼» de los pendientes de Review: la foto
// final de una rama limpia, en una orientación al azar, para reproducirla en la esquina opuesta con los dos colores. La
// práctica es la de la pestaña Joseki (jsPr…, con from = 'review'); aquí, qué rama toca, el registro y la fila. Sin SM-2.
// Se carga tras board_core.js y my_games.js (psEl); usa dbQuery, syncFetch, jsPr… de la página.
const JD_PER_DAY = 3;   // al día, si no se ha cambiado en ⚙; lo que no se hace se acumula
const JD_COLS = ['uuid', 'at', 'day', 'kind', 'branch', 'data'];

// ── Puras ──
// La secuencia identifica la rama: alargarla en el SGF la convierte en otra; cambiar comentarios o nombres, no.
function jdBranchId(stack) {
  return stack.map(n => n.ctx ? '+' + ['B', 'W'].map(c => c + [...(n.ctx[c] || [])].sort().join('')).join('') : n.c + n.m).join(' ');
}
const jdDayNum = (day) => Math.round(Date.parse(day + 'T00:00:00Z') / 864e5);
const jdTries = (log) => log.filter(r => r.kind === 'try');
function jdPerDay(log, day) {   // cuántas al día en esa fecha: el último cambio hecho ese día o antes
  let n = JD_PER_DAY;
  for (const r of log) if (r.kind === 'perday' && r.day <= day) n = r.data.n;
  return n;
}
function jdPending(log, today) {   // se acumula desde el día de la primera; los de más no adelantan los de mañana
  const tries = jdTries(log);
  if (!tries.length) return jdPerDay(log, today);
  let due = 0;
  for (let d = jdDayNum(tries[0].day), end = jdDayNum(today); d <= end; d++) due += jdPerDay(log, new Date(d * 864e5).toISOString().slice(0, 10));
  return Math.max(0, due - tries.filter(r => !r.data.extra).length);
}
function jdHash(s) { let h = 2166136261; for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619) >>> 0; return h; }
// Rama que toca. Se alternan una de las falladas (la que más lleva esperando) y una por turno (primero las que no han
// salido nunca, mezcladas pero siempre en el mismo orden; luego la que más lleva sin salir). Las de hoy no se repiten
// mientras quede otra. Con el mismo registro sale la misma: al salir a medias, espera.
function jdPick(branches, log, today) {
  const last = {}, tries = jdTries(log);
  tries.forEach((r, i) => { last[r.branch] = { i, ok: r.data.ok, today: r.day === today }; });
  const age = (b) => last[b.id] ? last[b.id].i : -1, old = (a, b) => age(a) - age(b) || jdHash(a.id) - jdHash(b.id);
  const free = branches.filter(b => !last[b.id] || !last[b.id].today), pool = free.length ? free : branches;
  const failed = pool.filter(b => last[b.id] && !last[b.id].ok).sort(old), turn = pool.filter(b => !last[b.id] || last[b.id].ok).sort(old);
  return (tries.length % 2 ? [turn[0], failed[0]] : [failed[0], turn[0]]).find(Boolean) || null;
}

// ── Registro y sincronización (solo se añade) ──
function jdLog() { return dbQuery(`SELECT ${JD_COLS.join(', ')} FROM joseki_log ORDER BY at, rowid`, []).map(r => ({ ...r, data: JSON.parse(r.data) })); }
function jdAdd(kind, branch, data) {
  dbExec(`INSERT INTO joseki_log (${JD_COLS.join(', ')}, synced) VALUES (?,?,?,?,?,?,0)`, [makeUUID(), new Date().toISOString(), localDateStr(), kind, branch, JSON.stringify(data)]);
  scheduleSaveDB(); jdSync();
}
function jdSync() {   // con otra sincronización en marcha, al terminar esa
  if (syncInProgress) setTimeout(jdSync, 1500); else tryAutoSync(true).catch(() => { });
}
async function syncJosekiLog(cursorUpdates) {
  const T0 = '1970-01-01T00:00:00Z';
  const since = dbQueryOne('SELECT 1 AS x FROM joseki_log WHERE synced=1 LIMIT 1', []) ? (getSyncMeta('last_joseki_log_sync') || T0) : T0;
  const r = await syncFetch(`/sync/joseki_log/pull?since=${encodeURIComponent(since)}`, { signal: AbortSignal.timeout(15000) });
  if (!r.ok) return;   // servidor antiguo
  let cur = since;
  for (const l of (await r.json()).log || []) { if (l.server_at > cur) cur = l.server_at; dbExec(`INSERT OR IGNORE INTO joseki_log (${JD_COLS.join(', ')}, synced) VALUES (?,?,?,?,?,?,1)`, JD_COLS.map(c => l[c])); }
  const pend = dbQuery(`SELECT ${JD_COLS.join(', ')} FROM joseki_log WHERE synced=0`, []);
  if (pend.length) {
    const p = await syncFetch('/sync/joseki_log/push', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ log: pend }), signal: AbortSignal.timeout(15000) });
    if (p.ok) for (const l of pend) dbExec('UPDATE joseki_log SET synced=1 WHERE uuid=?', [l.uuid]);
  }
  if (cur > since) cursorUpdates['last_joseki_log_sync'] = cur;
}

// ── Fila en Review y ajuste ──
function jdRow(box) {   // la llama renderGlobalPending con la rejilla nombre · nivel · ▶ · pendientes; false = sin fila
  const log = jdLog(), today = localDateStr(), n = jdPending(log, today);
  if (!jdPerDay(log, today)) return false;
  const name = psEl('span', 'color:var(--dim);', 'joseki 🖼'); name.title = 'Josekis del día: la foto final de una rama, para reproducirla en la esquina opuesta con los dos colores';
  const c = psEl('span', `grid-column:4;text-align:right;color:${n ? 'var(--gold)' : 'var(--ok-bright)'};cursor:pointer;`, n ? n + ' pending' : '✓ done');
  c.id = 'jd-count'; c.title = n ? 'Empezar' : 'Hacer más hoy: no adelantan los de mañana'; c.onclick = jdStart;
  box.append(name, c);
  return true;
}
function jdInitCfg() {
  const inp = document.getElementById('cfg-joseki-day'), now = () => jdPerDay(jdLog(), localDateStr());
  inp.addEventListener('focus', () => { inp.value = now(); });
  inp.addEventListener('change', () => {
    const v = parseInt(inp.value);
    if (v >= 0 && v <= 99 && v !== now()) { jdAdd('perday', null, { n: v }); renderGlobalPending(); }
    inp.value = now();
  });
}
function jdShowCfg() { const inp = document.getElementById('cfg-joseki-day'); if (inp && document.activeElement !== inp) inp.value = jdPerDay(jdLog(), localDateStr()); }

// ── Sesión: usa el tablero y la práctica de la pestaña Joseki ──
let jdSt = null;        // {branches, total, done, extra, saved: lo que había en el visor}
let jdStarting = false;
const jdActive = () => !!jdSt && !!jsPr && jsPr.from === 'review';   // abrir un fichero en la pestaña termina la sesión
async function jdLoad() {   // ramas limpias de todos los ficheros; la misma secuencia en dos ficheros cuenta una vez
  const r = await fetch(SGF_BASE + 'joseki/manifest.json', { cache: 'no-store' });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  const out = new Map();
  for (const entry of (await r.json()).files || []) {
    const data = await jsFetchFile(entry);
    for (const stack of jsCleanLeaves(data.root, [])) { const id = jdBranchId(stack); if (!out.has(id) && !jsOverlaps(stack, 0)) out.set(id, { id, stack, entry, data }); }
  }
  return [...out.values()];
}
async function jdStart() {
  if (jdStarting) return;
  if (jdActive()) { jdOpen(); return; }   // había una a medias
  jdStarting = true;
  try {
    const branches = await jdLoad();
    if (!branches.length) throw new Error('no hay ramas limpias');
    const n = jdPending(jdLog(), localDateStr());
    jdSt = { branches, total: n, done: 0, extra: n === 0, saved: { jsEntry, jsData, jsStack, jsSym } };
    jdPut(); jdOpen();
  } catch (e) { console.warn('jdStart', e); alert('No se pueden cargar los josekis: ' + e.message); }
  finally { jdStarting = false; }
}
function jdPut() {   // prepara la rama que toca (la pinta quien llama)
  const b = jdPick(jdSt.branches, jdLog(), localDateStr());
  jsLeaveModes();
  jsEntry = b.entry; jsData = b.data; jsStack = []; jsSym = Math.floor(Math.random() * 8); jsNotice = '';
  jdSt.id = b.id;
  jsPrSet(b.stack, 'review');
}
function jdOpen() { closeMobilePanel(); switchTab('josekis'); switchToBoard(); }
function jdDone(pr) {   // la llama la práctica al completar la rama; repetirla después no cuenta
  if (pr.saved || !jdSt) return;
  pr.saved = true; jdSt.done++;
  jdAdd('try', jdSt.id, jdSt.extra ? { ok: !pr.miss, extra: true } : { ok: !pr.miss });
}
const jdLeft = () => jdSt.extra || jdSt.done < jdSt.total;
function jdLabel(pr) { const k = jdSt.done + (pr.saved ? 0 : 1); return jdSt.extra ? '+' + k : k + '/' + jdSt.total; }
function jdNext() { if (!jdLeft()) { jdExit(); return; } jdPut(); jsShowBar(); jsRedraw(); }
function jdExit() {   // vuelve a Review y deja el visor de la pestaña como estaba
  const s = jdSt.saved;
  jdSt = null; jsLeaveModes();
  jsEntry = s.jsEntry; jsData = s.jsData; jsStack = s.jsStack; jsSym = s.jsSym;
  switchTab('review'); renderGlobalPending(); refreshReviewMaturity(); switchToPanel();
}
