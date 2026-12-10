// Interface du lecteur : mini-lecteur (iPhone), barre (Mac), lecture en cours (plein écran), file d’attente.
import { html, useState, useRef, useEffect } from './h.js';
import { Icon } from './icons.js';
import { ui, useStore } from './store.js';
import { playerStore } from './player.js';
import * as player from './player.js';
import * as actions from './actions.js';
import { Cover, Ring } from './ui.js';
import { bandFor, fmtTime } from './fmt.js';
import { link, navigate } from './router.js';
import { panelStore, togglePanel, showLyrics, showQueue, QueueList, useWide } from './panel.js';

// La file d’attente vit avec le panneau ; la page /file l’importe d’ici, comme avant.
export { QueueList };

const sel = (s) => ({
  track: s.queue[s.index] || null, playing: s.playing, buffering: s.buffering, context: s.context,
  shuffle: s.shuffle, repeat: s.repeat, volume: s.volume, canSetVolume: s.canSetVolume, pending: s.pending, sleep: s.sleep,
  index: s.index, count: s.queue.length,
});

function ctxLead(context) {
  if (!context) return null;
  if (context.hue !== undefined && context.hue !== null) return bandFor(context.hue).lead;
  if (context.name) return bandFor(context.name).lead;
  return null;
}

// ------------------------------------------------------------------ barre de progression
export function Seek({ compact = false }) {
  const { position, duration, buffered } = useStore(playerStore, (s) => ({ position: s.position, duration: s.duration, buffered: s.buffered }));
  const [drag, setDrag] = useState(null);
  const ref = useRef(null);
  const ratio = (clientX) => {
    const r = ref.current.getBoundingClientRect();
    return Math.max(0, Math.min(1, (clientX - r.left) / r.width));
  };
  const down = (e) => {
    if (!duration) return;
    ref.current.setPointerCapture(e.pointerId);
    setDrag(ratio(e.clientX));
  };
  const moveP = (e) => { if (drag !== null) setDrag(ratio(e.clientX)); };
  const up = (e) => {
    if (drag === null) return;
    const r = ratio(e.clientX);
    setDrag(null);
    player.seek(r * duration);
  };
  const p = drag !== null ? drag : (duration ? position / duration : 0);
  const shown = drag !== null ? drag * duration : position;
  const onKey = (e) => {
    if (e.key === 'ArrowRight') { player.seek(position + 5); e.preventDefault(); }
    if (e.key === 'ArrowLeft') { player.seek(position - 5); e.preventDefault(); }
  };
  const bar = html`<div class=${'seek' + (drag !== null ? ' dragging' : '')} ref=${ref} style=${{ '--p': p, '--b': buffered || 0 }}
      onPointerDown=${down} onPointerMove=${moveP} onPointerUp=${up} onPointerCancel=${() => setDrag(null)}
      role="slider" tabindex="0" aria-label="Position dans le morceau" aria-valuemin="0" aria-valuemax=${Math.round(duration || 0)}
      aria-valuenow=${Math.round(shown)} aria-valuetext=${fmtTime(shown)} onKeyDown=${onKey}>
    <div class="bar"><b></b><i></i></div><div class="thumb"></div></div>`;
  if (compact) {
    return html`<div class="prog"><span>${fmtTime(shown)}</span>${bar}<span>${fmtTime(duration)}</span></div>`;
  }
  return html`<div>${bar}<div class="times"><span>${fmtTime(shown)}</span><span>−${fmtTime(Math.max(0, duration - shown))}</span></div></div>`;
}

// iPhone et iPad : le volume appartient aux boutons de l’appareil. Safari accepte l’écriture de
// audio.volume et la relit sans l’appliquer, donc la relecture ne prouve rien ; c’est la plateforme
// qui décide. L’iPad se présente en « MacIntel » : il se reconnaît à ses points de contact.
export const APPLE_TOUCH = (() => {
  if (typeof navigator === 'undefined') return false;
  const ua = navigator.userAgent || '';
  const platform = navigator.platform || '';
  if (/iPhone|iPad|iPod/.test(ua) || /^(iPhone|iPad|iPod)/.test(platform)) return true;
  return platform === 'MacIntel' && (navigator.maxTouchPoints || 0) > 1;
})();

