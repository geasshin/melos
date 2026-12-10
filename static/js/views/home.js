// Accueil (décision du 10 décembre 2026) : Reprendre, Mix du jour, Tes playlists, Albums écoutés
// récemment, Mes mix, Radar. « Ajouts récents » est parti : ses titres sont dans le mix Nouveautés.
import { html } from '../h.js';
import { Icon } from '../icons.js';
import { ui, useStore, openSheet } from '../store.js';
import { api } from '../api.js';
import { toast, toastError } from '../store.js';
import { useApi, Section, MixCard, Tile, Cover, Artwork, Loader, ErrorNotice, Empty, Logo } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { link } from '../router.js';
import { plural } from '../fmt.js';
import { offlineStore, device } from '../offline.js';
import { trackMenu } from '../actions.js';
import { usePageDrag } from '../panel.js';

// Le Mac se tait : l’accueil montre ce qui se joue sans lui, ce qui est sur l’appareil.
function OnDevice() {
  const colls = useStore(offlineStore, (s) => s.collections);
  const d = device();
  const href = (c) => (c.kind === 'album' ? '/album/' + c.id : c.kind === 'playlist' ? '/playlist/' + c.id
    : c.kind === 'mix' ? '/mix/' + c.id : c.kind === 'custom-mix' ? '/mes-mix/' + c.id : '/bibliotheque');
  return html`<${Section} title=${d.here} more="Tout voir" href=${link('/appareil')}>
    <div class="rail">${colls.map((c) => html`<${Tile} key=${c.key} href=${link(href(c))} cover=${c.cover} title=${c.name}
      subtitle=${plural(c.trackIds.length, 'titre', 'titres')} />`)}</div></${Section}>`;
}

// Mes mix : des artistes choisis, retissés chaque jour par le serveur. Une carte par mix, avec la
// mosaïque de ses artistes, qui ouvre sa page ; sur Mac, le play au survol le lance d’ici.
async function playCustomMix(m) {
  try {
    const d = await api.get(`/api/custom-mixes/${m.id}`);
    if (!d.tracks || !d.tracks.length) { toast('Ce mix est vide pour l’instant'); return; }
    player.playList(d.tracks, 0, { type: 'custom-mix', id: m.id, name: m.name });
  } catch (err) { toastError(err); }
}

function MesMix() {
  const { data } = useApi('/api/custom-mixes');
  const items = (data && data.items) || [];
  return html`<div class="section">
    <div class="section-head">
      <h2 class="sec-title">Mes mix</h2>
      <button class="icon-btn" aria-label="Nouveau mix" onClick=${() => openSheet('new-custom-mix', {})}><${Icon} name="plus" /></button>
    </div>
    ${items.length ? html`<div class="rail">${items.map((m) => html`<${Tile} key=${m.id} href=${link('/mes-mix/' + m.id)} title=${m.name}
        art=${html`<${Artwork} image=${m.image} pictures=${m.pictures} covers=${m.covers} name=${m.name} />`}
        subtitle=${(m.artists || []).map((a) => a.name).join(', ') || plural(m.track_count || 0, 'titre', 'titres')}
        onPlay=${m.track_count ? () => playCustomMix(m) : null} />`)}</div>`
      : html`<p class="muted section-empty">Aucun mix pour l’instant.</p>`}
  </div>`;
}

function Header() {
  const dl = useStore(ui, (s) => s.downloads);
  const upd = useApi('/api/update');
  const pending = (dl.active || 0) + (dl.choice || 0);
  return html`<header class="topbar">
    <a class="wordmark" href=${link('/')}><${Logo} />Melos</a>
    <span class="hide-mobile grow"></span>
    <div class="hide-desktop topbar-acts">
      ${upd.data && upd.data.available && html`<a class="icon-btn icon-update" href=${link('/reglages')} aria-label="Mise à jour de Melos disponible"><${Icon} name="refresh" /></a>`}
      <a class="icon-btn solid" href=${link('/telechargements')} aria-label=${pending ? `Téléchargements, ${pending} en cours` : 'Téléchargements'}>
        <${Icon} name="inbox" />${pending ? html`<span class="dot">${pending}</span>` : ''}</a>
      <a class="icon-btn solid" href=${link('/reglages')} aria-label="Réglages"><${Icon} name="settings" /></a>
    </div>
  </header>`;
}

// Reprendre : un seul flux, du plus récent au plus ancien, et chaque carte dit ce qu’elle est.
const KIND_LABEL = { track: 'Titre', album: 'Album', playlist: 'Playlist', mix: 'Mix' };

