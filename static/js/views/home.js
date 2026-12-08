// Accueil : reprendre, mix du jour, radar, ajouts récents, playlists.
import { html } from '../h.js';
import { Icon } from '../icons.js';
import { ui, useStore, openSheet } from '../store.js';
import { api } from '../api.js';
import { toast, toastError } from '../store.js';
import { useApi, Section, MixCard, Tile, Cover, Artwork, Loader, ErrorNotice, Empty } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { link } from '../router.js';
import { plural } from '../fmt.js';
import { DiscoveriesSection } from './discoveries.js';
import { offlineStore, device } from '../offline.js';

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
  const pending = (dl.active || 0) + (dl.choice || 0);
  return html`<header class="topbar">
    <a class="wordmark" href=${link('/')}><span class="mark" aria-hidden="true"><i></i><i></i><i></i></span>Melos</a>
    <span class="hide-mobile grow"></span>
    <div class="hide-desktop topbar-acts">
      <a class="icon-btn solid" href=${link('/telechargements')} aria-label=${pending ? `Téléchargements, ${pending} en cours` : 'Téléchargements'}>
        <${Icon} name="inbox" />${pending ? html`<span class="dot">${pending}</span>` : ''}</a>
      <a class="icon-btn solid" href=${link('/reglages')} aria-label="Réglages"><${Icon} name="settings" /></a>
    </div>
  </header>`;
}

function Quick({ tracks }) {
  const nowId = useStore(playerStore, (s) => (s.queue[s.index] || {}).id);
  return html`<div class="quick">${tracks.slice(0, 6).map((t, i) => html`<button class=${'qitem' + (t.id === nowId ? ' playing' : '')}
      onClick=${() => player.playList(tracks, i, { type: 'recent', name: 'Écoutés récemment' })}>
    <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} /><span class="t">${t.title}</span></button>`)}</div>`;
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
    ${d.recent && d.recent.length > 0 && html`<${Section} title="Reprendre" more="Ton mois" href=${link('/mois')}><${Quick} tracks=${d.recent} /></${Section}>`}
    ${d.mixes && d.mixes.length > 0 && html`<${Section} title="Mix du jour">
      <div class="mixes">${d.mixes.map((m) => html`<${MixCard} key=${m.id} mix=${m} />`)}</div></${Section}>`}
    <${MesMix} />
    ${radar.tracks && radar.tracks.length > 0 && html`<${Section} title="Radar" more=${plural(radar.count, 'sortie', 'sorties')} href=${link('/radar')}>
      <div class="rail">${radar.tracks.map((t, i) => html`<${Tile} key=${t.id} href=${link('/radar')} cover=${t.cover} title=${t.title} subtitle=${t.artist}
        seed=${t.album || t.artist} extra=${html`<div class="new">Nouveau</div>`} onPlay=${() => player.playList(radar.tracks, i, { type: 'radar', name: 'Radar' })} />`)}</div></${Section}>`}
    <${DiscoveriesSection} />
    ${d.added && d.added.length > 0 && html`<${Section} title="Ajouts récents" more="Bibliothèque" href=${link('/bibliotheque?sort=added')}>
      <div class="rail">${d.added.map((t, i) => html`<button key=${t.id} class="tile"
          onClick=${() => player.playList(d.added, i, { type: 'recent-added', name: 'Ajouts récents' })}>
        <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} />
        <div><div class="t">${t.title}</div><div class="s">${t.artist}</div></div></button>`)}</div></${Section}>`}
    ${d.playlists && d.playlists.length > 0 && html`<${Section} title="Tes playlists" more="Toutes" href=${link('/bibliotheque/playlists')}>
      <div class="rail">${d.playlists.map((p) => html`<${Tile} key=${p.id} href=${link('/playlist/' + p.id)} title=${p.name}
        art=${html`<${Artwork} image=${p.image} covers=${p.covers} name=${p.name} />`} subtitle=${plural(p.track_count, 'titre', 'titres')} />`)}</div></${Section}>`}
  `;
}
