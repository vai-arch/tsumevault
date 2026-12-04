const CACHE_VERSION = 'tsumevault-20261204-1204';

const STATIC_ASSETS = [
  '/tsumevault/tsumevault.html',
  '/tsumevault/wgo/wgo.min.js',
  '/tsumevault/wgo/sgfparser.js',
  '/tsumevault/wgo/kifu.js',
  '/tsumevault/js/board_core.js',
  '/tsumevault/js/board_style.js',
  '/tsumevault/js/ai_pure.js',
  '/tsumevault/js/game_viewer.js',
  '/tsumevault/js/archive.js',
  '/tsumevault/archive.html',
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
      for (const url of STATIC_ASSETS) {
        try {
          await cache.add(url);
        } catch {}
      }
    })
  );
  self.skipWaiting();
});

// Activación: borrar caches antiguas
self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_VERSION).map(k => caches.delete(k)))
    )
  );
  self.clients.claim();
});

// Fetch: cache-first para SGFs y assets estáticos, network-first para API
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);

  // API del servidor — nunca cachear
  // AR3b: /archive/* también (archive.js guarda su propia copia para usarla sin conexión)
  if (url.port === '3002' || url.pathname.startsWith('/db/') || url.pathname.startsWith('/sync/') || url.pathname.startsWith('/archive/')) {
    return;
  }

  // J3: josekis — manifiesto network-first con copia de respaldo (offline usa
  // la última conocida). Se guarda por ruta, sin query.
  if (url.pathname.endsWith('/joseki/manifest.json')) {
    e.respondWith(
      caches.open(CACHE_VERSION).then(async cache => {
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
      caches.open(CACHE_VERSION).then(async cache => {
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

  // SGFs — cache-first con fallback a network
  if (url.pathname.endsWith('.sgf')) {
    e.respondWith(
      caches.open(CACHE_VERSION).then(async cache => {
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
      caches.open(CACHE_VERSION).then(async cache => {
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
    return;
  }

  if (e.data?.type === 'PRECACHE_SGFS') {
    const urls = e.data.urls || [];
    const sessionId = e.data.sessionId;
    const BATCH = 20;
    caches.open(CACHE_VERSION).then(async cache => {
      let done = 0;
      for (let i = 0; i < urls.length; i += BATCH) {
        const batch = urls.slice(i, i + BATCH);
        await Promise.all(batch.map(async url => {
          const cached = await cache.match(url);
          if (!cached) {
            try {
              const response = await fetch(url);
              if (response.ok) cache.put(url, response.clone());
            } catch {}
          }
          done++;
        }));
        if (Math.floor(done / 25) > Math.floor((done - BATCH) / 25)) {
          e.source?.postMessage({ type: 'PRECACHE_PROGRESS', done, total: urls.length, sessionId });
        }
      }
      e.source?.postMessage({ type: 'PRECACHE_DONE', total: urls.length, sessionId });
    });
    return;
  }
});
