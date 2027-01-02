// Composants partagés. Les vues composent ces briques ; elles n’inventent pas de nouveaux gabarits.
import { html, useState, useEffect, useRef, useCallback } from './h.js';
import { Icon } from './icons.js';
import { api } from './api.js';
import { ui, useStore } from './store.js';
import { playerStore } from './player.js';
import * as player from './player.js';
import { bandFor, fmtTime, hashString } from './fmt.js';
import { back as goBack, forward as forwardHistory, link, navigate } from './router.js';
import { setLike, setMuted, trackMenu } from './actions.js';
import { connection } from './api.js';
import { initOffline, offlineStore, keyOf, progressOf, haltedLeft, haltedLabel, device, supported as offlineSupported } from './offline.js';
import { useTrackDrag, usePageDrag, pageOfHref } from './panel.js';

// ------------------------------------------------------------------ données
// useApi('/api/albums/3') → { data, error, loading, reload }. Recharge quand la bibliothèque change.
// `offline` : la même réponse lue sur l’appareil (offline.js), quand le Mac ne répond pas. Elle
// s’affiche tout de suite si le Mac est déjà connu muet, puis cède la place au Mac s’il répond.
const API_CACHE = new Map();
const API_CACHE_MAX = 24;
let lastCacheVersion = 0;

export function clearApiCache() {
  API_CACHE.clear();
}

function readApiCache(key, version) {
  if (version !== lastCacheVersion) {
    API_CACHE.clear();
    lastCacheVersion = version;
    return undefined;
  }
  const hit = API_CACHE.get(key);
  if (hit !== undefined) {
    // Move to most recently used
    API_CACHE.delete(key);
    API_CACHE.set(key, hit);
  }
  return hit;
}

function writeApiCache(key, value, version) {
  if (version !== lastCacheVersion) {
    API_CACHE.clear();
    lastCacheVersion = version;
  }
  if (API_CACHE.has(key)) API_CACHE.delete(key);
  API_CACHE.set(key, value);
  while (API_CACHE.size > API_CACHE_MAX) {
    const oldest = API_CACHE.keys().next().value;
    API_CACHE.delete(oldest);
  }
}

export function useApi(path, { deps = [], watchLibrary = true, offline = null } = {}) {
  const libraryVersion = useStore(ui, (s) => (watchLibrary ? s.libraryVersion : 0));
  const cacheKey = path ? `${libraryVersion}|${path}` : '';
  const initialCached = cacheKey ? readApiCache(cacheKey, libraryVersion) : undefined;
  const [state, setState] = useState({ data: initialCached ?? null, error: null, loading: !!path && initialCached === undefined });
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    if (!path) { setState({ data: null, error: null, loading: false }); return undefined; }
    const ctrl = new AbortController();
    let settled = false;
    const cached = readApiCache(cacheKey, libraryVersion);
    const local = async () => {
      if (!offline) return null;
      await initOffline();
      return offline() || null;
    };
    if (cached !== undefined) {
      setState({ data: cached, error: null, loading: false });
    } else {
      setState((s) => ({ ...s, loading: true, error: null }));
    }
    if (offline && !connection.reachable && cached === undefined) {
      local().then((data) => { if (data && !settled && !ctrl.signal.aborted) setState({ data, error: null, loading: false, offline: true }); });
    }
    api.get(path, { signal: ctrl.signal })
      .then((data) => {
        settled = true;
        writeApiCache(cacheKey, data, libraryVersion);
        setState({ data, error: null, loading: false });
      })
      .catch(async (error) => {
        if (error.name === 'AbortError') return;
        settled = true;
        const data = error.code === 'offline' ? await local() : null;
        if (ctrl.signal.aborted) return;
        if (data) setState({ data, error: null, loading: false, offline: true });
        // Une page qui sait se lire sur l’appareil, mais qui n’y est pas : elle le dit, au lieu du
        // bandeau générique du Mac muet.
        else if (error.code === 'offline' && offline && offlineSupported()) setState({ data: null, error: { code: 'not_on_device' }, loading: false });
        else setState((s) => ({ data: s.data, error, loading: false }));
      });
    return () => ctrl.abort();
  }, [path, libraryVersion, nonce, ...deps]);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, reload };
}

// ------------------------------------------------------------------ briques visuelles
// Les trois encres de `bandFor()` passent en variables sur le porteur : le CSS peint la jaquette d’un mix
// et la pochette de remplacement. La vue ne connaît que la graine ou la teinte. (Le motif à trois bandes
// qui leur a donné leur nom a quitté l’interface en G7.)
export const bandStyle = (b) => ({ '--lead': b.lead, '--second': b.second, '--third': b.third, '--jacket': b.jacket });

