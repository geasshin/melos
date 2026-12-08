// Routeur par fragment (#/album/3) : fiable en PWA installée, sans réécriture côté serveur.
import { ui } from './store.js';

const ROUTES = [
  ['/', 'home'],
  ['/recherche', 'search'],
  ['/bibliotheque', 'library'],
  ['/bibliotheque/:tab', 'library'],
  ['/album/:id', 'album'],
  ['/disque/:id', 'deezerAlbum'],
  ['/artiste/:id', 'artist'],
  ['/playlist/:id', 'playlist'],
  ['/mix/:id', 'mix'],
  ['/mes-mix/:id', 'customMix'],
  ['/likes', 'library'],   // les titres aimés sont la Bibliothèque ; l’ancien lien y mène (C-45)
  ['/radar', 'radar'],
  ['/telechargements', 'downloads'],
  ['/reglages', 'settings'],
  ['/bilan', 'recap'],
  ['/mois', 'month'],
  ['/decouvertes', 'discoveries'],
  ['/mois/:month', 'month'],
  ['/import-spotify', 'spotify'],
  ['/file', 'queue'],
  ['/historique', 'history'],
  ['/sauvegarde', 'backup'],
  ['/fichiers', 'files'],
  ['/appareil', 'device'],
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
// Le navigateur ne dit pas s’il reste une page en avant. On tient donc un index dans l’état de
// l’historique : reculer le diminue, avancer le remonte, et `max` dit si l’avance est possible.
let index = 0;
let max = 0;

function stateIndex() {
  const state = history.state;
  return state && state.melos && typeof state.melos.i === 'number' ? state.melos.i : null;
}

function writeIndex() {
  history.replaceState({ ...(history.state || {}), melos: { i: index } }, '', location.href);
}

// Une entrée peut arriver par un lien <a href="#/…">, par l’adresse ou par un bouton du navigateur.
// Si elle ne porte pas d’index, elle a été créée après la courante : on l’adopte comme une avance.
function adopt() {
  const known = stateIndex();
  if (known === null) {
    index += 1;
    max = index;
    writeIndex();
  } else {
    index = known;
    max = Math.max(max, index);
  }
  syncHistory();
  onChange();
}

function syncHistory() {
  ui.set({ history: { index, max } });
}

export function navigate(path, { replace = false } = {}) {
  const target = '#' + path;
  if (location.hash === target) return;
  if (replace) {
    history.replaceState({ ...(history.state || {}), melos: { i: index } }, '', target);
  } else {
    index += 1;
    max = index;
    history.pushState({ melos: { i: index } }, '', target);
  }
  syncHistory();
  onChange();
}

export function back(fallback = '/') {
  if (index > 0) history.back();
  else navigate(fallback, { replace: true });
}

export function forward() {
  if (index < max) history.forward();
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
  const known = stateIndex();
  index = known === null ? 0 : known;
  max = index;
  writeIndex();
  window.addEventListener('popstate', () => adopt());
  window.addEventListener('hashchange', () => {
    // popstate suffit quand le navigateur l’envoie ; sinon on adopte ici, une seule fois.
    if (stateIndex() === null) adopt();
  });
  syncHistory();
  ui.set({ route: current });
}

export const link = (path) => '#' + path;
