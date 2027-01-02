// Actions partagées par les vues et les menus : likes, playlists, suppression, suivi.
import { api } from './api.js';
import { ui, toast, toastError, bumpLibrary, openSheet, closeSheet } from './store.js';
import * as player from './player.js';

// Minuteur de sommeil : ouvert depuis le lecteur.
export function sleepMenu() {
  openSheet('sleep', {});
}

export async function refreshPlaylists() {
  try {
    const { items } = await api.get('/api/playlists');
    ui.set({ playlists: items });
    return items;
  } catch { return ui.get().playlists; }
}

// Le like garde le morceau ; son retrait le sort aussitôt de la bibliothèque (avec annulation rapide).
export async function setLike(track, liked) {
  try {
    const res = await api.post(`/api/tracks/${track.id}/like`, { liked });
    player.patchTrack(track.id, { liked });
    bumpLibrary();
    if (liked) toast('Ajouté à ta bibliothèque');
    else toast('Retiré de ta bibliothèque', { action: { label: 'Annuler', run: () => setLike(track, true) } });
    return res;
  } catch (err) { toastError(err); return null; }
}

export async function deleteTrack(track, deleteFile) {
  try {
    const res = await api.del(`/api/tracks/${track.id}?delete_file=${deleteFile ? 1 : 0}`);
    player.dropTrack(track.id);
    bumpLibrary();
    refreshPlaylists();
    toast(res.file_deleted ? 'Morceau et fichier supprimés' : 'Morceau retiré de la bibliothèque');
    return res;
  } catch (err) { toastError(err); return null; }
}

export async function addToPlaylist(playlistId, tracks, name, { quiet = false } = {}) {
  const ids = [].concat(tracks).map((t) => (typeof t === 'object' ? t.id : t));
  try {
    const res = await api.post(`/api/playlists/${playlistId}/tracks`, { track_ids: ids });
    refreshPlaylists();
    if (!quiet) bumpLibrary();
    if (quiet) return res;
    if (res.added === 0) toast('Déjà dans la playlist');
    else toast(name ? `Ajouté à « ${name} »` : 'Ajouté à la playlist');
    return res;
  } catch (err) { toastError(err); return null; }
}

export async function createPlaylist(name, tracks = []) {
  const ids = [].concat(tracks).map((t) => (typeof t === 'object' ? t.id : t));
  try {
    const { playlist } = await api.post('/api/playlists', { name, track_ids: ids });
    await refreshPlaylists();
    bumpLibrary();
    toast(`Playlist « ${playlist.name} » créée`);
    return playlist;
  } catch (err) { toastError(err); return null; }
}

export async function renamePlaylist(id, name) {
  try {
    const { playlist } = await api.patch(`/api/playlists/${id}`, { name });
    await refreshPlaylists();
    bumpLibrary();
    return playlist;
  } catch (err) { toastError(err); return null; }
}

export async function deletePlaylist(id) {
  try {
    await api.del(`/api/playlists/${id}`);
    await refreshPlaylists();
    bumpLibrary();
    toast('Playlist supprimée');
    return true;
  } catch (err) { toastError(err); return false; }
}

export async function removeFromPlaylist(playlistId, track) {
  try {
    await api.del(`/api/playlists/${playlistId}/tracks/${track.id}`);
    refreshPlaylists();
    bumpLibrary();
    toast('Retiré de la playlist');
    return true;
  } catch (err) { toastError(err); return false; }
}

export async function reorderPlaylist(playlistId, trackIds) {
  try { await api.put(`/api/playlists/${playlistId}/order`, { track_ids: trackIds }); refreshPlaylists(); return true; }
  catch (err) { toastError(err); return false; }
}

// Aimer un artiste le met dans la bibliothèque et sous le Radar, ne plus l’aimer l’ôte des deux :
// un seul état, porté par le serveur. Comme le cœur d’un album, il se pose sans message.
export async function likeArtist(artistId, liked) {
  try { const res = await api.post(`/api/artists/${artistId}/like`, { liked }); bumpLibrary(); return res.artist; }
  catch (err) { toastError(err); return null; }
}

// Masquer un titre le retire des propositions (mix, découverte, lecture au hasard) et le fait
// sauter quand on lance l’album ; il reste dans la bibliothèque et se joue si on clique sa ligne.
export async function setMuted(track, muted) {
  try {
    const res = await api.post(`/api/tracks/${track.id}/mute`, { muted });
    player.patchTrack(track.id, { muted });
    bumpLibrary();
    toast(muted ? 'Titre masqué' : 'Titre remis dans les propositions');
    return res;
  } catch (err) { toastError(err); return null; }
}

export function trackMenu(track, extra = {}) { openSheet('track', { track, ...extra }); }

// Créer, d’un geste : le + de la barre du bas (iPhone) et de la barre latérale (Mac). L’import d’une
// playlist Spotify se propose ici, là où l’on crée une playlist, et nulle part ailleurs dans la coque.
export function openCreate() {
  openSheet('menu', { title: 'Créer', items: [
    { icon: 'list-plus', label: 'Nouvelle playlist', onClick: () => setTimeout(() => openSheet('new-playlist', {}), 0) },
    { icon: 'wave', label: 'Nouveau mix', onClick: () => setTimeout(() => openSheet('new-custom-mix', {}), 0) },
    '-',
    { icon: 'spotify', label: 'Importer de Spotify', href: '#/import-spotify' },
  ] });
}
export { closeSheet };
