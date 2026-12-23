// TsumeVault — archivo de partidas (AR3b, docs/WORKPLAN_ARCHIVO.md). Lo usa archive.html, después de
// board_core.js, ai_pure.js y game_viewer.js (tablero, visor y análisis compartidos con tsumevault.html).
//
// Árbol torneo → edición → sección → fase (agrupado por país) + filtros por todo el archivo (jugador con
// alias y color, enfrentamientos, años, solo con SGF) + lista. Las partidas sin SGF salen en gris y no hacen
// nada al tocarlas (Victor las baja con los games_pendientes.txt). Datos: /archive/* del servidor, con el
// mismo token que la app; el árbol y las listas abiertas quedan en caché para usarlos sin conexión.

// ══ Funciones puras (tests/test_archive_page.js) ══
const AR_STATE_KEY = 'archive_state_v1';
const AR_CACHE = 'tsumevault-archive-data';
const AR_PAGE = 200;
const AR_COUNTRIES = [['japan', 'Japan'], ['korea', 'Korea'], ['china', 'China'], ['taiwan', 'Taiwan'], ['international', 'International'], ['other', 'Other']];

function arEmptyState() {
  // tab: pestaña de la izquierda ('archive' | 'follow'); fol: solo torneos seguidos en el árbol;
  // res: se ven los resultados (false = sin spoilers en ninguna vista);
  // br: las eliminatorias, como cuadro (false = lista de partidas);
  // fv: vista de seguimiento abierta en el centro ({k:'edition', id} | {k:'champions', t} | {k:'audit'}) o null
  return { t: null, e: null, s: null, ph: null, p1: null, color: 'any', p2: null, y1: '', y2: '', sgf: false, tab: 'archive', fol: false, res: true, br: true, fv: null };
}

// el estado guardado puede venir de otra versión o estar roto: solo se acepta lo que tiene la forma esperada
function arSanitizeState(o) {
  const s = arEmptyState();
  if (!o || typeof o !== 'object') return s;
  if (typeof o.t === 'string') s.t = o.t;
  if (Number.isInteger(o.e)) s.e = o.e;
  if (Number.isInteger(o.s)) s.s = o.s;
  if (typeof o.ph === 'string' && s.s !== null) s.ph = o.ph;
  for (const k of ['p1', 'p2']) if (o[k] && Number.isInteger(o[k].id) && typeof o[k].name === 'string') s[k] = { id: o[k].id, name: o[k].name };
  if (['any', 'b', 'w'].includes(o.color)) s.color = o.color;
  for (const k of ['y1', 'y2']) if (typeof o[k] === 'string' && /^\d{0,4}$/.test(o[k])) s[k] = o[k];
  s.sgf = o.sgf === true;
  if (!s.p1) { s.p2 = null; s.color = 'any'; }
  if (o.tab === 'follow') s.tab = 'follow';
  s.fol = o.fol === true;
  s.res = o.res !== false;
  s.br = o.br !== false;
  s.fv = arSanitizeView(o.fv);
  return s;
}

function arSanitizeView(v) {
  if (!v || typeof v !== 'object') return null;
  if (v.k === 'edition' && Number.isInteger(v.id)) return { k: 'edition', id: v.id };
  if (v.k === 'champions' && typeof v.t === 'string' && v.t) return { k: 'champions', t: v.t };
  if (v.k === 'audit') return { k: 'audit' };
  if (v.k === 'agenda') return { k: 'agenda' };
  if (v.k === 'now') return { k: 'now' };
  if (v.k === 'new') return { k: 'new' };
  if (v.k === 'player' && Number.isInteger(v.id)) return { k: 'player', id: v.id };
  if (v.k === 'player' && typeof v.n === 'string' && v.n) return { k: 'player', n: v.n };
  if (v.k === 'ratings') return /^\d{4}-\d\d-\d\d$/.test(v.d || '') ? { k: 'ratings', d: v.d } : { k: 'ratings' };
  return null;
}

// hay algún filtro aparte de la selección del árbol
function arHasFilters(st) {
  return !!(st.p1 || st.p2 || /^\d{4}$/.test(st.y1) || /^\d{4}$/.test(st.y2) || st.sgf);
}

function arQuery(st, offset, limit) {
  const q = [];
  if (st.s !== null) q.push('section=' + st.s);
  else if (st.e !== null) q.push('edition=' + st.e);
  else if (st.t) q.push('tournament=' + encodeURIComponent(st.t));
  if (st.s !== null && st.ph !== null) q.push('phase=' + encodeURIComponent(st.ph));
  if (st.p1) {
    q.push('player=' + st.p1.id);
    if (st.p2) q.push('player2=' + st.p2.id);
    else if (st.color !== 'any') q.push('color=' + st.color);
  }
  if (/^\d{4}$/.test(st.y1)) q.push('year_from=' + st.y1);
  if (/^\d{4}$/.test(st.y2)) q.push('year_to=' + st.y2);
  if (st.sgf) q.push('has_sgf=1');
  q.push('offset=' + (offset || 0), 'limit=' + (limit || AR_PAGE));
  return '/archive/games?' + q.join('&');
}

// [[país, etiqueta, [torneos]]] en el orden de AR_COUNTRIES; dentro, el orden del servidor (nº de partidas)
function arGroupByCountry(tournaments) {
  const by = {};
  for (const t of tournaments || []) (by[t.country] = by[t.country] || []).push(t);
  const out = AR_COUNTRIES.filter(([c]) => by[c]).map(([c, label]) => [c, label, by[c]]);
  for (const c of Object.keys(by)) if (!AR_COUNTRIES.some(([k]) => k === c)) out.push([c, c, by[c]]);
  return out;
}

function arMatchTournament(t, text) {
  const q = (text || '').trim().toLowerCase();
  if (!q) return true;
  return [t.name, t.local, t.slug, ...(t.names || [])].some(x => x && String(x).toLowerCase().includes(q));
}

// nombre corto de una sección dentro de su edición: "52nd Meijin Title Match" → "Title Match"; "52nd Meijin" → ""
function arSectionShort(event, edition, tournament) {
  let s = ' ' + (event || '') + ' ';
  for (const w of [edition && edition.label, tournament && tournament.name]) if (w) s = s.split(' ' + w + ' ').join(' ');
  return s.trim();
}

// fases de una sección como filas del árbol: la tabla principal ('') y después las de t, con su recuento
function arPhaseRows(section) {
  if (!section.phases || !section.phases.length) return [];
  const named = section.phases.reduce((a, [, n]) => a + Number(n), 0);
  const rows = [{ ph: '', label: 'Main', n: Math.max(0, section.games - named) }];
  for (const [name, n] of section.phases) rows.push({ ph: name, label: name, n: Number(n) });
  return rows.filter(r => r.n > 0);
}

function arAbbrevPhase(p) {
  return (p || '').replace(/^Preliminary\b/, 'Prel.').replace(/^Qualifying\b/, 'Qual.').replace(/^Round\b/, 'R.');
}

function arFind(tree, st) {
  const t = st.t ? (tree.tournaments || []).find(x => x.slug === st.t) : null;
  const e = t && st.e !== null ? t.editions.find(x => x.id === st.e) : null;
  const s = e && st.s !== null ? e.sections.find(x => x.id === st.s) : null;
  return { t, e, s };
}

// "Meijin › 52nd › Preliminary B" y cuántas partidas tiene la selección (los recuentos del árbol)
function arCrumb(tree, st) {
  const { t, e, s } = arFind(tree, st);
  const parts = [];
  let total = null;
  if (t) { parts.push(t.name); total = t.games; }
  if (e) { parts.push(e.label || e.slug); total = e.games; }
  if (s) {
    const short = arSectionShort(s.event, e, t);
    if (short) parts.push(short);
    total = s.games;
    if (st.ph !== null) {
      const r = arPhaseRows(s).find(x => x.ph === st.ph);
      parts.push(st.ph === '' ? 'Main' : st.ph);
      total = r ? r.n : null;
    }
  }
  return { parts, total };
}

// ficha del torneo (kifumaster y, en los configurados, kifumaster/competiciones): null si no hay torneo elegido; con edición elegida añade su línea
function arTournamentCard(tree, st) {
  const { t, e } = arFind(tree, st);
  if (!t) return null;
  const fmt = n => Number(n || 0).toLocaleString('en-US');
  const games = n => `${fmt(n)} game${n === 1 ? '' : 's'}`;
  const nEd = (t.editions || []).length;
  const facts = [t.years || '', `${games(t.games)} · ${fmt(t.sgf)} with SGF`, `${nEd} edition${nEd === 1 ? '' : 's'}`].filter(Boolean);
  let edition = null;
  if (e) {
    const span = [e.from, e.to].filter(Boolean);
    const dates = span.length === 2 && span[0] !== span[1] ? `${span[0]} – ${span[1]}` : (span[0] || '');
    edition = [`${e.label || e.slug}: ${games(e.games)} · ${fmt(e.sgf)} with SGF`, dates].filter(Boolean).join(' · ');
  }
  const history = (Array.isArray(t.history) ? t.history : []).filter(x => typeof x === 'string' && x.trim());
  const info = new Map([...(t.info || []), ...((e && e.info) || [])]);   // lo de la edición elegida pisa lo general
  return { title: t.name, local: t.local && t.local !== t.name ? t.local : '', facts, edition, history, info: [...info] };
}

// lado ganador ('b' | 'w' | null) por el texto del resultado: «B+R», «W+0.5», «B+»
function arWinSide(g) {
  const m = /^\s*([BW])\+/i.exec(g.result || '');
  return m ? m[1].toLowerCase() : null;
}

// texto de una fila de la lista; global = búsqueda por todo el archivo (se añade torneo y edición);
// hide = sin resultado ni ganador
function arRowParts(g, ctx) {
  const extra = [];
  if (ctx.global && g.tournament_name) extra.push(`${g.tournament_name} ${g.edition || ''}`.trim());
  if (!ctx.phaseChosen && g.phase) extra.push(arAbbrevPhase(g.phase));
  const title = [g.event_name, g.phase ? 'Phase: ' + g.phase : '', ctx.hide ? '' : g.result_text || '', g.id, g.has_sgf ? '' : 'Not downloaded yet'].filter(Boolean).join('\n');
  return { date: g.date || '—', black: g.black || '?', white: g.white || '?', win: ctx.hide ? null : arWinSide(g), result: ctx.hide ? '' : g.result || '', extra: extra.join(' · '), title };
}

function arCountText(shown, total, filtered) {
  if (total === null || total === undefined || !filtered) return `${shown} game${shown === 1 ? '' : 's'}`;
  return `${shown} of ${total}`;
}

// ── seguimiento (funciones puras) ──
const AR_NIVEL = { titulo: 'Title', principal: 'Main', 'preliminar final': 'Final prelim.', preliminar: 'Prelim.' };

// texto del campeón: «Ichiriki Ryo · 4–1 title» / «Leader: X 2–1» / «Team league (GtE: Team Wonik)» / ''
function arChampText(ch, team, teamChampion) {
  if (team && ch && !ch.open && ch.id != null) return [ch.name, ch.score].filter(Boolean).join(' · ');   // un relevo: el país
  if (team) return teamChampion ? `Team league · ${teamChampion}` : 'Team league';
  if (!ch) return '';
  const how = { titulo: 'title match', final: 'final', ultima: 'last game', titular: 'titleholder in the next edition', liga: 'most wins' }[ch.source] || '';
  if (ch.open) return ch.leader ? `Leader: ${ch.leader.name}${ch.score ? ' ' + ch.score : ''}` : (ch.score ? `Title match ${ch.score}` : '');
  if (ch.id === undefined || ch.id === null) return ch.score ? `No champion yet (${ch.score})` : '';
  return [ch.name, [ch.score, how].filter(Boolean).join(' ')].filter(Boolean).join(' · ');
}

// una fila del panel: título, línea de detalle y estado; hide = sin marcadores ni campeones
function arFollowRow(r, hide) {
  const c = r.current;
  const bits = [];
  if (c) bits.push(`${c.label} · ${c.sgf}/${c.games} SGF`);
  if (r.also && hide) bits.push(`${r.also.label}: title match`);
  else if (r.also) bits.push(`${r.also.label}: ${r.also.score ? 'title ' + r.also.score : 'title match'}${r.also.leader ? ' ' + r.also.leader.name : ''}`);
  else if (!hide && c && c.open && (c.score || c.leader)) bits.push(arChampText({ open: true, leader: c.leader, score: c.score }));
  let champ;
  if (hide) champ = r.team ? 'Team league' : '';
  else if (r.team) champ = arChampText(null, true, r.team_champion);
  else if (r.champion) champ = `🏆 ${r.champion.name} (${r.champion.edition})`;
  else champ = 'champion unknown';
  return { title: r.name, sub: bits.join(' · '), champ, live: !!(c && c.open || r.also), last: c && c.last || '',
           next: r.next ? `▸ ${arShortDate(r.next.date)}${r.next.until ? '–' + arShortDate(r.next.until) : ''} · ${r.next.name}` : '' };
}

// resumen «Now»: los torneos seguidos que están en juego, una línea cada uno, lo más importante arriba
// (título/final, semis, fase principal, previa final, previa) y dentro, la próxima partida antes.
// hide = sin marcador ni líder
function arNowRows(tournaments, hide) {
  const out = [];
  for (const r of tournaments || []) {
    const c = r.current;
    const items = [];
    if (r.also) items.push({ ed: r.also, title: true });              // título de la edición anterior aún en juego
    if (c && c.open) items.push({ ed: c, title: false });
    for (const { ed, title } of items) {
      const ph = ed.phase || { text: title ? 'Title match' : 'In progress', rank: title ? 0 : 2 };
      let state = ph.text;
      if (!hide && !r.team && (ed.score || (ed.leader && ph.rank <= 1))) state += ` · ${ed.score || ''}${ed.leader ? ' ' + ed.leader.name : ''}`.replace(/ {2,}/g, ' ');
      const nx = r.next && (!r.next.edition_id || r.next.edition_id === ed.id || (!title && !r.also)) ? r.next : null;
      out.push({ name: r.name, country: r.country, edition: ed.label, id: ed.id, rank: title ? 0 : ph.rank, state,
                 sgf: `${ed.sgf}/${ed.games} SGF`,
                 next: nx ? `${arShortDate(nx.date)}${nx.until ? '–' + arShortDate(nx.until) : ''} · ${nx.name}` : '',
                 nextDate: nx ? nx.date : '9999', last: ed.last || '' });
    }
  }
  out.sort((a, b) => a.rank - b.rank || a.nextDate.localeCompare(b.nextDate) || b.last.localeCompare(a.last) || a.name.localeCompare(b.name));
  return out;
}

// etiqueta de la edición para «Now»: «52nd», «2026-2027» tal cual; un número suelto («31») → «31st»
function arEdLabel(l) {
  const v = String(l == null ? '' : l).trim();
  if (!/^\d+$/.test(v)) return v;
  const n = +v, t = n % 100;
  return v + (t >= 11 && t <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' }[n % 10] || 'th'));
}

const AR_NOW_GROUPS = ['Title matches & finals', 'Semifinals & quarterfinals', 'Main stage & leagues', 'Final preliminaries', 'Preliminaries'];

// «2027-01-13» → «Jan 13» (la página está en inglés)
const AR_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function arShortDate(d) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d || '');
  return m ? `${AR_MONTHS[+m[2] - 1]} ${+m[3]}` : (d || '');
}

