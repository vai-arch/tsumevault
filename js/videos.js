// TsumeVault — biblioteca de vídeos (entrega 2, docs/WORKPLAN_VIDEOS.md). Lo usa videos.html, después de board_core.js
// (servidor, token y syncFetch). Datos: /videos/* del servidor (server/videos_api.py).
//
// Cuatro vistas a la izquierda (biblioteca, canales, novedades y copias) y el vídeo a la derecha; en el móvil, de una en una.
// El reproductor es el de YouTube incrustado: es lo que permite saber por dónde ibas. La posición se guarda cada 15 segundos,
// al pausar, al cambiar de vídeo y al salir; el servidor marca «visto» al pasar del 90 %.

// ══ Funciones puras (tests/test_videos_page.js) ══
const VD_STATE_KEY = 'videos_state_v1', VD_CACHE = 'tsumevault-videos-data', VD_PAGE = 60, VD_SAVE_MS = 15000, VD_BACK_S = 3;

function vdEmptyState() {
  // cv: dónde se está en Channels: null (lista) | {c: canal} | {c, set: 'all'|'none'} | {c, p: playlist}
  return { tab: 'lib', seen: '0', ch: '', pl: '', tags: [], q: '', cv: null, cq: '', sort: 'mbmin', show: 'ok', codec: '' };
}
function vdSanitizeState(o) {
  const s = vdEmptyState(), str = (v) => typeof v === 'string' && v.length < 80;
  if (!o || typeof o !== 'object') return s;
  if (['lib', 'ch', 'new', 'cp'].includes(o.tab)) s.tab = o.tab;
  if (['0', '1', 'all'].includes(o.seen)) s.seen = o.seen;
  for (const k of ['ch', 'pl', 'codec']) if (str(o[k])) s[k] = o[k];
  if (Array.isArray(o.tags)) s.tags = o.tags.filter(Number.isInteger);
  if (['mbmin', 'size', 'date'].includes(o.sort)) s.sort = o.sort;
  if (['ok', 'extra', 'errors'].includes(o.show)) s.show = o.show;
  if (o.cv && str(o.cv.c)) s.cv = str(o.cv.p) ? { c: o.cv.c, p: o.cv.p } : ['all', 'none'].includes(o.cv.set) ? { c: o.cv.c, set: o.cv.set } : { c: o.cv.c };
  return s;                                     // los textos de búsqueda no se recuerdan
}
// ruta de la lista de vídeos que se está viendo, o null si la vista no es una lista de vídeos
function vdListPath(s, offset, limit) {
  const q = [], add = (k, v) => { if (v !== '' && v != null) q.push(k + '=' + encodeURIComponent(v)); };
  let base;
  if (s.tab === 'lib') { base = 'library'; add('seen', s.seen); add('channel', s.ch); add('playlist', s.pl); add('tags', s.tags.join(',')); add('q', s.q.trim()); }
  else if (s.tab === 'new') base = 'news';
  else if (s.tab === 'cp') { base = 'copies'; add('sort', s.sort); add('show', s.show); if (s.show === 'ok') add('codec', s.codec); }
  else if (s.cv && s.cv.p) { base = 'catalog'; add('playlist', s.cv.p); add('q', s.cq.trim()); }
  else if (s.cv && s.cv.set) { base = 'catalog'; add('channel', s.cv.c); add('set', s.cv.set); add('q', s.cq.trim()); }
  else return null;
  add('offset', offset || 0); add('limit', limit || VD_PAGE);
  return `/videos/${base}?${q.join('&')}`;
}
function vdDur(s) {
  s = Math.max(0, Math.round(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), p = (n) => String(n).padStart(2, '0');
  return h ? `${h}:${p(m)}:${p(s % 60)}` : `${m}:${p(s % 60)}`;
}
function vdSize(b) {
  return b >= 1073741824 ? (b / 1073741824).toFixed(b >= 107374182400 ? 0 : 1) + ' GB' : Math.round((b || 0) / 1048576) + ' MB';
}
function vdDate(iso) { return /^\d{4}-\d\d-\d\d/.test(iso || '') ? iso.slice(0, 10) : ''; }
// segundo en el que empieza: un poco antes de donde se dejó; lo ya visto, desde el principio
function vdStart(v) { return v.seen_at || !v.half ? 0 : Math.max(0, Math.floor(v.pos) - VD_BACK_S); }
function vdPct(v) { return v.half && v.dur ? Math.min(100, Math.round(v.pos / v.dur * 100)) : 0; }
function vdYtUrl(id, pos) { return `https://www.youtube.com/watch?v=${encodeURIComponent(id)}` + (pos >= 1 ? `&t=${Math.floor(pos)}s` : ''); }
function vdNow() { return new Date().toISOString().slice(0, 19) + 'Z'; }
// segunda línea de una fila: [[texto, clase, tooltip]]
function vdMeta(v, tab) {
  const m = [];
  if (tab === 'cp' && v.copy_info) {
    const k = v.copy_info;
    if (k.status !== 'ok') return [[k.status === 'impossible' ? 'no copy possible' : k.status === 'failed' ? 'failed' : `retry ${vdDate(k.next_try)}`, 'r', k.error || ''], [k.error || '', '', '']];
    m.push([`${(k.mb_per_min || 0).toFixed(1)} MB/min`, k.vcodec === 'h264' && k.mb_per_min >= 7 ? 'r' : 'k', k.vcodec === 'h264' ? 'H.264: converting it could save space' : 'Already well compressed: converting it would not help'],
      [vdSize(k.size), '', k.file || ''], [`${k.vcodec || '?'} ${k.height || '?'}p`, '', `${k.vcodec} + ${k.acodec}, ${k.language || '?'}, ${k.pc || ''}`]);
    return m;
  }
  if (v.state === 'gone') m.push(['gone', 'r', 'No longer on YouTube']);
  if (v.kind === 'live') m.push(['live', 'k', 'Recording of a live stream']);
  if (v.kind === 'short') m.push(['short', 'k', '']);
  if (v.members) m.push(['members', 'k', 'Only for members of the channel: it cannot be copied']);
  if (v.other) m.push(['other channel', 'r', 'From a channel you do not follow: it is not added with the playlist']);
  if (v.lib && v.cp === 'ok') m.push(['⬇', 'g', 'Copied to your PC']);
  else if (v.lib && !v.members && v.copy != null && !v.copy) m.push(['no copy', 'r', 'Your PC will not copy it. Open it to change that']);
  m.push([v.channel, '', ''], [vdDate(v.pub), '', '']);
  return m;
}
// botón de la copia: dice cómo está, no lo que hace. [texto, tooltip, clase]
function vdCopyState(v) {
  if (v.cp === 'ok') return ['⬇ Copied', `On your PC: ${v.cp_file}`, 'ok'];
  if (!v.copy) return ['⬇ No copy', 'Your PC will not copy it. Press if you want a copy', ''];
  if (v.cp === 'impossible' || v.cp === 'failed') return ['⬇ Copy failed', `${v.cp_err || ''}\nPress if you do not want a copy`, ''];
  return ['⬇ Will be copied', 'Your PC will copy it the next time. Press if you do not want a copy', 'on'];
}
// filas con sus separadores: en la biblioteca pendiente, «Continue» y «To watch»
function vdSections(videos, s) {
  const split = s.tab === 'lib' && s.seen !== '1' && videos.some(v => v.half), out = [];
  let last = null;
  for (const v of videos) {
    const h = !split ? null : v.half ? 'Continue' : s.seen === 'all' ? 'The rest' : 'To watch';
    if (h !== last) { out.push({ sec: h }); last = h; }
    out.push({ v });
  }
  return out;
}
// el siguiente: con una playlist, el del curso (la lista empieza por lo que está a medias); si no, el de debajo
function vdNext(videos, v) {
  if (v.ord === undefined || v.ord === null) return videos[videos.findIndex(x => x.id === v.id) + 1 || videos.length] || null;
  return videos.filter(x => x.ord > v.ord).sort((a, b) => a.ord - b.ord)[0] || null;
}
// lo que dice el reproductor cuando un vídeo no se puede ver aquí
function vdNope(v, code) {
  const file = v.cp === 'ok' ? `\nYour copy: ${v.cp_file}` : '';
  if (v.state === 'gone' || code === 100) return 'This video is no longer on YouTube.' + file;
  if (code === 101 || code === 150 || !v.embed) return 'The channel does not allow this video outside YouTube.';
  if (v.members) return 'Only for members of the channel. If you are one, open it on YouTube.';
  return 'YouTube cannot play this video here.' + file;
}

// ══ Página ══
let vdS = vdEmptyState(), vdVideos = [], vdTotal = 0, vdSeq = 0, vdSel = new Map(), vdTags = [], vdChans = [], vdCat = null, vdHead = null, vdCur = null, vdCurPos = 0;
let vdPlayer = null, vdReady = false, vdTimer = null, vdSaved = null, vdWant = 0, vdTries = 0, vdSettleT = null, vdPoll = null, vdToastT = null;
const $ = (id) => document.getElementById(id);

function vdEl(tag, cls, text, props) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return Object.assign(e, props || {});
}
function vdBtn(text, title, fn, cls) {
  return vdEl('button', 'btn' + (cls ? ' ' + cls : ''), text, { type: 'button', title, onclick: (e) => { e.stopPropagation(); fn(e); } });
}
function vdSaveState() { lsSet(VD_STATE_KEY, JSON.stringify(vdS)); }
function vdToast(text, action, fn) {
  const t = $('toast');
  t.replaceChildren(vdEl('span', '', text));
  if (action) t.appendChild(vdEl('button', '', action, { onclick: () => { t.style.display = 'none'; fn(); } }));
  t.style.display = 'flex';
  clearTimeout(vdToastT);
  vdToastT = setTimeout(() => { t.style.display = 'none'; }, action ? 7000 : 4000);
}
// red primero; sin conexión, la última copia guardada en este dispositivo
async function vdGet(path) {
  let cache = null;
  try { cache = await caches.open(VD_CACHE); } catch (e) { /* sin caché: solo con conexión */ }
  let r;
  try {
    r = await syncFetch(path, { signal: AbortSignal.timeout(15000) });
  } catch (err) {
    const hit = cache && await cache.match(path);
    $('off').style.display = 'inline';
    if (hit) return hit.json();
    throw new Error('No connection');
  }
  $('off').style.display = 'none';
  if (r.status === 401) throw new Error('Wrong or missing token: set it in TsumeVault ⚙');
  if (r.status === 404 && !path.startsWith('/videos/catalog') && !path.startsWith('/videos/video')) throw new Error('The server does not have the videos yet: deploy it');
  if (!r.ok) throw new Error(`The server answered ${r.status}`);
  if (cache) { try { await cache.put(path, r.clone()); } catch (e) { /* sin sitio: da igual */ } }
  return r.json();
}
// cambio en el servidor. Devuelve la respuesta, o null (y lo dice) si no se ha podido
async function vdPost(path, body, quiet) {
  try {
    const r = await syncFetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(30000) });
    const d = await r.json().catch(() => ({}));
    if (r.ok) return d;
    if (!quiet) vdToast(r.status === 401 ? 'Wrong or missing token' : d.error || `The server answered ${r.status}`);
    return Object.assign({ failed: r.status }, d);
  } catch (e) {
    if (!quiet) vdToast('No connection: nothing was changed');
    return null;
  }
}
const vdOk = (r) => r && !r.failed;

