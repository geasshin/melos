// Le lecteur : un seul élément <audio> (index.html), jamais recréé par une vue.
// iOS : l’élément audio HTML + l’API Media Session jouent écran verrouillé (mesuré le 4 décembre 2026) ;
// l’API Web Audio ne le fait pas, elle n’est donc jamais utilisée ici.
import { createStore, toast, toastError, ui, setMixArtStyle } from './store.js';
import { api, connection, getServerMode } from './api.js';
import { absoluteUrl } from './fmt.js';
import { initOffline, isKept, localBlobUrl, offlineStore } from './offline.js';
import { recordPlay } from './plays.js';
import { passable, pickQueue, withoutMuted } from './muted.js';

const audio = document.getElementById('audio');

export const playerStore = createStore({
  queue: [], original: null, index: -1, context: null,
  // À la fin d’une playlist, d’un album ou d’un artiste, on reprend au début : c’est la règle
  // voulue par défaut, le bouton répétition sert à l’éteindre.
  shuffle: false, repeat: 'all',
  playing: false, buffering: false, position: 0, duration: 0, buffered: 0,
  volume: 1, canSetVolume: true,
  pending: null, ready: false,
  sleep: { mode: 'off', endsAt: 0 },
  // La lecture devait repartir seule (le Mac est revenu) et le navigateur a demandé un geste :
  // l’écran le dit d’une ligne, « Lecture interrompue · Reprendre », jusqu’à ce que le son revienne.
  halted: false,
});
const st = () => playerStore.get();
// Ce dans quoi on écoute, pour le journal : seuls un album, une playlist et un mix personnel en font
// une carte de « Reprendre » (melos/recent.py). Le reste part sans contexte.
const KEPT_CONTEXTS = new Set(['album', 'playlist', 'custom-mix']);
function playContext() {
  const c = st().context;
  return c && KEPT_CONTEXTS.has(c.type) && c.id ? { type: c.type, id: c.id } : null;
}
const set = (patch) => playerStore.set(patch);
export const current = () => { const s = st(); return s.queue[s.index] || null; };

// ------------------------------------------------------------------ amorçage iOS
// Un son muet joué pendant le geste autorise le play() programmatique d’après (fin d’un téléchargement).
const SILENT = (() => {
  const n = 1600; const buf = new ArrayBuffer(44 + n * 2); const v = new DataView(buf);
  const w = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  w(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); w(8, 'WAVE'); w(12, 'fmt '); v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 16000, true); v.setUint32(28, 32000, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, n * 2, true);
  return URL.createObjectURL(new Blob([buf], { type: 'audio/wav' }));
})();
let primed = false;
export function prime() {
  if (!audio.paused) return;
  primed = true;
  audio.src = SILENT;
  audio.play().catch(() => {});
}

// ------------------------------------------------------------------ volume (iOS l’ignore)
(function detectVolume() {
  const before = audio.volume;
  try { audio.volume = 0.5; } catch { /* noop */ }
  const can = Math.abs(audio.volume - 0.5) < 0.01;
  audio.volume = before;
  set({ canSetVolume: can });
})();

// ------------------------------------------------------------------ niveau nivelé (A10)
// Le serveur mesure chaque titre (LUFS) et rend un gain ≤ 1.0 : Melos baisse les plus forts,
// n’amplifie jamais. Le volume de l’utilisateur reste le sien : audio.volume = volume × gain.
// Safari sur iPhone ignore audio.volume (l’écriture passe sans effet et sans erreur) : le
// nivèlement n’y fait rien, la lecture reste entière, et ce code ne casse pas.
let userVolume = 1;
let normalize = true;   // le réglage serveur `normalize_volume`, vrai par défaut
// Le réglage vient d’être changé sur cet appareil : on l’applique sans attendre la relecture.
export function setNormalize(on) { normalize = !!on; applyVolume(); }
function applyVolume() {
  const t = current();
  const g = normalize && t && Number.isFinite(t.gain) ? t.gain : 1;
  try { audio.volume = Math.max(0, Math.min(1, userVolume * g)); } catch { /* iOS : sans effet */ }
}
let settingsReady = false;
async function readSettings() {
  // Aucun magasin ne porte les réglages côté client : le lecteur lit le sien, une fois après
  // authentification puis à chaque retour au premier plan (le réglage peut changer sur le Mac).
  if (!settingsReady) return;
  try {
    const s = await api.get('/api/settings');
    normalize = !s || s.normalize_volume !== false;
    if (s && s.mix_art_style) setMixArtStyle(s.mix_art_style);
  } catch { /* serveur muet : on garde la dernière valeur connue */ }
  applyVolume();
}
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') readSettings();
});

