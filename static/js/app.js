// Coque de l’app : navigation (barre latérale sur Mac, onglets sur iPhone), vues, lecteur, feuilles, toasts.
import { html, render, useState, useEffect } from './h.js';
import { Icon } from './icons.js';
import { HistoryArrows, NavBar, useApi } from './ui.js';
import { api, connection, getServerMode, OFFLINE_MESSAGE } from './api.js';
import { authStore, checkAuth, LoginScreen } from './auth.js';
import { ui, useStore, bumpLibrary, toast, dismissToast } from './store.js';
import { isJobNotice, showJobNotice } from './jobs.js';
import { startRouter, link, forward as forwardHistory } from './router.js';
import * as player from './player.js';
import { playerStore, audio } from './player.js';
import { refreshPlaylists, openCreate, addToPlaylist } from './actions.js';
import { Artwork, Logo } from './ui.js';
import { SheetHost } from './sheets.js';
import { MiniPlayer, PlayerBar, PlayerSheet } from './playerui.js';
import { Panel, panelStore, TRACK_TYPE, endDrag } from './panel.js';
import { initOffline, isLocal, offlineStore, device } from './offline.js';

import { HomeView } from './views/home.js';
import { SearchView } from './views/search.js';
import { LibraryView, importDropped } from './views/library.js';
import { AlbumView } from './views/album.js';
import { ArtistView } from './views/artist.js';
import { DeezerAlbumView } from './views/deezer-album.js';
import { PlaylistView } from './views/playlist.js';
import { MixView } from './views/mix.js';
import { CustomMixView } from './views/custom-mix.js';
import { RadarView } from './views/radar.js';
import { DownloadsView } from './views/downloads.js';
import { SettingsView } from './views/settings.js';
import { SpotifyView } from './views/spotify.js';
import { QueueView } from './views/queue.js';
import { HistoryView } from './views/history.js';
import { BackupView } from './views/backup.js';
import { FilesView } from './views/files.js';
import { DeviceView } from './views/device.js';
import { TrashView } from './views/trash.js';

// Feuille des écrans ajoutés au cinquième lot, chargée ici pour laisser index.html et melos.css intacts.
if (!document.querySelector('link[href="/css/views-extra.css"]')) {
  const sheet = document.createElement('link');
  sheet.rel = 'stylesheet';
  sheet.href = '/css/views-extra.css';
  document.head.appendChild(sheet);
}

const VIEWS = {
  home: HomeView, search: SearchView, library: LibraryView, album: AlbumView, deezerAlbum: DeezerAlbumView, artist: ArtistView,
  playlist: PlaylistView, mix: MixView, customMix: CustomMixView, radar: RadarView, downloads: DownloadsView,
  settings: SettingsView, spotify: SpotifyView, queue: QueueView,
  history: HistoryView, backup: BackupView, files: FilesView, device: DeviceView, trash: TrashView,
};

const TABS = [
  { name: 'home', path: '/', label: 'Accueil', icon: 'home-line', active: ['home', 'mix', 'customMix', 'radar', 'downloads', 'settings', 'queue', 'history', 'backup', 'files'] },
  { name: 'search', path: '/recherche', label: 'Recherche', icon: 'search', active: ['search'] },
  { name: 'library', path: '/bibliotheque', label: 'Bibliothèque', icon: 'heart', iconOn: 'heart-fill', active: ['library', 'album', 'deezerAlbum', 'artist', 'playlist', 'spotify', 'device'] },
];

// Trois onglets et, au bout, le + qui crée d’un geste (playlist, mix, import).
function TabBar({ route }) {
  return html`<nav class="tabbar" aria-label="Navigation">
    ${TABS.map((t) => { const on = t.active.includes(route.name); return html`<a class="tab" href=${link(t.path)} aria-current=${on ? 'page' : undefined}>
      <${Icon} name=${on && t.iconOn ? t.iconOn : t.icon} />${t.label}</a>`; })}
    <button class="tab" aria-haspopup="menu" onClick=${openCreate}><${Icon} name="plus" />Créer</button>
  </nav>`;
}

function NavItem({ path, icon, iconOn, label, current, count }) {
  return html`<a class="nav-item" href=${link(path)} aria-current=${current ? 'page' : undefined}>
    <${Icon} name=${current && iconOn ? iconOn : icon} /><span>${label}</span>${count ? html`<span class="count">${count}</span>` : html`<span></span>`}</a>`;
}

