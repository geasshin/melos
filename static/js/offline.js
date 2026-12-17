// La musique gardée sur l’appareil (chantier hors ligne, I2 à I7).
//
// Où vivent les choses : l’audio et les pochettes dans le Cache API (réserves `melos-audio` et
// `melos-art`), parce que le service worker y répond aux requêtes de l’<audio> et des <img> sous
// leurs adresses habituelles, plages comprises ; le petit catalogue (fiches des titres, collections
// gardées, file de transfert) dans IndexedDB, parce qu’il se lit par identifiant et par collection.
//
// Un seul titre, deux endroits : la copie locale porte l’identifiant du titre et l’adresse
// /api/stream/<id>, et le service worker la sert avant le Mac. Un fichier n’entre dans la réserve
// qu’entier, à la taille annoncée par le Mac (`isComplete`) ; sinon il n’existe pas.
import { createStore, toast, toastError, dismissToast, ui } from './store.js';
import { api, connection } from './api.js';
import { plural } from './fmt.js';

export const AUDIO = 'melos-audio-v1';     // mêmes noms que static/sw.js
export const ART = 'melos-art-v1';
export const NOW = 'melos-now-v1';
const DB_NAME = 'melos-offline';
const DB_VERSION = 1;
const RETRIES = 2;

export const streamPath = (id) => `/api/stream/${id}`;

// L’app du Mac est sur le serveur même : rien à garder, et pas davantage dans un navigateur de
// bureau. Ailleurs (iPhone, iPad, Android), il faut un contexte sécurisé (localhost, ou l’adresse
// HTTPS du tailnet) et un navigateur qui sait stocker.
export function supported() {
  if (typeof window === 'undefined' || window.melosNative) return false;
  if (device().name === 'Appareil') return false;
  return !!(window.isSecureContext && 'caches' in window && 'indexedDB' in window && 'serviceWorker' in navigator);
}

// Le nom de l’appareil dans les phrases : « Mettre sur l’iPhone », « Sur cet iPhone ».
export function device() {
  const ua = (typeof navigator !== 'undefined' && navigator.userAgent) || '';
  if (/iPad/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) return { name: 'iPad', to: 'sur l’iPad', here: 'Sur cet iPad', from: 'de l’iPad' };
  if (/iPhone|iPod/.test(ua)) return { name: 'iPhone', to: 'sur l’iPhone', here: 'Sur cet iPhone', from: 'de l’iPhone' };
  if (/Android/.test(ua)) return { name: 'Android', to: 'sur le téléphone', here: 'Sur ce téléphone', from: 'du téléphone' };
  return { name: 'Appareil', to: 'sur cet appareil', here: 'Sur cet appareil', from: 'de cet appareil' };
}