// ------------------------------------------------------------------ chargement
let counted = false;
// Le Mac se tait à la fin d’un morceau et rien d’autre n’est jouable : la lecture attend son retour
// sur le titre qui venait ensuite (`held`), qui part alors sans geste (resumeHeld, appelé par app.js).
// Tout ce qui charge un autre titre, ou un son qui repart, efface cette attente.
let held = null;   // { index, id, after } : le titre qui partira, et celui qui vient de finir
let errorsInRow = 0;
let pendingSeek = null;
// La copie locale en URL blob: : le secours quand le service worker ne sert pas la réserve.
let blobUrl = null;
let blobFor = null;
function dropBlob() { if (blobUrl) URL.revokeObjectURL(blobUrl); blobUrl = null; blobFor = null; }

function load(index, { autoplay = true, position = 0, unattended = false } = {}) {
  const s = st();
  const track = s.queue[index];
  if (!track) return;
  held = null;
  primed = false;
  counted = false;
  handingOver = false;
  dropBlob();
  set({ index, position, duration: track.duration || 0, buffered: 0, buffering: autoplay });
  pendingSeek = position > 0 ? position : null;
  // Une seule adresse par titre : le service worker la sert depuis l’appareil quand il l’a.
  audio.src = track.stream;
  audio.load();
  applyVolume();
  updateMediaSession(track);
  if (autoplay) {
    const p = audio.play();
    if (p) p.catch((err) => {
      set({ playing: false, buffering: false });
      if (err && err.name === 'NotAllowedError') {
        if (unattended) set({ halted: true });
        else toast('Appuie sur lecture pour démarrer.');
      }
    });
  }
  persistSoon(true);
}

function shuffled(list) {
  const a = list.slice();
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}

// `chosen` : la ligne `start` a été cliquée. Sans lui, les titres masqués sont sautés (muted.js).
export function playList(tracks, start = 0, context = null, { chosen = false } = {}) {
  ({ tracks, start } = pickQueue(tracks, start, chosen));
  if (!tracks.length) return;
  clearPending();
  if (st().shuffle) {
    const first = tracks[start];
    const rest = shuffled(tracks.filter((_, i) => i !== start));
    set({ queue: [first, ...rest], original: tracks.slice(), context });
    load(0);
  } else {
    set({ queue: tracks.slice(), original: null, context });
    load(start);
  }
}

export function playTrack(track, context = null) { playList([track], 0, context, { chosen: true }); }

export function playShuffled(tracks, context = null) {
  tracks = withoutMuted(tracks);
  if (!tracks.length) return;
  set({ shuffle: true });
  playList(tracks, Math.floor(Math.random() * tracks.length), context);
}

export function toggle() {
  const t = current();
  if (!t) return;
  if (primed || !audio.src || audio.src === SILENT) { load(st().index, { position: st().position }); return; }
  if (audio.paused) audio.play().catch(() => set({ playing: false }));
  else audio.pause();
}
export function play() { if (audio.paused) toggle(); }
export function pause() { if (!audio.paused) audio.pause(); }

// Sans le Mac, seuls les titres gardés sur l’appareil se jouent : on passe les autres sans bruit.
const playable = (t) => !!t && (connection.reachable || isKept(t.id));
function step(from, dir, wrap) {
  const q = st().queue;
  for (let k = 1; k <= q.length; k++) {
    let i = from + dir * k;
    if (i < 0 || i >= q.length) {
      if (!wrap) return -1;
      i = (i + q.length) % q.length;
    }
    if (playable(q[i]) && passable(q[i], i === from)) return i;
  }
  return -1;
}

