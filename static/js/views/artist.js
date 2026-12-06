// Page d’un artiste : titres populaires, albums de la bibliothèque, suivi, discographie complète (Deezer).
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError, bumpLibrary } from '../store.js';
import { useApi, Cover, TrackList, Tile, Section, Loader, ErrorNotice, PlayButton } from '../ui.js';
import * as player from '../player.js';
import * as actions from '../actions.js';
import { link } from '../router.js';
import { plural, fmtDay } from '../fmt.js';

const KIND = { album: 'Album', single: 'Single', ep: 'EP', compile: 'Compilation' };

function Discography({ artistId, artistName }) {
  const { data, error, loading, reload } = useApi(`/api/artists/${artistId}/discography`, { watchLibrary: true });
  const [busy, setBusy] = useState({});
  if (loading && !data) return html`<${Section} title="Discographie"><${Loader} text="Lecture de la discographie sur Deezer…" /></${Section}>`;
  if (error && !data) return html`<${Section} title="Discographie"><${ErrorNotice} error=${error} retry=${reload} /></${Section}>`;
  if (!data || !data.items || !data.items.length) {
    return html`<${Section} title="Discographie"><p class="muted" style=${{ fontSize: '13px' }}>Deezer ne connaît pas « ${artistName} » sous ce nom : la discographie complète n’est pas disponible.</p></${Section}>`;
  }
  const download = async (item) => {
    setBusy((b) => ({ ...b, [item.id]: true }));
    try {
      const res = await api.post('/api/albums/download', { deezer_album_id: item.id });
      window.dispatchEvent(new Event('melos:downloads'));
      toast(res.queued ? `${plural(res.queued, 'titre', 'titres')} de « ${item.title} » en téléchargement` : `« ${item.title} » est déjà dans ta bibliothèque`);
    } catch (err) { toastError(err); }
    setBusy((b) => ({ ...b, [item.id]: false }));
  };
  return html`<${Section} title="Discographie" more="d’après Deezer">
    <div class="disco">${data.items.map((a) => html`<div class="tile" key=${a.id}>
      ${a.in_library && a.album_id
        ? html`<a href=${link('/album/' + a.album_id)}><${Cover} src=${a.cover} title=${a.title} /></a><span class="badge-own">Dans ta bibliothèque</span>`
        : html`<${Cover} src=${a.cover} title=${a.title} />`}
      <div>
        <div class="t">${a.title}</div>
        <div class="s">${KIND[a.record_type] || 'Album'}${a.release_date ? ' · ' + a.release_date.slice(0, 4) : ''}</div>
        ${!a.in_library && html`<button class="btn btn-sm btn-secondary" style=${{ marginTop: '8px' }} disabled=${busy[a.id]} onClick=${() => download(a)}>
          <${Icon} name="download" />${busy[a.id] ? 'Envoi…' : 'Télécharger'}</button>`}
      </div>
    </div>`)}</div>
  </${Section}>`;
}

export function ArtistView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/artists/${params.id}`);
  const [showAll, setShowAll] = useState(false);
  const [followBusy, setFollowBusy] = useState(false);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { artist, top_tracks: top = [], albums = [], singles = [], follow } = data;
  const context = { type: 'artist', id: artist.id, name: artist.name };
  const allTracks = [...top];
  const toggleFollow = async () => {
    setFollowBusy(true);
    if (follow) await actions.unfollow(follow.id);
    else await actions.follow(artist.id);
    setFollowBusy(false);
    bumpLibrary();
  };
  return html`
    <div class="hero">
      <${Cover} src=${artist.image || artist.cover} title=${artist.name} round eager />
      <div class="info">
        <div class="kind">Artiste</div>
        <h1>${artist.name}</h1>
        <div class="meta">${plural(data.track_count || artist.track_count || 0, 'titre', 'titres')} dans ta bibliothèque${albums.length ? ' · ' + plural(albums.length, 'album', 'albums') : ''}</div>
        <div class="actions">
          <${PlayButton} label="Lire" onClick=${() => player.playList(allTracks, 0, context)} />
          <button class="icon-btn" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(allTracks, context)}><${Icon} name="shuffle" /></button>
          <button class="btn btn-secondary follow-btn" aria-pressed=${follow ? 'true' : 'false'} disabled=${followBusy} onClick=${toggleFollow}>
            <${Icon} name=${follow ? 'bell-on' : 'bell'} />${follow ? 'Suivi' : 'Suivre'}</button>
        </div>
        ${follow && html`<p class="hint">Ses nouvelles sorties arrivent dans Radar${follow.last_release_date ? ` (dernière connue : ${fmtDay(follow.last_release_date)})` : ''}.</p>`}
      </div>
    </div>
    ${top.length > 0 && html`<section class="section" style=${{ paddingLeft: 0, paddingRight: 0 }}>
      <div class="section-head" style=${{ padding: '0 var(--gutter)' }}><h2 class="sec-title">Populaires</h2></div>
      <${TrackList} tracks=${showAll ? top : top.slice(0, 5)} context=${context} />
      ${top.length > 5 && html`<div style=${{ padding: '8px var(--gutter) 0' }}><button class="btn btn-sm btn-ghost" onClick=${() => setShowAll(!showAll)}>${showAll ? 'Moins' : 'Voir plus'}</button></div>`}
    </section>`}
    ${albums.length > 0 && html`<${Section} title="Albums">
      <div class="grid">${albums.map((a) => html`<${Tile} key=${a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title}
        subtitle=${(a.year ? a.year + ' · ' : '') + plural(a.track_count, 'titre', 'titres')} />`)}</div></${Section}>`}
    ${singles.length > 0 && html`<section class="section" style=${{ paddingLeft: 0, paddingRight: 0 }}>
      <div class="section-head" style=${{ padding: '0 var(--gutter)' }}><h2 class="sec-title">Titres seuls</h2></div>
      <${TrackList} tracks=${singles} context=${context} /></section>`}
    <${Discography} artistId=${artist.id} artistName=${artist.name} />
  `;
}
