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
const ACTIVE = ['queued', 'searching', 'downloading', 'processing'];

function Section({ title, aside, children }) {
  return html`<section class="section flush">
    <div class="section-head pad"><h2 class="sec-title">${title}</h2>
      ${aside ? html`<div class="head-actions">${aside}</div>` : null}</div>
    ${children}
  </section>`;
}

function Row({ d, reload }) {
  const [busy, setBusy] = useState(false);
  const act = async (fn, msg) => { setBusy(true); try { await fn(); if (msg) toast(msg); reload(); window.dispatchEvent(new Event('melos:downloads')); } catch (err) { toastError(err); } setBusy(false); };
  const active = ACTIVE.includes(d.status);
  return html`<div>
    <div class="dl">
      <${Cover} src=${d.track ? d.track.cover : null} title=${d.album || d.title || '?'} seed=${d.artist || d.title} />
      <div class="txt">
        <div class="t">${d.title || 'Titre inconnu'}</div>
        <div class=${'s' + (d.status === 'error' ? ' err' : '')}>${d.artist || ''}${d.artist ? ' · ' : ''}${SOURCE[d.source] || d.source} · ${d.status === 'error' && d.error ? d.error : LABEL[d.status] || d.status}</div>
        ${active && html`<div class="pbar"><i style=${{ '--p': d.progress || 0 }}></i></div>`}
      </div>
      <div class="acts">
        ${active && html`<${Ring} value=${d.progress || 0} indeterminate=${d.status !== 'downloading'} />`}
        ${d.status === 'done' && d.track && html`<button class="icon-btn" aria-label=${`Lire ${d.title}`} onClick=${() => player.playTrack(d.track)}><${Icon} name="play" /></button>`}
        ${d.status === 'error' && html`<button class="icon-btn" aria-label="Réessayer" disabled=${busy} onClick=${() => act(() => api.post(`/api/downloads/${d.id}/retry`), 'Nouvel essai lancé')}><${Icon} name="refresh" /></button>`}
        ${d.status === 'cancelled' && html`<button class="icon-btn" aria-label="Réessayer" disabled=${busy} onClick=${() => act(() => api.post(`/api/downloads/${d.id}/retry`), 'Nouvel essai lancé')}><${Icon} name="refresh" /></button>`}
        ${['error', 'cancelled'].includes(d.status) && html`<button class="icon-btn" aria-label="Retirer de la liste" disabled=${busy} onClick=${() => act(() => api.del(`/api/downloads/${d.id}`))}><${Icon} name="close" /></button>`}
        ${(d.status === 'queued' || d.status === 'choice') && html`<button class="icon-btn" aria-label="Annuler" disabled=${busy} onClick=${() => act(() => api.del(`/api/downloads/${d.id}`))}><${Icon} name="close" /></button>`}
      </div>
    </div>
    ${d.status === 'choice' && d.candidates && html`<div class="choices">
      <p class="hint">Plusieurs versions se ressemblent. Laquelle garder ?</p>
      ${d.candidates.slice(0, 3).map((c) => html`<button class="choice" key=${c.video_id} disabled=${busy}
          onClick=${() => act(() => api.post(`/api/downloads/${d.id}/choose`, { video_id: c.video_id }), 'Téléchargement lancé')}>
        <${Cover} src=${c.thumbnail} title=${c.album || c.title} />
        <div class="txt"><div class="t">${c.title}</div>
          <div class="s ellipsis muted">${(c.artists || []).join(', ') || c.artist}${c.album ? ' · ' + c.album : ''}</div></div>
        <span class="muted num dur">${fmtTime(c.duration)}</span></button>`)}
    </div>`}
  </div>`;
}

export function DownloadsView() {
  const { data, error, loading, reload } = useApi('/api/downloads?scope=recent');
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const items = data.items || [];
  const failed = data.failed || [];
  const choices = data.choices || [];
  const active = items.filter((d) => ACTIVE.includes(d.status));
  const done = items.filter((d) => d.status === 'done');
  const failedTotal = data.failed_total ?? failed.length;
  const clear = async (status) => { try { await api.post('/api/downloads/clear' + (status === 'done' ? '' : '?status=' + status)); reload(); bumpLibrary(); } catch (err) { toastError(err); } };
  const nothing = !active.length && !done.length && !failed.length && !choices.length;
  return html`
    <header class="topbar"><h1 class="page-title grow">Téléchargements</h1></header>
    ${nothing ? html`<${Empty} title="Aucun téléchargement">
        <a class="btn btn-secondary" href=${link('/recherche')}><${Icon} name="search" />Chercher un titre</a></${Empty}>`
      : html`<div>
        ${choices.length > 0 && html`<${Section} title="À choisir">
          ${choices.map((d) => html`<${Row} key=${d.id} d=${d} reload=${reload} />`)}</${Section}>`}
        ${active.length > 0 && html`<${Section} title="En cours">
          ${active.map((d) => html`<${Row} key=${d.id} d=${d} reload=${reload} />`)}</${Section}>`}
        ${failed.length > 0 && html`<${Section} title="N’ont pas abouti"
            aside=${html`<span class="more">${failedTotal > failed.length ? `${failed.length} sur ${failedTotal}` : failedTotal}</span>
              <button class="more" onClick=${() => clear('failed')}>Tout effacer</button>`}>
          ${failed.map((d) => html`<${Row} key=${d.id} d=${d} reload=${reload} />`)}</${Section}>`}
        ${done.length > 0 && html`<${Section} title="Réussis"
            aside=${html`<button class="more" onClick=${() => clear('done')}>Effacer</button>`}>
          ${done.map((d) => html`<${Row} key=${d.id} d=${d} reload=${reload} />`)}</${Section}>`}
      </div>`}
  `;
}
