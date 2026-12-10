// Panneau de droite (Mac, 900 px et plus) : paroles, file d’attente, fiche du morceau en cours, et,
// à partir de 1 100 px, un album, une playlist ou un mix (H3, accueil du 10 décembre 2026). Un seul
// contenu à la fois, refermable, et l’état survit à la navigation : la page centrale change, le panneau
// reste. Une playlist tenue par le panneau reçoit les titres qu’on y dépose depuis la page centrale
// (H2). Une carte glissée vers la droite l’ouvre, même fermé ; une ligne de titre glissée vers le
// panneau y ouvre ses paroles, sans cesser de pouvoir se déposer dans une playlist (H5). Sur iPhone,
// les mêmes entrées ouvrent la feuille des paroles ou la page de la file ; un album, une playlist ou un
// mix s’ouvrent en page.
import { html, useState, useEffect, useRef } from './h.js';
import { Icon } from './icons.js';
import { ui, useStore, createStore, openSheet, toastError, bumpLibrary } from './store.js';
import { playerStore } from './player.js';
import * as player from './player.js';
import { useApi, Cover, Artwork, ErrorNotice, RowArt, Loader, TrackRow, PlayButton, AlbumRow } from './ui.js';
import { keepTrack, waitForJob } from './views/deezer-album.js';
import { useMixPlayer, MixEntries } from './views/mix.js';
import { link, navigate } from './router.js';
import { fmtTime, fmtTotal, plural } from './fmt.js';
import { addToPlaylist, trackMenu } from './actions.js';

const WIDE = '(min-width: 900px)';
// Un album ou une playlist dans le panneau demande la place de deux pages : en dessous, ils s’ouvrent
// en page, comme avant.
const PAGE_WIDE = '(min-width: 1100px)';
const KEY = 'melos-panel';
const KINDS = ['lyrics', 'queue', 'track', 'album', 'playlist', 'mix', 'custom-mix'];
// Les pages que le panneau sait tenir ; `custom-mix` est un mix personnel (#/mes-mix/<id>).
const PAGES = ['album', 'playlist', 'mix', 'custom-mix'];
const TITLES = { lyrics: 'Paroles', queue: 'File d’attente', track: 'Morceau', album: 'Album', playlist: 'Playlist',
  mix: 'Mix', 'custom-mix': 'Mix' };
// Au-delà, la file se lit en entier sur sa page (/file) : le panneau en montre le début.
const QUEUE_LIMIT = 50;
// Le type des données d’un titre qu’on glisse : rien d’autre (un lien, un fichier, du texte) n’entre.
export const TRACK_TYPE = 'application/x-melos-track';
// Le type des données d’une carte glissée vers le panneau (H4) : album, playlist, mix, ou titre, qui y
// ouvre ses paroles.
export const PAGE_TYPE = 'application/x-melos-page';

function saved() {
  try {
    const kind = localStorage.getItem(KEY);
    if (!KINDS.includes(kind)) return { kind: null, id: null };
    if (!PAGES.includes(kind)) return { kind, id: null };
    const id = Number(localStorage.getItem(KEY + '-id'));
    return id > 0 ? { kind, id } : { kind: null, id: null };
  } catch { return { kind: null, id: null }; }
}

// kind : contenu ouvert (null = fermé). track : paroles d’un titre précis, ouvertes depuis son menu ;
// null, les paroles suivent ce qui joue. id : l’album ou la playlist tenus par le panneau. target : la
// playlist qui accepte un dépôt ({id, name}), posée quand ses données sont là et qu’elle est modifiable.
// drag : le titre qu’on glisse ; over : il survole le panneau. fresh : le titre qui vient d’arriver.
// page : la carte d’album ou de playlist qu’on glisse vers le panneau (H4) ; pageOver : elle le survole.
const start0 = saved();
// pageNear : la carte approche du bord droit alors que le panneau est fermé, sa place s’allume.
export const panelStore = createStore({ kind: start0.kind, id: start0.id, track: null, target: null, drag: null, over: false, fresh: null, page: null, pageOver: false, pageNear: false });
let trigger = null;

function persist(kind, id = null) {
  try {
    if (kind) localStorage.setItem(KEY, kind); else localStorage.removeItem(KEY);
    if (kind && id) localStorage.setItem(KEY + '-id', String(id)); else localStorage.removeItem(KEY + '-id');
  } catch { /* navigation privée */ }
}

export const isWide = () => window.matchMedia(WIDE).matches;
export const isPageWide = () => window.matchMedia(PAGE_WIDE).matches;

function useMedia(query) {
  const [on, setOn] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const change = () => setOn(mq.matches);
    mq.addEventListener('change', change);
    change();
    return () => mq.removeEventListener('change', change);
  }, [query]);
  return on;
}

export function useWide() { return useMedia(WIDE); }
export function usePageWide() { return useMedia(PAGE_WIDE); }

// Au clavier (Entrée, Espace : `detail` vaut 0), le focus entre dans le panneau ; à la souris, il
// reste sur le bouton, qui ne s’allume pas d’un anneau qu’on n’a pas demandé.
function focusPanelSoon() {
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const box = document.querySelector('.panel');
    if (box) box.focus({ preventScroll: true });
  }));
}

export function openPanel(kind, { track = null, id = null, from = null, keyboard = false } = {}) {
  trigger = from || null;
  if (!from) {
    // Ouvert depuis un menu : la feuille rend le focus à son déclencheur en se fermant, c’est lui
    // qui le récupérera quand le panneau se fermera à son tour.
    setTimeout(() => {
      const el = document.activeElement;
      if (!trigger && el && el !== document.body && !el.closest('.panel')) trigger = el;
    }, 0);
  }
  const s = panelStore.get();
  const same = s.kind === kind && s.id === id;
  panelStore.set({ kind, track, id, target: same ? s.target : null });
  persist(kind, id);
  if (keyboard) focusPanelSoon();
}

