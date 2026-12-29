// TsumeVault — biblioteca de libros (entrega 2, docs/WORKPLAN_BIBLIOTECA.md). Lo usa books.html, después de board_core.js
// (servidor y token) y page_ui.js (botones, avisos, peticiones). Datos: /books/* del servidor (server/books_api.py), que
// lee la biblioteca de Calibre. El lector es PDF.js (js/pdfjs): pide el PDF por trozos, solo las páginas que se ven.

// ══ Funciones puras (tests/test_books_page.js) ══
const BK_STATE_KEY = 'books_state_v1', BK_PEND_KEY = 'books_pending_v1', BK_CACHE = 'tsumevault-books-data', BK_SAVE_MS = 600, BK_COVER_W = 320;
const BK_MAX_PX = 12e6, BK_KEEP_PX = 40e6;        // píxeles de una página pintada, y de todas las que se guardan

function bkEmptyState() { return { sort: 'level', read: 'all', level: '', tag: '', series: '', lang: '', q: '', two: 0, width: false }; }
function bkSanitizeState(o) {
  const s = bkEmptyState();
  if (!o || typeof o !== 'object') return s;
  if (['level', 'title', 'author', 'rating', 'added'].includes(o.sort)) s.sort = o.sort;
  if (['all', '0', '1'].includes(o.read)) s.read = o.read;
  for (const k of ['level', 'tag', 'series', 'lang']) if (typeof o[k] === 'string' && o[k].length < 200) s[k] = o[k];
  if ([0, 1, 2].includes(o.two)) s.two = o.two;
  s.width = o.width === true;
  return s;                                       // el texto de búsqueda no se recuerda
}
const bkLevel = (l) => (l || '').replace(/^\d+\s*-\s*/, '').replace(/\s*Books?$/i, '') || 'No level';
const bkNorm = (t) => (t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const bkHalf = (b) => !b.read && b.page > 1;      // a medias
const bkPct = (b) => b.page && b.pages ? Math.round(b.page / b.pages * 100) : 0;
const bkStars = (r) => r ? '★'.repeat(Math.floor(r)) + (r % 1 ? '½' : '') : '';
const BK_LANG = { eng: 'English', spa: 'Spanish', fra: 'French', deu: 'German', jpn: 'Japanese', kor: 'Korean', zho: 'Chinese' };
function bkMatch(b, s) {
  if (s.read !== 'all' && b.read !== (s.read === '1')) return false;
  if (s.level && b.level !== s.level || s.series && b.series !== s.series || s.lang && b.lang !== s.lang || s.tag && !b.tags.includes(s.tag)) return false;
  const t = bkNorm([b.title, ...b.authors, b.series, ...b.tags].join(' '));
  return bkNorm(s.q).split(/\s+/).every(w => t.includes(w));
}
function bkCompare(sort) {
  const title = (a, b) => a.sort.localeCompare(b.sort, 'en', { numeric: true, sensitivity: 'base' });
  const f = { title: () => 0, author: (a, b) => a.asort.localeCompare(b.asort), rating: (a, b) => b.rating - a.rating, added: (a, b) => b.added.localeCompare(a.added),
    level: (a, b) => (!a.level - !b.level) || (a.level || '').localeCompare(b.level || '') || b.rating - a.rating }[sort];
  // una serie filtrada, siempre en su orden
  return (a, b) => f(a, b) || title(a, b);
}
// lista con separadores: a medias arriba (del último leído al más antiguo) y debajo el resto, por niveles si ese es el orden
function bkSections(books, s) {
  const all = books.filter(b => bkMatch(b, s)), half = all.filter(bkHalf).sort((a, b) => (b.page_at || '').localeCompare(a.page_at || ''));
  const cmp = s.series ? (a, b) => (a.si || 0) - (b.si || 0) : bkCompare(s.sort), rest = all.filter(b => !bkHalf(b)).sort(cmp), out = [];
  if (half.length) out.push({ sec: 'Continue' }, ...half.map(b => ({ b })));
  let last = half.length ? undefined : null;
  for (const b of rest) {
    const h = s.sort === 'level' && !s.series ? bkLevel(b.level) : null;
    if (h !== last) { if (h || half.length) out.push({ sec: h || 'The rest' }); last = h; }
    out.push({ b });
  }
  return out;
}
// valores que hay de un campo, con cuántos libros
function bkCount(books, get) {
  const n = new Map();
  for (const b of books) for (const v of [].concat(get(b) || [])) n.set(v, (n.get(v) || 0) + 1);
  return [...n].sort((a, b) => a[0].localeCompare(b[0], 'en', { numeric: true }));
}
// páginas que se ven a la vez. two: 0 de una en una; 1 la portada sola y luego 2-3, 4-5…; 2 1-2, 3-4…
function bkSpread(p, n, two) {
  const left = !two || (two === 1 && p === 1) ? p : two === 1 ? p - p % 2 : p - (p + 1) % 2;
  return two && !(two === 1 && left === 1) && left < n ? [left, left + 1] : [left];
}
function bkTurn(p, n, two, dir) {
  const s = bkSpread(p, n, two);
  return dir > 0 ? Math.min(n, s[s.length - 1] + 1) : s[0] > 1 ? bkSpread(s[0] - 1, n, two)[0] : 1;
}
// escala para que quepan (width: al ancho, y se baja; si no, la página entera)
function bkFit(sizes, W, H, width) {
  const w = sizes.reduce((t, s) => t + s.w, 0), h = Math.max(...sizes.map(s => s.h));
  return width ? W / w : Math.min(W / w, H / h);
}
// móvil tumbado: la página entera sería ilegible, siempre al ancho
const bkWide = (W, H, width) => width || (H < 500 && W > H);
function bkRatio(w, h, dpr) { return Math.min(dpr, Math.sqrt(BK_MAX_PX / Math.max(1, w * h))); }
// lo que se dice al abrir: el PDF de Calibre ya no es el que se estaba leyendo
const bkChanged = (b) => !!(b.page && b.page_v && b.page_v !== b.v);

// ══ Lista ══
let bkS = bkEmptyState(), bkBooks = [], bkCur = null;
const bkGet = (path) => puGet(path, BK_CACHE, path.startsWith('/books/list') ? 'The server does not have the books yet: deploy it' : '');
function bkSaveState() { lsSet(BK_STATE_KEY, JSON.stringify(bkS)); }

async function bkLoad() {
  await bkSend();                                 // lo que quedó sin enviar la última vez: si no, la lista vendría atrasada
  try {
    const d = await bkGet('/books/list');
    bkBooks = d.books;
    if (d.error) puToast('The last library uploaded from Calibre cannot be read: showing the previous one');
    // un filtro guardado que ya no existe en Calibre se quita, en vez de filtrar por algo que no se ve
    for (const [k, get] of [['level', b => b.level], ['tag', b => b.tags], ['series', b => b.series], ['lang', b => b.lang]])
      if (bkS[k] && !bkBooks.some(b => [].concat(get(b) || []).includes(bkS[k]))) bkS[k] = '';
    bkBar(); bkRender();
  } catch (e) { $('list').replaceChildren(puEl('div', 'msg', e.message)); }
}
function bkBar() {
  const set = (k) => (v) => { bkS[k] = v; bkSaveState(); bkRender(); }, opt = (label, get, name = (v) => v) => [['', label], ...bkCount(bkBooks, get).map(([v, n]) => [v, `${name(v)} (${n})`])];
  const q = puEl('input', 'fin', null, { type: 'search', id: 'q', placeholder: 'search…', title: 'Words of the title, author, series or tags', value: bkS.q });
  q.oninput = () => { bkS.q = q.value; bkRender(); };
  const l = [q, puSelect(bkS.read, [['all', 'all'], ['0', 'to read'], ['1', 'read']], 'Which books', set('read')),
    puSelect(bkS.level, opt('level', b => b.level, bkLevel), 'Level', set('level')), puSelect(bkS.tag, opt('tag', b => b.tags), 'Tag', set('tag')),
    puSelect(bkS.series, opt('series', b => b.series), 'Series: in its own order', set('series'))];
  const langs = opt('language', b => b.lang, v => BK_LANG[v] || v);
  if (langs.length > 2 || bkS.lang) l.push(puSelect(bkS.lang, langs, 'Language', set('lang')));
  l.push(puSelect(bkS.sort, [['level', '↓ level'], ['title', '↓ title'], ['author', '↓ author'], ['rating', '↓ rating'], ['added', '↓ added']], 'Order', set('sort')), puEl('span', 'n', '', { id: 'count' }));
  $('bar').replaceChildren(...l);
}
function bkRender() {
  const rows = bkSections(bkBooks, bkS), box = $('list'), y = box.scrollTop, n = rows.filter(r => r.b).length;
  $('count').textContent = String(n);
  if (!n) return box.replaceChildren(puEl('div', 'msg', bkBooks.length ? 'Nothing with these filters' : 'The library is empty: upload it with biblioteca.bat'));
  let grid = null;
  const out = [];
  for (const r of rows) {
    if (r.sec) { out.push(puEl('div', 'sec', r.sec)); grid = null; continue; }
    if (!grid) out.push(grid = puEl('div', 'grid'));
    grid.appendChild(bkCard(r.b));
  }
  box.replaceChildren(...out);
  box.scrollTop = y;
}
function bkCard(b) {
  const c = puEl('div', 'b' + (b.read ? ' dim' : ''), null, { onclick: () => bkSheet(b) }), x = puEl('div', 'x'), s = puEl('div', 's');
  c.dataset.id = b.id;
  [b.rating && [bkStars(b.rating), 'r', 'How recommended it is among Go players'], b.read && ['read', 'g', ''], bkHalf(b) && [`p. ${b.page} of ${b.pages}`, 'k', ''], bkS.sort !== 'level' && b.level && [bkLevel(b.level), '', ''],
    b.series && [`${b.series} ${b.si || ''}`.trim(), '', b.series]].filter(Boolean).forEach(([t, k, tip], i) => { if (i) s.append(' · '); s.appendChild(puEl(k ? 'i' : 'span', k, t, { title: tip })); });
  x.append(puEl('div', 'n', b.title, { title: b.title }), puEl('div', 'au', b.authors.join(', ')), s);
  c.append(bkCover(b), x, puBtn('▶', bkHalf(b) ? `Continue on page ${b.page}` : 'Read', () => rdOpen(b)));
  return c;
}

// ── Portadas: se piden al verse, se reducen y se guardan en este dispositivo (con la clave de su contenido) ──
const bkUrls = new Map();
let bkQueue = [], bkBusy = 0;
const bkSeen = globalThis.IntersectionObserver && new IntersectionObserver((es) => {
  for (const e of es) if (e.isIntersecting) { bkSeen.unobserve(e.target); bkQueue.push(e.target.querySelector('img')); }
  bkPump();
}, { rootMargin: '300px' });
function bkCover(b, cls) {
  const d = puEl('div', 'cv' + (cls ? ' ' + cls : '')), img = puEl('img', '', null, { alt: '' });
  d.append(puEl('span', '', b.title), img);
  if (bkPct(b) && !b.read) { const p = puEl('i', 'p'); p.style.width = bkPct(b) + '%'; d.appendChild(p); }
  if (b.cover) {
    const key = `/books/cover?id=${b.id}&v=${b.cover}`;
    img.dataset.key = key;
    if (bkUrls.has(key)) img.src = bkUrls.get(key); else bkSeen.observe(d);
  }
  return d;
}
function bkPump() {
  while (bkBusy < 4 && bkQueue.length) {
    const img = bkQueue.shift();
    if (!img.isConnected) continue;
    bkBusy++;
    bkCoverUrl(img.dataset.key).then(u => { img.src = u; }).catch(() => { /* sin portada: queda el título */ }).finally(() => { bkBusy--; bkPump(); });
  }
}
async function bkCoverUrl(key) {
  if (bkUrls.has(key)) return bkUrls.get(key);
  let cache = null, blob;
  try { cache = await caches.open(BK_CACHE); } catch (e) { /* sin caché */ }
  const hit = cache && await cache.match(key);
  if (hit) blob = await hit.blob();
  else {
    const r = await syncFetch(key, { signal: AbortSignal.timeout(30000) });
    if (!r.ok) throw new Error(r.status);
    const im = await createImageBitmap(await r.blob()), k = Math.min(1, BK_COVER_W / im.width), c = puEl('canvas', '', null, { width: Math.round(im.width * k), height: Math.round(im.height * k) });
    const g = c.getContext('2d');
    g.imageSmoothingQuality = 'high'; g.drawImage(im, 0, 0, c.width, c.height);
    blob = await new Promise(ok => c.toBlob(ok, 'image/webp', 0.82));
    if (cache) { try { await cache.put(key, new Response(blob)); } catch (e) { /* sin sitio */ } }
  }
  const u = URL.createObjectURL(blob);
  bkUrls.set(key, u);
  return u;
}

// ── Ficha ──
function bkText(html) {                 // la descripción de Calibre es HTML: solo el texto, por párrafos
  const d = new DOMParser().parseFromString(html, 'text/html');
  const ps = [...d.querySelectorAll('p, li')].map(p => p.textContent.trim()).filter(Boolean);
  return ps.length ? ps : [d.body.textContent.trim()].filter(Boolean);
}
function bkSheet(b) {
  const d = $('dlg'), x = puEl('div', 'x'), acts = puEl('div', 'acts'), top = puEl('div', 'top');
  const meta = [bkStars(b.rating), bkLevel(b.level), b.series && `${b.series} ${b.si || ''}`.trim(), b.publisher, b.year, b.lang && b.lang !== 'eng' && (BK_LANG[b.lang] || b.lang), `${Math.max(1, Math.round(b.size / 1048576))} MB`].filter(Boolean);
  x.append(puEl('h1', '', b.title), puEl('div', 'au', b.authors.join(', ')), puEl('div', 'm', meta.join(' · ')));
  acts.append(puBtn(bkHalf(b) ? `▶ Page ${b.page}` : '▶ Read', bkHalf(b) ? `Continue where you were: ${bkPct(b)}%` : 'Open the book', () => { d.close(); rdOpen(b); }, 'on'),
    puBtn('✓', b.read ? 'Read: mark as not read' : 'Mark as read', async () => { if (await bkSetRead(b, !b.read)) bkSheet(b); }, b.read ? 'ok' : ''));
  if (b.page > 1) acts.append(puBtn('↺', 'Forget the page: start again from the beginning', async () => { const r = await puPost('/books/state', { id: b.id, page: null, at: puNow() }); if (puOk(r)) { bkMerge(r); bkSheet(b); } }));
  acts.append(puEl('span', 'grow'), puBtn('✕', 'Close', () => d.close()));
  x.appendChild(acts);
  top.append(bkCover(b, 'big'), x);
  const tags = puEl('div', 'tg');
  for (const t of b.tags) tags.appendChild(puEl('button', 'chip', t, { title: `Books with the tag ${t}`, onclick: () => { d.close(); bkS.tag = t; bkSaveState(); bkBar(); bkRender(); } }));
  d.replaceChildren(top, ...bkText(b.text).map(t => puEl('p', '', t)), tags);
  if (!d.open) d.showModal();
}
// lo que contesta el servidor sobre un libro, a la lista (el objeto es el mismo: la ficha y el lector lo ven)
function bkMerge(r) {
  const b = bkBooks.find(x => x.id === r.id);
  if (b) { Object.assign(b, r); bkRender(); }
  return b;
}
async function bkSetRead(b, read) {
  const r = await puPost('/books/state', { id: b.id, read, at: puNow() });
  if (!puOk(r)) return false;
  bkMerge(r);
  return true;
}

// ── Por qué página vas: se apunta en este dispositivo al momento y se envía después ──
// (al salir de la página Chrome no llega a enviarlo, y sin conexión tampoco se puede: así no se pierde). El servidor compara
// la hora: algo antiguo que llega tarde no pisa lo leído después en otro dispositivo.
function bkPending() { try { const o = JSON.parse(lsGet(BK_PEND_KEY) || '{}'); return o && typeof o === 'object' && !Array.isArray(o) ? o : {}; } catch (e) { return {}; } }
function bkPut(b, page, pages) {
  const p = bkPending(), body = p[b.id] = { id: b.id, page, pages, v: b.v, at: puNow() };
  lsSet(BK_PEND_KEY, JSON.stringify(p));
  Object.assign(b, { page, pages, page_v: b.v, page_at: body.at });
}
let bkSending = null;
function bkSend() {
  return bkSending || (bkSending = (async () => {
    for (const [id, body] of Object.entries(bkPending())) {
      let r;
      try { r = await syncFetch('/books/state', { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(8000) }); } catch (e) { return; }
      if (!r.ok && r.status !== 400 && r.status !== 404) return;      // más tarde; 400 y 404: ese libro ya no está, no se insiste
      const p = bkPending();
      if (p[id] && p[id].at === body.at && p[id].page === body.page) { delete p[id]; lsSet(BK_PEND_KEY, JSON.stringify(p)); }
    }
  })().finally(() => { bkSending = null; }));
}

// ══ Lector ══
let rd = null, rdLib = null, rdSaveT = null;
function rdLoadLib() {
  return rdLib || (rdLib = import(new URL('js/pdfjs/pdf.min.mjs', document.baseURI).href).then(m => {
    m.GlobalWorkerOptions.workerSrc = new URL('js/pdfjs/pdf.worker.min.mjs', document.baseURI).href;
    return m;
  }).catch(e => { rdLib = null; throw e; }));
}
function rdMsg(t) { const m = $('rd-msg'); m.textContent = t || ''; m.style.display = t ? 'flex' : 'none'; }

async function rdOpen(b) {
  if (rd) rdClose();
  const me = rd = { b, doc: null, task: null, n: 0, page: 1, z: 1, sizes: new Map(), pics: new Map(), tasks: new Set(), seq: 0 };
  $('app').classList.add('open');
  if (!(history.state && history.state.rd)) history.pushState({ rd: 1 }, '');
  $('rd').classList.remove('bare');
  $('rd-title').textContent = b.title;
  $('rd-pages').replaceChildren();
  $('rd-toc').style.display = 'none';
  rdButtons(); rdMsg('Opening…');
  try {
    // por dónde ibas, según el servidor: puede que hayas seguido en otro dispositivo
    await bkSend();
    const [lib, fresh] = await Promise.all([rdLoadLib(), syncFetch('/books/book?id=' + b.id, { signal: AbortSignal.timeout(10000) }).then(r => r.ok ? r.json() : null).catch(() => null)]);
    if (rd !== me) return;
    if (fresh && !bkPending()[b.id]) bkMerge(fresh);
    const base = new URL('js/pdfjs/', document.baseURI).href, token = lsGet(SYNC_TOKEN_KEY);
    me.task = lib.getDocument({ url: `${SYNC_SERVER}/books/file?id=${b.id}&v=${b.v}`, httpHeaders: token ? { 'X-Auth-Token': token } : {}, rangeChunkSize: 1 << 17, disableAutoFetch: true, disableStream: true,
      wasmUrl: base + 'wasm/', cMapUrl: base + 'cmaps/', cMapPacked: true, standardFontDataUrl: base + 'standard_fonts/' });
    me.doc = await me.task.promise;
    if (rd !== me) return me.task.destroy();
    me.n = me.doc.numPages;
    me.page = Math.min(me.n, Math.max(1, b.page || 1));
    const s = $('rd-slider');
    s.max = me.n; s.value = me.page;
    if (bkChanged(b)) puToast('This PDF has changed since you last read it: the page may not be the same');
    await rdDraw();
    me.doc.getOutline().then(o => { if (rd === me && o && o.length) { me.toc = o; $('rd-toc').style.display = ''; } }).catch(() => { /* sin índice */ });
    $('rd-stage').focus({ preventScroll: true });
  } catch (e) {
    if (rd !== me) return;
    const st = e && e.status;
    rdMsg(st === 401 ? 'Wrong or missing token: set it in TsumeVault ⚙' : st === 404 ? 'The PDF is not on the server' : e && e.name === 'InvalidPDFException' ? 'This PDF cannot be read' : 'No connection');
  }
}
function rdClose() {
  const me = rd;
  if (!me) return;
  rdSave();
  rd = null;
  for (const t of me.tasks) t.cancel();
  for (const p of me.pics.values()) p.c.width = 0;        // suelta la memoria ya, sin esperar
  if (me.task) me.task.destroy();
  $('app').classList.remove('open');
  $('rd-pages').replaceChildren();
  rdMsg('');
  bkRender();
}

// ── Pintar ──
async function rdSize(me, p) {                             // tamaño de la página a escala 1
  if (!me.sizes.has(p)) { const v = (await me.doc.getPage(p)).getViewport({ scale: 1 }); me.sizes.set(p, { w: v.width, h: v.height }); }
  return me.sizes.get(p);
}
function rdLayout(me, sizes) {
  const st = $('rd-stage'), W = st.clientWidth, H = st.clientHeight;
  return bkFit(sizes, W, H, bkWide(W, H, bkS.width)) * me.z;
}
// una página pintada a esa escala; si ya se estaba pintando, la misma
function rdPic(me, p, scale) {
  const key = p + '@' + scale.toFixed(3), old = me.pics.get(key);
  if (old) { me.pics.delete(key); me.pics.set(key, old); return old; }
  const c = document.createElement('canvas'), pic = { c, p, key, px: 0, done: false };
  me.pics.set(key, pic);
  pic.ready = me.doc.getPage(p).then(page => {
    const css = page.getViewport({ scale }), k = bkRatio(css.width, css.height, window.devicePixelRatio || 1), v = page.getViewport({ scale: scale * k });
    c.width = Math.max(1, Math.round(v.width)); c.height = Math.max(1, Math.round(v.height));
    pic.px = c.width * c.height;
    const t = pic.task = page.render({ canvas: c, viewport: v });
    me.tasks.add(t);
    return t.promise.finally(() => me.tasks.delete(t));
  }).then(() => { pic.done = true; }).catch(e => { if (me.pics.get(key) === pic) me.pics.delete(key); throw e; });
  pic.ready.catch(() => { /* cancelada: se ha pasado de página */ });
  return pic;
}
function rdTrim(me, keep) {                                // las más antiguas fuera, sin tocar las que se ven
  let px = 0;
  for (const p of me.pics.values()) px += p.px;
  for (const [k, p] of me.pics) {
    if (px <= BK_KEEP_PX) break;
    if (keep.has(p) || !p.done) continue;
    px -= p.px; p.c.width = 0; me.pics.delete(k);
  }
}
// anchor: {fx, fy, x, y}: qué punto de la hoja (0-1) tiene que quedar en qué punto de la pantalla (al cambiar el zoom)
async function rdDraw(anchor) {
  const me = rd, seq = ++me.seq, ps = bkSpread(me.page, me.n, bkS.two), box = $('rd-pages'), st = $('rd-stage');
  rdButtons();
  let sizes;
  try { sizes = await Promise.all(ps.map(p => rdSize(me, p))); } catch (e) { if (rd === me && seq === me.seq) rdMsg('No connection'); return; }
  if (rd !== me || seq !== me.seq) return;
  const scale = rdLayout(me, sizes), pics = ps.map(p => rdPic(me, p, scale));
  for (const [k, p] of me.pics) if (!p.done && p.task && !pics.includes(p)) { me.pics.delete(k); p.task.cancel(); }
  const divs = ps.map((p, i) => {
    const d = puEl('div', 'pg');
    d.style.width = sizes[i].w * scale + 'px'; d.style.height = sizes[i].h * scale + 'px';
    d.dataset.p = p;
    // mientras se pinta: la misma página a otra escala, si la hay (el zoom no parpadea)
    const now = pics[i].done ? pics[i] : [...me.pics.values()].reverse().find(x => x.p === p && x.done);
    if (now) d.appendChild(now.c);
    return d;
  });
  box.style.transform = '';
  box.replaceChildren(...divs);
  if (anchor) { st.scrollLeft = box.offsetLeft + anchor.fx * box.offsetWidth - anchor.x; st.scrollTop = box.offsetTop + anchor.fy * box.offsetHeight - anchor.y; }
  else { st.scrollTop = 0; st.scrollLeft = 0; }
  const slow = setTimeout(() => { if (rd === me && seq === me.seq && !divs.every(d => d.firstChild)) rdMsg('…'); }, 400);
  try {
    await Promise.all(pics.map(p => p.ready));
    if (rd !== me || seq !== me.seq) return;
    pics.forEach((p, i) => divs[i].replaceChildren(p.c));
    rdMsg('');
  } catch (e) {
    if (rd === me && seq === me.seq && e && e.name !== 'RenderingCancelledException') rdMsg('No connection');
    return;
  } finally { clearTimeout(slow); }
  const keep = new Set(pics);
  rdTrim(me, keep);
  if (me.z !== 1) return;
  // las vecinas, para que pasar página sea inmediato
  for (const dir of [1, -1]) {
    const q = bkTurn(me.page, me.n, bkS.two, dir);
    if (ps.includes(q)) continue;
    const qs = bkSpread(q, me.n, bkS.two);
    try {
      const sc = rdLayout(me, await Promise.all(qs.map(p => rdSize(me, p))));
      if (rd !== me || seq !== me.seq) return;
      const next = qs.map(p => rdPic(me, p, sc));
      next.forEach(p => keep.add(p));
      await Promise.all(next.map(p => p.ready));
    } catch (e) { return; }
    if (rd !== me || seq !== me.seq) return;
    rdTrim(me, keep);
  }
}
function rdButtons() {
  const me = rd, ps = me.n ? bkSpread(me.page, me.n, bkS.two) : [];
  $('rd-page').textContent = me.n ? `${ps.join('-')} / ${me.n}` : '';
  $('rd-slider').value = me.page;
  const t = $('rd-two'), w = $('rd-width'), r = $('rd-read');
  t.textContent = ['▯', '▯▯', '▯▯'][bkS.two]; t.classList.toggle('on', bkS.two > 0);
  t.title = ['One page at a time. Press for two', 'Two pages, the cover alone. Press to pair them the other way', 'Two pages, from the first one. Press for one at a time'][bkS.two];
  w.classList.toggle('on', bkS.width); w.title = bkS.width ? 'As wide as the screen. Press to see the whole page' : 'The whole page. Press to make it as wide as the screen';
  r.className = 'btn' + (me.b.read ? ' ok' : ''); r.title = me.b.read ? 'Read: mark as not read' : 'Mark as read';
}

// ── Moverse ──
function rdGo(p) {
  const me = rd;
  if (!me || !me.n) return;
  p = bkSpread(Math.min(me.n, Math.max(1, Math.round(p) || 1)), me.n, bkS.two)[0];
  if (p === bkSpread(me.page, me.n, bkS.two)[0]) return;
  me.page = p;
  bkPut(me.b, p, me.n);
  rdDraw();
  clearTimeout(rdSaveT);
  rdSaveT = setTimeout(rdSave, BK_SAVE_MS);
}
function rdTurn(dir) {
  const me = rd;
  if (!me || !me.n) return;
  const p = bkTurn(me.page, me.n, bkS.two, dir), here = bkSpread(me.page, me.n, bkS.two);
  if (here.includes(p)) {
    if (dir > 0 && !me.b.read) puToast('Last page', 'Mark as read', async () => { if (await bkSetRead(me.b, true) && rd === me) rdButtons(); });
    return;
  }
  rdGo(p);
}
function rdSave() { clearTimeout(rdSaveT); bkSend(); }
// zoom sobre un punto de la pantalla (por defecto, el centro)
function rdZoom(z, x, y) {
  const me = rd, st = $('rd-stage'), box = $('rd-pages');
  if (!me || !me.n) return;
  if (x === undefined) { x = st.clientWidth / 2; y = st.clientHeight / 2; }
  const a = { fx: (st.scrollLeft + x - box.offsetLeft) / box.offsetWidth, fy: (st.scrollTop + y - box.offsetTop) / box.offsetHeight, x, y };
  me.z = Math.min(6, Math.max(1, z));
  if (me.z < 1.05) me.z = 1;
  return rdDraw(me.z === 1 ? undefined : a);
}
async function rdToc() {
  const me = rd, d = $('dlg'), out = [], go = async (dest) => {
    if (typeof dest === 'string') dest = await me.doc.getDestination(dest);
    if (!dest) return;
    const p = typeof dest[0] === 'number' ? dest[0] : await me.doc.getPageIndex(dest[0]);
    d.close();
    if (rd === me) rdGo(p + 1);
  };
  (function walk(items, depth) {
    for (const i of items) {
      const b = puEl('button', 'toc', i.title, { onclick: () => go(i.dest).catch(() => puToast('This entry does not lead to a page')) });
      b.style.paddingLeft = 8 + depth * 16 + 'px';
      out.push(b);
      if (depth < 3 && i.items) walk(i.items, depth + 1);
    }
  })(me.toc, 0);
  d.replaceChildren(puEl('h1', '', 'Contents'), ...out);
  d.showModal();
}
function rdAskPage() {
  const me = rd, b = $('rd-page'), i = puEl('input', 'fin', null, { type: 'number', min: 1, max: me.n, value: me.page, title: 'Page' });
  if (!me.n) return;
  let done = false;
  const end = (ok) => { if (done) return; done = true; i.replaceWith(b); if (ok && rd === me) rdGo(+i.value || me.page); };
  i.onkeydown = (e) => { e.stopPropagation(); if (e.key === 'Enter') end(true); if (e.key === 'Escape') end(false); };
  i.onblur = () => end(true);
  b.replaceWith(i); i.focus(); i.select();
}
function rdTouch() {
  const st = $('rd-stage'), box = $('rd-pages');
  let t0 = null, pinch = null, skipClick = 0;
  const two = (e) => { const [a, b] = e.touches, r = st.getBoundingClientRect(); return { d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY), x: (a.clientX + b.clientX) / 2 - r.left, y: (a.clientY + b.clientY) / 2 - r.top }; };
  st.addEventListener('touchstart', (e) => {
    if (e.touches.length === 2 && rd && rd.n) {
      const p = two(e);
      pinch = { ...p, k: 1, z: rd.z };
      box.style.transformOrigin = `${st.scrollLeft + p.x - box.offsetLeft}px ${st.scrollTop + p.y - box.offsetTop}px`;
      t0 = null;
    } else if (e.touches.length === 1 && !pinch) t0 = { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now(), wide: st.scrollWidth > st.clientWidth + 2 };
  }, { passive: true });
  st.addEventListener('touchmove', (e) => {
    if (!pinch || e.touches.length !== 2) return;
    e.preventDefault();
    pinch.k = Math.min(6, Math.max(1, pinch.z * two(e).d / pinch.d)) / pinch.z;
    box.style.transform = `scale(${pinch.k})`;
  }, { passive: false });
  const end = (e) => {
    if (pinch) {
      if (e.touches.length) return;
      const p = pinch;
      pinch = null; skipClick = Date.now();
      if (rd) rdZoom(p.z * p.k, p.x, p.y);
      return;
    }
    if (!t0 || !e.changedTouches.length) return;
    const dx = e.changedTouches[0].clientX - t0.x, dy = e.changedTouches[0].clientY - t0.y, t = t0;
    t0 = null;
    // con la hoja más ancha que la pantalla, arrastrar es moverla
    if (e.type === 'touchend' && !t.wide && Math.abs(dx) > 45 && Math.abs(dx) > 1.5 * Math.abs(dy) && Date.now() - t.t < 800) { skipClick = Date.now(); rdTurn(dx < 0 ? 1 : -1); }
  };
  st.addEventListener('touchend', end); st.addEventListener('touchcancel', end);
  st.addEventListener('click', (e) => {
    if (Date.now() - skipClick < 400) return;
    const r = st.getBoundingClientRect(), x = (e.clientX - r.left) / r.width;
    if (x < 0.3) rdTurn(-1); else if (x > 0.7) rdTurn(1); else $('rd').classList.toggle('bare');
  });
  st.addEventListener('wheel', (e) => { if (e.ctrlKey && rd) { e.preventDefault(); rdZoom(rd.z * (e.deltaY < 0 ? 1.2 : 1 / 1.2), e.clientX - st.getBoundingClientRect().left, e.clientY - st.getBoundingClientRect().top); } }, { passive: false });
}
function rdKey(e) {
  if (!rd || $('dlg').open || /^(INPUT|SELECT)$/.test(e.target.tagName) && e.target.type !== 'range' || e.ctrlKey || e.altKey || e.metaKey) return;
  const st = $('rd-stage'), down = st.scrollTop + st.clientHeight < st.scrollHeight - 4, up = st.scrollTop > 4;
  const k = { ArrowRight: () => rdTurn(1), ArrowLeft: () => rdTurn(-1), Home: () => rdGo(1), End: () => rdGo(rd.n), '+': () => rdZoom(rd.z * 1.25), '-': () => rdZoom(rd.z / 1.25), 0: () => rdZoom(1), Escape: () => history.back(),
    // con más hoja por debajo, primero se baja
    ' ': () => e.shiftKey ? (up ? st.scrollBy(0, -st.clientHeight * 0.9) : rdTurn(-1)) : down ? st.scrollBy(0, st.clientHeight * 0.9) : rdTurn(1),
    PageDown: () => down ? st.scrollBy(0, st.clientHeight * 0.9) : rdTurn(1), PageUp: () => up ? st.scrollBy(0, -st.clientHeight * 0.9) : rdTurn(-1) }[e.key];
  if (k) { e.preventDefault(); k(); }
}

