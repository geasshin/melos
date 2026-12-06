// Page d’un artiste : titres populaires, albums de la bibliothèque, suivi, discographie complète (Deezer).
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { bumpLibrary } from '../store.js';
import { useApi, Cover, TrackList, Tile, Section, Loader, ErrorNotice, PlayButton, Ring } from '../ui.js';
import * as player from '../player.js';
import * as actions from '../actions.js';
import { link } from '../router.js';
import { plural, fmtDay } from '../fmt.js';
import { KIND, downloadAlbum, useAlbumJobs, useDeezerAlbum } from './deezer-album.js';

// Un album de la discographie : la pochette entière ouvre l’album (bibliothèque ou fiche Deezer), et
// l’icône du coin télécharge ce qui manque, ou dit que tout est là.
function DiscoTile({ item: a, artistId }) {
  const [busy, setBusy] = useState(false);
  const jobs = useAlbumJobs(a.title);
  // Seuls les albums déjà présents demandent leur tracklist : c’est elle qui dit s’il en manque.
  const dz = useDeezerAlbum(a.in_library ? a.id : null);
  const href = a.in_library && a.album_id ? link('/album/' + a.album_id) : link(`/disque/${a.id}?artiste=${artistId}`);
  const known = a.in_library && dz.rows.length > 0;
  const complete = known && dz.missing === 0 && dz.pending === 0;
  const partial = a.in_library && !complete;
  const year = a.release_date ? a.release_date.slice(0, 4) : '';
  const state = complete ? ' · dans ta bibliothèque' : known ? ` · ${dz.present} sur ${dz.rows.length} titres` : '';
  const download = async () => { setBusy(true); await downloadAlbum(a.id); setBusy(false); };
  let action;
  if (jobs.length || busy) {
    action = html`<span class="cover-action" role="status" aria-label=${`« ${a.title} » en téléchargement`}><${Ring} size=${20} indeterminate /></span>`;
  } else if (complete) {
    action = html`<span class="cover-action done" role="img" aria-label=${`« ${a.title} » est dans ta bibliothèque`}><${Icon} name="check" /></span>`;
  } else {
    action = html`<button class="cover-action" aria-label=${partial ? `Télécharger les titres manquants de « ${a.title} »` : `Télécharger « ${a.title} »`}
      onClick=${download}><${Icon} name="download" /></button>`;
  }
  return html`<div class="tile">
    <a class="disco-link" href=${href}>
      <${Cover} src=${a.cover} title=${a.title} />
      <div><div class="t">${a.title}</div><div class="s">${KIND[a.record_type] || 'Album'}${year ? ' · ' + year : ''}${state}</div></div>
    </a>
    ${action}
  </div>`;
}

function Discography({ artistId, artistName }) {
  const { data, error, loading, reload } = useApi(`/api/artists/${artistId}/discography`, { watchLibrary: true });
  if (loading && !data) return html`<${Section} title="Discographie"><${Loader} text="Lecture de la discographie sur Deezer…" /></${Section}>`;
  if (error && !data) return html`<${Section} title="Discographie"><${ErrorNotice} error=${error} retry=${reload} /></${Section}>`;
  if (!data || !data.items || !data.items.length) {
    return html`<${Section} title="Discographie"><p class="muted" style=${{ fontSize: '13px' }}>Deezer ne connaît pas « ${artistName} » sous ce nom : la discographie complète n’est pas disponible.</p></${Section}>`;
  }
  return html`<${Section} title="Discographie" more="d’après Deezer">
    <div class="disco">${data.items.map((a) => html`<${DiscoTile} key=${a.id} item=${a} artistId=${artistId} />`)}</div>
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
