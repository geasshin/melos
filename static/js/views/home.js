// Accueil : reprendre, mix du jour, radar, ajouts récents, playlists.
import { html } from '../h.js';
import { Icon } from '../icons.js';
import { ui, useStore, openSheet } from '../store.js';
import { api } from '../api.js';
import { toast, toastError } from '../store.js';
import { useApi, Section, MixCard, Tile, Cover, Loader, ErrorNotice, Empty } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { link } from '../router.js';
import { todayLabel, plural } from '../fmt.js';

// Mes mix : des artistes choisis, retissés chaque jour par le serveur.
function MesMix() {
  const { data } = useApi('/api/custom-mixes');
  const items = (data && data.items) || [];
  return html`<div class="section">
    <div class="section-head">
      <h2>Mes mix</h2>
      <button class="icon-btn" aria-label="Nouveau mix" onClick=${() => openSheet('new-custom-mix', {})}><${Icon} name="plus" /></button>
    </div>
    ${items.length ? html`<div class="mix-perso">${items.map((m) => html`
      <button class="mix-perso-item" key=${m.id} onClick=${async () => {
        try {
          const d = await api.get(`/api/custom-mixes/${m.id}`);
          if (!d.tracks || !d.tracks.length) { toast('Ce mix est vide pour l’instant'); return; }
          player.playList(d.tracks, 0, { type: 'custom-mix', id: m.id, name: m.name });
        } catch (err) { toastError(err); }
      }}>
        <div class="t">${m.name}</div>
        <div class="s ellipsis">${(m.artists || []).map((a) => a.name).join(', ') || 'Sans artiste'} · ${plural(m.track_count || 0, 'titre', 'titres')}${m.fallback ? ' · repli sur tes écoutes' : ''}</div>
      </button>`)}</div>`
      : html`<p class="muted small">Choisis des artistes, et le mix se refait chaque jour avec les titres que tu aimes chez eux.
        <button class="btn btn-sm btn-secondary" style=${{ marginLeft: '8px' }} onClick=${() => openSheet('new-custom-mix', {})}>Créer un mix</button></p>`}
  </div>`;
}

function Header() {
  const dl = useStore(ui, (s) => s.downloads);
  const pending = (dl.active || 0) + (dl.choice || 0);
  return html`<header class="topbar">
    <a class="wordmark" href=${link('/')}><span class="mark" aria-hidden="true"><i></i><i></i><i></i></span>Melos</a>
    <h1 class="page-title hide-mobile" style=${{ flex: 1 }}>${todayLabel()}</h1>
    <div style=${{ display: 'flex', gap: '6px' }} class="hide-desktop">
      <a class="icon-btn solid" href=${link('/telechargements')} aria-label=${pending ? `Téléchargements, ${pending} en cours` : 'Téléchargements'}>
        <${Icon} name="download" />${pending ? html`<span class="tab-badge" style=${{ position: 'absolute', top: '-2px', right: '-2px', minWidth: '16px', height: '16px', borderRadius: '8px', background: 'var(--soleil)', color: 'var(--ink-inv)', font: '700 10px/16px var(--ui)', textAlign: 'center', padding: '0 4px' }}>${pending}</span>` : ''}</a>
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
  if (loading && !data) return html`<${Header} /><${Loader} />`;
  if (error && !data) return html`<${Header} /><${ErrorNotice} error=${error} retry=${reload} />`;
  const d = data || {};
  const empty = !d.track_count;
  if (empty) {
    return html`<${Header} />
      <${Empty} title="Ta bibliothèque est vide" text="Cherche un titre : le Mac le télécharge et le joue aussitôt. Tu peux aussi importer un dossier de musique ou une playlist Spotify.">
        <a class="btn btn-primary" href=${link('/recherche')}><${Icon} name="search" />Chercher un titre</a>
        <a class="btn btn-secondary" href=${link('/bibliotheque?import=1')}><${Icon} name="folder" />Importer un dossier</a>
        <a class="btn btn-secondary" href=${link('/import-spotify')}><${Icon} name="spotify" />Importer de Spotify</a>
      </${Empty}>`;
  }
  const radar = d.radar || {};
  return html`<${Header} />
    ${d.recent && d.recent.length > 0 && html`<${Section} title="Reprendre" more="Historique" href=${link('/historique')}><${Quick} tracks=${d.recent} /></${Section}>`}
    ${d.mixes && d.mixes.length > 0 && html`<${Section} title="Mix du jour">
      <div class="mixes">${d.mixes.map((m) => html`<${MixCard} key=${m.id} mix=${m} />`)}</div></${Section}>`}
    <${MesMix} />
    ${radar.tracks && radar.tracks.length > 0 && html`<${Section} title="Radar" more=${plural(radar.count, 'sortie', 'sorties')} href=${link('/radar')}>
      <div class="rail">${radar.tracks.map((t, i) => html`<${Tile} key=${t.id} href=${link('/radar')} cover=${t.cover} title=${t.title} subtitle=${t.artist}
        seed=${t.album || t.artist} extra=${html`<div class="new">Nouveau</div>`} onPlay=${() => player.playList(radar.tracks, i, { type: 'radar', name: 'Radar' })} />`)}</div></${Section}>`}
    ${d.added && d.added.length > 0 && html`<${Section} title="Ajouts récents" more="Bibliothèque" href=${link('/bibliotheque?sort=added')}>
      <div class="rail">${d.added.map((t, i) => html`<button key=${t.id} class="tile" style=${{ textAlign: 'left' }}
          onClick=${() => player.playList(d.added, i, { type: 'recent-added', name: 'Ajouts récents' })}>
        <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} />
        <div><div class="t">${t.title}</div><div class="s">${t.artist}</div></div></button>`)}</div></${Section}>`}
    ${d.playlists && d.playlists.length > 0 && html`<${Section} title="Tes playlists" more="Toutes" href=${link('/bibliotheque/playlists')}>
      <div class="rail">${d.playlists.map((p) => html`<${Tile} key=${p.id} href=${link('/playlist/' + p.id)} cover=${p.covers && p.covers[0]} title=${p.name}
        subtitle=${plural(p.track_count, 'titre', 'titres')} />`)}</div></${Section}>`}
  `;
}
