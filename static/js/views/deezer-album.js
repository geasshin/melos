// Fiche d’un album Deezer, présent ou non dans la bibliothèque : tracklist complète, un titre à la fois
// ou tous les manquants. Exporte aussi ce que la discographie et la page d’album partagent.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { ui, useStore, toast, toastError } from '../store.js';
import { useApi, Cover, Loader, ErrorNotice, Empty, PlayButton, Ring, BusyLabel } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { trackMenu } from '../actions.js';
import { back, link } from '../router.js';
import { fmtTime, fmtTotal, plural } from '../fmt.js';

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

// Le serveur ne met en file que les titres absents ; le message dit lequel des trois cas s’est produit.
export function announce(res) {
  window.dispatchEvent(new Event('melos:downloads'));
  if (res.queued > 0) return toast(`${plural(res.queued, 'titre', 'titres')} en téléchargement`);
  if (res.already_queued > 0) return toast('Ces titres sont déjà en téléchargement');
  return toast('Tout est déjà dans ta bibliothèque');
}

export async function downloadAlbum(deezerId) {
  try { announce(await api.post('/api/albums/download', { deezer_album_id: deezerId })); return true; } catch (err) { toastError(err); return false; }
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

function Row({ row, index, numbered, context, onPlay, onFetch, onLike, busy }) {
  const now = useStore(playerStore, (s) => ({ id: (s.queue[s.index] || {}).id, playing: s.playing }));
  const t = row.dz;
  const isCurrent = row.own && now.id === row.own.id;
  const n = t.track_position || index + 1;
  // Au survol, le numéro laisse la place au bouton lecture ; sur un titre absent, ce clic le
  // télécharge puis le joue, au lieu d’imposer une flèche de téléchargement.
  const lead = isCurrent
    ? html`<span class=${'eq' + (now.playing ? '' : ' paused')} aria-hidden="true"><i></i><i></i><i></i></span>`
    : html`<span class="n">${n}</span><span class="hover-play" aria-hidden="true"><${Icon} name="play" /></span>`;
  const play = () => { if (row.own) onPlay(row.own); else onFetch(row); };
  // Un titre présent est téléchargé, rien de plus : aimer est un geste à part, l'album aussi.
  const sub = row.present
    ? (row.own && row.own.liked
        ? html`<span class="ok"><${Icon} name="check" /></span><span class="ellipsis">Dans tes titres aimés</span>`
        : html`<span class="ellipsis">Téléchargé</span>`)
    : html`<span class="ellipsis">${row.job ? (row.job.status === 'choice' ? 'À choisir dans Téléchargements' : 'En téléchargement') : row.artist}</span>`;
  const attrs = {
    role: 'button', tabindex: 0, onClick: play,
    onKeyDown: (e) => { if (e.key === 'Enter') play(); },
    ...(row.own ? { onContextMenu: (e) => { e.preventDefault(); trackMenu(row.own, { context }); } } : {}),
  };
  return html`<div class=${`trow no-cover dz-row ${numbered ? '' : 'no-idx'} ${row.present ? 'own' : 'absent'} ${isCurrent ? 'playing' : ''}`} ...${attrs}>
    ${numbered && html`<span class="idx">${lead}</span>`}
    <div class="txt"><div class="t">${t.title}</div><div class="s">${sub}</div></div>
    <div class="end">
      <span class="dur">${fmtTime(t.duration)}</span>
      ${row.present && row.own
        ? [
            html`<button class=${'icon-btn heart' + (row.own.liked ? ' liked' : '')} aria-pressed=${row.own.liked ? 'true' : 'false'}
              aria-label=${row.own.liked ? `Retirer ${t.title} de tes titres aimés` : `Aimer ${t.title}`}
              onClick=${(e) => { e.stopPropagation(); onLike(row); }}><${Icon} name=${row.own.liked ? 'heart-fill' : 'heart'} /></button>`,
            html`<button class="icon-btn more" aria-label=${`Options pour ${t.title}`} onClick=${(e) => { e.stopPropagation(); trackMenu(row.own, { context }); }}><${Icon} name="more" /></button>`,
          ]
        : row.present ? html`<span class="dz-slot"></span>`
        : row.job || busy ? html`<span class="dz-slot" role="status" aria-label=${`${t.title} en téléchargement`}><${Ring} size=${22} value=${row.job ? row.job.progress || 0 : 0} indeterminate=${!row.job || row.job.status !== 'downloading'} /></span>`
        : html`<button class="icon-btn heart" aria-label=${`Aimer ${t.title} et le garder`} onClick=${(e) => { e.stopPropagation(); onLike(row); }}><${Icon} name="heart" /></button>`}
    </div>
  </div>`;
}

export function DeezerAlbumView({ params, query }) {
  const deezerId = Number(params.id);
  const state = useDeezerAlbum(Number.isFinite(deezerId) ? deezerId : null);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  const [busy, setBusy] = useState({});
  const [allBusy, setAllBusy] = useState(false);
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
  const rows = state.rows;
  const owned = rows.filter((r) => r.own);
  const context = state.libraryAlbumId ? { type: 'album', id: state.libraryAlbumId, name: album.title } : null;
  const isThis = context && ctx.c && ctx.c.type === 'album' && ctx.c.id === context.id;
  const playOwned = (track) => {
    const list = owned.map((r) => r.own);
    player.playList(list, Math.max(0, list.findIndex((t) => t.id === track.id)), context);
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
      await player.downloadAndPlay({ ...item, thumbnail_raw: item.thumbnail, like: false });
      state.reload();
    } catch (err) { toastError(err); }
    setBusy((b) => ({ ...b, [key]: false }));
  };
  const toggleAlbumLike = async () => {
    try {
      await api.post(`/api/albums/${state.libraryAlbumId}/like`, { liked: !album.liked });
      toast(album.liked ? 'Album retiré de ta bibliothèque' : 'Album ajouté à ta bibliothèque');
      state.reload();
    } catch (err) { toastError(err); }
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
      await player.downloadAndPlay({ ...item, thumbnail_raw: item.thumbnail, like: true });
      state.reload();
    } catch (err) { toastError(err); }
    setBusy((b) => ({ ...b, [key]: false }));
  };
  const downloadAll = async () => { setAllBusy(true); await downloadAlbum(album.id); setAllBusy(false); };

  let main;
  if (state.missing > 0) {
    const label = state.present + state.pending === 0 ? 'Tout télécharger'
      : state.missing === 1 ? 'Télécharger le titre manquant' : `Télécharger les ${state.missing} manquants`;
    main = html`<button class="btn btn-primary" disabled=${allBusy} onClick=${downloadAll}><${Icon} name="download" /><${BusyLabel} busy=${allBusy} idle=${label} active="Envoi…" /></button>`;
  } else if (state.pending > 0) {
    main = html`<span class="dz-status" role="status"><${Ring} size=${20} indeterminate />${plural(state.pending, 'titre', 'titres')} en téléchargement</span>`;
  } else if (state.libraryAlbumId) {
    main = html`<span class="dz-hero-actions">
      <a class="btn btn-secondary" href=${link('/album/' + state.libraryAlbumId)}><${Icon} name="more" />Ouvrir l’album</a>
      <button class=${'icon-btn heart' + (album.liked ? ' liked' : '')} aria-pressed=${album.liked ? 'true' : 'false'}
        aria-label=${album.liked ? 'Retirer l’album de ta bibliothèque' : 'Ajouter l’album à ta bibliothèque'}
        onClick=${toggleAlbumLike}><${Icon} name=${album.liked ? 'heart-fill' : 'heart'} /></button>
    </span>`;
  } else {
    main = html`<span class="dz-status"><${Icon} name="check" />Déjà téléchargé</span>`;
  }

  return html`
    <div class="hero">
      <${Cover} src=${proxied(album.cover)} title=${album.title} seed=${album.title} eager />
      <div class="info">
        <h1>${album.title}</h1>
        <div class="meta">${artistId ? html`<a href=${link('/artiste/' + artistId)}>${album.artist}</a>` : html`<b class="dz-artist">${album.artist}</b>`}${year ? ' · ' + year : ''}
          · ${plural(rows.length, 'titre', 'titres')}${total ? ' · ' + fmtTotal(total) : ''}${state.present ? ` · ${state.present} dans ta bibliothèque` : ''}</div>
        <div class="actions">
          ${main}
          ${owned.length > 0 && html`<${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire les titres présents'}
            onClick=${() => (isThis ? player.toggle() : playOwned(owned[0].own))} />`}
        </div>
      </div>
    </div>
    <div class="tracks">${rows.map((r, i) => html`<${Row} key=${(r.dz.id || r.dz.title) + ':' + i} row=${r} index=${i} numbered=${numbered}
      context=${context} onPlay=${playOwned} busy=${!!busy[r.dz.id || r.dz.title]}
      onFetch=${fetchAndPlay} onLike=${likeTrack} />`)}</div>
  `;
}
