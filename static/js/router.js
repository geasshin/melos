// Routeur par fragment (#/album/3) : fiable en PWA installée, sans réécriture côté serveur.
import { ui } from './store.js';

const ROUTES = [
  ['/', 'home'],
  ['/recherche', 'search'],
  ['/bibliotheque', 'library'],
  ['/bibliotheque/:tab', 'library'],
  ['/album/:id', 'album'],
  ['/artiste/:id', 'artist'],
  ['/playlist/:id', 'playlist'],
  ['/mix/:id', 'mix'],
  ['/likes', 'liked'],
  ['/radar', 'radar'],
  ['/telechargements', 'downloads'],
  ['/reglages', 'settings'],
  ['/bilan', 'recap'],
  ['/import-spotify', 'spotify'],
  ['/file', 'queue'],
];

const compiled = ROUTES.map(([pattern, name]) => {
  const keys = [];
  const rx = new RegExp('^' + pattern.replace(/:(\w+)/g, (_, k) => { keys.push(k); return '([^/]+)'; }) + '/?$');
  return { rx, keys, name };
});

export function parse(hash) {
  const raw = (hash || '').replace(/^#/, '') || '/';
  const [path, query = ''] = raw.split('?');
  for (const r of compiled) {
    const m = path.match(r.rx);
    if (m) {
      const params = {};
      r.keys.forEach((k, i) => { params[k] = decodeURIComponent(m[i + 1]); });
      return { name: r.name, params, path, query: new URLSearchParams(query) };
    }
  }
  return { name: 'home', params: {}, path: '/', query: new URLSearchParams() };
}

const scrollMemory = new Map();
let current = parse(location.hash);

export function navigate(path, { replace = false } = {}) {
  const target = '#' + path;
  if (location.hash === target) return;
  if (replace) history.replaceState(null, '', target);
  else location.hash = path;
  if (replace) onChange();
}

export function back(fallback = '/') {
  if (history.length > 1) history.back();
  else navigate(fallback);
}

function onChange() {
  scrollMemory.set(current.path + '?' + current.query, window.scrollY);
  const next = parse(location.hash);
  current = next;
  ui.set({ route: next, sheet: null, playerOpen: false });
  const key = next.path + '?' + next.query;
  const y = scrollMemory.get(key) || 0;
  requestAnimationFrame(() => requestAnimationFrame(() => window.scrollTo(0, y)));
}

export function startRouter() {
  if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
  window.addEventListener('hashchange', onChange);
  ui.set({ route: current });
}

export const link = (path) => '#' + path;
