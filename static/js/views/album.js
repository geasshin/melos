// Page d’un album : en-tête, tracklist entière (celle du catalogue quand il connaît l’album), autres albums.
// Deux effets, partout : la ligne ou le triangle écoute (télécharge et joue), le cœur garde (télécharge
// sans jouer). Aucune flèche de téléchargement.
import { html, useState, useRef } from '../h.js';
import { Icon } from '../icons.js';
import { bumpLibrary, openSheet, toast, toastError } from '../store.js';
import { api } from '../api.js';
import { useApi, Cover, Tile, Section, Loader, ErrorNotice, PlayButton, Ring, CoverHeart, KeptMark } from '../ui.js';
import { keepMenuItem, localAlbum } from '../offline.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import { link, navigate } from '../router.js';
import { albumFacts, fmtTime, fmtTotal, plural } from '../fmt.js';
import { setLike, setMuted, trackMenu } from '../actions.js';
import { keepTrack, likeAlbum, listenAlbum, waitForJob } from './deezer-album.js';
import { panelMenuItem } from '../panel.js';

// Une ligne : possédée, elle se joue et s’aime ; manquante, le clic l’écoute et le cœur la garde.
function AlbumRow({ row, present, index, context, current, playing, onPlay, onLike, onPlayTrack }) {
  const [busy, setBusy] = useState(false);
  const [kept, setKept] = useState(false);
  // Sans le Mac, un titre qui n’est pas sur l’appareil se grise et ne propose rien.
  if (row.away) {
    return html`<div class="trow no-cover missing unavailable away" key=${'a' + row.position + row.title}>
      <span class="idx">${row.position}</span>
      <div class="txt">
        <div class="t">${row.title}</div>
        <div class="s"><span class="ellipsis">${row.artist || ''}</span></div>
      </div>
      <div class="end">
        <span class="heart-slot"></span>
        <span class="dur">${row.duration ? fmtTime(row.duration) : ''}</span>
        <span class="more-slot"></span>
      </div>
    </div>`;
  }
  if (row.track) {
    const track = row.track;
    const isCurrent = current && current.id === track.id;
    return html`<div class=${'trow no-cover' + (isCurrent ? ' playing' : '') + (track.muted ? ' is-muted' : '')} role="button" tabindex="0"
        key=${'t' + track.id}
        onClick=${() => (isCurrent ? player.toggle() : onPlayTrack(track))}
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
        ${track.muted
          ? html`<button class="icon-btn eye is-muted" aria-pressed="true"
              aria-label=${'Ne plus masquer ' + row.title}
              onClick=${(e) => { e.stopPropagation(); setMuted(track, false); }}>
              <${Icon} name="eye-off" />
            </button>`
          : html`<button class=${'icon-btn heart' + (row.liked ? ' liked' : '')}
              aria-label=${row.liked ? 'Retirer de la bibliothèque' : 'Garder dans la bibliothèque'} aria-pressed=${row.liked}
              onClick=${(e) => { e.stopPropagation(); setLike(track, !row.liked); }}>
              <${Icon} name=${row.liked ? 'heart-fill' : 'heart'} />
            </button>`}
        <span class="dur">${fmtTime(row.duration || track.duration)}</span>
        <button aria-haspopup="menu" class="icon-btn more" aria-label=${'Options pour ' + row.title}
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
      <div class="s"><span class="ellipsis">${busy || kept ? 'En téléchargement' : 'Absent de ta bibliothèque'}</span></div>
    </div>
    <div class="end">
      <button class=${'icon-btn heart' + (kept ? ' liked' : '')} aria-pressed=${kept ? 'true' : 'false'}
        aria-label=${kept ? row.title + ' arrive dans ta bibliothèque' : 'Aimer ' + row.title + ' et le garder'}
        disabled=${busy || kept} onClick=${(e) => { e.stopPropagation(); setKept(true); onLike(row).then((ok) => { if (!ok) setKept(false); }); }}>
        <${Icon} name=${kept ? 'heart-fill' : 'heart'} />
      </button>
      <span class="dur">${row.duration ? fmtTime(row.duration) : ''}</span>
      <span class="more-slot"></span>
    </div>
  </div>`;
}

export function AlbumView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/albums/${params.id}/tracklist`, { offline: () => localAlbum(params.id) });
  const artistId = data && data.album && data.album.artist_id;
  const more = useApi(artistId ? `/api/artists/${artistId}` : null);
  // Le lecteur ne tient pas de `current` : le titre en cours est la tête de la file à l’index.
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing, current: s.queue[s.index] || null }));
  const [likeBusy, setLikeBusy] = useState(false);
  const coverInput = useRef(null);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { album, rows } = data;
  const present = rows.filter((r) => r.track && !r.away).map((r) => r.track);
  // Une ligne cliquée est un choix : le lecteur la joue même masquée, puis continue dans l’ordre de
  // l’album en sautant les autres titres masqués (static/js/muted.js).
  const playTrack = (track) => {
    player.playList(present, Math.max(0, present.findIndex((t) => t.id === track.id)), context, { chosen: true });
  };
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
      }, { context });
      bumpLibrary();
      reload();
    } catch (err) {
      toastError(err);
      if (/Version introuvable/.test(err.message || '')) reload();  // la ligne se grise pour de bon
    }
  };

  // Aimer un titre absent le télécharge et le garde, sans le jouer.
  const likeMissing = async (row) => {
    try {
      const job = await keepTrack({ title: row.title, artist: album.artist, album: album.title, duration: row.duration,
        isrc: row.isrc || null, thumbnail_raw: album.cover_raw || null });
      waitForJob(job.id).then(() => { bumpLibrary(); reload(); });
      return true;
    } catch (err) { toastError(err); return false; }
  };

  // Le cœur d’album l’aime et télécharge ce qui manque ; ses morceaux gardent leur propre like.
  const toggleAlbumLike = async () => {
    setLikeBusy(true);
    await likeAlbum({ deezerId: data.deezer_id, libraryAlbumId: album.id, liked: !!album.liked, missing });
    setLikeBusy(false);
    reload();
  };

  // Lire l’album : ce qui manque se télécharge et rejoint la file dans l’ordre, sans like.
  const listen = () => {
    if (isThis) { player.toggle(); return; }
    if (missing > 0 && data.deezer_id) { listenAlbum(data.deezer_id).finally(reload); return; }
    player.playList(present, 0, context);
  };

  // Une image choisie sur l’appareil devient la pochette de l’album, et la garde.
  const pickCover = async (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file) return;
    try {
      await api.upload(`/api/albums/${album.id}/cover`, file);
      bumpLibrary();
      toast('Pochette changée');
    } catch (err) { toastError(err); }
  };

  const menu = () => openSheet('menu', { title: album.title, items: [
    { group: 'play', icon: 'shuffle', label: 'Lecture aléatoire', onClick: () => player.playShuffled(present, context) },
    { group: 'play', icon: 'play-next', label: 'Lire ensuite', onClick: () => player.addNext(present) },
    { group: 'play', icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(present) },
    { group: 'play', icon: 'list-plus', label: 'Ajouter à une playlist…', onClick: () => setTimeout(() => openSheet('add-to-playlist', { tracks: present }), 0) },
    keepMenuItem({ kind: 'album', id: album.id, name: album.title, cover: album.cover, tracks: present, payload: data, offline: data.offline }),
    { group: 'go', icon: 'user', label: 'Aller à l’artiste', onClick: () => navigate('/artiste/' + album.artist_id) },
    panelMenuItem('album', album.id),
    { group: 'edit', icon: 'edit', label: 'Corriger l’album', onClick: () => setTimeout(() => openSheet('edit-album', { album }), 0) },
    // Le sélecteur de fichier doit s’ouvrir dans le geste même : pas de setTimeout ici.
    { group: 'edit', icon: 'disc', label: 'Changer la pochette…', onClick: () => coverInput.current && coverInput.current.click() },
    { group: 'export', icon: 'file', label: 'Exporter en M3U', href: `/api/albums/${album.id}/export.m3u` },
    { group: 'danger', icon: 'trash', label: 'Supprimer l’album…', danger: true, onClick: () => setTimeout(() => openSheet('confirm', {
      title: 'Supprimer l’album ?',
      text: `${album.title} et ses ${present.length} morceau${present.length > 1 ? 'x' : ''} quittent la bibliothèque. Les fichiers téléchargés par Melos partent dans la corbeille du Mac ; un fichier importé ailleurs reste sur le disque.`,
      confirmLabel: 'Supprimer',
      onConfirm: async () => {
        try {
          const r = await api.del(`/api/albums/${album.id}?delete_file=1`);
          // L'album part avec ses titres : ils quittent aussi la file, sinon le lecteur rejoue un
          // morceau dont le fichier n'existe plus.
          for (const row of present) player.dropTrack(row.id);
          bumpLibrary();
          toast(`${r.deleted} morceau${r.deleted > 1 ? 'x' : ''} supprimé${r.deleted > 1 ? 's' : ''}`);
          navigate('/bibliotheque');
        } catch (err) { toastError(err); }
      },
    }), 0) },
  ].filter(Boolean) });

  let seen = -1;
  const facts = albumFacts(album.year, rows.length, data.duration);
  // iPhone : le cœur se pose sur la pochette, le play passe au centre sous le titre (aléatoire à
  // gauche, ⋯ à droite), et l’année, le nombre de titres et la durée descendent sous la tracklist.
  // Le Mac garde sa rangée (views-extra.css § en-têtes).
  return html`
    <div class="hero album-hero">
      <div class="hero-art">
        <${Cover} src=${album.cover} title=${album.title} seed=${album.title} eager />
        <${CoverHeart} liked=${album.liked} busy=${likeBusy} onClick=${toggleAlbumLike} />
      </div>
      <div class="info">
        <h1>${album.title}</h1>
        <div class="meta"><a href=${link('/artiste/' + album.artist_id)}>${album.artist}</a><span class="hide-mobile">${album.year ? ' · ' + album.year : ''} · ${plural(rows.length, 'titre', 'titres')}${data.duration ? ' · ' + fmtTotal(data.duration) : ''}</span><${KeptMark} kind="album" id=${album.id} /></div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire l’album'} onClick=${listen} />
          <button class="icon-btn" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(present, context)}><${Icon} name="shuffle" /></button>
          <button class=${'icon-btn heart hide-mobile' + (album.liked ? ' liked' : '')} aria-pressed=${album.liked ? 'true' : 'false'} disabled=${likeBusy}
            aria-label=${album.liked ? 'Retirer l’album de ta bibliothèque' : 'Ajouter l’album à ta bibliothèque'}
            onClick=${toggleAlbumLike}><${Icon} name=${album.liked ? 'heart-fill' : 'heart'} /></button>
          <button aria-haspopup="menu" class="icon-btn hero-more" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>
          <input type="file" ref=${coverInput} accept="image/jpeg,image/png,image/webp" hidden onChange=${pickCover} />
        </div>
      </div>
    </div>
    <div class="tracks">${rows.map((row, i) => {
      const at = row.track && !row.away ? ++seen : 0;
      return html`<${AlbumRow} key=${row.track ? 't' + row.track.id : 'm' + row.position + row.title}
        row=${{ ...row, artist: album.artist }} present=${present} index=${at} context=${context}
        current=${ctx.current} playing=${isThis && ctx.playing} onPlay=${playMissing}
        onPlayTrack=${playTrack} onLike=${likeMissing} />`;
    })}</div>
    ${facts && html`<p class="tracks-foot hide-desktop">${facts}</p>`}
    ${others.length > 0 && html`<div class="spacer lg"></div><${Section} title=${'Plus de ' + album.artist}>
      <div class="rail">${others.map((a) => html`<${Tile} key=${a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title} subtitle=${a.year ? String(a.year) : 'Album'} />`)}</div>
    </${Section}>`}
  `;
}