// Le nom sous lequel le Mac garde le témoin de cet appareil. Safari et l’app de l’écran d’accueil ont
// chacun leur stockage : chacun son témoin, sinon un onglet Safari croirait avoir perdu ce que l’app garde.
export function witnessName() {
  const standalone = (typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(display-mode: standalone)').matches)
    || (typeof navigator !== 'undefined' && navigator.standalone === true);
  return standalone ? device().name : `${device().name} navigateur`;
}

// La règle qui protège la réserve : un fichier n’est gardé que s’il fait exactement la taille que le
// Mac a annoncée, et celle que la réponse déclarait. Un transfert coupé ne laisse rien derrière lui.
export function isComplete(received, expected, declared) {
  if (!expected || received !== expected) return false;
  return !declared || declared === received;
}

// ------------------------------------------------------------------ IndexedDB, au plus simple
let dbPromise = null;
function db() {
  if (!dbPromise) {
    dbPromise = new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const d = req.result;
        d.createObjectStore('tracks', { keyPath: 'id' });
        d.createObjectStore('collections', { keyPath: 'key' });
        d.createObjectStore('meta', { keyPath: 'k' });
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }
  return dbPromise;
}
async function tx(store, mode, fn) {
  const d = await db();
  return new Promise((resolve, reject) => {
    const t = d.transaction(store, mode);
    let result;
    const r = fn(t.objectStore(store));
    if (r && typeof r === 'object' && 'onsuccess' in r) r.onsuccess = () => { result = r.result; };
    t.oncomplete = () => resolve(result);
    t.onerror = () => reject(t.error);
    t.onabort = () => reject(t.error);
  });
}
const getAll = (store) => tx(store, 'readonly', (os) => os.getAll());
const putOne = (store, value) => tx(store, 'readwrite', (os) => os.put(value));
const setMeta = (k, v) => putOne('meta', { k, v });

// ------------------------------------------------------------------ état
export const offlineStore = createStore({
  ready: false,
  tracks: {},        // id → { id, track, size, savedAt } : les fichiers entiers, et eux seuls
  collections: [],   // [{ key, kind, id, name, cover, trackIds, payload, savedAt }]
  queue: [],         // [{ id, track, size }] : la file de transfert, dans l’ordre
  paused: false,
  active: null,      // { id, title, received, size } : le titre qui descend
  batch: 0,          // titres arrivés depuis que la file s’est remplie (« 3 sur 12 »)
  failed: {},        // id → message : ce que le Mac n’a pas pu donner (gardé d’un lancement à l’autre)
  halt: null,        // 'mac' (le Mac ne répond plus) ou 'stalled' (plus rien n’arrive) : ce que l’écran dit
  stored: 0,         // octets réellement dans les réserves (audio et pochettes), comptés dans les caches
  quota: 0,          // la place que le navigateur accorde au site (storage.estimate().quota)
  lost: null,        // { count, ids } ou { count, collections, whole: true } : ce qui a disparu
});
const st = () => offlineStore.get();
const set = (patch) => offlineStore.set(patch);

export const isKept = (id) => !!st().tracks[id];
export const isQueued = (id) => st().queue.some((q) => q.id === id);
export const keyOf = (kind, id) => (kind === 'selection' || kind === 'library' ? kind : `${kind}:${id}`);
export const collectionByKey = (key) => st().collections.find((c) => c.key === key) || null;
export const keptBytes = (s = st()) => Object.values(s.tracks).reduce((n, r) => n + (r.size || 0), 0);

// Le morceau en cours est-il entier sur l’appareil (gardé, ou récupéré pour la lecture) ?
export async function isLocal(id) {
  if (isKept(id)) return true;
  if (!supported()) return false;
  try { return !!(await (await caches.open(NOW)).match(streamPath(id))); } catch { return false; }
}

// La copie locale en URL blob:, pour un lecteur sans service worker (premier lancement, `?dev`).
export async function localBlobUrl(id) {
  if (!supported()) return null;
  for (const name of [AUDIO, NOW]) {
    try {
      const hit = await (await caches.open(name)).match(streamPath(id));
      if (hit) return URL.createObjectURL(await hit.blob());
    } catch { /* réserve indisponible */ }
  }
  return null;
}

// Un Track tel qu’on le garde : la forme du contrat, sans ce qui ne vaut que sur le Mac.
function slim(t) {
  const { size, away, ...rest } = t;
  return rest;
}

const ORDER = { library: 0, album: 1, playlist: 2, mix: 3, 'custom-mix': 4, selection: 5 };
function sorted(list) {
  return list.slice().sort((a, b) => (ORDER[a.kind] - ORDER[b.kind]) || String(a.name).localeCompare(String(b.name), 'fr'));
}

// ------------------------------------------------------------------ démarrage
let started = null;
export function initOffline() {
  if (!started) started = start();
  return started;
}

async function start() {
  if (!supported()) { set({ ready: true }); return; }
  try {
    const [records, collections, meta] = await Promise.all([getAll('tracks'), getAll('collections'), getAll('meta')]);
    const audio = await caches.open(AUDIO);
    const stored = new Set((await audio.keys()).map((r) => new URL(r.url).pathname));
    const tracks = {};
    const lostIds = [];
    for (const r of records) {
      if (stored.has(streamPath(r.id))) tracks[r.id] = r;
      else lostIds.push(r.id);
    }
    // Un fichier sans fiche : le transfert s’est arrêté entre les deux. Il est encore dans la file
    // et repartira ; la copie orpheline part.
    const known = new Set(records.map((r) => streamPath(r.id)));
    await Promise.all([...stored].filter((p) => !known.has(p)).map((p) => audio.delete(p)));
    const m = Object.fromEntries(meta.map((x) => [x.k, x.v]));
    set({
      tracks, collections: sorted(collections), queue: Array.isArray(m.queue) ? m.queue : [], paused: !!m.paused,
      failed: m.failed && typeof m.failed === 'object' ? m.failed : {},
      lost: lostIds.length ? { count: lostIds.length, ids: lostIds } : null, ready: true,
    });
  } catch {
    set({ ready: true });
    return;
  }
  measure();
  if (st().lost) announceLost();
  // Le témoin du Mac a pu manquer la dernière mise à jour (Mac muet juste après un transfert) : un
  // appareil qui garde quelque chose le republie au lancement. Un appareil vide ne publie rien, sinon
  // il effacerait le témoin avant que checkWitness l’ait lu.
  if (st().collections.length || Object.keys(st().tracks).length) dirty = true;
  connection.subscribe(({ reachable }) => {
    if (!reachable) {
      // Le Mac se tait pendant qu’il reste des titres à faire venir : l’écran le dit tout de suite.
      if (st().queue.length && !st().paused && st().halt !== 'mac') set({ halt: 'mac' });
      return;
    }
    if (st().halt === 'mac') set({ halt: null });
    if (dirty) publish();
    checkWitness();
    pump();
    syncLibrary();
  });
  // Un cœur posé ou retiré, un téléchargement fini : la bibliothèque a changé (bumpLibrary).
  let seenVersion = ui.get().libraryVersion;
  ui.subscribe((s) => {
    if (s.libraryVersion === seenVersion) return;
    seenVersion = s.libraryVersion;
    syncSoon();
  });
  // L’app revient au premier plan (iOS suspend une PWA en arrière-plan, et le flux avec elle). Si le
  // flux d’avant ne reprend pas dans la seconde et demie, l’écran dit que le transfert s’est arrêté.
  let busyWhenHidden = false;
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState !== 'visible') { busyWhenHidden = pumping; return; }
    if (busyWhenHidden && st().queue.length) lastProgress = Date.now() - STALL_MS + RETURN_GRACE_MS;
    busyWhenHidden = false;
    pump();
    syncSoon();   // un cœur posé sur le Mac pendant que l’app dormait
  });
}

