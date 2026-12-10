// Bibliothèque : titres, albums, artistes, playlists ; tri ; import d’un dossier.
import { html, useState, useEffect, useCallback } from '../h.js';
import { Icon } from '../icons.js';
import { api, qs } from '../api.js';
import { ui, useStore, openSheet, closeSheet, toast, toastError, bumpLibrary } from '../store.js';
import { useApi, Cover, Artwork, TrackList, TrackRow, Tile, Loader, ErrorNotice, Empty, useInfinite } from '../ui.js';
import * as actions from '../actions.js';
import * as player from '../player.js';
import { link, navigate } from '../router.js';
import { plural } from '../fmt.js';
import { initOffline, localTracks, localAlbums, localArtists, localPlaylists, supported as offlineSupported, device } from '../offline.js';

const TABS = [['titres', 'Titres'], ['albums', 'Albums'], ['artistes', 'Artistes'], ['playlists', 'Playlists']];
// Le premier choix de chaque liste est celui qui s’applique à l’ouverture : ce qui vient d’arriver
// d’abord, le classement alphabétique à un geste (décision d’Aurélien, 10 décembre 2026).
const SORTS = {
  titres: [['added', 'Ajout récent'], ['title', 'Titre'], ['artist', 'Artiste'], ['album', 'Album'], ['plays', 'Écoutes']],
  albums: [['added', 'Ajout récent'], ['title', 'Titre'], ['artist', 'Artiste'], ['year', 'Année']],
  artistes: [['added', 'Ajout récent'], ['name', 'Nom'], ['tracks', 'Titres']],
  playlists: [['added', 'Ajout récent'], ['name', 'Nom']],
};
const defaultSort = (tab) => (SORTS[tab] ? SORTS[tab][0][0] : 'title');
const PAGE = 150;

// Le tri n’occupe plus une seconde rangée : un bouton compact à droite des onglets ouvre la liste.
function SortButton({ tab, sort, setSort }) {
  const opts = SORTS[tab];
  if (!opts) return null;
  const current = (opts.find(([k]) => k === sort) || opts[0])[1];
  const open = () => openSheet('custom', { label: 'Trier', render: () => html`<h2>Trier par</h2>
    <div class="menu">${opts.map(([k, label]) => html`<button aria-pressed=${sort === k ? 'true' : 'false'}
      onClick=${() => { setSort(k); closeSheet(); }}>
      ${sort === k ? html`<${Icon} name="check" />` : html`<span></span>`}<span>${label}</span></button>`)}</div>` });
  return html`<button class="sort-btn" onClick=${open} aria-label=${'Trier : ' + current} title=${'Trier : ' + current}>
    <${Icon} name="sort" /><span class="hide-mobile">${current}</span></button>`;
}