// agenda: [[fecha, [eventos]]] por día, y si es pasado, hoy o futuro
function arAgendaDays(events, today) {
  const by = new Map();
  for (const v of events || []) { if (!by.has(v.date)) by.set(v.date, []); by.get(v.date).push(v); }
  return [...by.entries()].map(([d, list]) => ({ date: d, when: d < today ? 'past' : d === today ? 'today' : 'future', events: list }));
}

// tabla cruzada de una liga: jugadores ordenados por victorias y, para cada par, sus partidas;
// hide = por orden alfabético y sin marcas
function arCrossTable(games, hide) {
  const P = new Map();
  const add = (id, name) => { if (id !== null && id !== undefined && !P.has(id)) P.set(id, { id, name: name || '?', w: 0, l: 0 }); };
  for (const g of games) { add(g.black_id, g.black); add(g.white_id, g.white); }
  const cells = {};
  for (const g of games) {
    const loser = g.winner_id === null || g.winner_id === undefined ? null : (g.winner_id === g.black_id ? g.white_id : g.black_id);
    if (g.winner_id !== null && g.winner_id !== undefined) { P.get(g.winner_id).w++; P.get(loser).l++; }
    for (const [a, b] of [[g.black_id, g.white_id], [g.white_id, g.black_id]]) {
      const k = a + ',' + b;
      (cells[k] = cells[k] || []).push({ g, mark: hide ? 'none' : g.winner_id === a ? 'win' : g.winner_id === b ? 'loss' : 'none' });
    }
  }
  const players = [...P.values()].sort((x, y) => (hide ? 0 : y.w - x.w || x.l - y.l) || String(x.name).localeCompare(String(y.name)));
  return { players, cells };
}

// marcador de una serie por el título: [{id, name, n}] de más a menos victorias
function arSeries(games) {
  const P = new Map();
  for (const g of games) for (const [id, name] of [[g.black_id, g.black], [g.white_id, g.white]]) if (!P.has(id)) P.set(id, { id, name, n: 0 });
  for (const g of games) if (g.winner_id !== null && g.winner_id !== undefined && P.has(g.winner_id)) P.get(g.winner_id).n++;
  return [...P.values()].sort((a, b) => b.n - a.n || String(a.name).localeCompare(String(b.name)));
}

function arWinnerName(g) {
  return g.winner_id === g.black_id ? g.black : g.winner_id === g.white_id ? g.white : null;
}

// apellido o nombre corto para la cabecera de la tabla cruzada en pantallas estrechas
function arShortName(name, max) {
  const n = String(name || '?');
  return n.length <= (max || 12) ? n : n.slice(0, (max || 12) - 1) + '…';
}

// Resultados a la vista solo para la competición abierta (botón 👁), sin tocar el ajuste general. r = {k:'e', id} (una
// edición) o {k:'t', t} (la página de campeones: el torneo entero, con sus ediciones). ¿La vista fv está dentro?
// slug: torneo de la edición abierta.
function arRevealCovers(r, fv, slug) {
  if (!r || !fv) return false;
  if (r.k === 'e') return fv.k === 'edition' && fv.id === r.id;
  return (fv.k === 'champions' && fv.t === r.t) || (fv.k === 'edition' && slug === r.t);
}
const arRevealKey = (r) => r ? (r.k === 'e' ? 'e:' + r.id : 't:' + r.t) : '';

// ══ Página ══
let arTree = null, arState = arEmptyState(), arOpen = {}, arGames = [], arTotal = 0, arSeq = 0, arSelected = null, arInfoVisible = false;
let arFollow = null, arViewVisible = false, arViewSeq = 0;

function arLoadState() {
  try { arState = arSanitizeState(JSON.parse(lsGet(AR_STATE_KEY) || 'null')); } catch (e) { arState = arEmptyState(); }
  try { arOpen = JSON.parse(lsGet('archive_open_v1') || '{}') || {}; } catch (e) { arOpen = {}; }
}
function arSaveState() {
  lsSet(AR_STATE_KEY, JSON.stringify(arState));
  lsSet('archive_open_v1', JSON.stringify(arOpen));
}

// red primero; si falla, la copia en caché (Cache API). Devuelve {data, offline} o lanza el error
async function arFetchJson(path) {
  let cache = null;
  try { cache = await caches.open(AR_CACHE); } catch (e) { cache = null; }
  try {
    const r = await syncFetch(path, { signal: AbortSignal.timeout ? AbortSignal.timeout(15000) : undefined });
    if (r.status === 401) throw Object.assign(new Error('token'), { code: 401 });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    if (cache) { try { await cache.put(path, r.clone()); } catch (e) { /* sin sitio: da igual */ } }
    return { data: await r.json(), offline: false };
  } catch (err) {
    if (err.code === 401) throw err;
    const hit = cache ? await cache.match(path) : null;
    if (hit) return { data: await hit.json(), offline: true };
    throw err;
  }
}

function arEl(tag, cls, text) {
  const d = document.createElement(tag);
  if (cls) d.className = cls;
  if (text !== undefined) d.textContent = text;
  return d;
}

function arCount(n, sgf) {
  const c = arEl('span', 'ct');
  c.textContent = n + (sgf ? ' · ' : '');
  if (sgf) { const b = arEl('b', '', String(sgf)); c.appendChild(b); }
  c.title = `${n} games${sgf ? `, ${sgf} with SGF` : ''}`;
  return c;
}

function arRenderTree() {
  const box = document.getElementById('tree');
  box.innerHTML = '';
  if (!arTree) { box.appendChild(arEl('div', 'msg', 'Loading…')); return; }
  const text = document.getElementById('tree-filter').value;
  let any = false;
  for (const [, label, list] of arGroupByCountry(arTree.tournaments)) {
    const shown = list.filter(t => arMatchTournament(t, text) && (!arState.fol || t.seguido));
    if (!shown.length) continue;
    any = true;
    box.appendChild(arEl('div', 'tr-country', label));
    for (const t of shown) {
      const row = arEl('div', 'tr-row' + (arState.t === t.slug && arState.e === null ? ' sel' : ''));
      row.appendChild(arEl('span', 'nm', (arOpen[t.slug] ? '▾ ' : '▸ ') + t.name));
      if (t.seguido) { const st = arEl('span', 'star', '★'); st.title = 'Followed tournament'; row.appendChild(st); }
      if (t.local) row.appendChild(arEl('span', 'lc', t.local));
      row.appendChild(arCount(t.games, t.sgf));
      row.title = `${t.name}${t.local ? ' · ' + t.local : ''}${t.years ? ' · ' + t.years : ''}`;
      row.onclick = () => { arOpen[t.slug] = !arOpen[t.slug] || arState.t !== t.slug; arSelect({ t: t.slug, e: null, s: null, ph: null }); };
      box.appendChild(row);
      if (!arOpen[t.slug]) continue;
      for (const e of t.editions) {
        const er = arEl('div', 'tr-row tr-l1' + (arState.e === e.id && arState.s === null ? ' sel' : ''));
        er.appendChild(arEl('span', 'nm', e.label || e.slug));
        if (e.from) er.appendChild(arEl('span', 'lc', (e.from || '').slice(0, 4) + (e.to && e.to.slice(0, 4) !== e.from.slice(0, 4) ? '–' + e.to.slice(0, 4) : '')));
        er.appendChild(arCount(e.games, e.sgf));
        er.onclick = () => arSelect({ t: t.slug, e: e.id, s: null, ph: null });
        box.appendChild(er);
        if (arState.e !== e.id) continue;
        const many = e.sections.length > 1;
        for (const s of e.sections) {
          const phases = arPhaseRows(s);
          if (many) {
            const sr = arEl('div', 'tr-row tr-l2' + (arState.s === s.id && arState.ph === null ? ' sel' : ''));
            sr.appendChild(arEl('span', 'nm', arSectionShort(s.event, e, t) || s.event));   // la principal, con su nombre de evento: "Main" es la fase
            sr.appendChild(arCount(s.games, s.sgf));
            sr.title = s.event;
            sr.onclick = () => arSelect({ t: t.slug, e: e.id, s: s.id, ph: null });
            box.appendChild(sr);
          }
          for (const p of phases) {
            const pr = arEl('div', 'tr-row ' + (many ? 'tr-l3' : 'tr-l2') + (arState.s === s.id && arState.ph === p.ph ? ' sel' : ''));
            pr.appendChild(arEl('span', 'nm', p.label));
            pr.appendChild(arCount(p.n));
            pr.title = `${s.event} · ${p.label}`;
            pr.onclick = () => arSelect({ t: t.slug, e: e.id, s: s.id, ph: p.ph });
            box.appendChild(pr);
          }
        }
      }
    }
  }
  if (!any) box.appendChild(arEl('div', 'msg', 'No tournament matches'));
}

function arSelect(sel) {
  Object.assign(arState, sel);
  arSaveState();
  arRenderTree();
  arReloadList();
  if (!gmActive || arInfoVisible) arShowInfo(false);   // sin partida abierta, la ficha ocupa el sitio del tablero
}

// ── atrás ──
// Cada pantalla (vista, ficha, partida) es una entrada del historial del navegador: el botón ← y el «atrás» del teléfono hacen lo mismo,
// volver a la anterior, con su desplazamiento. La entrada 0 es la de partida (en el móvil, la lista).
const arNavDepth = () => (history.state && history.state.ar) || 0;
function arNavPaint() { document.getElementById('app').classList.toggle('can-back', arNavDepth() > 0); }
function arNavSame(a, b) {
  return !!a && !!b && a.s === b.s && (a.s === 'view' ? JSON.stringify(a.fv) === JSON.stringify(b.fv) : a.s === 'game' ? a.g.id === b.g.id : true);
}
function arNavGo(st) {
  const cur = history.state && history.state.s ? history.state : { ar: 0, s: 'list' };
  if (arNavSame(cur, st)) return;
  if (cur.s === 'view') history.replaceState(Object.assign({}, cur, { y: arNavScroll }), '');
  history.pushState(Object.assign({ ar: (cur.ar || 0) + 1 }, st), '');
  arNavScroll = 0;
  arNavPaint();
}
let arNavScroll = 0;   // por dónde va la vista abierta (al ocultarla se pierde)
async function arNavShow(st) {
  arNavPaint();
  st = st && st.s ? st : { s: 'list' };
  if (st.s === 'view') {
    if (!arViewAgain(st.fv)) await arOpenView(st.fv, true, false);
    if (!arNavSame(history.state, st)) return;
    arNavScroll = st.y || 0;
    document.getElementById('main').scrollTop = arNavScroll;
  } else if (st.s === 'game') {
    if (gmActive && arSelected === st.g.id) { if (arViewVisible) arHideView(); else arHideInfo(); switchToBoard(); }
    else await arOpenGame(st.g, null, false);
  } else if (st.s === 'info') arShowInfo(true, false);
  else {
    if (typeof gmStopTimer === 'function') gmStopTimer();
    document.getElementById('app').classList.remove('mob-board');
    arHideReveal();
    if (st.fv) { await arOpenView(st.fv, false, false); return; }
    for (const id of ['board-wrap', 'gm-controls', 'comment-box', 'f-view', 't-info']) document.getElementById(id).style.display = 'none';
    document.getElementById('welcome').style.display = '';
    arViewVisible = arInfoVisible = false;
    const card = arTree && arTournamentCard(arTree, arState);
    if (card) arShowInfo(false, false);
  }
}

// muestra la ficha del torneo elegido en #main (en móvil, jump=true pasa a esa pantalla); sin torneo, la quita
function arShowInfo(jump, nav = true) {
  const card = arTree ? arTournamentCard(arTree, arState) : null;
  if (!card) { arHideInfo(); return false; }
  if (nav && (jump || arNavDepth())) arNavGo({ s: 'info' });
  const box = document.getElementById('t-info');
  box.innerHTML = '';
  if (gmActive) {
    const back = arEl('button', 'ctrl-btn back', 'Last game →');
    back.onclick = () => { arNavGo(arLastGame()); arHideInfo(); };
    box.appendChild(back);
  }
  box.appendChild(arEl('h2', '', card.title));
  if (card.local) box.appendChild(arEl('div', 'loc', card.local));
  box.appendChild(arEl('div', 'facts', card.facts.join(' · ')));
  if (card.edition) box.appendChild(arEl('div', 'facts ed', card.edition));
  if (card.history.length) for (const para of card.history) box.appendChild(arEl('p', '', para));
  else if (!card.info.length) box.appendChild(arEl('p', 'none', 'No description available.'));
  if (card.info.length) arInfoRows(box.appendChild(arEl('div', 'fv-block')), card.info);
  if (typeof gmStopTimer === 'function') gmStopTimer();
  for (const id of ['welcome', 'board-wrap', 'gm-controls', 'comment-box', 'f-view']) document.getElementById(id).style.display = 'none';
  arViewVisible = false;
  arHideReveal();
  box.style.display = 'block';
  box.scrollTop = 0;
  arInfoVisible = true;
  if (jump) switchToBoard();
  return true;
}

// quita la ficha: vuelve la partida abierta o, si no hay, el "Select a game"
function arHideInfo() {
  document.getElementById('t-info').style.display = 'none';
  const was = arInfoVisible;
  arInfoVisible = false;
  if (gmActive) {
    if (was) {
      document.getElementById('gm-controls').style.display = 'flex';
      document.getElementById('comment-box').style.display = 'block';
      initBoard(boardSize); gmRenderCurrentNode();   // vuelve a mostrar #board-wrap con el tamaño actual
    }
  } else document.getElementById('welcome').style.display = '';
}

function arRenderCrumb() {
  const box = document.getElementById('crumb');
  box.innerHTML = '';
  const { parts, total } = arTree ? arCrumb(arTree, arState) : { parts: [], total: null };
  if (parts.length) {
    box.appendChild(arEl('span', '', parts.join(' › ')));
    const x = arEl('span', 'x', '✕');
    x.title = 'Search the whole archive';
    x.onclick = () => arSelect({ t: null, e: null, s: null, ph: null });
    const i = arEl('span', 'i', 'ⓘ');
    i.title = 'About this tournament';
    i.onclick = () => arShowInfo(true);
    box.appendChild(i);
    box.appendChild(x);
  } else box.appendChild(arEl('span', '', 'Whole archive'));
  const n = arEl('span', 'n', arCountText(arTotal, total, arHasFilters(arState)));
  box.appendChild(n);
}

// «negras – blancas», siempre en ese orden, con el ganador destacado; win: 'b' | 'w' | null
function arPlayersEl(cls, names, win) {
  const e = arEl('span', cls);
  names.forEach(([side, name], i) => {
    if (i) e.appendChild(document.createTextNode(' – '));
    e.appendChild(arEl('span', win ? (win === side ? 'win-n' : 'lose-n') : '', name));
  });
  return e;
}
const arBW = (p) => [['b', p.black], ['w', p.white]];

