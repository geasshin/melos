// Page d’un artiste : titres populaires, albums de la bibliothèque, cœur, discographie complète (Deezer).
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { bumpLibrary, closeSheet, openSheet, toast, toastError, useStore } from '../store.js';
import { useApi, Cover, TrackList, Tile, Section, Loader, ErrorNotice, PlayButton, Ring, BusyLabel, onPhone } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import * as actions from '../actions.js';
import { api, qs } from '../api.js';
import { link, navigate } from '../router.js';
import { FormError } from '../sheets.js';
import { plural, fmtTime } from '../fmt.js';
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
    try { await player.downloadAndPlay({ ...item(t), like: false }, { context: { type: 'artist', id: artistId, name: artistName } }); }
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
  return html`<section class="section flush">
    <div class="section-head pad"><h2 class="sec-title">Populaires</h2></div>
    <div class="tracks">${items.map((t, i) => {
      const off = gone(t);
      const kept = liked.has(t.title);
      return html`<div class=${'trow no-cover' + (off ? ' unavailable' : '')} key=${t.title + i}
          ...${off ? {} : { role: 'button', tabindex: 0, 'aria-label': `Écouter ${t.title}`, onClick: () => play(t), onKeyDown: (e) => { if (e.key === 'Enter') play(t); } }}>
        <span class="idx">${busy === t.title ? html`<${Ring} size=${15} indeterminate />` : html`<span class="n">${i + 1}</span>`}
          ${!off && html`<span class="hover-play" aria-hidden="true"><${Icon} name="play" /></span>`}</span>
        <div class="txt"><div class="t">${t.title}</div><div class="s"><span class="ellipsis">${off ? 'Indisponible' : (t.album || artistName)}</span>${t.duration ? html`<span class="dur-inline hide-desktop">${fmtTime(t.duration)}</span>` : null}</div></div>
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

// C-10 : sur une grande discographie, un filtre par type de sortie et un tri par date. Le filtre ne
// propose que les types présents, et n’apparaît que s’il y en a plusieurs ; « Tout » reste le départ.
const KIND_ORDER = ['album', 'single', 'ep', 'compile'];
const KIND_PLURAL = { album: 'Albums', single: 'Singles', ep: 'EP', compile: 'Compilations' };
const kindOf = (a) => (KIND[a.record_type] ? a.record_type : 'album');
const dateOf = (a) => a.release_date || '';

export function arrangeDisco(items, kind, newestFirst) {
  const shown = kind ? items.filter((a) => kindOf(a) === kind) : items.slice();
  // Tri stable : à date égale (ou inconnue), l’ordre du catalogue est gardé ; une date inconnue va en fin.
  return shown.map((a, i) => [a, i]).sort(([a, i], [b, j]) => {
    const da = dateOf(a); const db = dateOf(b);
    if (da === db) return i - j;
    if (!da) return 1;
    if (!db) return -1;
    return newestFirst ? (da < db ? 1 : -1) : (da < db ? -1 : 1);
  }).map(([a]) => a);
}

function DiscoTools({ kinds, kind, setKind, newestFirst, setNewestFirst, many }) {
  return html`<div class="disco-tools">
    ${kinds.length > 1 && html`<div class="chips disco-kinds" role="group" aria-label="Type de sortie">
      <button class="chip-btn" aria-pressed=${!kind ? 'true' : 'false'} onClick=${() => setKind(null)}>Tout</button>
      ${kinds.map((k) => html`<button key=${k} class="chip-btn" aria-pressed=${kind === k ? 'true' : 'false'}
        onClick=${() => setKind(kind === k ? null : k)}>${KIND_PLURAL[k]}</button>`)}
    </div>`}
    ${many && html`<button class="chip-btn disco-sort" onClick=${() => setNewestFirst(!newestFirst)}
      aria-label=${newestFirst ? 'Trié du plus récent au plus ancien ; trier du plus ancien au plus récent' : 'Trié du plus ancien au plus récent ; trier du plus récent au plus ancien'}>
      <${Icon} name="sort" />${newestFirst ? 'Récents' : 'Anciens'}</button>`}
  </div>`;
}