function Tracks({ sort, addTo = null, artist = null }) {
  // En mode ajout, les titres déjà présents dans la playlist arrivent cochés.
  const [added, setAdded] = useState(() => new Set((addTo && addTo.present) || []));
  const version = useStore(ui, (s) => s.libraryVersion);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const order = sort === 'added' || sort === 'plays' ? 'desc' : 'asc';
  const loadPage = useCallback(async (offset) => {
    setBusy(true);
    try {
      const res = await api.get('/api/tracks' + qs({ sort, order, limit: PAGE, offset, artist }));
      setItems((prev) => (offset === 0 ? res.items : [...prev, ...res.items]));
      setTotal(res.total);
      setError(null);
    } catch (err) {
      // Sans le Mac, la bibliothèque est ce que l’appareil garde.
      const local = err && err.code === 'offline' && !addTo ? (await initOffline(), localTracks({ sort, artist })) : null;
      if (local && local.length) { setItems(local); setTotal(local.length); setError(null); }
      else if (local && offlineSupported()) setError({ code: 'not_on_device' });
      else setError(err);
    }
    setBusy(false);
  }, [sort, order, artist]);
  useEffect(() => { loadPage(0); }, [loadPage, version]);
  const more = useCallback(() => { if (!busy && total !== null && items.length < total) loadPage(items.length); }, [busy, total, items.length, loadPage]);
  const sentinel = useInfinite(more, total !== null && items.length < total);
  if (error && !items.length) return html`<${ErrorNotice} error=${error} retry=${() => loadPage(0)} />`;
  if (total === null) return html`<${Loader} />`;
  if (!total) return artist ? html`<p class="hint pad">Aucun titre de cet artiste dans ta bibliothèque.</p>` : null;
  const context = { type: 'library', name: 'Bibliothèque' };
  if (addTo) {
    // La coche suffit comme confirmation : pas de notification qui recouvrirait l’en-tête.
    // Retoucher une coche retire le titre, pour corriger un appui de trop.
    const toggle = async (t) => {
      if (added.has(t.id)) {
        try {
          await api.del(`/api/playlists/${addTo.id}/tracks/${t.id}`);
          setAdded((prev) => { const next = new Set(prev); next.delete(t.id); return next; });
        } catch (err) { toastError(err); }
        return;
      }
      const res = await actions.addToPlaylist(addTo.id, [t], addTo.name, { quiet: true });
      if (res) setAdded((prev) => new Set(prev).add(t.id));
    };
    return html`<div>
      <div class="section add-banner">
        <p class="muted">Vers <strong>${addTo.name}</strong>${added.size ? html` · <span class="count">${plural(added.size, 'titre', 'titres')}</span>` : ''}</p>
        <a class="btn btn-sm btn-primary" href=${link('/playlist/' + addTo.id)}>Terminé</a>
      </div>
      <div class="tracks">${items.map((t, i) => html`<${TrackRow} key=${t.id} track=${t} list=${items} index=${i} context=${context}
        trailing=${html`<button class=${'icon-btn add-one' + (added.has(t.id) ? ' done' : '')} aria-pressed=${added.has(t.id) ? 'true' : 'false'}
          aria-label=${added.has(t.id) ? `Retirer ${t.title} de ${addTo.name}` : `Ajouter ${t.title} à ${addTo.name}`}
          onClick=${(e) => { e.stopPropagation(); toggle(t); }}><${Icon} name=${added.has(t.id) ? 'check' : 'plus'} /></button>`} />`)}</div>
      <div ref=${sentinel} class="sentinel"></div>
    </div>`;
  }
  return html`<div>
    <div class="tracks-bar">
      <button class="btn btn-sm btn-primary" onClick=${() => player.playList(items, 0, context)}><${Icon} name="play" />Tout lire</button>
      <button class="btn btn-sm btn-secondary" onClick=${() => player.playShuffled(items, context)}><${Icon} name="shuffle" />Aléatoire</button>
      <span class="muted count">${plural(total, 'titre', 'titres')}</span>
    </div>
    <${TrackList} tracks=${items} context=${context} />
    <div ref=${sentinel} class="sentinel"></div>
    ${busy && items.length > 0 && html`<${Loader} />`}
  </div>`;
}

function Albums({ sort }) {
  const { data, error, loading, reload } = useApi('/api/albums' + qs({ sort }), { offline: () => nonEmpty(localAlbums()) });
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  return html`<div class="section"><div class="grid">${data.items.map((a) => html`<${Tile} key=${a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title}
    subtitle=${a.artist + (a.year ? ' · ' + a.year : '')} onPlay=${async () => { const d = await api.get('/api/albums/' + a.id); player.playList(d.tracks, 0, { type: 'album', id: a.id, name: a.title }); }} />`)}</div></div>`;
}

const nonEmpty = (d) => (d && d.items && d.items.length ? d : null);

function artistSubtitle(a) {
  const count = a.track_count ? plural(a.track_count, 'titre', 'titres') : 'Aucun titre';
  if (!a.liked) return count;
  return html`<span class="lib-heart tile-heart" role="img" aria-label="Aimé"><${Icon} name="heart-fill" /></span>${count}`;
}

function Artists({ sort }) {
  const { data, error, loading, reload } = useApi('/api/artists' + qs({ sort }), { offline: () => nonEmpty(localArtists()) });
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  // Sans le Mac, la page d’un artiste ne s’ouvre pas : ses titres gardés, si.
  // Un artiste aimé porte le petit cœur, et il est là même sans aucun titre (le Radar le surveille).
  return html`<div class="section"><div class="grid">${data.items.map((a) => html`<${Tile} key=${a.id} artist round href=${link(a.local ? '/bibliotheque?artiste=' + a.id : '/artiste/' + a.id)}
    cover=${a.image || a.cover} title=${a.name} subtitle=${artistSubtitle(a)} />`)}</div></div>`;
}

