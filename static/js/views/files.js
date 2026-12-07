// État des fichiers : morceaux dont le fichier a disparu, fichiers du dossier musique sans fiche.
// L’interface ne supprime jamais un fichier : « oublier » retire seulement la ligne de la base.
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { openSheet, closeSheet, toast, toastError, bumpLibrary } from '../store.js';
import { useApi, TopBar, Loader, ErrorNotice, BusyLabel } from '../ui.js';
import { FormError } from '../sheets.js';
import { refreshPlaylists } from '../actions.js';
import { openImport } from './library.js';
import { fmtBytes, plural, pathParts } from '../fmt.js';

function Path({ value }) {
  return html`<span class="path">${pathParts(value).map((part) => html`${part}<wbr />`)}</span>`;
}

function folderOf(path) { const p = String(path || ''); return p.slice(0, p.lastIndexOf('/')); }

function Check({ on }) {
  return html`<span class="check" aria-hidden="true" aria-checked=${on ? 'true' : 'false'}><${Icon} name="check" /></span>`;
}

// Ouvre le dossier le plus proche qui existe encore : un fichier déplacé laisse souvent un dossier
// disparu derrière lui, et le parent est le meilleur point de départ pour le retrouver.
async function browseNearest(path) {
  let target = path;
  for (let i = 0; i < 8 && target; i += 1) {
    try { return await api.get('/api/fs?path=' + encodeURIComponent(target)); }
    catch { target = folderOf(target); }
  }
  return api.get('/api/fs');
}

function FolderBrowser({ dir, browse, files = true, picked, onPick }) {
  if (!dir) return html`<${Loader} />`;
  const entries = dir.entries.filter((e) => files || e.kind === 'folder');
  return html`<div class="folder-list">
    ${dir.parent && html`<button onClick=${() => browse(dir.parent)}><${Icon} name="chevron-left" /><span>Dossier parent</span><span></span></button>`}
    ${entries.map((entry) => entry.kind === 'folder'
      ? html`<button key=${entry.path} onClick=${() => browse(entry.path)}><${Icon} name="folder" /><span class="ellipsis">${entry.name}</span>
          <span class="muted" style=${{ fontSize: '12px' }}>${entry.audio_files ? plural(entry.audio_files, 'fichier', 'fichiers') : ''}</span></button>`
      : html`<button key=${entry.path} aria-pressed=${picked === entry.path ? 'true' : 'false'} onClick=${() => onPick(entry.path)}>
          <${Icon} name=${picked === entry.path ? 'check-circle' : 'note'} /><span class="ellipsis">${entry.name}</span><span></span></button>`)}
    ${!entries.length && html`<p class="hint" style=${{ padding: '12px 16px' }}>${files ? 'Aucun fichier audio ni sous-dossier.' : 'Aucun sous-dossier.'}</p>`}
  </div>`;
}