function Discography({ artistId, artistName }) {
  const { data, error, loading, reload } = useApi(`/api/artists/${artistId}/discography`, { watchLibrary: true });
  const [kind, setKind] = useState(null);
  const [newestFirst, setNewestFirst] = useState(true);
  if (loading && !data) return html`<${Section} title="Discographie"><${Loader} text="Lecture de la discographie…" /></${Section}>`;
  if (error && !data) return html`<${Section} title="Discographie"><${ErrorNotice} error=${error} retry=${reload} /></${Section}>`;
  if (!data || !data.items || !data.items.length) {
    return html`<${Section} title="Discographie"><p class="muted disco-note">La discographie de « ${artistName} » n’est pas disponible.</p></${Section}>`;
  }
  const kinds = KIND_ORDER.filter((k) => data.items.some((a) => kindOf(a) === k));
  const active = kinds.includes(kind) ? kind : null;
  const items = arrangeDisco(data.items, active, newestFirst);
  return html`<${Section} title="Discographie">
    <${DiscoTools} kinds=${kinds} kind=${active} setKind=${setKind} newestFirst=${newestFirst}
      setNewestFirst=${setNewestFirst} many=${data.items.length > 1} />
    <div class="disco">${items.map((a) => html`<${DiscoTile} key=${a.id} item=${a} artistId=${artistId} />`)}</div>
  </${Section}>`;
}

// Fusionner deux fiches d’un même artiste : choisir l’autre, lire ce qui va bouger, confirmer.

// Le cœur de l’artiste absorbé passe à l’artiste gardé, avec ses sorties du Radar : rien ne se perd,
// la feuille le dit seulement quand l’artiste gardé n’était pas aimé.
function likedRow(preview, target) {
  const f = preview.liked || {};
  return f.absorbed && !f.kept ? [['Cœur', `passe à « ${target.name} »`]] : [];
}

function MergeSheet({ artist }) {
  const { data } = useApi('/api/artists?limit=500', { watchLibrary: false });
  const [q, setQ] = useState('');
  const [target, setTarget] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const key = q.trim().toLowerCase();
  const others = ((data && data.items) || []).filter((a) => a.id !== artist.id && (!key || a.name.toLowerCase().includes(key)));
  const choose = async (a) => {
    setTarget(a); setPreview(null); setError(null);
    try { setPreview(await api.get(`/api/artists/${artist.id}/merge-preview` + qs({ into: a.id }))); }
    catch (err) { setError(err); }
  };
  const back = () => { setTarget(null); setPreview(null); setError(null); };
  const merge = async () => {
    setBusy(true);
    try {
      const res = await api.post(`/api/artists/${artist.id}/merge`, { into: target.id });
      bumpLibrary();
      closeSheet();
      toast(`« ${artist.name} » a rejoint « ${res.artist.name} »`);
      navigate('/artiste/' + res.artist.id, { replace: true });
    } catch (err) { setError(err); setBusy(false); }
  };
  if (!target) {
    return html`<h2>Fusionner « ${artist.name} » avec…</h2>
      <div class="body">
        <input class="input" type="search" placeholder="Chercher un artiste" value=${q} onInput=${(e) => setQ(e.target.value)}
          aria-label="Chercher un artiste" autocomplete="off" />
      </div>
      <div class="menu merge-list">
        ${others.slice(0, 60).map((a) => html`<button key=${a.id} onClick=${() => choose(a)}>
          <${Cover} src=${a.image || a.cover} title=${a.name} seed=${a.name} round />
          <span class="ellipsis">${a.name}</span><span class="count">${plural(a.track_count, 'titre', 'titres')}</span></button>`)}
        ${data && !others.length && html`<p class="hint merge-none">Aucun autre artiste ne correspond.</p>`}
      </div>`;
  }
  const moved = preview && [
    ['Titres', preview.tracks],
    ['Albums', preview.albums],
    ...likedRow(preview, target),
  ];
  return html`<h2>Fusionner avec « ${target.name} »</h2>
    <div class="body merge-preview">
      ${!preview && !error && html`<${Loader} />`}
      ${preview && html`<p>« ${artist.name} » disparaît. Ce qui lui appartient rejoint « ${target.name} » :</p>
        <dl class="kv">${moved.map(([k, v]) => html`<dt>${k}</dt><dd>${v}</dd>`)}</dl>
        ${preview.conflicts.length > 0 && html`<p class="small">Réunis avec l’album du même nom : ${preview.conflicts.join(', ')}.</p>`}`}
      <${FormError} error=${error} />
    </div>
    <div class="actions-row">
      <button class="btn btn-secondary" onClick=${back} disabled=${busy}>Choisir un autre</button>
      <button class="btn btn-danger" onClick=${merge} disabled=${!preview || busy}><${BusyLabel} busy=${busy} idle="Fusionner" active="Fusion…" /></button>
    </div>`;
}