export function closePanel({ restoreFocus = false } = {}) {
  const { kind } = panelStore.get();
  if (!kind) return;
  panelStore.set({ kind: null, track: null, id: null, target: null });
  persist(null);
  if (restoreFocus) {
    const alive = trigger && trigger.isConnected && trigger.offsetParent !== null;
    const el = alive ? trigger : document.querySelector(`[data-panel="${kind}"]`);
    if (el) el.focus({ preventScroll: true });
  }
  trigger = null;
}

// ------------------------------------------------------------------ une page dans le panneau (H3)
const PATHS = { album: '/album/', playlist: '/playlist/', mix: '/mix/', 'custom-mix': '/mes-mix/' };
const pageHref = (type, id) => PATHS[type] + id;

// Un album, une playlist ou un mix dans le panneau ; sous 1 100 px, la page s’ouvre au centre comme avant.
export function openPage(type, id, opts = {}) {
  if (!PAGES.includes(type) || !(id > 0)) return;
  if (!isPageWide()) { navigate(pageHref(type, id)); return; }
  ui.set({ playerOpen: false });
  openPanel(type, { id: Number(id), ...opts });
}

// L’entrée de menu, pour une vue qui veut la proposer dans son ⋯ (album, playlist, mix personnel).
export function panelMenuItem(type, id) {
  return isPageWide() ? { group: 'go', icon: 'chevron-right', label: 'Ouvrir dans le panneau', onClick: () => openPage(type, id) } : null;
}

// Un lien vers une page que le panneau sait tenir : carte, ligne de la barre latérale, colonne album
// d’une ligne de titre.
const PAGE_LINK = /^#\/(album|playlist|mix|mes-mix)\/(\d+)$/;
export function pageOfHref(href) {
  const m = String(href || '').match(PAGE_LINK);
  return m ? { type: m[1] === 'mes-mix' ? 'custom-mix' : m[1], id: Number(m[2]) } : null;
}
function pageOfLink(a) {
  return a ? pageOfHref(a.getAttribute('href')) : null;
}
function linkName(a) {
  const el = a.querySelector('.t, .ellipsis') || a;
  return (el.textContent || '').trim();
}
function pageMenu(p) {
  openSheet('menu', { title: p.name || TITLES[p.type], items: [
    { group: 'go', icon: 'chevron-right', label: 'Ouvrir dans le panneau', onClick: () => openPage(p.type, p.id) },
    { group: 'go', icon: 'expand', label: 'Ouvrir la page', onClick: () => navigate(pageHref(p.type, p.id)) },
  ] });
}

// Gestes sur la coque entière, posés une fois : clic droit sur un lien d’album, de playlist ou de mix
// ouvre le choix ; ⌥-clic et ⌥-Entrée l’ouvrent directement dans le panneau. L’en-tête de la page, lui, ouvre
// son propre ⋯ (sheets.js), où « Ouvrir dans le panneau » figure aussi (panelMenuItem).
function usePageGestures() {
  useEffect(() => {
    const outside = (el) => !el.closest('.panel, .sheet, .scrim, .pop');
    const onMenu = (e) => {
      if (!isPageWide() || !(e.target instanceof Element) || !outside(e.target)) return;
      // Une ligne de titre a son propre menu (ui.js, TrackRow) : son nom d’album ne le lui vole pas.
      // L’album s’ouvre dans le panneau par ⌥-clic sur ce nom, ou par « Aller à l’album ».
      if (e.target.closest('.trow')) return;
      const a = e.target.closest('a[href]');
      const fromLink = a && pageOfLink(a);
      if (!fromLink) return;
      const p = { ...fromLink, name: linkName(a) };
      e.preventDefault();
      e.stopPropagation();
      pageMenu(p);
    };
    const direct = (e) => {
      if (!e.altKey || !isPageWide() || !(e.target instanceof Element) || !outside(e.target)) return false;
      const p = pageOfLink(e.target.closest('a[href]'));
      if (!p) return false;
      e.preventDefault();
      e.stopPropagation();
      openPage(p.type, p.id, { from: e.target.closest('a[href]'), keyboard: e.detail === 0 });
      return true;
    };
    const onClick = (e) => { direct(e); };
    const onKey = (e) => { if (e.key === 'Enter') direct(e); };
    document.addEventListener('contextmenu', onMenu, true);
    document.addEventListener('click', onClick, true);
    document.addEventListener('keydown', onKey, true);
    return () => {
      document.removeEventListener('contextmenu', onMenu, true);
      document.removeEventListener('click', onClick, true);
      document.removeEventListener('keydown', onKey, true);
    };
  }, []);
}

// ------------------------------------------------------------------ glisser un titre (H2, H4, H5)
// Une ligne de titre se glisse quand une playlist peut la recevoir — celle que le panneau tient, ou
// n’importe quelle playlist de la barre latérale (H4) — et, à partir de 1 100 px, vers le panneau,
// qui ouvre alors les paroles du titre (H5). Un seul geste porte les deux types de données : chaque
// cible lit celui qu’elle attend. Sur iPhone il n’y a ni panneau ni barre latérale, et le glisser
// HTML ne doit pas toucher au défilement : le geste ne s’arme pas.
export function useTrackDrag(track, enabled = true) {
  const wide = useWide();
  const pageWide = usePageWide();
  const target = useStore(panelStore, (s) => !!s.target);
  const sidebar = useStore(ui, (s) => (s.playlists || []).some((p) => p.kind === 'user'));
  const playlist = wide && (target || sidebar);
  if (!enabled || !track || !track.id || (!playlist && !pageWide)) return {};
  return { draggable: 'true', onDragStart: (e) => dragTrack(e, track, { playlist, panel: pageWide }), onDragEnd: endDrag };
}