// Une version plus récente est publiée : on le dit une fois, discrètement, dans la barre latérale.
// Sur le Mac, le bouton installe ; sur le téléphone, la mise à jour est celle du Mac, alors l'avis
// informe seulement. « Plus tard » le range pour cette version, sans le faire revenir à chaque écran.
function UpdateNotice() {
  const isCloud = getServerMode() === 'cloud';
  const upd = useApi(isCloud ? null : '/api/update');
  const [seen, setSeen] = useState(() => { try { return localStorage.getItem('updateSeen') || ''; } catch { return ''; } });
  const [busy, setBusy] = useState(false);
  // L'avis ne doit pas attendre un rechargement : au retour sur l'app et toutes les trente
  // minutes, il redemande l'état. `useApi` garde les données précédentes pendant la requête,
  // donc rien ne clignote.
  const reload = upd.reload;
  useEffect(() => {
    if (isCloud) return undefined;
    const refresh = () => reload();
    const timer = setInterval(refresh, 30 * 60 * 1000);
    const onVisible = () => { if (document.visibilityState === 'visible') refresh(); };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', refresh);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', refresh);
    };
  }, [reload, isCloud]);
  const data = upd.data || {};
  const latest = data.latest || '';
  if (!data.available || !latest || seen === latest) return null;
  const installable = !!window.melosNative;
  const later = () => { setSeen(latest); try { localStorage.setItem('updateSeen', latest); } catch { /* stockage plein */ } };
  const install = async () => {
    setBusy(true);
    try {
      await api.post('/api/update/install');
      toast('Mise à jour installée, relance Melos');
      later();
    } catch (err) {
      toast(err && err.message ? err.message : 'Mise à jour impossible', { kind: 'error' });
    } finally { setBusy(false); }
  };
  return html`<div class="side-update">
    <div class="side-update-text">
      <span class="side-update-version">${latest}</span>
      <span class="side-update-what">${installable ? 'disponible' : 't’attend sur le Mac'}</span>
    </div>
    <div class="side-update-acts">
      ${installable && html`<button class="side-update-go" disabled=${busy} onClick=${install}>${busy ? 'Installation…' : 'Installer'}</button>`}
      <button class="side-update-later" onClick=${later}>Plus tard</button>
    </div>
  </div>`;
}

