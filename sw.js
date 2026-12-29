const CACHE_VERSION = 'tsumevault-20261229-1718';

// C1: caché PERMANENTE de datos (SGF, josekis, WASM de sql.js). No lleva versión,
// así que sobrevive a los despliegues; un SGF cambiado en origen se refresca con
// ⚙ → «⟳ Redescargar seleccionadas». La página (tsumevault.html) usa el mismo nombre.
const DATA_CACHE = 'tsumevault-data';
// Cachés que activate no borra nunca, además de la de la versión actual.
// tsumevault-archive-data: copia sin conexión del archivo de partidas (js/archive.js).
// tsumevault-videos-data: lo mismo para la biblioteca de vídeos (js/videos.js).
// tsumevault-books-data: la lista de libros y sus portadas (js/books.js).
const KEEP_CACHES = [DATA_CACHE, 'tsumevault-archive-data', 'tsumevault-videos-data', 'tsumevault-books-data'];

const STATIC_ASSETS = [
  '/tsumevault/tsumevault.html',
  '/tsumevault/wgo/wgo.min.js',
  '/tsumevault/wgo/sgfparser.js',
  '/tsumevault/wgo/kifu.js',
  '/tsumevault/js/board_core.js',
  '/tsumevault/js/board_style.js',
  '/tsumevault/js/ai_pure.js',
  '/tsumevault/js/game_viewer.js',
  '/tsumevault/js/my_games.js',
  '/tsumevault/js/review_mistakes.js',
  '/tsumevault/js/counting.js',
  '/tsumevault/js/joseki_daily.js',
  '/tsumevault/js/review_links.js',
  '/tsumevault/js/game_stats.js',
  '/tsumevault/js/archive.js',
  '/tsumevault/archive.html',
  '/tsumevault/js/page_ui.js',
  '/tsumevault/js/videos.js',
  '/tsumevault/videos.html',
  '/tsumevault/js/books.js',
  '/tsumevault/books.html',
  '/tsumevault/audio/put01.mp3',
  '/tsumevault/audio/put02.mp3',
  '/tsumevault/audio/put03.mp3',
  '/tsumevault/audio/put04.mp3',
  '/tsumevault/audio/put05.mp3',
  '/tsumevault/audio/cap01.mp3',
  '/tsumevault/audio/cap02.mp3',
  '/tsumevault/audio/cap03.mp3',
  '/tsumevault/audio/cap04.mp3',
  '/tsumevault/audio/cap05.mp3',
  '/tsumevault/audio/right.mp3',
  '/tsumevault/audio/wrong.mp3',
  '/tsumevault/audio/variant.mp3',
  '/tsumevault/audio/tenuki_negras.mp3',
  '/tsumevault/audio/tenuki_blancas.mp3',
  '/tsumevault/img/icons/icon-192.png',
  '/tsumevault/img/icons/icon-512.png',
];

// Instalación: cachear assets estáticos
self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(CACHE_VERSION).then(async cache => {
      // V1: cache 'reload' = directo al servidor, sin pasar por la caché HTTP del
      // navegador; si no, justo tras desplegar podía guardarse el HTML viejo.
      for (const url of STATIC_ASSETS) {
        try {
          await cache.add(new Request(url, { cache: 'reload' }));
        } catch {}
      }
    })
  );
  self.skipWaiting();
});

// Activación: borrar solo las cachés de versiones anteriores de la app
// (tsumevault-<fecha>); las de KEEP_CACHES y las ajenas a la app se conservan.
function isOldAppCache(k) {
  return k.startsWith('tsumevault-') && k !== CACHE_VERSION && !KEEP_CACHES.includes(k);
}
self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(isOldAppCache).map(k => caches.delete(k)))
    )
  );
  self.clients.claim();
});

