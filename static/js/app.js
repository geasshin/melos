// Coque de l’app : navigation (barre latérale sur Mac, onglets sur iPhone), vues, lecteur, feuilles, toasts.
import { html, render } from './h.js';
import { Icon } from './icons.js';
import { HistoryArrows, NavBar, useApi } from './ui.js';
import { api } from './api.js';
import { ui, useStore, bumpLibrary, openSheet } from './store.js';
import { startRouter, link, forward as forwardHistory } from './router.js';
import * as player from './player.js';
import { playerStore } from './player.js';
import { refreshPlaylists } from './actions.js';
import { Cover } from './ui.js';
import { SheetHost } from './sheets.js';
import { MiniPlayer, PlayerBar, PlayerSheet } from './playerui.js';

import { HomeView } from './views/home.js';
import { SearchView } from './views/search.js';
import { LibraryView } from './views/library.js';
import { AlbumView } from './views/album.js';
import { ArtistView } from './views/artist.js';
import { DeezerAlbumView } from './views/deezer-album.js';
import { PlaylistView } from './views/playlist.js';
import { MixView } from './views/mix.js';
import { LikedView } from './views/liked.js';
import { RadarView } from './views/radar.js';
import { DownloadsView } from './views/downloads.js';
import { SettingsView } from './views/settings.js';
import { SpotifyView } from './views/spotify.js';
import { RecapView } from './views/recap.js';
import { QueueView } from './views/queue.js';
import { HistoryView } from './views/history.js';
import { SmartListView, SmartView, SmartEditView } from './views/smart.js';
import { BackupView, MaintenanceGroup } from './views/backup.js';
import { FilesView } from './views/files.js';

// Feuille des écrans ajoutés au cinquième lot, chargée ici pour laisser index.html et melos.css intacts.
if (!document.querySelector('link[href="/css/views-extra.css"]')) {
  const sheet = document.createElement('link');
  sheet.rel = 'stylesheet';
  sheet.href = '/css/views-extra.css';
  document.head.appendChild(sheet);
}

const VIEWS = {
  home: HomeView, search: SearchView, library: LibraryView, album: AlbumView, deezerAlbum: DeezerAlbumView, artist: ArtistView, recap: RecapView,
  playlist: PlaylistView, mix: MixView, liked: LikedView, radar: RadarView, downloads: DownloadsView,
  settings: SettingsView, spotify: SpotifyView, queue: QueueView,
  history: HistoryView, smartList: SmartListView, smart: SmartView, smartEdit: SmartEditView, backup: BackupView, files: FilesView,
};

const TABS = [
  { name: 'home', path: '/', label: 'Accueil', icon: 'home-line', active: ['home', 'mix', 'radar', 'downloads', 'settings', 'queue', 'history', 'backup', 'files'] },
  { name: 'search', path: '/recherche', label: 'Recherche', icon: 'search', active: ['search'] },
  { name: 'library', path: '/bibliotheque', label: 'Bibliothèque', icon: 'library', active: ['library', 'album', 'deezerAlbum', 'artist', 'playlist', 'liked', 'spotify', 'smartList', 'smart', 'smartEdit'] },
];

function TabBar({ route }) {
  return html`<nav class="tabbar" style=${{ gridTemplateColumns: 'repeat(3, 1fr)' }} aria-label="Navigation">
    ${TABS.map((t) => html`<a class="tab" href=${link(t.path)} aria-current=${t.active.includes(route.name) ? 'page' : undefined}>
      <${Icon} name=${t.icon} />${t.label}</a>`)}
  </nav>`;
}

function NavItem({ path, icon, label, current, count }) {
  return html`<a class="nav-item" href=${link(path)} aria-current=${current ? 'page' : undefined}>
    <${Icon} name=${icon} /><span>${label}</span>${count ? html`<span class="count">${count}</span>` : html`<span></span>`}</a>`;
}

