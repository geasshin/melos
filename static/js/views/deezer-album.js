// Fiche d’un album du catalogue, présent ou non dans la bibliothèque : tracklist complète. Deux effets :
// écouter (télécharger et jouer, sans like) et aimer (télécharger et garder, sans jouer), au titre comme
// à l’album. Exporte aussi ce que la discographie et la page d’album partagent.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { ui, useStore, toast, toastError, bumpLibrary, openSheet } from '../store.js';
import { useApi, Cover, Loader, ErrorNotice, Empty, PlayButton, Ring, CoverHeart } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { setMuted, trackMenu } from '../actions.js';
import { back, link, navigate } from '../router.js';
import { albumFacts, fmtTime, fmtTotal, plural } from '../fmt.js';

export const KIND = { album: 'Album', single: 'Single', ep: 'EP', compile: 'Compilation' };
const ACTIVE = ['queued', 'searching', 'downloading', 'processing', 'choice'];

// Même clé que `models.name_key` côté serveur : casse, accents et ponctuation ne comptent pas.
export function nameKey(text) {
  if (!text) return '';
  return String(text).normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/&/g, ' and ')
    .replace(/[^\p{L}\p{N}_]+/gu, ' ').replace(/\s+/g, ' ').trim();
}

// Le client ne parle qu’au Mac : une pochette distante passe par le proxy d’images.
export function proxied(url) {
  if (!url) return null;
  return url.startsWith('/') ? url : '/api/image?u=' + encodeURIComponent(url);
}

// ------------------------------------------------------------------ les deux effets d’un album
// Aimer un album : il entre dans la bibliothèque et ce qui manque se télécharge, sans se jouer.
// Le lot `POST /api/albums/download` (source « album ») garde ses titres et aime l’album ; un album
// déjà connu s’aime tout de suite par `POST /api/albums/<id>/like`. Retirer le cœur ne touche à rien d’autre.
export async function likeAlbum({ deezerId, libraryAlbumId = null, liked = false, missing = 1 }) {
  try {
    if (liked) {
      await api.post(`/api/albums/${libraryAlbumId}/like`, { liked: false });
      bumpLibrary();
      toast('Album retiré de ta bibliothèque');
      return false;
    }
    if (libraryAlbumId) await api.post(`/api/albums/${libraryAlbumId}/like`, { liked: true });
    if (missing > 0 && deezerId) {
      const res = await api.post('/api/albums/download', { deezer_album_id: deezerId });
      window.dispatchEvent(new Event('melos:downloads'));
      // Tout était déjà là : le serveur vient d’aimer l’album existant, les écrans doivent le relire.
      if (!libraryAlbumId && !res.queued && !res.already_queued) { bumpLibrary(); toast('Tout est déjà dans ta bibliothèque'); return true; }
    }
    bumpLibrary();
    toast('Album ajouté à ta bibliothèque');
    return true;
  } catch (err) { toastError(err); return null; }
}

// Aimer un titre absent : il se télécharge et entre dans la bibliothèque, sans se jouer ni couper ce
// qui joue (le lecteur n’est pas sollicité). Rend le job créé ; `waitForJob(job.id)` attend sa fin.
export async function keepTrack(item) {
  const { download } = await api.post('/api/downloads', {
    query: `${item.title} ${item.artist}`, title: item.title, artist: item.artist, album: item.album || null,
    duration: item.duration || null, isrc: item.isrc || null, thumbnail: item.thumbnail_raw || null, like: true,
  });
  window.dispatchEvent(new Event('melos:downloads'));
  toast(`« ${item.title} » rejoint ta bibliothèque`);
  return download;
}