export function next(auto = false) {
  const s = st();
  if (!s.queue.length) return;
  if (auto && s.repeat === 'one') { audio.currentTime = 0; audio.play().catch(() => {}); return; }
  if (!connection.reachable) {
    const i = step(s.index, 1, s.repeat === 'all' || !auto);
    if (i >= 0) { load(i); return; }
    set({ playing: false }); audio.pause(); persistSoon(true);
    const then = s.index + 1 < s.queue.length ? s.index + 1 : (s.repeat === 'all' ? 0 : -1);
    if (auto && then >= 0) held = { index: then, id: s.queue[then].id, after: s.queue[s.index].id };
    return;
  }
  if (s.index + 1 < s.queue.length) load(s.index + 1);
  else if (s.repeat === 'all') load(0);
  else if (auto) { set({ playing: false }); audio.pause(); audio.currentTime = 0; set({ position: 0 }); persistSoon(true); }
  else load(0, { autoplay: false });
}

// Le Mac est revenu : le titre qui attendait part, sans geste, si la file n’a pas bougé entre-temps.
export function resumeHeld() {
  const h = held;
  held = null;
  if (!h) return false;
  const s = st();
  const cur = s.queue[s.index];
  const target = s.queue[h.index];
  if (!cur || cur.id !== h.after || !target || target.id !== h.id || !audio.paused) return false;
  load(h.index, { unattended: true });
  return true;
}
export const isHeld = () => !!held;
// La reprise d’un morceau arrêté par la coupure (app.js) a été refusée faute de geste.
export function markHalted() { set({ halted: true }); }

export function prev() {
  const s = st();
  if (!s.queue.length) return;
  if (audio.currentTime > 3 || s.index === 0) { seek(0); return; }
  if (!connection.reachable) {
    const i = step(s.index, -1, false);
    if (i >= 0) load(i); else seek(0);
    return;
  }
  load(s.index - 1);
}

export function seek(sec) {
  if (!Number.isFinite(sec)) return;
  const d = audio.duration || st().duration || 0;
  sec = Math.max(0, d ? Math.min(sec, d - 0.25) : sec);
  try { audio.currentTime = sec; } catch { pendingSeek = sec; }
  set({ position: sec });
}

export function setVolume(v) {
  v = Math.max(0, Math.min(1, v));
  userVolume = v;
  applyVolume();
  set({ volume: v });
  persistSoon();
}

export function toggleShuffle() {
  const s = st();
  const cur = current();
  if (!s.shuffle) {
    if (!cur) { set({ shuffle: true }); return; }
    const rest = shuffled(s.queue.filter((_, i) => i !== s.index));
    set({ shuffle: true, original: s.queue.slice(), queue: [cur, ...rest], index: 0 });
  } else {
    const original = s.original || s.queue;
    const idx = cur ? Math.max(0, original.findIndex((t) => t.id === cur.id)) : 0;
    set({ shuffle: false, queue: original.slice(), original: null, index: idx });
  }
  persistSoon(true);
}

export function cycleRepeat() {
  const order = ['off', 'all', 'one'];
  set({ repeat: order[(order.indexOf(st().repeat) + 1) % order.length] });
  persistSoon(true);
}

export function addNext(tracks) {
  tracks = withoutMuted([].concat(tracks));
  if (!tracks.length) return;
  const s = st();
  if (!s.queue.length) { playList(tracks, 0, null); return; }
  const queue = s.queue.slice();
  queue.splice(s.index + 1, 0, ...tracks);
  let original = s.original;
  if (original) {
    const cur = current();
    const at = cur ? original.findIndex((t) => t.id === cur.id) : -1;
    original = original.slice();
    original.splice(at + 1, 0, ...tracks);
  }
  set({ queue, original });
  persistSoon(true);
  toast(tracks.length > 1 ? `${tracks.length} titres joués ensuite` : `« ${tracks[0].title} » jouera ensuite`);
}

export function addToQueue(tracks) {
  tracks = withoutMuted([].concat(tracks));
  if (!tracks.length) return;
  const s = st();
  if (!s.queue.length) { playList(tracks, 0, null); return; }
  set({ queue: [...s.queue, ...tracks], original: s.original ? [...s.original, ...tracks] : null });
  persistSoon(true);
  toast(tracks.length > 1 ? `${tracks.length} titres ajoutés à la file` : `« ${tracks[0].title} » ajouté à la file`);
}

export function removeAt(i) {
  const s = st();
  if (i === s.index || i < 0 || i >= s.queue.length) return;
  const removed = s.queue[i];
  const queue = s.queue.filter((_, k) => k !== i);
  const original = s.original ? s.original.filter((t) => t.id !== removed.id) : null;
  set({ queue, original, index: i < s.index ? s.index - 1 : s.index });
  persistSoon(true);
}