function openMerge(artist) {
  openSheet('custom', { label: `Fusionner ${artist.name}`, render: () => html`<${MergeSheet} artist=${artist} />` });
}

// Les titres likés de l’artiste, dans l’en-tête (G8, recomposé en G8b) : un bloc carré. Sa première ligne
// dit tout d’un tenant, cœur, nombre, « titres likés » et la flèche qui mène à leur liste (la bibliothèque
// filtrée sur lui) ; dessous, les pochettes des derniers aimés, côte à côte. Aucun titre cité.
// Le bloc reste à zéro, cœur vide et « 0 titre liké », sans flèche ni lien : il n’y a rien à ouvrir. Sur Mac
// il occupe la droite de l’en-tête ; sur iPhone il passe sous les commandes, sans pochettes (views-extra.css).
// Une seule requête, la route de la bibliothèque : les pochettes sont celles des titres rendus, sans doublon,
// et seulement les vraies : une image qui ne charge pas disparaît, aucune pochette de remplacement n’entre.
const LIKED_COVERS = 4;

function likedCovers(items) {
  return [...new Set(items.map((t) => t.cover).filter(Boolean))].slice(0, LIKED_COVERS);
}

function LikedTitles({ artistId }) {
  const { data } = useApi('/api/tracks' + qs({ artist: artistId, sort: 'added', limit: 24 }));
  if (!data) return html`<div class="artist-likes is-loading" aria-hidden="true"></div>`;
  const n = data.total || 0;
  const covers = likedCovers(data.items || []);
  const inner = html`
    <span class="likes-head">
      <span class="likes-heart" aria-hidden="true"><${Icon} name=${n ? 'heart-fill' : 'heart'} /></span>
      <span class="likes-num">${new Intl.NumberFormat('fr-FR').format(n)}</span>
      <span class="likes-label">${n > 1 ? 'titres likés' : 'titre liké'}${n > 0 && html`<span class="likes-go" aria-hidden="true"><${Icon} name="arrow-right" /></span>`}</span>
    </span>
    <span class="likes-row">
      ${covers.length > 0 && html`<span class="likes-covers" aria-hidden="true">${covers.map((src) => html`<span class="cover" key=${src}><img src=${src} alt="" loading="lazy" decoding="async" onError=${(e) => { e.currentTarget.parentElement.hidden = true; }} /></span>`)}</span>`}
    </span>`;
  return n
    ? html`<a class="artist-likes" href=${link('/bibliotheque' + qs({ artiste: artistId }))} aria-label=${`${plural(n, 'titre liké', 'titres likés')}, ouvrir leur liste`}>${inner}</a>`
    : html`<div class="artist-likes is-zero">${inner}</div>`;
}

