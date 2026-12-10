// Accueil : la structure arrêtée le 10 décembre 2026. « Mix du jour » en tête, avec le Radar de sorties
// pour cinquième tuile ; « Reprendre » pour les albums, les playlists et les mix personnels ; « Écoutés
// récemment » pour les titres seuls ; « Mes mix et mes playlists » ensemble en bas. « Tes playlists »,
// « Albums écoutés récemment » et la rangée Radar sont partis : la barre latérale tient les playlists,
// et un album repris garde sa pochette carrée dans Reprendre.
import { html } from '../h.js';
import { Icon } from '../icons.js';
import { ui, useStore, openSheet } from '../store.js';
import { api } from '../api.js';
import { toast, toastError } from '../store.js';
import { useApi, Section, MixCard, Tile, Artwork, TrackRow, Loader, ErrorNotice, Empty, Logo } from '../ui.js';
import * as player from '../player.js';
import { link } from '../router.js';
import { plural } from '../fmt.js';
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

// Reprendre : un seul flux, du plus récent au plus ancien, et chaque carte dit ce qu’elle est. Les
// titres n’y sont plus : ils ont leur section, où un titre se lit comme un titre.
const KIND_LABEL = { album: 'Album', playlist: 'Playlist', mix: 'Mix' };

function Resume({ entries }) {
  return html`<div class="rail resume">${entries.map((e) => html`<${Tile} key=${e.kind + e.id} href=${link(e.href)}
    title=${e.name} subtitle=${e.subtitle}
    art=${e.kind === 'album' ? null : html`<${Artwork} image=${e.cover} pictures=${e.pictures} covers=${e.covers} name=${e.name} />`}
    cover=${e.cover} seed=${e.name} extra=${html`<div class="tile-type">${KIND_LABEL[e.kind]}</div>`} />`)}</div>`;
}

// Écoutés récemment : les titres seuls, leur contexte écrit dessous. Toucher un titre lance la file des
// réécoutés ; déjà en cours depuis ici, il met en pause.
function RecentTracks({ entries }) {
  const tracks = entries.map((e) => e.track);
  const context = { type: 'recent', name: 'Écoutés récemment' };
  return html`<div class="tracks">${entries.map((e, i) => html`<${TrackRow} key=${e.id} track=${e.track}
    list=${tracks} index=${i} context=${context} showAlbum=${false} note=${e.track.album || null} />`)}</div>`;
}

// Le Radar a sa tuile dans « Mix du jour », et elle y reste même quand il n’a rien à montrer : c’est la
// porte de sa page. La mosaïque de ses pochettes, sinon la pochette de remplacement, comme une playlist.
function RadarTile({ radar }) {
  const count = radar.count || 0;
  return html`<${Tile} href=${link('/radar')} title="Radar de sorties"
    art=${html`<${Artwork} covers=${(radar.tracks || []).map((t) => t.cover)} name="Radar de sorties" />`}
    subtitle=${count ? plural(count, 'sortie', 'sorties') : null} />`;
}

// Mes mix et mes playlists, une seule section : les mix personnels d’abord, puis les playlists à soi.
function Mine({ playlists }) {
  const { data } = useApi('/api/custom-mixes');
  const mixes = (data && data.items) || [];
  return html`<div class="section" id="mes-mix">
    <div class="section-head">
      <h2 class="sec-title">Mes mix et mes playlists</h2>
      <button class="icon-btn" aria-label="Nouveau mix" onClick=${() => openSheet('new-custom-mix', {})}><${Icon} name="plus" /></button>
    </div>
    ${mixes.length || playlists.length
      ? html`<div class="rail">
          ${mixes.map((m) => html`<${Tile} key=${'mix' + m.id} href=${link('/mes-mix/' + m.id)} title=${m.name}
            art=${html`<${Artwork} image=${m.image} pictures=${m.pictures} covers=${m.covers} name=${m.name} />`}
            subtitle=${(m.artists || []).map((a) => a.name).join(', ') || plural(m.track_count || 0, 'titre', 'titres')}
            onPlay=${m.track_count ? () => playCustomMix(m) : null} />`)}
          ${playlists.map((p) => html`<${Tile} key=${'playlist' + p.id} href=${link('/playlist/' + p.id)} title=${p.name}
            art=${html`<${Artwork} image=${p.image} covers=${p.covers} name=${p.name} />`}
            subtitle=${plural(p.track_count, 'titre', 'titres')} />`)}
        </div>`
      : html`<p class="muted section-empty">Aucun mix ni playlist pour l’instant.</p>`}
  </div>`;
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
  const recent = d.recent || [];
  const resumed = recent.filter((e) => e.kind !== 'track');
  const listened = recent.filter((e) => e.kind === 'track');
  const playlists = d.playlists || [];
  return html`<${Header} />
    <${Section} title="Mix du jour" id="mix-du-jour">
      <div class="mixes">${(d.mixes || []).map((m) => html`<${MixCard} key=${m.id} mix=${m} />`)}
        <${RadarTile} radar=${d.radar || {}} /></div></${Section}>
    ${resumed.length > 0 && html`<${Section} title="Reprendre" id="reprendre"><${Resume} entries=${resumed} /></${Section}>`}
    ${listened.length > 0 && html`<${Section} title="Écoutés récemment" id="ecoutes"><${RecentTracks} entries=${listened} /></${Section}>`}
    <${Mine} playlists=${playlists} />
  `;
}
