// Page d’un album : en-tête, tracklist entière (celle de Deezer quand il connaît l’album), autres albums.
// Une piste possédée porte un cœur ; une piste manquante porte une flèche de téléchargement.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { bumpLibrary, openSheet, toast, toastError } from '../store.js';
import { api } from '../api.js';
import { useApi, Cover, Tile, Section, Loader, ErrorNotice, PlayButton, Ring, BusyLabel } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import { link, navigate } from '../router.js';
import { fmtTime, fmtTotal, plural } from '../fmt.js';
import { setLike, trackMenu } from '../actions.js';
import { downloadAlbum } from './deezer-album.js';

// Une ligne : possédée, elle se joue et s’aime ; manquante, elle se télécharge.
function AlbumRow({ row, present, index, context, current, playing, onPlay, onLike }) {
  const [busy, setBusy] = useState(false);
  if (row.track) {
    const track = row.track;
    const isCurrent = current && current.id === track.id;
    return html`<div class=${'trow no-cover' + (isCurrent ? ' playing' : '')} role="button" tabindex="0"
        key=${'t' + track.id}
        onClick=${() => (isCurrent ? player.toggle() : player.playList(present, index, context))}
        onContextMenu=${(e) => { e.preventDefault(); trackMenu(track, { context }); }}>
      <span class="idx">
        ${isCurrent ? html`<${Icon} name=${playing ? 'pause' : 'play'} />` : html`<span class="n">${row.position}</span>`}
        <span class="hover-play" aria-hidden="true"><${Icon} name=${isCurrent && playing ? 'pause' : 'play'} /></span>
      </span>
      <div class="txt">
        <div class="t">${row.title}</div>
        <div class="s"><span class="ellipsis">${row.artist || ''}</span></div>
      </div>
      <div class="end">
        <button class=${'icon-btn heart' + (row.liked ? ' liked' : '')}
          aria-label=${row.liked ? 'Retirer de la bibliothèque' : 'Garder dans la bibliothèque'} aria-pressed=${row.liked}
          onClick=${(e) => { e.stopPropagation(); setLike(track, !row.liked); }}>
          <${Icon} name=${row.liked ? 'heart-fill' : 'heart'} />
        </button>
        <span class="dur">${fmtTime(row.duration || track.duration)}</span>
        <button class="icon-btn more" aria-label=${'Options pour ' + row.title}
          onClick=${(e) => { e.stopPropagation(); trackMenu(track, { context }); }}><${Icon} name="more" /></button>
      </div>
    </div>`;
  }
  // Un titre absent se lance comme les autres : le clic le télécharge puis le joue.
  const run = async () => { if (busy) return; setBusy(true); await onPlay(row); setBusy(false); };
  // Constaté introuvable : la ligne se grise et ne propose plus rien.
  if (row.available === false) {
    return html`<div class="trow no-cover missing unavailable" key=${'u' + row.position + row.title}>
      <span class="idx">${row.position}</span>
      <div class="txt">
        <div class="t">${row.title}</div>
        <div class="s"><span class="ellipsis">Indisponible</span></div>
      </div>
      <div class="end">
        <span class="heart-slot"></span>
        <span class="dur">${row.duration ? fmtTime(row.duration) : ''}</span>
        <span class="more-slot"></span>
      </div>
    </div>`;
  }
  return html`<div class="trow no-cover missing" role="button" tabindex="0" key=${'m' + row.position + row.title}
      onClick=${run} onKeyDown=${(e) => { if (e.key === 'Enter') run(); }}>
    <span class="idx">
      ${busy ? html`<${Ring} size=${15} indeterminate />` : html`<span class="n">${row.position}</span>`}
      <span class="hover-play" aria-hidden="true"><${Icon} name="play" /></span>
    </span>
    <div class="txt">
      <div class="t">${row.title}</div>
      <div class="s"><span class="ellipsis">${busy ? 'Téléchargement…' : 'Absent de ta bibliothèque'}</span></div>
    </div>
    <div class="end">
      <button class="icon-btn heart" aria-label=${'Aimer ' + row.title + ' et le garder'}
        disabled=${busy} onClick=${(e) => { e.stopPropagation(); onLike(row); }}>
        <${Icon} name="heart" />
      </button>
      <span class="dur">${row.duration ? fmtTime(row.duration) : ''}</span>
      <span class="more-slot"></span>
    </div>
  </div>`;
}