function Playlists({ sort }) {
  const { data, error, loading, reload } = useApi('/api/playlists', { offline: () => nonEmpty(localPlaylists()) });
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  // Les listes système (« Importés », Radar) gardent leur place, dans l’ordre du serveur ; les
  // playlists à soi se rangent au choix : date de création, ou nom.
  const system = data.items.filter((p) => p.kind !== 'user');
  const mine = data.items.filter((p) => p.kind === 'user');
  const sorted = sort === 'name'
    ? [...mine].sort((a, b) => a.name.localeCompare(b.name, 'fr'))
    : [...mine].sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
  const items = [...system, ...sorted];
  // Sur iPhone, créer et importer passent par le + de la rangée d’onglets : la barre n’y paraît pas.
  return html`<div class="section">
    <div class="section-actions hide-mobile">
      <button class="btn btn-sm btn-primary hide-mobile" onClick=${() => openSheet('new-playlist', {})}><${Icon} name="plus" />Nouvelle playlist</button>
      <a class="btn btn-sm btn-secondary hide-mobile" href=${link('/import-spotify')}><${Icon} name="spotify" />Importer de Spotify</a>
    </div>
    <div class="grid">${items.map((p) => html`<${Tile} key=${p.id} href=${link('/playlist/' + p.id)} title=${p.name}
      art=${html`<${Artwork} image=${p.image} covers=${p.covers} name=${p.name} />`} subtitle=${plural(p.track_count, 'titre', 'titres')} />`)}</div></div>`;
}

// ------------------------------------------------------------------ import d’un dossier
function ImportJob({ job }) {
  if (!job) return null;
  const running = job.status === 'running';
  return html`<div class="list flush"><div class="li col">
    <div class="t">${running ? 'Import en cours…' : job.status === 'done' ? 'Import terminé' : 'Import interrompu'}</div>
    <div class="path">${job.path}</div>
    <dl class="kv mt-4">
      <dt>Fichiers lus</dt><dd>${job.scanned || 0}</dd>
      <dt>Ajoutés</dt><dd>${job.imported || 0}</dd>
      <dt>Mis à jour</dt><dd>${job.updated || 0}</dd>
      <dt>Inchangés</dt><dd>${job.unchanged || 0}</dd>
      ${job.matched ? html`<dt>Albums reconnus</dt><dd>${job.matched}</dd>` : ''}
      <dt>Formats non lus par l’iPhone</dt><dd>${job.skipped_unsupported || 0}</dd>
      ${job.errors && job.errors.length ? html`<dt>Erreurs</dt><dd>${job.errors.length}</dd>` : ''}
    </dl>
    ${running && job.current && html`<div class="hint ellipsis mt-3">${job.current}</div>`}
  </div></div>`;
}