// ------------------------------------------------------------------ garder une collection
// `tracks` : les Track à mettre sur l’appareil ; `payload` : la réponse de la page, rejouée sans réseau.
export async function keep({ kind, id = null, name, cover = null, tracks, payload = null }) {
  if (!supported()) return null;
  await initOffline();
  const key = keyOf(kind, id);
  const prev = collectionByKey(key);
  let list = (tracks || []).filter((t) => t && t.id);
  if (kind === 'selection' && prev) {
    const before = (prev.payload && prev.payload.tracks) || [];
    const seen = new Set(before.map((t) => t.id));
    list = [...before, ...list.filter((t) => !seen.has(t.id))];
  }
  if (!list.length) return null;
  const todo = list.filter((t) => !isKept(t.id) && !isQueued(t.id));
  let items = [];
  if (todo.length) {
    // La taille vient du Mac : elle s’annonce, et elle refusera un fichier incomplet.
    const res = await api.post('/api/offline/tracks', { ids: todo.map((t) => t.id) });
    items = res.items.filter((t) => t.size).map((t) => ({ id: t.id, track: slim(t), size: t.size }));
  }
  const coll = {
    key, kind, id, name, cover,
    trackIds: [...new Set(list.map((t) => t.id))],
    payload: payload || { tracks: list.map(slim) },
    savedAt: Date.now(),
  };
  await putOne('collections', coll);
  await enqueue(items);
  // Remise à la main de ce qui avait disparu : l’annonce ne porte plus que le reste.
  const lost = st().lost;
  if (lost && lost.collections) {
    const rest = lost.collections.filter((c) => c.key !== key);
    set({ lost: rest.length ? { ...lost, collections: rest } : null });
    if (!rest.length && lostToast) { dismissToast(lostToast); lostToast = null; }
  }
  set({ collections: sorted([...st().collections.filter((c) => c.key !== key), coll]) });
  askPersist();
  publishSoon();
  pump();
  return { key, added: items.length };
}

// Retirer un titre de la sélection : il ne part de l’appareil que si rien d’autre ne le garde.
export async function unkeepTrack(id) {
  const sel = collectionByKey('selection');
  if (!sel) return;
  const rest = sel.trackIds.filter((x) => x !== id);
  if (!rest.length) { await forget('selection'); return; }
  const coll = { ...sel, trackIds: rest, payload: { tracks: ((sel.payload && sel.payload.tracks) || []).filter((t) => t.id !== id) } };
  await putOne('collections', coll);
  set({ collections: sorted([...st().collections.filter((c) => c.key !== 'selection'), coll]) });
  await dropUnreferenced();
  publishSoon();
}

export async function forget(key) {
  await initOffline();
  await tx('collections', 'readwrite', (os) => os.delete(key));
  set({ collections: st().collections.filter((c) => c.key !== key) });
  await dropUnreferenced();
  publishSoon();
  pump();
}

export async function forgetAll() {
  await initOffline();
  stopActive();
  await Promise.all([caches.delete(AUDIO), caches.delete(ART)]);
  await Promise.all(['tracks', 'collections', 'meta'].map((s) => tx(s, 'readwrite', (os) => os.clear())));
  set({ tracks: {}, collections: [], queue: [], paused: false, active: null, batch: 0, failed: {}, halt: null, lost: null });
  publishSoon();
  measure();
}

// Ce que plus aucune collection ne réclame quitte l’appareil : fichier, fiche, file et pochette.
async function dropUnreferenced() {
  const wanted = new Set(st().collections.flatMap((c) => c.trackIds));
  const gone = Object.keys(st().tracks).map(Number).filter((id) => !wanted.has(id));
  const queue = st().queue.filter((q) => wanted.has(q.id));
  if (st().active && !wanted.has(st().active.id)) stopActive();
  const audio = await caches.open(AUDIO);
  await Promise.all(gone.map((id) => audio.delete(streamPath(id))));
  await tx('tracks', 'readwrite', (os) => { gone.forEach((id) => os.delete(id)); });
  const tracks = { ...st().tracks };
  gone.forEach((id) => { delete tracks[id]; });
  const lost = st().lost && st().lost.ids ? st().lost.ids.filter((id) => wanted.has(id)) : null;
  set({ tracks, queue, lost: lost ? (lost.length ? { count: lost.length, ids: lost } : null) : st().lost });
  await setMeta('queue', queue);
  await setFailed(Object.fromEntries(Object.entries(st().failed).filter(([id]) => wanted.has(Number(id)))));
  await pruneArt();
  measure();
}