// Retrouver le fichier d’un morceau : parcourir le Mac, choisir le fichier, relier. Si c’est tout le
// dossier qui a changé de nom, un second geste relie d’un coup tous les morceaux qu’il contenait.
function RelinkSheet({ track }) {
  const [mode, setMode] = useState('file');
  const [dir, setDir] = useState(null);
  const [picked, setPicked] = useState(null);
  const [from, setFrom] = useState(folderOf(track.path));
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const browse = async (target) => {
    setError(null);
    try { setDir(target ? await api.get('/api/fs?path=' + encodeURIComponent(target)) : await api.get('/api/fs')); setPicked(null); }
    catch (err) { setError(err); }
  };
  useEffect(() => { browseNearest(folderOf(track.path)).then(setDir).catch(setError); }, []);
  const relinkFile = async () => {
    setBusy(true); setError(null);
    try {
      await api.post(`/api/tracks/${track.id}/relink`, { path: picked });
      bumpLibrary();
      closeSheet();
      toast('Fichier retrouvé');
    } catch (err) { setError(err); }
    setBusy(false);
  };
  const relinkFolder = async () => {
    setBusy(true); setError(null);
    try {
      const r = await api.post('/api/tracks/relink-folder', { from, to: dir.path });
      setResult(r);
      if (r.relinked) bumpLibrary();
    } catch (err) { setError(err); }
    setBusy(false);
  };
  if (result) {
    return html`<h2>Dossier relié</h2>
      <div class="body">
        <dl class="kv">
          <dt>Morceaux reliés</dt><dd>${result.relinked}</dd>
          <dt>Toujours introuvables</dt><dd>${result.missing}</dd>
        </dl>
      </div>
      <div class="actions-row">
        ${result.missing > 0 && html`<button class="btn btn-secondary" onClick=${() => setResult(null)}>Choisir un autre dossier</button>`}
        <button class="btn btn-primary" onClick=${closeSheet}>Fermer</button>
      </div>`;
  }
  if (mode === 'folder') {
    return html`<h2>Ce dossier a été renommé</h2>
      <div class="body relink">
        <div class="relink-side">
          <div class="relink-label">Ancien dossier</div>
          <div class="relink-path"><${Path} value=${from} /></div>
          ${folderOf(from) && html`<button class="btn btn-sm btn-ghost" onClick=${() => setFrom(folderOf(from))}><${Icon} name="chevron-left" />Un niveau plus haut</button>`}
        </div>
        <div class="relink-side">
          <div class="relink-label">Nouveau dossier</div>
          <div class="relink-path">${dir ? html`<${Path} value=${dir.path} />` : '…'}</div>
        </div>
        <${FolderBrowser} dir=${dir} browse=${browse} files=${false} />
        <${FormError} error=${error} />
      </div>
      <div class="actions-row">
        <button class="btn btn-secondary" onClick=${() => { setMode('file'); setError(null); }}>Un seul fichier</button>
        <button class="btn btn-primary" disabled=${!dir || busy} onClick=${relinkFolder}><${BusyLabel} busy=${busy} idle="Relier le dossier" active="Recherche…" /></button>
      </div>`;
  }
  return html`<h2>Retrouver le fichier</h2>
    <div class="body relink">
      <div class="relink-side">
        <div class="relink-label">${track.title}</div>
        <div class="relink-path"><${Path} value=${track.path} /></div>
      </div>
      <${FolderBrowser} dir=${dir} browse=${browse} picked=${picked} onPick=${(p) => { setPicked(p); setError(null); }} />
      <${FormError} error=${error} />
    </div>
    <div class="actions-row">
      <button class="btn btn-secondary" onClick=${() => { setMode('folder'); setError(null); }}>Ce dossier a été renommé</button>
      <button class="btn btn-primary" disabled=${!picked || busy} onClick=${relinkFile}><${BusyLabel} busy=${busy} idle="Relier" active="Vérification…" /></button>
    </div>`;
}

function openRelink(track) {
  openSheet('custom', { label: 'Retrouver le fichier', render: () => html`<${RelinkSheet} track=${track} />` });
}

function Missing({ items, reload }) {
  const [picked, setPicked] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setPicked((p) => p.filter((id) => items.some((t) => t.id === id))); }, [items]);
  const all = picked.length === items.length;
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const forget = async () => {
    setBusy(true);
    try {
      const r = await api.post('/api/health/files/forget', { track_ids: picked });
      const n = (r.counts && r.counts.forgotten) || 0;
      const kept = (r.counts && r.counts.ignored) || 0;
      toast(n ? `${plural(n, 'morceau oublié', 'morceaux oubliés')}${kept ? ` ; ${plural(kept, 'gardé', 'gardés')}, son fichier est revenu` : ''}`
        : 'Rien n’a été oublié : les fichiers sont revenus');
      setPicked([]);
      bumpLibrary();
      refreshPlaylists();
      reload();
    } catch (err) { toastError(err); }
    setBusy(false);
  };
  const ask = () => openSheet('confirm', {
    title: picked.length > 1 ? `Oublier ${picked.length} morceaux ?` : 'Oublier ce morceau ?',
    text: 'Ils disparaissent de la bibliothèque, des playlists et de l’historique. Aucun fichier n’est touché : si le disque revient, un nouvel import les remettra.',
    confirmLabel: 'Oublier',
    onConfirm: forget,
  });
  return html`<section class="section flush">
    <div class="section-head pad"><h2 class="sec-title">Morceaux introuvables</h2>
      <span class="muted">${plural(items.length, 'morceau', 'morceaux')}</span></div>
    <p class="hint pad files-hint">Leur fichier n’est plus à l’endroit connu : disque débranché, dossier renommé, fichier déplacé. Si c’est un disque externe, rebranche-le avant d’oublier quoi que ce soit.</p>
    ${items.length ? html`
      <div class="files-tools pad">
        <button class="btn btn-sm btn-ghost" onClick=${() => setPicked(all ? [] : items.map((t) => t.id))}>${all ? 'Tout désélectionner' : 'Tout sélectionner'}</button>
      </div>
      <div class="tracks">${items.map((t) => html`<div key=${t.id} class="frow missing">
        <button class="frow-pick" role="checkbox" aria-checked=${picked.includes(t.id) ? 'true' : 'false'} onClick=${() => toggle(t.id)}>
          <${Check} on=${picked.includes(t.id)} />
          <div class="txt"><div class="t">${t.title}</div><div class="s">${t.artist}${t.album ? ' · ' + t.album : ''}</div><div class="p"><${Path} value=${t.path} /></div></div>
        </button>
        <button class="btn btn-sm btn-secondary" aria-label=${`Retrouver le fichier de ${t.title}`} onClick=${() => openRelink(t)}>Retrouver le fichier</button>
      </div>`)}</div>
      ${picked.length > 0 && html`<div class="stickybar"><span>${plural(picked.length, 'sélectionné', 'sélectionnés')}</span>
        <button class="btn btn-sm btn-danger" disabled=${busy} onClick=${ask}>Oublier la sélection</button></div>`}`
    : html`<div class="notice ok"><${Icon} name="check-circle" /><div>Chaque morceau de la bibliothèque a son fichier.</div><span></span></div>`}
  </section>`;
}

