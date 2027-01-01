// Petit magasin d’état observable + hook. Un magasin pour l’app (route, feuilles, toasts,
// téléchargements), un autre pour le lecteur (player.js).
import { useEffect, useReducer, useRef } from './h.js';
import { OFFLINE_MESSAGE } from './api.js';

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

const MIX_ART_KEY = 'melos-mix-art';
const MIX_ART_STYLES = new Set(['glass', 'ink', 'chrome', 'pixel', 'paint', 'classic']);
function initialMixArtStyle() {
  try {
    const v = localStorage.getItem(MIX_ART_KEY);
    return MIX_ART_STYLES.has(v) ? v : 'glass';
  } catch { return 'glass'; }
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
  mixArtStyle: initialMixArtStyle(),
});

export function setMixArtStyle(style) {
  const next = MIX_ART_STYLES.has(style) ? style : 'glass';
  try { localStorage.setItem(MIX_ART_KEY, next); } catch { /* stockage indisponible */ }
  if (ui.get().mixArtStyle !== next) ui.set({ mixArtStyle: next });
}

let toastSeq = 0;
// `sticky` : le toast reste jusqu’à un geste (son action, ou la croix quand `onClose` est donné).
// Il sert à ce qui attend une réponse, comme un travail interrompu, jamais à une confirmation.
export function toast(text, opts = {}) {
  const id = ++toastSeq;
  const item = { id, text, kind: opts.kind || 'info', action: opts.action || null, onClose: opts.onClose || null, sticky: !!opts.sticky };
  // Trois toasts au plus : le plus ancien part, mais jamais avant un toast qui attend un geste.
  ui.set((s) => {
    const list = [...s.toasts];
    if (list.length >= 3) { const i = list.findIndex((t) => !t.sticky); list.splice(i < 0 ? 0 : i, 1); }
    return { toasts: [...list, item] };
  });
  if (!opts.sticky) setTimeout(() => dismissToast(id), opts.duration || 3200);
  return id;
}
export function dismissToast(id) { ui.set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })); }
export function hasToast(id) { return ui.get().toasts.some((t) => t.id === id); }
// Réécrit un toast encore affiché ; `duration` le fait partir ensuite (un résultat après une attente).
export function updateToast(id, patch, duration) {
  ui.set((s) => ({ toasts: s.toasts.map((t) => (t.id === id ? { ...t, ...patch } : t)) }));
  if (duration) setTimeout(() => dismissToast(id), duration);
}
export function toastError(err) {
  const text = (err && err.message) || 'Une erreur est survenue.';
  // Le bandeau du haut dit déjà que le Mac ne répond pas : le répéter en bas n'apprend rien. Un
  // échec d'écriture garde sa phrase (« rien n'a été enregistré »), elle est différente et compte.
  if (err && err.code === 'offline' && text === OFFLINE_MESSAGE) return;
  // Un refus expliqué (« Version introuvable : l’original dure 3 min 08… ») se lit, il ne clignote pas.
  return toast(text, { kind: 'error', duration: text.length > 80 ? 9000 : 5000 });
}
export function bumpLibrary() { ui.set((s) => ({ libraryVersion: s.libraryVersion + 1 })); }

// Un menu ⋯ s’ouvre sur ce qui l’a appelé (H7) : le bouton touché, la ligne tenue au doigt, ou le
// pointeur d’un clic droit. On retient donc le dernier geste réel de l’utilisateur ; un clic simulé
// (le clic droit qui déclenche le ⋯ de sa zone, sheets.js) ne le remplace pas.
const MENUS = new Set(['track', 'menu']);
let gesture = null;
if (typeof window !== 'undefined') {
  const note = (e) => {
    if (!e.isTrusted) return;
    gesture = { type: e.type, target: e.target, x: e.clientX, y: e.clientY, at: Date.now(),
      keyboard: e.type === 'keydown' || (e.type === 'click' && e.detail === 0) };
  };
  for (const t of ['pointerdown', 'click', 'contextmenu', 'keydown']) window.addEventListener(t, note, true);
}
function anchorOf() {
  const g = gesture;
  if (!g || Date.now() - g.at > 1500 || !(g.target instanceof Element)) return null;
  const el = g.target.closest('button, a[href], [role="button"], .trow');
  // Un clic droit à la souris : le menu part du pointeur. Au clavier (touche menu), il n’y a pas de point.
  if (g.type === 'contextmenu' && (g.x || g.y)) return { el, x: g.x, y: g.y, keyboard: false };
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return { el, rect: { left: r.left, right: r.right, top: r.top, bottom: r.bottom }, keyboard: g.keyboard };
}

let sheetSeq = 0;
export function openSheet(kind, props = {}) {
  ui.set({ sheet: { kind, props, id: ++sheetSeq, anchor: MENUS.has(kind) ? anchorOf() : null } });
}
export function closeSheet() { ui.set({ sheet: null }); }