// ------------------------------------------------------------------ la file de transfert
let pumping = false;
let ctrl = null;
let retryTimer = null;
const RETRY_MS = 5000;
const attempts = new Map();
// Ce que l’écran dit, sans toucher à la file : plus un octet depuis STALL_MS, le transfert est
// « interrompu » ; au retour au premier plan, le délai tombe à RETURN_GRACE_MS.
const STALL_MS = 10000;
const RETURN_GRACE_MS = 1500;
let lastProgress = 0;
let watchdog = null;
function progressed() {
  lastProgress = Date.now();
  if (st().halt) set({ halt: null });
}

async function setFailed(failed) {
  set({ failed });
  await setMeta('failed', failed);
}
const failedIds = (s = st()) => Object.keys(s.failed).map(Number);

async function enqueue(items) {
  if (!items.length) return;
  const queue = [...st().queue, ...items.filter((it) => !isQueued(it.id) && !isKept(it.id))];
  set({ queue });
  await setMeta('queue', queue);
}

function stopActive() { if (ctrl) ctrl.abort(); }

export async function pause() {
  set({ paused: true, halt: null });
  await setMeta('paused', true);
  stopActive();
}

export async function resume() {
  // Reprendre une pause pendant que le Mac se tait : la ligne dit l’arrêt, pas un transfert fantôme.
  set({ paused: false, halt: !connection.reachable && st().queue.length ? 'mac' : null });
  await setMeta('paused', false);
  pump();
}

async function shift(id) {
  const queue = st().queue.filter((q) => q.id !== id);
  set({ queue });
  await setMeta('queue', queue);
}

async function pump() {
  if (pumping || !supported() || st().paused || !connection.reachable || !st().queue.length) return;
  clearTimeout(retryTimer);
  pumping = true;
  let broken = false;
  let arrived = 0;
  const began = Date.now();
  lastProgress = Date.now();
  watchdog = setInterval(() => {
    if (!st().halt && st().active && Date.now() - lastProgress > STALL_MS) set({ halt: 'stalled' });
  }, 500);
  try {
    while (st().queue.length && !st().paused && connection.reachable) {
      const item = st().queue[0];
      if (isKept(item.id)) { await shift(item.id); continue; }
      ctrl = new AbortController();
      const signal = ctrl.signal;
      set({ active: { id: item.id, title: item.track.title, received: 0, size: item.size } });
      try {
        await transfer(item, signal);
        attempts.delete(item.id);
        arrived += 1;
        progressed();
        set({ batch: st().batch + 1 });
        if (st().failed[item.id]) { const { [item.id]: _, ...rest } = st().failed; await setFailed(rest); }
        await shift(item.id);
      } catch (err) {
        if (signal.aborted) continue;          // pause, ou titre retiré : la boucle relit l’état
        if (err && err.status) {
          // Le Mac répond, mais n’a pas ce fichier (supprimé, déplacé) : le titre sort de la file.
          await setFailed({ ...st().failed, [item.id]: err.message });
          await shift(item.id);
          continue;
        }
        if (err && err.incomplete) {
          const n = (attempts.get(item.id) || 0) + 1;
          attempts.set(item.id, n);
          if (n > RETRIES) {
            await setFailed({ ...st().failed, [item.id]: 'Le fichier n’est pas arrivé entier.' });
            await shift(item.id);
          }
          continue;
        }
        // Le flux s’est rompu. Si le Mac s’est tu, son retour relancera la file ; s’il répond
        // encore (une connexion coupée, une app suspendue), on réessaie seuls, un peu plus tard.
        connection.check();
        broken = true;
        break;
      }
    }
  } finally {
    ctrl = null;
    pumping = false;
    clearInterval(watchdog);
    set({ active: null });
    if (!st().queue.length) {
      // Des titres ne sont pas venus : le transfert s’arrête là, et le dit. Sinon, un transfert court
      // a déjà son toast (« 4 titres vont sur l’iPhone ») ; un long se conclut.
      const missing = failedIds().length;
      if (missing) toast(haltedLabel(missing), { action: { label: 'Reprendre', run: resumeTransfer } });
      else if (arrived && st().batch && Date.now() - began > 4000) toast('Transfert terminé.', { action: seeDevice });
      set({ batch: 0, halt: null });
    }
    measure();
    publishSoon();
    if (broken) retryTimer = setTimeout(pump, RETRY_MS);
  }
}

// « Transfert interrompu · 12 titres restants » : la même phrase pour les trois causes (le Mac ne
// répond plus, l’app a été suspendue, des titres ne sont pas venus), sans en nommer aucune.
export const haltedLabel = (left) => `Transfert interrompu · ${plural(left, 'titre restant', 'titres restants')}`;

