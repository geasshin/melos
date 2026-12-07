// Panneau de droite (Mac, 900 px et plus) : paroles, file d’attente, fiche du morceau en cours.
// Un seul contenu à la fois, refermable, et l’état survit à la navigation : la page centrale change,
// le panneau reste. Sur iPhone, les mêmes entrées ouvrent la feuille des paroles ou la page de la file.
import { html, useState, useEffect, useRef } from './h.js';
import { Icon } from './icons.js';
import { ui, useStore, createStore, openSheet } from './store.js';
import { playerStore } from './player.js';
import * as player from './player.js';
import { useApi, Cover, ErrorNotice, RowArt, BandChip, Loader } from './ui.js';
import { link, navigate } from './router.js';
import { fmtTime, plural } from './fmt.js';

const WIDE = '(min-width: 900px)';
const KEY = 'melos-panel';
const KINDS = ['lyrics', 'queue', 'track'];
const TITLES = { lyrics: 'Paroles', queue: 'File d’attente', track: 'Morceau' };
// Au-delà, la file se lit en entier sur sa page (/file) : le panneau en montre le début.
const QUEUE_LIMIT = 50;

function savedKind() {
  try { const k = localStorage.getItem(KEY); return KINDS.includes(k) ? k : null; } catch { return null; }
}

// kind : contenu ouvert (null = fermé). track : paroles d’un titre précis, ouvertes depuis son menu ;
// null, les paroles suivent ce qui joue.
export const panelStore = createStore({ kind: savedKind(), track: null });
let trigger = null;

function persist(kind) {
  try { if (kind) localStorage.setItem(KEY, kind); else localStorage.removeItem(KEY); } catch { /* navigation privée */ }
}

export const isWide = () => window.matchMedia(WIDE).matches;

export function useWide() {
  const [wide, setWide] = useState(isWide);
  useEffect(() => {
    const mq = window.matchMedia(WIDE);
    const on = () => setWide(mq.matches);
    mq.addEventListener('change', on);
    on();
    return () => mq.removeEventListener('change', on);
  }, []);
  return wide;
}

// Au clavier (Entrée, Espace : `detail` vaut 0), le focus entre dans le panneau ; à la souris, il
// reste sur le bouton, qui ne s’allume pas d’un anneau qu’on n’a pas demandé.
function focusPanelSoon() {
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const box = document.querySelector('.panel');
    if (box) box.focus({ preventScroll: true });
  }));
}

export function openPanel(kind, { track = null, from = null, keyboard = false } = {}) {
  trigger = from || null;
  if (!from) {
    // Ouvert depuis un menu : la feuille rend le focus à son déclencheur en se fermant, c’est lui
    // qui le récupérera quand le panneau se fermera à son tour.
    setTimeout(() => {
      const el = document.activeElement;
      if (!trigger && el && el !== document.body && !el.closest('.panel')) trigger = el;
    }, 0);
  }
  panelStore.set({ kind, track });
  persist(kind);
  if (keyboard) focusPanelSoon();
}

export function closePanel({ restoreFocus = false } = {}) {
  const { kind } = panelStore.get();
  if (!kind) return;
  panelStore.set({ kind: null, track: null });
  persist(null);
  if (restoreFocus) {
    const alive = trigger && trigger.isConnected && trigger.offsetParent !== null;
    const el = alive ? trigger : document.querySelector(`[data-panel="${kind}"]`);
    if (el) el.focus({ preventScroll: true });
  }
  trigger = null;
}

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
  if (c.type === 'discoveries') return '/decouvertes';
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
export function QueueList({ limit }) {
  const { queue, index } = useStore(playerStore, (st) => ({ queue: st.queue, index: st.index }));
  const upcoming = queue.slice(index + 1, limit ? index + 1 + limit : undefined);
  if (!upcoming.length) return html`<p class="muted queue-none">Rien à suivre. Lance un album, une playlist ou un mix.</p>`;
  return html`<div class="tracks">${upcoming.map((t, k) => {
    const i = index + 1 + k;
    return html`<div class="trow" key=${t.id + ':' + i} role="button" tabindex="0" onClick=${() => player.jump(i)}
        onKeyDown=${(e) => { if (e.key === 'Enter') player.jump(i); }}>
      <${RowArt} track=${t} />
      <div class="txt"><div class="t">${t.title}</div><div class="s"><span class="ellipsis">${t.artist_credit || t.artist}</span></div></div>
      <div class="end">
        <button class="icon-btn" aria-label=${`Monter ${t.title}`} onClick=${(e) => { e.stopPropagation(); player.move(i, Math.max(index + 1, i - 1)); }} disabled=${i === index + 1}><${Icon} name="up" /></button>
        <button class="icon-btn" aria-label=${`Retirer ${t.title} de la file`} onClick=${(e) => { e.stopPropagation(); player.removeAt(i); }}><${Icon} name="close" /></button>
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
      ${href ? html`<a href=${link(href)}><${BandChip} seed=${ctx.name} hue=${ctx.hue} /><span class="ellipsis">${ctx.name}</span></a>`
        : html`<span><${BandChip} seed=${ctx.name} hue=${ctx.hue} /><span class="ellipsis">${ctx.name}</span></span>`}
    </div>`}
    <div class="panel-sec"><h3>En cours</h3></div>
    <div class="trow playing" role="button" tabindex="0" onClick=${player.toggle} onKeyDown=${(e) => { if (e.key === 'Enter') player.toggle(); }}
      aria-label=${`${s.playing ? 'Mettre en pause' : 'Reprendre'} ${cur.title}`}>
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

// ------------------------------------------------------------------ le panneau
export function Panel() {
  const wide = useWide();
  const { kind, track: pin } = useStore(panelStore, (s) => ({ kind: s.kind, track: s.track }));
  const cur = useStore(playerStore, (s) => s.queue[s.index] || null);
  // Des paroles ouvertes sur un autre titre rejoignent la lecture quand ce titre se met à jouer.
  useEffect(() => {
    if (pin && cur && pin.id === cur.id) panelStore.set({ track: null });
  }, [pin && pin.id, cur && cur.id]);
  useEffect(() => {
    if (!kind || !wide) return undefined;
    const onKey = (e) => {
      if (e.key !== 'Escape') return;
      // Une feuille ou la lecture plein écran se ferment d’abord : Échap ne ferme qu’une chose à la fois.
      if (document.querySelector('.sheet, .sheet-player.open')) return;
      closePanel({ restoreFocus: true });
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [kind, wide]);
  if (!kind || !wide) return null;
  const shown = pin || cur;
  return html`<aside class="panel" aria-label=${TITLES[kind]} tabindex="-1" data-kind=${kind}>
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
  </aside>`;
}