function arRenderList(append) {
  const box = document.getElementById('list');
  if (!append) box.innerHTML = '';
  const old = document.getElementById('more');
  if (old) old.remove();
  const ctx = { global: !arState.t, phaseChosen: arState.ph !== null, hide: !arState.res };
  for (const g of arGames.slice(append ? box.querySelectorAll('.g-row').length : 0)) {
    const p = arRowParts(g, ctx);
    const row = arEl('div', 'g-row ' + (g.has_sgf ? 'has' : 'no') + (arSelected === g.id ? ' sel' : ''));
    row.dataset.id = g.id;
    row.appendChild(arEl('span', 'd', p.date));
    row.appendChild(arPlayersEl('p', arBW(p), p.win));
    row.appendChild(arEl('span', 'r', p.result));
    if (p.extra) row.appendChild(arEl('span', 'x', p.extra));
    row.title = p.title;
    if (g.has_sgf) row.onclick = () => arOpenGame(g, row);
    box.appendChild(row);
  }
  if (!arGames.length) box.appendChild(arEl('div', 'msg', 'No games'));
  if (arGames.length < arTotal) {
    const m = arEl('button', 'ctrl-btn', `More (${arTotal - arGames.length})`);
    m.id = 'more';
    m.onclick = () => arLoadMore();
    box.appendChild(m);
  }
  arRenderCrumb();
}

async function arReloadList() {
  const seq = ++arSeq;
  arGames = []; arTotal = 0;
  const box = document.getElementById('list');
  box.innerHTML = '';
  box.appendChild(arEl('div', 'msg', 'Loading…'));
  try {
    const { data, offline } = await arFetchJson(arQuery(arState, 0, AR_PAGE));
    if (seq !== arSeq) return;
    arGames = data.games || []; arTotal = data.total || 0;
    arRenderList(false);
    if (offline) box.prepend(arEl('div', 'msg', 'Offline: saved copy'));
  } catch (err) {
    if (seq !== arSeq) return;
    box.innerHTML = '';
    box.appendChild(arEl('div', 'msg', err.code === 401 ? 'Server token missing: set it in TsumeVault ⚙' : 'Not available offline (open it once with connection)'));
    arRenderCrumb();
    document.querySelector('#crumb .n').textContent = '';
  }
}

async function arLoadMore() {
  const seq = arSeq;
  try {
    const { data } = await arFetchJson(arQuery(arState, arGames.length, AR_PAGE));
    if (seq !== arSeq) return;
    arGames = arGames.concat(data.games || []);
    arRenderList(true);
  } catch (err) { /* el botón se queda para reintentar */ }
}

// SGF para el visor: los nombres, rangos y evento en coreano o chino (los de PlayGo), como en las listas. Lo que ya está
// en letras latinas no se toca. Solo cambia lo que se enseña, no el fichero.
// Los nombres latinos van como en el archivo («Kim Eunji», no «Kim Eun-chi»), salvo que el SGF parezca de otra partida o tenga los
// colores al revés: entonces se dejan los suyos, para que se vea.
function arNameLike(a, b) {
  const bi = (s) => { const t = s.normalize('NFD').toLowerCase().replace(/[^a-z]/g, ''), o = []; for (let i = 0; i < t.length - 1; i++) o.push(t.slice(i, i + 2)); return o; };
  const x = bi(a || ''), y = bi(b || ''), n = x.length + y.length;
  let k = 0;
  for (const p of x) { const i = y.indexOf(p); if (i >= 0) { k++; y.splice(i, 1); } }
  return n ? 2 * k / n : 0;
}
function arSameNames(pb, pw, g) {
  if (!g.black || !g.white) return false;
  const right = arNameLike(pb, g.black) + arNameLike(pw, g.white), swapped = arNameLike(pb, g.white) + arNameLike(pw, g.black);
  return right > swapped && right >= 0.6;
}
// «30분+매수30초» → «30 min + 30 s per move»; «각 2시간 60초 5회» → «2 h 60 s × 5». Lo que no se sabe traducir se queda como está
function arTimeText(v) {
  if (!/[^\x00-\x7f]/.test(v)) return v;
  const t = v.normalize('NFKC').replace(/매\s*수|每\s*(?:手|步)|1?手(?:每|ごと)|1手(?=\s*\d)/g, ' permove ').replace(/각자|각|各(?:方|自)?|제한\s*시간|持ち?時間|초읽기|秒読み?|读秒|讀秒|보류|기본/g, ' ')
    .replace(/(\d+(?:\.\d+)?)\s*(?:시간|小时|小時|時間)/g, '$1 h ').replace(/(\d+)\s*(?:분|分钟|分鐘|分)/g, '$1 min ').replace(/(\d+)\s*(?:초|秒)/g, '$1 s ')
    .replace(/(\d+)\s*(?:회|번|개|次|回|遍)/g, '× $1 ').replace(/permove\s*(\d+ (?:min|s|h))/g, '$1 per move').replace(/[,、，;]/g, ' + ')
    .replace(/\s*\+\s*/g, ' + ').replace(/× (\d+)\s+(\d+ (?:min|s))/g, '$2 × $1').replace(/\s+/g, ' ').replace(/^[\s+]+|[\s+]+$/g, '');
  return t && !/[^\x00-\x7f×]/.test(t) && !/permove/.test(t) ? t : v;
}

function arReadableSgf(sgf, g, event) {
  const set = (text, prop, f) => text.replace(new RegExp(`(^|[^A-Z])${prop}\\[((?:[^\\]\\\\]|\\\\[\\s\\S])*)\\]`), (all, pre, v) => `${pre}${prop}[${f(v).replace(/([\]\\])/g, '\\$1')}]`);
  const name = (ours) => (v) => v.trim() && !/[A-Za-z]/.test(v) && ours ? ours : v.replace(/\\([\s\S])/g, '$1');
  const rank = (v) => { const m = /^\s*(\d|[一二三四五六七八九])\s*[단段]\s*$/.exec(v); return m ? (/\d/.test(m[1]) ? m[1] : '一二三四五六七八九'.indexOf(m[1]) + 1) + 'p' : v; };
  const raw = (prop) => { const m = new RegExp(`(?:^|[^A-Z])${prop}\\[((?:[^\\]\\\\]|\\\\[\\s\\S])*)\\]`).exec(sgf); return m ? m[1].trim() : ''; };
  const same = arSameNames(raw('PB'), raw('PW'), g);
  const player = (ours) => (v) => same && v.trim() ? ours : name(ours)(v);
  let out = sgf;
  for (const [prop, f] of [['TM', arTimeText], ['OT', arTimeText], ['PB', player(g.black)], ['PW', player(g.white)], ['EV', name(event)], ['GN', (v) => /[A-Za-z]/.test(v) ? name('')(v) : ''], ['BR', rank], ['WR', rank]]) out = set(out, prop, f);
  return out;
}

let arLast = null;   // la partida abierta, como entrada del historial
const arLastGame = () => ({ s: 'game', g: arLast });
let arViewTitle = '';   // torneo y edición de la vista abierta: sus partidas no lo traen

async function arOpenGame(g, row, nav = true) {
  try {
    if (!g.ev) g = Object.assign({}, g, { ev: g.tournament_name ? `${g.tournament_name} ${g.edition || ''}`.trim() : arViewTitle });
    const { data } = await arFetchJson('/archive/sgf?id=' + g.id);
    arSelected = g.id;
    // desde la competición destapada (un toque en su vista) se recuerda en la entrada del historial (rv)
    const inView = nav && arViewVisible && arReveal && (!row || !!row.closest('#f-view'));
    const rv = inView ? arRevealKey(arReveal) : nav ? undefined : g.rv;
    document.querySelectorAll('.g-row.sel').forEach(r => r.classList.remove('sel'));
    if (row) row.classList.add('sel');
    document.getElementById('t-info').style.display = 'none';
    const view = document.getElementById('f-view');
    view.style.display = 'none'; view.classList.remove('wide');          // el cuadro ancho tapa el panel Game
    arInfoVisible = false; arViewVisible = false;
    arLast = { id: g.id, black: g.black, white: g.white, ronda: g.ronda, ev: g.ev, result: g.result, rv };
    if (arReveal && rv !== arRevealKey(arReveal)) arHideReveal();
    if (nav) arNavGo(arLastGame());
    const event = [g.ev, g.ronda].filter(Boolean).join(' · ');
    const hidden = document.getElementById('board-wrap').style.display === 'none';
    gmHideResult = true;   // hasta saber en qué jugada se está
    await gmOpenGame({ name: `${g.black || '?'} – ${g.white || '?'}`, sgf: arReadableSgf(data.sgf, g, event), onRender: arShowResult });
    const hint = document.getElementById('board-hint');   // los nombres de la barra bajo el tablero abren su ficha
    if (hint && g.black && g.white) {
      hint.textContent = '';
      hint.appendChild(arPlayerLink(g.black, Number.isInteger(g.black_id) ? g.black_id : null));
      hint.appendChild(document.createTextNode(' – '));
      hint.appendChild(arPlayerLink(g.white, Number.isInteger(g.white_id) ? g.white_id : null));
    }
    // gmOpenGame solo crea el tablero la primera vez: si una vista o la ficha lo había ocultado, hay que volver a mostrarlo
    if (hidden && wgoBoard) { initBoard(boardSize); gmRenderCurrentNode(); }
    arShowResult();
    document.getElementById('gm-controls').style.display = 'flex';   // en tsumevault.html lo hace switchTab('games')
    document.getElementById('comment-box').style.display = 'block';
    switchToBoard();
    document.getElementById('main').scrollTop = 0;
  } catch (err) {
    const cb = document.getElementById('comment-box');
    cb.style.display = 'block';
    cb.textContent = 'Could not load the SGF' + (err.code === 401 ? ' (server token missing)' : ' (offline and not saved yet)');
  }
}

// autocompletado de jugador: /archive/players?q= (nombre o alias); al elegir, pasa a "chip" con ✕
function arPlayerInput(inputId, boxId, key) {
  const input = document.getElementById(inputId), box = document.getElementById(boxId);
  let timer = null, list = null;
  const close = () => { if (list) { list.remove(); list = null; } };
  const render = () => {
    const p = arState[key];
    input.style.display = p ? 'none' : '';
    box.querySelectorAll('.chip').forEach(c => c.remove());
    if (p) {
      const c = arEl('span', 'chip', p.name + ' ✕');
      c.title = 'Remove this player';
      c.onclick = () => { arState[key] = null; if (key === 'p1') { arState.p2 = null; arState.color = 'any'; } arSyncFilters(); arSaveState(); arReloadList(); };
      box.appendChild(c);
    }
  };
  input.addEventListener('input', () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 2) { close(); return; }
    timer = setTimeout(async () => {
      try {
        const { data } = await arFetchJson('/archive/players?q=' + encodeURIComponent(q));
        close();
        if (!data.players || !data.players.length) return;
        list = arEl('div', 'sugg');
        for (const p of data.players) {
          const d = arEl('div', '', `${p.name} (${p.games})`);
          d.onmousedown = (ev) => { ev.preventDefault(); arState[key] = { id: p.id, name: p.name }; input.value = ''; close(); arSyncFilters(); arSaveState(); arReloadList(); };
          list.appendChild(d);
        }
        box.appendChild(list);
      } catch (e) { close(); }
    }, 250);
  });
  input.addEventListener('blur', () => setTimeout(close, 150));
  return render;
}

let arRenderP1 = () => { }, arRenderP2 = () => { };
function arSyncFilters() {
  arRenderP1(); arRenderP2();
  document.getElementById('f-color').style.display = arState.p1 && !arState.p2 ? '' : 'none';
  document.getElementById('f-p2-box').style.display = arState.p1 ? '' : 'none';
  document.getElementById('f-color').value = arState.color;
  document.getElementById('f-y1').value = arState.y1;
  document.getElementById('f-y2').value = arState.y2;
  document.getElementById('f-sgf').checked = arState.sgf;
}

async function arLoadTree() {
  try {
    const { data } = await arFetchJson('/archive/tree');
    arTree = data;
    // la selección guardada puede ya no existir (torneo despromocionado, edición renombrada…)
    const { t, e, s } = arFind(arTree, arState);
    if (arState.t && !t) Object.assign(arState, { t: null, e: null, s: null, ph: null });
    else if (arState.e !== null && !e) Object.assign(arState, { e: null, s: null, ph: null });
    else if (arState.s !== null && !s) Object.assign(arState, { s: null, ph: null });
    arRenderTree();
    arRenderCrumb();
  } catch (err) {
    const box = document.getElementById('tree');
    box.innerHTML = '';
    box.appendChild(arEl('div', 'msg', err.code === 401 ? 'Server token missing: set it in TsumeVault ⚙' : 'Archive not available (no connection and no saved copy)'));
  }
}

// ── seguimiento: pestaña de la izquierda y vistas del centro ──
function arApplyTab() {
  const follow = arState.tab === 'follow';
  for (const b of document.querySelectorAll('#tabs .tab')) b.classList.toggle('active', b.dataset.tab === arState.tab);
  for (const id of ['tree-box', 'filters', 'crumb', 'list']) document.getElementById(id).style.display = follow ? 'none' : '';
  document.getElementById('follow').style.display = follow ? 'flex' : 'none';
  if (follow && !arFollow) arLoadFollow();
}

async function arLoadFollow() {
  const box = document.getElementById('follow');
  box.innerHTML = '';
  box.appendChild(arEl('div', 'msg', 'Loading…'));
  try {
    const { data, offline } = await arFetchJson('/archive/follow');
    arFollow = data;
    arRenderFollow(offline);
  } catch (err) {
    box.innerHTML = '';
    box.appendChild(arEl('div', 'msg', err.code === 401 ? 'Server token missing: set it in TsumeVault ⚙' : 'Not available offline (open it once with connection)'));
  }
}