// Ce que l’écran dit du transfert vers l’appareil : rien, en cours, en pause, ou interrompu.
export function transferOf(s = st()) {
  const failed = Object.keys(s.failed).length;
  const left = s.queue.length + failed;
  if (!left && !s.active) return null;
  const halted = !s.paused && (!!s.halt || (failed > 0 && !s.queue.length && !s.active));
  return { state: s.paused ? 'paused' : halted ? 'halted' : 'running', left, total: s.batch + left, batch: s.batch, active: s.active };
}

// Ce qui manque encore à une collection pendant que le transfert est interrompu, ou 0.
export function haltedLeft(c, s = st()) {
  const t = transferOf(s);
  if (!t || t.state !== 'halted') return 0;
  const queued = new Set(s.queue.map((q) => q.id));
  return c.trackIds.filter((id) => queued.has(id) || s.failed[id]).length;
}

// Le geste « Reprendre » d’un transfert interrompu : les titres qui ne sont pas venus repartent, un
// flux resté muet est relancé, et la file se remet en route si le Mac répond.
export async function resumeTransfer() {
  // Le Mac muet ne se reprend pas d’un geste : son retour seul lève l’état (connection.subscribe).
  if (st().halt === 'stalled') set({ halt: null });
  lastProgress = Date.now();
  const ids = failedIds();
  if (ids.length) {
    try {
      const res = await api.post('/api/offline/tracks', { ids });
      const items = res.items.filter((t) => t.size).map((t) => ({ id: t.id, track: slim(t), size: t.size }));
      ids.forEach((id) => attempts.delete(id));
      await setFailed({});
      await enqueue(items);
    } catch (err) { toastError(err); }
  }
  if (st().paused) { await resume(); return; }
  if (ctrl) { stopActive(); return; }
  connection.check();
  pump();
}

class TransferError extends Error {}

async function transfer(item, signal) {
  const url = streamPath(item.id);
  let blob = null;
  let type = 'audio/mp4';
  let declared = 0;
  // Le titre vient peut-être d’être joué : sa copie entière est déjà sur l’appareil.
  try {
    const now = await (await caches.open(NOW)).match(url);
    if (now) {
      const b = await now.blob();
      if (b.size === item.size) { blob = b; type = now.headers.get('Content-Type') || type; }
    }
  } catch { /* réserve indisponible : on passe par le Mac */ }
  if (!blob) {
    const res = await fetch(url, { signal, cache: 'no-store' });
    if (!res.ok) {
      let message = 'Ce titre n’est plus sur le Mac.';
      try { const e = (await res.json()).error; if (e && e.message) message = e.message; } catch { /* corps vide */ }
      const err = new TransferError(message);
      err.status = res.status;
      throw err;
    }
    type = res.headers.get('Content-Type') || type;
    declared = Number(res.headers.get('Content-Length')) || 0;
    const reader = res.body.getReader();
    const chunks = [];
    let received = 0;
    let shown = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
      received += value.byteLength;
      if (Date.now() - shown > 200) { shown = Date.now(); progressed(); set({ active: { ...st().active, received } }); }
    }
    set({ active: { ...st().active, received } });
    blob = new Blob(chunks, { type });
  }
  if (!isComplete(blob.size, item.size, declared)) {
    const err = new TransferError('incomplete');
    err.incomplete = true;
    throw err;
  }
  if (signal.aborted) throw new TransferError('aborted');
  const audio = await caches.open(AUDIO);
  await audio.put(url, new Response(blob, { headers: { 'Content-Type': type, 'Content-Length': String(blob.size) } }));
  const record = { id: item.id, track: item.track, size: blob.size, savedAt: Date.now() };
  await putOne('tracks', record);
  set({ tracks: { ...st().tracks, [item.id]: record } });
  await keepArt([item.track.cover]);
}

// ------------------------------------------------------------------ pochettes
async function keepArt(urls) {
  const cache = await caches.open(ART);
  for (const u of urls) {
    if (!u) continue;
    try {
      if (await cache.match(u)) continue;
      const res = await fetch(u);
      if (res.ok) await cache.put(u, res);
    } catch { /* une pochette manquante laisse la bande de couleur */ }
  }
}

async function pruneArt() {
  const used = new Set();
  Object.values(st().tracks).forEach((r) => r.track.cover && used.add(r.track.cover));
  st().collections.forEach((c) => c.cover && used.add(c.cover));
  const cache = await caches.open(ART);
  const keys = await cache.keys();
  await Promise.all(keys.filter((k) => { const u = new URL(k.url); return !used.has(u.pathname + u.search); }).map((k) => cache.delete(k)));
}

// ------------------------------------------------------------------ place
let persistAsked = false;
function askPersist() {
  if (persistAsked || !navigator.storage || !navigator.storage.persist) return;
  persistAsked = true;
  navigator.storage.persisted().then((p) => p || navigator.storage.persist()).catch(() => {});
}