// Un titre se lance au toucher et démarre la file des titres de Reprendre ; son clic droit ouvre son
// menu, et il se glisse vers le panneau, qui ouvre ses paroles.
function TrackCard({ entry, list, index }) {
  const t = entry.track;
  const nowId = useStore(playerStore, (s) => (s.queue[s.index] || {}).id);
  const drag = usePageDrag('track', t.id, t);
  const play = () => {
    // Déjà en cours depuis Reprendre : le toucher met en pause. Joué ailleurs : la file des réécoutés part.
    const ctx = playerStore.get().context;
    if (t.id === nowId && ctx && ctx.type === 'recent') { player.toggle(); return; }
    player.playList(list, index, { type: 'recent', name: 'Écoutés récemment' }, { chosen: true });
  };
  return html`<div class=${'tile' + (t.id === nowId ? ' playing' : '')} role="button" tabindex="0" ...${drag}
      aria-label=${`Écouter ${t.title}, ${entry.subtitle || ''}`}
      onClick=${play} onKeyDown=${(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); play(); } }}
      onContextMenu=${(e) => { e.preventDefault(); trackMenu(t); }}>
    <${Cover} src=${entry.cover} title=${t.album || t.title} seed=${t.album || t.artist} />
    <div><div class="t">${entry.name}</div><div class="s">${entry.subtitle}</div><div class="tile-type">${KIND_LABEL.track}</div></div>
  </div>`;
}

function Resume({ entries }) {
  const tracks = entries.filter((e) => e.kind === 'track').map((e) => e.track);
  return html`<div class="rail resume">${entries.map((e) => (e.kind === 'track'
    ? html`<${TrackCard} key=${'track' + e.id} entry=${e} list=${tracks} index=${tracks.indexOf(e.track)} />`
    : html`<${Tile} key=${e.kind + e.id} href=${link(e.href)} title=${e.name} subtitle=${e.subtitle}
        art=${e.kind === 'album' ? null : html`<${Artwork} image=${e.cover} pictures=${e.pictures} covers=${e.covers} name=${e.name} />`}
        cover=${e.cover} seed=${e.name} extra=${html`<div class="tile-type">${KIND_LABEL[e.kind]}</div>`} />`))}</div>`;
}

export function HomeView() {
  const { data, error, loading, reload } = useApi('/api/home');
  const keptCount = useStore(offlineStore, (s) => s.collections.length);
  if (loading && !data) return html`<${Header} /><${Loader} />`;
  if (error && !data) {
    if (error.code === 'offline' && keptCount) return html`<${Header} /><${OnDevice} />`;
    return html`<${Header} /><${ErrorNotice} error=${error} retry=${reload} />`;
  }
  const d = data || {};
  const empty = !d.track_count;
  if (empty) {
    return html`<${Header} />
      <${Empty} title="Ta bibliothèque est vide" text="Cherche un titre pour l’écouter, ou importe un dossier de musique ou une playlist Spotify.">
        <a class="btn btn-primary" href=${link('/recherche')}><${Icon} name="search" />Chercher un titre</a>
        <a class="btn btn-secondary" href=${link('/bibliotheque?import=1')}><${Icon} name="folder" />Importer de la musique</a>
        <a class="btn btn-secondary" href=${link('/import-spotify')}><${Icon} name="spotify" />Importer de Spotify</a>
      </${Empty}>`;
  }
  const radar = d.radar || {};
  return html`<${Header} />
    ${d.recent && d.recent.length > 0 && html`<${Section} title="Reprendre" id="reprendre"><${Resume} entries=${d.recent} /></${Section}>`}
    ${d.mixes && d.mixes.length > 0 && html`<${Section} title="Mix du jour">
      <div class="mixes">${d.mixes.map((m) => html`<${MixCard} key=${m.id} mix=${m} />`)}</div></${Section}>`}
    ${d.playlists && d.playlists.length > 0 && html`<${Section} title="Tes playlists" more="Toutes" href=${link('/bibliotheque/playlists')}>
      <div class="rail">${d.playlists.map((p) => html`<${Tile} key=${p.id} href=${link('/playlist/' + p.id)} title=${p.name}
        art=${html`<${Artwork} image=${p.image} covers=${p.covers} name=${p.name} />`} subtitle=${plural(p.track_count, 'titre', 'titres')} />`)}</div></${Section}>`}
    ${d.albums && d.albums.length > 0 && html`<${Section} title="Albums écoutés récemment" id="albums-recents" more="Tout" href=${link('/bibliotheque/albums')}>
      <div class="rail">${d.albums.map((a) => html`<${Tile} key=${a.id} href=${link('/album/' + a.id)} cover=${a.cover}
        title=${a.name} subtitle=${a.artist} seed=${a.name} />`)}</div></${Section}>`}
    <${MesMix} />
    ${radar.tracks && radar.tracks.length > 0 && html`<${Section} title="Radar" more=${plural(radar.count, 'sortie', 'sorties')} href=${link('/radar')}>
      <div class="rail">${radar.tracks.map((t, i) => html`<${Tile} key=${t.id} href=${link('/radar')} cover=${t.cover} title=${t.title} subtitle=${t.artist}
        seed=${t.album || t.artist} extra=${html`<div class="new">Nouveau</div>`} onPlay=${() => player.playList(radar.tracks, i, { type: 'radar', name: 'Radar' }, { chosen: true })} />`)}</div></${Section}>`}
  `;
}