function Volume() {
  const { volume, canSetVolume } = useStore(playerStore, (s) => ({ volume: s.volume, canSetVolume: s.canSetVolume }));
  const lastRef = useRef(1);
  if (APPLE_TOUCH || !canSetVolume) return null;
  const toggleMute = () => {
    if (volume > 0) { lastRef.current = volume; player.setVolume(0); } else player.setVolume(lastRef.current || 1);
  };
  return html`<div class="volume">
    <button class="icon-btn" onClick=${toggleMute} aria-label=${volume > 0 ? 'Couper le son' : 'Rétablir le son'}>
      <${Icon} name=${volume > 0 ? 'volume' : 'volume-off'} /></button>
    <input class="range" type="range" min="0" max="1" step="0.01" value=${volume} style=${{ '--v': `${volume * 100}%` }}
      aria-label="Volume" onInput=${(e) => player.setVolume(parseFloat(e.target.value))} /></div>`;
}

function LikeBtn({ track, size }) {
  if (!track) return null;
  return html`<button class=${'icon-btn' + (track.liked ? ' liked' : '')} style=${size ? { width: size, height: size } : null}
    aria-label=${track.liked ? 'Retirer de la bibliothèque' : 'Liker'} aria-pressed=${track.liked ? 'true' : 'false'}
    onClick=${(e) => { e.stopPropagation(); actions.setLike(track, !track.liked); }}>
    <${Icon} name=${track.liked ? 'heart-fill' : 'heart'} /></button>`;
}

function SleepBtn({ cls = '' }) {
  const mode = useStore(playerStore, (s) => s.sleep.mode);
  return html`<button class=${'icon-btn' + (mode !== 'off' ? ' on' : '') + (cls ? ' ' + cls : '')} onClick=${() => actions.sleepMenu()}
      aria-label=${mode === 'off' ? 'Minuteur de sommeil' : 'Minuteur actif'}><${Icon} name="clock" /></button>`;
}

// `sleep` à faux : la rangée garde ses cinq commandes, le bouton de lecture au milieu (lecture en
// cours sur iPhone, où le minuteur descend dans la rangée d’actions).
function Controls({ big = false, sleep = true }) {
  const s = useStore(playerStore, sel);
  const disabled = !s.track;
  return html`<div class=${big ? 'np-controls' : 'ctl'}>
    <button class=${'icon-btn' + (s.shuffle ? ' on' : '')} onClick=${player.toggleShuffle} aria-pressed=${s.shuffle ? 'true' : 'false'} aria-label="Lecture aléatoire"><${Icon} name="shuffle" /></button>
    <button class="icon-btn" onClick=${player.prev} disabled=${disabled} aria-label="Précédent"><${Icon} name="prev" /></button>
    <button class="play-btn" onClick=${player.toggle} disabled=${disabled} aria-label=${s.playing ? 'Pause' : 'Lecture'}><${Icon} name=${s.playing ? 'pause' : 'play'} /></button>
    <button class="icon-btn" onClick=${() => player.next()} disabled=${disabled} aria-label="Suivant"><${Icon} name="next" /></button>
    ${sleep && html`<${SleepBtn} />`}
    <button class=${'icon-btn' + (s.repeat !== 'off' ? ' on' : '')} onClick=${player.cycleRepeat}
      aria-label=${s.repeat === 'one' ? 'Répéter ce titre' : s.repeat === 'all' ? 'Répéter la file' : 'Répétition désactivée'}>
      <${Icon} name=${s.repeat === 'one' ? 'repeat-one' : 'repeat'} /></button>
  </div>`;
}

// ------------------------------------------------------------------ mini-lecteur (iPhone)
export function MiniPlayer() {
  const s = useStore(playerStore, sel);
  const p = useStore(playerStore, (st) => (st.duration ? st.position / st.duration : 0));
  if (!s.track && !s.pending) return null;
  const t = s.track;
  const lead = ctxLead(s.context);
  // Sans contexte, la partie écoutée prend l’encre de ce qui joue (soleil) : le trait reste coloré.
  return html`<div class="mini" style=${{ '--lead': lead || 'var(--active)' }} role="region" aria-label="Lecteur">
    ${t ? html`
      <button class="tap" onClick=${() => ui.set({ playerOpen: true })} aria-label="Ouvrir la lecture en cours">
        <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} />
        <div class="txt"><div class="t">${t.title}</div><div class="s">${t.artist_credit || t.artist}</div></div>
      </button>
      <${LikeBtn} track=${t} />
      <button aria-haspopup="menu" class="icon-btn" aria-label="Options du morceau" onClick=${() => actions.trackMenu(t)}><${Icon} name="more" /></button>
      <button class="icon-btn" onClick=${player.toggle} aria-label=${s.playing ? 'Pause' : 'Lecture'}><${Icon} name=${s.playing ? 'pause' : 'play'} /></button>
      <div class="track"><i style=${{ '--p': p }}></i></div>` : html`<div></div>`}
    ${s.pending && html`<div class="pending" role="status"><${Ring} value=${s.pending.progress || 0} indeterminate=${!s.pending.progress} />
      <div class="ellipsis"><b>${s.pending.status === 'processing' ? 'Préparation' : 'Téléchargement'}</b> · ${s.pending.title}</div></div>`}
  </div>`;
}

