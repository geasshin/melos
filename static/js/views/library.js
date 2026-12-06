// Bibliothèque : titres, albums, artistes, playlists ; tri ; import d’un dossier.
import { html, useState, useEffect, useCallback } from '../h.js';
import { Icon } from '../icons.js';
import { api, qs } from '../api.js';
import { ui, useStore, openSheet, closeSheet, toast, toastError, bumpLibrary } from '../store.js';
import { useApi, Cover, TrackList, Tile, Loader, ErrorNotice, Empty, useInfinite } from '../ui.js';
import * as player from '../player.js';
import { link, navigate } from '../router.js';
import { plural } from '../fmt.js';
import { SmartShelf } from './smart.js';

const TABS = [['titres', 'Titres'], ['albums', 'Albums'], ['artistes', 'Artistes'], ['playlists', 'Playlists']];
const SORTS = {
  titres: [['title', 'Titre'], ['artist', 'Artiste'], ['album', 'Album'], ['added', 'Ajout récent'], ['plays', 'Écoutes']],
  albums: [['title', 'Titre'], ['artist', 'Artiste'], ['year', 'Année'], ['added', 'Ajout récent']],
  artistes: [['name', 'Nom'], ['tracks', 'Titres'], ['added', 'Ajout récent']],
};
const PAGE = 150;

function SortSeg({ tab, sort, setSort }) {
  const opts = SORTS[tab];
  if (!opts) return null;
  return html`<div class="seg" role="tablist" aria-label="Trier par">${opts.map(([k, label]) => html`<button role="tab" aria-selected=${sort === k ? 'true' : 'false'}
    onClick=${() => setSort(k)}>${label}</button>`)}</div>`;
}

function Tracks({ sort }) {
  const version = useStore(ui, (s) => s.libraryVersion);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const order = sort === 'added' || sort === 'plays' ? 'desc' : 'asc';
  const loadPage = useCallback(async (offset) => {
    setBusy(true);
    try {
      const res = await api.get('/api/tracks' + qs({ sort, order, limit: PAGE, offset }));
      setItems((prev) => (offset === 0 ? res.items : [...prev, ...res.items]));
      setTotal(res.total);
      setError(null);
    } catch (err) { setError(err); }
    setBusy(false);
  }, [sort, order]);
  useEffect(() => { loadPage(0); }, [loadPage, version]);
  const more = useCallback(() => { if (!busy && total !== null && items.length < total) loadPage(items.length); }, [busy, total, items.length, loadPage]);
  const sentinel = useInfinite(more, total !== null && items.length < total);
  if (error && !items.length) return html`<${ErrorNotice} error=${error} retry=${() => loadPage(0)} />`;
  if (total === null) return html`<${Loader} />`;
  if (!total) return null;
  const context = { type: 'library', name: 'Bibliothèque' };
  return html`<div>
    <div style=${{ display: 'flex', gap: '8px', padding: '0 var(--gutter) 12px', alignItems: 'center' }}>
      <button class="btn btn-sm btn-primary" onClick=${() => player.playList(items, 0, context)}><${Icon} name="play" />Tout lire</button>
      <button class="btn btn-sm btn-secondary" onClick=${() => player.playShuffled(items, context)}><${Icon} name="shuffle" />Aléatoire</button>
      <span class="muted" style=${{ marginLeft: 'auto', fontSize: '13px' }}>${plural(total, 'titre', 'titres')}</span>
    </div>
    <${TrackList} tracks=${items} context=${context} />
    <div ref=${sentinel} style=${{ height: '1px' }}></div>
    ${busy && items.length > 0 && html`<${Loader} />`}
  </div>`;
}

function Albums({ sort }) {
  const { data, error, loading, reload } = useApi('/api/albums' + qs({ sort }));
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  return html`<div class="section"><div class="grid">${data.items.map((a) => html`<${Tile} key=${a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title}
    subtitle=${a.artist + (a.year ? ' · ' + a.year : '')} onPlay=${async () => { const d = await api.get('/api/albums/' + a.id); player.playList(d.tracks, 0, { type: 'album', id: a.id, name: a.title }); }} />`)}</div></div>`;
}

function Artists({ sort }) {
  const { data, error, loading, reload } = useApi('/api/artists' + qs({ sort }));
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  return html`<div class="section"><div class="grid">${data.items.map((a) => html`<${Tile} key=${a.id} artist round href=${link('/artiste/' + a.id)}
    cover=${a.image || a.cover} title=${a.name} subtitle=${plural(a.track_count, 'titre', 'titres') + (a.followed ? ' · suivi' : '')} />`)}</div></div>`;
}

