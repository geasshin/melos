// Page d’une playlist : lecture, renommer, supprimer, retirer, réordonner. La playlist Radar est gérée par Melos.
import { html, useState, useEffect, useRef } from '../h.js';
import { Icon } from '../icons.js';
import { openSheet, bumpLibrary, toast, toastError } from '../store.js';
import { api } from '../api.js';
import { useApi, Cover, Artwork, TrackList, TrackRow, Loader, ErrorNotice, PlayButton, Empty, onPhone, KeptMark } from '../ui.js';
import { keepMenuItem, localPlaylist } from '../offline.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import * as actions from '../actions.js';
import { link, navigate } from '../router.js';
import { fmtTime, fmtTotal, plural } from '../fmt.js';
import { panelMenuItem, clamp, scroller, useWide } from '../panel.js';
import { canNativeImport, openImport } from './library.js';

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

// H4 : la poignée réordonne la playlist comme celle de la file (D1), sans mode ni bouton Enregistrer.
// On tient la ligne, les autres s’écartent, le lâcher décide la place et l’ordre part au serveur
// (PUT /api/playlists/<id>/order) ; au clavier, les flèches haut et bas déplacent d’un cran et le
// focus revient à la poignée de la ligne déplacée. Seule une playlist modifiable porte les poignées.
function ReorderableTracks({ playlist, tracks, context, menu, onOrdered }) {
  const [drag, setDrag] = useState(null);
  const [busy, setBusy] = useState(false);
  const move = useRef(null);
  const last = tracks.length - 1;
  const target = drag ? clamp(drag.from + Math.round(drag.dy / drag.h), 0, last) : -1;
  const send = async (ids, focusId) => {
    if (busy) return;
    setBusy(true);
    const ok = await actions.reorderPlaylist(playlist.id, ids);
    setBusy(false);
    if (ok) onOrdered(focusId);
  };
  const order = (from, to) => {
    const ids = tracks.map((t) => t.id);
    const [id] = ids.splice(from, 1);
    ids.splice(to, 0, id);
    // La ligne déplacée est celle du départ : c’est sa poignée qui reprend le focus après le
    // rechargement, pas celle de la ligne qui occupait la place d’arrivée.
    send(ids, id);
  };
  const start = (e, i) => {
    if (e.button > 0 || busy) return;
    e.preventDefault();
    const row = e.currentTarget.closest('.trow');
    // La ligne est aussi une source de glisser HTML (vers la barre latérale) : pendant qu’on tient la
    // poignée, elle ne doit pas démarrer, sinon le geste de réordonnancement est volé.
    if (row && row.getAttribute('draggable') === 'true') row.setAttribute('draggable', 'false');
    const box = scroller(row);
    const s = { from: i, y0: e.clientY, top0: box.scrollTop, h: row.getBoundingClientRect().height, box, dy: 0, row };
    move.current = s;
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* pointeur déjà relâché */ }
    setDrag({ from: i, dy: 0, h: s.h });
  };
  const moving = (e) => {
    const s = move.current;
    if (!s) return;
    // Près d’un bord de la zone qui défile, elle défile : une longue playlist se traverse d’un geste.
    const r = s.box === document.scrollingElement ? { top: 0, bottom: innerHeight } : s.box.getBoundingClientRect();
    if (e.clientY < r.top + 56) s.box.scrollTop -= 12;
    else if (e.clientY > r.bottom - 56) s.box.scrollTop += 12;
    s.dy = e.clientY - s.y0 + (s.box.scrollTop - s.top0);
    setDrag({ from: s.from, dy: s.dy, h: s.h });
  };
  const end = (commit) => {
    const s = move.current;
    move.current = null;
    setDrag(null);
    if (!s) return;
    if (s.row && s.row.getAttribute('draggable') === 'false') s.row.setAttribute('draggable', 'true');
    if (!commit) return;
    const to = clamp(s.from + Math.round(s.dy / s.h), 0, last);
    if (to !== s.from) order(s.from, to);
  };
  const key = (e, i) => {
    const to = e.key === 'ArrowUp' ? i - 1 : e.key === 'ArrowDown' ? i + 1 : null;
    if (to === null) return;
    e.preventDefault();
    if (to < 0 || to > last) return;
    order(i, to);
  };
  const shift = (i) => {
    if (!drag) return null;
    if (i === drag.from) return `transform: translateY(${drag.dy}px)`;
    if (drag.from < target && i > drag.from && i <= target) return `transform: translateY(${-drag.h}px)`;
    if (drag.from > target && i >= target && i < drag.from) return `transform: translateY(${drag.h}px)`;
    return null;
  };
  return html`<div class=${'tracks queue-list pl-tracks' + (drag ? ' dragging' : '')}>${tracks.map((t, i) => html`<${TrackRow} key=${t.id} track=${t} list=${tracks} index=${i}
      context=${context} menu=${menu} rowStyle=${shift(i)} rowClass=${drag && drag.from === i ? 'lifted' : ''}
      handle=${html`<button class="icon-btn grip" data-grip=${t.id} aria-label=${`Déplacer ${t.title}, flèches haut et bas`}
        onClick=${(e) => e.stopPropagation()} onDragStart=${(e) => e.preventDefault()}
        onPointerDown=${(e) => start(e, i)} onPointerMove=${moving}
        onPointerUp=${() => end(true)} onPointerCancel=${() => end(false)}
        onLostPointerCapture=${() => { if (move.current) end(true); }}
        onKeyDown=${(e) => { e.stopPropagation(); key(e, i); }}><${Icon} name="grip" /></button>`} />`)}</div>`;
}

