// Service worker de Melos : garde la coque de l’app (HTML, JS, CSS, polices, icônes) pour qu’elle
// s’ouvre même quand le Mac ne répond pas, et sert la musique gardée sur l’appareil.
// Il ne s’active que dans un contexte sécurisé (localhost ou HTTPS) ; en HTTP sur le Wi-Fi, l’iPhone s’en passe.
//
// Trois réserves, hors de la coque, qu’une nouvelle version ne vide jamais :
// - melos-audio : les titres mis sur l’appareil (static/js/offline.js les écrit, entiers ou pas du tout) ;
// - melos-art   : leurs pochettes ;
// - melos-now   : le morceau en cours, récupéré en entier au démarrage de la lecture (les trois
//                 derniers seulement), pour qu’une coupure de réseau ne s’entende pas.
// Le flux d’un titre garde une seule adresse, /api/stream/<id> : la copie locale passe avant le Mac.
const VERSION = 'melos-shell-1.0.108';
const AUDIO = 'melos-audio-v1';
const ART = 'melos-art-v1';
const NOW = 'melos-now-v1';
const COVERS = 'melos-covers-v1';
const COVERS_MAX = 250;
const NOW_KEEP = 3;
const SHELL = [
  '/', '/index.html', '/manifest.webmanifest', '/css/melos.css', '/css/views-extra.css', '/css/panel.css',
  '/js/app.js', '/js/h.js', '/js/api.js', '/js/auth.js', '/js/store.js', '/js/router.js', '/js/fmt.js', '/js/icons.js', '/js/player.js',
  '/js/actions.js', '/js/ui.js', '/js/sheets.js', '/js/menu-order.js', '/js/muted.js', '/js/playerui.js', '/js/panel.js', '/js/offline.js', '/js/plays.js',
  '/js/views/home.js', '/js/views/search.js', '/js/views/library.js', '/js/views/album.js', '/js/views/deezer-album.js', '/js/views/artist.js',
  '/js/views/playlist.js', '/js/views/mix.js', '/js/views/custom-mix.js', '/js/views/radar.js', '/js/views/downloads.js',
  '/js/views/settings.js', '/js/views/spotify.js', '/js/views/queue.js',
  '/js/views/history.js', '/js/views/device.js',
  '/js/views/trash.js',
  '/js/vendor/preact.mjs', '/js/vendor/hooks.mjs', '/js/vendor/htm.mjs',
  '/fonts/melos-cond-latin.woff2', '/icons/icon.svg', '/icons/icon-192.png', '/icons/apple-touch-icon.png',
  '/img/mixes/daily.jpg', '/img/mixes/recent.jpg', '/img/mixes/loop.jpg', '/img/mixes/discovery.jpg', '/img/mixes/radar.jpg',
  '/img/mixes/ink/daily.jpg', '/img/mixes/ink/recent.jpg', '/img/mixes/ink/loop.jpg', '/img/mixes/ink/discovery.jpg', '/img/mixes/ink/radar.jpg',
  '/img/mixes/chrome/daily.jpg', '/img/mixes/chrome/recent.jpg', '/img/mixes/chrome/loop.jpg', '/img/mixes/chrome/discovery.jpg', '/img/mixes/chrome/radar.jpg',
  '/img/mixes/pixel/daily.jpg', '/img/mixes/pixel/recent.jpg', '/img/mixes/pixel/loop.jpg', '/img/mixes/pixel/discovery.jpg', '/img/mixes/pixel/radar.jpg',
  '/img/mixes/paint/daily.jpg', '/img/mixes/paint/recent.jpg', '/img/mixes/paint/loop.jpg', '/img/mixes/paint/discovery.jpg', '/img/mixes/paint/radar.jpg',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  // Seules les anciennes coques partent : la musique gardée survit à toutes les versions.
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith('melos-shell') && k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// ------------------------------------------------------------------ plages (Range)
// Safari ne lit ni ne cherche dans un média sans réponse 206 à ses demandes de plage : chaque réponse
// tirée d’une réserve découpe le fichier comme le ferait le Mac (melos/http.py, file_response).
function parseRange(header, size) {
  if (!header) return null;
  const m = /^bytes=(\d*)-(\d*)$/.exec(header.trim());
  if (!m || (m[1] === '' && m[2] === '')) return 'invalid';
  let start; let end;
  if (m[1] === '') {
    const suffix = Number(m[2]);
    if (!suffix) return 'invalid';
    start = Math.max(0, size - suffix);
    end = size - 1;
  } else {
    start = Number(m[1]);
    end = m[2] === '' ? size - 1 : Math.min(Number(m[2]), size - 1);
  }
  if (start >= size || start > end) return 'invalid';
  return [start, end];
}

async function fromStore(cached, request) {
  const blob = await cached.blob();
  const size = blob.size;
  const type = cached.headers.get('Content-Type') || blob.type || 'audio/mp4';
  const base = { 'Content-Type': type, 'Accept-Ranges': 'bytes', 'Cache-Control': 'no-store' };
  const range = parseRange(request.headers.get('Range'), size);
  if (range === 'invalid') {
    return new Response(null, { status: 416, statusText: 'Range Not Satisfiable', headers: { ...base, 'Content-Range': `bytes */${size}` } });
  }
  if (!range) return new Response(blob, { status: 200, headers: { ...base, 'Content-Length': String(size) } });
  const [start, end] = range;
  return new Response(blob.slice(start, end + 1, type), {
    status: 206, statusText: 'Partial Content',
    headers: { ...base, 'Content-Range': `bytes ${start}-${end}/${size}`, 'Content-Length': String(end - start + 1) },
  });
}

async function lookup(url) {
  for (const name of [AUDIO, NOW]) {
    const cache = await caches.open(name);
    const hit = await cache.match(url);
    if (hit) return hit;
  }
  return null;
}

// ------------------------------------------------------------------ le morceau en cours, en entier
// Un titre qui n’est pas gardé se lit depuis le Mac, et sa copie entière part dans melos-now pendant
// qu’il joue : une fois là, chaque demande de l’élément audio y est servie, et un tunnel ou un Mac
// qui se tait trente secondes ne s’entendent plus. Une copie incomplète n’est jamais enregistrée.
const filling = new Map();

async function keepNow(url, body, type, expected) {
  // Sans taille annoncée, rien ne prouve que la copie est entière : elle n’est pas gardée.
  if (!expected) { if (body && body.cancel) body.cancel().catch(() => {}); return; }
  const blob = await new Response(body).blob();
  if (blob.size !== expected) return;
  const cache = await caches.open(NOW);
  await cache.put(url, new Response(blob, { headers: { 'Content-Type': type, 'Content-Length': String(blob.size), 'X-Melos-At': String(Date.now()) } }));
  const keys = await cache.keys();
  if (keys.length > NOW_KEEP) {
    const dated = await Promise.all(keys.map(async (k) => {
      const r = await cache.match(k);
      return { k, at: Number((r && r.headers.get('X-Melos-At')) || 0) };
    }));
    dated.sort((a, b) => b.at - a.at);
    await Promise.all(dated.slice(NOW_KEEP).map((d) => cache.delete(d.k)));
  }
}

function fillNow(url) {
  if (filling.has(url)) return filling.get(url);
  const job = fetch(url, { cache: 'no-store' })
    .then((res) => (res.ok && res.status === 200 ? keepNow(url, res.body, res.headers.get('Content-Type') || 'audio/mp4', Number(res.headers.get('Content-Length')) || 0) : null))
    .catch(() => {})
    .finally(() => filling.delete(url));
  filling.set(url, job);
  return job;
}

// Une seule descente du fichier : elle répond à l’élément audio et, en même temps, remplit melos-now.
async function streamAndKeep(event, url, wantEnd) {
  const res = await fetch(url, { cache: 'no-store' });
  if (!res.ok || res.status !== 200 || !res.body) return res;
  const size = Number(res.headers.get('Content-Length')) || 0;
  const type = res.headers.get('Content-Type') || 'audio/mp4';
  const [forPlayer, forStore] = res.body.tee();
  const job = keepNow(url, forStore, type, size).catch(() => {}).finally(() => filling.delete(url));
  filling.set(url, job);
  event.waitUntil(job);
  const headers = { 'Content-Type': type, 'Accept-Ranges': 'bytes', 'Cache-Control': 'no-store' };
  if (!size || !event.request.headers.get('Range')) {
    if (size) headers['Content-Length'] = String(size);
    return new Response(forPlayer, { status: 200, headers });
  }
  const end = wantEnd === null ? size - 1 : Math.min(wantEnd, size - 1);
  let body = forPlayer;
  if (end < size - 1) {
    // Une plage partielle depuis le début : on coupe la réponse, la copie, elle, va au bout.
    let left = end + 1;
    body = forPlayer.pipeThrough(new TransformStream({
      transform(chunk, ctrl) {
        if (left <= 0) return;
        const part = chunk.byteLength > left ? chunk.subarray(0, left) : chunk;
        left -= part.byteLength;
        ctrl.enqueue(part);
        if (left <= 0) ctrl.terminate();
      },
    }));
  }
  headers['Content-Range'] = `bytes 0-${end}/${size}`;
  headers['Content-Length'] = String(end + 1);
  return new Response(body, { status: 206, statusText: 'Partial Content', headers });
}

async function stream(event, url) {
  const hit = await lookup(url);
  if (hit) return fromStore(hit, event.request);
  // Le transfert vers l’appareil (offline.js) et toute autre lecture passent tels quels.
  if (event.request.destination !== 'audio' && event.request.destination !== 'video') return fetch(event.request);
  const m = /^bytes=0-(\d*)$/.exec((event.request.headers.get('Range') || '').trim());
  const fromStart = !event.request.headers.get('Range') || m;
  const wantEnd = m && m[1] !== '' ? Number(m[1]) : null;
  // La sonde de deux octets de Safari ne vaut pas une descente : elle passe, la copie part à côté.
  if (fromStart && !filling.has(url) && (wantEnd === null || wantEnd > 1)) return streamAndKeep(event, url, wantEnd);
  event.waitUntil(fillNow(url));
  return fetch(event.request);
}

// ------------------------------------------------------------------ pochettes
async function cacheCover(request, res) {
  if (!res || !res.ok) return;
  const cache = await caches.open(COVERS);
  await cache.put(request, res);
  const keys = await cache.keys();
  if (keys.length > COVERS_MAX) {
    await Promise.all(keys.slice(0, keys.length - COVERS_MAX).map((k) => cache.delete(k)));
  }
}

async function artwork(event) {
  const url = event.request.url;
  const artCache = await caches.open(ART);
  const artHit = await artCache.match(url);
  if (artHit) return artHit;
  const isLocalCover = new URL(url).pathname.startsWith('/media/covers/');
  if (isLocalCover) {
    const covCache = await caches.open(COVERS);
    const covHit = await covCache.match(url);
    if (covHit) return covHit;
    const net = await fetch(event.request);
    if (net.ok) event.waitUntil(cacheCover(event.request, net.clone()).catch(() => {}));
    return net;
  }
  return fetch(event.request);
}

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.startsWith('/cdn-cgi/') || url.pathname.startsWith('/api/auth/')) return;
  if (/^\/api\/stream\/\d+$/.test(url.pathname)) {
    event.respondWith(stream(event, url.origin + url.pathname));
    return;
  }
  if (url.pathname.startsWith('/media/covers/') || url.pathname === '/api/image') {
    event.respondWith(artwork(event));
    return;
  }
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/media/')) return;
  event.respondWith(shell(event));
});

// ------------------------------------------------------------------ la coque
// Stale-While-Revalidate : la copie gardée répond instantanément (fluidité mobile et cold start PWA),
// pendant que le réseau rafraîchit silencieusement le cache pour la visite suivante.
function shell(event) {
  const request = event.request;
  const net = fetch(request).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(request, copy)); }
    return res;
  });
  event.waitUntil(net.catch(() => {}));
  return caches.match(request).then((hit) => {
    if (hit) return hit;
    return net.catch(() => caches.match('/index.html').then((idx) => idx || Response.error()));
  });
}
