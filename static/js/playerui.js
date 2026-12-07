// Interface du lecteur : mini-lecteur (iPhone), barre (Mac), lecture en cours (plein écran), file d’attente.
import { html, useState, useRef, useEffect } from './h.js';
import { Icon } from './icons.js';
import { ui, useStore } from './store.js';
import { playerStore } from './player.js';
import * as player from './player.js';
import * as actions from './actions.js';
import { Cover, BandChip, Ring, RowArt } from './ui.js';
import { bandFor, fmtTime } from './fmt.js';
import { link, navigate } from './router.js';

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

function contextHref(c) {
  if (!c || !c.type) return null;
  const map = { album: '/album/', artist: '/artiste/', playlist: '/playlist/', mix: '/mix/' };
  if (map[c.type] && c.id) return map[c.type] + c.id;
  if (c.type === 'liked') return '/likes';
  if (c.type === 'radar') return '/radar';
  if (c.type === 'library') return '/bibliotheque';
  return null;
}

function ContextLabel({ context }) {
  if (!context || !context.name) return null;
  const href = contextHref(context);
  const inner = html`<${BandChip} seed=${context.name} hue=${context.hue} /><span>${context.name}</span>`;
  return href ? html`<a href=${link(href)} class="ctx-chip">${inner}</a>` : html`<span class="ctx-chip">${inner}</span>`;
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

function Volume() {
  const { volume, canSetVolume } = useStore(playerStore, (s) => ({ volume: s.volume, canSetVolume: s.canSetVolume }));
  const lastRef = useRef(1);
  if (!canSetVolume) return null;
  const toggleMute = () => {
    if (volume > 0) { lastRef.current = volume; player.setVolume(0); } else player.setVolume(lastRef.current || 1);
  };
  return html`<div class="volume">
    <button class="icon-btn" style=${{ width: '32px', height: '32px' }} onClick=${toggleMute} aria-label=${volume > 0 ? 'Couper le son' : 'Rétablir le son'}>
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

function Controls({ big = false }) {
  const s = useStore(playerStore, sel);
  const disabled = !s.track;
  return html`<div class=${big ? 'np-controls' : 'ctl'}>
    <button class=${'icon-btn' + (s.shuffle ? ' on' : '')} onClick=${player.toggleShuffle} aria-pressed=${s.shuffle ? 'true' : 'false'} aria-label="Lecture aléatoire"><${Icon} name="shuffle" /></button>
    <button class="icon-btn" onClick=${player.prev} disabled=${disabled} aria-label="Précédent"><${Icon} name="prev" /></button>
    <button class="play-btn" onClick=${player.toggle} disabled=${disabled} aria-label=${s.playing ? 'Pause' : 'Lecture'}><${Icon} name=${s.playing ? 'pause' : 'play'} /></button>
    <button class="icon-btn" onClick=${() => player.next()} disabled=${disabled} aria-label="Suivant"><${Icon} name="next" /></button>
    <button class=${'icon-btn' + (s.sleep.mode !== 'off' ? ' on' : '')} onClick=${() => actions.sleepMenu()}
      aria-label=${s.sleep.mode === 'off' ? 'Minuteur de sommeil' : 'Minuteur actif'}><${Icon} name="clock" /></button>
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
      <button class="tap" style=${{ display: 'contents' }} onClick=${() => ui.set({ playerOpen: true })} aria-label="Ouvrir la lecture en cours">
        <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} />
        <div class="txt"><div class="t">${t.title}</div><div class="s">${t.artist_credit || t.artist}</div></div>
      </button>
      <${LikeBtn} track=${t} />
      <button class="icon-btn" aria-label="Options du morceau" onClick=${() => actions.trackMenu(t)}><${Icon} name="more" /></button>
      <button class="icon-btn" onClick=${player.toggle} aria-label=${s.playing ? 'Pause' : 'Lecture'}><${Icon} name=${s.playing ? 'pause' : 'play'} /></button>
      <div class="track"><i style=${{ '--p': p }}></i></div>` : html`<div></div>`}
    ${s.pending && html`<div class="pending" role="status"><${Ring} value=${s.pending.progress || 0} indeterminate=${!s.pending.progress} />
      <div class="ellipsis"><b>${s.pending.status === 'processing' ? 'Préparation' : 'Téléchargement'}</b> · ${s.pending.title}</div></div>`}
  </div>`;
}