function arRenderFollow(offline) {
  const box = document.getElementById('follow');
  const prev = box.querySelector('.fw-body');
  const keep = prev ? prev.scrollTop : 0;
  box.innerHTML = '';
  const head = arEl('div', 'fw-head');
  const n = (arFollow.tournaments || []).length;
  head.appendChild(arEl('span', '', `${n} followed`));
  const audit = arEl('button', 'hdr-btn', 'Audit');
  audit.title = 'Consistency checks: champions, results, duplicates, missing SGF';
  audit.onclick = () => arOpenView({ k: 'audit' }, true);
  const nw = arEl('button', 'hdr-btn', 'New');
  nw.title = 'Games whose SGF arrived in the last days';
  nw.onclick = () => arOpenView({ k: 'new' }, true);
  const now = arEl('button', 'hdr-btn', 'Now');
  now.title = 'Summary: followed tournaments in progress and their current stage';
  now.onclick = () => arOpenView({ k: 'now' }, true);
  const agenda = arEl('button', 'hdr-btn', 'Agenda');
  agenda.title = 'Upcoming games of the followed tournaments (Go to Everyone calendar)';
  agenda.onclick = () => arOpenView({ k: 'agenda' }, true);
  const rat = arEl('button', 'hdr-btn', 'Ratings');
  rat.title = 'goratings.org list of the week, with the players that have a card in our archive';
  rat.onclick = () => arOpenView({ k: 'ratings' }, true);
  const again = arEl('button', 'hdr-btn', '↻');
  again.title = 'Reload';
  again.onclick = () => { arFollow = null; arLoadFollow(); };
  head.appendChild(arEl('span', 'grow'));
  head.appendChild(now); head.appendChild(nw); head.appendChild(agenda); head.appendChild(rat); head.appendChild(audit); head.appendChild(again);
  box.appendChild(head);
  const body = arEl('div', 'fw-body');
  box.appendChild(body);
  if (offline) body.appendChild(arEl('div', 'msg', 'Offline: saved copy'));
  if (!arFollow.ready) { body.appendChild(arEl('div', 'msg', 'The catalogue has not been rebuilt with this version yet: it updates in the next daily pass')); return; }
  for (const [, label, list] of arGroupByCountry(arFollow.tournaments)) {
    body.appendChild(arEl('div', 'tr-country', label));
    for (const r of list) {
      const f = arFollowRow(r, !arState.res);
      const row = arEl('div', 'fw-row' + (arState.fv && arState.fv.k === 'edition' && r.current && arState.fv.id === r.current.id ? ' sel' : ''));
      const l1 = arEl('div', 'l1');
      l1.appendChild(arEl('span', 'dot ' + (f.live ? 'live' : 'done'), '●'));
      l1.appendChild(arEl('span', 'nm', f.title));
      l1.appendChild(arEl('span', 'ct', f.last));
      row.appendChild(l1);
      row.appendChild(arEl('div', 'l2', f.sub));
      if (f.champ && r.champion && !r.team && arState.res) {
        const l3 = arEl('div', 'l3', '🏆 ');
        l3.appendChild(arPlayerLink(r.champion.name, r.champion.id));
        l3.appendChild(document.createTextNode(` (${r.champion.edition})`));
        row.appendChild(l3);
      } else if (f.champ) row.appendChild(arEl('div', 'l3', f.champ));
      if (f.next) row.appendChild(arEl('div', 'l4', f.next));
      row.title = (f.live ? 'In progress' : 'Finished') + (f.last ? ' · last game ' + f.last : '');
      if (r.current) row.onclick = () => arOpenView({ k: 'edition', id: r.current.id }, true);
      body.appendChild(row);
    }
  }
  requestAnimationFrame(() => { body.scrollTop = keep; });
  body.appendChild(arEl('div', 'tr-country', `Last ${arFollow.recent_days || 14} days`));
  const rec = arFollow.recent || [];
  if (!rec.length) body.appendChild(arEl('div', 'msg', 'No games'));
  for (const g of rec) {
    const p = arRowParts(g, { global: true, phaseChosen: true, hide: !arState.res });
    const row = arEl('div', 'g-row ' + (g.has_sgf ? 'has' : 'no'));
    row.appendChild(arEl('span', 'd', p.date));
    row.appendChild(arPlayersEl('p', arBW(p), p.win));
    row.appendChild(arEl('span', 'r', p.result));
    row.appendChild(arEl('span', 'x', [g.tournament_name, g.edition, g.ronda || AR_NIVEL[g.nivel] || ''].filter(Boolean).join(' · ')));
    row.title = p.title;
    row.style.cursor = 'pointer';
    row.onclick = () => g.has_sgf ? arOpenGame(g, row) : arOpenView({ k: 'edition', id: g.edition_id }, true);
    body.appendChild(row);
  }
}

// abre una vista de seguimiento en el centro (en móvil, jump=true pasa a esa pantalla)
// La última vista, si sigue pintada (solo se había ocultado): vuelve tal cual, con lo que estuviera desplegado
let arViewDone = null;
const arViewKey = (fv) => JSON.stringify([fv, arState.res, arRevealKey(arReveal)]);
// Se deja de ver al salir de la competición: otra vista, la lista, una ficha o una partida de fuera. No se guarda.
let arReveal = null;
const arRes = () => arState.res || !!arReveal;
function arHideReveal() { arReveal = null; }
function arRevealButton(scope) {
  const on = arRevealKey(arReveal) === arRevealKey(scope);
  const b = arEl('button', 'ctrl-btn fv-reveal' + (on ? ' active' : ''), '👁');
  b.title = on ? 'Hide the results again' : 'Show the results of ' + (scope.k === 'e' ? 'this edition' : 'this tournament') + ' only, until you leave it';
  b.setAttribute('aria-pressed', on);
  b.onclick = () => { arReveal = on ? null : scope; arOpenView(arState.fv, false, false); };
  return b;
}
// al volver a la partida o abrirla: solo sigue destapada si se abrió desde la competición destapada
function arSyncReveal() {
  if (arReveal && !(arLast && arLast.rv === arRevealKey(arReveal))) arHideReveal();
  arShowResult();
}
// Resultado de la partida abierta: con los resultados ocultos solo sale al llegar a la última jugada. Va junto a los
// nombres, bajo el tablero (la ficha lateral no se ve en el móvil).
function arShowResult() {
  if (!gmActive || !gmCurrentNode) return;
  const end = anOnMainLine() && !(gmCurrentNode.children || []).length;
  gmHideResult = !(arState.res || (arLast && arReveal && arLast.rv === arRevealKey(arReveal))) && !end;
  anRenderInfo();
  const hint = document.getElementById('board-hint');
  if (!hint) return;
  const old = hint.querySelector('.ar-res');
  if (old) old.remove();
  const res = end && ((arLast && arLast.result) || anSgfRootProps(gmSgfText).RE);
  if (res) hint.appendChild(arEl('span', 'ar-res', ' · ' + res));
}
function arViewAgain(fv) {
  fv = arSanitizeView(fv);
  if (!fv || !arViewDone) return false;
  if (arReveal && !arRevealCovers(arReveal, fv, arViewDone.slug)) arHideReveal();
  if (arViewDone.key !== arViewKey(fv)) return false;
  arState.fv = fv; arSaveState();
  if (typeof gmStopTimer === 'function') gmStopTimer();
  for (const id of ['welcome', 'board-wrap', 'gm-controls', 'comment-box', 't-info']) document.getElementById(id).style.display = 'none';
  const box = document.getElementById('f-view');
  arInfoVisible = false; arViewVisible = true;
  box.style.display = 'block';
  if (arBracketDraw) arBracketDraw();                    // el ancho puede haber cambiado
  if (gmActive && !box.querySelector('.back')) { const t = arEl('div'); arViewTop(t); box.prepend(...t.childNodes); }
  switchToBoard();
  return true;
}

async function arOpenView(fv, jump, nav = true) {
  fv = arSanitizeView(fv);
  if (!fv) return;
  if (nav) arNavGo({ s: 'view', fv });
  arState.fv = fv; arSaveState();
  // las ediciones de un torneo destapado se comprueban al llegar sus datos (hace falta saber de qué torneo son)
  if (arReveal && !(fv.k === 'edition' && arReveal.k === 't') && !arRevealCovers(arReveal, fv)) arHideReveal();
  const seq = ++arViewSeq;
  arViewDone = null;
  const box = document.getElementById('f-view');
  if (typeof gmStopTimer === 'function') gmStopTimer();
  for (const id of ['welcome', 'board-wrap', 'gm-controls', 'comment-box', 't-info']) document.getElementById(id).style.display = 'none';
  arInfoVisible = false; arViewVisible = true;
  box.style.display = 'block';
  box.innerHTML = ''; box.classList.remove('wide'); arBracketDraw = null;
  box.appendChild(arEl('div', 'msg', 'Loading…'));
  if (jump) switchToBoard();
  if (arFollow) arRenderFollow();
  try {
    if (fv.k === 'audit') { await arRenderAudit(box, seq); return; }
    if (fv.k === 'now') {
      if (!arFollow) await arLoadFollow();
      if (seq !== arViewSeq) return;
      box.innerHTML = '';
      arViewTop(box);
      if (!arFollow) { box.appendChild(arEl('div', 'msg', 'Not available offline (open it once with connection)')); return; }
      arRenderNow(box);
      box.scrollTop = 0;
      return;
    }
    const path = fv.k === 'edition' ? '/archive/edition?id=' + fv.id : fv.k === 'agenda' ? '/archive/agenda' : fv.k === 'new' ? '/archive/new'
      : fv.k === 'player' ? '/archive/player?' + (fv.id != null ? 'id=' + fv.id : 'name=' + encodeURIComponent(fv.n))
      : fv.k === 'ratings' ? '/archive/ratings' + (fv.d ? '?date=' + fv.d : '')
      : '/archive/champions?tournament=' + encodeURIComponent(fv.t);
    const { data } = await arFetchJson(path);
    if (seq !== arViewSeq) return;
    box.innerHTML = '';
    arViewTop(box);
    if (data.ready === false) { box.appendChild(arEl('div', 'msg', 'The catalogue has not been rebuilt with this version yet: it updates in the next daily pass')); return; }
    if (data.error) { box.appendChild(arEl('div', 'msg', 'Not found')); return; }
    const slug = fv.k === 'edition' ? data.tournament.slug : null;
    if (arReveal && !arRevealCovers(arReveal, fv, slug)) arHideReveal();
    if (fv.k === 'edition') arRenderEdition(box, data); else if (fv.k === 'agenda') arRenderAgenda(box, data);
    else if (fv.k === 'new') arRenderNew(box, data); else if (fv.k === 'player') arRenderPlayer(box, data);
    else if (fv.k === 'ratings') arRenderRatings(box, data); else arRenderChampions(box, data);
    document.getElementById('main').scrollTop = 0;
    arViewDone = { key: arViewKey(fv), slug };
  } catch (err) {
    if (seq !== arViewSeq) return;
    box.innerHTML = '';
    arViewTop(box);
    box.appendChild(arEl('div', 'msg', err.code === 401 ? 'Server token missing: set it in TsumeVault ⚙' : 'Not available offline (open it once with connection)'));
  }
}

function arViewTop(box) {
  if (!gmActive) return;
  const back = arEl('button', 'ctrl-btn back', 'Last game →');
  back.onclick = () => { arNavGo(arLastGame()); arHideView(); };
  box.appendChild(back);
}

function arHideView() {
  const box = document.getElementById('f-view');
  box.style.display = 'none'; box.classList.remove('wide');
  const was = arViewVisible;
  arViewVisible = false;
  if (gmActive) {
    if (was) {
      document.getElementById('gm-controls').style.display = 'flex';
      document.getElementById('comment-box').style.display = 'block';
      initBoard(boardSize); gmRenderCurrentNode();
    }
    arSyncReveal();
  } else document.getElementById('welcome').style.display = '';
}

// body: texto o nodo
function arGameCell(g, body, cls) {
  const c = arEl('span', 'gl ' + (g.has_sgf ? 'has' : 'no') + (cls ? ' ' + cls : ''));
  c.append(body);
  c.title = `${g.date || ''} · ${g.black || '?'} (B) – ${g.white || '?'} (W)${arRes() ? ' · ' + (g.result || 'no result') : ''}${g.has_sgf ? '' : ' · not downloaded yet'}`;
  if (g.has_sgf) c.onclick = (ev) => { ev.stopPropagation(); arOpenGame(g, null); };
  return c;
}

function arRenderEdition(box, d) {
  const t = d.tournament, e = d.edition;
  arViewTitle = `${t.name} ${e.label}`;
  const h = arEl('div', 'fv-h');
  const older = arEl('button', 'ctrl-btn', '‹');
  older.title = 'Previous edition'; older.disabled = !d.older;
  older.onclick = () => arOpenView({ k: 'edition', id: d.older }, false);
  const newer = arEl('button', 'ctrl-btn', '›');
  newer.title = 'Next edition'; newer.disabled = !d.newer;
  newer.onclick = () => arOpenView({ k: 'edition', id: d.newer }, false);
  h.appendChild(older);
  h.appendChild(arEl('h2', '', `${t.name} · ${e.label}`));
  h.appendChild(newer);
  if (!arState.res) h.appendChild(arRevealButton(arReveal && arReveal.k === 't' ? arReveal : { k: 'e', id: e.id }));
  box.appendChild(h);
  if (t.local && t.local !== t.name) box.appendChild(arEl('div', 'loc', t.local));
  const dates = [e.from, e.to].filter(Boolean);
  box.appendChild(arEl('div', 'facts', [e.open ? '● In progress' : 'Finished', `${e.games} games · ${e.sgf} with SGF`,
    dates.length === 2 && dates[0] !== dates[1] ? `${dates[0]} – ${dates[1]}` : (dates[0] || '')].filter(Boolean).join(' · ')));
  const champ = arRes() ? arChampText(d.champion, t.team, null) : '';
  if (champ && !t.team && d.champion && !d.champion.open && d.champion.id != null) {
    const cl = arEl('div', 'facts champ', '🏆 ');
    cl.appendChild(arPlayerLink(d.champion.name, d.champion.id));
    const rest = champ.slice(d.champion.name.length);
    if (champ.startsWith(d.champion.name) && rest) cl.appendChild(document.createTextNode(rest));
    box.appendChild(cl);
  } else if (champ) box.appendChild(arEl('div', 'facts champ', (d.champion && !d.champion.open && d.champion.id != null ? '🏆 ' : '') + champ));
  const links = arEl('div', 'fv-links');
  const ch = arEl('span', 'lnk', 'Champions');
  ch.onclick = () => arOpenView({ k: 'champions', t: t.slug }, false);
  const ls = arEl('span', 'lnk', 'Game list');
  ls.title = 'Show these games in the Archive tab';
  ls.onclick = () => { arState.tab = 'archive'; arOpen[t.slug] = true; arApplyTab(); arSelect({ t: t.slug, e: e.id, s: null, ph: null }); };
  links.appendChild(ch); links.appendChild(ls);
  box.appendChild(links);
  if (d.events && d.events.length) {
    const up = arEl('div', 'fv-block');
    const hh = arEl('div', 'fv-bh');
    hh.appendChild(arEl('span', '', 'Upcoming'));
    up.appendChild(hh);
    const tb = arEl('div', 'fv-list');
    for (const v of d.events) {
      const row = arEl('div', 'fv-g');
      row.appendChild(arEl('span', 'd', arShortDate(v.date) + (v.until ? '–' + arShortDate(v.until) : '')));
      row.appendChild(arEl('span', 'p', v.name));
      tb.appendChild(row);
    }
    up.appendChild(tb);
    box.appendChild(up);
  }
  if (d.info && d.info.length) {
    arInfoRows(arFold(box, 'Info'), d.info);
  }
  if (d.teams && d.teams.length) {                       // liga por equipos: sus equipos, por puesto, con sus jugadores
    const sec = arFold(box, 'Teams', String(d.teams.length));
    for (const tm of d.teams) {
      const row = arEl('div', 'fv-i');
      row.appendChild(arEl('span', 'k', `${arRes() && tm.rank ? tm.rank + '. ' : ''}${tm.team}${arRes() && tm.champion ? ' 🏆' : ''}`));
      row.appendChild(arPlayerLinks(tm.players));
      sec.appendChild(row);
    }
  }
  if (d.players && d.players.length) {
    const sec = arFold(box, 'Players', String(d.players.reduce((a, [, ps]) => a + ps.length, 0)));
    for (const [country, ps] of d.players) {
      const row = arEl('div', 'fv-i');
      row.appendChild(arEl('span', 'k', `${country} ${ps.length}`));
      const list = arEl('span', '');
      ps.forEach((p, i) => {
        if (i) list.appendChild(arEl('span', '', ', '));
        list.appendChild(arPlayerLink(p.name, p.id));
        if (p.how) {
          const how = arEl('sup', '', p.how === 'qualified' ? 'Q' : 'S');
          how.title = p.how === 'qualified' ? 'Qualified through the preliminaries' : 'Seeded';
          list.appendChild(how);
        }
      });
      row.appendChild(list);
      sec.appendChild(row);
    }
  }
  if (!d.blocks.length) box.appendChild(arEl('div', 'msg', 'No games'));
  const rounds = d.bracket && arBracket(d.bracket, d.blocks, !e.open, d.champion && d.champion.id);
  if (rounds) {
    arRenderBracketOrList(box, d, rounds);
    arRenderBlocks(box, d.blocks.filter(b => !d.bracket.some(p => p.name === b.section)));
  } else arRenderBlocks(box, d.blocks);
}

