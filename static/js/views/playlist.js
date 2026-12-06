// Page d’une playlist : lecture, renommer, supprimer, retirer, réordonner. La playlist Radar est gérée par Melos.
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { openSheet } from '../store.js';
import { useApi, Cover, TrackList, Loader, ErrorNotice, PlayButton, Empty, Band } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import * as actions from '../actions.js';
import { link, navigate } from '../router.js';
import { fmtTime, fmtTotal, plural } from '../fmt.js';

function Mosaic({ covers, name }) {
  const c = (covers || []).filter(Boolean);
  if (c.length >= 4) {
    return html`<div class="cover" style=${{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 0 }}>${c.slice(0, 4).map((src) => html`<img src=${src} alt="" style=${{ width: '100%', height: '100%', objectFit: 'cover' }} />`)}</div>`;
  }
  return html`<${Cover} src=${c[0]} title=${name} seed=${name} eager />`;
}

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
      <div class="album hide-mobile"></div>
      <div class="end">
        <button class="icon-btn" aria-label=${`Monter ${t.title}`} disabled=${i === 0} onClick=${() => moveItem(i, -1)}><${Icon} name="up" /></button>
        <button class="icon-btn" aria-label=${`Descendre ${t.title}`} disabled=${i === order.length - 1} onClick=${() => moveItem(i, 1)}><${Icon} name="down" /></button>
      </div>
    </div>`)}</div>
    <div class="stickybar"><span>Utilise les flèches pour changer l’ordre.</span>
      <div style=${{ display: 'flex', gap: '8px' }}><button class="btn btn-sm btn-secondary" onClick=${() => done(false)}>Annuler</button>
      <button class="btn btn-sm btn-primary" disabled=${saving} onClick=${save}>Enregistrer</button></div></div>`;
}

export function PlaylistView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/playlists/${params.id}`);
  const [editing, setEditing] = useState(false);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  useEffect(() => setEditing(false), [params.id]);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { playlist, tracks } = data;
  const radar = playlist.kind === 'radar';
  const context = { type: radar ? 'radar' : 'playlist', id: playlist.id, name: playlist.name };
  const isThis = ctx.c && ctx.c.type === context.type && ctx.c.id === playlist.id;
  const menu = () => openSheet('menu', { title: playlist.name, items: [
    { icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(tracks) },
    { icon: 'file', label: 'Exporter en M3U', href: `/api/playlists/${playlist.id}/export.m3u` },
    { icon: 'file', label: 'Exporter en CSV', href: `/api/playlists/${playlist.id}/export.csv` },
    ...(playlist.editable ? [
      { icon: 'edit', label: 'Renommer…', onClick: () => setTimeout(() => openSheet('rename-playlist', { id: playlist.id, name: playlist.name }), 0) },
      { icon: 'sort', label: 'Réordonner', onClick: () => setEditing(true) },
      '-',
      { icon: 'trash', label: 'Supprimer la playlist…', danger: true, onClick: () => setTimeout(() => openSheet('confirm', {
        title: 'Supprimer la playlist ?', text: `« ${playlist.name} » disparaît. Les morceaux restent dans ta bibliothèque.`, confirmLabel: 'Supprimer',
        onConfirm: async () => { if (await actions.deletePlaylist(playlist.id)) navigate('/bibliotheque/playlists'); } }), 0) },
    ] : []),
  ] });
  return html`
    <div class="hero">
      <${Mosaic} covers=${playlist.covers} name=${playlist.name} />
      <div class="info">
        <div class="kind">${radar ? 'Playlist gérée par Melos' : 'Playlist'}</div>
        <h1>${playlist.name}</h1>
        <${Band} seed=${playlist.name} />
        <div class="meta">${plural(playlist.track_count, 'titre', 'titres')}${playlist.duration ? ' · ' + fmtTotal(playlist.duration) : ''}${radar ? ' · ' + (playlist.description || '') : ''}</div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire la playlist'}
            onClick=${() => (isThis ? player.toggle() : player.playList(tracks, 0, context))} />
          <button class="icon-btn" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(tracks, context)} disabled=${!tracks.length}><${Icon} name="shuffle" /></button>
          ${playlist.editable && html`<button class="icon-btn" aria-label="Réordonner" onClick=${() => setEditing(true)} disabled=${tracks.length < 2}><${Icon} name="sort" /></button>`}
          <button class="icon-btn" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>
        </div>
        ${playlist.editable && !radar && tracks.length > 0 && html`<a class="btn btn-sm btn-secondary add-tracks" href=${link('/bibliotheque?ajouter=' + playlist.id)}>
          <${Icon} name="plus" />Ajouter des titres</a>`}
      </div>
    </div>
    ${!tracks.length && html`<${Empty} title=${radar ? 'Rien de neuf pour l’instant' : 'Playlist vide'}
      text=${radar ? 'Suis des artistes depuis leur page : leurs nouvelles sorties arriveront ici.' : 'Pioche dans ta bibliothèque, ou cherche de nouveaux titres.'}>
      ${!radar && html`<a class="btn btn-primary" href=${link('/bibliotheque?ajouter=' + playlist.id)}><${Icon} name="plus" />Ajouter des titres</a>`}
      <a class="btn btn-secondary" href=${link('/recherche')}><${Icon} name="search" />Chercher</a></${Empty}>`}
    ${editing ? html`<${Reorder} playlist=${playlist} tracks=${tracks} done=${(changed) => { setEditing(false); if (changed) reload(); }} />`
      : html`<${TrackList} tracks=${tracks} context=${context} menu=${{ playlistId: playlist.id, playlistEditable: playlist.editable }} />`}
  `;
}
export { fmtTime };