// Le dessin d’une jaquette de mix (G7) : des disques, un anneau et une trame de points sur l’aplat vif du
// mix, dans ses deux autres encres et en blanc. Une règle de composition : le texte (numéro et
// « Mix », ou le nom) tient le haut à gauche, les formes tiennent le bas et n’y montent jamais ; une jaquette
// numérotée garde un petit accent en haut à droite, une jaquette à nom n’en a pas (son nom prend la largeur).
// Déterministe : la graine est l’identifiant du mix, le même mix donne le même dessin à chaque affichage.
function seeded(seed) {
  let a = hashString(String(seed)) || 1;
  return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
export const MIX_ART_PACKS = [
  { id: 'glass', name: 'Verre 3D', desc: 'Reliefs translucides sur fond graphite', preview: '/img/mixes/daily.jpg' },
  { id: 'ink', name: 'Encre 2D', desc: 'Lavis et grain papier style vinyle', preview: '/img/mixes/ink/daily.jpg' },
  { id: 'chrome', name: 'Chrome liquide', desc: 'Métal fondu et reflets chromatiques', preview: '/img/mixes/chrome/daily.jpg' },
  { id: 'pixel', name: 'Pixel art', desc: 'Trames rétro et dégradés pixelisés', preview: '/img/mixes/pixel/daily.jpg' },
  { id: 'paint', name: 'Peinture abstraite', desc: 'Empâtements acryliques au couteau', preview: '/img/mixes/paint/daily.jpg' },
  { id: 'classic', name: 'Originales', desc: 'Aplats géométriques vifs d’origine', preview: null },
];
const MIX_ART_PATHS = {
  glass: { daily: '/img/mixes/daily.jpg', recent: '/img/mixes/recent.jpg', loop: '/img/mixes/loop.jpg', discovery: '/img/mixes/discovery.jpg', radar: '/img/mixes/radar.jpg' },
  ink: { daily: '/img/mixes/ink/daily.jpg', recent: '/img/mixes/ink/recent.jpg', loop: '/img/mixes/ink/loop.jpg', discovery: '/img/mixes/ink/discovery.jpg', radar: '/img/mixes/ink/radar.jpg' },
  chrome: { daily: '/img/mixes/chrome/daily.jpg', recent: '/img/mixes/chrome/recent.jpg', loop: '/img/mixes/chrome/loop.jpg', discovery: '/img/mixes/chrome/discovery.jpg', radar: '/img/mixes/chrome/radar.jpg' },
  pixel: { daily: '/img/mixes/pixel/daily.jpg', recent: '/img/mixes/pixel/recent.jpg', loop: '/img/mixes/pixel/loop.jpg', discovery: '/img/mixes/pixel/discovery.jpg', radar: '/img/mixes/pixel/radar.jpg' },
  paint: { daily: '/img/mixes/paint/daily.jpg', recent: '/img/mixes/paint/recent.jpg', loop: '/img/mixes/paint/loop.jpg', discovery: '/img/mixes/paint/discovery.jpg', radar: '/img/mixes/paint/radar.jpg' },
};
export function mixArtUrl(kind, style) {
  const pack = MIX_ART_PATHS[style];
  return pack && kind ? (pack[kind] || null) : null;
}
export function MixArt({ seed, named = false, kind = null, eager = false }) {
  const style = useStore(ui, (s) => s.mixArtStyle);
  const src = mixArtUrl(kind, style);
  if (src) {
    return html`<img class="mixart mixart-img" src=${src} alt="" loading=${eager ? 'eager' : 'lazy'} decoding="async" />`;
  }
  const r = seeded(seed);
  const between = (lo, hi) => lo + (hi - lo) * r();
  const left = r() < 0.5;
  // Le grand disque dans un coin du bas, l’anneau accroché à son bord haut, vers l’intérieur.
  const big = { x: left ? between(18, 28) : between(72, 82), y: between(98, 106), r: between(27, 33) };
  const ang = -Math.PI / 2 + (left ? 1 : -1) * between(0.35, 0.75);
  const ring = { x: big.x + Math.cos(ang) * big.r, y: big.y + Math.sin(ang) * big.r, r: between(8.5, 11.5) };
  // De l’autre côté, la trame de points.
  const cols = 4; const rows = 3;
  const gx = left ? between(60, 66) : between(10, 16); const gy = between(74, 80);
  const grid = [];
  for (let i = 0; i < cols; i++) for (let j = 0; j < rows; j++) grid.push([gx + i * 6.2, gy + j * 6.2]);
  const accent = { x: between(80, 87), y: between(13, 20), r: between(3.5, 5) };
  return html`<svg class="mixart" viewBox="0 0 100 116" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <circle cx=${big.x} cy=${big.y} r=${big.r} fill="var(--second)" />
    <circle cx=${ring.x} cy=${ring.y} r=${ring.r} fill="none" stroke="var(--third)" stroke-width="4.5" />
    <g fill="currentColor">${grid.map(([x, y]) => html`<circle cx=${x} cy=${y} r="1.7" />`)}</g>
    ${!named && html`<circle cx=${accent.x} cy=${accent.y} r=${accent.r} fill="var(--third)" />`}
  </svg>`;
}

// La marque de Melos à côté de son nom : la tuile verte et l’égaliseur en M, la même géométrie que les
// icônes (`scripts/make_icons.py`). La fenêtre du dessin doit contenir les cinq barres en entier, sinon les
// deux du bord sont rognées et paraissent plus étroites : elles vont de 15 à 85, la fenêtre va de 14 à 86.
export function Logo() {
  return html`<span class="mark" aria-hidden="true"><svg viewBox="14 17 72 66">
    ${[[20, 18], [35, 34], [50, 52], [65, 34], [80, 18]].map(([x, top]) => html`<rect x=${x - 5} y=${top} width="10" height=${82 - top} rx="5" />`)}
  </svg></span>`;
}

export function Cover({ src, title = '', seed, round = false, class: cls = '', eager = false }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  if (src && !failed) {
    return html`<div class=${`cover ${round ? 'round' : ''} ${cls}`}><img src=${src} alt="" loading=${eager ? 'eager' : 'lazy'} decoding="async" onError=${() => setFailed(true)} /></div>`;
  }
  const b = bandFor(seed || title);
  const letter = (title || '?').trim().charAt(0) || '?';
  return html`<div class=${`cover ph-box ${b.light ? 'light ' : ''}${round ? 'round' : ''} ${cls}`} style=${bandStyle(b)}>
    <div class="ph"><b>${letter}</b></div></div>`;
}

export function Section({ title, more, href, children, id }) {
  return html`<section class="section" id=${id}>
    <div class="section-head"><h2 class="sec-title">${title}</h2>${more && html`<a class="more" href=${href}>${more}</a>`}</div>
    ${children}
  </section>`;
}

export function Loader({ text = 'Chargement…' }) {
  return html`<div class="loader" role="status"><${Ring} indeterminate size=${22} /><span>${text}</span></div>`;
}

export function ErrorNotice({ error, retry }) {
  if (!error) return null;
  if (error.code === 'not_on_device') return html`<${Empty} title=${`Pas ${device().to}`} />`;
  // Un 404 ne se réessaie pas : l’élément n’existe plus. La page le dit et rend un chemin de sortie,
  // au lieu d’un bandeau d’erreur posé sur une page vide avec un « Réessayer » qui ne peut rien.
  if (error.status === 404) {
    const title = String(error.message || 'Introuvable').replace(/[.\s]+$/, '');
    return html`<${Empty} title=${title} text="Ce lien ne mène plus à rien : l’élément a peut-être été supprimé ou renommé.">
      <a class="btn btn-secondary" href=${link('/bibliotheque')}><${Icon} name="heart" />Bibliothèque</a></${Empty}>`;
  }
  return html`<div class="notice error" role="alert"><${Icon} name="warning" />
    <div>${error.message || 'Une erreur est survenue.'}</div>
    ${retry && html`<button class="btn btn-sm btn-ghost" onClick=${retry}>Réessayer</button>`}</div>`;
}

export function Empty({ title, text, children }) {
  return html`<div class="empty"><h2>${title}</h2>${text && html`<p>${text}</p>`}
    ${children && html`<div class="actions">${children}</div>`}</div>`;
}

export function Ring({ value = 0, indeterminate = false, size = 28 }) {
  const r = 11; const c = 2 * Math.PI * r;
  const off = c * (1 - Math.max(0, Math.min(1, value)));
  return html`<svg class=${'ring' + (indeterminate ? ' indeterminate' : '')} viewBox="0 0 28 28" width=${size} height=${size} role="progressbar"
    aria-valuemin="0" aria-valuemax="100" aria-valuenow=${Math.round(value * 100)}>
    <circle class="bg" cx="14" cy="14" r=${r} />
    <circle class="fg" cx="14" cy="14" r=${r} stroke-dasharray=${c} stroke-dashoffset=${indeterminate ? c * 0.7 : off} />
  </svg>`;
}

// Libellé d’un bouton qui change pendant l’attente (« Vérifier » → « Vérification… ») : les deux
// textes occupent la même case et le bouton prend la largeur du plus long, il ne saute pas au clic.
export function BusyLabel({ busy = false, idle, active }) {
  return html`<span class="swap" data-busy=${busy ? 'true' : 'false'}><span>${idle}</span><span aria-hidden=${busy ? 'false' : 'true'}>${active}</span></span>`;
}

export function PlayButton({ onClick, playing = false, label, class: cls = '' }) {
  return html`<button class=${'play-btn ' + cls} onClick=${onClick} aria-label=${label || (playing ? 'Pause' : 'Lecture')}>
    <${Icon} name=${playing ? 'pause' : 'play'} /></button>`;
}

// Sur iPhone, l’en-tête d’une collection n’a plus d’icône d’aléatoire : le menu ⋯ la reprend.
// Lu au moment d’ouvrir le menu, la largeur décide comme le CSS (`max-width: 899px`).
export const onPhone = () => window.matchMedia('(max-width: 899px)').matches;

// Le cœur d’un album posé sur sa pochette d’en-tête, comme sur les albums de la discographie.
// iPhone seulement : sur Mac, le cœur reste dans la rangée d’actions (`.hide-desktop`).
export function CoverHeart({ liked = false, busy = false, onClick }) {
  return html`<button class=${'cover-action heart hero-heart hide-desktop' + (liked ? ' liked' : '')} aria-pressed=${liked ? 'true' : 'false'}
    disabled=${busy} aria-label=${liked ? 'Retirer l’album de ta bibliothèque' : 'Ajouter l’album à ta bibliothèque'}
    onClick=${onClick}><${Icon} name=${liked ? 'heart-fill' : 'heart'} /></button>`;
}

// ------------------------------------------------------------------ morceaux
function Eq({ paused }) { return html`<span class=${'eq' + (paused ? ' paused' : '')} aria-hidden="true"><i></i><i></i><i></i></span>`; }

// Un clic souris laisse le focus sur la ligne ; la barre espace le rend visible et dessine alors un
// cadre autour de toute la rangée, que personne n’a demandé. Au clavier (`detail` vaut 0), le focus
// reste : c’est le seul cas où il sert à se repérer.
function dropMouseFocus(e) {
  if (e.detail > 0) e.currentTarget.blur();
}
export { dropMouseFocus };

// Pochette d’une ligne qui se joue : au survol, le triangle se pose dessus, comme le numéro d’une
// tracklist laisse place au triangle. Sur iPhone il n’y a pas de survol, la ligne entière reste la cible.
export function RowArt({ track, playing = false }) {
  return html`<span class="art">
    <${Cover} src=${track.cover} title=${track.album || track.title} seed=${track.album || track.artist} />
    <span class="hover-play" aria-hidden="true"><${Icon} name=${playing ? 'pause' : 'play'} /></span>
  </span>`;
}

export function TrackRow({ track, list, index, context, numbered = false, showCover = true, showAlbum = true, showLike = true, menu = {}, onPlay, trailing, note, handle, rowStyle = null, rowClass = '', noDrag = false }) {
  const playState = useStore(playerStore, (s) => ((s.queue[s.index] || {}).id !== track.id ? 0 : s.playing ? 2 : 1));
  const isCurrent = playState > 0;
  const isPlaying = playState === 2;
  // Une playlist ouverte dans le panneau du Mac reçoit la ligne qu’on y glisse (panel.js) ; sinon rien.
  // Une ligne du panneau, elle, ne se glisse pas (elle n’a pas de destination qui ne soit elle-même).
  const drag = useTrackDrag(track, !noDrag);
  // Appui long sur un écran tactile : le clic droit n’existe pas sur iPhone, et c’est le geste
  // naturel pour ouvrir les options d’un titre (ajouter à une playlist, liker, etc.).
  const press = useRef(null);
  const pressed = useRef(false);
  // Sans le Mac, un titre qui n’est pas sur l’appareil se grise et ne propose rien.
  if (track.away) return html`<${AwayRow} track=${track} numbered=${numbered} index=${index} showCover=${showCover} showAlbum=${showAlbum} showLike=${showLike} />`;
  const startPress = (e) => {
    if (e.pointerType === 'mouse') return;
    pressed.current = false;
    window.clearTimeout(press.current);
    press.current = window.setTimeout(() => {
      pressed.current = true;
      trackMenu(track, { context, ...menu });
    }, 450);
  };
  const endPress = () => {
    window.clearTimeout(press.current);
    // Le clic qui suit l’appui long est avalé ; s’il n’arrive pas, on relâche vite le verrou pour
    // que le tap suivant reste un tap normal.
    if (pressed.current) window.setTimeout(() => { pressed.current = false; }, 400);
  };
  const play = () => {
    if (pressed.current) { pressed.current = false; return; }
    if (onPlay) { onPlay(track, index); return; }
    if (isCurrent) { player.toggle(); return; }
    player.playList(list || [track], list ? index : 0, context || null, { chosen: true });
  };
  // L’index d’une ligne numérotée devient un bouton lecture au survol : sans ça, rien n’indique
  // qu’un titre se lance d’un clic.
  const lead = numbered
    ? html`<span class="idx">
        ${isCurrent ? html`<${Eq} paused=${!isPlaying} />` : html`<span class="n">${track.track_no || index + 1}</span>`}
        <span class="hover-play" aria-hidden="true"><${Icon} name=${isPlaying ? 'pause' : 'play'} /></span>
      </span>`
    : html`<${RowArt} track=${track} playing=${isPlaying} />`;
  return html`<div class=${`trow ${numbered && !showCover ? 'no-cover' : ''} ${showAlbum ? 'has-album' : ''} ${isCurrent ? 'playing' : ''} ${track.muted ? 'is-muted' : ''} ${rowClass}`} role="button" tabindex="0" data-track=${track.id} style=${rowStyle} ...${drag}
      onClick=${(e) => { dropMouseFocus(e); play(); }} onKeyDown=${(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) play(); }}
      onContextMenu=${(e) => { e.preventDefault(); trackMenu(track, { context, ...menu }); }}
      onPointerDown=${startPress} onPointerUp=${endPress} onPointerCancel=${endPress} onPointerMove=${endPress}>
    ${lead}
    <div class="txt">
      <div class="t">${track.title}</div>
      <div class="s">
        ${!showLike && (track.muted ? html`<span class="eye is-muted" title="Masqué"><${Icon} name="eye-off" /></span>`
          : track.liked && html`<span class="heart" title="Liké"><${Icon} name="heart-fill" /></span>`)}
        <span class="ellipsis">${track.artist_credit || track.artist}${!showAlbum || !track.album ? '' : html`<span class="hide-desktop"> · ${track.album}</span>`}</span>
        ${track.duration ? html`<span class="dur-inline hide-desktop">${fmtTime(track.duration)}</span>` : null}
      </div>
      ${note && html`<div class="note">${note}</div>`}
    </div>
    ${showAlbum && html`<div class="album hide-mobile">${track.album_id ? html`<a href=${link('/album/' + track.album_id)} onClick=${(e) => e.stopPropagation()}>${track.album}</a>` : ''}</div>`}
    <div class="end">
      ${handle}
      ${trailing}
      ${showLike && (track.muted
        ? html`<button class="icon-btn eye is-muted" aria-pressed="true"
            aria-label=${'Ne plus masquer ' + track.title}
            onClick=${(e) => { e.stopPropagation(); setMuted(track, false); }}>
            <${Icon} name="eye-off" />
          </button>`
        : html`<button class=${'icon-btn heart' + (track.liked ? ' liked' : '')}
            aria-label=${track.liked ? 'Retirer de la bibliothèque' : 'Garder dans la bibliothèque'}
            aria-pressed=${track.liked ? 'true' : 'false'}
            onClick=${(e) => { e.stopPropagation(); setLike(track, !track.liked); }}>
            <${Icon} name=${track.liked ? 'heart-fill' : 'heart'} />
          </button>`)}
      <span class="dur">${fmtTime(track.duration)}</span>
      <button aria-haspopup="menu" class="icon-btn more" aria-label=${`Options pour ${track.title}`} onClick=${(e) => { e.stopPropagation(); trackMenu(track, { context, ...menu }); }}>
        <${Icon} name="more" /></button>
    </div>
  </div>`;
}

function AwayRow({ track, numbered, index, showCover, showAlbum, showLike = true }) {
  return html`<div class=${`trow unavailable away ${numbered && !showCover ? 'no-cover' : ''} ${showAlbum ? 'has-album' : ''}`}>
    ${numbered ? html`<span class="idx"><span class="n">${track.track_no || index + 1}</span></span>`
      : html`<span class="art"><${Cover} src=${track.cover} title=${track.album || track.title} seed=${track.album || track.artist} /></span>`}
    <div class="txt"><div class="t">${track.title}</div><div class="s"><span class="ellipsis">${track.artist_credit || track.artist}</span>${track.duration ? html`<span class="dur-inline hide-desktop">${fmtTime(track.duration)}</span>` : null}</div></div>
    ${showAlbum && html`<div class="album hide-mobile">${track.album || ''}</div>`}
    <div class="end">${showLike && html`<span class="heart-slot"></span>`}<span class="dur">${fmtTime(track.duration)}</span><span class="more-slot"></span></div>
  </div>`;
}

// La ligne d’une tracklist d’album, la grammaire de toute liste de titres : index, titre et sous-titre
// (l’artiste, ou « Absent de ta bibliothèque »), puis la place du cœur, la durée et le ⋯. Une case vide
// prend la taille exacte du bouton qu’elle remplace, pour que rien ne bouge d’une ligne à l’autre.
// Possédée, elle se joue et s’aime ; manquante, le clic l’écoute et le cœur la garde. Page d’album et
// album ouvert dans le panneau du Mac.
export function AlbumRow({ row, present, index, context, current, playing, onPlay, onLike, onPlayTrack }) {
  const [busy, setBusy] = useState(false);
  const [kept, setKept] = useState(false);
  // Sans le Mac, un titre qui n’est pas sur l’appareil se grise et ne propose rien.
  if (row.away) {
    return html`<div class="trow no-cover missing unavailable away" key=${'a' + row.position + row.title}>
      <span class="idx">${row.position}</span>
      <div class="txt">
        <div class="t">${row.title}</div>
        <div class="s"><span class="ellipsis">${row.artist || ''}</span>${row.duration ? html`<span class="dur-inline hide-desktop">${fmtTime(row.duration)}</span>` : null}</div>
      </div>
      <div class="end">
        <span class="heart-slot"></span>
        <span class="dur">${row.duration ? fmtTime(row.duration) : ''}</span>
        <span class="more-slot"></span>
      </div>
    </div>`;
  }
  if (row.track) {
    const track = row.track;
    const isCurrent = current && current.id === track.id;
    return html`<div class=${'trow no-cover' + (isCurrent ? ' playing' : '') + (track.muted ? ' is-muted' : '')} role="button" tabindex="0"
        key=${'t' + track.id}
        onClick=${(e) => { dropMouseFocus(e); if (isCurrent) player.toggle(); else onPlayTrack(track); }}
        onContextMenu=${(e) => { e.preventDefault(); trackMenu(track, { context }); }}>
      <span class="idx">
        ${isCurrent
          ? html`<${Icon} name=${playing ? 'pause' : 'play'} />`
          : html`<span class="n">${row.position}</span>`}
        ${!isCurrent && html`<span class="hover-play" aria-hidden="true"><${Icon} name="play" /></span>`}
      </span>
      <div class="txt">
        <div class="t">${row.title}</div>
        <div class="s"><span class="ellipsis">${row.artist || ''}</span>${(row.duration || track.duration) ? html`<span class="dur-inline hide-desktop">${fmtTime(row.duration || track.duration)}</span>` : null}</div>
      </div>
      <div class="end">
        ${track.muted
          ? html`<button class="icon-btn eye is-muted" aria-pressed="true"
              aria-label=${'Ne plus masquer ' + row.title}
              onClick=${(e) => { e.stopPropagation(); setMuted(track, false); }}>
              <${Icon} name="eye-off" />
            </button>`
          : html`<button class=${'icon-btn heart' + (row.liked ? ' liked' : '')}
              aria-label=${row.liked ? 'Retirer de la bibliothèque' : 'Garder dans la bibliothèque'} aria-pressed=${row.liked}
              onClick=${(e) => { e.stopPropagation(); setLike(track, !row.liked); }}>
              <${Icon} name=${row.liked ? 'heart-fill' : 'heart'} />
            </button>`}
        <span class="dur">${fmtTime(row.duration || track.duration)}</span>
        <button aria-haspopup="menu" class="icon-btn more" aria-label=${'Options pour ' + row.title}
          onClick=${(e) => { e.stopPropagation(); trackMenu(track, { context }); }}><${Icon} name="more" /></button>
      </div>
    </div>`;
  }
  // Un titre absent se lance comme les autres : le clic le télécharge puis le joue.
  const run = async () => { if (busy) return; setBusy(true); await onPlay(row); setBusy(false); };
  // Constaté introuvable : la ligne se grise et ne propose plus rien.
  if (row.available === false) {
    return html`<div class="trow no-cover missing unavailable" key=${'u' + row.position + row.title}>
      <span class="idx">${row.position}</span>
      <div class="txt">
        <div class="t">${row.title}</div>
        <div class="s"><span class="ellipsis">Indisponible</span>${row.duration ? html`<span class="dur-inline hide-desktop">${fmtTime(row.duration)}</span>` : null}</div>
      </div>
      <div class="end">
        <span class="heart-slot"></span>
        <span class="dur">${row.duration ? fmtTime(row.duration) : ''}</span>
        <span class="more-slot"></span>
      </div>
    </div>`;
  }
  return html`<div class="trow no-cover missing" role="button" tabindex="0" key=${'m' + row.position + row.title}
      onClick=${(e) => { dropMouseFocus(e); run(); }} onKeyDown=${(e) => { if (e.key === 'Enter') run(); }}>
    <span class="idx">
      ${busy ? html`<${Ring} size=${15} indeterminate />` : html`<span class="n">${row.position}</span>`}
      <span class="hover-play" aria-hidden="true"><${Icon} name="play" /></span>
    </span>
    <div class="txt">
      <div class="t">${row.title}</div>
      <div class="s"><span class="ellipsis">${busy || kept ? 'En téléchargement' : 'Absent de ta bibliothèque'}</span>${row.duration ? html`<span class="dur-inline hide-desktop">${fmtTime(row.duration)}</span>` : null}</div>
    </div>
    <div class="end">
      <button class=${'icon-btn heart' + (kept ? ' liked' : '')} aria-pressed=${kept ? 'true' : 'false'}
        aria-label=${kept ? row.title + ' arrive dans ta bibliothèque' : 'Aimer ' + row.title + ' et le garder'}
        disabled=${busy || kept} onClick=${(e) => { e.stopPropagation(); setKept(true); onLike(row).then((ok) => { if (!ok) setKept(false); }); }}>
        <${Icon} name=${kept ? 'heart-fill' : 'heart'} />
      </button>
      <span class="dur">${row.duration ? fmtTime(row.duration) : ''}</span>
      <span class="more-slot"></span>
    </div>
  </div>`;
}

// Ce qu’une collection a sur l’appareil, dans la ligne d’informations de son en-tête : l’icône du
// téléphone quand tout y est, « 8/12 » pendant le transfert ; quand le transfert s’est arrêté sans
// qu’on l’ait demandé, l’icône d’alerte et « Transfert interrompu » au toucher, qui mène à l’écran où
// l’on reprend.
export function KeptMark({ kind, id }) {
  const info = useStore(offlineStore, (s) => {
    const c = s.collections.find((x) => x.key === keyOf(kind, id));
    if (!c) return null;
    const p = progressOf(c, s);
    return { done: p.done, total: p.total, halted: haltedLeft(c, s) };
  });
  if (!info) return null;
  const full = info.done >= info.total;
  const d = device();
  const label = info.halted ? haltedLabel(info.halted) : full ? d.here : `${info.done} sur ${info.total} ${d.to}`;
  return html`<a class=${'kept-mark' + (info.halted ? ' halted' : '')} href=${link('/appareil')} aria-label=${label} title=${label} onClick=${(e) => e.stopPropagation()}>
    <${Icon} name=${info.halted ? 'warning' : 'phone'} />${full ? '' : html`<span>${info.done}/${info.total}</span>`}</a>`;
}

export function TrackList({ tracks, context, numbered = false, showCover = true, showAlbum = true, showLike = true, menu = {} }) {
  if (!tracks || !tracks.length) return null;
  return html`<div class="tracks">${tracks.map((t, i) => html`<${TrackRow} key=${t.id + ':' + i} track=${t} list=${tracks} index=${i}
    context=${context} numbered=${numbered} showCover=${showCover} showAlbum=${showAlbum} showLike=${showLike} menu=${menu} />`)}</div>`;
}

// ------------------------------------------------------------------ tuiles
// Image d’une collection (playlist, mix d’artistes), la même partout où elle s’affiche (liste, barre
// latérale, feuille d’ajout, panneau, en-tête) : l’image choisie à la main d’abord ; sinon les photos des
// artistes, en une à quatre cases ; sinon la mosaïque des pochettes de ses premiers albums (G7) : quatre en
// deux sur deux, trois avec la quatrième case en surface, deux en moitiés ; sinon la pochette seule, ou la
// pochette de remplacement à l’initiale.
export function Artwork({ image, pictures, covers, name, eager = false }) {
  const tile = (src) => html`<img src=${src} alt="" loading=${eager ? 'eager' : 'lazy'} decoding="async" />`;
  if (image) return html`<${Cover} src=${image} title=${name} seed=${name} eager=${eager} />`;
  const p = (pictures || []).filter(Boolean).slice(0, 4);
  if (p.length > 1) return html`<div class=${'cover mosaic n' + p.length}>${p.map(tile)}</div>`;
  if (p.length === 1) return html`<${Cover} src=${p[0]} title=${name} seed=${name} eager=${eager} />`;
  const c = (covers || []).filter(Boolean).slice(0, 4);
  if (c.length === 4) return html`<div class="cover mosaic n4">${c.map(tile)}</div>`;
  if (c.length === 3) return html`<div class="cover mosaic n4 short">${c.map(tile)}<i></i></div>`;
  if (c.length === 2) return html`<div class="cover mosaic n2">${c.map(tile)}</div>`;
  return html`<${Cover} src=${c[0]} title=${name} seed=${name} eager=${eager} />`;
}

// La pochette du Radar de sorties, une seule forme pour l’accueil et pour sa page (K8) : la famille des
// pochettes de mix, un fond vert franc, la cible au trait, et les pochettes de ses sorties en pastilles
// dans le coin. Aucune lettre, aucune initiale : à zéro sortie elle reste la même image.
export function RadarArtwork({ covers = [], name = 'Radar de sorties', eager = false }) {
  const style = useStore(ui, (s) => s.mixArtStyle);
  const src = mixArtUrl('radar', style);
  const c = covers.filter(Boolean).slice(0, 3);
  const dots = [];
  if (!src) for (let i = 0; i < 4; i++) for (let j = 0; j < 3; j++) dots.push([16 + i * 6.2, 19 + j * 6.2]);
  return html`<div class=${'radar-art' + (src ? ' has-img' : '')} role="img" aria-label=${name}>
    ${src
      ? html`<img class="radar-svg mixart-img" src=${src} alt="" loading=${eager ? 'eager' : 'lazy'} decoding="async" />`
      : html`<svg class="radar-svg" viewBox="0 0 100 116" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
          <rect width="100" height="116" fill="var(--radar-lo)" />
          <circle cx="74" cy="34" r="64" fill="var(--radar-mid)" />
          <circle cx="16" cy="112" r="54" fill="var(--radar-hi)" opacity=".13" />
          <g fill="none" stroke="var(--radar-ink)" stroke-linecap="round">
            <circle cx="64" cy="66" r="31" stroke-width="3.4" opacity=".45" />
            <circle cx="64" cy="66" r="19.5" stroke-width="3.8" opacity=".68" />
            <circle cx="64" cy="66" r="8.5" stroke-width="4.4" opacity=".9" />
          </g>
          <path d="M64 66 L95 66 A31 31 0 0 0 89.4 48.9 Z" fill="var(--radar-ink)" opacity=".22" />
          <circle cx="64" cy="66" r="3.4" fill="var(--radar-ink)" opacity=".95" />
          <g fill="var(--radar-ink)" opacity=".3">${dots.map(([x, y]) => html`<circle cx=${x} cy=${y} r="1.7" />`)}</g>
        </svg>`}
    <div class="k big">Radar</div>
    ${c.length > 0 && html`<div class="covers">${c.map((u) => html`<${Cover} src=${u} eager=${eager} />`)}</div>`}
  </div>`;
}

// Une carte d’album, de playlist ou de mix se glisse vers le panneau (H4) ; le reste (artiste, radar)
// garde son clic.
export function Tile({ href, cover, art, title, subtitle, round = false, seed, extra, onPlay, artist = false }) {
  const page = pageOfHref(href);
  const pageDrag = usePageDrag(page ? page.type : null, page ? page.id : 0);
  return html`<a class=${'tile' + (artist ? ' artist' : '')} href=${href} ...${pageDrag}>
    ${art || html`<${Cover} src=${cover} title=${title} seed=${seed || title} round=${round} />`}
    ${onPlay && html`<button class="play-btn hover-play hide-mobile" aria-label=${`Lire ${title}`} onClick=${(e) => { e.preventDefault(); e.stopPropagation(); onPlay(); }}><${Icon} name="play" /></button>`}
    <div><div class="t">${title}</div>${subtitle && html`<div class="s">${subtitle}</div>`}${extra}</div>
  </a>`;
}

export function MixCard({ mix }) {
  const style = useStore(ui, (s) => s.mixArtStyle);
  const pageDrag = usePageDrag('mix', mix.id);
  const b = bandFor(mix.hue);
  const hasImg = !!mixArtUrl(mix.kind, style);
  const n = mix.kind === 'daily' || mix.kind === 'affinity' || /quotidien/i.test(mix.name) ? String(mix.slot).padStart(2, '0') : null;
  const label = n ? 'Mix' : mix.name;
  return html`<a class="mixcard" href=${link('/mix/' + mix.id)} style=${bandStyle(b)} ...${pageDrag}>
    <div class=${'jcard' + (b.light ? ' light' : '') + (hasImg ? ' has-img' : '')}>
      ${n ? html`<div class="num"><div class="n">${n}</div><div class="k">${label}</div></div>` : html`<div class="k big">${mix.name}</div>`}
      <${MixArt} seed=${mix.id} named=${!n} kind=${mix.kind} />
      <div class="covers">${(mix.covers || []).slice(0, 3).map((c) => html`<${Cover} src=${c} />`)}</div>
    </div>
    <div><div class="t">${mix.name}</div><div class="s">${mix.subtitle || ''}</div></div>
  </a>`;
}

// ------------------------------------------------------------------ défilement infini simple
export function useInfinite(onMore, enabled) {
  const ref = useRef(null);
  useEffect(() => {
    if (!enabled || !ref.current) return undefined;
    const io = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) onMore(); }, { rootMargin: '600px' });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [enabled, onMore]);
  return ref;
}

