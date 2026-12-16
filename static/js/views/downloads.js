// Téléchargements : ce que fait le Mac, en clair. Choix manuel quand deux versions se ressemblent.
import { html, useState, useEffect, useRef } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError, bumpLibrary } from '../store.js';
import { useApi, Cover, Loader, ErrorNotice, Empty, Ring } from '../ui.js';
import * as player from '../player.js';
import { link } from '../router.js';
import { fmtTime, plural } from '../fmt.js';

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

// Une version proposée : on l'écoute avant de la garder. Le fichier est préparé par le Mac au
// premier appui, puis servi tel quel ; le choix relance le téléchargement normal.
function Candidate({ d, c, reload }) {
  const [phase, setPhase] = useState('idle');
  const [busy, setBusy] = useState(false);
  const audio = useRef(null);
  useEffect(() => () => { if (audio.current) { audio.current.pause(); audio.current = null; } }, []);
  const listen = async () => {
    if (phase === 'loading') return;
    if (audio.current) {
      if (audio.current.paused) await audio.current.play().then(() => setPhase('playing')).catch(() => setPhase('idle'));
      else { audio.current.pause(); setPhase('paused'); }
      return;
    }
    setPhase('loading');
    try {
      const { url } = await api.post(`/api/downloads/${d.id}/preview`, { video_id: c.video_id });
      const el = new Audio(url);
      el.addEventListener('ended', () => setPhase('idle'));
      el.addEventListener('error', () => { setPhase('idle'); toastError(new Error('L’écoute n’a pas pu être jouée.')); });
      audio.current = el;
      await el.play();
      setPhase('playing');
    } catch (err) { setPhase('idle'); toastError(err); }
  };
  const keep = async () => {
    setBusy(true);
    try {
      await api.post(`/api/downloads/${d.id}/choose`, { video_id: c.video_id });
      toast('Téléchargement lancé');
      reload();
      window.dispatchEvent(new Event('melos:downloads'));
    } catch (err) { toastError(err); }
    setBusy(false);
  };
  return html`<div class="choice">
    <button type="button" class=${'choice-play ' + phase} aria-label=${`Écouter ${c.title}`} onClick=${listen} disabled=${phase === 'loading'}>
      <${Cover} src=${c.thumbnail} title=${c.album || c.title} />
      <span class="state">${phase === 'loading' ? html`<${Ring} size=${18} indeterminate />` : html`<${Icon} name=${phase === 'playing' ? 'pause' : 'play'} />`}</span>
    </button>
    <div class="txt"><div class="t">${c.title}</div>
      <div class="s ellipsis muted">${(c.artists || []).join(', ') || c.artist}${c.album ? ' · ' + c.album : ''}</div></div>
    <div class="end">
      <span class="muted num dur">${fmtTime(c.duration)}</span>
      <button class="btn btn-sm btn-primary" disabled=${busy} onClick=${keep}>Garder</button>
    </div>
  </div>`;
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
      <p class="hint">${d.candidates.some((c) => c.unverified)
        ? `Aucune version ne correspond à la durée attendue${d.ref_duration ? ` (${fmtTime(d.ref_duration)})` : ''}. Écoute et choisis.`
        : 'Plusieurs versions se ressemblent. Laquelle garder ?'}</p>
      ${d.candidates.slice(0, 3).map((c) => html`<${Candidate} key=${c.video_id} d=${d} c=${c} reload=${reload} />`)}
    </div>`}
  </div>`;
}

// La file arrêtée par un refus de la plateforme (C-52) : une ligne, l’heure de reprise et ce qui
// attend, et « Reprendre ». Même forme que le transfert interrompu de « Sur cet iPhone ».
function Paused({ until, waiting, reload }) {
  const [busy, setBusy] = useState(false);
  const at = new Date(until);
  const hour = Number.isNaN(at.getTime()) ? '' : at.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  const resume = async () => {
    setBusy(true);
    try { await api.post('/api/downloads/resume', {}); reload(); } catch (err) { toastError(err); } finally { setBusy(false); }
  };
  const title = [hour ? `En pause jusqu’à ${hour}` : 'En pause', waiting ? plural(waiting, 'titre en attente', 'titres en attente') : '']
    .filter(Boolean).join(' · ');
  return html`<div class="li col dev-transfer halted pad" role="status">
    <div class="set-line">
      <div class="li-main"><div class="t">${title}</div></div>
      <button class="btn btn-sm btn-primary" disabled=${busy} onClick=${resume}><${Icon} name="play" />Reprendre</button>
    </div>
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
          ${data.paused_until && html`<${Paused} until=${data.paused_until} waiting=${data.active} reload=${reload} />`}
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
