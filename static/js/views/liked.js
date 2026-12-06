// Titres likés : le like garde un morceau (le radar ne le supprime jamais).
import { html } from '../h.js';
import { Icon } from '../icons.js';
import { useApi, TrackList, Loader, ErrorNotice, PlayButton, Empty } from '../ui.js';
import * as player from '../player.js';
import { link } from '../router.js';
import { fmtTotal, plural } from '../fmt.js';

export function LikedView() {
  const { data, error, loading, reload } = useApi('/api/liked');
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const tracks = data.items || [];
  const total = tracks.reduce((s, t) => s + (t.duration || 0), 0);
  const context = { type: 'liked', name: 'Titres likés' };
  return html`
    <div class="hero">
      <div class="cover" style=${{ background: 'var(--fuchsia)', display: 'grid', placeItems: 'center', color: 'var(--ink-inv)', width: 'min(62vw, 232px)', justifySelf: 'center' }}>
        <svg viewBox="0 0 24 24" width="38%" height="38%" fill="currentColor" aria-hidden="true"><path d="M12 20.8s-8.1-4.9-8.1-11a4.7 4.7 0 0 1 8.1-3.2 4.7 4.7 0 0 1 8.1 3.2c0 6.1-8.1 11-8.1 11z"/></svg>
      </div>
      <div class="info">
        <div class="kind">Collection</div>
        <h1>Titres likés</h1>
        <div class="meta">${plural(tracks.length, 'titre', 'titres')}${total ? ' · ' + fmtTotal(total) : ''} · gardés pour de bon</div>
        <div class="actions">
          <${PlayButton} label="Lire les titres likés" onClick=${() => player.playList(tracks, 0, context)} />
          <button class="icon-btn" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(tracks, context)} disabled=${!tracks.length}><${Icon} name="shuffle" /></button>
        </div>
      </div>
    </div>
    ${tracks.length ? html`<${TrackList} tracks=${tracks} context=${context} />`
      : html`<${Empty} title="Aucun titre liké" text="Le cœur garde un morceau : il ne sera jamais supprimé par le radar. Liker se fait depuis le lecteur ou le menu ⋯ d’un titre.">
          <a class="btn btn-secondary" href=${link('/bibliotheque')}>Ouvrir la bibliothèque</a></${Empty}>`}
  `;
}