let ghost = null;
function makeGhost(e, label) {
  // L’image qui suit le pointeur : une étiquette au nom de l’objet, pas la ligne entière.
  ghost = document.createElement('div');
  ghost.className = 'drag-ghost';
  ghost.textContent = label || '';
  // Posée sous le pointeur, derrière la page : WebKit ne photographie pas un élément hors de l’écran.
  ghost.style.left = `${e.clientX - 14}px`;
  ghost.style.top = `${e.clientY - 18}px`;
  document.body.appendChild(ghost);
  try { e.dataTransfer.setDragImage(ghost, 14, 18); } catch { /* image par défaut */ }
}
function clearGhost() { if (ghost) { ghost.remove(); ghost = null; } }

export function dragTrack(e, track, { playlist = true, panel = true } = {}) {
  // Une ligne du panneau ne se dépose pas dans sa propre playlist.
  if (e.currentTarget.closest('.panel')) { e.preventDefault(); return; }
  e.dataTransfer.effectAllowed = 'copy';
  // Les deux types dans le même geste : le premier pour une playlist (barre latérale, panneau), le
  // second pour le panneau, qui ouvre les paroles du titre.
  e.dataTransfer.setData(TRACK_TYPE, JSON.stringify({ id: track.id }));
  if (panel) e.dataTransfer.setData(PAGE_TYPE, JSON.stringify({ type: 'track', id: track.id, track }));
  // Une playlist du panneau qui peut recevoir ce titre passe avant l’ouverture : le panneau n’allume
  // alors que sa zone de dépôt, pas sa place de page.
  const takes = !!panelStore.get().target;
  makeGhost(e, track.title);
  // Le panneau change d’état au tour suivant : modifier la page pendant dragstart peut annuler le geste.
  setTimeout(() => {
    clearGhost();
    panelStore.set({
      drag: playlist ? { id: track.id } : null, over: false,
      page: panel && !takes ? { type: 'track', id: track.id } : null, pageOver: false,
    });
  }, 0);
}

export function endDrag() {
  clearGhost();
  panelStore.set({ drag: null, over: false, page: null, pageOver: false, pageNear: false });
}

// ------------------------------------------------------------------ glisser une carte (H4)
// Une carte d’album, de playlist, de mix ou de titre se glisse vers le panneau à partir de 1 100 px,
// qu’il soit ouvert ou fermé : fermé, sa place s’allume à droite le temps du geste. En dessous de
// 1 100 px il n’y a pas de place pour une page, le geste ne s’arme pas et la carte garde son clic.
// Un titre (`track`, l’objet entier) ouvre ses paroles, comme « Ouvrir dans le panneau » de son menu.
export function usePageDrag(type, id, track = null) {
  const pageWide = usePageWide();
  const ok = type === 'track' ? !!(track && track.id) : PAGES.includes(type) && id > 0;
  if (!pageWide || !ok) return {};
  return { draggable: 'true', onDragStart: (e) => dragPage(e, type, Number(id), track), onDragEnd: endPageDrag };
}

export function dragPage(e, type, id, track = null) {
  e.dataTransfer.effectAllowed = 'copy';
  e.dataTransfer.setData(PAGE_TYPE, JSON.stringify(type === 'track' ? { type, id, track } : { type, id }));
  const label = e.currentTarget.querySelector('.t, .ellipsis');
  makeGhost(e, label ? label.textContent.trim() : '');
  setTimeout(() => {
    clearGhost();
    panelStore.set({ page: { type, id }, pageOver: false });
  }, 0);
}

// Ce qu’une carte ouvre dans le panneau : sa page, ou les paroles d’un titre.
export function openInPanel(p, opts = {}) {
  if (!p) return;
  if (p.type === 'track') { if (p.track && p.track.id) showLyrics(p.track); return; }
  openPage(p.type, Number(p.id), opts);
}

export function endPageDrag() {
  clearGhost();
  panelStore.set({ page: null, pageOver: false, pageNear: false });
}

// La place du panneau fermé s’allume quand la carte approche du bord droit : à moins de la largeur du
// panneau et d’une marge, comptées depuis le bord de la fenêtre.
const NEAR_MARGIN = 160;
function nearRightEdge(x) {
  const w = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--panel-w')) || 360;
  return x >= window.innerWidth - w - NEAR_MARGIN;
}

// Ajoute un titre à la playlist du panneau : le dépôt et l’entrée de menu passent par là.
export async function addToPanelPlaylist(trackId) {
  const { target } = panelStore.get();
  if (!target || !trackId) return null;
  const res = await addToPlaylist(target.id, [trackId], target.name);
  if (res) panelStore.set({ fresh: Number(trackId) });
  return res;
}

const carries = (e) => !!e.dataTransfer && [...e.dataTransfer.types].includes(TRACK_TYPE);
const pageCarries = (e) => !!e.dataTransfer && [...e.dataTransfer.types].includes(PAGE_TYPE);

// Les icônes de la barre : un clic ouvre le panneau sur leur contenu, un second le referme.
export function togglePanel(kind, e) {
  if (panelStore.get().kind === kind) { closePanel(); return; }
  openPanel(kind, { from: e && e.currentTarget, keyboard: !!e && e.detail === 0 });
}

// Paroles d’un titre : le panneau sur Mac, la feuille sur iPhone.
export function showLyrics(track = null, e = null) {
  const cur = player.current();
  if (isWide()) {
    ui.set({ playerOpen: false });
    const pin = track && (!cur || track.id !== cur.id) ? track : null;
    openPanel('lyrics', { track: pin, from: e && e.currentTarget, keyboard: !!e && e.detail === 0 });
  } else {
    const t = track || cur;
    if (t && t.id) openSheet('lyrics', { track: t });
  }
}