// ── Lista ──
function vdMsg(text) { $('list').replaceChildren(vdEl('div', 'msg', text)); }
function vdSetNews(n) { $('n-news').textContent = n ? String(n) : ''; }

async function vdLoad() {
  const seq = ++vdSeq;
  vdSelClear();
  for (const b of $('tabs').children) b.classList.toggle('on', b.dataset.tab === vdS.tab);
  vdSaveState();
  vdVideos = []; vdTotal = 0;
  try {
    if (vdS.tab === 'ch') { await vdLoadChannels(seq); if (!vdListPath(vdS)) return; }
    else if (vdS.tab !== 'lib') vdBar();
    const d = await vdGet(vdListPath(vdS, 0));
    if (seq !== vdSeq) return;
    // el filtro guardado era de una playlist que ya no está elegida: se quita, en vez de filtrar por algo que no se ve
    if (vdS.tab === 'lib' && vdS.pl && d.lists && !d.lists.some(l => l.id === vdS.pl)) { vdS.pl = ''; return vdLoad(); }
    vdHead = d; vdVideos = d.videos; vdTotal = d.total;
    vdBar(); vdRenderList();
  } catch (e) {
    if (seq === vdSeq) { vdMsg(e.message); if (vdS.tab !== 'ch') vdBar(); }
  }
}
async function vdMore() {
  const seq = vdSeq;
  try {
    const d = await vdGet(vdListPath(vdS, vdVideos.length));
    if (seq !== vdSeq) return;
    const have = new Set(vdVideos.map(v => v.id));
    vdVideos = vdVideos.concat(d.videos.filter(v => !have.has(v.id))); vdTotal = d.videos.length ? d.total : vdVideos.length;
    const y = $('list').scrollTop;
    vdRenderList(); $('list').scrollTop = y;
  } catch (e) { vdToast(e.message); }
}
function vdRenderList() {
  const box = $('list'), frag = document.createDocumentFragment();
  if (!vdVideos.length) {
    const empty = { lib: vdS.q || vdS.ch || vdS.pl || vdS.tags.length || vdS.seen !== '0' ? 'Nothing with these filters' : 'Your library is empty.\nGo to Channels and choose videos',
      new: 'Nothing new', cp: vdS.show === 'ok' ? 'No copies yet' : 'Nothing here', ch: 'No videos' }[vdS.tab];
    vdMsg(empty); box.firstChild.style.whiteSpace = 'pre-line';
    return;
  }
  for (const r of vdSections(vdVideos, vdS)) frag.appendChild(r.v ? vdRow(r.v) : vdEl('div', 'sec', r.sec));
  if (vdVideos.length < vdTotal) frag.appendChild(Object.assign(vdBtn(`More (${vdTotal - vdVideos.length})`, '', vdMore), { className: 'btn more' }));
  box.replaceChildren(frag);
}
function vdRow(v) {
  const row = vdEl('div', 'v' + (vdCur && vdCur.id === v.id ? ' cur' : '') + (v.state === 'gone' || (vdS.tab === 'ch' && v.lib) ? ' dim' : ''));
  row.dataset.id = v.id;
  const ck = vdEl('label', 'ck', null, { onclick: (e) => e.stopPropagation() });
  ck.appendChild(vdEl('input', '', null, { type: 'checkbox', checked: vdSel.has(v.id), title: 'Select', onchange: (e) => { if (e.target.checked) vdSel.set(v.id, v); else vdSel.delete(v.id); vdSelBar(); } }));
  const th = vdEl('div', 'th'), x = vdEl('div', 'x'), s = vdEl('div', 's');
  th.append(vdEl('img', '', null, { loading: 'lazy', alt: '', src: `https://i.ytimg.com/vi/${v.id}/mqdefault.jpg` }), vdEl('span', 'd', vdDur(v.dur)));
  if (vdPct(v)) { const p = vdEl('span', 'p'); p.style.width = vdPct(v) + '%'; th.appendChild(p); }
  vdMeta(v, vdS.tab).filter(([t]) => t).forEach(([t, c, tip], i) => { if (i) s.append(' · '); s.appendChild(vdEl(c ? 'i' : 'span', c, t, { title: tip })); });
  x.append(vdEl('div', 'n', v.title, { title: v.title }), s);
  const a = vdEl('div', 'a');
  if (vdS.tab === 'lib') a.appendChild(vdBtn('✓', v.seen_at ? `Seen ${vdDate(v.seen_at)}: mark as not seen` : 'Mark as seen', () => vdSetSeen([v], !v.seen_at), v.seen_at ? 'ok' : ''));
  if (vdS.tab === 'ch') a.appendChild(v.lib ? vdBtn('✓', 'In your library: remove it', () => vdRemove([v]), 'ok') : vdBtn('＋', 'Add to your library', () => vdAdd([v])));
  if (vdS.tab === 'new') a.append(vdBtn('＋', 'Add to your library', () => vdAdd([v])), vdBtn('✕', 'Not interested: it will not come back', () => vdDismiss([v])));
  if (vdS.tab === 'cp' && v.copy_info.status !== 'ok') a.appendChild(vdBtn('↻', 'Try to copy it again', () => vdRetry([v])));
  row.append(ck, th, x, a);
  row.onclick = () => vdOpen(v);
  return row;
}

