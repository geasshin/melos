// Téléchargements : ce que fait le Mac, en clair. Choix manuel quand deux versions se ressemblent.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError, bumpLibrary } from '../store.js';
import { useApi, Cover, Loader, ErrorNotice, Empty, Ring } from '../ui.js';
import * as player from '../player.js';
import { link } from '../router.js';
import { fmtTime } from '../fmt.js';

const LABEL = { queued: 'En attente', searching: 'Recherche du bon titre', downloading: 'Téléchargement', processing: 'Préparation du fichier',
  done: 'Prêt', error: 'Échec', choice: 'À choisir', cancelled: 'Annulé' };
const SOURCE = { search: 'Recherche', spotify: 'Import Spotify', radar: 'Radar', album: 'Album' };

function Row({ d, reload }) {
  const [busy, setBusy] = useState(false);
  const act = async (fn, msg) => { setBusy(true); try { await fn(); if (msg) toast(msg); reload(); window.dispatchEvent(new Event('melos:downloads')); } catch (err) { toastError(err); } setBusy(false); };
  const active = ['queued', 'searching', 'downloading', 'processing'].includes(d.status);
  return html`<div>
    <div class="dl">
      <${Cover} src=${d.track ? d.track.cover : null} title=${d.album || d.title || '?'} seed=${d.artist || d.title} />
      <div style=${{ minWidth: 0 }}>
        <div class="t">${d.title || 'Titre inconnu'}</div>
        <div class=${'s' + (d.status === 'error' ? ' err' : '')}>${d.artist || ''}${d.artist ? ' · ' : ''}${SOURCE[d.source] || d.source} · ${d.status === 'error' && d.error ? d.error : LABEL[d.status] || d.status}</div>
        ${active && html`<div class="pbar"><i style=${{ '--p': d.progress || 0 }}></i></div>`}
      </div>
      <div style=${{ display: 'flex', gap: '2px', alignItems: 'center' }}>
        ${active && html`<${Ring} value=${d.progress || 0} indeterminate=${d.status !== 'downloading'} />`}
        ${d.status === 'done' && d.track && html`<button class="icon-btn" aria-label=${`Lire ${d.title}`} onClick=${() => player.playTrack(d.track)}><${Icon} name="play" /></button>`}
        ${d.status === 'error' && html`<button class="icon-btn" aria-label="Réessayer" disabled=${busy} onClick=${() => act(() => api.post(`/api/downloads/${d.id}/retry`), 'Nouvel essai lancé')}><${Icon} name="refresh" /></button>`}
        ${(d.status === 'queued' || d.status === 'choice') && html`<button class="icon-btn" aria-label="Annuler" disabled=${busy} onClick=${() => act(() => api.del(`/api/downloads/${d.id}`))}><${Icon} name="close" /></button>`}
      </div>
    </div>
    ${d.status === 'choice' && d.candidates && html`<div class="choices">
      <p class="hint">Plusieurs versions se ressemblent. Laquelle garder ?</p>
      ${d.candidates.slice(0, 3).map((c) => html`<button class="choice" key=${c.video_id} disabled=${busy}
          onClick=${() => act(() => api.post(`/api/downloads/${d.id}/choose`, { video_id: c.video_id }), 'Téléchargement lancé')}>
        <${Cover} src=${c.thumbnail} title=${c.album || c.title} />
        <div style=${{ minWidth: 0 }}><div class="ellipsis" style=${{ fontWeight: 600, fontSize: '14px' }}>${c.title}</div>
          <div class="ellipsis muted" style=${{ fontSize: '12.5px' }}>${(c.artists || []).join(', ') || c.artist}${c.album ? ' · ' + c.album : ''}</div></div>
        <span class="muted num" style=${{ fontSize: '12.5px' }}>${fmtTime(c.duration)}</span></button>`)}
    </div>`}
  </div>`;
}

export function DownloadsView() {
  const { data, error, loading, reload } = useApi('/api/downloads?scope=recent');
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const items = data.items || [];
  const finished = items.filter((d) => ['done', 'error', 'cancelled'].includes(d.status)).length;
  const clear = async () => { try { await api.post('/api/downloads/clear'); reload(); bumpLibrary(); } catch (err) { toastError(err); } };
  return html`
    <header class="topbar">
      <button class="icon-btn back hide-desktop" aria-label="Retour" onClick=${() => history.back()}><${Icon} name="chevron-left" /></button>
      <h1 class="page-title" style=${{ flex: 1 }}>Téléchargements</h1>
      ${finished > 0 && html`<button class="btn btn-sm btn-secondary" onClick=${clear}>Effacer les terminés</button>`}
    </header>
    ${data.active > 0 && html`<p class="muted" style=${{ padding: '0 var(--gutter) 12px', fontSize: '13px' }}>Le Mac télécharge un titre à la fois, depuis ton adresse domestique.</p>`}
    ${!items.length ? html`<${Empty} title="Aucun téléchargement" text="Les titres cherchés, les imports Spotify et les nouveautés du radar passent par ici.">
        <a class="btn btn-secondary" href=${link('/recherche')}><${Icon} name="search" />Chercher un titre</a></${Empty}>`
      : html`<div>${items.map((d) => html`<${Row} key=${d.id} d=${d} reload=${reload} />`)}</div>`}
  `;
}