function Sidebar({ route }) {
  // Le compte de la Corbeille : une requête légère, relue quand la bibliothèque change.
  const trash = useApi('/api/trash');
  const playlists = useStore(ui, (s) => s.playlists);
  const dl = useStore(ui, (s) => s.downloads);
  const ctx = useStore(playerStore, (s) => s.context);
  const is = (...names) => names.includes(route.name);
  // H4 : un titre se dépose sur une playlist de la barre latérale. Pendant le geste, la playlist
  // survolée s’allume ; le lâcher ajoute par la route d’ajout ordinaire, qui dit le résultat et
  // rafraîchit la liste ouverte (page ou panneau). Lâché ailleurs, rien ne se passe.
  const [overId, setOverId] = useState(null);
  useEffect(() => {
    const clear = () => setOverId(null);
    document.addEventListener('dragend', clear);
    document.addEventListener('drop', clear);
    return () => { document.removeEventListener('dragend', clear); document.removeEventListener('drop', clear); };
  }, []);
  const carriesTrack = (e) => !!e.dataTransfer && [...e.dataTransfer.types].includes(TRACK_TYPE);
  const over = (e, p) => {
    if (!carriesTrack(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
    if (overId !== p.id) setOverId(p.id);
  };
  const leave = (e, p) => {
    if (e.currentTarget.contains(e.relatedTarget)) return;
    if (overId === p.id) setOverId(null);
  };
  const drop = async (e, p) => {
    if (!carriesTrack(e)) return;
    e.preventDefault();
    e.stopPropagation();
    let trackId = null;
    try { trackId = Number(JSON.parse(e.dataTransfer.getData(TRACK_TYPE)).id); } catch { /* données illisibles */ }
    setOverId(null);
    endDrag();
    if (trackId) await addToPlaylist(p.id, [trackId], p.name);
  };
  return html`<aside class="sidebar" aria-label="Navigation">
    <div class="side-head">
      <a class="wordmark" href=${link('/')}><${Logo} />Melos</a>
      <${HistoryArrows} />
    </div>
    <nav>
      <${NavItem} path="/" icon="home-line" label="Accueil" current=${is('home', 'mix')} />
      <${NavItem} path="/recherche" icon="search" label="Recherche" current=${is('search')} />
      <${NavItem} path="/bibliotheque" icon="heart" iconOn="heart-fill" label="Bibliothèque" current=${is('library', 'album', 'deezerAlbum', 'artist')} />
    </nav>
    <div class="lists">
      <h3>Playlists et mix <button class="icon-btn side-add" aria-label="Créer une playlist ou un mix" aria-haspopup="menu" onClick=${openCreate}><${Icon} name="plus" /></button></h3>
      ${playlists.filter((p) => p.kind === 'imports').map((p) => html`<a class=${'pl-item' + (ctx && ctx.type === 'playlist' && ctx.id === p.id ? ' playing' : '')} href=${link('/playlist/' + p.id)}
          aria-current=${route.name === 'playlist' && String(route.params.id) === String(p.id) ? 'page' : undefined}>
        <${Artwork} image=${p.image} covers=${p.covers} name=${p.name} /><span class="ellipsis">${p.name}</span></a>`)}
      ${playlists.filter((p) => p.kind === 'user').map((p) => html`<a class=${'pl-item' + (ctx && ctx.type === 'playlist' && ctx.id === p.id ? ' playing' : '') + (overId === p.id ? ' drop-over' : '')} href=${link('/playlist/' + p.id)}
          aria-current=${route.name === 'playlist' && String(route.params.id) === String(p.id) ? 'page' : undefined}
          onDragEnter=${(e) => over(e, p)} onDragOver=${(e) => over(e, p)} onDragLeave=${(e) => leave(e, p)} onDrop=${(e) => drop(e, p)}>
        <${Artwork} image=${p.image} covers=${p.covers} name=${p.name} /><span class="ellipsis">${p.name}</span></a>`)}
      ${!playlists.some((p) => p.kind === 'user' || p.kind === 'imports') && html`<p class="muted side-empty">Aucune playlist pour l’instant.</p>`}
    </div>
    <div class="foot">
      <${UpdateNotice} />
      <${NavItem} path="/telechargements" icon="inbox" label="Téléchargements" current=${is('downloads')} count=${(dl.active || 0) + (dl.choice || 0)} />
      <${NavItem} path="/corbeille" icon="trash" label="Corbeille" current=${is('trash')} count=${(trash.data && trash.data.count) || 0} />
      <${NavItem} path="/reglages" icon="settings" label="Réglages" current=${is('settings', 'backup', 'files')} />
    </div>
  </aside>`;
}

function Toasts() {
  const toasts = useStore(ui, (s) => s.toasts);
  return html`<div class="toasts" aria-live="polite">${toasts.map((t) => html`<div class=${'toast ' + (t.kind === 'error' ? 'error' : '')} key=${t.id} role=${t.kind === 'error' ? 'alert' : 'status'}>
    <span>${t.text}</span>${t.action && html`<button onClick=${() => { dismissToast(t.id); t.action.run(); }}>${t.action.label}</button>`}
    ${t.onClose && html`<button class="toast-close" aria-label="Fermer" onClick=${() => { dismissToast(t.id); t.onClose(); }}><${Icon} name="close" /></button>`}</div>`)}</div>`;
}

// Sans le Mac, la musique mise sur l’appareil se joue toujours : le bandeau le dit, sans alarme.
function ServerBanner() {
  const down = useStore(ui, (s) => s.serverDown);
  const kept = useStore(offlineStore, (s) => Object.keys(s.tracks).length > 0);
  const route = useStore(ui, (s) => s.route.name);
  if (!down) return null;
  if (kept) {
    const d = device();
    return html`<div class="notice mt-4" role="status"><${Icon} name="phone" />
      <div>Le Mac ne répond pas. La musique ${d.to} se joue quand même.</div>
      ${route !== 'device' ? html`<a class="btn btn-sm btn-ghost" href=${link('/appareil')}>Voir</a>` : html`<span></span>`}</div>`;
  }
  return html`<div class="notice error mt-4" role="alert"><${Icon} name="warning" />
    <div>${OFFLINE_MESSAGE}</div><span></span></div>`;
}

// La lecture devait repartir seule au retour du Mac et le navigateur a voulu un geste : une ligne
// d’état, qui part dès que le son revient (forme de D7 : ce qui s’est arrêté, et le geste).
function PlaybackHalt() {
  // Le titre est déjà dans le lecteur : la ligne ne dit que l’arrêt et le geste.
  const halted = useStore(playerStore, (s) => s.halted && s.index >= 0);
  if (!halted) return null;
  return html`<div class="notice warn mt-4 playback-halt" role="status"><${Icon} name="warning" />
    <div>Lecture interrompue</div>
    <button class="btn btn-sm btn-primary" onClick=${() => player.play()}><${Icon} name="play" />Reprendre</button></div>`;
}

function App() {
  const auth = useStore(authStore);
  const route = useStore(ui, (s) => s.route);
  const hasPlayer = useStore(playerStore, (s) => s.queue.length > 0 || !!s.pending);
  const panel = useStore(panelStore, (s) => s.kind);
  if (!auth.checked) {
    return html`<div class="auth-gate" aria-busy="true"></div>`;
  }
  if (auth.mode === 'cloud' && !auth.authenticated) {
    return html`<${LoginScreen} hasPasskeys=${auth.hasPasskeys} onAuthenticated=${() => bootAuthenticated()} />`;
  }
  const View = VIEWS[route.name] || HomeView;
  return html`<div class=${'app' + (panel ? ' panel-open' : '')}>
    <${Sidebar} route=${route} />
    <main class=${'main' + (hasPlayer ? '' : ' no-player')} id="main">
      <${NavBar} />
      <${ServerBanner} />
      <${PlaybackHalt} />
      <div class="view" key=${route.path}><${View} params=${route.params} query=${route.query} /></div>
    </main>
    <${Panel} />
    <${MiniPlayer} />
    <${TabBar} route=${route} />
    <${PlayerBar} />
    <${PlayerSheet} />
    <${SheetHost} />
    <${Toasts} />
  </div>`;
}

// ------------------------------------------------------------------ téléchargements en arrière-plan
let lastActiveIds = new Set();
let dlTimer = null;
async function pollDownloads() {
  clearTimeout(dlTimer);
  if (authStore.get().mode === 'cloud' && !authStore.get().authenticated) return;
  const isCloud = getServerMode() === 'cloud';
  let wait = isCloud ? 60000 : 20000;
  try {
    const data = await api.get('/api/downloads?scope=active');
    const ids = new Set(data.items.filter((d) => d.status !== 'choice').map((d) => d.id));
    const finished = [...lastActiveIds].some((id) => !ids.has(id));
    lastActiveIds = ids;
    ui.set({ downloads: { items: data.items, active: data.active, choice: data.choice, errors: data.errors } });
    if (finished) { bumpLibrary(); refreshPlaylists(); }
    if (isCloud && data.active === 0 && ui.get().route.name !== 'downloads') {
      dlTimer = null;
      return;
    }
    wait = data.active > 0 ? (isCloud ? 5000 : 2500) : (ui.get().route.name === 'downloads' ? 4000 : 20000);
  } catch (err) {
    // Le lien est tenu par api.js : ici, on ne fait que réessayer un peu plus tôt.
    if (err && err.code === 'offline') wait = 5000;
    else if (err && err.status === 401) return;
  }
  dlTimer = setTimeout(pollDownloads, wait);
}
export function kickDownloads() { clearTimeout(dlTimer); dlTimer = setTimeout(pollDownloads, 400); }
window.addEventListener('melos:downloads', kickDownloads);
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') { kickDownloads(); showNotices(); } });

// ------------------------------------------------------------------ le Mac qui se tait
// Rien à recharger, rien à réessayer à la main : le bandeau se pose quand le Mac ne répond plus,
// la page en erreur relit ses données et la lecture repart au même endroit quand il revient.
let wasDown = false;
let interrupted = null;   // { id, position } : le morceau arrêté par la coupure

async function suspendPlayback() {
  const track = player.current();
  if (!track || audio.paused || interrupted) return;
  // Le morceau est entier sur l’appareil (gardé, ou récupéré au démarrage de sa lecture) : la
  // coupure ne s’entend pas, la lecture continue.
  if (await isLocal(track.id)) return;
  if (audio.paused || interrupted || !player.current() || player.current().id !== track.id) return;
  interrupted = { id: track.id, position: audio.currentTime || playerStore.get().position || 0 };
  // Pause plutôt que de laisser le tampon finir : le morceau ne sera pas sauté, ni la file perdue.
  player.pause();
}

function resumePlayback() {
  // Le morceau avait fini pendant la coupure et le suivant attendait le Mac : il part.
  if (player.resumeHeld()) { interrupted = null; return; }
  const stopped = interrupted;
  interrupted = null;
  if (!stopped || playerStore.get().playing) return;
  const track = playerStore.get().queue.find((t) => t.id === stopped.id);
  // La file a pu bouger pendant la coupure (un geste, un enchaînement) : on ne reprend que si le
  // morceau arrêté est toujours celui qui tient la place.
  const current = player.current();
  if (!track || !track.stream || !current || current.id !== stopped.id) return;
  const position = Math.max(0, stopped.position);
  audio.addEventListener('loadedmetadata', () => {
    try { audio.currentTime = position; } catch { /* le flux reprendra au début */ }
    // Une reprise sans geste peut être refusée (Safari sur l’iPhone) : l’écran le dit alors.
    audio.play().catch((err) => { if (err && err.name === 'NotAllowedError') player.markHalted(); });
  }, { once: true });
  audio.src = track.stream;
  audio.load();
}

connection.subscribe(({ reachable }) => {
  ui.set({ serverDown: !reachable });
  // Les pages qui savent se lire sur l’appareil passent à ce qu’il garde, sans attendre un geste.
  if (!reachable) { wasDown = true; suspendPlayback(); bumpLibrary(); return; }
  if (!wasDown) return;
  wasDown = false;
  resumePlayback();
  bumpLibrary();          // les vues restées sur une erreur relisent leurs données
  refreshPlaylists();
  kickDownloads();
  showNotices();          // un Mac qui a redémarré a peut-être coupé un import
  toast('Le Mac répond de nouveau.', { duration: 2600 });
});

// Un flux qui cale est le premier signe d’une coupure : on demande tout de suite si le Mac est là.
audio.addEventListener('waiting', () => { if (!playerStore.get().pending) connection.check(); });

// ------------------------------------------------------------------ démarrage
function registerServiceWorker() {
  const dev = new URLSearchParams(location.search).has('dev');
  if (!('serviceWorker' in navigator) || !window.isSecureContext || dev) return;
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}

// Une mise à jour remplace le serveur sous la coquille déjà chargée : sans ce contrôle, l’application
// garde les anciens écrans jusqu’à un redémarrage complet, et les nouveautés semblent absentes.
async function reloadOnceAfterUpdate() {
  try {
    const { version } = await api.get('/api/health');
    const seen = localStorage.getItem('melos-version');
    localStorage.setItem('melos-version', version || '');
    if (seen && version && seen !== version) {
      if (!sessionStorage.getItem('melos-reloaded')) {
        sessionStorage.setItem('melos-reloaded', version);
        location.reload();
      }
    }
  } catch { /* serveur muet : rien à comparer */ }
}

// Les notices du serveur (une migration qui retire quelque chose, par exemple) se disent une fois :
// chaque message s’affiche avec la durée des messages longs, puis s’efface côté serveur. Un travail
// interrompu par un redémarrage attend un geste, « Relancer » ou la croix (jobs.js).
let noticesTimer = null;
const shownNotices = new Set();   // deux lectures rapprochées (démarrage, retour au premier plan)
async function showNotices() {
  clearTimeout(noticesTimer);
  try {
    const notices = (await api.get('/api/notices')).notices || [];
    const jobs = notices.some(isJobNotice) ? (await api.get('/api/jobs')).jobs || {} : {};
    for (const notice of notices) {
      if (isJobNotice(notice)) { showJobNotice(notice, jobs); continue; }
      if (shownNotices.has(notice.id)) continue;
      shownNotices.add(notice.id);
      toast(notice.message, { duration: notice.message.length > 80 ? 9000 : 5000 });
      await api.del('/api/notices/' + encodeURIComponent(notice.id));
    }
  } catch { /* serveur muet au démarrage : la notice reste due, on réessaie */ noticesTimer = setTimeout(showNotices, 15000); }
}

if (window.melosNative && window.melosNative.platform === 'macos') document.documentElement.classList.add('in-mac-app');
// C2 : un dossier ou des fichiers lâchés sur la fenêtre de l’app Mac s’importent (la coque passe les chemins).
if (window.melosNative) window.melosNative.onDrop = importDropped;
if (window.melosNative) {
  window.melosNative._onCloudPush = (state, msg) => {
    if (!msg) return;
    if (state === 'error') { toast(msg, { kind: 'error' }); return; }
    toast(msg);
    if (state === 'done') bumpLibrary();
  };
}

// ⌘[ et ⌘] : reculer et avancer, comme dans Safari et le Finder.
document.addEventListener('keydown', (e) => {
  if (!(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey) return;
  const t = e.target;
  if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
  if (e.key === '[') { e.preventDefault(); window.history.back(); }
  else if (e.key === ']') { e.preventDefault(); forwardHistory(); }
});

let booted = false;
function bootAuthenticated() {
  if (!booted) booted = true;
  initOffline();
  reloadOnceAfterUpdate();
  refreshPlaylists();
  player.restore();
  pollDownloads();
  if (getServerMode() !== 'cloud') showNotices();
  bumpLibrary();
}

startRouter();
render(html`<${App} />`, document.getElementById('app'));
registerServiceWorker();
checkAuth().then((auth) => {
  if (auth.mode !== 'cloud' || auth.authenticated) {
    bootAuthenticated();
  }
});