// Fetch: cache-first para SGFs y assets estáticos, network-first para API
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);

  // API del servidor — nunca cachear
  // AR3b, VA6, BB12: /archive/*, /videos/* y /books/* también (archive.js, videos.js y books.js guardan su propia copia para usarla sin conexión)
  if (url.port === '3002' || url.pathname.startsWith('/db/') || url.pathname.startsWith('/sync/') || url.pathname.startsWith('/archive/') || url.pathname.startsWith('/videos/') || url.pathname.startsWith('/books/')) {
    return;
  }

  // J3: josekis — manifiesto network-first con copia de respaldo (offline usa
  // la última conocida). Se guarda por ruta, sin query.
  if (url.pathname.endsWith('/joseki/manifest.json')) {
    e.respondWith(
      caches.open(DATA_CACHE).then(async cache => {
        try {
          const response = await fetch(e.request, { cache: 'no-store' });
          if (response.ok) await cache.put(url.pathname, response.clone());
          return response;
        } catch {
          const cached = await cache.match(url.pathname);
          return cached || new Response('manifest not available offline', { status: 503 });
        }
      })
    );
    return;
  }

  // J3: josekis compilados — direccionados por contenido (?h=<hash>): cache-first.
  // Un fichero cambiado trae otro hash (otra URL) y se descarga; al guardarlo se
  // borran las versiones de la misma ruta con otro hash.
  if (url.pathname.includes('/joseki/') && url.pathname.endsWith('.json')) {
    e.respondWith(
      caches.open(DATA_CACHE).then(async cache => {
        const cached = await cache.match(e.request);
        if (cached) return cached;
        const response = await fetch(e.request);
        if (response.ok) {
          await cache.put(e.request, response.clone());
          for (const k of await cache.keys()) {
            const ku = new URL(k.url);
            if (ku.pathname === url.pathname && ku.search !== url.search) await cache.delete(k);
          }
        }
        return response;
      })
    );
    return;
  }

  // LS1: SGFs de las lecciones del player (/player/lessons/) — red primero: se
  // regraban en el servidor sin cambiar la versión de la app y tienen que ir a
  // juego con su .json, que nunca se cachea. La copia guardada solo se usa sin
  // conexión.
  if (url.pathname.endsWith('.sgf') && url.pathname.startsWith('/player/lessons/')) {
    e.respondWith(
      caches.open(CACHE_VERSION).then(async cache => {
        try {
          const response = await fetch(e.request, { cache: 'no-store' });
          if (response.ok) await cache.put(e.request, response.clone());
          return response;
        } catch {
          const cached = await cache.match(e.request);
          return cached || new Response('SGF not available offline', { status: 503 });
        }
      })
    );
    return;
  }

  // SGFs — cache-first con fallback a network. Los de la app (/tsumevault/:
  // problemas y partidas) van a la caché permanente; los demás, a la de la versión.
  if (url.pathname.endsWith('.sgf')) {
    const sgfCache = url.pathname.startsWith('/tsumevault/') ? DATA_CACHE : CACHE_VERSION;
    e.respondWith(
      caches.open(sgfCache).then(async cache => {
        const cached = await cache.match(e.request);
        if (cached) return cached;
        try {
          const response = await fetch(e.request);
          if (response.ok) cache.put(e.request, response.clone());
          return response;
        } catch {
          return new Response('SGF not found', { status: 404 });
        }
      })
    );
    return;
  }

  // sql.js WASM desde CDN — cache on demand
  if (url.hostname === 'cdnjs.cloudflare.com') {
    e.respondWith(
      caches.open(DATA_CACHE).then(async cache => {
        const cached = await cache.match(e.request);
        if (cached) return cached;
        const response = await fetch(e.request);
        if (response.ok) cache.put(e.request, response.clone());
        return response;
      })
    );
    return;
  }

  // Assets estáticos — cache-first
  e.respondWith(
    caches.match(e.request).then(cached => cached || fetch(e.request))
  );
});

// Mensaje desde el cliente
self.addEventListener('message', e => {
  if (e.data?.type === 'GET_CACHE_VERSION') {
    const port = e.ports?.[0];
    if (port) port.postMessage({ type: 'CACHE_VERSION', version: CACHE_VERSION });
    else e.source?.postMessage({ type: 'CACHE_VERSION', version: CACHE_VERSION });
  }
});