// ------------------------------------------------------------------ barre de lecture (Mac)
export function PlayerBar() {
  const s = useStore(playerStore, sel);
  const t = s.track;
  const lead = ctxLead(s.context);
  return html`<footer class="bar" style=${{ '--lead': lead || '#f1f0ec' }} aria-label="Lecteur">
    <div class="now">
      ${t ? html`
        <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} />
        <div style=${{ minWidth: 0 }}>
          <div class="t">${t.album_id ? html`<a href=${link('/album/' + t.album_id)}>${t.title}</a>` : t.title}</div>
          <div class="s"><span class="ellipsis">${t.artist_id ? html`<a href=${link('/artiste/' + t.artist_id)}>${t.artist_credit || t.artist}</a>` : t.artist}</span></div>
        </div>
        <${LikeBtn} track=${t} />` : s.pending ? html`<${Ring} value=${s.pending.progress || 0} indeterminate=${!s.pending.progress} />
        <div class="t ellipsis">Téléchargement · ${s.pending.title}</div><span></span>` : html`<span></span><div class="s">Rien en lecture</div><span></span>`}
    </div>
    <div class="center"><${Controls} /><${Seek} compact /></div>
    <div class="right">
      ${s.context && html`<${ContextLabel} context=${s.context} />`}
      ${t && html`<button class="icon-btn" aria-label="Options du morceau" onClick=${() => actions.trackMenu(t)}><${Icon} name="more" /></button>`}
      <button class="icon-btn" aria-label="File d’attente" onClick=${() => navigate('/file')}><${Icon} name="queue" /></button>
      <button class="icon-btn" aria-label="Lecture en cours" onClick=${() => ui.set({ playerOpen: true })} disabled=${!t}><${Icon} name="expand" /></button>
      <${Volume} />
    </div>
  </footer>`;
}

// ------------------------------------------------------------------ file d’attente
export function QueueList({ limit }) {
  const { queue, index } = useStore(playerStore, (st) => ({ queue: st.queue, index: st.index }));
  const upcoming = queue.slice(index + 1, limit ? index + 1 + limit : undefined);
  if (!upcoming.length) return html`<p class="muted" style=${{ padding: '8px 0', fontSize: '13px' }}>Rien à suivre. Lance un album, une playlist ou un mix.</p>`;
  return html`<div class="tracks">${upcoming.map((t, k) => {
    const i = index + 1 + k;
    return html`<div class="trow" key=${t.id + ':' + i} role="button" tabindex="0" onClick=${() => player.jump(i)}>
      <${RowArt} track=${t} />
      <div class="txt"><div class="t">${t.title}</div><div class="s"><span class="ellipsis">${t.artist_credit || t.artist}</span></div></div>
      <div class="end">
        <button class="icon-btn" aria-label="Monter" onClick=${(e) => { e.stopPropagation(); player.move(i, Math.max(index + 1, i - 1)); }} disabled=${i === index + 1}><${Icon} name="up" /></button>
        <button class="icon-btn" aria-label="Retirer de la file" onClick=${(e) => { e.stopPropagation(); player.removeAt(i); }}><${Icon} name="close" /></button>
      </div>
    </div>`;
  })}</div>`;
}

// ------------------------------------------------------------------ lecture en cours (plein écran)
export function PlayerSheet() {
  const open = useStore(ui, (st) => st.playerOpen);
  const s = useStore(playerStore, sel);
  const t = s.track;
  const lead = ctxLead(s.context);
  const startY = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') ui.set({ playerOpen: false }); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);
  const close = () => ui.set({ playerOpen: false });
  const goto = (path) => { close(); navigate(path); };
  return html`<div class=${'sheet-player' + (open ? ' open' : '')} style=${{ '--lead': lead || '#f1f0ec' }} aria-hidden=${open ? 'false' : 'true'}
      onTouchStart=${(e) => { startY.current = e.touches[0].clientY; }}
      onTouchEnd=${(e) => { if (startY.current !== null && e.changedTouches[0].clientY - startY.current > 120 && e.currentTarget.scrollTop <= 0) close(); startY.current = null; }}>
    <div class="tint"></div>
    ${open && t && html`<div class="np">
      <div class="np-top">
        <button class="icon-btn" onClick=${close} aria-label="Fermer la lecture en cours"><${Icon} name="chevron-down" /></button>
        <div class="ctx">${s.context && s.context.name ? html`<small>Depuis</small><b><${BandChip} seed=${s.context.name} hue=${s.context.hue} /><span>${s.context.name}</span></b>` : html`<b>Lecture en cours</b>`}</div>
        <button class="icon-btn" onClick=${() => actions.trackMenu(t)} aria-label="Options du morceau"><${Icon} name="more" /></button>
      </div>
      <div class="np-main">
        <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} class="np-art" eager />
        <div class="np-meta">
          <div style=${{ minWidth: 0 }}>
            <div class="t">${t.title}</div>
            <div class="s">${t.artist_id ? html`<a href=${link('/artiste/' + t.artist_id)} onClick=${(e) => { e.preventDefault(); goto('/artiste/' + t.artist_id); }}>${t.artist_credit || t.artist}</a>` : t.artist}
              ${t.album && t.album_id ? html` · <a href=${link('/album/' + t.album_id)} onClick=${(e) => { e.preventDefault(); goto('/album/' + t.album_id); }}>${t.album}</a>` : ''}</div>
          </div>
          <${LikeBtn} track=${t} size="48px" />
        </div>
        <${Seek} />
        <${Controls} big />
        <div class="np-extra"><${Volume} /><span></span>
          <button class="btn btn-sm btn-ghost" onClick=${() => goto('/file')}><${Icon} name="queue" />File d’attente</button></div>
      </div>
      <div class="np-queue"><div class="head"><h2>À suivre</h2></div><${QueueList} limit=${12} /></div>
    </div>`}
  </div>`;
}