// ── Barra de cada vista ──
function vdSelect(value, opts, title, fn) {
  const s = vdEl('select', 'fin', null, { title });
  for (const [v, t] of opts) s.appendChild(vdEl('option', '', t, { value: v }));
  s.value = value;
  s.onchange = () => fn(s.value);
  return s;
}
function vdSearch(key) {
  let t = null;
  const i = vdEl('input', 'fin', null, { type: 'search', placeholder: 'search…', title: 'Words of the title or the channel', value: vdS[key], id: 'q' });
  i.oninput = () => { clearTimeout(t); t = setTimeout(() => { vdS[key] = i.value; vdLoad(); }, 350); };
  return i;
}
function vdBar() {
  const b = $('bar'), was = document.activeElement && document.activeElement.id === 'q' ? document.activeElement.selectionStart : null, set = (k) => (v) => { vdS[k] = v; vdLoad(); };
  const old = $('q'), typing = was !== null ? old.value : null;
  b.replaceChildren();
  if (vdS.tab === 'lib') {
    const h = vdHead && vdHead.channels ? vdHead : { channels: [], lists: [] }, lists = h.lists.filter(l => !vdS.ch || l.ch === vdS.ch);
    b.append(vdSearch('q'), vdSelect(vdS.seen, [['0', 'to watch'], ['1', 'seen'], ['all', 'all']], 'Which videos', set('seen')));
    if (h.channels.length > 1 || vdS.ch) b.append(vdSelect(vdS.ch, [['', 'channel'], ...h.channels.map(c => [c.id, `${c.title} (${c.n})`])], 'Channel', (v) => { vdS.ch = v; vdS.pl = ''; vdLoad(); }));
    if (lists.length || vdS.pl) b.append(vdSelect(vdS.pl, [['', 'playlist'], ...lists.map(l => [l.id, `${l.title} (${l.n})`])], 'Playlist: in its own order', set('pl')));
    const used = vdTags.filter(t => t.n || vdS.tags.includes(t.id));
    for (const t of used) b.append(vdEl('button', 'chip' + (vdS.tags.includes(t.id) ? ' on' : ''), t.name, { title: `${t.n} videos. With several tags, the videos that have them all`,
      onclick: () => { vdS.tags = vdS.tags.includes(t.id) ? vdS.tags.filter(x => x !== t.id) : [...vdS.tags, t.id]; vdLoad(); } }));
  } else if (vdS.tab === 'cp') {
    const s = vdHead && vdHead.sum;
    if (s) {
      const h = vdEl('div', 'h'); h.append(vdEl('span', 't', `${vdSize(s.size)} · ${s.n} videos` + (s.n_pending ? ` · ${s.n_pending} waiting` : ''), { title: 'Copies on your PC. The waiting ones are downloaded by videos_copiar.bat' })); b.append(h);
      b.append(vdSelect(vdS.show, [['ok', 'all'], ['extra', `spare (${s.n_extra})`], ['errors', `not copied (${s.n_errors})`]], 'Spare: copies of videos that are no longer in your library or do not need one', set('show')),
        vdSelect(vdS.sort, [['mbmin', 'MB/min'], ['size', 'size'], ['date', 'date']], 'Order', set('sort')));
      if (vdS.show === 'ok') b.append(vdSelect(vdS.codec, [['', 'codec'], ...s.codecs.map(c => [c.vcodec || '', `${c.vcodec} (${c.n}, ${vdSize(c.size)})`])], 'H.264 with many MB/min are the ones worth converting', set('codec')));
    }
  } else if (vdS.tab === 'new') {
    if (vdTotal) b.append(vdBtn('✕ all', 'Dismiss everything new', async () => { const all = await vdAll(); if (all) vdDismiss(all); }));
  } else vdChannelBar(b);
  const q = $('q');
  if (q && was !== null) { q.value = typing; q.focus(); q.setSelectionRange(was, was); }
}