// J1 : un seul geste pour faire entrer de la musique. On parcourt le Mac ; sans sélection, le bouton
// importe le dossier ouvert (sous-dossiers compris) ; des fichiers touchés, il importe ceux-là, d’où
// qu’ils viennent. Dans les deux cas un seul travail côté serveur, et les mêmes règles. `drop` porte
// les chemins lâchés sur la fenêtre de l’app Mac (C2) : l’import part dès l’ouverture.
function ImportSheet({ drop = null }) {
  const [path, setPath] = useState('');
  const [dir, setDir] = useState(null);
  const [picked, setPicked] = useState([]);
  const [job, setJob] = useState(null);
  const [error, setError] = useState(null);
  const browse = async (p) => {
    try { const d = await api.get('/api/fs' + qs({ path: p })); setDir(d); setPath(d.path); setError(null); }
    catch (err) { setError(err); }
  };
  useEffect(() => {
    api.get('/api/library/import').then((r) => { if (r.job && r.job.status === 'running') setJob(r.job); }).catch(() => {});
    if (!drop) browse('');
  }, []);
  useEffect(() => {
    if (!job || job.status !== 'running') return undefined;
    const t = setInterval(async () => {
      try {
        const r = await api.get('/api/library/import');
        setJob(r.job);
        if (r.job && r.job.status !== 'running') { bumpLibrary(); toast(`Import terminé : ${plural(r.job.imported || 0, 'titre ajouté', 'titres ajoutés')}`); }
      } catch { /* retry */ }
    }, 1000);
    return () => clearInterval(t);
  }, [job && job.status]);
  const start = async (body) => {
    try { const r = await api.post('/api/library/import', body); setPicked([]); setJob(r.job); }
    catch (err) { toastError(err); }
  };
  // Un nouveau dépôt sur une feuille déjà ouverte relance l’import : la liste change d’identité.
  useEffect(() => { if (drop) start(drop.length === 1 ? { path: drop[0] } : { paths: drop }); }, [drop]);
  const toggle = (file) => setPicked((p) => (p.includes(file) ? p.filter((x) => x !== file) : [...p, file]));
  const native = window.melosNative && window.melosNative.pickFolder;
  const files = picked.length;
  return html`<h2>Importer</h2>
    <div class="body">
      ${job ? html`<${ImportJob} job=${job} />
        ${job.status !== 'running' && html`<div class="actions-row"><button class="btn btn-secondary" onClick=${() => { setJob(null); browse(path); }}>Importer autre chose</button>
          <button class="btn btn-primary" onClick=${() => { closeSheet(); navigate('/bibliotheque'); }}>Voir la bibliothèque</button></div>`}`
      : html`
        <p>Les fichiers restent où ils sont : Melos ne les déplace ni ne les modifie.</p>
        ${native && html`<button class="btn btn-secondary" onClick=${async () => { const p = await window.melosNative.pickFolder(); if (p) start({ path: p }); }}><${Icon} name="folder" />Choisir un dossier sur le Mac…</button>`}
        <form class="form-row" onSubmit=${(e) => { e.preventDefault(); browse(path); }}>
          <input class="input" value=${path} onInput=${(e) => setPath(e.target.value)} placeholder="/Users/…/Musique" aria-label="Dossier ou fichier" autocapitalize="none" autocorrect="off" spellcheck=${false} />
          <button class="btn btn-ghost" type="submit">Ouvrir</button>
        </form>
        ${error && html`<p class="hint err">${error.message}</p>`}
        ${dir && html`<div class="folder-list">
          ${dir.parent && html`<button onClick=${() => browse(dir.parent)}><${Icon} name="chevron-left" /><span>Dossier parent</span><span></span></button>`}
          ${dir.entries.map((e) => (e.kind === 'file'
            ? html`<button key=${e.path} aria-pressed=${picked.includes(e.path) ? 'true' : 'false'} onClick=${() => toggle(e.path)}>
                <${Icon} name=${picked.includes(e.path) ? 'check-circle' : 'note'} /><span class="ellipsis">${e.name}</span><span></span></button>`
            : html`<button key=${e.path} onClick=${() => browse(e.path)}><${Icon} name="folder" /><span class="ellipsis">${e.name}</span>
                <span class="muted count">${e.audio_files ? plural(e.audio_files, 'fichier', 'fichiers') : ''}</span></button>`))}
          ${!dir.entries.length && html`<p class="hint empty-line">Aucun fichier audio ni sous-dossier.</p>`}
        </div>`}
        <div class="actions-row">
          ${files ? html`<button class="btn btn-secondary" onClick=${() => setPicked([])}>Désélectionner</button>`
            : html`<button class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>`}
          <button class="btn btn-primary" disabled=${!path && !files} onClick=${() => (files ? start({ paths: picked }) : start({ path }))}>
            ${files ? (files > 1 ? `Importer ${files} fichiers` : 'Importer ce fichier') : 'Importer ce dossier'}</button>
        </div>`}
    </div>`;
}

export function openImport() { openSheet('custom', { label: 'Importer', render: () => html`<${ImportSheet} />` }); }

