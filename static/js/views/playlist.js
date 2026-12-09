// Page d’une playlist : lecture, renommer, supprimer, retirer, réordonner. La playlist Radar est gérée par Melos.
import { html, useState, useEffect, useRef } from '../h.js';
import { Icon } from '../icons.js';
import { openSheet, bumpLibrary, toast, toastError } from '../store.js';
import { api } from '../api.js';
import { useApi, Cover, Artwork, TrackList, Loader, ErrorNotice, PlayButton, Empty, Band, onPhone, KeptMark } from '../ui.js';
import { keepMenuItem, localPlaylist } from '../offline.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import * as actions from '../actions.js';
import { link, navigate } from '../router.js';
import { fmtTime, fmtTotal, plural } from '../fmt.js';
import { panelMenuItem } from '../panel.js';

function Reorder({ playlist, tracks, done }) {
  const [order, setOrder] = useState(tracks);
  const [saving, setSaving] = useState(false);
  const moveItem = (i, d) => {
    const j = i + d;
    if (j < 0 || j >= order.length) return;
    const next = order.slice();
    [next[i], next[j]] = [next[j], next[i]];
    setOrder(next);
  };
  const save = async () => {
    setSaving(true);
    const ok = await actions.reorderPlaylist(playlist.id, order.map((t) => t.id));
    setSaving(false);
    if (ok) done(true);
  };
  return html`<div class="tracks">${order.map((t, i) => html`<div class="trow" key=${t.id}>
      <${Cover} src=${t.cover} title=${t.album || t.title} seed=${t.album || t.artist} />
      <div class="txt"><div class="t">${t.title}</div><div class="s"><span class="ellipsis">${t.artist}</span></div></div>
      <div class="end">
        <button class="icon-btn" aria-label=${`Monter ${t.title}`} disabled=${i === 0} onClick=${() => moveItem(i, -1)}><${Icon} name="up" /></button>
        <button class="icon-btn" aria-label=${`Descendre ${t.title}`} disabled=${i === order.length - 1} onClick=${() => moveItem(i, 1)}><${Icon} name="down" /></button>
      </div>
    </div>`)}</div>
    <div class="stickybar end">
      <div class="btn-row"><button class="btn btn-sm btn-secondary" onClick=${() => done(false)}>Annuler</button>
      <button class="btn btn-sm btn-primary" disabled=${saving} onClick=${save}>Enregistrer</button></div></div>`;
}

