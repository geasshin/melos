// Page d’un artiste : titres populaires, albums de la bibliothèque, suivi, discographie complète (Deezer).
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { bumpLibrary, toastError } from '../store.js';
import { useApi, Cover, TrackList, Tile, Section, Loader, ErrorNotice, PlayButton, Ring } from '../ui.js';
import * as player from '../player.js';
import * as actions from '../actions.js';
import { api } from '../api.js';
import { link } from '../router.js';
import { plural, fmtDay, fmtTime } from '../fmt.js';
import { KIND, keepTrack, likeAlbum, listenAlbum, useAlbumJobs, useDeezerAlbum } from './deezer-album.js';

// Un album de la discographie : la pochette ouvre l’album (bibliothèque ou fiche du catalogue). Deux
// effets, pas trois : le cœur du coin aime l’album (il se télécharge et se garde, sans jouer), le
// triangle au survol l’écoute (il se télécharge et se joue, sans like). Aucune icône de téléchargement.
function DiscoTile({ item: a, artistId }) {
  const [busy, setBusy] = useState(false);
  const jobs = useAlbumJobs(a.title);
  // Seuls les albums déjà présents demandent leur fiche : c’est elle qui dit s’ils sont aimés et ce qui manque.
  const dz = useDeezerAlbum(a.in_library ? a.id : null);
  const href = a.in_library && a.album_id ? link('/album/' + a.album_id) : link(`/disque/${a.id}?artiste=${artistId}`);
  const known = a.in_library && dz.rows.length > 0;
  const liked = !!(dz.data && dz.data.album && dz.data.album.liked);
  const year = a.release_date ? a.release_date.slice(0, 4) : '';
  const state = liked ? ' · dans ta bibliothèque' : known ? ` · ${dz.present} sur ${dz.rows.length} titres` : '';
  const like = async () => {
    setBusy(true);
    await likeAlbum({ deezerId: a.id, libraryAlbumId: dz.libraryAlbumId || a.album_id || null, liked, missing: known ? dz.missing : 1 });
    setBusy(false);
    if (dz.reload) dz.reload();
  };
  const heart = jobs.length || busy
    ? html`<span class="cover-action" role="status" aria-label=${`« ${a.title} » arrive dans ta bibliothèque`}><${Ring} size=${20} indeterminate /></span>`
    : html`<button class=${'cover-action heart' + (liked ? ' liked' : '')} aria-pressed=${liked ? 'true' : 'false'}
        aria-label=${liked ? `Retirer « ${a.title} » de ta bibliothèque` : `Ajouter « ${a.title} » à ta bibliothèque`}
        onClick=${like}><${Icon} name=${liked ? 'heart-fill' : 'heart'} /></button>`;
  return html`<div class="tile disco-tile">
    <a class="disco-link" href=${href}>
      <${Cover} src=${a.cover} title=${a.title} />
      <div><div class="t">${a.title}</div><div class="s">${KIND[a.record_type] || 'Album'}${year ? ' · ' + year : ''}${state}</div></div>
    </a>
    <button class="play-btn hover-play hide-mobile" aria-label=${`Lire « ${a.title} »`} onClick=${() => listenAlbum(a.id)}><${Icon} name="play" /></button>
    ${heart}
  </div>`;
}

