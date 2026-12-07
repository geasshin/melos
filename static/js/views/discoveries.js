// Découvertes de la semaine : des titres du catalogue que la bibliothèque n’a pas, choisis par le Mac
// à partir des artistes que tu écoutes le plus. Les deux gestes du catalogue, rien d’autre :
// toucher un titre l’écoute (le Mac le télécharge et le joue, sans le garder), le cœur le garde.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError } from '../store.js';
import { useApi, Cover, Ring, Section, TopBar, Loader, ErrorNotice, Empty } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import { link } from '../router.js';
import { fmtTime } from '../fmt.js';
import { keepTrack, proxied, nameKey } from './deezer-album.js';

const CONTEXT = { type: 'discoveries', name: 'Découvertes' };
// Les états « en cours » de la file du serveur (melos/dlqueue.py, ACTIVE).
const ACTIVE = ['queued', 'searching', 'downloading', 'processing'];

// L’état partagé d’une sélection : téléchargements en cours, titres devenus locaux, cœurs posés.
function useDiscoveries() {
  const res = useApi('/api/discoveries', { watchLibrary: false });
  const [states, setStates] = useState({});
  const [owned, setOwned] = useState({});
  const [liked, setLiked] = useState(() => new Set());
  const items = (res.data && res.data.items) || [];

  const listen = async (it) => {
    const local = owned[it.id] || it.in_library;
    if (local) {
      try { const { track } = await api.get(`/api/tracks/${local}`); player.playTrack(track, CONTEXT); } catch (err) { toastError(err); }
      return;
    }
    if (states[it.id] && ACTIVE.includes(states[it.id].status)) return;
    setStates((s) => ({ ...s, [it.id]: { status: 'queued', progress: 0 } }));
    try {
      const d = await player.downloadAndPlay({ title: it.title, artist: it.artist, album: it.album, duration: it.duration,
        isrc: it.isrc, thumbnail_raw: it.cover, like: false },
      { context: CONTEXT, onUpdate: (dl) => setStates((s) => ({ ...s, [it.id]: { status: dl.status, progress: dl.progress } })) });
      if (d && d.track_id) setOwned((o) => ({ ...o, [it.id]: d.track_id }));
    } catch { setStates((s) => ({ ...s, [it.id]: { status: 'error' } })); }
  };

  const keep = async (it) => {
    if (liked.has(it.id)) return;
    setLiked((prev) => new Set(prev).add(it.id));
    try {
      const local = owned[it.id] || it.in_library;
      if (local) {
        await api.post(`/api/tracks/${local}/like`, { liked: true });
        toast(`« ${it.title} » rejoint ta bibliothèque`);
      } else {
        await keepTrack({ title: it.title, artist: it.artist, album: it.album, duration: it.duration, isrc: it.isrc, thumbnail_raw: it.cover });
      }
    } catch (err) {
      setLiked((prev) => { const next = new Set(prev); next.delete(it.id); return next; });
      toastError(err);
    }
  };

  return { ...res, items, states, owned, liked, listen, keep };
}

// L’album n’apparaît que s’il dit autre chose que le titre : un single porte souvent le même nom.
function albumOf(it) {
  const a = nameKey(it.album);
  const t = nameKey(it.title);
  return a && a !== t && !t.startsWith(a) && !a.startsWith(t) ? it.album : null;
}

function DiscoveryRow({ it, state, local, liked, onListen, onKeep }) {
  const now = useStore(playerStore, (s) => ({ id: (s.queue[s.index] || {}).id, playing: s.playing }));
  const busy = state && ACTIVE.includes(state.status);
  const current = local && now.id === local;
  return html`<div class=${'crow' + (busy ? ' busy' : '') + (current ? ' current' : '')} role="button" tabindex="0"
      aria-label=${`Écouter ${it.title}`} onClick=${() => onListen(it)} onKeyDown=${(e) => { if (e.key === 'Enter') onListen(it); }}>
    <div class="crow-art">
      <${Cover} src=${proxied(it.cover)} title=${it.album || it.title} seed=${it.album || it.artist} />
      ${busy ? html`<span class="crow-play"><${Ring} value=${state.progress || 0} indeterminate=${!state.progress} size=${22} /></span>`
        : html`<span class="crow-play" aria-hidden="true"><${Icon} name=${current && now.playing ? 'pause' : 'play'} /></span>`}
    </div>
    <div class="txt">
      <div class="t">${it.title}</div>
      <div class="s">${it.artist}${albumOf(it) ? ' · ' + albumOf(it) : ''}</div>
    </div>
    <div class="state">
      <span class="num">${fmtTime(it.duration)}</span>
      <button class=${'icon-btn' + (liked ? ' liked' : '')} aria-pressed=${liked ? 'true' : 'false'}
        aria-label=${liked ? `${it.title} est dans ta bibliothèque` : `Aimer ${it.title} et le garder`}
        onClick=${(e) => { e.stopPropagation(); onKeep(it); }}><${Icon} name=${liked ? 'heart-fill' : 'heart'} /></button>
    </div>
  </div>`;
}

// La page : toute la sélection de la semaine.
export function DiscoveriesView() {
  const d = useDiscoveries();
  const head = html`<${TopBar} title="Découvertes" back />`;
  if (d.loading && !d.data) return html`${head}<${Loader} text="Le Mac prépare ta sélection…" />`;
  if (d.error && !d.data) return html`${head}<${ErrorNotice} error=${d.error} retry=${d.reload} />`;
  if (!d.items.length) {
    return html`${head}<${Empty} title="Pas de découvertes cette semaine">
      <a class="btn btn-secondary" href=${link('/recherche')}><${Icon} name="search" />Chercher</a></${Empty}>`;
  }
  return html`${head}
    <div class="discoveries">${d.items.map((it) => html`<${DiscoveryRow} key=${it.id} it=${it} state=${d.states[it.id]}
      local=${d.owned[it.id] || it.in_library} liked=${d.liked.has(it.id)} onListen=${d.listen} onKeep=${d.keep} />`)}</div>`;
}

// La section de l’accueil : une rangée de pochettes ; toucher écoute, « Toutes » ouvre la page.
export function DiscoveriesSection() {
  const d = useDiscoveries();
  if (!d.items.length) return null;
  return html`<${Section} title="Découvertes" more="Toutes" href=${link('/decouvertes')}>
    <div class="rail">${d.items.slice(0, 10).map((it) => {
      const st = d.states[it.id];
      const busy = st && ACTIVE.includes(st.status);
      return html`<button key=${it.id} class=${'tile' + (busy ? ' busy' : '')} aria-label=${`Écouter ${it.title}, ${it.artist}`} onClick=${() => d.listen(it)}>
        <div class="tile-art"><${Cover} src=${proxied(it.cover)} title=${it.album || it.title} seed=${it.album || it.artist} />
          ${busy && html`<span class="tile-ring"><${Ring} value=${st.progress || 0} indeterminate=${!st.progress} size=${28} /></span>`}</div>
        <div><div class="t">${it.title}</div><div class="s">${it.artist}</div></div></button>`;
    })}</div></${Section}>`;
}
