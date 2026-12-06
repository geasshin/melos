// Page d’un album : en-tête, lecture de l’album entier, liste numérotée, autres albums de l’artiste.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { bumpLibrary, openSheet, toast, toastError } from '../store.js';
import { api } from '../api.js';
import { useApi, Cover, TrackList, Tile, Section, Loader, ErrorNotice, PlayButton, Ring } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import { link, navigate } from '../router.js';
import { fmtTotal, plural } from '../fmt.js';
import { useDeezerAlbum, downloadAlbum } from './deezer-album.js';

// L’album Deezer qui correspond à cet album de la bibliothèque, d’après la discographie de l’artiste.
// Sans réponse de Deezer, rien ne s’affiche : la page reste celle de la bibliothèque.
function useMissing(album) {
  const disco = useApi(album && album.artist_id ? `/api/artists/${album.artist_id}/discography` : null, { watchLibrary: false });
  const match = disco.data && (disco.data.items || []).find((a) => a.album_id === album.id);
  return useDeezerAlbum(match ? match.id : null);
}

function MissingActions({ album }) {
  const dz = useMissing(album);
  const [busy, setBusy] = useState(false);
  if (!dz.data || !(dz.missing > 0 || dz.pending > 0)) return null;
  const deezerId = dz.data.album.id;
  const run = async () => { setBusy(true); await downloadAlbum(deezerId); setBusy(false); };
  return html`<div class="album-missing">
    ${dz.missing > 0
      ? html`<button class="btn btn-sm btn-secondary" disabled=${busy} onClick=${run}><${Icon} name="download" />${busy ? 'Envoi…'
        : dz.missing === 1 ? 'Télécharger le titre manquant' : `Télécharger les ${dz.missing} manquants`}</button>`
      : html`<span class="dz-status" role="status"><${Ring} size=${20} indeterminate />${plural(dz.pending, 'titre', 'titres')} en téléchargement</span>`}
    <a class="btn btn-sm btn-ghost" href=${link(`/disque/${deezerId}?artiste=${album.artist_id}`)}>Tracklist complète</a>
  </div>`;
}

export function AlbumView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/albums/${params.id}`);
  const artistId = data && data.album && data.album.artist_id;
  const more = useApi(artistId ? `/api/artists/${artistId}` : null);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { album, tracks } = data;
  const context = { type: 'album', id: album.id, name: album.title };
  const isThis = ctx.c && ctx.c.type === 'album' && ctx.c.id === album.id;
  const others = more.data ? (more.data.albums || []).filter((a) => a.id !== album.id) : [];
  const menu = () => openSheet('menu', { title: album.title, items: [
    { icon: 'shuffle', label: 'Lecture aléatoire', onClick: () => player.playShuffled(tracks, context) },
    { icon: 'trash', label: 'Supprimer l’album…', danger: true, onClick: () => setTimeout(() => openSheet('confirm', {
      title: 'Supprimer l’album ?',
      text: `${album.title} et ses ${tracks.length} morceau${tracks.length > 1 ? 'x' : ''} quittent la bibliothèque. Les fichiers téléchargés par Melos sont effacés du disque ; un fichier importé ailleurs est seulement retiré de la liste.`,
      confirmLabel: 'Supprimer',
      onConfirm: async () => {
        try {
          const r = await api.del(`/api/albums/${album.id}?delete_file=1`);
          bumpLibrary();
          toast(`${r.deleted} morceau${r.deleted > 1 ? 'x' : ''} supprimé${r.deleted > 1 ? 's' : ''}`);
          navigate('/bibliotheque');
        } catch (err) { toastError(err); }
      },
    }), 0) },
    { icon: 'play-next', label: 'Lire ensuite', onClick: () => player.addNext(tracks) },
    { icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(tracks) },
    { icon: 'list-plus', label: 'Ajouter à une playlist…', onClick: () => setTimeout(() => openSheet('add-to-playlist', { tracks }), 0) },
    { icon: 'file', label: 'Exporter en M3U', href: `/api/albums/${album.id}/export.m3u` },
    '-',
    { icon: 'user', label: 'Aller à l’artiste', onClick: () => navigate('/artiste/' + album.artist_id) },
  ] });
  return html`
    <div class="hero">
      <${Cover} src=${album.cover} title=${album.title} seed=${album.title} eager />
      <div class="info">
        <div class="kind">Album${album.year ? ' · ' + album.year : ''}</div>
        <h1>${album.title}</h1>
        <div class="meta"><a href=${link('/artiste/' + album.artist_id)}>${album.artist}</a> · ${plural(album.track_count, 'titre', 'titres')}${album.duration ? ' · ' + fmtTotal(album.duration) : ''}</div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire l’album'}
            onClick=${() => (isThis ? player.toggle() : player.playList(tracks, 0, context))} />
          <button class="icon-btn" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(tracks, context)}><${Icon} name="shuffle" /></button>
          <button class="icon-btn" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>
        </div>
        <${MissingActions} album=${album} />
      </div>
    </div>
    <${TrackList} tracks=${tracks} context=${context} numbered showCover=${false} showAlbum=${false} />
    ${others.length > 0 && html`<div style=${{ height: '32px' }}></div><${Section} title=${'Plus de ' + album.artist}>
      <div class="rail">${others.map((a) => html`<${Tile} key=${a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title} subtitle=${a.year ? String(a.year) : 'Album'} />`)}</div>
    </${Section}>`}
  `;
}
