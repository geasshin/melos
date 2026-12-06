// Petit magasin d’état observable + hook. Un magasin pour l’app (route, feuilles, toasts,
// téléchargements), un autre pour le lecteur (player.js).
import { useEffect, useReducer, useRef } from './h.js';

export function createStore(initial) {
  let state = initial;
  const subs = new Set();
  return {
    get: () => state,
    set(patch) {
      const next = typeof patch === 'function' ? patch(state) : patch;
      state = { ...state, ...next };
      subs.forEach((fn) => fn(state));
    },
    subscribe(fn) { subs.add(fn); return () => subs.delete(fn); },
  };
}

function shallowEqual(a, b) {
  if (Object.is(a, b)) return true;
  if (typeof a !== 'object' || typeof b !== 'object' || !a || !b) return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a); const kb = Object.keys(b);
  if (ka.length !== kb.length) return false;
  return ka.every((k) => Object.is(a[k], b[k]));
}

export function useStore(store, selector = (s) => s) {
  const [, force] = useReducer((x) => x + 1, 0);
  const sel = useRef(selector);
  sel.current = selector;
  const value = selector(store.get());
  const last = useRef(value);
  last.current = value;
  useEffect(() => {
    const check = (s) => {
      const v = sel.current(s);
      if (!shallowEqual(v, last.current)) force();
    };
    const unsubscribe = store.subscribe(check);
    // A change between the render and this subscription (a fast fetch on reload) would be lost otherwise.
    check(store.get());
    return unsubscribe;
  }, [store]);
  return value;
}

// L’état global de l’interface.
export const ui = createStore({
  route: { name: 'home', params: {}, path: '/' },
  sheet: null,          // { kind, props } : menu ou fenêtre
  toasts: [],           // [{ id, text, kind, action }]
  playerOpen: false,    // lecteur plein écran
  downloads: { items: [], active: 0, choice: 0, errors: 0 },
  libraryVersion: 0,    // incrémenté quand la bibliothèque change (téléchargement fini, import, suppression)
  playlists: [],        // pour la barre latérale et « Ajouter à une playlist »
  serverDown: false,
});

let toastSeq = 0;
export function toast(text, opts = {}) {
  const id = ++toastSeq;
  const item = { id, text, kind: opts.kind || 'info', action: opts.action || null };
  ui.set((s) => ({ toasts: [...s.toasts.slice(-2), item] }));
  setTimeout(() => ui.set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })), opts.duration || 3200);
  return id;
}
export function toastError(err) {
  const text = (err && err.message) || 'Une erreur est survenue.';
  // Un refus expliqué (« Version introuvable : l’original dure 3 min 08… ») se lit, il ne clignote pas.
  return toast(text, { kind: 'error', duration: text.length > 80 ? 9000 : 5000 });
}
export function bumpLibrary() { ui.set((s) => ({ libraryVersion: s.libraryVersion + 1 })); }
export function openSheet(kind, props = {}) { ui.set({ sheet: { kind, props } }); }
export function closeSheet() { ui.set({ sheet: null }); }