// ── Canales ──
async function vdLoadChannels(seq) {
  const d = await vdGet('/videos/channels');
  if (seq !== vdSeq) return;
  vdChans = d.channels;
  vdWatchReader(d.reader);
  if (vdS.cv && !vdChans.some(c => c.id === vdS.cv.c)) vdS.cv = null;
  if (vdS.cv && (!vdCat || vdCat.id !== vdS.cv.c || !vdListPath(vdS))) {
    const c = await vdGet('/videos/catalog?channel=' + vdS.cv.c);
    if (seq !== vdSeq) return;
    vdCat = Object.assign(c, { id: vdS.cv.c });
  }
  vdBar();
  if (vdS.cv && !vdListPath(vdS)) return vdRenderCatalog();
  if (vdS.cv) return;
  const box = $('list');
  if (!vdChans.length) return vdMsg(d.key ? 'Paste the address of a YouTube channel above' : 'The YouTube key is not on the server');
  box.replaceChildren(...vdChans.map(c => {
    const r = vdEl('div', 'c', null, { onclick: () => vdGo({ c: c.id }) }), x = vdEl('div', 'x'), s = vdEl('div', 's');
    s.append(vdEl('b', '', String(c.n_lib)), ` of ${c.n}` + (c.n_members ? ` · ${c.n_members} members` : '') + (c.n_live ? ` · ${c.n_live} live` : ''));
    if (!c.loaded && !c.error) s.replaceChildren('reading…');
    if (c.error) s.append(vdEl('div', 'r', c.error));
    x.append(vdEl('div', 'n', c.title), s);
    r.append(vdEl('img', '', null, { src: c.thumb, alt: '', referrerPolicy: 'no-referrer' }), x);
    if (c.n_news) r.append(vdEl('span', 'chip on', `${c.n_news} new`));
    return r;
  }));
}
function vdGo(cv) { vdS.cv = cv; vdS.cq = ''; vdLoad(); $('list').scrollTop = 0; }
function vdChannelBar(b) {
  const cv = vdS.cv, c = cv && vdChans.find(x => x.id === cv.c);
  if (!c) {
    const i = vdEl('input', 'fin', null, { placeholder: 'YouTube address…', title: 'Address of a channel (to follow it), a video or a playlist', id: 'add-url' });
    const go = async () => {
      if (!i.value.trim()) return;
      const r = await vdPost('/videos/add', { url: i.value.trim() });
      if (r && r.failed === 409 && r.channel) return vdToast(r.error, 'Follow', async () => { if (vdOk(await vdPost('/videos/add', { url: r.channel }))) vdLoad(); });
      if (!vdOk(r)) return;
      vdToast(r.already ? `${r.title}: you already had it` : r.kind === 'channel' ? `${r.title}: reading its videos…` : r.kind === 'playlist' ? `${r.title}: ${r.added} videos added` : `${r.title}: added`);
      vdLoad();
    };
    i.onkeydown = (e) => { if (e.key === 'Enter') go(); };
    b.append(i, vdBtn('＋', 'Follow the channel, or add the video or playlist', go));
    return;
  }
  const h = vdEl('div', 'h'), p = cv.p && vdCat && vdCat.playlists.find(x => x.id === cv.p);
  h.append(vdBtn('◀', 'Back', () => vdGo(vdListPath(vdS) ? { c: c.id } : null)), vdEl('span', 't', p ? p.title : cv.set === 'none' ? 'In no playlist' : cv.set === 'all' ? 'All videos' : c.title, { title: c.title }));
  if (p) h.append(vdPlBtn(p));
  b.append(h);
  if (vdListPath(vdS)) { b.append(vdSearch('cq')); return; }
  const l = vdEl('label', 'flab', null, { title: 'Show this channel’s shorts in its videos and in New' });
  l.append(vdEl('input', '', null, { type: 'checkbox', checked: !!c.shorts, onchange: async (e) => { if (!vdOk(await vdPost('/videos/channel', { id: c.id, shorts: e.target.checked }))) e.target.checked = !e.target.checked; vdRefreshNews(); vdLoad(); } }), `shorts (${c.n_short})`);
  b.append(l, vdEl('span', 'grow'), vdBtn('↻', `Read the channel now. Last time: ${c.ok_at ? c.ok_at.slice(0, 16).replace('T', ' ') + ' UTC' : 'never'}. It is done by itself every day`, async () => {
    if (vdOk(await vdPost('/videos/channel', { id: c.id, refresh: true }))) { vdToast('Reading the channel…'); vdWatchReader({ running: true }); }
  }), vdBtn('✕', 'Stop following. Your library does not change', () => {
    if (!confirm(`Stop following ${c.title}?\nThe videos in your library stay.`)) return;
    vdPost('/videos/channel', { id: c.id, follow: false }).then(r => { if (vdOk(r)) { vdRefreshNews(); vdGo(null); } });
  }));
}
function vdPlBtn(p) {
  if (p.gone) return vdEl('span');
  return vdBtn(p.chosen ? '✓' : '＋', p.chosen ? 'Whole playlist chosen: what the channel adds to it comes in by itself. Press to stop that; nothing is removed' : 'Add the whole playlist, and what the channel adds to it from now on', async () => {
    const r = await vdPost('/videos/select', { playlist: p.id, chosen: !p.chosen });
    if (!vdOk(r)) return;
    vdToast(p.chosen ? 'New videos of the playlist will no longer come in by themselves' : `${r.added} videos added` + (p.n_other ? ` · ${p.n_other} from other channels not added` : ''));
    vdSetNews(r.news); vdCat = null; vdLoad();
  }, p.chosen ? 'ok' : '');
}
function vdRenderCatalog() {
  const c = vdS.cv.c, row = (name, sub, fn, extra, cls) => { const r = vdEl('div', 'c' + (cls || ''), null, { onclick: fn }), x = vdEl('div', 'x'), s = vdEl('div', 's'); s.append(...sub); x.append(vdEl('div', 'n', name, { title: name }), s); r.append(x); if (extra) r.append(extra); return r; };
  $('list').replaceChildren(row('All videos', [String(vdCat.n_all)], () => vdGo({ c, set: 'all' })), row('In no playlist', [String(vdCat.n_none)], () => vdGo({ c, set: 'none' })), vdEl('div', 'sec', 'Playlists'),
    ...vdCat.playlists.map(p => {
      const sub = [vdEl('b', '', String(p.n_lib)), ` of ${p.n} · ${vdDur(p.dur).replace(/:\d\d$/, '')}${p.dur >= 3600 ? ' h' : ' min'}`];
      if (p.n_members) sub.push(` · ${p.n_members} members`);
      if (p.n_other) sub.push(' · ', vdEl('span', 'r', `${p.n_other} from other channels`, { title: 'They are not added with the playlist; open it to add them one by one' }));
      if (p.lost) sub.push(vdEl('span', '', ` · ${p.lost} private`, { title: 'Private or deleted videos of the playlist' }));
      if (p.gone) sub.push(' · no longer on YouTube');
      return row(p.title, sub, () => vdGo({ c, p: p.id }), vdPlBtn(p), p.gone ? ' gone' : '');
    }));
}
// mientras el servidor lee canales: qué está haciendo; al acabar, se recarga
function vdWatchReader(r) {
  if (!r || !r.running || vdPoll) return;
  vdPoll = setInterval(async () => {
    let d;
    try { d = await vdGet('/videos/status'); } catch (e) { return; }
    vdSetNews(d.news);
    if (d.reader.running) { if (d.reader.channel) vdToast(`${d.reader.channel}: ${({ 'vídeos': 'videos', datos: 'details' })[d.reader.step] || d.reader.step}…` + (d.reader.queued ? ` (${d.reader.queued} more)` : '')); return; }
    clearInterval(vdPoll); vdPoll = null;
    $('toast').style.display = 'none';
    vdCat = null;
    if (vdS.tab !== 'lib' && !vdSel.size) vdLoad();
  }, 1500);
}
async function vdRefreshNews() { try { vdSetNews((await vdGet('/videos/status')).news); } catch (e) { /* sin conexión: se queda como estaba */ } }