// C2 : des chemins lâchés sur la fenêtre de l’app Mac (`melosNative.onDrop`, desktop/MelosApp.swift).
// Le dépôt est la commande : la bibliothèque s’affiche, d’où qu’on soit, et la feuille d’import s’ouvre
// sur l’import déjà parti, suivi comme depuis la feuille. Rendu à la coque : 'started' ou 'refused'.
export function importDropped(paths) {
  const list = [...new Set((Array.isArray(paths) ? paths : []).filter((p) => typeof p === 'string' && p.startsWith('/')))];
  if (!list.length) return 'refused';
  const route = ui.get().route;
  if (!route || route.name !== 'library' || route.query.has('ajouter')) navigate('/bibliotheque');
  else ui.set({ playerOpen: false });
  openSheet('custom', { label: 'Importer', render: () => html`<${ImportSheet} drop=${list} />` });
  return 'started';
}

// Le filtre par artiste : une puce dans la barre, qu’un clic retire.
function ArtistChip({ id }) {
  const { data } = useApi('/api/artists/' + id, { watchLibrary: false });
  const name = data && data.artist ? data.artist.name : '…';
  return html`<button class="chip-btn filter-chip" aria-pressed="true" aria-label=${`Retirer le filtre Artiste : ${name}`}
    onClick=${() => navigate('/bibliotheque', { replace: true })}>
    <span class="ellipsis">Artiste : ${name}</span><${Icon} name="close" /></button>`;
}

export function LibraryView({ params, query }) {
  const tab = TABS.some(([k]) => k === params.tab) ? params.tab : 'titres';
  const artistId = tab === 'titres' && query && /^\d+$/.test(query.get('artiste') || '') ? query.get('artiste') : null;
  const [sort, setSort] = useState((query && query.get('sort')) || defaultSort(tab));
  const counts = useApi('/api/home');
  useEffect(() => { if (query && query.get('import') === '1') openImport(); }, []);
  useEffect(() => { setSort((query && query.get('sort')) || defaultSort(tab)); }, [tab]);
  const total = counts.data ? counts.data.track_count : null;
  const addId = query && query.get('ajouter');
  const target = useApi(addId ? '/api/playlists/' + addId : null);
  if (addId) {
    const pl = target.data && target.data.playlist;
    return html`<div class="lib-col">
      <header class="topbar"><h1 class="page-title grow">Ajouter des titres</h1></header>
      ${pl ? html`<${Tracks} sort=${sort} addTo=${{ id: pl.id, name: pl.name, present: (target.data.tracks || []).map((t) => t.id) }} />` : html`<${Loader} />`}</div>`;
  }
  return html`<div class="lib-col">
    <header class="topbar">
      <h1 class="page-title grow">Bibliothèque</h1>
      ${offlineSupported() && html`<a class="icon-btn solid" href=${link('/appareil')} aria-label=${device().here} title=${device().here}><${Icon} name="phone" /></a>`}
      <button class="icon-btn solid" aria-label="Importer de la musique" onClick=${openImport}><${Icon} name="folder" /></button>
      <a class="icon-btn solid hide-desktop" href=${link('/reglages')} aria-label="Réglages"><${Icon} name="settings" /></a>
    </header>
    ${total === 0 ? html`<${Empty} title="Rien ici pour l’instant">
        <a class="btn btn-primary" href=${link('/recherche')}><${Icon} name="search" />Chercher un titre</a>
        <a class="btn btn-secondary" href=${link('/import-spotify')}><${Icon} name="spotify" />Importer de Spotify</a></${Empty}>`
    : html`
      <div class="section lib-tabs">
        <div class=${'lib-bar' + (artistId ? ' filtered' : '')}>
          <div class="seg seg-fill" role="tablist" aria-label="Sections de la bibliothèque">
            ${TABS.map(([k, label]) => html`<button role="tab" aria-selected=${tab === k ? 'true' : 'false'} onClick=${() => navigate('/bibliotheque' + (k === 'titres' ? '' : '/' + k), { replace: true })}>${label}</button>`)}
          </div>
          ${artistId && html`<${ArtistChip} id=${artistId} />`}
          <${SortButton} tab=${tab} sort=${sort} setSort=${setSort} />
        </div>
      </div>
      ${tab === 'titres' && html`<${Tracks} sort=${sort} artist=${artistId} />`}
      ${tab === 'albums' && html`<${Albums} sort=${sort} />`}
      ${tab === 'artistes' && html`<${Artists} sort=${sort} />`}
      ${tab === 'playlists' && html`<${Playlists} sort=${sort} />`}`}
  </div>`;
}