function byPosition(tracks) {
  return (tracks || []).map((t, i) => ({ t, i })).sort((a, b) => ((a.t.disk_number || 1) - (b.t.disk_number || 1))
    || ((a.t.track_position || a.i + 1) - (b.t.track_position || b.i + 1))).map((x) => x.t);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export async function waitForJob(id) {
  for (let n = 0; n < 1200; n += 1) {
    try {
      const { download } = await api.get(`/api/downloads/${id}`);
      if (download.status === 'done') return download.track || null;
      if (['error', 'cancelled', 'choice'].includes(download.status)) return null;
    } catch { return null; }
    await sleep(1500);
  }
  return null;
}

// Écouter un album : les titres présents se jouent, les absents se téléchargent sans like, dans
// l’ordre de la tracklist, et rejoignent la file à mesure qu’ils arrivent. Rien n’est aimé.
export async function listenAlbum(deezerId) {
  let data;
  try { data = await api.get(`/api/deezer/albums/${deezerId}`); } catch (err) { toastError(err); return; }
  const album = data.album;
  const rows = byPosition(data.tracks);
  if (!rows.length) return;
  const lid = album.library_album_id || null;
  const context = lid ? { type: 'album', id: lid, name: album.title } : null;
  const owned = new Map();
  if (lid) {
    try { for (const t of (await api.get(`/api/albums/${lid}`)).tracks || []) owned.set(t.id, t); } catch { /* lu titre par titre */ }
  }
  const trackOf = async (id) => {
    if (owned.has(id)) return owned.get(id);
    try { return (await api.get(`/api/tracks/${id}`)).track || null; } catch { return null; }
  };
  const itemOf = (t) => ({
    title: t.title, artist: t.artist || album.artist, album: album.title, duration: t.duration, isrc: t.isrc || null,
    thumbnail_raw: album.cover || null,
  });

  // Les titres présents en tête de la tracklist partent tout de suite, avec le contexte de l’album.
  let lead = 0;
  const head = [];
  while (lead < rows.length && rows[lead].in_library) {
    const t = await trackOf(rows[lead].in_library);
    if (!t) break;
    head.push(t); lead += 1;
  }
  let anchor = null;
  if (head.length) {
    player.playList(head, 0, context);
    anchor = head[0].id;
    if (lead === rows.length) return;
  }
  // Le premier absent passe par le lecteur s’il ouvre l’album ; son job existe avant les suivants,
  // et le Mac les prend dans l’ordre.
  let started = Promise.resolve(null);
  let next = lead;
  if (!head.length) {
    let created;
    const queued = new Promise((r) => { created = r; });
    started = player.downloadAndPlay({ ...itemOf(rows[0]), like: false }, { context, onUpdate: (d) => created(d) })
      .catch(() => null).finally(() => created(null));
    if (!(await queued)) return;
    next = 1;
  }
  const rest = [];
  for (const t of rows.slice(next)) {
    if (t.in_library) { rest.push({ id: t.in_library }); continue; }
    const it = itemOf(t);
    try {
      const { download } = await api.post('/api/downloads', {
        query: `${it.title} ${it.artist}`, title: it.title, artist: it.artist, album: it.album, duration: it.duration,
        isrc: it.isrc, thumbnail: it.thumbnail_raw, like: false,
      });
      rest.push(download.status === 'done' && download.track ? { track: download.track } : { job: download.id });
    } catch { /* un titre refusé n’arrête pas l’album */ }
  }
  if (rest.length) window.dispatchEvent(new Event('melos:downloads'));
  if (!anchor) {
    const first = await started;
    if (!first || !first.track) return;
    anchor = first.track.id;
  }
  // Chaque titre rejoint la file quand il est prêt, tant que l’album est encore ce qui joue.
  for (const r of rest) {
    const t = r.track || (r.id ? await trackOf(r.id) : await waitForJob(r.job));
    if (!t || t.muted) continue;   // masqué : l’album le saute (un ajout seul vaudrait un choix)
    if (!playerStore.get().queue.some((q) => q.id === anchor)) return;
    player.addToQueue([t]);
  }
}

// Les téléchargements en cours, rangés par titre et artiste, et par album.
function useActiveJobs() {
  return useStore(ui, (s) => (s.downloads && s.downloads.items) || []).filter((d) => ACTIVE.includes(d.status));
}

export function useAlbumJobs(albumTitle) {
  const key = nameKey(albumTitle);
  return useActiveJobs().filter((d) => key && nameKey(d.album) === key);
}

// Un album Deezer et son état dans la bibliothèque. Le serveur marque `in_library` quand il relie
// l’album ; sinon la correspondance se fait ici, par titre et artiste, comme la file de téléchargement.
export function useDeezerAlbum(deezerId) {
  const dz = useApi(deezerId ? `/api/deezer/albums/${deezerId}` : null);
  const album = dz.data && dz.data.album;
  const artist = album && album.artist;
  const local = useApi(artist ? `/api/tracks?q=${encodeURIComponent(artist)}&limit=1000` : null);
  const jobs = useActiveJobs();
  if (!dz.data) return { ...dz, rows: [], missing: 0, present: 0, pending: 0, libraryAlbumId: null };

  const albumKey = nameKey(album.title);
  const byPair = new Map();
  for (const t of (local.data && local.data.items) || []) {
    const k = nameKey(t.title) + '|' + nameKey(t.artist);
    const prev = byPair.get(k);
    // Le titre rangé dans cet album passe avant un single ou une compilation du même nom.
    if (!prev || (nameKey(t.album) === albumKey && nameKey(prev.album) !== albumKey)) byPair.set(k, t);
  }
  const byIsrc = new Map(((local.data && local.data.items) || []).filter((t) => t.isrc).map((t) => [String(t.isrc).toUpperCase(), t]));
  const jobByPair = new Map(jobs.map((d) => [nameKey(d.title) + '|' + nameKey(d.artist), d]));

  const localById = new Map(((local.data && local.data.items) || []).map((t) => [t.id, t]));
  const rows = (dz.data.tracks || []).map((t) => {
    const artistName = t.artist || artist;
    const k = nameKey(t.title) + '|' + nameKey(artistName);
    const matched = (t.isrc && byIsrc.get(String(t.isrc).toUpperCase())) || byPair.get(k) || null;
    // L'identifiant local vient du serveur : /api/tracks ne rend que les titres aimés, donc un
    // titre téléchargé sans like n'y figure pas et deviendrait invisible dans cette fiche.
    const id = t.in_library || (matched && matched.id) || null;
    const own = id
      ? { ...(localById.get(id) || matched || { id, title: t.title, artist: artistName,
            album: album.title, duration: t.duration, cover: null }),
          liked: typeof t.liked === 'boolean' ? t.liked : !!((localById.get(id) || matched || {}).liked) }
      : null;
    return { dz: t, artist: artistName, own, present: !!id, job: id ? null : jobByPair.get(k) || null };
  });
  const present = rows.filter((r) => r.present).length;
  const pending = rows.filter((r) => !r.present && r.job).length;
  const missing = rows.length - present - pending;
  const ids = rows.filter((r) => r.own && r.own.album_id && nameKey(r.own.album) === albumKey).map((r) => r.own.album_id);
  const libraryAlbumId = album.library_album_id || ids[0] || null;
  return { ...dz, rows, present, pending, missing, libraryAlbumId };
}

function itemFor(row, album) {
  const release = String(album.release_date || '');
  return {
    title: row.dz.title, artist: row.artist, album: album.title, duration: row.dz.duration, isrc: row.dz.isrc || null,
    track_no: row.dz.track_position, disc_no: row.dz.disk_number,
    year: /^\d{4}/.test(release) ? Number(release.slice(0, 4)) : null, thumbnail: album.cover,
  };
}

// La ligne de la page d’album (ui.js, AlbumRow), avec ses cases dans le même ordre : index, titre et
// sous-titre (l’artiste, ou « Absent de ta bibliothèque »), la place du cœur, la durée, le ⋯. Une case
// vide prend la taille du bouton qu’elle remplace : une ligne absente a la hauteur et la gouttière
// d’une ligne possédée. Pendant un téléchargement, l’anneau tient la place du cœur.
function Row({ row, index, numbered, context, onPlay, onFetch, onLike, busy }) {
  const now = useStore(playerStore, (s) => ({ id: (s.queue[s.index] || {}).id, playing: s.playing }));
  const t = row.dz;
  const own = row.present ? row.own : null;
  const isCurrent = !!own && now.id === own.id;
  const n = t.track_position || index + 1;
  // Au survol, le numéro laisse la place au bouton lecture ; sur un titre absent, ce clic le
  // télécharge puis le joue, au lieu d’imposer une flèche de téléchargement.
  const lead = isCurrent
    ? html`<${Icon} name=${now.playing ? 'pause' : 'play'} />`
    : html`<span class="n">${n}</span>`;
  const play = () => { if (own) onPlay(own); else onFetch(row); };
  const sub = own ? row.artist
    : row.job ? (row.job.status === 'choice' ? 'À choisir dans Téléchargements' : 'En téléchargement')
    : busy ? 'En téléchargement' : 'Absent de ta bibliothèque';
  const heart = own
    ? (own.muted
        ? html`<button class="icon-btn heart is-muted" aria-pressed="true" aria-label=${'Ne plus masquer ' + t.title}
            onClick=${(e) => { e.stopPropagation(); setMuted(own, false); }}><${Icon} name="heart-off" /></button>`
        : html`<button class=${'icon-btn heart' + (own.liked ? ' liked' : '')} aria-pressed=${own.liked ? 'true' : 'false'}
            aria-label=${own.liked ? `Retirer ${t.title} de tes titres aimés` : `Aimer ${t.title}`}
            onClick=${(e) => { e.stopPropagation(); onLike(row); }}><${Icon} name=${own.liked ? 'heart-fill' : 'heart'} /></button>`)
    : row.present ? html`<span class="heart-slot"></span>`
    : row.job || busy ? html`<span class="heart-slot ring-slot" role="status" aria-label=${`${t.title} en téléchargement`}><${Ring} size=${22} value=${row.job ? row.job.progress || 0 : 0} indeterminate=${!row.job || row.job.status !== 'downloading'} /></span>`
    : html`<button class="icon-btn heart" aria-label=${`Aimer ${t.title} et le garder`} onClick=${(e) => { e.stopPropagation(); onLike(row); }}><${Icon} name="heart" /></button>`;
  const attrs = {
    role: 'button', tabindex: 0, onClick: play,
    onKeyDown: (e) => { if (e.key === 'Enter') play(); },
    ...(own ? { onContextMenu: (e) => { e.preventDefault(); trackMenu(own, { context }); } } : {}),
  };
  const cls = ['trow no-cover', numbered ? '' : 'no-idx', own ? '' : 'missing', isCurrent ? 'playing' : '', own && own.muted ? 'is-muted' : ''];
  return html`<div class=${cls.filter(Boolean).join(' ')} ...${attrs}>
    ${numbered && html`<span class="idx">${lead}<span class="hover-play" aria-hidden="true"><${Icon} name=${isCurrent && now.playing ? 'pause' : 'play'} /></span></span>`}
    <div class="txt"><div class="t">${t.title}</div><div class="s"><span class="ellipsis">${sub}</span>${t.duration ? html`<span class="dur-inline hide-desktop">${fmtTime(t.duration)}</span>` : null}</div></div>
    <div class="end">
      ${heart}
      <span class="dur">${fmtTime(t.duration)}</span>
      ${own ? html`<button aria-haspopup="menu" class="icon-btn more" aria-label=${`Options pour ${t.title}`} onClick=${(e) => { e.stopPropagation(); trackMenu(own, { context }); }}><${Icon} name="more" /></button>`
        : html`<span class="more-slot"></span>`}
    </div>
  </div>`;
}

export function DeezerAlbumView({ params, query }) {
  const deezerId = Number(params.id);
  const state = useDeezerAlbum(Number.isFinite(deezerId) ? deezerId : null);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  const [busy, setBusy] = useState({});
  const [likeBusy, setLikeBusy] = useState(false);
  const artistId = query && query.get('artiste');

  if (state.loading && !state.data) return html`<${Loader} text="Lecture de la tracklist…" />`;
  if (state.error && !state.data) {
    if (state.error.status === 404) {
      return html`<${Empty} title="Album introuvable" text="Cet album n’est pas au catalogue, ou n’y est plus.">
        <button class="btn btn-secondary" onClick=${() => back(artistId ? '/artiste/' + artistId : '/bibliotheque')}><${Icon} name="chevron-left" />Retour</button></${Empty}>`;
    }
    return html`<${ErrorNotice} error=${state.error} retry=${state.reload} />`;
  }
  const { album } = state.data;
  // L’artiste de l’album, s’il a une fiche ; sinon celui d’où l’on vient (C-49 : REPLICA 2 ouvert depuis
  // la fiche de Huntrill mène à Hologram Lo’, l’artiste de l’album).
  const albumArtistId = album.local_artist_id || artistId;
  const rows = state.rows;
  const owned = rows.filter((r) => r.own);
  const context = state.libraryAlbumId ? { type: 'album', id: state.libraryAlbumId, name: album.title } : null;
  const isThis = context && ctx.c && ctx.c.type === 'album' && ctx.c.id === context.id;
  const playOwned = (track) => {
    const list = owned.map((r) => r.own);
    player.playList(list, Math.max(0, list.findIndex((t) => t.id === track.id)), context, { chosen: true });
  };
  const year = String(album.release_date || '').slice(0, 4);
  // Sans position de piste, la liste arrive triée par titre : un numéro serait faux, on n’en montre pas.
  const numbered = rows.some((r) => r.dz.track_position);
  const total = rows.reduce((s, r) => s + (r.dz.duration || 0), 0);

  // Un titre absent se lance ou s’aime depuis la fiche : dans les deux cas le téléchargement part
  // en fond. Aimer le garde, écouter ne l’ajoute pas aux titres aimés.
  const fetchAndPlay = async (row) => {
    const key = row.dz.id || row.dz.title;
    setBusy((b) => ({ ...b, [key]: true }));
    try {
      const item = itemFor(row, album);
      await player.downloadAndPlay({ ...item, thumbnail_raw: item.thumbnail, like: false }, { context });
      state.reload();
    } catch (err) { toastError(err); }
    setBusy((b) => ({ ...b, [key]: false }));
  };
  // Les deux effets, au niveau de l’album : le triangle écoute (télécharge et joue, sans like),
  // le cœur aime (télécharge et garde, sans jouer). Aucun bouton de téléchargement.
  const listen = () => {
    if (isThis) { player.toggle(); return; }
    if (state.missing === 0 && state.pending === 0 && owned.length) { playOwned(owned[0].own); return; }
    listenAlbum(album.id).finally(() => state.reload());
  };
  const toggleAlbumLike = async () => {
    setLikeBusy(true);
    await likeAlbum({ deezerId: album.id, libraryAlbumId: state.libraryAlbumId, liked: !!album.liked, missing: state.missing });
    setLikeBusy(false);
    state.reload();
  };
  const likeTrack = async (row) => {
    if (row.own) {
      try {
        const liked = !row.own.liked;
        await api.post(`/api/tracks/${row.own.id}/like`, { liked });
        toast(liked ? 'Titre ajouté à tes titres aimés' : 'Titre retiré de tes titres aimés');
        state.reload();
      } catch (err) { toastError(err); }
      return;
    }
    const key = row.dz.id || row.dz.title;
    setBusy((b) => ({ ...b, [key]: true }));
    try {
      const item = itemFor(row, album);
      const job = await keepTrack({ ...item, thumbnail_raw: item.thumbnail });
      waitForJob(job.id).then(() => state.reload());
    } catch (err) { toastError(err); }
    setBusy((b) => ({ ...b, [key]: false }));
  };
  // iPhone : même en-tête que la page d’album (cœur sur la pochette, play au centre, faits en pied de
  // tracklist) ; « Ouvrir l’album » passe dans le ⋯, le compteur d’attente disparaît.
  const facts = albumFacts(year, rows.length, total);
  const menuItems = [
    ...(albumArtistId ? [{ group: 'go', icon: 'user', label: 'Aller à l’artiste', onClick: () => navigate('/artiste/' + albumArtistId) }] : []),
    ...(state.libraryAlbumId ? [{ group: 'go', icon: 'disc', label: 'Ouvrir l’album', onClick: () => navigate('/album/' + state.libraryAlbumId) }] : []),
  ];
  return html`
    <div class="hero album-hero">
      <div class="hero-art">
        <${Cover} src=${proxied(album.cover)} title=${album.title} seed=${album.title} eager />
        <${CoverHeart} liked=${!!album.liked} busy=${likeBusy} onClick=${toggleAlbumLike} />
      </div>
      <div class="info">
        <h1>${album.title}</h1>
        <div class="meta">${albumArtistId ? html`<a href=${link('/artiste/' + albumArtistId)}>${album.artist}</a>` : html`<b class="dz-artist">${album.artist}</b>`}<span class="hide-mobile">${year ? ' · ' + year : ''}
          · ${plural(rows.length, 'titre', 'titres')}${total ? ' · ' + fmtTotal(total) : ''}${state.present ? ` · ${state.present} dans ta bibliothèque` : ''}</span></div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire l’album'} onClick=${listen} />
          <button class=${'icon-btn heart hide-mobile' + (album.liked ? ' liked' : '')} aria-pressed=${album.liked ? 'true' : 'false'} disabled=${likeBusy}
            aria-label=${album.liked ? 'Retirer l’album de ta bibliothèque' : 'Ajouter l’album à ta bibliothèque'}
            onClick=${toggleAlbumLike}><${Icon} name=${album.liked ? 'heart-fill' : 'heart'} /></button>
          ${state.libraryAlbumId && html`<a class="btn btn-secondary hide-mobile" href=${link('/album/' + state.libraryAlbumId)}><${Icon} name="disc" />Ouvrir l’album</a>`}
          ${menuItems.length > 0 && html`<button aria-haspopup="menu" class="icon-btn hero-more hide-desktop" aria-label="Plus d’options"
            onClick=${() => openSheet('menu', { title: album.title, items: menuItems })}><${Icon} name="more" /></button>`}
          ${state.pending > 0 && html`<span class="dz-status hide-mobile" role="status"><${Ring} size=${20} indeterminate />${plural(state.pending, 'titre', 'titres')} en téléchargement</span>`}
        </div>
      </div>
    </div>
    <div class="tracks">${rows.map((r, i) => html`<${Row} key=${(r.dz.id || r.dz.title) + ':' + i} row=${r} index=${i} numbered=${numbered}
      context=${context} onPlay=${playOwned} busy=${!!busy[r.dz.id || r.dz.title]}
      onFetch=${fetchAndPlay} onLike=${likeTrack} />`)}</div>
    ${facts && html`<p class="tracks-foot hide-desktop">${facts}</p>`}
  `;
}