function Sidebar({ route }) {
  const playlists = useStore(ui, (s) => s.playlists);
  const smart = useApi('/api/smart-playlists', { watchLibrary: true });
  const rules = (smart.data && smart.data.items) || [];
  const dl = useStore(ui, (s) => s.downloads);
  const ctx = useStore(playerStore, (s) => s.context);
  const is = (...names) => names.includes(route.name);
  return html`<aside class="sidebar" aria-label="Navigation">
    <div class="side-head">
      <a class="wordmark" href=${link('/')}><span class="mark" aria-hidden="true"><i></i><i></i><i></i></span>Melos</a>
      <${HistoryArrows} />
    </div>
    <nav>
      <${NavItem} path="/" icon="home-line" label="Accueil" current=${is('home', 'mix')} />
      <${NavItem} path="/recherche" icon="search" label="Recherche" current=${is('search')} />
      <${NavItem} path="/bibliotheque" icon="library" label="Bibliothèque" current=${is('library', 'album', 'deezerAlbum', 'artist')} />
      <${NavItem} path="/radar" icon="radar" label="Radar" current=${is('radar')} />
    </nav>
    <div class="lists">
      <h3>Playlists <button class="icon-btn" style=${{ width: '28px', height: '28px' }} aria-label="Nouvelle playlist ou mix"
        onClick=${() => openSheet('menu', { title: 'Créer', items: [
          { icon: 'plus', label: 'Nouvelle playlist', onClick: () => setTimeout(() => openSheet('new-playlist', {}), 0) },
          { icon: 'wave', label: 'Nouveau mix d’artistes', onClick: () => setTimeout(() => openSheet('new-custom-mix', {}), 0) },
        ] })}><${Icon} name="plus" /></button></h3>
      ${playlists.filter((p) => p.kind === 'user').map((p) => html`<a class=${'pl-item' + (ctx && ctx.type === 'playlist' && ctx.id === p.id ? ' playing' : '')} href=${link('/playlist/' + p.id)}
          aria-current=${route.name === 'playlist' && String(route.params.id) === String(p.id) ? 'page' : undefined}>
        <${Cover} src=${p.covers && p.covers[0]} title=${p.name} /><span class="ellipsis">${p.name}</span></a>`)}
      ${rules.map((p) => html`<a class="pl-item" href=${link('/regles/' + p.id)} key=${'r' + p.id}
          aria-current=${route.name === 'smart' && String(route.params.id) === String(p.id) ? 'page' : undefined}>
        <${Cover} title=${p.name} seed=${p.name} /><span class="ellipsis">${p.name}</span></a>`)}
      ${!playlists.some((p) => p.kind === 'user') && !rules.length && html`<p class="muted" style=${{ fontSize: '13px', padding: '0 10px', lineHeight: 1.45 }}>Aucune playlist. Crée-en une, ou importe une playlist Spotify.</p>`}
    </div>
    <div class="foot">
      <${NavItem} path="/telechargements" icon="download" label="Téléchargements" current=${is('downloads')} count=${(dl.active || 0) + (dl.choice || 0)} />
      <${NavItem} path="/import-spotify" icon="spotify" label="Importer de Spotify" current=${is('spotify')} />
      <${NavItem} path="/reglages" icon="settings" label="Réglages" current=${is('settings', 'backup', 'files')} />
    </div>
  </aside>`;
}

function Toasts() {
  const toasts = useStore(ui, (s) => s.toasts);
  return html`<div class="toasts" aria-live="polite">${toasts.map((t) => html`<div class=${'toast ' + (t.kind === 'error' ? 'error' : '')} key=${t.id} role=${t.kind === 'error' ? 'alert' : 'status'}>
    <span>${t.text}</span>${t.action && html`<button onClick=${() => { t.action.run(); ui.set((s) => ({ toasts: s.toasts.filter((x) => x.id !== t.id) })); }}>${t.action.label}</button>`}</div>`)}</div>`;
}

function ServerBanner() {
  const down = useStore(ui, (s) => s.serverDown);
  if (!down) return null;
  return html`<div class="notice error" role="alert" style=${{ marginTop: '8px' }}><${Icon} name="warning" />
    <div>Le Mac ne répond pas. Vérifie qu’il est allumé, que Melos tourne, et que ce téléphone est sur le même réseau (ou sur Tailscale).</div><span></span></div>`;
}

function App() {
  const route = useStore(ui, (s) => s.route);
  const hasPlayer = useStore(playerStore, (s) => s.queue.length > 0 || !!s.pending);
  const View = VIEWS[route.name] || HomeView;
  return html`<div class="app">
    <${Sidebar} route=${route} />
    <main class=${'main' + (hasPlayer ? '' : ' no-player')} id="main">
      <${NavBar} />
      <${ServerBanner} />
      <div class="view" key=${route.path}><${View} params=${route.params} query=${route.query} />${route.name === 'settings' && html`<${MaintenanceGroup} />`}</div>
    </main>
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
  let wait = 20000;
  try {
    const data = await api.get('/api/downloads?scope=active');
    const ids = new Set(data.items.filter((d) => d.status !== 'choice').map((d) => d.id));
    const finished = [...lastActiveIds].some((id) => !ids.has(id));
    lastActiveIds = ids;
    ui.set({ downloads: { items: data.items, active: data.active, choice: data.choice, errors: data.errors }, serverDown: false });
    if (finished) { bumpLibrary(); refreshPlaylists(); }
    wait = data.active > 0 ? 2500 : (ui.get().route.name === 'downloads' ? 4000 : 20000);
  } catch (err) {
    if (err && err.code === 'offline') { ui.set({ serverDown: true }); wait = 5000; }
  }
  dlTimer = setTimeout(pollDownloads, wait);
}
export function kickDownloads() { clearTimeout(dlTimer); dlTimer = setTimeout(pollDownloads, 400); }
window.addEventListener('melos:downloads', kickDownloads);
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') kickDownloads(); });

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

if (window.melosNative && window.melosNative.platform === 'macos') document.documentElement.classList.add('in-mac-app');

// ⌘[ et ⌘] : reculer et avancer, comme dans Safari et le Finder.
document.addEventListener('keydown', (e) => {
  if (!(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey) return;
  const t = e.target;
  if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
  if (e.key === '[') { e.preventDefault(); window.history.back(); }
  else if (e.key === ']') { e.preventDefault(); forwardHistory(); }
});

startRouter();
render(html`<${App} />`, document.getElementById('app'));
reloadOnceAfterUpdate();
refreshPlaylists();
player.restore();
pollDownloads();
registerServiceWorker();