// ── Selección múltiple ──
function vdSelClear() { vdSel.clear(); vdSelBar(); for (const c of $('list').querySelectorAll('.ck input')) c.checked = false; }
async function vdAll() {              // todos los de la lista, también los que aún no se han cargado
  const out = new Map(vdVideos.map(v => [v.id, v])), seq = vdSeq;
  try {
    for (let o = 0; o < vdTotal; o += 200) for (const v of (await vdGet(vdListPath(vdS, o, 200))).videos) out.set(v.id, v);
  } catch (e) { vdToast(e.message); return null; }
  return seq === vdSeq ? [...out.values()] : null;
}
function vdSelBar() {
  const b = $('selbar'), n = vdSel.size, vs = () => [...vdSel.values()];
  b.style.display = n ? 'flex' : 'none';
  $('list').classList.toggle('sel', n > 0);
  if (!n) return;
  b.replaceChildren(vdEl('span', 't', `${n} selected`), vdBtn(`all (${vdTotal})`, 'Select the whole list', async () => { const all = await vdAll(); if (!all) return; for (const v of all) vdSel.set(v.id, v); for (const c of $('list').querySelectorAll('.ck input')) c.checked = true; vdSelBar(); }));
  if (vdS.tab === 'ch' || vdS.tab === 'new') b.append(vdBtn('＋', 'Add to your library', () => vdAdd(vs())));
  if (vdS.tab === 'new') b.append(vdBtn('✕', 'Not interested', () => vdDismiss(vs())));
  if (vdS.tab === 'lib') b.append(vdBtn('✓', 'Mark as seen', () => vdSetSeen(vs(), true)), vdBtn('#', 'Tags', () => vdTagDialog(vs())));
  if (vdS.tab === 'lib' || vdS.tab === 'ch') b.append(vdBtn('🗑', 'Remove from your library. The copy on your PC is not deleted', () => vdRemove(vs())));
  if (vdS.tab === 'cp') b.append(vdBtn('↻', 'Try to copy them again', () => vdRetry(vs().filter(v => v.copy_info.status !== 'ok'))));
  b.append(vdBtn('⨯', 'Clear the selection', vdSelClear));
}