function arRenderBlocks(box, blocks) {
  for (const b of blocks) {
    const title = [b.section || '', b.phase || '', b.group || ''].filter(Boolean).join(' · ');
    const games = b.rounds.flatMap(([, gs]) => gs);
    if (b.fold) {
      arRenderRounds(arFold(box, title, String(games.length)), b.rounds);
      continue;
    }
    const sec = arEl('div', 'fv-block');
    const hh = arEl('div', 'fv-bh');
    hh.appendChild(arEl('span', '', title));
    if (b.expected) {
      const n = arEl('span', 'n', `${games.length}/${b.expected}`);
      n.title = 'Games in the archive / games in this round';
      hh.appendChild(n);
    } else if (b.nivel) hh.appendChild(arEl('span', 'tag n-' + b.nivel.replace(' ', '-'), AR_NIVEL[b.nivel] || b.nivel));
    sec.appendChild(hh);
    if (b.tipo === 'titulo') arRenderSeries(sec, games);
    else if (b.tipo === 'liga') arRenderLeague(sec, games);
    else if (b.tipo === 'relevo') arRenderRelay(sec, games, b.relevo || []);
    else arRenderRounds(sec, b.rounds);
    box.appendChild(sec);
  }
}

// ── cuadro de una eliminatoria ──
// Rondas de la primera a la final: [{id, name, wins, games, played, pending, slots: [cruce | null]}]. Cada cruce: {games, a, b,
// na, nb, winner}. Los huecos van de la última ronda jugada hacia atrás: las partidas 2j y 2j+1 de una ronda son las de los dos
// jugadores del cruce j de la siguiente. Así las líneas cuadran aunque los cruces se sorteen de nuevo entre rondas, y quien entra
// directo en una ronda deja un hueco en la anterior. Al título («titulo») va quien gana la única partida de antes («final»).
// closed: edición terminada. champion: id del campeón, si se sabe (a la serie por el título le pueden faltar partidas). null si no ha empezado, si fue otro formato o si no cabe en un cuadro.
function arBracket(phases, blocks, closed, champion) {
  let rounds = phases.map(p => {
    const ties = new Map();
    for (const b of blocks) if (b.section === p.name) for (const [, gs] of b.rounds) for (const g of gs) {
      const k = [g.black_id, g.white_id].sort().join('-');
      if (!ties.has(k)) ties.set(k, { games: [], a: { id: g.black_id, name: g.black }, b: { id: g.white_id, name: g.white } });
      ties.get(k).games.push(g);
    }
    for (const t of ties.values()) {
      t.games.sort((x, y) => (x.date || '') < (y.date || '') ? -1 : (x.date || '') > (y.date || '') ? 1 : 0);
      t.na = t.games.filter(g => g.winner_id === t.a.id).length;
      t.nb = t.games.filter(g => g.winner_id === t.b.id).length;
      const last = closed ? t.games.filter(g => g.winner_id !== null).pop() : null;      // terminada y nadie llega: faltan partidas, y ganó el de la última
      t.winner = t.na >= p.wins && t.na > t.nb ? t.a.id : t.nb >= p.wins && t.nb > t.na ? t.b.id : p.id === 'titulo' && closed && [t.a.id, t.b.id].includes(champion) ? champion : last ? last.winner_id : null;
    }
    return { id: p.id, name: p.name, wins: p.wins, games: p.games, played: ties.size, size: p.slots, ties: [...ties.values()] };
  });
  if (!rounds.some(r => r.played && r.id[0] === 'r') || rounds.some(r => r.played > r.size)) return null;
  while (!rounds[0].played) rounds.shift();              // esta edición empezó con menos jugadores
  // sin campeón que espere (las primeras ediciones), las semifinales dan paso directo al título
  if (rounds.some(r => r.id === 'titulo' && r.played)) rounds = rounds.filter(r => r.id !== 'final' || r.played);
  let next = null;
  for (const r of [...rounds].reverse()) {
    const free = new Set(r.ties);
    r.slots = new Array(r.size).fill(null);
    if (next) next.slots.forEach((t, j) => {
      if (t) [t.a, t.b].forEach((p, i) => {
        const from = r.ties.find(x => free.has(x) && x.winner === p.id);
        if (from) { r.slots[r.size === next.slots.length ? j : 2 * j + i] = from; free.delete(from); }
      });
    });
    for (const t of free) r.slots[r.slots.indexOf(null)] = t;
    r.pending = closed || (next && next.played) ? 0 : Math.max(0, r.games - r.played);
    delete r.ties; delete r.size;
    next = r;
  }
  return rounds;
}

// de qué partida de la ronda anterior viene un jugador, y contra quién juega después el que pasa
function arBracketFrom(rounds, k, j, player) {
  if (!k) return null;
  const prev = rounds[k - 1].slots;
  return (prev.length === rounds[k].slots.length ? [prev[j]] : [prev[2 * j], prev[2 * j + 1]]).find(t => t && t.winner === player.id) || null;
}

// quien no viene de la ronda anterior: 'titleholder', 'seeded' o '' (viene de ella, o falta su partida y no se sabe)
function arBracketDirect(rounds, k, j, player) {
  if (!k || arBracketFrom(rounds, k, j, player)) return '';
  const t = rounds[k].slots[j], prev = rounds[k - 1];
  if (rounds[k].id === 'titulo') return arBracketFrom(rounds, k, j, t.a.id === player.id ? t.b : t.a) ? 'titleholder' : '';
  return prev.games < prev.slots.length && prev.played === prev.games ? 'seeded' : '';
}

// jugadores que quedan al empezar una ronda, contando los que entran en la siguiente
function arBracketSize(r) {
  return r.slots.length + (r.played <= r.games ? r.games : r.slots.length);
}
function arBracketNext(rounds, k, j) {
  const t = rounds[k].slots[j], next = rounds[k + 1] && rounds[k + 1].slots;
  const up = next && next[next.length === rounds[k].slots.length ? j : j >> 1];
  if (!t || t.winner === null || !up) return null;
  return up.a.id === t.winner ? up.b : up.b.id === t.winner ? up.a : null;
}

// nombre de un jugador en el cuadro. Sin resultados no se dice quién ha pasado: en la segunda ronda, los dos de la partida de
// la que sale («Shi Yue / Shin Minjun»); más adelante, nada
function arBracketName(rounds, k, j, player, res) {
  if (res || !k || arBracketDirect(rounds, k, j, player)) return player.name || '?';
  const from = k === 1 && arBracketFrom(rounds, k, j, player);
  return from ? `${from.a.name} / ${from.b.name}` : 'Hidden';
}

// fechas de una ronda: las de sus partidas o, si no se ha jugado, las anunciadas («… 2nd round», «… semifinals», «… title match 1»)
function arBracketWhen(rounds, k, events) {
  const days = rounds[k].slots.flatMap(t => t ? t.games.map(g => (g.date || '').slice(0, 10)) : []).filter(Boolean).sort();
  const id = (x) => rounds.findIndex(r => r.id === x);
  const of = (name) => {
    const m = /(\d+)(?:st|nd|rd|th) round/i.exec(name);
    return m && !/final/i.test(name) ? m[1] - 1 : /quarter/i.test(name) ? id('r8') : /semi/i.test(name) ? id('r4') : /challenger/i.test(name) ? id('final')
      : /title match/i.test(name) ? id('titulo') : /final/i.test(name) ? rounds.length - 1 : -1;
  };
  if (!days.length) for (const v of events || []) if (of(v.name) === k) days.push(v.date, v.until || v.date);
  if (!days.length) return '';
  const [a, b] = [days[0], days[days.length - 1]].map(arShortDate);
  return a === b ? a : `${a} – ${b}`;
}

const AR_CC = { Korea: 'KR', China: 'CN', Japan: 'JP', Taiwan: 'TW', Vietnam: 'VN' };
const AR_WIDE = 1060;                                   // ancho sin el panel izquierdo desde el que cabe el cuadro entero (tapa el derecho)
let arBracketTab = { id: null, k: 0 }, arBracketDraw = null;

// el cuadro o, si se prefiere, la lista de partidas de siempre (se recuerda)
function arRenderBracketOrList(box, d, rounds) {
  const sec = arEl('div', 'fv-block'), head = arEl('div', 'bk-h'), body = arEl('div', '');
  const buttons = [['Bracket', true], ['List', false]].map(([label, v]) => {
    const b = arEl('button', 'bk-sw', label);
    b.onclick = () => { arState.br = v; arSaveState(); arBracketDraw(); };
    head.appendChild(b);
    return [b, v];
  });
  sec.appendChild(head); sec.appendChild(body); box.appendChild(sec);
  if (arBracketTab.id !== d.edition.id) {                // la última ronda con partidas
    let k = rounds.length - 1;
    while (k > 0 && !rounds[k].slots.some(Boolean)) k--;
    arBracketTab = { id: d.edition.id, k };
  }
  const cc = new Map((d.players || []).flatMap(([c, ps]) => ps.map(p => [p.id, AR_CC[c] || ''])));
  arBracketDraw = () => {
    for (const [b, v] of buttons) { b.classList.toggle('on', arState.br === v); b.setAttribute('aria-pressed', arState.br === v); }
    const wide = document.getElementById('app').clientWidth - document.getElementById('left').offsetWidth >= AR_WIDE;
    box.classList.toggle('wide', arState.br && wide);
    body.innerHTML = '';
    if (!arState.br) arRenderBlocks(body, d.blocks.filter(b => rounds.some(r => r.name === b.section)));
    else if (wide) arRenderBracketWide(body, d, rounds, cc);
    else arRenderBracketTabs(body, d, rounds, cc);
  };
  arBracketDraw();
}

// un cruce: cabecera opcional, los dos jugadores y, si hay varias partidas, un botón por partida. Tocarlo abre la partida
function arBracketTie(rounds, k, j, cc, opts) {
  const t = rounds[k].slots[j], res = arRes();
  const c = arEl('div', 'bk-t');
  const one = t.games.length === 1 && rounds[k].wins === 1 ? t.games[0] : null;
  const main = arEl(one && one.has_sgf ? 'button' : 'div', 'bk-g' + (t.games.some(g => g.has_sgf) ? '' : ' no'));
  if (one) {
    main.title = one.has_sgf ? 'Open the game' : 'Not downloaded yet';
    if (one.has_sgf) main.onclick = () => arOpenGame(one, null);
  }
  if (opts.date) {
    const h = arEl('div', 'bk-d');
    h.appendChild(arEl('span', '', arShortDate(t.games[0].date || '')));
    h.appendChild(arEl('span', '', one && res ? one.result || '' : ''));
    main.appendChild(h);
  }
  [[t.a, t.na], [t.b, t.nb]].forEach(([p, n], i) => {
    const row = arEl('div', 'bk-p');
    if (one && !(k && !res)) { const s = arEl('span', 'bk-s ' + (i ? 'w' : 'b')); s.title = i ? 'White' : 'Black'; row.appendChild(s); }
    row.appendChild(arEl('span', res && t.winner !== null ? (t.winner === p.id ? 'win-n' : 'lose-n') : '', arBracketName(rounds, k, j, p, res)));
    row.lastChild.title = row.lastChild.textContent;
    if (res || !k) row.appendChild(arEl('span', 'bk-c', cc.get(p.id) || ''));
    const from = opts.date && res && arBracketFrom(rounds, k, j, p), direct = arBracketDirect(rounds, k, j, p);
    if (direct) { const s = arEl('span', 'bk-c bk-dir', direct === 'seeded' ? 'S' : '★'); s.title = direct === 'seeded' ? 'Seeded into this round' : 'Titleholder'; row.appendChild(s); }
    const extra = !one && res ? String(n) : direct && opts.date ? direct : from ? 'beat ' + (from.a.id === p.id ? from.b : from.a).name : !opts.date && one && res && !i ? one.result || '' : '';
    if (extra) row.appendChild(arEl('span', 'bk-x', extra));
    main.appendChild(row);
  });
  c.appendChild(main);
  if (!one) {
    const gs = arEl('div', 'bk-gs');
    t.games.forEach((g, i) => {
      const b = arEl('button', '', `${i + 1}${res && g.result ? ' · ' + g.result : ''}`);
      b.title = g.has_sgf ? `Game ${i + 1} · ${arShortDate(g.date || '')}` : 'Not downloaded yet';
      b.disabled = !g.has_sgf;
      b.onclick = () => arOpenGame(g, null);
      gs.appendChild(b);
    });
    c.appendChild(gs);
  }
  return c;
}

// pantallas estrechas: una ronda cada vez
// la última es «Title» si antes se decide el aspirante, y «Final» si no
function arBracketTabText(r, i, rounds) {
  if (r.id === 'titulo') return rounds.some(x => x.id === 'final') ? 'Title' : 'Final';
  return r.id !== 'final' ? String(arBracketSize(r)) : i === rounds.length - 1 ? 'Final' : 'Chall.';
}
function arRenderBracketTabs(body, d, rounds, cc) {
  const k = arBracketTab.k, go = (n) => { arBracketTab.k = n; arBracketDraw(); };
  const tabs = arEl('div', 'bk-tabs');
  rounds.forEach((r, i) => {
    const b = arEl('button', i === k ? 'on' : '', arBracketTabText(r, i, rounds));
    b.title = r.name; b.setAttribute('aria-pressed', i === k);
    b.onclick = () => go(i);
    tabs.appendChild(b);
  });
  body.appendChild(tabs);
  const h = arEl('div', 'bk-r'), r = rounds[k];
  h.appendChild(arEl('span', '', r.name + (r.slots.length > 1 ? ` ${r.played}/${r.played > r.games ? r.slots.length : r.games}` : '')));
  h.appendChild(arEl('span', '', arBracketWhen(rounds, k, d.events)));
  body.appendChild(h);
  rounds[k].slots.forEach((t, j) => {
    if (!t) return;
    const c = arBracketTie(rounds, k, j, cc, { date: true });
    const next = arRes() && arBracketNext(rounds, k, j);
    if (next) {
      const b = arEl('button', 'bk-n', `${(t.winner === t.a.id ? t.a : t.b).name} → ${next.name}`);
      b.title = 'Next opponent: see the next round';
      b.onclick = () => go(k + 1);
      c.appendChild(b);
    }
    body.appendChild(c);
  });
  if (r.pending) body.appendChild(arEl('div', 'bk-e', r.played ? `${r.pending} to be played` : 'To be played'));
  else if (!r.played) body.appendChild(arEl('div', 'bk-e', 'No games'));
}