// La file : le panneau sur Mac, sa page sur iPhone. Dans les deux cas, la lecture plein écran se
// referme : elle couvrirait la page ou le panneau qu’on vient d’ouvrir.
export function showQueue(e = null) {
  ui.set({ playerOpen: false });
  if (isWide()) openPanel('queue', { from: e && e.currentTarget, keyboard: !!e && e.detail === 0 });
  else navigate('/file');
}

export function contextHref(c) {
  if (!c || !c.type) return null;
  const map = { album: '/album/', artist: '/artiste/', playlist: '/playlist/', mix: '/mix/', 'custom-mix': '/mes-mix/' };
  if (map[c.type] && c.id) return map[c.type] + c.id;
  if (c.type === 'liked') return '/likes';
  if (c.type === 'radar') return '/radar';
  if (c.type === 'library') return '/bibliotheque';
  return null;
}

// ------------------------------------------------------------------ paroles (panneau et feuille)
const reduceMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

export function LyricsBody({ track }) {
  const { data, error, loading, reload } = useApi(`/api/tracks/${track.id}/lyrics`, { watchLibrary: false });
  const isCurrent = useStore(playerStore, (s) => (s.queue[s.index] || {}).id === track.id);
  const position = useStore(playerStore, (s) => (isCurrent ? s.position : 0));
  const list = useRef(null);
  const userScroll = useRef(0);
  const lines = (data && data.synced) || [];
  const current = lines.reduce((acc, line, i) => (isCurrent && line.time <= position + 0.3 ? i : acc), -1);
  useEffect(() => {
    const box = list.current;
    if (!box || current < 0) return;
    // Une lecture à la main suspend le suivi quelques secondes : le texte ne se dérobe pas sous les yeux.
    if (Date.now() - userScroll.current < 4000) return;
    const el = box.children[current];
    if (!el) return;
    box.scrollTo({ top: Math.max(0, el.offsetTop - box.clientHeight / 2 + el.clientHeight / 2), behavior: reduceMotion() ? 'auto' : 'smooth' });
  }, [current]);
  const held = () => { userScroll.current = Date.now(); };
  if (loading && !data) return html`<${Loader} text="Recherche des paroles…" />`;
  // Un 404 dit « ce morceau n’a pas de paroles », pas « ce lien ne mène plus à rien » : la fiche du
  // morceau est là, c’est le texte qui manque. Le dire avec les mots du panneau, pas ceux du routeur.
  if (error && error.status === 404) return html`<p class="lyr-note">Aucune parole pour ce morceau.</p>`;
  if (error) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  if (!data) return null;
  if (data.instrumental) return html`<p class="lyr-note">Morceau instrumental, pas de paroles à afficher.</p>`;
  if (lines.length) {
    return html`<div class="lyr" ref=${list} aria-live=${isCurrent ? 'off' : 'polite'} onWheel=${held} onTouchMove=${held}>
      ${lines.map((line, i) => (isCurrent
        ? html`<button type="button" class=${'lyr-line' + (i === current ? ' on' : '')} key=${i} aria-current=${i === current ? 'true' : undefined}
            onClick=${() => { userScroll.current = 0; player.seek(line.time); }}>${line.text || '·'}</button>`
        : html`<p class="lyr-line" key=${i}>${line.text || '·'}</p>`))}
    </div>`;
  }
  if (data.plain) return html`<div class="lyr"><p class="lyr-line on lyr-plain">${data.plain}</p></div>`;
  return html`<p class="lyr-note">Aucune parole pour ce morceau.</p>`;
}

// ------------------------------------------------------------------ file d’attente
// D1 : la poignée réordonne la file. Au doigt ou à la souris, on la tient et on glisse : la ligne suit,
// les autres s’écartent, et le lâcher décide la place. Au clavier, les flèches haut et bas sur la
// poignée déplacent d’un cran. La croix retire. « Lire ensuite » (menu ⋯ d’un titre) insère.
// La page d’une playlist reprend exactement ce geste (H4) : les deux endroits partagent ces deux
// fonctions.
export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export const scroller = (el) => {
  for (let n = el && el.parentElement; n; n = n.parentElement) {
    const o = getComputedStyle(n).overflowY;
    if ((o === 'auto' || o === 'scroll') && n.scrollHeight > n.clientHeight) return n;
  }
  return document.scrollingElement;
};

// Les clés suivent le morceau et son rang parmi ses doublons, pas sa position : la ligne déplacée garde
// son nœud, donc la poignée garde le focus après un déplacement au clavier.
function rowKeys(tracks) {
  const seen = new Map();
  return tracks.map((t) => { const n = (seen.get(t.id) || 0) + 1; seen.set(t.id, n); return `${t.id}#${n}`; });
}