export function PlaylistView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/playlists/${params.id}`, { offline: () => localPlaylist(params.id) });
  const [editing, setEditing] = useState(false);
  const wide = useWide();
  const focusGrip = useRef(null);
  const imageInput = useRef(null);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  useEffect(() => setEditing(false), [params.id]);
  // Après un réordonnancement, le focus revient à la poignée de la ligne déplacée : au clavier, on
  // continue d’un cran sans chercher la ligne des yeux.
  useEffect(() => {
    const id = focusGrip.current;
    if (!id) return;
    const grip = document.querySelector(`.pl-tracks .grip[data-grip="${id}"]`);
    if (grip) { focusGrip.current = null; grip.focus(); }
  }, [data]);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { playlist } = data;
  const tracks = data.tracks.filter((t) => !t.away);
  const radar = playlist.kind === 'radar';
  // « Importés » : la liste système des fichiers venus d’un import, en lecture seule. Son contenu
  // vient du serveur ; rien ne s’y ajoute ni ne s’en retire à la main.
  const imports = playlist.kind === 'imports';
  const context = { type: radar ? 'radar' : 'playlist', id: playlist.id, name: playlist.name };
  const isThis = ctx.c && ctx.c.type === context.type && ctx.c.id === playlist.id;
  // Ajouter des titres est une action de l’en-tête, à côté de Lire : un seul chemin, toujours visible.
  const canAdd = playlist.editable && !radar;
  const empty = !data.tracks.length;
  const canImage = playlist.editable && !radar;
  // Les poignées n’existent que sur une playlist modifiable, avec au moins deux lignes, sur Mac (le
  // glisser HTML ne touche pas au défilement du téléphone, où le mode à boutons reste le repli).
  // Une ligne absente de l’appareil laisse la liste incomplète : l’ordre envoyé serait refusé, donc
  // on garde la liste simple.
  const reorderable = playlist.editable && !radar && wide && tracks.length > 1 && data.tracks.length === tracks.length;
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
    ...(empty ? [imports && canNativeImport()
      ? { group: 'go', icon: 'folder', label: 'Importer de la musique', onClick: openImport }
      : { group: 'go', icon: 'search', label: 'Chercher des titres', onClick: () => navigate('/recherche') }] : [
      ...(onPhone() ? [{ group: 'play', icon: 'shuffle', label: 'Lecture aléatoire', onClick: () => player.playShuffled(tracks, context) }] : []),
      { group: 'play', icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(tracks) },
      keepMenuItem({ kind: 'playlist', id: playlist.id, name: playlist.name, cover: (playlist.covers || [])[0] || playlist.image || null, tracks, payload: data, offline: data.offline }),
      panelMenuItem('playlist', playlist.id),
      { group: 'export', icon: 'file', label: 'Exporter en M3U', href: `/api/playlists/${playlist.id}/export.m3u` },
      { group: 'export', icon: 'file', label: 'Exporter en CSV', href: `/api/playlists/${playlist.id}/export.csv` },
    ]),
    ...(playlist.editable ? [
      { group: 'edit', icon: 'edit', label: 'Renommer…', onClick: () => setTimeout(() => openSheet('rename-playlist', { id: playlist.id, name: playlist.name }), 0) },
      // Sur Mac, la poignée de chaque ligne réordonne directement (H4) : le mode à boutons n’y sert
      // plus. Sur iPhone, il reste le repli au doigt, dans le menu.
      ...(tracks.length > 1 && !wide ? [{ group: 'edit', icon: 'sort', label: 'Réordonner', onClick: () => setEditing(true) }] : []),
      // Le sélecteur de fichier doit s’ouvrir dans le geste même : pas de setTimeout ici.
      ...(canImage ? [{ group: 'edit', icon: 'disc', label: 'Changer l’image…', onClick: () => imageInput.current && imageInput.current.click() }] : []),
      ...(canImage && playlist.image ? [{ group: 'edit', icon: 'refresh', label: 'Revenir à la mosaïque', onClick: clearImage }] : []),
      { group: 'danger', icon: 'trash', label: 'Supprimer la playlist…', danger: true, onClick: () => setTimeout(() => openSheet('confirm', {
        title: 'Supprimer la playlist ?', text: `« ${playlist.name} » disparaît. Les morceaux restent dans ta bibliothèque.`, confirmLabel: 'Supprimer',
        onConfirm: async () => { if (await actions.deletePlaylist(playlist.id)) navigate('/bibliotheque/playlists'); } }), 0) },
    ] : []),
  ].filter(Boolean) });
  // iPhone : pas d’étiquette « Playlist » ; ajouter, lire et ⋯ sur une rangée, l’aléatoire et le tri passent dans le ⋯. Vide,
  // l’en-tête ne garde que la pochette et le nom, et l’état vide offre une action, ajouter des titres,
  // avec le ⋯ à côté.
  return html`
    <div class=${'hero pl-hero' + (empty ? ' is-empty' : '')}>
      <${Artwork} image=${playlist.image} covers=${playlist.covers} name=${playlist.name} eager />
      <div class="info">
        <h1>${playlist.name}</h1>
        <div class="meta">${plural(playlist.track_count, 'titre', 'titres')}${playlist.duration ? ' · ' + fmtTotal(playlist.duration) : ''}<${KeptMark} kind="playlist" id=${playlist.id} /></div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire la playlist'}
            onClick=${() => (isThis ? player.toggle() : player.playList(tracks, 0, context))} />
          ${canAdd && html`<a class="icon-btn solid add-btn" href=${link('/bibliotheque?ajouter=' + playlist.id)} aria-label="Ajouter des titres" title="Ajouter des titres"><${Icon} name="plus" /></a>`}
          <button class="icon-btn hide-mobile" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(tracks, context)} disabled=${!tracks.length}><${Icon} name="shuffle" /></button>
          <button aria-haspopup="menu" class="icon-btn hero-more" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>
          ${canImage && html`<input type="file" ref=${imageInput} accept="image/jpeg,image/png,image/webp" hidden onChange=${pickImage} />`}
        </div>
      </div>
    </div>
    ${empty && html`<${Empty} title=${radar ? 'Rien de neuf pour l’instant' : imports ? 'Aucun titre importé' : 'Playlist vide'}
      text=${radar ? 'Aime un artiste depuis sa page.' : imports ? null : 'Pioche dans ta bibliothèque, ou cherche de nouveaux titres.'}>
      ${imports && canNativeImport() && html`<button class="btn btn-primary" onClick=${openImport}><${Icon} name="folder" />Importer de la musique</button>`}
      ${canAdd && html`<a class="btn btn-primary hide-desktop" href=${link('/bibliotheque?ajouter=' + playlist.id)}><${Icon} name="plus" />Ajouter des titres</a>`}
      ${canAdd && html`<button aria-haspopup="menu" class="icon-btn hide-desktop" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>`}
      ${!imports && html`<a class=${'btn btn-secondary' + (canAdd ? ' hide-mobile' : '')} href=${link('/recherche')}><${Icon} name="search" />Chercher</a>`}</${Empty}>`}
    ${editing ? html`<${Reorder} playlist=${playlist} tracks=${tracks} done=${(changed) => { setEditing(false); if (changed) reload(); }} />`
      : reorderable
        ? html`<${ReorderableTracks} playlist=${playlist} tracks=${tracks} context=${context}
            menu=${{ playlistId: playlist.id, playlistEditable: playlist.editable }}
            onOrdered=${(focusId) => { if (focusId) focusGrip.current = Number(focusId); reload(); }} />`
        : html`<${TrackList} tracks=${data.tracks} context=${context} menu=${{ playlistId: playlist.id, playlistEditable: playlist.editable }} />`}
  `;
}
export { fmtTime };