// ------------------------------------------------------------------ barre de lecture (Mac)
// Le bloc de gauche porte le morceau entier (pochette, titre, artiste, album) et ses deux actions,
// le cœur et ses options. Le contexte de lecture n’y est plus répété : il vit en tête de la file
// (panneau), et la ligne de progression garde son encre.
function PanelToggle({ kind, icon, label, disabled = false }) {
  const open = useStore(panelStore, (st) => st.kind === kind);
  return html`<button class="icon-btn panel-toggle" data-panel=${kind} aria-label=${label} aria-pressed=${open ? 'true' : 'false'}
    disabled=${disabled} onClick=${(e) => togglePanel(kind, e)}><${Icon} name=${icon} /></button>`;
}

export function PlayerBar() {
  const s = useStore(playerStore, sel);
  const trackOpen = useStore(panelStore, (st) => st.kind === 'track');
  const t = s.track;
  const lead = ctxLead(s.context);
  return html`<footer class="bar" style=${{ '--lead': lead || 'var(--ink)' }} aria-label="Lecteur">
    <div class="now">
      ${t ? html`
        <button class="now-art" data-panel="track" aria-label="Fiche du morceau" aria-pressed=${trackOpen ? 'true' : 'false'}
          onClick=${(e) => togglePanel('track', e)}>
          <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} /></button>
        <div class="now-txt">
          <div class="t">${t.title}</div>
          <div class="s"><span class="ellipsis">${t.artist_id ? html`<a href=${link('/artiste/' + t.artist_id)}>${t.artist_credit || t.artist}</a>` : (t.artist_credit || t.artist)}${t.album
            ? html` · ${t.album_id ? html`<a href=${link('/album/' + t.album_id)}>${t.album}</a>` : t.album}` : ''}</span></div>
        </div>
        <div class="now-acts">
          <button aria-haspopup="menu" class="icon-btn" aria-label="Options du morceau" onClick=${() => actions.trackMenu(t)}><${Icon} name="more" /></button>
          <${LikeBtn} track=${t} />
        </div>` : s.pending ? html`<${Ring} value=${s.pending.progress || 0} indeterminate=${!s.pending.progress} />
        <div class="t ellipsis">Téléchargement · ${s.pending.title}</div><span></span>` : html`<span></span><div class="s">Rien en lecture</div><span></span>`}
    </div>
    <div class="center"><${Controls} /><${Seek} compact /></div>
    <div class="right">
      <${PanelToggle} kind="lyrics" icon="lyrics" label="Paroles" disabled=${!t || !t.id} />
      <${PanelToggle} kind="queue" icon="queue" label="File d’attente" />
      <button class="icon-btn" aria-label="Lecture en cours" onClick=${() => ui.set({ playerOpen: true })} disabled=${!t}><${Icon} name="expand" /></button>
      <${Volume} />
    </div>
  </footer>`;
}

// ------------------------------------------------------------------ teinte de la pochette (iPhone)
// Le fond de la lecture en cours sur iPhone prend la couleur dominante de la pochette, assombrie
// jusqu’à ce que le texte secondaire (--ink-2, luminance 0,39) garde au moins 5:1 dessus.
const TONE_MAX_LUMINANCE = 0.035;
const toneCache = new Map();

function rgbToHsl(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b); const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  if (max === min) return [0, 0, l];
  const d = max - min;
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  const h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, s, l];
}

function hslToRgb(h, s, l) {
  const k = (n) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n) => l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1));
  return [f(0), f(8), f(4)].map((v) => Math.round(v * 255));
}

function luminance(r, g, b) {
  const c = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * c(r) + 0.7152 * c(g) + 0.0722 * c(b);
}

function darkTone([r, g, b]) {
  const [h, s0] = rgbToHsl(r, g, b);
  const s = Math.min(s0, 0.6);
  let l = 0.3;
  let rgb = hslToRgb(h, s, l);
  while (luminance(...rgb) > TONE_MAX_LUMINANCE && l > 0.04) { l -= 0.01; rgb = hslToRgb(h, s, l); }
  return `rgb(${rgb.join(', ')})`;
}