// ── Cambios ──
const vdIds = (vs) => vs.map(v => v.id);
// tras un cambio: las filas que ya no van en esta lista se quitan sin recargar (no se pierde el sitio)
function vdApply(vs, change, leaves) {
  const ids = new Set(vdIds(vs));
  for (const v of vdVideos) if (ids.has(v.id)) Object.assign(v, change);
  if (vdCur && ids.has(vdCur.id)) { Object.assign(vdCur, change); vdRenderInfo(); }
  if (leaves) { const n = vdVideos.length; vdVideos = vdVideos.filter(v => !ids.has(v.id)); vdTotal = Math.max(0, vdTotal - (n - vdVideos.length)); }
  const y = $('list').scrollTop;
  vdSelClear();
  if (!vdListPath(vdS)) return;
  if (leaves && !vdVideos.length && vdTotal) vdLoad(); else { vdRenderList(); $('list').scrollTop = y; }
}
async function vdAdd(vs) {
  const r = await vdPost('/videos/select', { add: vdIds(vs) });
  if (!vdOk(r)) return;
  vdSetNews(r.news); vdCat = null;
  vdApply(vs, { lib: 1, news: 0, seen_at: null, copy: null }, vdS.tab === 'new');
  if (vdCur && vs.some(v => v.id === vdCur.id)) vdRefreshCur();
  if (vs.length > 1) vdToast(`${r.added} videos added`);
}
async function vdRemove(vs) {
  vs = vs.filter(v => v.lib);
  if (!vs.length || (vs.length > 1 && !confirm(`Remove ${vs.length} videos from your library?`))) return;
  const r = await vdPost('/videos/select', { remove: vdIds(vs) });
  if (!vdOk(r)) return;
  vdCat = null;
  vdApply(vs, { lib: 0 }, vdS.tab === 'lib');
  vdToast(vs.length > 1 ? `${r.removed} removed` : 'Removed', 'Undo', async () => { if (vdOk(await vdPost('/videos/select', { add: vdIds(vs) }))) { vdCat = null; vdLoad(); if (vdCur && vs.some(v => v.id === vdCur.id)) vdRefreshCur(); } });
}
async function vdDismiss(vs) {
  const r = await vdPost('/videos/select', { dismiss: vdIds(vs) });
  if (!vdOk(r)) return;
  vdSetNews(r.news); vdApply(vs, { news: 2 }, vdS.tab === 'new');
  vdToast(vs.length > 1 ? `${vs.length} dismissed` : 'Dismissed', 'Undo', async () => { const u = await vdPost('/videos/select', { undismiss: vdIds(vs) }); if (vdOk(u)) { vdSetNews(u.news); vdLoad(); } });
}
async function vdSetSeen(vs, seen) {
  let last = null;
  for (const v of vs) {
    last = await vdPost('/videos/state', { id: v.id, seen });
    if (!vdOk(last)) return;
  }
  if (vdCur && vs.some(v => v.id === vdCur.id)) vdSaved = null;
  vdApply(vs, { seen_at: last.seen_at, pos: 0, half: false }, vdS.tab === 'lib' && vdS.seen !== 'all' && (vdS.seen === '1') !== seen);
}
async function vdRetry(vs) {
  let n = 0;
  for (const v of vs) if (vdOk(await vdPost('/videos/copy', { id: v.id, status: 'retry' }))) n++;
  if (n) { vdToast('It will be tried again the next time the PC copies'); vdLoad(); }
}

// ── Etiquetas ──
async function vdLoadTags() { try { vdTags = (await vdGet('/videos/tags')).tags; } catch (e) { /* sin conexión y sin copia */ } }
async function vdTagSet(vs, tag, on) {
  const r = await vdPost('/videos/tags', { set: { ids: vdIds(vs), tag, on } });
  if (!vdOk(r)) return false;
  vdTags = r.tags;
  const ids = new Set(vdIds(vs));
  for (const v of new Set([...vdVideos, ...vs, ...(vdCur ? [vdCur] : [])])) if (ids.has(v.id)) v.tags = on ? [...new Set([...v.tags, tag])] : v.tags.filter(t => t !== tag);
  vdBar();
  return true;
}
function vdTagChips(vs, after) {
  const box = document.createDocumentFragment();
  for (const grp of ['topic', 'level']) {
    const d = vdEl('div', 'tg');
    for (const t of vdTags.filter(t => t.grp === grp)) {
      const on = vs.every(v => v.tags.includes(t.id));
      d.appendChild(vdEl('button', 'chip' + (on ? ' on' : ''), t.name, { type: 'button', onclick: async () => { if (await vdTagSet(vs, t.id, !on)) after(); } }));
    }
    if (grp === 'level') d.appendChild(vdEl('button', 'chip', '…', { type: 'button', title: 'Edit the tags', onclick: vdTagEdit }));
    box.appendChild(d);
  }
  return box;
}
function vdTagDialog(vs) {
  const d = $('dlg'), paint = () => { d.replaceChildren(vdEl('h2', '', `Tags for ${vs.length} videos`), vdTagChips(vs, paint), vdDlgClose(() => vdSelClear())); };
  paint();
  if (!d.open) d.showModal();
}
function vdDlgClose(fn) { const r = vdEl('div', 'tg'); r.append(vdEl('span', 'grow'), vdBtn('Close', '', () => { $('dlg').close(); if (fn) fn(); })); return r; }
function vdTagEdit() {
  const d = $('dlg');
  const act = async (body) => { const r = await vdPost('/videos/tags', body); if (vdOk(r)) { vdTags = r.tags; vdS.tags = vdS.tags.filter(i => vdTags.some(t => t.id === i)); } paint(); vdBar(); if (vdCur) vdRenderInfo(); };
  const paint = () => {
    d.replaceChildren();
    for (const [grp, title] of [['topic', 'Topic'], ['level', 'Level']]) {
      d.appendChild(vdEl('h2', '', title));
      for (const t of vdTags.filter(t => t.grp === grp)) {
        const r = vdEl('div', 'tr'), i = vdEl('input', 'fin', null, { value: t.name, maxLength: 40, title: 'Change the name' });
        i.onchange = () => { if (i.value.trim() && i.value.trim() !== t.name) act({ rename: { id: t.id, name: i.value } }); else i.value = t.name; };
        r.append(i, vdBtn('✕', `Delete (${t.n} videos have it)`, () => { if (!t.n || confirm(`Delete "${t.name}"? ${t.n} videos have it.`)) act({ delete: t.id }); }));
        d.appendChild(r);
      }
      const r = vdEl('div', 'tr'), i = vdEl('input', 'fin', null, { placeholder: 'new…', maxLength: 40 }), add = () => { if (i.value.trim()) act({ create: { grp, name: i.value } }); };
      i.onkeydown = (e) => { if (e.key === 'Enter') add(); };
      r.append(i, vdBtn('＋', 'Create', add)); d.appendChild(r);
    }
    d.appendChild(vdDlgClose());
  };
  paint();
  if (!d.open) d.showModal();
}