// el cuadro entero, con líneas de cada partida a la siguiente
function arRenderBracketWide(body, d, rounds, cc) {
  const scroll = arEl('div', 'fv-scroll'), grid = arEl('div', 'bk-w');
  grid.style.minWidth = rounds.length * 200 + 'px';
  rounds.forEach((r, k) => {
    let pending = r.pending;
    const straight = k && rounds[k - 1].slots.length === r.slots.length;
    const col = arEl('div', 'bk-col'), h = arEl('div', 'bk-ch'), cells = arEl('div', 'bk-cells');
    cells.style.height = rounds[0].slots.length * 56 + 'px';
    h.appendChild(arEl('div', '', r.name));
    h.appendChild(arEl('div', '', arBracketWhen(rounds, k, d.events)));
    r.slots.forEach((t, j) => {
      const cell = arEl('div', 'bk-cell');
      if (t) {
        const from = [t.a, t.b].map(p => arBracketFrom(rounds, k, j, p));
        if (straight) { if (from[0] || from[1]) cell.appendChild(arEl('i', 'same')); from.fill(null); }
        if (from[0]) cell.appendChild(arEl('i', 'up'));
        if (from[1]) cell.appendChild(arEl('i', 'down'));
        if (from[0] || from[1]) cell.appendChild(arEl('i', 'in'));
        cell.appendChild(arBracketTie(rounds, k, j, cc, {}));
      } else if (pending-- > 0) cell.appendChild(arEl('div', 'bk-tbd', 'To be played'));
      cells.appendChild(cell);
    });
    col.appendChild(h); col.appendChild(cells); grid.appendChild(col);
  });
  scroll.appendChild(grid); body.appendChild(scroll);
}

// datos de la ficha (patrocinador, reloj, premios…): una línea cada uno
function arInfoRows(box, info) {
  for (const [k, v] of info) {
    const row = arEl('div', 'fv-i');
    row.appendChild(arEl('span', 'k', k));
    row.appendChild(arEl('span', '', v));
    box.appendChild(row);
  }
}

// bloque plegado (<details>): devuelve dónde poner su contenido
function arFold(box, title, count) {
  const d = arEl('details', 'fv-block');
  const s = arEl('summary', 'fv-bh');
  s.appendChild(arEl('span', '', title));
  if (count) s.appendChild(arEl('span', 'n', count));
  d.appendChild(s);
  box.appendChild(d);
  return d;
}

function arRenderSeries(sec, games) {
  const sc = arSeries(games);
  if (arRes() && sc.length >= 2) sec.appendChild(arEl('div', 'fv-score', `${sc[0].name} ${sc[0].n} – ${sc[1].n} ${sc[1].name}`));
  const tb = arEl('div', 'fv-list');
  games.forEach((g, i) => {
    const row = arEl('div', 'fv-g');
    row.appendChild(arEl('span', 'd', g.date || '—'));
    row.appendChild(arEl('span', 'k', g.ronda || String(i + 1)));
    const w = arRes() && arWinnerName(g) ? (g.winner_id === g.black_id ? 'b' : 'w') : null;
    row.appendChild(arGameCell(g, arPlayersEl('', arBW({ black: g.black || '?', white: g.white || '?' }), w), 'w'));
    row.appendChild(arEl('span', 'r', arRes() ? g.result || '' : ''));
    tb.appendChild(row);
  });
  sec.appendChild(tb);
}

function arRenderRounds(sec, rounds) {
  for (const [ronda, gs] of rounds) {
    if (ronda) sec.appendChild(arEl('div', 'fv-rh', ronda));
    const tb = arEl('div', 'fv-list');
    for (const g of gs) {
      const row = arEl('div', 'fv-g');
      row.appendChild(arEl('span', 'd', g.date || '—'));
      const w = arRes() && arWinnerName(g) ? (g.winner_id === g.black_id ? 'b' : 'w') : null;
      row.appendChild(arGameCell(g, arPlayersEl('', arBW({ black: g.black || '?', white: g.white || '?' }), w), 'p'));
      row.appendChild(arEl('span', 'r', arRes() ? g.result || '' : ''));
      tb.appendChild(row);
    }
    sec.appendChild(tb);
  }
}

// relevo (Nongshim): las partidas en orden y, con los resultados a la vista, cuántos jugadores le quedan a cada país
function arRenderRelay(sec, games, relay) {
  const by = new Map(relay.map(r => [r.id, r]));
  const tb = arEl('div', 'fv-list');
  games.slice().sort((a, b) => (a.date || '').localeCompare(b.date || '')).forEach((g, i) => {
    const r = by.get(g.id) || {};
    const row = arEl('div', 'fv-g');
    row.appendChild(arEl('span', 'd', `${i + 1}. ${g.date || '—'}`));
    const w = arRes() && arWinnerName(g) ? (g.winner_id === g.black_id ? 'b' : 'w') : null;
    const nm = (n, c) => c ? `${n} (${c})` : n;
    row.appendChild(arGameCell(g, arPlayersEl('', arBW({ black: nm(g.black || '?', r.b), white: nm(g.white || '?', r.w) }), w), 'p'));
    row.appendChild(arEl('span', 'r', arRes() ? g.result || '' : ''));
    tb.appendChild(row);
    if (arRes() && r.left) tb.appendChild(arEl('div', 'fv-rh', Object.entries(r.left).map(([k, v]) => `${k} ${v}`).join(' · ')));
  });
  sec.appendChild(tb);
}

function arRenderLeague(sec, games) {
  const { players, cells } = arCrossTable(games, !arRes());
  const wrap = arEl('div', 'fv-scroll');
  const tbl = arEl('table', 'fv-cross');
  const head = arEl('tr');
  head.appendChild(arEl('th', '', ''));
  head.appendChild(arEl('th', 'nm', ''));
  players.forEach((_, i) => head.appendChild(arEl('th', '', String(i + 1))));
  if (arRes()) head.appendChild(arEl('th', '', 'W–L'));
  tbl.appendChild(head);
  players.forEach((p, i) => {
    const tr = arEl('tr');
    tr.appendChild(arEl('td', 'num', String(i + 1)));
    const nm = arEl('td', 'nm');
    nm.appendChild(arPlayerLink(p.name, p.id, arShortName(p.name, 16)));
    tr.appendChild(nm);
    players.forEach((q, j) => {
      const td = arEl('td', i === j ? 'self' : '');
      for (const c of (i === j ? [] : cells[p.id + ',' + q.id] || [])) td.appendChild(arGameCell(c.g, c.mark === 'win' ? '○' : c.mark === 'loss' ? '●' : '·', c.mark));
      tr.appendChild(td);
    });
    if (arRes()) tr.appendChild(arEl('td', 'wl', `${p.w}–${p.l}`));
    tbl.appendChild(tr);
  });
  wrap.appendChild(tbl);
  sec.appendChild(wrap);
  sec.appendChild(arEl('div', 'fv-note', (arRes() ? '○ win · ● loss (for the player in the row). ' : '') + 'Tap a mark to open the game.'));
}

// «New»: partidas que han conseguido su SGF en los últimos días, agrupadas por el día en que llegó
function arNewDays(games) {
  const out = [];
  for (const g of games || []) {
    const day = String(g.sgf_since || '').slice(0, 10);
    if (!out.length || out[out.length - 1].day !== day) out.push({ day, games: [] });
    out[out.length - 1].games.push(g);
  }
  return out;
}

function arRenderNew(box, d) {
  box.appendChild(arEl('h2', '', 'New'));
  const n = d.total || 0, shown = (d.games || []).length;
  box.appendChild(arEl('div', 'facts', `${n} game${n === 1 ? '' : 's'} got their SGF in the last ${d.days} days`
    + (shown < n ? ` · showing the latest ${shown}` : '')));
  if (!shown) { box.appendChild(arEl('div', 'msg', 'Nothing new')); return; }
  for (const grp of arNewDays(d.games)) {
    box.appendChild(arEl('div', 'fv-rh', `${arShortDate(grp.day)} · ${grp.games.length}`));
    for (const g of grp.games) {
      const p = arRowParts(g, { global: true, phaseChosen: true, hide: !arState.res });
      const row = arEl('div', 'g-row two ' + (g.has_sgf ? 'has' : 'no'));
      row.appendChild(arEl('span', 'd', p.date));
      row.appendChild(arPlayersEl('p', arBW(p), p.win));
      row.appendChild(arEl('span', 'r', p.result));
      row.appendChild(arEl('span', 'x', [g.tournament_name, g.edition, g.ronda || AR_NIVEL[g.nivel] || ''].filter(Boolean).join(' · ')));
      row.title = p.title;
      row.style.cursor = 'pointer';
      row.onclick = () => g.has_sgf ? arOpenGame(g, row) : arOpenView({ k: 'edition', id: g.edition_id }, true);
      box.appendChild(row);
    }
  }
}

function arRenderNow(box) {
  box.appendChild(arEl('h2', '', 'Now'));
  const rows = arNowRows(arFollow.tournaments, !arState.res);
  box.appendChild(arEl('div', 'facts', `${rows.length} in progress of ${(arFollow.tournaments || []).length} followed` + (arState.res ? '' : ' · results hidden')));
  if (!rows.length) { box.appendChild(arEl('div', 'msg', 'Nothing in progress')); return; }
  let grp = -1;
  for (const x of rows) {
    const g = Math.min(Math.max(x.rank, 0), AR_NOW_GROUPS.length - 1);
    if (g !== grp) { grp = g; box.appendChild(arEl('div', 'fv-rh', AR_NOW_GROUPS[g])); }
    const row = arEl('div', 'fv-g lnk-row now-row');
    const k = arEl('span', 'k', x.name + ' ');
    k.appendChild(arEl('span', 'ed', arEdLabel(x.edition)));
    row.appendChild(k);
    row.appendChild(arEl('span', 'p', x.state));
    row.appendChild(arEl('span', 'r', x.next ? '▸ ' + x.next : (x.last ? 'last ' + arShortDate(x.last) : '')));
    row.title = `${x.name} ${arEdLabel(x.edition)} · ${x.sgf}`;
    row.onclick = () => arOpenView({ k: 'edition', id: x.id }, false);
    box.appendChild(row);
  }
}

function arRenderAgenda(box, d) {
  box.appendChild(arEl('h2', '', 'Agenda'));
  box.appendChild(arEl('div', 'facts', `Followed tournaments · ${arShortDate(d.from)} – ${arShortDate(d.to)} · from the Go to Everyone calendar`));
  const days = arAgendaDays(d.events, d.today);
  if (!days.length) { box.appendChild(arEl('div', 'msg', 'Nothing announced')); return; }
  let todayRow = null;
  for (const day of days) {
    const blk = arEl('div', 'ag-day ' + day.when);
    blk.appendChild(arEl('div', 'fv-rh', (day.when === 'today' ? 'Today · ' : '') + arShortDate(day.date) + ' · ' + day.date.slice(0, 4)));
    for (const v of day.events) {
      const row = arEl('div', 'fv-g' + (v.edition_id ? ' lnk-row' : ''));
      row.appendChild(arEl('span', 'k', v.tournament_name));
      row.appendChild(arEl('span', 'p', v.name + (v.until ? ` (until ${arShortDate(v.until)})` : '')));
      row.appendChild(arEl('span', 'r', v.games ? `${v.games} game${v.games > 1 ? 's' : ''} · ${v.sgf} SGF` : (day.when === 'past' ? 'no games yet' : '')));
      if (v.edition_id) row.onclick = () => arOpenView({ k: 'edition', id: v.edition_id }, false);
      blk.appendChild(row);
    }
    if (!todayRow && day.when !== 'past') todayRow = blk;
    box.appendChild(blk);
  }
  if (todayRow) requestAnimationFrame(() => { box.scrollTop = Math.max(0, todayRow.offsetTop - 60); });
}

function arRenderChampions(box, d) {
  const h = arEl('div', 'fv-h');
  h.appendChild(arEl('h2', '', `${d.tournament.name} · champions`));
  if (!arState.res) h.appendChild(arRevealButton({ k: 't', t: d.tournament.slug }));
  box.appendChild(h);
  if (d.tournament.team && !d.editions.some(r => r.champion && r.champion.id != null)) { box.appendChild(arEl('div', 'msg', 'Team league: no individual champion')); return; }
  if (!arRes()) box.appendChild(arEl('div', 'facts', 'Results hidden'));
  if (arRes() && d.titles.length) {
    const t = arEl('div', 'fv-titles');
    for (const x of d.titles.slice(0, 12)) {
      const c = arEl('span', 'chip');
      c.appendChild(arPlayerLink(x.name, x.id, `${x.name} ×${x.n}`));
      t.appendChild(c);
    }
    box.appendChild(t);
  }
  const tb = arEl('div', 'fv-list');
  for (const r of d.editions) {
    const row = arEl('div', 'fv-g lnk-row');
    row.appendChild(arEl('span', 'k', r.edition));
    row.appendChild(arEl('span', 'd', (r.to || r.from || '').slice(0, 4)));
    const c = arRes() ? r.champion : null;
    const txt = r.open ? ('● ' + (arChampText(c, false, null) || 'in progress')) : (c && c.id != null ? c.name : '—');
    const nm = arEl('span', 'p' + (c && c.source === 'ultima' ? ' guess' : ''), r.open || !(c && c.id != null) ? txt : '');
    if (!r.open && c && c.id != null) nm.appendChild(arPlayerLink(c.name, c.id));
    if (c && c.source === 'titular') nm.title = 'Some title games are missing, but this player defended the title in the next edition';
    if (c && c.source === 'ultima') nm.title = 'Guessed from the last game (no title match or final in our data)';
    row.appendChild(nm);
    row.appendChild(arEl('span', 'r', c && !r.open ? [c.score, { titulo: 'title', final: 'final', ultima: '?', titular: 'holder', liga: 'league' }[c.source] || ''].filter(Boolean).join(' ') : ''));
    row.onclick = () => arOpenView({ k: 'edition', id: r.edition_id }, false);
    tb.appendChild(row);
  }
  box.appendChild(tb);
}