// La place prise se compte dans les réserves elles-mêmes : l’estimation du navigateur
// (storage.estimate().usage) ne redescend pas après un effacement (mesuré : −8 Ko pour 1,66 Mo
// rendus). Le quota, lui, ne vient que du navigateur : c’est la place qu’il accorde au site.
async function storedBytes() {
  let n = 0;
  for (const name of [AUDIO, ART]) {
    const cache = await caches.open(name);
    for (const req of await cache.keys()) {
      const res = await cache.match(req);
      if (!res) continue;
      const len = Number(res.headers.get('Content-Length'));
      n += len > 0 ? len : (await res.blob()).size;
    }
  }
  return n;
}

export async function measure() {
  if (!supported()) return;
  const patch = {};
  try { patch.stored = await storedBytes(); } catch { /* réserve indisponible */ }
  try {
    if (navigator.storage && navigator.storage.estimate) patch.quota = (await navigator.storage.estimate()).quota || 0;
  } catch { /* estimation indisponible */ }
  set(patch);
}

// ------------------------------------------------------------------ le témoin sur le Mac (I7)
// Les données du site peuvent disparaître d’un bloc (Safari, retrait de l’icône) : le Mac garde la
// liste de ce que l’appareil avait, pour que l’app le constate au lancement et propose de le remettre.
let dirty = false;
let publishTimer = null;
function publishSoon() {
  dirty = true;
  clearTimeout(publishTimer);
  publishTimer = setTimeout(publish, 1200);
}
async function publish() {
  if (!connection.reachable) return;
  const s = st();
  try {
    await api.put('/api/offline/device', {
      name: witnessName(),
      collections: s.collections.map((c) => ({ key: c.key, kind: c.kind, id: c.id, name: c.name || '', track_ids: c.trackIds })),
      track_count: Object.keys(s.tracks).length, bytes: keptBytes(s),
    });
    dirty = false;
  } catch { /* on réessaiera au retour du Mac */ }
}

let witnessChecked = false;
async function checkWitness() {
  if (witnessChecked) return;
  witnessChecked = true;
  const s = st();
  if (s.collections.length || Object.keys(s.tracks).length || s.lost) return;
  try {
    const { device: rec } = await api.get('/api/offline/device?name=' + encodeURIComponent(witnessName()));
    if (rec && rec.track_count > 0 && !st().collections.length) {
      set({ lost: { count: rec.track_count, collections: rec.collections, whole: true } });
      announceLost();
    }
  } catch { /* le Mac se tait : on regardera au prochain lancement */ }
}

let lostToast = null;
function announceLost() {
  const lost = st().lost;
  if (!lost || lost.announced) return;
  set({ lost: { ...lost, announced: true } });
  const n = lost.count;
  const text = `${n > 1 ? `${n} titres mis` : 'Un titre mis'} ${device().to} n’y ${n > 1 ? 'sont' : 'est'} plus.`;
  lostToast = toast(text, { sticky: true, action: { label: 'Les remettre', run: () => restoreLost() }, onClose: () => dismissLost() });
}

// « Les remettre » : la même file, les mêmes collections, depuis le Mac.
export async function restoreLost() {
  const lost = st().lost;
  if (!lost) return;
  if (lostToast) { dismissToast(lostToast); lostToast = null; }
  try {
    if (lost.ids) {
      const records = await getAll('tracks');
      const wanted = new Set(lost.ids);
      const res = await api.post('/api/offline/tracks', { ids: lost.ids });
      const sizes = new Map(res.items.map((t) => [t.id, t.size]));
      const items = records.filter((r) => wanted.has(r.id) && sizes.get(r.id)).map((r) => ({ id: r.id, track: r.track, size: sizes.get(r.id) }));
      await tx('tracks', 'readwrite', (os) => { lost.ids.forEach((id) => os.delete(id)); });
      set({ lost: null });
      await enqueue(items);
    } else {
      set({ lost: null });
      for (const c of lost.collections || []) await keep(await sourceFor(c));
    }
    toast(`Ça repart ${device().to}.`);
    pump();
  } catch (err) { set({ lost }); toastError(err); }
}

async function dismissLost() {
  set({ lost: null });
  lostToast = null;
  if (st().collections.length === 0) publishSoon();
}

// Une collection décrite par le témoin, refaite depuis le Mac.
async function sourceFor(c) {
  const base = { kind: c.kind, id: c.id, name: c.name };
  try {
    if (c.kind === 'album') {
      const d = await api.get(`/api/albums/${c.id}/tracklist`);
      return { ...base, name: d.album.title, cover: d.album.cover, tracks: d.rows.filter((r) => r.track).map((r) => r.track), payload: d };
    }
    if (c.kind === 'playlist') {
      const d = await api.get(`/api/playlists/${c.id}`);
      return { ...base, name: d.playlist.name, cover: (d.playlist.covers || [])[0] || null, tracks: d.tracks, payload: d };
    }
  } catch { /* la collection a changé : on retombe sur ses titres */ }
  const r = await api.post('/api/offline/tracks', { ids: c.track_ids || [] });
  return { ...base, tracks: r.items };
}

