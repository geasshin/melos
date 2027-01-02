// Un mix : la jaquette en grand, la liste. Les mix du jour se refont chaque jour, « Découverte » chaque
// semaine. Une découverte est un titre du catalogue que la bibliothèque n’a pas : la toucher l’écoute
// (le Mac la télécharge et la joue, sans la garder), le cœur la garde. Lire le mix enchaîne les deux.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { useApi, TrackList, TrackRow, Cover, Ring, Loader, ErrorNotice, PlayButton, bandStyle, KeptMark, MixArt, mixArtUrl } from '../ui.js';
import { openSheet, toast, toastError, ui } from '../store.js';
import { keepMenuItem, localMix, supported as offlineSupported } from '../offline.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import { bandFor, fmtTime, fmtTotal, plural } from '../fmt.js';
import { keepTrack, proxied, nameKey } from './deezer-album.js';

// Les états « en cours » de la file du serveur (melos/dlqueue.py, ACTIVE).
const ACTIVE = ['queued', 'searching', 'downloading', 'processing'];
// Titres prêts d’avance dans la file : une découverte ne se télécharge qu’à l’approche de son tour.
const AHEAD = 2;

const keyOf = (item) => `${item.id}:${item.position}`;
const nowId = () => { const s = playerStore.get(); return (s.queue[s.index] || {}).id; };