export function move(from, to) {
  const s = st();
  if (from === to || from < 0 || to < 0 || from >= s.queue.length || to >= s.queue.length) return;
  const queue = s.queue.slice();
  const [t] = queue.splice(from, 1);
  queue.splice(to, 0, t);
  let index = s.index;
  if (from === s.index) index = to;
  else if (from < s.index && to >= s.index) index -= 1;
  else if (from > s.index && to <= s.index) index += 1;
  set({ queue, index });
  persistSoon(true);
}

export function jump(i) { if (i >= 0 && i < st().queue.length) load(i); }

// Minuteur de sommeil : la lecture s'arrête à l'heure dite, ou à la fin du morceau.
export function setSleep(minutes) {
  // `minutes` garde le choix fait, pour que la feuille du minuteur montre lequel est en cours.
  set({ sleep: { mode: 'timer', minutes, endsAt: Date.now() + Math.max(1, minutes) * 60000 } });
  toast(`Arrêt dans ${minutes} min`);
}
export function setSleepTrack() {
  set({ sleep: { mode: 'track', endsAt: 0 } });
  toast('Arrêt à la fin de ce morceau');
}
export function cancelSleep() {
  set({ sleep: { mode: 'off', endsAt: 0 } });
}
function sleepExpired() {
  const sl = st().sleep;
  return sl.mode === 'timer' && sl.endsAt > 0 && Date.now() >= sl.endsAt;
}

// Met à jour un morceau partout dans la file : like, retrait, métadonnées corrigées. Sans ça, la
// barre de lecture gardait l'ancien titre jusqu'au morceau suivant.
export function patchTrack(id, patch) {
  const s = st();
  const fix = (list) => list && list.map((t) => (t.id === id ? { ...t, ...patch } : t));
  set({ queue: fix(s.queue), original: fix(s.original) });
}
// Un titre qui vient d'être retiré de la bibliothèque sort de la file, mais s'il est en cours de
// lecture il finit son morceau : la file ne doit pas le rejouer ensuite. Le prochain titre prend sa
// place sans que l'index se décale.
export function forgetFromQueue(id) {
  const s = st();
  const cur = current();
  const strip = (list) => list && list.filter((t) => t.id !== id);
  if (cur && cur.id === id) { set({ original: strip(s.original) }); return; }
  const idx = s.queue.findIndex((t) => t.id === id);
  if (idx < 0) { set({ original: strip(s.original) }); return; }
  const queue = s.queue.filter((t) => t.id !== id);
  set({ queue, original: strip(s.original), index: idx < s.index ? s.index - 1 : s.index });
}
export function dropTrack(id) {
  const s = st();
  const cur = current();
  if (cur && cur.id === id) {
    audio.pause();
    const queue = s.queue.filter((t) => t.id !== id);
    set({ queue, original: s.original && s.original.filter((t) => t.id !== id), index: Math.min(s.index, queue.length - 1), playing: false });
    if (queue.length) load(Math.min(s.index, queue.length - 1), { autoplay: false });
    else { audio.removeAttribute('src'); audio.load(); set({ index: -1, position: 0, duration: 0 }); }
  } else {
    const idx = s.queue.findIndex((t) => t.id === id);
    if (idx >= 0) removeAt(idx);
  }
  persistSoon(true);
}

// ------------------------------------------------------------------ téléchargement puis lecture
let pendingToken = 0;
function clearPending() { pendingToken++; if (st().pending) set({ pending: null }); }