export function QueueList({ limit }) {
  const { queue, index } = useStore(playerStore, (st) => ({ queue: st.queue, index: st.index }));
  const [drag, setDrag] = useState(null);   // { from, dy, h }
  const ref = useRef(null);
  const upcoming = queue.slice(index + 1, limit ? index + 1 + limit : undefined);
  if (!upcoming.length) return html`<p class="muted queue-none">Rien à suivre. Lance un album, une playlist ou un mix.</p>`;
  const first = index + 1;
  const last = index + upcoming.length;
  const keys = rowKeys(upcoming);
  const target = drag ? clamp(drag.from + Math.round(drag.dy / drag.h), first, last) : -1;

  const start = (e, i) => {
    if (e.button > 0) return;
    e.preventDefault();
    const row = e.currentTarget.closest('.trow');
    const box = scroller(row);
    const s = { from: i, y0: e.clientY, top0: box.scrollTop, h: row.getBoundingClientRect().height, box, dy: 0 };
    ref.current = s;
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* pointeur déjà relâché */ }
    setDrag({ from: i, dy: 0, h: s.h });
  };
  const moveTo = (e) => {
    const s = ref.current;
    if (!s) return;
    // Près d’un bord de la zone qui défile, elle défile : une longue file se traverse d’un seul geste.
    const r = s.box === document.scrollingElement ? { top: 0, bottom: innerHeight } : s.box.getBoundingClientRect();
    if (e.clientY < r.top + 56) s.box.scrollTop -= 12;
    else if (e.clientY > r.bottom - 56) s.box.scrollTop += 12;
    s.dy = e.clientY - s.y0 + (s.box.scrollTop - s.top0);
    setDrag({ from: s.from, dy: s.dy, h: s.h });
  };
  const end = (commit) => {
    const s = ref.current;
    ref.current = null;
    setDrag(null);
    if (!s || !commit) return;
    const to = clamp(s.from + Math.round(s.dy / s.h), first, last);
    if (to !== s.from) player.move(s.from, to);
  };
  const key = (e, i, rowKey) => {
    const to = e.key === 'ArrowUp' ? i - 1 : e.key === 'ArrowDown' ? i + 1 : null;
    if (to === null) return;
    e.preventDefault();
    if (to < first || to > last) return;
    const list = e.currentTarget.closest('.queue-list');
    player.move(i, to);
    // Déplacer un nœud lui retire le focus : on le rend à la poignée de la même ligne.
    requestAnimationFrame(() => { const g = list && list.querySelector(`[data-key="${rowKey}"] .grip`); if (g) g.focus(); });
  };
  const shift = (i) => {
    if (!drag) return null;
    if (i === drag.from) return `transform: translateY(${drag.dy}px)`;
    if (drag.from < target && i > drag.from && i <= target) return `transform: translateY(${-drag.h}px)`;
    if (drag.from > target && i >= target && i < drag.from) return `transform: translateY(${drag.h}px)`;
    return null;
  };

  return html`<div class=${'tracks queue-list' + (drag ? ' dragging' : '')}>${upcoming.map((t, k) => {
    const i = first + k;
    return html`<div class=${'trow' + (drag && drag.from === i ? ' lifted' : '')} key=${keys[k]} data-key=${keys[k]} role="button" tabindex="0" style=${shift(i)}
        onClick=${() => { if (!drag) player.jump(i); }} onKeyDown=${(e) => { if (e.key === 'Enter') player.jump(i); }}
        onContextMenu=${(e) => { e.preventDefault(); trackMenu(t, { queueIndex: i }); }}>
      <${RowArt} track=${t} />
      <div class="txt"><div class="t">${t.title}</div><div class="s"><span class="ellipsis">${t.artist_credit || t.artist}</span></div></div>
      <div class="end">
        <button class="icon-btn" aria-label=${`Retirer ${t.title} de la file`} onClick=${(e) => { e.stopPropagation(); player.removeAt(i); }}><${Icon} name="close" /></button>
        <button class="icon-btn grip" aria-label=${`Déplacer ${t.title}, flèches haut et bas`}
          onClick=${(e) => e.stopPropagation()} onKeyDown=${(e) => { e.stopPropagation(); key(e, i, keys[k]); }}
          onPointerDown=${(e) => start(e, i)} onPointerMove=${moveTo}
          onPointerUp=${() => end(true)} onPointerCancel=${() => end(false)} onLostPointerCapture=${() => { if (ref.current) end(true); }}><${Icon} name="grip" /></button>
      </div>
    </div>`;
  })}</div>`;
}

function QueuePane() {
  const s = useStore(playerStore, (st) => ({ queue: st.queue, index: st.index, playing: st.playing, context: st.context }));
  const cur = s.queue[s.index];
  if (!cur) return html`<p class="panel-note">Rien en lecture.</p>`;
  const upcoming = Math.max(0, s.queue.length - s.index - 1);
  const ctx = s.context && s.context.name ? s.context : null;
  const href = contextHref(ctx);
  return html`<div class="panel-scroll">
    ${ctx && html`<div class="panel-from">
      <small>Depuis</small>
      ${href ? html`<a href=${link(href)}><span class="ellipsis">${ctx.name}</span></a>`
        : html`<span><span class="ellipsis">${ctx.name}</span></span>`}
    </div>`}
    <div class="panel-sec"><h3>En cours</h3></div>
    <div class="trow playing" role="button" tabindex="0" onClick=${player.toggle} onKeyDown=${(e) => { if (e.key === 'Enter') player.toggle(); }}
      onContextMenu=${(e) => { e.preventDefault(); trackMenu(cur); }} aria-label=${`${s.playing ? 'Mettre en pause' : 'Reprendre'} ${cur.title}`}>
      <${RowArt} track=${cur} playing=${s.playing} />
      <div class="txt"><div class="t">${cur.title}</div><div class="s"><span class="ellipsis">${cur.artist_credit || cur.artist}</span></div></div>
      <div class="end"><span class="dur">${fmtTime(cur.duration)}</span></div>
    </div>
    <div class="panel-sec"><h3>À suivre</h3><span class="muted">${plural(upcoming, 'titre', 'titres')}</span></div>
    <${QueueList} limit=${QUEUE_LIMIT} />
    ${upcoming > QUEUE_LIMIT && html`<a class="btn btn-sm btn-secondary panel-more" href=${link('/file')}>Toute la file</a>`}
  </div>`;
}