function bkInit() {
  try { bkS = bkSanitizeState(JSON.parse(lsGet(BK_STATE_KEY) || 'null')); } catch (e) { bkS = bkEmptyState(); }
  $('to-app').onclick = () => { window.location.href = 'tsumevault.html'; };
  $('dlg').addEventListener('click', (e) => { if (e.target === $('dlg')) $('dlg').close(); });       // tocar fuera la cierra
  $('rd-back').onclick = () => history.back();
  $('rd-page').onclick = rdAskPage;
  $('rd-toc').onclick = rdToc;
  $('rd-in').onclick = () => rd && rdZoom(rd.z * 1.25);
  $('rd-out').onclick = () => rd && rdZoom(rd.z / 1.25);
  $('rd-two').onclick = () => { if (!rd || !rd.n) return; bkS.two = (bkS.two + 1) % 3; bkSaveState(); rdDraw(); };
  $('rd-width').onclick = () => { if (!rd || !rd.n) return; bkS.width = !bkS.width; rd.z = 1; bkSaveState(); rdDraw(); };
  $('rd-read').onclick = async () => { const me = rd; if (me && await bkSetRead(me.b, !me.b.read) && rd === me) rdButtons(); };
  const s = $('rd-slider');
  s.oninput = () => { if (rd && rd.n) $('rd-page').textContent = `${bkSpread(+s.value, rd.n, bkS.two).join('-')} / ${rd.n}`; };
  s.onchange = () => { rdGo(+s.value); $('rd-stage').focus({ preventScroll: true }); };
  rdTouch();
  document.addEventListener('keydown', rdKey);
  window.addEventListener('popstate', () => { if (rd) rdClose(); });
  if (history.state && history.state.rd) history.replaceState(null, '');      // se recargó con un libro abierto: se empieza por la lista
  let rt = null;
  new ResizeObserver(() => { clearTimeout(rt); rt = setTimeout(() => { if (rd && rd.n) rdDraw(); }, 120); }).observe($('rd-stage'));
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') rdSave(); else bkSend(); });
  window.addEventListener('pagehide', rdSave);
  window.addEventListener('online', () => bkSend());
  bkLoad();
  if ('serviceWorker' in navigator) navigator.serviceWorker.getRegistration('/tsumevault/').then(reg => { if (!reg) navigator.serviceWorker.register('/tsumevault/sw.js'); }).catch(() => { });
}
// los tests cargan el fichero con globalThis.BK_NO_INIT = true para probar solo las funciones puras
if (!globalThis.BK_NO_INIT) {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bkInit); else bkInit();
}