// auditoría: misma presentación que la de la base de la app (tsumevault.html, F11)
const AR_SEV_COLOR = { ERROR: '#e5484d', WARNING: '#c9a86a', INFO: '#6a9fc9', PASS: '#4a915f', SKIP: '#777' };
let arAuditShowAck = false;   // «Show acknowledged»: enseña también los avisos marcados
async function arRenderAudit(box, seq, corte) {
  // corte: año a partir del cual se mira (lo guarda el servidor); undefined = el guardado
  const r = await syncFetch('/archive/audit?summary=1' + (corte === undefined ? '' : '&corte=' + encodeURIComponent(corte)));
  if (r.status === 401) throw Object.assign(new Error('token'), { code: 401 });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  const rep = await r.json();
  if (seq !== arViewSeq) return;
  const again = () => arRenderAudit(box, seq).catch(e => { box.textContent = 'KO: ' + e.message; });
  box.innerHTML = '';
  arViewTop(box);
  box.appendChild(arEl('h2', '', 'Archive audit'));
  const s = rep.summary || {};
  box.appendChild(arEl('div', 'facts', `${rep.ok ? 'OK · ' : ''}${s.errors | 0} err · ${s.warnings | 0} warn · ${s.info | 0} info · ${s.pass | 0} pass · ${Math.round(rep.elapsed_ms || 0)} ms`));
  const cut = arEl('label', 'facts', 'Ignore before year ');
  const inp = arEl('input', '');
  inp.type = 'number'; inp.min = '1900'; inp.max = '2100'; inp.style.width = '6em';
  inp.value = rep.corte || '';
  inp.title = 'Saved on the server: problems from older editions (or games) are hidden. Empty = no cut.';
  inp.onchange = () => { const v = inp.value.trim(); if (v === '' || /^\d{4}$/.test(v)) arRenderAudit(box, seq, v).catch(e => { box.textContent = 'KO: ' + e.message; }); };
  cut.appendChild(inp);
  box.appendChild(cut);
  const sa = arEl('label', 'facts', '');
  const cb = arEl('input', '');
  cb.type = 'checkbox'; cb.checked = arAuditShowAck;
  cb.onchange = () => { arAuditShowAck = cb.checked; again(); };
  sa.appendChild(cb);
  sa.appendChild(document.createTextNode(` Show acknowledged (${rep.acked | 0})`));
  box.appendChild(sa);
  const fx = arEl('button', 'ctrl-btn', 'Fixes');
  fx.title = 'Games fixed by hand from this page (undo)';
  fx.onclick = () => arFixList(again);
  box.appendChild(fx);
  const checks = rep.checks || [];
  const bad = checks.filter(c => c.severity !== 'PASS' || (arAuditShowAck && c.acked));
  for (const c of bad) {
    const row = arEl('div', 'au-row');
    const sev = arEl('span', 'sev', c.severity);
    sev.style.color = AR_SEV_COLOR[c.severity] || 'var(--dim)';
    row.appendChild(sev);
    row.appendChild(arEl('span', 'id', String(c.id)));
    const extra = [c.acked ? `${c.acked} ack` : '', c.hidden ? `+${c.hidden} before ${rep.corte}` : ''].filter(Boolean).join(' · ');
    row.appendChild(arEl('span', 'tt', `${c.title} (${c.count}${extra ? ' · ' + extra : ''})`));
    const det = arEl('div', 'det');
    det.style.display = 'none';
    det.onclick = (ev) => ev.stopPropagation();
    row.appendChild(det);
    row.onclick = () => arAuditDetail(c, det, again);
    box.appendChild(row);
  }
  const ocultos = checks.reduce((a, c) => a + (c.hidden || 0), 0);
  box.appendChild(arEl('div', 'fv-note', (bad.length ? `+ ${checks.length - bad.length} checks in PASS` : `✔ All ${checks.length} checks PASS`)
    + (ocultos ? ` · ${ocultos} hidden before ${rep.corte}` : '') + (rep.acked ? ` · ${rep.acked} acknowledged` : '')));
}

// ── botón Fix: arreglos a mano (server: /archive/fix; se guardan en el servidor y la pasada diaria los vuelve a aplicar) ──
async function arFixCall(params) {
  const r = await syncFetch('/archive/fix?' + params);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || ('HTTP ' + r.status));
  return d;
}

function arFixBox(title) {
  let box = document.getElementById('ar-fix');
  if (!box) { box = arEl('div', ''); box.id = 'ar-fix'; document.body.appendChild(box); }
  box.innerHTML = '';
  box.style.display = 'block';
  const head = arEl('div', 'fx-head');
  head.appendChild(arEl('span', '', title));
  const x = arEl('button', 'ctrl-btn', '✕');
  x.onclick = () => { box.style.display = 'none'; };
  head.appendChild(x);
  box.appendChild(head);
  return box;
}

// ── ficha de jugador (/archive/player): una vista más (con ← vuelve a donde se estaba). Datos de Wikidata y Wikipedia,
// rating de goratings, palmarés y nuestras partidas. La tiene todo jugador con partidas, con lo que haya.
// Nombre que abre la ficha. Solo donde el nombre va suelto (campeones, equipos, ligas, ratings, la partida abierta);
// dentro de una fila de partida no: allí tocar abre la partida.
function arPlayerLink(name, id, text) {
  const e = arEl('span', 'pl-lnk', text === undefined ? name : text);
  e.title = 'Player card';
  e.onclick = (ev) => { ev.stopPropagation(); arOpenView(id != null ? { k: 'player', id } : { k: 'player', n: name }, true); };
  for (const t of ['pointerdown', 'pointerup']) e.addEventListener(t, (ev) => ev.stopPropagation());   // bajo el tablero: que no pase jugada
  return e;
}
// «A, B, C» con cada nombre enlazado
function arPlayerLinks(list) {
  const e = arEl('span', '');
  list.forEach((p, i) => { if (i) e.appendChild(document.createTextNode(', ')); e.appendChild(arPlayerLink(p.name, p.id)); });
  return e;
}

// línea del Elo de goratings, semana a semana (SVG pequeño)
function arEloSvg(ratings) {
  const pts = ratings.filter(r => r[1] != null);
  if (pts.length < 2) return null;
  const W = 300, H = 50, els = pts.map(r => r[1]);
  const lo = Math.min(...els), hi = Math.max(...els), span = Math.max(hi - lo, 1);
  const xy = pts.map((r, i) => `${(i / (pts.length - 1) * (W - 4) + 2).toFixed(1)},${(H - 4 - (r[1] - lo) / span * (H - 8)).toFixed(1)}`);
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('preserveAspectRatio', 'none'); svg.setAttribute('class', 'pc-elo');
  const pl = document.createElementNS(NS, 'polyline');
  pl.setAttribute('points', xy.join(' ')); pl.setAttribute('fill', 'none'); pl.setAttribute('stroke', 'currentColor'); pl.setAttribute('stroke-width', '1.5');
  svg.appendChild(pl);
  const t = document.createElementNS(NS, 'title');
  t.textContent = `${pts[0][0]}: ${pts[0][1]} → ${pts[pts.length - 1][0]}: ${pts[pts.length - 1][1]} (min ${lo}, max ${hi})`;
  svg.appendChild(t);
  return svg;
}

function arCardLink(text, href) {
  const a = arEl('a', '', text);
  a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer';
  return a;
}

// títulos agrupados por torneo: «Kisei ×3: 2023 · 2022 …» (cada año abre la edición)
function arCardTitles(list, rivalWord) {
  const by = new Map();
  for (const t of list) { if (!by.has(t.tournament)) by.set(t.tournament, []); by.get(t.tournament).push(t); }
  const box = arEl('div', 'pc-tit');
  for (const [name, eds] of [...by.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]))) {
    const row = arEl('div', 'pc-trow');
    row.appendChild(arEl('span', 'k', `${name} ×${eds.length}`));
    const v = arEl('span', 'v');
    eds.forEach((e, i) => {
      if (i) v.appendChild(document.createTextNode(' · '));
      const s = arEl('span', 'lnk', e.year || e.edition);
      s.title = `${e.edition}${e.score ? ' · ' + e.score : ''}${e.rival ? ` · ${rivalWord} ${e.rival}` : ''}`;
      s.onclick = () => arOpenView({ k: 'edition', id: e.edition_id }, false);
      v.appendChild(s);
    });
    row.appendChild(v);
    box.appendChild(row);
  }
  return box;
}

// arriba a la derecha de la ficha: la foto que Victor haya puesto en archive/fotos/ del servidor (con el token; se guarda
// para verla sin conexión) o, si no hay, un recuadro que dice qué nombre de fichero espera (al pulsarlo lo copia)
function arPhotoSlot(d) {
  const slot = arEl('div', 'pc-photo');
  if (d.photo) {
    arFetchJson('/archive/foto?id=' + d.id).then(({ data }) => {
      if (!data || !data.data) return;
      const im = arEl('img', '');
      im.src = `data:${data.mime};base64,${data.data}`; im.alt = d.name; im.title = data.file;
      slot.appendChild(im);
    }).catch(() => { slot.classList.add('empty'); slot.textContent = '📷'; });
    return slot;
  }
  slot.classList.add('empty');
  slot.textContent = '📷';
  const names = d.photo_names || [];
  slot.title = names.length ? `No photo. Put it in /opt/tsumevault/archive/fotos/ as ${names.join(' or ')} (also .png or .webp). Click to copy the name.` : 'No photo';
  slot.onclick = () => { if (names.length && navigator.clipboard) navigator.clipboard.writeText(names[0]).then(() => { slot.textContent = '✓'; setTimeout(() => { slot.textContent = '📷'; }, 1200); }).catch(() => { }); };
  return slot;
}

function arRenderPlayer(view, d) {
  const i = d.info || {};
  const box = arEl('div', 'pc-view');
  view.appendChild(box);
  box.appendChild(arEl('h2', '', d.name));
  const top = arEl('div', 'pc-top');
  const facts = arEl('div', 'pc-facts');
  const native = (i.native && i.native.length ? i.native : d.aliases.filter(a => /[^\u0000-\u024f]/.test(a))).slice(0, 3);
  if (native.length) facts.appendChild(arEl('div', 'pc-native', native.join(' · ')));
  const born = [i.birth && ('Born ' + i.birth), i.birthplace, i.death && ('died ' + i.death)].filter(Boolean).join(', ');
  const line = [d.nationality, i.citizenship, born].filter(Boolean).join(' · ');
  if (line) facts.appendChild(arEl('div', '', line));
  if (i.elo != null) {
    const r = arEl('div', 'pc-rating');
    const rk = arEl('span', 'lnk', `goratings #${i.rank}`);
    rk.title = 'Ratings list';
    rk.onclick = () => arOpenView({ k: 'ratings' }, false);
    r.appendChild(rk);
    r.appendChild(document.createTextNode(` · Elo ${i.elo} `));
    r.appendChild(arEl('span', 'fv-note', `(${i.rating_date})`));
    facts.appendChild(r);
  } else if (d.ratings.length) {
    const last = d.ratings[d.ratings.length - 1];
    facts.appendChild(arEl('div', 'pc-rating', `goratings: last seen ${last[0]}, Elo ${last[1]}`));
  }
  top.appendChild(facts);
  top.appendChild(arPhotoSlot(d));
  box.appendChild(top);
  const svg = arEloSvg(d.ratings);
  if (svg) box.appendChild(svg);
  if (i.bio) box.appendChild(arEl('div', 'pc-bio', i.bio));
  const links = arEl('div', 'pc-links');
  if (i.wiki_url) links.appendChild(arCardLink('Wikipedia', i.wiki_url));
  if (i.wikidata_url) links.appendChild(arCardLink('Wikidata', i.wikidata_url));
  if (i.goratings_url) links.appendChild(arCardLink('goratings', i.goratings_url));
  for (const l of i.links || []) links.appendChild(arCardLink(l.label, l.url));   // de su página de goratings: baduk.or.kr…
  if (i.bio) links.appendChild(arEl('span', 'fv-note', 'Bio: Wikipedia, CC BY-SA'));
  const all = arEl('span', 'lnk', 'All games');
  all.title = 'Show their games in the Archive tab';
  all.onclick = () => { arState.p1 = { id: d.id, name: d.name }; arState.p2 = null; arState.color = 'any'; arState.tab = 'archive'; arSyncFilters(); arSaveState(); arApplyTab(); arReloadList(); };
  links.appendChild(all);
  box.appendChild(links);

  const s = d.stats;
  box.appendChild(arEl('h3', '', 'In our archive'));
  if (arState.res) {
    const pct = s.wins + s.losses ? Math.round(100 * s.wins / (s.wins + s.losses)) : null;
    box.appendChild(arEl('div', '', `${s.games} games · ${s.wins}–${s.losses}${pct != null ? ` (${pct}%)` : ''} · black ${s.black[0]}–${s.black[1]} · white ${s.white[0]}–${s.white[1]}`));
    box.appendChild(arEl('div', 'fv-note', `${(s.first || '').slice(0, 4)}–${(s.last || '').slice(0, 4)} · ` +
      s.years.slice(-8).reverse().map(y => `${y[0]} ${y[1]}–${y[2]}`).join(' · ')));
  } else box.appendChild(arEl('div', '', `${s.games} games (results hidden)`));
  if (arState.res && (d.titles.length || d.finals.length)) {
    box.appendChild(arEl('h3', '', `Titles (${d.titles.length})`));
    if (d.titles.length) box.appendChild(arCardTitles(d.titles, 'vs'));
    if (d.finals.length) { box.appendChild(arEl('h3', '', `Runner-up (${d.finals.length})`)); box.appendChild(arCardTitles(d.finals, 'lost to')); }
    box.appendChild(arEl('div', 'fv-note', 'Only the followed competitions, with our own champion'));
  }
  if (d.opponents.length) {
    box.appendChild(arEl('h3', '', 'Most played'));
    const ops = arEl('div', 'pc-ops');
    for (const o of d.opponents) {
      const row = arEl('div', 'pc-op');
      row.appendChild(arPlayerLink(o.name || '?', o.id));
      const v = arEl('span', 'v lnk', arState.res ? `${o.wins}–${o.losses}` : `${o.games} games`);
      v.title = 'See their games';
      v.onclick = () => {
        arState.p1 = { id: d.id, name: d.name }; arState.p2 = { id: o.id, name: o.name }; arState.color = 'any';
        arState.tab = 'archive'; arSyncFilters(); arSaveState(); arApplyTab(); arReloadList();
      };
      row.appendChild(v);
      ops.appendChild(row);
    }
    box.appendChild(ops);
  }
}

// ── ratings (/archive/ratings): la lista de goratings de la semana, con filtros; el nombre abre la ficha si es nuestro ──
let arRatingsF = { cc: '', sex: '', q: '' };
function arRatingsFilter(rows, f) {
  const q = (f.q || '').trim().toLowerCase();
  return rows.filter(r => (!f.cc || r.cc === f.cc) && (!f.sex || r.sex === f.sex) && (!q || (r.name || '').toLowerCase().includes(q)));
}
function arRenderRatings(box, d) {
  box.appendChild(arEl('h2', '', 'Ratings'));
  if (!d.rows.length) { box.appendChild(arEl('div', 'msg', 'No ratings list yet: it is downloaded once a week')); return; }
  box.appendChild(arEl('div', 'facts', `goratings.org · week of ${d.date}${d.prev ? ` · change since ${d.prev}` : ''} · ${d.rows.length} players`));
  const bar = arEl('div', 'rt-bar');
  const wk = arEl('select', '');
  for (const f of d.dates) { const o = arEl('option', '', f); o.value = f; o.selected = f === d.date; wk.appendChild(o); }
  wk.onchange = () => arOpenView({ k: 'ratings', d: wk.value === d.dates[0] ? undefined : wk.value }, false);
  const cc = arEl('select', '');
  const ccs = [...new Set(d.rows.map(r => r.cc).filter(Boolean))].sort();
  for (const [v, t] of [['', 'All countries'], ...ccs.map(c => [c, c.toUpperCase()])]) { const o = arEl('option', '', t); o.value = v; o.selected = v === arRatingsF.cc; cc.appendChild(o); }
  const sx = arEl('select', '');
  for (const [v, t] of [['', '♂♀'], ['M', '♂ Men'], ['F', '♀ Women']]) { const o = arEl('option', '', t); o.value = v; o.selected = v === arRatingsF.sex; sx.appendChild(o); }
  const q = arEl('input', '');
  q.placeholder = 'name'; q.value = arRatingsF.q;
  bar.appendChild(wk); bar.appendChild(cc); bar.appendChild(sx); bar.appendChild(q);
  box.appendChild(bar);
  const tb = arEl('table', 'rt-tbl');
  const paint = () => {
    tb.innerHTML = '';
    const h = arEl('tr');
    for (const t of ['#', 'Name', '', '', 'Elo', '±', 'Games']) h.appendChild(arEl('th', '', t));
    tb.appendChild(h);
    for (const r of arRatingsFilter(d.rows, arRatingsF)) {
      const tr = arEl('tr', r.id != null ? 'ours' : '');
      tr.appendChild(arEl('td', 'num', String(r.rank)));
      const nm = arEl('td', 'nm');
      nm.appendChild(r.id != null ? arPlayerLink(r.name, r.id) : arEl('span', '', r.name));
      tr.appendChild(nm);
      tr.appendChild(arEl('td', '', r.sex === 'F' ? '♀' : r.sex === 'M' ? '♂' : ''));
      tr.appendChild(arEl('td', 'cc', (r.cc || '').toUpperCase()));
      tr.appendChild(arEl('td', 'num', r.elo == null ? '' : String(r.elo)));
      tr.appendChild(arEl('td', 'num ' + (r.delta > 0 ? 'up' : r.delta < 0 ? 'down' : ''), r.new ? 'new' : r.delta ? (r.delta > 0 ? '+' : '') + r.delta : ''));
      tr.appendChild(arEl('td', 'num', r.games ? String(r.games) : ''));
      tb.appendChild(tr);
    }
  };
  const set = () => { arRatingsF = { cc: cc.value, sex: sx.value, q: q.value }; paint(); };
  cc.onchange = set; sx.onchange = set; q.oninput = set;
  paint();
  box.appendChild(tb);
  box.appendChild(arEl('div', 'fv-note', 'Ratings: goratings.org (WHR). Underlined names have a card in our archive.'));
}