// Les entrées du mix dans l’ordre d’écoute : `{track}` pour un titre de la bibliothèque, `{item}` pour
// une découverte, rangée à sa `position`.
function entriesOf(data) {
  const catalog = [...(data.catalog || [])].sort((a, b) => a.position - b.position);
  const tracks = data.tracks || [];
  const out = [];
  let t = 0;
  let c = 0;
  while (t < tracks.length || c < catalog.length) {
    if (c < catalog.length && (catalog[c].position <= out.length || t >= tracks.length)) out.push({ item: catalog[c++] });
    else out.push({ track: tracks[t++] });
  }
  return out;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Une découverte devenue un titre de la bibliothèque : déjà là, ou téléchargée sans like.
async function trackFor(item, owned, report) {
  const local = owned[keyOf(item)] || item.in_library;
  if (local) {
    try { return (await api.get(`/api/tracks/${local}`)).track || null; } catch { return null; }
  }
  try {
    let { download } = await api.post('/api/downloads', {
      query: `${item.title} ${item.artist}`, title: item.title, artist: item.artist, album: item.album || null,
      duration: item.duration || null, isrc: item.isrc || null, thumbnail: item.cover || null, like: false,
    });
    window.dispatchEvent(new Event('melos:downloads'));
    report(item, download);
    for (let n = 0; n < 800 && ACTIVE.includes(download.status); n += 1) {
      await sleep(1200);
      ({ download } = await api.get(`/api/downloads/${download.id}`));
      report(item, download);
    }
    return download.status === 'done' ? download.track || null : null;
  } catch { report(item, { status: 'error' }); return null; }
}

// Une seule lecture de mix à la fois : en lancer une autre arrête la précédente, et jouer autre chose
// (le premier titre quitte la file) l’arrête aussi.
let session = 0;

// Lire une suite d’entrées : les titres déjà là partent tout de suite, chaque découverte se télécharge
// quand la file n’a plus que AHEAD titres d’avance, puis rejoint la file à sa place.
// `chosen` : la première entrée a été cliquée ; elle part même masquée, les autres titres masqués
// sont sautés (static/js/muted.js). Une découverte déjà dans la bibliothèque est un titre comme un
// autre : masquée, elle ne rejoint pas la file.
async function playEntries(list, context, owned, report, chosen = false) {
  const mine = ++session;
  const alive = () => mine === session;
  const allowed = (t, at) => !t.muted || (chosen && at === 0);
  let next = 0;
  const head = [];
  while (next < list.length && list[next].track) {
    if (!list[next].track.away && allowed(list[next].track, next)) head.push(list[next].track);
    next += 1;
  }
  let anchor = null;
  if (head.length) {
    player.playList(head, 0, context, { chosen });
    anchor = head[0].id;
  } else {
    while (next < list.length && !anchor && alive()) {
      const at = next;
      const { item, track } = list[next++];
      if (track) {
        if (!track.away && allowed(track, at)) { player.playList([track], 0, context, { chosen: at === 0 && chosen }); anchor = track.id; }
        continue;
      }
      if (owned[keyOf(item)] || item.in_library) {
        const t = await trackFor(item, owned, report);
        if (t && allowed(t, at) && alive()) { player.playList([t], 0, context, { chosen: at === 0 && chosen }); anchor = t.id; }
        continue;
      }
      let d = null;
      try {
        d = await player.downloadAndPlay({ title: item.title, artist: item.artist, album: item.album, duration: item.duration,
          isrc: item.isrc, thumbnail_raw: item.cover, like: false }, { context, onUpdate: (dl) => report(item, dl) });
      } catch { report(item, { status: 'error' }); continue; }   // le lecteur a dit l’erreur : on passe à la suivante
      if (!d || !d.track) return;                                // un choix de version attend : on s’arrête là
      report(item, d);
      anchor = d.track.id;
    }
  }
  if (!anchor || !alive()) return;

  let busy = false;
  let stop = () => {};
  const anchored = () => playerStore.get().queue.some((q) => q.id === anchor);
  const pump = async () => {
    if (busy) return;
    busy = true;
    try {
      while (next < list.length && alive() && anchored()) {
        const s = playerStore.get();
        if (s.queue.length - 1 - s.index >= AHEAD) return;
        const entry = list[next++];
        const t = entry.track ? (entry.track.away || entry.track.muted ? null : entry.track) : await trackFor(entry.item, owned, report);
        // Un titre seul ajouté à la file compte comme un choix (muted.js) : le masqué est écarté ici.
        if (t && !t.muted && alive() && anchored()) player.addToQueue([t]);
      }
      stop();
    } finally { busy = false; }
  };
  stop = playerStore.subscribe(() => { pump(); });
  pump();
}

// L’album n’apparaît que s’il dit autre chose que le titre : un single porte souvent le même nom.
// Sans album à montrer, la ligne n’a pas de colonne album et son titre en prend la largeur (pas de case
// vide à lire comme une donnée manquante). « Brouillard » pour « Brouillard sur la Garonne » reste.
function albumOf(it) {
  const a = nameKey(it.album);
  return a && a !== nameKey(it.title) ? it.album : null;
}

// Une découverte prend la forme d’une ligne de la page d’album : la place du cœur, la durée, puis la case
// du ⋯ (vide : une découverte n’a pas encore de menu). Les titres de la bibliothèque portent désormais
// leur propre cœur cliquable au même endroit (`TrackRow`), donc la durée et le ⋯ restent alignés.
function CatalogRow({ item, state, local, kept, onListen, onKeep, showAlbum = true }) {
  const now = useStore(playerStore, (s) => ({ id: (s.queue[s.index] || {}).id, playing: s.playing }));
  const busy = state && ACTIVE.includes(state.status);
  const current = !!local && now.id === local;
  const album = showAlbum ? albumOf(item) : null;
  return html`<div class=${'trow catalog' + (album ? ' has-album' : '') + (current ? ' playing' : '') + (busy ? ' busy' : '') + (item.muted ? ' is-muted' : '')} role="button" tabindex="0"
      aria-label=${`Écouter ${item.title}, ${item.artist}`} onClick=${() => onListen(item)} onKeyDown=${(e) => { if (e.key === 'Enter') onListen(item); }}>
    <span class="art">
      <${Cover} src=${proxied(item.cover)} title=${item.album || item.title} seed=${item.album || item.artist} />
      ${busy ? html`<span class="art-ring"><${Ring} value=${state.progress || 0} indeterminate=${!state.progress} size=${22} /></span>`
        : html`<span class="hover-play" aria-hidden="true"><${Icon} name=${current && now.playing ? 'pause' : 'play'} /></span>`}
    </span>
    <div class="txt">
      <div class="t">${item.title}</div>
      <div class="s"><span class="ellipsis">${item.artist}${album ? html`<span class="hide-desktop"> · ${album}</span>` : ''}</span>${item.duration ? html`<span class="dur-inline hide-desktop">${fmtTime(item.duration)}</span>` : null}</div>
    </div>
    ${album && html`<div class="album hide-mobile">${album}</div>`}
    <div class="end">
      <button class=${'icon-btn heart' + (kept ? ' liked' : '')} aria-pressed=${kept ? 'true' : 'false'}
        aria-label=${kept ? `${item.title} est dans ta bibliothèque` : `Aimer ${item.title} et le garder`}
        onClick=${(e) => { e.stopPropagation(); onKeep(item); }}><${Icon} name=${kept ? 'heart-fill' : 'heart'} /></button>
      <span class="dur">${fmtTime(item.duration)}</span>
      <span class="more-slot"></span>
    </div>
  </div>`;
}

// La lecture d’un mix, partagée par sa page et par le panneau du Mac : l’ordre des entrées, le
// téléchargement des découvertes à l’approche de leur tour, et le cœur qui en garde une.
export function useMixPlayer(data) {
  const [states, setStates] = useState({});
  const [owned, setOwned] = useState({});
  const [kept, setKept] = useState(() => new Set());
  if (!data) return null;
  const { mix } = data;
  const tracks = data.tracks.filter((t) => !t.away);
  const entries = entriesOf(data);
  const hasCatalog = entries.some((e) => e.item);
  const context = { type: 'mix', id: mix.id, name: mix.name, hue: mix.hue };

  const report = (item, dl) => {
    setStates((s) => ({ ...s, [keyOf(item)]: { status: dl.status, progress: dl.progress } }));
    if (dl.status === 'done' && dl.track) setOwned((o) => ({ ...o, [keyOf(item)]: dl.track.id }));
  };
  // Sans découverte, la lecture reste celle d’une liste de la bibliothèque.
  const playFrom = (index, chosen = false) => {
    if (!hasCatalog) { player.playList(tracks, Math.max(0, tracks.indexOf(entries[index].track)), context, { chosen }); return; }
    playEntries(entries.slice(index), context, owned, report, chosen);
  };
  const shuffle = () => {
    if (!hasCatalog) { player.playShuffled(tracks, context); return; }
    const list = entries.slice();
    for (let i = list.length - 1; i > 0; i -= 1) { const j = Math.floor(Math.random() * (i + 1)); [list[i], list[j]] = [list[j], list[i]]; }
    playEntries(list, context, owned, report);
  };
  const isKept = (item) => kept.has(keyOf(item)) || !!item.liked;
  const keep = async (item) => {
    if (isKept(item)) return;
    setKept((prev) => new Set(prev).add(keyOf(item)));
    try {
      const local = owned[keyOf(item)] || item.in_library;
      if (local) {
        await api.post(`/api/tracks/${local}/like`, { liked: true });
        toast(`« ${item.title} » rejoint ta bibliothèque`);
      } else {
        await keepTrack({ title: item.title, artist: item.artist, album: item.album, duration: item.duration, isrc: item.isrc, thumbnail_raw: item.cover });
      }
    } catch (err) {
      setKept((prev) => { const next = new Set(prev); next.delete(keyOf(item)); return next; });
      toastError(err);
    }
  };
  const listen = (item) => {
    const local = owned[keyOf(item)] || item.in_library;
    if (local && nowId() === local) { player.toggle(); return; }
    const st = states[keyOf(item)];
    if (st && ACTIVE.includes(st.status)) return;
    playFrom(entries.findIndex((e) => e.item === item), true);
  };
  return { mix, tracks, entries, hasCatalog, context, states, owned, playFrom, shuffle, isKept, keep, listen };
}

// Les lignes d’un mix qui mêle titres et découvertes : la page et le panneau les dessinent pareil.
export function MixEntries({ m, showAlbum = true, noDrag = false }) {
  return html`<div class="tracks">${m.entries.map((e, i) => (e.track
    ? html`<${TrackRow} key=${'t' + e.track.id + ':' + i} track=${e.track} list=${m.tracks} index=${Math.max(0, m.tracks.indexOf(e.track))}
        context=${m.context} showAlbum=${showAlbum && !!albumOf(e.track)} noDrag=${noDrag}
        onPlay=${(t) => (nowId() === t.id ? player.toggle() : m.playFrom(i, true))} />`
    : html`<${CatalogRow} key=${'c' + keyOf(e.item)} item=${e.item} state=${m.states[keyOf(e.item)]} showAlbum=${showAlbum}
        local=${m.owned[keyOf(e.item)] || e.item.in_library} kept=${m.isKept(e.item)} onListen=${m.listen} onKeep=${m.keep} />`))}</div>`;
}

export function MixView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/mixes/${params.id}`, { offline: () => localMix(params.id) });
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  const m = useMixPlayer(data);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { mix, tracks, entries, hasCatalog, playFrom, shuffle } = m;
  const isThis = ctx.c && ctx.c.type === 'mix' && ctx.c.id === mix.id;

  // Le ⋯ n’apparaît que là où il porte quelque chose de plus que la file d’attente ; un mix fait
  // seulement de découvertes n’a rien à mettre dans la file ni sur l’appareil.
  const hasMenu = offlineSupported() && tracks.length > 0;
  const menu = () => openSheet('menu', { title: mix.name, items: [
    { group: 'play', icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(tracks) },
    keepMenuItem({ kind: 'mix', id: mix.id, name: mix.name, cover: (mix.covers || [])[0] || null, tracks, payload: data, offline: data.offline }),
  ].filter(Boolean) });
  const b = bandFor(mix.hue);
  const artStyle = useStore(ui, (s) => s.mixArtStyle);
  const hasImg = !!mixArtUrl(mix.kind, artStyle);
  const daily = /quotidien/i.test(mix.name);
  return html`
    <div class="hero mixhero" style=${bandStyle(b)}>
      <div class="hero-tint"></div>
      <div class=${'jcard' + (b.light ? ' light' : '') + (hasImg ? ' has-img' : '')}>
        ${daily ? html`<div class="num"><div class="n">${String(mix.slot).padStart(2, '0')}</div><div class="k">Mix</div></div>` : html`<div class="k big">${mix.name}</div>`}
        <${MixArt} seed=${mix.id} named=${!daily} kind=${mix.kind} eager=${true} />
      </div>
      <div class="info">
        <h1>${mix.name}</h1>
        <div class="meta">${mix.subtitle ? mix.subtitle + ' · ' : ''}${plural(entries.length, 'titre', 'titres')}${mix.duration ? ' · ' + fmtTotal(mix.duration) : ''}<${KeptMark} kind="mix" id=${mix.id} /></div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire le mix'}
            onClick=${() => (isThis ? player.toggle() : playFrom(0))} />
          <button class="icon-btn hero-shuffle" aria-label="Lecture aléatoire" onClick=${shuffle}><${Icon} name="shuffle" /></button>
          ${hasMenu ? html`<button aria-haspopup="menu" class="icon-btn hero-queue" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>`
            : tracks.length > 0 && html`<button class="icon-btn hero-queue" aria-label="Ajouter à la file d’attente" onClick=${() => player.addToQueue(tracks)}><${Icon} name="queue" /></button>`}
        </div>
      </div>
    </div>
    ${hasCatalog ? html`<${MixEntries} m=${m} />`
      : html`<${TrackList} tracks=${data.tracks} context=${m.context} />`}
  `;
}