// ── Vídeo ──
async function vdOpen(v) {
  if (vdCur && vdCur.id === v.id) return vdShow(true);
  vdFlush(true);
  vdCur = v; vdCurPos = vdWant = 0; vdSaved = null;
  for (const r of $('list').querySelectorAll('.v')) r.classList.toggle('cur', r.dataset.id === v.id);
  vdShow(true);
  vdRenderInfo();
  try { Object.assign(v, await vdGet('/videos/video?id=' + v.id)); } catch (e) { /* sin conexión: con lo de la lista */ }
  if (vdCur !== v) return;
  vdRenderInfo();
  vdPlay(v);
}
async function vdRefreshCur() {
  const v = vdCur;
  try { Object.assign(v, await vdGet('/videos/video?id=' + v.id)); } catch (e) { return; }
  if (vdCur === v) vdRenderInfo();
}
// en el móvil, el vídeo es otra pantalla: «atrás» del teléfono vuelve a la lista
function vdShow(open) {
  const app = $('app');
  $('empty').style.display = 'none'; $('view').style.display = 'block';
  if (open && !app.classList.contains('open')) { app.classList.add('open'); history.pushState({ vd: 1 }, ''); }
}
function vdHide() {
  if (vdPlayer && vdReady && vdPlayer.pauseVideo) vdPlayer.pauseVideo();
  vdFlush(false);
  $('app').classList.remove('open');
}
function vdRenderInfo() {
  const v = vdCur, box = $('info'), a = vdEl('div', null, null, { id: 'acts' });
  if (!v) return;
  a.append(vdBtn('↗ YouTube', 'Open it on YouTube, at the same second', () => { const p = vdPos(); if (vdPlayer && vdReady && vdPlayer.pauseVideo) vdPlayer.pauseVideo(); window.open(vdYtUrl(v.id, p), '_blank', 'noopener'); }));
  if (v.lib) {
    a.append(vdBtn('✓ Seen', v.seen_at ? `Seen ${vdDate(v.seen_at)}: press to mark it as not seen` : 'Mark as seen. It is also marked by itself near the end', () => vdSetSeen([v], !v.seen_at), v.seen_at ? 'ok' : ''));
    if (!v.members && (v.cp === 'ok' || v.copy != null)) {      // copy null: recién añadido, aún no se sabe
      const [text, title, cls] = vdCopyState(v);
      a.append(vdBtn(text, title, async () => {
        if (v.cp === 'ok') return vdToast(v.cp_file);
        const r = await vdPost('/videos/state', { id: v.id, copy: !v.copy });
        if (!vdOk(r)) return;
        vdApply([v], { copy: r.copy });
        vdToast(r.copy ? 'Your PC will copy this video' : 'This video will not be copied to your PC');
      }, cls));
    }
    a.append(vdBtn('🗑', 'Remove from your library. The copy on your PC is not deleted', () => vdRemove([v])));
  }
  const next = vdVideos.some(x => x.id === v.id) || v.ord !== undefined ? vdNext(vdVideos, v) : null;
  if (next) a.append(vdEl('span', 'grow'), vdBtn('Next ▶', next.title, () => vdOpen(next)));
  box.replaceChildren(vdEl('h1', '', v.title), vdEl('div', 'm', [v.channel, vdDate(v.pub), vdDur(v.dur), v.kind === 'live' && 'live', v.members && 'members only', v.state === 'gone' && 'no longer on YouTube'].filter(Boolean).join(' · ')), a);
  if (!v.lib) {      // fuera de la biblioteca no se guarda nada: que se vea antes de llevar media hora
    const w = vdEl('div', 'warn');
    w.append(vdEl('span', '', 'Not in your library: where you stop will not be saved'), vdBtn('＋ Add to library', 'From then on it remembers where you were', () => vdAdd([v])));
    box.insertBefore(w, a);
  }
  if (v.lib) box.appendChild(vdTagChips([v], vdRenderInfo));
}
function vdPos() { if (vdWant) return vdWant; try { return vdPlayer && vdReady && vdPlayer.getCurrentTime ? vdPlayer.getCurrentTime() || 0 : vdCurPos; } catch (e) { return vdCurPos; } }
// Al reabrir un vídeo a medias, el reproductor puede dar un rato el segundo de un anuncio, o empezar desde el principio sin hacer caso.
// Si se guarda entonces, se pierde por dónde se iba (pasó el 22-dic: «segundo 3» sobre 10 minutos vistos). vdWant es el segundo al que
// tiene que llegar: hasta que llega no se guarda nada; si no es un anuncio, se le vuelve a pedir. Al llegar vale 0.
function vdIsAd(v) { try { const d = vdPlayer.getDuration ? vdPlayer.getDuration() : 0; return !!(v.dur && d > 0 && d < v.dur / 2); } catch (e) { return false; } }
function vdSettle() {
  const v = vdCur;
  if (!vdWant || !v || !vdReady || vdPlayer.vdId !== v.id) return clearInterval(vdSettleT);
  if (vdIsAd(v)) return;
  let t = 0;
  try { t = vdPlayer.getCurrentTime() || 0; } catch (e) { return; }
  if (t >= vdWant - 5) { vdWant = 0; return clearInterval(vdSettleT); }
  if (++vdTries % 3 === 0 && vdPlayer.seekTo) vdPlayer.seekTo(vdWant, true);
}
// guarda la posición si ha cambiado. leaving: la página se cierra o se cambia de vídeo
function vdFlush(leaving) {
  const v = vdCur;
  if (!v || !v.lib || !vdReady || vdPlayer.vdId !== v.id) return;
  vdSettle();
  if (vdWant || vdIsAd(v)) return;
  const pos = Math.floor(vdPos());
  if (pos < 1 || pos === vdSaved) return;
  vdSaved = pos;
  syncFetch('/videos/state', { method: 'POST', keepalive: !!leaving, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: v.id, pos, at: vdNow() }) })
    .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(r => {
      const seen = !v.seen_at && r.seen_at, was = v.half;
      Object.assign(v, { pos: r.pos, seen_at: r.seen_at, half: !r.seen_at && r.pos >= 15 });
      const x = vdVideos.find(y => y.id === v.id);
      if (x && x !== v) Object.assign(x, { pos: v.pos, seen_at: v.seen_at, half: v.half });
      if (seen && vdCur === v) vdRenderInfo();
      if (v.half && !was) vdToContinue(v.id);
    }).catch(() => { if (vdCur === v) vdSaved = null; });   // no ha llegado: se reintenta en la siguiente
}
// recién empezado: sube a «Continue» sin esperar a recargar la lista
function vdToContinue(id) {
  const i = vdS.tab === 'lib' && vdS.seen !== '1' ? vdVideos.findIndex(x => x.id === id) : -1;
  if (i < 0) return;
  vdVideos.unshift(...vdVideos.splice(i, 1));
  const y = $('list').scrollTop;
  vdRenderList(); $('list').scrollTop = y;
}
function vdShowNope(v, code) {
  const n = $('nope');
  n.replaceChildren(vdEl('div', '', vdNope(v, code)));
  n.firstChild.style.whiteSpace = 'pre-line';
  if (v.state !== 'gone' && code !== 100) n.appendChild(vdEl('a', 'btn', '↗ YouTube', { href: vdYtUrl(v.id, vdStart(v)), target: '_blank', rel: 'noopener' }));
  n.style.display = 'flex';
}
let vdApi = null;
function vdLoadApi() {
  return vdApi || (vdApi = new Promise((ok, no) => {
    window.onYouTubeIframeAPIReady = () => ok(window.YT);
    document.head.appendChild(vdEl('script', '', null, { src: 'https://www.youtube.com/iframe_api', onerror: () => { vdApi = null; no(new Error('api')); } }));
  }));
}
async function vdPlay(v) {
  $('nope').style.display = 'none';
  if (v.state === 'gone' || !v.embed) {
    if (vdReady && vdPlayer.stopVideo) vdPlayer.stopVideo();
    return vdShowNope(v, 0);
  }
  const start = vdStart(v);
  vdCurPos = vdWant = start; vdTries = 0; clearInterval(vdSettleT);
  let YT;
  try { YT = await vdLoadApi(); } catch (e) { return vdShowNope(v, -1); }
  if (vdCur !== v) return;
  if (vdPlayer) {
    vdPlayer.vdId = v.id;
    if (vdReady) vdPlayer.loadVideoById({ videoId: v.id, startSeconds: start });
    return;                                    // si aún se está creando, onReady carga el vigente
  }
  vdPlayer = new YT.Player('yt', {
    videoId: v.id, playerVars: { autoplay: 1, start, rel: 0, playsinline: 1, origin: location.origin },
    events: {
      onReady: () => {
        vdReady = true;
        const c = vdCur;
        if (c && c.id !== v.id && c.embed && c.state !== 'gone') { vdPlayer.vdId = c.id; vdPlayer.loadVideoById({ videoId: c.id, startSeconds: vdStart(c) }); }
      },
      onStateChange: (e) => {
        clearInterval(vdTimer); clearInterval(vdSettleT);
        if (e.data === 1 && vdWant) vdSettleT = setInterval(vdSettle, 500);
        if (e.data === 1) vdTimer = setInterval(() => vdFlush(false), VD_SAVE_MS);     // en marcha
        else if (e.data === 2 || e.data === 0) vdFlush(false);                         // en pausa o terminado
      },
      onError: (e) => { if (vdCur && vdPlayer.vdId === vdCur.id) vdShowNope(vdCur, e.data); },
    },
  });
  vdPlayer.vdId = v.id;
}

