// Service worker de Melos : garde la coque de l’app (HTML, JS, CSS, polices, icônes) pour qu’elle
// s’ouvre même quand le Mac ne répond pas. L’API et l’audio ne sont jamais mis en cache ici.
// Il ne s’active que dans un contexte sécurisé (localhost ou HTTPS) ; en HTTP sur le Wi-Fi, l’iPhone s’en passe.
const VERSION = 'melos-shell-1.0.51';
const SHELL = [
  '/', '/index.html', '/manifest.webmanifest', '/css/melos.css', '/css/views-extra.css',
  '/js/app.js', '/js/h.js', '/js/api.js', '/js/store.js', '/js/router.js', '/js/fmt.js', '/js/icons.js', '/js/player.js',
  '/js/actions.js', '/js/jobs.js', '/js/ui.js', '/js/sheets.js', '/js/playerui.js', '/js/panel.js',
  '/js/views/home.js', '/js/views/search.js', '/js/views/library.js', '/js/views/album.js', '/js/views/deezer-album.js', '/js/views/artist.js',
  '/js/views/playlist.js', '/js/views/mix.js', '/js/views/custom-mix.js', '/js/views/liked.js', '/js/views/radar.js', '/js/views/downloads.js',
  '/js/views/settings.js', '/js/views/spotify.js', '/js/views/queue.js', '/js/views/recap.js', '/js/views/month.js', '/js/views/discoveries.js',
  '/js/views/history.js', '/js/views/backup.js', '/js/views/files.js',
  '/js/vendor/preact.mjs', '/js/vendor/hooks.mjs', '/js/vendor/htm.mjs', '/js/vendor/qrcode.mjs',
  '/fonts/melos-cond-latin.woff2', '/icons/icon.svg', '/icons/icon-192.png', '/icons/apple-touch-icon.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/media/')) return;
  // Réseau d’abord (le Mac sert toujours la dernière version), cache en secours.
  event.respondWith(
    fetch(event.request)
      .then((res) => {
        if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(event.request, copy)); }
        return res;
      })
      .catch(() => caches.match(event.request).then((hit) => hit || caches.match('/index.html')))
  );
});