// Couleur dominante : histogramme de teintes pondéré par la chroma, puis moyenne des pixels de la
// teinte gagnante. Une pochette presque grise garde sa moyenne, donc un fond presque gris.
function dominantColor(img) {
  const N = 24;
  const canvas = document.createElement('canvas');
  canvas.width = N; canvas.height = N;
  const cx = canvas.getContext('2d', { willReadFrequently: true });
  cx.drawImage(img, 0, 0, N, N);
  const data = cx.getImageData(0, 0, N, N).data;
  const bins = Array.from({ length: 12 }, () => ({ w: 0, r: 0, g: 0, b: 0 }));
  let r0 = 0; let g0 = 0; let b0 = 0; let chroma = 0;
  for (let i = 0; i < data.length; i += 4) {
    const r = data[i]; const g = data[i + 1]; const b = data[i + 2];
    r0 += r; g0 += g; b0 += b;
    const [h, s, l] = rgbToHsl(r, g, b);
    const w = s * (1 - Math.abs(2 * l - 1));
    chroma += w;
    const bin = bins[Math.floor(h / 30) % 12];
    bin.w += w; bin.r += r * w; bin.g += g * w; bin.b += b * w;
  }
  const n = data.length / 4;
  if (chroma / n < 0.06) return [r0 / n, g0 / n, b0 / n].map(Math.round);
  const top = bins.reduce((a, c) => (c.w > a.w ? c : a));
  return [top.r / top.w, top.g / top.w, top.b / top.w].map(Math.round);
}

const hexRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
// Pochette de remplacement : la même encre que la bande qu’elle dessine (voir Cover).
const placeholderTone = (seed) => darkTone(hexRgb(bandFor(seed || '?').lead));

function useCoverTone(src, seed, enabled) {
  const [tone, setTone] = useState(null);
  useEffect(() => {
    if (!enabled) return undefined;
    if (!src) { setTone(placeholderTone(seed)); return undefined; }
    if (toneCache.has(src)) { setTone(toneCache.get(src)); return undefined; }
    let live = true;
    const img = new Image();
    img.decoding = 'async';
    img.onload = () => {
      let value;
      try { value = darkTone(dominantColor(img)); } catch { value = placeholderTone(seed); }
      toneCache.set(src, value);
      if (live) setTone(value);
    };
    img.onerror = () => { if (live) setTone(placeholderTone(seed)); };
    img.src = src;
    return () => { live = false; };
  }, [src, seed, enabled]);
  return enabled ? tone : null;
}

// ------------------------------------------------------------------ lecture en cours (plein écran)
// Deux compositions, tranchées par la largeur (même seuil que la coque, 900 px) :
// - Mac : en-tête « Depuis » avec la bande et les options, commandes sur six boutons, rangée
//   paroles, volume et file. Inchangée.
// - iPhone : en-tête réduit au nom de la source ; titre, artiste et album centrés, sans icône ;
//   cinq commandes, le bouton de lecture au milieu, sur l’axe de la pochette ; dessous, cinq actions
//   sur la même grille, chacune sous une commande : paroles, file d’attente, cœur (sous le play),
//   options, minuteur ; fond teinté par la pochette. Le volume n’existe que hors iPhone et iPad
//   (fenêtre étroite d’un ordinateur) : il prend alors sa propre ligne, sous les actions.

// ------------------------------------------------------------------ geste : changer de morceau
// Le doigt posé sur la pochette ou le titre change de morceau : à gauche le suivant, à droite le
// précédent, au relâchement seulement (rien ne bouge pendant le geste). L’axe le plus long tranche
// entre ce balayage et la fermeture, vers le bas ; parti du curseur de la piste, le doigt ne fait
// que déplacer la lecture, et posé sur une poignée de la file il ne fait rien. Les deux actions
// sont celles des boutons Précédent et Suivant.
const SWIPE_ZONE = '.np-art, .np-meta';
const SWIPE_X = 60;
const CLOSE_Y = 120;