function vdInit() {
  try { vdS = vdSanitizeState(JSON.parse(lsGet(VD_STATE_KEY) || 'null')); } catch (e) { vdS = vdEmptyState(); }
  for (const b of $('tabs').children) b.onclick = () => { if (vdS.tab === b.dataset.tab && vdS.tab === 'ch') vdS.cv = null; vdS.tab = b.dataset.tab; vdHead = null; vdLoad(); $('list').scrollTop = 0; };
  $('to-app').onclick = () => { vdFlush(true); window.location.href = 'tsumevault.html'; };
  $('back').onclick = () => history.back();
  window.addEventListener('popstate', () => { if ($('app').classList.contains('open')) vdHide(); });
  if (history.state && history.state.vd) history.replaceState(null, '');       // se recargó con un vídeo abierto: se empieza por la lista
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') vdFlush(true); });
  window.addEventListener('pagehide', () => vdFlush(true));
  vdLoadTags().then(() => { if (vdS.tab === 'lib' && vdHead) vdBar(); });
  vdRefreshNews();
  vdLoad();
  if ('serviceWorker' in navigator) navigator.serviceWorker.getRegistration('/tsumevault/').then(reg => { if (!reg) navigator.serviceWorker.register('/tsumevault/sw.js'); }).catch(() => { });
}
// los tests cargan el fichero con globalThis.VD_NO_INIT = true para probar solo las funciones puras
if (!globalThis.VD_NO_INIT) {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', vdInit); else vdInit();
}