// ------------------------------------------------------------------ les gestes
const seeDevice = { label: 'Voir', run: () => { location.hash = '#/appareil'; } };

export async function keepAndSay(desc) {
  const d = device();
  try {
    const r = await keep(desc);
    if (!r) return null;
    toast(r.added ? `${plural(r.added, 'titre va', 'titres vont')} ${d.to}` : `Déjà ${d.to}`, { action: seeDevice });
    return r;
  } catch (err) { toastError(err); return null; }
}

// L’entrée du menu ⋯ d’un album, d’une playlist, d’un mix : « Mettre sur l’iPhone », ou
// « Retirer de l’iPhone » quand la collection y est déjà. `desc` est ce que `keep` attend.
export function keepMenuItem(desc) {
  if (!supported()) return null;
  const d = device();
  const key = keyOf(desc.kind, desc.id);
  if (collectionByKey(key)) {
    return { group: 'keep', icon: 'phone', label: `Retirer ${d.from}`, onClick: () => forget(key).then(() => toast(`Retiré ${d.from}`)) };
  }
  if (desc.offline || !desc.tracks || !desc.tracks.length) return null;
  return { group: 'keep', icon: 'phone', label: `Mettre ${d.to}`, onClick: () => keepAndSay(desc) };
}

// L’entrée du menu d’un titre : il rejoint la sélection (« Titres choisis »).
export function keepTrackItem(track) {
  if (!supported() || !track || !track.id || track.away) return null;
  const d = device();
  const sel = collectionByKey('selection');
  if (sel && sel.trackIds.includes(track.id)) {
    return { group: 'keep', icon: 'phone', label: `Retirer ${d.from}`, onClick: () => unkeepTrack(track.id).then(() => toast(`Retiré ${d.from}`)) };
  }
  if (isKept(track.id) || isQueued(track.id)) return null;
  return { group: 'keep', icon: 'phone', label: `Mettre ${d.to}`, onClick: () => keepAndSay({ kind: 'selection', name: 'Titres choisis', tracks: [track] }) };
}

// ------------------------------------------------------------------ toute la bibliothèque
export async function librarySize() {
  const r = await api.get('/api/offline/library');
  return { count: r.items.length, bytes: r.bytes, items: r.items };
}

// « Toute la bibliothèque », une fois mise sur l’appareil, suit les cœurs (décision du 17 décembre
// 2026) : un titre aimé ensuite part sur l’appareil, un titre dont on retire le cœur le quitte, sauf
// si un album, une playlist ou un mix gardés le réclament encore (dropUnreferenced). Rien ne se
// demande et rien ne s’affiche : la file de transfert habituelle fait venir les nouveaux, et repart
// d’elle-même à la réouverture de l’app.
let syncing = null;
let syncAgain = false;
let syncTimer = null;

function syncSoon() {
  clearTimeout(syncTimer);
  syncTimer = setTimeout(syncLibrary, 1500);
}

export function syncLibrary() {
  if (!supported() || !connection.reachable || !collectionByKey('library')) return Promise.resolve();
  if (syncing) { syncAgain = true; return syncing; }
  syncing = (async () => {
    try {
      do { syncAgain = false; await syncOnce(); } while (syncAgain);
    } finally { syncing = null; }
  })();
  return syncing;
}

async function syncOnce() {
  await initOffline();
  if (!collectionByKey('library')) return;
  let res;
  try { res = await api.get('/api/offline/library'); } catch { return; }   // le Mac se tait : au prochain retour
  const coll = collectionByKey('library');
  if (!coll) return;   // effacée pendant la requête
  const items = (res.items || []).filter((t) => t && t.id);
  const ids = items.map((t) => t.id);
  // Une réponse vide ne vide pas l’appareil d’un coup : la musique gardée vaut plus qu’une liste
  // qui a pu mal répondre. « Tout effacer » reste le geste pour ça.
  if (!ids.length) return;
  const before = new Set(coll.trackIds);
  const after = new Set(ids);
  const added = ids.filter((id) => !before.has(id));
  const removed = coll.trackIds.filter((id) => !after.has(id));
  // Un titre de la liste qui n’est ni gardé ni en file (un transfert effacé, un fichier revenu sur le
  // Mac) repart aussi ; un titre en échec attend « Reprendre », sinon il échouerait à chaque cœur.
  const todo = items.filter((t) => t.size && !isKept(t.id) && !isQueued(t.id) && !st().failed[t.id]);
  if (!added.length && !removed.length && !todo.length) return;
  const next = { ...coll, trackIds: ids, payload: { tracks: items.map(slim) }, savedAt: Date.now() };
  await putOne('collections', next);
  set({ collections: sorted([...st().collections.filter((c) => c.key !== 'library'), next]) });
  if (removed.length) await dropUnreferenced();
  await enqueue(todo.map((t) => ({ id: t.id, track: slim(t), size: t.size })));
  publishSoon();
  pump();
}