// `context` : d’où vient le titre (« Depuis … » dans le lecteur). Sans lui, la recherche, qui fut le
// premier appelant ; une page qui sait d’où elle joue le passe.
export async function downloadAndPlay(candidate, { onUpdate, context = null } = {}) {
  prime();
  const token = ++pendingToken;
  // Un titre venu de Deezer n'a pas d'identifiant vidéo : le serveur le retrouve par sa requête.
  const key = candidate.video_id || `q:${candidate.title}|${candidate.artist}`;
  set({ pending: { key, title: candidate.title, artist: candidate.artist, progress: 0, status: 'queued' } });
  const body = candidate.video_id ? {
    video_id: candidate.video_id, title: candidate.title, artist: candidate.artist, album: candidate.album,
    duration: candidate.duration, thumbnail: candidate.thumbnail_raw || null,
  } : {
    query: `${candidate.title} ${candidate.artist}`, title: candidate.title, artist: candidate.artist,
    album: candidate.album, duration: candidate.duration, isrc: candidate.isrc || null,
    thumbnail: candidate.thumbnail_raw || null,
  };
  // `like: true` : le titre rejoint la bibliothèque. Absent, le serveur décide selon la source.
  if (typeof candidate.like === 'boolean') body.like = candidate.like;
  try {
    let { download } = await api.post('/api/downloads', body);
    onUpdate && onUpdate(download);
    const isCloud = getServerMode() === 'cloud';
    const startedAt = Date.now();
    while (download.status !== 'done' && download.status !== 'error' && download.status !== 'cancelled' && download.status !== 'choice') {
      if (isCloud && download.status === 'queued' && Date.now() - startedAt > 6000) {
        if (token === pendingToken) set({ pending: null });
        toast('Ajouté à la file : ton Mac le téléchargera dès qu’il sera allumé.', { action: { label: 'Voir', run: () => { window.location.hash = '#/telechargements'; } } });
        window.dispatchEvent(new Event('melos:downloads'));
        return download;
      }
      await new Promise((r) => setTimeout(r, isCloud ? 1200 : 650));
      ({ download } = await api.get(`/api/downloads/${download.id}`));
      onUpdate && onUpdate(download);
      if (token === pendingToken) set({ pending: { ...st().pending, progress: download.progress, status: download.status } });
    }
    if (download.status === 'choice') {
      // Plusieurs versions se ressemblent : rien n'entre dans la bibliothèque sans un choix humain.
      if (token === pendingToken) set({ pending: null });
      const go = () => { window.location.hash = '#/telechargements'; };
      toast('Plusieurs versions se ressemblent : choisis la bonne dans Téléchargements.', { action: { label: 'Choisir', run: go } });
      go();
      return null;
    }
    if (download.status !== 'done' || !download.track) throw new Error(download.error || 'Le téléchargement a échoué.');
    ui.set((s) => ({ libraryVersion: s.libraryVersion + 1 }));
    if (token === pendingToken) {
      set({ pending: null });
      playTrack(download.track, context || { type: 'search', name: 'Recherche' });
    } else {
      toast(`« ${download.track.title} » est prêt`, { action: { label: 'Écouter', run: () => playTrack(download.track) } });
    }
    return download;
  } catch (err) {
    if (token === pendingToken) set({ pending: null });
    toastError(err);
    throw err;
  }
}

// ------------------------------------------------------------------ Media Session (écran verrouillé)
function updateMediaSession(track) {
  if (!('mediaSession' in navigator) || !track) return;
  const art = track.cover ? [96, 256, 512].map((n) => ({ src: absoluteUrl(track.cover), sizes: `${n}x${n}`, type: 'image/jpeg' })) : [
    { src: absoluteUrl('/icons/icon-512.png'), sizes: '512x512', type: 'image/png' }];
  try {
    navigator.mediaSession.metadata = new MediaMetadata({
      title: track.title, artist: track.artist_credit || track.artist || '', album: track.album || '', artwork: art,
    });
  } catch { /* old Safari */ }
}
if ('mediaSession' in navigator) {
  const ms = navigator.mediaSession;
  const safe = (action, fn) => { try { ms.setActionHandler(action, fn); } catch { /* unsupported */ } };
  safe('play', () => toggle());
  safe('pause', () => pause());
  safe('previoustrack', () => prev());
  safe('nexttrack', () => next());
  safe('seekto', (d) => { if (d && Number.isFinite(d.seekTime)) seek(d.seekTime); });
  safe('stop', () => pause());
}
let lastPositionState = 0;
function updatePositionState() {
  if (!('mediaSession' in navigator) || !navigator.mediaSession.setPositionState) return;
  const now = Date.now();
  if (now - lastPositionState < 1000) return;
  lastPositionState = now;
  const d = audio.duration;
  if (!Number.isFinite(d) || d <= 0) return;
  try { navigator.mediaSession.setPositionState({ duration: d, position: Math.min(audio.currentTime, d), playbackRate: audio.playbackRate || 1 }); } catch { /* transient */ }
}