// el formulario de una partida: qué arreglar, el valor, una nota; y los arreglos que ya tiene, para deshacerlos
async function arFixOpen(gid, onDone) {
  const box = arFixBox('Fix');
  box.appendChild(arEl('div', 'fv-note', 'Loading…'));
  let d;
  try { d = await arFixCall('partida=' + encodeURIComponent(gid)); } catch (e) { box.lastChild.textContent = 'KO: ' + e.message; return; }
  box.removeChild(box.lastChild);
  const g = d.game;
  box.appendChild(arEl('div', 'fx-g', `${g.date || '—'} · ${g.black || '?'} – ${g.white || '?'} · ${g.result || 'no result'}`));
  box.appendChild(arEl('div', 'fv-note', `${g.torneo} ${g.edicion_label || g.edicion} · ${g.seccion || 'no phase'} · ${g.has_sgf ? 'SGF' : 'no SGF'}${g.visible ? '' : ' · hidden'}`));
  for (const a of d.arreglos.filter(x => x.activo)) {
    const row = arEl('div', 'fx-a');
    row.appendChild(arEl('span', '', `✓ ${a.fecha} ${d.tipos[a.tipo] || a.tipo}${a.valor ? ': ' + a.valor : ''}${a.nota ? ' «' + a.nota + '»' : ''}`));
    const u = arEl('button', 'ctrl-btn', 'Undo');
    u.onclick = async () => { try { await arFixCall('deshacer=' + a.n); arFixOpen(gid, onDone); if (onDone) onDone(); } catch (e) { alert('KO: ' + e.message); } };
    row.appendChild(u);
    box.appendChild(row);
  }
  const sel = arEl('select', '');
  for (const [k, v] of Object.entries(d.tipos)) if (k !== 'unir') { const o = arEl('option', '', v); o.value = k; sel.appendChild(o); }
  box.appendChild(sel);
  const val = arEl('div', 'fx-val');
  box.appendChild(val);
  let input = null;
  const pinta = () => {
    val.innerHTML = '';
    const t = sel.value;
    if (t === 'fase' || t === 'edicion') {
      input = arEl('select', '');
      for (const o of (t === 'fase' ? d.fases : d.ediciones)) { const op = arEl('option', '', o.name); op.value = o.id; input.appendChild(op); }
      if (t === 'fase' && !d.fases.length) { val.appendChild(arEl('div', 'fv-note', 'This tournament is not configured: no phases to choose')); input = null; return; }
    } else if (t === 'resultado' || t === 'negras' || t === 'blancas') {
      input = arEl('input', '');
      input.placeholder = t === 'resultado' ? 'B+R, W+1.5, B+T, Void, Jigo…' : 'exact name of an existing player';
      input.value = t === 'resultado' ? (g.result || '') : t === 'negras' ? (g.black || '') : (g.white || '');
    } else input = null;
    if (input) val.appendChild(input);
  };
  sel.onchange = pinta; pinta();
  const nota = arEl('input', 'fx-nota'); nota.placeholder = 'note (optional)';
  box.appendChild(nota);
  const ok = arEl('button', 'ctrl-btn', 'Apply');
  const msg = arEl('div', 'fv-note', '');
  ok.onclick = async () => {
    try {
      const r = await arFixCall(`partida=${encodeURIComponent(gid)}&tipo=${sel.value}&valor=${encodeURIComponent(input ? input.value : '')}&nota=${encodeURIComponent(nota.value)}`);
      if (sel.value === 'sin_sgf') { try { (await caches.open(AR_CACHE)).delete('/archive/sgf?id=' + gid); } catch (e) { /* sin caché */ } }
      msg.textContent = r.al_momento ? 'Saved and applied.' : 'Saved: it will show after the next rebuild (archivo_diario.sh --solo-catalogo).';
      if (onDone) onDone();
      setTimeout(() => arFixOpen(gid, onDone), 1200);
    } catch (e) { msg.textContent = 'KO: ' + e.message; }
  };
  box.appendChild(ok);
  box.appendChild(msg);
}

// todos los arreglos, con «Undo»
async function arFixList(onDone) {
  const box = arFixBox('Fixes');
  let d;
  try { d = await arFixCall('lista=1'); } catch (e) { box.appendChild(arEl('div', 'fv-note', 'KO: ' + e.message)); return; }
  const act = d.arreglos.filter(a => a.activo).reverse();
  if (!act.length) box.appendChild(arEl('div', 'fv-note', 'No fixes yet'));
  for (const a of act) {
    const row = arEl('div', 'fx-a');
    row.appendChild(arEl('span', '', `${a.fecha} · ${d.tipos[a.tipo] || a.tipo}${a.valor ? ': ' + a.valor : ''} · ${a.que || ''}${a.nota ? ' «' + a.nota + '»' : ''}`));
    const u = arEl('button', 'ctrl-btn', 'Undo');
    u.onclick = async () => { try { await arFixCall('deshacer=' + a.n); arFixList(onDone); if (onDone) onDone(); } catch (e) { alert('KO: ' + e.message); } };
    row.appendChild(u);
    box.appendChild(row);
  }
}

// un aviso para leer: su JSON sin las claves internas (_key, _nota, _fecha)
function arAuditText(e) {
  return JSON.stringify(Object.fromEntries(Object.entries(e).filter(([k]) => !k.startsWith('_'))));
}

async function arAuditAck(c, params, again) {
  const r = await syncFetch(`/archive/audit_ack?check=${encodeURIComponent(c.id)}&${params}`);
  if (!r.ok) { alert('KO: ' + ((await r.json().catch(() => ({}))).error || r.status)); return; }
  again();
}

async function arAuditDetail(c, det, again) {
  if (det.style.display !== 'none') { det.style.display = 'none'; return; }
  det.style.display = 'block';
  if (det.dataset.loaded) return;
  det.textContent = 'Loading…';
  try {
    const r = await syncFetch('/archive/audit?verbose=1&check=' + encodeURIComponent(c.id) + (arAuditShowAck ? '&show_acked=1' : ''));
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const full = ((await r.json()).checks || [])[0];
    det.textContent = '';
    if (full && full.note) det.appendChild(arEl('div', 'fv-note', full.note));
    const ex = (full && full.examples) || [];
    const ackable = !/^[AT]/.test(String(c.id));
    if (ackable && ex.length > 1) {
      const all = arEl('button', 'ctrl-btn', `Ack all ${ex.length}`);
      all.onclick = () => {
        const nota = prompt(`Acknowledge the ${ex.length} current warnings of ${c.id}? Note (optional):`, '');
        if (nota !== null) arAuditAck(c, 'all=1&nota=' + encodeURIComponent(nota), again);
      };
      det.appendChild(all);
    }
    const list = arEl('div', 'au-ex');
    for (const e of ex) {
      const line = arEl('div', 'au-exl');
      line.appendChild(arEl('code', '', arAuditText(e)));
      for (const gid of [e.id, ...String(e.ids || '').split(',')].filter(x => /^[0-9a-f]{32}$/.test(x || ''))) {
        const f = arEl('button', 'ctrl-btn', 'Fix');
        f.title = 'Fix game ' + gid;
        f.onclick = () => arFixOpen(gid, again);
        line.appendChild(f);
      }
      const k10 = c.id === 'K10' && /^(.+?) \(\d+ partidas\) ¿es (.+)\?$/.exec(e.detail || '');
      if (k10) {
        const f = arEl('button', 'ctrl-btn', 'Same player');
        f.onclick = async () => {
          if (!confirm(`«${k10[1]}» is «${k10[2]}»? Their games go to «${k10[2]}» after the next rebuild.`)) return;
          try { await arFixCall(`tipo=unir&valor=${encodeURIComponent(k10[2] + ' = ' + k10[1])}`); alert('Saved: it will show after the next rebuild (archivo_diario.sh --solo-catalogo).'); }
          catch (err) { alert('KO: ' + err.message); }
        };
        line.appendChild(f);
      }
      if (ackable && e._key) {
        const b = arEl('button', 'ctrl-btn', 'Ack');
        b.onclick = () => {
          const nota = prompt('Acknowledge this warning. Note (optional):', '');
          if (nota !== null) arAuditAck(c, `key=${encodeURIComponent(e._key)}&nota=${encodeURIComponent(nota)}`, again);
        };
        line.appendChild(b);
      }
      list.appendChild(line);
    }
    for (const e of (full && full.acked_examples) || []) {
      const line = arEl('div', 'au-exl ack');
      line.appendChild(arEl('code', '', `✓ ${e._fecha || ''} ${e._nota ? '«' + e._nota + '» ' : ''}${arAuditText(e)}`));
      const b = arEl('button', 'ctrl-btn', 'Un-ack');
      b.onclick = () => arAuditAck(c, `key=${encodeURIComponent(e._key)}&off=1`, again);
      line.appendChild(b);
      list.appendChild(line);
    }
    if (!list.children.length) list.appendChild(arEl('div', 'fv-note', '(no examples)'));
    det.appendChild(list);
    det.dataset.loaded = '1';
  } catch (e) { det.textContent = 'KO: ' + e.message; }
}

// check «Result»: repinta lo que esté a la vista con los datos ya cargados (la vista del centro se vuelve a pedir)
function arApplyResults() {
  arHideReveal();
  const box = document.getElementById('list'), keep = box.scrollTop;
  if (arGames.length) { arRenderList(false); box.scrollTop = keep; }
  if (arFollow) arRenderFollow();
  arShowResult();
  anRenderInfo();
  if (arViewVisible && arState.fv && arState.fv.k !== 'audit') arOpenView(arState.fv, false, false);
}

function arInit() {
  const fixBtn = document.getElementById('ar-btn-fix');
  if (fixBtn) fixBtn.onclick = () => { if (arLast && arLast.id) arFixOpen(arLast.id); };
  bsApply('archive');   // estilo del tablero del archivo (⚙ de la app, «Apply to: Archive»); js/board_style.js
  arLoadState();
  gmInitControls();
  arRenderP1 = arPlayerInput('f-p1', 'f-p1-box', 'p1');
  arRenderP2 = arPlayerInput('f-p2', 'f-p2-box', 'p2');
  arSyncFilters();
  document.getElementById('tree-filter').addEventListener('input', arRenderTree);
  document.getElementById('tree-fol').checked = arState.fol;
  document.getElementById('tree-fol').addEventListener('change', (e) => { arState.fol = e.target.checked; arSaveState(); arRenderTree(); });
  gmHideResult = !arState.res;
  document.getElementById('show-res').checked = arState.res;
  document.getElementById('show-res').addEventListener('change', (e) => { arState.res = e.target.checked; arSaveState(); arApplyResults(); });
  for (const b of document.querySelectorAll('#tabs .tab')) b.onclick = () => { arState.tab = b.dataset.tab; arSaveState(); arApplyTab(); };
  document.getElementById('f-color').addEventListener('change', (e) => { arState.color = e.target.value; arSaveState(); arReloadList(); });
  for (const id of ['f-y1', 'f-y2']) {
    document.getElementById(id).addEventListener('change', (e) => {
      const v = e.target.value.trim();
      arState[id === 'f-y1' ? 'y1' : 'y2'] = /^\d{4}$/.test(v) ? v : '';
      e.target.value = arState[id === 'f-y1' ? 'y1' : 'y2'];
      arSaveState(); arReloadList();
    });
  }
  document.getElementById('f-sgf').addEventListener('change', (e) => { arState.sgf = e.target.checked; arSaveState(); arReloadList(); });
  document.getElementById('to-app').onclick = () => { window.location.href = 'tsumevault.html'; };
  document.getElementById('mob-back').onclick = () => { if (arNavDepth()) history.back(); else { arHideReveal(); document.getElementById('app').classList.remove('mob-board'); } };
  document.getElementById('main').addEventListener('scroll', (e) => { if (arViewVisible) arNavScroll = e.target.scrollTop; });
  window.addEventListener('popstate', (e) => { arNavShow(e.state); });
  let rt = null;
  window.addEventListener('resize', () => {
    clearTimeout(rt);
    rt = setTimeout(() => {
      if (arViewVisible) { if (arBracketDraw) arBracketDraw(); }
      else if (gmActive && wgoBoard && !arInfoVisible && document.getElementById('board-wrap').style.display !== 'none') { initBoard(boardSize); gmRenderCurrentNode(); }
    }, 200);
  });
  arApplyTab();
  arLoadTree().then(() => {
    arReloadList();
    // la vista de seguimiento que se dejó abierta vuelve (en móvil, sin saltar de pantalla); si no, la ficha del torneo
    // al recargar (o al volver desde la app con «atrás») se sigue en la pantalla en la que se estaba
    if (arNavDepth()) { arNavShow(history.state); return; }
    const fv = arState.tab === 'follow' ? arSanitizeView(arState.fv) : null;
    history.replaceState({ ar: 0, s: 'list', fv }, '');
    if (fv) arOpenView(fv, false, false); else arShowInfo(false, false);
  });
  // sin conexión: el service worker de TsumeVault (ámbito /tsumevault/) ya sirve esta página; solo se registra
  // aquí si aún no hay ninguno, con la misma URL que usa tsumevault.html, para no pelearse con el suyo
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.getRegistration('/tsumevault/').then(reg => { if (!reg) navigator.serviceWorker.register('/tsumevault/sw.js'); }).catch(() => { });
  }
}

// los tests cargan el fichero con globalThis.AR_NO_INIT = true para probar solo las funciones puras
if (!globalThis.AR_NO_INIT) {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', arInit); else arInit();
}