export function ArtistView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/artists/${params.id}`);
  const [showAll, setShowAll] = useState(false);
  const [likeBusy, setLikeBusy] = useState(false);
  // L’état affiché suit l’appui tout de suite ; le serveur le confirme, ou le rend s’il refuse.
  const [likedNow, setLikedNow] = useState(null);
  // Le bouton de lecture suit l'état du lecteur : le crochet est déclaré avant toute sortie rapide.
  const ctx = useStore(playerStore, (st) => ({ c: st.context, playing: st.playing }));
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { artist, top_tracks: top = [], albums = [], singles = [] } = data;
  const liked = likedNow === null || likedNow.id !== artist.id ? !!artist.liked : likedNow.liked;
  const context = { type: 'artist', id: artist.id, name: artist.name };
  const allTracks = [...top];
  // Quand c'est cet artiste qui joue, le bouton devient « Pause », comme sur un album.
  const isThis = !!(ctx.c && ctx.c.type === 'artist' && ctx.c.id === artist.id);
  const listen = () => { if (isThis) { player.toggle(); return; } player.playList(allTracks, 0, context); };
  // Aimer l’artiste le met dans la bibliothèque et sous le Radar ; le retirer l’ôte des deux.
  const toggleLike = async () => {
    const next = !liked;
    setLikeBusy(true);
    setLikedNow({ id: artist.id, liked: next });
    const res = await actions.likeArtist(artist.id, next);
    setLikedNow({ id: artist.id, liked: res ? !!res.liked : !next });
    setLikeBusy(false);
  };
  return html`
    <div class="artist-top"><div class="hero artist-hero">
      <${Cover} src=${artist.image || artist.cover} title=${artist.name} round eager />
      <div class="info">
        <h1>${artist.name}</h1>
        <div class="actions artist-actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire'} onClick=${listen} />
          <button class="icon-btn hide-mobile" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(allTracks, context)}><${Icon} name="shuffle" /></button>
          <button class=${'icon-btn heart artist-heart' + (liked ? ' liked' : '')} aria-pressed=${liked ? 'true' : 'false'} disabled=${likeBusy}
            aria-label=${liked ? `Retirer ${artist.name} de ta bibliothèque` : `Ajouter ${artist.name} à ta bibliothèque`}
            onClick=${toggleLike}><${Icon} name=${liked ? 'heart-fill' : 'heart'} /></button>
          <button aria-haspopup="menu" class="icon-btn hero-more" aria-label="Plus d’options" onClick=${() => openSheet('menu', { title: artist.name, items: [
            ...(onPhone() && allTracks.length ? [{ group: 'play', icon: 'shuffle', label: 'Lecture aléatoire', onClick: () => player.playShuffled(allTracks, context) }] : []),
            { group: 'edit', icon: 'link', label: 'Fusionner avec…', onClick: () => setTimeout(() => openMerge(artist), 0) },
          ] })}><${Icon} name="more" /></button>
        </div>
      </div>
      <${LikedTitles} artistId=${artist.id} />
    </div></div>
    ${top.length > 0 && html`<section class="section flush">
      <div class="section-head pad"><h2 class="sec-title">Populaires</h2></div>
      <${TrackList} tracks=${showAll ? top : top.slice(0, 5)} context=${context} />
      ${top.length > 5 && html`<div class="more-row tight"><button class="btn btn-sm btn-ghost" onClick=${() => setShowAll(!showAll)}>${showAll ? 'Moins' : 'Voir plus'}</button></div>`}
    </section>`}
    ${top.length === 0 && html`<${DeezerTop} artistId=${artist.id} artistName=${artist.name} />`}
    ${albums.length > 0 && html`<${Section} title="Albums">
      <div class="grid">${albums.map((a) => html`<${Tile} key=${a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title}
        subtitle=${(a.year ? a.year + ' · ' : '') + plural(a.track_count, 'titre', 'titres')} />`)}</div></${Section}>`}
    ${singles.length > 0 && html`<section class="section flush">
      <div class="section-head pad"><h2 class="sec-title">Titres seuls</h2></div>
      <${TrackList} tracks=${singles} context=${context} /></section>`}
    <${Discography} artistId=${artist.id} artistName=${artist.name} />
  `;
}