// iOS laisse une page finir le média qu’elle joue, mais lui refuse d’en démarrer un nouveau quand elle
// passe en arrière-plan : à la fin d’un titre, l’écran verrouillé affiche le suivant sans jamais le
// jouer. On donne donc la main au titre suivant juste avant la fin, tant que l’élément joue encore.
// Le prix : la fin du morceau, quelques dixièmes de seconde, n’est pas entendue.
const HANDOFF = 0.45;
let handingOver = false;
function handOverTheEnd() {
  if (handingOver || primed) return;
  if (audio.paused && !audio.ended) return;
  const left = (audio.duration || 0) - audio.currentTime;
  if (!Number.isFinite(left) || left > HANDOFF || left < 0) return;
  const s = st();
  if (s.sleep.mode === 'track' || s.repeat === 'one') return;
  if (held) return;
  const i = step(s.index, 1, s.repeat === 'all');
  if (i < 0) return;
  handingOver = true;
  const t = current();
  if (t && !counted) {
    counted = true;
    recordPlay({ track_id: t.id, seconds: audio.currentTime, completed: false, context: playContext() });
  }
  load(i, { unattended: true });
}

// ------------------------------------------------------------------ événements de l’élément audio
audio.addEventListener('playing', () => {
  if (primed) return;
  held = null;
  set({ playing: true, buffering: false, halted: false });
  errorsInRow = 0;
});
audio.addEventListener('play', () => { if (!primed) set({ playing: true }); if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'playing'; });
audio.addEventListener('pause', () => { set({ playing: false, buffering: false }); if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'paused'; persistSoon(true); });
audio.addEventListener('waiting', () => { if (!primed) set({ buffering: true }); });
audio.addEventListener('loadedmetadata', () => {
  if (primed) return;
  if (Number.isFinite(audio.duration)) set({ duration: audio.duration });
  if (pendingSeek) { try { audio.currentTime = pendingSeek; } catch { /* retry on canplay */ } pendingSeek = null; }
});
audio.addEventListener('timeupdate', () => {
  if (primed) return;
  if (sleepExpired()) {
    pause();
    cancelSleep();
    toast('Minuteur terminé');
    return;
  }
  set({ position: audio.currentTime });
  updatePositionState();
  handOverTheEnd();
  const t = current();
  if (t && !counted && audio.currentTime >= Math.min(30, (audio.duration || 60) * 0.5)) {
    counted = true;
    recordPlay({ track_id: t.id, seconds: audio.currentTime, completed: false, context: playContext() });
  }
  persistSoon();
});
// Le bouton d'avance d'iOS borne le saut à la fin du morceau : avec moins de dix secondes restantes,
// il colle à la dernière image, la lecture s'arrête, et iOS refuse alors de démarrer le suivant. On
// repère donc le saut qui tombe dans la fenêtre du passage et on donne la main tout de suite.
audio.addEventListener('seeking', () => {
  if (primed || handingOver || !Number.isFinite(audio.duration) || audio.duration <= 0) return;
  if (audio.duration - audio.currentTime <= HANDOFF + 0.05) handOverTheEnd();
});
audio.addEventListener('progress', () => {
  if (primed || !audio.buffered.length || !audio.duration) return;
  set({ buffered: audio.buffered.end(audio.buffered.length - 1) / audio.duration });
});
audio.addEventListener('ended', () => {
  if (primed) return;
  if (st().sleep.mode === 'track') {
    set({ playing: false, position: 0 });
    cancelSleep();
    toast('Fin du morceau, lecture arrêtée');
    return;
  }
  const t = current();
  if (t && !counted) {
    counted = true;
    recordPlay({ track_id: t.id, seconds: audio.duration || 0, completed: true, context: playContext() });
  }
  next(true);
});
audio.addEventListener('error', () => {
  if (primed || !audio.src || audio.src === SILENT) return;
  const t = current();
  // Titre sur l’appareil mais flux refusé (pas de service worker, Mac muet) : la copie locale en blob:.
  if (t && blobFor !== t.id && !(blobUrl && audio.src === blobUrl)) {
    const at = audio.currentTime || st().position || 0;
    const id = t.id;
    blobFor = id;
    localBlobUrl(id).then((url) => {
      if (!url || !current() || current().id !== id) { if (url) URL.revokeObjectURL(url); reportPlaybackError(t); return; }
      blobUrl = url;
      pendingSeek = at > 0 ? at : null;
      audio.src = url;
      audio.load();
      audio.play().catch(() => set({ playing: false }));
    });
    return;
  }
  reportPlaybackError(t);
});
function reportPlaybackError(t) {
  errorsInRow += 1;
  set({ playing: false, buffering: false });
  toast(t ? `Lecture impossible : « ${t.title} »` : 'Lecture impossible.', { kind: 'error' });
  if (errorsInRow < Math.min(3, st().queue.length) && st().index + 1 < st().queue.length) setTimeout(() => next(), 1200);
}