// ------------------------------------------------------------------ fiche du morceau
function TrackPane({ track }) {
  if (!track) return html`<p class="panel-note">Rien en lecture.</p>`;
  return html`<div class="panel-scroll panel-track">
    <${Cover} src=${track.cover} title=${track.album || track.title} seed=${track.album || track.artist} class="pt-art" eager />
    <div class="pt-meta">
      <div class="pt-title">${track.title}</div>
      <div class="pt-line">${track.artist_id
        ? html`<a href=${link('/artiste/' + track.artist_id)}><${Icon} name="user" /><span class="ellipsis">${track.artist_credit || track.artist}</span></a>`
        : html`<span><${Icon} name="user" /><span class="ellipsis">${track.artist_credit || track.artist}</span></span>`}</div>
      ${track.album && html`<div class="pt-line">${track.album_id
        ? html`<a href=${link('/album/' + track.album_id)}><${Icon} name="disc" /><span class="ellipsis">${track.album}</span></a>`
        : html`<span><${Icon} name="disc" /><span class="ellipsis">${track.album}</span></span>`}</div>`}
    </div>
  </div>`;
}

// ------------------------------------------------------------------ album et playlist (H3)
// En-tête compact d’une page tenue par le panneau : image, nom, détails, lecture, et la page entière.
function PageHead({ type, id, art, name, meta, playing, onPlay, playLabel }) {
  const here = useStore(ui, (s) => (s.route && s.route.path) === pageHref(type, id));
  const full = () => { closePanel(); navigate(pageHref(type, id)); };
  return html`<div class="pp-head">
    <div class="pp-art">${art}</div>
    <div class="pp-info">
      <h3 class="pp-name">${name}</h3>
      <div class="pp-meta">${meta}</div>
      <div class="pp-actions">
        <${PlayButton} playing=${playing} label=${playing ? 'Pause' : playLabel} onClick=${onPlay} />
        ${!here && html`<button class="btn btn-sm btn-secondary" onClick=${full}>Ouvrir la page</button>`}
      </div>
    </div>
  </div>`;
}

function PaneError({ error, reload, what }) {
  if (error.status === 404) return html`<p class="panel-note">${what} n’existe plus.</p>`;
  return html`<div class="panel-note"><${ErrorNotice} error=${error} retry=${reload} /></div>`;
}

// Un mix du jour dans le panneau : les mêmes lignes que sa page (titres et découvertes), la lecture
// partagée avec elle (views/mix.js), un en-tête compact.
function MixPane({ id }) {
  const { data, error, loading, reload } = useApi(`/api/mixes/${id}`);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  const m = useMixPlayer(data);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${PaneError} error=${error} reload=${reload} what="Ce mix" />`;
  const { mix } = m;
  const isThis = ctx.c && ctx.c.type === 'mix' && ctx.c.id === mix.id;
  return html`<div class="panel-scroll panel-page">
    <${PageHead} type="mix" id=${mix.id} name=${mix.name}
      art=${html`<${Artwork} covers=${mix.covers} name=${mix.name} />`}
      meta=${[mix.subtitle, plural(m.entries.length, 'titre', 'titres')].filter(Boolean).join(' · ')}
      playing=${isThis && ctx.playing} playLabel="Lire le mix"
      onPlay=${() => (isThis ? player.toggle() : m.entries.length && m.playFrom(0))} />
    ${m.entries.length ? html`<${MixEntries} m=${m} showAlbum=${false} noDrag=${true} />`
      : html`<p class="panel-note">Mix vide.</p>`}
  </div>`;
}

// Un mix personnel dans le panneau : ses titres aimés du jour, comme sur sa page.
function CustomMixPane({ id }) {
  const { data, error, loading, reload } = useApi(`/api/custom-mixes/${id}`);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${PaneError} error=${error} reload=${reload} what="Ce mix" />`;
  const { mix } = data;
  const tracks = data.tracks.filter((t) => !t.away);
  const context = { type: 'custom-mix', id: mix.id, name: mix.name };
  const isThis = ctx.c && ctx.c.type === 'custom-mix' && ctx.c.id === mix.id;
  const artists = (mix.artists || []).slice(0, 3).map((a) => a.name).join(', ');
  return html`<div class="panel-scroll panel-page">
    <${PageHead} type="custom-mix" id=${mix.id} name=${mix.name}
      art=${html`<${Artwork} image=${mix.image} pictures=${mix.pictures} covers=${mix.covers} name=${mix.name} />`}
      meta=${[artists, plural(data.tracks.length, 'titre', 'titres')].filter(Boolean).join(' · ')}
      playing=${isThis && ctx.playing} playLabel="Lire le mix"
      onPlay=${() => (isThis ? player.toggle() : tracks.length && player.playList(tracks, 0, context))} />
    ${data.tracks.length
      ? html`<div class="tracks">${data.tracks.map((t, i) => html`<${TrackRow} key=${t.id + ':' + i} track=${t} list=${tracks} index=${Math.max(0, tracks.indexOf(t))}
          context=${context} showAlbum=${false} noDrag=${true} />`)}</div>`
      : html`<p class="panel-note">Rien à écouter pour l’instant.</p>`}
  </div>`;
}