export function PlaylistView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/playlists/${params.id}`, { offline: () => localPlaylist(params.id) });
  const [editing, setEditing] = useState(false);
  const imageInput = useRef(null);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  useEffect(() => setEditing(false), [params.id]);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { playlist } = data;
  const tracks = data.tracks.filter((t) => !t.away);
  const radar = playlist.kind === 'radar';
  const context = { type: radar ? 'radar' : 'playlist', id: playlist.id, name: playlist.name };
  const isThis = ctx.c && ctx.c.type === context.type && ctx.c.id === playlist.id;
  // Ajouter des titres est une action de l’en-tête, à côté de Lire : un seul chemin, toujours visible.
  const canAdd = playlist.editable && !radar;
  const empty = !data.tracks.length;
  const canImage = playlist.editable && !radar;
  // Une image choisie sur l’appareil remplace la mosaïque, sur la page comme sur la carte.
  const pickImage = async (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file) return;
    try {
      await api.upload(`/api/playlists/${playlist.id}/image`, file);
      bumpLibrary();
      toast('Image changée');
    } catch (err) { toastError(err); }
  };
  const clearImage = async () => {
    try {
      await api.del(`/api/playlists/${playlist.id}/image`);
      bumpLibrary();
      toast('Image retirée');
    } catch (err) { toastError(err); }
  };
  // Vide, rien ne s’écoute, ne se mélange ni ne s’exporte : le menu ne garde que ce qui sert.
  const menu = () => openSheet('menu', { title: playlist.name, items: [
    ...(empty ? [{ group: 'go', icon: 'search', label: 'Chercher des titres', onClick: () => navigate('/recherche') }] : [
      ...(onPhone() ? [{ group: 'play', icon: 'shuffle', label: 'Lecture aléatoire', onClick: () => player.playShuffled(tracks, context) }] : []),
      { group: 'play', icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(tracks) },
      keepMenuItem({ kind: 'playlist', id: playlist.id, name: playlist.name, cover: (playlist.covers || [])[0] || playlist.image || null, tracks, payload: data, offline: data.offline }),
      panelMenuItem('playlist', playlist.id),
      { group: 'export', icon: 'file', label: 'Exporter en M3U', href: `/api/playlists/${playlist.id}/export.m3u` },
      { group: 'export', icon: 'file', label: 'Exporter en CSV', href: `/api/playlists/${playlist.id}/export.csv` },
    ]),
    ...(playlist.editable ? [
      { group: 'edit', icon: 'edit', label: 'Renommer…', onClick: () => setTimeout(() => openSheet('rename-playlist', { id: playlist.id, name: playlist.name }), 0) },
      ...(tracks.length > 1 ? [{ group: 'edit', icon: 'sort', label: 'Réordonner', onClick: () => setEditing(true) }] : []),
      // Le sélecteur de fichier doit s’ouvrir dans le geste même : pas de setTimeout ici.
      ...(canImage ? [{ group: 'edit', icon: 'disc', label: 'Changer l’image…', onClick: () => imageInput.current && imageInput.current.click() }] : []),
      ...(canImage && playlist.image ? [{ group: 'edit', icon: 'refresh', label: 'Revenir à la mosaïque', onClick: clearImage }] : []),
      { group: 'danger', icon: 'trash', label: 'Supprimer la playlist…', danger: true, onClick: () => setTimeout(() => openSheet('confirm', {
        title: 'Supprimer la playlist ?', text: `« ${playlist.name} » disparaît. Les morceaux restent dans ta bibliothèque.`, confirmLabel: 'Supprimer',
        onConfirm: async () => { if (await actions.deletePlaylist(playlist.id)) navigate('/bibliotheque/playlists'); } }), 0) },
    ] : []),
  ].filter(Boolean) });
  // iPhone : ni étiquette « Playlist » ni bande sous le titre (la pochette porte déjà l’encre de la
  // playlist) ; ajouter, lire et ⋯ sur une rangée, l’aléatoire et le tri passent dans le ⋯. Vide,
  // l’en-tête ne garde que la pochette et le nom, et l’état vide offre une action, ajouter des titres,
  // avec le ⋯ à côté.
  return html`
    <div class=${'hero pl-hero' + (empty ? ' is-empty' : '')}>
      <${Artwork} image=${playlist.image} covers=${playlist.covers} name=${playlist.name} eager />
      <div class="info">
        ${!radar && html`<div class="kind">Playlist</div>`}
        <h1>${playlist.name}</h1>
        <${Band} seed=${playlist.name} />
        <div class="meta">${plural(playlist.track_count, 'titre', 'titres')}${playlist.duration ? ' · ' + fmtTotal(playlist.duration) : ''}<${KeptMark} kind="playlist" id=${playlist.id} /></div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire la playlist'}
            onClick=${() => (isThis ? player.toggle() : player.playList(tracks, 0, context))} />
          ${canAdd && html`<a class="icon-btn solid add-btn" href=${link('/bibliotheque?ajouter=' + playlist.id)} aria-label="Ajouter des titres" title="Ajouter des titres"><${Icon} name="plus" /></a>`}
          <button class="icon-btn hide-mobile" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(tracks, context)} disabled=${!tracks.length}><${Icon} name="shuffle" /></button>
          ${playlist.editable && html`<button class="icon-btn hide-mobile" aria-label="Réordonner" onClick=${() => setEditing(true)} disabled=${tracks.length < 2}><${Icon} name="sort" /></button>`}
          <button aria-haspopup="menu" class="icon-btn hero-more" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>
          ${canImage && html`<input type="file" ref=${imageInput} accept="image/jpeg,image/png,image/webp" hidden onChange=${pickImage} />`}
        </div>
      </div>
    </div>
    ${empty && html`<${Empty} title=${radar ? 'Rien de neuf pour l’instant' : 'Playlist vide'}
      text=${radar ? 'Suis des artistes depuis leur page : leurs nouvelles sorties arriveront ici.' : 'Pioche dans ta bibliothèque, ou cherche de nouveaux titres.'}>
      ${canAdd && html`<a class="btn btn-primary hide-desktop" href=${link('/bibliotheque?ajouter=' + playlist.id)}><${Icon} name="plus" />Ajouter des titres</a>`}
      ${canAdd && html`<button aria-haspopup="menu" class="icon-btn hide-desktop" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>`}
      <a class=${'btn btn-secondary' + (canAdd ? ' hide-mobile' : '')} href=${link('/recherche')}><${Icon} name="search" />Chercher</a></${Empty}>`}
    ${editing ? html`<${Reorder} playlist=${playlist} tracks=${tracks} done=${(changed) => { setEditing(false); if (changed) reload(); }} />`
      : html`<${TrackList} tracks=${data.tracks} context=${context} menu=${{ playlistId: playlist.id, playlistEditable: playlist.editable }} />`}
  `;
}
export { fmtTime };