// Navigation de page. Deux formes, une par appareil, jamais les deux à la fois :
// - Mac : deux flèches compactes dans la barre latérale, à droite du mot Melos (HistoryArrows) ;
// - iPhone : un bouton retour collé en haut des pages de détail, dont la barre se floute et reçoit
//   le titre de la page quand celui-ci passe dessous (NavBar), comme dans les apps d’Apple.
// La recherche n’y figure pas : la barre latérale et les onglets l’ont déjà.
const ROOT_ROUTES = new Set(['home', 'search', 'library']);
const LIBRARY_ROUTES = new Set(['album', 'artist', 'playlist', 'device']);

function parentOf(name) {
  return LIBRARY_ROUTES.has(name) ? '/bibliotheque' : '/';
}

export function HistoryArrows() {
  const h = useStore(ui, (s) => s.history || { index: 0, max: 0 });
  return html`<div class="hist" role="group" aria-label="Historique de navigation">
    <button class="hist-btn" aria-label="Page précédente" title="Page précédente  ⌘[" disabled=${h.index <= 0}
      onClick=${() => window.history.back()}><${Icon} name="chevron-left" /></button>
    <button class="hist-btn" aria-label="Page suivante" title="Page suivante  ⌘]" disabled=${h.index >= h.max}
      onClick=${() => forwardHistory()}><${Icon} name="chevron-right" /></button>
  </div>`;
}