function Playlists() {
  const { data, error, loading, reload } = useApi('/api/playlists');
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  return html`<div class="section">
    <div style=${{ display: 'flex', gap: '8px', marginBottom: '16px', flexWrap: 'wrap' }}>
      <button class="btn btn-sm btn-primary" onClick=${() => openSheet('new-playlist', {})}><${Icon} name="plus" />Nouvelle playlist</button>
      <a class="btn btn-sm btn-secondary" href=${link('/import-spotify')}><${Icon} name="spotify" />Importer de Spotify</a>
      <a class="btn btn-sm btn-secondary" href=${link('/bilan')}><${Icon} name="wave" />Ton année</a>
    </div>
    <div class="grid">${data.items.map((p) => html`<${Tile} key=${p.id} href=${link('/playlist/' + p.id)} cover=${p.covers && p.covers[0]} title=${p.name}
      subtitle=${(p.kind === 'radar' ? 'Radar · ' : '') + plural(p.track_count, 'titre', 'titres')} />`)}</div></div>`;
}

// ------------------------------------------------------------------ import d’un dossier
function ImportJob({ job }) {
  if (!job) return null;
  const running = job.status === 'running';
  return html`<div class="list" style=${{ margin: 0 }}><div class="li col">
    <div class="t">${running ? 'Import en cours…' : job.status === 'done' ? 'Import terminé' : 'Import interrompu'}</div>
    <div class="path">${job.path}</div>
    <dl class="kv" style=${{ marginTop: '8px' }}>
      <dt>Fichiers lus</dt><dd>${job.scanned || 0}</dd>
      <dt>Ajoutés</dt><dd>${job.imported || 0}</dd>
      <dt>Mis à jour</dt><dd>${job.updated || 0}</dd>
      <dt>Inchangés</dt><dd>${job.unchanged || 0}</dd>
      <dt>Formats non lus par l’iPhone</dt><dd>${job.skipped_unsupported || 0}</dd>
      ${job.errors && job.errors.length ? html`<dt>Erreurs</dt><dd>${job.errors.length}</dd>` : ''}
    </dl>
    ${running && job.current && html`<div class="hint ellipsis" style=${{ marginTop: '6px' }}>${job.current}</div>`}
  </div></div>`;
}