function PlaylistPane({ id }) {
  const { data, error, loading, reload } = useApi(`/api/playlists/${id}`);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  const { drag, over, fresh } = useStore(panelStore, (s) => ({ drag: s.drag, over: s.over, fresh: s.fresh }));
  const pl = data && data.playlist;
  const accepts = !!(pl && pl.editable && pl.kind !== 'radar');
  // La playlist accepte un dépôt dès que ses données sont là ; plus rien quand elle quitte le panneau.
  useEffect(() => {
    panelStore.set({ target: accepts ? { id: pl.id, name: pl.name } : null });
  }, [accepts, pl && pl.id, pl && pl.name]);
  useEffect(() => () => panelStore.set({ target: null, drag: null, over: false }), []);
  // Le titre qui vient d’arriver se montre : la liste défile jusqu’à lui et la ligne s’allume un instant.
  useEffect(() => {
    if (!fresh || !data || !data.tracks.some((t) => t.id === fresh)) return undefined;
    const el = document.querySelector(`.panel [data-track="${fresh}"]`);
    if (el) {
      el.scrollIntoView({ block: 'nearest', behavior: reduceMotion() ? 'auto' : 'smooth' });
      el.classList.add('fresh');
    }
    const t = setTimeout(() => { if (el) el.classList.remove('fresh'); panelStore.set({ fresh: null }); }, 1600);
    return () => { clearTimeout(t); if (el) el.classList.remove('fresh'); };
  }, [fresh, data]);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${PaneError} error=${error} reload=${reload} what="Cette playlist" />`;
  const { playlist, tracks } = data;
  const radar = playlist.kind === 'radar';
  const context = { type: radar ? 'radar' : 'playlist', id: playlist.id, name: playlist.name };
  const isThis = ctx.c && ctx.c.type === context.type && ctx.c.id === playlist.id;
  return html`<div class="panel-scroll panel-page">
      <${PageHead} type="playlist" id=${playlist.id} name=${playlist.name}
        art=${html`<${Artwork} image=${playlist.image} covers=${playlist.covers} name=${playlist.name} />`}
        meta=${`${plural(playlist.track_count, 'titre', 'titres')}${playlist.duration ? ' · ' + fmtTotal(playlist.duration) : ''}`}
        playing=${isThis && ctx.playing} playLabel="Lire la playlist"
        onPlay=${() => (isThis ? player.toggle() : tracks.length && player.playList(tracks, 0, context))} />
      ${tracks.length
        ? html`<div class="tracks">${tracks.map((t, i) => html`<${TrackRow} key=${t.id + ':' + i} track=${t} list=${tracks} index=${i}
            context=${context} showAlbum=${false} menu=${{ playlistId: playlist.id, playlistEditable: playlist.editable }} noDrag=${true} />`)}</div>`
        : html`<p class="panel-note">Playlist vide.</p>`}
    </div>
    ${accepts && html`<div class=${'pp-drop' + (drag ? ' on' : '') + (drag && over ? ' over' : '')} aria-hidden="true">
      <${Icon} name="plus" /><span>Déposer pour ajouter</span></div>`}`;
}

// L’album dans le panneau reprend la ligne de la page d’album (ui.js, AlbumRow) : mêmes cases, même
// sous-titre, même hauteur. Une piste absente se joue d’un appui (téléchargée puis jouée) ou se garde
// d’un cœur ; constatée introuvable, elle se grise.
function AlbumPane({ id }) {
  const { data, error, loading, reload } = useApi(`/api/albums/${id}/tracklist`);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing, current: s.queue[s.index] || null }));
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${PaneError} error=${error} reload=${reload} what="Cet album" />`;
  const { album, rows } = data;
  const present = rows.filter((r) => r.track && !r.away).map((r) => r.track);
  const context = { type: 'album', id: album.id, name: album.title };
  const isThis = ctx.c && ctx.c.type === 'album' && ctx.c.id === album.id;
  const playTrack = (track) => {
    player.playList(present, Math.max(0, present.findIndex((t) => t.id === track.id)), context, { chosen: true });
  };
  const playMissing = async (row) => {
    try {
      await player.downloadAndPlay({
        title: row.title, artist: album.artist, album: album.title, duration: row.duration,
        isrc: row.isrc || null, thumbnail_raw: album.cover_raw || null,
        track_no: row.position, disc_no: row.disc || 1, like: false,
      }, { context });
      reload();
    } catch (err) {
      toastError(err);
      if (/Version introuvable/.test(err.message || '')) reload();
    }
  };
  const likeMissing = async (row) => {
    try {
      const job = await keepTrack({ title: row.title, artist: album.artist, album: album.title, duration: row.duration,
        isrc: row.isrc || null, thumbnail_raw: album.cover_raw || null });
      waitForJob(job.id).then(() => { bumpLibrary(); reload(); });
      return true;
    } catch (err) { toastError(err); return false; }
  };
  return html`<div class="panel-scroll panel-page">
    <${PageHead} type="album" id=${album.id} name=${album.title}
      art=${html`<${Cover} src=${album.cover} title=${album.title} seed=${album.title} />`}
      meta=${[album.artist, album.year, plural(rows.length, 'titre', 'titres')].filter(Boolean).join(' · ')}
      playing=${isThis && ctx.playing} playLabel="Lire l’album"
      onPlay=${() => (isThis ? player.toggle() : present.length && player.playList(present, 0, context))} />
    <div class="tracks">${rows.map((row) => html`<${AlbumRow} key=${row.track ? 't' + row.track.id : 'm' + row.position + row.title}
      row=${{ ...row, artist: album.artist }} context=${context} current=${ctx.current} playing=${isThis && ctx.playing}
      onPlay=${playMissing} onPlayTrack=${playTrack} onLike=${likeMissing} />`)}</div>
  </div>`;
}