export function NavBar() {
  const route = useStore(ui, (s) => s.route || {});
  const [state, setState] = useState({ stuck: false, titled: false, title: '' });
  const ref = useRef(null);
  const isRoot = ROOT_ROUTES.has(route.name);
  useEffect(() => {
    if (isRoot) return undefined;
    let raf = 0;
    const measure = () => {
      raf = 0;
      const bar = ref.current;
      const h1 = document.querySelector('#main .view h1');
      const edge = bar ? bar.getBoundingClientRect().bottom : 0;
      const next = {
        stuck: window.scrollY > 2,
        titled: !!h1 && h1.getBoundingClientRect().bottom < edge,
        title: h1 ? h1.textContent.trim() : '',
      };
      setState((prev) => (prev.stuck === next.stuck && prev.titled === next.titled && prev.title === next.title ? prev : next));
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(measure); };
    window.addEventListener('scroll', onScroll, { passive: true });
    // La vue charge ses données après le premier rendu : on relit le titre quand il arrive.
    const timers = [60, 400, 1200].map((ms) => setTimeout(measure, ms));
    return () => {
      window.removeEventListener('scroll', onScroll);
      timers.forEach(clearTimeout);
      if (raf) cancelAnimationFrame(raf);
    };
  }, [route.path, isRoot]);
  if (isRoot) return null;
  return html`<header ref=${ref} class=${'navbar' + (state.stuck ? ' stuck' : '') + (state.titled ? ' titled' : '')}>
    <button class="nav-back" aria-label="Retour" onClick=${() => goBack(parentOf(route.name))}><${Icon} name="chevron-left" /></button>
    <div class="nav-title" aria-hidden=${state.titled ? 'false' : 'true'}>${state.title}</div>
    <span></span>
  </header>`;
}

export function TopBar({ title, back = false, children }) {
  return html`<header class="topbar">
    ${title ? html`<h1 class="page-title grow">${title}</h1>` : html`<div class="grow"></div>`}
    ${children}
  </header>`;
}