function Orphan({ file, reload }) {
  const [busy, setBusy] = useState(false);
  const add = async () => {
    setBusy(true);
    try {
      const r = await api.post('/api/library/adopt', { paths: [file.path] });
      const n = (r.added || []).length;
      if (n) {
        toast(plural(n, 'fichier ajouté', 'fichiers ajoutés'));
        bumpLibrary();
        reload();
      } else {
        toast((r.skipped && r.skipped[0] && r.skipped[0].reason) || 'Rien à ajouter');
      }
    } catch (err) { toastError(err); }
    setBusy(false);
  };
  return html`<div class="frow orphan">
    <div class="txt"><div class="t">${file.name}</div><div class="p"><${Path} value=${folderOf(file.path)} /></div></div>
    <div style=${{ display: 'flex', alignItems: 'center', gap: 'var(--s-4)' }}>
      <span class="size">${fmtBytes(file.size)}</span>
      <button class="btn btn-sm btn-secondary" disabled=${busy} onClick=${add}>Ajouter</button>
    </div>
  </div>`;
}

// Importer des fichiers : /api/fs liste les dossiers et les fichiers audio d'un même dossier ;
// la sélection part en un seul import ({paths}), avec les mêmes règles qu'un dossier.
function JobSummary({ job }) {
  const running = job.status === 'running';
  return html`<div class="list" style=${{ margin: 0 }}><div class="li col">
    <div class="t">${running ? 'Import en cours…' : job.status === 'done' ? 'Import terminé' : 'Import interrompu'}</div>
    <div class="path">${job.path}</div>
    <dl class="kv" style=${{ marginTop: '8px' }}>
      <dt>Fichiers lus</dt><dd>${job.scanned || 0}</dd>
      <dt>Ajoutés</dt><dd>${job.imported || 0}</dd>
      <dt>Mis à jour</dt><dd>${job.updated || 0}</dd>
      <dt>Albums reconnus</dt><dd>${job.matched || 0}</dd>
      ${job.errors && job.errors.length ? html`<dt>Erreurs</dt><dd>${job.errors.length}</dd>` : ''}
    </dl>
    ${running && job.current && html`<div class="hint ellipsis" style=${{ marginTop: '6px' }}>${job.current}</div>`}
  </div></div>`;
}