export function PlayerSheet() {
  const open = useStore(ui, (st) => st.playerOpen);
  const s = useStore(playerStore, sel);
  const t = s.track;
  const lead = ctxLead(s.context);
  const wide = useWide();
  const phone = !wide;
  const tone = useCoverTone(t ? t.cover : null, t ? (t.album || t.artist) : null, open && phone && !!t);
  const startY = useRef(null);
  const grab = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') ui.set({ playerOpen: false }); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);
  const close = () => ui.set({ playerOpen: false });
  const goto = (path) => { close(); navigate(path); };
  // Le geste se lit au relâchement : posé, on note d’où part le doigt ; levé, on tranche.
  const touchStart = (e) => {
    const t0 = e.touches[0];
    const onGrip = e.target.closest('.grip');
    startY.current = onGrip ? null : t0.clientY;
    grab.current = !onGrip && e.target.closest(SWIPE_ZONE) ? { x: t0.clientX, y: t0.clientY } : null;
  };
  const touchEnd = (e) => {
    const t0 = e.changedTouches[0];
    const y0 = startY.current;
    const g = grab.current;
    startY.current = null;
    grab.current = null;
    if (g) {
      const dx = t0.clientX - g.x;
      const dy = t0.clientY - g.y;
      if (Math.abs(dx) > SWIPE_X && Math.abs(dx) > Math.abs(dy)) {
        if (dx < 0) player.next();
        else player.prev();
        return;
      }
    }
    if (y0 !== null && t0.clientY - y0 > CLOSE_Y && e.currentTarget.scrollTop <= 0) close();
  };
  const style = phone && tone ? { '--lead': lead || 'var(--ink)', '--np-tone': tone } : { '--lead': lead || 'var(--ink)' };
  const ctxName = s.context && s.context.name;
  const more = t && html`<button aria-haspopup="menu" class="icon-btn" onClick=${() => actions.trackMenu(t)} aria-label="Options du morceau"><${Icon} name="more" /></button>`;
  return html`<div class=${'sheet-player' + (open ? ' open' : '')} style=${style} aria-hidden=${open ? 'false' : 'true'}
      onTouchStart=${touchStart} onTouchEnd=${touchEnd}>
    <div class="tint"></div>
    ${open && t && html`<div class="np">
      <div class="np-top">
        <button class="icon-btn" onClick=${close} aria-label="Fermer la lecture en cours"><${Icon} name="chevron-down" /></button>
        ${phone
          ? html`<div class="ctx">${ctxName ? html`<b>${ctxName}</b>` : null}</div>`
          : html`<div class="ctx">${ctxName ? html`<small>Depuis</small><b><span>${s.context.name}</span></b>` : html`<b>Lecture en cours</b>`}</div>
        ${more}`}
      </div>
      <div class="np-main">
        <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} class="np-art" eager />
        <div class="np-meta">
          <div class="txt">
            <div class="t">${t.album_id
              ? html`<a href=${link('/album/' + t.album_id)} onClick=${(e) => { e.preventDefault(); goto('/album/' + t.album_id); }}>${t.title}</a>`
              : t.title}</div>
            <div class="s">${t.artist_id ? html`<a href=${link('/artiste/' + t.artist_id)} onClick=${(e) => { e.preventDefault(); goto('/artiste/' + t.artist_id); }}>${t.artist_credit || t.artist}</a>` : t.artist}
              ${t.album && t.album_id ? html` · <a href=${link('/album/' + t.album_id)} onClick=${(e) => { e.preventDefault(); goto('/album/' + t.album_id); }}>${t.album}</a>` : ''}</div>
          </div>
          ${wide && html`<${LikeBtn} track=${t} size="48px" />`}
        </div>
        <${Seek} />
        <${Controls} big sleep=${wide} />
        ${phone ? html`<div class="np-extra np-actions">
          <button class="icon-btn" aria-label="Paroles" onClick=${(e) => showLyrics(t, e)} disabled=${!t.id}><${Icon} name="lyrics" /></button>
          <button class="icon-btn" aria-label="File d’attente" onClick=${(e) => showQueue(e)}><${Icon} name="queue" /></button>
          <${LikeBtn} track=${t} />
          ${more}
          <${SleepBtn} /></div>
          ${!APPLE_TOUCH && html`<div class="np-volume"><${Volume} /></div>`}`
        : html`<div class=${'np-extra' + (APPLE_TOUCH ? ' solo' : '')}>
          <button class="icon-btn" aria-label="Paroles" onClick=${(e) => showLyrics(t, e)} disabled=${!t.id}><${Icon} name="lyrics" /></button>
          ${!APPLE_TOUCH && html`<${Volume} />
          <button class="icon-btn" aria-label="File d’attente" onClick=${(e) => showQueue(e)}><${Icon} name="queue" /></button>`}</div>`}
      </div>
      <div class="np-queue"><div class="head"><h2>À suivre</h2></div><${QueueList} limit=${12} /></div>
    </div>`}
  </div>`;
}