// Les titres populaires d’un artiste qu’on ne possède pas encore. Même ligne que partout : un appui
// l’écoute (téléchargement de passage, sans like), le triangle remplace le numéro au survol, le cœur
// le garde sans le jouer.
function DeezerTop({ artistId, artistName }) {
  const { data } = useApi(`/api/artists/${artistId}/top`);
  const [busy, setBusy] = useState(null);
  const [liked, setLiked] = useState(() => new Set());
  // Un morceau que la route ne sait pas servir ne se propose plus : il se grise, sur place d’abord,
  // puis pour de bon puisque le serveur retient le constat.
  const [absent, setAbsent] = useState(() => new Set());
  const items = (data && data.items) || [];
  const gone = (t) => t.available === false || absent.has(t.title);
  if (!items.length) return null;
  const item = (t) => ({ ...t, artist: t.artist || artistName, thumbnail_raw: t.cover_raw || t.cover || null });
  const play = async (t) => {
    if (busy) return;
    setBusy(t.title);
    try { await player.downloadAndPlay({ ...item(t), like: false }); }
    catch (err) { if (/Version introuvable/.test(err.message || '')) setAbsent((p) => new Set(p).add(t.title)); }
    finally { setBusy(null); }
  };
  const like = async (t) => {
    try {
      if (t.in_library) { await api.post(`/api/tracks/${t.in_library}/like`, { liked: true }); bumpLibrary(); }
      else await keepTrack(item(t));
      setLiked((prev) => new Set(prev).add(t.title));
    } catch (err) { toastError(err); }
  };
  return html`<section class="section" style=${{ paddingLeft: 0, paddingRight: 0 }}>
    <div class="section-head" style=${{ padding: '0 var(--gutter)' }}><h2 class="sec-title">Populaires</h2></div>
    <div class="tracks">${items.map((t, i) => {
      const off = gone(t);
      const kept = liked.has(t.title);
      return html`<div class=${'trow no-cover' + (off ? ' unavailable' : '')} key=${t.title + i}
          ...${off ? {} : { role: 'button', tabindex: 0, 'aria-label': `Écouter ${t.title}`, onClick: () => play(t), onKeyDown: (e) => { if (e.key === 'Enter') play(t); } }}>
        <span class="idx">${busy === t.title ? html`<${Ring} size=${15} indeterminate />` : html`<span class="n">${i + 1}</span>`}
          ${!off && html`<span class="hover-play" aria-hidden="true"><${Icon} name="play" /></span>`}</span>
        <div class="txt"><div class="t">${t.title}</div><div class="s"><span class="ellipsis">${off ? 'Indisponible' : (t.album || artistName)}</span></div></div>
        <div class="end">
          ${off ? html`<span class="heart-slot"></span>` : html`<button class=${'icon-btn heart' + (kept ? ' liked' : '')} aria-pressed=${kept ? 'true' : 'false'}
            aria-label=${kept ? `${t.title} est dans ta bibliothèque` : `Aimer ${t.title} et le garder`}
            onClick=${(e) => { e.stopPropagation(); if (!kept) like(t); }}><${Icon} name=${kept ? 'heart-fill' : 'heart'} /></button>`}
          <span class="dur">${fmtTime(t.duration)}</span>
        </div>
      </div>`;
    })}</div>
  </section>`;
}

function Discography({ artistId, artistName }) {
  const { data, error, loading, reload } = useApi(`/api/artists/${artistId}/discography`, { watchLibrary: true });
  if (loading && !data) return html`<${Section} title="Discographie"><${Loader} text="Lecture de la discographie…" /></${Section}>`;
  if (error && !data) return html`<${Section} title="Discographie"><${ErrorNotice} error=${error} retry=${reload} /></${Section}>`;
  if (!data || !data.items || !data.items.length) {
    return html`<${Section} title="Discographie"><p class="muted" style=${{ fontSize: '13px' }}>La discographie de « ${artistName} » n’est pas disponible.</p></${Section}>`;
  }
  return html`<${Section} title="Discographie">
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
        <h1>${artist.name}</h1>
        <div class="actions artist-actions">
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
    ${top.length === 0 && html`<${DeezerTop} artistId=${artist.id} artistName=${artist.name} />`}
    ${albums.length > 0 && html`<${Section} title="Albums">
      <div class="grid">${albums.map((a) => html`<${Tile} key=${a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title}
        subtitle=${(a.year ? a.year + ' · ' : '') + plural(a.track_count, 'titre', 'titres')} />`)}</div></${Section}>`}
    ${singles.length > 0 && html`<section class="section" style=${{ paddingLeft: 0, paddingRight: 0 }}>
      <div class="section-head" style=${{ padding: '0 var(--gutter)' }}><h2 class="sec-title">Titres seuls</h2></div>
      <${TrackList} tracks=${singles} context=${context} /></section>`}
    <${Discography} artistId=${artist.id} artistName=${artist.name} />
  `;
}