function ImportFilesSheet() {
  const [dir, setDir] = useState(null);
  const [path, setPath] = useState('');
  const [picked, setPicked] = useState([]);
  const [job, setJob] = useState(null);
  const [error, setError] = useState(null);
  const browse = async (target) => {
    try {
      const d = await api.get('/api/fs' + (target ? '?path=' + encodeURIComponent(target) : ''));
      setDir(d);
      setPath(d.path);
      setError(null);
    } catch (err) { setError(err); }
  };
  useEffect(() => { browse(''); }, []);
  useEffect(() => {
    if (!job || job.status !== 'running') return undefined;
    const timer = setInterval(async () => {
      try {
        const r = await api.get('/api/library/import');
        setJob(r.job);
        if (r.job && r.job.status !== 'running') {
          bumpLibrary();
          toast(`Import terminé : ${plural(r.job.imported || 0, 'titre ajouté', 'titres ajoutés')}`);
        }
      } catch { /* on réessaie */ }
    }, 1000);
    return () => clearInterval(timer);
  }, [job && job.status]);
  const toggle = (file) => setPicked((p) => (p.includes(file) ? p.filter((x) => x !== file) : [...p, file]));
  const start = async () => {
    try {
      const r = await api.post('/api/library/import', { paths: picked });
      setPicked([]);
      setJob(r.job);
    } catch (err) { toastError(err); }
  };
  if (job) {
    return html`<h2>Importer des fichiers</h2>
      <div class="body">
        <${JobSummary} job=${job} />
        <div class="actions-row" style=${{ padding: 0 }}>
          ${job.status !== 'running' && html`<button class="btn btn-secondary" onClick=${() => { setJob(null); browse(path); }}>Importer autre chose</button>`}
          <button class="btn btn-primary" onClick=${closeSheet}>Fermer</button>
        </div>
      </div>`;
  }
  return html`<h2>Importer des fichiers</h2>
    <div class="body">
      <p>Les fichiers restent où ils sont : Melos les lit, sans les déplacer ni les modifier.</p>
      <form style=${{ display: 'flex', gap: '8px' }} onSubmit=${(e) => { e.preventDefault(); browse(path); }}>
        <input class="input" value=${path} onInput=${(e) => setPath(e.target.value)} placeholder="/Users/…/Musique" aria-label="Dossier à parcourir" autocapitalize="none" autocorrect="off" spellcheck=${false} />
        <button class="btn btn-ghost" type="submit">Ouvrir</button>
      </form>
      ${error && html`<p class="hint" style=${{ color: '#ff9a85' }}>${error.message}</p>`}
      ${dir && html`<div class="folder-list">
        ${dir.parent && html`<button onClick=${() => browse(dir.parent)}><${Icon} name="chevron-left" /><span>Dossier parent</span><span></span></button>`}
        ${dir.entries.map((entry) => entry.kind === 'folder'
          ? html`<button key=${entry.path} onClick=${() => browse(entry.path)}><${Icon} name="folder" /><span class="ellipsis">${entry.name}</span>
              <span class="muted" style=${{ fontSize: '12px' }}>${entry.audio_files ? plural(entry.audio_files, 'fichier', 'fichiers') : ''}</span></button>`
          : html`<button key=${entry.path} aria-pressed=${picked.includes(entry.path) ? 'true' : 'false'} onClick=${() => toggle(entry.path)}>
              <${Icon} name=${picked.includes(entry.path) ? 'check-circle' : 'note'} /><span class="ellipsis">${entry.name}</span><span></span></button>`)}
        ${!dir.entries.length && html`<p class="hint" style=${{ padding: '12px 16px' }}>Aucun fichier audio ni sous-dossier.</p>`}
      </div>`}
      <div class="actions-row" style=${{ padding: 0 }}>
        <button class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>
        <button class="btn btn-primary" disabled=${!picked.length} onClick=${start}>${picked.length > 1 ? `Importer ${picked.length} fichiers` : 'Importer la sélection'}</button>
      </div>
    </div>`;
}

export function openImportFiles() {
  openSheet('custom', { label: 'Importer des fichiers', render: () => html`<${ImportFilesSheet} />` });
}

function Orphans({ items, reload }) {
  return html`<section class="section flush">
    <div class="section-head pad"><h2 class="sec-title">Fichiers sans fiche</h2>
      <span class="muted">${plural(items.length, 'fichier', 'fichiers')}</span></div>
    <p class="hint pad files-hint">Des fichiers audio du dossier musique que la bibliothèque ne connaît pas. Melos n’y touche pas.</p>
    ${items.length ? html`
      <div class="files-tools pad">
        <button class="btn btn-sm btn-secondary" onClick=${openImport}><${Icon} name="folder" />Importer un dossier</button>
        <button class="btn btn-sm btn-secondary" onClick=${openImportFiles}><${Icon} name="note" />Importer des fichiers</button>
      </div>
      <div class="tracks">${items.map((f) => html`<${Orphan} key=${f.path} file=${f} reload=${reload} />`)}</div>`
    : html`<div class="notice ok"><${Icon} name="check-circle" /><div>Aucun fichier oublié dans le dossier musique.</div><span></span></div>`}
  </section>`;
}

export function FilesView() {
  const { data, error, loading, reload } = useApi('/api/health/files');
  const head = html`<${TopBar} title="État des fichiers" back>
    <button class="icon-btn solid" aria-label="Vérifier à nouveau" onClick=${reload} disabled=${loading}><${Icon} name="refresh" /></button></${TopBar}>`;
  if (loading && !data) return html`${head}<${Loader} text="Le Mac vérifie chaque fichier…" />`;
  if (error && !data) return html`${head}<${ErrorNotice} error=${error} retry=${reload} />`;
  return html`${head}
    <p class="view-lead">L’interface ne supprime aucun fichier. Elle peut seulement oublier un morceau dont le fichier a déjà disparu.</p>
    <${Missing} items=${data.missing || []} reload=${reload} />
    <${Orphans} items=${data.orphans || []} reload=${reload} />`;
}