// ------------------------------------------------------------------ le panneau
export function Panel() {
  const wide = useWide();
  const pageWide = useMedia(PAGE_WIDE);
  const { kind, id, track: pin, target, drag, over, page: pageDrag, pageOver, pageNear } = useStore(panelStore, (s) => ({
    kind: s.kind, id: s.id, track: s.track, target: s.target, drag: s.drag, over: s.over, page: s.page, pageOver: s.pageOver,
    pageNear: s.pageNear,
  }));
  const cur = useStore(playerStore, (s) => s.queue[s.index] || null);
  usePageGestures();
  // Des paroles ouvertes sur un autre titre rejoignent la lecture quand ce titre se met à jouer.
  useEffect(() => {
    if (pin && cur && pin.id === cur.id) panelStore.set({ track: null });
  }, [pin && pin.id, cur && cur.id]);
  useEffect(() => {
    if (!kind || !wide) return undefined;
    const onKey = (e) => {
      if (e.key !== 'Escape') return;
      // Une feuille ou la lecture plein écran se ferment d’abord : Échap ne ferme qu’une chose à la fois.
      if (document.querySelector('.sheet, .pop, .sheet-player.open')) return;
      closePanel({ restoreFocus: true });
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [kind, wide]);
  // Pendant un glisser, le panneau sait si le pointeur le survole ; un geste qui finit n’importe où (sur
  // la page, hors de la fenêtre, par Échap) remet tout à zéro, même si la ligne de départ a disparu.
  // Le panneau ne s’allume pour un titre que s’il peut le recevoir (une playlist modifiable) ; pour une
  // carte d’album ou de playlist (H4), il s’allume parce qu’il accepte de s’ouvrir.
  useEffect(() => {
    if (!drag && !pageDrag) return undefined;
    const onOver = (e) => {
      const inside = e.target instanceof Element && !!e.target.closest('.panel');
      const st = panelStore.get();
      if (drag && st.target && st.over !== inside) panelStore.set({ over: inside });
      if (pageDrag && st.pageOver !== inside) panelStore.set({ pageOver: inside });
      if (pageDrag && !st.kind) {
        const near = inside || nearRightEdge(e.clientX);
        if (st.pageNear !== near) panelStore.set({ pageNear: near });
      }
    };
    const onEnd = () => { endDrag(); endPageDrag(); };
    document.addEventListener('dragover', onOver, true);
    document.addEventListener('dragend', onEnd, true);
    document.addEventListener('drop', onEnd);
    return () => {
      document.removeEventListener('dragover', onOver, true);
      document.removeEventListener('dragend', onEnd, true);
      document.removeEventListener('drop', onEnd);
    };
  }, [!!drag, !!pageDrag]);
  const page = PAGES.includes(kind);
  // Le dépôt : un titre pour une playlist modifiable d’abord (le geste porte aussi le type du
  // panneau, et la cible la plus précise décide), sinon le panneau entier, qui ouvre les paroles du
  // titre ou la page de la carte (H4, H5).
  // Un dragenter suffit à dire « je suis au-dessus » : WebKit n’envoie pas toujours de dragover
  // quand le pointeur passe sur un élément lui-même glissable (un lien, une ligne).
  const accept = (e) => {
    if (target && carries(e)) {
      e.preventDefault();
      e.dataTransfer.dropEffect = 'copy';
      if (!panelStore.get().over) panelStore.set({ over: true });
      return;
    }
    if (!pageCarries(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
    if (!panelStore.get().pageOver) panelStore.set({ pageOver: true });
  };
  const drop = (e) => {
    if (target && carries(e)) {
      e.preventDefault();
      let trackId = null;
      try { trackId = Number(JSON.parse(e.dataTransfer.getData(TRACK_TYPE)).id); } catch { /* données illisibles */ }
      endDrag();
      if (trackId) addToPanelPlaylist(trackId);
      return;
    }
    if (!pageCarries(e)) return;
    e.preventDefault();
    let p = null;
    try { p = JSON.parse(e.dataTransfer.getData(PAGE_TYPE)); } catch { /* données illisibles */ }
    endPageDrag();
    if (p && (p.type === 'track' || (PAGES.includes(p.type) && p.id > 0))) openInPanel(p);
  };
  // Fermé, le panneau montre sa place quand la carte glissée approche du bord droit (H4b) : c’est là
  // qu’elle s’ouvrira. Plus loin, rien ne s’allume, la page reste telle quelle.
  if (!kind && pageDrag && pageNear && pageWide) {
    return html`<aside class=${'panel panel-drop-zone page-drop-ready' + (pageOver ? ' drop-over' : '')} aria-hidden="true"
        onDragEnter=${accept} onDragOver=${accept} onDrop=${drop}>
      <div class="pdz-label"><${Icon} name="plus" /><span>Déposer pour ouvrir ici</span></div>
    </aside>`;
  }
  if (!kind || !wide || (page && !pageWide)) return null;
  const shown = pin || cur;
  const dropping = kind === 'playlist' && target && drag;
  return html`<aside class=${'panel' + (page ? ' panel-page-kind' : '') + (pageDrag ? ' page-drop-ready' : '') + (dropping ? ' drop-ready' : '') + ((dropping && over) || (pageDrag && pageOver) ? ' drop-over' : '')} aria-label=${TITLES[kind]} tabindex="-1" data-kind=${kind}
      onDragEnter=${accept} onDragOver=${accept} onDrop=${drop}>
    <header class="panel-head">
      <h2 class="panel-title">${TITLES[kind]}</h2>
      <button class="icon-btn" aria-label="Fermer le panneau" onClick=${() => closePanel({ restoreFocus: true })}><${Icon} name="close" /></button>
    </header>
    ${kind === 'lyrics' && (shown && shown.id
      ? html`<div class="panel-sub ellipsis">${shown.title} · ${shown.artist_credit || shown.artist}</div>
        <div class="panel-lyrics"><${LyricsBody} key=${shown.id} track=${shown} /></div>`
      : html`<p class="panel-note">Rien en lecture.</p>`)}
    ${kind === 'queue' && html`<${QueuePane} />`}
    ${kind === 'track' && html`<${TrackPane} track=${cur} />`}
    ${kind === 'playlist' && html`<${PlaylistPane} key=${'p' + id} id=${id} />`}
    ${kind === 'album' && html`<${AlbumPane} key=${'a' + id} id=${id} />`}
    ${kind === 'mix' && html`<${MixPane} key=${'m' + id} id=${id} />`}
    ${kind === 'custom-mix' && html`<${CustomMixPane} key=${'c' + id} id=${id} />`}
  </aside>`;
}