// ------------------------------------------------------------------ lecture sans réseau (I3)
// Les pages lisent ici ce qu’elles liraient sur le Mac, dans la même forme. Un titre qui n’est pas
// sur l’appareil porte `away: true` : la page le grise et ne propose rien.
const mark = (t) => (t && !isKept(t.id) ? { ...t, away: true } : t);
const keptList = () => Object.values(st().tracks).map((r) => r.track);
const collator = new Intl.Collator('fr', { sensitivity: 'base', numeric: true });

export function localTracks({ sort = 'title', artist = null } = {}) {
  let list = keptList();
  if (artist) list = list.filter((t) => String(t.artist_id) === String(artist));
  const by = {
    title: (a, b) => collator.compare(a.title, b.title),
    artist: (a, b) => collator.compare(a.artist || '', b.artist || '') || collator.compare(a.album || '', b.album || '') || (a.track_no || 0) - (b.track_no || 0),
    album: (a, b) => collator.compare(a.album || '', b.album || '') || (a.disc_no || 0) - (b.disc_no || 0) || (a.track_no || 0) - (b.track_no || 0),
    added: (a, b) => String(b.added_at || '').localeCompare(String(a.added_at || '')),
    plays: (a, b) => (b.play_count || 0) - (a.play_count || 0),
  };
  return list.sort(by[sort] || by.title);
}

export function localAlbum(id) {
  const c = collectionByKey(`album:${id}`);
  if (c && c.payload && c.payload.rows) {
    return { ...c.payload, offline: true, rows: c.payload.rows.map((r) => (r.track && isKept(r.track.id) ? r : { ...r, away: true })) };
  }
  const tracks = keptList().filter((t) => String(t.album_id) === String(id))
    .sort((a, b) => (a.disc_no || 0) - (b.disc_no || 0) || (a.track_no || 0) - (b.track_no || 0) || collator.compare(a.title, b.title));
  if (!tracks.length) return null;
  const t0 = tracks[0];
  return {
    offline: true,
    album: { id: t0.album_id, title: t0.album, artist: t0.artist, artist_id: t0.artist_id, year: t0.year, cover: t0.cover, liked: false },
    rows: tracks.map((t, i) => ({ position: t.track_no || i + 1, disc: t.disc_no || 1, title: t.title, duration: t.duration, track: t, liked: t.liked })),
    missing: 0, present: tracks.length, duration: tracks.reduce((n, t) => n + (t.duration || 0), 0), deezer_id: null,
  };
}

export function localPlaylist(id) {
  const c = collectionByKey(`playlist:${id}`);
  if (!c || !c.payload || !c.payload.playlist) return null;
  return { ...c.payload, offline: true, tracks: c.payload.tracks.map(mark) };
}

export function localMix(id) {
  const c = collectionByKey(`mix:${id}`);
  if (!c || !c.payload || !c.payload.mix) return null;
  return { ...c.payload, offline: true, tracks: c.payload.tracks.map(mark) };
}

export function localCustomMix(id) {
  const c = collectionByKey(`custom-mix:${id}`);
  if (!c || !c.payload || !c.payload.mix) return null;
  return { ...c.payload, offline: true, tracks: c.payload.tracks.map(mark) };
}

export function localAlbums() {
  const seen = new Map();
  for (const t of keptList()) {
    if (!t.album_id || seen.has(t.album_id)) continue;
    seen.set(t.album_id, { id: t.album_id, title: t.album, artist: t.artist, artist_id: t.artist_id, year: t.year, cover: t.cover });
  }
  return { items: [...seen.values()].sort((a, b) => collator.compare(a.title || '', b.title || '')) };
}

export function localArtists() {
  const seen = new Map();
  for (const t of keptList()) {
    const a = seen.get(t.artist_id) || { id: t.artist_id, name: t.artist, cover: t.cover, image: null, track_count: 0, local: true };
    a.track_count += 1;
    seen.set(t.artist_id, a);
  }
  return { items: [...seen.values()].sort((a, b) => collator.compare(a.name || '', b.name || '')) };
}

export function localPlaylists() {
  const items = st().collections.filter((c) => c.kind === 'playlist' && c.payload && c.payload.playlist)
    .map((c) => ({ ...c.payload.playlist, track_count: c.trackIds.length }));
  return { items };
}

// Ce qu’une collection a déjà sur l’appareil : « 8 sur 12 ».
export function progressOf(c, s = st()) {
  const done = c.trackIds.filter((id) => s.tracks[id]).length;
  const bytes = c.trackIds.reduce((n, id) => n + ((s.tracks[id] && s.tracks[id].size) || 0), 0);
  return { done, total: c.trackIds.length, bytes };
}