export function AlbumView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/albums/${params.id}/tracklist`);
  const artistId = data && data.album && data.album.artist_id;
  const more = useApi(artistId ? `/api/artists/${artistId}` : null);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing, current: s.current }));
  const [busy, setBusy] = useState(false);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { album, rows } = data;
  const present = rows.filter((r) => r.track).map((r) => r.track);
  const context = { type: 'album', id: album.id, name: album.title };
  const isThis = ctx.c && ctx.c.type === 'album' && ctx.c.id === album.id;
  const others = more.data ? (more.data.albums || []).filter((a) => a.id !== album.id) : [];
  const missing = data.missing || 0;

  // Cliquer un titre absent le télécharge et le joue dans la foulée. S'il n'est jamais aimé, il
  // quittera la bibliothèque au bout de trente jours, comme tout titre écouté sans like.
  const playMissing = async (row) => {
    try {
      await player.downloadAndPlay({
        title: row.title, artist: album.artist, album: album.title, duration: row.duration,
        isrc: row.isrc || null, thumbnail_raw: album.cover_raw || null,
        track_no: row.position, disc_no: row.disc || 1, like: false,
      });
      bumpLibrary();
      reload();
    } catch (err) {
      toastError(err);
      if (/Version introuvable/.test(err.message || '')) reload();  // la ligne se grise pour de bon
    }
  };

  // Aimer un titre absent le télécharge et le garde, comme le cœur d'une fiche d'artiste.
  const likeMissing = async (row) => {
    try {
      await player.downloadAndPlay({
        title: row.title, artist: album.artist, album: album.title, duration: row.duration,
        isrc: row.isrc || null, thumbnail_raw: album.cover_raw || null,
        track_no: row.position, disc_no: row.disc || 1, like: true,
      });
      bumpLibrary();
      reload();
    } catch (err) {
      toastError(err);
      if (/Version introuvable/.test(err.message || '')) reload();
    }
  };

  const batch = async () => {
    setBusy(true);
    try { await downloadAlbum(data.deezer_id); toast('Téléchargement lancé'); setTimeout(reload, 3000); }
    catch (err) { toastError(err); }
    setBusy(false);
  };

  // Aimer l'album est un geste à part : il entre dans la bibliothèque, ses morceaux gardent leur
  // propre like et la tracklist continue de se lire en entier.
  const toggleAlbumLike = async () => {
    try {
      await api.post(`/api/albums/${album.id}/like`, { liked: !album.liked });
      bumpLibrary();
      toast(album.liked ? 'Album retiré de ta bibliothèque' : 'Album ajouté à ta bibliothèque');
      reload();
    } catch (err) { toastError(err); }
  };

  const menu = () => openSheet('menu', { title: album.title, items: [
    { icon: 'shuffle', label: 'Lecture aléatoire', onClick: () => player.playShuffled(present, context) },
    { icon: 'trash', label: 'Supprimer l’album…', danger: true, onClick: () => setTimeout(() => openSheet('confirm', {
      title: 'Supprimer l’album ?',
      text: `${album.title} et ses ${present.length} morceau${present.length > 1 ? 'x' : ''} quittent la bibliothèque. Les fichiers téléchargés par Melos sont effacés du disque ; un fichier importé ailleurs est seulement retiré de la liste.`,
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
    { icon: 'play-next', label: 'Lire ensuite', onClick: () => player.addNext(present) },
    { icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(present) },
    { icon: 'list-plus', label: 'Ajouter à une playlist…', onClick: () => setTimeout(() => openSheet('add-to-playlist', { tracks: present }), 0) },
    { icon: 'file', label: 'Exporter en M3U', href: `/api/albums/${album.id}/export.m3u` },
    '-',
    { icon: 'user', label: 'Aller à l’artiste', onClick: () => navigate('/artiste/' + album.artist_id) },
  ] });

  let seen = -1;
  return html`
    <div class="hero">
      <${Cover} src=${album.cover} title=${album.title} seed=${album.title} eager />
      <div class="info">
        <h1>${album.title}</h1>
        <div class="meta"><a href=${link('/artiste/' + album.artist_id)}>${album.artist}</a>${album.year ? ' · ' + album.year : ''} · ${plural(rows.length, 'titre', 'titres')}${data.duration ? ' · ' + fmtTotal(data.duration) : ''}</div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire l’album'}
            onClick=${() => (isThis ? player.toggle() : player.playList(present, 0, context))} />
          <button class="icon-btn" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(present, context)}><${Icon} name="shuffle" /></button>
          <button class=${'icon-btn heart' + (album.liked ? ' liked' : '')} aria-pressed=${album.liked ? 'true' : 'false'}
            aria-label=${album.liked ? 'Retirer l’album de ta bibliothèque' : 'Ajouter l’album à ta bibliothèque'}
            onClick=${toggleAlbumLike}><${Icon} name=${album.liked ? 'heart-fill' : 'heart'} /></button>
          <button class="icon-btn" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>
        </div>
        ${missing > 0 && data.deezer_id && html`<div class="album-missing">
          <button class="btn btn-sm btn-secondary" disabled=${busy} onClick=${batch}>
            <${Icon} name="download" /><${BusyLabel} busy=${busy} idle=${missing === 1 ? 'Télécharger le titre manquant' : `Télécharger les ${missing} manquants`} active="Envoi…" />
          </button>
        </div>`}
      </div>
    </div>
    <div class="tracks">${rows.map((row, i) => {
      const at = row.track ? ++seen : 0;
      return html`<${AlbumRow} key=${row.track ? 't' + row.track.id : 'm' + row.position + row.title}
        row=${{ ...row, artist: album.artist }} present=${present} index=${at} context=${context}
        current=${ctx.current} playing=${isThis && ctx.playing} onPlay=${playMissing}
        onLike=${likeMissing} />`;
    })}</div>
    ${others.length > 0 && html`<div style=${{ height: '32px' }}></div><${Section} title=${'Plus de ' + album.artist}>
      <div class="rail">${others.map((a) => html`<${Tile} key=${a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title} subtitle=${a.year ? String(a.year) : 'Album'} />`)}</div>
    </${Section}>`}
  `;
}