function ImportSheet() {
  const [path, setPath] = useState('');
  const [dir, setDir] = useState(null);
  const [job, setJob] = useState(null);
  const [error, setError] = useState(null);
  const browse = async (p) => {
    try { const d = await api.get('/api/fs' + qs({ path: p })); setDir(d); setPath(d.path); setError(null); }
    catch (err) { setError(err); }
  };
  useEffect(() => {
    api.get('/api/library/import').then((r) => { if (r.job && r.job.status === 'running') setJob(r.job); }).catch(() => {});
    browse('');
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
  const start = async (p) => {
    try { const r = await api.post('/api/library/import', { path: p }); setJob(r.job); }
    catch (err) { toastError(err); }
  };
  const native = window.melosNative && window.melosNative.pickFolder;
  return html`<h2>Importer un dossier</h2>
    <div class="body">
      ${job ? html`<${ImportJob} job=${job} />
        ${job.status !== 'running' && html`<div class="actions-row" style=${{ padding: 0 }}><button class="btn btn-secondary" onClick=${() => setJob(null)}>Importer un autre dossier</button>
          <button class="btn btn-primary" onClick=${() => { closeSheet(); navigate('/bibliotheque'); }}>Voir la bibliothèque</button></div>`}`
      : html`
        <p>Les fichiers restent où ils sont : Melos les lit, sans jamais les déplacer ni les modifier. m4a, mp3, flac, wav et aiff sont pris ; l’Opus et l’Ogg sont ignorés, l’iPhone ne les lit pas.</p>
        ${native && html`<button class="btn btn-secondary" onClick=${async () => { const p = await window.melosNative.pickFolder(); if (p) start(p); }}><${Icon} name="folder" />Choisir un dossier sur le Mac…</button>`}
        <form style=${{ display: 'flex', gap: '8px' }} onSubmit=${(e) => { e.preventDefault(); browse(path); }}>
          <input class="input" value=${path} onInput=${(e) => setPath(e.target.value)} placeholder="/Users/…/Musique" aria-label="Chemin du dossier" autocapitalize="none" autocorrect="off" spellcheck=${false} />
          <button class="btn btn-ghost" type="submit">Ouvrir</button>
        </form>
        ${error && html`<p class="hint" style=${{ color: '#ff9a85' }}>${error.message}</p>`}
        ${dir && html`<div class="folder-list">
          ${dir.parent && html`<button onClick=${() => browse(dir.parent)}><${Icon} name="chevron-left" /><span>Dossier parent</span><span></span></button>`}
          ${dir.entries.map((e) => html`<button key=${e.path} onClick=${() => browse(e.path)}><${Icon} name="folder" /><span class="ellipsis">${e.name}</span>
            <span class="muted" style=${{ fontSize: '12px' }}>${e.audio_files ? plural(e.audio_files, 'fichier', 'fichiers') : ''}</span></button>`)}
          ${!dir.entries.length && html`<p class="hint" style=${{ padding: '12px 16px' }}>Aucun sous-dossier.</p>`}
        </div>`}
        <div class="actions-row" style=${{ padding: 0 }}>
          <button class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>
          <button class="btn btn-primary" disabled=${!path} onClick=${() => start(path)}>Importer ce dossier</button>
        </div>`}
    </div>`;
}

export function openImport() { openSheet('custom', { label: 'Importer un dossier', render: () => html`<${ImportSheet} />` }); }

export function LibraryView({ params, query }) {
  const tab = TABS.some(([k]) => k === params.tab) ? params.tab : 'titres';
  const [sort, setSort] = useState((query && query.get('sort')) || (tab === 'artistes' ? 'name' : 'title'));
  const counts = useApi('/api/home');
  useEffect(() => { if (query && query.get('import') === '1') openImport(); }, []);
  useEffect(() => { setSort(tab === 'artistes' ? 'name' : (tab === 'albums' ? 'title' : (query && query.get('sort')) || 'title')); }, [tab]);
  const total = counts.data ? counts.data.track_count : null;
  return html`
    <header class="topbar">
      <h1 class="page-title" style=${{ flex: 1 }}>Bibliothèque</h1>
      <button class="icon-btn solid" aria-label="Importer un dossier" onClick=${openImport}><${Icon} name="folder" /></button>
      <a class="icon-btn solid hide-desktop" href=${link('/reglages')} aria-label="Réglages"><${Icon} name="settings" /></a>
    </header>
    ${total === 0 ? html`<${Empty} title="Rien ici pour l’instant" text="Cherche un titre pour le télécharger, importe un dossier de musique du Mac, ou reprends une playlist Spotify.">
        <a class="btn btn-primary" href=${link('/recherche')}><${Icon} name="search" />Chercher un titre</a>
        <button class="btn btn-secondary" onClick=${openImport}><${Icon} name="folder" />Importer un dossier</button>
        <a class="btn btn-secondary" href=${link('/import-spotify')}><${Icon} name="spotify" />Importer de Spotify</a></${Empty}>`
    : html`
      <div class="section" style=${{ marginBottom: '14px' }}>
        <div class="quick hide-desktop" style=${{ marginBottom: '14px' }}>
          <a class="qitem" href=${link('/likes')}><div class="cover" style=${{ background: 'var(--fuchsia)', display: 'grid', placeItems: 'center', color: 'var(--ink-inv)' }}><${Icon} name="heart-fill" /></div><span class="t">Titres likés</span></a>
          <a class="qitem" href=${link('/radar')}><div class="cover" style=${{ background: 'var(--menthe)', display: 'grid', placeItems: 'center', color: 'var(--ink-inv)' }}><${Icon} name="radar" /></div><span class="t">Radar</span></a>
        </div>
        <div class="seg" role="tablist" aria-label="Sections de la bibliothèque" style=${{ marginBottom: '10px' }}>
          ${TABS.map(([k, label]) => html`<button role="tab" aria-selected=${tab === k ? 'true' : 'false'} onClick=${() => navigate('/bibliotheque' + (k === 'titres' ? '' : '/' + k), { replace: true })}>${label}</button>`)}
        </div>
        <div><${SortSeg} tab=${tab} sort=${sort} setSort=${setSort} /></div>
      </div>
      ${tab === 'titres' && html`<${Tracks} sort=${sort} />`}
      ${tab === 'albums' && html`<${Albums} sort=${sort} />`}
      ${tab === 'artistes' && html`<${Artists} sort=${sort} />`}
      ${tab === 'playlists' && html`<${Playlists} /><${SmartShelf} />`}`}
  `;
}