// ------------------------------------------------------------------ reprise de la dernière lecture
let persistTimer = null;
let lastSaved = '';
function snapshot() {
  const s = st();
  return {
    queue: s.queue.map((t) => t.id), original_queue: s.original ? s.original.map((t) => t.id) : null,
    index: Math.max(0, s.index), position: Math.round((audio.currentTime || s.position || 0) * 10) / 10,
    shuffle: s.shuffle, repeat: s.repeat, volume: s.volume, context: s.context,
  };
}
export function persistSoon(now = false) {
  if (!st().ready) return;
  clearTimeout(persistTimer);
  persistTimer = setTimeout(persistNow, now ? 300 : 5000);
}
function persistNow() {
  if (primed) return;
  const snap = snapshot();
  const body = JSON.stringify(snap);
  if (body === lastSaved) return;
  lastSaved = body;
  try { localStorage.setItem('melos-player', body); } catch { /* private mode */ }
  api.put('/api/player', snap).catch(() => {});
}
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') persistNow(); });
window.addEventListener('pagehide', persistNow);

export async function restore() {
  settingsReady = true;
  readSettings();
  try {
    const { state, tracks } = await api.get('/api/player');
    if (state && state.queue && state.queue.length) {
      const byId = new Map(tracks.map((t) => [t.id, t]));
      const queue = state.queue.map((id) => byId.get(id)).filter(Boolean);
      const original = state.original_queue ? state.original_queue.map((id) => byId.get(id)).filter(Boolean) : null;
      if (queue.length) {
        const volume = typeof state.volume === 'number' ? state.volume : 1;
        userVolume = volume;
        set({ queue, original: state.shuffle ? original : null, shuffle: !!state.shuffle, repeat: state.repeat || 'all', volume, context: state.context || null });
        const index = Math.min(state.index || 0, queue.length - 1);
        set({ ready: true });
        load(index, { autoplay: false, position: state.position || 0 });
        return;
      }
    }
  } catch {
    // Le Mac se tait : la dernière file connue de cet appareil, réduite à ce qu’il garde.
    if (await restoreLocal()) return;
  }
  set({ ready: true });
}

async function restoreLocal() {
  try {
    await initOffline();
    const snap = JSON.parse(localStorage.getItem('melos-player') || 'null');
    if (!snap || !Array.isArray(snap.queue)) return false;
    const kept = offlineStore.get().tracks;
    const curId = snap.queue[snap.index || 0];
    const queue = snap.queue.map((id) => kept[id] && kept[id].track).filter(Boolean);
    if (!queue.length) return false;
    const at = Math.max(0, queue.findIndex((t) => t.id === curId));
    userVolume = typeof snap.volume === 'number' ? snap.volume : 1;
    set({ queue, original: null, shuffle: false, repeat: snap.repeat || 'all', volume: userVolume, context: snap.context || null, ready: true });
    load(at, { autoplay: false, position: queue[at].id === curId ? snap.position || 0 : 0 });
    return true;
  } catch { return false; }
}

// Raccourcis clavier (bureau) : espace, flèches.
window.addEventListener('keydown', (e) => {
  const tag = (e.target && e.target.tagName) || '';
  if (/INPUT|TEXTAREA|SELECT/.test(tag) || e.target.isContentEditable) return;
  if (e.code === 'Space') { e.preventDefault(); toggle(); }
  else if (e.code === 'ArrowRight' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); next(); }
  else if (e.code === 'ArrowLeft' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); prev(); }
});

export { audio };
export const isPrimed = () => primed;
export const reportError = toastError;
