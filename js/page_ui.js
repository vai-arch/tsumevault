// TsumeVault — piezas comunes de las páginas con lista (videos.html, books.html): crear elementos, botones, avisos y
// hablar con el servidor. Se carga después de board_core.js (syncFetch) y antes del script de la página.
const $ = (id) => document.getElementById(id);

function puEl(tag, cls, text, props) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return Object.assign(e, props || {});
}
function puBtn(text, title, fn, cls) {
  return puEl('button', 'btn' + (cls ? ' ' + cls : ''), text, { type: 'button', title, onclick: (e) => { e.stopPropagation(); fn(e); } });
}
function puSelect(value, opts, title, fn) {
  const s = puEl('select', 'fin', null, { title });
  for (const [v, t] of opts) s.appendChild(puEl('option', '', t, { value: v }));
  s.value = value;
  s.onchange = () => fn(s.value);
  return s;
}
let puToastT = null;
function puToast(text, action, fn) {
  const t = $('toast');
  t.replaceChildren(puEl('span', '', text));
  if (action) t.appendChild(puEl('button', '', action, { onclick: () => { t.style.display = 'none'; fn(); } }));
  t.style.display = 'flex';
  clearTimeout(puToastT);
  puToastT = setTimeout(() => { t.style.display = 'none'; }, action ? 7000 : 4000);
}
// red primero; sin conexión, la última copia guardada en este dispositivo (cacheName). missing: qué decir si la ruta no existe
async function puGet(path, cacheName, missing) {
  let cache = null;
  try { cache = await caches.open(cacheName); } catch (e) { /* sin caché: solo con conexión */ }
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
  if (r.status === 404 && missing) throw new Error(missing);
  if (!r.ok) throw new Error(`The server answered ${r.status}`);
  if (cache) { try { await cache.put(path, r.clone()); } catch (e) { /* sin sitio: da igual */ } }
  return r.json();
}
// cambio en el servidor. Devuelve la respuesta, o null (y lo dice) si no se ha podido
async function puPost(path, body, quiet) {
  try {
    const r = await syncFetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(30000) });
    const d = await r.json().catch(() => ({}));
    if (r.ok) return d;
    if (!quiet) puToast(r.status === 401 ? 'Wrong or missing token' : d.error || `The server answered ${r.status}`);
    return Object.assign({ failed: r.status }, d);
  } catch (e) {
    if (!quiet) puToast('No connection: nothing was changed');
    return null;
  }
}
const puOk = (r) => r && !r.failed;
const puNow = () => new Date().toISOString().slice(0, 19) + 'Z';
function puDate(iso) { return /^\d{4}-\d\d-\d\d/.test(iso || '') ? iso.slice(0, 10) : ''; }
